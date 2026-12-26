"""The way back: the picture of the last world turns out to be the one on the
screen of the speaker, which stands on a black mirror in front of the ring.

It jumps for joy on every kick. Then the camera dives into that screen. On it is the same speaker again, and
on its screen, too, and so on. The last of them shows the normal picture, and
when the camera gets there, everything is as it was before the drop.

The speaker is measured in halves of the height of its screen (18.4 mm). The
middle of the screen is at 0.
"""

import math

import numpy as np

from ...motion import clamp, mix, smooth
from .. import glsl
from .base import Camera, Film, World

FOV = 46.0
NEAR = 1 / math.tan(math.radians(FOV) / 2)      # from here the screen fills the picture
REST = 4.0                                      # beats before it dives; then it takes a speaker per beat

CODE = """
layout(location=0) out vec4 oLight;             // what gets filmed
layout(location=1) out vec4 oOver;              // finished colours, on top of it
uniform sampler2D uInLight,uInOver,uFlat;       // the speaker on its screen, or a picture
uniform float uShows,uLod,uMove,uTurn_,uPulse;  // uShows: 1 a flat picture, 0 the speaker
uniform vec3 uLed;
uniform vec4 uPress,uPress2;
uniform vec2 uRingAt;                            // so that it is behind the speaker
uniform float uHop,uBlink;                       // how high it jumps, and a flash of its screen

const vec3 MID=vec3(-.38,.0,-1.60),HALF_=vec3(2.72,1.90,1.63);
const float BACK=-9.,RING=6.4;
#define FLOOR (-2.0-uHop)                        // the speaker stays where it is, and everything else moves down

float speakerCone(float r,float move){           // how far out it is, r: distance from its middle
  float cap=-.20+.12*sqrt(max(0.,1.-sq(r/.40)))+move;
  float cone=mix(-.27,-.07,smoothstep(.36,.94,r))+move;
  float roll=-.06+.10*sqrt(max(0.,1.-sq((r-1.05)/.13)))+move*smoothstep(1.18,.94,r);
  return r<.40?max(cap,cone):r<.92?cone:r<1.18?roll:-.03;}

// Distance and what it is: 0 case, 1 black glass, 2 rubber, 3 metal, 4 cone
vec2 map(vec3 p){
  vec3 q=p-MID;
  float d=box(q,HALF_-.24)-.24;vec2 o=vec2(d,0.);
  if(d>.7)return vec2(d-.35,0.);
  // the window in front of the screen
  float w=box(p.xy-vec2(0.,0.),vec2(1.36,1.03))-.07;
  o.x=smax(o.x,-max(w,abs(p.z-.03)-.05),.03);
  float g=max(w,abs(p.z+.05)-.05);if(g<o.x)o=vec2(g,1.);
  // four buttons left of it
  float i=clamp(floor(p.y*2.+2.),0.,3.);vec3 b=p-vec3(-2.05,(i-1.5)*.5,.06-.05*uPress[int(3.-i)]);
  float k=tube(b.xzy,.150,.055)-.03;if(k<o.x)o=vec2(k,2.);
  // on top three more, and the knob
  float j=clamp(floor((p.x+2.6)/.62),0.,2.);b=p-vec3(-2.29+j*.62,1.94-.05*uPress2[int(j)],-1.55);
  k=tube(b,.20,.05)-.03;if(k<o.x)o=vec2(k,2.);
  b=p-vec3(1.25,2.14,-1.55);float a=atan(b.z,b.x)+uTurn_;
  k=(tube(b,.50+.012*cos(a*36.),.22)-.04)*.9;k=max(k,-box(vec3(length(b.xz)*cos(a)-.34,b.y-.27,length(b.xz)*sin(a)),vec3(.12,.05,.03)));
  if(k<o.x)o=vec2(k,3.);
  // on the sides the driver, and the passive radiator that moves the other way
  vec3 e=vec3(abs(q.x)-HALF_.x,q.y-.02,q.z);float r=length(e.yz);
  o.x=max(o.x,-max(r-1.18,-e.x-.5));
  if(r<1.3){k=(e.x-speakerCone(r,q.x<0.?uMove:-uMove*1.2))*.55;k=max(k,r-1.24);if(k<o.x)o=vec2(k,4.);}
  return o;}

vec3 normal(vec3 p){vec2 e=vec2(.003,-.003);
  return normalize(e.xyy*map(p+e.xyy).x+e.yyx*map(p+e.yyx).x+e.yxy*map(p+e.yxy).x+e.xxx*map(p+e.xxx).x);}

float march(vec3 ro,vec3 rd,out float id){
  id=-1.;vec2 b=hitBox(ro,rd,MID+vec3(0,.18,0),HALF_+vec3(.16,.36,.16));if(b.y<0.)return -1.;
  float t=max(b.x,0.);
  for(int i=0;i<56;i++){vec2 h=map(ro+rd*t);if(h.x<.0012*t){id=h.y;return t;}t+=h.x;if(t>b.y)break;}
  return -1.;}

// The ring of the normal screen, gigantic, far behind.
vec3 backdrop(vec3 ro,vec3 rd){
  vec3 c=uDeep.rgb*(.5+.5*rd.y)*.8;
  if(rd.z>-.02)return c;
  float t=(BACK-ro.z)/rd.z;vec2 p=(ro+rd*t).xy-uRingAt;
  float r=length(p),a=abs(atan(p.x,-p.y))/PI,R=RING*(1.+.03*uKick.x);
  float v=spec(pow(a,.9)*.8),out_=r-R;
  float n=fract(a*64.)-.5,bar=smoothstep(.36,.26,abs(n))*smoothstep(R*1.02+.35,R*1.02+.5,r)*smoothstep(.15,0.,r-R-.5-4.2*v*v);
  float level=.55+1.1*uKick.x;
  c+=uHot.rgb*exp(-sq(out_/.10))*7.*level;
  c+=pal(.15+.7*a)*(exp(-abs(out_)*1.5)*.85+exp(-abs(out_)*.42)*.22)*level;
  c+=pal(clamp(out_/5.,0.,1.))*bar*(1.2+3.5*v)*level;
  float wave=waves(r-R,15.,.5,1.8);c+=uTint.rgb*wave*1.6;
  c*=smoothstep(26.,12.,r);
  return c;}

vec3 lamp(vec3 rd){           // large soft lights above and on both sides
  vec3 c=vec3(.92,.96,1.)*(.55+.6*uKick.y)*smoothstep(.62,.90,dot(rd,normalize(vec3(.1,.92,.38))));
  c+=uTint.rgb*1.5*(.5+.7*uKick.x)*smoothstep(.80,.93,dot(rd,normalize(vec3(-.93,.25,.28))));
  c+=uSecond.rgb*1.5*(.5+.7*uKick.x)*smoothstep(.80,.93,dot(rd,normalize(vec3(.93,.25,.28))));
  return c;}

// What a point of the speaker looks like. over: finished colours.
vec3 surface(vec3 p,vec3 rd,float id,out vec4 over){
  over=vec4(0.);
  if(id==1.&&p.z>-.02&&abs(p.x)<4./3.&&abs(p.y)<1.){      // the screen
    vec2 u=vec2(p.x*.375+.5,p.y*.5+.5);
    vec3 n=vec3(0,0,1),r=reflect(rd,n);float f=fresnel(-rd.z,.03);
    vec3 shine=(backdrop(p,r)+lamp(r))*f*(1.-uShows*.0);
    if(uShows>.5){over=vec4(textureLod(uFlat,vec2(u.x,1.-u.y),0.).rgb,1.);return shine*uPulse+uHot.rgb*uBlink*3.;}
    over=vec4(textureLod(uInOver,u,uLod).rgb*(1.-uBlink),1.);shine+=uHot.rgb*uBlink*3.;
    return textureLod(uInLight,u,uLod).rgb+shine*uPulse;
  }
  vec3 n=normal(p),r=reflect(rd,n);
  float rough=id==0.?.34:id==1.?.02:id==2.?.42:id==3.?.14:.45,f0=id==3.?.65:.05;
  vec3 col=id==0.?vec3(.040,.042,.050):id==1.?vec3(.003):id==2.?vec3(.030):id==3.?vec3(.04):vec3(.030,.029,.028);
  float ao=clamp(.30+map(p+n*.20).x/.20*.70,0.,1.)*clamp(.35+(p.y-FLOOR)*.45,0.,1.);
  // brushed, so that light spreads along it
  vec3 q=r;if(rough>.05)q=normalize(r+rough*.6*rnd()*onBall());
  float F=f0+(1.-f0)*pow(1.-max(dot(n,-rd),0.),5.);
  // (the limit is for edges, where a single ray may catch all of the ring)
  vec3 light=min((backdrop(p,q)+lamp(q)*1.2)*F*(1.+.8*float(id==0.)),vec3(id==3.?2.5:.9));
  // light that comes from everywhere
  light+=col*(vec3(.86,.93,1.)*max(0.,n.y*.6+n.z*.42+.12)*(1.5+1.3*uKick.y)+uTint.rgb*max(0.,-n.x*.7+.1)*(1.2+2.*uKick.x)
             +uSecond.rgb*max(0.,n.x*.7+.1)*(1.2+2.*uKick.x)+uHot.rgb*max(0.,-n.z)*2.*uKick.x);
  // edges catch the light of the ring behind it
  light+=mix(uHot.rgb,uTint.rgb,.5)*pow(1.-max(dot(n,-rd),0.),3.)*(.10+.28*uKick.x)*float(id!=1.);
  if(id==4.){float R=length(vec2(p.y-.02,p.z-MID.z));             // the cone, its surround and dust cap
    col=R<.40?vec3(.012):R<.92?vec3(.055,.052,.05)*(.85+.15*sin(R*90.)):vec3(.010);
    light+=col*(1.2+3.*uKick.x)*mix(uTint.rgb,uSecond.rgb,step(0.,p.x))+uAccent.rgb*exp(-sq((R-1.05)/.05))*.35*uKick.x;}
  if(id==2.){float R=p.y>1.9?0.:length(vec2(p.x+2.05,fract(p.y*2.)*.5-.25));light+=uHot.rgb*exp(-sq((R-.165)/.02))*.25*(.4+uKick.x);}
  float led=length(p-vec3(-2.05,-1.38,.03));
  light+=uLed*(smoothstep(.085,.06,led)*14.+exp(-led*4.)*.35);
  if(id==3.&&p.y>2.2){vec2 k=p.xz-vec2(1.25,-1.55);k=k*rot(uTurn_);light+=uHot.rgb*step(box(k-vec2(.34,0.),vec2(.12,.03)),0.)*2.5;}
  return light*ao;
}

void trace(vec3 ro,vec3 rd,out vec3 c,out vec4 over){
  over=vec4(0.);c=vec3(0.);float id;
  float t=march(ro,rd,id);
  if(t>0.){c=surface(ro+rd*t,rd,id,over);return;}
  if(rd.y<-.001){
    float f=(FLOOR-ro.y)/rd.y;vec3 p=ro+rd*f;
    if(p.z>BACK+.2){
      float d=length(p.xz-MID.xz),wave=waves(d-2.,11.,.45,2.2);
      vec3 n=normalize(vec3((p.xz-MID.xz)/max(d,.1)*wave*.07,1.).xzy);
      vec3 r=reflect(rd,n);r=normalize(r+.018*onBall()*rnd());r.y=abs(r.y);
      float id2;vec4 o2;vec3 l;float t2=march(p+vec3(0,.002,0),r,id2);
      if(t2>0.)l=surface(p+r*t2,r,id2,o2);else l=backdrop(p,r);
      float F=.22+.78*pow(1.-max(-rd.y,0.),4.);
      // finished colours become light again when they are only a reflection
      l+=pow(o2.rgb*step(0.,t2),vec3(2.2))*1.3;
      c=l*F;
      // the screen shines on the floor
      vec3 v=vec3(0.,-.1,0.)-p;float e=dot(v,v);
      c+=uTint.rgb*max(0.,p.z)/(e*sqrt(e)+3.)*.9*(.5+uKick.y);
      c+=uTint.rgb*wave*.10+uLed*.05*exp(-length(p-vec3(-2.05,FLOOR,.2))*1.3);
      float dark=smoothstep(-.2,1.6,map(p+vec3(0,.05,0)).x+.35);c*=mix(.25,1.,dark);
      c=mix(uDeep.rgb*.3,c,exp(-max(0.,f-8.)*.03));
      return;
    }
  }
  c=backdrop(ro,rd);
}
""" + glsl.LOOK + """
void main(){
  vec3 all=vec3(0.),top=vec3(0.);int n=int(uView.z);
  for(int i=0;i<n;i++){vec3 ro,rd,c;vec4 o;float t;look(gl_FragCoord.xy,i,n,ro,rd,t);
    trace(ro,rd,c,o);
    if(dot(c,vec3(1.))<1e7)all+=min(c,vec3(uLens.w));
    top+=o.rgb;}
  oLight=vec4(all/float(n),1.);oOver=vec4(top/float(n),1.);
}
"""


