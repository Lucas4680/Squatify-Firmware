"""A sea at night. The ring stands on the horizon like a sun, with the cover
in it, and in front of it the title rises from the water, as high as houses.
Light falls between its letters, the kicks send waves across the sea, and the
snares are lightning. And then the camera rides through a breaking wave, with
the title in its wall and the sun at its end.
"""

import math

from ...motion import mix
from .base import Camera, Film, World

CODE = """
uniform float uSize,uHigh,uFlash;           // of the title: height of its letters, how far its middle is above the water
uniform vec3 uBolt;                         // direction of the lightning
uniform bool uInside;                       // of the breaking wave
const float DEEP=.16,SUN=.235;              // thickness of the title, size of the sun
#define SUNDIR normalize(vec3(0.,uInside?.045:.150,-1.))

float gT;
float sea(vec2 p,int n){
  float h=0.,a=.62,f=.17;mat2 m=rot(.9);vec2 q=p;
  for(int i=0;i<n;i++){float w=dot(q,vec2(.35,1.))*f+gT*(1.1+.45*float(i))+1.7*sin(q.x*f*.41+gT*.3);
    float c=1.-abs(sin(w));h+=a*(c*c*1.25-.45);q=m*q+3.1;f*=1.83;a*=.50;}
  return h*(.62+.5*uBass.x)+1.5*waves(length(p),25.,2.2,1.05);}

float words(vec2 p){return letters(vec2(p.x,p.y-uHigh)/uSize)*uSize;}

vec3 sky(vec3 d,bool direct){
  vec3 s=SUNDIR,x=normalize(cross(vec3(0,1,0),-s)),y=cross(-s,x);
  float z=dot(d,s),up=max(d.y,0.);
  vec3 c=mix(uDeep.rgb*.5,uDeep.rgb*.12,smoothstep(0.,.6,up));
  float near=exp(-max(0.,acos(clamp(z,-1.,1.))-SUN)*3.4);
  c+=mix(uPal[4].rgb,uTint.rgb,near)*near*(.16+.24*uKick.y)*exp(-up*1.4);
  // clouds, lit from below by the sun, and from inside by the lightning
  vec2 q=d.xz/(d.y+.16);vec4 f=fog4(vec3(q*.075+vec2(0.,gT*.006),.3)),g=fog4(vec3(q*.21-vec2(gT*.012,0.),.7));
  float cl=smoothstep(.42,.80,f.r*.72+g.g*.42)*smoothstep(.02,.16,d.y);
  float l=uFlash*exp(-6.*length(d-uBolt))*3.+uFlash*.25;
  c=mix(c,(uPal[5].rgb*.05+mix(uTint.rgb,uPal[2].rgb,g.r)*near*(.35+.9*uKick.y))*(1.3-g.g)+mix(uHot.rgb,uAccent.rgb,.3)*l*(.4+1.4*f.g),cl);
  if(direct){float st=h31(floor(d*170.));c+=uHot.rgb*step(.9975,st)*(1.-cl)*smoothstep(.1,.5,d.y)*.8;}
  if(z>0.){
    vec2 p=vec2(dot(d,x),dot(d,y))/z;float r=length(p)/SUN,a=abs(atan(p.x,-p.y))/PI,v=spec(a*.85);
    vec3 k=vec3(0.);
    if(r<1.)k=cover(p/SUN*.5+.5)*(1.25+1.5*uKick.x);
    float line=exp(-sq((r-1.02)/(direct?.020:.045)));
    k+=uHot.rgb*line*(direct?11.:6.)*(.5+.9*uKick.x);
    float bar=step(1.07,r)*smoothstep(1.10+.75*v*v+.02,1.10+.75*v*v,r)*smoothstep(.20,.30,abs(fract(a*48.)-.5));
    k+=pal(.15+.7*a)*(bar*(1.+4.*v)*(.6+uKick.x)+exp(-abs(r-1.05)*4.5)*1.1*(.4+uKick.x));
    c=mix(c,k,smoothstep(1.02,1.,r))+k*step(1.,r)*(1.-.6*cl);
  }
  return c;}

vec3 bolt(vec3 d){                          // the lightning itself
  if(uFlash<.02)return vec3(0.);
  vec3 x=normalize(cross(uBolt,vec3(0,1,0)));float s=dot(d,x),h=d.y;if(h<0.||h>.55||dot(d,uBolt)<.5)return vec3(0.);
  float w=0.,a=.05,f=7.;for(int i=0;i<5;i++){w+=a*(noise(vec2(h*f,uSnare.w*7.+float(i)*5.))*2.-1.);a*=.55;f*=2.1;}
  float e=abs(s-w);return uHot.rgb*(exp(-e*420.)*22.+exp(-e*45.)*1.1)*uFlash*smoothstep(.55,.35,h);}

float sunlit(vec3 p){                       // does light reach p between the letters?
  if(p.z<0.)return 1.;
  vec3 s=SUNDIR;vec2 q=p.xy+s.xy*(p.z/-s.z);return smoothstep(-.05,.25,words(q)/uSize*2.2+.10);}

vec3 stone(vec3 p,vec3 n,vec3 rd){          // the letters: black, with an edge of light
  float e=words(p.xy)/uSize;vec3 r=reflect(rd,n);
  vec3 c=sky(vec3(r.x,abs(r.y),r.z),false)*fresnel(max(0.,dot(n,-rd)),.05)*.8;
  float wet=smoothstep(2.6,.0,p.y);c*=1.+wet;
  if(n.z>.5){c+=mix(uHot.rgb,uTint.rgb,.35)*(exp(-sq((e+.030)/.0085))*(.55+5.*uKick.x)+exp(-abs(e+.03)*16.)*.16*(.3+uKick.x));}
  else c+=mix(uHot.rgb,uTint.rgb,.6)*(.05+.5*uKick.x)*max(0.,-n.z*.5+.5)*.8;
  return c;}

float hitWords(vec3 ro,vec3 rd,out vec3 n){
  float D=DEEP*uSize;n=vec3(0,0,1);
  vec2 b=hitBox(ro,rd,vec3(0.,uHigh,0.),vec3(uWords.x*.5*uSize+.3,.5*uSize+.3,D));if(b.y<0.)return -1.;
  float t=max(b.x,0.)+.001;
  for(int i=0;i<26;i++){vec3 p=ro+rd*t;float d=words(p.xy);
    if(d<.004*uSize){
      if(i==0&&b.x>0.)n=vec3(0.,0.,-sign(rd.z));
      else{vec2 e=vec2(.02*uSize,0.);n=normalize(vec3(words(p.xy+e)-words(p.xy-e),words(p.xy+e.yx)-words(p.xy-e.yx),1e-4));}
      return t;}
    t+=max(d/max(.05,length(rd.xy)),.01);if(t>b.y)return -1.;}
  return -1.;}

// The inside of a breaking wave: a tube along z, open on the right and at its
// end. Its middle is at 0, and the sea begins below on the right.
const vec2 TUBE=vec2(2.75,2.05);const float LONG=9.5;
float ripples(vec2 q){return .7*fog(vec3(q.x*.050,q.y*.19,.2))+.3*fog(vec3(q.x*.13,q.y*.53,.6));}
vec3 barrel(vec3 ro,vec3 rd){
  vec2 e=ro.xy/TUBE,f=rd.xy/TUBE;float a=dot(f,f),b=dot(e,f),s=(-b+sqrt(max(b*b-a*(dot(e,e)-1.),0.)))/max(a,1e-5);
  vec3 p=ro+rd*s;float ahead=-rd.z*s,w=atan(p.y/TUBE.y,p.x/TUBE.x);
  float sea_=-1.05+.45*(fog(vec3(p.z*.07,gT*.09,.5))-.5)+.05*sin(p.z*2.3-gT*2.);if(w<sea_)w+=TAU;    // from the sea on the right over the lip, all around
  sea_+=TAU;
  float lip=.42+.55*fog(vec3(p.z*.045,gT*.05,.3))+.10*sin(p.z*1.7+gT*3.),end=LONG+2.5*fog(vec3(w*.22,gT*.07,.8));
  vec3 c;
  if(w<lip||ahead>end){                     // out into the open
    if(rd.y<-.004){
      float k=(-1.9-ro.y)/rd.y;vec3 q=ro+rd*k,m=normalize(vec3(ripples(q.xz)-.5,.75,ripples(q.xz+9.)-.5)),r=reflect(rd,m);
      c=sky(vec3(r.x,abs(r.y)+.002,r.z),false)*fresnel(max(0.,dot(m,-rd)),.04)+uDeep.rgb*.1;}
    else c=sky(rd,true)+bolt(rd);
    // the water that falls from the lip
    float veil=smoothstep(.42,.72,fog(vec3(p.z*.35,w*.30+gT*.55,.1)))*smoothstep(.75,.0,lip-w)*step(ahead,end);
    c=mix(c,mix(uHot.rgb,uTint.rgb,.45)*(.30+.7*uKick.y),veil*.75);
    c+=uHot.rgb*exp(-abs(ahead-end)*2.5)*step(w,lip+9.)*.12*step(lip,w);
  }else{
    float k=(w-lip)/(sea_-lip);             // 0 at the lip, 1 where it begins
    vec2 q=vec2(w*2.35+gT*2.4,p.z);float h=ripples(q),dx=ripples(q+vec2(.10,0.))-h,dz=ripples(q+vec2(0.,.05))-h;
    vec3 n=-normalize(vec3(p.xy/(TUBE*TUBE),0.)),along=vec3(n.y,-n.x,0.);
    n=normalize(n+along*dx*5.+vec3(0,0,1)*dz*9.);
    vec3 r=reflect(rd,n);float F=fresnel(max(0.,dot(n,-rd)),.03),thin=exp(-3.*k);
    // light shines through where it is thin, and more of it towards the end
    c=mix(uDeep.rgb*.5,uTint.rgb*uTint.rgb*1.1,thin)*(.35+.9*uKick.y)*(.25+1.5*h);
    c+=mix(uTint.rgb,uSecond.rgb,.5+.5*sin(w*1.5))*(exp(-(end-ahead)*.55)*.9+.03)*(.4+.9*uKick.y);
    c+=mix(uHot.rgb,uTint.rgb,.6)*pow(clamp(1.-abs(h-.50)*9.,0.,1.),4.)*(.10+.55*uKick.y)*(.3+thin);   // lines of light in the water
    c+=sky(vec3(r.x,abs(r.y),r.z),false)*F;
    c=mix(c,mix(uHot.rgb,uTint.rgb,.25)*(.35+.6*uKick.y),(smoothstep(.62,.78,fog(vec3(q.x*.085,q.y*.16,.9)))*.35*smoothstep(.0,.3,k)+exp(-(w-lip)*11.)+exp(-(sea_-w)*5.)*(.4+h))*.8);  // foam
    // the title swims along in the wall on the left
    float size=2.3,wide=uWords.x+1.1;vec2 g=vec2(-(p.z-ro.z)-1.2*gT,p.y+.12)/size+vec2(dz,dx)*.9;g.x=mod(g.x,wide)-.5*wide;
    if(p.x<0.){float d=letters(g);c+=mix(uHot.rgb,uTint.rgb,.25)*(exp(-sq((d+.030)/.016))*(1.0+4.5*uKick.x)+smoothstep(.0,-.03,d)*(.10+.35*uKick.y)+exp(-abs(d)*12.)*.16);}
    c+=uHot.rgb*waves(ahead,13.,.55,1.3)*(.10+1.3*thin);
  }
  // spray, in layers that come towards the camera
  for(int i=0;i<4;i++){
    float z=mod(float(i)*2.3-uBass.z*2.2-gT*3.,9.2)+.4,k=z/max(-rd.z,.05);vec2 q=(ro.xy+rd.xy*k)*5.+float(i)*17.,o=floor(q),u=h22(o+floor((float(i)*2.3-uBass.z*2.2-gT*3.)/9.2)*7.);
    if(k<s&&u.x>.86)c+=mix(uHot.rgb,uTint.rgb,.3)*smoothstep(.10,.03,length(q-o-.25-.5*u.yx))*(.4+2.4*uKick.y)*smoothstep(9.,6.,z);}
  return c;}

vec3 world(vec3 ro,vec3 rd,float t){
  gT=t;if(uInside)return barrel(ro,rd);
  vec3 c,n;float far=260.,s=far;
  float w=hitWords(ro,rd,n);
  // the water
  float k=-1.;
  if(rd.y<.03){
    float x=ro.y>2.2&&rd.y<0.?(2.2-ro.y)/rd.y:0.;
    for(int i=0;i<44;i++){vec3 p=ro+rd*x;float h=p.y-sea(p.xz,x<30.?4:2);
      if(h<.0025*x+.004){k=x;break;}x+=max(h*.62,.02+.004*x);if(x>far||p.y>3.6&&rd.y>0.)break;}
    if(k<0.&&rd.y<-.004)k=min(far,-ro.y/rd.y);
  }
  if(w>0.&&(k<0.||w<k)){s=w;c=stone(ro+rd*w,n,rd);}
  else if(k>0.){
    s=k;vec3 p=ro+rd*k;float e=.03+.006*k,h=sea(p.xz,7);
    vec3 m=normalize(vec3(h-sea(p.xz+vec2(e,0.),7),e,h-sea(p.xz+vec2(0.,e),7)));
    m=normalize(mix(m,vec3(0,1,0),clamp(k*.006,0.,.75)));
    vec3 r=reflect(rd,m);r=normalize(r+vec3(.02,.09,.02)*(vec3(rnd(),rnd(),rnd())-.5)*min(1.,.25+k*.02));r.y=abs(r.y)+.002;
    float F=fresnel(max(0.,dot(m,-rd)),.03);
    vec3 l=sky(r,false)+bolt(r)*.5;
    if(p.z>0.&&r.z<0.){vec2 q=(p+r*(p.z/-r.z)).xy;float d=words(q)/uSize;           // the title in the water
      l=mix(l,mix(uHot.rgb,uTint.rgb,.35)*exp(-sq((d+.03)/.02))*(.3+2.5*uKick.x),smoothstep(.02,-.02,d));}
    c=l*F;
    // light goes through the crests of the waves
    c+=uTint.rgb*smoothstep(.1,1.7,h)*(.03+.16*uKick.y)*exp(-k*.02)+uDeep.rgb*.10;
    float foam=waves(length(p.xz),25.,1.0,1.4);c+=uHot.rgb*foam*.16*smoothstep(.25,.8,fog(vec3(p.xz*.23,gT*.05)));
  }else c=sky(rd,true)+bolt(rd);
  // haze, and the light in it: brighter towards the sun, dark behind the letters
  float to=max(0.,dot(rd,SUNDIR)),reach=min(s,70.),x=reach*rnd();
  float shaft=sunlit(ro+rd*x);
  vec3 mist=mix(uTint.rgb,coverSoft(vec2(.5)),.35)*(.05+1.5*pow(to,26.)+.30*pow(to,5.));
  c=mix(c,uDeep.rgb*.35,1.-exp(-min(s,200.)*.0045));
  c+=mist*shaft*(1.-exp(-reach*.020))*(.35+1.05*uKick.y);
  return c;
}
"""


