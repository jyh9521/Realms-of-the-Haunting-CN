"""Redraw the lettering that is part of the picture in the films.

python tools/film_text.py <folder with original GDV> <films.json> <font root> <out> [names]

<out>/*.GDV are the finished films, <out>/patch holds what the package carries:
the changed parts of each film and patch.json, which says where they belong.
The rest of a film comes from the player's own file.

Only the frames that carry lettering are encoded again; sound and all other
frames are copied. Pixels without old or new strokes keep their value.
Films are shown with pixels twice as wide as high, so text is drawn on a
640-wide canvas and narrowed to 320.
"""
import hashlib
import json
import os
import struct
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import film_overlay  # noqa: E402
import film_roll  # noqa: E402
import film_signs  # noqa: E402
import gdv  # noqa: E402
from film_base import BRUSH, H, SERIF, W, Canvas, Film, quantize, rgb_of, tile_background  # noqa: E402

# ---- chapter titles: red lettering lit by moving clouds, zooming away at the end ----
ZOOM_AT, ZOOM_STEP, CENTRE = 52.2, 0.0235, (159.5, 139.5)
MASTER = 42


def chapter_canvas(target, root):
    c = Canvas(root)
    if '\n' not in target:
        c.text(target, 2 * 160, 144, 70, BRUSH, spacing=24)
        return c
    title, sub = target.split('\n')
    c.text(title, 2 * 160, 146, 70, BRUSH, spacing=14, maxw=560)
    c.text(sub, 2 * 160, 184, 35, BRUSH, spacing=2, maxw=560)
    return c


def zoom(k):
    return max(0.05, min(1.0, 1 - ZOOM_STEP * (k - ZOOM_AT)))


def chapter(film, target, root):
    frames = film.frames
    pal = frames[0][1]
    used = np.unique(np.concatenate([np.unique(x[2]) for x in frames]))
    canvas = chapter_canvas(target, root)
    master = rgb_of(pal, frames[MASTER][2])[..., 0]
    old = np.clip(master / 60, 0, 1) * (master > 40)
    for k, (f, _, idx) in enumerate(frames):
        rgb = rgb_of(pal, idx)
        s = zoom(k)
        m = np.float32([[s, 0, CENTRE[0] * (1 - s)], [0, s, CENTRE[1] * (1 - s)]])
        om = cv2.warpAffine(old, m, (W, H), flags=cv2.INTER_AREA)
        core = (om > 0.9).astype(np.float32)
        # light on the lettering, carried on to where the new strokes are
        light = np.zeros_like(rgb)
        weight = np.zeros((H, W), np.float32)
        for sigma, share in ((4, 1.0), (10, 0.05), (30, 0.002), (80, 0.0001)):
            b = cv2.GaussianBlur(core, (0, 0), sigma * max(s, 0.3)) * share
            light += cv2.GaussianBlur(rgb * core[..., None], (0, 0), sigma * max(s, 0.3)) * share
            weight += b
        light *= 1.12 / np.maximum(weight, 1e-7)[..., None]
        out = tile_background(idx, 90, 186)
        cov = canvas.at(s, *CENTRE)
        want = rgb_of(pal, out) * (1 - cov[..., None]) + light * cov[..., None]
        ys, xs, v = quantize(want, (cov > 0.06) & (light[..., 0] > 14), pal, used, 14)
        out[ys, xs] = v
        film.put(k, out)


# ---- INTRO: white lettering dissolving into the sky ----
WHITE = 232.0


def strength(rgb, cov):
    """How much of the lettering `cov` is still in the picture (0..1)."""
    v = rgb.mean(2)
    hp = lambda a: a - cv2.GaussianBlur(a, (0, 0), 3)
    a, b = hp(v), hp(cov)
    return float(np.clip((a * b).sum() / max((b * b).sum(), 1e-6) / WHITE, 0, 1)), \
        float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-6))


