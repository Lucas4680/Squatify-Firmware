"""A cathedral at night, flooded and full of haze. The round window at its end is
the ring of the normal screen: the cover as stained glass in the middle, and
around it petals that are the bands of the spectrum. The title is cut into the
wall below it.

A lamp behind that wall shines through all the glass, so the window is also the
light of the whole room: its picture falls through the haze, onto the columns
and into the water. Every kick makes the lamp flare up, turns the petals by one
and sends light along the arches, from the window towards us.
"""

import math

from ...motion import clamp, mix, smooth
from .. import glsl
from .base import Camera, Film, World

# The end wall as a picture, 20 wide and 32 high: the light that comes through it, and how far each point is from
# the edge of the stone (minus: glass).
PANE = glsl.HEAD + """
in vec2 v;out vec4 o;
uniform float uTurn,uTurn2,uN;
const vec2 ROSE=vec2(0.,19.);const float RR=8.6,DISC=.43;       // the round window: middle, radius, and what part of it the cover is
// An opening with a pointed top, minus inside. w: half its width, y0: where the curve begins, c: how pointed.
float arch(vec2 p,float w,float y0,float c){p.x=abs(p.x);return p.y<y0?p.x-w:length(vec2(p.x+c,p.y-y0))-w-c;}
// Pieces of glass between strips of lead. Returns the middle of the piece, how far the lead is, and a number of its own.
vec4 pieces(vec2 q,float loose){
  vec2 i=floor(q),f=q-i,mine=vec2(0.),at=vec2(0.);float d=9.,lead=9.;
  for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){vec2 e=vec2(x,y),c=e+.5+loose*(h22(i+e+9.)-.5)-f;float s=dot(c,c);if(s<d){d=s;at=c;mine=i+e;}}
  for(int y=-2;y<=2;y++)for(int x=-2;x<=2;x++){vec2 e=vec2(x,y),c=e+.5+loose*(h22(i+e+9.)-.5)-f,n=c-at;
    if(dot(n,n)>1e-4)lead=min(lead,dot(.5*(at+c),normalize(n)));}
  return vec4(q+at,lead,h21(mine+3.));
}
float on(float d){return smoothstep(.0025,-.0025,d);}
float note(float n){int i=int(mod(n,12.));return uChord[i/4][i%4];}
// The spectrum around the ring: bass at the bottom, treble at the top, the same on both sides.
float level(float a){float x=1.-abs(mod(a+PI,TAU)-PI)/PI;return min(1.15,pow(max(spec(.02+.80*x*x),0.),.8)*(.95+.5*x)+.30*uKick.x);}
void main(){
  vec2 u=v*vec2(20.,32.)-vec2(10.,0.),p=(u-ROSE)/RR;
  float r=length(p),an=atan(p.x,p.y),wave=waves(r-.40,1.15,.075,2.2);
  vec3 c=vec3(0.);float g=1.;                    // g: distance to the glass, in radii of the window
  // the cover
  float d=r-DISC;g=min(g,d);
  if(d<.02){
    vec4 m=pieces(p*13.,.8);vec2 k=p/DISC*.5+.5,l=m.xy/13./DISC*.5+.5;
    c+=(mix(coverLod(k,.8),coverLod(l,4.),.45)*(.78+.44*m.w)*(1.1+.7*uKick.x+1.6*uSnare.x*step(.8,fract(m.w*7.+uSnare.w*.37)))
       +.012*uTint.rgb)*mix(.25,1.,smoothstep(.02,.07,m.z))*on(d);}
  // the ring: a gap that is nothing but light
  d=abs(r-DISC-.032)-.010-.005*uKick.x;g=min(g,d);c+=uHot.rgb*(2.2+6.*uKick.x)*on(d);
  // petals. How far they are lit is the spectrum
  float part=TAU/uN,k=floor((an-uTurn)/part+.5),a=(an-uTurn)-k*part,lev=level(k*part+uTurn);
  vec2 q=r*vec2(sin(a),cos(a));
  float t=tan(part*.5),y0=.60,w0=y0*t-.014,w=max(q.y*t-.014,.01);
  d=max(arch(vec2(q.x*w0/w,q.y),w0,y0,.04),DISC+.066-q.y);
  d=max(d,.024-length(vec2(abs(q.x)-w0,q.y-y0-.012)));                       // the two teeth in the tip
  g=min(g,d);
  float x=(r-DISC-.066)/.47,fill=smoothstep(lev+.10,lev-.10,x);
  vec4 m=pieces(vec2(a/part*3.+k*3.,r*19.),.55);float strip=mix(.15,1.,smoothstep(.02,.09,m.z));
  vec3 glass=mix(pal(.35+.65*x)*.20,mix(pal(.05+.85*x),uHot.rgb,.4*(1.-smoothstep(0.,.25,x)))*(1.+2.*lev),fill);
  c+=(glass*(1.+1.8*wave)+pal(.3)*wave*.5)*(.60+.8*m.w)*strip*on(d);
  // twice as many arches outside, which know the notes
  float half_=part*.5;k=floor((an-uTurn2)/half_+.5);a=(an-uTurn2)-k*half_;
  q=r*vec2(sin(a),cos(a));t=tan(half_*.5);w0=.875*t-.012;w=max(q.y*t-.012,.01);
  d=max(arch(vec2(q.x*w0/w,q.y),w0,.875,.03),.775-q.y);g=min(g,d);
  m=pieces(vec2(a/half_*2.+k*2.,r*22.),.5);
  c+=mix(uAccent.rgb,pal(.9),mod(k,2.))*(.16+1.7*sq(note(k))+1.5*smoothstep(.78,1.05,level(k*half_+uTurn2)))
     *(.6+.8*m.w)*mix(.2,1.,smoothstep(.02,.09,m.z))*(1.+2.5*wave)*on(d);
  // little round ones between the tips of the petals, for the hats
  k=floor((an-uTurn)/part);a=(an-uTurn)-(k+.5)*part;q=r*vec2(sin(a),cos(a))-vec2(0.,.728);
  d=length(q)-.021;g=min(g,d);c+=uHot.rgb*(.25+3.*uHat.x*step(.4,h11(k+floor(uBeat.x*4.))))*on(d);
  // the thin outer ring
  d=max(abs(r-.968)-.009,.004-abs(mod(an+uTurn+half_*.5,half_)-half_*.5)*r);g=min(g,d);
  c+=pal(.40)*(.6+1.6*uBass.x)*on(d);
  g*=RR;
  // the title
  float h=min(5.4,13.4/max(uWords.x,.1)),e=letters((u-vec2(0.,5.3))/h)*h;g=min(g,e);
  m=pieces(u*1.7,.8);
  c+=mix(pal(.15+.75*smoothstep(8.,2.6,u.y)),uHot.rgb,.30+.35*uKick.x)*(2.4+3.6*uKick.x)*(.65+.7*m.w)
     *mix(.3,1.,smoothstep(.02,.06,m.z))*smoothstep(.02,-.02,e);
  // nothing reaches the edge
  vec2 b=smoothstep(vec2(0.),vec2(.01),v)*smoothstep(vec2(0.),vec2(.01),1.-v);
  o=vec4(c*b.x*b.y,g);
}
"""

