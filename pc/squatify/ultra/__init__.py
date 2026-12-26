"""The ultra drop.

While the music builds up, the screen turns out to be a pane of glass: it
cracks on the beat, and light comes through. In the silence before the drop,
time stands still. Then it bursts, and behind it is another world, and behind
that the next one, always changing on the beat, until the last picture turns
out to be the one on the screen of the speaker that stands in front of you.

    inside.py    what happens when
    glass.py     the pane, its cracks and pieces
    show.py      which world comes when
    clock.py     turns the music into movement
    stage.py     the numbers for all shaders, the camera, how much work the card gets
    film.py      from light to a picture
    letters.py   the title as shapes
    memories.py  what the drop looked like so far
    glsl.py      what all shaders share
    worlds/      the places

All of it runs in a process of its own. Graphics drivers need many seconds to
get shaders like these ready, and a program stands still while they do. This
way, the app shows the normal picture in the meantime. And should anything go
wrong over there, the app goes on with the mega drop (mega.py), as it does on
graphics cards without OpenGL 4.3.
"""

import logging
import multiprocessing
import time
from multiprocessing import shared_memory

import numpy as np

from ..gpu import H, W

log = logging.getLogger("ultra")

PATIENCE = 2.0                  # seconds to wait for an answer
TRIES = 3                       # so often it may break down before the app gives up,
PAUSE = 20.0                    # seconds before it tries again,
FINE = 600.0                    # and after so many seconds without trouble, that is forgotten
SPARE = 0.004                   # seconds per picture that nobody may use, so that all of them are on time
LATE = 0.003                    # so much later than would be best is still on time
MOST = 0.6                      # of the time per picture, for the graphics card
SHAPE = H, W, 4


def _view(memory):
    return np.ndarray(SHAPE, np.uint8, memory.buf)


class Ultra:
    """The app's side of it."""

    def __init__(self, strobe=True):
        self.strobe = strobe
        self.ready = self.failed = False
        self.process = self.link = self.screen = None
        self.tries, self.since = 0, -1e9        # how often it was started, and when the last time
        self.mode = "off"               # or "glass" in front of the normal picture, or "world" instead of it
        self.wants_screen = True        # does the normal picture have to be drawn?
        self.light = None               # for the light in the speaker: a colour, or None
        self.backlight = None           # brightness of the screen 0..1, or None
        self.budget = 8.0               # ms per picture for the graphics card
        self.rest = 0.006               # seconds per picture that this side takes
        self.over = 0.0025              # and the other one, apart from the graphics card
        self.card = 0.0                 # seconds that the card took for the last picture
        self.waited = 0.0               # seconds this picture has waited for the other side
        self.large = False              # is somebody looking at it on a monitor?
        self.shown = False              # is the screen exactly what it drew?
        self._known = [None, None, None]        # the look, cover and title the other side knows
        self._coming = False            # is there still a picture on its way?

    def start(self):
        """Begins to get ready, which takes a while."""
        now = time.perf_counter()
        if self.process is not None or self.failed or self.tries and now - self.since < PAUSE:
            return
        if self.screen is None:
            self.screen_memory, self.picture_memory = (
                shared_memory.SharedMemory(create=True, size=W * H * 4) for _ in range(2))
            self.screen, self.picture = _view(self.screen_memory), _view(self.picture_memory)
        context = multiprocessing.get_context("spawn")
        self.link, other = context.Pipe()
        self.process = context.Process(target=run, name="ultra", daemon=True, args=(
            other, self.screen_memory.name, self.picture_memory.name, self.strobe))
        self.since, self.tries = now, self.tries + 1
        self._known = [None, None, None]
        self.process.start()
        other.close()

    def stop(self):
        if self.process is not None:
            self.process.terminate()
            self.process.join(2)
            self.process = None
        self._rest()

    def _rest(self):
        self.mode, self.wants_screen, self.light, self.backlight, self.shown = "off", True, None, None, False

    def _give_up(self, why):
        now = time.perf_counter()
        if now - self.since > FINE:
            self.tries = 1
        self.ready, self.failed = False, self.tries >= TRIES
        log.error("The ultra drop stopped (%s). There are mega drops until %s", why,
                  "the app is started again" if self.failed else "it is ready again")
        self._coming = False
        self.stop()
        self.since = now                # for the pause

    def _answer(self):
        """The next message from the other side, or None if it gave up."""
        start = time.perf_counter()
        try:
            if self.link.poll(PATIENCE):
                return self.link.recv()
            self._give_up("no answer")
        except (EOFError, OSError):
            self._give_up("its process ended")
        finally:
            self.waited += time.perf_counter() - start
        return None

    def share(self, took, period, room):
        """After every picture: it took so long, every `period` there is a new
        one, and as things are the next may take as long as `room`, all in
        seconds. The card gets the time that is left.

        Returns how long they should be allowed to take, or None. Pictures of
        other worlds take longer. That begins with the glass, so that the
        first one of the drop is on time, too."""
        self.rest += (max(0.0, took - self.waited) - self.rest) * 0.04
        if self.mode == "world":
            self.over += (max(0.0, self.waited - self.card) - self.over) * 0.04
        self.waited = 0.0
        left = min(period - SPARE, room + LATE) - self.rest - self.over
        self.budget = 1000 * max(0.15 * period, min(MOST * period, left))
        return None if self.mode == "off" else period - SPARE

    def follow(self, on, m, dt, amount, look, cover, title):
        """Once per picture, before anything is drawn. on: is it switched on?
        cover: see Visualizer.prepare_cover."""
        if self.failed:
            return
        if self.process is None:
            if on:
                self.start()
            return
        if not self.ready:
            try:
                if self.link.poll():
                    self.ready = self.link.recv() == "ready"
                    self.failed = not self.ready
                    if self.ready:
                        log.info("The ultra drop is ready (it took %.0f s)", time.perf_counter() - self.since)
            except (EOFError, OSError):
                self._give_up("its process ended")
            return
        if self._coming and not self._take():
            return
        if not on:
            if self.mode != "off":
                self._rest()
                self.link.send(("stop",))
            return
        news = [None if new is known else new for new, known in zip((look, cover, title), self._known)]
        self._known = [look, cover, title]
        try:
            self.link.send(("follow", m, dt, amount, *news, self.budget, self.large))
        except OSError:
            return self._give_up("its process ended")
        answer = self._answer()
        if answer is not None:
            self.mode, self.wants_screen, self.light, self.backlight, self.card = answer
            self._coming = not self.wants_screen

    def _take(self):
        self._coming = False
        return self._answer() is not None

    def world(self):
        """The picture of another world, when the normal one is not wanted."""
        if self._coming:
            self._take()
        return self.picture

    def finish(self, pixels):
        """The normal picture is ready. Returns what becomes of it."""
        self.shown = self.mode != "off"
        if self.ready:
            self.screen[:] = pixels
        if not self.shown:
            return pixels
        try:
            self.link.send(("draw",))
        except OSError:
            self._give_up("its process ended")
            return pixels
        return self.picture if self._answer() is not None else pixels


