"""What happens when, from the first crack to the way back.

This runs in a process of its own, see __init__.py.
"""

import logging
import math
from dataclasses import replace

import moderngl

from ..audio import NEVER, Music
from ..look import idle
from ..motion import Follower, Spring, clamp, mix, smooth
from . import worlds
from .clock import Clock
from .film import Film, Hits
from .glass import Glass
from .show import Act, Planner
from .stage import Stage, colours_of

log = logging.getLogger("ultra")

# Where each pane was hit: at first those for the normal screen, near its ring,
# then those for the pictures of the worlds.
PANES = (0.63, 0.21), (0.50, 0.05), (0.80, 0.33), (0.38, 0.30), (-0.35, 0.15), (0.15, -0.20), (-0.75, -0.30), (0.0, 0.1)
FOR_SCREEN = 4
WORTH_IT = 0.45                 # drops smaller than this only crack the glass
LONG = 16.0                     # seconds a drop is taken to last, if nobody knows better
LEAD = 0.025                    # seconds that a drop begins early when it is known, as a picture takes a moment to be seen
SURE = 0.8                      # enough to act before anything can be heard
TOO_SLOW = 13.0                 # ms, for the least that a picture needs


class Inside:
    def __init__(self, gpu, text, strobe=True):
        """text: the Text of paint.py."""
        self.gpu, self.gl, self.strobe = gpu, gpu.gl, strobe
        self.ready = self.failed = False
        self.mode = "off"               # or "glass" in front of the normal picture, or "world" instead of it
        self.light = None               # for the light in the speaker: a colour, or None
        self.backlight = None           # brightness of the screen 0..1, or None
        self.large = False              # is somebody looking at it on a monitor?
        self.picture = None             # the last one in its full size, a texture
        self._work = self._make(text)
        self.failed = not gpu.modern

    # ------------------------------------------------------------- getting ready

    def _make(self, text):
        """Everything it needs, one after the other."""
        self.stage = Stage(self.gpu, text)
        self.clock, self.planner = Clock(), Planner()
        self.q_world, self.q_rest = (self.gl.query(time=True) for _ in range(2))
        self.crack, self.fly, self.dim = Follower(0.0, 0.018, 0.45), 0.0, Follower(0.0, 0.10, 0.08)
        self.cracked = self.tension = self.press = self.roll = self.blink = 0.0
        self.settle = 0.0               # 1 when the normal picture has just come back
        self.hit = None                 # the last kick or snare
        self.pane = self.broken = 0
        self.acts, self.act, self.over = [], None, 0.0
        self.shards = None              # what is flying around: [pane, picture, seconds, where it began]
        self.drop_t, self.drops = NEVER, 0
        self.look, self.colours = None, None
        self.lean = Spring(0.0, 0.42, 0.25)
        self.since_cut, self.how = 9.0, "burst"
        self.power = 1.0
        self.quiet = 0.0                # seconds without any sound
        self.weak = 0.0                 # and without any drums
        self.early = None               # seconds since a drop that has begun before the sound
        self.title = "Squatify"
        self.last = None
        self.timed = None               # what the last measurement is about
        self.worlds, self.home = [], None
        self.set_cover([((2, 2), bytes([90, 90, 90, 255] * 4))] * 2)
        yield "stage"
        self.glass = Glass(self.stage)
        for i, centre in enumerate(PANES):
            self.glass.add_pane(11 + i, centre)
        yield "glass"
        for make in [*worlds.WORLDS, worlds.HOME]:
            # A graphics card that cannot do one of them still gets the others.
            try:
                world = make(self.stage)
                self._try(world)
            except Exception:
                log.exception("The world '%s' does not work here", make.name)
                continue
            if make is worlds.HOME:
                self.home = world
            else:
                self.worlds.append(world)
            yield make.name
        if len(self.worlds) < 3:
            raise RuntimeError("Too few worlds work")
        self._try(None)
        self.gpu.start()
        self.gpu.fetch()

    def _try(self, world):
        """Draws something once where nobody sees it. Graphics drivers put off
        some of their work until then."""
        m = Music(T=5.0, energy=0.8, dropT=1.0, drop_power=0.8, silent=False)
        self.m, self.dt, self.amount = m, 0.02, 1.0
        self.colours = colours_of(idle())
        self.clock.follow(m, 0.02)
        if world is None:
            self.crack.value = 0.5
            self._draw_glass()
            self.crack.value = 0.0
        else:
            self.act_t, self.shot, self.shot_t, self.shot_beat = 0.0, 0, 0.0, 0.0
            self.act = Act(world, 0.0, 8.0, "cut", (0.3, 0.6, 0.1, 0.8))
            stage, costs = self.stage, self.stage.work.costs

            def draw(scale):
                stage.scale = scale
                self._draw_world()
                self.gl.finish()
                stage.count += 1
                return self.q_world.elapsed / 1e6

            world.begin(self._scene())
            times = [draw(scale) for scale in (1, 2, 2, 2, 2)]
            cost = min(times[2:]) / (stage.size[0] * stage.size[1] * stage.rays_now / 1e6)
            costs[world.name] = math.inf            # now with as few rays as possible
            least, costs[world.name] = min(draw(1) for _ in range(2)), cost
            self.act = None
            if least > TOO_SLOW:
                raise RuntimeError("too slow, %.0f ms per picture" % least)
        self.timed = None
        if self.gl.error != "GL_NO_ERROR":
            log.warning("The graphics driver complains about '%s'", world.name if world else "glass")

    def make_ready(self):
        """Does the next piece of the work, and returns what it was."""
        if self.ready or self.failed:
            return None
        try:
            return next(self._work)
        except StopIteration:
            self.ready = True
            self.clock = Clock()
        except Exception:
            log.exception("The ultra drop does not work with this graphics card")
            self.failed = True
        return None

    @property
    def wants_screen(self):
        """Does the normal picture have to be drawn, too?"""
        return self.mode != "world" or self.act.world.needs_screen

    # --------------------------------------------------------- once per picture

    def set_cover(self, prepared):
        """prepared: see Visualizer.prepare_cover."""
        for t in self.stage.covers or ():
            t.release()
        sharp, small = (self.gl.texture(size, 4, data) for size, data in prepared)
        for t in (sharp, small):
            t.repeat_x = t.repeat_y = False
        small.filter = moderngl.LINEAR, moderngl.LINEAR
        sharp.filter = moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR
        sharp.build_mipmaps()
        self.stage.covers = sharp, small

    def follow(self, m, dt, amount, look, title, last=None):
        """Before anything is drawn. Afterwards, mode says whether the normal
        picture is needed. title: None if it is the same as before. last: the
        normal picture before this one, for a drop without a build-up."""
        self.last = last
        m = self._ahead(m, dt)
        self.m, self.dt, self.amount = m, dt, min(1.25, amount)
        self._measure()
        self.clock.follow(m, dt)
        if look is not self.look:
            self.look, self.colours = look, colours_of(look)
        before, self.drop_t = self.drop_t, m.dropT
        self.quiet = self.quiet + dt if m.silent else 0.0
        drums = m.energy > 0.45 or m.kicks and m.kicks[0].dt < 1.6
        self.weak = 0.0 if drums else self.weak + dt
        new = m.dropT < before and m.dropT < 0.3

        if new and self._worth_it(m.drop_power):
            self._burst()
        if title is not None:
            self.title = title
        if self.act is None and self.title != self.stage.letters.now:
            self.stage.letters.set(self.title or "Squatify")
            self.stage.memories.forget()        # they show the last song's title
        another_song, self.drops = m.drops < self.drops, m.drops
        if self.act is not None:
            if another_song or m.dropT > before + 5:
                self._end()
            else:
                self._go_on()
        if self.act is None:
            self._build_up()

    def _worth_it(self, power):
        """Is a drop as big as this going to be shown? With the visuals turned
        down, only the bigger ones are."""
        return power * min(1.0, self.amount) >= WORTH_IT

    def _ahead(self, m, dt):
        """When it knows that a drop is about to come, the drop begins now."""
        if self.early is None:
            if m.drop_in_sure < SURE or m.drop_in > LEAD or self.drop_t < 2:
                return m
            self.early, self.coming = 0.0, (m.next_beats, m.next_rank, m.next_power)
        else:
            self.early += dt
            if m.dropT < 0.3 or self.early > 0.5:       # here it is, or it does not come
                if m.dropT < 0.3:
                    self.drop_t = 0.0                   # not another one
                self.early = None
                return m
        beats, rank, power = self.coming
        return replace(m, dropT=self.early, drop_beat=self.early * self.clock.bpm / 60, drop_beats=beats,
                       drop_rank=rank, drop_power=power, hush=-1.0, build=0.0)

    def stop(self):
        """Back to the normal picture at once."""
        self.acts, self.act, self.shards, self.mode = [], None, None, "off"
        self.light = self.backlight = None
        self.settle = 0.0

    def _end(self):
        """The normal picture is back, and still shakes a little."""
        self.stop()
        self.settle = 1.0

    def _build_up(self):
        m, dt = self.m, self.dt
        kick, snare = m.kicks[0] if m.kicks else None, m.snares[0] if m.snares else None
        last = min((h for h in (kick, snare) if h), key=lambda h: h.dt, default=None)
        b, soon = clamp(m.build), False
        if m.drop_in_sure >= SURE and self._worth_it(m.next_power):
            # It has heard this song before.
            beats = m.drop_in * self.clock.bpm / 60
            b, soon = max(b, 0.95 * clamp(1 - beats / 8) ** 1.5), beats < 0.5
            self.press = max(self.press, clamp(1 - beats / 8))
        b *= min(1.0, self.amount)
        goal = 0.06 + 0.94 * b ** 1.25 if b > 0.06 else 0.0
        if (m.hush >= 0 or soon) and self.cracked > 0.25:
            goal = self.cracked = 1.0
        elif goal > self.cracked:
            # It breaks further on a beat, not in between.
            if last and last.id != self.hit and last.dt < 0.2 or goal > self.cracked + 0.22:
                self.cracked = goal
        else:
            self.cracked = goal
        self.hit = last.id if last else None
        crack = self.crack.to(self.cracked, dt)

        # In the silence, the pieces come loose and hang in the air.
        loose = (m.hush >= 0 or soon) and self.cracked >= 1
        self.fly = min(0.13, self.fly + dt * 0.17) if loose else self.fly * math.exp(-dt / 0.07)
        dark = self.dim.to(1.0 if loose else 0.0, dt)
        self.settle *= math.exp(-dt / 0.16)
        if crack < 0.012 and self.fly < 0.001 and self.settle < 0.02:
            self.fly = self.settle = 0.0
            if self.mode == "glass":
                self.pane = (self.pane + 1) % FOR_SCREEN
            self.mode, self.light, self.backlight = "off", None, None
            return
        self.mode = "glass"
        self.tension = b
        # The longer it stays at the top, the closer the drop must be.
        beat = dt * self.clock.bpm / 60
        self.press = clamp(self.press + beat / 12 * clamp((b - 0.55) / 0.35)) if b > 0.55 else self.press * math.exp(-dt / 0.4)
        self.roll += beat * (2 if self.press < 0.35 else 4 if self.press < 0.7 else 8)
        self.blink = float(self.roll % 1 < 0.5) if self.strobe else 0.5
        level = 0.25 + 0.75 * max(self.clock.kick, self.press * self.blink)
        self.light = self.colours.hot * (0.15 + 0.85 * b * level) * (1 - 0.92 * dark)
        self.backlight = mix(1.0, 0.45, dark)

    def _burst(self):
        """The drop."""
        m = self.m
        if self.mode != "world":
            if self.mode == "off":
                if self.last is not None:
                    self.gpu.out.color_attachments[0].write(self.last)
                self.stage.take_screen()
            self.shards = [self.pane, self.stage.screen, 0.0, self.fly]
            self.pane = (self.pane + 1) % FOR_SCREEN
        else:
            self._break()
        self.acts, self.over = self.planner.plan(
            self.worlds, m.kind, m.drop_beats or LONG * self.clock.bpm / 60, self.home)
        self.act = None
        self.weak = self.quiet = 0.0            # it may have been calm just before
        self.power = m.drop_power
        self.crack.value = self.cracked = self.fly = self.press = 0.0
        self.dim.value = 0.0
        self.mode = "world"
        self._begin(self.acts.pop(0))

    def _break(self):
        """What is on the screen now becomes the next pane that bursts."""
        if self.picture is not None:
            self.glass.keep(self.picture)
            self.shards = [FOR_SCREEN + self.broken % (len(PANES) - FOR_SCREEN), self.glass.kept, 0.0, 0.0]
            self.broken += 1

    def _begin(self, act):
        """The next world comes on."""
        self.act, self.how, act.start = act, act.how, max(act.start, min(self.clock.beats, act.start + 1))
        self.act_t = self.m.dropT
        self.shot, self.shot_t, self.shot_beat = 0, self.m.dropT, act.start
        self.since_cut = 0.0
        self.stage.choose_size(act.world.name, self.large)
        act.world.begin(self._scene())

    def _go_on(self):
        beats, act = self.clock.beats, self.act
        if self.acts and beats >= self.acts[0].start - 0.02:
            following = self.acts.pop(0)
            if following.how == "shatter":
                self._break()
            elif following.how == "goes on" and self.picture is not None:
                self.glass.keep(self.picture)
                self.shards, following.world.before = None, self.glass.kept
            self._begin(following)
        elif not self.acts and beats >= self.over - 0.02:
            self._end()
            return
        elif act.world is not self.home and (self.quiet > 1.0 or self.weak > 2.5 and beats % 4 < 0.2):
            # The drop is over already: straight to the way back.
            self.acts, self.over = [], beats + 8
            if self.home is None:
                self._end()
                return
            self.glass.keep(self.picture)
            self.shards, self.home.before = None, self.glass.kept
            self._begin(Act(self.home, beats, 8.0, "goes on", act.seed))
        else:
            # The camera changes on the first beat of a bar.
            every = 4 * act.world.bars
            number = int((beats - act.start + 0.02) // every)
            start = act.start + number * every
            if start > self.shot_beat + 0.5 and act.start + act.length - beats > 1.5:
                self.shot, self.shot_t, self.shot_beat = number, self.m.dropT, start
                self.since_cut, self.how = 0.0, "cut"
        self.since_cut += self.dt
        if self.shards:
            self.shards[2] += self.dt
            if self.shards[2] > 2.4:
                self.shards = None

    def _scene(self):
        act = self.act
        return self.clock.scene(self.m, self.dt, self.colours, act.start, self.act_t, length=act.length,
                                shot=self.shot, shot_t=self.m.dropT - self.shot_t,
                                shot_beats=max(0.0, self.clock.beats - self.shot_beat), power=self.power, seed=act.seed)

    # ------------------------------------------------------------------ drawing

    def draw(self, screen=None):
        """Has the graphics card draw it, and returns the pixels. screen: the
        finished normal picture, if it is wanted."""
        if screen is not None:
            self.gpu.out.color_attachments[0].write(screen)
        if self.mode == "glass":
            self._draw_glass()
        elif self.mode == "world":
            self._draw_world()
        self.gpu.start()
        return self.gpu.fetch()

    def _draw_glass(self):
        stage, m, dt, t = self.stage, self.m, self.dt, self.m.T
        stage.take_screen()
        stage.scale, stage.rays_now = 2, 1
        kick, b, dark = self.clock.kick, self.tension, self.dim.value
        press = self.press * (1 - dark)
        hit = max(kick, self.clock.snare)
        scene = self.clock.scene(m, dt, self.colours, shot_t=t % 1000, power=1.0, seed=(0.0,) * 4)
        stage.tell(scene)
        stage.numbers.send()
        centre = PANES[self.pane]
        leak = (0.10 + 1.5 * b * b) * (0.55 + 0.9 * kick) * (1 - 0.86 * dark)
        leak *= 1 + 0.25 * b * math.sin(t * 57) + press * mix(0.2, 1.5, self.blink)
        with self.q_rest:
            self.glass.light_behind(leak * 1.6, centre, 7 * dark * dark)
            tilt = 0.012 + 0.08 * b * b + 0.05 * kick * b + 0.02 * b * math.sin(t * 71) + 0.10 * dark
            fly = self.fly + press * (0.012 + 0.034 * hit)          # every hit nearly breaks it
            over = self.glass.draw(self.pane, stage.screen, (fly, fly), crack=self.crack.value,
                                   gap=0.30 + 0.70 * b + 0.5 * kick * b, tilt=tilt + 0.10 * press * hit, dim=1 - 0.62 * dark, leak=leak,
                                   shine=0.25 * self.crack.value + 0.5 * dark, broken=smooth(0.55, 1.0, b))
            far = (0.0035 * b ** 3 + 0.004 * b * kick) * (1 - dark) + 0.006 * press * (0.4 + hit)
            shake = far * (math.sin(t * 61) + 0.6 * math.sin(t * 97 + 1)), far * (math.sin(t * 71 + 2) + 0.6 * math.sin(t * 113))
            hits = Hits(middle=(0.5 + centre[0] * 3 / 8, 0.5 + centre[1] / 2), shake=shake,
                             bulge=-0.05 * b * b - 0.10 * dark - 0.07 * press * (1 - 1.6 * hit),
                             fringe=0.004 * b * kick + 0.004 * dark + 0.010 * press * hit, zoom=0.16 * press * press * hit)
            if self.settle > 0:
                e, since = self.settle, -0.16 * math.log(self.settle)
                hits.zoom, hits.fringe, hits.exposure = 0.30 * e * e, 0.02 * e, 1.0
                hits.shake = 0.02 * e * math.sin(t * 83), 0.02 * e * math.sin(t * 101)
                hits.rings = [(0.5, 0.5, 1.6 * since ** 0.8, 0.16 * e)]
            film = Film(glow=0.30, spread=0.7, streak=0.22 * b, vignette=0.0, contrast=0.0, vivid=1.0, fringe=0.0)
            self.picture = stage.film.develop(stage.light, film, hits, over=over)
            stage.film.shrink(self.picture, self.gpu.out)
        self.timed = "glass", 0, 0

    def _draw_world(self):
        stage, act, m = self.stage, self.act, self.m
        world, scene = act.world, self._scene()
        if world.needs_screen:
            stage.take_screen()
        pixels = stage.size[0] * stage.size[1]
        stage.rays_now = int(stage.work.rays(world.name, pixels))
        stage.aim(world, scene, world.shutter, self._move)
        stage.tell(scene)
        stage.numbers.send()
        hits = world.hits(scene, self._hits(scene))
        with self.q_world:
            world.draw(scene)
        with self.q_rest:
            over = world.over
            if self.shards and over is None:
                pane, picture, t, start = self.shards
                times = tuple(self._shard_time(x, start) for x in (max(0.0, t - 0.6 * self.dt), t))
                over = self.glass.draw(pane, picture, times, crack=1.0, gap=1.0, tilt=0.1,
                                       dim=1 - 0.35 * smooth(0.0, 0.5, t), leak=2.5 * math.exp(-6 * t), shine=1.0,
                                       broken=0.8)
            self.picture = stage.film.develop(stage.light, world.film, hits, over=over)
            stage.film.shrink(self.picture, self.gpu.out)
            if act.how != "goes on":
                # (the first picture of an act comes a moment before the beat)
                stage.memories.watch(self.picture, self.clock.beats + 0.03, 2 if act.length >= 4 else 1)
        self.timed = world.name, pixels, stage.rays_now
        level = 0.18 + 0.82 * max(self.clock.kick, math.exp(-4 * m.dropT))
        colour = (self.colours.tint, self.colours.accent, self.colours.second)[self.clock.count % 3]
        self.light = mix(colour, self.colours.hot, math.exp(-3 * m.dropT)) * level
        self.backlight = 1.0

    @staticmethod
    def _shard_time(t, start):
        """The burst: at first very fast, then in slow motion, then as in real
        life."""
        return start + 0.085 * (1 - math.exp(-t / 0.028)) + 0.34 * t + 0.9 * max(0.0, t - 0.45) ** 1.6

    def _move(self, camera, s):
        """What the music does to every camera."""
        t, k = s.drop_t, self.amount
        far = (0.010 * s.kick * s.power + 0.05 * math.exp(-5 * max(0.0, t))) * k
        camera.roll += far * math.sin(t * 47) * 1.3 + self.lean.value * 0.05
        camera.fov *= 1 - 0.05 * s.kick * k + 0.45 * math.exp(-9 * max(0.0, s.shot_t))
        return camera

    def _hits(self, s):
        """What it does to the picture."""
        m, k, since = self.m, self.amount, self.since_cut
        t, rnd = m.dropT, self.clock.count * 7.31
        hard = m.kind.hard
        big = math.exp(-t / 0.10)
        h = Hits()
        h.exposure = 1 + 0.30 * s.kick * k + 3.0 * big
        far = (0.0045 * s.kick * (0.5 + hard) + 0.030 * math.exp(-5 * t)) * k
        h.shake = far * math.sin(t * 83 + rnd), far * math.sin(t * 101 + 2 * rnd)
        h.zoom = 0.045 * s.kick * k + 0.35 * math.exp(-t / 0.16)
        h.fringe = (0.007 * s.kick + 0.012 * s.snare) * k + 0.05 * math.exp(-t / 0.2)
        if self.act.world.daylight:             # cannot get much brighter, so it is darker in between
            h.exposure -= 0.20 * (1 - s.kick) * k
            h.zoom += 0.03 * s.kick * k
        h.flash = 0.95 * math.exp(-t / 0.045)
        h.rings = [(0.5, 0.5, 1.5 * kick.dt ** 0.8, 0.055 * kick.v * k * math.exp(-4.0 * kick.dt)
                    * smooth(0.0, 0.03, kick.dt)) for kick in m.kicks[:3] if kick.dt < 0.9]
        if t < 1.5:
            h.rings.insert(0, (0.5, 0.5, 1.7 * t ** 0.75, 0.24 * math.exp(-2.4 * t)))
        # Cuts
        fade = math.exp(-since / 0.09)
        if self.how in ("zoom", "cut"):
            h.zoom += (0.45 if self.how == "zoom" else 0.16) * fade
        elif self.how == "whip":
            h.smear = 0.9 * fade * (1 if self.clock.count % 2 else -1), 0.0
        elif self.how == "flash":
            h.flash = max(h.flash, 0.55 * math.exp(-since / 0.035))
        elif self.how == "shatter":
            h.zoom += 0.12 * fade
            h.exposure += 0.8 * fade
        # Snares cut the picture into slices, in hard music.
        if m.snares and m.snares[0].dt < 0.2 and hard > 0.55 and t > 0.8:
            h.slice, h.seed = 0.09 * k * hard * math.exp(-m.snares[0].dt / 0.05), float(m.snares[0].id % 97)
        # When everything stops, so do the colours.
        still = self.clock.still.value
        h.grey = 0.75 * still * smooth(0.6, 1.2, t)
        if self.strobe and k > 0.5:
            if 0.10 < t < 0.16:
                h.negative = 1.0
            elif s.extra["scene_t"] > 0.1 and s.length - s.beats < 1.0 and s.length >= 4 and self.act.world is not self.home:
                # The last beat of an act: quick flashes.
                h.exposure *= 0.12 if (t * 16) % 1 < 0.5 else 1.9
        return h

    def _measure(self):
        """How long the card needed for the last picture, which is finished by
        now."""
        if self.timed is None:
            return
        (name, pixels, rays), self.timed = self.timed, None
        work, rest = self.stage.work, self.q_rest.elapsed / 1e6
        work.fixed += (rest - work.fixed) * (0.5 if rest > work.fixed else 0.05)
        if pixels:
            work.learn(name, pixels, rays, self.q_world.elapsed / 1e6 + work.fixed)
