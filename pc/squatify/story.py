"""Follows the song: which part it is in, how far a build-up has come, when the
next drop is due, and whether the drums stumble."""

import math

import numpy as np

from .drops import NEVER
from .motion import clamp, smooth

PARTS = ("none", "calm", "groove", "build", "hush", "drop")
LONGEST = 64            # beats after which a drop has become the usual thing


class Story:
    def __init__(self, rhythm, bars, finder):
        self.rhythm, self.bars, self.finder = rhythm, bars, finder
        self.part = "none"
        self.part_from = 0.0            # the beat it began on
        self.drop_at = -NEVER           # the moment its first hit began
        self.drop_beat = None           # and the beat it was
        self.drop_power = 0.0
        self.drops = 0
        self.gone = None                # the beat the bass went away
        self.rise = 0.0
        self.drop_in, self.drop_in_sure = NEVER, 0.0
        # What the drums usually do: beat in the bar, eighth of a beat, kick and snare.
        self.pattern = np.zeros((4, 8, 2))
        self.known = 0.0                # in how many beats that was learned
        self.missed = 0                 # kicks that did not come, one after the other
        self.last_kick = 0.0            # the beat of the last one that did
        self.extra = 0.0                # snares nobody expected
        self.fill = 0.0

    def new_song(self):
        self.drops = self.missed = 0
        self.gone = self.drop_beat = None
        self.rise = self.fill = self.extra = self.known = 0.0
        self.drop_at = -NEVER
        self.pattern *= 0
        self._begin("calm" if self.part != "none" else "none")

    def _begin(self, part, beat=None):
        self.part = part
        self.part_from = self.rhythm.shown if beat is None else beat

    def drop(self, began, power, now):
        """A drop began at this moment, a little while ago."""
        r = self.rhythm
        self.drop_at, self.drop_power = began, power
        self.drops += 1
        beat = r.at(began)
        if r.period and abs(beat - round(beat)) < 0.12:
            beat = round(beat)
            self.bars.begin_at(beat, 4.0 * power)
        self.drop_beat = beat if r.period else r.shown - (now - began) * r.speed
        self._begin("drop", self.drop_beat)
        self.rise, self.gone = 0.0, None
        self.known = min(self.known, 8.0)       # the drums will be different now

    def relaid(self):
        """The beat was found just now, or it is not where it seemed to be. If
        there was a drop a moment ago, it began on one, so count anew from
        there. Whoever follows that count would not like to go back, so rather
        leave out up to a bar."""
        r = self.rhythm
        if self.drop_beat is None or r.shown - self.drop_beat > LONGEST:
            return
        first = round(r.at(self.drop_at))
        self.bars.begin_at(first, 4.0 * self.drop_power)
        self.drop_beat = first - 4 * math.ceil((first - self.drop_beat - 0.5) / 4)
        if self.part == "drop":
            self.part_from = self.drop_beat

    # -- once per picture

    def update(self, now, dt, a):
        """a: the analyser with its levels."""
        r, f = self.rhythm, self.finder
        # A bar without any bass note: it went away with the last one.
        away = now - f.bass_at > max(1.2, 3.3 * r.period)
        if self.gone is None and away:
            self.gone = r.at(f.bass_at) if r.period else r.shown - (now - f.bass_at) * r.speed
        elif not away and f.no_bass == 0:
            self.gone = None

        part = self._part(now, a)
        beats = r.shown - self.part_from
        if part != self.part and (beats > 2 or part in ("hush", "none", "build") or self.part in ("hush", "none")):
            # A break is only noticed after a while.
            late = part == "calm" and self.gone is not None and self.part_from < self.gone
            self._begin(part, self.gone if late else None)
        self._follow_rise(dt)
        self._look_ahead(now)

        # Drums that stop for longer than a bar are a new part, not a gap.
        away = r.shown - self.last_kick
        gap = (0.6 if self.missed == 1 else 1.0) * smooth(6.0, 4.0, away) if self.missed else 0.0
        self.extra = max(0.0, self.extra - dt / 0.5)
        aim = max(gap, clamp(self.extra)) if self.part in ("groove", "drop") else 0.0
        self.fill += (aim - self.fill) * (1 - math.exp(-dt / (0.03 if aim > self.fill else 0.12)))

    def _part(self, now, a):
        f, part = self.finder, self.part
        gone = self.gone is not None
        # A gap between two notes of a quiet passage is nothing special.
        special = part in ("build", "hush") or part != "calm" and f.dense > 0.35
        if f.hush_from is not None and a.quiet_for < 1.5 and special:
            return "hush"
        if a.quiet_for > 0.25:
            return "none"
        if f.build > 0.12 and (f.riser > 3 or f.build > 0.8 or part == "build"):
            return "build"
        if part == "drop":
            if gone:
                return "calm"
            return "drop" if self.rhythm.shown - self.part_from < LONGEST else "groove"
        if a.drive > 0.30 and not gone:
            return "groove"
        if a.drive < 0.20 or gone:
            return "calm"
        return "calm" if part in ("build", "hush", "none") else part

    def _follow_rise(self, dt):
        """How far a build-up has come only ever grows, until it is over."""
        f = self.finder
        if self.part not in ("build", "hush") and f.tension < 0.1:
            self.rise = max(0.0, self.rise - 2.0 * dt)
            return
        beats = self.rhythm.shown - self.gone if self.gone is not None else 0.0
        come = 0.35 + 0.45 * min(1.0, beats / 32) + 0.2 * smooth(4, 14, f.riser)
        self.rise = max(self.rise, min(1.0, f.tension) * come)

    def _look_ahead(self, now):
        """When the drop is due, as far as the bars tell. This is right two
        times out of three, so it never claims to be sure."""
        self.drop_in, self.drop_in_sure = NEVER, 0.0
        r, b, f = self.rhythm, self.bars, self.finder
        if not r.period or self.gone is None or self.part not in ("build", "hush"):
            return
        beat = r.at(now)
        trust = r.sure * b.sure * clamp(2 * f.tension)
        start = round((self.gone - b.first) / b.length) * b.length + b.first
        if self.part == "hush":
            # It ends with the bar, and nearly always with a group of four bars.
            left = b.to_one(beat)
            odd = round((beat + left - start) / b.length) % 4
            self.drop_in, self.drop_in_sure = left * r.period, (0.7, 0.1, 0.2, 0.1)[odd] * trust
            return
        # The next multiple of 16 beats since the bass went away.
        left = (start - beat) % (4 * b.length)
        self.drop_in = left * r.period
        self.drop_in_sure = 0.4 * trust * self.rise

    # -- the drums

    def drums(self, eighth, kick, snare):
        """What was heard in the eighth of a beat with this number, compared
        with what usually comes there."""
        beat = eighth / 8
        usual = self.pattern[int(beat - self.bars.first) % self.bars.length % 4, eighth % 8]
        if self.known > 12:
            if usual[0] > 0.5:
                self.missed = self.missed + 1 if kick < 0.35 * usual[0] else 0
            if snare > usual[1] + 0.4 and usual[1] < 0.35:
                self.extra = min(1.0, self.extra + 0.3)
        if kick > 0.4:
            self.last_kick = beat
        usual += (np.array([kick, snare]) - usual) * (0.5 if self.known < 8 else 0.2)
        self.known += 0.125