def relabel(idx, pal, used, half, old, new, black, rows, full=False):
    """Take `old` out of a dissolving frame and put `new` in with the same strength."""
    rgb = rgb_of(pal, idx)
    if half:
        old, new, rows = old[::2], new[::2], (rows[0] // 2, rows[1] // 2)
    if black:
        out = tile_background(idx, *rows)
        # fading in: the brightest lettering pixels give the current level
        level = float(np.percentile(rgb.mean(2)[old > 0.9], 80)) if (old > 0.9).any() else 0
        base, a = rgb_of(pal, out), level / WHITE
        want = base * (1 - new[..., None]) + level * new[..., None]
        sel = new > 0.05
    else:
        v = rgb.mean(2)[rows[0]:rows[1]]
        contrast = max(WHITE - float(v[old[rows[0]:rows[1]] < 0.05].mean()), 30)
        a = 1.0 if full else min(1.0, strength(rgb, old)[0] * WHITE / contrast)
        # the sky is soft: under the old strokes it follows from the pixels around them
        near = cv2.dilate((old > 0.03).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32)
        clean = 1 - near
        acc, weight = np.zeros_like(rgb), np.zeros(old.shape, np.float32)
        for sigma, share in ((1.5, 1.0), (4, 0.02), (12, 0.0001)):
            acc += cv2.GaussianBlur(rgb * clean[..., None], (0, 0), sigma) * share
            weight += cv2.GaussianBlur(clean, (0, 0), sigma) * share
        sky = np.where(near[..., None] > 0, acc / np.maximum(weight, 1e-9)[..., None], rgb)
        k = (new * a)[..., None]
        want = sky + np.clip(WHITE - sky, 0, None) * np.minimum(k * 1.1, 1)
        out = idx.copy()
        if full:        # even fade to white: take the pixels from 48 rows further up
            far = np.roll(idx, 48, 0)
            out[near > 0] = far[near > 0]
            sky, near = rgb_of(pal, out), near * 0
            want = sky + np.clip(WHITE - sky, 0, None) * np.minimum(k * 1.1, 1)
        sel = ((near > 0) | (new > 0.04)) & (a > 0.015)
    ys, xs, v = quantize(np.clip(want, 0, 255), sel, pal, used, 12)
    out[ys, xs] = v
    return out, a


def intro(film, quote, credit, root):
    frames = film.frames[:340]      # a full picture (method 1 palette + clear) follows at 339
    lines = quote.split('\n')
    q = Canvas(root)
    for i, (s, x, y, an) in enumerate(((lines[0], 88, 106, 'l'), (lines[1], 101, 138, 'l'),
                                      (lines[2], 88, 178, 'l'), (lines[3], 552, 206, 'r'))):
        q.text(s, x, y, 26, SERIF, 560, an)
    qn = q.at()
    full = lambda i: rgb_of(frames[i][1], frames[i][2]).mean(2)
    qo = np.clip((full(60) - 14) / (WHITE - 14), 0, 1) * (full(60) > 24)
    c = Canvas(root)
    c.text(credit, 2 * 157.5, 158, 28, SERIF, 560)
    REF = 292
    ref = np.clip((full(REF) - 14) / (WHITE - 14), 0, 1) * (full(REF) > 24)
    width = lambda k: 241 - 2.64 * (k - REF)
    for k, (f, pal, idx) in enumerate(frames):
        if k >= 339:
            break
        half = idx.shape[0] != H
        used = np.unique(idx)
        if k < 60:
            used = np.unique(np.concatenate([used, np.unique(frames[8][2]), np.unique(frames[60][2])]))
        out, a = idx, 0
        if k < 140:
            out, a = relabel(idx, pal, used, half, qo, qn, k < 113, (78, 206))
        elif k >= 268:
            s0 = width(k) / 241
            best = None
            rgb = rgb_of(pal, idx)
            for s in (s0,) if k < 271 or k > 318 else np.linspace(s0 - 0.02, s0 + 0.02, 9):
                for cy in (139.0,):
                    m = np.float32([[s, 0, 157.5 * (1 - s)], [0, s, cy * (1 - s)]])
                    o = cv2.warpAffine(ref, m, (W, H), flags=cv2.INTER_LINEAR)
                    r = strength(rgb, o[::2] if half else o)[1]
                    if best is None or r > best[0]:
                        best = (r, s, cy, o)
            r, s, cy, o = best
            if r > 0.15 or k > 318:
                black = 290 <= k <= 322
                out, a = relabel(idx, pal, used, half, np.maximum(o, 0), c.at(s, 157.5, cy), black, (126, 172), k > 318)
        film.put(k, out)


NAMES = ['CHPTR%d' % n for n in range(1, 21)] + ['BELEXTRA', 'INTRO', 'GAUL01', 'EPILOGUE', 'ECREDITS', 'MOVIE']


def redraw(name, film, tr, root):
    t = lambda key: tr['%s/%s' % (name, key)]
    if name == 'INTRO':
        intro(film, t('0'), t('1'), root)
        film_overlay.captions(film, name, tr, root)
        film_signs.taxi(film, t('no-smoking'), t('fare'), root)
    elif name == 'MOVIE':
        film_overlay.captions(film, name, tr, root)
        film_overlay.association(film, t('association'), root)
    elif name == 'GAUL01':
        film_signs.card(film, t('card'), root)
    elif name == 'EPILOGUE':
        film_signs.ward(film, t('ward'), t('name'), t('open'), root)
    elif name == 'ECREDITS':
        film_roll.roll(film, tr, root)
    else:
        chapter(film, tr[name], root)


def packets(g):
    """Every part of a film in file order: header, packets, rest."""
    yield bytes(g.head)
    for audio, flags, v in g.packets:
        yield audio + struct.pack('<HHI', 0x1305, len(v), flags) + v
    yield g.tail


def patch_of(name, old, new):
    """Parts that differ; the rest stays with the player. Returns (entry, new parts in a row)."""
    ops, data, at = [], [], 0
    for a, b in zip(packets(gdv.Gdv(old)), packets(gdv.Gdv(new))):
        if a != b:
            if ops and at - (ops[-1][0] + ops[-1][1]) < 4096:      # close to the last part: one piece
                gap = old[ops[-1][0] + ops[-1][1]:at]
                ops[-1][1] += len(gap) + len(a)
                ops[-1][2] += len(gap) + len(b)
                data += [gap, b]
            else:
                ops.append([at, len(a), len(b)])
                data.append(b)
        at += len(a)
    data = b''.join(data)
    if gdv.apply(old, ops, data) != new:
        raise SystemExit(name + ': patch error')
    sha = lambda b: hashlib.sha256(b).hexdigest()
    return dict(name=name + '.GDV', size=len(old), sha256=sha(old), ops=[v for o in ops for v in o],
                patch_sha256=sha(data), new_size=len(new), new_sha256=sha(new)), data


def main():
    src, films, root, dst = sys.argv[1:5]
    tr = {u['id'][4:]: u['target'] for u in json.load(open(films, encoding='utf-8'))['films']}
    pdir = os.path.join(dst, 'patch')
    os.makedirs(pdir, exist_ok=True)
    index = os.path.join(pdir, 'patch.json')
    entries = {}
    if sys.argv[5:] and os.path.exists(index):      # only some films: keep the others
        entries = {e['name']: e for e in json.load(open(index))}
    for name in sys.argv[5:] or NAMES:
        data = open(os.path.join(src, name + '.GDV'), 'rb').read()
        film = Film(data)
        redraw(name, film, tr, root)
        new = film.write()
        open(os.path.join(dst, name + '.GDV'), 'wb').write(new)
        entry, patch = patch_of(name, data, new)
        entries[entry['name']] = entry
        open(os.path.join(pdir, name + '.GDV'), 'wb').write(patch)
        g = film.g
        print(name, len(film.new), 'frames', len(data), '->', len(new), 'largest packet',
              max(len(v) for _, _, v in g.packets), '/', g.max_packet, 'patch', len(patch), 'in', len(entry['ops']) // 3, flush=True)
    order = [n + '.GDV' for n in NAMES]
    json.dump(sorted((e for e in entries.values() if 'ops' in e), key=lambda e: order.index(e['name'])),
              open(index, 'w'), indent=1)


if __name__ == '__main__':
    main()
