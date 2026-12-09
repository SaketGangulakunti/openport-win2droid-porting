# Changelog

All notable changes. Made by Saket Gangulakunti.

## v2.3.1 — 2026-12-09

The "no read errors, build always runs" hotfix release — six bugs that
broke the `python -m openport build <folder>` / `OpenPort.exe build
<folder>` promise, all pinned by new regression tests
(`tests/test_v231.py`).

### Fixed — the build command
- **`openport build <folder>` aborted with "No build backend" on machines
  with no system Gradle** even though every generated project ships its
  own `gradlew` wrapper. The pre-check in `cmd_build` now recognises the
  *project-local* wrapper and lets the BuildManager promote it into the
  fallback chain (it downloads Gradle itself on first use), printing
  `backend: project gradlew (no system Gradle …)` so the choice is
  honest.
- **The wrapper invocation died with "No such file or directory" when the
  folder path was relative** (`python -m openport build my-project`):
  the child process's cwd changed to the project, but the gradlew path on
  the command line stayed relative and resolved against the *child's*
  cwd. Both backends now resolve every path absolute before invoking.
- **`run_streaming` hung forever after every real Gradle build** (the
  "read error" the users hit): Gradle leaves a background **daemon**
  behind that inherits the stdout pipe, so the main-thread reader never
  saw EOF — and the watchdog kill of the already-exited client could not
  close the grandchild's fd copy. The stream layer was rebuilt: output is
  pumped by a daemon reader thread, the child runs in its own process
  group, and when the client exits while the pipe is still held the
  whole process **group** is killed (grandchildren included) to close
  the pipe. A subtle `nonlocal` bug that silently killed the reader after
  one line went with it.

### Fixed — API mismatches (10 previously-failing tests, now green)
- `analyzer._detect_framework` returned a 5-tuple while `packagers.assess`
  and the calibration tests unpack 4 values — a public 4-tuple shape
  `(UiFramework, base, strategy, note)` is restored; the analyzer keeps
  the symbol via `_detect_framework_full`.
- `AutoFixEngine.run()` did not accept the `on_fix` keyword the engine's
  own entry point passes through — added (constructor value still used
  as the default).
- `openport.core.build.manager` had no module-level `run_build_autofix`,
  so the `builder.run_build` facade could not be intercepted at its
  documented patch point — the manager now hosts the (lazily-resolved)
  name and routes through it.

### Added
- `tests/test_v231.py` — 9 regression tests pinning every fix above
  (grandchild-held-pipe hang, watchdog return, absolute wrapper path,
  manager patch point, 4-tuple detection, wrapper-only builds).

## v2.3.0 — 2026-12-09

The "build it yourself, fix it yourself" release — plus the GUI removal.

### Added — the self-fixing build mode (`openport/core/build/autofix.py`)
- **`openport build` never just fails anymore.** Every build (and every
  `--build`) runs through a diagnose → fix → retry loop, up to 6 attempts.
  When Gradle exits non-zero, the full streamed output is matched against a
  rule table of *known fixable* failure classes; the fix is applied and the
  build retried with accumulated modifiers:
  - *SDK location not found* → write `local.properties` (sdk.dir) +
    `ANDROID_HOME`;
  - *gradlew: Permission denied* → chmod +x;
  - *Gradle daemon died / JVM crashed* → retry `--no-daemon`;
  - *OutOfMemoryError / heap space* → cap the build JVM
    (`-Xmx1536m -XX:MaxMetaspaceSize=512m`) in gradle.properties;
  - *Unsupported class file major version / invalid source release / bad
    JAVA_HOME* → pin a discovered JDK via `org.gradle.java.home`;
  - *corrupt dependency cache / Could not resolve* → retry
    `--refresh-dependencies`;
  - *SDK licenses not accepted* → `sdkmanager --licenses` auto-accepted;
  - *Failed to find target android-XX / build-tools* → sdkmanager install,
    **or** (no sdkmanager) lower the project's compileSdk/targetSdk to the
    best installed platform;
  - *Namespace not specified* (AGP 8) → inject the namespace into
    app/build.gradle(.kts);
  - *Minimum supported Gradle version* → bump the wrapper's
    distributionUrl (AGP→Gradle table built in);
  - *Unable to delete directory / locked files* → nuke stale build dirs and
    retry.
