"""Rooms of mirrors without end, and in them a cube with the cover on its sides.

Glowing tubes run along the edges of the room, and the mirrors repeat them for
ever. They are the spectrum: bass at the bottom, treble at the top. Every kick
sends a wave of light into the depth, and the endless rows whip like a tail
where it passes. The cube turns one of its layers on every beat, like the well
known puzzle, and is whole again after four.

Two mirrors that face each other show an endless row of rooms. If they are not
quite parallel, the row bends. Here, every room is turned a little against the
one before it. Mirrors that meet at 60 degrees make a flower with six petals.
"""

import math

import numpy as np

from .base import Camera, Film, World

MOST = 12                       # walls

CODE = """
uniform vec4 uWall[%(most)d];   // the walls: the way out through it and how far it is
uniform vec4 uMirror[%(most)d]; // how well it mirrors, and how far it is through it into the next room, which looks
                          // the same (0: there is none, it mirrors), -, -
uniform vec4 uRoom;       // how many walls, how many the light may meet, how quickly it gets dark in the distance,
                          // 1: every part of the cube is a cube of its own
uniform vec4 uTurn;       // how every room is turned against the one before it: to the side, upwards, around; how
                          // much of that a kick adds
uniform vec4 uBit[81];    // the 27 parts of the cube: three rows each that turn a place in the room into one inside it
uniform vec4 uCube;       // half the size of a part, radius of a ball around all of them, light inside, half the
                          // width of a tube
uniform vec4 uSign[3];    // the title: its middle and height, the way to the right and how bright, the way up
const float RUN=8.,FIRST=.9;  // how fast the wave of a kick runs into the depth, and where it starts: at the cube

float flash(float far){float s=0.;for(int i=0;i<4;i++){float a=uKicks[i].x;if(a>2.5)break;s+=uKicks[i].y*exp(-1.1*a-sq((far-FIRST-RUN*a)/(.55+.45*a)));}return s;}
float whip(float far){float s=0.;for(int i=0;i<3;i++){float x=uKicks[i].x-max(far-FIRST,0.)/RUN;if(x>1.5)break;if(x>0.)s+=uKicks[i].y*exp(-4.5*x)*sin(min(x*13.,TAU));}return s;}

// The nearest part of the cube. best: how far it may be at most.
bool parts(vec3 ro,vec3 rd,inout float best,out int id,out vec3 q,out vec3 side){
  bool hit=false;id=0;q=vec3(0.);side=vec3(0.);
  for(int i=0;i<27;i++){
    if(i==13)continue;
    vec4 a=uBit[3*i],b=uBit[3*i+1],c=uBit[3*i+2];
    vec3 o=vec3(dot(a.xyz,ro)+a.w,dot(b.xyz,ro)+b.w,dot(c.xyz,ro)+c.w),d=vec3(dot(a.xyz,rd),dot(b.xyz,rd),dot(c.xyz,rd));
    d=mix(d,vec3(1e-6),lessThan(abs(d),vec3(1e-6)));
    vec3 m=1./d,n=m*o,k=abs(m)*uCube.x,x=-n-k,y=-n+k;float s=max(x.x,max(x.y,x.z)),e=min(y.x,min(y.y,y.z));
    if(s<e&&s>1e-4&&s<best){best=s;id=i;q=o+d*s;side=-sign(d)*step(x.yzx,x)*step(x.zxy,x);hit=true;}
  }
  return hit;}

vec3 world(vec3 ro,vec3 rd,float t){
  float px=2.1*uCam1[3].w/uView.y,far=0.,TUBE=uCube.w;
  vec3 c=vec3(0.),left=vec3(1.);
  int walls=int(uRoom.x),most=int(uRoom.y);
  for(int b=0;b<40;b++){
    if(b>=most)break;
    float s=1e9;int w0=0;
    for(int i=0;i<walls;i++){float d=dot(rd,uWall[i].xyz);if(d>1e-4){float q=(uWall[i].w-dot(ro,uWall[i].xyz))/d;if(q<s){s=q;w0=i;}}}
    s=max(s,0.);vec3 n=uWall[w0].xyz;
    // the cube
    int id=0;vec3 q=vec3(0.),side=vec3(0.);bool cube=false;
    if(uCube.x>0.){vec2 h=hitBall(ro,rd,vec3(0.),uCube.y);if(h.y>0.&&h.x<s)cube=parts(ro,rd,s,id,q,side);}
    // the title: black letters with a glowing edge
    if(uSign[1].w>.01){
      vec3 x=uSign[1].xyz,y=uSign[2].xyz,z=cross(x,y);float k=hitPlane(ro,rd,z,dot(uSign[0].xyz,z));
      if(k>1e-3&&k<s){
        vec3 p=ro+rd*k-uSign[0].xyz;float h=uSign[0].w,e=px*(far+k);vec2 u=vec2(dot(p,x),dot(p,y))/h;
        if(abs(u.y)<.8&&abs(u.x)<uWords.x*.5+.3){
          float d=letters(u)*h,line=.018*h,wide=max(line,e*.7),fl=flash(far+k);
          float in_=smoothstep(e*.6,-e*.6,d),on=smoothstep(wide+e*.5,wide-e*.5,abs(d+line))*line/wide;
          vec3 tone=mix(uTint.rgb,uAccent.rgb,smoothstep(.8,4.,far));
          c+=left*uSign[1].w*(mix(tone,uHot.rgb,.8*exp(-far*.7))*on*(1.3*exp(-far*.25)+4.5*fl)+tone*in_*(.02+1.1*fl));
          left*=1.-max(on,.97*in_);}}
    }
    vec3 p=ro+rd*s;float way=far+s,e=px*way,fl=flash(way);
    if(cube){
      vec3 home=vec3(float(id%%3),float((id/3)%%3),float(id/9))-1.,a=abs(side),g=abs(q)/uCube.x;
      vec4 r0=uBit[3*id],r1=uBit[3*id+1],r2=uBit[3*id+2];
      // its edges are round
      vec3 k=pow(g,vec3(18.))*sign(q);k=normalize(k+side*.02);n=normalize(r0.xyz*k.x+r1.xyz*k.y+r2.xyz*k.z);
      vec2 f=a.x>.5?g.yz:a.y>.5?g.xz:g.xy;
      float rim=max(f.x,f.y),m=smoothstep(.94,.94-min(.4,.03+1.1*e/uCube.x),rim);
      vec3 l;
      if(uRoom.w>.5){                                     // every part has the whole cover, and is as bright as its part of the spectrum
        vec2 u=a.x>.5?vec2(-q.z*side.x,q.y):a.y>.5?vec2(q.x,-q.z*side.y):vec2(q.x*side.z,q.y);
        float band=.08+.80*float(id)/26.,v=pow(max(spec(band),0.),1.5);
        l=coverLod(u/uCube.x*.5+.5,max(0.,log2(e/(uCube.x*2.)*float(textureSize(tCover,0).x))))*m;
        float up=dot(abs(n),vec3(.40,1.,.70)),deep=smoothstep(.8,3.5,way);
        l=mix(l,mix(pal(band),uAccent.rgb,deep)*.45,.15+.6*deep)*(.75+1.8*v+2.4*fl)*up;
        l+=mix(mix(pal(band),uAccent.rgb,deep),uHot.rgb,min(.75*fl,.6))*(1.-m)*(.10+1.8*fl+1.2*v)*up*(1.-.7*deep);
      }else if(dot(home,side)>.5){                        // outside: its piece of the cover
        vec3 P=(q+home*2.*uCube.x)/(3.*uCube.x);
        vec2 u=a.x>.5?vec2(-P.z*side.x,P.y):a.y>.5?vec2(P.x,-P.z*side.y):vec2(P.x*side.z,P.y);
        l=coverLod(u*.5+.5,max(0.,log2(e/(uCube.x*6.)*float(textureSize(tCover,0).x))))*m*(1.2+3.2*fl)+pal(.3)*(1.-m)*(.05+.45*fl);
      }else{float d=dot(p,p)/sq(uCube.x);l=mix(uTint.rgb,uHot.rgb,exp(-d*.25))*uCube.z*5./(d*d*.35+.6);}      // inside: light from its middle
      c+=left*l;
      left*=fresnel(abs(dot(n,rd)),.05);
      if(max(left.r,max(left.g,left.b))<.02)break;
      ro=p+n*2e-4;rd=reflect(rd,n);far=way;continue;
    }
    if(uCube.x>0.){vec2 h=hitBall(ro,rd,vec3(0.),uCube.x*.8);if(h.x>0.&&h.x<s&&uCube.z>0.){c+=left*uHot.rgb*uCube.z*9.;break;}}
    float next=uMirror[w0].y;                               // how far away the next room is behind this wall
    if(TUBE>0.){
    // the edge that is nearest, and the corner next to it
    float e1=9.,e2=9.;int i1=w0,i2=w0;
    for(int i=0;i<walls;i++){if(i==w0)continue;float B=dot(n,uWall[i].xyz),d=(uWall[i].w-dot(p,uWall[i].xyz))/sqrt(max(1.-B*B,1e-4));
      if(d<e1){e2=e1;i2=i1;e1=d;i1=i;}else if(d<e2){e2=d;i2=i;}}
    vec3 n1=uWall[i1].xyz,u=cross(n,n1);float cs=dot(n,n1),sn=max(length(u),1e-3);u/=sn;
    vec3 mid=((uWall[w0].w-uWall[i1].w*cs)*n+(uWall[i1].w-uWall[w0].w*cs)*n1)/(sn*sn),k=cross(rd,u);
    float D=abs(dot(ro-mid,k))/max(length(k),1e-4),x=dot(p-mid,u),end=dot(u,uWall[i2].xyz);
    end=(uWall[i2].w-dot(mid,uWall[i2].xyz))/(abs(end)<1e-3?1e-3:end);
    float real=smoothstep(.10,.40,sn);
    float band=clamp(.5+.6*mid.y/max(length(mid),1e-3),0.,1.),lev=pow(max(spec(.03+.8*band),0.),1.6);
    float wide=max(TUBE,e*.7),on=smoothstep(wide+e*.55,wide-e*.55,D)*min(1.,TUBE/wide*1.1)*step(.01,real);
    vec3 tone=mix(pal(.12+.60*band),uAccent.rgb,smoothstep(1.5,5.5,way));
    float fade=exp(-way*.20),lit=((.16+1.4*lev*smoothstep(lev*1.4+.12,lev*1.4-.12,clamp(x/end,0.,1.)))*fade+3.6*fl)*real;
    float core=1.-min(D/wide,1.)*.8;
    c+=left*on*mix(tone,uHot.rgb,core*core*(.15+.7*exp(-way*.5)*min(lit,1.)))*lit*2.2;
    left*=1.-on;
    // the tubes shine on the glass next to them
    c+=left*tone*lit*.0030/(.004+e1*e1)*(next>0.?.15:.30);
    // the joints glitter with the hats
    vec3 V=mid+u*end;float dv=length(cross(rd,V-ro)),jr=max(TUBE*2.,e*.8);
    float j=smoothstep(jr+e*.6,jr-e*.6,dv)*min(1.,sq(TUBE*2./jr)*1.5)*real*step(e2,.2);
    c+=left*j*uHot.rgb*(.10*fade+5.*uHat.x*fade*step(.6,h31(floor(V*9.)+floor(way)+floor(uBeat.x*4.)))+2.*fl);
    }
    // and on it goes
    far=way;left*=uMirror[w0].x*exp(-s*uRoom.z)*smoothstep(float(most),float(most)-6.,float(b)+1.);
    if(next>0.){
      p-=n*next;
      if(w0==0){
        vec3 a=uTurn.xyz*(1.+uTurn.w*whip(far));
        p.xy=rot(a.z)*p.xy;rd.xy=rot(a.z)*rd.xy;rd.xz=rot(a.x)*rd.xz;rd.yz=rot(a.y)*rd.yz;
        // what is outside now belongs to a mirrored room
        for(int i=1;i<walls;i++){float o=dot(p,uWall[i].xyz)-uWall[i].w;if(o>0.){p-=2.*o*uWall[i].xyz;rd=reflect(rd,uWall[i].xyz);}}
      }
      ro=p;
    }else{ro=p-n*1e-4;rd=reflect(rd,n);}
    if(max(left.r,max(left.g,left.b))<.015)break;
  }
  return c;
}
""" % dict(most=MOST)


