"""Pure-Python image toolkit for OpenPort (no Pillow, no pip).

Needed only for launcher icon generation:
  - decode .ico frames (PNG-in-ICO and legacy BMP-in-ICO)
  - decode/encode PNG (8-bit gray/RGB/RGBA/palette, non-interlaced)
  - box-filter resize
  - dominant color extraction
  - default branded icon drawing

Everything degrades gracefully: any decode failure just returns None
and the caller falls back to the default icon.
"""
from __future__ import annotations

import io
import struct
import zlib


def _clamp(v):
    return 0 if v < 0 else (255 if v > 255 else v)


# ---------------------------------------------------------------- PNG decode

_PNG_SIG = b"\x89PNG\r\n\x1a\n"


def decode_png(data: bytes):
    """Return (w, h, rgba bytes) or None. 8-bit, non-interlaced only."""
    try:
        if data[:8] != _PNG_SIG:
            return None
        pos = 8
        idat = b""
        w = h = bd = ct = None
        palette = None
        trns = None
        while pos + 8 <= len(data):
            (length,) = struct.unpack(">I", data[pos:pos + 4])
            ctype = data[pos + 4:pos + 8]
            chunk = data[pos + 8:pos + 8 + length]
            if ctype == b"IHDR":
                w, h, bd, ct = struct.unpack(">IIBB", chunk[:10])
            elif ctype == b"PLTE":
                palette = chunk
            elif ctype == b"tRNS":
                trns = chunk
            elif ctype == b"IDAT":
                idat += chunk
            elif ctype == b"IEND":
                break
            pos += 12 + length
        if w is None or bd != 8 or (ct not in (0, 2, 3, 4, 6)):
            return None
        raw = zlib.decompress(idat)
        channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
        stride = w * channels
        out = bytearray(w * h * 4)
        prev = bytearray(stride)
        for y in range(h):
            fpos = y * (stride + 1)
            f = raw[fpos]
            line = bytearray(raw[fpos + 1: fpos + 1 + stride])
            if f == 1:                      # Sub
                for i in range(channels, stride):
                    line[i] = (line[i] + line[i - channels]) & 0xFF
            elif f == 2:                    # Up
                for i in range(stride):
                    line[i] = (line[i] + prev[i]) & 0xFF
            elif f == 3:                    # Average
                for i in range(stride):
                    left = line[i - channels] if i >= channels else 0
                    line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
            elif f == 4:                     # Paeth
                for i in range(stride):
                    a = line[i - channels] if i >= channels else 0
                    b = prev[i]
                    c = prev[i - channels] if i >= channels else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    line[i] = (line[i] + pr) & 0xFF
            for x in range(w):
                o = x * channels
                d = (y * w + x) * 4
                if ct == 6:                 # RGBA
                    out[d] = line[o]
                    out[d + 1] = line[o + 1]
                    out[d + 2] = line[o + 2]
                    out[d + 3] = line[o + 3]
                elif ct == 2:               # RGB
                    out[d:d + 3] = line[o:o + 3]
                    out[d + 3] = 255
                elif ct == 4:               # GA
                    out[d] = out[d + 1] = out[d + 2] = line[o]
                    out[d + 3] = line[o + 1]
                elif ct == 0:               # G
                    out[d] = out[d + 1] = out[d + 2] = line[o]
                    out[d + 3] = 255
                elif ct == 3:               # palette
                    pi = line[o] * 3
                    r = g = b = 0
                    if palette and pi + 2 < len(palette) + 3:
                        r, g, b = palette[pi:pi + 3]
                    out[d], out[d + 1], out[d + 2] = r, g, b
                    out[d + 3] = (trns[line[o]] if trns and line[o] < len(trns)
                                 else 255)
            prev = line
        return w, h, bytes(out)
    except Exception:
        return None


# ---------------------------------------------------------------- PNG encode

