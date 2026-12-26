"""The programs for the graphics card.

The look comes from the design (VizBigFlowerBoy, VizBigSOS and VinylRight...).
Everything is in the design's 960 x 720 coordinates. One picture is made in
these steps:

  RING    the ring and everything that jumps around it, 640 x 480
  FLOW    glow that keeps flowing outwards from the ring, 480 x 360
  SOFT    backdrop, glow and light rays, which have no fine detail, 320 x 240
  MAIN    all of it together with the cover or the record, 640 x 480
  SHRINK  down to the 320 x 240 of the screen
  MEGA    the same on a big drop, when everything goes wild
  FLAT    text, icons, pictures and boxes on top of it

Nothing in here changes at random from one picture to the next. That would be
visible as flickering, and it would leave less room for the things that matter
when the picture is packed for the speaker.
"""

HEADER = """#version 330
precision highp float;
"""

QUAD_VS = HEADER + """
in vec2 a;
out vec2 v;
void main() { v = a * .5 + .5; gl_Position = vec4(a, 0., 1.); }
"""

COMMON = HEADER + """
const float TAU = 6.2831853;
in vec2 v;
uniform vec2 uC;
uniform float uT;
float h(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
vec2 uv(vec2 q){return vec2(q.x/960.,1.-q.y/720.);}
vec2 here(){return vec2(v.x,1.-v.y)*vec2(960.,720.);}
// How much of a pixel at d is between a and b. The pixel is aa wide.
float band(float d,float a,float b,float aa){return clamp((b-d)/aa+.5,0.,1.)-clamp((a-d)/aa+.5,0.,1.);}
"""

# ---------------------------------------------------------------------- RING

RING = COMMON + """
const float AA = 1.5;                       // one pixel of this picture
out vec4 o;
uniform sampler2D uProf;                    // the outline: now, and up to 16/60 s ago
uniform sampler2D uBars;                    // 192 bars around the ring
uniform float uR,uRot,uQuiet,uHushRing,uWave,uSilk;
uniform vec3 uL[6],uHot,uAccent;
uniform vec3 uKick[5];                      // radius, half width, strength
uniform vec4 uSnare[4];                     // corners, distance, turn, strength
float prof(float s,float row){return textureLod(uProf,vec2((s*128.+.5)/129.,(row+.5)/7.),0.).r;}
float slope(float s,float row){return (prof(s+.0078125,row)-prof(s-.0078125,row))*20.3718;}
void main(){
  vec2 d=here()-uC;float r=length(d),th=atan(d.y,d.x);
  float u=fract((th-uRot)/TAU-.25),s=1.-abs(2.*u-1.);
  vec3 col=vec3(0.);float solid=0.;

  // the spectrum around the ring, a bar for every 1.9 degrees
  float n=floor(u*192.+.5),da=(u*192.-n)/192.*TAU;int i=int(n)%192;
  vec2 q=r*vec2(cos(da),sin(da));
  vec4 b=texelFetch(uBars,ivec2(i,0),0),top=texelFetch(uBars,ivec2(i,1),0);
  float across=band(q.y,-1.7,1.7,AA);int lane=int(b.z);
  col+=mix(uL[lane],uL[min(lane+1,5)],fract(b.z))*.92*across*band(q.x,b.x-1.4,b.x+b.y+1.4,AA);
  col+=uHot*top.y*across*band(q.x,top.x,top.x+3.,AA);

  // the colour layers that trail behind the white ring
  for(int k=6;k>=1;k--){
    float D=prof(s,float(k)),f=.5+.17*float(k),e=f*slope(s,float(k))/max(r,1.);
    float c=band(r,uR-3.-D*.1,uR+2.+1.7*float(k)+D*f,AA*sqrt(1.+e*e))*uQuiet;
    col=mix(col,uL[k-1],c);solid+=c*(1.-solid);
  }

  float D=prof(s,0.),sl=slope(s,0.)/max(r,1.);
  // silk threads between the inner and the outer edge
  if(r>uR-D*.8-8.&&r<uR+D*2.+8.){
    float t=0.;
    for(int q=0;q<11;q++){
      float e=mix(-.5,1.62,float(q)/10.),w=1.+mod(float(q),3.);
      float x=uR+D*(e+.16*sin(u*TAU*17.*w+uWave+float(q)*.8));
      t+=band(r,x-.5,x+.5,AA*sqrt(1.+e*e*sl*sl));
    }
    col+=uHot*t*.34*uSilk;
  }
  // the white-hot ring itself
  col+=uHot*uHushRing*band(r,uR-3.5-D*.3,uR+3.5+D*.4,AA*sqrt(1.+.16*sl*sl));

  // shockwaves on every kick, shapes on every snare
  for(int k=0;k<5;k++)if(uKick[k].z>.004)col+=uL[1]*uKick[k].z*band(r,uKick[k].x-uKick[k].y,uKick[k].x+uKick[k].y,AA*1.5);
  for(int k=0;k<4;k++){
    vec4 z=uSnare[k];if(z.w<.004)continue;
    float part=TAU/z.x,wide=.75+1.5*z.w;
    float e=r*cos(mod(th-z.z,part)-part*.5)-z.y,g=r*cos(mod(th+z.z,part)-part*.5)-z.y*.9;
    col+=uAccent*min(1.,.8*z.w)*(band(e,-wide,wide,AA)+band(g,-wide,wide,AA));
  }
  o=vec4(col,solid);
}
"""

