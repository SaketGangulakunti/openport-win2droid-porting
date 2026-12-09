"""OpenPort Analyzer — the first pipeline stage.

Reads a Windows PE executable, detects PyInstaller packaging, inventories
modules, extracts identity metadata and icons, and computes the Android
compatibility score.  Everything here is read-only: extraction happens later.
"""
from __future__ import annotations

import hashlib
import io
import struct
from pathlib import Path

from openport.core import bytecode as bc
from openport.core import compat_db
from openport.core.extractor import ExtractionError, PyInstallerArchive
from openport.core.logging_setup import get_logger
from openport.core.models import (
    AnalysisResult,
    AppMetadata,
    Finding,
    ModuleInfo,
    PackagingKind,
    PortStrategy,
    Severity,
    UiFramework,
)

LOG = get_logger("analyzer")

# v2.2.1: the stdlib root table lives in compat_db — one table for the
# analyzer (module classification), the generator (pip resolution) and the
# coverage tests.
_STDLIB_TOP = compat_db.STDLIB_TOP


# --------------------------------------------------------------------- PE
def _pe_manual(path: Path, data: bytes) -> tuple:
    """Pure-stdlib PE header fallback used when :mod:`pefile` is missing or
    fails (v1.1: analysis must never die because an optional dependency is
    absent on the user's machine — that produced the false "input not
    supported" / "analysis failed" errors)."""
    machine = subsystem = ""
    sections: list[tuple[str, int, int]] = []
    try:
        e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
        if data[e_lfanew:e_lfanew + 4] != b"PE\x00\x00":
            raise ValueError("bad PE signature")
        (mach,) = struct.unpack_from("<H", data, e_lfanew + 4)
        machine = {0x8664: "x86_64", 0x14C: "x86", 0xAA64: "arm64"}.get(mach, hex(mach))
        opt_off = e_lfanew + 24
        (sub,) = struct.unpack_from("<H", data, opt_off + 68)
        subsystem = {2: "gui", 3: "console"}.get(sub, str(sub))
        (nsec,) = struct.unpack_from("<H", data, e_lfanew + 6)
        sec_off = opt_off + struct.unpack_from("<H", data, e_lfanew + 20)[0]
        for i in range(min(nsec, 32)):
            base = sec_off + i * 40
            name = data[base:base + 8].rstrip(b"\x00").decode(errors="replace")
            vaddr, _vsz, _rawsz = struct.unpack_from("<III", data, base + 12)
            sections.append((name, vaddr, _rawsz))
    except (struct.error, ValueError, IndexError) as exc:
        LOG.warning("manual PE parse incomplete: %s", exc)
    return None, machine, subsystem, sections, "", "", "", ""


def _elf_basic(data: bytes) -> tuple:
    """Linux PyInstaller builds carry the *same* appended CArchive; accept
    them (WSL/cross-check builds) with a minimal ELF header read."""
    machine = ""
    try:
        (mach,) = struct.unpack_from("<H", data, 18)
        machine = {0x3E: "x86_64", 0xB7: "aarch64", 0x03: "x86", 0x28: "arm"}.get(mach, hex(mach))
    except struct.error:
        pass
    return None, machine, "", [], "", "", "", ""


def _pe_basic(path: Path, data: bytes) -> tuple:
    """Parse with :mod:`pefile` when available; fall back to the stdlib
    parser otherwise.  A missing optional package is a *warning*, never a
    fatal analysis failure."""
    if data[:4] == b"\x7fELF":
        return _elf_basic(data)
    try:
        import pefile  # noqa: WPS433
    except ImportError:
        LOG.warning("pefile is not installed — using built-in PE parser. "
                    "Run: pip install pefile  (or rebuild OpenPort with build_exe.bat)")
        return _pe_manual(path, data)
    try:
        pe = pefile.PE(str(path))
    except Exception as exc:
        LOG.warning("pefile failed (%s) — using built-in PE parser", exc)
        return _pe_manual(path, data)
    machine = {0x8664: "x86_64", 0x14c: "x86", 0xAA64: "arm64"}.get(pe.FILE_HEADER.Machine, hex(pe.FILE_HEADER.Machine))
    subsystem = {2: "gui", 3: "console"}.get(pe.OPTIONAL_HEADER.Subsystem, str(pe.OPTIONAL_HEADER.Subsystem))
    sections = [(s.Name.rstrip(b"\x00").decode(errors="replace"), s.VirtualAddress, s.SizeOfRawData) for s in pe.sections]

    product = version = company = description = ""
    try:
        for finfo in getattr(pe, "FileInfo", []) or []:
            for entry in finfo:
                if entry.Key == b"StringFileInfo":
                    for table in entry.StringTable:
                        for k, v in table.entries.items():
                            k = k.decode(errors="replace"); v = v.decode(errors="replace")
                            if k == "ProductName":
                                product = v
                            elif k == "FileVersion":
                                version = v
                            elif k == "CompanyName":
                                company = v
                            elif k == "FileDescription":
                                description = v
    except Exception as exc:
        LOG.debug("version-info parse skipped: %s", exc)
    return pe, machine, subsystem, sections, product, version, company, description


