// 第2話からの共通の絵: 描画の道具、ぽわん、どうぶつ。太い輪郭・はっきりした色・大きな表情。
const C = document.getElementById('c'), W = C.width, H = C.height, TAU = Math.PI * 2;
const main = C.getContext('2d'), off = Object.assign(document.createElement('canvas'), { width: W, height: H });
let g = main;
const S = Object.fromEntries(TL.scenes.map(s => [s.id, s])), Q = {};
TL.scenes.forEach(s => s.lines.forEach(l => Q[l.id] = l));
const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), mix = (a, b, k) => a + (b - a) * k;
const ease = x => (x = cl(x)) * x * (3 - 2 * x), seg = (t, a, d) => ease((t - a) / d);
const pop = x => (x = cl(x)) === 0 ? 0 : 1 + 2.4 * Math.pow(x - 1, 3) + 1.4 * Math.pow(x - 1, 2);
const rnd = i => { const x = Math.sin(i * 127.1 + 3.7) * 43758.5453; return x - Math.floor(x); };
const INK = '#3a2f55';
const at = (x, y, sx, r, fn, sy = sx) => { g.save(); g.translate(x, y); g.rotate(r); g.scale(sx, sy); fn(); g.restore(); };
function el(x, y, rx, ry, f, rot = 0, line, lw = 9) { g.beginPath(); g.ellipse(x, y, Math.max(0, rx), Math.max(0, ry), rot, 0, TAU); if (line) { g.strokeStyle = line; g.lineWidth = lw * 2; g.stroke(); } g.fillStyle = f; g.fill(); }
function limb(x0, y0, x1, y1, w, f, line, lw = 9, bx = 0, by = 0) { for (const [a, c] of [[w + lw * 2, line], [w, f]]) { g.beginPath(); g.lineCap = 'round'; g.lineWidth = a; g.strokeStyle = c; g.moveTo(x0, y0); g.quadraticCurveTo((x0 + x1) / 2 + bx, (y0 + y1) / 2 + by, x1, y1); g.stroke(); } }
function text(s, x, y, px, fill, line, lw, w = 900) { g.font = `${w} ${px}px Z`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.lineJoin = 'round'; if (line) { g.strokeStyle = line; g.lineWidth = lw; g.strokeText(s, x, y); } g.fillStyle = fill; g.fillText(s, x, y); }
const mouthOf = (who, t) => { const e = TL.env[who]; if (!e) return 0; const f = t * TL.fps, i = Math.floor(f); return mix(e[i] || 0, e[i + 1] || 0, f - i); };

function face(t, who, { gap = 50, eye = 20, y = 0, mood = 'happy', look = 0, o = 0, beak = false, my = 2.0 } = {}) {
  const m = mouthOf(who, t), p = (t + o) % 3.4, b = p < .16 ? Math.abs(p - .08) / .08 : 1;
  for (const s of [-1, 1]) {
    const x = s * gap + look * 8;
    if (mood === 'joy') { g.beginPath(); g.strokeStyle = INK; g.lineWidth = eye * .5; g.lineCap = 'round'; g.arc(x, y + eye * .5, eye * .95, Math.PI * 1.1, Math.PI * 1.9); g.stroke(); }
    else { el(x, y, eye, Math.max(3, eye * 1.35 * b), INK); if (b > .6) { el(x - eye * .28, y - eye * .5, eye * .42, eye * .46, '#fff'); el(x + eye * .3, y + eye * .5, eye * .2, eye * .2, '#fff'); } }
    g.beginPath(); g.strokeStyle = INK; g.lineWidth = eye * .32; g.lineCap = 'round'; const by = y - eye * (2.2 + m * .5); g.moveTo(x - eye * .6, by + eye * .12); g.quadraticCurveTo(x, by - eye * .3, x + eye * .6, by + eye * .12); g.stroke();
    el(s * (gap + eye * 1.9), y + eye * 1.7, eye * 1.15, eye * .75, 'rgba(255,96,120,.45)');
  }
  const cy = y + eye * my, cx = look * 6;
  if (beak) {
    const h = eye * (.25 + 1.3 * m);
    if (m > .1) { g.beginPath(); g.moveTo(cx - eye * 1.1, cy); g.quadraticCurveTo(cx, cy + h * 2.2, cx + eye * 1.1, cy); g.fillStyle = '#c8323f'; g.strokeStyle = '#c8661a'; g.lineWidth = eye * .3; g.stroke(); g.fill(); }
    g.beginPath(); g.moveTo(cx - eye * 1.25, cy); g.quadraticCurveTo(cx, cy - eye * 1.7, cx + eye * 1.25, cy); g.quadraticCurveTo(cx, cy + eye * .8, cx - eye * 1.25, cy); g.fillStyle = '#ff9a2e'; g.strokeStyle = '#c8661a'; g.lineWidth = eye * .3; g.stroke(); g.fill(); return;
  }
  // 口: ふだんは大きな笑顔、歌うと開く
  const w = eye * (1.25 + .25 * m), h = eye * (m > .1 ? .7 + 1.5 * m : mood === 'joy' ? 1.1 : .75);
  g.save(); g.beginPath(); g.moveTo(cx - w, cy - eye * .25); g.quadraticCurveTo(cx, cy + eye * .15 - m * eye * .5, cx + w, cy - eye * .25); g.bezierCurveTo(cx + w * .9, cy + h * 1.35, cx - w * .9, cy + h * 1.35, cx - w, cy - eye * .25); g.closePath();
  g.strokeStyle = INK; g.lineWidth = eye * .3; g.lineJoin = 'round'; g.stroke(); g.fillStyle = '#b92f48'; g.fill(); g.clip(); el(cx, cy + h * 1.05, w * .7, h * .5, '#ff8593'); g.restore();
}

