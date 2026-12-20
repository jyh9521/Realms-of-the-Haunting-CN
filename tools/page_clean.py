"""Remove the lettering from a document page and rebuild the paper beneath it.

Only pixels that belong to letter strokes (plus a thin rim) are replaced. Each
one gets the paper tone interpolated from the clean paper around it (including
the horizontal ruling, if the page has one), and is then dithered with the
colours found in that nearby paper, so grain, shading and stains carry on
through the letters. Nothing is covered with a flat patch.
"""
import cv2
import numpy as np


def _norm_blur(v, ok, sx, sy):
    w = cv2.GaussianBlur(ok.astype(np.float32), (0, 0), sx, sigmaY=sy)
    b = cv2.GaussianBlur(v.astype(np.float32) * (ok[..., None] if v.ndim == 3 else ok), (0, 0), sx, sigmaY=sy)
    return b / np.maximum(w, 1e-4)[..., None] if v.ndim == 3 else b / np.maximum(w, 1e-4)


def rulings(shape, last, step=14, x0=17, x1=299, top=45):
    """Mask of the printed horizontal rulings, counted up from the last one."""
    m = np.zeros(shape, bool)
    for y in range(last, top, -step):
        m[y, x0:x1] = True
    return m


def _plane_blur(v, ok, s):
    """Gaussian-weighted local plane fit: unbiased where the light falls off."""
    h, w = ok.shape
    G = lambda a: cv2.GaussianBlur(a, (0, 0), s)
    o = ok.astype(np.float64)
    X, Y = np.meshgrid((np.arange(w) - w / 2) / s, (np.arange(h) - h / 2) / s)
    m0, mx, my = G(o), G(o * X), G(o * Y)
    mxx, myy, mxy = G(o * X * X), G(o * Y * Y), G(o * X * Y)
    d = np.maximum(m0, 1e-6)
    cx, cy = mx / d, my / d
    sxx, syy, sxy = mxx / d - cx * cx + 0.12, myy / d - cy * cy + 0.12, mxy / d - cx * cy
    det = sxx * syy - sxy * sxy
    out = np.empty(v.shape, np.float32)
    for c in range(3):
        q = v[..., c].astype(np.float64) * o
        m = G(q) / d
        qx, qy = G(q * X) / d - m * cx, G(q * Y) / d - m * cy
        bx, by = (syy * qx - sxy * qy) / det, (sxx * qy - sxy * qx) / det
        out[..., c] = m + bx * (X - cx) + by * (Y - cy)
    lo, hi = v[ok].min(0), v[ok].max(0)
    return np.clip(out, lo, hi)


def drawn(g, shape=17):
    """Rules, frames and signatures: dark marks that stay on the page but are not paper."""
    soft = cv2.GaussianBlur(g, (0, 0), 0.75)
    line = soft < 0.62 * cv2.morphologyEx(soft, cv2.MORPH_CLOSE, np.ones((shape, shape), np.uint8))
    return line


def outside(g, margin, level=34):
    """The dark surround of the sheet (with torn edges), widened by `margin`."""
    dark = (cv2.GaussianBlur(g, (0, 0), 1) < level).astype(np.uint8)
    dark = cv2.copyMakeBorder(dark, 8, 8, 8, 8, cv2.BORDER_CONSTANT, value=1)
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    n, lab = cv2.connectedComponents(dark, connectivity=4)
    out = (lab == lab[0, 0]).astype(np.uint8)
    out = cv2.dilate(out, np.ones((2 * margin + 1,) * 2, np.uint8))
    return out[8:-8, 8:-8].astype(bool)


