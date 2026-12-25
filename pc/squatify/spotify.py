"""Spotify's Web API: what plays, the library, shuffle, loop and likes.

All requests are made one after another in a thread of their own, so the
picture never waits for the internet. Spotify limits how much an app may ask
(and since December 2026 personal apps have a quota on top), so this asks at
the right moments instead of all the time: right after something changed, and
otherwise only now and then.
"""

import logging
import os
import queue
import socket
import threading
import time
from dataclasses import dataclass, replace

import requests
import spotipy
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOauthError, SpotifyPKCE

from . import config as cfg

log = logging.getLogger("spotify")
# At its debug level this library would write the access token to the log.
logging.getLogger("spotipy").setLevel(logging.CRITICAL)

SCOPES = " ".join((
    "user-read-playback-state", "user-modify-playback-state", "user-read-currently-playing",
    "playlist-read-private", "playlist-read-collaborative", "user-follow-read",
    "user-read-recently-played", "user-library-read", "user-library-modify",
))

WAKE = "wake"               # in the job queue: look at the clock again

NEXT_REPEAT = {"off": "context", "context": "track", "track": "off"}


@dataclass(frozen=True)
class Player:
    """The answer to "what is playing?"."""

    uri: str = ""
    kind: str = ""              # track or episode
    title: str = ""
    artist: str = ""
    art_url: str = ""
    duration: float = 0.0
    position: float = 0.0
    at: float = 0.0
    playing: bool = False
    shuffle: bool = False
    repeat: str = "off"
    device_id: str = ""
    device: str = ""
    context: str = ""

    def progress(self):
        if self.duration <= 0:
            return None
        moved = time.perf_counter() - self.at if self.playing else 0
        return max(0.0, min(1.0, (self.position + moved) / self.duration))


@dataclass
class Item:
    """A playlist or an artist in the picker."""

    uri: str
    name: str
    subtitle: str
    kind: str                   # playlist or artist
    art_url: str
    shown_for: float = 0.0      # seconds it has been selected


@dataclass(frozen=True)
class Job:
    """A request whose result is already on the screen, and how to take that
    back if Spotify refuses."""

    run: object
    undo: object

    def __call__(self):
        self.run()


def pick_image(images, at_least=250):
    """The smallest picture that is large enough."""
    images = [i for i in images or [] if i and i.get("url")]
    if not images:
        return ""
    good = [i for i in images if (i.get("width") or 0) >= at_least]
    if good:
        return min(good, key=lambda i: i["width"])["url"]
    return max(images, key=lambda i: i.get("width") or 0)["url"]


def parse_player(data, now):
    """Spotify's answer to GET /me/player as a Player. None: nothing."""
    if not data:
        return None
    device = data.get("device") or {}
    item = data.get("item") or {}
    if item.get("type") == "episode":
        show = item.get("show") or {}
        artist = show.get("name") or ""
        images = item.get("images") or show.get("images")
    else:
        artist = ", ".join(a["name"] for a in item.get("artists") or [] if a.get("name"))
        images = (item.get("album") or {}).get("images")
    return Player(
        uri=item.get("uri") or "",
        kind=item.get("type") or "",
        title=item.get("name") or "",
        artist=artist,
        art_url=pick_image(images, 600),
        duration=(item.get("duration_ms") or 0) / 1000,
        position=(data.get("progress_ms") or 0) / 1000,
        at=now,
        playing=bool(data.get("is_playing")),
        shuffle=bool(data.get("shuffle_state")),
        repeat=data.get("repeat_state") or "off",
        device_id=device.get("id") or "",
        device=device.get("name") or "",
        context=(data.get("context") or {}).get("uri") or "",
    )


def weave(playlists, artists, recent):
    """Playlists and artists in turns, each most recently played first.

    recent: uri -> time. What was never played keeps Spotify's order.
    """
    def by_time(items):
        return sorted(items, key=lambda i: -recent.get(i.uri, 0))

    a, b = by_time(playlists), by_time(artists)
    # Whichever was played last starts.
    if b and (not a or recent.get(b[0].uri, 0) > recent.get(a[0].uri, 0)):
        a, b = b, a
    out = []
    for i in range(max(len(a), len(b))):
        out += a[i:i + 1] + b[i:i + 1]
    return out


