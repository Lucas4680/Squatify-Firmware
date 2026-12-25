"""The big visualizer from the design, drawn on the graphics card.

This follows the design's own code step by step: the same shapes with the
same numbers, in the same 960 x 720 coordinates. Two things differ. The
shapes are built as triangles with numpy instead of on an HTML canvas, and
the beats come from the real sound (audio.Music) instead of a made-up song.
"""

import math

import moderngl
import numpy as np
from PIL import Image

from . import shaders
from .audio import BANDS

W, H = 960, 720
OUT_W, OUT_H = 320, 240

SCALE = 2 / 3                               # shapes and effects: 640 x 480
GEO_W, GEO_H = int(W * SCALE), int(H * SCALE)
FLOW_W, FLOW_H = 480, 360                   # the flowing glow

TAU = 2 * math.pi
NR = 256                                    # points around the ring
HALF = NR // 2
BAR_COUNT = 192
MAX_SPARKS = 420
MAX_VERTICES = 120_000


def _clamp(x, a, b):
    return a if x < a else b if x > b else x


def _mix(a, b, t):
    return a + (b - a) * t


def _smooth(a, b, x):
    x = _clamp((x - a) / (b - a), 0, 1)
    return x * x * (3 - 2 * x)


def _hash(n):
    s = math.sin(n * 127.1 + 311.7) * 43758.5453
    return s - math.floor(s)


def _noise(x, s):
    i = math.floor(x)
    f = x - i
    return _mix(_hash(i + s * 57.3), _hash(i + 1 + s * 57.3), f * f * (3 - 2 * f))


