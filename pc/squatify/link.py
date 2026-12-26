"""The USB serial connection to the speaker. See main/pc_link.h for the
messages.

Pictures are made on a steady beat, one for each time the panel in the speaker
refreshes itself. The speaker says how well each of them was timed, and the
beat moves until they arrive just before they are needed. That way every
picture is shown for the same time, and shows the newest sound there is.
"""

import logging
import queue
import struct
import threading
import time
from logging.handlers import RotatingFileHandler

import serial
from serial.tools import list_ports

from .config import DATA_DIR
from .punctual import first_in_line

log = logging.getLogger("link")

VID, PID = 0x303A, 0x4011

PICTURE, BACKLIGHT, LIGHT, KEEP_ALIVE, SCREEN_SETUP, HELLO, HEADERS = 1, 2, 3, 4, 5, 6, 7

IN_FLIGHT = 3               # pictures on their way at the same time

SILENCE = 4                 # seconds without a word from the speaker

# A good button is closed for as long as the finger is on it.
SHORTEST_PRESS = 60         # ms
MOSTLY_CLOSED = 80          # percent of that time


def good_contact(held, closed):
    return held >= SHORTEST_PRESS and closed >= MOSTLY_CLOSED


def message(kind, payload=b"", sequence=0):
    head = struct.pack("<2sBBHI", b"SQ", kind, 0, sequence & 0xFFFF, len(payload))
    check = (sum(head) & 0xFFFF) ^ 0x5AA5
    return head + struct.pack("<H", check) + payload


def pad(data):
    """A USB transfer only ends early on a packet that is not full, so a
    write must not be a multiple of 64 bytes long."""
    return data + b"\0" if len(data) % 64 == 0 else data


class Average:
    def __init__(self, start, rate=0.1):
        self.value, self.rate = start, rate

    def add(self, x):
        self.value += (x - self.value) * self.rate


class Beat:
    """When to start on each picture. All times are those of
    time.perf_counter()."""

    STEP = 0.0015           # so much earlier or later at most, from one picture to the next

    def __init__(self, period=1 / 60):
        self.lock = threading.Lock()
        self.period = period
        self.next = time.perf_counter()
        self.wanted = None      # seconds that making a picture may take. None: no more than it does
        self.room = period      # and what it may take at the moment
        self.moved = 0.0        # how far the beat has been moved altogether
        self.begun = self.next, 0.0     # when the last picture was to begin, and self.moved then

    def restart(self, period):
        with self.lock:
            self.period = period
            self.next = time.perf_counter()

    def feedback(self, spare, period, took, moved):
        """A picture is on the screen, and could have come this much later.
        took: the time from its beginning until it was on its way. moved: what
        self.moved was then."""
        with self.lock:
            self.period += (period - self.period) * 0.2
            self.room = took + spare - (self.moved - moved)
            by = 0.12 * spare
            if self.wanted is not None:
                # To the speaker, one refresh of its screen is as good as the
                # next. Rather begin earlier than leave one out.
                away = self.room - self.wanted
                away -= self.period * round(away / self.period + 0.3)
                self.room = self.wanted + away
                by = 0.15 * away
            by = max(-self.STEP, min(self.STEP, by))
            self.next += by
            self.moved += by
            self.room -= by

    def take(self):
        """Go on to the next picture. Returns the time this one stands for.
        They are all the same distance apart, even when making one took too
        long, so that movements are even."""
        with self.lock:
            now = time.perf_counter()
            late = now - self.next
            if late > 1.0:                      # after a pause
                self.next = now
            elif late > self.period:
                self.next += self.period * int(late / self.period)
            this = self.next
            self.next += self.period
            self.begun = this, self.moved
            return this


