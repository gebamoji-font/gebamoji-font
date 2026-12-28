#!/usr/bin/env python3
"""骨格データ + 筆の規則 -> TTF

使い方: python3 tools/build.py [骨格.txt ...] [出力.ttf]
必要:   pip install fonttools shapely
"""
import math
import sys
import zlib
from dataclasses import dataclass, field

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

# ---- 筆の規則(長さは骨格の単位。字幅 = 100)-------------------------------
WIDTH = 15.0      # 基本の線幅
MIN_WIDTH = 8.0   # 混んだ所でもこれより細くしない
MIN_GAP = 5.0     # 平行な線の間に残す隙間
RISE = 0.07       # 横画の右上がり(傾き)。縦画は垂直のまま
PART_THIN = 0.35  # 部品を縮めたときの細り。0 = 細らない、1 = 縮小コピーと同じ
FLARE = 0.06      # 1画の書き始めから終わりへの太り
WOBBLE = 0.9      # 手書きのゆらぎの大きさ
ROUND = 10.0      # 「r」を付けた角の丸み
MIN_HOLE = 12.0   # これより小さい穴は埋める(面積)
SOFT = 0.7        # インクのにじみで角が丸まる量

# ---- フォントの寸法 --------------------------------------------------------
UPM, ASCENT, DESCENT = 1000, 880, -120
SCALE = 6.2       # 骨格 1 単位 = 6.2 フォント単位
SIDE = 18         # 横組みの左右の空き
VGAP = 10         # 縦組みの字間


@dataclass
class Node:
    x: float
    y: float
    smooth: bool = False
    rounded: bool = False


@dataclass
class Stroke:
    nodes: list
    width: tuple = None
    cap: str = "butt"
    scale: float = 1.0  # 部品として縮めた率(縦横の相乗平均)


@dataclass
class Ref:
    """部品の配置。box は線の中心がおさまる範囲 (x0, y0, x1, y1)。"""
    name: str
    box: tuple
    where: str


@dataclass
class Glyph:
    char: str
    tag: str
    height: float
    rise: float = RISE
    adv: float = 0  # 0 = 字の実際の幅で送る。それ以外は固定幅(位置も保つ)
    items: list = field(default_factory=list)  # Stroke または Ref
    strokes: list = field(default_factory=list)  # 部品を展開した後の画


def parse(paths):
    glyphs = []
    lines = ((path, no, line) for path in paths for no, line in enumerate(open(path, encoding="utf-8"), 1))
    for path, no, line in lines:
        tokens = line.split()
        if not tokens or tokens[0] == "#":
            continue
        opts = dict(t.split("=", 1) for t in tokens if "=" in t)
        try:
            if "h" in opts:
                char, _, tag = tokens[0].partition("[")
                glyphs.append(Glyph(char, tag.rstrip("]"), float(opts["h"]),
                                    float(opts.get("rise", RISE)), float(opts.get("adv", 0))))
                continue
            if tokens[0][0] == "@":
                x0, y0, x1, y1 = map(float, tokens[1].split(","))
                if x1 <= x0 or y1 <= y0:
                    raise ValueError("範囲は 左,上,右,下 の順")
                glyphs[-1].items.append(Ref(tokens[0][1:], (x0, y0, x1, y1), f"{path}:{no}"))
                continue
            nodes = []
            for t in (t for t in tokens if "=" not in t):
                x, y = t.strip("~r").split(",")
                nodes.append(Node(float(x), float(y), t[0] == "~", t[-1] == "r"))
            width = tuple(map(float, opts["w"].split(":"))) if "w" in opts else None
            glyphs[-1].items.append(Stroke(nodes, width, opts.get("cap", "butt")))
        except (ValueError, IndexError) as e:
            sys.exit(f"{path}:{no}: 読めない行です: {line.strip()} ({e})")
    index = {}
    for g in glyphs:  # 同じ字に [part] があれば、部品としてはそちらを使う
        if g.tag == "part" or (not g.tag and g.char not in index):
            index[g.char] = g
    for g in glyphs:
        g.strokes = expand(g, index, ())
    return glyphs


def expand(glyph, index, stack):
    """部品の参照を画に展開する。部品の中の部品も使える。"""
    out = []
    for item in glyph.items:
        if isinstance(item, Stroke):
            out.append(item)
            continue
        part = index.get(item.name)
        if part is None:
            sys.exit(f"{item.where}: 部品「{item.name}」がありません")
        if part is glyph or part in stack:
            sys.exit(f"{item.where}: 部品「{item.name}」が自分自身を含んでいます")
        out += place(expand(part, index, (*stack, glyph)), item.box)
    return out


