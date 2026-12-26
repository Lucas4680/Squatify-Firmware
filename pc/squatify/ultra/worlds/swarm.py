"""A million grains of light that remember where they belong.

They form the cover, the title, a planet, a galaxy, a knot. Every kick blows
them apart, a current carries them away, and then they find together again as
something else. The camera never cuts: it flies around them and through them.

Every grain is simulated on the graphics card: where it is, how fast it is and
how hot. It is pulled to its place in the shape and pushed by the kicks, and
its colour is that of one spot of the cover, whatever it is part of.
"""

import math

import moderngl

from ...motion import clamp, mix, smooth
from .base import Camera, Film, World

MOST = 1 << 20
GROUP = 256
COVER, TITLE, PLANET, GALAXY, KNOT = range(5)
ORDER = ((COVER, PLANET, TITLE, GALAXY), (COVER, TITLE, KNOT, PLANET), (COVER, GALAXY, TITLE, KNOT))
FAR = {COVER: 3.9, TITLE: 3.9, PLANET: 4.2, GALAXY: 4.0, KNOT: 4.1}     # distance of the camera
HIGH = {COVER: 0.25, TITLE: 0.1, PLANET: 0.9, GALAXY: 1.9, KNOT: 0.5}
FLOOR = -1.45

GRAINS = """
layout(std430,binding=1) buffer Places{vec4 pos[];};    // w: how hot
layout(std430,binding=2) buffer Speeds{vec4 vel[];};
layout(std430,binding=3) buffer Goals{vec4 goal[];};    // where it belongs. w: depends on the shape
uniform int uCount,uForm;
// Four numbers that are always the same for a grain. The first two are spread evenly.
vec4 self(uint i){seed=i*2654435769u+17u;pcg();return vec4(vec2(i*3242174889u,i*2447445414u)*2.3283064365387e-10,rnd(),rnd());}
float gauss(){return sqrt(-2.*log(max(rnd(),1e-6)))*cos(TAU*rnd());}
"""

# Tells every grain its place in a new shape.
CHOOSE = GRAINS + """
layout(local_size_x=256) in;
uniform float uJump;
void main(){
  uint i=gl_GlobalInvocationID.x;if(i>=uint(uCount))return;
  vec4 h=self(i);vec3 p=vec3(0.);float w=h.w;
  if(uForm==0){vec2 u=h.xy;float l=luma(coverLod(u,3.));
    p=vec3((u-.5)*2.5,(sqrt(l)-.4)*.55+(h.z-.5)*.05);}
  else if(uForm==1){                                    // inside the letters, most of them near the edge
    float s=min(3.4/uWords.x,1.8);vec2 q=vec2(0.);
    for(int k=0;k<24;k++){q=(rnd2()-.5)*vec2(uWords.x,1.);float d=letters(q);if(d<-.002&&(d>-.02||rnd()<.10))break;}
    p=vec3(q*s,(rnd()<.6?(rnd()<.5?-1.:1.):h.z*2.-1.)*.16);}
  else if(uForm==2){
    if(h.w<.62){float z=h.x*2.-1.,r=sqrt(1.-z*z);p=vec3(r*cos(TAU*h.y),z,r*sin(TAU*h.y));w=0.;}
    else{float r=1.38+.95*h.x;r=mix(r,floor(r*14.)/14.+.02,.75);p=vec3(r*cos(TAU*h.y),gauss()*.012,r*sin(TAU*h.y));w=1.;}}
  else if(uForm==3){
    if(h.w<.16){p=vec3(gauss(),gauss()*.55,gauss())*(.10+.22*h.z);w=0.;}
    else{float r=.16+2.5*pow(h.x,.72),a=floor(h.y*2.)/2.*TAU+2.6*log(r+.12);
      a+=h.w<.62?gauss()*(.16+.16/(r+.35)):h.w<.80?PI*.5+gauss()*.22:TAU*rnd();
      r+=gauss()*.05;p=vec3(r*cos(a),gauss()*.07*(1.3-r*.35),r*sin(a));w=1.;}}
  else{p=vec3(h.x,h.y,h.z);w=h.w;}
  goal[i]=vec4(p,w);
  if(uJump>.5){pos[i]=vec4(p,0.);vel[i]=vec4(0.);}
}
"""