CODE = """
layout(binding=6) uniform sampler2D tPane;
uniform vec3 uLamp;             // the lamp behind the end wall
uniform vec4 uPerson;           // where somebody stands, w: arms raised
uniform float uSide;            // where the lightning comes from, -1 or 1
uniform float uRow;             // 0: the arches light up one after the other, 1: every second one at once
uniform float uHaze,uFront,uGlare;
// Metres. The nave runs along z, the end wall is at 0, a column stands every B metres.
const float B=8.,W=8.,H=21.,RUN=62.;            // RUN: how fast the light of a kick runs from arch to arch
const vec2 ROSE=vec2(0.,19.);

float arch(vec2 p,float w,float y0,float c){p.x=abs(p.x);return p.y<y0?p.x-w:length(vec2(p.x+c,p.y-y0))-w-c;}
float between(float z,float y){return arch(vec2(mod(z,B)-B*.5,y),2.95,8.6,1.8);}        // the opening between two columns
float highWindow(float z,float y){return max(arch(vec2(abs(mod(z,B)-B*.5)-1.25,y),.95,24.2,1.1),18.2-y);}
float vault(float x,float y){return y<H?W-.55-x:7.45+4.-length(vec2(x+4.,y-H));}        // room to the wall and the long vault
vec4 pane(vec2 p,float l){return textureLod(tPane,vec2(p.x/20.+.5,p.y/32.),l);}
vec2 came(vec3 p){return mix(uLamp.xy,p.xy,-uLamp.z/(p.z-uLamp.z));}                    // where the light at p came through the wall

float map(vec3 p){
  float x=abs(p.x),y=p.y,zc=mod(p.z+B*.5,B)-B*.5,zb=mod(p.z,B)-B*.5;       // from the nearest column, from the middle between two
  // the wall above the columns, open between them
  float d=max(abs(x-W)-.55,-between(p.z,y));
  // small arches above, only as deep as a hand
  d=max(d,-max(max(arch(vec2(mod(zb,1.45)-.725,y),.46,15.2,.35),14.0-y),x-W+.18));
  if(y>17.)d=1e3;
  // columns: a thick one with eight thin ones around it
  vec2 q=vec2(x-W,zc),f=abs(q);float r=length(q);if(f.y>f.x)f=f.yx;
  float c=min(r-.72,min(length(f-vec2(.80,0.))-.24,length(f-vec2(.57,.57))-.20));
  c=min(c,max(r-1.28,y-.55));c=min(c,length(vec2(r-1.0,y-.62))-.14);
  c=min(c,length(vec2(r-1.02,y-8.5))-.17);
  d=min(d,max(c,y-13.));
  // the vault: two pointed tunnels that cross
  float vx=vault(x,y),vz=y<25.?3.75-abs(zb):3.75+3.6-length(vec2(abs(zb)+3.6,y-25.));
  if(y>16.)d=min(d,min(max(vx,vz),W+.45-x));
  // ribs, and the thin columns on the wall that carry them
  d=min(d,length(vec2(vx,zc))-.34);
  if(y>H-2.)d=min(d,length(vec2(max(vx,vz),(vx-vz)*.6))-.2);
  // the aisles
  if(x>W-.55&&y<16.)d=min(d,min(13.4-y,15.-x));
  // the end wall, with its openings
  if(p.z<3.){float g=p.z<1.2?pane(p.xy,0.).w:1.;vec2 e=vec2(-g,p.z-.6);d=min(d,min(min(max(e.x,e.y),0.)+length(max(e,0.)),p.z+.15));}
  else d=min(d,p.z-1.5);
  return d;
}
vec3 normal(vec3 p,float e){vec3 n=vec3(0.);
  for(int i=0;i<4;i++){vec3 k=.5773*(2.*vec3(((i+3)>>1)&1,(i>>1)&1,i&1)-1.);n+=k*map(p+k*e);}
  return normalize(n+1e-6);}

// How strong the lamp is, at the distance d from the wall. late: how long ago the ray was there.
float burst(float d,float late){float s=0.;
  for(int i=0;i<3;i++){float a=uKicks[i].x-late-d/260.;if(a>0.&&a<2.)s+=uKicks[i].y*(1.-exp(-a/.008))*exp(-6.5*a);}
  return s;}
// Every kick lights the big arches: the light shoots up the columns and meets in the point above.
// Between the kicks they glow with the bass and where the melody is. k: number of the arch, y: height.
vec3 pulse(float k,float y,float late){
  vec3 s=uTint.rgb*((.05+.13*uBass.x)*(.5+.5*sin(k*.8-uTime.x*1.6))+.12*uMore.z*exp(-sq((k*.12-uMore.y)*4.)));
  for(int i=0;i<4;i++){
    float a=uKicks[i].x-late,n=uKick.w-float(i);if(a>2.)break;
    float on=uRow<.5?1.:step(.5,mod(k+n,2.));a-=uRow<.5?(k*B-4.)/RUN:0.;if(a<0.)continue;
    vec3 c=mod(n,16.)<8.?mix(uTint.rgb,pal(.2),mod(n,2.)):mix(uSecond.rgb,uAccent.rgb,step(3.5,mod(n,4.)));   // the colour changes, too
    s+=c*uKicks[i].y*on*smoothstep(0.,6.,a*230.-y)*exp(-5.*a);}
  return s;}
// What the nearest arch gives off around it.
vec3 rings(vec3 p,float late){
  float k=floor(p.z/B+.5),zc=p.z-k*B,v=vault(abs(p.x),p.y)-.35;
  return k<.5?vec3(0.):pulse(k,p.y,late)*2.6/(.35+v*v+zc*zc*1.5);}

// The light of the lamp that arrives at p, through the glass. blur: 0 sharp.
vec3 through(vec3 p,float blur,float late){
  if(p.z<0.)return vec3(0.);
  vec2 q=came(p);vec3 c=pane(q,blur).rgb;
  // in the aisles: only what gets through between the columns
  if(abs(p.x)>W-.5){float s=sign(p.x),a=(s*W-q.x)/(p.x-q.x+1e-4);c*=smoothstep(.35,-.35,between(a*p.z,mix(q.y,p.y,a)));}
  return c*(.38+.25*uMood.x*(1.-uKick.y)+2.2*burst(p.z,late))*34./(p.z-uLamp.z);
}
// Lightning outside: how much of it gets to p through the windows high up.
const vec3 BOLT=normalize(vec3(1.,1.05,.12));
float strike(vec3 p,float soft){
  float up=(W-uSide*p.x)/BOLT.x;
  return up>0.?smoothstep(soft,-soft,highWindow(p.z+BOLT.z*up,p.y+BOLT.y*up)):0.;}

// The glass of these windows. Each has a note of its own, and the melody wanders through them.
vec3 highGlass(vec3 p){
  float bay=floor(p.z/B),z=abs(mod(p.z,B)-B*.5)-1.25,y=p.y-18.2;
  int n=int(mod(bay*5.+(p.x>0.?0.:3.),12.));float note=uChord[n/4][n%4],lead=exp(-sq((bay/9.-uMore.y)*4.))*uMore.z;
  vec2 q=vec2(z*.9+y*.55,z*.9-y*.55),m=vec2(z,mod(y,1.9)-.95);
  float strips=min(abs(fract(q.x)-.5),abs(fract(q.y)-.5)),disc=length(m)-.50-.10*abs(cos(2.*atan(m.y,m.x+1e-5)));
  float piece=h21(floor(q+.5)+bay);
  vec3 c=mix(pal(clamp(.10+.5*fract(bay*.38)+.35*piece,0.,1.)),pal(.02),smoothstep(.01,-.01,disc)*.8);
  c=mix(c,uAccent.rgb,.7*smoothstep(-.18,-.22,length(m)-.46));
  c*=(.35+.65*smoothstep(.02,.07,strips))*smoothstep(.02,.05,abs(disc))*(.6+.7*piece);
  return smoothstep(.02,-.05,highWindow(p.z,p.y))*c*(.12+1.8*note*note+3.*lead);
}

// Somebody standing in the water, seen from behind. arms: 0 down, 1 raised.
float person(vec2 p,float arms){
  p.x=abs(p.x);
  float d=length(p-vec2(0.,clamp(p.y,0.,1.33)))-mix(.27,.185,smoothstep(0.,1.3,p.y));
  d=smin(d,length(p-vec2(0.,1.66))-.118,.10);
  float a=mix(-1.25,1.05,arms);vec2 s=vec2(.15,1.36),e=s+.30*vec2(cos(a),sin(a)),h=e+.30*vec2(cos(a+.35*arms),sin(a+.35*arms));
  vec2 q=p-s,k=e-s;float c=length(q-k*clamp(dot(q,k)/.09,0.,1.))-.055;q=p-e;k=h-e;c=min(c,length(q-k*clamp(dot(q,k)/.09,0.,1.))-.045);
  return smin(d,c,.05);}

vec3 world(vec3 ro,vec3 rd,float t){
  float late=uTime.x-t,px=1.6*uCam1[3].w/uView.y;                    // px: size of a pixel at distance 1
  vec3 c=vec3(0.),see=vec3(1.),bolt=mix(uAccent.rgb,vec3(1.),.25)*(uSnare.x*uSnare.x*3.2);
  for(int part=0;part<2;part++){                                    // the ray, and its reflection in the water
    // Most of the nave is empty: jump to where the ray leaves that.
    float s=0.,down=rd.y<-1e-4?-ro.y/rd.y:1e3,far=min(down,150.);
    vec3 lo=vec3(-W+1.7,-1.,1.),hi=vec3(W-1.7,H-1.,400.);
    if(all(greaterThan(ro,lo))&&all(lessThan(ro,hi))){vec3 k=max((lo-ro)/rd,(hi-ro)/rd);s=min(k.x,min(k.y,k.z));}
    bool hit=false;
    for(int i=0;i<70;i++){if(s>far)break;float d=map(ro+rd*s);if(d<.0012*s+.003){hit=true;break;}s+=d*.93;}
    s=min(s,far);
    vec3 p=ro+rd*s,n=vec3(0.,1.,0.);
    bool water=!hit&&down<=far+.01;

    // the haze on the way there
    int N=part==0?26:12;
    float phase=.18+1.9*pow(max(dot(rd,normalize(uLamp-ro)),0.),5.),j=rnd();
    vec3 air=vec3(0.);
    for(int i=0;i<N;i++){
      float a=(float(i)+j)/float(N),z=s*a*a,w=2.*a*s/float(N);
      vec3 q=ro+rd*z;
      float dens=fog(q*vec3(.035,.05,.035)+vec3(0.,-t*.012,t*.02));dens=.10+4.5*dens*dens*dens;
      air+=(through(q,3.7,late)*phase*1.6+rings(q,late)*.3+bolt*2.*strike(q,.3))*dens*w*exp(-z*.008);
    }
    c+=see*air*.009*uHaze;
    // Each kick is a front of light in the haze: the picture of the window, flying towards us and growing.
    for(int i=0;i<3;i++){
      float a=uKicks[i].x-late,z=(3.+a*RUN-ro.z)/rd.z;
      if(a<1.5&&z>0.&&z<s){vec3 q=ro+rd*z,g=pane(came(q),1.5).rgb;
        c+=see*g*sqrt(luma(g))*step(abs(q.x),W-.6)*uKicks[i].y*exp(-2.2*a-z*.01)*(.1+2.*sq(fog(q*.07)))*uFront;}
    }
    // lines of light along the big arches, and their glow
    if(abs(rd.z)>.2)for(int i=0;i<11;i++){
      float k=rd.z<0.?ceil(ro.z/B)-1.-float(i):floor(ro.z/B)+1.+float(i),z=(k*B-ro.z)/rd.z;
      if(z>s+.7||k<.5)break;
      vec2 q=ro.xy+rd.xy*z;if(abs(q.x)>W+1.)continue;
      float v=abs(vault(abs(q.x),q.y)-.36),e=sqrt(.0036+sq(px*z));vec3 l=pulse(k,q.y,late);
      c+=see*exp(-z*.008)*((uHot.rgb*.12+(l+luma(l)*uHot.rgb)*6.)*.06/e*exp(-sq(v/e))+l*.055/(.06+v*v)*smoothstep(.5,7.,z));
    }
    // candles on the water and at the feet of the columns
    if(abs(rd.z)>.1)for(int i=0;i<16;i++){
      float k=rd.z<0.?ceil(ro.z/2.7)-1.-float(i):floor(ro.z/2.7)+1.+float(i),z=(k*2.7-ro.z)/rd.z;
      if(z>s||k<1.)break;
      vec2 q=ro.xy+rd.xy*z;vec3 h=h23(vec2(k,step(0.,q.x)+7.));
      q=vec2(abs(q.x),q.y)-vec2(4.6+2.*h.x,.20+.03*sin(t*1.3+h.y*9.));q.x+=.18*sin(t*9.+h.z*40.)*max(q.y,0.);
      float e=.05+.6*px*z,f=length(q*vec2(1.,q.y>0.?.42:1.));
      c+=see*exp(-z*.008)*mix(pal(0.),uHot.rgb,.4)*(.75+.35*sin(t*13.+h.z*60.)+1.2*uHat.x)*(7.*sq(.05/e)*exp(-sq(f/e))+.012/(.02+dot(q,q)));
    }
    // dust, near the camera
    if(part==0)for(int i=0;i<8;i++){
      float gap=2.2,z0=(floor(ro.z/gap)-float(i))*gap,z=(z0-ro.z)/rd.z;
      if(z<.4||z>s)continue;
      vec3 q=ro+rd*z;vec2 u=q.xy/1.1+vec2(.25*sin(t*.31+z0),-t*.11)+h12(z0)*9.,k=floor(u);vec3 h=h23(k+z0*1.7);if(h.x+h.y>1.1)continue;
      float R=.004+.009*h.z*h.z,e=sqrt(R*R+sq(px*z)+sq(.016*abs(1.-z/18.))),d=length((fract(u)-.25-.5*h.xy)*1.1)/e;
      if(d<1.6)c+=see*through(q,3.,late)*phase*smoothstep(1.6,.8,d)*sq(R/e)*(14.+60.*uHat.x*step(.6,h.x));
    }
    see*=exp(-s*.008*uHaze);
    // somebody is there
    float zp=(uPerson.z-ro.z)/rd.z;
    if(zp>0.&&zp<s){vec2 q=(ro+rd*zp).xy-uPerson.xy;float d=abs(q.x)<1.2&&q.y<2.6?person(q,uPerson.w):1.,e=.004+px*zp*.6;
      if(d<e){vec3 a=vec3(uPerson.xy+q,uPerson.z),l=through(a,3.,late)+rings(a,late)*.5;
        c+=see*l*.9*smoothstep(-.05,0.,d)*smoothstep(e,-e,d);see*=1.-smoothstep(e,-e,d);if(see.r<.01)break;}}
    if(!hit&&!water)break;

    if(water){
      // ripples from the kicks, and small ones that are always there
      vec2 from=p.xz-vec2(0.,14.);float R=length(from),e=.12;
      vec2 g=from/max(R,.1)*(waves(R-e,14.,.9,1.3)-waves(R+e,14.,.9,1.3))*.41;
      vec3 w=vec3(p.xz*.09,t*.05);const vec3 X=vec3(.02,0.,0.),Y=vec3(0.,.02,0.);
      g+=vec2(fog(w+X)-fog(w-X),fog(w+Y)-fog(w-Y))*(.05+.16*uBass.x);
      n=normalize(vec3(-g.x,1.,-g.y));
      float F=.30+.70*pow(1.-clamp(-dot(rd,n),0.,1.),3.);
      // the floor below
      vec2 k=abs(fract(p.xz/2.)-.5);float tile=smoothstep(.49,.47,max(k.x,k.y))*(.6+.5*h21(floor(p.xz/2.)));
      c+=see*(1.-F)*.10*tile*(through(p,3.2,late)+rings(p,late)*.4);
      see*=F;
      ro=p+vec3(0.,.02,0.);rd=reflect(rd,n);rd.y=abs(rd.y)+1e-4;rd=normalize(rd);
      continue;
    }
    if(p.z<.05){                // the glass itself, brightest where the lamp is
      c+=see*pane(p.xy,0.).rgb*(.8+uGlare*pow(max(dot(rd,normalize(uLamp-p)),0.),24.))*(.7+.9*uKick.x);
      break;
    }
    // stone
    n=normal(p,.01+.0006*s);
    float ao=clamp(map(p+n*.5)/.5,0.,1.)*.6+.4*clamp(map(p+n*1.6)/1.6,0.,1.);
    vec3 stone=mix(vec3(.42),uTint.rgb*.42,.15)*(.75+.5*fog(p*.21)*(.6+.8*fog4(p*.6).b));
    vec3 L=normalize(uLamp-p),l=through(p+n*.05,4.4,late);
    vec3 lit=l*(stone*max(dot(n,L),0.)+.6*pow(max(dot(reflect(rd,n),L),0.),22.)*smoothstep(15.,12.,p.y));
    // what the glowing haze, the arches and the lightning give
    lit+=stone*ao*(pane(ROSE,8.5).rgb*(.05+.10*uKick.y)*(.5+.5*n.z)*30./(30.+p.z)+uDeep.rgb*.25);
    lit+=stone*rings(p+n*.3,late)*(.4+.6*ao)*2.;
    lit+=stone*bolt*(4.*strike(p,.4)*max(dot(n,BOLT*vec3(uSide,1.,1.)),0.)+.05*ao);
    // the lines of light again, for looks across the nave
    float zc=mod(p.z+B*.5,B)-B*.5;
    if(abs(rd.z)<=.2&&abs(zc)<.07&&abs(p.x)<W-.5&&p.z>4.){vec3 a=pulse(floor(p.z/B+.5),p.y,late);lit+=uHot.rgb*.1+(a+luma(a)*uHot.rgb)*5.;}
    if(abs(p.x)>W+.3&&p.y>17.){vec3 g=highGlass(p);lit+=g*2.2+bolt*2.*g/(luma(g)+.05);}
    c+=see*lit;
    break;
  }
  return c;
}
"""

