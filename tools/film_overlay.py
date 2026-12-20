"""Captions that were laid over the finished picture: credits in INTRO and MOVIE.

The lettering stands still while the picture moves below it, so its shape is
what stays bright in every frame. Each frame is cleaned by filling the strokes
from the picture around them, and the new caption goes in with the strength the
old one had in that frame, which keeps the fades.
"""
import cv2
import numpy as np

from film_base import SANS, SERIF, W, Canvas, quantize, rgb_of

# id, first and last frame, frames at full strength, box around the old lettering,
# where the new text stands (x on the 640-wide canvas, base line, size, anchor), style
CAPTIONS = {
    'INTRO': [
        ('copyright', 1226, 1302, (1256, 1294), (60, 250, 262, 274), (320, 268, 19, 'm'), dict(font=SERIF, weight=700)),
        ('belial', 4889, 4976, (4910, 4964), (225, 222, 310, 238), (616, 248, 23, 'r'), {}),
        ('artists', 4983, 5113, (4995, 5030), (240, 184, 305, 197), (606, 196, 23, 'r'), {}),
        ('sound', 5125, 5191, (5138, 5180), (18, 37, 145, 53), (42, 49, 23, 'l'), {}),
        ('music', 5199, 5265, (5212, 5254), (248, 201, 301, 215), (600, 212, 23, 'r'), {}),
        ('visual', 5275, 5340, (5288, 5328), (18, 201, 164, 215), (41, 212, 23, 'l'), {}),
        ('codesign', 5352, 5417, (5365, 5405), (18, 201, 134, 215), (41, 212, 23, 'l'), {}),
        ('fx', 5428, 5496, (5440, 5484), (18, 37, 227, 52), (41, 49, 23, 'l'), {}),
        ('assistant', 5508, 5574, (5520, 5562), (18, 201, 221, 215), (41, 212, 23, 'l'), {}),
        ('software', 5585, 5652, (5598, 5640), (18, 37, 190, 52), (41, 49, 23, 'l'), {}),
        ('creative', 5660, 5727, (5673, 5715), (134, 201, 298, 215), (594, 212, 23, 'r'), {}),
        ('director', 5736, 5817, (5750, 5804), (18, 201, 99, 215), (41, 212, 23, 'l'), {}),
        ('writer', 5874, 5954, (5888, 5942), (122, 201, 299, 215), (594, 212, 23, 'r'), {}),
        ('programmer', 6011, 6095, (6025, 6076), (18, 201, 131, 215), (41, 212, 23, 'l'), {}),
    ],
}


