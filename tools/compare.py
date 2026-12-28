#!/usr/bin/env python3
"""字形台帳 skeleton/refs.tsv の実物と、試作フォントを字ごとに並べる。

使い方: python3 tools/compare.py [フォント ...]
        -> proof/compare.png, proof/compare-kana.png(1字ずつ), proof/lines.png(横書きの見出し)
必要:   pip install pillow(略字の表示には libraqm も)
灰色 = 実物、赤 = 試作(骨格どおりの縦組み用の字形)。備考が「略字」の実物は、試作の略字(ss01)と並べる。
フォントを複数渡すと、最後のものを赤、それより前を青で表示する。
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
CELL_W, CELL_H, PAD, COLS = 190, 230, 14, 12
# 横書きの見出し: (言葉, 画像, x, y, 幅, 高さ)
LINES = [
    ("不当弾圧", "12050040000615_p1", 155, 109, 715, 202),
    ("新聞部室", "12050040000195_p1", 235, 261, 958, 354),
    ("造反有理・革命必然", "12050040001004_p1", 210, 151, 1442, 214),
]


def fit(im):
    """縦横比を保って枠に収める。"""
    k = min(CELL_W / im.width, CELL_H / im.height)
    return im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)


def render(font, char, abbr):
    im = Image.new("L", (900, 900), 255)
    ImageDraw.Draw(im).text((100, 50), char, 0, font, features=["ss01", "vert"] if abbr else ["vert"])
    return fit(im.crop(ImageOps.invert(im).getbbox()))


def main():
    fonts = [ImageFont.truetype(p, 600) for p in sys.argv[1:] or [str(ROOT / "fonts/GebaProtoA.ttf")]]
    books, seen = {"compare": {}, "compare-kana": {}}, {}
    for line in open(ROOT / "skeleton/refs.tsv", encoding="utf-8"):
        if line.startswith("#"):
            continue
        char, image, *box = line.rstrip("\n").split("\t")
        x, y, w, h = map(int, box[:4])
        im = seen.setdefault(image, Image.open(ROOT / f"images/{image}.jpg").convert("L"))
        crop = ImageOps.autocontrast(im.crop((x - 4, y - 4, x + w + 4, y + h + 4)), cutoff=1)
        cells = books["compare" if "一" <= char <= "鿿" else "compare-kana"]
        cells.setdefault((char, box[4].startswith("略字")), []).append(fit(crop).convert("RGB"))
    for name, cells in books.items():
        write(name, cells, fonts)
    write_lines(fonts)


def write(name, cells, fonts):
    groups = []
    for (char, abbr), refs in cells.items():
        for f in fonts:
            g = render(f, char, abbr)
            refs.append(ImageOps.colorize(g, "#b00000" if f is fonts[-1] else "#3060b0", "white"))
        groups.append(refs)
    rows, cur = [], []
    for g in groups:
        if len(cur) + len(g) > COLS:
            rows.append(cur)
            cur = []
        cur += g
    rows.append(cur)
    sheet = Image.new("RGB", (COLS * (CELL_W + PAD), len(rows) * (CELL_H + PAD)), "white")
    for r, row in enumerate(rows):
        for c, im in enumerate(row):
            sheet.paste(im, (c * (CELL_W + PAD), r * (CELL_H + PAD)))
    sheet.save(ROOT / f"proof/{name}.png")
    print(f"proof/{name}.png: {len(cells)} 字形、実物 {sum(map(len, cells.values())) - len(cells) * len(fonts)} 点")


def write_lines(fonts):
    """横書きの見出しを、実物、フォントの順に縦に並べる。高さのそろい方と右上がりを見る。"""
    rows = []
    for text, image, x, y, w, h in LINES:
        rows.append(Image.open(ROOT / f"images/{image}.jpg").convert("RGB").crop((x, y, x + w, y + h)))
        for f in fonts:
            im = Image.new("L", (round(f.getlength(text)) + 40, 800), 255)
            ImageDraw.Draw(im).text((20, 60), text, 0, f)
            box = ImageOps.invert(im).getbbox()
            rows.append(ImageOps.colorize(im.crop((0, box[1] - 15, im.width, box[3] + 15)),
                                          "#b00000" if f is fonts[-1] else "#3060b0", "white"))
    rows = [im.resize((round(im.width * 170 / im.height), 170), Image.LANCZOS) for im in rows]
    sheet = Image.new("RGB", (max(im.width for im in rows), len(rows) * 184), "white")
    for i, im in enumerate(rows):
        sheet.paste(im, (0, i * 184))
    sheet.save(ROOT / "proof/lines.png")
    print(f"proof/lines.png: {len(LINES)} 行")


if __name__ == "__main__":
    main()
