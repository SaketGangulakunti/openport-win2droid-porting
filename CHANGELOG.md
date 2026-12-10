# Changelog — OpenPort

All notable changes since version 2.0.1. Made by Saket Gangulakunti ·
OpenPort · Build Once. Play Anywhere.

## v2.6.1 (2026-12-10)

### Headline: the blue console is back — and it stays open

- **The blue CLI restored.** v2.6.0's headless rewrite had quietly dropped
  the blue console (`rich` panels, banner, wizard) the product was known
  for. The full look is back: blue banner (#2563eb), blue per-app panels,
  blue progress bar, blue port-report table — with an ANSI-blue fallback
  when `rich` is not installed.
- **The window stays open.** Bare launch (double-clicking openport.py /
  OpenPort.exe) opens the **interactive wizard** — a menu loop (port an
  app now / find apps on this PC / doctor / quit) that never flashes and
  closes. `pause_before_exit()` keeps the console alive after every
  command when it was double-clicked (`--ask-exit` forces it; pipelines
  from a real terminal are never paused).
- **`openport.py` is now the single-file replacement**: dropping the new
  root launcher over an older install restores the blue console and the
  stay-open wizard without touching anything else
  (regenerated from `openport/cli.py` by `scripts/make_launcher.py`).
- `openport <app.exe>` still means `openport port <app.exe>` (the v2.0.1
  normalization) — porting with the usual command, no extra keyword.

### The APK compiles automatically — no second command

- `port` / `build` now run the Gradle build **by default** after
  generating the project (v2.4 promise, finally the default). `--no-build`
  opts out; `--type debug|release` picks the variant; `--no-autofix`
  builds once without the engine.
- **The v2.3 self-fixing engine is rebuilt** (`openport/core/build/autofix.py`):
  diagnose → fix → retry over 11 real-world Gradle failure rules
  (SDK location, daemon death, JVM memory, JDK mismatch, dependency
  cache, licenses, missing platform, namespace, Gradle-too-old, locked
  dirs, gradlew permissions), each fix idempotent, every applied fix
  recorded on the BuildResult.
- **Streaming hardening (v2.3.1 fixes)**: the child runs in its own
  process group; a grandchild (the Gradle daemon) holding the stdout pipe
  can never hang the reader — the group is killed after a 1 s grace and
  the pipe force-closed via the raw fd (never the buffered `close()`,
  which deadlocks on the reader's lock). The timeout watchdog kills the
  whole group and returns. `StreamedProcess` grew `.stdout`, `.timed_out`,
  `.ok`, `.lines`, `.duration_s`.
- The Gradle backend resolves the project **absolute** (relative
  `openport build rel-proj` used to die with ENOENT) and treats a clean
  child exit as success; the project's own `gradlew` wrapper comes first,
  so machines with no system Gradle still build.
- `openport build <android-project>` (a folder shipping its own gradlew,
  no exes at the top) now **compiles that project**; `build <exe-or-folder>`
  still ports. One command, two honest meanings.
- New `openport check <project>`: structure + wiring validation with
  teeth ("checks passed" / failing check list).
- `openport/core/build/manager.py` exposes `__all__` with
  `run_build_autofix`; `builder.run_build(auto_fix=True)` routes through
  the module-level engine name (tests and installs can patch it).
- `Toolchain` gained the `sdk` field (the v2.3 autofix surface).
- Output root restored to the classic `./openport-output` (the v2.6
  `ports-v2.6` sibling folder surprised existing tests and muscle memory).

## v2.6.0 (2026-12-10)

- Headless-only slim CLI: one command does everything (`build`/`port`/
  `doctor`), GUI removed for good. (This release accidentally dropped the
  blue console and the wizard — restored in v2.6.1.)

## v2.5.0 (2026-12-10)

### Headline: every app type ports, every project builds with one command

- **Direct `port` command**: `python -m openport port <exe>` (or `build`)
  produces the **finished Android APK project** — no extra keywords, no
  wizard, no questions.
- **One-command builds**: every generated project ships `build.sh` /
  `build.bat`. They self-heal the environment: check JDK 17+, find
  (or auto-download) the Android SDK, write `local.properties`, accept
  licenses, install platform 35 if missing, build debug **and** release,
  and copy the APKs to `dist/`. Users only ever type `build`.
- **Signed release APKs with zero user setup**: the OpenPort release
  keystore ships inside the tool and is auto-deployed into every
  generated project with a portable `keystore.properties`.

### Full coverage for the three exe families (no rejections)

- **Native C/C++ exes** port via the NDK engine templates (hud / gb /
  console engines); a native **WebView2 shell** app is detected as an
  app (not the WebView2Loader runtime component itself) and ports to a
  complete WebView APK project, with the site URL recovered from the
  binary's UTF-16 strings.
- **Python apps** (PyInstaller 3.12 etc.) port through the extract →
  translate → generate pipeline: Chaquopy 15 with pip dependencies, or a
  WebView shell for pywebview apps.
- **.NET / C# / VB exes** route to the .NET porter workspace (MAUI
  scaffold, WebView APK for CefSharp/WebView2 apps).
- Routing is driven by `openport.core.recognition` **before** any
  rejection path — a portable input never reaches the "unsupported
  input" error any more.

### Bug fixes (all verified by real Gradle builds)

- `openport.core.build.toolchain`: restored the missing `project_gradlew()`
  helper that `builder.py` imported — the package failed to import at all.
- `openport.core.build.manager`: restored the missing `run_build_autofix()`
  entry point expected by the builder surface.
- **WebView2 recognition misclassification fixed**: exes embedding the
  WebView2Loader API/strings (real apps, e.g. StudyAIHelper.exe) were
  rejected as "the loader DLL itself". Now only actual DLLs (or < 250 KB
  stubs) are treated as the helper; real apps fall through to porting.
- **Kotlin DSL syntax errors fixed** in generated native builds:
  `cppFlags "…"` / `arguments "…"` (Groovy syntax) → `cppFlags("…")` /
  `arguments("…")` — this alone broke every NDK project build.
- **Missing Material dependency fixed**: templates used
  `Theme.Material3.DayNight.NoActionBar` without
  `com.google.android.material:material` — AAPT resource linking failed.
- **Chaquopy template fixes**: missing `import java.util.Properties`,
  `setSrcDir` → `srcDir`, required `ndk.abiFilters`.
- **Conundrum (puzzledopia) port**: `java.util.Properties` inline
  reference in Gradle Kotlin DSL replaced with a top-level import; CRLF
  normalised.
- **GB emulator MainActivity**: nested-view `Context` type errors fixed
  with `this@MainActivity`.
- **fgen MainActivity**: `it` unresolved inside a no-arg click lambda —
  the `button()` helper now passes the `Button` to the handler.
- CLI report writing crashed on manifests containing `AnalysisResult`
  objects — results are now JSON-sanitised before dumping.
- Build-script deployment looked for `scripts/port_build.sh` (repo layout)
  instead of the packaged assets — generated projects were missing
  `build.sh`/`build.bat`; fixed to `openport/assets/build-scripts/`.

### Verified ports (built with real Gradle + NDK + Chaquopy)

| Exe | Engine | Result |
| --- | --- | --- |
| fgen.exe | native hud | debug + release APK, `libfgen.so` for 4 ABIs |
| Sova Gameboy Emulator - by Saket.exe | native gb | debug + release APK, `libgbengine.so` for 4 ABIs |
| SovaMC.exe | chaquopy | debug + release APK, full Python 3.12 runtime + pip deps |
| StudyAI.exe | webview2 | debug + release APK, URL recovered from the binary |
| Conundrum.exe | pywebview | debug + release APK, source fully recovered from the PKG archive |

### Tool & UX

- `doctor` command: machine self-diagnosis (JDK version, SDK/platform/NDK
  presence, Gradle wrapper assets).
- Logo: OpenPort logo (256/512 px + .ico) ships in `openport/assets/logo`.
- Every generated project passes a **verify-and-heal** pass
  (`openport.autodiagnose`): all required Gradle files checked for
  existence and non-emptiness; anything missing is rebuilt from package
  assets.

## v2.4.0 (2026-12-09)

- Native engine templates (hud / gb / console) with Choreographer-fed
  frame pacing HUD, full SM83/PPU Game Boy core, console replica.
- Icon recovery from PE resources into Android mipmaps.
- Original-exe embedding for reference under 8 MB.
- Per-port ANALYSIS.md / PORTING_PLAN.md / compatibility reports.

## v2.3.1 (2026-12-08)

The "no read errors, build always runs" hardening:

- The stream hang fixed — a grandchild holding the stdout pipe (the
  Gradle daemon) never blocks `run_streaming` forever; the watchdog
  returns after killing the process group.
- The Gradle backend invokes an ABSOLUTE wrapper path (relative
  `openport build <folder>` used to die with ENOENT).
- `manager.run_build_autofix` exists on the manager module (the facade
  and tests route/patch it there); `_detect_framework` returns the public
  4-tuple.
- `openport build <folder>` proceeds with the project's own wrapper even
  when no system Gradle exists anywhere.

## v2.3.0 (2026-12-08)

- Desktop GUI removed — the CLI is the product. Console shell bridge for
  Python ports with stdout/stdin wired to an on-device terminal view.
- Self-fixing build manager with streamed logs; keystore creation with
  random credentials (never literals).

## v2.2.1 (2026-12-09)

- Gradle wrapper shipped with every generated project (no system Gradle
  needed; `./gradlew` self-bootstraps Gradle 8.7).

## v2.2.0 (2026-12-09)

- Folder input: drop a folder of exes, OpenPort ports each one.
- Whole-PC app discovery (`openport scan`) over Downloads / Desktop /
  Documents / Music / Pictures / Videos.

## v2.1.2 (2026-12-09)

The "OpenPort itself is missing a package" fix.

- **The entire `openport.core.build` package ships again** — it was
  referenced by the facade, spec and tests but absent from the repo;
  every port that reached the build stage died with
  `ImportError: No module named 'openport.core.build'`. Rebuilt
  module-for-module; all build-contract tests pass.
- **Honest advice for broken installs** — internal `openport.*` import
  failures are classified as **Install** errors with real remedies
  (reinstall / rebuild the exe), not impossible `pip install` advice.
- **`openport doctor` self-check** of OpenPort's own subpackages.

## v2.1.1 (2026-12-09)

The "honest-90" scoring calibration.

- Compatibility scores now measure **port success**, not UI rework effort:
  unknown-UI apps base 50 → 90, tkinter 65 → 94, PyQt 55 → 92,
  pywebview 98 — a perfectly portable app reads 90+ instead of 52.
- Warning penalties recalibrated (clr/ctypes/multiprocessing/winreg no
  longer sink a portable app's score).

## v2.1.0 (2026-12-09)

The "find every app, port every packer" release.

- `openport scan`: a real disk scanner over every standard user folder
  (Windows Known Folders via `SHGetKnownFolderPath`, Linux XDG dirs,
  macOS layout).
- .NET, Go, native C/C++ porters: import-table forensics, NDK scaffolds,
  WebView APK for CEF apps. Recognition module with per-type guidance.

## v2.0.2 (2026-12-09)

- Report generation can never terminate the pipeline (locked-folder /
  full-disk safety): degrades to a placeholder file and logs.
- Format-string safety: templates mixing `{placeholders}` with raw
  braces (Kotlin/Gradle DSL, CSS, JSON) can never abort a port with
  `ValueError: Single '}' encountered in format string`.

## v2.0.1 (2026-12-08)

The "window closes after the banner" fix — and the 2.0 baseline:

- Bare `openport` opens the interactive wizard (a menu loop — the
  console never flashes and closes); `openport <app.exe>` is normalized
  to `openport port <app.exe>` before argparse sees it.
- Recognition for every input family in one scanner; v2 pipeline
  (analyze → extract → translate → generate → build → report).
