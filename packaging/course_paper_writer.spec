# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for Course Paper Writer native desktop client."""

from __future__ import annotations

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
ASSETS = ROOT / "packaging" / "assets"

datas = [
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    (str(ROOT / "prompts"), "prompts"),
    (str(ROOT / "schemas"), "schemas"),
]
binaries = []
hiddenimports = [
    "course_paper_writer",
    "course_paper_writer.desktop",
    "course_paper_writer.cli_backend",
    "course_paper_writer.mcp_bridge",
    "course_paper_writer.server.api",
    "course_paper_writer.server.broker",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "matplotlib.backends.backend_agg",
    "docx",
    "pptx",
    "openpyxl",
    "fitz",
]

for pkg in ("webview", "certifi"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

if sys.platform == "win32":
    for pkg in ("pythonnet", "clr_loader"):
        try:
            d, b, h = collect_all(pkg)
            datas += d
            binaries += b
            hiddenimports += h
        except Exception:
            pass

datas += collect_data_files("matplotlib")
hiddenimports += collect_submodules("course_paper_writer")

icon_path = None
if sys.platform == "win32" and (ASSETS / "icon.ico").is_file():
    icon_path = str(ASSETS / "icon.ico")
elif sys.platform == "darwin" and (ASSETS / "icon.icns").is_file():
    icon_path = str(ASSETS / "icon.icns")
elif (ASSETS / "icon.png").is_file():
    icon_path = str(ASSETS / "icon.png")

a = Analysis(
    [str(ROOT / "packaging" / "desktop_entry.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "PyQt5", "PyQt6", "PySide2", "PySide6", "webview.platforms.android"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CoursePaperWriter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_path,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CoursePaperWriter",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="CoursePaperWriter.app",
        icon=icon_path,
        bundle_identifier="io.github.coursepaperwriter.desktop",
        info_plist={
            "CFBundleDisplayName": "Course Paper Writer",
            "CFBundleShortVersionString": "0.4.10",
            "NSHighResolutionCapable": True,
        },
    )