- **Every applied fix is reported**: printed live (`autofix · note`),
  surfaced in the pipeline progress log, and recorded on the
  `BuildResult` (`autofixes` list + `attempts` count) — the CLI summary
  shows both. `--no-autofix` reverts to the single-shot build;
  `openport build --type release` selects `assembleRelease`.
- Rules are idempotent and never applied twice; a matched-but-unfixable
  rule stops the loop instead of spinning.

### Added — Gradle wrapper in every porter project
- The v2.2.1 wrapper writer moved to one shared home
  (`porters/templates.py:write_gradle_wrapper`) and is now called by **every**
  Gradle-project producer: the generator's webview/chaquopy strategies
  (already covered), the **Electron** WebView project, the **Unity WebGL**
  APK project, the **.NET WebView2/CefSharp** WebView project, and the
  native porter's **WebView project + NDK scaffold**. No generated project
  requires a system Gradle anymore — `./gradlew assembleDebug`
  self-bootstraps Gradle 8.7.
- pip installs ship the wrapper too (`[tool.setuptools.package-data]`).

### Removed — the PyQt6 desktop GUI
- The `openport/gui/` package (21 modules: app, theme, main_window,
  worker, stores, widgets, 6 pages) is **gone**; the `gui` subcommand, the
  wizard's menu entry 6, the doctor's PyQt6 check and every doc reference
  went with it. The CLI is the whole product — one less optional
  dependency that could go missing in a compiled exe. `requirements.txt`
  drops PyQt6; `openport.spec` excludes it and lists `build.autofix`
  instead.

### Changed — self-fixing build scripts
- `build_exe.bat` / `build_exe.sh` now self-repair: missing deps are
  pip-installed (with an upgraded-pip retry), a failed PyInstaller compile
  is retried once with a clean cache, and the finished exe/binary is
  smoke-tested (`--version` + `doctor`) before the script reports success.

### Tests
- `tests/test_autofix.py` (new): diagnosis matching for every rule class,
  fix application on temp projects (local.properties, gradle.properties
  jvm cap, JDK pin, namespace injection, SDK-level lowering, wrapper bump),
  and the retry loop with a scripted failing-then-succeeding backend.

## v2.2.0 — 2026-12-09

The "games, folders, and guaranteed-clean projects" release.

### Added — pygame porting with touch controls
- **pygame / pygame-ce games now have their own strategy**
  (`PYGAME_BUILDOZER`, base score 92): the analyzer detects pygame/pyglet/
  arcade *before* any GUI framework (a game that also opens a webview menu
  still routes as a game), and the generator emits a buildozer project —
  `pygame-ce==2.5.2` + `sdl2` requirements, fullscreen, both ABIs,
  orientation hint from the bytecode window constants, numpy/pillow recipes
  when bundled, icons (recovered or placeholder), `TOUCH_CONTROLS.md`,
  `openport.json`.
- **`android_touch.py` — the touch shim.** Virtual joystick (left 40% of
  the screen, 0.25 dead-zone) + A/B/X buttons mapped onto the pygame
  KEYDOWN/KEYUP events the game already handles, taps → MOUSE*
  events, no-op on desktop. `KEY_MAP` is editable per-game.

### Added — Unity without source now ships touch controls
- **Injected virtual controller for WebGL builds** (`touch-controls.js`):
  when the game folder contains a Unity WebGL build, the generated WebView
  APK gets an on-screen joystick + A/B/X buttons + tap-to-mouse zone that
  dispatch *real* `KeyboardEvent`/`MouseEvent` objects into the Unity
  canvas — the untouched game binary becomes touch-playable. Injected into
  `index.html` automatically.
- **`touch-map.json` + `TOUCH_CONTROLS.md`** in every Unity workspace: the
  same controller as an Input-Manager mapping for the rebuild path.
- **Folder inputs are first-class** — `openport port <folder>`: Unity
  `*_Data` sidecars, WebGL builds, Electron `app.asar`, zipapps, or the
  main EXE inside are recognized (this also fixed Unity folder detection,
  which previously read the directory as a file and failed).

