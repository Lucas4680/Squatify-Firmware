"""A window that shows the speaker's screen, with keys in place of buttons.

Works without the speaker, to try things out.
"""

import io
import queue
import threading
import tkinter

from PIL import Image, ImageTk

KEYS = {
    "Left": ("button", "prev", True), "Right": ("button", "next", True), "space": ("button", "play", True),
    "1": ("button", "front1", True), "2": ("button", "front2", True), "3": ("button", "front3", True),
    "4": ("button", "front4", True), "Return": ("button", "knob", True),
    "Up": ("knob", 1), "Down": ("knob", -1),
}


class Preview:
    """The window has a thread of its own: Windows sometimes takes long to
    draw it, and that must not hold up the pictures for the speaker."""

    def __init__(self, scale=3):
        self.events = queue.SimpleQueue()
        self.size = (320 * scale, 240 * scale)
        self.open = True
        self._newest = None
        self._thread = threading.Thread(target=self._run, name="preview", daemon=True)
        self._thread.start()

    def show(self, jpeg):
        """Shows exactly what is sent to the speaker. False once closed."""
        self._newest = jpeg
        return self.open

    def _run(self):
        root = tkinter.Tk()
        root.title("Squatify preview:  arrows = tracks and knob,  Enter = knob press,  "
                   "Space = play,  1 to 4 = front buttons")
        root.resizable(False, False)
        photo = ImageTk.PhotoImage("RGB", self.size)
        tkinter.Label(root, borderwidth=0, background="black", image=photo).pack()
        root.bind("<Escape>", lambda e: root.destroy())
        root.bind("<Key>", lambda e: e.keysym in KEYS and self.events.put(KEYS[e.keysym]))
        root.bind("<MouseWheel>", lambda e: self.events.put(("knob", 1 if e.delta > 0 else -1)))

        def refresh():
            jpeg, self._newest = self._newest, None
            if jpeg is not None:
                image = Image.open(io.BytesIO(jpeg))
                photo.paste(image.resize(self.size, Image.BILINEAR))
            root.after(8, refresh)

        refresh()
        root.mainloop()
        self.open = False
