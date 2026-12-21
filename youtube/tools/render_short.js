// ショート（縦 1080x1920）の画面（見出し・テロップ・犬・カード・録画の枠）を書き出す。
// build_short.py が呼ぶ。使い方: node render_short.js states.json 出力フォルダ 犬の画像フォルダ
// states.json: {title, states:[{id, caption, dog, note, panels:[{x,y,w,h,chip,ph}], card}]}
// panels の場所は透明に抜く（そこに録画を下から重ねる）。ph=true は録画がまだ無いときの仮の枠。
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const [, , statesFile, outDir, dogDir] = process.argv;
const cfg = JSON.parse(fs.readFileSync(statesFile, 'utf8'));
const dogs = {};
for (const f of fs.readdirSync(dogDir)) {
  if (/\.(webp|png)$/.test(f)) {
    const b = fs.readFileSync(path.join(dogDir, f)).toString('base64');
    dogs[f.replace(/\.\w+$/, '')] = `data:image/${f.endsWith('png') ? 'png' : 'webp'};base64,${b}`;
  }
}
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const rich = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, '<em>$1</em>').replace(/\n/g, '<br>');

const html = `<!doctype html><html lang="ja"><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Zen+Maru+Gothic:wght@500;700;900&display=swap" rel="stylesheet">
<style>
html,body{margin:0;background:transparent}
#f{position:relative;width:1080px;height:1920px;overflow:hidden;font-family:'Zen Maru Gothic','Noto Color Emoji',sans-serif;font-weight:700;color:#1F2A44}
#bg{position:absolute;left:0;top:0}
#title{position:absolute;left:60px;top:150px;width:700px;height:200px;display:flex;align-items:center}
#title span{font-size:72px;font-weight:900;line-height:1.18;letter-spacing:.02em}
#title em,.card em{font-style:normal;color:#FF6B4A}
#dog{position:absolute;right:40px;top:130px;width:240px;filter:drop-shadow(0 6px 10px rgba(0,0,0,.18))}
.chip{position:absolute;background:#1F2A44;color:#fff;font-size:40px;padding:10px 30px;border-radius:40px;box-shadow:0 4px 12px rgba(0,0,0,.2)}
.chip.b{background:#FF6B4A}
.ph{position:absolute;box-sizing:border-box;border:6px dashed #b9ad9c;border-radius:28px;background:#E9DCC8;
  display:flex;align-items:center;justify-content:center;text-align:center;font-size:44px;color:#8a7f70;line-height:1.4}
#cap{position:absolute;left:50px;top:1375px;width:980px;height:180px;display:flex;align-items:center;justify-content:center}
#cap span{background:#fff;border-radius:26px;padding:18px 34px;font-size:56px;line-height:1.3;text-align:center;
  text-wrap:balance;word-break:auto-phrase;box-shadow:0 6px 0 rgba(31,42,68,.12)}
#cap span:empty{display:none}
#note{position:absolute;left:0;width:1080px;top:1328px;text-align:center;font-size:30px;color:#5B6478}
.card{position:absolute;left:60px;top:380px;width:960px;height:960px;box-sizing:border-box;border-radius:28px;background:#fff;
  box-shadow:0 8px 0 rgba(31,42,68,.10);display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:60px}
.card .label{font-size:42px;color:#fff;background:#1F2A44;border-radius:40px;padding:10px 34px;margin-bottom:50px}
.card .big{font-size:96px;font-weight:900;line-height:1.3;word-break:auto-phrase}
.card .sub{font-size:46px;color:#5B6478;margin-top:46px;line-height:1.4}
.card .items{width:100%;margin-top:10px}
.card .it{font-size:58px;background:#FFF4EC;border:4px solid #FFD2C2;border-radius:24px;padding:26px 20px;margin:22px 0}
</style></head><body><div id="f"><svg id="bg" width="1080" height="1920"></svg>
<div id="title"><span></span></div><img id="dog"><div id="layer"></div>
<div id="note"></div><div id="cap"><span></span></div></div></body></html>`;

function rr(x, y, w, h, r) {
  return `M${x + r},${y}H${x + w - r}A${r},${r} 0 0 1 ${x + w},${y + r}V${y + h - r}A${r},${r} 0 0 1 ${x + w - r},${y + h}` +
    `H${x + r}A${r},${r} 0 0 1 ${x},${y + h - r}V${y + r}A${r},${r} 0 0 1 ${x + r},${y}Z`;
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1080, height: 1920 } });
  await page.setContent(html, { waitUntil: 'networkidle' });
  await page.evaluate(() => document.fonts.ready);
  fs.mkdirSync(outDir, { recursive: true });
  for (const s of cfg.states) {
    const panels = s.panels || [];
    // 背景（クリーム色）。録画の場所だけ角丸で抜く
    const d = 'M0,0H1080V1920H0Z' + panels.filter((p) => !p.ph).map((p) => rr(p.x, p.y, p.w, p.h, 28)).join('');
    let layer = '';
    for (const p of panels) {
      if (p.ph) layer += `<div class="ph" style="left:${p.x}px;top:${p.y}px;width:${p.w}px;height:${p.h}px">${rich(p.ph)}</div>`;
      else layer += `<div style="position:absolute;left:${p.x}px;top:${p.y}px;width:${p.w}px;height:${p.h}px;border-radius:28px;box-shadow:inset 0 0 0 4px rgba(31,42,68,.12)"></div>`;
      const pos = p.chipr ? `right:${1080 - p.x - p.w + 22}px` : `left:${p.x + 22}px`;
      if (p.chip) layer += `<div class="chip ${p.chipb ? 'b' : ''}" style="${pos};top:${p.y + 20}px">${esc(p.chip)}</div>`;
    }
    if (s.card) {
      const c = s.card;
      layer += `<div class="card">${c.label ? `<div class="label">${rich(c.label)}</div>` : ''}
        ${c.big ? `<div class="big">${rich(c.big)}</div>` : ''}
        ${c.items ? `<div class="items">${c.items.map((i) => `<div class="it">${rich(i)}</div>`).join('')}</div>` : ''}
        ${c.sub ? `<div class="sub">${rich(c.sub)}</div>` : ''}</div>`;
    }
    await page.evaluate(({ s, d, layer, title, dogSrc }) => {
      document.querySelector('#bg').innerHTML = `<path d="${d}" fill="#F3E6D3" fill-rule="evenodd"/>`;
      document.querySelector('#title span').innerHTML = title;
      document.querySelector('#layer').innerHTML = layer;
      document.querySelector('#note').textContent = s.note || '';
      const cap = document.querySelector('#cap span');
      cap.textContent = s.caption || '';
      cap.style.fontSize = '56px';
      if (cap.getBoundingClientRect().height > 175) cap.style.fontSize = '48px';
      document.querySelector('#dog').src = dogSrc;
    }, { s, d, layer, title: rich(cfg.title), dogSrc: dogs[s.dog || 'normal'] });
    await page.waitForFunction(() => document.querySelector('#dog').complete);
    await page.locator('#f').screenshot({ path: path.join(outDir, s.id + '.png'), omitBackground: true });
  }
  await browser.close();
})();
