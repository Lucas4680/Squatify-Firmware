"""Thick, glossy paint on a loudspeaker, filmed with a very fast camera.

Every kick throws it up into crowns and threads, which hang in the air, tear
and fall back. Seen from above that is a flower. The title rises from the
paint, drips and is torn apart, and a row of fountains is the spectrum.

The paint is really calculated. A quarter of a million drops fly on their own.
A coarse grid finds the pressure that keeps them from being squeezed together,
which makes a liquid of them, and a fine one turns them into a smooth skin.
"""

import math

import moderngl
import numpy as np

from ...motion import clamp
from .base import Camera, Film, World

DROPS = 1 << 18
REST = 16.0                     # drops in a cell that is full
CELLS = 96, 64, 96              # of the coarse grid, 32 of them are 1 long. The fine one has twice as many each way
GROUPS = CELLS[0] // 8, CELLS[1] // 8, CELLS[2] // 4
COLS = 8, 16                    # drops go into flat pictures of the grids, slice next to slice: so many in a row
LOW = -1.5, -0.125, -1.5        # the corner of the grid. The membrane has a radius of 1.16 and lies at 0, y is up
JETS = 4                        # at most for one kick
FALL = 9.0
HOLD, TOUGH = 0.5, 10.0         # how much the paint holds together, and how thick it is
PLACES = "crown", "title", "above", "fountain"

BOX = """
const ivec3 N=ivec3(%d,%d,%d),M=N*2;
const int COLS=%d,FINE=%d;
const float H=1./32.,REST=%s;
const vec3 LOW=vec3(%s,%s,%s),SIZE=vec3(N)*H;
const float RIM=1.16,LEVEL=.135;                     // edge of the membrane, and how high the paint stands in it
uniform float uDt,uLift,uPump;                       // the membrane: how far up its middle is, and how fast it moves
vec3 inBox(vec3 p){return (p-LOW)/SIZE;}
float bowl(float r){return -.03+.10*sq(r/RIM);}
float dome(float r){return max(1.-sq(r/RIM),0.);}
bool hard(vec3 p){float r=length(p.xz);return p.y<bowl(r)&&r<RIM||r>RIM&&r<RIM+.14&&p.y<.17||p.y<LOW.y+H*1.01;}
bool hard(ivec3 c){return hard(LOW+(vec3(c)+.5)*H);}
""" % (*CELLS, *COLS, REST, *LOW)

EACH = "layout(local_size_x=8,local_size_y=8,local_size_z=4) in;\n"

DROP = """
layout(std430,binding=1) %s buffer Places{vec4 at[];};       // w: which of the four paints
layout(std430,binding=2) %s buffer Speeds{vec4 go[];};       // w: how large it is drawn, minus: held in a shape
"""

# Every drop puts what it has into the eight cells around it: into the coarse grid its speed, into the fine one its paint.
SPLAT_VS = BOX + DROP % ("readonly", "readonly") + """
uniform bool uFine;
flat out vec2 g;flat out vec4 what;
void main(){
  vec4 A=at[gl_VertexID],B=go[gl_VertexID];
  ivec3 n=uFine?M:N;int cols=uFine?FINE:COLS;
  vec3 q=(A.xyz-LOW)/H*(uFine?2.:1.)-.5;vec3 c=floor(q);float f=q.z-c.z;
  int z=int(c.z)+gl_InstanceID;vec2 to=vec2(z%cols,z/cols)*vec2(n.xy);
  float w=gl_InstanceID==0?1.-f:f;
  g=q.xy+to+.5;
  what=uFine?vec4(equal(ivec4(0,1,2,3),ivec4(int(A.w+.5))))*w*abs(B.w)*8./REST:vec4(B.xyz,1.)*w;
  gl_Position=vec4((c.xy+1.+to)/vec2(cols*n.x,(n.z/cols)*n.y)*2.-1.,0.,1.);
  if(!uFine&&B.w<0.)gl_Position=vec4(9.,9.,9.,1.);     // what is held in a shape does not stir the paint around it
  gl_PointSize=2.;
}
"""
SPLAT_FS = """
flat in vec2 g;flat in vec4 what;out vec4 o;
void main(){vec2 w=max(1.-abs(gl_FragCoord.xy-g),0.);o=what*w.x*w.y;}
"""

CLEAR = BOX + EACH + """
layout(r32f,binding=0) writeonly uniform image3D o;
void main(){imageStore(o,ivec3(gl_GlobalInvocationID),vec4(0.));}
"""

# The speeds from the cells to their sides: x to the left one, y to the lower one, z to the back one.
# a: how full the cell is, minus: a wall.
GATHER = BOX + EACH + """
layout(binding=6) uniform sampler2D tSum;
layout(rgba16f,binding=0) writeonly uniform image3D o;
vec4 cell(ivec3 c){if(any(lessThan(c,ivec3(0)))||any(greaterThanEqual(c,N)))return vec4(0.);
  return texelFetch(tSum,c.xy+ivec2(c.z%COLS,c.z/COLS)*N.xy,0);}
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);vec4 a=cell(c),x=cell(c-ivec3(1,0,0)),y=cell(c-ivec3(0,1,0)),z=cell(c-ivec3(0,0,1));
  vec3 v=vec3((a.x+x.x)/max(a.w+x.w,1e-3),(a.y+y.y)/max(a.w+y.w,1e-3),(a.z+z.z)/max(a.w+z.w,1e-3));
  bool me=hard(c);
  if(me||hard(c-ivec3(1,0,0)))v.x=0.;
  if(me||hard(c-ivec3(0,1,0)))v.y=uPump*dome(length(LOW.xz+(vec2(c.xz)+.5)*H));
  if(me||hard(c-ivec3(0,0,1)))v.z=0.;
  imageStore(o,c,vec4(v,me?-1.:a.w/REST));
}
"""

