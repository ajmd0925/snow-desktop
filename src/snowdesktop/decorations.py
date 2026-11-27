"""Original procedural vector artwork and editable, hierarchical scene objects."""
from dataclasses import dataclass, field, asdict
import math
import random
import uuid
import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient, QLinearGradient, QPolygonF, QPixmap, QTransform
from .snow import STEP, hat_snow_caps

ACCESSORIES = {
    'tophat':'礼帽', 'beanie':'毛线帽', 'santa':'圣诞帽', 'earmuffs':'耳罩',
    'scarf':'围巾', 'mitten':'手套', 'face':'煤炭笑脸', 'nose':'胡萝卜',
    'arms':'树枝手臂', 'pipe':'烟斗', 'broom':'扫帚',
    'bauble':'玻璃球', 'star':'星星', 'angel':'天使树顶', 'candy':'拐杖糖',
    'bow':'蝴蝶结', 'snowflake':'雪花挂饰', 'present':'礼物',
}
COLORWAYS = {
    'multicolor':['#FFB94F','#EE6767','#6DCBA3','#83BCFF','#D6A2F2'],
    'warm':['#FFE3A0','#FFD078','#FFF0C7'],
    'ice':['#C3EBFF','#85BFFF','#EEFAFF'],
    'candy':['#F26970','#FFF4DF'],
}
BOUNDS = {
    'snowman':(-90,-240,180,240), 'tree':(-130,-330,260,335),
    'ball':(-40,-78,80,78), 'plow':(-73,-67,146,70),
    'tophat':(-43,-44,86,49), 'beanie':(-37,-43,74,50),
    'santa':(-40,-64,90,70), 'earmuffs':(-44,-50,88,62),
    'scarf':(-42,-10,85,74), 'mitten':(-18,-22,36,48),
    'face':(-27,-10,54,42), 'nose':(-2,-7,35,19),
    'arms':(-91,-45,182,73), 'pipe':(-8,-8,48,32), 'broom':(-23,-112,46,125),
    'bauble':(-14,-19,28,36), 'star':(-23,-23,46,46),
    'angel':(-28,-35,56,60), 'candy':(-13,-27,26,58),
    'bow':(-28,-16,56,45), 'snowflake':(-20,-20,40,40),
    'present':(-32,-38,64,40),
}
ROTATION_STEP=15


def color(hexcode, alpha=255):
    c=QColor(hexcode); c.setAlpha(alpha); return c


def pen(c, width=1):
    return QPen(QColor(c),width,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin)


def ellipse(p, x,y,w,h, fill):
    p.setPen(Qt.NoPen); p.setBrush(fill); p.drawEllipse(QRectF(x,y,w,h))


def line(p,x1,y1,x2,y2,c,w):
    p.setPen(pen(c,w)); p.drawLine(QPointF(x1,y1),QPointF(x2,y2))


def star_path(x,y,r,inner=None,n=5):
    path=QPainterPath()
    inner=inner or r*.46
    for i in range(n*2):
        a=-math.pi/2+i*math.pi/n; rr=r if i%2==0 else inner
        pt=QPointF(x+math.cos(a)*rr,y+math.sin(a)*rr)
        path.moveTo(pt) if i==0 else path.lineTo(pt)
    path.closeSubpath(); return path


def glow(p,x,y,r,c,strength=100):
    g=QRadialGradient(QPointF(x,y),r)
    g.setColorAt(0,color(c,strength)); g.setColorAt(.35,color(c,int(strength*.45))); g.setColorAt(1,color(c,0))
    ellipse(p,x-r,y-r,r*2,r*2,g)


def snowball(p,x,y,r,soft=False):
    if soft:
        # Opaque pale sculpting keeps piled snow solid without a contour stroke.
        g=QRadialGradient(QPointF(x-r*.32,y-r*.42),r*1.65)
        for stop,c in ((0,'#FFFFFF'),(.45,'#EDF6FC'),(.8,'#E6F1F8'),(1,'#DCECF5')):
            g.setColorAt(stop,QColor(c))
        ellipse(p,x-r,y-r*.94,r*2,r*1.88,g)
        return
    if not soft:
        ellipse(p,x-r*.9,y+r*.72,r*1.8,r*.24,color('#102335',40))
    g=QRadialGradient(QPointF(x-r*.32,y-r*.42),r*1.65)
    g.setColorAt(0,QColor('#FFFFFF')); g.setColorAt(.45,QColor('#EDF6FC'))
    g.setColorAt(.8,QColor('#E6F1F8' if soft else '#B8D2E3'))
    g.setColorAt(1,QColor('#DCECF5' if soft else '#7FADCA'))
    ellipse(p,x-r,y-r*.94,r*2,r*1.88,g)
    if not soft:
        p.setPen(pen('#F9FDFF',1.3)); p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(x-r*.82,y-r*.78,r*1.64,r*1.55),40*16,90*16)
    for dx,dy in [(-.48,.22),(.5,-.14),(.18,.6),(-.35,-.5)]:
        ellipse(p,x+dx*r,y+dy*r,1.5,1.5,color('#FFFFFF',150))


