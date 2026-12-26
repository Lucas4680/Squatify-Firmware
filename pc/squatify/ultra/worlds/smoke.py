"""Explosions of coloured smoke above a lake, like powder in front of a very fast camera.

The smoke is real: a block of air is simulated on the graphics card, 128 x 96
x 64 cells for the way it flows and eight times as many for the smoke in it.
Light falls into it and it throws shadows on itself.

The cover hangs there, made of smoke. It bursts, and every bit of smoke takes
its spot of the picture along. Then the explosion runs backwards, and on the
last beat of the bar the picture is whole again. The title can do the same. Or
it stands in the lake, and every kick fires a cloud of another colour behind it.
"""

import math

import moderngl
import numpy as np

from ...motion import clamp, smooth
from .base import Camera, Film, World

CELLS = 128, 96, 64
GROUPS = CELLS[0] // 8, CELLS[1] // 8, CELLS[2] // 4
LOW = -2.0, -0.80, -1.25        # the corner of the block of air. It stands on the water
ROUNDS = 12                     # how often the pressure is balanced per picture
BLASTS = 4                      # explosions at the same time
GRAINS = 2600
SOLID, COVER, TITLE = range(3)  # what there is: solid letters, or something made of smoke
# On which beats of a bar the smoke bursts, turns around and is whole again.
PLANS = {COVER: (0.0, 2.35, 3.0), TITLE: (1.0, 2.35, 3.0)}

BOX = """
const ivec3 N=ivec3(%d,%d,%d),M=N*2;
const float H=1./32.;
const vec3 LOW=vec3(%s,%s,%s),SIZE=vec3(N)*H;
uniform float uDt;
uniform int uWhat;                          // 0: solid letters, 1: the cover made of smoke, 2: the title made of smoke
uniform vec4 uThing;                        // its middle, and half the width of the cover or the height of the title
uniform vec4 uBlast[%d];                    // explosions: the middle, how large
uniform vec4 uForce[%d];                    // how fast they grow, how much heat and smoke they give, a random number
uniform vec3 uTone[%d];
vec3 inBox(vec3 p){return (p-LOW)/SIZE;}
vec3 place(ivec3 c){return LOW+(vec3(c)+.5)*H;}
float words(vec3 p){return letters((p-uThing.xyz)/uThing.w,.08/uThing.w)*uThing.w;}
float solid(vec3 p){return uWhat==0?words(p):9.;}
float shape(vec3 p){return uWhat==1?box(p-uThing.xyz,vec3(uThing.ww,.07)):uWhat==2?words(p):9.;}
// How far an explosion reaches in the direction d: it breaks out in some places, that makes the fingers.
float reach(vec3 d,float which){
  float n=.65*fog4(d*.50+which*5.).g+.35*fog4(d*1.15+which*9.).g;
  return (.12+3.4*pow(n,2.2))*(uWhat==0?mix(1.,.45,smoothstep(.0,.7,d.z)):1.);}
""" % (*CELLS, *LOW, BLASTS, BLASTS, BLASTS)

EACH = "layout(local_size_x=8,local_size_y=8,local_size_z=4) in;\n"

# Which way the air turns, everywhere.
CURL = BOX + EACH + """
layout(binding=6) uniform sampler3D tFlow;
layout(rgba16f,binding=0) writeonly uniform image3D o;
#define F(X,Y,Z) texelFetch(tFlow,clamp(c+ivec3(X,Y,Z),ivec3(0),N-1),0).xyz
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);
  vec3 x=F(1,0,0)-F(-1,0,0),y=F(0,1,0)-F(0,-1,0),z=F(0,0,1)-F(0,0,-1);
  vec3 w=vec3(y.z-z.y,z.x-x.z,x.y-y.x)*.5/H;
  imageStore(o,c,vec4(w,length(w)));
}
"""

# The air carries itself along, its whirls are kept alive, and what is hot rises.
MOVE = BOX + EACH + """
layout(binding=6) uniform sampler3D tFlow;
layout(binding=7) uniform sampler3D tCurl;
layout(binding=8) uniform sampler3D tHeat;
layout(binding=9) uniform sampler3D tAll;
layout(rgba16f,binding=0) writeonly uniform image3D o;
#define W(X,Y,Z) texelFetch(tCurl,clamp(c+ivec3(X,Y,Z),ivec3(0),N-1),0).w
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);vec3 p=place(c);
  vec3 v=texelFetch(tAll,c,0).xyz;
  v=textureLod(tAll,inBox(p-.5*uDt*v),0.).xyz;
  v=textureLod(tFlow,inBox(p-uDt*v),0.).xyz;
  vec3 g=vec3(W(1,0,0)-W(-1,0,0),W(0,1,0)-W(0,-1,0),W(0,0,1)-W(0,0,-1));
  v+=uDt*9.*H*cross(g/(length(g)+1e-3),texelFetch(tCurl,c,0).xyz);
  v.y+=uDt*2.6*textureLod(tHeat,inBox(p),0.).r;
  v*=exp(-uDt*.5)*smoothstep(-.02,.03,solid(p));
  float l=length(v);
  imageStore(o,c,vec4(l<14.?v:l<1e4?v*14./l:vec3(0.),0.));
}
"""

