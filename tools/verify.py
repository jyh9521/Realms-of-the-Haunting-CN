"""Offline verification of a build directory.

Checks, against the original files:
  * every DBASE400 standard entry read back through the patched engine
    routine 0x1E8CC (Unicorn emulation) equals the expected encoded text;
  * every subtitle sequence (in place or relocated via DBASE100) decodes to
    the expected cues with the original colour and timing (or the corrected
    timing in subtitle_timing.json);
  * EXE in-place strings decode to the expected text;
  * every page list in DBASE100 leads to the rendered Chinese page (or to the
    untouched original), read the way the game reads it; nothing else in
    DBASE100 changed except subtitle pointers, and no original page byte moved;
  * reports entries whose encoded length exceeds the original byte length
    (the caller's buffer may have been sized for the English text).

Usage: python tools/verify.py --orig orig --catalog locales/zh-CN/catalog.json --build work/build_pages --pages work/pages_cn
"""
import argparse, json, os, struct, sys
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np
import dbase400, extract, cjkcodec, pagepack, pages, subtime
from build import display_text
from emu import FileEmu


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--orig', required=True)
    ap.add_argument('--catalog', required=True)
    ap.add_argument('--build', required=True)
    ap.add_argument('--pages', required=True)
    ap.add_argument('--closeups', required=True)
    a = ap.parse_args()

    cat = json.load(open(a.catalog, encoding='utf-8'))
    texts = {s['id']: display_text(s) for s in cat['strings']}
    moves = subtime.load_moves(a.catalog)
    cmap = {k: v for k, v in json.load(open(os.path.join(a.build, 'charmap.json'), encoding='utf-8'))['cmap'].items()}
    o4 = open(os.path.join(a.orig, 'DBASE400.DAT'), 'rb').read()
    b4 = open(os.path.join(a.build, 'DBASE400.DAT'), 'rb').read()
    b1 = open(os.path.join(a.build, 'DBASE100.DAT'), 'rb').read()
    exe = os.path.join(a.build, 'ROTH.EXE')

    fe = FileEmu(exe, b4)
    errors, longer = [], []
    n_std = n_cue = 0
    ents = dbase400.parse(o4)
    for e in ents:
        if e['kind'] != 'std':
            continue
        key = 'D400:%05X' % e['off']
        want = cjkcodec.encode(texts[key], cmap)
        got, _ = fe.get_text(e['off'], maxlen=0x800)
        got = got.split(b'\0')[0]
        if got != want:
            errors.append('%s: read back %r' % (key, got[:40]))
        if len(want) > len(e['raw']):
            longer.append((key, len(e['raw']), len(want)))
        n_std += 1

    cuts = {c['sub']: c for c in extract.cutscenes(b1) if c['sub']}
    ocuts = {c['name']: c for c in extract.cutscenes(open(os.path.join(a.orig, 'DBASE100.DAT'), 'rb').read())}
    for e in ents:
        if e['kind'] != 'sub':
            continue
        oc = [c for c in ocuts.values() if c['sub'] == e['off']][0]
        nc = [c for c in extract.cutscenes(b1) if c['name'] == oc['name']][0]
        p = nc['sub']
        for i, r in enumerate(e['recs']):
            rl, t = struct.unpack_from('<HH', b4, p)
            col = b4[p + 4]
            body = b4[p + 5:p + rl].split(b'\0')[0]
            key = 'D400:%05X/%02d' % (e['off'], i)
            if (t, col) != (subtime.retimed(r['time'], 'D400:%05X' % e['off'], moves, i), r['color']) or body != cjkcodec.encode(texts[key], cmap):
                errors.append('%s: cue mismatch' % key)
            p += rl
            n_cue += 1
        if struct.unpack_from('<HH', b4, p) != (0, 0xFFFF):
            errors.append('%s: missing terminator' % oc['name'])

    from le import LE
    le = LE(exe)
    raw = open(exe, 'rb').read()
    for addr, src in extract.EXE_STRINGS:
        fo = le.file_off(addr)
        got = raw[fo:fo + len(src) + 1].split(b'\0')[0]
        if got != cjkcodec.encode(texts['EXE:%05X' % addr], cmap):
            errors.append('EXE:%05X mismatch' % addr)

    le.image()
    for addr, ref, src in extract.EXE_MOVED:
        p = struct.unpack('<I', le.read(ref, 4))[0]
        want = cjkcodec.encode(texts['EXE:%05X' % addr], cmap)
        if le.read(p, len(want) + 1) != want + b'\0':
            errors.append('EXE:%05X moved string mismatch' % addr)

    o1 = open(os.path.join(a.orig, 'DBASE100.DAT'), 'rb').read()
    o3 = open(os.path.join(a.orig, 'DBASE300.DAT'), 'rb').read()
    n3 = o3 + open(os.path.join(a.build, 'DBASE300.ADD'), 'rb').read()
    rendered = pagepack.load_rendered(a.pages)
    refs = pagepack.page_refs(o1)
    changed = set()
    for off, places in refs.items():
        head, idx, _ = pages.read_page(o3, off)
        want = rendered.get(off, idx)
        for p in places:
            changed.add(p)
            new = struct.unpack_from('<I', b1, p)[0] * 8
            h2, i2, slack = pages.read_page(n3, new)
            if h2 != head or not np.array_equal(i2, want) or slack:
                errors.append('page %07X: wrong picture behind DBASE100+%X' % (off, p))
            if (new != off) != (off in rendered):
                errors.append('page %07X: unexpected target %X' % (off, new))
    import gdv
    from film_check import play
    clips = pagepack.load_clips(a.closeups)
    for off, clip in clips.items():
        places = pagepack.closeup_refs(o1, off)
        changed |= set(places)
        new = {struct.unpack_from('<I', b1, p)[0] * 8 for p in places}
        if len(new) != 1 or min(new) < len(o3):
            errors.append('close-up %07X: not redirected' % off)
            continue
        q = new.pop()
        n = struct.unpack_from('<I', n3, q)[0]
        if n3[q + 4:q + 4 + n] != clip:
            errors.append('close-up %07X: wrong clip' % off)
        g, g0 = gdv.Gdv(clip), gdv.Gdv(o3[off:off + struct.unpack_from('<I', o3, off - 4)[0]])
        if (g.w, g.h, g.frames, g.fps) != (g0.w, g0.h, g0.frames, g0.fps):
            errors.append('close-up %07X: format changed' % off)
        bad = play(exe, g, g.frames)
        if bad is not None:
            errors.append('close-up %07X: game decoder differs from frame %d' % (off, bad))
    print('turning close-ups: %d played with the decoder in ROTH.EXE' % len(clips))
    subs = set()
    for c in extract.cutscenes(o1):
        subs |= set(range(c['rec'] + 10, c['rec'] + 12)) | set(range(c['rec'] + 16, c['rec'] + 20))
    stray = [i for i in range(len(o1)) if o1[i] != b1[i] and i & ~3 not in changed and i not in subs]
    if stray or len(o1) != len(b1):
        errors.append('DBASE100 changed outside known fields: %s' % [hex(i) for i in stray[:8]])
    print('document pages: %d lists checked, %d redrawn' % (sum(map(len, refs.values())), len(rendered)))

    import re
    for s in cat['strings']:
        t = display_text(s)
        if re.findall(r'%[sd]', s['source']) != re.findall(r'%[sd]', t):
            errors.append('%s: printf placeholders differ from source' % s['id'])
        if s['source'].count('^^') != t.count('^^'):
            errors.append('%s: ^^ line breaks differ from source' % s['id'])

    print('standard entries checked: %d, subtitle cues checked: %d, EXE strings: %d'
          % (n_std, n_cue, len(extract.EXE_STRINGS)))
    print('entries longer than original bytes: %d' % len(longer))
    for k, o, n in sorted(longer, key=lambda x: x[2] - x[1], reverse=True)[:15]:
        print('  %s %d -> %d' % (k, o, n))
    print('max encoded length: %d' % max(n for _, _, n in longer) if longer else '')
    if errors:
        print('ERRORS: %d' % len(errors))
        for x in errors[:30]:
            print('  ' + x)
        sys.exit(1)
    print('PASS')


if __name__ == '__main__':
    main()
