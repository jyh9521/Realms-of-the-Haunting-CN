"""Redraw lettering in the turning close-up clips of DBASE300.DAT.

python tools/closeups.py <DBASE300.DAT> <closeups.json> <font dir> <out dir>
writes <out>/<offset>.gdv (complete clip) and <out>/preview/<offset>.png.

Each lettered face is tracked through the clip: a rough outline per frame (QUADS)
is refined against the reference frame. The letters are removed pixel by pixel,
either by continuing the surrounding grain of the same face (books) or by the
paper reconstruction in page_clean.py, then the Chinese is projected onto the
face with the light of that frame.
"""
import hashlib
import json
import os
import struct
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
import gdv  # noqa: E402
import page_clean  # noqa: E402

FONTS = {'pen': 'longcang/LongCang-Regular.ttf', 'brush': 'mashanzheng/MaShanZheng-Regular.ttf',
         'print': 'notoserifsc/NotoSerifSC-wght.ttf'}
SS = 8


def turned(box, frames, pal):
    """Outlines of a flat sheet that only turns, one full turn per clip.

    The clips were drawn for 320x200 screens, whose pixels are 1.2 times as high as wide.
    """
    s = np.diag([1, 1.2, 1])
    x0, y0, x1, y1 = box
    p = np.float32([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    g = [cv2.GaussianBlur(pal[f].astype(np.float32).mean(2), (0, 0), 1.2) for f in frames]
    h, w = g[0].shape
    out = {}
    for k, t in enumerate(g):
        best = None
        t = t / np.linalg.norm(t)
        for turn in np.arange(-20, 21, 1.0):
            m = np.vstack([cv2.getRotationMatrix2D((w / 2, h * 0.6), -(360 * k / len(g) + turn), 1), [0, 0, 1]])
            m = (np.linalg.inv(s) @ m @ s)[:2]
            # every shift at once: correlation with the turned sheet
            r = cv2.warpAffine(g[0], m, (w, h))
            v = cv2.matchTemplate(cv2.copyMakeBorder(t, 8, 8, 8, 8, cv2.BORDER_CONSTANT), r / np.linalg.norm(r), cv2.TM_CCORR)
            _, top, _, at = cv2.minMaxLoc(v)
            if best is None or top > best[0]:
                m[:, 2] += at[0] - 8, at[1] - 8
                best = top, m
        out[k] = cv2.transform(p[None], best[1])[0]
    return out


# ref: reference frame; find: boxes holding the letters; shift: where matching bare grain lies;
# text: (line, font, size, weight, x centre, y centre, vertical) in reference frame pixels
FACES = {
    0x843C4: [dict(ref=0, find=[(12, 24, 88, 46)], rel='bright', shift=(0, 56), ink=96, quads={
        0: [(2, 14), (102, 14), (95, 118), (8, 119)], 1: [(3.5, 10), (102, 18), (94, 124), (9.5, 112)],
        2: [(9.5, 8), (96, 20), (87, 129), (14, 106)], 3: [(18.5, 5), (83, 22), (77, 133), (22, 101)],
        4: [(30, 2.5), (66, 27), (62, 136), (33, 97)], 16: [(46, 24), (69, 3), (66, 98), (45, 137)],
        17: [(30, 23), (81, 4), (77, 101), (32, 134)], 18: [(16, 17), (92, 6), (86, 106), (20, 130)],
        19: [(6, 14), (99, 8.5), (92, 114), (12, 125)]},
        text=[(0, 'brush', 19, None, 51, 35, 0)])],
    0xB8404: [dict(ref=0, find=[(29, 33, 106, 69)], rel='red', shift=(0, 40), ink=90, quads={
        0: [(4, 20), (119, 19), (115, 116), (9, 116)], 1: [(7, 14), (121, 23.5), (114, 124), (10, 108)],
        2: [(15, 11), (113, 28), (106, 131), (16, 104)], 3: [(23, 8), (95, 34), (91, 133), (25, 100)],
        4: [(37, 6), (76, 36), (73, 134), (39, 95)], 16: [(56, 34), (86, 6), (84, 96), (57, 135)],
        17: [(43, 32), (98, 7), (94, 101), (44, 131)], 18: [(27, 28.5), (107, 10), (101, 106), (31, 129)],
        19: [(11, 22), (115, 15), (110, 116), (15, 125)]},
        text=[(0, 'print', 15, 900, 67, 43, 0), (1, 'print', 10, 800, 67, 61, 0)]),
        dict(ref=15, find=[(48, 44, 76, 120)], rel='red', shift=None, ink=90, quads={
        15: [(49, 36), (79, 36), (77, 136), (50.5, 136)], 14: [(70, 35), (98, 34), (93, 136), (68, 133)],
        13: [(83, 30), (109, 28), (103, 126), (84, 133)], 12: [(101, 27), (118, 23), (115, 118), (100, 130)],
        16: [(30, 32), (56, 34), (57, 136), (33.5, 135)], 17: [(14, 28), (41, 33), (43, 133), (19, 123)],
        18: [(7, 24), (26, 29), (30, 131), (12, 113)]},
        text=[(0, 'print', 13, 900, 68, 80, 1), (1, 'print', 8.5, 800, 55.5, 80, 1)])],
    0xC: [dict(ref=20, find=[(39, 25, 99, 42)], rel='dark', shift=(0, 92), ink=6, quads={
        20: [(24, 23), (115, 23), (124, 138), (16, 138)],
        8: [(39, 137), (21, 108), (119, 53), (167.5, 59)], 9: [(14, 127), (7, 78), (115, 52), (152, 90.5)],
        10: [(8, 105), (14, 47), (120, 47), (126, 105)], 11: [(3, 88.5), (32, 37), (130, 62), (115, 117)],
        12: [(3, 73.5), (47.5, 31), (134.5, 77), (93.5, 126)], 13: [(9, 58.5), (66, 28.5), (132.5, 92), (75, 130)],
        14: [(19, 45), (86, 29.5), (124, 108.5), (52, 129)], 15: [(33, 34), (105, 34), (111, 123), (28, 123)],
        16: [(33, 33), (105, 33), (112, 124.5), (27, 124.5)], 17: [(31, 31.5), (106.5, 31.5), (114, 126.5), (25, 126.5)],
        18: [(29, 29), (109, 29), (116.5, 129), (22.5, 129)], 19: [(27, 27), (111, 27), (120, 133), (19.5, 133)]},
        text=[(0, 'brush', 10.5, None, 70.5, 33, 0)])],
    0xF73CD4: [dict(ref=0, find=[(57, 18, 143, 32), (57, 36, 143, 45)], rel='dark', shift=None, ink=6,
        quads=(57, 15, 143, 110),
        text=[(0, 'print', 10.2, 800, 100, 25.5, 0), (1, 'print', 8, 600, 100, 40, 0)])],
}


def lettering(lines, spec, shape, root):
    """Coverage of the Chinese text in the reference frame, SS times enlarged."""
    h, w = shape
    im = Image.new('L', (w * SS, h * SS))
    d = ImageDraw.Draw(im)
    for n, font, size, weight, cx, cy, vert in spec:
        f = ImageFont.truetype(os.path.join(root, FONTS[font]), round(size * SS))
        if font == 'print':
            f.set_variation_by_axes([weight])
        t = lines[n]
        if vert:
            for i, c in enumerate(t):
                d.text((cx * SS, (cy + (i - (len(t) - 1) / 2) * size) * SS), c, fill=255, font=f, anchor='mm')
        else:
            d.text((cx * SS, cy * SS), t, fill=255, font=f, anchor='mm')
    return np.asarray(im, np.float32) / 255


def track(ref, img, q0, q1):
    """Homography from the reference frame to this frame, and the correlation reached."""
    mask = np.zeros(ref.shape, np.uint8)
    cv2.fillConvexPoly(mask, np.int32(np.round(q0)), 255)
    mask = cv2.erode(mask, np.ones((3, 3), np.uint8))
    q0, q1 = np.float32(q0), np.float32(q1)
    best = cv2.getPerspectiveTransform(q0, q1), 0
    mid = q1.mean(0)
    for turn in (0, -6, 6, -12, 12, -18, 18):
        a = np.radians(turn)
        q = (q1 - mid) @ np.float32([(np.cos(a), np.sin(a)), (-np.sin(a), np.cos(a))]) + mid
        h, cc = cv2.getPerspectiveTransform(q0, np.float32(q)).astype(np.float32), 0
        for sigma in (3, 1.5, 0.6):
            x, y = (cv2.GaussianBlur(v, (0, 0), sigma) for v in (ref, img))
            try:
                cc, h = cv2.findTransformECC(x, y, h, cv2.MOTION_HOMOGRAPHY,
                                             (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6), mask, 1)
            except cv2.error:
                break
        else:
            p = cv2.perspectiveTransform(q0[None], h)[0]
            if cc > best[1] and np.abs(p - q).max() < 9:
                best = h.astype(float), cc
    return best


def letters(rgb, boxes, rel, k=None):
    v = rgb.astype(np.float32)
    if rel == 'red':
        s = v[..., 0] - v[..., 2]
        m = s > 28
    else:
        g = cv2.GaussianBlur(v.mean(2), (0, 0), 0.6)
        bg = cv2.GaussianBlur(cv2.medianBlur(g.astype(np.uint8), 15).astype(np.float32), (0, 0), 2)
        m = g > bg * 1.12 + 4
        if rel == 'dark':
            bg = cv2.GaussianBlur(cv2.morphologyEx(cv2.GaussianBlur(v.mean(2), (0, 0), 1), cv2.MORPH_CLOSE, np.ones((11, 11), np.uint8)), (0, 0), 1.5)
            m = g < bg * 0.86 - 1
    b = np.zeros(m.shape, bool)
    for x0, y0, x1, y1 in boxes:
        b[y0:y1, x0:x1] = True
    return m & b


def build(data, lines, faces, root):
    clip = gdv.Gdv(data)
    pal = np.minimum(255, np.frombuffer(clip.palette, np.uint8).reshape(256, 3).astype(int) * 4).astype(np.uint8)
    frames = [np.frombuffer(b, np.uint8).reshape(h, w).copy() for _, _, b, w, h in clip.decode()]
    new = [f.copy() for f in frames]
    notes = []
    for face in faces:
        ref = frames[face['ref']]
        if isinstance(face['quads'], tuple):
            face = dict(face, quads=turned(face['quads'], frames, pal))
        rgb = pal[ref]
        grey = lambda f: cv2.GaussianBlur(pal[f].astype(np.float32) @ np.float32([.5, .3, .2]), (0, 0), 0.8)
        m = cv2.dilate(letters(rgb, face['find'], face['rel']).astype(np.uint8), np.ones((3, 3), np.uint8))
        cov = lettering(lines, face['text'], ref.shape, root)
        q0 = face['quads'][face['ref']]
        for k, q in sorted(face['quads'].items()):
            f, out = frames[k], new[k]
            h, w = f.shape
            H, cc = (np.eye(3), 1) if k == face['ref'] else track(grey(ref), grey(f), q0, q)
            notes.append('%d:%.2f' % (k, cc))
            up = np.diag([SS, SS, 1.0])
            mk = cv2.warpPerspective(m * 255, H, (w, h), flags=cv2.INTER_LINEAR) > 70
            box = np.zeros((h, w), np.uint8)
            for x0, y0, x1, y1 in face['find']:
                p = cv2.perspectiveTransform(np.float32([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]), H)[0]
                cv2.fillConvexPoly(box, np.int32(np.round(p)), 1)
            old = pal[f].astype(np.float32)
            lit = f > 0
            if face['rel'] != 'red':
                mk |= letters(pal[f], [(0, 0, w, h)], face['rel']) & (box > 0) & (cv2.dilate(mk.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
            else:
                mk = cv2.dilate((letters(pal[f], [(0, 0, w, h)], 'red') & (cv2.dilate(box, np.ones((5, 5), np.uint8)) > 0)).astype(np.uint8),
                                np.ones((3, 3), np.uint8)) > 0
            mk &= lit
            if face['shift']:
                ys, xs = np.nonzero(mk)
                p = cv2.perspectiveTransform(np.float32(np.stack([xs, ys], 1))[None], np.linalg.inv(H))
                s = cv2.perspectiveTransform((p + np.float32(face['shift'])).astype(np.float32), H)[0]
                sx, sy = np.clip(np.round(s[:, 0]).astype(int), 0, w - 1), np.clip(np.round(s[:, 1]).astype(int), 0, h - 1)
                # keep the light of the place being repaired
                t0 = cv2.GaussianBlur(np.where(mk, 0, old.mean(2)), (0, 0), 5) / np.maximum(cv2.GaussianBlur((~mk & lit).astype(np.float32), (0, 0), 5), .05)
                t1 = cv2.GaussianBlur(old.mean(2) * lit, (0, 0), 5) / np.maximum(cv2.GaussianBlur(lit.astype(np.float32), (0, 0), 5), .05)
                want = old[sy, sx] * np.clip(t0[ys, xs] / np.maximum(t1[sy, sx], 1), .6, 1.5)[:, None]
                cand = np.unique(f[lit & ~mk])
                out[ys, xs] = cand[((want[:, None] - pal[cand][None].astype(np.float32)) ** 2).sum(2).argmin(1)]
            elif face['rel'] == 'red':
                ys, xs = np.nonzero(mk)
                cand = np.nonzero(lit & ~mk & (cv2.dilate(mk.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0))
                if len(cand[0]):
                    r = np.random.default_rng(k).integers(0, len(cand[0]), len(ys))
                    out[ys, xs] = f[cand[0][r], cand[1][r]]
            else:
                out[:] = page_clean.rebuild(f, pal, mk, penalty=0)
            # the Chinese, lit like the face it lies on
            c = cv2.resize(cv2.warpPerspective(cov, np.diag([4, 4, 1.0]) @ H @ np.linalg.inv(up), (w * 4, h * 4)), (w, h), interpolation=cv2.INTER_AREA)
            c = np.clip(c * (1.5 if face['rel'] == 'dark' else 1.25), 0, 1) * lit
            core = mk & (letters(pal[f], [(0, 0, w, h)], face['rel']))
            if not core.any():
                continue
            lum = old.sum(2)[core]
            tone = old[core][lum >= np.percentile(lum, 70)].mean(0) if face['rel'] != 'dark' else old[core][lum <= np.percentile(lum, 12)].mean(0)
            paper = pal[out].astype(np.float32)
            want = paper * (1 - c[..., None]) + tone * c[..., None]
            sel = c > .12
            used = np.unique(f[lit])
            out[sel] = used[((want[sel][:, None] - pal[used][None].astype(np.float32)) ** 2).sum(2).argmin(1)]
    # every picture is re-encoded; the first one refers to nothing before it
    prev = bytes(255 - v for v in new[0].tobytes())
    for k, f in enumerate(new):
        cur = f.tobytes()
        clip.packets[k][1:] = [5, gdv.encode5(prev, cur)]
        prev = cur
    made = clip.to_bytes()
    got = [b for _, _, b, _, _ in gdv.Gdv(made).decode()]
    if got != [f.tobytes() for f in new]:
        raise SystemExit('re-encoded clip differs')
    return made, frames, new, pal, notes


def main():
    d3 = open(sys.argv[1], 'rb').read()
    units = json.load(open(sys.argv[2], encoding='utf-8'))['closeups']
    root, dst = sys.argv[3:5]
    os.makedirs(os.path.join(dst, 'preview'), exist_ok=True)
    for u in units:
        if u['disposition'] != 'translated':
            continue
        o = int(u['id'].split(':')[1], 16)
        size = struct.unpack_from('<I', d3, o - 4)[0]
        data = d3[o:o + size]
        if hashlib.sha256(data).hexdigest() != u['image_sha256']:
            raise SystemExit('%X: source clip differs' % o)
        made, old, new, pal, notes = build(data, u['target'].split('\n'), FACES[o], root)
        open('%s/%07X.gdv' % (dst, o), 'wb').write(made)
        rows = [np.hstack([pal[a], pal[b]]) for a, b in zip(old, new) if (a != b).any()]
        n = 3
        while len(rows) % n:
            rows.append(np.zeros_like(rows[0]))
        Image.fromarray(np.vstack([np.hstack(rows[i:i + n]) for i in range(0, len(rows), n)])).save('%s/preview/%07X.png' % (dst, o))
        print('%07X %d -> %d bytes, largest packet %d, tracking %s' % (o, size, len(made), max(len(p[2]) for p in gdv.Gdv(made).packets), ' '.join(notes)))


if __name__ == '__main__':
    main()
