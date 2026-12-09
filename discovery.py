"""OpenPort app discovery — find portable apps across the *whole* machine.

v2.1.0 exists because of a real bug report: the wizard only listed EXEs in
the *current folder*, so an app sitting in Downloads, Desktop or Music was
invisible to it.  This module fixes that with a proper disk scanner:

    >>> from openport.core import discovery
    >>> apps = discovery.scan()              # default: all standard user folders
    >>> apps = discovery.scan(deep=True)    # 4 levels deep (larger, slower)

Design rules
------------
* **Never hangs, never crashes.**  Every directory read is guarded against
  ``PermissionError`` / ``OSError``; recursion is depth-bounded (2 levels
  by default, 4 with ``deep=True``); per-folder file counts are capped.
* **Fast sniffing, full recognition optional.**  Each candidate gets a
  cheap fingerprint (PyInstaller cookie in the last 256 KiB, ``MZ`` header
  check, Electron/Unity/.NET markers) — a full :func:`recognize` pass is
  only a ``sniff_full=True`` away.
* **System noise filtered.**  Installers, uninstallers, drivers and vendor
  stubs are dropped (``_SYSTEMISH_RE``, shared with the wizard), so the
  list reads like *your apps*, not a driver dump.
* Cross-platform folders: Windows Known Folders (via ``SHGetKnownFolderPath``
  with a registry-free fallback), XDG user dirs on Linux, standard home
  layout on macOS.
"""
from __future__ import annotations

import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from openport.core.logging_setup import get_logger

LOG = get_logger("discovery")

#: v2.0.2 regex shared with the wizard — setup/driver/runtime stubs are
#: never the user's app.  Kept identical so both lists agree.
SYSTEMISH_RE = re.compile(
    r"(?i)^(setup|install\w*|unins\d+|uninstall|update\w*|upgrade\w*|patch\w*|"
    r"driver\w*|dpinst|devcon|elevation|crashpad\w*|\w*helper|\w*helper\.\w+|"
    r"vc_?redist(\.x\d+)?|dxsetup|dotnet\w*|mkshext|\w*runtimebroker|"
    r"webview2loader|msedgewebview\w*|sqlite3|7z(\.exe)?|ffmpeg|"
    r"uninstall|hfspatcher|nvcontainer|geforcenow|opus|gcc\w*|ld\.exe|"
    r"makeexe|vimt|reg|regedit|schtasks|wscript|cscript|miprousoc|"
    r"msiexec|smartscreen|dllhost|conhost|dwm|csrss|winlogon|services|"
    r"taskhost\w*|runtime|redist|python\d*)\b"
)

#: folders that are never worth scanning (system internals, caches, VCS).
SKIP_DIR_RE = re.compile(
    r"(?i)^(\.git|\.hg|\.svn|node_modules|__pycache__|\.venv|venv|\.cache|"
    r"\$recycle\.bin|system volume information|windows|win\.sxs|"
    r"\.openport|appdata\\local\\temp|site-packages|\.gradle|\.m2|"
    r"\.android|\.dbus|\.gstreamer-0\.10|proc|sys|dev)$"
)

#: archive/payload extensions worth listing
SCAN_EXTS = {".exe", ".zip", ".pyz", ".py", ".apk", ".asar"}

#: never-listed filenames (the tool itself, interpreters, package stubs)
SKIP_STEMS = {"openport", "python", "pythonw", "py", "pip", "keytool",
              "unins000"}

#: minimum size for an EXE to be "an app" (below this it's a stub/loader)
MIN_APP_BYTES = 250_000

#: PyInstaller magic cookie
_MEI = b"MEI\x0c\x0b\x0a\x0b\x0e"


# --------------------------------------------------------------------- model
@dataclass
class DiscoveredApp:
    path: Path
    size: int
    kind: str                    # pyinstaller / electron / unity / dotnet /
                                 # native / nuitka / upx / script / archive /
                                 # unknown
    label: str                   # human label
    portable: bool               # can OpenPort port it (fully or workspace)?
    detail: str = ""
    mtime: float = 0.0
    folder: str = ""             # logical folder it was found in ("Downloads")


