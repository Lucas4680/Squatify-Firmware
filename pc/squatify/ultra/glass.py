"""The screen as a pane of glass.

In a build-up it cracks a little more on every beat, and light comes through
the cracks. On the drop it bursts into the room and gives way to another
world. The picture on the glass can also be the last one of a world, to get to
the next.

The pane is 8/3 wide and 2 high, its middle is at 0. The camera is right in
front of it, so that a whole pane fills the screen exactly.
"""

import math

import numpy as np

from ..motion import clamp, mix
from . import glsl

HALF = 4 / 3, 1.0                   # half the width and height of the pane
VIEW = 2.2                          # how far away the camera is
THICK = 0.035
BEVEL = 0.013
STEPS = 8, 20                       # moments in one picture, for motion blur and smooth edges

VERTEX = """
in vec3 aPlace;                     // corner of a piece
in vec3 aIn;                        // from there to the middle of its edge's bevel, and 1 at the very edge
in vec3 aNormal;
in vec4 aPiece;                     // middle of the piece, when it cracks 0..1, its size
in vec4 aDice;
uniform float uCrack,uGap,uTilt,uTime_;
uniform vec2 uCentre,uJitter;
out vec2 vAt;
out vec3 vNormal,vPlace;
out float vEdge;
flat out vec4 vDice;
flat out float vLoose;
void main(){
  float k=smoothstep(aPiece.z,aPiece.z+.05,uCrack);
  vec3 p=vec3(aPlace.xy-aPiece.xy,aPlace.z);
  p.xy+=aIn.xy*min(1.,uGap*k);
  vec3 axis=normalize(vec3(cos(TAU*aDice.x),sin(TAU*aDice.x),.5*(aDice.y-.5)));
  float T=uTime_,way=length(aPiece.xy-uCentre);
  // Small pieces near the middle go first and fastest.
  float late=max(0.,T-.035*way),fly=(1.-exp(-1.1*late))/1.1;
  float turn=k*uTilt*(aDice.z-.5)+fly*mix(2.5,11.,aDice.y)*(aDice.z>.5?1.:-1.);
  p=about(p,axis,turn);
  vec3 n=about(aNormal,axis,turn);
  vec2 out_=(aPiece.xy-uCentre)/max(way,.05);
  vec3 v=vec3(out_*mix(.7,3.,aDice.w)+(aDice.xy-.5)*1.4,mix(.5,8.,aDice.z*aDice.z*aDice.z))*(1.35-.3*min(way,1.5));
  vec3 c=vec3(aPiece.xy,0.)+v*fly+vec3(0.,-.9*late*late,0.);
  c.z+=k*uTilt*.05*(aDice.w-.5);
  p+=c;
  vAt=aPlace.xy;vNormal=n;vPlace=p;vEdge=aIn.z;vDice=aDice;vLoose=k;
  float z=VIEW-p.z;
  gl_Position=vec4(p.x*VIEW/HALF.x+uJitter.x*z,p.y*VIEW/HALF.y+uJitter.y*z,z*((z-.05)/7.-1.),z);
}
""".replace("VIEW", f"{VIEW:.4f}").replace("HALF.x", f"{HALF[0]:.6f}").replace("HALF.y", f"{HALF[1]:.6f}")

