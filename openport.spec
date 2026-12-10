# -*- mode: python ; coding: utf-8 -*-
# OpenPort v2.4 PyInstaller spec — CLI-only console executable (no GUI).
# Bundles EVERY optional analysis dependency so the compiled OpenPort.exe
# never hits "No module named pefile/PIL/rich" (the v1.0 bug that made real
# PyInstaller apps look 'unsupported'), plus the vendored Gradle wrapper
# assets and the native engine templates (GB core / HUD / console), so
# generated projects self-bootstraps Gradle even from the exe.
# Build:  pyinstaller openport.spec      (or build_exe.bat on Windows)
# Result: dist/OpenPort(.exe) — the full command-line `openport`, with the
# official OpenPort logo as the executable icon (openport/assets/logo).

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, collect_data_files

ROOT = Path(SPECPATH).resolve() if "SPECPATH" in dir() else Path(".").resolve()

LOGO = ROOT / "openport" / "assets" / "logo" / "openport_logo.ico"

hiddenimports = [
    "pefile",                       # PE parsing (mandatory for icons/metadata)
    "PIL", "PIL.Image", "PIL.ImageFile",
    *collect_submodules("PIL"),     # icon encode/decode
    "rich",                         # elegant CLI
    "rich.markdown", "rich.table", "rich.panel", "rich.progress", "rich.text",
    "openport.core.build.toolchain",
    "openport.core.build.keystore",
    "openport.core.build.stream",
    "openport.core.build.apk",
    "openport.core.build.backends",
    "openport.core.build.manager",
    "openport.core.build.autofix",  # v2.3: the self-fixing build engine
    "openport.core.recognition",
    "openport.core.packagers",
    "openport.core.porters.electron",
    "openport.core.porters.unity",
    "openport.core.porters.dotnet",
    "openport.core.porters.native",
    "openport.core.porters.templates",
]

datas = [
    (str(ROOT / "docs" / "MANUAL.md"), "docs"),   # `openport manual` inside the exe
    *collect_data_files("openport", include_py_files=False,
                        excludes=["**/__pycache__/*"]),
]
# v2.4: the native engine templates (C++ cores + Kotlin activities) are data
# files too — collect_data_files already carries them, but they are load-
# bearing (the native porter copies them into every generated project), so
# list them explicitly to fail loudly if they go missing.
for engine in ("gb", "hud", "console"):
    for cpp in (ROOT / "openport" / "assets" / "native" / engine / "cpp").glob("*.cpp"):
        datas.append((str(cpp), f"openport/assets/native/{engine}/cpp"))
    kt = ROOT / "openport" / "assets" / "native" / engine / "MainActivity.kt"
    datas.append((str(kt), f"openport/assets/native/{engine}"))

# v2.5: the shared release keystore and the one-command build scripts are
# load-bearing too (deployed into every generated project) — bundle them
# explicitly so a missing file fails loudly instead of silently.
for extra in (("keystore", "openport-release.keystore"),
              ("build-scripts", "build.sh"),
              ("build-scripts", "build.bat")):
    p = ROOT / "openport" / "assets" / extra[0] / extra[1]
    if p.is_file():
        datas.append((str(p), f"openport/assets/{extra[0]}"))

a = Analysis(
    ["openport.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "PyQt6", "PyQt5", "PySide2", "PySide6"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="OpenPort",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                        # UPX would defeat our own archive detection
    console=True,                     # v2.3: CLI-first, GUI removed
    icon=str(LOGO) if LOGO.exists() else None,   # v2.4: the official logo
)