class Spotify:
    LIBRARY_AGE = 20 * 60

    def __init__(self, config):
        self._config = config
        self.status = "starting"        # starting, no_client_id, sign_in, ok, offline
        self.player = None
        self.player_at = 0.0
        self.library = []
        self.library_loaded = False
        self.liked = {}                 # uri: True or False
        self.messages = queue.SimpleQueue()     # short texts for the screen
        self.changed = threading.Event()

        # Set by the app: does Windows already tell us what Spotify plays?
        self.local_title = None

        self._jobs = queue.Queue()
        self._api = None
        self._auth = None
        self._me = None
        self._blocked_until = 0.0
        self._polls = []                # moments at which to ask, besides the usual
        self._last_poll = -1e9
        self._library_at = -1e9
        self._idle_since = time.perf_counter()
        self._recent = {k: v for k, v in cfg.read_data("recent.json", {}).items()
                        if isinstance(v, (int, float))}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="spotify", daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._jobs.put(None)

    # ------------------------------------------------ what the app may ask for

    def look_soon(self, *delays):
        """Ask what is playing after so many seconds."""
        now = time.perf_counter()
        self._polls = sorted(set(self._polls) | {now + d for d in delays})[:6]
        self._jobs.put(WAKE)

    def refresh_library(self):
        if time.perf_counter() - self._library_at > 5 * 60 or not self.library_loaded:
            self._jobs.put(self._load_library)

    def play(self, item):
        self._recent[item.uri] = time.time()
        self._jobs.put(lambda: self._play(item))

    def transport(self, what):
        """next, previous or toggle, for when Spotify runs on another device."""
        def run():
            player = self.player
            if what == "toggle":
                if player and player.playing:
                    self._api.pause_playback()
                    self._change(playing=False, position=player.position, at=time.perf_counter())
                else:
                    self._on_a_device(lambda device: self._api.start_playback(device_id=device))
            elif what == "next":
                self._api.next_track()
            else:
                self._api.previous_track()
            self.look_soon(0.4, 1.5)
        self._jobs.put(run)

    def toggle_shuffle(self):
        if self.player is None:
            return None
        on = not self.player.shuffle
        self._change(shuffle=on)
        self._jobs.put(Job(lambda: self._api.shuffle(on), lambda: self._change(shuffle=not on)))
        self.look_soon(1.0)
        return on

    def next_repeat(self):
        if self.player is None:
            return None
        before = self.player.repeat
        mode = NEXT_REPEAT.get(before, "off")
        self._change(repeat=mode)
        self._jobs.put(Job(lambda: self._api.repeat(mode), lambda: self._change(repeat=before)))
        self.look_soon(1.0)
        return mode

    def toggle_like(self):
        player = self.player
        if player is None or player.kind != "track" or not player.uri.startswith("spotify:track:"):
            return None
        on = not self.liked.get(player.uri, False)
        self.liked[player.uri] = on
        call = "current_user_saved_tracks_add" if on else "current_user_saved_tracks_delete"
        uri = player.uri

        self._jobs.put(Job(lambda: getattr(self._api, call)([uri]),
                           lambda: self.liked.__setitem__(uri, not on)))
        return on

    def _change(self, **values):
        """Show the new state at once, without waiting for Spotify."""
        if self.player is not None:
            self.player = replace(self.player, **values)
            self.changed.set()

    # ------------------------------------------------------------- the thread

    def _run(self):
        while not self._stop.is_set():
            try:
                if self._api is None and not self._sign_in():
                    self._stop.wait(5)
                    continue
                self._attempt(self._me_id)
                self._attempt(self._look)
                self._attempt(self._load_library)
                while not self._stop.is_set() and self._api is not None:
                    self._one_round()
            except Exception:
                log.exception("Unexpected trouble, starting over")
                self._stop.wait(5)

    def _one_round(self):
        now = time.perf_counter()
        next_poll = max(self._last_poll + self._interval(), 0)
        if self._polls:
            next_poll = min(next_poll, self._polls[0])
        try:
            job = self._jobs.get(timeout=max(0.0, min(5.0, next_poll - now)))
        except queue.Empty:
            job = None
        if self._stop.is_set():
            return
        if job is not None and job is not WAKE:
            self._attempt(job)

        now = time.perf_counter()
        if now >= next_poll or (self._polls and now >= self._polls[0]):
            self._polls = [p for p in self._polls if p > now + 0.15]
            self._attempt(self._look)
        if now - self._library_at > self.LIBRARY_AGE:
            self._attempt(self._load_library)

    def _interval(self):
        """Seconds between two looks when nothing special happens."""
        playing = self.player is not None and self.player.playing
        if self.local_title:            # Windows reports every change anyway
            return 20 if playing else 45
        if playing:                     # look again when the song ends
            left = self.player.duration - self.player.position \
                - (time.perf_counter() - self.player.at)
            return max(1.0, min(4.0, left + 0.5))
        return 10 if time.perf_counter() - self._idle_since < 600 else 30

    def _attempt(self, job):
        """Run one job. If it fails, take back what the screen already shows."""
        if not self._try(job) and isinstance(job, Job):
            job.undo()
            self.changed.set()

    def _try(self, job):
        """Deals with everything that can go wrong online. True: it worked."""
        now = time.perf_counter()
        if now < self._blocked_until:
            if job not in (self._look, self._load_library, self._me_id):
                self.messages.put("Spotify needs a short break")
            self._last_poll = now
            return False
        try:
            job()
            self.status = "ok"
            return True
        except spotipy.SpotifyException as err:
            self._refused(err, job)
        except SpotifyOauthError as err:
            log.warning("Spotify sign-in is no longer valid: %s", err.error)
            self.status = "sign_in"
            self._api = None
        except (requests.exceptions.RequestException, OSError) as err:
            if self.status != "offline":
                log.warning("Spotify cannot be reached: %s", type(err).__name__)
            self.status = "offline"
            self._last_poll = now
            self._library_at = max(self._library_at, now - self.LIBRARY_AGE + 30)
        return False

    def _refused(self, err, job):
        now = time.perf_counter()
        self._last_poll = now
        text = (err.msg or "").split("\n")[-1].strip()
        if err.http_status == 429:
            try:
                wait = float(err.headers.get("Retry-After", 5))
            except (TypeError, ValueError):
                wait = 5.0
            self._blocked_until = now + max(1.0, wait) + 0.5
            quota = "QUOTA" in str(err.reason or "").upper()
            log.warning("Spotify asks to wait %.0f s (%s)", wait, "quota used up" if quota else "too many requests")
            if wait > 60:
                self.messages.put(f"Spotify limit reached, back in {wait / 60:.0f} min")
        elif err.http_status == 401:
            log.warning("Spotify: not signed in any more (%s)", text)
            self.status = "sign_in"
            self._api = None
        else:
            log.warning("Spotify refused: %s %s %s", err.http_status, err.reason, text)
            if job in (self._look, self._load_library, self._me_id):
                if job == self._load_library:       # do not try again at once
                    self._library_at = now - self.LIBRARY_AGE + 120
                return
            if err.http_status == 404 or err.reason == "NO_ACTIVE_DEVICE":
                self.messages.put("Spotify is not open on any device")
            elif err.reason == "PREMIUM_REQUIRED" or "premium" in text.lower():
                self.messages.put("This needs Spotify Premium")
            else:
                self.messages.put("Spotify cannot do that right now")
            self.look_soon(0.5)

    # -- signing in

    def _sign_in(self):
        client_id = self._config["spotify_client_id"].strip()
        if not client_id:
            self.status = "no_client_id"
            return False
        cfg.DATA_DIR.mkdir(parents=True, exist_ok=True)
        cache = CacheFileHandler(cache_path=str(cfg.DATA_DIR / "spotify-token.json"))
        auth = SpotifyPKCE(client_id=client_id, redirect_uri=self._config["spotify_redirect_uri"],
                           scope=SCOPES, cache_handler=cache, requests_timeout=10)
        try:
            valid = auth.validate_token(cache.get_cached_token()) is not None
        except SpotifyOauthError as err:
            log.info("The saved Spotify sign-in has ended (%s)", err.error)
            valid = False
        except requests.exceptions.RequestException as err:
            log.info("Spotify cannot be reached yet: %s", type(err).__name__)
            self.status = "offline"
            return False
        if not valid:
            self.status = "sign_in"
            self.changed.set()
            log.info("Opening the browser to sign in to Spotify")
            try:
                auth.get_access_token(check_cache=False)        # waits for the browser
            except (SpotifyOauthError, OSError, requests.exceptions.RequestException) as err:
                log.warning("Signing in to Spotify did not work: %s", err)
                self._stop.wait(300)
                return False
        # No automatic repeats: they would hide how long Spotify wants us to
        # wait, and block this thread meanwhile.
        self._auth = auth
        self._api = spotipy.Spotify(auth_manager=auth, retries=0, status_retries=0, requests_timeout=8)
        self.status = "ok"
        self.changed.set()
        log.info("Signed in to Spotify")
        return True

    def _me_id(self):
        if self._me is None:
            self._me = self._api.me()["id"]

    # -- what is playing

    def _look(self):
        start = time.perf_counter()
        data = self._api.current_playback(additional_types="episode")
        now = time.perf_counter()
        self._last_poll = now
        # The position was right about halfway through the request.
        player = parse_player(data, (start + now) / 2)
        if player and not player.title and self.player and player.playing:
            # Between two songs, or an ad: keep what is known.
            self._polls.append(now + 1.5)
            return
        old, self.player, self.player_at = self.player, player, now
        if player and player.playing:
            self._idle_since = now
        if player and player.context and (old is None or old.context != player.context):
            self._recent[player.context] = time.time()
            self._save_recent()
        if player and player.kind == "track" and player.uri.startswith("spotify:track:") \
                and player.uri not in self.liked:
            if len(self.liked) > 500:
                self.liked.clear()
            self.liked[player.uri] = bool(self._api.current_user_saved_tracks_contains([player.uri])[0])
        self.changed.set()

    # -- the library

    def _load_library(self):
        api, playlists, artists = self._api, [], []

        page = api.current_user_playlists(limit=50)
        for _ in range(3):
            for p in page.get("items") or []:
                if p and p.get("uri"):
                    owner = p.get("owner") or {}
                    mine = self._me is not None and owner.get("id") == self._me
                    playlists.append(Item(
                        uri=p["uri"], name=p.get("name") or "Playlist",
                        subtitle="Your playlist" if mine else owner.get("display_name") or "Playlist",
                        kind="playlist", art_url=pick_image(p.get("images"))))
            if not page.get("next"):
                break
            page = api.next(page)

        page = api.current_user_followed_artists(limit=50)["artists"]
        for _ in range(3):
            for a in page.get("items") or []:
                if a and a.get("uri"):
                    artists.append(Item(uri=a["uri"], name=a.get("name") or "Artist", subtitle="Artist",
                                        kind="artist", art_url=pick_image(a.get("images"))))
            after = (page.get("cursors") or {}).get("after")
            if not page.get("next") or not after:
                break
            page = api.current_user_followed_artists(limit=50, after=after)["artists"]

        self._learn_recent(api.current_user_recently_played(limit=50))
        library = weave(playlists, artists, self._recent)
        old = {i.uri: i for i in self.library}
        for item in library:
            if item.uri in old:
                item.shown_for = old[item.uri].shown_for
        self.library = library
        self.library_loaded = True
        self._library_at = time.perf_counter()
        self.changed.set()
        log.info("Library: %d playlists, %d artists", len(playlists), len(artists))

    def _learn_recent(self, history):
        from datetime import datetime

        for entry in history.get("items") or []:
            try:
                when = datetime.fromisoformat(entry["played_at"].replace("Z", "+00:00")).timestamp()
            except (KeyError, ValueError, AttributeError):
                continue
            uris = [(entry.get("context") or {}).get("uri")]
            uris += [a.get("uri") for a in (entry.get("track") or {}).get("artists") or []]
            for uri in uris:
                if uri:
                    self._recent[uri] = max(self._recent.get(uri, 0), when)
        self._save_recent()

    def _save_recent(self):
        newest = sorted(self._recent.items(), key=lambda kv: -kv[1])[:400]
        self._recent = dict(newest)
        cfg.write_data("recent.json", self._recent)

    # -- starting something

    def _play(self, item):
        self._on_a_device(lambda device: self._api.start_playback(device_id=device, context_uri=item.uri))
        self._save_recent()
        self.library = weave([i for i in self.library if i.kind == "playlist"],
                             [i for i in self.library if i.kind == "artist"], self._recent)
        self.look_soon(0.4, 1.2, 3.0)

    def _on_a_device(self, start):
        """Start playback where Spotify is active, else on this PC."""
        try:
            start(None)
            return
        except spotipy.SpotifyException as err:
            if err.http_status != 404:
                raise

        device = self._this_pc()
        if device is None:
            self.messages.put("Opening Spotify")
            try:
                os.startfile("spotify:")
            except OSError:
                self.messages.put("Spotify is not installed on this PC")
                return
            for _ in range(8):
                self._stop.wait(2.0)
                device = self._this_pc()
                if device or self._stop.is_set():
                    break
        if device is None:
            self.messages.put("Spotify is not open on any device")
            return
        start(device)

    def _this_pc(self):
        devices = [d for d in (self._api.devices() or {}).get("devices") or []
                   if d.get("id") and not d.get("is_restricted")]
        here = socket.gethostname().lower()
        for test in (lambda d: d.get("is_active"),
                     lambda d: d.get("type") == "Computer" and (d.get("name") or "").lower() == here,
                     lambda d: d.get("type") == "Computer"):
            for d in devices:
                if test(d):
                    return d["id"]
        return None