def coverage(film, box, full):
    """Shape of the old lettering: what stays bright in all frames of `full`."""
    x0, y0, x1, y1 = box
    low = None
    for k in range(full[0], full[1] + 1, max(1, (full[1] - full[0]) // 24)):
        v = film.rgb(k).mean(2)
        v = v.repeat(film.g.h // v.shape[0], 0)[y0:y1, x0:x1]
        low = v if low is None else np.minimum(low, v)
    out = np.zeros((film.g.h, W), np.float32)
    ground = np.percentile(low, 50)
    out[y0:y1, x0:x1] = np.clip((low - ground - 12) / max(np.percentile(low, 99) * 0.85 - ground - 12, 20), 0, 1)
    return out


def strength(rgb, fill, core, colour):
    """How far the pixels `core` are on the way from the clean picture to `colour`."""
    d = colour - fill[core]
    return float(np.clip(((rgb[core] - fill[core]) * d).sum() / max((d * d).sum(), 1), 0, 1))


def shift(rgb, c, mask, box, grey):
    """Movement of the surroundings of the caption since frame `c`, as one affine map."""
    y0, y1, x0, x1 = box
    seen = cv2.erode((mask == 0).astype(np.uint8), np.ones((5, 5), np.uint8))[y0:y1, x0:x1] * 255
    m = np.eye(2, 3, dtype=np.float32)
    try:
        _, m = cv2.findTransformECC(grey(rgb)[y0:y1, x0:x1], grey(c)[y0:y1, x0:x1], m, cv2.MOTION_AFFINE,
                                    (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 120, 1e-5), seen, 5)
    except cv2.error:
        return None
    yy, xx = np.mgrid[:rgb.shape[0], :rgb.shape[1]].astype(np.float32)
    u, v = xx - x0, yy - y0
    return np.dstack([m[0, 0] * u + m[0, 1] * v + m[0, 2] - u, m[1, 0] * u + m[1, 1] * v + m[1, 2] - v])


def carry(rgb, fill, mask, clean, name):
    """Fill the strokes from neighbouring frames of the shot that have no caption.

    The frame closest to this one is bent to follow the movement since then.
    `name` marks other lettering, whose colour must not spread into the strokes.
    Strokes on something that was not there in that frame are filled from their rims.
    """
    grey = lambda a: cv2.GaussianBlur(np.clip(a, 0, 255).astype(np.uint8), (0, 0), 1.2)[..., 1]
    near = (cv2.dilate(mask, np.ones((9, 9), np.uint8)) > 0) & (mask == 0)
    ys, xs = np.nonzero(mask)
    box = max(0, ys.min() - 40), min(mask.shape[0], ys.max() + 40), max(0, xs.min() - 30), min(mask.shape[1], xs.max() + 30)
    out = mask > 0
    w = cv2.GaussianBlur((~out).astype(np.float32), (0, 0), 5) + 1e-4
    yy, xx = np.mgrid[:rgb.shape[0], :rgb.shape[1]].astype(np.float32)
    best = None
    for c in clean:
        flow = cv2.calcOpticalFlowFarneback(grey(fill), grey(c), None, 0.5, 4, 21, 4, 7, 1.5, 0)
        flow = np.dstack([np.where(out, cv2.GaussianBlur(flow[..., i] * ~out, (0, 0), 5) / w, flow[..., i]) for i in (0, 1)])
        for f in (flow, shift(rgb, c, mask, box, grey)):
            if f is None:
                continue
            got = cv2.remap(c.astype(np.float32), xx + f[..., 0].astype(np.float32), yy + f[..., 1].astype(np.float32),
                            cv2.INTER_NEAREST, borderMode=cv2.BORDER_REPLICATE)
            diff = rgb - got
            same = (~out & ~name).astype(np.float32)
            off = cv2.GaussianBlur(diff * same[..., None], (0, 0), 5) / (cv2.GaussianBlur(same, (0, 0), 5) + 1e-2)[..., None]
            score = np.abs(diff - off)[near].mean()
            if best is None or score < best[0]:
                best = score, np.where(out[..., None], got + np.clip(off, -60, 60), rgb), np.abs(diff).mean(2)
    got, miss = best[1], best[2]
    n, lab = cv2.connectedComponents(mask, connectivity=8)
    for i in range(1, n):
        part = (lab == i).astype(np.uint8)
        rim = (cv2.dilate(part, np.ones((7, 7), np.uint8)) > 0) & ~out
        if rim.any() and miss[rim].mean() > 45 and rgb[rim].mean(1).std() < miss[rim].mean():
            got = np.where(part[..., None] > 0, fill, got)
    return got


def overlay(film, spec, target, root):
    name, first, last, full, box, (x, y, size, anchor), style = spec
    h = film.g.h
    plate = style.get('plate')      # the same shot without the caption, where white stands on white
    old = np.zeros((h, W), np.float32) if plate else coverage(film, box, full)
    if plate:
        x0, y0, x1, y1 = box
        a = film.rgb(full[0])
        step = h // a.shape[0]
        old[y0:y1, x0:x1] = (np.abs(a - film.rgb(plate)).max(2) > 28).repeat(step, 0)[y0:y1, x0:x1]
    c = Canvas(root, h)
    c.text(target, x, y, size, style.get('font', SANS), style.get('weight', 600), anchor + 's', style.get('spacing', 1))
    new = np.clip(c.at() * 1.15, 0, 1)
    colour = np.float32([232, 232, 232]) if plate else np.median(np.concatenate([film.rgb(k)[old[::h // film.frames[k][2].shape[0]] > 0.95] for k in full]), 0)
    palette = film.used(range(first, last + 1, 4))
    clean_frames = {}
    for j in style.get('clean', ()):
        clean_frames.setdefault(film.frames[j][2].shape[0], []).append(film.rgb(j))
    differs = None
    for k in range(full[0], full[1] + 1, 3) if clean_frames else ():     # other lettering: differs from the clean shot in every frame
        a = film.rgb(k)
        for c in clean_frames.get(a.shape[0], ()):
            d = np.abs(a - c).max(2).repeat(h // a.shape[0], 0)
            differs = d if differs is None else np.minimum(differs, d)
    if clean_frames:
        other = cv2.dilate((differs > 40).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    level = []
    for k in range(first, last + 1):
        _, pal, _ = film.frames[k]
        idx = film.picture(k)
        step = h // idx.shape[0]
        rgb = rgb_of(pal, idx)
        o, n = old[::step], new.reshape(-1, step, W).mean(1)
        mask = cv2.dilate((o > 0.12).astype(np.uint8), np.ones((5, 5) if style.get('clean') else (3, 3), np.uint8))
        fill = cv2.inpaint(np.clip(rgb, 0, 255).astype(np.uint8), mask, 3, cv2.INPAINT_TELEA).astype(np.float32)
        if plate:
            clean = film.rgb(plate)
            fill = np.where(mask[..., None] > 0, clean, rgb)
            a = float(np.abs(rgb - clean)[o > 0].mean() > 0.6 * np.abs(film.rgb(full[0]) - clean)[o > 0].mean())
        else:
            if style.get('clean'):
                fill = carry(rgb, fill, mask, clean_frames[idx.shape[0]], other[::step])
            a = strength(rgb, fill, o > 0.9, colour)
        level.append(a)
        if a < 0.03:
            continue
        want = np.where(mask[..., None] > 0, fill, rgb)
        shade = style.get('shade', 0.55)     # thin dark edge, so the strokes hold on a bright ground
        edge = np.clip(cv2.GaussianBlur(n, (0, 0), 1.0) * 1.6, 0, 1)
        want = want * (1 - (edge * a * shade)[..., None])
        want = want * (1 - (n * a)[..., None]) + colour * (n * a)[..., None]
        ys, xs, v = quantize(want, (mask > 0) | (edge > 0.04), pal, palette, 12)
        out = idx.copy()
        out[ys, xs] = v
        film.put(k, out)
    print(name, 'strokes', int((old > 0.9).sum()), 'strength', ' '.join('%.2f' % v for v in level[::6]))


def captions(film, name, tr, root):
    for spec in CAPTIONS[name]:
        overlay(film, spec, tr['%s/%s' % (name, spec[0])], root)


CAPTIONS['MOVIE'] = [
    ('presents', 12, 130, (40, 110), (97, 321, 231, 348), (328, 347, 34, 'm'), dict(font=SERIF, weight=800, spacing=16, shade=0)),
    ('subtitle', 145, 224, (165, 212), (20, 286, 301, 316), (320, 313, 30, 'm'), dict(weight=500, spacing=10, shade=0)),
    ('programmer', 249, 292, (252, 290), (146, 331, 306, 368), (610, 364, 34, 'r'), dict(clean=(244, 248))),
    ('production-designer', 870, 885, (871, 884), (10, 310, 271, 356), (24, 345, 34, 'l'), dict(clean=(864, 868))),
    ('artist', 1241, 1289, (1247, 1287), (215, 320, 311, 362), (616, 351, 34, 'r'), dict(shade=0.8, plate=1234)),
    ('producer', 1324, 1368, (1326, 1366), (10, 310, 128, 356), (22, 345, 34, 'l'), dict(clean=(1318, 1323))),
    ('sound-designer', 1581, 1626, (1583, 1624), (11, 324, 213, 369), (26, 358, 34, 'l'), dict(clean=(1576, 1580))),
    ('production-manager', 2195, 2239, (2203, 2234), (10, 310, 271, 351), (22, 342, 34, 'l'), dict(clean=(2190, 2194))),
    ('adam', 2561, 2605, (2563, 2603), (9, 319, 194, 362), (22, 353, 34, 'l'), dict(clean=(2556, 2560))),
    ('props', 2803, 2847, (2805, 2840), (114, 313, 311, 349), (616, 345, 34, 'r'), dict(clean=(2798, 2802, 2848, 2852))),
    ('director', 3230, 3275, (3232, 3273), (9, 322, 110, 362), (20, 355, 34, 'l'), dict(clean=(3225, 3229))),
    ('effects', 3778, 3822, (3779, 3820), (9, 318, 182, 358), (22, 349, 34, 'l'), dict(clean=(3773, 3777))),
    ('producer-bls', 3909, 3952, (3911, 3950), (14, 292, 132, 331), (30, 325, 34, 'l'), dict(clean=(3904, 3908))),
]


def association(film, target, root):
    """The line in MOVIE that shrinks at a steady rate in front of the clouds."""
    ref = 2068
    h = film.g.h
    v = film.rgb(ref).mean(2)
    v = v.repeat(h // v.shape[0], 0)
    v[:190] = v[225:] = 0
    old = np.clip((v - 24) / 120, 0, 1)
    c = Canvas(root, h)
    c.text(target, 312, 218, 30, SERIF, 700, 'ms')
    for k in range(2046, 2109):
        s = (232 - 2.64 * (k - 2070)) / (232 - 2.64 * (ref - 2070))
        _, pal, idx = film.frames[k]
        step = h // idx.shape[0]
        rgb = rgb_of(pal, idx)
        cx, cy = 155.8, 208.0
        o = cv2.warpAffine(old, np.float32([[s, 0, cx * (1 - s)], [0, s, cy * (1 - s)]]), (W, h))[::step]
        n = np.clip(c.at(s, cx, cy).reshape(-1, step, W).mean(1) * 1.2, 0, 1)
        mask = cv2.dilate((o > 0.1).astype(np.uint8), np.ones((3, 5), np.uint8))
        fill = cv2.inpaint(np.clip(rgb, 0, 255).astype(np.uint8), mask, 3, cv2.INPAINT_TELEA).astype(np.float32)
        colour = np.float32([232, 232, 232])
        core = o > 0.8
        a = strength(rgb, fill, core, colour)
        if fill[core].mean() > 205:         # white on white: the old line cannot be measured
            a = min(1.0, max(0.0, (k - 2045) / 5 if k < 2070 else (2109 - k) / 5))
        a = max(a, 0.9 if 2050 <= k <= 2104 else 0)
        want = fill * (1 - (n * a)[..., None]) + colour * (n * a)[..., None]
        ys, xs, q = quantize(np.where((mask > 0)[..., None] | (n > 0.04)[..., None], want, rgb),
                             (mask > 0) | (n > 0.04), pal, np.unique(idx), 12)
        out = idx.copy()
        out[ys, xs] = q
        film.put(k, out)