def place(strokes, box):
    """画の集まりを box に合わせて伸縮する。"""
    xs = [n.x for s in strokes for n in s.nodes]
    ys = [n.y for s in strokes for n in s.nodes]
    x0, y0 = min(xs), min(ys)
    sx = (box[2] - box[0]) / (max(xs) - x0)
    sy = (box[3] - box[1]) / (max(ys) - y0)
    k = math.sqrt(sx * sy)
    return [
        Stroke([Node(box[0] + (n.x - x0) * sx, box[1] + (n.y - y0) * sy, n.smooth, n.rounded)
                for n in s.nodes],
               tuple(w * k for w in s.width) if s.width else None, s.cap, s.scale * k)
        for s in strokes]


def make_warp(glyph):
    """右上がりとゆらぎ。座標の関数なので、画どうしの接点はずれない。"""
    seed = zlib.crc32((glyph.char + glyph.tag).encode())
    ph = [(seed >> (8 * i) & 255) / 255 * math.tau for i in range(4)]

    def warp(p):
        x, y = p
        dx = WOBBLE * math.sin(y / 27 + ph[0]) + WOBBLE * 0.5 * math.sin(x / 19 + ph[1])
        dy = WOBBLE * math.sin(x / 31 + ph[2]) + WOBBLE * 0.5 * math.sin(y / 17 + ph[3])
        return x + dx, y + dy - glyph.rise * (x - 50)
    return warp


def lerp(a, b, t):
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def catmull(pts, n=14):
    """全点を通る曲線(centripetal Catmull-Rom)。"""
    ext = [lerp(pts[1], pts[0], 2)] + pts + [lerp(pts[-2], pts[-1], 2)]
    out = [pts[0]]
    for p0, p1, p2, p3 in zip(ext, ext[1:], ext[2:], ext[3:]):
        t0 = 0.0
        t1 = t0 + math.dist(p0, p1) ** 0.5
        t2 = t1 + math.dist(p1, p2) ** 0.5
        t3 = t2 + math.dist(p2, p3) ** 0.5
        for i in range(1, n + 1):
            t = t1 + (t2 - t1) * i / n
            a1 = lerp(p0, p1, (t - t0) / (t1 - t0))
            a2 = lerp(p1, p2, (t - t1) / (t2 - t1))
            a3 = lerp(p2, p3, (t - t2) / (t3 - t2))
            b1 = lerp(a1, a2, (t - t0) / (t2 - t0))
            b2 = lerp(a2, a3, (t - t1) / (t3 - t1))
            out.append(lerp(b1, b2, (t - t1) / (t2 - t1)))
    return out


def split(stroke):
    """1画を角で区切る。戻り値: [(点列, 直線か)]"""
    runs, cur = [], [stroke.nodes[0]]
    for node in stroke.nodes[1:]:
        cur.append(node)
        if not node.smooth:
            runs.append(cur)
            cur = [node]
    if len(cur) > 1:
        runs.append(cur)
    out = []
    for run in runs:
        pts = [(n.x, n.y) for n in run]
        if len(pts) == 2:
            out.append(([lerp(*pts, i / 12) for i in range(13)], True))
        else:
            out.append((catmull(pts), False))
    return out


def thin(seg, others, scale):
    """混んだ所の細り: 最も近い平行線との間に MIN_GAP を残す線幅。"""
    (ax, ay), (bx, by) = seg
    length = math.dist(*seg)
    ux, uy = (bx - ax) / length, (by - ay) / length
    width = WIDTH * min(scale, 1) ** PART_THIN
    for c, d in others:
        ol = math.dist(c, d)
        if abs(ux * (d[1] - c[1]) - uy * (d[0] - c[0])) / ol > 0.3:
            continue  # 平行でない
        s, e = sorted((p[0] - ax) * ux + (p[1] - ay) * uy for p in (c, d))
        if min(e, length) - max(s, 0) < 0.3 * min(length, ol):
            continue  # 並んでいない
        mx, my = lerp(c, d, 0.5)
        dist = abs(-(mx - ax) * uy + (my - ay) * ux)
        if dist > 3:
            width = min(width, dist - MIN_GAP)
    return max(width, MIN_WIDTH)


