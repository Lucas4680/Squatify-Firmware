"""The USB serial connection to the speaker. See main/pc_link.h for the
messages.

Pictures are not sent on a fixed beat. The speaker reports when a picture has
arrived and when it is on the screen, and from that the app works out the
latest moment to start on the next one. That way no picture waits in line
anywhere, and each shows the newest sound there is.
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

log = logging.getLogger("link")

VID, PID = 0x303A, 0x4011

PICTURE, BACKLIGHT, LIGHT, KEEP_ALIVE, SCREEN_SETUP, HELLO = 1, 2, 3, 4, 5, 6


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


class Link:
    def __init__(self, port="", setup=0):
        self._wanted = port
        self._setup = setup
        self.events = queue.SimpleQueue()   # ("button", name, pressed), ("knob", clicks)
        self.wake = threading.Event()       # set whenever something arrives

        self.connected = False
        self.max_jpeg = 0

        # Timing of the pictures, all in seconds.
        self.lock = threading.Lock()
        self._sent = {}                     # sequence: [start, bytes, arrived]
        self._sequence = 0
        self._draw_done_at = 0.0            # when the screen will be free
        self.transfer = Average(0.016)
        self.drawing = Average(0.033)
        self.rate = Average(900_000.0)      # bytes per second
        self.latency = Average(0.050)       # start of a transfer to shown
        self.shown = 0
        self.failed = 0

        self._out = queue.Queue(maxsize=4)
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

    def time_for_next(self, prepare):
        """When to start on the next picture, given how long making it takes.
        None: not now, wait for news from the speaker."""
        with self.lock:
            now = time.perf_counter()
            for sequence, entry in list(self._sent.items()):
                if now - entry[0] > 0.6:        # lost, for whatever reason
                    del self._sent[sequence]
            if len(self._sent) >= 2:
                return None
            free = self._draw_done_at
            for start, _, arrived in self._sent.values():
                if not arrived:
                    free = max(free, start + self.transfer.value) + self.drawing.value
            return free - self.transfer.value - prepare - 0.002

    def send_picture(self, jpeg, extra=b""):
        with self.lock:
            self._sequence = (self._sequence + 1) & 0xFFFF
            sequence = self._sequence
            data = pad(extra + message(PICTURE, jpeg, sequence))
            self._sent[sequence] = [time.perf_counter(), len(data), False]
        self._send(data)

    def send(self, kind, payload=b""):
        if self.connected:
            self._send(pad(message(kind, payload)))

    def _send(self, data):
        try:
            self._out.put_nowait(data)
        except queue.Full:
            pass

    # ------------------------------------------------------------ connection

    def _find(self):
        if self._wanted:
            return self._wanted
        for port in list_ports.comports():
            if port.vid == VID and port.pid == PID:
                return port.device
        return None

    def _run(self):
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
                self._draw_done_at = 0.0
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
        while not self._stop.is_set() and not broken.is_set():
            if not self.connected and time.perf_counter() - hello_at > 1.0:
                hello_at = time.perf_counter()
                self._send(pad(message(HELLO)))
            buffer += port.read(max(1, port.in_waiting))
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
                    entry[2] = True
                    self.transfer.add(min(0.1, now - entry[0]))
                    if entry[1] > 4000:
                        self.rate.add(entry[1] / max(0.001, now - entry[0]))
                    self._draw_done_at = max(now, self._draw_done_at) + self.drawing.value
        elif kind == "D":
            sequence, _, total, ok = (int(w) for w in words[1:5])
            with self.lock:
                entry = self._sent.pop(sequence, None)
                self.drawing.add(min(0.2, total / 1e6))
                waiting = sum(e[2] for e in self._sent.values())
                self._draw_done_at = now + waiting * self.drawing.value
                if entry:
                    self.latency.add(min(0.5, now - entry[0]))
            self.shown += ok
            self.failed += 1 - ok
        elif kind == "B":
            self.events.put(("button", words[1], words[2] == "1"))
        elif kind == "K":
            self.events.put(("knob", int(words[1])))
        elif kind == "N":
            if not self.connected:      # once for each connection
                log.info("From the speaker: %s", " ".join(words[1:]))
        elif kind == "H":
            self.max_jpeg = int(words[4])
            if not self.connected:
                log.info("Screen ready: %sx%s, pictures up to %s bytes", words[2], words[3], words[4])
            if self.max_jpeg == 0:
                log.warning("The speaker says its screen is not working")
            self._send(pad(message(SCREEN_SETUP, bytes([self._setup]))))
            self.connected = True
            self.events.put(("connected",))
        self.wake.set()
