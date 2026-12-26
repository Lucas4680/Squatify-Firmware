"""Listens to what the PC plays and finds the beats in it.

Recording: Windows can hand over exactly what it sends to a speaker ("WASAPI
loopback"), before it goes out over USB. New sound arrives every 10 ms.

Analysis happens at the moment a picture is drawn, on the newest samples
there are, so a picture never shows old sound. Two things keep the delay
small:

* The analysis window is lopsided: it looks mostly at the last few
  milliseconds and only reaches further back to tell low notes apart.
* A hit is reported as soon as the level jumps. Waiting to see whether the
  jump was the highest point would cost another 20 to 50 ms.

The sound arrives in portions, but the pictures have to move evenly. So they
have a clock of their own, which slowly follows that of the sound.
"""

import logging
import math
import threading
import time
from collections import deque
from dataclasses import astuple, dataclass, field

import numpy as np

from .drops import NEVER, STEP, DropFinder
from .kind import Kind, KindFinder
from .memory import Memory, Shelf
from .motion import Follower, smooth
from .rhythm import ALL, CRACK, LOW, Bars, Locator, Rhythm, band_matrix
from .story import PARTS, Story
from .tone import Tone

log = logging.getLogger("audio")

BANDS = 64          # what the visualizer reads
BARS = 80           # the fine spectrum along the bottom of the screen
RING_SECONDS = 3.0

SILENCE = 0.0004    # level below which nothing is playing, about -68 dB


@dataclass
class Hit:
    v: float        # strength, 0 to 1
    t: float        # when, on the analyser's clock
    id: int
    dt: float = NEVER   # age at the moment of drawing


@dataclass
class Music:
    """What the visualizer gets to see of the sound, once per picture."""

    T: float = 0.0
    spec: np.ndarray = field(default_factory=lambda: np.zeros(BANDS, np.float32))
    bars: np.ndarray = field(default_factory=lambda: np.zeros(BARS, np.float32))
    energy: float = 0.0     # 0 quiet, 1 as loud as this song gets
    K: float = 0.0          # kick, snare and hi-hat, fading out after each hit
    S: float = 0.0
    Ht: float = 0.0
    kicks: list = field(default_factory=list)
    snares: list = field(default_factory=list)
    wob: float = 0.0        # sustained bass
    build: float = 0.0      # 0 to 1 while the music builds up without bass
    hush: float = -1.0      # seconds into a sudden silence, or -1
    dropT: float = NEVER    # seconds since the bass came back
    drop_power: float = 0.0
    impact: float = 0.0     # 1 at the moment of a drop, then fading
    kaleido: bool = False   # every second drop looks different
    loud: bool = False
    bar: int = 0            # goes up about every four kicks
    accent: bool = False
    silent: bool = True
    # the beat
    bpm: float = 0.0            # 0 while it is not known
    beat: float = 0.0           # counts beats and runs on evenly between them
    beat_sure: float = 0.0      # 0 to 1
    one: float = 0.0            # where in the bar, 0 to 4: 0 is "the one"
    one_sure: float = 0.0
    # the drop
    drop_in: float = NEVER      # seconds until the next one, if that can be told
    drop_in_sure: float = 0.0   # above 0.8 a picture may act on it without waiting for the sound
    next_beats: float = 0.0     # what drop_beats, drop_rank and drop_power are going to be then,
    next_rank: float = 1.0      # if that is known
    next_power: float = 1.0
    drop_beat: float = -1.0     # beats since the last one began, 0 on its first kick, -1 before the first one
    drops: int = 0              # how many there were in this song
    drop_beats: float = 0.0     # how many beats this one will go on, 0 if that is not known
    drop_rank: float = 1.0      # how big it is among the drops of this song, 1 for the biggest
    # the song
    part: str = "none"          # none (silence), calm, groove, build, hush or drop
    part_beats: float = 0.0     # beats since it began
    rise: float = 0.0           # how far a build-up has come, only ever growing
    fill: float = 0.0           # the drums stumble: a fill, a stop, a gap
    lead: float = 0.5           # how high the melody is
    lead_on: float = 0.0        # and how clearly there is one
    chord: np.ndarray = field(default_factory=lambda: np.zeros(12, np.float32))     # C, C#, ... 0 to 1
    kind: Kind = field(default_factory=Kind)


# ------------------------------------------------------------------ recording

