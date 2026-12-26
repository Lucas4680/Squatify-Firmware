"""The song goes swimming.

A pool in the sun. The mosaic on its floor is the cover, and it wobbles
because there is water above it: real waves, and the light that they bundle
into bright nets. The letters of the title and the buttons of the player are
air toys. Every kick is a jump into the water. And somebody we know lies on an
air bed and enjoys all of it.
"""

import math

import moderngl
import numpy as np
import skia

from ...motion import clamp, mix
from ..letters import SIZE
from .base import Camera, Film, World

SIDE = 8.0                      # metres that the pictures of the water cover, then it repeats
WAVES, SURFACE, LIGHT, TOP = 256, 512, 768, 1280        # pixels of those pictures
NET = 300                       # the light goes through the water in so many rows and columns
SPEED = 2.1                     # of waves, in metres per second
MOST = 72                       # toys
LETTER, ICON, RING, BED = range(4)
COLUMNS, ROWS = 8, 4            # icons in one picture

# What floats around: from 24 x 24 units, how thick the lines are, filled?
ICONS = (
    ("M8.5 6.2v11.6L17.8 12z", 4.6, True),                                                   # play
    ("M8 6.5v11M16 6.5v11", 5.4, False),                                                     # pause
    ("M6 7.2v9.6l7-4.8zM18 7v10", 3.6, True),                                                # next
    ("M12 19.2 5.2 12.4A4 4 0 0 1 11 6.9l1 1 1-1a4 4 0 0 1 5.8 5.5z", 3.4, True),            # heart
    ("M9 17.5V6l10-1.8v11.6M8.9 17.6a2 2 0 1 1-4 0 2 2 0 0 1 4 0zM18.9 15.8a2 2 0 1 1-4 0 2 2 0 0 1 4 0z", 3.6, False),
    ("M12.8 3.5 5.5 13h5l-1.3 7.5L18 10.6h-5.4z", 2.6, True),                                # bolt
    ("M12 4.2l2.3 4.9 5.4.7-4 3.7 1 5.3-4.7-2.6-4.7 2.6 1-5.3-4-3.7 5.4-.7z", 3.2, True),    # star
    ("M5 12c2-5 5 5 7 0s5 5 7 0", 4.6, False),                                               # a wave
)

BOTH = """
const float SIDE=%.1f,DEEP=1.15;
""" % SIDE

SPREAD = """
layout(local_size_x=8,local_size_y=8) in;
layout(rg32f,binding=0) readonly uniform image2D now;      // height, how fast it changes
layout(rg32f,binding=1) writeonly uniform image2D next;
uniform float uDt;uniform vec4 uSplash[4];                 // place, strength, size
ivec2 n=imageSize(now),p=ivec2(gl_GlobalInvocationID.xy);
float at(int x,int y){return imageLoad(now,(p+ivec2(x,y)+n)%%n).r;}
void main(){
  vec2 c=imageLoad(now,p).rg;float dx=SIDE/float(n.x);
  float bend=(at(1,0)+at(-1,0)+at(0,1)+at(0,-1))*2./3.+(at(1,1)+at(-1,1)+at(1,-1)+at(-1,-1))/6.-c.r*10./3.;
  c.g+=uDt*(%.2f*bend/(dx*dx));c.g*=exp(-uDt*.75);c.r=(c.r+uDt*c.g)*exp(-uDt*.35);
  for(int i=0;i<4;i++)if(uSplash[i].z!=0.){
    vec2 d=abs((vec2(p)+.5)*dx-SIDE*.5-uSplash[i].xy);d=min(d,SIDE-d);float r=dot(d,d)/sq(uSplash[i].w);
    c.r-=uSplash[i].z*(1.-r)*exp(-r);}
  imageStore(next,p,vec4(c,0.,0.));
}
""" % SPEED ** 2

# The waves, and on top of them small ones that come from everywhere.
HEIGHT = """
layout(local_size_x=8,local_size_y=8) in;
layout(r32f,binding=0) writeonly uniform image2D o;
layout(binding=6) uniform sampler2D tWaves;
uniform float uRipple,uHum;
float wave(vec2 u){                             // soft between the pixels
  vec2 s=vec2(textureSize(tWaves,0)),p=u*s-.5,i=floor(p),f=p-i,a=f*f,b=a*f;
  vec2 w0=(1.-3.*f+3.*a-b)/6.,w1=(4.-6.*a+3.*b)/6.,w2=(1.+3.*f+3.*a-3.*b)/6.,w3=b/6.,g0=w0+w1,g1=w2+w3;
  vec4 q=vec4(i-.5+w1/g0+.0,i+1.5+w3/g1)/s.xyxy+.5/s.xyxy*0.;q+=vec4(0.)+vec4(.5,.5,.5,.5)/s.xyxy;
  return g0.y*(g0.x*textureLod(tWaves,q.xy,0.).r+g1.x*textureLod(tWaves,q.zy,0.).r)
        +g1.y*(g0.x*textureLod(tWaves,q.xw,0.).r+g1.x*textureLod(tWaves,q.zw,0.).r);}
void main(){
  ivec2 p=ivec2(gl_GlobalInvocationID.xy);vec2 u=(vec2(p)+.5)/vec2(imageSize(o)),x=u*SIDE;
  float h=wave(u);
  for(int i=0;i<14;i++){
    float a=float(i)*2.399+.4,l=mix(1.25,.17,pow(float(i)/13.,.7));                         // direction, length
    vec2 k=round(SIDE/l*vec2(cos(a),sin(a)));l=SIDE/max(length(k),1.);
    h+=uRipple*.0058*pow(l,1.15)*sin(TAU*dot(k,u)-uTime.x*sqrt(9.8*TAU/l)*.8+float(i)*1.7);}
  h+=uHum*.0042*(cos(x.x*TAU/.25)+cos(x.y*TAU/.25))*cos(uTime.x*19.);                       // deep notes make patterns
  imageStore(o,p,vec4(h));
}
"""
SLOPE = """
layout(local_size_x=8,local_size_y=8) in;
layout(r32f,binding=0) readonly uniform image2D a;
layout(rgba16f,binding=1) writeonly uniform image2D o;     // height, how steep it is to the right and towards us
void main(){ivec2 p=ivec2(gl_GlobalInvocationID.xy),n=imageSize(a);
  #define A(x,y) imageLoad(a,(p+ivec2(x,y)+n)%n).r
  float k=float(n.x)/SIDE*.5;
  imageStore(o,p,vec4(A(0,0),(A(1,0)-A(-1,0))*k,(A(0,1)-A(0,-1))*k,0.));}
"""

