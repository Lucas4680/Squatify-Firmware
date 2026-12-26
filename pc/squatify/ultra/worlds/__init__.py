"""The places the ultra drop can take you to."""

from .cathedral import Cathedral
from .city import City
from .crew import Crew
from .deep import Deep
from .diamond import Diamond
from .ferro import Ferro
from .fractal import Fractal
from .home import Home
from .mainstage import Mainstage
from .mirrors import Mirrors
from .paint import Paint
from .pool import Pool
from .record import Record
from .sea import Sea
from .singularity import Singularity
from .smoke import Smoke
from .swarm import Swarm
from .tunnel import Tunnel
from .wall import Wall

WORLDS = [Singularity, Tunnel, Ferro, Sea, Diamond, Swarm, Fractal, Cathedral, Mainstage,
          Mirrors, City, Crew, Deep, Smoke, Record, Pool, Paint, Wall]
HOME = Home                     # the way back to the normal picture