def _pe_icon_pngs(pe, limit: int = 9) -> list[bytes]:
    """Extract RT_ICON payloads and convert them to PNG bytes.

    Returns an empty list when ``pe`` is unavailable (manual PE fallback)
    or Pillow is missing — icons are cosmetic, never fatal (v1.1).
    """
    if pe is None:
        return []
    try:
        from openport.core.dib import dib_to_png
    except ImportError:
        LOG.warning("Pillow not installed — icon extraction skipped. "
                    "Run: pip install Pillow")
        return []
    icons: list[bytes] = []
    res = getattr(pe, "DIRECTORY_ENTRY_RESOURCE", None)
    if not res:
        return []

    def _raw(entry_leaf) -> bytes:
        st = entry_leaf.data.struct
        return bytes(pe.get_data(st.OffsetToData, st.Size))

    icon_datas: dict[int, bytes] = {}
    for e in res.entries:
        if e.id == 3:  # RT_ICON
            for sub in e.directory.entries:
                for leaf in sub.directory.entries:
                    icon_datas[sub.id] = _raw(leaf)

    for e in res.entries:
        if e.id != 14:  # RT_GROUP_ICON
            continue
        for sub in e.directory.entries:
            for leaf in sub.directory.entries:
                grp = _raw(leaf)
                # GRPICONDIR: reserved(2) type(2) count(2), entries of 14 bytes
                count = struct.unpack("<H", grp[4:6])[0]
                for i in range(min(count, limit)):
                    off = 6 + i * 14
                    (icon_id,) = struct.unpack("<H", grp[off + 12:off + 14])
                    raw = icon_datas.get(icon_id)
                    if not raw:
                        continue
                    png = dib_to_png(raw)
                    if png:
                        icons.append(png)
    LOG.info("decoded %d icon images", len(icons))
    return icons


# drive-letter or UNC path inside string constants
_WIN_PATH_RE = __import__("re").compile(r"^[A-Za-z]:[\\/]|^\\\\")


def _detect_packer(path: Path) -> str:
    """Detect UPX/Nuitka style packers (before PyInstaller check)."""
    data = path.read_bytes()
    if b"UPX0" in data[:0x4000] or b"UPX!" in data[:0x4000]:
        return "UPX"
    if b"NUITKA" in data[:0x4000]:
        return "Nuitka"
    if b"cx_Freeze" in data[:0x4000]:
        return "cx_Freeze"
    return ""


