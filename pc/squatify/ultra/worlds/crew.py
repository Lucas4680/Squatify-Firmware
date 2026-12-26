"""The speaker has grown arms and legs, and dances. It has brought friends.

A studio like in a pop video: one strong colour that changes with the music,
the title as large as the wall, and a crew in perfect step. On their screens
is a face or the cover. Every bar they do another dance.

The dances are written down as poses, one for every beat or half beat. Knees
and elbows find their own place.
"""

import math

import numpy as np

from ...motion import clamp, mix, smooth
from .base import Camera, Film, World

ARM, LEG = (0.50, 0.48), (0.60, 0.60)
CODE = """
uniform vec3 uJ0[17],uJ1[17];                   // the joints when the shutter opens, and when it closes
uniform mat3 uHead0,uHead1;
uniform int uForm;                              // 0 a wedge, 1 heads together around the camera, 2 an army
uniform vec4 uFace;                             // 0 the cover 1 a face, eyes open, sunglasses on, how wide the mouth is open
uniform vec3 uWall,uPaint;                      // colour of the studio, and what is painted on it
uniform vec2 uTitle;                            // size of the title on the wall, and how high it is
const float STEP=2.05;
vec3 J[17];mat3 Hd;

void pose(float s){for(int i=0;i<17;i++)J[i]=mix(uJ0[i],uJ1[i],s);
  vec3 a=normalize(mix(uHead0[0],uHead1[0],s)),b=mix(uHead0[1],uHead1[1],s);b=normalize(b-a*dot(a,b));Hd=mat3(a,b,cross(a,b));}

// The nearest dancer: the place as seen by them, and how far it is to the next one's.
vec3 whose(vec3 p,out float edge){
  if(uForm==1){float id,a=turnto(p.zx,5.,id),r=length(p.xz);edge=r*sin(max(0.,PI/5.-abs(a)));return vec3(-r*sin(a),p.y,2.04-r*cos(a));}
  if(uForm==2){vec2 i=floor(p.xz/vec2(STEP,2.3)+.5);i.y=min(i.y,0.);i.x=clamp(i.x,-7.,7.);vec2 q=p.xz-i*vec2(STEP,2.3);
    edge=min(STEP*.5-abs(q.x),i.y<0.||q.y<0.?1.15-abs(q.y):9.)+.12;return vec3(q.x,p.y,q.y);}
  float i=clamp(floor(p.x/STEP+.5),-2.,2.),x=p.x-i*STEP;edge=(abs(i)>1.5&&x*i>0.?9.:STEP*.5-abs(x))+.12;
  return vec3(i<-.5?-x:x,p.y,p.z+abs(i)*1.25);}

// Distance and what it is: 0 suit, 1 gloves and shoes, 2 case, 3 screen, 4 buttons and knob
vec2 dancer(vec3 q){
  float b=length(vec3(q.x,max(0.,abs(q.y-1.75)-1.1),q.z))-1.0;if(b>.5)return vec2(b,0.);
  float y=q.y-J[0].y,legs=1e3;vec2 o=vec2(1e3,0.);                                     // y: above the hips
  if(y>.45)o.x=y-.10;                                                                  // too far from the legs to matter
  else{
    legs=min(stick(q,J[13],J[9],.095),stick(q,J[14],J[11],.095));
    o.x=min(stick(q,J[9],J[10],.075),stick(q,J[11],J[12],.075));
    if(y<-.35)for(int i=0;i<2;i++){                                                    // heavy shoes
      vec3 a=J[10+2*i],t=J[15+i];float f=smin(stick(q,a+vec3(0.,-.01,0.),t,.105),length(q-a)-.125,.08);
      vec3 u=normalize(cross(cross(t-a,vec3(0,1,0)),t-a));f=max(f,-dot(q-a,u)-.105);
      if(f<o.x)o=vec2(f,1.);}
  }
  if(y<-.65){o.x=min(o.x,min(legs,-.45-y));return o;}                                  // the same for the rest
  float d=stick(q,J[0],J[1],.150);
  d=smin(d,length((q-J[1])*vec3(.75,1.15,1.))-.165,.12);                               // shoulders
  d=smin(d,min(stick(q,J[3],J[4],.072),stick(q,J[6],J[7],.072)),.07);
  if(y<.45)d=smin(d,legs,.08);
  d=min(d,min(stick(q,J[4],J[5],.062),stick(q,J[7],J[8],.062)));
  d=min(d,stick(q,J[1],J[2],.06));
  if(d<o.x)o=vec2(d,0.);
  for(int i=0;i<2;i++){vec3 h=J[5+3*i],e=J[4+3*i],n=normalize(h-e),c=h+n*.07;          // gloves like in old cartoons
    float g=length(q-c);if(g>.5){o.x=min(o.x,g-.25);continue;}
    g-=.125;vec3 s=normalize(cross(n,vec3(.2,.1,1.)));
    g=smin(g,stick(q,c,c+n*.17+s*.075,.042),.03);g=smin(g,stick(q,c,c+n*.19,.044),.03);g=smin(g,stick(q,c,c+n*.17-s*.075,.042),.03);
    g=smin(g,stick(q,c,c+n*.05+s*(i==0?.17:-.17),.042),.03);
    g=min(g,length(vec2(length((q-h+n*.03)-n*dot(q-h+n*.03,n))-.085,dot(q-h+n*.03,n)))-.028);
    if(g<o.x)o=vec2(g,1.);}
  // the head
  vec3 h=(q-J[2])*Hd;float c=box(h,vec3(.60,.42,.30)-.075)-.075;
  if(c<.4){
    float w=box(h.xy-vec2(.10,0.),vec2(.385,.285))-.02;c=smax(c,-max(w,abs(h.z-.31)-.035),.02);
    if(c<o.x)o=vec2(c,2.);
    float s=max(w-.01,abs(h.z-.262)-.015);if(s<o.x)o=vec2(s,3.);
    float i=clamp(floor(h.y/.13+2.),0.,3.);s=tube((h-vec3(-.445,(i-1.5)*.13,.30)).xzy,.040,.018)-.01;
    s=min(s,tube(h-vec3(.36,.47,0.),.125,.06)-.012);
    i=clamp(floor((h.x+.55)/.16),0.,2.);s=min(s,tube(h-vec3(-.47+i*.16,.425,0.),.05,.015)-.01);
    if(s<o.x)o=vec2(s,4.);}
  else o.x=min(o.x,c);
  return o;}
vec2 map(vec3 p){float e;vec3 q=whose(p,e);vec2 d=dancer(q);
  if(uForm==1){                                 // so close together that a head may be on the neighbour's side
    if(e>.42){d.x=min(d.x,e);return d;}
    float r=length(p.xz),a=atan(-q.x,2.04-q.z);a-=(a<0.?-1.:1.)*2.*PI/5.;vec2 f=dancer(vec3(-r*sin(a),p.y,2.04-r*cos(a)));return f.x<d.x?f:d;}
  d.x=min(d.x,e);return d;}
float near(vec3 p){float e;vec3 q=whose(p,e);return dancer(q).x;}
vec3 normal(vec3 p){vec2 e=vec2(.0025,-.0025);
  return normalize(e.xyy*map(p+e.xyy).x+e.yyx*map(p+e.yyx).x+e.yxy*map(p+e.yxy).x+e.xxx*map(p+e.xxx).x);}
float march(vec3 ro,vec3 rd,int most,float far,out float id){
  float t=.02;id=-1.;
  // everybody is below the height of 3.9
  if(ro.y>3.9){if(rd.y>=0.)return -1.;t=(3.9-ro.y)/rd.y;}
  if(rd.y<0.)far=min(far,-ro.y/rd.y);else if(rd.y>0.)far=min(far,(3.9-ro.y)/rd.y);
  for(int i=0;i<most;i++){vec2 h=map(ro+rd*t);if(h.x<.0012*t){id=h.y;return t;}t+=h.x*.92;if(t>far)break;}
  return -1.;}

vec3 face(vec2 p){                              // p: -4/3..4/3, -1..1
  vec3 ink=uHot.rgb*2.6,c=uDeep.rgb*.8+uWall*.02;
  vec2 q=p-vec2(.10*sin(floor(uBeat.x)*1.7),.0);
  float e=box(vec2(abs(q.x)-.45,q.y-.18),vec2(.055,max(.0,.24*uFace.y)))-.055;
  float r=length(q-vec2(0.,.05)),m;
  if(uFace.w>.18)m=box(q+vec2(0.,.45),vec2(.22,.20*uFace.w))-.08;
  else m=max(abs(r-.62)-.05,q.y+.28);
  c=mix(ink,c,smoothstep(0.,.03,min(e,m)));
  if(uFace.z>0.){                               // sunglasses made of large pixels
    vec2 g=p-vec2(0.,mix(1.9,.22,uFace.z));vec2 k=(floor(g/.085)+.5)*.085;float x=abs(k.x);
    bool on=abs(k.y-.20)<.05&&x<.98||x>.10&&x<.86&&k.y<.21&&k.y>-.26+.10*step(.62,abs(x-.48)*2.)||x<.2&&abs(k.y-.10)<.06;
    if(on)c=vec3(.004)+uHot.rgb*step(abs(k.x-k.y*1.-.62*sign(k.x)+.2),.05)*step(k.y,.12)*step(-.18,k.y)*1.1;}
  return c;}

vec3 studio(vec3 ro,vec3 rd,bool seen){         // a wall without corners
  if(uForm==1){                                 // the ceiling, with rays that turn
    vec2 q=rd.xz/max(.05,rd.y);float a=atan(q.x,q.y)+.35*uTime.x,r=length(q);
    vec3 c=uWall*(1.+.25*uKick.x);
    c=mix(c,uPaint*(1.+.4*uKick.x),smoothstep(-.06,.06,sin(a*10.))*smoothstep(.10,.16,r)*.55);
    return c*mix(.45,1.,smoothstep(2.4,.5,r));}
  float g=smoothstep(-.35,.75,rd.y);
  vec3 c=uWall*mix(1.05,.62,g)*(1.+.25*uKick.x);
  if(rd.z<-.02){float t=(-5.6-ro.z)/rd.z;vec2 p=(ro+rd*t).xy;
    if(t>0.&&p.y>-.05){
      float d=letters((p-vec2(0.,uTitle.y))/uTitle.x)*uTitle.x;
      c=mix(c,uPaint*(1.+.5*uKick.x),smoothstep(.03,-.03,d)*(seen?1.:.6));}}
  return c;}
vec3 lamps(vec3 d){                             // soft lights above and at the sides, for what is shiny
  float a=smoothstep(.70,.80,dot(d,normalize(vec3(.35,.85,.45)))),b=smoothstep(.06,.0,box(vec2(atan(d.x,d.z)+1.25,d.y-.25),vec2(.10,.5)));
  return uHot.rgb*(a*1.5+b*1.1)*(.8+.7*uKick.x);}

vec3 shade(vec3 p,vec3 rd,float id){
  float e;vec3 q=whose(p,e),n=normal(p),r=reflect(rd,n);float c=max(0.,dot(n,-rd));
  float ao=clamp(.35+near(p+n*.14)/.14*.65,0.,1.)*mix(.55,1.,smoothstep(0.,.8,p.y));
  float key=max(0.,dot(n,normalize(vec3(.35,.85,.55)))),fill=.5+.5*n.y;if(uForm==1)key=max(key,.75*c);
  vec3 k=id==1.?vec3(.86):id==2.?vec3(.030,.031,.036):id==4.?vec3(.022):vec3(.007);
  vec3 o=k*(key*1.15*(.85+.5*uKick.x)+uWall*(.30+.25*fill)*1.2)*ao;
  float F=fresnel(c,id==1.?.03:.045);
  o+=(lamps(r)*(id==0.?.8:.6)+studio(p,r,false)*.9)*F*ao*(id==1.?.4:1.);
  if(id==3.){vec3 h=(q-J[2])*Hd;vec2 u=(h.xy-vec2(.10,0.))/vec2(.385,.285);
    vec3 l=uFace.x>.5?face(u*vec2(4./3.,1.)):cover(clamp(vec2(u.x*4./3.,u.y)*.5+.5,vec2(0.),vec2(1.)))*step(abs(u.x),.75)*1.5;
    o=l*(1.+.5*uKick.x)+lamps(r)*F*.6;}
  if(id==2.){vec3 h=(q-J[2])*Hd;o+=uAccent.rgb*5.*smoothstep(.022,.015,length(h.xy-vec2(-.445,-.335)))*step(.25,h.z)*(.3+uKick.x);}
  return o;}

vec3 world(vec3 ro,vec3 rd,float t){
  pose(uLens.z>1e-4?clamp(1.-(uTime.x-t)/uLens.z,0.,1.):1.);
  float id,s=march(ro,rd,110,40.,id);
  vec3 air=uWall*.95;
  if(s>0.)return mix(shade(ro+rd*s,rd,id),air,uForm==2?1.-exp(-max(0.,s-6.)*.055):0.);
  if(rd.y<-.002){
    float f=-ro.y/rd.y;vec3 p=ro+rd*f;
    // the floor: the colour of the wall, shadows, a little shine, and rings that run away from the kicks
    vec3 c=uWall*1.05*(1.+.25*uKick.x);
    float a=near(p+vec3(0.,.03,0.)),b=near(p+vec3(-.10,.35,-.12));
    c*=mix(.30,1.,smoothstep(-.02,.42,a))*mix(.62,1.,smoothstep(0.,.45,b));
    float d=length(p.xz-vec2(0.,-.8));
    c=mix(c,uPaint*1.2,clamp(waves(d-.4,7.5,.16,1.7)*1.3,0.,.75));
    // Only as many rays go on as there is to see in the reflection.
    float F=min(1.,2.2*fresnel(-rd.y,.06)),often=min(1.,F+.12);
    if(rnd()<often){
      vec3 r=reflect(rd,vec3(0,1,0));r=normalize(r+.03*onBall()*rnd());float id2,s2=march(p+vec3(0.,.003,0.),r,46,6.,id2);
      if(s2>0.)c=mix(c,shade(p+r*s2,r,id2),F*exp(-s2*.55)/often);}
    return mix(c,air,uForm==2?1.-exp(-max(0.,f-6.)*.055):smoothstep(14.,30.,f));
  }
  return studio(ro,rd,true);
}
"""


