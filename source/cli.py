"""OpenPort console interface.

Design rules (learned from v2's crash):
  1. NO silent exits — every path ends in a visible box + "Press Enter".
  2. NO unhandled exceptions — every operation is wrapped, failures are
     reported in red boxes with the log path, the window stays open.
  3. NO missing packages — everything imports from this bundled package
     and the bundled tools/ directory; there is nothing to pip-install.
"""
from __future__ import annotations

import os
import sys
import traceback

from . import __version__, __author__ as _author
from . import util
from . import analyzer
from . import generator
from . import builder
from . import androidsdk

C_RESET = "\x1b[0m"
C_BOLD = "\x1b[1m"
C_BLUE = "\x1b[38;5;39m"
C_GREEN = "\x1b[38;5;46m"
C_YELLOW = "\x1b[38;5;214m"
C_RED = "\x1b[38;5;196m"
C_DIM = "\x1b[38;5;245m"
C_WHITE = "\x1b[38;5;255m"

_KIT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _emit(s):
    try:
        sys.stdout.write(s + "\n")
        sys.stdout.flush()
    except Exception:
        pass


def box(title, lines, color=C_BLUE, label=None):
    """Rounded box like the v2 tool's look."""
    try:
        rows, cols = os.get_terminal_size().columns, 0
    except Exception:
        rows, cols = 60, 0
    width = cols or 64
    width = max(40, min(width, 64))
    t = f" {title} " if title else ""
    out = [color + "╭" + t + "─" * (width - 2 - len(t)) + "╮" + C_RESET]
    for ln in lines:
        ln = ln if len(ln) <= width - 4 else ln[: width - 7] + "..."
        out.append(color + "│ " + C_WHITE + ln.ljust(width - 4) + color + " │" + C_RESET)
    out.append(color + "╰" + "─" * (width - 2) + "╯" + C_RESET)
    _emit("\n".join(out))


def banner():
    _emit("")
    _emit(C_BOLD + C_BLUE + "  OpenPort" + C_RESET + C_BOLD +
          " — Build Once. Play Anywhere." + C_RESET)
    _emit(C_DIM + f"  v{__version__} · made by {_author}" + C_RESET)
    _emit("")


def line(char="─", n=58):
    _emit(C_DIM + char * n + C_RESET)


def ok(msg):
    _emit(C_GREEN + "  ✔ " + msg + C_RESET)


def fail(msg):
    _emit(C_RED + "  ✖ " + msg + C_RESET)


def warn(msg):
    _emit(C_YELLOW + "  ! " + msg + C_RESET)


def step(msg):
    _emit(C_BLUE + "  → " + C_WHITE + msg + C_RESET)


# ---------------------------------------------------------------- file pick

def pick_file_interactive():
    """Ask for a path or URL; on Windows offer a browse dialog."""
    print()
    _emit(C_BOLD + "Drop an app to port:" + C_RESET)
    _emit(C_DIM + "  paste a path to an .exe (or a http(s) URL) and press Enter" + C_RESET)
    if util.IS_WINDOWS:
        _emit(C_DIM + "  or just press Enter to browse for the file..." + C_RESET)
    try:
        raw = input(C_BLUE + "  > " + C_RESET).strip().strip('"').strip("'")
    except (EOFError, KeyboardInterrupt):
        return ""
    if raw:
        return raw
    if util.IS_WINDOWS:
        picked = _windows_file_dialog()
        if picked:
            _emit(C_DIM + f"  selected: {picked}" + C_RESET)
            return picked
    return ""


def _windows_file_dialog():
    """PowerShell Open File dialog — no tkinter, no pip, always available."""
    ps = ("[System.Reflection.Assembly]::LoadWithPartialName('System.Windows"
          ".Forms')|Out-Null; $d=New-Object System.Windows.Forms.OpenFileDialog;"
          "$d.Filter='Applications|*.exe|All files|*.*';"
          "$d.Title='Choose the Windows app to port';"
          "if($d.ShowDialog() -eq 'OK'){Write-Output $d.FileName}")
    r = util.run(["powershell", "-NoProfile", "-STA", "-Command", ps],
                 timeout=180)
    if r.ok:
        path = r.out.strip().splitlines()[-1].strip() if r.out.strip() else ""
        if path and os.path.isfile(path):
            return path
    return ""


# ---------------------------------------------------------------- port logic

def output_root_for(exe_path, out_opt):
    if out_opt:
        return out_opt
    try:
        base = os.path.dirname(os.path.abspath(exe_path)) or os.getcwd()
    except Exception:
        base = os.getcwd()
    return os.path.join(base, "OpenPort-Ports")


