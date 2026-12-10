#!/usr/bin/env python3
"""OpenPort release self-check + complete ZIP builder.

Produces ``dist/OpenPort-<version>-full.zip`` — the *everything included*
distribution: the whole repo (source, tests, docs, samples, the vendored
Gradle wrapper assets, both exe build scripts) **plus** the freshly
compiled binary (dist/OpenPort on POSIX, dist/OpenPort.exe on Windows).

Nothing is missing from the zip on purpose:

* Gradle                — every generated project ships the 8.7 wrapper;
* build tools           — ``build_exe.bat`` / ``build_exe.sh`` (self-fixing:
                          missing deps auto-installed, failed compile
                          retried, smoke-tested before success);
* the source itself     — ``pip install .`` or ``python -m openport`` work
                          straight from the unzipped folder;
* docs & samples        — MANUAL.md, README, the 10-sample battery.

Self-checks before zipping (each is a hard gate):

1. the test suite passes (pytest);
2. the CLI answers ``--version`` from source;
3. the binary is compiled and answers ``--version`` / ``doctor`` — the
   self-fixing build command inside the binary is importable.

Usage:  python scripts/make_release.py [--skip-tests] [--no-binary]
"""
from __future__ import annotations

import argparse
import platform
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from openport import __author__, __version__          # noqa: E402

ZIP_EXCLUDE_DIRS = {"__pycache__", ".pytest_cache", ".gradle",
                    ".git", ".ruff_cache", "node_modules"}
# Machine-local artifact dirs, excluded at the TOP level only — never
# `openport/core/build/`, which is a real package that MUST ship.
ZIP_EXCLUDE_TOP = {"build", "dist", "samples-output", "tool-results",
                   "openport-output", ".venv", "venv"}


def _excluded(rel: Path) -> bool:
    """What never ships in the zip: build/compile caches, machine-local
    porting output, and the *compiled* sample exes (users rebuild those
    with scripts/make_samples.py — the main.py sources ship)."""
    parts = rel.parts
    if not parts:
        return True
    if parts[0] in ZIP_EXCLUDE_TOP:
        return True
    if any(part in ZIP_EXCLUDE_DIRS for part in parts):
        return True
    # samples/*/build/** and samples/*/dist/** — compiled binaries only
    if parts[0] == "samples" and len(parts) >= 3 \
            and any(p in ("build", "dist") for p in parts[2:]):
        return True
    return False

BINARY = "OpenPort.exe" if platform.system() == "Windows" else "OpenPort"


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    print("+", " ".join(str(c) for c in cmd))
    return subprocess.run([str(c) for c in cmd], cwd=ROOT, **kw)


def gate(condition: bool, message: str) -> None:
    if not condition:
        print(f"FAIL: {message}")
        raise SystemExit(1)
    print(f"ok  : {message}")


def self_check(run_tests: bool, with_binary: bool) -> Path | None:
    """Gates 1-3. Returns the binary path when one was produced."""
    if run_tests:
        gate(_run([sys.executable, "-m", "pytest", "tests", "-q"]).returncode == 0,
             "test suite passes")
    gate(_run([sys.executable, "-m", "openport", "--version"]).returncode == 0,
         "python -m openport --version answers")

    binary = ROOT / "dist" / BINARY
    if not with_binary:
        return None
    if not binary.is_file():
        print(f"binary {binary} not found — compiling it now")
        gate(_run([sys.executable, "-m", "PyInstaller", "openport.spec",
                   "--noconfirm", "--clean"]).returncode == 0,
             "PyInstaller compile")
    gate(_run([str(binary), "--version"]).returncode == 0,
         f"{BINARY} --version answers")
    doctor = _run([str(binary), "--no-banner", "doctor"])
    gate(doctor.returncode == 0, f"{BINARY} doctor self-check runs")
    return binary


def build_zip(binary: Path | None) -> Path:
    out_path = ROOT / "dist" / f"OpenPort-{__version__}-full.zip"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    n_files = 0
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ROOT.rglob("*")):
            if path.is_dir():
                continue
            rel = path.relative_to(ROOT)
            if _excluded(rel):
                continue
            zf.write(path, Path("OpenPort") / rel)
            n_files += 1
        if binary is not None and binary.is_file():
            # the compiled CLI ships inside the zip as well
            zf.write(binary, Path("OpenPort") / "dist" / BINARY)
            n_files += 1
    return out_path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--skip-tests", action="store_true",
                    help="skip the pytest gate (faster repeat builds)")
    ap.add_argument("--no-binary", action="store_true",
                    help="zip the source tree only (no compiled binary)")
    args = ap.parse_args()

    print(f"== OpenPort {__version__} release — made by {__author__} ==")
    binary = self_check(run_tests=not args.skip_tests,
                        with_binary=not args.no_binary)

    out = build_zip(None if args.no_binary else binary)
    size_mb = out.stat().st_size / 1024 / 1024
    print(f"== zip ready: {out}  ({size_mb:.1f} MB) ==")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
