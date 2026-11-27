"""Transparent native desktop window; input is opt-in and always escapable."""
import math
import random
import time
from PySide6.QtCore import Qt, QTimer, QPointF, QRectF, Signal, QPoint
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegion, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget, QMenu
from .snow import SnowWorld, STEP
from .decorations import Scene, draw_decoration, crystal, glow, Decoration, ACCESSORIES, ROTATION_STEP, pen, color
from .theme import font, STYLE
from .icons import install_window_icon

SCOOP_SCALE_MASS=4000  # Gathering needs 2.5 times the former 1600 mass per scale².


def scoop_scale(mass,maximum=2.5):
    return max(.24,min(maximum,math.sqrt(mass/SCOOP_SCALE_MASS)))


def decoration_clip_region(rect, windows):
    """Approximate pages above desktop art, while retaining title-bar effects.

    This is painter clipping in one always-on-top overlay, not OS stacking.
    """
    region=QRegion(rect)
    for window in windows:
        region-=QRegion(QRectF(*window.client_rect).toAlignedRect())
    return region


class Overlay(QWidget):
    mode_changed=Signal(bool)
    selection_changed=Signal()
    request_panel=Signal()
    status=Signal(str)

    def __init__(self,tracker,screen,parent=None):
        flags=Qt.FramelessWindowHint|Qt.Tool|Qt.WindowStaysOnTopHint|Qt.WindowTransparentForInput
        super().__init__(parent,flags)
        install_window_icon(self)
        self.setObjectName('snowdesktop-overlay')
        self.setWindowTitle('SnowDesktop-overlay')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setGeometry(screen.geometry())
        self.tracker=tracker
        self.world=SnowWorld(self.width(),self.height())
        self.scene=Scene()
        self.editing=False
        self.decorations_visible=True
        self.front_snow=False
        self.steady_snow=False
        self.quality=1
        self.dragging=''
        self.rotating=''
        self.drag_offset=QPointF()
        self.scooping=False
        self.scoop_mass=0
        self.last_mouse=None
        self.mouse_velocity=0
        self.left_press=None
        self.right_press=None
        self.right_item=''
        self.right_moved=False
        self.particle_region=QRegion(self.rect())
        self.decoration_region=QRegion(self.rect())
        self.sprite_cache={}
        self.art_cache={}
        self.drift_paths=[]
        self.last=time.perf_counter()
        self.poll_last=self.last
        self.last_render=0
        self.frame_ms=0
        self.paint_ms=0
        self._input_shape_key=None
        self.poll_timer=QTimer(self)
        self.poll_timer.timeout.connect(self.poll_windows)
        self.poll_timer.start(67)  # 15 Hz geometry, separate from animation.
        self.timer=QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)
        self.poll_windows()

    def register(self):
        self.tracker.excluded.add(str(int(self.winId())))

    def set_editing(self,value):
        self.editing=bool(value)
        self.setWindowFlag(Qt.WindowTransparentForInput,not value)
        self._input_shape_key=None
        self.show(); self.register()
        self.setCursor(Qt.CrossCursor if value else Qt.ArrowCursor)
        if value:
            self.activateWindow(); self.setFocus(Qt.OtherFocusReason)
        else:
            self.finish_drag()
        self.update_input_shape()
        self.mode_changed.emit(value)
        self.update()

    def toggle_visible(self):
        self.decorations_visible=not self.decorations_visible
        if not self.decorations_visible and self.editing:
            self.set_editing(False)
        self.update()

    def local_windows(self,windows):
        # Trackers use physical desktop coordinates. Qt paints device-independent
        # coordinates; Linux is usually 1×, Windows can have per-monitor scaling.
        from .window_tracker import WindowInfo
        dpr=self.devicePixelRatioF()
        origin=self.geometry().topLeft()
        return [WindowInfo(w.id,w.x/dpr-origin.x(),w.y/dpr-origin.y(),w.width/dpr,w.height/dpr,
                           w.title,w.app,w.panel,
                           tuple(v/dpr for v in w.frame_extents) if w.frame_extents is not None else None)
                for w in windows]

    def poll_windows(self):
        now=time.perf_counter(); dt=now-self.poll_last; self.poll_last=now
        windows=self.local_windows(self.tracker.poll())
        self.scene.sync(windows)
        self.world.sync(windows,dt,self.scene.ledges() if self.decorations_visible else ())
        region=QRegion(self.rect())
        for w in windows:
            region-=QRegion(QRectF(w.x,w.y,w.width,w.height).toAlignedRect())
        self.particle_region=region
        self.decoration_region=decoration_clip_region(self.rect(),windows)
        self.update_input_shape()
        self.build_drifts()

    def update_input_shape(self):
        # Preserve access to XFCE's tray even while the rest of the overlay is
        # interactive. Input shapes do not change the transparent visual surface.
        if not self.editing or not getattr(self.tracker,'dpy',None):
            return
        panels=[w for w in self.scene.windows if w.panel]
        key=(int(self.winId()),self.width(),self.height(),tuple((w.x,w.y,w.width,w.height) for w in panels))
        if key==self._input_shape_key: return
        rects=[(0,0,self.width(),self.height())]
        for w in panels:
            a,b,c,d=math.floor(w.x),math.floor(w.y),math.ceil(w.right),math.ceil(w.bottom)
            remaining=[]
            for x,y,ww,hh in rects:
                left,top,right,bottom=max(x,a),max(y,b),min(x+ww,c),min(y+hh,d)
                if right<=left or bottom<=top:
                    remaining.append((x,y,ww,hh)); continue
                if y<top: remaining.append((x,y,ww,top-y))
                if bottom<y+hh: remaining.append((x,bottom,ww,y+hh-bottom))
                if x<left: remaining.append((x,top,left-x,bottom-top))
                if right<x+ww: remaining.append((right,top,x+ww-right,bottom-top))
            rects=remaining
        try:
            from Xlib import X
            from Xlib.ext import shape
            # X Shape coordinates are physical pixels, unlike Qt's UI geometry.
            ratio=self.devicePixelRatioF()
            physical=[tuple(round(v*ratio) for v in rect) for rect in rects]
            native=self.tracker.dpy.create_resource_object('window',int(self.winId()))
            native.shape_rectangles(shape.SO.Set,shape.SK.Input,X.Unsorted,0,0,physical)
            self.tracker.dpy.flush()
            self._input_shape_key=key
        except Exception:
            # Qt's full overlay input remains usable; panel + Esc stay available.
            pass

    def build_drifts(self):
        paths=[]
        for l in self.world.ledges.values():
            h=l.heights
            if max(h,default=0)<.1: continue
            visible=l.visible
            i=0
            while i<len(h):
                if not visible[i] or h[i]<1.5: i+=1; continue
                start=i
                while i+1<len(h) and visible[i+1] and h[i+1]>=1.5: i+=1
                end=i
                # Draw only settled mounds. Rounded toes meet the real landing
                # surface without vertical end walls or a full-ledge shelf.
                x0=l.x+start*STEP-STEP*.5
                x1=l.x+min(l.width,end*STEP)+STEP*.5
                if l.base is not None:
                    x0=max(l.x,x0); x1=min(l.x+l.width,x1)
                origin=QPointF(x0,l.base_y(start))
                path=QPainterPath(origin)
                prev=origin
                for j in range(start,end+1):
                    curr=QPointF(l.x+min(l.width,j*STEP),l.surface_y(j))
                    path.quadTo(prev,(prev+curr)*.5)
                    prev=curr
                toe=QPointF(x1,l.base_y(end))
                path.quadTo(prev,(prev+toe)*.5)
                path.quadTo(toe,toe)
                if l.base is not None:
                    # Follow the crown home, using the same smoothing as the
                    # top. Closing with a straight chord would fill a slab
                    # beneath curved/rotated caps, even with correct physics.
                    prev=toe
                    for j in range(end,start-1,-1):
                        curr=QPointF(l.x+min(l.width,j*STEP),l.base_y(j))
                        path.quadTo(prev,(prev+curr)*.5)
                        prev=curr
                    path.quadTo(prev,(prev+origin)*.5)
                    path.quadTo(origin,origin)
                path.closeSubpath()
                paths.append((l,path,start,end))
                i+=1
        self.drift_paths=paths

    def tick(self):
        now=time.perf_counter(); dt=min(.05,now-self.last); self.last=now
        if self.steady_snow:
            self.quality=1
            if self.timer.interval()!=16:
                self.timer.setInterval(16)
        if self.decorations_visible:
            start=time.perf_counter()
            self.world.step(dt,self.quality)
            self.scene.step(dt,self.world,self.dragging)
            if now-self.last_render>.075:
                self.build_drifts(); self.last_render=now
            self.update()
            self.frame_ms=.95*self.frame_ms+.05*((time.perf_counter()-start)*1000)
            if not self.steady_snow and self.frame_ms+self.paint_ms>14:
                self.quality=max(.45,self.quality-.005)
            # Preserve CPU headroom on software compositors. Return to 60 Hz only
            # when the measured paint cost falls well below the threshold.
            if not self.steady_snow and self.paint_ms+self.frame_ms>19 and self.timer.interval()==16:
                self.timer.setInterval(33)
            elif self.paint_ms+self.frame_ms<11 and self.timer.interval()==33:
                self.timer.setInterval(16)

    def sprite(self,f):
        size=round(f.size*4)/4 if f.visual else round(f.size)
        key=(f.depth,size,round(f.angle/30)%12 if f.depth==2 else 0, f.chunk)
        if key in self.sprite_cache: return self.sprite_cache[key]
        pix=QPixmap(32,32); pix.fill(Qt.transparent)
        p=QPainter(pix); p.setRenderHint(QPainter.Antialiasing)
        s=key[1]
        if f.depth==2 and not f.chunk:
            glow(p,16,16,12,'#DCEDFF',30)
            crystal(p,16,16,s,key[2]*30,'#F0F8FF')
        else:
            g=QRadialGradient(QPointF(16,16),s*1.6)
            g.setColorAt(0,color('#F4FBFF',225 if f.depth else 130))
            g.setColorAt(.5,color('#E0F0FF',170 if f.depth else 80))
            g.setColorAt(1,color('#C5E1FF',0))
            p.setPen(Qt.NoPen); p.setBrush(g); p.drawEllipse(QPointF(16,16),s*1.6,s*1.6)
        p.end(); self.sprite_cache[key]=pix; return pix

    def draw_item(self,p,item):
        if item.kind=='lights':
            draw_decoration(p,item,self.world.elapsed); return
        # Rasterize original vectors once per size/color. Scene motion only blits.
        key=(item.kind,round(item.scale,3),item.params.get('color',''),item.params.get('direction',1),round(self.devicePixelRatioF(),2))
        cached=self.art_cache.get(key)
        if cached is None:
            r=item.local_rect().adjusted(-25,-25,25,25)
            dpr=self.devicePixelRatioF()
            pix=QPixmap(max(1,math.ceil(r.width()*dpr)),max(1,math.ceil(r.height()*dpr)))
            pix.setDevicePixelRatio(dpr); pix.fill(Qt.transparent)
            pp=QPainter(pix); pp.setRenderHint(QPainter.Antialiasing); pp.translate(-r.x(),-r.y())
            clone=Decoration(item.kind,0,0,item.scale,params={**item.params,'angle':0})
            draw_decoration(pp,clone); pp.end()
            cached=(pix,r.topLeft()); self.art_cache[key]=cached
            if len(self.art_cache)>240:
                self.art_cache={key:cached}
        pix,offset=cached
        p.save(); p.translate(item.x,item.y); p.rotate(item.angle)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(offset,pix); p.restore()

    def paintEvent(self,event):
        paint_start=time.perf_counter()
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        if not self.decorations_visible:
            p.end(); return
        p.save()
        if not self.front_snow: p.setClipRegion(self.particle_region)
        for f in self.world.flakes:
            p.drawPixmap(QPointF(f.x-16,f.y-16),self.sprite(f))
        p.restore()
        p.save()
        p.setClipRegion(self.decoration_region)
        for l,path,start,end in self.drift_paths:
            p.setPen(Qt.NoPen)
            from PySide6.QtGui import QLinearGradient
            base=l.base_y((start+end)//2)
            g=QLinearGradient(0,base-25,0,base+2)
            g.setColorAt(0,QColor('#FFFFFF')); g.setColorAt(.63,QColor('#F4FAFF')); g.setColorAt(1,QColor('#C2DCEB'))
            p.setBrush(g); p.drawPath(path)
            if not l.decorative and l.id!='floor':
                # Fine, limited icicles stay within the ledge strip.
                for j in range(start+5,end-2,11):
                    h=l.heights[j]
                    if h>12:
                        x=l.x+j*STEP; length=min(23,(h-12)*.8)*(0.65+.35*math.sin(j*3.1)**2)
                        base=l.base_y(j)
                        ice=QPainterPath(QPointF(x-2.4,base)); ice.lineTo(x+2.4,base); ice.lineTo(x+.3,base+length); ice.closeSubpath()
                        p.setBrush(color('#D8F1FF',190)); p.drawPath(ice)
        for item in self.scene.items:
            self.draw_item(p,item)
        if self.editing:
            item=self.scene.get(self.scene.selected)
            if item:
                # Four quiet corner ticks leave the sides completely open.
                hint=color('#D1DFE3',45 if self.scooping else 100)
                p.setBrush(Qt.NoBrush); p.setPen(QPen(hint,1,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
                r=item.rect().adjusted(-6,-6,6,6)
                ticks=QPainterPath()
                for point,dx,dy in ((r.topLeft(),1,1),(r.topRight(),-1,1),
                                    (r.bottomLeft(),1,-1),(r.bottomRight(),-1,-1)):
                    ticks.moveTo(point+QPointF(dx*8,0)); ticks.lineTo(point)
                    ticks.lineTo(point+QPointF(0,dy*8))
                p.drawPath(ticks)
                if item.kind in ACCESSORIES:
                    p.setPen(QPen(color('#D1DFE3',145),1,Qt.SolidLine,Qt.RoundCap))
                    knob=self.rotation_handle(item)
                    p.drawLine(QPointF(item.x,item.y),knob)
                    p.setBrush(color('#D1DFE3',150)); p.drawEllipse(knob,3.5,3.5)
        p.restore()
        if self.editing:
            chip=QRectF(self.width()/2-236,24,472,45)
            p.setPen(pen('#7B7460',1)); p.setBrush(color('#0B2233',242)); p.drawRoundedRect(chip,22,22)
            p.setFont(font(10)); p.setPen(QColor('#F1DCAC'))
            p.drawText(chip,Qt.AlignCenter,'装饰模式   ·   按住左键拖动积雪堆雪球   ·   Esc 完成')
        p.end()
        self.paint_ms=.95*self.paint_ms+.05*((time.perf_counter()-paint_start)*1000)

    def add_item(self,kind,x=None,y=None,params=None):
        self.decorations_visible=True
        x=self.width()*.57 if x is None else x
        y=self.world.floor_y if y is None else y
        if kind in ACCESSORIES and y==self.world.floor_y: y-=160
        if kind=='lights' and y==self.world.floor_y: x-=170; y-=260
        item=self.scene.add(kind,x,y,**(params or {}))
        self.scene.update_children(); self.selection_changed.emit(); self.update()
        return item

    def hit_item(self,x,y):
        # Hidden parts cannot steal selection from the page above them.
        if not self.decoration_region.contains(QPoint(math.floor(x),math.floor(y))):
            return None
        item=self.scene.get(self.scene.selected)
        if self.rotation_hit(item,QPointF(x,y)): return item
        return self.scene.hit(x,y)

    def rotation_handle(self,item):
        # A short arm follows the local angle; no enclosing rotation frame.
        a=math.radians(item.angle)
        length=max(30,min(46,36*item.scale))
        return QPointF(item.x+length*math.cos(a),item.y+length*math.sin(a))

    def rotation_hit(self,item,pos):
        if not self.editing or not item or item.kind not in ACCESSORIES: return False
        if self.scene.selected!=item.id: return False
        anchor=QPointF(item.x,item.y); arm=self.rotation_handle(item)-anchor; delta=pos-anchor
        if (pos-self.rotation_handle(item)).manhattanLength()<=12: return True
        length=math.hypot(arm.x(),arm.y()); radius=math.hypot(delta.x(),delta.y())
        along=(delta.x()*arm.x()+delta.y()*arm.y())/length
        across=abs(delta.x()*arm.y()-delta.y()*arm.x())/length
        return (12<along<length and across<4) or (abs(radius-length)<6 and not item.contains(pos.x(),pos.y()))

    def set_angle(self,item,angle):
        if item.kind not in ACCESSORIES: return
        item.set_angle(angle); self.selection_changed.emit(); self.update()

    def rotate_item(self,item,degrees):
        self.set_angle(item,item.angle+degrees)

    def mousePressEvent(self,e):
        if not self.editing: return
        pos=e.position(); x,y=pos.x(),pos.y()
        if y<70 and abs(x-self.width()/2)<240:
            self.set_editing(False); return
        item=self.hit_item(x,y)
        if e.button()==Qt.RightButton:
            self.right_press=QPointF(pos); self.right_item=item.id if item else ''
            self.right_moved=False
            self.last_mouse=(x,y,time.perf_counter()); self.mouse_velocity=0
            return
        if e.button()!=Qt.LeftButton: return
        self.last_mouse=(x,y,time.perf_counter()); self.mouse_velocity=0
        self.left_press=None
        if item and self.rotation_hit(item,pos):
            self.rotating=item.id
            self.update(); return
        if item:
            self.scene.selected=item.id
            self.scene.detach(item)
            self.dragging=item.id; self.drag_offset=pos-QPointF(item.x,item.y)
        else:
            self.scene.selected=''
            self.left_press=QPointF(pos)
        self.selection_changed.emit(); self.update()

    def start_ball(self,x,y):
        scale=scoop_scale(self.scoop_mass,1.6)
        ball=self.scene.add('ball',x,y,scale)
        self.dragging=ball.id; self.drag_offset=QPointF(0,-ball.scale*12)

    def mouseMoveEvent(self,e):
        if not self.editing: return
        pos=e.position(); now=time.perf_counter()
        rotating=self.scene.get(self.rotating)
        if rotating and e.buttons()&Qt.LeftButton:
            delta=pos-QPointF(rotating.x,rotating.y)
            if math.hypot(delta.x(),delta.y())>4:
                angle=math.degrees(math.atan2(delta.y(),delta.x()))
                self.set_angle(rotating,angle)
            return
        if self.last_mouse:
            dx=pos.x()-self.last_mouse[0]
            self.mouse_velocity=.55*self.mouse_velocity+.45*dx/max(.008,now-self.last_mouse[2])
        else: dx=0
        self.last_mouse=(pos.x(),pos.y(),now)
        if self.right_press is not None and e.buttons()&Qt.RightButton:
            if (pos-self.right_press).manhattanLength()>6:
                self.right_moved=True
        if self.left_press is not None and e.buttons()&Qt.LeftButton and not self.scooping:
            if (pos-self.left_press).manhattanLength()>6:
                self.scooping=True; self.scoop_mass=0
        item=self.scene.get(self.dragging)
        if self.scooping and e.buttons()&Qt.LeftButton and self.decoration_region.contains(pos.toPoint()):
            self.scoop_mass+=self.world.scoop(pos.x(),pos.y(),27,8)
            if not item and self.scoop_mass>10:
                self.start_ball(pos.x(),pos.y()); item=self.scene.get(self.dragging)
            if item: item.scale=scoop_scale(self.scoop_mass)
        if item and e.buttons()&Qt.LeftButton:
            oldx,oldy=item.x,item.y
            item.x=pos.x()-self.drag_offset.x(); item.y=pos.y()-self.drag_offset.y()
            if item.kind=='plow':
                d=1 if item.x>=oldx else -1; item.params['direction']=d
                self.world.plow(item.x+d*45*item.scale,item.y,d,item.x-oldx,28*item.scale)
                self.scene.push_plow_balls(item,oldx,self.dragging,self.world)
            elif item.kind=='ball':
                self.scene.resolve_ball_collisions(item.id,(oldx,oldy),self.world)
            self.scene.update_children()
        self.update()

    def mouseReleaseEvent(self,e):
        if e.button()==Qt.RightButton and self.right_press is not None:
            item=self.scene.get(self.right_item)
            short=(e.position()-self.right_press).manhattanLength()<=6 and not self.right_moved
            show_menu=short and not self.scooping and item is not None
            self.finish_drag()
            if show_menu and self.hit_item(e.position().x(),e.position().y()) is item:
                self.context_menu(e.globalPosition().toPoint(),item)
            return
        self.finish_drag()

    def finish_drag(self):
        item=self.scene.get(self.dragging)
        if item:
            self.scene.drop(item,self.world,self.mouse_velocity if self.last_mouse and time.perf_counter()-self.last_mouse[2]<.15 else 0)
        self.dragging=''; self.rotating=''; self.scooping=False; self.last_mouse=None; self.scoop_mass=0
        self.left_press=None
        self.right_press=None; self.right_item=''; self.right_moved=False
        self.poll_windows(); self.selection_changed.emit()

    def wheelEvent(self,e):
        item=self.scene.get(self.scene.selected)
        if self.editing and item:
            item.scale=max(.25,min(3,item.scale*(1.08 if e.angleDelta().y()>0 else 1/1.08)))
            if item.parent:
                parent=self.scene.get(item.parent)
                if parent: item.params['_relative_scale']=item.scale/parent.scale
            self.scene.update_children(); self.selection_changed.emit(); self.update()

    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Escape: self.set_editing(False)
        elif e.key() in (Qt.Key_Delete,Qt.Key_Backspace):
            self.scene.remove(self.scene.selected); self.selection_changed.emit(); self.update()
        elif e.key()==Qt.Key_Space:
            self.world.running=not self.world.running

    def build_context_menu(self,item):
        menu=QMenu(self); menu.setStyleSheet(STYLE)
        if item:
            self.scene.selected=item.id
            self.selection_changed.emit()
            if item.parent:
                menu.addAction('选择整组',lambda:self.select_parent(item))
        selected=self.scene.get(self.scene.selected)
        if selected:
            if selected.kind in ACCESSORIES:
                menu.addAction('顺时针旋转',lambda:self.rotate_item(selected,ROTATION_STEP))
                menu.addAction('逆时针旋转',lambda:self.rotate_item(selected,-ROTATION_STEP))
            if selected.kind=='ball':
                menu.addAction('取消固定' if selected.pinned else '固定',lambda:self.toggle_pin(selected))
            if self.scene.snowman_root(selected):
                menu.addAction('放到窗口下面',lambda:self.place_snowman_under())
            menu.addAction('放大',lambda:self.scale_selected(1.15))
            menu.addAction('缩小',lambda:self.scale_selected(1/1.15))
            menu.addAction('删除',lambda:self.delete_selected())
            menu.addSeparator()
        menu.addAction('打开面板',self.request_panel.emit)
        menu.addAction('完成装饰 · Esc',lambda:self.set_editing(False))
        return menu

    def context_menu(self,point,item):
        menu=self.build_context_menu(item)
        menu.exec(point); menu.deleteLater()

    def toggle_pin(self,item):
        self.scene.set_pinned(item,not item.pinned)
        self.selection_changed.emit(); self.update()

    def place_snowman_under(self,window=None):
        item=self.scene.snowman_root(self.scene.get(self.scene.selected))
        if not item:
            self.status.emit('请先选择一个雪人或它的配件。'); return False
        if window is None:
            window=self.scene.window_below_target(item)
        if window is None or window.panel:
            self.status.emit('没有合适的窗口，请在工坊列表中选择一个真实窗口。'); return False
        self.scene.place_snowman_under(item,window)
        self.scene.selected=item.id
        self.selection_changed.emit(); self.poll_windows(); self.update()
        self.status.emit('雪人已放到窗口下面，随窗口一起移动。')
        return True

    def select_parent(self,item):
        while item.parent and self.scene.get(item.parent): item=self.scene.get(item.parent)
        self.scene.selected=item.id; self.selection_changed.emit(); self.update()

    def scale_selected(self,factor):
        item=self.scene.get(self.scene.selected)
        if item:
            item.scale=max(.25,min(3,item.scale*factor))
            if item.parent and self.scene.get(item.parent):
                item.params['_relative_scale']=item.scale/self.scene.get(item.parent).scale
            self.scene.update_children(); self.update(); self.selection_changed.emit()

    def delete_selected(self):
        self.scene.remove(self.scene.selected); self.selection_changed.emit(); self.update()

    def dragEnterEvent(self,e):
        if e.mimeData().hasFormat('application/x-snow-decoration'):
            e.acceptProposedAction()

    def dragMoveEvent(self,e):
        e.acceptProposedAction()

    def dropEvent(self,e):
        if not e.mimeData().hasFormat('application/x-snow-decoration'): return
        import json
        data=json.loads(bytes(e.mimeData().data('application/x-snow-decoration')).decode())
        pos=e.position()
        item=self.add_item(data['kind'],pos.x(),pos.y(),data.get('params',{}))
        self.scene.drop(item,self.world); self.scene.update_children()
        self.selection_changed.emit(); e.acceptProposedAction()

    def resizeEvent(self,e):
        if hasattr(self,'world'):
            self.world.resize(self.width(),self.height()); self.poll_windows()
        super().resizeEvent(e)