ORDERS = (("near", "mirror", "up", "flight", "aisle", "above", "back"),
          ("above", "near", "flight", "up", "mirror", "aisle", "back"),
          ("flight", "up", "near", "mirror", "back", "aisle", "above"))


def lens(half):
    """The angle of a lens that sees so much above and below the middle, at the distance 1."""
    return 2 * math.degrees(math.atan(half))


class Cathedral(World):
    name = "cathedral"
    suits = dict(four=0.6, bright=0.9, dark=0.5, vocal=0.6, calm=0.6)
    sort = "place"
    shots = 7
    film = Film(exposure=1.0, glow=0.20, spread=0.66, streak=0.10, vignette=0.5, vivid=1.2, contrast=0.55)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)
        self.window = stage.gpu.quad(glsl.FULL_VS, PANE)
        self.pane, self.to_pane = stage.gpu.target((800, 1280), "f2", mips=True)
        self.first, self.order = 0, ORDERS[0]

    def begin(self, s):
        self.first = s.shot
        self.order = ORDERS[int(s.seed[1] * len(ORDERS)) % len(ORDERS)]

    def place(self, s):
        return self.order[(s.shot - self.first) % len(self.order)]

    def camera(self, s):
        q, b = s.shot_t, clamp(s.shot_beats / 4)
        push = 1 - math.exp(-0.30 * q)
        side = 1 if s.seed[3] < 0.5 else -1
        place = self.place(s)
        # Three of them fly down the nave. Their lens changes on the way, so that the window stays about as large.
        if place == "mirror":           # just above the water: every arch and its mirror image are one ring of light
            z = 24 + 64 * (1 - b)
            part = mix(0.22, 0.31, b * b)                       # how much of the picture the window fills
            return Camera(at=(0.3 * math.sin(0.5 * q), 1.3, z), to=(0, 2.2, 0),
                          fov=lens(8.6 / (z * part)) - 3 * s.kick)
        if place == "flight":           # the same, looking up at the window
            z = 24 + 60 * (1 - b)
            return Camera(at=(0.5 * math.sin(0.5 * q), 2.2 + 0.2 * q, z), to=(0, 14.0, 0),
                          fov=lens(8.6 / (z * mix(0.40, 0.60, b))) - 3 * s.kick)
        if place == "back":             # away from the window
            z = 15 + 55 * b * b * (3 - 2 * b)
            return Camera(at=(0.6 * math.sin(0.4 * q), mix(17, 2.2, smooth(0, 0.8, b)), z), to=(0, mix(19, 12, b), 0),
                          fov=lens(8.6 / (z * mix(0.85, 0.36, b))) - 3 * s.kick, roll=side * 0.25 * (1 - b) ** 2)
        if place == "above":            # high up, below the vault
            return Camera(at=(side * (0.4 * q - 5.2), 23 - 0.9 * q, mix(52, 44, push)), to=(0, 10, 0),
                          fov=60 - 3 * s.kick, roll=side * 0.12)
        if place == "aisle":            # out of the dark side aisle, between two columns
            return Camera(at=(side * mix(11.4, 1.0, smooth(-0.35, 1.0, b)), 2.0 + 0.15 * q, 28.6 - 0.5 * q),
                          to=(-side, 12.0, 0), fov=72 - 3 * s.kick)
        if place == "up":               # at the feet of the columns
            return Camera(at=(0, 1.2, mix(30, 24, push)), to=(0, 30, 9), fov=88 - 4 * s.kick, roll=side * 0.25 * q)
        return Camera(at=(side * (4.5 - 0.7 * q), 12 + 0.4 * q, mix(19, 15, push)), to=(0, 19.3, 0),
                      fov=64 - 5 * s.kick, roll=-0.06 * side)

    def draw(self, s):
        stage, place = self.stage, self.place(s)
        n = (12, 16, 20)[int(s.seed[0] * 3) % 3]
        kicks = s.extra["kicks"]
        # A petal further with every kick
        turn = (s.kicks - math.exp(-14 * kicks[0].dt) if kicks else 0.0) * math.tau / n
        stage.draw(self.window, self.to_pane, uTurn=turn, uTurn2=-turn / 2, uN=float(n))
        self.pane.build_mipmaps()
        self.pane.use(6)
        near = place == "near"
        stage.draw(self.shader, uSide=1.0 if s.snares % 2 else -1.0, uRow=float(int(max(0.0, s.beats) // 16) % 2),
                   uLamp=(9 * math.sin(s.t * 0.45 + s.seed[0] * 6.28),
                          31 + 5 * math.sin(s.t * 0.31 + s.seed[2] * 6.28), -34),
                   uHaze=dict(near=0.55, flight=0.6, back=0.8).get(place, 1.0), uFront=0.1 if near else 0.2,
                   uGlare=0.8 if near else 4.0, uPerson=(0.0, -0.25, 15.0, clamp(0.15 + 1.1 * s.kick_slow)))
