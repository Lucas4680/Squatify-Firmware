"""What the shaders of all worlds share: the numbers of the music, the camera,
random numbers, noise, shapes and light.

A world that is drawn with rays only has to say what a ray sees:

    vec3 world(vec3 ro, vec3 rd, float t)

ro is where the ray starts, rd its direction (length 1), t the time of the
world in seconds. The answer is light, without an upper limit: 1 is a white
wall, 20 is a lamp. RAYS then sends several rays through every pixel, each at
another moment while the shutter is open and through another place of the lens.
That gives soft edges, motion blur and depth of field all at once.

World space: x to the right, y up, z towards you, in whatever unit suits.
"""

VERSION = "#version 430\n"

# One table for all shaders, filled once per picture (see Stage in stage.py,
# which finds the places of the names by reading this text).
FRAME = """
layout(std140,binding=0) uniform Frame {
  vec4 uTime;     // time of the world (it can slow down and stop), seconds since the drop, length of this picture, its number
  vec4 uBeat;     // beats since the drop, since this scene began, since the last cut, and how far it is to the next beat 0..1
  vec4 uKick;     // strength now (a jump, then fading), the same but fading slowly, seconds since it, how many since the drop
  vec4 uSnare;    // the same for the snare
  vec4 uHat;      // the same for the hi-hat
  vec4 uBass;     // level 0..1, how much it wobbles, a distance that grows with the music and jumps ahead on every kick, its speed
  vec4 uMood;     // energy 0..1.2, how hard, how bright, how dark this music is 0..1
  vec4 uMore;     // the drums stumble 0..1, height of the melody 0..1, how clear it is 0..1, size of the drop 0..1
  vec4 uPal[6];   // the colours of the cover from bright to deep, as light
  vec4 uHot;      // nearly white
  vec4 uAccent;   // stands out against the others
  vec4 uTint;     // the main colour, bright and strong
  vec4 uSecond;   // another one that goes with it
  vec4 uDeep;     // for shadows and the night
  vec4 uSeed;     // four random numbers of this scene, 0..1
  vec4 uShot;     // number of the camera position, seconds since the cut, seconds since the scene began, how long the scene is in beats
  vec4 uCam0[4];  // the camera when the shutter opens: place, right, up, forward (w: the picture is 2w high at distance 1)
  vec4 uCam1[4];  // and when it closes
  vec4 uLens;     // radius of the lens, distance that is in focus, how long the shutter is open, brightness limit of one ray
  vec4 uView;     // width, height, rays per pixel, a random number for this picture
  vec4 uWords;    // the title: width (its height is 1), half the width and height that tWords covers, number of letters
  vec4 uLetters[48];  // each letter of the title: middle x, y, half its width, half its height
  vec4 uKicks[8]; // the last kicks, the newest first: seconds since, strength, a random number, -
  vec4 uSnares[4];
  vec4 uSpecRow;  // where the newest line of tSpec is, -, -, -
  vec4 uChord[3]; // how much of each of the 12 notes is sounding, C to B
};
layout(binding=0) uniform sampler2D tSpec;      // the spectrum, 64 bands, and what it was in the last 5 s
layout(binding=1) uniform sampler2D tCover;     // the album cover
layout(binding=2) uniform sampler2D tCoverSoft; // the same, only its colours
layout(binding=3) uniform sampler2D tWords;     // the title: distance to the edge of the letters
layout(binding=4) uniform sampler2D tScreen;    // the normal picture with its text, top line first
layout(binding=5) uniform sampler3D tNoise;     // noise that repeats after 1: soft, billowy, fine, another soft one
"""

BASICS = """
precision highp float;
const float PI=3.14159265,TAU=6.2831853;
"""

