"""A city above the clouds, on a bright morning.

Its towers rise out of the clouds and sink back into them like the bars of an
equalizer: every one belongs to a band of the spectrum. The cover hangs on the
front of the largest one. An airship carries the title past, balloons fire
their burners, and all of them dance: the towers lean from side to side and
what flies hops with the beat. Every kick sends a wave through the clouds and
bursts into a star of coloured smoke, the way fireworks look by day.
"""

import math
from dataclasses import replace

import numpy as np

from .. import glsl
from ...motion import clamp
from .base import Camera, Film, World

SIZE = 64                       # blocks, then the city begins again
BALLOONS = 7

# The plan of the city, one dot for every block: height, shape, how loud its band is, a random number.
PLAN = glsl.HEAD + """
in vec2 v;out vec4 o;
uniform vec4 uFree;             // no towers near the line between these two places (x, z)
void main(){
  vec2 c=floor(gl_FragCoord.xy)-%(half).1f;vec4 h=vec4(h23(c+uSeed.x*50.),h21(c.yx+9.+uSeed.x*50.));
  float band=fract((c.y+.5)/14.+.35*h.w*step(1.5,abs(c.x))),lev=pow(max(spec(.02+.85*band),0.),1.3);
  float group=fog(vec3(c*.11,uSeed.x)),there=step(h.y,mix(.10,.75,smoothstep(.42,.62,group)));
  vec2 way=uFree.zw-uFree.xy,q=c-uFree.xy;float near=length(q-way*clamp(dot(q,way)/dot(way,way),0.,1.));
  there*=step(1.45,near)*step(2.6,length(c-uFree.zw));
  o=vec4(there*(mix(.35,1.7,h.x*h.x)+1.2*lev*(.5+.5*h.w)),h.z,lev,h.w);
}
""" % dict(half=SIZE / 2)

