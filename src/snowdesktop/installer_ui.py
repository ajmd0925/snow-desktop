"""Visible shortcut management, shared by the launcher and the running tray."""
import copy
import ctypes
import sys
import hashlib
from pathlib import Path

from PySide6.QtCore import QLockFile, QStandardPaths, QThread, QTimer, Qt, Signal
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMessageBox,
                              QProgressBar, QPushButton, QVBoxLayout, QWidget)
from .icons import install_window_icon
from .platform_windows import app_launch_spec, ensure_app_shortcut, remove_app_shortcuts
from .theme import STYLE

HONESTY='这不会下载或复制整个应用，只会创建约 1–2 KB 的快捷方式，指向项目文件夹里现有的程序。'
UNINSTALL_COPY='退出应用后删除这些快捷方式即可从桌面和开始菜单移除；项目仍在原文件夹，若要完全去掉再删除项目文件夹。'
NAMES={'project':'项目快捷方式','desktop':'桌面快捷方式','programs':'开始菜单快捷方式'}
_window=None


class ShortcutWorker(QThread):
    advanced=Signal(str,object)
    completed=Signal(object)

    def __init__(self,root,uninstall,parent):
        super().__init__(parent)
        self.root=root; self.uninstall=uninstall

    def run(self):
        from .platform_windows import ShortcutResult
        operation=remove_app_shortcuts if self.uninstall else ensure_app_shortcut
        try:
            result=operation(self.root,progress=lambda step,result:
                             self.advanced.emit(step,copy.deepcopy(result)))
        except Exception as exc:
            result=ShortcutResult(error=str(exc),operation='uninstall' if self.uninstall else 'install')
        self.completed.emit(result)


class InstallerWindow(QWidget):
    def __init__(self,root=None,uninstall=False):
        super().__init__()
        self.root=app_launch_spec(root)['workdir']
        self.worker=None; self.busy=False; self.uninstall_mode=uninstall
        QApplication.instance().aboutToQuit.connect(self.finish_before_quit)
        self.setWindowTitle('冬日桌面 · 安装快捷方式')
        self.setObjectName('night'); self.resize(680,570)
        self.setStyleSheet(STYLE+'''
QProgressBar { border: 1px solid #53758B; border-radius: 6px; background: #102737; text-align: center; min-height: 23px; }
QProgressBar::chunk { background: #537E98; border-radius: 5px; }
''')
        install_window_icon(self)
        layout=QVBoxLayout(self); layout.setContentsMargins(26,24,26,24); layout.setSpacing(16)
        self.status=QLabel('正在检查'); self.status.setObjectName('section'); layout.addWidget(self.status)
        self.honesty=QLabel(HONESTY); self.honesty.setWordWrap(True); layout.addWidget(self.honesty)
        self.progress=QProgressBar(); self.progress.setRange(0,5); self.progress.setValue(0); layout.addWidget(self.progress)
        self.step=QLabel('检查 pythonw / 启动器 / 图标 → 项目 → 桌面 → 开始菜单 → 完成')
        self.step.setWordWrap(True); layout.addWidget(self.step)
        self.paths={}
        for name,title in NAMES.items():
            label=QLabel(f'{title}：等待解析')
            label.setWordWrap(True); label.setTextFormat(Qt.PlainText)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.paths[name]=label; layout.addWidget(label)
        self.paths['project'].setText(f'项目快捷方式：{self.root / "冬日桌面.lnk"}')
        self.summary=QLabel('点击“卸载快捷方式”后仅移除链接。' if uninstall else '正在准备创建快捷方式…')
        self.summary.setWordWrap(True); self.summary.setTextFormat(Qt.PlainText); layout.addWidget(self.summary)
        copy_label=QLabel(UNINSTALL_COPY); copy_label.setWordWrap(True); copy_label.setObjectName('muted'); layout.addWidget(copy_label)
        layout.addStretch()
        buttons=QHBoxLayout(); layout.addLayout(buttons)
        self.uninstall_button=QPushButton('卸载快捷方式'); buttons.addWidget(self.uninstall_button)
        self.uninstall_button.clicked.connect(lambda:self.start_operation(True))
        buttons.addStretch()
        self.finish_button=QPushButton('关闭' if uninstall else '完成'); self.finish_button.setObjectName('primary')
        self.finish_button.setEnabled(uninstall); buttons.addWidget(self.finish_button)
        self.finish_button.clicked.connect(self.close)
        self.start_timer=QTimer(self); self.start_timer.setSingleShot(True)
        self.start_timer.timeout.connect(lambda:self.start_operation(False))
        if not uninstall: self.start_timer.start(0)

    def focus_window(self):
        self.showNormal(); self.raise_(); self.activateWindow()

    def start_operation(self,uninstall):
        if self.busy: return
        self.busy=True; self.uninstall_mode=uninstall
        self.status.setText('正在检查'); self.progress.setValue(0)
        self.finish_button.setEnabled(False); self.uninstall_button.setEnabled(False)
        self.worker=ShortcutWorker(self.root,uninstall,self)
        self.worker.advanced.connect(self.on_progress)
        self.worker.completed.connect(self.on_completed)
        self.worker.finished.connect(self.on_worker_finished)
        self.worker.start()

    def on_progress(self,step,result):
        if step=='checked': self.progress.setValue(1)
        for index,name in enumerate(NAMES,2):
            if step==name+'_start':
                self.status.setText('正在移除快捷方式' if self.uninstall_mode else '正在创建快捷方式')
                self.step.setText(('正在移除：' if self.uninstall_mode else '正在写入：')+NAMES[name])
            if step==name: self.progress.setValue(index)
        self.render_locations(result)

    def render_locations(self,result):
        for name,item in result.locations.items():
            path=str(item.path) if item.path else '未能解析路径'
            detail={'pending':'等待处理','written':'已创建','removed':'已移除','missing':'不存在，无需移除','failed':'失败'}[item.state]
            if item.state=='pending' and result.error: detail='未执行'
            if item.size is not None: detail+=f' · {item.size} 字节（{item.size/1024:.2f} KB）'
            if item.error: detail+=' · '+item.error
            if item.fallback_reason: detail+=' · 已使用 APPDATA 备用路径'
            self.paths[name].setText(f'{NAMES[name]}：{path}\n{detail}')

    def on_completed(self,result):
        self.result=result; self.render_locations(result)
        success=not result.error and all(item.success for item in result.locations.values())
        self.status.setText('完成' if success else '失败'); self.progress.setValue(5)
        self.finish_button.setText('完成' if success else '关闭')
        if success:
            self.summary.setText('快捷方式已移除，项目和布置数据仍保留。' if self.uninstall_mode else
                                 '三处快捷方式已创建；重复安装会覆盖同名链接。项目仍在原文件夹。')
        else:
            errors=[result.error] if result.error else []
            errors.extend(f'{NAMES[name]}失败：{item.error or "未完成"}'
                          for name,item in result.locations.items()
                          if not item.success and (item.error or not result.error))
            self.summary.setText('；'.join(errors))
        self.step.setText('移除结束' if self.uninstall_mode else '检查 → 项目 → 桌面 → 开始菜单 → 结束')

    def on_worker_finished(self):
        self.busy=False
        self.finish_button.setEnabled(True); self.uninstall_button.setEnabled(True)
        self.worker.deleteLater(); self.worker=None

    def finish_before_quit(self):
        # Explicit tray Quit can end Qt while the COM worker is still running.
        # Let it release its interfaces before Qt destroys the thread owner.
        if self.worker is not None: self.worker.wait()

    def closeEvent(self,event):
        global _window
        self.start_timer.stop()
        if self.busy: self.finish_before_quit()
        if hasattr(self,'focus_timer'): self.focus_timer.stop()
        if hasattr(self,'focus_path'): self.focus_path.unlink(missing_ok=True)
        if hasattr(self,'lock'): self.lock.unlock()
        if _window is self: _window=None
        super().closeEvent(event)
        self.deleteLater()


