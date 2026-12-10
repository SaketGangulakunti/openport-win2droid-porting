"""Shared utilities: logging, safe subprocess, path helpers.

Everything here is defensive: no function raises. The old OpenPort died
because a missing module killed the process the moment a path was given.
This module is the foundation that makes that impossible.
"""
from __future__ import annotations

import os
import sys
import time
import traceback
import logging
import subprocess

IS_WINDOWS = (os.name == "nt")
IS_LINUX = (os.name == "posix" and sys.platform.startswith("linux"))
EXE_SUFFIX = ".exe" if IS_WINDOWS else ""


# ---------------------------------------------------------------- logging

_LOG = logging.getLogger("openport")
_LOG.setLevel(logging.DEBUG)
_file_handler_set = False


def setup_logging(logs_dir: str) -> str:
    """Attach a file handler; returns log path. Never raises."""
    global _file_handler_set
    log_path = os.path.join(logs_dir, "openport.log")
    try:
        os.makedirs(logs_dir, exist_ok=True)
        if not _file_handler_set:
            fh = logging.FileHandler(log_path, encoding="utf-8")
            fh.setFormatter(logging.Formatter(
                "%(asctime)s [%(levelname)-7s] %(message)s"))
            _LOG.addHandler(fh)
            _file_handler_set = True
        _LOG.info("=" * 60)
        _LOG.info("OpenPort session start")
    except Exception:
        pass
    return log_path


def debug(msg: str) -> None:
    _LOG.debug(msg)


def info(msg: str) -> None:
    _LOG.info(msg)


def warn(msg: str) -> None:
    _LOG.warning(msg)


def error(msg: str) -> None:
    _LOG.error(msg)


def error_details(msg: str) -> None:
    """Log full error details (traceback) while the UI shows a short line."""
    _LOG.error(msg + "\n" + traceback.format_exc())


# ---------------------------------------------------------------- console

def enable_ansi() -> bool:
    """Enable VT sequences on Windows 10+ consoles; harmless elsewhere."""
    try:
        if IS_WINDOWS:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            mode = ctypes.c_uint32(0)
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        return True
    except Exception:
        return False


def strip_ansi(text: str) -> str:
    import re
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


# ---------------------------------------------------------------- shell

class RunResult(object):
    __slots__ = ("ok", "rc", "out", "err", "argv")

    def __init__(self, ok, rc, out, err, argv):
        self.ok, self.rc, self.out, self.err, self.argv = ok, rc, out, err, argv

    def tail(self, n=25) -> str:
        parts = []
        for blob in (self.out, self.err):
            if blob:
                lines = blob.strip().splitlines()
                parts.append("\n".join(lines[-n:]))
        return "\n".join([p for p in parts if p])


def run(argv, cwd=None, timeout=900, env_extra=None, capture=True):
    """Run a command; NEVER raises — always returns RunResult."""
    argv = [str(a) for a in argv]
    _LOG.info("run: %s  (cwd=%s)", " ".join(argv), cwd or os.getcwd())
    try:
        env = None
        if env_extra:
            env = dict(os.environ)
            env.update({k: str(v) for k, v in env_extra.items()})
        if capture:
            p = subprocess.run(
                argv, cwd=cwd, env=env, timeout=timeout,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL)
            out = p.stdout.decode("utf-8", "replace") if p.stdout else ""
            err = p.stderr.decode("utf-8", "replace") if p.stderr else ""
            return RunResult(p.returncode == 0, p.returncode, out, err, argv)
        p = subprocess.run(argv, cwd=cwd, env=env, timeout=timeout)
        return RunResult(p.returncode == 0, p.returncode, "", "", argv)
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"
        _LOG.error("run failed: %s -> %s", " ".join(argv), msg)
        return RunResult(False, -1, "", msg, argv)


# ---------------------------------------------------------------- misc

def slugify(name: str) -> str:
    out = []
    for ch in name.strip():
        if ch.isalnum():
            out.append(ch.lower())
        elif ch in " -_." and (out and out[-1] != "-"):
            out.append("-")
    slug = "".join(out).strip("-")
    return slug or "app"


def human_size(n: int) -> str:
    try:
        mb = n / (1 << 20)
        if mb >= 1024:
            return f"{mb / 1024:.2f} GB"
        if mb >= 1:
            return f"{mb:.1f} MB"
        return f"{n / 1024:.1f} KB"
    except Exception:
        return f"{n} B"


def timestamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")