/* 動き: 拍 b(その動きの始まりが 0)から姿勢を返す。2拍で1回 */
const MOVES = {
  pyon(b) { const k = ((b % 2) + 2) % 2, u = k / 1.25, j = u < 1 ? 4 * u * (1 - u) : 0, land = k >= 1.25 ? Math.sin(cl((k - 1.25) / .6) * Math.PI) : 0; return { up: j, squash: -j * .5 + land, arm: j, legs: j }; },
  nossi(b) { const s = Math.floor(b / 2) % 2 ? -1 : 1, k = ((b % 2) + 2) % 2, l = Math.sin(cl(k / 1.2) * Math.PI); return { tilt: -s * .13 * l, lift: s * l, squash: k > 1.2 ? Math.sin(cl((k - 1.2) / .6) * Math.PI) * .7 : 0, arm: .35 + s * l * .3, arm2: .35 - s * l * .3 }; },
  pata(b) { const k = ((b % 2) + 2) % 2; return { flap: k < 1.5 ? Math.sin(k / .5 * TAU - Math.PI / 2) * .5 + .5 : 0, up: k < 1.5 ? .12 * Math.abs(Math.sin(k * TAU)) : 0, squash: 0 }; },
  idle(b) { return { squash: Math.sin(b * TAU / 1) * .16, tilt: Math.sin(b * Math.PI / 2) * .035 }; },
};
const blend = (a, b, k) => { const o = {}; for (const n of ['up', 'squash', 'arm', 'arm2', 'legs', 'tilt', 'lift', 'flap']) o[n] = mix(a[n] ?? (n === 'arm2' && a.arm || 0), b[n] ?? (n === 'arm2' && b.arm || 0), k); return o; };

