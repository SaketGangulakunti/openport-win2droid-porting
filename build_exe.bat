@echo off
REM OpenPort v2.4 — self-fixing one-click Windows build. Made by Saket Gangulakunti.
REM Produces dist\OpenPort.exe: the full CLI (analyze / port / scan / unity /
REM electron / dotnet / native / build / doctor / manual) with pefile, Pillow
REM and rich bundled — no GUI (v2.3 removed it; the CLI is the product).
REM v2.4: the exe carries the official OpenPort logo as its icon
REM (openport/assets/logo/openport_logo.ico — rendered by the project).
REM Every step self-checks and repairs: missing dependencies are installed
REM automatically, a failed compile is retried once with a clean cache, and
REM the finished exe is smoke-tested before the script reports success.

setlocal
cd /d "%~dp0"

echo == OpenPort build environment check ==
python --version >nul 2>&1 || (
    echo Python 3.10+ is required — install it from https://python.org
    exit /b 1
)

echo == Step 1/4: dependencies — missing ones are installed automatically ==
python -m pip install -r requirements.txt pyinstaller || (
    echo pip failed once — retrying with an upgraded pip ...
    python -m pip install --upgrade pip >nul 2>&1
    python -m pip install -r requirements.txt pyinstaller || (
        echo Failed to install dependencies & exit /b 1
    )
)

echo == Step 2/4: compiling OpenPort.exe (CLI-only, self-fixing build) ==
python -m PyInstaller openport.spec --noconfirm --clean
if errorlevel 1 (
    echo First compile failed — retrying once with a clean cache ...
    if exist build rmdir /s /q build
    python -m PyInstaller openport.spec --noconfirm --clean || (
        echo Build failed & exit /b 1
    )
)
if not exist dist\OpenPort.exe (
    echo dist\OpenPort.exe was not produced & exit /b 1
)

echo == Step 3/4: smoke test — the exe must answer --version ==
dist\OpenPort.exe --version || (
    echo Smoke test failed & exit /b 1
)

echo == Step 4/4: doctor self-check inside the exe ==
dist\OpenPort.exe --no-banner doctor || (
    echo Doctor reports missing tools — the exe still works.
    echo Install a JDK + Android SDK to build APKs with it.
)

echo.
echo == Done — made by Saket Gangulakunti ==
echo    Run it:      dist\OpenPort.exe
echo    Port an app (v2.4 — the APK builds automatically):
echo                  dist\OpenPort.exe Conundrum.exe
echo    Generate only:
echo                  dist\OpenPort.exe port Conundrum.exe --no-build
echo    Build APK:  dist\OpenPort.exe build openport-output\myapp-android
echo    Doctor:     dist\OpenPort.exe doctor
echo    Any folder: setx PATH "%%PATH%%;%%CD%%\dist"
echo.
pause
