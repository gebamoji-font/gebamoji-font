#!/usr/bin/env python3
"""骨格データ + 筆の規則 -> TTF

使い方: python3 tools/build.py            標準と極太の両方を fonts/ に作る
        python3 tools/build.py Heavy      片方だけ作る
必要:   pip install fonttools shapely
"""
import math
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from shapely.affinity import scale
from shapely.geometry import LinearRing, LineString, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import polygonize, unary_union

# ---- 筆の規則(長さは骨格の単位。字幅 = 100)-------------------------------
RISE = 0.03       # 横画の右上がり(傾き)。縦画は垂直のまま。ビラ16枚の中央値が約0.03
PART_THIN = 0.35  # 部品を縮めたときの細り。0 = 細らない、1 = 縮小コピーと同じ
CURVE_THIN = 0.7  # 曲線は、混んでいても基本の太さのこの割合までしか細らせない
LOOP_FILL = 1.3   # 小さな輪の線幅の上限(輪の半径に対する割合)
SLIVER = 0.5      # 半径がこれ以下の輪は、輪と見なさない
LOOP_THIN = 0.55  # ただし、基本の太さのこの割合より細くはしない
SHORT_THIN = 0.75 # 短い点の横を通る長い線も、この割合までしか細らせない
EVEN = 1.2        # 1字の中の、いちばん太い線と細い線の比の上限
CROWD = 1.4       # 混んだ字を太らせる上限(細い所の線幅に対する倍率)。これ以上太らせると、すき間が埋まる
TOUCH = 4.0       # 骨格がこれより近ければ、接している画と見なす
FLARE = 0.06      # 1画の書き始めから終わりへの太り
WOBBLE = 0.9      # 手書きのゆらぎの大きさ
CURVE_EASE = 5.0  # 曲線をなめらかにならす範囲
STUB = 3.5        # 交わる線からの、これより短いはみ出しは切りそろえる
POKE = 7.0        # 突き抜けるなら、少なくともこれだけは出す
REACH = 1.0       # 相手の線にこれだけ届いていない端は、のばしてつなぐ
HOOK = 0.03       # はねの上がり(横に対する縦)。右上がりと打ち消し合って、水平になる
ROUND = 10.0      # 「r」を付けた角の丸み
MIN_HOLE = 26.0   # これより小さい穴は埋める(面積)
SOFT = 0.7        # インクのにじみで角が丸まる量


@dataclass(frozen=True)
class Brush:
    """筆の太さ。骨格は共通で、これだけを替えて別の太さを作る。"""
    width: float      # 基本の線幅
    min_width: float  # 混んだ所でもこれより細くしない
    min_gap: float    # 並んだ線の間に残す隙間
    wide: float       # 字幅の倍率。骨格だけを横に広げ、線の太さは変えない
    side: float       # 横組みの左右の空き(フォント単位)
    even: float       # 字ごとの太さの差を縮めるため、混んだ字もこの割合(基本の太さに対する)まで太らせる
    least: float      # とても混んだ字でも、太い線は基本の太さのこの割合より細くしない
    most: float       # 画の少ない字は、この割合まで細くする。混んだ字と並べたときの差を縮める
    even_at: float    # 細いほうから数えて、画の長さのこの割合にあたる線幅を、字全体の太さの基準にする
    fit: float        # 太った分だけ字を縮め、上下の枠に収める
    hwide: float      # 横組みの漢字の字幅の倍率(wide の代わりに使う)
    kana: float       # 横組みのかなの倍率。漢字と同じ大きさに見えるようにする


# 名前: (筆, OS/2 の太さ, 出力)
VERSION = "1.000"
COPYRIGHT = "Copyright 2026 gebamoji-font"
LICENSE = "This Font Software is licensed under the SIL Open Font License, Version 1.1. This license is available with a FAQ at: https://openfontlicense.org"
LICENSE_URL = "https://openfontlicense.org"
VENDOR_URL = "https://gebamoji.com/"
WEIGHTS = {
    "Regular": (Brush(15.0, 7.0, 5.0, 1.0, 18, 0.93, 0.87, 0.94, 0.27, 1.0, 1.1, 1.2), 700, "fonts/GebaMoji.ttf"),
    "Heavy": (Brush(21.0, 8.0, 4.0, 1.25, 12, 0.8, 0.7, 0.92, 0.2, 0.96, 1.25, 1.14), 900, "fonts/GebaMoji-Heavy.ttf"),
}

