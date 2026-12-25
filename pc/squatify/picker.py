"""The playlists and artists: turn the knob to choose, press it to play.

A calmer relative of the playback screen. Six to a page, two rows of three.
"""

import math

import numpy as np
from PIL import Image, ImageFilter

from .gpu import H, W
from .motion import Spring, clamp, mix, smooth, stagger
from .paint import ART_SIZE, BACK_SIZE, BLACK, GREY, WHITE
from .ui import ROWS, glide

ART = 64                            # size of a picture
COLUMNS = (71, 167, 263)            # middle of each column
TOPS = (45, 160)                    # middle of the pictures in each row
PAGE = 6
GROW = 0.08                         # how much larger the chosen one is
CORNER = 9
ROOM = 92                           # for the names


class Picker:
    def __init__(self):
        self.page = Spring(0.0, 0.50)
        self.x, self.y = Spring(COLUMNS[0], 0.30, 0.14), Spring(TOPS[0], 0.30, 0.14)
        self.round = Spring(0.0, 0.30)
        self.chosen = {}                    # item number: how much it is the chosen one
        self.backs = []                     # [name, number of the picture, how visible]
        self.since = 0.0                    # how long the chosen one has been that

    @staticmethod
    def place(index):
        """Middle of a picture. All pages are above each other."""
        page, slot = divmod(index, PAGE)
        return COLUMNS[slot % 3], page * H + TOPS[slot // 3]

    def open(self, index, items):
        """Start at this item, without any movement."""
        self.page.jump(index // PAGE)
        x, y = self.place(index)
        self.x.jump(x)
        self.y.jump(y)
        self.round.jump(1.0 if index < len(items) and items[index].kind == "artist" else 0.0)
        self.chosen = {index: Spring(1.0, 0.28, 0.15)}
        self.backs.clear()
        self.since = 0.0

    def choose(self):
        self.since = 0.0

    def chosen_at(self):
        """Where the picture with the ring around it is on the screen."""
        return self.x.value, self.y.value - self.page.value * H

    def draw(self, c, dt, items, selected, art, m, pulse, look, f, loading, taken=False):
        """art(item) returns the number of its picture, or None while it is
        loading. pulse: a slow measure of the music, 0 to 1. f: 0 closed,
        1 open. taken: the chosen picture has left."""
        self.since += dt
        with c.layer(smooth(0, 0.75, f)):
            c.box(0, 0, W, H, 0, (0.045, 0.045, 0.055))
            if items:
                self._backdrop(c, dt, items[selected], art, m, pulse)
                self._tiles(c, dt, items, selected, art, pulse, look, f, taken)
            else:
                c.icon("music", W // 2, 96, 34, alpha=0.5)
                c.label("Loading your library" if loading else "No playlists or artists found",
                        W // 2, 132, 15, 600, align="center")
                if not loading:
                    c.label("Follow some in Spotify", W // 2, 152, 12.5, 500, GREY, align="center")
            c.icon("back", 11, ROWS[3], 16, alpha=0.8)

    def _backdrop(self, c, dt, item, art, m, pulse):
        """The chosen cover, blurred. A new one is laid over the last."""
        slot = art(item)
        if slot is not None and (not self.backs or self.backs[-1][0] != item.uri):
            self.backs.append((item.uri, slot, Spring(0.0 if self.backs else 1.0, 0.6)))
            del self.backs[:-4]
        light = 0.62 + 0.10 * pulse
        for i, (_, picture, f) in enumerate(self.backs):
            c.back(picture, -30 + math.sin(m.T * 0.35) * 7, -70, 380, f.to(1.0, dt) if i else 1.0, light)
        if len(self.backs) > 1 and self.backs[1][2].value > 0.995:
            del self.backs[0]
        c.gradient(0, 0, W, H, (0.36, 0.50, 0.72), 0.6)

    def _tiles(self, c, dt, items, selected, art, pulse, look, f, taken):
        page = self.page.to(selected // PAGE, dt)
        x, y = self.place(selected)
        self.x.to(x, dt)
        self.y.to(y, dt)
        self.round.to(1.0 if items[selected].kind == "artist" else 0.0, dt)
        self.chosen.setdefault(selected, Spring(0.0, 0.28, 0.15))
        for i, s in list(self.chosen.items()):
            if s.to(1.0 if i == selected else 0.0, dt) == 0.0 and i != selected:
                del self.chosen[i]

        self._ring(c, pulse, look, f, True)
        first = max(0, math.floor(page)) * PAGE
        for i in range(first, min(len(items), first + 2 * PAGE)):
            if i != selected and abs(self.place(i)[1] - page * H - H / 2) < H / 2 + 100:
                self._tile(c, items[i], i, page, art, f)
        self._tile(c, items[selected], selected, page, art, f, taken)
        self._ring(c, pulse, look, f, False)

        pages = (len(items) + PAGE - 1) // PAGE
        if pages > 1:
            gap = min(11, 150 / pages)
            top = H / 2 - gap * (pages - 1) / 2
            for p in range(pages):
                near = clamp(1 - abs(p - page))
                c.circle(314, top + p * gap, 1.6 + 0.9 * near, WHITE, 0.32 + 0.68 * near)
        c.icon("up", 11, ROWS[0], 16, alpha=mix(0.22, 0.8, clamp(page)))
        c.icon("down", 11, ROWS[1], 16, alpha=mix(0.22, 0.8, clamp(pages - 1 - page)))

    @staticmethod
    def _arrive(f, slot):
        """When the picker opens, the pictures come in one after the other."""
        p = stagger(f, slot, PAGE, 0.62)
        return 20 * (1 - p) ** 2, smooth(0, 0.8, p)

    def _ring(self, c, pulse, look, f, glow):
        """A quiet relative of the visualizer's ring, which glides from one
        picture to the next. It is hollow, so it can pass over others."""
        dy, a = self._arrive(f, 0)
        x, y = self.chosen_at()
        y += dy
        half = ART * (1 + GROW) / 2
        corner = mix(CORNER * (1 + GROW), half, clamp(self.round.value))

        def frame(grow, below, rgb, alpha):
            c.box(x - half - grow, y - half - grow, 2 * (half + grow), 2 * (half + grow), corner + grow,
                  rgb, alpha, frame=grow - below)

        if glow:
            c.box(x - half - 2, y - half - 2, 2 * half + 4, 2 * half + 4, corner + 2, look.layers[2],
                  (0.62 + 0.35 * pulse) * a, soft=8 + 4 * pulse, frame=1)
            return
        frame(5.4 + 2.6 * pulse, 3.6 + 1.5 * pulse, look.layers[3], 0.9 * a)
        frame(3.6 + 1.5 * pulse, 2, look.layers[1], 0.9 * a)
        frame(2, -0.4, look.hot, a)

    def _tile(self, c, item, i, page, art, f, taken=False):
        s = self.chosen[i].value if i in self.chosen else 0.0
        near = clamp(s)
        cx, cy = self.place(i)
        dy, a = self._arrive(f, i % PAGE)
        cy += dy - page * H
        size = ART * (1 + GROW * s)
        artist = item.kind == "artist"

        if not taken:
            slot, light = art(item), mix(0.70, 1.0, near)
            corner = size / 2 if artist else CORNER * (1 + GROW * s)
            if slot is not None:
                c.art(slot, cx - size / 2, cy - size / 2, size, corner, a, light)
            else:
                c.box(cx - size / 2, cy - size / 2, size, size, corner, (0.17, 0.17, 0.19), a * light)
                c.icon("person" if artist else "music", cx, cy, 24, alpha=0.45 * a * light)

        y, a = cy + ART // 2 + 14 + 2 * s, a * mix(0.76, 1.0, near)
        # What nearly fits is set a little smaller.
        letters = 12.5
        while letters > 11.5 and c.text.line(item.name, letters, 600).w > ROOM:
            letters -= 0.5
        wide = c.text.line(item.name, letters, 600).w
        if wide > ROOM:
            letters, wide = 12.5, c.text.line(item.name, 12.5, 600).w
        shift = glide(max(0.0, self.since - 0.2), wide - ROOM, rest=1.3) * near if wide > ROOM else 0.0
        c.label(item.name, cx if wide <= ROOM else cx - ROOM // 2, y, letters, 600, alpha=a,
                align="center" if wide <= ROOM else "left", width=ROOM, shift=shift)
        c.label(item.subtitle, cx, y + 14, 11, 500, (0.74, 0.75, 0.78), a, "center", ROOM)


class Flight:
    """The picture that was chosen flies to where the cover belongs."""

    def __init__(self, slot, x, y, artist):
        self.slot = slot
        self.x, self.y = x, y
        self.corner = 1.0 if artist else 2 * CORNER / ART
        self.f = Spring(0.0, 0.62)

    def draw(self, c, dt, x, y, radius):
        """x, y, radius: where the cover is right now. Returns how far it
        got, 0 to 1."""
        f = clamp(self.f.to(1.0, dt))
        cx, cy = mix(self.x, x, f), mix(self.y, y, f) - 12 * math.sin(math.pi * f)
        half = mix(ART * (1 + GROW) / 2, radius, f)
        corner = half * mix(self.corner, 1.0, smooth(0, 0.8, f))
        a = 1 - smooth(0.93, 1.0, f)
        c.box(cx - half, cy - half + 4, 2 * half, 2 * half, corner, BLACK, 0.55 * a * math.sin(math.pi * f), 9)
        c.art(self.slot, cx - half, cy - half, 2 * half, corner, a)
        return f


def picker_art(image):
    """Prepares a cover for Canvas.hang(). Any thread can do that."""
    image = square(image).convert("RGBA")
    back = image.resize((BACK_SIZE, BACK_SIZE), Image.BILINEAR).transpose(Image.FLIP_LEFT_RIGHT)
    return (image.resize((ART_SIZE, ART_SIZE), Image.LANCZOS).tobytes(),
            back.filter(ImageFilter.GaussianBlur(5)).tobytes())


def square(image):
    image = image.convert("RGB")
    w, h = image.size
    m = min(w, h)
    return image.crop(((w - m) // 2, (h - m) // 2, (w - m) // 2 + m, (h - m) // 2 + m)) if w != h else image


def empty_cover():
    """For the middle of the ring when there is no cover art."""
    y, x = np.mgrid[0:512, 0:512] / 255.5 - 1
    r = np.hypot(x, y)
    level = 34 + 16 * (0.5 - 0.5 * y) - 20 * np.clip(r, 0, 1) ** 2
    grey = np.clip(level, 6, 255)
    return Image.fromarray(np.stack([grey, grey * 1.01, grey * 1.05], -1).clip(0, 255).astype(np.uint8))
