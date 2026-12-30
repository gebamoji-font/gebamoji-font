#!/usr/bin/env python3
"""フォントの品質を、同じ物差しで数える。

使い方: python3 tools/check.py [フォント ...]   省略すると fonts/ の標準と極太
        2つ目以降に前の版を渡すと、直す前後を並べて比べられる
必要:   pip install fonttools pillow scipy shapely

- 高さ: 横組みの漢字の高さ。ばらつき = 標準偏差 / 平均。実物の見出しは約2.4%
- 太さ: 字ごとの線の太さ(中央値)。最も太い字と細い字の比。実物は同じ見出しの中で約1.2倍
- かなの太さ: かなの中央値と2割以上違う字。まぎれこんだ細い字や太い字を見つける
- 小さな白: 線に囲まれた白のうち、いちばん小さいものが 3% em 四方より狭い字。小さく使うとつぶれる
- 消えた白: 骨格では囲まれているのに、太らせると埋まってなくなる白がある字(今の骨格から作った形で数える)
- 枠: 上下が em の枠(ASCENT / DESCENT)からはみ出した字
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

import build as B

ROOT = Path(__file__).resolve().parent.parent
EM = 600                  # 測るときの大きさ(ピクセル)
FLAT = "一二三四口日回工土山田八"  # もともと低い字。高さのばらつきには数えない
TINY = (EM * 0.03) ** 2
ROOM = 40                 # 骨格で囲まれた所が、これより狭ければ数えない(骨格の単位の面積)


def bitmap(font, char):
    im = Image.new("L", (EM * 2, EM * 2), 0)
    ImageDraw.Draw(im).text((EM // 2, EM // 2), char, 255, font)
    ink = np.array(im) > 127
    ys, xs = np.where(ink)
    return np.pad(ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1], 2)


def stroke_width(ink):
    dist = ndimage.distance_transform_edt(ink)
    ridge = (dist == ndimage.maximum_filter(dist, 5)) & (dist > 1.5)
    return 2 * float(np.median(dist[ridge]))


def smallest_white(ink):
    label, _ = ndimage.label(~ink)
    sizes = np.bincount(label.ravel())
    sizes[0] = sizes[label[0, 0]] = 0
    return min((int(s) for s in sizes if s), default=None)


def lost_white(job):
    """骨格では囲まれているのに、輪郭には残っていない白の数。"""
    glyph, brush = job
    glyph, brush, shape, _ = B.line_form(glyph, brush, B.outline(glyph, brush))
    paths = [LineString([p for run, _ in B.split(B.widen(s, brush.wide)) for p in run]) for s in glyph.strokes]
    rooms = [f for f in polygonize(unary_union(paths)) if f.area > ROOM]
    holes = [Polygon(r) for p in getattr(shape, "geoms", [shape]) for r in p.interiors]
    return glyph.char, sum(not any(f.buffer(-1).intersects(h) for h in holes) for f in rooms)


def check_skeletons():
    glyphs = [g for g in B.parse([ROOT / s for s in B.SOURCES]) if not g.tag and B.is_kanji(g.char)]
    failed = 0
    with ProcessPoolExecutor() as pool:
        for style, (brush, _, _) in B.WEIGHTS.items():
            lost = [c for c, n in pool.map(lost_white, [(g, brush) for g in glyphs], chunksize=8) if n]
            print(f"骨格 {style}: 消えた白 {len(lost)} 字: {''.join(lost)}")
            failed += len(lost)
    return failed


def check(path):
    font, table = ImageFont.truetype(str(path), EM), TTFont(path)
    cmap, glyf, hhea = table.getBestCmap(), table["glyf"], table["hhea"]
    kanji = [chr(c) for c in sorted(cmap) if "一" <= chr(c) <= "鿿"]
    kana = [chr(c) for c in sorted(cmap) if "ぁ" <= chr(c) <= "ヺ"]
    ink = {c: bitmap(font, c) for c in kanji + kana}
    high = np.array([ink[c].shape[0] - 4 for c in kanji if c not in FLAT]) / EM
    width = {c: stroke_width(ink[c]) / EM for c in kanji}
    tiny = [c for c in kanji if (smallest_white(ink[c]) or TINY) < TINY]
    order = sorted(kanji, key=width.get)
    pens = {c: stroke_width(ink[c]) / EM for c in kana}
    usual = np.median(list(pens.values()))
    odd = [c for c in kana if not 0.8 < pens[c] / usual < 1.2]
    out = [chr(c) for c, n in cmap.items() if glyf[n].numberOfContours
           and (glyf[n].yMax > hhea.ascent or glyf[n].yMin < hhea.descent)]
    print(f"{Path(path).name}: 漢字 {len(kanji)} 字")
    print(f"  高さ      ばらつき {high.std() / high.mean():.1%}、中央値 {np.median(high):.3f} em")
    print(f"  太さ      最大 / 最小 {width[order[-1]] / width[order[0]]:.2f} 倍、細い字: {''.join(order[:12])}")
    print(f"  かなの太さ 中央値から2割以上外れた字: {len(odd)} 字 {''.join(odd)}")
    print(f"  小さな白  {len(tiny)} 字: {''.join(tiny)}")
    print(f"  枠の外    {len(out)} 字: {''.join(out)}")
    return len(odd) + len(tiny) + len(out)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--strict"]
    strict = "--strict" in sys.argv[1:]
    failed = 0
    for name in args or [ROOT / "fonts/GebaMoji.ttf", ROOT / "fonts/GebaMoji-Heavy.ttf"]:
        failed += check(name)
    if not args:
        failed += check_skeletons()
    if strict and failed:
        sys.exit(1)