class Ring:
    """The last few seconds of sound, mono."""

    def __init__(self, rate):
        self.rate = rate
        self.data = np.zeros(int(rate * RING_SECONDS), np.float32)
        self.total = 0                  # samples written since the start
        self.stamp = time.perf_counter()        # when the newest sample arrived
        self.lock = threading.Lock()

    def write(self, x):
        n = len(self.data)
        x = x[-n:]
        with self.lock:
            at = self.total % n
            first = min(len(x), n - at)
            self.data[at:at + first] = x[:first]
            self.data[:len(x) - first] = x[first:]
            self.total += len(x)
            self.stamp = time.perf_counter()

    def fill_gap(self):
        """Windows sends nothing at all while nothing plays. Put silence
        there, so that time goes on."""
        age = time.perf_counter() - self.stamp
        if age > 0.07:
            stamp = self.stamp
            count = int((age - 0.03) * self.rate)
            self.write(np.zeros(min(count, len(self.data)), np.float32))
            self.stamp = stamp + count / self.rate

    def read(self, end, count):
        """The count samples before sample number end."""
        n = len(self.data)
        with self.lock:
            index = np.arange(end - count, end) % n
            out = self.data[index]
        if end < count:
            out[:count - end] = 0.0
        return out


class Recorder:
    """Keeps a recording of the speaker running, whatever is plugged in."""

    def __init__(self, choose_device):
        """choose_device() returns the Windows name of the speaker to record,
        or None for the default one."""
        self._choose = choose_device
        self.ring = Ring(48000)
        self.device_name = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="recorder", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(3)

    def _run(self):
        import comtypes
        import pyaudiowpatch as pyaudio

        comtypes.CoInitialize()
        last_error = None

        while not self._stop.is_set():
            # A new PyAudio object each time: it only sees the devices that
            # were there when it was made.
            audio = pyaudio.PyAudio()
            stream = None
            try:
                wanted = self._choose()
                device = self._find(audio, wanted)
                stream = self._open(pyaudio, audio, device)
                self.device_name = device["name"].replace(" [Loopback]", "")
                log.info("Listening to %s at %d Hz", self.device_name, self.ring.rate)
                last_error = None

                while not self._stop.wait(1.0):
                    if not stream.is_active() or self._choose() != wanted:
                        break
            except Exception as err:    # any driver trouble: try again shortly
                if str(err) != last_error:
                    log.warning("Cannot listen to the speaker yet: %s", err)
                    last_error = str(err)
                self._stop.wait(2.0)
            finally:
                self.device_name = None
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
                audio.terminate()

    @staticmethod
    def _find(audio, wanted):
        if wanted is not None:
            for device in audio.get_loopback_device_info_generator():
                if device["name"].replace(" [Loopback]", "") == wanted:
                    return device
        return audio.get_default_wasapi_loopback()

    def _open(self, pyaudio, audio, device):
        rate = int(device["defaultSampleRate"])
        channels = int(device["maxInputChannels"])
        # 96 and 192 kHz devices: averaging pairs brings them down to 48.
        thin = max(1, rate // 44100)
        ring = Ring(rate / thin)
        left_over = np.zeros((0,), np.float32)

        def arrived(data, count, info, status):
            nonlocal left_over
            x = np.frombuffer(data, np.float32).reshape(-1, channels)
            x = x[:, :2].mean(axis=1) if channels > 1 else x[:, 0]
            if thin > 1:
                x = np.concatenate([left_over, x])
                whole = len(x) - len(x) % thin
                left_over = x[whole:]
                x = x[:whole].reshape(-1, thin).mean(axis=1)
            ring.write(np.nan_to_num(x))
            return (None, pyaudio.paContinue)

        stream = audio.open(
            format=pyaudio.paFloat32, channels=channels, rate=rate, input=True,
            input_device_index=device["index"], frames_per_buffer=rate // 100,
            stream_callback=arrived,
        )
        self.ring = ring
        return stream


# ------------------------------------------------------------------- analysis

def lopsided_window(size, tail):
    """Rises slowly over the whole window, falls within the last tail
    samples. Scaled so that a sine wave of height 1 measures as 1."""
    rise = size - tail
    w = np.empty(size)
    w[:rise] = np.sin(0.5 * np.pi * (np.arange(rise) + 0.5) / rise) ** 2
    w[rise:] = np.cos(0.5 * np.pi * (np.arange(tail) + 0.5) / tail) ** 2
    return (w * 2.0 / w.sum()).astype(np.float32)


# Low notes need a long look, high ones do not, so three window lengths share
# the work: length, falling part, and the frequencies it is used for.
WINDOWS = tuple((size, lopsided_window(size, tail), low, high) for size, tail, low, high in
                ((4096, 560, 0.0, 260.0), (2048, 400, 260.0, 1400.0), (1024, 260, 1400.0, 1e9)))


def powers(sound):
    """What BandReader needs. sound: at least 4096 samples, newest last."""
    out = []
    for size, window, _, _ in WINDOWS:
        x = np.fft.rfft(sound[-size:] * window)
        out.append((x.real * x.real + x.imag * x.imag).astype(np.float32))
    return out


class BandReader:
    """Turns sound into levels of bands that are evenly spaced to the ear."""

    def __init__(self, rate, edges):
        centres = np.sqrt(edges[:-1] * edges[1:])
        self.parts = []
        for part, (size, _, low, high) in enumerate(WINDOWS):
            chosen = np.flatnonzero((centres >= low) & (centres < high))
            if len(chosen) == 0:
                continue
            step = rate / size
            matrix = np.zeros((len(chosen), size // 2 + 1), np.float32)
            for row, band in enumerate(chosen):
                a, b = edges[band] / step, edges[band + 1] / step
                if b - a < 1.6:             # narrower than the FFT can see
                    centre = centres[band] / step
                    i = min(int(centre), size // 2 - 1)
                    matrix[row, i] = 1 - (centre - i)
                    matrix[row, i + 1] = centre - i
                else:
                    i, j = int(math.ceil(a - 0.5)), int(math.floor(b + 0.5))
                    j = min(max(j, i + 1), size // 2 + 1)
                    matrix[row, i:j] = 1.0 / (j - i)
            self.parts.append((part, chosen, matrix))
        self.count = len(centres)
        # Music has less and less power towards the treble: even that out.
        self.tilt = ((centres / 1000.0) ** 0.45).astype(np.float32)

    def read(self, power):
        """power: the result of powers()."""
        out = np.zeros(self.count, np.float32)
        for part, chosen, matrix in self.parts:
            out[chosen] = np.sqrt(matrix @ power[part])
        return out * self.tilt


class Detector:
    """Finds sudden rises in one frequency range."""

    def __init__(self, floor, factor, gap):
        self.floor = floor          # smallest rise that counts
        self.factor = factor        # how far a rise must stand out
        self.gap = gap              # shortest time between two hits
        self.rises = [0.0] * 300    # the last 1.5 s, and their sums
        self.at = 0
        self.sum = self.squares = 0.0
        self.strongest = 0.0
        self.last = -NEVER
        self.hit = None
        self.count = 0
        self.armed = True

    def threshold(self):
        mean = self.sum / len(self.rises)
        spread = math.sqrt(max(0.0, self.squares / len(self.rises) - mean * mean))
        return self.floor + self.factor * mean + 0.7 * spread

    def _remember(self, rise):
        old, self.rises[self.at] = self.rises[self.at], rise
        self.sum += rise - old
        self.squares += rise * rise - old * old
        self.at = (self.at + 1) % len(self.rises)
        if self.at == 0:                # so that rounding errors do not add up
            self.sum, self.squares = sum(self.rises), sum(r * r for r in self.rises)

    def step(self, rise, now, allowed=True):
        limit = self.threshold()
        self._remember(rise)
        self.strongest = max(self.strongest * 0.9993, rise)     # halves in 5 s

        if self.hit is not None and now - self.hit.t < 0.03:
            # Still on the way up: correct the strength, keep the time.
            self.hit.v = max(self.hit.v, self._strength(rise))
        if rise < 0.6 * limit:
            self.armed = True
        if not (allowed and self.armed and rise > limit and now - self.last > self.gap):
            return None

        self.armed = False
        self.last = now
        self.count += 1
        self.hit = Hit(v=self._strength(rise), t=now, id=self.count)
        return self.hit

    def force(self, now):
        """A hit that was recognised in another way."""
        if now - self.last < self.gap:
            return None
        self.last = now
        self.count += 1
        self.hit = Hit(v=0.9, t=now, id=self.count)
        return self.hit

    def _strength(self, rise):
        return float(min(1.0, 0.45 + 0.6 * rise / max(self.strongest, 1e-6)))


class Analyser:
    SHAPE_SIZE = 1024       # window of the beat detection
    LEAST = dict(peak=1e-3, slow_peak=5e-4, low_peak=1e-3, low_slow_peak=5e-4, treble_peak=1e-3)

    def __init__(self, rate, shelf=None):
        """shelf: where songs are remembered, or None."""
        self.rate = rate
        self.hop = int(rate * STEP)
        self.done = 0               # sample number analysed so far
        self.time = 0.0             # the same in seconds
        self.ahead = None           # of the clock of the pictures

        self.bands = BandReader(rate, np.geomspace(34, 14000, BANDS + 1))
        self.fine = BandReader(rate, np.geomspace(38, 15000, BARS + 1))
        self.band_ref = 1e-3
        self.bar_ref = 1e-3
        self.colour = np.zeros(BARS, np.float32)        # the fine spectrum, not yet scaled
        self.audible = Follower(0.0, 0.06, 0.25)
        self.band_mean = np.zeros(BANDS, np.float32)

        self.window = lopsided_window(self.SHAPE_SIZE, 240)
        self.rise_bands = band_matrix(rate, self.SHAPE_SIZE, np.geomspace(30, 16000, 25)).T
        self.rise_levels = np.zeros((3, 24), np.float32)
        self.rise_ref = 1e-3
        self.beat_weight = np.repeat([1.5, 1.25, 2.0, 0.25], [4, 10, 6, 4]).astype(np.float32)
        self.rhythm = Rhythm(self.hop / rate)
        self.locator = Locator(rate)
        self.one = Bars()
        self.finder = DropFinder(self.rhythm, self.one)
        self.story = Story(self.rhythm, self.one, self.finder)
        self.tone = Tone(rate)
        self.kind = KindFinder()
        self.memory = Memory(self.hop / rate, shelf)
        self.known = -1             # number of the drop as the memory counts them
        self.recalled = 0.0         # when the beat was last compared with the memory
        self.noted = 0.0            # when the beat was last written down
        self.ring = None
        self.new_rises = None
        self.beat_sum = np.zeros(BARS, np.float32)      # spectrum of the current beat
        self.beat_count = 0
        self.beat_kick = 0.0
        self.hit_top = np.full(2, 0.5)
        self.eighth = 0             # of a beat: how far the drums were looked at
        freqs = np.arange(self.SHAPE_SIZE // 2 + 1) * rate / self.SHAPE_SIZE
        self.ranges = [
            slice(int(np.searchsorted(freqs, lo)), int(np.searchsorted(freqs, hi)))
            for lo, hi in ((30, 150), (150, 330), (1800, 7000), (7500, 16000))
        ]
        self.levels = deque([(0.0,) * 4] * 6, maxlen=6)

        self.kick = Detector(0.30, 1.6, 0.16)
        self.snare = Detector(0.28, 1.6, 0.12)
        self.hat = Detector(0.22, 1.5, 0.07)
        self.crisp_of_kick = 0.0
        self.check_kick_at = None

        self.kicks = deque(maxlen=5)
        self.snares = deque(maxlen=4)
        self.hats = deque(maxlen=1)

        # Loudness over different spans of time, and what follows from it.
        self.fresh = 0.0            # until when a new song is still finding its loudness
        self.fast = self.slow = 0.0
        self.low_fast = self.low_slow = self.treble_slow = 0.0
        vars(self).update(self.LEAST)       # the loudest each of them was
        self.kick_rate = 0.0
        self.snare_rate = 0.0
        self.drive = 0.0

        self.drop_at = -NEVER
        self.drop_power = 0.0
        self.drops = 0
        self.bar_kicks = 0
        self.bar = 0
        self.bar_at = 0.0
        self.quiet_for = NEVER

    def new_song(self, key=None, position=None):
        self.close()
        self.memory.new_song(key, position)
        self.known = -1
        self.recalled = 0.0
        # The last song may have been a lot louder: find out anew what loud is.
        # The title often changes a moment before the sound does.
        self.fresh = self.time + 1.5
        self.drops = 0
        self.rhythm.forget()
        self.one.forget()
        self.finder.new_song()
        self.story.new_song()
        self.kind.new_song()

    def place(self, position):
        """The player says how many seconds into the song it is."""
        left = self.memory.place(position)
        if left is None:
            return
        # It has jumped, so the old beat is of no use, and a drop is over,
        # unless it is one at the new place.
        self.rhythm.forget(same_song=True)
        self.one.forget()
        if self.drop_at < left:
            self.story.new_song()
        self.known = -1
        if position < 5:                        # the song begins once more
            self.finder.new_song()
        else:
            self.finder.jumped()

    @property
    def just_joined(self):
        """Has it only begun to listen a moment ago, in the middle of the song?"""
        began, ago = self.memory.notes.joined
        return began > 15.0 and ago < 20.0

    def close(self):
        """The song is over: write down what is known about it."""
        self.memory.notes.kind = astuple(self.kind.found)
        self.memory.close()

    # -- one step of 5 ms

    def _step(self, levels, rms):
        dt = STEP
        now = self.time
        low, body, crisp, air = levels

        # Loudness, and the loudest it has been in the last half minute or so.
        quick = 1.0
        if now < self.fresh:                # let go of the last song
            quick = 5.0
            for name, least in self.LEAST.items():
                setattr(self, name, max(0.97 * getattr(self, name), least))
        self.fast += (rms - self.fast) * (0.35 if rms > self.fast else 0.05)
        self.slow += (rms - self.slow) * 0.005 * quick
        self.peak = max(self.peak * 0.99985, self.fast, 5e-4)
        self.slow_peak = max(self.slow_peak * 0.99993, self.slow, 2e-4)
        self.low_fast += (low - self.low_fast) * (0.5 if low > self.low_fast else 0.08)
        self.low_slow += (low - self.low_slow) * 0.006 * quick
        self.low_peak = max(self.low_peak * 0.99985, self.low_fast, 5e-4)
        self.low_slow_peak = max(self.low_slow_peak * 0.99993, self.low_slow, 2e-4)
        self.treble = crisp + 0.7 * air
        self.treble_slow += (self.treble - self.treble_slow) * 0.004 * quick
        self.treble_peak = max(self.treble_peak * 0.9998, self.treble_slow, 2e-4)
        self.quiet_for = 0.0 if rms > SILENCE else self.quiet_for + dt

        # Rises, measured like the ear does: relative to what was there.
        # The level is compared with 10 to 20 ms ago, whichever was louder.
        scale = 6.0 / self.peak
        level = tuple(math.log1p(scale * x) for x in (low, body, crisp, air))
        before = [max(self.levels[i][k] for i in (2, 3, 4)) for k in range(4)]
        self.levels.append(level)
        rise = [max(0.0, level[k] - before[k]) for k in range(4)]

        audible = self.fast > 0.04 * self.peak and self.quiet_for == 0.0

        # A kick is mostly low. A low piano note or the body of a snare has
        # more just above that.
        is_low = low > 0.75 * body and low > 0.22 * self.low_peak
        kick = self.kick.step(rise[0], now, audible and is_low)
        if kick:
            self.kicks.appendleft(kick)
            self.check_kick_at = now + 0.015
            self.kick_rate += 1.0
            self.bar_kicks += 1
            if self.bar_kicks % 4 == 0 and now - self.bar_at > 0.9:
                self.bar += 1
                self.bar_at = now

        # The click of a kick is as sharp as a snare, but gone after 15 ms.
        # So right after a kick, look again at that point.
        near_kick = now - self.kick.last < 0.05
        snare = self.snare.step(rise[2], now, audible and not near_kick)
        if self.check_kick_at is not None and now >= self.check_kick_at:
            self.check_kick_at = None
            usual = self.crisp_of_kick
            if usual > 0 and crisp > 1.7 * usual and crisp > 0.12 * low:
                snare = self.snare.force(now)
            self.crisp_of_kick += (crisp - usual) * (0.35 if crisp < usual else 0.06)
            if usual == 0:
                self.crisp_of_kick = crisp
        if snare:
            self.snares.appendleft(snare)
            self.snare_rate += 1.0

        hat = self.hat.step(rise[3], now, audible)
        if hat:
            self.hats.appendleft(hat)

        self._follow_song(now, dt)

    def _follow_song(self, now, dt):
        self.kick_rate *= 1 - dt / 2.0          # hits in about two seconds
        self.snare_rate *= 1 - dt / 2.0
        weight = min(1.0, 2.2 * self.low_slow / max(self.slow, 1e-6))
        drive = min(1.0, 0.24 * self.kick_rate + 0.12 * self.snare_rate) * (0.35 + 0.65 * weight)
        self.drive += (drive - self.drive) * 0.008

        if now - self.bar_at > 4.0:             # no kicks to count
            self.bar += 1
            self.bar_at = now

        found = self.finder.step(self, now, float(self.new_rises[self.step_index, ALL]))
        known = self.memory.due(now, self.quiet_for == 0.0)
        if known is not None:
            began, power = self.memory.drop(known)
            self.finder.dropped(now, power)
            self._begin_drop(now, began, power, known)
        elif found and not self.memory.covers(now):
            self._dropped(now, *found)

    def _dropped(self, now, power, one):
        """one: the first beat of the bar it began on, if that is known."""
        began, clear = self._last_onset()
        if one is not None and (abs(began - one) > 0.045 or not clear):
            began = one
        self._begin_drop(now, began, power)

    def _begin_drop(self, now, began, power, known=-1):
        self.known = known
        self.story.drop(began, power, now)
        if self.memory.notes.begin is not None and not self.memory.notes.full:
            self.memory.notes.drops.append((began, power, self.rhythm.period))
        # Pictures that see it late still get to see the beginning.
        self.drop_at, self.drop_power = max(began, now - 0.10), power
        if power == 1.0:
            self.drops += 1
        self.bar_kicks = 1

    def _last_onset(self):
        """When the hit began that brought the bass, looking back a little,
        and whether that was easy to tell."""
        rows = self.new_rises[:self.step_index + 1]
        rows = np.concatenate([self.rhythm.history.last(36), rows])[-36:]
        strength = rows[:, 0] * 0.5 + rows[:, LOW]
        strength = np.convolve(strength, np.ones(3) / 3, "same")
        k = int(np.argmax(strength))
        about = self.time - (35 - k) * self.rhythm.row - 0.004
        found = self._pinpoint(about, 0.03, 0.02)
        return min(self.time, found[0] if found else about), bool(found and found[1] > 0.5)

    def _listen(self, ring, steps):
        """The new sound, in steps of 5 ms."""
        self.new_rises = None
        if steps <= 0:
            return
        size, hop = self.SHAPE_SIZE, self.hop
        sound = ring.read(self.done + steps * hop, size + (steps - 1) * hop)
        pieces = np.lib.stride_tricks.sliding_window_view(sound, size)[::hop]
        spectra = np.fft.rfft(pieces * self.window, axis=1)
        power = spectra.real ** 2 + spectra.imag ** 2
        levels = np.sqrt(np.stack([power[:, r].sum(1) for r in self.ranges], 1)).tolist()
        recent = pieces[:, -hop * 2:]
        rms = np.sqrt((recent * recent).mean(1)).tolist()
        self.new_rises = self._rises(power)
        for self.step_index, (level, loud) in enumerate(zip(levels, rms)):
            self.done += hop
            self.time = self.done / self.rate
            self._step(level, loud)
        self.rhythm.add(self.new_rises, self.time)

    def _rises(self, power):
        """How much louder than 10 to 15 ms ago: everything together, kicks,
        snares and hi-hats."""
        level = np.sqrt(power @ self.rise_bands)
        fade = 0.97 if self.time < self.fresh else 1.0
        self.rise_ref = max(self.rise_ref * (0.99985 * fade) ** len(level), float(level.max()), 1e-3)
        level = np.log1p(level * (200 / self.rise_ref))
        rows = np.concatenate([self.rise_levels, level])
        rise = np.maximum(0, rows[3:] - np.maximum(rows[1:-2], rows[:-3]))
        # In a lot of music everything else makes room for the kick.
        fall = np.maximum(0, np.minimum(rows[1:-2], rows[:-3]) - rows[3:])
        self.rise_levels = rows[-3:]
        return np.stack([rise.sum(1), rise[:, :6].sum(1), rise[:, 7:20].sum(1), rise[:, 20:].sum(1),
                         rise @ self.beat_weight + 2.0 * fall[:, 8:20].sum(1)], 1)

    def _pinpoint(self, time, before=0.05, after=None):
        """When exactly the hit near this time began, and how clear it was,
        0 to 1. None without one."""
        after = before if after is None else after
        around = self.locator.AROUND
        end = min(round((time + after + 0.03) * self.rate), self.ring.total)
        count = round((before + after + 0.03 + around / 2) * self.rate)
        start = (end - count) / self.rate
        found = self.locator.find(self.ring.read(end, count), time - before - start, time + after - start)
        if found is None:
            return None
        return start + found[0], min(1.0, found[1] / 6.0)

    # -- once per picture

    def update(self, ring, at, dt, delay=0.0):
        """Analyse everything that arrived since the last picture. at: the
        time the picture stands for, dt: since the one before."""
        ring.fill_gap()
        end = ring.total - int(delay * self.rate)
        if end - self.done > self.rate:         # the app was held up
            self.done = end - int(0.1 * self.rate)
        self.ring = ring
        self._listen(ring, (end - self.done) // self.hop)

        ahead = end / self.rate - at
        if self.ahead is None or abs(ahead - self.ahead) > 0.08:
            self.ahead = ahead
        self.ahead += (ahead - self.ahead) * min(1.0, dt)
        now = at + self.ahead
        self.memory.update(self)
        r = self.rhythm
        if self.memory.sure and abs(now - self.recalled) > 2:
            self._recall(now)
        r.update(now, dt, self._pinpoint)
        if r.jumped:
            self.one.shift(r.jumped)
        if r.relaid:
            r.relaid = False
            self.one.forget()
            self.story.relaid()
        for number, moment in r.beats:
            self._beat_done(number, moment)
        if r.period:
            self._follow_drums()
        self.story.update(now, dt, self)
        m = self._describe(ring.read(end, 4096), now, dt)
        self.tone.update(ring, end, dt, self.audible.value)
        self.kind.update(dt, self)
        return self._tell(m, now)

    def _beat_done(self, number, moment):
        """Beat number has just begun, so everything about the one before it
        is known."""
        r = self.rhythm
        ago = int((r.newest - moment) / r.row)
        rows = r.history.last(min(r.history.rows, int(r.period / r.row) + ago + 8))
        near = rows[-ago - 6:len(rows) - ago + 7]
        if self.beat_count:
            self.one.beat(number - 1, self.beat_kick, self.beat_sum / self.beat_count, self.tone.beat())
        self.beat_kick = float(near[:, LOW].max())
        self.beat_sum = np.zeros(BARS, np.float32)
        self.beat_count = 0

    def _follow_drums(self):
        """Eighths of a beat that are complete: which drums were in them?"""
        r = self.rhythm
        half = r.period / 16
        last = math.floor(r.at(r.newest - half - 0.015) * 8)
        if abs(last - self.eighth) > 16:            # the beats were numbered anew
            self.eighth = last - 1
        while self.eighth < last:
            self.eighth += 1
            ago = (r.newest - 0.01 - r.when(self.eighth / 8)) / r.row
            near = r.history.last(max(1, round(2 * half / r.row)), max(0, round(ago - half / r.row)))
            loudest = near.max(0)[[LOW, CRACK]]
            self.hit_top = np.maximum(self.hit_top * 0.9994, loudest)
            kick, snare = loudest / np.maximum(self.hit_top, 0.3)
            self.story.drums(self.eighth, float(kick), float(snare))

    def _recall(self, now):
        """The song played before. Take the beat from then, unless it is known
        just as well already."""
        r = self.rhythm
        first_time, self.recalled = self.recalled == 0, now
        if first_time and len(self.memory.song.kind) == len(astuple(self.kind.kind)):
            self.kind.recall(self.memory.song.kind)
        beat = self.memory.beat(now)
        if beat is None:
            return
        period, moment, to_one, length = beat
        away = r.at(moment) - round(r.at(moment))
        same = r.period and abs(r.period / period - 1) < 0.004 and abs(away) < 0.06
        if not same:
            r.recall(period, moment)
            self.story.relaid()
        if not same or self.one.sure < 0.8:
            self.one.recall(round(r.at(moment)) + to_one, length)

    def _note(self, m, now):
        """Write down what is found out about the song, for the next time."""
        r, notes = self.rhythm, self.memory.notes
        if notes.begin is None or notes.full:
            return
        part = PARTS.index(m.part)
        if not notes.parts or notes.parts[-1][1] != part:
            began = now - m.part_beats * r.period if r.period else now
            # Some parts are noticed late: what was noted since is wrong.
            while notes.parts and notes.parts[-1][0] > began - 0.2:
                notes.parts.pop()
            if not notes.parts or notes.parts[-1][1] != part:
                notes.parts.append((max(began, notes.begin), part))
        if abs(now - self.noted) > 2 and r.period and r.heard > 15 and r.sure > 0.8 and self.one.sure > 0.7:
            self.noted = now
            notes.kind = astuple(self.kind.found)
            notes.grid.append((r.mark, r.number, r.period, self.one.first, self.one.length))

    def _tell(self, m, now):
        """What the other modules found out."""
        r, s = self.rhythm, self.story
        m.bpm, m.beat, m.beat_sure = r.bpm, r.shown, r.sure
        m.one, m.one_sure = (r.shown - self.one.first) % self.one.length, self.one.sure
        m.drop_in, m.drop_in_sure = s.drop_in, s.drop_in_sure
        m.drop_beat = max(0.0, r.shown - s.drop_beat) if s.drop_beat is not None else -1.0
        m.drops = s.drops
        m.part, m.part_beats = s.part, max(0.0, r.shown - s.part_from)
        m.rise, m.fill = s.rise, s.fill
        m.lead, m.lead_on = self.tone.lead, self.tone.lead_on
        m.chord = self.tone.chord.value.astype(np.float32)
        m.kind = self.kind.kind
        m.drop_rank = s.drop_power or 1.0
        if self.memory.sure:
            self.memory.tell(m, now, self.known, r)
        self._note(m, now)
        return m

    @staticmethod
    def _fading(hits, now, fall):
        """The strength of the last hits. They take a moment to get there, so
        that a hit is a quick movement and not a jump."""
        level = 0.0
        for h in hits:
            age = max(0.0, now - h.t)
            level = max(level, h.v * (1 - math.exp(-age / 0.008)) * math.exp(-fall * age))
        return level

    def _describe(self, sound, now, dt):
        m = Music(T=now)
        m.silent = self.quiet_for > 0.25

        # Levels are shown relative to the loudest bands of the last seconds,
        # so quiet songs and a low volume in the player look just as lively.
        # But next to nothing has to look like nothing.
        power = powers(sound)
        slower = 0.81 ** dt
        audible = self.audible.to(smooth(-68, -56, 20 * math.log10(max(self.fast, 1e-6))), dt)
        level = self.bands.read(power)
        self.band_ref = max(self.band_ref * slower, float(np.sort(level)[-4:].mean()), 3e-4)
        x = level / self.band_ref
        # What a band does all the time is less interesting than its changes.
        self.band_mean += (x - self.band_mean) * min(1.0, 1.2 * dt)
        v = 0.85 * x + 0.75 * np.maximum(0.0, x - 1.15 * self.band_mean)
        m.spec = (np.minimum(1.25, 1.12 * v ** 0.72) * audible).astype(np.float32)

        fine = self.colour = self.fine.read(power)
        self.bar_ref = max(self.bar_ref * slower, float(np.sort(fine)[-4:].mean()), 3e-4)
        m.bars = (np.minimum(1.0, (fine / self.bar_ref) ** 0.95) * audible).astype(np.float32)
        self.beat_sum += 20 * np.log10(fine / self.bar_ref + 3e-3)
        self.beat_count += 1

        # A gentle song stays gentle however loud it is; drums and bass drive.
        loudness = min(1.0, self.slow / self.slow_peak)
        m.dropT = min(NEVER, max(0.0, now - self.drop_at))
        m.energy = loudness * (0.40 + 0.62 * self.drive)
        m.energy = max(m.energy, 0.95 * self.finder.build)
        if m.dropT < 16:
            m.energy += 0.18 * self.drop_power * (1 - m.dropT / 16)
        m.energy = 0.03 if m.silent else float(min(1.2, m.energy))

        for hits, name in ((self.kicks, "kicks"), (self.snares, "snares")):
            setattr(m, name, [Hit(h.v, h.t, h.id, max(0.0, now - h.t)) for h in hits if now - h.t < 3.0])
        m.K = self._fading(self.kicks, now, 7.5)
        m.S = self._fading(self.snares, now, 11)
        m.Ht = self._fading(self.hats, now, 26)

        m.wob = min(1.0, self.low_fast / (0.8 * self.low_peak)) * (1 - 0.62 * m.K)
        m.impact = self.drop_power * math.exp(-3.2 * m.dropT)
        m.drop_power = self.drop_power
        build, hush_from = self.finder.build, self.finder.hush_from
        m.build = build if build > 0.05 and m.dropT > 1 else 0.0
        if hush_from is not None and self.quiet_for < 1.5:
            m.hush = max(0.0, now - hush_from)
        m.loud = m.energy > 0.58 and self.drive > 0.35 and m.hush < 0 and m.build < 0.3
        m.kaleido = self.drops > 0 and self.drops % 2 == 0 and m.dropT < 16 and self.finder.no_bass < 1.0
        m.bar = self.bar
        m.accent = self.bar_kicks % 16 == 1
        return m


class Listener:
    """The recording and its analysis together."""

    def __init__(self, choose_device, delay=0.0):
        self.recorder = Recorder(choose_device)
        self.shelf = Shelf()
        self.delay = delay
        self._ring = None
        self._analyser = None
        self._song = None           # the current one, and where in it that was when

    def start(self):
        self.recorder.start()

    def stop(self):
        self.recorder.stop()
        if self._analyser is not None:
            self._analyser.close()
        self.shelf.close()

    def new_song(self, key=None, position=None):
        """key: a text that identifies the song, or None. position: seconds
        into it, if known."""
        self._song = key, position, time.perf_counter()
        if self._analyser is not None:
            self._analyser.new_song(key, position)

    def place(self, position):
        """Where in the song the player says it is, in seconds. The more often
        the better, but only while it plays."""
        if self._song is not None:
            self._song = self._song[0], position, time.perf_counter()
        if self._analyser is not None:
            self._analyser.place(position)

    @property
    def quiet_for(self):
        """Seconds since the last sound."""
        return self._analyser.quiet_for if self._analyser is not None else NEVER

    def update(self, at, dt):
        ring = self.recorder.ring
        if ring is not self._ring:
            if self._analyser is not None:
                self._analyser.close()
            self._ring = ring
            self._analyser = Analyser(ring.rate, self.shelf)
            if self._song is not None:
                key, position, then = self._song
                since = time.perf_counter() - then
                self._analyser.new_song(key, None if position is None else position + since)
        return self._analyser.update(ring, at, dt, self.delay)
