"""The graphics card, and the picture that it draws for the speaker."""

import ctypes

import moderngl
import numpy as np

from . import shaders

W, H = 320, 240                             # the speaker's screen


class Program:
    """A shader with its settings. Graphics drivers drop settings that make no
    difference, so unknown names are ignored."""

    def __init__(self, gl, vertex, fragment):
        self.program = gl.program(vertex_shader=vertex, fragment_shader=fragment)
        self.names = set(self.program)

    def set(self, **values):
        for name, value in values.items():
            if name in self.names:
                self.program[name] = value


class Gpu:
    def __init__(self):
        self.gl = gl = moderngl.create_standalone_context(require=330)
        self.name = gl.info["GL_RENDERER"]
        gl.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        self._quad = gl.buffer(np.array([-1, -1, 3, -1, -1, 3], "f4").tobytes())

        self.out = gl.framebuffer(self.texture((W, H)))     # the finished picture, top line first
        self._copy = gl.buffer(reserve=W * H * 4, dynamic=True)
        self._pixels = np.zeros((H, W, 4), np.uint8)
        try:
            self._start_now = ctypes.WinDLL("opengl32").glFlush
        except (AttributeError, OSError):
            self._start_now = lambda: None

    def full_screen(self, fragment):
        """A shader that fills a whole picture, and what to call to run it."""
        p = Program(self.gl, shaders.QUAD_VS, fragment)
        return p, self.gl.vertex_array(p.program, [(self._quad, "2f", "a")])

    def texture(self, size, dtype="f1", mips=False):
        t = self.gl.texture(size, 4, dtype=dtype)
        t.repeat_x = t.repeat_y = False
        t.filter = (moderngl.LINEAR_MIPMAP_LINEAR if mips else moderngl.LINEAR, moderngl.LINEAR)
        if mips:
            t.build_mipmaps()
        return t

    def table(self, size, components=4, between=False):
        """Numbers for a shader. between: may it ask for values in between?"""
        t = self.gl.texture(size, components, dtype="f4")
        t.repeat_x = t.repeat_y = False
        kind = moderngl.LINEAR if between else moderngl.NEAREST
        t.filter = kind, kind
        return t

    def start(self):
        """Everything is said: have the card draw it and copy the result
        back. Something else can be done in the meantime."""
        self.out.read_into(self._copy, components=4)
        self._start_now()

    def fetch(self):
        """The finished picture: 240 x 320 RGBA pixels."""
        self._copy.read_into(self._pixels)
        return self._pixels
