"""Synthetic PE fixtures for the v2.1 tests (pure ``struct``, no tooling).

Builds, on the fly:
* a native PE32+ with a real import table (DLL -> imported functions)
* a .NET PE32 with a CLR directory, CLI header and a BSJB metadata root
  (stream headers located by name markers, exactly like real compiler output)
* a native PE with an RT_GROUP_ICON + RT_ICON resource section
"""
from __future__ import annotations

import struct


def _align(n: int, a: int = 0x200) -> int:
    return (n + a - 1) // a * a


def build_native_pe(dlls: dict[str, list[str]] | None = None,
                    size_kb: int = 64) -> bytes:
    """Return (pe_bytes, sections) — a PE32+ (x64) with an import table."""
    dlls = dlls or {}

    # -------- layout: DOS(0x100) | PE+COFF(0x100) | OPT(0xF0) | 3 sections
    e_lfanew = 0x100
    coff = e_lfanew + 4
    opt = coff + 20
    opt_size = 0xF0                    # PE32+ optional header size
    sec_off = opt + opt_size

    # sections: .text | .rdata (imports) | .rsrc (empty)
    text_va, rdata_va, rsrc_va = 0x1000, 0x2000, 0x3000
    text_raw = _align(sec_off + 3 * 40)
    rdata_raw = text_raw + 0x200
    rsrc_raw = rdata_raw + 0x200

    def _section(name: bytes, va: int, raw: int, vsize=0x100, rsize=0x200):
        # full 40-byte IMAGE_SECTION_HEADER (rest = relocs/lineno/chars)
        return (name.ljust(8, b"\x00") + struct.pack("<IIII", vsize, va,
                                                     rsize, raw)
                + b"\x00" * 12 + struct.pack("<I", 0x60000020))

    sec_blob = (_section(b".text", text_va, text_raw) +
                _section(b".rdata", rdata_va, rdata_raw) +
                _section(b".rsrc", rsrc_va, rsrc_raw))

    # -------- import structures inside .rdata
    rdata = bytearray(b"\x00" * 0x200)
    imp_off = 0                       # descriptor array offset in .rdata
    ndll = len(dlls) + 1              # + terminating null descriptor
    cursor = 20 * ndll                 # names + thunks live after descriptors
    thunks: list[tuple[int, int]] = []  # (thunk_offset, [fn name offsets])

    for dll, funcs in dlls.items():
        rdata[cursor: cursor + len(dll) + 1] = dll.encode() + b"\x00"
        cursor += _align_str(len(dll) + 1)
        fn_offs = []
        for fn in funcs:
            fn_off = cursor
            # IMAGE_IMPORT_BY_NAME: 2-byte hint + name + NUL
            rdata[cursor: cursor + len(fn) + 3] = b"\x00\x00" + fn.encode() + b"\x00"
            cursor += _align_str(len(fn) + 3)
            fn_offs.append(fn_off)
        thunks.append((cursor, fn_offs))
        cursor += 8 * (len(fn_offs) + 1)      # thunk array space
        cursor = (cursor + 7) // 8 * 8        # keep 8-byte alignment

    descriptors = bytearray()
    for (dll, _funcs), (thunk_off, fn_offs) in zip(dlls.items(), thunks):
        for i, fn_off in enumerate(fn_offs):            # IAT entries
            struct.pack_into("<Q", rdata, thunk_off + i * 8, rdata_va + fn_off)
        struct.pack_into("<Q", rdata, thunk_off + len(fn_offs) * 8, 0)   # null
        name_rva = rdata_va + rdata.find(dll.encode() + b"\x00")
        descriptors += struct.pack(
            "<IIIII", rdata_va + thunk_off, 0, 0, name_rva, rdata_va + thunk_off)
    descriptors += b"\x00" * 20                       # null terminator
    rdata[imp_off: imp_off + len(descriptors)] = descriptors

    # -------- headers
    total = rsrc_raw + 0x200
    buf = bytearray(total)
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, e_lfanew)
    buf[e_lfanew:e_lfanew + 4] = b"PE\x00\x00"
    struct.pack_into("<HHIIIHH", buf, coff,
                     0x8664, 3, 0x5F000000, 0, 0, opt_size, 0x22)
    struct.pack_into("<H", buf, opt, 0x20B)             # PE32+ magic
    struct.pack_into("<Q", buf, opt + 16, 0)            # entry rva
    struct.pack_into("<I", buf, opt + 56, 0x4000)       # image size
    struct.pack_into("<H", buf, opt + 68, 2)            # GUI subsystem
    struct.pack_into("<I", buf, opt + 108, 16)           # 16 data dirs
    dd = opt + 112
    struct.pack_into("<II", buf, dd + 1 * 8, rdata_va + imp_off, 20 * ndll)
    buf[sec_off: sec_off + len(sec_blob)] = sec_blob
    buf[text_raw:text_raw + 16] = b"\xCC" * 16
    buf[rdata_raw: rdata_raw + len(rdata)] = rdata

    # pad to the requested size
    if len(buf) < size_kb * 1024:
        buf += b"\x00" * (size_kb * 1024 - len(buf))
    return bytes(buf)


