"""PC side of the Squatify speaker: draws the screen and talks to Spotify."""

import os

__version__ = "1.2"

# The sums here are small. More threads would only take memory.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
