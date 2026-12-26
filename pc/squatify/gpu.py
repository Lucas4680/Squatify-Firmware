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


class Compute(Program):
    """A shader that calculates instead of drawing."""

    def __init__(self, gl, source):
        self.program = gl.compute_shader(source)
        self.names = set(self.program)

    def run(self, x, y=1, z=1, **values):
        self.set(**values)
        self.program.run(x, y, z)


class Waiter:
    """Waits until the graphics card has done everything it was told.

    The usual way to wait stops every other part of this program as well,
    which would hold up the sound and the USB connection. This one does not.
    """

    def __init__(self):
        self.fence = None
        try:
            gl = ctypes.WinDLL("opengl32")
            gl.wglGetProcAddress.restype = ctypes.c_void_p
            gl.wglGetProcAddress.argtypes = (ctypes.c_char_p,)

            def find(name, result, *arguments):
                return ctypes.WINFUNCTYPE(result, *arguments)(gl.wglGetProcAddress(name))

            self._flush = gl.glFlush
            self._set = find(b"glFenceSync", ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint)
            self._wait = find(b"glClientWaitSync", ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint64)
            self._delete = find(b"glDeleteSync", None, ctypes.c_void_p)
            self.works = True
        except (AttributeError, OSError, ValueError):
            self.works = False

    def start(self):
        if self.works:
            self.finish()
            self.fence = self._set(0x9117, 0)       # GL_SYNC_GPU_COMMANDS_COMPLETE
            self._flush()

    def finish(self):
        if self.works and self.fence:
            for _ in range(200):                    # never forever
                if self._wait(self.fence, 1, 5_000_000) != 0x911B:      # GL_TIMEOUT_EXPIRED
                    break
            self._delete(self.fence)
            self.fence = None


class Gpu:
    def __init__(self):
        try:
            self.gl = gl = moderngl.create_standalone_context(require=430)
        except Exception:                   # an old card: enough for everything but the ultra drop
            self.gl = gl = moderngl.create_standalone_context(require=330)
        self.modern = gl.version_code >= 430
        self.name = gl.info["GL_RENDERER"]
        gl.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        self._corners = gl.buffer(np.array([-1, -1, 3, -1, -1, 3], "f4").tobytes())

        self.out = gl.framebuffer(self.texture((W, H)))     # the finished picture, top line first
        self._copy = gl.buffer(reserve=W * H * 4, dynamic=True)
        self._pixels = np.zeros((H, W, 4), np.uint8)
        self._waiter = Waiter()

    def quad(self, vertex, fragment):
        """A shader that fills a whole picture, and what to call to run it."""
        p = Program(self.gl, vertex, fragment)
        return p, self.gl.vertex_array(p.program, [(self._corners, "2f", "a")])

    def full_screen(self, fragment):
        return self.quad(shaders.QUAD_VS, fragment)

    def texture(self, size, dtype="f1", mips=False, components=4):
        t = self.gl.texture(size, components, dtype=dtype)
        t.repeat_x = t.repeat_y = False
        t.filter = (moderngl.LINEAR_MIPMAP_LINEAR if mips else moderngl.LINEAR, moderngl.LINEAR)
        if mips:
            t.build_mipmaps()
        return t

    def target(self, size, dtype="f1", mips=False, depth=False):
        """A picture to draw into. Returns the texture and the framebuffer."""
        t = self.texture(size, dtype, mips)
        return t, self.gl.framebuffer(t, self.gl.depth_renderbuffer(size) if depth else None)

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
        self._waiter.start()

    def fetch(self):
        """The finished picture: 240 x 320 RGBA pixels."""
        self._waiter.finish()
        self._copy.read_into(self._pixels)
        return self._pixels
