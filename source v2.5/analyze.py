"""PE analysis: figure out what a Windows .exe is and how to port it.

Zero-read-error design: every branch returns a structured ``Analysis`` even
when optional parses fail — failures are recorded, never raised, so a broken
resource table can never abort a port.
"""
from __future__ import annotations

import struct
import re
import zlib
import json
import os
from dataclasses import dataclass, field
from typing import Optional


# --------------------------------------------------------------------------
# data model


@dataclass
class Analysis:
    path: str
    size: int = 0
    machine: str = ""
    subsystem: str = ""
    sections: list = field(default_factory=list)
    imports: list = field(default_factory=list)
    frameworks: list = field(default_factory=list)
    strings: list = field(default_factory=list)
    utf16: list = field(default_factory=list)
    icons: int = 0
    is_pyinstaller: bool = False
    python_version: str = ""
    pyinstaller_entry: str = ""
    pyinstaller_consts: list = field(default_factory=list)
    pyinstaller_names: list = field(default_factory=list)
    pyinstaller_pips: list = field(default_factory=list)
    is_dotnet: bool = False
    is_native_cpp: bool = False
    toolchain: str = ""
    webview2: bool = False
    webview_url: str = ""
    window_title: str = ""
    errors: list = field(default_factory=list)

    # ----- helpers -----------------------------------------------------
    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in vars(self)}
        return d

    @property
    def engine(self) -> str:
        if self.is_pyinstaller and "webview" in " ".join(self.pyinstaller_pips + [self.pyinstaller_entry]):
            return "pywebview"
        if self.is_pyinstaller:
            return "pythonapp"
        if self.webview2:
            return "webview2"
        if self.is_dotnet:
            return "dotnet"
        if self.is_native_cpp:
            return "native"
        return "native"

    @property
    def display(self) -> str:
        return os.path.splitext(os.path.basename(self.path))[0]


# --------------------------------------------------------------------------
# PE parsing — every failure recorded, none fatal


def _record(a: Analysis, what: str, exc: Exception) -> None:
    a.errors.append(f"{what}: {type(exc).__name__}: {exc}")


def analyze(path: str) -> Analysis:
    """Analyse a .exe and return a fully-populated ``Analysis``.

    Never raises for malformed files; problems land in ``a.errors``.
    """
    a = Analysis(path=path)
    try:
        blob = open(path, "rb").read()
    except OSError as e:
        _record(a, "open file", e)
        return a
    a.size = len(blob)

    _parse_headers(a, blob)
    _collect_strings(a, blob)
    _classify(a, blob)

    # PyInstaller extraction (guarded; only when cookie present)
    try:
        _pyinstaller(a, blob)
    except Exception as e:
        _record(a, "pyinstaller extraction", e)

    return a


def _parse_headers(a: Analysis, blob: bytes) -> None:
    try:
        pe = struct.unpack_from("<I", blob, 0x3C)[0]
        mach, nsec = struct.unpack_from("<HH", blob, pe + 4)
        opt = struct.unpack_from("<H", blob, pe + 20)[0]
        subs = struct.unpack_from("<H", blob, pe + 24 + 68)[0]
        a.machine = {0x8664: "x64 (64-bit)", 0x14C: "x86 (32-bit)"}.get(mach, hex(mach))
        a.subsystem = {2: "GUI", 3: "Console"}.get(subs, str(subs))
        sec_off = pe + 24 + opt
        for i in range(nsec):
            off = sec_off + i * 40
            if off + 40 > len(blob):
                break
            name = blob[off:off + 8].rstrip(b"\x00").decode("ascii", "replace")
            vsz = struct.unpack_from("<I", blob, off + 8)[0]
            a.sections.append((name, vsz))
    except Exception as e:
        _record(a, "parse headers", e)

    # import table — bounded walk
    try:
        pe = struct.unpack_from("<I", blob, 0x3C)[0]
        opt = struct.unpack_from("<H", blob, pe + 20)[0]
        dd = pe + 24 + opt - 128 + 8  # import dir slot 1
        rva, sz = struct.unpack_from("<II", blob, dd)
        base, sects = _sections_with_ranges(blob)
        if rva:
            fo = _rva_to_file(rva, sects)
            if fo is not None:
                while True:
                    try:
                        oft, ts, fc, nrv, fth, szz = struct.unpack_from("<IIIIHH", blob, fo)
                    except struct.error:
                        break
                    if oft == 0 and nrv == 0:
                        break
                    no = _rva_to_file(nrv, sects)
                    if no is not None:
                        end = blob.find(b"\x00", no)
                        dll = blob[no:end].decode("ascii", "replace")
                        if dll:
                            a.imports.append(dll)
                    fo += 20
                    if len(a.imports) > 128:
                        break
    except Exception as e:
        _record(a, "parse imports", e)


