"""Translation batch helpers.

export: python tools/tr_io.py export <catalog> <start> <count>  -> prints untranslated entries
apply : python tools/tr_io.py apply <catalog> <batch.tsv> ...    -> merges "id<TAB>target" lines
A target of "=" keeps the source (keep_source, reason required after a second TAB).
"""
import json
import sys


def load(p):
    return json.load(open(p, encoding='utf-8'))


def save(p, cat):
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(cat, f, ensure_ascii=False, indent=1)
        f.write('\n')


def export(p, start, count, only_untranslated=True):
    cat = load(p)
    rows = [s for s in cat['strings'] if not only_untranslated or s['disposition'] == 'untranslated']
    for s in rows[start:start + count]:
        ctx = s['context'].replace('speaker: ', '').replace(' (colour', ' (c')
        print('%s\t[%s|%s]\t%s' % (s['id'], s['text_role'][0], ctx, s['source']))
    print('# remaining untranslated:', sum(1 for s in cat['strings'] if s['disposition'] == 'untranslated'))


def apply(p, files):
    cat = load(p)
    idx = {s['id']: s for s in cat['strings']}
    n = 0
    for fn in files:
        for ln, line in enumerate(open(fn, encoding='utf-8'), 1):
            line = line.rstrip('\n')
            if not line or line.startswith('#'):
                continue
            parts = line.split('\t')
            if len(parts) < 2 or parts[0] not in idx:
                raise SystemExit('%s:%d bad line: %r' % (fn, ln, line))
            s = idx[parts[0]]
            if parts[1] == '=':
                s.update(target=s['source'], disposition='keep_source', reason=parts[2] if len(parts) > 2 else 'kept as in original')
            else:
                s.update(target=parts[1], disposition='translated', reason='')
            s['review'] = 'draft'
            s['review_source_sha256'] = None
            n += 1
    save(p, cat)
    print('applied', n)


if __name__ == '__main__':
    if sys.argv[1] == 'export':
        export(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
    else:
        apply(sys.argv[2], sys.argv[3:])