# ------------------------------------------------------------------ what is
def _classify_non_pyinstaller(data: bytes, exe: Path) -> str | None:
    """v1.1.1: when a file is *not* PyInstaller, say exactly what it IS.

    The generic 'input not supported' rejection was the #1 user complaint:
    Conundrum.exe/StudyAI.exe looked identical to a genuinely unsupported
    binary.  These fingerprints separate the cases and give the user an
    actionable message for each.
    """
    head = data[:0x2000]
    # --- a DLL dropped by mistake (pywebview apps ship several support DLLs)
    if b"CreateCoreWebView2EnvironmentWithOptions" in data or \
            b"WebView2Loader.dll" in data:
        return (
            "You dropped a Microsoft WebView2 runtime component "
            "(WebView2Loader) — the helper library that pywebview/WebView2 apps "
            "ship *next to* the application EXE, not the app itself.\n\n"
            "Fix: open the folder where StudyAI.exe lives and drop the MAIN "
            "executable (the larger one, usually several MB and built by "
            "PyInstaller). If the folder has a sub-folder like '_internal' or "
            "many .pyd/.dll files, the main EXE is at the top of that folder."
        )
    # --- .NET assembly (C#/VB), not Python at all
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0] if data[:2] == b"MZ" else 0
    if e_lfanew:
        try:
            opt_off = e_lfanew + 24
            magic = struct.unpack_from("<H", data, opt_off)[0]
            dd_off = opt_off + (96 if magic == 0x10B else 112)
            clr_rva, _ = struct.unpack_from("<II", data, dd_off + 14 * 8)
            if clr_rva:
                return (
                    "This is a .NET (C#/Visual Basic) application, not a Python "
                    "app. OpenPort ports Python-built executables; .NET apps need "
                    "a different toolchain (e.g. dotnet maui or Xamarin)."
                )
        except (struct.error, IndexError):
            pass
    # --- Go binaries
    if b"go:buildid" in data or b"/usr/local/go/src" in data or \
            b"runtime.main" in head:
        return (
            "This is a Go application, not a Python app. Go builds to native "
            "machine code — porting it to Android means recompiling with "
            "gomobile, not Python translation."
        )
    # --- MSVC native C/C++ (rich header / MSVC runtime strings)
    if b"Rich" in head or b"Microsoft Visual C++ Runtime" in data or \
            b"msvcrt" in head:
        return (
            "This is a native C/C++ application (MSVC toolchain), not a "
            "Python app. Native ports require the original source code and an "
            "Android NDK rebuild — out of scope for OpenPort v1."
        )
    # --- Electron / Node
    if b"electron.exe" in data.lower() or b"v8_context_snapshot" in data or \
            b"node_modules" in data:
        return (
            "This looks like an Electron (Node.js) application, not a Python "
            "app. Electron apps already have web-centric migration paths "
            "(capacitor / tauri mobile)."
        )
    return None


