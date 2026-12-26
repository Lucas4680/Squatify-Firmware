"""Remembers songs, so that the second time everything is known in advance.

While a song plays, it is noted down 100 times per second how suddenly the
sound got louder, once for the bass and once for the rest. That is enough to
recognise the song, but nothing anybody could listen to. When the song is over
it goes into a small file, together with its beat, its drops and its parts.

When the song plays again, the notes of the last seconds are laid over the
stored ones in every possible way. Where they agree is the place in the song,
to about a thousandth of a second. The player says where that is too, but only
to a second or so: good enough to know where to look.

Whoever jumps back to hear something again does not have to wait for the end
of the song: the notes taken until then do as well.

The files stay on this PC, and their names do not tell which song is inside.
"""

import hashlib
import io
import logging
import os
import queue
import threading
from dataclasses import dataclass, fields

import numpy as np

from . import config
from .drops import NEVER
from .motion import clamp
from .story import PARTS

log = logging.getLogger("memory")

VERSION = 2
FOLDER = config.DATA_DIR / "songs"
MOST = 400              # songs to keep
SHORTEST = 40.0         # seconds a song has to be heard to be worth it
LONGEST = 20 * 60.0
ENOUGH = 30.0           # seconds of music that have to come before a drop to judge it well


def run_up(heard, seconds):
    """For how long it was listened to without a jump before this place in the
    song, or 0 if it was not listened to there. Nothing is missing if that was
    from the beginning on. heard: pairs of begin and end."""
    return max((99.0 if a < 3 else seconds - a for a, b in heard if a <= seconds < b - 1), default=0.0)


@dataclass
class Song:
    """What is known about a song. All times are seconds since its beginning."""

    row: float              # seconds between two notes
    notes: np.ndarray       # n x 2: how suddenly bass and the rest got louder, 0 to 255
    heard: np.ndarray       # n x 2: from when to when it was listened to
    drops: np.ndarray       # n x 4: when, power, for how many beats, rank
    parts: np.ndarray       # n x 2: when, number of the part
    grid: np.ndarray        # n x 5: when, beat, seconds per beat, which beats are the one, beats per bar
    kind: np.ndarray        # what kind of music it is

    def pack(self):
        out = io.BytesIO()
        np.savez_compressed(out, version=VERSION, **{f.name: getattr(self, f.name) for f in fields(self)})
        return out.getvalue()

    @classmethod
    def unpack(cls, data):
        with np.load(io.BytesIO(data), allow_pickle=False) as z:
            if int(z["version"]) != VERSION:
                raise ValueError("another version")
            song = cls(**{f.name: z[f.name] for f in fields(cls)})
        song.row = float(song.row)
        for name, width in (("notes", 2), ("heard", 2), ("drops", 4), ("parts", 2), ("grid", 5)):
            values = getattr(song, name)
            if values.ndim != 2 or values.shape[1] != width or not np.isfinite(values).all():
                raise ValueError(name)
        if not 0.005 < song.row < 0.02 or song.kind.ndim != 1:
            raise ValueError("row")
        return song

    @property
    def worth(self):
        """Seconds that were listened to. Interruptions are bad for finding
        beats and drops."""
        return float((self.heard[:, 1] - self.heard[:, 0]).sum()) - 10 * len(self.heard)


