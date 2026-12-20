"""Write docs/GLOSSARY.md from locales/zh-CN/glossary.json.

python tools/glossary.py
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'docs', 'GLOSSARY.md')
HEAD = '''# 名词表

人名、地名、物品和专有概念的统一译法，共 %d 条。要改译法，先改 `locales/zh-CN/glossary.json`，再运行 `python tools/glossary.py` 更新本页。
'''


def text():
    terms = json.load(open(os.path.join(ROOT, 'locales', 'zh-CN', 'glossary.json'), encoding='utf-8'))['terms']
    out = [HEAD % len(terms)]
    for c in dict.fromkeys(t['category'] for t in terms):
        out.append('## %s\n\n| 英文 | 中文 | 备注 |\n|---|---|---|' % c)
        out += ['| %s | %s | %s |' % (t['en'], t['target'], t.get('note', '')) for t in terms if t['category'] == c]
        out.append('')
    return '\n'.join(out)


if __name__ == '__main__':
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text())