class Home(World):
    name = "home"
    bars = 99
    needs_screen = True
    film = Film(exposure=1.0, glow=0.16, spread=0.62, streak=0.14, vignette=0.30, vivid=1.1, contrast=0.2, fringe=0.0)

    def __init__(self, stage):
        super().__init__(stage)
        gpu = stage.gpu
        self.shader = gpu.quad(glsl.FULL_VS, glsl.HEAD + CODE)
        size = 640, 480
        self.inner = []
        for _ in range(2):
            pair = [gpu.texture(size, kind, mips=True) for kind in ("f2", "f1")]
            self.inner.append((pair, gpu.gl.framebuffer(pair)))
        self.outer = {}
        self.before = None                  # the last picture of the world before this one
        self.levels = 4                     # speakers to dive through

    def begin(self, scene):
        self.side = -1 if scene.seed[0] < 0.5 else 1
        self.levels = max(2, round(scene.length - REST))
        for _, target in self.inner:
            target.clear()

    # -- where the camera is

    def way(self, beats, length):
        """How many speakers deep it is. Below 0: still on the way out."""
        if beats < 1.4:
            x = clamp(beats / 1.4)
            return -1 + smooth(0, 1, x) ** 0.6 if x < 1 else 0.0
        if beats < REST:
            return 0.0
        x = clamp((beats - REST) / max(0.5, length - REST))
        # Faster and faster, with a push on every beat.
        b = (beats - REST) % 1.0
        push = (1 - math.exp(-5 * b)) / (1 - math.exp(-5)) - b
        return self.levels * clamp(0.45 * x + 0.55 * x * x) + 0.22 * push * smooth(0, 0.4, x) * smooth(1.0, 0.8, x)

    @staticmethod
    def hop(s):
        """How high the speaker is above the floor."""
        ago, high = s.music.dropT - s.drop_t, 0.0
        for kick in s.music.kicks[:3]:
            x = (kick.dt - ago) / 0.36
            if 0 < x < 1:
                high = max(high, 0.62 * kick.v * 4 * x * (1 - x))
        return high

    def rest(self, s):
        """The camera when it looks at the whole speaker, as distance and
        direction from the middle of its screen."""
        a = self.side * (0.52 + 0.10 * math.sin(s.t * 0.45 + 6 * s.seed[1])) + 0.05 * self.side * s.beats / 4
        h = 0.20 + 0.10 * s.seed[2] + 0.03 * math.sin(s.t * 0.6)
        return 9.6 + 0.35 * math.sin(s.t * 0.4), a, h

    def pose(self, s, z):
        """z: 0 looks at the speaker, 1 its screen fills the picture."""
        z = clamp(z, -0.3, 1.0)
        far, a, h = self.rest(s)
        k = (1 - z) ** 1.25
        d = far * (NEAR / far) ** z
        a, h = a * k, h * k
        at = np.array([math.sin(a) * math.cos(h), math.sin(h), math.cos(a) * math.cos(h)]) * d
        aim = np.array([-0.30, 0.15, -0.9]) * k * (1 - z)
        at[1] -= self.hop(s) * (1 - z)
        aim[1] -= 0.8 * self.hop(s) * (1 - z)
        return Camera(at=tuple(at), to=tuple(aim), fov=FOV, roll=0.05 * self.side * k,
                      lens=0.05 * k, focus=float(np.linalg.norm(at)))

    def camera(self, s):
        way = self.way(s.beats, s.length)
        # While the shutter is open, it stays in front of the same speaker.
        now = self.way(s.beats + (s.music.dropT - s.drop_t) * s.extra.get("bps", 2.1), s.length)
        return self.pose(s, -way if now < 0 else way - min(self.levels - 1, math.floor(now)))

    # -- drawing

    def draw(self, s):
        stage, kick = self.stage, s.kick
        way = self.way(s.beats, s.length)
        level = min(self.levels - 1, int(max(0.0, way)))
        # The ring stands behind the speaker as seen from where the camera rests.
        at = np.array(self.pose(s, 0.0).at)
        middle = np.array([-0.38, 0.0, -1.6])
        far = (-9.0 - at[2]) / (middle[2] - at[2])
        hop, blink = self.hop(s), math.exp(-(s.beats - REST) / 0.12) if s.beats >= REST else 0.0
        shared = dict(uRingAt=(at[0] + (middle[0] - at[0]) * far, -0.6 - hop), uHop=hop, uBlink=blink,
                      uInLight=6, uInOver=7, uFlat=8,
                      uMove=0.13 * kick - 0.05 * s.bass, uTurn_=s.travel * 0.9,
                      uLed=tuple(s.colours.accent * (0.3 + 1.2 * kick)),
                      uPress=[clamp(kick * 1.5) if s.kicks % 4 == i else 0.0 for i in range(4)],
                      uPress2=[clamp(s.snare * 1.5) if s.snares % 3 == i else 0.0 for i in range(3)] + [0.0])
        out, back = self.inner
        flat = self.before if way < 1e-3 and s.beats < REST and self.before is not None else None
        if flat is None and level < self.levels - 1:
            # The speaker as the one before it shows it. On its screen is what
            # it was a moment ago, and so on without an end.
            table, pose = stage.numbers.data.copy(), self.pose(s, 0.0)
            table_, _ = pose.table()
            stage.numbers.set(uCam0=table_, uCam1=table_, uLens=(pose.lens, pose.focus, 0.0, self.brightest),
                              uView=(640, 480, max(1, min(8, stage.rays_now)), stage.numbers.data[stage.numbers.places["uView"][0], 3]))
            stage.numbers.send()
            last = level + 1 >= self.levels - 1
            for i, t in enumerate((*back[0], stage.screen)):
                t.use(6 + i)
            stage.draw(self.shader, out[1], uShows=float(last), uPulse=1.0, uLod=1.7, **shared)
            for t in out[0]:
                t.build_mipmaps()
            self.inner.reverse()
            stage.numbers.data[:] = table
            stage.numbers.send()
        shown = self.inner[1][0]
        z = way - level if way >= 0 else 1.0
        d = self.rest(s)[0] * (NEAR / self.rest(s)[0]) ** clamp(z)
        for i, t in enumerate((*shown, flat or stage.screen)):
            t.use(6 + i)
        landing = smooth(self.levels - 0.35, self.levels, way)
        stage.draw(self.shader, self._outer(), uShows=float(flat is not None or level == self.levels - 1), uPulse=1 - landing,
                   uLod=max(0.0, math.log2(max(1.0, d / NEAR * 480 / stage.size[1]))), **shared)
        self.over = self.over_

    def _outer(self):
        size = self.stage.size
        found = self.outer.get(size)
        if found is None:
            over = self.stage.gpu.texture(size, "f1")
            found = self.outer[size] = over, self.stage.gl.framebuffer([self.stage.light, over])
        self.over_ = found[0]
        return found[1]

    def hits(self, s, hits):
        # Everything has to be back in its place in the end.
        k = 1 - smooth(self.levels - 1.0, self.levels - 0.1, self.way(s.beats, s.length))
        hits.shake = tuple(x * k for x in hits.shake)
        hits.zoom, hits.fringe, hits.slice = hits.zoom * k, hits.fringe * k, 0.0
        hits.exposure = mix(1.0, hits.exposure, k)
        hits.negative = 0.0
        return hits
