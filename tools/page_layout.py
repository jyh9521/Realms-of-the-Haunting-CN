"""Where the lettering sits on each document page, and how to set the Chinese.

close  (optional) must exceed the widest stroke
smooth (optional) scale of the paper fit; larger for evenly lit grey sheets
k      (optional) stroke contrast threshold; edge: margin kept along torn edges (None: off)
erase  boxes that contain original lettering (only strokes inside are removed)
blocks (first, last, style, boxes): target lines first..last flow through boxes
extra  (text, x, y, size, weight): cut-off neighbouring columns on cuttings
An erase box may carry its own edge margin and contrast threshold.
fit    (optional) scale of the brightness fit; hue: reach of the colour average
halo   (optional) extra rim replaced along with the strokes
All coordinates are page pixels: x0, y0, x1, y1.
"""

FONTS = {
    'pen': 'longcang/LongCang-Regular.ttf',
    'brush': 'mashanzheng/MaShanZheng-Regular.ttf',
    'print': 'notoserifsc/NotoSerifSC-wght.ttf',
}

# glyphs the pen face draws in an unreadable or traditional form; taken from the brush face
PEN_SWAP = '以似时向'

# font, size range, line pitch, paragraph gap, alignment, variable weight, ink strength
STYLES = {
    'journal': dict(font='brush', size=(12, 15), lead=1.1, gap=0.55, align='left', ink=0.95),
    'dense': dict(font='brush', size=(12, 13), lead=1.13, gap=0.6, align='left', ink=0.95),
    'manuscript': dict(font='brush', size=(11.5, 15), lead=1.08, gap=0.5, align='left', ink=0.95),
    'note': dict(font='pen', size=(14.5, 15.5), pitch=14, align='left', ink=1.35),
    'letter': dict(font='pen', size=(14, 18), lead=1.0, gap=0.45, align='left', ink=1.45),
    'letter_r': dict(font='pen', size=(16, 16), lead=1.0, gap=0.4, align='right', ink=1.45),
    'stone': dict(font='brush', size=(13, 17), lead=1.2, gap=0.8, align='center', ink=1),
    'scroll': dict(font='brush', size=(20, 24), lead=1.15, gap=0.9, align='center', ink=1.1),
    'label': dict(font='brush', size=(22, 26), lead=1, gap=0, align='center', ink=1.0),
    'legend': dict(font='brush', size=(19, 19), lead=1, gap=0, align='center', ink=1.2),
    'mark': dict(font='brush', size=(9.5, 20), lead=1, gap=0, align='center', ink=1.5),
    'plan': dict(font='brush', size=(9.5, 22), lead=0.9, gap=0, align='center', ink=1.6),
    'head': dict(font='print', size=(16, 34), lead=1.18, gap=0, align='center', weight=900, ink=1.1),
    'sub': dict(font='print', size=(11, 13), lead=1.2, gap=0, align='center', weight=800, ink=1.1),
    'news': dict(font='print', size=(10.5, 15), lead=1.28, gap=0.15, align='justify', weight=600, ink=1.15),
    'newsb': dict(font='print', size=(11, 16), lead=1.28, gap=0.15, align='justify', weight=800, ink=1.15),
    'wall': dict(font='print', size=(9.5, 9.5), lead=1.16, gap=0.9, align='left', weight=600, ink=1.15),
}


def _journal(y0, y1, w=319, h=425, style='journal', top=None, more=(), left=None):
    left = left or y1
    return dict(k=0.1, erase=[(7, y0, w - 6, y1, 0), (6, y0, 60, left, None), (6, y0, 24, left, None, 0.06), (6, y0, 80, y0 + 16, None, 0.05)] + list(more),
                blocks=[(0, None, style, [(14, top or y0 + 4, w - 15, h - 20)])])


def _note(last, skip_sign=False):
    return dict(ruled=last, erase=[(12, 40, 312, 334 if last == 1 else 400)],
                blocks=[(0, -2 if skip_sign else None, 'note', [(17, last - 14 * 25, 303, last + 1)])])