# How much more flows out of a cell than into it. That is what the pressure has to prevent.
SPREAD = BOX + EACH + """
layout(binding=6) uniform sampler3D tFlow;
layout(r32f,binding=0) writeonly uniform image3D o;
#define F(X,Y,Z) texelFetch(tFlow,clamp(c+ivec3(X,Y,Z),ivec3(0),N-1),0)
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);
  imageStore(o,c,vec4((F(1,0,0).x-F(-1,0,0).x+F(0,1,0).y-F(0,-1,0).y+F(0,0,1).z-F(0,0,-1).z)*.5*H));
}
"""

# Every second cell in turn, like the fields of a chessboard: far quicker than all at once.
PRESS = BOX + EACH + """
layout(r32f,binding=0) uniform image3D q;
layout(r32f,binding=1) readonly uniform image3D d;
uniform int uOdd;
const ivec3 e=ivec3(1,0,0);
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);c.x=c.x*2+((c.y+c.z+uOdd)&1);
  float p=imageLoad(q,c).r;
  float s=imageLoad(q,c+e).r+imageLoad(q,c-e).r+imageLoad(q,c+e.yxy).r+(c.y>0?imageLoad(q,c-e.yxy).r:p)
         +imageLoad(q,c+e.yyx).r+imageLoad(q,c-e.yyx).r;
  imageStore(q,c,vec4(mix(p,(s-imageLoad(d,c).r)/6.,1.65)));
}
"""

# The pressure pushes the air, and the explosions come on top. Those are balls that grow: inside everything moves in
# proportion, outside the air makes room. As the way depends on nothing but the size, it can also be gone backwards.
BALANCE = BOX + EACH + """
layout(binding=6) uniform sampler3D tFlow;
layout(rgba16f,binding=0) writeonly uniform image3D o;
layout(r32f,binding=1) readonly uniform image3D q;
layout(rgba16f,binding=2) writeonly uniform image3D oAll;
const ivec3 e=ivec3(1,0,0);
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);
  vec3 g=vec3(imageLoad(q,c+e).r-imageLoad(q,c-e).r,imageLoad(q,c+e.yxy).r-imageLoad(q,c.y>0?c-e.yxy:c).r,
              imageLoad(q,c+e.yyx).r-imageLoad(q,c-e.yyx).r);
  vec3 v=texelFetch(tFlow,c,0).xyz-g*.5/H;
  if(c.y==0)v.y=max(v.y,0.);
  imageStore(o,c,vec4(v,0.));
  vec3 p=place(c);float grow=0.;
  for(int i=0;i<uBlast.length();i++)if(abs(uForce[i].x)>.01){
    vec3 d=p-uBlast[i].xyz;float l=length(d),x=l/uBlast[i].w;d/=l+1e-3;
    float k=reach(d,uForce[i].w);
    v+=d*uForce[i].x*(x<1.?x:1./(x*x))*mix(k,1.,smoothstep(1.2,3.,x));
    grow+=x<1.2?3.*k*uForce[i].x/uBlast[i].w:0.;}
  if(p.y+v.y*uDt<LOW.y)v.y=0.;
  imageStore(oAll,c,vec4(v*smoothstep(-.02,.03,solid(p)),grow));
}
"""

# The smoke goes with the air. Around solid letters it has a colour. If something is made of smoke, every bit of it
# knows the spot where it belongs instead: across, and upwards for the cover, away from the edge for the letters.
SMOKE = BOX + EACH + """
layout(binding=6) uniform sampler3D tAll;
layout(binding=7) uniform sampler3D tSmoke;
layout(binding=8) uniform sampler3D tHeat;
layout(binding=9) uniform sampler3D tWhirl;
layout(rgba16f,binding=0) writeonly uniform image3D o;
layout(r16f,binding=1) writeonly uniform image3D oHeat;
uniform vec2 uLast;                         // how fast the smoke fades, and how fast the thing made of it comes back
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);vec3 u=(vec3(c)+.5)/vec3(M),p=LOW+u*SIZE;
  vec4 all=textureLod(tAll,u,0.);vec3 v=all.xyz;
  // Whirls that are too small for the cells of the flow
  v+=min(length(v),3.)*(.34*textureLod(tWhirl,p*1.1+vec3(0.,uTime.x*.11,0.),0.).xyz
                       +.22*textureLod(tWhirl,p*2.7-vec3(0.,uTime.x*.17,0.),0.).xyz);
  vec3 q=u-uDt*v/SIZE,rim=min(p-LOW,LOW+SIZE-p);
  vec4 s=textureLod(tSmoke,q,0.);float h=max(textureLod(tHeat,q,0.).r*exp(-uDt*5.)-uDt*.12,0.);
  float fade=uLast.x+.22*all.w+5.*smoothstep(.25,.0,min(rim.x,min(rim.z,p.y>0.?rim.y:1.)));
  if(uWhat==0)fade+=9.*smoothstep(.02,.22,p.z-uThing.z);                         // the air in front of the title stays clear
  s*=exp(-uDt*fade);
  for(int i=0;i<uBlast.length();i++)if(uForce[i].y>0.){
    float r=length(p-uBlast[i].xyz)/uBlast[i].w;if(r>1.8)continue;
    vec4 n=fog4(p*.9+uForce[i].w*7.);
    float w=smoothstep(1.,.65,r+1.5*(n.g-.5)+.5*(n.r-.5));
    if(uWhat==0)s=mix(s,vec4(uTone[i],1.)*3.,w);
    h=max(h,smoothstep(.75,.35,r+1.5*(n.g-.5))*uForce[i].y);}
  if(uWhat>0){
    float d=shape(p),a=smoothstep(.014,-.014,d+.02*(fog(p*1.5+uTime.x*.03)-.5));
    vec2 from=uWhat==1?(p.xy-uThing.xy)/uThing.w*.5+.5:vec2((p.x-uThing.x)/(uWords.x*uThing.w)+.5,smoothstep(-.006,-.034,letters((p.xy-uThing.xy)/uThing.w)*uThing.w));
    s=mix(s,vec4(from,0.,1.)*2.4,a*(1.-exp(-uDt*uLast.y)));}
  imageStore(o,c,s);imageStore(oHeat,c,vec4(h));
}
"""