class Shelf:
    """The files, read and written in a thread of their own."""

    def __init__(self, folder=FOLDER):
        self.folder = folder
        self._jobs = queue.Queue()
        self._thread = None

    def put(self, key, notes):
        """notes: a finished Notes. Writes what it knows about the song."""
        self._do(self._put, key, notes)

    def ask(self, key):
        """Returns a list that will hold the song as soon as it is read, or
        None if there is nothing about it."""
        answer = []
        self._do(self._get, key, answer)
        return answer

    def use(self, notes):
        """The same for a song that still plays, with the notes taken until
        now."""
        answer = []
        self._do(lambda: answer.append(notes.finish(0.0)))
        return answer

    def close(self):
        """Wait until everything is written, but not forever."""
        if self._thread is not None:
            self._jobs.put(None)
            self._thread.join(3)
            self._thread = None

    def _do(self, *job):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="songs", daemon=True)
            self._thread.start()
        self._jobs.put(job)

    def _run(self):
        while (job := self._jobs.get()) is not None:
            try:
                job[0](*job[1:])
            except Exception as err:
                log.warning("Cannot remember a song: %s", err)

    def _path(self, key):
        return self.folder / (hashlib.sha1(key.encode("utf-8", "replace")).hexdigest()[:24] + ".npz")

    def _read(self, path):
        try:
            return Song.unpack(path.read_bytes())
        except FileNotFoundError:
            return None
        except Exception:           # damaged: it gets written anew
            return None

    def _get(self, key, answer):
        path = self._path(key)
        song = self._read(path)
        if song is not None:
            os.utime(path)          # keep what is heard often
        answer.append(song)

    def _put(self, key, notes):
        path = self._path(key)
        song = notes.finish()
        if song is None:
            return
        # Only a better one replaces what is there, or one of another recording.
        old = self._read(path)
        if old is not None and not notes.stranger and song.worth < old.worth + 10:
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_bytes(song.pack())
        os.replace(temp, path)
        files = sorted(self.folder.glob("*.npz"), key=lambda p: p.stat().st_mtime)
        for old_file in files[:-MOST]:
            old_file.unlink(missing_ok=True)