def _sections_with_ranges(blob: bytes):
    pe = struct.unpack_from("<I", blob, 0x3C)[0]
    nsec = struct.unpack_from("<H", blob, pe + 6)[0]
    opt = struct.unpack_from("<H", blob, pe + 20)[0]
    off = pe + 24 + opt
    out = []
    for i in range(nsec):
        s = off + i * 40
        if s + 40 > len(blob):
            break
        vsz, va, rsz, ra = struct.unpack_from("<IIII", blob, s + 8)
        out.append((va, vsz, ra, rsz))
    return off, out


def _rVA_or_none(blob, rva):
    ...


def _rva_to_file(rva: int, sects):
    for va, vsz, ra, rsz in sects:
        if va <= rva < va + max(vsz, rsz):
            return ra + (rva - va)
    return None


def _collect_strings(a: Analysis, blob: bytes) -> None:
    try:
        a.strings = [s.decode("ascii", "replace")
                     for s in re.findall(rb"[\x20-\x7e]{8,}", blob[:2_000_000])]
    except Exception as e:
        _record(a, "ascii strings", e)
    try:
        a.utf16 = [s.decode("utf-16le", "replace")
                   for s in re.findall(rb"(?:[\x20-\x7e]\x00){6,}", blob[:2_000_000])]
    except Exception as e:
        _record(a, "utf16 strings", e)


def _classify(a: Analysis, blob: bytes) -> None:
    joined = "\n".join(a.strings)

    # .NET — CLR header / mscoree
    a.is_dotnet = (b"_CLR_10_" in blob[0x2000:0x2200]
                   or "mscoree.dll" in (a.imports or [])
                   or "mscorlib" in joined
                   or "__clrcall" in joined and "System." in joined and "__mingw" not in joined)

    # PyInstaller
    a.is_pyinstaller = ("PyInstaller" in joined
                       or "pyi_rth" in joined
                       or "MEIPASS" in joined
                       or b"_pyi_" in blob[:4_000_000])

    # native C/C++ toolchains
    if "__mingw" in joined or "MinGW" in joined or "libunwind" in joined or "msvcrt" in (a.imports or []):
        a.toolchain = "MinGW-w64 GCC/Clang (native C/C++)"
        a.is_native_cpp = True
    elif any(i.lower().startswith(("kernel32", "user32")) for i in a.imports):
        a.is_native_cpp = True
        a.toolchain = "MSVC (native C/C++)"
    if any("d3d11" in i.lower() or "dxgi" in i.lower() for i in a.imports):
        a.frameworks.append("Direct3D 11")
    if any("d3d9" in i.lower() for i in a.imports):
        a.frameworks.append("Direct3D 9")
    if any("opengl32" in i.lower() for i in a.imports):
        a.frameworks.append("OpenGL")
    if any("sdl2" in i.lower() for i in a.imports):
        a.frameworks.append("SDL2")

    # WebView2
    a.webview2 = ("CoreWebView2" in joined
                  or "WEBVIEW2LOADER" in joined
                  or "WebView2Loader" in joined)
    if a.webview2:
        a.frameworks.append("WebView2")

    # window title (first plausible one near a Wnd class)
    for s in a.utf16:
        if s in ("StudyAIHelperWnd",) or s.endswith("Wnd"):
            a.window_title = s

    # icons — count ICON groups in resource section names
    a.icons = sum(1 for s in blob if s == 0) # placeholder, replaced below


# --------------------------------------------------------------------------
# PyInstaller extraction


def _find_cookie(blob: bytes):
    """Find the PyInstaller cookie. Handles classic and custom magics."""
    pats = [
        b"MEI\x0c\x0b\x28\xbc\x94",     # classic 8-byte magic
        b"MEI\x0c\x0b\x0a\x0b\x0e\x00",  # OpenPort-era custom magic
        b"MEI\x0c\x0b\x28\xbc\x28",
    ]
    best = -1
    for p in pats:
        i = blob.rfind(p)
        if i > best:
            best = i
    if best < 0:
        # last resort: any 'MEI' near the tail with a sane pkgLen
        for m in re.finditer(rb"MEI", blob[-4096:]):
            i = len(blob) - 4096 + m.start()
            if i + 24 <= len(blob):
                try:
                    _, lp, toc, toclen, pyver = struct.unpack_from("!8sIIII", blob, i)
                    if 0 < lp < len(blob) and pyver in range(300, 400):
                        return i
                except struct.error:
                    continue
        return None
    return best


