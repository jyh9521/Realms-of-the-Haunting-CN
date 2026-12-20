"""Offline emulation of ROTH text layout/rendering with Unicorn.

Loads an LE image (fixups applied at preferred bases) and calls:
  layout 0x1F3D3(eax=blocks, edx=outbuf, ebx=src, ecx=width, [esp+4]=max lines)
  draw   0x14D04(eax=str, edx=dest, ebx=pitch, ecx=flags)
"""
import struct

from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EBP,
                               UC_X86_REG_ESI, UC_X86_REG_EDI)

from le import LE

STACK = 0x00F00000
SCRATCH = 0x00E00000
SCREEN = 0x00D00000
RET = 0x00C00000


class Emu:
    def __init__(self, exe):
        self.le = LE(exe)
        mem = self.le.image()
        self.uc = uc = Uc(UC_ARCH_X86, UC_MODE_32)
        for base, buf in mem.items():
            size = (len(buf) + 0xfff) & ~0xfff
            uc.mem_map(base, size)
            uc.mem_write(base, bytes(buf))
        uc.mem_map(STACK - 0x10000, 0x20000)
        uc.mem_map(SCRATCH, 0x10000)
        uc.mem_map(SCREEN, 0x100000)
        uc.mem_map(RET, 0x1000)
        uc.mem_write(RET, b'\xf4')  # hlt

    def call(self, addr, eax=0, ebx=0, ecx=0, edx=0, stack_args=()):
        uc = self.uc
        sp = STACK
        for a in reversed(stack_args):
            sp -= 4
            uc.mem_write(sp, struct.pack('<I', a))
        sp -= 4
        uc.mem_write(sp, struct.pack('<I', RET))
        for r, v in ((UC_X86_REG_EAX, eax), (UC_X86_REG_EBX, ebx), (UC_X86_REG_ECX, ecx),
                     (UC_X86_REG_EDX, edx), (UC_X86_REG_ESP, sp), (UC_X86_REG_EBP, 0),
                     (UC_X86_REG_ESI, 0), (UC_X86_REG_EDI, 0)):
            uc.reg_write(r, v)
        uc.emu_start(addr, RET, count=5_000_000)
        return uc.reg_read(UC_X86_REG_EAX)

    def set_color_byte(self, c):
        self.uc.mem_write(0x82040, bytes([c]))

    def layout(self, text_bytes, width, max_lines=3, color=0x67):
        uc = self.uc
        self.set_color_byte(color)
        src = SCRATCH
        uc.mem_write(src, text_bytes + b'\0')
        blocks = SCRATCH + 0x4000
        out = SCRATCH + 0x8000
        uc.mem_write(blocks, b'\0' * 0x400)
        uc.mem_write(out, b'\0' * 0x4000)
        n = self.call(0x1F3D3, eax=blocks, edx=out, ebx=src, ecx=width, stack_args=(max_lines,))
        res = []
        for i in range(n):
            x0, x1, h, ln, ptr = struct.unpack('<5I', bytes(uc.mem_read(blocks + i * 20, 20)))
            res.append(dict(left=x0, right=x1, height=h, len=ln, data=bytes(uc.mem_read(ptr, ln + 1))))
        return res

    def draw(self, data, pitch, x, y, flags=8, rows=60):
        uc = self.uc
        uc.mem_write(SCREEN, b'\0' * (pitch * rows))
        s = SCRATCH + 0xC000
        uc.mem_write(s, data + b'\0')
        self.call(0x14D04, eax=s, edx=SCREEN + y * pitch + x, ebx=pitch, ecx=flags)
        return bytes(uc.mem_read(SCREEN, pitch * rows))


def to_png(buf, pitch, rows, path, scale=3):
    from PIL import Image
    pal = {0: (20, 20, 40), 1: (0, 0, 0)}
    img = Image.new('RGB', (pitch, rows))
    for i, v in enumerate(buf[:pitch * rows]):
        img.putpixel((i % pitch, i // pitch), pal.get(v, (240, 240, 240)))
    img = img.resize((pitch * scale, rows * scale), Image.NEAREST)
    img.save(path)


class FileEmu(Emu):
    """Emu with fread (0x41B53) / fseek (0x41B9A) served from a Python bytes object."""
    FREAD, FSEEK = 0x41B53, 0x41B9A

    def __init__(self, exe, filedata, handle=0x1234):
        super().__init__(exe)
        self.f = filedata
        self.pos = 0
        self.uc.mem_write(0x824C5, struct.pack('<I', handle))
        self.uc.mem_write(0x820C1, b'\0' * 4)  # empty short-string cache
        self.uc.hook_add(UC_HOOK_CODE, self._hook, begin=self.FREAD, end=self.FREAD)
        self.uc.hook_add(UC_HOOK_CODE, self._hook, begin=self.FSEEK, end=self.FSEEK)

    def _ret(self, val):
        uc = self.uc
        sp = uc.reg_read(UC_X86_REG_ESP)
        ra = struct.unpack('<I', bytes(uc.mem_read(sp, 4)))[0]
        uc.reg_write(UC_X86_REG_ESP, sp + 4)
        uc.reg_write(UC_X86_REG_EAX, val)
        from unicorn.x86_const import UC_X86_REG_EIP
        uc.reg_write(UC_X86_REG_EIP, ra)

    def _hook(self, uc, addr, size, _):
        if addr == self.FREAD:
            buf = uc.reg_read(UC_X86_REG_EAX); sz = uc.reg_read(UC_X86_REG_EDX); n = uc.reg_read(UC_X86_REG_EBX)
            data = self.f[self.pos:self.pos + sz * n]
            uc.mem_write(buf, data)
            self.pos += len(data)
            self._ret(len(data) // sz if sz else 0)
        else:
            off = uc.reg_read(UC_X86_REG_EDX)
            self.pos = off
            self._ret(0)

    def get_text(self, off, maxlen=0x200):
        """Call 0x1E8CC(eax=buf, edx=maxlen, ebx=offset, ecx=1 (no cache store))."""
        buf = SCRATCH + 0xE000
        self.uc.mem_write(buf, b'\0' * 0x400)
        # stub the speech player called when ecx != 0
        n = self.call(0x1E8CC, eax=buf, edx=maxlen, ebx=off, ecx=0)
        return bytes(self.uc.mem_read(buf, n)), self.uc.mem_read(0x82040, 1)[0]