MOVE = GRAINS + """
layout(local_size_x=256) in;
uniform float uDt,uPull,uFlow,uBlast,uTwist,uTurn;
uniform vec3 uFrom;
vec3 place(vec4 g){                       // where it belongs right now, for shapes that move with the music
  vec3 p=g.xyz;
  if(uForm==0){p.z+=.20*spec(clamp(length(p.xy)*.7,0.,1.))+.22*waves(length(p.xy),3.2,.16,2.);}
  else if(uForm==1){p.z+=.10*waves(length(p.xy),4.,.25,2.);}
  else if(uForm==2){
    if(g.w<.5){float a=atan(p.z,p.x)/TAU+.5;float s=spec(abs(p.y)*.9);
      float n=fog(p*.9+vec3(0.,uTime.x*.05,0.));p*=.80+.55*s*s*smoothstep(.40,.75,n)+.12*n+.10*uKick.x;p.xz=rot(uTurn*.35)*p.xz;}
    else{float r=length(p.xz);p.xz=rot(uTurn*1.6/r)*p.xz;p.y+=.16*waves(r-1.,2.6,.10,1.6);p.yz=rot(.36)*p.yz;p.xy=rot(.22)*p.xy;}}
  else if(uForm==3){float r=length(p.xz);
    p.xz=rot(-uTurn*.9/(r+.35))*p.xz;p.y+=(.20*waves(r,2.4,.14,1.7)+.35*sq(spec(clamp(r*.42,0.,1.))))*.5;}
  else{                                   // a rope of threads, knotted, with the spectrum running along
    float t=TAU*(g.x+uTurn*.018),k=floor(g.y*9.)/9.*TAU+t*6.+uTurn*.4;
    vec3 c=vec3(sin(t)+2.*sin(2.*t),cos(t)-2.*cos(2.*t),-sin(3.*t))*.42;
    float e=.01;vec3 d=normalize(vec3(cos(t)+4.*cos(2.*t),-sin(t)+4.*sin(2.*t),-3.*cos(3.*t)));
    vec3 a=normalize(cross(d,vec3(.1,.2,1.))),b=cross(d,a);
    float s=spec(fract(g.x*3.)*.9),r=.10+.26*s*s+.05*uKick.x;
    p=c+(a*cos(k)+b*sin(k))*r*(g.w<.75?1.:sqrt(g.z))+(vec3(g.z,g.w,fract(g.z*17.))-.5)*.03;}
  return p;}
void main(){
  uint i=gl_GlobalInvocationID.x;if(i>=uint(uCount))return;
  vec4 h=self(i);vec3 p=pos[i].xyz,v=vel[i].xyz;float heat=pos[i].w;
  vec3 to=h.w<.03?(vec3(h.xy,h.z)-vec3(.5,.4,.5))*vec3(13.,5.,13.):place(goal[i]);
  if(uBlast>0.){vec3 d=p-uFrom;float l=length(d);d=normalize(d+(vec3(h.x,h.z,h.w)-.5)*.35);
    float e=uBlast*(.25+1.9*h.w*h.w*h.w)/(1.+.8*l);v+=d*e;heat+=min(1.,.22*e);}
  v+=cross(vec3(.12,1.,.1),p)*uTwist*(.4+h.z);
  float k=mix(7.,17.,h.x)*smoothstep(h.y*.45,h.y*.45+.55,uPull);        // some find back sooner than others
  vec3 f=swirl(p*.16+vec3(0.,uTime.x*.03,h.w*.01))*26.*uFlow;
  float drag=mix(1.6,1.5*k,step(.01,k));
  v=(v+(f+(to-p)*k*k)*uDt)/(1.+drag*uDt+k*k*uDt*uDt);
  float fast=length(v);if(fast>30.)v*=30./fast;
  p+=v*uDt;
  if(p.y<FLOOR){p.y=2.*FLOOR-p.y;v.y=abs(v.y)*.4;}
  heat=max(heat*exp(-2.6*uDt),min(1.,fast*.035));
  pos[i]=vec4(p,heat);vel[i]=vec4(v,0.);
}
""".replace("FLOOR", "(%s)" % FLOOR)

