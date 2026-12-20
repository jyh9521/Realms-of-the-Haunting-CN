"""Shared parts of the film tools: text coverage, palette dithering, writing films."""
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(__file__))
import gdv  # noqa: E402

SS = 4
W, H = 320, 280
SANS = 'notosanssc/NotoSansSC-wght.ttf'
HAND = 'longcang/LongCang-Regular.ttf'
BRUSH = 'mashanzheng/MaShanZheng-Regular.ttf'
SERIF = 'notoserifsc/NotoSerifSC-wght.ttf'
BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], np.float32) / 16 - 0.47


class Canvas:
    """Coverage map, kept in high resolution so it can follow a zoom."""

    def __init__(self, root, h=H):
        self.root, self.h = root, h
        self.im = Image.new('L', (640 * SS, h * SS))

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
        return cv2.resize(a, (W, self.h), interpolation=cv2.INTER_AREA)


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


class Film:
    """A film and the pictures that replace its own; `frames` holds the originals."""

    def __init__(self, data):
        self.g = gdv.Gdv(data)
        self.frames = [(f, pal, np.frombuffer(px, np.uint8).reshape(sh, sw))
                       for f, pal, px, sw, sh in self.g.decode()]
        self.new = {}

    def put(self, k, picture):
        if not np.array_equal(picture, self.frames[k][2]):
            self.new[k] = picture

    def picture(self, k):
        return self.new.get(k, self.frames[k][2])

    def rgb(self, k):
        f, pal, idx = self.frames[k]
        return rgb_of(pal, idx)

    def used(self, ks):
        """Colours that occur in frames `ks`."""
        return np.unique(np.concatenate([np.unique(self.frames[k][2]) for k in ks]))

    def write(self):
        """Encode the changed frames again; every other packet is kept."""
        g, jobs = self.g, []
        if not self.new:
            return g.to_bytes()
        d = gdv.Decoder(g.w, g.h, g.palette)
        first = min(self.new)
        old = [list(p) for p in g.packets]
        for k, (_, flags, v) in enumerate(old):
            fl = flags & 0x30
            d._rescale(g.w // 2 if fl & 0x10 else g.w, g.h // 2 if fl & 0x20 else g.h)
            n = d.sw * d.sh
            if k in self.new or k > first:
                want = self.picture(k).tobytes()
                if flags & 15 < 2:
                    if k in self.new:
                        raise SystemExit('frame %d: palette packet cannot carry a picture' % k)
                    d.frame(flags, v)
                    continue
                t = gdv.Decoder(g.w, g.h, g.palette)
                t.buf, t.sw, t.sh, t.pal = bytearray(d.buf), d.sw, d.sh, d.pal
                try:
                    t.frame(flags, v)
                    ok = bytes(t.buf[gdv.W0:gdv.W0 + n]) == want
                except (IndexError, ValueError):
                    ok = False
                if ok:
                    d = t
                else:
                    prev = bytes(d.buf[gdv.W0:gdv.W0 + n])
                    jobs.append((k, fl, prev, want))
                    d.buf[gdv.W0:gdv.W0 + n] = want
            else:
                d.frame(flags, v)
        with ProcessPoolExecutor(min(12, os.cpu_count())) as ex:
            data = list(ex.map(gdv.encode5, [j[2] for j in jobs], [j[3] for j in jobs], chunksize=4))
        for (k, fl, prev, want), v in zip(jobs, data):
            g.packets[k][1:] = [3 | fl, b''] if prev == want else [5 | fl, v]
        out = g.to_bytes()
        for k, (_, _, px, _, _) in enumerate(gdv.Gdv(out).decode()):
            if px != self.picture(k).tobytes():
                raise SystemExit('frame %d: encoder error' % k)
        return out
