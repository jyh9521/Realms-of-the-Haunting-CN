"""Build the Chinese payload for Realms of the Haunting (F1.4).

python tools/build.py --orig orig --catalog locales/zh-CN/catalog.json --font <bdf> --pages work/pages_cn --out build/payload

Outputs ROTH.EXE, DBASE100.DAT, DBASE400.DAT, DBASE300.ADD (records to append to
DBASE300.DAT, see pagepack.py) and build-report.json.
Original inputs are verified by SHA-256 and never modified.
"""
import argparse
import hashlib
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(__file__))
import cjkcodec  # noqa: E402
import dbase400  # noqa: E402
import extract  # noqa: E402
import glyphs  # noqa: E402
import pagepack  # noqa: E402
import patch_exe  # noqa: E402
import subtime  # noqa: E402

INPUTS = {
    'ROTH.EXE': '5b0b4dd594ec6e60ceef8acdbc546eb6fd848dea9f76b6dc0a9ffe34e2ffdbef',
    'DBASE100.DAT': 'e685f38317fef45080697c6bd164556405e1b28b417f0af20283ba98b806b1bf',
    'DBASE400.DAT': '8a3af7ec8ee6817ccd48d58f110880e27ec9bd6e9c68b8231cdafa8339f04027',
    'DBASE300.DAT': pagepack.SHA256,
}

REDIRECT = 0xFFFE


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def load_inputs(orig):
    data = {}
    for name, h in INPUTS.items():
        b = open(os.path.join(orig, name), 'rb').read()
        if sha256(b) != h:
            raise SystemExit('%s: unsupported or modified input (sha256 %s)' % (name, sha256(b)))
        data[name] = b
    return data


def display_text(s):
    """Text actually shipped for an entry (target, or source when untranslated)."""
    if s['disposition'] == 'untranslated' or s['target'] is None:
        return s['source']
    return s['target']


def align(n, a):
    return (n + a - 1) & ~(a - 1)