# The fire once more, coarse and in colour. Its smaller and smaller copies light the smoke around it.
GLOW = BOX + EACH + """
layout(binding=8) uniform sampler3D tHeat;
layout(rgba16f,binding=0) writeonly uniform image3D o;
uniform float uBurn;
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);vec3 u=(vec3(c)+.5)/vec3(N/2),e=vec3(0.);
  for(int i=0;i<8;i++)e+=blaze(textureLod(tHeat,u+(vec3(i&1,(i>>1)&1,i>>2)-.5)/vec3(N),0.).r);
  imageStore(o,c,vec4(e/8.+uHot.rgb*4.*uBurn*uBurn*smoothstep(.06,.0,solid(LOW+u*SIZE)),1.));
}
"""

# A copy of half the size. The driver can do that as well, but it takes ten times as long as everything else together.
HALVE = """
layout(local_size_x=4,local_size_y=4,local_size_z=4) in;
layout(rgba16f,binding=0) readonly uniform image3D q;
layout(rgba16f,binding=1) writeonly uniform image3D o;
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);vec4 a=vec4(0.);
  for(int i=0;i<8;i++)a+=imageLoad(q,c*2+ivec3(i&1,(i>>1)&1,i>>2));
  imageStore(o,c,a/8.);
}
"""

# Everything empty again.
CLEAR = """
layout(local_size_x=8,local_size_y=8,local_size_z=4) in;
layout(rgba16f,binding=0) writeonly uniform image3D a;
layout(rgba16f,binding=1) writeonly uniform image3D b;
layout(r32f,binding=2) writeonly uniform image3D c;
layout(rgba16f,binding=3) writeonly uniform image3D d;
layout(r16f,binding=4) writeonly uniform image3D e;
void main(){
  ivec3 p=ivec3(gl_GlobalInvocationID);          // places outside of the smaller blocks are ignored
  imageStore(a,p,vec4(0.));imageStore(b,p,vec4(0.));imageStore(c,p,vec4(0.));imageStore(d,p,vec4(0.));imageStore(e,p,vec4(0.));
}
"""

# How much light arrives everywhere: from the sun, the sky, the water, the fire and the flashes.
LIGHT = BOX + EACH + """
layout(binding=7) uniform sampler3D tSmoke;
layout(binding=10) uniform sampler3D tGlow;
layout(rgba16f,binding=0) writeonly uniform image3D o;
uniform vec4 uFlash[%d];                    // where, and how bright
uniform vec3 uSun,uShine,uAbove,uBelow;     // where the sun is, its light, that of the sky and of the water
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);vec3 p=place(c),u=inBox(p),view=normalize(p-uCam1[0].xyz);
  float a=0.,s=.025,up=0.,down=0.;
  for(int j=0;j<12;j++){a+=textureLod(tSmoke,inBox(p+uSun*s*1.15),0.).a*s*.36;s*=1.36;}
  float t=exp(-a*11.)+.22*exp(-a*2.6);                                           // some of the light finds its way around
  float z=(uThing.z-p.z)/uSun.z;                                                 // the shadow of the letters
  if(uWhat==0&&z>0.){float w=letters((p.xy+uSun.xy*z-uThing.xy)/uThing.w)*uThing.w;t*=smoothstep(-.02,.03+.08*z,w);}
  for(int j=1;j<=4;j++){float h=float(j)*.07;
    up+=textureLod(tSmoke,u+vec3(0.,h,0.),0.).a;down+=textureLod(tSmoke,u-vec3(0.,h,0.),0.).a;}
  vec3 l=uShine*t*(.75+1.5*pow(.5+.5*dot(view,uSun),5.))+uAbove*exp(-up*.7)+uBelow*exp(-down*.9);
  for(int j=0;j<5;j++)l+=textureLod(tGlow,u,float(j)).rgb*exp2(float(j))*.07;
  for(int i=0;i<uFlash.length();i++)if(uFlash[i].w>.01){
    vec3 d=p-uFlash[i].xyz;l+=(i<%d?mix(uHot.rgb,pal(.25),.4):uAccent.rgb)*uFlash[i].w/(.06+dot(d,d));}
  imageStore(o,c,vec4(l,1.));
}
""" % (BLASTS + 1, BLASTS)

