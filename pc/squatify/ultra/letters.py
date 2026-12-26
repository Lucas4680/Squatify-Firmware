"""The title of the song as something with a shape.

The letters are set like on a poster: heavy capitals in one to four lines, all
of them equally wide. The graphics card then works out how far every point is
from the edge of the nearest letter. With that, a world can give the letters
depth, let them glow, melt or burst.
"""

import math
import re

import moderngl
import numpy as np
import skia

from . import glsl

SIZE = 1024, 512                # of the picture with the distances
MAX_LETTERS = 48
WIDEST, NARROWEST = 3.2, 1.5    # shape of the whole title, width to height
CAPITAL = 0.727                 # height of a capital letter, as a part of the font size
GAP = 0.11                      # between two lines, as a part of the title's height
BORDER = 0.12                   # free room around it, the same

# Finds the nearest edge by asking ever closer neighbours what they know.
SEED = glsl.filter("""
out vec4 o;uniform sampler2D src;
void main(){float a=texture(src,vec2(v.x,1.-v.y)).r;o=a>.5?vec4(gl_FragCoord.xy,-1e4,-1e4):vec4(-1e4,-1e4,gl_FragCoord.xy);}
""")
FLOOD = glsl.filter("""
out vec4 o;uniform sampler2D src;uniform int uStep;
void main(){
  ivec2 p=ivec2(gl_FragCoord.xy),s=textureSize(src,0);vec4 best=vec4(-1e4);vec2 d=vec2(1e9);
  for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){
    ivec2 q=p+ivec2(x,y)*uStep;if(q.x<0||q.y<0||q.x>=s.x||q.y>=s.y)continue;
    vec4 c=texelFetch(src,q,0);vec2 a=c.xy-gl_FragCoord.xy,b=c.zw-gl_FragCoord.xy;
    if(dot(a,a)<d.x){d.x=dot(a,a);best.xy=c.xy;}if(dot(b,b)<d.y){d.y=dot(b,b);best.zw=c.zw;}
  }
  o=best;
}
""")
MEASURE = glsl.filter("""
out vec4 o;uniform sampler2D src;uniform float uScale;
void main(){vec4 c=texelFetch(src,ivec2(gl_FragCoord.xy),0);float a=length(c.xy-gl_FragCoord.xy),b=length(c.zw-gl_FragCoord.xy);
  o=vec4((a>0.?a-.5:.5-b)*uScale);}
""")


ASIAN = "\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\uff00-\uffef"    # Chinese, Japanese, Korean
GLUE = "\0"                     # at the beginning of what belongs to the word before it
LONG_WORD = 12


