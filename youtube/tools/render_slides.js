// スライド定義（youtube/slides/dayXX/slides.json）から 1920x1080 のPNGを書き出す。
// 使い方: node youtube/tools/render_slides.js youtube/slides/day01
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const dir = path.resolve(process.argv[2] || '.');
const def = JSON.parse(fs.readFileSync(path.join(dir, 'slides.json'), 'utf8'));

const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
// **強調** → 色付き、改行 \n → <br>
const rich = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, '<em>$1</em>').replace(/\n/g, '<br>');

function body(s) {
  switch (s.type) {
    case 'title':
      return `<div class="title">
        <div class="badge">${rich(s.badge || '')}</div>
        <h1>${rich(s.title)}</h1>
        <p class="sub">${rich(s.sub || '')}</p></div>`;
    case 'section':
      return `<div class="section">
        <div class="part">${esc(s.part)}</div>
        <h2>${rich(s.title)}</h2>
        ${s.sub ? `<p class="sub">${rich(s.sub)}</p>` : ''}</div>`;
    case 'statement':
      return `<div class="statement">
        ${s.label ? `<div class="label">${rich(s.label)}</div>` : ''}
        <div class="big">${rich(s.text)}</div>
        ${s.sub ? `<p class="sub">${rich(s.sub)}</p>` : ''}</div>`;
    case 'compare':
      return `<div class="compare">
        ${s.heading ? `<h3>${rich(s.heading)}</h3>` : ''}
        <div class="cols">
          ${s.cols.map((c, i) => `<div class="col ${i ? 'b' : 'a'}">
            <div class="icon">${c.icon || ''}</div>
            <div class="ct">${rich(c.title)}</div>
            <div class="cd">${rich(c.text)}</div></div>`).join('<div class="vs">→</div>')}
        </div></div>`;
    case 'list':
      return `<div class="list">
        <h3>${rich(s.heading)}</h3>
        <ol>${s.items.map((t, i) => `<li><span class="n">${s.marks ? s.marks[i] : i + 1}</span><span>${rich(t)}</span></li>`).join('')}</ol>
        ${s.sub ? `<p class="sub">${rich(s.sub)}</p>` : ''}</div>`;
    case 'grid':
      return `<div class="grid">
        <h3>${rich(s.heading)}</h3>
        <div class="cards" style="grid-template-columns:repeat(${s.items.length},1fr)">${s.items.map((c) => `<div class="card">
          <div class="icon">${c.icon}</div><div class="ct">${rich(c.title)}</div>
          <div class="cd">${rich(c.text)}</div></div>`).join('')}</div></div>`;
    case 'flow':
      return `<div class="flow">
        <h3>${rich(s.heading)}</h3>
        <div class="steps">${s.steps.map((t, i) => `<div class="step ${i === s.steps.length - 1 ? 'last' : ''}">${rich(t)}</div>`).join('<div class="arrow">▶</div>')}</div>
        ${s.sub ? `<p class="sub">${rich(s.sub)}</p>` : ''}</div>`;
    case 'warn':
      return `<div class="warn">
        <div class="wlabel">${rich(s.label)}</div>
        <div class="big">${rich(s.text)}</div>
        <div class="wbox">${rich(s.box)}</div></div>`;
    case 'qa':
      return `<div class="qa"><h3>${rich(s.heading)}</h3>
        ${s.items.map((q) => `<div class="q"><span class="qm">Q</span><div><div class="qt">${rich(q.q)}</div><div class="at">${rich(q.a)}</div></div></div>`).join('')}</div>`;
    case 'end':
      return `<div class="end">
        <div class="thanks">${rich(s.title)}</div>
        <div class="ctas">${s.items.map((c) => `<div class="cta"><div class="icon">${c.icon}</div><div>${rich(c.text)}</div></div>`).join('')}</div>
        ${s.sub ? `<p class="sub">${rich(s.sub)}</p>` : ''}</div>`;
    case 'record':
      return `<div class="record">
        <div class="cam">🎥</div>
        <div class="rt">${rich(s.title)}</div>
        <div class="rs">${rich(s.sub)}</div>
        <div class="rn">編集アプリで、ここに画面録画を重ねてください</div></div>`;
    default:
      throw new Error('unknown type ' + s.type);
  }
}

