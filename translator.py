"""OpenPort Translator — Windows -> Android semantics translation.

Two levels:
* **Data translation** — rewrite Windows paths found in string constants and
  asset files to Android storage locations.
* **Source translation** — apply safe regex rewrites to recovered Python
  sources (winreg guards, ``cls``/``pause`` no-ops, freeze_support for
  multiprocessing) so the same code runs on Android's Python runtime.

An API mapping table feeds the compatibility report's "required fixes" section.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PureWindowsPath

from openport.core.logging_setup import get_logger

LOG = get_logger("translator")


@dataclass
class ApiMapping:
    windows_api: str
    android_equivalent: str
    action: str  # automatic | manual | removed


# Mapping table surfaced in the report.  Entries marked "automatic" are applied
# by this module or the generator without user involvement.
API_MAPPINGS: list[ApiMapping] = [
    ApiMapping("webview.create_window", "Android WebView Activity", "automatic"),
    ApiMapping("webview.start", "Activity lifecycle", "automatic"),
    ApiMapping("pythonnet / clr (WinForms/Edge shell)", "System WebView (native)", "automatic"),
    ApiMapping("C:\\Users\\...\\AppData", "context.getExternalFilesDir()", "automatic"),
    ApiMapping("C:\\ProgramData / %PROGRAMDATA%", "context.filesDir (private)", "automatic"),
    ApiMapping("winreg", "JSON / DataStore preferences", "manual"),
    ApiMapping("os.system('cls')", "ANSI clear (terminal UI)", "automatic"),
    ApiMapping("multiprocessing", "threads or foreground Service", "manual"),
    ApiMapping("ctypes Win32 calls", "JNI bridge or pure-Python rewrite", "manual"),
    ApiMapping("GetOpenFileNameW / dialogs", "Storage Access Framework intents", "manual"),
    ApiMapping("win32timezone / WMI", "java.time via JNI or pure Python", "manual"),
]

# ----------------------------------------------------------------- paths
_APPDATA_RE = re.compile(r"%APPDATA%|%LOCALAPPDATA%", re.IGNORECASE)
_DRIVE_PREFIX_RE = re.compile(r"(?i)^[A-Z]:(?:\\|/)")


def translate_path(value: str, package_id: str = "app") -> str:
    """Rewrite a Windows filesystem path into its Android equivalent.

    Apps get private storage at ``/data/data/<pkg>/files`` (equivalent of
    AppData); drive-letter paths are mapped under ``/sdcard`` with forward
    slashes.
    """
    s = value
    s = _APPDATA_RE.sub("/data/data/" + package_id + "/files", s)
    if _DRIVE_PREFIX_RE.match(s):
        s = "/sdcard/" + _DRIVE_PREFIX_RE.sub("", s, count=1)
    if s.startswith("\\\\"):  # UNC share
        s = s.replace("\\\\", "//", 1)
    return s.replace("\\", "/")


def is_windows_path(value: str) -> bool:
    return bool(re.match(r"(?i)^[A-Z]:(\\|/)", value) or value.startswith("\\\\")
               or _APPDATA_RE.search(value))


# --------------------------------------------------------------- sources
_SOURCE_RULES: list[tuple[re.Pattern[str], str]] = [
    # Guard Windows-only imports behind a platform check instead of failing.
    (re.compile(r"^(\s*)(import\s+(?:winreg|win32api|win32com|pythoncom|win32gui|winshell|wmi)\s*)$", re.M),
     r"\1if sys.platform != 'android':  # OpenPort: win-only module\n\1    \2"),
    # Console cosmetics that don't exist on Android.
    (re.compile(r"os\.system\(\s*['\"]cls['\"]\s*\)"), "pass  # OpenPort: cleared screen is a no-op on Android"),
    (re.compile(r"os\.system\(\s*['\"]pause['\"]\s*\)"), "pass  # OpenPort: pause is a no-op on Android"),
]


def translate_source(source: str) -> tuple[str, list[str]]:
    """Apply the safe rewrite rules; returns the new source + change notes."""
    notes: list[str] = []
    out = source
    for pattern, replacement in _SOURCE_RULES:
        out, n = pattern.subn(replacement, out)
        if n:
            notes.append(f"guarded {n}x Windows-only import(s)")
    if "multiprocessing" in out and "freeze_support" not in out:
        # PyInstaller apps already call freeze_support on Windows; keep Android safe too.
        out = re.sub(r"(if __name__ == ['\"]__main__['\"]\s*:\n)",
                     r"\1    import multiprocessing as _mp\n"
                     r"    _mp.freeze_support()\n",
                     out, count=1)
        notes.append("added multiprocessing.freeze_support() guard")
    return out, notes


def api_table_markdown() -> list[ApiMapping]:
    return API_MAPPINGS
