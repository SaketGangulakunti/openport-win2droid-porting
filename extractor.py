"""Self-contained PyInstaller CArchive and PYZ reader/extractor.

OpenPort deliberately ships its own parser rather than depending on external
extractors: the format is small, stable, and documented by PyInstaller itself:

* The appended archive ends with a *cookie*: ``b"MEI\x0c\x0b\x0a\x0b\x0e"``
  followed by big-endian ``(package_length, toc_offset, toc_length,
  python_version)`` and (PyInstaller >= 4.3) a 64-byte python DLL name.
* The Table of Contents is a sequence of entries::

      !IIII?c  entry_size, position, cmprsd_size, uncmprsd_size, is_zlib, type
      char[]   entry_name (null padded inside entry_size)

  ``position`` is relative to the archive start, which for onefile/onedir
  executables is ``cookie_offset - package_length``.
* Entry types: ``s`` script, ``m`` module, ``b`` binary, ``z`` PYZ archive,
  ``x`` data, ``d`` dependency, ``o`` runtime option.
* A ``z`` entry is a PYZ: ``PYZ\\0`` + pyc magic + big-endian u32 TOC offset,
  then a marshalled TOC list of ``(name, (kind, pos, length))`` where each blob
  is either marshalled code or zlib-compressed marshalled code.

Everything is pure stdlib (``zlib`` + ``struct`` + ``marshal``).
"""
from __future__ import annotations

import marshal
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from openport.core.logging_setup import get_logger
from openport.core.models import PackagingKind, TocEntry

LOG = get_logger("extractor")

MAGIC = b"MEI\x0c\x0b\x0a\x0b\x0e"
COOKIE_MIN = 24          # magic + !IIII
COOKIE_MAX = 88          # + 64-byte python dll name (PyInstaller >= 4.3)
TOC_FIXED = 18           # !IIII?c


class ExtractionError(RuntimeError):
    """Raised when the archive cannot be parsed (or is encrypted)."""


@dataclass
class PyzEntry:
    name: str
    kind: str
    position: int
    length: int


