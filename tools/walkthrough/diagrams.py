"""生成攻略里的谜题示意图（SVG），输出到 docs/walkthrough/img/。"""
import math
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "docs" / "walkthrough" / "img"
FONT = "'Noto Sans CJK SC','Noto Sans SC','WenQuanYi Zen Hei','Microsoft YaHei',sans-serif"
INK = "#2b2520"
MUTED = "#8a8178"
ACCENT = "#9c2b23"
PAPER = "#fbf8f2"
LINE = "#d9d0c3"


def svg(w, h, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'font-family="{FONT}" fill="{INK}">\n'
        '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{ACCENT}"/></marker>'
        '<marker id="arrg" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{MUTED}"/></marker></defs>\n'
        f'<rect width="{w}" height="{h}" rx="10" fill="{PAPER}"/>\n{body}</svg>\n'
    )


def text(x, y, s, size=14, anchor="middle", fill=INK, weight="normal"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" '
            f'dominant-baseline="central" fill="{fill}" font-weight="{weight}">{s}</text>\n')


def grid():
    cell, ox, oy = 52, 90, 90
    cols, rows = 6, "ABCDEF"
    b = ""
    path = ["F3", "E3", "D3", "C3", "C2", "C1", "B1", "A1", "A2", "A3", "A4"]
    step = {p: i + 1 for i, p in enumerate(path)}
    for r, rn in enumerate(rows):
        b += text(ox - 22, oy + r * cell + cell / 2, rn, 15, fill=MUTED)
        for c in range(cols):
            key = f"{rn}{c + 1}"
            x, y = ox + c * cell, oy + r * cell
            on = key in step
            b += (f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" '
                  f'fill="{"#f1d9d3" if on else "#fff"}" stroke="{LINE}"/>\n')
            if on:
                b += text(x + cell / 2, y + cell / 2, step[key], 16, fill=ACCENT, weight="bold")
    for c in range(cols):
        b += text(ox + c * cell + cell / 2, oy - 18, c + 1, 15, fill=MUTED)
    pts = []
    for p in path:
        r, c = rows.index(p[0]), int(p[1]) - 1
        pts.append((ox + c * cell + cell / 2, oy + r * cell + cell / 2))
    start = (pts[0][0], oy + rows.__len__() * cell + 34)
    d = "M" + " L".join(f"{x:.0f},{y:.0f}" for x, y in [start] + pts)
    b += f'<path d="{d}" fill="none" stroke="{ACCENT}" stroke-width="3" stroke-opacity=".35"/>\n'
    b += text(start[0], start[1] + 14, "起点（站在第三格前）", 13, fill=ACCENT)
    hx, hy = pts[-1][0], oy - 62
    b += f'<path d="M{pts[-1][0]:.0f},{pts[-1][1] - 14:.0f} L{hx:.0f},{hy + 12:.0f}" stroke="{ACCENT}" stroke-width="2" stroke-dasharray="4 3" marker-end="url(#arr)"/>\n'
    b += text(hx + 12, hy, "手印", 14, anchor="start", fill=ACCENT, weight="bold")
    lx = ox + cols * cell + 40
    notes = ["前进 4 格：F3→C3", "左移 2 格：C2→C1", "前进 2 格：B1→A1", "右移 3 格：A2→A4", "按手印，转身跑过", "黏液并射击光幕"]
    for i, n in enumerate(notes):
        b += text(lx, oy + 40 + i * 30, n, 14, anchor="start")
    return svg(lx + 200, start[1] + 40, b)


def spheres():
    vals = [[1, 1, 5, 1], [3, 6, 1, 8], [1, 8, 8, 7]]
    r, gap, ox, oy = 40, 120, 110, 130
    b = text(ox + 20, 34, "12 点方向为 1，顺时针 1→8", 14, anchor="start", fill=MUTED)
    for i, row in enumerate(vals):
        for j, v in enumerate(row):
            cx, cy = ox + j * gap, oy + i * gap
            b += f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#fff" stroke="{LINE}" stroke-width="2"/>\n'
            for k in range(8):
                a = math.radians(-90 + k * 45)
                x1, y1 = cx + (r - 8) * math.cos(a), cy + (r - 8) * math.sin(a)
                x2, y2 = cx + r * math.cos(a), cy + r * math.sin(a)
                b += f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{MUTED}"/>\n'
            a = math.radians(-90 + (v - 1) * 45)
            b += (f'<line x1="{cx}" y1="{cy}" x2="{cx + (r - 6) * math.cos(a):.1f}" y2="{cy + (r - 6) * math.sin(a):.1f}" '
                  f'stroke="{ACCENT}" stroke-width="4" stroke-linecap="round"/>\n')
            b += f'<circle cx="{cx}" cy="{cy}" r="13" fill="{ACCENT}"/>\n'
            b += text(cx, cy, v, 15, fill="#fff", weight="bold")
    b += f'<rect x="{ox - 66}" y="{oy - 66}" width="26" height="26" fill="none" stroke="{ACCENT}" stroke-width="2" stroke-dasharray="4 3"/>\n'
    b += text(ox - 53, oy - 82, "出口", 13, fill=ACCENT)
    return svg(ox + 3 * gap + 70, oy + 2 * gap + 70, b)


