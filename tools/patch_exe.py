"""Build the Chinese-rendering ROTH.EXE from the original executable.

Adds:
  * object 1 grows by one page of new code (CJK hooks);
  * a new data object holding the CJK glyph table;
  * hooks in the glyph width function, the text renderer and the
    word-wrap/layout routine, plus a line-height change 11 -> 12.

Encoding used by the patched game (project-specific double-byte code):
  lead  0xD0..0xFF, trail 0x80..0xCF  -> glyph index (lead-0xD0)*80 + (trail-0x80)
Index 0..31  : punctuation that must not start a line
Index 32..47 : punctuation that must not end a line
"""
import hashlib
import struct
import sys

import keystone

from le import LE, LEBuilder

ORIG_SHA256 = '5b0b4dd594ec6e60ceef8acdbc546eb6fd848dea9f76b6dc0a9ffe34e2ffdbef'

CODE_BASE = 0x59000          # new page appended to object 1 (base 0x10000)
FONT_BASE = 0xB0000          # new object 4
GLYPH_BYTES = 24             # 12 rows x 16-bit (bit15 = leftmost column)
GLYPH_ROWS = 12
CJK_ADV = 12                 # advance in pixels (11 px glyph + 1 px gap)
LINE_H = 12

FONT_HDR = 0x70F12           # original Latin font header (word[1] = line height)

# original bytes that must be present before patching (address -> bytes)
EXPECT = {
    0x15090: bytes.fromhex('83f80d761ebb120f0700'),
    0x14D5B: bytes.fromhex('80fb0d0f8426010000'),
    0x1F5BF: bytes.fromhex('0fb645fc83f8207522'),
    0x1E925: bytes.fromhex('8b45f025ffff0000'),
    0x123DE: bytes.fromhex('8aabe90707000fb7d8f6c180'),
    0x127CE: bytes.fromhex('833d74680700000f84e3000000'),
    0x1F544: bytes.fromhex('8345ec0b'),
    0x1F600: bytes.fromhex('8345ec0b'),
    0x1EE7F: bytes.fromhex('b80b000000'),
    0x1EE94: bytes.fromhex('b816000000'),
    **{a: bytes.fromhex('b90b000000') for a in (0x24534, 0x245B7, 0x245D4, 0x24778)},
    0x1FE64: bytes.fromhex('8d47ff'),
    0x1FDDE: bytes.fromhex('6a028d95b0fbffff'),
    FONT_HDR + 2: bytes.fromhex('0b00'),
}

