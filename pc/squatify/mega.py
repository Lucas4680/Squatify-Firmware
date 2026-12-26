"""The big drop: what happens when, from the build-up to the last seconds.

The picture is finished by then. This bends, breaks and multiplies it, see MEGA
in shaders.py. Everything follows the music: the kicks throw the camera around
and the snares cut the picture into slices.
"""

import math

import numpy as np

from .motion import Follower, Spring, clamp, mix, smooth

TAU = 2 * math.pi
PIECES = 26
HOLD, END = 14.0, 19.0           # seconds: goes on at full strength, and is over
CALM = dict(uPunch=1.0, uRoll=0.0, uSplit=0.0, uFlash=0.0, uNegative=0.0, uTunnel=0.0, uFold=0.0,
            uSlice=0.0, uPull=0.0, uStar=0.0, uShard=0.0, uTurnS=0.0, uBlast=(0.0, 0.0), uTiles=0.0, uHue=0.0, uShake=(0.0, 0.0))


def _hash(n):
    s = math.sin(n * 127.1 + 311.7) * 43758.5453
    return s - math.floor(s)


class Mega:
    def __init__(self, strobe=False):
        self.strobe = strobe            # also flash quickly
        self.off = False                # the ultra drop does it instead
        self.level = 0.0                # 0 nothing, 1 all of it
        self.tension = 0.0              # how much it was building up
        self.pull = Follower(0.0, 0.045, 0.03)
        self.punch = Spring(1.0, 0.20, 0.45)
        self.roll = Spring(0.0, 0.30, 0.40)
        self.speed = 0.0
        self.kick = self.snare = None
        self.count = 0                  # kicks since the drop
        self.last_drop = 99.0
        self.wild = False               # the second look
        self.shake = 0.0, 0.0
        self.hide = 0.0                 # how much of the title is gone
        i = np.arange(PIECES)
        r, a = np.sqrt((i + 0.6) / PIECES) * 0.96, i * 2.39996 + np.sin(i * 7.7) * 0.35
        self.pieces = [(float(x), float(y)) for x, y in zip(r * np.cos(a), r * np.sin(a))]

    @property
    def busy(self):
        return self.level > 0.004 or self.tension > 0.03 or self.pull.value > 0.004

    def follow(self, m, dt, amount):
        """Once per picture, before anything is drawn."""
        self.amount = amt = 0.0 if self.off else min(1.3, amount)
        if m.dropT < self.last_drop and m.dropT < 0.2:
            self.count = 0
            self.wild = m.kaleido
            self.roll.speed += 9.0 * m.drop_power * amt
            self.punch.speed += 9.0 * m.drop_power * amt
        self.last_drop = m.dropT
        self.tension = max(m.build, self.tension * math.exp(-dt / 1.2)) if m.dropT > 1 and not self.off else 0.0
        level = m.drop_power ** 2 * (1 - smooth(HOLD, END, m.dropT))
        self.level = level * min(1.0, amt) * (1 - smooth(0.1, 0.5, m.build))
        L = self.level

        kick, snare = m.kicks[0] if m.kicks else None, m.snares[0] if m.snares else None
        self.beat = math.exp(-6.5 * kick.dt) * kick.v if kick else 0.0
        if kick and kick.id != self.kick:
            self.kick = kick.id
            if kick.dt < 0.15 and L > 0.02:
                self.count += 1
                self.punch.speed += 4.6 * L * kick.v
                self.roll.speed += (3.6 if self.count % 2 else -3.6) * L * kick.v
        self.cut = math.exp(-9 * snare.dt) if snare and snare.dt < 0.35 else 0.0
        self.seed = float(snare.id % 97) if snare else 0.0

        # In the silence before the drop everything falls into the middle.
        collapse = smooth(-0.05, 0.24, m.hush) if m.hush >= 0 and self.tension > 0.25 else 0.0
        self.pull.to((0.24 * self.tension ** 2 + 0.95 * collapse) * amt if m.dropT > 0.3 else 0.0, dt)
        self.star = collapse
        self.hide = collapse

        self.speed += dt * (0.45 + 1.8 * math.exp(-0.9 * m.dropT) + 2.4 * self.beat) * L
        T = m.T
        far = (70 * math.exp(-2.6 * m.dropT) * m.drop_power + 13 * self.beat * L + 12 * self.tension ** 3) * amt
        self.shake = (far * (math.sin(T * 61) + 0.6 * math.sin(T * 97 + 1)) * 0.6,
                      far * (math.sin(T * 71 + 2) + 0.6 * math.sin(T * 113)) * 0.6)
        return L

    def numbers(self, m, dt, radius):
        """What the shader needs."""
        L, t, amt, T = self.level, m.dropT, self.amount, m.T
        P = m.drop_power * amt
        out = dict(CALM)
        punch = self.punch.to(1.0 + 0.10 * L, dt)
        roll = self.roll.to(0.0, dt) + 0.10 * L * math.sin(T * 1.9)
        out["uPunch"] = clamp(punch, 0.8, 1.9) * (1 + 0.22 * self.tension ** 2 * (1 - self.star))
        out["uRoll"] = roll + 0.05 * self.tension ** 2 * math.sin(T * 23)
        out["uShake"] = self.shake
        out["uSplit"] = min(0.7, 0.62 * P * math.exp(-3.4 * t) + 0.16 * self.beat * L + 0.10 * self.tension ** 3)
        out["uTunnel"] = L * smooth(0.04, 0.35, t)
        out["uSlice"] = 260 * self.cut * L if t > 0.5 else 0.0
        out["uPull"] = clamp(self.pull.value)
        out["uStar"] = self.star * (0.75 + 0.25 * math.sin(T * 40))

        # The cover breaks, hangs in the air and snaps back together, and
        # again on every eighth beat.
        if L > 0.01:
            shard = P * (1 - math.exp(-9 * t)) * (1 - smooth(0.75, 1.25, t))
            since = m.kicks[0].dt if m.kicks else 9.0
            if t > 1.4 and self.count % 8 == 1:
                shard = max(shard, 0.42 * L * (1 - math.exp(-30 * since)) * (1 - smooth(0.10, 0.42, since)))
            out["uShard"], out["uTurnS"] = shard, 5.0 * shard
            four = self.count // 4
            fold = four % 2 == 1 if self.wild else four % 4 == 3
            out["uFold"] = float(L > 0.3 and t > 1.3 and fold)
            # The screen splits into four and then nine for the last two
            # kicks before every new pattern.
            if t > 2 and L > 0.3 and self.count % 8 in (7, 0):
                out["uTiles"] = 2.0 if self.count % 8 == 7 else 3.0
            out["uHue"] = L * (0.7 * t + 0.5 * self.count)
        if t < 1.2:
            out["uBlast"] = 60 + 1500 * t ** 0.85, 1.25 * P * math.exp(-3.0 * t)
        flash = P * math.exp(-t / 0.055)
        if self.strobe and L > 0.02:
            # A burst right on the drop, and a short one on every eighth beat.
            on = (t * 12) % 1 < 0.42
            if 0.12 < t < 1.3:
                flash = max(flash, 0.75 * L * on * (1 - 0.5 * t))
                out["uNegative"] = L * float((t * 6) % 1 > 0.72)
            elif self.count % 8 == 0 and m.kicks and m.kicks[0].dt < 0.42 and t > 2:
                flash = max(flash, 0.55 * L * ((m.kicks[0].dt * 12) % 1 < 0.42))
            elif self.cut > 0.45 and self.count % 4 == 2:
                out["uNegative"] = L
        out["uFlash"] = clamp(flash)

        waves = [(0.0, 1.0, 0.0)] * 4
        if t < 1.6:
            waves[0] = 1150 * t ** 0.8, 95 + 60 * t, 330 * P * math.exp(-2.2 * t)
        for i, k in enumerate(m.kicks[:3]):
            if k.dt < 0.9 and L > 0.02:
                waves[i + 1] = radius + 1000 * k.dt ** 0.85, 70.0, 120 * L * k.v * math.exp(-3.2 * k.dt)
        return dict(out, uWave=waves, uSpeed=self.speed % 1000, uTwist=0.9 + 0.5 * math.sin(T * 0.7),
                    uBeat=self.beat * L, uSeed=self.seed, uRc=radius, uCen=self.pieces, uT=T % 36000,
                    uKeep=mix(1.0, 0.50, L))