def crystal(p,x,y,r,angle=0,c='#EFF8FF'):
    p.save(); p.translate(x,y); p.rotate(angle); p.setPen(pen(c,max(.65,r*.16)))
    for i in range(6):
        p.rotate(60); p.drawLine(QPointF(0,0),QPointF(0,-r))
        if r>3:
            for t in (.48,.75):
                p.drawLine(QPointF(0,-r*t),QPointF(-r*.19,-r*(t+.14)))
                p.drawLine(QPointF(0,-r*t),QPointF(r*.19,-r*(t+.14)))
    p.restore()


@dataclass
class Decoration:
    kind: str
    x: float
    y: float
    scale: float = 1
    id: str = field(default_factory=lambda:uuid.uuid4().hex[:12])
    params: dict = field(default_factory=dict)
    parent: str = ''
    window: str = ''
    offset_x: float = 0
    offset_y: float = 0
    vx: float = 0
    vy: float = 0
    pinned: bool = False

    def __post_init__(self):
        self.pinned=self.kind=='ball' and self.pinned is True
        if self.kind in ACCESSORIES: self.set_angle(self.params.get('angle',0))

    @property
    def angle(self):
        return self.params.get('angle',0) if self.kind in ACCESSORIES else 0

    def set_angle(self,value):
        if self.kind not in ACCESSORIES: return
        try: value=float(value)
        except (ValueError,TypeError): value=0
        self.params['angle']=180-(180-value)%360 if math.isfinite(value) else 0.0

    def rotate(self,degrees):
        if self.kind in ACCESSORIES: self.set_angle(self.angle+degrees)

    def local_rect(self):
        b=BOUNDS.get(self.kind,(-140,-40,280,50))
        if self.kind=='lights':
            w=self.params.get('width',380); h=self.params.get('height',230) if self.params.get('layout')=='around' else 48
            b=(0,-12,w,h+24)
        return QRectF(b[0]*self.scale,b[1]*self.scale,b[2]*self.scale,b[3]*self.scale)

    def rect(self):
        return QTransform().rotate(self.angle).mapRect(self.local_rect()).translated(self.x,self.y)

    def contains(self,x,y):
        point=QTransform().rotate(-self.angle).map(QPointF(x-self.x,y-self.y))
        return self.local_rect().contains(point)

    def to_dict(self):
        d=asdict(self); d.pop('vx'); d.pop('vy'); return d


def hat_crown_ledge(item):
    """Rasterize the original fabric crown into 6px world-space columns.

    The left-to-right contour has an outward normal (dy, -dx). Retain only
    upward-facing, reasonably gentle slopes after the drawing transform; the
    cuff, pom-poms and the Santa tip's final dive never become landing bars.
    """
    t=np.linspace(0,1,513)
    if item.kind=='tophat':
        lx=-28+56*t; ly=np.full_like(t,-44)
    elif item.kind=='beanie':
        theta=np.pi*(1-t)
        lx=33*np.cos(theta); ly=-4.5-32.5*np.sin(theta)
    elif item.kind=='santa':
        t=t[t<=.86]; u=1-t
        lx=-32*u**3-26*3*u*u*t+11*3*u*t*t+40*t**3
        ly=-55*3*u*u*t-73*3*u*t*t-28*t**3
    else:
        return None
    a=math.radians(item.angle); c,s=math.cos(a),math.sin(a)
    wx=item.x+item.scale*(lx*c-ly*s)
    wy=item.y+item.scale*(lx*s+ly*c)
    dx,dy=np.diff(wx),np.diff(wy)
    bearing=(dx>1e-8)&(np.abs(dy)<=1.3*dx)
    segments=np.flatnonzero(bearing)
    if not len(segments):
        return None
    left=float(wx[segments].min()); right=float(wx[segments+1].max())
    width=right-left
    if width<1:
        return None
    xs=left+np.minimum(np.arange(math.ceil(width/STEP)+1)*STEP,width)
    base=np.full(len(xs),np.inf)
    # Intersect the densely sampled segments with each column, keeping the
    # topmost surface rather than a bounding-box peak or a horizontal chord.
    for j in segments:
        inside=(xs>=wx[j]-1e-8)&(xs<=wx[j+1]+1e-8)
        ys=wy[j]+(xs[inside]-wx[j])*dy[j]/dx[j]
        base[inside]=np.minimum(base[inside],ys)
    if not np.isfinite(base).all():
        return None
    return ('deco:'+item.id,left,float(base.min()),width,
            dict(base=base,height_cap=hat_snow_caps(width),slump_ends=True))


