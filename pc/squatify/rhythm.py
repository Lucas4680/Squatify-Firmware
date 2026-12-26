"""Finds the beat of the music and keeps it.

Music with a beat keeps its tempo to a fraction of a percent, often for the
whole song. So the beat is a ruler: a distance between two beats and the
moment of one of them. The ruler is laid over the last seconds in every
possible way, and the way that meets the most hits wins (_search). That is a
lot of work, so it is spread over many pictures. In between, every hit near a
mark of the ruler moves it by a hair (_correct), until it is right to about
two thousandths of a second.

In a quiet part without drums the ruler simply goes on. The beat is still
right when the drums come back.
"""

import math

import numpy as np

from .motion import clamp, smooth

KEEP = 4096             # rows of the history, one every 5 ms: 20 s
SLOWEST, FASTEST = 62.0, 192.0      # beats per minute
USUAL = 128.0                       # as long as nobody knows better

ALL, LOW, CRACK, HIGH, BEAT = range(5)  # the columns: everything, kicks, snares, hi-hats, what speaks for a beat


class History:
    """The last rows of some numbers, always in one piece."""

    def __init__(self, rows, columns):
        self.rows = rows
        self.data = np.zeros((2 * rows, columns), np.float32)
        self.at = 0
        self.count = 0          # rows written since the start

    def add(self, new):
        for row in np.atleast_2d(new):
            self.data[self.at] = self.data[self.at + self.rows] = row
            self.at = (self.at + 1) % self.rows
            self.count += 1

    def clear(self, keep):
        """Forget all but the newest rows."""
        new = self.last(keep).copy()
        self.data[:] = 0
        self.at = self.count = 0
        self.add(new)

    def last(self, n, skip=0):
        end = self.at + self.rows - skip
        return self.data[end - n:end]