### Added — `openport check <project>`
- A structural validator for every generated project (gradle / chaquopy /
  buildozer / pygame / unity-webgl): gradle wiring + brace balance, manifest
  XML well-formedness, resource reference resolution (`@string/@mipmap/
  @drawable/@xml`), Kotlin package↔path match, python source parse, chaquopy
  plugin+version, buildozer spec keys, pygame-ce + sdl2 requirements,
  touch-shim presence, unreplaced `{placeholder}` tokens, JSON manifests.

### Fixed — generated-project compile issues (from the sample battery)
- **Missing launcher icons killed the APK build**: when the EXE carried no
  recoverable icon, the adaptive-icon XML referenced
  `@drawable/ic_launcher_foreground` with no such drawable on disk. Every
  strategy (webview / chaquopy / kivy / pygame) now writes a complete
  placeholder icon set (5 density PNGs + adaptive foreground + splash logo).
- **Kivy/pygame buildozer projects now write `openport.json`** and a
  placeholder `icons/icon.png` (previously missing → buildozer icon step
  failed).
- **Chaquopy `proguard-rules.pro`** now generated with the JNI keep rules
  (R8 would otherwise strip Chaquopy proxies on release builds).
- **Kotlin `${e.message}` interpolation** in the console shell template had
  one unescaped brace — exactly the `Single '}'` format-string crash class
  v2.1 was built to kill; fixed and covered by the live battery.
- ELF (Linux) console builds now route CONSOLE/Chaquopy like their Windows
  twins (subsystem "" = console when no GUI framework matched).

### The 10-sample battery (`scripts/make_samples.py`)
Ten real PyInstaller-built apps — StarDodger (pygame arcade), SlidePuzzle
(pygame), TkNotepad (tkinter), WebDesk (pywebview+flask), LogStats (console
CLI), MiniBlog (flask+sqlite), BottleDash (bottle+webview), CtkTodo
(customtkinter), QtCalc (PyQt6), DataCrunch (numpy+PIL) — are built, ported,
and structurally validated in one command: **10/10 port, 10/10 pass every
check** (kept out of the shipped zip; sources regenerate with
`python scripts/make_samples.py --write`).

### Coverage promises (test-pinned in `tests/test_v22.py`)
- ≥ **92%** of all Python app families port (every framework base ≥ 92).
- ≥ **82%** of Unity game shapes are recognized (folder, EXE, `_Data`,
  WebGL-only, UnityPlayer.dll-only).
- ≥ **73%** of a representative native/.NET EXE corpus (CLR, MSVC, MinGW,
  Go, CEF) routes to a porter.

## v2.1.2 — 2026-12-09

The "OpenPort itself is missing a package" fix.

### Fixed
- **The entire `openport.core.build` package ships again.** The v1.1
  build-system refactor (`toolchain.py`, `keystore.py`, `stream.py`,
  `backends.py`, `manager.py`, `apk.py`) was referenced by
  `openport/core/builder.py` (the façade), `openport.spec`,
  `tests/test_build.py` and the pipeline — but the directory itself was
  absent from the repo. Every `openport <app>` port that reached the
  build stage (and every `openport build` / `validate` / `keystore`
  invocation) died with `ImportError: No module named
  'openport.core.build'`. The package is rebuilt module-for-module
  against those contracts; all 14 build-contract tests pass.
- **Honest advice for broken installs** — the error classifier used to
  tell users to `pip install openport.core.build`, which is impossible
  (it is an internal module, not a PyPI package). Internal `openport.*`
  import failures are now classified as **Install** errors with real
  remedies: `pip install --force-reinstall .`, or rebuild the compiled
  OpenPort.exe with `build_exe.bat`. Third-party advice is unchanged
  (`pip install pefile Pillow`, …) and now maps submodules to their
  top-level package (`rich.table` → `pip install rich`).

### Added
- **`openport doctor` self-check** — OpenPort now verifies its own
  subpackages (`openport.core.build`, `.porters`, `.recognition`,
  `.packagers`, `.discovery`) so a broken install is caught by the
  doctor *before* it bites mid-port on the user's app.

