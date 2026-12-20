"""Project double-byte code for the patched ROTH renderer.

lead 0xD0..0xFF, trail 0x80..0xCF, index = (lead-0xD0)*80 + (trail-0x80)
0..31  : closing punctuation (never starts a line)
32..47 : opening punctuation (never ends a line)
48..   : every other full-width character, assigned in sorted code-point order
ASCII 0x20..0x7E stays single-byte and uses the original Latin font.
"""
CLOSE = '，。、；：？！）》」』”’…—·～％】〉'
OPEN = '“‘（《「『【〈'
MAX_INDEX = 48 * 80
assert len(CLOSE) <= 32 and len(OPEN) <= 16


def build_map(chars):
    """chars: iterable of full-width characters used by the translation."""
    m = {}
    for i, c in enumerate(CLOSE):
        m[c] = i
    for i, c in enumerate(OPEN):
        m[c] = 32 + i
    rest = sorted(set(c for c in chars if c not in m and ord(c) > 0x7e))
    for i, c in enumerate(rest):
        m[c] = 48 + i
    if len(m) > MAX_INDEX:
        raise ValueError('too many distinct characters: %d > %d' % (len(m), MAX_INDEX))
    return m


def code_bytes(index):
    return bytes([0xD0 + index // 80, 0x80 + index % 80])


def encode(text, cmap):
    out = bytearray()
    for ch in text:
        o = ord(ch)
        if 0x20 <= o <= 0x7e:
            out.append(o)
        elif ch in cmap:
            out += code_bytes(cmap[ch])
        else:
            raise ValueError('unencodable character %r (U+%04X)' % (ch, o))
    return bytes(out)


def decode(data, cmap):
    inv = {v: k for k, v in cmap.items()}
    out = []
    i = 0
    while i < len(data):
        b = data[i]
        if b >= 0xD0 and i + 1 < len(data) and 0x80 <= data[i + 1] < 0xD0:
            out.append(inv[(b - 0xD0) * 80 + data[i + 1] - 0x80])
            i += 2
        else:
            out.append(chr(b))
            i += 1
    return ''.join(out)