def stroke_mask(rgb, boxes, k=0.16, grow=1, speck=0.66, ruled=0, edge=1, close=11):
    """Letter strokes: darker than the paper around them by a relative margin."""
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    s = cv2.GaussianBlur(g, (0, 0), 0.75)
    # paper tone: closing removes dark strokes but follows the shading of the sheet
    u = cv2.GaussianBlur(g, (0, 0), 1.2)
    bg = cv2.morphologyEx(u, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close, close)))
    bg = cv2.GaussianBlur(bg, (0, 0), 1.5)
    rel = (bg - s) / np.maximum(bg, 12)
    m = np.zeros(g.shape, bool)
    level = np.full(g.shape, k, np.float32)
    for x0, y0, x1, y1, *own in boxes:
        e = own[0] if own else edge
        if len(own) > 1:
            level[y0:y1, x0:x1] = own[1]
        part = np.zeros(g.shape, bool)
        part[y0:y1, x0:x1] = True
        if e is not None:
            part &= ~outside(g, e)
        m |= part
    hard = (rel > level + np.minimum(0.08, level / 2)) & m
    soft = (rel > level) & m
    rule = None
    if ruled:
        rule = rulings(g.shape, ruled)
        hard &= ~rule
        soft &= ~rule
    # keep soft pixels only when connected to a definite stroke
    n, lab = cv2.connectedComponents(soft.astype(np.uint8), connectivity=8)
    keep = np.zeros(n, bool)
    keep[np.unique(lab[hard])] = True
    keep[0] = False
    out = keep[lab]
    # stray specks: full stops, quote marks and stroke ends too small for the blur
    out |= (g < bg * speck) & m & (bg > 30) & (True if rule is None else ~rule)
    # lone dark pixels: tails of strokes that fall outside the blur
    ring = np.ones((3, 3), np.uint8)
    ring[1, 1] = 0
    out |= (g < 0.86 * cv2.erode(g, ring)) & m & (bg > 70) & (True if rule is None else ~rule)
    if grow:
        out = cv2.dilate(out.astype(np.uint8), np.ones((2 * grow + 1,) * 2, np.uint8)).astype(bool) & m
    return out


def paper_tone(rgb, mask, ruled=0, smooth=1):
    """Continuous-tone paper under the mask, interpolated from clean paper only."""
    ok = ~mask
    if ruled:
        ok = ok & ~rulings(mask.shape, ruled)
    # the pixels bordering a removed stroke may still carry a trace of ink
    ok = cv2.erode(ok.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) if not ruled else ok
    if smooth > 2:  # dense print: the gaps between letters are grey with ink as well
        lum = cv2.GaussianBlur(rgb.mean(2), (0, 0), 0.8)
        for _ in range(2):
            ok &= lum > _plane_blur(np.repeat(lum[..., None], 3, 2), ok, 12)[..., 0] * 0.985
    fill = None
    # narrow kernel next to clean paper, wider ones only where needed
    for s in np.array((2.2, 3.2, 5, 8, 14)) * smooth:
        den = cv2.GaussianBlur(ok.astype(np.float32), (0, 0), s)
        t = _plane_blur(rgb, ok, s)
        a = np.clip((den - 0.12) / 0.25, 0, 1)[..., None]
        if fill is None:
            fill, left = t * a, 1 - a
        else:
            fill, left = fill + t * a * left, left * (1 - a)
    fill = fill + _norm_blur(rgb, ok, 30, 30) * left
    fill = cv2.GaussianBlur(fill, (0, 0), 0.8)
    # fine detail in brightness only; hue follows the paper at a wider scale, so
    # the soft rims of the letters cannot tint the repaired spots
    wide = np.maximum(_plane_blur(rgb, ok, 9 * smooth), 1)
    fill = wide * (fill.mean(2) / np.maximum(wide.mean(2), 1))[..., None]
    if ruled:
        rule = rulings(mask.shape, ruled)
        # depth of the ruling, read from its own unobstructed stretches
        lum = rgb.mean(2)
        near = np.maximum(fill.mean(2), 1)
        sel = rule & ~mask
        depth = 1 - np.median(lum[sel] / near[sel])
        fill = fill * (1 - rule * depth)[..., None]
    return fill