# A grain is a short line: the way it goes while the shutter is open.
SHOW_VS = GRAINS.replace("buffer", "readonly buffer") + """
uniform float uUp,uLight;                              // uUp: -1 for the picture in the floor
flat out vec3 c;
bool shot(vec4 cam[4],vec3 p,out vec2 q,out float z){
  vec3 d=p-cam[0].xyz;z=dot(d,cam[3].xyz);if(z<.12)return false;
  q=vec2(dot(d,cam[1].xyz),dot(d,cam[2].xyz))/(z*cam[3].w);return true;}
void main(){
  int i=gl_VertexID>>1;vec4 h=self(uint(i));
  vec3 p=pos[i].xyz,v=vel[i].xyz;float heat=pos[i].w;
  vec3 a=p-v*uLens.z;
  if(uUp<0.){a.y=2.*FLOOR-a.y;p.y=2.*FLOOR-p.y;p.y-=.35*h.w*h.z*(p.y<FLOOR?1.:0.);a.y-=.35*h.w*h.z;}
  vec2 A,B;float za,zb;
  if(!shot(uCam0,a,A,za)||!shot(uCam1,p,B,zb)){gl_Position=vec4(9.,9.,9.,1.);c=vec3(0.);return;}
  float blur=uLens.x*abs(1./zb-1./uLens.y)/uCam1[3].w;
  vec2 off=sqrt(h.z)*vec2(cos(TAU*h.w),sin(TAU*h.w))*blur;A+=off;B+=off;
  vec2 size=uView.xy*.5,wide=vec2(uView.y/uView.x,1.);
  vec2 m=(B-A)*wide*size;float l=length(m);
  if(l<1.){m=l<1e-4?vec2(1.,0.):m/l;A=B-m/(wide*size);l=1.;}
  gl_Position=vec4(((gl_VertexID&1)==0?A:B)*wide,0.,1.);
  // As much light as a surface of that size would give.
  float px=uView.y*.5/(uCam1[3].w*zb),each=min(6.25/float(uCount)*px*px,2.5);
  vec3 k=coverLod(h.xy,0.);float y=luma(k);
  k=k*.85+pal(h.z)*.07/(1.+6.*y);
  if(uForm==3)k=goal[i].w<.5?mix(k,uHot.rgb,.6)*.45:k*1.5+uSecond.rgb*.10*step(.8,h.w);
  float hot=smoothstep(.05,.8,heat);
  k=mix(k,pal(h.z*.6)*(.15+.6*y),.55*hot);
  k*=1.+1.8*hot;
  if(h.w>.993)k+=mix(blaze(.40+.55*heat),uAccent.rgb*2.,step(.9985,h.w))*(.3+8.*hot);      // a few are sparks
  if(h.w<.03)k=mix(k,pal(h.z),.6)*.9;                     // and some only drift around
  float s=min(3.4/uWords.x,1.8);                          // the smaller the title, the closer together they are
  c=k*(1.+.35*uKick.x)*(uForm==1?1.5*min(1.,s*s*uWords.x/3.6):1.)*each/l*uLight;
}
""".replace("FLOOR", "(%s)" % FLOOR)
SHOW_FS = "flat in vec3 c;out vec4 o;void main(){o=vec4(c,1.);}"

BEHIND = """
vec3 world(vec3 ro,vec3 rd,float t){
  vec3 c=uDeep.rgb*(.30+.55*exp(-sq(rd.y*2.6)));
  vec2 b=hitBall(ro,rd,vec3(0.),1.);float n=length(cross(rd,-ro));        // how close the ray gets to the middle
  float g=exp(-n*1.7);
  c+=mix(uSecond.rgb,uTint.rgb,g)*g*(.03+.16*uKick.x);
  float f=(%s-ro.y)/rd.y;
  if(f>0.){vec3 p=ro+rd*f;float d=length(p.xz);
    c=c*.35+uTint.rgb*waves(d,5.,.30,1.9)*.30*exp(-d*.35)+uDeep.rgb*.5*exp(-d*.4);}
  return c;}
""" % FLOOR


