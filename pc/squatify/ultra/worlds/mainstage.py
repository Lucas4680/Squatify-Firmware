"""A festival at night, in front of the largest stage of the world.

The stage is the ring of the normal screen, as large as a house: the cover on a
round screen, the white ring around it, and long blades of light that spread out
like wings and show the spectrum. Below it is the title in big letters. Beams,
lasers and flames come from it, and thousands of people jump with the beat.
"""

import math

import numpy as np

from ...motion import clamp, mix, smooth
from .. import glsl
from .base import Camera, Film, World

SPOTS, FANS = 20, 4
DECK = 9.0                      # height of the place of the DJ, right below the ring

# What the screens of the stage show, 100 metres wide and 50 high. The rest of the world is lit by this picture.
LED = glsl.HEAD + """
in vec2 v;out vec4 o;
uniform float uMode,uTurn;
const vec2 C=vec2(0.,22.);const float AA=.09,PART=.152;                 // middle of the ring, angle between two blades
float level(float x){return min(1.2,pow(max(spec(.02+.75*x*x),0.),.8)*(.95+.5*x));}      // x: 0 bass, 1 treble
// Letters across the whole stage, larger for a moment with every kick.
float giant(vec2 u){float h=min(25.,80./max(uWords.x,.1))*(1.+.10*uKick.x);return letters((u-vec2(0.,24.5))/h)*h;}
void main(){
  vec2 u=vec2((v.x-.5)*100.,v.y*50.),p=u-C;float r=length(p),a=atan(p.x,p.y);
  vec3 c=vec3(0.);float solid=0.,big=uMode>3.5?giant(u):9.;
  vec3 lit=mix(uHot.rgb,uAccent.rgb,.15+.75*smoothstep(14.,36.,u.y))*(1.5+3.*uKick.x);            // the giant letters
  // the blades
  float k=clamp(floor(a/PART+.5),-13.,13.),b=a-k*PART,side=abs(k)/13.;
  float across=r*sin(b),along=r*cos(b),wide=min(.41*PART*along,1.75);
  float out_=26.5+16.5*pow(sin(min(side*2.05,1.5708)),2.)-4.*mod(abs(k),2.),x=(along-13.4)/(out_-13.4);
  float m=smoothstep(AA,-AA,abs(across)-wide)*smoothstep(0.,.02,x)*smoothstep(1.02,1.,x)*step(abs(b),PART*.5);
  float lev=level(1.-side),fill=smoothstep(lev+.05,lev-.05,x),wave=waves(r-12.,58.,1.8,1.9);
  vec3 s=pal(.45+.5*x)*.05+mix(pal(.12+.8*x),uHot.rgb,.25*smoothstep(.3,0.,x))*fill*(.55+1.3*lev);
  s+=uHot.rgb*2.2*exp(-sq((x-lev-.02)/.012));
  if(uMode>.5&&uMode<1.5)s=coverLod((u-vec2(0.,25.))/92.+.5,1.5)*(.7+1.3*uKick.x);                      // the cover across all of it
  if(uMode>1.5&&uMode<2.5){float w=fract(r*.05-uTurn*2.+a*.48);s=mix(uTint.rgb,uAccent.rgb,w)*smoothstep(0.,.9,w)*smoothstep(1.,.96,w)*1.7;}   // a spiral
  if(uMode>2.5&&uMode<3.5){float on=step(.5,fract((k+floor(uBeat.x+.02))*.5));s=mix(uAccent.rgb,uTint.rgb,on)*(.08+2.2*on*uKick.y)*(1.-.5*x);}  // every second one
  if(uMode>3.5)s=mix(pal(.75)*(.05+.10*uKick.y),lit,smoothstep(.2,-.2,big));
  s+=mix(uTint.rgb,uHot.rgb,.25)*wave*1.8;
  c+=s*m;solid=max(solid,m);
  // the ring, as on the normal screen
  float t=1.-abs(a)/PI,D=pow(max(spec(.02+.55*pow(1.-t,1.2)),0.),1.2);
  for(int i=3;i>=1;i--){float w=11.5+float(i)*.35+D*1.3*(.5+.35*float(i));c=mix(c,pal(.2*float(i))*1.4,smoothstep(AA,-AA,r-w)*smoothstep(-AA,AA,r-10.9));}
  c=mix(c,uHot.rgb*(2.6+3.5*uKick.x),smoothstep(.10,-.10,abs(r-11.3-.35*D)-.28-.35*D));
  solid=max(solid,smoothstep(12.6,12.5,r));
  // the cover
  float d=r-10.7;
  if(d<.2){vec3 q=coverLod(p/(10.7*(1.+.07*uKick.x))*.5+.5,.6)*(1.1+.9*uKick.x);
    if(uMode>3.5)q=mix(q*.12,lit,smoothstep(.2,-.2,big));c=mix(c,q,smoothstep(AA,-AA,d));}
  // the title
  float h=min(6.0,38./max(uWords.x,.1)),e=letters((u-vec2(0.,6.2))/h)*h;
  c=mix(c,vec3(0.),.9*smoothstep(1.2,.2,e)*step(r,60.));
  c+=mix(uHot.rgb,uTint.rgb,.15+.4*smoothstep(-.35,0.,e))*(1.6+3.6*uKick.x)*smoothstep(AA,-AA,e);solid=max(solid,smoothstep(.3,.1,e));
  // the edge of the floor of the stage: the fine spectrum
  if(u.y<1.7){float q=abs(u.x)/44.,i=(floor(q*60.)+.5)/60.,on=smoothstep(.40,.34,abs(fract(q*60.)-.5));
    c=mix(c,pal(.1+.8*i)*(.10+2.2*step(u.y/1.7,spec(i*.9)))*on,step(q,1.));solid=max(solid,step(q,1.));}
  // towers at the sides
  float q=abs(abs(u.x)-47.3)-1.1;if(q<.2&&u.y<34.){float i=floor(u.y/1.7),l=smoothstep(i/20.+.05,i/20.,uSnare.y+.12);
    c=mix(c,mix(uAccent.rgb,uHot.rgb,.3)*(.05+2.4*l)*step(.18,fract(u.y/1.7)),smoothstep(AA,-AA,q));solid=max(solid,smoothstep(AA,-AA,q));}
  o=vec4(c,solid);
}
"""

