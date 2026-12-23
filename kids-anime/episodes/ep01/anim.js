// ep01 の絵と動き。draw(秒) は同じ秒なら必ず同じ絵を描く(乱数は種を固定)。
const C = document.getElementById('c'), W = C.width, H = C.height;
const main = C.getContext('2d'), off = Object.assign(document.createElement('canvas'), { width: W, height: H });
let g = main;
const S = Object.fromEntries(TL.scenes.map(s => [s.id, s])), Q = {};
TL.scenes.forEach(s => s.lines.forEach(l => Q[l.id] = l));
const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), mix = (a, b, k) => a + (b - a) * k;
const ease = x => (x = cl(x)) * x * (3 - 2 * x), seg = (t, a, d) => ease((t - a) / d);
const pop = x => (x = cl(x)) === 0 ? 0 : 1 + 2.4 * Math.pow(x - 1, 3) + 1.4 * Math.pow(x - 1, 2);  // 行き過ぎは約8%、揺れは1回
const rnd = i => { const x = Math.sin(i * 127.1 + 3.7) * 43758.5453; return x - Math.floor(x); };
const TAU = Math.PI * 2;
const hex = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16));
const col = (a, b, k) => { a = hex(a); b = hex(b); return '#' + a.map((v, i) => Math.round(mix(v, b[i], cl(k))).toString(16).padStart(2, '0')).join(''); };
const mouthOf = (who, t) => { const e = TL.env[who], f = t * TL.fps, i = Math.floor(f); return mix(e[i] || 0, e[i + 1] || 0, f - i); };
const blink = (t, o) => { const p = (t + o) % 3.7; return p < .16 ? Math.abs(p - .08) / .08 : 1; };
function el(x, y, rx, ry, f, rot = 0) { g.beginPath(); g.ellipse(x, y, Math.max(0, rx), Math.max(0, ry), rot, 0, TAU); g.fillStyle = f; g.fill(); }
function at(x, y, s, r, fn, sy = s) { g.save(); g.translate(x, y); g.rotate(r); g.scale(s, sy); fn(); g.restore(); }

