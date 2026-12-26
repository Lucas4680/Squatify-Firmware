"""Deep under water, where everything makes its own light.

Hundreds of jellyfish all beat with the drums: every kick runs through the
swarm as a wave of light. Among them swims a whale with the title of the song
glowing on its side. And whoever looks up sees the cover, because from below
the whole sky fits into one bright circle on the waves.
"""

import math

import numpy as np

from ...motion import mix
from .base import Camera, Film, World

CODE = """
uniform vec3 uWhale;uniform mat3 uBody;         // where the whale is, and its directions: forward, up, side
uniform float uSwim,uRise;                      // how far it has swum, how far the jellyfish have risen
uniform vec2 uName;                             // size of the title on its side, and where
const float TOP=15.;                            // height of the surface
const vec3 CELL=vec3(3.8,5.0,3.8);              // every jellyfish has so much room
const vec3 SUN=vec3(.17,.955,-.24);

float pulse(float late){float s=0.;for(int i=0;i<5;i++){float a=uKicks[i].x-late;if(a>1.6)break;if(a>0.)s+=uKicks[i].y*exp(-4.2*a)*(1.-exp(-34.*a));}return min(s,1.25);}

// ------------------------------------------------------------------ the water
vec3 water(vec3 d){float g=.5+.5*d.y;return mix(uDeep.rgb*.30,uTint.rgb*.20+uSecond.rgb*.05,g*g*g)*(1.+.30*uKick.y)+uSecond.rgb*.045*sq(1.-g);}
float shafts(vec3 d,float t){                   // beams of light from the surface
  float z=dot(d,SUN);vec2 q=normalize((d-SUN*z).xz+1e-5);
  float a=fog(vec3(q*.62,t*.021)),b=fog(vec3(q*1.55+.3,t*.034+.5));
  return smoothstep(.42,.72,a*.62+b*.45)*exp(-2.1*(1.-z));}
vec3 surface(vec3 ro,vec3 rd,float t){
  float s=(TOP-ro.y)/rd.y;vec2 p=(ro+rd*s).xz;const float e=.05;
  #define WAVE(P) (fog(vec3((P)*.045,t*.05))*2.6+fog(vec3((P)*.13+.4,t*.09))*.8)
  float w=WAVE(p);vec2 g=vec2(WAVE(p+vec2(e,0.))-w,WAVE(p+vec2(0.,e))-w)/e*.18;
  float d=length(p);                            // every kick is a ring on the water
  for(int i=0;i<5;i++){float a=uKicks[i].x;if(a>2.5)break;float x=(d-11.*a)/1.1;g+=p/max(d,.1)*x*exp(-x*x-1.1*a)*.42*uKicks[i].y;}
  vec3 n=normalize(vec3(g.x,1.,g.y)),mirror=water(reflect(rd,n)),c;
  for(int i=0;i<3;i++){                         // red, green and blue are bent differently
    vec3 r=refract(rd,-n,1.322+.011*float(i));
    if(r==vec3(0.))c[i]=mirror[i];
    else{float f=fresnel(r.y,.02);c[i]=mix((cover(.5+.49*r.xz)*2.1+uHot.rgb*.05)[i]*(.75+.45*uKick.y),mirror[i],f);}}
  return mix(water(rd),c,exp(-s*.020));}

// -------------------------------------------------------------- the jellyfish
// Distance to the bell, the thin threads and the thick arms. c: how far it is contracted.
vec3 jelly(vec3 p,float c,float dice,float t){
  float y=p.y,r=length(p.xz),A=mix(.56,.40,c),B=y>0.?mix(.32,.48,c):mix(.62,.34,c);
  float f=(length(vec2(r/A,y/B))-1.)*min(A,B);
  float bell=max(abs(f)-.006,-.15-.05*c+.028*sin(atan(p.z,p.x)*12.+dice*40.)-y);
  float l=max(0.,-y),ph=dice*50.;vec2 q=p.xz+.17*l*vec2(sin(3.1*y+2.1*t+ph),cos(2.6*y+1.7*t+ph*1.7));
  float id,b=turnto(q,10.,id);r=length(q);
  float thin=max(length(vec2(r*cos(b)-A*.95*(1.-.24*l),r*sin(b)))-.003,max(y+.10,-y-.95-.5*h11(id+ph)));
  b=turnto(q,4.,id);
  float arm=max(length(vec2(r*cos(b)-.06-.05*l,r*sin(b)*.6))-.030-.014*sin(y*21.-t*3.+id*2.),max(y+.02,-y-.55-.4*h11(id+ph+7.)));
  return vec3(bell,thin,arm);}

vec3 swarm(vec3 ro,vec3 rd,float t,float far,inout float clear){
  vec3 all=vec3(0.);ro.y-=uRise;
  vec3 i=floor(ro/CELL),s=sign(rd),inv=1./rd,next=((i+max(s,0.))*CELL-ro)*inv,go=abs(CELL*inv);
  for(int n=0;n<15;n++){
    vec3 h=h33(i+31.),mid=(i+.5)*CELL+(h-.5)*vec3(.9,.9,.9);
    vec3 w=(mid+vec3(0.,uRise,0.)-uWhale)*uBody;
    float size=.72+.60*h.y*h.y,dice=h31(i+5.);
    // Plankton
    for(int k=0;k<2;k++){vec3 q=(i+h33(i*3.1+float(k)*7.7))*CELL-ro;float a=dot(q,rd);
      if(a>.3&&a<far){float wide=.004+.0021*a,d=length(q-rd*a);all+=pal(h[k]*.6)*exp(-sq(d/wide))*sq(.012/wide)*(.6+3.*pulse(a*.05))*exp(-a*.10);}}
    if(dice<.72&&(abs(w.x)>8.2||abs(w.y)>2.6||abs(w.z)>4.6)){
      vec3 c=mid-vec3(0.,.40*size,0.);vec2 b=hitBall(ro,rd,c,1.10*size);
      if(b.y>0.&&b.x<far&&length(mid-ro)>1.5){
        float beat=pulse(length(mid.xz)*.035),x=max(b.x,0.);
        x+=.05*rnd();vec3 bell=h.x>.68?uAccent.rgb:pal(h.z*.62),light=vec3(0.);float solid=0.;
        for(int k=0;k<26;k++){
          vec3 q=(ro+rd*x-mid)/size;q.y-=.16*beat;
          vec3 d=jelly(q,beat*.85,dice,t);float e=min(min(abs(d.x),d.y),d.z),go_=clamp(e*.75,.022,.3);
          float a=atan(q.z,q.x),lines=.35+.9*pow(abs(cos(a*8.)),18.);
          float shell=exp(-max(d.x,0.)*46.)*go_*step(-.4,q.y);
          light+=bell*shell*(1.9*lines+1.2*smoothstep(.05,-.16,q.y));
          light+=mix(bell,uHot.rgb,.35)*exp(-max(d.y,0.)*90.)*go_*2.6*exp(q.y*.9);
          light+=mix(bell,uAccent.rgb,.6)*exp(-max(d.z,0.)*60.)*go_*2.0;
          // Its organs: four small rings
          vec2 f=fold(q.xz,4.)-vec2(.165,0.);light+=mix(uHot.rgb,uAccent.rgb,.4)*exp(-abs(length(vec3(f,(q.y-.10)*1.5))-.075)*70.)*go_*4.2;
          solid+=shell*1.6;x+=go_*size;if(x>min(b.y,far))break;}
        float air=exp(-max(b.x,0.)*.085);
        all+=clear*light*(.55+3.6*beat)*air;clear*=exp(-solid);}}
    float at=min(next.x,min(next.y,next.z));if(at>far)break;
    if(next.x==at){i.x+=s.x;next.x+=go.x;}else if(next.y==at){i.y+=s.y;next.y+=go.y;}else{i.z+=s.z;next.z+=go.z;}
  }
  return all;}

// ------------------------------------------------------------------ the whale
float egg(vec3 p,vec3 r){float a=length(p/r),b=length(p/(r*r));return a*(a-1.)/max(b,1e-4);}
float lips(float x){return -.20-.105*(7.1-x)-.5*sq(max(0.,4.9-x));}                    // height of its mouth
float wave(float x){return (.05+.0105*sq(max(0.,2.6-x)))*sin(.42*x+uSwim);}
float whale(vec3 p){                            // in its own space: x is forward, 14 long
  p.y-=wave(p.x);vec3 q=vec3(p.xy,abs(p.z));
  float h=clamp((.6-p.x)/6.8,0.,1.),d=length(vec3(p.x-.6+6.8*h,p.yz))-mix(1.42,.20,pow(h,.85));
  d=smin(d,egg(p-vec3(1.9,0.,0.),vec3(4.6,1.66,1.58)),1.);
  // The head: a flat upper jaw, and a lower one that is wider and full of pleats
  d=smin(d,egg(p-vec3(4.55,-.02,0.),vec3(2.75,.80,1.00)),.45);
  d=smin(d,egg(p-vec3(4.45,-.52,0.),vec3(2.55,.92,1.20)),.16);
  if(d>3.6)return d-3.2;
  if(p.x>4.0&&d<.3){
    d+=.075*exp(-sq((p.y-lips(p.x))/.045))*smoothstep(4.0,4.4,p.x);
    vec2 g=vec2(p.x*2.1,q.z*3.1),k=fract(g)-.5;                                          // knobs on its snout
    d-=.05*smoothstep(.34,.0,length(k))*step(lips(p.x)+.12,p.y)*step(.35,h21(floor(g)))*smoothstep(4.6,5.2,p.x)*smoothstep(.80,.62,q.z);}
  // the long fins
  vec3 f=q-vec3(2.5,-.72,1.18);f.yz*=rot(.42+.30*sin(uSwim*.5));f.xz*=rot(-.52);
  float k=f.z/4.2;d=smin(d,egg(f-vec3(.10*sin(k*5.)-.25*k*k,0.,2.05),vec3(.60-.20*k+.05*sin(f.z*7.)*step(0.,f.x),.11,2.2)),.22);
  // the tail
  f=q-vec3(-6.35,0.,0.);f.xy*=rot(-.42*cos(.42*-6.35+uSwim));f.x+=.42*f.z+.10*exp(-f.z*f.z*30.)*-1.;
  d=smin(d,egg(f-vec3(-.30,0.,1.05),vec3(.62-.12*f.z,.075,1.45)),.25);
  d=smin(d,egg(vec3(p.x+2.2+.5*(p.y-1.1),p.y-1.08,p.z),vec3(.62,.46,.09)),.25);
  return d*.86;}
float swim(vec3 ro,vec3 rd,float far){          // ro, rd: in its space
  vec2 b=hitBox(ro,rd,vec3(-.3,-.1,0.),vec3(8.2,3.6,5.8));if(b.y<0.||b.x>far)return -1.;
  float t=max(b.x,.02);b.y=min(b.y,far);
  for(int i=0;i<60;i++){float d=whale(ro+rd*t);if(d<.0016*t+.002)return t;t+=d;if(t>b.y)break;}
  return -1.;}
vec3 skin(vec3 p,vec3 q,vec3 rd,float t){       // p: in the world, q: in its space
  vec2 e=vec2(.012,-.012);
  vec3 m=normalize(e.xyy*whale(q+e.xyy)+e.yyx*whale(q+e.yyx)+e.yxy*whale(q+e.yxy)+e.xxx*whale(q+e.xxx)),n=uBody*m;
  float up=max(0.,.35+.65*n.y),c=max(0.,dot(n,-rd));q.y-=wave(q.x);
  // Light that the waves have gathered
  float net=pow(clamp(fog4(vec3(p.xz*.055,t*.035)).g*1.12+fog4(vec3(p.xz*.09+.4,t*.05)).g*.35,0.,1.),6.);
  vec3 o=uDeep.rgb*.35+uTint.rgb*(.030+.16*up*up+1.1*net*max(0.,n.y))*(1.+.5*uKick.y);
  float low=q.x>4.2?lips(q.x)-q.y:-.35-q.y;                                              // the pleats of its throat
  float belly=smoothstep(.02,.35,low)*smoothstep(-.6,.8,q.x)*step(abs(q.z),1.75);
  o*=1.+belly*(1.3+1.1*sin(atan(q.z,-q.y-.1)*40.));
  o+=water(reflect(rd,n))*fresnel(c,.03)*1.6;
  o+=(uTint.rgb+uHot.rgb*.3)*pow(1.-c,3.5)*(.06+.30*up);                                // light from above around the edge
  float run=waves(7.-q.x,13.,1.1,.9);           // a kick runs from its head to its tail
  // Lines of small lights
  float a=atan(abs(q.z),q.y)*2.6;
  for(int i=0;i<2;i++){vec2 g=vec2(q.x*(2.1+float(i)*1.3)+float(i)*3.,a*(2.+float(i))+.35*sin(q.x*.9+float(i)*2.)),id=floor(g),z=h22(id+float(i)*17.);
    float d=length((fract(g)-.5-(z-.5)*.5)*vec2(1.,.8)),big=mix(.03,.12,z.x*z.y*z.y);
    float on=step(.45,h21(id+3.))*smoothstep(7.2,5.6,q.x)*step(abs(q.z),1.9);
    o+=mix(uAccent.rgb,uHot.rgb,z.y)*on*smoothstep(big,big*.35,d)*(.35+.25*sin(uTime.x*2.+z.x*40.)+3.4*run);}
  // The title
  float side=q.z>0.?1.:-1.,l=letters(vec2((q.x-uName.y)*side,q.y-.10)/uName.x)*uName.x;
  if(abs(m.z)>.25&&abs(q.z)<2.){
    float in_=smoothstep(.03,-.03,l);o=mix(o,uDeep.rgb*.2,.6*smoothstep(.5,0.,l));
    o+=uHot.rgb*in_*(.95+1.5*run+.7*uKick.x)+uTint.rgb*exp(-max(l,0.)*5.)*(.10+.5*run);}
  // The eye
  float d=length(vec3(q.x-4.35,q.y+.42,abs(q.z)-1.24));o=mix(o,uHot.rgb*(.8+uKick.x),smoothstep(.11,.07,d));o*=1.-.8*smoothstep(.20,.13,d)*smoothstep(.07,.11,d);
  return o;}

vec3 world(vec3 ro,vec3 rd,float t){
  float far=34.,clear=1.;
  vec3 a=(ro-uWhale)*uBody,b=rd*uBody;float s=swim(a,b,far);
  vec3 c;
  if(s>0.){c=skin(ro+rd*s,a+b*s,rd,t);c=mix(water(rd)+uTint.rgb*.35*shafts(rd,t),c,exp(-s*.045));far=s;}
  else{c=rd.y>.03?surface(ro,rd,t):water(rd);c+=uTint.rgb*.55*shafts(rd,t)*(1.+.6*uKick.y);}
  vec3 light=swarm(ro,rd,t,min(far,30.),clear);
  return c*clear+light;
}
"""


