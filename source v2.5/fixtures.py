"""Synthetic PyInstaller CArchive builder for tests.

Constructs a minimal, *valid* archive in-memory so the extractor can be
unit-tested on any platform without shipping a Windows binary.
"""
from __future__ import annotations

import marshal
import struct
import zlib

from openport.core.extractor import MAGIC


def build_toc_entry(name: str, position: int, data: bytes, compressed: bool, etype: str) -> tuple[bytes, bytes]:
    csize = len(data)
    usize = csize
    if compressed:
        data = zlib.compress(data)
        csize = len(data)
    raw = name.encode() + b"\x00"
    fixed = 18
    entry = struct.pack("!IIII?c", fixed + len(raw), position, csize, usize, compressed, etype.encode())
    entry += raw
    while len(entry) % 16 != 0:  # PyInstaller pads TOC entries to 16 bytes
        entry += b"\x00"
    entry = struct.pack("!I", len(entry)) + entry[4:]  # entry_size includes padding
    return entry, data


def build_fake_archive(entry_script_source: bytes = b"PLACEHOLDER") -> tuple[bytes, dict]:
    """Build a fake onefile archive; returns (blob, metadata)."""
    entries: list[tuple[str, str, bytes, bool]] = [
        ("pyiboot01_bootstrap", "s", marshal.dumps(compile(b"", "<bootstrap>", "exec")), True),
        ("app", "s", marshal.dumps(compile(entry_script_source, "app", "exec")), True),
        ("python312.dll", "b", b"MZFAKEPYTHONDLL" * 64, False),
    ]
    body = b""
    toc = b""
    position = 0
    for name, etype, data, comp in entries:
        entry, blob = build_toc_entry(name, position, data, comp, etype)
        toc += entry
        body += blob
        position += len(blob)

    # PYZ
    pyz_magic = b"\xcb\x0d\x0d\x0a"  # 3.12 magic
    pyz_entries = [(b"webview", marshal.dumps(compile(b"", "webview", "exec")))]
    pyz_toc = marshal.dumps([(n, ("b", 0, len(d))) for n, d in pyz_entries])
    pyz_body = b"".join(d for _, d in pyz_entries)
    pyz = b"PYZ\x00" + pyz_magic + struct.pack("!I", 12 + len(pyz_body)) + pyz_body + pyz_toc
    entry, blob = build_toc_entry("PYZ.pyz", position, pyz, True, "z")
    toc += entry
    body += blob
    position += len(blob)

    overlay = body + toc
    # PyInstaller's packageLength covers body + TOC + cookie itself.
    cookie = MAGIC + struct.pack("!IIII", len(overlay) + 88, len(body), len(toc), 312) \
        + b"python312.dll".ljust(64, b"\x00")
    exe_tail = b"\x00" * 128  # fake bootloader stub
    return exe_tail + overlay + cookie, {"archive_start": len(exe_tail)}