FULL = "const float FULL=.35;       // from here on a cell counts as filled with paint\n"

# How much more flows out of every cell than into it.
SPREAD = BOX + EACH + FULL + """
uniform float uHold;
layout(binding=6) uniform sampler3D tFlow;
layout(r32f,binding=0) writeonly uniform image3D o;
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);vec4 a=texelFetch(tFlow,c,0);
  if(a.a<FULL){imageStore(o,c,vec4(0.));return;}
  float d=texelFetch(tFlow,min(c+ivec3(1,0,0),N-1),0).x-a.x+texelFetch(tFlow,min(c+ivec3(0,1,0),N-1),0).y-a.y
         +texelFetch(tFlow,min(c+ivec3(0,0,1),N-1),0).z-a.z;
  float e=a.a-1.;                                      // too full: it has to flow apart. Too empty: together
  imageStore(o,c,vec4(d-clamp(e,0.,1.5)*min(.5*H/max(uDt,1e-4),.6)+max(-e,0.)*uHold));
}
"""

# The pressure that makes up for it, found in small steps. Cells of a checkerboard take turns.
PRESS = BOX + EACH + FULL + """
layout(binding=6) uniform sampler3D tFlow;
layout(r32f,binding=0) uniform image3D q;
layout(r32f,binding=1) readonly uniform image3D d;
uniform int uOdd;
const ivec3 S[6]=ivec3[6](ivec3(1,0,0),ivec3(-1,0,0),ivec3(0,1,0),ivec3(0,-1,0),ivec3(0,0,1),ivec3(0,0,-1));
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);c.x=c.x*2+((c.y+c.z+uOdd)&1);
  if(texelFetch(tFlow,c,0).a<FULL){imageStore(q,c,vec4(0.));return;}
  float p=imageLoad(q,c).r,s=0.,n=0.;
  for(int i=0;i<6;i++){ivec3 k=c+S[i];if(hard(k))continue;n+=1.;s+=imageLoad(q,k).r;}          // in the air it is 0
  p=mix(p,(s-imageLoad(d,c).r)/max(n,1.),1.7);
  imageStore(q,c,vec4(abs(p)<1e4?p:0.));
}
"""

# o: the speeds after that, a: which of the three are known. e: only the change, a: how full the cell is.
BALANCE = BOX + EACH + FULL + """
layout(binding=6) uniform sampler3D tFlow;
layout(rgba16f,binding=0) writeonly uniform image3D o;
layout(r32f,binding=1) readonly uniform image3D q;
layout(rgba16f,binding=2) writeonly uniform image3D e;
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID),X=ivec3(1,0,0),Y=ivec3(0,1,0),Z=ivec3(0,0,1);vec4 m=texelFetch(tFlow,c,0);
  vec3 near=vec3(texelFetch(tFlow,max(c-X,ivec3(0)),0).a,texelFetch(tFlow,max(c-Y,ivec3(0)),0).a,
                 texelFetch(tFlow,max(c-Z,ivec3(0)),0).a),top=max(near,vec3(m.a)),low=min(near,vec3(m.a));
  vec3 g=imageLoad(q,c).r-vec3(imageLoad(q,c-X).r,imageLoad(q,c-Y).r,imageLoad(q,c-Z).r);
  g*=step(vec3(FULL),top)*step(vec3(0.),low);          // walls keep their speed
  bvec3 b=greaterThan(max(near,0.)+max(m.a,0.),vec3(.003));
  imageStore(o,c,vec4(m.xyz-g,float(int(b.x)+2*int(b.y)+4*int(b.z))));
  imageStore(e,c,vec4(-g,max(m.a,0.)));
}
"""

# The air next to the paint moves with it, so that every drop finds a speed all around itself.
EXTEND = BOX + EACH + """
layout(binding=6) uniform sampler3D tFlow;
layout(rgba16f,binding=0) writeonly uniform image3D o;
const ivec3 S[6]=ivec3[6](ivec3(1,0,0),ivec3(-1,0,0),ivec3(0,1,0),ivec3(0,-1,0),ivec3(0,0,1),ivec3(0,0,-1));
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);vec4 m=texelFetch(tFlow,c,0);int k=int(m.a+.5);
  if(k!=7){
    vec3 s=vec3(0.),n=vec3(0.);
    for(int i=0;i<6;i++){vec4 a=texelFetch(tFlow,clamp(c+S[i],ivec3(0),N-1),0);int b=int(a.a+.5);
      vec3 w=vec3(b&1,(b>>1)&1,(b>>2)&1);s+=a.xyz*w;n+=w;}
    if((k&1)==0&&n.x>0.){m.x=s.x/n.x;k|=1;}
    if((k&2)==0&&n.y>0.){m.y=s.y/n.y;k|=2;}
    if((k&4)==0&&n.z>0.){m.z=s.z/n.z;k|=4;}}
  imageStore(o,c,vec4(m.xyz,float(k)));
}
"""