class Scene:
    def __init__(self):
        self.items=[]
        self.selected=''
        self.windows=[]
        self.auto_plow=True

    def get(self,key):
        return next((i for i in self.items if i.id==key),None)

    def add(self,kind,x,y,scale=1,**params):
        item=Decoration(kind,x,y,scale,params=params); self.items.append(item); self.selected=item.id
        if kind=='snowman':
            for k,dx,dy,s in [('arms',0,-131,1),('face',0,-194,1),('nose',3,-185,1),
                                 ('tophat',0,-220,1),('scarf',0,-160,1),('mitten',-84,-136,.8)]:
                self.attach(Decoration(k,x+dx*scale,y+dy*scale,s*scale),item)
        if kind=='tree':
            for k,dx,dy,s in [('star',0,-318,1),('bauble',-30,-219,1),('bauble',43,-176,1),
                                 ('bauble',-60,-126,1),('bauble',50,-77,1),('candy',-18,-119,.9),
                                 ('bow',20,-233,.7),('present',-72,-3,1),('present',66,0,.8)]:
                child=Decoration(k,x+dx*scale,y+dy*scale,s*scale,params={'color':random.choice(['#D45D60','#DDBD77','#8ABBCB'])})
                self.attach(child,item)
        return item

    def attach(self,child,parent):
        if child not in self.items: self.items.append(child)
        child.parent=parent.id
        child.offset_x=(child.x-parent.x)/parent.scale
        child.offset_y=(child.y-parent.y)/parent.scale
        child.params['_relative_scale']=child.scale/parent.scale
        child.window=''

    def descendants(self,key):
        children=[i for i in self.items if i.parent==key]
        return children+[d for c in children for d in self.descendants(c.id)]

    def remove(self,key):
        keys={key}|{i.id for i in self.descendants(key)}
        self.items=[i for i in self.items if i.id not in keys]
        self.selected=''

    def detach(self,item):
        item.parent=''; item.window=''

    def set_pinned(self,item,value):
        if item.kind!='ball': return
        if value:
            self.update_children()
            self.detach(item)
            item.vx=item.vy=0
        item.pinned=bool(value)

    def sync(self,windows):
        self.windows=windows
        wm={w.id:w for w in windows}
        for i in self.items:
            if i.window:
                w=wm.get(i.window)
                if not w:
                    i.window=''
                else:
                    i.x=w.x+i.offset_x; i.y=w.y+i.offset_y
                    if i.kind=='lights':
                        i.x=w.x; i.y=w.y-4; i.scale=1
                        i.params['width']=w.width
                        i.params['height']=w.height
        self.update_children()

    def update_children(self):
        # Recursive visits handle arbitrarily tall stacks, independent of list order.
        visited=set()
        def visit(i):
            if i.id in visited: return
            visited.add(i.id)
            if i.parent:
                parent=self.get(i.parent)
                if parent:
                    visit(parent)
                    i.x=parent.x+i.offset_x*parent.scale
                    i.y=parent.y+i.offset_y*parent.scale
                    i.scale=parent.scale*i.params.get('_relative_scale',1)
                else: i.parent=''
        for i in self.items: visit(i)

    def hit(self,x,y):
        for i in reversed(self.items):
            if i.contains(x,y):
                return i
        return None

    def bind(self,item,window):
        self.detach(item); item.window=window.id
        item.offset_x=item.x-window.x; item.offset_y=item.y-window.y

    def snowman_root(self,item):
        seen=set()
        while item and item.id not in seen:
            if item.kind=='snowman': return item
            seen.add(item.id); item=self.get(item.parent)
        return None

    def window_below_target(self,item):
        candidates=[w for w in self.windows if not w.panel and w.x<=item.x<=w.right]
        top=item.rect().top()
        return min(candidates,key=lambda w:(w.bottom>top,abs(w.bottom-top)),default=None)

    def place_snowman_under(self,item,window):
        item=self.snowman_root(item)
        if not item or window.panel: return False
        self.update_children()
        # Include hats and other group members so they also clear the content.
        top=min(i.rect().top() for i in [item]+self.descendants(item.id))
        clearance=max(240*item.scale,item.y-top)
        margin=min(90*item.scale,window.width/2)
        item.x=max(window.x+margin,min(window.right-margin,item.x))
        item.y=window.bottom+4+clearance
        item.vx=item.vy=0
        self.bind(item,window); self.update_children()
        return True

    @staticmethod
    def ball_center(item):
        return item.x,item.y-38*item.scale

    @staticmethod
    def ball_radius(item):
        return 40*item.scale

    @staticmethod
    def _bound_ball(item,world):
        # Free balls remain visible even at rest or after contact corrections.
        margin=40*item.scale
        left=min(margin,world.width/2); right=max(left,world.width-margin)
        x=max(left,min(right,item.x))
        if (item.x<x and item.vx<0) or (item.x>x and item.vx>0):
            item.vx*=-.4
        item.x=x
        if item.y>world.floor_y:
            item.y=world.floor_y; item.vy=0

    @staticmethod
    def ball_on_top(item,other):
        r=other.rect()
        # The ball's base must be above the other's middle. Small side-by-side
        # balls used to fall within the generous stacking snap distance too.
        return (item.y<r.center().y() and abs(item.x-other.x)<r.width()*.62
                and abs(item.y-r.top())<max(60,item.scale*50))

    def resolve_ball_collisions(self,dragging='',previous=None,world=None):
        balls=[i for i in self.items if i.kind=='ball' and not i.parent and not i.window]
        held=next((i for i in balls if i.id==dragging),None)
        target=(held.x,held.y) if held else None
        steps=1; fallback=1
        if held and previous is not None:
            dx,dy=target[0]-previous[0],target[1]-previous[1]
            fallback=1 if dx>=0 else -1
            # Sweep cursor movement in small increments so a fast drag cannot
            # skip over another circle between mouse events.
            stride=max(1,min(self.ball_radius(i) for i in balls)*.5)
            steps=max(1,math.ceil(math.hypot(dx,dy)/stride))
        for step in range(1,steps+1):
            if held and previous is not None:
                held.x=previous[0]+(target[0]-previous[0])*step/steps
                held.y=previous[1]+(target[1]-previous[1])*step/steps
            self._resolve_ball_contacts(balls,held,world,fallback)
        self.update_children()

    def _resolve_ball_contacts(self,balls,held,world,fallback):
        # The held ball has zero inverse mass: contact moves its neighbours,
        # never the cursor. Repeated passes propagate a shove through a chain.
        for _ in range(min(96,max(16,len(balls)*12))):
            overlap=False
            for j,a in enumerate(balls):
                for b in balls[j+1:]:
                    if a.pinned or b.pinned: continue
                    if held is not None and (a is held or b is held):
                        other=b if a is held else a
                        if self.ball_on_top(held,other): continue
                    ax,ay=self.ball_center(a); bx,by=self.ball_center(b)
                    dx,dy=bx-ax,by-ay
                    distance=math.hypot(dx,dy)
                    penetration=self.ball_radius(a)+self.ball_radius(b)-distance
                    if penetration<=.001: continue
                    wa,wb=(0 if a is held else 1),(0 if b is held else 1)
                    if not wa+wb: continue
                    overlap=True
                    if distance>1e-8:
                        nx,ny=dx/distance,dy/distance
                    else:
                        nx,ny=(fallback if a is held or held is None else -fallback),0
                    correction=penetration/(wa+wb)
                    a.x-=nx*correction*wa; a.y-=ny*correction*wa
                    b.x+=nx*correction*wb; b.y+=ny*correction*wb
                    if world is not None:
                        if wa: a.y=min(a.y,world.floor_y)
                        if wb: b.y=min(b.y,world.floor_y)
                    avx,avy=(a.vx,a.vy) if wa else (0,0)
                    bvx,bvy=(b.vx,b.vy) if wb else (0,0)
                    closing=(bvx-avx)*nx+(bvy-avy)*ny
                    if closing<0:
                        impulse=-closing/(wa+wb)
                        a.vx-=nx*impulse*wa; a.vy-=ny*impulse*wa
                        b.vx+=nx*impulse*wb; b.vy+=ny*impulse*wb
            if world is not None:
                for ball in balls:
                    if ball is not held and not ball.pinned: self._bound_ball(ball,world)
            if not overlap: break

    def push_plow_balls(self,item,oldx,dragging='',world=None):
        dx=item.x-oldx
        if not dx: return
        d=1 if dx>0 else -1
        start=d*oldx+72*item.scale; end=d*item.x+72*item.scale
        # Sweep the blade's front edge (local y=-39..0), not the cabin box.
        balls=[i for i in self.items if i.kind=='ball' and not i.parent and not i.window
               and i.id!=dragging]
        held=self.get(dragging)
        held_id=dragging if held and held.kind=='ball' else ''
        pushed=False
        for ball in sorted(balls,key=lambda b:d*b.x):
            if ball.pinned: continue
            cx,cy=self.ball_center(ball); radius=self.ball_radius(ball)
            dy=cy-max(item.y-39*item.scale,min(item.y,cy))
            if abs(dy)>=radius: continue
            reach=math.sqrt(radius*radius-dy*dy)
            if d*cx>=start-1 and d*cx-reach<end:
                pushed=True
                previous=(ball.x,ball.y)
                # The blade supplies the push; a held ball remains cursor-bound.
                target=d*(end+reach)
                ball.x=target
                if world is not None: self._bound_ball(ball,world)
                self.resolve_ball_collisions(held_id or ball.id,
                                             previous if not held_id else None,world)
        if world is not None and pushed:
            # The swept ball was temporarily cursor-like during the push. Free
            # it again so a chain can settle back from a blocked screen edge.
            self.resolve_ball_collisions(held_id,world=world)

    def drop(self,item,world,fling=0):
        # Accessories attach to a tree / snowman / ball; a ball can stack on a ball.
        candidates=[i for i in reversed(self.items) if i.id!=item.id and i not in self.descendants(item.id)
                    and i.kind in ('snowman','tree','ball')]
        for other in candidates:
            if item.kind in ACCESSORIES and other.rect().adjusted(-20,-20,20,20).contains(QPointF(item.x,item.y)):
                self.attach(item,other); self.update_children(); return
            if item.kind=='ball' and other.kind in ('ball','snowman'):
                r=other.rect()
                if self.ball_on_top(item,other):
                    item.x=other.x+max(-12,min(12,item.x-other.x)); item.y=r.top()+10*item.scale
                    item.vx=item.vy=0
                    self.attach(item,other); self.update_children(); return
        if item.kind=='ball' and item.pinned:
            self.detach(item); self._bound_ball(item,world)
            item.y=min(world.floor_y,max(78*item.scale,item.y))
            item.vx=item.vy=0
            self.update_children(); return
        for w in reversed(self.windows):
            if not w.panel and w.x<=item.x<=w.right and abs(item.y-w.y)<40:
                item.y=w.y-2; self.bind(item,w); return
        if item.kind=='ball':
            item.vx=max(-700,min(700,fling))
            item.vy=0
        elif item.kind in ('snowman','tree','plow'):
            if abs(item.y-world.floor_y)<55: item.y=world.floor_y

    def ledges(self):
        out=[]
        for i in self.items:
            if i.kind=='snowman':
                has_hat=any(c.kind in ('tophat','beanie','santa') for c in self.descendants(i.id))
                if not has_hat:
                    out.append(('deco:'+i.id,i.x-14*i.scale,i.y-225*i.scale,28*i.scale))
            elif i.kind in ('tophat','beanie','santa'):
                crown=hat_crown_ledge(i)
                if crown is not None:
                    out.append(crown)
        return out

    def _step_ball(self,i,dt,world):
        if i.pinned:
            i.vx=i.vy=0; return
        self._bound_ball(i,world)
        floor=world.floor_y
        for l in world.ledges.values():
            if not l.decorative and l.x<=i.x<=l.x+l.width and i.y<=l.y+2 and l.visible[l.index(i.x)]:
                floor=min(floor,l.y-l.heights[l.index(i.x)])
        if i.y<floor-1 or abs(i.vx)>1:
            oldx=i.x
            i.vy+=dt*280; i.x+=i.vx*dt; i.y+=i.vy*dt
            if i.y>=floor:
                i.y=floor; i.vy=0; i.vx*=max(0,1-dt*2.5)
                mass=world.scoop(i.x,i.y,18*i.scale,abs(i.x-oldx)*.35)
                i.scale=min(2.5,math.sqrt(i.scale*i.scale+mass/14000))
        elif i.y>floor:
            i.y=floor; i.vy=0
        self._bound_ball(i,world)

    def step(self,dt,world,dragging=''):
        balls=[i for i in self.items if i.kind=='ball' and not i.parent and not i.window]
        if balls:
            stride=max(1,min(self.ball_radius(i) for i in balls)*.5)
            travel=max(math.hypot(i.vx,i.vy)*dt for i in balls)
            steps=max(1,min(64,math.ceil(travel/stride)))
            for _ in range(steps):
                for i in balls:
                    if i.id!=dragging: self._step_ball(i,dt/steps,world)
                self.resolve_ball_collisions(dragging,world=world)
        for i in self.items:
            if i.id==dragging or i.parent or i.window: continue
            if i.kind=='plow' and self.auto_plow:
                direction=i.params.setdefault('direction',1)
                l=world.ledges.get(i.window or 'floor')
                if l:
                    dx=direction*dt*65
                    i.x+=dx; i.y=l.y
                    world.plow(i.x+direction*48*i.scale,i.y,direction,dx,26*i.scale)
                    self.push_plow_balls(i,i.x-dx,dragging,world)
                    if i.x>l.x+l.width-90*i.scale or i.x<l.x+90*i.scale:
                        i.params['direction']=-direction
        # Window-bound plows drive relative to their tracked ledge.
        for i in self.items:
            if i.kind=='plow' and i.window and self.auto_plow and i.id!=dragging:
                l=world.ledges.get(i.window)
                if l:
                    d=i.params.setdefault('direction',1); dx=d*dt*55
                    i.offset_x+=dx; i.x+=dx
                    world.plow(i.x+d*48*i.scale,i.y,d,dx,26*i.scale)
                    self.push_plow_balls(i,i.x-dx,dragging,world)
                    if i.offset_x>l.width-80*i.scale or i.offset_x<80*i.scale: i.params['direction']=-d
        self.update_children()