# Lines with a width and a colour of their own: sparks and lightning. Drawn as
# one rectangle each, a pixel larger than the line for a soft edge.
LINE_VS = HEADER + """
in vec4 ends;
in float width;
in vec4 col;
out vec4 c;
out vec2 at;
flat out vec2 size;
void main() {
  vec2 d=ends.zw-ends.xy;float l=max(length(d),1e-4);d/=l;
  size=vec2(l+width*.8,width*.5);
  vec2 k=vec2(gl_VertexID==1||gl_VertexID==2||gl_VertexID==4?1.:0.,gl_VertexID==2||gl_VertexID==4||gl_VertexID==5?1.:-1.);
  at=vec2(mix(-1.5,size.x+1.5,k.x),k.y*(size.y+1.5));
  vec2 p=ends.xy+d*(at.x-width*.4)+vec2(-d.y,d.x)*at.y;
  c=col;gl_Position=vec4(p.x/480.-1.,1.-p.y/360.,0.,1.);
}
"""

LINE_FS = HEADER + """
in vec4 c;
in vec2 at;
flat in vec2 size;
out vec4 o;
float band(float d,float a,float b,float aa){return clamp((b-d)/aa+.5,0.,1.)-clamp((a-d)/aa+.5,0.,1.);}
void main() { o=vec4(c.rgb*c.a*band(at.x,0.,size.x,1.5)*band(at.y,-size.y,size.y,1.5),0.); }
"""

# Two orbits of particles tumbling around the ring.
ORBIT_VS = HEADER + """
const float TAU = 6.2831853;
uniform sampler2D uSpec;
uniform vec2 uC,uTilt,uYaw,uTurn;
uniform float uR,uAmt,uFront;
uniform vec3 uFirst,uSecond;
out vec4 c;
out vec2 at;
flat out float size;
void main() {
  int k=gl_InstanceID/84,i=gl_InstanceID%84;
  float r=uR*(1.5+float(k)*.26),a=float(i)/84.*TAU+uTurn[k];
  float s=texelFetch(uSpec,ivec2(30+i%30,0),0).r,rr=r+46.*s*uAmt;
  float x=cos(a)*rr,y0=sin(a)*rr,y=y0*cos(uTilt[k]),z=y0*sin(uTilt[k]),p=900./(900.-z);
  vec2 q=vec2(x*cos(uYaw[k])-y*sin(uYaw[k]),x*sin(uYaw[k])+y*cos(uYaw[k]))*p;
  float far=length(q),near=smoothstep(-40.,40.,z);
  float show=uFront>.5?near:(1.-near)*smoothstep(uR-6.,uR+6.,far);
  float alpha=clamp(.3+.18*(z/r+1.)+s*.5,0.,1.)*mix(.55,1.,smoothstep(uR-16.,uR,far));
  c=vec4(k==0?uFirst:uSecond,alpha*show);
  size=(.7+1.7*s)*p*p;
  vec2 e=vec2(gl_VertexID==1||gl_VertexID==2||gl_VertexID==4?1.:-1.,gl_VertexID==2||gl_VertexID==4||gl_VertexID==5?1.:-1.);
  at=e*(size+1.5);
  q+=uC+at;
  gl_Position=vec4(q.x/480.-1.,1.-q.y/360.,0.,1.);
}
"""