# ---- フォントの寸法 --------------------------------------------------------
UPM, ASCENT, DESCENT = 1000, 880, -120
SCALE = 6.2       # 骨格 1 単位 = 6.2 フォント単位
VGAP = 10         # 縦組みの字間

# ---- 横組みのそろえ方 ------------------------------------------------------
# 骨格の高さは字ごとに違い、縦組みではそのまま使う(実物どおり)。
# 横組みの実物は上下がそろうので、横組み用の字形は高さを合わせて別に作る。
LINE = 880        # 横組みの漢字の高さ(フォント単位)
GROW = 1.25       # 低い字(口・日など)を伸ばす倍率の上限
KANA_MAX = 1.08   # 濁点などで高くなるかなの上限(LINE に対する割合)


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
    grow: float = 1  # 横組み用に骨格を伸ばした率。端のはみ出しも同じだけ大きく見込む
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
    # 一 のように幅か高さのない部品は、その向きでは伸縮せず、範囲の中央に置く
    sx = (box[2] - box[0]) / (max(xs) - x0) if max(xs) > x0 else None
    sy = (box[3] - box[1]) / (max(ys) - y0) if max(ys) > y0 else None
    k = math.sqrt((sx or sy) * (sy or sx))
    bx = box[0] if sx else (box[0] + box[2]) / 2
    by = box[1] if sy else (box[1] + box[3]) / 2
    sx, sy = sx or 0, sy or 0
    return [
        Stroke([Node(bx + (n.x - x0) * sx, by + (n.y - y0) * sy, n.smooth, n.rounded)
                for n in s.nodes],
               tuple(w * k for w in s.width) if s.width else None, s.cap, s.scale * k)
        for s in strokes]


def make_warp(glyph, middle):
    """右上がりとゆらぎ。座標の関数なので、画どうしの接点はずれない。"""
    seed = zlib.crc32((glyph.char + glyph.tag).encode())
    ph = [(seed >> (8 * i) & 255) / 255 * math.tau for i in range(4)]

    def warp(p):
        x, y = p
        dx = WOBBLE * math.sin(y / 27 + ph[0]) + WOBBLE * 0.5 * math.sin(x / 19 + ph[1])
        dy = WOBBLE * math.sin(x / 31 + ph[2]) + WOBBLE * 0.5 * math.sin(y / 17 + ph[3])
        return x + dx, y + dy - glyph.rise * (x - middle)
    return warp


def lerp(a, b, t):
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def catmull(pts, n=24):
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
    return relax(out)


def relax(pts, step=1.5):
    """通る点で曲がりが急にならないよう、曲線全体をならす。両端は動かさない。"""
    line = LineString(pts)
    count = max(round(line.length / step), 4)
    pts = [line.interpolate(i / count, normalized=True).coords[0] for i in range(count + 1)]
    sigma = min(CURVE_EASE, line.length / 12)
    for _ in range(round(2 * (sigma / step) ** 2)):
        pts = [pts[0], *(((a[0] + 2 * b[0] + c[0]) / 4, (a[1] + 2 * b[1] + c[1]) / 4)
                         for a, b, c in zip(pts, pts[1:], pts[2:])), pts[-1]]
    return pts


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


