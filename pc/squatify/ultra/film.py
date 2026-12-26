"""From light to a finished picture: what a camera, its lens and the film do.

A world leaves light without an upper limit. Here bright things start to glow,
the lens gets shaken, struck and blurred on the big hits, and in the end the
light becomes the colours of a screen, with soft shoulders like real film.
"""

from dataclasses import dataclass, field

from . import glsl

LEVELS = 6                      # of the glow, each half the size of the one before

DOWN = glsl.filter("""
out vec4 o;uniform sampler2D src;uniform vec2 uPx;uniform float uFirst;
vec3 s(float x,float y){return textureLod(src,v+vec2(x,y)*uPx,0.).rgb;}
// A single bright dot must not make the whole glow flicker.
float w(vec3 c){return 1./(1.+max(c.r,max(c.g,c.b))*uFirst);}
void main(){
  vec3 a=s(-2,2),b=s(0,2),c=s(2,2),d=s(-2,0),e=s(0,0),f=s(2,0),g=s(-2,-2),h=s(0,-2),i=s(2,-2),j=s(-1,1),k=s(1,1),l=s(-1,-1),m=s(1,-1);
  vec3 p=(j+k+l+m)*.25,q=(a+b+d+e)*.25,r=(b+c+e+f)*.25,t=(d+e+g+h)*.25,u=(e+f+h+i)*.25;
  float wp=.5*w(p),wq=.125*w(q),wr=.125*w(r),wt=.125*w(t),wu=.125*w(u);
  o=vec4((p*wp+q*wq+r*wr+t*wt+u*wu)/(wp+wq+wr+wt+wu),1.);
}
""")

UP = glsl.filter("""
out vec4 o;uniform sampler2D src,uBelow;uniform vec2 uPx;uniform float uMix;
vec3 s(float x,float y){return textureLod(src,v+vec2(x,y)*uPx,0.).rgb;}
void main(){
  vec3 c=(s(-1,1)+s(1,1)+s(-1,-1)+s(1,-1)+2.*(s(0,1)+s(0,-1)+s(-1,0)+s(1,0))+4.*s(0,0))/16.;
  o=vec4(mix(textureLod(uBelow,v,0.).rgb,c,uMix),1.);
}
""")

# Long horizontal flares, like those of the lenses for wide films.
STREAK = glsl.filter("""
out vec4 o;uniform sampler2D src;uniform float uStep;
void main(){
  vec3 c=vec3(0.);float n=0.;
  for(int i=-7;i<=7;i++){float w=exp(-float(i*i)/18.);c+=w*textureLod(src,v+vec2(float(i)*uStep,0.),0.).rgb;n+=w;}
  o=vec4(c/n,1.);
}
""")

