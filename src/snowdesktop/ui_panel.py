"""Chinese-first atelier panel with vector previews, palettes and window bindings."""
import json
from PySide6.QtCore import Qt, Signal, QMimeData, QPointF, QRectF, QSize, QTimer
from PySide6.QtGui import QPainter, QColor, QLinearGradient, QPixmap, QIcon, QDrag
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QSlider,
    QCheckBox,QComboBox,QScrollArea,QStackedWidget,QGridLayout,QLineEdit,QColorDialog,QFrame)
from .theme import STYLE,font
from .decorations import Decoration,draw_decoration,ACCESSORIES,BOUNDS,ROTATION_STEP,crystal,star_path,glow
from .icons import install_window_icon


class Header(QWidget):
    def __init__(self):
        super().__init__(); self.setFixedHeight(155)

    def paintEvent(self,e):
        p=QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor('#BCA773')); p.setFont(font(9,False,'Inter'))
        p.drawText(2,20,'A LITTLE WINTER, EVERYWHERE')
        p.setFont(font(35,False,'Cormorant Garamond')); p.setPen(QColor('#F2E5C7'))
        p.drawText(0,67,'Snow Desktop')
        p.setFont(font(17,False,'Noto Serif CJK SC')); p.setPen(QColor('#D7EBF5'))
        p.drawText(2,102,'下 雪 桌 面')
        p.setFont(font(9)); p.setPen(QColor('#9CB6C7')); p.drawText(2,132,'把冬夜的温柔，留在桌面上。')
        p.save(); p.translate(self.width()-31,45)
        glow(p,0,0,32,'#EFCB83',30)
        p.setPen(Qt.NoPen); p.setBrush(QColor('#E7D7AE')); p.drawEllipse(QPointF(0,0),13,13)
        p.setBrush(QColor('#0D2232')); p.drawEllipse(QPointF(7,-5),13,13)
        p.restore()
        for x,y,r in [(318,86,4),(358,110,3),(303,23,2),(379,82,2)]:
            crystal(p,x,y,r,20,'#8DADBE')
        p.end()


def icon_for(kind):
    pix=QPixmap(78,66); pix.fill(Qt.transparent)
    p=QPainter(pix); p.setRenderHint(QPainter.Antialiasing)
    b=BOUNDS.get(kind,(-70,-70,140,70)); s=min(64/b[2],51/b[3])
    item=Decoration(kind,39-(b[0]+b[2]/2)*s,33-(b[1]+b[3]/2)*s,s)
    if kind=='snowman':
        draw_decoration(p,item)
        for k,y in [('tophat',-220),('scarf',-160),('face',-194),('nose',-185)]:
            draw_decoration(p,Decoration(k,item.x,item.y+y*s,s))
    else: draw_decoration(p,item)
    p.end(); return QIcon(pix)


class PaletteButton(QPushButton):
    drag_started=Signal()
    def __init__(self,kind,label,params=None):
        super().__init__(label)
        self.kind=kind; self.params=params or {}; self.start=None
        self.setIcon(icon_for(kind)); self.setIconSize(QSize(49,43))
        self.setMinimumHeight(63); self.setToolTip('拖到桌面放置，也可单击添加')

    def mousePressEvent(self,e):
        self.start=e.position().toPoint(); super().mousePressEvent(e)

    def mouseMoveEvent(self,e):
        if self.start is not None and (e.position().toPoint()-self.start).manhattanLength()>9:
            self.drag_started.emit()
            mime=QMimeData(); mime.setData('application/x-snow-decoration',json.dumps({'kind':self.kind,'params':self.params}).encode())
            drag=QDrag(self); drag.setMimeData(mime); drag.setPixmap(self.icon().pixmap(70,70))
            drag.exec(Qt.CopyAction)
            self.start=None; self.setDown(False)
        else: super().mouseMoveEvent(e)

    def mouseReleaseEvent(self,e):
        if self.start is None: self.setDown(False); return
        self.start=None; super().mouseReleaseEvent(e)