FRAGMENT = """
in vec2 vAt;
in vec3 vNormal,vPlace;
in float vEdge;
flat in vec4 vDice;
flat in float vLoose;
layout(location=0) out vec4 oPicture;       // what the glass shows, as screen colours
layout(location=1) out vec4 oLight;         // what it reflects and lets through
uniform sampler2D uPicture,uRoom;
uniform float uTime_,uDim,uLeak,uShine,uBroken;
// Every pixel of the picture keeps its edges, so that a whole pane shows
// exactly what was there before.
vec3 picture(vec2 u){
  vec2 s=vec2(textureSize(uPicture,0)),p=vec2(u.x,1.-u.y)*s,i=floor(p),d=p-i-.5;
  return textureLod(uPicture,(i+.5+(d-clamp(d,-.25,.25))*2.)/s,0.).rgb;}
void main(){
  vec3 n=normalize(vNormal),eye=normalize(vPlace-vec3(0,0,2.2));
  if(dot(n,eye)>0.)n=-n;
  vec2 u=vAt/vec2(8./3.,2.)+.5;
  float edge=vEdge*vLoose,front=gl_FrontFacing?1.:0.;
  // Every piece shows a slightly different part, even more so at its edge.
  vec3 c=picture(clamp(u+n.xy*.02*edge+(vDice.xy-.5)*.03*uBroken*vLoose,0.,1.));
  float w=fract(vDice.w*7.31+vDice.x*3.77);
  if(w<.05*uBroken)c=dot(c,vec3(.3,.6,.1))*(uAccent.rgb*.6+.5);     // and some no longer work
  else if(w<.10*uBroken)c=c*.12+pow(uTint.rgb,vec3(.45))*.35*step(.90,h21(vec2(floor(u.y*48.),floor(vDice.x*99.+uTime.w*.25))));
  else c*=1.-.25*uBroken*(vDice.y-.3)*vLoose;
  vec3 r=reflect(eye,n);
  vec3 room=textureLod(uRoom,clamp(.5+.42*r.xy,0.,1.),0.).rgb;
  float f=fresnel(abs(dot(n,eye)),.05);
  vec3 light=room*f*1.5*uShine;
  light+=uHot.rgb*uShine*9.*pow(max(dot(r,normalize(vec3(.35,.75,.55))),0.),60.);     // a lamp
  light+=mix(uHot.rgb,uTint.rgb,.35)*edge*edge*(uLeak*(.35+.65*vDice.y)+.6*uShine*(.3+f));
  float a=front;
  oPicture=vec4(c*uDim*(1.-.55*edge*min(1.,uShine+uLeak)),1.);
  if(a<.5){oPicture=vec4(uDeep.rgb*.4,1.);light+=room*.25*uShine;}                   // from behind it is dark
  oLight=vec4(light,1.);
}
"""

# What is behind the cracked pane, before there is a world: just light.
BEHIND = """
in vec2 v;out vec4 o;uniform float uLeak,uStar;uniform vec2 uCentre;
void main(){
  vec2 p=(v*2.-1.)*vec2(4./3.,1.)-uCentre;float r=length(p),a=atan(p.y,p.x);
  float rays=.35+1.3*fog(vec3(cos(a),sin(a),uTime.y*.0+uShot.y*.12)*.42)*fog(vec3(cos(a)*1.7,sin(a)*1.7,uShot.y*.2+.5)*.6);
  vec3 c=mix(uHot.rgb,uTint.rgb,smoothstep(0.,1.4,r))*(exp(-r*r*2.6)*1.6+exp(-r*1.1)*.7)*rays*2.;
  // In the silence, all of it shrinks to a star.
  float cross_=exp(-abs(p.x)*46.)*exp(-abs(p.y)*3.2)+exp(-abs(p.y)*46.)*exp(-abs(p.x)*2.2);
  c+=uHot.rgb*uStar*(exp(-r*r*420.)*40.+cross_*1.6+exp(-r*7.)*.5);
  o=vec4(c*uLeak,1.);
}
"""

ADD = glsl.filter("out vec4 o;layout(location=1) out vec4 l;uniform sampler2D uA,uB;uniform float uPart;"
                  "void main(){o=texture(uA,v)*uPart;l=texture(uB,v)*uPart;}")

# The world, and the glass in front of it.
JOIN = glsl.filter("out vec4 o;uniform sampler2D uPicture,uLight;"
                   "void main(){float a=texture(uPicture,v).a;vec4 l=texture(uLight,v);o=vec4(l.rgb,a);}")