class Notes:
    """Everything that is noted down while a song plays. The clock runs on
    from the beginning of the notes, whatever the player does; pieces says
    which place in the song that was."""

    LEVEL = 5           # one loudness for so many rows

    def __init__(self, row):
        self.row = row
        self.rows = np.zeros((4096, 2), np.uint8)
        self.count = 0
        self.clock = 0                  # the same, but it goes on when there is no more room
        self.begin = None               # the analyser's time of the first row
        self.half = None                # a row that waits for its second half
        self.levels = []                # loudness and bass
        self.drops, self.parts, self.grid = [], [], []
        self.kind = None
        self.full = False
        self.pieces = [Piece(0)]
        self.stranger = False           # not the recording that is stored under this name
        self.placed = False             # did the player say where in the song this is?

    def add(self, rises, loud, low, newest):
        """rises: rows of 5 ms with bass and the rest. newest: the time of the
        last one."""
        if self.half is not None:
            rises = np.concatenate([self.half, rises])
        n = len(rises) // 2
        self.half = rises[2 * n:] if len(rises) % 2 else None
        if n == 0:
            return
        if self.half is not None:
            newest -= self.row / 2
        if self.begin is None:
            self.begin = newest - (n - 1) * self.row
        # The app may have been held up: leave a gap.
        gap = max(0, round((newest - self.begin) / self.row) - (self.count + n - 1))
        self.clock = self.count + gap + n
        self.full = self.clock * self.row > LONGEST
        if self.full:
            return
        while self.clock > len(self.rows):
            self.rows = np.concatenate([self.rows, np.zeros_like(self.rows)])
        self.count = self.clock
        pairs = 0.5 * (rises[0:2 * n:2] + rises[1:2 * n:2])
        self.rows[self.count - n:self.count] = np.minimum(255, 100 * np.sqrt(pairs) + 0.5)
        while len(self.levels) * self.LEVEL < self.count:
            self.levels.append((loud, low))

    def last(self, n):
        return self.rows[max(0, self.count - n):self.count]

    def index(self, time):
        """Which row was written at this time of the analyser."""
        return (time - self.begin) / self.row if self.begin is not None else 0.0

    def place(self, seconds):
        """The player says where in the song it is. Returns True if it has
        jumped."""
        self.placed = True
        if self.begin is None:          # the clock does not run yet
            return False
        return self.pieces[-1].report(self.clock, seconds / self.row - self.clock, 1.5 / self.row) and self._jump()

    def _jump(self):
        old = self.pieces[-1]
        first, shift = old.odd
        old.end = old.good
        self.pieces.append(Piece(first, shift))
        return True

    @property
    def shift(self):
        """Row in the song minus row in these notes."""
        return self.pieces[-1].shift

    @property
    def heard(self):
        return self.count * self.row

    @property
    def stretches(self):
        """From where to where in the song it was listened to before the last
        jump, in seconds."""
        return [((p.first + p.shift) * self.row, (p.end + p.shift) * self.row) for p in self.pieces[:-1]]

    @property
    def joined(self):
        """How far into the song the listening began, after the last jump,
        and how long ago that was, both in seconds."""
        piece = self.pieces[-1]
        return (piece.first + piece.shift) * self.row, (self.clock - piece.first) * self.row

    # -- when the song is over, or before that, in the other thread

    def finish(self, shortest=SHORTEST):
        """Put everything where it belongs in the song. Returns None if that
        is less than so many seconds."""
        pieces = [(p, min(p.end or self.count, self.count)) for p in self.pieces]
        pieces = [(p, end) for p, end in pieces if end - p.first > 5 / self.row]
        if self.begin is None or not pieces:
            return None
        spans = [(p.first, end, round(p.first + p.shift)) for p, end in pieces]
        spans = [(a + max(0, -at), b, max(0, at)) for a, b, at in spans if b + min(0, at) > a]
        size = max((at + b - a for a, b, at in spans), default=0)
        if size * self.row > LONGEST or not self.rows[:self.count].any():
            return None
        notes = np.zeros((size, 2), np.uint8)
        heard = []
        for a, b, at in spans:
            notes[at:at + b - a] = self.rows[a:b]
            heard.append((at * self.row, (at + b - a) * self.row))
        if sum(b - a for a, b in heard) < shortest:
            return None

        def moved(rows):
            """The same rows, but with seconds in the song, and at the end
            for how long it was listened to before that."""
            out = []
            for time, *rest in rows:
                i = self.index(time)
                for a, b, at in spans:
                    if a - 1 <= i <= b + 1 and i - a + at >= 0:
                        seconds = (i - a + at) * self.row
                        out.append((seconds, *rest, 99.0 if at * self.row < 3 else seconds - at * self.row))
                        break
            return sorted(out)

        def best(rows):
            """What was listened to several times counts as it was after the
            longest run-up."""
            return [r[:-1] for r in rows if r[-1] > run_up(heard, r[0]) - 0.1]

        drops = best(self._once(moved(self._measure(self.drops))))
        return Song(self.row, notes, np.array(heard).reshape(-1, 2), np.array(drops, float).reshape(-1, 4),
                    np.array(best(moved(self.parts)), float).reshape(-1, 2),
                    np.array(best(moved(self.grid)), float).reshape(-1, 5),
                    np.array(self.kind if self.kind is not None else [], np.float32))

    @staticmethod
    def _once(drops):
        """Every drop only once, although it may have been heard several
        times."""
        out = []
        for drop in drops:
            if out and drop[0] - out[-1][0] < 2:
                old = out.pop()
                more, less = (drop, old) if drop[-1] > old[-1] else (old, drop)
                drop = (*more[:2], more[2] or less[2], *more[3:])       # the other one may know its length
            out.append(drop)
        return out

    def _measure(self, drops):
        """How long each drop was and how big, now that all of it is known."""
        if not drops:
            return []
        step = self.LEVEL * self.row
        levels = np.array(self.levels, float).reshape(-1, 2)
        sums = np.concatenate([np.zeros((1, 2)), np.cumsum(levels, axis=0)])

        def mean(a, b):
            """Loudness and bass between two rows of levels, which can be
            lists of them."""
            a = np.clip(np.asarray(a), 0, len(levels) - 1)
            b = np.clip(np.asarray(b), a + 1, len(levels))
            return (sums[b] - sums[a]) / (b - a)[..., None]

        ahead, short = round(2.0 / step), round(4.0 / step)
        starts = [int(self.index(d[0]) / self.LEVEL) for d in drops] + [len(levels)]
        found = []
        for (start, power, period), a, limit in zip(drops, starts, starts[1:]):
            if not period:              # the beat was not known yet
                period = min(self.grid, key=lambda g: abs(g[0] - start))[2] if self.grid else 0.5
            begin, cut = self._stretch(a)
            limit = min(limit, cut)
            usual, before = mean(a + 10, min(a + 2 * short, limit)), mean(max(a - 3 * ahead, begin), a)
            # It ends where the bass goes away, or most of the rest.
            at = np.arange(a + short, max(limit, a + short + 1))
            less = mean(at, at + ahead)
            over = np.flatnonzero((less[:, 1] < 0.35 * usual[1]) | (less[:, 0] < 0.45 * usual[0]))
            end = min(limit, at[over[0]] if len(over) else limit)
            beats = (end - a) * step / period
            if cut - end < ahead and (end - a) * step < 16:
                beats = 0.0             # somebody jumped or stopped: that says nothing about its length
            size = usual[0] * (0.7 + 0.3 * clamp(2 * (1 - before[0] / max(usual[0], 1e-9)))) * (0.6 + 0.4 * power)
            found.append((start, power, 4 * round(beats / 4) if beats > 6 else round(beats), size))
        biggest = max(max(f[3] for f in found), 1e-9)
        return [(*f[:3], f[3] / biggest) for f in found]

    def _stretch(self, level):
        """From where to where it was listened to without a jump around this
        place in levels."""
        ends = [0] + [p.end // self.LEVEL for p in self.pieces if p.end] + [len(self.levels)]
        k = next((k for k, end in enumerate(ends) if end > level), len(ends) - 1)
        return ends[k - 1], ends[k]


class Piece:
    """A stretch of the notes without a jump."""

    def __init__(self, first, shift=0.0):
        self.first, self.end = first, None
        self.reports = []
        self.good = first               # the last row where the player agreed
        self.odd = None                 # a report that does not fit: (row, shift)
        self.exact = None               # the shift, once the stored song told
        self.guess = shift

    @property
    def shift(self):
        if self.exact is not None:
            return self.exact
        return float(np.median(self.reports)) if self.reports else self.guess

    def report(self, row, shift, most):
        """Returns True at the second report in a row that is far off from
        the ones before. In between, the time of the player has to go on as it
        should: some do not know where they are."""
        if len(self.reports) > 1 and abs(shift - float(np.median(self.reports))) > most:
            again = self.odd is not None and abs(self.odd[1] - shift) < most / 10
            if not again:
                self.odd = row, shift
            return again
        self.odd, self.good = None, row
        self.reports = self.reports[-80:] + [shift]
        return False


class Memory:
    """Follows the current song in what is known about it."""

    NEAR = 400              # rows to look at on either side of where the player says it is
    KERNEL = np.array([0.25, 0.5, 0.25], np.float32)

    def __init__(self, row, shelf):
        """row: seconds between two rows of the analyser."""
        self.row = 2 * row
        self.shelf = shelf
        self.key = None
        self.notes = Notes(self.row)
        self._forget()

    def _forget(self):
        self.answer = None              # where the song will be put when it is read
        self.song = None
        self.proven = []                # which of its drops are no mistake for sure
        self.lose()
        self.tries = 0

    def lose(self):
        """It is not clear any more where in the song this is."""
        self.shift = None               # row in the song minus row in the notes
        self.trust = 0.0                # 0 to 1
        self.bad = 0
        self.since = self.notes.count   # where to begin comparing
        self.next = self.since + 250
        self.work = None                # a search that takes several pictures
        self.done = -1.0                # the time in the song up to which drops were reported

    def new_song(self, key, position):
        self.close()
        self.key = key
        self.notes = Notes(self.row)
        if position is not None:
            self.notes.pieces[0].guess = position / self.row
            self.notes.placed = True
        self._forget()
        if key is not None and self.shelf is not None:
            self.answer = self.shelf.ask(key)

    def close(self):
        """The song is over: put the notes on the shelf."""
        if self.key is not None and self.shelf is not None and self.notes.heard > SHORTEST:
            self.shelf.put(self.key, self.notes)
        self.key = None

    def place(self, seconds):
        """The player says where in the song it is. Returns None, or if it
        has jumped, the time when it was last heard at the old place."""
        if not self.notes.place(seconds):
            return None
        pieces = self.notes.pieces
        left = self.notes.begin + pieces[-2].end * self.row
        # Back to the beginning: the song plays once more.
        back = pieces[-2].shift - pieces[-1].shift
        if back * self.row > 20 and self.notes.heard > 60 and self.key is not None:
            self.new_song(self.key, seconds)
        else:
            self.lose()                 # and it did so a moment ago
            self.since, self.next = min(self.since, pieces[-1].first), 0
            self._look_up(seconds)
        return left

    def _look_up(self, seconds):
        """After a jump: who knows more about what comes next, the song that
        is stored or the notes taken until now?"""
        if self.key is None or self.shelf is None:
            return
        soon = seconds + 5
        known = run_up(self.song.heard, soon) if self.song is not None else 0.0
        if run_up(self.notes.stretches, soon) > known:
            self.answer = self.shelf.use(self.notes)
        elif not known:
            self.answer = self.shelf.ask(self.key)

    # -- once per picture

    def update(self, a):
        """a: the analyser, with the new rises."""
        rises = a.new_rises
        if self.key is None or rises is None:
            return
        low, rest = rises[:, 1] / 6, (rises[:, 2] + rises[:, 3]) / 18
        self.notes.add(np.stack([low, rest], 1), a.fast, a.low_fast, a.time)
        if self.answer:
            self.song = self.answer.pop()
            self.answer = None
            if self.song is not None:
                self.stored = self._soften(self._stretched(self.song))
                self.proven = [run_up(self.song.heard, t) > ENOUGH for t in self.song.drops[:, 0]]
        if self.notes.full:
            self.song = None
        if self.song is None:
            return
        if self.shift is not None and a.quiet_for > 0.2 and not self._quiet_then(a.quiet_for):
            self.trust = 0.0                        # it stopped, but the song does not stop here
        if self.notes.count < self.next:
            return
        if self.shift is not None:
            self._check()
        elif self.work is not None:
            if next(self.work, True):
                self.work = None
        elif self.notes.placed:
            self._look_near()
        else:
            self.work, self.next = self._look_everywhere(), self.notes.count + 200

    def _stretched(self, song):
        """The stored notes with the distance of the rows used here."""
        notes = song.notes
        if abs(song.row / self.row - 1) > 1e-6:
            at = np.arange(int(len(notes) * song.row / self.row)) * self.row / song.row
            notes = np.stack([np.interp(at, np.arange(len(notes)), notes[:, c]) for c in (0, 1)], 1)
        return notes

    def _soften(self, rows):
        """Notes as numbers again, spread a little: the rows of now lie
        somewhere between those of then."""
        rows = (rows.astype(np.float32) / 100) ** 2
        return np.stack([np.convolve(rows[:, c], self.KERNEL, "same") for c in (0, 1)], 1)

    @staticmethod
    def _compare(x, y):
        """How well x fits at every place in y, -1 to 1."""
        n, size = len(x), 1
        while size < len(y) + n:
            size *= 2
        x = x - x.mean(0)
        both = np.fft.irfft((np.fft.rfft(y, size, axis=0) * np.conj(np.fft.rfft(x, size, axis=0))).sum(1), size)
        sums = np.concatenate([np.zeros((1, 2)), np.cumsum(y, axis=0, dtype=np.float64)])
        squares = np.concatenate([np.zeros((1, 2)), np.cumsum(y * y, axis=0, dtype=np.float64)])
        energy = (squares[n:] - squares[:-n] - (sums[n:] - sums[:-n]) ** 2 / n).sum(1)
        mine = float((x * x).sum())
        return both[:len(energy)] / np.sqrt(mine * np.maximum(energy, 0.15 * mine) + 1e-6)

    @staticmethod
    def _top(fit, k):
        """Where exactly the top near row k is."""
        if 0 < k < len(fit) - 1:
            bend = fit[k - 1] - 2 * fit[k] + fit[k + 1]
            if bend < -1e-9:
                return k + clamp(0.5 * (fit[k - 1] - fit[k + 1]) / bend, -0.5, 0.5)
        return float(k)

    def _piece(self, first, last):
        """Rows of the stored song, with zeros where there are none."""
        out = np.zeros((last - first, 2), np.float32)
        a, b = max(0, first), min(len(self.stored), last)
        if b > a:
            out[a - first:b - first] = self.stored[a:b]
        return out

    def _quiet_then(self, seconds):
        """Was there silence at this place the last time as well?"""
        end = round(self.notes.count + self.shift)
        return float(self._piece(end - round(seconds / self.row) + 5, end - 5).mean()) < 0.02

    def _known_rows(self):
        """How many of the last rows the stored song has as well, if the
        player is right about the place."""
        here = (self.notes.count + self.notes.shift) * self.row
        for a, b in self.song.heard:
            if a < here < b + 1:
                # The player may be off by half a second. At the beginning of
                # the song that does no harm: before it there is silence.
                return round((here - a + (1.0 if a < 1 else -0.5)) / self.row)
        return 0

    def _look_near(self):
        """Look around the place where the player says it is."""
        notes = self.notes
        self.next = notes.count + 50
        # Where nobody listened the last time there is nothing to find, only
        # passages that sound just like it.
        n = min(notes.count - self.since, self._known_rows(), 4000)
        if n < 240:
            self.next = notes.count + min(50, max(10, 240 - n))
            return
        x = self._soften(notes.last(n))
        if float(x.mean()) < 0.01:                  # nothing to hear yet
            self.since, self.next = notes.count, notes.count + 250
            return
        middle = round(notes.count - n + notes.shift)
        fit = self._compare(x, self._piece(middle - self.NEAR, middle + self.NEAR + n))
        away = (np.arange(len(fit)) - self.NEAR) / self.NEAR
        if self._accept(fit - 0.04 * away * away, fit, n, middle - self.NEAR - (notes.count - n)):
            return
        self.tries += 1
        if self.tries % 8 == 0:
            self.work = self._look_everywhere()
        if self.tries > 60 and float(fit.max()) < 0.5:
            # Something else is stored under this name.
            log.info("This is another recording than the one that is known")
            self.notes.stranger = True
            self.song = None

    def _accept(self, score, fit, n, shift):
        """Is there one place that is clearly the best?"""
        k = int(np.argmax(score))
        others = np.concatenate([score[:max(0, k - 3)], score[k + 4:]])
        lead = float(score[k] - others.max()) if len(others) else 1.0
        if fit[k] < 0.72 or lead < (0.06 if n < 1500 else 0.03):
            return False
        self.shift = shift + self._top(fit, k)
        self.trust, self.bad, self.tries = 0.4, 0, 0
        self.next = self.notes.count + 25
        return True

    def _look_everywhere(self):
        """The same for the whole song, a part of it with every picture."""
        notes, count = self.notes, self.notes.count
        n = min(count - self.since, 1500)
        x = self._soften(notes.last(n))
        step = 8192 - 2 * n                         # so that 8192 is enough for the Fourier transform
        fits = []
        for first in range(-n // 2, len(self.stored) - n // 2, step):
            fits.append(self._compare(x, self._piece(first, first + step + n - 1)))
            yield False
        fit = np.concatenate(fits)
        self._accept(fit, fit, n, -n // 2 - (count - n))
        yield True

    def _check(self):
        """Is this still the right place? Every second."""
        notes = self.notes
        n = min(300, notes.count - self.since)
        x = self._soften(notes.last(n))
        first = round(notes.count - n + self.shift)
        y = self._piece(first - 3, first + n + 3)
        self.next = notes.count + (100 if self.trust >= 1 else 25)
        mine, stored = float(x.mean()), float(y.mean())
        if max(mine, stored) < 0.01:                # silence here and there: that says nothing
            return
        fit = self._compare(x, y)
        k = int(np.argmax(fit))
        if fit[k] < 0.55:
            self.bad += 1
            self.trust = max(0.0, self.trust - 0.5)
            if self.bad >= 2:
                self.lose()
            return
        self.bad = 0
        self.trust = min(1.0, self.trust + 0.3)
        if 0 < k < len(fit) - 1:
            self.shift += 0.3 * (first - 3 + self._top(fit, k) - (notes.count - n) - self.shift)
        elif fit[k] > fit[3] + 0.05:
            self.lose()
            return
        if self.trust >= 1:
            notes.pieces[-1].exact = self.shift

    # -- what it knows

    @property
    def sure(self):
        return self.song is not None and self.shift is not None and self.trust >= 1

    def seconds(self, time):
        """How far into the song it is at some time of the analyser."""
        return (self.notes.index(time) + self.shift) * self.row

    def time(self, seconds):
        """And the other way round."""
        return self.notes.begin + (seconds / self.row - self.shift) * self.row

    def covers(self, now):
        """Was this place listened to, and enough before it to judge it?"""
        return self.sure and run_up(self.song.heard, self.seconds(now)) > ENOUGH

    def _counts(self, k):
        """A drop that was found soon after a jump may be a mistake. Whoever
        has heard more of the song before it now listens for himself."""
        began = (self.notes.pieces[-1].first + self.shift) * self.row
        return self.proven[k] or began >= 3 and self.song.drops[k, 0] - began < ENOUGH

    def due(self, now, sounding):
        """Returns the number of a drop that begins right now, or None.
        sounding: whether anything can be heard."""
        if not self.sure or not sounding:
            return None
        seconds, starts = self.seconds(now), self.song.drops[:, 0]
        k = int(np.searchsorted(starts, seconds, side="right")) - 1
        if k < 0 or starts[k] <= self.done or seconds - starts[k] > 0.15 or not self._counts(k):
            return None
        self.done = float(starts[k])
        return k

    def drop(self, k):
        """When drop number k began, and its power."""
        return self.time(float(self.song.drops[k, 0])), float(self.song.drops[k, 1])

    def tell(self, m, now, known, rhythm):
        """Put what is known in advance into m. known: the number of the last
        drop, or -1."""
        drops, seconds = self.song.drops, self.seconds(now)
        k = int(np.searchsorted(drops[:, 0], max(seconds, self.done), side="right"))
        while k < len(drops) and not self._counts(k):
            k += 1
        m.drop_in, m.drop_in_sure = NEVER, 0.0
        if k < len(drops):
            when = float(drops[k, 0])
            # Stretches that were heard apart from each other do not fit together exactly.
            in_one_go = any(a < seconds and when < b for a, b in self.song.heard)
            m.drop_in, m.drop_in_sure = max(0.0, when - seconds), 0.97 if in_one_go else 0.6
            m.next_power, m.next_beats, m.next_rank = (float(x) for x in drops[k, 1:4])
        if 0 <= known < len(drops):
            m.drop_beats, m.drop_rank = float(drops[known, 2]), float(drops[known, 3])
        parts = self.song.parts
        p = int(np.searchsorted(parts[:, 0], seconds, side="right")) - 1
        if p < 0 or not self.covers(now):
            return
        m.part = PARTS[int(parts[p, 1])]
        m.part_beats = (seconds - float(parts[p, 0])) / (rhythm.period or 0.5)
        m.rise = 0.0
        if m.part in ("build", "hush") and k < len(drops):
            while p > 0 and PARTS[int(parts[p - 1, 1])] in ("build", "hush"):
                p -= 1
            start = float(parts[p, 0])
            if drops[k, 0] - start < 90:
                m.rise = clamp((seconds - start) / max(float(drops[k, 0]) - start, 0.1))

    def beat(self, now):
        """The beat as it was the last time: seconds per beat, when one of
        them is, which ones are the one, and beats per bar. Or None."""
        grid = self.song.grid
        if len(grid) == 0:
            return None
        seconds = self.seconds(now)
        k = int(np.argmin(np.abs(grid[:, 0] - seconds)))
        when, number, period, first, length = grid[k]
        if abs(when - seconds) > 40:
            return None
        return float(period), self.time(float(when)), int(first - number) % int(length), int(length)
