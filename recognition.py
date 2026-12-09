"""OpenPort input recognition — one scanner, every input type.

v2.0: dropping a file on OpenPort no longer asks "is this PyInstaller?".
It asks "what IS this?" and routes to the right porter:

    PyInstaller onefile/onedir  ->  full Python port (v1 pipeline)
    py2exe (library.zip)        ->  full Python port
    cx_Freeze (lib/ pyc tree)   ->  full Python port
    zipapp .pyz / .pyz payload  ->  full Python port
    Electron (app.asar)         ->  WebView/TWA Android port (real APK)
    Unity (IL2CPP / Mono)       ->  porting plan + asset/scaffold flow
    .NET / C# / VB              ->  v2.1 porting workspace (MAUI scaffold,
                                   assets, WebView APK when webview-based)
    native C/C++ / Go           ->  v2.1 porting workspace (NDK scaffold,
                                   import forensics, WebView APK when CEF)
    Nuitka onefile              ->  honest explanation + rebuild guidance

Every function returns plain data (dicts / lists) so the CLI, the docs and
other hosts can share the same vocabulary.  Nothing here ever raises.
"""
from __future__ import annotations

import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------- types
PYINSTALLER = "pyinstaller"
PY2EXE = "py2exe"
CXFREEZE = "cx_freeze"
ZIPAPP = "zipapp"
ELECTRON = "electron"
UNITY = "unity"
NUITKA = "nuitka"
UPX = "upx"
DOTNET = "dotnet"
GO = "go"
MSVC_NATIVE = "native_msvc"
WEBVIEW2LOADER = "webview2loader"
UNKNOWN = "unknown"

_PY_LABEL = {
    PYINSTALLER: "PyInstaller",
    PY2EXE: "py2exe",
    CXFREEZE: "cx_Freeze",
    ZIPAPP: "zipapp",
}


@dataclass
class Recognized:
    kind: str = UNKNOWN
    label: str = ""
    portable: bool = False          # can OpenPort produce an Android port?
    python: bool = False             # is it a Python app at all?
    detail: str = ""                # human explanation
    hints: list[str] = field(default_factory=list)   # follow-up guidance
    extra: dict = field(default_factory=dict)       # porter payloads

    @property
    def route(self) -> str:
        """CLI routing target."""
        if self.kind in (PYINSTALLER, PY2EXE, CXFREEZE, ZIPAPP):
            return "python"
        if self.kind == ELECTRON:
            return "electron"
        if self.kind == UNITY:
            return "unity"
        if self.kind == DOTNET:
            return "dotnet"
        if self.kind in (MSVC_NATIVE, GO):
            return "native"
        return "explain"


def _head(data: bytes, n: int = 0x4000) -> bytes:
    return data[:n]


def _is_unity(path: Path, data: bytes) -> dict:
    """Unity games are folders on disk more than single EXEs.  Detect both."""
    marks = {
        "UnityPlayer.dll": b"UnityPlayer.dll",
        "globalgamemanagers": b"globalgamemanagers",
        "Unity data": b"UnityWebRequest",
        "il2cpp": b"il2cpp",
        "Mono": b"MonoBehaviour",
    }
    hits = [k for k, sig in marks.items() if sig in data]
    # side-car check: *_Data folder next to the exe
    exe_dir = path.parent
    data_dir = ""
    if path.suffix.lower() == ".exe":
        for child in exe_dir.glob("*_Data"):
            if (child / "globalgamemanagers").exists() or (child / "unity.default").exists() \
                    or (child / "data.unity3d").exists() or any(child.glob("il2cpp_data")):
                data_dir = child.name
                hits.append(f"{child.name}/ (sidecar)")
                break
    il2cpp = "il2cpp" in hits or bool(data_dir and list(path.parent.glob("*_Data/il2cpp_data")))
    return {"hits": hits, "data_dir": data_dir, "il2cpp": il2cpp,
            "mono": "MonoBehaviour" in hits and not il2cpp}


