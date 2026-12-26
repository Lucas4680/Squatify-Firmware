"""Settings and file locations.

pc/config.json holds what you may want to change by hand (start from
config.example.json). What the speaker's own menu changes, such as the
brightness, is remembered separately in the data folder.
"""

import json
import logging
import os
from pathlib import Path

log = logging.getLogger("config")

PC_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = PC_DIR / "config.json"
ASSETS = Path(__file__).resolve().parent / "assets"

DATA_DIR = Path(
    os.environ.get("SQUATIFY_DATA")
    or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Squatify"
)

DEFAULTS = {
    # From the Spotify developer dashboard. The client secret is not needed.
    "spotify_client_id": "",
    "spotify_redirect_uri": "http://127.0.0.1:8888/callback",

    # Leave empty to find the speaker by its USB ID. Otherwise part of the
    # name Windows shows for the speaker, or "default".
    "sound_device": "",
    # Leave empty to find the port by its USB ID, or for example "COM7".
    "serial_port": "",

    # Corrections, should a screen show things in another way.
    "turn_screen": False,           # by 180 degrees
    "invert_colours": False,
    "swap_red_blue": False,
    # Run the screen at full speed even if the speaker cannot test it.
    "fast_screen": False,

    # Also show what a browser or another player plays while Spotify is not.
    "show_other_players": True,

    # Quick flashing on a big drop, about 12 times per second. It can trigger
    # seizures in people with photosensitive epilepsy: switch it off if one of
    # them could see the screen.
    "strobe": True,

    # Volume change for one click of the knob, in percent.
    "volume_step": 2,

    # Delays the picture, in milliseconds, if it runs ahead of the sound.
    "picture_delay_ms": 0,
}

# These corrected an earlier firmware, and would now do harm.
OUTDATED = {"screen_flip", "screen_invert", "screen_swap_red_blue"}

# record: 0 shows the ring, 1 the record. ultra: what a big drop looks like, 0
# the mega drop, 1 the ultra drop.
STATE_DEFAULTS = {"brightness": 80, "visuals": 100, "light": 60, "record": 0, "ultra": 1}


def _read_json(path, fallback):
    try:
        # utf-8-sig: Windows PowerShell and Notepad may put a BOM in front.
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, type(fallback)) else fallback
    except FileNotFoundError:
        return fallback
    except (OSError, ValueError) as err:
        log.error("Could not read %s: %s", path, err)
        return fallback


def write_json(path, data):
    """Write through a second file, so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".new")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def load():
    config = dict(DEFAULTS)
    given = _read_json(CONFIG_FILE, {})
    for key, value in given.items():
        if key in OUTDATED:
            log.debug("config.json: '%s' is no longer needed", key)
        elif key not in DEFAULTS:
            log.warning("config.json: '%s' is not a setting", key)
        elif isinstance(value, bool) != isinstance(DEFAULTS[key], bool):
            log.warning("config.json: '%s' has the wrong kind of value", key)
        else:
            config[key] = value
    return config


class State:
    """The values the speaker's settings menu changes."""

    def __init__(self):
        self._file = DATA_DIR / "state.json"
        self.values = dict(STATE_DEFAULTS)
        for key, value in _read_json(self._file, {}).items():
            if key in self.values and isinstance(value, (int, float)):
                self.values[key] = int(value)

    def __getitem__(self, key):
        return self.values[key]

    def __setitem__(self, key, value):
        self.values[key] = value

    def save(self):
        try:
            write_json(self._file, self.values)
        except OSError as err:
            log.error("Could not save the settings: %s", err)


def read_data(name, fallback):
    return _read_json(DATA_DIR / name, fallback)


def write_data(name, data):
    try:
        write_json(DATA_DIR / name, data)
    except OSError as err:
        log.error("Could not save %s: %s", name, err)