def break_up(seed, centre):
    """Breaks the pane like a stone would. Returns a list of polygons with
    straight edges, each an array of corners."""
    rnd = np.random.default_rng(seed)
    centre = np.array(centre, float)
    w, h = HALF

    def cut(polygon, point, normal):
        """The part of a polygon on the side the normal points to."""
        side = (polygon - point) @ normal
        out = []
        for i in range(len(polygon)):
            a, b, sa, sb = polygon[i], polygon[(i + 1) % len(polygon)], side[i], side[(i + 1) % len(polygon)]
            if sa >= 0:
                out.append(a)
            if (sa > 0 > sb) or (sa < 0 < sb):
                out.append(a + (b - a) * (sa / (sa - sb)))
        return np.array(out) if len(out) >= 3 else None

    def area(p):
        x, y = p[:, 0], p[:, 1]
        return 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))

    pane = np.array([(-w, -h), (w, -h), (w, h), (-w, h)], float)
    count = 15
    angles = np.sort((np.arange(count) + rnd.uniform(-0.33, 0.33, count)) / count * 2 * math.pi)
    pieces = []
    for i in range(count):
        a, b = angles[i], angles[(i + 1) % count]
        wedge = cut(pane, centre, np.array([-math.sin(a), math.cos(a)]))
        wedge = cut(wedge, centre, np.array([math.sin(b), -math.cos(b)])) if wedge is not None else None
        if wedge is None:
            continue
        middle = (a + ((b - a) % (2 * math.pi)) / 2)
        r = 0.10 * rnd.uniform(0.8, 1.3)
        while wedge is not None and r < 3.2:
            tilt = middle + rnd.uniform(-0.45, 0.45)
            n = np.array([math.cos(tilt), math.sin(tilt)])
            point = centre + r * np.array([math.cos(middle), math.sin(middle)])
            inner = cut(wedge, point, -n)
            wedge = cut(wedge, point, n)
            if inner is not None:
                pieces.append(inner)
            r *= rnd.uniform(1.45, 2.0)
        if wedge is not None:
            pieces.append(wedge)
    # Break the large ones once or twice more, in any direction.
    out = []
    while pieces:
        p = pieces.pop()
        size = area(p)
        if size < 2e-4:
            continue
        if size > rnd.uniform(0.07, 0.30):
            a = rnd.uniform(0, math.pi)
            n = np.array([math.cos(a), math.sin(a)])
            point = p.mean(0) + rnd.uniform(-0.05, 0.05, 2)
            halves = [q for q in (cut(p, point, n), cut(p, point, -n)) if q is not None]
            if len(halves) == 2:
                pieces += halves
                continue
        out.append(p)
    return out


def solid(polygons, seed, centre):
    """Corners of triangles for the graphics card: each piece with a front, a
    slanted edge, sides and a back."""
    rnd = np.random.default_rng(seed + 1000)
    rows = []
    centre = np.array(centre, float)
    order = np.argsort([np.linalg.norm(p.mean(0) - centre) for p in polygons])
    rank = np.empty(len(polygons))
    rank[order] = np.arange(len(polygons)) / len(polygons)
    for i, p in enumerate(polygons):
        middle = p.mean(0)
        size = float(np.linalg.norm(p - middle, axis=1).max())
        piece = (*middle, clamp(rank[i] * 0.9 + rnd.uniform(-0.05, 0.08), 0, 0.93), size)
        dice = tuple(rnd.random(4))
        n = len(p)
        # Inwards from each corner, so that the slanted edge is equally wide.
        nxt, prv = np.roll(p, -1, 0), np.roll(p, 1, 0)
        d1, d0 = nxt - p, p - prv
        d1 /= np.maximum(np.linalg.norm(d1, axis=1, keepdims=True), 1e-9)
        d0 /= np.maximum(np.linalg.norm(d0, axis=1, keepdims=True), 1e-9)
        n1, n0 = np.stack([-d1[:, 1], d1[:, 0]], 1), np.stack([-d0[:, 1], d0[:, 0]], 1)
        inward = n1 + n0
        inward /= np.maximum(np.einsum("ij,ij->i", inward, n1)[:, None], 0.35)
        inward *= min(BEVEL, 0.25 * size)
        inner = p + inward
        z = THICK / 2

        def corner(xy, zz, normal, move, edge):
            rows.append((*xy, zz, *move, edge, *normal, *piece, *dice))

        for j in range(1, n - 1):
            for k in (0, j, j + 1):
                corner(inner[k], z, (0, 0, 1), (0, 0), 0.0)
            for k in (0, j + 1, j):
                corner(p[k], -z, (0, 0, -1), inward[k] / 2, 0.0)
        for j in range(n):
            k = (j + 1) % n
            slant = np.array([-n1[j, 0] * 0.75, -n1[j, 1] * 0.75, 0.66])
            for xy, zz, move, edge in ((p[j], z, inward[j] / 2, 1.0), (p[k], z, inward[k] / 2, 1.0),
                                       (inner[k], z, (0, 0), 0.0), (p[j], z, inward[j] / 2, 1.0),
                                       (inner[k], z, (0, 0), 0.0), (inner[j], z, (0, 0), 0.0)):
                corner(xy, zz, slant, move, edge)
            side = (-n1[j, 0], -n1[j, 1], 0)
            for q, zz in ((j, -z), (k, -z), (k, z), (j, -z), (k, z), (j, z)):
                corner(p[q], zz, side, inward[q] / 2, 1.0)
    return np.array(rows, np.float32)


