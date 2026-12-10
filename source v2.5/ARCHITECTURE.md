# OpenPort — Architecture

```
openport/
├── openport.py                    # launcher (the CLI is the product — v2.3)
├── openport/
│   ├── cli.py                     # argparse CLI — full headless pipeline
│   ├── core/
│   │   ├── models.py              # dataclasses: AnalysisResult, TocEntry, Finding, BuildResult…
│   │   ├── logging_setup.py       # rotating file + console logging, PipelineTracker ring buffer
│   │   ├── compat_db.py           # rule database: frameworks, modules, penalties, strategies
│   │   ├── analyzer.py            # PE analysis, PyInstaller detection, scoring, icon recovery
│   │   ├── dib.py                 # raw DIB (BMP-in-ICO) decoder -> PNG
│   │   ├── extractor.py          # self-contained CArchive + PYZ parser/extractor
│   │   ├── bytecode.py            # pyc loading (marshal/xdis/raw-scan), import graph, constants
│   │   ├── translator.py          # Windows->Android path & source translation, API map table
│   │   ├── recognition.py         # one scanner for every input type (7 packers + porters)
│   │   ├── discovery.py           # whole-PC app finder (scan)
│   │   ├── pe_tools.py            # pure-stdlib PE toolkit (imports/CLR/icons)
│   │   ├── validator.py           # generated-project structural validator
│   │   ├── safefmt.py             # crash-proof str.format for every template
│   │   ├── generator.py           # Android project generation (webview/chaquopy/kivy/pygame)
│   │   ├── packagers.py           # py2exe / cx_Freeze / zipapp analysis
│   │   ├── porters/               # electron, unity, dotnet, native + shared templates
│   │   ├── builder.py             # build-system façade (toolchain, keystore, validation)
│   │   ├── build/                 # toolchain / keystore / stream / backends /
│   │   │                          # manager / apk / autofix (v2.3 self-fixing build)
│   │   ├── reports.py             # HTML/JSON/Markdown compatibility reports
│   │   └── pipeline.py            # stage orchestration + progress callbacks
│   ├── assets/gradle/            # vendored Gradle 8.7 wrapper — ships with every project
│   └── future/registry.py         # Linux/macOS/WinARM registry + roadmap surfaces
└── tests/                         # pytest suite + synthetic CArchive fixture
```

## Stage contracts

**Analyzer** (`analyze(exe, icon_dir) -> AnalysisResult`)
Reads the PE (headers, subsystem, sections, version info, icons), confirms the PyInstaller
cookie, parses the CArchive TOC and PYZ TOC (light — no file materialisation), inspects the
entry script's bytecode for the import graph, classifies modules (stdlib/site/local),
consults `compat_db` for findings and computes the score:

```
score = framework_base − Σ(warning penalties)      blocked → no generation
strategy ∈ {WEBVIEW_SHELL, CHAQUOPY, KIVY_BUILDOZER, NONE}
```

Severity downgrades are principled: a BLOCKER module that is merely *bundled* (not imported
by the app graph) becomes a warning; pythonnet/clr — pywebview's Windows GUI backend — is
*expected* and neutral for the WebView strategy.

**Extractor** (`PyInstallerArchive`)
Pure-stdlib CArchive parser: cookie detection (24/88-byte), `overlayPos = fileSize −
(packageLength + tail)` base, `!IIII?c` TOC entries, zlib entry decompression, PYZ reader
(marshal TOC + zlib payload), `.pyc` header reconstruction, onefile/onedir classification,
entry-point detection (last user script), full materialisation with path-separator
normalisation.

**Bytecode** (`bytecode.py`)
Loads the entry `.pyc` via marshal (same-version) → xdis (cross-version, optional) → raw
regex scan (last resort). Harvests `IMPORT_NAME`/`IMPORT_FROM`, string/numeric constants
and attribute calls — enough to recover `webview.create_window(title, url, w, h)` without
any decompiler.

**Translator** (`translator.py`)
Data-level: drive-letter/AppData/UNC path rewriting. Source-level: winreg/win32 import
guards, `cls`/`pause` no-ops, `multiprocessing.freeze_support()` injection. The API
mapping table feeds the report.

**Generator** (`generator.py`)
- *webview_shell*: full Gradle+Kotlin project — WebView activity with JS/DOM storage,
  cookie persistence, back-history navigation, external-scheme intents, download
  handling, offline asset page, splash theme, adaptive launcher icons from the EXE icon,
  values-night dark theme, signing config, `openport.json` port manifest, BUILD.md.
- *chaquopy*: Gradle + Chaquopy 15 with Python runtime, terminal-style MainActivity
  (stdout/stdin bridged via generated `openport_runtime.py`), recovered entry scaffold.
- *kivy_buildozer*: `buildozer.spec` + Kivy main.py scaffold mirroring detected Tk usage.

**Builder** (`builder.py` + `core/build/`)
Toolchain status (gradle/java/keytool/apksigner/ANDROID_HOME/buildozer), PKCS12 keystore
creation (keytool), build invocation with timeout + tail capture, APK structural and
signature validation, `apksigner` re-signing. **v2.3: the self-fixing build mode** —
`core/build/autofix.py` loops build → diagnose → fix → retry (SDK location, JVM cap,
--no-daemon, --refresh-dependencies, JDK pin, licenses, missing platforms, namespace
injection, wrapper bump, locked dirs), recording every applied fix on the BuildResult.

**Reports** (`reports.py`)
Self-contained HTML (score gauge, findings, API mapping, module table), JSON (machine
readable), Markdown (diff-able).

## Concurrency model

The CLI runs the pipeline synchronously; Gradle builds stream their output line by
line through a watchdogged `Popen` (never a blocking read), and log records flow
through the `PipelineTracker` ring buffer. The pipeline itself is framework-agnostic
(progress callbacks), so future CLI/API/plugin hosts reuse it unchanged. (The PyQt6
desktop GUI that used `QThread` workers was removed in v2.3.)

## v2.4 — the engine layer

The native porter no longer emits a hello-world scaffold. It reads the binary
(subsystem, imports, embedded strings) and classifies a **working engine**:

| engine | routed from | what the generated app does |
|---|---|---|
| `gb` | console + ROM/GB/GBC/GBA strings | a complete SM83 + scanline PPU + MBC1/2/3/5 emulator in C++ — file picker, touch gamepad, status line, battery saves (core desktop-verified by `scripts/gb_desktop_test`, 21 checks) |
| `hud` | DirectX/DXGI imports + GUI | a frame-gen stat engine fed by the display Choreographer rendering the EXE's own HUD line formats |
| `console` | everything else | an interactive terminal in native C++ whose `about` page is the strings recovered from the binary |

Engine templates live in `openport/assets/native/{gb,hud,console}` (copied with
token substitution); `generate_ndk_project` is the shared project writer used
by both the native and the .NET porter (the .NET APK shell). Every generated
project ships the Gradle wrapper, recovered launcher icons and the original
EXE (≤8 MiB) archived in assets.

`openport port <app>` **runs the build automatically** since v2.4 (`--no-build`
to opt out) — the self-fixing engine from v2.3 runs inside every port.

## Extending

- New module rules: data rows in `compat_db.py` (no code).
- New framework: one entry in `FRAMEWORK_RULES` + one strategy branch in `generator.py`.
- New native engine: add `openport/assets/native/<engine>/` (cpp + MainActivity.kt)
  + a row in `porters/native.py:classify_engine`.
- New target platform (Linux/macOS/WinARM): implement a `TargetPlatform.implementor` and
  register in `future/registry.py`.
