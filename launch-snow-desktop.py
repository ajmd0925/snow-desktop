"""Project-local pythonw entry point; .lnk launches need no PYTHONPATH."""
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'src'))


def main():
    from snowdesktop.platform_windows import ensure_app_shortcut
    if sys.argv[1:]==['--ensure-shortcut']:
        return 0 if ensure_app_shortcut() else 1
    if sys.argv[1:] in (['--install'],['--uninstall']):
        from snowdesktop.installer_ui import main as installer_main
        return installer_main(uninstall=sys.argv[1]=='--uninstall')
    if sys.platform=='win32': ensure_app_shortcut()
    from snowdesktop.app import main as app_main
    sys.argv=[str(ROOT/'launch-snow-desktop.py'),'--demo-windows',*sys.argv[1:]]
    return app_main()


if __name__=='__main__': raise SystemExit(main())