ORBIT_FS = HEADER + """
in vec4 c;
in vec2 at;
flat in float size;
out vec4 o;
void main() {
  float a=clamp((size-length(at))/1.5+.5,0.,1.)*min(1.,size/.75);
  o=vec4(c.rgb*c.a*a,0.);
}
"""

# ---------------------------------------------------------------------- FLOW

# Glow that keeps flowing outward and cools through the palette as it ages.
FLOW = COMMON + """
out vec4 o;
uniform sampler2D uPrev,uGeo;uniform float uZoom,uSwirl,uTurb,uInj;uniform vec3 uDecay,uTint;
vec2 curl(vec2 p){float e=.12;return vec2(n2(p+vec2(0,e))-n2(p-vec2(0,e)),n2(p-vec2(e,0))-n2(p+vec2(e,0)))/(2.*e);}
void main(){
  vec2 p=here(),d=p-uC;float r=length(d);vec2 n=d/max(r,1.);
  vec2 vel=n*uZoom*(.55+r/260.)+vec2(-n.y,n.x)*uSwirl*(.35+r/300.);
  vel+=(curl(p/92.-n*uT*1.2+uT*.13)+.5*curl(p/38.+n*uT*.9))*uTurb;
  vec2 c=uv(p-vel),e=smoothstep(vec2(0.),vec2(.03),c)*smoothstep(vec2(0.),vec2(.03),1.-c);
  vec3 f=max(texture(uPrev,c).rgb*uDecay*mix(1.,e.x*e.y,step(uZoom,0.))-.0012,0.);
  vec3 g=texture(uGeo,v).rgb;float hi=max(g.r,max(g.g,g.b)),lo=min(g.r,min(g.g,g.b));
  f+=mix(g,hi*uTint,smoothstep(.25,.9,lo)*.9)*uInj;
  o=vec4(min(f,vec3(8.)),1.);
}
"""

# The kicks push a wave outwards that bends everything it passes.
WAVES = """
uniform vec3 uW[5];
vec2 bent(vec2 p,out float sw){
  vec2 d=p-uC,q=p;float r=length(d);vec2 n=d/max(r,1.);sw=0.;
  for(int i=0;i<5;i++){float x=(r-uW[i].x)/uW[i].z,e=exp(-x*x);q-=n*uW[i].y*x*e*1.6;sw+=uW[i].y*exp(-x*x*14.);}
  return q;
}
// 0 where the title and the progress bar of the ring's screen are
uniform float uView;
float room(vec2 p){
  float ty=smoothstep(.73,.90,p.y/720.);vec2 tx=(p-vec2(140.,400.))/vec2(340.,270.);
  return mix(mix(1.,.15,ty)*(1.-.52*exp(-1.15*dot(tx,tx))),1.,uView);
}
"""

# ---------------------------------------------------------------------- SOFT