const css = `
:root{--bg:#FFF8EE;--ink:#1F2A44;--mute:#5B6478;--coral:#FF6B4A;--teal:#1FA597;--sun:#FFD166;--line:#EADFCF;}
*{box-sizing:border-box;margin:0;padding:0}
body{background:#ccc}
.slide{width:1920px;height:1080px;background:var(--bg);color:var(--ink);position:relative;overflow:hidden;
  font-family:'Zen Maru Gothic','IPAPGothic','Noto Color Emoji',sans-serif;font-weight:700;display:flex;align-items:center;justify-content:center;padding:120px 160px}
.slide::before{content:'';position:absolute;right:-160px;top:-160px;width:520px;height:520px;border-radius:50%;background:var(--sun);opacity:.35}
.slide::after{content:'';position:absolute;left:-120px;bottom:-140px;width:380px;height:380px;border-radius:50%;background:var(--teal);opacity:.12}
.foot{position:absolute;left:80px;bottom:44px;font-size:30px;color:var(--mute);font-weight:500;z-index:2}
.pno{position:absolute;right:80px;bottom:44px;font-size:30px;color:var(--mute);font-weight:500;z-index:2}
.slide>.content{position:relative;z-index:2;width:100%}
.foot,.pno{white-space:nowrap}
em{font-style:normal;color:var(--coral)}
.sub{font-size:46px;color:var(--mute);font-weight:500;margin-top:40px;line-height:1.6;text-align:center}
h3{font-size:72px;text-align:center;margin-bottom:64px;line-height:1.35}
.title{text-align:center}
.title .badge{display:inline-block;background:var(--coral);color:#fff;font-size:44px;padding:14px 44px;border-radius:60px;margin-bottom:56px}
.title h1{font-size:132px;line-height:1.3;font-weight:900}
.section{text-align:center}
.section .part{display:inline-block;font-size:48px;letter-spacing:.2em;color:#fff;background:var(--teal);padding:12px 48px;border-radius:12px;margin-bottom:48px}
.section h2{font-size:128px;font-weight:900;line-height:1.3}
.statement{text-align:center}
.statement .label{display:inline-block;font-size:44px;color:var(--teal);border:4px solid var(--teal);padding:10px 36px;border-radius:60px;margin-bottom:56px}
.statement .big{font-size:96px;line-height:1.45;font-weight:900}
.compare .cols{display:flex;align-items:stretch;gap:40px}
.compare .col{flex:1;background:#fff;border-radius:40px;padding:56px 48px;text-align:center;border:6px solid var(--line)}
.compare .col.b{border-color:var(--coral)}
.compare .vs{align-self:center;font-size:90px;color:var(--coral)}
.icon{font-size:120px;line-height:1;margin-bottom:24px}
.ct{font-size:64px;margin-bottom:24px}
.cd{font-size:44px;color:var(--mute);font-weight:500;line-height:1.55}
.list ol{list-style:none;display:flex;flex-direction:column;gap:36px;max-width:1400px;margin:0 auto}
.list li{display:flex;align-items:center;gap:40px;background:#fff;border-radius:32px;padding:36px 48px;font-size:60px;border:5px solid var(--line)}
.list .n{flex:none;width:96px;height:96px;border-radius:50%;background:var(--coral);color:#fff;display:flex;align-items:center;justify-content:center;font-size:54px}
.grid .cards{display:grid;grid-template-columns:repeat(4,1fr);gap:36px}
.grid .card{background:#fff;border-radius:36px;padding:56px 28px;text-align:center;border:5px solid var(--line)}
.grid .ct{font-size:56px}.grid .cd{font-size:38px}
.flow .steps{display:flex;align-items:center;justify-content:center;gap:28px}
.flow .step{background:#fff;border:5px solid var(--line);border-radius:32px;padding:48px 44px;font-size:58px;text-align:center;line-height:1.4}
.flow .step.last{border-color:var(--coral);background:#FFF0EB}
.flow .arrow{font-size:56px;color:var(--teal)}
.warn{text-align:center}
.warn .wlabel{display:inline-block;background:var(--ink);color:var(--sun);font-size:50px;padding:14px 48px;border-radius:14px;margin-bottom:48px}
.warn .big{font-size:100px;font-weight:900;line-height:1.4;margin-bottom:56px}
.warn .wbox{display:inline-block;background:#fff;border:6px solid var(--coral);border-radius:28px;padding:32px 60px;font-size:54px}
.qa h3{margin-bottom:28px;font-size:64px}
.slide.rec{background:#1F2A44}.slide.rec::before,.slide.rec::after{opacity:.08}.slide.rec .foot,.slide.rec .pno{color:#8a93a8}
.record{text-align:center;color:#fff}.record .cam{font-size:150px;margin-bottom:24px}.record .rt{font-size:110px;font-weight:900;color:var(--sun)}.record .rs{font-size:64px;margin-top:24px}.record .rn{font-size:40px;font-weight:500;color:#c9cedb;margin-top:56px}
.qa .q{display:flex;gap:36px;align-items:center;background:#fff;border-radius:32px;padding:16px 48px;margin:0 auto 16px;max-width:1500px;border:5px solid var(--line)}
.qa .qm{flex:none;width:84px;height:84px;border-radius:50%;background:var(--teal);color:#fff;font-size:50px;display:flex;align-items:center;justify-content:center}
.qa .qt{font-size:50px;margin-bottom:6px}.qa .at{font-size:40px;color:var(--mute);font-weight:500}
.end{text-align:center}
.end .thanks{font-size:96px;font-weight:900;margin-bottom:72px}
.end .ctas{display:flex;gap:40px;justify-content:center}
.end .cta{background:#fff;border:6px solid var(--coral);border-radius:36px;padding:48px 40px;font-size:48px;width:500px;line-height:1.45}
`;

