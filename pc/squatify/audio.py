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
from dataclasses import dataclass, field

import numpy as np

from .motion import Follower, smooth

log = logging.getLogger("audio")

BANDS = 64          # what the visualizer reads
BARS = 80           # the fine spectrum along the bottom of the screen
RING_SECONDS = 3.0
HOP = 0.005         # beat detection looks every 5 ms

NEVER = 99.0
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

    def __init__(self, rate):
        self.rate = rate
        self.hop = int(rate * HOP)
        self.done = 0               # sample number analysed so far
        self.time = 0.0             # the same in seconds
        self.ahead = None           # of the clock of the pictures

        self.bands = BandReader(rate, np.geomspace(34, 14000, BANDS + 1))
        self.fine = BandReader(rate, np.geomspace(38, 15000, BARS + 1))
        self.band_ref = 1e-3
        self.bar_ref = 1e-3
        self.audible = Follower(0.0, 0.06, 0.25)
        self.band_mean = np.zeros(BANDS, np.float32)

        self.window = lopsided_window(self.SHAPE_SIZE, 240)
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
        self.fast = 0.0
        self.slow = 0.0
        self.peak = 1e-3
        self.slow_peak = 5e-4
        self.low_fast = 0.0
        self.low_slow = 0.0
        self.low_peak = 1e-3
        self.low_slow_peak = 5e-4
        self.treble_slow = 0.0
        self.treble_peak = 1e-3
        self.kick_rate = 0.0
        self.snare_rate = 0.0
        self.drive = 0.0

        self.no_bass = 0.0          # how long the bass has been away
        self.with_bass = 0.0
        self.build = 0.0
        self.hush_from = None
        self.back_at = -NEVER       # when sound came back after a hush
        self.drop_at = -NEVER
        self.drop_power = 0.0
        self.drops = 0
        self.bar_kicks = 0
        self.bar = 0
        self.bar_at = 0.0
        self.quiet_for = NEVER

    def new_song(self):
        """Make room for a song that is quieter than the last one."""
        for name in ("peak", "slow_peak", "low_peak", "low_slow_peak", "treble_peak"):
            setattr(self, name, getattr(self, name) * 0.5)
        self.no_bass = self.with_bass = self.build = 0.0
        self.hush_from = None
        self.drops = 0

    # -- one step of 5 ms

    def _step(self, sound):
        dt = HOP
        now = self.time

        spectrum = np.abs(np.fft.rfft(sound * self.window))
        power = spectrum * spectrum
        low, body, crisp, air = (math.sqrt(float(power[r].sum())) for r in self.ranges)
        recent = sound[-self.hop * 2:]
        rms = math.sqrt(float(recent @ recent) / len(recent))

        # Loudness, and the loudest it has been in the last half minute or so.
        self.fast += (rms - self.fast) * (0.35 if rms > self.fast else 0.05)
        self.slow += (rms - self.slow) * 0.005
        self.peak = max(self.peak * 0.99985, self.fast, 5e-4)
        self.slow_peak = max(self.slow_peak * 0.99993, self.slow, 2e-4)
        self.low_fast += (low - self.low_fast) * (0.5 if low > self.low_fast else 0.08)
        self.low_slow += (low - self.low_slow) * 0.006
        self.low_peak = max(self.low_peak * 0.99985, self.low_fast, 5e-4)
        self.low_slow_peak = max(self.low_slow_peak * 0.99993, self.low_slow, 2e-4)
        treble = crisp + 0.7 * air
        self.treble_slow += (treble - self.treble_slow) * 0.004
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
        bass = self.low_slow / self.low_slow_peak
        loudness = self.slow / self.slow_peak
        treble = self.treble_slow / self.treble_peak
        bass_now = self.low_fast > 0.45 * self.low_peak

        self.kick_rate *= 1 - dt / 2.0          # hits in about two seconds
        self.snare_rate *= 1 - dt / 2.0
        weight = min(1.0, 2.2 * self.low_slow / max(self.slow, 1e-6))
        drive = min(1.0, 0.24 * self.kick_rate + 0.12 * self.snare_rate) * (0.35 + 0.65 * weight)
        self.drive += (drive - self.drive) * 0.008

        if now - self.bar_at > 4.0:             # no kicks to count
            self.bar += 1
            self.bar_at = now

        # Sudden silence in the middle of loud music.
        if self.hush_from is None:
            if self.fast < 0.07 * self.peak and loudness > 0.35 and self.with_bass + 4 * self.build > 0.5:
                self.hush_from = now
        elif self.fast > 0.25 * self.peak or now - self.hush_from > 1.6:
            if self.fast > 0.25 * self.peak and now - self.hush_from > 0.15:
                self.back_at = now
            self.hush_from = None

        # The bass comes in after a silence, a build-up or a long break.
        if bass_now:
            if now - self.back_at < 0.12 or (self.no_bass > 3.0 and self.build > 0.25):
                self._drop(now, 1.0)
            elif self.no_bass > 5.0 and self.drops + self.with_bass > 0 and loudness > 0.4:
                self._drop(now, 0.5)

        if bass < 0.34:
            self.no_bass += dt
            self.with_bass = max(0.0, self.with_bass - 2 * dt)
        elif bass > 0.50:
            self.no_bass = 0.0
            self.with_bass = min(6.0, self.with_bass + dt)

        # A build-up: no bass, but the rest stays busy or grows.
        building = self.no_bass > 2.0 and treble > 0.45 and self.quiet_for == 0.0
        aim = 0.0
        if building:
            aim = min(1.0, (self.no_bass - 2.0) / 7.0) * min(1.0, (treble - 0.45) / 0.35)
        self.build += (aim - self.build) * (0.004 if aim > self.build else 0.03)

    def _drop(self, now, power):
        self.no_bass = 0.0
        self.back_at = -NEVER
        if now - self.drop_at > 6.0:
            self.drop_at = now
            self.drop_power = power
            if power == 1.0:
                self.drops += 1
            self.build = 0.0
            self.bar_kicks = 1

    # -- once per picture

    def update(self, ring, at, dt, delay=0.0):
        """Analyse everything that arrived since the last picture. at: the
        time the picture stands for, dt: since the one before."""
        ring.fill_gap()
        end = ring.total - int(delay * self.rate)
        if end - self.done > self.rate:         # the app was held up
            self.done = end - int(0.1 * self.rate)
        while self.done + self.hop <= end:
            self.done += self.hop
            self.time = self.done / self.rate
            self._step(ring.read(self.done, self.SHAPE_SIZE))

        ahead = end / self.rate - at
        if self.ahead is None or abs(ahead - self.ahead) > 0.08:
            self.ahead = ahead
        self.ahead += (ahead - self.ahead) * min(1.0, dt)
        return self._describe(ring.read(end, 4096), at + self.ahead, dt)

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

        fine = self.fine.read(power)
        self.bar_ref = max(self.bar_ref * slower, float(np.sort(fine)[-4:].mean()), 3e-4)
        m.bars = (np.minimum(1.0, (fine / self.bar_ref) ** 0.95) * audible).astype(np.float32)

        # A gentle song stays gentle however loud it is; drums and bass drive.
        loudness = min(1.0, self.slow / self.slow_peak)
        m.dropT = min(NEVER, max(0.0, now - self.drop_at))
        m.energy = loudness * (0.40 + 0.62 * self.drive)
        m.energy = max(m.energy, 0.95 * self.build)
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
        m.build = self.build if self.build > 0.05 and m.dropT > 1 else 0.0
        if self.hush_from is not None and self.quiet_for < 1.5:
            m.hush = max(0.0, now - self.hush_from)
        m.loud = m.energy > 0.58 and self.drive > 0.35 and m.hush < 0 and m.build < 0.3
        m.kaleido = self.drops > 0 and self.drops % 2 == 0 and m.dropT < 16 and self.no_bass < 1.0
        m.bar = self.bar
        m.accent = self.bar_kicks % 16 == 1
        return m


class Listener:
    """The recording and its analysis together."""

    def __init__(self, choose_device, delay=0.0):
        self.recorder = Recorder(choose_device)
        self.delay = delay
        self._ring = None
        self._analyser = None

    def start(self):
        self.recorder.start()

    def stop(self):
        self.recorder.stop()

    def new_song(self):
        if self._analyser is not None:
            self._analyser.new_song()

    @property
    def quiet_for(self):
        """Seconds since the last sound."""
        return self._analyser.quiet_for if self._analyser is not None else NEVER

    def update(self, at, dt):
        ring = self.recorder.ring
        if ring is not self._ring:
            self._ring = ring
            self._analyser = Analyser(ring.rate)
        return self._analyser.update(ring, at, dt, self.delay)
