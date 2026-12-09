"""DIB (BMP-in-ICO) decoding helpers for the OpenPort analyzer.

Windows ``RT_ICON`` resources are raw ``BITMAPINFOHEADER`` DIBs (32bpp BGRA,
bottom-up, height = XOR + AND planes).  Pillow's ICO plugin refuses some of
these, so OpenPort decodes them explicitly — this also keeps the analyzer
usable without Pillow for anything but the final PNG encode.
"""
from __future__ import annotations

import struct


def dib_to_rgba(raw: bytes) -> tuple[int, int, list[tuple[int, int, int, int]]] | None:
    """Decode a DIB into ``(width, height, [(r, g, b, a), ...])``.

    Supports BI_RGB at 32/24 bpp and 8 bpp with palette; returns ``None`` for
    anything else (top-down or compressed DIBs don't appear in PE icons).
    """
    if len(raw) < 40:
        return None
    (bi_size, bi_width, bi_height, _planes, bpp) = struct.unpack("<iiiHH", raw[:16])
    compression = struct.unpack("<I", raw[16:20])[0] if bi_size >= 20 else 0
    if compression != 0 or bi_width <= 0 or bi_height <= 0:
        return None
    # ICO DIBs always double the height (XOR plane + AND mask).
    h_xor = bi_height // 2 if bi_height >= 2 else bi_height
    header_end = bi_size
    palette = []
    if bpp == 8:
        colors = struct.unpack("<I", raw[32:36])[0] if bi_size >= 36 else 256
        colors = colors or 256
        for i in range(colors):
            off = header_end + i * 4
            b, g, r, _ = raw[off:off + 4]
            palette.append((r, g, b, 255))
    stride_map = {32: 4, 24: 3, 8: 1}
    if bpp not in stride_map:
        return None
    px = stride_map[bpp]
    stride = (bi_width * px + 3) & ~3  # rows are 4-byte aligned
    pixels: list[tuple[int, int, int, int]] = []
    for y in range(h_xor):
        row_off = header_end + (h_xor - 1 - y) * stride  # bottom-up
        for x in range(bi_width):
            o = row_off + x * px
            if bpp == 32:
                b, g, r, a = raw[o], raw[o + 1], raw[o + 2], raw[o + 3]
                pixels.append((r, g, b, a))
            elif bpp == 24:
                pixels.append((raw[o + 2], raw[o + 1], raw[o], 255))
            else:
                pr, pg, pb, pa = palette[raw[o]]
                pixels.append((pr, pg, pb, pa))
    return bi_width, h_xor, pixels


def dib_to_png(raw: bytes) -> bytes | None:
    """Decode a DIB and re-encode it as PNG using Pillow (if available)."""
    decoded = dib_to_rgba(raw)
    if decoded is None:
        return None
    w, h, pixels = decoded
    try:
        from PIL import Image
    except ImportError:
        return None
    img = Image.new("RGBA", (w, h))
    img.putdata(pixels)
    import io

    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()
