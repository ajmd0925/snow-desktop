import argparse
import logging
import os
from pathlib import Path
import signal
import sys
from PySide6.QtCore import Qt, QTimer, QLockFile, QEvent, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu, QWidget, QVBoxLayout, QLabel, QPlainTextEdit
from .overlay import Overlay
from .ui_panel import Panel
from .icons import snow_icon, install_window_icon, SnowTrayIcon
from .theme import STYLE,font
from . import persistence

log=logging.getLogger(__name__)


class TaskbarHost(QWidget):
    minimized=Signal()
    restored=Signal()

    def __init__(self):
        super().__init__(None,Qt.Window|Qt.FramelessWindowHint|Qt.WindowMinimizeButtonHint)
        self.closing=False
        self.setWindowTitle('冬日桌面'); install_window_icon(self)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowOpacity(0)
        self.setFixedSize(1,1); self.move(-10000,-10000)

    def showEvent(self,event):
        super().showEvent(event)
        from .platform_windows import set_taskbar_window, set_taskbar_properties
        set_taskbar_window(int(self.winId()))
        set_taskbar_properties(int(self.winId()))
        if not self.isMinimized(): self.move(-10000,-10000)

    def changeEvent(self,event):
        super().changeEvent(event)
        if event.type()==QEvent.WindowStateChange:
            if self.isMinimized(): self.minimized.emit()
            elif event.oldState()&Qt.WindowMinimized:
                self.move(-10000,-10000); self.restored.emit()

    def event(self,event):
        result=super().event(event)
        if event.type()==QEvent.WindowActivate and not self.isMinimized(): self.restored.emit()
        return result

    def closeEvent(self,event):
        if self.closing: event.accept()
        else:
            event.ignore(); self.minimized.emit()


class StickyNote(QWidget):
    """A real top-level note; closing hides it and retains its editor."""
    def __init__(self,title,subtitle,body,bg,path=None):
        super().__init__()
        install_window_icon(self)
        self.path=path
        self.closing=False
        self.setWindowTitle(title); self.setMinimumSize(300,240); self.resize(440,340)
        self.setStyleSheet(f'QWidget {{ background: {bg}; color: #F1EBDD; }} QLabel {{ background: transparent; }}'
                          'QPlainTextEdit { background: transparent; color: #F1EBDD; border: none; padding: 0;'
                          ' selection-background-color: #657B84; }')
        layout=QVBoxLayout(self); layout.setContentsMargins(30,27,30,30); layout.setSpacing(18)
        sub=QLabel(subtitle); sub.setFont(font(9,False,'Inter')); sub.setStyleSheet('color: #C8B786;'); layout.addWidget(sub)
        heading=QLabel(title); heading.setFont(font(22,False,'Noto Serif CJK SC')); layout.addWidget(heading)
        self.editor=QPlainTextEdit(); self.editor.setFont(font(13)); layout.addWidget(self.editor,1)
        if path is not None:
            try: body=path.read_text(encoding='utf-8')
            except FileNotFoundError: pass
            except (OSError,UnicodeError): log.exception('无法恢复便签内容')
        self.editor.setPlainText(body)
        self.save_timer=QTimer(self); self.save_timer.setSingleShot(True); self.save_timer.setInterval(600)
        self.save_timer.timeout.connect(self.save_text)
        self.editor.textChanged.connect(lambda:self.save_timer.start())

    def save_text(self):
        self.save_timer.stop()
        if self.path is None: return
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.path.with_suffix('.tmp')
            tmp.write_text(self.editor.toPlainText(),encoding='utf-8'); tmp.replace(self.path)
        except OSError: log.exception('无法保存便签内容，当前会话仍保留文字')

    def closeEvent(self,event):
        self.save_text()
        if self.closing:
            event.accept()
        else:
            event.ignore(); self.hide()


def demo_windows(app,screen,save=True):
    """Ordinary independent Qt top-level clients, visible to EWMH / EnumWindows."""
    windows=[]
    for n,(title,subtitle,body,bg) in enumerate([
        ('冬日便签','WINTER NOTES / 01','今天适合慢一点。\n\n一杯热茶，一场小雪。\n把温柔的事留在桌面。','#243F4A'),
        ('十一月的小计划','SLOW DAYS / 02','☑ 给桌面挂上灯\n☑ 堆一个戴围巾的雪人\n☐ 等第一场真正的雪','#4A3C46'),
    ]):
        path=persistence.DATA/'notes'/f'note-{n+1}.txt' if save else None
        w=StickyNote(title,subtitle,body,bg,path)
        geo=screen.availableGeometry()
        w.move(geo.x()+max(0,min(520+n*510,geo.width()-w.width())),
               geo.y()+max(0,min(320+n*110,geo.height()-w.height())))
        w.show(); windows.append(w)
    return windows