# A net of light falls into the water. Where its knots come together on the
# floor, it is bright.
NET_VS = """
layout(binding=6) uniform sampler2D tSurface;
uniform vec3 uSun;uniform int uNet;
out vec2 from;
void main(){
  vec2 u=(vec2(gl_VertexID>>1,gl_InstanceID+(gl_VertexID&1))/float(uNet)-.5)*1.28+.5;
  vec2 g=textureLod(tSurface,u,0.).gb;vec3 r=refract(-uSun,normalize(vec3(-g.x,1.,-g.y)),.75);
  from=u*SIDE;gl_Position=vec4((from+r.xz/max(-r.y,.2)*DEEP)/SIDE*2.-1.,0.,1.);}
"""
NET_FS = """
in vec2 from;out vec4 o;
void main(){vec2 a=dFdx(from),b=dFdy(from);o=vec4(min(abs(a.x*b.y-a.y*b.x)*%.1f,9.));}
""" % (LIGHT / SIDE) ** 2

TOYS = """
struct Toy{vec4 a,b,c;};    // place, turned by, size in metres | what, which one, colour, how fat | half its width and height, how high it jumps, -
layout(std430,binding=1) readonly buffer Toys{Toy toy[];};
"""
# All toys from above: how high they are, and which part of which one is there.
TOP_VS = TOYS + """
layout(binding=6) uniform sampler2D tSurface;
flat out int id;out vec2 q,off;flat out vec3 ride;
void main(){
  id=gl_InstanceID;Toy k=toy[id];q=(vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.)*(k.c.xy+.06/k.a.w);
  float s=sin(k.a.z),c=cos(k.a.z);vec2 d=vec2(q.x*c-q.y*s,q.x*s+q.y*c)*k.a.w;off=vec2(d.x,-d.y);
  vec3 w=vec3(0.);for(int i=0;i<4;i++)w+=.25*textureLod(tSurface,(k.a.xy+.11*vec2((i&1)*2-1,(i>>1)*2-1))/SIDE+.5,0.).rgb;
  ride=vec3(w.r+k.c.z,w.gb*.8);gl_Position=vec4((k.a.xy+off)/SIDE*2.,0.,1.);}
"""
TOP_FS = TOYS + """
layout(binding=10) uniform sampler2D tIcons;
flat in int id;in vec2 q,off;flat in vec3 ride;
layout(location=0) out float height;layout(location=1) out vec4 info;
float shape(int what,int which,vec2 q){
  if(what==0)return letter(which,q);
  if(what==1){vec2 c=clamp(q,-.48,.48);return textureLod(tIcons,(vec2(which%8,3-which/8)+c+.5)/vec2(8.,4.),0.).r+length(q-c);}
  if(what==2)return abs(length(q)-.345)-.135;
  return box(q,vec2(.94,.36))-.06;}
void main(){
  Toy k=toy[id];int what=int(k.b.x);float d=shape(what,int(k.b.y),q)*k.a.w,R=k.b.w;if(d>.05)discard;
  float x=clamp(-d/R,0.,1.),y=R*pow(sin(x*PI*.5),.75);
  if(what==3){float f=abs(fract(q.y*6.25+.5)*2.-1.);y*=.62+.38*sqrt(max(0.,1.-f*f*.95));      // an air bed is made of tubes
    y=max(y,R*1.35*smoothstep(.66,.74,q.x)*sqrt(max(0.,1.-sq(1.-min(x*1.2,1.)))));}           // and has a pillow
  height=ride.x+dot(ride.yz,off)+(d>0.?-d:y)+.01;
  info=vec4(q,float(id)+.5,d);gl_FragDepth=.5-.45*clamp(height,-1.,1.);}
"""