# What the smoke is like at one place.
LOOK = """
layout(binding=7) uniform sampler3D tSmoke;
layout(binding=8) uniform sampler3D tHeat;
layout(binding=9) uniform sampler3D tLight;
vec3 ink(vec3 from){
  if(uWhat==1)return coverLod(from.rg,1.5);
  if(uWhat==0)return from;
  float x=clamp(from.r,0.,.999)*3.,f=smoothstep(.25,.75,fract(x));int i=int(x);
  return mix(mix(uHot.rgb,vec3(1.),.5)*.95,mix(uTone[i],uTone[(i+1)%3],f),from.g);}
"""

CODE = BOX + LOOK + """
uniform float uBurn;                        // how hot solid letters are
uniform vec3 uSun,uTop,uLow,uShock;         // where the sun is, the sky above and at the horizon, from where the water trembles

vec3 behind(vec3 rd){
  float y=max(rd.y,0.),d=max(dot(rd,uSun),0.);
  vec3 c=mix(uTop,uLow,exp(-y*4.2));
  float w=fog(vec3(rd.xz/(y+.16)*vec2(.05,.12)+uTime.x*.004,.3));
  c=mix(c,uLow*1.05,.35*smoothstep(.50,.80,w)*smoothstep(.0,.25,y));
  c=mix(c,uLow*1.7,.5*pow(d,5.))+uHot.rgb*(1.1*pow(d,40.)+5.*pow(d,900.));
  float a=atan(rd.x,-rd.z);                                                      // mountains, far away in the haze
  for(int i=0;i<2;i++){float k=float(i);
    float h=(.055-.022*k)*(.35+1.3*noise(vec2(a*(3.+2.*k)+k*7.+uSeed.x*30.,k))+.35*noise(vec2(a*(14.+k*9.),k+3.)));
    c=mix(c,mix(uLow,uTop,.30+.30*k)*(.92-.14*k),smoothstep(.0035,-.0035,y-h));}
  return c;}

// The smoke between two places on a ray: its light, and how much gets through.
vec4 smoke(vec3 ro,vec3 rd,float s0,float s1){
  vec2 h=hitBox(ro,rd,LOW+SIZE*.5,SIZE*.5);s0=max(s0,h.x);s1=min(s1,h.y);
  if(s1<=s0)return vec4(0.,0.,0.,1.);
  // Four pixels become one later, so they start at different places. That is as good as four times the steps.
  vec2 k=uView.z>1.5?floor(rnd2()*2.):mod(floor(gl_FragCoord.xy),2.);
  float s=s0+.05*(.125+.5*k.x+.25*k.y),e=.05,left=1.;vec3 c=vec3(0.);int near=0;
  for(int i=0;i<120;i++){
    if(s>s1||left<.012)break;
    vec3 u=inBox(ro+rd*s);vec4 m=textureLod(tSmoke,u,0.);float f=textureLod(tHeat,u,0.).r;
    if(m.a+f>.01){
      if(near==0){near=5;e=.0125;s=max(s-.0375,s0);continue;}                    // smoke: back a little, and on with short steps
      near=5;e=min(e*1.3,clamp(.35/(15.*m.a+1.),.0125,.05));
      float a=exp(-m.a*min(e,s1-s+.5*e)*15.);
      c+=left*((1.-a)*ink(m.rgb/max(m.a,1e-3))*textureLod(tLight,u,0.).rgb+blaze(f)*e*5.);
      left*=a;}
    else if(near>0){near--;e=.0125;}
    else e=.05;
    s+=e;}
  return vec4(c,left);}

vec4 title(vec3 ro,vec3 rd,float most){                 // solid letters: light and distance, or -1
  if(uWhat!=0)return vec4(-1.);
  vec2 h=hitBox(ro,rd,uThing.xyz,vec3(uWords.x*.5*uThing.w+.05,.5*uThing.w+.05,.085));
  if(h.y<0.||h.x>most)return vec4(-1.);
  float s=max(h.x,0.);bool hit=false;
  for(int i=0;i<40;i++){float d=words(ro+rd*s);if(d<.002){hit=true;break;}s+=max(d,.004);if(s>h.y)break;}
  if(!hit||s>most)return vec4(-1.);
  vec3 p=ro+rd*s;const vec2 e=vec2(.006,0.);
  vec3 n=normalize(vec3(words(p+e.xyy)-words(p-e.xyy),words(p+e.yxy)-words(p-e.yxy),words(p+e.yyx)-words(p-e.yyx))+1e-6);
  float deep=-letters((p.xy-uThing.xy)/uThing.w)*uThing.w;                       // how far from the edge
  // Charred, and still hot inside. A kick makes them glow.
  vec3 c=textureLod(tLight,inBox(p+n*.05),0.).rgb*.045+behind(reflect(rd,n))*.25*fresnel(-dot(rd,n),.06);
  float hot=uBurn*(.35+.75*smoothstep(.0,.06,deep))*(.55+.9*fog(p*1.9+vec3(0.,uTime.x*.10,0.)))*(n.z>.5?1.:.55);
  return vec4(c+mix(pal(.2),uHot.rgb,smoothstep(.05,.45,hot))*hot*hot*4.,s);}

vec3 world(vec3 ro,vec3 rd,float t){
  vec3 c=vec3(0.);float far=1e3,f=(LOW.y-ro.y)/rd.y;
  vec4 g=title(ro,rd,far);
  if(g.w>0.){c=g.rgb;far=g.w;}
  else if(f>0.){                                       // the lake
    far=f;vec3 p=ro+rd*f,r=vec3(rd.x,-rd.y,rd.z);
    vec2 q=p.xz-uShock.xz;float w=length(q)+1e-3;q/=w;
    r.xz+=q*(.16*waves(w,2.2,.10,1.6)+.012*uBass.x*sin(w*34.-uTime.x*22.)*exp(-w*.8));
    r.xz+=(vec2(fog(p*.7+uTime.x*.02),fog(p*.7+.5))-.5)*.04;r=normalize(r);
    vec4 b=title(p,r,1e3);if(b.w<0.)b=vec4(behind(r),1e3);
    else b.rgb=mix(b.rgb,uLow,.45);                    // paler than the letters themselves, or nobody could tell the lines apart
    vec4 m=smoke(p,r,.02,b.w);
    c=mix((b.rgb*m.w+m.rgb)*mix(.60,.95,fresnel(-rd.y,.05)),behind(vec3(rd.x,0.,rd.z)),1.-exp(-f*.05));}
  else c=behind(rd);
  vec4 m=smoke(ro,rd,.05,far);
  return c*m.w+m.rgb;}
"""

