"""Pure-stdlib PE (Portable Executable) toolkit for the v2.1 porters.

Everything here runs on ``struct`` + ``pathlib`` only — no ``pefile``
dependency — so the .NET and native porters stay dependency-free like the
Electron/ASAR parser.  The scope is exactly what a *porting analysis*
needs:

* machine / bitness / timestamp / subsystem (console vs GUI)
* the import table (DLL -> imported functions) — framework fingerprints
* CLR detection (.NET) + .NET assembly identity from the #Strings heap
* Win32 version-info strings (ProductName, CompanyName, …)
* icon extraction from the resource section to real ``.ico`` files

Every function is defensive: a malformed or truncated PE yields empty
results, never an exception.  Hostile binaries must not crash the porter.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

MACHINE = {
    0x014c: "x86 (32-bit)",
    0x8664: "x64 (64-bit)",
    0xAA64: "ARM64",
    0x01c0: "ARM",
    0x01c4: "ARM Thumb-2",
    0x0200: "Itanium",
}

SUBSYSTEM = {
    2: "GUI",
    3: "Console",
    5: "OS/2",
    7: "POSIX",
    9: "Windows CE",
    10: "EFI application",
    14: "Xbox",
}

SECTION_DEFAULT = ("UPX0", "UPX1", ".textbss")


# --------------------------------------------------------------------- model
@dataclass
class Section:
    name: str
    virtual_size: int
    virtual_address: int
    raw_size: int
    raw_pointer: int


@dataclass
class PEInfo:
    valid: bool = False
    machine: str = ""
    bits: int = 0
    timestamp: int = 0
    subsystem: str = ""
    entry_rva: int = 0
    image_size: int = 0
    sections: list[Section] = field(default_factory=list)
    imports: dict[str, list[str]] = field(default_factory=dict)   # dll -> funcs
    is_dotnet: bool = False
    clr_rva: int = 0
    dotnet_assembly: str = ""
    dotnet_version: str = ""
    dotnet_references: list[str] = field(default_factory=list)
    dotnet_string_heap: bytes = b""
    upx: bool = False
    overlay: int = 0                       # bytes after last section
    resources_rva: int = 0

    # -------------------------------------------------------- derived facts
    @property
    def framework(self) -> str:
        """Best-effort UI framework guess from import + reference evidence."""
        blobs = " ".join(self.imports).lower()
        refs = " ".join(self.dotnet_references).lower()
        if self.is_dotnet:                      # .NET: references beat imports
            if "cefsharp" in refs or "libcef" in refs:
                return "CefSharp / CEF"
            if "webview2" in refs or "microsoft.web.webview2" in refs:
                return "WebView2"
            if "avalonia" in refs:
                return "Avalonia"
            if "microsoft.maui" in refs:
                return "MAUI"
            if "presentationframework" in refs or "presentationcore" in refs:
                return "WPF"
            if "system.windows.forms" in refs or "winforms" in refs:
                return "WinForms"
            if "gtk-sharp" in refs:
                return "GTK#"
        if "presentationframework" in blobs or "presentationcore" in blobs:
            return "WPF"
        if "system.windows.forms" in blobs or "winforms" in blobs:
            return "WinForms"
        if "cefsharp" in blobs or "libcef" in blobs:
            return "CefSharp / CEF"
        if "webview2loader" in blobs or "webview2" in blobs:
            return "WebView2"
        if "avalonia" in blobs:
            return "Avalonia"
        if "gtk" in blobs:
            return "GTK"
        if "qt5" in blobs or "qt6" in blobs or "qtcore" in blobs or "qtgui" in blobs:
            return "Qt"
        if "sdl2" in blobs or "sdl3" in blobs:
            return "SDL"
        if "user32" in blobs or "gdi32" in blobs or "comctl32" in blobs:
            return "Win32 API"
        if "ws2_32" in blobs or "winhttp" in blobs or "wininet" in blobs:
            return "network / headless"
        return ""

    @property
    def native_frameworks(self) -> list[str]:
        """C/C++ engine & middleware fingerprints for the native porter."""
        dlls = {dll.lower() for dll in self.imports}
        found: list[str] = []
        table = (
            ("libcef.dll", "CEF (Chromium Embedded)"),
            ("qt5core.dll", "Qt 5"), ("qt6core.dll", "Qt 6"),
            ("qt5gui.dll", "Qt 5"), ("qt6gui.dll", "Qt 6"),
            ("sdl2.dll", "SDL2"), ("sdl3.dll", "SDL3"),
            ("d3d11.dll", "Direct3D 11"), ("d3d9.dll", "Direct3D 9"),
            ("d3d12.dll", "Direct3D 12"),
            ("dxgi.dll", "DirectX Graphics Infrastructure"),
            ("opengl32.dll", "OpenGL"), ("vulkan-1.dll", "Vulkan"),
            ("fmod.dll", "FMOD audio"), ("openal32.dll", "OpenAL audio"),
            ("xaudio2_8.dll", "XAudio2"), ("binkw64.dll", "Bink video"),
            ("physx64.dll", "PhysX"), ("steam_api.dll", "Steamworks"),
            ("sfml-graphics-2.dll", "SFML"),
            ("irrlicht.dll", "Irrlicht"), ("ogg.dll", "libogg"),
            ("avcodec-*.dll", "FFmpeg"),
            ("mfc140u.dll", "MFC (mfc140u)"), ("msvcp140.dll", "MSVC C++ runtime"),
            ("vcruntime140.dll", "MSVC C runtime"),
        )
        for dll, label in table:
            stem = dll.replace("-*.dll", "")
            if any(stem in d for d in dlls):
                if label not in found:
                    found.append(label)
        return found


# --------------------------------------------------------------- parse core
def _rva_to_offset(sections: list[Section], rva: int) -> int:
    for s in sections:
        size = max(s.virtual_size, s.raw_size)
        if s.virtual_address <= rva < s.virtual_address + size:
            if rva - s.virtual_address >= s.raw_size:
                return -1              # inside virtual-only padding
            return s.raw_pointer + (rva - s.virtual_address)
    return -1


def _cstr(data: bytes, off: int, max_len: int = 260) -> str:
    if off < 0 or off >= len(data):
        return ""
    end = data.find(b"\x00", off, min(off + max_len, len(data)))
    if end == -1:
        end = min(off + max_len, len(data))
    return data[off:end].decode("ascii", errors="replace")


def _u16str(data: bytes, off: int, max_len: int = 260) -> str:
    """Read a UTF-16LE string whose length is prefixed by a 32-bit value."""
    if off < 0 or off + 4 > len(data):
        return ""
    n = struct.unpack_from("<I", data, off)[0]
    if n > max_len:
        return ""
    raw = data[off + 4: off + 4 + n * 2]
    return raw.decode("utf-16-le", errors="replace").rstrip("\x00")


def parse_pe(data: bytes) -> PEInfo:
    """Full PE parse.  Never raises — malformed input yields ``valid=False``."""
    info = PEInfo()
    if len(data) < 0x100 or data[:2] != b"MZ":
        return info
    try:
        e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
        if e_lfanew <= 0 or e_lfanew + 24 > len(data):
            return info
        if data[e_lfanew:e_lfanew + 4] != b"PE\x00\x00":
            return info
        coff = e_lfanew + 4
        machine, nsec, timestamp, _ptr_sym, _nsym, opt_size, _chars = \
            struct.unpack_from("<HHIIIHH", data, coff)
        opt = coff + 20
        if opt + opt_size > len(data):
            # optional header (incl. data directories) extends past the
            # file end — truncated / corrupt PE
            return info
        magic = struct.unpack_from("<H", data, opt)[0]
        if magic not in (0x10B, 0x20B):
            return info
        info.bits = 32 if magic == 0x10B else 64
        info.machine = MACHINE.get(machine, hex(machine))
        info.timestamp = timestamp
        info.valid = True
        dd_off = opt + (96 if magic == 0x10B else 112)
        # NumberOfRvaAndSizes sits 4 bytes before the data-directory array
        # for BOTH PE32 and PE32+ (offset 92 / 108 respectively).
        n_dd = struct.unpack_from("<I", data, dd_off - 4)[0]
        dirs: list[tuple[int, int]] = []
        for i in range(min(n_dd, 16)):
            rva, size = struct.unpack_from("<II", data, dd_off + i * 8)
            dirs.append((rva, size))

        info.entry_rva = struct.unpack_from("<I", data, opt + 16)[0]
        info.image_size = struct.unpack_from("<I", data, opt + 56)[0]
        sub = struct.unpack_from("<H", data, opt + 68)[0]
        info.subsystem = SUBSYSTEM.get(sub, str(sub))

        # sections
        sec_off = opt + opt_size
        if sec_off + nsec * 40 > len(data):
            # the header promises sections that live past the file end —
            # a truncated / corrupt PE; nothing more can be trusted
            info.valid = False
            return info
        raw_end = 0
        for i in range(nsec):
            s = sec_off + i * 40
            if s + 40 > len(data):
                break
            name = data[s: s + 8].rstrip(b"\x00").decode("ascii", errors="replace")
            vsize, vaddr, rsize, rptr = struct.unpack_from("<IIII", data, s + 8)
            info.sections.append(Section(name, vsize, vaddr, rsize, rptr))
            if name in SECTION_DEFAULT and vaddr <= info.entry_rva:
                info.upx = True
            if rptr and rsize:
                raw_end = max(raw_end, rptr + rsize)
        info.overlay = max(0, len(data) - raw_end) if raw_end else 0

        # data directories we care about
        if len(dirs) > 1:
            info.resources_rva = dirs[2][0]
        if len(dirs) > 14 and dirs[14][0]:
            info.is_dotnet = True
            info.clr_rva = dirs[14][0]
            _parse_clr(data, info, _rva_to_offset(info.sections, dirs[14][0]))

        if len(dirs) > 1 and dirs[1][0]:
            _parse_imports(data, info, _rva_to_offset(info.sections, dirs[1][0]))
    except (struct.error, IndexError, OverflowError):
        # a truncated / hostile PE — keep whatever was filled in so far
        if info.sections:
            info.valid = True
    return info


# ------------------------------------------------------------------- imports
def _parse_imports(data: bytes, info: PEInfo, off: int) -> None:
    if off <= 0:
        return
    for idx in range(256):                      # sane cap
        d = off + idx * 20
        if d + 20 > len(data):
            return
        _oft, _ts, _fc, name_rva, _ft = struct.unpack_from("<IIIII", data, d)
        if not name_rva:
            return
        dll = _cstr(data, _rva_to_offset(info.sections, name_rva))
        if not dll:
            continue
        funcs: list[str] = []
        thunk = _oft or _ft
        toff = _rva_to_offset(info.sections, thunk)
        width = 8 if info.bits == 64 else 4
        for j in range(1024):
            fo = toff + j * width
            if fo <= 0 or fo + width > len(data):
                break
            val = struct.unpack_from("<Q" if width == 8 else "<I", data, fo)[0]
            if val == 0:
                break
            if val & (1 << 63 if width == 8 else 1 << 31):
                continue                          # ordinal import
            # thunk RVA -> IMAGE_IMPORT_BY_NAME { WORD Hint; BYTE Name[] }
            fn = _cstr(data, _rva_to_offset(info.sections, val & 0x7fffffff) + 2, 64)
            if fn:
                funcs.append(fn)
        info.imports[dll] = funcs[:64]


# ---------------------------------------------------------------------- CLR
def _parse_clr(data: bytes, info: PEInfo, off: int) -> None:
    """Read the CLI header → metadata root → #Strings heap (assembly name).

    The metadata root layout has several in-the-wild variants (flag/count
    widths, version padding), so the stream headers are located *by their
    name markers* — ``#Strings`` / ``#~`` / ``#GUID`` — and their
    (offset, size) read from the 8 bytes preceding each marker.  That
    works on every compiler output regardless of header variant.
    """
    if off <= 0 or off + 16 > len(data):
        return
    try:
        md_rva, _size = struct.unpack_from("<II", data, off + 8)
        md_off = _rva_to_offset(info.sections, md_rva)
        if md_off <= 0:
            return
        if data[md_off: md_off + 4] != b"BSJB":
            return
        # runtime version: 'v' + digits + dots right after the root header
        import re as _re
        m = _re.search(rb"v\d+\.\d+(?:\.\d+)*", data[md_off + 8: md_off + 64])
        info.dotnet_version = m.group(0).decode("ascii", errors="replace") if m else "?"

        # stream headers by marker scan (each: Offset(4) Size(4) Name\0)
        strings_off = strings_size = 0
        region = data[md_off: md_off + 512]
        for name in (b"#Strings\x00", b"#~\x00", b"#-\x00", b"#GUID\x00", b"#Blob\x00"):
            pos = region.find(name)
            if pos < 8:
                continue
            so, ss = struct.unpack_from("<II", region, pos - 8)
            if so <= 0 or ss <= 0 or md_off + so >= len(data):
                continue
            if name.startswith(b"#Strings"):
                strings_off, strings_size = md_off + so, min(ss, len(data) - md_off - so)
        if strings_off:
            heap = data[strings_off: strings_off + strings_size]
            info.dotnet_string_heap = heap
            info.dotnet_references = _references_from_heap(heap)
        if info.dotnet_string_heap:
            # heap starts "", "<Module>", then real names; the first entry
            # without <> is almost always the assembly's own name
            parts = info.dotnet_string_heap.split(b"\x00")
            for p in parts[1:6]:
                if p and b"<" not in p and p.strip():
                    info.dotnet_assembly = p.decode("utf-8", errors="replace")
                    break
    except (struct.error, IndexError):
        return


def _references_from_heap(heap: bytes) -> list[str]:
    """AssemblyRef fingerprints: known library names present in the
    #Strings heap (works without decoding the #~ table schema)."""
    text = heap.decode("utf-8", errors="replace")
    known = (
        "System.Windows.Forms", "System.Drawing", "PresentationCore",
        "PresentationFramework", "WindowsBase", "CefSharp", "Avalonia",
        "Microsoft.Maui", "Microsoft.Web.WebView2", "Newtonsoft.Json",
        "gtk-sharp", "WebSocketSharp", "NAudio", "OpenTK", "MonoGame",
        "System.Net.Http", "System.ServiceModel",
    )
    return [k for k in known if k in text]