class PyInstallerArchive:
    """Parser for the PyInstaller archive appended to a PE file."""

    def __init__(self, data: bytes, file_name: str = "executable") -> None:
        self.data = data
        self.file_name = file_name
        self.cookie_offset = -1
        self.cookie_size = COOKIE_MIN
        self.package_length = 0
        self.toc_offset = 0
        self.toc_length = 0
        self.python_version_int = 0
        self.python_lib = ""
        self.archive_start = 0
        self.entries: list[TocEntry] = []
        self._pyz_data: dict[str, bytes] = {}
        self._pyz_toc: list[PyzEntry] = []
        self._pyz_magic: bytes = b""

    # ------------------------------------------------------------ detection
    @classmethod
    def is_pyinstaller(cls, data: bytes) -> bool:
        """Cheap membership test for the PyInstaller cookie magic."""
        return data.rfind(MAGIC) != -1

    # ------------------------------------------------------------- parsing
    def parse(self) -> "PyInstallerArchive":
        """Locate the cookie and parse the CArchive TOC.

        v1.1 robustness: an EXE can legitimately contain *several* cookie
        occurrences (e.g. an app that embeds another PyInstaller build as
        data).  Every occurrence is tried from the end of the file backwards
        — the real archive is the outermost/last one that parses cleanly.
        """
        positions: list[int] = []
        start = 0
        while True:
            idx = self.data.find(MAGIC, start)
            if idx == -1:
                break
            positions.append(idx)
            start = idx + 1
        if not positions:
            raise ExtractionError("PyInstaller cookie not found — not a PyInstaller executable")

        last_err: Exception | None = None
        for cookie_pos in reversed(positions):
            self._reset()
            try:
                ok = self._parse_at(cookie_pos)
            except ExtractionError as exc:
                last_err = exc
                ok = False
            if ok and self.entries:
                return self
        detail = f" (last error: {last_err})" if last_err else ""
        raise ExtractionError(
            f"Found {len(positions)} cookie marker(s) but no parseable CArchive{detail} — "
            "the bundle may be corrupt or built with --key encryption.")

    def _reset(self) -> None:
        self.entries = []
        self._pyz_data = {}
        self._pyz_toc = []
        self._pyz_magic = b""
        self.python_lib = ""
        self.cookie_offset = -1
        self.cookie_size = COOKIE_MIN
        self.package_length = self.toc_offset = self.toc_length = 0
        self.python_version_int = 0
        self.archive_start = 0

    def _parse_at(self, cookie_pos: int) -> bool:
        # Determine cookie size: a plausible 64-byte dll name means >= 4.3.
        tail = self.data[cookie_pos:cookie_pos + COOKIE_MAX]
        cookie_size = COOKIE_MIN
        if len(tail) == COOKIE_MAX:
            name_field = tail[COOKIE_MIN:]
            if name_field[:1] not in (b"\x00", b"") and b"\x00" in name_field:
                candidate = name_field.split(b"\x00", 1)[0]
                if candidate.isascii() and (
                        candidate.endswith((b".dll", b".dylib"))
                        or b".so" in candidate                  # libpython3.12.so.1.0
                        or b"python" in candidate.lower()):
                    cookie_size = COOKIE_MAX
                    self.python_lib = candidate.decode("ascii")

        fixed = self.data[cookie_pos + len(MAGIC): cookie_pos + len(MAGIC) + 16]
        if len(fixed) < 16:
            return False
        self.package_length, self.toc_offset, self.toc_length, self.python_version_int = struct.unpack("!IIII", fixed)
        self.cookie_offset = cookie_pos
        self.cookie_size = cookie_size

        # The overlay (CArchive) starts at fileSize - overlaySize, where
        # overlaySize = packageLength + bytes trailing the cookie.  This is the
        # formula used by PyInstaller itself; entry positions in the TOC are
        # relative to this base.
        tail_bytes = len(self.data) - cookie_pos - cookie_size
        overlay_size = self.package_length + tail_bytes
        self.archive_start = len(self.data) - overlay_size
        if self.archive_start < 0 or self.archive_start > cookie_pos:
            return False

        self._parse_toc()
        if not self.entries:
            return False
        LOG.info(
            "Parsed CArchive: %d entries, python %d, dll %s, onefile=%s",
            len(self.entries), self.python_version_int, self.python_lib or "?", self.is_onefile,
        )
        self._load_pyz()
        return True

    def _parse_toc(self) -> None:
        toc_start = self.archive_start + self.toc_offset
        toc_end = toc_start + self.toc_length
        if toc_start < 0 or toc_end > len(self.data):
            raise ExtractionError("TOC out of file bounds")
        pos = toc_start
        while pos < toc_end:
            (entry_size,) = struct.unpack("!I", self.data[pos:pos + 4])
            if entry_size < TOC_FIXED or pos + entry_size > toc_end:
                break
            blob = self.data[pos:pos + entry_size]
            _sz, position, csize, usize, is_zlib, etype = struct.unpack("!IIII?c", blob[:TOC_FIXED])
            raw_name = blob[TOC_FIXED:]
            name = raw_name.split(b"\x00", 1)[0].decode("utf-8", "replace")
            data = self._entry_bytes(position, csize, is_zlib, usize)
            self.entries.append(
                TocEntry(name=name, position=position, compressed_size=csize,
                         uncompressed_size=usize, compressed=bool(is_zlib), entry_type=etype.decode(), data=data)
            )
            pos += entry_size

    def _entry_bytes(self, position: int, csize: int, is_zlib: bool, usize: int) -> bytes:
        start = self.archive_start + position
        blob = self.data[start:start + csize]
        if is_zlib:
            try:
                blob = zlib.decompress(blob)
            except zlib.error as exc:  # pragma: no cover
                raise ExtractionError(
                    f"Entry at {position} failed to decompress "
                    f"(possibly --key encrypted bundle): {exc}"
                ) from exc
        if usize and len(blob) != usize:
            LOG.debug("Size mismatch for entry at %d: %d != %d", position, len(blob), usize)
        return blob

    # ------------------------------------------------------------- helpers
    @property
    def python_version(self) -> str:
        """Python version as ``"3.12"``-style string."""
        v = self.python_version_int
        return f"{v // 100}.{v % 100}" if v else ""

    @property
    def pyinstaller_version(self) -> str:
        """Rough PyInstaller generation marker (cookie era)."""
        return "6.x/5.x (64-byte cookie)" if self.cookie_size == COOKIE_MAX else "2.1+ (24-byte cookie)"

    @property
    def is_onefile(self) -> bool:
        """Onefile bundles embed pythonXY.dll inside the archive."""
        return any(e.name.lower().startswith(("python3", "python2")) and e.name.lower().endswith(".dll")
                   for e in self.entries)

    @property
    def packaging_kind(self) -> PackagingKind:
        return PackagingKind.PYINSTALLER_ONEFILE if self.is_onefile else PackagingKind.PYINSTALLER_ONEDIR

    @property
    def script_entries(self) -> list[TocEntry]:
        """User scripts (type 's'), excluding PyInstaller bootstrap/runtime hooks."""
        return [e for e in self.entries
                if e.entry_type == "s" and not e.name.startswith(("pyiboot01", "pyi_rth_", "pyimod"))]

    @property
    def entry_point(self) -> str:
        """Best guess of the application's own entry script (last user script)."""
        scripts = self.script_entries
        return scripts[-1].name if scripts else ""

    def pyz(self) -> TocEntry | None:
        for e in self.entries:
            if e.entry_type == "z":
                return e
        return None

    # ----------------------------------------------------------------- PYZ
    def _load_pyz(self) -> None:
        pyz = self.pyz()
        if pyz is None:
            return
        d = pyz.data
        if d[:4] != b"PYZ\x00":
            raise ExtractionError("PYZ magic mismatch — unsupported bundle format")
        self._pyz_magic = d[4:8]
        (toc_pos,) = struct.unpack("!I", d[8:12])
        try:
            toc = marshal.loads(d[toc_pos:])
        except Exception as exc:
            raise ExtractionError(f"PYZ TOC unreadable (possibly encrypted): {exc}") from exc
        for name, info in toc:
            kind, pos, length = info
            self._pyz_toc.append(PyzEntry(name=name if isinstance(name, str) else name.decode("utf-8", "replace"),
                                          kind=kind, position=pos, length=length))
        LOG.info("Parsed PYZ: %d modules (pyc magic %r)", len(self._pyz_toc), self._pyz_magic.hex())

    @property
    def pyz_module_names(self) -> list[str]:
        return [e.name for e in self._pyz_toc]

    def pyz_entry_data(self, entry: PyzEntry) -> bytes:
        """Return the marshalled code object bytes for a PYZ entry."""
        blob = self.pyz().data[entry.position:entry.position + entry.length]
        if blob[:1] == b"\x78":  # zlib stream
            blob = zlib.decompress(blob)
        return blob

    # -------------------------------------------------------- materialize
    def pyc_header(self) -> bytes:
        """16-byte .pyc header matching the bundle's python version."""
        magic = self._pyz_magic or b"\xcb\x0d\x0d\x0a"  # 3.12 fallback
        return magic + b"\x00\x00\x00\x00" + b"\x00" * 8

    def write_pyc(self, path: Path, code_bytes: bytes, with_header: bool = True) -> None:
        """Write a .pyc file, adding the header when the blob lacks one."""
        if with_header and code_bytes[:4] != self._pyz_magic:
            code_bytes = self.pyc_header() + code_bytes
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(code_bytes)

    def extract_to(self, out_dir: Path) -> list[Path]:
        """Materialise the whole archive into ``out_dir``.

        Returns the list of written files.  Layout mirrors PyInstaller:
        scripts at the root, PYZ modules expanded as package folders, binaries
        and data files at the root.

        v2.0.2: every entry is individually guarded — one locked target
        (antivirus / Windows folder permissions / a name Windows refuses)
        skips that entry with a warning instead of aborting the port.
        """
        out_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []
        skipped = 0
        for entry in self.entries:
            try:
                self._extract_entry(entry, out_dir, written)
            except (OSError, ValueError, UnicodeError) as exc:
                skipped += 1
                LOG.warning("entry %r skipped (%s: %s) — extraction continues",
                            entry.name, type(exc).__name__, exc)
        if skipped:
            LOG.warning("%d of %d entries skipped (locked / invalid names); "
                        "the port continues with the rest", skipped, len(self.entries))
        return written

    def _extract_entry(self, entry: TocEntry, out_dir: Path, written: list[Path]) -> None:
        if entry.entry_type in ("s", "m"):
            target = out_dir / (entry.name if entry.name.endswith(".pyc") else entry.name + ".pyc")
            self.write_pyc(target, entry.data)
            written.append(target)
        elif entry.entry_type == "z":
            for pyz_e in self._pyz_toc:
                if pyz_e.kind in ("b", "z", "m"):  # module bytecode
                    target = out_dir / (pyz_e.name.replace(".", "/") + ".pyc")
                    try:
                        self.write_pyc(target, self.pyz_entry_data(pyz_e))
                        written.append(target)
                    except Exception as exc:
                        LOG.warning("PYZ entry %s skipped: %s", pyz_e.name, exc)
        elif entry.entry_type in ("b", "d", "x"):
            # Archive names use Windows separators; normalise per host OS.
            target = out_dir.joinpath(*entry.name.replace("\\", "/").split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(entry.data)
            written.append(target)
        elif entry.entry_type == "o":
            (out_dir / "runtime_options.txt").open("a", encoding="utf-8").write(entry.name + "\n")

    def modules_light(self) -> dict[str, int]:
        """Fast module inventory (names -> sizes) without materialising files."""
        out: dict[str, int] = {}
        for e in self._pyz_toc:
            out[e.name] = e.length
        for e in self.entries:
            if e.entry_type in ("s", "m"):
                out.setdefault(e.name, e.uncompressed_size)
        return out


def open_archive(path: Path) -> PyInstallerArchive:
    """Read a file and parse it as a PyInstaller executable."""
    data = Path(path).read_bytes()
    if not PyInstallerArchive.is_pyinstaller(data):
        raise ExtractionError(f"{path} does not contain a PyInstaller archive")
    return PyInstallerArchive(data, Path(path).name).parse()