def chords(run, is_line):
    """混み具合を測るための線分。曲線は短い弦に分ける。"""
    if is_line:
        return [(run[0], run[-1])]
    step = max(len(run) // 5, 1)
    pts = run[:-1:step] + [run[-1]]
    return [c for c in zip(pts, pts[1:]) if math.dist(*c) > 1]


def thin(seg, others, scale, brush, grow=1):
    """混んだ所の細り: 最も近い平行線との間に min_gap を残す線幅。"""
    (ax, ay), (bx, by) = seg
    length = math.dist(*seg)
    ux, uy = (bx - ax) / length, (by - ay) / length
    width = base = brush.width * min(scale, 1) ** PART_THIN
    k = brush.wide  # 平行かどうかは、広げる前の骨格で見る
    for c, d in others:
        ol = math.dist(c, d)
        vx, vy = (d[0] - c[0]) / k, d[1] - c[1]
        if abs((bx - ax) / k * vy - (by - ay) * vx) > 0.3 * math.hypot(vx, vy) * math.hypot((bx - ax) / k, by - ay):
            continue  # 平行でない
        s, e = sorted((p[0] - ax) * ux + (p[1] - ay) * uy for p in (c, d))
        side = min(e, length) - max(s, 0)  # 並んでいる長さ
        if side < 0.3 * min(length, ol):
            continue  # 並んでいない
        mx, my = lerp(c, d, 0.5)
        dist = abs(-(mx - ax) * uy + (my - ay) * ux)
        if dist > 3 * grow:  # これより近ければ、同じ所を通る線と見なす
            # 短い点が横にあるだけなら、長い線はあまり細らせない
            width = min(width, max(dist - brush.min_gap, base * SHORT_THIN if side < 0.3 * length else 0))
    return max(width, brush.min_width)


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
    turn = math.degrees(math.acos(max(-1, min(1, (d0[0] * d1[0] + d0[1] * d1[1])
                                              / (math.hypot(*d0) * math.hypot(*d1))))))
    # 100度までの折れは四角い角にし、それより鋭い折れは、とがらないように先を切る
    w = max(w0, w1)
    ext = math.tan(math.radians(min(turn, 100)) / 2) * w / 2
    if turn > 100:
        ext *= max(1 - (turn - 100) / 75, 0.2)
    u0, u1 = (tuple(c / math.hypot(*d) for c in d) for d in (d0, d1))
    tip = [(a[0] + u0[0] * ext, a[1] + u0[1] * ext), (b[0] - u1[0] * ext, b[1] - u1[1] * ext)]
    if turn <= 100 and cross:  # 太さの違う線どうしでも、辺の延長が交わる所を角にする
        t = ((b[0] - a[0]) * d1[1] - (b[1] - a[1]) * d1[0]) / cross
        tip = [(a[0] + d0[0] * t, a[1] + d0[1] * t)]
    return Polygon([p, a, *tip, b]).convex_hull.buffer(0.01)


def widen(stroke, k):
    """骨格を横に広げる。輪と「!」のしずくは、形を保って位置だけ動かす。"""
    if k == 1:
        return stroke
    mid = (min(n.x for n in stroke.nodes) + max(n.x for n in stroke.nodes)) / 2
    move = (lambda x: x + mid * (k - 1)) if stroke.cap != "butt" else (lambda x: x * k)
    nodes = [Node(move(n.x), n.y, n.smooth, n.rounded) for n in stroke.nodes]
    return Stroke(nodes, stroke.width, stroke.cap, stroke.scale)


def flatten_hook(stroke, brush):
    """縦画の下から左へはねる線を、平らに寝かせる。"""
    if len(stroke.nodes) < 3 or stroke.nodes[-2].smooth or stroke.nodes[-1].smooth:
        return stroke
    a, b, c = stroke.nodes[-3:]
    dx, dy = b.x - c.x, b.y - c.y
    if b.y - a.y > abs(b.x - a.x) and dx > 0 and dy > HOOK * dx:
        if dx < brush.width * 0.55 + STUB * 1.5:  # 縦画からほとんど出ないはねは、出っ張りに見えるので省く
            return Stroke(stroke.nodes[:-1], stroke.width, stroke.cap, stroke.scale)
        c = Node(c.x, b.y - HOOK * dx, c.smooth, c.rounded)
        return Stroke([*stroke.nodes[:-1], c], stroke.width, stroke.cap, stroke.scale)
    return stroke


def move_end(run, end, dist):
    """線の端を、線の向きに dist だけのばす(負なら縮める)。"""
    pts = run if end else run[::-1]
    while dist < 0 and len(pts) > 2 and math.dist(pts[-1], pts[-2]) <= 0.5 - dist:
        dist += math.dist(pts[-1], pts[-2])
        pts = pts[:-1]
    a, b = pts[-2], pts[-1]
    pts = [*pts[:-1], lerp(a, b, 1 + dist / math.dist(a, b))]
    return pts if end else pts[::-1]


def tidy(lines, grow=1):
    """線の端を、交わる相手に合わせて整える。

    lines: [(区切った線のリスト, 線幅のリスト)]。中身を書き換える。
    戻り値: 2本の端が出会う角 [((画, 端), (画, 端))]。端は 0 = 書き始め、1 = 書き終わり。
    """
    segs = []  # (画, 区切り, 始点, 終点, 幅, 書き始めを含むか, 書き終わりを含むか)
    for i, (runs, widths) in enumerate(lines):
        for j, (run, w) in enumerate(zip(runs, widths)):
            for k, (a, b) in enumerate(zip(run, run[1:])):
                segs.append((i, j, a, b, w, j == k == 0, j == len(runs) - 1 and k == len(run) - 2))
    found = {}
    for i, (runs, widths) in enumerate(lines):
        for end in (0, 1):
            run, w = runs[-end], widths[-end]
            tip, back = (run[-1], run[-2]) if end else (run[0], run[1])
            n = math.dist(tip, back)
            ux, uy = (tip[0] - back[0]) / n, (tip[1] - back[1]) / n
            best = None
            for bi, _, a, b, bw, first, last in segs:
                if bi == i:
                    continue
                size = math.dist(a, b)
                vx, vy = (b[0] - a[0]) / size, (b[1] - a[1]) / size
                sin = ux * vy - uy * vx
                if abs(sin) < 0.5:
                    continue
                qx, qy = a[0] - tip[0], a[1] - tip[1]
                d = (qx * vy - qy * vx) / sin      # 端から相手の線までの距離(手前なら正)
                at = (qx * uy - qy * ux) / sin     # 相手の線の上での位置
                before = w / 2 + REACH * grow if first else 0.01
                after = w / 2 + REACH * grow if last else 0.01
                half = bw / 2 / abs(sin)
                if not (-before <= at <= size + after and -half - POKE < d <= half + REACH * grow):
                    continue
                if best is None or (abs(sin) < 0.85, abs(d)) < (best[3] < 0.85, abs(best[0])):  # 直角に近い相手を優先
                    cross = (tip[0] + ux * d, tip[1] + uy * d)
                    ends = lines[bi][0][0][0], lines[bi][0][-1][-1]
                    e = min((0, 1), key=lambda k: math.dist(cross, ends[k]))
                    side = (bi, e) if math.dist(cross, ends[e]) / grow < w / 2 + STUB else None
                    best = (d, half, side, abs(sin))
            if best:
                found[i, end] = best
    joints = []
    for (i, end), (d, half, side, sin) in found.items():
        poke = -d / grow - half  # 伸ばす前の骨格でのはみ出しで見る
        if d < 0 and sin < 0.85:
            continue  # 斜めに抜ける払いは切らない
        if -d > 0.3 * sum(math.dist(r[0], r[-1]) for r in lines[i][0]):
            continue  # 短い点は切らない(消えてしまうため)
        if -d > 0.7 * math.dist(lines[i][0][-end][0], lines[i][0][-end][-1]):
            continue  # 折れ線の端の区間も、まるごとは切らない
        if poke > STUB:
            d = max(POKE - poke, 0)  # 突き抜ける線は、はっきり出す
        elif side in found and found[side][2] == (i, end) and -found[side][0] / grow - found[side][1] <= STUB:
            if (side, (i, end)) not in joints:
                joints.append(((i, end), side))
        runs = lines[i][0]
        runs[-end] = move_end(runs[-end], end, d)
    return joints


def even(lines, brush):
    """1字の中の線幅をそろえる。混んだ字は、細い所に合わせて字全体を細くする。

    lines: [(区切った線のリスト, 線幅のリスト)]。線幅を書き換える。
    戻り値: 許す線幅の (下限, 上限)。太さを指定した画も、これに合わせる。
    """
    marks = sorted((w, LineString(run).length) for runs, widths in lines for run, w in zip(runs, widths))
    rest = sum(n for _, n in marks) * brush.even_at
    for low, n in marks:
        rest -= n
        if rest <= 0:
            break
    else:
        return 0, math.inf
    high = max(low * EVEN, min(brush.width * brush.even, low * CROWD), brush.width * brush.least)
    high = min(high, brush.width * brush.most)
    for _, widths in lines:
        widths[:] = [min(max(w, high / EVEN), high) for w in widths]
    return high / EVEN, high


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


def outline(glyph, brush):
    """1字分の輪郭(shapely、骨格の単位、y は下向き)。"""
    warp = make_warp(glyph, 50 * brush.wide)
    grow = max(glyph.grow, 1)  # 骨格を伸ばした分、「近い」と見なす距離も広げる
    strokes = [flatten_hook(widen(s, brush.wide), brush) for s in glyph.strokes]
    # 細りは「r」を弧に置き換える前の直線で測る
    marks = [(i, is_line, c) for i, s in enumerate(strokes)
             for run, is_line in split(s) for c in chords(run, is_line)]
    # 枝分かれや交差の付け根は「並んだ線」ではないので、曲線がからむときは接する画と比べない
    paths = [LineString([p for run, _ in split(s) for p in run]) for s in strokes]
    narrow = [scale(p, 1 / brush.wide, 1, origin=(0, 0)) for p in paths]  # 接しているかは、広げる前の骨格で見る
    touch = [[a.distance(b) < TOUCH * grow for b in narrow] for a in narrow]
    faces = [(f, 2 * f.area / f.length) for f in polygonize(unary_union(paths))]
    faces = [(f, r) for f, r in faces if r > SLIVER]  # 線が折り返す所にできる、すき間のない輪は数えない
    shapes, lines = [], []
    for no, stroke in enumerate(strokes):
        s = round_nodes(stroke)
        runs = split(s)
        widths = []
        for run, is_line in runs:
            base = brush.width * min(s.scale, 1) ** PART_THIN
            near = [o for i, line, o in marks if o != (run[0], run[-1])
                    and ((line and is_line) or not touch[no][i])]
            width = min((thin(c, near, s.scale, brush, grow) for c in chords(run, is_line)), default=base)
            if not is_line:  # 曲線が囲む小さな輪は、中が埋まらない太さにとどめる
                path = LineString(run)
                rooms = [r * LOOP_FILL for f, r in faces
                         if f.exterior.intersection(path.buffer(0.5)).length > 0.4 * f.length]
                width = min(max(width, base * CURVE_THIN), max(min(rooms, default=base), base * LOOP_THIN))
            widths.append(width)
        lines.append(([run for run, _ in runs], widths))
    plain = [i for i, s in enumerate(strokes) if not s.width and s.cap != "ring"]
    low, high = even([lines[i] for i in plain], brush)
    joints = tidy([lines[i] for i in plain], grow)
    for s, (runs, widths) in zip(strokes, lines):
        s = round_nodes(s)
        runs = [[warp(p) for p in run] for run in runs]
        if s.cap == "ring":
            xs, ys = ([getattr(n, a) for n in s.nodes] for a in "xy")
            cx, cy, rx, ry = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)
            circle = [math.tau * i / 48 for i in range(48)]
            ring = [warp((cx + rx / 2 * math.cos(t), cy + ry / 2 * math.sin(t))) for t in circle]
            shapes.append(LinearRing(ring).buffer(min(widths[0], min(rx, ry) / 2 * LOOP_FILL) / 2, 24))
            continue
        if s.width:
            if s.cap == "round":  # しずく形: 両端の円を包む
                discs = [Point(p).buffer(w / 2, 24) for p, w in zip((runs[0][0], runs[0][-1]), s.width)]
                shapes.append(unary_union(discs).convex_hull)
            else:
                shapes.append(ribbon(runs[0], *(min(max(w, low), high) for w in s.width)))
            continue
        corners = [n for n in s.nodes[1:-1] if not n.smooth]
        for i, (run, w) in enumerate(zip(runs, widths)):
            if 0 < i < len(runs) - 1 and corners[i - 1].rounded and corners[i].rounded:
                w = widths[i] = min(widths[i - 1], widths[i + 1])  # 丸い角は、前後の線をなめらかにつなぐ
                shapes.append(ribbon(run, widths[i - 1], widths[i + 1]))
            else:
                f = FLARE if len(runs) == 1 else 0
                shapes.append(ribbon(run, w * (1 - f), w * (1 + f)))
            if i:
                shapes.append(corner(runs[i - 1], run, widths[i - 1], w, corners[i - 1].rounded))
    for ends in joints:  # 2本の端が出会う角を、1本の折れ線と同じように埋める
        (r0, w0), (r1, w1) = (
            ([warp(p) for p in (runs[-1] if end else runs[0][::-1])],
             widths[-end] * (1 + (FLARE if end else -FLARE) * (len(runs) == 1)))
            for (runs, widths), end in ((lines[plain[i]], end) for i, end in ends))
        shapes.append(corner(r0, r1[::-1], w0, w1, False))
    shape = unary_union(shapes)
    shape = shape.buffer(-SOFT).buffer(2 * SOFT).buffer(-SOFT)
    # 線の重なりでできた、ごく小さい穴はつぶす
    return unary_union([
        Polygon(p.exterior, [r for r in p.interiors if Polygon(r).area >= MIN_HOLE])
        for p in getattr(shape, "geoms", [shape])])