def v(*x):
    return np.array(x, float)


# A pose: hips (moved from where they rest), turn of the body, its lean to the
# side and forwards, head (turn, nod, tilt), hands and feet. x is the left of
# the dancer, which is on the right of the picture.
def pose(h=(0, 0, 0), turn=0.0, lean=(0, 0), head=(0, 0, 0), l=(0.55, 1.25, 0.25), r=(-0.55, 1.25, 0.25),
         fl=(0.24, 0, 0.05), fr=(-0.24, 0, 0.05)):
    return np.concatenate([np.asarray(x, float).reshape(-1) for x in (h, [turn], lean, head, l, r, fl, fr)])


def flip(p):
    """The same to the other side."""
    p = p.copy()
    p[[0, 3, 4, 6, 8]] *= -1
    l, r, fl, fr = p[9:12].copy(), p[12:15].copy(), p[15:18].copy(), p[18:21].copy()
    m = v(-1, 1, 1)
    p[9:12], p[12:15], p[15:18], p[18:21] = r * m, l * m, fr * m, fl * m
    return p


def both(*poses):
    out = []
    for p in poses:
        out += [p, flip(p)]
    return out


UP = pose(h=(0, 0.02, 0), l=(0.62, 3.0, 0.1), r=(-0.50, 1.5, 0.45), head=(0, -0.15, 0.10), lean=(-0.05, 0))
SIDE = pose(h=(0.24, 0, 0), lean=(0.14, 0), head=(0.1, 0, 0.22), l=(1.02, 2.1, 0.2), r=(0.10, 1.45, 0.45),
            fl=(0.55, 0, 0.05), fr=(-0.22, 0, 0.05))
