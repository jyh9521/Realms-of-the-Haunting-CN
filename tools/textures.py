"""Redraw the lettering on level textures (walls, notices, signs).

python tools/textures.py <folder with original DAS> <textures.json> <font root> <bdf> <out> [filter]

Writes <out>/<file>.DAS.bin (the changed pictures of each archive, one after
another), <out>/das.json (where they go, with checksums) and before/after
sheets <out>/preview/*.png. The archives themselves are not copied.

Old strokes are found pixel by pixel and the surface under them is rebuilt with
page_clean, the same way as on the document pages; every other pixel keeps its
value. New strokes use colours the picture already has.
All coordinates are pixels of the view: x0, y0, x1, y1.
"""
import hashlib
import json
import os
import sys

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import glyphs  # noqa: E402
import page_clean  # noqa: E402
import page_render  # noqa: E402
from das import Das  # noqa: E402

WALL = dict(font='brush', size=(12, 16), lead=1.0, gap=0.3, align='left', ink=1.75)
HEAD = dict(font='print', size=(11, 19), lead=1.12, gap=0, align='center', weight=900, ink=1.6)

# view    how to turn the stored picture into a readable one: flipv, transpose
# join    parts are put side by side; m = the part is mirrored
# find    how old strokes are told from the surface: dark (default), red, green,
#         blue, yellow, ink (fixed colour), both (carved: light and dark)
# base    texture that shows the same surface without lettering
# erase   boxes with original lettering
# keep    boxes inside them that must not be touched (plants, hinges)
# area    the surface the lettering is on; nothing outside it is used as paper
# grain   planks: rebuild along the columns instead of in all directions
# hollow  cut-out sprite, colour 0 stays see-through
# tilt    (cx, cy, w, h, angle): a tilted erase box
# blocks  (first, last, style, box[, angle]); style 'px' is the 12 px bitmap font
# paint   ink (darkens the surface, default), like (colour of the old strokes), light,
#         carved (light stroke with a shadow), lit (like, with a deeper left edge),
#         local (like, taken from the old strokes nearby)
LAYOUT = {
    'DEMO4:2646': dict(k=0.13, close=9, area=(0, 7, 236, 196), erase=[(0, 7, 236, 196)], blocks=[
        (0, 0, dict(WALL, align='justify'), (6, 10, 231, 178)), (1, 1, dict(WALL, align='center'), (6, 178, 231, 196))]),
    'DEMO4:2647+DEMO4:2648': dict(join='..', k=0.13, close=9, area=(0, 6, 249, 241), erase=[(0, 6, 249, 241)],
                                  keep=[(230, 114, 249, 140), (236, 140, 249, 176), (230, 176, 249, 200), (227, 200, 249, 220), (219, 220, 249, 241),
                                        (0, 113, 6, 134), (0, 218, 29, 241), (246, 28, 249, 60), (0, 27, 3, 46)], blocks=[
        (0, 3, WALL, (12, 7, 228, 198)), (4, None, dict(WALL, align='center'), (30, 200, 220, 241))]),
    'DEMO4:2649+DEMO4:2650': dict(join='..', k=0.13, close=9, area=(0, 9, 252, 214), erase=[(2, 9, 249, 214)], keep=[(0, 50, 8, 80), (238, 161, 252, 176), (0, 196, 14, 214), (232, 196, 252, 214)], blocks=[
        (0, 0, dict(WALL, align='justify'), (10, 11, 233, 192)), (1, 1, dict(WALL, align='center'), (14, 194, 230, 211))]),
    'DEMO1:139': dict(k=0.13, close=13, erase=[(45, 25, 216, 50), (1, 50, 255, 202), (56, 205, 194, 233)], blocks=[
        (0, 0, dict(font='brush', size=(20, 25), lead=1, gap=0, align='center', ink=1.1), (45, 24, 216, 50)),
        (1, 3, dict(font='brush', size=(14, 19), lead=1.12, gap=0.35, align='left', ink=1.1), (14, 56, 244, 202)),
        (4, 4, dict(font='brush', size=(18, 22), lead=1, gap=0, align='center', ink=1.1), (56, 207, 194, 232))]),
    'DEMO4:2165': dict(k=0.17, erase=[(86, 4, 160, 16), (12, 19, 250, 32), (93, 34, 147, 46), (62, 49, 184, 62), (62, 66, 187, 81)], blocks=[
        (0, None, dict(font='print', size=(11, 14), lead=1.08, gap=0, align='center', weight=800, ink=1.1), (12, 4, 244, 81))]),
    'DEMO:313+DEMO4:313': dict(same=True, k=0.13, area=(8, 37, 250, 81), erase=[(92, 37, 148, 45), (40, 45, 212, 54), (98, 53, 138, 62), (76, 62, 164, 72), (76, 72, 165, 81)], blocks=[
        (0, None, 'px', (24, 37, 232, 81))]),
    'DEMO4:2805+DEMO4:2806': dict(join='.m', base=['DEMO4:2797'] * 2, find='green', erase=[(30, 100, 226, 160)], paint='lit',
                                  blocks=[(0, 0, dict(font='brush', size=(26, 28), lead=1, gap=0, align='center', ink=1.3), (30, 104, 226, 134)),
                                          (1, 1, dict(font='brush', size=(26, 28), lead=1, gap=0, align='center', ink=1.3), (30, 132, 226, 162))]),
    'DEMO4:2359': dict(find='red', erase=[(0, 0, 190, 176)], paint='like', drip=1, blocks=[
        (0, None, dict(font='brush', size=(34, 40), lead=0.92, gap=0, align='center', ink=1.4), (4, 4, 186, 122))]),
    'DEMO4:2360': dict(find='green', erase=[(0, 0, 189, 124)], paint='like', drip=2, blocks=[
        (0, None, dict(font='brush', size=(28, 34), lead=0.95, gap=0, align='center', ink=1.4), (3, 4, 186, 104))]),
    'DEMO4:2426': dict(k=0.2, close=9, grain='wood', erase=[(26, 20, 104, 149), (5, 22, 26, 149)], keep=[(0, 14, 25, 22), (0, 46, 24, 52), (0, 107, 24, 113), (0, 130, 24, 135)], blocks=[
        (0, None, dict(font='brush', size=(12, 13), lead=1.15, gap=0, align='left', ink=1.8), (25, 22, 104, 147))]),
    'DEMO1:616': dict(view='flipv', find='blue', penalty=0, erase=[(0, 106, 128, 126)], paint='local', blocks=[
        (0, None, 'px', (2, 103, 126, 127))]),
    'DEMO1:631': dict(find='field', erase=[(14, 11, 32, 21)], paint='light', blocks=[(0, 0, 'px', (14, 10, 32, 21))]),
    'DEMO1:632': dict(find='field', erase=[(14, 11, 32, 21)], paint='light', blocks=[(0, 0, 'px', (14, 10, 32, 21))]),
    'DEMO1:633': dict(find='field', erase=[(14, 11, 32, 21)], paint='light', blocks=[(0, 0, 'px', (14, 10, 32, 21))]),
    'DEMO1:698': dict(view='transpose', k=0.1, erase=[(42, 85, 94, 96)], blocks=[
        (0, 0, dict(font='print', size=(13, 13), lead=1, gap=0, align='center', weight=900, ink=1.1), (38, 82, 98, 98))]),
    'DEMO4:2270': dict(find='both', k=0.07, close=9, area=(39, 168, 88, 193), erase=[(39, 171, 88, 191)], paint='carved', blocks=[
        (0, 0, 'px', (36, 174, 92, 188))]),
    'DEMO4:2395': dict(k=0.12, close=7, grain=True, erase=[(1, 10, 30, 17)], blocks=[(0, 0, 'px', (1, 8, 30, 20))]),
    'DEMO4:2424': dict(k=0.12, close=7, grain=True, tilt=[(101, 44, 25, 9, 20)], hollow=True, erase=[(11, 45, 38, 54), (122, 27, 149, 34), (20, 120, 51, 127), (166, 120, 194, 127),
                                              (198, 90, 254, 104)], blocks=[
        (0, 0, 'px', (11, 43, 38, 56)), (0, 0, 'px', (122, 25, 149, 37)), (0, 0, 'px', (20, 118, 51, 130)), (0, 0, 'px', (166, 118, 194, 130)),
        (0, 0, dict(font='print', size=(12, 12), lead=1, gap=0, align='center', weight=700, ink=1.4), (87, 38, 117, 51), 20),
        (0, 0, dict(font='print', size=(21, 21), lead=1, gap=0, align='center', weight=700, ink=1.1), (198, 85, 254, 109))]),
    'DEMO4:4252': dict(find='yellow', hollow=True, erase=[(20, 8, 92, 28), (100, 24, 150, 62)], paint=(124, 126, 0), blocks=[
        (0, 0, dict(font='brush', size=(24, 24), lead=1, gap=0, align='center', ink=1.3), (24, 4, 88, 32)),
        (1, 1, dict(font='brush', size=(24, 24), lead=1, gap=0, align='center', ink=1.3), (106, 28, 146, 56), -36)]),
    'DEMO4:4300': dict(close=9, smooth=2.5, area=(0, 0, 117, 36), erase=[(3, 15, 117, 36)], blocks=[(0, None, HEAD, (8, 8, 112, 35))]),
    'DEMO4:4301': dict(close=9, smooth=2.5, erase=[(0, 15, 119, 35)], blocks=[(0, None, HEAD, (8, 7, 112, 34))]),
    'DEMO4:4302': dict(close=9, smooth=2.5, erase=[(12, 19, 96, 39)], blocks=[(0, None, HEAD, (8, 15, 100, 41))]),
    'DEMO4:4303': dict(close=9, smooth=2.5, erase=[(17, 6, 108, 32)], blocks=[(0, None, HEAD, (17, 6, 108, 34))]),
    'DEMO4:4304': dict(close=9, smooth=2.5, erase=[(6, 10, 116, 29)], blocks=[(0, None, HEAD, (6, 8, 112, 35))]),
    'DEMO4:4305': dict(close=9, smooth=2.5, erase=[(7, 10, 110, 37)], blocks=[(0, None, HEAD, (10, 9, 108, 35))]),
    'DEMO:521': dict(close=9, erase=[(37, 20, 81, 34), (21, 60, 45, 81)], blocks=[(0, 0, 'px', (33, 22, 81, 34)), (1, 2, 'px', (21, 59, 46, 83))]),
    'DEMO:191': dict(close=9, k=0.13, erase=[(27, 42, 70, 56), (12, 85, 35, 107)], blocks=[(0, 0, 'px', (22, 45, 70, 57)), (1, 2, 'px', (11, 84, 37, 108))]),
    'DEMO:538': dict(close=13, erase=[(192, 37, 229, 52)], blocks=[
        (0, 0, dict(font='print', size=(15, 15), lead=1, gap=0, align='center', weight=700, ink=1.2), (190, 36, 228, 54))]),
}