TOOLS = """
// ------------------------------------------------------------ random numbers
// Always the same for the same input.
float h11(float p){p=fract(p*.1031);p*=p+33.33;p*=p+p;return fract(p);}
float h21(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
float h31(vec3 p){p=fract(p*.1031);p+=dot(p,p.zyx+31.32);return fract((p.x+p.y)*p.z);}
vec2 h12(float p){vec3 q=fract(vec3(p)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xx+q.yz)*q.zy);}
vec2 h22(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xx+q.yz)*q.zy);}
vec3 h13(float p){vec3 q=fract(vec3(p)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xxy+q.yzz)*q.zyx);}
vec3 h23(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));q+=dot(q,q.yxz+33.33);return fract((q.xxy+q.yzz)*q.zyx);}
vec3 h33(vec3 p){p=fract(p*vec3(.1031,.1030,.0973));p+=dot(p,p.yxz+33.33);return fract((p.xxy+p.yxx)*p.zyx);}
// A new one every time, for this ray.
uint seed;
uint pcg(){uint s=seed;seed=s*747796405u+2891336453u;uint w=((s>>((s>>28u)+4u))^s)*277803737u;return (w>>22u)^w;}
float rnd(){return float(pcg())*2.3283064365387e-10;}
vec2 rnd2(){return vec2(rnd(),rnd());}

// --------------------------------------------------------------------- noise
float noise(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
  return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
float noise(vec3 p){vec3 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);
  return mix(mix(mix(h31(i),h31(i+vec3(1,0,0)),f.x),mix(h31(i+vec3(0,1,0)),h31(i+vec3(1,1,0)),f.x),f.y),
             mix(mix(h31(i+vec3(0,0,1)),h31(i+vec3(1,0,1)),f.x),mix(h31(i+vec3(0,1,1)),h31(i+vec3(1,1,1)),f.x),f.y),f.z);}
float fbm(vec2 p){float a=.5,s=0.;for(int i=0;i<5;i++){s+=a*noise(p);p=mat2(1.6,1.2,-1.2,1.6)*p+7.1;a*=.5;}return s;}
float fbm(vec3 p){float a=.5,s=0.;for(int i=0;i<4;i++){s+=a*noise(p);p=p*2.03+vec3(3.1,7.7,1.3);a*=.5;}return s;}
// From the prepared volume: quick, good for fog and clouds. About 0..1.
float fog(vec3 p){return textureLod(tNoise,p,0.).r;}
vec4 fog4(vec3 p){return textureLod(tNoise,p,0.);}
// A flow without beginning or end, for smoke and particles.
vec3 swirl(vec3 p){const vec2 e=vec2(.02,0.);vec3 q=p+vec3(.31,.17,.53),s=p+vec3(.71,.43,.11);
#define STEP(P,E) (fog(P+E)-fog(P-E))
  return 3.*vec3(STEP(s,e.yxy)-STEP(q,e.yyx),STEP(p,e.yyx)-STEP(s,e.xyy),STEP(q,e.xyy)-STEP(p,e.yxy));}

// -------------------------------------------------------------------- turning
mat2 rot(float a){float c=cos(a),s=sin(a);return mat2(c,s,-s,c);}
vec3 about(vec3 p,vec3 n,float a){return mix(dot(n,p)*n,p,cos(a))+cross(n,p)*sin(a);}   // around the axis n
float sq(float x){return x*x;}
float smin(float a,float b,float k){float h=max(k-abs(a-b),0.)/k;return min(a,b)-h*h*k*.25;}   // melted together
float smax(float a,float b,float k){return -smin(-a,-b,k);}
vec2 fold(vec2 p,float n){float a=PI/n,w=atan(p.y,p.x);w=abs(mod(w+a,2.*a)-a);return length(p)*vec2(cos(w),sin(w));}  // n mirrors
float turnto(vec2 p,float n,out float id){float a=atan(p.y,p.x)/TAU*n;id=mod(floor(a+.5),n);return (a-floor(a+.5))/n*TAU;}

// --------------------------------------- shapes: distance to them, minus inside
float box(vec3 p,vec3 b){vec3 q=abs(p)-b;return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.);}
float box(vec2 p,vec2 b){vec2 q=abs(p)-b;return length(max(q,0.))+min(max(q.x,q.y),0.);}
float torus(vec3 p,float R,float r){return length(vec2(length(p.xy)-R,p.z))-r;}         // facing z
float stick(vec3 p,vec3 a,vec3 b,float r){vec3 q=p-a,d=b-a;return length(q-d*clamp(dot(q,d)/dot(d,d),0.,1.))-r;}
float tube(vec3 p,float r,float h){vec2 d=abs(vec2(length(p.xz),p.y))-vec2(r,h);return min(max(d.x,d.y),0.)+length(max(d,0.));}

// ------------------------------------------------- where a ray meets a shape
// The distance, or -1. For box and ball: x is where it goes in, y where it leaves.
float hitPlane(vec3 ro,vec3 rd,vec3 n,float d){float a=dot(rd,n);return abs(a)<1e-5?-1.:-(dot(ro,n)-d)/a;}
vec2 hitBall(vec3 ro,vec3 rd,vec3 c,float r){vec3 q=ro-c;float b=dot(q,rd),h=b*b-dot(q,q)+r*r;if(h<0.)return vec2(-1.);h=sqrt(h);return vec2(-b-h,-b+h);}
vec2 hitBox(vec3 ro,vec3 rd,vec3 c,vec3 b){vec3 m=1./rd,n=m*(ro-c),k=abs(m)*b,a=-n-k,z=-n+k;
  float s=max(max(a.x,a.y),a.z),e=min(min(z.x,z.y),z.z);return s>e||e<0.?vec2(-1.):vec2(s,e);}

// --------------------------------------------------------------------- light
vec3 pal(float x){x=clamp(x,0.,1.)*5.;int i=int(min(x,4.));return mix(uPal[i].rgb,uPal[i+1].rgb,smoothstep(0.,1.,x-float(i)));}  // 0 bright, 1 deep
vec3 blaze(float x){x=max(x,0.);return mix(pal(1.-x),uHot.rgb,smoothstep(.75,1.5,x))*x*x*3.5;}   // glowing: 0 dark, 1 hot, more is white
float luma(vec3 c){return dot(c,vec3(.2126,.7152,.0722));}
vec3 vivid(vec3 c,float s){return max(mix(vec3(luma(c)),c,s),0.);}
vec3 hue(vec3 c,float a){const vec3 k=vec3(.57735);return max(c*cos(a)+cross(k,c)*sin(a)+k*dot(k,c)*(1.-cos(a)),0.);}
float fresnel(float c,float f0){return f0+(1.-f0)*pow(clamp(1.-c,0.,1.),5.);}
vec3 frame(vec3 n,vec3 d){float s=n.z<0.?-1.:1.,a=-1./(s+n.z),b=n.x*n.y*a;          // d seen from a surface facing n
  return d.x*vec3(1.+s*n.x*n.x*a,s*b,-s*n.x)+d.y*vec3(b,s+n.y*n.y*a,-n.y)+d.z*n;}
vec3 scatter(vec3 n){vec2 u=rnd2();float r=sqrt(u.x),a=TAU*u.y;return frame(n,vec3(r*cos(a),r*sin(a),sqrt(max(0.,1.-u.x))));} // off a matt surface
vec3 gloss(vec3 d,vec3 n,float rough){              // off a shiny one; rough 0 is a mirror
  if(rough<.002)return reflect(d,n);
  vec2 u=rnd2();float a=rough*rough,c=sqrt((1.-u.x)/(1.+(a*a-1.)*u.x)),s=sqrt(max(0.,1.-c*c)),f=TAU*u.y;
  vec3 h=frame(n,vec3(s*cos(f),s*sin(f),c)),r=reflect(d,h);return dot(r,n)>0.?r:reflect(d,n);}
vec3 onBall(){vec2 u=rnd2();float z=1.-2.*u.x,r=sqrt(max(0.,1.-z*z));return vec3(r*cos(TAU*u.y),r*sin(TAU*u.y),z);}

// ----------------------------------------------------------------- the music
float spec(float x){return textureLod(tSpec,vec2(.008+x*.984,uSpecRow.x),0.).r;}                     // x: 0 bass, 1 treble
float specAgo(float x,float s){return textureLod(tSpec,vec2(.008+x*.984,uSpecRow.x-min(s,4.9)*.1953125),0.).r;}   // s seconds ago
float waves(float d,float speed,float wide,float fall){        // rings that run away from every kick, d: distance from its place
  float s=0.;for(int i=0;i<8;i++){float a=uKicks[i].x;if(a>3.)break;s+=uKicks[i].y*exp(-fall*a-sq((d-speed*a)/wide));}return s;}

// ----------------------------------------------------- the cover and the title
vec3 cover(vec2 u){return pow(texture(tCover,u).rgb,vec3(2.2));}                 // u: 0..1 from the lower left
vec3 coverLod(vec2 u,float l){return pow(textureLod(tCover,u,l).rgb,vec3(2.2));} // l: 0 sharp, 9 a single colour
vec3 coverSoft(vec2 u){return pow(textureLod(tCoverSoft,u,0.).rgb,vec3(2.2));}
vec3 screen(vec2 u){return pow(textureLod(tScreen,vec2(u.x,1.-u.y),0.).rgb,vec3(2.2));}
// Distance to the letters. The title is 1 high and uWords.x wide, its middle is at 0.
float letters(vec2 p){vec2 h=uWords.yz,q=clamp(p,-h,h);return textureLod(tWords,q/(2.*h)+.5,0.).r+length(p-q);}
float letters(vec3 p,float deep){vec2 w=vec2(letters(p.xy),abs(p.z)-deep);return min(max(w.x,w.y),0.)+length(max(w,0.));}
// Only letter number i, moved to the middle.
float letter(int i,vec2 p){vec4 b=uLetters[i];vec2 q=abs(p)-b.zw-.012;
  return max(letters(p+b.xy),length(max(q,0.))+min(max(q.x,q.y),0.));}
float letter(int i,vec3 p,float deep){vec2 w=vec2(letter(i,p.xy),abs(p.z)-deep);return min(max(w.x,w.y),0.)+length(max(w,0.));}
"""

