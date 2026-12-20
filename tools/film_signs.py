"""Lettering on objects inside the films: card, ward signs, door, taxi.

An object is described once, in the frame where it is seen best. Its outline is
then followed through the shot, the old strokes are filled from the material
around them and the new lettering is laid on with the same perspective.
All outlines use the 640-wide canvas (square pixels).
"""
import os

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from film_base import HAND, SANS, quantize, rgb_of

CW, CH = 640, 280


def canvas(film, k):
    """Frame k as a 640 x 280 colour picture."""
    return cv2.resize(film.rgb(k), (CW, CH), interpolation=cv2.INTER_LINEAR)


def grey(a, sigma):
    return cv2.GaussianBlur(a.mean(2), (0, 0), sigma).astype(np.float32)


def moved(a, b, outline):
    """Homography of the surface inside `outline` between two neighbouring frames, from corner points."""
    a, b = (np.clip(x.mean(2), 0, 255).astype(np.uint8) for x in (a, b))
    mask = np.zeros((CH, CW), np.uint8)
    cv2.fillPoly(mask, [np.int32(outline)], 255)
    p = cv2.goodFeaturesToTrack(a, 400, 0.01, 4, mask=mask)
    if p is None or len(p) < 12:
        return None
    q, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, p, None, winSize=(21, 21), maxLevel=4)
    back, ok2, _ = cv2.calcOpticalFlowPyrLK(b, a, q, None, winSize=(21, 21), maxLevel=4)
    good = (ok & ok2).ravel().astype(bool) & (np.abs(back - p).reshape(-1, 2).max(1) < 1)
    h, _ = cv2.findHomography(p[good], q[good], cv2.RANSAC, 1.5)
    return h.astype(np.float32)


def track(film, ref, quad, frames, motion=cv2.MOTION_HOMOGRAPHY, sigma=1.5, region=None, leap=14, flow=False):
    """Transforms that take points of frame `ref` to every other frame."""
    area = np.int32(quad if region is None else region)
    region = np.zeros((CH, CW), np.uint8)
    cv2.fillPoly(region, [area], 1)
    base = grey(canvas(film, ref), sigma)
    held = []
    found = {ref: np.eye(3, dtype=np.float32)}
    for direction in (1, -1):
        m = step = np.eye(3, dtype=np.float32)
        k = ref + direction
        while k in frames:
            target = grey(canvas(film, k), sigma)
            inside = cv2.warpPerspective(np.ones((CH, CW), np.uint8), m, (CW, CH), flags=cv2.WARP_INVERSE_MAP)
            best = None
            guesses = [step @ m, m]
            if flow:
                shift = moved(canvas(film, k - direction), canvas(film, k), cv2.perspectiveTransform(
                    np.float32(area)[None], m)[0])
                guesses = [(step if shift is None else shift) @ m]
                outline = np.float32(quad)[None]
                if k != ref + direction and np.abs(cv2.perspectiveTransform(outline, guesses[0]) - cv2.perspectiveTransform(
                        outline, step @ m)).max() > leap:
                    guesses = [step @ m]
            for guess in guesses:
                w = guess if motion == cv2.MOTION_HOMOGRAPHY else guess[:2]
                try:
                    r, w = cv2.findTransformECC(base, target, np.float32(w), motion,
                                                (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 200, 1e-6),
                                                region * inside, 3)
                except cv2.error:
                    continue
                w = np.vstack([w, [0, 0, 1]]).astype(np.float32) if w.shape[0] == 2 else w
                corners = np.float32(quad)[None]
                jump = np.abs(cv2.perspectiveTransform(corners, w) - cv2.perspectiveTransform(corners, guesses[0])).max()
                if jump < leap and (best is None or r > best[0]):
                    best = r, w
            if best is None or best[0] < 0.5:
                held.append(k)      # blurred or flashing: carry on with the last movement
                if flow:
                    step = guesses[0] @ np.linalg.inv(m)
                step = step if flow or len(held) < 3 else np.eye(3, dtype=np.float32)
                m = step @ m
            else:
                step = best[1] @ np.linalg.inv(m)
                m = best[1]
            found[k] = m
            k += direction
    if held:
        print('not measured:', held)
    return found


