"""Which world comes when: the running order of one drop."""

from dataclasses import dataclass

import numpy as np

# How many beats each act has, for drops of 16 to 64 beats. The first
# ones take their time, the last ones are for hard music. All of them get
# faster and faster towards the end.
QUICK = 4, 1, 1, 1, 1
ORDERS = {16: ((8, *QUICK), (4, 4, *QUICK), (4, 4, *QUICK)),
          32: ((16, 8, *QUICK), (8, 16, *QUICK), (8, 8, 8, *QUICK)),
          48: ((16, 16, 8, *QUICK), (16, 8, 8, 8, *QUICK), (8, 8, 8, 16, *QUICK)),
          64: ((16, 16, 16, 8, *QUICK), (16, 8, 8, 16, 8, *QUICK), (8, 8, 16, 8, 8, 8, *QUICK))}
COME_ON = "shatter", "whip", "zoom", "flash"


@dataclass
class Act:
    world: object
    start: float                # in beats since the drop
    length: float
    how: str                    # how it comes on
    seed: tuple


class Planner:
    def __init__(self, seed=None):
        self.rnd = np.random.default_rng(seed)
        self.last = []          # names, the newest last
        self.first = []         # those the last drops began with
        self.ways = []

    def plan(self, worlds, kind, beats, home=None, home_beats=8):
        """kind: the Kind of the music. beats: how long the drop is
        going to be, about. Returns the acts, and when the show is over."""
        total = min(ORDERS, key=lambda n: abs(n - beats))
        acts, at, used = [], 0.0, []
        order = ORDERS[total][int(min(2.99, 1.5 * kind.hard + 1.5 * self.rnd.random()))]
        for i, length in enumerate(order):
            # Only before the quick ones there is something to look back at.
            late = at >= 8 and i == len(order) - len(QUICK) - 1
            world = self._choose(worlds, kind, used, length < 4, late)
            used.append(world)
            how = "burst" if not acts else "goes on" if world.goes_on else self._way(length)
            acts.append(self._act(world, at, length, how))
            at += length
        for world in used:
            if world.name not in self.last[-1:]:
                self.last.append(world.name)
        self.last = self.last[-2 * len(worlds):]
        self.first = [*self.first, used[0].name][-(len(worlds) // 2):]
        if home is not None:
            acts.append(self._act(home, at, home_beats, "goes on"))
            at += home_beats
        return acts, at

    def _act(self, world, at, length, how):
        return Act(world, at, length, how, tuple(self.rnd.random(4)))

    def _way(self, length):
        """Not the same one twice in a row."""
        if length < 4:
            return "flash"
        ways = [w for w in COME_ON if w not in self.ways[-2:]]
        way = ways[self.rnd.integers(len(ways))]
        self.ways.append(way)
        return way

    def _choose(self, worlds, kind, used, quick, late):
        # What goes well with the music comes more often, but everything comes.
        fits = [sum(v * getattr(kind, k) for k, v in world.suits.items()) for world in worlds]
        wide = max(max(fits) - min(fits), 0.5)
        best, found = -1e9, worlds[0]
        for world, fit in zip(worlds, fits):
            score = 0.32 * fit / wide + self.rnd.random()
            if quick and not world.instant or world.late and not late:
                score -= 9
            elif world.late:                    # it rarely gets the chance
                score += 0.4
            if used:                    # the next one should be a surprise
                score -= 0.6 * (world.sort == used[-1].sort) + 0.6 * (world.daylight and used[-1].daylight)
            elif world.name in self.first:
                score -= 2.5
            if world in used:
                score -= 3 + 2 * (used[-1] is world)
            elif world.name in self.last:
                # What was not there for the longest time comes first.
                score -= 2.5 * (self.last[::-1].index(world.name) < max(1, len(worlds) // 2))
            if score > best:
                best, found = score, world
        return found