def draw_decoration(p:QPainter,item:Decoration,t=0):
    p.save(); p.translate(item.x,item.y); p.rotate(item.angle); p.scale(item.scale,item.scale)
    k=item.kind; c=item.params.get('color','#C44E53')
    p.setPen(Qt.NoPen)
    if k=='ball':
        snowball(p,0,-38,40)
    elif k=='snowman':
        ellipse(p,-74,-12,148,23,color('#061524',70))
        snowball(p,0,-56,61); snowball(p,0,-131,47); snowball(p,0,-195,34)
        for y in (-110,-136,-68):
            ellipse(p,-3,y,7,7,QColor('#243743')); ellipse(p,-2,y,2,2,QColor('#859BA7'))
    elif k=='tree':
        ellipse(p,-124,-9,248,23,color('#071321',80))
        g=QLinearGradient(-15,-45,20,0); g.setColorAt(0,QColor('#76553D')); g.setColorAt(1,QColor('#342D2C'))
        p.setBrush(g); p.drawRoundedRect(QRectF(-15,-55,30,56),5,5)
        for tip,base,w in [(-235,-27,129),(-278,-99,101),(-318,-171,69)]:
            path=QPainterPath(QPointF(0,tip))
            path.cubicTo(-w*.2,tip+45,-w*.68,base-19,-w,base-14)
            path.quadTo(-w*.53,base+10,0,base-1)
            path.quadTo(w*.68,base+9,w,base-14)
            path.cubicTo(w*.62,base-32,w*.24,tip+42,0,tip)
            g=QLinearGradient(-w,tip,w,base); g.setColorAt(0,QColor('#3E8066')); g.setColorAt(.5,QColor('#1F5948')); g.setColorAt(1,QColor('#103A34'))
            p.setBrush(g); p.setPen(pen('#386C59',1)); p.drawPath(path)
            p.setPen(pen('#65977C',1.1))
            for j in range(7):
                yy=tip+38+j*(base-tip-42)/7; ww=w*(yy-tip)/(base-tip)*.65
                p.drawLine(QPointF(-ww,yy+9),QPointF(0,yy)); p.drawLine(QPointF(0,yy),QPointF(ww,yy+5))
            path=QPainterPath(QPointF(-w*.84,base-14))
            path.quadTo(-w*.42,base-25,0,base-16); path.quadTo(w*.45,base-21,w*.86,base-13)
            p.setBrush(Qt.NoBrush); p.setPen(pen('#C5DFDF',3.5)); p.drawPath(path)
        # Small original golden garlands, with restrained warm bloom.
        for yy,ww in [(-225,46),(-158,80),(-86,110)]:
            path=QPainterPath(QPointF(-ww,yy)); path.quadTo(0,yy+36,ww,yy+6)
            p.setBrush(Qt.NoBrush); p.setPen(pen('#B69A5B',1.6)); p.drawPath(path)
            for j in range(7):
                u=j/6; x=-ww+u*ww*2; y=yy+30*math.sin(u*math.pi)
                glow(p,x,y,10,'#FFD083',55); ellipse(p,x-1.7,y-1.7,3.4,3.4,QColor('#FFE6AD'))
    elif k=='tophat':
        g=QLinearGradient(-30,-44,30,0); g.setColorAt(0,QColor('#496076')); g.setColorAt(.45,QColor('#233848')); g.setColorAt(1,QColor('#101E2A'))
        p.setBrush(g); p.drawRoundedRect(QRectF(-28,-44,56,42),5,5)
        p.setBrush(QColor('#B44C51')); p.drawRect(QRectF(-28,-13,56,10))
        ellipse(p,-43,-6,86,12,QColor('#203441')); ellipse(p,-39,-6,78,4,QColor('#587387'))
        ellipse(p,16,-17,11,8,QColor('#527D58')); ellipse(p,24,-16,5,5,QColor('#F29280'))
    elif k=='beanie':
        p.setBrush(QColor(c)); p.drawPie(QRectF(-33,-37,66,65),0,180*16)
        p.drawRoundedRect(QRectF(-36,-7,72,16),6,6)
        for x in range(-28,30,7): line(p,x,-4,x,6,'#E6A4A0',1.2)
        snowball(p,0,-39,9)
    elif k=='santa':
        path=QPainterPath(QPointF(-32,0)); path.cubicTo(-26,-55,11,-73,40,-28); path.quadTo(9,-49,22,0); path.closeSubpath()
        g=QLinearGradient(-30,-30,40,0); g.setColorAt(0,QColor('#D26B69')); g.setColorAt(1,QColor('#A02F43'))
        p.setBrush(g); p.drawPath(path)
        p.setBrush(QColor('#F3EFE5')); p.drawRoundedRect(QRectF(-37,-5,74,14),6,6); snowball(p,42,-28,11)
    elif k=='earmuffs':
        path=QPainterPath(QPointF(-35,0)); path.cubicTo(-46,-61,44,-61,35,0)
        p.setPen(pen('#CEA978',7)); p.setBrush(Qt.NoBrush); p.drawPath(path)
        ellipse(p,-44,-11,20,27,QColor(c)); ellipse(p,24,-11,20,27,QColor(c))
        ellipse(p,-41,-9,14,22,QColor('#E8A6A0')); ellipse(p,27,-9,14,22,QColor('#E8A6A0'))
    elif k=='scarf':
        p.setBrush(QColor(c)); p.drawRoundedRect(QRectF(-39,-8,78,20),8,8)
        path=QPainterPath(QPointF(15,4)); path.lineTo(34,8); path.lineTo(39,60); path.quadTo(29,69,19,60); path.closeSubpath(); p.drawPath(path)
        for y in (25,41,55): line(p,21,y,36,y+3,'#E6B997',3)
        for x in range(22,39,4): line(p,x,60,x+1,67,'#C96964',2)
        line(p,-27,-1,27,1,'#F3B8A4',1.2)
    elif k=='face':
        for x in (-15,15):
            ellipse(p,x-3,-7,6,7,QColor('#263A47')); ellipse(p,x-2,-6,1.8,1.8,QColor('#EBF6FF'))
        for j in range(5):
            a=.35+j*.6; x=-math.cos(a)*17; y=12+math.sin(a)*10
            ellipse(p,x-2,y-2,4,4,QColor('#324856'))
        ellipse(p,-28,7,10,5,color('#ECA6A6',105)); ellipse(p,18,7,10,5,color('#ECA6A6',105))
    elif k=='nose':
        path=QPainterPath(QPointF(0,-6)); path.quadTo(17,-7,33,1); path.quadTo(12,8,0,7); path.closeSubpath()
        g=QLinearGradient(0,-6,0,9); g.setColorAt(0,QColor('#FFC077')); g.setColorAt(1,QColor('#D66C3E'))
        p.setBrush(g); p.drawPath(path); line(p,7,-4,6,2,'#CA693C',1)
    elif k=='arms':
        for d in (-1,1):
            line(p,d*32,6,d*84,-19,'#705547',5)
            line(p,d*64,-10,d*71,-38,'#7D6251',3)
            line(p,d*80,-18,d*91,-13,'#7D6251',2)
            line(p,d*76,-16,d*86,-31,'#8F7460',2)
    elif k=='mitten':
        p.setBrush(QColor(c)); p.drawRoundedRect(QRectF(-12,-20,26,34),11,11)
        p.drawRoundedRect(QRectF(-20,-5,14,16),6,6)
        p.setBrush(QColor('#F0D3B7')); p.drawRoundedRect(QRectF(-13,10,29,10),3,3)
        for x in range(-8,14,5): line(p,x,12,x,18,'#B99D83',1)
    elif k=='pipe':
        path=QPainterPath(QPointF(0,0)); path.cubicTo(18,0,9,22,31,14)
        p.setPen(pen('#79503A',5)); p.drawPath(path)
        p.setBrush(QColor('#9C6744')); p.setPen(Qt.NoPen); p.drawRoundedRect(QRectF(25,-4,19,23),5,5)
        ellipse(p,25,-6,19,7,QColor('#4B372C'))
    elif k=='broom':
        line(p,0,7,0,-108,'#AB8058',5)
        path=QPainterPath(QPointF(-7,-30)); path.lineTo(-23,9); path.quadTo(0,19,23,9); path.lineTo(7,-30); path.closeSubpath()
        p.setBrush(QColor('#D0AC69')); p.drawPath(path)
        for x in range(-18,21,5): line(p,x,9,x*.28,-27,'#997A48',1.2)
        line(p,-10,-23,10,-23,'#A84946',5)
    elif k=='bauble':
        line(p,0,-18,0,-11,'#DBC387',1)
        g=QRadialGradient(QPointF(-5,-5),25); g.setColorAt(0,QColor('#FBE2CC')); g.setColorAt(.3,QColor(c)); g.setColorAt(1,QColor('#632D41'))
        ellipse(p,-13,-10,26,27,g); ellipse(p,-7,-6,5,7,color('#FFFFFF',140))
        p.setBrush(QColor('#CDB275')); p.drawRoundedRect(QRectF(-4,-14,8,5),1,1)
    elif k in ('star','angel'):
        if k=='angel':
            ellipse(p,-27,-10,30,18,QColor('#E6E9D8')); ellipse(p,0,-10,28,18,QColor('#E6E9D8'))
            path=QPainterPath(QPointF(0,-12)); path.lineTo(-19,23); path.quadTo(0,29,19,23); path.closeSubpath(); p.setBrush(QColor('#CEB375')); p.drawPath(path)
            ellipse(p,-8,-27,16,17,QColor('#FFE1BC'))
            p.setPen(pen('#F5D58B',2)); p.setBrush(Qt.NoBrush); p.drawEllipse(QRectF(-11,-33,22,7))
        else:
            glow(p,0,0,39,'#FFDA82',70)
            g=QLinearGradient(-20,-20,15,25); g.setColorAt(0,QColor('#FFF0B2')); g.setColorAt(1,QColor('#B88A3D'))
            p.setBrush(g); p.setPen(pen('#EACF82',1)); p.drawPath(star_path(0,0,22))
            line(p,0,-16,0,1,'#FFF7D5',1)
    elif k=='candy':
        path=QPainterPath(QPointF(6,27)); path.lineTo(6,-12); path.cubicTo(6,-30,-14,-29,-12,-11)
        p.setPen(pen('#FFF4E6',8)); p.drawPath(path)
        for y in range(-8,26,10): line(p,3,y,9,y+4,'#CF5660',4)
        line(p,-14,-18,-10,-15,'#CF5660',4); line(p,-7,-25,-4,-20,'#CF5660',4)
    elif k=='bow':
        p.setBrush(QColor(c)); p.setPen(pen('#F09C8F',1))
        for d in (-1,1):
            path=QPainterPath(QPointF(0,0)); path.cubicTo(d*40,-34,d*37,25,0,3); p.drawPath(path)
            path=QPainterPath(QPointF(d*3,3)); path.lineTo(d*19,29); path.lineTo(d*8,25); path.lineTo(d*7,33); path.closeSubpath(); p.drawPath(path)
        ellipse(p,-6,-6,12,14,QColor('#D67970'))
    elif k=='snowflake': crystal(p,0,0,19,0,'#D9ECF0')
    elif k=='present':
        p.setBrush(QColor(c)); p.drawRoundedRect(QRectF(-30,-31,60,32),3,3)
        p.setBrush(QColor('#DCBF84')); p.drawRect(QRectF(-4,-32,8,33)); p.drawRect(QRectF(-31,-25,62,6))
        p.setPen(pen('#EFD59B',3)); p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(-18,-42,19,13)); p.drawEllipse(QRectF(0,-42,19,13))
    elif k=='plow':
        direction=item.params.get('direction',1)
        p.scale(direction,1)
        ellipse(p,-60,-6,120,16,color('#081725',80))
        p.setBrush(QColor('#BF674F')); p.drawRoundedRect(QRectF(-53,-37,96,28),8,8)
        p.setBrush(QColor('#E5AA64')); p.drawRoundedRect(QRectF(-33,-65,47,38),7,7)
        p.setBrush(QColor('#1C4053')); p.drawRoundedRect(QRectF(-25,-59,31,22),4,4)
        line(p,-21,-56,-8,-39,'#63929E',2)
        p.setBrush(QColor('#ECD5AA')); p.drawRoundedRect(QRectF(-38,-69,56,7),3,3)
        for x in (-33,28):
            ellipse(p,x-14,-22,28,28,QColor('#20323C')); ellipse(p,x-8,-16,16,16,QColor('#8C9BA0')); ellipse(p,x-3,-11,6,6,QColor('#DFBD78'))
        path=QPainterPath(QPointF(46,-32)); path.quadTo(39,-9,48,0); path.lineTo(72,-5); path.lineTo(67,-39); path.closeSubpath()
        g=QLinearGradient(43,-36,72,0); g.setColorAt(0,QColor('#CEDDE2')); g.setColorAt(.5,QColor('#88A6B3')); g.setColorAt(1,QColor('#D4E8EE'))
        p.setBrush(g); p.drawPath(path)
        glow(p,35,-31,19,'#FFD98F',70); ellipse(p,32,-34,7,6,QColor('#FFE7AB'))
        glow(p,-9,-72,12,'#F8BD68',65); ellipse(p,-13,-76,8,7,QColor('#EEAF61'))
    elif k=='lights': draw_lights(p,item.params,t)
    p.restore()


