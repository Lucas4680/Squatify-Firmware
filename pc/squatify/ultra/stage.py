"""The stage of the ultra drop: everything its worlds have in common.

It keeps the numbers of the music, the colours and the camera in one table
that all shaders can read, has the pictures to draw into, and decides how much
work the graphics card gets. A strong card draws more rays per pixel and more
pixels, a weak one fewer, and both have just enough time left for 50 pictures
per second.
"""

import math
import re
from dataclasses import dataclass, field
from functools import cached_property

import moderngl
import numpy as np

from ..audio import BANDS
from ..gpu import Compute, H, Program, W
from ..motion import clamp, mix
from . import glsl
from .film import Developer
from .letters import Letters
from .memories import Memories

SPEC_ROWS = 256                 # pictures of the spectrum that are kept, 5 seconds
MOST_RAYS = 64                  # per pixel
SIZES = (1, 2, 3, 4)            # how many times larger than the screen a world can be drawn


# For every hue, from red (0) over yellow (1), green (2) and blue (4) back to red
# (6): how well a sky can have it, and how bright it has to be there.
SUITS = (0, .5, 1, 1.8, 2.6, 2.9, 3.4, 4.2, 5.2, 6), (.75, .8, .5, 0, .1, .7, .9, 1, .9, .75)
BRIGHT = (0, .5, 1, 2, 3, 3.6, 4.2, 5, 5.6, 6), (.84, 1.06, 1.06, .78, .62, .54, .47, .62, .78, .84)


def linear(rgb):
    """From the numbers of a screen to light."""
    return np.clip(np.asarray(rgb, float), 0, 1) ** 2.2


@dataclass
class Camera:
    at: tuple = (0.0, 0.0, 5.0)         # where it is
    to: tuple = (0.0, 0.0, 0.0)         # what it looks at
    fov: float = 60.0                   # degrees from the lower to the upper edge
    roll: float = 0.0                   # radians
    lens: float = 0.0                   # radius: 0 is sharp everywhere
    focus: float = 0.0                  # distance that is sharp, 0: that of the point it looks at
    up: tuple = (0.0, 1.0, 0.0)

    def table(self):
        at, to = np.asarray(self.at, float), np.asarray(self.to, float)
        forward = to - at
        far = max(1e-6, float(np.linalg.norm(forward)))
        forward = forward / far
        right = np.cross(forward, np.asarray(self.up, float))
        n = float(np.linalg.norm(right))
        right = right / n if n > 1e-5 else np.array([1.0, 0.0, 0.0])
        up = np.cross(right, forward)
        c, s = math.cos(self.roll), math.sin(self.roll)
        right, up = c * right + s * up, c * up - s * right
        out = np.zeros((4, 4), np.float32)
        out[0, :3], out[1, :3], out[2, :3], out[3, :3] = at, right, up, forward
        out[3, 3] = math.tan(math.radians(clamp(self.fov, 2, 170)) / 2)
        return out, self.focus or far


@dataclass
class Colours:
    """The colours of the cover as light, and stronger than on the cover."""

    pal: np.ndarray             # 6 x 3, from bright to deep
    hot: np.ndarray
    accent: np.ndarray
    tint: np.ndarray
    second: np.ndarray
    deep: np.ndarray

    @cached_property
    def sky(self):
        """The colour of a sky by day, above and at the horizon: the one of
        the cover that suits it best. Warm ones have to be bright, or they
        turn brown."""
        def look_up(c, table):
            most, least = float(max(c)), float(min(c))
            hue = 3.6
            if most - least > 1e-6:
                r, g, b = ((v - least) / (most - least) for v in c)
                hue = (g - b) % 6 if r == 1 else b - r + 2 if g == 1 else r - g + 4
            return float(np.interp(hue, *table))
        best = max((self.accent, self.tint, self.second),
                   key=lambda c: look_up(c, SUITS) + (0.1 if c is self.accent else 0))
        pure = best - 0.65 * float(min(best))
        pure = pure / max(1e-3, float(max(pure)))
        return pure * look_up(best, BRIGHT), mix(pure, self.hot, 0.52) * 1.05

    @cached_property
    def on_sky(self):
        """The three colours that stand out best against it."""
        def pure(c):
            return c / max(1e-3, float(np.max(c)))
        sky = pure(self.sky[0])
        found = self.accent, self.tint, self.second, self.pal[1], self.pal[2]
        return sorted(found, key=lambda c: float(np.abs(pure(c) - sky).sum()), reverse=True)[:3]


