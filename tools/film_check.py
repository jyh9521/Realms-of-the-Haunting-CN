"""Play re-encoded films with the decoder inside ROTH.EXE (emulated).

python tools/film_check.py <ROTH.EXE> <folder with original GDV> <new films> [most frames per film]

Every frame must match tools/gdv.py, for the originals as a control as well. The
patch parts are put together the way the installer does it and compared too.
"""
import hashlib
import json
import os
import struct
import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(__file__))
import gdv  # noqa: E402
from emu import Emu  # noqa: E402

FRAME = 0x4D384
HEAD, PACKET, CTX, BUF = 0x1000000, 0x1010000, 0x1030000, 0x1040000


def play(exe, g, count):
    e = Emu(exe)
    uc = e.uc
    uc.mem_map(HEAD, 0x100000)
    u32 = lambda a, v: uc.mem_write(a, struct.pack('<I', v))
    uc.mem_write(HEAD, g.head)
    uc.mem_write(CTX + 0x60, struct.pack('<HH', g.w, g.h))
    u32(0x91D44, HEAD)
    u32(0x91D14, CTX)
    u32(0x91D28, g.audio_size)
    u32(0x91D94, g.w * g.h)
    u32(0x91D6C, PACKET)
    u32(0x91D40, BUF + 0x1000)
    u32(0x91D0C, 0)
    u32(0x91CC4, 0x1000)
    u32(0x91CC8, 1)
    uc.mem_write(0x91DE6, b'\1')
    for a in (0x91DE2, 0x91DE3, 0x91DEB, 0x91DED):
        uc.mem_write(a, b'\0')
    uc.mem_write(BUF, bytes(gdv._window()))
    for k, (want, (audio, flags, v)) in enumerate(zip(g.decode(count), g.packets)):
        if len(v) + len(audio) > 0x1F000:
            raise SystemExit('packet too big')
        uc.mem_write(PACKET, audio + struct.pack('<HHI', 0x1305, len(v), flags) + v)
        e.call(FRAME)
        _, _, px, sw, sh = want
        if flags & 15 > 1 and bytes(uc.mem_read(BUF + 0x1000, sw * sh)) != px:
            return k
    return None


def one(job):
    exe, path, n = job
    g = gdv.Gdv(open(path, 'rb').read())
    return path, play(exe, g, min(n, g.frames))


def main():
    exe, src, new = sys.argv[1:4]
    n = int(sys.argv[4]) if len(sys.argv) > 4 else 1 << 30
    patches = json.load(open(os.path.join(new, 'patch', 'patch.json')))
    bad = 0
    jobs = [(exe, os.path.join(folder, p['name']), n) for p in patches for folder in (new, src)]
    with ProcessPoolExecutor(min(10, os.cpu_count())) as ex:
        for path, r in ex.map(one, jobs):
            if r is not None:
                bad += 1
                print(path, 'differs from frame', r)
    for p in patches:
        old = open(os.path.join(src, p['name']), 'rb').read()
        data = open(os.path.join(new, 'patch', p['name']), 'rb').read()
        ops = [p['ops'][i:i + 3] for i in range(0, len(p['ops']), 3)]
        made = gdv.apply(old, ops, data)
        sha = lambda b: hashlib.sha256(b).hexdigest()
        a, b = gdv.Gdv(old), gdv.Gdv(made)
        if sha(old) != p['sha256'] or sha(data) != p['patch_sha256'] or sha(made) != p['new_sha256'] \
                or [x[0] for x in a.packets] != [x[0] for x in b.packets] or a.tail != b.tail:
            bad += 1
            print(p['name'], 'patch or sound differs')
    print(len(patches), 'films', 'FAIL' if bad else 'PASS')
    return bad


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