def vignette_tone(rgb, mask):
    """Paper lit by one elliptical glow: brightness is a function of one radius."""
    ok = cv2.erode((~mask).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    ok[:6], ok[-6:], ok[:, :6], ok[:, -6:] = False, False, False, False
    g = cv2.GaussianBlur(rgb.mean(2), (0, 0), 0.8)
    h, w = g.shape
    ys, xs = np.where(ok)
    v = g[ys, xs]

    def radius(p, y, x):
        return np.sqrt(((x - p[0]) / 10) ** 2 + ((y - p[1]) / 10 * p[2]) ** 2) * 4

    def cost(p):
        b = radius(p, ys, xs).astype(int)
        n = np.maximum(np.bincount(b), 1)
        m = np.bincount(b, v) / n
        return np.abs(v - m[b]).mean()

    p, step = [w / 2, h / 2, 0.75], [16.0, 16.0, 0.1]
    best = cost(p)
    while step[0] > 0.4:
        moved = False
        for k in range(3):
            for d in (-step[k], step[k]):
                q = list(p)
                q[k] += d
                c = cost(q)
                if c < best:
                    p, best, moved = q, c, True
        if not moved:
            step = [a / 2 for a in step]
    b = radius(p, ys, xs).astype(int)
    top = np.array([np.percentile(v[b == k], 60) if (b == k).sum() > 5 else np.nan for k in range(b.max() + 1)])
    good = ~np.isnan(top)
    top = np.interp(np.arange(len(top)), np.where(good)[0], top[good])
    top = np.convolve(np.pad(top, 4, mode='edge'), np.ones(9) / 9, 'valid')
    yy, xx = np.mgrid[0:h, 0:w]
    lum = np.interp(radius(p, yy, xx), np.arange(len(top)) + 0.5, top)
    # the glow is not a perfect ellipse: correct it by the local paper/model ratio
    ratio = np.repeat((g / np.maximum(lum, 1))[..., None], 3, 2).astype(np.float32)
    lum = lum * _plane_blur(ratio, ok, 10)[..., 0]
    return np.repeat(np.clip(lum, 0, v.max())[..., None], 3, 2).astype(np.float32)


def rebuild(idx, pal, mask, ruled=0, seed=1, penalty=30000, smooth=1, tone=None):
    rgb = pal[idx].astype(np.float32)
    if tone is None:
        tone = paper_tone(rgb, mask, ruled, smooth)
    h, w = mask.shape
    out = idx.copy()
    err = np.zeros((h + 1, w + 2, 3), np.float32)
    P = pal.astype(np.float32)
    rng = np.random.default_rng(seed)
    # colours allowed per tile: the common ones of the clean paper around it,
    # used in the same proportions so the weave keeps its colour and character
    T = 4
    lum = tone.mean(2)
    pl = P.mean(1)
    clean = ~mask & ~rulings(mask.shape, ruled) if ruled else ~mask
    allowed = {}
    for ty in range(0, h, T):
        for tx in range(0, w, T):
            if not mask[ty:ty + T, tx:tx + T].any():
                continue
            r = 7
            while True:
                ys, xs = slice(max(0, ty - r), ty + T + r), slice(max(0, tx - r), tx + T + r)
                px = idx[ys, xs][clean[ys, xs]]
                # rules, frames and the dark surround are not paper
                t = lum[ty:ty + T, tx:tx + T].mean()
                px = px[np.abs(pl[px] - t) < max(22, 0.4 * t)]
                if len(px) >= 90 * smooth ** 2 or r > 120:
                    break
                r += 3
            if not len(px):
                px = np.array([np.abs(pl - t).argmin()])
            c, n = np.unique(px, return_counts=True)
            f = n / len(px)
            keep = f >= min(0.03, f.max())
            c, f = c[keep], f[keep]
            allowed[ty // T, tx // T] = c, f / f.sum()
    rule = rulings(mask.shape, ruled) if ruled else None
    # Floyd-Steinberg, the kind of dithering the original pages were made with
    for y in range(h):
        row = np.where(mask[y])[0]
        share = np.zeros(256, np.float32)
        for x in row:
            if rule is not None and rule[y, x]:
                # continue the printed ruling with its own clean pixels
                r = 12
                while True:
                    ys, xs = slice(max(0, y - 2 * r), y + 2 * r + 1), slice(max(0, x - r), x + r + 1)
                    px = idx[ys, xs][(rule & ~mask)[ys, xs]]
                    if len(px) >= 12 or r > 200:
                        break
                    r *= 2
                near = np.abs(P[px].mean(1) - tone[y, x].mean())
                px = px[near <= np.quantile(near, 0.5)]
                out[y, x] = px[rng.integers(len(px))]
                continue
            want = tone[y, x] + err[y, x + 1]
            c, f = allowed[y // T, x // T]
            d = want - P[c]
            k = int(((d * d).sum(1) + penalty * (share[c] - f)).argmin())
            out[y, x] = c[k]
            share *= 0.97
            share[c[k]] += 0.03
            e = np.clip(d[k], -48, 48)
            j = rng.uniform(-0.06, 0.06)
            err[y, x + 2] += e * (0.4375 + j)
            err[y + 1, x] += e * (0.1875 - j)
            err[y + 1, x + 1] += e * 0.3125
            err[y + 1, x + 2] += e * 0.0625
    return out


def leftovers(rgb, mask, tone, boxes, ruled=0):
    """Marks inside the text area that still stand out once the paper tone is known."""
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    t = cv2.cvtColor(np.clip(tone, 0, 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
    area = np.zeros(mask.shape, bool)
    for x0, y0, x1, y1, *_ in boxes:
        area[y0:y1, x0:x1] = True
    area &= (t > 60) & ~outside(g, 4) & ~mask
    if ruled:
        area &= ~cv2.dilate(rulings(mask.shape, ruled).astype(np.uint8), np.ones((3, 1), np.uint8)).astype(bool)
    marks = area & (cv2.GaussianBlur(np.where(mask, t, g), (0, 0), 0.8) < 0.84 * t)
    return cv2.dilate(marks.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & area


def sheet_tone(rgb, mask, ruled=0, smooth=1, shape=11, hue_scale=10):
    """Continuous-tone paper of a whole sheet, read from the gaps in the text.

    Brightness comes from a chain of local plane fits, hue from a wider
    average: single dithered pixels must not tint the spot next to them.
    """
    rgb = rgb.astype(np.float32)
    g = cv2.cvtColor(rgb.astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
    ok = cv2.erode((~mask).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    rule = rulings(mask.shape, ruled) if ruled else np.zeros(mask.shape, bool)
    if ruled:
        ok = ~cv2.dilate(mask.astype(np.uint8), np.ones((1, 3), np.uint8)).astype(bool) & ~rule
    # the surround of the sheet, judged without the letters that touch it
    u = cv2.GaussianBlur(g, (0, 0), 1)
    bare = np.where(mask, cv2.morphologyEx(np.where(mask, 0, u).astype(np.float32), cv2.MORPH_CLOSE,
                                           np.ones((shape + 6, shape + 6), np.uint8)), g).astype(np.float32)
    ok &= ~outside(bare, 3, 16)
    lum = rgb.mean(2)
    line = drawn(g, shape)
    ok &= ~cv2.dilate((line & ~rule).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    rim = cv2.dilate(mask.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)

    def fit():
        left = 1.0
        fill = 0.0
        for s in np.array((3.8, 5, 7, 10, 16)) * smooth:
            den = cv2.GaussianBlur(ok.astype(np.float32), (0, 0), s)
            t = _plane_blur(np.repeat(lum[..., None], 3, 2), ok, s)[..., 0]
            a = np.clip((den - 0.04) / 0.12, 0, 1)
            fill, left = fill + t * a * left, left * (1 - a)
        return cv2.GaussianBlur(fill + _norm_blur(lum, ok, 20, 20) * left, (0, 0), 1.6)

    for lim in (0.9, 0.92):  # drop gaps that are still grey with ink
        tone = fit()
        ok &= ~((_norm_blur(lum, ok, 1.2, 1.2) < lim * tone) & rim)
    tone = fit()
    # never brighter than the brightest clean paper
    tone = np.minimum(tone, np.percentile(_norm_blur(lum, ok, 2.2, 2.2)[ok], 99))
    # the dark corners have no clean paper: follow what is left around the strokes
    free = cv2.erode((~mask).astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & ~outside(bare, 3, 16)
    near = cv2.GaussianBlur(_norm_blur(lum, free, 2.5, 2.5), (0, 0), 1)
    env = cv2.morphologyEx(cv2.GaussianBlur(g, (0, 0), 1), cv2.MORPH_CLOSE, np.ones((shape, shape), np.uint8))
    some = cv2.GaussianBlur(free.astype(np.float32), (0, 0), 2.5)
    dim = np.clip((105 - near) / 30, 0, 1) * np.clip(some / 0.03 - 0.3, 0, 1) * np.clip((115 - env) / 30, 0, 1)
    tone = tone * (1 - dim) + np.minimum(tone, near) * dim
    hue = _norm_blur(rgb, ok, hue_scale, hue_scale)
    tone = tone[..., None] * hue / np.maximum(hue.mean(2), 1)[..., None]
    if ruled:
        sel = rule & ~mask
        depth = 1 - np.median(lum[sel] / np.maximum(tone.mean(2)[sel], 1))
        tone = tone * (1 - rule * depth)[..., None]
    return tone


class Weave:
    """Which palette colours the artists' dithering mixes for a given paper tone.

    Looked up in clean paper: first on the page itself, then on pages of the
    same stock.
    """

    def __init__(self, own, stock=(), pal=None, spread=0.5):
        self.lum, self.spread = pal.astype(np.float32).mean(1), spread
        self.sets = [self._join([own])] + ([self._join(stock)] if stock else [])
        self.known = {}

    @staticmethod
    def sample(idx, pal, mask, ruled=0):
        rgb = pal[idx].astype(np.float32)
        g = cv2.cvtColor(pal[idx], cv2.COLOR_RGB2GRAY).astype(np.float32)
        bad = mask | outside(g, 3, 16)
        if ruled:
            bad |= rulings(mask.shape, ruled)
        marks = drawn(g) & (~rulings(mask.shape, ruled) if ruled else True)
        bad |= cv2.dilate(marks.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        good = cv2.erode((~bad).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        return _norm_blur(rgb, ~bad, 2.2, 2.2)[good], idx[good]

    @staticmethod
    def _join(parts):
        return np.vstack([t for t, _ in parts]), np.concatenate([i for _, i in parts])

    def mix(self, tone):
        key = tuple(np.round(tone / 4).astype(int))
        if key not in self.known:
            for tones, idx in self.sets:
                if len(idx) < 50:
                    continue
                d = ((tones - np.float32(key) * 4) ** 2).sum(1)
                near = np.argpartition(d, min(500, len(d) - 1))[:500]
                if np.median(d[near]) < 49:
                    break
            c, n = np.unique(idx[near], return_counts=True)
            f = n / n.sum()
            t = max(float(np.mean(key)) * 4, 1)
            keep = (f >= 0.02) & (np.abs(self.lum[c] - t) < max(18, self.spread * t))
            keep |= f == f.max()
            self.known[key] = c[keep], f[keep] / f[keep].sum()
        return self.known[key]


def restore(idx, pal, mask, tone, weave, ruled=0, seed=1, penalty=8000):
    """Dither `tone` into the mask with the colour mixtures of the real paper."""
    h, w = mask.shape
    out = idx.copy()
    err = np.zeros((h + 1, w + 2, 3), np.float32)
    P = pal.astype(np.float32)
    rng = np.random.default_rng(seed)
    rule = rulings(mask.shape, ruled) if ruled else np.zeros(mask.shape, bool)
    for y in range(h):
        share = None
        for x in np.where(mask[y])[0]:
            if rule[y, x]:  # continue the printed ruling with its own clean pixels
                r = 12
                while True:
                    ys, xs = slice(max(0, y - 2 * r), y + 2 * r + 1), slice(max(0, x - r), x + r + 1)
                    px = idx[ys, xs][(rule & ~mask)[ys, xs]]
                    if len(px) >= 12 or r > 200:
                        break
                    r *= 2
                near = np.abs(P[px].mean(1) - tone[y, x].mean())
                px = px[near <= np.quantile(near, 0.5)]
                out[y, x] = px[rng.integers(len(px))]
                continue
            c, f = weave.mix(tone[y, x])
            if share is None:
                share = np.zeros(256, np.float32)
                share[c] = f
            d = tone[y, x] + err[y, x + 1] - P[c]
            k = int(((d * d).sum(1) + penalty * (share[c] - f)).argmin())
            out[y, x] = c[k]
            share *= 0.97
            share[c[k]] += 0.03
            e = np.clip(d[k], -180, 180)
            j = rng.uniform(-0.06, 0.06)
            err[y, x + 2] += e * (0.4375 + j)
            err[y + 1, x] += e * (0.1875 - j)
            err[y + 1, x + 1] += e * 0.3125
            err[y + 1, x + 2] += e * 0.0625
    return out
