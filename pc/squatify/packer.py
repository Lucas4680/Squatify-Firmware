"""Turns finished pictures into JPEG data for the speaker.

The panel in the speaker is mounted sideways, and it can only show moving
things without tearing them when it gets its lines in its own order. So the
picture is turned here, and cut into two parts that the two processor cores of
the ESP32 unpack at the same time. See main/pc_link.h.
"""

import io

import numpy as np
from PIL import Image

LEFT_WIDTH = 128            # of 240, as the panel sees it

# The quality of all pictures. It only moves when it has to, one step at a
# time: each change alters every pixel a little, which shows as flickering in
# areas that should be still.
STEPS = (30, 40, 50, 58, 65, 71, 76, 80, 84, 87, 90, 92, 94)


def jpeg(image, quality):
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality, subsampling=2)
    return out.getvalue()


def split(data):
    """The part of a JPEG file before its pixels, which is the same for all
    pictures of the same size and quality, and the rest."""
    at = 2
    while True:
        marker, length = data[at + 1], int.from_bytes(data[at + 2:at + 4], "big")
        at += 2 + length
        if marker == 0xDA:
            return data[:at], data[at:]


def turned(pixels, half_turn=False):
    """The picture as the panel sees it: 240 wide and 320 high."""
    return np.rot90(pixels, 3 if half_turn else 1)


def jpeg_parts(pixels, quality, half_turn=False):
    """The two parts of a picture as JPEG files."""
    image = turned(pixels[..., :3], half_turn)
    return [jpeg(Image.fromarray(np.ascontiguousarray(part)), quality)
            for part in (image[:, :LEFT_WIDTH], image[:, LEFT_WIDTH:])]


class Packer:
    def __init__(self):
        self.step = STEPS.index(80)
        self.low_for = 0            # pictures in a row that were small
        self.headers = None         # what the speaker has now
        self.number = 0

    @property
    def quality(self):
        return STEPS[self.step]

    def forget(self):
        """The speaker may have lost the headers: send them again."""
        self.headers = None

    def pack(self, pixels, aim, limit, two_parts=True, half_turn=False):
        """Returns the headers message if there is a new one, or None, and the
        picture message. Both without their message head. A good size is a bit
        below aim, and limit is never exceeded."""
        while True:
            if two_parts:
                parts = [split(data) for data in jpeg_parts(pixels, self.quality, half_turn)]
                size = sum(len(data) for _, data in parts)
                whole = size + sum(len(header) for header, _ in parts)
            else:
                data = jpeg(Image.fromarray(pixels[..., :3]), self.quality)
                size = whole = len(data)
            if whole <= limit or self.step == 0:
                break
            self.step = max(0, self.step - 2)

        self._adjust(size, aim)
        if not two_parts:
            return None, data

        (left_header, left), (right_header, right) = parts
        new = None
        if self.headers != (left_header, right_header):
            self.headers = (left_header, right_header)
            self.number = (self.number + 1) & 0xFF
            new = self._prefix(left_header) + left_header + right_header
        return new, self._prefix(left) + left + right

    def _prefix(self, left):
        return bytes([self.number, 0]) + len(left).to_bytes(2, "little")

    def _adjust(self, size, aim):
        if size > aim:
            self.step = max(0, self.step - 1)
            self.low_for = 0
        elif size < 0.72 * aim:
            # Better again, but only after two seconds without a need for
            # less.
            self.low_for += 1
            if self.low_for > 100 and self.step < len(STEPS) - 1:
                self.step += 1
                self.low_for = 0
        else:
            self.low_for = 0
