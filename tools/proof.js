// 校正画像を作る(ブラウザで描画)
//   proof/a-type.png  実物と試作の比較
//   proof/parts.png   部品から組み立てた字
//   proof/kanji.png   漢字の組み見本(見出しの言葉)
//   proof/weights.png 標準と極太(実物の見出しと比較)
//   proof/kana.png    かな一式と文章の組み見本
// 使い方: node tools/proof.js   (要 playwright)
const { chromium } = require('playwright');
const path = require('path');
const root = path.resolve(__dirname, '..');
const css = `
@font-face{font-family:G;src:url("file://${root}/fonts/GebaProtoA.ttf")}
@font-face{font-family:GH;src:url("file://${root}/fonts/GebaProtoA-Heavy.ttf")}
body{margin:0;padding:24px;background:#fff;font:15px sans-serif;width:1100px}
.row{display:flex;gap:28px;align-items:flex-start}
.ref{overflow:hidden;position:relative;flex:none}
.ref img{position:absolute}
.v{font-family:G;writing-mode:vertical-rl;line-height:1;white-space:pre;flex:none}
.h{font-family:G;font-size:92px;line-height:1.15;margin-top:24px}
small{color:#666}`;
// 手本: 画像の (x,y,w,h) を k 倍で表示
const ref = (id, W, x, y, w, h, k) =>
  `<div class=ref style="width:${w * k}px;height:${h * k}px"><img src="file://${root}/images/${id}.jpg" style="width:${W * k}px;left:${-x * k}px;top:${-y * k}px"></div>`;
const html = `<meta charset=utf-8><style>${css}</style>
<div class=row>
 <div><small>実物 …0901_p1</small>${ref('12050040000901_p1', 1966, 1370, 408, 150, 1175, .92)}</div>
 <div><small>試作</small><div class=v style="font-size:167px">勇気ある行動を！</div></div>
 <div><small>実物 …1044_p1</small>${ref('12050040001044_p1', 2000, 1735, 110, 200, 1220, .754)}</div>
 <div><small>試作</small><div class=v style="font-size:116px;line-height:1.02">暴力に反対し
 民主的ルールの確立を</div></div>
</div>
<div class=h>勇気ある行動を!<br>暴力に反対し民主的<br>ルールの確立を</div>`;
const uses = [
  ['力', '労勝助動働'], ['寸', '団討闘'], ['門', '闘開間問'], ['石', '砕破'],
  ['隹', '確権推'], ['亻', '働倒体'], ['刂', '利倒'], ['木', '体権'], ['口', '問結']];
