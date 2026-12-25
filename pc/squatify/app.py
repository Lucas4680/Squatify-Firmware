"""The main loop: buttons in, pictures out."""

import io
import logging
import math
import queue
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from . import config as cfg
from . import look as looks
from .art import Covers
from .audio import BANDS, Listener, Music
from .link import BACKLIGHT, LIGHT, Average, Link, message
from .nowplaying import Windows
from .nowstate import combine, same_title, tidy
from .spotify import Spotify
from .ui import Canvas, empty_cover, picker_art, square
from .visualizer import Visualizer
from .volume import Speaker

log = logging.getLogger("app")

RAIL_TIME = 1.8             # how long the button overlay stays, in seconds
VOLUME_TIME = 1.4
TOAST_TIME = 3.0
PICKER_TIME = 20.0          # without a touch, back to the playback screen
SETTINGS_TIME = 10.0
DIM_AFTER = 10 * 60         # nothing playing for this long: dim the screen


class Fade:
    """A value that moves smoothly towards where it should be."""

    def __init__(self, value=0.0, speed=12.0):
        self.value, self.speed = value, speed

    def to(self, target, dt):
        self.value += (target - self.value) * (1 - math.exp(-self.speed * dt))
        if abs(target - self.value) < 0.003:
            self.value = target
        return self.value


def breathing(m, mix):
    """A slow swell for when there is no sound to show: nothing plays, it is
    paused, or it plays on another device."""
    if mix <= 0:
        return m
    i = np.arange(BANDS)
    swell = 0.5 + 0.5 * math.sin(m.T * 1.05)
    wave = 0.5 + 0.5 * np.sin(m.T * 0.8 - i * 0.21)
    calm = 0.10 + (0.10 + 0.16 * swell) * wave * np.exp(-i / 40)
    out = Music(**{**m.__dict__})
    out.spec = (m.spec * (1 - mix) + calm * mix).astype(np.float32)
    out.energy = m.energy * (1 - mix) + (0.20 + 0.10 * swell) * mix
    out.K = max(m.K, 0.22 * swell ** 3 * mix)
    return out


