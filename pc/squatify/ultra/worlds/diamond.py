"""A cut diamond. A beam of white light goes in on one side and comes out as a
fan in the colours of the cover, each as bright as its part of the spectrum.
Every kick is a pulse of light that runs along the beam and lights it up. Then
it rains diamonds, and from the inside each of them is a kaleidoscope.

The light inside is really followed from facet to facet, separately for red,
green and blue, which take slightly different ways. That is what makes a
diamond sparkle.
"""

import math

import numpy as np

from ...motion import Spring, mix
from .base import Camera, Film, World


def facets():
    """The planes of a round brilliant cut, 1 across from the middle to the
    girdle: normal and distance."""
    out, g = [], 0.02
    top = 0.43 * math.tan(math.radians(34.5)) + g
    out.append((0, 1, 0, top))

    def add(count, turn, tilt, r, y, down=False):
        s, c = math.sin(math.radians(tilt)), math.cos(math.radians(tilt))
        for i in range(count):
            a = 2 * math.pi * (i + turn) / count
            out.append((s * math.cos(a), -c if down else c, s * math.sin(a), s * r + c * y))

    add(8, 0.0, 34.5, 1.0, g)                   # crown
    add(8, 0.5, 21.5, 0.527, top)               # stars around the table
    add(16, 0.5, 41.5, 0.992, g)
    add(16, 0.5, 90.0, 0.985, 0.0)              # girdle
    add(8, 0.0, 40.75, 1.0, g, True)            # pavilion
    add(16, 0.5, 42.3, 0.992, g, True)
    return np.array(out, np.float32)