def offset(pts, i, w):
    a, b = pts[max(i - 1, 0)], pts[min(i + 1, len(pts) - 1)]
    n = math.dist(a, b)
    nx, ny = -(b[1] - a[1]) / n * w / 2, (b[0] - a[0]) / n * w / 2
    x, y = pts[i]
    return (x + nx, y + ny), (x - nx, y - ny)


def ribbon(pts, w0, w1):
    """点列に沿った帯。短い四角形の和なので、強く曲がっても裏返らない。"""
    last = len(pts) - 1
    sides = [offset(pts, i, w0 + (w1 - w0) * i / last) for i in range(len(pts))]
    quads = [Polygon([a, c, d, b]).convex_hull for (a, b), (c, d) in zip(sides, sides[1:])]
    return unary_union([q.buffer(0.01) for q in quads])


def corner(prev, nxt, w0, w1, rounded):
    """角の外側を埋める。"""
    p = prev[-1]
    if rounded:
        return Point(p).buffer(min(w0, w1) / 2)
    d0 = (p[0] - prev[-2][0], p[1] - prev[-2][1])
    d1 = (nxt[1][0] - p[0], nxt[1][1] - p[1])
    cross = d0[0] * d1[1] - d0[1] * d1[0]
    k = 0 if cross < 0 else 1
    a, b = offset(prev, len(prev) - 1, w0)[k], offset(nxt, 0, w1)[k]
    poly = [p, a, b]
    dot = d0[0] * d1[0] + d0[1] * d1[1]
    if dot > -0.35 * math.hypot(*d0) * math.hypot(*d1):  # 鋭角はとがらせず平らに切る
        t = ((b[0] - a[0]) * d1[1] - (b[1] - a[1]) * d1[0]) / cross if cross else 0
        poly = [p, a, (a[0] + d0[0] * t, a[1] + d0[1] * t), b]
    return Polygon(poly).convex_hull.buffer(0.01)


def round_nodes(stroke):
    """「r」の角を、手前と先の2点を通る弧に置き換える。"""
    nodes, src = [], stroke.nodes
    for i, n in enumerate(src):
        if not n.rounded or i in (0, len(src) - 1):
            nodes.append(n)
            continue
        c = (n.x, n.y)
        ends = []
        for m in (src[i - 1], src[i + 1]):
            q = (m.x, m.y)
            ends.append(lerp(c, q, min(ROUND * min(stroke.scale, 1) / math.dist(c, q), 0.45)))
        mid = lerp(c, lerp(*ends, 0.5), 0.5)
        nodes += [Node(*ends[0], rounded=True), Node(*mid, smooth=True), Node(*ends[1], rounded=True)]
    return Stroke(nodes, stroke.width, stroke.cap, stroke.scale)


def outline(glyph):
    """1字分の輪郭(shapely、骨格の単位、y は下向き)。"""
    warp = make_warp(glyph)
    # 細りは「r」を弧に置き換える前の直線で測る
    straight = [(run[0], run[-1]) for s in glyph.strokes for run, is_line in split(s) if is_line]
    shapes = []
    for stroke in glyph.strokes:
        s = round_nodes(stroke)
        runs = split(s)
        widths = []
        for run, is_line in runs:
            seg = (run[0], run[-1])
            widths.append(thin(seg, [o for o in straight if o != seg], s.scale) if is_line else None)
        known = [w for w in widths if w]
        widths = [w or (min(known) if known else WIDTH * min(s.scale, 1) ** PART_THIN) for w in widths]
        runs = [[warp(p) for p in run] for run, _ in runs]
        if stroke.width:
            if stroke.cap == "round":  # しずく形: 両端の円を包む
                discs = [Point(p).buffer(w / 2, 24) for p, w in zip((runs[0][0], runs[0][-1]), stroke.width)]
                shapes.append(unary_union(discs).convex_hull)
            else:
                shapes.append(ribbon(runs[0], *stroke.width))
            continue
        for i, (run, w) in enumerate(zip(runs, widths)):
            f = FLARE if len(runs) == 1 else 0
            shapes.append(ribbon(run, w * (1 - f), w * (1 + f)))
            if i:
                node = [n for n in s.nodes[1:-1] if not n.smooth][i - 1]
                shapes.append(corner(runs[i - 1], run, widths[i - 1], w, node.rounded))
    shape = unary_union(shapes)
    shape = shape.buffer(-SOFT).buffer(2 * SOFT).buffer(-SOFT)
    # 線の重なりでできた、ごく小さい穴はつぶす
    return unary_union([
        Polygon(p.exterior, [r for r in p.interiors if Polygon(r).area >= MIN_HOLE])
        for p in getattr(shape, "geoms", [shape])])


