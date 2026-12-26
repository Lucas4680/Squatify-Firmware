"""Puts together what Windows and Spotify each know about the music."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Now:
    title: str = ""
    artist: str = ""
    playing: bool = False
    progress: object = None     # 0 to 1, or None
    source: str = ""            # "windows", "spotify" or "" for nothing
    app: str = ""               # which Windows player
    is_spotify: bool = False
    art_url: str = ""
    art: object = None          # picture that came from Windows
    art_id: int = 0
    in_step: bool = False       # Spotify's service agrees on the song
    length: float = 0.0         # of the song in seconds, 0 if not known

    @property
    def song(self):
        return (self.title, self.artist)

    @property
    def seconds(self):
        """How far into the song it is, or None."""
        return self.progress * self.length if self.progress is not None and self.length > 0 else None


def same_title(a, b):
    a, b = a.casefold().strip(), b.casefold().strip()
    return bool(a) and bool(b) and (a == b or a.startswith(b) or b.startswith(a))


_EXTRAS = re.compile(
    r"""\s*(?:
        [(\[](?:feat\.?|ft\.?|featuring|with)\s[^)\]]*[)\]]
      | [(\[][^)\]]*\bremaster(?:ed)?\b[^)\]]*[)\]]
      | \s-\s[^-]*\bremaster(?:ed)?\b.*$
      | \s-\s(?:single|album|radio)\s(?:version|edit)$
    )""", re.IGNORECASE | re.VERBOSE)


def tidy(title):
    """Leave out what only takes space: "(feat. ...)", "- 2011 Remaster"."""
    return _EXTRAS.sub("", title).strip() or title


def combine(windows, player):
    """windows: nowplaying.Local or None. player: spotify.Player or None."""
    from_windows = from_spotify = None

    if windows is not None:
        match = windows.spotify and player is not None and same_title(windows.title, player.title)
        from_windows = Now(
            title=windows.title, artist=windows.artist, playing=windows.playing,
            progress=windows.progress(), source="windows", app=windows.app,
            is_spotify=windows.spotify, art_url=player.art_url if match else "",
            art=windows.art, art_id=windows.art_id, in_step=match, length=windows.duration)
    if player is not None and player.title:
        from_spotify = Now(
            title=player.title, artist=player.artist, playing=player.playing,
            progress=player.progress(), source="spotify", is_spotify=True,
            art_url=player.art_url, in_step=True, length=player.duration)

    # Whoever plays is shown. Spotify on this PC comes first, then Spotify on
    # a phone or elsewhere, then other players.
    if from_windows and from_windows.playing and from_windows.is_spotify:
        return from_windows
    if from_spotify and from_spotify.playing and not (from_windows and from_windows.in_step):
        return from_spotify
    return from_windows or from_spotify or Now()
