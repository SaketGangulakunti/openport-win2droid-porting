"""OpenPort 2.0 command-line interface — elegant, zero-traceback, portable.

Every path is defensive: a failure is classified, explained, and turned into
an actionable hint — the user never sees a raw Python traceback.

Commands
--------
    openport <app>                auto-detect + port (the everyday command)
    openport                      interactive wizard (never flashes and closes)
    openport analyze <input>     score & findings only
    openport port <input>         full port (alias: convert)
    openport scan [folders]      find apps across Downloads / Desktop /
                                 Music / Pictures … (v2.1 — the fix for
                                 "didn't see exes in other folders")
    openport unity <game>         Unity porting flow
    openport electron <app>       Electron → WebView port
    openport dotnet <exe>         .NET/C# → MAUI scaffold + analysis (v2.1)
    openport native <exe>         C/C++/Go → NDK scaffold + forensics (v2.1)
    openport build <project>      gradle build a generated project
                                     (v2.3: self-fixing — failures are
                                     diagnosed, fixed and retried)
    openport validate <apk>       APK structure + signature check
    openport check <project>      generated project health check
    openport keystore [dir]       create a release keystore
    openport doctor                environment report
    openport manual                the full on-screen manual

The v2.0.1 console fix (issue: "window closes after the banner"):

* bare ``openport`` now opens the **interactive wizard** — a menu loop that
  stays open until the user quits, so a double-clicked EXE never flashes;
* ``openport <file>`` is normalized to ``openport port <file>`` BEFORE
  argparse sees it (previously "invalid choice: 'StudyAI.exe'" → instant
  close);
* when OpenPort owns its console (double-click / shortcut / ``start``),
  every exit path pauses with "Press Enter to close..." — the console stays
  readable. Launched from a real terminal (cmd / PowerShell / bash) it
  behaves like a normal CLI and does NOT pause.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from pathlib import Path

from openport import __author__, __slogan__, __version__
from openport.core.logging_setup import setup_logging

# ------------------------------------------------------------------ rich ui
try:
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.progress import (BarColumn, Progress, SpinnerColumn,
                               TextColumn, TimeElapsedColumn)
    from rich.table import Table
    from rich.text import Text
    RICH = True
except ImportError:                                     # pragma: no cover
    RICH = False

ACCENT = "#2563eb"
GOOD, WARN, BAD, MUTED = "green", "yellow", "red", "bright_black"

if RICH:
    console = Console()
else:                                                   # plain fallback
    console = None


def _print(txt: str, style: str = "") -> None:
    if RICH:
        console.print(Text(txt, style=style) if style else txt)
    else:
        print(txt)


def banner() -> None:
    if RICH:
        console.print(Panel.fit(
            f"[bold {ACCENT}]OpenPort[/bold {ACCENT}] — Build Once. Play Anywhere.",
            subtitle=f"[dim]v{__version__} · made by {__author__}[/dim]",
            border_style=ACCENT))
        console.print()
    else:
        print(f"OpenPort — {__slogan__}  v{__version__} by {__author__}\n")


# ------------------------------------------------------- console lifetime
# v2.0.1: the "window closes after the banner" fix.  On Windows, when the
# console was created FOR this process (double-click, shortcut, `start`),
# GetConsoleProcessList reports exactly one attached process — us.  Launched
# from cmd/PowerShell the shell shares the console and the count is 2+.

def _console_owned() -> bool:
    """True when this process owns the console it runs in (double-click)."""
    if sys.platform != "win32":
        return False
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return False
        import ctypes
        buf = (ctypes.c_uint * 8)()
        n = ctypes.windll.kernel32.GetConsoleProcessList(8, buf)
        return 0 < n <= 1          # 1 = only us; 2+ = launched from a shell
    except Exception:
        return False


def _ask_exit() -> bool:
    """Pause requested explicitly (--ask-exit / OPENPORT_ASK_EXIT=1)."""
    return bool(os.environ.get("OPENPORT_ASK_EXIT"))


def pause_before_exit(prompt: str = "") -> None:
    """Keep the window open when double-clicked (or --ask-exit).

    No-op when launched from a real terminal — power users are never
    annoyed by a pause in their pipelines and scripts.
    """
    if not (_console_owned() or _ask_exit()):
        return
    try:
        msg = prompt or ("\nPress Enter to close this window... "
                         "(made by Saket Gangulakunti · OpenPort)")
        input(msg)
    except (EOFError, OSError):
        pass


# ------------------------------------------------------------- pretty bits
def _print_analysis(result) -> None:
    if not RICH:
        print(f"score {result.score}% strategy {result.strategy.name}")
        return
    m = result.metadata
    table = Table.grid(padding=(0, 2))
    table.add_column(style="dim")
    table.add_column()
    table.add_row("Application", f"[bold]{m.product_name}[/]")
    table.add_row("File", f"{m.exe_path.name} ({m.file_size:,} bytes)")
    if m.sha256:
        table.add_row("SHA-256", m.sha256[:32] + "…")
    table.add_row("Packaging", f"{result.packaging.name} · {result.pyinstaller_version}")
    table.add_row("Python", result.python_version)
    table.add_row("Framework", result.framework.name)
    table.add_row("Entry", result.entry_point)
    table.add_row("Modules", str(len(result.modules)))
    console.print(Panel(table, title="Analysis", border_style=ACCENT))

    score = result.score
    color = GOOD if score >= 75 else (WARN if score >= 45 else BAD)
    console.print(f"  Android compatibility score : [{color} bold]{score}%[/{color} bold]")
    console.print(f"  Estimated success rate     : ~{result.success_rate}%")
    console.print(f"  Strategy                   : {result.strategy.name}\n")
    if result.findings:
        ftab = Table(box=None, pad_edge=False)
        ftab.add_column(justify="center", width=4)
        ftab.add_column("symbol", style="bold")
        ftab.add_column("detail")
        icon = {"SUPPORTED": f"[{GOOD}]✓", "WARNING": f"[{WARN}]!",
                "BLOCKER": f"[{BAD}]✗"}
        for f in result.findings:
            ftab.add_row(icon.get(f.severity.name, "•"),
                         f.symbol, f.detail[:100])
        console.print(Panel(ftab, title="Findings", border_style="dim"))


def _progress():
    if RICH:
        return Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
                         BarColumn(), TextColumn("{task.percentage:>3}%"),
                         TimeElapsedColumn(), console=console, transient=True)
    return None


def _stage_progress():
    """Pipeline progress printer for CLI converts."""
    import io
    import contextlib
    from openport.core.pipeline import convert as _convert

    return _convert


# ------------------------------------------------------------------ errors
class Failure:
    """Every error surfaced as a classified, actionable message."""

    def __init__(self, kind: str, message: str, hints: list[str] = ()):
        self.kind, self.message, self.hints = kind, message, list(hints)

    def show(self) -> int:
        if RICH:
            console.print(Panel(
                f"[bold]{self.message}[/]",
                subtitle=f"{self.kind}", border_style=BAD))
            for h in self.hints:
                console.print(f"  [dim]-[/] {h}")
        else:
            print(f"ERROR [{self.kind}]: {self.message}")
            for h in self.hints:
                print(f"  - {h}")
        return 2


def _classify_failure(exc: Exception, input_path: Path) -> Failure:
    """Turn any exception into an actionable Failure (never a traceback)."""
    from openport.core import recognition
    text = str(exc)
    low = text.lower()
    cls = type(exc).__name__
    if "No module named" in text:
        mod = text.split("'")[-2] if "'" in text else "?"
        # v2.1.1: a missing *internal* module (openport.*) means this
        # OpenPort install is broken/stale — pip cannot install a
        # submodule, so never advise `pip install openport.core.build`.
        if mod.split(".")[0] == "openport" or mod.startswith("openport."):
            return Failure(
                "Install",
                f"OpenPort's own module could not be loaded: {mod}.",
                ["Reinstall OpenPort from its folder:  pip install --force-reinstall .",
                 "If you are running the compiled OpenPort.exe, rebuild it with build_exe.bat (or download the latest release) — this is an OpenPort packaging bug, not a problem with the app you dropped.",
                 "Report it: github.com/saket-gangulakunti/openport/issues"])
        top = mod.split(".")[0]
        pkg = {"PIL": "Pillow", "Pillow": "Pillow"}.get(top, top)
        return Failure("Environment",
                       f"OpenPort itself is missing a package: {mod}.",
                       ["pip install " + ("pefile Pillow" if top == "pefile" else pkg),
                        "The app you dropped is fine — only OpenPort's environment needs this."])
    # v2.0.2: folder/file access errors — matched by errno, WinError and
    # class name (str(exc) alone never contains "PermissionError").
    access_markers = (
        cls in ("PermissionError", "AccessDenied", "FileNotFoundError"),
        "permission denied" in low, "access is denied" in low,
        "errno 13" in low, "winerror 5" in low,
        "being used by another process" in low,
        "device or resource busy" in low, "read-only file system" in low,
        "errno 5" in low.replace("[errno", "errno"), "sharing violation" in low,
    )
    if any(access_markers):
        hints = [
            "Close the app itself and any antivirus/Defender scan of it, then retry.",
            "Copy the EXE to a normal folder (Desktop / Downloads) — "
            "Program Files, OneDrive-synced and system folders can be locked.",
            "If the folder is protected, run the terminal as Administrator.",
        ]
        where = text.strip().splitlines()[0][:120] if text else cls
        return Failure("Windows folder / file access", where, hints)
    rec = recognition.recognize(input_path) if input_path and Path(input_path).exists() else None
    if rec is not None and rec.kind != recognition.PYINSTALLER and rec.hints:
        return Failure(f"Not portable: {rec.label}", rec.detail, rec.hints)
    return Failure("Pipeline", text.splitlines()[0] if text else cls,
                  ["Re-run with --verbose for the full log.",
                   "Report unknown failures: github.com/saket-gangulakunti/openport/issues"])


# ------------------------------------------------------------- commands
def cmd_auto(args) -> int:      # openport <app>
    path = Path(getattr(args, "input", None) or getattr(args, "exe", None))
    from openport.core import recognition
    rec = recognition.recognize(path)
    if RICH:
        console.print(Panel.fit(
            f"detected [bold]{rec.label}[/] · portable: "
            f"{'[green]yes[/]' if rec.portable else '[red]no[/]'}",
            border_style=ACCENT, title=str(path.name)))
    if not rec.portable:
        return Failure(f"{rec.label}", rec.detail, rec.hints).show()
    if rec.kind in (recognition.PYINSTALLER, recognition.PY2EXE,
                    recognition.CXFREEZE, recognition.ZIPAPP):
        return _run_python_port(path, build=args.build)
    if rec.kind == recognition.ELECTRON:
        return cmd_electron_wrapper(path)
    if rec.kind == recognition.UNITY:
        return cmd_unity_wrapper(path)
    if rec.kind == recognition.DOTNET:
        return cmd_dotnet_wrapper(path)
    if rec.kind in (recognition.MSVC_NATIVE, recognition.GO):
        return cmd_native_wrapper(path)
    return Failure("Unknown", rec.detail, rec.hints).show()


def _run_python_port(path: Path, build: bool = False) -> int:
    from openport.core import pipeline
    out = Path("openport-output") / path.stem
    prog = _progress()
    try:
        if prog:
            with prog:
                task = prog.add_task("porting", total=100)
                def _pct(stage, pct, msg):
                    prog.update(task, completed=pct)
                    prog.tasks[task].description = f"[dim]{stage}[/] {msg[:40]}"
                manifest = pipeline.convert(path, out, progress=_pct, do_build=build)
        else:
            manifest = pipeline.convert(path, out, do_build=build)
    except Exception as exc:
        return _classify_failure(exc, path).show()
    _print_analysis(manifest["analysis"])
    _print(f"  Project     : {manifest['project_dir']}")
    _print(f"  Recovered   : {manifest['extracted_dir']}")
    if manifest.get("apk"):
        _print(f"  APK         : {manifest['apk']} ({manifest.get('apk_size')} bytes)",
               GOOD)
    elif build:
        _print("  APK         : not built (see BUILD.md in the project)", WARN)
    _print(f"  Reports     : {manifest['reports']['html']}")
    _print(f"  Duration    : {manifest['duration_s']}s")
    return 0


def cmd_analyze(args) -> int:
    path = Path(args.input)
    from openport.core import recognition
    rec = recognition.recognize(path)
    if rec.kind in (recognition.PY2EXE, recognition.CXFREEZE, recognition.ZIPAPP):
        from openport.core import packagers
        reader = {recognition.PY2EXE: packagers.read_py2exe,
                  recognition.CXFREEZE: packagers.read_cxfreeze,
                  recognition.ZIPAPP: packagers.read_zipapp}[rec.kind]
        try:
            result = packagers.assess(reader(path), path)
        except Exception as exc:
            return _classify_failure(exc, path).show()
        _print_analysis(result)
        return 0
    if rec.kind != recognition.PYINSTALLER:
        return Failure(rec.label, rec.detail, rec.hints).show()
    from openport.core import pipeline
    try:
        result = pipeline.analyze(path)
    except Exception as exc:
        return _classify_failure(exc, path).show()
    _print_analysis(result)
    if args.out:
        from openport.core.reports import write_reports
        paths = write_reports(result, Path(args.out) / "reports")
        _print(f"  reports     : {', '.join(str(p) for p in paths.values())}")
    return 0


def cmd_convert(args) -> int:   # port/convert are synonyms
    # v2.1: `port` now auto-detects first (the documented "everyday
    # command" promise): Python families run the v1 pipeline, Electron /
    # Unity / .NET / native route to their v2.1 porters.
    return cmd_auto(args)


def cmd_unity_wrapper(path: Path) -> int:
    from openport.core.porters import unity
    out = Path("openport-output") / f"{path.stem}"
    try:
        info = unity.port_unity(path, out)
    except Exception as exc:
        return _classify_failure(exc, path).show()
    if RICH:
        t = Table.grid(padding=(0, 2))
        t.add_column(style="dim"); t.add_column()
        t.add_row("Game", f"[bold]{info['app']}[/]")
        t.add_row("Unity version", info["unity_version"])
        t.add_row("Scripting backend", info["backend"])
        t.add_row("Data files", str(info["files"]))
        t.add_row("Scenes", str(info["scenes"]))
        t.add_row("StreamingAssets", str(info["streaming_assets"]))
        t.add_row("Deep-extracted assets", str(info["extracted_assets"]))
        console.print(Panel(t, title="Unity porting workspace", border_style=ACCENT))
    if info["webgl_project"]:
        _print(f"  WebGL build detected — real APK project: {info['webgl_project']}", GOOD)
        _print("    gradle assembleDebug inside it → installable APK")
    _print(f"  Workspace   : {info['workspace']}")
    _print(f"  Read next    : {info['workspace']}/PORTING_PLAN.md")
    _print(f"  Duration    : {info['duration_s']}s")
    return 0


def cmd_electron_wrapper(path: Path) -> int:
    from openport.core.porters import electron
    out = Path("openport-output") / f"{path.stem}"
    try:
        info = electron.port_electron(path, out)
    except Exception as exc:
        return _classify_failure(exc, path).show()
    _print(f"  App         : {info['app']}", GOOD)
    _print(f"  Payload     : {info['payload_files']} web files (entry: {info['index']})")
    _print(f"  Project     : {info['project_dir']}")
    _print("  Build it    : gradle assembleDebug  → app-debug.apk")
    _print(f"  Duration    : {info['duration_s']}s")
    return 0


def cmd_unity(args) -> int:
    return cmd_unity_wrapper(Path(args.game))


def cmd_electron(args) -> int:
    return cmd_electron_wrapper(Path(args.app))


# ----------------------------------------------------- v2.1 scan / dotnet / native
def _scan_folders(args) -> list[str]:
    if args.folders:
        return list(args.folders)
    return []                      # None → discovery.user_folders() default


def cmd_scan(args) -> int:
    """`openport scan` — the fix for "it didn't see exes in Downloads /
    Desktop / Music / Pictures / …": enumerate every standard user folder,
    sniff each candidate, and print a ranked, actionable table."""
    from openport.core import discovery

    folders_arg = _scan_folders(args)
    if RICH:
        console.print(Panel.fit(
            f"[bold]Scanning your folders…[/] "
            f"({'deep — up to 4 levels' if args.deep else 'quick — 2 levels'})",
            border_style=ACCENT))
    try:
        apps = discovery.scan(folders=folders_arg or None, deep=args.deep,
                              sniff_full=args.full)
    except Exception as exc:
        return _classify_failure(exc, Path(".")).show()

    if not apps:
        _print("No portable apps found in the standard user folders.", WARN)
        _print("  Try a deeper pass:  openport scan --deep", MUTED)
        _print("  Or point me at a folder:  openport scan \"D:\\MyApps\"", MUTED)
        return 0
    if args.json:
        import json as _json
        print(_json.dumps([
            {"path": str(a.path), "kind": a.kind, "label": a.label,
             "portable": a.portable, "size": a.size, "folder": a.folder}
            for a in apps], indent=2))
        return 0
    if RICH:
        t = Table(title=f"Apps found on this PC ({len(apps)}) — best first",
                  border_style=ACCENT)
        t.add_column("#", justify="right")
        t.add_column("App")
        t.add_column("Type")
        t.add_column("Folder")
        t.add_column("Size", justify="right")
        t.add_column("Port", justify="center")
        for i, a in enumerate(apps[:40], 1):
            t.add_row(str(i), a.path.name, a.label, a.folder,
                      f"{a.size / 1024 / 1024:.1f} MB" if a.size > 1024 * 1024
                      else f"{a.size // 1024} KB",
                      f"[{GOOD}]✓" if a.portable else f"[{WARN}]~")
        console.print(t)
        if len(apps) > 40:
            console.print(f"  …and {len(apps) - 40} more — use --json for the full list",
                          style="dim")
        console.print()
        console.print(Panel(
            "Port any of them:\n"
            f"  openport port \"{apps[0].path}\"       (auto-detect + port)\n"
            "  openport scan --deep                   (4 levels deep)\n"
            "  openport scan --json                   (machine-readable)",
            border_style="dim"))
    else:
        for i, a in enumerate(apps, 1):
            print(f"{i:3d}. {a.path}  [{a.label}] {a.size // 1024} KB")
    if args.port:
        choice = _wizard_input("port which", default="1").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(apps):
            target = apps[int(choice) - 1].path
            return cmd_auto(argparse.Namespace(input=str(target), build=False))
    return 0


def cmd_dotnet_wrapper(path: Path) -> int:
    from openport.core.porters import dotnet
    out = Path("openport-output") / f"{path.stem}"
    try:
        info = dotnet.port_dotnet(path, out)
    except Exception as exc:
        return _classify_failure(exc, path).show()
    if RICH:
        t = Table.grid(padding=(0, 2))
        t.add_column(style="dim"); t.add_column()
        t.add_row("App", f"[bold]{info['app']}[/]")
        t.add_row("Assembly", info["assembly"])
        t.add_row("Runtime", info["runtime"])
        t.add_row("Framework", info["framework"])
        t.add_row("References", ", ".join(info["references"]) or "—")
        t.add_row("Icons recovered", str(info["icons_recovered"]))
        console.print(Panel(t, title=".NET porting workspace", border_style=ACCENT))
    if info["webview_project"]:
        _print(f"  Webview app → real APK project: {info['webview_project']}", GOOD)
        _print("    gradle assembleDebug inside it → installable APK")
    _print(f"  MAUI scaffold  : {info['maui_scaffold']}")
    _print("    dotnet build -t:android inside it → APK (with .NET SDK 8+)")
    _print(f"  Read next      : {info['workspace']}/PORTING_PLAN.md")
    _print(f"  Duration       : {info['duration_s']}s")
    return 0


def cmd_native_wrapper(path: Path) -> int:
    from openport.core.porters import native as native_porter
    out = Path("openport-output") / f"{path.stem}"
    try:
        info = native_porter.port_native(path, out)
    except Exception as exc:
        return _classify_failure(exc, path).show()
    if RICH:
        t = Table.grid(padding=(0, 2))
        t.add_column(style="dim"); t.add_column()
        t.add_row("App", f"[bold]{info['app']}[/]")
        t.add_row("Machine", info["machine"])
        t.add_row("Imports", ", ".join(info["imports"]) or "—")
        t.add_row("Frameworks", ", ".join(info["frameworks"]) or "—")
        t.add_row("Icons recovered", str(info["icons_recovered"]))
        console.print(Panel(t, title="Native porting workspace", border_style=ACCENT))
    if info["webview_project"]:
        _print(f"  CEF app → real APK project: {info['webview_project']}", GOOD)
        _print("    gradle assembleDebug inside it → installable APK")
    _print(f"  NDK scaffold   : {info['ndk_scaffold']}")
    _print("    build.sh / gradle assembleDebug inside it → APK with JNI bridge")
    _print(f"  Read next      : {info['workspace']}/PORTING_PLAN.md")
    _print(f"  Duration       : {info['duration_s']}s")
    return 0


def cmd_dotnet(args) -> int:
    return cmd_dotnet_wrapper(Path(args.exe))


def cmd_native(args) -> int:
    return cmd_native_wrapper(Path(args.exe))


def cmd_doctor(args) -> int:   # environment report
    import importlib.util as _u
    checks = []
    def chk(name, ok, detail="", hint=""):
        checks.append((name, bool(ok), detail, hint))
    chk("Python 3.10+", sys.version_info >= (3, 10), sys.version.split()[0])
    for mod, pretty in (("pefile", "pefile (PE analysis)"),
                        ("PIL", "Pillow (icons)"),
                        ("rich", "rich (this UI)")):
        chk(pretty, _u.find_spec(mod) is not None,
            "", "pip install " + (mod if mod != "PIL" else "Pillow"))
    # v2.1.1: self-check — OpenPort's own subpackages must import, so a
    # broken install is caught by `openport doctor` BEFORE it bites
    # mid-port ("missing a package: openport.core.build" on the user's
    # app, when the app itself was perfectly fine).
    for sub in ("openport.core.build",
                "openport.core.build.apk",
                "openport.core.porters",
                "openport.core.recognition",
                "openport.core.packagers",
                "openport.core.discovery"):
        pretty = f"{sub} (self-check)"
        ok = _u.find_spec(sub) is not None
        chk(pretty, ok, "",
            "reinstall OpenPort:  pip install --force-reinstall ."
            if not ok else "")
    for tool in ("keytool", "gradle", "java", "apksigner"):
        chk(tool, shutil.which(tool) is not None, shutil.which(tool) or "",
            "install JDK / Android build tools")
    import os
    ah = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    chk("ANDROID_HOME", bool(ah), ah or "",
        "install Android Studio / cmdline-tools and set ANDROID_HOME")
    if ah:
        bt = sorted(Path(ah).glob("build-tools/*"))
        chk("build-tools", bool(bt), f"{len(bt)} version(s)")
    if RICH:
        t = Table(title="OpenPort doctor — environment", border_style=ACCENT)
        t.add_column(""); t.add_column("status", justify="center"); t.add_column("detail")
        for name, ok, detail, hint in checks:
            t.add_row(name, f"[{GOOD}]✓" if ok else f"[{BAD}]✗", detail or
                      (hint if not ok else ""))
        console.print(t)
    else:
        for name, ok, detail, hint in checks:
            print(("OK " if ok else "MISSING ") + name, detail)
    missing = [c for c in checks if not c[1]]
    if RICH and missing:
        console.print(Panel(
            "Optional fixes:\n" + "\n".join(f"  • {m[3]}" for m in missing if m[3]),
            border_style=WARN))
    return 0


def cmd_manual(args) -> int:   # full on-screen manual
    manual = Path(__file__).parent.parent / "docs" / "MANUAL.md"
    if not manual.exists():     # inside a compiled exe
        manual = Path.home() / ".openport" / "MANUAL.md"
    if not manual.exists():
        _print("Manual not found — see https://github.com/saket-gangulakunti/openport#manual", WARN)
        return 1
    text = manual.read_text(encoding="utf-8")
    if RICH:
        with console.pager():
            console.print(Markdown(text))
    else:
        print(text)
    return 0


def cmd_build(args) -> int:
    """`openport build` — v2.3: the *self-fixing* build.

    Failures are diagnosed against the known-cause table (autofix.py),
    the fix is applied (local.properties, JVM cap, --no-daemon, license
    accept, SDK platform install / level lowering, wrapper bump, …) and
    the build retried automatically — up to 6 attempts.  Pass
    ``--no-autofix`` for the plain single-shot behaviour.
    """
    from openport.core import builder
    project = Path(args.project)
    if not project.is_dir():
        return Failure("Project folder", f"{project} is not a folder.",
                       ["Point me at a generated project: openport build <folder>"]).show()
    status = builder.toolchain_status()
    # v2.3.1 fix: every OpenPort-generated Gradle project ships its own
    # wrapper — `openport build <folder>` must run even on machines with
    # NO system Gradle at all (the wrapper downloads Gradle on first use,
    # and BuildManager promotes it into the fallback chain itself).
    project_has_wrapper = builder.project_gradlew(project) is not None
    if not (status.get("gradle") or status.get("studio_gradle")
            or status.get("buildozer") or project_has_wrapper):
        return Failure("No build backend",
                       "No usable Android build backend (gradle / Android Studio / buildozer).",
                       ["Install Gradle 8.7+ and the Android SDK, set ANDROID_HOME.",
                        "Generated projects ship gradlew — build from inside the project.",
                        "Full guide: openport manual → 'Building the APK'"]).show()
    if project_has_wrapper and not (status.get("gradle")
                                    or status.get("studio_gradle")):
        _print("  backend  : project gradlew (no system Gradle — the wrapper "
               "downloads Gradle itself on first use)", MUTED)

    build_type = getattr(args, "type", "debug") or "debug"
    auto_fix = not getattr(args, "no_autofix", False)

    def _line(line: str) -> None:
        if args.verbose:
            _print(f"    | {line}", MUTED)

    if auto_fix:
        _print(f"  mode     : self-fixing build ({build_type}, up to 6 attempts)",
               ACCENT if RICH else GOOD)
    result = builder.run_build(project, on_line=_line, build_type=build_type,
                               auto_fix=auto_fix,
                               on_fix=(lambda n: _print(f"  autofix · {n}", WARN))
                               if auto_fix else None)
    ok = result.success
    if RICH:
        t = Table.grid(padding=(0, 2))
        t.add_column(style="dim"); t.add_column()
        t.add_row("backend", result.backend or "?")
        t.add_row("attempts", str(getattr(result, "attempts", 1)))
        if result.autofixes:
            t.add_row("fixes applied", f"{len(result.autofixes)}")
        if result.apk_path:
            t.add_row("apk", str(result.apk_path))
            t.add_row("size", result.human_size)
            t.add_row("signed", str(result.signed) + f" ({result.signing_scheme or 'none'})")
            t.add_row("package", f"{result.package_name} {result.version_name} "
                                 f"({result.version_code}) sdk {result.min_sdk}/{result.target_sdk}")
        console.print(Panel(t, title="Build " + ("succeeded" if ok else "failed"),
                           border_style=GOOD if ok else BAD))
    else:
        _print(f"  backend  : {result.backend or '?'}   attempts: "
               f"{getattr(result, 'attempts', 1)}", MUTED)
        if result.apk_path:
            _print(f"  apk      : {result.apk_path} ({result.human_size})")
    for note in getattr(result, "autofixes", []):
        _print(f"  fix · {note}", WARN)
    if not ok:
        _print(result.stderr_tail[-2000:], BAD)
        if auto_fix and not getattr(result, "autofixes", []):
            _print("  (no known fixable pattern matched — see the log above; "
                   "run with --verbose for every line)", MUTED)
        return 1
    return 0


def cmd_check(args) -> int:
    """`openport check <project>` — validate a generated project folder."""
    from openport.core.validator import validate_project
    report = validate_project(Path(args.project))
    if RICH:
        t = Table(title=f"Project check — {Path(args.project).name} "
                         f"({report.kind}, {'OK' if report.ok else 'FAILED'})",
                  border_style=ACCENT if report.ok else BAD)
        t.add_column("check")
        t.add_column("ok", justify="center")
        t.add_column("detail")
        for c in report.checks:
            t.add_row(c.name, f"[{GOOD if c.ok else BAD}]✓" if c.ok else f"[{BAD}]✗",
                      c.detail if not c.ok else c.detail)
        console.print(t)
    else:
        for c in report.checks:
            print(("OK  " if c.ok else "FAIL") + " " + c.name + (" — " + c.detail if not c.ok else ""))
    passed = sum(1 for c in report.checks if c.ok)
    _print(f"{passed}/{len(report.checks)} checks passed", GOOD if report.ok else WARN)
    return 0 if report.ok else 1


def cmd_validate(args) -> int:
    from openport.core.build.apk import validate_apk
    from openport.core.build.toolchain import toolchain
    try:
        val = validate_apk(Path(args.apk), toolchain())
    except Exception as exc:
        return Failure("APK unreadable", str(exc)).show()
    if RICH:
        t = Table(title=f"APK validation — {Path(args.apk).name}", border_style=ACCENT)
        t.add_column("check"); t.add_column("ok", justify="center"); t.add_column("detail")
        for c in val.checks:
            t.add_row(c.name, f"[{GOOD}]✓" if c.ok else f"[{BAD}]✗", c.detail)
        console.print(t)
    else:
        for c in val.checks:
            print(("OK " if c.ok else "FAIL ") + c.name, c.detail)
    return 0 if val.ok else 1


def cmd_keystore(args) -> int:
    from openport.core import builder
    try:
        path = builder.create_keystore(Path(args.dir))
    except Exception as exc:
        return Failure("Keystore", str(exc), ["Install a JDK (keytool ships with it)."]).show()
    _print(f"  keystore : {path}", GOOD)
    _print(f"  creds    : {Path(args.dir) / 'keystore.properties'}")
    return 0


# ------------------------------------------------------------------ wizard
# v2.0.1: bare `openport` opens a menu that loops until quit — a
# double-clicked console app never flashes and closes.

def _wizard_input(prompt: str, default: str = "") -> str:
    if RICH:
        from rich.prompt import Prompt
        return Prompt.ask(prompt, default=default or None, show_default=bool(default))
    try:
        return input(f"{prompt}: ") or default
    except EOFError:
        return ""


# Known Windows system / runtime / vendor binaries that are never the user's
# app — filtered from the wizard's quick-pick list so it reads like an app
# list, not a driver dump (v2.0.2).
_SYSTEMISH_RE = re.compile(
    r"(?i)^(setup|install\w*|unins\d+|uninstall|update\w*|upgrade\w*|patch\w*|"
    r"driver\w*|dpinst|devcon|elevation|crashpad\w*|\w*helper|\w*helper\.\w+|"
    r"vc_?redist(\.x\d+)?|dxsetup|dotnet\w*|mkshext|\w*runtimebroker|"
    r"webview2loader|msedgewebview\w*|sqlite3|7z(\.exe)?|ffmpeg|"
    r"uninstall|hfspatcher|nvcontainer|geforcenow|opus|gcc\w*|ld\.exe|"
    r"makeexe|vimt|reg|regedit|schtasks|wscript|cscript|miprousoc|"
    r"msiexec|smartscreen|dllhost|conhost|dwm|csrss|winlogon|services|"
    r"taskhost\w*|runtime|redist|python\d*)\b"
)


def _wizard_candidates() -> list[tuple[Path, str]]:
    """Portable apps sitting in the current folder, best-first.

    v2.0.2: system / driver / installer-looking EXEs are filtered out, and
    each candidate is sniffed for the PyInstaller cookie (last 256 KiB) so
    real Python apps sort first with a label.  No more listing the entire
    drivers folder as if every stub was portable.
    """
    from openport.core.extractor import MAGIC as _MEI

    exts = (".exe", ".zip", ".pyz", ".py")
    skip = {"openport", "python", "pythonw"}
    scored: list[tuple[int, Path, str]] = []
    for p in sorted(Path(".").iterdir()):
        if not p.is_file() or p.suffix.lower() not in exts or p.stem.lower() in skip:
            continue
        if _SYSTEMISH_RE.search(p.name):
            continue          # setup / driver / runtime stubs — never the app
        try:
            size = p.stat().st_size
        except OSError:
            continue
        label = ""
        rank = 2
        if size > 2_000_000:                      # worth a cookie sniff
            try:
                with p.open("rb") as fh:
                    fh.seek(max(0, size - 262_144))
                    if _MEI in fh.read():
                        label = "PyInstaller"
                        rank = 0
            except OSError:
                pass
        if not label:
            label = "zipapp" if p.suffix.lower() == ".pyz" else "app"
        scored.append((rank, p, label))
    scored.sort(key=lambda t: (t[0], t[1].name.lower()))
    return [(p, label) for _rank, p, label in scored]


def _wizard_pick(action: str) -> Path | None:
    """Choose an app: numbered list of local candidates, or a typed path."""
    cands = _wizard_candidates()
    if cands:
        _print("Apps found in this folder (system & driver EXEs filtered out):", MUTED)
        for i, (c, label) in enumerate(cands[:15], 1):
            try:
                kb = c.stat().st_size // 1024
            except OSError:
                kb = 0
            marker = f"[{GOOD}]{label}[/]" if RICH else f"{label}"
            _print(f"  [{i}] {c.name}  ({kb:,} KB · {marker})")
        if len(cands) > 15:
            _print(f"  …and {len(cands) - 15} more — type a path to reach them", MUTED)
        _print(f"  [p] type a path to another {action} target")
        choice = _wizard_input(f"{action} which", default="1").strip().lower()
        if choice in ("q", "quit", "exit", ""):
            return None
        if choice in ("p", "path"):
            pass
        elif choice.isdigit() and 1 <= int(choice) <= min(len(cands), 15):
            return cands[int(choice) - 1][0]
    typed = _wizard_input(f"path to {action} (Enter = back)").strip().strip('"')
    if not typed:
        return None
    path = Path(typed)
    if not path.exists():
        _print(f"not found: {path}", BAD)
        return None
    return path


def _wizard_scan_pick(action: str) -> Path | None:
    """v2.1: pick from a *whole-PC* scan — the fix for apps that live in
    Downloads / Desktop / Music / Pictures instead of the current folder."""
    from openport.core import discovery
    _print("Scanning your user folders (Downloads · Desktop · Documents · Music · Pictures · Videos …)", MUTED)
    try:
        apps = discovery.scan()
    except Exception as exc:
        _print(f"scan failed: {exc}", BAD)
        return None
    if not apps:
        _print("No apps found in the standard folders.", WARN)
        _print("  Tip: `openport scan --deep` searches 4 levels deep.", MUTED)
        return _wizard_pick(action)      # fall back to current-folder pick
    _print(f"Found {len(apps)} app(s) — best port candidates first:", MUTED)
    for i, a in enumerate(apps[:25], 1):
        marker = f"[{GOOD}]{a.label}[/]" if RICH else a.label
        try:
            kb = a.size // 1024
        except OSError:
            kb = 0
        _print(f"  [{i}] {a.path}  ({kb:,} KB · {marker} · {a.folder})")
    if len(apps) > 25:
        _print(f"  …and {len(apps) - 25} more — use `openport scan --deep`", MUTED)
    _print(f"  [p] type a path to another {action} target")
    choice = _wizard_input(f"{action} which", default="1").strip().lower()
    if choice in ("q", "quit", "exit", ""):
        return None
    if choice in ("p", "path"):
        pass
    elif choice.isdigit() and 1 <= int(choice) <= min(len(apps), 25):
        return apps[int(choice) - 1].path
    typed = _wizard_input(f"path to {action} (Enter = back)").strip().strip('"')
    if not typed:
        return None
    path = Path(typed)
    if not path.exists():
        _print(f"not found: {path}", BAD)
        return None
    return path


def _wizard() -> int:
    import argparse as _ap

    if not (sys.stdin and sys.stdin.isatty()) and not os.environ.get("OPENPORT_WIZARD"):
        # piped / non-interactive launch (CI, `openport < file`): behave
        # like the old help print instead of hanging on a menu.
        return _wizard_help()

    while True:
        if RICH:
            menu = Table.grid(padding=(0, 2))
            menu.add_column(style=f"bold {ACCENT}", width=6)
            menu.add_column()
            menu.add_row(" 1", "Port an app now        (auto-detects PyInstaller / Electron / Unity …)")
            menu.add_row(" 2", "Find apps on this PC    (scans Downloads / Desktop / Music …)")
            menu.add_row(" 3", "Analyze an app          (score & findings only)")
            menu.add_row(" 4", "Doctor                  (check this PC's build environment)")
            menu.add_row(" 5", "Manual                  (the full OpenPort manual)")
            menu.add_row(" q", "Quit")
            console.print(Panel(menu, title="OpenPort wizard", border_style=ACCENT,
                                subtitle=f"[dim]v{__version__} · made by {__author__}[/dim]"))
        else:
            print("OpenPort wizard — 1 port · 2 find apps · 3 analyze · 4 doctor · 5 manual · q quit")
        choice = _wizard_input("choice", default="q").strip().lower()

        if choice in ("q", "quit", "exit", ""):
            _print("bye — Build Once. Play Anywhere.", MUTED)
            return 0
        if choice == "1":
            target = _wizard_pick("port")
            if target:
                cmd_auto(_ap.Namespace(input=str(target), build=False))
                _wizard_pause_between_actions()
        elif choice == "2":
            target = _wizard_scan_pick("port")
            if target:
                cmd_auto(_ap.Namespace(input=str(target), build=False))
                _wizard_pause_between_actions()
        elif choice == "3":
            target = _wizard_pick("analyze")
            if target:
                cmd_analyze(_ap.Namespace(input=str(target), out=""))
                _wizard_pause_between_actions()
        elif choice == "4":
            cmd_doctor(_ap.Namespace())
            _wizard_pause_between_actions()
        elif choice == "5":
            cmd_manual(_ap.Namespace())
            _wizard_pause_between_actions()
        else:
            _print("unknown choice — 1..5 or q", WARN)


def _wizard_pause_between_actions() -> None:
    try:
        input("\n[Enter] back to the menu  ·  or Ctrl+C to quit: ")
    except (EOFError, KeyboardInterrupt):
        pass


def _wizard_help() -> int:
    parser = build_parser()
    parser.print_help()
    if RICH:
        console.print("\n[dim]start here:[/] openport wizard   ·   openport <app.exe>   ·   "
                     "openport doctor   ·   openport manual")
    return 0


# ------------------------------------------------------------------ parser
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="openport",
        description=f"OpenPort — port Windows apps to Android. {__slogan__}. "
                    f"Made by {__author__}.")
    parser.add_argument("--version", action="version",
                        version=f"openport {__version__} — made by {__author__}")
    parser.add_argument("--no-banner", action="store_true", help="skip the banner")
    parser.add_argument("--ask-exit", action="store_true",
                        help="always pause before closing the console (default when "
                             "double-clicked; set OPENPORT_ASK_EXIT=1 to force)")
    sub = parser.add_subparsers(dest="cmd")

    p = sub.add_parser("wizard", help="interactive wizard (same as bare `openport`)")
    p.set_defaults(func=lambda a: _wizard())

    p = sub.add_parser("port", help="port an app to Android (auto-detects the packer)")
    p.add_argument("exe")
    p.add_argument("--build", action="store_true", help="also run the Gradle build")
    p.set_defaults(func=cmd_convert)

    p = sub.add_parser("analyze", help="score Android compatibility without porting")
    p.add_argument("input")
    p.add_argument("--out", default="")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("convert", help="alias of `port`")
    p.add_argument("exe")
    p.add_argument("--build", action="store_true")
    p.set_defaults(func=cmd_convert)

    p = sub.add_parser("unity", help="Unity game → porting workspace / WebGL APK")
    p.add_argument("game")
    p.set_defaults(func=cmd_unity)

    p = sub.add_parser("electron", help="Electron app → Android WebView project")
    p.add_argument("app")
    p.set_defaults(func=cmd_electron)

    p = sub.add_parser("scan", help="find apps in Downloads / Desktop / Music / … folders")
    p.add_argument("folders", nargs="*",
                   help="specific folders (default: all standard user folders)")
    p.add_argument("--deep", action="store_true",
                   help="search up to 4 levels deep (slower, finds more)")
    p.add_argument("--full", action="store_true",
                   help="run the full recognizer on every candidate (slower)")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--port", action="store_true",
                   help="after scanning, pick an app from the list to port")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("dotnet", help=".NET/C#/VB EXE → MAUI scaffold + analysis")
    p.add_argument("exe")
    p.set_defaults(func=cmd_dotnet)

    p = sub.add_parser("native", help="C/C++/Go EXE → NDK scaffold + forensics")
    p.add_argument("exe")
    p.set_defaults(func=cmd_native)

    p = sub.add_parser("build", help="build a generated Android project "
                                     "(self-fixing: failures are fixed + retried)")
    p.add_argument("project")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--type", choices=("debug", "release"), default="debug",
                  help="assembleDebug (default) or assembleRelease")
    p.add_argument("--no-autofix", dest="no_autofix", action="store_true",
                   help="plain single-shot build (no diagnose/fix/retry)")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("validate", help="validate an APK (structure + signature)")
    p.add_argument("apk")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("check", help="check a generated project folder (structure + wiring)")
    p.add_argument("project")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("keystore", help="create a release keystore + properties")
    p.add_argument("dir", nargs="?", default="keystore")
    p.set_defaults(func=cmd_keystore)

    p = sub.add_parser("doctor", help="environment report")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("manual", help="read the full OpenPort manual")
    p.set_defaults(func=cmd_manual)
    return parser


# ------------------------------------------------------------- dispatch
_SUBCOMMANDS = {"port", "analyze", "convert", "unity", "electron", "build",
                "validate", "keystore", "doctor", "manual", "wizard",
                "scan", "dotnet", "native", "check"}


_PARENT_FLAGS = {"--no-banner", "--ask-exit", "--version"}


def _normalize(argv: list[str]) -> list[str]:
    """Make `openport <app.exe>` mean `openport port <app.exe>`.

    v2.0.1 fix: argparse used to reject a bare file argument with
    "invalid choice: 'StudyAI.exe'" and exit(2) — the console closed
    before the message could be read.  Now any first token that is neither
    a known subcommand nor a flag, but IS an existing file, is dispatched
    to `port`.

    Also hoists parent-level flags (``--no-banner`` …) in front of the
    subcommand so both ``openport --no-banner doctor`` and
    ``openport doctor --no-banner`` parse — argparse only accepts parent
    flags before the subcommand.
    """
    argv = list(argv)
    if not argv:
        return argv
    parent = [a for a in argv if a in _PARENT_FLAGS]
    rest = [a for a in argv if a not in _PARENT_FLAGS]
    tokens = [a for a in rest if not a.startswith("-")]   # NOTE: only `-`
    # is an argparse flag; absolute paths like /home/x or C:\x are tokens.
    if tokens and tokens[0] not in _SUBCOMMANDS and Path(tokens[0]).is_file():
        return parent + ["port"] + rest
    return parent + rest if parent else argv


def main(argv: list[str] | None = None) -> int:
    raw = sys.argv[1:] if argv is None else list(argv)
    raw = _normalize(raw)
    parser = build_parser()
    args = parser.parse_args(raw)
    if not args.no_banner:
        banner()
    rc = 0
    try:
        if args.cmd is None:
            # bare `openport` — the interactive wizard (v2.0.1): a menu
            # loop, so a double-clicked console never flashes and closes.
            rc = _wizard()
        else:
            rc = args.func(args)
    except KeyboardInterrupt:
        _print("interrupted", MUTED)
        rc = 130
    except Exception as exc:                     # absolute last resort
        rc = _classify_failure(exc, Path(getattr(args, "exe", None)
                                         or getattr(args, "input", ".")
                                         or ".")).show()
    finally:
        pause_before_exit()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
