"""The big picture: the ring that dances to the music, and the record.

Both come from the design and use its 960 x 720 coordinates. The graphics card
does nearly all of the drawing (see shaders.py). What is worked out here is
how things move: every movement depends on the time only, never on how many
pictures there were, so it is just as smooth at any speed.
"""

import math

import moderngl
import numpy as np
from PIL import Image

from . import shaders
from .audio import BANDS
from .gpu import Gpu, H, Program, W
from .mega import Mega
from .motion import Follower, Spring, clamp, mix, smooth

BIG = 640, 480                              # shapes and the finished picture
FLOW = 480, 360                             # the flowing glow

TAU = 2 * math.pi
HALF = 128                                  # points along half of the ring; the rest is its mirror
BARS = 192
MAX_SPARKS = 420                            # three times as many on a big drop
MAX_LINES = 3600

RING = 706, 284, 246                        # middle and radius
RECORD = 770, 200, 466
LABEL = 237                                 # the cover in the middle of the record
TURN = TAU / 16                             # the record needs 16 s for a turn
LAMP = -2.86                                # where its light comes from


def _hash(n):
    s = math.sin(n * 127.1 + 311.7) * 43758.5453
    return s - math.floor(s)


class Visualizer:
    def __init__(self, gpu=None, strobe=False):
        self.gpu = gpu = gpu or Gpu()
        self.gl = gl = gpu.gl
        self.p_ring, self.v_ring = gpu.full_screen(shaders.RING)
        self.p_flow, self.v_flow = gpu.full_screen(shaders.FLOW)
        self.p_soft, self.v_soft = gpu.full_screen(shaders.SOFT)
        self.p_main, self.v_main = gpu.full_screen(shaders.MAIN)
        self.p_shrink, self.v_shrink = gpu.full_screen(shaders.SHRINK)
        self.p_mega, self.v_mega = gpu.full_screen(shaders.MEGA)
        self.p_line = Program(gl, shaders.LINE_VS, shaders.LINE_FS)
        self.lines = gl.buffer(reserve=MAX_LINES * 36, dynamic=True)
        self.v_line = gl.vertex_array(self.p_line.program,
                                      [(self.lines, "4f 1f 4f /i", "ends", "width", "col")])
        self.p_orbit = Program(gl, shaders.ORBIT_VS, shaders.ORBIT_FS)
        self.v_orbit = gl.vertex_array(self.p_orbit.program, [])

        self.t_geo = gpu.texture(BIG, "f1", True)
        self.t_flow = [gpu.texture(FLOW, "f2", True) for _ in range(2)]
        self.t_soft = [gpu.texture((W, H), "f2") for _ in range(2)]
        self.t_big = gpu.texture(BIG)
        self.f_geo = gl.framebuffer(self.t_geo)
        self.f_flow = [gl.framebuffer(t) for t in self.t_flow]
        self.f_soft = gl.framebuffer(self.t_soft)
        self.f_big = gl.framebuffer(self.t_big)
        for f in (self.f_geo, *self.f_flow):
            f.clear()

        # Numbers for the shaders: the outline of the ring at seven points in
        # time, the bars around it, and the spectrum.
        self.t_prof = gpu.table((HALF + 1, 7), 1, True)
        self.t_bars = gpu.table((BARS, 2))
        self.t_spec = gpu.table((BANDS, 1), 1, True)

        # -- the music, evened out
        self.spec = Follower(np.zeros(BANDS), 0.016, 0.100)
        self.outline = Follower(np.zeros(HALF + 1), 0.010, 0.022)
        self.peak = np.zeros(BANDS)
        self.past = np.zeros((40, HALF + 1), np.float32)    # outlines, the newest first
        self.past_at = np.arange(40) * -0.02                # and their times
        self.loud, self.quiet = Follower(0.0, 0.08, 0.35), Follower(1.0, 0.05, 0.05)
        self.squeeze = Spring(1.0, 0.16)
        self.way = Spring(1.0, 1.2)                         # which way it swirls
        self.kal = Follower(0.0, 0.2, 0.2)
        self.push = Spring(0.0, 0.19, 0.62), Spring(0.0, 0.19, 0.62)
        self.last_kick = self.last_snare = self.last_push = -1
        self.last_drop = 99.0
        # Sparks: x, y, vx, vy, age, life, width, phase, pull, r, g, b
        self.sp = np.zeros((0, 12), np.float32)
        self.rnd = np.random.default_rng(1)
        self.x, self.y, self.radius = RING  # where the cover is
        self.words = 0.0                    # how hard the title flinches
        self.light = 0.0                    # for the light in the speaker

        self.mega = Mega(strobe)

        # -- ring or record
        self.view = Spring(0.0, 0.85, 0.06)
        self.spin = Spring(0.0, 1.1)        # angle of the cover
        self.glow = 1.0

        # -- the cover, and the one before it
        self.covers = []
        self.newest = None                  # the last one, as it was prepared
        self.waiting = None                 # comes after the one that is coming in
        self.changing = 99.0                # seconds since the last change
        self.side = 1
        self.by_record = False

        j = np.arange(HALF + 1) / HALF
        x = j ** 1.12 * 36
        i = np.floor(x).astype(int)
        f = x - i
        # A smooth curve through the levels of 36 bands, as fixed weights.
        self.curve = np.zeros((HALF + 1, BANDS))
        for offset, w in ((-1, f * (-1 + f * (2 - f)) / 2), (0, 1 + f * f * (3 * f - 5) / 2),
                          (1, f * (1 + f * (4 - 3 * f)) / 2), (2, f * f * (f - 1) / 2)):
            np.add.at(self.curve, (np.arange(HALF + 1), np.clip(i + offset, 0, BANDS - 1)), w)
        u = np.arange(BARS) / BARS
        self.bar_at = np.where(u <= 0.5, u * 2, 2 - u * 2)
        x = self.bar_at ** 0.92 * (BANDS - 2)
        self.bar_i = np.floor(x).astype(int)
        self.bar_f = x - self.bar_i

    # ---------------------------------------------------------------- cover

    @staticmethod
    def prepare_cover(image):
        """The slow part of a new cover, which any thread can do.
        image: a square PIL picture."""
        cover = image.convert("RGBA").resize((512, 512), Image.LANCZOS)
        small = cover
        for n in (128, 48, 20):
            small = small.resize((n, n), Image.BOX if n > 20 else Image.BILINEAR)
        return [(p.size, p.transpose(Image.FLIP_TOP_BOTTOM).tobytes()) for p in (cover, small)]

    def set_cover(self, prepared, side=1):
        """side: 1 comes in from the right, -1 from the left. 0 is there at
        once, upright, and only the backdrop changes slowly."""
        if side and self.covers and self.changing < 0.55:
            self.waiting = prepared, side
            return
        self.waiting = None
        self.covers.append(self._upload(prepared))
        self._drop_covers(2)
        self.changing = 0.0 if len(self.covers) > 1 else 99.0
        self.side = side
        self.by_record = self.view.target > 0.5 and side != 0
        if side == 0:
            self.spin.jump(0.0)

    def replace_cover(self, prepared):
        """For the same picture in a better quality: nothing moves."""
        if self.waiting:
            self.waiting = prepared, self.waiting[1]
            return
        for t in self.covers.pop():
            t.release()
        self.covers.append(self._upload(prepared))

    def _upload(self, prepared):
        self.newest = prepared
        sharp, small = (self.gl.texture(size, 4, data) for size, data in prepared)
        for t in (sharp, small):
            t.repeat_x = t.repeat_y = False
        small.filter = moderngl.LINEAR, moderngl.LINEAR
        sharp.filter = moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR
        sharp.build_mipmaps()
        return sharp, small

    def _drop_covers(self, keep):
        while len(self.covers) > keep:
            for t in self.covers.pop(0):
                t.release()

    def _change_cover(self, dt):
        """Returns how far the new cover has come in, how far the backdrop has
        changed, and how far the record is off to the side."""
        self.changing += dt
        t = self.changing
        if len(self.covers) > 1 and t > 1.1:
            self._drop_covers(1)
        if self.waiting and t > 0.55:
            self.set_cover(*self.waiting)
            t = self.changing
        if len(self.covers) < 2:
            return 0.0, 0.0, 0.0
        fade = smooth(0.05, 0.95, t)
        if self.side == 0:
            return 1.0, fade, 0.0
        if not self.by_record:
            x = clamp(t / 0.72)
            return 1 - (1 - x) ** 3 * (1 + 3 * x) if x < 1 else 1.0, fade, 0.0
        # The old record is pulled out, a new one is put in.
        if t < 0.36:
            return 0.0, fade, 720 * (t / 0.36) ** 2.4
        x = clamp((t - 0.36) / 0.72)
        return 1.0, fade, 720 * (1 - x) ** 3.4

    # ------------------------------------------------------------- one frame

    def render(self, m, look, dt, amount=1.0, live=1.0, record=False, turning=True):
        """Has the graphics card draw the picture. See gpu.py for how to get
        it.

        amount: how wild it gets, 0 to 1.5. live: 0 drains the colour.
        record: show the record instead of the ring. turning: is it moving?
        """
        spec = self.spec.to(m.spec, dt)
        self.peak = np.maximum(spec, self.peak - 0.55 * dt)
        T, E, K, impact = m.T, m.energy * amount, m.K * amount, m.impact
        hush = smooth(0, 0.4, m.hush) if m.hush >= 0 else 0.0
        quiet = self.quiet.to(0.25 if m.hush >= 0 else 1.0, dt)
        loud = self.loud.to(1.0 if m.loud else 0.0, dt)

        mega = self.mega.follow(m, dt, amount)
        amount *= 1 + 0.45 * mega           # taller spikes

        w = clamp(self.view.to(1.0 if record else 0.0, dt), 0.0, 1.0)
        self.glow = (1 - smooth(0.0, 0.8, w)) ** 1.5
        push, fade, off = self._change_cover(dt)
        self._turn(dt, record, turning)

        # The whole thing breathes with the kick, shrinks in the build-up and
        # explodes on the drop.
        slow = 1 - 0.26 * m.build ** 2
        if m.hush >= 0:
            slow = mix(0.74, 0.34, smooth(0, 0.7, m.hush))
        size = (1 + 0.045 * K + 0.02 * math.sin(T * 1.3)) * self.squeeze.to(slow, dt)
        size *= 1 + 0.010 * m.build * math.sin(T * 44)
        if m.dropT < 2:
            size *= 1 + 0.50 * m.drop_power * math.exp(-3.6 * m.dropT) * math.cos(11 * m.dropT)
        dx, dy = self._shove(m, dt, amount)
        side = self.way.to(-1.0 if m.bar % 2 else 1.0, dt)

        x, y = RING[0] + dx, RING[1] + dy
        R = RING[2] * size
        cover = mix(R - 15, LABEL * (1 + 0.010 * K), w)
        x, y = mix(x, RECORD[0] + 0.3 * dx, w), mix(y, RECORD[1] + 0.3 * dy, w)
        R *= 1 + 0.45 * w * w
        self.m, self.E, self.K, self.amt, self.impact = m, E, K, amount, impact
        self.R, self.x, self.y, self.dir, self.radius = R, x, y, side, cover
        self.rot = T * 0.22 + 0.5 * math.sin(T * 0.37)
        self.look = look

        self.gl.disable(self.gl.BLEND)
        if self.glow > 0.002:
            self._sparks(dt)
            self._ring(dt, spec, quiet, loud)
            self._flow(dt)
        elif len(self.sp):
            self.sp = self.sp[:0]
            for f in self.f_flow:
                f.clear()
        self._finish(live, w, cover, push, fade, off, hush, dt)

        # For the title, which flinches on the big hits, and the light.
        self.words = amount * max(0.0, 1.2 * impact - 0.25, 0.5 * m.K if m.accent else 0.0,
                                  0.9 * self.mega.beat * mega) * (9 + 12 * mega)
        self.light = (clamp(0.30 + 0.75 * K + 0.5 * m.wob * E + 0.9 * impact, 0, 1.4)
                      * (0.1 if m.hush >= 0 else 1) * clamp(0.35 + E, 0, 1))

    def frame(self, *args, **kw):
        """Just the picture by itself."""
        self.render(*args, **kw)
        self.gpu.start()
        return self.gpu.fetch()

    def _turn(self, dt, record, turning):
        s = self.spin
        if record:
            # Gets going and comes to rest like something heavy.
            goal = TURN if turning else 0.0
            if self.by_record and self.changing < 1.6:
                goal += 1.5 * max(0.0, 1.0 - self.changing) * (self.changing > 0.36)
            s.speed += (goal - s.speed) * (1 - math.exp(-dt / (0.35 if goal > s.speed else 0.55)))
            s.value += s.speed * dt
        else:
            s.to(round((s.value + 0.15 * s.speed) / TAU) * TAU, dt)

    def nudge(self, x):
        """A small push to the side, as an answer to a button."""
        self.push[0].speed += x

    def _shove(self, m, dt, amount):
        """Every kick gives the ring a push, and it swings back."""
        kick = m.kicks[0] if m.kicks else None
        if kick and kick.id != self.last_push:
            self.last_push = kick.id
            if kick.dt < 0.15:
                a = _hash(kick.id * 1.7) * TAU
                power = (260 * kick.v ** 2 * m.energy + 1300 * m.impact ** 2) * min(1.0, amount)
                for s, part in zip(self.push, (math.cos(a), math.sin(a))):
                    s.speed += part * power
        return tuple(s.to(0.0, dt) for s in self.push)

    # ---------------------------------------------------------------- sparks

    def _spawn(self, n, v0, v1, hot):
        n = min(n, round(MAX_SPARKS * (1 + 2 * self.mega.level)) - len(self.sp))
        if n <= 0:
            return
        rnd, D = self.rnd.random, self.outline.value
        # Of three random places on the ring, take the one that sticks out.
        at = rnd((3, n))
        heights = D[np.abs(np.round((1 - np.abs(2 * at - 1)) * HALF)).astype(int)]
        a = self.rot + at[heights.argmax(0), np.arange(n)] * TAU + math.pi / 2
        r = self.R + heights.max(0)
        v = v0 + (v1 - v0) * rnd(n) ** 2
        sw = (rnd(n) - 0.5) * 0.7 + self.dir * 0.35
        c, s = np.cos(a), np.sin(a)
        new = np.zeros((n, 12), np.float32)
        new[:, 0], new[:, 1] = c * r, s * r
        new[:, 2], new[:, 3] = (c - s * sw) * v, (s + c * sw) * v
        new[:, 5] = mix(0.45, 1.5, rnd(n))
        new[:, 6] = mix(1.2, 3.4, rnd(n) ** 3)
        new[:, 7] = rnd(n) * 99
        colours = self.look.layers[(rnd(n) * 4).astype(int)]
        new[:, 9:12] = np.where((rnd(n) < hot)[:, None], self.look.accent, colours)
        self.sp = np.concatenate([self.sp, new])

    def _sparks(self, dt):
        m, amt, rnd = self.m, self.amt * self.glow, self.rnd.random
        kick = m.kicks[0] if m.kicks else None
        snare = m.snares[0] if m.snares else None
        new_drop = m.dropT < self.last_drop and m.dropT < 0.12
        self.last_drop = m.dropT

        if new_drop:
            self._spawn(round(700 * m.drop_power ** 2 * amt), 200, 1900, 0.25)
        elif kick and kick.id != self.last_kick and kick.dt < 0.12:
            self._spawn(round(46 * kick.v * amt * (1 + 2.5 * self.mega.level)), 160,
                        720 + 700 * self.mega.level, 0.12)
        if kick:
            self.last_kick = kick.id
        if snare and snare.id != self.last_snare:
            if snare.dt < 0.12 and not m.build:
                self._spawn(round(34 * snare.v * amt), 260, 860, 0.5)
            self.last_snare = snare.id
        if m.build:
            n = min(round((1 + 6 * m.build) * dt * 60), MAX_SPARKS - len(self.sp))
            if n > 0:
                a, r = rnd(n) * TAU, mix(300, 520, rnd(n))
                new = np.zeros((n, 12), np.float32)
                new[:, 0], new[:, 1] = np.cos(a) * r, np.sin(a) * r
                new[:, 5], new[:, 6], new[:, 7], new[:, 8] = 1.1, mix(1, 2.6, rnd(n)), rnd(n) * 99, 1
                new[:, 9:12] = self.look.layers[(rnd(n) * 5).astype(int)]
                self.sp = np.concatenate([self.sp, new])

        sp = self.sp
        if len(sp) == 0:
            return
        sp[:, 4] += dt
        x, y, vx, vy = sp[:, 0], sp[:, 1], sp[:, 2], sp[:, 3]
        r = np.maximum(np.hypot(x, y), 1)
        pull = sp[:, 8] > 0
        g = (900 + 2600 * sp[:, 4]) * dt
        drag, t = 0.22 ** dt, m.T * 1.4 + sp[:, 7]
        nvx = np.where(pull, vx + (-x / r - y / r * 0.55 * self.dir) * g,
                       vx * drag + np.cos(y * 0.021 + t) * 420 * dt)
        nvy = np.where(pull, vy + (-y / r + x / r * 0.55 * self.dir) * g,
                       vy * drag + np.sin(x * 0.021 - t) * 420 * dt)
        sp[:, 2], sp[:, 3] = nvx, nvy
        sp[:, 0] += nvx * dt
        sp[:, 1] += nvy * dt
        self.sp = sp[(sp[:, 4] <= sp[:, 5]) & ~(pull & (r < self.R + 6))]

    def _lines(self, loud):
        """Sparks and lightning, as lines: x0, y0, x1, y1, width, r, g, b, a."""
        m, sp, parts = self.m, self.sp, []
        if len(sp):
            left = 1 - sp[:, 4] / sp[:, 5]
            k = 0.022 + 0.02 * left
            show = np.minimum(1, sp[:, 4] / 0.05) * left * 0.95     # fades in, too
            parts.append(np.column_stack([sp[:, 0], sp[:, 1], sp[:, 0] - sp[:, 2] * k, sp[:, 1] - sp[:, 3] * k,
                                          sp[:, 6], sp[:, 9:12], show]))
        for h in m.snares[:2]:
            if loud > 0.02 and h.dt < 0.34:
                # Two flashes shortly after each other.
                glow = math.exp(-h.dt / 0.10) + 0.7 * math.exp(-((h.dt - 0.13) / 0.035) ** 2)
                for i in range(8 if h.v > 0.8 else 4):
                    a = _hash(h.id * 5 + i) * TAU
                    b = a + (_hash(h.id * 13 + i * 71) - 0.5) * 1.1
                    far = self.R + 90 + 270 * _hash(h.id + i * 3)
                    parts += self._bolt((math.cos(a) * (self.R + 4), math.sin(a) * (self.R + 4)),
                                        (math.cos(b) * far, math.sin(b) * far), h.id * 13 + i * 71,
                                        0.8 + 2.2 * h.dt, min(1.0, glow * self.amt * loud))
        # On a big drop, lightning strikes on every kick, to the edge of the
        # screen, and all at once at the start.
        big = self.mega.level
        kick = m.kicks[0] if m.kicks else None
        if big > 0.02 and kick and kick.dt < 0.40:
            glow = math.exp(-kick.dt / 0.11) + 0.8 * math.exp(-((kick.dt - 0.17) / 0.04) ** 2)
            seed = kick.id * 17
            for i in range(16 if m.dropT < 0.6 else 7):
                a = _hash(seed + i * 3) * TAU
                b = a + (_hash(seed + i * 7) - 0.5) * 0.9
                parts += self._bolt((math.cos(a) * (self.R + 4), math.sin(a) * (self.R + 4)),
                                    (math.cos(b) * 860, math.sin(b) * 860), seed + i * 71, 0.9 + 1.6 * kick.dt,
                                    min(1.0, glow * big))
        if not parts:
            return 0
        data = np.concatenate(parts)[:MAX_LINES].astype(np.float32)
        data[:, (0, 2)] += self.x
        data[:, (1, 3)] += self.y
        self.lines.orphan()
        self.lines.write(data.tobytes())
        return len(data)

    def _bolt(self, start, end, seed, spread, a):
        pts = np.array([start, end])
        amp = math.dist(start, end) * 0.2 * spread
        for _ in range(5):
            p, q = pts[:-1], pts[1:]
            d = q - p
            length = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1)
            o = np.sin((seed + 1 + np.arange(len(p))) * 127.1 + 311.7) * 43758.5453
            seed += len(p)
            o = ((o - np.floor(o)) - 0.5) * 2 * amp / length
            grown = np.empty((len(pts) + len(p), 2))
            grown[0::2], grown[1::2] = pts, (p + q) / 2 + np.stack([-d[:, 1] * o, d[:, 0] * o], 1)
            pts = grown
            amp *= 0.52
        ends = np.concatenate([pts[:-1], pts[1:]], 1)
        return [np.concatenate([ends, np.broadcast_to((width, *rgb, alpha), (len(ends), 5))], 1)
                for width, rgb, alpha in ((13, self.look.layers[1], 0.34 * a), (3.2, self.look.hot, a))]

    # ------------------------------------------------------- graphics card

    def _ring(self, dt, spec, quiet, loud):
        gl, m, T, R, amt, look = self.gl, self.m, self.m.T, self.R, self.amt, self.look

        # The outline, and what it was a moment ago for the layers behind it.
        level = np.maximum(0, self.curve @ spec - 0.13) ** 1.22 * 104 * amt
        now = self.outline.to(level, dt)
        self.past[1:], self.past_at[1:] = self.past[:-1].copy(), self.past_at[:-1].copy()
        self.past[0], self.past_at[0] = now, T
        rows = np.empty((7, HALF + 1), np.float32)
        for k in range(7):
            at = T - (3 * k - 2) / 60 if k else T
            i = min(int(np.searchsorted(-self.past_at, -at)), len(self.past) - 1)
            j = max(i - 1, 0)
            gap = self.past_at[j] - self.past_at[i]
            t = clamp((self.past_at[j] - at) / gap) if gap > 0 else 0.0
            rows[k] = self.past[j] + (self.past[i] - self.past[j]) * t
        self.t_prof.write(rows.tobytes())

        i, f = self.bar_i, self.bar_f
        v = spec[i] + (spec[i + 1] - spec[i]) * f
        peak = self.peak[i] + (self.peak[i + 1] - self.peak[i]) * f
        bars = np.zeros((2, BARS, 4), np.float32)
        bars[0, :, 0] = R + 20 + now[np.round(self.bar_at * HALF).astype(int)] * 1.12
        bars[0, :, 1] = 5 + 175 * v ** 1.35 * amt * quiet
        bars[0, :, 2] = np.clip(5 - v * 5.2, 0, 4.99)
        bars[1, :, 0] = bars[0, :, 0] + 14 + 175 * peak ** 1.35 * amt * quiet
        bars[1, :, 1] = np.clip((peak - 0.12) / 0.1, 0, 1) * 0.85
        self.t_bars.write(bars.tobytes())

        kicks = [(0.0, 0.0, 0.0)] * 5
        for n, h in enumerate(m.kicks[:5]):
            if h.dt < 0.9:
                p = h.v * math.exp(-4.2 * h.dt) * amt
                kicks[n] = R + 30 + 760 * h.dt ** 0.8, 0.5 + 4.5 * p, min(1, 0.55 * p) * smooth(0, 0.03, h.dt)
        snares = [(0.0, 0.0, 0.0, 0.0)] * 4
        for n, h in enumerate(m.snares[:4]):
            if h.dt < 0.9:
                p = h.v * math.exp(-4.6 * h.dt) * amt * loud
                snares[n] = (float((6, 5, 8, 6)[h.id % 4]), R * 1.3 + 560 * h.dt ** 0.85,
                             h.id * 0.7 + h.dt * 1.6 * self.dir, p)

        self.f_geo.use()
        self.f_geo.clear()
        gl.enable(gl.BLEND)
        self.t_spec.use(0)
        self.p_orbit.set(uSpec=0, uC=(self.x, self.y), uR=R, uAmt=amt, uFront=0.0,
                         uTilt=(1.12 + 0.3 * math.sin(T * 0.5), 1.12 + 0.3 * math.sin(T * 0.5 + 2)),
                         uYaw=(T * 0.42 % TAU, (T * -0.55 + 1.4) % TAU), uTurn=(T * 0.7 % TAU, T * -0.9 % TAU),
                         uFirst=tuple(look.layers[1]), uSecond=tuple(look.hot))
        self.v_orbit.render(gl.TRIANGLES, 6, instances=168)
        self.t_prof.use(0)
        self.t_bars.use(1)
        self.p_ring.set(uProf=0, uBars=1, uC=(self.x, self.y), uR=R, uRot=self.rot % TAU, uQuiet=quiet,
                        uHushRing=mix(0.4, 1.0, quiet), uWave=T * 9 % TAU, uSilk=1.0,
                        uL=[tuple(c) for c in look.layers], uHot=tuple(look.hot), uAccent=tuple(look.accent),
                        uKick=kicks, uSnare=snares)
        self.v_ring.render(gl.TRIANGLES, 3)
        count = self._lines(loud)
        if count:
            self.v_line.render(gl.TRIANGLES, 6, instances=count)
        self.t_spec.use(0)
        self.p_orbit.set(uFront=1.0)
        self.v_orbit.render(gl.TRIANGLES, 6, instances=168)
        gl.disable(gl.BLEND)
        self.t_geo.build_mipmaps()

    def _flow(self, dt):
        gl, m, k, f60 = self.gl, self.m, self.look, dt * 60
        zoom = 0.9 + 5.5 * self.K + 1.6 * m.wob * self.E + 15 * self.impact
        if m.build:
            zoom = -1.2 - 3.4 * m.build
        if m.hush >= 0:
            zoom = -13
        self.f_flow[1].use()
        self.t_flow[0].use(0)
        self.t_geo.use(1)
        self.p_flow.set(uPrev=0, uGeo=1, uC=(self.x, self.y), uT=m.T % 36000, uZoom=zoom * f60,
                        uSwirl=self.dir * (0.5 + 2.2 * m.wob * self.E + 2.5 * m.build) * f60,
                        uTurb=(0.7 + 2.6 * self.E) * f60, uInj=0.034 * f60 * (0.65 + 0.5 * self.E),
                        uDecay=tuple(float(d) ** f60 for d in k.decay), uTint=tuple(k.tint))
        self.v_flow.render(gl.TRIANGLES, 3)
        self.t_flow[1].build_mipmaps()
        self.t_flow.reverse()
        self.f_flow.reverse()

    def _finish(self, live, w, cover, push, fade, off, hush, dt):
        gl, m, k, amt, T = self.gl, self.m, self.look, self.amt, self.m.T % 36000
        self.t_spec.write(self.spec.value.astype(np.float32).tobytes())
        old, new = self.covers[0], self.covers[-1]
        waves = [(0.0, 0.0, 1.0)] * 5
        for i, h in enumerate(m.kicks[:5]):
            if h.dt < 1.5:
                force = h.v * (46 if self.impact > 0.2 and i == 0 else 17) * smooth(0, 0.03, h.dt)
                waves[i] = (self.R + 40 + 760 * h.dt ** 0.8, force * math.exp(-3.4 * h.dt) * amt * self.glow,
                            34 + 60 * h.dt)
        shared = dict(uC=(self.x, self.y), uT=T, uK=self.K, uE=self.E, uW=waves, uView=w, uGlow=self.glow,
                      uKal=self.kal.to(1.0 if m.kaleido else 0.0, dt), uHush=hush, uTint=tuple(k.tint))

        self.f_soft.use()
        for i, t in enumerate((self.t_flow[0], old[1], new[1])):
            t.use(i)
        self.p_soft.set(uFb=0, uBack0=1, uBack1=2, uChange=fade, uSpin=T * 0.6, uBase=tuple(k.base),
                        uAdj=tuple(k.adj), **shared)
        self.v_soft.render(gl.TRIANGLES, 3)

        self.f_big.use()
        for i, t in enumerate((*self.t_soft, self.t_geo, old[0], new[0], self.t_spec)):
            t.use(i)
        self.p_main.set(
            uSoft=0, uBloom=1, uGeo=2, uCov0=3, uCov1=4, uSpec=5, uRc=cover,
            uCA=(0.8 + 3.4 * self.K + 4.5 * m.S * (1 if m.loud else 0.4) + 20 * self.impact) * min(1.2, amt),
            uFlare=(0.10 + 1.1 * self.K + 2.2 * self.impact) * (0.3 if m.hush >= 0 else 1),
            uDir=self.dir, uLive=live, uCc=(self.x + off * w, self.y), uTurn=self.spin.value % TAU,
            uPush=push, uSide=float(self.side), uRd=mix(cover, RECORD[2] * (1 + 0.006 * self.K), smooth(0, 1, w)),
            uDisc=smooth(0.0, 0.25, w), uLamp=LAMP + 0.05 * math.sin(T * 0.31),
            uRim=(0.10 + 0.40 * m.wob * self.E + 0.55 * self.K) * live, **shared)
        self.v_main.render(gl.TRIANGLES, 3)

        self.gpu.out.use()
        self.t_big.use(0)
        if self.mega.busy:
            self.p_mega.set(src=0, uC=(self.x + off * w, self.y), uHot=tuple(k.hot), uTint=tuple(k.layers[1]),
                            uTint2=tuple(k.layers[3]), **self.mega.numbers(m, dt, cover))
            self.v_mega.render(gl.TRIANGLES, 3)
            return
        self.p_shrink.set(src=0)
        self.v_shrink.render(gl.TRIANGLES, 3)