# ------------------------------------------------------- version-info block
_VERSION_KEYS = (
    "FileDescription", "ProductName", "CompanyName", "FileVersion",
    "ProductVersion", "OriginalFilename", "InternalName", "LegalCopyright",
    "Assembly Version",
)


def version_strings(data: bytes) -> dict[str, str]:
    """Heuristic VS_VERSIONINFO reader (UTF-16 keys in the resource data).

    Far more robust across obfuscated binaries than full resource-dir
    parsing: we locate each known key as UTF-16LE and read the following
    UTF-16LE value.  Returns whatever it found (possibly empty).
    """
    out: dict[str, str] = {}
    for key in _VERSION_KEYS:
        pat = key.encode("utf-16-le")
        pos = data.find(pat + b"\x00\x00")
        if pos == -1:
            continue
        # value starts after the key + padding, aligned to 32 bits; real
        # compilers differ by 2 bytes now and then — try the plain slot,
        # the 4-aligned slot and the 2-byte-shifted one
        p = pos + len(pat) + 2
        for cand in (p, p + (4 - p % 4) % 4, p + 2):
            raw = data[cand: cand + 1024]
            try:
                s = raw.decode("utf-16-le", errors="replace")
                s = s.split("\x00", 1)[0].strip()
            except UnicodeDecodeError:
                continue
            if not s or s in ("\x01", "\x00"):
                continue
            # packed / random data lands here — drop values that are mostly
            # unprintable so reports never show mojibake product versions
            printable = sum(ch.isprintable() for ch in s)
            if printable >= max(3, int(len(s) * 0.8)):
                out[key] = s[:120]
                break
    return out