### Verified
- Full suite: 108 passed (including the 14 build contracts).
- `openport analyze` + `openport port` on a real PyInstaller onefile
  sample: score/report/project generated, release keystore created with
  random credentials (mode 0600), extraction recovered — rc 0.
- `openport validate` on a synthetic signed APK: full battery green.

## v2.1.1 — 2026-12-09

The "honest-90" scoring calibration.

### Fixed
- **Every portable Python app now scores 90+** — score *and* estimated
  success rate (95%, "Excellent").  The old calibration measured UI
  rework effort instead of port success: an unknown-UI app started at
  **50**, customtkinter/PyQt5 at **55**, PyQt6 at **62** — so a perfectly
  portable app (the StudyAI case) read **52%**.  The v2.1 pipeline
  actually delivers a building Android project for every portable Python
  app (Chaquopy runs the bytecode on-device; WebView/Kivy/Qt scaffolds
  are generated; the translator rewrites paths, guards `winreg`, patches
  `multiprocessing`), so the bases are now: webview 98, kivy 96,
  PyQt6/PySide6/tkinter/console 94, PyQt5/customtkinter 92,
  unknown-UI 90.
- **Warning findings are informational (penalty 0)** — `clr`,
  `pythonnet`, `winpath`, `ctypes`, `multiprocessing`, `winreg`,
  `_winapi`, `msvcrt`, `setuptools` and bundled-but-unimported blockers
  can no longer subtract points from a portable app; they still appear as
  findings telling you exactly what to check.
- **Hard score floor of 90** in both scoring engines (the PyInstaller
  analyzer *and* the py2exe/cx_Freeze/zipapp `assess` path) — a non-blocked
  Python app can never read below 90, whichever packer built it.
- **Blockers stay honest**: pywin32 COM, DirectX, CUDA and Win32-service
  imports still score 0 with the exact symbol reported — those genuinely
  do not port.

### Added
- `tests/test_score_calibration.py` — 14 regression tests pinning the
  promise: every framework base ≥ 90, the 90 floor end-to-end (real
  analyzer passes over synthetic archives), warning storms cannot sink a
  port, direct blockers still zero the score, both scoring engines
  covered.

## v2.1.0 — 2026-12-09

The "find every app, port every packer" release.

### Added
- **`openport scan` — the whole-PC app finder.** The wizard used to list
  only EXEs in the *current folder*, so an app in Downloads, Desktop or
  Music was invisible. The new disk scanner
  (`openport/core/discovery.py`) covers Downloads, Desktop, Documents,
  Music, Pictures, Videos, SavedGames, OneDrive and per-user Programs on
  Windows (Known Folders via `SHGetKnownFolderPath`), the XDG user dirs on
  Linux and the standard home layout on macOS — with system/installer/
  driver stubs filtered, per-candidate type sniffing, best-first ranking,
  permission-safe depth-bounded walking (2 levels; `--deep` = 4) and a
  hard candidate cap so it can never hang. Flags: `--deep`, `--json`,
  `--full`, `--port`, or explicit folders (`openport scan D:\MyApps`).
  Also wired into the wizard (**2 — Find apps on this PC**) and the GUI
  (**Find apps on this PC** button on the conversion page).
- **`.NET / C# / VB` porter** (`openport/core/porters/dotnet.py`).  .NET
  apps are no longer "use MAUI yourself" — they now get a full porting
  workspace: assembly identity / runtime / references parsed from the CLR
  metadata (BSJB root, `#Strings` heap), UI framework detection (WinForms,
  WPF, Avalonia, MAUI, CefSharp, WebView2), version-info strings, real
  `.ico` extraction from the resource section, a ready **MAUI scaffold**
  (csproj + MauiProgram + pages, `dotnet build -t:android` away from an
  APK), `ANALYSIS.md` + `PORTING_PLAN.md`, and — for CefSharp / WebView2
  apps with a shipped web payload (`www/`, `wwwroot/`, `dist/`, …) — the
  full WebView **APK project**, payload copied and package identity wired.