POINT = pose(h=(0.17, 0, 0), lean=(0.12, 0), head=(-0.35, -0.1, 0.12), r=(-0.85, 2.85, 0.2), l=(0.42, 1.22, 0.05),
             fl=(0.36, 0, 0.0), fr=(-0.42, 0, 0.12))
CROSS = pose(h=(-0.17, 0, 0), lean=(-0.08, 0.1), head=(0.3, 0.15, -0.1), r=(0.42, 1.0, 0.42), l=(0.42, 1.22, 0.05),
             fl=(0.36, 0, 0.0), fr=(-0.42, 0, 0.12))
DAB = pose(h=(-0.08, -0.05, 0), lean=(-0.16, 0.12), head=(-0.55, 0.45, -0.32), l=(1.02, 2.85, -0.1), r=(0.12, 2.36, 0.62),
           fl=(0.42, 0, 0), fr=(-0.36, 0, 0.05))
FLOSS = [pose(h=(-0.19, 0, 0), lean=(-0.05, 0), head=(0, 0, -0.08), l=(0.72, 1.1, z), r=(0.15, 1.1, z), fl=(0.3, 0, 0), fr=(-0.3, 0, 0))
         for z in (0.36, -0.30)]
RUN = pose(h=(0, 0, 0.02), lean=(0, 0.10), head=(0.1, 0.05, 0.06), l=(0.42, 1.85, 0.52), r=(-0.42, 1.25, -0.15), fl=(0.18, 0, -0.34),
           fr=(-0.18, 0.0, 0.34))