# What happens to every drop.
FLY = BOX + DROP % ("", "") + """
layout(local_size_x=256) in;
// Its place in a shape. w: 0 none, 1 in the title, 2 to 2.9 runs down from it, 3 in a column.
layout(std430,binding=3) buffer Goals{vec4 goal[];};
layout(binding=6) uniform sampler3D tFlow;
layout(binding=7) uniform sampler3D tChange;
uniform int uWhat;                             // 0: go on. Start 1: with a pool, 2: with the title, 3: with columns
uniform float uThick,uFall,uTries,uBands;
uniform float uSpray,uBurst;                   // a snare throws up some drops, the title bursts
uniform vec4 uTitle;                           // size, height of its middle, half its depth, how high the paint has come
uniform vec4 uJet[%d],uPush[%d];                 // place x and z, how wide, how strong; radius, outwards, fingers, turn
const float SPOTS=13.,GAP=.158;                // the columns, with the bass in the middle
vec3 sides(sampler3D q,vec3 p){vec3 g=(p-LOW)/H;return vec3(textureLod(q,(g+vec3(.5,0.,0.))/vec3(N),0.).x,
  textureLod(q,(g+vec3(0.,.5,0.))/vec3(N),0.).y,textureLod(q,(g+vec3(0.,0.,.5))/vec3(N),0.).z);}
float ink(vec3 p){
  if(uWhat==3)return mod(floor(p.x/GAP+.5*SPOTS+.15*noise(p.xz*6.)+8.),4.);      // a stripe for every column
  float a=atan(p.z,p.x)/TAU,r=length(p.xz)/RIM;r+=.12*(noise(p.xz*3.+uSeed.xy*50.)-.5);
  return mod(floor(fract(a+.8*r+uSeed.x)*uBands),4.);}
float ink(vec2 q){                             // in the title: every letter has its own, with some white veins
  int k=0;float near=9.;for(int i=0;i<int(uWords.w);i++){vec4 b=uLetters[i];float d=box(q-b.xy,b.zw);if(d<near){near=d;k=i;}}
  float n=fbm(q*2.6+uSeed.xz*40.);return abs(n-.47)<.03?0.:(k&1)==0?1.:3.;}
vec2 under(vec2 q){return vec2(q.x*.74,-.75*(q.y-uTitle.y));}      // where in the pool the title takes its paint from
vec3 throwUp(vec3 p){                          // what a kick does to the paint at this place
  vec3 v=vec3(0.);float r=length(p.xz),deep=.25+.75*smoothstep(bowl(r),LEVEL,p.y);
  if(p.y<.6)for(int k=0;k<uJet.length();k++)if(uJet[k].w!=0.){
    vec2 d=p.xz-uJet[k].xy;float l=length(d),w=atan(d.y,d.x);d/=l+1e-3;
    float g=exp(-sq((l-uPush[k].x)/uJet[k].z))*deep;
    if(uPush[k].x>0.)g*=.50+.38*cos(w*uPush[k].z+uPush[k].w+sin(w*2.+uPush[k].w))+.24*noise(vec2(w*1.6+9.,uPush[k].w*7.));
    v+=vec3(d.x*uPush[k].y,1.,d.y*uPush[k].y)*uJet[k].w*g;}
  if(uSpray>0.&&p.y<.4){vec2 c=floor(p.xz*9.),h=h22(c+uSpray*17.);
    if(h.x>.95)v.y+=exp(-sq(length(p.xz-(c+.3+.4*h22(c+3.))/9.)/.025))*deep*(3.5+3.*h.y);}
  return v;}
float loud(float n){                           // this part of the spectrum, which falls more slowly than it rises
  float l=0.;for(int i=0;i<4;i++)l=max(l,specAgo(.02+.105*abs(n),.09*float(i))*(1.-.15*float(i)));return l;}
vec3 column(float k,float u,uint i){           // a jet as high as its part of the spectrum. Every kick throws up the ball on it
  float n=k-.5*(SPOTS-1.),x=n*GAP,high=.10+1.30*pow(.6*loud(n)+.2*(loud(n-1.)+loud(n+1.)),1.15);vec3 h=h13(float(i%%4093u)),o;
  if(u>.86){
    float r=h11(k*3.7+uKicks[0].z*97.),q=clamp(uKicks[0].x/(.36+.10*r),0.,1.);
    o=vec3(sqrt(h.x-h.x*h.x)*2.*vec2(cos(TAU*h.y),sin(TAU*h.y)),2.*h.x-1.)*pow(h.z,.333)*.058;
    o.y+=high+.10+(.20+.60*r)*uKicks[0].y*4.*q*(1.-q);}
  else{
    float y=u/.86*high,wide=.034*(1.+1.9*exp(-y/.07))*(1.+.30*smoothstep(.1,.5,y)*sin(y*24.-uTime.y*11.+k*2.4))
      *pow(clamp((high-y)/.14,0.,1.),.45);
    o=vec3(cos(TAU*h.y),0.,sin(TAU*h.y))*wide*sqrt(h.x)+vec3(0.,y,0.);}
  vec2 way=vec2(sin(o.y*5.+uTime.y*4.+k*2.),cos(o.y*4.+uTime.y*3.+k*3.))*.022*o.y;
  return vec3(x*(1.+.20*o.y*o.y)+way.x+o.x,LEVEL-.05+o.y,.34*cos(x*1.5)-.12+way.y+o.z);}
void main(){
  uint i=gl_GlobalInvocationID.x;vec4 A=at[i],B=go[i];vec3 p=A.xyz,v=B.xyz;
  seed=i*2654435769u+uint(uTime.w)*747796405u;pcg();
  bool again=uWhat>0;
  if(uWhat==2){
    float inset=-clamp(H*.5/uTitle.x,.012,.030);           // the skin makes everything thicker, which matters in small letters
    vec3 h=fract(vec3(i*3242174889u,i*2447445414u,i*1791398085u)*2.3283064365387e-10);goal[i]=vec4(0.);
    if(i%%32u==0u){                                         // threads, from the lowest line into the pool or from the next one on to it
      float k=floor(rnd()*13.),x=(k+.2+.6*h11(k+uSeed.z*9.))/13.-.5,low=.12,last=1.;int n=0,which=int(rnd()*1.7);
      for(int j=0;j<50;j++){vec2 q=vec2(x*uWords.x,-.52+.02*float(j));float d=letters(q),y=uTitle.y+q.y*uTitle.x;
        if(d<-.02&&last>=-.02){if(n==which){goal[i]=vec4(q.x*uTitle.x,y+.03,rnd(),2.+.4*low);break;}n++;}
        if(d>=-.02&&last<-.02)low=y-.02;
        last=d;}}
    else for(int k=0,n=int(uTries+rnd());k<min(n,8);k++){vec2 q=(h.xy-.5)*vec2(uWords.x,1.);
      if(letters(q)<inset){goal[i]=vec4(q.x*uTitle.x,uTitle.y+q.y*uTitle.x,(h.z*2.-1.)*uTitle.z,1.);break;}
      h=fract(h+vec3(.8191725,.6710436,.5497005)*.37+.113);}}
  else if(uWhat>0)goal[i]=uWhat==3&&i%%6u==0u?vec4(floor(rnd()*SPOTS),rnd(),0.,3.):vec4(0.);
  if(!again){
    float full=textureLod(tChange,inBox(p),0.).a,near=smoothstep(.02,.2,full);
    vec3 flow=sides(tFlow,p);
    vec4 G=goal[i];
    if(uBurst>0.&&G.w>.5){G.w=0.;v+=normalize(p-vec3(0.,uTitle.y-.25,-.35)+1e-3)*uBurst*(.35+1.3*noise(p*5.+uSeed.x*30.));}
    goal[i].w=G.w;
    if(G.w>.5){                                            // held in a shape: a spring pulls it to its place
      vec3 to=G.xyz;
      if(G.w<1.5){
        float w=length(to.xy-vec2(0.,uTitle.y)),up=uTitle.w-.35*h11(float(i&8191u));
        to.y=min(to.y,up);float f=smoothstep(.12,.12+.5*(G.y-.12),to.y);
        to.xz=mix(under(G.xy)+vec2(0.,to.z*.3),to.xz,f);
        to.z+=.13*waves(w,4.5,.30,3.5);to.y+=.04*waves(w,4.5,.30,3.5);}
      else if(G.w>2.9)to=column(G.x,G.y,i);
      else{                                                // running down: thick above, thin below, a drop at the end
        float u=fract(G.z+uTime.y*.45),k=float(i%%97u)*2.4,wide=.012+.030*sq(1.-u)*(1.-u)+.016*exp(-sq((u-.93)/.05));
        to=vec3(G.x+.012*sin(u*5.+G.x*30.),mix(G.y,(G.w-2.)*2.5,u),0.)+vec3(cos(k),0.,sin(k))*wide*sqrt(h11(float(i%%89u)));
        if(uTitle.w<G.y)to=p;}
      float k=34.*(.8+.4*h11(float(i&1023u)));
      v=(v+(to-p)*k*k*uDt)/(1.+1.6*k*uDt+k*k*uDt*uDt);p+=v*uDt;}
    else{
      v=mix(v+sides(tChange,p),flow,near*(1.-exp(-uDt*uThick)))+throwUp(p);
      v.y-=uFall*uDt;
      p+=mix(v,sides(tFlow,p+.5*uDt*flow),near*.9)*uDt;}
    float r=length(p.xz);
    if(r<RIM){float h=bowl(r)+uLift*dome(r)+.004;if(p.y<h){p.y=h;v.y=max(v.y,uPump*dome(r));v.xz*=.8;}}
    else if(r<RIM+.14&&p.y<.17){                           // on top of the rubber ring, or in front of it
      if(p.y>.13){p.y=.171;v.y=max(v.y,0.);}
      else{vec2 n=p.xz/r;p.xz=n*(RIM-.002);v.xz-=max(dot(v.xz,n),0.)*n;}}
    again=p.y<LOW.y+.06||any(greaterThan(abs(p.xz),vec2(1.44)))||!(dot(v,v)<1e4)||!(dot(p,p)<99.);
    p.y=min(p.y,LOW.y+SIZE.y-.06);
    B.w=G.w>.5?-1.2:mix(9.,1.,smoothstep(.04,.40,full));}  // a lonely drop is drawn larger, or it would not be seen
  if(again){                                               // lost: back into the pool
    float w=TAU*rnd(),r=RIM*sqrt(rnd())*.985;vec2 q=r*vec2(cos(w),sin(w));
    if(uWhat==2&&goal[i].w>.5)q=under(goal[i].xy);
    float b=bowl(length(q));p=vec3(q.x,uWhat>0?mix(b+.003,LEVEL,rnd()):b+.02,q.y);v=vec3(0.);B.w=goal[i].w>.5?-1.2:1.;
    if(uWhat>0)A.w=ink(p);                                 // later it keeps its paint
    if(uWhat==2&&goal[i].w>.5)A.w=ink((goal[i].xy-vec2(0.,uTitle.y))/uTitle.x);
    if(goal[i].w>2.9){p=column(goal[i].x,goal[i].y,i);A.w=mod(goal[i].x+8.,4.);}}
  at[i]=vec4(p,A.w);go[i]=vec4(v,B.w);
}
""" % (JETS, JETS)