LOOK = """
// ------------------------------------------------------------------- the camera
// Ray number i of n through the pixel at px.
void look(vec2 px,int i,int n,out vec3 ro,out vec3 rd,out float t){
  float k=fract(52.9829189*fract(dot(px,vec2(.06711056,.00583715)))+uView.w);     // evenly spread between neighbours
  float s=(float(i)+k)/float(n);
  vec2 j=fract(vec2(.7548777,.5698403)*(float(i)+k*7.)+vec2(k,fract(k*17.)));
  vec2 q=(px-.5+j)*2./uView.xy-1.;q.x*=uView.x/uView.y;
  vec3 r=mix(uCam0[1].xyz,uCam1[1].xyz,s),u=mix(uCam0[2].xyz,uCam1[2].xyz,s),f=mix(uCam0[3].xyz,uCam1[3].xyz,s);
  float w=mix(uCam0[3].w,uCam1[3].w,s);
  ro=mix(uCam0[0].xyz,uCam1[0].xyz,s);rd=normalize(f+w*(q.x*r+q.y*u));
  if(uLens.x>0.){vec2 l=fract(vec2(.7548777,.5698403)*(float(i)*3.+k*31.)+k);l=sqrt(l.x)*vec2(cos(TAU*l.y),sin(TAU*l.y))*uLens.x;
    vec3 a=ro+rd*uLens.y/dot(rd,normalize(f));ro+=r*l.x+u*l.y;rd=normalize(a-ro);}
  t=uTime.x-uLens.z*(1.-s);
  seed=uint(px.x)*1973u+uint(px.y)*9277u*uint(uView.x)+uint(i)*26699u+uint(uTime.w)*1000003u;pcg();pcg();
}
"""

# Sends the rays of a world. Goes below its own code.
RAYS = LOOK + """
out vec4 o;
void main(){
  vec3 all=vec3(0.);int n=int(uView.z);
  for(int i=0;i<n;i++){
    vec3 ro,rd;float t;look(gl_FragCoord.xy,i,n,ro,rd,t);
    vec3 c=world(ro,rd,t);
    if(dot(c,vec3(1.))<1e7)all+=min(c,vec3(uLens.w));      // not for numbers that are broken
  }
  o=vec4(all/float(n),1.);
}
"""

FULL_VS = VERSION + """
in vec2 a;
out vec2 v;
void main(){v=a*.5+.5;gl_Position=vec4(a,0.,1.);}
"""

HEAD = VERSION + BASICS + FRAME + TOOLS      # for shaders of any kind


def rays(code):
    """The fragment shader of a world made of rays."""
    return HEAD + code + RAYS


def filter(code):
    """A fragment shader that works on finished pictures. v is the place, 0 to
    1 from the lower left."""
    return VERSION + BASICS + "in vec2 v;\n" + code
