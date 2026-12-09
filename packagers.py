"""Extra Python packager acceptors — beyond PyInstaller.

Each acceptor pulls compiled Python modules out of its container and hands
them to :func:`assess`, which re-uses the *same* compatibility rules and
scoring engine as the PyInstaller analyzer.  Result: identical Analysis
reports no matter which packer built the EXE.

    py2exe     — a ZIP archive is appended to (or sits next to) the EXE;
                 python code lives inside as .pyc entries.
    cx_Freeze  — onedir layout: EXE + lib/ tree with pythonXY.dll and .pyc.
    zipapp     — .pyz / plain zips / single .py sources.
"""
from __future__ import annotations

import json
import struct
import zipfile
from pathlib import Path

from openport.core.logging_setup import get_logger

LOG = get_logger("packagers")


# --------------------------------------------------------------------- model
class PackedPython:
    """Python payload pulled out of any container."""

    def __init__(self) -> None:
        self.packs: list[tuple[str, bytes]] = []   # (module name, pyc-or-source bytes)
        self.python_version = "3.x"
        self.entry: tuple[str, bytes] | None = None
        self.framework_root_hints: set[str] = set()

    def add(self, name: str, blob: bytes) -> None:
        if blob:
            self.packs.append((name, blob))

    def module_names(self) -> list[str]:
        return [n for n, _ in self.packs]


def _roots(names) -> set[str]:
    return {n.split(".")[0].replace("/", ".").split(".")[0] for n in names}


def _imports_of(blob: bytes) -> list[str]:
    """Best-effort import scan on a pyc/source blob (no marshal needed)."""
    import re
    try:
        text = blob.decode("utf-8", errors="ignore")
    except Exception:
        return []
    return re.findall(r"(?<![.\w])([A-Za-z_]\w*)\s*(?:import|from)", text)[:200]


def assess(packed: PackedPython, path: Path) -> "object":
    """Run the shared scoring engine over any packer's payload.

    Returns an :class:`AnalysisResult` compatible object (duck-typed).
    """
    from openport.core import compat_db
    from openport.core.analyzer import _detect_framework  # shared engine
    from openport.core.models import (
        AnalysisResult, AppMetadata, Finding, ModuleInfo, PackagingKind,
        PortStrategy, Severity,
    )
    import hashlib

    data = path.read_bytes() if path.exists() else b""
    meta = AppMetadata(
        exe_path=path, file_size=len(data),
        sha256=hashlib.sha256(data).hexdigest() if data else "",
        product_name=path.stem,
    )
    result = AnalysisResult(
        metadata=meta,
        packaging=PackagingKind.PYINSTALLER_ONEDIR,  # generic "python app"
        python_version=packed.python_version,
        pyinstaller_version="py2exe/cx_Freeze/zipapp (auto)",
        toc_entries=[],
        has_pyz=False,
    )
    direct_roots: set[str] = set()
    if packed.entry:
        direct_roots = {r.split(".")[0] for r in _imports_of(packed.entry[1]) if r.isidentifier()}
        result.entry_point = packed.entry[0]
    for name, blob in packed.packs:
        size = len(blob)
        result.modules.append(ModuleInfo(name=name, kind="local", size=size))
    bundled_roots = _roots(packed.module_names())

    framework, base_score, strategy, note = _detect_framework(
        direct_roots or packed.framework_root_hints, bundled_roots, "gui")
    result.framework = framework
    result.findings.append(Finding(Severity.SUPPORTED, framework.name.lower(),
                                   f"Detected framework: {note}", 0))
    for symbol in sorted(direct_roots | bundled_roots):
        rule = compat_db.rule_for(symbol)
        if rule and symbol in direct_roots:
            result.findings.append(rule.to_finding())
        elif rule:
            result.findings.append(Finding(Severity.WARNING, symbol,
                                           f"{symbol} present in the bundle but not imported "
                                           "by app code (severity downgraded).", 0))
    blocked = any(f.severity is Severity.BLOCKER for f in result.findings)
    penalties = sum(f.penalty for f in result.findings if f.severity is Severity.WARNING)
    # v2.1.1 "honest-90": same floor as the PyInstaller analyzer — every
    # portable Python app scores 90+; only blockers zero the score.
    result.score = 0 if blocked else max(compat_db.SCORE_FLOOR,
                                         min(100, base_score - penalties))
    result.strategy = PortStrategy.NONE if blocked else strategy
    result.success_rate, _ = compat_db.score_band(result.score) if result.score else (5, "Very low")
    LOG.info("assessed %s: score=%d modules=%d", path.name, result.score, len(result.modules))
    return result


