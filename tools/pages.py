"""Shared access to the DBASE300 document pages (palette-indexed sprites)."""
import struct

import numpy as np

PALETTE_RECORD = 0x8  # first close-up video; carries the in-game palette


def palette(d3):
    o = PALETTE_RECORD + 4 + 0x18
    return np.minimum(255, np.frombuffer(d3[o:o + 0x300], np.uint8).reshape(256, 3).astype(int) * 4).astype(np.uint8)


def rle_decode(src, n):
    out = bytearray()
    i = 0
    while len(out) < n:
        b = src[i]
        i += 1
        if b < 0xF1:
            out.append(b)
        else:
            out += bytes([src[i]]) * (b - 0xF0)
            i += 1
    if len(out) != n:
        raise ValueError('run crosses the end of the image')
    return bytes(out), i


def rle_encode(idx):
    """Encode row by row; runs of 2..15 never cross a row, as in the original data."""
    out = bytearray()
    for row in idx:
        px = row.tobytes()
        i, n = 0, len(px)
        while i < n:
            v = px[i]
            r = 1
            while r < 15 and i + r < n and px[i + r] == v:
                r += 1
            if r == 1 and v < 0xF1:
                out.append(v)
            else:
                out += bytes([0xF0 + r, v])
            i += r
    return bytes(out)


def read_page(d3, off):
    """Return (header bytes before the pixel stream, index array h*w)."""
    ln = struct.unpack_from('<I', d3, off)[0]
    rec = d3[off + 4:off + 4 + ln]
    flags = rec[0]
    if not (flags & 1 and flags & 2):
        raise ValueError('unexpected page flags %d at %X' % (flags, off))
    w, h = struct.unpack_from('<HH', rec, 4)
    p = 16 if flags & 4 else 8
    px, used = rle_decode(rec[p:], w * h)
    return rec[:p], np.frombuffer(px, np.uint8).reshape(h, w).copy(), len(rec) - p - used


def write_record(header, idx):
    body = header + rle_encode(idx)
    return struct.pack('<I', len(body)) + body
