"""Minimal reader for the DOS/4GW LE executable used by ROTH.EXE.

Loads every object into a flat memory image at its linear base address and
applies internal fixups, so disassembly shows real target addresses.
"""
import struct


class LE:
    def __init__(self, path):
        self.path = path
        self.d = d = open(path, 'rb').read()
        self.le = le = struct.unpack_from('<I', d, 0x3c)[0]
        assert d[le:le + 2] == b'LE'
        g = lambda o: struct.unpack_from('<I', d, le + o)[0]
        self.npages = g(0x14)
        self.pagesize = g(0x28)
        self.lastpage = g(0x2c)
        self.eip_obj, self.eip = g(0x18), g(0x1c)
        self.objtab, self.nobj = g(0x40), g(0x44)
        self.pagemap = g(0x48)
        self.fpt, self.frt = g(0x68), g(0x6c)
        self.datapages = g(0x80)
        self.objs = []
        for i in range(self.nobj):
            vs, base, fl, pi, pc, _ = struct.unpack_from('<6I', d, le + self.objtab + i * 24)
            self.objs.append(dict(vsize=vs, base=base, flags=fl, pi=pi, pc=pc))
        self.fixups = []  # (page_index(1-based), src_off_in_page, type, flags, tobj, toff)
        self._parse_fixups()

    def page_file_off(self, logical_page):
        # page map entry: 3-byte big-endian-ish page number + flags (LE format)
        e = self.d[self.le + self.pagemap + (logical_page - 1) * 4:][:4]
        num = (e[0] << 16) | (e[1] << 8) | e[2]
        return self.datapages + (num - 1) * self.pagesize

    def _parse_fixups(self):
        d, le = self.d, self.le
        for p in range(1, self.npages + 1):
            a = struct.unpack_from('<I', d, le + self.fpt + (p - 1) * 4)[0]
            b = struct.unpack_from('<I', d, le + self.fpt + p * 4)[0]
            pos = le + self.frt + a
            end = le + self.frt + b
            while pos < end:
                st, fl = d[pos], d[pos + 1]
                pos += 2
                if st & 0x20:
                    cnt = d[pos]; pos += 1
                    srcs = None
                else:
                    srcs = [struct.unpack_from('<h', d, pos)[0]]; pos += 2
                assert fl & 3 == 0, 'only internal fixups supported'
                if fl & 0x40:
                    tobj = struct.unpack_from('<H', d, pos)[0]; pos += 2
                else:
                    tobj = d[pos]; pos += 1
                if (st & 0xf) == 2:
                    toff = 0
                elif fl & 0x10:
                    toff = struct.unpack_from('<I', d, pos)[0]; pos += 4
                else:
                    toff = struct.unpack_from('<H', d, pos)[0]; pos += 2
                if srcs is None:
                    srcs = list(struct.unpack_from('<%dh' % cnt, d, pos)); pos += 2 * cnt
                for s in srcs:
                    self.fixups.append((p, s, st & 0xf, fl, tobj, toff))

    def image(self):
        """Return dict base->bytearray of loaded objects with fixups applied."""
        mem = {}
        page_owner = {}
        for i, o in enumerate(self.objs):
            buf = bytearray(max(o['vsize'], o['pc'] * self.pagesize))
            for k in range(o['pc']):
                lp = o['pi'] + k
                fo = self.page_file_off(lp)
                size = self.pagesize
                if lp == self.npages:
                    size = self.lastpage
                buf[k * self.pagesize:k * self.pagesize + size] = self.d[fo:fo + size]
                page_owner[lp] = (i, k)
            mem[o['base']] = buf
        for (p, s, t, fl, tobj, toff) in self.fixups:
            oi, k = page_owner[p]
            buf = mem[self.objs[oi]['base']]
            off = k * self.pagesize + s
            tgt = self.objs[tobj - 1]['base'] + toff
            if off < 0 or off + 4 > len(buf):
                continue
            if t == 7:
                struct.pack_into('<I', buf, off, tgt)
            elif t == 8:
                src = self.objs[oi]['base'] + off + 4
                struct.pack_into('<i', buf, off, tgt - src)
            elif t == 6:
                struct.pack_into('<I', buf, off, tgt)
            elif t == 5 or t == 2:
                pass  # 16-bit selector: leave
        self.mem = mem
        return mem

    def read(self, addr, n):
        for base, buf in self.mem.items():
            if base <= addr < base + len(buf):
                o = addr - base
                return bytes(buf[o:o + n])
        raise KeyError(hex(addr))

    def file_off(self, addr):
        """Map a linear address to file offset (initialized data only)."""
        for o in self.objs:
            if o['base'] <= addr < o['base'] + o['pc'] * self.pagesize:
                rel = addr - o['base']
                k = rel // self.pagesize
                return self.page_file_off(o['pi'] + k) + rel % self.pagesize
        return None

    def addr_of(self, fileoff):
        for o in self.objs:
            for k in range(o['pc']):
                fo = self.page_file_off(o['pi'] + k)
                if fo <= fileoff < fo + self.pagesize:
                    return o['base'] + k * self.pagesize + (fileoff - fo)
        return None


