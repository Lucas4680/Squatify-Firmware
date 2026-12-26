"""Everything on the playback screen except the big picture itself.

Title, progress bar, spectrum, and what comes up when a button is pressed or
the knob is turned. Each part looks after its own movements: it is told how
things should be, and gets there by itself.

The front buttons sit in a column left of the screen, so whatever belongs to
a button is drawn at the height of that button.
"""

import numpy as np

from .audio import BARS
from .gpu import H, W
from .motion import Follower, Spring, clamp, mix, smooth, stagger
from .paint import BLACK, GREY, WHITE

ROWS = (30, 90, 150, 210)           # height of the four front buttons
LEFT = 17                           # where text and progress bar begin
HINT = (0.62, 0.63, 0.66)
DARK = (0.02, 0.02, 0.03)


class Swap:
    """Something that gets replaced: the old one leaves while the new one
    arrives."""

    def __init__(self, duration=0.28):
        self.duration = duration
        self.now = self.old = None
        self.t = 1.0

    def to(self, value, dt):
        if value != self.now:
            self.old, self.now = self.now, value
            self.t = 0.0 if self.old is not None else 1.0
        self.t = min(1.0, self.t + dt / self.duration)
        return self


def glide(t, way, speed=22.0, rest=2.6):
    """For text that is wider than its place: rests, moves to the other end,
    rests, and comes back."""
    move = way / speed + 0.6
    t %= 2 * (rest + move)
    if t < rest:
        return 0.0
    if t < rest + move:
        return way * smooth(0, 1, (t - rest) / move)
    if t < 2 * rest + move:
        return way
    return way * (1 - smooth(0, 1, (t - 2 * rest - move) / move))


class Spectrum:
    """Thin bars along the bottom, behind the progress bar. Nothing playing
    means no bars at all."""

    def __init__(self):
        self.levels = Follower(np.zeros(BARS), 0.024, 0.16)

    def draw(self, c, dt, levels, rgb, alpha, record):
        """record: 0 with the ring, 1 with the record, whose words need the
        room."""
        h = self.levels.to(levels, dt)
        if alpha > 0.003:
            # Each bar takes its neighbours along a little.
            wide = np.concatenate([h[:1], h, h[-1:]])
            c.spectrum((0.68 * h + 0.16 * (wide[:-2] + wide[2:])) * mix(60, 35, record), rgb, alpha)


# -------------------------------------------------------------------- words

class Words:
    """The title and what is below it. When the song changes, the old words
    leave to one side and the new ones come in from the other, line by line.

    With the ring, the title is set in up to three lines next to it. Below
    the record there is room for one long line.
    """

    LEAVE, WAIT, ARRIVE = 0.20, 0.13, 0.62      # seconds

    def __init__(self):
        self.now = self.old = None          # (title, lines below, are they hints?)
        self.rgb = self.old_rgb = GREY
        self.since = 9.0
        self.side = 1

    def set(self, title, below, hints=False, side=1):
        words = (title, tuple(below), hints)
        if words == self.now:
            return
        # A change of the artist only, for example, is not a new song.
        if self.now and self.now[0] == title and self.now[2] == hints:
            self.now = words
            return
        self.old, self.old_rgb = self.now, self.rgb
        self.now = words
        self.since = 0.0 if self.old else self.WAIT
        self.side = side

    def draw(self, c, dt, record, alpha, rgb, flinch=0.0, ghosts=(WHITE, WHITE), shake=(0.0, 0.0)):
        """record: 0 with the ring, 1 with the record. flinch: how far the
        coloured shadows of the title jump out on a big hit. shake: moves
        all of it, in pixels."""
        self.rgb = rgb
        with_ring, with_record = 1 - smooth(0.0, 0.42, record), smooth(0.55, 1.0, record)
        if self.now and alpha > 0.003:
            if self.old and self.since < self.LEAVE:
                q = self.since / self.LEAVE
                for layout, a in ((self._ring, with_ring), (self._record, with_record)):
                    if a > 0.003:
                        layout(c, self.old, self.old_rgb,
                               lambda i, n: (-self.side * 34 * q * q, (1 - q) * a * alpha))

            def come(i, n, a):
                p = stagger((self.since - self.WAIT) / self.ARRIVE, i, n, 0.66)
                return self.side * 38 * (1 - p) ** 3 + shake[0], smooth(0, 0.7, p) * a * alpha

            if with_ring > 0.003:
                self._ring(c, self.now, rgb, lambda i, n: come(i, n, with_ring), 14 * (1 - with_ring) + shake[1],
                           flinch, ghosts)
            if with_record > 0.003:
                self._record(c, self.now, rgb, lambda i, n: come(i, n, with_record),
                             10 * (1 - with_record) + shake[1])
        self.since += dt

    @staticmethod
    def _ring(c, words, rgb, move, dy=0.0, flinch=0.0, ghosts=()):
        title, below, hints = words
        lines, height = c.text.title(title)
        top, n = round(158 - height), len(lines) + len(below)
        flinch = flinch / 3
        for i, (picture, x, y) in enumerate(lines):
            dx, a = move(i, n)
            x, y = LEFT + x + dx, top + round(y) + dy
            if flinch > 0.05:
                for tint, way in zip(ghosts, (flinch, -flinch)):
                    c.image(picture, x + way, y, 0.72 * a, tint)
            c.image(picture, x, y, a)
        for i, line in enumerate(below):
            dx, a = move(len(lines) + i, n)
            if hints:
                c.label(line, LEFT + dx, 176 + i * 17 + dy, 13, 500, HINT, a)
            else:
                c.label(line, LEFT + dx, 179 + dy, 15.3, 500, rgb, a, width=133)

    def _record(self, c, words, rgb, move, dy=0.0):
        title, below, hints = words
        room = W - 2 * LEFT
        dx, a = move(0, 2)
        wide = c.text.line(title, 28, 600, -0.04).w
        shift = glide(self.since, wide - room) if wide > room and words is self.now else 0.0
        c.label(title, LEFT + dx, 170 + dy, 28, 600, WHITE, a, width=room, shift=shift, spacing=-0.04)
        dx, a = move(1, 2)
        c.label(" ".join(below), LEFT + dx, 198 + dy, 13 if hints else 15.3, 500, HINT if hints else rgb, a,
                width=room)


