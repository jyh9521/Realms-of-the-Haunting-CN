"""Inventory the image resources of DBASE200/DBASE300 for text review.

Usage: python tools/imgscan.py <orig DATA dir> <catalog.json> <out dir>

DBASE100 inventory entries point into DBASE200 (+0x0C, inventory sprite) and
DBASE300 (+0x08, close-up), both as offsets in 8-byte units. Each target starts
with a dword length followed by the resource.

DBASE200 holds 144 inventory sprites in the ICONS.ALL format (byte flags, word width
at +4, word height at +6, data at +8) and 16 flag-0x1E weapon animations
(see layered()). DBASE300 resources are embedded GDV
videos (signature 0x29111994); they are written out as .gdv files and the
frames are rendered with ffmpeg.

The gaps between the GDV records hold plain sprites: the document pages shown
when the player reads an item, referenced from DBASE100 as offset/8.

Writes <out>/index.json, <out>/d300/*.gdv, <out>/d300/*.png (contact sheets),
<out>/pages/*.png, <out>/d200_sheet.png.
"""
import json
import os
import struct
import subprocess
import sys

from PIL import Image, ImageDraw

GDV_SIG = 0x29111994


def inventory(d1):
    hdr = struct.unpack_from('<12I', d1, 8)
    n, t = hdr[2], hdr[3]
    out = []
    for i in range(n):
        o = struct.unpack_from('<I', d1, t + 4 * i)[0]
        closeup, inv, name = struct.unpack_from('<III', d1, o + 8)
        out.append(dict(index=i, rec=o, closeup_type=d1[o + 4], item_type=d1[o + 5],
                        d300=closeup * 8 if closeup else None, d200=inv * 8 if inv else None,
                        name_off=name))
    return out


def scan_d300(d3):
    """Find every (dword length, GDV) record on an 8-byte boundary.

    Records are not contiguous (gaps between them), so search for the signature.
    """
    recs, pos = [], 0
    sig = struct.pack('<I', GDV_SIG)
    while True:
        k = d3.find(sig, pos)
        if k < 0:
            break
        rec = k - 4
        if rec % 8 == 0:
            ln = struct.unpack_from('<I', d3, rec)[0]
            if 0 < ln <= len(d3) - k:
                recs.append((rec, ln))
        pos = k + 4
    end = max(p + 4 + l for p, l in recs) if recs else 0
    return recs, end


def scan_pages(d3, gdv_recs):
    """Walk the gaps between GDV records for plain sprites (document pages)."""
    starts = {p for p, _ in gdv_recs}
    ends = sorted([8] + [p + 4 + l for p, l in gdv_recs])
    pages = []
    for e in ends:
        pos = (e + 7) & ~7
        while pos + 12 <= len(d3) and pos not in starts:
            ln = struct.unpack_from('<I', d3, pos)[0]
            w, h = struct.unpack_from('<HH', d3, pos + 8)
            if not (0 < ln < 0x200000 and d3[pos + 4] in (1, 3, 5, 7) and 0 < w <= 1024 and 0 < h <= 1024):
                break
            pages.append((pos, ln))
            pos = (pos + 4 + ln + 7) & ~7
    return sorted(set(pages))


def rle(src, n):
    out = bytearray()
    i = 0
    while len(out) < n and i < len(src):
        b = src[i]; i += 1
        if b < 0xF1:
            out.append(b)
        else:
            out += bytes([src[i]]) * (b - 0xF0); i += 1
    return bytes(out[:n])


def layered(buf, pal):
    """Flag 0x1E record: first-person weapon animation.

    Header: flags, word width at +4, word height at +6, dword frame count at +8.
    Each frame: dword size (from the frame start), word, word, word top row,
    word row count, then per row (word start x, word length), then the row
    pixels back to back. Frames are returned side by side.
    """
    w, h, cnt = struct.unpack_from('<HHI', buf, 4)
    q = 12
    frames = []
    for _ in range(cnt):
        if q + 12 > len(buf):  # last frame's size field overruns the record
            break
        sz, _a, _b, top, n = struct.unpack_from('<I4H', buf, q)
        px = q + 12 + 4 * n
        out = bytearray(w * h)
        for row in range(n):
            if q + 16 + 4 * row > len(buf):
                break
            s, ln = struct.unpack_from('<HH', buf, q + 12 + 4 * row)
            y = top + row
            if 0 <= y < h and s < w:
                e = min(w, s + ln)
                out[y * w + s:y * w + e] = buf[px:px + e - s]
            px += ln
        img = Image.frombytes('P', (w, h), bytes(out))
        img.putpalette(pal)
        frames.append(img.convert('RGB'))
        q += sz
    sheet = Image.new('RGB', (w * max(1, len(frames)), h))
    for i, f in enumerate(frames):
        sheet.paste(f, (i * w, 0))
    return sheet


def sprite(buf, pal):
    flags = buf[0]
    if flags == 0x1E:
        return layered(buf, pal)
    w, h = struct.unpack_from('<HH', buf, 4)
    p = 8
    if flags & 4:
        p += 8
    if not flags & 2:
        pal = [min(255, c * 4) for c in buf[p:p + 0x300]]
        p += 0x300
    px = rle(buf[p:], w * h) if flags & 1 else buf[p:p + w * h]
    img = Image.frombytes('P', (w, h), px.ljust(w * h, b'\0'))
    img.putpalette(pal)
    return img.convert('RGB')


def scan_d200(d2):
    recs, pos = [], 8
    while pos + 12 <= len(d2):
        ln = struct.unpack_from('<I', d2, pos)[0]
        w, h = struct.unpack_from('<HH', d2, pos + 8)
        if ln == 0 or not (0 < w <= 640 and 0 < h <= 480):
            break
        recs.append((pos, ln))
        pos = (pos + 4 + ln + 7) & ~7
    return recs, pos