CODE = BOTH + TOYS + """
layout(binding=6) uniform sampler2D tSurface;
layout(binding=7) uniform sampler2D tTop;
layout(binding=8) uniform sampler2D tInfo;
layout(binding=9) uniform sampler2D tNet;
uniform vec3 uSun,uPool,uSky,uLow,uTone[3];     // to the sun; the colours of the water, the sky above and far away, the toys
uniform vec4 uBall,uDuck,uBed;                  // place, height, turned by
uniform vec4 uJump[3];                          // the last splashes: place, seconds since, strength
uniform vec4 uGuy;                              // how he moves: foot, head, mouth, -
uniform float uShift;
const float EDGE=-2.35,HIGH=.46,RB=.27;
const vec3 MOSAIC=vec3(0.,-.62,1.32);           // middle, half its size

// ---------------------------------------------------------- those with a body
float egg(vec3 p,vec3 r){float a=length(p/r);return a*(a-1.)/max(length(p/(r*r)),1e-4);}
vec2 duck(vec3 p){                              // looks to the right. 0 body, 1 beak, 2 glasses
  float s=abs(p.z),d=egg(p-vec3(-.02,.09,0.),vec3(.31,.185,.225));
  d=smin(d,stick(p,vec3(-.20,.14,0.),vec3(-.36,.27,0.),.040),.14);
  d=smin(d,egg(vec3(p.x+.05,p.y-.16,s-.19),vec3(.17,.095,.05)),.035);
  d=smin(d,length(p-vec3(.17,.40,0.))-.158,.11);
  vec2 o=vec2(d,0.);
  d=smin(egg(p-vec3(.345,.385,0.),vec3(.085,.026,.075)),egg(p-vec3(.335,.358,0.),vec3(.070,.020,.065)),.01);if(d<o.x)o=vec2(d,1.);
  vec3 q=vec3(p.x-.17,p.y-.455,s);d=box(vec3(abs(length(q.xz)-.170),q.y+.1*max(0.,.03-abs(q.z-.075)),0.),vec3(.007,.042,1.));
  d=max(d,-(q.x-.02));if(d<o.x)o=vec2(d,2.);
  return o;}
const vec3 HEAD=vec3(.69,.43,0.);
#define NOD (.62+.16*uGuy.y)
vec2 guy(vec3 p){                               // on his back, the head at +x. 0 suit, 1 gloves and shoes, 2 case, 3 screen
  float s=abs(p.z),f=uGuy.x;vec2 o;
  float d=stick(p,vec3(-.04,.27,0.),vec3(.34,.30,0.),.085);
  d=smin(d,length((p-vec3(.37,.29,0.))*vec3(1.,1.,.72))-.085,.06);
  vec3 q=vec3(p.xy,s);
  d=smin(d,stick(q,vec3(.38,.29,.11),vec3(.58,.24,.45),.040),.05);
  d=min(d,stick(q,vec3(.58,.24,.45),vec3(.83,.25,.30),.036));
  vec3 k1=vec3(-.40,.56,.10),a1=vec3(-.64,.24,.12),k2=vec3(-.36,.60,-.02),a2=vec3(-.60,.56+.10*f,.17);
  d=smin(d,stick(p,vec3(-.08,.27,.07),k1,.055),.05);d=min(d,stick(p,k1,a1,.045));
  d=smin(d,stick(p,vec3(-.08,.27,-.07),k2,.055),.05);d=min(d,stick(p,k2,a2,.045));o=vec2(d,0.);
  d=min(stick(p,a1+vec3(.02,-.02,0.),a1+vec3(-.13,-.02,.02),.062),stick(p,a2,a2+vec3(-.03,.13+.03*f,.02),.062));
  d=min(d,length(q-vec3(.86,.26,.28))-.075);if(d<o.x)o=vec2(d,1.);
  vec3 h=p-HEAD;h.xy*=rot(NOD);
  d=box(h,vec3(.225,.115,.320)-.035)-.035;float w=box(vec2(h.z+.045,h.x),vec2(.210,.155))-.012;
  d=max(d,-max(w,abs(h.y-.125)-.02));if(d<o.x)o=vec2(d,2.);
  d=max(w-.004,abs(h.y-.104)-.006);if(d<o.x)o=vec2(d,3.);
  return o;}

vec3 toGuy(vec3 p){vec2 q=(p.xz-uBed.xy)*rot(-uBed.w);return vec3(q.x,p.y-uBed.z,q.y);}
vec3 toDuck(vec3 p){vec2 q=(p.xz-uDuck.xy)*rot(-uDuck.w);return vec3(q.x,p.y-uDuck.z,q.y);}
vec3 dirTo(vec2 a,float w,vec3 d){vec2 q=a*rot(-w);return vec3(q.x,d.y,q.y);}

// The nearest of them. what: 1 ball, 2 duck, 3 guy, 4 parasol, 5 the edge of the pool, and which part of it
float solid(vec3 ro,vec3 rd,float far,out int what,out float part){
  what=0;part=0.;float best=far;
  vec2 h=hitBall(ro,rd,uBall.xyz,RB);if(h.x>0.&&h.x<best){best=h.x;what=1;}
  h=hitBall(ro,rd,vec3(uDuck.x,uDuck.z+.24,uDuck.y),.47);
  if(h.y>0.&&h.x<best){float t=max(h.x,0.);vec3 a=toDuck(ro),b=dirTo(rd.xz,uDuck.w,rd);
    for(int i=0;i<44;i++){vec2 d=duck(a+b*t);if(d.x<.0009*(1.+t)){best=t;what=2;part=d.y;break;}t+=d.x*.85;if(t>min(h.y,best))break;}}
  vec3 a=toGuy(ro),b=dirTo(rd.xz,uBed.w,rd);h=hitBox(a,b,vec3(.08,.45,0.),vec3(.95,.42,.60));
  if(h.y>0.&&h.x<best){float t=max(h.x,0.);
    for(int i=0;i<52;i++){vec2 d=guy(a+b*t);if(d.x<.0009*(1.+t)){best=t;what=3;part=d.y;break;}t+=d.x*.92;if(t>min(h.y,best))break;}}
  for(int i=0;i<2;i++){                         // parasols: a piece of a ball
    vec3 c=vec3(i==0?-2.25:2.05,.10,EDGE-.95-.25*float(i));h=hitBall(ro,rd,c,1.30);
    for(int k=0;k<2;k++){float t=k==0?h.x:h.y;if(t>0.&&t<best){vec3 p=ro+rd*t-c;if(p.y>.92){best=t;what=4;part=float(i);}}}
    vec3 q=ro-c;float A=dot(rd.xz,rd.xz),B=dot(q.xz,rd.xz),D=B*B-A*(dot(q.xz,q.xz)-.0007);
    if(D>0.){float t=(-B-sqrt(D))/A,y=ro.y+rd.y*t;if(t>0.&&t<best&&y>0.&&y<1.3){best=t;what=4;part=2.;}}}
  h=hitBox(ro,rd,vec3(0.,-.95,EDGE-10.),vec3(40.,1.05,10.));if(h.x>0.&&h.x<best){best=h.x;what=5;}
  return what>0?best:-1.;}
float shade2(vec2 p){                           // how close they are to p, seen from the sun
  float d=length(p-uBall.xz)-RB*.9;
  vec3 q=toDuck(vec3(p.x,0.,p.y));d=min(d,min(length(q.xz*vec2(.72,1.))-.21,length(q.xz-vec2(.17,0.))-.15));
  q=toGuy(vec3(p.x,0.,p.y));return min(d,box(q.xz-vec2(.02,0.),vec2(.94,.36))-.06);}

// ------------------------------------------------------------------- the toys
float top(vec2 p){return textureLod(tTop,p/SIDE+.5,0.).r;}
float toys(vec3 ro,vec3 rd,float far,float most){
  float s=ro.y>HIGH?(HIGH-ro.y)/min(rd.y,-1e-4):0.;if(ro.y>HIGH&&rd.y>=0.)return -1.;
  float e=min(far,rd.y<0.?(-.04-ro.y)/rd.y:(HIGH-ro.y)/max(rd.y,1e-4));e=min(e,s+9.);if(e<=s)return -1.;
  float n=clamp(length(rd.xz)*(e-s)/.036,6.,most),step_=(e-s)/n,last=s,t=s+step_*rnd();
  for(int i=0;i<int(n)+1;i++){
    vec3 p=ro+rd*t;
    if(p.y<top(p.xz)){float b=t;for(int k=0;k<6;k++){float m=.5*(last+b);p=ro+rd*m;if(p.y<top(p.xz))b=m;else last=m;}
      return top((ro+rd*b).xz)>.012?b:-1.;}
    last=t;t+=step_;if(t>e)break;}
  return -1.;}

// ----------------------------------------------------------------- light
vec3 heaven(vec3 d,bool sun){
  float y=max(d.y,0.);vec3 c=mix(uLow,uSky,pow(y,.45));
  float w=fog(vec3(d.xz/(d.y+.25)*.22+uTime.x*.004,.2));c=mix(c,vec3(1.05),smoothstep(.50,.78,w)*smoothstep(.0,.25,d.y)*.75);
  // trees behind the pool
  float a=atan(d.x,-d.z),k=.055+.06*noise(vec2(a*9.,3.))+.05*noise(vec2(a*31.,7.));
  if(d.z<0.)c=mix(mix(uDeep.rgb*2.+uTint.rgb*.10,uTint.rgb*.35,noise(vec2(a*60.,d.y*90.))),c,smoothstep(k-.006,k+.006,d.y));
  if(sun)c+=vec3(1.,.95,.85)*26.*smoothstep(.9965,.9990,dot(d,uSun));
  return c;}
const vec3 SUN=vec3(1.,.95,.86)*2.15;
float shadow(vec3 p){                           // is there something between here and the sun?
  float s=1.,k=(HIGH-p.y)/uSun.y/6.,j=rnd();
  for(int i=0;i<6;i++){vec3 q=p+uSun*k*(float(i)+j);if(q.y<top(q.xz)-.012){s=.0;break;}}
  vec2 q=p.xz+uSun.xz/uSun.y*max(0.,.22-p.y);
  return s*smoothstep(-.03,.03,shade2(q)+(p.y>.12?9.:0.));}

vec3 plastic(vec3 k,vec3 n,vec3 rd,float light,float shine){       // thin, tight and shiny
  vec3 r=reflect(rd,n);if(r.y<0.)r.y=-r.y*.4;
  float c=max(0.,dot(n,-rd)),l=max(0.,dot(n,uSun));
  vec3 o=k*(SUN*(l*.85+.10)*light+uSky*(.34+.22*n.y)+vec3(.30)+uPool*.28*max(0.,.55-n.y));
  o+=k*k*SUN*.22*light;                                                                              // some light goes through
  return o+(heaven(r,false)*fresnel(c,.04)*.9+SUN*light*(7.*pow(max(0.,dot(r,uSun)),420.)+.35*pow(max(0.,dot(r,uSun)),24.)))*shine;}

vec3 painted(Toy k,vec2 q,float d,int id){
  int what=int(k.b.x),c=int(k.b.z+uShift)%3;vec3 a=uTone[c],b=uTone[(c+1)%3];const vec3 white=vec3(.88,.87,.84);
  if(what==0)return mix(a,white,smoothstep(-.020,-.013,d));
  if(what==1)return mix(a,white,smoothstep(-.026,-.019,d));
  if(what==2){float w=atan(q.y,q.x),r=length(q);
    if(k.b.y<.5)return mix(white,a,step(.5,fract(w/TAU*4.)));
    // a doughnut
    vec3 o=vec3(.72,.40,.17);float e=.115+.018*sin(w*7.)+.010*sin(w*13.+1.);
    if(abs(r-.345)<e){o=a*.95;vec2 g=q*15.,i=floor(g);vec2 h=h22(i+float(id));g=(fract(g)-.5-.3*(h-.5))*rot(h.x*9.);
      if(box(g,vec2(.20,.03))<.055&&h.y>.25)o=h.x<.35?white:h.x<.7?b:uTone[(c+2)%3];}
    return o;}
  return mix(white,a,step(.5,fract(q.y*3.125+.25)))*(q.x>.70?1.:1.);}

vec3 toyLight(vec3 p,vec3 rd){
  vec2 u=p.xz/SIDE+.5;const float e=1.25/1280.;
  vec3 n=normalize(vec3(textureLod(tTop,u-vec2(e,0),0.).r-textureLod(tTop,u+vec2(e,0),0.).r,2.*e*SIDE,
                        textureLod(tTop,u-vec2(0,e),0.).r-textureLod(tTop,u+vec2(0,e),0.).r));
  // Whose edge is this? The one next to it that is there.
  ivec2 m=ivec2(u*vec2(textureSize(tInfo,0)));vec4 i=texelFetch(tInfo,m,0);
  for(int k=0;k<8&&i.z<=0.;k++)i=texelFetch(tInfo,m+ivec2(k<4?(k&1)*2-1:((k&1)*2-1)*(k<6?1:0),k<4?(k>>1)*2-1:(k<6?0:(k&1)*2-1)),0);
  if(i.z<=0.)return uPool*.3;
  int id=int(i.z);
  Toy k=toy[id];
  float seam=exp(i.w*26.);                      // folds near the edge
  n=normalize(n+seam*.55*(fog4(vec3(i.xy*vec2(2.7)*k.a.w/.5,float(id)*.37)).xyz-.5)*vec3(1.,.2,1.));
  vec3 c=painted(k,i.xy,i.w,id);
  c*=mix(.62,1.,smoothstep(.0,.05,p.y));
  return plastic(c,n,rd,shadow(p+n*.012),1.);}

vec3 looks(vec2 u){                             // his face. u: -1..1
  vec3 c=mix(uTone[1],vec3(1.),.25)*1.25,ink=vec3(.012);
  vec2 g=(floor(vec2(u.x*1.35,u.y-.16)/.085)+.5)*.085;float x=abs(g.x);
  float m=mix(max(abs(length(u*vec2(1.35,1.)-vec2(0.,-.05))-.52)-.055,u.y+.36),box(u*vec2(1.35,1.)+vec2(0.,.46),vec2(.20,.05+.17*uGuy.z))-.07,step(.25,uGuy.z));
  c=mix(ink,c,smoothstep(0.,.03,m));
  if(abs(g.y-.18)<.05&&x<1.05||x>.10&&x<.94&&g.y<.2&&g.y>-.28+.10*step(.62,abs(x-.52)*2.))c=vec3(.006)+1.3*step(abs(g.x-g.y-.62*sign(g.x)+.2),.05);
  return c;}

vec3 bodyLight(vec3 p,vec3 rd,int what,float part){
  vec3 n,c;float l,shine=1.;
  if(what==1){n=(p-uBall.xyz)/RB;vec3 q=n;q.xy*=rot(.5);q.yz*=rot(uBall.w);q.xz*=rot(uBall.w*.6);
    float a=atan(q.x,q.z)/TAU*6.;int i=int(floor(a+6.));c=(i&1)==0?vec3(.88,.87,.84):uTone[(i/2)%3];if(abs(q.y)>.955)c=vec3(.88,.87,.84);
    l=shadow(p+n*.02);return plastic(c,n,rd,l,1.);}
  if(what==2){vec3 q=toDuck(p);vec2 e=vec2(.0015,-.0015);
    n=normalize(e.xyy*duck(q+e.xyy).x+e.yyx*duck(q+e.yyx).x+e.yxy*duck(q+e.yxy).x+e.xxx*duck(q+e.xxx).x);n.xz=n.xz*rot(uDuck.w);
    c=part<.5?uTone[0]:part<1.5?uTone[1]:vec3(.012);return plastic(c,n,rd,max(shadow(p+n*.02),step(.12,p.y)),part>1.5?1.6:1.);}
  if(what==3){vec3 q=toGuy(p);vec2 e=vec2(.0015,-.0015);
    n=normalize(e.xyy*guy(q+e.xyy).x+e.yyx*guy(q+e.yyx).x+e.yxy*guy(q+e.yxy).x+e.xxx*guy(q+e.xxx).x);vec3 w=n;w.xz=n.xz*rot(uBed.w);
    if(part>2.5){vec3 h=q-HEAD;h.xy*=rot(NOD);vec2 u=vec2(h.z+.045,h.x)/vec2(.222,.167);u.x=-u.x;
      return looks(u)+heaven(reflect(rd,w),false)*fresnel(max(0.,dot(w,-rd)),.03)*.5;}
    // What is between him and the sun: himself
    float t=.03,s=1.;vec3 d=dirTo(uSun.xz,uBed.w,uSun);for(int i=0;i<9;i++){float g=guy(q+n*.01+d*t).x;s=min(s,g*14./t*.12+.0);t+=max(g,.02);if(s<.01||t>.9)break;}
    c=part<.5?vec3(.030,.032,.038):part<1.5?vec3(.80):vec3(.045,.046,.052);
    return plastic(c,w,rd,clamp(s,0.,1.),part<.5?.35:.8);}
  if(what==4){
    if(part>1.5)return vec3(.7)*(uSky*.5+.4);
    vec3 m=vec3(part<.5?-2.25:2.05,.10,EDGE-.95-.25*part),q=p-m;n=normalize(q);bool under=dot(n,rd)>0.;if(under)n=-n;
    float a=atan(q.x,q.z)/TAU*8.+.3;c=(int(floor(a+8.))&1)==0?vec3(.90,.89,.86):uTone[int(part)*2%3];
    if(under)return c*(SUN*.42+uSky*.25);
    return c*(SUN*max(0.,dot(n,uSun))*.9+uSky*.45+.12);}
  // the edge of the pool: warm stone
  if(p.y>.095){
    vec2 g=p.xz/vec2(.62,.62);g.x+=.5*floor(g.y);vec2 f=abs(fract(g)-.5);float h=h21(floor(g));
    c=vec3(.80,.77,.71)*(.88+.14*h)*(1.-.45*smoothstep(.480,.495,max(f.x,f.y)));if(p.z>EDGE-.22)c=vec3(.93,.91,.87);
    vec2 s=p.xz+uSun.xz/uSun.y*1.1;float k=1.;for(int i=0;i<2;i++)k*=smoothstep(.86,.92,length(s-vec2(i==0?-2.25:2.05,EDGE-.95-.25*float(i))));
    return c*(SUN*uSun.y*(k*.9+.1)*.8+uSky*.42);}
  float y=smoothstep(.02,.03,abs(fract(p.x/.15)-.5)*.15)*0.;
  return vec3(.90,.89,.86)*(uSky*.35+uPool*.22+SUN*.10)*(1.-.4*y);}

// ------------------------------------------------------------------- the water
vec3 mosaic(vec2 p,out float gold){
  vec2 u=(p-MOSAIC.xy)/MOSAIC.z;float e=max(abs(u.x),abs(u.y)),size=e<1.12?.03143:.110;          // small stones for the picture
  vec2 i=floor(p/size),f=abs(fract(p/size)-.5);float h=h21(i);u=((i+.5)*size-MOSAIC.xy)/MOSAIC.z;
  vec3 c;gold=0.;
  if(e<1.)c=coverLod(vec2(u.x,-u.y)*.5+.5,2.6)*(.86+.28*h)*1.9;
  else if(e<1.06)c=vec3(.95)*(.88+.15*h);
  else if(e<1.12)c=uTone[0]*(.8+.3*h);
  else c=mix(vec3(.92),uPool,.40+.32*h);
  return mix(c,e<1.?c*.75:vec3(.60)*mix(vec3(1.),uPool,.4),smoothstep(.0,.007,max(f.x,f.y)*size-.5*size+.0065));}
float net(vec2 p){return textureLod(tNet,p/SIDE+.5,0.).r;}
vec3 deep(vec3 p,vec3 rd){                      // what a ray sees that goes on in the water
  float s=(DEEP+p.y)/max(-rd.y,.12);vec3 q=p+rd*s;bool wall=false;
  if(q.z<EDGE){s=(EDGE-p.z)/min(rd.z,-1e-3);q=p+rd*s;wall=true;}
  float g;vec3 k=wall?mosaic(vec2(q.x,q.y+8.),g):mosaic(q.xz,g);
  vec3 r=refract(-uSun,vec3(0,1,0),.75);float up=(DEEP+(wall?q.y:-DEEP))/-r.y;
  vec2 a=q.xz-r.xz*(wall?-q.y:DEEP)/-r.y;                                      // where its sunlight came in
  a+=(rnd2()-.5)*.045;
  float open=smoothstep(.0,-.012,top(a))*smoothstep(-.02,.02,shade2(a));
  float spark=wall?net(vec2(q.x,q.y*1.4)):net(q.xz);
  vec3 l=SUN*.80*open*(wall?.35:1.)*(.16+.84*spark*(1.+.75*uKick.x))+uPool*.34+.14;
  vec3 through=exp(-(1.-uPool)*vec3(.62)*(s+.55));
  return k*l*through+uPool*.05*(1.-exp(-s*.8));}

vec3 drops(vec3 ro,vec3 rd,float far,vec3 c){
  for(int k=0;k<3;k++){vec4 j=uJump[k];if(j.z>.95||j.w<.05)continue;
    vec3 m=vec3(j.x,.45,j.y);vec2 b=hitBall(ro,rd,m,1.25);if(b.y<0.)continue;
    float e=1.-exp(-3.*j.z)*0.;
    for(int i=0;i<26;i++){vec3 h=h33(vec3(float(i),floor(j.x*977.),7.*j.w));float a=TAU*h.x,s=j.z*1.25;
      vec3 v=vec3(cos(a)*(.25+.85*h.y),(1.5+3.1*h.z)*sqrt(j.w),sin(a)*(.25+.85*h.y)),p=vec3(j.x,0.,j.y)+v*s;p.y-=4.9*s*s;if(p.y<0.)continue;
      float r=(.010+.028*sq(h31(h*91.)))*(1.-.4*j.z);vec2 t=hitBall(ro,rd,p,r);
      if(t.x>0.&&t.x<far){vec3 n=normalize(ro+rd*t.x-p);far=t.x;
        c=mix(uPool*.55*uSky+.35,heaven(reflect(rd,n),false)*1.3,.25+.75*fresnel(max(0.,dot(n,-rd)),.1))+SUN*5.*pow(max(0.,dot(reflect(rd,n),uSun)),60.);}}}
  return c;}

// What comes out of the water. n: where the surface faces, F: how much of the light is reflected instead.
vec3 water(vec3 p,vec3 rd,out vec3 n,out float F,out float foam){
  vec4 w=textureLod(tSurface,p.xz/SIDE+.5,0.);n=normalize(vec3(-w.g,1.,-w.b));
  if(dot(n,-rd)<.02)n=normalize(n-rd*.1);
  F=fresnel(max(0.,dot(n,-rd)),.02);foam=0.;
  for(int k=0;k<3;k++){vec4 j=uJump[k];if(j.z>1.6)continue;float d=length(p.xz-j.xy),a=.12+.85*(1.-exp(-2.2*j.z));       // where somebody has jumped in
    float m=(smoothstep(a,a*.55,d)*.7*exp(-3.4*j.z)+exp(-sq((d-a)/(.05+.10*j.z)))*exp(-1.9*j.z))*j.w,f=fog(vec3(p.xz*1.7,j.x+uTime.x*.07))*.62+fog4(vec3(p.xz*3.9,j.y)).z*.62;
    foam=max(foam,clamp(smoothstep(.98-.62*m,1.10-.50*m,f+.22*m)*min(1.,m*3.),0.,.94));}
  return deep(p,refract(rd,n,.75))*mix(.55,1.,smoothstep(-.002,-.045,top(p.xz)));}

vec3 world(vec3 ro,vec3 rd,float t){
  vec3 sum=vec3(0.),much=vec3(1.),o=ro,d=rd;float first=60.;
  for(int bounce=0;bounce<2;bounce++){
    int what;float part,best=solid(o,d,bounce==0?60.:30.,what,part),w=-1.;if(best<0.)best=60.;
    if(d.y<0.&&bounce==0){w=-o.y/d.y;for(int i=0;i<2;i++)w=(textureLod(tSurface,(o+d*w).xz/SIDE+.5,0.).r-o.y)/d.y;
      if(o.z+d.z*w<EDGE)w=-1.;}
    float b=toys(o,d,bounce==0?best:min(best,4.),bounce==0?64.:26.);
    if(b>0.){best=b;what=9;}
    if(w>0.&&w<best){best=w;what=10;}
    if(bounce==0)first=best;
    vec3 p=o+d*best;
    if(what!=10){sum+=much*(what==0?heaven(d,true):what==9?toyLight(p,d):bodyLight(p,d,what,part));break;}
    vec3 n;float F,foam;vec3 c=water(p,d,n,F,foam);
    sum+=much*foam*1.05*(SUN*.40+uSky*.25);much*=1.-foam;
    float often=min(1.,F*1.2+.02);              // as many rays go on as there is to see in the reflection
    if(rnd()>=often){sum+=much*c;break;}
    F/=often;sum+=much*c*(1.-F);much*=F;
    o=p+vec3(0.,.004,0.);d=reflect(d,n);d.y=abs(d.y);
  }
  return drops(ro,rd,first,sum);
}
"""


