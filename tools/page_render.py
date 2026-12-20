"""Set the Chinese text of a document page on the cleaned paper.

python tools/page_render.py <DBASE300.DAT> <pages.json> <font dir> <out dir> [offset ...]
writes <out>/<offset>.idx.npy (palette indices) and a before/after PNG.
"""
import functools
import json
import os
import re
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import page_clean
import pages
from page_layout import FONTS, PAGES, PEN_SWAP, STYLES

SS = 4  # glyphs are drawn at 4x and area-averaged
NO_START = set('，。、；：？！”’）》…·')
NO_END = set('“‘（《')
CJK = '\u2e80-\u9fff\uff00-\uffef\u3000-\u303f'


class Face:
    def __init__(self, root, name, size, weight=None):
        self.f = ImageFont.truetype(os.path.join(root, FONTS[name]), round(size * SS))
        self.alt = None
        if name == 'print':
            self.f.set_variation_by_axes([weight or 500])
        else:  # the handwriting faces lack the middle dot
            self.alt = ImageFont.truetype(os.path.join(root, FONTS['print']), round(size * SS))
            self.alt.set_variation_by_axes([600])
        self.swap = ImageFont.truetype(os.path.join(root, FONTS['brush']), round(size * SS * 0.94)) if name == 'pen' else None
        self.size, self.name = size, name
        self.asc = self.f.getbbox('国', anchor='ls')

    def pick(self, c):
        if self.swap and c in PEN_SWAP:
            return self.swap
        return self.alt if self.alt and c == '·' else self.f

    def adv(self, c):
        w = self.pick(c).getlength(c) / SS
        if c in '“”‘’·':
            w = min(w, self.size * 0.5)
        elif self.name == 'print' and c in '，。、；：':
            w = self.size * 0.8
        return w


def tidy(s):
    """Manuscript spacing: no gaps between Chinese text and numerals."""
    s = re.sub('(?<=[%s]) +(?=[0-9A-Za-z])' % CJK, '', s)
    return re.sub('(?<=[0-9A-Za-z.]) +(?=[%s])' % CJK, '', s)


def break_line(chars, adv, width):
    """Return how many characters fit, observing Chinese line-break rules."""
    x = 0
    for n, c in enumerate(chars):
        if x + adv(c) > width + 0.01:
            break
        x += adv(c)
    else:
        return len(chars)
    k = n
    if chars[k] in NO_START and k and x + adv(chars[k]) * 0.6 <= width + 3:
        while k < len(chars) and chars[k] in NO_START and k - n < 1:
            k += 1
        if k >= len(chars) or chars[k] not in NO_START:
            return k
        k = n
    asc = lambda c: c.isascii() and c.isalnum()
    while k > 1 and (chars[k] in NO_START or chars[k - 1] in NO_END or (asc(chars[k]) and asc(chars[k - 1]))):
        k -= 1
    return k or n


def flow(lines, st, boxes, face):
    """Place characters; returns [(char, x, baseline)] or None if it does not fit."""
    size = face.size
    pitch = st.get('pitch') or size * st['lead']
    up = -face.asc[1] / SS
    down = face.asc[3] / SS
    out = []
    boxes = list(boxes)
    x0, y, x1, ymax = boxes.pop(0)
    y0 = y
    grid = 'pitch' in st
    short = 0
    for li, raw in enumerate(lines):
        if not raw.strip():
            y += pitch if grid else pitch * st['gap']
            continue
        indent = 2 * size if raw.startswith('    ') else 0
        chars = list(tidy(raw.strip()))
        first = True
        while chars:
            base = (y + pitch - 3) if grid else (y + up)
            if base + (0 if grid else down) > ymax + 0.5:
                if not boxes:
                    return None
                x0, y, x1, ymax = boxes.pop(0)
                continue
            ind = indent if first else 0
            n = break_line(chars, face.adv, x1 - x0 - ind)
            row, chars = chars[:n], chars[n:]
            w = sum(map(face.adv, row))
            free = x1 - x0 - ind - w
            x = x0 + ind
            step = 0
            if st['align'] == 'center':
                x += free / 2
            elif st['align'] == 'right':
                x += free
            elif chars and (st['align'] == 'justify' or free < size * 1.6) and len(row) > 1:
                step = free / (len(row) - 1)
            for c in row:
                out.append((c, x, base))
                x += face.adv(c) + step
            y += pitch
            if not chars and not first and len(row) <= 2 and st['align'] != 'right':
                short += 1
            first = False
    return out, y, ymax, short


def fit(lines, st, boxes, root):
    """Largest size that fits; give up to 1 px to avoid one- or two-character last lines."""
    lo, hi = st['size']
    s, best = hi, None
    while s >= lo - 1e-6 and (best is None or s >= best[0].size - 1):
        face = Face(root, st['font'], s, st.get('weight'))
        r = flow(lines, st, boxes, face)
        if r and (best is None or r[3] < best[1][3]):
            best = face, r
            if not r[3]:
                break
        s -= 0.25
    if best:
        return best[0], best[1][:3]
    raise SystemExit('text does not fit: ' + lines[0])


def coverage(shape, runs, seed=3):
    h, w = shape
    big = Image.new('L', (w * SS, h * SS))
    d = ImageDraw.Draw(big)
    rng = np.random.default_rng(seed)
    for face, glyphs in runs:
        hand = face.name != 'print'
        for c, x, y in glyphs:
            if c == ' ':
                continue
            jx, jy = rng.normal(0, 0.14, 2) if hand else (0, 0)
            f = face.pick(c)
            if c in '“”‘’':  # hang quotes on the word they belong to
                b = f.getbbox(c, anchor='ls')
                pad = face.size * 0.06
                if c in '“‘':
                    x += face.adv(c) - pad - b[2] / SS
                else:
                    x += pad - b[0] / SS
            d.text(((x + jx) * SS, (y + jy) * SS), c, fill=255, font=f, anchor='ls')
    return np.asarray(big.resize((w, h), Image.BOX), np.float32) / 255


