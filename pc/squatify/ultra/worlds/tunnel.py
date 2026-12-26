"""A flight through the song itself: the walls of this tunnel are blocks that
rise and fall with the spectrum. What was heard a moment ago runs on ahead
into the distance, and every kick sends a ring of light after it. Another part
of it is made of video walls, and in between it goes faster than light.

At the end of the tunnel shines the ring with the cover, and the camera gets
there exactly when it is time for the next world.
"""

import math

from .base import Camera, Film, World

CODE = """
uniform float uEye,uPortal,uTwist,uN;       // where the camera and the end of the tunnel are
uniform int uPlace;                         // 1: video walls, 2: faster than light
const float R0=4.,LONG=1.9,HIGH=2.15,RUN=21.;

vec2 axis(float z){return vec2(2.6*sin(z*.052+uSeed.x*6.)+1.1*sin(z*.121),1.9*sin(z*.063+uSeed.y*6.)+.7*cos(z*.137));}

// How far a block reaches in. a: round the tunnel 0..1, z: along it
float level(float i,float j){
  float a=abs(fract((i+.5)/uN)*2.-1.),z=(j+.5)*LONG-uEye;
  float v=z>0.?specAgo(.02+.9*a*a,z*.030):spec(.02+.9*a*a);
  float rest=.10+.75*sq(h21(vec2(i,j)));
  return clamp(rest+1.5*sq(v)*(.45+.55*h21(vec2(j,i)))+.35*uKick.x*step(.75,h21(vec2(i+3.,j))),.05,HIGH);}

struct Hit{float t;vec3 q;vec3 n;float i,j,h;};

bool march(vec3 ro,vec3 rd,int most,inout Hit o,float far){
  float t=o.t,w=TAU/uN;
  for(int s=0;s<most;s++){
    vec3 p=ro+rd*t;vec2 c=p.xy-axis(p.z);float r=length(c),z=p.z;
    if(t>far)return false;
    float free_=R0-HIGH-.08-r;
    if(free_>.12){t+=free_*.9;continue;}
    float a=atan(c.y,c.x)+z*uTwist,i=floor(a/w),j=floor(z/LONG),h=level(mod(i,uN),j);
    vec3 l=vec3((a-(i+.5)*w)*r,R0-r,z-(j+.5)*LONG),b=vec3(r*w*.5-.035,h+1.,LONG*.5-.035);
    float d=box(l+vec3(0.,1.,0.),b-.05)-.05;
    float wall=min(r*w*.5-abs(l.x),LONG*.5-abs(l.z));
    if(d<.002*t+.001){
      vec2 e=vec2(.004,-.004);vec3 m=l+vec3(0.,1.,0.);
      vec3 n=normalize(e.xyy*box(m+e.xyy,b-.05)+e.yyx*box(m+e.yyx,b-.05)+e.yxy*box(m+e.yxy,b-.05)+e.xxx*box(m+e.xxx,b-.05));
      vec2 u=c/max(r,.01);
      o.t=t;o.q=vec3(l.x,l.y-h,l.z);o.i=mod(i,uN);o.j=j;o.h=h;o.n=normalize(vec3(-u*n.y+vec2(-u.y,u.x)*n.x,n.z));return true;}
    if(r>R0+.5)return false;
    t+=min(d*.86,max(wall,.0)+.03);
  }
  return false;}

float ringAt(int i){return uEye+2.5+RUN*uKicks[i].x;}
float ringsOn(vec3 p){                      // their light on the walls
  float s=0.;for(int i=0;i<6;i++){float a=uKicks[i].x;if(a>2.4)break;s+=uKicks[i].y*exp(-.8*a)*smoothstep(0.,.03,a)/(1.+sq((p.z-ringAt(i))/1.5));}return s;}
vec3 rings(vec3 ro,vec3 rd,float way){      // and themselves: the ring of the normal screen, sent off by every kick
  vec3 c=vec3(0.);
  for(int i=0;i<6;i++){float a=uKicks[i].x;if(a>2.4)break;
    float z=ringAt(i),t=(z-ro.z)/rd.z;if(t<0.||t>way+.5)continue;
    vec2 p=(ro+rd*t).xy-axis(z);float r=length(p),x=abs(atan(p.x,-p.y))/PI;
    float v=specAgo(x*.8,a),R=2.05+.10*sin(a*9.),e=exp(-.75*a)*uKicks[i].y*smoothstep(0.,.04,a);
    float w=.022+.0018*t;
    c+=(mix(uHot.rgb,pal(x),.25)*exp(-sq((r-R)/w))*7.+pal(.2+.8*x)*(exp(-abs(r-R)*6.)*.9+smoothstep(R+.9*v+.03,R+.9*v-.03,r)*step(R,r)*.8))*e;}
  return c;}

vec3 shade(Hit h,vec3 ro,vec3 rd,out vec3 n,out float F){
  float w=TAU/uN,a=abs(fract((h.i+.5)/uN)*2.-1.),z=(h.j+.5)*LONG;
  vec3 p=ro+rd*h.t;
  float r=R0-(h.q.y+h.h),half_=r*w*.5-.035,id=h21(vec2(h.i,h.j)+7.);
  vec3 tone=mix(pal(.10+.80*a),uAccent.rgb,step(.955,id));
  float v=z>uEye?specAgo(.02+.9*a*a,(z-uEye)*.030):spec(.02+.9*a*a);
  float edge=min(half_-abs(h.q.x),LONG*.5-.035-abs(h.q.z)),top=smoothstep(-.10,-.02,h.q.y);
  float lit=step(.62,id),run=ringsOn(p);
  n=h.n;F=fresnel(abs(dot(n,rd)),.05);
  // a thin line of light in some of them, as bright as their part of the spectrum
  vec3 c=tone*lit*top*smoothstep(.055,.025,abs(edge-.16))*(.05+6.*v*v*v+2.*run);
  // light from between the blocks
  c+=tone*exp(-max(0.,h.h+h.q.y)*1.7)*(1.-top)*(.10+1.2*v*v+1.6*run);
  // and what the rings and the end of the tunnel throw on them
  vec2 u=(p.xy-axis(p.z))/max(r,.1);
  vec3 warm=mix(tone,uTint.rgb,.45);
  c+=warm*run*(.10+.42*max(0.,dot(n,vec3(-u,0.)))+.30*max(0.,-n.z))*(1.+1.8*smoothstep(.10,.0,edge)*top);
  vec3 l=vec3(axis(uPortal),uPortal)-p;float d=length(l);
  c+=mix(coverSoft(vec2(.5)),uTint.rgb,.5)*max(0.,dot(n,l/d)+.25)*9./(5.+d)*.30*(.5+uKick.y);
  return c;}

vec3 portal(vec3 ro,vec3 rd){               // the end of the tunnel
  float t=(uPortal-ro.z)/rd.z;if(t<0.)return vec3(0.);
  vec2 p=(ro+rd*t).xy-axis(uPortal);float r=length(p)/(R0*.80);
  float a=abs(atan(p.x,-p.y))/PI,v=spec(a*.8);
  vec3 c=vec3(0.);
  if(r<.80)c=cover(vec2(-p.x,p.y)/(R0*.80)*.5/.80+.5)*(1.8+1.6*uKick.x);
  c+=uHot.rgb*exp(-sq((r-.84)/.030))*10.*(.6+uKick.x)+pal(a)*exp(-abs(r-.84-.15*v)*7.)*2.8*(.5+uKick.x+v);
  return c;}

// -------------------------------------------------------------- the video walls
const float PIPE=3.3,BAND=5.2;              // radius, and how long one picture is
vec2 bend(float z){return vec2(.1352*cos(z*.052+uSeed.x*6.)+.1331*cos(z*.121),.1197*cos(z*.063+uSeed.y*6.)-.0959*sin(z*.137));}
float pipe(vec3 ro,vec3 rd,float far){      // where a ray meets the wall: as far as it takes at least, again and again
  float t=.02;
  for(int i=0;i<22;i++){vec3 p=ro+rd*t;float d=PIPE-length(p.xy-axis(p.z));if(d<.004||t>far)break;
    t+=d/max(length(rd.xy-bend(p.z)*rd.z),.04)*.97;}
  return min(t,far);}
vec3 video(vec3 p,float way){               // what the wall shows there
  vec2 c=p.xy-axis(p.z);float a=atan(c.y,c.x),k=floor(p.z/BAND),y=p.z/BAND-k,h=h11(k*7.3+uSeed.x*50.);
  int kind=int(mod(k,4.));vec3 tone=mix(uTint.rgb,mix(uSecond.rgb,uAccent.rgb,step(.6,h)),step(.35,h)),o=vec3(0.);
  float edge=min(y,1.-y)*BAND,soft=.02+.004*way;y=(y-.5)*BAND/(BAND-.5)+.5;
  float turn=a+uTime.x*.5*(h>.5?1.:-1.)+h*TAU;
  if(kind==0){                              // the title, as often as it fits around
    float size=min(3.6,TAU*PIPE/(uWords.x+.35)),n=max(1.,floor(TAU*PIPE/(size*(uWords.x+.35)))),w=TAU*PIPE/n;
    float d=letters(vec2(mod(turn*PIPE,w)-.5*w,(.5-y)*(BAND-.5))/size)*size;
    o=mix(tone*.16,uHot.rgb*2.6,smoothstep(soft,-soft,d));}
  else if(kind==1){                         // the cover
    float n=5.,x=fract(turn/TAU*n);o=cover(vec2(x,1.-y))*2.4*step(.02,x)*step(x,.98);}
  else if(kind==2){                         // the spectrum, all around
    float n=56.,i=floor(fract(turn/TAU)*n),v=.06+.94*spec(abs(i/n*2.-1.)*.85),x=fract(fract(turn/TAU)*n)-.5;
    o=mix(tone,uHot.rgb,smoothstep(.4,1.,y))*3.*smoothstep(.40,.30,abs(x))*step(y,v)*step(.22,fract(y*17.));}
  else{                                     // arrows that show the way
    float x=abs(fract(turn/TAU*6.)-.5)*2.,s=fract(y*2.2+x*.9-uBeat.x*.5);o=mix(tone*2.2,uHot.rgb*2.6,step(.86,s))*step(.5,s);}
  o*=step(0.,y)*step(y,1.)*(.55+.95*uKick.x);
  float run=ringsOn(p);
  return o*(1.+1.2*run)+uHot.rgb*exp(-sq(edge/(.040+.004*way)))*(1.8+4.5*uKick.x)+uTint.rgb*run*.25;}
vec3 walls(vec3 ro,vec3 rd){
  float far=rd.z>.02?(uPortal-ro.z)/rd.z:60.,s=pipe(ro,rd,min(far,60.));
  vec3 p=ro+rd*s,mist=mix(uTint.rgb,coverSoft(vec2(.5)),.5),c;
  if(s>=min(far,60.)-.01)c=far<60.?portal(ro,rd):mist*.2;
  else{
    vec2 n=-normalize(p.xy-axis(p.z));vec3 r=reflect(rd,vec3(n,0.));
    c=video(p,s);p.xy+=n*.03;float q=pipe(p,r,30.),e=(uPortal-p.z)/max(r.z,.02);          // and it is polished
    c+=(q>=e?portal(p,r):video(p+r*q,s+q))*(.05+.8*pow(1.-max(dot(-rd.xy,n),0.),5.));}
  float to=max(0.,dot(rd,normalize(vec3(axis(uPortal),uPortal)-ro)));
  return mix(c,mist*(.12+.35*uKick.y),1.-exp(-max(s-1.5,0.)*.026))+rings(ro,rd,s)+uHot.rgb*pow(to,60.)*.3*(.4+uKick.x);}

// ------------------------------------------------------------ faster than light
vec3 warp(vec3 ro,vec3 rd){
  vec3 to=normalize(vec3(axis(uPortal),uPortal)-ro),x=normalize(cross(vec3(0.,1.,0.),to)),y=cross(to,x);
  vec3 d=vec3(-dot(rd,x),dot(rd,y),dot(rd,to));float r=length(d.xy),a=atan(d.y,d.x),fast=1.+2.6*uKick.x+.5*uKick.y;
  vec3 c=uDeep.rgb*.4+coverSoft(d.xy*.4+.5)*exp(-r*2.2)*(.12+.5*uKick.y);
  if(d.z<.02)return c;
  for(int i=0;i<9;i++){                     // stars in shells around the way, drawn out into lines
    float f=float(i),R=.55*pow(1.42,f),z=R*d.z/max(r,1e-3),n=floor(26.+f*13.),w=a/TAU*n+f*.37+uTime.x*.12*(mod(f,2.)*2.-1.),j=floor(w);
    vec3 h=h23(vec2(mod(j,n),f*7.+3.));
    float far=34.+20.*h.y,s=mod(z+uEye*(1.1+.5*h.x)+h.z*far,far),long_=(1.4+3.*h.y)*fast;
    float line=smoothstep(0.,.12*long_,s)*smoothstep(long_,.3*long_,s),q=(w-j-.5)*r*TAU/n*d.z;       // how far beside it
    float wide=.0016+.0026*h.x+.0009*fast;
    c+=mix(pal(h.y),uHot.rgb,.25+.5*h.x*h.x)*line*exp(-sq(q/wide))*step(.38,h.x)*3.2*exp(-z*.012)*(.6+1.1*uKick.y);}
  float R=.050+.055*(1.-exp(-uShot.y*1.5))+.030*uKick.x,p=r/d.z/R;           // where it leads to
  vec2 u=d.xy/d.z/R;float v=spec(abs(atan(u.x,-u.y))/PI*.8);
  if(p<1.)c=coverLod(u*.5+.5,2.)*(1.6+1.6*uKick.x);
  c+=uHot.rgb*exp(-sq((p-1.05)/.07))*7.*(.5+uKick.x)+mix(uTint.rgb,uHot.rgb,.2)*exp(-max(p-1.,0.)*1.3)*(.30+1.2*uKick.x+v);
  // the shock of every kick
  for(int i=0;i<4;i++){float g=uKicks[i].x;if(g>1.)break;c+=mix(uTint.rgb,uHot.rgb,.5)*uKicks[i].y*exp(-4.*g-sq((r/d.z-.08-2.6*g*g-.7*g)/(.02+.10*g)))*2.2;}
  return c;}

vec3 world(vec3 ro,vec3 rd,float t){
  if(uPlace==1)return walls(ro,rd);
  if(uPlace==2)return warp(ro,rd);
  float far=min(70.,rd.z>.02?(uPortal-ro.z)/rd.z:70.);
  Hit h;h.t=.05;vec3 c=vec3(0.),n;float F,way=far;
  vec3 mist=mix(uTint.rgb,coverSoft(vec2(.5)),.5);
  if(march(ro,rd,80,h,far)){
    way=h.t;c=shade(h,ro,rd,n,F);
    // wet and black: it mirrors the other blocks, the rings and the end
    vec3 p=ro+rd*h.t,r=reflect(rd,n);r=normalize(r+vec3(.012,.012,.05)*(vec3(rnd(),rnd(),rnd())-.5));
    Hit g;g.t=.06;vec3 m;float f2,w2=24.;vec3 l=vec3(0.);
    if(march(p+n*.02,r,26,g,24.)){l=shade(g,p,r,m,f2);w2=g.t;}
    else if(r.z>0.)l=portal(p,r);
    if(r.z>.05)l+=rings(p,r,w2);
    c+=l*(F*.95+.06);
  }else c=portal(ro,rd);
  // haze, bright towards the end of the tunnel
  float fogged=1.-exp(-way*.034),to=max(0.,dot(rd,normalize(vec3(axis(uPortal),uPortal)-ro)));
  c=c*(1.-.8*fogged)+mist*fogged*(.10+.22*uKick.y+.34*pow(to,10.)*(.5+uKick.y));
  c+=rings(ro,rd,way);
  c+=uHot.rgb*pow(to,60.)*.35*(.4+uKick.x)*(R0*6./max(4.,uPortal-ro.z));
  return c;
}
"""


