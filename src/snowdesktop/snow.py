"""Bounded particles and conservative, one-dimensional snow drifts (6px cells)."""
from dataclasses import dataclass, field
import math
import random
import numpy as np
from .window_tracker import WindowInfo

STEP = 6.0
# Hat snow is a shallow cap in screen pixels, tapering toward open ends.
HAT_SNOW_CAP = 8.0
HAT_SNOW_EDGE_CAP = 3.5
# Window-side trickles are finer and stay closer to the edge than release dumps.
WINDOW_SLUMP_SIZE_RANGES = ((.8, 1.6),)
WINDOW_SLUMP_SPREAD = 4
WINDOW_SLUMP_SCATTER = 20
WINDOW_SLUMP_VX = 8


def hat_snow_caps(width):
    xs = np.minimum(np.arange(max(2, math.ceil(width/STEP)+1))*STEP, width)
    return HAT_SNOW_EDGE_CAP + (HAT_SNOW_CAP-HAT_SNOW_EDGE_CAP)*np.sin(np.pi*xs/width)


@dataclass
class Ledge:
    id: str
    x: float
    y: float
    width: float
    heights: np.ndarray = field(default_factory=lambda: np.zeros(1))
    visible: np.ndarray = field(default_factory=lambda: np.ones(1, dtype=bool))
    velocity: float = 0
    decorative: bool = False
    base: np.ndarray | None = None
    height_cap: np.ndarray | None = None
    slump_ends: bool = False

    @classmethod
    def create(cls, key, x, y, width, decorative=False):
        n = max(2, math.ceil(width / STEP)+1)
        return cls(key, x, y, width, np.zeros(n), np.ones(n, dtype=bool), 0, decorative)

    def index(self, x):
        return max(0, min(len(self.heights)-1, round((x-self.x)/STEP)))

    def base_y(self, i):
        return self.y if self.base is None else float(self.base[i])

    def surface_y(self, i):
        return self.base_y(i)-float(self.heights[i])

    def set_profile(self, base=None, height_cap=None, slump_ends=False):
        """Refresh world-space crown geometry, including after a resize/rotation."""
        def resized(values):
            if values is None:
                return None
            values = np.atleast_1d(values).astype(float)
            return np.interp(np.linspace(0,1,len(self.heights)),
                             np.linspace(0,1,len(values)),values)
        self.base = resized(base)
        self.height_cap = resized(height_cap)
        self.slump_ends = slump_ends

    def add(self, x, amount, hidden=False):
        """Deposit height units; return rejected volume (height × STEP)."""
        i = self.index(x)
        cells = [(i+off, weight) for off,weight in ((-2,.06),(-1,.24),(0,.4),(1,.24),(2,.06))
                 if 0 <= i+off < len(self.heights) and (hidden or self.visible[i+off])]
        total = sum(weight for _,weight in cells)
        leftover = max(0, amount) if not total else 0.0
        for j,weight in cells:
            share = max(0, amount)*weight/total
            accepted = share if self.height_cap is None else min(share,max(0,self.height_cap[j]-self.heights[j]))
            self.heights[j] += accepted
            leftover += share-accepted
        return float(leftover*STEP)

    def scoop(self, x, radius, depth=12):
        centers = self.x+np.arange(len(self.heights))*STEP
        weight = np.maximum(0, 1-np.abs(centers-x)/max(radius, 1))
        taken = np.minimum(self.heights, weight*depth) * self.visible
        self.heights -= taken
        return float(taken.sum()*STEP)

    def slump(self, dt):
        if len(self.heights) < 2:
            return (0, 0)
        # Conservative diffusion leaves a soft, rounded silhouette.
        diff = np.diff(self.heights)*min(.22, dt*2.4)
        self.heights[:-1] += diff
        self.heights[1:] -= diff
        if self.id=='floor' or (self.decorative and not self.slump_ends):
            return (0, 0)
        # Open ends, rather than reflecting walls. Diffusion feeds these soft
        # toes; the caller transfers outflow to the floor, silently for hats.
        out = np.maximum(0, self.heights[[0,-1]]-.15)*min(.3, dt*1.8)
        self.heights[[0,-1]] -= out
        return tuple(out*STEP)


