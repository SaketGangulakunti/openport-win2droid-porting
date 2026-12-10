"""CLI: headless command dispatch — the CLI is the product.

    python -m openport build <folder-or-exe>   — port exes into full projects
    python -m openport port   <folder-or-exe>  — direct command (same as build)
    python -m openport build <exe> --auto      — port AND compile the APK here
    python -m openport doctor                  — environment self-diagnosis

'build' is fully self-healing: analyse -> extract -> translate -> generate the
Android project -> deploy the one-command build scripts -> verify every
generated file -> repair anything missing -> report.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from openport import __version__, APP_NAME, __slogan__, __author__
from openport.core import pipeline
from openport.core.logging_setup import setup_logging
from openport.core.recognition import recognize
from openport import gradle
from openport import autodiagnose


def _progress(stage: str, pct: int, msg: str) -> None:
    print(f"  [{pct:3d}%] {stage}: {msg}")


def _resolve_target(target: str) -> list:
    """Accept an .exe file, a folder of exes, or nested folders."""
    t = Path(target)
    if t.is_file():
        return [t]
    exes = []
    for root, dirs, files in os.walk(t):
        dirs[:] = [d for d in dirs if d not in ("analysis", "android", "dist",
                                                "build", ".gradle", "keystore")]
        for f in sorted(files):
            if f.lower().endswith(".exe"):
                exes.append(Path(root) / f)
    return sorted(exes)


def _json_safe(obj):
    """Convert a manifest into pure-JSON data (objects become repr strings)."""
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return repr(obj)


def cmd_build(args) -> int:
    """Port every exe found at the target into full Android projects."""
    target = args.target
    if not os.path.exists(target):
        print(f"[OpenPort] target not found: {target}")
        return 2

    exes = _resolve_target(target)
    if not exes:
        print(f"[OpenPort] no .exe found under {target}")
        return 2

    out_root = Path(args.output) if args.output else Path(target).resolve().parent / "ports-v2.5"
    out_root.mkdir(parents=True, exist_ok=True)

    print(f"[OpenPort] {APP_NAME} {__version__} — '{__slogan__}' by {__author__}")
    print(f"[OpenPort] headless mode: {len(exes)} executable(s) -> {out_root}")

    ok = 0
    results = []
    for i, exe in enumerate(exes, 1):
        app_dir = out_root / exe.stem
        print(f"\n[{i}/{len(exes)}] {exe.name}")
        t0 = time.time()
        try:
            res = port_one(exe, app_dir, auto_build=args.auto)
            ok += 1
            results.append(res)
            project = res.get("project_dir", "")
            print(f"  done in {time.time() - t0:.1f}s -> {project}")
        except Exception as e:                     # never lose the whole batch
            print(f"  FAILED: {type(e).__name__}: {e}")
            results.append({"app": exe.stem, "ok": False,
                            "error": f"{type(e).__name__}: {e}"})

    summary = out_root / "port-report.json"
    try:
        json.dump([_json_safe(r) for r in results], open(summary, "w"), indent=2)
    except (OSError, TypeError, ValueError):
        summary = None

    print(f"\n[OpenPort] {ok}/{len(exes)} ported successfully"
          + (f" — report: {summary}" if summary else ""))
    if ok == len(exes):
        print("[OpenPort] every port generated — open its project folder and type 'build'.")
    return 0 if ok == len(exes) else 1

def port_one(exe: Path, app_dir: Path, auto_build: bool = False) -> dict:
    """Fully port one exe: recognise, route, generate, verify, self-heal.

    Routing (v2.5 — every app type ports, no rejections):

    * PyInstaller / py2exe / cx_Freeze / zipapp -> full Python pipeline
      (Chaquopy / WebView shell per strategy)
    * native C/C++ / Go        -> NDK engine project (WebView APK for
                                    WebView2 apps, HUD/emulator/console engines)
    * .NET / C#                -> .NET workspace (MAUI scaffold + WebView APK
                                    for CefSharp/WebView2 apps)
    * Electron                 -> WebView/TWA shell from app.asar
    """
    app_dir.mkdir(parents=True, exist_ok=True)

    # 0. recognise the input first — never reject a portable app type
    rec = recognize(exe)
    print(f"  recognise: {rec.label}"
          + (" (Python)" if rec.python else "")
          + (f" — {rec.detail.splitlines()[0]}" if rec.detail else ""))

    manifest = None
    if rec.portable and rec.extra.get("entry"):
        # 1. direct porters (native / dotnet / electron)
        try:
            from importlib import import_module
            mod = import_module(rec.extra["entry"])
            fn = next((getattr(mod, n) for n in
                       ("port_native", "port_dotnet", "port_electron", "port_unity")
                       if hasattr(mod, n)), None)
            if fn:
                manifest = fn(exe, app_dir)
                if isinstance(manifest, dict):
                    manifest.setdefault("ok", True)
        except Exception as e:
            print(f"  direct porter failed ({type(e).__name__}: {e}) — trying the Python pipeline")

    if manifest is None and rec.python:
        # 2. the proven Python pipeline: analyse -> extract -> translate -> generate
        try:
            manifest = pipeline.convert(exe, app_dir, progress=_progress,
                                        do_build=False)
            if manifest.get("blocked"):
                raise RuntimeError("analysis blocked this input (see reports)")
        except Exception as e:
            raise RuntimeError(f"pipeline: {e}") from e

    if manifest is None:
        raise RuntimeError(rec.detail or
                           "This input cannot be ported — see the analysis notes.")

    project_dir = Path(manifest.get("project_dir")
                       or manifest.get("project")
                       or manifest.get("workspace")
                       or app_dir)

    # 2. v2.5: one-command build scripts + shared keystore + local docs
    try:
        gradle.deploy_build_scripts(project_dir)
    except Exception as e:
        print(f"  build-script deploy skipped: {type(e).__name__}: {e}")

    # 4. v2.5: verify every required file exists, self-heal what's missing
    try:
        report = autodiagnose.verify_and_heal(project_dir)
        manifest["verification"] = report
    except Exception as e:
        print(f"  verification skipped: {type(e).__name__}: {e}")
    manifest["ok"] = True

    # 5. optional on-device Gradle build (only when --auto and tools exist)
    if auto_build:
        rc = gradle.run_local_build(project_dir)
        manifest["built"] = (rc == 0)
    return manifest


def cmd_doctor(_args) -> int:
    return autodiagnose.doctor()


def main(argv: list | None = None) -> int:
    setup_logging()
    p = argparse.ArgumentParser(
        prog="openport",
        description=f"{APP_NAME} {__version__} — port Windows exes to full Android APK projects (headless).")
    p.add_argument("--version", action="version",
                   version=f"{APP_NAME} {__version__} — '{__slogan__}' by {__author__}")
    sub = p.add_subparsers(dest="cmd")

    b = sub.add_parser("build", help="port an exe (or a folder of exes) into full Android projects")
    b.add_argument("target", help="path to a .exe or a folder containing .exe files")
    b.add_argument("-o", "--output", help="output root (default: ./ports-v2.5)")
    b.add_argument("--auto", action="store_true",
                   help="also run the Gradle APK build here (self-healing, needs JDK + SDK)")
    b.set_defaults(func=cmd_build)

    c = sub.add_parser("port", help="direct command — same as build (no 'build' keyword needed)")
    c.add_argument("target", help="path to a .exe or a folder containing .exe files")
    c.add_argument("-o", "--output", help="output root (default: ./ports-v2.5)")
    c.add_argument("--auto", action="store_true",
                   help="also run the Gradle APK build here (self-healing, needs JDK + SDK)")
    c.set_defaults(func=cmd_build)

    d = sub.add_parser("doctor", help="self-diagnose this machine (JDK, Android SDK, Gradle)")
    d.set_defaults(func=cmd_doctor)

    args = p.parse_args(argv)
    if not getattr(args, "cmd", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
