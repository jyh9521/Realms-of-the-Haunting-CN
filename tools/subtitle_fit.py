"""Fit new subtitle times for films whose original timing is off.

python tools/subtitle_fit.py <orig folder> <catalog.json> <folder of word timings> <out json>

Some films in the original release show their subtitles seconds after the words are
spoken, or drift later and later (they look timed for 10 units a second, the player
counts 9.6). For each film the start of every matched cue is fitted against the start
of its words with a straight line, ignoring cues more than 1.5 s off the line. A film
gets the line when that removes most of its faults: every record of the film, blank
ones included, is moved along it, so the authored lengths and gaps keep their
proportions.

After that, a single cue still more than 1 s late is moved to its first word when
that word is clearly timed (the recogniser gave it under 0.7 s), the cue before it
has finished speaking by then and has been up for at least a second. Its blank record before it moves along if needed.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import subtitle_timing as st  # noqa: E402
from subtime import retimed, shown_at, sub_ticks  # noqa: E402

LEAD = 0.1          # show a cue this long before the first word


def fit(cues):
    pts = np.array([(c['t'], c['speech'][0]) for c in cues if 'speech' in c], float)
    if len(pts) < 3:
        return None
    keep = np.ones(len(pts), bool)
    for _ in range(5):
        if keep.sum() < 3:
            return None
        if np.ptp(pts[keep, 0]) < 50:
            a = 1 / 9.6
            b = np.median(pts[keep, 1] - a * pts[keep, 0])
        else:
            a, b = np.polyfit(pts[keep, 0], pts[keep, 1], 1)
        res = pts[:, 1] - (a * pts[:, 0] + b)
        new = np.abs(res - np.median(res[keep])) < 1.5
        if (new == keep).all():
            break
        keep = new
    return [round(float(a), 5), round(float(b - LEAD), 3)]


def faults(cues):
    return sum(c['verdict'] not in ('ok', 'unchecked') for c in cues)


def apply(recs, key, m):
    return [(retimed(t, key, {key: m}, i), x) for i, (t, x) in enumerate(recs)]


def single(recs, key, m, asr):
    """Move single late cues; returns the 'cues' part of m."""
    cur = apply(recs, key, m)
    cues = st.check(cur, asr)
    moved = {}
    for k, c in enumerate(cues):
        if not c['verdict'].startswith('late'):
            continue
        first = c['first']
        if first[1] - first[0] > 0.7:
            continue
        new = round(first[0] - LEAD, 2)
        i = c['i']
        prev = cues[k - 1] if k else None
        if prev and ('speech' in prev and prev['speech'][1] > new or new < prev['show'] + 1.0):
            continue
        times = [shown_at(t) for t, _ in cur]
        lo = times[i - 2] if i >= 2 and prev and prev['i'] == i - 2 else 0
        if i >= 1 and not cur[i - 1][1].strip() and times[i - 1] > new:
            if new <= lo:
                continue
            moved[str(i - 1)] = new
        elif i >= 1 and times[i - 1] > new:
            continue
        moved[str(i)] = new
    return moved


def main():
    orig, catalog, asr_dir, out = sys.argv[1:5]
    result = {}
    for name, (key, recs) in sorted(st.sequences(orig).items()):
        p = os.path.join(asr_dir, name + '.json')
        if not os.path.exists(p) or not any(t.strip() for _, t in recs):
            continue
        asr = json.load(open(p, encoding='utf-8'))
        before = st.check(recs, asr)
        bad = faults(before)
        if not bad:
            continue
        m = {}
        line = fit(before)
        if line:
            after = faults(st.check(apply(recs, key, {'line': line}), asr))
            if after <= bad / 2 and bad - after >= 2:
                m['line'] = line
        cues = single(recs, key, m, asr)
        if cues:
            m['cues'] = cues
        if not m:
            print('%-9s faults %2d, left as it was' % (name, bad))
            continue
        new = apply(recs, key, m)
        if any(a[0] > b[0] for a, b in zip(new, new[1:])):
            raise SystemExit('%s: records out of order' % name)
        print('%-9s faults %2d -> %2d%s%s' % (name, bad, faults(st.check(new, asr)),
                                           '  line %.4f s/unit %+.2f s' % tuple(m['line']) if 'line' in m else '',
                                           '  %d records moved alone' % len(m.get('cues', {}))))
        if key in result and result[key] != m:
            print('   sequence shared with another film that needs other times, left as it was')
            result[key] = None
            continue
        result[key] = m
    result = {k: v for k, v in result.items() if v}
    json.dump(result, open(out, 'w', encoding='utf-8', newline='\n'), indent=1, sort_keys=True)
    open(out, 'a', encoding='utf-8', newline='\n').write('\n')


if __name__ == '__main__':
    main()
