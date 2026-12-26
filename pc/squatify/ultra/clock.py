"""Turns the music into movement: beats, jolts and the time of the worlds."""

import math

from ..audio import NEVER
from ..motion import Follower, clamp, mix, smooth
from ..rhythm import USUAL
from .stage import Scene


def jolt(hits, fall, rise=0.006):
    """The strength of the last hits: there at once, but never as a jump."""
    level = 0.0
    for h in hits:
        if 0 <= h.dt < 3:
            level = max(level, h.v * (1 - math.exp(-h.dt / rise)) * math.exp(-fall * h.dt))
    return level


class Clock:
    def __init__(self):
        self.time = 0.0             # of the worlds
        self.travel = 0.0
        self.pace = 1.0             # how fast that time runs
        self.speed = 1.0
        self.kicks = []             # the last eight
        self.count = self.count_snares = 0      # since the drop
        self._kick = self._snare = None
        self.drop_t = NEVER
        self.beats = -1.0
        self.bpm = USUAL
        self.still = Follower(0.0, 0.05, 0.12)

    def follow(self, m, dt):
        """Once per picture."""
        if m.dropT < self.drop_t and m.dropT < 0.5:
            self.count = self.count_snares = 0
        self.drop_t = m.dropT
        if m.bpm > 0:
            self.bpm = m.bpm
        self.beats = m.drop_beat if m.drop_beat >= 0 else m.dropT * self.bpm / 60

        kick, snare = m.kicks[0] if m.kicks else None, m.snares[0] if m.snares else None
        if kick and kick.id != self._kick:
            self._kick = kick.id
            self.count += 1
        if snare and snare.id != self._snare:
            self._snare = snare.id
            self.count_snares += 1
        known = {h.id: h for h in self.kicks}
        for h in self.kicks:
            h.dt += dt
        known.update((h.id, h) for h in m.kicks)
        self.kicks = sorted((h for h in known.values() if h.dt < 6), key=lambda h: h.dt)[:8]

        self.kick, self.kick_slow = jolt(m.kicks, 7.5), jolt(m.kicks, 2.6)
        self.snare = jolt(m.snares, 9.0)

        # When the music stops for a moment, so does the world.
        stop = max(m.fill if self.kick_slow < 0.3 else 0.0,
                   1.0 if m.hush >= 0 or m.silent else 0.0)
        still = self.still.to(stop, dt)
        # The first moment of a drop is seen in slow motion.
        start = mix(0.10, 1.0, smooth(0.04, 0.42, m.dropT))
        self.pace = mix(1.0, 0.05, still) * start
        self.speed = self.pace * (0.55 + 0.45 * clamp(m.energy) + 2.2 * self.kick)
        self.time += self.pace * dt
        self.travel += self.speed * dt

    def scene(self, m, dt, colours, start_beat=0.0, start_t=0.0, **more):
        """What a world gets. start_beat and start_t: when it came on, in
        beats and in seconds since the drop."""
        return Scene(
            t=self.time, dt=self.pace * dt, drop_t=m.dropT, drop_beats=self.beats, beats=max(0.0, self.beats - start_beat),
            travel=self.travel, speed=self.speed, kick=self.kick, kick_slow=self.kick_slow, snare=self.snare,
            hat=m.Ht, bass=m.wob, kicks=self.count, snares=self.count_snares, music=m, colours=colours,
            extra=dict(kicks=self.kicks, bps=self.bpm / 60, pace=self.pace, real_dt=dt, scene_t=m.dropT - start_t),
            **more)