WIND = pose(h=(0, -0.10, 0), turn=-0.5, head=(-0.2, 0.1, 0), l=(0.35, 1.45, 0.45), r=(-0.5, 1.5, 0.35))
TADA = pose(h=(0, 0.0, 0), turn=2 * math.pi, head=(0, -0.2, 0), l=(1.0, 2.6, 0.25), r=(-1.0, 2.6, 0.25), fl=(0.55, 0, 0.05), fr=(-0.55, 0, 0.05))
PUMP = pose(h=(0, 0, 0), l=(0.58, 2.95, 0.25), r=(-0.58, 2.95, 0.25), head=(0, -0.2, 0))
LISTEN = pose(h=(0, -0.13, 0), lean=(0.05, 0.62), head=(0.05, 0.66, 0.20), l=(0.30, 0.74, 0.30), r=(-0.30, 0.74, 0.30),
              fl=(0.36, 0, -0.05), fr=(-0.36, 0, -0.05))
WAVE = pose(h=(0, -0.05, 0), lean=(-0.06, 0.55), head=(-0.1, 0.62, -0.16), l=(0.46, 1.50, 1.02), r=(-0.30, 0.74, 0.30),
            fl=(0.36, 0, -0.05), fr=(-0.36, 0, -0.05))
LOW = pose(h=(0, -0.16, 0), l=(0.55, 1.95, 0.4), r=(-0.55, 1.95, 0.4), head=(0, 0.2, 0), lean=(0, 0.08))