def encode_png(w: int, h: int, rgba: bytes) -> bytes:
    """Minimal PNG writer: 8-bit RGBA, filter 0."""
    raw = bytearray()
    stride = w * 4
    for y in range(h):
        raw.append(0)
        raw += rgba[y * stride:(y + 1) * stride]
    comp = zlib.compress(bytes(raw), 6)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload +
                struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return (_PNG_SIG + chunk(b"IHDR", ihdr) + chunk(b"IDAT", comp) +
            chunk(b"IEND", b""))


# ---------------------------------------------------------------- ICO decode

def decode_ico(data: bytes):
    """Return list of frames as (w, h, rgba). Best (largest) first."""
    frames = []
    try:
        if len(data) < 22 or data[:4] != b"\x00\x00\x01\x00":
            return frames
        count = struct.unpack_from("<H", data, 4)[0]
        for i in range(count):
            e = 6 + i * 16
            (w, h, _colors, _res, planes, bpp, size, off) = \
                struct.unpack_from("<BBBBHHII", data, e)
            w = w if w else 256
            h = h if h else 256
            blob = data[off:off + size]
            if not blob:
                continue
            frame = None
            if blob[:8] == _PNG_SIG:
                dec = decode_png(blob)
                if dec:
                    frame = dec
            else:
                frame = _decode_ico_bmp(blob)
            if frame:
                frames.append((frame[0], frame[1], frame[2]))
        frames.sort(key=lambda f: f[0] * f[1], reverse=True)
    except Exception:
        pass
    return frames