class App:
    def __init__(self, config, preview=None):
        self.config = config
        self.state = cfg.State()
        self.preview = preview

        self.speaker = Speaker(config["sound_device"], config["volume_step"])
        self.listener = Listener(self.speaker.device_name, config["picture_delay_ms"] / 1000)
        self.windows = Windows()
        self.spotify = Spotify(config)
        self.covers = Covers()
        setup = (1 * config["screen_flip"] | 2 * config["screen_invert"]
                 | 4 * config["screen_swap_red_blue"])
        self.link = Link(config["serial_port"], setup)

        self.visualizer = Visualizer()
        self.canvas = Canvas()
        self.workers = ThreadPoolExecutor(2, "prepare")

        self.now = combine(None, None)
        self.idle_look = looks.idle()
        self.look_from = self.look_to = self.look = self.idle_look
        self.look_mix = 1.0
        self.no_cover = Visualizer.prepare_cover(empty_cover())
        self.visualizer.set_cover(self.no_cover)
        self.cover_key = None           # what the visualizer shows
        self.cover_job = None           # (key, future) being prepared
        self.song_since = 0.0
        self.asked_for_song = 0

        self.screen = "play"            # play, picker or settings
        self.touched = 0.0
        self.rail_until = self.volume_until = self.toast_until = -1.0
        self.toast_text = ""
        self.save_state_at = None
        self.selected = 0
        self.selected_uri = None
        self.setting = 0
        self.tiles = {}                 # item: pictures for the picker
        self.volume_shown = 0.0

        self.f_rail, self.f_volume = Fade(speed=16), Fade(speed=18)
        self.f_toast, self.f_picker = Fade(speed=14), Fade(speed=13)
        self.f_settings, self.f_page = Fade(speed=16), Fade(speed=13)
        self.f_live, self.f_calm = Fade(speed=4), Fade(1.0, speed=2.5)
        self.f_paused, self.f_text = Fade(speed=9), Fade(speed=6)
        self.f_pulse = Fade(speed=7)

        self.quality = 80
        self.prepare = Average(0.008)
        self.last_frame = 0.0
        self.last_playing = time.perf_counter()
        self.sent_backlight = None
        self.running = True
        self.report_at = time.perf_counter() + 60
        self.frames = 0

    # -------------------------------------------------------------- the loop

    def run(self):
        self.speaker.start()
        for part in (self.listener, self.windows, self.spotify, self.link):
            part.start()
        log.info("Ready (graphics: %s)", self.visualizer.renderer)
        try:
            while self.running:
                self._handle_events()
                self._tick()
        finally:
            self.state.save()
            for part in (self.link, self.spotify, self.windows, self.listener, self.speaker):
                part.stop()

    def _tick(self):
        now = time.perf_counter()
        if now > self.report_at:
            self._report(now)

        ready = self.link.connected and self.link.max_jpeg > 0
        if not ready:
            self.sent_backlight = None
            if self.preview is None:
                self.link.wake.wait(0.25)
                self.link.wake.clear()
                self.last_frame = now
                return
            wait = self.last_frame + 1 / 40 - now
        else:
            start = self.link.time_for_next(self.prepare.value)
            if start is None:
                self.link.wake.wait(0.05)
                self.link.wake.clear()
                return
            wait = start - now
            if self._resting():
                wait = max(wait, self.last_frame + 1 / 12 - now)

        if wait > 0.0005:
            # Something arriving meanwhile, such as a button, is dealt with
            # at once.
            if self.link.wake.wait(min(wait, 0.05)):
                self.link.wake.clear()
                return
            if wait > 0.05:
                return

        start = time.perf_counter()
        dt = min(0.1, max(0.001, start - self.last_frame))
        self.last_frame = start
        pixels = self.draw(dt)
        jpeg = self._encode(pixels)
        self.prepare.add(time.perf_counter() - start)
        self.frames += 1

        if ready:
            self.link.send_picture(jpeg, self._extras())
        if self.preview is not None and self.preview.show(jpeg) is False:
            self.running = False

    def _resting(self):
        return time.perf_counter() - max(self.last_playing, self.touched) > DIM_AFTER

    def _encode(self, pixels):
        """As good as the USB connection allows: the picture should be on its
        way for no longer than about 18 ms."""
        limit = self.link.max_jpeg or 32768
        aim = min(limit - 512, max(9000, self.link.rate.value * 0.018))
        image = Image.fromarray(pixels[..., :3])
        while True:
            out = io.BytesIO()
            image.save(out, "JPEG", quality=int(self.quality), subsampling=2)
            size = out.tell()
            if size <= limit or self.quality <= 25:
                break
            self.quality = max(25, self.quality * 0.75)
        if size > aim:
            self.quality = max(40, self.quality - (4 if size > 1.2 * aim else 1.5))
        elif size < 0.85 * aim:
            self.quality = min(90, self.quality + 1)
        return out.getvalue()

    def _extras(self):
        """Light and backlight travel along with the picture."""
        out = b""
        backlight = round(self.state["brightness"] / 100 * 255 * (0.3 if self._resting() else 1))
        if backlight != self.sent_backlight:
            self.sent_backlight = backlight
            out += message(BACKLIGHT, bytes([max(3, backlight)]))
        out += message(LIGHT, bytes(self._light()))
        return out

    def _light(self):
        colour = np.asarray(self.look.layers[1] * 0.45 + self.look.layers[2] * 0.55) ** 2.2
        level = 0.10 + 0.55 * self.visualizer.light if self.now.title else 0.12 + 0.25 * self.visualizer.light
        level *= self.state["light"] / 100 * 0.5
        return [int(max(0, min(255, 255 * c * level))) for c in colour]

    def _report(self, now):
        if self.link.connected:
            log.info("%.0f pictures/s, %.0f ms from drawing to screen, USB %.0f ms, screen %.0f ms, "
                     "quality %d, %d damaged", self.frames / (now - self.report_at + 60),
                     (self.link.latency.value + self.prepare.value) * 1000, self.link.transfer.value * 1000,
                     self.link.drawing.value * 1000, self.quality, self.link.failed)
        self.frames = 0
        self.report_at = now + 60

    # --------------------------------------------------------------- controls

    def _handle_events(self):
        for source in (self.link, self.preview):
            while source is not None:
                try:
                    event = source.events.get_nowait()
                except queue.Empty:
                    break
                self.handle(event)
        while True:
            try:
                self.toast(self.spotify.messages.get_nowait())
            except queue.Empty:
                break
        now = time.perf_counter()
        if self.save_state_at and now > self.save_state_at:
            self.save_state_at = None
            self.state.save()

    def handle(self, event):
        if event[0] == "button" and event[2]:
            self.touched = time.perf_counter()
            self._press(event[1])
        elif event[0] == "knob":
            self.touched = time.perf_counter()
            self._turn(event[1])
        elif event[0] == "connected":
            self.sent_backlight = None

    def _press(self, name):
        if name in ("prev", "play", "next"):
            return self._transport({"prev": "previous", "play": "toggle", "next": "next"}[name])
        if self.screen == "picker":
            if name == "knob":
                self._play_selected()
            elif name == "front1":
                self._select(max(0, self.selected - self.canvas.PAGE))
            elif name == "front2":
                last = len(self.spotify.library) - 1
                if self.selected // self.canvas.PAGE < last // self.canvas.PAGE:
                    self._select(min(last, self.selected + self.canvas.PAGE))
            elif name == "front4":
                self.screen = "play"
        elif self.screen == "settings":
            if name in ("knob", "front4"):
                self.screen = "play"
            else:
                self.setting = int(name[-1]) - 1
        elif name == "knob":
            self.screen = "picker"
            self.rail_until = self.volume_until = -1
            self.spotify.refresh_library()
            self._select(0)
            self.f_page.value = 0
        elif name == "front4":
            self.screen = "settings"
            self.rail_until = -1
            self.setting = 0
        else:
            action = {"front1": self.spotify.toggle_shuffle, "front2": self.spotify.next_repeat,
                      "front3": self.spotify.toggle_like}[name]
            if action() is None:
                self.toast(self._why_not())
            else:
                self.rail_until = time.perf_counter() + RAIL_TIME

    def _why_not(self):
        return {"sign_in": "Sign in to Spotify on the PC", "no_client_id": "Spotify is not set up yet",
                "starting": "Connecting to Spotify", "offline": "No internet connection"}.get(
                    self.spotify.status, "Play something on Spotify first")

    def _transport(self, what):
        now = self.now
        if now.source == "windows" and self.windows.command(now.app, what):
            if now.is_spotify:
                self.spotify.look_soon(0.6, 1.8)
            return
        if self.spotify.status == "ok":
            self.spotify.transport(what)
        else:
            self.toast(self._why_not())

    def _turn(self, clicks):
        if self.screen == "picker":
            count = len(self.spotify.library)
            if count:
                self._select(max(0, min(count - 1, self.selected + clicks)))
        elif self.screen == "settings":
            key = ("brightness", "visuals", "light")[min(self.setting, 2)]
            low, high = {"brightness": (5, 100), "visuals": (0, 150), "light": (0, 100)}[key]
            value = (self.state[key] // 5 + clicks) * 5
            self.state[key] = max(low, min(high, value))
            self.save_state_at = time.perf_counter() + 2
        else:
            level = self.speaker.turn(clicks)
            if level is None:
                self.toast("No sound device found")
            else:
                self.volume_shown = level
                self.volume_until = time.perf_counter() + VOLUME_TIME
                self.rail_until = -1

    def _select(self, index):
        self.selected = index
        library = self.spotify.library
        uri = library[index].uri if index < len(library) else None
        if uri != self.selected_uri:
            self.selected_uri = uri
            if uri:
                library[index].shown_for = 0.0

    def _play_selected(self):
        library = self.spotify.library
        if self.selected < len(library):
            item = library[self.selected]
            self.spotify.play(item)
            self.toast(f"Playing {item.name}")
        elif self.spotify.status != "ok":
            self.toast(self._why_not())
        self.screen = "play"

    def toast(self, text):
        self.toast_text = text
        self.toast_until = time.perf_counter() + TOAST_TIME

    # ---------------------------------------------------------------- the song

    def _follow_song(self, dt):
        before = self.now
        self.now = now = combine(self.windows.pick(self.config["show_other_players"]), self.spotify.player)
        t = time.perf_counter()
        self.spotify.local_title = now.title if now.source == "windows" and now.is_spotify else None
        if now.playing:
            self.last_playing = t

        if now.song != before.song and not same_title(now.title, before.title):
            self.song_since = t
            self.asked_for_song = 0
            self.listener.new_song()
            self.f_text.value = 0.0

        # Windows already shows a new song: have Spotify's service catch up.
        waits = (0.3, 1.2, 2.5, 5.0, 10.0)
        if now.is_spotify and now.title and not now.in_step and self.asked_for_song < len(waits) \
                and t - self.song_since > waits[self.asked_for_song]:
            self.asked_for_song += 1
            self.spotify.look_soon(0)

        self._follow_cover(now, t)
        if self.look_mix < 1:
            self.look_mix = min(1.0, self.look_mix + dt / 0.7)
            e = self.look_mix
            self.look = looks.blend(self.look_from, self.look_to, e * e * (3 - 2 * e))

    def _follow_cover(self, now, t):
        """Take the best picture there is. The one Windows has is there at
        once, the one from Spotify is sharper."""
        image = self.covers.get(now.art_url) if now.art_url else None
        key = ("url", now.art_url)
        if image is None:
            image, key = now.art, ("windows", now.art_id)
        if image is None:
            key = None
            if now.title and t - self.song_since < 2.0:
                return                      # on its way: keep the last one
        # Do not go back from the sharp picture of a song to the small one.
        if key and key[0] == "windows" and self.cover_key and self.cover_key[0] == "url" \
                and self.cover_key[1] == now.art_url:
            return

        if key != self.cover_key and (self.cover_job is None or self.cover_job[0] != key):
            self.cover_job = (key, self.workers.submit(self._prepare_cover, image))
        if self.cover_job is not None and self.cover_job[1].done():
            key, job = self.cover_job
            self.cover_job = None
            self.cover_key = key
            prepared, look = job.result()
            self.visualizer.set_cover(prepared)
            self.look_from, self.look_to, self.look_mix = self.look, look, 0.0

    def _prepare_cover(self, image):
        if image is None:
            return self.no_cover, self.idle_look
        image = square(image)
        return Visualizer.prepare_cover(image), looks.from_cover(image)

    def _tile_art(self, item):
        if item.uri in self.tiles and self.tiles[item.uri][0] == item.art_url:
            job = self.tiles[item.uri][1]
            return job.result() if job.done() and job.exception() is None else None
        image = self.covers.get(item.art_url)
        if image is not None:
            if len(self.tiles) > 120:
                self.tiles.clear()
            self.tiles[item.uri] = (item.art_url, self.workers.submit(picker_art, image))
        return None

    # ---------------------------------------------------------------- drawing

    def draw(self, dt):
        t = time.perf_counter()
        self._follow_song(dt)
        now = self.now
        m = self.listener.update()

        if self.screen == "picker" and t - self.touched > PICKER_TIME:
            self.screen = "play"
        if self.screen == "settings" and t - self.touched > SETTINGS_TIME:
            self.screen = "play"

        quiet = m.silent and self.listener.quiet_for > (0.5 if not now.playing else 2.5)
        calm = self.f_calm.to(1.0 if quiet else 0.0, dt)
        live = self.f_live.to(1.0 if now.playing or not quiet else 0.42 if now.title else 0.0, dt)
        paused = self.f_paused.to(1.0 if now.title and not now.playing and quiet else 0.0, dt)
        pulse = self.f_pulse.to(min(1.0, 0.45 * m.wob + 0.6 * m.K) if not quiet else
                                0.3 + 0.2 * math.sin(t * 1.4), dt)
        picker = self.f_picker.to(1.0 if self.screen == "picker" else 0.0, dt)
        settings = self.f_settings.to(1.0 if self.screen == "settings" else 0.0, dt)
        rail = self.f_rail.to(1.0 if t < self.rail_until and self.screen == "play" else 0.0, dt)
        volume = self.f_volume.to(1.0 if t < self.volume_until and self.screen == "play" else 0.0, dt)
        toast = self.f_toast.to(1.0 if t < self.toast_until else 0.0, dt)
        text = self.f_text.to(1.0, dt)

        c, v = self.canvas, self.visualizer
        amount = self.state["visuals"] / 100
        if picker < 0.995:
            c.begin(v.frame(breathing(m, calm), self.look, dt, amount, live))
            c.spectrum(m.bars * (1 - calm), alpha=(1 - calm) * (1 - 0.6 * settings))
            words = (1 - 0.92 * rail) * (1 - settings)
            if now.title:
                c.now_playing(tidy(now.title), now.artist, self.look.artist, text * words,
                              v.words * (1 - calm), (self.look.layers[3], self.look.split))
                c.progress(now.progress, words * (1 - volume))
            else:
                self._nothing(words)
            c.paused(paused * (1 - settings) * (1 - 0.6 * rail), v.x / 3, v.y / 3)
            c.volume(self.volume_shown, self.speaker.muted, volume)
            c.rail(self._rail_rows(), rail, self.look.layers[1])
            c.settings(self._setting_rows(), self.setting, settings, self.look.layers[1])
        else:
            c.begin()
            v.light = 0.35 + 0.4 * pulse

        if picker > 0.003:
            self._draw_picker(m, pulse, picker, dt)
        c.toast(self.toast_text, toast)
        return c.finish()

    def _nothing(self, alpha):
        c, status = self.canvas, self.spotify.status
        title, hint = {
            "no_client_id": ("Almost ready", ("Add your Spotify", "client ID on the PC")),
            "sign_in": ("Sign in", ("Spotify is waiting in", "the browser on the PC")),
            "offline": ("Offline", ("No connection", "to Spotify")),
        }.get(status, ("Nothing playing", ("Press the knob", "to pick something")))
        picture, height = c.text.title(title)
        c.image(picture, 52 / 3, round(158 - height), 0.92 * alpha)
        for i, line in enumerate(hint):
            c.label(line, 52 / 3, 176 + i * 17, 13, 500, (0.62, 0.63, 0.66), alpha)

    def _rail_rows(self):
        p = self.spotify.player
        shuffle = bool(p and p.shuffle)
        repeat = p.repeat if p else "off"
        liked = bool(p and self.spotify.liked.get(p.uri))
        return (
            ("shuffle", "Shuffle", "On" if shuffle else "Off", shuffle),
            ("repeat-1" if repeat == "track" else "repeat", "Loop",
             {"off": "Off", "context": "All songs", "track": "This song"}.get(repeat, "Off"), repeat != "off"),
            ("heart-full" if liked else "heart", "Liked" if liked else "Like",
             "In your Liked Songs" if liked else "Not saved", liked),
            ("settings", "Settings", "", None),
        )

    def _setting_rows(self):
        s = self.state
        return (
            ("sun", "Brightness", s["brightness"] / 100, f"{s['brightness']}%"),
            ("visuals", "Visuals", s["visuals"] / 150, f"{s['visuals']}%"),
            ("light", "Light", s["light"] / 100, f"{s['light']}%" if s["light"] else "Off"),
            ("check", "Done", None, ""),
        )

    def _draw_picker(self, m, pulse, alpha, dt):
        library = self.spotify.library
        # A refresh may have changed the order: stay on the same item.
        if self.selected_uri and (self.selected >= len(library)
                                  or library[self.selected].uri != self.selected_uri):
            self.selected = next((i for i, item in enumerate(library) if item.uri == self.selected_uri), 0)
        self.selected = max(0, min(self.selected, len(library) - 1))
        if library:
            library[self.selected].shown_for += dt
            if self.selected_uri is None:
                self.selected_uri = library[self.selected].uri
            # Load the next page before it is needed.
            page = self.selected // self.canvas.PAGE
            for item in library[(page + 1) * self.canvas.PAGE:(page + 2) * self.canvas.PAGE]:
                self._tile_art(item)
        position = self.f_page.to(self.selected // self.canvas.PAGE, dt)
        loading = not self.spotify.library_loaded and self.spotify.status in ("ok", "starting")
        self.canvas.picker(library, self.selected, position, self._tile_art, m, pulse, self.look,
                           alpha, loading)


def standby_picture():
    """The picture the speaker shows by itself while this app is not running
    (main/assets/standby.jpg)."""
    visualizer, canvas = Visualizer(), Canvas()
    visualizer.set_cover(Visualizer.prepare_cover(empty_cover()))
    look = looks.idle()
    for i in range(200):
        pixels = visualizer.frame(breathing(Music(T=10 + i / 60, energy=0), 1.0), look, 1 / 60, 1.0, 0.0)
    canvas.begin(pixels)
    picture, height = canvas.text.title("Waiting for the PC")
    canvas.image(picture, 52 / 3, round(158 - height), 0.92)
    canvas.label("Start the Squatify app", 52 / 3, 176, 13, 500, (0.62, 0.63, 0.66))
    return Image.fromarray(canvas.finish()[..., :3].copy())