def _recognize_folder(path: Path) -> Recognized:
    """v2.2: a *folder* input — the way users actually drop Unity games.

    Resolution order (each hit is decisive):
    1. ``*_Data/globalgamemanagers`` (or il2cpp_data / data.unity3d) → Unity
    2. a Unity WebGL build (``index.html`` mentioning Unity/UnityLoader) → Unity
    3. ``app.asar`` / ``resources/app`` → Electron
    4. a zipapp ``*.pyz`` inside → zipapp
    5. exactly one / the largest ``*.exe`` inside → recognize *that*
       (covers "dropped the build output folder" for every packer)
    """
    try:
        children = sorted(path.iterdir())
    except OSError as exc:
        return Recognized(kind=UNKNOWN, label="Unreadable",
                          detail=f"Cannot list the folder: {exc}",
                          hints=["Check the folder permissions and retry."])
    # 1 — Unity *_Data sidecar
    for child in path.glob("*_Data"):
        if (child / "globalgamemanagers").exists() or (child / "data.unity3d").exists() \
                or (child / "il2cpp_data").exists() or (child / "unity.default").exists():
            il2cpp = (child / "il2cpp_data").exists()
            backend = "IL2CPP" if il2cpp else ("Mono" if (child / "Managed").exists() else "unknown")
            return Recognized(kind=UNITY, label=f"Unity ({backend})", portable=True,
                              python=False,
                              detail=f"Unity game folder ({child.name}, {backend} backend) — "
                                     "porting workspace + touch controls.",
                              hints=["Run:  openport port <folder>"],
                              extra={"entry": "openport.core.porters.unity",
                                     "data_dir": child.name, "il2cpp": il2cpp})
    # 2 — Unity WebGL build folder
    for html in path.rglob("index.html"):
        try:
            blob = html.read_bytes()[:0x2000]
        except OSError:
            continue
        if b"unity" in blob.lower() or b"UnityLoader" in blob:
            return Recognized(kind=UNITY, label="Unity (WebGL)", portable=True,
                              python=False,
                              detail="Unity WebGL build folder — wrapped into a real "
                                     "Android WebView APK with injected touch controls.",
                              hints=["Run:  openport port <folder>"],
                              extra={"entry": "openport.core.porters.unity"})
    # 3 — Electron
    for marker in ("app.asar", "resources/app.asar", "resources/app"):
        if (path / marker).exists():
            return Recognized(kind=ELECTRON, label="Electron", portable=True,
                              python=False,
                              detail="Electron app folder (app.asar found).",
                              extra={"entry": "openport.core.porters.electron"})
    # 4 — zipapp payload
    for child in children:
        if child.is_file() and child.suffix.lower() == ".pyz":
            return Recognized(kind=ZIPAPP, label="zipapp", portable=True, python=True,
                              detail="Python zipapp inside the folder.",
                              extra={"entry": "openport.core.packagers.zipapp"})
    # 5 — the main executable inside (UnityPlayer.dll sidecar → Unity first)
    exes = [c for c in children if c.is_file() and c.suffix.lower() == ".exe"]
    if (path / "UnityPlayer.dll").exists() and exes:
        return Recognized(kind=UNITY, label="Unity", portable=True, python=False,
                          detail="Unity game folder (UnityPlayer.dll + launcher EXE).",
                          extra={"entry": "openport.core.porters.unity"})
    if exes:
        main = max(exes, key=lambda c: c.stat().st_size if c.exists() else 0)
        inner = recognize(main)
        inner.detail = f"{main.name} inside this folder — {inner.detail}"
        return inner
    return Recognized(kind=UNKNOWN, label="Folder with no app",
                      portable=False, python=False,
                      detail="No executable, Unity data folder, Electron payload or "
                             "zipapp found in this folder.",
                      hints=["Drop the app's build folder: the EXE + its data files.",
                             "Or drop the EXE itself."])


