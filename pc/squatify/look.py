"""Picks the colours of the visualizer from the cover art.

The design came with hand-picked colours for two albums. This makes the same
kind of set for any cover: six steps from bright to deep that drift towards
purple, a contrasting accent, and matching glow and shadow tones.

The work is done in OKLCH, where equal steps look equal: L is lightness, C is
how colourful it is, H is the hue in degrees.
"""

from dataclasses import dataclass

import numpy as np


@dataclass
class Look:
    layers: np.ndarray      # 6 x 3, 0 to 1, from the ring outwards
    hot: np.ndarray         # nearly white, for the ring itself
    accent: np.ndarray      # snares and some of the sparks
    split: np.ndarray       # second ghost of the title on a drop
    tint: np.ndarray        # colour of the light rays
    decay: np.ndarray       # how fast red, green and blue glow fade
    base: np.ndarray        # darkest shade of the backdrop
    adj: np.ndarray         # brightness and saturation of the backdrop
    artist: np.ndarray      # the artist's name


# ------------------------------------------------------------------- colours

_TO_LMS = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                    [0.2119034982, 0.6806995451, 0.1073969566],
                    [0.0883024619, 0.2817188376, 0.6299787005]])
_TO_LAB = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                    [1.9779984951, -2.4285922050, 0.4505937099],
                    [0.0259040371, 0.7827717662, -0.8086757660]])
_FROM_LMS = np.linalg.inv(_TO_LMS)
_FROM_LAB = np.linalg.inv(_TO_LAB)


def rgb_to_lab(rgb):
    rgb = np.asarray(rgb, float)
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return np.cbrt(linear @ _TO_LMS.T) @ _TO_LAB.T


def _lch_to_linear(l, c, h):
    a = np.radians(h)
    lab = np.array([l, c * np.cos(a), c * np.sin(a)])
    return _FROM_LMS @ (_FROM_LAB @ lab) ** 3


def lch(l, c, h):
    """OKLCH to RGB. Colours a screen cannot show get less colourful."""
    low, high = 0.0, c
    linear = _lch_to_linear(l, c, h)
    if linear.min() < -1e-4 or linear.max() > 1.0001:
        for _ in range(12):
            middle = (low + high) / 2
            linear = _lch_to_linear(l, middle, h)
            if linear.min() < -1e-4 or linear.max() > 1.0001:
                high = middle
            else:
                low = middle
        linear = _lch_to_linear(l, low, h)
    linear = np.clip(linear, 0, 1)
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)


def _turn(a, b):
    """Shortest way from hue a to hue b, -180 to 180."""
    return (b - a + 180) % 360 - 180


# ---------------------------------------------------------------- from a cover

def _hues(pixels):
    """How much of the cover has which hue, in 72 steps of 5 degrees."""
    lab = rgb_to_lab(pixels)
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    hue = np.degrees(np.arctan2(lab[:, 2], lab[:, 1])) % 360
    weight = np.maximum(0, chroma - 0.035) ** 1.3 * np.clip((lab[:, 0] - 0.15) * 3, 0, 1)
    counts = np.bincount((hue / 5).astype(int) % 72, weight, 72)
    kernel = np.exp(-0.5 * (np.arange(-6, 7) / 2.2) ** 2)
    padded = np.concatenate([counts[-6:], counts, counts[:6]])
    return np.convolve(padded, kernel / kernel.sum(), "valid"), lab, chroma


def from_cover(image):
    """image: a PIL picture."""
    small = np.asarray(image.convert("RGB").resize((72, 72)), float).reshape(-1, 3) / 255
    hues, lab, chroma = _hues(small)
    colourful = float(np.mean(np.maximum(0, chroma - 0.035)))
    light = float(lab[:, 0].mean())

    if colourful < 0.0035:
        return _grey(light)

    main = int(np.argmax(hues)) * 5 + 2.5

    # A second colour that is clearly different makes the best accent.
    away = np.abs([_turn(main, i * 5 + 2.5) for i in range(72)])
    others = np.where(away > 65, hues, 0)
    if others.max() > 0.10 * hues.max():
        second = int(np.argmax(others)) * 5 + 2.5
    else:
        second = main + 165
    strength = min(1.0, 0.62 + 9 * colourful)
    return build(main, second, strength, light)


def build(main, second, strength=1.0, light=0.5):
    # Two hues before the main one and two after it, on the way to purple
    # (305 degrees) the short way round, like the light of a cooling flame.
    way = _turn(main, 305)
    if abs(way) < 25:
        way = 60 if way >= 0 else -60
    direction = np.sign(way)
    reach = min(abs(way), 125)
    start = main - direction * 26
    steps = np.array([0.0, 26.0, 26 + 0.10 * reach, 26 + 0.24 * reach, 26 + 0.62 * reach, 26 + reach])
    lights = (0.91, 0.80, 0.70, 0.62, 0.52, 0.42)
    chromas = (0.13, 0.17, 0.21, 0.24, 0.22, 0.17)
    layers = np.array([lch(l, c * strength, start + direction * s)
                       for l, c, s in zip(lights, chromas, steps)])

    tint = lch(0.76, 0.20 * strength, start + direction * steps[2])
    tint = tint / tint.max()
    base = lch(0.165, 0.012, main)
    # The colours that make up the tint glow longest.
    decay = 0.918 + 0.054 * (tint - tint.min()) / max(1e-6, tint.max() - tint.min())
    return Look(
        layers=layers,
        hot=lch(0.98, 0.022, start),
        accent=lch(0.82, 0.19 * max(strength, 0.8), second),
        split=lch(0.80, 0.14, second),
        tint=tint,
        decay=decay,
        base=base,
        # Bright covers are dimmed more, so the text stays readable.
        adj=np.array([np.clip(1.02 - 0.85 * light, 0.38, 0.85), 0.95]),
        artist=lch(0.80, 0.012, main),
    )


def _grey(light):
    """For black and white covers: silver, with a cool blue accent."""
    layers = np.array([lch(l, c, 262) for l, c in
                       ((0.95, 0.008), (0.86, 0.014), (0.74, 0.022), (0.62, 0.032), (0.48, 0.045), (0.34, 0.055))])
    look = build(262, 235, 0.35, light)
    look.layers = layers
    look.tint = np.array([0.82, 0.90, 1.0])
    look.decay = np.array([0.950, 0.955, 0.962])
    look.accent = lch(0.82, 0.12, 235)
    return look


def idle():
    """Nothing is playing."""
    look = _grey(0.35)
    look.layers = np.array([lch(l, 0.006, 262) for l in (0.80, 0.68, 0.57, 0.46, 0.36, 0.27)])
    look.hot = lch(0.90, 0.004, 262)
    return look


def blend(a, b, t):
    """From one song's colours to the next, t from 0 to 1. The new colours
    spread outwards from the ring, layer by layer."""
    if t >= 1:
        return b

    def soft(x):
        x = np.clip(x, 0, 1)
        return x * x * (3 - 2 * x)

    whole = {k: getattr(a, k) + (getattr(b, k) - getattr(a, k)) * soft(t) for k in Look.__dataclass_fields__}
    each = soft((t - np.arange(6) * 0.11) / 0.45)[:, None]
    whole["layers"] = a.layers + (b.layers - a.layers) * each
    whole["hot"] = a.hot + (b.hot - a.hot) * soft(t / 0.35)
    return Look(**whole)