CODE = """
uniform vec4 uFacet[73];
uniform mat3 uPose;                             // turns the world so that the diamond is upright
uniform float uFlash,uFan,uFall;
uniform int uPlace;                             // 0 and 1: a single diamond, 2: a rain of them, 3: inside of one
uniform vec3 uBend;                             // how much it bends red, green and blue

// The lights of the room, small and strong, so that they sparkle.
vec3 room(vec3 d){
  vec3 c=uDeep.rgb*.35;
  float a=atan(d.x,-d.z),h=d.y;
  float i=floor(a/TAU*28.),f=fract(a/TAU*28.)-.5;
  float v=spec(fract(i*.382)*.85);
  c+=pal(fract(i*.618))*smoothstep(.30,.18,abs(f))*smoothstep(.10+.5*v,.04+.5*v,abs(h-.22))*(1.1+7.*v*v)*(.40+.6*uKick.x);
  c+=uHot.rgb*smoothstep(.985,.994,dot(d,normalize(vec3(.35,.9,.25))))*42.*(.55+.6*uKick.x);
  c+=uHot.rgb*smoothstep(.988,.996,dot(d,normalize(vec3(-.55,.6,.6))))*34.*(.45+.6*uKick.x);
  c+=uTint.rgb*smoothstep(.93,.98,dot(d,normalize(vec3(.8,.15,.6))))*6.*(.4+uKick.y);
  c+=uAccent.rgb*smoothstep(.95,.99,dot(d,normalize(vec3(-.8,-.25,.5))))*9.*(.3+2.*uSnare.x);
  if(d.z>.15){vec2 q=d.xy/d.z;if(max(abs(q.x),abs(q.y))<.55)c+=cover(vec2(.5-q.x/1.1,.5+q.y/1.1))*1.7*(.5+uKick.y);}
  if(h<-.35)c+=uSecond.rgb*.10;
  return c;}

const vec3 IN=vec3(.955,-.235,.18);             // the way the beam comes
float pulse(float s){                           // light that runs along, s: distance before the diamond
  float w=0.;for(int i=0;i<5;i++){float a=uKicks[i].x;if(a>1.2)break;w+=uKicks[i].y*exp(-sq((s-(4.5-42.*a))/1.5));}return w;}

// The beam and the fan as light in the air along a ray, up to the distance far.
vec3 beams(vec3 ro,vec3 rd,float far){
  vec3 u=normalize(IN),c=vec3(0.);
  float b=dot(rd,u),k=max(1e-4,1.-b*b);vec3 w=ro;
  float t=(b*dot(w,u)-dot(w,rd))/k;
  if(t>0.&&t<far){vec3 p=ro+rd*t;float s=-dot(p,u);
    if(s>.55){float d=length(p+u*s);
      c+=uHot.rgb*(exp(-sq(d/.030))*2.6+exp(-d*13.)*.24)/sqrt(k)*(.55+1.4*uKick.y+3.*pulse(s));}}
  t=-ro.z/rd.z;
  if(t>0.&&t<far){vec2 p=(ro+rd*t).xy;float r=length(p),a=atan(p.y,p.x);
    if(p.x>0.&&r>.6){
      float x=(a+.10)/(.62*uFan)+.5;                // 0..1 across the fan
      float v=spec(.02+clamp(1.-x,0.,1.)*.80),e=smoothstep(-.02,.05,x)*smoothstep(1.02,.95,x);
      float band=.45+.55*smoothstep(.10,.32,abs(fract(x*6.)-.5)*-1.+.5);
      float run=0.;for(int i=0;i<5;i++){float q=uKicks[i].x;if(q>1.4)break;run+=uKicks[i].y*exp(-sq((r-(-1.+26.*(q-.07)))/1.1)-1.2*q);}
      vec3 k=mix(pal(clamp(x,0.,1.)*.85),uAccent.rgb,smoothstep(.30,.0,abs(x-1.))*.6);
      c+=k*e*band*(.18+2.2*v*v+2.6*run)*(1.1/(.6+.35*r))*(.55+.9*uKick.y);}}
  return c;}

// Around the kaleidoscope: a cube of covers with glowing edges, and the spectrum above and below.
vec3 cube(vec3 d){
  vec3 a=abs(d);vec2 q=a.z>a.x&&a.z>a.y?d.xy/a.z*vec2(-sign(d.z),1.):a.x>a.y?d.zy/a.x*vec2(sign(d.x),1.):d.xz/a.y;
  float e=1.-max(abs(q.x),abs(q.y));vec3 c;
  if(a.y>a.x&&a.y>a.z){float r=length(q),w=abs(atan(q.y,q.x))/PI,v=spec(w*.8);
    c=pal(w)*smoothstep(.02,.0,abs(r-.45-.4*v)-.02-.2*v)*(1.+5.*v)*(.6+uKick.x)+uDeep.rgb*.5;}
  else c=cover(q*.5+.5)*(1.1+.9*uKick.y);
  return c+uHot.rgb*exp(-e*26.)*(1.2+4.*uKick.x)+uTint.rgb*exp(-e*7.)*.5;}

vec3 all_(vec3 p,vec3 d){return uPlace==3?cube(d):uPlace==2?room(d):room(d)+beams(p,d,30.);}

vec2 enter(vec3 p,vec3 v,out vec3 n){           // where a ray hits it from outside, and leaves again
  float a=-1e9,b=1e9;n=vec3(0.);
  for(int i=0;i<73;i++){float k=dot(uFacet[i].xyz,v),d=uFacet[i].w-dot(uFacet[i].xyz,p);
    if(abs(k)<1e-6){if(d<0.)return vec2(-1.);continue;}
    float t=d/k;if(k<0.){if(t>a){a=t;n=uFacet[i].xyz;}}else b=min(b,t);if(a>b)return vec2(-1.);}
  return b<0.?vec2(-1.):vec2(a,b);}

float inside(vec3 p,vec3 v,mat3 pose,float ior,int most,vec3 which){       // one colour, from facet to facet
  float c=0.,left=1.;
  for(int j=0;j<most;j++){
    float t=1e9;vec3 n=vec3(0.);
    for(int i=0;i<73;i++){float k=dot(uFacet[i].xyz,v);if(k>1e-5){float s=(uFacet[i].w-dot(uFacet[i].xyz,p))/k;if(s<t){t=s;n=uFacet[i].xyz;}}}
    p+=v*max(t,0.);float co=dot(v,n),s2=ior*ior*(1.-co*co);
    if(s2<1.){float ct=sqrt(1.-s2),rs=sq((ior*co-ct)/(ior*co+ct)),rp=sq((ior*ct-co)/(ior*ct+co)),F=.5*(rs+rp);
      vec3 o=normalize(ior*v+(ct-ior*co)*n);
      c+=left*(1.-F)*dot(all_(pose*p,pose*o),which);left*=F;if(left<.02)break;}
    v=reflect(v,n);p-=n*1e-4;
  }
  return c+left*(uPlace==3?.35:.05)*dot(uTint.rgb,which);}

// What a ray sees that meets the facet n at p, both in the coordinates of the
// diamond. n=0: it is inside already.
vec3 gem(vec3 p,vec3 v,vec3 n,mat3 pose,int most){
  bool in_=n==vec3(0.);float F=in_?0.:fresnel(-dot(v,n),.17);
  vec3 c=in_?vec3(0.):min(all_(pose*p,pose*reflect(v,n)),vec3(1.4))*F,r;
  for(int k=0;k<3;k++){vec3 w=vec3(k==0,k==1,k==2);float q=dot(uBend,w);
    r[k]=inside(p-n*1e-4,in_?v:refract(v,n,1./q),pose,q,most,w);}
  return (c+r*(1.-F))*(1.+.7*uFlash)+uHot.rgb*uFlash*.05;}

// The next diamond of the rain: its facet, place on it and distance, or -1.
float rain(vec3 ro,vec3 rd,out vec3 p,out vec3 v,out vec3 n,out mat3 pose){
  const float C=3.6;vec3 o=ro+vec3(0.,uFall,0.),cell=floor(o/C),m=1./rd,next=((cell+step(vec3(0.),rd))*C-o)*m;
  for(int i=0;i<22;i++){
    vec3 h=h33(cell+17.),k=h33(cell+91.);float size=mix(.45,1.05,h.x*h.x);vec3 q=o-(cell+.5)*C-(k-.5)*(C-2.1*size);
    vec2 b=hitBall(q,rd,vec3(0.),1.05*size);
    if(b.x>0.){
      vec3 a=normalize(h-.5);float w=TAU*k.x+uBass.z*(.25+.5*h.y);
      pose=mat3(about(vec3(1,0,0),a,w),about(vec3(0,1,0),a,w),about(vec3(0,0,1),a,w));
      p=q*pose/size;v=rd*pose;vec2 e=enter(p,v,n);
      if(e.x>0.){p+=v*e.x;return e.x*size;}}
    float t=min(next.x,min(next.y,next.z));if(t>19.)break;
    vec3 on=step(next,vec3(t));cell+=on*sign(rd);next+=on*C*abs(m);}
  return -1.;}

vec3 behind(vec3 d){
  float g=exp(-sq((d.y+.05)*2.4));
  return uDeep.rgb*(.35+.5*g)+mix(uSecond.rgb,uTint.rgb,.5+.5*d.x)*g*(.012+.05*uKick.y);}

vec3 moon(vec3 d){                              // behind the rain: the cover, far away and out of focus, in its ring
  vec2 q=d.xy/max(-d.z,.05)-vec2(0.,.06);float r=length(q),R=.34*(1.+.06*uKick.x);
  vec3 c=behind(d)+uTint.rgb*exp(-3.2*max(r-R,0.))*(.10+.30*uKick.y);
  if(r<R)c=mix(c,coverLod(q/(2.*R)+.5,3.)*(.35+.6*uKick.y),smoothstep(R,R-.02,r));
  return c+uHot.rgb*exp(-sq((r-R)/.012))*(1.6+4.*uKick.x);}

vec3 world(vec3 ro,vec3 rd,float t){
  float h=-1.;vec3 c,p,v,n=vec3(0.);mat3 pose=uPose;
  if(uPlace==3){p=ro*pose;v=rd*pose;h=0.;}
  else if(uPlace==2)h=rain(ro,rd,p,v,n,pose);
  else if(hitBall(ro,rd,vec3(0.),1.06).y>0.){p=ro*pose;v=rd*pose;h=enter(p,v,n).x;p+=v*h;}
  if(h>=0.)c=gem(p,v,n,pose,uPlace==2?5:6);
  if(uPlace==3)return c;
  if(uPlace==2){vec3 b=moon(rd);return h<0.?b:mix(b,c*1.5,smoothstep(19.,12.,h));}
  if(h<0.)c=behind(rd);
  c+=beams(ro,rd,h>0.?h:60.);
  // the floor far below, dark and polished
  if(h<0.&&rd.y<-.01){float f=(-1.75-ro.y)/rd.y;vec3 p=ro+rd*f;
    if(f<40.){vec3 r=vec3(rd.x,-rd.y,rd.z);r=normalize(r+.02*onBall()*rnd());float F=fresnel(-rd.y,.06);
      vec3 l=beams(p,r,60.);
      if(hitBall(p,r,vec3(0.),1.06).y>0.){vec3 a=p*uPose,b=r*uPose;float g=enter(a,b,n).x;if(g>0.)l=gem(a+b*g,b,n,uPose,4);}
      c+=l*F*.9;
      // spots of light thrown by the facets
      vec3 s=normalize(vec3(p.x,-1.75,p.z));vec3 w=(s*uPose);float a=atan(w.z,w.x),e=0.;
      vec3 k=fog4(vec3(a*1.6,length(p.xz)*.13,.5)).rgb;e=smoothstep(.62,.80,k.r)*smoothstep(6.,1.,length(p.xz));
      c+=pal(k.b)*e*(.10+1.1*uFlash);}}
  return c;
}
"""


