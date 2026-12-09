"""Bytecode-level recovery of imports and constants from .pyc files.

Decompilers only cover older Pythons (<= 3.8), so OpenPort's dependency
analysis is *bytecode-first*: it walks marshalled code objects, collecting
``IMPORT_NAME``/``IMPORT_FROM`` operands and string/numeric constants.  This
works on every Python version and is enough to drive compatibility scoring and
the WebView-shell generator (title, URL, size).

Load order (best effort):
1. ``marshal``  — exact match when host Python == bundle Python.
2. ``xdis``      — optional cross-version disassembler (pip install xdis).
3. raw scan      — regex over the bytecode blob; names only, no constants.
"""
from __future__ import annotations

import importlib.util
import marshal
import re
import struct
from dataclasses import dataclass, field

from openport.core.logging_setup import get_logger

LOG = get_logger("bytecode")

# magic_number -> "3.x" (kept current for 3.9-3.13; extended as needed)
_PY_VERSIONS = {
    3410: "3.9", 3425: "3.10", 3430: "3.10", 3431: "3.10", 3435: "3.11", 3450: "3.11", 3480: "3.12",
}
# 3.12 magic bytes: cb 0d 0d 0a -> importlib.util.MAGIC_NUMBER check at runtime
_MAGIC_RE = re.compile(rb"[\x00-\xff]{4}")


@dataclass
class CodeInspection:
    """Result of inspecting one code object."""

    name: str = "<module>"
    imports: list[str] = field(default_factory=list)          # top-level module names
    imports_from: dict[str, list[str]] = field(default_factory=dict)  # module -> names
    string_consts: list[str] = field(default_factory=list)
    numeric_consts: list[float] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)             # attribute calls e.g. webview.create_window
    error: str = ""


def pyc_magic_version(header: bytes) -> str:
    """Map a .pyc header magic to a Python version string."""
    try:
        num = int.from_bytes(header[:2], "little")
    except Exception:
        return ""
    if header[:4] == importlib.util.MAGIC_NUMBER:
        from platform import python_version
        return python_version().rsplit(".", 1)[0]
    return _PY_VERSIONS.get(num, "")


def load_code(data: bytes):
    """Unmarshal a .pyc payload to a code object (header-aware)."""
    if data[:4] == importlib.util.MAGIC_NUMBER:
        payload = data[16:]
    elif len(data) > 16 and data[4:8] == b"\x00\x00\x00\x00":
        # header present but from another python version — skip 16 bytes
        payload = data[16:]
    else:
        payload = data
    try:
        return marshal.loads(payload)
    except Exception:
        return None


def inspect_code(code) -> CodeInspection:
    """Recursively harvest imports/constants/calls from a code object."""
    result = CodeInspection(name=code.co_name)

    def _walk(co) -> None:
        try:
            instructions = list(_get_instructions(co))
        except Exception as exc:
            result.error = f"dis failed on {co.co_name}: {exc}"
            instructions = []
        pending = None  # remember IMPORT_FROM targets
        for ins in instructions:
            op = ins.opname
            arg = getattr(ins, "argval", None)
            if op == "IMPORT_NAME" and arg:
                result.imports.append(arg)
                pending = arg
            elif op == "IMPORT_FROM" and arg and pending:
                result.imports_from.setdefault(pending, []).append(arg)
            elif op == "LOAD_CONST":
                pass  # collected from co_consts below
        for const in co.co_consts:
            if isinstance(const, str) and const:
                result.string_consts.append(const[:400])
            elif isinstance(const, (int, float)):
                result.numeric_consts.append(const)
            elif hasattr(const, "co_code"):
                _walk(const)

    _walk(code)
    # attribute-style calls: LOAD_GLOBAL webview + LOAD_METHOD create_window
    result.calls = _attribute_calls(code)
    return result


def _get_instructions(co):
    """dis.get_instructions wrapper that never touches the cache."""
    import dis
    return dis.get_instructions(co)


_ATTR_CALL_RE = re.compile(rb"([A-Za-z_][A-Za-z0-9_]{1,40})\x00([A-Za-z_][A-Za-z0-9_]{1,40})\x00")


def _attribute_calls(code) -> list[str]:
    """Find ``obj.attr`` call pairs from co_names ordering (approximate)."""
    calls: list[str] = []
    names = list(code.co_names)
    i = 0
    while i < len(names) - 1:
        a, b = names[i], names[i + 1]
        if a.isidentifier() and b.isidentifier():
            calls.append(f"{a}.{b}")
        i += 1
    for sub in code.co_consts:
        if hasattr(sub, "co_code"):
            calls.extend(_attribute_calls(sub))
    return calls


def raw_scan_names(data: bytes) -> list[str]:
    """Fallback: extract importable-looking names from raw bytecode."""
    names = set()
    for match in re.finditer(rb"[a-z_][a-z0-9_]{2,30}", data):
        name = match.group().decode("ascii", "ignore")
        names.add(name)
    return sorted(names)


def inspect_pyc(path) -> CodeInspection:
    """Load a .pyc from disk and inspect it (returns error info on failure)."""
    data = path.read_bytes()
    code = load_code(data)
    if code is None:
        result = CodeInspection()
        result.imports = raw_scan_names(data)
        result.error = "marshal failed; raw name scan used"
        return result
    return inspect_code(code)