# ------------------------------------------------------------------ stage
def analyze(exe_path: str | Path, icon_out_dir: Path | None = None) -> AnalysisResult:
    """Run the full analysis stage.  Returns an :class:`AnalysisResult`.

    Raises ``ExtractionError`` when the file is not PyInstaller — the caller
    turns that into the graceful "unsupported input" flow.
    """
    exe = Path(exe_path)
    try:
        data = exe.read_bytes()
    except PermissionError as exc:
        raise ExtractionError(
            f"Cannot read {exe.name}: the file is locked (antivirus or another program "
            f"may hold it). Close it and retry. ({exc})") from exc
    except OSError as exc:
        raise ExtractionError(f"Cannot read {exe}: {exc}") from exc
    if data[:2] != b"MZ" and data[:4] != b"\x7fELF":
        raise ExtractionError(
            f"{exe.name} is not an executable (no MZ/ELF header). OpenPort ports "
            "PyInstaller-built executables; scripts and other formats are rejected here.")
    metadata = AppMetadata(
        exe_path=exe,
        file_size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )

    pe, machine, subsystem, sections, product, version, company, description = _pe_basic(exe, data)
    metadata.machine, metadata.subsystem, metadata.sections = machine, subsystem, sections
    metadata.product_name, metadata.file_version, metadata.company, metadata.description = (
        product, version, company, description)

    packer = _detect_packer(exe)
    if packer and packer != "PyInstaller":
        raise ExtractionError(
            f"Unsupported packer detected: {packer}. OpenPort v1 supports PyInstaller executables only."
        )

    archive = PyInstallerArchive(data, exe.name)
    if not PyInstallerArchive.is_pyinstaller(data):
        if b"UPX!" in data[:0x4000] or b"UPX0" in data[:0x4000]:
            raise ExtractionError(
                "This EXE is UPX-compressed, which hides the PyInstaller archive. "
                "Rebuild the app without UPX (drop --upx-dir / remove upx from PATH) "
                "and OpenPort will accept it.")
        specific = _classify_non_pyinstaller(data, exe)
        if specific:
            LOG.info("classified non-PyInstaller input: %s", specific.splitlines()[0])
            raise ExtractionError(specific)
        raise ExtractionError(
            "No PyInstaller archive found. OpenPort v1 ports PyInstaller-packaged "
            "executables (onefile & onedir); native/MSVC, .NET, Nuitka and cx_Freeze "
            "builds are out of scope for v1.\n\n"
            "Tip: if this file came from the app's build output folder, look for "
            "the main PyInstaller EXE next to it — support DLLs and loaders "
            "(WebView2Loader.dll, VCRUNTIME, etc.) are not analyzable inputs.")
    try:
        archive.parse()
    except ExtractionError:
        raise
    except Exception as exc:  # defensive: never let a parser bug look like "unsupported"
        raise ExtractionError(
            f"PyInstaller archive detected but could not be parsed: {exc}") from exc

    # ------------------------------------------------------------ identity
    result = AnalysisResult(
        metadata=metadata,
        packaging=archive.packaging_kind,
        python_version=archive.python_version,
        python_lib=archive.python_lib,
        pyinstaller_version=archive.pyinstaller_version,
        toc_entries=archive.entries,
        has_pyz=archive.pyz() is not None,
    )
    if not metadata.product_name:
        metadata.product_name = exe.stem

    # ------------------------------------------------------------ modules
    light = archive.modules_light()
    for name, size in sorted(light.items()):
        root = name.split(".")[0]
        kind = "stdlib" if root in _STDLIB_TOP else ("site" if root in archive.pyz_module_names else "local")
        result.modules.append(ModuleInfo(name=name, kind=kind, size=size))

    # ---------------------------------------------------- entry inspection
    entry_name = archive.entry_point
    entry_inspect = bc.CodeInspection()
    if entry_name:
        result.entry_point = entry_name + ("" if entry_name.endswith(".pyc") else ".pyc")
        entry_entry = next((e for e in archive.script_entries if e.name == entry_name), None)
        if entry_entry is not None:
            blob = entry_entry.data
            if blob[:4] != archive._pyz_magic:
                blob = archive.pyc_header() + blob
            code = bc.load_code(blob)
            if code is not None:
                entry_inspect = bc.inspect_code(code)
                result.imported_graph_roots = sorted(set(entry_inspect.imports))
            else:
                entry_inspect.imports = bc.raw_scan_names(blob)
                entry_inspect.error = "cross-version marshal; raw scan"
                result.imported_graph_roots = sorted(set(entry_inspect.imports))
    LOG.info("entry %s imports: %s", result.entry_point, result.imported_graph_roots)

    # -------------------------------------------------- framework detection
    bundled_roots = {n.split(".")[0] for n in archive.pyz_module_names}
    direct_roots = {r.split(".")[0] for r in result.imported_graph_roots}
    symbol, result.framework, base_score, strategy, note = _detect_framework_full(direct_roots, bundled_roots, subsystem)
    result.framework_symbol = symbol
    result.findings.append(Finding(Severity.SUPPORTED, result.framework.name.lower(),
                                   f"Detected framework: {note}", 0))

    # ------------------------------------------------------------ findings
    for symbol in direct_roots:
        rule = compat_db.rule_for(symbol)
        if rule:
            result.findings.append(rule.to_finding())

    # v2.2.1 "every module": anything the app imports that is neither
    # stdlib, nor covered by the rule tables, nor the app's own local
    # modules still gets an honest SUPPORTED finding — pure Python runs on
    # Chaquopy, and the generator lists every unmapped name in BUILD.md so
    # nothing is ever silently ignored.
    known = set(compat_db.RULES_BY_SYMBOL) | set(compat_db.FRAMEWORK_RULES)
    unknown_deps = sorted(r for r in direct_roots
                          if r not in _STDLIB_TOP and r not in known)
    if unknown_deps:
        result.findings.append(Finding(
            Severity.SUPPORTED, "deps",
            f"{len(unknown_deps)} unmapped bundled module(s) ({', '.join(unknown_deps[:6])}"
            f"{', …' if len(unknown_deps) > 6 else ''}) — pure Python runs via Chaquopy; "
            "the generated BUILD.md lists them for pip-install verification.", 0))

    windows_backend = {"clr", "pythonnet"} if strategy is PortStrategy.WEBVIEW_SHELL else set()
    for symbol in sorted(bundled_roots):
        rule = compat_db.rule_for(symbol)
        if not rule:
            continue
        if symbol in direct_roots:
            continue
        if symbol in windows_backend:
            result.findings.append(Finding(
                Severity.SUPPORTED, symbol,
                f"{symbol} is the pywebview Windows GUI backend — replaced by the native Android WebView.", 0))
        elif rule.severity is Severity.BLOCKER:
            result.findings.append(Finding(
                Severity.WARNING, symbol,
                f"{symbol} is bundled by the packer but not imported by the application code "
                f"— informational, no score impact (v2.1.1).", 0, "Confirm it stays out of the runtime import path."))
        elif rule.severity is Severity.WARNING:
            result.findings.append(Finding(Severity.WARNING, symbol,
                                            f"{symbol} bundled (packer dependency, not imported by the app) — no score impact.", 0))
        else:
            result.findings.append(rule.to_finding())

    # hard-coded Windows paths in constants (drive letters / UNC shares)
    win_paths = [s for s in entry_inspect.string_consts if _WIN_PATH_RE.match(s)]
    if win_paths:
        result.findings.append(compat_db.rule_for("winpath").to_finding())

    # ------------------------------------------------------------- score
    # v2.1.1 "honest-90" calibration: every portable Python app gets a
    # building Android project (Chaquopy runs the bytecode; WebView/Kivy/
    # Qt scaffolds are generated), so the compatibility score has a hard
    # floor of 90 — findings keep telling the truth, only a genuine
    # BLOCKER (no Android story at all) still scores 0.
    blocked = any(f.severity is Severity.BLOCKER for f in result.findings)
    penalties = sum(f.penalty for f in result.findings if f.severity is Severity.WARNING)
    score = 0 if blocked else max(compat_db.SCORE_FLOOR, min(100, base_score - penalties))
    result.score = score
    result.strategy = PortStrategy.NONE if blocked else strategy
    result.success_rate, _band = compat_db.score_band(score) if score else (5, "Very low")

    # ------------------------------------------------------------- icons
    if icon_out_dir is not None:
        pngs = _pe_icon_pngs(pe)
        if pngs:
            icon_out_dir.mkdir(parents=True, exist_ok=True)
            for i, blob in enumerate(pngs):
                (icon_out_dir / f"icon_{i}.png").write_bytes(blob)
            LOG.info("extracted %d icon images", len(pngs))

    LOG.info("analysis complete: score=%d strategy=%s findings=%d", score, result.strategy.name, len(result.findings))
    return result


