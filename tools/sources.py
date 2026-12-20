"""Keep the game's English out of the repository.

python tools/sources.py export                 translations only -> locales/zh-CN/translations/*.json
python tools/sources.py import <orig folder>   rebuild the full files from them

The full files (catalog.json, pages.json, films.json, textures.json, closeups.json)
hold the English next to the Chinese and stay local. catalog.json gets its English
back from the original game files. For the picture texts the English was read off the
pictures, so a rebuilt file has only its SHA-256; nothing but check_project.py needs it.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOC = os.path.join(ROOT, 'locales', 'zh-CN')
KINDS = {'catalog': 'strings', 'pages': 'pages', 'films': 'films', 'textures': 'textures', 'closeups': 'closeups'}
ENGLISH = ('source', 'transcription')


def full(name):
    return os.path.join(LOC, 'catalog.json') if name == 'catalog' else os.path.join(LOC, name, name + '.json')


def read(path):
    return json.load(open(path, encoding='utf-8'))


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write('\n')


def export():
    for name, key in KINDS.items():
        data = read(full(name))
        rows = []
        for u in data[key]:
            r = {k: v for k, v in u.items() if k not in ENGLISH}
            if u['disposition'] == 'keep_source':
                r['target'] = None  # same as the English
            rows.append(r)
        data[key] = rows
        write(os.path.join(LOC, 'translations', name + '.json'), data)
        print(name, len(rows))


def restore(orig):
    import extract
    for name, key in KINDS.items():
        if os.path.exists(full(name)):
            sys.exit('%s exists already; move it away first' % full(name))
    for name, key in KINDS.items():
        data = read(os.path.join(LOC, 'translations', name + '.json'))
        if name == 'catalog':
            rows = extract.merge(extract.extract(orig), data)
            lost = [r['id'] for r in rows if r['disposition'] == 'untranslated']
            assert not lost and len(rows) == len(data[key]), lost[:5]
            for r in rows:
                if r['disposition'] == 'keep_source':
                    r['target'] = r['source']
            data[key] = rows
        write(full(name), data)
        print(name, len(data[key]))


if __name__ == '__main__':
    if sys.argv[1] == 'export':
        export()
    else:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        restore(sys.argv[2])