ASM = r'''
; ---------------- width hook (from 0x15090) ----------------
hook_width:
    cmp eax, 0x80
    jb  hw_ascii
    cmp eax, 0xd0
    jb  hw_zero
    mov eax, {adv}
    pop ebx
    ret
hw_zero:
    xor eax, eax
    pop ebx
    ret
hw_ascii:
    cmp eax, 0xd
    jbe hw_ctrl
    mov ebx, 0x70f12          ; FIXUP
    jmp 0x1509a
hw_ctrl:
    jmp 0x150b3

@@SPLIT@@
; ---------------- renderer hook (from 0x14d5b) ----------------
hook_draw:
    cmp bl, 0x80
    jae hd_cjk
    cmp bl, 0xd
    je  hd_newline
    jmp 0x14d64              ; flags from cmp bl,0xd preserved (push/ret keep flags)
hd_newline:
    jmp 0x14e8a
hd_next:
    jmp 0x14f55
hd_cjk:
    cmp bl, 0xd0
    jb  hd_next               ; stray trail byte: draw nothing
    movzx eax, byte ptr [esi]
    cmp al, 0x80
    jb  hd_next               ; broken pair: skip lead only
    cmp al, 0xd0
    jae hd_next
    inc esi
    sub eax, 0x80
    movzx ebx, bl
    sub ebx, 0xd0
    imul ebx, ebx, 80
    add eax, ebx
    imul eax, eax, {gb}
    add eax, {font}           ; FIXUP
    push esi
    push edi
    mov esi, eax
    mov edx, dword ptr [ebp + 0x10]
    test dword ptr [ebp + 0x1c], 4
    jnz hd_pass2
    ; ---- pass 1: outline in colour 1 ----
    push esi
    push edi
    mov ecx, {rows}
p1_row:
    movzx eax, word ptr [esi]
    add esi, 2
    test eax, eax
    jz p1_next
    push edi
p1_bit:
    test eax, 0x8000
    jz p1_skip
    mov byte ptr [edi - 1], 1
    mov byte ptr [edi + 1], 1
    test dword ptr [ebp + 0x1c], 1
    jz p1_single
    push edx
    shr edx, 1
    mov byte ptr [edi + edx - 1], 1
    mov byte ptr [edi + edx + 1], 1
    neg edx
    mov byte ptr [edi + edx], 1
    neg edx
    cmp ecx, 2
    jbe p1_dbl_last
    mov byte ptr [edi + edx*2], 1
p1_dbl_last:
    pop edx
    jmp p1_skip
p1_single:
    neg edx
    mov byte ptr [edi + edx], 1
    neg edx
    ; no outline under the last row of strokes: name plates clear only
    ; the 12 rows from the one above the text, so it would stay behind
    cmp ecx, 2
    jbe p1_skip
    mov byte ptr [edi + edx], 1
p1_skip:
    inc edi
    shl eax, 1
    and eax, 0xffff
    jnz p1_bit
    pop edi
p1_next:
    add edi, edx
    dec ecx
    jnz p1_row
    pop edi
    pop esi
    ; ---- pass 2: glyph pixels with per-row colour ramp ----
hd_pass2:
    lea ebx, [ebp + 0x24]
    mov cl, {rows}
p2_row:
    mov ch, byte ptr [ebx]
    inc ebx
    movzx eax, word ptr [esi]
    add esi, 2
    test eax, eax
    jz p2_next
    push edi
p2_bit:
    test eax, 0x8000
    jz p2_skip
    mov byte ptr [edi], ch
    test dword ptr [ebp + 0x1c], 1
    jz p2_skip
    push edx
    shr edx, 1
    mov byte ptr [edi + edx], ch
    pop edx
p2_skip:
    inc edi
    shl eax, 1
    and eax, 0xffff
    jnz p2_bit
    pop edi
p2_next:
    add edi, edx
    dec cl
    jnz p2_row
    pop edi
    pop esi
    add edi, {adv}
    jmp hd_next

@@SPLIT@@
; ---------------- layout hook (from 0x1f5bf) ----------------
hook_layout:
    movzx eax, byte ptr [ebp - 4]
    cmp eax, 0x20
    jne hl_notspace
    jmp 0x1f5c8
hl_notspace:
    cmp eax, 0x80
    jb  hl_done
    cmp eax, 0xd0
    jae hl_done               ; lead byte: no break point
    ; trail byte: current char = [ebx-2],[ebx-1]
    cmp byte ptr [ebx - 2], 0xd0
    jne hl_chk_next
    cmp eax, 0xa0
    jb  hl_chk_next
    cmp eax, 0xb0
    jb  hl_done               ; opening punctuation must not end a line
hl_chk_next:
    cmp byte ptr [ebx], 0xd0
    jne hl_record
    cmp byte ptr [ebx + 1], 0xa0
    jae hl_record
    cmp byte ptr [ebx + 1], 0x80
    jae hl_done               ; next char is closing punctuation
hl_record:
    mov edi, edx
    mov eax, dword ptr [ebp - 0xc]
    mov dword ptr [ebp - 0x28], eax
    mov dword ptr [ebp - 0x3c], ebx
hl_done:
    jmp 0x1f5ea
@@SPLIT@@
; ---------------- DBASE400 redirect hook (from 0x1e925) ----------------
hook_redirect:
    mov eax, dword ptr [ebp - 0x10]
    and eax, 0xffff
    cmp eax, 0xfffe
    jne hr_done
    mov ebx, 1
    mov edx, 4
    lea eax, [ebp - 0x10]
    mov ecx, dword ptr [0x824c5]      ; FIXUP
    call 0x41b53
    mov edx, dword ptr [ebp - 0x10]
    mov eax, dword ptr [0x824c5]      ; FIXUP
    xor ebx, ebx
    call 0x41b9a
    mov ebx, 1
    mov edx, 8
    lea eax, [ebp - 0x14]
    mov ecx, dword ptr [0x824c5]      ; FIXUP
    call 0x41b53
    mov eax, dword ptr [ebp - 0x10]
    and eax, 0xffff
hr_done:
    jmp 0x1e92d
'''


SECTION_OFFS = (0x000, 0x080, 0x300, 0x380)


