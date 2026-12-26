"""A black magnetic liquid. Every kick sends a wave of spikes over it, the
spectrum keeps it moving, drops come loose on the snares and fall back, and
then all of it melts into the title of the song. Elsewhere there is a whole sea
of it: its spikes are as high as the last seconds of the music were loud.
"""

import math

from ...motion import Spring, clamp, mix
from .base import Camera, Film, World

CODE = """
uniform float uForm,uSpin,uApart,uScale;        // 0 a ball, 1 the title; how far the drops are out; size of the title
uniform vec3 uPole;                             // the spikes stand around it
uniform int uPlace;                             // 1 is the sea, 2 the cover made of spikes
uniform float uGo;                              // how far the camera has flown over it
const float R0=1.60,GAP_=.275,POOL=-2.55;

float spikes(vec3 n,out float tall){            // how far they stick out in the direction n
  float th=acos(clamp(dot(n,uPole),-1.,1.));
  vec3 x=normalize(cross(uPole,vec3(.31,.23,.92))),y=cross(uPole,x);
  float ph=atan(dot(n,y),dot(n,x)),k0=floor(th/GAP_+.5),s=0.;tall=0.;
  for(int j=-1;j<=1;j++){
    float k=k0+float(j);if(k<0.||k*GAP_>PI)continue;
    float t=k*GAP_,c=max(1.,floor(TAU*sin(t)/GAP_+.5)),o=fract(k*.382),i=floor(ph/TAU*c+o+.5),a=(i-o)/c*TAU;
    vec3 q=uPole*cos(t)+(x*cos(a)+y*sin(a))*sin(t);
    float d=length(q-n),u=h21(vec2(mod(i,c),k));
    float w=waves(t*1.1,3.1,.36,1.10);                                   // the wave of the last kicks
    float v=spec(clamp(.03+.55*u,0.,1.));
    float h=.07+.95*w+.42*v*v*(.4+.6*uKick.y)+.06*uBass.x;
    h*=.62+.6*u;
    s=max(s,h*exp(-d*(5.6+2.*u)));tall=max(tall,h*exp(-d*4.));
  }
  return s;}

vec3 dropAt(float i,float t){                   // drops that circle around it
  float a=i*2.4+t*(.7+.13*i),e=.5*sin(i*1.7+t*.4);
  return vec3(cos(a)*cos(e),sin(e)+.25*sin(t*.9+i),sin(a)*cos(e))*(1.35+uApart*(.55+.35*fract(i*.618)));}

float gT;
vec2 map(vec3 p){                               // distance, and how close to the tip of a spike
  float r=length(p),tall=0.,d;
  if(uForm<.995){
    if(r>R0+1.6)d=r-R0-1.35;
    else{d=r-R0-.035*sin(p.x*3.+gT*2.)*sin(p.y*2.6-gT*1.7)*sin(p.z*3.3+gT)-spikes(p/max(r,.01),tall);
      for(int i=0;i<5;i++){float f=float(i);d=smin(d,length(p-dropAt(f,gT))-(.13+.05*fract(f*.37)),.38);}}
  }else d=1e3;
  if(uForm>.005){
    vec3 q=p/uScale;float w=.013*sin(q.x*7.+gT*3.)*sin(q.y*8.-gT*2.4)+.016*uKick.x*sin(q.x*21.+gT*9.)*sin(q.y*19.);
    vec2 z=vec2(letters(q.xy)+.062,abs(q.z)-.05);          // letters like drops of water
    float e=(length(max(z,0.))+min(max(z.x,z.y),0.)-.075-w)*uScale;
    d=uForm<.995?mix(d,e,uForm)-.16*uForm*(1.-uForm):e;
  }
  return vec2(d,tall);}

vec3 normal(vec3 p){vec2 e=vec2(.004,-.004);
  return normalize(e.xyy*map(p+e.xyy).x+e.yyx*map(p+e.yyx).x+e.yxy*map(p+e.yxy).x+e.xxx*map(p+e.xxx).x);}

float march(vec3 ro,vec3 rd,int most){
  float R=uForm>.01?max(R0+1.6,uScale*(.5*uWords.x+.5)):R0+1.6;
  vec2 b=hitBall(ro,rd,vec3(0.),R);if(b.y<0.)return -1.;
  float t=max(b.x,.01);
  for(int i=0;i<most;i++){float d=map(ro+rd*t).x;if(d<.0016*t)return t;t+=max(d*.52,.004);if(t>b.y)break;}
  return -1.;}

// The room, which is mostly seen as a reflection: a ring of light above, soft
// lights on both sides, and the cover in front.
vec3 room(vec3 d){
  vec3 c=uDeep.rgb*(.7+.6*d.y);
  float a=atan(d.x,d.z),r=acos(clamp(dot(d,normalize(vec3(0.,.86,-.5))),-1.,1.));
  c+=uHot.rgb*(exp(-sq((r-.74)/.030))*17.+exp(-abs(r-.74)*9.)*.7)*(.45+1.1*uKick.x);
  c+=pal(.35)*smoothstep(.79,.82,r)*smoothstep(.87+.5*spec(abs(fract(a*2.)-.5)*1.4),.82,r)*step(.5,fract(a*16.))*2.2*uKick.y;
  c+=uTint.rgb*5.5*(.45+uKick.y)*smoothstep(.22,.08,box(vec2(a+1.75,d.y-.18),vec2(.26,.50)));
  c+=uSecond.rgb*5.5*(.45+uKick.y)*smoothstep(.22,.08,box(vec2(a-1.75,d.y-.18),vec2(.26,.50)));
  c+=uAccent.rgb*7.*uSnare.x*smoothstep(.06,.02,abs(d.y-.02-.4*fract(uSnare.w*.37)));
  // a wide one behind the camera, with a sharp lower edge
  c+=mix(uHot.rgb,uTint.rgb,smoothstep(.0,.6,d.y))*smoothstep(-.02,.03,d.y-.05)*smoothstep(.95,.10,d.y)*smoothstep(-.1,.6,d.z)*(.55+1.5*uKick.y);
  if(d.z>.2){vec2 q=d.xy/d.z;if(max(abs(q.x),abs(q.y-.35))<.42)c+=cover(vec2(.5-q.x/.84,.5+(q.y-.35)/.84))*1.5*(.5+uKick.y);}
  return c;}

vec3 shade(vec3 p,vec3 rd,bool more){
  vec3 n=normal(p),r=reflect(rd,n);float tall=map(p).y,c=max(0.,dot(n,-rd));
  vec3 l=room(r);
  if(r.y<0.){float f=(POOL-p.y)/r.y;l=room(vec3(r.x,-r.y,r.z))*(.25+.3*exp(-f*.4))+uTint.rgb*.03;}
  // a film of oil: the colour depends on the direction it is seen from
  vec3 oil=mix(vec3(1.),pal(fract(c*1.6+tall*.9+.1*p.y))*1.8,mix(.62,.45,uForm));
  float F=fresnel(c,mix(.14,.80,uForm));                                // the title is of liquid metal
  vec3 o=l*F*oil;
  o*=.30+.70*smoothstep(-.02,.22,map(p+r*.25).x);                       // the spikes darken each other
  o+=uTint.rgb*pow(1.-c,4.)*.35*(.3+uKick.x);
  return o+uHot.rgb*smoothstep(.45,.9,tall)*uKick.x*.8;}

vec3 behind(vec3 ro,vec3 rd){                   // what the camera itself sees of the room
  float g=exp(-sq(rd.y*2.2-.1));
  vec3 c=uDeep.rgb*.6+mix(uSecond.rgb,uTint.rgb,.5+.5*sin(atan(rd.x,rd.z)+uSeed.x*6.))*g*(.035+.13*uKick.y);
  // the ring of the normal screen, behind it
  float r=length(cross(normalize(-ro),rd)),d=dot(normalize(-ro),rd);
  if(d>0.)c+=mix(uTint.rgb,uSecond.rgb,smoothstep(.2,.9,r))*exp(-4.5*max(r-.30,0.))*(.06+.42*uKick.y);
  float R=min(.95,(uForm>.5?3.7:3.0)/length(ro))+.02*uKick.x;
  if(d>0.&&length(ro)>6.){vec3 x=normalize(cross(normalize(-ro),vec3(0,1,0))),y=cross(x,normalize(-ro));float a=abs(atan(dot(rd,x),-dot(rd,y)))/PI,v=spec(a*.8);
    c+=(uHot.rgb*exp(-sq((r-R)/.010))*3.5+pal(.2+.7*a)*(exp(-abs(r-R)*13.)*.45+smoothstep(R+.03+.28*v*v,R+.02+.28*v*v,r)*smoothstep(R+.02,R+.03,r)*step(.35,fract(a*44.))*.9))*(.25+uKick.x);}
  return c;}

// ------------------------------------------------------------------- the sea
const float WIDE=12.;                           // of the cover, when it is made of spikes
vec3 haze(vec3 d){return uDeep.rgb*(.5+.6*max(d.y,0.))+mix(uTint.rgb,uSecond.rgb,.5+.5*d.x)*exp(-abs(d.y)*6.)*(.10+.35*uKick.y);}
vec3 sky(vec3 d){                               // the cover as a sun over the horizon, in its ring
  vec2 q=d.xy/max(-d.z,.04)-vec2(0.,.33);float r=length(q),R=.46+.03*uKick.x,a=abs(atan(q.x,-q.y))/PI,v=spec(a*.8);
  vec3 c=haze(d);
  if(d.z<-.05){
    c+=uTint.rgb*exp(-3.5*max(r-R,0.))*(.18+.5*uKick.y);
    c+=pal(.15+.7*a)*smoothstep(R+.05+.34*v*v,R+.04+.34*v*v,r)*step(R+.035,r)*step(.35,fract(a*40.))*(.7+1.6*uKick.x);
    if(r<R)c=mix(c,coverLod(q/(2.*R)+.5,2.)*(.7+.7*uKick.y),smoothstep(R,R-.01,r));
    c+=uHot.rgb*exp(-sq((r-R)/.014))*(2.5+6.*uKick.x);}
  return c+uHot.rgb*exp(-sq((d.y-.80)/.05))*(1.2+2.*uKick.x);}

// How high the spike at this place is. tall: the part of it that comes from the kicks.
float high(vec2 id,vec2 at,vec3 paint,out float tall){
  float u=h21(id),D=length(at);tall=0.;
  if(uPlace==2){                                // the cover: bright parts are higher, and rings run outwards from its middle
    for(int i=0;i<5;i++){float a=uKicks[i].x;if(a>1.5)break;tall+=uKicks[i].y*exp(-1.1*a-sq((D-9.*a)/.65));}
    float in_=smoothstep(WIDE*.5+.3,WIDE*.5-.1,max(abs(at.x),abs(at.y)));
    return .06+in_*(.16+.65*luma(paint)*(.7+.6*uKick.y)+.35*sq(spec(.02+D*.09)))*(.8+.4*u)+1.1*tall*(.7+.5*u);}
  float v=specAgo(.02+min(abs(at.x)*.075,.9),D*.085);
  for(int i=0;i<5;i++){float a=uKicks[i].x;if(a>2.6)break;tall+=uKicks[i].y*exp(-.55*a-sq((D-1.-13.*a)/.85));}
  return (.30+1.05*v*v+1.55*tall)*(.65+.55*u)*smoothstep(.3,4.,D)+.02;}

vec3 sea(vec3 ro,vec3 rd){
  const mat2 A=mat2(.7071068,.7071068,-.7071068,.7071068);     // the spikes stand like the fives on dice
  float C=uPlace==2?.25:.60,R=C*.49,top=uPlace==2?2.2:2.7;vec2 go=vec2(0.,uPlace==2?0.:uGo);
  float t=ro.y>top?(ro.y-top)/max(-rd.y,1e-4):0.;if(t>50.)return haze(rd);
  vec2 o=A*(ro.xz+rd.xz*t-go)/C,d=A*rd.xz/C,cell=floor(o),next=t+((cell+step(vec2(0.),d))-o)/d,w=abs(1./d);
  float at=-1.,H=0.,tall=0.;vec3 n=vec3(0.,1.,0.),paint=vec3(0.);
  for(int i=0;i<80;i++){
    if(rd.y>0.&&ro.y+rd.y*t>top)break;
    float e=min(next.x,next.y),k0;vec2 c=(cell+.5)*C*A+go;vec3 k1=vec3(0.);        // its middle
    if(uPlace==2)k1=coverLod(clamp(vec2(c.x,-c.y)/WIDE+.5,0.,1.),3.5)*step(max(abs(c.x),abs(c.y)),WIDE*.5);
    float h=high(cell,vec2(c.x,-c.y),k1,k0),k=R/h,y=h-ro.y;vec2 q=ro.xz-c;
    float a=dot(rd.xz,rd.xz)-k*k*rd.y*rd.y,b=dot(q,rd.xz)+k*k*y*rd.y,g=dot(q,q)-k*k*y*y,z=b*b-a*g;
    float ground=rd.y<0.?-ro.y/rd.y:1e9,best=ground<=e?ground:1e9;bool cone=false;
    if(z>0.){z=sqrt(z);float s0=(-b-z)/a,s1=(-b+z)/a;if(s0>s1){float x=s0;s0=s1;s1=x;}
      float y0=ro.y+rd.y*s0,y1=ro.y+rd.y*s1;
      if(s0>t-.01&&s0<best&&y0<h&&y0>0.){best=s0;cone=true;}
      else if(s1>t-.01&&s1<best&&y1<h&&y1>0.){best=s1;cone=true;}}
    if(best<1e8){at=best;H=h;tall=k0;paint=k1;
      if(cone){vec3 p=ro+rd*at;float x=p.y/h;vec2 m=normalize(p.xz-c);         // steep above, flat below
        n=normalize(vec3(m.x,mix(1.8,k*.8,smoothstep(0.,.55,x)),m.y));}
      break;}
    t=e;if(t>46.)break;
    if(next.x<next.y){cell.x+=sign(d.x);next.x+=w.x;}else{cell.y+=sign(d.y);next.y+=w.y;}}
  if(at<0.)return uPlace==2?haze(rd):sky(rd);
  vec3 p=ro+rd*at,r=reflect(rd,n);float c=max(0.,dot(n,-rd)),x=clamp(p.y/max(H,.1),0.,1.);
  vec3 l=sky(vec3(r.x,abs(r.y),r.z));
  l*=mix(smoothstep(-.35,.45,r.y+.5*x),1.,.25);                                // the others stand in the way
  vec3 oil=pal(fract(c*1.5+x*.6+.03*at))*1.9,f=l*fresnel(c,.20)*mix(vec3(1.),oil,.65);
  f+=mix(uTint.rgb,uSecond.rgb,.5+.5*n.x)*pow(1.-c,3.)*(.05+.35*uKick.y)*(uPlace==2?.3:1.);
  f+=paint*(.25+.75*x)*(1.6+.6*n.y-.6*n.x)*(.85+.6*uKick.y+1.5*tall);          // of the cover it takes its colour
  f+=mix(uTint.rgb,uHot.rgb,x*x)*tall*(.15+2.4*x*x)*(uPlace==2?.5:1.);         // the wave of the kicks glows
  return mix(haze(rd),f,exp(-sq(at/30.)));}

vec3 world(vec3 ro,vec3 rd,float t){
  if(uPlace==1||uPlace==2)return sea(ro,rd);
  gT=t;float s=march(ro,rd,96);
  if(s>0.)return shade(ro+rd*s,rd,true);
  if(rd.y<-.005){
    float f=(POOL-ro.y)/rd.y;vec3 p=ro+rd*f;float d=length(p.xz);
    if(d<26.){                                  // the pool below, of the same liquid
      float e=.05,w0=waves(d-.8,4.2,.35,1.5),w1=waves(d-.8+e,4.2,.35,1.5);
      vec3 n=normalize(vec3(-p.x/max(d,.1)*(w1-w0)/e*.11,1.,-p.z/max(d,.1)*(w1-w0)/e*.11));
      n=normalize(n+.012*vec3(sin(p.x*3.+t*1.6),0.,cos(p.z*2.7-t*1.3)));
      vec3 r=reflect(rd,n);r.y=abs(r.y);vec3 l;
      float s2=march(p+n*.01,r,48);
      if(s2>0.)l=shade(p+r*s2,r,false);else l=behind(p,r)*.8;
      return mix(behind(ro,rd),l*fresnel(-rd.y,.16)*1.3+uTint.rgb*.012*(1.+3.*w0),exp(-max(0.,d-9.)*.16));
    }
  }
  return behind(ro,rd);
}
"""


