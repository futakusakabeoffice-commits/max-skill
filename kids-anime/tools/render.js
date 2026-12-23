// anim.js をブラウザで1フレームずつ描き、4並列で書き出す。
// 使い方: node render.js <話フォルダ> <出力> [静止画にする秒 ...]
const { chromium } = require('playwright'), fs = require('fs'), path = require('path'), { spawn, execFileSync } = require('child_process');
const [ep, out, ...stills] = process.argv.slice(2);
(async () => {
  const tl = JSON.parse(fs.readFileSync(path.join(out, 'timeline.json')));
  const libs = JSON.parse(fs.readFileSync(path.join(ep, 'episode.json'))).libs || [];  // 共通の絵(tools/cast.js)
  const b64 = w => fs.readFileSync(path.join(__dirname, `../fonts/zen-maru-${w}.woff2`)).toString('base64');
  const html = `<style>@font-face{font-family:Z;font-weight:900;src:url(data:font/woff2;base64,${b64('900')})}
@font-face{font-family:Z;font-weight:700;src:url(data:font/woff2;base64,${b64('700')})}</style><canvas id=c width=${tl.width} height=${tl.height}></canvas>`;
  const browser = await chromium.launch();
  const open = async () => {
    const p = await browser.newPage();
    p.on('pageerror', e => { console.error(e); process.exit(1); });
    await p.setContent(html);
    await p.evaluate(async t => { window.TL = t; await Promise.all(['900','700'].map(w => document.fonts.load(w + ' 60px Z', 'あ'))); }, tl);
    for (const l of libs) await p.addScriptTag({ path: path.join(__dirname, l) });
    await p.addScriptTag({ path: path.join(ep, 'anim.js') });
    return p;
  };
  const shot = async (p, t) => Buffer.from((await p.evaluate(t => { draw(t); return document.getElementById('c').toDataURL('image/jpeg', .95); }, t)).split(',')[1], 'base64');
  if (stills.length) {
    const p = await open();
    for (const s of stills) fs.writeFileSync(path.join(out, `still_${s}.jpg`), await shot(p, +s));
  } else {
    const total = Math.round(tl.duration * tl.fps), W = 4, parts = [];
    await Promise.all([...Array(W).keys()].map(async w => {
      const a = Math.floor(total * w / W), b = Math.floor(total * (w + 1) / W), f = path.join(out, `part${w}.mp4`); parts[w] = f;
      const ff = spawn('ffmpeg', ['-y', '-v', 'error', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', tl.fps, '-i', '-', '-vf', 'scale=out_range=tv:out_color_matrix=bt709', '-c:v', 'libx264', '-threads', '1', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv', f], { stdio: ['pipe', 'inherit', 'inherit'] });
      const p = await open(), done = new Promise((ok, ng) => ff.on('close', c => c ? ng(Error('ffmpeg ' + c)) : ok()));
      for (let i = a; i < b; i++) if (!ff.stdin.write(await shot(p, i / tl.fps))) await new Promise(r => ff.stdin.once('drain', r));
      ff.stdin.end(); await done;
    }));
    fs.writeFileSync(path.join(out, 'parts.txt'), parts.map(p => `file '${path.resolve(p)}'`).join('\n'));
    execFileSync('ffmpeg', ['-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', path.join(out, 'parts.txt'), '-c', 'copy', path.join(out, 'video.mp4')]);
    console.log('render ok:', total, 'frames');
  }
  await browser.close();
})();
