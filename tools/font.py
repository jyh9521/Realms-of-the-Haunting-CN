from le import LE
import struct
FONT = 0x70f12
def load(path='../orig/ROTH.EXE'):
    e = LE(path); e.image(); return e
def header(e):
    return struct.unpack('<3H', e.read(FONT, 6))
def glyph(e, c):
    maxc = header(e)[0]
    o = struct.unpack('<h', e.read(FONT + 6 + c * 2, 2))[0]
    if not o: return None
    g = e.read(FONT + o, 40)
    w0, h0 = g[0], g[1]
    w = (w0 & 0xf) + (1 if w0 & 0x20 else 0)
    hgt = (h0 & 0xf) + 1; y = h0 >> 4
    rows = []; p = 2
    if w > 4:
        for r in range(hgt): rows.append(format(g[p], '08b')[:w]); p += 1
    else:
        half = False
        for r in range(hgt):
            if not half: b = g[p]; p += 1
            half = not half
            rows.append(format(b, '08b')[:w])
            b = (b << 4) & 0xff
    return dict(w0=w0, h0=h0, w=w, h=hgt, y=y, adv=(w0 & 0xf) + 1, rows=rows, size=p)