class Controller:
    def __init__(self,app,args):
        self.app=app; self.args=args
        self.app.setWindowIcon(snow_icon())
        if sys.platform=='win32':
            from .platform_windows import WindowsWindowTracker
            tracker=WindowsWindowTracker()
        else:
            from .platform_linux_x11 import X11WindowTracker
            tracker=X11WindowTracker()
        self.tracker=tracker
        self.is_minimized=False; self.demo=[]
        self.taskbar_host=TaskbarHost()
        self.overlay=Overlay(tracker,app.primaryScreen())
        self.panel=Panel(self.overlay)
        self.taskbar_host.minimized.connect(self.minimize_app)
        self.taskbar_host.restored.connect(self.restore_app)
        self.panel.minimize_requested.connect(self.minimize_app)
        self.panel.quit_requested.connect(self.quit)
        self.panel.save_requested.connect(self.save)
        self.panel.load_requested.connect(self.load)
        self.panel.notes_requested.connect(self.show_demo_notes)
        self.overlay.request_panel.connect(self.show_panel)
        self.tray=SnowTrayIcon(app)
        self.tray.setToolTip('下雪桌面 · Snow Desktop')
        menu=QMenu(); menu.setStyleSheet(STYLE)
        self.snow_action=menu.addAction('停雪',self.toggle_snow)
        menu.addAction('清扫积雪',self.overlay.world.clear)
        menu.addSeparator(); menu.addAction('打开面板',self.show_panel)
        menu.addAction('打开冬日便签',self.show_demo_notes)
        self.mode_action=menu.addAction('装饰模式',self.toggle_mode); self.mode_action.setCheckable(True)
        self.visible_action=menu.addAction('收起装饰',self.toggle_visible)
        menu.addSeparator(); menu.addAction('保存当前布置',lambda:self.save('冬夜'))
        menu.addAction('最小化',self.minimize_app)
        menu.addAction('添加到桌面',self.add_to_desktop)
        menu.addAction('从桌面移除',self.remove_from_desktop)
        menu.addAction('退出',self.quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_activate)
        if QSystemTrayIcon.isSystemTrayAvailable(): self.tray.show()
        else:
            log.warning('未检测到系统托盘，面板仍可操作和退出。')
            self.panel.allow_hide=False
            self.panel.minimize_button.setEnabled(False)
            self.panel.minimize_button.setToolTip('当前没有托盘，保留面板以便退出')
        self.overlay.mode_changed.connect(self.mode_action.setChecked)
        self.taskbar_host.show()
        self.tracker.excluded.add(str(int(self.taskbar_host.winId())))
        self.overlay.show(); self.overlay.register()
        self.tracker.excluded.add(str(int(self.panel.winId())))
        if args.demo_windows: self.show_demo_notes()
        self.refresh_looks()
        if (persistence.DATA/'autosave.json').exists() and not args.fresh:
            self.load('autosave')
        elif not args.empty:
            self.starter_scene()
        self.show_panel()
        self.heartbeat=QTimer(); self.heartbeat.timeout.connect(self.sync_menu); self.heartbeat.start(800)
        self.autosave_timer=QTimer(); self.autosave_timer.timeout.connect(self.autosave); self.autosave_timer.start(45000)
        app.aboutToQuit.connect(self.cleanup)
        # Python signal handlers run between Qt timer events.
        signal.signal(signal.SIGINT,lambda *_:self.quit())
        signal.signal(signal.SIGTERM,lambda *_:self.quit())
        if args.quit_after: QTimer.singleShot(int(args.quit_after*1000),self.quit)

    def starter_scene(self):
        o=self.overlay; y=o.world.floor_y
        o.scene.add('snowman',o.width()*.69,y,.9)
        o.scene.add('tree',o.width()*.86,y,1.03)
        o.scene.add('plow',o.width()*.44,y,.8)
        o.scene.add('lights',o.width()*.52,105,width=520,layout='swag',colorway='warm',style='retro',animation='twinkle')
        o.scene.selected=''; o.scene.update_children(); o.poll_windows()

    def show_panel(self):
        if self.is_minimized:
            self.restore_app(); return
        if not self.panel.isVisible():
            geo=self.app.primaryScreen().availableGeometry()
            self.panel.move(geo.x()+32,geo.y()+max(24,(geo.height()-self.panel.height())//2))
        self.panel.refresh_controls(); self.panel.show(); self.panel.raise_(); self.panel.activateWindow()

    def minimize_app(self):
        if self.is_minimized: return
        self.is_minimized=True
        self.overlay.finish_drag()
        self.panel.hide()
        self.taskbar_host.showMinimized()

    def restore_app(self):
        if not self.is_minimized:
            self.show_panel(); return
        self.is_minimized=False
        self.taskbar_host.showNormal()
        self.show_panel()

    def show_demo_notes(self):
        if self.is_minimized: self.restore_app()
        # Notes are deliberately tracked as ordinary clients, not excluded like
        # our overlay and control panel. This also works without --demo-windows.
        if not self.demo:
            self.demo=demo_windows(self.app,self.app.primaryScreen(),save=not self.args.no_save)
        if self.overlay.editing: self.overlay.set_editing(False)
        for note in self.demo:
            note.showNormal(); note.raise_()
        self.demo[-1].activateWindow()
        self.panel.message.setText('冬日便签已打开 · 点击正文编辑，关闭后可在落雪页重新打开。')

    def add_to_desktop(self):
        from .installer_ui import open_installer
        open_installer()

    def remove_from_desktop(self):
        from .installer_ui import open_installer
        open_installer(uninstall=True)

    def tray_activate(self,reason):
        if reason in (QSystemTrayIcon.Trigger,QSystemTrayIcon.DoubleClick): self.show_panel()

    def toggle_snow(self):
        self.overlay.world.running=not self.overlay.world.running; self.panel.refresh_controls()

    def toggle_mode(self):
        self.panel.set_mode(not self.overlay.editing)

    def toggle_visible(self):
        self.overlay.toggle_visible(); self.panel.refresh_controls()

    def sync_menu(self):
        self.snow_action.setText('停雪' if self.overlay.world.running else '开始下雪')
        self.visible_action.setText('收起装饰' if self.overlay.decorations_visible else '恢复装饰')

    def refresh_looks(self):
        name=self.panel.looks.currentData()
        self.panel.looks.clear()
        for name_ in persistence.list_looks(): self.panel.looks.addItem(name_,name_)
        index=self.panel.looks.findData(name)
        if index>=0: self.panel.looks.setCurrentIndex(index)

    def save(self,name):
        try:
            path=persistence.save(self.overlay,name); self.refresh_looks()
            self.panel.message.setText(f'已保存「{path.stem}」· 下次还在这里。')
        except (OSError,ValueError) as exc: self.panel.message.setText(f'保存失败：{exc}')

    def load(self,name):
        if not name: self.panel.message.setText('还没有保存的布置。'); return
        try:
            persistence.load(self.overlay,name); self.panel.refresh_controls()
            self.panel.message.setText(f'已恢复「{name}」· 缺失的窗口会解除吸附。')
        except (OSError,ValueError,TypeError,KeyError,RecursionError) as exc:
            log.exception('恢复布置失败'); self.panel.message.setText(f'无法恢复：{exc}')

    def autosave(self):
        if not self.args.no_save:
            try: persistence.save(self.overlay,'autosave')
            except OSError: log.exception('自动保存失败')

    def quit(self):
        self.taskbar_host.closing=True
        self.panel.closing=True
        for note in self.demo: note.closing=True
        self.app.quit()

    def cleanup(self):
        for note in self.demo: note.save_text()
        self.autosave(); self.overlay.timer.stop(); self.overlay.poll_timer.stop()
        self.tray.hide(); self.taskbar_host.hide(); self.tracker.close()


def main():
    parser=argparse.ArgumentParser(description='Snow Desktop / 下雪桌面')
    parser.add_argument('--demo-windows',action='store_true',help='打开两扇真实便签窗口')
    parser.add_argument('--fresh',action='store_true',help='本次不恢复上次自动保存')
    parser.add_argument('--empty',action='store_true',help='首次启动不放置默认装饰')
    parser.add_argument('--no-save',action='store_true',help='关闭自动保存（测试使用）')
    parser.add_argument('--quit-after',type=float,help='在指定秒数后自动退出（测试使用）')
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(levelname)s %(name)s: %(message)s')
    # Qt's fatal xcb startup gives little guidance when X11 is sandboxed.
    if sys.platform.startswith('linux') and os.environ.get('QT_QPA_PLATFORM')!='offscreen':
        try:
            from Xlib import display
            check=display.Display(); check.close()
        except Exception as exc:
            print(f'无法连接桌面 DISPLAY={os.environ.get("DISPLAY",":3")}：{exc}\n请在可访问 X11 的桌面终端运行 ./run-preview.sh。',file=sys.stderr)
            return 2
    if sys.platform=='win32':
        from .platform_windows import set_app_user_model_id
        if not set_app_user_model_id(): log.warning('无法设置 Windows 应用标识')
    app=QApplication(sys.argv[:1]); app.setApplicationName('SnowDesktop'); app.setOrganizationName('SnowDesktop')
    app.setWindowIcon(snow_icon())
    app.setQuitOnLastWindowClosed(False); app.setFont(font(11))
    persistence.DATA.mkdir(exist_ok=True)
    lock=QLockFile(str(persistence.DATA/'preview.lock')); lock.setStaleLockTime(30000)
    if not lock.tryLock(0):
        print('下雪桌面已在运行，请从托盘打开面板。',file=sys.stderr); return 1
    controller=Controller(app,args)
    app._snow_controller=controller
    result=app.exec(); lock.unlock(); return result
