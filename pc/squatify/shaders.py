"""Shaders of the big visualizer, taken over from the design.

FLOW and MAIN are the design's own code (VizBigFlowerBoy / VizBigSOS), with
one addition in MAIN: uLive drains the colour while nothing is playing.
Positions are in the design's 960 x 720 coordinates.
"""

HEADER = "#version 330\n"

COMMON = HEADER + """
precision highp float;
in vec2 v;
out vec4 o;
uniform vec2 uC;
uniform float uT;
float h(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
vec2 uv(vec2 q){return vec2(q.x/960.,1.-q.y/720.);}
"""

# Glow that keeps flowing outward and cools through the palette as it ages.
FLOW = COMMON + """
uniform sampler2D uPrev,uGeo;uniform float uZoom,uSwirl,uTurb,uInj;uniform vec3 uDecay,uTint;
vec2 curl(vec2 p){float e=.12;return vec2(n2(p+vec2(0,e))-n2(p-vec2(0,e)),n2(p-vec2(e,0))-n2(p+vec2(e,0)))/(2.*e);}
void main(){
  vec2 p=vec2(v.x,1.-v.y)*vec2(960.,720.),d=p-uC;float r=length(d);vec2 n=d/max(r,1.);
  vec2 vel=n*uZoom*(.55+r/260.)+vec2(-n.y,n.x)*uSwirl*(.35+r/300.);
  vel+=(curl(p/92.-n*uT*1.2+uT*.13)+.5*curl(p/38.+n*uT*.9))*uTurb;
  vec2 c=uv(p-vel),e=smoothstep(vec2(0.),vec2(.03),c)*smoothstep(vec2(0.),vec2(.03),1.-c);
  vec3 f=max(texture(uPrev,c).rgb*uDecay*mix(1.,e.x*e.y,step(uZoom,0.))-.0012,0.);
  vec3 g=texture(uGeo,v).rgb;float hi=max(g.r,max(g.g,g.b)),lo=min(g.r,min(g.g,g.b));
  f+=mix(g,hi*uTint,smoothstep(.25,.9,lo)*.9)*uInj;
  o=vec4(min(f,vec3(8.)),1.);
}
"""