class Link:
    def __init__(self, port="", turned=False, inverted=False, swapped=False, fast=False):
        self._wanted = port
        self._setup = (turned, inverted, swapped, fast)
        # ("button", name, pressed), ("contact", name, ms, percent), ("knob", clicks)
        self.events = queue.SimpleQueue()
        self.wake = threading.Event()       # set whenever something arrives

        self.connected = False
        self.max_picture = 0
        self.two_parts = True               # what kind of pictures it wants
        self.half_turn = turned

        self.beat = Beat()
        self.lock = threading.Lock()
        self._sent = {}                     # sequence: [start, bytes, arrived, and Beat.begun]
        self._sequence = 0
        self._arrived = 0.0                 # when the last picture did
        self.transfer = Average(0.014)
        self.drawing = Average(0.017)
        self.rate = Average(900_000.0)      # bytes per second
        self.latency = Average(0.045)       # start of a transfer to shown
        self.shown = 0
        self.failed = 0
        self.lost_headers = False
        self._pressed = set()               # buttons that have worked
        self._contacts = {}                 # of each button: presses, bad ones

        self._out = queue.Queue(maxsize=8)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="link", daemon=True)

        self.device_log = logging.getLogger("speaker-log")
        self.device_log.propagate = False
        self.device_log.setLevel(logging.INFO)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(DATA_DIR / "speaker.log", maxBytes=1_000_000,
                                      backupCount=2, encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s"))
        self.device_log.addHandler(handler)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(2)

    # ------------------------------------------------------------- pictures

    def may_send(self):
        """False while enough pictures are on their way."""
        with self.lock:
            now = time.perf_counter()
            for sequence, entry in list(self._sent.items()):
                if now - entry[0] > 0.6:        # lost, for whatever reason
                    del self._sent[sequence]
            return len(self._sent) < IN_FLIGHT

    def sizes(self):
        """How large a picture should be at most, in bytes, and how large it
        can be."""
        if not self.connected or not self.max_picture:
            return 14000, 24000
        room = self.rate.value * self.beat.period
        limit = self.max_picture - 64
        return min(0.80 * room, limit), min(1.10 * room, limit) if self.two_parts else limit

    def send_picture(self, headers, picture, extra=b""):
        with self.lock:
            self._sequence = (self._sequence + 1) & 0xFFFF
            sequence = self._sequence
            data = extra
            if headers:
                data += message(HEADERS, headers)
            data = pad(data + message(PICTURE, picture, sequence))
            self._sent[sequence] = [time.perf_counter(), len(data), 0.0, self.beat.begun]
        if not self._send(data):
            with self.lock:
                self._sent.pop(sequence, None)

    def send(self, kind, payload=b""):
        if self.connected:
            self._send(pad(message(kind, payload)))

    def _send(self, data):
        try:
            self._out.put_nowait(data)
            return True
        except queue.Full:
            return False

    # ------------------------------------------------------------ connection

    def _find(self):
        if self._wanted:
            return self._wanted
        for port in list_ports.comports():
            if port.vid == VID and port.pid == PID:
                return port.device
        return None

    def _run(self):
        first_in_line()
        told = None
        while not self._stop.is_set():
            name = self._find()
            if name is None:
                self._stop.wait(1.0)
                told = None
                continue
            try:
                port = serial.Serial(name, 115200, timeout=0.2, write_timeout=1.0)
            except (OSError, serial.SerialException) as err:
                if told != str(err):
                    told = str(err)
                    if "PermissionError" in told or "Access is denied" in told:
                        log.warning("%s is in use by another program, such as the VS Code monitor. "
                                    "Waiting for it to be closed.", name)
                    else:
                        log.warning("Cannot open %s: %s", name, err)
                self._stop.wait(1.5)
                continue

            told = None
            log.info("Speaker found on %s", name)
            broken = threading.Event()
            writer = threading.Thread(target=self._write, args=(port, broken), daemon=True)
            while not self._out.empty():
                self._out.get_nowait()
            with self.lock:
                self._sent.clear()
            writer.start()
            try:
                self._read(port, broken)
            except (OSError, serial.SerialException) as err:
                log.info("Speaker disconnected (%s)", err)
            finally:
                broken.set()
                self.connected = False
                self.events.put(("disconnected",))
                self.wake.set()
                try:
                    port.close()
                except OSError:
                    pass
                writer.join(2)
            self._stop.wait(0.5)

    def _write(self, port, broken):
        first_in_line()
        while not broken.is_set():
            try:
                data = self._out.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                port.write(data)
            except serial.SerialTimeoutException:
                log.warning("The speaker takes no data")
                try:
                    port.reset_output_buffer()
                except (OSError, serial.SerialException):
                    pass
            except (OSError, serial.SerialException):
                broken.set()

    def _read(self, port, broken):
        buffer = b""
        hello_at = 0.0
        heard_at, silent = time.perf_counter(), False
        while not self._stop.is_set() and not broken.is_set():
            if not self.connected and time.perf_counter() - hello_at > 1.0:
                hello_at = time.perf_counter()
                self._send(pad(message(HELLO)))
            data = port.read(max(1, port.in_waiting))
            # The speaker's log has several lines per second.
            if data:
                heard_at, silent = time.perf_counter(), False
            elif self.connected and not silent and time.perf_counter() - heard_at > SILENCE:
                silent = True
                log.warning("The speaker does not answer any more. Unplug it and plug it in again. If this "
                            "happens often, flash the current firmware")
            buffer += data
            *lines, buffer = buffer.split(b"\n")
            for line in lines:
                self._line(line)
            if len(buffer) > 4096:
                buffer = b""

    def _line(self, line):
        # An event may follow directly on a piece of log.
        text, mark, event = line.partition(b"\x1e")
        if text.strip():
            self.device_log.info(text.decode("utf-8", "replace").rstrip())
        if mark:
            try:
                self._event(event.decode("ascii").split())
            except (ValueError, IndexError, UnicodeDecodeError):
                log.debug("Not understood: %r", event)

    def _event(self, words):
        now = time.perf_counter()
        kind = words[0]
        if kind == "R":
            with self.lock:
                entry = self._sent.get(int(words[1]))
                if entry:
                    entry[2] = now
                    self.transfer.add(min(0.1, now - entry[0]))
                    # It could only set off when the one before had arrived.
                    taken = now - max(entry[0], self._arrived)
                    self._arrived = now
                    if entry[1] > 4000:
                        self.rate.add(min(1_200_000, entry[1] / max(0.001, taken)))
        elif kind == "D":
            self._shown(now, [int(w) for w in words[1:]])
        elif kind == "B":
            name, pressed = words[1], words[2] == "1"
            if pressed and name not in self._pressed:
                self._pressed.add(name)
                wired = {"GND": " (wired to GND)", "3V3": " (wired to 3.3 V)"}
                log.info("Button %s works%s", name, wired.get("".join(words[3:4]), ""))
            self.events.put(("button", name, pressed))
            if not pressed:
                self._contact(name, *(int(w) for w in words[4:6]))
        elif kind == "K":
            self.events.put(("knob", int(words[1])))
        elif kind == "N":
            if not self.connected:      # once for each connection
                log.info("From the speaker: %s", " ".join(words[1:]))
        elif kind == "H":
            self._hello([int(w) for w in words[1:]])
        self.wake.set()

    def _contact(self, name, held=None, closed=None):
        """A press is over. Older firmware does not say how it was."""
        self.events.put(("contact", name, held, closed))
        if closed is None:
            return
        presses, bad = self._contacts.get(name, (0, 0))
        presses, bad = presses + 1, bad + (not good_contact(held, closed))
        if bad == 3 and presses <= 10:      # so it is said only once
            log.warning("Button %s has a bad contact. What to do about it: see Buttons in pc/README.md",
                        name)
        self._contacts[name] = presses, bad

    def _shown(self, now, numbers):
        sequence, _, total, ok = numbers[:4]
        with self.lock:
            entry = self._sent.pop(sequence, None)
            if ok:
                self.drawing.add(min(0.2, total / 1e6))
            if entry:
                self.latency.add(min(0.5, now - entry[0]))
        self.shown += ok
        self.failed += 1 - ok
        if not ok:
            self.lost_headers = True
        elif entry:
            begun, moved = entry[3]
            if len(numbers) >= 6:
                self.beat.feedback(numbers[4] / 1e6, numbers[5] / 1e6, entry[0] - begun, moved)
            elif entry[2]:
                # Older firmware. How long did the picture wait for the screen?
                waited = now - total / 1e6 - entry[2]
                self.beat.feedback(waited - 0.004, self.drawing.value + 0.0005, entry[0] - begun, moved)

    def _hello(self, numbers):
        protocol, width, height, self.max_picture = numbers[:4]
        turned, inverted, swapped, fast = self._setup
        self.two_parts = protocol >= 2
        if self.two_parts:
            period, self.half_turn = numbers[4] / 1e6, turned != bool(numbers[5])
        else:
            # Older firmware: it has other ideas of what is normal, and turns
            # the picture itself.
            period, turned, self.half_turn = 0.039, not turned, False
        if not self.connected:
            log.info("Screen ready: %sx%s, %.0f pictures/s, up to %s bytes each", width, height,
                     1 / period, self.max_picture)
            if not self.two_parts:
                log.info("The speaker has older firmware. Everything works, but flash the new one "
                         "for smooth pictures")
            self.beat.restart(period)
        if self.max_picture == 0:
            log.warning("The speaker says its screen is not working")
        self.lost_headers = True
        setup = turned | inverted << 1 | swapped << 2 | (fast and self.two_parts) << 3
        self._send(pad(message(SCREEN_SETUP, bytes([setup]))))
        self.connected = True
        self.events.put(("connected",))
