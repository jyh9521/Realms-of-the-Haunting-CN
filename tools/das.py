"""Read the texture archives (ROTH/M/*.DAS).

Header: 'DASP', u16 version, u16 size of the entry table, u32 offset of the
entry table, u32 offset of the palette (768 bytes, 6 bits per channel),
u32, u32 offset of the name table.
Entry: u32 offset, u16 size in words, u16 flags. The entry number is the
texture number used by the maps.
Plain picture: u16 flags, u16 height, u16 width as drawn on a wall, then one
byte per pixel, column by column. Nothing is compressed, so a picture can be
replaced in place.
"""
import struct

import numpy as np


class Das:
    def __init__(self, path):
        self.data = open(path, 'rb').read()
        d = self.data
        assert d[:4] == b'DASP'
        size, = struct.unpack_from('<H', d, 6)
        table, pal = struct.unpack_from('<II', d, 8)
        self.entries = {}
        for i in range(size // 8):
            off, words, flags = struct.unpack_from('<IHH', d, table + 8 * i)
            if off and words:
                self.entries[i] = off, words * 2, flags
        self.pal = None
        if pal:
            p = np.frombuffer(d, np.uint8, 768, pal).reshape(256, 3)
            self.pal = (p << 2) | (p >> 4)
        names, = struct.unpack_from('<I', d, 20)
        a, b = struct.unpack_from('<HH', d, names)
        self.names, p = {}, names + 4
        for _ in range(a + b):
            n, i = struct.unpack_from('<HH', d, p)
            self.names[i] = [s.decode('latin1') for s in d[p + 4:p + n].split(b'\0')[:2]]
            p += n

    def span(self, i):
        """File position and length of the pixels of a plain picture."""
        off, size, _ = self.entries[i]
        flags, w, h = struct.unpack_from('<HHH', self.data, off)
        assert not flags & 0x100 and w * h and w * h + 6 <= size + 2, 'not a plain picture'
        return off + 6, w, h

    def picture(self, i):
        """Palette indices, upright as seen on a wall (rows, columns)."""
        off, w, h = self.span(i)
        return np.frombuffer(self.data, np.uint8, w * h, off).reshape(h, w).T.copy()

    def picture_bytes(self, idx):
        return np.asarray(idx, np.uint8).T.tobytes()
