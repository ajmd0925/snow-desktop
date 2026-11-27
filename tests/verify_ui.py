"""Offscreen integration smoke test; also renders the actual panel + transparent art."""
import json
import os
import random
from pathlib import Path
import sys
import time
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QRect, QRectF, QPoint, Qt, QTimer
from PySide6.QtGui import QImage, QPainter, QColor, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QLabel
from snowdesktop.app import Controller
from snowdesktop.decorations import Decoration, draw_decoration, snowball
from snowdesktop.window_tracker import WindowInfo,WindowTracker
from snowdesktop.overlay import Overlay
from snowdesktop.snow import STEP, HAT_SNOW_CAP
from snowdesktop import persistence
from types import SimpleNamespace

app=QApplication([])
args=SimpleNamespace(demo_windows=False,fresh=True,no_save=True,empty=True,quit_after=None)
c=Controller(app,args)
o=c.overlay; panel=c.panel
assert all(not icon.isNull() for icon in (app.windowIcon(),o.windowIcon(),panel.windowIcon(),c.tray.icon()))
for size in (16,20,24,32):
 assert c.tray.icon().pixmap(size,size).toImage()==c.taskbar_host.windowIcon().pixmap(size,size).toImage()
assert o.parentWidget() is None
c.minimize_app(); app.processEvents()
assert o.isVisible() and not panel.isVisible() and o.timer.isActive() and o.world.running
c.show_panel(); assert panel.isVisible()
assert panel.steady.text()=='保持降雪不变' and not panel.steady.isChecked()
assert not o.steady_snow
warning=next(l for l in panel.stack.widget(0).findChildren(QLabel)
             if l.text()=='雪太多可能会增加卡顿、占用更多 CPU')