def follow(film, ref, outline, frames, sigma=1.5):
    """Like `track`, for an object that only shifts and turns a little: every frame is searched on its own."""
    base = grey(canvas(film, ref), sigma)
    region = np.zeros((CH, CW), np.uint8)
    cv2.fillPoly(region, [np.int32(outline)], 1)
    (x0, y0), (x1, y1) = np.min(outline, 0), np.max(outline, 0)
    found = {}
    for k in frames:
        target = grey(canvas(film, k), sigma)
        r = cv2.matchTemplate(cv2.copyMakeBorder(target, 60, 60, 60, 60, cv2.BORDER_REPLICATE), base[y0:y1, x0:x1],
                              cv2.TM_CCOEFF_NORMED, mask=region[y0:y1, x0:x1].astype(np.float32))
        r[~np.isfinite(r)] = -1
        x, y = cv2.minMaxLoc(r)[3]
        m = np.float32([[1, 0, x - 60 - x0], [0, 1, y - 60 - y0]])
        _, m = cv2.findTransformECC(base, target, m, cv2.MOTION_AFFINE,
                                    (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 300, 1e-6), region, 3)
        found[k] = np.vstack([m, [0, 0, 1]]).astype(np.float32)
    return found


SS = 4


def lettering(root, text, font, origin, along, up, weight=None, em=160, spacing=0.0):
    """Coverage of a line of text at SS times the canvas size.

    `along` is the way of one character on the canvas, `up` its height.
    """
    f = ImageFont.truetype(os.path.join(root, font), em)
    if weight:
        f.set_variation_by_axes([weight])
    adv = [f.getlength(c) + spacing * em for c in text]
    im = Image.new('L', (int(sum(adv)) + em, 2 * em))
    d, x = ImageDraw.Draw(im), em / 4
    for c, a in zip(text, adv):
        if c == '·' and f.getmask(c).getbbox() is None:     # not in the handwriting font
            r = em * 0.07
            d.ellipse((x + a / 2 - r, 1.03 * em - r, x + a / 2 + r, 1.03 * em + r), fill=255)
        else:
            d.text((x, 1.4 * em), c, fill=255, font=f, anchor='ls')
        x += a
    o, u, v = (np.float64(p) * SS for p in (origin, along, up))
    m = np.array([[u[0] / em, -v[0] / em, 0], [u[1] / em, -v[1] / em, 0]])
    m[:, 2] = o - m[:, :2] @ [em / 4, 1.4 * em]
    a = cv2.GaussianBlur(np.asarray(im, np.float32) / 255, (0, 0), max(0.1, em / np.hypot(*v) / 2.5))
    return cv2.warpAffine(a, m, (CW * SS, CH * SS), flags=cv2.INTER_LINEAR)


def polygon(points):
    m = np.zeros((CH, CW), np.uint8)
    cv2.fillPoly(m, [np.int32(points)], 1)
    return m > 0


