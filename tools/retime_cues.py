"""Set the start and end of added subtitle cues from word timings.

python tools/retime_cues.py <added track json> <word timings json>

Cues are grouped by their English sentence. Each group starts with its first matched
word and ends with its last; a group split over several cues is divided at the pause
between words closest to the share of Chinese text each part carries. Groups whose
words are not found keep their times. Short cues are held longer when there is room.
"""
import difflib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from subtitle_timing import words  # noqa: E402

LEAD, HOLD, GAP = 0.1, 0.5, 0.1    # seconds before the words, after them, between cues
READ = 7                           # Chinese characters read per second


def main():
    path, asr_path = sys.argv[1:3]
    tr = json.load(open(path, encoding='utf-8'))
    heard = [(w0, w1, w) for s in json.load(open(asr_path, encoding='utf-8'))
             for (w0, w1, t) in s['words'] for w in words(t)]
    groups = []
    for cue in tr['cues']:
        if groups and groups[-1][0]['source'] == cue['source']:
            groups[-1].append(cue)
        else:
            groups.append([cue])
    said = [(k, w) for k, g in enumerate(groups) for w in words(g[0]['source'])]
    sm = difflib.SequenceMatcher(None, [w for _, w in said], [w for _, _, w in heard], autojunk=False)
    hit = {}
    for a, b, n in sm.get_matching_blocks():
        for j in range(n):
            hit.setdefault(said[a + j][0], []).append(b + j)
    spans = []
    for k, g in enumerate(groups):
        h = hit.get(k, [])
        if len(h) < 0.4 * len(words(g[0]['source'])) or len(h) < 2:
            spans.append(None)
            continue
        spans.append((h[0], h[-1]))
    changed = 0
    for k, g in enumerate(groups):
        if spans[k] is None:
            continue
        i0, i1 = spans[k]
        start, end = heard[i0][0], heard[i1][1]
        nxt = next((heard[spans[j][0]][0] for j in range(k + 1, len(groups)) if spans[j]), None)
        prev_end = groups[k - 1][-1]['end'] if k else 0
        start = max(start - LEAD, prev_end + GAP if k else 0)
        end = end + HOLD if nxt is None else min(end + HOLD, nxt - LEAD - GAP)
        cuts = [start]
        size = [len(c['target']) for c in g]
        for p in range(1, len(g)):
            want = heard[i0][0] + (heard[i1][1] - heard[i0][0]) * sum(size[:p]) / sum(size)
            gaps = [(abs((heard[i][1] + heard[i + 1][0]) / 2 - want) - 2 * (heard[i + 1][0] - heard[i][1]), i)
                    for i in range(i0, i1)]
            i = min(gaps)[1] if gaps else i0
            cuts.append(max(cuts[-1] + 0.5, (heard[i][1] + heard[i + 1][0]) / 2 if gaps else want))
        cuts.append(end)
        for p, c in enumerate(g):
            new = (round(cuts[p], 2), round(cuts[p + 1], 2))
            if (c['start'], c['end']) != new:
                changed += 1
            c['start'], c['end'] = new
    # short cues stay up a little longer when the next one leaves room
    cues = tr['cues']
    for k, c in enumerate(cues):
        want = c['start'] + max(1.2, len(c['target']) / READ)
        limit = cues[k + 1]['start'] - GAP if k + 1 < len(cues) else want
        if c['end'] < want and c['end'] < limit:
            c['end'] = round(min(want, limit), 2)
    json.dump(tr, open(path, 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, indent=1)
    open(path, 'a', encoding='utf-8', newline='\n').write('\n')
    print('%d cues, %d groups, %d without matched words, %d retimed'
          % (len(tr['cues']), len(groups), spans.count(None), changed))


if __name__ == '__main__':
    main()
