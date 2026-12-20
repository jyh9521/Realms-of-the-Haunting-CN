"""The closing credits (ECREDITS): a white roll on a still background, then the copyright line.

The roll is laid out again because Chinese characters need taller rows than the
original lettering; it keeps its length in time and moves a little faster.
A line of a block is either centred or "left<TAB>right"; blocks are separated by a gap.
"""
import cv2
import numpy as np

from film_base import H, SANS, W, Canvas, quantize, rgb_of

BLOCKS = ('cast', 'crew', 'voice', 'gremlin', 'bright-light', 'thanks')
END, BLANK = 1051, 1055         # first frame without old lettering; a frame without any
PITCH, SIZE, GAP = 28, 23, 76
LEFT, RIGHT, MIDDLE = 296, 336, 316
WHITE = 236.0


def layout(tr):
    """[(y, text, x, anchor)] and the height of the roll."""
    rows, y = [], 0
    for block in BLOCKS:
        for line in tr['ECREDITS/' + block].split('\n'):
            if not line:
                y += PITCH
                continue
            y += PITCH
            if '\t' in line:
                a, b = line.split('\t')
                rows += [(y, a, LEFT, 'r'), (y, b, RIGHT, 'l')]
            else:
                rows.append((y, line, MIDDLE, 'm'))
        y += GAP
    return rows, y - GAP + 8


def roll(film, tr, root):
    rows, height = layout(tr)
    c = Canvas(root, height)
    for y, s, x, an in rows:
        c.text(s, x, y - 5, SIZE, SANS, 600, an, 0.5, 300 if an != 'm' else 600)
    cover = np.clip(cv2.GaussianBlur(c.at(), (0, 0), 0.35) * 1.15, 0, 1)
    pal, still = film.frames[BLANK][1:]
    used = film.used(range(0, END, 25))
    base = rgb_of(pal, still)
    speed = -(-(height + H) // END)
    start = (END - (height + H) // speed) // 2
    print('roll: height %d, %d rows a frame, starts at frame %d' % (height, speed, start))
    for k in range(BLANK):
        top = (k - start) * speed - H           # row of the roll at the top of the picture
        cov = np.zeros((H, W), np.float32)
        a, b = max(0, -top), min(H, height - top)
        if a < b:
            cov[a:b] = cover[top + a:top + b]
        out = still.copy()
        ys, xs, v = quantize(base * (1 - cov[..., None]) + WHITE * cov[..., None], cov > 0.06, pal, used, 10)
        out[ys, xs] = v
        film.put(k, out)
    closing(film, tr['ECREDITS/copyright'], root)


def closing(film, text, root):
    c = Canvas(root)
    c.text(text, MIDDLE, 240, 23, SANS, 600, maxw=560)
    cover = np.clip(c.at() * 1.1, 0, 1)
    ref = film.rgb(1120)
    box = np.zeros((H, W), bool)
    box[222:250] = True
    old = box & (ref.min(2) > 30)
    wide = cv2.dilate(old.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    solid = old & (ref.min(2) > 200)
    for k in range(BLANK, len(film.frames)):
        _, pal, idx = film.frames[k]
        rgb = rgb_of(pal, idx)
        level = float(np.median(rgb[solid].min(1)))
        if level < 16:          # the still background itself reaches 12
            continue
        out = idx.copy()
        ys, xs = np.nonzero(wide)
        out[ys, xs] = idx[252 + (ys - 252) % 8, xs]     # the same dither, from just below the line
        want = rgb_of(pal, out) * (1 - cover[..., None]) + level * cover[..., None]
        ys, xs, v = quantize(want, cover > 0.06, pal, np.unique(idx), 8)
        out[ys, xs] = v
        film.put(k, out)
