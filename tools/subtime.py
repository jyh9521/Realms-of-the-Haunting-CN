"""Time fields of film subtitle records.

The player adds rate/fps sound samples to a counter before each frame and shows a
record once counter // 2205 + 1 reaches its time field, so one unit is 2205 samples
(0.104 s at 21168 Hz), not one frame.
"""
import json
import os

FPS, RATE = 12, 21168


def sub_ticks(sec, rate=RATE, fps=FPS):
    """Time field of a record that should appear sec seconds into the film."""
    return int((sec * fps + 1) * (rate // fps) // 2205) + 1


def shown_at(t, rate=RATE, fps=FPS):
    """Seconds into the film at which a record with time field t appears."""
    f = 0
    while (f + 1) * (rate // fps) // 2205 + 1 < t:
        f += 1
    return f / fps


def load_moves(catalog):
    """Corrected timing of original subtitle sequences.

    {'D400:xxxxx': {'line': [seconds per unit, offset], 'cues': {record index: seconds}}}
    'line' moves every record of the sequence; 'cues' then sets single records.
    """
    p = os.path.join(os.path.dirname(catalog), 'subtitle_timing.json')
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}


def retimed(t, key, moves, i):
    """Time field of record i of sequence key, original time field t."""
    m = moves.get(key)
    if not m:
        return t
    if str(i) in m.get('cues', {}):
        return sub_ticks(m['cues'][str(i)])
    if 'line' in m:
        a, b = m['line']
        return sub_ticks(max(0.0, a * t + b))
    return t
