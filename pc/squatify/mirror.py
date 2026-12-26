"""A window that shows what is on the speaker's screen, as big as you like.

It is a program of its own, so it can neither slow the speaker down nor stop
it. The app puts every picture into memory that both can see. The ultra drop
puts its pictures there as well, in the full size it draws them.
"""

import ctypes
import logging
import threading
import time
import tkinter
from ctypes import wintypes
from multiprocessing import shared_memory

import moderngl
import numpy as np

from .gpu import H, W

log = logging.getLogger("mirror")
NAME = "SquatifyScreens"
MOST = 1280, 960                            # the largest picture there is
HEAD = 64
# The numbers at the beginning. The counters are odd while a picture is being
# written.
COUNT, SEEN, LARGE_COUNT, WIDTH, HEIGHT, LARGE = range(6)


def _shared():
    """The memory. Windows frees it once nobody uses it any more."""
    try:
        return shared_memory.SharedMemory(NAME, create=True, size=HEAD + (W * H + MOST[0] * MOST[1]) * 4)
    except FileExistsError:
        return shared_memory.SharedMemory(NAME)


class Shared:
    def __init__(self):
        self.memory = _shared()             # freed with this object
        self.numbers = np.ndarray(8, np.uint64, self.memory.buf)
        self.pixels = np.ndarray((H, W, 4), np.uint8, self.memory.buf, HEAD)
        self.large = np.ndarray(MOST[0] * MOST[1] * 4, np.uint8, self.memory.buf, HEAD + W * H * 4)

    def write(self, pixels, large=False):
        """large: does the large picture show the same?"""
        n = int(self.numbers[COUNT]) | 1
        self.numbers[COUNT] = n
        self.pixels[:] = pixels
        self.numbers[LARGE] = int(large)
        self.numbers[COUNT] = n + 1

    def write_large(self, size, read_into):
        """read_into: puts the pixels into the memory it is given, the lowest
        line first."""
        n = int(self.numbers[LARGE_COUNT]) | 1
        self.numbers[LARGE_COUNT] = n
        self.numbers[WIDTH:HEIGHT + 1] = size
        read_into(self.large)
        self.numbers[LARGE_COUNT] = n + 1

    def read(self, last):
        """(counter, size, picture, is it the large one?), or None if there is
        nothing new."""
        n = int(self.numbers[COUNT])
        if n == last or n & 1:
            return None
        if self.numbers[LARGE]:
            k = int(self.numbers[LARGE_COUNT])
            w, h = (int(x) for x in self.numbers[WIDTH:HEIGHT + 1])
            pixels = self.large[:w * h * 4].tobytes()
            if not k & 1 and int(self.numbers[LARGE_COUNT]) == k:
                return n, (w, h), pixels, True
        pixels = self.pixels.tobytes()
        return (n, (W, H), pixels, False) if int(self.numbers[COUNT]) == n else None

    def look(self):
        """Says that somebody is looking."""
        self.numbers[SEEN] = int(time.time() * 1000)

    @property
    def seen(self):
        """Has somebody looked just now?"""
        return abs(time.time() * 1000 - int(self.numbers[SEEN])) < 1000


VS = """#version 330
in vec2 a; out vec2 v; uniform float up;
void main() { v = vec2(a.x, a.y * up) * .5 + .5; gl_Position = vec4(a, 0., 1.); }
"""

# Enlarges with soft curves (Catmull-Rom), which stays much sharper than the
# usual blur and shows no steps.
FS = """#version 330
in vec2 v; out vec4 o; uniform sampler2D src;
void main() {
  vec2 size = vec2(textureSize(src, 0)), p = v * size, i = floor(p - .5) + .5, f = p - i;
  vec2 w0 = f * (-.5 + f * (1. - .5 * f)), w1 = 1. + f * f * (-2.5 + 1.5 * f);
  vec2 w2 = f * (.5 + f * (2. - 1.5 * f)), w3 = f * f * (-.5 + .5 * f), w12 = w1 + w2;
  vec2 x[3] = vec2[3]((i - 1.) / size, (i + w2 / w12) / size, (i + 2.) / size);
  vec2 w[3] = vec2[3](w0, w12, w3);
  vec3 c = vec3(0.);
  for (int j = 0; j < 3; j++) for (int k = 0; k < 3; k++)
    c += texture(src, vec2(x[k].x, x[j].y)).rgb * w[k].x * w[j].y;
  o = vec4(clamp(c, 0., 1.), 1.);
}
"""