def run(link, screen_name, picture_name, strobe):
    """The other side: a process that only does this."""
    from .. import config
    from ..__main__ import set_up_logging
    from ..gpu import Gpu
    from ..mirror import Shared
    from ..paint import Canvas
    from ..punctual import calm_down, first_in_line, stay_punctual, tidy_up
    from .inside import Inside

    set_up_logging("ultra")
    try:
        calm_down()                     # nobody waits for this part
        gpu = Gpu()
        inside = Inside(gpu, Canvas(gpu).text, strobe)
        while not inside.ready and not inside.failed:
            inside.make_ready()
        if inside.failed:
            return link.send("failed")
        stay_punctual()
        first_in_line()
        tidy_up()
        memories = [shared_memory.SharedMemory(name) for name in (screen_name, picture_name)]
        screen, picture = (_view(m) for m in memories)
        mirror = Shared()

        def show(pixels):
            picture[:] = pixels
            if inside.large and inside.picture is not None:
                mirror.write_large(inside.picture.size, inside.picture.read_into)
            link.send("done")

        log.info("Ready: %s", ", ".join(w.name for w in inside.worlds))
        link.send("ready")
        while True:
            what, *rest = link.recv()
            if what == "follow":
                m, dt, amount, look, cover, title, budget, inside.large = rest
                inside.stage.work.budget = budget
                if cover is not None:
                    inside.set_cover(cover)
                was_off = inside.mode == "off"
                inside.follow(m, dt, amount, look or inside.look, title, screen if was_off else None)
                link.send((inside.mode, inside.wants_screen, inside.light, inside.backlight,
                           inside.stage.work.last / 1000))
                if not inside.wants_screen:
                    show(inside.draw())
            elif what == "draw":
                show(inside.draw(screen))
            elif what == "stop":
                inside.stop()
    except (EOFError, OSError, KeyboardInterrupt):
        pass                            # the app has ended
    except Exception:
        log.exception("The ultra drop stopped")
