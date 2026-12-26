"""The song as a record, as large as a dance floor.

Light runs over the black grooves in long streaks, like it does on a real one.
The label is the cover, and the title rides around it like a carousel. From up
close you see the needle in its groove: what it has just played stays behind
as light, loud where the music was loud.
"""

import math

from ...motion import Spring, mix
from .base import Camera, Film, World

TIP = 2.10                      # how far from the middle the needle is

CODE = """
uniform float uSpin;            // how far the record has turned
uniform float uRide;            // where the first title is
uniform vec3 uTitle;            // the carousel: size of the title, how often it is there, how high it hovers
uniform float uClose;           // 1: so close that the grooves are real
uniform float uLift;            // the needle jumps
const float LABEL=1.,EDGE=3.,PITCH=.052,DEPTH=.024;
const vec3 TIP=vec3(0.,0.,2.10);
const vec3 ARM=vec3(.944,.0,-.330);             // from the needle to where its arm is held

// ------------------------------------------------------------------ the light
vec3 room(vec3 d){
  float pump=.55+.75*uKick.x;
  vec3 c=uDeep.rgb*.25*(1.+d.y);
  float a=atan(d.x,d.z);
  c+=uHot.rgb*9.*smoothstep(.10,.0,box(vec2(a-2.55,d.y-.62),vec2(.55,.10)))*pump;                    // a large soft one behind
  c+=uTint.rgb*11.*smoothstep(.12,.0,box(vec2(a+2.05,d.y-.42),vec2(.20,.26)))*pump;
  c+=uAccent.rgb*8.*smoothstep(.12,.0,box(vec2(a-1.05,d.y-.36),vec2(.16,.24)))*(.5+.8*uSnare.x);
  c+=uSecond.rgb*6.*smoothstep(.12,.0,box(vec2(a+.35,d.y-.55),vec2(.30,.10)))*pump;
  c+=uHot.rgb*7.*smoothstep(.09,.0,abs(length(d.xz)-.30))*step(0.,d.y)*(.25+.9*uKick.x);              // a ring above it
  return c;}
// Small lamps make long streaks on the grooves. The sides of the grooves face
// everywhere between the middle of the record and its edge, but never along
// the groove: only there, a lamp can be seen in one of them.
const vec3 LAMPS[6]=vec3[6](vec3(2.75,.62,.075),vec3(-2.1,.50,.075),vec3(1.15,.55,.07),vec3(-.35,.66,.07),vec3(-1.05,.42,.045),vec3(1.95,.40,.03));
vec3 streaks(vec3 n,vec3 out_,vec3 rd,float groove,float r){
  vec3 along=normalize(cross(n,out_)),c=vec3(0.);float k=.45+1.*uKick.x;
  vec3 tones[6]=vec3[6](uHot.rgb*k,uTint.rgb*1.3*k,uAccent.rgb*1.3*(.45+1.*uSnare.x),uSecond.rgb*1.2*k,uPal[1].rgb*k,uHot.rgb*k);
  for(int i=0;i<6;i++){
    vec3 q=LAMPS[i],l=vec3(sin(q.x)*cos(q.y),sin(q.y),cos(q.x)*cos(q.y)),h=normalize(l-rd);
    float off=dot(h,along)/q.z,tilt=dot(h,out_)/max(.05,dot(h,n));
    float w=dot(l-rd,out_)*3.2+r*1.3;
    vec3 rainbow=mix(vec3(1.),.25+1.5*(.5+.5*cos(TAU*(w+vec3(0.,.33,.67)))),.55);
    c+=tones[i]*rainbow*(exp(-off*off)+.16*exp(-off*off*.12))*smoothstep(.95,.6,abs(tilt))*fresnel(max(0.,dot(h,-rd)),.06);}
  return c*groove*9.;}
// Far away in the dark, other lights hang in the air. The lens turns them into discs.
vec3 night(vec3 d){
  vec3 c=uDeep.rgb*.35*(1.-.5*d.y);vec2 g=vec2(atan(d.x,d.z)*5.,d.y*7.5),i=floor(g);
  for(int x=-1;x<=1;x++)for(int y=-1;y<=1;y++){vec2 n=i+vec2(x,y);vec3 h=h23(n+3.);
    if(h.z<.52&&n.y>=0.&&n.y<4.)c+=mix(pal(h.x*.7),uAccent.rgb,step(.38,h.z))*smoothstep(.055,.03,length(g-n-.2-.6*h.xy))*(2.+5.*h.y)*(.5+.9*uKick.y);}
  return c;}
// The title goes round and round. Adds what a ray meets of it.
vec3 carousel(vec3 o,vec3 d,float far){
  vec3 c=vec3(0.);const float R=1.34;
  float a=dot(d.xz,d.xz),b=dot(o.xz,d.xz),k=dot(o.xz,o.xz)-R*R,h=b*b-a*k;if(h<0.||a<1e-6)return c;h=sqrt(h);
  for(int i=0;i<2;i++){
    float t=(-b+(i==0?-h:h))/a;if(t<.001||t>far)continue;
    vec3 p=o+d*t;float y=p.y-uTitle.z-uTitle.x*.5;if(abs(y)>uTitle.x*1.1)continue;
    float id,w=turnto(p.xz*rot(uRide),uTitle.y,id)*R;vec2 q=vec2(-w,y)/uTitle.x;
    float l=letters(q)*uTitle.x;bool front=dot(p.xz,d.xz)<0.;
    float e=.006+.0012*t;
    c+=(uHot.rgb*smoothstep(e,-e,l)*(front?2.2:.30)+uTint.rgb*exp(-max(l,0.)*26.)*(front?.28:.05))*(.55+1.1*uKick.y);}
  return c;}

// -------------------------------------------------------------- arm and needle
float slab(vec3 p,vec3 b,float r){return box(p,b-r)-r;}
vec2 arm(vec3 p){                               // distance, and what it is: 0 metal, 1 dark, 2 colour, 3 diamond
  p-=TIP+vec3(0.,uLift,0.);
  vec3 q=vec3(dot(p.xz,ARM.xz),p.y,dot(p.xz,vec2(-ARM.z,ARM.x)));            // x along the arm
  float far=box(q-vec3(1.6,.45,0.),vec3(1.85,.52,.30));if(far>.4)return vec2(far,1.);
  vec2 o=vec2(stick(q,vec3(.42,.36,0.),vec3(4.5,.62,0.),.052),0.);
  float d=slab(q-vec3(.30,.335,0.),vec3(.30,.022,.13),.02);if(d<o.x)o=vec2(d,1.);
  d=stick(q,vec3(.06,.35,.10),vec3(.06,.38,.30),.014);if(d<o.x)o=vec2(d,0.);
  vec3 k=q-vec3(.27,.235,0.);d=slab(k,vec3(.21,.085,.105),.02);d=max(d,-(k.x*.5+k.y)-.115);if(d<o.x)o=vec2(d,2.);
  k=q-vec3(.12,.155,0.);k.xy*=rot(-.35);d=slab(k,vec3(.10,.035,.07),.015);if(d<o.x)o=vec2(d,1.);
  d=stick(q,vec3(.13,.115,0.),vec3(.005,.028,0.),.0062);if(d<o.x)o=vec2(d,0.);
  d=max(length(q.xz)-.010*clamp((q.y+.012)/.03,0.,1.),abs(q.y-.012)-.024);if(d<o.x)o=vec2(d,3.);
  return o;}

// ----------------------------------------------------------------- the grooves
// Behind the needle, the groove remembers what it has played.
float loud(float a,float line,float k){return .12+1.1*smoothstep(.38,.68,fog(vec3(k*cos(a),k*sin(a),line*.137+.3)));}
float ground(vec3 p,out float line,out float across){
  float r=length(p.xz),a=atan(p.z,p.x),x=(r-TIP.z)/PITCH+(a-PI*.5)/TAU;
  line=floor(x+.5);a-=uSpin;
  float v=loud(a,line,1.9);
  x+=.085*v*(sin(a*150.+line*2.)*.6+sin(a*330.+line*5.)*.35+.6*sin(a*61.+line));
  across=x-line;
  return -DEPTH*smoothstep(.40,.03,abs(across));}

vec3 vinyl(vec3 p,vec3 rd,float dist){
  float r=length(p.xz);vec3 out_=vec3(p.x/r,0.,p.z/r),n=vec3(0,1,0),c;
  float a=atan(p.z,p.x)-uSpin;
  if(r<LABEL){                                  // the label
    if(r<.045)return vec3(.0);
    vec2 u=vec2(cos(a),-sin(a))*r/LABEL*.5+.5;c=cover(u)*(.55+.55*uKick.y)+coverSoft(u)*.05;
    c*=1.-.6*smoothstep(.012,.0,abs(r-.985));
    vec3 e=reflect(rd,normalize(n+.03*onBall()));return c+room(e)*fresnel(-rd.y,.03)*.35;}
  float line,x,h=0.;
  float groove=smoothstep(LABEL+.10,LABEL+.13,r)*smoothstep(EDGE-.06,EDGE-.10,r);
  if(uClose>.5&&dist<2.6&&groove>.5){
    // Down into the real thing
    float s=0.,q=-DEPTH/min(rd.y,-.02)/22.,last=0.;q=min(q,.012);vec3 b=p;
    for(int i=0;i<34;i++){b=p+rd*s;h=ground(b,line,x);if(b.y<h)break;last=s;s+=q;}
    for(int i=0;i<4;i++){float m=.5*(last+s);b=p+rd*m;h=ground(b,line,x);if(b.y<h)s=m;else last=m;}
    p=b;vec2 e=vec2(.0012,0.);float l_,x_;
    n=normalize(vec3(ground(p-e.xyy,l_,x_)-ground(p+e.xyy,l_,x_),2.*e.x,ground(p-e.yyx,l_,x_)-ground(p+e.yyx,l_,x_)));
    vec3 d=reflect(rd,normalize(n+.05*onBall()));if(d.y<0.)d.y=-d.y*.3;
    c=room(d)*fresnel(max(0.,dot(n,-rd)),.05)*(1.-.75*smoothstep(-DEPTH*.3,-DEPTH,h))+carousel(p+n*.002,d,9.)*.25;
    // The trail of light: the needle's line, from the needle on
    float way=-(atan(p.z,p.x)-PI*.5),ago=(way<0.?way+TAU:way)*2.3;
    if(line==0.||line==1.){
      if(line==1.)ago+=TAU*2.3;
      float v=specAgo(.10+.55*h21(vec2(floor(way*160.),3.)),ago*.35),deep=smoothstep(.30,.05,abs(x));
      c+=mix(uHot.rgb,uTint.rgb,smoothstep(.0,1.1,ago))*deep*(.25+5.*v*v)*exp(-ago*.55)*(.7+uKick.x);}
    c+=uHot.rgb*exp(-dot(p-TIP,p-TIP)*160.)*(.25+1.8*uKick.x);
    return c;}
  // From further away: every ray meets the side of another groove
  float gap=1.-.85*(smoothstep(.022,.014,abs(r-1.62))+smoothstep(.022,.014,abs(r-2.03))+smoothstep(.02,.012,abs(r-2.47)));
  float warp=.035*sin(a*2.+1.)*groove;                                                   // no record is quite flat
  vec3 even=normalize(n+out_*warp+cross(n,out_)*warp*.8);
  c=streaks(even,out_,rd,groove*max(gap,0.),r)*(.55+.9*loud(a,floor(r*36.),.95));
  n=normalize(even+out_*(rnd()*2.-1.)*.30*groove*max(gap,0.)+.012*onBall());vec3 d=reflect(rd,n);
  if(d.y>0.)c+=room(d)*fresnel(max(0.,dot(n,-rd)),.055)*.10+carousel(p+vec3(0.,.002,0.),d,9.)*(.10+.5*fresnel(-rd.y,.0));
  if(uTitle.z<0.){                              // seen from above, the title lies around the label
    float id,w=turnto(p.xz*rot(uRide),uTitle.y,id)*1.42,l=letters(vec2(-w,1.42-r)/uTitle.x)*uTitle.x;
    c=mix(c,uHot.rgb*(1.1+1.4*uKick.y),smoothstep(.008,-.008,l))+uTint.rgb*exp(-max(l,0.)*22.)*(.10+.6*uKick.y);}
  // Every kick runs outwards through the grooves
  float run=waves(r-1.,2.9,.10,1.3),thin=.5+.5*cos(r*TAU/.052*.5);
  c+=mix(uTint.rgb,uHot.rgb,.35)*run*(.10+.9*thin*thin*thin)*1.3*groove;
  return c;}

vec3 sparks(vec3 ro,vec3 rd,float far){          // fly off the needle on every kick
  vec3 c=vec3(0.);float s=dot(TIP-ro,rd);if(length(ro+rd*s-TIP)>.9)return c;
  for(int k=0;k<2;k++){float a=uKicks[k].x-uLens.z*rnd();if(a>.55||a<0.)continue;
    for(int i=0;i<13;i++){vec3 h=h33(vec3(float(i),uKicks[k].z*91.,float(k)*7.)),v=vec3(-1.6*h.x-.25,1.5*h.y+.15,1.5*(h.z-.5));
      vec3 p=TIP+v*(1.-exp(-3.2*a))/3.2-vec3(0.,1.9*a*a,0.);if(p.y<0.)p.y=-.35*p.y;
      float w=dot(p-ro,rd);if(w>far)continue;float d=length(ro+rd*w-p),z=.0016+.0011*w;
      c+=mix(uHot.rgb,uTint.rgb,h.x)*exp(-sq(d/z))*sq(.0045/z)*14.*sq(1.-a/.55)*uKicks[k].y;}}
  return c;}

vec3 scene(vec3 ro,vec3 rd,bool first){
  float tp=rd.y<-.0005?-ro.y/rd.y:1e3,t=.02,far=min(tp,14.);vec2 h=vec2(1e3,-1.);bool hit=false;
  if(ro.y<1.4||rd.y<0.)for(int i=0;i<70;i++){h=arm(ro+rd*t);if(h.x<.0005*t+.00008){hit=true;break;}t+=h.x*.93;if(t>far)break;}
  if(hit){
    vec3 p=ro+rd*t;vec2 e=vec2(.0006,-.0006);
    vec3 n=normalize(e.xyy*arm(p+e.xyy).x+e.yyx*arm(p+e.yyx).x+e.yxy*arm(p+e.yxy).x+e.xxx*arm(p+e.xxx).x);
    float c=max(0.,dot(n,-rd));vec3 d=reflect(rd,normalize(n+(h.y<.5?.03:.10)*onBall()*rnd())),l=d.y>0.?room(d):room(vec3(d.x,-d.y,d.z))*.10+uTint.rgb*.05;
    if(h.y<.5)return l*vec3(.78,.80,.85)+.004;
    if(h.y<1.5)return l*fresnel(c,.05)+vec3(.006)*(1.+n.y);
    if(h.y<2.5)return uAccent.rgb*(.10+.30*max(0.,n.y)+.12*max(0.,n.x)+.35*uKick.x*max(0.,-n.y))+l*fresnel(c,.05);
    return uHot.rgb*(1.2+7.*uKick.x);}
  vec3 c;
  if(tp<900.){
    vec3 p=ro+rd*tp;float r=length(p.xz);
    if(r<EDGE)c=vinyl(p,rd,tp);
    else{                                       // the table: dark, and it shines a little
      vec3 q=p-vec3(0.,0.,0.),d=reflect(rd,normalize(vec3(0,1,0)+.10*onBall()*rnd()));
      c=room(d)*fresnel(-rd.y,.03)*.5+uDeep.rgb*.10+uTint.rgb*waves(r-1.,2.9,.14,1.3)*.10*exp(-(r-3.)*1.2);
      c*=smoothstep(EDGE,EDGE+.25,r)*.8+.2;}}
  else c=night(rd);
  if(length(ro.xz)>0.){vec2 b=hitBall(ro,rd,vec3(0.,.10,0.),.045);if(b.x>0.&&b.x<tp){vec3 n=normalize(ro+rd*b.x-vec3(0.,.10,0.));c=room(reflect(rd,n))*.7;}}
  return c;}

vec3 world(vec3 ro,vec3 rd,float t){
  vec3 c=scene(ro,rd,true);
  float far=rd.y<-.0005?-ro.y/rd.y:30.;
  if(uClose<.5&&uTitle.z>0.)c+=carousel(ro,rd,far);
  return c+sparks(ro,rd,far+.1);
}
"""


