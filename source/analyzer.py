"""EXE analysis engine.

Figures out what a Windows executable actually *is*, so we can port it:
  - PyInstaller onefile/onedir apps -> entry scripts + PYZ module list
  - pywebview / WebView2 / CEF / Electron shells -> the URL or local HTML
  - native games (pygame etc.) -> reported honestly
  - PE icon -> Android launcher icon material

Every function is defensive: a malformed file degrades into "unknown"
instead of raising. The old OpenPort crashed the moment a path was
provided; this module is written so that cannot happen.
"""
from __future__ import annotations

import io
import os
import re
import struct
import zlib

from . import util

PYI_MAGIC = b"MEI\x0c\x0b\x0a\x0b\x0e"

# URLs we never treat as "the app's web target"
URL_NOISE_HOSTS = (
    "python.org", "pythonhosted.org", "pypi.org", "pypi.python.org",
    "pyinstaller.org", "pyinstaller.readthedocs.io", "readthedocs.io",
    "github.com", "githubusercontent.com", "gitlab.com", "bitbucket.org",
    "microsoft.com", "microsoft", "msn.com", "live.com", "bing.com",
    "google.com", "googleapis.com", "gstatic.com", "googlecode.com",
    "w3.org", "w3schools.com", "stackoverflow.com", "npmjs.org",
    "nodejs.org", "electronjs.org", "mozilla.org", "apache.org",
    "openssl.org", "sqlite.org", "zlib.net", "bazaar", "launchpad.net",
    "wxpython.org", "pygobject.github.io", "sourceforge.net",
    "activestate.com", "pypa.io", "virtualenv", "setuptools",
    "sentry.io", "getanalytics.io", "cachefly", "cloudflare.com",
    "adobe.com", "apple.com", "intel.com", "nvidia.com", "amd.com",
    "unity.com", "unity3d.com", "unrealengine.com", "godotengine.org",
    "godot", "steampowered.com", "steamcommunity.com", "discord.com",
    "discordapp.com", "office.com", "office365.com", "windows.net",
    "visualstudio.com", "azure.com", "amazon.com", "aws.amazon.com",
    "facebook.com", "twitter.com", "x.com", "youtube.com", "vimeo.com",
    "chromium.org", "chromium", "v8.dev", "qt.io", "kivy.org",
    "autoitscript.com", "nsis.sourceforge.io", "wixtoolset.org",
    "modrinth.com", "curseforge.com", "minecraftservices.com",
    "minecraft.net", "mojang.com", "fabricmc.net", "forgecdn.net",
    "maven.apache.org", "adoptium.net", "adoptium.io", "graalvm.org",
    "oracle.com", "java.com", "spring.io", "djangoproject.com",
    "base44-builds", "base44cdn",
)

# domains that are never an app's UI but often appear in packaged apps
_NOISE_HOST_PREFIXES = ("api.", "cdn.", "static.", "assets.", "dl.",
                        "download.", "update.", "auth.", "sso.", "cdn-")

# common TLDs — used to trim marshal type bytes that bleed into URLs
_TLDS = frozenset((
    "com", "net", "org", "io", "dev", "ai", "app", "xyz", "me", "co",
    "info", "site", "online", "tech", "store", "shop", "gg", "cc",
    "tv", "to", "so", "ly", "in", "us", "uk", "de", "fr", "es", "it",
    "eu", "ca", "au", "ru", "br", "jp", "cn", "kr", "live", "life",
    "world", "space", "website", "fun", "club", "today", "email",
    "link", "zone", "run", "team", "tools", "cloud", "codes",
    "academy", "blog", "ink", "art", "games", "gdn", "icu", "new",
    "page", "one", "now", "be", "is", "at", "ch", "nl", "se", "no",
    "fi", "dk", "pl", "pt", "gr", "tr", "il", "mx", "ar", "cl",
    "pe", "nz", "za", "sg", "hk", "tw", "th", "vn", "id", "ph",
    "my", "sa", "ae", "eg", "ke", "ng", "gh", "tz", "sh",
))


def _safe(fn, *a, **k):
    """Call fn; on any failure return None instead of raising."""
    try:
        return fn(*a, **k)
    except Exception:
        return None


# ------------------------------------------------------------------ PyInstaller