# ------------------------------------------------------------------- py2exe
def read_py2exe(path: Path) -> PackedPython:
    """py2exe appends a ZIP (self-extracting) or ships library.zip nearby."""
    packed = PackedPython()
    z = None
    try:
        z = zipfile.ZipFile(str(path))          # appended zip opens directly
    except zipfile.BadZipFile:
        for cand in (path.parent / "library.zip", path.parent / "dist" / "library.zip"):
            if cand.exists():
                z = zipfile.ZipFile(str(cand))
                break
    if z is None:
        raise RuntimeError("py2exe ZIP archive not found (is the whole build folder present?)")
    for info in z.infolist():
        if info.filename.endswith((".pyc", ".pyd", ".dll")):
            pass  # only pycs decode; the rest are accounted by module_names below
        if info.filename.endswith(".pyc") or info.filename.endswith(".py"):
            packed.add(info.filename.replace("/", ".").removesuffix(".pyc").removesuffix(".py"),
                       z.read(info))
    packed.python_version = "3.x (py2exe)"
    return packed


# ---------------------------------------------------------------- cx_Freeze
def read_cxfreeze(path: Path) -> PackedPython:
    """cx_Freeze onedir: EXE + lib/ with pythonXY.dll and a pyc tree."""
    packed = PackedPython()
    lib = path.parent / "lib"
    if not lib.exists():
        lib = path.parent
    pycs = sorted(lib.rglob("*.pyc"))[:4000]
    for p in pycs:
        rel = p.relative_to(lib).with_suffix("")
        packed.add(str(rel).replace("/", ".").replace("\\", "."), p.read_bytes())
    for py in sorted(lib.rglob("*.py"))[:2000]:
        rel = py.relative_to(lib).with_suffix("")
        packed.add(str(rel).replace("/", "."), py.read_bytes())
    entry = path.with_suffix(""),
    # cx_Freeze entry is usually <app>.pyc in lib root or the EXE basename
    for cand in (lib / (path.stem + ".pyc"), lib / "main.pyc"):
        if cand.exists():
            packed.entry = (path.stem + ".pyc", cand.read_bytes())
            break
    packed.python_version = "3.x (cx_Freeze)"
    return packed


# ------------------------------------------------------------------ zipapp
def read_zipapp(path: Path) -> PackedPython:
    packed = PackedPython()
    if path.suffix == ".py":
        blob = path.read_bytes()
        packed.entry = (path.name, blob)
        packed.add(path.stem, blob)
        packed.python_version = "3.x (source)"
        return packed
    z = zipfile.ZipFile(str(path))
    for info in z.infolist():
        if info.filename.endswith(".pyc"):
            packed.add(info.filename.replace("/", ".").removesuffix(".pyc"), z.read(info))
        elif info.filename.endswith(".py"):
            blob = z.read(info)
            packed.add(info.filename.replace("/", ".").removesuffix(".py"), blob)
            if info.filename in ("__main__.py", "main.py"):
                packed.entry = (info.filename, blob)
    if not packed.entry and packed.packs:
        packed.entry = packed.packs[0]
    packed.python_version = "3.x (zipapp)"
    return packed


__all__ = ["PackedPython", "assess", "read_py2exe", "read_cxfreeze", "read_zipapp"]