def flames():
    links = {1: 5, 2: 4, 3: 6, 4: 1, 5: 7, 6: 2, 7: 8, 8: 3}
    cx, cy, R = 230, 220, 150
    pos = {}
    b = ""
    for n in range(1, 9):
        a = math.radians(-90 + (n - 1) * 45)
        pos[n] = (cx + R * math.cos(a), cy + R * math.sin(a))
    for s, t in links.items():
        (x1, y1), (x2, y2) = pos[s], pos[t]
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        ux, uy = dx / L, dy / L
        mx, my = (x1 + x2) / 2 - uy * 18, (y1 + y2) / 2 + ux * 18
        b += (f'<path d="M{x1 + ux * 26:.1f},{y1 + uy * 26:.1f} Q{mx:.1f},{my:.1f} {x2 - ux * 28:.1f},{y2 - uy * 28:.1f}" '
              f'fill="none" stroke="{MUTED}" stroke-width="1.6" marker-end="url(#arrg)"/>\n')
    for n, (x, y) in pos.items():
        hot = n in (1, 2, 3, 7)
        b += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="22" fill="{ACCENT if hot else "#fff"}" stroke="{ACCENT}" stroke-width="2"/>\n'
        b += text(x, y, n, 17, fill="#fff" if hot else ACCENT, weight="bold")
    b += text(pos[1][0], pos[1][1] - 38, "“射击宝石”房间", 13, fill=MUTED)
    lx = cx + R + 70
    b += text(lx, 70, "转动一个拨盘会连带转动：", 14, anchor="start")
    for i, (s, t) in enumerate(links.items()):
        b += text(lx, 104 + i * 26, f"{s} → {t}", 15, anchor="start")
    b += text(lx, 104 + 8 * 26 + 14, "红底：可行解 1、2、3、7", 14, anchor="start", fill=ACCENT, weight="bold")
    return svg(lx + 230, cy + R + 60, b)


def heptagram():
    cx, cy, R = 220, 210, 150
    gems = [("R", "红", "#c0392b", "红"), ("O", "橙", "#e67e22", "橙"), ("Y", "黄", "#f1c40f", "黄"),
            ("G", "绿", "#27ae60", "绿"), ("B", "蓝", "#48c9b0", "浅青绿色"),
            ("I", "靛", "#3b4a8c", "发灰的蓝宝石"), ("V", "紫", "#5b2c6f", "最深、不太圆")]
    pts = [(cx + R * math.cos(math.radians(-90 + k * 360 / 7)), cy + R * math.sin(math.radians(-90 + k * 360 / 7))) for k in range(7)]
    order = [(k * 3) % 7 for k in range(8)]
    d = "M" + " L".join(f"{pts[i][0]:.1f},{pts[i][1]:.1f}" for i in order) + " Z"
    b = f'<path d="{d}" fill="none" stroke="{LINE}" stroke-width="2"/>\n'
    for (x, y), (letter, cn, col, _) in zip(pts, gems):
        b += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="22" fill="{col}" stroke="#fff" stroke-width="3"/>\n'
        b += text(x, y, letter, 16, fill="#fff", weight="bold")
    lx = cx + R + 70
    b += text(lx, 60, "地上字母 → 放哪颗宝石", 14, anchor="start", weight="bold")
    for i, (letter, cn, col, desc) in enumerate(gems):
        y = 96 + i * 34
        b += f'<circle cx="{lx + 10}" cy="{y}" r="10" fill="{col}"/>\n'
        b += text(lx + 30, y, f"{letter}（{cn}）：{desc}", 14, anchor="start")
    b += text(lx, 96 + 7 * 34 + 6, "尖角位置为示意，以地上字母为准", 13, anchor="start", fill=MUTED)
    return svg(lx + 250, cy + R + 50, b)