def port_one(target, tc, out_opt=None, force_url=None):
    """Port one exe or URL. Returns dict with 'apk' on success."""
    # -- direct URL target?
    if target.lower().startswith(("http://", "https://")) and \
            not os.path.isfile(target):
        return _port_url(target, tc, out_opt)
    if not os.path.isfile(target):
        box("Not found", [f"{target}", "The file doesn't exist — check the path."],
            C_RED)
        return {"ok": False}

    _emit("")
    box(target if len(target) <= 58 else "target", [
        f"file: {os.path.basename(target)}",
        f"size: {util.human_size(os.path.getsize(target))}",
    ], C_BLUE, label="target")

    step("analyzing executable...")
    a = analyzer.analyze(target)
    if a.strategy == "unsupported" or a.packaging == "not-an-exe":
        box("Unsupported file", [
            (a.report_lines[0] if a.report_lines else "not a Windows executable"),
            "OpenPort ports Windows .exe apps (or web URLs) to APKs.",
        ], C_YELLOW)
        return {"ok": False}
    if force_url:
        a.strategy = "webview_url"
        a.target_url = force_url
        a.title = a.title or os.path.splitext(os.path.basename(target))[0]
    box("analysis", a.report_lines or ["(no details)"], C_BLUE, label="detection")

    if a.strategy in ("webview_url", "webview_local"):
        return _port_shell(a, tc, out_opt)

    # ---- native: honest refusal + optional URL rescue
    _emit("")
    box("Native Windows application — cannot auto-port", [
        f"{os.path.basename(target)} compiles its own machine code / native UI.",
        "",
        "No tool on earth can move x86-64 Windows machine code onto an",
        "ARM Android device — that is an architecture boundary, not a",
        "tool limitation. What works instead:",
        "  • rebuild it from source for Android (NDK), or",
        "  • if the app has a web version (URL), OpenPort can still",
        "    produce the Android shell for it right now.",
    ], C_YELLOW, label="honest limit")
    if util.IS_WINDOWS and sys.stdin.isatty():
        try:
            print()
            _emit(C_BOLD + "  Have a web URL for this app? paste it, or just press "
                  "Enter to skip:" + C_RESET)
            url = input(C_BLUE + "  > " + C_RESET).strip()
        except (EOFError, KeyboardInterrupt):
            url = ""
        if url.lower().startswith("http"):
            a.target_url = url
            a.strategy = "webview_url"
            return _port_shell(a, tc, out_opt)
    return {"ok": False, "native": True, "analysis": a}


def _port_url(url, tc, out_opt):
    _emit("")
    box("web app → Android shell", [f"url: {url}"], C_BLUE)
    a = analyzer.Analysis()
    a.strategy = "webview_url"
    a.target_url = url
    host = url.split("//", 1)[1].split("/", 1)[0]
    a.title = host.split(".")[0].title() if "." in host else "Web App"
    a.exe = url
    return _port_shell(a, tc, out_opt)


def _port_shell(a, tc, out_opt):
    slug = util.slugify(a.title)
    out_root = output_root_for(a.exe, out_opt)
    project_dir = os.path.join(out_root, f"{slug}-android")
    try:
        os.makedirs(project_dir, exist_ok=True)
    except Exception as e:
        box("Output error", [
            f"could not create {project_dir}",
            str(e)], C_RED)
        return {"ok": False}

    spec = generator.ProjectSpec()
    spec.title = a.title or "Ported App"
    spec.slug = slug
    spec.url = a.target_url
    spec.strategy = a.strategy
    spec.icon_ico = a.icon_ico
    spec.source_exe = a.exe

    step("generating Android project...")
    g = generator.generate(spec, project_dir)
    if not g.get("ok"):
        box("generator failed", [g.get("error", "?")], C_RED)
        return {"ok": False, "dir": project_dir}

    step("building APK with bundled tools (offline)...")
    try:
        result = builder.build_apk(project_dir, tc=tc, progress=lambda s: step(s))
    except builder.BuildError as e:
        _emit("")
        box("build failed", str(e).splitlines(), C_RED)
        _emit(C_DIM + "  full log: " + os.path.join(_KIT_ROOT, "logs",
              "openport.log") + C_RESET)
        return {"ok": False, "dir": project_dir}
    except Exception as e:
        util.error_details("unexpected build failure")
        box("build failed (internal)", [str(e),
             "details in logs/openport.log"], C_RED)
        return {"ok": False, "dir": project_dir}

    apk = result["apk"]
    _emit("")
    box("SUCCESS — APK is ready", [
        f"app:   {a.title}",
        f"apk:   {apk}",
        f"size:  {util.human_size(result['size'])}",
        f"target:{' ' + a.target_url if a.target_url else ' bundled assets'}",
        "",
        "install on a phone: enable USB debugging, plug in, then the",
        "tool can install it — or copy the APK and open it on the device.",
    ], C_GREEN, label="done")

    # convenience: open the project folder so the APK is right there
    if util.IS_WINDOWS:
        try:
            os.startfile(os.path.dirname(apk))          # noqa: S606
        except Exception:
            pass

    _try_adb_install(tc, apk)
    return {"ok": True, "apk": apk, "dir": project_dir, "title": a.title}


