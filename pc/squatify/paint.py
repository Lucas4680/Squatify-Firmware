"""Text, icons, pictures and boxes on top of the big picture.

Letters and icons are drawn once by Skia and kept on the graphics card, which
then puts everything where it belongs. So it makes no difference how much is
moving, and things can move by less than a pixel.

Positions are real pixels of the speaker's screen, 320 x 240, counted from the
top left. Text is sharpest at whole numbers, which is where it should come to
rest. The design was made at three times that size, hence the divisions by 3
here and there.
"""

import json
import math
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass

import moderngl
import numpy as np
import skia

from . import shaders
from .config import ASSETS
from .gpu import H, Program, W
from .motion import clamp

WHITE = (1.0, 1.0, 1.0)
BLACK = (0.0, 0.0, 0.0)
GREY = (0.68, 0.69, 0.71)

# What the shader does with a part.
BOX, TEXT, ART, BACK, ACROSS, DOWN, SPECTRUM, LAYER = range(8)
MAX_PARTS = 512

SHEET = 2048                        # size of the picture that holds all letters
SLOTS = 40                          # covers that are on the graphics card at a time
ART_SIZE, BACK_SIZE = 256, 64

tl = skia.textlayout


@dataclass(frozen=True)
class Picture:
    """Where something is on the sheet."""

    x: int
    y: int
    w: int
    h: int
    baseline: float = 0.0


