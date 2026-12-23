// ep02「まねっこ どうぶつ」。共通の絵は tools/cast.js
const B = TL.spb, COL = { powan: '#1f7fd1', usagi: '#d63b7a', kuma: '#a85a1e', hiyoko: '#c77700' };
const V = { v1: { who: 'usagi', move: 'pyon', word: 'ぴょん' }, v2: { who: 'kuma', move: 'nossi', word: 'のっし' }, v3: { who: 'hiyoko', move: 'pata', word: 'ぱたぱた' } };
const GY = 845;
/* ---- 背景 ---- */
function sky(a, b) { const gr = g.createLinearGradient(0, 0, 0, 760); gr.addColorStop(0, a); gr.addColorStop(1, b); g.fillStyle = gr; g.fillRect(0, 0, W, H); }
function clouds(t, n = 5) { for (let i = 0; i < n; i++) { const x = ((rnd(i) * 2300 + t * 12) % 2400) - 240, y = 80 + rnd(i + 20) * 230, s = .7 + rnd(i + 30) * .5; at(x, y, s, 0, () => { g.fillStyle = 'rgba(255,255,255,.85)'; g.beginPath(); g.roundRect(-130, -30, 260, 60, 30); g.roundRect(-70, -76, 130, 90, 45); g.fill(); }); } }
function hill(y, amp, ph, c) { g.beginPath(); g.moveTo(0, H); for (let x = 0; x <= W; x += 40) g.lineTo(x, y + Math.sin(x * .0026 + ph) * amp + Math.sin(x * .006 + ph * 2) * amp * .3); g.lineTo(W, H); g.fillStyle = c; g.fill(); }
function ground(a, b, y = 690) { g.beginPath(); g.moveTo(0, H); for (let x = 0; x <= W; x += 40) g.lineTo(x, y + Math.sin(x * .002 + .6) * 14); g.lineTo(W, H); const gr = g.createLinearGradient(0, y, 0, H); gr.addColorStop(0, a); gr.addColorStop(1, b); g.fillStyle = gr; g.fill(); }
const flower = (x, y, s, c, r = 0) => at(x, y, s, r, () => { limb(0, 0, 0, 52, 8, '#2e9b4e', '#2e9b4e', 0); for (let k = 0; k < 6; k++) el(Math.cos(k / 6 * TAU) * 20, Math.sin(k / 6 * TAU) * 20, 15, 15, c); el(0, 0, 13, 13, '#ffd52e'); });
const tree = (x, y, s, c, d) => at(x, y, s, 0, () => { g.fillStyle = '#9a5f33'; g.fillRect(-22, -120, 44, 130); for (const [a, b, r] of [[-62, -170, 74], [62, -170, 74], [0, -240, 88]]) el(a, b, r + 7, r + 7, d); for (const [a, b, r] of [[-62, -170, 74], [62, -170, 74], [0, -240, 88]]) el(a, b, r, r, c); el(-30, -262, 24, 18, 'rgba(255,255,255,.25)'); });
const sunny = (t, x, y) => { for (let i = 0; i < 12; i++) at(x, y, 1, i / 12 * TAU + t * .12, () => { g.fillStyle = '#ffb52e'; g.beginPath(); g.roundRect(104, -11, 40, 22, 11); g.fill(); }); el(x, y, 88, 88, '#ffd52e', 0, '#ffb52e', 7); };
const BG = {
  meadow(t, sun = true) { sky('#28a9ee', '#bfeaff'); clouds(t); if (sun) sunny(t, 185, 190); hill(590, 46, 1.2, '#8fdc6a'); hill(650, 34, 3.4, '#6fd05a'); tree(90, 690, .8, '#3fb95a', '#2b9446'); tree(1830, 684, .9, '#3fb95a', '#2b9446'); ground('#5cc94e', '#37a948');
    [[90, 800, '#ff6fa0'], [260, 740, '#fff'], [1010, 740, '#ff8a3c'], [1700, 760, '#c58bff'], [1840, 860, '#ff6fa0'], [150, 960, '#c58bff'], [1760, 990, '#fff']].forEach(([x, y, c], i) => flower(x, y, .9, c, Math.sin(t / B * Math.PI + i) * .1)); },
  forest(t) { sky('#5cc6e8', '#dff6d8'); clouds(t, 3); hill(560, 40, 2.2, '#7ecb8a'); for (let i = 0; i < 9; i++) tree(70 + i * 225, 650 + rnd(i) * 20, .95 + rnd(i + 4) * .35, i % 2 ? '#2fa36b' : '#48b95c', i % 2 ? '#1f7f50' : '#2f9446'); ground('#8fce4e', '#5aad3e');
    [[120, 800], [1010, 745], [1790, 800], [220, 975], [1720, 980]].forEach(([x, y], i) => at(x, y, .9, 0, () => { g.fillStyle = '#fff3dc'; g.beginPath(); g.roundRect(-16, -8, 32, 44, 14); g.fill(); g.beginPath(); g.arc(0, 0, 46, Math.PI, 0); g.closePath(); g.fillStyle = i % 2 ? '#ff9a2e' : '#e8453c'; g.fill(); el(-18, -18, 8, 8, '#fff'); el(12, -26, 9, 9, '#fff'); })); },
  farm(t) { sky('#33b2f0', '#fff0bd'); clouds(t, 4); sunny(t, 1690, 180); hill(600, 36, .4, '#b5e066'); at(330, 655, 1, 0, () => { g.fillStyle = '#e8453c'; g.strokeStyle = '#a32620'; g.lineWidth = 14; g.lineJoin = 'round'; g.beginPath(); g.moveTo(-150, 0); g.lineTo(-150, -150); g.lineTo(0, -250); g.lineTo(150, -150); g.lineTo(150, 0); g.closePath(); g.stroke(); g.fill(); g.fillStyle = '#fff3dc'; g.fillRect(-52, -108, 104, 108); g.strokeStyle = '#a32620'; g.lineWidth = 9; g.strokeRect(-52, -108, 104, 108); });
    for (let i = 0; i < 20; i++) { g.fillStyle = '#fffdf5'; g.strokeStyle = '#d9c9a0'; g.lineWidth = 5; g.beginPath(); g.roundRect(i * 100 + 20, 610, 34, 104, 10); g.stroke(); g.fill(); } g.fillStyle = '#fffdf5'; g.fillRect(0, 640, W, 18); g.fillRect(0, 680, W, 14); ground('#7fd052', '#4db445', 700);
    [[100, 800, '#ffb52e'], [1010, 750, '#ff6fa0'], [1810, 800, '#ffb52e'], [200, 975, '#fff'], [1740, 985, '#ff6fa0']].forEach(([x, y, c], i) => flower(x, y, 1, c, Math.sin(t / B * Math.PI + i) * .1)); },
};
const confetti = (t, t0, n = 34) => { for (let i = 0; i < n; i++) { const k = t - t0 - rnd(i + 5) * 4; if (k < 0) continue; const x = rnd(i + 50) * W + Math.sin(k * 1.4 + i) * 50, y = -40 + (k * (110 + rnd(i + 8) * 70)) % (H + 80); at(x, y, 1, k * 1.5 + i, () => { g.fillStyle = ['#ff6fa0', '#ffd52e', '#3fb0ea', '#5cc94e', '#c58bff'][i % 5]; g.fillRect(-13, -8, 26, 16); }); } };
function word(w, b, x, y, c, rot, sc = 1) { if (b < 0 || b > 1.7) return; const k = pop(b / .5) * (1 - ease((b - 1.35) / .35)); if (k > .01) at(x, y, k * sc, rot, () => text(w, 0, 0, w.length > 3 ? 128 : 165, c, '#fff', 38)); }
function cam(z, x, y, fn) { g.save(); g.translate(960, 540); g.scale(z, z); g.translate(-mix(960, x, z > 1 ? 1 - 1 / z : 0) , -mix(540, y, z > 1 ? 1 - 1 / z : 0)); fn(); g.restore(); }

