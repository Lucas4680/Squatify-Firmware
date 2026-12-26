"""Listens to the notes: the chord, the melody, and whether someone sings."""

import numpy as np

from .motion import Follower, clamp, smooth


class Tone:
    SIZE = 8192

    def __init__(self, rate):
        size = self.SIZE
        rise = size - 1200
        window = np.empty(size, np.float32)
        window[:rise] = np.sin(0.5 * np.pi * (np.arange(rise) + 0.5) / rise) ** 2
        window[rise:] = np.cos(0.5 * np.pi * (np.arange(1200) + 0.5) / 1200) ** 2
        self.window = window / window.sum() * 2
        # Every third of a semitone from 100 Hz up to 5 kHz.
        self.lowest, self.per = 43.0, 3         # MIDI note of 98 Hz
        self.notes = self.lowest + np.arange(int((108 - self.lowest) * self.per)) / self.per
        where = 440 * 2 ** ((self.notes - 69) / 12) * size / rate
        self.i = np.minimum(where.astype(int), size // 2 - 1)
        self.f = (where - self.i).astype(np.float32)
        self.tilt = (440 * 2 ** ((self.notes - 69) / 12) / 1000) ** 0.4
        n, wide = len(self.notes), 2 * self.per
        self.below, self.above = np.maximum(0, np.arange(n) - wide), np.minimum(n, np.arange(n) + wide + 1)
        self.fold = np.zeros((12, n), np.float32)
        for k, note in enumerate(self.notes):
            near = round(note)
            if near <= 91:
                middle = np.exp(-0.5 * ((note - 66) / 14) ** 2)
                self.fold[near % 12, k] = max(0.0, 1 - 2 * abs(note - near)) * middle
        self.chord = Follower(np.zeros(12), 0.10, 0.28)
        self.lead, self.lead_on = 0.5, 0.0
        self.note = 72.0
        self.since = 0.0
        self.sum = np.zeros(len(self.notes), np.float32)     # of the levels since the last beat
        steps = [round(12 * self.per * np.log2(h)) for h in (1, 2, 3, 4, 5)]
        self.partials = list(zip(steps, (1.0, 0.8, 0.6, 0.45, 0.35)))
        # Quarters of a semitone from 440 Hz up, to see voices glide.
        where = np.minimum(440 * 2 ** (np.arange(157) / 48) * size / rate, size // 2 - 1)
        self.fine_i = where.astype(int)
        self.fine_f = where - self.fine_i
        self.lately = [np.zeros(156)] * 2
        self.gliding = 0.0

    def _sharpen(self, level):
        """What sticks out from its surroundings of about four semitones."""
        sums = np.concatenate([[0.0], np.cumsum(level)])
        return np.maximum(0, level - 1.15 * (sums[self.above] - sums[self.below]) / (self.above - self.below))

    def _follow_glides(self, size, dt):
        """The partials of a voice move all the time, by less than a semitone
        and all in the same direction. Those of most instruments stay where
        they are until the next note. gliding is how often that happens."""
        sums = np.concatenate([[0.0], np.cumsum(size * size)])
        sums = sums[self.fine_i] * (1 - self.fine_f) + sums[self.fine_i + 1] * self.fine_f
        now = np.sqrt(np.maximum(0, np.diff(sums)))
        old, self.lately = self.lately[0], [self.lately[1], now]
        more, less = np.maximum(0, now - old), np.maximum(0, old - now)
        up = sum(float(less[:-k] @ more[k:]) for k in (1, 2, 3))
        down = sum(float(more[:-k] @ less[k:]) for k in (1, 2, 3))
        glides = abs(up - down) > 0.03 * float(old @ old + now @ now) + 1e-9
        self.gliding += (glides - self.gliding) * min(1.0, dt / 0.5)

    def beat(self):
        """The notes since the last call: how much of each of the twelve, as
        a vector of length 1."""
        level = np.sqrt(self.sum / max(float(self.sum.max()), 1e-6))
        self.sum = np.zeros_like(self.sum)
        notes = self.fold @ self._sharpen(level)
        return notes / max(float(np.sqrt(notes @ notes)), 1e-6)

    def update(self, ring, end, dt, audible):
        self.since += dt
        if self.since < 0.03:
            return
        dt, self.since = self.since, 0.0
        x = ring.read(end, self.SIZE)
        X = np.fft.rfft(x * self.window)
        size = np.abs(X)
        self._follow_glides(size, dt)
        level = size[self.i] * (1 - self.f) + size[self.i + 1] * self.f
        self.sum += level
        level *= self.tilt
        top = max(float(level.max()), 1e-4)
        level = np.sqrt(level / top)
        sharp = self._sharpen(level)
        chord = self.fold @ sharp
        chord = chord / max(float(chord.max()), 1e-3) * audible
        self.chord.to(chord ** 1.3, dt)

        # The melody: the note whose partials together stick out the most. It
        # is usually the highest voice, and not far from where it was before.
        first, last = int((55 - self.lowest) * self.per), int((100 - self.lowest) * self.per)
        found = np.zeros(last - first)
        for step, weight in self.partials:
            part = sharp[first + step:last + step]
            found[:len(part)] += weight * part
        # With the same note an octave higher there as well, it is rather that one.
        octave = 12 * self.per
        found[:-octave] -= 0.5 * np.minimum(found[:-octave], found[octave:])
        around = self.notes[first:last]
        found *= np.exp(-0.5 * ((around - 82) / 16) ** 2)
        found *= 1 + 0.7 * np.exp(-0.5 * ((around - self.note) / 3) ** 2)
        k = int(np.argmax(found))
        clear = float(found[k] / (np.sort(found)[-30:].mean() + 0.05))
        self.lead_on += (smooth(1.6, 3.2, clear) * audible - self.lead_on) * min(1.0, dt / 0.15)
        if clear > 1.6:
            self.note += (around[k] - self.note) * min(1.0, dt / 0.05)
        self.lead += (clamp((self.note - 60) / 36) - self.lead) * min(1.0, dt / 0.05)