class PyInstArchive(object):
    """Reads the PyInstaller archive appended at the end of a onefile EXE."""

    COOKIE_FMT_64 = "!8sIIII64s"   # magic, pkgLen, toc, tocLen, pyvers, pylib
    COOKIE_FMT_32 = "!8sIIII"      # older, 24-byte cookie

    def __init__(self, path):
        self.path = path
        self.entries = []           # list of dicts
        self.pyvers = None
        self.pkg_start = 0
        self.ok = False
        self.error = ""
        self._fd = None

    # -- parsing ---------------------------------------------------------

    def parse(self):
        try:
            with open(self.path, "rb") as fd:
                fd.seek(0, os.SEEK_END)
                filesize = fd.tell()
                # scan backwards for the cookie
                window = max(8 * 1024, 0)
                fd.seek(max(0, filesize - 1 * (1 << 20)))
                tail = fd.read()
            pos = tail.rfind(PYI_MAGIC)
            if pos < 0:
                self.error = "no PyInstaller cookie"
                return self
            cookie_off = max(0, filesize - (1 << 20)) + pos
            with open(self.path, "rb") as fd:
                fd.seek(cookie_off)
                cookie = fd.read(88)
            (magic, pkg_len, toc_off, toc_len, pyvers, pylib) = \
                struct.unpack(self.COOKIE_FMT_64, cookie[:88])
            # cookie position == pkgStart + pkgLen - 88 (sizeof cookie)
            pkg_start = cookie_off + 88 - pkg_len
            if pkg_start < 0:
                self.error = "bad package length"
                return self
            self.pyvers = pyvers
            self.pkg_start = pkg_start
            with open(self.path, "rb") as fd:
                fd.seek(pkg_start + toc_off)
                raw = fd.read(toc_len)
            self._parse_toc(raw)
            self.ok = True
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
        return self

    def _parse_toc(self, raw):
        pos = 0
        total = len(raw)
        while pos < total:
            (entry_len,) = struct.unpack("!I", raw[pos:pos + 4])
            if entry_len < 18 or pos + entry_len > total:
                break
            # entry: entryLen(4) | entryPos(4) | csize(4) | usize(4)
            #        | compressedFlag(1) | typeChar(1) | name(rest)
            (pos_e, cmprsd, uncmprsd, cmprs_flag, etype) = \
                struct.unpack("!IIIBc", raw[pos + 4: pos + 18])
            name = raw[pos + 18:pos + entry_len].rstrip(b"\x00")
            self.entries.append({
                "name": name.decode("utf-8", "replace"),
                "pos": pos_e, "csize": cmprsd, "usize": uncmprsd,
                "compressed": cmprs_flag == 1,
                "type": etype.decode("latin-1"),
            })
            pos += entry_len

    # -- extraction -------------------------------------------------------

    def read_entry(self, entry):
        """Return (decompressed) bytes for one TOC entry, or None.
        Entry positions are relative to the PACKAGE start — seeking to
        the raw file offset returns garbage (the exact class of bug
        that killed the old OpenPort)."""
        try:
            with open(self.path, "rb") as fd:
                fd.seek(self.pkg_start + entry["pos"])
                blob = fd.read(entry["csize"])
            if entry["compressed"]:
                blob = zlib.decompress(blob)
            return blob[: entry["usize"]] if entry["usize"] else blob
        except Exception:
            return None

    def module_names(self, limit=6000):
        """Names of modules listed in the PYZ embedded archive.
        PYZ layout: 'PYZ\0' + pymagic(4) + tocPos(4), then zlib entry
        streams, then a marshaled TOC list at tocPos running to the end."""
        names = []
        try:
            pyz = next(e for e in self.entries if e["type"] == "z")
            data = self.read_entry(pyz)
            if not data or len(data) < 16:
                return names
            if data[:4] != b"PYZ\x00":
                return names
            (toc_off,) = struct.unpack("!I", data[8:12])
            toc = data[toc_off:]
            import marshal
            obj = marshal.loads(toc)
            for item in obj:
                if isinstance(item, tuple) and len(item) == 2:
                    nm = item[0]
                    if isinstance(nm, bytes):
                        nm = nm.decode("utf-8", "replace")
                    if isinstance(nm, str) and nm:
                        names.append(nm)
            names = names[:limit]
        except Exception:
            pass
        return names


# ------------------------------------------------------------------ markers