class Panel(QWidget):
    save_requested=Signal(str)
    load_requested=Signal(str)
    quit_requested=Signal()
    notes_requested=Signal()
    minimize_requested=Signal()

    def __init__(self,overlay):
        super().__init__(overlay.parentWidget(),Qt.Tool|Qt.FramelessWindowHint|Qt.WindowStaysOnTopHint)
        install_window_icon(self)
        self.overlay=overlay
        self.setWindowTitle('下雪桌面 · 冬日工坊')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.setFixedWidth(460)
        self.resize(460,min(1050,overlay.screen().availableGeometry().height()-60))
        self.allow_hide=True
        self.closing=False
        self.drag_pos=None; self.custom_color='#DAA3E7'
        outer=QVBoxLayout(self); outer.setContentsMargins(0,0,0,0)
        card=QWidget(); card.setObjectName('night'); outer.addWidget(card)
        root=QVBoxLayout(card); root.setContentsMargins(24,16,24,20); root.setSpacing(13)
        top=QHBoxLayout(); tag=QLabel('✧  冬 日 工 坊'); tag.setObjectName('eyebrow'); top.addWidget(tag); top.addStretch()
        self.app_minimize_button=QPushButton('最小化'); self.app_minimize_button.setObjectName('tiny')
        self.app_minimize_button.clicked.connect(self.minimize_requested.emit); top.addWidget(self.app_minimize_button)
        hide=QPushButton('—'); self.minimize_button=hide; hide.setObjectName('tiny'); hide.setToolTip('收起面板，雪继续落'); hide.clicked.connect(self.hide); top.addWidget(hide)
        root.addLayout(top); root.addWidget(Header())
        self.snow_button=QPushButton('❄  正在下雪 · 点击停雪'); self.snow_button.setObjectName('primary')
        self.snow_button.clicked.connect(self.toggle_snow); root.addWidget(self.snow_button)
        row=QHBoxLayout(); self.edit_button=QPushButton('✥  装饰模式'); self.edit_button.setCheckable(True)
        self.edit_button.clicked.connect(lambda v:self.set_mode(v)); row.addWidget(self.edit_button)
        self.hide_button=QPushButton('收起桌面装饰'); self.hide_button.clicked.connect(self.hide_decorations); row.addWidget(self.hide_button)
        root.addLayout(row)
        tabs=QHBoxLayout(); self.tab_buttons=[]
        self.stack=QStackedWidget()
        for index,name in enumerate(('落雪','装饰工坊','灯光')):
            b=QPushButton(name); b.setCheckable(True); b.setChecked(index==0)
            b.clicked.connect(lambda _,i=index:self.set_tab(i)); tabs.addWidget(b); self.tab_buttons.append(b)
        root.addLayout(tabs)
        for page in (self.snow_page(),self.atelier_page(),self.lights_page()):
            scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); scroll.setWidget(page)
            self.stack.addWidget(scroll)
        root.addWidget(self.stack,1)
        self.selection=QLabel('选择装饰后，可滚轮缩放 · 右键管理')
        self.selection.setObjectName('muted'); root.addWidget(self.selection)
        tools=QHBoxLayout()
        for name,cb in [('＋ 放大',lambda:overlay.scale_selected(1.12)),('− 缩小',lambda:overlay.scale_selected(1/1.12)),('删除',overlay.delete_selected)]:
            b=QPushButton(name); b.setObjectName('tiny'); b.clicked.connect(cb); tools.addWidget(b)
        root.addLayout(tools)
        rotations=QHBoxLayout(); self.rotation_buttons=[]
        for name,step in [('顺时针旋转',ROTATION_STEP),('逆时针旋转',-ROTATION_STEP)]:
            b=QPushButton(name); b.setObjectName('tiny'); b.setEnabled(False)
            b.setAutoRepeat(True); b.setAutoRepeatDelay(380); b.setAutoRepeatInterval(100)
            b.pressed.connect(lambda degrees=step:self.rotate_selected(degrees))
            rotations.addWidget(b); self.rotation_buttons.append(b)
        root.addLayout(rotations)
        divider=QFrame(); divider.setFrameShape(QFrame.HLine); divider.setStyleSheet('color: #345163;'); root.addWidget(divider)
        row=QHBoxLayout(); self.look_name=QLineEdit('冬夜'); self.look_name.setPlaceholderText('布置名称'); row.addWidget(self.look_name)
        save=QPushButton('保存'); save.clicked.connect(lambda:self.save_requested.emit(self.look_name.text())); row.addWidget(save)
        root.addLayout(row)
        row=QHBoxLayout(); self.looks=QComboBox(); row.addWidget(self.looks,1)
        restore=QPushButton('恢复布置'); restore.clicked.connect(lambda:self.load_requested.emit(self.looks.currentData() or '')); row.addWidget(restore); root.addLayout(row)
        self.message=QLabel('本地保存 · 无需网络  /  ORIGINAL WINTER ART'); self.message.setObjectName('muted'); self.message.setWordWrap(True); root.addWidget(self.message)
        footer=QHBoxLayout(); info=QLabel('Esc 完成装饰  ·  托盘随时唤回'); info.setObjectName('muted'); footer.addWidget(info); footer.addStretch()
        quit_button=QPushButton('退出'); quit_button.setObjectName('tiny'); quit_button.clicked.connect(self.quit_requested.emit); footer.addWidget(quit_button); root.addLayout(footer)
        overlay.mode_changed.connect(self.mode_changed)
        overlay.selection_changed.connect(self.update_selection)
        overlay.status.connect(self.message.setText)
        self.window_timer=QTimer(self)
        self.window_timer.timeout.connect(self.refresh_windows); self.window_timer.start(1000)

    def page(self):
        w=QWidget(); layout=QVBoxLayout(w); layout.setContentsMargins(0,8,7,12); layout.setSpacing(14); return w,layout

    def section(self,layout,title,subtitle=None):
        label=QLabel(title); label.setObjectName('section'); layout.addWidget(label)
        if subtitle:
            l=QLabel(subtitle); l.setWordWrap(True); l.setObjectName('muted'); layout.addWidget(l)

    def snow_page(self):
        w,l=self.page()
        self.notes_button=QPushButton('打开冬日便签')
        self.notes_button.clicked.connect(self.notes_requested.emit); l.addWidget(self.notes_button)
        hint=QLabel('正文可直接编辑 · 关闭后点这里重新打开'); hint.setObjectName('muted'); l.addWidget(hint)
        self.section(l,'01  /  天气','轻雪慢慢落下，窗沿一点点变白。')
        row=QHBoxLayout(); row.addWidget(QLabel('降雪强度')); row.addStretch(); self.intensity_label=QLabel('绵绵冬雪  45%'); self.intensity_label.setObjectName('muted'); row.addWidget(self.intensity_label); l.addLayout(row)
        self.intensity=QSlider(Qt.Horizontal); self.intensity.setRange(0,100); self.intensity.setValue(45); self.intensity.valueChanged.connect(self.set_intensity); l.addWidget(self.intensity)
        row=QHBoxLayout(); row.addWidget(QLabel('风向与风力')); row.addStretch(); self.wind_label=QLabel('东风  20%'); self.wind_label.setObjectName('muted'); row.addWidget(self.wind_label); l.addLayout(row)
        self.wind=QSlider(Qt.Horizontal); self.wind.setRange(-100,100); self.wind.setValue(20); self.wind.valueChanged.connect(self.set_wind); l.addWidget(self.wind)
        self.steady=QCheckBox('保持降雪不变'); self.steady.setChecked(False); self.steady.toggled.connect(lambda v:setattr(self.overlay,'steady_snow',v)); l.addWidget(self.steady)
        hint=QLabel('雪太多可能会增加卡顿、占用更多 CPU'); hint.setObjectName('muted'); hint.setWordWrap(True); l.addWidget(hint)
        self.section(l,'02  /  落在哪里')
        self.front=QCheckBox('也落在窗口前方'); self.front.setChecked(False); self.front.toggled.connect(lambda v:setattr(self.overlay,'front_snow',v)); l.addWidget(self.front)
        hint=QLabel('默认：雪花落在空隙里，积在真实窗口顶端。\n慢移窗口带着雪走，快速晃动让积雪抖落。'); hint.setWordWrap(True); hint.setObjectName('muted'); l.addWidget(hint)
        row=QHBoxLayout(); b=QPushButton('清扫积雪'); b.clicked.connect(self.overlay.world.clear); row.addWidget(b)
        b=QPushButton('铺一层新雪'); b.clicked.connect(self.dust); b.setToolTip('立即铺上少量积雪，方便开始堆雪球'); row.addWidget(b); l.addLayout(row)
        self.section(l,'03  /  推雪与雪球','进入装饰模式，在积雪上按住左键拖动，收集成雪球。\n松手放下；左键拖动装饰，右键点击管理；拖到雪球顶端可叠放。')
        self.auto=QCheckBox('推雪车自动巡游'); self.auto.setChecked(True); self.auto.toggled.connect(lambda v:setattr(self.overlay.scene,'auto_plow',v)); l.addWidget(self.auto)
        b=self.palette('plow','派出推雪车'); l.addWidget(b)
        self.live_status=QLabel('窗口跟踪 · 15 Hz  /  动画 · 60 fps 目标'); self.live_status.setObjectName('muted'); self.live_status.setWordWrap(True); l.addWidget(self.live_status)
        l.addStretch(); return w

    def palette(self,kind,label):
        b=PaletteButton(kind,label)
        b.drag_started.connect(lambda:self.set_mode(True))
        b.clicked.connect(lambda:self.add(kind))
        return b

    def atelier_page(self):
        w,l=self.page()
        self.section(l,'01  /  先放一点冬天','拖出到桌面，也可以轻点添加。装饰会保留位置。')
        grid=QGridLayout()
        for j,(kind,label) in enumerate([('snowman','做好一个雪人'),('ball','一颗新雪球'),('tree','一棵常青树'),('plow','小小推雪车')]):
            grid.addWidget(self.palette(kind,label),j//2,j%2)
        l.addLayout(grid)
        self.section(l,'02  /  雪人的衣橱','拖配件到雪人上会自动成组；可自由摆放、缩放。')
        grid=QGridLayout()
        snow_keys=list(ACCESSORIES)[:11]
        for j,k in enumerate(snow_keys): grid.addWidget(self.palette(k,ACCESSORIES[k]),j//2,j%2)
        l.addLayout(grid)
        self.section(l,'03  /  树上的小心意')
        grid=QGridLayout()
        for j,k in enumerate(list(ACCESSORIES)[11:]): grid.addWidget(self.palette(k,ACCESSORIES[k]),j//2,j%2)
        l.addLayout(grid)
        self.section(l,'04  /  依着窗沿')
        self.attach_windows=QComboBox(); l.addWidget(self.attach_windows)
        b=QPushButton('把选中装饰放到这个窗口上'); b.clicked.connect(self.bind_selected); l.addWidget(b)
        self.under_window_button=QPushButton('把选中雪人放到这个窗口下面')
        self.under_window_button.clicked.connect(self.bind_snowman_under); l.addWidget(self.under_window_button)
        b=QPushButton('拆开选中的配件 / 解除窗口吸附'); b.clicked.connect(self.detach_selected); l.addWidget(b)
        l.addStretch(); return w

    def lights_page(self):
        w,l=self.page()
        self.section(l,'01  /  挂在哪里','整圈灯光会跟随真实窗口的移动和缩放。')
        self.light_windows=QComboBox(); l.addWidget(self.light_windows)
        self.light_layout=QComboBox()
        for text,key in [('自由悬挂 · 弧形灯串','swag'),('沿窗口顶端','top'),('环绕整个窗口','around')]: self.light_layout.addItem(text,key)
        l.addWidget(self.light_layout)
        self.section(l,'02  /  灯泡与色彩')
        self.bulb=QComboBox()
        for text,key in [('经典圆灯','round'),('迷你星光','mini'),('复古水滴','retro'),('垂落冰晶','icicle')]: self.bulb.addItem(text,key)
        l.addWidget(self.bulb)
        self.colorway=QComboBox()
        for text,key in [('缤纷节日','multicolor'),('暖白烛光','warm'),('冰蓝银白','ice'),('红白糖果','candy'),('自选颜色','custom')]: self.colorway.addItem(text,key)
        l.addWidget(self.colorway)
        b=QPushButton('选择自定义颜色'); b.clicked.connect(self.pick_color); l.addWidget(b)
        self.animation=QComboBox()
        for text,key in [('轻轻闪烁','twinkle'),('流动追光','chase'),('恒定柔光','steady')]: self.animation.addItem(text,key)
        l.addWidget(self.animation)
        b=QPushButton('✧  挂起这串灯'); b.setObjectName('primary'); b.clicked.connect(self.add_lights); l.addWidget(b)
        b=QPushButton('将上述风格应用到选中的灯串'); b.clicked.connect(self.apply_lights); l.addWidget(b)
        self.section(l,'03  /  一点提示','自由灯串可拖动、滚轮缩放；窗口灯串自动贴合边框。\n窗口关闭后，灯串留在原处，可重新绑定。')
        l.addStretch(); return w

    def set_mode(self,value):
        if value and not self.overlay.decorations_visible:
            self.overlay.decorations_visible=True; self.hide_button.setText('收起桌面装饰')
        self.overlay.set_editing(value)
        self.raise_()

    def mode_changed(self,value):
        self.edit_button.setChecked(value); self.edit_button.setText('✓  完成装饰 · Esc' if value else '✥  装饰模式')
        self.raise_()

    def add(self,kind):
        self.set_mode(True)
        x=self.overlay.width()*.6
        count=sum(i.kind==kind and not i.parent for i in self.overlay.scene.items)
        x+=((count%4)-1)*90
        self.overlay.add_item(kind,x)
        self.message.setText('已添加 · 拖动摆放，滚轮缩放，右键管理。')

    def set_tab(self,index):
        self.stack.setCurrentIndex(index)
        for i,b in enumerate(self.tab_buttons): b.setChecked(index==i)

    def toggle_snow(self):
        self.overlay.world.running=not self.overlay.world.running; self.refresh_controls()

    def refresh_controls(self):
        self.snow_button.setText('❄  正在下雪 · 点击停雪' if self.overlay.world.running else '❄  开始下雪')
        self.intensity.setValue(round(self.overlay.world.intensity*100)); self.wind.setValue(round(self.overlay.world.wind*100))
        self.front.setChecked(self.overlay.front_snow); self.auto.setChecked(self.overlay.scene.auto_plow)
        self.steady.setChecked(self.overlay.steady_snow)
        self.hide_button.setText('收起桌面装饰' if self.overlay.decorations_visible else '恢复桌面装饰')

    def hide_decorations(self):
        self.overlay.toggle_visible(); self.refresh_controls()

    def set_intensity(self,value):
        self.overlay.world.intensity=value/100
        self.intensity_label.setText(f'{"轻柔飘雪" if value<30 else "绵绵冬雪" if value<70 else "漫天风雪"}  {value}%')

    def set_wind(self,value):
        self.overlay.world.wind=value/100
        self.wind_label.setText('无风' if value==0 else f'{"东风" if value>0 else "西风"}  {abs(value)}%')

    def dust(self):
        import numpy as np
        for ledge in self.overlay.world.ledges.values():
            x=np.arange(len(ledge.heights))*6
            ledge.heights+=ledge.visible*(7+3*np.sin(x*.023)**2)
        self.overlay.build_drifts(); self.overlay.update()

    def refresh_windows(self):
        wins=[w for w in reversed(self.overlay.scene.windows) if not w.panel]
        for combo in (self.light_windows,self.attach_windows):
            current=combo.currentData()
            entries=[(w.title[:25] or w.app,w.id) for w in wins]
            if [(combo.itemText(i),combo.itemData(i)) for i in range(combo.count())]!=entries:
                combo.clear()
                for title,key in entries: combo.addItem(title,key)
                index=combo.findData(current)
                if index>=0: combo.setCurrentIndex(index)
        err=self.overlay.tracker.error
        self.live_status.setText('窗口跟踪：'+err if err else f'已跟踪 {len(wins)} 个真实窗口 · 15 Hz\n雪花 {len(self.overlay.world.flakes)}  /  积雪可收集')

    def bind_selected(self):
        item=self.overlay.scene.get(self.overlay.scene.selected)
        win=next((w for w in self.overlay.scene.windows if w.id==self.attach_windows.currentData()),None)
        if item and win:
            item.x=win.x+win.width*.55; item.y=win.y-2
            self.overlay.scene.bind(item,win); self.overlay.scene.update_children(); self.overlay.poll_windows()
            self.message.setText('已放到窗沿，随窗口一起移动。')
        else: self.message.setText('请先选择一个装饰和一个真实窗口。')

    def detach_selected(self):
        item=self.overlay.scene.get(self.overlay.scene.selected)
        if item: self.overlay.scene.detach(item); self.message.setText('已解除吸附，可自由摆放。')

    def bind_snowman_under(self):
        win=next((w for w in self.overlay.scene.windows if w.id==self.attach_windows.currentData()),None)
        if win is None:
            self.message.setText('请先在列表中选择一个真实窗口。'); return
        self.overlay.place_snowman_under(win)

    def update_selection(self):
        item=self.overlay.scene.get(self.overlay.scene.selected)
        for b in self.rotation_buttons: b.setEnabled(bool(item and item.kind in ACCESSORIES))
        names={'snowman':'雪人','tree':'圣诞树','ball':'雪球','plow':'推雪车','lights':'彩灯',**ACCESSORIES}
        self.selection.setText(f'已选：{names.get(item.kind,item.kind)}  ·  {item.scale:.0%}' if item else '选择装饰后，可滚轮缩放 · 右键管理')

    def rotate_selected(self,degrees):
        item=self.overlay.scene.get(self.overlay.scene.selected)
        if item and item.kind in ACCESSORIES: self.overlay.rotate_item(item,degrees)

    def pick_color(self):
        c=QColorDialog.getColor(QColor(self.custom_color),self,'灯光颜色')
        if c.isValid(): self.custom_color=c.name(); self.colorway.setCurrentIndex(self.colorway.findData('custom'))

    def light_params(self):
        return dict(layout=self.light_layout.currentData(),style=self.bulb.currentData(),
                    colorway=self.colorway.currentData(),animation=self.animation.currentData(),color=self.custom_color)

    def add_lights(self):
        params=self.light_params(); win=None
        if params['layout']!='swag':
            win=next((w for w in self.overlay.scene.windows if w.id==self.light_windows.currentData()),None)
            if not win: self.message.setText('请先打开一个真实窗口并在列表中选择。'); return
        self.set_mode(True)
        item=self.overlay.add_item('lights',params=params)
        if win: self.overlay.scene.bind(item,win); self.overlay.scene.sync(self.overlay.scene.windows)
        self.overlay.selection_changed.emit()

    def apply_lights(self):
        item=self.overlay.scene.get(self.overlay.scene.selected)
        if item and item.kind=='lights':
            params=self.light_params(); item.params.update(params)
            if params['layout']=='swag': item.window=''
            elif not item.window:
                win=next((w for w in self.overlay.scene.windows if w.id==self.light_windows.currentData()),None)
                if win: self.overlay.scene.bind(item,win)
            self.overlay.scene.sync(self.overlay.scene.windows); self.message.setText('灯光风格已更新。')
        else: self.message.setText('请在装饰模式中先选择一串灯。')

    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton: self.drag_pos=e.globalPosition().toPoint()-self.frameGeometry().topLeft()

    def mouseMoveEvent(self,e):
        if self.drag_pos is not None and e.buttons()&Qt.LeftButton:
            self.move(e.globalPosition().toPoint()-self.drag_pos)

    def mouseReleaseEvent(self,e): self.drag_pos=None

    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Escape: self.overlay.set_editing(False)
        else: super().keyPressEvent(e)

    def closeEvent(self,e):
        if self.closing:
            e.accept(); return
        e.ignore()
        if self.allow_hide: self.hide()