def seven_doors():
    cx, cy, R = 330, 290, 150
    doors = {"a": (1, "音乐门", "排箫"), "b": (7, "夜莺地板", "臂环"), "c": (5, "塞壬室", "耳塞"),
             "d": (4, "冰室", "温热的烧瓶"), "e": (2, "图书室", "眼镜+油"), "f": (6, "礼拜堂", "银钥匙"),
             "g": (3, "人脸门", "暗语 SPIRIT")}
    b = f'<circle cx="{cx}" cy="{cy}" r="{R}" fill="none" stroke="{LINE}" stroke-width="2"/>\n'
    b += f'<circle cx="{cx}" cy="{cy}" r="34" fill="#efe7da" stroke="{LINE}"/>\n' + text(cx, cy, "中央柱", 13, fill=MUTED)
    ex, ey = cx, cy + R
    b += f'<rect x="{ex - 26}" y="{ey - 8}" width="52" height="16" fill="{MUTED}"/>\n' + text(ex, ey + 24, "入口", 13, fill=MUTED)
    letters = "abcdefg"
    for i, L in enumerate(letters):
        ang = math.radians(90 + (i + 1) * 360 / 8)
        x, y = cx + R * math.cos(ang), cy + R * math.sin(ang)
        n, name, need = doors[L]
        b += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="24" fill="{ACCENT}"/>\n' + text(x, y, n, 17, fill="#fff", weight="bold")
        tx, ty = cx + (R + 62) * math.cos(ang), cy + (R + 62) * math.sin(ang)
        b += text(tx, ty - 9, f"{L} {name}", 13, weight="bold") + text(tx, ty + 9, f"用：{need}", 12, fill=MUTED)
    b += text(cx, 30, "红圈数字＝建议顺序；门按顺时针 a–g", 13, fill=MUTED)
    return svg(cx * 2, cy + R + 70, b)


def arqua():
    W, H = 760, 420
    bw, bh = 128, 38
    nodes = {
        "flint": (20, 30, "燧石"), "cyl": (20, 80, "圆筒"),
        "mortar": (20, 150, "研钵"), "pestle": (20, 200, "研杵"),
        "red": (20, 270, "红粉末"), "black": (20, 320, "黑粉末"),
        "cf": (210, 55, "圆筒与燧石"), "mp": (210, 175, "研钵与研杵"), "snow": (210, 295, "碗与雪"),
        "scroll": (210, 0, "卷轴（用放大镜看过）"),
        "tinder": (400, 0, "BURN → 火绒"), "fire": (590, 0, "火绒（燃烧中）"),
        "amber": (400, 235, "BONG → 琥珀"), "incense": (590, 175, "琥珀与研钵"),
        "grind": (400, 355, "GRIND → 水烟壶"),
    }
    b = ""

    def box(k, hot=False):
        x, y, s = nodes[k]
        w = bw if len(s) < 8 else 160
        return (f'<rect x="{x}" y="{y + 20}" width="{w}" height="{bh - 6}" rx="6" fill="{"#f1d9d3" if hot else "#fff"}" stroke="{ACCENT if hot else LINE}" stroke-width="1.5"/>\n'
                + text(x + w / 2, y + 20 + (bh - 6) / 2, s, 13))

    def edge(a, c):
        xa, ya, sa = nodes[a]
        xc, yc, _ = nodes[c]
        wa = bw if len(sa) < 8 else 160
        return (f'<path d="M{xa + wa},{ya + 20 + 16} C{xa + wa + 30},{ya + 36} {xc - 30},{yc + 36} {xc - 2},{yc + 36}" '
                f'fill="none" stroke="{MUTED}" stroke-width="1.5" marker-end="url(#arrg)"/>\n')

    for a, c in [("flint", "cf"), ("cyl", "cf"), ("mortar", "mp"), ("pestle", "mp"), ("red", "snow"), ("black", "snow"),
                 ("scroll", "tinder"), ("cf", "tinder"), ("tinder", "fire"), ("cf", "fire"),
                 ("snow", "amber"), ("cf", "amber"), ("amber", "incense"), ("mp", "incense")]:
        b += edge(a, c)
    for k in nodes:
        b += box(k, hot=k in ("fire", "incense", "snow"))
    b += text(W / 2, H + 6, "红框为放到喷泉的元素；另有扇子直接放上，水烟壶在 GRIND 暗板取得", 13, fill=MUTED)
    return svg(W, H + 26, b)