CODE = """
layout(binding=6) uniform sampler2D tLed;
uniform vec4 uSpotAt[%(spots)d],uSpotTo[%(spots)d];     // moving lights: place and strength, direction and how wide
uniform vec4 uFanAt[%(fans)d],uFanTo[%(fans)d],uFanSide[%(fans)d];   // lasers: place and strength, middle direction and half the angle, sideways and count
uniform vec3 uFlame;            // seconds since the flames, strength, pattern
uniform vec2 uJet;              // the same for the white jets
uniform float uJump,uBps;       // how high they jump, metres; beats per second
uniform float uSheet;           // the sheet of laser light above the crowd
uniform float uBlur;            // how blurred the nearest ones are
uniform vec2 uFire;             // beats since the drop, and after how many comes the next rocket
uniform float uPaper;           // how much confetti there is
// Metres. The stage is at z = 0, the crowd in front of it at larger z.
const vec2 C=vec2(0.,22.);const float FRONT=15.,ROW=.80,SEAT=.66,DECK=%(deck).1f,ARC=.0042;

vec4 led(vec2 u,float l){return textureLod(tLed,vec2(u.x/100.+.5,u.y/50.),l);}
vec3 lightOf(float i){return i<.5?uTint.rgb:i<1.5?uAccent.rgb:i<2.5?uSecond.rgb:i<3.5?uAccent.rgb:pal(.2);}
float limb(vec2 p,vec2 a,vec2 b,float r0,float r1){vec2 q=p-a,k=b-a;float h=clamp(dot(q,k)/dot(k,k),0.,1.);return length(q-k*h)-mix(r0,r1,h);}

// Somebody, seen from the front or from behind. H: how tall, up: how far the arms are raised (left, right), far: too far away for fingers.
float human(vec2 p,float H,vec2 up,float bent,bool far){
  float d=length((p-vec2(0.,H-.115))*vec2(1.12,.92))-.105;
  d=smin(d,limb(p,vec2(0.,H-.2),vec2(0.,H-.3),.05,.06),.04);
  vec2 q=vec2(abs(p.x),p.y);
  d=smin(d,limb(q,vec2(.0,H-.36),vec2(.145,H-.375),.075,.06),.07);                   // shoulders
  d=smin(d,box(vec2(q.x,p.y-H+.88),vec2(.10,.44))-.055,.06);                         // back
  float s=p.x<0.?up.x:up.y;
  if(s>-.5){
    float w=s+bent;vec2 a=vec2(.185,H-.37),e=a+.27*vec2(cos(s),sin(s)),h=e+.27*vec2(cos(w),sin(w));
    d=smin(d,min(limb(q,a,e,.052,.043),limb(q,e,h,.042,.030)),.02);
    vec2 g=q-h,n=vec2(cos(w),sin(w));g=vec2(dot(g,n),dot(g,vec2(-n.y,n.x)));
    if(far)d=min(d,length(g-vec2(.05,0.))-.048);
    else{                                                                            // an open hand
      d=smin(d,box(g-vec2(.045,0.),vec2(.030,.028))-.014,.02);
      for(int i=0;i<4;i++){float f=(float(i)-1.5)*.24;d=min(d,limb(g,vec2(.075,(float(i)-1.5)*.021),vec2(.075,(float(i)-1.5)*.021)+.085*vec2(cos(f),sin(f)),.0105,.008));}
      d=min(d,limb(g,vec2(.03,-.035),vec2(.075,-.085),.012,.009));}
  }
  return d;}

// The light of the screens and flames that reaches p. With every kick a wave of it rolls over the crowd.
vec3 stageLight(vec3 p){
  float far=length(vec2(p.x*.6,p.z))+8.,near=42./(26.+far);
  vec3 c=vivid(led(vec2(p.x*.5,22.),6.5).rgb+.6*led(vec2(0.,20.),8.5).rgb,1.5)*.6*near+uAccent.rgb*.10*(.4+uHat.x);
  for(int i=0;i<4;i++){float a=uKicks[i].x,n=uKick.w-float(i);if(a>2.5)break;
    c+=(mod(n,4.)<1.?uAccent.rgb:mod(n,2.)<1.?uTint.rgb:pal(.25))*uKicks[i].y*exp(-1.3*a-sq((p.z-12.-a*75.)/8.))*3.4*near;}
  return c+mix(pal(0.),uHot.rgb,.3)*uFlame.y*exp(-uFlame.x*5.)*20./(20.+far);}
// And that of the moving lights.
vec3 pools(vec3 p){vec3 c=vec3(0.);
  for(int i=0;i<%(spots)d;i++){vec3 q=p-uSpotAt[i].xyz;float h=max(dot(q,uSpotTo[i].xyz),0.),R=.4+1.6*h*uSpotTo[i].w;
    c+=lightOf(mod(float(i),5.))*uSpotAt[i].w*exp(-dot(q-uSpotTo[i].xyz*h,q-uSpotTo[i].xyz*h)/(R*R))*40./(R*R+9.);}
  return c;}

// The people. Returns their light; see: how much there is still to see of what is behind, at: how far the first of them is.
vec3 crowd(vec3 ro,vec3 rd,float late,float px,float most,inout float see,out float at){
  vec3 c=vec3(0.),sum=vec3(0.);at=1e4;
  const float TOP=2.85;
  float s=ro.y>TOP?(rd.y<-1e-4?(TOP-ro.y)/rd.y:1e5):0.,dir=rd.z<0.?-1.:1.;if(abs(rd.z)<1e-3)return c;
  float z=ro.z+rd.z*s,k=dir<0.?ceil(z/ROW)-1.:floor(z/ROW)+1.;
  for(int i=0;i<36;i++,k+=dir){
    float zr=k*ROW;
    if(zr<FRONT){if(dir<0.)break;continue;}
    s=(zr-ro.z)/rd.z;if(s>most||s>240.)break;
    vec3 p=ro+rd*s;if(p.y>TOP)break;
    if(s<.9||abs(p.x)>74.+9.*h11(k*.7))continue;
    float aa=px*s*(.9+.9*smoothstep(20.,70.,s))+.003+uBlur*max(1.-s/14.,0.);
    float u=p.x/SEAT+h11(k*1.7)*7.,id=floor(u);vec4 h=vec4(h23(vec2(id,k)),h21(vec2(k,id+31.)));
    float x=(fract(u)-.5-.18*(h.w-.5))*SEAT,mid=p.x-x;
    float open=1.-smoothstep(.10,.42,abs(mid-ro.x)/s);open*=smoothstep(12.,4.,s);     // nobody tall stands right in front of us
    float air=max(0.,1.-sq((fract(uBeat.w-late*uBps+(h.x-.5)*.12)-.53)/.44));
    float H=1.60+.24*h.y-.40*open,y=p.y-uJump*(.35+.9*h.z)*air;
    if(y>H+.62)continue;
    float swing=sin(uBeat.x*3.14159+h.w*5.);x+=.035*swing*(y-.8);
    float A=.95+.45*h.x+.10*swing+.30*air;                                             // how the arms are held
    vec2 up=h.w<.50?vec2(A,A+.25*(h.z-.5)):h.w<.72?(h.z<.5?vec2(A,-1.):vec2(-1.,A)):vec2(-1.);
    if(open>.5)up=vec2(-1.);else if(s<5.)up=vec2(A,h.z<.6?A+.2:-1.);
    float bent=.55-.75*h.y;bool far=aa>.012;
    float d=human(vec2(x,y),H,up,bent,far);
    if(d>aa)continue;
    float m=smoothstep(aa,-aa,d);
    vec3 L=stageLight(p),body;
    if(dir<0.){                                             // from behind: dark, with an edge of light from above
      vec2 l=normalize(vec2(clamp(-p.x/26.,-.8,.8),1.));
      float rim=smoothstep(-.012,.035,human(vec2(x,y)+l*.032,H,up,bent,true))*smoothstep(H-1.,H-.3,y);
      body=L*rim*.8;sum+=see*m*vec3(rim*.8+.03);
    }else{                                                  // from the stage: lit
      float skin=smoothstep(H-.30,H-.24,y);vec3 cloth=mix(vec3(.06),mix(vec3(.5),h23(vec2(id,k+9.)),.5),h.x*h.x);
      vec3 alb=mix(cloth,mix(vec3(.50,.34,.26),vec3(.30,.18,.13),h.y),skin)*(.45+.55*smoothstep(0.,-.07,d))*smoothstep(.5,H,y);
      alb=mix(alb,vec3(.16),smoothstep(18.,60.,s)*.8);body=L*alb*3.2;sum+=see*m*alb;
    }
    // some hold up a phone
    if(h.w>.72&&h.w<.80&&s>4.){float f=box(vec2(x-.16,y-H-.12),vec2(.040,.075));
      if(f<aa)body=mix(body,dir<0.?coverSoft(vec2(.5))*1.2+.2:vec3(1.4),smoothstep(aa,-aa,f));}
    c+=see*m*body*exp(-s*.007);if(at>9e3&&m>.3)at=s;
    see*=1.-m;if(see<.02)break;
    if(p.y<.7){see=0.;break;}
  }
  if(at<9e3)c+=sum*pools(ro+rd*at)*exp(-at*.007);
  return c;
}

// A burst of fire. q: metres from its nozzle.
float flame(vec2 q,float age,float tall,float id){
  if(age>1.2||q.y<0.||abs(q.x)>5.)return 0.;
  float y=q.y/max(tall*(1.-exp(-age*9.)),.1);
  float n=fog(vec3(q.x*.09,q.y*.055-uTime.x*1.9,id*.37+uTime.x*.25))-.5,n2=fog(vec3(q.x*.21,q.y*.12-uTime.x*2.6,id*.7+uTime.x*.4))-.5;
  float w=(.35+1.9*sqrt(max(y,0.)))*(1.-smoothstep(.55,1.15,y+n*.5));
  return smoothstep(1.,.15,abs(q.x+n*3.2*y+n2*1.6*y)/max(w,.05))*smoothstep(1.2,.5,y+n*.9)*exp(-max(age-.14,0.)*6.);
}

// Fireworks behind the stage, three at a time. u: metres, from the middle of the sky above it.
vec3 fireworks(vec2 u,float aa){
  vec3 c=vec3(0.);
  for(int i=0;i<3;i++){
    float n=floor(uFire.x/uFire.y)-float(i);if(n<0.)break;
    float age=(uFire.x-n*uFire.y)/max(uBps,.5);vec3 h=h13(n*3.7+uSeed.x*91.);if(age>3.)break;
    vec2 q=u-vec2((h.x<.5?-1.:1.)*mix(22.,64.,fract(h.x*2.)),mix(4.,34.,h.y));q.y+=2.2*age*age;
    float r=length(q),a=atan(q.y,q.x),open=(26.+16.*h.z)*(1.-exp(-2.6*age)),fade=exp(-1.5*age)*smoothstep(0.,.03,age);
    vec3 col=h.x<.34?uAccent.rgb:h.x<.67?uTint.rgb:uSecond.rgb;
    c+=mix(col,uHot.rgb,.6)*exp(-r*r/60.)*exp(-age*9.)*6.;
    if(r>open*1.1)continue;
    for(int j=0;j<4;j++){                                                          // four rounds of sparks, each with a bright head and a tail
      float m=15.+4.*float(j),k=floor((a/TAU+.5)*m+float(j)*.37),b=((a/TAU+.5)*m+float(j)*.37-k-.5)/m*TAU;vec2 g=h22(vec2(k,n*7.+float(j)));
      float to=open*(.38+.17*float(j)+.22*g.x),side=abs((b-(g.y-.5)*.6*TAU/m)*r),e=.26+aa,x=r-to;
      c+=mix(col,uHot.rgb,.2+.6*step(-1.2,x))*(x>0.?exp(-sq(x/e)):exp(x/(2.5+5.*age)))*exp(-sq(side/e))*.26/e*fade*8.*(.45+.55*step(.35,fract(g.x*9.+age*(3.+6.*g.y))));}
  }
  return c;}

// Where a ray meets the arc in which the screens stand, z = ARC * x * x. -1: nowhere.
float screens(vec3 ro,vec3 rd){
  float a=ARC*rd.x*rd.x,b=2.*ARC*ro.x*rd.x-rd.z,c=ARC*ro.x*ro.x-ro.z;
  if(abs(a)<1e-6)return abs(b)<1e-6?-1.:-c/b;
  float h=b*b-4.*a*c;if(h<0.)return -1.;h=sqrt(h);
  float k=-.5*(b+(b<0.?-h:h)),s0=k/a,s1=abs(k)<1e-9?-1.:c/k,lo=min(s0,s1),hi=max(s0,s1);return lo>0.?lo:hi;}

vec3 world(vec3 ro,vec3 rd,float t){
  float px=1.7*uCam1[3].w/uView.y,see=1.,most=300.,at;
  vec3 c=vec3(0.);

  // the night, brighter where the stage is
  float el=max(rd.y,0.);vec3 glow=led(vec2(0.,20.),8.5).rgb;
  vec3 back=rd.z>0.?uDeep.rgb*.10*exp(-el*4.):
    uDeep.rgb*.12*exp(-el*2.5)+glow*(.025*exp(-el*3.)+.05*pow(max(dot(rd,normalize(vec3(C,0.)-ro)),0.),7.))*(1.+uKick.x);

  if(rd.z<-1e-3){float s=(-70.-ro.z)/rd.z;back+=fireworks((ro+rd*s).xy-vec2(0.,48.),px*s*.7);}
  // a big wheel at the far end
  if(rd.z>0.){float s=(230.-ro.z)/rd.z;vec2 q=(ro+rd*s).xy-vec2(-58.,27.);float r=length(q),a=atan(q.y,q.x)+t*.12;
    if(r<24.){float k=abs(fract(a/TAU*16.)-.5)/16.*TAU*r,e=px*s*.7+.15;
      back+=(uAccent.rgb*(exp(-sq((r-21.)/e))+.5*exp(-sq((r-17.)/e)))+uTint.rgb*exp(-sq((abs(k-.5/16.*TAU*r))/e))*step(r,21.)*.7)*(.5+.8*uKick.y)*.6;}
    back+=mix(uTint.rgb,uSecond.rgb,.5)*.05*exp(-el*22.);}

  // the stage: its screens stand in a wide arc
  if(rd.z<-1e-3){
    float s=screens(ro,rd);
    vec3 p=ro+rd*s;
    if(s>0.&&abs(p.x)<50.&&p.y>0.&&p.y<50.){vec4 l=led(p.xy,max(0.,log2(px*s*12.8)-.4));back=mix(back,vec3(.003),l.a)+l.rgb*exp(-s*.0035);}
    // the DJ, a small dark figure in front of the ring
    s=(1.5-ro.z)/rd.z;if(s>0.){vec2 q=(ro+rd*s).xy-vec2(0.,DECK);
      if(abs(q.x)<2.6&&q.y<2.6&&q.y>-.5){float aa=px*s*.7,d=min(human(q,1.8,vec2(-1.,1.0+.3*uKick.x),.3,true),box(q-vec2(0.,.45),vec2(1.7,.5)));back*=smoothstep(-aa,aa,d);}}
  }
  c+=crowd(ro,rd,uTime.x-t,px,most,see,at);
  if(rd.y<0.&&see>.02){float s=-ro.y/rd.y;if(rd.z>0.||ro.z+rd.z*s>0.)back=stageLight(ro+rd*s)*.01;}
  c+=see*back;
  float stop=see>.3?1e3:at;

  // behind the DJ: his table with two records on it, and he himself
  if(ro.z<0.&&rd.z>0.){
    float s=(DECK+.95-ro.y)/rd.y;vec3 p=ro+rd*s;
    if(s>0.&&s<stop&&abs(p.x)<1.95&&abs(p.z-1.0)<.48){
      vec2 q=vec2(abs(p.x)-1.0,p.z-1.0);float r=length(q)/.36,aa=px*s*4.;
      vec3 l=vec3(.004)+uTint.rgb*.05*uKick.y;
      if(r<1.08){vec2 k=rot(t*3.4)*q/.36;l=r<.56?cover(k/.56*.5+.5)*.9:vec3(.012)+uHot.rgb*.05*pow(abs(cos(atan(q.y,q.x+1e-5)-.6)),20.);
        l=mix(l,uAccent.rgb*(.8+2.*uKick.x),smoothstep(aa*3.+.02,0.,abs(r-1.02)));}
      else if(abs(p.x)<.40){vec2 u=vec2(p.x/.40*.5+.5,(p.z-.55)/.9);float n=floor(u.x*9.);l+=pal(u.y)*2.*step(u.y,.15+.85*spec((n+.5)/9.*.8))*step(.25,fract(u.x*9.))*step(.3,fract(u.y*12.));}
      l+=uTint.rgb*2.5*smoothstep(.03,.0,abs(p.z-1.48))+uTint.rgb*1.2*smoothstep(.03,.0,abs(abs(p.x)-1.95));
      c=l;stop=s;}
    // the front and the sides of the table, and the floor
    s=(.52-ro.z)/rd.z;p=ro+rd*s;if(s<stop&&abs(p.x)<1.95&&p.y<DECK+.95&&p.y>DECK){c=vec3(.003)+uTint.rgb*.02*exp(-(DECK+.95-p.y)*5.);stop=s;}
    s=(DECK-ro.y)/rd.y;p=ro+rd*s;if(s>0.&&s<stop&&p.z<4.5&&abs(p.x)<9.){c=vec3(.004)+led(vec2(p.x*2.,20.),6.).rgb*.03*(.4+uKick.x)+uAccent.rgb*1.5*smoothstep(.05,.0,abs(p.z-4.4));stop=s;}
    s=(.20-ro.z)/rd.z;vec2 q=(ro+rd*s).xy-vec2(0.,DECK);
    if(s<stop&&abs(q.x)<1.2&&q.y<2.7&&q.y>0.){
      float aa=px*s*.8+.002,fist=.95+.35*uKick.x+.1*sin(uBeat.x*3.14159);q.y-=.03*uKick.x;
      vec2 h=q-vec2(0.,1.70);
      float phones=min(box(vec2(abs(h.x)-.112,h.y+.015),vec2(.012,.030))-.018,max(abs(length(h*vec2(1.,.92))-.128)-.012,-h.y));
      float d=min(human(q,1.82,vec2(-.35,fist),.55-.3*uKick.x,false),phones);
      d=min(d,box(vec2(abs(q.x)-.10,q.y-.45),vec2(.055,.45))-.02);
      float m=smoothstep(aa,-aa,d);
      if(m>0.){float rim=smoothstep(-.030,.004,d);
        vec3 l=vec3(.004)+(uAccent.rgb*step(0.,q.x)+uTint.rgb*step(q.x,0.))*rim*(.5+2.2*uKick.x)*smoothstep(.6,1.4,q.y);
        l+=uHot.rgb*.5*smoothstep(aa,-aa,abs(phones+.012)-.004);
        c=mix(c,l,m);if(m>.5)stop=s;}
    }
  }

  // flames and jets along the front of the stage
  if(abs(rd.z)>1e-3){float s=(12.-ro.z)/rd.z;if(s>0.&&s<stop){vec3 p=ro+rd*s;
    float n=floor((abs(p.x)-4.)/8.);if(n>=0.&&n<5.){float left=p.x>0.?0.:1.,x=abs(p.x)-8.-n*8.;
      float on=uFlame.z<.5?1.:uFlame.z<1.5?step(.5,mod(n+left+uKick.w,2.)):1.,late=uFlame.z>1.5?n*.05:0.;
      float f=flame(vec2(x,p.y-1.8),uFlame.x-late,14.+5.*h11(n+left*7.+uKick.w),n+left*9.)*on*step(late,uFlame.x);
      c+=blaze(f*1.05)*uFlame.y*1.5;
      float g=uJet.x*9.,y=(p.y-1.8)/max(10.*(1.-exp(-g)),.1),cl=fog(vec3(x*.13,p.y*.08-t*1.7,n+left*3.+t*.3));
      c+=mix(uHot.rgb,uAccent.rgb,.35)*uJet.y*exp(-uJet.x*5.)*smoothstep(1.,.1,abs(x+(cl-.5)*2.*y)/(.3+1.9*y))*smoothstep(1.2,.3,y+cl*.5)*step(1.8,p.y)*(.2+cl)*.9;}
  }}

  // moving lights
  for(int i=0;i<%(spots)d;i++){
    float I=uSpotAt[i].w;if(I<.01)continue;
    vec3 O=uSpotAt[i].xyz,d=uSpotTo[i].xyz,w=ro-O;
    float b=dot(rd,d),m=dot(w,rd),e=dot(w,d),den=max(1.-b*b,1e-4),h=max((e-b*m)/den,0.),s=max(dot(O+d*h-ro,rd),0.);
    vec3 q=ro+rd*min(s,stop)-O-d*h,col=lightOf(mod(float(i),5.));
    float R=.32+h*uSpotTo[i].w;
    c+=col*I*exp(-2.*dot(q,q)/(R*R))/(R*max(sqrt(den),.10))*exp(-h*.012)*(.45+1.1*fog((O+d*h)*.045+vec3(0.,-t*.03,t*.05)))*(1.+3.*pow(max(-b,0.),6.))*.15;
    // the lamp itself, dazzling when it points at us
    vec3 k=O-ro;float l=length(k),z=length(k/l-rd)/(px*1.6+.0012);
    if(l<stop&&z<4.)c+=mix(col,uHot.rgb,.6)*I*(.6+22.*pow(max(dot(-k/l,d),0.),60.))*exp(-z*z);
  }
  // lasers: every fan lies in a plane
  for(int i=0;i<%(fans)d;i++){
    float I=uFanAt[i].w;if(I<.01)continue;
    vec3 O=uFanAt[i].xyz,u=uFanTo[i].xyz,v=uFanSide[i].xyz,n=cross(u,v);float a=dot(rd,n),s=dot(O-ro,n)/(abs(a)<1e-5?1e-5:a);
    if(s<0.||s>stop)continue;
    vec3 p=ro+rd*s-O;float r=length(p),w=atan(dot(p,v),dot(p,u)),half_=uFanTo[i].w,num=uFanSide[i].w;
    if(abs(w)>half_)continue;
    float b=(fract((w/half_*.5+.5)*num)-.5)/num*2.*half_*r,e=.04+px*s*(.8+.4/max(abs(a),.06));
    vec3 col=i<2?uAccent.rgb:mix(uSecond.rgb,uTint.rgb,.3);
    c+=(col*1.6+uHot.rgb*.4)*I*(.07/e*exp(-sq(b/e))+.004/(.05+b*b*.6))*(.35+1.3*fog((p+O)*.06+vec3(t*.04,-t*.02,t*.05)))*exp(-r*.010)/max(abs(a),.14);
  }
  // a sheet of laser light with smoke in it, above their heads
  if(uSheet>.01&&abs(rd.y)>1e-3){float s=(8.5-ro.y)/rd.y;if(s>0.&&s<stop&&s<160.){vec3 p=ro+rd*s;if(p.z>10.){
    vec3 q=vec3(p.xz*.035,t*.05);float n=fog(q+.35*fog(q*1.7+t*.02)),m=fog(q*2.7-t*.03);
    c+=uAccent.rgb*uSheet*smoothstep(.62,.55,abs(p.x)/p.z)*(.10+1.5*n*n*n*(.5+m))*exp(-s*.018)/max(abs(rd.y)*3.,.25)*(1.+1.5*waves(p.z,70.,5.,1.5));}}}
  // confetti
  if(uPaper>.01&&abs(rd.z)>.2)for(int i=0;i<5;i++){
    float dir=sign(rd.z),z0=(floor(ro.z/2.4)+dir*float(i+1))*2.4,s=(z0-ro.z)/rd.z;if(s<.9||s>stop)continue;
    vec3 q=ro+rd*s;vec2 u=q.xy/1.5+vec2(.35*sin(t*.9+z0),t*(.50+.2*h11(z0)))+h12(z0)*9.,k=floor(u);vec3 h=h23(k+z0*1.7);if(h.x>uPaper*.4)continue;
    float turn=t*(3.+5.*h.y)+h.z*TAU,R=.045,e=px*s+.016*abs(1.-s/11.)+.004;vec2 f=(fract(u)-.25-.5*h.yz)*1.5;f*=rot(h.z*6.+t*h.x*4.);
    float d=box(f,vec2(R,R*abs(cos(turn))*.7+.002)),m=smoothstep(e,-e*.3,d)*min(1.,R*2./e);
    vec3 col=h.z<.4?pal(h.z*2.):h.z<.7?uAccent.rgb:uHot.rgb;
    c=mix(c,col*(.10+1.2*luma(glow)+1.0*uKick.x)*(.35+.9*abs(sin(turn))),m);
  }
  return c;
}
""" % dict(spots=SPOTS, fans=FANS, deck=DECK)