const slogans = ['団結勝利', '権力打倒', '暴力反対', '斗争勝利'];
const parts = `<meta charset=utf-8><style>${css}
.v{font-size:150px;margin-right:26px}.u{display:flex;align-items:center;gap:20px;font-family:G;font-size:84px;line-height:1.1}
.u b{font:28px sans-serif;width:44px;color:#c00}</style>
<div class=row>${slogans.map(t => `<div class=v>${t}！</div>`).join('')}</div>
<div class=u style="margin-top:24px"><b>ss01</b>闘開間勝 → <span style="font-feature-settings:'ss01'">闘開間勝</span></div>
<div style="columns:2;margin-top:24px">${uses.map(([p, t]) => `<div class=u><b>${p}</b>${t}</div>`).join('')}</div>`;
const kana = `<meta charset=utf-8><style>${css}
.v{font-size:100px;margin-right:18px}.t{font:64px/1.25 G;margin-top:28px;letter-spacing:.06em}</style>
<div class=row style="flex-direction:row-reverse;justify-content:flex-end">${
  ['「暴力」に反対する', '団結して、闘おう。', 'トロツキストのデマ', 'バリケードから', 'ちょっと、どちらか？', '勝利の日まで！'].map(t => `<div class=v>${t}</div>`).reverse().join('')}</div>
<div class=t>あいうえおかきくけこさしすせそ<br>たちつてとなにぬねのはひふへほ<br>まみむめもやゆよらりるれろわをん<br>がぎぐげござじずぜぞだぢづでど<br>ばびぶべぼぱぴぷぺぽぁぃぅぇぉっゃゅょ</div>
<div class=t>アイウエオカキクケコサシスセソ<br>タチツテトナニヌネノハヒフヘホ<br>マミムメモヤユヨラリルレロワヲン<br>ガギグゲゴザジズゼゾダヂヅデド<br>バビブベボパピプペポヴァィゥェォッャュョー</div>`;
const heads = ['学生大会議案書', '白紙撤回', '不当弾圧', '署名集中', '実力闘争', '学費値上げ', '絶対阻止'];
const lines = ['政治処分を粉砕せよ！', '自治会臨時執行委員会', '五項目要求貫徹', '造反有理・革命必然', '全国学生総連合', '各戦線の隊列を強化', '新聞部室に侵入さる', '九月十日午後四時', '東京都内の全校で', '日本の農民と連帯', '講師・友達と話そう', '許すな！基地固定化', '沖縄・三里塚の農地を守れ', '警察の逮捕に抗議', '寮費増額反対', '学館を占拠・封鎖', '春夏秋冬 朝昼夜', '父母兄弟 男女', '仙台市の映画と音楽', '印刷・出版の仲間へ'];
const kanji = `<meta charset=utf-8><style>${css}
.v{font-size:116px;margin-right:14px}.t{font:96px/1.3 G;margin-top:20px}.t b{font:22px sans-serif;color:#c00;margin-right:16px}</style>
<div class=row style="flex-direction:row-reverse;justify-content:flex-end">${heads.map(t => `<div class=v>${t}</div>`).reverse().join('')}</div>
<div class=t>${lines.join('<br>')}</div>
<div class=t><b>ss01</b>学大戦 → <span style="font-feature-settings:'ss01'">学大戦</span></div>`;
const weights = `<meta charset=utf-8><style>${css}
.t{font-size:118px;line-height:1.25;white-space:nowrap}.r{font-family:G}.b{font-family:GH}</style>
<div class=row><div><small>実物 …0615_p1</small>${ref('12050040000615_p1', 2000, 155, 109, 715, 202, .66)}</div>
<div><small>実物 …1061_p1</small>${ref('12050040001061_p1', 2000, 230, 153, 545, 205, .66)}</div></div>
<small>極太</small><div class="t b">不当弾圧 学費値上</div><small>標準</small><div class="t r">不当弾圧 学費値上</div>
<div class=row style="margin-top:24px"><div><small>実物 …0480_p1</small>${ref('12050040000480_p1', 2000, 1744, 450, 145, 770, .8)}</div>
${[['標準', 'G'], ['極太', 'GH']].map(([n, f]) => `<div><small>${n}</small><div class=v style="font-size:128px;font-family:${f}">定期学大</div></div><div><small>${n}</small><div class=v style="font-size:128px;font-family:${f}">闘争勝利！</div></div>`).join('')}</div>`;
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 1148, height: 800 }, deviceScaleFactor: 2 });
  const fs = require('fs'), tmp = path.join(require('os').tmpdir(), `geba-proof-${process.pid}.html`);
  for (const [name, page] of [['a-type', html], ['parts', parts], ['kana', kana], ['kanji', kanji], ['weights', weights]]) {
    fs.writeFileSync(tmp, page);
    await p.goto('file://' + tmp);
    await p.evaluate(() => document.fonts.ready);
    if (!await p.evaluate(() => [...document.fonts].every(f => f.status !== 'error') && [...document.fonts].some(f => f.status === 'loaded')))
      throw new Error('フォントを読み込めません');
    await p.screenshot({ path: path.join(root, `proof/${name}.png`), fullPage: true });
  }
  await b.close(); fs.unlinkSync(tmp);
})();