def assemble(base):
    src = ASM.format(adv=CJK_ADV, gb=GLYPH_BYTES, rows=GLYPH_ROWS, font=FONT_BASE)
    ks = keystone.Ks(keystone.KS_ARCH_X86, keystone.KS_MODE_32)
    blob = bytearray(0x500)
    entries = []
    for sec, off in zip(src.split('@@SPLIT@@'), SECTION_OFFS):
        lines = [l.split(';')[0].rstrip() for l in sec.splitlines()]
        text = '\n'.join(l for l in lines if l.strip())
        enc, _ = ks.asm(text, base + off)
        enc = bytes(enc)
        nxt = SECTION_OFFS[SECTION_OFFS.index(off) + 1] if off != SECTION_OFFS[-1] else len(blob)
        assert off + len(enc) <= nxt, ('section overflow', hex(off), len(enc))
        blob[off:off + len(enc)] = enc
        entries.append(base + off)
    labels = dict(hook_width=entries[0], hook_draw=entries[1], hook_layout=entries[2], hook_redirect=entries[3])
    return bytes(blob), labels


# ---------------- modern key layout ----------------
KEY_HOOK = CODE_BASE + 0x600     # keyboard ISR hook
KEY_ALIAS = CODE_BASE + 0x700    # 128-byte scancode alias table
RUN_FLAG = 0x7E8DC               # run mode (CapsLock toggles it with NOT)
# extra key -> original key whose held state it also drives
KEY_ALIASES = {
    0x11: 0x48,   # W -> Up (forward)
    0x1F: 0x50,   # S -> Down (back)
    0x1E: 0x33,   # A -> ',' (strafe left)
    0x20: 0x34,   # D -> '.' (strafe right)
    0x10: 0x4B,   # Q -> Left (turn left)
    0x12: 0x4D,   # E -> Right (turn right)
    0x2E: 0x2C,   # C -> Z (crouch)
}
HELD_TABLE = 0x707F1             # {scancode, handler} x 12, held keys
EDGE_TABLE = 0x7093D             # {scancode, handler} ..., key presses
KEY_TABLE_EDITS = {
    HELD_TABLE + 10 * 5: (0x1E, 0x39),   # jump: A -> Space
    EDGE_TABLE + 10 * 5: (0x2E, 0x1B),   # brighter: C -> ]
    EDGE_TABLE + 11 * 5: (0x2F, 0x1A),   # darker: V -> [
}
KEY_ASM = '''
    mov ch, byte ptr [ebx + 0x707e9]
    movzx ebx, ax
    push eax
    push edx
    push esi
    movzx esi, cl
    and esi, 0x7f
    cmp esi, 0x36
    jne k_alias
    xor eax, eax
    test cl, 0x80
    jnz k_run
    dec eax
k_run:
    mov dword ptr [{run}], eax
k_alias:
    movzx esi, byte ptr [esi + {alias}]
    test esi, esi
    jz k_done
    mov edx, esi
    and edx, 7
    mov dl, byte ptr [edx + 0x707e9]
    shr esi, 3
    test cl, 0x80
    jz k_press
    not dl
    and byte ptr [esi + 0x90c3c], dl
    jmp k_done
k_press:
    or byte ptr [esi + 0x90c3c], dl
k_done:
    pop esi
    pop edx
    pop eax
    jmp 0x123e7
'''


LOOK_HOOK = CODE_BASE + 0x800    # right-button mouse mode: Y -> look up/down
LOOK_ASM = '''
    mov edx, dword ptr [0x76874]
    mov dword ptr [0x76874], 0
    neg edx
    jz l_done
    cmp edx, 16
    jle l_lo
    mov edx, 16
l_lo:
    cmp edx, -16
    jge l_call
    mov edx, -16
l_call:
    call 0x12950
    mov eax, dword ptr [0x8c108]
    cmp eax, 64
    jle l_up
    mov eax, 64
l_up:
    cmp eax, -64
    jge l_set
    mov eax, -64
l_set:
    mov dword ptr [0x8c108], eax
l_done:
    jmp 0x12846
'''


TAB_HOOK = CODE_BASE + 0x880     # key reader in which Tab counts as I (inventory)
GET_KEY = 0x1299A                # next scancode from the key queue, ZF set when empty
# the in-game key table, the inventory, its item window and its page window;
# text entry has its own reader, so Tab types nothing into a save name
TAB_CALLS = (0x1452A, 0x1A8F3, 0x18D88, 0x19A74)
TAB_ASM = '''
    call 0x1299a
    cmp al, 0x0f
    jne t_done
    mov al, 0x17
t_done:
    test ax, 0xff
    ret
'''


