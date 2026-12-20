import sys, struct, capstone
from le import LE
e = LE('../orig/ROTH.EXE'); mem = e.image()
code = mem[0x10000]
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
def refs(val):
    b = struct.pack('<I', val); out = []
    for base, buf in mem.items():
        i = buf.find(b)
        while i >= 0:
            out.append(base + i); i = buf.find(b, i + 1)
    return out
def dis(addr, n=40):
    buf = e.read(addr, n * 8)
    for ins in md.disasm(buf, addr):
        print('%08x: %-24s %s %s' % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str))
        n -= 1
        if n == 0: break
if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'refs':
        for a in sys.argv[2:]: print(a, [hex(x) for x in refs(int(a, 16))])
    elif cmd == 'dis':
        dis(int(sys.argv[2], 16), int(sys.argv[3]) if len(sys.argv) > 3 else 40)
