"""Everything on the screen except the visualizer itself.

Text, progress bar, spectrum, the overlays for the front buttons, the
settings and the playlist picker. Positions are real screen pixels, 320 x 240.
The design was made at three times that size, hence the divisions by 3.

The front buttons sit in a column left of the screen, so whatever belongs to
a button is drawn at the height of that button.
"""

import json
import math
from collections import OrderedDict

import numpy as np
import skia
from PIL import Image, ImageFilter

from .config import ASSETS

W, H = 320, 240
ROWS = (30, 90, 150, 210)           # height of the four front buttons

WHITE = (1.0, 1.0, 1.0)
GREY = (0.68, 0.69, 0.71)

tl = skia.textlayout


def _argb(rgb, alpha=1.0):
    r, g, b = (int(max(0, min(1, c)) * 255 + 0.5) for c in rgb)
    return skia.ColorSetARGB(int(max(0, min(1, alpha)) * 255 + 0.5), r, g, b)


def _paint(rgb=WHITE, alpha=1.0, **kw):
    return skia.Paint(AntiAlias=True, Color=_argb(rgb, alpha), **kw)


def _rrect(x, y, w, h, r):
    return skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r)


def _gradient(p0, p1, stops):
    """stops: (position, rgb, alpha), ..."""
    return skia.GradientShader.MakeLinear(
        [skia.Point(*p0), skia.Point(*p1)],
        [_argb(rgb, a) for _, rgb, a in stops], [float(p) for p, _, _ in stops])


def to_skia(image):
    data = np.ascontiguousarray(np.asarray(image.convert("RGBA")))
    return skia.Image.fromarray(data, colorType=skia.kRGBA_8888_ColorType, copy=True)


class Cache(OrderedDict):
    """Keeps the most recently used results."""

    def __init__(self, size):
        super().__init__()
        self.size = size

    def fetch(self, key, make):
        if key in self:
            self.move_to_end(key)
            return self[key]
        value = self[key] = make()
        if len(self) > self.size:
            self.popitem(last=False)
        return value


# --------------------------------------------------------------------- text