SOFT = COMMON + WAVES + """
layout(location=0) out vec4 o;
layout(location=1) out vec4 o1;
uniform sampler2D uFb,uBack0,uBack1;
uniform float uK,uE,uKal,uSpin,uHush,uChange,uGlow;
uniform vec3 uTint,uBase;uniform vec2 uAdj;
vec3 bic(sampler2D s,vec2 u,int l){
  vec2 z=vec2(textureSize(s,l)),p=u*z-.5,f=fract(p);p-=f;
  vec2 a=1.-f,w0=a*a*a/6.,w1=(4.-6.*f*f+3.*f*f*f)/6.,w3=f*f*f/6.,w2=1.-w0-w1-w3,g0=w0+w1,g1=w2+w3;
  vec2 h0=(p-.5+w1/g0)/z,h1=(p+1.5+w3/g1)/z;float L=float(l);
  return (textureLod(s,vec2(h0.x,h0.y),L).rgb*g0.x+textureLod(s,vec2(h1.x,h0.y),L).rgb*g1.x)*g0.y
        +(textureLod(s,vec2(h0.x,h1.y),L).rgb*g0.x+textureLod(s,vec2(h1.x,h1.y),L).rgb*g1.x)*g1.y;
}
void main(){
  vec2 p=here(),d=p-uC;float sw;vec2 q=bent(p,sw);
  // backdrop: the blurred cover, breathing with the kick
  vec2 bq=uC+(q-uC)*(1.-.05*uK*uE)+14.*vec2(sin(uT*.7+q.y*.008),cos(uT*.6+q.x*.007))*uE;
  vec2 bu=vec2(1.-(bq.x+120.)/1200.,1.-(bq.y+240.)/1200.);
  vec3 bk=mix(bic(uBack0,bu,0),bic(uBack1,bu,0),uChange);
  bk=mix(vec3(dot(bk,vec3(.3,.59,.11))),bk,uAdj.y)*uAdj.x*(1.+.28*uK*uE)*(1.-.55*uHush);
  float y=p.y/720.,gd=y<.45?mix(.10,.45,y/.45):y<.78?mix(.45,.88,(y-.45)/.33):mix(.88,.94,(y-.78)/.22);
  bk=mix(bk,uBase,gd);
  vec3 glow=vec3(0.),bl=vec3(0.);
  if(uGlow>.002){
    // flowing glow, optionally folded into a mandala
    vec3 fb=texture(uFb,uv(q)).rgb;
    if(uKal>.001){float a=atan(q.y-uC.y,q.x-uC.x)+uT*.35,s=TAU/12.;a=abs(mod(a,2.*s)-s);
      vec2 kq=uC+length(q-uC)*vec2(cos(a-uT*.2),sin(a-uT*.2));fb=mix(fb,max(fb*.55,texture(uFb,uv(kq)).rgb*1.15),uKal);}
    fb*=.40+.85*fb;
    // light rays: the glow, smeared away from the middle
    vec3 ry=vec3(0.);float wt=0.,j=fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
    for(int i=0;i<20;i++){float k=(float(i)+j)/20.,w=1.-k*.8;ry+=textureLod(uFb,uv(mix(q,uC,k*.46)),1.3).rgb*w;wt+=w;}
    ry/=wt;float an=atan(d.y,d.x);
    ry*=.35+1.5*n2(vec2(an*7.+uSpin,uT*.5))*n2(vec2(an*17.-uSpin*2.,uT*.7+4.))*1.7;
    bl=(bic(uFb,uv(q),2)*.42+bic(uFb,uv(q),3)*.34+bic(uFb,uv(q),5)*.42)*uGlow;
    glow=(fb*.95+ry*1.15)*uGlow;
  }
  float keep=room(p);
  o=vec4(bk+glow*keep,1.);
  o1=vec4(bl*keep,sw*.045*keep);
}
"""

# ---------------------------------------------------------------------- MAIN