def ch2_route():
    W, H = 1080, 740
    bw, bh = 190, 58
    N = {
        "study": (40, 30, "书房", "1–4 · 43"),
        "lava": (40, 150, "熔岩河平台", "5–6 · 方形凹槽 42"),
        "pool": (40, 270, "水池房间", "7"),
        "penta": (320, 270, "五芒星房间", "8–9 拿宝珠"),
        "small": (320, 150, "小书房（宝珠门）", "10–11 陵墓地图"),
        "round": (600, 150, "圆形房间（过桥）", "12–14 霰弹枪"),
        "red": (320, 400, "红色五芒星·石棺", "15–16 枢纽"),
        "store": (40, 400, "储藏室", "17–21 拿钥匙"),
        "hands": (600, 400, "手印房间·传送台", "22–24 读墙上的字"),
        "gate": (320, 520, "吊闸", "25–26"),
        "boxes": (40, 520, "写字门房·箱子房", "27–28"),
        "throne": (40, 640, "王座厅", "29 坐王座"),
        "hall": (600, 520, "双雕像大厅", "30 · 36 念力量之语"),
        "bridge": (860, 640, "木桥房间", "31–34"),
        "temple": (860, 400, "神殿", "35 赦刃、法杖"),
        "flor": (600, 640, "弗洛伦廷", "37–38"),
        "maus": (320, 640, "陵墓", "39–41 金蛇雕像"),
    }
    b = ""

    def c(k):
        x, y, *_ = N[k]
        return x + bw / 2, y + bh / 2

    def edge(a, z, label="", dash=False, color=MUTED):
        (x1, y1), (x2, y2) = c(a), c(z)
        dx, dy = x2 - x1, y2 - y1
        # 从方框边缘出发
        def clip(dx, dy):
            if dx == 0 and dy == 0:
                return 0, 0
            t = min((bw / 2 + 4) / abs(dx) if dx else 9e9, (bh / 2 + 4) / abs(dy) if dy else 9e9)
            return dx * t, dy * t
        ox, oy = clip(dx, dy)
        out = (f'<path d="M{x1 + ox:.0f},{y1 + oy:.0f} L{x2 - ox:.0f},{y2 - oy:.0f}" stroke="{color}" stroke-width="2" '
               f'{"stroke-dasharray=\"6 4\"" if dash else ""} fill="none" marker-end="url(#{"arr" if color == ACCENT else "arrg"})"/>\n')
        if label:
            out += (text((x1 + x2) / 2, (y1 + y2) / 2 - 12, label, 12, fill=color) if abs(dy) < 1 else text((x1 + x2) / 2 + 8, (y1 + y2) / 2, label, 12, anchor="start", fill=color))
        return out

    for a, z, lab in [("study", "lava", "书柜暗门"), ("lava", "pool", ""), ("pool", "penta", ""),
                      ("penta", "small", "宝珠"), ("penta", "round", "左通道"), ("penta", "red", "木门左边的门"),
                      ("red", "store", "拉杆门"), ("red", "hands", "角落拉杆门"), ("red", "gate", "石棺后门"),
                      ("gate", "boxes", "左门"), ("boxes", "throne", "右楼梯"), ("gate", "hall", "往下的台阶"),
                      ("hall", "bridge", "右门（拉杆/钥匙）"), ("bridge", "temple", "台阶"),
                      ("hall", "flor", "雕像后通道"), ("flor", "maus", "赦刃开门")]:
        b += edge(a, z, lab)
    mx = N["maus"][0] + bw / 2
    b += (f'<path d="M{mx:.0f},{N["maus"][1] + bh + 2} L{mx:.0f},716 L14,716 L14,{N["lava"][1] + bh / 2} L{N["lava"][0] - 4},{N["lava"][1] + bh / 2}" '
          f'stroke="{ACCENT}" stroke-width="2" stroke-dasharray="6 4" fill="none" marker-end="url(#arr)"/>\n')
    b += text(180, 728, "陵墓 → 原路返回熔岩河平台（第 42 步）", 12, anchor="start", fill=ACCENT)
    for k, (x, y, name, sub) in N.items():
        hot = k in ("study", "maus", "temple", "throne")
        b += (f'<rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="8" fill="{"#f1d9d3" if hot else "#fff"}" '
              f'stroke="{ACCENT if hot else LINE}" stroke-width="1.5"/>\n')
        b += text(x + bw / 2, y + 20, name, 14, weight="bold") + text(x + bw / 2, y + 41, sub, 12, fill=MUTED)
    b += text(W - 20, H + 4, "区域连接示意，不按实际比例；数字对应正文步骤", 12, anchor="end", fill=MUTED)
    return svg(W, H + 24, b)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in [("grid", grid), ("spheres", spheres), ("flames", flames), ("heptagram", heptagram),
                     ("seven-doors", seven_doors), ("arqua-craft", arqua), ("ch2-route", ch2_route)]:
        (OUT / f"{name}.svg").write_text(fn(), encoding="utf-8")
        print(name)


if __name__ == "__main__":
    main()