@dataclass
class Flake:
    x: float
    y: float
    speed: float
    size: float
    phase: float
    depth: int
    vx: float = 0
    chunk: bool = False
    angle: float = 0
    mass: float = 0  # Height-field volume (height × STEP), zero for fresh flakes.
    visual: bool = False  # Spray represents snow already transferred by the blade.


class SnowWorld:
    def __init__(self, width, height):
        self.width, self.height = width, height
        self.ledges = {}
        self.flakes = []
        self.intensity = .45
        self.wind = .2
        self.running = True
        self.elapsed = 0
        self.spawn_credit = 0
        self.windows = []
        self.floor_y = height-2
        self.sync([], .08)

    def resize(self, width, height):
        self.width, self.height = width, height

    def deposit_floor(self, x, mass):
        # Occluded/offscreen snow still exists. Normalize the kernel at screen
        # edges, and never clip transferred volume to a cosmetic height cap.
        self.ledges['floor'].add(max(0,min(self.width,x)),mass/STEP,hidden=True)

    def emit(self, x, y, amount=6, vx=0, mass=0, merge=False, *,
             visual=False, spread=12, upward=0, scatter=80, size_ranges=None):
        if mass and merge:
            # A continuous trickle shares nearby falling grains instead of
            # spawning a bright particle for every fractional cell each frame.
            nearby=next((f for f in reversed(self.flakes[-32:]) if f.mass
                         and abs(f.x-x)<20 and abs(f.y-y)<18),None)
            if nearby:
                nearby.mass+=mass
                return
        count = min(75, max(1, int(amount)))
        tiers=list(size_ranges or ((2,5),))
        random.shuffle(tiers)
        for j in range(count):
            self.flakes.append(Flake(x+random.uniform(-spread,spread), y-random.uniform(2,12),
                                     random.uniform(-45,20)-upward, random.uniform(*tiers[j%len(tiers)]), random.random()*6.28,
                                     2, vx+random.uniform(-scatter,scatter), True,
                                     mass=mass/count, visual=visual))
        if len(self.flakes) > 1100:
            for f in self.flakes[:-1100]:
                if f.mass: self.deposit_floor(f.x,f.mass)
            self.flakes = self.flakes[-1100:]

    def release(self, ledge, heights, start=0, vx=0):
        for i,h in enumerate(heights,start):
            if h>0:
                x=ledge.x+min(ledge.width,i*STEP)
                # Only hat crowns have height_cap; plain decorative heads
                # retain their legacy behavior. Hat outflow never adds chunks.
                if ledge.height_cap is not None:
                    self.deposit_floor(x,float(h*STEP))
                else:
                    self.emit(x,ledge.base_y(i)-h,1,vx,mass=float(h*STEP))

    def shed_overflow(self, ledge):
        if ledge.height_cap is None:
            return
        overflow = np.maximum(0,ledge.heights-ledge.height_cap)
        ledge.heights -= overflow
        for i in np.flatnonzero(overflow):
            self.deposit_floor(ledge.x+min(ledge.width,i*STEP),float(overflow[i]*STEP))

    def sync(self, windows: list[WindowInfo], dt, decoration_ledges=()):
        self.windows = windows
        floor = self.height-2
        for w in windows:
            if w.panel and w.y > self.height*.65 and w.width > self.width*.25:
                floor = min(floor, w.y)
        self.floor_y = floor
        targets = [("floor", 0, floor, self.width, False, {})]
        targets += [(w.id, w.x, w.y, w.width, False, {}) for w in windows if not w.panel and w.y > 2]
        # Legacy decorative heads remain plain four-tuples. Hat tuples carry
        # world-space base/cap arrays and opt in to open-end shedding.
        for spec in decoration_ledges:
            k,x,y,width = spec[:4]
            targets.append((k,x,y,width,True,spec[4] if len(spec)>4 else {}))
        keep = set()
        indices = {w.id:i for i,w in enumerate(windows)}
        for key,x,y,width,deco,profile in targets:
            keep.add(key)
            old = self.ledges.get(key)
            if old is None:
                old = Ledge.create(key,x,y,width,deco)
                self.ledges[key] = old
            else:
                distance = math.hypot(x-old.x, y-old.y)
                speed = distance/max(.025,dt)
                if distance > 3 and (speed > 650 or abs(speed-old.velocity)/max(dt,.025)>9000):
                    self.release(old,old.heights*.73,vx=(x-old.x)/max(dt,.025)*.2)
                    old.heights *= .27
                old.velocity = speed
                n = max(2, math.ceil(width/STEP)+1)
                if n != len(old.heights):
                    removed = old.heights[n:]
                    self.release(old,removed,n)
                    h = np.zeros(n)
                    h[:min(n,len(old.heights))] = old.heights[:min(n,len(old.heights))]
                    old.heights = h
                old.x,old.y,old.width = x,y,width
            old.decorative = deco
            old.set_profile(**profile)
            self.shed_overflow(old)
            centers = x+np.minimum(np.arange(len(old.heights))*STEP,width)
            mask = (centers>=0)&(centers<=self.width)&(centers<=x+width)
            # Higher windows can occlude a lower window's top edge. Decorations
            # remain foreground objects but their dust does not cover other apps.
            blockers = windows[indices.get(key,-1)+1:] if key in indices else windows
            for w in blockers:
                bases = old.base if old.base is not None else y
                mask &= ~((w.y < bases-1)&(w.bottom > bases-2)&(centers>=w.x)&(centers<=w.right))
            old.visible = mask
        for key in list(self.ledges):
            if key not in keep:
                old = self.ledges.pop(key)
                self.release(old,old.heights)

    def clear(self):
        for l in self.ledges.values():
            l.heights.fill(0)
        self.flakes.clear()

    def scoop(self, x, y, radius=30, depth=12):
        total = 0
        for l in self.ledges.values():
            if l.x-radius<=x<=l.x+l.width+radius:
                i=l.index(x)
                if abs(y-l.surface_y(i))<max(28,radius):
                    total+=l.scoop(x,radius,depth)
        return total

    def plow(self, x, y, direction, distance, width=30):
        total=0
        if not distance or not direction: return total
        for l in self.ledges.values():
            i=l.index(x)
            if abs(y-l.base_y(i))<32 and l.x<x<l.x+l.width:
                mass=l.scoop(x,width,min(60, abs(distance)*2))
                target=x+direction*(width+12)
                if l.x+8<target<l.x+l.width-8:
                    leftover=l.add(target,mass/STEP,hidden=True)
                    if leftover>0:
                        if l.height_cap is not None:
                            self.deposit_floor(target,leftover)
                        else:
                            self.emit(target,l.surface_y(l.index(target)),1,direction*55,mass=leftover)
                elif mass>0:
                    if l.height_cap is not None:
                        self.deposit_floor(target,mass)
                    else:
                        self.emit(target,l.base_y(i),mass/60,direction*55,mass=mass)
                if mass>0:
                    total+=mass
                    # Callers scoop at local x=45..48; the blade ends at 72.
                    # Width scales with the vehicle, so this clears its front lip.
                    self.emit(x+direction*width*1.15,l.base_y(i)-width*.6,
                              max(3,min(18,1+mass/90+abs(distance)*.5)),
                              direction*(90+min(160,abs(distance)*12)),
                              visual=True,spread=width*.08,upward=85,scatter=35,
                              size_ranges=((.6,1.0),(1.1,1.6),(1.7,2.3)))
        return total

    def step(self, dt, quality=1):
        dt=min(dt,.05)
        self.elapsed+=dt
        if self.running:
            cap=int((90+700*self.intensity)*quality)
            self.spawn_credit+=dt*(15+120*self.intensity)
            sky=sum(1 for f in self.flakes if not f.visual and not f.chunk)
            while self.spawn_credit>=1 and sky<cap:
                self.spawn_credit-=1
                depth=random.choices([0,1,2],[.46,.38,.16])[0]
                size=random.uniform(.6,1.2) if depth==0 else random.uniform(1.4,2.5) if depth==1 else random.uniform(3.2,5.5)
                self.flakes.append(Flake(random.uniform(-50,self.width+50),random.uniform(-40,-8),
                                         random.uniform(18,30) if depth==0 else random.uniform(35,65) if depth==1 else random.uniform(60,95),
                                         size, random.uniform(0,6.28),depth))
                sky+=1
            self.spawn_credit=min(self.spawn_credit,3)
        wind=(self.wind*70+math.sin(self.elapsed*.12)*12)
        ledges=sorted(self.ledges.values(),key=lambda l:l.y)
        rejected=[]
        alive=[]
        for f in self.flakes:
            oldy=f.y
            if f.chunk:
                f.speed+=dt*230
                f.vx*=max(0,1-dt*.5)
            f.x+=dt*(wind*(.3+f.depth*.3)+math.sin(self.elapsed*(.5+f.depth*.2)+f.phase)*10+f.vx)
            f.y+=dt*f.speed
            f.angle+=dt*(14+f.depth*9)
            landed=False
            if f.speed>0:
                for l in ledges:
                    if f.mass and l.id!='floor': continue
                    if l.x<=f.x<=l.x+l.width:
                        i=l.index(f.x)
                        surface=l.surface_y(i)
                        if oldy<=l.base_y(i)+2 and (l.visible[i] or f.mass) and oldy-3<=surface<=f.y+f.size:
                            if f.visual:
                                landed=True
                                break
                            amount=f.mass/STEP if f.mass else .8+f.size*.55
                            if not f.mass and l.height_cap is None and (l.decorative or l.id=='floor'):
                                limit=10 if l.decorative else 64
                                amount=min(amount,max(0,limit-float(l.heights[max(0,i-2):i+3].max())))
                            leftover=l.add(f.x,amount,hidden=bool(f.mass))
                            if leftover>0:
                                if l.height_cap is not None:
                                    self.deposit_floor(f.x,leftover)
                                else:
                                    rejected.append((f.x,surface,leftover))
                            landed=True
                            break
            if not landed and f.y<self.height+20 and -120<f.x<self.width+120:
                alive.append(f)
            elif not landed and f.mass:
                self.deposit_floor(f.x,f.mass)
        self.flakes=alive
        for x,y,mass in rejected:
            self.emit(x,y,1,mass=mass,merge=True)
        for l in ledges:
            self.shed_overflow(l)
            left,right=l.slump(dt)
            for x,mass,i,vx in ((l.x-3,left,0,-WINDOW_SLUMP_VX),
                                (l.x+l.width+3,right,-1,WINDOW_SLUMP_VX)):
                if mass>0:
                    if l.height_cap is not None:
                        self.deposit_floor(x,mass)
                    else:
                        self.emit(x,l.surface_y(i),1,vx,mass=mass,merge=True,
                                  size_ranges=WINDOW_SLUMP_SIZE_RANGES,
                                  spread=WINDOW_SLUMP_SPREAD,scatter=WINDOW_SLUMP_SCATTER)
            if self.running:
                # Unresolved fine powder: supplements visible flakes at wide ledges.
                xs=np.arange(len(l.heights))*STEP
                texture=1+.3*np.sin(xs*.027+self.elapsed*.05)+.15*np.sin(xs*.11)
                powder=l.visible*texture*dt*(.07+.33*self.intensity)
                # Hats limit every deposit and silently transfer surplus powder.
                # Other decorative heads/floor limit only fresh snow; window
                # mounds and transferred floor mass can keep growing.
                if l.height_cap is not None:
                    accepted=np.minimum(powder,np.maximum(0,l.height_cap-l.heights))
                    for i in np.flatnonzero(powder>accepted):
                        self.deposit_floor(l.x+min(l.width,i*STEP),
                                           float((powder[i]-accepted[i])*STEP))
                    powder=accepted
                elif l.decorative or l.id=='floor':
                    cap=(8+2*np.sin(xs*.09)) if l.decorative else (47+10*np.sin(xs*.009)+5*np.sin(xs*.033))
                    powder=np.minimum(powder,np.maximum(0,cap-l.heights))
                l.heights+=powder
            # Diffusion can move an otherwise legal deposit into a lower-cap
            # neighbour. Also catches pre-existing or externally seeded towers.
            self.shed_overflow(l)
