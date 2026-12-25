"""Finds the speaker among Windows' sound devices and sets its volume.

It is the same volume the taskbar shows, so both always agree.
"""

import logging
import queue
import threading
import time

log = logging.getLogger("volume")

HARDWARE_ID = "VID_303A&PID_4011"


class Speaker:
    def __init__(self, wanted="", step=2):
        self._wanted = wanted
        self._step = step / 100
        self.name = None            # as Windows calls it, None: use the default
        self.level = None           # 0 to 1
        self.muted = False
        self._turns = queue.SimpleQueue()
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, name="volume", daemon=True)
        self._endpoint = None
        self._ids = None
        self._target = None
        self._last_turn = 0.0

    def start(self):
        self._thread.start()
        self._ready.wait(4)

    def stop(self):
        self._stop.set()

    def device_name(self):
        return self.name

    def turn(self, clicks):
        """The knob was turned. Returns the volume to show right away."""
        now = time.perf_counter()
        fast = now - self._last_turn < 0.05
        self._last_turn = now
        change = clicks * self._step * (2 if fast or abs(clicks) > 1 else 1)
        if self.level is None:
            return None
        self.level = max(0.0, min(1.0, self.level + change))
        if change > 0:
            self.muted = False
        self._turns.put(self.level)
        return self.level

    def _run(self):
        import comtypes

        comtypes.CoInitialize()
        look_at = 0.0
        trouble = None
        while not self._stop.is_set():
            try:
                now = time.perf_counter()
                if now >= look_at:
                    self._look()
                    self._ready.set()
                    look_at = now + 2.0
                self._work()
                trouble = None
            except Exception as err:        # a device went away in between
                if trouble != str(err):
                    trouble = str(err)
                    log.warning("Volume: %s", err)
                self._endpoint = self._ids = None
                self._ready.set()
                self._stop.wait(1.0)

    def _look(self):
        """Has a sound device come, gone, or become the default?"""
        from pycaw.pycaw import AudioUtilities, DEVICE_STATE, EDataFlow, ERole

        enumerator = AudioUtilities.GetDeviceEnumerator()
        found = enumerator.EnumAudioEndpoints(EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value)
        devices = [found.Item(i) for i in range(found.GetCount())]
        if not devices:
            self._endpoint, self._ids, self.name, self.level = None, [], None, None
            return
        default = enumerator.GetDefaultAudioEndpoint(EDataFlow.eRender.value, ERole.eMultimedia.value)
        ids = [d.GetId() for d in devices] + [default.GetId()]
        if ids == self._ids and self._endpoint is not None:
            return

        chosen = None
        for device in devices if self._wanted != "default" else ():
            device = AudioUtilities.CreateDevice(device)
            if self._wanted:
                match = self._wanted.lower() in (device.FriendlyName or "").lower()
            else:
                match = any(isinstance(v, str) and HARDWARE_ID in v.upper()
                            for v in device.properties.values())
            if match:
                chosen = device
                break
        self.name = chosen.FriendlyName if chosen else None
        device = chosen or AudioUtilities.CreateDevice(default)
        self._endpoint = device.EndpointVolume
        self._ids = ids
        self._target = None
        self.level = self._endpoint.GetMasterVolumeLevelScalar()
        log.info("Speaker: %s%s", device.FriendlyName,
                 "" if chosen else " (Windows' default, the Squatify speaker is not there)")

    def _work(self):
        target = None
        try:
            target = self._turns.get(timeout=0.15)
            while True:
                target = self._turns.get_nowait()
        except queue.Empty:
            pass
        endpoint = self._endpoint
        if endpoint is None:
            return
        if target is not None:
            if endpoint.GetMute() and target > 0:
                endpoint.SetMute(0, None)
            endpoint.SetMasterVolumeLevelScalar(target, None)
            # The speaker only knows whole decibels. Remember what was asked
            # for, or small steps would be rounded away.
            self._target = (target, endpoint.GetMasterVolumeLevelScalar())
            return
        real = endpoint.GetMasterVolumeLevelScalar()
        self.muted = bool(endpoint.GetMute())
        if time.perf_counter() - self._last_turn < 0.3:
            return
        if self._target and abs(real - self._target[1]) < 0.004:
            self.level = self._target[0]
        else:
            self._target = None
            self.level = real