def strokes(rgb, cfg):
    return page_clean.stroke_mask(rgb, cfg['erase'], ruled=cfg.get('ruled', 0), k=cfg.get('k', 0.16),
                                  edge=cfg.get('edge', 1), close=cfg.get('close', 11), grow=cfg.get('grow', 1))


@functools.lru_cache(None)
def sample(d3, off):
    idx = pages.read_page(d3, off)[1]
    pal = pages.palette(d3)
    return page_clean.Weave.sample(idx, pal, strokes(pal[idx], PAGES[off]), PAGES[off].get('ruled', 0))


def stock(d3, off):
    """Clean paper of the other pages of the same kind."""
    kind = lambda o: {'dense': 'journal', 'manuscript': 'journal', 'sub': 'head'}.get(PAGES[o]['blocks'][0][2], PAGES[o]['blocks'][0][2])
    return [sample(d3, o) for o in sorted(PAGES) if o != off and kind(o) == kind(off)]


def render(d3, off, target, root):
    cfg = PAGES[off]
    pal = pages.palette(d3)
    head, idx, _ = pages.read_page(d3, off)
    rgb = pal[idx]
    ruled = cfg.get('ruled', 0)
    news = any(b[2].startswith(('news', 'wall', 'stone')) for b in cfg['blocks'])
    mask = strokes(rgb, cfg)
    glow = cfg.get('glow')

    def paper():
        if glow:
            return page_clean.vignette_tone(rgb.astype(np.float32), mask)
        return page_clean.sheet_tone(rgb, mask, ruled, cfg.get('fit', 1), cfg.get('close', 11), cfg.get('hue', 10))

    sheet = paper()
    rest = page_clean.leftovers(rgb, mask, sheet, cfg['erase'], ruled)
    if rest.any():
        mask = mask | rest
        sheet = paper()
    if cfg.get('halo'):
        size = 2 * cfg['halo'] + 1
        wide = cv2.dilate(mask.astype(np.uint8), np.ones((size, size), np.uint8)).astype(bool)
        mask = mask | wide & ~page_clean.outside(rgb.mean(2).astype(np.float32), 0)
    if glow:
        clean = page_clean.rebuild(idx, pal, mask, penalty=0, smooth=cfg.get('smooth', 1), tone=sheet)
    else:
        clean = page_clean.restore(idx, pal, mask, sheet, page_clean.Weave(sample(d3, off), stock(d3, off), pal, 0.2 if news else 0.5),
                                   ruled, penalty=0 if news else 8000)
    # ink: how dark the removed strokes were against their paper
    tone = page_clean.paper_tone(rgb.astype(np.float32), mask, ruled)
    ratio = rgb.mean(2) / np.maximum(tone.mean(2), 1)
    core = mask & (tone.mean(2) > 45)
    r0 = float(np.percentile(ratio[core], 8)) if core.any() else 0.2
    lines = target.split('\n')
    cov = np.zeros(idx.shape, np.float32)
    info = []
    for first, last, style, boxes in cfg['blocks']:
        st = STYLES[style]
        part = lines[first:] if last is None else lines[first:last + 1]
        if style == 'head':
            part = [p for q in part for p in q.split(' ')]
        face, (glyphs, y, ymax) = fit(part, st, boxes, root)
        if style in ('head', 'sub', 'label', 'legend'):  # centre vertically in its box
            dy = max(0, (ymax - y) / 2)
            glyphs = [(c, x, b + dy) for c, x, b in glyphs]
        info.append('%s %.4g' % (style, face.size))
        c = coverage(idx.shape, [(face, glyphs)])
        cov = np.maximum(cov, np.clip(c * st['ink'], 0, 1))
    for text, x, y, size, weight in cfg.get('extra', []):
        face = Face(root, 'print', size, weight)
        g, px = [], x
        for c in text:
            g.append((c, px, y - face.asc[1] / SS))
            px += face.size
        cov = np.maximum(cov, coverage(idx.shape, [(face, g)]))
    # ink follows the light falling on the page, like the original lettering
    r = min(r0, 0.42)
    paper = pal[clean].astype(np.float32)
    full = tone if not ruled else page_clean.paper_tone(rgb.astype(np.float32), mask, ruled)
    want = paper * (1 - cov[..., None]) + np.minimum(full, np.maximum(paper, full)) * r * cov[..., None]
    used = np.unique(idx)
    out = clean.copy()
    sel = cov > 0.1
    dist = ((want[sel][:, None] - pal[used][None].astype(np.float32)) ** 2).sum(2)
    out[sel] = used[dist.argmin(1)]
    return head, idx, clean, out, pal, info, r0


def main():
    d3 = open(sys.argv[1], 'rb').read()
    tr = {int(u['id'][6:], 16): u['target'] for u in json.load(open(sys.argv[2], encoding='utf-8'))['pages']}
    root, dst = sys.argv[3:5]
    os.makedirs(dst, exist_ok=True)
    for off in [int(a, 16) for a in sys.argv[5:]] or sorted(PAGES):
        head, idx, clean, out, pal, info, r0 = render(d3, off, tr[off], root)
        np.save('%s/%07X.idx.npy' % (dst, off), out)
        Image.fromarray(np.hstack([pal[idx], pal[clean], pal[out]])).save('%s/%07X.png' % (dst, off))
        print('%07X' % off, info, 'ink %.2f' % r0)


if __name__ == '__main__':
    main()