# Grains that fly ahead of the smoke, on the same ways. They are lines, as long as the shutter is open.
GRAIN_VS = BOX + LOOK + """
uniform vec4 uThen;                         // how large the explosions were when the shutter opened
flat out vec4 c;
// Where a grain from p is when explosion number i is as large as R.
vec3 fly(vec3 p,int i,float R,float ahead){
  vec3 d=p-uBlast[i].xyz;float r=length(d)+1e-3,first=uForce[i].z;d/=r;
  float k=reach(d,uForce[i].w),a=r*r*r,b=first*first*first;
  if(r<first)r*=pow(R/first,k);
  else{
    float c3=k<.98?(a-k*b)/(1.-k):1e9;                  // as large it is when it catches up with the grain
    if(R*R*R<c3)r=pow(a+k*(R*R*R-b),1./3.);else r=pow(c3,1./3.)*pow(R/pow(c3,1./3.),k);}
  float gone=max(R-first,0.);r+=ahead*gone;
  p=uBlast[i].xyz+d*r;p.y-=.10*gone*gone;return p;}
void main(){
  int n=gl_VertexID>>1;seed=uint(n)*7919u+uint(uSeed.z*9999.);pcg();
  vec4 h=vec4(rnd2(),rnd2());vec3 p=uThing.xyz;int i=0;
  if(uWhat==1)p+=vec3((h.xy*2.-1.)*uThing.w,(h.z-.5)*.1);
  else{vec2 q=vec2(0.);
    for(int k=0;k<12;k++){q=(rnd2()-.5)*vec2(uWords.x,1.);if(letters(q)<-.01)break;}
    p+=vec3(q*uThing.w,(h.z-.5)*.12);i=clamp(int((q.x/uWords.x+.5)*3.),0,2);}
  float ahead=.03+.42*h.w*h.w;
  vec3 from=vec3(uWhat==1?(p.xy-uThing.xy)/uThing.w*.5+.5:vec2((p.x-uThing.x)/(uWords.x*uThing.w)+.5,h.z),0.);
  vec3 a=fly(p,i,uThen[i],ahead),b=fly(p,i,uBlast[i].w,ahead);
  vec3 eye=uCam1[0].xyz,d=b-eye,o=a-uCam0[0].xyz;
  float z=dot(d,uCam1[3].xyz),y=dot(o,uCam0[3].xyz);
  if(min(y,z)<.15||b.y<LOW.y||uBlast[i].w<uForce[i].z+.03){gl_Position=vec4(9.,9.,9.,1.);c=vec4(0.);return;}
  vec2 wide=vec2(uView.y/uView.x,1.),half1=uView.xy*.5;
  vec2 B=vec2(dot(d,uCam1[1].xyz),dot(d,uCam1[2].xyz))/(z*uCam1[3].w)*wide;
  vec2 A=vec2(dot(o,uCam0[1].xyz),dot(o,uCam0[2].xyz))/(y*uCam0[3].w)*wide;
  vec2 m=(B-A)*half1;float l=length(m),big=uView.y*.5/(uCam1[3].w*z)*(.008+.030*h.z*h.z*h.z);     // big: in pixels
  if(l<1.5){m=l<1e-3?vec2(1.,0.):m/l;A=B-m*1.5/half1;l=1.5;}
  gl_Position=vec4((gl_VertexID&1)==0?A:B,0.,1.);
  float a1=0.,s=.03;                                    // is there smoke in front of it?
  for(int k=0;k<7;k++){a1+=textureLod(tSmoke,inBox(b-d/length(d)*s*1.2),0.).a*s*.6;s*=1.6;}
  vec3 u=inBox(b),light=textureLod(tLight,clamp(u,vec3(.01),vec3(.99)),0.).rgb;
  float seen=exp(-a1*15.)*min(1.,big*big*4./l);
  c=vec4(ink(from)*light*(1.3+3.*uHat.x*step(.8,h.y)),1.)*seen;}
"""
GRAIN_FS = "flat in vec4 c;out vec4 o;void main(){o=c;}"