DEVELOP = glsl.filter("""
out vec4 o;
uniform sampler2D uLight,uGlow,uFlare,uOver;
uniform float uWithOver;
uniform float uExposure,uGlowing,uStreak,uVignette,uVivid,uContrast,uFringe,uFlash,uNegative,uDark,uSlice,uSeed,uZoom,uTurn,uBulge,uGrey;
uniform vec3 uShadow,uBright,uFlashTint,uStreakTint;
uniform vec2 uMiddle,uShake,uSmear;
uniform vec4 uRing[4];          // rings that bend the picture: middle, radius, strength
float h(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
// What film does to light (fitted to the ACES curve by Stephen Hill).
vec3 film(vec3 c){
  c=mat3(.59719,.07600,.02840,.35458,.90834,.13383,.04823,.01566,.83777)*c;
  c=(c*(c+.0245786)-.000090537)/(c*(.983729*c+.4329510)+.238081);
  return clamp(mat3(1.60475,-.10208,-.00327,-.53108,1.10813,-.07276,-.07367,-.00605,1.07602)*c,0.,1.);
}
vec3 light(vec2 p){p=1.-abs(1.-mod(p,2.));return textureLod(uLight,p,0.).rgb+textureLod(uGlow,p,0.).rgb*uGlowing;}
void main(){
  vec2 p=v,wide=vec2(4./3.,1.);
  // slices jump to the side
  if(uSlice>.0005){float s=floor(p.y*13.+3.*h(vec2(uSeed,2.)));if(h(vec2(s,uSeed+7.))>.45)p.x+=(h(vec2(s,uSeed))-.5)*2.*uSlice;}
  p+=uShake;
  vec2 d=(p-uMiddle)*wide;
  float ct=cos(uTurn),st=sin(uTurn);d=vec2(d.x*ct-d.y*st,d.x*st+d.y*ct);
  d*=1.+uBulge*(dot(d,d)-.25);
  float bend=0.;
  for(int i=0;i<4;i++)if(abs(uRing[i].w)>.0002){vec2 q=uMiddle*wide+d-uRing[i].xy*wide;float r=length(q),x=(r-uRing[i].z)/(.05+.16*uRing[i].z);
    float e=exp(-x*x);d-=q/max(r,.001)*x*e*uRing[i].w;bend+=e*abs(uRing[i].w);}
  p=uMiddle+d/wide;
  float fringe=uFringe*(.35+1.6*dot(d,d))+bend*.12;
  vec3 c=vec3(0.);
  if(uZoom>.002||fringe>.0004||dot(uSmear,uSmear)>1e-6){
    // red, green and blue go slightly different ways, and everything is smeared away from the middle
    vec3 all=vec3(0.);float k0=h(gl_FragCoord.xy)-.5;
    int n=uZoom+length(uSmear)>.12?28:10;
    for(int i=0;i<n;i++){float k=(float(i)+.5+k0)/float(n);vec3 w=max(vec3(1.-2.*k,1.-abs(2.*k-1.),2.*k-1.),.03);
      all+=w;c+=w*light(uMiddle+(d/wide)*(1.-uZoom*k+fringe*(k-.5))+uSmear*(k-.5));}
    c/=all;
  }else c=light(p);
  c+=textureLod(uFlare,p,0.).rgb*uStreak*uStreakTint;
  c=mix(c,vec3(dot(c,vec3(.2126,.7152,.0722))),uGrey);
  c*=uExposure*uBright;
  vec2 q=(v-.5)*wide;c*=1./sq(1.+uVignette*dot(q,q));
  c+=uShadow*.02;
  c=film(c*.9);
  float l=dot(c,vec3(.2126,.7152,.0722));c=mix(vec3(l),c,uVivid);
  c=mix(c,c*c*(3.-2.*c),uContrast);
  c=pow(max(c,0.),vec3(1./2.2));
  if(uWithOver>.5)c+=textureLod(uOver,p,0.).rgb;            // what is already a finished picture
  c=mix(c,1.-c,uNegative);
  c=mix(c,uFlashTint,uFlash);
  c*=1.-uDark;
  o=vec4(clamp(c,0.,1.),1.);
}
""".replace("vec3 light(vec2 p)", "float sq(float x){return x*x;}\nvec3 light(vec2 p)"))

# Down to the size of the screen, top line first.
SHRINK = glsl.filter("""
out vec4 o;uniform sampler2D src;uniform int uN;
void main(){
  ivec2 s=textureSize(src,0),p=ivec2(gl_FragCoord.xy);
  if(uN<1){o=vec4(textureLod(src,vec2(v.x,1.-v.y),0.).rgb,1.);return;}
  vec3 c=vec3(0.);
  for(int y=0;y<uN;y++)for(int x=0;x<uN;x++)c+=texelFetch(src,ivec2(p.x*uN+x,s.y-1-(p.y*uN+y)),0).rgb;
  o=vec4(c/float(uN*uN),1.);
}
""")


@dataclass
class Film:
    """How a world wants to be filmed."""

    exposure: float = 1.0
    glow: float = 0.16          # how strong the glow around bright things is
    spread: float = 0.62        # and how far it reaches, 0 to 1
    streak: float = 0.10        # horizontal flares
    streak_tint: tuple = (0.55, 0.75, 1.0)
    vignette: float = 0.35      # darker corners
    vivid: float = 1.12         # colour strength
    contrast: float = 0.25
    fringe: float = 0.004       # colour edges towards the corners
    shadow: tuple = (0.0, 0.0, 0.0)     # colour of the darkest parts
    bright: tuple = (1.0, 1.0, 1.0)     # and of the light


@dataclass
class Hits:
    """What the music does to the camera at this moment."""

    middle: tuple = (0.5, 0.5)  # of zoom, turn and bending, 0 to 1 from the lower left
    shake: tuple = (0.0, 0.0)
    zoom: float = 0.0           # smeared towards the middle
    smear: tuple = (0.0, 0.0)   # to the side, as a part of the picture
    grey: float = 0.0
    turn: float = 0.0           # radians
    bulge: float = 0.0
    fringe: float = 0.0
    flash: float = 0.0
    flash_tint: tuple = (1.0, 1.0, 1.0)
    negative: float = 0.0
    dark: float = 0.0
    slice: float = 0.0
    seed: float = 0.0
    exposure: float = 1.0
    rings: list = field(default_factory=list)   # (x, y, radius, strength)