# name: (beats between two poses, the poses, does it jump)
DANCES = dict(
    jump=(1.0, [UP, flip(UP), UP, flip(UP)], 0.42),
    side=(1.0, both(SIDE, SIDE), 0.0),
    disco=(1.0, [POINT, CROSS, POINT, CROSS, flip(POINT), flip(CROSS), flip(POINT), flip(CROSS)], 0.0),
    dab=(2.0, [DAB, flip(DAB)], 0.0),
    floss=(0.5, [FLOSS[0], flip(FLOSS[1]), FLOSS[0], flip(FLOSS[0]), FLOSS[1], flip(FLOSS[0])], 0.0),
    run=(0.5, both(RUN, RUN), 0.0),
    roof=(0.5, [PUMP, LOW] * 2, 0.0),
    spin=(1.0, [WIND, TADA, LOW, PUMP], 0.0),
    huddle=(1.0, [LISTEN, flip(LISTEN), WAVE, flip(WAVE)], 0.0),
)
ORDER = (("jump", "disco", "floss", "dab"), ("dab", "run", "side", "spin"), ("roof", "floss", "disco", "jump"),
         ("jump", "side", "roof", "spin"))


def bend(a, b, lengths, way):
    """Where the elbow or knee is, and where the hand gets to."""
    l1, l2 = lengths
    d = b - a
    far = float(np.linalg.norm(d))
    d = d / max(far, 1e-6)
    reach = min(max(far, abs(l1 - l2) + 0.02), l1 + l2 - 0.004)
    along = (l1 * l1 + reach * reach - l2 * l2) / (2 * reach)
    side = way - d * float(way @ d)
    side = side / max(1e-6, float(np.linalg.norm(side)))
    return a + d * along + side * math.sqrt(max(0.0, l1 * l1 - along * along)), a + d * reach


