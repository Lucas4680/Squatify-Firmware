"""The main loop: buttons in, pictures out."""

import logging
import math
import queue
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np
from PIL import Image

from . import config as cfg
from . import look as looks
from .art import Covers
from .audio import BANDS, Listener, Music
from .gpu import Gpu
from .link import BACKLIGHT, LIGHT, Average, Link, message
from .mirror import Shared
from .motion import Follower, Spring, clamp, smooth
from .nowplaying import Windows
from .nowstate import combine, same_title, tidy
from .packer import STEPS, Packer, jpeg_parts
from .paint import Canvas
from .picker import PAGE, Flight, Picker, empty_cover, picker_art, square
from .punctual import first_in_line, tidy_up
from .spotify import Spotify
from .ui import Line, Menu, Rail, Spectrum, Toast, Words, pause_badge
from .ultra import Ultra
from .visualizer import Visualizer
from .volume import Speaker

log = logging.getLogger("app")

RAIL_TIME = 1.8             # how long the button overlay stays, in seconds
VOLUME_TIME = 1.4
PICKER_TIME = 20.0          # without a touch, back to the playback screen
SETTINGS_TIME = 10.0
HOLD_TIME = 0.5             # pressing a button this long opens the settings
DIM_AFTER = 10 * 60         # nothing playing for this long: dim the screen


