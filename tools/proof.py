"""見本の画像 proof/*.png を作る(実物との比較画像は tools/compare.py)。

  proof/a-type.png  実物と試作の比較
  proof/parts.png   部品から組み立てた字
  proof/kana.png    かな一式と文章の組み見本
  proof/kanji.png   漢字の組み見本(見出しの言葉)
  proof/kanji-joyo.png 常用漢字の追加分
  proof/weights.png 標準と極太(実物の見出しと比較)

使い方: python3 tools/proof.py [ラベル用の日本語フォント]
Pillow(raqm つき)が必要。ブラウザは使わない。
"""
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
REGULAR = ROOT / "fonts/GebaProtoA.ttf"
HEAVY = ROOT / "fonts/GebaProtoA-Heavy.ttf"
LABEL = sys.argv[1] if len(sys.argv) > 1 else "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"


def font(path, size):
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.RAQM)


def vertical(text, path=REGULAR, size=230, features=None):
    im = Image.new("L", (size * 2, int(size * 1.2 * len(text)) + 200), 255)
    ImageDraw.Draw(im).text((size // 2, 60), text, 0, font(path, size), direction="ttb", features=features)
    x0, y0, x1, y1 = ImageOps.invert(im).getbbox()
    return im.crop((x0 - 8, y0 - 8, x1 + 8, y1 + 8)).convert("RGB")


def horizontal(text, path=REGULAR, size=180, features=None):
    f = font(path, size)
    im = Image.new("RGB", (int(f.getlength(text, features=features)) + 40, int(size * 1.2)), "white")
    ImageDraw.Draw(im).text((10, int(size * .02)), text, "black", f, features=features)
    return im


def original(name, x, y, w, h, scale):
    im = Image.open(ROOT / f"images/{name}.jpg").convert("RGB").crop((x, y, x + w, y + h))
    return im.resize((int(w * scale), int(h * scale)), Image.LANCZOS)


def label(text):
    im = Image.new("RGB", (360, 40), "white")
    ImageDraw.Draw(im).text((0, 4), text, "#666", ImageFont.truetype(LABEL, 28))
    return im


def stack(images, gap, down):
    """画像を縦(down)または横に並べる。"""
    along = [im.height if down else im.width for im in images]
    across = max(im.width if down else im.height for im in images)
    total = sum(along) + gap * (len(images) - 1)
    out = Image.new("RGB", (across, total) if down else (total, across), "white")
    at = 0
    for im, step in zip(images, along):
        out.paste(im, (0, at) if down else (at, 0))
        at += step + gap
    return out


def row(*images, gap=40):
    return stack(images, gap, False)


def col(*images, gap=16):
    return stack(images, gap, True)


def save(name, im):
    ImageOps.expand(im, 40, "white").save(ROOT / f"proof/{name}.png", optimize=True)
    print(f"proof/{name}.png")


PARTS = [("力", "労勝助動働"), ("寸", "団討闘"), ("門", "闘開間問"), ("石", "砕破"), ("隹", "確権推"),
         ("亻", "働倒体"), ("刂", "利倒"), ("木", "体権"), ("口", "問結")]
KANA_LINES = ["「暴力」に反対する", "団結して、闘おう。", "トロツキストのデマ", "バリケードから",
              "ちょっと、どちらか？", "勝利の日まで！"]
KANA = ["あいうえおかきくけこさしすせそ", "たちつてとなにぬねのはひふへほ", "まみむめもやゆよらりるれろわをん",
        "がぎぐげござじずぜぞだぢづでど", "ばびぶべぼぱぴぷぺぽぁぃぅぇぉっゃゅょ",
        "アイウエオカキクケコサシスセソ", "タチツテトナニヌネノハヒフヘホ", "マミムメモヤユヨラリルレロワヲン",
        "ガギグゲゴザジズゼゾダヂヅデド", "バビブベボパピプペポヴァィゥェォッャュョー"]
LEAFLET = ["反撃の鉄槌 砦の構築", "機動隊の導入・常駐", "中核派の旗 尖兵", "秘密折衝の陰謀",
           "国会包囲 質問に応答", "変革の野望 情勢の局面", "早期審議 無期限", "佐藤訪米を実力阻止",
           "蹂躙か解放か 隷属か", "段階的な挑発", "内容の即時保障", "皆さんの挨拶",
           "暴露・妄動・廃棄・返還", "完全な乱れ 例外の関係", "採決以前 実験室の管理", "府県の中央 末端",
           "幻の影 片手 断乎", "昨日の相場 乗車", "責任の結果 奪い返す", "迫る要請 申し入れ",
           "記者の役割 班と班", "寂しい底 静かな井", "改革を招く 資格の追加", "志を屈せず 服と備品",
           "非番の我ら 相互の事故", "迷える仔羊 羽と面", "烈火の症状", "園の態度 二枚舌",
           "吸血 言及 浅い島", "置き鍋 簒奪 揺れる", "弾劾 圣斗委 一斉"]  # 手本のビラから足した字
SCHOOL = ["春の遠足 秋の祭典", "学校の図書室で勉強", "理科の実験と観察", "郵便局と銀行の窓口", "健康な胃腸と肺",
          "北海道の湖と森林", "茨城 栃木 群馬 埼玉", "新潟 富山 石川 福井", "山梨 長野 岐阜 静岡", "滋賀 京都 大阪 兵庫",
          "奈良 和歌山 鳥取", "広島 香川 愛媛 徳島", "佐賀 熊本 鹿児島 沖縄", "父母と姉妹 夫妻", "犬 牛 馬 魚 虫 鳥",
          "歴史の授業 算数の問題", "音楽の時間 笛と歌", "夢と希望 努力の成果", "飛行機 船 列車の旅", "雨雲 台風 暴風 氷雪"]  # 教育漢字の追加分
JOYO = ["不当な拘束を許すな", "粗暴な排除に抗議", "当局の怠慢を糾弾", "強硬な姿勢に抵抗", "賄賂を受け取る",
        "秘密を暴露 偽りの合意", "闇の取引", "機関紙を頒布", "団結を維持し闘おう", "洪水 江戸 浜辺"]  # 常用漢字の追加分
HEADS = ["学生大会議案書", "白紙撤回", "不当弾圧", "署名集中", "実力闘争", "学費値上げ", "絶対阻止"]
LINES = ["政治処分を粉砕せよ！", "自治会臨時執行委員会", "五項目要求貫徹", "造反有理・革命必然", "全国学生総連合",
         "各戦線の隊列を強化", "新聞部室に侵入さる", "九月十日午後四時", "東京都内の全校で", "日本の農民と連帯",
         "講師・友達と話そう", "許すな！基地固定化", "沖縄・三里塚の農地を守れ", "警察の逮捕に抗議", "寮費増額反対",
         "学館を占拠・封鎖", "選挙綱領 緊急声明", "理科研究棟を克ち取れ", "宮城県学生同盟の策動",
         "崩壊の危機 満身の怒り", "地の塩 立候補 大衆団交", "更なる創出 再編の根源", "体制の残留・解除に成功", "10・21国際反戦デー", "1234567890 各々", "春夏秋冬 朝昼夜", "父母兄弟 男女", "仙台市の映画と音楽", "印刷・出版の仲間へ"]


def main():
    save("a-type", col(
        row(col(label("実物 …0901_p1"), original("12050040000901_p1", 1370, 408, 150, 1175, 1.8)),
            col(label("試作"), vertical("勇気ある行動を！", size=330)),
            col(label("実物 …1044_p1"), original("12050040001044_p1", 1735, 110, 200, 1220, 1.5)),
            col(label("試作"), row(vertical("民主的ルールの確立を", size=225), vertical("暴力に反対し", size=225)))),
        horizontal("勇気ある行動を!"), horizontal("暴力に反対し民主的"), horizontal("ルールの確立を")))
    save("parts", col(
        row(*[vertical(t + "！", size=290) for t in ("団結勝利", "権力打倒", "暴力反対", "斗争勝利")]),
        row(label("略字(ss01)"), horizontal("闘開間勝"), horizontal("闘開間勝", features=["ss01"])),
        *[row(label(f"部品 {part}"), horizontal(uses, size=160)) for part, uses in PARTS]))
    save("kana", col(
        row(*[vertical(t, size=195) for t in reversed(KANA_LINES)], gap=36),
        *[horizontal(t, size=130) for t in KANA]))
    save("kanji", col(
        row(*[vertical(t) for t in HEADS]), *[horizontal(t) for t in LINES],
        row(label("略字(ss01)"), horizontal("学大戦"), horizontal("学大戦", features=["ss01"]))))
    save("kanji-leaflets", col(*[row(*[horizontal(t, size=130) for t in LEAFLET[i:i + 2]]) for i in range(0, len(LEAFLET), 2)]))
    added = "".join(re.findall(r"^(\S) h=", (ROOT / "skeleton/a-type-batch3.txt").read_text(encoding="utf-8"), re.M))
    save("kanji-school", col(
        *[row(*[horizontal(t, size=130) for t in SCHOOL[i:i + 2]]) for i in range(0, len(SCHOOL), 2)],
        *[horizontal(added[i:i + 20], size=100) for i in range(0, len(added), 20)]))
    added = "".join(c for f in ("batch5", "batch6", "batch7")
                    for c in re.findall(r"^(\S) h=", (ROOT / f"skeleton/a-type-{f}.txt").read_text(encoding="utf-8"), re.M)
                    if "一" <= c <= "鿿")
    save("kanji-joyo", col(
        *[row(*[horizontal(t, size=130) for t in JOYO[i:i + 2]]) for i in range(0, len(JOYO), 2)],
        *[horizontal(added[i:i + 20], size=100) for i in range(0, len(added), 20)],
        label("極太"), *[horizontal(added[i:i + 20], HEAVY, 100) for i in range(0, len(added), 20)]))
    save("weights", col(
        row(col(label("実物 …0615_p1"), original("12050040000615_p1", 155, 109, 715, 202, 1.3)),
            col(label("実物 …1061_p1"), original("12050040001061_p1", 230, 153, 545, 205, 1.3))),
        label("極太"), horizontal("不当弾圧 学費値上", HEAVY, 240),
        label("標準"), horizontal("不当弾圧 学費値上", REGULAR, 240),
        row(col(label("実物 …0480_p1"), original("12050040000480_p1", 1744, 450, 145, 770, 1.6)),
            *[col(label(name), vertical(t, f, 250))
              for name, f in (("標準", REGULAR), ("極太", HEAVY)) for t in ("定期学大", "闘争勝利！")], gap=70)))


if __name__ == "__main__":
    main()
