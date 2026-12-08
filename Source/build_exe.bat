@echo off
REM OpenPort 2.0 — one-click Windows build script. Made by Saket Gangulakunti.
REM Produces dist\OpenPort.exe: the full CLI (analyze/port/unity/electron/
REM doctor/manual) plus the GUI — pefile, Pillow and rich bundled, so the
REM analyzer never reports "No module named ..." (the v1.0 regression).

setlocal
cd /d "%~dp0"

echo == OpenPort build environment check ==
python --version || (echo Python 3.10+ is required & exit /b 1)

echo == Installing dependencies (pefile + Pillow + rich are mandatory for analysis) ==
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt pyinstaller PyQt6 || (
    echo Failed to install dependencies & exit /b 1)

echo == Compiling OpenPort.exe (CLI-first console build) ==
python -m PyInstaller openport.spec --noconfirm --clean || (
    echo Build failed & exit /b 1)

echo.
echo == Done — made by Saket Gangulakunti ==
echo    Run it:      dist\OpenPort.exe
echo    CLI:         dist\OpenPort.exe doctor
echo    Port an app: dist\OpenPort.exe Conundrum.exe
echo    GUI:         dist\OpenPort.exe gui
echo    Any folder:  setx PATH "%%PATH%%;%%CD%%\dist"
echo.
pause