CODE = """
layout(binding=6) uniform sampler2D tPlan;
uniform vec4 uMega;             // the largest tower: x, z, half its width, its height
uniform vec4 uShip[4];          // the airship: its middle and how long it is, forward, upwards, to the side (the title is on both)
uniform vec4 uBall[%(balloons)d];   // the balloons: middle and size
uniform vec4 uSun;              // the way to the sun, how far the balloons' burners are open
uniform vec4 uWave;             // where the waves in the clouds start: x, z, how fast they run, -
uniform vec2 uLean;             // how far all towers lean to the side, for every 1 they are high
uniform float uStars;           // 1: with fireworks
uniform vec3 uBlue,uPaint;      // the colour of the sky, and one that stands out against it
// One block is 1 wide. The avenue runs along z in the middle of the city. The clouds reach up to about y = 0.
const float SIZE=%(size).1f;

vec4 plan(vec2 c){return texelFetch(tPlan,ivec2(mod(c+SIZE*.5,SIZE)),0);}
float ring(vec2 p){float d=length(p-uWave.xy),s=0.;for(int i=0;i<5;i++){float a=uKicks[i].x;if(a>3.)break;s+=uKicks[i].y*exp(-1.1*a-sq((d-uWave.z*a)/(.4+.9*a)));}return s;}

// ------------------------------------------------------------------------ sky
vec3 sky(vec3 rd){
  float up=max(rd.y,0.),s=max(dot(rd,uSun.xyz),0.);
  vec3 pure=uBlue,low=mix(pure,uHot.rgb,.72)*.92,mid=mix(pure,uHot.rgb,.30)*.62,high=mix(pure,uSecond.rgb,.12)*.42;
  vec3 c=mix(low,mid,smoothstep(0.,.24,up));c=mix(c,high,smoothstep(.12,.80,up));
  // thin clouds high above
  if(rd.y>.02){vec2 p=rd.xz/(rd.y+.10);float n=fog(vec3(p*vec2(.10,.26)+uTime.x*.002,.3)),m=fog(vec3(p*vec2(.33,.7),.7));
    c=mix(c,low*1.05,smoothstep(.48,.78,n+.25*(m-.5))*smoothstep(.02,.16,rd.y)*.55);}
  c=mix(c,uHot.rgb*1.9,.30*pow(s,6.)+.65*pow(s,30.));
  return c+uHot.rgb*(2.*pow(s,300.)+30.*smoothstep(.9992,.9997,s));}

// --------------------------------------------------------------------- towers
struct Hit{float t;vec3 n;vec2 cell;vec4 plan;float half_,top;int kind;};      // kind: 0 nothing, 1 a tower, 2 the largest tower
void block(vec3 ro,vec3 inv,vec2 c,float w,float h,vec4 d,vec2 cell,int kind,inout Hit o){
  vec3 a=(vec3(c.x-w,-2.,c.y-w)-ro)*inv,b=(vec3(c.x+w,h,c.y+w)-ro)*inv,lo=min(a,b),hi=max(a,b);
  float s=max(max(lo.x,lo.y),lo.z),e=min(min(hi.x,hi.y),hi.z);
  if(s<e&&s>1e-3&&s<o.t)o=Hit(s,-sign(inv)*step(lo.yzx,lo)*step(lo.zxy,lo),cell,d,w,h,kind);}
Hit towers(vec3 ro,vec3 rd,float most,int steps){
  Hit o=Hit(most,vec3(0.),vec2(0.),vec4(0.),0.,0.,0);
  rd=mix(rd,vec3(1e-5),lessThan(abs(rd),vec3(1e-5)));vec3 inv=1./rd;vec4 m=vec4(uMega.w,0.,0.,0.);
  block(ro,inv,uMega.xy,uMega.z,uMega.w*.62,m,uMega.xy,2,o);block(ro,inv,uMega.xy,uMega.z*.66,uMega.w*.86,m,uMega.xy,2,o);block(ro,inv,uMega.xy,uMega.z*.06,uMega.w*1.12,m,uMega.xy,2,o);
  vec2 g=ro.xz+.5,c=floor(g),s=sign(rd.xz),next=(c+max(s,0.)-g)*inv.xz,by=abs(inv.xz);float t=0.;
  for(int i=0;i<steps;i++){
    if(t>o.t)break;
    float to=min(next.x,next.y);vec4 d=plan(c);float y=min(ro.y+rd.y*t,ro.y+rd.y*to);
    if(y<d.x&&d.x>.01&&(abs(c.x-uMega.x)>uMega.z+.8||abs(c.y-uMega.y)>uMega.z+.8)){
      float w=.20+.16*d.w;
      block(ro,inv,c,w,d.x*(d.y<.35?1.:.62+.2*d.w),d,c,1,o);
      if(d.y>=.35)block(ro,inv,c,w*.72,d.x*(d.y<.7?1.:.88),d,c,1,o);
      if(d.y>=.7)block(ro,inv,c,w*.10,d.x*1.15,d,c,1,o);
    }
    if(rd.y>0.&&y>4.5||rd.y<0.&&y<-1.)break;
    t=to;if(next.x<next.y){next.x+=by.x;c.x+=s.x;}else{next.y+=by.y;c.y+=s.y;}
  }
  return o;}

// Light on something matt in front of this sky, between these clouds.
vec3 day(vec3 n){
  float sun=max(dot(n,uSun.xyz),0.),up=.5+.5*n.y;
  return uHot.rgb*sun*1.75+mix(mix(uBlue,uHot.rgb,.75)*.46,mix(uBlue,uHot.rgb,.45)*.40,up);}
vec3 glass(vec3 n,vec3 rd,vec3 tone){                               // it mirrors the sky and the clouds
  vec3 r=reflect(rd,n);vec3 m=mix(mix(uBlue,uHot.rgb,.7)*.7,sky(vec3(r.x,abs(r.y),r.z)),smoothstep(-.05,.05,r.y));
  return tone*.16+m*fresnel(abs(dot(rd,n)),.16)*mix(vec3(1.),tone*1.6,.5);}
vec3 front(Hit h,vec3 p,vec3 rd,float e){
  if(h.n.y>.5)return day(h.n)*.75;
  float u=abs(h.n.x)>.5?p.z-h.cell.y:p.x-h.cell.x,v=p.y,id=h.plan.w,slope=max(abs(dot(rd,h.n)),.06),lev=h.plan.z;
  float kind=fract(id*7.);vec2 size=kind<.4?vec2(9.,.075):kind<.7?vec2(.070,9.):vec2(.085,.085);      // ribbons, fins or a grid
  vec2 q=vec2(u,v)/size,f=abs(fract(q)-.5),foot=vec2(e/slope,e)/size,w=smoothstep(.34+foot*.5,.34-foot*.5,f);
  float part=kind<.4?mix(.68,w.y,1.-smoothstep(.3,.95,foot.y)):kind<.7?mix(.68,w.x,1.-smoothstep(.3,.95,foot.x)):mix(.46,w.x*w.y,1.-smoothstep(.3,.95,max(foot.x,foot.y)));
  part*=smoothstep(.0,.02,h.half_-abs(u)-.02);
  vec3 tone=pal(.10+.75*fract(id*5.));
  // its glass is full of light up to where the band is loud
  float to=h.plan.x*1.02-.06-1.1*(1.-lev),full=smoothstep(to+.05,to-.05,v);
  vec3 c=mix(day(h.n)*mix(vec3(.80),tone,.10),glass(h.n,rd,tone)+tone*full*(.25+1.9*lev),part);
  c+=uHot.rgb*uHat.x*2.*part*step(.965,h21(floor(vec2(u,v)/.085)+h.cell*7.+floor(uBeat.x*4.)))*smoothstep(12.,4.,e*400.);
  float y=h.top-v,b=e*.7+.014;c=mix(c,mix(tone,uHot.rgb,.25)*(.6+2.6*lev),exp(-sq(y/b))*min(1.,.014/b*1.4));
  return c;}
vec3 mega(Hit h,vec3 p,vec3 rd,float e){
  if(h.n.y>.5)return day(h.n)*.75;
  float u=abs(h.n.x)>.5?-(p.z-uMega.y)*h.n.x:(p.x-uMega.x)*h.n.z,v=p.y;
  if(h.half_<uMega.z*.2)return mix(day(h.n)*.7,uPaint*3.,uKick.x);
  vec3 wall=day(h.n)*.85;
  if(h.half_>uMega.z*.9){                               // the cover, as wide as the tower
    float w=uMega.z*.92,mid=uMega.w*.62-w-.07;vec2 q=vec2(u,v-mid)/w;float d=box(q,vec2(1.));
    if(d<0.)return coverLod(q*.5+.5,max(0.,log2(e/(2.*w)*float(textureSize(tCover,0).x))))*(1.05+1.3*uKick.x)+glass(h.n,rd,vec3(.5))*.06;
  }
  float n=h.half_>uMega.z*.9?22.:15.,x=(u/h.half_*.5+.5)*n,k=(floor(x)+.5)/n,a=abs(k*2.-1.),lev=pow(max(spec(.02+.8*a),0.),1.3);
  float foot=e*n/(2.*h.half_),line=mix(.6,smoothstep(.32+foot*.5,.32-foot*.5,abs(fract(x)-.5)),1.-smoothstep(.4,1.,foot));
  float y=h.half_>uMega.z*.9?v/(uMega.w*.62-uMega.z*1.86):(v-uMega.w*.62)/(uMega.w*.24);
  return mix(wall,glass(h.n,rd,pal(a))+pal(a)*2.2*smoothstep(lev+.03,lev-.03,y),line);}

// -------------------------------------------------------------- airship, balloons
vec3 lit(vec3 n,vec3 rd,vec3 paint,float shine){
  float wrap=sq(max(.5+.5*dot(n,uSun.xyz),0.));
  return paint*(day(n)+uHot.rgb*.25*wrap)+sky(reflect(rd,n))*fresnel(abs(dot(n,rd)),.04)*shine;}

float ship(vec3 ro,vec3 rd,float most,float px,out vec3 c){          // the distance to it, or -1
  vec3 q=ro-uShip[0].xyz,f=uShip[1].xyz,y=uShip[2].xyz,z=uShip[3].xyz;float L=uShip[0].w;
  vec3 o=vec3(dot(q,f),dot(q,y),dot(q,z))/L,d=vec3(dot(rd,f),dot(rd,y),dot(rd,z));c=vec3(0.);
  float best=-1.;vec3 n=vec3(0.),paint=vec3(1.);
  // the hull: a ball stretched to the front and back
  vec3 k=vec3(1.,4./uShip[1].w,4.);vec2 h=hitBall(o*k,normalize(d*k),vec3(0.),1.);float g=length(d*k);
  if(h.x>0.&&h.x/g*L<most){
    vec3 p=o+d*h.x/g;best=h.x/g*L;n=normalize(p*k*k);n=f*n.x+y*n.y+z*n.z;
        float e=px*best/L;p.y/=uShip[1].w;
    paint=vec3(.88);
    paint=mix(paint,uPaint*.85,smoothstep(e,-e,.76-abs(p.x))+smoothstep(e,-e,abs(p.y+.165)-.014));
    paint*=1.-.18*smoothstep(.004+e,.0,abs(fract(p.x*7.)-.5)/7.);
    c=lit(n,rd,paint,.5);
    // the title on a wall of lamps
    float hh=min(.27,1.16/max(uWords.x,.1));vec2 u=vec2(p.x*sign(p.z),(p.y-.02)*1.05);float t=letters(u/hh)*hh;
    float d=box(u,vec2(min(uWords.x*hh*.5+.05,.70),hh*.5+.012))-.02;
    c=mix(c,vec3(.006)+uPaint*.03,smoothstep(e,-e,d));
    c=mix(c,mix(uHot.rgb,uPaint,.10)*(1.5+2.*uKick.x),smoothstep(e*.6,-e*.6,t));
  }
  // the fins and the cabin
  for(int i=0;i<3;i++){
    vec3 m=i==0?vec3(-.86,0.,0.):i==1?vec3(-.86,0.,0.):vec3(.12,-.27,0.),b=i==0?vec3(.13,.27,.012):i==1?vec3(.13,.012,.27):vec3(.16,.035,.05);
    vec2 w=hitBox(o,d,m,b);float s=w.x*L;if(w.x>0.&&s<most&&(best<0.||s<best)){
      best=s;vec3 p=(o+d*w.x-m)/b,a=abs(p);n=step(a.yzx,a)*step(a.zxy,a)*sign(p);n=normalize(f*n.x+y*n.y+z*n.z+1e-4);
      c=lit(n,rd,i<2?uPaint*.85:vec3(.6),.5);if(i==2&&abs(p.y)<.5)c+=uHot.rgb*1.5*step(.3,fract(p.x*5.));}}
  return best;}

float teardrop(vec3 p,float R){                         // a balloon: a ball and a smaller one below, with a skin around both
  vec2 q=vec2(length(p.xz),p.y+1.25*R);float h=1.25*R,r1=.24*R,b=(r1-R)/h,a=sqrt(1.-b*b),k=dot(q,vec2(-b,a));
  return k<0.?length(q)-r1:k>a*h?length(q-vec2(0.,h))-R:dot(q,vec2(a,b))-r1;}
float balloon(vec4 b,int i,vec3 ro,vec3 rd,float most,float px,out vec3 c){
  c=vec3(0.);vec2 h=hitBall(ro,rd,b.xyz-vec3(0.,b.w*.45,0.),b.w*1.75);if(h.y<0.||h.x>most)return -1.;
  float s=max(h.x,0.),d=1.;for(int j=0;j<22;j++){d=teardrop(ro+rd*s-b.xyz,b.w);if(d<.002*b.w||s>h.y)break;s+=d;}
  vec3 p=ro+rd*s-b.xyz;float id=float(i);
  if(d<.02*b.w&&s<most){
    vec2 e=vec2(.01*b.w,0.);vec3 n=normalize(vec3(teardrop(p+e.xyy,b.w)-teardrop(p-e.xyy,b.w),teardrop(p+e.yxy,b.w)-teardrop(p-e.yxy,b.w),teardrop(p+e.yyx,b.w)-teardrop(p-e.yyx,b.w)));
    float a=atan(p.x,p.z)+uTime.x*.10+id*2.,y=p.y/b.w;vec3 paint;
    float g=a/TAU*12.,k=mod(floor(g),12.),seam=abs(fract(g)-.5);
    paint=mod(id,3.)<.5?coverLod(vec2(fract(a/PI),clamp((y+1.1)/2.1,0.,1.)),max(0.,log2(px*s/b.w*300.))):mod(k,2.)<.5?(mod(id,3.)<1.5?uPaint:uSecond.rgb):mod(id,3.)<1.5?vec3(.92):pal(.1);
    paint*=.75+.25*smoothstep(.5,.40,seam);
    c=lit(n,rd,paint*.9,.35)+paint*.10;
    c+=paint*uHot.rgb*uSun.w*step(.35,h21(vec2(id,uKick.w)))*4.*exp(-1.4*max(y+1.2,0.));          // the burner lights it from inside
    return s;}
  vec2 w=hitBox(ro,rd,b.xyz-vec3(0.,1.85*b.w,0.),vec3(.16,.11,.16)*b.w);
  if(w.x>0.&&w.x<most){c=pal(.3)*.25;return w.x;}
  return -1.;}

// ------------------------------------------------------- fireworks for the day: stars of coloured smoke
vec4 stars(vec3 ro,vec3 rd,float most,float px){        // light, and how much gets through
  vec3 c=vec3(0.),right=uCam1[1].xyz,up=uCam1[2].xyz;float left=1.;
  for(int i=0;i<6;i++){
    float a=uKicks[i].x,n=uKick.w-float(i);if(a>3.||n<0.)break;
    vec3 h=h13(n*1.7+uSeed.y*57.);float side=mod(n,2.)<1.?-1.:1.,R=(1.0+.7*h.z)*(1.-exp(-4.5*a))+.05*a;
    vec3 m=vec3(uMega.x+side*(1.5+1.9*h.x),3.0+1.5*h.y,uMega.y+2.*h.z-1.),q=m-ro;float s=dot(q,rd);if(s<.5||s>most)continue;
    q=ro+rd*s-m;vec2 u=vec2(dot(q,right),dot(q,up));float r=length(u);if(r>R*1.2)continue;
    u.y+=.10*a*a*sq(r/R);r=max(length(u),1e-3);
    float w=atan(u.y,u.x),x=r/R,thick=0.,lump=fog(vec3(u*.55+h.xy*7.,a*.05+h.z))-.5,e=px*s;
    for(int j=0;j<3;j++){                               // three rounds of arms
      float k=9.+4.*float(j),z=(w/TAU+.5)*k+float(j)*.4+h.x,id=floor(z);vec2 g=h22(vec2(mod(id,k),n*5.+float(j)));
      float far=.55+.22*float(j)+.25*g.x,off=abs((fract(z)-.5-.45*(g.y-.5))/k*TAU)*r;
      float wide=R*(.022+.075*smoothstep(0.,1.,x/far))*(1.+.35*a)*(1.+2.4*lump);
      off=length(vec2(off,max((x+lump*.10-far)*R+wide,0.)));thick=max(thick,smoothstep(wide+e,wide*.40,off));}
    thick=max(thick,smoothstep(.34,.12,x+lump*.35));
    vec3 tone=h.x<.4?uPaint:h.x<.7?uSecond.rgb:pal(.10+.5*h.y);tone=mix(tone,uHot.rgb,.55*smoothstep(.55,.0,x));
    float lit=.5+.5*dot(u/r,normalize(vec2(dot(uSun.xyz,right),dot(uSun.xyz,up))+1e-3));
    vec3 l=tone*(.62+.75*lit)*(1.+.8*lump)+mix(uHot.rgb,tone,.25)*10.*exp(-12.*a);
    float a1=thick*.96*smoothstep(3.,1.2,a);
    c+=left*a1*l;left*=1.-a1;}
  return vec4(c,left);}

// --------------------------------------------------------------------- clouds
float deep(vec3 p,float s){                             // how far below their surface
  float t=uTime.x,big=fog(vec3(p.xz*.040,.2+t*.0012)),h=-.62+1.35*smoothstep(.30,.80,big)*(.4+big);
  h+=.95*(fog4(vec3(p.xz*.115+vec2(t*.002,0.),p.y*.09+.4)).g-.40);
  h+=.42*(fog4(vec3(p.x*.31,p.y*.26-t*.006,p.z*.31)).g-.42);
  if(s<14.)h+=.17*(fog4(vec3(p.x*.83-t*.01,p.y*.75,p.z*.83)).g-.42)*smoothstep(14.,6.,s);
  return h-p.y;}
vec4 clouds(vec3 ro,vec3 rd,float most){                // light, and how much gets through
  const float TOP=1.25,LOW=-1.25;
  float s=ro.y>TOP?(rd.y<-1e-4?(TOP-ro.y)/rd.y:1e5):0.;if(s>most||s>90.)return vec4(0.,0.,0.,1.);
  float left=1.,f0=min(deep(ro+rd*s,s),0.);vec3 c=vec3(0.),L=uSun.xyz;
  float g=max(dot(rd,L),0.);
  vec3 warm=uHot.rgb*(1.32+1.1*pow(g,8.)),cool=mix(mix(uBlue,uSecond.rgb,.25),uHot.rgb,.25)*.42;
  for(int i=0;i<64;i++){
    float dt=max(max(.040,s*.030),-f0*.55);if(s>=most||s>90.)break;
    float s1=min(s+dt,most);vec3 p=ro+rd*s1;float rise=ring(p.xz)*smoothstep(.5,4.,s1),f1=deep(p,s1)+.38*rise;dt=s1-s;
    // how much cloud there is on this part of the way, exactly, so that no steps can be seen
    float m=f0>0.&&f1>0.?(f0+f1)*.5:f0<=0.&&f1<=0.?0.:.5*sq(max(f0,f1))/max(abs(f1-f0),1e-4);
    float a=exp(-m*dt*70./(1.+.10*s1));
    if(a<.999){
      float shade=max(deep(p+L*.16,s1+3.),0.)*1.1+max(deep(p+L*.55,s1+7.),0.)*.8,low=max(f1,0.);
      float T=exp(-shade*5.),open=exp(-low*3.)*smoothstep(-1.2,.7,p.y);
      vec3 l=warm*T+cool*(.55+.75*open);
      l+=uPaint*rise*1.9*(1.-.55*open);                                                         // the city below shines through
      l+=mix(uPaint,uHot.rgb,.6)*uSnare.x*1.6*smoothstep(.55,.8,fog(vec3(p.xz*.09,uSnare.w*.37)))*(1.-open);
      l=mix(l,sky(normalize(vec3(rd.x,.02,rd.z)))*.96,1.-exp(-s1*.030));
      c+=left*(1.-a)*l;left*=a;
    }
    if(left<.02||p.y<LOW&&rd.y<0.||p.y>TOP&&rd.y>0.)break;
    f0=f1;s=s1;
  }
  if(rd.y<-.02&&most>80.){c+=left*cool;left=0.;}
  return vec4(c,left);}

vec3 world(vec3 ro,vec3 rd,float t){
  float px=1.7*uCam1[3].w/uView.y;
  // leaning rays meet straight towers where straight rays would meet leaning ones
  vec3 o=ro-vec3(uLean.x*ro.y,0.,uLean.y*ro.y),d=rd-vec3(uLean.x*rd.y,0.,uLean.y*rd.y);
  Hit h=towers(o,d,80.,60);float s=h.t;vec3 p=o+d*s,c=vec3(0.),k;
  bool hit=h.kind>0;
  if(h.kind==1)c=front(h,p,rd,px*s);else if(h.kind==2)c=mega(h,p,rd,px*s);
  float b=ship(ro,rd,s,px,k);if(b>0.){s=b;c=k;hit=true;}
  for(int i=0;i<%(balloons)d;i++){if(uBall[i].w<.01)continue;b=balloon(uBall[i],i,ro,rd,s,px,k);if(b>0.){s=b;c=k;hit=true;}}
  // far things fade into the bright air
  vec3 air=sky(normalize(vec3(rd.x,max(rd.y,.015),rd.z)));
  c=hit?mix(c,air*.96,1.-exp(-s*.030)):sky(vec3(rd.x,max(rd.y,.0),rd.z));
  vec4 m=clouds(ro,rd,s);
  c=c*m.w+m.rgb;
  if(uStars>.5){m=stars(ro,rd,s,px);c=c*m.w+m.rgb;}
  return c;
}
""" % dict(size=SIZE, balloons=BALLOONS)