def call_rel(frm, to):
    return b'\xe8' + struct.pack('<i', to - (frm + 5))


def patch_tab(b):
    ks = keystone.Ks(keystone.KS_ARCH_X86, keystone.KS_MODE_32)
    enc, _ = ks.asm(TAB_ASM, TAB_HOOK)
    assert not any(b.read(TAB_HOOK, len(enc))), 'space for the Tab hook is taken'
    b.write_raw(TAB_HOOK, bytes(enc))
    for a in TAB_CALLS:
        assert b.src.read(a, 5) == call_rel(a, GET_KEY), hex(a)
        b.write(a, call_rel(a, TAB_HOOK))


def patch_look(b):
    put_hook(b, LOOK_HOOK, LOOK_ASM, (0x76874, 0x8C108))
    b.write(0x127CE, jmp_rel(0x127CE, LOOK_HOOK, 7))


def patch_keys(b):
    ks = keystone.Ks(keystone.KS_ARCH_X86, keystone.KS_MODE_32)
    enc, _ = ks.asm(KEY_ASM.format(run=RUN_FLAG, alias=KEY_ALIAS), KEY_HOOK)
    enc = bytes(enc)
    assert len(enc) < 0x100
    b.write_raw(KEY_HOOK, enc)
    tbl = bytearray(128)
    for k, v in KEY_ALIASES.items():
        tbl[k] = v
    b.write_raw(KEY_ALIAS, bytes(tbl))
    for val, count in ((0x707E9, 2), (0x90C3C, 2), (KEY_ALIAS, 1), (RUN_FLAG, 1)):
        pat = struct.pack('<I', val)
        i, n = enc.find(pat), 0
        while i >= 0:
            b.add_fixup(KEY_HOOK + i, val)
            n += 1
            i = enc.find(pat, i + 1)
        assert n == count, (hex(val), n)
    b.write(0x123DE, jmp_rel(0x123DE, KEY_HOOK, 9))
    for addr, (old, new) in KEY_TABLE_EDITS.items():
        assert b.src.read(addr, 1)[0] == old, hex(addr)
        b.write(addr, bytes([new]))


MOVED_STRINGS = CODE_BASE + 0x900   # EXE strings that outgrew their slot


def patch_strings(b, moved):
    """moved: [(address of the imm32 that points at the string, new bytes)]."""
    p = MOVED_STRINGS
    for ref, text in moved:
        assert p + len(text) + 1 <= FILM_HOOK, 'no room for moved strings'
        b.write_raw(p, text + b'\0')
        b.write(ref, b'\0' * 4)   # drops the old fixup
        b.add_fixup(ref, p)
        p += len(text) + 1