/* ---- 顔(全員共通) ---- */
function face(t, { who, gap = 58, eye = 13, y = 0, mood = 'happy', o = 0, look = 0, ink = '#43395c' }) {
  const m = who ? mouthOf(who, t) : 0, b = blink(t, o);
  for (const s of [-1, 1]) {
    const x = s * gap + look * 6;
    if (mood === 'joy' || mood === 'push') {          // にっこり目 / ぎゅっと目
      g.beginPath(); g.strokeStyle = ink; g.lineWidth = eye * .55; g.lineCap = 'round';
      if (mood === 'joy') g.arc(x, y + eye * .5, eye * 1.05, Math.PI * 1.1, Math.PI * 1.9);
      else g.arc(x, y - eye * .6, eye * 1.05, Math.PI * .1, Math.PI * .9);
      g.stroke();
    } else {
      el(x, y, eye, Math.max(2.5, eye * 1.3 * b), ink);
      if (b > .6) { el(x - eye * .3, y - eye * .5, eye * .38, eye * .38, '#fff'); el(x + eye * .3, y + eye * .4, eye * .18, eye * .18, '#fff'); }
    }
    if (mood === 'worry') { g.beginPath(); g.strokeStyle = ink; g.lineWidth = eye * .35; g.lineCap = 'round'; g.moveTo(x - s * eye, y - eye * 2.5); g.lineTo(x + s * eye, y - eye * 2.0); g.stroke(); }
    el(s * (gap + eye * 2.1), y + eye * 1.9, eye * 1.35, eye * .85, 'rgba(255,128,128,.5)');
  }
  const my = y + eye * 1.9;
  if (m > .12) {
    const h = eye * (.4 + 1.5 * m), w = eye * (1.15 + .3 * m);
    g.save(); g.beginPath(); g.ellipse(look * 5, my + h * .35, w, h, 0, 0, TAU); g.fillStyle = '#a5384f'; g.fill(); g.clip();
    el(look * 5, my + h * 1.2, w * .8, h * .6, '#ff8f9a'); g.restore();
  } else {
    g.beginPath(); g.strokeStyle = ink; g.lineWidth = eye * .4; g.lineCap = 'round';
    if (mood === 'worry') g.arc(0, my + eye * 1.1, eye * .8, Math.PI * 1.2, Math.PI * 1.8);
    else g.arc(look * 5, my - eye * .4, eye * .95, Math.PI * .15, Math.PI * .85);
    g.stroke();
  }
}
/* ---- ぽわん ---- */
const PUFF = [[-150, 20, 78], [-88, -48, 92], [6, -88, 108], [98, -44, 90], [152, 22, 76], [0, 22, 120], [-80, 42, 80], [80, 42, 80]];
function powan(t, x, y, s, { mood = 'happy', squash = 0, wave = 0, look = 0, rot = 0 } = {}) {
  const br = Math.sin(t * 2.1) * .012;
  at(x, y + Math.sin(t * 1.6) * 9, s * (1 + squash * .12 - br), rot, () => {
    for (const sd of [-1, 1]) {  // うで
      const up = sd > 0 ? wave : 0, a = sd > 0 ? mix(.5, -.85 + Math.sin(t * 9) * .28, up) : Math.PI - .5;
      const ax = sd * 178, ay = 36, len = mix(62, 104, up), ex = ax + Math.cos(a) * len, ey = ay + Math.sin(a) * len;
      for (const [w, c] of [[50, '#7ba6d3'], [36, '#fff']]) { g.beginPath(); g.lineCap = 'round'; g.lineWidth = w; g.strokeStyle = c; g.moveTo(ax - sd * 30, ay); g.lineTo(ex, ey); g.stroke(); }
    }
    PUFF.forEach(([a, b, r]) => el(a, b, r + 7, r + 7, '#7ba6d3'));
    const gr = g.createLinearGradient(0, -190, 0, 135); gr.addColorStop(0, '#fff'); gr.addColorStop(.6, '#fbfdff'); gr.addColorStop(1, '#d3e6f7');
    PUFF.forEach(([a, b, r]) => el(a, b, r, r, gr));
    g.beginPath(); g.strokeStyle = '#7ba6d3'; g.lineWidth = 8; g.lineCap = 'round'; g.arc(8, -196, 24, Math.PI * .75, Math.PI * 2.1); g.stroke(); // くるん
    at(0, 0, 1, 0, () => face(t, { who: 'powan', gap: 62, eye: 17, y: -14, mood, look }));
  }, s * (1 - squash * .14 + br));
}
/* ---- めばえ: grow 0..1, droop 0..1, bloom 0..1 ---- */
function mebae(t, x, y, s, { grow = 0, droop = 0, bloom = 0, mood = 'happy' } = {}) {
  const h = mix(120, 230, grow), sw = Math.sin(t * 1.7) * (10 + 6 * grow) * (1 - droop * .6);
  const hx = sw + droop * 74, hy = -h + droop * 34, leaf = col('#69b95a', '#a9b35a', droop), dark = col('#3f8f4a', '#838b3f', droop);
  at(x, y, s, 0, () => {
    g.lineCap = 'round'; g.strokeStyle = dark; g.lineWidth = 20; g.beginPath(); g.moveTo(0, 0); g.bezierCurveTo(0, -h * .5, sw * .3, hy - 30 * droop, hx, hy); g.stroke();
    for (const sd of [-1, 1]) at(sw * .12, -h * .32, mix(.8, 1.25, grow), sd * mix(.1, .75, droop) + Math.sin(t * 2 + sd) * .05, () => {
      g.beginPath(); g.moveTo(0, 0); g.bezierCurveTo(sd * 30, -52, sd * 92, -48, sd * 112, -10); g.bezierCurveTo(sd * 78, 18, sd * 30, 20, 0, 0); g.fillStyle = leaf; g.fill();
      g.strokeStyle = dark; g.lineWidth = 5; g.beginPath(); g.moveTo(sd * 12, -4); g.quadraticCurveTo(sd * 50, -22, sd * 86, -14); g.stroke();
    });
    at(hx, hy - 44, 1, droop * .3 + sw * .004, () => {
      const p = pop(bloom);
      if (p > 0) for (const [n, r, c, da] of [[9, 104, '#f0705f', .35], [9, 90, '#ff9a80', 0]])
        for (let i = 0; i < n; i++) { const a = i / n * TAU + da; at(Math.cos(a) * r * .72 * p, Math.sin(a) * r * .72 * p, p, a, () => el(0, 0, 50, 33, c)); }
      const w = 66;
      el(0, 0, w + 5, w + 5, col('#3f8f4a', '#e0a02c', bloom)); el(0, 0, w, w, col(leaf, '#ffd766', bloom));
      if (bloom < 1) { g.globalAlpha *= 1 - bloom; for (const a of [-.5, 0, .5]) at(0, -w + 6, 1, a, () => { g.beginPath(); g.moveTo(-15, 6); g.quadraticCurveTo(-8, -34, 0, -42); g.quadraticCurveTo(8, -34, 15, 6); g.fillStyle = a ? dark : '#ff9a80'; g.fill(); }); g.globalAlpha /= Math.max(.001, 1 - bloom); }
      face(t, { who: 'mebae', gap: 27, eye: 9.5, y: -4, mood, o: 1.3, look: -droop });
    });
  });
}
function sun(t, x, y, s, { mood = 'happy', who = null } = {}) {
  at(x, y, s, 0, () => {
    const gl = g.createRadialGradient(0, 0, 100, 0, 0, 330); gl.addColorStop(0, 'rgba(255,236,150,.75)'); gl.addColorStop(1, 'rgba(255,236,150,0)'); el(0, 0, 330, 330, gl);
    for (let i = 0; i < 12; i++) at(0, 0, 1, i / 12 * TAU + t * .1, () => { g.fillStyle = '#ffc64a'; g.beginPath(); g.roundRect(142 + Math.sin(t * 2 + i * 2.6) * 6, -13, 48, 26, 13); g.fill(); });
    el(0, 0, 128, 128, '#f6ac2f'); el(0, 0, 120, 120, '#ffd257'); face(t, { who, gap: 46, eye: 14, y: -8, mood, o: 2.2, ink: '#6b4226' });
  });
}
/* ---- 背景 ---- */
function sky(a, b) { const gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, a); gr.addColorStop(.85, b); g.fillStyle = gr; g.fillRect(0, 0, W, H); }
function farClouds(t, al = .6, n = 6) { for (let i = 0; i < n; i++) { const x = ((rnd(i) * 2300 + t * (8 + 8 * rnd(i + 9))) % 2400) - 240, y = 90 + rnd(i + 20) * 420, s = .5 + rnd(i + 30) * .6; g.globalAlpha = al * .75; at(x, y, s, 0, () => { g.fillStyle = '#fff'; g.beginPath(); g.roundRect(-130, -30, 260, 60, 30); g.roundRect(-70, -72, 130, 90, 45); g.fill(); }); g.globalAlpha = 1; } }
function hill(y, amp, ph, c, step = 40) { g.beginPath(); g.moveTo(0, H); for (let x = 0; x <= W; x += step) g.lineTo(x, y + Math.sin(x * .0026 + ph) * amp + Math.sin(x * .0061 + ph * 2) * amp * .3); g.lineTo(W, H); g.fillStyle = c; g.fill(); }
function meadow(t, wet, gy = 740) {
  hill(gy - 150, 50, 1.2, col('#b9d99b', '#a5dba6', wet)); hill(gy - 70, 38, 3.4, col('#a4ca7c', '#86cb84', wet));
  for (let i = 0; i < 7; i++) { const x = 60 + i * 300 + rnd(i + 70) * 120, y = gy - 80 + rnd(i + 80) * 26, s = .7 + rnd(i + 90) * .5; at(x, y, s, 0, () => { g.fillStyle = '#9a7656'; g.fillRect(-7, -20, 14, 50); el(0, -58, 44, 52, col('#8dbb68', '#5fb072', wet)); el(-12, -72, 18, 20, 'rgba(255,255,255,.16)'); }); }
  const y0 = x => gy + Math.sin(x * .002 + .6) * 16;
  g.beginPath(); g.moveTo(0, H); for (let x = 0; x <= W; x += 40) g.lineTo(x, y0(x)); g.lineTo(W, H); const gr = g.createLinearGradient(0, gy, 0, H); gr.addColorStop(0, col('#93c268', '#6cc06f', wet)); gr.addColorStop(1, col('#74a850', '#46a05c', wet)); g.fillStyle = gr; g.fill();
  for (let i = 0; i < 90; i++) { const x = rnd(i + 100) * W, y = gy + 34 + rnd(i + 200) * 300, k = .6 + (y - gy) / 330, w = Math.sin(t * 1.5 + x * .01) * 5; g.strokeStyle = col('#5f9743', '#358a50', wet); g.lineWidth = 5 * k; g.lineCap = 'round'; for (const d of [-9, 0, 9]) { g.beginPath(); g.moveTo(x + d * .5 * k, y); g.quadraticCurveTo(x + d * k, y - 14 * k, x + (d * 1.5 + w) * k, y - 26 * k); g.stroke(); } }
  for (let i = 0; i < 16; i++) { const x = rnd(i + 300) * W, y = gy + 60 + rnd(i + 400) * 260; if (Math.abs(x - 1240) < 210 && y < 900) continue; const c = ['#fff', '#ffe08a', '#d6c2f5'][i % 3]; for (let k = 0; k < 5; k++) el(x + Math.cos(k / 5 * TAU) * 10, y + Math.sin(k / 5 * TAU) * 10, 7.5, 7.5, c); el(x, y, 6, 6, '#f3a93c'); }
}
const mound = (x, y, wet) => { el(x, y + 6, 190, 34, col('#c79f6c', '#8a6245', wet)); el(x, y, 165, 24, col('#d8b380', '#9c7252', wet)); };
const dropShape = (x, y, s) => at(x, y, s, 0, () => { g.beginPath(); g.moveTo(0, -34); g.bezierCurveTo(8, -14, 22, 0, 22, 14); g.arc(0, 14, 22, 0, Math.PI); g.bezierCurveTo(-22, 0, -8, -14, 0, -34); g.fillStyle = '#4fa9e6'; g.fill(); el(-7, 14, 5, 8, 'rgba(255,255,255,.75)'); });
const RB = ['#e8483f', '#f58a2c', '#fbd334', '#4fb457', '#3a9be0', '#3f51ad', '#8f55b8'];
function rainbow(ps, al = 1) { g.save(); g.globalAlpha *= al; g.lineCap = 'butt'; ps.forEach((p, i) => { if (p <= 0) return; g.beginPath(); g.strokeStyle = RB[i]; g.lineWidth = 43; g.arc(960, 830, 740 - i * 42, Math.PI, Math.PI * (1 + ease(p))); g.stroke(); }); g.restore(); }
function text(s, x, y, px, fill, line, lw, w = 900) { g.font = `${w} ${px}px Z`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.lineJoin = 'round'; if (line) { g.strokeStyle = line; g.lineWidth = lw; g.strokeText(s, x, y); } g.fillStyle = fill; g.fillText(s, x, y); }
function petals(t, t0, n = 26) { if (t < t0) return; for (let i = 0; i < n; i++) { const k = (t - t0) - rnd(i + 5) * 2; if (k < 0) continue; const x = rnd(i + 50) * W + Math.sin(k * 1.4 + i) * 60, y = -40 + k * (90 + rnd(i + 8) * 60); if (y < H) at(x, y, 1, k + i, () => el(0, 0, 15, 9, ['#ffb09c', '#ffd766', '#fff'][i % 3])); } }

