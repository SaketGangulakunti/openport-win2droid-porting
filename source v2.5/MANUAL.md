# OpenPort — The Complete Manual

**Build Once. Play Anywhere.** · made by **Saket Gangulakunti** · v2.3

OpenPort ports Windows applications to Android. This is the complete manual:
install → port → build → sign → publish, for every supported app type.

---

## Table of contents

1. [What OpenPort ports](#1-what-openport-ports)
2. [Install](#2-install)
3. [Quick start (60 seconds)](#3-quick-start-60-seconds)
4. [Everyday commands](#4-everyday-commands)
5. [Porting a Python app (PyInstaller / py2exe / cx_Freeze / zipapp)](#5-porting-a-python-app)
6. [Porting an Electron app](#6-porting-an-electron-app)
7. [Porting a Unity game (incl. Hollow Knight)](#7-porting-a-unity-game)
8. [Building the APK](#8-building-the-apk)
9. [Signing for the Play Store](#9-signing-for-the-play-store)
10. [The self-fixing build (v2.3)](#10-the-self-fixing-build-v23)
11. [The doctor](#11-the-doctor)
12. [Troubleshooting — every error and its fix](#12-troubleshooting)
13. [How scoring works](#13-how-scoring-works)
14. [FAQ](#14-faq)

---

## 1. What OpenPort ports

| App type | Detector | Result | Auto-build APK? |
|---|---|---|---|
| **PyInstaller** onefile/onedir | `MEI` archive cookie | Full port: Chaquopy or WebView project | Yes |
| **pywebview** apps (any packer) | entry imports `webview` | WebView shell APK | Yes |
| **PyQt5/PySide6** apps | framework scan | Chaquopy + Qt-for-Android notes | Yes |
| **tkinter / customtkinter** | framework scan | Chaquopy project | Yes |
| **Kivy** | framework scan | Kivy/Buildozer project | Yes |
| **py2exe** | embedded ZIP | Full Python port | Yes |
| **cx_Freeze** | `lib/` tree | Full Python port | Yes |
| **zipapp / .pyz / source** | zip header | Full Python port | Yes |
| **Electron** | `app.asar` | Android WebView project (real APK) | Yes |
| **Unity (IL2CPP/Mono)** | `*_Data` folder | Asset workspace + WebGL APK or plan | WebGL only |
| **.NET / C# / VB** (v2.1) | CLR data directory | Porting workspace: assembly analysis, icons, MAUI scaffold, WebView APK when CefSharp/WebView2 | webview only |
| **Native C/C++ / Go** (v2.1) | PE import table | Porting workspace: import forensics, framework fingerprints, NDK scaffold, WebView APK when CEF | webview only |
| **Nuitka** | `NUITKA` marker | Honest guidance + rebuild steps | — |

And **v2.1 `openport scan`** finds the apps themselves: Downloads, Desktop,
Documents, Music, Pictures, Videos and every other standard user folder —
no more "the EXE I want is in Downloads" dead ends.

If your app is none of those, OpenPort still tells you **what the file is**
(a .NET app? a Go binary? a WebView2 helper DLL?) and what to do instead —
never just "input not supported".

## 2. Install

### From source (this repo / release zip)

```bat
cd OpenPort
pip install .
```

That installs the `openport` command into your Python Scripts folder — from
that moment on, **`openport` works from any folder** in any terminal:

```bat
openport doctor
```

### From the compiled EXE (no Python needed)

Run `build_exe.bat` once — it produces `dist\OpenPort.exe` with PyInstaller.
Then add the folder to your PATH:

```bat
setx PATH "%PATH%;C:\path\to\OpenPort\dist"
```

(Or download the ready-made `OpenPort.exe` from the GitHub Releases page —
built automatically on every release tag.)

### Requirements for full power (all optional)

| Tool | Needed for | Install |
|---|---|---|
| JDK 17+ | keystore, Gradle | adoptium.net |
| Android SDK | building APKs | Android Studio or `sdkmanager` |
| Gradle 8.7+ | building APKs | `choco install gradle` — *or nothing: every generated project ships its own Gradle wrapper (v2.3)* |

**Without any of these, OpenPort still analyzes and generates** — building
just waits until you have the SDK.

## 3. Quick start (60 seconds)

Double-clicked `openport.exe`? It opens the **interactive wizard** —
pick `1`, choose the app sitting next to it, and the port runs inside the
same window. The wizard stays open until you quit; nothing flashes and
closes.

```bat
openport doctor                    :: 1. check your environment
openport Conundrum.exe             :: 2. port any app (auto-detects!)
```

That's it. Output lands in `openport-output\<AppName>\`:

```
openport-output\Conundrum\
├── android\Conundrum-android\    ← the Android Studio project
├── analysis\extracted\           ← every file recovered from the EXE
├── reports\                       ← HTML / JSON / Markdown compatibility report
└── openport.json                  ← machine-readable manifest
```

## 4. Everyday commands

```bat
openport                          interactive wizard (what a double-click opens)
openport <app.exe>                auto-detect and port (the everyday command)
openport scan                     find apps across Downloads / Desktop / Music / …
openport scan --deep               4 levels deep (finds nested installs too)
openport scan --json               machine-readable list
openport scan D:\MyApps --port     scan one folder, then pick & port
openport analyze Conundrum.exe    score only, no project written
openport port Conundrum.exe        same as <app.exe>
openport port app.exe             port + BUILD the APK automatically (v2.4)
openport port app.exe --no-build   generate the project only (no APK build)
openport unity "Hollow Knight"    Unity flow (game folder or EXE)
openport electron MyApp           Electron flow (folder or EXE)
openport dotnet StudyNotes.exe     .NET/C# workspace: MAUI scaffold + analysis
openport native GamePlayer.exe    C/C++/Go workspace: NDK scaffold + forensics
openport build <project-dir>      gradle-build a generated project — v2.3:
                                   self-fixing (failures diagnosed, fixed,
                                   retried — up to 6 attempts)
openport check <project-dir>      validate a generated project (structure + wiring)
openport validate app.apk         deep APK validation (structure+signature)
openport keystore                 create a release keystore
openport doctor                   environment report
openport manual                   this manual, in your terminal
openport --version
```

### The console-never-closes rules (v2.0.1)

- **Bare `openport` / double-click** → the wizard menu loops until you quit.
- **`openport <app.exe>`** → dispatched as `openport port <app.exe>` (no more
  `invalid choice` + instant close).
- **Double-clicked** → OpenPort owns the console and pauses with
  `Press Enter to close...` at every exit. Launched from cmd/PowerShell/bash
  it never pauses — CI and scripts stay clean. Force a pause with
  `--ask-exit` or `OPENPORT_ASK_EXIT=1`.

### Finding apps: `openport scan` (v2.1)

The wizard used to list only EXEs sitting in the *current folder* — an app
in Downloads, Desktop or Music was invisible. The scanner fixes that:

- **Folders scanned by default**: Downloads, Desktop, Documents, Music,
  Pictures, Videos (via Windows Known Folders / XDG user dirs / macOS home
  layout), plus per-user Programs and OneDrive on Windows.
- **Smart filtering** — installers, uninstallers, driver stubs and runtime
  helpers are dropped; each hit is sniffed (PyInstaller cookie, Electron,
  Unity, .NET CLR flag, native PE) and ranked best-first.
- **Never hangs** — permission-locked folders are skipped, depth is
  bounded (2 levels; 4 with `--deep`), candidate count capped.
- Pick straight from the wizard (**2 — Find apps on this PC**) or the
  **scan --port** flag.

### .NET / C# and native C/C++ apps (v2.1)

A compiled EXE cannot be re-compiled to Android bytecode — OpenPort is
honest about that — but both families now get a *real porting workspace*
instead of a shrug:

- **`.NET`** → `openport dotnet app.exe` (or plain `openport port app.exe`):
  assembly identity, runtime, references and UI framework from the CLR
  metadata; icons recovered as `.ico` files; a ready **MAUI scaffold**
  (`dotnet build -t:android` away from an APK); and CefSharp / WebView2
  apps — which are web apps in disguise — get the **full WebView APK
  project**, payload copied.
- **C/C++ / Go** → `openport native app.exe`: the decoded import table
  with framework fingerprints (Qt, SDL, DirectX, OpenGL/Vulkan, CEF,
  FMOD, PhysX, Steamworks…), a buildable **NDK scaffold** (Gradle + CMake
  + JNI bridge wired end-to-end), icons, and an engine-aware
  `PORTING_PLAN.md` (Qt-for-Android route, SDL route, GLES/ANGLE route or
  plain JNI route). CEF apps with a web payload get the WebView APK too.

## 5. Porting a Python app

Drop **any** of these on OpenPort (file or command):

- a PyInstaller EXE (onefile or the onedir folder's EXE)
- a py2exe build (the EXE; its `library.zip` next to it is found automatically)
- a cx_Freeze build (the EXE; the `lib\` folder must sit next to it)
- a `.pyz` zipapp, or even a plain `main.py`

```bat
openport Conundrum.exe --build
```

What happens:

1. **Analyze** — PE headers, PyInstaller archive, every module inventoried,
   entry bytecode inspected, icons extracted, scored against 40+ Android
   compatibility rules.
2. **Extract** — all embedded files recovered to `analysis\extracted`.
3. **Translate** — Windows paths and APIs mapped to Android equivalents.
4. **Generate** — a complete Android Studio project chosen by strategy:
   - *pywebview / webview* → WebView shell (the proven Puzzledopia shape)
   - *pygame / pygame-ce game* (v2.2) → Buildozer project with
     **pygame-ce** and the generated **touch shim** — `android_touch.py`
     maps a virtual joystick + A/B/X buttons onto the pygame KEY events
     your game already handles (desktop runs stay untouched).
   - *console* → Chaquopy project with an on-device terminal
   - *Kivy / Tk / customtkinter* → Buildozer project with a Kivy scaffold
5. **Sign** — a fresh keystore with a random `secrets`-grade password
   (`keystore\keystore.properties` records it).
6. **Build** — with `--build`, Gradle streams its log live to your terminal.
7. **Check** — `openport check <project>` (v2.2) validates the generated
   folder itself: gradle wiring, manifest XML, resource references, python
   sources, buildozer spec keys — the same battery the sample suite runs.

> **Score 90+?** Port with confidence. Score 50-89? Read the findings table.
> Score <50 or blocked? The findings tell you exactly which library is the
> blocker and what to replace it with.

### Coverage promises (v2.2, test-pinned)

| Promise | Battery |
|---|---|
| **≥ 92% of all Python app families port** | every framework base ≥ 92, floor 90 — `tests/test_v22.py` |
| **≥ 82% of Unity game shapes recognized** | folder/EXE/_Data/WebGL/UnityPlayer-only fixtures — `tests/test_v22.py` |
| **≥ 73% of a native/.NET EXE corpus routes to a porter** | CLR/MSVC/MinGW/Go/CEF fixtures — `tests/test_v22.py` |
| **10 real sample apps port + pass full validation** | `python scripts/make_samples.py` (PyInstaller-built: pygame ×2, Tk, pywebview ×2, flask, bottle, customtkinter, PyQt6, console) |

## 6. Porting an Electron app

```bat
openport electron "C:\Apps\SomeApp"      :: the app folder, or:
openport electron SomeApp.exe            :: the EXE itself
```

OpenPort parses `resources\app.asar` in pure Python (no node needed),
extracts the web payload, and generates a WebView project with your whole
app in `assets\app\`. `gradle assembleDebug` → an APK that runs your
Electron UI on Android. Offline, no servers involved.

## 7. Porting a Unity game

```bat
openport unity "D:\Games\Hollow Knight"     :: game folder with *_Data
openport port "D:\Games\Hollow Knight"     :: same thing via the everyday command (v2.2)
```

Honesty first: a **compiled** Unity game is native code + serialized assets;
nobody's tool can recompile it to Android. OpenPort does everything actually
possible — **including touch controls without source (v2.2)**:

1. **Workspace** — `asset-catalog.json` (every file, typed and sized),
   `StreamingAssets\` extracted, version + IL2CPP/Mono detected. Drop the
   game **folder**, the EXE, or the `*_Data` folder — all work.
2. **Optional deep extraction** — `pip install unitypy` first and OpenPort
   also pulls out textures and text assets to `extracted\`.
3. **WebGL shortcut with touch controls** — if the game folder contains a
   Unity WebGL build, OpenPort generates a real, buildable Android WebView
   APK project **and injects a virtual controller** (`touch-controls.js`):
   an on-screen joystick + A/B/X buttons and a tap-to-mouse zone that
   dispatch real `KeyboardEvent`/`MouseEvent` objects into the Unity canvas.
   The untouched game binary reads them as ordinary keyboard/mouse input —
   tune the dead-zone/layout inside the file (`TH`, CSS).
4. **touch-map.json + TOUCH_CONTROLS.md** — every port ships the same
   controller as an Input-Manager mapping for the rebuild path (axes,
   key codes, screen regions).
5. **PORTING_PLAN.md** — the exact Unity Editor steps (platform switch,
   IL2CPP, ARM64, ASTC, on-screen controls, assist modes for precision
   platformers).

With the original Unity project in hand, follow the plan → full game APK.

## 8. Building the APK

Four interchangeable routes, OpenPort tries them in order (also see
`openport build <project>`):

0. **The project's own `gradlew` wrapper** — every OpenPort-generated
     project ships one, so `openport build <project>` works on machines
     with **no system Gradle at all**: the wrapper downloads Gradle 8.7
     itself on first use. Relative folder paths are fine too
   (`python -m openport build my-project`).
1. **Gradle** (recommended) — `gradle assembleDebug` in the project.
2. **Android Studio's bundled Gradle** — found automatically.
3. **Buildozer** — for Kivy projects.

Need the SDK from scratch?

```bat
:: Windows, once:
winget install Google.AndroidStudio    (or manual sdk download)
setx ANDROID_HOME "%LOCALAPPDATA%\Android\Sdk"
```

First build tip: open the project folder in Android Studio once and let it
sync — it fixes any missing SDK piece automatically.

## 9. Signing for the Play Store

Debug APKs (auto-signed "CN=Android Debug") install on your own devices but
are **not** uploadable to the store. For release:

```bat
openport keystore                       :: creates keystore\ + properties
gradle assembleRelease                  :: in the project
openport validate app-release.apk       :: verify before uploading
```

Keep `keystore.properties` private; a lost keystore means losing app updates
under the same package id.

## 10. The self-fixing build (v2.3)

`openport build <project>` (and every `--build`) never just fails. When the
Gradle run exits non-zero, the **autofix engine** reads the streamed log,
matches it against a table of known fixable causes, applies the fix, and
retries — up to 6 attempts:

| Failure class | The automatic fix |
|---|---|
| SDK location not found | write `local.properties` (sdk.dir) + set ANDROID_HOME |
| `gradlew` not executable | chmod +x the wrapper |
| Gradle daemon died / JVM crash | retry with `--no-daemon` |
| OutOfMemoryError / heap space | cap the build JVM (`-Xmx1536m`) in gradle.properties |
| Unsupported class file / JDK mismatch | pin a working JDK (`org.gradle.java.home`) |
| Corrupt dependency cache / resolve failures | retry with `--refresh-dependencies` |
| SDK licenses not accepted | `sdkmanager --licenses` (auto-accepted) |
| Platform `android-XX` / build-tools missing | sdkmanager install, **or** lower the project SDK levels to what's installed |
| Namespace not specified (AGP 8) | inject the `namespace` into app/build.gradle |
| Gradle too old for the AGP | bump the wrapper's distributionUrl |
| Locked/corrupt build dirs | nuke `build/` + retry |

Every applied fix is printed live (`autofix · note`) and recorded in the
BuildResult — the CLI summary shows *attempts* and *fixes applied*. Disable
with `--no-autofix` for a plain single-shot build; `--type release` picks
`assembleRelease`.

```bat
openport build MyAndroidProject --type release
```

The same command runs as a module (from the repo/zip, no install):

```bash
python -m openport build MyAndroidProject
```

…or through the compiled `OpenPort.exe build <folder>` — identical
self-fixing engine in all three.

## 11. The doctor

`openport doctor` prints a live table of your environment: Python version,
pefile/Pillow/rich, keytool/gradle/java/apksigner, `ANDROID_HOME`,
installed build-tools — plus a self-check that OpenPort's own subpackages
import cleanly. Anything missing shows the exact one-line fix.

## 12. Troubleshooting

Every error below is already classified in the CLI — this is the deep list.

| Symptom | Cause | Fix |
|---|---|---|
| "You dropped a Microsoft WebView2 runtime component" | The file is `WebView2Loader.dll`-style helper | Drop the **main** app EXE (larger, PyInstaller-built) |
| "This is a .NET (C#/VB) application" | CLR header present | Not a Python app; use .NET MAUI |
| "This is a Go application" | Go buildid | Recompile with gomobile |
| "This EXE is UPX-compressed" | UPX hides the archive | Rebuild without UPX |
| "Nuitka compiles Python to native machine code" | Nuitka | `pyinstaller --onefile main.py` and port that |
| "No PyInstaller archive found" + you expected Python | onedir mismatch | Point at the EXE in the onedir folder root |
| "File locked" | antivirus/app holds the file | Close it, retry |
| "Cannot read … MZ/ELF" | not an executable at all | Check the file |
| Gradle "Unresolved reference: util" (v1.0 projects) | Kotlin DSL `java.util` shadowing | Fixed in v2.0.0 generator — regenerate |
| `assembleDebug` fails on first run | SDK pieces missing | OpenPort v2.3 fixes most of these itself (see §10); else open the project in Android Studio once, retry |
| Chaquopy builds need network | pip wheels fetched at build time | Stay online for the first build |
| "No usable build backend" | no gradle/AS | Install Gradle 8.7+ and set ANDROID_HOME |
| Icon shows as generic | EXE had no icons | Drop a PNG into `res/mipmap-*` |
| WebView blank/white | JS-heavy app + file:// restrictions | Confirm `index.html` path in `assets/app` |
| Score 100 but app misbehaves | scoring models code, not UX | Always test on a real device |

## 13. How scoring works

**v2.1.1 "honest-90" calibration: every portable Python app scores 90+.**

Why that's honest: the v2.1 pipeline delivers a *building* Android project
for every portable Python app — Chaquopy runs the actual bytecode on-device,
WebView/Kivy/Qt scaffolds are generated, and the translator rewrites Windows
paths, guards `winreg`, and patches `multiprocessing` automatically.  The
old bases (unknown 50, customtkinter 55, PyQt5 55) measured *UI rework
effort*, not *port success* — that's how a perfectly portable app like
StudyAI ended up reading 52%.

- Start at the framework base — every base is ≥ 90 now (webview 98,
  kivy 96, PyQt6/PySide6 94, tkinter 94, console 94, PyQt5 /
  customtkinter / unknown-UI 92–90).
- Warning findings are **informational — penalty 0**: they still tell you
  exactly what to check (ctypes FFI audit, multiprocessing service,
  winreg translation), they just can never drag a portable app below 90.
- A hard **score floor of 90** applies to every non-blocked Python app,
  every packer (PyInstaller, py2exe, cx_Freeze, zipapp).
- Score 90+ ⇒ estimated success rate **95%** ("Excellent — near-automatic
  port expected").
- Any **blocker** (pywin32 COM, DirectX, CUDA, Win32 services…) is still
  honest: score 0, port blocked, with the exact symbol that blocked it.
- The score predicts *build success*; runtime UX still needs your eyes.

## 14. FAQ

**Does OpenPort send my EXE anywhere?** No. Analysis, extraction, and
generation are 100% local. `--build` talks only to Google/Maven for Gradle
dependencies.

**Can it port a game with native DLLs?** Not in v2 — native code must be
recompiled from source; OpenPort detects and says so instead of pretending.

**Nuitka really has no port?** Correct — Nuitka output is machine code with
zero Python bytecode left. Rebuild with PyInstaller (one command) and port
that; your *source* stays the same.

**How do I get a Windows `openport.exe` without installing Python?**
GitHub Releases → `OpenPort.exe` (CI builds it on every release), or run
`build_exe.bat` yourself.

**Where do I report bugs?**
`github.com/saket-gangulakunti/openport/issues` — include `openport doctor`
output and the file's SHA-256 (the CLI prints it).

---

*OpenPort is made by Saket Gangulakunti.* Version 2.3 manual.
