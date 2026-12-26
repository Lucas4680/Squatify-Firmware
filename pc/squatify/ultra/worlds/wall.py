"""Everything the drop has shown, once more, and all at the same time.

The last picture was only on the screen of a speaker. And that one stands
among others, thousands of them, and each plays another moment of this drop in
time with the beat. With every beat the camera is twice as far away, until all
of their screens together show the cover.
"""

import math

from ...motion import clamp, smooth
from ..memories import FRAMES, LOOPS, SIZE
from .base import Camera, Film, World

FOV = 46.0
NEAR = 1 / math.tan(math.radians(FOV) / 2)      # from here a screen fills the picture
ROWS = 90                                       # speakers on top of each other for the cover
ALL = math.log2(ROWS * 3.88 * 1.10 / 2)         # how many times twice as far it is until all of it can be seen

CODE = """
layout(binding=6) uniform sampler2D tLoops;
layout(binding=7) uniform sampler2D tBefore;    // the last picture of the world before
uniform int uFull[%d],uMany;                    // which loops there are
uniform float uFar,uStill;                      // so many times twice as far away; how much is left of the last picture
const vec2 CELL=vec2(5.52,3.88),SIZE=vec2(%d.,%d.),SHEET=vec2(%d.,%d.);
const float ROWS=%d.;

// Back from finished colours to the light that becomes them.
vec3 light(vec3 c){
  vec3 y=min(pow(c,vec3(2.2)),vec3(.985)),A=1.-.983729*y,B=.0245786-.432951*y;
  return (-B+sqrt(B*B+4.*A*(.000090537+.238081*y)))/(2.*A)/.9;}
vec3 loops(int which,vec2 u,float beat){
  float i=floor(mod(fract(beat)*SHEET.x+rnd(),SHEET.x));u=clamp(u,.6/SIZE,1.-.6/SIZE);
  return textureLod(tLoops,(vec2(i,float(which))+u)/SHEET,0.).rgb;}

float wide(){return exp2(uFar);}                // half the height of what can be seen
float lift(vec2 cell){                          // how far a speaker comes forward
  float r=length(cell*CELL)/wide(),h=0.;
  for(int i=0;i<4;i++){float a=uKicks[i].x;if(a>1.2)break;h+=uKicks[i].y*exp(-2.6*a-sq((r-2.6*a)/.22));}
  return min(h,1.)*(.8+.09*wide())+.3*h21(cell+7.);}
vec2 outwards(vec2 p,vec2 b){vec2 q=abs(p)-b;return sign(p)*(min(q.x,q.y)>0.?normalize(q):q.x>q.y?vec2(1.,0.):vec2(0.,1.));}

vec3 front(vec2 p,vec2 cell,vec3 rd,float high){           // p: from the middle of the screen
  float r=length(cell*CELL)/wide(),far=smoothstep(3.6,6.6,uFar);
  vec2 u=p/vec2(8./3.,2.)+.5;bool me=cell==vec2(0.);
  int k=uFull[int(h21(cell+13.*floor(uBeat.x*.25)*step(.5,length(cell)))*float(uMany)*.999)];if(me)k=uFull[uMany-1];
  // What the kick does on the screens runs outwards from the middle.
  float beat=uBeat.x-min(r,2.)*.42;
  // (next to a screen this is the light that comes from it, from anywhere on it)
  float s=box(p,vec2(1.32,.985))-.02;vec2 q=clamp(u,0.,1.);if(s>0.)q=mix(q,vec2(rnd(),rnd()),min(1.,.25+s));
  vec3 c=loops(k,q,beat);
  if(me&&uStill>0.)c=mix(c,textureLod(tBefore,vec2(q.x,1.-q.y),0.).rgb,uStill);
  c=light(c);
  // From far away it is one dot of the cover
  vec2 g=(cell+.5)*CELL/(ROWS*CELL.y),w=g+.5;float out_=max(abs(g.x),abs(g.y))-.5;
  vec3 dot_=out_<0.?coverLod(w,3.):coverSoft(clamp(w,0.,1.))*.16*exp(-out_*1.5);
  c=mix(c,dot_*(.45+1.5*luma(min(c,vec3(1.2))))*mix(1.5,4.6,smoothstep(5.,7.4,uFar)),far);
  c*=1.+high*1.3;
  float edge=.012+.0015*wide();
  vec3 glow=c*exp(-max(s,0.)*1.7)*.10;
  // the case, with a round edge that catches light from above, and from the wave that runs over all of them
  vec2 m=p-vec2(-.38,0.),half_=vec2(2.72,1.90)-.24;float side=box(m,half_)-.24;
  vec2 out2=outwards(m,half_)*smoothstep(-.30,0.,side);vec3 n=normalize(vec3(out2*1.3,1.)),l=reflect(rd,n);
  float run=0.;for(int j=0;j<4;j++){float a=uKicks[j].x;if(a>1.2)break;run+=uKicks[j].y*exp(-2.2*a-sq((r-2.6*a)/.16));}
  vec3 o=vec3(.030,.032,.038)*(uHot.rgb*(.4+.9*uKick.y)+uTint.rgb*.4)*(1.+.8*n.y)+glow;
  o+=mix(vec3(1.),uTint.rgb,.4)*pow(max(dot(l,normalize(vec3(.25,.75,.62))),0.),14.)*(.10+.25*uKick.y)
    +uSecond.rgb*pow(max(dot(l,normalize(vec3(-.8,-.35,.5))),0.),10.)*.16+uHot.rgb*run*(.05+.5*dot(out2,out2));
  o*=1.-.85*smoothstep(.10,.03,abs(box(p,vec2(1.40,1.07))-.05));                                      // the window
  vec2 b=vec2(p.x+2.05,p.y);float i=clamp(floor(b.y*2.+2.),0.,3.);b.y-=(i-1.5)*.5;
  o=mix(o,vec3(.010)+glow*1.5+(.05*uHot.rgb+.4*run*uAccent.rgb)*smoothstep(-.12,.2,b.y)*smoothstep(.04,.15,length(b)),smoothstep(.02,-.02,length(b)-.17));       // its buttons
  o+=uAccent.rgb*5.*smoothstep(.075,.05,length(p-vec2(-2.05,-1.38)))*(.4+1.2*uKick.x);
  // From very far away the gaps between the screens fill with their light.
  o=mix(c,mix(o,dot_*1.5,.45*smoothstep(5.2,7.,uFar)),smoothstep(-edge,edge,s));
  return mix(o,mix(uTint.rgb,uHot.rgb,.4)*(.08+1.3*uKick.x)*mix(1.,.3,far),smoothstep(-edge,edge,side));}

vec3 world(vec3 ro,vec3 rd,float t){
  // From speaker to speaker, until the ray meets one that is high enough.
  float top=1.2+.09*wide(),s=max(0.,(top-ro.z)/rd.z);vec3 p=ro+rd*s;vec2 off=vec2(-.38,0.);
  vec2 cell=floor((p.xy-off)/CELL+.5);
  for(int i=0;i<10;i++){
    float h=lift(cell);vec2 m=cell*CELL+off,side=(m+sign(rd.xy)*CELL*.5-p.xy)/rd.xy;float next=min(side.x,side.y);
    if(p.z<h)return vec3(.018,.019,.023)*(uHot.rgb*(.4+uKick.y)+uTint.rgb*.5)*(1.+3.*exp(-(h-p.z)*4.));               // its side
    float down=(h-p.z)/rd.z;
    if(down<=next){vec2 q=p.xy+rd.xy*down;return front(q-cell*CELL,cell,rd,clamp(h-.25,0.,1.)*.9);}
    p+=rd*(next+1e-4*wide());
    if(side.x<side.y)cell.x+=sign(rd.x);else cell.y+=sign(rd.y);}
  return vec3(0.);}
""" % (LOOPS, *SIZE, FRAMES, LOOPS, ROWS)