class Ferro(World):
    name = "ferro"
    suits = dict(half=0.6, wobble=0.8, hard=0.5, dark=0.7, broken=0.3)
    sort = "object"
    shots = 4
    orders = ((0, 3, 1, 2), (1, 2, 0, 3), (2, 3, 1, 0))
    film = Film(exposure=1.0, glow=0.15, spread=0.62, streak=0.12, vignette=0.45, vivid=1.12, contrast=0.35)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)
        self.form, self.apart = Spring(0.0, 0.42, 0.28), Spring(0.0, 0.5, 0.45)
        self.snares, self.place = 0, 0

    def begin(self, s):
        self.form.jump(0.0)
        self.apart.jump(0.3)
        self.snares = s.snares

    def camera(self, s):
        kind = self.position(s)
        push = 1 - math.exp(-0.5 * s.shot_t)
        if kind == 1:           # low over the sea
            q = s.shot_t
            side = 1 if s.seed[2] < 0.5 else -1
            return Camera(at=(side * (0.8 - 0.5 * q), 1.75 - 0.35 * push, 0), to=(side * (0.3 - 0.2 * q), 1.55, -8), fov=60,
                          roll=side * (0.16 - 0.10 * q), lens=0.04, focus=7.0)
        if kind == 3:           # in front of the title
            a = 0.32 * math.sin(s.t * 0.7 + s.seed[2] * 6)
            return Camera(at=(8.4 * math.sin(a), 0.5, 8.4 * math.cos(a)), to=(0, -0.2, 0), fov=44 - 3 * push, roll=0.05,
                          lens=0.05)
        if kind == 2:           # around the cover
            q = s.shot_t
            a = (0.75 - 0.38 * q) * (1 if s.seed[2] < 0.5 else -1)
            r = mix(9.4, 7.8, push)
            return Camera(at=(r * math.sin(a), 4.4 + 1.8 * q, r * math.cos(a)), to=(0, 0.2, 0.6), fov=52, roll=0.25 * a,
                          lens=0.05, focus=math.hypot(r, 6.0) - 2)
        a = s.seed[0] * 6.28 + s.t * 0.28
        r = mix(6.0, 4.9, push)
        return Camera(at=(r * math.sin(a), 0.9, r * math.cos(a)), to=(0, -0.15, 0), fov=48, roll=0.12, lens=0.07,
                      focus=r - 1.6)

    def draw(self, s):
        place = self.position(s)
        if place != self.place:
            self.place = place
            self.form.jump(0.0)
        if s.snares != self.snares:
            self.snares = s.snares
            self.apart.speed += 9.0
        apart = self.apart.to(0.35 + 0.4 * s.kick_slow, s.dt)
        # The ball melts into the title half a beat after the cut.
        form = clamp(self.form.to(1.0 if place == 3 and s.shot_beats > 0.5 else 0.0, s.dt))
        a, b = s.t * 0.23 + s.seed[2] * 6, 0.9 + 0.5 * math.sin(s.t * 0.31 + s.seed[3] * 6)
        pole = math.sin(b) * math.sin(a), math.cos(b), math.sin(b) * math.cos(a)
        width = self.stage.letters.words[0]
        self.stage.draw(self.shader, uPlace=place, uGo=1.6 * s.travel, uForm=form, uApart=max(0.0, apart), uPole=pole,
                        uScale=min(6.4 / width, 2.9) * (1 + 0.06 * s.kick))