def build_dbase400(d4, d1, texts, cmap, report, added=(), moves=None):
    moves = moves or {}
    out = bytearray(d4)
    d1 = bytearray(d1)
    ents = dbase400.parse(d4)
    cuts = extract.cutscenes(bytes(d1))
    seq_cut = {c['sub']: c for c in cuts if c['sub']}
    appended = bytearray()
    base = align(len(out), 4)
    out += b'\0' * (base - len(out))
    redirects = relocated = 0

    def append(blob):
        nonlocal appended
        off = base + len(appended)
        appended += blob + b'\0' * ((-len(blob)) % 4)
        return off

    for e in ents:
        if e['kind'] == 'std':
            key = 'D400:%05X' % e['off']
            enc = cjkcodec.encode(texts[key], cmap) + b'\0'
            if len(enc) > 0x7FFF:
                raise SystemExit('%s too long' % key)
            slot = e['slot']
            p = e['off']
            if len(enc) <= slot:
                struct.pack_into('<IHH', out, p, e['snd'], len(enc), e['color'])
                out[p + 8:p + 8 + slot] = enc + b'\0' * (slot - len(enc))
            else:
                entry = struct.pack('<IHH', e['snd'], len(enc), e['color']) + enc
                noff = append(entry)
                struct.pack_into('<IHH', out, p, e['snd'], REDIRECT, e['color'])
                out[p + 8:p + 8 + slot] = struct.pack('<I', noff) + b'\0' * (slot - 4)
                redirects += 1
        else:
            seq = bytearray()
            for i, r in enumerate(e['recs']):
                key = 'D400:%05X/%02d' % (e['off'], i)
                enc = cjkcodec.encode(texts[key], cmap) + b'\0'
                rl = align(5 + len(enc), 2)
                rec = struct.pack('<HHB', rl, subtime.retimed(r['time'], 'D400:%05X' % e['off'], moves, i), r['color']) + enc
                rec += b'\0' * (rl - len(rec))
                seq += rec
            seq += struct.pack('<HH', 0, 0xFFFF)
            old_len = e['end'] - e['off']
            c = seq_cut[e['off']]
            if len(seq) <= old_len:
                out[e['off']:e['end']] = seq + b'\0' * (old_len - len(seq))
            else:
                noff = append(bytes(seq))
                # wipe old sequence (keep a terminator so nothing parses garbage)
                out[e['off']:e['end']] = struct.pack('<HH', 0, 0xFFFF) + b'\0' * (old_len - 4)
                if len(seq) > 0x7FFF:
                    raise SystemExit('subtitle sequence too long for %s' % c['name'])
                struct.pack_into('<H', d1, c['rec'] + 10, len(seq)); struct.pack_into('<I', d1, c['rec'] + 16, noff)
                relocated += 1
    # new subtitle tracks for videos that had none (locales/<loc>/added/*.json)
    by_name = {c['name']: c for c in cuts}
    for tr in added:
        c = by_name[tr['video']]
        if c['sub']:
            raise SystemExit('%s already has subtitles' % tr['video'])
        seq = bytearray()
        events = []
        for cue in tr['cues']:
            events.append((subtime.sub_ticks(cue['start'], tr['rate'], tr['fps']), tr['color'], cue['target']))
            events.append((subtime.sub_ticks(cue['end'], tr['rate'], tr['fps']), 0x67, ''))
        last = -1
        for t, col, text in events:
            t = max(t, last)
            last = t
            enc = cjkcodec.encode(text, cmap) + b'\0'
            rl = align(5 + len(enc), 2)
            rec = struct.pack('<HHB', rl, t, col) + enc
            seq += rec + b'\0' * (rl - len(rec))
        seq += struct.pack('<HH', 0, 0xFFFF)
        if len(seq) > 0x7FFF:
            raise SystemExit('subtitle track too long for %s' % tr['video'])
        noff = append(bytes(seq))
        struct.pack_into('<H', d1, c['rec'] + 10, len(seq)); struct.pack_into('<I', d1, c['rec'] + 16, noff)
        report.setdefault('added_subtitle_tracks', []).append(tr['video'])
    out += appended
    if len(out) >= 1 << 24:
        raise SystemExit('DBASE400 exceeds 24-bit offsets')
    report.update(dbase400_redirects=redirects, subtitle_sequences_relocated=relocated,
                  dbase400_size=len(out))
    return bytes(out), bytes(d1)


