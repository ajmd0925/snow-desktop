"""Focused native Qt regressions for page clipping and decoration gestures."""
import os
import math
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QImage, QMouseEvent, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel
from snowdesktop.app import StickyNote
from snowdesktop.decorations import Decoration, draw_decoration, snowball, ACCESSORIES
from snowdesktop.overlay import Overlay, decoration_clip_region, SCOOP_SCALE_MASS, scoop_scale
from snowdesktop.window_tracker import WindowInfo, WindowTracker
from snowdesktop.ui_panel import Panel


class FixtureTracker(WindowTracker):
    def __init__(self,windows):
        super().__init__(); self.windows=windows

    def poll(self):
        return self.windows


class OverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.window=WindowInfo('page',200,160,240,200,frame_extents=(5,30,5,5))
        self.overlay=Overlay(FixtureTracker([self.window]),self.app.primaryScreen())
        self.overlay.timer.stop(); self.overlay.poll_timer.stop()
        self.overlay.setGeometry(0,0,640,480); self.overlay.poll_windows()
        self.overlay.world.running=False
        self.overlay.scene.auto_plow=False

    def tearDown(self):
        self.overlay.close(); self.overlay.deleteLater(); self.app.processEvents()

    def render_overlay(self):
        image=QImage(640,480,QImage.Format_ARGB32_Premultiplied); image.fill(Qt.transparent)
        painter=QPainter(image); self.overlay.render(painter,QPoint()); painter.end()
        return image

    def test_steady_snow_tick_restores_quality_and_16ms_under_load(self):
        o=self.overlay
        self.assertFalse(o.steady_snow)
        o.steady_snow=True; o.quality=.45; o.timer.setInterval(33)
        o.world.running=True; o.world.intensity=1
        with patch.object(o.world,'step',wraps=o.world.step) as step:
            for _ in range(3):
                o.paint_ms=60; o.frame_ms=60
                o.tick()
                self.assertEqual(o.quality,1)
                self.assertEqual(o.timer.interval(),16)
                self.assertEqual(step.call_args.args[1],1)
        self.assertEqual(o.world.intensity,1)
        # The opt-in also restores scheduling while decorations are hidden.
        o.decorations_visible=False; o.quality=.5; o.timer.setInterval(33)
        o.tick()
        self.assertEqual((o.quality,o.timer.interval()),(1,16))

    def test_adaptive_snow_still_ratchets_quality_and_switches_timer(self):
        o=self.overlay; self.assertFalse(o.steady_snow)
        o.quality=.8; o.timer.setInterval(16)
        with patch.object(o.world,'step',wraps=o.world.step) as step:
            o.paint_ms=60; o.frame_ms=60; o.tick()
            self.assertEqual(step.call_args.args[1],.8)
        self.assertAlmostEqual(o.quality,.795)
        self.assertEqual(o.timer.interval(),33)
        o.quality=.451; o.tick()
        self.assertEqual(o.quality,.45)
        o.tick(); self.assertEqual(o.quality,.45)
        o.paint_ms=0; o.frame_ms=0; o.tick()
        self.assertEqual(o.timer.interval(),16)

    def test_steady_snow_ui_copy_toggle_refresh_and_persistence(self):
        import json
        from snowdesktop import persistence
        o=self.overlay; panel=Panel(o); panel.window_timer.stop()
        try:
            page=panel.stack.widget(0).widget()
            checks=[c for c in page.findChildren(QCheckBox) if c.text()=='保持降雪不变']
            self.assertEqual(checks,[panel.steady])
            self.assertFalse(panel.steady.isChecked())
            hints=[l for l in page.findChildren(QLabel)
                   if l.text()=='雪太多可能会增加卡顿、占用更多 CPU']
            self.assertEqual(len(hints),1)
            self.assertEqual(hints[0].objectName(),'muted')
            self.assertTrue(hints[0].wordWrap())
            layout=page.layout()
            sections=[l for l in page.findChildren(QLabel) if l.text()=='02  /  落在哪里']
            self.assertLess(layout.indexOf(panel.wind),layout.indexOf(panel.steady))
            self.assertLess(layout.indexOf(panel.steady),layout.indexOf(hints[0]))
            self.assertLess(layout.indexOf(hints[0]),layout.indexOf(sections[0]))
            for index in (1,2):
                self.assertFalse(any(c.text()=='保持降雪不变'
                                     for c in panel.stack.widget(index).findChildren(QCheckBox)))
            panel.steady.click(); self.assertTrue(o.steady_snow)
            panel.steady.click(); self.assertFalse(o.steady_snow)
            o.steady_snow=True; panel.refresh_controls()
            self.assertTrue(panel.steady.isChecked())
            with tempfile.TemporaryDirectory() as folder, patch.object(persistence,'DATA',Path(folder)):
                path=persistence.save(o,'steady')
                data=json.loads(path.read_text())
                self.assertIs(data['settings']['steady_snow'],True)
                o.steady_snow=False; panel.refresh_controls()
                persistence.load(o,'steady'); panel.refresh_controls()
                self.assertTrue(o.steady_snow and panel.steady.isChecked())
                o.steady_snow=False
                persistence.save(o,'steady'); o.steady_snow=True
                persistence.load(o,'steady'); panel.refresh_controls()
                self.assertFalse(o.steady_snow or panel.steady.isChecked())
                data['settings'].pop('steady_snow')
                path.write_text(json.dumps(data))
                o.steady_snow=True; panel.refresh_controls()
                persistence.load(o,'steady'); panel.refresh_controls()
                self.assertFalse(o.steady_snow or panel.steady.isChecked())
        finally:
            panel.closing=True; panel.close(); panel.deleteLater(); self.app.processEvents()

    def test_hat_drift_follows_curved_and_rotated_baselines_without_slab(self):
        o=self.overlay
        o.tracker.windows=[]; o.scene.items=[]
        for kind,angle in (('santa',0),('tophat',25),('beanie',-25)):
            with self.subTest(kind=kind):
                o.scene.items=[]
                item=o.scene.add(kind,300,330,2)
                item.set_angle(angle); o.poll_windows()
                ledge=o.world.ledges['deco:'+item.id]
                ledge.heights[:]=ledge.height_cap
                o.build_drifts()
                paths=[path for l,path,_,_ in o.drift_paths if l is ledge]
                self.assertEqual(len(paths),1)
                path=paths[0]
                for i in range(2,len(ledge.heights)-2):
                    x=ledge.x+i*6
                    self.assertTrue(path.contains(QPointF(x,ledge.base_y(i)-2)))
                    self.assertFalse(path.contains(QPointF(x,ledge.base_y(i)+2)),
                                     'No straight closure through/below the crown')
                    self.assertFalse(path.contains(QPointF(x,ledge.base_y(i)-10)),
                                     'No tall rectangle above the crown')

    def test_client_clip_keeps_title_border_outside_and_panel_usable(self):
        region=decoration_clip_region(QRect(0,0,640,480),[self.window,
            WindowInfo('fallback',450,100,100,200),WindowInfo('panel',0,460,640,20,panel=True)])
        for x,y in [(225,175),(202,220),(180,240),(225,358),(480,120)]:
            self.assertTrue(region.contains(QPoint(x,y)),(x,y))
        for x,y in [(225,195),(400,340),(480,140),(320,470)]:
            self.assertFalse(region.contains(QPoint(x,y)),(x,y))
        # Explicit zero extents identify a borderless client; no title fallback.
        borderless=WindowInfo('borderless',0,0,100,100,frame_extents=(0,0,0,0))
        self.assertFalse(decoration_clip_region(QRect(0,0,640,480),[borderless]).contains(QPoint(10,10)))

    def test_local_windows_scales_client_insets_with_dpr(self):
        fake=SimpleNamespace(devicePixelRatioF=lambda:2,geometry=lambda:QRect(50,25,640,480))
        physical=WindowInfo('hi-dpi',500,250,600,400,frame_extents=(8,60,8,8))
        local=Overlay.local_windows(fake,[physical])[0]
        self.assertEqual((local.x,local.y,local.width,local.height),(200,100,300,200))
        self.assertEqual(local.frame_extents,(4,30,4,4))
        self.assertEqual(local.client_rect,(204,130,292,166))

    def test_snowman_is_clipped_at_page_but_title_and_outside_remain_visible_and_hittable(self):
        o=self.overlay
        snowman=o.scene.add('snowman',225,380)
        image=self.render_overlay()
        self.assertGreater(image.pixelColor(225,175).alpha(),0,'Head visible in title band')
        self.assertGreater(image.pixelColor(180,325).alpha(),0,'Body visible beside page')
        self.assertIsNotNone(o.hit_item(225,175))
        self.assertIs(o.hit_item(180,325),snowman)
        for x in range(205,435):
            for y in range(190,355):
                self.assertEqual(image.pixelColor(x,y).alpha(),0)
        self.assertIsNone(o.hit_item(225,325))
        o.set_editing(True)
        QTest.mouseClick(o,Qt.LeftButton,pos=QPoint(225,325))
        self.assertEqual(o.scene.selected,'')
        QTest.mouseClick(o,Qt.LeftButton,pos=QPoint(180,325))
        self.assertEqual(o.scene.selected,snowman.id)
        # Snow, icicles and lights may occupy the title band, while any part
        # spilling into the page is still clipped, including selection hints.
        light=o.scene.add('lights',200,170,layout='top',width=240)
        o.scene.bind(light,self.window)
        ledge=o.world.ledges['page']; ledge.heights.fill(45); o.build_drifts()
        image=self.render_overlay()
        self.assertGreater(image.pixelColor(260,150).alpha(),0,'Real mound remains visible')
        self.assertGreater(image.pixelColor(230,162).alpha(),0,'Icicle remains in title band')
        self.assertEqual(image.pixelColor(225,325).alpha(),0)

    def test_right_menu_waits_for_release_and_only_empty_left_drag_gathers(self):
        o=self.overlay; o.set_editing(True)
        ball=o.scene.add('ball',100,350)
        o.context_menu=Mock()
        point=QPoint(100,310)
        QTest.mousePress(o,Qt.RightButton,pos=point)
        o.context_menu.assert_not_called()
        QTest.mouseRelease(o,Qt.RightButton,pos=point)
        self.assertIs(o.context_menu.call_args.args[1],ball)
        o.context_menu.reset_mock()
        floor=o.world.ledges['floor']; floor.heights.fill(20)
        mass=float(floor.heights.sum()); count=len(o.scene.items)
        for button in (Qt.LeftButton,Qt.RightButton):
            QTest.mouseClick(o,button,pos=QPoint(450,460))
            self.assertFalse(o.scooping)
            self.assertEqual(float(floor.heights.sum()),mass)
            self.assertEqual(len(o.scene.items),count)
            o.context_menu.assert_not_called()
        # Check right drag first so it cannot hit the newly gathered ball.
        for button in (Qt.RightButton,Qt.LeftButton):
            QTest.mousePress(o,button,pos=QPoint(450,460))
            QTest.mouseMove(o,QPoint(453,463))  # Exactly 6px manhattan.
            self.assertFalse(o.scooping)
            self.assertEqual(float(floor.heights.sum()),mass)
            self.assertEqual(len(o.scene.items),count)
            for x in range(455,550,5): QTest.mouseMove(o,QPoint(x,460))
            if button==Qt.RightButton:
                self.assertFalse(o.scooping)
                self.assertEqual(float(floor.heights.sum()),mass)
                self.assertEqual(len(o.scene.items),count)
            else:
                self.assertTrue(o.scooping)
                self.assertLess(float(floor.heights.sum()),mass)
                self.assertEqual(len(o.scene.items),count+1)
            QTest.mouseRelease(o,button,pos=QPoint(550,460))
        mass=float(floor.heights.sum())
        QTest.mouseMove(o,QPoint(570,460))
        self.assertEqual(float(floor.heights.sum()),mass)
        self.assertFalse(o.scooping)
        o.context_menu.assert_not_called()

    def test_left_drag_moves_decoration_and_right_drag_suppresses_menu(self):
        o=self.overlay; o.set_editing(True)
        ball=o.scene.add('ball',100,350)
        o.context_menu=Mock(); o.world.scoop=Mock(wraps=o.world.scoop)
        for button in (Qt.RightButton,Qt.LeftButton):
            QTest.mousePress(o,button,pos=QPoint(100,310))
            QTest.mouseMove(o,QPoint(120,320))
            self.assertFalse(o.scooping)
            o.world.scoop.assert_not_called()
            self.assertEqual((ball.x,ball.y),(100,350) if button==Qt.RightButton else (120,360))
            # Returning to the press point must not reopen a right-drag menu.
            if button==Qt.RightButton: QTest.mouseMove(o,QPoint(100,310))
            QTest.mouseRelease(o,button,pos=QPoint(100,310) if button==Qt.RightButton else QPoint(120,320))
            o.context_menu.assert_not_called()
        self.assertEqual(len(o.scene.items),1)

    def test_gathering_requires_held_left_button_and_respects_client_clip(self):
        o=self.overlay; o.set_editing(True)
        floor=o.world.ledges['floor']; floor.heights.fill(20)
        QTest.mousePress(o,Qt.LeftButton,pos=QPoint(450,460))
        QTest.mouseMove(o,QPoint(470,460))
        self.assertTrue(o.scooping)
        self.assertEqual(len(o.scene.items),1)
        o.world.scoop=Mock(wraps=o.world.scoop)
        QTest.mouseMove(o,QPoint(225,220))  # Window client/page area.
        o.world.scoop.assert_not_called()
        # A move event without a held left button must not scoop either.
        for buttons in (Qt.NoButton,Qt.RightButton):
            event=QMouseEvent(QEvent.MouseMove,QPointF(500,460),QPointF(500,460),
                              Qt.NoButton,buttons,Qt.NoModifier)
            o.mouseMoveEvent(event)
            o.world.scoop.assert_not_called()
        QTest.mouseMove(o,QPoint(520,460))
        o.world.scoop.assert_called_once()
        QTest.mouseRelease(o,Qt.LeftButton,pos=QPoint(520,460))

    def test_live_ball_drag_pushes_chain_and_release_keeps_balls_free(self):
        o=self.overlay; o.set_editing(True)
        balls=[o.scene.add('ball',x,440,.5) for x in (100,140,180)]
        QTest.mousePress(o,Qt.LeftButton,pos=QPoint(100,420))
        QTest.mouseMove(o,QPoint(120,420))
        self.assertEqual((balls[0].x,balls[0].y),(120,440))
        self.assertGreater(balls[1].x,159.98)
        self.assertGreater(balls[2].x,199.98)
        self.assertFalse(o.scooping)
        QTest.mouseRelease(o,Qt.LeftButton,pos=QPoint(120,420))
        self.assertEqual(len(o.scene.items),3)
        self.assertTrue(all(not b.parent for b in balls))

    def test_manual_plow_emits_at_blade_only_on_snow_and_pushes_ball(self):
        o=self.overlay; o.set_editing(True)
        floor=o.world.ledges['floor']; floor.heights.fill(15)
        plow=o.scene.add('plow',100,478)
        ball=o.scene.add('ball',212,478)
        before=float(floor.heights.sum())
        QTest.mousePress(o,Qt.LeftButton,pos=QPoint(100,445))
        QTest.mouseMove(o,QPoint(110,445))
        self.assertEqual(plow.x,110)
        spray=[f for f in o.world.flakes if f.visual]
        self.assertTrue(spray)
        self.assertTrue(all(f.x>plow.x+72*plow.scale and f.vx>0 for f in spray))
        self.assertTrue(all(f.mass==0 for f in spray))
        self.assertTrue(all(.6<=f.size<=2.3 for f in spray))
        self.assertAlmostEqual(float(floor.heights.sum()),before)
        self.assertGreater(ball.x,221.98)
        count=len(o.world.flakes)
        QTest.mouseMove(o,QPoint(110,445))  # No travel, despite snow under blade.
        self.assertEqual(len(o.world.flakes),count)
        floor.heights.fill(0)
        QTest.mouseMove(o,QPoint(120,445))
        self.assertEqual(len(o.world.flakes),count)
        QTest.mouseRelease(o,Qt.LeftButton,pos=QPoint(120,445))

    def test_selection_hint_has_only_four_faint_corners(self):
        o=self.overlay; o.set_editing(True)
        ball=o.scene.add('ball',100,350)
        o.scene.selected=ball.id
        r=ball.rect().adjusted(-6,-6,6,6)
        corners=(r.topLeft(),r.topRight(),r.bottomLeft(),r.bottomRight())
        ordinary_alphas=[]
        for scooping in (False,True):
            o.scooping=scooping
            image=self.render_overlay()
            for i,point in enumerate(corners):
                x,y=round(point.x()),round(point.y())
                alpha=max(image.pixelColor(xx,yy).alpha()
                          for xx in range(x-1,x+2) for yy in range(y-1,y+2))
                self.assertGreater(alpha,0,'Every corner has a hint')
                self.assertLessEqual(alpha,45 if scooping else 100)
                if scooping: self.assertLess(alpha,ordinary_alphas[i])
                else: ordinary_alphas.append(alpha)
            # Check the entire middle of all four edges so a dashed frame
            # cannot pass just because its midpoint happens to lie in a gap.
            for x in range(round(r.left())+12,round(r.right())-12):
                for y in (round(r.top()),round(r.bottom())):
                    for yy in range(y-1,y+2):
                        self.assertEqual(image.pixelColor(x,yy).alpha(),0)
            for y in range(round(r.top())+12,round(r.bottom())-12):
                for x in (round(r.left()),round(r.right())):
                    for xx in range(x-1,x+2):
                        self.assertEqual(image.pixelColor(xx,y).alpha(),0)
        o.scooping=False
        o.set_editing(False)
        image=self.render_overlay()
        for point in corners:
            self.assertEqual(image.pixelColor(round(point.x()),round(point.y())).alpha(),0)

    def test_unselected_user_ball_uses_snowman_body_shading(self):
        o=self.overlay; ball=o.scene.add('ball',100,350)
        o.set_editing(True)
        o.scene.selected=''
        image=self.render_overlay()
        # The solid edge stays opaque; it must not become a feathered rim.
        for degree in range(0,360,15):
            angle=math.radians(degree)
            for radius in (0,.6,.84,.94):
                x=round(ball.x+40*radius*math.cos(angle))
                y=round(ball.y-38+37.6*radius*math.sin(angle))
                pixel=image.pixelColor(x,y)
                self.assertGreater(pixel.alpha(),240,(degree,radius,pixel.alpha()))
        body=QImage(120,120,QImage.Format_ARGB32_Premultiplied); body.fill(Qt.transparent)
        painter=QPainter(body); painter.setRenderHint(QPainter.Antialiasing)
        snowball(painter,60,60,40); painter.end()
        # Rim, highlight arc, material speckles and contact shadow all share
        # the original shader. Compare actual cached overlay pixels to it.
        for dx,dy in ((30,20),(-12,-17),(10,-28),(-19,9),(0,38)):
            self.assertEqual(image.pixelColor(100+dx,312+dy),body.pixelColor(60+dx,60+dy))
        rim=image.pixelColor(130,332); highlight=image.pixelColor(88,295)
        self.assertLess(rim.red(),210)
        self.assertGreater(rim.blue(),rim.red()+15)
        self.assertGreater(highlight.red(),rim.red()+30)
        self.assertGreater(image.pixelColor(100,350).alpha(),0)  # Ground contact shadow.
        with patch('snowdesktop.decorations.snowball',wraps=snowball) as helper:
            painter=QPainter(body)
            draw_decoration(painter,Decoration('ball',60,98))
            painter.end()
        helper.assert_called_once()
        self.assertEqual(helper.call_args.args[1:],(0,-38,40))
        self.assertFalse(helper.call_args.kwargs.get('soft',False))

    def test_gather_scale_requires_two_and_a_half_times_the_mass(self):
        self.assertEqual(SCOOP_SCALE_MASS,4000)
        self.assertAlmostEqual(scoop_scale(1600),math.sqrt(.4))
        self.assertEqual(scoop_scale(4000),1)
        for mass in (1600,4000,10000):
            self.assertAlmostEqual(scoop_scale(mass*2.5),math.sqrt(mass/1600))
        self.assertEqual(scoop_scale(0),.24)
        self.assertEqual(scoop_scale(100000),2.5)
        self.assertEqual(scoop_scale(100000,1.6),1.6)

    def test_start_ball_and_held_left_scooping_use_slower_growth_and_caps(self):
        o=self.overlay; o.set_editing(True)
        for mass,expected in ((0,.24),(1600,math.sqrt(.4)),(4000,1),(100000,1.6)):
            o.scoop_mass=mass; o.start_ball(100,400)
            self.assertAlmostEqual(o.scene.get(o.dragging).scale,expected)
            o.scene.items.clear(); o.dragging=''
        o.scoop_mass=0; o.scooping=True
        event=QMouseEvent(QEvent.MouseMove,QPointF(100,400),QPointF(100,400),
                          Qt.NoButton,Qt.LeftButton,Qt.NoModifier)
        with patch.object(o.world,'scoop',side_effect=(1600,2400,96000)) as gather:
            for mass,expected in ((1600,math.sqrt(.4)),(4000,1),(100000,2.5)):
                o.mouseMoveEvent(event)
                self.assertEqual(o.scoop_mass,mass)
                self.assertAlmostEqual(o.scene.get(o.dragging).scale,expected)
            self.assertEqual(gather.call_count,3)
        self.assertEqual(len(o.scene.items),1)

    def test_pin_menu_only_for_user_balls_and_actions_toggle(self):
        o=self.overlay; o.set_editing(True)
        ball=o.scene.add('ball',100,350)
        menu=o.build_context_menu(ball)
        next(a for a in menu.actions() if a.text()=='固定').trigger()
        self.assertTrue(ball.pinned); menu.deleteLater()
        menu=o.build_context_menu(ball)
        self.assertNotIn('固定',[a.text() for a in menu.actions()])
        next(a for a in menu.actions() if a.text()=='取消固定').trigger()
        self.assertFalse(ball.pinned); menu.deleteLater()
        for kind in ('snowman','tree','lights','plow','tophat','scarf'):
            menu=o.build_context_menu(o.scene.add(kind,100,350))
            self.assertFalse({'固定','取消固定'} & {a.text() for a in menu.actions()})
            menu.deleteLater()

    def test_rotation_menu_and_api_only_for_accessories(self):
        o=self.overlay; o.set_editing(True)
        for kind in ACCESSORIES:
            item=o.scene.add(kind,100,350)
            menu=o.build_context_menu(item)
            actions={a.text():a for a in menu.actions()}
            actions['顺时针旋转'].trigger(); self.assertEqual(item.angle,15.0)
            actions['逆时针旋转'].trigger(); self.assertEqual(item.angle,0.0)
            o.set_angle(item,32.5); o.rotate_item(item,15)
            self.assertEqual(item.params['angle'],47.5)
            o.set_angle(item,179); o.rotate_item(item,15)
            self.assertEqual(item.angle,-166)
            o.set_angle(item,165); actions['顺时针旋转'].trigger()
            self.assertEqual(item.angle,180)
            o.set_angle(item,-180); self.assertEqual(item.angle,180)
            menu.deleteLater()
        for kind in ('snowman','tree','ball','plow','lights'):
            item=o.scene.add(kind,100,350); menu=o.build_context_menu(item)
            self.assertFalse({'顺时针旋转','逆时针旋转'} & {a.text() for a in menu.actions()})
            o.set_angle(item,40); o.rotate_item(item,15)
            self.assertEqual(item.angle,0); self.assertNotIn('angle',item.params)
            menu.deleteLater()

    def test_workshop_rotation_click_hold_release_and_accessory_selection(self):
        o=self.overlay; panel=Panel(o)
        try:
            panel.show(); self.app.processEvents()
            clockwise,counterclockwise=panel.rotation_buttons
            self.assertTrue(all(not b.isEnabled() for b in panel.rotation_buttons))
            for kind in ACCESSORIES:
                item=o.scene.add(kind,100,350); o.scene.selected=''
                menu=o.build_context_menu(item); menu.deleteLater()
                self.assertTrue(all(b.isEnabled() for b in panel.rotation_buttons))
                QTest.mouseClick(clockwise,Qt.LeftButton); self.assertEqual(item.angle,15)
                QTest.mouseClick(counterclockwise,Qt.LeftButton); self.assertEqual(item.angle,0)
            for button,sign in ((clockwise,1),(counterclockwise,-1)):
                o.set_angle(item,0)
                QTest.mousePress(button,Qt.LeftButton)
                self.assertEqual(item.angle,sign*15)
                QTest.qWait(250); self.assertEqual(item.angle,sign*15)
                QTest.qWait(450); self.assertGreater(sign*item.angle,15)
                QTest.mouseRelease(button,Qt.LeftButton)
                stopped=item.angle; QTest.qWait(250)
                self.assertEqual(item.angle,stopped)
            for kind in ('snowman','tree','ball','plow','lights'):
                o.scene.add(kind,100,350); o.selection_changed.emit()
                self.assertTrue(all(not b.isEnabled() for b in panel.rotation_buttons))
        finally:
            panel.closing=True; panel.close(); panel.deleteLater(); self.app.processEvents()

    def test_handle_drag_rotates_attached_accessory_without_move_or_gather(self):
        o=self.overlay; o.set_editing(True)
        parent=o.scene.add('snowman',110,420)
        item=next(i for i in o.scene.items if i.parent==parent.id and i.kind=='nose')
        o.scene.selected=item.id
        before=(item.x,item.y,item.parent,item.offset_x,item.offset_y)
        handle=o.rotation_handle(item).toPoint()
        self.assertIs(o.hit_item(handle.x(),handle.y()),item)
        o.world.scoop=Mock(wraps=o.world.scoop)
        QTest.mousePress(o,Qt.LeftButton,pos=handle)
        self.assertEqual(o.rotating,item.id); self.assertEqual(o.dragging,'')
        for dx,dy in ((31,18),(-25,40),(-40,-30),(35,-20)):
            end=QPoint(round(item.x+dx),round(item.y+dy))
            QTest.mouseMove(o,end)
            self.assertAlmostEqual(item.angle,math.degrees(math.atan2(dy,dx)),delta=1)
            self.assertEqual((item.x,item.y,item.parent,item.offset_x,item.offset_y),before)
        QTest.mouseRelease(o,Qt.LeftButton,pos=end)
        self.assertEqual((item.x,item.y,item.parent,item.offset_x,item.offset_y),before)
        self.assertFalse(o.rotating or o.dragging or o.scooping)
        o.world.scoop.assert_not_called()
        angle=item.angle
        parent.x+=20; parent.y-=30; o.scene.update_children()
        self.assertEqual(item.angle,angle)
        self.assertEqual((item.x,item.y),(before[0]+20,before[1]-30))
        # The body remains a move target after rotation.
        o.set_angle(item,90)
        body=QPoint(round(item.x),round(item.y+10))
        self.assertIs(o.scene.hit(body.x(),body.y()),item)
        QTest.mousePress(o,Qt.LeftButton,pos=body)
        self.assertEqual(o.dragging,item.id); self.assertEqual(o.rotating,'')
        QTest.mouseMove(o,body+QPoint(15,10))
        QTest.mouseRelease(o,Qt.LeftButton,pos=body+QPoint(15,10))
        self.assertEqual(item.angle,90)
        o.world.scoop.assert_not_called()

    def test_rotated_sprite_pixels_and_hit_testing_follow_anchor(self):
        o=self.overlay; item=o.scene.add('nose',100,300)
        for cached in (False,True):
            def render(angle):
                o.set_angle(item,angle)
                image=QImage(640,480,QImage.Format_ARGB32_Premultiplied); image.fill(Qt.transparent)
                p=QPainter(image)
                if cached: o.draw_item(p,item)
                else: draw_decoration(p,item)
                p.end(); return image
            before=render(0); keys=set(o.art_cache)
            after=render(90)
            self.assertGreater(before.pixelColor(118,300).alpha(),200)
            self.assertEqual(before.pixelColor(100,318).alpha(),0)
            self.assertEqual(after.pixelColor(118,300).alpha(),0)
            self.assertGreater(after.pixelColor(100,318).alpha(),200)
            self.assertEqual(set(o.art_cache),keys)
        self.assertIs(o.scene.hit(100,318),item)
        self.assertIs(o.hit_item(100,318),item)
        self.assertIsNone(o.scene.hit(118,300))
        self.assertTrue(item.rect().contains(QPointF(100,318)))
        self.assertFalse(item.rect().contains(QPointF(118,300)))

    def test_rotation_around_anchor_and_wheel_still_scales(self):
        from PySide6.QtGui import QWheelEvent
        o=self.overlay; o.set_editing(True)
        item=o.scene.add('mitten',100,300); o.set_angle(item,42)
        # Empty space on the handle radius also supports a circular gesture.
        start=QPoint(136,300)
        QTest.mousePress(o,Qt.LeftButton,pos=start)
        self.assertEqual(o.rotating,item.id)
        QTest.mouseMove(o,QPoint(100,336))
        QTest.mouseRelease(o,Qt.LeftButton,pos=QPoint(100,336))
        self.assertAlmostEqual(item.angle,90)
        old=item.angle
        e=QWheelEvent(QPointF(100,300),QPointF(100,300),QPoint(),QPoint(0,120),
                      Qt.NoButton,Qt.NoModifier,Qt.NoScrollPhase,False)
        o.wheelEvent(e)
        self.assertAlmostEqual(item.scale,1.08); self.assertEqual(item.angle,old)

    def test_angle_persistence_validates_finite_values_and_old_records(self):
        import json
        from snowdesktop import persistence
        o=self.overlay
        item=o.scene.add('scarf',100,350); o.set_angle(item,37.5)
        boundary=o.scene.add('nose',100,350); o.set_angle(boundary,-180)
        old=o.scene.add('mitten',150,350)
        invalid=[o.scene.add('nose',100,350) for _ in range(6)]
        with tempfile.TemporaryDirectory() as folder, patch.object(persistence,'DATA',Path(folder)):
            path=persistence.save(o,'angles'); data=json.loads(path.read_text())
            by_id={r['id']:r for r in data['decorations']}
            by_id[old.id]['params'].pop('angle')
            for i,value in zip(invalid,[float('nan'),float('inf'),float('-inf'),'bad',10000,-10000]):
                by_id[i.id]['params']['angle']=value
            path.write_text(json.dumps(data)); persistence.load(o,'angles')
            self.assertEqual(o.scene.get(item.id).angle,37.5)
            self.assertEqual(o.scene.get(boundary.id).params['angle'],180)
            self.assertEqual(o.scene.get(old.id).params['angle'],0.0)
            for i in invalid:
                angle=o.scene.get(i.id).angle
                self.assertTrue(math.isfinite(angle)); self.assertTrue(-180<angle<=180)

    def test_ball_has_no_cap_while_window_and_floor_mounds_still_render(self):
        o=self.overlay; ball=o.scene.add('ball',100,350)
        o.world.resize(o.width(),o.height())
        o.poll_windows()
        self.assertNotIn('deco:'+ball.id,o.world.ledges)
        o.world.ledges['floor'].add(100,20)
        o.world.ledges['page'].add(300,20)
        o.build_drifts()
        self.assertEqual({l.id for l,_,_,_ in o.drift_paths},{'floor','page'})
        image=self.render_overlay()
        self.assertGreater(image.pixelColor(100,475).alpha(),0)
        self.assertGreater(image.pixelColor(300,157).alpha(),0)
        self.assertEqual(image.pixelColor(100,270).alpha(),0)

    def test_pinned_ball_manual_drag_keeps_pin_without_fling_or_gather(self):
        o=self.overlay; o.set_editing(True)
        ball=o.scene.add('ball',100,350); o.scene.set_pinned(ball,True)
        o.world.scoop=Mock(wraps=o.world.scoop)
        QTest.mousePress(o,Qt.LeftButton,pos=QPoint(100,310))
        QTest.mouseMove(o,QPoint(140,330))
        self.assertEqual((ball.x,ball.y),(140,370))
        o.mouse_velocity=600
        QTest.mouseRelease(o,Qt.LeftButton,pos=QPoint(140,330))
        self.assertTrue(ball.pinned)
        self.assertEqual((ball.x,ball.y,ball.vx,ball.vy),(140,370,0,0))
        self.assertFalse(ball.parent or ball.window)
        o.scene.step(.05,o.world)
        self.assertEqual((ball.x,ball.y),(140,370))
        o.world.scoop.assert_not_called()

    def test_gather_near_pinned_ball_leaves_it_unchanged(self):
        o=self.overlay; o.set_editing(True)
        ball=o.scene.add('ball',550,478,.5); o.scene.set_pinned(ball,True)
        floor=o.world.ledges['floor']; floor.heights.fill(20)
        before=ball.to_dict()
        QTest.mousePress(o,Qt.LeftButton,pos=QPoint(450,460))
        for x in range(460,555,5): QTest.mouseMove(o,QPoint(x,460))
        self.assertTrue(o.scooping)
        QTest.mouseRelease(o,Qt.LeftButton,pos=QPoint(550,460))
        self.assertEqual(ball.to_dict(),before)
        self.assertIn(ball,o.scene.items)
        self.assertEqual(sum(i.kind=='ball' for i in o.scene.items),2)

    def test_pin_works_without_visual_mark_or_sprite_cache_change_in_both_modes(self):
        o=self.overlay; ball=o.scene.add('ball',100,350); o.scene.selected=''
        for editing in (False,True):
            o.set_editing(editing)
            before=self.render_overlay(); keys=set(o.art_cache)
            o.toggle_pin(ball)
            self.assertTrue(ball.pinned)
            after=self.render_overlay()
            self.assertEqual(set(o.art_cache),keys)
            self.assertEqual(after,before)
            o.toggle_pin(ball)
            self.assertFalse(ball.pinned)
            self.assertEqual(self.render_overlay(),before)

    def test_pin_persistence_roundtrip_and_old_records(self):
        import json
        from snowdesktop import persistence
        o=self.overlay
        ball=o.scene.add('ball',100,350); o.scene.set_pinned(ball,True)
        tree=o.scene.add('tree',500,478)
        old=o.scene.add('ball',170,420,.5)
        with tempfile.TemporaryDirectory() as folder, patch.object(persistence,'DATA',Path(folder)):
            path=persistence.save(o,'pins')
            data=json.loads(path.read_text())
            for raw in data['decorations']:
                if raw['id']==old.id: raw.pop('pinned')
                if raw['id']==tree.id: raw['pinned']=True
            path.write_text(json.dumps(data))
            persistence.load(o,'pins')
            restored=o.scene.get(ball.id)
            self.assertTrue(restored.pinned)
            self.assertEqual((restored.x,restored.y),(100,350))
            self.assertFalse(o.scene.get(old.id).pinned)
            self.assertFalse(o.scene.get(tree.id).pinned)

    def test_pinned_stack_persistence_keeps_attachment_and_follows_parent(self):
        from snowdesktop import persistence
        o=self.overlay
        parent=o.scene.add('ball',100,400); o.scene.set_pinned(parent,True)
        child=o.scene.add('ball',105,parent.rect().top()+5,.5)
        o.scene.set_pinned(child,True); o.scene.drop(child,o.world,600)
        self.assertEqual(child.parent,parent.id)
        before=(child.x,child.y)
        with tempfile.TemporaryDirectory() as folder, patch.object(persistence,'DATA',Path(folder)):
            persistence.save(o,'stack'); persistence.load(o,'stack')
        restored=o.scene.get(child.id); parent=o.scene.get(parent.id)
        self.assertTrue(parent.pinned and restored.pinned)
        self.assertEqual(restored.parent,parent.id)
        self.assertEqual((restored.x,restored.y),before)
        parent.x+=20; parent.y-=15; o.scene.update_children()
        self.assertEqual((restored.x,restored.y),(before[0]+20,before[1]-15))

    def test_snowman_and_plow_art_still_use_original_rendering(self):
        from unittest.mock import patch
        for kind,expected in (('snowman',3),('plow',0)):
            with self.subTest(kind=kind):
                image=QImage(300,350,QImage.Format_ARGB32_Premultiplied); image.fill(Qt.transparent)
                painter=QPainter(image)
                with patch('snowdesktop.decorations.snowball',wraps=snowball) as helper:
                    draw_decoration(painter,Decoration(kind,150,300))
                painter.end()
                self.assertEqual(helper.call_count,expected)
                self.assertTrue(all(not call.kwargs.get('soft',False) for call in helper.call_args_list))

    def test_fine_spray_sprite_preserves_smaller_size_tiers(self):
        from snowdesktop.snow import Flake
        widths=[]
        for size in (.7,1.3,2.1):
            flake=Flake(0,0,0,size,0,2,chunk=True,visual=True)
            image=self.overlay.sprite(flake).toImage()
            widths.append(sum(image.pixelColor(x,16).alpha()>10 for x in range(32)))
        self.assertLess(widths[0],widths[1])
        self.assertLess(widths[1],widths[2])

    def test_note_hide_reopen_and_disk_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'notes'/'note-1.txt'
            note=StickyNote('便签','NOTES','初始文字','#243F4A',path)
            note.show(); note.editor.setPlainText('热茶\n和冬夜。')
            note.close()
            self.assertFalse(note.isVisible())
            note.showNormal()
            self.assertTrue(note.isVisible())
            self.assertEqual(note.editor.toPlainText(),'热茶\n和冬夜。')
            restored=StickyNote('便签','NOTES','初始文字','#243F4A',path)
            self.assertEqual(restored.editor.toPlainText(),'热茶\n和冬夜。')
            for window in (note,restored):
                window.closing=True; window.close(); window.deleteLater()


if __name__=='__main__': unittest.main()
