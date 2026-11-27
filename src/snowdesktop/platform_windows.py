"""Native Win32 tracker and shell icons; no pywin32 dependency."""
import ctypes
import os
from dataclasses import dataclass, field
import sys
import uuid
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from .window_tracker import WindowInfo, WindowTracker

APP_USER_MODEL_ID='SnowDesktop.App'
FOLDERID_Desktop='B4BFCC3A-DB2C-424C-B029-7FE99A87C641'
FOLDERID_Programs='A77F5D77-2E2B-44C3-A6A2-ABA65129A305'
_icon_handles={}


class GUID(ctypes.Structure):
    _fields_=[('data1',ctypes.c_uint32),('data2',ctypes.c_uint16),
              ('data3',ctypes.c_uint16),('data4',ctypes.c_ubyte*8)]

    def __init__(self,value):
        super().__init__()
        ctypes.memmove(ctypes.byref(self),uuid.UUID(value).bytes_le,16)


class PROPERTYKEY(ctypes.Structure):
    _fields_=[('fmtid',GUID),('pid',ctypes.c_uint32)]


class _CountedPointer(ctypes.Structure):
    _fields_=[('count',ctypes.c_uint32),('pointer',ctypes.c_void_p)]


class _PropValue(ctypes.Union):
    # PROPVARIANT's union includes counted pointers: 16 bytes on Win64, 8 on Win32.
    _fields_=[('pwszVal',ctypes.c_wchar_p),('wide',ctypes.c_int64),('array',_CountedPointer)]


class PROPVARIANT(ctypes.Structure):
    _anonymous_=('value',)
    _fields_=[('vt',ctypes.c_uint16),('reserved1',ctypes.c_uint16),
              ('reserved2',ctypes.c_uint16),('reserved3',ctypes.c_uint16),('value',_PropValue)]


_APP_PROPERTY_GUID='9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3'
_PROPERTY_IDS={'ID':5,'RelaunchIconResource':3,'RelaunchCommand':2,'RelaunchDisplayName':4}
_IID_PROPERTY_STORE='886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99'
_HRESULT=ctypes.c_int32


def app_launch_spec(root=None):
    """Absolute, relocatable project paths shared by the HWND and .lnk."""
    root=Path(root or Path(__file__).resolve().parents[2]).resolve()
    target=root/'.venv'/'Scripts'/'pythonw.exe'
    launcher=root/'launch-snow-desktop.py'
    icon=root/'assets'/'snow-desktop.ico'
    return dict(shortcut=root/'冬日桌面.lnk',target=target,launcher=launcher,
                arguments=f'"{launcher}"',workdir=root,icon=icon,
                aumid=APP_USER_MODEL_ID,command=f'"{target}" "{launcher}"')


def _check_hresult(result):
    if result<0: raise OSError(f'Windows shell HRESULT 0x{result & 0xffffffff:08X}')


@contextmanager
def _com_apartment():
    ole=ctypes.WinDLL('ole32',use_last_error=True)
    ole.CoInitializeEx.argtypes=[ctypes.c_void_p,ctypes.c_uint32]
    ole.CoInitializeEx.restype=_HRESULT
    ole.CoUninitialize.argtypes=[]; ole.CoUninitialize.restype=None
    result=ole.CoInitializeEx(None,2)  # COINIT_APARTMENTTHREADED
    if result!=-2147417850: _check_hresult(result)  # Existing Qt apartment is also usable.
    try: yield ole
    finally:
        if result>=0: ole.CoUninitialize()


