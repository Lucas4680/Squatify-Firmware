"""How things move.

Everything that moves on the screen does so on a spring. A spring starts off
gently, never jumps, and can be sent somewhere else halfway without a jerk,
which is what makes a movement look natural when buttons are pressed quickly.
"""

import math


class Spring:
    """A value on its way to a target.

    response: roughly how long it takes, in seconds. bounce: 0 arrives without
    swinging past the target, 0.3 swings past it a little.
    """

    def __init__(self, value=0.0, response=0.35, bounce=0.0):
        self.value, self.speed, self.target = float(value), 0.0, float(value)
        self.response, self.bounce = response, bounce

    def jump(self, value):
        self.value = self.target = float(value)
        self.speed = 0.0

    def to(self, target, dt):
        self.target = target
        x, v = self.value - target, self.speed
        if x == 0.0 and v == 0.0:
            return self.value
        w, z = 2 * math.pi / self.response, 1 - self.bounce
        # The exact solution, so that the length of a step does not matter.
        fade = math.exp(-z * w * dt)
        if z >= 1:
            b = v + w * x
            x, v = (x + b * dt) * fade, (v - w * b * dt) * fade
        else:
            wd = w * math.sqrt(1 - z * z)
            c, s = math.cos(wd * dt), math.sin(wd * dt)
            k = (v + z * w * x) / wd
            now = (x * c + k * s) * fade
            v = (k * c - x * s) * wd * fade - z * w * now
            x = now
        if abs(x) < 5e-4 and abs(v) < 5e-3:
            x = v = 0.0
        self.value, self.speed = target + x, v
        return self.value


class Follower:
    """Follows a value that jumps around: quickly on the way up, slowly on
    the way down. Works with numbers and with arrays."""

    def __init__(self, value, rise, fall):
        self.value, self.rise, self.fall = value, rise, fall

    def to(self, target, dt):
        up, down = 1 - math.exp(-dt / self.rise), 1 - math.exp(-dt / self.fall)
        rising = target > self.value
        # True and False count as 1 and 0.
        self.value = self.value + (target - self.value) * (rising * up + (1 - rising) * down)
        return self.value


def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def mix(a, b, t):
    return a + (b - a) * t


def smooth(a, b, x):
    """0 below a, 1 above b, and a soft curve in between."""
    x = clamp((x - a) / (b - a))
    return x * x * (3 - 2 * x)


def stagger(progress, index, count, overlap=0.6):
    """Lets the parts of something move one after the other. progress goes from
    0 to 1 for the whole, the result does so for part number index."""
    if count <= 1:
        return clamp(progress)
    step = (1 - overlap) / (count - 1)
    return clamp((progress - index * step) / overlap)