PAGES = {
    0x73EC0: dict(smooth=1.8, erase=[(5, 36, 319, 356)], blocks=[(0, None, 'stone', [(16, 38, 308, 356)])]),
    0x1879C8: dict(erase=[(10, 36, 310, 168)], blocks=[
        (0, 1, 'letter', [(16, 38, 160, 80)]), (3, 3, 'letter_r', [(120, 80, 300, 98)]),
        (5, None, 'letter', [(16, 104, 302, 220)])]),
    0x7518E8: _journal(16, 284), 0x770A98: _journal(16, 237, h=421), 0x791300: _journal(18, 234),
    0x7ADF58: _journal(16, 258, w=317, h=403), 0x7CC260: _journal(18, 170), 0x7E75E0: _journal(16, 380, w=317),
    0x806C80: _journal(16, 374, w=312, more=[(290, 286, 312, 306, None)]), 0x826F58: _journal(18, 302), 0x844050: _journal(14, 400),
    0x861320: _journal(18, 232), 0x87DF20: _journal(18, 208), 0x89AE40: _journal(18, 298),
    0x8B7BC0: _journal(18, 370), 0x8D7B68: _journal(18, 324), 0x8F4AE8: _journal(8, 414, h=430, style='dense', left=392, more=[(20, 392, 60, 412, None)]),
    0x914C18: _journal(20, 384, w=312), 0x931C38: _journal(16, 398, w=316), 0x951FA8: _journal(20, 358),
    0xA6B298: dict(k=0.12, ruled=392, erase=[(12, 40, 312, 335)], blocks=[(0, 6, 'note', [(17, 42, 303, 334)])]),
    0xA87E68: dict(ruled=393, erase=[(12, 40, 312, 196)], blocks=[(0, None, 'note', [(17, 43, 303, 394)])]),
    0xAA73D8: dict(ruled=393, erase=[(12, 40, 312, 400)], blocks=[(0, None, 'note', [(17, 43, 303, 394)])]),
    0xAC4908: dict(ruled=392, erase=[(12, 40, 312, 234)], blocks=[(0, None, 'note', [(17, 42, 303, 393)])]),
    0xAE1418: dict(k=0.1, ruled=392, erase=[(12, 40, 312, 182), (12, 182, 88, 190)],
                   blocks=[(0, 2, 'note', [(17, 42, 303, 393)])]),
    0xBDDE18: dict(hue=5, k=0.07, erase=[(14, 34, 312, 290)], blocks=[
        (0, 2, 'letter', [(26, 34, 200, 78)]), (4, 4, 'letter_r', [(150, 72, 302, 90)]),
        (6, None, 'letter', [(18, 92, 306, 330)])]),
    0xE12340: dict(erase=[(22, 151, 138, 184), (170, 151, 302, 184), (32, 336, 130, 370), (172, 336, 288, 388)], blocks=[
        (0, 0, 'label', [(20, 154, 140, 186)]), (1, 1, 'label', [(172, 154, 300, 186)]),
        (2, 2, 'label', [(22, 340, 142, 372)]), (3, 3, 'label', [(160, 340, 302, 372)])]),
    0xD5A408: dict(k=0.07, grow=2, edge=None, erase=[(337, 360, 402, 379), (384, 235, 444, 247), (341, 655, 513, 698)], blocks=[
        (0, 0, 'mark', [(337, 358, 402, 380)]), (1, 1, 'mark', [(382, 235, 446, 248)]), (2, 3, 'mark', [(341, 656, 513, 698)])]),
    0xC2C788: dict(k=0.09, edge=None, erase=[(107, 107, 127, 120), (140, 80, 171, 97), (153, 97, 193, 113), (195, 102, 218, 119), (283, 102, 312, 114), (319, 113, 327, 119), (319, 122, 355, 133), (187, 134, 209, 146), (168, 172, 206, 182)], blocks=[
        (i, i, 'plan', [b]) for i, b in enumerate([(105, 107, 129, 121), (138, 80, 174, 98), (150, 96, 196, 113), (193, 102, 224, 118), (281, 101, 314, 115), (316, 119, 358, 133), (184, 139, 214, 152), (168, 170, 210, 183)])]),
    0xEEA8B8: dict(k=0.09, edge=None, erase=[(244, 14, 314, 40), (146, 100, 170, 108)], blocks=[
        (0, 0, 'plan', [(244, 14, 314, 38)]), (1, 1, 'plan', [(141, 97, 175, 111)])]),
    0xE32588: dict(k=0.1, erase=[(133, 277, 186, 298), (130, 320, 198, 344), (144, 364, 206, 387), (138, 407, 191, 430), (92, 474, 160, 496), (213, 471, 273, 496)], blocks=[
        (i, i, 'legend', [b]) for i, b in enumerate([(130, 276, 206, 300), (130, 320, 206, 344), (130, 364, 206, 388),
                                                     (130, 407, 206, 431), (100, 472, 160, 498)])] + [(5, 5, 'mark', [(206, 474, 280, 496)])]),
    0xF7F960: dict(smooth=1.8, close=17, edge=1, erase=[(4, 22, 312, 64), (4, 75, 312, 104), (4, 112, 312, 150), (166, 150, 312, 326), (144, 186, 158, 328)], blocks=[
        (0, 0, 'head', [(6, 24, 310, 62)]), (2, 2, 'sub', [(8, 76, 308, 104)]),
        (4, None, 'news', [(8, 112, 304, 147), (168, 150, 304, 326)])],
        extra=[(c, 145, 190 + 14 * i, 11.5, 600) for i, c in enumerate('的在一了人是有不这')]),
    0xF91430: dict(smooth=1.8, close=17, erase=[(3, 8, 240, 56), (6, 70, 236, 174)], blocks=[
        (0, 0, 'head', [(12, 10, 230, 56)]), (2, None, 'newsb', [(10, 72, 230, 176)])]),
    0xF97990: dict(smooth=1.8, close=17, erase=[(17, 10, 206, 60), (16, 66, 206, 240)], blocks=[
        (0, 0, 'head', [(18, 12, 202, 60)]), (2, None, 'news', [(19, 68, 201, 240)])]),
    0xF9F528: dict(fit=1.6, smooth=2.5, grow=2, halo=1, close=17, k=0.1, edge=None, erase=[(7, 24, 297, 89), (10, 98, 294, 258)], blocks=[
        (0, 0, 'head', [(8, 28, 296, 88)]), (2, None, 'news', [(12, 102, 290, 256)])]),
    0xFAB1A0: dict(smooth=1.8, close=17, edge=None, erase=[(14, 10, 200, 112), (14, 131, 200, 372), (8, 386, 203, 402, 0), (14, 386, 42, 400, None)], blocks=[
        (0, 0, 'head', [(18, 14, 196, 112)]), (2, None, 'news', [(18, 133, 194, 372)])],
        extra=[('当地男子将于', 8, 387, 32, 900)]),
    0xFB6190: dict(smooth=1.8, close=17, edge=None, erase=[(8, 8, 290, 63), (8, 80, 280, 180), (280, 80, 290, 180, 1), (8, 180, 184, 324), (195, 187, 250, 216, 0), (194, 230, 214, 328, 0)], blocks=[
        (0, 0, 'head', [(16, 12, 284, 62)]), (2, 2, 'newsb', [(12, 82, 288, 98)]),
        (3, None, 'news', [(12, 98, 288, 178), (12, 178, 182, 324)])],
        extra=[('本', 197, 187, 22, 900)] + [(c, 196, 232 + 15 * i, 11.5, 600) for i, c in enumerate('的一在有了人')]),
    0xFC2448: dict(smooth=1.8, close=17, edge=None, erase=[(40, 4, 210, 23), (6, 32, 262, 82), (10, 90, 262, 396)], blocks=[
        (0, 0, 'sub', [(40, 2, 230, 22)]), (1, 1, 'head', [(8, 32, 258, 82)]),
        (3, None, 'news', [(14, 92, 256, 396)])]),
    0x1011008: _journal(10, 410, w=320, h=428, style='manuscript'),
    0x102D980: _journal(14, 352, w=321, h=426, style='manuscript'),
    0x1048C60: _journal(26, 390, w=318, h=428, style='manuscript', top=18),
    0x10650A0: _journal(26, 230, w=318, h=425, style='manuscript'),
    0x107FBE8: _journal(26, 372, w=319, h=427, style='manuscript', top=22),
    0x10A2200: dict(close=17, erase=[(12, 156, 304, 248)], blocks=[(0, None, 'scroll', [(24, 158, 296, 290)])]),
    0x10C3048: dict(close=17, erase=[(18, 146, 294, 254)], blocks=[(0, None, 'scroll', [(24, 150, 296, 290)])]),
    0x1367280: dict(hue=5, k=0.12, erase=[(8, 36, 311, 324)], blocks=[
        (0, 2, 'letter', [(14, 38, 200, 86)]), (4, 4, 'letter_r', [(150, 70, 302, 88)]),
        (6, None, 'letter', [(14, 92, 304, 342)])]),
    0x1387258: dict(hue=5, k=0.11, erase=[(8, 36, 311, 276)], blocks=[
        (0, 2, 'letter', [(16, 38, 200, 86)]), (4, 4, 'letter_r', [(150, 70, 304, 88)]),
        (6, None, 'letter', [(16, 104, 304, 342)])]),
    0x13A7620: dict(hue=5, k=0.12, erase=[(8, 45, 311, 318)], blocks=[
        (0, 2, 'letter', [(14, 48, 200, 96)]), (4, 4, 'letter_r', [(150, 96, 304, 114)]),
        (6, None, 'letter', [(14, 120, 304, 342)])]),
    0x13F6C78: dict(glow=True, smooth=2, k=0.08, erase=[(14, 18, 294, 406)], blocks=[
        (0, 27, 'wall', [(18, 24, 300, 338)]), (28, None, 'wall', [(18, 338, 300, 408)])]),
}
