"""展示サイト(index.html)で使うデータを作る。

  site/glyphs.js  収録字の一覧と、各字の骨格(フォント座標の細い線)
  site/bira-*.jpg 実物のビラの切り抜き

使い方: python3 tools/site.py   (フォントを作り直した後に実行する)
"""
import json
import re
from dataclasses import replace
from pathlib import Path

from PIL import Image
from shapely.geometry.polygon import orient

import build as B

ROOT = Path(__file__).resolve().parent.parent
# 名前: (画像, x, y, 幅, 高さ)
CROPS = {
    "koudou": ("12050040000901_p1", 1370, 408, 150, 1175),
    "danatsu": ("12050040000615_p1", 155, 109, 715, 202),
    "gakuhi": ("12050040001061_p1", 230, 153, 545, 205),
    "shomei": ("12050040000615_p1", 640, 292, 856, 206),
}


def path(shape, x0, height, side):
    """細くした字形を、フォント座標(上が0)の SVG パスにする。"""
    out = []
    for poly in getattr(shape, "geoms", [shape]):
        for ring in (orient(poly).exterior, *orient(poly).interiors):
            pts = [(round((x - x0) * B.SCALE + side), round(B.ASCENT - 380 + (y - height / 2) * B.SCALE))
                   for x, y in ring.simplify(0.3).coords[:-1]]
            out.append("M" + "L".join(f"{x} {y}" for x, y in pts) + "Z")
    return "".join(out)


def main():
    brush = B.WEIGHTS["Regular"][0]
    rows, alt = [], ""
    # 実物と照合した字には、骨格の見出しに ref= が付いている
    text = "".join((ROOT / f).read_text(encoding="utf-8") for f in B.SOURCES)
    matched = set(re.findall(r"^(\S) h=.*\bref=", text, re.M))
    for g in B.parse([ROOT / s for s in B.SOURCES]):
        if g.tag == "ss01":
            alt += g.char
        if g.tag:
            continue
        pen, shape, height = brush, B.outline(g, brush), g.height
        if B.fits_line(g.char):  # 一覧は横組み用の字形で出す
            g, pen, shape, height = B.line_form(g, brush, shape)
        line = replace(pen, width=3, min_width=3, min_gap=0)
        rows.append([g.char, int(g.char in matched),
                     path(B.outline(g, line), 0 if g.adv else shape.bounds[0], height, brush.side)])
    # 記号、ひらがな、カタカナ、漢字の順
    rows.sort(key=lambda r: ("ぁ" <= r[0] <= "ヺ") + 2 * ("一" <= r[0] <= "鿿"))
    (ROOT / "site/glyphs.js").write_text(
        f"const ALT={json.dumps(alt, ensure_ascii=False)};\nconst GLYPHS={json.dumps(rows, ensure_ascii=False, separators=(',', ':'))};\n",
        encoding="utf-8")
    for name, (image, x, y, w, h) in CROPS.items():
        Image.open(ROOT / f"images/{image}.jpg").convert("RGB").crop((x, y, x + w, y + h)).save(
            ROOT / f"site/bira-{name}.jpg", quality=86)
    print(f"site/glyphs.js: {len(rows)} 字、うち実物と照合 {sum(r[1] for r in rows)} 字")


if __name__ == "__main__":
    main()