class LEBuilder:
    """Editable model of an LE file: objects as page byte lists plus fixups.

    Fixups are kept as (obj_index0, page_in_obj, srcoff, tobj, toff).
    """

    def __init__(self, src: LE):
        self.src = src
        self.stub = src.d[:src.le]
        self.hdr = bytearray(src.d[src.le:src.le + 0xc4])
        d, le = src.d, src.le
        self.resname_entry = d[le + 0x250:le + 0x259]  # resident names + entry table
        self.objs = []
        logical_to = {}
        for i, o in enumerate(src.objs):
            pages = []
            for k in range(o['pc']):
                lp = o['pi'] + k
                fo = src.page_file_off(lp)
                size = src.pagesize if lp != src.npages else src.lastpage
                pages.append(bytearray(d[fo:fo + size]))
                logical_to[lp] = (i, k)
            self.objs.append(dict(vsize=o['vsize'], base=o['base'], flags=o['flags'], pages=pages))
        self.fixups = []
        for (p, s, t, fl, tobj, toff) in src.fixups:
            assert t == 7
            oi, k = logical_to[p]
            self.fixups.append((oi, k, s, tobj, toff))

    # -- helpers on linear addresses (preferred bases) --
    def _loc(self, addr):
        for i, o in enumerate(self.objs):
            if o['base'] <= addr < o['base'] + len(o['pages']) * 4096:
                rel = addr - o['base']
                return i, rel // 4096, rel % 4096
        raise KeyError(hex(addr))

    def write(self, addr, data):
        """Write bytes; drop fixups whose 4 target bytes overlap the written range."""
        end = addr + len(data)
        for j, b in enumerate(data):
            i, k, off = self._loc(addr + j)
            pg = self.objs[i]['pages'][k]
            if len(pg) < 4096:
                pg.extend(b'\0' * (4096 - len(pg)))
            pg[off] = b
        keep = []
        for f in self.fixups:
            oi, k, s, tobj, toff = f
            fa = self.objs[oi]['base'] + k * 4096 + s
            if fa < end and fa + 4 > addr:
                continue
            keep.append(f)
        self.fixups = keep

    def read(self, addr, n):
        out = bytearray()
        for j in range(n):
            i, k, off = self._loc(addr + j)
            pg = self.objs[i]['pages'][k]
            out.append(pg[off] if off < len(pg) else 0)
        return bytes(out)

    def add_fixup(self, addr, target_addr):
        """32-bit offset fixup at addr pointing at target linear address."""
        i, k, s = self._loc(addr)
        ti = None
        for j, o in enumerate(self.objs):
            if o['base'] <= target_addr < o['base'] + max(o['vsize'], len(o['pages']) * 4096) + 1:
                ti = j
        assert ti is not None, hex(target_addr)
        toff = target_addr - self.objs[ti]['base']
        self.fixups.append((i, k, s, ti + 1, toff))
        if s > 4092:  # spans into next page
            self.fixups.append((i, k + 1, s - 4096, ti + 1, toff))
        # store value so preferred-base image is consistent
        import struct as _s
        self.write_raw(addr, _s.pack('<I', target_addr))

    def write_raw(self, addr, data):
        for j, b in enumerate(data):
            i, k, off = self._loc(addr + j)
            pg = self.objs[i]['pages'][k]
            if len(pg) < 4096:
                pg.extend(b'\0' * (4096 - len(pg)))
            pg[off] = b

    def grow(self, obj_index, new_vsize):
        o = self.objs[obj_index]
        o['vsize'] = max(o['vsize'], new_vsize)

    def ensure_pages(self, obj_index, npages):
        o = self.objs[obj_index]
        while len(o['pages']) < npages:
            if o['pages'] and len(o['pages'][-1]) < 4096:
                o['pages'][-1].extend(b'\0' * (4096 - len(o['pages'][-1])))
            o['pages'].append(bytearray(4096))

    def add_object(self, base, data, flags=0x2043):
        pages = [bytearray(data[i:i + 4096]) for i in range(0, len(data), 4096)]
        self.objs.append(dict(vsize=len(data), base=base, flags=flags, pages=pages))
        return len(self.objs) - 1

    def build(self):
        import struct as S
        # logical page numbering
        npages = sum(len(o['pages']) for o in self.objs)
        pi = 1
        objtab = bytearray()
        firstpage = []
        for o in self.objs:
            firstpage.append(pi)
            objtab += S.pack('<6I', o['vsize'], o['base'], o['flags'], pi, len(o['pages']), 0)
            pi += len(o['pages'])
        pagemap = bytearray()
        for p in range(1, npages + 1):
            pagemap += bytes([(p >> 16) & 0xff, (p >> 8) & 0xff, p & 0xff, 0])
        # fixups per logical page
        per = [[] for _ in range(npages + 1)]
        for (oi, k, s, tobj, toff) in self.fixups:
            per[firstpage[oi] + k].append((s, tobj, toff))
        frt = bytearray()
        fpt = bytearray()
        for p in range(1, npages + 1):
            fpt += S.pack('<I', len(frt))
            for (s, tobj, toff) in sorted(per[p]):
                if toff > 0xffff:
                    frt += S.pack('<BBhBI', 7, 0x10, s, tobj, toff)
                else:
                    frt += S.pack('<BBhBH', 7, 0x00, s, tobj, toff)
        fpt += S.pack('<I', len(frt))
        hdr = bytearray(self.hdr)
        o_objtab = 0xc4
        o_pagemap = o_objtab + len(objtab)
        o_res = o_pagemap + len(pagemap)
        o_entry = o_res + 8
        o_fpt = o_res + len(self.resname_entry)
        o_frt = o_fpt + len(fpt)
        o_imp = o_frt + len(frt)
        loader_end = o_fpt
        le_off = len(self.stub)
        datapages = (le_off + o_imp + 0x1ff) & ~0x1ff
        last = self.objs[-1]['pages'][-1]
        lastsize = len(last)
        def P(o, v): S.pack_into('<I', hdr, o, v)
        P(0x14, npages); P(0x2c, lastsize)
        P(0x30, o_imp - o_fpt)  # fixup section size
        P(0x38, loader_end - o_objtab)
        P(0x40, o_objtab); P(0x44, len(self.objs)); P(0x48, o_pagemap)
        P(0x50, o_res); P(0x58, o_res); P(0x5c, o_entry)
        P(0x68, o_fpt); P(0x6c, o_frt); P(0x70, o_imp); P(0x78, o_imp)
        P(0x80, datapages)
        out = bytearray(self.stub) + hdr + objtab + pagemap + self.resname_entry + fpt + frt
        out += b'\0' * (datapages - len(out))
        for oi, o in enumerate(self.objs):
            for k, pg in enumerate(o['pages']):
                islast = (oi == len(self.objs) - 1 and k == len(o['pages']) - 1)
                if islast:
                    out += pg
                else:
                    out += pg + b'\0' * (4096 - len(pg))
        return bytes(out)