FILM_HOOK = CODE_BASE + 0xC00    # film subtitles at twice the size on 640-pixel screens
FILM_BUF = 0xD0000               # object 5: one subtitle at its normal size, 320 x 32
FILM_WRAP = 330                  # the layout keeps 12 pixels free, so 26 characters fit
# The film itself is doubled on these screens, the subtitle was not. It is laid out
# and drawn at the normal size, then doubled with the Scale2x rule, which rounds
# the corners of slanted strokes. At [0x91cac] is the height of the film: a picture
# taller than the usual 280 rows gets its line below it, if there is room.
FILM_ASM = """
    cmp dword ptr [0x85498], 640
    jb f_small
    cmp dword ptr [0x854a0], 400
    jae f_big
f_small:
    push 2
    lea edx, [ebp - 0x450]
    jmp 0x1fde6
f_big:
    movzx eax, bl
    mov al, byte ptr [eax + 0x83b4c]
    mov byte ptr [0x82040], al
    push esi
    mov edi, dword ptr [0x854a0]
    shr edi, 1
    add edi, 144
    cmp dword ptr [0x854a0], 480
    jb f_film
    add edi, 8
f_film:
    mov eax, dword ptr [0x91cac]
    cmp eax, 280
    jbe f_placed
    add eax, dword ptr [0x854a0]
    shr eax, 1
    inc eax
    inc eax
    lea edx, [eax + 28]
    cmp edx, dword ptr [0x854a0]
    ja f_placed
    mov edi, eax
f_placed:
    push 2
    lea edx, [ebp - 0x450]
    mov ebx, dword ptr [ebp - 0xc]
    mov ecx, {wrap}
    lea eax, [ebp - 0x50]
    call 0x1f3d3
    push edi
    xor eax, eax
    mov edi, {buf}
    mov ecx, 2560
    rep stosd dword ptr es:[edi], eax
    mov eax, dword ptr [ebp - 0x40]
    mov edx, {buf}
    sub edx, {shift}
    mov ebx, 320
    mov ecx, 12
    call 0x14d04
    mov edi, dword ptr [esp]
    inc edi
    mov edx, dword ptr [0x85498]
    imul edi, edx
    add edi, dword ptr [0x90a98]
    lea eax, [edx - 640]
    shr eax, 1
    mov dword ptr [ebp - 0x14], eax
    add edi, eax
    mov esi, {buf}
    add esi, 320
    mov eax, dword ptr [esp]
    add eax, 2
    mov dword ptr [ebp - 4], eax
    mov eax, dword ptr [ebp - 0x48]
    inc eax
    push eax
f_row:
    mov eax, dword ptr [ebp - 4]
    cmp eax, dword ptr [0x854a0]
    jae f_drawn
    push edi
    push 320
f_pixel:
    mov al, byte ptr [esi]
    mov ah, al
    mov bl, byte ptr [esi - 320]
    mov bh, byte ptr [esi + 320]
    mov cl, byte ptr [esi - 1]
    mov ch, byte ptr [esi + 1]
    mov word ptr [edi], ax
    mov word ptr [edi + edx], ax
    cmp bl, bh
    je f_next
    cmp cl, ch
    je f_next
    cmp cl, bl
    jne f_tr
    mov byte ptr [edi], cl
f_tr:
    cmp ch, bl
    jne f_bl
    mov byte ptr [edi + 1], ch
f_bl:
    cmp cl, bh
    jne f_br
    mov byte ptr [edi + edx], cl
f_br:
    cmp ch, bh
    jne f_next
    mov byte ptr [edi + edx + 1], ch
f_next:
    inc esi
    add edi, 2
    dec dword ptr [esp]
    jnz f_pixel
    pop eax
    pop edi
    lea edi, [edi + edx*2]
    add dword ptr [ebp - 4], 2
    dec dword ptr [esp]
    jnz f_row
f_drawn:
    pop eax
    sub dword ptr [ebp - 4], 2
    mov ecx, dword ptr [ebp - 0x14]
    mov eax, dword ptr [ebp - 0x50]
    sub eax, {shift}
    lea eax, [ecx + eax*2]
    mov dword ptr [ebp - 0x14], eax
    mov ebx, dword ptr [ebp - 0x4c]
    sub ebx, {shift}
    lea ebx, [ecx + ebx*2]
    cmp ebx, edx
    jbe f_right
    mov ebx, edx
f_right:
    mov dword ptr [ebp - 0x10], ebx
    pop edi
    inc edi
    pop esi
    jmp 0x1fe6e
"""