def turn(axis, angle):
    """A matrix that turns around x, y or z."""
    c, s = math.cos(angle), math.sin(angle)
    i, j = (axis + 1) % 3, (axis + 2) % 3
    m = np.eye(3)
    m[i, i], m[i, j], m[j, i], m[j, j] = c, -s, s, c
    return m


# The rooms: for each wall the way out, how far it is, how well it mirrors, and
# how far it is through it into the next room, if it does not mirror.
def hall(wide, floor, top, long, ahead, sides, below):
    """One of an endless row of rooms."""
    return [(0, 0, -1, long / 2, ahead, long), (1, 0, 0, wide, sides, 0), (-1, 0, 0, wide, sides, 0),
            (0, 1, 0, top, 0.10, 0), (0, -1, 0, floor, below, 0), (0, 0, 1, 2.5, 0, 0)]


def ball(angle, shine):
    """Twelve equal walls: 0 degrees is a cube, 31.7 a regular dodecahedron, 45 a rhombic one."""
    c, s = math.cos(angle), math.sin(angle)
    return [(*np.roll((0, a * c, b * s), k), 1, shine, 0) for k in range(3) for a in (1, -1) for b in (1, -1)]


def endless(half):
    """The same room again in every direction."""
    return [(*way, half, 1, 2 * half)
            for way in ((0, 0, -1), (0, 0, 1), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0))]