def breathing(m, mix):
    """A slow swell for when there is no sound to show: nothing plays, it is
    paused, or it plays on another device."""
    if mix <= 0:
        return m
    i = np.arange(BANDS)
    swell = 0.5 + 0.5 * math.sin(m.T * 1.05)
    wave = 0.5 + 0.5 * np.sin(m.T * 0.8 - i * 0.21)
    calm = 0.10 + (0.10 + 0.16 * swell) * wave * np.exp(-i / 40)
    return replace(m, spec=(m.spec * (1 - mix) + calm * mix).astype(np.float32),
                   energy=m.energy * (1 - mix) + (0.20 + 0.10 * swell) * mix,
                   K=max(m.K, 0.22 * swell ** 3 * mix))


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
        self.link = Link(config["serial_port"], config["turn_screen"], config["invert_colours"],
                         config["swap_red_blue"], config["fast_screen"])
        self.workers = ThreadPoolExecutor(2, "prepare")

        # -- what is on the screen
        self.gpu = Gpu()
        self.visualizer = Visualizer(self.gpu, config["strobe"])
        self.canvas = Canvas(self.gpu)
        self.ultra = Ultra(config["strobe"])
        self.packer = Packer()
        self.spectrum, self.words, self.line = Spectrum(), Words(), Line()
        self.rail, self.menu, self.toast, self.picker = Rail(), Menu(), Toast(), Picker()
        self.flight = None              # the chosen picture on its way to the ring

        # -- the song, and its colours
        self.now = combine(None, None)
        self.idle_look = looks.idle()
        self.look_from = self.look_to = self.look = self.idle_look
        self.look_mix = 1.0
        self.no_cover = Visualizer.prepare_cover(empty_cover())
        self.visualizer.set_cover(self.no_cover)
        self.cover_key = None           # what the visualizer shows
        self.cover_job = None           # (key, future) being prepared
        self.cover_tiny = np.full((12, 12, 3), -99)
        self.song_since = 0.0
        self.placed = 0.0               # when the listener last heard how far into the song it is
        self.asked_for_song = 0
        self.side = 1                   # where the current song came from
        self.went_back = -99.0          # when "previous" was pressed
        self.picked = None              # (item, song before, until when to wait for it)
        self.wish = None                # (playing?, until): what the button will do

        # -- buttons and what they opened
        self.screen = "play"            # play, picker or settings
        self.touched = 0.0
        self.held = {}                  # button: since when
        self.rail_until = self.volume_until = -1.0
        self.volume = 0.0
        self.selected = 0
        self.selected_uri = None
        self.setting = self.setting_top = 0     # the chosen one, and the one next to the first button
        self.tiles = {}                 # address: pictures for the picker, being prepared
        self.library, self.cold = None, []
        self.shown = []                 # what the picker shows of it
        self.save_state_at = None

        self.s_rail, self.s_volume = Spring(0.0, 0.42), Spring(0.0, 0.36)
        self.s_picker, self.s_settings = Spring(0.0, 0.42), Spring(0.0, 0.42)
        self.s_live, self.s_calm = Spring(0.0, 0.9), Spring(1.0, 1.5)
        self.s_paused = Spring(0.0, 0.38, 0.30)
        self.s_backlight = Spring(0.0, 0.7)
        self.pulse = Follower(0.0, 0.05, 0.22)
        self.paused = False

        self.mirror = Shared()          # for the window of --mirror

        # -- the loop
        self.prepare = Average(0.008)
        self.last_at = time.perf_counter()
        self.last_playing = time.perf_counter()
        self.sent_backlight = None
        self.running = True
        self.report_at = time.perf_counter() + 60
        self.frames = 0

    # -------------------------------------------------------------- the loop

    def run(self):
        first_in_line()
        self.speaker.start()
        for part in (self.listener, self.windows, self.spotify, self.link):
            part.start()
        if self.state["ultra"]:
            self.ultra.start()
        log.info("Ready (graphics: %s)", self.gpu.name)
        tidy_up()
        try:
            while self.running:
                self._handle_events()
                self._tick()
        finally:
            self.state.save()
            for part in (self.ultra, self.link, self.spotify, self.windows, self.listener, self.speaker):
                part.stop()

    def _tick(self):
        now = time.perf_counter()
        link = self.link
        if now > self.report_at:
            self._report(now)

        ready = link.connected and link.max_picture > 0
        if not ready:
            self.sent_backlight = None
        self.ultra.large = seen = self.mirror.seen
        if (not ready and self.preview is None and not seen) or (ready and not link.may_send()):
            link.wake.wait(0.05 if ready else 0.25)
            link.wake.clear()
            return

        wait = link.beat.next - now
        if self._resting():
            wait = max(wait, self.last_at + 1 / 25 - now)
        if wait > 0.0005:
            # Something arriving meanwhile, such as a button, is dealt with
            # at once.
            if link.wake.wait(min(wait, 0.05)):
                link.wake.clear()
                return
            if wait > 0.05:
                return

        start = time.perf_counter()
        at = link.beat.take()
        dt = clamp(at - self.last_at, 0.001, 0.1)
        self.last_at = at
        pixels = self.draw(at, dt)
        if ready:
            if link.lost_headers:
                link.lost_headers = False
                self.packer.forget()
            headers, picture = self.packer.pack(pixels, *link.sizes(), link.two_parts, link.half_turn)
            link.send_picture(headers, picture, self._extras(dt))
        self.mirror.write(pixels, seen and self.ultra.shown)
        took = time.perf_counter() - start
        self.prepare.add(took)
        link.beat.wanted = self.ultra.share(took, link.beat.period, link.beat.room if ready else 1.0)
        self.frames += 1
        if self.preview is not None and self.preview.show(pixels) is False:
            self.running = False

    def _resting(self):
        return time.perf_counter() - max(self.last_playing, self.touched) > DIM_AFTER

    def _extras(self, dt):
        """Light and backlight travel along with the picture."""
        out = b""
        level = self.state["brightness"] / 100 * 255 * (0.3 if self._resting() else 1)
        if self.sent_backlight is None:
            self.s_backlight.jump(level)
        backlight = self.s_backlight.to(level, dt)
        if self.ultra.backlight is not None:
            backlight *= self.ultra.backlight
        backlight = max(3, round(backlight))
        if backlight != self.sent_backlight:
            self.sent_backlight = backlight
            out += message(BACKLIGHT, bytes([backlight]))
        return out + message(LIGHT, bytes(self._light()))

    def _light(self):
        if self.ultra.light is not None:
            level = self.state["light"] / 100
            return [int(clamp(255 * c * level, 0, 255)) for c in self.ultra.light]
        colour = np.asarray(self.look.layers[1] * 0.45 + self.look.layers[2] * 0.55) ** 2.2
        level = 0.10 + 0.55 * self.visualizer.light if self.now.title else 0.12 + 0.25 * self.visualizer.light
        level *= self.state["light"] / 100 * 0.5
        return [int(clamp(255 * c * level, 0, 255)) for c in colour]

    def _report(self, now):
        link = self.link
        if link.connected:
            log.info("%.0f pictures/s, %.0f ms from drawing to screen (drawing %.0f, USB %.0f, screen %.0f), "
                     "quality %d of %d, %d damaged", self.frames / (now - self.report_at + 60),
                     (link.latency.value + self.prepare.value) * 1000, self.prepare.value * 1000,
                     link.transfer.value * 1000, link.drawing.value * 1000, self.packer.step + 1,
                     len(STEPS), link.failed)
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
                self.toast.show(self.spotify.messages.get_nowait())
            except queue.Empty:
                break
        now = time.perf_counter()
        for name, since in list(self.held.items()):
            if name in ("front4", "knob") and now - since > HOLD_TIME:
                del self.held[name]
                if self.screen == "settings":
                    self._close()
                else:
                    self._open_settings()
        if self.save_state_at and now > self.save_state_at:
            self.save_state_at = None
            self.state.save()

    def handle(self, event):
        now = time.perf_counter()
        if event[0] == "button":
            self.touched = now
            _, name, pressed = event
            if pressed:
                self.held[name] = now
                self._press(name)
            elif self.held.pop(name, None) is not None and name == "front4" and self.screen == "play":
                self._switch_view()
        elif event[0] == "knob":
            self.touched = now
            self._turn(event[1])
        elif event[0] == "connected":
            self.sent_backlight = None
        elif event[0] == "disconnected":
            self.held.clear()

    def _press(self, name):
        if name in ("prev", "play", "next"):
            self._transport({"prev": "previous", "play": "toggle", "next": "next"}[name])
        elif self.screen == "picker":
            self._press_in_picker(name)
        elif self.screen == "settings":
            last = len(self._setting_rows()) - 1
            row = self.setting_top + int(name[-1]) - 1 if name != "knob" else self.setting + 1
            if name != "knob" and row == self.setting:
                # Once more on the lowest or highest one: further that way.
                row += (name == "front4") - (name == "front1")
            if name == "knob" and row > last:
                self._close()
            else:
                self.setting = clamp(row, 0, last)
                self.setting_top = clamp(self.setting_top, self.setting - 3, self.setting)
        elif name == "knob":
            self.screen = "picker"
            self.rail_until = self.volume_until = -1
            self.spotify.refresh_library()
            self.shown = self.spotify.library
            self._select(0)
            self.picker.open(0, self.shown)
        elif name != "front4":          # what that does is decided when it is let go
            row = int(name[-1]) - 1
            action = (self.spotify.toggle_shuffle, self.spotify.next_repeat, self.spotify.toggle_like)[row]
            if action() is None:
                self.toast.show(self._why_not())
            else:
                self._show_rail(row)

    def _press_in_picker(self, name):
        count = len(self.shown)
        if name == "knob":
            self.held.clear()
            self._play_selected()
        elif name == "front1":
            self._select(max(0, self.selected - PAGE))
        elif name == "front2" and self.selected // PAGE < (count - 1) // PAGE:
            self._select(min(count - 1, self.selected + PAGE))
        elif name == "front4":
            self._close()

    def _show_rail(self, row):
        self.rail.press(row)
        self.rail_until = time.perf_counter() + RAIL_TIME
        self.volume_until = -1

    def _switch_view(self):
        """Between the ring and the record. Nothing else needs to be shown,
        the change speaks for itself."""
        self.state["record"] = 1 - self.state["record"]
        self.save_state_at = time.perf_counter() + 2
        self.rail.press(3)
        self.rail_until = -1

    def _open_settings(self):
        self.screen = "settings"
        self.setting = self.setting_top = 0
        self.rail_until = self.volume_until = -1

    def _close(self):
        self.screen = "play"
        self.held.clear()

    def _why_not(self):
        return {"sign_in": "Sign in to Spotify on the PC", "no_client_id": "Spotify is not set up yet",
                "starting": "Connecting to Spotify", "offline": "No internet connection"}.get(
                    self.spotify.status, "Play something on Spotify first")

    def _transport(self, what):
        now, t = self.now, time.perf_counter()

        def refused():
            if now.is_spotify and self.spotify.status == "ok":
                self.spotify.transport(what)        # the long way round
            else:
                self.spotify.messages.put("This player cannot do that")

        if now.source == "windows" and self.windows.command(now.app, what, refused):
            if now.is_spotify:
                self.spotify.look_soon(0.6, 1.8)
        elif self.spotify.status == "ok":
            self.spotify.transport(what)
        else:
            return self.toast.show(self._why_not())
        # Answer at once. The player needs a moment.
        if what == "toggle":
            self.wish = (not self._playing(), t + 1.5)
        else:
            self.went_back = t if what == "previous" else -99.0
            self.visualizer.nudge(420 if what == "previous" else -420)

    def _playing(self):
        if self.wish is not None:
            playing, until = self.wish
            if self.now.playing != playing and time.perf_counter() < until:
                return playing
            self.wish = None
        return self.now.playing

    def _turn(self, clicks):
        if self.screen == "picker":
            count = len(self.shown)
            if count:
                self._select(clamp(self.selected + clicks, 0, count - 1))
        elif self.screen == "settings":
            if self.setting == 3:
                if (clicks > 0) != bool(self.state["record"]):
                    self._switch_view()
                return
            if self.setting == 4:
                if clicks > 0 and self.ultra.failed:
                    self.toast.show("Needs a newer graphics card")
                else:
                    self.state["ultra"] = int(clicks > 0)
                    self.save_state_at = time.perf_counter() + 2
                return
            key = ("brightness", "visuals", "light")[self.setting]
            low, high = {"brightness": (5, 100), "visuals": (0, 150), "light": (0, 100)}[key]
            self.state[key] = clamp((self.state[key] // 5 + clicks) * 5, low, high)
            self.save_state_at = time.perf_counter() + 2
        else:
            level = self.speaker.turn(clicks)
            if level is None:
                self.toast.show("No sound device found")
            else:
                self.volume = level
                self.volume_until = time.perf_counter() + VOLUME_TIME
                self.rail_until = -1

    def _select(self, index):
        self.selected = index
        uri = self.shown[index].uri if index < len(self.shown) else None
        if uri != self.selected_uri:
            self.selected_uri = uri
            self.picker.choose()

    def _play_selected(self):
        self._close()
        if self.selected >= len(self.shown):
            if self.spotify.status != "ok":
                self.toast.show(self._why_not())
            return
        item = self.shown[self.selected]
        self.spotify.play(item)
        self.picked = (item, self.now.song, time.perf_counter() + 6)
        slot, image = self._tile_art(item), self.covers.get(item.art_url)
        if slot is not None and image is not None:
            self.flight = Flight(slot, *self.picker.chosen_at(), item.kind == "artist")
            self.cover_job = (("picked", item.uri), self.workers.submit(self._prepare_cover, image))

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
            self.listener.new_song(" - ".join(now.song).casefold() if now.title else None, now.seconds)
            self.side = -1 if t - self.went_back < 5 else 1
            self.went_back = -99.0
        if self.picked and (now.song != self.picked[1] or t > self.picked[2]):
            self.picked = None
        if now.playing and now.seconds is not None and t > self.placed + 0.25:
            self.placed = t
            self.listener.place(now.seconds)

        # Windows already shows a new song: have Spotify's service catch up.
        waits = (0.3, 1.2, 2.5, 5.0, 10.0)
        if now.is_spotify and now.title and not now.in_step and self.asked_for_song < len(waits) \
                and t - self.song_since > waits[self.asked_for_song]:
            self.asked_for_song += 1
            self.spotify.look_soon(0)

        self._follow_cover(now, t)
        if self.look_mix < 1:
            self.look_mix = min(1.0, self.look_mix + dt / 1.0)
            self.look = looks.blend(self.look_from, self.look_to, self.look_mix)

    def _follow_cover(self, now, t):
        """Take the best picture there is. The one Windows has is there at
        once, the one from Spotify is sharper."""
        if self.flight or self.picked:
            return                          # what was chosen comes first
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
            self._take_cover(self.side)

    def _take_cover(self, side):
        self.cover_key, job = self.cover_job
        self.cover_job = None
        prepared, look, tiny = job.result()
        if side and np.abs(tiny - self.cover_tiny).mean() < 10:
            # The same picture, only sharper.
            self.visualizer.replace_cover(prepared)
        else:
            self.visualizer.set_cover(prepared, side)
        self.cover_tiny = tiny
        self._take_look(look)

    def _take_look(self, look):
        if look is not self.look_to:
            self.look_from, self.look_to, self.look_mix = self.look, look, 0.0

    def _prepare_cover(self, image):
        """In another thread. The last result is for telling pictures apart."""
        if image is not None:
            try:
                image = square(image)
                return (Visualizer.prepare_cover(image), looks.from_cover(image),
                        np.asarray(image.resize((12, 12), Image.BOX), int))
            except Exception:
                log.exception("This cover cannot be used")
        return self.no_cover, self.idle_look, np.full((12, 12, 3), -99)

    def _tile_art(self, item):
        """The number of a picture for the picker, or None while it is on its
        way."""
        job = self.tiles.get(item.art_url)
        if job is not None:
            if job.done() and job.exception() is None:
                return self.canvas.hang(item.art_url, job.result())
            return None
        image = self.covers.get(item.art_url)
        if image is not None:
            if len(self.tiles) > 80:
                self.tiles.clear()
            self.tiles[item.art_url] = self.workers.submit(picker_art, image)
        return None

    def _warm_up(self):
        """Have the first pictures ready before the picker opens."""
        if self.spotify.library is not self.library:
            self.library = self.spotify.library
            self.cold = self.library[:2 * PAGE]
        self.cold = [item for n, item in enumerate(self.cold) if n or self._tile_art(item) is None]

    # ---------------------------------------------------------------- drawing

    def draw(self, at, dt):
        """The picture for this moment: 240 x 320 RGBA pixels."""
        t = time.perf_counter()
        self._follow_song(dt)
        self._warm_up()
        now, playing = self.now, self._playing()
        m = self.listener.update(at, dt)

        if self.screen == "picker" and t - self.touched > PICKER_TIME \
                or self.screen == "settings" and t - self.touched > SETTINGS_TIME:
            self._close()

        quiet = m.silent and self.listener.quiet_for > (2.5 if playing else 0.5)
        calm = clamp(self.s_calm.to(1.0 if quiet else 0.0, dt))
        live = clamp(self.s_live.to(1.0 if playing or not quiet else 0.42 if now.title else 0.0, dt))
        self.paused = bool(now.title) and not playing and (self.paused or quiet or self.wish is not None)
        paused = self.s_paused.to(1.0 if self.paused else 0.0, dt)
        pulse = self.pulse.to(0.3 + 0.2 * math.sin(at * 1.4) if quiet else
                              min(1.0, 0.45 * m.wob + 0.6 * m.K), dt)
        on_play = self.screen == "play"
        picker = clamp(self.s_picker.to(1.0 if self.screen == "picker" else 0.0, dt))
        settings = clamp(self.s_settings.to(1.0 if self.screen == "settings" else 0.0, dt))
        rail = clamp(self.s_rail.to(1.0 if on_play and t < self.rail_until else 0.0, dt))
        volume = clamp(self.s_volume.to(1.0 if on_play and t < self.volume_until else 0.0, dt))

        c, v, visuals = self.canvas, self.visualizer, self.state["visuals"] / 100
        ultra, on = self.ultra, bool(self.state["ultra"])
        ultra.follow(on, m, dt, visuals, self.look, v.newest, tidy(now.title or ""))
        v.mega.off = on and ultra.ready
        c.begin()
        below = picker < 0.995          # is there anything to see below the picker?
        normal = below and ultra.wants_screen
        if below and not normal:
            # Another world, and nothing on top but what buttons bring up.
            self.gpu.out.color_attachments[0].write(ultra.world())
            ultra.shown = not c.parts   # nothing was added so far
        if normal:
            v.render(breathing(m, calm), self.look, dt, visuals, live, bool(self.state["record"]),
                     playing or not quiet)
            record = clamp(v.view.value)
            self.spectrum.draw(c, dt, m.bars, self.look.hot, (1 - calm) * (1 - 0.6 * settings), record)
        if below:
            words = (1 - smooth(0, 0.4, rail)) * (1 - smooth(0, 0.5, settings)) * (1 - smooth(0, 0.4, picker)) * normal
            if normal:
                self._draw_words(now, dt, words * (1 - v.mega.hide), record, v.words * (1 - calm))
            self.line.draw(c, dt, 0.0 if self.picked else now.progress, self.volume, self.speaker.muted,
                           words, volume)
            if normal:
                pause_badge(c, paused * (1 - settings) * (1 - 0.7 * rail), v.x / 3, v.y / 3)
            self.rail.draw(c, dt, self._rail_rows(), rail, self.look.layers[1])
            self.menu.draw(c, dt, self._setting_rows(), self.setting, settings, self.look.layers[1], self.setting_top)
        else:
            v.light = 0.35 + 0.4 * pulse

        if picker > 0.003:
            self._draw_picker(m, pulse, picker, dt)
        if self.flight:
            self._fly(dt)
        self.toast.draw(c, dt)
        ultra.shown = ultra.shown and not c.parts
        c.finish()
        self.gpu.start()
        pixels = self.gpu.fetch()
        return ultra.finish(pixels) if normal else pixels

    def _draw_words(self, now, dt, alpha, record, flinch):
        if self.picked:
            self.words.set(self.picked[0].name, (self.picked[0].subtitle,))
        elif now.title:
            self.words.set(tidy(now.title), (now.artist,), side=self.side)
        else:
            title, hint = {
                "no_client_id": ("Almost ready", ("Add your Spotify", "client ID on the PC")),
                "sign_in": ("Sign in", ("Spotify is waiting in", "the browser on the PC")),
                "offline": ("Offline", ("No connection", "to Spotify")),
            }.get(self.spotify.status, ("Nothing playing", ("Press the knob", "to pick something")))
            self.words.set(title, hint, True)
        self.words.draw(self.canvas, dt, record, alpha, self.look.artist, flinch,
                        (self.look.layers[3], self.look.split), [-x / 4 for x in self.visualizer.mega.shake])

    def _rail_rows(self):
        p = self.spotify.player
        shuffle = bool(p and p.shuffle)
        repeat = p.repeat if p else "off"
        liked = bool(p and self.spotify.liked.get(p.uri))
        record = bool(self.state["record"])
        return (
            ("shuffle", "Shuffle", "On" if shuffle else "Off", shuffle),
            ("repeat-1" if repeat == "track" else "repeat", "Loop",
             {"off": "Off", "context": "All songs", "track": "This song"}.get(repeat, "Off"), repeat != "off"),
            ("heart-full" if liked else "heart", "Liked" if liked else "Like",
             "In your Liked Songs" if liked else "Not saved", liked),
            ("disc" if record else "visuals", "Vinyl" if record else "Visualizer", "Hold for settings", record),
        )

    def _setting_rows(self):
        s = self.state
        return (
            ("sun", "Brightness", s["brightness"] / 100, f"{s['brightness']}%"),
            ("visuals", "Visuals", s["visuals"] / 150, f"{s['visuals']}%"),
            ("light", "Light", s["light"] / 100, f"{s['light']}%" if s["light"] else "Off"),
            ("disc", "View", s["record"], ("Visualizer", "Vinyl")),
            ("bolt", "Drops", 0 if self.ultra.failed else s["ultra"], ("Mega", "Ultra")),
        )

    def _draw_picker(self, m, pulse, f, dt):
        if self.screen == "picker":
            self.shown = self.spotify.library       # but nothing changes on the way out
        library = self.shown
        # A refresh may have changed the order: stay on the same item.
        if self.selected_uri and (self.selected >= len(library)
                                  or library[self.selected].uri != self.selected_uri):
            self.selected = next((i for i, item in enumerate(library) if item.uri == self.selected_uri), 0)
        self.selected = max(0, min(self.selected, len(library) - 1))
        if library:
            if self.selected_uri is None:
                self.selected_uri = library[self.selected].uri
            # Load the next page before it is needed.
            page = self.selected // PAGE
            for item in library[(page + 1) * PAGE:(page + 2) * PAGE]:
                self._tile_art(item)
        loading = not self.spotify.library_loaded and self.spotify.status in ("ok", "starting")
        self.picker.draw(self.canvas, dt, library, self.selected, self._tile_art, m, pulse, self.look, f,
                         loading, self.flight is not None)

    def _fly(self, dt):
        """The chosen picture goes to the middle of the ring or the record,
        and becomes the cover there."""
        v = self.visualizer
        f = self.flight.draw(self.canvas, dt, v.x / 3, v.y / 3, v.radius / 3)
        job = self.cover_job
        if job and job[0][0] == "picked" and job[1].done():
            # The colours change on the way, the cover when it is there.
            self._take_look(job[1].result()[1])
            if f > 0.93:
                self._take_cover(0)
        if f >= 1:
            self.flight = None


def standby_picture():
    """What the speaker shows by itself while this app is not running, for
    main/assets/standby.pic."""
    gpu = Gpu()
    visualizer, canvas = Visualizer(gpu), Canvas(gpu)
    visualizer.set_cover(Visualizer.prepare_cover(empty_cover()))
    look, words = looks.idle(), Words()
    words.set("Waiting for the PC", ("Start the Squatify app",), True)
    for i in range(200):
        visualizer.render(breathing(Music(T=10 + i / 60, energy=0), 1.0), look, 1 / 60, 1.0, 0.0)
        canvas.begin()
        words.draw(canvas, 1 / 60, 0.0, 1.0, look.artist)
        canvas.finish()
    gpu.start()
    left, right = jpeg_parts(gpu.fetch(), len(STEPS) - 6)
    return len(left).to_bytes(2, "little") + left + right