def dark_strokes(a, area, depth, size=25):
    """Thin marks that are darker than the surface around them."""
    v = cv2.GaussianBlur(a.mean(2), (0, 0), 0.8)
    hat = cv2.morphologyEx(v, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size // 2 | 1)))
    n, label, stat, _ = cv2.connectedComponentsWithStats(((hat > depth) & area).astype(np.uint8))
    return np.isin(label, 1 + np.nonzero(stat[1:, 4] >= size)[0])


def place(film, k, m, marks, layers, area, level=None, grow=(5, 3), offset=None, gain=(0.0, 1.6), grain=0, paper=False, dark=None, clean=None):
    """Take `marks` out of frame k and lay `layers` on; everything is given in the reference frame."""
    _, pal, _ = film.frames[k]
    idx = film.picture(k)
    h = idx.shape[0]
    rgb = rgb_of(pal, idx)
    small = np.float32(np.diag([0.5, h / CH, 1]))
    warp = lambda a, s=1: cv2.warpPerspective(a, small @ m @ np.diag([1 / s, 1 / s, 1]).astype(np.float32),
                                              (320, h), flags=cv2.INTER_AREA if s == 1 else cv2.INTER_LINEAR)
    old = cv2.warpPerspective(cv2.dilate(marks.astype(np.uint8), np.ones((grow[1], grow[0]), np.uint8)).astype(np.float32),
                              small @ m, (320, h), flags=cv2.INTER_LINEAR) > 0.25
    if offset is None:
        fill = cv2.inpaint(np.clip(rgb, 0, 255).astype(np.uint8), old.astype(np.uint8), 3, cv2.INPAINT_TELEA).astype(np.float32)
    else:       # the same material a little further along the grain
        t = small @ m
        yy, xx = np.mgrid[:h, :320].astype(np.float32)
        p = cv2.perspectiveTransform(np.dstack([xx, yy]), np.linalg.inv(t))
        p = cv2.perspectiveTransform(p + np.float32(offset), t)
        got = cv2.remap(rgb, p[..., 0], p[..., 1], cv2.INTER_NEAREST, borderMode=cv2.BORDER_REFLECT)
        fill = np.where(old[..., None], got, rgb)
    surface = warp(area.astype(np.float32)) > 0.9
    surface &= ~old
    if dark is not None:        # unlit background behind the notice
        hole = old & (warp(dark.astype(np.float32)) > 0.3)
        fill[hole] = np.percentile(rgb[(warp(dark.astype(np.float32)) > 0.9) & ~old], 30, axis=0)
    if paper:       # a narrow strip: use only the strip itself, not the frame around it
        sure = surface & (rgb.mean(2) > np.percentile(rgb[surface].mean(1), 40) if clean is None else rgb.min(2) >= clean)
        if clean is not None:
            surface = sure
        sure = sure.astype(np.float32)
        reach = 8 if clean is None else 24
        near = cv2.GaussianBlur(sure, (0, 0), reach)
        soft = np.dstack([cv2.GaussianBlur(rgb[..., i] * sure, (0, 0), reach) for i in range(3)]) / np.maximum(near, 1e-6)[..., None]
        old &= warp(area.astype(np.float32)) > 0.5
        fill = np.where(old[..., None], soft, rgb)
        if clean is None:       # carry the veins of the paper through, without the holder around it
            outside = warp(area.astype(np.float32)) <= 0.9
            veins = np.where((outside & ~old)[..., None], soft, rgb)
            veins = cv2.inpaint(np.clip(veins, 0, 255).astype(np.uint8), old.astype(np.uint8), 3, cv2.INPAINT_NS)
            fill = np.where(old[..., None], veins.astype(np.float32), rgb)
    if grain and surface.sum() > 50:    # the fill is smooth: give it the texture of the surface
        fine = rgb - cv2.GaussianBlur(rgb, (0, 0), 2)
        pool = fine[surface & (np.abs(fine).max(2) < grain)]
        pick = np.random.default_rng(7).integers(0, len(pool), int(old.sum()))
        fill[old] += pool[pick]
    here = np.median(rgb[surface].mean(1)) if surface.sum() > 20 else None
    g = 1.0 if level is None or here is None else float(np.clip(here / level, *gain))
    out, touched = np.where(old[..., None], fill, rgb), old.copy()
    for cov, colour in layers:
        blur = cv2.GaussianBlur(cov, (0, 0), SS * 0.45)
        c = np.clip(warp(blur, SS) * 1.1, 0, 1)
        if clean is not None:       # the palette has no pale red: a faint edge would turn grey
            c = np.clip((c - 0.2) / 0.8, 0, 1)
        out = out * (1 - c[..., None]) + np.float32(colour) * g * c[..., None]
        touched |= c > 0.05
    ys, xs, v = quantize(np.clip(out, 0, 255), touched, pal, film.palette, 12)
    new = idx.copy()
    new[ys, xs] = v
    film.put(k, new)


def surface_level(film, ref, area, marks):
    return float(np.median(canvas(film, ref).mean(2)[area & ~cv2.dilate(marks.astype(np.uint8), np.ones((5, 5))).astype(bool)]))


# ---- GAUL01: the card ----
def card(film, text, root):
    film.palette = film.used(range(700, 840, 6))
    ink = (34, 34, 26)
    shots = [
        # reference, frames, area followed, writing, depth, text place
        (738, range(715, 744), [(350, 55), (460, 100), (425, 150), (320, 105)],
         [(372, 72), (440, 103), (428, 112), (400, 103), (366, 92)], 22, (366, 93), (13.2, 5.7), (6.5, -13)),
        (780, range(763, 796), [(185, 104), (340, 62), (520, 140), (385, 184)],
         [(236, 104), (285, 80), (340, 72), (345, 80), (302, 100), (262, 112)], 22, (256, 109), (15.5, -4.6), (-15, -7.5)),
        (800, range(795, 839), [(0, 100), (560, 20), (639, 20), (639, 270), (330, 270), (0, 225)],
         [(78, 160), (95, 124), (240, 106), (400, 66), (590, 22), (606, 50), (575, 120), (480, 138), (425, 157), (392, 160),
          (330, 186), (290, 190), (245, 205), (150, 213), (135, 200), (150, 172), (100, 182)],
         60, (110, 198), (74, -18), (-7, -80)),
    ]
    for ref, frames, outline, writing, depth, o, u, v in shots:
        path = follow(film, ref, outline, frames) if ref == 738 else track(film, ref, outline, frames, cv2.MOTION_AFFINE, leap=40)
        a = canvas(film, ref)
        area = polygon(writing)
        marks = dark_strokes(a, area, depth, 25 if ref == 800 else 11)
        layer = lettering(root, text, HAND, o, u, v)
        level = surface_level(film, ref, area, marks)
        for k, m in path.items():
            here = marks
            if ref == 800:      # the card shifts by a few pixels: add what this frame itself shows
                back = cv2.warpAffine(canvas(film, k), m[:2], (CW, CH), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
                here = marks | dark_strokes(back, area, 40, 25)
            place(film, k, m, here, [(layer, ink)], area, level, grow=(5, 5) if ref == 800 else (3, 3), gain=(0.5, 1.2), grain=40)
        print('card', ref, min(path), max(path), 'marks', int(marks.sum()))


# ---- EPILOGUE: ward signs, door ----
RED = (112, 4, 4)


def plate(film, k):
    """Corners of the red ward sign beside the door; the far end may be outside the picture."""
    a = canvas(film, k)
    m = (a[..., 0] > 1.9 * np.maximum(a[..., 1], a[..., 2]) + 6).astype(np.uint8)
    m[:, :400] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3)))
    m = cv2.morphologyEx(cv2.copyMakeBorder(m, 30, 30, 30, 30, cv2.BORDER_REPLICATE), cv2.MORPH_CLOSE,
                         np.ones((15, 35)))[30:-30, 30:-30]
    n, label, stat, _ = cv2.connectedComponentsWithStats(m)
    i = 1 + stat[1:, 4].argmax()
    m = label == i
    x0, y0, w, h = stat[i, :4]

    def line(p, v):
        p, v = np.float64(p), np.float64(v)
        keep = np.ones(len(p), bool)
        for _ in range(4):
            c = np.polyfit(p[keep], v[keep], 1)
            e = np.abs(np.polyval(c, p) - v)
            keep = e <= max(1.0, np.median(e) * 2)
        return c
    xs = np.arange(x0 + 4, min(x0 + w - 3, CW))
    top = line(xs, [np.nonzero(m[:, x])[0].min() for x in xs])
    low = line(xs, [np.nonzero(m[:, x])[0].max() + 1 for x in xs])
    rows = np.arange(y0 + max(3, h // 4), y0 + h - max(3, h // 4))
    left = line(rows, [np.nonzero(m[y])[0].min() for y in rows])
    tx = (left[0] * top[1] + left[1]) / (1 - left[0] * top[0])
    bx = (left[0] * low[1] + left[1]) / (1 - left[0] * low[0])
    return np.array([tx, np.polyval(top, tx), bx, np.polyval(low, bx), top[0], low[0]])


def ward_red(film, text, root):
    """The sign beside the door, seen while the camera moves in."""
    ks = np.arange(326, 405)
    raw = np.array([plate(film, k) for k in ks])
    t = (ks - 365) / 40
    fit = [np.polynomial.Polynomial.fit(t, raw[:, i], 7) for i in range(6)]
    flat = np.float32([[0, 0], [620, 0], [620, 100], [0, 100]])
    layer = np.zeros((100 * SS, 620 * SS), np.float32)
    f = ImageFont.truetype(os.path.join(root, SANS), 78 * SS)
    f.set_variation_by_axes([800])
    im = Image.new('L', (620 * SS, 100 * SS))
    ImageDraw.Draw(im).text((310 * SS, 50 * SS), text, fill=255, font=f, anchor='mm')
    layer = np.asarray(im, np.float32) / 255
    for k in range(321, 409):
        tx, ty, bx, by, s0, s1 = [float(p((min(max(k, 326), 408) - 365) / 40)) for p in fit]
        if k > 404:     # upper edge is above the picture
            e = [float(p.deriv()(1 - 1 / 40)) / 40 for p in fit]
            tx, ty, bx, by, s0, s1 = [float(p(1 - 1 / 40)) + d * (k - 404) for p, d in zip(fit, e)]
        width = (by - ty) * (6.05 + 0.011 * (k - 335))
        q = np.float32([[tx, ty], [tx + width, ty + s0 * width], [bx + width, by + s1 * width], [bx, by]])
        m = cv2.getPerspectiveTransform(flat, q)
        _, pal, _ = film.frames[k]
        idx = film.picture(k)
        h = idx.shape[0]
        small = np.float32(np.diag([0.5, h / CH, 1]))
        rgb = rgb_of(pal, idx)
        size = (320, h)
        inner = cv2.warpPerspective(np.pad(np.ones((90, 608), np.float32), ((5, 5), (6, 6))), small @ m, size) > 0.9
        white = inner & (rgb[..., 1] > 0.3 * np.percentile(rgb[..., 1][inner], 97))
        white = inner & cv2.dilate(white.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
        if white.sum() < 12:
            continue
        # the plate's own red, spread from the pixels between the letters
        sure = (inner & ~white).astype(np.float32)
        near = cv2.GaussianBlur(sure, (0, 0), 6)
        fill = np.dstack([cv2.GaussianBlur(rgb[..., i] * sure, (0, 0), 6) for i in range(3)]) / np.maximum(near, 1e-3)[..., None]
        level = np.percentile(rgb[inner].mean(1), 92)
        ink = rgb[inner & (rgb.mean(2) >= level)].mean(0)
        c = cv2.warpPerspective(cv2.GaussianBlur(layer, (0, 0), SS * 2.0), small @ m @ np.diag([1 / SS, 1 / SS, 1]), size)
        c = np.clip(c * 1.1, 0, 1)
        out = np.where(white[..., None], fill, rgb)
        out = out * (1 - c[..., None]) + ink * c[..., None]
        ys, xs, v = quantize(np.clip(out, 0, 255), white | (c > 0.05), pal, film.palette, 8)
        new = idx.copy()
        new[ys, xs] = v
        film.put(k, new)


def ward(film, text, name, opened, root):
    film.palette = film.used(list(range(330, 450, 5)) + list(range(880, 950, 6)))
    ward_red(film, text, root)
    # white signs behind the nurse
    for ref, frames, q, size in ((890, range(877, 904), [(60, 122), (243, 122), (243, 153), (60, 153)], 27),
                                 (940, range(931, 949), [(13, 159), (231, 159), (231, 196), (13, 196)], 32)):
        path = track(film, ref, [(q[0][0] - 12, q[0][1] - 10), (q[1][0] + 6, q[1][1] - 10), (q[2][0] + 6, q[2][1] + 8), (q[3][0] - 12, q[3][1] + 8)],
                     frames, cv2.MOTION_TRANSLATION)
        a = canvas(film, ref)
        area = polygon([(q[0][0] + 6, q[0][1] + 4), (q[1][0] - 7, q[1][1] + 4), (q[2][0] - 7, q[2][1] - 3), (q[3][0] + 6, q[3][1] - 3)])
        marks = area & (a[..., 1] < 235)
        wide = ImageFont.truetype(os.path.join(root, SANS), 200)
        wide.set_variation_by_axes([800])
        total = wide.getlength(text) / 200 * size
        x = (q[0][0] + q[1][0] - total) / 2
        y = (q[0][1] + q[2][1]) / 2 + size * 0.36
        layer = lettering(root, text, SANS, (x, y), (size, 0), (0, -size), 800)
        if ref == 940:      # this shot is slightly out of focus
            layer = cv2.GaussianBlur(layer, (0, 0), SS * 1.0)
        for k, m in path.items():
            place(film, k, m, marks, [(layer, RED)], area, None, grain=12, paper=True, clean=225)
        print('ward', ref, min(path), max(path))
    # name on the card in the holder, followed first: the door is one plane
    ref = 446
    tag = track(film, ref, [(24, 232), (352, 206), (352, 250), (24, 268)], range(404, 450),
                 region=[(10, 180), (420, 170), (420, 279), (10, 279)], leap=40, flow=True)
    # metal letters above the lock
    ref = 430
    outline = [(276, 74), (400, 70), (400, 140), (286, 142)]
    wood = [(276, 60), (430, 55), (430, 175), (310, 140), (276, 140)]
    path = track(film, ref, outline, range(340, ref + 1), region=wood)
    path.update(track(film, ref, outline, range(ref, 434), region=wood, leap=12, flow=True))
    for k in range(434, 438):       # the letters leave the picture
        path[k] = tag[k] @ np.linalg.inv(tag[433]) @ path[433]
    area = polygon([(288, 105), (340, 93), (386, 84), (394, 130), (352, 131), (340, 136), (292, 146)])
    a = cv2.GaussianBlur(canvas(film, ref), (0, 0), 0.7)
    metal = lambda a: (a[..., 0] - a[..., 2] < 42) | (a.mean(2) < 72)
    marks = area & metal(a)
    around = polygon([(274, 100), (340, 84), (392, 72), (408, 76), (408, 132), (394, 134), (352, 133), (340, 138), (292, 154), (274, 154)])
    o, u, v = np.float32((301, 131)), (42, -9), (4, -36)
    face = lettering(root, opened, SANS, o, u, v, 800)
    side = np.zeros_like(face)
    for i in range(1, 9):
        side = np.maximum(side, lettering(root, opened, SANS, o + np.float32([-0.55, 0.85]) * i, u, v, 800))
    for k, m in path.items():
        back = cv2.warpPerspective(canvas(film, k), m, (CW, CH), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        seen = cv2.warpPerspective(np.ones((CH, CW), np.uint8), m, (CW, CH), flags=cv2.WARP_INVERSE_MAP) > 0
        here = marks | (around & seen & metal(cv2.GaussianBlur(back, (0, 0), 0.7)))
        place(film, k, m, here, [(side, (44, 42, 34)), (face, (168, 168, 166))], polygon([(288, 60), (400, 60), (400, 140), (288, 146)]), None, grow=(5, 5), offset=(5, -44))
    print('open', min(path), max(path), int(marks.sum()))
    # name on the card in the holder
    ref = 446
    a = canvas(film, ref)
    v = cv2.GaussianBlur(a.mean(2), (0, 0), 0.6)
    xs = np.arange(70, 340)
    mid = 247 - 19 * (xs - 66) / 279
    # strokes run into the holder: its edges are straight lines through the columns without ink
    top = [next((y for y in range(int(c), int(c) - 24, -1) if v[y, x] < 70), int(c) - 24) + 1 for x, c in zip(xs, mid)]
    low = [next((y for y in range(int(c), int(c) + 24) if v[y, x] < 70), int(c) + 24) for x, c in zip(xs, mid)]
    edge = []
    for side, outer in ((top, np.less), (low, np.greater)):
        side, keep = np.float64(side), np.ones(len(xs), bool)
        for _ in range(12):
            line = np.polyfit(xs[keep], side[keep], 1)
            keep = outer(side, np.polyval(line, xs)) | (np.abs(side - np.polyval(line, xs)) < 1.2)
        edge.append(line)
    area = polygon([(x, np.polyval(line, x) + d) for line, d, ends in ((edge[0], 0.5, (66, 345)), (edge[1], -1.5, (345, 66))) for x in ends])
    print('strip', [np.round(np.polyval(line, (66, 345)), 1).tolist() for line in edge])
    marks = area & (v < 88) & polygon([(116, 215), (330, 200), (330, 260), (116, 270)])
    layer = lettering(root, name, HAND, (128, 254), (31, -2.2), (2, -31))
    layer = cv2.dilate(layer, np.ones((SS, SS), np.uint8))
    for k, m in tag.items():
        place(film, k, m, marks, [(layer, (40, 22, 16))], area, None, grow=(5, 3), paper=True)
    print('name', min(tag), max(tag), int(marks.sum()))


# ---- INTRO: the taxi ----
def taxi(film, smoking, fare, root):
    """A fixed shot: the notice behind the bar and the label on the meter. The amount stays."""
    frames = range(1952, 1978)
    film.palette = film.used(frames)
    bar = lambda x: 24 + 0.117 * (x - 240)
    notice = polygon([(176, 0), (380, 0), (380, bar(380) - 4), (176, bar(176) - 4)])
    label = polygon([(116, 106), (250, 144), (250, 164), (116, 128)])
    bright, red = np.zeros((CH, CW), bool), np.zeros((CH, CW), bool)
    for k in frames:
        a = canvas(film, k)
        bright |= notice & (a.mean(2) > 14)
        red |= label & (a[..., 0] > a[..., 1] * 1.6 + 14)
    sign = lettering(root, smoking, SANS, (296, bar(296) - 6), (33, 3.9), (0.5, -26), 400)
    led = lettering(root, fare, SANS, (121, 125), (29, 8.6), (-1, -23), 500)
    still = np.eye(3, dtype=np.float32)
    for k in frames:
        a = canvas(film, k).mean(2)
        ink = np.percentile(a[notice & bright], 97)
        place(film, k, still, bright | red, [(sign, (ink,) * 3), (led, (196, 48, 20))], notice, None, grow=(5, 3), dark=notice)