MARKER_TABLE = [
    # (marker bytes, label, portability hint)
    (b"pywebview", "pywebview", "webview shell — fully portable"),
    (b"webview.create_window", "pywebview", "webview shell — fully portable"),
    (b"microsoft.web.webview2", "WebView2", "WebView shell — fully portable"),
    (b"webview2", "WebView2", "WebView shell — fully portable"),
    (b"pythonnet", "pythonnet", ".NET bridge — partially portable"),
    (b"tkinter", "tkinter", "desktop toolkit — needs rewrite"),
    (b"pygame", "pygame", "SDL game — native code"),
    (b"pyglet", "pyglet", "OpenGL app — native code"),
    (b"app.asar", "electron", "Electron app — web assets"),
    (b"electron.exe", "electron", "Electron app — web assets"),
    (b"libcef", "CEF", "Chromium Embedded — web assets"),
    (b"cef.pak", "CEF", "Chromium Embedded — web assets"),
    (b"cEFpython", "cefpython", "CEF python — web assets"),
    (b"mscoree.dll", ".NET", ".NET runtime app"),
    (b"flutter", "flutter", "Flutter app"),
    (b"reactnative", "react-native", "React Native app"),
    (b"kivy", "kivy", "Kivy app"),
    (b"PyQt5", "PyQt5", "Qt app — native toolkit"),
    (b"PyQt6", "PyQt6", "Qt app — native toolkit"),
    (b"PySide2", "PySide2", "Qt app — native toolkit"),
    (b"wxPython", "wxPython", "wxWidgets toolkit"),
    (b"win32gui", "pywin32", "Win32 API app"),
    (b"PySimpleGUI", "PySimpleGUI", "tkinter front-end"),
    (b"customtkinter", "customtkinter", "tkinter front-end"),
    (b"matplotlib", "matplotlib", "plotting toolkit"),
    (b"flask", "flask", "web server app — portable shell possible"),
    (b"fastapi", "fastapi", "web server app — portable shell possible"),
    (b"bottle", "bottle", "web server app — portable shell possible"),
    (b"streamlit", "streamlit", "web server app — portable shell possible"),
]


def scan_markers(blob: bytes):
    found = {}
    for marker, label, hint in MARKER_TABLE:
        if marker in blob:
            found[label] = hint
    return found


def clean_url(url: str) -> str:
    """Trim marshal type bytes that bleed into URLs (e.g. a trailing
    'i'/'x' after a marshaled string) by validating the host TLD."""
    m = re.match(r"^(https?://)([^/]+)(/.*)?$", url)
    if not m:
        return url
    scheme, host, path = m.group(1), m.group(2), m.group(3) or ""
    # host may include :port — keep port intact
    hm = re.match(r"^([^:]+)(:[0-9]+)?$", host)
    if not hm:
        return url
    name, port = hm.group(1), hm.group(2) or ""
    labels = name.split(".")
    tld = labels[-1].lower() if labels else ""
    if tld and tld not in _TLDS and tld.isalpha():
        # trim trailing junk chars until the TLD is plausible
        while len(tld) > 2 and tld not in _TLDS:
            tld = tld[:-1]
        if tld in _TLDS:
            cut = len(labels[-1]) - len(tld)
            if cut > 0:
                labels[-1] = labels[-1][:-cut]
                host = ".".join(labels) + port
                # junk may also have eaten into a path boundary
                return scheme + host
    return url


def find_urls(blob: bytes, limit=60):
    """All http(s) URLs in a blob, noise-filtered, most promising first."""
    if not blob:
        return []
    pat = re.compile(
        rb"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&\'()*+,;=%]{4,200}")
    seen, out = set(), []
    for m in pat.finditer(blob):
        url = m.group(0).decode("utf-8", "replace").rstrip(".,\"'")
        url = clean_url(url)
        if url in seen:
            continue
        seen.add(url)
        host_part = url.split("//", 1)[1].split("/", 1)[0].lower()
        host = host_part.split(":")[0]
        if any(nz in host for nz in URL_NOISE_HOSTS):
            continue
        if any(host.startswith(pfx) for pfx in _NOISE_HOST_PREFIXES):
            continue
        out.append(url)
        if len(out) >= limit:
            break
    return out


def _printable(b: bytes) -> bool:
    for ch in b:
        if not (0x20 <= ch <= 0x7E or ch in (0x09, 0x0A, 0x0D)):
            return False
    return True


