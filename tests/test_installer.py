"""Shortcut details, safe removal, and visible single-instance management."""
import ctypes
import importlib.util
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel
from snowdesktop import installer_ui as ui, platform_windows as p
from test_icons import MockShell


class ShortcutDetailsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='冬日 installer ')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'project'; self.spec=p.app_launch_spec(self.root)
        for name in ('target','launcher','icon'):
            self.spec[name].parent.mkdir(parents=True,exist_ok=True); self.spec[name].touch()
        self.native=MockShell()
        self.native.folders={p.FOLDERID_Desktop:Path(self.temp.name)/'OneDrive - 冬日'/'桌面',
                             p.FOLDERID_Programs:Path(self.temp.name)/'开始菜单'/'程序'}
        for folder in self.native.folders.values(): folder.mkdir(parents=True)
        self.appdata=Path(self.temp.name)/'Roaming'
        self.fallback=self.appdata/'Microsoft'/'Windows'/'Start Menu'/'Programs'/'冬日桌面.lnk'
        for context in (patch.object(p,'sys',SimpleNamespace(platform='win32')),
                        patch.dict(os.environ,{'APPDATA':str(self.appdata)}),
                        patch.object(p.ctypes,'WinDLL',side_effect=self.native.dll,create=True),
                        patch.object(p,'_com_call',side_effect=self.native.call)):
            context.start(); self.addCleanup(context.stop)

    def saves(self):
        return [args for pointer,index,args in self.native.calls if (pointer,index)==(103,6)]

    def test_details_sizes_progress_and_idempotent_overwrite(self):
        original=self.native.call
        def writing(pointer,index,*args):
            result=original(pointer,index,*args)
            if pointer.value==103 and index==6:
                Path(args[-2]).write_bytes(b'link fixture'*100)
            return result
        with patch.object(p,'_com_call',side_effect=writing):
            for attempt in range(2):
                steps=[]
                result=p.ensure_app_shortcut(self.root,lambda step,result:steps.append(step))
                self.assertTrue(result)
                self.assertEqual(steps,['checking','checked','project_start','project',
                                        'desktop_start','desktop','programs_start','programs'])
                self.assertTrue(all(item.success for item in result.locations.values()))
                self.assertTrue(all(item.size==1200 for item in result.locations.values()))
        paths=[self.spec['shortcut'],*(folder/'冬日桌面.lnk' for folder in self.native.folders.values())]
        self.assertEqual(self.saves(),[(str(path),True) for path in paths]*2)
        self.assertEqual([item.path for item in result.locations.values()],paths)
        self.assertTrue(all(path.is_absolute() for path in paths))
        self.assertEqual(self.native.ole.CoCreateInstance.call_count,2)
        self.assertFalse(any('(2)' in str(path) for path in Path(self.temp.name).rglob('*')))

    def test_desktop_save_failure_is_reported_without_hiding_project_success(self):
        desktop=self.native.folders[p.FOLDERID_Desktop]/'冬日桌面.lnk'
        self.native.save_failures.add(str(desktop))
        result=p.ensure_app_shortcut(self.root)
        self.assertTrue(result)
        self.assertTrue(result.locations['project'].success)
        self.assertFalse(result.locations['desktop'].success)
        self.assertEqual(result.locations['desktop'].path,desktop)
        self.assertIn('HRESULT',result.locations['desktop'].error)
        self.assertTrue(result.locations['programs'].success)

    def test_programs_save_failure_and_project_failure_are_separate(self):
        self.native.save_failures.add(str(self.native.folders[p.FOLDERID_Programs]/'冬日桌面.lnk'))
        result=p.ensure_app_shortcut(self.root)
        self.assertTrue(result); self.assertFalse(result.locations['programs'].success)
        self.assertTrue(result.locations['programs'].error)
        self.native.save_failures.add(str(self.spec['shortcut']))
        result=p.ensure_app_shortcut(self.root)
        self.assertFalse(result); self.assertTrue(result.locations['project'].error)

    def test_programs_file_not_found_and_oserror_use_appdata_but_desktop_is_known_folder(self):
        for failure in ('hresult','exception'):
            with self.subTest(failure=failure):
                original=self.native.known_folder
                def lookup(guid,*args):
                    folder=str(__import__('uuid').UUID(bytes_le=ctypes.string_at(guid,16))).upper()
                    if folder==p.FOLDERID_Programs:
                        if failure=='exception': raise OSError('Programs unavailable')
                        return -2147024894
                    return original(guid,*args)
                self.native.shell.SHGetKnownFolderPath.side_effect=lookup
                result=p.ensure_app_shortcut(self.root)
                self.assertTrue(result); self.assertTrue(self.fallback.parent.is_dir())
                self.assertEqual(result.locations['programs'].path,self.fallback)
                self.assertTrue(result.locations['programs'].success)
                self.assertTrue(result.locations['programs'].fallback_reason)
                self.assertEqual(result.locations['desktop'].path,self.native.folders[p.FOLDERID_Desktop]/'冬日桌面.lnk')
                self.assertIn((str(self.fallback),True),self.saves())

    def test_failed_fallback_creation_records_attempted_path_and_keeps_desktop(self):
        self.native.folder_failures.add(p.FOLDERID_Programs)
        self.appdata.write_text('folder blocked by a file')
        result=p.ensure_app_shortcut(self.root)
        self.assertTrue(result)
        self.assertEqual(result.locations['programs'].path,self.fallback)
        self.assertTrue(result.locations['programs'].error)
        self.assertFalse(result.locations['programs'].success)
        self.assertTrue(result.locations['desktop'].success)

    def test_remove_only_fixed_links_preserves_project_environment_and_data(self):
        for fallback in (False,True):
            with self.subTest(fallback=fallback):
                self.native.folder_failures={p.FOLDERID_Programs} if fallback else set()
                programs=self.fallback if fallback else self.native.folders[p.FOLDERID_Programs]/'冬日桌面.lnk'
                links=[self.spec['shortcut'],self.native.folders[p.FOLDERID_Desktop]/'冬日桌面.lnk',programs]
                keep=[self.root/'other.lnk',self.root/'data'/'layout.json',self.spec['target'],self.spec['launcher'],self.spec['icon']]
                for path in links+keep:
                    path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(b'keep contents')
                result=p.remove_app_shortcuts(self.root)
                self.assertTrue(result)
                self.assertTrue(all(item.state=='removed' for item in result.locations.values()))
                self.assertEqual([item.path for item in result.locations.values()],links)
                self.assertTrue(all(not path.exists() for path in links))
                self.assertTrue(all(path.read_bytes()==b'keep contents' for path in keep))
                result=p.remove_app_shortcuts(self.root)
                self.assertTrue(result)
                self.assertTrue(all(item.state=='missing' for item in result.locations.values()))
        self.native.ole.CoCreateInstance.assert_not_called()

    def test_remove_permission_and_folder_errors_do_not_stop_other_locations(self):
        self.native.folder_failures.add(p.FOLDERID_Desktop)
        original=Path.unlink
        def unlink(path,*args,**kwargs):
            if path==self.spec['shortcut']: raise PermissionError('denied')
            return original(path,*args,**kwargs)
        with patch.object(Path,'unlink',unlink): result=p.remove_app_shortcuts(self.root)
        self.assertFalse(result)
        self.assertIn('denied',result.locations['project'].error)
        self.assertTrue(result.locations['desktop'].error)
        self.assertTrue(result.locations['programs'].success)


class InstallerWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def tearDown(self):
        if ui._window:
            self.wait_done(ui._window); ui._window.close()
        self.app.processEvents()

    def wait_done(self,window):
        deadline=time.monotonic()+5
        while (window.worker is not None or not window.finish_button.isEnabled()) and time.monotonic()<deadline:
            QTest.qWait(10)
        self.assertIsNone(window.worker)
        self.assertTrue(window.finish_button.isEnabled())

    def fixture_install(self,root,progress):
        result=p.ShortcutResult()
        progress('checking',result); progress('checked',result)
        for name in ui.NAMES:
            item=result.locations[name]; item.path=self.root/name/'冬日桌面.lnk'
            progress(name+'_start',result)
            item.success=True; item.state='written'; item.size=1536
            progress(name,result)
        return result

    def test_progress_honesty_success_stays_open_and_second_open_focuses_same_window(self):
        observed=[]
        real_progress=ui.InstallerWindow.on_progress
        def observe(window,step,result):
            real_progress(window,step,result)
            observed.append((step,window.status.text(),window.progress.value()))
        with patch.object(ui,'ensure_app_shortcut',side_effect=self.fixture_install) as install, \
             patch.object(ui.InstallerWindow,'on_progress',observe):
            window=ui.open_installer(self.root)
            self.assertEqual(window.status.text(),'正在检查')
            self.assertEqual(window.windowTitle(),'冬日桌面 · 安装快捷方式')
            self.assertEqual(window.honesty.text(),ui.HONESTY)
            self.assertIn(ui.UNINSTALL_COPY,[label.text() for label in window.findChildren(QLabel)])
            with patch.object(window,'focus_window') as focus:
                self.assertIs(ui.open_installer(self.root),window); focus.assert_called_once()
            self.wait_done(window)
            install.assert_called_once()
        self.assertIn(('project_start','正在创建快捷方式',1),observed)
        self.assertEqual([value for step,status,value in observed if step in ('checked','project','desktop','programs')],[1,2,3,4])
        self.assertEqual(window.status.text(),'完成'); self.assertEqual(window.progress.value(),5)
        self.assertEqual(window.finish_button.text(),'完成')
        self.assertEqual(window.uninstall_button.text(),'卸载快捷方式')
        for label in window.paths.values(): self.assertIn('1536 字节（1.50 KB）',label.text())
        QTest.qWait(50); self.assertTrue(window.isVisible())
        QTest.mouseClick(window.finish_button,Qt.LeftButton)
        self.assertIsNone(ui._window)

    def test_partial_desktop_failure_is_visible_and_linux_failure_does_not_load_com(self):
        def partial(root,progress):
            result=self.fixture_install(root,progress)
            result.locations['desktop'].success=False
            result.locations['desktop'].state='failed'
            result.locations['desktop'].error='Desktop access denied'
            return result
        with patch.object(ui,'ensure_app_shortcut',side_effect=partial):
            window=ui.open_installer(self.root); self.wait_done(window)
        self.assertEqual(window.status.text(),'失败')
        self.assertIn('桌面快捷方式失败',window.summary.text())
        self.assertIn('Desktop access denied',window.paths['desktop'].text())
        self.assertTrue(window.isVisible()); self.assertEqual(window.finish_button.text(),'关闭')
        window.close(); self.app.processEvents()
        with patch.object(p,'sys',SimpleNamespace(platform='linux')), \
             patch.object(p.ctypes,'WinDLL',create=True) as loader:
            window=ui.open_installer(self.root); self.wait_done(window)
            self.assertIn('仅 Windows',window.summary.text())
            loader.assert_not_called()
            self.assertTrue(window.isVisible())

    def test_uninstall_requires_button_and_stays_visible_after_removal(self):
        def remove(root,progress):
            result=self.fixture_install(root,progress); result.operation='uninstall'
            for item in result.locations.values(): item.state='removed'; item.size=None
            return result
        with patch.object(ui,'remove_app_shortcuts',side_effect=remove) as uninstall, \
             patch.object(ui,'ensure_app_shortcut') as install:
            window=ui.open_installer(self.root,uninstall=True)
            self.app.processEvents(); uninstall.assert_not_called(); install.assert_not_called()
            self.assertTrue(window.finish_button.isEnabled())
            QTest.mouseClick(window.uninstall_button,Qt.LeftButton)
            self.wait_done(window); uninstall.assert_called_once()
            self.assertEqual(window.status.text(),'完成'); self.assertTrue(window.isVisible())
            self.assertIn('项目和布置数据仍保留',window.summary.text())

    def test_remote_process_requests_focus_without_starting_second_install(self):
        with patch.object(ui,'ensure_app_shortcut',side_effect=self.fixture_install) as install:
            window=ui.open_installer(self.root); self.wait_done(window)
            script='''
import sys
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from snowdesktop import installer_ui as ui
app=QApplication([])
with patch.object(ui,'InstallerWindow',side_effect=AssertionError('second window')):
    assert ui.open_installer(sys.argv[1]) is None
'''
            with patch.object(window,'focus_window') as focus:
                child=subprocess.run([sys.executable,'-c',script,str(self.root)],capture_output=True,text=True,timeout=10)
                self.assertEqual(child.returncode,0,child.stderr)
                QTest.qWait(250); focus.assert_called_once()
            install.assert_called_once()
            window.close(); self.app.processEvents()
            reopened=ui.open_installer(self.root,uninstall=True)
            self.assertIsNotNone(reopened)  # Lock and notification released on close.

    def test_windows_focus_grants_foreground_permission_to_lock_owner(self):
        lock=Mock(); lock.getLockInfo.return_value=(123,'host','pythonw')
        native=Mock()
        with patch.object(ui,'sys',SimpleNamespace(platform='win32')), \
             patch.object(ui.ctypes,'WinDLL',return_value=native,create=True):
            ui._allow_owner_foreground(lock)
        native.AllowSetForegroundWindow.assert_called_once_with(123)
        with patch.object(ui,'sys',SimpleNamespace(platform='linux')), \
             patch.object(ui.ctypes,'WinDLL',create=True) as loader:
            ui._allow_owner_foreground(lock); loader.assert_not_called()

    def test_close_before_queued_start_cancels_install(self):
        with patch.object(ui,'ensure_app_shortcut') as install:
            window=ui.open_installer(self.root)
            window.close(); self.app.processEvents()
            install.assert_not_called()
            self.assertIsNone(ui._window)

    def test_explicit_app_quit_waits_for_active_worker(self):
        script="""
import time
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from snowdesktop import installer_ui as ui, platform_windows as p
app=QApplication([])
finished=[]
def delayed(*args,**kwargs):
    time.sleep(.15)
    finished.append('done')
    return p.ShortcutResult(error='Windows-only test')
with patch.object(ui,'ensure_app_shortcut',side_effect=delayed):
    window=ui.open_installer(__import__('sys').argv[1])
    QTimer.singleShot(30,app.quit)
    assert app.exec()==0
    assert finished==['done']
"""
        child=subprocess.run([sys.executable,'-c',script,str(self.root)],capture_output=True,text=True,timeout=10)
        self.assertEqual(child.returncode,0,child.stderr)
        self.assertNotIn('Destroyed while thread',child.stderr)

    def test_launcher_install_and_uninstall_never_start_overlay_or_silent_ensure(self):
        spec=importlib.util.spec_from_file_location('installer_launcher',Path(__file__).resolve().parents[1]/'launch-snow-desktop.py')
        launcher=importlib.util.module_from_spec(spec); spec.loader.exec_module(launcher)
        for flag in ('--install','--uninstall'):
            with patch.object(launcher.sys,'argv',['launcher',flag]), \
                 patch.object(ui,'main',return_value=0) as main, \
                 patch.object(p,'ensure_app_shortcut') as ensure, \
                 patch('snowdesktop.app.main') as overlay:
                self.assertEqual(launcher.main(),0)
                main.assert_called_once_with(uninstall=flag=='--uninstall')
                ensure.assert_not_called(); overlay.assert_not_called()


if __name__=='__main__': unittest.main()