def draw(shape, height, adv, scale, side):
    """shapely -> TrueType。横組みでは em の中央に置く。"""
    x0, _, x1, _ = (0, 0, adv, 0) if adv else shape.bounds
    mid = (ASCENT + DESCENT) / 2
    pen = TTGlyphPen(None)
    polys = getattr(shape, "geoms", [shape])
    for poly in polys:
        poly = orient(Polygon(
            [((x - x0) * scale + side, mid + (height / 2 - y) * scale) for x, y in poly.exterior.coords],
            [[((x - x0) * scale + side, mid + (height / 2 - y) * scale) for x, y in r.coords] for r in poly.interiors],
        ).simplify(0.3), -1)
        for ring in (poly.exterior, *poly.interiors):
            pts = [(round(x), round(y)) for x, y in ring.coords[:-1]]
            pts = [p for i, p in enumerate(pts) if p != pts[i - 1]]
            if len(pts) < 3 or abs(Polygon(pts).area) < 60:
                continue
            pen.moveTo(pts[0])
            for p in pts[1:]:
                pen.lineTo(p)
            pen.closePath()
    return pen.glyph(), round((x1 - x0) * scale + 2 * side)


def is_kanji(char):
    return "一" <= char <= "鿿"


def fits_line(char):
    """横組み用の字形を別に作る字か。句読点・かぎかっこ・「ー」は縦横で共通の大きさにする。"""
    return is_kanji(char) or "ぁ" <= char <= "ヺ" or char in "!？"


