"""Shared original Qt icon and native Windows window-icon refresh."""
import sys
from pathlib import Path
from PySide6.QtCore import QObject, QEvent, QTimer, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon


def resolve_icon_path():
    path=(Path(__file__).resolve().parents[2]/'assets'/'snow-desktop.ico').resolve()
    if not path.is_file(): raise FileNotFoundError(f'Snow Desktop icon is missing: {path}')
    return path


ICON_PATH=resolve_icon_path()


def snow_icon():
    icon=QIcon(str(resolve_icon_path()))
    if icon.isNull(): raise RuntimeError(f'Cannot load Snow Desktop icon: {ICON_PATH}')
    source=icon.pixmap(256,256)
    if source.isNull(): raise RuntimeError(f'Cannot decode Snow Desktop icon: {ICON_PATH}')
    for size in (16,20,24,32,48):
        pix=icon.pixmap(size,size)
        if pix.isNull() or pix.width()!=size or pix.height()!=size:
            pix=source.scaled(size,size,Qt.KeepAspectRatio,Qt.SmoothTransformation)
        icon.addPixmap(pix)
    return icon


class SnowTrayIcon(QSystemTrayIcon):
    """Keep Qt's single notification icon and its native owner in sync."""
    def __init__(self,parent):
        super().__init__(parent)
        self._snow_icon=snow_icon()
        self.setIcon(self._snow_icon)
        if sys.platform=='win32':
            # Qt can recreate its private HWND after Explorer/DPI changes. A
            # deferred refresh also covers creation during show(). Qt owns the
            # NOTIFYICONDATA identity; setIcon updates its shell hIcon itself.
            self._refresh_timer=QTimer(self)
            self._refresh_timer.setInterval(2000)
            self._refresh_timer.timeout.connect(self.refresh_icon)

    def refresh_icon(self):
        self.setIcon(self._snow_icon)
        if sys.platform=='win32':
            from .platform_windows import set_tray_window_icons
            set_tray_window_icons(ICON_PATH)

    def show(self):
        super().show()
        self.refresh_icon()
        if hasattr(self,'_refresh_timer'):
            QTimer.singleShot(0,self.refresh_icon)
            self._refresh_timer.start()

    def hide(self):
        if hasattr(self,'_refresh_timer'): self._refresh_timer.stop()
        super().hide()


class _NativeIconFilter(QObject):
    def eventFilter(self,window,event):
        if event.type() in (QEvent.Show,QEvent.WinIdChange,QEvent.WindowStateChange):
            # effectiveWinId does not create an HWND while one is being torn
            # down. Reapply when Qt recreates the overlay after flag changes.
            hwnd=window.effectiveWinId()
            if hwnd:
                from .platform_windows import set_window_icon
                set_window_icon(int(hwnd),ICON_PATH)
        return False


def install_window_icon(window):
    window.setWindowIcon(snow_icon())
    if sys.platform=='win32':
        window._snow_icon_filter=_NativeIconFilter(window)
        window.installEventFilter(window._snow_icon_filter)