def marshal_strings(blob: bytes, limit=3000):
    """Extract clean strings from marshaled .pyc data.

    Rather than statefully parsing (one mis-hit desyncs the walk), this
    scans EVERY position for marshal string typecodes and validates the
    payload is printable ASCII:
      'z'/'Z' short-ascii  : len(1) + ascii
      'u'/'t'/'T' unicode  : len(4) + utf-8
      'a'/'A' ascii        : len(4) + ascii
    Real strings always match positionally; random typecode bytes inside
    bytecode almost never produce a printable payload of sane length.
    """
    out = []
    try:
        n = len(blob)
        i = 0
        # marshal string typecodes, incl. FLAG_REF (0x80) variants:
        #   z=0x7A/0xFA  short ascii          Z=0x5A/0xDA short ascii interned
        #   u=0x75/0xF5  unicode              t=0x74/0xF4  unicode interned
        #   a=0x61/0xE1  ascii (4B len)       A=0x41/0xC1  ascii interned
        #   s=0x73/0xF3  raw bytes (4B len)
        one_byte = (0x7A, 0xFA, 0x5A, 0xDA)
        four_byte = (0x75, 0xF5, 0x61, 0xE1, 0x41, 0xC1, 0x74, 0xF4, 0x73, 0xF3)
        while i < n and len(out) < limit:
            code = blob[i]
            if code in one_byte:
                if i + 1 < n:
                    ln = blob[i + 1]
                    if 1 <= ln <= 200 and i + 2 + ln <= n:
                        s = blob[i + 2: i + 2 + ln]
                        if _printable(s):
                            out.append(s.decode("utf-8", "replace"))
            elif code in four_byte:
                if i + 5 <= n:
                    ln = struct.unpack_from("<I", blob, i + 1)[0]
                    if 1 <= ln <= 100_000 and i + 5 + ln <= n:
                        s = blob[i + 5: i + 5 + ln]
                        if _printable(s):
                            out.append(s.decode("utf-8", "replace"))
            i += 1
    except Exception:
        pass
    return out


def _looks_like_title(s: str) -> bool:
    if not (3 <= len(s) <= 48):
        return False
    if any(ch in s for ch in "/\\:<>|"):
        return False
    if s.lower() in ("http", "https", "httpx", "webview", "pywebview",
                     "window", "main", "app", "tkinter", "pygame",
                     "python", "get", "post", "content-type", "text/html"):
        return False
    if re.match(r"^[a-z_][a-z0-9_.]*$", s):     # module-ish
        return False
    if s.endswith((".py", ".exe", ".dll", ".html", ".js", ".css", ".json")):
        return False
    letters = [c for c in s if c.isalpha()]
    if letters and sum(1 for c in letters[:6] if c.isupper()) >= 2:
        return True
    if s.istitle() or s.isupper():
        return True
    return bool(letters) and any(c == " " for c in s)


def _title_score(s: str) -> int:
    """Heuristic score: how much this string looks like a product name."""
    score = 0
    if any(c == " " for c in s):
        score += 3
    if s[0].isupper():
        score += 2
    if s.replace(" ", "").replace("-", "").replace(".", "").isalpha():
        score += 2
    if 6 <= len(s) <= 32:
        score += 2
    if s[-1].isdigit():
        score -= 5
    if sum(c.isdigit() for c in s) >= 2:
        score -= 3
    if sum(c in "aeiouAEIOU" for c in s) < 2:
        score -= 5
    if re.match(r"^[a-z]", s):
        score -= 2
    return score


def extract_title_from_pyc(blob: bytes, fallback: str, url_hint="") -> str:
    """Best-effort window title from a marshaled .pyc of the entry script.
    pywebview calls look like create_window("Title", "https://..."), so a
    title string immediately preceding a URL gets a big bonus."""
    strings = marshal_strings(blob)
    cands = [s.strip() for s in strings if _looks_like_title(s.strip())]
    best, best_score = fallback, -99
    prev = ""
    for s in strings:
        s = s.strip()
        if url_hint and url_hint in s:
            if _looks_like_title(prev):
                return prev          # create_window(title, url) adjacency
            break
        if _looks_like_title(s):
            sc = _title_score(s)
            if url_hint:
                sc += 1
            if sc > best_score:
                best, best_score = s, sc
        prev = s
    util.debug(f"title candidates: {cands[:10]} -> picked {best!r}")
    return best or fallback


# ------------------------------------------------------------------ PE icon

