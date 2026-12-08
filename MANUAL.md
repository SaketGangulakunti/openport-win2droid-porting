# OpenPort — The Complete Manual

**Build Once. Play Anywhere.** · made by **Saket Gangulakunti** · v2.0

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
10. [The GUI](#10-the-gui)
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
| **Nuitka** | `NUITKA` marker | Honest guidance + rebuild steps | — |

If your app is none of those, OpenPort tells you **what the file is** (a .NET
app? a Go binary? a WebView2 helper DLL?) and what to do instead — never just
"input not supported".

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
| Gradle 8.7+ | building APKs | `choco install gradle` |
| PyQt6 | the GUI | `pip install PyQt6` |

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
openport analyze Conundrum.exe    score only, no project written
openport port Conundrum.exe       same as <app.exe>
openport port app.exe --build     also run the Gradle build → real APK
openport unity "Hollow Knight"    Unity flow (game folder or EXE)
openport electron MyApp           Electron flow (folder or EXE)
openport build <project-dir>      gradle-build a generated project
openport validate app.apk         deep APK validation (structure+signature)
openport keystore                 create a release keystore
openport doctor                   environment report
openport manual                   this manual, in your terminal
openport gui                      the desktop app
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
   - *console* → Chaquopy project with an on-device terminal
   - *Kivy* → Buildozer project
5. **Sign** — a fresh keystore with a random `secrets`-grade password
   (`keystore\keystore.properties` records it).
6. **Build** — with `--build`, Gradle streams its log live to your terminal.

> **Score 90+?** Port with confidence. Score 50-89? Read the findings table.
> Score <50 or blocked? The findings tell you exactly which library is the
> blocker and what to replace it with.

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
```

Honesty first: a **compiled** Unity game is native code + serialized assets;
nobody's tool can recompile it to Android. OpenPort does everything actually
possible:

1. **Workspace** — `asset-catalog.json` (every file, typed and sized),
   `StreamingAssets\` extracted, version + IL2CPP/Mono detected.
2. **Optional deep extraction** — `pip install unitypy` first and OpenPort
   also pulls out textures and text assets to `extracted\`.
3. **WebGL shortcut** — if the game folder contains a Unity WebGL build,
   OpenPort generates a real, buildable Android WebView APK project.
4. **PORTING_PLAN.md** — the exact Unity Editor steps (platform switch,
   IL2CPP, ARM64, ASTC, touch controls, assist modes for precision
   platformers).

With the original Unity project in hand, follow the plan → full game APK.

## 8. Building the APK

Three interchangeable routes, OpenPort tries them in order (also see
`openport build <project>`):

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

## 10. The GUI

```bat
openport gui
```

The same pipeline with a desktop face: drop zone, animated score gauge,
live stage log, findings list, projects history. The GUI and the CLI share
one engine — anything the CLI does, the GUI does.

## 11. The doctor

`openport doctor` prints a live table of your environment: Python version,
pefile/Pillow/rich/PyQt6, keytool/gradle/java/apksigner, `ANDROID_HOME`,
installed build-tools. Anything missing shows the exact one-line fix.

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
| Analysis OK, gauge crash on Windows (v1.1.0) | `QRectF` overload bug | Fixed in v2.0.0 — update |
| Gradle "Unresolved reference: util" (v1.0 projects) | Kotlin DSL `java.util` shadowing | Fixed in v2.0.0 generator — regenerate |
| `assembleDebug` fails on first run | SDK pieces missing | Open project in Android Studio once, retry |
| Chaquopy builds need network | pip wheels fetched at build time | Stay online for the first build |
| "No usable build backend" | no gradle/AS | Install Gradle 8.7+ and set ANDROID_HOME |
| Icon shows as generic | EXE had no icons | Drop a PNG into `res/mipmap-*` |
| WebView blank/white | JS-heavy app + file:// restrictions | Confirm `index.html` path in `assets/app` |
| Score 100 but app misbehaves | scoring models code, not UX | Always test on a real device |

## 13. How scoring works

- Start at the framework base score (webview 98, tkinter 90, console 85…).
- Every **warning** finding subtracts its penalty (e.g. `winpath` −4).
- Any **blocker** (DirectX, CUDA, Win32 service…) → score 0, port blocked
  with the exact symbol that blocked it.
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

*OpenPort is made by Saket Gangulakunti.* Version 2.0 manual.