def turned(yaw, nod, tilt):
    cy, sy, cx, sx, cz, sz = (f(a) for a in (yaw, nod, tilt) for f in (math.cos, math.sin))
    return (np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]) @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
            @ np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]))


def figure(name, beats, bounce):
    """All joints at this moment of a dance, and how the head is turned."""
    every, poses, jump = DANCES[name]
    x = max(0.0, beats) / every
    i, f = int(x), x % 1.0
    # Quickly into the next pose, right on the beat, and hold it.
    k = 1 - (1 - min(1.0, f / 0.62)) ** 3
    p = poses[(i - 1) % len(poses)] * (1 - k) + poses[i % len(poses)] * k if i or f else poses[0].copy()
    if name == "spin":
        # Once around, not back again.
        turns = [-0.5, 2 * math.pi, 2 * math.pi, 2 * math.pi]
        p[3] = mix(turns[(i - 1) % 4] if i % 4 else 0.0, turns[i % 4], k)
    lift = 0.0
    if name in ("run", "side"):
        # The foot that moves is in the air.
        a, b = poses[(i - 1) % len(poses)], poses[i % len(poses)]
        for at in (15, 18):
            if np.abs(a[at:at + 3] - b[at:at + 3]).max() > 0.1 and b[at + 2] > a[at + 2] - 0.01:
                p[at + 1] += 0.17 * math.sin(math.pi * k)
    f1 = beats % 1.0
    if jump:
        lift = jump * 4 * f1 * (1 - f1)
        p[[16, 19]] += lift
    hips = v(p[0], 1.21 + p[1] + lift - (0.13 if not jump else 0.10) * bounce * (0.5 + 0.5 * math.cos(2 * math.pi * f1)) ** 2, p[2])
    body = turned(p[3], p[5], 0.0) @ turned(0, 0, -p[4])
    chest = hips + body @ v(0, 0.62, 0)
    skull = turned(p[3], p[5] * 0.5, 0) @ turned(p[6], p[7], -p[8])
    head = chest + body @ v(0, 0.24, 0) + skull @ v(0, 0.44, 0.02)
    spin = turned(p[3], 0, 0)
    j = [None] * 17
    j[0], j[1], j[2] = hips, chest, head
    for side, s, e, h, hip, knee, foot, toe, hand_at, foot_at in ((1, 3, 4, 5, 13, 9, 10, 15, 9, 15), (-1, 6, 7, 8, 14, 11, 12, 16, 12, 18)):
        j[s] = chest + body @ v(0.25 * side, 0.02, 0)
        hand = spin @ (p[hand_at:hand_at + 3] + v(0, p[1] + lift, 0))
        j[e], j[h] = bend(j[s], hand, ARM, spin @ v(0.8 * side, -0.55, -0.35))
        j[hip] = hips + spin @ v(0.13 * side, -0.05, 0)
        at = spin @ p[foot_at:foot_at + 3] + v(0, 0.115, 0)
        j[knee], j[foot] = bend(j[hip], at, LEG, spin @ v(0.35 * side, 0, 1.0))
        up = clamp((j[foot][1] - 0.115) * 1.3, 0, 0.6)
        j[toe] = j[foot] + spin @ v(0.09 * side, -0.02 - 0.22 * up, 0.22)
    return j, skull


