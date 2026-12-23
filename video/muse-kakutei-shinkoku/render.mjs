// 使い方: node render.mjs [--stills]   --stills は各シーンの静止画だけを out/stills に出す
import { createRequire } from 'node:module';
import { readFileSync, mkdirSync, rmSync } from 'node:fs';
import { spawn, spawnSync, execFileSync } from 'node:child_process';
import { once } from 'node:events';
import { cpus } from 'node:os';
import path from 'node:path';
const { chromium } = createRequire('/opt/node22/lib/node_modules/')('playwright');

const dir = import.meta.dirname, out = path.join(dir, 'out'), FPS = 30, GAP = 0.4, TAIL = 1.6;
const S = JSON.parse(readFileSync(path.join(dir, 'script.json')));
const audio = id => path.join(dir, 'audio', `${id}.mp3`);
let at = 0;
S.scenes.forEach((s, i) => {
  const raw = +execFileSync('ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', audio(s.id)]);
  s.start = at;
  at = s.end = Math.round((at + raw / S.speed + (i === S.scenes.length - 1 ? TAIL : GAP)) * FPS) / FPS;
});
const total = Math.round(at * FPS);
console.log(S.scenes.map(s => `${s.id} ${s.start.toFixed(2)}-${s.end.toFixed(2)}`).join('\n'), `\n${total} frames`);
mkdirSync(out, { recursive: true });

const browser = await chromium.launch();
async function open() {
  const page = await browser.newPage({ viewport: { width: 1080, height: 1920 } });
  await page.goto('file://' + path.join(dir, 'index.html'));
  await page.evaluate(async T => { init(T); await Promise.all([...document.fonts].map(f => f.load())); }, S);
  return page;
}
const shot = async (page, t) => { await page.evaluate(t => seek(t), t); return page.screenshot({ type: 'jpeg', quality: 95 }); };

if (process.argv.includes('--stills')) {
  const { writeFileSync } = await import('node:fs');
  const page = await open(); mkdirSync(out + '/stills', { recursive: true });
  for (const s of S.scenes) writeFileSync(`${out}/stills/${s.id}.jpg`, await shot(page, s.end - 0.3));
  await browser.close(); process.exit();
}

const N = Math.min(4, cpus().length);
const parts = await Promise.all([...Array(N).keys()].map(async k => {
  const from = Math.floor(total * k / N), to = Math.floor(total * (k + 1) / N), file = `${out}/part${k}.mp4`;
  const page = await open();
  const ff = spawn('ffmpeg', ['-y', '-v', 'error', '-f', 'image2pipe', '-c:v', 'mjpeg', '-r', FPS, '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv',
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17', '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', file].map(String), { stdio: ['pipe', 'inherit', 'inherit'] });
  for (let i = from; i < to; i++) if (!ff.stdin.write(await shot(page, i / FPS))) await once(ff.stdin, 'drain');
  ff.stdin.end();
  const [code] = await once(ff, 'close'); if (code) throw new Error('ffmpeg ' + code);
  return file;
}));
await browser.close();

const { writeFileSync } = await import('node:fs');
writeFileSync(`${out}/list.txt`, parts.map(p => `file '${p}'`).join('\n'));
const inputs = S.scenes.flatMap(s => ['-i', audio(s.id)]);
const chains = S.scenes.map((s, i) => `[${i + 1}:a]atempo=${S.speed},aresample=48000,adelay=${Math.round(s.start * 1000)}:all=1[a${i}]`);
const mix = chains.join(';') + ';' + S.scenes.map((_, i) => `[a${i}]`).join('') + `amix=inputs=${S.scenes.length}:normalize=0,`;
const LN = 'loudnorm=I=-14:TP=-1.5:LRA=11';
const src = ['-f', 'concat', '-safe', '0', '-i', `${out}/list.txt`, ...inputs];
// 音量は2パス: 1回目で測り、2回目で目標に合わせる
const probe = spawnSync('ffmpeg', ['-hide_banner', '-nostats', ...src, '-filter_complex', mix + LN + ':print_format=json[a]', '-map', '[a]', '-f', 'null', '-'], { encoding: 'utf8' }).stderr;
const j = JSON.parse(probe.slice(probe.lastIndexOf('{'), probe.lastIndexOf('}') + 1));
const second = `${LN}:measured_I=${j.input_i}:measured_TP=${j.input_tp}:measured_LRA=${j.input_lra}:measured_thresh=${j.input_thresh}:offset=${j.target_offset},aresample=48000,apad[a]`;
execFileSync('ffmpeg', ['-y', '-v', 'error', ...src, '-filter_complex', mix + second,
  '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-t', String(total / FPS), '-movflags', '+faststart', `${out}/video.mp4`], { stdio: 'inherit' });
for (const f of [...parts, `${out}/list.txt`]) rmSync(f);
console.log(`${out}/video.mp4`);