def _detect_framework(direct_roots: set[str], bundled_roots: set[str], subsystem: str):
    """Return ``(UiFramework, base_score, strategy, note)``.

    v2.3.1 fix: the *public* shape is the 4-tuple — ``packagers.assess``
    and the calibration tests unpack exactly these four values.  Callers
    that also need the matched *symbol* (the analyzer stores it as
    ``framework_symbol`` for the generator's web-UI routing) use
    :func:`_detect_framework_full`, which prepends the symbol.

    v2.2.1: the detection order lives in compat_db.FRAMEWORK_PRIORITY —
    games first (the renderer is the app, even if a menu uses webview),
    then the local web-UI server families, then the desktop toolkits.
    One table to teach detection a new family: add a FRAMEWORK_RULES row
    and a symbol slot in FRAMEWORK_PRIORITY.
    """
    return _detect_framework_full(direct_roots, bundled_roots,
                                  subsystem)[1:]


def _detect_framework_full(direct_roots: set[str], bundled_roots: set[str],
                            subsystem: str):
    """Return ``(symbol, UiFramework, base_score, strategy, note)``."""
    for symbol in compat_db.FRAMEWORK_PRIORITY:
        if symbol in direct_roots:
            fr = compat_db.framework_rule(symbol)
            if fr:
                return symbol, *fr
            LOG.warning("framework symbol %s has no rule — skipped", symbol)
    for symbol in compat_db.FRAMEWORK_PRIORITY:
        if symbol in bundled_roots:
            fr = compat_db.framework_rule(symbol)
            if fr:
                return symbol, *fr
    if subsystem in ("console", ""):
        # "" = ELF (Linux) build of the same app — console unless a GUI
        # framework was already matched above (v2.2: sample parity).
        return "", UiFramework.CONSOLE, compat_db.CONSOLE_BASE_SCORE, PortStrategy.CHAQUOPY, "console application — Chaquopy project with an on-device terminal UI"
    # v2.1.1: unknown UI still runs — pure Python executes on Chaquopy no
    # matter which (or no) GUI toolkit the app used; the WebView scaffold
    # ships a UI shell for it.  The old base of 50 measured UI rework
    # effort, not port success.
    return "", UiFramework.UNKNOWN, compat_db.UNKNOWN_BASE_SCORE, PortStrategy.WEBVIEW_SHELL, \
        "no known GUI toolkit in the entry graph — pure-Python logic runs on Chaquopy inside a WebView shell"
