# gebamoji-font

1970年代の学生運動のビラに見られる「ゲバ文字」を、デジタルフォントで再現するプロジェクトです。

## 方式

実物の輪郭はトレースしません。**骨格(線の中心)** を人が書き、**筆の規則** で太らせて字形を生成します。

- `skeleton/a-type.txt` 骨格データ(A型 = 極太・角型)。書式はファイルの先頭を参照
- `tools/build.py` 筆の規則とTTFの生成
- `tools/proof.js` 実物と並べた校正画像の生成
- `fonts/GebaProtoA.ttf` 試作フォント(22字と縦組み用の「ー」)
- `images/` 手本のビラ

![実物と試作の比較](proof/a-type.png)

## 筆の規則(A型)

| 規則 | 実物での観察 | `build.py` の値 |
|---|---|---|
| 線幅 | ほぼ一定。端は直角に切れる | `WIDTH` |
| 混んだ所の細り | 平行線の間にわずかな隙間を残す | `MIN_WIDTH` `MIN_GAP` |
| 右上がり | 横画だけが上がり、縦画は垂直 | `RISE` |
| ゆらぎ | 線がわずかに曲がる | `WOBBLE` `FLARE` |
| 縦の送り | 字ごとに高さが違い、上下がほぼ接する | 骨格の `h=` と `VGAP` |

## 使い方

```bash
pip install fonttools shapely
python3 tools/build.py
node tools/proof.js   # 校正画像。Playwright が必要
```

縦組みでは全角の「！」を使ってください(半角はソフトによって横倒しになります)。

## 出典

手本の画像: 東北大学史料館「長い1960年代」デジタルアーカイブ(CC BY)。詳細は `CREDITS.txt` を参照。
