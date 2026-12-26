"""A flight through a place that repeats itself in every size: halls with round
windows, and in their walls smaller halls with round windows, without an end.

The shape comes from a formula with one number in it. The kicks push that
number, so the whole building breathes with them, and every bar it is another
building. Light runs through the halls and away with every kick, along strings
of pearls. In the distance shines the cover.
"""

import math

from ...motion import Spring, mix, smooth
from .base import Camera, Film, World

CODE = """
uniform float uShape;                           // the number in the formula
uniform vec3 uSun;                              // where the cover is
uniform mat3 uSunPose;                          // right, up and forward of it

vec3 spot;                                      // the same place in the smallest hall, for pictures on the walls
float map(vec3 p,int n,out vec4 trap){
  float k=1.;trap=vec4(1e3);
  for(int i=0;i<n;i++){p=-1.+2.*fract(.5*p+.5);float r=dot(p,p);trap=min(trap,vec4(abs(p),r));float q=uShape/r;if(i==2)spot=p;p*=q;k*=q;}
  return .25*abs(p.y)/k;}
vec3 normal(vec3 p,float e,int n){vec4 o;vec2 h=vec2(e,-e);
  return normalize(h.xyy*map(p+h.xyy,n,o)+h.yyx*map(p+h.yyx,n,o)+h.yxy*map(p+h.yxy,n,o)+h.xxx*map(p+h.xxx,n,o));}

// The cover far away, in a white ring, as bright as a sun.
vec4 sun(vec3 ro,vec3 rd){
  float f=dot(rd,uSunPose[2]);if(f<.05)return vec4(0.);
  vec3 p=ro+rd*dot(uSun-ro,uSunPose[2])/f-uSun;vec2 q=vec2(dot(p,uSunPose[0]),dot(p,uSunPose[1]));
  float r=length(q)/2.6,R=1.+.05*uKick.x;
  vec3 c=vec3(0.);
  float in_=smoothstep(R*.93,R*.91,r);
  c+=cover(q/2.6/R*.55+.5)*in_*(1.6+1.2*uKick.x);
  c+=uHot.rgb*exp(-sq((r-R)/.028))*(7.+9.*uKick.x);
  c+=uTint.rgb*exp(-max(r-R,0.)*1.7)*step(R*.92,r)*(.5+.6*uKick.x);
  float a=abs(atan(q.x,-q.y))/PI,v=spec(a*.85);
  c+=pal(a)*smoothstep(R+.12+.9*v*v,R+.06+.9*v*v,r)*step(R+.05,r)*smoothstep(.42,.30,abs(fract(a*40.)-.5))*2.5;
  return vec4(c,in_);}

vec3 sky(vec3 p,vec3 d){
  float s=max(0.,dot(d,uSunPose[2]));
  return uDeep.rgb*.7+uTint.rgb*pow(s,5.)*.55+uSecond.rgb*max(0.,-d.y)*.12+uHot.rgb*pow(max(0.,d.y),10.)*.25+sun(p,d).rgb*.6;}

// What a wall looks like. x: how far from the camera, along the way of the light
vec3 wall(vec3 p,vec3 rd,vec3 n,vec4 o,float x,out float mirror){
  float ao=smoothstep(.0,.75,o.w);ao*=ao;
  vec3 to=normalize(uSun-p),k=mix(pal(clamp(o.x*1.5,0.,1.)),uSecond.rgb,smoothstep(.3,.9,o.z));
  float beat=waves(x-1.,13.,1.1,1.0);
  vec3 c=k*(max(0.,dot(n,to))*(.17+.42*uKick.y)+.03+.12*max(0.,dot(n,-rd))/(1.+.5*x*x)+.55*beat)*ao;
  // the large walls carry the cover, and thin lines of light run between them
  float large=exp(-sq(o.y/.022));
  c+=(cover(spot.xz*.5+.5)*1.1+.06*uAccent.rgb)*large*(.20+1.6*beat+.40*uKick.y);
  c+=mix(uTint.rgb,uAccent.rgb,step(.5,fract(floor(x)*.37+.2)))*exp(-sq(o.z/.012))*(.10+5.*beat+.5*uHat.x);
  mirror=(.10+.90*pow(1.-max(0.,dot(n,-rd)),4.))*mix(.25,1.,ao);
  return c;}

vec3 world(vec3 ro,vec3 rd,float t){
  vec4 o;float x=.03+.03*rnd(),glow=0.,id=-1.;int n=7;
  for(int i=0;i<100;i++){float h=map(ro+rd*x,n,o);if(h<.0009*x){id=1.;break;}glow+=.016*exp(-h*26.)/(1.+x);x+=h*.92;if(x>16.)break;}
  float far=dot(uSun-ro,uSunPose[2])/max(.05,dot(rd,uSunPose[2]));
  vec3 fogc=uDeep.rgb*.8+uTint.rgb*pow(max(0.,dot(rd,uSunPose[2])),10.)*(.10+.16*uKick.y);
  vec3 c;
  if(id<0.||x>far){c=sun(ro,rd).rgb+fogc;x=min(x,16.);}
  else{vec3 p=ro+rd*x;map(p,n,o);vec3 m=normal(p,.0011*x,n);float f;
    c=wall(p,rd,m,o,x,f);
    vec3 r=reflect(rd,m);p+=m*.004*x;float y=.02;vec4 q;bool hit=false;       // the halls are mirrors, too
    for(int i=0;i<34;i++){float h=map(p+r*y,5,q);if(h<.004*y){hit=true;break;}y+=h*1.05;if(y>7.)break;}
    vec3 l;if(hit){vec3 z=p+r*y;map(z,5,q);float g;l=wall(z,r,normal(z,.006*y,5),q,x+y,g)*1.3;}else l=sky(p,r);
    c+=min(l,vec3(6.))*f;
    c=mix(fogc,c,exp(-x*.15));}
  c+=(uTint.rgb*.5+uSecond.rgb*.5)*glow*(.35+1.3*uKick.x);
  return c;}
"""


