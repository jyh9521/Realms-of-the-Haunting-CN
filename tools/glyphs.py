"""Glyph table generation for the CJK object of the patched ROTH.EXE.

Each glyph: 12 rows, each a little-endian 16-bit word, bit 15 = leftmost pixel.
Sources: a BDF pixel font (release builds) or a TrueType font through
FreeType (local experiments only).
"""
import struct

ROWS = 12
COLS = 12


def parse_bdf(path):
    """Return {codepoint: (bbx_w, bbx_h, xoff, yoff, rows[list of int, msb-left], dwidth)} and font ascent."""
    glyphs = {}
    ascent = None
    with open(path, encoding='utf-8', errors='replace') as f:
        lines = f.read().splitlines()
    i = 0
    while i < len(lines):
        l = lines[i]
        if l.startswith('FONT_ASCENT'):
            ascent = int(l.split()[1])
        if l.startswith('STARTCHAR'):
            enc = bbx = dw = None
            i += 1
            while not lines[i].startswith('BITMAP'):
                p = lines[i].split()
                if p[0] == 'ENCODING':
                    enc = int(p[1])
                elif p[0] == 'BBX':
                    bbx = tuple(int(x) for x in p[1:5])
                elif p[0] == 'DWIDTH':
                    dw = int(p[1])
                i += 1
            i += 1
            rows = []
            while lines[i] != 'ENDCHAR':
                rows.append(lines[i])
                i += 1
            w, h, xo, yo = bbx
            nbits = len(rows[0]) * 4 if rows else 0
            ints = [int(r, 16) >> (nbits - w) if nbits >= w else int(r, 16) for r in rows]
            glyphs[enc] = (w, h, xo, yo, ints, dw)
        i += 1
    return glyphs, ascent


def bdf_cell(g, ascent, top_trim=0):
    """Render a BDF glyph into a ROWS x COLS boolean cell with the font baseline."""
    w, h, xo, yo, rows, dw = g
    cell = [[False] * COLS for _ in range(ROWS)]
    # BDF: rows top-down; glyph top is at baseline - (yo + h); baseline at y = ascent
    top = ascent - (yo + h) - top_trim
    for r, bits in enumerate(rows):
        y = top + r
        for c in range(w):
            if bits >> (w - 1 - c) & 1:
                x = xo + c
                if 0 <= y < ROWS and 0 <= x < COLS:
                    cell[y][x] = True
    return cell


def ttf_cell(font, ch):
    from PIL import Image, ImageDraw
    img = Image.new('1', (COLS, ROWS + 4), 0)
    ImageDraw.Draw(img).text((0, 0), ch, font=font, fill=1)
    return [[bool(img.getpixel((x, y))) for x in range(COLS)] for y in range(ROWS)]


def pack(cell):
    # The renderer starts one row below the text position, and the font keeps its
    # top row empty. Dropping that row puts the strokes on rows 1..11, where the
    # Latin letters are; one row lower they stick out of the game's name plates.
    assert not any(cell[0]), 'glyph uses the top row'
    cell = cell[1:] + [[False] * COLS]
    out = bytearray()
    for r in range(ROWS):
        v = 0
        for c in range(COLS):
            if cell[r][c]:
                v |= 0x8000 >> c
        out += struct.pack('<H', v)
    return bytes(out)


def blob(cmap, cell_of):
    n = max(cmap.values()) + 1 if cmap else 0
    data = bytearray(n * ROWS * 2)
    for ch, idx in cmap.items():
        data[idx * ROWS * 2:(idx + 1) * ROWS * 2] = pack(cell_of(ch))
    return bytes(data)