def frames(gdv, outpng, n):
    """Render up to 8 evenly spaced frames of one GDV into a contact sheet."""
    tmp = outpng + '.%03d.png'
    step = max(1, n // 8)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', gdv, '-vf',
                    'select=not(mod(n\\,%d))' % step, '-fps_mode', 'vfr', tmp],
                   check=False)
    shots = []
    k = 1
    while os.path.exists(tmp % k):
        shots.append(Image.open(tmp % k).convert('RGB'))
        os.remove(tmp % k)
        k += 1
    if not shots:
        return 0
    w, h = shots[0].size
    sheet = Image.new('RGB', (w * min(4, len(shots)), h * ((len(shots) + 3) // 4)))
    for i, s in enumerate(shots):
        sheet.paste(s, ((i % 4) * w, (i // 4) * h))
    sheet.save(outpng)
    return len(shots)


def main(data, catalog, out):
    d1 = open(os.path.join(data, 'DBASE100.DAT'), 'rb').read()
    d2 = open(os.path.join(data, 'DBASE200.DAT'), 'rb').read()
    d3 = open(os.path.join(data, 'DBASE300.DAT'), 'rb').read()
    names = {}
    for s in json.load(open(catalog, encoding='utf-8'))['strings']:
        if s['id'].startswith('D400:') and '/' not in s['id']:
            names[int(s['id'][5:], 16)] = (s['source'], s.get('target'))
    inv = inventory(d1)
    for e in inv:
        e['name'], e['name_zh'] = names.get(e['name_off'], (None, None))

    os.makedirs(os.path.join(out, 'd300'), exist_ok=True)
    recs3, end3 = scan_d300(d3)
    by300 = {}
    for e in inv:
        if e['d300'] is not None:
            by300.setdefault(e['d300'], []).append(e['index'])
    d300 = []
    for pos, ln in recs3:
        nfr, = struct.unpack_from('<H', d3, pos + 4 + 6)
        w, h = struct.unpack_from('<HH', d3, pos + 4 + 0x14)
        stem = 'd300_%07X' % pos
        gdv = os.path.join(out, 'd300', stem + '.gdv')
        if not os.path.exists(gdv):
            open(gdv, 'wb').write(d3[pos + 4:pos + 4 + ln])
        png = os.path.join(out, 'd300', stem + '.png')
        shots = frames(gdv, png, nfr) if not os.path.exists(png) else -1
        d300.append(dict(offset=pos, length=ln, frames=nfr, width=w, height=h,
                         items=by300.get(pos, []), sheet=os.path.relpath(png, out), shots=shots))

    pal300 = [min(255, c * 4) for c in d3[recs3[0][0] + 4 + 0x18:recs3[0][0] + 4 + 0x18 + 0x300]]
    os.makedirs(os.path.join(out, 'pages'), exist_ok=True)
    pages = []
    for pos, ln in scan_pages(d3, recs3):
        w, h = struct.unpack_from('<HH', d3, pos + 8)
        sprite(d3[pos + 4:pos + 4 + ln], pal300).save(os.path.join(out, 'pages', 'p_%07X.png' % pos))
        ref = struct.pack('<I', pos // 8)
        refs = [i for i in range(len(d1) - 3) if d1[i:i + 4] == ref]
        pages.append(dict(offset=pos, length=ln, flags=d3[pos + 4], width=w, height=h, d100_refs=refs))

    recs2, end2 = scan_d200(d2)
    # Inventory sprites carry no palette; borrow the first close-up's palette as a
    # stand-in so shapes are visible (colours are not authoritative).
    pal = [min(255, c * 4) for c in d3[recs3[0][0] + 4 + 0x18:recs3[0][0] + 4 + 0x18 + 0x300]]
    tiles = []
    for pos, ln in recs2:
        try:
            tiles.append((pos, sprite(d2[pos + 4:pos + 4 + ln], pal)))
        except Exception as ex:  # keep scanning; record the failure
            tiles.append((pos, None))
            print('d200 %X: %s' % (pos, ex))
    cols, cw, ch = 16, 80, 80
    sheet = Image.new('RGB', (cols * cw, ((len(tiles) + cols - 1) // cols) * ch), (40, 40, 60))
    dr = ImageDraw.Draw(sheet)
    for i, (pos, img) in enumerate(tiles):
        x, y = (i % cols) * cw, (i // cols) * ch
        if img:
            if img.width > 2 * img.height:  # weapon animation: save it and show frame 1
                img.save(os.path.join(out, 'd200_anim_%X.png' % pos))
                img = img.crop((0, 0, img.height * 8 // 5, img.height))
            img.thumbnail((cw - 4, ch - 14))
            sheet.paste(img, (x + 2, y + 2))
        dr.text((x + 2, y + ch - 12), '%X' % pos, fill=(255, 255, 0))
    sheet.save(os.path.join(out, 'd200_sheet.png'))

    json.dump(dict(inventory=inv, d300=d300, pages=pages, d300_end=end3, d300_size=len(d3),
                   d200=[dict(offset=p, ok=i is not None) for p, i in tiles],
                   d200_end=end2, d200_size=len(d2)),
              open(os.path.join(out, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('inventory', len(inv), 'd300 gdv', len(recs3), 'end', hex(end3), '/', hex(len(d3)),
          'pages', len(pages), 'd200 sprites', len(recs2), 'end', hex(end2), '/', hex(len(d2)))


if __name__ == '__main__':
    main(*sys.argv[1:4])