# ------------------------------------------------- progress bar and volume

class Line:
    """The progress bar. While the knob is turned, it becomes the volume."""

    def __init__(self):
        self.place, self.level = Spring(0.0, 0.5), Spring(0.0, 0.20)
        self.there = Spring(0.0, 0.5)

    def draw(self, c, dt, progress, volume, muted, alpha, f):
        """progress: 0 to 1, or None. f: 0 progress, 1 volume."""
        there = self.there.to(0.0 if progress is None else 1.0, dt)
        p = self.place.to(progress, dt) if progress is not None else self.place.value
        if f <= 0.003:
            self.level.jump(0 if muted else volume)
        v = self.level.to(0.0 if muted else volume, dt)
        if f > 0.003:
            c.gradient(0, 172, W, H - 172, (0, 0.55, 0.72), 0.5, BLACK, f)
        c.bar(mix(LEFT, 46, f), mix(218, 217, f), mix(W - 2 * LEFT, 218, f), mix(4, 6, f), mix(p, v, f),
              alpha=max(f, alpha * clamp(there)), track=mix(0.18, 0.26, f))
        if f > 0.003:
            c.icon("mute" if muted else "volume", 27 - 8 * (1 - f), 220, 20, alpha=f, scale=0.8 + 0.2 * f)
            c.label(f"{round(v * 100)}", W - 17, 220, 16, 600, alpha=f, align="right")


# ------------------------------------------------------------ front buttons

class Rail:
    """What the four front buttons do. Comes up when one is pressed."""

    def __init__(self):
        self.pops = [Spring(1.0, 0.30, 0.55) for _ in ROWS]
        self.names, self.states = [Swap() for _ in ROWS], [Swap() for _ in ROWS]
        self.on = [Spring(0.0, 0.3) for _ in ROWS]

    def press(self, row):
        self.pops[row].speed += 7.0

    def draw(self, c, dt, rows, f, accent):
        """rows: (icon, name, state, is it on?). f: 0 hidden, 1 shown."""
        if f <= 0.003:
            for i, (_, name, state, on) in enumerate(rows):
                self.names[i].to(name, 9.0)
                self.states[i].to(state, 9.0)
                self.on[i].jump(1.0 if on else 0.0)
            return
        c.gradient(0, 0, 225, H, (0.94, 0.84, 0), 0.52, DARK, f, down=False)
        for i, (cy, (icon, name, state, on)) in enumerate(zip(ROWS, rows)):
            p = stagger(f, i, len(ROWS), 0.7)
            a, x = smooth(0, 1, p), 48 - 22 * (1 - p) ** 2
            lit = self.on[i].to(1.0 if on else 0.0, dt)
            rgb = tuple(mix(1.0, v, lit) for v in accent)
            c.icon(icon, x - 21, cy, 22, rgb, a * mix(0.66, 1.0, lit), self.pops[i].to(1.0, dt))
            tone = tuple(mix(g, v, lit) for g, v in zip(GREY, accent))
            for swap, text, y, size, weight, colour in ((self.names[i], name, cy - 8, 14, 600, WHITE),
                                                        (self.states[i], state, cy + 9, 12, 500, tone)):
                t = swap.to(text, dt).t
                if t < 1:
                    c.label(swap.old, x, y - 6 * t, size, weight, colour, a * (1 - t) ** 2)
                c.label(text, x, y + 6 * (1 - t) ** 2, size, weight, colour, a * t)