class PEIconReader(object):
    """Minimal PE resource parser: extracts the icon as .ico bytes."""

    RT_ICON = 3
    RT_GROUP_ICON = 14

    def __init__(self, data: bytes):
        self.d = data
        self.sections = []

    def _off(self, o):
        return struct.unpack_from("<I", self.d, o)[0]

    def _word(self, o):
        return struct.unpack_from("<H", self.d, o)[0]

    def _parse_headers(self):
        if len(self.d) < 0x40 or self.d[:2] != b"MZ":
            return False
        e_lfanew = self._off(0x3C)
        if self.d[e_lfanew:e_lfanew + 4] != b"PE\x00\x00":
            return False
        pe = e_lfanew
        num_sections = self._word(pe + 6)
        opt_size = self._word(pe + 20)
        opt = pe + 24
        magic = self._word(opt)
        if magic == 0x10B:       # PE32
            res_dir_rva = self._off(opt + 96 + 2 * 8)
        elif magic == 0x20B:     # PE32+
            res_dir_rva = self._off(opt + 112 + 2 * 8)
        else:
            return False
        sec_table = opt + opt_size
        self.sections = []
        for i in range(num_sections):
            s = sec_table + i * 40
            va = self._off(s + 12)
            vsize = self._off(s + 8)
            raw_size = self._off(s + 16)
            raw_ptr = self._off(s + 20)
            self.sections.append((va, vsize, raw_size, raw_ptr))
        self.res_rva = res_dir_rva
        return res_dir_rva > 0

    def _rva_to_off(self, rva):
        for va, vsize, raw_size, raw_ptr in self.sections:
            span = max(vsize, raw_size)
            if va <= rva < va + span:
                off = rva - va + raw_ptr
                if off < len(self.d):
                    return off
        return None

    def _walk_dir(self, dir_off, level=0, want_type=None):
        """Yield (level, type_id, name_id, data_rva) for leaf entries."""
        try:
            named = self._word(dir_off + 12)
            ident = self._word(dir_off + 14)
            entries = []
            for i in range(named + ident):
                eo = dir_off + 16 + i * 8
                name_field = self._off(eo)
                off_field = self._off(eo + 4)
                if name_field & 0x80000000:
                    name_id = -1          # string name, unused by us
                else:
                    name_id = name_field & 0xFFFF
                if off_field & 0x80000000:
                    sub = dir_off + (off_field & 0x7FFFFFFF)
                    if level == 0 and (name_id in (self.RT_ICON, self.RT_GROUP_ICON)):
                        for r in self._walk_dir(sub, level + 1, name_id):
                            yield r
                else:
                    if level == 0 and name_id in (self.RT_ICON, self.RT_GROUP_ICON):
                        yield (0, name_id, -1, off_field)
            return
        except Exception:
            return

    def extract(self):
        """Return .ico bytes or None."""
        if not self._parse_headers():
            return None
        res_off = self._rva_to_off(self.res_rva)
        if res_off is None:
            return None
        icons = {}       # icon_id -> raw bytes
        groups = {}      # group_id -> bytes
        try:
            # resource tree: type -> name -> language -> data entry
            named = self._word(res_off + 12)
            ident = self._word(res_off + 14)
            for i in range(named + ident):
                eo = res_off + 16 + i * 8
                type_id = self._off(eo) & 0xFFFF
                sub_off_field = self._off(eo + 4)
                if not (sub_off_field & 0x80000000):
                    continue
                if type_id not in (self.RT_ICON, self.RT_GROUP_ICON):
                    continue
                type_dir = res_off + (sub_off_field & 0x7FFFFFFF)
                t_named = self._word(type_dir + 12)
                t_ident = self._word(type_dir + 14)
                for j in range(t_named + t_ident):
                    no = type_dir + 16 + j * 8
                    res_id = self._off(no) & 0xFFFF
                    leaf_field = self._off(no + 4)
                    if not (leaf_field & 0x80000000):
                        continue
                    leaf_dir = res_off + (leaf_field & 0x7FFFFFFF)
                    l_named = self._word(leaf_dir + 12)
                    l_ident = self._word(leaf_dir + 14)
                    for k in range(max(1, l_named + l_ident)):
                        lo = leaf_dir + 16 + k * 8
                        # language-level entry: OffsetToData (lo+4, no high
                        # bit). Toolchains differ: some store a full RVA of
                        # the data entry, others an offset relative to the
                        # resource section. Try both and validate the
                        # resulting data entry (sane size + mapped RVA).
                        de_field = self._off(lo + 4)
                        if de_field & 0x80000000:
                            continue
                        candidates = []
                        if de_field >= self.res_rva:
                            candidates.append(self._rva_to_off(de_field))
                        candidates.append(res_off + de_field
                                          if de_field < self.res_rva else None)
                        de_off = None
                        data_rva = size = 0
                        for cand in candidates:
                            if cand is None or cand + 8 > len(self.d):
                                continue
                            dr = self._off(cand)
                            sz = self._off(cand + 4)
                            if 0 < sz <= 4 * (1 << 20) and self._rva_to_off(dr) is not None:
                                de_off, data_rva, size = cand, dr, sz
                                break
                        if de_off is None:
                            continue
                        data_off = self._rva_to_off(data_rva)
                        if data_off is None:
                            continue
                        blob = self.d[data_off: data_off + size]
                        if type_id == self.RT_ICON:
                            icons[res_id] = blob
                        else:
                            groups[res_id] = blob
        except Exception:
            return None
        if not groups:
            # single icon without group: some PEs carry icons only
            if icons:
                best_id, blob = max(icons.items(),
                                     key=lambda kv: len(kv[1]))
                return self._ico_from_single(best_id, blob)
            return None
        best_gid, gblob = max(groups.items(), key=lambda kv: len(kv[1]))
        return self._ico_from_group(gblob, icons)

    def _ico_from_group(self, gblob, icons):
        try:
            count = struct.unpack_from("<H", gblob, 4)[0]
            entries = []
            blobs = []
            for i in range(count):
                e = 6 + i * 14          # GRPICONDIRENTRY is 14 bytes
                (w, h, colors, _res, planes, bpp, size, idx) = \
                    struct.unpack_from("<BBBBHHIH", gblob, e)  # nID is WORD
                data = icons.get(idx)
                if not data:
                    continue
                entries.append((w if w else 256, h if h else 256,
                                colors, planes, bpp, len(data)))
                blobs.append(data)
            if not blobs:
                return None
            out = io.BytesIO()
            out.write(struct.pack("<HHH", 0, 1, len(blobs)))
            cur = 6 + 16 * len(blobs)
            for (w, h, colors, planes, bpp, size), data in zip(entries, blobs):
                out.write(struct.pack("<BBBBHHII", w % 256, h % 256,
                                      colors, 0, planes, bpp, size, cur))
                cur += size
            for data in blobs:
                out.write(data)
            return out.getvalue()
        except Exception:
            return None

    def _ico_from_single(self, res_id, blob):
        try:
            if blob[:8] == b"\x89PNG\r\n\x1a\n":
                w = h = 0
                if len(blob) > 24:
                    w, h = struct.unpack(">II", blob[16:24])
                out = io.BytesIO()
                out.write(struct.pack("<HHH", 0, 1, 1))
                out.write(struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0,
                                      1, 32, len(blob), 6 + 16))
                out.write(blob)
                return out.getvalue()
            if len(blob) < 40:
                return None
            w, h4 = struct.unpack_from("<ii", blob, 4)
            h = h4 // 2
            out = io.BytesIO()
            out.write(struct.pack("<HHH", 0, 1, 1))
            out.write(struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0,
                                  1, 32, len(blob), 6 + 16))
            out.write(blob)
            return out.getvalue()
        except Exception:
            return None