class Swarm(World):
    name = "swarm"
    suits = dict(vocal=0.7, bright=0.6, broken=0.7, four=0.5, hard=0.3, half=0.3, calm=0.3)
    sort = "object"
    shots, bars = 1, 99             # one long flight without a cut
    shutter = 0.8
    steps = True                    # it goes on from one picture to the next
    film = Film(exposure=1.05, glow=0.26, spread=0.66, streak=0.10, vignette=0.35, vivid=1.22, contrast=0.35)

    def __init__(self, stage):
        super().__init__(stage)
        gl = stage.gl
        self.buffers = [gl.buffer(reserve=MOST * 16) for _ in range(3)]
        self.choose, self.move = stage.compute(CHOOSE), stage.compute(MOVE)
        self.show = stage.program(SHOW_VS, SHOW_FS)
        self.lines = gl.vertex_array(self.show.program, [])
        self.behind = stage.rays(BEHIND)
        self.count, self.form, self.number, self.turn = MOST, COVER, 0, 0.0

    def _form(self, s, number):
        order = ORDER[int(s.seed[1] * len(ORDER) * 0.999)]
        return order[number % len(order)]

    def begin(self, s):
        self.number, self.form, self.kicks, self.snares = 0, COVER, s.kicks, s.snares
        self.first = True
        self.turn = 10 * s.seed[3]

    def camera(self, s):
        number, q = int(max(0.0, s.beats) // 4), max(0.0, s.beats) % 4
        now, before = self._form(s, number), self._form(s, max(0, number - 1))
        way = -1 if s.seed[2] < 0.5 else 1
        over = 1 - (1 - clamp(q / 2.8)) ** 3 if number else 1.0
        far, high = (mix(x[before], x[now], over) for x in (FAR, HIGH))
        turn = way * (0.30 * math.sin(s.drop_t * 0.75 + 6 * s.seed[0]) + (2 * math.pi * over * (-1) ** number if number else 0.0))
        far *= 1 - 0.10 * smooth(0.0, 3.5, q) + 0.16 * math.sin(math.pi * over) - (0.12 * math.exp(-1.6 * s.beats) if s.beats < 4 else 0)
        high += 0.12 * math.sin(s.drop_t * 1.1)
        return Camera(at=(far * math.sin(turn), high, far * math.cos(turn)), to=(0.0, 0.02, 0.0), fov=46,
                      roll=0.10 * way * math.sin(s.drop_t * 0.6), lens=0.045, focus=max(0.5, far * 0.97))

    def draw(self, s):
        stage, gl = self.stage, self.stage.gl
        pixels = stage.size[0] * stage.size[1]
        self.count = int(clamp(stage.rays_now * pixels / 4, MOST // 8, MOST)) // GROUP * GROUP
        groups = self.count // GROUP
        for i, b in enumerate(self.buffers):
            b.bind_to_storage_buffer(1 + i)
        stage.ready()
        number, q = int(max(0.0, s.beats) // 4), max(0.0, s.beats) % 4
        form = self._form(s, number)
        new = number != self.number
        if self.first or new:
            self.number, self.form = number, form
            self.choose.run(MOST // GROUP, uCount=MOST, uForm=form, uJump=float(self.first))
            gl.memory_barrier()
        blast = twist = 0.0
        if self.first or new:
            blast = 13.0 if new else 8.0
            twist = 1.5 * (-1) ** number
        elif s.kicks != self.kicks:
            blast = 3.6 * (0.5 + 0.5 * s.power)
        if s.snares != self.snares:
            twist += 1.1 * (-1) ** s.snares
        self.kicks, self.snares, self.first = s.kicks, s.snares, False
        pull = smooth(0.30, 1.35, q)
        if number == 0:
            pull = smooth(0.55, 1.5, q)
        self.turn += s.dt * (0.7 + 2.6 * s.kick)
        rnd = [math.sin(12.9 * (s.kicks + 1) + k * 4.1) for k in range(3)]
        self.move.run(groups, uCount=self.count, uForm=self.form, uDt=s.dt, uPull=pull, uFlow=1.0 - 0.94 * pull,
                      uBlast=blast, uTwist=twist, uTurn=self.turn, uFrom=tuple(0.45 * r for r in rnd))
        gl.memory_barrier()

        stage.draw(self.behind)
        gl.enable(gl.BLEND)
        gl.blend_func = gl.ONE, gl.ONE
        self.show.set(uCount=self.count, uForm=self.form, uUp=1.0, uLight=1.0)
        self.lines.render(moderngl.LINES, 2 * self.count)
        self.show.set(uCount=self.count // 2, uUp=-1.0, uLight=0.22)
        self.lines.render(moderngl.LINES, self.count)
        gl.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        gl.disable(gl.BLEND)