class Mirrors(World):
    name = "mirrors"
    suits = dict(four=0.6, hard=0.3, bright=0.4, wobble=0.5, dark=0.3)
    sort = "flight"
    shots = 4
    bars = 1
    orders = (("echo", "flight", "ball", "rows"), ("flight", "echo", "rows", "ball"),
              ("ball", "echo", "flight", "rows"))
    film = Film(exposure=1.0, glow=0.22, spread=0.64, streak=0.10, vignette=0.4, vivid=1.15, contrast=0.45)
    PART = 0.082                # half the size of a part of the cube
    STEP = 0.60                 # how far the small cubes are from each other in the flight

    def __init__(self, stage):
        super().__init__(stage)
        self.shader = stage.rays(CODE)
        self.home = np.array([(i % 3, i // 3 % 3, i // 9) for i in range(27)], float) - 1

    def begin(self, s):
        rnd = np.random.default_rng(int(s.seed[2] * 1e6))
        axes = rnd.permutation(3)
        self.moves = [(int(axes[i % 3]), int(rnd.choice((-1, 1))), int(rnd.choice((-1, 1)))) for i in range(4)]
        self.start = s.travel

    def camera(self, s):
        place, q = self.position(s), s.shot_t
        side = 1 if s.seed[3] < 0.5 else -1
        if place == "rows":
            return Camera(at=(side * (0.62 - 0.12 * q), 0.42 - 0.05 * q, 1.18), to=(side * 0.10, 0.0, -0.4), fov=66,
                          roll=side * (0.06 - 0.03 * q))
        if place == "echo":
            return Camera(at=(side * (0.40 - 0.16 * q), 0.62 - 0.05 * q, 1.10), to=(0, 0.06, -0.6), fov=66,
                          roll=side * (0.05 - 0.03 * q))
        if place == "flight":       # straight ahead between the small cubes
            x, y = side * (0.5 + 0.10 * math.sin(0.9 * q)) * self.STEP, (0.5 + 0.08 * math.cos(0.7 * q)) * self.STEP
            z = ((self.start - s.travel) * 0.85 / self.STEP % 3 - 1.5) * self.STEP      # every room is 3 steps long
            return Camera(at=(x, y, z), to=(x - side * 0.22, y - 0.12, z - 1), fov=82, roll=side * (0.10 + 0.12 * q))
        a = side * (0.55 + 0.24 * q)
        return Camera(at=(0.80 * math.sin(a), -0.34 + 0.12 * q, 0.80 * math.cos(a)), to=(0, 0.02, 0), fov=80,
                      roll=0.10 * side)

    def cube(self, s, size, apart, turning=True):
        """The rows for uBit."""
        n = math.floor(s.beats)
        f, k = s.beats - n, n % 4
        first, second = self.moves[n // 4 % 2 * 2:][:2]
        steps = [first, second, (*second[:2], -second[2]), (*first[:2], -first[2])]
        place, facing = self.home.copy(), np.tile(np.eye(3), (27, 1, 1))
        for j in range(k + 1):
            axis, layer, way = steps[j]
            done = 1.0 if j < k else 1 - math.exp(-7.5 * f) * math.cos(5 * f)
            m = turn(axis, way * done * math.pi / 2)
            which = np.round(place[:, axis]) == layer
            place[which] = place[which] @ m.T
            facing[which] = m @ facing[which]
        whole = turn(1, 0.35 * s.t + 0.5) @ turn(0, 0.40 + 0.2 * math.sin(0.5 * s.t)) if turning else np.eye(3)
        place = place @ whole.T * 2 * size * (1 + apart)
        facing = whole @ facing
        rows = np.zeros((81, 4), np.float32)
        rows[:, :3] = facing.transpose(0, 2, 1).reshape(81, 3)
        rows[:, 3] = -np.einsum("ijk,ik->ij", facing.transpose(0, 2, 1), place).reshape(81)
        return rows

    def draw(self, s):
        place = self.position(s)
        push = sum(h.v * math.exp(-3.4 * h.dt) * (1 - math.exp(-40 * h.dt)) for h in s.extra["kicks"][:4])
        side = 1 if s.seed[3] < 0.5 else -1
        sway = math.sin(0.8 * s.t + 6 * s.seed[0])
        size, apart, tube, inside = self.PART, 0.04 + 0.34 * min(1.2, push), 0.014, 0.15 + 1.3 * push
        most, dark, twist, sign = 20, 0.0, (0, 0, 0, 0), ((0, 0, 0, 1), (1, 0, 0, 0), (0, 1, 0, 0))
        flight = place == "flight"
        if place == "rows":
            walls = hall(1.0, 0.48, 0.95, 0.92, 0.88, 0.16, 0.35)
            twist = side * (0.05 + 0.03 * sway), 0.03, side * 0.05, 1.8
        elif place == "echo":
            walls, size = hall(1.25, 0.42, 1.0, 0.62, 0.86, 0.03, 0.30), 0.0
            twist = side * (0.035 + 0.03 * sway), 0.02, side * 0.07, 1.8
            high = min(0.56, 1.7 / float(self.stage.letters.words[0]))
            sign = (0, high / 2 - 0.40, 0, high), (1, 0, 0, 1), (0, 1, 0, 0)
        elif flight:
            walls, size, tube, dark, inside = endless(1.5 * self.STEP), 0.115, 0.0, 0.72, 0.0
            apart = self.STEP / (2 * size) - 1
        else:
            walls, most = ball(math.radians(31.7 + 5 * math.sin(0.6 * s.t)), 0.50), 6
        table = np.zeros((2, MOST, 4), np.float32)
        table[0, :len(walls)] = [w[:4] for w in walls]
        table[1, :len(walls), :2] = [w[4:] for w in walls]
        self.stage.draw(self.shader, uWall=table[0].tolist(), uMirror=table[1].tolist(),
                        uRoom=(float(len(walls)), float(most), dark, float(flight)), uTurn=[float(x) for x in twist],
                        uBit=self.cube(s, size, apart, turning=not flight).tolist(),
                        uCube=(size, 9.0 if flight else size * (1 + apart) * 5.3, inside, tube),
                        uSign=[[float(x) for x in row] for row in sign])