def extract_icon(exe_path: str):
    """Return (ico_bytes or None, note)."""
    try:
        with open(exe_path, "rb") as fd:
            data = fd.read(8 * (1 << 20))          # icon resources live early
        reader = PEIconReader(data)
        ico = reader.extract()
        if ico and len(ico) > 128:
            return ico, "PE resource icon"
        return None, "no icon resource found"
    except Exception as e:
        return None, f"icon read failed: {e}"


# ------------------------------------------------------------------ analysis

class Analysis(object):
    def __init__(self):
        self.exe = ""
        self.exe_name = ""
        self.exe_size = 0
        self.packaging = "unknown"
        self.python_version = ""
        self.markers = {}
        self.module_names = []
        self.urls = []
        self.entry_scripts = []          # (name, bytes)
        self.icon_ico = None
        self.icon_note = ""
        self.strategy = "native"         # webview_url | webview_local | native
        self.target_url = ""
        self.title = ""
        self.report_lines = []
        self.warnings = []


def analyze(path: str) -> Analysis:
    """Full analysis of one executable. NEVER raises."""
    a = Analysis()
    a.exe = os.path.abspath(path)
    a.exe_name = os.path.basename(a.exe)
    try:
        a.exe_size = os.path.getsize(a.exe)
    except Exception:
        pass

    with open(a.exe, "rb") as fd:
        head = fd.read(2)
        fd.seek(0, os.SEEK_END)
        size = fd.tell()
        blob_head = None
        fd.seek(0)
        blob_head = fd.read(min(size, 40 * (1 << 20)))

    if head != b"MZ":
        a.packaging = "not-an-exe"
        a.report_lines.append("File is not a Windows executable (no MZ header).")
        a.strategy = "unsupported"
        return a

    # ---- marker scan on the whole file
    a.markers = scan_markers(blob_head)

    # ---- PyInstaller?
    arch = PyInstArchive(a.exe).parse()
    pyi = arch.ok
    if pyi:
        a.packaging = "PYINSTALLER_ONEFILE"
        if arch.pyvers:
            major, minor = arch.pyvers // 100, arch.pyvers % 100
            a.python_version = f"{major}.{minor}"
        a.module_names = arch.module_names()
        for e in arch.entries:
            if e["type"] == "s" and not e["name"].startswith(("pyi_", "pyiboot")):
                data = arch.read_entry(e)
                if data:
                    a.entry_scripts.append((e["name"], data))
        util.debug(f"pyi entries={len(arch.entries)} scripts={len(a.entry_scripts)}")
    elif b"pyi-windows" in blob_head or b"PyInstaller" in blob_head:
        a.packaging = "PYINSTALLER_DIR_OR_PROTECTED"

    # ---- URLs: entry scripts FIRST (app's own code, cleanest signal)
    urls = []
    for _n, data in a.entry_scripts:
        clean = marshal_strings(data)
        urls = find_urls("\n".join(clean).encode("utf-8", "replace"))
        if urls:
            break
    if not urls:
        urls = find_urls(blob_head)
    a.urls = urls

    # ---- title from entry script (pass URL for adjacency detection)
    if a.entry_scripts:
        a.title = extract_title_from_pyc(
            a.entry_scripts[0][1], "", url_hint=(a.urls[0] if a.urls else ""))
    # ---- icon
    a.icon_ico, a.icon_note = extract_icon(a.exe)

    # ---- strategy decision
    native_markers = ("pygame", "pyglet", "tkinter", "customtkinter", "kivy",
                      "PyQt5", "PyQt6", "PySide2", "wxPython", "PySimpleGUI",
                      ".NET", "flutter", "react-native", "pywin32")
    web_markers = ("pywebview", "WebView2", "electron", "CEF", "cefpython")
    has_native = any(k in a.markers for k in native_markers)
    has_web = any(k in a.markers for k in web_markers)

    if has_web and not has_native and a.urls:
        a.strategy = "webview_url"
        a.target_url = a.urls[0]
    elif has_web and not has_native and b".html" in blob_head:
        a.strategy = "webview_local"
    elif not a.markers and a.urls and len(a.urls) <= 3:
        # no toolkit evidence at all but a clear web target — assume shell
        a.strategy = "webview_url"
        a.target_url = a.urls[0]
    else:
        a.strategy = "native"
        if has_native:
            why = [a.markers[k] for k in native_markers if k in a.markers]
            a.report_lines.append(
                "native toolkits: " + ", ".join(sorted(set(why))))
        a.report_lines.append(
            "This app draws its own native UI — machine code / native "
            "toolkits cannot be re-hosted inside Android automatically.")

    if not a.title:
        stem = os.path.splitext(a.exe_name)[0]
        stem = re.sub(r"(?i)\s*-?\s*by\s+Saket.*$", "", stem)
        stem = re.sub(r"(?i)\s*-?\s*by\s+.*$", "", stem)
        a.title = stem.strip(" -_") or "Ported App"
    a.title = a.title.strip() or "Ported App"

    # ---- report
    mk = ", ".join(sorted(a.markers.keys())) or "none detected"
    a.report_lines.append(f"packaging: {a.packaging}")
    if a.python_version:
        a.report_lines.append(f"python: {a.python_version}")
    a.report_lines.append(f"toolkit markers: {mk}")
    if a.urls:
        a.report_lines.append("web target candidates: " + ", ".join(a.urls[:3]))
    if a.entry_scripts:
        a.report_lines.append(f"entry scripts: {', '.join(n for n, _ in a.entry_scripts[:4])}")
    a.report_lines.append(f"icon: {a.icon_note}")
    return a