def _com_call(pointer,index,restype,argtypes,*args):
    table=ctypes.cast(pointer,ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    method=ctypes.WINFUNCTYPE(restype,ctypes.c_void_p,*argtypes)(table[index])
    return method(pointer,*args)


def _release(pointer):
    if pointer: _com_call(pointer,2,ctypes.c_uint32,[])


def _query_interface(pointer,iid):
    result=ctypes.c_void_p(); guid=GUID(iid)
    _check_hresult(_com_call(pointer,0,_HRESULT,[ctypes.POINTER(GUID),ctypes.POINTER(ctypes.c_void_p)],
                             ctypes.byref(guid),ctypes.byref(result)))
    return result


def _relaunch_properties(spec):
    return {'RelaunchIconResource':f"{spec['icon']},0",'RelaunchCommand':spec['command'],
            'RelaunchDisplayName':'冬日桌面','ID':spec['aumid']}


def _write_properties(store,values):
    for name,text in values.items():
        key=PROPERTYKEY(GUID(_APP_PROPERTY_GUID),_PROPERTY_IDS[name])
        # SetValue copies the caller-owned VT_LPWSTR; keep its buffer alive for
        # the call. No COM allocation/GetValue, so no PropVariantClear is needed.
        buffer=ctypes.create_unicode_buffer(text)
        value=PROPVARIANT(); value.vt=31; value.pwszVal=ctypes.cast(buffer,ctypes.c_wchar_p)
        _check_hresult(_com_call(store,6,_HRESULT,[ctypes.POINTER(PROPERTYKEY),ctypes.POINTER(PROPVARIANT)],
                                 ctypes.byref(key),ctypes.byref(value)))
    _check_hresult(_com_call(store,7,_HRESULT,[]))  # IPropertyStore.Commit


def set_taskbar_properties(hwnd):
    """Give Explorer an icon and relaunch identity independent of pythonw.exe."""
    if sys.platform!='win32' or not hwnd: return False
    store=ctypes.c_void_p()
    try:
        with _com_apartment():
            shell=ctypes.WinDLL('shell32',use_last_error=True)
            getter=shell.SHGetPropertyStoreForWindow
            getter.argtypes=[wintypes.HWND,ctypes.POINTER(GUID),ctypes.POINTER(ctypes.c_void_p)]
            getter.restype=_HRESULT
            try:
                _check_hresult(getter(hwnd,ctypes.byref(GUID(_IID_PROPERTY_STORE)),ctypes.byref(store)))
                _write_properties(store,_relaunch_properties(app_launch_spec()))
            finally: _release(store)
        return True
    except OSError: return False


def _known_folder_path(ole,folder_id):
    """Resolve the current user's shell folder, including redirected locations."""
    shell=ctypes.WinDLL('shell32',use_last_error=True)
    getter=shell.SHGetKnownFolderPath
    getter.argtypes=[ctypes.POINTER(GUID),wintypes.DWORD,wintypes.HANDLE,
                     ctypes.POINTER(ctypes.c_wchar_p)]
    getter.restype=_HRESULT
    ole.CoTaskMemFree.argtypes=[ctypes.c_void_p]; ole.CoTaskMemFree.restype=None
    path=ctypes.c_wchar_p()
    try:
        _check_hresult(getter(ctypes.byref(GUID(folder_id)),0,None,ctypes.byref(path)))
        if not path.value: raise OSError('Windows shell folder is unavailable')
        return Path(path.value)
    finally:
        if path: ole.CoTaskMemFree(ctypes.cast(path,ctypes.c_void_p))


@dataclass
class ShortcutLocation:
    path: Path | None = None
    success: bool = False
    error: str = ''
    size: int | None = None
    state: str = 'pending'
    fallback_reason: str = ''


@dataclass
class ShortcutResult:
    locations: dict = field(default_factory=lambda: {
        name: ShortcutLocation() for name in ('project','desktop','programs')})
    error: str = ''
    operation: str = 'install'

    def __bool__(self):
        if self.operation=='install': return self.locations['project'].success
        return not self.error and all(item.success for item in self.locations.values())


def _shortcut_folder(ole,folder_id,location,create=False):
    try:
        return _known_folder_path(ole,folder_id)
    except OSError as exc:
        if folder_id!=FOLDERID_Programs: raise
        appdata=os.environ.get('APPDATA')
        if not appdata: raise OSError(f'{exc}；APPDATA 未设置') from exc
        folder=Path(appdata)/'Microsoft'/'Windows'/'Start Menu'/'Programs'
        location.path=folder/'冬日桌面.lnk'
        location.fallback_reason=str(exc)
        if create: folder.mkdir(parents=True,exist_ok=True)
        return folder


def ensure_app_shortcut(root=None,progress=None):
    """One COM session, fixed filenames; truthiness preserves the launcher contract.

    progress(step, result) runs on the caller's thread at real step boundaries.
    Optional shell locations report errors independently of the required link.
    """
    spec=app_launch_spec(root)
    result=ShortcutResult()
    result.locations['project'].path=spec['shortcut']
    def report(step):
        if progress: progress(step,result)
    report('checking')
    if sys.platform!='win32':
        result.error='仅 Windows 支持创建快捷方式。'
        return result
    missing=[str(spec[name]) for name in ('target','launcher','icon') if not spec[name].is_file()]
    if missing:
        result.error='缺少文件：'+'、'.join(missing)
        return result
    report('checked')
    link=ctypes.c_void_p(); store=ctypes.c_void_p(); persist=ctypes.c_void_p()
    try:
        with _com_apartment() as ole:
            create=ole.CoCreateInstance
            create.argtypes=[ctypes.POINTER(GUID),ctypes.c_void_p,ctypes.c_uint32,
                             ctypes.POINTER(GUID),ctypes.POINTER(ctypes.c_void_p)]
            create.restype=_HRESULT
            try:
                _check_hresult(create(ctypes.byref(GUID('00021401-0000-0000-C000-000000000046')),None,1,
                                      ctypes.byref(GUID('000214F9-0000-0000-C000-000000000046')),ctypes.byref(link)))
                for index,text in ((20,spec['target']),(11,spec['arguments']),(9,spec['workdir'])):
                    _check_hresult(_com_call(link,index,_HRESULT,[ctypes.c_wchar_p],str(text)))
                _check_hresult(_com_call(link,17,_HRESULT,[ctypes.c_wchar_p,ctypes.c_int],str(spec['icon']),0))
                store=_query_interface(link,_IID_PROPERTY_STORE)
                _write_properties(store,_relaunch_properties(spec))
                persist=_query_interface(link,'0000010B-0000-0000-C000-000000000046')
                for name,folder_id in (('project',None),('desktop',FOLDERID_Desktop),('programs',FOLDERID_Programs)):
                    location=result.locations[name]
                    try:
                        if folder_id:
                            location.path=_shortcut_folder(ole,folder_id,location,create=True)/spec['shortcut'].name
                        report(name+'_start')
                        _check_hresult(_com_call(persist,6,_HRESULT,[ctypes.c_wchar_p,wintypes.BOOL],str(location.path),True))
                        location.success=True; location.state='written'
                        try: location.size=location.path.stat().st_size
                        except OSError: pass  # Mock Save or unavailable metadata does not undo a successful Save.
                    except OSError as exc:
                        location.error=str(exc); location.state='failed'
                    report(name)
                    if name=='project' and not location.success: return result
            finally:
                _release(persist); _release(store); _release(link)
    except OSError as exc:
        result.error=str(exc)
    return result


def remove_app_shortcuts(root=None,progress=None):
    """Remove only the three fixed .lnk files, preserving the project and data."""
    result=ShortcutResult(operation='uninstall')
    result.locations['project'].path=app_launch_spec(root)['shortcut']
    def report(step):
        if progress: progress(step,result)
    report('checking')
    if sys.platform!='win32':
        result.error='仅 Windows 支持移除快捷方式。'
        return result
    def remove(name):
        location=result.locations[name]
        report(name+'_start')
        try:
            location.path.unlink()
            location.state='removed'; location.success=True
        except FileNotFoundError:
            location.state='missing'; location.success=True
        except OSError as exc:
            location.error=str(exc); location.state='failed'
        report(name)
    report('checked')
    remove('project')
    try:
        with _com_apartment() as ole:
            for name,folder_id in (('desktop',FOLDERID_Desktop),('programs',FOLDERID_Programs)):
                location=result.locations[name]
                try:
                    location.path=_shortcut_folder(ole,folder_id,location)/'冬日桌面.lnk'
                except OSError as exc:
                    location.error=str(exc); location.state='failed'; report(name)
                    continue
                remove(name)
    except OSError as exc:
        result.error=str(exc)
    return result


def set_app_user_model_id():
    """Call before QApplication so pythonw gets its own shell identity."""
    if sys.platform!='win32': return False
    shell=ctypes.WinDLL('shell32',use_last_error=True)
    setter=shell.SetCurrentProcessExplicitAppUserModelID
    setter.argtypes=[wintypes.LPCWSTR]; setter.restype=ctypes.c_long
    return setter(APP_USER_MODEL_ID)==0


def set_window_icon(hwnd,path):
    """Set both HWND icons. Cache owned HICONs for the process lifetime."""
    if sys.platform!='win32' or not hwnd: return False
    user=ctypes.WinDLL('user32',use_last_error=True)
    user.LoadImageW.argtypes=[wintypes.HINSTANCE,wintypes.LPCWSTR,wintypes.UINT,
                              ctypes.c_int,ctypes.c_int,wintypes.UINT]
    user.LoadImageW.restype=wintypes.HANDLE
    user.SendMessageW.argtypes=[wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]
    user.SendMessageW.restype=ctypes.c_ssize_t
    user.GetSystemMetrics.argtypes=[ctypes.c_int]; user.GetSystemMetrics.restype=ctypes.c_int
    # SetClassLongPtrW is only exported under that name on 64-bit Windows.
    set_class=getattr(user,'SetClassLongPtrW' if ctypes.sizeof(ctypes.c_void_p)==8 else 'SetClassLongW')
    set_class.argtypes=[wintypes.HWND,ctypes.c_int,ctypes.c_ssize_t]
    set_class.restype=ctypes.c_size_t
    success=True
    for kind,metric in ((0,49),(1,11)):  # ICON_SMALL / ICON_BIG; SM_CXSMICON / SM_CXICON
        size=user.GetSystemMetrics(metric) or (16 if kind==0 else 32)
        key=(str(path),size)
        handle=_icon_handles.get(key)
        if not handle:
            handle=user.LoadImageW(None,str(path),1,size,size,0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if handle: _icon_handles[key]=handle
        if handle:
            user.SendMessageW(hwnd,0x80,kind,handle)  # WM_SETICON
            set_class(hwnd,-34 if kind==0 else -14,handle)  # GCLP_HICONSM / GCLP_HICON
        else: success=False
    return success


def set_taskbar_window(hwnd):
    """Keep the dedicated owner in the shell as one regular app window."""
    if sys.platform!='win32' or not hwnd: return False
    user=ctypes.WinDLL('user32',use_last_error=True)
    suffix='PtrW' if ctypes.sizeof(ctypes.c_void_p)==8 else 'W'
    get_long=getattr(user,'GetWindowLong'+suffix)
    set_long=getattr(user,'SetWindowLong'+suffix)
    get_long.argtypes=[wintypes.HWND,ctypes.c_int]; get_long.restype=ctypes.c_ssize_t
    set_long.argtypes=[wintypes.HWND,ctypes.c_int,ctypes.c_ssize_t]; set_long.restype=ctypes.c_ssize_t
    style=get_long(hwnd,-20)
    set_long(hwnd,-20,(style|0x40000)&~0x80)  # WS_EX_APPWINDOW, without WS_EX_TOOLWINDOW
    user.SetWindowPos.argtypes=[wintypes.HWND,wintypes.HWND,ctypes.c_int,ctypes.c_int,
                               ctypes.c_int,ctypes.c_int,wintypes.UINT]
    return bool(user.SetWindowPos(hwnd,None,0,0,0,0,0x37))  # FRAMECHANGED, no move/size/z/activate


def set_tray_window_icons(path):
    """Refresh only this process's Qt tray owners, including message-only HWNDs."""
    if sys.platform!='win32': return False
    user=ctypes.WinDLL('user32',use_last_error=True)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    callback_type=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
    user.EnumThreadWindows.argtypes=[wintypes.DWORD,callback_type,wintypes.LPARAM]
    user.GetClassNameW.argtypes=[wintypes.HWND,wintypes.LPWSTR,ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
    user.FindWindowExW.argtypes=[wintypes.HWND,wintypes.HWND,wintypes.LPCWSTR,wintypes.LPCWSTR]
    user.FindWindowExW.restype=wintypes.HWND
    kernel.GetCurrentThreadId.restype=wintypes.DWORD
    kernel.GetCurrentProcessId.restype=wintypes.DWORD
    pid=kernel.GetCurrentProcessId(); found=set()
    classes=('QTrayIconMessageWindow','QSystemTrayIconMessageWindow',
             'QTrayIconMessageWindowClass','QSystemTrayIconMessageWindowClass')

    @callback_type
    def visit(hwnd,_):
        owner=wintypes.DWORD(); name=ctypes.create_unicode_buffer(256)
        user.GetWindowThreadProcessId(hwnd,ctypes.byref(owner))
        user.GetClassNameW(hwnd,name,len(name))
        if owner.value==pid and name.value in classes: found.add(hwnd)
        return True

    user.EnumThreadWindows(kernel.GetCurrentThreadId(),visit,0)
    for name in classes:
        hwnd=None
        while True:
            hwnd=user.FindWindowExW(wintypes.HWND(-3),hwnd,name,None)  # HWND_MESSAGE
            if not hwnd: break
            visit(hwnd,0)
    return all([set_window_icon(hwnd,path) for hwnd in found]) if found else False


class WindowsWindowTracker(WindowTracker):
    def __init__(self):
        super().__init__()
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.dwm = ctypes.WinDLL("dwmapi", use_last_error=True)
        self.callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        self.user.EnumWindows.argtypes = [self.callback_type, wintypes.LPARAM]
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user.IsIconic.argtypes = [wintypes.HWND]
        self.user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        self.user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        self.user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        self.user.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        self.user.GetWindow.restype = wintypes.HWND
        self.user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        self.dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD]

    def poll(self):
        found = []

        @self.callback_type
        def visit(hwnd, _):
            if str(hwnd) in self.excluded or not self.user.IsWindowVisible(hwnd) or self.user.IsIconic(hwnd):
                return True
            cloaked = wintypes.DWORD()
            if self.dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0 and cloaked.value:
                return True
            cls = ctypes.create_unicode_buffer(256)
            self.user.GetClassNameW(hwnd, cls, len(cls))
            if cls.value in ("Progman", "WorkerW", "tooltips_class32", "#32768", "SysShadow", "IME", "MSCTFIME UI"):
                return True
            if self.user.GetWindowLongW(hwnd, -20) & 0x80 and cls.value not in ("Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
                return True
            rect = wintypes.RECT()
            if self.dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)) != 0:
                if not self.user.GetWindowRect(hwnd, ctypes.byref(rect)):
                    return True
            if rect.right-rect.left < 35 or rect.bottom-rect.top < 12:
                return True
            title = ctypes.create_unicode_buffer(self.user.GetWindowTextLengthW(hwnd)+1)
            self.user.GetWindowTextW(hwnd, title, len(title))
            client = wintypes.RECT()
            origin = wintypes.POINT(0, 0)
            extents = None  # Shared fallback preserves a 32 logical-pixel title band.
            if self.user.GetClientRect(hwnd, ctypes.byref(client)) and self.user.ClientToScreen(hwnd, ctypes.byref(origin)):
                extents = (max(0, origin.x-rect.left), max(0, origin.y-rect.top),
                           max(0, rect.right-origin.x-(client.right-client.left)),
                           max(0, rect.bottom-origin.y-(client.bottom-client.top)))
            found.append(WindowInfo(str(hwnd), rect.left, rect.top, rect.right-rect.left,
                                    rect.bottom-rect.top, title.value, cls.value, cls.value.startswith("Shell_"), extents))
            return True

        self.user.EnumWindows(visit, 0)
        # EnumWindows enumerates top-to-bottom, unlike our shared interface.
        return list(reversed(found))