class Text:
    """Text as ready-made pictures: the same words are drawn every frame."""

    def __init__(self):
        face = skia.Typeface.MakeFromFile(str(ASSETS / "Inter.ttf"))
        self._covers = face
        self._unicode = skia.Unicodes.ICU.Make()
        provider = tl.TypefaceFontProvider()
        for weight in (400, 500, 600):
            for optical in (14, 32):
                provider.registerTypeface(self._instance(face, weight, optical),
                                          skia.String(f"Inter{weight}-{optical}"))
        self._inter = tl.FontCollection()
        self._inter.setDefaultFontManager(provider)
        # Windows' own fonts for the scripts Inter does not have.
        self._system = tl.FontCollection()
        self._system.setDefaultFontManager(skia.FontMgr.RefDefault())
        self._cache = Cache(160)

    @staticmethod
    def _instance(face, weight, optical):
        vp = skia.FontArguments.VariationPosition

        def tag(name):
            return int.from_bytes(name.encode(), "big")

        args = skia.FontArguments()
        position = vp(vp.Coordinates([vp.Coordinate(tag("wght"), weight),
                                      vp.Coordinate(tag("opsz"), optical)]))
        args.setVariationDesignPosition(position)
        return face.makeClone(args)

    def _paragraph(self, text, size, weight, spacing, width, align, rgb):
        style = tl.TextStyle()
        style.setFontSize(size)
        style.setLetterSpacing(spacing * size)
        style.setColor(_argb(rgb))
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
        paragraph.setTextAlign({"left": tl.TextAlign.kLeft, "center": tl.TextAlign.kCenter,
                                "right": tl.TextAlign.kRight}[align])
        builder = tl.ParagraphBuilder.make(paragraph, fonts, self._unicode)
        builder.pushStyle(style)
        builder.addText(text)
        built = builder.Build()
        built.layout(width)
        return built

    def line(self, text, size, weight=500, spacing=-0.02, rgb=WHITE):
        """One line. Returns (picture, width, baseline)."""
        text = " ".join(text.split())
        rgb = tuple(round(float(v), 2) for v in rgb)

        def make():
            p = self._paragraph(text, size, weight, spacing, 5000, "left", rgb)
            width = math.ceil(p.LongestLine) + 2
            surface = skia.Surface(max(1, width), math.ceil(p.Height) + 2)
            p.paint(surface.getCanvas(), 0, 0)
            return surface.makeImageSnapshot(), width, p.AlphabeticBaseline

        return self._cache.fetch(("line", text, size, weight, spacing, rgb), make)

    def title(self, text, rgb=WHITE):
        """The big title: up to three lines, as large as fits.

        The design has 98 px (32.7 here). Long words and long titles get
        smaller letters, so that whole words stay on one line.
        """
        text = " ".join(text.split())
        rgb = tuple(round(float(v), 2) for v in rgb)

        def make():
            best = None
            for size in (32.7, 30, 27.5, 25, 23, 21, 19, 17.5, 16):
                width = 100 if size > 26 else 112
                p = self._paragraph(text, size, 600, -0.045 if size > 24 else -0.035, width, "left", rgb)
                lines = round(p.Height / (p.Height if p.LongestLine == 0 else self._line_height(size, text)))
                best = (p, size, width, lines)
                if p.MinIntrinsicWidth <= width and lines <= 3:
                    break
            p, size, width, lines = best
            if lines > 3:
                p, lines = self._shorten(text, size, width, rgb)
            # The design sets the lines tighter than the font does.
            step = self._line_height(size, text)
            tight = size * 0.98 if step < size * 1.3 else step * 0.86
            surface = skia.Surface(width + 8, math.ceil(tight * lines + size * 0.42))
            canvas = surface.getCanvas()
            for i in range(lines):
                canvas.save()
                canvas.translate(0, i * (tight - step))
                canvas.clipRect(skia.Rect.MakeXYWH(0, i * step - size * 0.06, width + 8, step + size * 0.12))
                p.paint(canvas, 0, 0)
                canvas.restore()
            return surface.makeImageSnapshot(), tight * lines + (step - tight) / 2

        return self._cache.fetch(("title", text, rgb), make)

    def _line_height(self, size, text):
        return self._paragraph(text[:1] or "x", size, 600, 0, 5000, "left", WHITE).Height

    def _shorten(self, text, size, width, rgb):
        step = self._line_height(size, text)
        low, high = 1, len(text)
        while low < high:
            middle = (low + high + 1) // 2
            p = self._paragraph(text[:middle].rstrip() + "…", size, 600, -0.035, width, "left", rgb)
            if round(p.Height / step) <= 3:
                low = middle
            else:
                high = middle - 1
        p = self._paragraph(text[:low].rstrip() + "…", size, 600, -0.035, width, "left", rgb)
        return p, min(3, round(p.Height / step))


# ----------------------------------------------------------------------- UI

