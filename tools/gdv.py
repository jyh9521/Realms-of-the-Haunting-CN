"""Gremlin Digital Video: read, decode and re-encode single frames.

Layout: 24-byte header, optional 768-byte palette, then for every frame the
audio block followed by a video packet (u16 0x1305, u16 size, u32 flags, data).
flags: bits 0-3 method, bit 4 half width, bit 5 half height, bits 8+ pixels
skipped at the start. Checked against the decoder in FFmpeg.

The encoder writes method 5 (2-bit tags: literal, copy from up to 4096 back,
leave unchanged, short copy), which the original files use as well.
"""
import struct

W0 = 4096   # window in front of the picture, filled with a fixed pattern


def _window():
    return bytearray(b''.join(bytes([j]) * 8 for j in range(256)) * 2)


class Gdv:
    def __init__(self, data):
        (sig, self.size_id, self.frames, self.fps, snd, rate, depth, self.max_packet,
         _, self.w, self.h) = struct.unpack_from('<I10H', data, 0)
        if sig != 0x29111994:
            raise ValueError('not a GDV file')
        p = 24
        self.palette = None
        if depth & 1:
            self.palette = data[p:p + 768]
            p += 768
        self.head = data[:p]
        self.audio_size = 0
        if snd & 1:
            self.audio_size = (rate // self.fps) * (1 + bool(snd & 2)) * (1 + bool(snd & 4)) // (1 + bool(snd & 8))
        self.packets = []   # [audio bytes, flags, video data]
        for _ in range(self.frames):
            audio = data[p:p + self.audio_size]
            p += self.audio_size
            tag, size, flags = struct.unpack_from('<HHI', data, p)
            if tag != 0x1305:
                raise ValueError('frame tag missing at %X' % p)
            self.packets.append([audio, flags, data[p + 8:p + 8 + size]])
            p += 8 + size
        self.tail = data[p:]

    def to_bytes(self):
        head = bytearray(self.head)
        struct.pack_into('<H', head, 16, max(self.max_packet, max(len(v) for _, _, v in self.packets)))
        out = [bytes(head)]
        for a, f, v in self.packets:
            out += [a, struct.pack('<HHI', 0x1305, len(v), f), v]
        return b''.join(out) + self.tail

    def decode(self, count=None):
        """Yield (flags, palette, picture as stored, stored width, stored height)."""
        st = Decoder(self.w, self.h, self.palette)
        for _, flags, v in self.packets[:count]:
            st.frame(flags, v)
            yield flags, st.pal, bytes(st.buf[W0:W0 + st.sw * st.sh]), st.sw, st.sh


def apply(old, ops, data):
    """Put patch parts (position, old length, new length) into a film, as the installer does."""
    out, at, p = [], 0, 0
    for pos, n, m in ops:
        out += [old[at:pos], data[p:p + m]]
        at, p = pos + n, p + m
    return b''.join(out + [old[at:]])


class Decoder:
    def __init__(self, w, h, pal):
        self.w, self.h, self.pal = w, h, pal
        self.sw, self.sh = w, h
        self.buf = _window() + bytearray(w * h)

    def _rescale(self, sw, sh):
        if (sw, sh) == (self.sw, self.sh):
            return
        old = self.buf[W0:]
        ow = self.sw
        fx, fy = ow / sw, self.sh / sh
        new = bytearray(self.w * self.h)
        for y in range(sh):
            row = old[int(y * fy) * ow:int(y * fy) * ow + ow]
            if fx == 1:
                new[y * sw:(y + 1) * sw] = row
            elif fx == 2:
                new[y * sw:(y + 1) * sw] = row[::2]
            else:
                new[y * sw:(y + 1) * sw] = bytes(v for v in row for _ in (0, 1))
        self.buf[W0:] = new
        self.sw, self.sh = sw, sh

    def frame(self, flags, src):
        self._rescale(self.w // 2 if flags & 0x10 else self.w, self.h // 2 if flags & 0x20 else self.h)
        m = flags & 15
        end = W0 + self.sw * self.sh
        if m < 2:
            if m == 1:
                self.buf[W0:] = bytes(len(self.buf) - W0)
            self.pal = bytes(src[:768])
        elif m == 3:
            pass
        elif m == 2:
            self.buf[:W0] = b''.join(bytes([c]) * 16 for c in range(256))
            self._m25(src, W0, end, False)
        elif m == 5:
            self._m25(src, W0 + (flags >> 8), end, True)
        elif m in (6, 8):
            self._m68(src, W0 + (flags >> 8), end, m == 8)
        else:
            raise ValueError('method %d' % m)

    def _copy(self, p, off, n):
        b = self.buf
        s = p + off
        if off < 0 and -off < n:
            pat = bytes(b[s:p])
            b[p:p + n] = (pat * (n // len(pat) + 1))[:n]
        else:
            b[p:p + n] = b[s:s + n]
        return p + n

    def _m25(self, g, p, end, five):
        b, i, q, fill = self.buf, 0, 0, 0
        while p < end:
            if not fill:
                q, fill = g[i], 8
                i += 1
            tag = q >> 6
            q = q << 2 & 255
            fill -= 2
            if tag == 0:
                b[p] = g[i]
                i += 1
                p += 1
            elif tag == 1:
                p = self._copy(p, (g[i + 1] << 4) + (g[i] >> 4) - 4096, (g[i] & 15) + 3)
                i += 2
            elif tag == 2:
                n = g[i]
                i += 1
                if not five:
                    p += n + 2
                elif n == 0:
                    break
                else:
                    if n == 255:
                        n = g[i] + g[i + 1] * 256
                        i += 2
                    p += n + 1
            elif five:
                p = self._copy(p, -(g[i] >> 2) - 1, (g[i] & 3) + 2)
                i += 1
            else:
                break

    def _m68(self, g, p, end, eight):
        b = self.buf
        q, fill, i = struct.unpack_from('<I', g, 0)[0], 32, 4
        g = bytes(g) + b'\0' * 8

        def bits(n):
            nonlocal q, fill, i
            r = q & ((1 << n) - 1)
            q >>= n
            fill -= n
            if fill <= 16:
                q |= (g[i] | g[i + 1] << 8) << fill
                fill += 16
                i = min(i + 2, len(g) - 4)
            return r

        while p < end:
            tag = bits(2)
            if tag == 0:
                n = 1
                if bits(1):
                    n, lb = 2, 0
                    while True:
                        lb += 1
                        v = bits(lb)
                        n += v
                        if v != (1 << lb) - 1:
                            break
                b[p:p + n] = g[i:i + n]
                p += n
                i += n
            elif tag == 1:
                if not bits(1):
                    p += bits(4) + 2
                else:
                    v = g[i]
                    i += 1
                    if v < 128:
                        p += v + 18
                    else:
                        p += ((v & 127) << 8) + g[i] + 146
                        i += 1
            elif tag == 2:
                sub = bits(2)
                if sub != 3:
                    off = (bits(4) << 8)
                    off += g[i]
                    i += 1
                    if sub or off <= 0xF80:
                        p = self._copy(p, off - 4096, sub + 3)
                    elif off == 0xFFF:
                        break
                    else:
                        r = ((off >> 4) & 7) + 1
                        n = (off & 15) + 2
                        b[p:p + 2 * n] = bytes([b[p - r], b[p - r + 1]]) * n
                        p += 2 * n
                else:
                    v = g[i]
                    i += 1
                    p = self._copy(p, -(v & 127) - 1, 3 if v & 128 else 2)
            else:
                v = g[i]
                i += 1
                if eight:
                    if v & 0xC0 == 0xC0:
                        n = (v & 63) + 8
                        off = (bits(4) << 8)
                        off += g[i] + 1
                    else:
                        if v < 128:
                            n, o = (v >> 4) + 6, v & 15
                        else:
                            n, o = (v & 63) + 14, bits(4)
                        off = (o << 8) + g[i] - 4096
                else:
                    if v >> 4 == 15:
                        n = g[i] + 21
                        i += 1
                    else:
                        n = (v >> 4) + 6
                    off = ((v & 15) << 8) + g[i] - 4096
                i += 1
                p = self._copy(p, off, n)


def encode5(prev, cur):
    """Method 5 data turning picture `prev` into `cur` (bytes of equal length).

    Never refers to the window in front of the picture.
    """
    n = len(cur)
    win = bytes(_window()) + bytes(cur)
    out, ctl, used = bytearray(), None, 4

    def tag(t):
        nonlocal ctl, used
        if used == 4:
            ctl, used = len(out), 0
            out.append(0)
        out[ctl] |= t << (6 - 2 * used)
        used += 1

    heads = {}
    p = 0
    last = max((k for k in range(n) if prev[k] != cur[k]), default=-1) + 1
    while p < last:
        s = p
        while s < last and prev[s] == cur[s]:
            s += 1
        keep = s - p
        a = p + W0
        best, off = 0, 0
        if keep < 18:
            lim = min(18, n - p)
            for k in reversed(heads.get(win[a:a + 3], ())[-48:]):
                if k < a - 4096:
                    break
                m = 3
                while m < lim and win[k + m] == win[a + m]:
                    m += 1
                if m > best:
                    best, off = m, k - a
                    if m == lim:
                        break
        step = 0
        if keep >= 2 and keep + 1 >= best:
            step = min(keep, 65536)
            tag(2)
            if step - 1 < 255:
                out.append(step - 1)
            else:
                out.extend(b'\xff' + struct.pack('<H', step - 1))
        elif best >= 3 and off > -4096 or best >= 3 and off == -4096:
            v = off + 4096
            tag(1)
            out.extend([(v & 15) << 4 | best - 3, v >> 4])
            step = best
        else:
            for k in range(1, min(64, p) + 1):
                if win[a - k:a - k + 2] == win[a:a + 2] and p + 2 <= n:
                    tag(3)
                    out.append(k - 1 << 2)
                    step = 2
                    break
            else:
                tag(0)
                out.append(cur[p])
                step = 1
        for k in range(a, a + step):
            heads.setdefault(win[k:k + 3], []).append(k)
        p += step
    tag(2)             # end mark: the game's decoder has no other way to stop
    out.append(0)
    return bytes(out)