class Diamond(World):
    name = "diamond"
    suits = dict(bright=0.8, four=0.4, vocal=0.5, calm=0.4, broken=0.2)
    sort = "object"
    shots = 4
    orders = ((0, 1, 2, 3), (1, 2, 0, 3), (2, 3, 0, 1))
    brightest = 26.0
    film = Film(exposure=1.0, glow=0.20, spread=0.66, streak=0.22, vignette=0.40, vivid=1.12, contrast=0.35)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)
        self.facets = [tuple(float(x) for x in f) for f in facets()]
        # The kaleidoscope has only 20, all the same.
        g = (1 + math.sqrt(5)) / 2
        some = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
        some += [p for a in (-1, 1) for b in (-1, 1) for p in
                 ((0, a / g, b * g), (a / g, b * g, 0), (a * g, 0, b / g))]
        self.simple = [(x / math.sqrt(3), y / math.sqrt(3), z / math.sqrt(3), 1.0) for x, y, z in some]
        self.simple += self.simple[:1] * (len(self.facets) - len(some))
        self.turn, self.speed = 0.0, 0.0
        self.fan = Spring(0.0, 0.5, 0.35)

    def begin(self, s):
        self.fan.jump(0.15)
        self.turn, self.kicks = 6.28 * s.seed[3], s.kicks

    def camera(self, s):
        q, side = s.shot_t, -1 if s.seed[2] < 0.5 else 1
        push = 1 - math.exp(-0.6 * q)
        kind = self.position(s)
        a = side * 0.16 * math.sin(s.t * 0.4 + s.seed[0] * 6)
        if kind == 0:               # the whole picture
            r = mix(4.4, 3.5, push)
            return Camera(at=(r * math.sin(a) + 0.3, 0.5, r * math.cos(a)), to=(0.27, -0.12, 0), fov=42, roll=0.04 * side,
                          lens=0.03, focus=r - 0.8)
        if kind == 1:               # so close that there is nothing but facets
            r = mix(1.75, 1.35, push)
            b = a * 2 + side * 0.25 * q
            return Camera(at=(r * math.sin(b), 0.75 * r, 0.8 * r * math.cos(b)), to=(0, 0.02, 0), fov=52,
                          roll=side * (0.2 + 0.12 * q), lens=0.015, focus=r - 0.3)
        if kind == 2:               # through the rain
            return Camera(at=(0.5 * side * math.sin(0.5 * q), 0.2, -1.1 * s.travel), to=(0, 0.6, -1.1 * s.travel - 9), fov=62,
                          roll=0.10 * side * math.sin(0.4 * q + 1), lens=0.05, focus=6.0)
        return Camera(at=(0.18 * math.sin(0.9 * q), -0.12 + 0.05 * math.sin(1.3 * q), 0.18 * math.cos(0.9 * q)),
                      to=(0.6 * math.sin(a), 0.5, -1), fov=88, roll=0.5 * side * q)

    def draw(self, s):
        if s.kicks != self.kicks:
            self.kicks = s.kicks
            self.speed += 2.6
        self.speed += (0.35 - self.speed) * (1 - math.exp(-s.dt * 2.2))
        self.turn += self.speed * s.dt
        a, b = self.turn, 0.42 + 0.16 * math.sin(s.t * 0.5 + s.seed[0] * 6)
        ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
        # Turns around its own axis, and that leans towards the camera.
        pose = np.array([[1, 0, 0], [0, cb, -sb], [0, sb, cb]]) @ np.array([[ca, 0, sa], [0, 1, 0], [-sa, 0, ca]])
        place = self.position(s)
        simple = place == 3
        self.stage.draw(self.shader, uPlace=place, uPose=tuple(pose.T.flatten()),
                        uFacet=self.simple if simple else self.facets,
                        uBend=(1.50, 1.54, 1.60) if simple else (2.38, 2.43, 2.52),
                        uFlash=s.kick * (0.5 if place else 1.0), uFall=2.2 * s.travel + 0.8 * s.t,
                        uFan=0.8 + 0.35 * self.fan.to(1.0 + 0.8 * s.kick, s.dt))
