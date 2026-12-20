"""Extract the ROTH text inventory into the reference JSON catalog.

Usage: python tools/extract.py <orig dir> <catalog.json>
Existing targets in the catalog are kept (merge by stable ID + source hash).
"""
import hashlib
import json
import os
import struct
import sys

import dbase400

SPEAKER = {
    0x00: 'cutscene title',
    0x54: 'Rebecca',
    0x67: 'interface / narration',
    0xD7: 'Adam Randall',
    0x7D: 'NPC',
    0xF0: 'item name / conversation topic',
}

EXE_STRINGS = [  # (linear address, original text) of in-game EXE strings
    (0x75DED, 'Manual object select (normal)'),
    (0x75E0B, 'Automatic object select (easy)'),
]
EXE_MOVED = [  # (linear address, operand that points at it, original text): video mode names (F6)
    (0x709F7, 0x14AAE, 'VGA 320x200'),
    (0x70A03, 0x149C1, 'Mode-X 320x200'),
    (0x70A12, 0x149FC, 'Mode-X 320x400'),
    (0x70A21, 0x14938, 'LinBase %dx%d'),
    (0x70A2F, 0x1493F, 'Vesa %dx%d'),
]


def sha(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def cutscenes(d100):
    hdr = struct.unpack_from('<12I', d100, 8)
    ncut, tcut = hdr[6], hdr[7]
    out = []
    for i in range(ncut):
        nm, unk, sl, no, so = struct.unpack_from('<8sHHII', d100, tcut + i * 20)
        out.append(dict(index=i, name=nm.rstrip(b'\0').decode(), sublen=sl, title=no, sub=so,
                        rec=tcut + i * 20))
    return out


def interface_offsets(d100):
    hdr = struct.unpack_from('<12I', d100, 8)
    nint, tint = hdr[8], hdr[9]
    return [struct.unpack_from('<I', d100, tint + i * 4)[0] for i in range(nint)]


def role_std(e, ui):
    c = e['color']
    if e['off'] in ui or c in (0x00, 0x67, 0xF0):
        return 'other'
    return 'dialogue'


def extract(orig):
    d4 = open(os.path.join(orig, 'DBASE400.DAT'), 'rb').read()
    d1 = open(os.path.join(orig, 'DBASE100.DAT'), 'rb').read()
    ents = dbase400.parse(d4)
    cuts = cutscenes(d1)
    title_of = {c['title']: c for c in cuts if c['title']}
    seq_of = {c['sub']: c for c in cuts if c['sub']}
    ui = set(interface_offsets(d1))
    rows = []
    for e in ents:
        if e['kind'] == 'std':
            src = e['raw'].decode('ascii')
            ctx = 'speaker: %s (colour 0x%02X)' % (SPEAKER.get(e['color'], 'unknown'), e['color'])
            if e['off'] in title_of:
                ctx = 'cutscene title for %s.GDV' % title_of[e['off']]['name']
            elif e['off'] in ui:
                ctx = 'interface string #%d' % sorted(ui).index(e['off'])
            rows.append(dict(id='D400:%05X' % e['off'], resource='DBASE400.DAT@0x%X' % e['off'],
                             context=ctx, text_role=role_std(e, ui), source=src))
        else:
            c = seq_of[e['off']]
            for i, r in enumerate(e['recs']):
                src = r['raw'].decode('ascii')
                rows.append(dict(id='D400:%05X/%02d' % (e['off'], i),
                                 resource='DBASE400.DAT@0x%X' % r['off'],
                                 context='subtitle %s.GDV cue %d time %d colour 0x%02X' % (c['name'], i, r['time'], r['color']),
                                 text_role='dialogue', source=src))
    for addr, s in EXE_STRINGS:
        rows.append(dict(id='EXE:%05X' % addr, resource='ROTH.EXE@0x%X' % addr,
                         context='options menu toggle', text_role='other', source=s))
    for addr, _, s in EXE_MOVED:
        rows.append(dict(id='EXE:%05X' % addr, resource='ROTH.EXE@0x%X' % addr,
                         context='video mode message (F6)', text_role='other', source=s))
    return rows


def merge(rows, old):
    prev = {s['id']: s for s in old.get('strings', [])} if old else {}
    out = []
    for r in rows:
        r['source_sha256'] = sha(r['source'])
        p = prev.get(r['id'])
        if p and p['source_sha256'] == r['source_sha256']:
            for k in ('target', 'disposition', 'review', 'review_source_sha256', 'reason'):
                r[k] = p[k]
            if p.get('context') and p['context'] != r['context'] and p['context'].startswith(r['context']):
                r['context'] = p['context']
        else:
            blank = r['source'].strip() == ''
            r.update(target=r['source'] if blank else None,
                     disposition='keep_source' if blank else 'untranslated',
                     review='draft', review_source_sha256=None,
                     reason='blank subtitle cue' if blank else '')
        out.append(r)
    return out


if __name__ == '__main__':
    orig, path = sys.argv[1], sys.argv[2]
    old = json.load(open(path, encoding='utf-8')) if os.path.exists(path) else None
    d4 = open(os.path.join(orig, 'DBASE400.DAT'), 'rb').read()
    cat = dict(schema_version=1, locale='zh-CN',
               source_revision='DBASE400.DAT sha256 ' + hashlib.sha256(d4).hexdigest()[:16] + ' (ROTH F1.4, GOG/Steam)',
               strings=merge(extract(orig), old))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(cat, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print(len(cat['strings']), 'strings')
