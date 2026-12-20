"""Parser for ROTH DBASE400.DAT (text resources)."""
import struct

def parse(d):
    """Return list of entries in file order.
    kind 'std': dict(off, snd, color, slot, raw)   raw = string bytes without NUL
    kind 'sub': dict(off, recs=[(rec_off, reclen, time, color, raw)], end)
    """
    out = []
    p = 8
    n = len(d)
    while p < n:
        snd, ln, col = struct.unpack_from('<IHH', d, p)
        s = d[p + 8:p + 8 + ln]
        nxt = p + ((8 + ln + 3) & ~3)
        looks_std = 0 < ln < 4000 and p + 8 + ln <= n and s.endswith(b'\0') and b'\0' not in s[:-1]
        if looks_std:
            out.append(dict(kind='std', off=p, snd=snd, color=col, len=ln, slot=nxt - p - 8, raw=s[:-1]))
            p = nxt
            continue
        # subtitle sequence
        recs = []
        q = p
        while True:
            rl, t = struct.unpack_from('<HH', d, q)
            if rl == 0 and t == 0xffff:
                q += 4
                break
            col = d[q + 4]
            body = d[q + 5:q + rl]
            z = body.index(b'\0')
            recs.append(dict(off=q, len=rl, time=t, color=col, raw=body[:z], tail=body[z:]))
            q += rl
        out.append(dict(kind='sub', off=p, recs=recs, end=q))
        p = q
    return out

if __name__ == '__main__':
    import sys
    d = open(sys.argv[1], 'rb').read()
    es = parse(d)
    print(len(es), sum(e['kind'] == 'sub' for e in es), sum(len(e['recs']) for e in es if e['kind'] == 'sub'))
