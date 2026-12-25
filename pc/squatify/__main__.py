"""python -m squatify [--preview]"""

import argparse
import ctypes
import logging
import sys
from ctypes import wintypes
from logging.handlers import RotatingFileHandler

from . import __version__
from . import config as cfg

log = logging.getLogger("squatify")


def set_up_logging():
    cfg.DATA_DIR.mkdir(parents=True, exist_ok=True)
    file = RotatingFileHandler(cfg.DATA_DIR / "app.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    file.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    handlers = [file]
    if sys.stderr is not None:              # there is none when started by pythonw
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
        handlers.append(console)
    logging.basicConfig(level=logging.INFO, handlers=handlers)


def only_one():
    """False if the app is already running. Windows frees the name when the
    program ends, however it ends."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    only_one.handle = kernel.CreateMutexW(None, False, "Local\\SquatifyApp")
    return ctypes.get_last_error() != 183   # ERROR_ALREADY_EXISTS


def stay_punctual():
    """Windows slows programs without a visible window down and wakes them up
    late, to save power. That would make the picture lag."""
    ctypes.WinDLL("winmm").timeBeginPeriod(1)

    class PowerThrottling(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG),
                    ("StateMask", wintypes.ULONG)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetProcessInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    kernel.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    me = kernel.GetCurrentProcess()
    # 1: no slowing down, 4: keep the timer precise.
    state = PowerThrottling(1, 1 | 4, 0)
    if not kernel.SetProcessInformation(me, 4, ctypes.byref(state), ctypes.sizeof(state)):
        log.debug("Power throttling could not be switched off")
    kernel.SetPriorityClass(me, 0x8000)     # above normal


def main():
    parser = argparse.ArgumentParser(prog="squatify", description=__doc__)
    parser.add_argument("--preview", action="store_true",
                        help="show the screen in a window, with keys as buttons; works without the speaker")
    parser.add_argument("--standby", metavar="FILE", help="save the speaker's standby picture and quit")
    options = parser.parse_args()

    set_up_logging()
    if options.standby:
        from .app import standby_picture
        standby_picture().save(options.standby, "JPEG", quality=88, subsampling=2)
        return 0
    if not only_one():
        log.warning("Squatify is already running")
        return 1

    log.info("Squatify %s", __version__)
    stay_punctual()
    from .app import App

    preview = None
    if options.preview:
        from .preview import Preview
        preview = Preview()
    try:
        App(cfg.load(), preview).run()
    except KeyboardInterrupt:
        pass
    except Exception:
        log.exception("Squatify stopped because of an error")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