# The fine grid, made smooth. Four numbers: how much of each paint.
SURFACE = BOX + EACH + """
layout(binding=6) uniform sampler2D tSum;
layout(rgba16f,binding=0) writeonly uniform image3D o;
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);vec4 s=vec4(0.);const vec2 A=vec2(FINE,M.z/FINE)*vec2(M.xy);
  for(int k=-1;k<=1;k++){int z=clamp(c.z+k,0,M.z-1);vec2 b=vec2(c.xy)+.5+vec2(z%FINE,z/FINE)*vec2(M.xy);
    vec4 q=textureLod(tSum,(b+vec2(.5,.5))/A,0.)+textureLod(tSum,(b+vec2(-.5,.5))/A,0.)
          +textureLod(tSum,(b+vec2(.5,-.5))/A,0.)+textureLod(tSum,(b+vec2(-.5,-.5))/A,0.);
    s+=q*(k==0?.125:.0625);}
  imageStore(o,c,s);
}
"""

# Once more: what is full counts as full, however many drops there are, so that only the shape is left.
SKIN = BOX + EACH + """
layout(binding=6) uniform sampler3D tPaint;
layout(r16f,binding=0) writeonly uniform image3D o;
void main(){
  vec3 u=(vec3(gl_GlobalInvocationID)+.5)/vec3(M);float s=0.;
  for(int i=0;i<8;i++){vec3 e=vec3(i&1,(i>>1)&1,i>>2)-.5;s+=min(dot(textureLod(tPaint,u+e*1.15/vec3(M),0.),vec4(2.6)),1.);}
  imageStore(o,ivec3(gl_GlobalInvocationID),vec4(s*.125));
}
"""