def resize(glyph, kx, ky):
    """骨格を伸縮する。線の太さは後から付くので変わらない。"""
    strokes = [replace(s, nodes=[replace(n, x=n.x * kx, y=n.y * ky) for n in s.nodes],
                       width=s.width and tuple(w * ky for w in s.width)) for s in glyph.strokes]
    return replace(glyph, height=glyph.height * ky, strokes=strokes, grow=max(kx, ky))


def line_form(glyph, brush, natural):
    """横組み用の字形。漢字は高さを LINE にそろえ、かなは形を保って漢字と同じ大きさにする。

    natural: 骨格どおりの輪郭。戻り値: (伸縮した字, 筆, 輪郭, 高さ)
    """
    target = LINE / (SCALE * brush.fit)
    _, y0, _, y1 = natural.bounds
    if is_kanji(glyph.char):
        brush = replace(brush, wide=brush.hwide)
        ys = [n.y for s in glyph.strokes for n in s.nodes]
        span = max(ys) - min(ys)
        # 線の太さは伸び縮みしないので、骨格だけで高さの差を埋める
        k = min(1 + (target - (y1 - y0)) / span, GROW) if span > 20 else 1
        glyph, centered = resize(glyph, 1, k), True
    else:
        k = min(brush.kana, target * KANA_MAX / (y1 - y0))
        glyph, centered = resize(glyph, k, k), k < brush.kana  # 縮めたときだけ中央へ。ほかは骨格の位置を保つ
    shape = outline(glyph, brush)
    # 高さの半分が em の中央に来る。輪郭の中央を合わせたいときは、上下の端の和を高さとする
    return glyph, brush, shape, shape.bounds[1] + shape.bounds[3] if centered else glyph.height