class Developer:
    def __init__(self, gpu):
        self.gpu, self.gl = gpu, gpu.gl
        self.p_down, self.v_down = gpu.quad(glsl.FULL_VS, DOWN)
        self.p_up, self.v_up = gpu.quad(glsl.FULL_VS, UP)
        self.p_streak, self.v_streak = gpu.quad(glsl.FULL_VS, STREAK)
        self.p_develop, self.v_develop = gpu.quad(glsl.FULL_VS, DEVELOP)
        self.p_shrink, self.v_shrink = gpu.quad(glsl.FULL_VS, SHRINK)
        self.sizes = {}

    def _room(self, size):
        """The pictures needed for the glow, for one size of the light."""
        found = self.sizes.get(size)
        if found is None:
            down, up = [], []
            w, h = size
            for _ in range(LEVELS):
                w, h = max(2, (w + 1) // 2), max(2, (h + 1) // 2)
                down.append(self.gpu.target((w, h), "f2"))
                up.append(self.gpu.target((w, h), "f2"))
            flare = [self.gpu.target(((size[0] + 3) // 4, (size[1] + 3) // 4), "f2") for _ in range(2)]
            found = self.sizes[size] = down, up, flare, self.gpu.target(size, "f1")
        return found

    def blurred(self, size):
        """The light of the last picture, very soft: what a shiny thing in the
        room would reflect."""
        return self._room(size)[0][3][0]

    def develop(self, light, film, hits, over=None):
        """light: a texture. over: a picture to put on top that has its final
        colours already. Returns the finished picture as a texture of the same
        size, the lowest line first."""
        gl = self.gl
        down, up, flare, (picture, target) = self._room(light.size)
        gl.disable(gl.BLEND)

        source = light
        for i, (texture, room) in enumerate(down):
            room.use()
            source.use(0)
            self.p_down.set(src=0, uPx=(1 / source.width, 1 / source.height), uFirst=0.25 if i == 0 else 0.0)
            self.v_down.render(gl.TRIANGLES, 3)
            source = texture
        # Back up, the wide glow added to the narrow one.
        for i in range(LEVELS - 2, -1, -1):
            texture, room = up[i]
            room.use()
            source.use(0)
            down[i][0].use(1)
            self.p_up.set(src=0, uBelow=1, uPx=(1 / source.width, 1 / source.height), uMix=film.spread)
            self.v_up.render(gl.TRIANGLES, 3)
            source = texture
        glow = source

        streak = down[1][0]
        if film.streak > 0:
            for (texture, room), step in zip(flare, (0.012, 0.045)):
                room.use()
                streak.use(0)
                self.p_streak.set(src=0, uStep=step)
                self.v_streak.render(gl.TRIANGLES, 3)
                streak = texture

        target.use()
        for i, t in enumerate((light, glow, streak, over or streak)):
            t.use(i)
        rings = [tuple(r) for r in hits.rings[:4]]
        self.p_develop.set(
            uLight=0, uGlow=1, uFlare=2, uOver=3, uWithOver=float(over is not None), uExposure=film.exposure * hits.exposure, uGlowing=film.glow,
            uStreak=film.streak, uStreakTint=film.streak_tint, uVignette=film.vignette, uVivid=film.vivid,
            uContrast=film.contrast, uFringe=film.fringe + hits.fringe, uShadow=film.shadow, uBright=film.bright,
            uFlash=hits.flash, uFlashTint=hits.flash_tint, uNegative=hits.negative, uDark=hits.dark,
            uSlice=hits.slice, uSeed=hits.seed, uZoom=hits.zoom, uTurn=hits.turn, uBulge=hits.bulge,
            uMiddle=hits.middle, uShake=hits.shake, uSmear=hits.smear, uGrey=hits.grey, uRing=rings + [(0.0,) * 4] * (4 - len(rings)))
        self.v_develop.render(gl.TRIANGLES, 3)
        return picture

    def shrink(self, picture, target):
        """The finished picture, as small as target, top line first."""
        n = picture.width // target.width
        target.use()
        picture.use(0)
        self.p_shrink.set(src=0, uN=n if n * target.width == picture.width else 0)
        self.v_shrink.render(self.gl.TRIANGLES, 3)