class Canvas:
    """Draws onto the picture that came from the graphics card."""

    def __init__(self):
        self.text = Text()
        self._icons = {k: v for k, v in json.loads((ASSETS / "icons.json").read_text("utf-8")).items()}
        self._cache = Cache(200)
        self.pixels = np.zeros((H, W, 4), np.uint8)
        info = skia.ImageInfo.Make(W, H, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
        self.surface = skia.Surface.MakeRasterDirect(info, self.pixels)
        self.c = self.surface.getCanvas()

    def begin(self, pixels=None):
        if pixels is None:
            self.pixels[:] = (0, 0, 0, 255)
        else:
            self.pixels[:] = pixels
            self.pixels[..., 3] = 255

    def finish(self):
        self.surface.flushAndSubmit()
        return self.pixels

    # -- small helpers

    def image(self, picture, x, y, alpha=1.0, w=None, h=None):
        if alpha <= 0.003:
            return
        paint = skia.Paint(Alphaf=min(1.0, alpha), AntiAlias=True)
        sampling = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
        if w is None:
            self.c.drawImage(picture, x, y, sampling, paint)
        else:
            self.c.drawImageRect(picture, skia.Rect.MakeXYWH(x, y, w, h or w), sampling, paint)

    def icon(self, name, cx, cy, size=20, rgb=WHITE, alpha=1.0):
        def make():
            svg = ("<svg xmlns='http://www.w3.org/2000/svg' width='{0}' height='{0}' viewBox='0 0 24 24' "
                   "fill='none' stroke='#fff' stroke-width='{1}' stroke-linecap='round' "
                   "stroke-linejoin='round'>{2}</svg>").format(size, 2.1, self._icons[name])
            surface = skia.Surface(size, size)
            dom = skia.SVGDOM.MakeFromStream(skia.MemoryStream(svg.encode()))
            dom.setContainerSize(skia.Size(size, size))
            dom.render(surface.getCanvas())
            return surface.makeImageSnapshot()

        picture = self._cache.fetch(("icon", name, size), make)
        paint = skia.Paint(ColorFilter=skia.ColorFilters.Blend(_argb(rgb, 1), skia.BlendMode.kSrcIn),
                           Alphaf=max(0.0, min(1.0, alpha)))
        self.c.drawImage(picture, round(cx - size / 2), round(cy - size / 2), skia.SamplingOptions(), paint)

    def label(self, text, x, cy, size=13, weight=500, rgb=WHITE, alpha=1.0, align="left", width=None):
        """One line of text, centred on height cy. Fades out at the right if
        it is wider than width."""
        if not text or alpha <= 0.003:
            return 0
        picture, w, baseline = self.text.line(text, size, weight, rgb=rgb)
        shown = min(w, width) if width else w
        left = x if align == "left" else x - shown if align == "right" else x - shown / 2
        # The middle of small letters is about a third above the baseline.
        top = round(cy + size * 0.36 - baseline)
        left = round(left)
        if width and w > width:
            self.c.saveLayer(skia.Rect.MakeXYWH(left, top, width, picture.height()), None)
            self.image(picture, left, top, alpha)
            fade = _gradient((left + width - 16, 0), (left + width, 0), ((0, WHITE, 1), (1, WHITE, 0)))
            self.c.drawPaint(skia.Paint(Shader=fade, BlendMode=skia.BlendMode.kDstIn))
            self.c.restore()
        else:
            self.image(picture, left, top, alpha)
        return shown

    def shade(self, alpha):
        if alpha > 0.003:
            self.c.drawPaint(_paint((0.02, 0.02, 0.025), alpha))

    def bar(self, x, y, w, h, value, rgb=WHITE, alpha=1.0, track=0.18):
        self.c.drawRRect(_rrect(x, y, w, h, h / 2), _paint(WHITE, track * alpha))
        filled = max(0.0, min(1.0, value)) * w
        if filled > 0:
            self.c.save()
            self.c.clipRRect(_rrect(x, y, w, h, h / 2), True)
            self.c.drawRRect(_rrect(x, y, max(filled, h), h, h / 2), _paint(rgb, alpha))
            self.c.restore()

    # ------------------------------------------------------ playback screen

    def spectrum(self, heights, alpha=1.0):
        """Thin bars along the bottom, behind the progress bar."""
        n = len(heights)
        tall = np.maximum(1.0, heights * 70)
        for strength, extra in ((0.22, 0.0), (0.13, 0.45)):
            path = skia.Path()
            for i in range(n):
                h = tall[i] * (1 - extra)
                if h > 0.5:
                    path.addRect(skia.Rect.MakeXYWH(i * 3, H - h, 2, h))
            # Drawn twice, the second time shorter: brighter towards the foot.
            self.c.drawPath(path, skia.Paint(Color=_argb(WHITE, strength * alpha)))

    def now_playing(self, title, artist, artist_rgb, alpha=1.0, ghost=0.0, ghost_rgb=(WHITE, WHITE)):
        """Title and artist, bottom left. ghost: how far the coloured shadows
        of the title jump out on a big hit."""
        x = 52 / 3
        if title:
            picture, height = self.text.title(title)
            y = round(158 - height)
            ghost = round(ghost * 2 / 3) / 2
            if ghost:
                for rgb, side, a in ((ghost_rgb[0], ghost, 0.75), (ghost_rgb[1], -ghost, 0.7)):
                    tinted, _ = self.text.title(title, rgb)
                    self.image(tinted, x + side, y, a * alpha)
            self.image(picture, x, y, alpha)
        if artist:
            self.label(artist, x, 179, 15.3, 500, artist_rgb, alpha, width=133)

    def progress(self, value, alpha=1.0):
        if value is not None:
            self.bar(52 / 3, 218, W - 104 / 3, 4, value, alpha=alpha)

    def paused(self, alpha, cx, cy):
        if alpha > 0.01:
            self.c.drawCircle(cx, cy, 21, _paint((0, 0, 0), 0.55 * alpha))
            self.icon("pause", cx, cy, 24, alpha=alpha)

    def volume(self, value, muted, alpha):
        """Takes the place of the progress bar while the knob is turned."""
        if alpha <= 0.01:
            return
        shade = _gradient((0, 178), (0, 240), ((0, (0, 0, 0), 0), (0.45, (0, 0, 0), 0.6), (1, (0, 0, 0), 0.75)))
        self.c.drawRect(skia.Rect.MakeXYWH(0, 178, W, 62), skia.Paint(Shader=shade, Alphaf=alpha))
        self.icon("mute" if muted else "volume", 27, 220, 20, alpha=alpha)
        self.bar(46, 217, 218, 6, 0 if muted else value, alpha=alpha, track=0.25)
        self.label(f"{round(value * 100)}", W - 17, 220, 16, 600, alpha=alpha, align="right")

    def rail(self, rows, alpha, accent):
        """What the four front buttons do. rows: (icon, name, state, on)."""
        if alpha <= 0.01:
            return
        shade = _gradient((0, 0), (215, 0), ((0, (0.02, 0.02, 0.03), 0.93), (0.55, (0.02, 0.02, 0.03), 0.82),
                                             (1, (0.02, 0.02, 0.03), 0)))
        self.c.drawRect(skia.Rect.MakeXYWH(0, 0, 215, H), skia.Paint(Shader=shade, Alphaf=alpha))
        for cy, (icon, name, state, on) in zip(ROWS, rows):
            self.icon(icon, 27, cy, 22, accent if on else WHITE, alpha * (1 if on or on is None else 0.62))
            if state:
                self.label(name, 48, cy - 8, 14, 600, alpha=alpha)
                self.label(state, 48, cy + 9, 12, 500, accent if on else GREY, alpha)
            else:
                self.label(name, 48, cy, 14, 600, alpha=alpha)

    def settings(self, rows, selected, alpha, accent):
        """rows: (icon, name, value 0 to 1 or None, text)."""
        if alpha <= 0.01:
            return
        self.shade(0.72 * alpha)
        for i, (cy, (icon, name, value, text)) in enumerate(zip(ROWS, rows)):
            here = i == selected
            a = alpha * (1 if here or value is None else 0.55)
            self.icon(icon, 27, cy, 22, accent if here else WHITE, a)
            if value is None:
                self.label(name, 48, cy, 15, 600, alpha=a)
                continue
            self.label(name, 48, cy - 9, 15, 600, alpha=a)
            self.label(text, W - 18, cy - 9, 14, 500, WHITE if here else GREY, a, "right")
            self.bar(48, cy + 8, W - 66, 5, value, accent if here else WHITE, a, 0.22)

    def toast(self, text, alpha):
        if alpha <= 0.01 or not text:
            return
        _, w, _ = self.text.line(text, 12.5, 500)
        w = min(w, W - 40)
        x = (W - w) / 2
        self.c.drawRRect(_rrect(x - 12, 190, w + 24, 24, 12), _paint((0.09, 0.09, 0.11), 0.92 * alpha))
        self.label(text, x, 202, 12.5, 500, alpha=alpha, width=W - 40)

    # -------------------------------------------------------------- picker

    ART = 64
    COLUMNS = (71, 167, 263)        # middle of each column
    PAGE = 6

    def picker(self, items, selected, page_pos, art, m, pulse, look, alpha, loading):
        """The playlists and artists, six per page, two rows of three.

        page_pos moves smoothly from page to page. art(item) returns
        (picture, blurred picture) or None while it is loading. pulse is a
        slow measure of the music, 0 to 1.
        """
        c = self.c
        c.saveLayerAlpha(None, int(255 * alpha))
        c.drawPaint(_paint((0.045, 0.045, 0.055)))

        if not items:
            self.icon("music", W / 2, 96, 34, alpha=0.5)
            self.label("Loading your library" if loading else "No playlists or artists found",
                       W / 2, 132, 15, 600, align="center")
            if not loading:
                self.label("Follow some in Spotify", W / 2, 152, 12.5, 500, GREY, align="center")
        else:
            backdrop = art(items[selected])
            if backdrop:
                drift = math.sin(m.T * 0.35) * 7
                self.image(backdrop[1], -30 + drift, -70, 0.62 + 0.10 * pulse, 380)
            shade = _gradient((0, 0), (0, H), ((0, (0, 0, 0), 0.38), (0.6, (0, 0, 0), 0.52), (1, (0, 0, 0), 0.74)))
            c.drawPaint(skia.Paint(Shader=shade))

            pages = (len(items) + self.PAGE - 1) // self.PAGE
            for page in range(max(0, math.floor(page_pos)), min(pages, math.floor(page_pos) + 2)):
                offset = (page - page_pos) * H
                if abs(offset) >= H - 0.5:
                    continue
                for slot in range(self.PAGE):
                    i = page * self.PAGE + slot
                    if i < len(items) and i != selected:
                        self._tile(items[i], slot, offset, False, art, m, pulse, look)
            page, slot = divmod(selected, self.PAGE)
            offset = (page - page_pos) * H
            if abs(offset) < H:
                self._tile(items[selected], slot, offset, True, art, m, pulse, look)

            if pages > 1:
                gap = min(11, 150 / pages)
                top = H / 2 - gap * (pages - 1) / 2
                for p in range(pages):
                    near = max(0.0, 1 - abs(p - page_pos))
                    c.drawCircle(314, top + p * gap, 1.6 + 0.8 * near, _paint(WHITE, 0.32 + 0.68 * near))

            here = selected // self.PAGE
            self.icon("up", 11, ROWS[0], 16, alpha=0.8 if here > 0 else 0.22)
            self.icon("down", 11, ROWS[1], 16, alpha=0.8 if here < pages - 1 else 0.22)
        self.icon("back", 11, ROWS[3], 16, alpha=0.8)
        c.restore()

    def _tile(self, item, slot, offset, chosen, art, m, pulse, look):
        c = self.c
        cx = self.COLUMNS[slot % 3]
        cy = (45 if slot < 3 else 160) + offset
        size = self.ART * (1.07 if chosen else 1.0)
        half = size / 2
        round_ = item.kind == "artist"
        radius = half if round_ else 9
        shape = _rrect(cx - half, cy - half, size, size, radius)

        if chosen:
            # A quiet relative of the visualizer's ring: glow and three
            # coloured layers that follow the bass.
            glow = skia.Paint(AntiAlias=True, Color=_argb(look.layers[2], 0.50 + 0.35 * pulse),
                              MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 7 + 4 * pulse))
            c.drawRRect(_rrect(cx - half - 3, cy - half - 3, size + 6, size + 6, radius + 3), glow)
            for k, grow in ((3, 5.4 + 2.6 * pulse), (1, 3.6 + 1.5 * pulse)):
                c.drawRRect(_rrect(cx - half - grow, cy - half - grow, size + 2 * grow, size + 2 * grow,
                                   radius + grow), _paint(look.layers[k], 0.9))
            c.drawRRect(_rrect(cx - half - 2, cy - half - 2, size + 4, size + 4, radius + 2), _paint(look.hot))

        pictures = art(item)
        c.save()
        c.clipRRect(shape, True)
        if pictures:
            self.image(pictures[0], cx - half, cy - half, 1.0, size)
        else:
            c.drawPaint(_paint((0.17, 0.17, 0.19)))
            self.icon("person" if round_ else "music", cx, cy, 24, alpha=0.45)
        if not chosen:
            c.drawPaint(_paint((0, 0, 0), 0.28))
        c.restore()

        y = cy + self.ART / 2 + 14
        width = 92
        name_alpha = 1.0 if chosen else 0.78
        picture, w, _ = self.text.line(item.name, 12.5, 600)
        if chosen and w > width:
            # Too long: slides back and forth, with a rest at both ends.
            way = w - width
            t = (item.shown_for % (2 * way / 22 + 3.0)) if item.shown_for else 0
            shift = min(way, max(0, (t - 1.0) * 22))
            if t > 2.0 + way / 22:
                shift = max(0, way - (t - 2.0 - way / 22) * 22)
            c.save()
            c.clipRect(skia.Rect.MakeXYWH(cx - width / 2, y - 11, width, 22))
            self.label(item.name, cx - width / 2 - shift, y, 12.5, 600, align="left")
            c.restore()
        else:
            self.label(item.name, cx, y, 12.5, 600, alpha=name_alpha, align="center", width=width)
        self.label(item.subtitle, cx, y + 14, 11, 500, (0.74, 0.75, 0.78), name_alpha, "center", width)


def picker_art(image, size=128):
    """Prepare a cover for the picker: the picture and a blurred backdrop."""
    image = square(image)
    back = image.resize((64, 64), Image.BILINEAR).transpose(Image.FLIP_LEFT_RIGHT)
    back = back.filter(ImageFilter.GaussianBlur(5))
    return to_skia(image.resize((size, size), Image.LANCZOS)), to_skia(back)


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