# -------------------------------------------------------------------- icons
_RT_GROUP_ICON = 14
_RT_ICON = 3


def _read_res_dir(data: bytes, off: int):
    """Parse IMAGE_RESOURCE_DIRECTORY header → (named, id) entry offsets."""
    if off <= 0 or off + 16 > len(data):
        return [], []
    _chars, _ts, _maj, _min, named, ids = struct.unpack_from("<IIHHHH", data, off)
    entries = []
    for i in range(named + ids):
        eo = off + 16 + i * 8
        if eo + 8 > len(data):
            break
        entries.append(struct.unpack_from("<II", data, eo))
    named_e = entries[:named]
    id_e = entries[named:]
    return named_e, id_e


def extract_icons(data: bytes, out_dir: Path, max_icons: int = 8) -> list[Path]:
    """Extract RT_GROUP_ICON groups to real .ico files.

    Walks the resource directory (type 14 → group id → language → data) and
    rebuilds each .ico: ICONDIR header + the RT_ICON blobs it references.
    IMAGE_RESOURCE_DIRECTORY_ENTRY semantics: ``OffsetToData`` with the high
    bit set points to *another directory*; clear, it points to a
    IMAGE_RESOURCE_DATA_ENTRY (RVA, Size, CodePage, Reserved).  Defensive
    at every step; returns what it could save.
    """
    info = parse_pe(data)
    if not info.valid or not info.resources_rva:
        return []
    sections = info.sections
    base = _rva_to_offset(sections, info.resources_rva)
    if base <= 0:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)

    def _dir_of(mask: int) -> int:
        """Subdirectory offset when the high bit marks a directory, else -1."""
        return base + (mask & 0x7FFFFFFF) if mask & 0x80000000 else -1

    def _data_of(mask: int) -> tuple[int, int] | None:
        """(file offset, size) when the mask points at a data entry."""
        if mask & 0x80000000:
            return None
        de = base + mask
        if de <= 0 or de + 16 > len(data):
            return None
        rva, size = struct.unpack_from("<II", data, de)
        off = _rva_to_offset(sections, rva)
        if off <= 0 or not size:
            return None
        return off, size

    def _entries_of(dir_off: int) -> list[tuple[int, int]]:
        if dir_off <= 0:
            return []
        _, ids = _read_res_dir(data, dir_off)
        return ids

    _, type_entries = _read_res_dir(data, base)
    written: list[Path] = []

    # ---- pass 1: every RT_ICON blob, keyed by its resource id
    icons: dict[int, tuple[int, int]] = {}
    for t_name, t_mask in type_entries:
        if t_name & 0x80000000 or t_name != _RT_ICON:
            continue
        for res_id, m2 in _entries_of(_dir_of(t_mask)):
            for _lang, m3 in _entries_of(_dir_of(m2)):
                found = _data_of(m3)
                if found and res_id not in icons:
                    icons[res_id] = found

    # ---- pass 2: every RT_GROUP_ICON → assemble one .ico file
    for t_name, t_mask in type_entries:
        if t_name & 0x80000000 or t_name != _RT_GROUP_ICON:
            continue
        for _gid, m2 in _entries_of(_dir_of(t_mask)):
            for _lang, m3 in _entries_of(_dir_of(m2)):
                found = _data_of(m3)
                if not found:
                    continue
                g_off, _gsize = found
                if g_off + 6 > len(data):
                    continue
                _res, _type, count = struct.unpack_from("<HHH", data, g_off)
                entries_raw: list[tuple[int, int, int, int, int, int]] = []
                blobs: list[bytes] = []
                for c in range(count):
                    eo = g_off + 6 + c * 14
                    if eo + 14 > len(data):
                        break
                    w, h, cc, _r, planes, bpp, bsize, iid = \
                        struct.unpack_from("<BBBBHHIH", data, eo)
                    if iid not in icons:
                        continue
                    ioff, isize = icons[iid]
                    blob = data[ioff: ioff + isize]
                    if not blob:
                        continue
                    blobs.append(blob)
                    entries_raw.append((w, h, cc, planes, bpp, bsize))
                if not blobs:
                    continue
                head = struct.pack("<HHH", 0, 1, len(blobs))
                body = b""
                offset = 6 + 16 * len(blobs)
                for (w, h, cc, planes, bpp, _bsize), blob in zip(entries_raw, blobs):
                    body += struct.pack("<BBBBHHII", w % 256, h % 256, cc, 0,
                                        planes, bpp, len(blob), offset)
                    offset += len(blob)
                dest = out_dir / f"icon_{len(written) + 1}.ico"
                dest.write_bytes(head + body + b"".join(blobs))
                written.append(dest)
                if len(written) >= max_icons:
                    return written
    return written


__all__ = ["parse_pe", "version_strings", "extract_icons", "PEInfo", "Section"]