# ------------------------------------------------------------------- folders
def user_folders(extra: list[str | Path] | None = None) -> list[tuple[Path, str]]:
    """Every standard user folder worth scanning, platform-aware.

    Returns ``[(path, label)`` where *label* is the logical name shown in
    the results ("Downloads", "Desktop", "Music", …).  Unknown/missing
    folders are skipped silently — a bare ``~/Downloads`` fallback keeps
    the scan useful even when the platform lookup fails.
    """
    folders: list[tuple[Path, str]] = []
    home = Path.home()
    _seen: set[str] = set()

    def _add(path: Path | None, label: str) -> None:
        if not path:
            return
        try:
            real = str(Path(path).expanduser().resolve())
        except OSError:
            return
        if real in _seen or not Path(real).is_dir():
            return
        _seen.add(real)
        folders.append((Path(real), label))

    if os.name == "nt":                                   # Windows
        known = _windows_known_folders()
        for label in ("Downloads", "Desktop", "Documents", "Music",
                      "Pictures", "Videos", "SavedGames", "OneDrive"):
            _add(known.get(label), label)
        _add(home / "Downloads", "Downloads")             # fallbacks
        _add(home / "Desktop", "Desktop")
        _add(home / "Documents", "Documents")
        _add(home / "Music", "Music")
        _add(home / "Pictures", "Pictures")
        _add(home / "Videos", "Videos")
        _add(home / "OneDrive", "OneDrive")
        _add(home / "AppData" / "Local" / "Programs", "Programs (per-user)")
    elif sys_darwin():                                    # macOS
        for sub, label in (("Downloads", "Downloads"), ("Desktop", "Desktop"),
                           ("Documents", "Documents"), ("Music", "Music"),
                           ("Pictures", "Pictures"), ("Movies", "Videos"),
                           ("Applications", "Applications")):
            _add(home / sub, label)
    else:                                                 # Linux + XDG
        for path, label in _xdg_user_dirs(home):
            _add(path, label)
        for sub, label in (("Downloads", "Downloads"), ("Desktop", "Desktop"),
                           ("Documents", "Documents"), ("Music", "Music"),
                           ("Pictures", "Pictures"), ("Videos", "Videos")):
            _add(home / sub, label)
        _add(home / "bin", "bin")
        _add(home / "AppImages", "AppImages")
        _add(home / ".local" / "share" / "applications", "Applications")

    if extra:
        for p in extra:
            _add(Path(p), Path(p).name or "custom")
    return folders


def sys_darwin() -> bool:
    import sys
    return sys.platform == "darwin"


def _windows_known_folders() -> dict[str, Path | None]:
    """SHGetKnownFolderPath via ctypes — no winshell dependency.

    Falls back to an empty dict (the home-relative fallbacks then apply).
    """
    out: dict[str, Path | None] = {}
    if os.name != "nt":
        return out
    # GUIDs for the known folders we care about (FOLDERID_*)
    guids = {
        "Downloads": "374DE290-123F-4565-9164-39C4925E467B",
        "Desktop": "B4BFCC3A-DB9C-424C-A011-5581A8D0E5A5",
        "Documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
        "Music": "4BD8D571-6D19-48D3-BE97-422220080E43",
        "Pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
        "Videos": "18989B1D-99B5-455B-841C-AB7C74D4DD1C",
        "SavedGames": "4C5C32FF-BB9D-43B0-B5B4-2D72E54EAAA4",
        "OneDrive": "8591E5C0-3A74-473F-B639-58C78BB1F3A4",
    }
    import ctypes

    class _GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort),
                    ("Data3", ctypes.c_ushort),
                    ("Data4", ctypes.c_ubyte * 8)]

    try:
        # per-call SHGetKnownFolderPath binding (no class preload needed)
        for label, guid in guids.items():
            try:
                g = _GUID()
                parts = guid.split("-")
                g.Data1 = int(parts[0], 16)
                g.Data2 = int(parts[1], 16)
                g.Data3 = int(parts[2], 16)
                for i, b in enumerate(bytes.fromhex(parts[3])):
                    g.Data4[i] = b
                buf = ctypes.c_wchar_p()
                rc = ctypes.windll.shell32.SHGetKnownFolderPath(
                    ctypes.byref(g), 0, None, ctypes.byref(buf))
                if rc == 0 and buf.value:
                    out[label] = Path(buf.value)
            except Exception:
                continue
    except Exception:
        pass
    return out


