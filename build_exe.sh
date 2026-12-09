#!/usr/bin/env bash
# OpenPort v2.3 — self-fixing build script (produces the native binary; use
# build_exe.bat on Windows for OpenPort.exe). Made by Saket Gangulakunti.
# Every step self-checks and repairs: missing dependencies are installed
# automatically, a failed compile is retried once with a clean cache, and
# the finished binary is smoke-tested before the script reports success.
set -euo pipefail
cd "$(dirname "$0")"

echo "== OpenPort build environment check =="
python3 --version || { echo "Python 3.10+ is required"; exit 1; }

echo "== Step 1/3: dependencies — missing ones are installed automatically =="
if ! python3 -m pip install -r requirements.txt pyinstaller; then
    echo "pip failed once — retrying with an upgraded pip ..."
    python3 -m pip install --upgrade pip
    python3 -m pip install -r requirements.txt pyinstaller
fi

echo "== Step 2/3: compiling OpenPort (CLI-only, self-fixing build) =="
if ! python3 -m PyInstaller openport.spec --noconfirm --clean; then
    echo "First compile failed — retrying once with a clean cache ..."
    rm -rf build
    python3 -m PyInstaller openport.spec --noconfirm --clean
fi
[ -f dist/OpenPort ] || { echo "dist/OpenPort was not produced"; exit 1; }

echo "== Step 3/3: smoke test — the binary must answer --version =="
./dist/OpenPort --version

echo "== Done: dist/OpenPort (native binary) — made by Saket Gangulakunti =="
echo "   Run it:      ./dist/OpenPort"
echo "   Port an app: ./dist/OpenPort Conundrum.exe"
echo "   Build APK:   ./dist/OpenPort build openport-output/myapp-android"
