# OpenPort — Installation & Build

Made by **Saket Gangulakunti** · v2.3

## Requirements

- Python 3.10+ (3.12 recommended — matches most current PyInstaller bundles)
- pip

> v2.3 removed the optional PyQt6 desktop GUI — the CLI is the whole
> product, so the dependency list got shorter (pefile + Pillow + rich).

## Setup

```bash
cd OpenPort
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt                      # pefile + Pillow + rich
openport doctor                                      # verify the environment
openport Conundrum.exe                               # port your first app
```

## Install as a command (works from ANY folder)

```bash
pip install .            # CLI: analyze/port/scan/unity/electron/build/doctor/manual
openport --help
```

`pip install .` places `openport.exe` (Windows) / `openport` (Unix) into the
Python `Scripts` directory — normally already on PATH. If `openport` is still
not found after install:

```bat
setx PATH "%PATH%;%LOCALAPPDATA%\Programs\Python\Python312\Scripts"
```

The pip package ships the vendored **Gradle 8.7 wrapper** with it
(`openport/assets/gradle`), so every project it generates self-bootstraps
Gradle — no system Gradle install needed.

## The compiled executable (no Python needed)

```bat
build_exe.bat          :: → dist\OpenPort.exe  (self-fixing: deps auto-installed,
                                          ::     failed compile retried, exe smoke-tested)
```

- `OpenPort.exe analyze Conundrum.exe` — full CLI from any folder
- `OpenPort.exe build <project>` — the self-fixing Gradle build
- On Linux/macOS: `./build_exe.sh` → `dist/OpenPort`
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
openport build <project-dir>         # self-fixing: diagnoses failures, fixes,
                                     # retries (up to 6 attempts) — v2.3
# or plain (every project ships its own wrapper):
gradlew assembleDebug                 # Windows: gradlew.bat assembleDebug
```

The debug APK lands in `app/build/outputs/apk/debug/app-debug.apk` —
install it (`adb install app-debug.apk`) and run.

## Release signing

```bash
openport keystore                    # generates keystore + properties
gradlew assembleRelease
openport validate app-release.apk
```

See `docs/MANUAL.md` (or `openport manual`) for the full guide.