class Shapes:
    """Collects coloured triangles. Positions are relative to the ring."""

    def __init__(self):
        self.data = np.zeros((MAX_VERTICES, 6), np.float32)
        self.count = 0

    def clear(self):
        self.count = 0

    def _add(self, x, y, colour):
        """x, y: triangles, shape (n, 3) or flat. colour: (4,) or (n, 4)."""
        x = np.asarray(x, np.float32).reshape(-1)
        n = min(len(x), MAX_VERTICES - self.count)
        n -= n % 3
        out = self.data[self.count:self.count + n]
        out[:, 0] = x[:n]
        out[:, 1] = np.asarray(y, np.float32).reshape(-1)[:n]
        colour = np.asarray(colour, np.float32)
        if colour.ndim == 2:
            colour = np.repeat(colour, len(x) // len(colour), axis=0)[:n]
        out[:, 2:6] = colour
        self.count += n

    def lines(self, x0, y0, x1, y1, width, colour):
        """Separate lines with ends that reach a little further, which looks
        the same as round ends at this size."""
        dx, dy = x1 - x0, y1 - y0
        length = np.maximum(np.hypot(dx, dy), 1e-6)
        w = np.asarray(width, np.float32) * 0.5
        ex, ey = dx / length * w * 0.8, dy / length * w * 0.8
        nx, ny = -dy / length * w, dx / length * w
        ax, ay, bx, by = x0 - ex, y0 - ey, x1 + ex, y1 + ey
        px = np.stack([ax + nx, ax - nx, bx + nx, bx + nx, ax - nx, bx - nx], -1)
        py = np.stack([ay + ny, ay - ny, by + ny, by + ny, ay - ny, by - ny], -1)
        self._add(px, py, colour)

    def path(self, x, y, width, colour):
        self.lines(x[:-1], y[:-1], x[1:], y[1:], width, colour)

    def band(self, x0, y0, x1, y1, colour):
        """The area between two closed curves with the same number of points."""
        ax, ay, bx, by = (np.append(v, v[0]) for v in (x0, y0, x1, y1))
        px = np.stack([ax[:-1], bx[:-1], ax[1:], ax[1:], bx[:-1], bx[1:]], -1)
        py = np.stack([ay[:-1], by[:-1], ay[1:], ay[1:], by[:-1], by[1:]], -1)
        self._add(px, py, colour)

    _OCT = np.arange(9) * TAU / 8

    def dots(self, x, y, radius, colour):
        c, s = np.cos(self._OCT), np.sin(self._OCT)
        x, y, r = (np.asarray(v)[:, None] for v in (x, y, radius))
        px = np.stack([np.broadcast_to(x, (len(x), 8)), x + r * c[:-1], x + r * c[1:]], -1)
        py = np.stack([np.broadcast_to(y, (len(y), 8)), y + r * s[:-1], y + r * s[1:]], -1)
        self._add(px.reshape(len(x), -1), py.reshape(len(x), -1), colour)


def _colour(rgb, alpha):
    return np.array([rgb[0], rgb[1], rgb[2], alpha], np.float32)


class Visualizer:
    CX, CY, RADIUS = 706, 284, 246

    def __init__(self):
        self.gl = gl = moderngl.create_standalone_context(require=330)
        self.renderer = gl.info["GL_RENDERER"]
        quad = gl.buffer(np.array([-1, -1, 3, -1, -1, 3], "f4").tobytes())

        def full_screen(fragment):
            program = gl.program(vertex_shader=shaders.QUAD_VS, fragment_shader=fragment)
            return program, gl.vertex_array(program, [(quad, "2f", "a")])

        self.flow, self.flow_vao = full_screen(shaders.FLOW)
        self.main, self.main_vao = full_screen(shaders.MAIN)
        self.shrink, self.shrink_vao = full_screen(shaders.SHRINK_FS)
        self.shape = gl.program(vertex_shader=shaders.SHAPE_VS, fragment_shader=shaders.SHAPE_FS)
        self.shape_vbo = gl.buffer(reserve=MAX_VERTICES * 24, dynamic=True)
        self.shape_vao = gl.vertex_array(self.shape, [(self.shape_vbo, "2f 4f", "pos", "col")])

        samples = min(8, gl.max_samples)
        self.geo_ms = gl.framebuffer(gl.renderbuffer((GEO_W, GEO_H), 4, samples=samples))
        self.t_geo = self._texture((GEO_W, GEO_H), "f1", True)
        self.geo = gl.framebuffer(self.t_geo)

        self.t_flow = [self._texture((FLOW_W, FLOW_H), "f2", True) for _ in range(2)]
        self.f_flow = [gl.framebuffer(t) for t in self.t_flow]
        for f in self.f_flow:
            f.clear(0, 0, 0, 1)

        self.t_full = self._texture((GEO_W, GEO_H), "f1", False)
        self.full = gl.framebuffer(self.t_full)
        self.t_out = self._texture((OUT_W, OUT_H), "f1", False)
        self.out = gl.framebuffer(self.t_out)
        self.pixels = np.zeros((OUT_H, OUT_W, 4), np.uint8)

        self.t_cover = self.t_back = None
        self.shapes = Shapes()

        self.spec = np.zeros(BANDS, np.float32)
        self.peak = np.zeros(BANDS, np.float32)
        self.hist = np.zeros((40, HALF + 1), np.float32)
        self.hi = 0
        self.acc = 0.0
        # Sparks: x, y, vx, vy, age, life, width, phase, pull, r, g, b
        self.sp = np.zeros((0, 12), np.float32)
        self.rnd = np.random.default_rng(1)
        self.last_kick = self.last_snare = -1
        self.last_drop = 99.0
        self.kal = 0.0
        self.words = 0.0
        self.light = 0.0

        j = np.arange(HALF + 1) / HALF
        x = j ** 1.12 * 36
        self.px_i = np.floor(x).astype(int)
        self.px_f = (x - self.px_i).astype(np.float32)
        k = np.arange(NR)
        self.mirror = np.where(k <= HALF, k, NR - k)

    def _texture(self, size, dtype, mips):
        t = self.gl.texture(size, 4, dtype=dtype)
        t.repeat_x = t.repeat_y = False
        t.filter = (moderngl.LINEAR_MIPMAP_LINEAR if mips else moderngl.LINEAR, moderngl.LINEAR)
        if mips:
            t.build_mipmaps()
        return t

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

    def set_cover(self, prepared):
        for name, (size, data) in zip(("t_cover", "t_back"), prepared):
            old = getattr(self, name)
            if old is not None:
                old.release()
            t = self.gl.texture(size, 4, data)
            t.repeat_x = t.repeat_y = False
            t.filter = (moderngl.LINEAR, moderngl.LINEAR)
            if name == "t_cover":
                t.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
                t.build_mipmaps()
            setattr(self, name, t)

    # ------------------------------------------------------------- one frame

    def frame(self, m, look, dt, amount=1.0, live=1.0):
        """Draw one picture. Returns 240 x 320 RGBA pixels, top line first.

        amount: how wild it gets, 0 to 1.5. live: 0 drains the colour.
        """
        self.look = look
        f60 = dt * 60
        rising = m.spec > self.spec
        speed = np.where(rising, 1 - 0.32 ** f60, 1 - 0.84 ** f60)
        self.spec += (m.spec - self.spec) * speed
        self.peak = np.maximum(self.spec, self.peak - 0.55 * dt)

        T = m.T
        E, K, impact = m.energy * amount, m.K * amount, m.impact

        # The whole thing breathes with the kick, collapses in the build-up
        # and explodes on the drop.
        size = 1 + 0.045 * K + 0.02 * math.sin(T * 1.3)
        if m.build:
            size *= 1 - 0.26 * m.build ** 2 + 0.012 * m.build * math.sin(T * 60)
        if m.hush >= 0:
            size *= _mix(0.74, 0.34, _smooth(0, 0.7, m.hush))
        if m.dropT < 2:
            size *= 1 + 0.34 * m.drop_power * math.exp(-4.2 * m.dropT) * math.cos(11 * m.dropT)
        shake = (7 * K * K + 26 * impact ** 2 + 3 * m.build ** 2) * min(1, amount)

        self.m, self.E, self.K, self.amt, self.impact = m, E, K, amount, impact
        self.R = self.RADIUS * size
        self.x = self.CX + (_noise(T * 27, 1) - 0.5) * 2 * shake
        self.y = self.CY + (_noise(T * 27, 2) - 0.5) * 2 * shake
        self.rot = T * 0.22 + 0.5 * math.sin(T * 0.37)
        self.dir = -1 if m.bar % 2 else 1
        self.kal += ((1.0 if m.kaleido else 0.0) - self.kal) * min(1, dt * 5)

        self._profile(dt)
        self._sparks(dt)
        self._draw()
        self._render(dt, live)

        # For the title, which flinches on the big hits, and the light.
        self.words = amount * max(0.0, 1.2 * impact - 0.25, 0.5 if m.accent else 0.0) * 9
        self.light = (_clamp(0.30 + 0.75 * K + 0.5 * m.wob * E + 0.9 * impact, 0, 1.4)
                      * (0.1 if m.hush >= 0 else 1) * _clamp(0.35 + E, 0, 1))
        return self.pixels

    def _profile(self, dt):
        """The outline of the ring, remembered 60 times a second."""
        self.acc += dt
        steps = int(self.acc * 60)
        if steps == 0:
            return
        self.acc = min(self.acc - steps / 60, 0.05)

        sp, i, f = self.spec, self.px_i, self.px_f
        p0, p1, p2, p3 = sp[np.maximum(i - 1, 0)], sp[i], sp[i + 1], sp[i + 2]
        v = p1 + 0.5 * f * (p2 - p0 + f * (2 * p0 - 5 * p1 + 4 * p2 - p3 + f * (3 * (p1 - p2) + p3 - p0)))
        new = np.maximum(0, v - 0.13) ** 1.22 * 104 * self.amt
        old = self._back(0).copy()
        steps = min(steps, len(self.hist))
        for s in range(1, steps + 1):
            self.hi = (self.hi + 1) % len(self.hist)
            self.hist[self.hi] = old + (new - old) * (s / steps)

    def _back(self, k):
        return self.hist[(self.hi - k) % len(self.hist)]

    # ---------------------------------------------------------------- sparks

    def _spawn(self, n, v0, v1, hot):
        n = min(n, MAX_SPARKS - len(self.sp))
        if n <= 0:
            return
        rnd, D = self.rnd.random, self._back(0)
        # Of three random places on the ring, take the one that sticks out.
        tries = (rnd((3, n)) * NR).astype(int)
        heights = D[self.mirror[tries]]
        best = heights.argmax(0)
        at = tries[best, np.arange(n)]
        a = self.rot + at / NR * TAU + math.pi / 2
        r = self.R + heights.max(0)
        v = v0 + (v1 - v0) * rnd(n) ** 2
        sw = (rnd(n) - 0.5) * 0.7 + self.dir * 0.35
        c, s = np.cos(a), np.sin(a)
        new = np.zeros((n, 12), np.float32)
        new[:, 0], new[:, 1] = c * r, s * r
        new[:, 2], new[:, 3] = (c - s * sw) * v, (s + c * sw) * v
        new[:, 5] = _mix(0.45, 1.5, rnd(n))
        new[:, 6] = _mix(1.2, 3.4, rnd(n) ** 3)
        new[:, 7] = rnd(n) * 99
        colours = self.look.layers[(rnd(n) * 4).astype(int)]
        new[:, 9:12] = np.where((rnd(n) < hot)[:, None], self.look.accent, colours)
        self.sp = np.concatenate([self.sp, new])

    def _sparks(self, dt):
        m, amt, rnd = self.m, self.amt, self.rnd.random
        kick = m.kicks[0] if m.kicks else None
        snare = m.snares[0] if m.snares else None
        new_drop = m.dropT < self.last_drop and m.dropT < 0.12
        self.last_drop = m.dropT

        if new_drop:
            self._spawn(round(260 * m.drop_power * amt), 160, 1100, 0.12)
        elif kick and kick.id != self.last_kick and kick.dt < 0.12:
            self._spawn(round(46 * kick.v * amt), 160, 720, 0.12)
        if kick:
            self.last_kick = kick.id
        if snare and snare.id != self.last_snare:
            if snare.dt < 0.12 and not m.build:
                self._spawn(round(34 * snare.v * amt), 260, 860, 0.5)
            self.last_snare = snare.id
        if m.build:
            n = min(round((1 + 6 * m.build) * dt * 60), MAX_SPARKS - len(self.sp))
            if n > 0:
                a, r = rnd(n) * TAU, _mix(300, 520, rnd(n))
                new = np.zeros((n, 12), np.float32)
                new[:, 0], new[:, 1] = np.cos(a) * r, np.sin(a) * r
                new[:, 5], new[:, 6], new[:, 7], new[:, 8] = 1.1, _mix(1, 2.6, rnd(n)), rnd(n) * 99, 1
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

    # ---------------------------------------------------------------- shapes

    def _draw(self):
        s, m, T, R, amt = self.shapes, self.m, self.m.T, self.R, self.amt
        L, hot, accent = self.look.layers, self.look.hot, self.look.accent
        quiet = 0.25 if m.hush >= 0 else 1
        s.clear()

        ring = self.rot + np.arange(NR) / NR * TAU + math.pi / 2
        rc, rs = np.cos(ring), np.sin(ring)
        D0 = self._back(0)

        # -- added up: orbits behind the ring and the spectrum bars
        self._orbits(False)

        u = np.arange(BAR_COUNT) / BAR_COUNT
        mm = np.where(u <= 0.5, u * 2, 2 - u * 2)
        x = mm ** 0.92 * (BANDS - 2)
        k = np.floor(x).astype(int)
        v = self.spec[k] + (self.spec[k + 1] - self.spec[k]) * (x - k)
        pk = self.peak[k] + (self.peak[k + 1] - self.peak[k]) * (x - k)
        a = self.rot + u * TAU + math.pi / 2
        ca, sa = np.cos(a), np.sin(a)
        r0 = R + 20 + D0[np.round(mm * HALF).astype(int)] * 1.12
        length = 5 + 175 * v ** 1.35 * amt * quiet
        lane = 5 - np.clip(np.floor(v * 5.2), 0, 5).astype(int)
        colours = np.concatenate([L[lane], np.full((BAR_COUNT, 1), 0.92)], 1)
        s.lines(ca * r0, sa * r0, ca * (r0 + length), sa * (r0 + length), 3.4, colours)
        up = pk > 0.16
        rp = (r0 + 14 + 175 * pk ** 1.35 * amt * quiet)[up]
        s.lines(ca[up] * rp, sa[up] * rp, ca[up] * (rp + 3), sa[up] * (rp + 3), 3, _colour(hot, 0.85))
        first = s.count

        # -- painted over: the colour layers trailing behind the white ring
        for k in range(6, 0, -1):
            D = self._back(k * 3 - 2)[self.mirror]
            outer, inner = R + 2 + k * 1.7 + D * (0.5 + k * 0.17), R - 3 - D * 0.1
            s.band(rc * outer, rs * outer, rc * inner, rs * inner, _colour(L[k - 1], quiet))
        second = s.count

        # -- added up again: silk threads between inner and outer edge
        D = D0[self.mirror]
        wave = np.arange(NR) * 0.42
        for q in range(11):
            edge = _mix(-0.50, 1.62, q / 10) * D
            r = R + edge + D * 0.16 * np.sin(wave * (1 + q % 3) + T * 9 + q * 0.8)
            r = np.append(r, r[0])
            s.path(np.append(rc, rc[0]) * r, np.append(rs, rs[0]) * r, 1, _colour(hot, 0.34))

        # the white-hot ring
        outer, inner = R + 3.5 + D * 0.40, R - 3.5 - D * 0.30
        s.band(rc * outer, rs * outer, rc * inner, rs * inner, _colour(hot, 0.55 if m.hush >= 0 else 1))

        # shockwaves on every kick
        circle = np.linspace(0, TAU, 129)
        for h in m.kicks:
            if h.dt < 0.9:
                p = h.v * math.exp(-4.2 * h.dt) * amt
                r = R + 30 + 760 * h.dt ** 0.8
                s.path(np.cos(circle) * r, np.sin(circle) * r, 1 + 9 * p, _colour(L[1], min(1, 0.55 * p)))
        # shapes on every snare
        if m.loud:
            for h in m.snares:
                if h.dt > 0.8:
                    continue
                p = h.v * math.exp(-4.6 * h.dt) * amt
                n = (6, 5, 8, 6)[h.id % 4]
                r = (R * 1.3 + 560 * h.dt ** 0.85) / math.cos(math.pi / n)
                turn = h.id * 0.7 + h.dt * 1.6 * self.dir
                for z in (1, 0.9):
                    t = turn * (-1 if z < 1 else 1) + np.arange(n + 1) / n * TAU
                    s.path(np.cos(t) * r * z, np.sin(t) * r * z, 1.5 + 3 * p, _colour(accent, min(1, 0.8 * p)))

        sp = self.sp
        if len(sp):
            left = 1 - sp[:, 4] / sp[:, 5]
            k = 0.022 + 0.02 * left
            colours = np.concatenate([sp[:, 9:12], (left * 0.95)[:, None]], 1)
            s.lines(sp[:, 0], sp[:, 1], sp[:, 0] - sp[:, 2] * k, sp[:, 1] - sp[:, 3] * k, sp[:, 6], colours)

        # lightning
        h = m.snares[0] if m.snares else None
        if h and m.loud and h.dt < 0.26:
            step = math.floor(h.dt * 30)
            for i in range(8 if h.v > 0.8 else 4):
                seed = h.id * 13 + i * 71 + step * 7
                a = _hash(h.id * 5 + i) * TAU
                b = a + (_hash(seed + 1) - 0.5) * 1.1
                r1 = R + 90 + 270 * _hash(h.id + i * 3)
                self._bolt(math.cos(a) * (R + 4), math.sin(a) * (R + 4), math.cos(b) * r1, math.sin(b) * r1,
                           seed, (1 - h.dt / 0.26) * amt)
        self._orbits(True)
        self.parts = (first, second, s.count)

    def _bolt(self, x0, y0, x1, y1, seed, a):
        pts = np.array([[x0, y0], [x1, y1]])
        amp = math.hypot(x1 - x0, y1 - y0) * 0.2
        for _ in range(5):
            p, q = pts[:-1], pts[1:]
            d = q - p
            length = np.maximum(np.hypot(d[:, 0], d[:, 1]), 1)
            seeds = seed + 1 + np.arange(len(p))
            seed += len(p)
            o = np.sin(seeds * 127.1 + 311.7) * 43758.5453
            o = ((o - np.floor(o)) - 0.5) * 2 * amp / length
            middle = (p + q) / 2 + np.stack([-d[:, 1] * o, d[:, 0] * o], 1)
            grown = np.empty((len(pts) + len(p), 2))
            grown[0::2], grown[1::2] = pts, middle
            pts = grown
            amp *= 0.52
        a = min(1.0, a)
        self.shapes.path(pts[:, 0], pts[:, 1], 13, _colour(self.look.layers[1], 0.34 * a))
        self.shapes.path(pts[:, 0], pts[:, 1], 3.2, _colour(self.look.hot, a))

    def _orbits(self, front):
        """Two orbits of particles tumbling around the ring."""
        T = self.m.T
        for o in range(2):
            tilt = 1.12 + 0.3 * math.sin(T * 0.5 + o * 2)
            yaw = T * (-0.55 if o else 0.42) + o * 1.4
            r = self.R * (1.5 + o * 0.26)
            i = np.arange(84)
            a = i / 84 * TAU + T * (-0.9 if o else 0.7)
            v = self.spec[30 + i % 30]
            rr = r + 46 * v * self.amt
            x, y0 = np.cos(a) * rr, np.sin(a) * rr
            y, z = y0 * math.cos(tilt), y0 * math.sin(tilt)
            p = 900 / (900 - z)
            X = (x * math.cos(yaw) - y * math.sin(yaw)) * p
            Y = (x * math.sin(yaw) + y * math.cos(yaw)) * p
            far = np.hypot(X, Y)
            show = (z > 0) if front else (z <= 0) & (far >= self.R)
            alpha = np.clip(0.3 + 0.18 * (z / r + 1) + v * 0.5, 0, 1) * np.where(far < self.R - 8, 0.55, 1)
            rgb = self.look.hot if o else self.look.layers[1]
            colours = np.concatenate([np.broadcast_to(rgb, (84, 3)), alpha[:, None]], 1)
            self.shapes.dots(X[show], Y[show], ((0.7 + 1.7 * v) * p * p)[show], colours[show])

    # ------------------------------------------------------- graphics card

    def _render(self, dt, live):
        gl, m, k, f60 = self.gl, self.m, self.look, dt * 60
        T, amt = m.T % 600, self.amt

        data = self.shapes.data[:self.shapes.count]
        data[:, 0] += self.x
        data[:, 1] += self.y
        self.shape_vbo.orphan()
        self.shape_vbo.write(data.tobytes())
        self.geo_ms.use()
        self.geo_ms.clear(0, 0, 0, 0)
        gl.enable(gl.BLEND)
        a, b, c = self.parts
        for start, end, mode in ((0, a, gl.ONE), (a, b, gl.ONE_MINUS_SRC_ALPHA), (b, c, gl.ONE)):
            gl.blend_func = gl.SRC_ALPHA, mode
            if end > start:
                self.shape_vao.render(gl.TRIANGLES, end - start, start)
        gl.disable(gl.BLEND)
        gl.copy_framebuffer(self.geo, self.geo_ms)
        self.t_geo.build_mipmaps()

        zoom = 0.9 + 5.5 * self.K + 1.6 * m.wob * self.E + 15 * self.impact
        if m.build:
            zoom = -1.2 - 3.4 * m.build
        if m.hush >= 0:
            zoom = -13

        u = self.flow
        self.f_flow[1].use()
        self.t_flow[0].use(0)
        self.t_geo.use(1)
        u["uPrev"], u["uGeo"] = 0, 1
        u["uC"], u["uT"] = (self.x, self.y), T
        u["uZoom"] = zoom * f60
        u["uSwirl"] = self.dir * (0.5 + 2.2 * m.wob * self.E + 2.5 * m.build) * f60
        u["uTurb"] = (0.7 + 2.6 * self.E) * f60
        u["uInj"] = 0.034 * f60 * (0.65 + 0.5 * self.E)
        u["uDecay"] = tuple(float(d) ** f60 for d in k.decay)
        u["uTint"] = tuple(k.tint)
        self.flow_vao.render(gl.TRIANGLES, 3)
        self.t_flow[1].build_mipmaps()
        self.t_flow.reverse()
        self.f_flow.reverse()

        waves = [(0.0, 0.0, 1.0)] * 5
        for i, h in enumerate(m.kicks[:5]):
            push = (1 if h.dt < 1 else 0) * h.v * (46 if self.impact > 0.2 and i == 0 else 17)
            waves[i] = (self.R + 40 + 760 * h.dt ** 0.8, push * math.exp(-3.4 * h.dt) * amt, 34 + 60 * h.dt)
        s0 = m.snares[0] if m.snares else None
        glitch = 0
        if m.dropT < 0.16 and m.drop_power == 1:
            glitch = 90
        elif s0 and m.loud and s0.v > 0.9 and _hash(s0.id + 3) > 0.45 and s0.dt < 0.075:
            glitch = 34

        u = self.main
        self.full.use()
        for i, t in enumerate((self.t_geo, self.t_flow[0], self.t_back, self.t_cover)):
            t.use(i)
        u["uGeo"], u["uFb"], u["uBack"], u["uCov"] = 0, 1, 2, 3
        u["uC"], u["uT"], u["uK"], u["uE"] = (self.x, self.y), T, self.K, self.E
        u["uRc"] = self.R - 15
        u["uCA"] = (0.8 + 3.4 * self.K + 4.5 * m.S * (1 if m.loud else 0.4) + 20 * self.impact) * min(1.2, amt)
        u["uKal"] = self.kal if self.kal > 0.01 else 0.0
        u["uFlare"] = (0.10 + 1.1 * self.K + 2.2 * self.impact) * (0.3 if m.hush >= 0 else 1)
        u["uGl"], u["uGs"] = glitch * amt, math.floor(T * 24)
        u["uSpin"], u["uDir"] = T * 0.6, self.dir
        u["uHush"] = _smooth(0, 0.4, m.hush) if m.hush >= 0 else 0.0
        u["uTint"], u["uBase"], u["uAdj"] = tuple(k.tint), tuple(k.base), tuple(k.adj)
        u["uW"] = waves
        u["uLive"] = live
        self.main_vao.render(gl.TRIANGLES, 3)

        self.out.use()
        self.t_full.use(0)
        self.shrink["src"] = 0
        self.shrink_vao.render(gl.TRIANGLES, 3)
        self.out.read_into(self.pixels, components=4)