def recognize(path: Path) -> Recognized:
    """Classify any input file in one pass.  Never raises."""
    path = Path(path)
    if path.is_dir():                      # v2.2 — folders are first-class input
        return _recognize_folder(path)
    data = b""
    try:
        data = path.read_bytes()
    except OSError as exc:
        return Recognized(kind=UNKNOWN, label="Unreadable",
                          detail=f"Cannot read the file: {exc}",
                          hints=["Close any program holding it (antivirus?) and retry."])
    name = path.name.lower()

    # ---------------------------------------------------------- Python zoo
    if data.rfind(b"MEI\x0c\x0b\x0a\x0b\x0e") != -1:
        return Recognized(kind=PYINSTALLER, label="PyInstaller",
                          portable=True, python=True,
                          detail="PyInstaller onefile/onedir executable — full port pipeline.",
                          extra={"entry": "openport.core.extractor"})
    if b"py2exe" in _head(data) or name.endswith((".zip",)) and b"PYTHONSCRIPT" in data[:0x10000]:
        return Recognized(kind=PY2EXE, label="py2exe", portable=True, python=True,
                          detail="py2exe application (embedded library.zip).",
                          extra={"entry": "openport.core.packagers.py2exe"})
    # cx_Freeze: launcher + lib/pythonXY.dll + pycs — onedir style
    if b"cx_Freeze" in _head(data):
        return Recognized(kind=CXFREEZE, label="cx_Freeze", portable=True, python=True,
                          detail="cx_Freeze application.", 
                          hints=["cx_Freeze needs the whole build folder (the EXE + lib/)."],
                          extra={"entry": "openport.core.packagers.cxfreeze"})
    if name.endswith(".pyz") or data[:4] == b"BI\x0a\x0d" or \
            (name.endswith(".py") and data[:2] != b"MZ" and data[:4] != b"\x7fELF"):
        return Recognized(kind=ZIPAPP, label="zipapp / source", portable=True, python=True,
                          detail="Python zipapp or source script — port directly.",
                          extra={"entry": "openport.core.packagers.zipapp"})

    # ------------------------------------------------------------ Electron
    if b"app.asar" in data or b"Electron" in _head(data) or b"electron.exe" in data.lower():
        return Recognized(kind=ELECTRON, label="Electron", portable=True, python=False,
                          detail="Electron desktop app — ported to an Android WebView/TWA shell.",
                          extra={"entry": "openport.core.porters.electron"})

    # ---------------------------------------------------------------- Unity
    unity = _is_unity(path, data)
    if unity["hits"]:
        backend = "IL2CPP" if unity["il2cpp"] else ("Mono" if unity["mono"] else "unknown")
        return Recognized(kind=UNITY, label=f"Unity ({backend})", portable=True, python=False,
                          detail=f"Unity game/application ({backend} scripting backend). "
                                 "OpenPort extracts the assets and produces a porting plan; "
                                 "a full rebuild needs the original Unity project (see docs/UNITY.md).",
                          hints=["Full game folder (EXE + *_Data) gives the best results."],
                          extra={"entry": "openport.core.porters.unity", **unity})

    # ------------------------------------------------------------- packers
    head = _head(data)
    if b"UPX0" in head or b"UPX!" in head:
        return Recognized(kind=UPX, label="UPX-compressed", portable=False, python=False,
                          detail="UPX-compressed binary — the payload is hidden.",
                          hints=["Rebuild without UPX (remove --upx-dir from PyInstaller)."])
    if b"NUITKA" in head or b"__nuitka" in data or b"nuitka" in data[:0x20000].lower():
        return Recognized(kind=NUITKA, label="Nuitka", portable=False, python=True,
                          detail="Nuitka compiles Python to native machine code — there is no "
                                 "Python bytecode left to extract.",
                          hints=["Rebuild the app with PyInstaller to get a portable archive:",
                                 "    pyinstaller --onefile main.py",
                                 "Then drop that EXE here — the port proceeds normally."])

    # ----------------------------------------------------------- non-Python
    if b"CreateCoreWebView2EnvironmentWithOptions" in data or b"WebView2Loader" in data:
        return Recognized(kind=WEBVIEW2LOADER, label="WebView2 runtime component",
                          portable=False, python=False,
                          detail="This is the Microsoft WebView2 *helper* library that pywebview "
                                 "apps ship next to the app EXE — not the application itself.",
                          hints=["Drop the MAIN application executable instead:",
                                 "the larger file, built by PyInstaller, usually several MB."])
    if data[:2] == b"MZ":
        e_lfanew = struct.unpack_from("<I", data, 0x3C)[0] if len(data) > 0x40 else 0
        if e_lfanew and data[e_lfanew:e_lfanew + 4] == b"PE\x00\x00":
            try:
                opt_off = e_lfanew + 24
                magic = struct.unpack_from("<H", data, opt_off)[0]
                dd_off = opt_off + (96 if magic == 0x10B else 112)
                clr_rva, _ = struct.unpack_from("<II", data, dd_off + 14 * 8)
                if clr_rva:
                    return Recognized(kind=DOTNET, label=".NET", portable=True, python=False,
                                      detail=".NET (C#/VB) application — v2.1 porting workspace: "
                                             "assembly analysis, icon recovery, MAUI scaffold, "
                                             "and a WebView APK when the app is webview-based.",
                                      hints=["Port it now:  openport port <exe>",
                                             "CefSharp/WebView2 apps get a full WebView APK project."],
                                      extra={"entry": "openport.core.porters.dotnet"})
            except (struct.error, IndexError):
                pass
        if b"go:buildid" in data or b"/usr/local/go/src" in data or b"runtime.main" in head:
            return Recognized(kind=GO, label="Go", portable=True, python=False,
                              detail="Go application (native machine code) — v2.1 porting "
                                     "workspace with NDK/gomobile plan and import forensics.",
                              hints=["Port it now:  openport port <exe>",
                                     "With source: gomobile bind makes an AAR in one step."],
                              extra={"entry": "openport.core.porters.native"})
        if b"Rich" in head[:0x40] or b"MSVC" in head or b"msvcrt" in head:
            return Recognized(kind=MSVC_NATIVE, label="Native C/C++", portable=True, python=False,
                              detail="Native C/C++ application (MSVC toolchain) — v2.1 porting "
                                     "workspace: import-table forensics, framework "
                                     "fingerprints, NDK scaffold, icon recovery.",
                              hints=["Port it now:  openport port <exe>",
                                     "CEF-based apps get a full WebView APK project.",
                                     "With source: the NDK scaffold builds a JNI-ready APK."],
                              extra={"entry": "openport.core.porters.native"})
        # last chance inside the PE branch: any well-formed, non-CLR,
        # non-Go PE of real size is a native app no matter which compiler
        # (MinGW, clang, IAR…) built it — route it to the native porter.
        try:
            if len(data) > 64 * 1024 and e_lfanew and data[e_lfanew:e_lfanew + 4] == b"PE\x00\x00":
                return Recognized(kind=MSVC_NATIVE, label="Native binary", portable=True,
                                  python=False,
                                  detail="Native machine-code application — v2.1 porting "
                                         "workspace with import forensics, NDK scaffold and "
                                         "icon recovery.",
                                  hints=["Port it now:  openport port <exe>"],
                                  extra={"entry": "openport.core.porters.native"})
        except (struct.error, IndexError):
            pass
    return Recognized(kind=UNKNOWN, label="Unknown binary", portable=False, python=False,
                      detail="No known packer fingerprint found.",
                      hints=["If this is a Python app, rebuild it with PyInstaller:",
                             "    pyinstaller --onefile main.py"])


def human_kb(n: int) -> str:
    return f"{n / 1024:.0f} KB" if n < 1024 * 1024 else f"{n / 1024 / 1024:.1f} MB"