class Fractal(World):
    name = "fractal"
    suits = dict(hard=0.5, broken=0.5, dark=0.5, wobble=0.6, half=0.3)
    sort = "flight"
    shots = 4
    orders = ((0, 1, 2, 3), (2, 0, 3, 1), (1, 3, 0, 2))
    brightest = 16.0
    film = Film(exposure=1.35, glow=0.20, spread=0.64, streak=0.12, vignette=0.38, vivid=1.12, contrast=0.38)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)
        self.shape = Spring(1.1, 0.30, 0.35)

    def begin(self, s):
        self.shape.jump(1.05)

    def way(self, s, ahead=0.0):
        """A point on the way through the halls. They are open at the height
        of 1, and the way bends from window to window."""
        z = 0.62 * s.travel + ahead + 20 * s.seed[0]
        a = 0.55 * math.sin(z * 0.61) + 0.35 * math.sin(z * 0.37 + 2)
        return a, z

    def camera(self, s):
        kind = self.position(s)
        a, z = self.way(s)
        b, y = self.way(s, 1.6)
        side = -1 if s.seed[2] < 0.5 else 1
        high = 1.0 + (0.0, -0.17, 0.15, 0.05)[kind] + 0.04 * math.sin(s.t * 0.8)
        roll = side * ((0.0, 0.5, -0.9, 1.5707963)[kind] + 0.16 * math.sin(s.drop_t * 0.7)) + 0.10 * side * s.shot_t
        fov = (74, 88, 66, 80)[kind]
        look = side * (0.0, 0.35, -0.25, 0.1)[kind]
        return Camera(at=(a, high, -z), to=(b + look, high + (0.0, 0.05, -0.12, 0.0)[kind], -y), fov=fov, roll=roll)

    def draw(self, s):
        base = (1.04, 1.16, 1.27, 1.10, 1.22, 1.33)[(int(6 * s.seed[3]) + s.shot) % 6]
        shape = self.shape.to(base + 0.10 * s.kick + 0.03 * math.sin(s.t * 0.7), s.dt)
        a, z = self.way(s)
        b, y = self.way(s, 1.6)
        d = math.hypot(b - a, y - z)
        f = ((b - a) / d, 0.0, -(y - z) / d)
        far = mix(9.5, 7.5, smooth(0.0, 6.0, s.shot_t))
        self.stage.draw(self.shader, uShape=shape, uSun=(a + f[0] * far, 1.0, -z + f[2] * far),
                        uSunPose=(-f[2], 0.0, f[0], 0.0, 1.0, 0.0, *f))
