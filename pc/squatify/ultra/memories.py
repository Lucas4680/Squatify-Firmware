"""What the drop has looked like so far: loops of exactly one beat, so that
whatever plays them later is in time with the music again."""

from . import glsl

SIZE = 240, 180                 # pixels of one picture
FRAMES, LOOPS = 12, 24          # pictures in a loop (next to each other), and how many loops are kept (on top of each other)

SMALLER = glsl.filter("""
out vec4 o;uniform sampler2D src;uniform vec2 uStep;
void main(){vec3 c=vec3(0.);
  for(int y=0;y<4;y++)for(int x=0;x<4;x++)c+=textureLod(src,v+(vec2(x,y)-1.5)*uStep,0.).rgb;
  o=vec4(c/16.,1.);}
""")


class Memories:
    def __init__(self, gpu):
        self.gl = gpu.gl
        self.sheet, self._sheet = gpu.target((SIZE[0] * FRAMES, SIZE[1] * LOOPS))
        self.p, self.v = gpu.quad(glsl.FULL_VS, SMALLER)
        self.full = []                  # the loops that are complete, the newest last
        self.beat, self.slot, self.done = None, 0, FRAMES

    def forget(self):
        self.full, self.done = [], FRAMES

    def watch(self, picture, beats, every=2):
        """Once per picture. picture: a finished one, the lowest line first.
        every: films only each so-and-so-many-th beat. With 2 that isn't the
        first one, which has a flash or flying glass in it."""
        beat = int(beats)
        if beat != self.beat:
            self.beat = beat
            if beat % every == every - 1:
                self.slot = next(i for i in range(LOOPS) if i not in self.full) if len(self.full) < LOOPS else self.full.pop(0)
                self.done = 0
            else:
                self.done = FRAMES
        if self.done >= FRAMES:
            return
        now = min(FRAMES - 1, int((beats - beat) * FRAMES))
        if now < self.done:
            return
        self.gl.disable(self.gl.BLEND)
        picture.use(0)
        self.p.set(src=0, uStep=(0.25 / SIZE[0], 0.25 / SIZE[1]))
        for i in range(self.done, now + 1):
            self._sheet.viewport = i * SIZE[0], self.slot * SIZE[1], *SIZE
            self._sheet.use()
            self.v.render(self.gl.TRIANGLES, 3)
        self.done = now + 1
        if self.done == FRAMES:
            self.full.append(self.slot)