def shape_glyph(job):
    """1字分の TrueType 字形。戻り値: (横組み, 縦組み専用または None)。それぞれ (字形, 送り)。"""
    glyph, brush = job
    size, side = SCALE * brush.fit, brush.side
    natural = outline(glyph, brush)
    plain = draw(natural, glyph.height, glyph.adv * brush.wide, size, side)
    if glyph.tag == "vert" or not fits_line(glyph.char):
        return plain, None
    _, _, shape, height = line_form(glyph, brush, natural)
    return draw(shape, height, 0, size, side), plain


TWINS = {"!": "！", "？": "?", **{str(n): chr(0xFF10 + n) for n in range(10)}, **{chr(0x41 + i): chr(0xFF21 + i) for i in range(26)},  # 全角と半角で同じ字形を使う
        "（": "(", "）": ")", "［": "[", "］": "]", "－": "-−‐", "―": "—─", "＝": "=",
        "～": "~〜", "…": "⋯", "：": ":", "．": ".", "，": ",", "’": "'", "”": "\"",
        "／": "/", "＋": "+", "％": "%", "＆": "&", "〇": "○", "￥": "¥"}
SOURCES = ["skeleton/a-type.txt", "skeleton/a-type-kana.txt", "skeleton/a-type-kanji.txt",
           "skeleton/a-type-batch1.txt", "skeleton/a-type-batch2.txt",
           "skeleton/a-type-batch3.txt", "skeleton/a-type-batch4.txt",
           "skeleton/a-type-batch5.txt", "skeleton/a-type-batch6.txt",
           "skeleton/a-type-batch7.txt", "skeleton/a-type-marks.txt"]