class Record(World):
    name = "record"
    suits = dict(half=0.6, vocal=0.6, four=0.5, calm=0.5, dark=0.3, broken=0.3)
    sort = "object"
    shots = 4
    orders = ((0, 1, 2, 3), (1, 0, 3, 2), (2, 1, 0, 3))
    brightest = 26.0
    film = Film(exposure=1.25, glow=0.16, spread=0.55, streak=0.18, vignette=0.32, vivid=1.22, contrast=0.4)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)
        self.hop = Spring(0.0, 0.16, 0.35)

    def begin(self, s):
        self.angle, self.kicks, self.ride, self.shot = 6.28 * s.seed[3], s.kicks, 0.0, -1
        self.hop.jump(0.0)

    def camera(self, s):
        kind, q = self.position(s), s.shot_t
        side = -1 if s.seed[2] < 0.5 else 1
        push = 1 - math.exp(-0.7 * q)
        if kind == 0:               # all of it, from the edge
            a = side * (0.62 - 0.10 * q)
            r = mix(5.0, 4.5, push)
            return Camera(at=(r * math.sin(a), 1.75, r * math.cos(a)), to=(0.1, 0.05, 0.3), fov=40, roll=0.06 * side, lens=0.05, focus=r - 1.2)
        if kind == 1:               # the needle
            r = mix(0.95, 0.78, push)
            return Camera(at=(-0.62 * r, 0.20 + 0.10 * push, TIP + 0.86 * r), to=(0.07, 0.075, TIP), fov=34, roll=-0.07, lens=0.013, focus=r * 1.05)
        if kind == 2:               # from above
            a = side * (0.4 + 0.25 * q)
            return Camera(at=(0.0, mix(5.6, 4.9, push), 0.02), to=(0, 0, 0), up=(math.sin(a), 0, -math.cos(a)), fov=58)
        # right above the grooves, towards the needle
        return Camera(at=(-1.75 + 0.42 * q, 0.15, TIP + 0.18 - 0.42), to=(0.15, 0.10, TIP - 0.04), fov=46, roll=0.05, lens=0.014, focus=1.75 - 0.42 * q)

    def draw(self, s):
        close = self.position(s) in (1, 3)
        flat = self.position(s) == 2
        # Slow motion from up close, and a push on every kick.
        turn = s.dt * ((0.035 + 0.16 * s.kick) if close else (0.9 + 2.6 * s.kick))
        self.angle -= turn
        self.ride += turn * (1.0 if flat else 0.35)
        if s.shot != self.shot:
            # The title comes from the right and passes right in front of the camera.
            self.shot = s.shot
            x, _, z = self.camera(s).at
            self.ride = math.atan2(z, x) - (2.2 if flat else 0.5)
        if s.kicks != self.kicks:
            self.kicks = s.kicks
            self.hop.speed += 0.35 if close else 0.8
        lift = max(0.0, self.hop.to(0.0, s.dt))
        width = self.stage.letters.words[0]
        around = 2 * math.pi * (1.15 if flat else 1.34)
        size = min(0.55 if flat else 0.62, around / 2.2 / width)
        count = max(1, int(around / (width * size + 0.35)))
        self.stage.draw(self.shader, uSpin=self.angle % (2 * math.pi), uRide=self.ride % (2 * math.pi), uClose=float(close), uLift=lift * 0.35,
                        uTitle=(size, float(count), -1.0 if flat else 0.10 + 0.10 * s.kick))