class Wall(World):
    name = "wall"
    suits = dict(four=0.4, half=0.4, broken=0.4, hard=0.4, bright=0.4, vocal=0.4)
    sort = "wall"
    bars = 99                       # one long way without a cut
    instant = False
    late = goes_on = True
    film = Film(exposure=1.0, glow=0.10, spread=0.6, streak=0.06, vignette=0.12, vivid=1.0, contrast=0.0, fringe=0.0)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)
        self.before = None

    def begin(self, s):
        rnd = [2 * x - 1 for x in s.seed]
        self.turn, self.goal = (1 if rnd[0] > 0 else -1), (round(9 * rnd[1]), round(12 * rnd[2]))

    @staticmethod
    def steps(beats):
        """On every beat a jump, and then it glides."""
        n, x = math.floor(beats), beats % 1.0
        return n + 1 - (1 - x) ** 2.6

    def way(self, beats, length):
        """How many times twice as far away it is."""
        out = clamp(length - 1, 3, 7.5)
        x = self.steps(clamp(beats, 0, out)) if beats < out else out
        far = ALL * clamp(min(x, out) / out) ** 0.92
        if length > 12:                             # and all the way back into another one
            back = clamp((beats - 9) / (length - 9.2))
            far *= 1 - smooth(0, 1, back) ** 1.15
        return far

    def camera(self, s):
        far = self.way(s.beats, s.length)
        x, d = far / ALL, NEAR * 2 ** far
        back = s.length > 12 and s.beats > 8.5
        bend = math.sin(math.pi * clamp(x)) * self.turn
        middle = [0.0, 0.0]
        if back:
            k = smooth(ALL, ALL - 3.2, far)
            middle = [self.goal[0] * 5.52 * k, self.goal[1] * 3.88 * k]
        side = 0.62 * bend * (1 - 0.5 * x)
        return Camera(at=(middle[0] + d * math.sin(side), middle[1] - 0.34 * d * bend * self.turn, d * math.cos(side)),
                      to=(*middle, 0.0), fov=FOV, roll=0.55 * bend * (0.6 + 0.4 * x))

    def draw(self, s):
        stage, far = self.stage, self.way(s.beats, s.length)
        full = stage.memories.full or [0]
        stage.memories.sheet.use(6)
        (self.before or stage.screen).use(7)
        still = 0.0 if self.before is None else 1 - smooth(0.35, 0.8, s.beats)
        stage.draw(self.shader, uFull=full + [0] * (LOOPS - len(full)), uMany=len(full), uFar=far, uStill=still)

    def hits(self, s, hits):
        hits.zoom *= 0.5
        return hits
