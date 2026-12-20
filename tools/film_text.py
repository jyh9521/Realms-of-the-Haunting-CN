"""Redraw the lettering that is part of the picture in the chapter films and INTRO.

python tools/film_text.py <folder with original GDV> <films.json> <font root> <out> [names]

<out>/*.GDV are the finished films, <out>/patch holds what the package carries:
the new beginning of each film and patch.json. The rest of a film comes from
the player's own file.

Only the frames that carry lettering are encoded again; sound and all other
frames are copied. Pixels without old or new strokes keep their value.
Films are shown with pixels twice as wide as high, so text is drawn on a
640-wide canvas and narrowed to 320.
"""
import hashlib
import json
import os
import shutil
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
import gdv  # noqa: E402

SS = 4
W, H = 320, 280
BRUSH = 'mashanzheng/MaShanZheng-Regular.ttf'
SERIF = 'notoserifsc/NotoSerifSC-wght.ttf'
BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], np.float32) / 16 - 0.47


class Canvas:
    """Coverage map, kept in high resolution so it can follow a zoom."""

    def __init__(self, root):
        self.root = root
        self.im = Image.new('L', (640 * SS, H * SS))

    def text(self, s, x, y, size, font, weight=None, anchor='ms', spacing=0, maxw=None):
        f = ImageFont.truetype(os.path.join(self.root, font), size * SS)
        if weight:
            f.set_variation_by_axes([weight])
        adv = [f.getlength(c) / SS + spacing for c in s]
        total = sum(adv) - spacing
        if maxw and total > maxw:
            return self.text(s, x, y, size - 1, font, weight, anchor, spacing, maxw)
        x -= {'m': total / 2, 'l': 0, 'r': total}[anchor[0]]
        d = ImageDraw.Draw(self.im)
        for c, a in zip(s, adv):
            d.text((x * SS, y * SS), c, fill=255, font=f, anchor='ls')
            x += a

    def at(self, s=1.0, cx=160.0, cy=140.0):
        """Coverage for a zoom by s about (cx, cy) in picture pixels."""
        a = np.asarray(self.im, np.float32) / 255
        m = np.float32([[s, 0, cx * 2 * SS * (1 - s)], [0, s, cy * SS * (1 - s)]])
        if s != 1:
            a = cv2.warpAffine(a, m, (a.shape[1], a.shape[0]), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
        return cv2.resize(a, (W, H), interpolation=cv2.INTER_AREA)


def rgb_of(pal, idx):
    return (np.frombuffer(pal, np.uint8).reshape(256, 3).astype(np.float32) * 4)[idx]


def quantize(want, sel, pal, used, spread):
    p = np.frombuffer(pal, np.uint8).reshape(256, 3).astype(np.float32)[used] * 4
    ys, xs = np.nonzero(sel)
    w = want[ys, xs] + (BAYER[ys % 4, xs % 4] * spread)[:, None]
    out = np.empty(len(ys), np.uint8)
    for k in range(0, len(ys), 4096):
        out[k:k + 4096] = used[((w[k:k + 4096, None] - p[None]) ** 2).sum(2).argmin(1)]
    return ys, xs, out


def tile_background(idx, top, bottom, first=8, period=64):
    """Black frames carry a fixed dither pattern: continue it from text-free rows."""
    out = idx.copy()
    for y in range(top, bottom):
        out[y] = idx[first + (y - first) % period]
    return out


class Recoder:
    """Collects replacement pictures and writes the packets for them."""

    def __init__(self, g):
        self.g = g
        self.dec = gdv.Decoder(g.w, g.h, g.palette)

    def put(self, k, flags, picture):
        g, d = self.g, self.dec
        fl = flags & 0x30
        d._rescale(g.w // 2 if fl & 0x10 else g.w, g.h // 2 if fl & 0x20 else g.h)
        n = d.sw * d.sh
        prev, cur = bytes(d.buf[gdv.W0:gdv.W0 + n]), picture.tobytes()
        if prev == cur:
            g.packets[k][1:] = [3 | fl, b'']
        else:
            g.packets[k][1:] = [5 | fl, gdv.encode5(prev, cur)]
        d.frame(g.packets[k][1], g.packets[k][2])
        if bytes(d.buf[gdv.W0:gdv.W0 + n]) != cur:
            raise SystemExit('frame %d: encoder error' % k)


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


def chapter(g, target, root):
    frames = [(f, pal, np.frombuffer(px, np.uint8).reshape(sh, sw)) for f, pal, px, sw, sh in g.decode()]
    pal = frames[0][1]
    used = np.unique(np.concatenate([np.unique(x[2]) for x in frames]))
    canvas = chapter_canvas(target, root)
    master = rgb_of(pal, frames[MASTER][2])[..., 0]
    old = np.clip(master / 60, 0, 1) * (master > 40)
    rec = Recoder(g)
    shown = []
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
        rec.put(k, f, out)
        shown.append((k, rgb_of(pal, idx), rgb_of(pal, out)))
    return shown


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


def intro(g, quote, credit, root):
    LAST = 340          # a full picture (method 1 palette + clear) follows at 339
    frames = [(f, pal, np.frombuffer(px, np.uint8).reshape(sh, sw)) for f, pal, px, sw, sh in g.decode(LAST)]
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
    rec = Recoder(g)
    shown = []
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
        rec.put(k, f, out)
        e = lambda x: rgb_of(pal, x.repeat(2, 0) if half else x)
        shown.append((k, e(idx), e(out), a))
    return shown


NAMES = ['CHPTR%d' % n for n in range(1, 21)] + ['BELEXTRA', 'INTRO']
sha = lambda b: hashlib.sha256(b).hexdigest()


def patch_of(name, old, new):
    """Common end of both files stays with the player; returns (entry, new beginning)."""
    n = min(len(old), len(new))
    a, b = np.frombuffer(old, np.uint8)[-n:], np.frombuffer(new, np.uint8)[-n:]
    diff = np.nonzero(a != b)[0]
    same = n - int(diff[-1]) - 1 if len(diff) else n
    if same < 1 << 20:
        same = 0
    head = new[:len(new) - same]
    return dict(name=name + '.GDV', size=len(old), sha256=sha(old), head=len(old) - same,
                new_head_sha256=sha(head), new_size=len(new), new_sha256=sha(new)), head


def main():
    src, films, root, dst = sys.argv[1:5]
    tr = {u['id'][4:]: u['target'] for u in json.load(open(films, encoding='utf-8'))['films']}
    pdir = os.path.join(dst, 'patch')
    if not sys.argv[5:]:
        shutil.rmtree(pdir, ignore_errors=True)
        os.makedirs(pdir)
    os.makedirs(dst, exist_ok=True)
    entries = []
    for name in sys.argv[5:] or NAMES:
        data = open(os.path.join(src, name + '.GDV'), 'rb').read()
        g = gdv.Gdv(data)
        if name == 'INTRO':
            shown = intro(g, tr['INTRO/0'], tr['INTRO/1'], root)
        else:
            shown = chapter(g, tr[name], root)
        new = g.to_bytes()
        open(os.path.join(dst, name + '.GDV'), 'wb').write(new)
        entry, head = patch_of(name, data, new)
        entries.append(entry)
        if not sys.argv[5:]:
            open(os.path.join(pdir, name + '.GDV'), 'wb').write(head)
        np.save(os.path.join(dst, name + '.preview.npy'),
                np.stack([np.stack([a, b]).astype(np.uint8) for _, a, b, *_ in shown]))
        if name == 'INTRO':
            print('strength', ' '.join('%d:%.2f' % (x[0], x[3]) for x in shown if x[0] % 4 == 0 and x[3]))
        print(name, len(data), '->', len(new), 'largest packet', max(len(v) for _, _, v in g.packets), '/', g.max_packet, 'patch', len(head))
    if not sys.argv[5:]:
        json.dump(entries, open(os.path.join(pdir, 'patch.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