ORDERS = ("among", "dj", "dive", "front"), ("dj", "among", "front", "dive"), ("among", "front", "dj", "dive")


class Mainstage(World):
    name = "mainstage"
    suits = dict(four=1.0, bright=1.0, hard=0.5, vocal=0.4)
    sort = "party"
    shots = 4
    bars = 1
    film = Film(exposure=1.0, glow=0.20, spread=0.66, streak=0.14, vignette=0.45, vivid=1.15, contrast=0.5)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)
        self.screens = stage.gpu.quad(glsl.FULL_VS, LED)
        self.led, self.to_led = stage.gpu.target((1280, 640), "f2", mips=True)
        self.first, self.order = 0, ORDERS[0]

    def begin(self, s):
        self.first = s.shot
        self.order = ORDERS[int(s.seed[1] * len(ORDERS)) % len(ORDERS)]

    def place(self, s):
        return self.order[(s.shot - self.first) % 4]

    def camera(self, s):
        q = s.shot_t
        push = 1 - math.exp(-0.45 * q)
        side = 1 if s.seed[3] < 0.5 else -1
        place = self.place(s)
        if place == "dive":         # down from the sky, over the crowd, up to the ring
            x = smooth(-0.35, 1.05, s.shot_beats / 4)
            return Camera(at=(side * mix(-62, -20, x), mix(52, 13, x), mix(104, 44, x)),
                          to=(side * 4, mix(8, 20, x), 0), fov=58 - 3 * s.kick, roll=side * mix(0.30, 0.03, x))
        if place == "dj":           # from behind the DJ
            return Camera(at=(side * (1.25 - 0.25 * q), DECK + 1.95 + 0.08 * q, -2.3 + 0.12 * q),
                          to=(side * -0.6, DECK + 1.5, 12), fov=66 - 3 * s.kick)
        if place == "among":        # in the middle of it
            return Camera(at=(side * 9 + 0.5 * math.sin(0.8 * q), 1.80 + 0.04 * math.sin(q * 2), 35 - 0.8 * q),
                          to=(side * -4, 13.5, 0), fov=72 - 3 * s.kick, roll=-0.05 * side)
        return Camera(at=(4 * math.sin(0.4 * q), mix(4.5, 8, push), mix(78, 58, push)), to=(0, 18, 0),
                      fov=60 - 3 * s.kick)

    def lights(self, s, place):
        """Where the moving lights and the lasers point. They jump to the next place with every beat."""
        n = math.floor(s.beats)
        ease = 1 - math.exp(-9 * (s.beats - n))
        i = np.arange(SPOTS)
        half = (i // 2) / (SPOTS / 2 - 1)                   # 0 in the middle, 1 outside
        side = np.where(i % 2, 1.0, -1.0)
        a = 0.25 + 1.75 * half
        r = 27 + 15 * np.sin(np.minimum(a, 1.57)) ** 2
        at, to = np.zeros((SPOTS, 4)), np.zeros((SPOTS, 4))
        at[:, 0], at[:, 1] = side * np.sin(a) * r, np.maximum(22 + np.cos(a) * r, 3.0)
        at[:, 2] = 0.0042 * at[:, 0] ** 2 + 0.8

        def pose(k):
            kind = (k // 4 + int(s.seed[2] * 4)) % 4
            if kind == 0:       # fanned out into the sky
                yaw, tilt = side * (0.15 + 0.9 * half) * (1 if k % 2 else -0.6), 0.35 - 0.3 * half + 0.25 * (k % 2)
            elif kind == 1:     # crossing above the crowd
                yaw, tilt = -side * (0.2 + 0.7 * half), -0.12 - 0.22 * ((i // 2 + k) % 2)
            elif kind == 2:     # down into the crowd, a wave
                yaw, tilt = side * 0.5 * np.sin(half * 5 + k), -0.38 + 0.25 * np.cos(half * 7 + k * 1.57)
            else:               # everything straight ahead, then everything up
                yaw, tilt = (side * 0.10 * (k % 2),
                             np.full(SPOTS, 0.05 - 0.10 * (k % 2)) + 0.35 * (half - 0.5) * (k % 2))
            return np.stack([np.sin(yaw) * np.cos(tilt), np.sin(tilt), np.cos(yaw) * np.cos(tilt)], 1)

        d = pose(n - 1) * (1 - ease) + pose(n) * ease
        to[:, :3], to[:, 3] = d / np.linalg.norm(d, axis=1)[:, None], 0.022
        at[:, 3] = 0.9 + 1.8 * s.kick

        fans_at, fans_to, fans_side = (np.zeros((FANS, 4)) for _ in range(3))
        flip = (n % 2) * ease + (1 - n % 2) * (1 - ease)    # 0 and 1 in turn, a quick change on every beat
        for j in range(FANS):
            sd, pair = 1.0 if j % 2 else -1.0, j // 2
            if place == "dj":           # over our heads and away, down to the people
                x, y, z = sd * (7 + 16 * pair), 17 + 7 * pair, -3.0
                yaw, tilt, lean = (-sd * mix(0.05, 0.35, flip), -0.06 - 0.10 * (pair == 0) * flip,
                                   sd * 0.25 * math.sin(s.t * 0.8))
                on = 1.0 if pair == (n // 4) % 2 or n % 4 == 3 else 0.35
            else:                       # from the wings into the sky
                x, y, z = sd * (31 + 15 * pair), 14.0 + 19 * pair, 4.0 + 6 * pair
                yaw, tilt, lean = (sd * mix(-0.10, 0.45, flip), 0.30 + 0.16 * math.sin(s.t * 0.9 + 2 * pair),
                                   1.2 * sd + 0.3 * math.sin(s.t * 0.6 + pair))
                on = 1.0 if pair == (n // 4) % 2 else 0.0
            u = np.array([math.sin(yaw) * math.cos(tilt), math.sin(tilt), math.cos(yaw) * math.cos(tilt)])
            v = np.cross(u, (math.sin(lean), math.cos(lean), 0.0))
            fans_at[j] = x, y, z, on * (0.6 + 0.7 * s.kick)
            fans_to[j] = *u, mix(0.35, 0.75, 0.5 + 0.5 * math.sin(s.t * 0.9 + pair * 2))
            fans_side[j] = *(v / np.linalg.norm(v)), 5 if place == "dj" else 7
        return dict(uSpotAt=at.tolist(), uSpotTo=to.tolist(), uFanAt=fans_at.tolist(), uFanTo=fans_to.tolist(),
                    uFanSide=fans_side.tolist())

    def draw(self, s):
        stage, place = self.stage, self.place(s)
        bar = int(max(0.0, s.beats + 0.02) // 4)
        stage.draw(self.screens, self.to_led,
                   uMode=float((0, 3, 0, 2, 4, 1, 0, 4)[int(max(0.0, s.beats + 0.02) // 2) % 8]), uTurn=s.t * 0.25)
        self.led.build_mipmaps()
        self.led.use(6)
        kicks, snares = s.extra["kicks"], s.music.snares
        stage.draw(self.shader, uJump=0.32 * clamp(s.music.energy), uBps=s.extra["bps"],
                   uSheet=0.7 if place == "among" else 0.0, uBlur=0.018, uFire=(s.beats, 2.0),
                   uPaper=mix(1.0, 0.35, smooth(4, 12, s.drop_beats)),
                   uFlame=(kicks[0].dt if kicks else 9.0, kicks[0].v if kicks else 0.0, float(bar % 3)),
                   uJet=(snares[0].dt if snares else 9.0, snares[0].v if snares else 0.0), **self.lights(s, place))
