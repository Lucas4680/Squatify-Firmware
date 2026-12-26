"""What every world of the ultra drop has in common."""

from ..film import Film, Hits
from ..stage import Camera, Scene, Stage

__all__ = ["Camera", "Film", "Hits", "Scene", "Stage", "World"]


class World:
    """One place the drop can take you to.

    A new object is made once, when the app starts (the shaders are made
    there). begin() is called every time the world comes on, then for every
    picture camera() and draw().
    """

    name = ""
    # How well it goes with a kind of music: names from Kind in kind.py, each
    # -1 (rather not) to 1 (made for it).
    suits = {}
    sort = ""               # "object", "flight", "place" or "party": two of a sort do not follow each other
    daylight = False        # nor do two bright ones
    shots = 3               # different camera positions
    bars = 1                # after so many bars the camera position changes
    instant = True          # looks good from its very first picture, so it can come on for a single beat
    late = False            # not at the beginning of a drop, as it needs to have seen something
    goes_on = False         # begins with the last picture of the world before, which is in self.before
    needs_screen = False    # has the normal picture in tScreen, drawn as usual
    brightest = 40.0        # the most light a single ray may bring, against stray bright dots
    shutter = 0.5           # part of the time between two pictures that the shutter is open
    film = Film()
    over = None             # a texture with finished colours that goes on top, if it has one

    # Camera positions in the order they come. One of these is chosen.
    orders = ((0, 1, 2, 3),)

    def __init__(self, stage):
        self.stage = stage

    def position(self, s):
        """The number of the camera position for this moment."""
        order = self.orders[int(s.seed[1] * len(self.orders) * 0.999)]
        return order[s.shot % len(order)]

    def begin(self, scene):
        """It comes on. scene.seed is different every time."""

    def camera(self, s):
        """Where the camera is at the moment s. Called more than once per
        picture, so it must only depend on s."""
        return Camera()

    def draw(self, s):
        """Puts the light of the world into stage.target."""

    def hits(self, s, hits):
        """May change what the music does to the camera."""
        return hits