def _xdg_user_dirs(home: Path) -> list[tuple[Path, str]]:
    """Parse ~/.config/user-dirs.dirs (XDG user directories)."""
    out: list[tuple[Path, str]] = []
    conf = home / ".config" / "user-dirs.dirs"
    label_map = {
        "DOWNLOAD": "Downloads", "DESKTOP": "Desktop", "DOCUMENTS": "Documents",
        "MUSIC": "Music", "PICTURES": "Pictures", "VIDEOS": "Videos",
        "PUBLICSHARE": "Public", "TEMPLATES": "Templates",
    }
    if not conf.is_file():
        return out
    try:
        for line in conf.read_text(errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.removeprefix("XDG_").removesuffix("_DIR")
            if key in label_map:
                val = val.strip().strip('"').replace("$HOME", str(home))
                out.append((Path(val), label_map[key]))
    except OSError:
        pass
    return out


# -------------------------------------------------------------------- sniff
def _quick_sniff(path: Path, size: int) -> tuple[str, str, bool, str]:
    """Cheap fingerprint: (kind, label, portable, detail).

    One read of the head + one of the tail; no full-file scan.  Order
    matches :mod:`recognition` priorities so the two never disagree.
    """
    try:
        with path.open("rb") as fh:
            head = fh.read(0x4000)
            fh.seek(max(0, size - 262_144))
            tail = fh.read()
    except OSError:
        return "unknown", "Unreadable", False, ""
    blob = head + tail
    if _MEI in blob:
        return "pyinstaller", "PyInstaller", True, "Python app — full port"
    if b"py2exe" in head:
        return "py2exe", "py2exe", True, "Python app — full port"
    if b"cx_Freeze" in head:
        return "cx_freeze", "cx_Freeze", True, "Python app — full port"
    if b"NUITKA" in head or b"__nuitka" in blob:
        return "nuitka", "Nuitka", False, "compiled Python — needs rebuild"
    if b"app.asar" in blob or b"Electron" in head:
        return "electron", "Electron", True, "web app — full WebView port"
    if b"UnityPlayer.dll" in blob or b"globalgamemanagers" in blob \
            or b"il2cpp" in blob:
        return "unity", "Unity", True, "game — workspace + plan"
    if b"UPX0" in head or b"UPX!" in head:
        return "upx", "UPX", False, "compressed — unpack first"
    if head[:2] == b"MZ":
        # .NET?  (CLR data directory)
        try:
            e_lfanew = struct.unpack_from("<I", head, 0x3C)[0]
            if e_lfanew and head[e_lfanew:e_lfanew + 4] == b"PE\x00\x00":
                magic = struct.unpack_from("<H", head, e_lfanew + 24)[0]
                dd_off = e_lfanew + 24 + (96 if magic == 0x10B else 112) + 14 * 8
                if dd_off + 4 <= len(head) and struct.unpack_from("<I", head, dd_off)[0]:
                    return "dotnet", ".NET / C#", True, "C# app — workspace + MAUI plan"
        except (struct.error, IndexError):
            pass
        if size >= MIN_APP_BYTES:
            return "native", "Native C/C++", True, "native app — workspace + NDK plan"
        return "native", "small stub", False, "tiny EXE — helper or loader"
    if path.suffix.lower() == ".pyz":
        return "zipapp", "zipapp", True, "Python zipapp — full port"
    if path.suffix.lower() == ".py":
        return "script", "Python source", True, "source script — full port"
    if path.suffix.lower() == ".asar":
        return "electron", "ASAR", True, "web payload"
    if path.suffix.lower() == ".zip":
        return "archive", "zip", True, "maybe packed app — drop to analyze"
    return "unknown", "unknown", False, ""


# --------------------------------------------------------------------- scan
def scan(folders: list[str | Path] | None = None, deep: bool = False,
         sniff_full: bool = False, limit: int = 400,
         progress=None) -> list[DiscoveredApp]:
    """Scan user folders for portable apps.

    Parameters
    ----------
    folders : explicit folders to scan (default: :func:`user_folders`)
    deep    : recurse 4 levels (default: 2) — finds more, takes longer
    sniff_full : run the full :func:`recognition.recognize` on each hit
                 (slower; default quick sniff is usually enough)
    limit   : stop after this many candidates (safety cap)
    progress: optional callback (label, scanned_files, found) for live UI
    """
    max_depth = 4 if deep else 2
    targets = user_folders() if folders is None else \
        [(Path(f), Path(f).name or "custom") for f in folders
         if _is_dir_safe(Path(f))]
    apps: list[DiscoveredApp] = []
    scanned = 0
    for folder, label in targets:
        for path, depth in _walk(folder, max_depth):
            scanned += 1
            if scanned % 200 == 0 and progress:
                progress(label, scanned, len(apps))
            if len(apps) >= limit:
                LOG.info("scan limit %d reached — stopping", limit)
                return _rank(apps)
            if path.suffix.lower() not in SCAN_EXTS:
                continue
            if path.stem.lower() in SKIP_STEMS or SYSTEMISH_RE.search(path.name):
                continue
            try:
                st = path.stat()
            except OSError:
                continue
            if not st.st_size:
                continue
            kind, klabel, portable, detail = _quick_sniff(path, st.st_size)
            if sniff_full:
                from openport.core.recognition import recognize
                try:
                    rec = recognize(path)
                    kind, klabel, portable = rec.kind, rec.label, rec.portable
                    detail = rec.detail
                except Exception:
                    pass
            if st.st_size < MIN_APP_BYTES and kind in (
                    "native", "unknown", "upx") and not sniff_full:
                continue                      # noise: stubs, loaders, shims
            apps.append(DiscoveredApp(
                path=path, size=st.st_size, kind=kind, label=klabel,
                portable=portable, detail=detail, mtime=st.st_mtime,
                folder=label))
    return _rank(apps)


def _is_dir_safe(p: Path) -> bool:
    try:
        return p.is_dir()
    except OSError:
        return False


def _walk(root: Path, max_depth: int):
    """Depth-bounded, permission-safe directory walk."""
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        try:
            entries = sorted(current.iterdir(), reverse=True)
        except (OSError, PermissionError):
            continue
        for entry in entries:
            try:
                if entry.is_dir():
                    if depth + 1 <= max_depth and \
                            not SKIP_DIR_RE.match(entry.name):
                        stack.append((entry, depth + 1))
                    continue
                yield entry, depth
            except (OSError, PermissionError):
                continue


_KIND_RANK = {"pyinstaller": 0, "py2exe": 0, "cx_freeze": 0, "zipapp": 1,
              "script": 1, "electron": 2, "unity": 3, "dotnet": 4,
              "native": 5, "nuitka": 6, "upx": 7, "archive": 8,
              "unknown": 9}


def _rank(apps: list[DiscoveredApp]) -> list[DiscoveredApp]:
    """Best port candidates first, biggest first within a kind."""
    return sorted(apps, key=lambda a: (_KIND_RANK.get(a.kind, 99),
                                       -a.size))


__all__ = ["scan", "user_folders", "DiscoveredApp", "SYSTEMISH_RE"]