def _align_str(n: int) -> int:
    return (n + 1 + 3) // 4 * 4


def build_dotnet_pe(assembly: str = "MyWPFApp",
                    refs: tuple[str, ...] = ("System.Windows.Forms",
                                              "PresentationFramework"),
                    runtime: str = "v4.0.30319") -> bytes:
    """A PE32 .NET assembly: CLR directory → CLI header → BSJB metadata."""
    e_lfanew = 0x100
    coff = e_lfanew + 4
    opt = coff + 20
    opt_size = 0xE0                    # PE32 optional header size
    sec_off = opt + opt_size
    text_va, clr_va = 0x1000, 0x2000
    text_raw = _align(sec_off + 2 * 40)
    clr_raw = text_raw + 0x200

    def _sec(name: bytes, va: int, raw: int, vsize: int, rsize: int) -> bytes:
        return (name.ljust(8, b"\x00") + struct.pack("<IIII", vsize, va, rsize, raw)
                + b"\x00" * 12 + struct.pack("<I", 0x60000020))

    sec_blob = (_sec(b".text", text_va, text_raw, 0x100, 0x200) +
                _sec(b".clr", clr_va, clr_raw, 0x200, 0x400))

    # ---- CLI header (16 bytes: cb+ver+metadata RVA/size) at clr_raw,
    # metadata root immediately behind it
    md_rva = clr_va + 16

    # metadata root: BSJB | reserved | version string | flags+count | streams
    version = runtime.encode() + b"\x00"
    ver_len = _align_str(len(version))
    strings_heap = b"\x00" + b"<Module>\x00" + assembly.encode() + b"\x00"
    for r in refs:
        strings_heap += r.encode() + b"\x00"
    strings_heap += b"\x00"
    tables_heap = b"\x00" * 0x0C

    def _pad4(name: bytes) -> bytes:
        n = len(name) + 1                 # name + NUL, padded to 4
        return name + b"\x00" * (((n + 3) // 4) * 4 - len(name))

    names = (b"#~", b"#Strings", b"#GUID")
    streams = (tables_heap, strings_heap, b"\x00" * 16)

    root = bytearray()
    root += b"BSJB"
    root += struct.pack("<HH", 1, 1)
    root += b"\x00" * 4                        # reserved
    root += struct.pack("<I", ver_len)
    root += version.ljust(ver_len, b"\x00")
    root += struct.pack("<HH", 0, 3)           # flags, stream count
    header_start = len(root)
    payload_start = header_start + sum(8 + len(_pad4(n)) for n in names)
    # build headers with absolute (root-relative) stream offsets
    cursor = payload_start
    for name, payload in zip(names, streams):
        root += struct.pack("<II", cursor, len(payload)) + _pad4(name)
        cursor += len(payload)
    for payload in streams:
        root += payload
    # the parser locates streams by their name markers, so padding does
    # not affect parsing — keep it spec-shaped anyway
    assert b"#Strings" in bytes(root)

    cli = bytearray(struct.pack("<IHHII", 0x48, 2, 5, md_rva, len(root)))
    cli += root

    total = clr_raw + _align(0x48 + len(cli))
    buf = bytearray(total)
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, e_lfanew)
    buf[e_lfanew:e_lfanew + 4] = b"PE\x00\x00"
    struct.pack_into("<HHIIIHH", buf, coff,
                     0x014c, 2, 0x5F000000, 0, 0, opt_size, 0x103)
    struct.pack_into("<H", buf, opt, 0x10B)             # PE32 magic
    struct.pack_into("<I", buf, opt + 16, text_va)       # entry
    struct.pack_into("<I", buf, opt + 56, 0x3000)
    struct.pack_into("<H", buf, opt + 68, 2)             # GUI
    struct.pack_into("<I", buf, opt + 92, 16)
    dd = opt + 96
    struct.pack_into("<II", buf, dd + 14 * 8, clr_va, 0x48)
    buf[sec_off: sec_off + len(sec_blob)] = sec_blob
    buf[text_raw:text_raw + 16] = b"\xCC" * 16
    buf[clr_raw: clr_raw + len(cli)] = cli
    return bytes(buf)


def build_icon_pe(icon_png: bytes) -> bytes:
    """A PE32 with a spec-shaped .rsrc tree: RT_ICON(3) + RT_GROUP_ICON(14).

    Layout inside .rsrc (offsets relative to the section start):

        0x000  level-1 directory (types)   → 2 id-entries
        0x020    RT_ICON (3)      → dir at 0x40      (high bit set)
        0x028    RT_GROUP_ICON(14)→ dir at 0x80      (high bit set)
        0x040  level-2 dir (icon name id 1)  → dir at 0xC0
        0x080  level-2 dir (group name id 1) → dir at 0x100
        0x0C0  level-3 lang dir            → data entry at 0x118
        0x100  level-3 lang dir            → data entry at 0x138
        0x118  RT_ICON data entry  (RVA → PNG at 0x200)
        0x138  group  data entry  (RVA → GRPICONDIR at 0x300)
        0x200  icon PNG blob
        0x300  GRPICONDIR: 6-byte header + one 14-byte entry (icon id 1)
    """
    e_lfanew = 0x100
    coff = e_lfanew + 4
    opt = coff + 20
    opt_size = 0xE0
    sec_off = opt + opt_size
    text_va, rsrc_va = 0x1000, 0x2000
    text_raw = _align(sec_off + 2 * 40)
    rsrc_raw = text_raw + 0x200

    def _sec(name: bytes, va: int, raw: int, vsize: int, rsize: int) -> bytes:
        return (name.ljust(8, b"\x00") + struct.pack("<IIII", vsize, va, rsize, raw)
                + b"\x00" * 12 + struct.pack("<I", 0x60000020))

    sec_blob = (_sec(b".text", text_va, text_raw, 0x100, 0x200) +
                _sec(b".rsrc", rsrc_va, rsrc_raw, 0x400, 0x400))

    rsrc = bytearray(b"\x00" * 0x400)

    def _dir(off: int, n_ids: int) -> None:
        struct.pack_into("<IIHHHH", rsrc, off, 0, 0, 4, 0, 0, n_ids)

    def _entry(off: int, name: int, points_to: int, is_dir: bool) -> None:
        struct.pack_into("<II", rsrc, off, name,
                         (0x80000000 if is_dir else 0) | points_to)

    # level 1 — types
    _dir(0x00, 2)
    _entry(0x10, 3, 0x40, True)          # RT_ICON → level-2 dir at 0x40
    _entry(0x18, 14, 0x80, True)         # RT_GROUP_ICON → level-2 dir at 0x80
    # level 2 — resource ids
    _dir(0x40, 1)
    _entry(0x50, 1, 0xC0, True)          # icon id 1 → lang dir at 0xC0
    _dir(0x80, 1)
    _entry(0x90, 1, 0x100, True)         # group id 1 → lang dir at 0x100
    # level 3 — languages → data entries
    _dir(0xC0, 1)
    _entry(0xD0, 0x409, 0x118, False)    # lang 0x409 → data entry at 0x118
    _dir(0x100, 1)
    _entry(0x110, 0x409, 0x138, False)   # lang 0x409 → data entry at 0x138
    # data entries
    struct.pack_into("<IIII", rsrc, 0x118, rsrc_va + 0x200, len(icon_png), 0, 0)
    grp = struct.pack("<HHH", 0, 1, 1) + struct.pack(
        "<BBBBHHIH", 32, 32, 0, 0, 1, 32, len(icon_png), 1)
    struct.pack_into("<IIII", rsrc, 0x138, rsrc_va + 0x300, len(grp), 0, 0)
    # payloads
    rsrc[0x200: 0x200 + len(icon_png)] = icon_png
    rsrc[0x300: 0x300 + len(grp)] = grp

    total = rsrc_raw + 0x400
    buf = bytearray(total)
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, e_lfanew)
    buf[e_lfanew:e_lfanew + 4] = b"PE\x00\x00"
    struct.pack_into("<HHIIIHH", buf, coff, 0x014c, 2, 0, 0, 0, opt_size, 0x103)
    struct.pack_into("<H", buf, opt, 0x10B)
    struct.pack_into("<I", buf, opt + 16, text_va)
    struct.pack_into("<I", buf, opt + 56, 0x3000)
    struct.pack_into("<H", buf, opt + 68, 2)
    struct.pack_into("<I", buf, opt + 92, 16)
    dd = opt + 96
    struct.pack_into("<II", buf, dd + 2 * 8, rsrc_va, 0x400)
    buf[sec_off: sec_off + len(sec_blob)] = sec_blob
    buf[text_raw: text_raw + 8] = b"\xCC" * 8
    buf[rsrc_raw: rsrc_raw + len(rsrc)] = rsrc
    return bytes(buf)


def build_versioninfo_pe(keys: dict[str, str]) -> bytes:
    """A small PE with an embedded UTF-16 VS_VERSIONINFO-style block.

    Members are padded to 32-bit boundaries exactly like the real
    VS_VERSIONINFO layout (key, NUL, align, value, NUL, align, ...)."""
    data = bytearray(build_native_pe({"kernel32.dll": ["ExitProcess"]}, 64))
    block = bytearray()

    def _pad4() -> None:
        while len(block) % 4:
            block.extend(b"\x00")

    for k, v in keys.items():
        block += k.encode("utf-16-le") + b"\x00\x00"      # key + NUL
        _pad4()
        block += v.encode("utf-16-le") + b"\x00\x00"    # value + NUL
        _pad4()
    data += bytes(block)
    return bytes(data)