def draw_lights(p,params,t):
    width=params.get('width',380); height=params.get('height',220)
    layout=params.get('layout','swag'); style=params.get('style','round')
    colors=COLORWAYS.get(params.get('colorway','multicolor'),[params.get('color','#C0DCFF')])
    mode=params.get('animation','twinkle')
    points=[]
    if layout=='around':
        for side,length in enumerate((width,height,width,height)):
            for j in range(max(2,int(length/23))):
                u=j/max(1,int(length/23))
                points.append((u*width,0) if side==0 else (width,u*height) if side==1 else ((1-u)*width,height) if side==2 else (0,(1-u)*height))
        points.append(points[0])
    else:
        n=max(7,int(width/23))
        for j in range(n+1):
            u=j/n; points.append((u*width,math.sin(u*math.pi)*(32 if layout=='swag' else 9)))
    path=QPainterPath(QPointF(*points[0]))
    for x,y in points[1:]: path.lineTo(x,y)
    p.setPen(pen('#10292D',3.4)); p.setBrush(Qt.NoBrush); p.drawPath(path)
    p.setPen(pen('#617368',.8)); p.drawPath(path)
    for j,(x,y) in enumerate(points[:-1] if layout=='around' else points):
        c=colors[j%len(colors)]
        a=.78+.22*math.sin(t*1.7+j*1.93) if mode=='twinkle' else (.27+.73*max(0,math.sin(t*2.6-j*.55))**3) if mode=='chase' else 1
        line(p,x,y,x,y+6,'#465448',2)
        p.setOpacity(a)
        p.drawPixmap(QPointF(x-28,y-17),bulb_sprite(style,c,j%3))
        p.setOpacity(1)