def _instance_name(root):
    # Same project/user shares a broker; different project checkouts are independent.
    key=str(Path(root).resolve()).casefold().encode('utf-8')
    return 'snow-shortcuts-'+hashlib.sha256(key).hexdigest()[:24]


def _allow_owner_foreground(lock):
    # A bat launched by the user may grant its foreground permission to the
    # existing window's process before asking Qt to activate that window.
    if sys.platform!='win32': return
    pid,*_=lock.getLockInfo()
    if pid<=0: return
    try:
        allow=ctypes.WinDLL('user32',use_last_error=True).AllowSetForegroundWindow
        allow.argtypes=[ctypes.c_uint32]; allow.restype=ctypes.c_int
        allow(pid)
    except OSError: pass  # Qt still raises / requests attention if Windows refuses.


def open_installer(root=None,uninstall=False):
    """Reuse QApplication and focus the existing local or remote window."""
    global _window
    if _window is not None:
        _window.focus_window(); return _window
    root=app_launch_spec(root)['workdir']; name=_instance_name(root)
    lock=QLockFile(str(Path(QStandardPaths.writableLocation(QStandardPaths.TempLocation))/(name+'.lock')))
    lock.setStaleLockTime(0)
    focus_path=Path(lock.fileName()+'.focus')
    if not lock.tryLock(0):
        _allow_owner_foreground(lock)
        try:
            # A file notification also works where local sockets are unavailable.
            # Only the lock owner installs; its Qt timer raises the existing UI.
            focus_path.touch(exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(None,'冬日桌面 · 安装快捷方式','无法聚焦安装窗口：'+str(exc))
        return None
    focus_path.unlink(missing_ok=True)
    window=InstallerWindow(root,uninstall); window.lock=lock; window.focus_path=focus_path
    window.focus_timer=QTimer(window)
    def focus_remote():
        if focus_path.exists():
            focus_path.unlink(missing_ok=True)
            window.focus_window()
    window.focus_timer.timeout.connect(focus_remote)
    window.focus_timer.start(150)
    _window=window; window.focus_window()
    return window


def main(uninstall=False):
    app=QApplication.instance()
    owns_app=app is None
    if owns_app:
        from .platform_windows import set_app_user_model_id
        set_app_user_model_id()
        app=QApplication([])
    window=open_installer(uninstall=uninstall)
    return app.exec() if owns_app and window is not None else 0