/* ---- 場面 ---- */
function verse(id, bg) {
  return (t, u) => {
    const b = u / B, { who, move, word: w } = V[id], M = MOVES[move], I = MOVES.idle(t / B);
    const on = (a, n) => ease((b - a) / .3) * (1 - ease((b - a - n + .2) / .5));   // 動きの始まりと終わりをなめらかに
    const zA = seg(b, 7, 1.5) * (1 - seg(b, 14.5, 1.5)), zP = seg(b, 23, 1.5) * (1 - seg(b, 30.5, 1.5));
    cam(1 + (id === 'v1' ? .05 : .1) * zA + .1 * zP, zA > zP ? 1330 : 590, 470, () => {
      bg(t);
      // どうぶつは自分の動きで入ってくる
      const inK = cl(b / 6), x = mix(2150, 1330, ease(inK));
      const aM = blend(I, M(b), Math.max(b < 6 && b > -1 ? .7 : 0, on(8, 6), on(32, 7.6)));
      const pM = blend(I, M(b), Math.max(on(24, 6), on(32, 7.6)));
      animal(t, who, x, GY, 1.12, aM, { look: b < 6 ? -1 : 0, mood: b > 23.5 && b < 31 ? 'joy' : 'happy', wave: seg(b, 6.1, .4) * (1 - seg(b, 7.4, .4)) });
      powan(t, 590, GY, 1.12, pM, { look: b < 15.5 ? 1 : 0, mood: b > 9 && b < 15 ? 'joy' : 'happy', wave: seg(b, 16, .5) * (1 - seg(b, 22.5, .5)) });
    });
    for (const i of [0, 1, 2]) { word(w, b - 8 - i * 2, 690 + i * 15, 235 + (i % 2) * 40, COL[who], [-.1, .06, -.05][i]); word(w, b - 24 - i * 2, 1020, 155, COL.powan, [.06, -.05, .05][i], .72); }
    const k = pop((b - 30) / .8) * (1 - ease((b - 39) / .5)); if (k > .01) at(770, 125, k * .74, Math.sin(t / B * Math.PI) * .03, () => text('きみの ばん！', 0, 0, 150, '#fff', '#e0486f', 40));
  };
}
const scenes = {
  title(t, u) {
    const b = u / B, I = MOVES.idle(b); BG.meadow(t, false);
    const come = (a, x1) => mix(x1 < 960 ? -300 : 2220, x1, seg(b, a, 2.4));
    animal(t, 'usagi', come(6, 270), GY, .92, blend(I, MOVES.pyon(b), b < 8.4 ? .6 : 0), { look: 1 }); animal(t, 'kuma', come(7, 1270), GY, .92, I, { look: -1 }); animal(t, 'hiyoko', come(8, 1660), GY, .92, I, { look: -1 });
    powan(t, 760, GY, 1.0, blend(I, MOVES.pyon(b - 10), seg(b, 9.8, .3) * (1 - seg(b, 14, .5))), { wave: seg(b, 10, .5) * (1 - seg(b, 14, .5)) });
    [...'まねっこどうぶつ'].forEach((c, i) => { const k = pop((b - .6 - i * .28) / 1), r2 = i > 3; if (k > 0) at(r2 ? 1010 + (i - 4) * 178 : 210 + i * 178 + 20, 215 + Math.sin(t / B * Math.PI + i * .8) * 10, k, [-.06, .05, -.03, .06][i % 4], () => text(c, 0, 0, 186, ['#ff4f7b', '#ff9a2e', '#ffd52e', '#38b85a', '#2aa3ea', '#8b5be0', '#ff4f7b', '#ff9a2e'][i], '#fff', 44)); });
  },
  v1: verse('v1', BG.meadow), v2: verse('v2', BG.forest), v3: verse('v3', BG.farm),
  fin(t, u) {
    const b = u / B, I = MOVES.idle(b); BG.meadow(t); confetti(t, S.fin.s);
    I.tilt *= 2.6; I.arm = .3 + .2 * Math.sin(b * Math.PI); I.arm2 = .3 - .2 * Math.sin(b * Math.PI);  // 全員で横にゆれて踊る
    // 大きく動くのは1ばんずつ交代
    const turn = (a, n) => ease((b - a) / .4) * (1 - ease((b - a - n + .2) / .5)), z = seg(b, 23.5, 1) * (1 - seg(b, 32, .5));
    animal(t, 'usagi', 300, GY, .98, blend(I, MOVES.pyon(b), turn(0, 8)), { mood: b < 8 ? 'joy' : 'happy', wave: z });
    animal(t, 'kuma', 1235, GY, .98, blend(I, MOVES.nossi(b), turn(8, 8)), { mood: b > 8 && b < 16 ? 'joy' : 'happy', wave: z });
    animal(t, 'hiyoko', 1680, GY, .98, blend(I, MOVES.pata(b), turn(16, 8)), { mood: b > 16 && b < 24 ? 'joy' : 'happy', wave: z });
    powan(t, 770, GY, 1.05, blend(I, MOVES.pyon(b), turn(24, 8) * .6), { wave: Math.max(z, turn(0, 8)) });
  },
  end(t, u) {
    const b = u / B, I = MOVES.idle(Math.min(b, 8)); BG.meadow(t); confetti(t, S.fin.s);
    for (const [w, x] of [['usagi', 300], ['kuma', 1235], ['hiyoko', 1680]]) animal(t, w, x, GY, .98, I, { wave: 1, mood: 'joy' });
    powan(t, 770, GY, 1.05, I, { wave: 1 });
    const k = pop((b - 5) / 1.2); if (k > 0) at(960, 215, k, 0, () => text('おしまい', 0, 0, 180, '#fff', '#1f7fd1', 42));
  },
};
const IRIS = { v1: [960, 380], v2: [960, 380], v3: [960, 380], fin: [960, 380] };
window.draw = t => {
  const X = .6, n = TL.scenes.length; let i = TL.scenes.findIndex(s => t < s.e); if (i < 0) i = n - 1;
  const s = TL.scenes[i], nx = TL.scenes[i + 1]; g = main; g.globalAlpha = 1; scenes[s.id](t, t - s.s);
  if (nx && IRIS[nx.id] && t > s.e - X) {   // 次の小節の頭に間に合うよう、先に円が開き終わる
    const [cx, cy] = IRIS[nx.id], r = 1260 * ease((t - s.e + X) / X); g = off.getContext('2d'); scenes[nx.id](t, t - nx.s); g = main;
    g.save(); g.beginPath(); g.arc(cx, cy, r, 0, TAU); g.clip(); g.drawImage(off, 0, 0); g.restore(); g.strokeStyle = '#fff'; g.lineWidth = 22; g.beginPath(); g.arc(cx, cy, r, 0, TAU); g.stroke();
  }
  caption(t, COL);
  const f = Math.max(1 - t / .4, (t - (TL.duration - .7)) / .7); if (f > 0) { g.fillStyle = `rgba(255,253,245,${cl(f)})`; g.fillRect(0, 0, W, H); }
};
