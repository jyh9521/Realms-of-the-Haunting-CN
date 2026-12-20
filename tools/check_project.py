"""Project-level text checks, on top of the shared contract in tools/contract.

python tools/check_project.py

  * catalog.json and the four image-text files against the data contract and the
    Chinese punctuation rule; printf-style strings are split into visible text first
  * the glossary: an entry whose English has the term must have the agreed Chinese
  * inputs.json: size and SHA-256 of the original files and the fonts
  * images.json: every image text is listed once, with a reason when left as it is
Exit status 0 only when nothing is wrong. Reports review states as they are.
"""
import collections
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'contract'))
from locale_policies import check_locale  # noqa: E402
from validate_catalog import ENTRY_FIELDS, validate_catalog  # noqa: E402

LOC = os.path.join(ROOT, 'locales', 'zh-CN')
PRINTF = re.compile(r'%(?:\d+)?[sd]')
# the engine's own printf calls: the only strings with placeholders
FORMATS = {'D400:003A8', 'D400:003C4', 'D400:003E8', 'D400:00430', 'EXE:70A21', 'EXE:70A2F'}


def load(*p):
    return json.load(open(os.path.join(LOC, *p), encoding='utf-8'))


def main():
    errors, units = [], []
    for name in ('catalog', 'pages', 'films', 'textures', 'closeups'):
        data = load('catalog.json') if name == 'catalog' else load(name, name + '.json')
        rows = data['strings' if name == 'catalog' else name]
        units += rows
        plain = dict(schema_version=data['schema_version'], locale=data['locale'], source_revision=data['source_revision'],
                     strings=[{k: u[k] for k in ENTRY_FIELDS} for u in rows])
        for e in validate_catalog(plain):
            if 'apparent markup' in e and e.split(': zh_style_review')[0] in FORMATS:
                continue
            errors.append('%s: %s' % (name, e))
        c = collections.Counter(u['disposition'] for u in rows)
        r = collections.Counter(u['review'] for u in rows)
        print('%-9s %5d entries  %s  review %s' % (name, len(rows), dict(c), dict(r)))
    by_id = {u['id']: u for u in units}
    for i in sorted(FORMATS):
        u = by_id[i]
        if PRINTF.findall(u['source']) != PRINTF.findall(u['target']):
            errors.append('%s: placeholders differ' % i)
        # a placeholder stands for a name in the middle of the sentence
        errors += check_locale('zh-CN', dict(u, target=PRINTF.sub('某物', u['target'])))

    terms = load('glossary.json')['terms']
    used = 0
    names = {u['source'].strip().rstrip('.'): u['target'] for u in units if 'item name' in u['context']}
    for t in terms:
        # a name shown in the inventory or topic list has to be exactly the agreed one
        if t['en'] in names and names[t['en']].strip('“”') != t['target'].strip('“”') and not names[t['en']].startswith(t['target']):
            errors.append('glossary: %s is shown as %s' % (t['en'], names[t['en']]))
        if 'match' not in t:
            continue
        rx = re.compile(r'\b(?:%s)\b' % t['match'])
        for u in units:
            if u['disposition'] != 'translated' or not rx.search(u['source']):
                continue
            used += 1
            if not any(z in u['target'].replace('\n', '') for z in [t.get('check', t['target'])] + t.get('also', [])) and u['id'] not in t.get('exceptions', {}):
                errors.append('%s: "%s" is not %s' % (u['id'], rx.search(u['source']).group(), t.get('check', t['target'])))
    import glossary
    if not os.path.exists(glossary.OUT) or open(glossary.OUT, encoding='utf-8').read() != glossary.text():
        errors.append('docs/GLOSSARY.md is out of date: run tools/glossary.py')
    print('glossary: %d terms, %d uses checked' % (len(terms), used))

    inv = load('images.json')['assets']
    ids = [a['id'] for a in inv]
    errors += ['images.json: duplicate %s' % i for i, n in collections.Counter(ids).items() if n > 1]
    drawn = {u['id'] for u in units if u.get('scope') == 'included' and u['disposition'] == 'translated'}
    listed = {a['id'] for a in inv if a['scope'] == 'included'}
    errors += ['images.json: %s missing or extra' % i for i in sorted(drawn ^ listed)]
    errors += ['images.json: %s has no reason' % a['id'] for a in inv if a['scope'] != 'included' and not a.get('reason')]
    print('images:', dict(collections.Counter(a['scope'] for a in inv)))

    inputs = json.load(open(os.path.join(ROOT, 'inputs.json'), encoding='utf-8'))
    for x in inputs['files'] + inputs['third_party']:
        p = os.path.join(ROOT, x['path'])
        if not os.path.exists(p):
            errors.append('%s: missing' % x['path'])
        elif hashlib.sha256(open(p, 'rb').read()).hexdigest() != x['sha256']:
            errors.append('%s: not the expected file' % x['path'])
    print('inputs:', len(inputs['files'] + inputs['third_party']), 'files compared')
    for e in errors:
        print('ERROR', e)
    print('FAIL: %d' % len(errors) if errors else 'PASS')
    return bool(errors)


if __name__ == '__main__':
    sys.exit(main())
