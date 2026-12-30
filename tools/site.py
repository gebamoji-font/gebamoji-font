"""展示サイト(index.html)で使うデータを作る。

  site/glyphs.js  収録字の一覧と、各字の骨格(フォント座標の細い線)
  site/bira-*.jpg 実物のビラの切り抜き
  site/real/*.jpg 1字ずつの実物(skeleton/refs.tsv から。ファイル名は文字コード)

使い方: python3 tools/site.py   (フォントを作り直した後に実行する)
"""
import json
import re
import sys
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


def real(chars):
    """台帳の実物を1字ずつ切り抜く。実物が複数ある字は、いちばん大きく写ったものを使う。"""
    best = {}
    for line in open(ROOT / "skeleton/refs.tsv", encoding="utf-8"):
        if line.startswith("#"):
            continue
        char, image, *box = line.rstrip("\n").split("\t")
        x, y, w, h = map(int, box[:4])
        if char in chars and not box[4].startswith("略字") and w * h > best.get(char, (0,))[0]:
            m = min(6, round(max(w, h) * .03))  # 余白。広いと隣の字が写り込む
            best[char] = (w * h, image, (x - m, y - m, x + w + m, y + h + m))
    out = ROOT / "site/real"
    out.mkdir(exist_ok=True)
    for old in out.glob("*.jpg"):
        old.unlink()
    for char, (_, image, box) in best.items():
        im = Image.open(ROOT / f"images/{image}.jpg").convert("RGB")
        im = im.crop((max(box[0], 0), max(box[1], 0), min(box[2], im.width), min(box[3], im.height)))
        im.thumbnail((480, 480))
        im.save(out / f"{ord(char):x}.jpg", quality=82)
    return "".join(sorted(best))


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
    glyphs_only = "--glyphs-only" in sys.argv[1:] or not (ROOT / "images").is_dir()
    gjs = ROOT / "site/glyphs.js"
    if glyphs_only:
        m = re.search(r"^const REAL=(.*);$", gjs.read_text(encoding="utf-8"), re.M)
        if not m:
            sys.exit("既存の site/glyphs.js から REAL を読み取れませんでした")
        real_js = m.group(1)
    else:
        real_js = json.dumps(real({r[0] for r in rows}), ensure_ascii=False)
    gjs.write_text(
        f"const ALT={json.dumps(alt, ensure_ascii=False)};\nconst REAL={real_js};\nconst GLYPHS={json.dumps(rows, ensure_ascii=False, separators=(',', ':'))};\n",
        encoding="utf-8")
    if not glyphs_only:
        for name, (image, x, y, w, h) in CROPS.items():
            Image.open(ROOT / f"images/{image}.jpg").convert("RGB").crop((x, y, x + w, y + h)).save(
                ROOT / f"site/bira-{name}.jpg", quality=86)
    mode = " (glyphs.js のみ更新)" if glyphs_only else ""
    print(f"site/glyphs.js: {len(rows)} 字、うち実物と照合 {sum(r[1] for r in rows)} 字{mode}")


if __name__ == "__main__":
    main()