class Menu:
    """The settings: values and choices. Four rows fit next to the four
    buttons; if there are more, the list moves up."""

    MOST = 8

    def __init__(self):
        self.values = [Spring(0.0, 0.22) for _ in range(self.MOST)]
        self.chosen = [Spring(0.0, 0.25) for _ in range(self.MOST)]
        self.top = Spring(0.0, 0.34)

    def draw(self, c, dt, rows, selected, f, accent, first=0):
        """rows: (icon, name, value from 0 to 1, text) or, for a choice,
        (icon, name, which one, (first, second)). first: the row next to the
        first button."""
        if f <= 0.003:
            for (_, _, value, _), v in zip(rows, self.values):
                v.jump(value)
            for i, s in enumerate(self.chosen):
                s.jump(1.0 if i == selected else 0.0)
            self.top.jump(first)
            return
        c.shade(0.76 * f)
        top, last = self.top.to(first, dt), len(ROWS) - 1
        for i, (icon, name, value, text) in enumerate(rows):
            place = i - top
            here = self.chosen[i].to(1.0 if i == selected else 0.0, dt)
            there = smooth(-0.75, -0.05, place) * smooth(last + 0.75, last + 0.05, place)
            if there <= 0.003:
                self.values[i].to(value, dt)
                continue
            cy = mix(ROWS[0], ROWS[-1], place / last)
            p = stagger(f, clamp(place, 0, last), len(ROWS), 0.7)
            a, x = smooth(0, 1, p) * mix(0.55, 1.0, here) * there, 48 - 22 * (1 - p) ** 2
            rgb = tuple(mix(1.0, v, here) for v in accent)
            v = self.values[i].to(value, dt)
            c.icon(icon, x - 21, cy, 22, rgb, a, 1 + 0.10 * here)
            if isinstance(text, tuple):
                c.label(name, x, cy - 13, 15, 600, alpha=a)
                self._choice(c, x, cy + 9, v, text, rgb, a)
                continue
            c.label(name, x, cy - 9, 15, 600, alpha=a)
            c.label(text, x + W - 66, cy - 9, 14, 500, tuple(mix(g, 1.0, here) for g in GREY), a, "right")
            c.bar(x, cy + 8, W - 66, 5, v, rgb, a, 0.22)
        # There is more above or below.
        for name, y, there in (("up", 4, top), ("down", H - 4, len(rows) - len(ROWS) - top)):
            c.icon(name, W / 2 + 15, y, 12, GREY, 0.8 * f * clamp(there))

    @staticmethod
    def _choice(c, x, cy, v, names, rgb, a):
        half = (W - 66) / 2
        c.box(x, cy - 10, 2 * half, 20, 10, WHITE, 0.14 * a)
        c.box(x + 2 + v * half, cy - 8, half - 4, 16, 8, rgb, 0.92 * a)
        for i, name in enumerate(names):
            on = clamp(1 - abs(v - i))
            c.label(name, x + round((i + 0.5) * half), cy, 12, 600, (mix(0.86, 0.06, on),) * 3, a, "center")


# ------------------------------------------------------------------- notes

class Toast:
    """A short note in the top left corner."""

    def __init__(self):
        self.text = ""
        self.left = 0.0                     # seconds
        self.f = Spring(0.0, 0.42, 0.18)

    def show(self, text, seconds=3.0):
        if self.left > 0 and text != self.text:
            self.f.value *= 0.6             # a small bounce for the new text
        self.text, self.left = text, seconds

    def draw(self, c, dt):
        self.left -= dt
        f = self.f.to(1.0 if self.left > 0 else 0.0, dt)
        if f <= 0.003 or not self.text:
            return
        w = min(c.text.line(self.text, 12.5, 500).w, W - 52)
        y = -18 + 43 * f
        c.box(14, y - 11, w + 24, 26, 13, BLACK, 0.45 * clamp(f), soft=5)
        c.box(14, y - 13, w + 24, 26, 13, (0.10, 0.10, 0.12), 0.95 * clamp(f * 1.6))
        c.label(self.text, 26, y, 12.5, 500, alpha=clamp(f * 1.6 - 0.3), width=W - 52)


def pause_badge(c, f, cx, cy):
    """In the middle of the cover while the music is paused."""
    if f > 0.003:
        a, s = clamp(f), 0.7 + 0.3 * f
        c.circle(cx, cy, 22 * s, BLACK, 0.52 * a)
        c.icon("pause", cx, cy, 24, alpha=a, scale=s)
