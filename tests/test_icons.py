"""Original icon frames, Qt windows, and mocked Windows shell integration."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sys
import ctypes
import importlib.util
import subprocess
import tempfile
from pathlib import Path
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest, QSignalSpy
from PySide6.QtWidgets import QApplication, QWidget
from snowdesktop.icons import ICON_PATH, install_window_icon, snow_icon, resolve_icon_path, SnowTrayIcon
from snowdesktop import app as app_module, platform_windows


class MockShell:
    """Decode native COM arguments without creating files or calling Windows."""
    def __init__(self):
        self.ole=Mock(); self.shell=Mock()
        self.ole.CoInitializeEx.return_value=0
        self.ole.CoCreateInstance.side_effect=lambda *args:self.output(args[-1],101)
        self.shell.SHGetPropertyStoreForWindow.side_effect=lambda *args:self.output(args[-1],102)
        self.shell.SHGetKnownFolderPath.side_effect=self.known_folder
        self.ole.CoTaskMemFree.side_effect=lambda pointer:self.freed.append(pointer.value)
        self.folders={platform_windows.FOLDERID_Desktop:Path('/mock/OneDrive - 冬日/桌面'),
                      platform_windows.FOLDERID_Programs:Path('/mock/开始菜单/程序')}
        self.folder_failures=set(); self.save_failures=set()
        self.buffers=[]; self.freed=[]; self.lookups=[]
        self.values={}; self.calls=[]

    def known_folder(self,guid,flags,token,output):
        folder_id=str(uuid.UUID(bytes_le=ctypes.string_at(guid,16))).upper()
        self.lookups.append((folder_id,flags,token))
        if folder_id in self.folder_failures: return -2147467259
        buffer=ctypes.create_unicode_buffer(str(self.folders[folder_id]))
        self.buffers.append(buffer)  # Keep the simulated COM allocation alive until freed.
        return self.output(output,ctypes.addressof(buffer))

    def output(self,pointer,value):
        ctypes.cast(pointer,ctypes.POINTER(ctypes.c_void_p))[0]=value
        return 0

    def dll(self,name,**kwargs):
        return {'ole32':self.ole,'shell32':self.shell}[name]

    def call(self,pointer,index,restype,argtypes,*args):
        self.calls.append((pointer.value,index,args))
        if index==0:
            iid=ctypes.string_at(args[0],16)
            self.output(args[1],102 if iid==bytes(platform_windows.GUID(platform_windows._IID_PROPERTY_STORE)) else 103)
        elif pointer.value==102 and index==6:
            key=ctypes.cast(args[0],ctypes.POINTER(platform_windows.PROPERTYKEY)).contents
            value=ctypes.cast(args[1],ctypes.POINTER(platform_windows.PROPVARIANT)).contents
            assert value.vt==31
            assert bytes(key.fmtid)==bytes(platform_windows.GUID(platform_windows._APP_PROPERTY_GUID))
            self.values[key.pid]=value.pwszVal
        elif pointer.value==103 and index==6 and args[0] in self.save_failures:
            return -2147467259
        return 0


class IconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def test_ico_and_qt_loader_contain_required_sizes(self):
        required={(16,16),(32,32),(48,48),(256,256)}
        self.assertTrue(ICON_PATH.is_file())
        with Image.open(ICON_PATH) as source:
            self.assertEqual(source.format,'ICO')
            self.assertTrue(required<=source.ico.sizes())
            for size in required:
                self.assertEqual(source.ico.getimage(size).size,size)
        icon=snow_icon()
        self.assertFalse(icon.isNull())
        self.assertTrue(required<={(s.width(),s.height()) for s in icon.availableSizes()})
        for width,height in required|{(20,20),(24,24)}:
            self.assertFalse(icon.pixmap(width,height).isNull())

    def test_icon_resolution_from_project_and_other_cwd_with_module_launch(self):
        root=ICON_PATH.parent.parent
        script='''
import runpy
from pathlib import Path
from snowdesktop import icons, app
assert Path(icons.__file__).resolve() == Path(%r)/'src'/'snowdesktop'/'icons.py'
assert icons.resolve_icon_path() == Path(%r)
app.main=lambda: 0
runpy.run_module('snowdesktop',run_name='__main__')
''' % (str(root),str(ICON_PATH))
        with tempfile.TemporaryDirectory() as folder:
            for cwd in (root,Path(folder)):
                module_path=os.pathsep.join(filter(None,(str(root/'src'),os.environ.get('PYTHONPATH'))))
                env=dict(os.environ,PYTHONPATH=module_path,QT_QPA_PLATFORM='offscreen')
                result=subprocess.run([sys.executable,'-c',script],cwd=cwd,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(resolve_icon_path(),root/'assets'/'snow-desktop.ico')
        self.assertTrue(ICON_PATH.is_absolute())

    def test_missing_or_unreadable_icon_fails_explicitly(self):
        from snowdesktop import icons
        with patch.object(Path,'is_file',return_value=False):
            with self.assertRaises(FileNotFoundError): resolve_icon_path()
        with tempfile.TemporaryDirectory() as folder:
            bad=Path(folder)/'broken.ico'; bad.write_text('not an icon')
            with patch.object(icons,'resolve_icon_path',return_value=bad):
                with self.assertRaises(RuntimeError): snow_icon()

    def test_controller_tray_keeps_custom_pixmaps_after_show(self):
        tracker=Mock(excluded=set(),poll=Mock(return_value=[]),dpy=None,last_error='')
        args=SimpleNamespace(demo_windows=False,fresh=True,no_save=True,empty=True,quit_after=None)
        tracker_path=('snowdesktop.platform_windows.WindowsWindowTracker' if sys.platform=='win32'
                      else 'snowdesktop.platform_linux_x11.X11WindowTracker')
        with patch(tracker_path,return_value=tracker), \
             patch.object(app_module.signal,'signal'), \
             patch.object(app_module.QSystemTrayIcon,'isSystemTrayAvailable',return_value=True):
            controller=app_module.Controller(self.app,args)
        try:
            self.assertIsInstance(controller.tray,SnowTrayIcon)
            for size in (16,20,24,32):
                actual=controller.tray.icon().pixmap(size,size).toImage()
                self.assertFalse(actual.isNull())
                self.assertEqual(actual,snow_icon().pixmap(size,size).toImage())
                self.assertEqual(actual,controller.taskbar_host.windowIcon().pixmap(size,size).toImage())
            controller.tray.refresh_icon()
            self.assertFalse(controller.tray.icon().isNull())
            actions=[a for a in controller.tray.contextMenu().actions() if a.text()=='添加到桌面']
            self.assertEqual(len(actions),1)
            from snowdesktop import installer_ui
            with patch.object(installer_ui,'open_installer') as show:
                actions[0].trigger()
                show.assert_called_once_with()
                show.reset_mock()
                remove=[a for a in controller.tray.contextMenu().actions() if a.text()=='从桌面移除']
                self.assertEqual(len(remove),1)
                remove[0].trigger(); show.assert_called_once_with(uninstall=True)
        finally:
            self.app.aboutToQuit.disconnect(controller.cleanup)
            controller.heartbeat.stop(); controller.autosave_timer.stop(); controller.cleanup()
            controller.panel.closing=True; controller.panel.close(); controller.overlay.close()
            controller.panel.deleteLater(); controller.overlay.deleteLater(); controller.tray.deleteLater()
            controller.taskbar_host.closing=True; controller.taskbar_host.close(); controller.taskbar_host.deleteLater()
            self.app.processEvents()

    def test_taskbar_host_minimize_restore_panel_tray_and_notes(self):
        tracker=Mock(excluded=set(),poll=Mock(return_value=[]),dpy=None,last_error='')
        args=SimpleNamespace(demo_windows=False,fresh=True,no_save=True,empty=True,quit_after=None)
        tracker_path=('snowdesktop.platform_windows.WindowsWindowTracker' if sys.platform=='win32'
                      else 'snowdesktop.platform_linux_x11.X11WindowTracker')
        with patch(tracker_path,return_value=tracker), \
             patch.object(app_module.signal,'signal'), \
             patch.object(app_module.QSystemTrayIcon,'isSystemTrayAvailable',return_value=True):
            controller=app_module.Controller(self.app,args)
        c=controller; host=c.taskbar_host
        try:
            self.app.processEvents()
            self.assertEqual(host.windowTitle(),'冬日桌面')
            self.assertEqual(host.windowType(),Qt.Window)
            self.assertEqual(c.overlay.windowType(),Qt.Tool)
            self.assertEqual(c.panel.windowType(),Qt.Tool)
            self.assertIsNone(c.overlay.parentWidget())
            self.assertIsNone(c.panel.parentWidget())
            self.assertTrue(host.isVisible()); self.assertFalse(host.isMinimized())
            self.assertEqual((host.width(),host.height()),(1,1))
            self.assertEqual(host.windowOpacity(),0)
            self.assertIn(str(int(host.winId())),tracker.excluded)
            for size in (16,20,24,32):
                self.assertEqual(host.windowIcon().pixmap(size,size).toImage(),c.tray.icon().pixmap(size,size).toImage())
            c.show_demo_notes(); c.demo[1].hide()
            quit_spy=QSignalSpy(self.app.aboutToQuit)
            QTest.mouseClick(c.panel.app_minimize_button,Qt.LeftButton); self.app.processEvents()
            self.assertTrue(c.is_minimized and host.isMinimized())
            self.assertTrue(c.overlay.isVisible()); self.assertFalse(c.panel.isVisible())
            self.assertTrue(c.demo[0].isVisible()); self.assertFalse(c.demo[1].isVisible())
            self.assertTrue(c.overlay.world.running)
            self.assertTrue(c.overlay.timer.isActive() and c.overlay.poll_timer.isActive())
            with patch.object(c.overlay.world,'step',wraps=c.overlay.world.step) as step:
                QTest.qWait(40); self.assertTrue(step.called)
            self.assertEqual(quit_spy.count(),0)
            # A taskbar restore changes the host's native window state.
            host.showNormal(); self.app.processEvents()
            self.assertFalse(c.is_minimized)
            self.assertTrue(c.overlay.isVisible() and c.panel.isVisible())
            self.assertTrue(c.demo[0].isVisible()); self.assertFalse(c.demo[1].isVisible())
            self.assertEqual((host.width(),host.height()),(1,1))
            c.overlay.set_editing(True)
            action=next(a for a in c.tray.contextMenu().actions() if a.text()=='最小化')
            action.trigger(); c.restore_app()
            self.assertTrue(c.overlay.editing and c.overlay.isVisible() and c.panel.isVisible())
            self.assertFalse(c.overlay.windowFlags()&Qt.WindowTransparentForInput)
            c.overlay.set_editing(False)
            c.minimize_app(); c.minimize_app(); c.show_panel()
            self.assertTrue(c.overlay.isVisible() and c.panel.isVisible())
            c.minimize_app(); c.tray_activate(app_module.QSystemTrayIcon.Trigger)
            self.assertFalse(c.is_minimized)
            host.showMinimized(); self.app.processEvents()
            self.assertTrue(c.is_minimized); self.assertTrue(c.overlay.isVisible())
            c.restore_app(); host.close()
            self.assertTrue(c.is_minimized); self.assertEqual(quit_spy.count(),0)
            c.restore_app()
            QTest.mouseClick(c.panel.minimize_button,Qt.LeftButton)
            self.assertFalse(c.panel.isVisible()); self.assertTrue(c.overlay.isVisible())
            self.assertTrue(c.demo[0].isVisible())
            # Clicking the normal host also reopens a panel hidden with —.
            self.app.sendEvent(host,app_module.QEvent(app_module.QEvent.WindowActivate))
            self.assertTrue(c.panel.isVisible())
            c.panel.hide()
            next(a for a in c.tray.contextMenu().actions() if a.text()=='打开面板').trigger()
            self.assertTrue(c.panel.isVisible())
        finally:
            self.app.aboutToQuit.disconnect(c.cleanup)
            c.heartbeat.stop(); c.autosave_timer.stop(); c.cleanup()
            for w in [*c.demo,c.panel,c.overlay,host]:
                w.closing=True; w.close(); w.deleteLater()
            c.tray.deleteLater(); self.app.processEvents()

    def test_tray_reapplies_qt_and_native_icons_after_show_and_recreation(self):
        from snowdesktop import icons
        applied=[]; original=SnowTrayIcon.setIcon
        def set_icon(tray,icon):
            applied.append(icon); original(tray,icon)
        with patch.object(icons,'sys',SimpleNamespace(platform='win32')), \
             patch.object(platform_windows,'set_tray_window_icons',return_value=True) as native, \
             patch.object(SnowTrayIcon,'setIcon',set_icon):
            tray=SnowTrayIcon(self.app)
            try:
                tray.show(); self.app.processEvents()
                self.assertGreaterEqual(len(applied),3)  # constructor, show, deferred
                self.assertTrue(all(not icon.isNull() for icon in applied))
                self.assertTrue(tray._refresh_timer.isActive())
                native.assert_called_with(ICON_PATH)
                native.reset_mock()
                tray._refresh_timer.timeout.emit()  # Re-discover a recreated HWND.
                native.assert_called_once_with(ICON_PATH)
                tray.hide(); self.assertFalse(tray._refresh_timer.isActive())
            finally:
                tray.hide(); tray.deleteLater(); self.app.processEvents()

    def test_windows_helpers_safely_skip_linux(self):
        if sys.platform=='win32': self.skipTest('Linux guard only')
        with patch.object(platform_windows.ctypes,'WinDLL',create=True) as loader:
            self.assertFalse(platform_windows.set_app_user_model_id())
            self.assertFalse(platform_windows.set_window_icon(123,ICON_PATH))
            self.assertFalse(platform_windows.set_tray_window_icons(ICON_PATH))
            self.assertFalse(platform_windows.set_taskbar_window(123))
            self.assertFalse(platform_windows.set_taskbar_properties(123))
            self.assertFalse(platform_windows.ensure_app_shortcut())
            self.assertFalse(platform_windows.remove_app_shortcuts())
            loader.assert_not_called()

    def test_property_store_layout_and_real_vtable_dispatch(self):
        p=platform_windows
        self.assertEqual(ctypes.sizeof(p.GUID),16)
        self.assertEqual(ctypes.sizeof(p.PROPERTYKEY),20)
        self.assertEqual(p.PROPERTYKEY.pid.offset,16)
        self.assertEqual(p.PROPVARIANT.value.offset,8)
        self.assertEqual(ctypes.sizeof(p.PROPVARIANT),24 if ctypes.sizeof(ctypes.c_void_p)==8 else 16)
        captured=[]
        @ctypes.CFUNCTYPE(ctypes.c_int32,ctypes.c_void_p,ctypes.POINTER(p.PROPERTYKEY),ctypes.POINTER(p.PROPVARIANT))
        def set_value(this,key,value):
            captured.append((key.contents.pid,value.contents.vt,value.contents.pwszVal)); return 0
        @ctypes.CFUNCTYPE(ctypes.c_int32,ctypes.c_void_p)
        def commit(this): captured.append('commit'); return 0
        vtable=(ctypes.c_void_p*8)()
        vtable[6]=ctypes.cast(set_value,ctypes.c_void_p)
        vtable[7]=ctypes.cast(commit,ctypes.c_void_p)
        interface=ctypes.c_void_p(ctypes.addressof(vtable))
        with patch.object(p.ctypes,'WINFUNCTYPE',ctypes.CFUNCTYPE,create=True):
            p._write_properties(ctypes.cast(ctypes.byref(interface),ctypes.c_void_p),{'ID':'SnowDesktop.App'})
        self.assertEqual(captured,[(5,31,'SnowDesktop.App'),'commit'])

    def test_taskbar_property_store_sets_relaunch_identity_and_commits(self):
        p=platform_windows; native=MockShell(); spec=p.app_launch_spec()
        with patch.object(p,'sys',SimpleNamespace(platform='win32')), \
             patch.object(p.ctypes,'WinDLL',side_effect=native.dll,create=True), \
             patch.object(p,'_com_call',side_effect=native.call):
            self.assertTrue(p.set_taskbar_properties(123))
        self.assertEqual(native.shell.SHGetPropertyStoreForWindow.call_args.args[0],123)
        iid=native.shell.SHGetPropertyStoreForWindow.call_args.args[1]._obj
        self.assertEqual(bytes(iid),bytes(p.GUID(p._IID_PROPERTY_STORE)))
        self.assertEqual(native.values,{5:'SnowDesktop.App',3:f'{ICON_PATH},0',
                                       2:spec['command'],4:'冬日桌面'})
        self.assertIn(str(spec['target']),native.values[2])
        self.assertIn(str(spec['launcher']),native.values[2])
        self.assertEqual([(ptr,index) for ptr,index,args in native.calls],[(102,6)]*4+[(102,7),(102,2)])
        native.ole.CoUninitialize.assert_called_once()

    def test_shortcut_refreshes_absolute_paths_properties_and_persists(self):
        p=platform_windows; native=MockShell()
        with tempfile.TemporaryDirectory(prefix='snow shortcut ') as folder, \
             patch.object(p,'sys',SimpleNamespace(platform='win32')), \
             patch.object(p.ctypes,'WinDLL',side_effect=native.dll,create=True), \
             patch.object(p,'_com_call',side_effect=native.call):
            for session,location in enumerate(('original','moved'),1):
                # Windows runners may expose TEMP using an 8.3 short path.
                root=Path(folder).resolve()/location; spec=p.app_launch_spec(root)
                for name in ('target','launcher','icon'):
                    spec[name].parent.mkdir(parents=True,exist_ok=True); spec[name].touch()
                native.calls.clear()
                self.assertTrue(p.ensure_app_shortcut(root))
                calls=native.calls
                self.assertEqual([(index,args) for ptr,index,args in calls if ptr==101 and index!=0 and index!=2],
                                 [(20,(str(spec['target']),)),(11,(f'"{spec["launcher"]}"',)),
                                  (9,(str(root),)),(17,(str(spec['icon']),0))])
                self.assertEqual(native.values,{5:'SnowDesktop.App',3:f'{spec["icon"]},0',
                                               2:spec['command'],4:'冬日桌面'})
                self.assertEqual(spec['command'],f'"{spec["target"]}" "{spec["launcher"]}"')
                self.assertIn((102,7,()),calls)
                self.assertEqual([call for call in calls if call[:2]==(103,6)],
                                 [(103,6,(str(path),True)) for path in (
                                     root/'冬日桌面.lnk',
                                     native.folders[p.FOLDERID_Desktop]/'冬日桌面.lnk',
                                     native.folders[p.FOLDERID_Programs]/'冬日桌面.lnk')])
                self.assertEqual([(ptr,index) for ptr,index,args in calls],
                                 [(101,20),(101,11),(101,9),(101,17),(101,0)]+
                                 [(102,6)]*4+[(102,7),(101,0)]+[(103,6)]*3+
                                 [(103,2),(102,2),(101,2)])
                self.assertEqual(native.ole.CoCreateInstance.call_count,session)
                self.assertEqual(native.ole.CoInitializeEx.call_count,session)
                self.assertEqual([(ptr,index) for ptr,index,args in calls[-3:]],[(103,2),(102,2),(101,2)])
                self.assertFalse(spec['shortcut'].exists())  # Save is mocked, never writes a real link.
        self.assertEqual(native.lookups,[(p.FOLDERID_Desktop,0,None),(p.FOLDERID_Programs,0,None)]*2)
        self.assertEqual(native.freed,[ctypes.addressof(buffer) for buffer in native.buffers])
        self.assertEqual(native.ole.CoTaskMemFree.call_count,4)
        self.assertEqual(native.shell.SHGetKnownFolderPath.restype,ctypes.c_int32)
        self.assertEqual(native.shell.SHGetKnownFolderPath.argtypes,
                         [ctypes.POINTER(p.GUID),p.wintypes.DWORD,p.wintypes.HANDLE,
                          ctypes.POINTER(ctypes.c_wchar_p)])
        self.assertEqual(native.ole.CoTaskMemFree.argtypes,[ctypes.c_void_p])
        self.assertIsNone(native.ole.CoTaskMemFree.restype)
        self.assertEqual(native.ole.CoCreateInstance.call_count,2)
        create_args=native.ole.CoCreateInstance.call_args.args
        self.assertEqual(bytes(create_args[0]._obj),bytes(p.GUID('00021401-0000-0000-C000-000000000046')))
        self.assertEqual(bytes(create_args[3]._obj),bytes(p.GUID('000214F9-0000-0000-C000-000000000046')))
        self.assertEqual(create_args[2],1)
        self.assertEqual(native.ole.CoUninitialize.call_count,2)

    def test_shortcut_optional_folder_failures_still_try_each_location_and_release(self):
        p=platform_windows
        for folder_ids in ((p.FOLDERID_Desktop,),(p.FOLDERID_Programs,),
                           (p.FOLDERID_Desktop,p.FOLDERID_Programs)):
            for failure in ('lookup','save'):
                with self.subTest(folders=folder_ids,failure=failure), \
                     tempfile.TemporaryDirectory() as folder:
                    native=MockShell(); root=Path(folder); spec=p.app_launch_spec(root)
                    for name in ('target','launcher','icon'):
                        spec[name].parent.mkdir(parents=True,exist_ok=True); spec[name].touch()
                    if failure=='lookup': native.folder_failures.update(folder_ids)
                    else: native.save_failures.update(str(native.folders[f]/'冬日桌面.lnk') for f in folder_ids)
                    with patch.dict(os.environ,{'APPDATA':''}), \
                         patch.object(p,'sys',SimpleNamespace(platform='win32')), \
                         patch.object(p.ctypes,'WinDLL',side_effect=native.dll,create=True), \
                         patch.object(p,'_com_call',side_effect=native.call):
                        self.assertTrue(p.ensure_app_shortcut(root))
                    paths=[spec['shortcut']]+[native.folders[f]/'冬日桌面.lnk'
                           for f in (p.FOLDERID_Desktop,p.FOLDERID_Programs)
                           if failure!='lookup' or f not in folder_ids]
                    self.assertEqual([call for call in native.calls if call[:2]==(103,6)],
                                     [(103,6,(str(path),True)) for path in paths])
                    self.assertEqual(native.lookups,[(p.FOLDERID_Desktop,0,None),(p.FOLDERID_Programs,0,None)])
                    self.assertEqual(len(native.buffers),2-len(folder_ids) if failure=='lookup' else 2)
                    self.assertEqual(native.freed,[ctypes.addressof(buffer) for buffer in native.buffers])
                    self.assertEqual(native.calls[-3:],[(103,2,()),(102,2,()),(101,2,())])
                    native.ole.CoCreateInstance.assert_called_once()
                    native.ole.CoUninitialize.assert_called_once()

    def test_project_shortcut_is_required_even_when_optional_folders_are_available(self):
        p=platform_windows; native=MockShell()
        with tempfile.TemporaryDirectory() as folder:
            spec=p.app_launch_spec(folder)
            for name in ('target','launcher','icon'):
                spec[name].parent.mkdir(parents=True,exist_ok=True); spec[name].touch()
            native.save_failures.add(str(spec['shortcut']))
            with patch.object(p,'sys',SimpleNamespace(platform='win32')), \
                 patch.object(p.ctypes,'WinDLL',side_effect=native.dll,create=True), \
                 patch.object(p,'_com_call',side_effect=native.call):
                self.assertFalse(p.ensure_app_shortcut(folder))
        self.assertEqual([call for call in native.calls if call[:2]==(103,6)],
                         [(103,6,(str(spec['shortcut']),True))])
        native.shell.SHGetKnownFolderPath.assert_not_called()
        self.assertEqual(native.calls[-3:],[(103,2,()),(102,2,()),(101,2,())])
        native.ole.CoUninitialize.assert_called_once()

    def test_shortcut_missing_any_dependency_skips_com(self):
        p=platform_windows
        for missing in ('target','launcher','icon'):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as folder:
                spec=p.app_launch_spec(folder)
                for name in ('target','launcher','icon'):
                    if name!=missing:
                        spec[name].parent.mkdir(parents=True,exist_ok=True); spec[name].touch()
                with patch.object(p,'sys',SimpleNamespace(platform='win32')), \
                     patch.object(p.ctypes,'WinDLL',create=True) as loader:
                    self.assertFalse(p.ensure_app_shortcut(folder))
                loader.assert_not_called()

    def test_shell_failures_release_interfaces_and_allow_launcher_fallback(self):
        p=platform_windows; native=MockShell()
        with patch.object(p,'sys',SimpleNamespace(platform='win32')), \
             patch.object(p.ctypes,'WinDLL',side_effect=native.dll,create=True), \
             patch.object(p,'_com_call',side_effect=native.call):
            native.shell.SHGetPropertyStoreForWindow.side_effect=None
            native.shell.SHGetPropertyStoreForWindow.return_value=-2147467259
            self.assertFalse(p.set_taskbar_properties(123))
            native.ole.CoUninitialize.assert_called_once()
            with tempfile.TemporaryDirectory() as folder:
                self.assertFalse(p.ensure_app_shortcut(folder))
            native.ole.CoCreateInstance.assert_not_called()
        native=MockShell()
        def fail_set_value(pointer,index,*args):
            if index==6: return -2147467259
            return native.call(pointer,index,*args)
        with patch.object(p,'sys',SimpleNamespace(platform='win32')), \
             patch.object(p.ctypes,'WinDLL',side_effect=native.dll,create=True), \
             patch.object(p,'_com_call',side_effect=fail_set_value):
            self.assertFalse(p.set_taskbar_properties(123))
        self.assertEqual(native.calls,[(102,2,())])
        native.ole.CoUninitialize.assert_called_once()

    def test_existing_com_apartment_is_used_without_uninitializing_it(self):
        p=platform_windows; native=MockShell()
        native.ole.CoInitializeEx.return_value=-2147417850
        with patch.object(p,'sys',SimpleNamespace(platform='win32')), \
             patch.object(p.ctypes,'WinDLL',side_effect=native.dll,create=True), \
             patch.object(p,'_com_call',side_effect=native.call):
            self.assertTrue(p.set_taskbar_properties(123))
        native.ole.CoUninitialize.assert_not_called()

    def test_taskbar_show_applies_property_store_alongside_appwindow(self):
        with patch.object(platform_windows,'set_taskbar_window') as style, \
             patch.object(platform_windows,'set_taskbar_properties') as properties:
            host=app_module.TaskbarHost()
            try:
                host.show(); self.app.processEvents()
                style.assert_called_with(int(host.winId()))
                properties.assert_called_with(int(host.winId()))
            finally:
                host.closing=True; host.close(); host.deleteLater(); self.app.processEvents()

    def test_project_launcher_sets_src_and_demo_without_pythonpath(self):
        root=ICON_PATH.parent.parent
        spec=importlib.util.spec_from_file_location('snow_launcher',root/'launch-snow-desktop.py')
        launcher=importlib.util.module_from_spec(spec)
        with patch.object(sys,'path',list(sys.path)):
            spec.loader.exec_module(launcher)
            self.assertEqual(sys.path[0],str(root/'src'))
        with patch.object(platform_windows,'ensure_app_shortcut',return_value=True) as ensure, \
             patch.object(app_module,'main') as app_main, \
             patch('snowdesktop.installer_ui.main') as installer_main, \
             patch.object(launcher.sys,'argv',['launcher','--ensure-shortcut']):
            self.assertEqual(launcher.main(),0); ensure.assert_called_once()
            app_main.assert_not_called(); installer_main.assert_not_called()
        with patch.object(platform_windows,'ensure_app_shortcut',return_value=False), \
             patch.object(app_module,'main') as app_main, \
             patch('snowdesktop.installer_ui.main') as installer_main, \
             patch.object(launcher.sys,'argv',['launcher','--ensure-shortcut']):
            self.assertEqual(launcher.main(),1)
            app_main.assert_not_called(); installer_main.assert_not_called()
        with patch.object(app_module,'main',return_value=7) as main, \
             patch.object(platform_windows,'ensure_app_shortcut',return_value=True) as ensure, \
             patch.object(launcher,'sys',SimpleNamespace(platform='win32',argv=['launcher','--empty'])):
            def start_app():
                ensure.assert_called_once_with()
                return 7
            main.side_effect=start_app
            self.assertEqual(launcher.main(),7)
            self.assertEqual(launcher.sys.argv,[str(root/'launch-snow-desktop.py'),'--demo-windows','--empty'])
            main.assert_called_once()

    def test_windows_install_batch_only_installs_and_preview_still_opens_project_link(self):
        root=ICON_PATH.parent.parent
        install=(root/'安装到桌面.bat').read_text(encoding='utf-8')
        preview=(root/'run-preview.bat').read_text(encoding='utf-8')
        command='start "" /wait ".venv\\Scripts\\pythonw.exe" "%~dp0launch-snow-desktop.py" --ensure-shortcut'
        uninstall=(root/'卸载快捷方式.bat').read_text(encoding='utf-8')
        for batch in (install,uninstall,preview):
            self.assertEqual(batch.splitlines()[:3],['@echo off','chcp 65001 >nul','cd /d "%~dp0"'])
            self.assertIn('if errorlevel 1 goto ',batch)
        self.assertIn(command,preview.splitlines())
        for batch,flag in ((install,'--install'),(uninstall,'--uninstall')):
            visible=f'start "" ".venv\\Scripts\\pythonw.exe" "%~dp0launch-snow-desktop.py" {flag}'
            self.assertEqual([line for line in batch.splitlines() if line.lower().startswith('start ')],[visible])
            self.assertNotIn('--ensure-shortcut',batch)
            self.assertNotIn('PYTHONPATH',batch)
            self.assertNotIn('.lnk',batch)
            self.assertNotIn('-m snowdesktop',batch)
            self.assertIn('pause',batch)
            self.assertIn('if not exist ".venv\\Scripts\\pythonw.exe" goto failed',batch)
        self.assertNotIn('.lnk',install.lower())
        self.assertNotIn('-m snowdesktop',install.lower())
        self.assertNotIn('PYTHONPATH',install)
        self.assertIn('exit /b 1',install)
        self.assertIn('start "" "%~dp0冬日桌面.lnk"',preview.splitlines())
        self.assertLess(preview.index(command),preview.index('start "" "%~dp0冬日桌面.lnk"'))
        self.assertIn('if not exist "%~dp0冬日桌面.lnk" goto fallback',preview)
        self.assertIn('set "PYTHONPATH=%~dp0src"',preview)
        self.assertIn('start "" ".venv\\Scripts\\pythonw.exe" -m snowdesktop --demo-windows',preview)

    def test_windows_taskbar_host_is_appwindow_without_toolwindow(self):
        native=Mock(); native.SetWindowPos.return_value=1
        suffix='PtrW' if ctypes.sizeof(ctypes.c_void_p)==8 else 'W'
        getter=getattr(native,'GetWindowLong'+suffix); getter.return_value=0x80080
        setter=getattr(native,'SetWindowLong'+suffix)
        with patch.object(platform_windows,'sys',SimpleNamespace(platform='win32')), \
             patch.object(platform_windows.ctypes,'WinDLL',return_value=native,create=True):
            self.assertTrue(platform_windows.set_taskbar_window(123))
        getter.assert_called_once_with(123,-20)
        setter.assert_called_once_with(123,-20,0xC0000)
        native.SetWindowPos.assert_called_once_with(123,None,0,0,0,0,0x37)

    def test_windows_app_identity_and_both_hwnd_icon_messages(self):
        native=Mock()
        native.SetCurrentProcessExplicitAppUserModelID.return_value=0
        native.GetSystemMetrics.side_effect=[16,32]
        native.LoadImageW.side_effect=[101,102]
        with patch.object(platform_windows,'sys',SimpleNamespace(platform='win32')), \
             patch.object(platform_windows.ctypes,'WinDLL',return_value=native,create=True), \
             patch.object(platform_windows,'_icon_handles',{}):
            self.assertEqual(platform_windows.APP_USER_MODEL_ID,'SnowDesktop.App')
            self.assertTrue(platform_windows.set_app_user_model_id())
            native.SetCurrentProcessExplicitAppUserModelID.assert_called_once_with('SnowDesktop.App')
            self.assertTrue(platform_windows.set_window_icon(123,ICON_PATH))
            self.assertEqual([call.args for call in native.LoadImageW.call_args_list],
                             [(None,str(ICON_PATH),1,16,16,0x10),(None,str(ICON_PATH),1,32,32,0x10)])
            self.assertEqual([call.args for call in native.SendMessageW.call_args_list],
                             [(123,0x80,0,101),(123,0x80,1,102)])
            setter=getattr(native,'SetClassLongPtrW' if ctypes.sizeof(ctypes.c_void_p)==8 else 'SetClassLongW')
            self.assertEqual([call.args for call in setter.call_args_list],[(123,-34,101),(123,-14,102)])

    def test_native_tray_discovery_only_changes_our_qt_owners(self):
        user=Mock(); kernel=Mock()
        kernel.GetCurrentProcessId.return_value=5; kernel.GetCurrentThreadId.return_value=9
        names={41:'QTrayIconMessageWindowClass',42:'OtherWindow',43:'QTrayIconMessageWindow',77:'QSystemTrayIconMessageWindow'}
        def owner(hwnd,result): result._obj.value=6 if hwnd==43 else 5
        def name(hwnd,result,length): result.value=names[hwnd]; return len(result.value)
        def enumerate_thread(thread,callback,data):
            self.assertEqual(thread,9)
            for hwnd in (41,42,43): callback(hwnd,data)
            return True
        user.GetWindowThreadProcessId.side_effect=owner
        user.GetClassNameW.side_effect=name
        user.EnumThreadWindows.side_effect=enumerate_thread
        user.FindWindowExW.side_effect=[None,77,None,None,None]
        with patch.object(platform_windows,'sys',SimpleNamespace(platform='win32')), \
             patch.object(platform_windows.ctypes,'WINFUNCTYPE',ctypes.CFUNCTYPE,create=True), \
             patch.object(platform_windows.ctypes,'WinDLL',side_effect=[user,kernel],create=True), \
             patch.object(platform_windows,'set_window_icon',return_value=True) as setter:
            self.assertTrue(platform_windows.set_tray_window_icons(ICON_PATH))
        self.assertEqual({call.args for call in setter.call_args_list},{(41,ICON_PATH),(77,ICON_PATH)})

    def test_startup_sets_app_identity_before_qapplication(self):
        events=[]; app=Mock(); app.exec.return_value=0
        args=SimpleNamespace()
        with patch.object(app_module,'sys',SimpleNamespace(platform='win32',argv=['snowdesktop'])), \
             patch.object(app_module.argparse.ArgumentParser,'parse_args',return_value=args), \
             patch.object(platform_windows,'set_app_user_model_id',side_effect=lambda:events.append('identity') or True), \
             patch.object(app_module,'QApplication',side_effect=lambda *a:events.append('qt') or app), \
             patch.object(app_module,'Controller'),patch.object(app_module,'QLockFile'), \
             patch.object(app_module.persistence,'DATA'):
            self.assertEqual(app_module.main(),0)
        self.assertEqual(events,['identity','qt'])
        self.assertFalse(app.setWindowIcon.call_args.args[0].isNull())

    def test_native_icon_is_reapplied_on_window_show_and_flag_changes(self):
        from snowdesktop import icons
        window=QWidget()
        try:
            with patch.object(icons,'sys',SimpleNamespace(platform='win32')), \
                 patch.object(platform_windows,'set_window_icon',return_value=True) as native:
                install_window_icon(window)
                self.assertFalse(window.windowIcon().isNull())
                window.show(); self.app.processEvents()
                self.assertIn((int(window.winId()),ICON_PATH),[call.args for call in native.call_args_list])
                native.reset_mock()
                window.setWindowFlag(Qt.FramelessWindowHint,True)
                window.show(); self.app.processEvents()
                self.assertIn((int(window.winId()),ICON_PATH),[call.args for call in native.call_args_list])
        finally:
            window.close(); window.deleteLater(); self.app.processEvents()

    def test_taskbar_native_icon_reapplied_on_minimize_restore_and_winid_change(self):
        from snowdesktop import icons
        with patch.object(icons,'sys',SimpleNamespace(platform='win32')), \
             patch.object(platform_windows,'set_window_icon',return_value=True) as native:
            host=app_module.TaskbarHost()
            try:
                for action in (host.show,host.showMinimized,host.showNormal,
                               lambda:self.app.sendEvent(host,app_module.QEvent(app_module.QEvent.WinIdChange))):
                    native.reset_mock(); action(); self.app.processEvents()
                    self.assertIn((int(host.winId()),ICON_PATH),[call.args for call in native.call_args_list])
                for size in (16,20,24,32,48):
                    self.assertEqual(host.windowIcon().pixmap(size,size).toImage(),snow_icon().pixmap(size,size).toImage())
            finally:
                host.closing=True; host.close(); host.deleteLater(); self.app.processEvents()


if __name__=='__main__': unittest.main()