const html = `<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Zen+Maru+Gothic:wght@500;700;900&display=swap" rel="stylesheet">
<style>${css}</style></head><body>
${def.slides.map((s, i) => `<section class="slide${s.type === 'record' ? ' rec' : ''}" id="s${i + 1}"><div class="content">${body(s)}</div>
<div class="foot">${esc(def.footer || '')}</div><div class="pno">${i + 1}</div></section>`).join('\n')}
</body></html>`;

(async () => {
  fs.writeFileSync(path.join(dir, 'slides.html'), html);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  await page.goto('file://' + path.join(dir, 'slides.html'), { waitUntil: 'networkidle' });
  await page.evaluate(() => document.fonts.ready);
  const ok = await page.evaluate(() => document.fonts.check('900 40px "Zen Maru Gothic"', '生成'));
  if (!ok) console.warn('警告: Zen Maru Gothic が読み込めていません（代わりのフォントで書き出します）');
  const out = path.join(dir, 'png');
  fs.mkdirSync(out, { recursive: true });
  for (const f of fs.readdirSync(out)) fs.unlinkSync(path.join(out, f));
  for (let i = 0; i < def.slides.length; i++) {
    const name = `${String(i + 1).padStart(2, '0')}-${def.slides[i].file || def.slides[i].type}.png`;
    await page.locator('#s' + (i + 1)).screenshot({ path: path.join(out, name) });
  }
  // 全スライドの縮小一覧（確認用）
  await page.setViewportSize({ width: 1920, height: 1080 });
  await browser.close();
  console.log(`${def.slides.length}枚を書き出しました: ${out}`);
})();
