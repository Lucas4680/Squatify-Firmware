"""A black hole. The record turns into the glowing disc around it, the title
circles it, and the cover shines from behind, bent into a ring by gravity.

The rays really follow the curved space around a black hole: that is where the
bright ring and the disc's far side, seen above and below the hole, come from.
"""

import math

from ...motion import mix, smooth
from .base import Camera, Film, World

CODE = """
uniform float uMass,uJet,uText;
uniform vec3 uCoverAt;
const float IN=2.7,OUT=13.;

vec3 sky(vec3 d){
  vec3 c=uDeep.rgb*.25;
  vec4 n=fog4(d*.33+uSeed.x),m=fog4(d*.71+.4);
  float cloud=smoothstep(.45,.95,n.r+.5*(m.g-.4));
  c+=mix(uPal[5].rgb,uPal[3].rgb,m.r)*cloud*cloud*(.35+.9*uKick.y);
  // stars
  for(int k=0;k<2;k++){
    vec3 p=d*(k==0?38.:75.);vec3 i=floor(p);vec3 r=h33(i+float(k)*31.);
    vec3 q=fract(p)-.2-.6*r;float s=max(0.,1.-length(q)*(k==0?5.5:4.));
    c+=mix(uHot.rgb,pal(r.y),.5)*s*s*step(.80,r.z)*(k==0?5.:2.2)*(.7+.6*uHat.x);
  }
  // the cover, a square light far behind
  vec3 f=normalize(uCoverAt),x=normalize(cross(vec3(0,1,0),f)),y=cross(f,x);
  float z=dot(d,f);if(z>0.){vec2 q=vec2(dot(d,x),dot(d,y))/z/.36;vec2 a=abs(q);
    if(max(a.x,a.y)<1.)c=mix(c,cover(vec2(.5-.5*q.x,.5+.5*q.y))*(1.6+2.2*uKick.x),smoothstep(1.,.97,max(a.x,a.y)));}
  return c;
}

// The glowing gas at p. a: how much it hides of what is behind.
vec3 disc(vec3 p,vec3 d,out float a){
  float R=length(p.xz);a=0.;
  float thick=.10+.035*R,h=p.y/thick;
  if(R<IN*.8||R>OUT*1.15||abs(h)>2.6)return vec3(0.);
  float an=atan(p.z,p.x),w=2.6/pow(R,1.5)*4.2;
  float edge=smoothstep(IN*.82,IN*1.12,R)*(1.-smoothstep(OUT*.72,OUT*1.12,R));
  // It turns faster on the inside. Two copies take turns, so it never winds up.
  float n=0.;float T=uTime.x*.16;
  for(int k=0;k<2;k++){float u=fract(T+float(k)*.5),g=an-w*(u-.5)*6.25;
    vec3 q=vec3(cos(g)*R,sin(g)*R,R*.6)*.062;vec4 f=fog4(vec3(q.xy,R*.11+float(k)*.37+p.y*.1));
    n+=(f.r*.9+f.g*.6)*(1.-abs(2.*u-1.));}
  float groove=.55+.45*sin(R*21.+sin(R*5.)*2.);                       // the record it once was
  float x=clamp((R-IN)/(OUT-IN),0.,1.);
  float s=specAgo(.02+.5*x*x,x*.9);                                   // sound travels outwards in it
  float beat=waves(R-IN,17.,.75,1.6);
  float lanes=smoothstep(.15,.85,.5+.5*sin(R*2.6-uTime.x*.8+3.*n));
  float dens=edge*exp(-h*h)*smoothstep(.42,1.20,n*(.55+.6*lanes)+.35*s+.5*beat);
  // Gas that comes towards us is brighter and hotter.
  vec3 v=normalize(vec3(-p.z,0,p.x))*sqrt(.5/max(R-1.,.3));
  float shift=sqrt(1.-dot(v,v))/(1.+dot(v,d))*sqrt(max(0.,1.-1./R));
  float heat=(1.02*exp(-3.6*x)+.20)*(.50+.40*groove+.7*s+1.5*beat+.30*uKick.x)*(.35+.65*lanes)*shift;
  a=dens*.9;
  return (blaze(heat*1.05)+pal(.25+.75*x)*.05*lanes)*shift*shift*dens*3.4;
}

// The title on a ring around it.
vec3 text(vec3 p,vec3 d,float R,float T){
  float an=atan(p.z,p.x)+uTime.x*.42,h=1.25;
  float round_=TAU*R/h,one=uWords.x+.9,n=max(1.,floor(round_/one)),w=round_/n;
  vec2 q=vec2(mod(-an/TAU*round_,w)-w*.5,p.y/h);
  float e=letters(q)*h;
  float on=smoothstep(.02,-.02,e),glow=exp(-max(e,0.)*7.);
  return (mix(uHot.rgb,uAccent.rgb,.35)*on*(3.2+5.*uKick.x)+uAccent.rgb*glow*.30*(1.+2.*uKick.x))*uText;
}

vec3 world(vec3 ro,vec3 rd,float t){
  vec3 p=ro,v=rd,c=vec3(0.);float see=1.;
  vec3 L=cross(p,v);float h2=dot(L,L)*uMass,R0=9.2;
  // Skip the empty space in front.
  float b=dot(p,v),far=dot(p,p)-b*b;
  if(dot(p,p)>1000.){float s=-b-sqrt(max(0.,900.-far));if(far<900.&&s>0.)p+=v*s;}
  bool lost=false;
  for(int i=0;i<150;i++){
    float r2=dot(p,p),r=sqrt(r2);
    if(r<1.02){lost=true;break;}
    if(r>32.&&dot(p,v)>0.)break;
    float near=abs(p.y)/(.10+.035*length(p.xz));
    float s=min(.085*r+.02,.16+.22*max(near-1.,0.)+.02*r);if(i==0)s*=rnd();
    vec3 q=p+v*s;
    v=normalize(v-1.5*h2*p/(r2*r2*r)*s);
    float a;vec3 g=disc(q,v,a);
    c+=see*g*s;see*=exp(-a*s*2.6);
    // jets
    float rh=length(q.xz),up=abs(q.y);
    if(uJet>.003&&rh<1.6+.12*up){float w=.16+.055*up;float j=exp(-sq(rh/w))*smoothstep(.8,2.,up)*exp(-up*.075);
      c+=see*mix(uAccent.rgb,uHot.rgb,.3)*j*(.2+sq(fog(vec3(q.xz*.2,up*.05-uTime.x*1.7)))*2.6)*uJet*s*1.7;}
    if(uText>.003&&abs(q.y)<1.1){float A=length(p.xz)-R0,B=length(q.xz)-R0;if(A*B<0.){vec3 l=text(mix(p,q,A/(A-B)),v,R0,t);c+=see*l;see*=1.-.85*smoothstep(1.5,3.,dot(l,vec3(1.)));}}
    p=q;if(see<.01)break;
  }
  if(!lost)c+=see*sky(v);
  return c;
}
"""