class Deep(World):
    name = "deep"
    suits = dict(calm=0.9, vocal=0.8, half=0.5, dark=0.4, broken=0.2, four=0.2, hard=-0.3)
    sort = "place"
    shots = 4
    orders = ((0, 2, 1, 3), (1, 2, 0, 3), (2, 0, 3, 1))
    film = Film(exposure=1.15, glow=0.20, spread=0.62, streak=0.05, vignette=0.35, vivid=1.18, contrast=0.35)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)

    def _whale(self, s):
        """Where it is, and where it swims to."""
        q, side = s.shot_t, -1 if s.seed[2] < 0.5 else 1
        kind = self.position(s)
        if kind == 0:               # far away, behind the swarm
            at, yaw, pitch = (side * (-7.5 + 2.2 * q), 3.4 + 0.2 * q, -15.0), 0.12, 0.08
        elif kind == 1:             # above, against the light
            at, yaw, pitch = (side * (-5.5 + 2.9 * q), 1.6, -0.6 + 0.5 * q), -0.20, 0.03
        elif kind == 2:             # right next to you
            at, yaw, pitch = (side * (-1.9 + 1.5 * q), -0.1, -7.9), 0.06, 0.03
        else:                       # it comes towards you
            at, yaw, pitch = (side * (-6.2 + 1.7 * q), 0.55 + 0.1 * q, -8.6 + 1.3 * q), -0.62, -0.05
        c, d = math.cos(yaw), math.sin(yaw)
        forward = np.array([side * c * math.cos(pitch), math.sin(pitch), -d * math.cos(pitch)])
        across = np.cross(forward, [0.0, 1.0, 0.0])
        across /= np.linalg.norm(across)
        return at, forward, np.cross(across, forward), across

    def camera(self, s):
        kind, q = self.position(s), s.shot_t
        side = -1 if s.seed[2] < 0.5 else 1
        push = 1 - math.exp(-0.6 * q)
        if kind == 0:               # among the jellyfish
            return Camera(at=(side * 0.9 * math.sin(0.3 * q), -0.6 + 0.35 * q, 6.4 - 1.6 * push), to=(side * 0.6, 1.3 + 0.2 * q, -2),
                          fov=58, roll=0.05 * side, lens=0.03, focus=6.5)
        if kind == 1:               # looking up
            a = 0.10 * side * math.sin(0.5 * q)
            return Camera(at=(0, -7.4 + 1.3 * push, 0), to=(0.6 * side, 8, 0.4), up=(math.sin(a), 0, math.cos(a)), fov=mix(92, 84, push))
        if kind == 2:
            return Camera(at=(side * 0.2 * q, 0.5 - 0.2 * push, 0.9 - 0.5 * push), to=(side * 0.25 * q, 0.05, -7.9), fov=48, roll=-0.05 * side)
        return Camera(at=(side * (1.6 - 0.2 * q), 0.35, 0.8), to=(side * (-1.5 + 0.7 * q), 0.35, -7), fov=58, roll=0.06 * side)

    def draw(self, s):
        at, forward, up, across = self._whale(s)
        body = np.stack([forward, up, across], 1)
        width = self.stage.letters.words[0]
        size = min(5.6 / width, 1.75)
        self.stage.draw(self.shader, uWhale=tuple(map(float, at)), uBody=tuple(map(float, body.T.flatten())),
                        uSwim=1.6 * s.t + 0.35 * s.travel, uRise=0.12 * s.travel + 0.1 * s.t, uName=(size, 1.7))