class Sheet:
    """One large picture on the graphics card that holds many small ones."""

    MARGIN = 2                      # nothing of a neighbour may shine in

    def __init__(self, gpu):
        self.texture = gpu.texture((SHEET, SHEET))
        self.pictures = {}
        self.x = self.y = self.row = 0

    def tidy(self):
        """Between two pictures of the screen: start over before it is full."""
        if self.y > 0.75 * SHEET:
            self.pictures.clear()
            self.x = self.y = self.row = 0

    def get(self, key, make):
        found = self.pictures.get(key)
        if found is None:
            found = self.pictures[key] = make()
        return found

    def add(self, w, h, draw, baseline=0.0):
        """draw(canvas) draws w x h pixels."""
        m = self.MARGIN
        w = min(w, SHEET - 2 * m)
        full_w, full_h = w + 2 * m, h + 2 * m
        if self.x + full_w > SHEET:
            self.x, self.y, self.row = 0, self.y + self.row, 0
        if self.y + full_h > SHEET:
            return Picture(0, 0, 1, 1)
        pixels = np.zeros((full_h, full_w, 4), np.uint8)
        info = skia.ImageInfo.Make(full_w, full_h, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
        surface = skia.Surface.MakeRasterDirect(info, pixels)
        canvas = surface.getCanvas()
        canvas.translate(m, m)
        draw(canvas)
        self.texture.write(pixels.tobytes(), viewport=(self.x, self.y, full_w, full_h))
        out = Picture(self.x + m, self.y + m, w, h, baseline)
        self.x += full_w
        self.row = max(self.row, full_h)
        return out


# --------------------------------------------------------------------- text

class Text:
    """Turns text into pictures on the sheet. They are white, and get their
    colour when they are drawn."""

    def __init__(self, sheet):
        self.sheet = sheet
        face = skia.Typeface.MakeFromFile(str(ASSETS / "Inter.ttf"))
        self._covers = face
        self._unicode = skia.Unicodes.ICU.Make()
        provider = tl.TypefaceFontProvider()
        for weight in (400, 500, 600, 900):
            for optical in (14, 32):
                provider.registerTypeface(self._instance(face, weight, optical),
                                          skia.String(f"Inter{weight}-{optical}"))
        self._inter = tl.FontCollection()
        self._inter.setDefaultFontManager(provider)
        # Windows' own fonts for the scripts Inter does not have.
        self._system = tl.FontCollection()
        self._system.setDefaultFontManager(skia.FontMgr.RefDefault())

    @staticmethod
    def _instance(face, weight, optical):
        vp = skia.FontArguments.VariationPosition

        def tag(name):
            return int.from_bytes(name.encode(), "big")

        # The position only points to the coordinates. They need a name of
        # their own here, or they are gone before they are used, and the
        # letters come out in a random weight.
        coordinates = vp.Coordinates([vp.Coordinate(tag("wght"), weight),
                                      vp.Coordinate(tag("opsz"), optical)])
        position = vp(coordinates)
        args = skia.FontArguments()
        args.setVariationDesignPosition(position)
        return face.makeClone(args)

    def _paragraph(self, text, size, weight, spacing, width):
        style = tl.TextStyle()
        style.setFontSize(size)
        style.setLetterSpacing(spacing * size)
        style.setColor(skia.ColorWHITE)
        plain = text.replace("\n", "")
        if 0 not in self._covers.unicharsToGlyphs([ord(c) for c in plain] or [32]):
            fonts = self._inter
            style.setFontFamilies([f"Inter{weight}-{32 if size > 20 else 14}"])
        else:
            fonts = self._system
            style.setFontFamilies(["Segoe UI"])
            style.setFontStyle(skia.FontStyle(weight, 5, skia.FontStyle.kUpright_Slant))
        paragraph = tl.ParagraphStyle()
        paragraph.setTextStyle(style)
        builder = tl.ParagraphBuilder.make(paragraph, fonts, self._unicode)
        builder.pushStyle(style)
        builder.addText(text)
        built = builder.Build()
        built.layout(width)
        return built

    def line(self, text, size, weight=500, spacing=-0.02):
        """One line."""
        def make():
            p = self._paragraph(" ".join(text.split()), size, weight, spacing, 5000)
            return self.sheet.add(math.ceil(p.LongestLine) + 2, math.ceil(p.Height) + 2,
                                  lambda c: p.paint(c, 0, 0), p.AlphabeticBaseline)

        return self.sheet.get((text, size, weight, spacing), make)

    def title(self, text):
        """The big title: up to three lines, as large as fits. Returns its
        lines as (picture, x, y) and the height of all of them.

        The design has 98 px (32.7 here). Long words and long titles get
        smaller letters, so that whole words stay on one line.
        """
        def make():
            words = " ".join(text.split())
            for size in (32.7, 30, 27.5, 25, 23, 21, 19, 17.5, 16, 14.5, 13):
                width = 100 if size > 26 else 112
                p, lines, whole = self._set(words, size, width)
                # A title that is only long is cut off at the end instead of
                # getting tiny.
                if whole and (lines <= 3 or size <= 16):
                    break
            if lines > 3:
                p, lines = self._shorten(words, size, width)
            # The design sets the lines tighter than the font does.
            step = self._line_height(size, words)
            tight = size * 0.98 if step < size * 1.3 else step * 0.86
            # Some letters reach a little over their own edge, such as A and
            # Y, so there is room on the left as well.
            edge = math.ceil(size * 0.1)
            w, h = width + 8 + edge, math.ceil(step + size * 0.12)
            out = []
            for i in range(max(1, lines)):
                def draw(c, top=size * 0.06 - i * step):
                    c.clipRect(skia.Rect.MakeWH(w, h))
                    p.paint(c, edge, top)
                out.append((self.sheet.add(w, h, draw), -edge, i * tight - size * 0.06))
            return out, tight * lines + (step - tight) / 2

        return self.sheet.get(("title", text), make)

    def _line_height(self, size, text):
        return self._paragraph(text[:1] or "x", size, 600, 0, 5000).Height

    def _set(self, text, size, width):
        """Breaks a title into lines. Returns the paragraph, how many lines it
        has, and whether all words stayed whole.

        Skia does this too, but with letters as close together as these it
        takes some words for shorter than they are, and then puts their last
        letter on the next line. So it only does it for scripts that do not
        have spaces between their words, or for a word that is too long.
        """
        spacing = -0.045 if size > 24 else -0.035

        def fits(line):
            return self._paragraph(line, size, 600, spacing, 5000).LongestLine <= width

        words = text.split()
        whole = all(fits(word) for word in words)
        if whole:
            lines = []
            for word in words:
                if lines and fits(lines[-1] + " " + word):
                    lines[-1] += " " + word
                else:
                    lines.append(word)
            return self._paragraph("\n".join(lines), size, 600, spacing, 5000), len(lines), True
        p = self._paragraph(text, size, 600, spacing, width)
        spaceless = 0 in self._covers.unicharsToGlyphs([ord(c) for c in text])
        return p, round(p.Height / self._line_height(size, text)), spaceless and p.MinIntrinsicWidth <= width

    def _shorten(self, text, size, width):
        low, high = 1, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            if self._set(text[:middle].rstrip() + "…", size, width)[1] <= 3:
                low = middle
            else:
                high = middle - 1
        p, lines, _ = self._set(text[:low].rstrip() + "…", size, width)
        return p, min(3, lines)


# ------------------------------------------------------------------- canvas

class Canvas:
    """Collects what is to be drawn, and has the graphics card draw it all at
    once, in the same order.

    Each part has 20 numbers: its box (x, y, width, height), where its picture
    comes from, colour and strength, shape (corner radius, softness, thickness
    of a frame, kind) and four more that depend on the kind.
    """

    def __init__(self, gpu):
        self.gpu, self.gl = gpu, gpu.gl
        self.program = Program(self.gl, shaders.FLAT_VS, shaders.FLAT_FS)
        self.array = self.gl.vertex_array(self.program.program, [])
        self.table = gpu.table((5, MAX_PARTS))
        self.sheet = Sheet(gpu)
        self.text = Text(self.sheet)
        self._icons = json.loads((ASSETS / "icons.json").read_text("utf-8"))
        self._layer_texture = gpu.texture((W, H))
        self._layer = self.gl.framebuffer(self._layer_texture)

        self._art = self._shelf(ART_SIZE, True)
        self._back = self._shelf(BACK_SIZE, False)
        self._slots = OrderedDict()         # name: number, the longest unused first

        self.parts = []
        self.steps = []                     # (where to draw, up to which part)

    def _shelf(self, size, mips):
        t = self.gl.texture_array((size, size, SLOTS), 4)
        t.repeat_x = t.repeat_y = False
        t.filter = (moderngl.LINEAR_MIPMAP_LINEAR if mips else moderngl.LINEAR, moderngl.LINEAR)
        if mips:
            t.build_mipmaps()
        return t

    def begin(self):
        self.parts.clear()
        self.steps.clear()
        self.sheet.tidy()

    def finish(self):
        """Draws everything on top of the picture that is there already."""
        self.steps.append((self.gpu.out, len(self.parts)))
        parts = np.array(self.parts[:MAX_PARTS], np.float32).reshape(-1, 20)
        if len(parts) == 0:
            return
        self.table.write(parts.tobytes(), viewport=(0, 0, 5, len(parts)))
        gl = self.gl
        gl.enable(gl.BLEND)
        first = 0
        for target, end in self.steps:
            count = min(end, len(parts)) - first
            if count <= 0:
                continue
            target.use()
            below = self.sheet.texture if target is self._layer else self._layer_texture
            for i, t in enumerate((self.table, self.sheet.texture, self._art, self._back, below)):
                t.use(i)
            self.program.set(uItems=0, uText=1, uArt=2, uBack=3, uLayer=4, uFirst=first)
            self.array.render(gl.TRIANGLE_STRIP, 4, instances=count)
            first += count
        gl.disable(gl.BLEND)

    @contextmanager
    def layer(self, alpha):
        """What is drawn inside is one thing, and fades as one thing. It has
        to begin with something that fills the whole screen."""
        self.steps.append((self.gpu.out, len(self.parts)))
        yield
        self.steps.append((self._layer, len(self.parts)))
        self.parts.append((0, 0, W, H, 0, 0, 0, 0, 1, 1, 1, alpha, 0, 0, 0, LAYER, 0, 0, 0, 0))

    # -- shapes

    def box(self, x, y, w, h, corner=0.0, rgb=WHITE, alpha=1.0, soft=0.0, frame=0.0):
        """soft: blurred by that much. frame: hollow, with an edge as thick as
        that. Both: a glow along the edge."""
        if alpha > 0.003:
            self.parts.append((x, y, w, h, 0, 0, 0, 0, *rgb, alpha,
                               min(corner, w / 2, h / 2), soft, frame, BOX, 0, 0, 0, 0))

    def circle(self, cx, cy, r, rgb=WHITE, alpha=1.0):
        self.box(cx - r, cy - r, 2 * r, 2 * r, r, rgb, alpha)

    def shade(self, alpha, rgb=(0.02, 0.02, 0.025)):
        self.box(0, 0, W, H, 0, rgb, alpha)

    def gradient(self, x, y, w, h, strengths, middle, rgb=BLACK, alpha=1.0, down=True):
        """strengths: at the beginning, in the middle and at the end."""
        if alpha > 0.003:
            self.parts.append((x, y, w, h, 0, 0, 0, 0, *rgb, alpha, 0, 0, 0, DOWN if down else ACROSS,
                               *strengths, middle))

    def bar(self, x, y, w, h, value, rgb=WHITE, alpha=1.0, track=0.18):
        self.box(x, y, w, h, h / 2, WHITE, track * alpha)
        filled = clamp(value) * w
        # What is shorter than its own round ends appears gradually.
        self.box(x, y, max(filled, h), h, h / 2, rgb, alpha * min(1.0, filled / h))

    def spectrum(self, heights, rgb, alpha):
        """Bars at the bottom, two pixels wide and four apart. heights: in
        pixels. This is where they pack best: JPEG works with blocks of 8
        pixels, and bars like these are a single number for it."""
        for i, h in enumerate(heights.tolist()):
            if h > 0.05:
                self.parts.append((4 * i + 1, H - h, 2, h, 0, 0, 0, 0, *rgb, alpha, 0, 0, 0, SPECTRUM,
                                   0, 0, 0, 0))

    # -- pictures

    def hang(self, name, art):
        """Makes a cover available. art: from picker_art(). Returns its number
        for art() and back()."""
        slot = self._slots.pop(name, None)
        if slot is None:
            slot = len(self._slots) if len(self._slots) < SLOTS else self._slots.popitem(last=False)[1]
            for shelf, size, data in ((self._art, ART_SIZE, art[0]), (self._back, BACK_SIZE, art[1])):
                shelf.write(data, viewport=(0, 0, slot, size, size, 1))
            self._art.build_mipmaps()
        self._slots[name] = slot
        return slot

    def art(self, slot, x, y, size, corner=0.0, alpha=1.0, light=1.0):
        """light: 0 makes it black."""
        if alpha > 0.003:
            self.parts.append((x, y, size, size, slot, 0, 0, 0, light, light, light, alpha,
                               min(corner, size / 2), 0, 0, ART, 0, 0, 0, 0))

    def back(self, slot, x, y, size, alpha=1.0, light=1.0):
        """The same cover, blurred."""
        if alpha > 0.003:
            self.parts.append((x, y, size, size, slot, 0, 0, 0, light, light, light, alpha,
                               0, 0, 0, BACK, 0, 0, 0, 0))

    def image(self, p, x, y, alpha=1.0, rgb=WHITE, scale=1.0, inside=None, soft=(0.0, 0.0, 1.0)):
        """A picture from the sheet. inside: only between these two x. soft:
        how much it fades there at the left and at the right, 0 to 1, and over
        which width."""
        if alpha > 0.003:
            more = (*inside, soft[2], 0) if inside else (0, 0, 0, 0)
            self.parts.append((x, y, p.w * scale, p.h * scale, p.x, p.y, p.w, p.h, *rgb, min(1.0, alpha),
                               soft[0], soft[1], 0, TEXT, *more))

    def icon(self, name, cx, cy, size=20, rgb=WHITE, alpha=1.0, scale=1.0):
        big = 2                 # made larger, so that it can grow

        def make():
            n = size * big
            svg = ("<svg xmlns='http://www.w3.org/2000/svg' width='{0}' height='{0}' viewBox='0 0 24 24' "
                   "fill='none' stroke='#fff' stroke-width='{1}' stroke-linecap='round' "
                   "stroke-linejoin='round'>{2}</svg>").format(n, 2.1, self._icons[name])
            dom = skia.SVGDOM.MakeFromStream(skia.MemoryStream(svg.encode()))
            dom.setContainerSize(skia.Size(n, n))
            return self.sheet.add(n, n, dom.render)

        s = size * scale
        self.image(self.sheet.get(("icon", name, size), make), cx - s / 2, cy - s / 2, alpha, rgb, scale / big)

    def label(self, text, x, cy, size=13, weight=500, rgb=WHITE, alpha=1.0, align="left", width=None,
              shift=0.0, spacing=-0.02):
        """One line of text, centred on height cy. If it is wider than width,
        it fades out at the right, and shift moves it to the left."""
        if not text or alpha <= 0.003:
            return
        p = self.text.line(text, size, weight, spacing)
        shown = min(p.w, width) if width else p.w
        left = x if align == "left" else x - shown if align == "right" else x - shown // 2
        # The middle of small letters is about a third above the baseline.
        top = cy + round(size * 0.36 - p.baseline)
        if width and p.w > width:
            soft = min(22.0, width * 0.16)
            self.image(p, left - shift, top, alpha, rgb, 1.0, (left, left + width),
                       (min(1.0, shift / soft), clamp((p.w - shift - width) / soft), soft))
        else:
            self.image(p, left, top, alpha, rgb)