class Smoke(World):
    name = "smoke"
    suits = dict(hard=0.7, half=0.8, broken=0.8, four=0.5, bright=0.5, vocal=0.3, wobble=0.4)
    sort = "object"
    daylight = True
    shots = 4
    bars = 1
    steps = True
    orders = (("picture", "title", "letters", "orbit"), ("orbit", "letters", "picture", "title"),
              ("picture", "letters", "orbit", "title"))
    film = Film(exposure=0.85, glow=0.14, spread=0.64, streak=0.05, vignette=0.25, vivid=1.2, contrast=0.5)
    WHAT = dict(picture=COVER, orbit=COVER, title=TITLE, letters=SOLID)

    def __init__(self, stage):
        super().__init__(stage)
        self.curl, self.move, self.spread, self.press, self.balance, self.advect, self.fire, self.lamps = (
            stage.compute(c) for c in (CURL, MOVE, SPREAD, PRESS, BALANCE, SMOKE, GLOW, LIGHT))
        self.halve, self.clear = stage.compute(HALVE), stage.compute(CLEAR)
        self.shader = stage.rays(CODE)
        self.grains = stage.program(GRAIN_VS, GRAIN_FS)
        self.lines = stage.gl.vertex_array(self.grains.program, [])
        double, half = tuple(2 * n for n in CELLS), tuple(n // 2 for n in CELLS)
        # The flow of the air, the same together with the explosions, where it turns, and the light
        self.flow, self.flow2, self.all, self.whirls, self.light = (self._block(CELLS) for _ in range(5))
        self.pressure, self.excess = (self._block(CELLS, 1, "f4") for _ in range(2))
        self.smoke, self.smoke2 = (self._block(double) for _ in range(2))
        self.heat, self.heat2 = (self._block(double, 1) for _ in range(2))
        self.glow = self._block(half)
        self.glow.build_mipmaps()           # only to make room for them
        self.glow.filter = moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR
        self.whirl = self._make_whirl()
        self.place, self.blasts, self.number = "", [], 0

    def _block(self, size, parts=4, dtype="f2"):
        t = self.stage.gl.texture3d(size, parts, dtype=dtype)
        t.repeat_x = t.repeat_y = t.repeat_z = False
        t.filter = moderngl.LINEAR, moderngl.LINEAR
        return t

    def _make_whirl(self):
        """Small whirls in a block that fits to itself: finer than the cells of the flow."""
        n = 64
        t = self._block((n, n, n))
        t.repeat_x = t.repeat_y = t.repeat_z = True
        self.stage.ready()
        make = self.stage.compute(EACH + """layout(rgba16f,binding=0) writeonly uniform image3D o;
void main(){ivec3 c=ivec3(gl_GlobalInvocationID);imageStore(o,c,vec4(swirl((vec3(c)+.5)/64.)*2.2,0.));}""")
        t.bind_to_image(0, False, True)
        make.run(n // 8, n // 8, n // 4)
        self.stage.gl.memory_barrier()
        return t

    # ------------------------------------------------------------ what happens

    def begin(self, s):
        self.number = 0
        self.reset(s)

    def reset(self, s):
        """Empty air, and a moment later what belongs into the first picture."""
        self.place, self.shot = self.position(s), s.shot
        for i, t in enumerate((self.flow, self.all, self.pressure, self.smoke, self.heat)):
            t.bind_to_image(i, False, True)
        self.clear.run(*(2 * n for n in GROUPS))
        self.stage.gl.memory_barrier()
        self.blasts, self.kicks, self.back = [], s.kicks, 1.0
        self.quiet, self.since = 0.15, 0.0  # the kick that brought us here may still come
        self.beat = math.floor(s.shot_beats)
        if self.WHAT[self.place] == SOLID:
            self.blast(s)
            self.ahead(s, 6, 0.08)
        else:
            self.ahead(s, 4, 0.05)
        if self.place != "title":
            self.blast(s)
            self.ahead(s, 3, 0.02)

    def ahead(self, s, count, dt):
        """Several steps at once. An older card takes half as many, twice as long."""
        n = -(-count // 2) if self.stage.work.costs.get(self.name, 0.0) > 6 else count
        for _ in range(n):
            self.step(s, count * dt / n)

    def blast(self, s):
        """One more explosion. Something made of smoke bursts as a whole."""
        what, n = self.WHAT[self.place], self.number
        self.number += 1
        self.back, self.since = -1.0, 0.0
        a, b, c, d = (float(v) for v in np.random.default_rng(int(s.seed[2] * 1e6) + n).random(4))
        side = 1 if (n + int(s.seed[3] * 2)) % 2 else -1
        x, y, z, size = self.thing()
        tones = s.colours.on_sky
        if what == SOLID:
            first, far = 0.17 + 0.05 * d, 1.30
            places = [(side * 0.45 * a, 0.25 + 0.30 * b, -0.50 + 0.15 * c)]
        elif what == COVER:
            first, far = 0.50, 0.95
            places = [(x + side * size * 0.35 * a, y + size * (0.5 * b - 0.25), z - 0.03)]
        else:
            first, far = 0.30, 0.72
            wide = 0.31 * size * self.stage.letters.words[0]
            places = [(x + k * wide, y + 0.1 * (b - 0.5), z - 0.04) for k in (-1, 0, 1)]
        new = [dict(at=at, first=first, far=far, size=first, most=first, age=0.0, noise=(d + 0.37 * i) % 1.0,
                    tone=tones[(n + i) % len(tones)]) for i, at in enumerate(places)]
        self.blasts = (new + self.blasts)[:BLASTS] if what == SOLID else new

    def music(self, s):
        """The beat fires the explosions, and turns them around."""
        dt, bps = s.extra.get("real_dt", s.dt), s.extra.get("bps", 2.0)
        kick = s.kicks != self.kicks and self.quiet <= 0
        self.kicks, self.quiet, self.since = s.kicks, self.quiet - dt, self.since + dt
        beat, self.beat = self.beat, math.floor(s.shot_beats)
        if self.WHAT[self.place] == SOLID:
            if kick or self.beat != beat and self.since > 1.2 / bps:        # without kicks the beat does it
                self.blast(s)
            return
        start, turn, whole = PLANS[self.WHAT[self.place]]
        beat = max(0.0, s.shot_beats) % 4
        if start <= beat < turn:
            if self.back >= 0:
                self.blast(s)
            elif kick:
                for b in self.blasts:
                    b["far"] += 0.12
        elif turn <= beat < whole:
            self.back = max(self.back, clamp((beat - turn) / (whole - turn)))
        else:
            self.back = 1.0

    def grow(self, b, dt):
        """How large an explosion is after another moment. It is quick at first, then it runs out of breath."""
        b["age"] += dt
        if self.back < 0:
            quick, slow = (1 - math.exp(-b["age"] / t) for t in (0.05, 0.40))
            b["most"] = b["first"] + b["far"] * (0.68 * quick + 0.32 * slow)
            return b["most"]
        return b["first"] + (b["most"] - b["first"]) * (1 - self.back ** 2)

    # ----------------------------------------------------------------- the air

    def thing(self):
        """The middle and the size of what there is."""
        what = self.WHAT[self.place]
        if what == COVER:
            return 0.0, LOW[1] + 1.22, -0.30, 0.90
        size = min(3.1 / self.stage.letters.words[0], 1.25)
        if what == TITLE:
            return 0.0, LOW[1] + 1.30, -0.10, size
        return 0.0, LOW[1] + 0.5 * size + 0.02, 0.30, size

    def step(self, s, dt):
        """Lets some time pass in the block of air."""
        gl, what = self.stage.gl, self.WHAT[self.place]
        blast, force, tones = np.zeros((3, BLASTS, 4), np.float32)
        blast[:, 3] = 1
        for i, b in enumerate(self.blasts):
            fresh = b["age"] < 0.012
            before, b["size"] = b["size"], self.grow(b, dt)
            blast[i] = *b["at"], 0.5 * (before + b["size"])
            force[i] = clamp((b["size"] - before) / dt, -200, 200), 1.4 * fresh, 0, b["noise"]
            tones[i, :3] = b["tone"]
        since = self.blasts[0]["age"] if self.blasts else 1.0
        if what == SOLID:
            last = 0.8 + 6 * smooth(0.18, 0.40, since), 0.0
        else:
            last = 0.25 + 14 * smooth(0.80, 1.0, self.back), 1 + 30 * smooth(0.65, 0.95, self.back)
        put = dict(uDt=dt, uWhat=what, uThing=self.thing(), uBlast=blast, uForce=force, uTone=tones[:, :3])

        def run(shader, groups=GROUPS, **values):
            shader.set(**{k: v for k, v in put.items() if k in shader.names})
            shader.run(*groups, **values)
            gl.memory_barrier()

        self.stage.ready()
        self.flow.use(6)
        self.whirls.bind_to_image(0, False, True)
        run(self.curl)
        self.whirls.use(7), self.heat.use(8), self.all.use(9)
        self.flow2.bind_to_image(0, False, True)
        run(self.move)
        self.flow2.use(6)
        self.excess.bind_to_image(0, False, True)
        run(self.spread)
        self.pressure.bind_to_image(0, True, True)
        self.excess.bind_to_image(1, True, False)
        for i in range(2 * ROUNDS):
            self.press.run(GROUPS[0] // 2, *GROUPS[1:], uOdd=i & 1)
            gl.memory_barrier(gl.SHADER_IMAGE_ACCESS_BARRIER_BIT)
        self.flow.bind_to_image(0, False, True)
        self.pressure.bind_to_image(1, True, False)
        self.all.bind_to_image(2, False, True)
        run(self.balance)
        self.all.use(6), self.smoke.use(7), self.heat.use(8), self.whirl.use(9)
        self.smoke2.bind_to_image(0, False, True)
        self.heat2.bind_to_image(1, False, True)
        run(self.advect, tuple(2 * n for n in GROUPS), uLast=last)
        self.smoke, self.smoke2 = self.smoke2, self.smoke
        self.heat, self.heat2 = self.heat2, self.heat

    def shine(self, s, burn):
        """How the light falls into the smoke."""
        gl, thing = self.stage.gl, dict(uWhat=self.WHAT[self.place], uThing=self.thing())
        self.heat.use(8)
        self.glow.bind_to_image(0, False, True)
        self.fire.run(*(n // 2 for n in GROUPS), uBurn=burn, **thing)
        gl.memory_barrier()
        for level in range(1, 5):
            self.glow.bind_to_image(0, True, False, level=level - 1)
            self.glow.bind_to_image(1, False, True, level=level)
            self.halve.run(*(-(-(n // 2 >> level) // 4) for n in CELLS))
            gl.memory_barrier()
        self.smoke.use(7), self.glow.use(10)
        self.light.bind_to_image(0, False, True)
        flash = np.zeros((BLASTS + 1, 4), np.float32)
        for i, b in enumerate(self.blasts):
            flash[i] = *b["at"], 0.5 * math.exp(-b["age"] / 0.06) * (self.back < 0)
        flash[BLASTS] = 0.0, 0.7, -1.15, 0.8 * s.snare
        top, low = s.colours.sky
        self.lamps.run(*GROUPS, uSun=self.sun(s), uShine=s.colours.hot * (2.6 + 0.9 * s.kick), uAbove=top * 0.45,
                       uBelow=low * 0.24, uFlash=flash, **thing)
        gl.memory_barrier()

    def sun(self, s):
        side = 1 if s.seed[3] < 0.5 else -1
        v = np.array([side * 0.80, 0.42, -0.42] if self.place == "letters" else [side * -0.80, 0.45, 0.50])
        return v / np.linalg.norm(v)

    # ------------------------------------------------------------- the picture

    def camera(self, s):
        q, place = s.shot_t, self.position(s)
        side = 1 if s.seed[3] < 0.5 else -1
        if place == "picture":
            return Camera(at=(side * (-1.0 + 0.20 * q), -0.25 + 0.05 * q, 2.55 - 0.10 * q), to=(0.0, 0.42, -0.30),
                          fov=54, roll=side * 0.03)
        if place == "title":
            return Camera(at=(side * (0.9 - 0.16 * q), -0.45 + 0.03 * q, 2.60 - 0.10 * q), to=(0.0, 0.44, -0.1),
                          fov=58, roll=side * -0.03)
        if place == "orbit":            # around the explosion, while it hangs in the air
            beat = max(0.0, s.shot_beats) % 4
            turn = side * (-1.20 + 1.55 * smooth(-0.6, 2.8, beat) + 0.05 * beat)
            return Camera(at=(2.8 * math.sin(turn), 0.75 - 0.75 * math.cos(turn), -0.3 + 2.8 * math.cos(turn)),
                          to=(0.0, 0.40, -0.30), fov=56, roll=side * 0.06 * math.sin(2 * turn))
        return Camera(at=(side * (-1.75 + 0.18 * q), -0.60 + 0.03 * q, 2.85 - 0.10 * q), to=(side * -0.05, 0.32, 0.0),
                      fov=62, roll=side * 0.05)

    def draw(self, s):
        stage, gl = self.stage, self.stage.gl
        if self.position(s) != self.place or s.shot != self.shot:
            self.reset(s)
        self.music(s)
        then = np.array([b["size"] for b in self.blasts] + [1.0] * (BLASTS - len(self.blasts)), np.float32)
        dt = min(s.dt, 1 / 30)
        if dt > 1e-4:
            self.step(s, dt)
        burn = 0.08 + 0.95 * max(s.kick, 0.8 * math.exp(-7.5 * self.since)) ** 1.6
        stage.ready()
        self.shine(s, burn)

        what = self.WHAT[self.place]
        blast, force, tones = np.zeros((3, BLASTS, 4), np.float32)
        for i, b in enumerate(self.blasts):
            blast[i], force[i] = (*b["at"], b["size"]), (0, 0, b["first"], b["noise"])
        tones[:3, :3] = s.colours.on_sky
        top, low = s.colours.sky
        put = dict(uWhat=what, uThing=self.thing(), uBlast=blast, uForce=force, uTone=tones[:, :3], uBurn=burn,
                   uTop=top, uLow=low, uSun=self.sun(s), uShock=blast[0, :3])
        self.smoke.use(7), self.heat.use(8), self.light.use(9)
        stage.draw(self.shader, **{k: v for k, v in put.items() if k in self.shader[0].names})
        if what != SOLID and self.back < 1 and self.blasts:
            shutter = 0.5 * then + 0.5 * blast[:, 3]
            gl.enable(gl.BLEND)
            self.grains.set(uThen=shutter, **{k: v for k, v in put.items() if k in self.grains.names})
            self.lines.render(moderngl.LINES, 2 * GRAINS)
            gl.disable(gl.BLEND)
