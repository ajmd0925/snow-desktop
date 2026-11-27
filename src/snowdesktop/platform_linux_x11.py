"""EWMH geometry, including WM decoration extents; wmctrl is a degraded fallback."""
import logging
import subprocess
import time
from Xlib import X, display, error
from .window_tracker import WindowInfo, WindowTracker

log = logging.getLogger(__name__)


class X11WindowTracker(WindowTracker):
    def __init__(self):
        super().__init__()
        self.dpy = None
        self.atoms = {}
        self.last_fallback = 0
        self.cached = []
        try:
            self.dpy = display.Display()
            self.root = self.dpy.screen().root
        except Exception as exc:
            self.error = f"X11 连接失败：{exc}"
            log.warning(self.error)

    def atom(self, name):
        if name not in self.atoms:
            self.atoms[name] = self.dpy.intern_atom(name)
        return self.atoms[name]

    def prop(self, win, name):
        prop = win.get_full_property(self.atom(name), X.AnyPropertyType)
        return prop.value if prop else None

    def poll(self):
        if not self.dpy:
            return self.fallback()
        result = []
        try:
            ids = self.prop(self.root, "_NET_CLIENT_LIST_STACKING")
            if ids is None:
                ids = self.prop(self.root, "_NET_CLIENT_LIST")
            desktop = self.prop(self.root, "_NET_CURRENT_DESKTOP")
            desktop = int(desktop[0]) if desktop is not None else 0
            for xid in ids if ids is not None else []:
                if str(xid) in self.excluded:
                    continue
                try:
                    w = self.dpy.create_resource_object("window", int(xid))
                    if w.get_attributes().map_state != X.IsViewable:
                        continue
                    states = self.prop(w, "_NET_WM_STATE")
                    states = set(states) if states is not None else set()
                    if states & {self.atom("_NET_WM_STATE_HIDDEN"), self.atom("_NET_WM_STATE_SHADED")}:
                        continue
                    desk = self.prop(w, "_NET_WM_DESKTOP")
                    if desk is not None and int(desk[0]) not in (desktop, 0xFFFFFFFF):
                        continue
                    types = self.prop(w, "_NET_WM_WINDOW_TYPE")
                    types = set(types) if types is not None else set()
                    if self.atom("_NET_WM_WINDOW_TYPE_DESKTOP") in types:
                        continue
                    panel = self.atom("_NET_WM_WINDOW_TYPE_DOCK") in types
                    cls = w.get_wm_class() or ()
                    app = " ".join(cls)
                    if any(s in app.lower() for s in ("picom", "snowdesktop-overlay")):
                        continue
                    panel = panel or "xfce4-panel" in app.lower()
                    g = w.get_geometry()
                    # translate_coords is called on the destination (root).
                    pos = self.root.translate_coords(w, 0, 0)
                    ext = self.prop(w, "_NET_FRAME_EXTENTS")
                    l, r, t, b = [int(v) for v in ext[:4]] if ext is not None and len(ext) >= 4 else (0, 0, 0, 0)
                    frame_extents = (l, t, r, b) if ext is not None and len(ext) >= 4 else None
                    title = self.prop(w, "_NET_WM_NAME")
                    if isinstance(title, bytes):
                        title = title.decode("utf-8", "replace")
                    if title is None:
                        title = w.get_wm_name() or "窗口"
                    if g.width > 35 and g.height > 12:
                        result.append(WindowInfo(str(xid), pos.x-l, pos.y-t,
                                                 g.width+l+r, g.height+t+b, str(title), app, panel, frame_extents))
                except (error.XError, ValueError, TypeError):
                    continue  # A client can disappear between property requests.
            self.error = ""
            return result
        except Exception as exc:
            self.error = str(exc)
            return self.fallback()

    def fallback(self):
        # Never spawn wmctrl at animation-frame frequency.
        if time.monotonic() - self.last_fallback < 0.5:
            return self.cached
        self.last_fallback = time.monotonic()
        result = []
        try:
            out = subprocess.run(["wmctrl", "-lGpx"], capture_output=True, text=True, timeout=0.3)
            for line in out.stdout.splitlines():
                p = line.split(None, 9)
                if len(p) < 10:
                    continue
                wid, desk, _, x, y, width, height, app, _, title = p
                wid = str(int(wid, 16))
                if wid in self.excluded or "desktop" in app.lower():
                    continue
                result.append(WindowInfo(wid, int(x), int(y), int(width), int(height), title, app,
                                         "panel" in app.lower()))
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        self.cached = result
        return result

    def close(self):
        if self.dpy:
            self.dpy.close()
