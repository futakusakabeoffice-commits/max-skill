// 完成動画の上にのせる画像（テロップ・犬のワイプ・目次・枠）を書き出す。
// 使い方: node render_overlay.js states.json 出力フォルダ 犬の画像フォルダ
// states.json: {panel:{x,y,w,h}, chapters:[名前...], states:[{id, caption, dog, chapter, badge}]}
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const [, , statesFile, outDir, dogDir] = process.argv;
const cfg = JSON.parse(fs.readFileSync(statesFile, 'utf8'));
const P = cfg.panel;
const dogs = {};
for (const f of fs.readdirSync(dogDir)) {
  if (/\.(webp|png)$/.test(f)) {
    const b = fs.readFileSync(path.join(dogDir, f)).toString('base64');
    dogs[f.replace(/\.\w+$/, '')] = `data:image/${f.endsWith('png') ? 'png' : 'webp'};base64,${b}`;
  }
}

const html = `<!doctype html><html lang="ja"><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Zen+Maru+Gothic:wght@500;700;900&display=swap" rel="stylesheet">
<style>
html,body{margin:0;background:transparent}
#f{position:relative;width:1920px;height:1080px;overflow:hidden;font-family:'Zen Maru Gothic','Noto Color Emoji',sans-serif;font-weight:700;color:#1F2A44}
#hole{position:absolute;left:${P.x}px;top:${P.y}px;width:${P.w}px;height:${P.h}px;border-radius:28px;
  box-shadow:0 0 0 4000px #F3E6D3, inset 0 0 0 4px rgba(31,42,68,.10)}
#cap{position:absolute;left:${P.x}px;top:${P.y + P.h + 8}px;width:${1560 - P.x}px;height:${1080 - P.y - P.h - 16}px;
  display:flex;align-items:center;justify-content:center;text-align:center}
#cap span{font-size:50px;line-height:1.28;text-wrap:balance;word-break:auto-phrase;max-width:1480px;
  text-shadow:0 0 6px #fff,0 0 2px #fff}
#side{position:absolute;left:${P.x + P.w + 18}px;top:${P.y}px;width:${1920 - P.x - P.w - 36}px}
#side .ch{font-size:22px;color:#8a8f9c;letter-spacing:.1em;margin:6px 0 14px 6px}
#side .it{font-size:25px;padding:12px 16px;border-radius:14px;margin-bottom:8px;color:#9aa0ad;background:transparent}
#side .it.on{background:#FF6B4A;color:#fff;box-shadow:0 4px 0 rgba(0,0,0,.08)}
#side .it.done{color:#5B6478}
#dog{position:absolute;right:-6px;bottom:0;width:370px;filter:drop-shadow(0 6px 10px rgba(0,0,0,.18))}
#badge{position:absolute;left:${P.x + 22}px;top:${P.y + 20}px;background:#1F2A44;color:#fff;font-size:34px;
  padding:12px 30px;border-radius:40px;box-shadow:0 4px 12px rgba(0,0,0,.2)}
</style></head><body><div id="f"><div id="hole"></div><div id="badge"></div>
<div id="side"></div><div id="cap"><span></span></div><img id="dog"></div></body></html>`;

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  await page.setContent(html, { waitUntil: 'networkidle' });
  await page.evaluate(() => document.fonts.ready);
  fs.mkdirSync(outDir, { recursive: true });
  for (const s of cfg.states) {
    await page.evaluate(({ s, chapters, dogSrc }) => {
      const cap = document.querySelector('#cap span');
      cap.textContent = s.caption || '';
      cap.style.fontSize = '50px';
      if (cap.getBoundingClientRect().height > 140) cap.style.fontSize = '44px';
      document.querySelector('#side').innerHTML = '<div class="ch">もくじ</div>' + chapters.map((c, i) =>
        `<div class="it ${i === s.chapter ? 'on' : i < s.chapter ? 'done' : ''}">${c}</div>`).join('');
      const b = document.querySelector('#badge');
      b.textContent = s.badge || '';
      b.style.display = s.badge ? 'block' : 'none';
      document.querySelector('#dog').src = dogSrc;
    }, { s, chapters: cfg.chapters, dogSrc: dogs[s.dog] });
    await page.waitForFunction(() => document.querySelector('#dog').complete);
    await page.locator('#f').screenshot({ path: path.join(outDir, s.id + '.png'), omitBackground: true });
  }
  await browser.close();
})();