def draw(shape, height, adv):
    """shapely -> TrueType。横組みでは em の中央に置く。"""
    x0, _, x1, _ = (0, 0, adv, 0) if adv else shape.bounds
    mid = (ASCENT + DESCENT) / 2
    pen = TTGlyphPen(None)
    polys = getattr(shape, "geoms", [shape])
    for poly in polys:
        poly = orient(Polygon(
            [((x - x0) * SCALE + SIDE, mid + (height / 2 - y) * SCALE) for x, y in poly.exterior.coords],
            [[((x - x0) * SCALE + SIDE, mid + (height / 2 - y) * SCALE) for x, y in r.coords] for r in poly.interiors],
        ).simplify(0.6), -1)
        for ring in (poly.exterior, *poly.interiors):
            pts = [(round(x), round(y)) for x, y in ring.coords[:-1]]
            pts = [p for i, p in enumerate(pts) if p != pts[i - 1]]
            if len(pts) < 3 or abs(Polygon(pts).area) < 60:
                continue
            pen.moveTo(pts[0])
            for p in pts[1:]:
                pen.lineTo(p)
            pen.closePath()
    return pen.glyph(), round((x1 - x0) * SCALE + 2 * SIDE)


TWINS = {"!": "！", "？": "?"}  # 全角と半角で同じ字形を使う
SOURCES = ["skeleton/a-type.txt", "skeleton/a-type-kana.txt", "skeleton/a-type-kanji.txt"]


def build(src, dst):
    order, cmap, subs = [".notdef", "space"], {32: "space", 0x3000: "space"}, {"vert": [], "ss01": []}
    empty = TTGlyphPen(None).glyph()
    outlines, hadv = {".notdef": empty, "space": empty}, {".notdef": 500, "space": 300}
    glyphs = parse(src)
    for g in glyphs:
        if g.tag == "part":
            continue
        base = f"uni{ord(g.char):04X}"
        name = f"{base}.{g.tag}" if g.tag else base
        if name in outlines:
            sys.exit(f"{g.char} が重複しています")
        outlines[name], hadv[name] = draw(outline(g), g.height, g.adv)
        order.append(name)
        if g.tag:
            if g.tag not in subs:
                sys.exit(f"{g.char}[{g.tag}]: 使える印は part / {' / '.join(subs)} です")
            subs[g.tag].append((base, name))
        else:
            cmap[ord(g.char)] = name
            if g.char in TWINS:
                cmap[ord(TWINS[g.char])] = name
    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(outlines)
    glyf = fb.font["glyf"]
    fb.setupHorizontalMetrics({n: (hadv[n], getattr(glyf[n], "xMin", 0)) for n in order})
    fb.setupHorizontalHeader(ascent=ASCENT, descent=DESCENT)
    # 縦組みは字の実際の高さで送る。実物どおり、上下の字がほぼ接する。
    fb.setupVerticalMetrics({
        n: (glyf[n].yMax - glyf[n].yMin + VGAP, VGAP // 2) if glyf[n].numberOfContours else (300, 0)
        for n in order})
    fb.setupVerticalHeader(ascent=500, descent=-500)
    fb.setupNameTable({"familyName": "Geba Proto A", "styleName": "Regular"})
    fb.setupOS2(sTypoAscender=ASCENT, sTypoDescender=DESCENT, usWinAscent=ASCENT,
                usWinDescent=-DESCENT, usWeightClass=900)
    fb.setupPost()
    # 日時を固定し、同じ入力なら同じファイルになるようにする
    fb.updateHead(created=3849984000, modified=3849984000)
    fb.font.recalcTimestamp = False
    features = "".join(
        f"feature {tag} {{ {' '.join(f'sub {a} by {b};' for a, b in pairs)} }} {tag};\n"
        for tag, pairs in subs.items() if pairs)
    if features:
        fb.addOpenTypeFeatures(
            "languagesystem DFLT dflt; languagesystem kana dflt; languagesystem hani dflt;\n" + features)
    fb.save(dst)
    refs = [i.name for g in glyphs for i in g.items if isinstance(i, Ref)]
    print(f"{dst}: {len(order) - 2} 字形、部品 {len(set(refs))} 種を {len(refs)} か所で使用")


if __name__ == "__main__":
    args = sys.argv[1:]
    out = args.pop() if args and args[-1].endswith(".ttf") else "fonts/GebaProtoA.ttf"
    build(args or SOURCES, out)