# The same at half the size, for soft shadows.
HALVE = BOX + EACH + """
layout(binding=6) uniform sampler3D tSkin;
layout(r16f,binding=0) writeonly uniform image3D o;
void main(){imageStore(o,ivec3(gl_GlobalInvocationID),textureLod(tSkin,(vec3(gl_GlobalInvocationID)+.5)/vec3(N),0.));}
"""

# For every block of 8 x 8 x 8 cells: how many blocks away the next paint is, so that rays can leap over the air.
NEAR = BOX + """
layout(local_size_x=4,local_size_y=4,local_size_z=4) in;
layout(binding=6) uniform sampler3D tSkin;
layout(r16f,binding=0) uniform image3D o;
uniform bool uFar;
const ivec3 B=M/8;
void main(){
  ivec3 c=ivec3(gl_GlobalInvocationID);
  if(!uFar){float m=0.;
    for(int i=0;i<64;i++)m=max(m,textureLod(tSkin,(vec3(c)*8.+vec3(i&3,(i>>2)&3,i>>4)*2.+1.)/vec3(M),0.).r);
    imageStore(o,c,vec4(m>.02?0.:9.));return;}
  float d=imageLoad(o,c).r;if(d<.5)return;
  for(int x=-2;x<=2;x++)for(int y=-2;y<=2;y++)for(int z=-2;z<=2;z++){ivec3 k=c+ivec3(x,y,z);
    if(any(lessThan(k,ivec3(0)))||any(greaterThanEqual(k,B)))continue;
    if(imageLoad(o,k).r<.5)d=min(d,float(max(abs(x),max(abs(y),abs(z)))));}
  imageStore(o,c,vec4(min(d,3.)));
}
"""

