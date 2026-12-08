#!/usr/bin/env bash
# OpenPort v1.1 — Linux/macOS build script (produces the native binary; use
# build_exe.bat on Windows for OpenPort.exe).
set -euo pipefail
cd "$(dirname "$0")"

echo "== OpenPort build environment check =="
python3 --version

echo "== Installing dependencies =="
python3 -m pip install -r requirements.txt pyinstaller

echo "== Compiling OpenPort =="
python3 -m PyInstaller openport.spec --noconfirm --clean

echo "== Done: dist/OpenPort (native binary) =="