MAIN = COMMON + WAVES + """
out vec4 o;
uniform sampler2D uSoft,uBloom,uGeo,uCov0,uCov1,uSpec;
uniform float uK,uRc,uCA,uKal,uFlare,uHush,uDir,uLive,uGlow;
uniform vec3 uTint;
uniform vec2 uCc;                           // middle of the cover
uniform float uTurn,uPush,uSide;            // its angle, and the change to the next cover
uniform float uRd,uDisc,uLamp,uRim;         // the record: radius, how visible, light

// The screen shows 1-exp(-x). This is the other way round, for pictures that
// should keep their colours.
vec3 keepcol(vec3 c){return -log(1.-min(c,vec3(1.))*.93)/1.12;}
float n1(float x){float i=floor(x),f=fract(x);f=f*f*(3.-2.*f);return mix(h(vec2(i,3.)),h(vec2(i+1.,3.)),f);}

vec2 turned(vec2 q){float c=cos(uTurn),s=sin(uTurn);return vec2(q.x*c+q.y*s,q.y*c-q.x*s);}
vec3 look(sampler2D t,vec2 q,float ca,float lod){
  q=turned(q);vec2 u=.5+.5*vec2(q.x,-q.y);vec2 k=u-.5;
  if(ca<.0005)return texture(t,u,lod).rgb;
  return vec3(texture(t,.5+k*(1.-ca),lod).r,texture(t,u,lod).g,texture(t,.5+k*(1.+ca),lod).b);
}
// The cover. A new one slides in over the old one, which gives way more slowly.
vec3 cover(vec2 q,float ca,float lod){
  if(uPush<=0.)return look(uCov0,q,ca,lod);
  if(uPush>=1.)return look(uCov1,q,ca,lod);
  float edge=1.-2.*uPush,x=q.x*uSide;
  vec3 a=look(uCov0,q+vec2(uSide*uPush*.7,0.),ca,lod),b=look(uCov1,q-vec2(uSide*2.*(1.-uPush),0.),ca,lod);
  a*=1.-.35*uPush-.45*exp(-max(edge-x,0.)*7.);
  return mix(a,b,smoothstep(-.006,.006,x-edge));
}

// The record: nearly black, with fine grooves that catch the light of a lamp.
// The lamp stays where it is while the record turns below it. How brightly a
// groove shines depends on the music: low notes near the label, high ones
// near the edge.
vec3 record(vec2 d,float r,float fine){
  float rho=r/uRd,an=atan(d.y,d.x);
  float groove=n1(r*.21)*.5+n1(r*.47+9.)*.5;
  float c=cos(an-uLamp+(groove-.5)*.10*fine+.035*sin(2.*(an-uTurn)));
  float streak=pow(max(c,0.),30.)+.55*pow(max(-c,0.),24.),wide=.34*pow(max(c,0.),5.)+.20*pow(max(-c,0.),5.);
  float lit=streak*mix(.62,.30+.72*groove,fine)+wide*mix(.75,.5+.5*groove,fine);
  float at=clamp((rho-.53)/.43,0.,1.),s=texture(uSpec,vec2(.02+.90*at,.5)).r;s*=s;
  vec3 col=vec3(.034,.034,.038)*(1.+.45*groove*fine)+vec3(.80,.87,1.)*lit*.215;
  col+=uTint*(streak*1.2+wide*1.1+.035)*s*.34*uLive;
  float gaps=0.;
  for(int i=0;i<5;i++){float x=(rho-(i==0?.915:i==1?.848:i==2?.764:i==3?.691:.614))*uRd/3.4;gaps+=exp(-x*x);}
  col*=1.-.62*gaps*fine;
  float inner=(rho-.532)*uRd/2.2,rim=(rho-.988)*uRd/2.4,lip=(rho-.968)*uRd/6.;
  col+=vec3(.9,.95,1.)*(exp(-inner*inner)*(.035+.16*wide)+exp(-rim*rim)*(.06+.55*wide+.35*streak))*fine;
  return col*(1.-.45*exp(-lip*lip)*fine);
}

void main(){
  vec2 p=here(),d=p-uC;float r=length(d);vec2 n=d/max(r,1.);float sw;vec2 q=bent(p,sw);
  float y=p.y/720.,keep=room(p);
  vec3 back=texture(uSoft,v).rgb;vec4 bloom=texture(uBloom,v);

  // The record's screen has its text at the bottom. Down there everything
  // gets blurred and dark.
  float blur=smoothstep(.56,.78,y)*uDisc,e=mix(1.6,42.,blur);
  vec2 dc=q-uCc;float rc=length(dc);
  if(uDisc>.002){
    float shade=.60*(1.-smoothstep(-60.,95.,length(dc-vec2(0.,24.))-uRd))+.30*(1.-smoothstep(-14.,20.,length(dc-vec2(0.,4.))-uRd));
    back*=1.-shade*uDisc;
    back+=uTint*uRim*exp(-max(rc-uRd,0.)/46.)*uDisc*(1.-blur);
    float m=(1.-smoothstep(uRd-e,uRd+e,rc))*uDisc;
    if(m>0.)back=mix(back,keepcol(record(dc,rc,1.-blur)*(1.-.45*blur)),m);
  }

  // the cover, split into colour channels on the hits
  vec2 cd=dc/uRc;float l=length(cd),m=1.-smoothstep(1.-e/uRc,1.+e*.4/uRc,l);
  if(m>0.){
    vec3 cv=cover(cd,uCA*.0032*(1.-uDisc),blur*4.5);
    cv*=mix(1.-.5*smoothstep(.78,1.,l),(1.-.30*smoothstep(.86,1.,l))*(1.-.45*smoothstep(.985,1.,l)),uDisc);
    cv*=(1.+.16*uK*uGlow)*(1.-.7*uHush)*(1.-.35*blur);
    back=mix(back,keepcol(cv),m);
  }
  vec3 col=back;

  if(uGlow>.002){
    float ty=smoothstep(.73,.90,y);vec2 tx=(p-vec2(140.,400.))/vec2(340.,270.);
    float lod=max(ty,exp(-1.15*dot(tx,tx))*.40)*5.4;vec2 ce=n*uCA*(.25+r/420.);
    vec3 g=vec3(textureLod(uGeo,uv(q+ce),lod).r,textureLod(uGeo,uv(q),lod).g,textureLod(uGeo,uv(q-ce),lod).b);
    if(lod>.4){float w=exp2(lod)*1.2;
      g=(g+textureLod(uGeo,uv(q+vec2(w,w*.4)),lod).rgb+textureLod(uGeo,uv(q+vec2(-w*.4,w)),lod).rgb+textureLod(uGeo,uv(q-vec2(w,w*.4)),lod).rgb+textureLod(uGeo,uv(q-vec2(-w*.4,w)),lod).rgb)/5.;}
    // second drop: the ring keeps echoing outward like a tunnel
    if(uKal>.001)for(int i=0;i<3;i++){float k=float(i)+fract(uT*1.17),sc=exp(.13+k*.26),a=k*.16*uDir,w=smoothstep(0.,.5,k)*(1.-k/3.)*.62*uKal;vec2 z=(q-uC)/sc;
      z=vec2(z.x*cos(a)-z.y*sin(a),z.x*sin(a)+z.y*cos(a));g+=textureLod(uGeo,uv(uC+z),max(lod,k*.8)).rgb*w*mix(vec3(1.),uTint*1.5,k/3.);}
    g*=1.45+1.5*smoothstep(.72,.95,min(g.r,min(g.g,g.b)));
    float ax=abs(d.x),fl=(exp(-abs(d.y)/1.7)+.16*exp(-abs(d.y)/11.))*exp(-max(ax-uRc,0.)/230.)*smoothstep(uRc*.98,uRc*1.25,ax);
    col+=bloom.rgb*mix(1.,.30,m);
    col+=(g+fl*uFlare*mix(vec3(1.),uTint,.55))*keep*uGlow+bloom.a*mix(vec3(1.),uTint,.7)*(1.-.7*m)*uGlow;
  }
  col=1.-exp(-col*1.12);
  col=max(mix(vec3(dot(col,vec3(.3,.59,.11))),col,1.+.22*(1.-m)),0.);
  col*=1.-.22*smoothstep(.55,1.25,length((p-vec2(480.,360.))/vec2(560.,430.)));
  float lum=dot(col,vec3(.3,.59,.11));col=mix(vec3(lum)*vec3(.86,.90,.96),col,uLive);   // grey while nothing plays
  o=vec4(col,1.);
}
"""