CODE = BOX + """
layout(binding=6) uniform sampler3D tPaint;            // how much of each paint
layout(binding=7) uniform sampler3D tSkin;             // 1 inside, 0 outside
layout(binding=8) uniform sampler3D tRough;            // the same, but coarse
layout(binding=9) uniform sampler3D tNear;
uniform vec3 uBack,uGlow,uInk[4];
uniform float uLamp,uSpot,uGlint;
const float SKIN=.42;
const vec3 L=normalize(vec3(-.50,.80,.38));
float thick(vec3 p){return textureLod(tSkin,inBox(p),0.).r;}
float rough(vec3 p){return textureLod(tRough,inBox(p),0.).r;}
// The paint there is most of wins, almost: that keeps the colours clean and gives edges like in marble.
vec3 ink(vec3 p){vec4 m=max(textureLod(tPaint,inBox(p),0.),0.);m/=dot(m,vec4(1.))+1e-4;m*=m*m;m/=dot(m,vec4(1.))+1e-4;
  return uInk[0]*m.x+uInk[1]*m.y+uInk[2]*m.z+uInk[3]*m.w;}
vec3 normal(vec3 p){const vec2 e=vec2(.028,0.);
  return normalize(vec3(thick(p-e.xyy)-thick(p+e.xyy),thick(p-e.yxy)-thick(p+e.yxy),thick(p-e.yyx)-thick(p+e.yyx))+1e-5);}
float seek(vec3 ro,vec3 rd,float s1){                  // where the ray meets paint, or -1
  vec2 h=hitBox(ro,rd,LOW+SIZE*.5,SIZE*.5-.012);if(h.y<0.)return -1.;
  float s=max(h.x,0.),e=.018;s1=min(s1,h.y);vec3 inv=1./(rd+vec3(equal(rd,vec3(0.)))*1e-6);
  for(int i=0;i<110;i++){
    if(s>s1)break;vec3 p=ro+rd*s;
    float d=texelFetch(tNear,ivec3((p-LOW)*8.),0).r;
    if(d>.5){vec3 c=(p-LOW)*8.,b=(floor(c)+step(vec3(0.),rd)-c)*.125*inv;
      s+=max(min(b.x,min(b.y,b.z)),0.)+(d-1.)*.125+.002;continue;}
    if(thick(p)>SKIN){float x=s-e,y=s;for(int k=0;k<5;k++){float m=(x+y)*.5;if(thick(ro+rd*m)>SKIN)y=m;else x=m;}return y;}
    s+=e;}
  return -1.;}
// The studio: a coloured backdrop with a spot on it, a large soft lamp above on the left, a narrow one on the right.
vec3 backdrop(vec3 ro,vec3 rd){float a=max(dot(uGlow-ro,rd),.1),r=length(ro+rd*a-uGlow),g=exp(-r*r*(.16-.05*uSpot));
  return uBack*mix(uBack,vec3(1.),g)*(.20+(1.+.7*uSpot)*g);}      // away from the spot it is darker, and stronger in colour
float lamp(vec3 d,vec3 a,vec2 size,float soft){
  vec3 x=normalize(cross(vec3(0.,1.,0.),a)),y=cross(a,x);float k=dot(d,a);
  return k>0.?smoothstep(.03,-.03,box(vec2(dot(d,x),dot(d,y))/k,size)-soft):0.;}
vec3 lamps(vec3 d){
  return uHot.rgb*uGlint*(7.*lamp(d,normalize(vec3(-.62,.62,.48)),vec2(.36,.46),.05)
                         +3.5*lamp(d,normalize(vec3(.86,.35,.20)),vec2(.09,.62),.03));}
vec3 around(vec3 d){return mix(uBack*.10,uBack*(.55+.6*uSpot),smoothstep(-.5,.6,d.y-.5*d.z))+vec3(.10)*smoothstep(.0,1.,d.y);}
float open(vec3 p,vec3 d,float far){                   // how much of the light from there gets through
  float a=1.;for(int i=1;i<=10;i++)a*=1.-.42*rough(p+d*far*sq(float(i)/10.));return a;}
vec3 paint(vec3 p,vec3 rd){
  vec3 n=normal(p),r=reflect(rd,n),k=ink(p-n*.012);
  float ao=1.;for(int i=1;i<=5;i++)ao-=.26*rough(p+n*(.035*float(i)))/float(i);ao=clamp(ao,.06,1.);
  float sh=open(p+n*.035,L,.9),up=.5+.5*n.y,f=fresnel(max(dot(-rd,n),0.),.045);
  vec3 dark=pow(vec3(ao),1.6-.9*k);                    // light that bounces between folds takes the colour on
  vec3 c=k*(uHot.rgb*max(dot(n,L)*.85+.15,0.)*sh*1.55*uLamp
           +(mix(uBack*.35,vec3(.62),up)+uBack*(.45+1.2*uSpot)*max(-n.z,0.))*dark);
  float s=seek(p+n*.05,r,1.2);
  vec3 e=s>0.?ink(p+n*.05+r*(s+.012))*.55:around(r)+lamps(r);
  return c+e*f*mix(1.,ao,.5);}
float ring(vec3 p,out int id){                         // the loudspeaker: rubber, metal, screws, box, membrane
  float r=length(p.xz),i,a=length(vec2(r-1.235,p.y-.075))-.092,b=box(vec2(r-1.46,p.y+.005),vec2(.095,.02))-.012;
  float w=turnto(p.xz,8.,i);vec3 q=vec3(r*cos(w)-1.46,p.y-.022,r*sin(w));float s=max(length(q)-.036,abs(q.y)-.014);
  id=0;if(b<a){a=b;id=1;}if(s<a){a=s;id=2;}if(p.y+.03<a){a=p.y+.03;id=3;}
  if(r<1.16&&p.y-bowl(r)<a){a=p.y-bowl(r);id=4;}return a;}
float seekRing(vec3 ro,vec3 rd,out int id){
  id=0;if(rd.y>-1e-3)return -1.;
  float s=max((.17-ro.y)/rd.y,0.);
  for(int i=0;i<40;i++){float d=ring(ro+rd*s,id);if(d<.002)return s;s+=d*.9;if(s>9.)break;}
  return -1.;}
vec3 metal(vec3 p,vec3 rd,int id,vec3 behind){
  const vec2 e=vec2(.002,0.);int j;
  vec3 n=normalize(vec3(ring(p+e.xyy,j)-ring(p-e.xyy,j),ring(p+e.yxy,j)-ring(p-e.yxy,j),ring(p+e.yyx,j)-ring(p-e.yyx,j))+1e-6);
  bool shine=id==1||id==2;vec3 k=id==0?vec3(.012):id==1?vec3(.27):id==2?vec3(.4):vec3(.02),q=reflect(rd,n);
  float sh=open(p+n*.03,L,.9),h=seek(p+n*.03,q,2.);
  vec3 v=h>0.?ink(p+n*.03+q*(h+.012))*.6:around(q)+lamps(q)*.35;
  vec3 c=k*(uHot.rgb*max(dot(n,L),0.)*sh*uLamp+uBack*.25)+v*fresnel(max(dot(-rd,n),0.),shine?.55:.05);
  return mix(c,behind,smoothstep(1.75,2.6,length(p.xz)));}
vec3 world(vec3 ro,vec3 rd,float t){
  int id;float b=seekRing(ro,rd,id),s=seek(ro,rd,b>0.?b:1e3);
  if(s>0.)return paint(ro+rd*s,rd);
  vec3 c=backdrop(ro,rd);
  return b>0.?metal(ro+rd*b,rd,id,c):c;}
"""


