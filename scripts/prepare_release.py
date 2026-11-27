"""Build a clean, verified source archive using only an explicit allowlist."""
from __future__ import annotations

import hashlib
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.0.0"
FILES = (
    ".gitignore", ".gitattributes", ".github/workflows/checks.yml", "LICENSE", "CHANGELOG.md",
    "README.md", "README.en.md", "requirements.txt", "launch-snow-desktop.py",
    "run-preview.bat", "run-preview.sh", "安装到桌面.bat", "卸载快捷方式.bat",
    "docs/USAGE.md", "docs/USAGE.en.md", "docs/DEVELOPMENT.md",
    "scripts/prepare_release.py", "assets/ORIGINAL-ART.md", "assets/chevron.svg",
    "assets/snowflake.svg", "assets/snow-desktop.ico", "assets/generate_icon.py",
    "looks/金色冬夜.json", "looks/冰蓝小夜.json",
    "src/snowdesktop/__init__.py", "src/snowdesktop/__main__.py",
    "src/snowdesktop/app.py", "src/snowdesktop/decorations.py",
    "src/snowdesktop/icons.py", "src/snowdesktop/installer_ui.py",
    "src/snowdesktop/overlay.py", "src/snowdesktop/persistence.py",
    "src/snowdesktop/platform_linux_x11.py", "src/snowdesktop/platform_windows.py",
    "src/snowdesktop/snow.py", "src/snowdesktop/theme.py",
    "src/snowdesktop/ui_panel.py", "src/snowdesktop/window_tracker.py",
    "tests/test_icons.py", "tests/test_installer.py", "tests/test_overlay.py",
    "tests/test_physics.py", "tests/verify_ui.py",
)


def build() -> Path:
    payload = {}
    for name in sorted(FILES):
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or symlinked public file: {name}")
        if not path.resolve().is_relative_to(ROOT):
            raise ValueError(f"File outside project: {name}")
        payload[name] = path.read_bytes()
    checksums = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n"
        for name, data in payload.items()
    ).encode("utf-8")
    prefix = f"snow-desktop-{VERSION}"
    output = ROOT / "release"
    output.mkdir(exist_ok=True)
    archive = output / f"{prefix}-source.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, data in {**payload, "SHA256SUMS.txt": checksums}.items():
            entry = zipfile.ZipInfo(f"{prefix}/{name}", date_time=(2026, 11, 27, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.create_system = 3
            entry.external_attr = (0o100755 if name == "run-preview.sh" else 0o100644) << 16
            bundle.writestr(entry, data)
    with zipfile.ZipFile(archive) as bundle:
        expected = {f"{prefix}/{name}" for name in payload} | {f"{prefix}/SHA256SUMS.txt"}
        if set(bundle.namelist()) != expected or bundle.testzip() is not None:
            raise ValueError("Source archive inventory or CRC verification failed")
        for name, data in payload.items():
            if bundle.read(f"{prefix}/{name}") != data:
                raise ValueError(f"Source archive mismatch: {name}")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    print(f"Verified {len(payload)} public files: {archive}")
    print(f"SHA256 {digest}")
    return archive


if __name__ == "__main__":
    build()