def patch_film(b):
    ks = keystone.Ks(keystone.KS_ARCH_X86, keystone.KS_MODE_32)
    src = FILM_ASM.format(wrap=FILM_WRAP, shift=(FILM_WRAP - 320) // 2, buf=FILM_BUF)
    enc = bytes(ks.asm(src, FILM_HOOK)[0])
    assert FILM_HOOK + len(enc) <= CODE_BASE + 4096
    assert b.add_object(FILM_BUF, bytes(3 * 4096)) == 4
    b.write_raw(FILM_HOOK, enc)
    for val, count in ((0x85498, 2), (0x854A0, 6), (0x83B4C, 1), (0x82040, 1),
                       (0x91CAC, 1), (0x90A98, 1), (FILM_BUF, 3)):
        pat = struct.pack('<I', val)
        at = [i for i in range(len(enc) - 3) if enc[i:i + 4] == pat]
        assert len(at) == count, (hex(val), len(at))
        for i in at:
            b.add_fixup(FILM_HOOK + i, val)
    b.write(0x1FDDE, jmp_rel(0x1FDDE, FILM_HOOK, 8))


MENU_HOOK = CODE_BASE + 0x780    # first menu row of the fixed 80-row panels
# Menu rows were 11 pixels apart, the height of the Latin font, so Chinese rows
# touched or overlapped. Every place that steps from one row to the next, finds
# the row under the mouse or sizes the box now uses 12 (address of the imm8).
MENU_PITCH = (0x249EE + 3, 0x24B46 + 3, 0x24B60 + 2, 0x2510A + 2,
              0x256D7 + 3, 0x25749 + 3, 0x26054 + 3)
# Boxes that grow with their rows keep the first row where it was. The panels
# with the game logo are always 80 rows high; there five rows of 12 only fit
# when the first starts 3 rows higher.
MENU_ASM = '''
    lea eax, [edi + 0x10]
    test byte ptr [ebp - 0x7e], 1
    jz m_done
    sub eax, 3
m_done:
    mov dword ptr [ebp - 2], eax
    jmp 0x257cb
'''


def patch_menu(b):
    for a in MENU_PITCH:
        assert b.src.read(a, 1) == b'\x0b', hex(a)
        b.write(a, bytes([LINE_H]))
    ks = keystone.Ks(keystone.KS_ARCH_X86, keystone.KS_MODE_32)
    enc = bytes(ks.asm(MENU_ASM, MENU_HOOK)[0])
    assert len(enc) <= 0x80 and not any(b.read(MENU_HOOK, len(enc)))
    b.write_raw(MENU_HOOK, enc)
    assert b.src.read(0x257C5, 6) == bytes.fromhex('8d47108945fe')
    b.write(0x257C5, jmp_rel(0x257C5, MENU_HOOK, 6))


def jmp_rel(frm, to, total):
    rel = to - (frm + 5)
    return b'\xe9' + struct.pack('<i', rel) + b'\x90' * (total - 5)


# Mouse look without holding a button: while the 3D view runs with no button
# down, keep the relative mouse mode on and park the cursor in the middle of
# the view, so it works as a crosshair for using and picking up things.
# Moving the mouse turns (X) and looks up and down (Y, see LOOK_ASM). Every
# other screen (inventory, menus, pages) turns the mode off on entry.
FREE_HOOK = CODE_BASE + 0xA00
FREE_ASM = """
    push eax
    push edx
    push ecx
    mov byte ptr [0x7e8d0], 1
    mov eax, dword ptr [0x85cd8]
    shr eax, 1
    add eax, dword ptr [0x85ce0]
    mov edx, dword ptr [0x85cdc]
    shr edx, 1
    add edx, dword ptr [0x85ce4]
    mov dword ptr [0x707b3], eax
    mov dword ptr [0x707b7], edx
    sub eax, dword ptr [0x76888]
    sub edx, dword ptr [0x7688c]
    movzx ecx, word ptr [0x707bb]
    imul eax, ecx
    imul edx, ecx
    mov dword ptr [0x7e8c0], eax
    mov dword ptr [0x7e8c4], edx
    pop ecx
    pop edx
    pop eax
    jmp 0x169d4
"""
FREE_REFS = (0x7E8D0, 0x85CD8, 0x85CE0, 0x85CDC, 0x85CE4, 0x707B3, 0x707B7,
             0x76888, 0x7688C, 0x707BB, 0x7E8C0, 0x7E8C4)
# the turning code ran only in cursor state 1 (nothing under the cursor);
# with the cursor parked on a door or an item the state is 3, 4 or 5
TURN_HOOK = CODE_BASE + 0xA80
TURN_ASM = """
    cmp byte ptr [0x7e932], 0
    je t_no
    cmp byte ptr [0x7e932], 2
    je t_no
    jmp 0x1275d
t_no:
    jmp 0x12846
"""


def put_hook(b, addr, asm, refs):
    ks = keystone.Ks(keystone.KS_ARCH_X86, keystone.KS_MODE_32)
    enc = bytes(ks.asm(asm, addr)[0])
    assert len(enc) <= 0x80 and not any(b.read(addr, len(enc))), hex(addr)
    b.write_raw(addr, enc)
    for val in refs:
        pat = struct.pack('<I', val)
        i, n = enc.find(pat), 0
        while i >= 0:
            b.add_fixup(addr + i, val)
            n += 1
            i = enc.find(pat, i + 1)
        assert n >= 1, hex(val)


# the view eases back to the slope of the floor by up to 3 a tick, which
# undid every look up or down; with mouse look on, the pitch stays where the
# mouse put it (LOOK_ASM keeps it within 64 either way)
LEVEL_HOOK = CODE_BASE + 0xB00
LEVEL_ASM = """
    cmp byte ptr [0x7e8d0], 0
    jne v_keep
    mov eax, dword ptr [0x8c108]
    sub eax, esi
    je v_keep
    jmp 0x3ed44
v_keep:
    jmp 0x3ed68
"""


def patch_free_look(b):
    put_hook(b, LEVEL_HOOK, LEVEL_ASM, (0x7E8D0, 0x8C108))
    assert b.src.read(0x3ED3B, 9) == bytes.fromhex('a108c1080029f07424')
    b.write(0x3ED3B, jmp_rel(0x3ED3B, LEVEL_HOOK, 9))
    put_hook(b, FREE_HOOK, FREE_ASM, FREE_REFS)
    assert b.src.read(0x169CD, 7) == bytes.fromhex('c605d0e8070000')
    b.write(0x169CD, jmp_rel(0x169CD, FREE_HOOK, 7))
    put_hook(b, TURN_HOOK, TURN_ASM, (0x7E932,))
    assert b.src.read(0x12750, 13) == bytes.fromhex('803d32e90700010f85e9000000')
    b.write(0x12750, jmp_rel(0x12750, TURN_HOOK, 13))


def build(orig_path, glyph_blob, out_path, moved=()):
    data = open(orig_path, 'rb').read()
    h = hashlib.sha256(data).hexdigest()
    if h != ORIG_SHA256:
        raise SystemExit('unsupported ROTH.EXE (sha256 %s)' % h)
    src = LE(orig_path)
    b = LEBuilder(src)
    src.image()
    for a, exp in EXPECT.items():
        got = src.read(a, len(exp))
        if got != exp:
            raise SystemExit('unexpected bytes at %x: %s' % (a, got.hex()))
    code, labels = assemble(CODE_BASE)
    assert len(code) < 4096
    # object 1: add one page at CODE_BASE
    o1 = b.objs[0]
    assert o1['base'] + len(o1['pages']) * 4096 == CODE_BASE
    b.ensure_pages(0, len(o1['pages']) + 1)
    b.grow(0, CODE_BASE + 4096 - o1['base'])
    b.write_raw(CODE_BASE, code)
    # font object
    assert len(glyph_blob) % GLYPH_BYTES == 0
    b.add_object(FONT_BASE, glyph_blob + b'\0' * ((-len(glyph_blob)) % 4096), flags=0x2041)
    # fixups inside new code: find imm32 occurrences of 0x70f12 and FONT_BASE
    for val, count in ((0x70F12, 1), (FONT_BASE, 1), (0x824C5, 3)):
        pat = struct.pack('<I', val)
        i = code.find(pat)
        n = 0
        while i >= 0:
            b.add_fixup(CODE_BASE + i, val)
            n += 1
            i = code.find(pat, i + 1)
        assert n == count, (hex(val), n)
    # hooks
    b.write(0x15090, jmp_rel(0x15090, labels['hook_width'], 10))
    b.write(0x14D5B, jmp_rel(0x14D5B, labels['hook_draw'], 9))
    b.write(0x1F5BF, jmp_rel(0x1F5BF, labels['hook_layout'], 9))
    b.write(0x1E925, jmp_rel(0x1E925, labels['hook_redirect'], 8))
    patch_keys(b)
    patch_look(b)
    patch_tab(b)
    patch_strings(b, moved)
    patch_film(b)
    patch_menu(b)
    patch_free_look(b)
    # line height 11 -> 12
    b.write(0x1F547, bytes([LINE_H]))
    b.write(0x1F603, bytes([LINE_H]))
    b.write(FONT_HDR + 2, struct.pack('<H', LINE_H))
    # several on-screen messages at once: fixed 11/22 pixel spacing
    b.write(0x1EE80, bytes([LINE_H]))
    b.write(0x1EE95, bytes([LINE_H * 2]))
    # film subtitles: the refreshed area ended above the last glyph row
    b.write(0x1FE64, bytes.fromhex('8d4702'))   # lea eax, [edi-1] -> [edi+2]
    # save-name entry: the cleared strip is 11 rows, the lettering ends on the 12th
    for a in (0x24534, 0x245B7, 0x245D4, 0x24778):
        b.write(a + 1, bytes([LINE_H]))
    out = b.build()
    open(out_path, 'wb').write(out)
    return labels


if __name__ == '__main__':
    labels = build(sys.argv[1], open(sys.argv[2], 'rb').read(), sys.argv[3])
    for k, v in labels.items():
        print(k, hex(v))
