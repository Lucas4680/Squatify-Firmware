"""python -m squatify [--mirror | --preview | --buttons]"""

import argparse
import ctypes
import logging
import sys
from ctypes import wintypes
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__
from . import config as cfg
from .punctual import stay_punctual

log = logging.getLogger("squatify")


def set_up_logging(name="app"):
    cfg.DATA_DIR.mkdir(parents=True, exist_ok=True)
    file = RotatingFileHandler(cfg.DATA_DIR / f"{name}.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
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


def main():
    parser = argparse.ArgumentParser(prog="squatify", description=__doc__)
    parser.add_argument("--mirror", action="store_true",
                        help="show what is on the speaker's screen in a big window, while the app runs as well")
    parser.add_argument("--preview", action="store_true",
                        help="show the screen in a window, with keys as buttons; works without the speaker")
    parser.add_argument("--buttons", action="store_true",
                        help="test the buttons: says for every press how good the contact was")
    parser.add_argument("--standby", metavar="FILE",
                        help="save the speaker's standby picture (main/assets/standby.pic) and quit")
    options = parser.parse_args()

    set_up_logging("mirror" if options.mirror else "app")
    if options.standby:
        from .app import standby_picture
        Path(options.standby).write_bytes(standby_picture())
        return 0
    if options.mirror:
        from .mirror import Mirror
        stay_punctual()
        Mirror().run()
        return 0
    if not only_one():
        log.warning("Squatify is already running. To quit it, press Ctrl+C in its window, or end "
                    "Python in the Task Manager")
        return 1
    if options.buttons:
        from .buttons import test
        test(cfg.load()["serial_port"])
        return 0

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