def _try_adb_install(tc, apk):
    if not tc.adb or not os.path.isfile(tc.adb):
        return
    step("checking for a connected device (adb)...")
    r = util.run([tc.adb, "devices"], timeout=30)
    devices = [ln.split("\t")[0] for ln in (r.out or "").splitlines()
               if ln.strip() and not ln.startswith("List") and "\tdevice" in ln]
    if not devices:
        _emit(C_DIM + "  no device connected — install manually with the APK "
              "file above" + C_RESET)
        return
    try:
        step(f"installing on {devices[0]}...")
        r = util.run([tc.adb, "install", "-r", apk], timeout=180)
        if r.ok and "Success" in (r.out or ""):
            ok(f"installed on {devices[0]} — launch it from the phone's "
               f"app drawer now")
        else:
            warn("adb install returned: " + (r.out or r.err or "unknown")[:120])
    except Exception:
        pass


# ---------------------------------------------------------------- main

def collect_exes(paths):
    """Expand args into a list of exe paths (dirs are scanned for *.exe)."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            for f in sorted(os.listdir(p)):
                if f.lower().endswith(".exe"):
                    out.append(os.path.join(p, f))
        else:
            out.append(p)
    return out


def main(argv):
    util.enable_ansi()
    log_path = util.setup_logging(os.path.join(_KIT_ROOT, "logs"))
    banner()

    # ---- args
    out_opt = None
    force_url = None
    targets = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--out", "-o"):
            out_opt = argv[i + 1] if i + 1 < len(argv) else None
            i += 2
            continue
        if a in ("--url", "-u"):
            force_url = argv[i + 1] if i + 1 < len(argv) else None
            i += 2
            continue
        if a in ("-h", "--help"):
            _emit(__doc__ or "")
            _emit("usage: openport [path-or-url ...] [--out DIR] [--url URL]")
            return 0
        targets.append(a)
        i += 1

    # ---- toolchain check FIRST (the v2 crash was exactly here)
    tc = androidsdk.locate()
    if not tc.ok:
        _emit("")
        box("OpenPort environment", [
            "The bundled build tools could not be found:",
            *[f"   {m}" for m in tc.missing],
            "",
            "This should never happen with the official OpenPort ZIP —",
            "every build tool (JDK 17, Android build-tools 35, platform-35)",
            "ships inside it. Re-extract the ZIP and run openport.bat from",
            "its own folder.",
        ], C_RED, label="Environment")
        _pause()
        return 1
    box("environment ready", [
        "toolchain: bundled, offline — nothing to install",
        "build lane: aapt2 + javac + d8 + zipalign + apksigner",
    ], C_BLUE)

    # ---- targets
    if not targets:
        raw = pick_file_interactive()
        if not raw:
            box("nothing selected", [
                "Drop an .exe on openport.bat (drag & drop), or run:",
                f"  openport.bat C:\\path\\to\\app.exe",
                "",
                "See README.txt inside this folder for more.",
            ], C_YELLOW)
            _pause()
            return 0
        targets = [raw]

    results = []
    for t in collect_exes(targets):
        try:
            results.append((t, port_one(t, tc, out_opt, force_url)))
        except Exception:
            util.error_details(f"port failed: {t}")
            box("port failed", [
                f"{os.path.basename(t)}",
                "unexpected internal error — details captured in",
                os.path.join(_KIT_ROOT, "logs", "openport.log"),
            ], C_RED)

    # ---- summary
    _emit("")
    good = [(t, r) for t, r in results if r and r.get("ok")]
    bad = [(t, r) for t, r in results if not (r and r.get("ok"))]
    if len(results) > 1:
        lines = [f"ported to APK: {len(good)}"]
        for t, r in good:
            lines.append(f"  ✔ {r.get('title', os.path.basename(t))}")
        if bad:
            lines.append(f"not portable (native code): {len(bad)}")
            for t, _r in bad:
                lines.append(f"  ✖ {os.path.basename(t)}")
        box("summary", lines, C_GREEN if good and not bad else C_BLUE if good else C_YELLOW)

    _pause()
    return 0 if good or not bad else 1


def _pause():
    try:
        if sys.stdin.isatty():
            input(C_DIM + "\n  Press Enter to close..." + C_RESET)
    except (EOFError, KeyboardInterrupt):
        pass


if __name__ == "__main__":
    main(sys.argv[1:])
