<div align="center">

# OpenPort

**Build Once. Play Anywhere.**

**Windows apps → Android. Automatically.**

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)]()
[![License MIT](https://img.shields.io/badge/license-MIT-green)]()
[![Made by Saket Gangulakunti](https://img.shields.io/badge/made%20by-Saket%20Gangulakunti-2563eb)]()

*PyInstaller · py2exe · cx_Freeze · zipapp · Electron · Unity — one command.*

</div>

---

OpenPort ports Windows applications to Android — analyze → extract →
translate → generate → build — and produces a complete, buildable Android
Studio project (plus a real APK when you have the SDK). Works fully
offline, from any folder, as a CLI — and **builds itself**: when a Gradle
build fails, OpenPort diagnoses the failure, fixes it (SDK paths, JDK,
JVM memory, licenses, missing platforms, stale caches…) and retries
automatically, up to 6 attempts.

Made by **Saket Gangulakunti**.

## The 60-second tour

![analyze](docs/screenshots/02-analyze.png)

```bat
openport doctor                    :: check your environment
openport build C:\path\folder     :: port EVERY exe in the folder (v2.5)
openport port Conundrum.exe        :: direct command — same as build
```

Every command also works as a module — same binary, no install needed:

```bash
python -m openport build <folder>  # relative paths fine; wrapper-only machines fine
```

### v2.5 — users only ever type "build"

Every generated project now ships **`build.sh` / `build.bat`**: they check
JDK 17+, find (or auto-download) the Android SDK, write `local.properties`,
accept licenses, install platform 35 if needed, build debug **and**
release, and copy the APKs to `dist/` — self-healing every step. The shared
release keystore ships inside OpenPort, so release APKs are **signed with
zero user setup**. Native WebView2 shell apps port to a full WebView APK
with the URL recovered straight from the binary.

```
╭─ Analysis ────────────────────────────────────╮
│ Application   Conundrum                        │
│ Framework     WEBVIEW                          │
│ Modules       473                              │
│ Android compatibility score : 98%             │
│ Estimated success rate     : ~95%              │
╰───────────────────────────────────────────────╯
✓ Android project generated → openport-output/Conundrum/
✓ APK built → app-debug.apk (5.8 MB, signed)
```

## What OpenPort ports

| App type | Result | Auto-build APK? |
|---|---|---|
| **PyInstaller** onefile/onedir | full port (Chaquopy / WebView) — **the APK builds automatically** | Yes |
| **pygame / pygame-ce games** (v2.2) | buildozer project + pygame-ce + **touch shim** (virtual joystick → KEY events) | Yes |
| **pywebview** apps (any packer) | WebView shell APK | Yes |
| **PyQt5 / PySide6 / tkinter / CustomTkinter / Kivy** | matched Android project — Tk families route to the always-buildable Gradle/Chaquopy project with a Kivy UI scaffold inside | Yes |
| **py2exe · cx_Freeze · zipapp** | full Python port | Yes |
| **Electron** (`app.asar`) | Android WebView project, whole UI in assets | Yes |
| **Unity** (IL2CPP/Mono, folder or EXE — v2.2) | asset workspace + WebGL APK with **injected virtual controller** (joystick + A/B/X buttons → Keyboard/Mouse events, no source needed) + touch-map.json | WebGL only |
| **.NET / C# / VB** (v2.4) | Gradle APK shell (console replica + recovered strings) **plus** the MAUI scaffold; WebView APK when CefSharp/WebView2 | Yes |
| **Native C/C++ / Go** (v2.4) | **working engines**: Game Boy emulator core (verified), frame-gen HUD engine (live measurements), console replica — import forensics + the original EXE archived in the APK | Yes |
| **Game/app folders** (v2.2) | drop the FOLDER — Unity/Electron/webgl/zipapp detected, or the main EXE inside is picked | — |
| **Nuitka** | honest explanation + 1-command rebuild path | — |
| Anything else | *what the file is* + what to use instead | — |

**`openport scan`** (v2.1) finds the apps themselves — Downloads, Desktop,
Documents, Music, Pictures, Videos … every standard user folder — so the EXE
you want is never invisible again.

## Install

```bash
pip install .            # from this repo — the openport command, any folder
# or grab the prebuilt OpenPort.exe from GitHub Releases (no Python needed)
```

Full instructions: **`docs/MANUAL.md`** (or `openport manual` once installed) —
install, porting every app type, building, signing for the Play Store, and a
troubleshooting table covering every error class.

## How it works

```
Windows app ─► recognize ─► analyze ─► extract ─► translate ─► generate ─► build
                packer        score +      every       Windows     Android     Gradle →
                detection     findings    module       → Android   Studio      APK +
                (7 packers)   (40+ rules)  recovered    mappings    project     signature
```

- **Recognition** — one scanner identifies PyInstaller, py2exe, cx_Freeze,
  zipapp, Electron, Unity, Nuitka, .NET, Go, native MSVC, WebView2 helpers.
  Whatever you drop, you get the *right* answer — never "input not supported".
- **Discovery** (`openport scan`) — the whole-PC app finder: standard user
  folders (Windows Known Folders / XDG / macOS), installer/driver noise
  filtered, every candidate sniffed and ranked best-first.
- **Analyzer** — PE parsing (pefile with a pure-stdlib fallback), PyInstaller
  CArchive + PYZ reading, entry bytecode inspection, icon extraction, and a
  40-rule Android compatibility database with an honest 0–100 score.
- **PE toolkit + v2.1/v2.4 porters** — pure-stdlib import-table / CLR /
  version-info / icon parsing feeding the .NET porter (MAUI scaffold +
  Gradle APK shell, WebView APK for CefSharp/WebView2) and the native
  C/C++/Go porter, which since v2.4 generates **working engines**: a
  complete Game Boy / Game Boy Color emulator core (SM83 CPU + scanline
  PPU + MBC banking — desktop-verified, 21 checks), a live-measuring
  frame-generation HUD engine for DirectX overlay apps, and an interactive
  console replica — each with recovered icons, recovered strings and the
  original EXE archived inside the APK.
- **Generator** — WebView shell (the Puzzledopia-proven shape), Chaquopy
  terminal, or Buildozer/Kivy projects — with icons, splash, manifest,
  signing config, and a BUILD.md. **Every Gradle project ships the vendored
  Gradle 8.7 wrapper** — no system Gradle needed, ever (v2.3).
- **Builder** — Gradle → Android Studio Gradle → Buildozer fallback chain,
  real-time `Popen` log streaming, a 10-point APK validator ending in
  `apksigner verify`, and (v2.3) the **self-fixing build**: failed runs
  are diagnosed against a known-cause table (SDK location, JDK mismatch,
  out-of-memory, daemon crash, corrupt dependency cache, unaccepted
  licenses, missing platforms, stale locks, Gradle too old), the fix is
  applied, and the build retried — up to 6 attempts.

## Repository layout

```
openport/            the package
  cli.py            elegant CLI (analyze / port / unity / electron / build / doctor / manual)
  core/             recognition, analyzer, extractor, packagers, porters, build/
  assets/gradle/    vendored Gradle 8.7 wrapper — shipped with every project
  assets/native/    the engine templates: gb/ (emulator core), hud/, console/
  assets/logo/     the OpenPort logo (exe icon via build_exe)
docs/MANUAL.md      the complete manual
docs/screenshots/   real CLI screenshots
.github/workflows   CI + release builds (Windows/macOS/Linux exes)
tests/              pytest suite
build_exe.bat/.sh   one-command compiled executable (self-checking)
scripts/make_release.py   release self-check + zip builder
```

## Proof it works

The **Puzzledopia** pywebview/PyInstaller app was ported end-to-end by
OpenPort: analysis score **98**, generated Gradle project, `assembleDebug`
→ **5.8 MB signed APK**. That same shape is what Electron ports produce.

## Contributing

Issues and PRs welcome — see `CONTRIBUTING.md`. Bug reports that include
`openport doctor` output get fixed fastest.

## License

MIT — © Saket Gangulakunti. See `LICENSE`.