class Singularity(World):
    name = "singularity"
    suits = dict(hard=0.7, half=0.8, dark=0.8, wobble=0.5, calm=0.3)
    sort = "object"
    shots = 4
    bars = 2
    orders = ((0, 1, 2, 3), (3, 2, 0, 1), (2, 1, 3, 0))
    film = Film(exposure=0.95, glow=0.15, spread=0.66, streak=0.12, vignette=0.45, vivid=1.18, contrast=0.40)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)

    def camera(self, s):
        q = s.shot_t
        push = 1 - math.exp(-0.35 * q)
        a = s.seed[0] * 6.28 + s.t * 0.16
        kind = self.position(s)
        if kind == 0:           # low over the disc
            r, y, roll, fov = mix(19, 15.5, push), 2.1 + 0.5 * math.sin(s.t * 0.5), 0.18, 50
        elif kind == 1:         # from above, like a record
            r, y, roll, fov = mix(12, 14, push), 13.5, -0.35 + 0.25 * s.t * 0.3, 60
        elif kind == 2:         # skimming the gas
            r, y, roll, fov = mix(15.5, 11.0, push), 1.0, -0.34, 66
        else:                   # far away, everything in the picture
            r, y, roll, fov = mix(27, 22, push), 5.6, -0.12, 44
        at = (r * math.cos(a), y, r * math.sin(a))
        to = (0, 0.15, 0) if kind != 2 else (0, 0.6, 0)
        return Camera(at=at, to=to, fov=fov - 5 * s.kick, roll=roll)

    def draw(self, s):
        a = s.seed[0] * 6.28 + s.t * 0.16 + 3.14 + 0.32 * math.sin(s.t * 0.55 + s.seed[2] * 6)
        self.stage.draw(self.shader, uMass=1.0 + 0.22 * s.kick, uJet=0.25 + 1.6 * s.snare + 0.4 * s.power,
                        uText=smooth(0.3, 1.2, s.beats), uCoverAt=(math.cos(a), -0.10, math.sin(a)))