def pieces(word):
    """Long words may go on in the next line."""
    if re.search(f"[{ASIAN}]", word):
        if len(word) <= 5:
            return [word]
        # Japanese: a new thought mostly begins where the simple letters end.
        parts = re.findall("[^\u3040-\u309f]*[\u3040-\u309f]+|[^\u3040-\u309f]+", word)
        most = 6
    else:
        if len(word) <= LONG_WORD:
            return [word]
        parts, most = re.findall("[^-/]+[-/]*|[-/]+", word), 11
    out = []
    for part in parts:
        n = math.ceil(len(part) / most)
        out += [part[len(part) * i // n:len(part) * (i + 1) // n] for i in range(n)]
    return [out[0]] + [GLUE + x for x in out[1:]]


def joined(words):
    return " ".join(words).replace(" " + GLUE, "").replace(GLUE, "")


def lines_of(words):
    """Splits the words so that the poster gets a good shape: not too flat,
    no lines that would have to be tiny next to the others."""
    words = [piece for word in words for piece in pieces(word)]
    count = len(words)
    best, found = 1e9, [words]
    for cuts in range(1 << min(count - 1, 9)):
        lines, line = [], [words[0]]
        for i, word in enumerate(words[1:]):
            if cuts >> i & 1:
                lines.append(line)
                line = []
            line.append(word)
        lines.append(line)
        if len(lines) > 4:
            continue
        lengths = [max(1.5, len(x) + 0.7 * len(re.findall(f"[{ASIAN}]", x))) for x in map(joined, lines)]
        # A line as wide as the poster is 1 / length high.
        height = sum(1.45 / n for n in lengths) + GAP * (len(lines) - 1)
        shape = 1 / height
        bad = (abs(math.log(shape / 2.1)) * 1.6 + 0.55 * math.log(max(lengths) / min(lengths))
               + (3 if shape > WIDEST * 1.6 else 0))
        if bad < best:
            best, found = bad, lines
    return [joined(x) for x in found]


class Letters:
    def __init__(self, gpu, text):
        """text: the Text of paint.py, which knows the fonts."""
        self.gpu, self.gl, self.text = gpu, gpu.gl, text
        self.shape = gpu.texture(SIZE, "f2", components=1)
        self._target = self.gl.framebuffer(self.shape)
        self._ink = gpu.texture(SIZE, "f1", components=1)
        self._flood = [gpu.target(SIZE, "f4") for _ in range(2)]
        for t, _ in self._flood:
            t.filter = moderngl.NEAREST, moderngl.NEAREST
        self.p_seed, self.v_seed = gpu.quad(glsl.FULL_VS, SEED)
        self.p_flood, self.v_flood = gpu.quad(glsl.FULL_VS, FLOOD)
        self.p_measure, self.v_measure = gpu.quad(glsl.FULL_VS, MEASURE)
        self.now = None
        self.words = (1.0, 1.0, 1.0, 0.0)           # for uWords
        self.boxes = np.zeros((MAX_LETTERS, 4), np.float32)
        self.set("Squatify")

    def set(self, title):
        """Takes effect at once. Takes about 10 ms, so only call it when
        nobody looks."""
        if title == self.now:
            return
        self.now = title
        words = self._shorter(title).upper().split() or ["SQUATIFY"]
        try:
            ink, scale, boxes, wide = self._draw(lines_of(words))
        except Exception:                           # a script the font system cannot handle
            ink, scale, boxes, wide = self._draw(["SQUATIFY"])
        self.boxes[:] = 0
        self.boxes[:len(boxes)] = boxes
        self.words = wide, SIZE[0] * scale / 2, SIZE[1] * scale / 2, float(len(boxes))
        self.measure(ink, self._target, scale)

    @staticmethod
    def _shorter(title):
        """At most what can be read in a moment."""
        words = title.split()
        whole = len(words)
        while len(words) > 1 and (len(" ".join(words)) > 40 or len("".join(words)) > MAX_LETTERS):
            words.pop()
        short = " ".join(words)[:MAX_LETTERS]
        if len(words) < whole:                      # no open bracket or dash at the end
            short = re.sub(r"\s*[(\[][^)\]]*$", "", short).rstrip(" -–&,:") or short
        return short

    def _draw(self, lines):
        """Returns the picture of the title, the size of one pixel measured in
        titles, and where the letters are."""
        w, h = SIZE
        big = 200.0
        set_ = [self.text._paragraph(line, big, 900, -0.03, 5000) for line in lines]
        widths = [max(1.0, p.LongestLine) for p in set_]
        # Each line gets as large as it takes to be 1 wide, and that decides
        # the height. Short lines next to long ones are held back a little.
        sizes = [big / x for x in widths]
        limit = 2.6 * min(sizes)
        sizes = [min(s, limit) for s in sizes]
        height = sum(s * CAPITAL for s in sizes)
        height += GAP * height * (len(lines) - 1)
        wide = 1 / height
        if wide < NARROWEST:                        # very tall: it may be
            wide = max(wide, 0.6)
        # Now with a height of 1, and the border.
        k = min((w - 4) / (1 / height + 2 * BORDER), (h - 4) / (1 + 2 * BORDER))
        pixels = np.zeros((h, w, 4), np.uint8)
        info = skia.ImageInfo.Make(w, h, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
        canvas = skia.Surface.MakeRasterDirect(info, pixels).getCanvas()
        y = h / 2 - k / 2
        boxes = []
        for line, p, size, width in zip(lines, set_, sizes, widths):
            size, tall = size / height * k, size / height * k * CAPITAL
            s = size / big
            left = w / 2 - width * s / 2
            top = y + tall - p.AlphabeticBaseline * s
            canvas.save()
            canvas.translate(left, top)
            canvas.scale(s, s)
            p.paint(canvas, 0, 0)
            canvas.restore()
            boxes += self._boxes(line, big, left, y, s, tall)
            y += tall + GAP * k
        ink = pixels[..., 3].copy()

        # Where exactly is the ink of each letter?
        found = []
        for x0, y0, x1, y1 in boxes:
            a, b = max(0, int(x0 - 2)), min(w, int(x1 + 3))
            c, d = max(0, int(y0 - 0.3 * (y1 - y0))), min(h, int(y1 + 0.25 * (y1 - y0)))
            part = ink[c:d, a:b] > 127
            if part.any():
                rows, columns = np.flatnonzero(part.any(1)), np.flatnonzero(part.any(0))
                found.append((a + columns[0], c + rows[0], a + columns[-1] + 1, c + rows[-1] + 1))
        out = [((x0 + x1) / 2 / k - w / 2 / k, h / 2 / k - (y0 + y1) / 2 / k, (x1 - x0) / 2 / k, (y1 - y0) / 2 / k)
               for x0, y0, x1, y1 in found[:MAX_LETTERS]]
        return ink, 1 / k, np.array(out or [(0, 0, 0.5, 0.5)], np.float32), 1 / height

    def _boxes(self, line, big, left, y, s, tall):
        """Roughly where each letter is: from the width of what is before it."""
        out, last = [], 0.0
        for i, c in enumerate(line):
            end = self.text._paragraph(line[:i + 1], big, 900, -0.03, 5000).LongestLine
            if not c.isspace():
                out.append((left + last * s, y, left + end * s, y + tall))
            last = end
        return out

    def measure(self, ink, target, scale):
        """ink: SIZE pixels, white where a shape is, the top line first. Puts
        the distance to the nearest edge into target, for pixels that are as
        large as scale."""
        gl = self.gl
        self._ink.write(ink.tobytes())
        gl.disable(gl.BLEND)
        (a, to_a), (b, to_b) = self._flood
        to_a.use()
        self._ink.use(0)
        self.p_seed.set(src=0)
        self.v_seed.render(gl.TRIANGLES, 3)
        step = max(SIZE) // 2
        while step:
            to_b.use()
            a.use(0)
            self.p_flood.set(src=0, uStep=step)
            self.v_flood.render(gl.TRIANGLES, 3)
            (a, to_a), (b, to_b) = (b, to_b), (a, to_a)
            step //= 2
        target.use()
        a.use(0)
        self.p_measure.set(src=0, uScale=scale)
        self.v_measure.render(gl.TRIANGLES, 3)