def colours_of(look):
    pal = linear(look.layers)
    grey = float(np.ptp(look.layers, axis=1).max()) < 0.2

    def strong(c, much):
        """More colour, and as bright as light can be in it."""
        level = c @ np.array([0.2126, 0.7152, 0.0722])
        c = np.maximum(level + (c - level) * much, 0.0)
        return c / max(1e-6, c.max())

    much = 1.0 if grey else 1.35
    pal = np.array([strong(c, much) * m for c, m in zip(pal, (1.0, 0.95, 0.85, 0.70, 0.45, 0.25))])
    return Colours(pal=pal, hot=0.55 + 0.45 * strong(linear(look.hot), 1.0),
                   accent=strong(linear(look.accent), 1.3), tint=strong(linear(look.layers[2]), much * 1.1),
                   second=strong(linear(look.layers[4]), much * 1.1), deep=strong(linear(look.layers[5]), much) * 0.05)


@dataclass
class Scene:
    """What a world gets to know at every picture."""

    t: float = 0.0              # time of the world in seconds. It slows down and stops with the music
    dt: float = 0.02
    drop_t: float = 0.0         # real seconds since the drop
    drop_beats: float = 0.0     # beats since the drop
    beats: float = 0.0          # beats since this scene began
    length: float = 16.0        # how many beats it is going to last
    shot: int = 0               # which camera position, counted from 0 in every scene; changes on a beat
    shot_t: float = 0.0         # real seconds since the last cut
    shot_beats: float = 0.0
    travel: float = 0.0         # a distance that grows with the music, and jumps ahead on every kick
    speed: float = 1.0          # how fast it does right now, per second
    kick: float = 0.0           # strengths, 0 to 1: a jump, then fading
    kick_slow: float = 0.0
    snare: float = 0.0
    hat: float = 0.0
    bass: float = 0.0
    kicks: int = 0              # how many since the drop
    snares: int = 0
    power: float = 1.0          # size of the drop
    seed: tuple = (0.0, 0.0, 0.0, 0.0)
    music: object = None        # everything there is about the music, see audio.py
    colours: Colours = None
    extra: dict = field(default_factory=dict)

    def before(self, seconds):
        """The same scene a moment ago, for motion blur."""
        s = Scene(**self.__dict__)
        slow = self.dt and min(1.0, self.extra.get("pace", 1.0))
        s.t -= seconds * slow
        s.drop_t -= seconds
        s.shot_t -= seconds
        s.travel -= seconds * self.speed
        beats = seconds * self.extra.get("bps", 2.1)
        s.drop_beats -= beats
        s.beats -= beats
        s.shot_beats -= beats
        back = math.exp(min(1.0, 7.5 * seconds))
        s.kick, s.snare = min(1.0, s.kick * back), min(1.0, s.snare * back)
        return s


class Numbers:
    """The table in glsl.FRAME."""

    def __init__(self, gl):
        self.places, at = {}, 0
        for name, count in re.findall(r"vec4 (\w+)(?:\[(\d+)\])?;", glsl.FRAME):
            count = int(count or 1)
            self.places[name] = at, count
            at += count
        self.data = np.zeros((at, 4), np.float32)
        self.buffer = gl.buffer(reserve=self.data.nbytes, dynamic=True)

    def set(self, **values):
        for name, value in values.items():
            at, count = self.places[name]
            value = np.asarray(value, np.float32)
            if count == 1:
                self.data[at, :value.size] = value
            else:
                self.data[at:at + min(count, len(value)), :value.shape[1]] = value[:count]

    def send(self):
        np.nan_to_num(self.data, copy=False, posinf=0.0, neginf=0.0)
        self.buffer.orphan()
        self.buffer.write(self.data)
        self.buffer.bind_to_uniform_block(0)


class Work:
    """Finds out how many rays the card has time for."""

    def __init__(self):
        self.costs = {}             # of each world: ms for a million rays
        self.fixed = 1.0            # ms for everything that is always the same
        self.budget = 11.0          # ms per picture
        self.last = 0.0             # what the last picture took
        self.best = MOST_RAYS       # rays per pixel at most

    def rays(self, name, pixels):
        """How many rays per pixel this world gets."""
        cost = self.costs.get(name, 6.0)
        return clamp((self.budget - self.fixed) / max(1e-4, cost * pixels / 1e6), 1, self.best)

    def learn(self, name, pixels, rays, ms):
        """After a picture. Slower than expected counts at once, faster only
        little by little."""
        self.last = ms
        cost = max(1e-3, (ms - self.fixed) / (pixels * rays / 1e6))
        known = self.costs.get(name)
        if known is None:
            self.costs[name] = cost
        else:
            self.costs[name] = known + (cost - known) * (0.5 if cost > known else 0.08)