_BULBS={}

def bulb_sprite(style,c,variation=0):
    key=(style,c,variation if style=='icicle' else 0)
    if key in _BULBS: return _BULBS[key]
    pix=QPixmap(56,64); pix.fill(Qt.transparent)
    p=QPainter(pix); p.setRenderHint(QPainter.Antialiasing)
    x,y=28,17
    glow(p,x,y+10,23 if style!='mini' else 16,c,65)
    if style=='icicle':
        p.setBrush(QColor(c)); p.setPen(Qt.NoPen)
        path=QPainterPath(QPointF(x-3,y+6)); path.lineTo(x+3,y+6); path.lineTo(x,y+24+variation*4); path.closeSubpath(); p.drawPath(path)
    elif style=='retro':
        p.setBrush(QColor(c)); p.setPen(Qt.NoPen)
        path=QPainterPath(QPointF(x-4,y+7)); path.quadTo(x-8,y+17,x,y+20); path.quadTo(x+8,y+17,x+4,y+7); path.closeSubpath(); p.drawPath(path)
    else:
        r=2.3 if style=='mini' else 4.2
        ellipse(p,x-r,y+7,r*2,r*2.4,QColor(c))
    ellipse(p,x-1,y+8,2,3,QColor('#FFF8E2')); p.end()
    if len(_BULBS)>256: _BULBS.clear()
    _BULBS[key]=pix
    return pix