# Backdrop, glow, light rays, cover art, bloom, tunnel and film grain.
MAIN = COMMON + """
uniform sampler2D uGeo,uFb,uBack,uCov;
uniform float uK,uE,uRc,uCA,uKal,uFlare,uGl,uGs,uSpin,uHush,uDir,uLive;
uniform vec3 uTint,uBase,uW[5];uniform vec2 uAdj;
vec3 bic(sampler2D s,vec2 u,int l){
  vec2 z=vec2(textureSize(s,l)),p=u*z-.5,f=fract(p);p-=f;
  vec2 a=1.-f,w0=a*a*a/6.,w1=(4.-6.*f*f+3.*f*f*f)/6.,w3=f*f*f/6.,w2=1.-w0-w1-w3,g0=w0+w1,g1=w2+w3;
  vec2 h0=(p-.5+w1/g0)/z,h1=(p+1.5+w3/g1)/z;float L=float(l);
  return (textureLod(s,vec2(h0.x,h0.y),L).rgb*g0.x+textureLod(s,vec2(h1.x,h0.y),L).rgb*g1.x)*g0.y
        +(textureLod(s,vec2(h0.x,h1.y),L).rgb*g0.x+textureLod(s,vec2(h1.x,h1.y),L).rgb*g1.x)*g1.y;
}
void main(){
  vec2 p=vec2(v.x,1.-v.y)*vec2(960.,720.);
  if(uGl>0.){float b=floor(p.y/26.)+floor(p.y/71.)*9.;p.x+=(h(vec2(b,uGs))-.5)*uGl*step(.5,h(vec2(b+3.7,uGs)));}
  vec2 d=p-uC;float r=length(d);vec2 n=d/max(r,1.),q=p;float sw=0.;
  for(int i=0;i<5;i++){float x=(r-uW[i].x)/uW[i].z,e=exp(-x*x);q-=n*uW[i].y*x*e*1.6;sw+=uW[i].y*exp(-x*x*14.);}
  // backdrop: the same blurred cover as the other screens, now breathing with the kick
  vec2 bq=uC+(q-uC)*(1.-.05*uK*uE)+14.*vec2(sin(uT*.7+q.y*.008),cos(uT*.6+q.x*.007))*uE;
  vec3 bk=bic(uBack,vec2(1.-(bq.x+120.)/1200.,1.-(bq.y+240.)/1200.),0);
  bk=mix(vec3(dot(bk,vec3(.3,.59,.11))),bk,uAdj.y)*uAdj.x*(1.+.28*uK*uE)*(1.-.55*uHush);
  float y=p.y/720.,gd=y<.45?mix(.10,.45,y/.45):y<.78?mix(.45,.88,(y-.45)/.33):mix(.88,.94,(y-.78)/.22);
  bk=mix(bk,uBase,gd);
  // flowing glow, optionally folded into a mandala
  vec3 fb=texture(uFb,uv(q)).rgb;
  if(uKal>.001){float a=atan(q.y-uC.y,q.x-uC.x)+uT*.35,s=6.2831853/12.;a=abs(mod(a,2.*s)-s);
    vec2 kq=uC+length(q-uC)*vec2(cos(a-uT*.2),sin(a-uT*.2));fb=mix(fb,max(fb*.55,texture(uFb,uv(kq)).rgb*1.15),uKal);}
  fb=fb*(.40+.85*fb);
  vec3 ry=vec3(0.);float j=h(gl_FragCoord.xy+floor(fract(uT)*60.)*7.),wt=0.;
  for(int i=0;i<14;i++){float k=(float(i)+j)/14.,w=1.-k*.8;ry+=textureLod(uFb,uv(mix(q,uC,k*.46)),1.).rgb*w;wt+=w;}
  ry/=wt;float an=atan(d.y,d.x);
  ry*=.35+1.5*n2(vec2(an*7.+uSpin,uT*.5))*n2(vec2(an*17.-uSpin*2.,uT*.7+4.))*1.7;
  vec3 bl=bic(uFb,uv(q),2)*.42+bic(uFb,uv(q),3)*.34+bic(uFb,uv(q),5)*.42;
  // cover art in the middle, split into colour channels on the hits
  vec2 cd=(q-uC)/uRc;float m=1.-smoothstep(1.-1.6/uRc,1.+.4/uRc,length(cd));
  float ca=uCA*.0032;vec3 cv=vec3(texture(uCov,.5+.5*vec2(cd.x,-cd.y)*(1.-ca)).r,texture(uCov,.5+.5*vec2(cd.x,-cd.y)).g,texture(uCov,.5+.5*vec2(cd.x,-cd.y)*(1.+ca)).b);
  cv*=(1.-.5*smoothstep(.78,1.,length(cd)))*(1.+.16*uK)*(1.-.7*uHush);cv=-log(1.-min(cv,vec3(1.))*.93)/1.12;
  float ty=smoothstep(.73,.90,y);vec2 tx=(p-vec2(140.,400.))/vec2(340.,270.);float near=exp(-1.15*dot(tx,tx));
  float lod=max(ty,near*.40)*5.4;vec2 ce=n*uCA*(.25+r/420.);
  vec3 g=vec3(textureLod(uGeo,uv(q+ce),lod).r,textureLod(uGeo,uv(q),lod).g,textureLod(uGeo,uv(q-ce),lod).b);
  if(lod>.4){float w=exp2(lod)*.8*960./float(textureSize(uGeo,0).x);
    g=(g+textureLod(uGeo,uv(q+vec2(w,w*.4)),lod).rgb+textureLod(uGeo,uv(q+vec2(-w*.4,w)),lod).rgb+textureLod(uGeo,uv(q-vec2(w,w*.4)),lod).rgb+textureLod(uGeo,uv(q-vec2(-w*.4,w)),lod).rgb)/5.;}
  // second drop: the ring keeps echoing outward like a tunnel
  if(uKal>.001)for(int i=0;i<3;i++){float k=float(i)+fract(uT*1.17),sc=exp(.13+k*.26),a=k*.16*uDir,w=smoothstep(0.,.5,k)*(1.-k/3.)*.62*uKal;vec2 e=(q-uC)/sc;
    e=vec2(e.x*cos(a)-e.y*sin(a),e.x*sin(a)+e.y*cos(a));g+=textureLod(uGeo,uv(uC+e),max(lod,k*.8)).rgb*w*mix(vec3(1.),uTint*1.5,k/3.);}
  g*=1.45+1.5*smoothstep(.72,.95,min(g.r,min(g.g,g.b)));
  float ax=abs(d.x),fl=(exp(-abs(d.y)/1.7)+.16*exp(-abs(d.y)/11.))*exp(-max(ax-uRc,0.)/230.)*smoothstep(uRc*.98,uRc*1.25,ax);
  float keep=mix(1.,.15,ty)*(1.-.52*near);                 // stay clear of the title and the bar
  vec3 back=bk+(fb*.95+ry*1.15)*keep;
  vec3 col=mix(back,cv,m);
  col+=(bl*mix(1.,.30,m)+g+fl*uFlare*mix(vec3(1.),uTint,.55)+sw*.045*mix(vec3(1.),uTint,.7)*(1.-.7*m))*keep;
  col=1.-exp(-col*1.12);
  col=max(mix(vec3(dot(col,vec3(.3,.59,.11))),col,1.+.22*(1.-m)),0.);
  col*=1.-.22*smoothstep(.55,1.25,length((p-vec2(480.,360.))/vec2(560.,430.)));
  float lum=dot(col,vec3(.3,.59,.11));col=mix(vec3(lum)*vec3(.86,.90,.96),col,uLive);   // added: grey while nothing plays
  col+=(h(gl_FragCoord.xy+floor(fract(uT)*60.)*11.)-.5)*.010;
  o=vec4(col,1.);
}
"""

QUAD_VS = HEADER + """
in vec2 a;
out vec2 v;
void main() { v = a * .5 + .5; gl_Position = vec4(a, 0., 1.); }
"""

# Coloured triangles in design coordinates: rings, bars, sparks, lightning.
SHAPE_VS = HEADER + """
in vec2 pos;
in vec4 col;
out vec4 c;
void main() { c = col; gl_Position = vec4(pos.x / 480. - 1., 1. - pos.y / 360., 0., 1.); }
"""

SHAPE_FS = HEADER + """
in vec4 c;
out vec4 o;
void main() { o = c; }
"""

# Halves the picture to the size of the screen, top line first.
SHRINK_FS = HEADER + """
in vec2 v;
out vec4 o;
uniform sampler2D src;
void main() { o = vec4(texture(src, vec2(v.x, 1. - v.y)).rgb, 1.); }
"""
