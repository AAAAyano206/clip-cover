# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成单文件 ClipCover.exe（内置 ffmpeg）。

用法：
    pyinstaller packaging/clip-cover.spec --noconfirm
"""

import os
import sys

from PyInstaller.utils.hooks import collect_data_files

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(SPEC)))

try:
    import tomllib

    with open(os.path.join(ROOT, "pyproject.toml"), "rb") as fh:
        VERSION = tomllib.load(fh)["project"]["version"]
except Exception:  # noqa: BLE001
    VERSION = "0.0.0"

# 显式收集 imageio-ffmpeg 自带的 ffmpeg 二进制，确保 find_ffmpeg() 在
# 打包后也能找到它（官方 hook 也会做一次，这里是双保险）。
datas = collect_data_files("imageio_ffmpeg")

a = Analysis(
    [os.path.join(ROOT, "packaging", "entry.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=["clip_cover.gui"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["numpy", "pytest"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ClipCover",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=bool(os.environ.get("CLIP_COVER_CONSOLE")),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=(
        os.path.join(ROOT, "packaging", "icon.ico")
        if sys.platform == "win32"
        else None
    ),
)

if sys.platform == "darwin":
    app = BUNDLE(
        exe,
        name="ClipCover.app",
        icon=(
            os.path.join(ROOT, "packaging", "icon.icns")
            if os.path.exists(os.path.join(ROOT, "packaging", "icon.icns"))
            else None
        ),
        bundle_identifier="io.github.ayano206.clipcover",
        info_plist={
            "NSHighResolutionCapable": True,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
        },
    )