class Tunnel(World):
    name = "tunnel"
    suits = dict(four=0.8, bright=0.4, hard=0.5, vocal=0.2, wobble=0.2)
    sort = "flight"
    shots = 4
    shutter = 0.7
    orders = ((0, 1, 2, 3), (1, 2, 3, 0), (2, 3, 1, 0))
    film = Film(exposure=1.05, glow=0.17, spread=0.64, streak=0.10, vignette=0.45, vivid=1.15, contrast=0.35)
    PACE = 13.0             # units per second of travel

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)

    def begin(self, s):
        self.start = s.travel
        self.sides = float((14, 18, 22)[int(s.seed[2] * 2.99)])
        self.twist = (0.0, 0.02, -0.03)[int(s.seed[3] * 2.99)]
        self.end = None

    def _eye(self, s):
        return (s.travel - self.start) * self.PACE

    @staticmethod
    def _axis(z, seed):
        return (2.6 * math.sin(z * 0.052 + seed[0] * 6) + 1.1 * math.sin(z * 0.121),
                1.9 * math.sin(z * 0.063 + seed[1] * 6) + 0.7 * math.cos(z * 0.137))

    def camera(self, s):
        z = self._eye(s)
        kind = self.position(s)
        x, y = self._axis(z, s.seed)
        ahead = self._axis(z + 9, s.seed)
        lean = (ahead[0] - x) * 0.10
        a = s.t * 0.5 + s.seed[2] * 6
        if kind == 1:               # between the video walls
            return Camera(at=(x + 0.5 * math.cos(a), y + 0.5 * math.sin(a), z), to=(ahead[0], ahead[1], z + 9), fov=92,
                          roll=0.35 * math.sin(a) - lean * 2.4)
        if kind == 2:               # faster than light: a wider lens on every kick
            return Camera(at=(x, y, z), to=(ahead[0], ahead[1], z + 9), fov=70 + 26 * s.kick, roll=0.5 * s.shot_t)
        if kind == 3:               # spinning
            return Camera(at=(x, y, z), to=(ahead[0], ahead[1], z + 9), fov=108, roll=s.t * 1.1)
        x, y = x + 0.4 * math.cos(a * 0.7), y - 0.5 + 0.3 * math.sin(a)
        return Camera(at=(x, y, z), to=(ahead[0], ahead[1], z + 9), fov=76, roll=-lean * 2.4)

    def draw(self, s):
        z = self._eye(s)
        left = max(0.0, (s.length - s.beats) / s.extra["bps"])
        # The end comes closer so that it is reached in time.
        goal = z + 1.5 + min(17.0, 2 + left * self.PACE * 1.6)
        self.end = goal if self.end is None else self.end + (goal - self.end) * (1 - math.exp(-s.dt * 3)) \
            if self.end - z > 4 else goal
        self.stage.draw(self.shader, uEye=z, uPortal=max(self.end, z + 1.5), uTwist=self.twist, uN=self.sides,
                        uPlace=self.position(s))