# Halves the picture to the size of the screen, top line first.
SHRINK = HEADER + """
in vec2 v;
out vec4 o;
uniform sampler2D src;
void main() { o = vec4(texture(src, vec2(v.x, 1. - v.y)).rgb, 1.); }
"""

# ---------------------------------------------------------------------- MEGA

# A big drop, and the last seconds before it. This takes the place of SHRINK
# and bends, breaks and multiplies the finished picture. See mega.py for what
# happens when.
MEGA = COMMON + """
out vec4 o;
uniform sampler2D src;
uniform float uRc,uPunch,uRoll,uSplit,uFlash,uNegative,uTunnel,uSpeed,uTwist,uFold,uSlice,uSeed,uPull,uStar,uShard,uTurnS,uBeat,uKeep,uTiles,uHue;
uniform vec2 uShake,uBlast;                 // the blast: radius, strength
uniform vec3 uHot,uTint,uTint2,uWave[4];    // the waves: radius, width, force
uniform vec2 uCen[26];                      // the pieces of the cover
const int N=26;
vec2 mir(vec2 u){return 1.-abs(1.-mod(u,2.));}
vec3 tap(vec2 p){return texture(src,mir(uv(p))).rgb;}
vec3 hue(vec3 c,float a){const vec3 k=vec3(.57735);float s=sin(a),z=cos(a);return c*z+cross(k,c)*s+k*dot(k,c)*(1.-z);}
vec2 rot(vec2 q,float a){float c=cos(a),s=sin(a);return vec2(q.x*c-q.y*s,q.x*s+q.y*c);}
// Which piece of the broken cover is here? Returns its place in the whole one.
bool piece(vec2 q,out vec2 from,out float edge){
  bool hit=false;
  for(int i=0;i<N;i++){
    vec2 c=uCen[i];float a=h(c*91.),b=h(c*57.+3.);
    vec2 x=rot(q-c-c*uShard*(1.1+2.1*a)-vec2(b-.5,a-.5)*uShard*.8,(b-.5)*uTurnS)/(1.+uShard*.35*a)+c;
    if(dot(x,x)>1.)continue;
    float mine=distance(x,c),other=9.;
    for(int j=0;j<N;j++)if(j!=i)other=min(other,distance(x,uCen[j]));
    if(mine>other)continue;
    hit=true;from=x;edge=other-mine;
  }
  return hit;
}
void main(){
  vec2 p=v*vec2(960.,720.);
  // slices of the picture jump to the side
  float s=floor(p.y/720.*11.+3.*h(vec2(uSeed,2.)));
  if(uSlice>.5&&h(vec2(s,uSeed+7.))>.42)p.x+=(h(vec2(s,uSeed))-.5)*2.*uSlice;
  // many small screens, every other one mirrored
  if(uTiles>1.5){vec2 t=(p/vec2(960.,720.)-.5)*uTiles+.5+vec2(uSpeed*.5,0.);p=mir(t)*vec2(960.,720.);}
  vec2 d=p+uShake-uC;
  d=rot(d,uRoll)/uPunch;
  float r=length(d);

  // sucked into the middle
  if(uPull>.001){d=rot(d,uPull*2.6*exp(-r/330.))*(1.+uPull*uPull*7.+uPull*.8*exp(-r/200.));r=length(d);}
  // folded into a mandala
  if(uFold>.5){float w=TAU/12.,a=atan(d.y,d.x)+uT*.9;a=abs(mod(a,2.*w)-w)-w*.5;d=r*vec2(-cos(a),sin(a));}
  // shockwaves bend what they pass
  vec2 n=d/max(r,1.);
  for(int i=0;i<4;i++){float x=(r-uWave[i].x)/uWave[i].y;d-=n*uWave[i].z*x*exp(-x*x);}

  // smeared away from the middle, each colour by a different amount
  vec3 col=vec3(0.);
  if(uSplit<.004)col=tap(uC+d);
  else{
    vec3 all=vec3(0.);
    for(int i=0;i<12;i++){float k=(float(i)+.5)/12.;vec3 w=max(vec3(1.-2.*k,1.-abs(2.*k-1.),2.*k-1.),.04);all+=w;col+=w*tap(uC+d*(1.+uSplit*(.35-k)));}
    col/=all;
  }
  if(uPull>.05){vec2 u=uv(uC+d);vec2 e=smoothstep(vec2(-.02),vec2(.05),u)*smoothstep(vec2(-.02),vec2(.05),1.-u);col*=mix(1.,e.x*e.y,smoothstep(.05,.35,uPull));}

  r=length(d);float an=atan(d.y,d.x),room=mix(uKeep,1.,smoothstep(250.,560.,p.x));
  // an endless spiral of covers that comes towards you
  if(uTunnel>.002&&r>uRc){
    const float LN=.62;float lr=log(r/uRc),x=lr/LN-uSpeed,ph=fract(x),k=floor(x);
    float a=an+uTwist*lr+k*.7+uSpeed*.5;
    vec3 t=tap(uC+uRc*.97*exp((ph-1.)*LN)*vec2(cos(a),sin(a)));
    t=pow(t,vec3(1.15))*smoothstep(0.,.10,ph)*(1.-smoothstep(.90,1.,ph));
    t+=mix(uTint,uTint2,fract(k*.5))*(exp(-pow((ph-.03)/.035,2.)))*(.9+1.4*uBeat);
    // and streaks of light with it
    float c=an*TAU*6.,cell=floor(c),f=h(vec2(mod(cell,237.),4.));
    float run=fract(lr*.55-uSpeed*(1.2+1.6*f)+f*9.);
    t+=mix(uHot,uTint2,f)*step(.62,f)*smoothstep(.72,1.,run)*(1.-pow(abs(fract(c)*2.-1.),2.))*(.6+uBeat);
    t=max(hue(t,uHue+k*.9+lr*.8),0.)*1.25;
    float in_=uTunnel*smoothstep(0.,.22,lr);
    t*=in_*room*(.70+.80*uBeat);
    // The rest gets darker, so that the tunnel stands out.
    col=1.-(1.-min(col*mix(1.,.34,in_),1.))*(1.-min(t,1.));
  }
  else if(uHue!=0.)col=mix(col,max(hue(col,uHue),0.),.55*uTunnel*uBeat);
  // the cover in pieces, and what was behind it
  if(uShard>.004&&r<uRc*4.5){
    vec2 q=d/uRc,from;float edge,l=length(q);
    if(l<1.)col=uHot*(1.5*exp(-l*l*3.2))+uTint*.8*exp(-l*1.4);
    if(piece(q,from,edge)){
      vec3 c=tap(uC+from*uRc*.985);
      col=c*(1.+.5*uShard)+uHot*(1.-smoothstep(.0,.05,edge))*.9*min(1.,uShard*4.);
    }
  }
  // the blast: a wall of light that runs over the screen
  if(uBlast.y>.003){float x=(r-uBlast.x);col+=(uHot*exp(-pow(x/46.,2.))*1.5+uTint*smoothstep(-420.,0.,x)*step(x,0.)*.75)*uBlast.y;}
  col+=uHot*uStar*(exp(-length(p-uC)/16.)*1.6+.55*exp(-length(p-uC)/70.)+.5*exp(-abs(p.y-uC.y)/3.)*exp(-abs(p.x-uC.x)/300.));
  col=mix(col,1.-min(col,1.),uNegative);
  col=mix(col,mix(uHot,vec3(1.),.7),uFlash);
  float lum=dot(col,vec3(.3,.59,.11));
  o=vec4(clamp(mix(vec3(lum),col,1.+.35*uTunnel),0.,1.),1.);
}
"""