def _decode_ico_bmp(blob: bytes):
    try:
        (hsz, w, h2, planes, bpp) = struct.unpack_from("<IiiHH", blob, 0)
        if hsz < 40 or w <= 0 or h2 <= 0:
            return None
        h = h2 // 2
        if bpp == 32:
            off = hsz
            stride = ((w * 4 + 3) // 4) * 4
            rgba = bytearray(w * h * 4)
            for y in range(h):
                src = off + (h - 1 - y) * stride
                for x in range(w):
                    b, g, r, a = blob[src + x * 4: src + x * 4 + 4]
                    d = (y * w + x) * 4
                    rgba[d], rgba[d + 1], rgba[d + 2] = r, g, b
                    rgba[d + 3] = a
            return w, h, bytes(rgba)
        if bpp == 24:
            off = hsz
            stride = ((w * 3 + 3) // 4) * 4
            rgba = bytearray(w * h * 4)
            for y in range(h):
                src = off + (h - 1 - y) * stride
                for x in range(w):
                    b, g, r = blob[src + x * 3: src + x * 3 + 3]
                    d = (y * w + x) * 4
                    rgba[d], rgba[d + 1], rgba[d + 2] = r, g, b
                    rgba[d + 3] = 255
            return w, h, bytes(rgba)
        if bpp == 8:
            off = hsz
            ncolors = struct.unpack_from("<I", blob, 32)[0] or 256
            pal = blob[off:off + ncolors * 4]
            px = off + ncolors * 4
            stride = ((w + 3) // 4) * 4
            rgba = bytearray(w * h * 4)
            for y in range(h):
                src = px + (h - 1 - y) * stride
                for x in range(w):
                    idx = blob[src + x]
                    d = (y * w + x) * 4
                    if idx * 4 + 3 <= len(pal):
                        b, g, r, _ = pal[idx * 4:idx * 4 + 4]
                        rgba[d], rgba[d + 1], rgba[d + 2] = r, g, b
                    rgba[d + 3] = 255
            return w, h, bytes(rgba)
        return None
    except Exception:
        return None


# ---------------------------------------------------------------- resize

def resize(w: int, h: int, rgba: bytes, dw: int, dh: int) -> bytes:
    """Box-filter resample (down or up). Returns dw*dh*4 bytes."""
    if dw <= 0 or dh <= 0:
        return b""
    out = bytearray(dw * dh * 4)
    sx = w / dw
    sy = h / dh
    for dy in range(dh):
        y0 = int(dy * sy)
        y1 = min(int((dy + 1) * sy) + 1, h)
        for dx in range(dw):
            x0 = int(dx * sx)
            x1 = min(int((dx + 1) * sx) + 1, w)
            r = g = b = a = 0.0
            n = 0
            for yy in range(y0, y1):
                rowbase = yy * w * 4
                for xx in range(x0, x1):
                    o = rowbase + xx * 4
                    pa = rgba[o + 3]
                    r += rgba[o] * pa
                    g += rgba[o + 1] * pa
                    b += rgba[o + 2] * pa
                    a += pa
                    n += 1
            d = (dy * dw + dx) * 4
            if n and a:
                out[d] = _clamp(int(r / a))
                out[d + 1] = _clamp(int(g / a))
                out[d + 2] = _clamp(int(b / a))
                out[d + 3] = _clamp(int(a / n))
            elif n:
                out[d] = _clamp(int(r / n))
                out[d + 1] = _clamp(int(g / n))
                out[d + 2] = _clamp(int(b / n))
                out[d + 3] = 0
    return bytes(out)


def dominant_color(w: int, h: int, rgba: bytes):
    """Average color of opaque pixels -> (r, g, b)."""
    try:
        r = g = b = n = 0
        total = w * h
        step = max(1, total // 4096)
        for i in range(0, total, step):
            o = i * 4
            a = rgba[o + 3]
            if a > 40:
                r += rgba[o] * a
                g += rgba[o + 1] * a
                b += rgba[o + 2] * a
                n += a
        if n == 0:
            return (29, 100, 232)
        return (r // n, g // n, b // n)
    except Exception:
        return (29, 100, 232)


def fit_square(w: int, h: int, rgba: bytes, canvas: int) -> bytes:
    """Place the image centered on a transparent square canvas, scaled
    to fit (keeps aspect)."""
    scale = min(canvas / w, canvas / h) if w and h else 1
    dw = max(1, int(w * scale))
    dh = max(1, int(h * scale))
    inner = resize(w, h, rgba, dw, dh)
    out = bytearray(canvas * canvas * 4)
    ox = (canvas - dw) // 2
    oy = (canvas - dh) // 2
    for y in range(dh):
        src = y * dw * 4
        dst = ((oy + y) * canvas + ox) * 4
        out[dst:dst + dw * 4] = inner[src:src + dw * 4]
    return bytes(out)


# ---------------------------------------------------------------- default icon

def default_icon_rgba(size: int, label=""):
    """Branded fallback: rounded blue square + white play glyph."""
    c = size
    rgba = bytearray(c * c * 4)
    br, bg, bb = (29, 100, 232)
    rad = max(1, c // 6)
    cx = cy = c / 2
    # play triangle: pointing right, centered
    tri_h = c * 0.36
    tri_w = c * 0.34
    tx0 = cx - tri_w * 0.25
    ty0 = cy - tri_h / 2
    ty1 = cy + tri_h / 2
    tx1 = tx0 + tri_w
    # slope for the two angled edges
    for y in range(c):
        for x in range(c):
            d = (y * c + x) * 4
            # rounded-rect mask
            qx = min(x, c - 1 - x)
            qy = min(y, c - 1 - y)
            inside = qx < rad or qy < rad
            if not inside:
                # corner distance test
                cxx = rad - qx if qx < rad else 0
                cyy = rad - qy if qy < rad else 0
                if qx < rad and qy < rad:
                    inside = (qx * qx + qy * qy) <= rad * rad
                else:
                    inside = True
            if not inside:
                continue
            rgba[d], rgba[d + 1], rgba[d + 2] = br, bg, bb
            rgba[d + 3] = 255
            # play glyph (filled triangle)
            if tx0 <= x <= tx1:
                prog = (x - tx0) / max(tri_w, 1)
                half = (tri_h / 2) * (1 - prog)
                if abs(y - cy) <= half:
                    rgba[d], rgba[d + 1], rgba[d + 2] = 255, 255, 255
    return c, c, bytes(rgba)
