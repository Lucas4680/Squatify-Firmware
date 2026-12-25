"""Cover pictures: downloaded in the background, kept on disk."""

import hashlib
import io
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from PIL import Image

from .config import DATA_DIR

log = logging.getLogger("art")

FOLDER = DATA_DIR / "covers"
KEEP_FILES = 600


class Covers:
    def __init__(self):
        self._pictures = {}         # url: PIL picture, or None while on the way
        self._retry_at = {}
        self._pool = ThreadPoolExecutor(4, "covers")
        self._lock = threading.Lock()
        self._session = requests.Session()
        FOLDER.mkdir(parents=True, exist_ok=True)
        self._pool.submit(self._tidy)

    def get(self, url):
        """The picture, or None if it is not here yet."""
        if not url:
            return None
        with self._lock:
            if url in self._pictures:
                return self._pictures[url]
            if time.perf_counter() < self._retry_at.get(url, 0):
                return None
            if len(self._pictures) > 300:
                self._pictures = {u: p for u, p in list(self._pictures.items())[-150:]}
            self._pictures[url] = None
        self._pool.submit(self._load, url)
        return None

    def _load(self, url):
        file = FOLDER / (hashlib.sha1(url.encode()).hexdigest() + ".img")
        try:
            if file.exists():
                data = file.read_bytes()
                file.touch()
            else:
                answer = self._session.get(url, timeout=10)
                answer.raise_for_status()
                data = answer.content
            image = Image.open(io.BytesIO(data))
            image.load()
            if not file.exists():
                temp = file.with_suffix(f".{threading.get_ident()}")
                temp.write_bytes(data)
                temp.replace(file)
            image.thumbnail((640, 640))
            with self._lock:
                self._pictures[url] = image.convert("RGB")
        except (requests.exceptions.RequestException, OSError, ValueError) as err:
            log.info("A cover did not load (%s)", type(err).__name__)
            try:
                file.unlink(missing_ok=True)        # in case it was damaged
            except OSError:
                pass
            with self._lock:
                self._pictures.pop(url, None)
                self._retry_at[url] = time.perf_counter() + 15

    @staticmethod
    def _tidy():
        files = sorted(FOLDER.glob("*"), key=lambda f: -f.stat().st_mtime)
        for old in files[KEEP_FILES:]:
            try:
                old.unlink()
            except OSError:
                pass