class Stage:
    def __init__(self, gpu, text):
        """gpu: the graphics card. text: the Text of paint.py."""
        self.gpu, self.gl = gpu, gpu.gl
        self.numbers = Numbers(self.gl)
        self.work = Work()
        self.film = Developer(gpu)
        self.letters = Letters(gpu, text)
        self.memories = Memories(gpu)

        self.scale = 2                          # times the size of the screen
        self.rays_now = 4
        self.lights = {}                        # size: (texture, framebuffer)
        self.spec = self.gl.texture((BANDS, SPEC_ROWS), 1, dtype="f4")
        self.spec.repeat_x, self.spec.repeat_y = False, True
        self.spec.filter = moderngl.LINEAR, moderngl.LINEAR
        self.spec.write(np.zeros((SPEC_ROWS, BANDS), np.float32).tobytes())
        self.row = 0
        self.screen, self._screen = gpu.target((W, H))      # a copy of the normal picture
        self.noise = self._make_noise()
        self.covers = None                      # (sharp, soft)
        self.count = 0

    # ---------------------------------------------------------- for the worlds

    @property
    def size(self):
        """Width and height of the picture that worlds draw."""
        return W * self.scale, H * self.scale

    @property
    def light(self):
        """The texture with the light of the world."""
        return self._light()[0]

    @property
    def target(self):
        """The framebuffer for it. It has a depth buffer."""
        return self._light()[1]

    def _light(self):
        found = self.lights.get(self.scale)
        if found is None:
            found = self.lights[self.scale] = self.gpu.target(self.size, "f2", depth=True)
        return found

    def rays(self, code):
        """A world made of rays, see glsl.py. Returns the shader."""
        return self.gpu.quad(glsl.FULL_VS, glsl.rays(code))

    def program(self, vertex, fragment):
        """A shader for shapes. Both get all the tools of glsl.py."""
        return Program(self.gl, glsl.HEAD + vertex, glsl.HEAD + fragment)

    def compute(self, code):
        """A shader for simulations."""
        return Compute(self.gl, glsl.HEAD + code)

    def draw(self, shader, target=None, **values):
        """Fills a picture with a shader from rays() or quad(). Its own
        textures have to be in place, from unit 6 upwards."""
        program, array = shader
        (target or self.target).use()
        self.ready()
        self.gl.disable(self.gl.BLEND | self.gl.DEPTH_TEST)
        program.set(**values)
        array.render(self.gl.TRIANGLES, 3)

    def ready(self):
        """Puts the table and the common textures in their places."""
        self.numbers.buffer.bind_to_uniform_block(0)
        for unit, t in enumerate((self.spec, *(self.covers or (self.screen, self.screen)), self.letters.shape,
                                  self.screen, self.noise)):
            t.use(unit)

    # ----------------------------------------------------------- once per picture

    def choose_size(self, name, large):
        """At the beginning of a scene: how large it is going to be drawn.
        large: somebody looks at it on a monitor, too."""
        best = 1
        for k in SIZES:
            rays = self.work.rays(name, k * k * W * H)
            if k == 1 or rays >= (1.0 if k == 2 else 2.0) and (large or k == 2):
                best = k
        self.scale = best

    def tell(self, scene, words=None):
        """Fills the table for this picture."""
        m, c, kind = scene.music, scene.colours, scene.music.kind
        self.count = (self.count + 1) % 1_000_000
        self.row = (self.row + 1) % SPEC_ROWS
        self.spec.write(np.asarray(m.spec, np.float32).tobytes(), viewport=(0, self.row, BANDS, 1))
        kicks = np.full((8, 4), 99.0, np.float32)
        kicks[:, 1:] = 0
        snares = kicks[:4].copy()
        for table, hits in ((kicks, scene.extra.get("kicks", m.kicks)), (snares, m.snares)):
            for i, h in enumerate(hits[:len(table)]):
                table[i] = h.dt, h.v, glsl_hash(h.id), 0
        self.numbers.set(
            uTime=(scene.t, scene.drop_t, scene.dt, self.count),
            uBeat=(scene.drop_beats, scene.beats, scene.shot_beats, m.beat - math.floor(m.beat)),
            uKick=(scene.kick, scene.kick_slow, kicks[0, 0], scene.kicks),
            uSnare=(scene.snare, m.S, snares[0, 0], scene.snares),
            uHat=(scene.hat, 0, 0, 0),
            uBass=(scene.bass, kind.wobble, scene.travel, scene.speed),
            uMood=(m.energy, kind.hard, kind.bright, kind.dark),
            uMore=(m.fill, m.lead, m.lead_on, scene.power),
            uPal=c.pal, uHot=c.hot, uAccent=c.accent, uTint=c.tint, uSecond=c.second, uDeep=c.deep,
            uSeed=scene.seed, uShot=(scene.shot, scene.shot_t, scene.extra.get("scene_t", scene.t), scene.length),
            uWords=self.letters.words, uLetters=self.letters.boxes, uKicks=kicks, uSnares=snares,
            uSpecRow=((self.row + 0.5) / SPEC_ROWS, 0, 0, 0), uChord=m.chord.reshape(3, 4))

    def aim(self, world, scene, shutter=0.5, change=None):
        """Sets the camera, once for the moment the shutter opens and once for
        when it closes. change(camera, scene) may move it, for example to
        shake it."""
        opened = scene.before(shutter * scene.extra.get("real_dt", scene.dt))
        cameras = []
        for s in (opened, scene):
            camera = world.camera(s)
            cameras.append(change(camera, s) if change else camera)
        (first, _), (last, focus) = (c.table() for c in cameras)
        self.camera = cameras[1]
        w, h = self.size
        self.numbers.set(uCam0=first, uCam1=last,
                         uLens=(cameras[1].lens, focus, scene.t - opened.t, world.brightest),
                         uView=(w, h, self.rays_now, (self.count * 0.61803399) % 1.0))

    def take_screen(self):
        """Keeps the normal picture as it is now."""
        self.gl.copy_framebuffer(self._screen, self.gpu.out)

    def _make_noise(self):
        """A block of noise that can be put next to itself without an edge."""
        n = 64
        t = self.gl.texture3d((n, n, n), 4, dtype="f1")
        t.repeat_x = t.repeat_y = t.repeat_z = True
        t.filter = moderngl.LINEAR, moderngl.LINEAR
        c = Compute(self.gl, NOISE)
        t.bind_to_image(0, read=False, write=True)
        c.run(n // 8, n // 8, n // 8)
        self.gl.memory_barrier()
        return t


def glsl_hash(n):
    s = math.sin(n * 127.1 + 311.7) * 43758.5453
    return s - math.floor(s)


NOISE = glsl.VERSION + glsl.BASICS + """
layout(local_size_x=8,local_size_y=8,local_size_z=8) in;
layout(rgba8,binding=0) writeonly uniform image3D o;
vec3 h33(vec3 p){p=fract(p*vec3(.1031,.1030,.0973));p+=dot(p,p.yxz+33.33);return fract((p.xxy+p.yxx)*p.zyx);}
float soft(vec3 p,float n,float s){       // gradient noise that repeats after n
  vec3 i=floor(p),f=p-i,u=f*f*f*(f*(f*6.-15.)+10.);float r=0.;
  for(int k=0;k<8;k++){vec3 e=vec3(k&1,(k>>1)&1,k>>2),g=h33(mod(i+e,n)+s)*2.-1.;
    r+=dot(normalize(g+1e-4),f-e)*mix(1.-u.x,u.x,e.x)*mix(1.-u.y,u.y,e.y)*mix(1.-u.z,u.z,e.z);}
  return r;}
float cells(vec3 p,float n,float s){      // distance to the nearest of some random points
  vec3 i=floor(p),f=p-i;float d=9.;
  for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++)for(int z=-1;z<=1;z++){vec3 e=vec3(x,y,z),q=e+h33(mod(i+e,n)+s)-f;d=min(d,dot(q,q));}
  return sqrt(d);}
void main(){
  vec3 p=(vec3(gl_GlobalInvocationID)+.5)/64.;
  float a=0.,b=0.,w=.55;
  for(int i=0;i<4;i++){float n=4.*float(1<<i);a+=w*soft(p*n,n,float(i)*17.);b+=w*soft(p*n,n,50.+float(i)*13.);w*=.5;}
  float c=(1.-cells(p*5.,5.,3.))*.6+(1.-cells(p*10.,10.,31.))*.27+(1.-cells(p*20.,20.,71.))*.13;
  imageStore(o,ivec3(gl_GlobalInvocationID),vec4(a*.9+.5,c,soft(p*16.,16.,5.)*.9+.5,b*.9+.5));
}
"""