def load_bdf(path):
    table, ascent = glyphs.parse_bdf(path)
    table[0x3000] = table[32]
    table[0x2013] = table[ord('-')]
    return lambda c: np.array(glyphs.bdf_cell(table[ord(c)], ascent), np.float32)


def view(a, how):
    return a[::-1] if how == 'flipv' else a.T if how == 'transpose' else a


def old_strokes(cfg, rgb):
    """Pixels of the original lettering inside the erase boxes."""
    find = cfg.get('find', 'dark')
    inside = np.zeros(rgb.shape[:2], bool)
    for x0, y0, x1, y1 in cfg['erase']:
        inside[y0:y1, x0:x1] = True
    boxes = list(cfg['erase'])
    for cx, cy, w, h, a in cfg.get('tilt', []):
        quad = cv2.boxPoints(((cx, cy), (w, h), -a))
        part = np.zeros(inside.shape, np.uint8)
        cv2.fillPoly(part, [np.round(quad).astype(np.int32)], 1)
        inside |= part > 0
        x0, y0, x1, y1 = cv2.boundingRect(np.argwhere(part)[:, ::-1].astype(np.int32))
        boxes.append((x0, y0, x0 + x1, y0 + y1))
    for x0, y0, x1, y1 in cfg.get('keep', []):
        inside[y0:y1, x0:x1] = False
    if find in ('dark', 'both'):
        opt = dict(k=cfg.get('k', 0.16), edge=None, close=cfg.get('close', 11), grow=cfg.get('grow', 1))
        m = page_clean.stroke_mask(rgb, boxes, **opt) & inside
        if find == 'both':
            m |= page_clean.stroke_mask((255 - rgb).astype(np.uint8), boxes, **opt) & inside
        return m, m
    r, g, b = [rgb[..., i].astype(int) for i in range(3)]
    if find == 'field':  # flat sign with khaki letters
        m = inside & (g > 0.6 * r) & (r > g) & (b < 0.8 * r)
        return m, m
    core = {'red': (r > 95) & (r > 2 * g) & (r > 2 * b),
            'green': (g > 95) & (g > 1.5 * r) & (g > 1.25 * b) | (g > 150) & (b < 110) | (g > 72) & (g > 2 * r) & (g > 1.5 * b),
            'blue': (b > r + 14) & (b > 75),
            'yellow': (g > 60) & (b < 0.62 * g) & (g > 0.66 * r) & (r + g > 150)}[find] & inside
    m = cv2.dilate(core.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & inside
    return core, m


def along_grain(idx, mask, lum, seed=5, metal=None):
    """Fill strokes on planks with clean pixels of the same column, nearest first."""
    rng = np.random.default_rng(seed)
    out = idx.copy()
    for x in np.unique(np.nonzero(mask)[1]):
        ok = np.nonzero(~mask[:, x] & (lum[:, x] > 12) & (~metal[:, x] if metal is not None else True))[0]
        for y in np.nonzero(mask[:, x])[0]:
            near = ok[np.argsort(np.abs(ok - y))[:5]]
            out[y, x] = idx[near[rng.integers(len(near))], x]
    return out


def put_px(cov, cell, lines, box):
    """12 px bitmap glyphs, centred in the box without any scaling."""
    x0, y0, x1, y1 = box
    n = len(lines)
    pitch = min(14, (y1 - y0) // n)
    y = y0 + max(0, (y1 - y0 - pitch * n) // 2)
    for s in lines:
        w = sum(6 if c.isascii() or c in '–·' else 12 for c in s)
        x = x0 + (x1 - x0 - w + 1) // 2
        for c in s:
            a = cell(c)
            for r, q in zip(*np.nonzero(a)):
                cov[y + r - 1, x + q] = 1
            x += 6 if c.isascii() or c in '–·' else 12
        y += pitch
        assert w <= x1 - x0 + 2, (s, w, x1 - x0)


def put(cov, root, cell, lines, style, box, angle=0):
    if style == 'px':
        put_px(cov, cell, lines, box)
        return 12
    face, (gl, y, ymax) = page_render.fit(lines, style, [box], root)
    if style['align'] == 'center':
        dy = max(0, (ymax - y) / 2)
        gl = [(c, x, b + dy) for c, x, b in gl]
    c = page_render.coverage(cov.shape, [(face, gl)])
    if angle:
        m = cv2.getRotationMatrix2D(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), angle, 1)
        c = cv2.warpAffine(c, m, (cov.shape[1], cov.shape[0]), flags=cv2.INTER_CUBIC)
    np.maximum(cov, np.clip(c * style['ink'], 0, 1), out=cov)
    return face.size


def drips(cov, seed):
    """Paint running down from the lower ends of the strokes."""
    rng = np.random.default_rng(seed)
    h, w = cov.shape
    on = cov > 0.6
    ends = [(y, x) for y, x in zip(*np.nonzero(on)) if y + 3 < h and not on[y + 1:y + 4, x].any()]
    for y, x in ends:
        if rng.random() < 0.16:
            n = int(rng.integers(3, 13))
            cov[y:y + n, x] = np.maximum(cov[y:y + n, x], np.linspace(0.95, 0.45, n)[:max(0, h - y)])


def render(key, cfg, das, lines, root, cell):
    parts = [p.split(':') for p in key.split('+')]
    use = parts[:1] if cfg.get('same') else parts
    join = cfg.get('join', '.')
    pics = [das[f].picture(int(i)) for f, i in use]
    pal = das[use[0][0]].pal
    flip = [a[:, ::-1] if m == 'm' else a for a, m in zip(pics, join)]
    idx = np.ascontiguousarray(view(np.hstack(flip), cfg.get('view')))
    rgb = np.ascontiguousarray(pal[idx])
    core, mask = old_strokes(cfg, rgb)
    if 'base' in cfg:
        base = [das[b.split(':')[0]].picture(int(b.split(':')[1])) for b in cfg['base']]
        base = np.hstack([a[:, ::-1] if m == 'm' else a for a, m in zip(base, join)])
        mask = (base != idx)
        clean = base.copy()
        tone = pal[base].astype(np.float32)
    elif cfg.get('find') == 'field':
        clean = idx.copy()
        x0, y0, x1, y1 = cfg['erase'][0]        # inside the rim the sign is one flat colour
        flat = idx[y0 + 3:y1 - 3, x0 + 2:x1 - 2]
        mask[y0 + 3:y1 - 3, x0 + 2:x1 - 2] |= flat != np.bincount(flat[~mask[y0 + 3:y1 - 3, x0 + 2:x1 - 2]]).argmax()
        ok = np.argwhere(~mask)
        x0, y0, x1, y1 = cfg['erase'][0]
        ok = ok[(ok[:, 0] >= y0) & (ok[:, 0] < y1) & (ok[:, 1] >= x0) & (ok[:, 1] < x1)]
        field = ok[(ok[:, 1] > x0) & (ok[:, 1] < x1 - 1)]
        tint = rgb[field[:, 0], field[:, 1]].astype(int)
        core_rows = (field[:, 0] >= y0 + 3) & (field[:, 0] < y1 - 3) & (field[:, 1] >= x0 + 4) & (field[:, 1] < x1 - 4)
        field = field[np.abs(tint - np.median(tint[core_rows], 0)).max(1) < 20]
        for y, x in np.argwhere(mask):      # letters touch the rim: each takes its own colour back
            src = field if x0 < x < x1 - 1 else ok[ok[:, 1] == x]
            src = src if len(src) else ok
            clean[y, x] = idx[tuple(src[((src - (y, x)) ** 2 @ (3, 1)).argmin()])]
        tone = pal[clean].astype(np.float32)
    elif cfg.get('grain'):
        c = rgb.astype(np.float32)  # grey hinges are not wood
        clean = along_grain(idx, mask, rgb.mean(2), metal=c.max(2) - c.min(2) < 0.42 * c.max(2) if cfg['grain'] == 'wood' else None)
        tone = cv2.GaussianBlur(pal[clean].astype(np.float32), (0, 0), 1.5)
    else:
        x0, y0, x1, y1 = cfg.get('area', (0, 0, idx.shape[1], idx.shape[0]))
        a = slice(y0, y1), slice(x0, x1)
        assert not mask.sum() - mask[a].sum()
        part = np.ascontiguousarray
        tone, clean = rgb.astype(np.float32), idx.copy()
        src = idx
        if cfg.get('hollow'):  # the see-through part is not a dark surface
            solid = idx != 0
            tone[~solid] = page_clean._norm_blur(tone, solid, 4, 4)[~solid]
            near = np.unique(idx[solid])
            src = idx.copy()
            src[~solid] = near[((tone[~solid][:, None] - pal[near][None].astype(np.float32)) ** 2).sum(2).argmin(1)]
        tone[a] = page_clean.paper_tone(part(tone[a]), part(mask[a]), 0, cfg.get('smooth', 1))
        clean[a] = page_clean.rebuild(part(src[a]), pal, part(mask[a]), smooth=cfg.get('smooth', 1),
                                      penalty=cfg.get('penalty', 12000), tone=part(tone[a]))
    if cfg.get('hollow'):  # cut-out sprite: colour 0 is see-through
        mask, core = mask & (idx != 0), core & (idx != 0)
        clean[idx == 0] = 0
    cov = np.zeros(idx.shape, np.float32)
    sizes = []
    for first, last, style, box, *angle in cfg['blocks']:
        part = lines[first:] if last is None else lines[first:last + 1]
        sizes.append(put(cov, root, cell, part, style, box, *angle))
    if cfg.get('hollow'):
        cov[idx == 0] = 0
    if 'drip' in cfg:
        drips(cov, cfg['drip'])
    paper = pal[clean].astype(np.float32)
    c = cov[..., None]
    how = cfg.get('paint', 'ink')
    if how == 'ink':
        t = np.maximum(tone.mean(2), 1)
        r = min(0.42, float(np.percentile(rgb.mean(2)[core] / t[core], 10)))
        want = paper * (1 - c) + np.minimum(tone, np.maximum(paper, tone)) * r * c
    elif isinstance(how, tuple):
        want = paper * (1 - c) + np.float32(how) * c
    elif how == 'light':  # brighter than the original, which a dense character needs
        want = paper * (1 - c) + np.float32([196, 184, 150]) * c
    elif how == 'lit':  # bright strokes with a deeper left edge, as in the original
        old = rgb[core].astype(np.float32)
        red = old[:, 0]
        body, edge = (np.median(old[q], 0) for q in (red >= np.percentile(red, 60), red <= np.percentile(red, 35)))
        left = cov - np.pad(cov, ((0, 0), (1, 0)))[:, :-1] > 0.3
        want = paper * (1 - c) + np.where(left[..., None], edge, body) * c
    elif how == 'local':  # the old lettering changes colour along the line
        keep = core & (rgb.sum(2) >= np.percentile(rgb[core].astype(int).sum(1), 45))
        want = paper * (1 - c) + page_clean._norm_blur(rgb.astype(np.float32), keep, 9, 9) * c
    elif how == 'like':
        old = rgb[core].astype(np.float32)
        lum = old.sum(1)
        ink = np.median(old[lum >= np.percentile(lum, 45)], 0)
        want = paper * (1 - c) + ink * c
    else:
        sh = np.zeros_like(cov)
        sh[1:, 1:] = cov[:-1, :-1]
        sh = np.clip(sh - cov, 0, 1)[..., None]
        want = (paper * (1 - sh) + tone * 0.5 * sh) * (1 - c) + np.minimum(tone * 1.38, 255) * c
        cov = np.maximum(cov, sh[..., 0])
    used = np.unique(idx)
    if cfg.get('hollow'):
        used = used[used != 0]
    out = clean.copy()
    sel = cov > 0.12
    d = ((want[sel][:, None] - pal[used][None].astype(np.float32)) ** 2).sum(2)
    out[sel] = used[d.argmin(1)]
    stats = dict(erased=int(mask.sum()), drawn=int(sel.sum()), untouched=float(((out == idx) | mask | sel).mean()), sizes=sizes)
    assert stats['untouched'] == 1.0
    back = np.ascontiguousarray(view(out, cfg.get('view')))
    res, x = [], 0
    for a, m in zip(pics, join):
        b = back[:, x:x + a.shape[1]]
        res.append(b[:, ::-1] if m == 'm' else b)
        x += a.shape[1]
    if cfg.get('same'):
        res = res * len(parts)
    return list(zip([(f, int(i)) for f, i in parts], res)), pal[idx], pal[clean], pal[out], stats


def main():
    src, table, root, bdf, dst = sys.argv[1:6]
    only = sys.argv[6:]
    os.makedirs(os.path.join(dst, 'preview'), exist_ok=True)
    tr = {u['id'][4:]: u for u in json.load(open(table, encoding='utf-8'))['textures']}
    assert set(tr) == set(LAYOUT), set(tr) ^ set(LAYOUT)
    das = {f: Das(os.path.join(src, f + '.DAS')) for f in sorted({p.split(':')[0] for k in LAYOUT for p in k.split('+')})}
    cell = load_bdf(bdf)
    done = {}
    for key, cfg in LAYOUT.items():
        if only and not any(o in key for o in only):
            continue
        got = hashlib.sha256(b''.join(das[f].picture(int(i)).tobytes() for f, i in (p.split(':') for p in key.split('+')))).hexdigest()
        assert got == tr[key]['image_sha256'], key
        parts, a, b, c, st = render(key, cfg, das, tr[key]['target'].split('\n'), root, cell)
        for p, idx in parts:
            done[p] = idx
        sheet = np.hstack([a, np.zeros((a.shape[0], 4, 3), np.uint8), b, np.zeros((a.shape[0], 4, 3), np.uint8), c])
        Image.fromarray(sheet).resize((sheet.shape[1] * 2, sheet.shape[0] * 2), Image.NEAREST).save(
            os.path.join(dst, 'preview', key.replace(':', '-') + '.png'))
        print(key, st['sizes'], 'erased', st['erased'], 'drawn', st['drawn'])
    if only:
        return
    plan = []
    for f, d in das.items():
        new, blob, ranges = bytearray(d.data), b'', []
        for (g, i), idx in sorted(done.items()):
            if g == f:
                off, w, h = d.span(i)
                raw = d.picture_bytes(idx)
                assert len(raw) == w * h
                new[off:off + len(raw)] = raw
                ranges.append([off, len(raw)])
                blob += raw
        sha = lambda x: hashlib.sha256(bytes(x)).hexdigest()
        open(os.path.join(dst, f + '.DAS.bin'), 'wb').write(blob)
        plan.append(dict(name=f + '.DAS', size=len(new), sha256=sha(d.data), new_sha256=sha(new), patch_sha256=sha(blob), ranges=ranges))
        print(f, len(ranges), 'pictures', len(blob), 'bytes')
    json.dump(plan, open(os.path.join(dst, 'das.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