/* ---- 場面 ---- */
const GX = 1240, GY = 800;
const scenes = {
  title(t, u) {
    sky('#7cc8ec', '#fdf1cf'); farClouds(t); sun(t, 1730, 190, .7); meadow(t, .8, 800); mound(1440, 868, .6); mebae(t, 1440, 866, .9, {});
    powan(t, mix(-300, 520, seg(u, 0, 1.6)), 725, .95, { wave: seg(u, 1.6, .4), look: .6 });
    const k = pop((u - .5) / .9); at(960, 330, Math.max(.001, k), 0, () => { text('くものこ ぽわん', 0, -40, 150, '#fff', '#3d6fa8', 34); text('と ちいさなめ', 0, 112, 88, '#fff', '#3d6fa8', 24); });
  },
  sky(t, u) {
    sky('#6fc0ea', '#e4f5fb'); farClouds(t, .8, 8); sun(t, 1600, 230, .8);
    g.globalAlpha = .9; for (let i = 0; i < 9; i++) el(i * 250 - 40 + Math.sin(t * .4 + i) * 14, 1100, 210, 150 + rnd(i) * 40, '#fff'); g.globalAlpha = 1;
    const x = mix(-350, 900, seg(u, .2, 2.6)), hop = Math.sin(seg(t, Q.s2.s, .7) * Math.PI);
    powan(t, x, 500 - hop * 70, 1.45, { mood: t > Q.s2.s && t < Q.s2.e + .6 ? (t < Q.s2.e ? 'happy' : 'joy') : 'happy', wave: seg(t, Q.s2.s, .3) * (1 - seg(t, Q.s2.e + .7, .4)), look: Math.sin(seg(t, Q.s3.s, 1.6) * TAU) });
  },
  meet(t, u) {
    sky('#8fcdea', '#fbeecb'); farClouds(t, .55); sun(t, 230, 200, .72); meadow(t, 0); mound(GX, GY, 0);
    mebae(t, GX, GY, 1.25, { droop: 1 - .35 * seg(t, Q.m3.s, 1), mood: t > Q.m3.s + .5 ? 'happy' : 'worry' });
    const k = seg(t, Q.m1.e - .3, 1.8); powan(t, mix(-350, 640, k), 430, 1.1, { mood: t > Q.m2.s && t < Q.m3.s - .1 ? 'worry' : 'happy', look: 1, wave: seg(t, Q.m3.s, .3) });
  },
  count(t, u) {
    sky('#8fcdea', '#f6eed3'); farClouds(t, .55); sun(t, 230, 200, .72);
    const n = ['c1', 'c2', 'c3'], land = n.map(i => Q[i].s + .15 + TL.drop), wet = land.reduce((a, l) => a + seg(t, l, .5) * .15, 0);
    meadow(t, wet); mound(GX, GY, wet * 2);
    let sq = 0; n.forEach(i => { const a = Q[i].s; sq += Math.sin(cl((t - a + .3) / .75) * Math.PI); });
    powan(t, mix(640, 1180, seg(u, .6, 1.5)), mix(430, 300, seg(u, .6, 1.5)), mix(1.1, 1.05, seg(u, .6, 1.5)), { squash: sq, mood: sq > .15 ? 'push' : 'happy', look: .4 });
    n.forEach((id, i) => {
      const a = Q[id].s + .15, k = (t - a) / TL.drop, dx = GX - 150 + i * 40;
      if (k > 0 && k < 1) dropShape(dx, mix(430, GY - 20, k * k), 1.25);
      const r = (t - land[i]) / .55; if (r > 0 && r < 1) { g.globalAlpha = 1 - r; g.strokeStyle = '#4fa9e6'; g.lineWidth = 7; g.beginPath(); g.ellipse(dx, GY - 6, 24 + 60 * r, 8 + 16 * r, 0, 0, TAU); g.stroke(); for (const d of [-1, 0, 1]) el(dx + d * 50 * r, GY - 20 - Math.sin(r * Math.PI) * 50, 7, 9, '#4fa9e6'); g.globalAlpha = 1; }
      const p = pop((t - Q[id].s) / .5); if (p > 0) at(250 + i * 200, 610, p, 0, () => { el(0, 0, 88, 88, '#fff'); el(0, 0, 78, 78, ['#ff9a80', '#ffc64a', '#6cc5a0'][i]); text(String(i + 1), 0, 4, 112, '#fff', '#43395c', 14); });
    });
    mebae(t, GX, GY, 1.25, { droop: .65 - land.reduce((a, l) => a + seg(t, l, .5) * .18, 0), mood: t > land[0] ? 'joy' : 'happy' });
  },
  rain(t, u) {
    const gr = seg(t, Q.r3.s - .2, 2.2), wet = mix(.45, 1, seg(u, .3, 4));
    sky('#8dbfd9', '#dcebe6'); farClouds(t, .55); meadow(t, wet); mound(GX, GY, 1);
    const top = 380, len = GY - top, al = seg(u, .2, .8);
    for (let i = 0; i < 46; i++) { const sp = 520 + rnd(i) * 160, y = top + ((u * sp + rnd(i + 11) * len) % len), x = 1180 - 185 + rnd(i + 22) * 370; g.globalAlpha = al * .8; g.strokeStyle = '#58ade2'; g.lineWidth = 7; g.lineCap = 'round'; g.beginPath(); g.moveTo(x, y); g.lineTo(x, y + 26); g.stroke(); } g.globalAlpha = 1;
    mebae(t, GX, GY, mix(1.25, 1.1, gr), { grow: gr, droop: .11 * (1 - seg(u, 0, 1.5)), mood: t > Q.r2.e ? 'joy' : 'happy' });
    powan(t, 1180, mix(300, 245, gr), mix(1.05, .9, gr), { mood: 'joy', squash: Math.sin(t * 5) * .12 });
  },
  bloom(t, u) {
    const b = cl((t - (Q.b1.s - .1)) / .9);
    sky('#7cc8ec', '#fdf1cf'); farClouds(t, .7); sun(t, 230, 200, .72); meadow(t, 1); mound(GX, GY, .8);
    if (b > 0) { const k = seg(t, Q.b1.s, 1.2); g.globalAlpha = (1 - k) * .8; for (let i = 0; i < 12; i++) { const a = i / 12 * TAU; el(GX + Math.cos(a) * (120 + 240 * k), 420 + Math.sin(a) * (120 + 240 * k), 14, 14, i % 2 ? '#ffd766' : '#fff'); } g.globalAlpha = 1; }
    petals(t, Q.b1.s + .5);
    mebae(t, GX, GY, 1.1, { grow: 1, bloom: b, mood: t < Q.b2.s ? 'joy' : 'happy' });
    powan(t, mix(1180, 640, seg(u, .6, 1.1)), mix(245, 450, seg(u, .6, 1.1)), mix(.9, 1.08, seg(u, .6, 1.1)), { look: seg(u, .6, .6), mood: u < .7 || t > Q.b2.e ? 'joy' : 'happy', rot: Math.sin(t * 3) * .05 * seg(t, Q.b3.s, .4), wave: seg(t, Q.b3.s, .3) * .5 });
  },
  rainbow(t, u) {
    sky('#7cc8ec', '#fdf1cf'); farClouds(t, .5, 4); rainbow(Array(7).fill((u - .5) / .8), .28); rainbow([1, 2, 3, 4, 5, 6, 7].map(i => (t - Q['w' + i].s + .25) / .6)); sun(t, 1700, 175, .6, { who: 'sun', mood: t > Q.w0.e ? 'joy' : 'happy' });
    meadow(t, 1, 800); mound(1230, 862, .8); mebae(t, 1230, 862, .85, { grow: 1, bloom: 1, mood: 'joy' });
    powan(t, 740, 715, .9, { look: .6, mood: t > Q.w8.s && t < Q.w8.e ? 'happy' : 'joy', wave: seg(t, Q.w8.s, .3) * (1 - seg(t, Q.w8.e + .3, .4)) });
  },
  end(t, u) {
    sky('#7cc8ec', '#fdf1cf'); farClouds(t, .5, 4); rainbow(Array(7).fill(1), .8); sun(t, 1700, 175, .6, { mood: 'joy' }); petals(t, S.end.s, 20);
    meadow(t, 1, 800); mound(1230, 862, .8); mebae(t, 1230, 862, .85, { grow: 1, bloom: 1, mood: 'joy' });
    powan(t, 740, 715, .9, { wave: seg(t, Q.e2.s, .3), mood: t > Q.e2.s && t < Q.e2.e ? 'happy' : 'joy' });
    const k = pop((t - Q.e2.e - .3) / .8); if (k > 0) at(960, 300, k, 0, () => text('おしまい', 0, 0, 170, '#fff', '#3d6fa8', 36));
  },
};
function caption(t) {
  for (const id in Q) { const l = Q[id]; if (!l.caption || t < l.s - .05 || t >= l.capEnd) continue;
    g.font = '700 62px Z'; const w = g.measureText(l.text).width + 110;
    g.fillStyle = 'rgba(255,253,245,.94)'; g.beginPath(); g.roundRect(960 - w / 2, 918, w, 104, 52); g.fill();
    g.strokeStyle = { powan: '#6ba6dc', mebae: '#f0705f', sun: '#f2a52e', narrator: '#b9b0cc' }[l.who]; g.lineWidth = 6; g.stroke();
    text(l.text, 960, 970, 62, '#43395c', null, 0, 700); }
}
window.draw = t => {
  const X = .6, i = Math.max(0, TL.scenes.findIndex(s => t < s.e)), s = TL.scenes[i], u = t - s.s;
  g = main; g.globalAlpha = 1;
  if (i > 0 && u < X) {   // 場所が変わるときは円で開き、同じ場所の続きは溶かす
    scenes[TL.scenes[i - 1].id](t, t - TL.scenes[i - 1].s);
    g = off.getContext('2d'); g.globalAlpha = 1; scenes[s.id](t, u); g = main;
    const iris = { sky: [960, 540], meet: [1660, 760], rainbow: [1700, 420] }[s.id];  // 円の中心は顔を避ける
    if (iris) { const [cx, cy] = iris, r = (Math.hypot(Math.max(cx, W - cx), Math.max(cy, H - cy)) + 12) * ease(u / X); g.save(); g.beginPath(); g.arc(cx, cy, r, 0, TAU); g.clip(); g.drawImage(off, 0, 0); g.restore(); g.strokeStyle = '#fffdf5'; g.lineWidth = 16; g.beginPath(); g.arc(cx, cy, r, 0, TAU); g.stroke(); }
    else { g.globalAlpha = ease(u / X); g.drawImage(off, 0, 0); g.globalAlpha = 1; }
  } else scenes[s.id](t, u);
  caption(t);
  const f = Math.max(1 - t / .5, (t - (TL.duration - .8)) / .8); if (f > 0) { g.fillStyle = `rgba(255,253,245,${cl(f)})`; g.fillRect(0, 0, W, H); }
};
