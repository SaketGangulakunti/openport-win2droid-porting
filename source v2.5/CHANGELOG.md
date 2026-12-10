# Changelog — OpenPort

All notable changes since version 2.0.1. Made by Saket Gangulakunti ·
OpenPort · Build Once. Play Anywhere.

## 2.5.0 (2026-12-10)

### Headline: every app type ports, every project builds with one command

- **Direct `port` command**: `python -m openport port <exe>` (or `build`)
  produces the **finished Android APK project** — no extra keywords, no
  wizard, no questions. The console shell that v2.3 removed is now fully
  replaced by this flow.
- **One-command builds**: every generated project ships `build.sh` /
  `build.bat`. They self-heal the environment: check JDK 17+, find
  (or auto-download) the Android SDK, write `local.properties`, accept
  licenses, install platform 35 if missing, build debug **and** release,
  and copy the APKs to `dist/`. Users only ever type `build`.
- **Signed release APKs with zero user setup**: the OpenPort release
  keystore now ships inside the tool (`openport/assets/keystore`) and is
  auto-deployed into every generated project with a portable
  `keystore.properties` (relative `storeFile`).

### Full coverage for the three exe families (no rejections)

- **Native C/C++ exes** port via the NDK engine templates (hud / gb /
  console engines); a native **WebView2 shell** app is now detected as an
  app (not the WebView2Loader runtime component itself) and ports to a
  complete WebView APK project, with the site URL recovered from the
  binary's UTF-16 strings.
- **Python apps** (PyInstaller 3.12 etc.) port through the extract →
  translate → generate pipeline: Chaquopy 15 with pip dependencies, or a
  WebView shell for pywebview apps.
- **.NET / C# / VB exes** route to the .NET porter workspace (MAUI
  scaffold, WebView APK for CefSharp/WebView2 apps).
- Routing is now driven by `openport.core.recognition` **before** any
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
  Dependency added to the native/NDK template.
- **Chaquopy template fixes**: missing `import java.util.Properties`
  (script-compilation error), `setSrcDir` → `srcDir` (unresolved
  reference), and required `ndk.abiFilters` (Python 3.12 supports
  arm64-v8a / x86_64 only).
- **Conundrum (puzzledopia) port**: `java.util.Properties` inline
  reference in Gradle Kotlin DSL — replaced with a top-level import;
  CRLF line endings normalised.
- **GB emulator MainActivity**: nested-view `Context` type errors
  (`LinearLayout` passed where `Context` expected) fixed with
  `this@MainActivity`.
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
- Logo: OpenPort logo (256/512 px + .ico) ships in
  `openport/assets/logo` and is reused across docs/ports.
- GUI removal completed: the v2.3 desktop GUI tree is deleted for good;
  the package now contains CLI + core only.
- Every generated project passes a **verify-and-heal** pass
  (`openport.autodiagnose`): all required Gradle files checked for
  existence and non-emptiness; anything missing is rebuilt from package
  assets (wrapper, scripts, keystore, build files).

## 2.4 (2026-12-09)

- Native engine templates (hud / gb / console) with Choreographer-fed
  frame pacing HUD, full SM83/PPU Game Boy core, console replica.
- Icon recovery from PE resources into Android mipmaps.
- Original-exe embedding for reference under 8 MB.
- Per-port ANALYSIS.md / PORTING_PLAN.md / compatibility reports.

## 2.3 (2026-12-08)

- Desktop GUI removed — the CLI is the product. Console shell bridge for
  Python ports with stdout/stdin wired to an on-device terminal view.
- Self-fixing build manager with streamed logs; keystore creation with
  random credentials (never literals).

## 2.2.1

- Gradle wrapper shipped with every generated project (no system Gradle
  needed; `./gradlew` self-bootstraps Gradle 8.7).

## 2.2

- Folder input: drop a folder of exes, OpenPort ports each one.

## 2.1

- .NET, Go, native C/C++ porters: import-table forensics, NDK scaffolds,
  WebView APK for CEF apps. Recognition module with per-type guidance.

## 2.0.2

- Report generation can never terminate the pipeline (locked-folder /
  full-disk safety): degrades to a placeholder file and logs.

## 2.0.1 → 2.0 (baseline)

- Recognition for every input family in one scanner; v2 pipeline
  (analyze → extract → translate → generate → build → report).
