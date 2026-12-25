"""A window that shows the speaker's screen, with keys in place of buttons.

Works without the speaker, to try things out.
"""

import queue
import threading
import tkinter

from PIL import Image, ImageTk

KEYS = {"Left": "prev", "space": "play", "Right": "next", "1": "front1", "2": "front2", "3": "front3",
        "4": "front4", "Return": "knob"}
KNOB = {"Up": 1, "Down": -1}


class Preview:
    """The window has a thread of its own: Windows sometimes takes long to
    draw it, and that must not hold up the pictures for the speaker."""

    def __init__(self, scale=3):
        self.events = queue.SimpleQueue()
        self.size = (320 * scale, 240 * scale)
        self.open = True
        self._newest = None
        self._down = set()
        self._thread = threading.Thread(target=self._run, name="preview", daemon=True)
        self._thread.start()

    def show(self, pixels):
        """False once the window is closed."""
        self._newest = pixels[..., :3].copy()
        return self.open

    def _key(self, event, pressed):
        if event.keysym in KNOB:
            if pressed:
                self.events.put(("knob", KNOB[event.keysym]))
        elif event.keysym in KEYS and pressed != (event.keysym in self._down):
            # Windows repeats a key that is held down.
            (self._down.add if pressed else self._down.discard)(event.keysym)
            self.events.put(("button", KEYS[event.keysym], pressed))

    def _run(self):
        root = tkinter.Tk()
        root.title("Squatify preview:  up and down = knob,  Enter = knob press,  "
                   "left, Space, right = tracks,  1 to 4 = front buttons")
        root.resizable(False, False)
        photo = ImageTk.PhotoImage("RGB", self.size)
        tkinter.Label(root, borderwidth=0, background="black", image=photo).pack()
        root.bind("<Escape>", lambda e: root.destroy())
        root.bind("<KeyPress>", lambda e: self._key(e, True))
        root.bind("<KeyRelease>", lambda e: self._key(e, False))
        root.bind("<MouseWheel>", lambda e: self.events.put(("knob", 1 if e.delta > 0 else -1)))

        def refresh():
            pixels, self._newest = self._newest, None
            if pixels is not None:
                photo.paste(Image.fromarray(pixels).resize(self.size, Image.BILINEAR))
            root.after(6, refresh)

        refresh()
        root.mainloop()
        self.open = False