# ---------------------------------------------------------------------- FLAT
#
# Everything on top of the big picture: one rectangle for each part, with its
# numbers in one line of a table. See paint.py for their meaning.

FLAT_VS = HEADER + """
uniform sampler2D uItems;
uniform int uFirst;
out vec2 at;
flat out vec4 box, tex, col, shape, more;
flat out int kind;
vec4 item(int k) { return texelFetch(uItems, ivec2(k, gl_InstanceID + uFirst), 0); }
void main() {
  box = item(0); tex = item(1); col = item(2); shape = item(3); more = item(4);
  kind = int(shape.w + .5);
  // Soft edges need some room.
  float room = kind == 0 ? 1. + 3. * shape.y : 1.;
  at = mix(box.xy - room, box.xy + box.zw + room, vec2(gl_VertexID & 1, gl_VertexID >> 1));
  gl_Position = vec4(at / vec2(160., 120.) - 1., 0., 1.);
}
"""

FLAT_FS = HEADER + """
in vec2 at;
flat in vec4 box, tex, col, shape, more;
flat in int kind;
out vec4 o;
uniform sampler2D uText, uLayer;
uniform sampler2DArray uArt, uBack;

// Distance to a box with round corners, negative inside.
float edge(vec2 p, vec2 size, float r) {
  vec2 q = abs(p) - size + r;
  return length(max(q, 0.)) + min(max(q.x, q.y), 0.) - r;
}

void main() {
  vec2 t = (at - box.xy) / box.zw;
  float a = col.a;
  if (kind == 1) {                              // text and icons
    vec4 s = texture(uText, (tex.xy + t * tex.zw) / vec2(textureSize(uText, 0)));
    if (more.z > 0.) {                          // wider than its place: soft ends
      vec2 in_ = vec2(at.x - more.x, more.y - at.x);
      a *= step(0., min(in_.x, in_.y));
      vec2 k = mix(vec2(1.), clamp(in_ / more.z, 0., 1.), shape.xy);
      a *= k.x * k.y;
    }
    o = vec4(s.rgb * col.rgb, s.a) * a;
    return;
  }
  if (kind == 7) {                              // a whole layer
    o = vec4(texelFetch(uLayer, ivec2(gl_FragCoord.xy), 0).rgb, 1.) * a;
    return;
  }
  float d = edge(at - box.xy - box.zw * .5, box.zw * .5, shape.x);
  vec3 c = col.rgb;
  if (kind == 0 && shape.y > 0.) {              // blurred: only the edge, or all of it
    a *= shape.z > 0. ? exp(-d * d / (shape.y * shape.y)) : 1. / (1. + exp(1.7 * d / shape.y));
  } else {
    a *= clamp(.5 - d, 0., 1.);
    if (kind == 0 && shape.z > 0.) a *= clamp(d + shape.z + .5, 0., 1.);    // only a frame
  }
  if (kind == 2) c *= textureLod(uArt, vec3(t, tex.x), log2(256. / box.z)).rgb;
  if (kind == 3) c *= texture(uBack, vec3(t, tex.x)).rgb;
  if (kind == 4 || kind == 5) {                 // from one strength to another, across or down
    float x = clamp(kind == 4 ? t.x : t.y, 0., 1.);
    a *= x < more.w ? mix(more.x, more.y, x / more.w) : mix(more.y, more.z, (x - more.w) / (1. - more.w));
  }
  if (kind == 6) a *= .12 + .22 * pow(clamp((at.y - 180.) / 60., 0., 1.), 1.6);     // spectrum
  o = vec4(c, 1.) * a;
}
"""
