# Changelog

All notable changes. Made by Saket Gangulakunti.

## v2.0.1 — 2026-12-08

The "console never flashes" fix.

### Fixed
- **Bare `openport` / double-clicked `openport.exe` no longer closes after
  the banner**: it now opens the **interactive wizard** (port / analyze /
  doctor / manual / GUI) — a menu loop that stays open until you quit.
- **`openport <app.exe>` is now dispatched as `openport port <app.exe>`** —
  previously argparse rejected a bare file argument with `invalid choice:
  'StudyAI.exe'` and exit(2), so the console closed before you could read it.
- **Pause-before-exit when double-clicked**: when OpenPort owns its console
  (Windows double-click / shortcut / `start` — detected via
  `GetConsoleProcessList`), every exit path pauses with
  "Press Enter to close...". Launched from cmd / PowerShell / bash it does
  **not** pause — scripts and CI stay clean. Force with `--ask-exit` or
  `OPENPORT_ASK_EXIT=1`; the wizard also accepts piped stdin gracefully.

## v2.0.0 — 2026-12-08

The "port EVERYTHING" release: CLI-first, new packers, new porters,
production-proven by a real compiled APK.

### Added
- **One-command CLI**: `openport <any-app>` auto-detects and routes;
  elegant rich-based output (tables, live progress, pagers, banners).
- **New Python packers**: py2exe, cx_Freeze, zipapp/source — analyzed with
  the same scoring engine as PyInstaller.
- **Electron porter**: pure-Python ASAR parser → full Android WebView
  project (real APK path).
- **Unity porter**: version/IL2CPP/Mono detection, asset catalog,
  StreamingAssets extraction, optional UnityPy deep extraction, WebGL
  shortcut → real APK, and an honest PORTING_PLAN.md.
- **Recognition engine** (`core/recognition.py`): one scanner for all
  input types — including .NET, Go, native MSVC, Nuitka, UPX,
  WebView2Loader helper binaries — each with actionable guidance
  (the end of "input not supported").
- **Doctor & manual commands**; `openport manual` prints the full
  `docs/MANUAL.md` in a pager.
- GitHub project files: CI + release workflows (auto-build Windows exe on
  tags), issue templates, CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, .gitignore.
- pip entry points — `pip install .` puts `openport` on PATH for any folder.

### Fixed
- **QRectF TypeError crash** in the score gauge (`QRectF(QPointF, w, h)`
  matched no overload — killed the GUI right after a successful analysis).
- **Kotlin DSL `java.util.Properties`** shadowing — generated projects
  failed `assembleDebug` with `Unresolved reference: util` (the exact bug
  that blocked the first Puzzledopia build; generator now emits the
  file-level import).
- Analyzer classification of WebView2Loader / Electron / Unity inputs.

### Proven
- Puzzledopia (pywebview/PyInstaller): score 98 → generated project →
  `assembleDebug` → **5.8 MB signed APK** (900 entries, verified with
  `apksigner`).

## v1.1.0

- pefile/Pillow made optional with stdlib fallbacks (analysis never dies
  on a missing optional dependency).
- Nested CArchive handling; UPX detection with guidance.
- GUI failure triage: environment vs locked-file vs genuinely unsupported.
- Build system hardening: correct META-INF signature scanning (v1/v2/v3),
  `secrets`-generated keystore credentials, semantic-version build-tools
  discovery, `subprocess.Popen` streaming logs, Gradle→AS-Gradle→Buildozer
  fallback chain, full BuildResult metadata, pluggable build backends,
  10-point APK validation ending in `apksigner verify`.

## v1.0.0

- Initial release: PyInstaller EXE→APK pipeline, 40-rule compatibility
  database, PyQt6 GUI, Gradle/Kotlin generator, keystore + signing.
