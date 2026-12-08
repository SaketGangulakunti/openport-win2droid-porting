# OpenPort — Installation & Build

Made by **Saket Gangulakunti** · v2.0

## Requirements

- Python 3.10+ (3.12 recommended — matches most current PyInstaller bundles)
- pip

## Setup

```bash
cd OpenPort
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt                      # pefile + Pillow + rich
pip install PyQt6                                    # GUI (optional)
openport doctor                                      # verify the environment
openport Conundrum.exe                               # port your first app
```

## Install as a command (works from ANY folder)

```bash
pip install .            # CLI: analyze/port/unity/electron/doctor/manual
pip install .[gui]       # + the desktop GUI
openport --help
```

`pip install .` places `openport.exe` (Windows) / `openport` (Unix) into the
Python `Scripts` directory — normally already on PATH. If `openport` is still
not found after install:

```bat
setx PATH "%PATH%;%LOCALAPPDATA%\Programs\Python\Python312\Scripts"
```

## The compiled executable (no Python needed)

```bat
build_exe.bat          :: → dist\OpenPort.exe  (console CLI + GUI on demand)
```

- `OpenPort.exe analyze Conundrum.exe` — full CLI from any folder
- `OpenPort.exe gui` — the desktop app
- Or grab the CI-built binary from **GitHub Releases** (built automatically
  on every release tag for Windows, Linux, and macOS).

To make the EXE callable as `openport` from anywhere:

```bat
setx PATH "%PATH%;C:\path\to\OpenPort\dist"
```

## Building an APK from a generated project

Generated projects target **Gradle 8.7+, AGP 8.5, JDK 17, compileSdk 35, minSdk 24**.

1. Install [Android Studio](https://developer.android.com/studio) (Ladybug or newer), or
   standalone [command-line tools](https://developer.android.com/studio#command-line-tools-only).
2. Set `ANDROID_HOME` (Android Studio usually does this for you).
3. Build:

```bash
openport build <project-dir>         # wraps Gradle with live logs
# or plain:
gradle assembleDebug                 # in the project folder
```

The debug APK lands in `app/build/outputs/apk/debug/app-debug.apk` —
install it (`adb install app-debug.apk`) and run.

## Release signing

```bash
openport keystore                    # generates keystore + properties
gradle assembleRelease
openport validate app-release.apk
```

See `docs/MANUAL.md` (or `openport manual`) for the full guide.
