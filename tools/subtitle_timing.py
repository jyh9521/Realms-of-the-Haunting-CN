"""Compare when each film subtitle is shown with when the words are spoken.

python tools/subtitle_timing.py <orig folder> <catalog.json> <folder of word timings> [report.json]

The word timings come from speech recognition of each film's sound (one JSON per film,
segments with words as [start, end, word]). The display time of a record is worked out
the way the player does it (see subtime.py), after the corrections in
subtitle_timing.json next to the catalog.
Each cue's English words are matched to the recognised words in order; cues with too
few matched words are listed as unchecked rather than judged.
"""
import difflib
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
import dbase400  # noqa: E402
import extract  # noqa: E402
from subtime import load_moves, retimed, shown_at, sub_ticks  # noqa: E402

LATE, EARLY, CUT = 1.0, 1.5, 1.0     # seconds allowed


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower().replace("'", ''))


def sequences(orig):
    """{film: (sequence key, [(time field, English text)])} for the original subtitles."""
    d1 = open(os.path.join(orig, 'DBASE100.DAT'), 'rb').read()
    d4 = open(os.path.join(orig, 'DBASE400.DAT'), 'rb').read()
    ents = {e['off']: e for e in dbase400.parse(d4) if e['kind'] == 'sub'}
    out = {}
    for c in extract.cutscenes(d1):
        if c['sub'] and c['name'] not in out:
            recs = ents[c['sub']]['recs']
            out[c['name']] = ('D400:%05X' % c['sub'],
                              [(r['time'], r['raw'].decode('latin-1').replace('^^', ' ')) for r in recs])
    return out


def tracks(orig, catalog, moves=None):
    out = {}
    for name, (key, recs) in sequences(orig).items():
        out[name] = [(retimed(t, key, moves or {}, i), text) for i, (t, text) in enumerate(recs)]
    for f in sorted(glob.glob(os.path.join(os.path.dirname(catalog), 'added', '*.json'))):
        tr = json.load(open(f, encoding='utf-8'))
        recs = []
        ticks = lambda sec: sub_ticks(sec, tr['rate'], tr['fps'])  # noqa: E731
        for k, cue in enumerate(tr['cues']):
            # a sentence split over several cues is checked as one
            if k and cue['source'] == tr['cues'][k - 1]['source'] and recs[-1][0] == ticks(cue['start']):
                recs[-1] = (ticks(cue['end']), '')
                continue
            recs += [(ticks(cue['start']), cue['source']), (ticks(cue['end']), '')]
        out[tr['video']] = recs
    return out


def check(recs, asr):
    heard = [(w0, w1, w) for s in asr for (w0, w1, t) in s['words'] for w in words(t)]
    cues = []
    for i, (t, text) in enumerate(recs):
        if not text.strip():
            continue
        end = shown_at(recs[i + 1][0]) if i + 1 < len(recs) else None
        cues.append(dict(i=i, t=t, text=text, show=shown_at(t), hide=end, words=words(text)))
    said = [(k, w) for k, c in enumerate(cues) for w in c['words']]
    sm = difflib.SequenceMatcher(None, [w for _, w in said], [w for _, _, w in heard], autojunk=False)
    hit = {}
    for a, b, n in sm.get_matching_blocks():
        for j in range(n):
            hit.setdefault(said[a + j][0], []).append(heard[b + j])
    for k, c in enumerate(cues):
        h = hit.get(k, [])
        c['matched'] = len(h) / max(1, len(c['words']))
        if len(h) < 2 and c['matched'] < 0.5 or c['matched'] < 0.4:
            c['verdict'] = 'unchecked'
            continue
        # the recogniser often stretches a word that follows a silence back over it
        c['first'] = h[0][:2]
        c['speech'] = (max(h[0][0], h[0][1] - 0.6), h[-1][1])
        late = c['show'] - c['speech'][0]
        faults = []
        if late > LATE:
            faults.append('late %.1fs' % late)
        if -late > EARLY:
            faults.append('early %.1fs' % -late)
        if c['hide'] is not None and h[-1][1] - c['hide'] > CUT:
            faults.append('hidden %.1fs before the words end' % (h[-1][1] - c['hide']))
        c['verdict'] = ', '.join(faults) or 'ok'
    return cues


def main():
    orig, catalog, asr_dir = sys.argv[1:4]
    moves = load_moves(catalog)
    report = {}
    total = {}
    for name, recs in sorted(tracks(orig, catalog, moves).items()):
        p = os.path.join(asr_dir, name + '.json')
        if not os.path.exists(p) or not any(t.strip() for _, t in recs):
            continue
        cues = check(recs, json.load(open(p, encoding='utf-8')))
        report[name] = cues
        for c in cues:
            v = 'ok' if c['verdict'] == 'ok' else 'unchecked' if c['verdict'] == 'unchecked' else 'fault'
            total[v] = total.get(v, 0) + 1
            if v == 'fault':
                print('%-9s %6.1fs %s | %s' % (name, c['show'], c['verdict'], c['text'][:60]))
    print('films %d, cues %s' % (len(report), total))
    if len(sys.argv) > 4:
        json.dump(report, open(sys.argv[4], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return total.get('fault', 0)


if __name__ == '__main__':
    sys.exit(1 if main() else 0)