class _PixelFormat(ctypes.Structure):
    _fields_ = [("nSize", wintypes.WORD), ("nVersion", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("iPixelType", ctypes.c_ubyte), ("cColorBits", ctypes.c_ubyte), ("rest", ctypes.c_ubyte * 30)]


def _window_context(window):
    """Lets the graphics card draw into a window. Returns how to show it."""
    user, gdi, gl = (ctypes.WinDLL(n, use_last_error=True) for n in ("user32", "gdi32", "opengl32"))
    user.GetDC.restype = wintypes.HDC
    user.GetDC.argtypes = (wintypes.HWND,)
    gdi.ChoosePixelFormat.argtypes = (wintypes.HDC, ctypes.POINTER(_PixelFormat))
    gdi.SetPixelFormat.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.POINTER(_PixelFormat))
    gdi.SwapBuffers.argtypes = (wintypes.HDC,)
    gl.wglCreateContext.restype = wintypes.HANDLE
    gl.wglCreateContext.argtypes = (wintypes.HDC,)
    gl.wglMakeCurrent.argtypes = (wintypes.HDC, wintypes.HANDLE)
    dc = user.GetDC(window)
    # Draw to window, OpenGL, two buffers.
    wanted = _PixelFormat(ctypes.sizeof(_PixelFormat), 1, 0x4 | 0x20 | 0x1, 0, 32)
    number = gdi.ChoosePixelFormat(dc, ctypes.byref(wanted))
    if not number or not gdi.SetPixelFormat(dc, number, ctypes.byref(wanted)):
        raise ctypes.WinError(ctypes.get_last_error())
    context = gl.wglCreateContext(dc)
    if not context or not gl.wglMakeCurrent(dc, context):
        raise ctypes.WinError(ctypes.get_last_error())
    return lambda: gdi.SwapBuffers(dc)


class Mirror:
    def __init__(self):
        ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # sharp on every monitor
        self.root = root = tkinter.Tk()
        root.title("Squatify")
        root.configure(background="black")
        height = int(root.winfo_screenheight() * 0.72) // H * H
        width = height * W // H
        root.geometry(f"{width}x{height}+{(root.winfo_screenwidth() - width) // 2}"
                      f"+{(root.winfo_screenheight() - height) // 3}")
        root.minsize(W, H)
        self.frame = tkinter.Frame(root, background="", borderwidth=0)      # "": leaves the drawing to us
        self.frame.pack(fill="both", expand=True)
        self.full = False
        self.size = width, height
        self.frame.bind("<Configure>", lambda e: setattr(self, "size", (e.width, e.height)))
        for keys in ("<F11>", "<Double-Button-1>", "f"):
            root.bind(keys, lambda e: self._full(not self.full))
        root.bind("<Escape>", lambda e: self._full(False) if self.full else self._close())
        root.protocol("WM_DELETE_WINDOW", self._close)
        root.update()
        self.open, self.shown = True, 0
        self.thread = threading.Thread(target=self._draw, args=(self.frame.winfo_id(),), daemon=True)
        self.thread.start()

    def run(self):
        self.root.mainloop()

    def _full(self, on):
        self.full = on
        self.root.attributes("-fullscreen", on)
        self.root.configure(cursor="none" if on else "")

    def _close(self):
        self.open = False
        self.thread.join(1)
        self.root.destroy()

    def _draw(self, window):
        try:
            show = _window_context(window)
            gl = moderngl.create_context(require=330)
            program = gl.program(vertex_shader=VS, fragment_shader=FS)
            corners = gl.buffer(np.array([-1, -1, 3, -1, -1, 3], "f4").tobytes())
            screen = gl.vertex_array(program, [(corners, "2f", "a")])
            picture = None
            shared, last, size = Shared(), None, None
            while self.open:
                shared.look()
                new = shared.read(last)
                if new is None and size == self.size:
                    time.sleep(0.002)
                    continue
                if new:
                    last, wanted, pixels, large = new
                    if picture is None or picture.size != wanted:
                        if picture is not None:
                            picture.release()
                        picture = gl.texture(wanted, 4)
                        picture.repeat_x = picture.repeat_y = False
                        picture.use(0)
                    picture.write(pixels)
                    program["up"] = 1.0 if large else -1.0
                    self.shown += 1
                size = width, height = self.size
                # As big as possible, with black around it.
                scale = min(width / W, height / H)
                w, h = round(W * scale), round(H * scale)
                gl.screen.use()
                gl.viewport = 0, 0, width, height
                gl.clear()
                gl.viewport = (width - w) // 2, (height - h) // 2, w, h
                if picture is not None:
                    screen.render(gl.TRIANGLES, 3)
                show()
        except Exception:
            log.exception("The mirror stopped because of an error")