def patch_exe_strings(exe_bytes, texts, cmap):
    """In-place EXE strings (fixed slots, NUL padded)."""
    from le import LE
    import tempfile
    le_path = tempfile.mktemp(suffix='.exe')
    open(le_path, 'wb').write(exe_bytes)
    le = LE(le_path)
    out = bytearray(exe_bytes)
    for addr, src in extract.EXE_STRINGS:
        fo = le.file_off(addr)
        assert out[fo:fo + len(src)] == src.encode() and out[fo + len(src)] == 0
        enc = cjkcodec.encode(texts['EXE:%05X' % addr], cmap)
        if len(enc) > len(src):
            raise SystemExit('EXE string too long: %s' % src)
        out[fo:fo + len(src)] = enc + b'\0' * (len(src) - len(enc))
    os.remove(le_path)
    return bytes(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--orig', required=True)
    ap.add_argument('--catalog', required=True)
    ap.add_argument('--font', help='BDF pixel font (release)')
    ap.add_argument('--test-ttf', help='TrueType font for local experiments only')
    ap.add_argument('--pages', required=True, help='folder written by page_render.py')
    ap.add_argument('--closeups', required=True, help='folder written by closeups.py')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    data = load_inputs(a.orig)
    cat = json.load(open(a.catalog, encoding='utf-8'))
    texts = {s['id']: display_text(s) for s in cat['strings']}
    import glob
    added = [json.load(open(f, encoding='utf-8'))
             for f in sorted(glob.glob(os.path.join(os.path.dirname(a.catalog), 'added', '*.json')))]
    chars = set(''.join(texts.values()) + ''.join(c['target'] for tr in added for c in tr['cues']))
    bad = sorted(c for c in chars if ord(c) < 0x20 or 0x7f <= ord(c) < 0xa0)
    if bad:
        raise SystemExit('characters not supported by the renderer: %r' % bad)
    cmap = cjkcodec.build_map(c for c in chars if ord(c) > 0x7e)
    report = dict(distinct_cjk=len(cmap))
    if a.font:
        bdf, ascent = glyphs.parse_bdf(a.font)
        missing = sorted(c for c in cmap if ord(c) not in bdf)
        if missing:
            raise SystemExit('font lacks %d characters: %s' % (len(missing), ''.join(missing)))
        cell_of = lambda ch: glyphs.bdf_cell(bdf[ord(ch)], ascent)
        report['font'] = dict(file=os.path.basename(a.font), sha256=sha256(open(a.font, 'rb').read()))
    elif a.test_ttf:
        from PIL import ImageFont
        f = ImageFont.truetype(a.test_ttf, 12)
        cell_of = lambda ch: glyphs.ttf_cell(f, ch)
        report['font'] = dict(file=os.path.basename(a.test_ttf), note='LOCAL TEST ONLY, not redistributable')
    else:
        raise SystemExit('--font or --test-ttf required')
    blob = glyphs.blob(cmap, cell_of)
    os.makedirs(a.out, exist_ok=True)
    exe_path = os.path.join(a.out, 'ROTH.EXE')
    tmp = os.path.join(a.out, 'ROTH.EXE.orig.tmp')
    open(tmp, 'wb').write(data['ROTH.EXE'])
    moved = [(ref, cjkcodec.encode(texts['EXE:%05X' % addr], cmap)) for addr, ref, _ in extract.EXE_MOVED]
    patch_exe.build(tmp, blob, exe_path, moved)
    os.remove(tmp)
    exe = patch_exe_strings(open(exe_path, 'rb').read(), texts, cmap)
    open(exe_path, 'wb').write(exe)
    d4, d1 = build_dbase400(data['DBASE400.DAT'], data['DBASE100.DAT'], texts, cmap, report, added,
                            subtime.load_moves(a.catalog))
    open(os.path.join(a.out, 'DBASE400.DAT'), 'wb').write(d4)
    rendered = pagepack.load_rendered(a.pages)
    units = json.load(open(os.path.join(os.path.dirname(a.catalog), 'pages', 'pages.json'), encoding='utf-8'))['pages']
    want = {int(u['id'][6:], 16) for u in units}
    if set(rendered) != want:
        raise SystemExit('rendered pages differ from pages.json: %s'
                         % ' '.join('%07X' % o for o in sorted(set(rendered) ^ want)))
    units = json.load(open(os.path.join(os.path.dirname(a.catalog), 'closeups', 'closeups.json'), encoding='utf-8'))['closeups']
    clips = pagepack.load_clips(a.closeups)
    if set(clips) != {int(u['id'].split(':')[1], 16) for u in units if u['disposition'] == 'translated'}:
        raise SystemExit('rendered close-ups differ from closeups.json')
    tail, d1, moved = pagepack.build(data['DBASE300.DAT'], d1, rendered, clips)
    open(os.path.join(a.out, 'DBASE100.DAT'), 'wb').write(d1)
    open(os.path.join(a.out, 'DBASE300.ADD'), 'wb').write(tail)
    report['pages'] = {'%07X' % o: '%07X' % n for o, n in moved.items()}
    report['dbase300'] = dict(original_size=len(data['DBASE300.DAT']), original_sha256=pagepack.SHA256,
                              patched_size=len(data['DBASE300.DAT']) + len(tail),
                              patched_sha256=sha256(data['DBASE300.DAT'] + tail))
    json.dump(dict(cmap={c: i for c, i in sorted(cmap.items(), key=lambda x: x[1])}), open(os.path.join(a.out, 'charmap.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    report['outputs'] = {n: sha256(open(os.path.join(a.out, n), 'rb').read())
                         for n in ('ROTH.EXE', 'DBASE100.DAT', 'DBASE400.DAT', 'DBASE300.ADD')}
    report['inputs'] = INPUTS
    n = len(cat['strings'])
    done = sum(1 for s in cat['strings'] if s['disposition'] != 'untranslated')
    report['translation'] = '%d/%d' % (done, n)
    json.dump(report, open(os.path.join(a.out, 'build-report.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