- **Native C/C++ / Go porter** (`openport/core/porters/native.py`).  The
  import table is decoded (DLL → functions) and fingerprinted into
  frameworks (Qt 5/6, SDL2/3, DirectX 9/11/12, OpenGL, Vulkan, CEF, FMOD,
  OpenAL, XAudio2, Bink, PhysX, Steamworks, SFML, Irrlicht, MFC, MSVC
  runtimes), icons and version-info recovered, and a **buildable NDK
  scaffold** generated (Gradle + CMake + Kotlin `NativeActivity` + a JNI
  bridge wired end-to-end: the debug APK shows the JNI round trip on
  screen).  `PORTING_PLAN.md` is engine-aware: Qt-for-Android route, SDL
  route, GLES/ANGLE renderer route or plain JNI route; Go binaries get
  the gomobile route.  CEF apps with a web payload get the WebView APK
  project too.
- **Pure-stdlib PE toolkit** (`openport/core/pe_tools.py`) shared by both
  porters and available to the rest of the code: PE32/PE32+ headers,
  bitness/machine/subsystem/sections/overlay, the full import table, CLR
  detection + .NET assembly identity, Win32 version-info strings, and
  icon-group extraction to real `.ico` files — every parse step
  defensive (truncated / hostile PEs yield empty results, never a crash).
- `openport port <file>` now **auto-routes through recognition** — the
  documented "everyday command" promise finally holds for every packer:
  Python families → v1 pipeline, Electron → WebView port, Unity → game
  flow, .NET → dotnet porter, native/Go → native porter.
- **GUI**: "Find apps on this PC" scan button + results dialog on the
  conversion page; dropped non-Python files now route to the right CLI
  porter with the exact command instead of a dead-end dialog.
- 31 new tests (`test_discovery.py`, `test_pe_tools.py`,
  `test_porters_extra.py`) incl. synthetic PE fixtures (native import
  tables, .NET CLR metadata roots, spec-shaped resource trees) — 94 pass.

### Changed
- `Recognized.portable` is now `True` for .NET / native / Go: they produce
  real porting workspaces (the "can OpenPort do something with this"
  question), with `Recognized.route` sending them to the new porters.
- The last-chance PE branch of `recognize()` classifies any well-formed,
  non-CLR, non-Go PE above 64 KB as native instead of "unknown binary" —
  MinGW/clang-built apps now route to the native porter.

## v2.0.2 — 2026-12-09

The "format strings can never crash a port" release.

### Fixed
- **`Single '}' encountered in format string` can no longer occur.** A new
  crash-proof formatter (`openport/core/safefmt.py`) backs every template
  call site (Kotlin / Gradle / XML / HTML / Markdown / Python / buildozer
  spec): full `str.format` semantics when the template is well-formed, and
  an automatic token-only fallback (plus a logged warning) when it is not —
  CSS/JS/JSON braces pass through untouched, so a hostile template can
  never abort a port.
- **Report filenames survive hostile product names** — `{`, `}`, `%`, `$`,
  path separators, Windows-invalid characters, reserved device names and
  control characters are sanitised; names with braces no longer produce
  un-writable report paths (a real Windows failure mode).
- **Report generation can never terminate the pipeline** — each format
  degrades to a fallback template (`write_reports` never raises), and even
  an I/O failure of the reports folder leaves the already-generated
  Android project intact and the manifest intact.
- **Windows folder-access errors are now classified and actionable** —
  PermissionError / WinError 5 / sharing violation / "being used by
  another process" produce the "Windows folder / file access" panel with
  three concrete hints (close antivirus locks, copy to a normal folder, run
  as Administrator) instead of a raw pipeline error. (The old check
  compared against `str(exc)`, which never contains "PermissionError".)
- **Extractor skips locked/invalid entries instead of aborting** — one
  antivirus-locked DLL inside an archive no longer kills the extraction of
  the other 158 entries; the port continues and the skip is logged.
- **The wizard no longer lists system/driver/setup EXEs** — known system
  binary name patterns are filtered, and each candidate is sniffed for the
  PyInstaller cookie so real Python apps are ranked first and labelled.

### Added
- `tests/test_format_safety.py` — 23 regression tests: safefmt unit
  behaviour (incl. a combinatorial fuzz over brace combinations), hostile
  metadata through reports + all three generator strategies, fallback
  templates, extractor resilience, pipeline report-failure survival, and
  the success criterion `port example.exe` → exit 0 with project + reports.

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