class Paint(World):
    name = "paint"
    suits = dict(four=0.7, bright=0.6, half=0.5, wobble=0.5, broken=0.4, vocal=0.3)
    sort = "object"
    daylight = True
    shots = 4
    bars = 1
    steps = True                    # it goes on from one picture to the next
    orders = ((0, 1, 2, 3), (2, 1, 0, 3), (3, 1, 2, 0))
    film = Film(exposure=0.9, glow=0.10, spread=0.6, streak=0.03, vignette=0.25, vivid=1.15, contrast=0.4)

    def __init__(self, stage):
        super().__init__(stage)
        gl = stage.gl
        self.clear, self.gather, self.spread, self.press, self.balance, self.extend, self.fly = (
            stage.compute(c) for c in (CLEAR, GATHER, SPREAD, PRESS, BALANCE, EXTEND, FLY))
        self.surface, self.smooth, self.halve, self.leap = (stage.compute(c) for c in (SURFACE, SKIN, HALVE, NEAR))
        self.splat = stage.program(SPLAT_VS, SPLAT_FS)
        self.points = gl.vertex_array(self.splat.program, [])
        self.shader = stage.rays(CODE)
        self.drops = [gl.buffer(reserve=DROPS * 16) for _ in range(3)]
        double = tuple(2 * n for n in CELLS)
        self.before, self.flow, self.flow2, self.change = (self._block(CELLS) for _ in range(4))
        self.pressure, self.excess = (self._block(CELLS, 1, "f4") for _ in range(2))
        self.paint, self.skin = self._block(double), self._block(double, 1)
        self.rough, self.near = self._block(CELLS, 1), self._block(tuple(n // 4 for n in CELLS), 1)
        self.sums = [stage.gpu.target((c * n[0], n[2] // c * n[1]), "f2") for n, c in zip((CELLS, double), COLS)]
        self.place, self.shot_t, self.early = "", 0.0, []

    def _block(self, size, parts=4, dtype="f2"):
        t = self.stage.gl.texture3d(size, parts, dtype=dtype)
        t.repeat_x = t.repeat_y = t.repeat_z = False
        t.filter = moderngl.LINEAR, moderngl.LINEAR
        return t

    def begin(self, s):
        self.place = ""

    # ------------------------------------------------------------- the liquid

    def reset(self, s):
        """Fresh paint, and the first splash is already in the air."""
        self.kicks, self.snares, self.beat = s.kicks, s.snares, math.floor(s.shot_beats)
        self.quiet = 0.12                   # the kick that brought us here may still come
        self.number, self.since, self.burst, self.lift = 0, 0.0, False, 0.0
        wide = self.stage.letters.words[0]
        size = min(2.70 / wide, 1.15)
        self.title = size, 0.98, min(0.13, 0.17 * size)
        # Every drop tries so many places in the box around the title. Then the letters are full, but not fuller.
        tries = wide * size ** 2 * 2 * self.title[2] * REST * 32 ** 3 / DROPS
        self._bind()
        self.pressure.bind_to_image(0, False, True)
        self.clear.run(*GROUPS)
        self.fly.run(DROPS // 256, uWhat={"title": 2, "fountain": 3}.get(self.place, 1), uTitle=(*self.title, 0.0),
                     uTries=tries, uBands=8.0 if self.place == "crown" else 4.0)
        self.stage.gl.memory_barrier()
        self.early = {"title": [0.06] * 3, "fountain": [0.02] * 2}.get(self.place, [0.038] * 6)
        self.catch_up(s, self.launch(s))

    def catch_up(self, s, jets=()):
        """What happened before the first picture. That is a lot of work, so
        half of it waits for the second one."""
        for i in range(min(3, len(self.early))):
            dt = self.early.pop()
            self.step(s, dt, () if i else jets, rounds=8, early=sum(self.early))

    def _bind(self):
        self.stage.ready()
        for i, b in enumerate(self.drops):
            b.bind_to_storage_buffer(1 + i)

    def collect(self, fine):
        """All drops into a grid."""
        gl = self.stage.gl
        texture, target = self.sums[fine]
        target.use()
        target.clear()
        gl.enable(gl.BLEND | gl.PROGRAM_POINT_SIZE)
        gl.blend_func = gl.ONE, gl.ONE
        self.splat.set(uFine=fine)
        self.points.render(moderngl.POINTS, DROPS, instances=2)
        gl.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        gl.disable(gl.BLEND | gl.PROGRAM_POINT_SIZE)
        gl.memory_barrier()
        texture.use(6)

    def step(self, s, dt, jets=(), rounds=14, early=0.0, **hits):
        """Everything moves on by dt. early: seconds until the picture that this is for."""
        gl = self.stage.gl
        # The membrane jumps with the kick and trembles with the bass.
        lift = 0.07 * s.kick + 0.02 * s.bass * math.sin(55 * s.drop_t)
        pump = clamp((lift - self.lift) / dt, -2.5, 2.5)
        self.lift += pump * dt

        def run(shader, groups=GROUPS, **values):
            shader.run(*groups, uDt=dt, uLift=self.lift, uPump=pump, **values)
            gl.memory_barrier()

        self._bind()
        self.collect(False)
        self.before.bind_to_image(0, False, True)
        run(self.gather)
        self.before.use(6)
        self.excess.bind_to_image(0, False, True)
        run(self.spread, uHold=HOLD)
        self.pressure.bind_to_image(0, True, True)
        self.excess.bind_to_image(1, True, False)
        for i in range(2 * rounds):
            self.press.run(GROUPS[0] // 2, *GROUPS[1:], uOdd=i & 1)
            gl.memory_barrier(gl.SHADER_IMAGE_ACCESS_BARRIER_BIT)
        self.flow.bind_to_image(0, False, True)
        self.pressure.bind_to_image(1, True, False)
        self.change.bind_to_image(2, False, True)
        run(self.balance)
        for i in range(2):
            self.flow.use(6)
            self.flow2.bind_to_image(0, False, True)
            run(self.extend)
            self.flow, self.flow2 = self.flow2, self.flow
        self.flow.use(6), self.change.use(7)
        jet, push = np.zeros((2, JETS, 4), np.float32)
        for i, (a, b) in enumerate(jets[:JETS]):
            jet[i], push[i] = a, b
        risen = 0.1 + 5.5 * max(0.0, s.shot_t + 0.22 - early)
        run(self.fly, (DROPS // 256,), uWhat=0, uThick=TOUGH, uFall=FALL, uTitle=(*self.title, risen), uJet=jet,
            uPush=push, **{name: hits.get(name, 0.0) for name in ("uSpray", "uBurst")})

    def cover_with_skin(self):
        """The surface of all paint, and what helps the rays to find it."""
        gl, double = self.stage.gl, [2 * n for n in GROUPS]
        self._bind()
        self.collect(True)
        self.paint.bind_to_image(0, False, True)
        self.surface.run(*double)
        gl.memory_barrier()
        self.paint.use(6)
        self.skin.bind_to_image(0, False, True)
        self.smooth.run(*double)
        gl.memory_barrier()
        self.skin.use(6)
        self.rough.bind_to_image(0, False, True)
        self.halve.run(*GROUPS)
        self.near.bind_to_image(0, True, True)
        for far in (False, True):
            self.leap.run(*(-(-n // 16) for n in CELLS), uFar=far)
            gl.memory_barrier()

    # -------------------------------------------------------------- the music

    def launch(self, s):
        """What the next kick does. For every jet: where it is, how wide and
        how strong. Then for rings: radius, how much it leans outwards, how
        many fingers it has, and how they are turned."""
        n = self.number
        self.number += 1
        a, b, c, d = np.random.default_rng(int(s.seed[2] * 1e6) + 31 * n).random(4)
        x, z = a - 0.5, b - 0.5
        if self.place == "above":           # a star
            radius = 0.30 + 0.4 * ((0.5 * n + c) % 1)
            return [((0.25 * x, 0.25 * z, 0.10, 5.6 if n else 6.4), (radius, 0.42, 7 + int(4 * c), 6 * d))]
        if self.place != "crown":
            return []
        if n % 4 == 1:                      # a wide crown
            return [((0.0, 0.0, 0.11, 5.8), (0.78, 0.12, 9, 6 * d))]
        if n % 4 == 3:                      # three jets in the middle
            turns = [2.1 * i + 6 * a for i in range(3)]
            return [((0.22 * math.cos(w), 0.22 * math.sin(w), 0.085, 6.2 - 0.9 * i), (0, 0, 0, 0))
                    for i, w in enumerate(turns)]
        return [((0.2 * x, 0.2 * z, 0.10, 6.4), (0.42 + 0.04 * (n % 4), 0.32, 8 + int(3 * c), 6 * d))]

    def paints(self, s):
        """The backdrop and the four paints."""
        c = s.colours
        back = {"crown": c.tint, "fountain": c.second}.get(self.place, c.accent)
        a, b = (x for x in (c.tint, c.second, c.accent) if x is not back)
        return back, np.array([c.hot * 0.80, a, c.deep * 1.2, b], np.float32)

    def camera(self, s):
        side = 1 if s.seed[3] < 0.5 else -1
        q, place = s.shot_t, PLACES[self.position(s)]
        if place == "title":
            turn = min(1.0, 2.6 / self.stage.letters.words[0])      # long titles more from the front
            return Camera(at=(side * (1.0 - 0.30 * q) * turn, 0.72, 2.70), to=(0.0, 0.74, 0.0), fov=47,
                          lens=0.025, focus=2.75)
        if place == "above":
            return Camera(at=(side * (0.55 - 0.2 * q), 2.62 - 0.12 * q, 0.95), to=(0.0, 0.1, 0.02), fov=50,
                          roll=side * 0.16 * q, lens=0.03, focus=1.75)
        if place == "fountain":
            return Camera(at=(side * (-0.8 + 0.25 * q), 0.55, 2.45), to=(0.0, 0.52, 0.0), fov=46,
                          lens=0.012, focus=2.2)
        return Camera(at=(side * (-0.8 + 0.35 * q), 0.50, 2.40), to=(0.0, 0.64, 0.0), fov=47, lens=0.018, focus=2.3)

    def draw(self, s):
        stage, m = self.stage, s.music
        place = PLACES[self.position(s)]
        if place != self.place or s.shot_t < self.shot_t - 0.05:
            self.place = place
            self.reset(s)
        else:
            self.catch_up(s)
        self.shot_t = s.shot_t

        dt = s.extra.get("real_dt", s.dt)
        self.quiet, self.since = self.quiet - dt, self.since + dt
        beat, self.beat = self.beat, math.floor(s.shot_beats)
        late = self.beat != beat and self.since > 1.2 / s.extra.get("bps", 2.0)     # without kicks the beat does it
        jets, hits = (), {}
        if self.quiet <= 0 and (s.kicks != self.kicks or late):
            jets, self.since = self.launch(s), 0.0
        if self.quiet <= 0 and s.snares != self.snares and place != "fountain":
            hits["uSpray"] = 1.0 + s.snares % 50
        self.kicks, self.snares = s.kicks, s.snares

        pace = 0.35 + 1.1 * math.exp(-self.since / 0.09)        # slow motion, but quick on the kick
        if place == "fountain" or place == "title" and not self.burst:
            pace = 1.0
        if place == "title" and s.shot_beats >= 3 and not self.burst:
            self.burst, hits["uBurst"] = True, 3.4
        if s.dt * pace > 1e-4:
            self.step(s, min(s.dt, 1 / 30) * pace, jets, **hits)

        self.cover_with_skin()
        self.paint.use(6), self.skin.use(7), self.rough.use(8), self.near.use(9)
        back, inks = self.paints(s)
        at, to = np.array(stage.camera.at), np.array(stage.camera.to)
        # The spot on the backdrop follows the melody up and down.
        high = 0.25 + 1.2 * (m.lead - 0.5) * m.lead_on
        glow = to + (to - at) / max(1e-3, float(np.linalg.norm(to - at))) * 2.2 + np.array([0, high, 0])
        stage.draw(self.shader, uBack=back, uInk=inks, uGlow=glow, uSpot=s.snare, uLamp=1 + 0.35 * s.kick,
                   uGlint=1 + 0.35 * s.kick + 0.4 * s.hat)