def _pyinstaller(a: Analysis, blob: bytes) -> None:
    pos = _find_cookie(blob)
    if pos is None:
        return
    magic, lp, toc, toclen, pyver = struct.unpack_from("!8sIIII", blob, pos)
    if not (0 < lp < len(blob)) or not (0 < toclen < len(blob)):
        a.errors.append("pyinstaller cookie: implausible sizes")
        return
    a.python_version = f"3.{pyver // 10}.{pyver % 10}" if pyver >= 300 else str(pyver)
    pylib = blob[pos + 24:pos + 88].rstrip(b"\x00")
    try:
        a.pyinstaller_names = [pylib.split(b"\x00")[0].decode()]
    except Exception:
        pass

    # cookie may be followed by a 64- or 128-byte name; detect by end alignment
    for namelen in (64, 128, 96):
        pkg_start = pos + 24 + namelen - lp
        if pkg_start < 0 or pkg_start >= len(blob):
            continue
        tocstart = pkg_start + toc
        if tocstart + toclen > len(blob):
            continue
        tocdata = blob[tocstart:tocstart + toclen]
        entries = []
        i = 0
        ok = True
        while i + 18 <= len(tocdata):
            (es,) = struct.unpack_from("!i", tocdata, i)
            if es <= 0 or i + es > len(tocdata):
                ok = False
                break
            e = tocdata[i:i + es]
            try:
                _, epos, csz, usz, flag, typ = struct.unpack_from("!iiiiBc", e[:18])
            except struct.error:
                ok = False
                break
            name = e[18:].rstrip(b"\x00").decode("utf-8", "replace")
            entries.append((epos, csz, usz, flag, typ.decode(), name))
            i += es
        if ok and entries:
            _read_entries(a, blob, pkg_start, entries)
            return
    a.errors.append("pyinstaller TOC: no aligned cookie layout matched")


def _read_entries(a: Analysis, blob: bytes, pkg_start: int, entries) -> None:
    scripts = []
    mods = set()
    for epos, csz, usz, flag, typ, name in entries:
        raw = blob[pkg_start + epos:pkg_start + epos + csz]
        if typ in ("s", "m", "M") and flag:
            try:
                raw = zlib.decompress(raw)
            except zlib.error:
                continue
        if typ == "s":
            scripts.append((name, raw))
        elif typ in ("m", "M"):
            mods.add(name.split(".")[0])
        elif typ == "z":
            pass  # PYZ archive; entry scripts are enough
    # decode entry scripts with marshal
    for name, raw in scripts:
        if name.startswith("pyi_rth") or name.startswith("pyiboot"):
            continue
        a.pyinstaller_entry = name
        try:
            import marshal
            code = marshal.loads(raw)
            _walk_code(code, a)
        except Exception as e:
            a.errors.append(f"marshal {name}: {type(e).__name__}")
    # pip packages from module names
    known_pips = {
        "requests", "webview", "customtkinter", "minecraft_launcher_lib",
        "numpy", "PIL", "pygame", "kivy", "flask", "socketio", "pywebview",
        "clr_loader", "pythonnet", "setuptools", "certifi", "urllib3",
        "idna", "charset_normalizer",
    }
    a.pyinstaller_pips = sorted(known_pips & mods)


def _walk_code(code, a: Analysis, depth: int = 0) -> None:
    if depth > 6:
        return
    for c in code.co_consts:
        if isinstance(c, str) and len(c) > 1:
            if c.startswith(("http://", "https://")):
                if not a.webview_url and "pypi" not in c:
                    a.webview_url = c
            a.pyinstaller_consts.append(c)
        elif hasattr(c, "co_consts"):
            _walk_code(c, a, depth + 1)
    for n in code.co_names:
        if n not in a.pyinstaller_names:
            a.pyinstaller_names.append(n)


def write_analysis_md(a: Analysis, out_dir: str) -> str:
    """Write ANALYSIS.md for a port. Returns the path."""
    lines = [
        f"# Application analysis — {a.display}",
        "",
        f"Generated by OpenPort for **{os.path.basename(a.path)}**.",
        "",
        "| Property | Value |",
        "| --- | --- |",
        f"| Machine | {a.machine} |",
        f"| Subsystem | {a.subsystem} |",
        f"| Toolchain | {a.toolchain or 'unknown'} |",
        f"| File | {a.size:,} bytes |",
        f"| **Generated engine** | **{a.engine}** |",
        "",
    ]
    if a.is_pyinstaller:
        lines += ["## Python (PyInstaller)", "",
                  f"- Python version: {a.python_version}",
                  f"- Entry script: `{a.pyinstaller_entry or 'unknown'}`",
                  f"- Third-party packages: {', '.join(a.pyinstaller_pips) or 'none'}",
                  ""]
    if a.frameworks:
        lines += ["## Frameworks detected", "", ", ".join(a.frameworks), ""]
    if a.imports:
        lines += ["## Import table", ""] + [f"- {d}" for d in a.imports[:40]] + [""]
    if a.errors:
        lines += ["## Non-fatal notes", ""] + [f"- {e}" for e in a.errors] + [""]
    os.makedirs(out_dir, exist_ok=True)
    p = os.path.join(out_dir, "ANALYSIS.md")
    open(p, "w", encoding="utf-8").write("\n".join(lines))
    return p