assert warning.objectName()=='muted' and warning.wordWrap()
panel.stack.widget(0).ensureWidgetVisible(panel.steady); app.processEvents()
QTest.mouseClick(panel.steady,Qt.LeftButton,pos=QPoint(8,panel.steady.height()//2))
assert o.steady_snow
o.quality=.45; o.timer.setInterval(33); o.paint_ms=60; o.frame_ms=60
o.tick(); assert o.quality==1 and o.timer.interval()==16
o.steady_snow=False; panel.refresh_controls(); assert not panel.steady.isChecked()
o.paint_ms=0; o.frame_ms=0
panel.stack.widget(0).verticalScrollBar().setValue(0)
o.setGeometry(0,0,1920,1200); o.world.resize(1920,1200); panel.resize(460,1080)

class FixtureTracker(WindowTracker):
    def poll(self):
        return [WindowInfo('note1',580,310,480,320,'冬日便签'),WindowInfo('note2',1120,430,450,310,'十一月的小计划'),WindowInfo('dock',0,1168,1920,32,panel=True)]

o.tracker=FixtureTracker(); o.poll_windows()
c.starter_scene(); o.poll_windows(); panel.refresh_windows()
panel.dust()
for _ in range(200): o.world.step(.016)
panel.set_intensity(62); panel.intensity.setValue(62)
assert o.world.intensity==.62
QTest.mouseClick(panel.snow_button,Qt.LeftButton)
assert not o.world.running
QTest.mouseClick(panel.snow_button,Qt.LeftButton)
assert o.world.running
panel.set_mode(True); app.processEvents()
assert o.editing
# Right-drag on empty snow neither gathers nor creates a ball.
floor=o.world.ledges['floor']; floor.heights.fill(20)
o.timer.stop()  # Keep mass and item positions deterministic during gestures.
oldmass=floor.heights.sum(); oldballs=sum(i.kind=='ball' for i in o.scene.items)
QTest.mousePress(o,Qt.RightButton,pos=QPoint(500,1152))
for x in range(505,640,5): QTest.mouseMove(o,QPoint(x,1152),1)
QTest.mouseRelease(o,Qt.RightButton,pos=QPoint(640,1152))
assert floor.heights.sum()==oldmass
assert sum(i.kind=='ball' for i in o.scene.items)==oldballs
# Holding the left button really removes mass and creates a new ball.
QTest.mousePress(o,Qt.LeftButton,pos=QPoint(500,1152))
for x in range(505,640,5): QTest.mouseMove(o,QPoint(x,1152),1)
QTest.mouseRelease(o,Qt.LeftButton,pos=QPoint(640,1152))
assert floor.heights.sum()<oldmass
assert sum(i.kind=='ball' for i in o.scene.items)>oldballs
QTest.keyClick(o,Qt.Key_Escape); assert not o.editing
# Sparse settled snow must not draw a baseline across the empty title bar.
ledge=o.world.ledges['note1']; ledge.heights.fill(0)
ledge.heights[20:25]=[2,7,12,7,2]
o.build_drifts()
paths=[path for l,path,_,_ in o.drift_paths if l.id=='note1']
assert len(paths)==1
assert paths[0].boundingRect().width()<40
assert paths[0].boundingRect().bottom()<=ledge.y
# Render the actual overlay: empty title-bar stretches and the space beneath
# the mound must remain transparent (no baseline stroke or shifted shadow).
flakes=o.world.flakes; o.world.flakes=[]
drift_image=QImage(1920,1200,QImage.Format_ARGB32_Premultiplied); drift_image.fill(Qt.transparent)
drift_painter=QPainter(drift_image); o.render(drift_painter,QPoint()); drift_painter.end()
assert drift_image.pixelColor(610,310).alpha()==0
assert drift_image.pixelColor(712,312).alpha()==0
assert drift_image.pixelColor(712,305).alpha()>0
o.world.flakes=flakes
ledge.heights.fill(.5); o.build_drifts()
assert not any(l.id=='note1' for l,_,_,_ in o.drift_paths)
# The panel action resolves accessories to their snowman and clears the page.
panel.set_tab(1); panel.refresh_windows(); panel.set_mode(True)
snowman=next(i for i in o.scene.items if i.kind=='snowman')
hat=next(i for i in o.scene.items if i.parent==snowman.id and i.kind=='tophat')
o.scene.selected=hat.id
panel.attach_windows.setCurrentIndex(panel.attach_windows.findData('note1'))
QTest.mouseClick(panel.under_window_button,Qt.LeftButton)
assert snowman.window=='note1' and o.scene.selected==snowman.id
assert all(i.rect().top()>=o.scene.windows[0].bottom for i in [snowman]+o.scene.descendants(snowman.id))
assert '已放到窗口下面' in panel.message.text()
# Trigger the actual decorate-mode menu entry (including accessory selection).
def choose_under_window():
 menu=app.activePopupWidget()
 assert isinstance(menu,QMenu)
 action=next(a for a in menu.actions() if a.text()=='放到窗口下面')
 action.trigger(); menu.close()
QTimer.singleShot(0,choose_under_window)
o.context_menu(QPoint(300,300),hat)
assert snowman.window=='note1'
assert all(i.rect().top()>=o.scene.windows[0].bottom for i in [snowman]+o.scene.descendants(snowman.id))
o.scene.selected=next(i.id for i in o.scene.items if i.kind=='tree')
QTest.mouseClick(panel.under_window_button,Qt.LeftButton)
assert '请先选择一个雪人' in panel.message.text()
QTest.keyClick(o,Qt.Key_Escape); assert not o.editing
# Real binding model + restore is exercised with missing client IDs.
light=o.add_item('lights',580,306,dict(layout='around',style='round',colorway='multicolor'))
o.scene.bind(light,o.scene.windows[0]); o.scene.sync(o.scene.windows)
persistence.save(o,'integration-test')
count=len(o.scene.items); o.scene.items=[]
persistence.load(o,'integration-test'); assert len(o.scene.items)==count
assert any(i.window=='note1' for i in o.scene.items)
restored=next(i for i in o.scene.items if i.id==snowman.id)
assert restored.window=='note1' and restored.rect().top()>=o.scene.windows[0].bottom
o.scene.windows=[]
persistence.load(o,'integration-test')
assert not any(i.window for i in o.scene.items)
# Restoring a hidden look must also release the native input window.
o.set_editing(True)
p=persistence.DATA/'integration-test.json'; hidden=json.loads(p.read_text())
hidden['settings']['visible']=False; p.write_text(json.dumps(hidden))
persistence.load(o,'integration-test')
assert not o.editing and not o.decorations_visible
o.decorations_visible=True
# A malformed attachment cycle must not recurse forever.
p=persistence.DATA/'integration-test.json'; d=json.loads(p.read_text())
d['settings']['visible']=True
d['decorations'][0]['parent']=d['decorations'][0]['id']; p.write_text(json.dumps(d))
persistence.load(o,'integration-test'); assert not o.scene.items[0].parent
p.unlink()
# Restore the initial scene for art inspection; no fake desktop is part of the app.
o.scene.items=[]; c.starter_scene(); o.poll_windows(); panel.dust()
light=o.add_item('lights',580,306,dict(layout='around',style='round',colorway='multicolor'))
o.scene.bind(light,o.scene.windows[0]); o.scene.sync(o.scene.windows)
o.scene.selected=''
for _ in range(120): o.world.step(.016)
o.build_drifts(); panel.refresh_controls(); app.processEvents()
out=Path('data/verification'); out.mkdir(exist_ok=True)
# Same radius and shader: the user's decoration beside a snowman body ball.
comparison=QImage(640,320,QImage.Format_ARGB32_Premultiplied); comparison.fill(QColor('#273C50'))
paint=QPainter(comparison); paint.setRenderHint(QPainter.Antialiasing)
draw_decoration(paint,Decoration('ball',170,260,2.5))
paint.save(); paint.translate(470,165); paint.scale(2.5,2.5)
snowball(paint,0,0,40); paint.restore()
paint.setPen(QColor('#EDF6FC')); paint.setFont(QFont('DejaVu Sans',13))
paint.drawText(QRectF(30,275,280,30),Qt.AlignCenter,'User-piled ball')
paint.drawText(QRectF(330,275,280,30),Qt.AlignCenter,'Snowman body ball')
paint.end()
assert comparison.save(str(out/'user-ball-vs-snowman-body.png'))
panel.grab().save(str(out/'panel.png'))
for tab,name in [(1,'atelier'),(2,'lights')]:
 panel.set_tab(tab); app.processEvents(); panel.grab().save(str(out/(name+'.png')))
panel.set_tab(1)
panel.stack.currentWidget().ensureWidgetVisible(panel.under_window_button)
app.processEvents(); panel.grab().save(str(out/'under-window.png'))
panel.set_tab(0)
panel.resize(460,1400); panel.stack.widget(0).verticalScrollBar().setValue(0)
app.processEvents(); assert panel.grab().save(str(out/'snow-page.png'))
panel.resize(460,1080)
transparent=QImage(1920,1200,QImage.Format_ARGB32_Premultiplied); transparent.fill(Qt.transparent)
painter=QPainter(transparent); o.render(painter,QPoint()); painter.end(); transparent.save(str(out/'overlay.png'))
# Standalone hats rendered by the real overlay, including crown-shaped drifts
# and silent outflow. Seed an old 80px tower to exercise overflow recovery.
class HatTracker(WindowTracker):
    def poll(self):
        return []

random.seed(139)
hats=Overlay(HatTracker(),app.primaryScreen())
hats.timer.stop(); hats.poll_timer.stop()
hats.setGeometry(0,0,1200,460); hats.world.resize(1200,460)
hats.world.running=False; hats.scene.auto_plow=False
for x,kind in ((220,'santa'),(600,'beanie'),(980,'tophat')):
    hats.scene.add(kind,x,290,2.8)
hats.poll_windows()
for l in hats.world.ledges.values():
    if l.decorative:
        l.heights.fill(80)
mass=lambda:sum(float(l.heights.sum()*STEP) for l in hats.world.ledges.values())+sum(f.mass for f in hats.world.flakes)
initial=mass()
ground=float(hats.world.ledges['floor'].heights.sum()*STEP)
for _ in range(26): hats.world.step(.05)
assert abs(mass()-initial)<1e-6
assert not any(f.mass for f in hats.world.flakes)
assert not hats.world.flakes  # Paused snowfall: no hat-origin particles at all.
assert float(hats.world.ledges['floor'].heights.sum()*STEP)>ground
remaining=sum(float(l.heights.sum()*STEP) for l in hats.world.ledges.values() if l.decorative)
assert abs(float(hats.world.ledges['floor'].heights.sum()*STEP)-(initial-remaining))<1e-6
assert all(max(l.heights)<=HAT_SNOW_CAP for l in hats.world.ledges.values() if l.decorative)
hats.build_drifts()
hat_image=QImage(1200,460,QImage.Format_ARGB32_Premultiplied); hat_image.fill(QColor('#14263C'))
painter=QPainter(hat_image); hats.render(painter,QPoint())
painter.setPen(QColor('#EDF6FC')); painter.setFont(QFont('DejaVu Sans',20))
painter.drawText(QRectF(30,20,1140,42),Qt.AlignCenter,'Snow follows the crown')
painter.setFont(QFont('DejaVu Sans',13))
for x,label in ((220,'Santa'),(600,'Beanie'),(980,'Top hat')):
    painter.drawText(QRectF(x-140,325,280,30),Qt.AlignCenter,label)
painter.end()
assert hat_image.save(str(out/'hat-snow-caps.png'))
hats.close(); hats.deleteLater()
# Original page fixture, with actual side-slump grains and unchanged car spray.
class SlumpTracker(WindowTracker):
    def poll(self):
        return [WindowInfo('slump-page',260,190,580,230,'Window-side snow')]

random.seed(145)
sides=Overlay(SlumpTracker(),app.primaryScreen())
sides.timer.stop(); sides.poll_timer.stop()
sides.setGeometry(0,0,1100,560); sides.world.resize(1100,560); sides.poll_windows()
sides.world.running=False; sides.world.wind=0; sides.scene.auto_plow=False
sides.world.ledges['slump-page'].heights.fill(18)
volume=lambda:sum(float(l.heights.sum()*STEP) for l in sides.world.ledges.values())+sum(f.mass for f in sides.world.flakes)
initial=volume()
for _ in range(36): sides.world.step(.05)
assert abs(volume()-initial)<1e-6
assert any(f.mass and f.x<260 for f in sides.world.flakes)
assert any(f.mass and f.x>840 for f in sides.world.flakes)
assert all(.8<=f.size<=1.6 for f in sides.world.flakes)
car=sides.scene.add('plow',600,sides.world.floor_y,.8)
floor=sides.world.ledges['floor']; floor.heights.fill(12)
initial=volume()
sides.world.plow(car.x+48*car.scale,car.y,1,6,26*car.scale)
assert abs(volume()-initial)<1e-6
assert any(f.visual and not f.mass for f in sides.world.flakes)
sides.build_drifts()
side_image=QImage(1100,560,QImage.Format_ARGB32_Premultiplied); side_image.fill(QColor('#14263C'))
painter=QPainter(side_image); painter.setRenderHint(QPainter.Antialiasing)
painter.setPen(QColor('#3B566F')); painter.setBrush(QColor('#1E344A'))
painter.drawRoundedRect(QRectF(260,190,580,230),10,10)
painter.setPen(QColor('#EDF6FC')); painter.setFont(QFont('DejaVu Sans',17))
painter.drawText(QRectF(35,22,1030,40),Qt.AlignCenter,'Fine window-side snow / original plow spray')
painter.setFont(QFont('DejaVu Sans',12))
painter.drawText(QRectF(290,215,520,30),Qt.AlignCenter,'Window / page')
sides.render(painter,QPoint()); painter.end()
assert side_image.save(str(out/'window-side-slump.png'))
sides.close(); sides.deleteLater()
# Time model + renderer without event-loop sleeps. A transparent scene remains transparent.
image=QImage(1920,1200,QImage.Format_ARGB32_Premultiplied)
start=time.perf_counter()
for _ in range(60):
 o.world.step(1/60); o.scene.step(1/60,o.world); image.fill(Qt.transparent)
 pnt=QPainter(image); o.render(pnt,QPoint()); pnt.end()
elapsed=time.perf_counter()-start
print(f'UI + physics + persistence OK; 60 offscreen frames: {elapsed:.3f}s ({elapsed/60*1000:.1f}ms/frame)')
# Check the background separately from random falling particles: a flake may
# legitimately cross this pixel during the timed frames above.
o.world.flakes.clear(); image.fill(Qt.transparent)
pnt=QPainter(image); o.render(pnt,QPoint()); pnt.end()
assert image.pixelColor(700,700).alpha()==0,'Overlay must remain transparent in clear space'
# The panel creates real editable notes even without --demo-windows. Both
# survive closing, and the same panel action reopens the retained instances.
panel.set_tab(0); app.processEvents()
assert panel.notes_button.isVisibleTo(panel)
QTest.mouseClick(panel.notes_button,Qt.LeftButton); app.processEvents()
assert len(c.demo)==2 and all(note.isVisible() and note.isWindow() for note in c.demo)
assert all(not note.windowIcon().isNull() for note in c.demo)
notes=list(c.demo)
notes[0].editor.setPlainText('编辑后的冬日计划\n再泡一杯茶。')
notes[1].editor.setPlainText('第二张便签也保留。')
for note in notes: note.close()
assert not any(note.isVisible() for note in notes)
QTest.mouseClick(panel.notes_button,Qt.LeftButton); app.processEvents()
assert c.demo==notes and all(note.isVisible() for note in notes)
assert notes[0].editor.toPlainText()=='编辑后的冬日计划\n再泡一杯茶。'
assert notes[1].editor.toPlainText()=='第二张便签也保留。'
assert any(a.text()=='打开冬日便签' for a in c.tray.contextMenu().actions())
c.minimize_app(); app.processEvents()
assert o.isVisible() and not panel.isVisible() and all(note.isVisible() for note in notes)
c.show_panel(); assert panel.isVisible()
# Regression: hiding-on-close must not cancel the explicit application quit.
panel.show(); app.processEvents()
QTimer.singleShot(0,c.quit)
assert app.exec()==0
assert panel.closing and not panel.isVisible()
print('Explicit quit accepted; all Qt windows closed.')