class Crew(World):
    name = "crew"
    suits = dict(four=0.8, bright=0.7, vocal=0.6, half=0.4, calm=-0.3, dark=-0.4)
    sort = "party"
    daylight = True
    shots = 4
    orders = ((0, 1, 2, 3), (0, 3, 1, 2), (1, 0, 3, 2))
    film = Film(exposure=1.0, glow=0.08, spread=0.55, streak=0.04, vignette=0.18, vivid=1.12, contrast=0.35)

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)

    def _dance(self, s):
        order = ORDER[int(s.seed[3] * len(ORDER) * 0.999)]
        name = order[s.shot % len(order)] if s.length >= 4 else "jump"
        if self.position(s) == 2:
            name = "huddle"
        slow = 0.5 if s.music.kind.half > 0.6 else 1.0
        return name, s.shot_beats * slow

    def camera(self, s):
        kind, q = self.position(s), s.shot_t
        side = -1 if s.seed[2] < 0.5 else 1
        push = 1 - math.exp(-0.7 * q)
        if kind == 0:               # the crew from the front
            r = mix(8.6, 7.4, push)
            a = 0.10 * side * math.sin(s.t * 0.6)
            return Camera(at=(r * math.sin(a), 0.85, r * math.cos(a)), to=(0, 2.08, -1), fov=37, roll=0.02 * side, lens=0.03, focus=r)
        if kind == 1:               # the first of them, close
            r = mix(4.3, 3.6, push)
            a = side * (0.42 - 0.10 * q)
            return Camera(at=(r * math.sin(a), 1.75, r * math.cos(a)), to=(0, 2.22, 0), fov=44, roll=-0.09 * side, lens=0.05, focus=r - 0.3)
        if kind == 2:               # lying on the floor, and all of them look down
            a = side * (0.5 + 0.45 * q)
            return Camera(at=(0, mix(0.05, 0.42, push), 0), to=(0.22 * math.sin(3 * a), 2.4, 0.22 * math.cos(3 * a)),
                          up=(math.sin(a), 0, math.cos(a)), fov=86)
        x = side * mix(3.4, 1.6, push)      # an army, from the side
        return Camera(at=(x, 0.62, 4.6), to=(-0.35 * x, 1.75, -1.5), fov=52, roll=0.07 * side, lens=0.04, focus=4.8)

    def draw(self, s):
        name, beats = self._dance(s)
        bps = s.extra.get("bps", 2.1)
        now, head1 = figure(name, beats, 1.0)
        then, head0 = figure(name, beats - 0.5 * s.extra.get("real_dt", 0.02) * bps, 1.0)
        c, k = s.colours, (int(4 * s.seed[0]) + s.shot + (s.snares % 2 if s.shot % 2 else 0)) % 4
        walls = (c.tint, c.accent, c.second, c.pal[0])
        light = np.array([0.2126, 0.7152, 0.0722])
        wall = np.maximum(walls[k], 0.02)
        wall = np.maximum(mix(float(wall @ light), wall, 1.45), 0.008)      # studios like this are never pale
        level = float(wall @ light)
        wall = wall * clamp(0.42 / max(0.05, level), 0.45, 1.0)
        paint = np.minimum(1.25 * c.hot, 1.0) if level < 0.62 else walls[(k + 2) % 4] * 0.8
        b = s.shot_beats
        blink = 1 - smooth(0.0, 0.08, 0.5 - abs(b % 4 - 2.5)) * (1 if 2.0 < b % 4 < 3.0 else 0)
        m = s.music
        face = (float((s.shot + int(2 * s.seed[1])) % 2 == 0), blink, smooth(1.5, 2.0, b) if s.shot % 4 == 0 else 0.0,
                clamp(0.25 + 0.75 * s.kick) if m.energy > 0.3 else 0.0)
        form = {2: 1, 3: 2}.get(self.position(s), 0)
        # The title is above their heads.
        size = min(10.6 / self.stage.letters.words[0], 2.7)
        self.stage.draw(self.shader, uJ0=[tuple(map(float, x)) for x in then], uJ1=[tuple(map(float, x)) for x in now],
                        uHead0=tuple(map(float, head0.T.flatten())), uHead1=tuple(map(float, head1.T.flatten())),
                        uForm=form, uFace=face, uWall=tuple(map(float, wall)), uPaint=tuple(map(float, paint)),
                        uTitle=(size, 4.35 + size / 2))
