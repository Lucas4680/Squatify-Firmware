"""What kind of music is this? Worked out from the drums, the colour of the
sound and the melody, over the first 10 to 20 seconds with drums in them."""

import math
from dataclasses import astuple, dataclass

import numpy as np

from .motion import clamp, smooth


@dataclass
class Kind:
    """Each from 0 to 1. More than one can be true."""

    four: float = 0.0       # a kick on every beat: house, techno, trance
    half: float = 0.0       # half as fast as it counts: dubstep, trap
    broken: float = 0.0     # breakbeats, drum and bass, kicks between the beats
    hard: float = 0.0       # distorted, aggressive, dense
    bright: float = 0.0     # euphoric, uplifting
    dark: float = 0.0
    wobble: float = 0.0     # a moving bass
    vocal: float = 0.0      # someone sings, or an instrument that glides like a voice
    calm: float = 0.0       # gentle music


# How well each note fits into a major and into a minor key, by ear (Krumhansl and Kessler, 1982).
MAJOR = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)
MINOR = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)


class KindFinder:
    EVERY = 0.1             # seconds between two looks
    LONG = 150.0            # seconds the averages reach back

    def __init__(self):
        self.kind = Kind()
        keys = np.array([np.roll(p, k) for p in (MAJOR, MINOR) for k in range(12)])
        keys -= keys.mean(1, keepdims=True)
        self.keys = keys / np.linalg.norm(keys, axis=1, keepdims=True)
        self.wait = 0.0
        self.new_song()

    def new_song(self):
        self.means = {}             # averages of what was heard, and over how many seconds
        self.rising = self.risen = 0.0      # how big the build-up is now, and the biggest one was
        self.found = Kind()         # what this time tells
        self.then = None            # what the song was the last time

    def recall(self, values):
        """This song played before, and this is what it was."""
        self.then = Kind(*(clamp(float(v)) for v in values))

    def update(self, dt, a):
        """a: the analyser."""
        self.wait -= dt
        if self.wait <= 0:
            self.wait = self.EVERY
            if a.quiet_for < 0.25:
                self._look(a)
                self.found = self._judge()
        # Slowly, so that nobody sees it change.
        way, aim = 1 - math.exp(-dt / 1.5), self.then or self.found
        self.kind = Kind(*(old + (new - old) * way for old, new in zip(astuple(self.kind), astuple(aim))))

    # -- collecting

    def _add(self, name, value, weight=1.0):
        mean, seconds = self.means.get(name, (0.0, 0.0))
        weight *= self.EVERY
        seconds = min(seconds + weight, self.LONG)
        self.means[name] = mean + (value - mean) * weight / max(seconds, 1e-6), seconds

    def _get(self, name, before=0.0):
        """The average, or a value that says nothing as long as there is little to go by."""
        mean, seconds = self.means.get(name, (0.0, 0.0))
        return before + (mean - before) * min(1.0, seconds / 6)

    def _look(self, a):
        # Drums show what a song is, and its drops most of all.
        loud, much = min(1.0, a.slow / a.slow_peak), 3.0 if a.story.part == "drop" else 1.0
        self._add("drive", a.drive, loud * much)
        self._add("sure", a.rhythm.sure, loud * much)
        self._add("notes", a.tone.chord.value, loud)
        self._add("glide", a.tone.gliding, loud)
        weight = loud * (much if a.drive > 0.35 else 0.1)
        power = a.colour ** 2
        self._add("all", float(power.sum()), weight)
        self._add("air", float(power[64:].sum()), weight)           # above 5 kHz
        middle = a.colour[28:68] + 1e-6                             # 300 Hz to 6 kHz
        self._add("flat", float(np.exp(np.log(middle).mean()) / middle.mean()), weight)
        if a.drive > 0.35 and a.rhythm.sure > 0.6 and a.story.known > 8:
            self._look_at_drums(a.story.pattern, a.rhythm.bpm, much)
        self.rising = smooth(9, 16, a.finder.riser_lately)
        if a.story.part in ("build", "hush"):
            self.risen = max(self.risen, self.rising)

    def _look_at_drums(self, pattern, bpm, weight):
        """pattern: beat in the bar x eighth of a beat x kick and snare."""
        kicks, snares = pattern[:, :, 0], pattern[:, :, 1]
        kick, snare = (np.sort(x, None)[-3:].mean() + 1e-6 for x in (kicks, snares))
        self._add("kick on all", float(kicks[:, 0].min() / kick), weight)
        self._add("snare on all", float(snares[:, 0].min() / snare), weight)
        self._add("kick between", float(np.sort(kicks[:, 2:7], None)[-2:].mean() / kick), weight)
        self._add("snare on three", float((snares[2, 0] - max(snares[1, 0], snares[3, 0])) / snare), weight)
        self._add("bpm", bpm, weight)

    # -- judging. The limits come from songs of which the kind was known.

    def _judge(self):
        k = Kind()
        fast, drive, full = self._get("bpm"), self._get("drive", 0.3), self._get("flat")
        # Music with few drums is calm. A piano can be as lively as drums, but
        # it does not keep a steady beat.
        few = 1 - smooth(0.15, 0.42, drive * (0.5 + 0.5 * self._get("sure", 1.0)))
        # So is a slow beat with a soft sound,
        slow = smooth(100, 84, self._get("bpm", 120.0)) * smooth(0.62, 0.5, full)
        # but nothing that builds up like for a big drop.
        k.calm = max(few, 0.7 * slow) * (1 - 0.9 * max(self.rising, self.risen))

        kicks, three = self._get("kick on all"), max(0.0, self._get("snare on three"))
        k.four = smooth(0.5, 0.72, kicks - 0.8 * three) * smooth(0.42, 0.6, self._get("snare on all"))
        k.half = smooth(0.15, 0.38, three) * smooth(105, 125, fast) * (1 - k.four) * (1 - k.calm)
        between = smooth(0.6, 0.95, self._get("kick between")) * smooth(0.65, 0.42, self._get("kick on all", 1.0))
        k.broken = max(smooth(152, 165, fast), between * smooth(95, 125, fast)) * (1 - k.four) * (1 - k.half)
        k.broken *= 1 - k.calm
        # Half as fast with a full, rough sound: that is dubstep, where the bass moves.
        k.wobble = k.half * smooth(0.62, 0.73, full)
        # Distortion fills the gaps between the notes.
        k.hard = max(smooth(0.70, 0.82, full), 0.9 * k.wobble, 0.8 * k.four * smooth(141, 149, fast),
                     0.6 * k.broken * smooth(155, 168, fast))
        k.hard *= smooth(0.3, 0.55, drive)
        k.vocal = smooth(0.09, 0.22, self._get("glide"))
        air = 10 * math.log10(max(self._get("air"), 1e-12) / max(self._get("all"), 1e-9))
        major = self._major()
        k.bright = 0.6 * smooth(-0.15, 0.18, major) + 0.4 * smooth(-24, -12, air)
        k.dark = 0.6 * smooth(0.12, -0.2, major) + 0.4 * smooth(-14, -26, air)
        return k

    def _major(self):
        """Above 0 the notes fit better into a major key, below 0 into a minor one."""
        notes = self._get("notes", np.zeros(12))
        notes = notes - np.mean(notes)
        fits = self.keys @ notes / max(float(np.linalg.norm(notes)), 1e-6)
        return float(fits[:12].max() - fits[12:].max())