const PUFF = [[-150, 20, 78], [-88, -48, 92], [6, -88, 108], [98, -44, 90], [152, 22, 76], [0, 22, 120], [-80, 42, 80], [80, 42, 80]];
// ぽわん: (x, y) は地面の位置。すこし浮いている
function powan(t, x, y, s, m = {}, { mood = 'happy', look = 0, wave = 0 } = {}) {
  const up = (m.up || 0) * 150, q = m.squash || 0;
  el(x, y, 190 * s * (1 - (m.up || 0) * .35), 24 * s, 'rgba(30,60,60,.2)');
  at(x, y - 175 * s - up * s, s * (1 + q * .09), (m.tilt || 0) * 1.1, () => {
    const L = '#4f86c6';
    for (const d of [-1, 1]) { const w = d > 0 ? wave : 0, a0 = .55 - 1.5 * Math.max(d > 0 ? m.arm || 0 : m.arm2 ?? m.arm ?? 0, m.flap || 0), a = mix(a0, -.95 + Math.sin(t * 8) * .3, w); limb(d * 165, 34, d * (165 + Math.cos(a) * 108), 34 + Math.sin(a) * 108, 44, '#fff', L, 8); }
    PUFF.forEach(([a, b, r]) => el(a, b, r + 9, r + 9, L));
    const gr = g.createLinearGradient(0, -190, 0, 135); gr.addColorStop(0, '#fff'); gr.addColorStop(.62, '#fff'); gr.addColorStop(1, '#bfe0fb'); PUFF.forEach(([a, b, r]) => el(a, b, r, r, gr));
    g.beginPath(); g.strokeStyle = L; g.lineWidth = 9; g.lineCap = 'round'; g.arc(8, -200, 24, Math.PI * .75, Math.PI * 2.1); g.stroke();
    face(t, 'powan', { gap: 62, eye: 24, y: -22, mood, look, my: 2.1 });
  }, s * (1 - q * .1));
}
const KIND = {
  usagi: { c: '#ff9fc0', l: '#c2527f', belly: '#fff0f5', s: 1, o: .7 },
  kuma: { c: '#c98247', l: '#7d4620', belly: '#f6d9b0', s: 1.18, o: 1.5 },
  hiyoko: { c: '#ffd52e', l: '#cf8b12', belly: '#fff2a8', s: .92, o: 2.3 },
};
function animal(t, who, x, y, s, m = {}, { mood = 'happy', look = 0, wave = 0 } = {}) {
  const K = KIND[who], k = s * K.s, up = (m.up || 0) * 108, q = m.squash || 0, lf = m.lift || 0;
  el(x, y, 125 * k * (1 - (m.up || 0) * .35), 22 * k, 'rgba(30,60,60,.22)');
  at(x, y - up * k, k * (1 + q * .08), 0, () => {
    for (const d of [-1, 1]) { const u = Math.max(0, d * lf) * 52 - (m.legs || 0) * 14; const f = who === 'hiyoko' ? '#ff9a2e' : K.c, ln = who === 'hiyoko' ? '#c8661a' : K.l; limb(d * 46, -62, d * 52, -26 - u, who === 'hiyoko' ? 16 : 46, f, ln, 8); el(d * 58, -20 - u, 42, 21, f, 0, ln, 8); }
    at(0, -40, 1, m.tilt || 0, () => {
      if (who === 'usagi') el(-78, -62, 30, 30, '#fff', 0, K.l, 8);
      if (who === 'usagi') for (const d of [-1, 1]) at(d * 48, -335, 1, d * (.14 + (m.up || 0) * .22) + Math.sin(t * 3 + d) * .03, () => { el(0, -72, 32, 98, K.c, 0, K.l, 8); el(0, -66, 15, 70, '#ffe3ec'); });
      if (who === 'kuma') for (const d of [-1, 1]) { el(d * 88, -345, 40, 40, K.c, 0, K.l, 8); el(d * 88, -343, 20, 20, K.belly); }
      const arm = d => { const w = d > 0 ? wave : 0, a = mix(.95 - 2 * Math.max(d > 0 ? m.arm || 0 : m.arm2 ?? m.arm ?? 0, m.flap || 0), -.6 + Math.sin(t * 8) * .28, w); if (who === 'hiyoko') at(d * 108, -165, 1, d * (a - .1), () => { el(d * 46, 0, 62, 34, '#ffc414', 0, K.l, 8); }); else limb(d * 74, -140, d * (74 + Math.cos(a) * 98), -140 + Math.sin(a) * 98, 42, K.c, K.l, 8); };
      if (who === 'hiyoko') {
        arm(-1); arm(1);
        for (const a of [-.4, 0, .4]) at(0, -318, 1, a, () => el(0, -26, 12, 32, K.c, 0, K.l, 7));
        g.beginPath(); g.moveTo(0, -335); g.bezierCurveTo(120, -335, 150, -170, 142, -105); g.bezierCurveTo(130, 20, -130, 20, -142, -105); g.bezierCurveTo(-150, -170, -120, -335, 0, -335); g.strokeStyle = K.l; g.lineWidth = 17; g.stroke(); g.fillStyle = K.c; g.fill();
        el(0, -62, 88, 58, K.belly);
        at(0, -100, 1, 0, () => { for (const d of [-1, 1]) { g.beginPath(); g.moveTo(0, 0); g.lineTo(d * 46, -24); g.lineTo(d * 46, 24); g.closePath(); g.lineJoin = 'round'; g.strokeStyle = '#1d6fa8'; g.lineWidth = 12; g.stroke(); g.fillStyle = '#3fb0ea'; g.fill(); } el(0, 0, 13, 13, '#8fdcff', 0, '#1d6fa8', 5); });
        at(0, -215, 1, 0, () => face(t, who, { gap: 52, eye: 21, mood, look, o: K.o, beak: true, my: 1.75 }));
      } else {
        arm(-1); arm(1);
        el(0, -92, 92, 104, K.c, 0, K.l, 8); el(0, -78, 60, 70, K.belly);
        el(0, -262, 128, 112, K.c, 0, K.l, 8);
        const sc = who === 'usagi' ? ['#35b56a', '#1f7d45'] : ['#e8453c', '#a32620']; limb(-62, -164, 62, -164, 26, sc[0], sc[1], 7, 0, 26); limb(38, -150, 54, -104, 24, sc[0], sc[1], 7);
        if (who === 'kuma') el(0, -224, 60, 44, K.belly);
        const ny = who === 'kuma' ? -248 : -246; at(0, -275, 1, 0, () => face(t, who, { gap: 56, eye: 21, mood, look, o: K.o, my: who === 'kuma' ? 2.55 : 2.3 }));
        el(look * 7, ny, who === 'kuma' ? 18 : 12, who === 'kuma' ? 13 : 9, who === 'kuma' ? INK : '#d9366b');
      }
    });
  }, k * (1 - q * .09));
}
// 歌に合わせて1文字ずつ色が変わる字幕
function caption(t, colors) {
  for (const id in Q) { const l = Q[id]; if (!l.caption || t < l.s - .1 || t >= l.capEnd) continue;
    g.font = '900 72px Z'; const w = g.measureText(l.text).width + 120, x0 = 960 - w / 2, c = colors[l.who];
    g.beginPath(); g.roundRect(x0, 912, w, 118, 59); g.fillStyle = '#fffdf5'; g.strokeStyle = c; g.lineWidth = 16; g.stroke(); g.fill();
    let x = x0 + 60, i = 0; g.textAlign = 'left'; g.textBaseline = 'middle';
    for (const ch of l.text) { const mark = /[ 、。！？…]/.test(ch); const on = l.marks && !mark && t >= l.marks[i]; g.fillStyle = on ? c : INK; g.fillText(ch, x, 973); x += g.measureText(ch).width; if (!mark) i++; } }
}
