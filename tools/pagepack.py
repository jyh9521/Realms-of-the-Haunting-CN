"""Put the redrawn DBASE300 document pages into the game data.

The original DBASE300.DAT is only ever extended: new page records go after its
last byte, and the page lists in DBASE100.DAT are pointed at them. The package
ships just those added records, so the original file can be restored by cutting
it back to its original length.
"""
import glob
import os
import struct

import numpy as np

import pages

SHA256 = '2c38779ff00a8b3e60aad841d6b30120b9d7bd1f5f90444cb43b9b044edfdbd2'
SIZE = 22012910
MAX_RECORD = 0x7FFFFFF


def page_refs(d1, d3_size=SIZE):
    """{page offset: [positions in DBASE100]} from every page list.

    A page list is a dword 0x07nnnnnn (nnnnnn = byte length of the list, itself
    included) followed by the pages as file offset / 8.
    """
    refs = {}
    for p in range(0, len(d1) - 7, 4):
        head = struct.unpack_from('<I', d1, p)[0]
        n = head & 0xFFFFFF
        if head >> 24 != 7 or n < 8 or n % 4 or p + n > len(d1):
            continue
        vals = struct.unpack_from('<%dI' % (n // 4 - 1), d1, p + 4)
        if any(not 0 < v * 8 < d3_size for v in vals):
            continue
        for i, v in enumerate(vals):
            refs.setdefault(v * 8, []).append(p + 4 + i * 4)
    return refs


def load_rendered(folder):
    return {int(os.path.basename(f).split('.')[0], 16): np.load(f)
            for f in sorted(glob.glob(os.path.join(folder, '*.idx.npy')))}


def closeup_refs(d1, off):
    """Positions in DBASE100 of the item records that show the clip at `off`."""
    n, t = struct.unpack_from('<II', d1, 16)
    recs = struct.unpack_from('<%dI' % n, d1, t)
    return sorted({r + 8 for r in recs if struct.unpack_from('<I', d1, r + 8)[0] * 8 == off - 4})


def load_clips(folder):
    return {int(os.path.basename(f).split('.')[0], 16): open(f, 'rb').read()
            for f in sorted(glob.glob(os.path.join(folder, '*.gdv')))}


def build(d3, d1, rendered, clips=None):
    """Return (bytes to append to DBASE300, patched DBASE100, {old offset: new offset})."""
    d1 = bytearray(d1)
    refs = page_refs(d1, len(d3))
    tail = bytearray(b'\0' * (-len(d3) % 8))
    moved = {}
    for off, idx in sorted(rendered.items()):
        head, old, _ = pages.read_page(d3, off)
        if old.shape != idx.shape:
            raise SystemExit('page %07X: size changed' % off)
        if off not in refs:
            raise SystemExit('page %07X is not referenced by DBASE100' % off)
        new = len(d3) + len(tail)
        rec = pages.write_record(head, idx)
        tail += rec + b'\0' * (-len(rec) % 8)
        for r in refs[off]:
            struct.pack_into('<I', d1, r, new // 8)
        moved[off] = new
    for off, clip in sorted((clips or {}).items()):  # turning item close-ups
        places = closeup_refs(d1, off)
        if not places:
            raise SystemExit('close-up %07X is not referenced by DBASE100' % off)
        new = len(d3) + len(tail)
        rec = struct.pack('<I', len(clip)) + clip
        tail += rec + b'\0' * (-len(rec) % 8)
        for r in places:
            struct.pack_into('<I', d1, r, new // 8)
        moved[off] = new + 4
    return bytes(tail), bytes(d1), moved