def band_matrix(rate, size, edges):
    """Adds the power of a Fourier transform of this size up in bands."""
    k = np.arange(size // 2 + 1)
    edges = np.asarray(edges) * size / rate
    out = np.zeros((len(edges) - 1, len(k)), np.float32)
    for b, (lo, hi) in enumerate(zip(edges[:-1], edges[1:])):
        out[b] = np.clip(np.minimum(k + 0.5, max(hi, lo + 1)) - np.maximum(k - 0.5, lo), 0, 1)
    return out


class Locator:
    """Finds when exactly a hit began, to a fraction of a millisecond.

    A tiny window slides over the sound around the hit. Where the levels
    before and after it differ most is the hit, and where they are a quarter
    of the way up is its beginning."""

    SIZE, HOP, SIDE = 256, 48, 12       # samples, samples, and hops to compare on either side
    AROUND = 0.08                       # seconds of sound to have before and, if possible, after it

    def __init__(self, rate):
        self.rate = rate
        self.window = np.hanning(self.SIZE + 2)[1:-1].astype(np.float32)
        self.bands = band_matrix(rate, self.SIZE, [0, 200, 400, 800, 1600, 3200, 6400, 12000, 20000]).T
        self.early = 0.0014             # it sees a hit this much too soon

    def find(self, sound, first, last):
        """Looks for a hit between the seconds first and last of the sound.
        Returns when it began and how strong it is, or None. A few
        milliseconds of the hit are enough."""
        x = np.lib.stride_tricks.sliding_window_view(sound, self.SIZE)[::self.HOP]
        X = np.fft.rfft(x * self.window, axis=1)
        level = np.sqrt((X.real ** 2 + X.imag ** 2) @ self.bands)
        top = float(level.max())
        if top < 1e-4:
            return None
        level = np.log1p(level * (60 / top))
        n, k = len(level), self.SIDE
        # The mean of up to k hops after each hop, minus that of the k before.
        where = (np.array([first, last]) * self.rate - self.SIZE / 2) / self.HOP
        a, b = max(k, int(where[0])), min(n - 5, int(where[1]) + 2)
        if b <= a:
            return None
        sums = np.zeros((n + 1, level.shape[1]), np.float32)
        np.cumsum(level, axis=0, out=sums[1:])
        at = np.arange(a, b)
        end = np.minimum(at + 1 + k, n)
        rise = (sums[end] - sums[at + 1]) / (end - at - 1)[:, None] - (sums[at] - sums[at - k]) / k
        rise = np.maximum(0, rise).sum(1)
        best = int(np.argmax(rise))
        strength, best = float(rise[best]), a + best
        a, b = best - k, min(n, best + k)
        low = level[a:best - 5].mean(0)
        up = np.maximum(0, level[best + 2:b].max(0) - low)
        way = np.minimum(np.maximum(level[a:b] - low, 0), up).sum(1) / max(float(up.sum()), 1e-6)
        m = int(np.argmax(way > 0.25))
        back = (way[m] - 0.25) / max(way[m] - way[m - 1], 1e-6) if m > 0 else 0.0
        return ((a + m - back) * self.HOP + self.SIZE / 2) / self.rate + self.early, strength


class Rhythm:
    TEMPOS = np.geomspace(SLOWEST, FASTEST, 340)
    SIZE = 8192                         # of the Fourier transform, for rows of 10 ms
    TIMES = np.array([1, 2, 3, 4, 0.5])         # hits per beat
    PARTS = np.array([1.4, 0.7, 0.35, 0.35, 0.85])  # and what each of them counts
    CROSS = np.array([2 / 3, 3 / 4, 4 / 5, 5 / 4, 4 / 3, 3 / 2])
    PHASES = 96
    LATE = 0.011                        # seconds the rows notice a hit too late

    def __init__(self, row):
        """row: seconds between two rows, about 0.005."""
        self.row = row
        self.history = History(KEEP, 5)
        self.newest = 0.0               # time of the last row
        self.period = 0.0               # seconds per beat, 0 while it is not known
        self.mark = 0.0                 # when beat number `number` was
        self.number = 0
        self.doubt = np.zeros((2, 2))   # how uncertain mark and period are (covariance)
        self.sure = 0.0
        self.clarity = 0.0
        self.shown = 0.0                # the beat as the pictures see it
        self.rival = None               # another ruler: [period, moment, how much speaks for it]
        self.strays = []                # hits that came too early or too late, one after the other
        self.met = 0.0                  # how many beats lately had a hit
        self.drums = 0.0                # how strong hits usually are
        self.checked = 0.0              # when the tempo was last taken from the search
        self.fits = 0.0                 # how well the ruler fits the last seconds
        self.beats = []                 # filled by update(): beats that have just begun
        self.jumped = 0                 # by how much they were numbered anew
        self.judged = 0
        self.pace = 0.0                 # see _pace, evened out
        self.profile = np.zeros(self.PHASES)    # how well it fits if it is moved, over a long time
        self.lead = 0.0                 # by how much it fits better than anywhere else
        self.heard = 0.0                # seconds with drums since this ruler was laid
        self.firm = 0.0                 # how strong the hits were that it was found with
        self.proven = 0.0               # how sure this ruler was at its best
        self.age = 0.0                  # seconds since the song or this tempo began
        self.relaid = False             # True after the ruler was laid in a new way
        self.usual = 0.0                # the tempo of this song before somebody jumped in it
        self.work = self._search()

        # For the tempo search: where to look in the spectrum.
        step = 1 / (self.SIZE * 2 * row)            # Hz between two values
        self.look = np.outer(self.TEMPOS / 60, (0.25, 0.5, 1, 2, 4)) / step
        self.look_weight = np.array([0.4, 0.5, 1.0, 1.0, 0.5])
        self.liked = np.exp(-0.5 * (np.log2(self.TEMPOS / 126) / 0.62) ** 2)
        self.step = step
        angle = np.arange(self.PHASES) / self.PHASES
        self.turn = np.exp(2j * np.pi * np.outer(self.TIMES, angle))
        for name, seconds in (("long", 12.0), ("short", 6.0)):
            n = int(seconds / (2 * row))
            ramp = np.linspace(0.25, 1.0, n) * np.minimum(1, np.arange(n) / 40)
            setattr(self, name, (n, ramp.astype(np.float32)))

    # -- what comes in

    def add(self, rows, newest):
        """rows: rises of the four columns, one row per 5 ms. newest: the
        time of the last one."""
        self.history.add(rows)
        self.newest = newest

    def forget(self, same_song=False):
        """A new song, or another place in it: the old beat says nothing
        about it, only the tempo of a song stays the same. What came last may
        already belong to the new one."""
        if not same_song:
            self.usual = 0.0
        elif self.period and self.proven > 0.5:
            self.usual = self.bpm
        self.history.clear(int(1.0 / self.row))
        self.work = self._search()              # the old one still looks for the old rows
        self.judged = self.history.count
        self.period = self.sure = self.met = self.proven = 0.0
        self.heard = self.drums = self.age = 0.0
        self.rival = None

    def recall(self, period, moment):
        """This song played before, so its beat is known: seconds per beat,
        and when one of them is."""
        moment += math.floor((self.newest - moment) / period) * period
        self.number = round(self.shown - (self.newest - moment) / period)
        self.period, self.mark = period, moment
        self.doubt = np.diag([0.002 ** 2, (2e-5 * period) ** 2])
        self.rival, self.strays = None, []
        self.sure = self.proven = self.met = self.fits = 1.0
        self.heard = max(self.heard, 30.0)
        self.profile, self.pace = np.zeros(self.PHASES), 0.0
        self.relaid = False

    # -- looking for the beat

    def _spectrum(self, window, columns, end):
        n, ramp = window
        rows = self.history.last(2 * n, self.history.count - end)
        x = rows @ columns
        x = x[0::2] + x[1::2]
        x = (x - x.mean()) * ramp
        # Time zero is at the newest row.
        X = np.fft.rfft(x, self.SIZE)
        return X, float(np.abs(x).sum()) + 1e-9, n

    def _at(self, X, where):
        """Values between two entries of a spectrum, sizes only."""
        i = where.astype(int)
        f = where - i
        return X[i] * (1 - f) + X[i + 1] * f

    def _parts(self, sound, tempos):
        """What repeats 1, 2, 3 and 4 times per beat, and of the snares what
        repeats every two beats. For one tempo per row, with time counted from
        the middle of the window."""
        (D, drums), (C, snares), n = sound
        where = np.multiply.outer(tempos / 60, np.array([1, 2, 3, 4, 0.5])) / self.step
        i = where.astype(int)
        f = where - i
        # The phase turns quickly from one entry to the next because time
        # starts at the oldest row. Turn it back around the middle first.
        back = np.exp(1j * np.pi * n / self.SIZE * np.stack([i, i + 1])) * np.stack([1 - f, f])
        beat, two = slice(0, 4), slice(4, 5)
        out = np.empty(where.shape, complex)
        for X, total, k in ((D, drums, beat), (C, snares, two)):
            out[..., k] = (X[i[..., k]] * back[0][..., k] + X[i[..., k] + 1] * back[1][..., k]) / total
        return out * self.PARTS

    def _fit(self, sound, tempo, spread=0.008, count=17):
        """The best ruler near a tempo: strength, seconds per beat, and the
        time of a beat, counted back from the newest row."""
        n = sound[2]
        tempos = tempo * np.linspace(1 - spread, 1 + spread, count)
        value = self._parts(sound, tempos)
        # tempos x phases. A snare can be on this beat or on the next one.
        fits = (value[:, :4] @ self.turn[:4]).real + np.abs((value[:, 4:] @ self.turn[4:]).real)
        t, p = divmod(int(np.argmax(fits)), self.PHASES)
        best = float(fits[t, p])
        # Between the grid points: the top of a parabola.
        left, right = fits[t, p - 1], fits[t, (p + 1) % self.PHASES]
        shift = clamp(0.5 * (left - right) / min(left - 2 * best + right, -1e-9), -0.5, 0.5)
        tempo = tempos[t]
        if 0 < t < count - 1:
            lower, upper = fits[t - 1].max(), fits[t + 1].max()
            bend = lower - 2 * best + upper
            if bend < -1e-9:
                tempo += (tempos[1] - tempos[0]) * clamp(0.5 * (lower - upper) / bend, -0.5, 0.5)
        period = 60 / float(tempo)
        # A beat at phase p lies that far after the middle of the window.
        after = (p + shift) / self.PHASES * period
        return best, period, ((n / 2 - 1) * 2 * self.row - after) % period

    def _strength(self, sound, period, ago):
        """How well one certain ruler fits."""
        after = (sound[2] / 2 - 1) * 2 * self.row - ago
        value = self._parts(sound, np.array(60 / period)) * np.exp(2j * np.pi * self.TIMES * after / period)
        return float(value[:4].real.sum() + abs(value[4].real))

    def _profile(self, sound, period, ago):
        """The same for all rulers that are only moved against this one, by up
        to one beat."""
        after = (sound[2] / 2 - 1) * 2 * self.row - ago
        value = self._parts(sound, np.array(60 / period)) * np.exp(2j * np.pi * self.TIMES * after / period)
        return (value[:4] @ self.turn[:4]).real + np.abs((value[4] * self.turn[4]).real)

    EVERYTHING = np.array([1.0, 0.6, 0.4, 0.0, 0.0], np.float32)
    DRUMS = np.array([0.0, 0.0, 0.0, 0.0, 1.0], np.float32)
    SNARES = np.array([0.0, 0.0, 1.0, 1.0, 0.0], np.float32)

    def _search(self):
        """Looks through all tempos again and again. Every yield ends the
        share of one picture."""
        while True:
            # All steps have to look at the same piece of sound.
            newest, end = self.newest, self.history.count
            X, total, n = self._spectrum(self.long, self.EVERYTHING, end)
            yield
            size = np.abs(X)
            score = self._at(size, self.look) @ self.look_weight * self.liked
            top = [int(i) for i in np.flatnonzero((score[1:-1] >= score[:-2]) & (score[1:-1] > score[2:])) + 1]
            top = sorted(top, key=lambda i: -score[i])[:3]
            yield
            guess = self.usual if not self.period else 0.0
            if self.history.count * self.row < (2.4 if guess else 3.0) or not top or total < 1e-3:
                continue
            D, drums, n = self._spectrum(self.long, self.DRUMS, end)
            yield
            sound = (D, drums), self._spectrum(self.long, self.SNARES, end)[:2], n
            yield
            found = []
            if guess:
                fit, period, ago = self._fit(sound, guess, 0.001, 5)
                found.append((1.5 * (0.3 + fit), period, ago, fit))
                yield
            for i in top:
                fit, period, ago = self._fit(sound, self.TEMPOS[i])
                pace = self._pace(size, period)
                if pace is not None and (pace < -0.05) == (60 / period > 155):
                    period, ago = self._other_pace(sound, period, ago)
                found.append((score[i] / score[top[0]] * (0.3 + fit), period, ago, fit))
                yield
            found.sort(key=lambda f: -f[0])
            S, recent, n = self._spectrum(self.short, self.DRUMS, end)
            yield
            sound = (S, recent), self._spectrum(self.short, self.SNARES, end)[:2], n
            yield
            self._judge(found, size, sound, newest, end)
            self.judged = end
            yield

    def _pace(self, size, period):
        """Counting twice as fast fits nearly as well, so where it is possible,
        look closer: how much happens on every beat, compared with every
        second one? Below 1 the fast way is too fast. None where only one way
        makes sense."""
        fast = 60 / period
        if 77.5 < fast < 96:
            fast *= 2
        if not 155 < fast < 192:
            return None
        beat, second = (float(size[k - 5:k + 6].max()) for k in
                        (int(fast / 60 / self.step), int(fast / 120 / self.step)))
        return math.log(max(beat, 1e-6) / max(second, 1e-6))

    def _other_pace(self, sound, period, ago):
        """The same ruler with every second mark left out, or twice as many."""
        if 60 / period < 100:
            return period / 2, ago % (period / 2)
        return 2 * period, max((ago, ago + period), key=lambda a: self._strength(sound, 2 * period, a))

    def _judge(self, found, size, sound, newest, end):
        """Is there a ruler that fits better than the one there is? sound: the
        last seconds only, so that a change is noticed soon."""
        _, period, ago, clarity = found[0]
        moment = newest - ago
        recent = sound[0][1]
        self.clarity = clarity
        self.drums = max(self.drums * 0.997, recent)
        beats = recent / max(self.drums, 1e-6)          # 0 to 1: are there any right now?
        if self.period == 0:
            again = self._same(self.rival, period, moment)
            self.rival = [period, moment, self.rival[2] + 1 if again else 1]
            if self.rival[2] >= 2 and clarity > 0.35:
                self._take(period, moment)
            return

        my_ago = (newest - self.mark) % self.period
        profile = self._profile(sound, self.period, my_ago)
        mine = float(profile[0])
        other = self._strength(sound, period, ago)
        if beats > 0.3:
            self.fits += (mine - self.fits) * 0.3
            # Would it fit better somewhere else between two beats? Decided
            # over a long time: hits off the beat may win for half a minute.
            passed = (end - self.judged) * self.row * beats
            if mine < 0.4 * other and self.met < 0.85:      # the drums say something else
                self.proven *= math.exp(-0.7 * passed)
            self.heard += passed
            self.profile += (profile - self.profile) * min(1.0, passed / min(self.heard, 40.0))
            here = max(0.0, float(self.profile[[-3, 0, 3]].max()))
            best = 12 + int(np.argmax(self.profile[12:-11]))
            self.lead = here - float(self.profile[best])
            if self.heard > 4 and self.profile[best] > 1.15 * here + 0.5 / math.sqrt(self.heard):
                self._take(self.period, newest - my_ago + best / self.PHASES * self.period + self.LATE)
                return
            pace = self._pace(size, self.period)
            if pace is not None:
                self.pace += (pace - self.pace) * min(1.0, passed / min(self.heard, 25.0))
                if self.heard > 8 and (self.pace < -0.35 if self.bpm > 155 else self.pace > 0.20):
                    period, ago = self._other_pace(sound, self.period, my_ago)
                    self._take(period, newest - ago + self.LATE)
                    return
        ratio = period / self.period
        if min(abs(ratio - 2), abs(ratio - 0.5) * 4) < 0.08:
            # Counted twice or half as fast: that is for _pace to decide.
            self.rival = None
            return
        apart = abs((moment - self.mark + period / 2) % self.period - period / 2) / self.period
        if abs(ratio - 1) < 0.02 and apart < 0.12:
            self.rival = None
            self.firm += (recent - self.firm) * 0.05
            if self.met < 0.35 and newest - self.checked > 2.0:
                # Good for the tempo while there is nothing exact to hold on to.
                self.checked = newest
                self._measure(moment - self.LATE, 0.015)
            return
        # The other one has to be clearly better for a while, the longer the
        # more this one has proved itself. Breaks do not count, nor do hits
        # that come three times in two beats or the like.
        need, patience = 1.2, 0.25 + 1.2 * self.sure + 2.0 * min(1.0, self.heard / 30)
        patience *= min(1.0, 1.4 * self.firm / max(recent, 1e-6))   # found when there were hardly any drums
        if abs(ratio - 1) < 0.02:
            if mine > 0.15:
                self.rival = None               # that is decided above
                return
            need, patience = 1.3, 1.0 + 3.0 * min(1.0, self.heard / 30)
        elif np.abs(ratio * self.CROSS - 1).min() < 0.02:
            need = 1.5
        better = (other - need * max(mine, 0.12)) * smooth(0.25, 0.7, beats) * (end - self.judged) * self.row
        if not self._same(self.rival, period, moment):
            self.rival = [period, moment, 0.0]
        self.rival[0], self.rival[1] = period, moment
        self.rival[2] = max(0.0, self.rival[2] + better)
        if self.rival[2] > patience and clarity > 0.3:
            self._take(period, moment)

    @staticmethod
    def _same(rival, period, moment):
        if rival is None or abs(rival[0] / period - 1) > 0.02:
            return False
        off = (moment - rival[1]) / period
        return abs(off - round(off)) < 0.15

    def _take(self, period, moment):
        """Lay the ruler in a new way. The count goes on from where it is."""
        beat = self.at(moment) if self.period else self.shown
        self.period, self.mark = period, moment - self.LATE
        self.number = round(beat)
        self.doubt = np.diag([0.008 ** 2, (0.004 * period) ** 2])
        self.rival = None
        self.strays = []
        self.sure = 0.3
        self.met = 0.3
        self.fits = 0.3
        self.relaid = True
        self.pace = 0.0
        self.profile = np.zeros(self.PHASES)
        self.heard = self.firm = self.proven = 0.0

    # -- keeping it exact

    def at(self, time):
        """The beat at some time, as a number that runs on evenly."""
        return self.number + (time - self.mark) / self.period if self.period else self.shown

    def when(self, beat):
        """The time of a beat."""
        return self.mark + (beat - self.number) * self.period

    def _advance(self, beats):
        """Go on by some beats without having heard anything."""
        self.mark += beats * self.period
        self.number += beats
        d = self.doubt
        # A little doubt is added with every beat.
        d[0, 0] += beats * (2 * d[0, 1] + beats * d[1, 1]) + beats * 4e-8
        d[0, 1] += beats * d[1, 1]
        d[1, 0] = d[0, 1]
        d[1, 1] += beats * 1e-9

    def _measure(self, moment, error):
        """A beat was found at this moment, give or take the error. Moves the
        mark and the tempo as much as is sensible (a Kalman filter)."""
        off = (moment - self.mark) / self.period
        n = round(off)
        away = moment - self.mark - n * self.period
        d = self.doubt
        # The mark as it would be at that beat.
        spread = d[0, 0] + 2 * n * d[0, 1] + n * n * d[1, 1] + error * error
        gain_mark = (d[0, 0] + n * d[0, 1]) / spread
        gain_period = (d[0, 1] + n * d[1, 1]) / spread
        self.mark += gain_mark * away
        self.period += gain_period * away
        row = np.array([d[0, 0] + n * d[0, 1], d[0, 1] + n * d[1, 1]])
        self.doubt = d - np.outer(row, row) / spread
        return away

    def _check(self, hit):
        """Compares the mark with the hit that was found near it."""
        if hit is None or hit[1] < 0.3:
            self.met *= 0.985                   # nothing there: that says little
            return
        moment, clear = hit
        away = moment - self.mark
        error = 0.003 + 0.012 * (1 - clear)
        if abs(away) > 0.004 + 2.5 * math.sqrt(self.doubt[0, 0] + error * error):
            # Too far off to be this beat, unless it goes on like that.
            self.met *= 0.95
            self.strays = self.strays[-3:] + [away]
            if len(self.strays) < 4 or min(self.strays) * max(self.strays) < 0 \
                    or np.ptp(self.strays[-3:]) > 0.012:
                return
            self.doubt += np.diag([away * away, (0.15 * away) ** 2])
        self.strays = []
        self._measure(moment, error)
        self.met += (1 - self.met) * 0.12

    def update(self, now, dt, pinpoint):
        """Once per picture. now: the time the picture shows. pinpoint(time)
        returns when exactly a hit near that time began and how clear it was."""
        self.jumped = 0
        self.age += dt
        next(self.work)
        self.beats = []
        if not self.period:
            self.shown += dt * self.speed
            self.sure = max(0.0, self.sure - 0.2 * dt)
            return
        # Every beat, as soon as the sound around it is complete.
        while self.when(self.number + 1) + 0.085 < self.newest:
            self._advance(1)
            self._check(pinpoint(self.mark, min(0.05, 0.13 * self.period)))
            self.beats.append((self.number, self.mark))
        # From many songs: with nine of ten beats met it is right nearly always,
        # with half of them every second time.
        goal = smooth(0.35, 0.8, self.met) * smooth(-0.05, 0.05, self.lead)
        # Through a break without drums the beat goes on. How far it can be
        # off by then follows from how exactly the tempo was known.
        self.proven = max(self.proven, goal * min(1.0, self.heard / 15))
        goal = max(goal, self.proven * smooth(0.035, 0.012, math.sqrt(self.doubt[0, 0])))
        rate = 0.8 if goal > self.sure else 0.5 if self.rival and self.rival[2] > 0.3 else 0.06
        self.sure += (goal - self.sure) * min(1.0, rate * dt)

        aim = self.at(now)
        self.shown += dt / self.period
        away = aim - self.shown
        if abs(away) > 0.5:                     # after a new ruler: count on from the nearest beat
            jump = round(away)
            self.number -= jump
            self.jumped -= jump
            away -= jump
        self.shown += away * (1 - math.exp(-dt / 0.12))

    @property
    def bpm(self):
        return 60 / self.period if self.period else 0.0

    @property
    def speed(self):
        """Beats per second, or a guess."""
        return (self.bpm or self.usual or USUAL) / 60


class Bars:
    """Finds "the one", the first beat of a bar.

    The chord and the bass note change on it more often than on any other
    beat, new parts begin on it, and the kick is a little stronger. Every beat
    adds what speaks for it, in a sum for each place in the bar."""

    #                  chord  bass  sound  part  kick
    COUNTS = np.array([1.0,   0.8,  0.3,   0.7,  0.3])
    KEEP = np.array([0.985, 0.985, 0.985, 0.99, 0.98])      # per beat

    def __init__(self):
        self.count = 0
        self.last = None                # sound and notes of the beat before
        self.usual = None               # the usual sound of the last bars
        self.means = np.zeros(5)        # of the five cues, and their squares
        self.squares = np.full(5, 1e-6)
        self.sums = {4: np.zeros((5, 4)), 3: np.zeros((5, 3))}      # for bars of four and of three beats
        self.length = 4
        self.first = 0                  # beats with number % length == first are the one
        self.sure = 0.0

    def forget(self):
        for sums in self.sums.values():
            sums *= 0.1
        self.sure *= 0.2
        self.count = min(self.count, 4)

    def shift(self, beats):
        """The beats were numbered anew."""
        self.first = (self.first + beats) % self.length
        for length, sums in self.sums.items():
            self.sums[length] = np.roll(sums, beats % length, axis=1)

    def to_one(self, beat):
        """How many beats until the next one."""
        return (self.first - beat) % self.length

    def recall(self, first, length):
        """This song played before: beats with number % length == first are
        the one."""
        self.length, self.first = length, first % length
        self.sums[length][0, self.first] += 10
        self.sure = 1.0

    def begin_at(self, number, weight):
        """Something big began at this beat, so it is the one."""
        for length, sums in self.sums.items():
            sums[3, number % length] += weight
        self._decide()

    def beat(self, number, kick, sound, notes):
        """A beat is complete. sound: its average spectrum in dB. notes: how
        much of each of the twelve notes it had, as a vector of length 1."""
        if self.last is None:
            self.last, self.usual = (sound, notes), sound
            return
        old, old_notes = self.last
        self.last = sound, notes
        change = np.abs(sound - old)
        new = sound - self.usual
        self.usual = self.usual + new * 0.2
        x = np.array([1 - float(notes @ old_notes), change[:14].mean(), change.mean(),
                      np.maximum(0, new).mean() + 0.5 * np.maximum(0, -new).mean(), kick])
        # Every cue counts by how unusual it is for this song.
        self.count += 1
        rate = max(0.03, 1 / self.count)
        self.means += (x - self.means) * rate
        self.squares += ((x - self.means) ** 2 - self.squares) * rate
        x = np.clip((x - self.means) / np.sqrt(self.squares + 1e-6), -1.0, 3.0)
        for length, sums in self.sums.items():
            sums *= self.KEEP[:, None]
            sums[:, number % length] += x
        self._decide()

    def _lead(self, length, first=None):
        """By how much the best place is ahead of the others."""
        score = self.COUNTS @ self.sums[length]
        best = int(np.argmax(score)) if first is None else first
        return best, float(score[best] - np.delete(score, best).max())

    def _decide(self):
        four, three = self._lead(4), self._lead(3)
        length = 3 if three[1] > max(5.0, four[1] + 4.0) else 4 if four[1] > three[1] + 1.0 else self.length
        best, lead = three if length == 3 else four
        if length != self.length:
            self.length, self.first = length, best
        elif best != self.first and lead > 1.0:
            self.first = best
        # From many songs: with a lead of 3 it is right four times out of
        # five, with 5 nearly always.
        self.sure = smooth(1.0, 6.0, self._lead(length, self.first)[1])
