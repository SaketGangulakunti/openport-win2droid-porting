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
offline, from any folder, as a CLI or a desktop GUI.

Made by **Saket Gangulakunti**.

## The 60-second tour

![analyze](docs/screenshots/02-analyze.png)

```bat
openport doctor                    :: check your environment
openport Conundrum.exe --build     :: port ANY app — auto-detected
```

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
| **PyInstaller** onefile/onedir | full port (Chaquopy / WebView) | Yes |
| **pywebview** apps (any packer) | WebView shell APK | Yes |
| **PyQt5 / PySide6 / tkinter / Kivy** | matched Android project | Yes |
| **py2exe · cx_Freeze · zipapp** | full Python port | Yes |
| **Electron** (`app.asar`) | Android WebView project, whole UI in assets | Yes |
| **Unity** (IL2CPP/Mono) | asset workspace + WebGL APK + porting plan | WebGL only |
| **Nuitka** | honest explanation + 1-command rebuild path | — |
| Anything else | *what the file is* + what to use instead | — |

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
- **Analyzer** — PE parsing (pefile with a pure-stdlib fallback), PyInstaller
  CArchive + PYZ reading, entry bytecode inspection, icon extraction, and a
  40-rule Android compatibility database with an honest 0–100 score.
- **Generator** — WebView shell (the Puzzledopia-proven shape), Chaquopy
  terminal, or Buildozer/Kivy projects — with icons, splash, manifest,
  signing config, and a BUILD.md.
- **Builder** — Gradle → Android Studio Gradle → Buildozer fallback chain,
  real-time `Popen` log streaming, and a 10-point APK validator ending in
  `apksigner verify`.

## Repository layout

```
openport/            the package
  cli.py            elegant CLI (analyze / port / unity / electron / doctor / manual)
  core/             recognition, analyzer, extractor, packagers, porters, build/
  gui/              PyQt6 desktop app (openport gui)
docs/MANUAL.md      the complete manual
docs/screenshots/   real CLI screenshots
.github/workflows   CI + release builds (Windows/macOS/Linux exes)
tests/              pytest suite
build_exe.bat/.sh   one-command compiled executable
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