class Pool(World):
    name = "pool"
    suits = dict(bright=0.9, four=0.7, vocal=0.6, half=0.3, hard=-0.1, dark=-0.4)
    sort = "party"
    daylight = True
    shots = 4
    steps = True
    orders = ((0, 2, 1, 3), (1, 0, 3, 2), (0, 3, 2, 1))
    film = Film(exposure=0.88, glow=0.12, spread=0.6, streak=0.03, vignette=0.22, vivid=1.18, contrast=0.35)

    def __init__(self, stage):
        super().__init__(stage)
        gl = stage.gl
        self.spread, self.height, self.slope = (stage.compute(BOTH + c) for c in (SPREAD, HEIGHT, SLOPE))
        self.net, self.top = stage.program(BOTH + NET_VS, NET_FS), stage.program(BOTH + TOP_VS, TOP_FS)
        self.nothing = {p: gl.vertex_array(p.program, []) for p in (self.net, self.top)}
        self.shader = stage.rays(CODE)
        self.waves, self.waves2 = (self._picture(WAVES, 2, "f4") for _ in range(2))
        self.high, self.surface = self._picture(SURFACE, 1, "f4"), self._picture(SURFACE, 4, "f2")
        self.light = self._picture(LIGHT, 1, "f2")
        self.to_light = gl.framebuffer(self.light)
        self.tops, self.info = self._picture(TOP, 1, "f4", False), self._picture(TOP, 4, "f2", False)
        self.info.filter = moderngl.NEAREST, moderngl.NEAREST
        self.to_top = gl.framebuffer([self.tops, self.info], gl.depth_renderbuffer((TOP, TOP)))
        self.table = np.zeros((MOST, 3, 4), np.float32)
        self.toys = gl.buffer(reserve=self.table.nbytes, dynamic=True)
        self.icons = stage.gpu.texture(SIZE, "f2", components=1)
        stage.letters.measure(self._draw_icons(), gl.framebuffer(self.icons), COLUMNS / SIZE[0])

    def _picture(self, n, parts, dtype, again=True):
        t = self.stage.gl.texture((n, n), parts, dtype=dtype)
        t.repeat_x = t.repeat_y = again
        t.filter = moderngl.LINEAR, moderngl.LINEAR
        return t

    @staticmethod
    def _draw_icons():
        w, h = SIZE
        pixels, n = np.zeros((h, w, 4), np.uint8), w // COLUMNS
        canvas = skia.Surface.MakeRasterDirect(
            skia.ImageInfo.Make(w, h, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType), pixels).getCanvas()
        for i, (path, thick, full) in enumerate(ICONS):
            svg = (f"<svg xmlns='http://www.w3.org/2000/svg' width='{n}' height='{n}' viewBox='0 0 24 24' stroke='#fff' "
                   f"stroke-width='{thick}' stroke-linecap='round' stroke-linejoin='round'>"
                   f"<path fill='{'#fff' if full else 'none'}' d='{path}'/></svg>")
            picture = skia.SVGDOM.MakeFromStream(skia.MemoryStream(svg.encode()))
            picture.setContainerSize(skia.Size(n, n))
            canvas.save()
            canvas.translate(i % COLUMNS * n, i // COLUMNS * n)
            picture.render(canvas)
            canvas.restore()
        return pixels[..., 3].copy()

    # -------------------------------------------------------------- who is there

    def begin(self, s):
        rnd = np.random.default_rng(int(s.seed[2] * 1e6))
        self.rnd, self.side = rnd, 1 if s.seed[3] < 0.5 else -1
        self._gather(rnd)
        self.kicks, self.snares, self.jumps, self.waiting = s.kicks, s.snares, [], []
        self.spin = 0.0
        empty = np.zeros((WAVES, WAVES, 2), np.float32).tobytes()
        self.waves.write(empty)
        for i in range(26):             # the water has been moving for a while
            self._waves(0.011, [(*rnd.uniform(-3, 3, 2), rnd.uniform(-0.03, 0.03), rnd.uniform(0.15, 0.4))] if i % 2 else [])
        self._jump(0.0, -0.4, 1.0)

    def _gather(self, rnd):
        """Every toy: what it is, how large, and where it would like to be."""
        words, boxes = self.stage.letters.words, self.stage.letters.boxes
        letters = int(words[3])
        size = min(4.3 / words[0], 1.36)
        self.wide = size * words[0]
        rows = []                       # x, z, turned by, size, what, which, colour, how fat, half width, half height, radius, how strongly it holds on
        for i in range(letters):
            x, y, hw, hh = (float(v) for v in boxes[i])
            rows.append((x * size, 1.44 - y * size, 0.0, 0.93 * size, LETTER, i, i, clamp(0.21 * hh * size, 0.018, 0.12), hw, hh,
                         0.9 * size * min(hw, hh), 16.0))
        k = self.side                   # he is on this side
        rows.append((k * 2.08, -0.62, math.pi / 2 - k * 0.22, 1.0, BED, 0, 0, 0.115, 1.0, 0.42, 0.62, 3.0))
        self.bed = letters
        places = [(-1.95, -1.50), (-2.45, -0.72), (-1.62, -0.62), (-0.55, -2.02), (0.75, -1.98), (-1.20, -1.90), (2.55, 0.80), (-2.65, -0.12),
                  (1.45, 0.42), (-1.55, 0.05)]
        icons = list(rnd.permutation(len(ICONS)))
        for i, (x, z) in enumerate(places):
            x, z = k * x + rnd.uniform(-0.12, 0.12), z + rnd.uniform(-0.10, 0.10)
            if i in (0, 6):
                rows.append((x, z, rnd.uniform(0, 6), 0.78, RING, i // 6, i, 0.10, 0.5, 0.5, 0.36, 1.2))
            else:
                big = rnd.uniform(0.56, 0.74)
                rows.append((x, z, rnd.uniform(-0.5, 0.5), big, ICON, icons.pop() if icons else 0, i, 0.085 * big / 0.6, 0.5, 0.5, 0.40 * big, 1.2))
        # Those with a body are not in the list of flat ones, but swim with them.
        rows = rows[:MOST - 2]
        rows.append((-k * 2.45, -1.45, 0.0, 1.0, -1, 0, 0, 0, 0, 0, 0.27, 1.0))         # ball
        rows.append((-k * 2.15, 0.42, -0.5 if k > 0 else 3.6, 1.0, -1, 0, 0, 0, 0, 0, 0.30, 1.2))        # duck
        self.all = a = np.array(rows, float)
        self.flat = len(a) - 2
        self.place, self.turn = a[:, :2].copy(), a[:, 2].copy()
        self.home, self.rest = a[:, :2].copy(), a[:, 2].copy()
        self.moves, self.turns = np.zeros_like(self.place), np.zeros(len(a))
        self.free = a[:, 4] != LETTER
        # How easily they are moved: small letters less, or nobody could read
        # them, and those with somebody on top hardly at all.
        self.easy = np.where(self.free, 1.0, np.clip(3.2 * a[:, 9] * size, 0.12, 1.0))
        self.easy[self.bed], self.easy[-1] = 0.3, 0.45

    # ----------------------------------------------------------------- the music

    def _jump(self, x, z, strength):
        self.jumps = [[x, z, 0.0, strength], *self.jumps][:3]
        self.waiting.append((x, z, 0.13 * strength, 0.25))

    def _music(self, s):
        for j in self.jumps:
            j[2] += s.dt
        if s.kicks != self.kicks:
            self.kicks = s.kicks
            x, z = self.rnd.uniform(-1.7, 1.7), self.rnd.uniform(-1.6, 0.35)
            if s.kicks % 4 == 1:
                x, z = 0.0, -0.5
            self._jump(x, z, 0.7 + 0.3 * s.power)
        if s.snares != self.snares:
            self.snares = s.snares
            for _ in range(5):
                self.waiting.append((*self.rnd.uniform((-2.6, -2.0), (2.6, 2.2)), 0.022, 0.10))

    def _swim(self, s):
        """The toys drift, get pushed by waves and bump into each other."""
        dt = min(s.dt, 0.04)
        if dt <= 0:
            return
        p, v, a = self.place, self.moves, self.all
        push = (self.home - p) * a[:, 11:12]
        t = s.t * 0.35 + np.arange(len(a)) * 2.4
        push += 0.05 * np.stack([np.sin(t), np.cos(1.3 * t)], 1) * self.free[:, None]
        twist = (self.rest - self.turn) * np.where(self.free, 0.7, 14.0)
        for x, z, age, strength in self.jumps:
            d = p - (x, z)
            far = np.linalg.norm(d, axis=1) + 1e-3
            hit = strength * 6.5 * np.exp(-((far - SPEED * age - 0.1) / 0.24) ** 2) / (0.6 + far)
            hit *= self.easy
            push += d / far[:, None] * hit[:, None]
            twist += hit * np.sin(np.arange(len(a)) * 5.1) * 1.8
        v += push * dt
        v *= math.exp(-2.2 * dt)
        self.turns = (self.turns + twist * dt) * math.exp(-2.4 * dt)
        p += v * dt
        self.turn += self.turns * dt
        gap = p[:, None] - p[None]
        far = np.sqrt((gap ** 2).sum(2)) + 1e-6
        over = np.clip(a[:, 10][:, None] + a[:, 10][None] - far, 0, 0.3) * (self.free[:, None] & self.free[None])
        np.fill_diagonal(over, 0)
        away = (gap / far[..., None] * over[..., None]).sum(1)
        p += away * 0.12
        v += away * 2.0
        p[:, 1] = np.maximum(p[:, 1], -2.35 + a[:, 10])

    # ------------------------------------------------------------- the water

    def _waves(self, dt, splashes=()):
        gl, n = self.stage.gl, WAVES // 8
        steps = max(1, math.ceil(dt / 0.0105))
        table = np.zeros((4, 4), np.float32)
        for i, x in enumerate(splashes[:4]):
            table[i] = x
        for i in range(steps):
            self.waves.bind_to_image(0, True, False)
            self.waves2.bind_to_image(1, False, True)
            self.spread.run(n, n, uDt=dt / steps, uSplash=table if i == 0 else np.zeros_like(table))
            gl.memory_barrier()
            self.waves, self.waves2 = self.waves2, self.waves

    def _see_water(self, s, sun):
        gl, n = self.stage.gl, SURFACE // 8
        self.waves.use(6)
        self.high.bind_to_image(0, False, True)
        self.height.run(n, n, uRipple=1.0, uHum=0.25 + 1.2 * s.bass)
        gl.memory_barrier()
        self.high.bind_to_image(0, True, False)
        self.surface.bind_to_image(1, False, True)
        self.slope.run(n, n)
        gl.memory_barrier()
        self.surface.use(6)
        self.to_light.use()
        gl.clear()
        gl.enable(gl.BLEND)
        gl.blend_func = gl.ONE, gl.ONE
        self.net.set(uSun=sun, uNet=NET)
        self.nothing[self.net].render(moderngl.TRIANGLE_STRIP, 2 * NET + 2, instances=NET)
        gl.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        gl.disable(gl.BLEND)

    def _see_toys(self, s):
        gl, a, n = self.stage.gl, self.all, self.flat
        t = self.table
        t[:] = 0
        pump = 1 + 0.42 * s.kick
        t[:n, 0] = np.column_stack([self.place, self.turn, a[:, 3]])[:n]
        t[:n, 1] = np.column_stack([a[:, 4], a[:, 5], a[:, 6], a[:, 7] * np.where(a[:, 4] == BED, 1.0, pump)])[:n]
        t[:n, 2, :2] = a[:n, 8:10]
        t[:n, 2, 2] = 0.08 * s.kick * (a[:n, 4] != BED)
        self.toys.write(t.tobytes())
        self.toys.bind_to_storage_buffer(1)
        self.icons.use(10)
        self.to_top.use()
        self.tops_clear()
        gl.enable(gl.DEPTH_TEST)
        self.nothing[self.top].render(moderngl.TRIANGLE_STRIP, 4, instances=n)
        gl.disable(gl.DEPTH_TEST)

    def tops_clear(self):
        self.to_top.clear(-1.0, 0.0, 0.0, 0.0, depth=1.0)

    # ------------------------------------------------------------- the picture

    def camera(self, s):
        q, kind, k = s.shot_t, self.position(s), 1 if s.seed[3] < 0.5 else -1
        push = 1 - math.exp(-0.8 * q)
        if kind == 0:               # straight from above
            a = k * (0.16 - 0.11 * q)
            return Camera(at=(0.0, mix(5.6, 4.75, push), 0.20), to=(0, 0, 0.19), up=(math.sin(a), 0, -math.cos(a)), fov=47)
        if kind == 1:               # over the title
            far = clamp(self.wide / 2.9, 1.0, 1.42)
            return Camera(at=(k * (1.15 - 0.65 * q), (1.35 - 0.10 * q) * far, 0.95 + (2.80 - 0.16 * q) * far), to=(k * (0.10 - 0.10 * q), 0.0, 0.95),
                          fov=50, roll=0.05 * k, lens=0.03, focus=2.7 * far)
        if kind == 2:               # the one on the air bed
            x, z = self.place[self.bed]
            return Camera(at=(x - k * (0.95 - 0.25 * q), 1.05 - 0.06 * q, z + 1.75 - 0.10 * q), to=(x + k * 0.04, 0.26, z - 0.18), fov=46,
                          roll=-0.05 * k, lens=0.02, focus=2.35)
        # with the duck
        x, z = self.place[-1]
        return Camera(at=(x - k * (0.42 - 0.08 * q), 0.36, z + 1.35 - 0.08 * q), to=(x + k * (0.38 + 0.05 * q), 0.22, z), fov=50, roll=0.04 * k,
                      lens=0.018, focus=1.35)

    def draw(self, s):
        stage = self.stage
        self._music(s)
        self._swim(s)
        sun = np.array([-0.52, 0.76, -0.40])
        sun /= np.linalg.norm(sun)
        stage.ready()
        if s.dt > 1e-4:
            now, self.waiting = self.waiting[:4], self.waiting[4:]
            self._waves(min(s.dt, 0.04), now)
        self._see_water(s, tuple(sun))
        self._see_toys(s)
        self.spin += s.dt * (0.5 + 2.5 * s.kick)

        sky, low = s.colours.sky
        pool = sky / max(1e-3, float(max(sky)))
        tones = s.colours.on_sky
        if max(float(np.ptp(c)) for c in tones) < 0.35:         # a cover without colours
            tones = [np.array(c) for c in ((0.035, 0.036, 0.04), (0.95, 0.95, 0.93), (0.30, 0.31, 0.33))]
        ball, duck = self.place[-2], self.place[-1]
        ride = lambda p, i: 0.02 * math.sin(2.1 * s.t + i) + 0.05 * s.kick
        self.surface.use(6), self.tops.use(7), self.info.use(8), self.light.use(9)
        jumps = [tuple(j) for j in self.jumps] + [(0.0, 0.0, 9.0, 0.0)] * (3 - len(self.jumps))
        stage.draw(self.shader, uSun=tuple(sun), uPool=tuple(0.07 + 0.93 * pool), uSky=tuple(0.22 + 0.86 * pool), uLow=tuple(low),
                   uTone=np.array(tones, np.float32) * 0.92, uBall=(ball[0], 0.17 + ride(ball, 0) + 0.10 * s.kick, ball[1], self.spin),
                   uDuck=(duck[0], duck[1], ride(duck, 1) - 0.015, self.turn[-1]), uJump=jumps,
                   uBed=(*self.place[self.bed], ride(None, 2) - 0.03, self.turn[self.bed]),
                   uGuy=(math.sin(math.pi * max(0.0, s.shot_beats)), s.kick, s.kick, 0.0), uShift=float(s.snares % 3))