class Sea(World):
    name = "sea"
    suits = dict(vocal=0.8, bright=0.4, half=0.3, calm=0.6, four=0.2)
    sort = "place"
    shots = 4
    orders = ((3, 0, 1, 2), (0, 3, 1, 2), (1, 3, 2, 0))
    film = Film(exposure=1.0, glow=0.18, spread=0.70, streak=0.20, vignette=0.40, vivid=1.12, contrast=0.35)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)

    def _size(self):
        """Height of the title, so that it fits next to the sun."""
        return min(18.0 / self.stage.letters.words[0], 9.5)

    def camera(self, s):
        kind = self.position(s)
        side = -1 if s.seed[2] < 0.5 else 1
        q, high = s.shot_t, self._size()
        swell = 0.35 * math.sin(s.t * 0.9) + 0.2 * math.sin(s.t * 1.7)
        if kind == 0:               # straight towards it, low over the water
            z = 34 - 3.2 * q - 1.4 * s.kick_slow
            return Camera(at=(side * 1.8 * math.sin(q * 0.4), 2.7 + swell, z), to=(0, 0.62 * high + 0.4, 0), fov=40,
                          roll=0.02 * side * math.sin(s.t * 0.8))
        if kind == 1:               # along the letters
            x = side * (11 - 2.4 * q)
            return Camera(at=(x, 2.2 + swell, 9.5), to=(x * 0.25, 0.62 * high, -4), fov=62, roll=0.09 * side)
        if kind == 2:               # comes down from above
            y = mix(16, 3.2, 1 - math.exp(-0.9 * q))
            return Camera(at=(side * 5.0, y, 27), to=(0, 0.5 * high, -2), fov=46, roll=-0.06 * side)
        z = -3.5 * s.travel         # through the breaking wave
        return Camera(at=(0.35 * math.sin(s.t * 1.1), -0.45 + 0.3 * math.sin(s.t * 1.6), z),
                      to=(-0.9 + 0.7 * math.sin(s.t * 0.8), 0.1, z - 6), fov=82, roll=0.16 + 0.16 * math.sin(s.t * 1.2))

    def draw(self, s):
        size = self._size()
        snare = s.music.snares[0] if s.music.snares else None
        flash, a = 0.0, 0.0
        if snare is not None and snare.dt < 0.6:
            # Two flashes shortly after each other.
            flash = snare.v * (math.exp(-snare.dt / 0.07) + 0.6 * math.exp(-((snare.dt - 0.13) / 0.04) ** 2))
            a = 0.55 * math.sin(snare.id * 12.9898)
            a += math.copysign(0.32, a)
        bolt = math.sin(a), 0.30, -math.cos(a)
        n = math.sqrt(sum(v * v for v in bolt))
        self.stage.draw(self.shader, uSize=size, uHigh=0.52 * size + 0.55 + 0.35 * s.kick - 0.02 * size,
                        uInside=self.position(s) == 3, uFlash=flash, uBolt=tuple(v / n for v in bolt))