def build(src, dst, style="Regular"):
    brush, weight, _ = WEIGHTS[style]
    order, cmap, subs = [".notdef", "space"], {32: "space", 0x3000: "space"}, {"ss01": [], "vert": []}  # 略字に替えてから縦組み用に替える
    empty = TTGlyphPen(None).glyph()
    outlines, hadv = {".notdef": empty, "space": empty}, {".notdef": 500, "space": 300}
    glyphs = parse(src)
    fonts = [g for g in glyphs if g.tag != "part"]
    own = {g.char for g in fonts if g.tag == "vert"}  # 縦組み用の骨格を持つ字
    with ProcessPoolExecutor() as pool:
        shapes = list(pool.map(shape_glyph, [(g, brush) for g in fonts], chunksize=8))

    def add(name, form):
        if name in outlines:
            sys.exit(f"{name} が重複しています")
        outlines[name], hadv[name] = form
        order.append(name)

    for g, (form, vertical) in zip(fonts, shapes):
        base = f"uni{ord(g.char):04X}"
        name = f"{base}.{g.tag}" if g.tag else base
        add(name, form)
        if g.tag:
            if g.tag not in subs:
                sys.exit(f"{g.char}[{g.tag}]: 使える印は part / {' / '.join(subs)} です")
            subs[g.tag].append((base, name))
        else:
            cmap[ord(g.char)] = name
            for twin in TWINS.get(g.char, ""):
                cmap[ord(twin)] = name
        if vertical and (g.tag or g.char not in own):
            add(f"{name}.vert", vertical)
            subs["vert"].append((name, f"{name}.vert"))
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
    family = "GebaMoji"
    names = {"familyName": family, "styleName": style}
    if style != "Regular":  # 標準・太字以外は、古いソフト向けに別書体としても名乗る
        names = {"familyName": f"{family} {style}", "styleName": "Regular",
                 "typographicFamily": family, "typographicSubfamily": style}
    names |= {
        "fullName": f"{family} {style}",
        "psName": f"GebaMoji-{style}",
        "uniqueFontIdentifier": f"{VERSION};GEBA;GebaMoji-{style}",
        "version": f"Version {VERSION}",
        "copyright": COPYRIGHT,
        "licenseDescription": LICENSE,
        "licenseInfoURL": LICENSE_URL,
        "vendorURL": VENDOR_URL,
    }
    fb.setupNameTable(names)
    fb.setupOS2(sTypoAscender=ASCENT, sTypoDescender=DESCENT, usWinAscent=ASCENT,
                usWinDescent=-DESCENT, usWeightClass=weight)
    fb.setupPost()
    # 日時を固定し、同じ入力なら同じファイルになるようにする
    fb.updateHead(fontRevision=float(VERSION), created=3849984000, modified=3849984000)
    fb.font.recalcTimestamp = False
    features = "".join(
        f"feature {tag} {{ {' '.join(f'sub {a} by {b};' for a, b in pairs)} }} {tag};\n"
        for tag, pairs in subs.items() if pairs)
    if features:
        fb.addOpenTypeFeatures(
            "languagesystem DFLT dflt; languagesystem kana dflt; languagesystem hani dflt;\n" + features)
    fb.save(dst)
    fb.font.flavor = "woff2"
    fb.save(dst.removesuffix(".ttf") + ".woff2")
    refs = [i.name for g in glyphs for i in g.items if isinstance(i, Ref)]
    print(f"{dst}: {len(order) - 2} 字形、部品 {len(set(refs))} 種を {len(refs)} か所で使用")


if __name__ == "__main__":
    for name in sys.argv[1:] or WEIGHTS:
        if name not in WEIGHTS:
            sys.exit(f"太さは {' / '.join(WEIGHTS)} のどれかです: {name}")
        build(SOURCES, WEIGHTS[name][2], name)