class Glass:
    def __init__(self, stage):
        self.stage, self.gl = stage, stage.gl
        self.program = stage.program(VERTEX, FRAGMENT)
        self.behind = stage.gpu.quad(glsl.FULL_VS, glsl.HEAD + BEHIND)
        self.p_add, self.v_add = stage.gpu.quad(glsl.FULL_VS, ADD)
        self.p_join, self.v_join = stage.gpu.quad(glsl.FULL_VS, JOIN)
        self.panes = []             # (buffer, vertex array, middle)
        self.rooms = {}             # pictures to draw into, for each size
        self.kept, self._kept = None, None

    def add_pane(self, seed, centre):
        data = solid(break_up(seed, centre), seed, centre)
        buffer = self.gl.buffer(data.tobytes())
        array = self.gl.vertex_array(self.program.program, [
            (buffer, "3f 3f 3f 4f 4f", "aPlace", "aIn", "aNormal", "aPiece", "aDice")])
        self.panes.append((buffer, array, centre))
        return len(self.panes) - 1

    def _room(self):
        size = self.stage.size
        found = self.rooms.get(size)
        if found is None:
            gl, gpu = self.gl, self.stage.gpu
            once = [gpu.texture(size, "f2") for _ in range(2)]
            all_ = [gpu.texture(size, "f2") for _ in range(2)]
            found = self.rooms[size] = (once, gl.framebuffer(once, gl.depth_renderbuffer(size)),
                                        all_, gl.framebuffer(all_))
        return found

    def keep(self, picture):
        """Takes the last finished picture of a world, for the next pane."""
        if self.kept is None or self.kept.size != picture.size:
            self.kept, self._kept = self.stage.gpu.target(picture.size, "f1")
        self._kept.use()
        picture.use(0)
        self.stage.film.p_shrink.set(src=0, uN=0)
        self.stage.film.v_shrink.render(self.gl.TRIANGLES, 3)      # turns it over: top line first

    def light_behind(self, leak, centre, star=0.0):
        """Fills the stage with nothing but light. star: how much of it has
        shrunk to a point."""
        self.stage.draw(self.behind, uLeak=leak, uCentre=centre, uStar=star)

    def draw(self, pane, picture, times, crack=1.0, gap=1.0, tilt=0.0, dim=1.0, leak=0.0, shine=1.0,
             broken=0.0):
        """Puts the pane in front of what is on the stage. picture: a texture,
        top line first. times: seconds since it burst, at the beginning and at
        the end of this picture. Returns what it shows, to be added after the
        light has become colours."""
        gl, stage = self.gl, self.stage
        once, to_once, all_, to_all = self._room()
        _, array, centre = self.panes[pane]
        w, h = stage.size
        room = stage.film.blurred(stage.size)
        to_all.use()
        to_all.clear()
        self.program.set(uPicture=6, uRoom=7, uCrack=crack, uGap=gap, uTilt=tilt, uCentre=centre,
                         uDim=dim, uLeak=leak, uShine=shine, uBroken=broken)
        still = times[1] - times[0] < 1e-5
        steps = 4 if still else STEPS[times[1] - times[0] > 0.015]
        for i in range(steps):
            k = (i + 0.5) / steps
            to_once.use()
            to_once.clear(depth=1.0)
            gl.enable(gl.DEPTH_TEST)
            gl.disable(gl.BLEND)
            stage.ready()
            picture.use(6)
            room.use(7)
            # A little to the side each time, which smooths the edges.
            jx, jy = ((0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75))[i] if still else \
                ((i * 0.7548777 + 0.25) % 1, (i * 0.5698403 + 0.25) % 1)
            self.program.set(uTime_=max(0.0, mix(times[0], times[1], k)),
                             uJitter=((2 * jx - 1) / w, (2 * jy - 1) / h))
            array.render(gl.TRIANGLES)
            to_all.use()
            gl.disable(gl.DEPTH_TEST)
            gl.enable(gl.BLEND)
            gl.blend_func = gl.ONE, gl.ONE
            once[0].use(0)
            once[1].use(1)
            self.p_add.set(uA=0, uB=1, uPart=1 / steps)
            self.v_add.render(gl.TRIANGLES, 3)
        # The light: what is behind gets hidden, reflections are added.
        stage.target.use()
        gl.enable(gl.BLEND)
        gl.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        all_[0].use(0)
        all_[1].use(1)
        self.p_join.set(uPicture=0, uLight=1)
        self.v_join.render(gl.TRIANGLES, 3)
        gl.disable(gl.BLEND)
        return all_[0]
