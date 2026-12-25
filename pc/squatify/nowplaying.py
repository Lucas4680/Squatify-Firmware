"""What Windows knows about the music that is playing.

Players such as Spotify and browsers tell Windows the title, the position and
whether they play. Asking Windows takes under a millisecond and costs no
Spotify quota, so changes show up at once. Spotify's own service then fills
in the rest (spotify.py).
"""

import asyncio
import io
import logging
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from PIL import Image

log = logging.getLogger("nowplaying")


@dataclass(frozen=True)
class Local:
    app: str
    title: str = ""
    artist: str = ""
    playing: bool = False
    position: float = 0.0
    duration: float = 0.0
    at: float = 0.0             # perf_counter() at which position was right
    art: object = None          # PIL picture
    art_id: int = 0

    @property
    def spotify(self):
        return "spotify" in self.app.lower()

    def progress(self):
        if self.duration <= 0:
            return None
        moved = time.perf_counter() - self.at if self.playing else 0
        return max(0.0, min(1.0, (self.position + moved) / self.duration))


def crop_spotify_logo(image):
    """Spotify adds a strip with its logo to the covers it gives to Windows:
    300 x 300 with the real cover, 234 x 234, in the middle at the top."""
    if image.size == (300, 300) and image.mode == "RGBA":
        corners = [image.getpixel(p)[3] for p in ((2, 100), (297, 100))]
        if max(corners) < 10:
            return image.crop((33, 0, 267, 234))
    return image


class Windows:
    """Watches the media sessions in a thread of its own."""

    def __init__(self):
        self.sessions = ()          # of Local, Spotify first
        self._handles = {}
        self._known = {}            # app: (title, artist, art, art_id)
        self._loop = None
        self._stop = False
        self._thread = threading.Thread(target=self._run, name="now-playing", daemon=True)
        self.changed = threading.Event()

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop = True

    def pick(self, others=True):
        """The session to show: whoever is playing, Spotify first."""
        sessions = self.sessions
        for s in sessions:
            if s.playing and s.title and (s.spotify or others):
                return s
        for s in sessions:
            if s.spotify and s.title:
                return s
        return None

    def command(self, app, what, refused):
        """what: next, previous, toggle. True if there was someone to ask.
        refused() is called, in another thread, if the player says no."""
        session = self._handles.get(app)
        if session is None or self._loop is None:
            return False
        call = {"next": session.try_skip_next_async, "previous": session.try_skip_previous_async,
                "toggle": session.try_toggle_play_pause_async}[what]

        async def run():
            try:
                done = await call()
            except OSError as err:
                log.debug("%s: %s", app, err)
                done = False
            if not done:
                log.info("%s did not accept '%s'", app, what)
                refused()

        asyncio.run_coroutine_threadsafe(run(), self._loop)
        return True

    # -- the thread

    def _run(self):
        self._loop = asyncio.new_event_loop()
        try:
            self._loop.run_until_complete(self._watch())
        except Exception:
            log.exception("Windows' now-playing feed is not available")

    async def _watch(self):
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager)

        manager = await Manager.request_async()
        last_error = None
        while not self._stop:
            try:
                await self._look(manager)
                last_error = None
            except OSError as err:          # a player closed in between
                if str(err) != last_error:
                    log.debug("now playing: %s", err)
                    last_error = str(err)
            await asyncio.sleep(0.12)

    async def _look(self, manager):
        found, handles = [], {}
        for session in manager.get_sessions():
            app = session.source_app_user_model_id
            if app in handles:
                continue
            handles[app] = session
            found.append(await self._describe(app, session))
        found.sort(key=lambda s: not s.spotify)
        self._handles = handles
        for gone in set(self._known) - set(handles):
            del self._known[gone]
        before = [(s.app, s.title, s.artist, s.playing, s.art_id) for s in self.sessions]
        self.sessions = tuple(found)
        if before != [(s.app, s.title, s.artist, s.playing, s.art_id) for s in found]:
            self.changed.set()

    async def _describe(self, app, session):
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status)

        info = session.get_playback_info()
        playing = info is not None and info.playback_status == Status.PLAYING
        line = session.get_timeline_properties()
        now = time.perf_counter()
        local = Local(app=app, playing=playing, at=now)
        if line is not None:
            start = line.start_time.total_seconds()
            duration = line.end_time.total_seconds() - start
            position = line.position.total_seconds() - start
            age = (datetime.now(timezone.utc) - line.last_updated_time).total_seconds()
            if playing and 0 < age < 24 * 3600:
                position += age
            if 0 < duration < 24 * 3600:
                local = replace(local, duration=duration, position=min(position, duration))

        props = await session.try_get_media_properties_async()
        title, artist = (props.title or "", props.artist or "") if props else ("", "")
        known = self._known.get(app)
        # The cover sometimes comes a moment after the title: look again for
        # a few seconds.
        if known is None or known["title"] != title or known["artist"] != artist:
            known = self._known[app] = {"title": title, "artist": artist, "since": now,
                                        "tried": 0.0, "bytes": b"", "art": None, "id": 0}
        if props and props.thumbnail and now - known["since"] < 4 and now - known["tried"] > 0.4:
            known["tried"] = now
            await self._load_art(known, props.thumbnail, app)
        return replace(local, title=title, artist=artist, art=known["art"], art_id=known["id"])

    async def _load_art(self, known, reference, app):
        from winrt.windows.storage.streams import Buffer, InputStreamOptions

        try:
            stream = await reference.open_read_async()
            size = stream.size
            if not 0 < size < 20_000_000:
                return
            buffer = Buffer(size)
            await stream.read_async(buffer, size, InputStreamOptions.READ_AHEAD)
            data = bytes(memoryview(buffer))
            if data == known["bytes"]:
                return
            image = Image.open(io.BytesIO(data))
            image.load()
            if "spotify" in app.lower():
                image = crop_spotify_logo(image)
            known.update(bytes=data, art=image, id=hash(data) & 0x7FFFFFFF)
        except (OSError, ValueError) as err:
            log.debug("cover from %s: %s", app, err)
