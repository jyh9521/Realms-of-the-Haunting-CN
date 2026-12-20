"""Draw every film subtitle with the code in ROTH.EXE (emulated) and check it.

python tools/subtitle_check.py <ROTH.EXE> <catalog.json>

For each screen size: no character is lost, nothing is written outside the screen or
outside the refreshed area, nothing lies on the picture, and the game's own erase
leaves no pixel behind.
"""
import glob
import json
import os
import struct
import sys

import numpy as np
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_ESP

sys.path.insert(0, os.path.dirname(__file__))
import cjkcodec  # noqa: E402
from emu import SCRATCH, STACK, Emu  # noqa: E402
from verify import display_text  # noqa: E402

VIDEO, GUARD = 0x1100000, 0x4000
FRAME = STACK - 0x4000
# width, height, rows counted double, height of the film
SCREENS = [(320, 200, 0, 140), (320, 400, 1, 280), (640, 400, 0, 280), (640, 480, 0, 280), (640, 480, 0, 400)]


def load(catalog):
    cat = json.load(open(catalog, encoding='utf-8'))
    texts = {s['id']: display_text(s) for s in cat['strings']}
    tracks = [json.load(open(f, encoding='utf-8'))
              for f in sorted(glob.glob(os.path.join(os.path.dirname(catalog), 'added', '*.json')))]
    chars = ''.join(texts.values()) + ''.join(c['target'] for t in tracks for c in t['cues'])
    cmap = cjkcodec.build_map(c for c in set(chars) if ord(c) > 0x7e)
    cues = [(k, v) for k, v in texts.items() if k.startswith('D400:') and '/' in k and v.strip()]
    added = [('%s %.1f' % (t['video'], c['start']), c['target']) for t in tracks for c in t['cues']]
    return cmap, cues, added


class Film(Emu):
    def __init__(self, exe):
        super().__init__(exe)
        self.uc.mem_map(VIDEO - GUARD, 0x60000)

    def u32(self, a, v=None):
        if v is None:
            return struct.unpack('<I', bytes(self.uc.mem_read(a, 4)))[0]
        self.uc.mem_write(a, struct.pack('<I', v))

    def screen(self, w, h, double, film):
        self.w, self.h = w, h
        self.uc.mem_write(VIDEO - GUARD, bytes(w * h + 2 * GUARD))
        for a, v in ((0x85498, w), (0x854A0, h), (0x90A98, VIDEO), (0x91CAC, film)):
            self.u32(a, v)
        self.uc.mem_write(0x90CBD, bytes([255 * double]))

    def pixels(self):
        b = bytes(self.uc.mem_read(VIDEO - GUARD, self.w * self.h + 2 * GUARD))
        assert not any(b[:GUARD]) and not any(b[GUARD + self.w * self.h:]), 'written outside the screen'
        return np.frombuffer(b[GUARD:-GUARD], np.uint8).reshape(self.h, self.w)

    def show(self, text):
        """Run the subtitle part of the film callback; returns (pixels, refreshed area, text laid out)."""
        uc = self.uc
        self.u32(0x7F57C, 0)
        uc.mem_write(SCRATCH, struct.pack('<HHB', len(text) + 6, 0, 5) + text + b'\0')
        uc.mem_write(0x83B4C, b'\x67' * 256)
        self.u32(FRAME - 0xC, SCRATCH + 5)
        uc.mem_write(FRAME - 0x450, bytes(0x400))
        uc.reg_write(UC_X86_REG_EBP, FRAME)
        uc.reg_write(UC_X86_REG_ESP, FRAME - 0x460)
        uc.reg_write(UC_X86_REG_ESI, SCRATCH)
        uc.reg_write(UC_X86_REG_EBX, 5)
        uc.emu_start(0x1FDDE, 0x1FE99, count=5_000_000)
        assert uc.reg_read(UC_X86_REG_ESP) == FRAME - 0x460 and uc.reg_read(UC_X86_REG_ESI) == SCRATCH
        x0, y0, x1, y1 = (self.u32(0x83B3C + 4 * i) for i in range(4))
        areas = [struct.unpack('<4I', bytes(uc.mem_read(0x7F580 + 16 * i, 16))) for i in range(self.u32(0x7F57C))]
        data = bytes(uc.mem_read(self.u32(FRAME - 0x40), self.u32(FRAME - 0x44)))
        return self.pixels(), (x0, y0, x1, y1), areas, data

    def erase(self):
        self.call(0x1FC5C)
        return self.pixels()


def plain(data):
    """Text of a laid-out subtitle without its control codes."""
    out, i, lines = bytearray(), 0, 1
    while i < len(data):
        c = data[i]
        if c == 1:
            i += 1
        elif c == 2:
            i += 2
        elif c == 10:
            lines += 1
        elif c not in (0, 0x20):
            out.append(c)
        i += 1
    return bytes(out), lines


def main():
    exe, catalog = sys.argv[1:3]
    cmap, cues, added = load(catalog)
    e = Film(exe)
    bad = 0
    for w, h, double, film in SCREENS:
        tall = film == 400
        two = widest = lowest = 0
        for key, text in (added if tall else cues + added):
            code = cjkcodec.encode(text, cmap)
            e.screen(w, h, double, film)
            px, (x0, y0, x1, y1), areas, data = e.show(code)
            got, lines = plain(data)
            ys, xs = np.nonzero(px)
            seen = np.zeros_like(px, bool)
            for a, b, c, d in areas:
                seen[b:d + 1, a:c + 1] = True
            faults = []
            if got != code.replace(b' ', b'').replace(b'^^', b''):
                faults.append('text cut')
            if (px != 0)[~seen].any():
                faults.append('pixels outside the refreshed area')
            if ys.min() < (h + film) // 2:
                faults.append('on the picture')
            if e.erase().any():
                faults.append('not erased')
            if faults:
                bad += 1
                print(w, h, film, key, text, faults)
            two += lines > 1
            widest, lowest = max(widest, xs.max() - xs.min() + 1), max(lowest, ys.max())
        print('%dx%d, film %d rows: %d subtitles, %d on two lines, widest %d px, lowest row %d'
              % (w, h, film, len(added if tall else cues + added), two, widest, lowest))
    print('FAIL' if bad else 'PASS')
    return bad


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