def sky_and_paint(colours):
    """Of the cover's colours the one that makes the best sky, and one that stands out against it."""
    def fit(c):
        hue, most, least = 0.0, float(max(c)), float(min(c))
        if most - least > 1e-6:
            r, g, b = ((v - least) / (most - least) for v in c)
            hue = (g - b) % 6 if r == 1 else b - r + 2 if g == 1 else r - g + 4
        return float(np.interp(hue, (0, 0.6, 1.1, 1.8, 2.6, 2.9, 3.3, 4.2, 5.2, 5.7, 6),
                               (.45, .5, .3, .05, .2, .85, 1, 1, .8, .6, .45)))
    sky = max((colours.accent, colours.tint, colours.second),
              key=lambda c: fit(c) + (0.15 if c is colours.accent else 0))
    return sky, colours.tint if sky is not colours.tint else colours.accent


class City(World):
    name = "city"
    suits = dict(bright=0.8, vocal=0.6, four=0.3, calm=0.5, dark=-0.5)
    sort = "place"
    daylight = True
    shots = 4
    bars = 1
    orders = (("dawn", "ship", "skim", "above"), ("ship", "dawn", "above", "skim"), ("ship", "skim", "dawn", "above"))
    film = Film(exposure=1.0, glow=0.10, spread=0.60, streak=0.04, vignette=0.2, vivid=1.5, contrast=0.6)
    MEGA = 0.0, -14.0, 0.85, 4.4        # the largest tower: x, z, half its width, its height

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)
        self.planner = stage.gpu.quad(glsl.FULL_VS, PLAN)
        self.plan, self.to_plan = stage.gpu.target((SIZE, SIZE), "f4")
        self.fleet = {}                     # the balloons of every shot so far

    def begin(self, s):
        self.fleet = {}

    def camera(self, s):
        place, q = self.position(s), s.shot_t
        side = 1 if s.seed[3] < 0.5 else -1
        z = self.MEGA[1]
        if place == "dawn":
            return Camera(at=(side * (-2.6 + 0.25 * q), 1.75 - 0.08 * q, z + 7.0 - 0.7 * q),
                          to=(side * -0.80, 2.0, z), fov=60, roll=side * 0.03)
        if place == "ship":
            return Camera(at=(side * (-3.4 + 0.2 * q), 1.9 + 0.1 * q, z + 7.5), to=(side * -1.2, 2.45, z + 3), fov=58,
                          roll=side * -0.05)
        if place == "skim":         # low above the clouds, towards the sun
            return Camera(at=(side * 0.35 * math.cos(1.1 * q), 0.86 + 0.05 * math.sin(2 * q), z - 13 + 3.8 * q),
                          to=(0, 1.35, z), fov=84, roll=0.12 * side * math.sin(1.1 * q + 0.6))
        return Camera(at=(side * 2.2, 7.0 - 0.5 * q, z + 4.4), to=(side * 0.5, 0, z + 0.7), fov=66,
                      roll=0.25 * q * side)

    def ship(self, s):
        """Its middle and the way it flies."""
        side = 1 if s.seed[3] < 0.5 else -1
        x, y, z = (-2.2, 2.36, 5.1) if self.position(s) == "ship" else (-2.35, 2.56, 3.0)
        ahead = np.array([side * 1.0, 0.0, 0.22])
        return np.array([side * (x + 0.15 * s.shot_t), y, self.MEGA[1] + z]), ahead / np.linalg.norm(ahead)

    def balloons(self, s):
        """Their middles and sizes. Those that would hide the title or the cover during this shot stay at home."""
        side = 1 if s.seed[3] < 0.5 else -1
        rnd = np.random.default_rng(int(s.seed[0] * 1e6))
        views, out = [], []
        for t in (0.0, 1.9):
            then = replace(s, shot_t=t)
            eye, (middle, ahead) = np.array(self.camera(then).at), self.ship(then)
            for to in (middle - ahead, middle, middle + ahead, (self.MEGA[0], 0.44 * self.MEGA[3], self.MEGA[1])):
                views.append((eye, np.array(to) - eye))
        for i in range(BALLOONS):
            a, b, c, d = rnd.random(4)
            size = 0.20 + 0.16 * c
            at = np.array([side * (-0.9 + (i % 2 * 2 - 1) * (1.0 + 2.4 * a)), 0.9 + 1.5 * b,
                           self.MEGA[1] + 1.5 + 6 * i / BALLOONS + d])
            for eye, way in views:
                part = clamp((at - eye) @ way / (way @ way))
                if np.linalg.norm(eye + part * way - at) < 1.7 * size + 0.25 * part or np.linalg.norm(at - eye) < 1.6:
                    size = 0.0
            out.append((*map(float, at), size))
        return out

    def draw(self, s):
        stage, place = self.stage, self.position(s)
        first = self.camera(replace(s, shot_t=0.0)).at
        stage.draw(self.planner, self.to_plan, uFree=(float(first[0]), float(first[2]), *self.MEGA[:2]))
        self.plan.use(6)
        sky, paint = sky_and_paint(s.colours)
        beat, drums = s.beats % 1, clamp(4 * s.kick_slow)
        (at, ahead), up = self.ship(s), np.array([0.0, 1.0, 0.0])
        at = at + up * 0.13 * math.sin(math.pi * beat)      # it hops, lands on the beat, and is flat for a moment
        flat = 1 - 0.16 * math.exp(-9 * beat) * drums
        ship = (*at, 1.42), (*ahead, flat), (*up, 0), (*np.cross(ahead, up), 0)
        if s.shot not in self.fleet:
            self.fleet[s.shot] = self.balloons(s)
        # Half of them lands off the beat
        balls = [(x, y + 0.16 * abs(math.sin(math.pi * (s.beats + 0.5 * (i % 2)))), z, size)
                 for i, (x, y, z, size) in enumerate(self.fleet[s.shot])]
        sun = np.array([-0.60 if s.seed[3] < 0.5 else 0.60, 0.46, 0.80])
        sun = sun / np.linalg.norm(sun)
        eye = stage.camera.at
        wave = (eye[0], eye[2], 9, 0) if place == "skim" else (*self.MEGA[:2], 7, 0)
        stage.draw(self.shader, uMega=self.MEGA, uShip=[[float(v) for v in row] for row in ship], uBall=balls,
                   uSun=(*map(float, sun), float(s.kick_slow)), uWave=[float(v) for v in wave],
                   uLean=(0.075 * math.tanh(2.5 * math.cos(math.pi * s.beats)) * drums, 0.0),
                   uStars=float(place != "above"), uBlue=tuple(map(float, sky)), uPaint=tuple(map(float, paint)))
