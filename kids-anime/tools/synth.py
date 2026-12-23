"""声・歌・楽器の合成部品(audio.py と song.py が使う)。"""
import re
import numpy as np, pyopenjtalk
SR = 48000
hz = lambda m: 440*2**((m-69)/12)

def speak(say, speed, tone):
    """せりふを読む。前後の無音を切り、音量をそろえる。"""
    x, sr = pyopenjtalk.tts(say, speed=speed, half_tone=tone)
    assert sr == SR
    x = x / 32768.0
    on = np.where(np.abs(x) > 0.01)[0]
    x = x[max(0, on[0]-1200): on[-1]+3600]
    n = 400; x[:n] *= np.linspace(0, 1, n); x[-2400:] *= np.linspace(1, 0, 2400)
    return x * 0.13 / np.sqrt(np.mean(x[np.abs(x) > 0.01]**2))

def bell(m, d=1.6):
    n = np.arange(int(d*SR))/SR; f = hz(m)
    x = np.sin(2*np.pi*f*n)*np.exp(-3*n) + .35*np.sin(4*np.pi*f*n)*np.exp(-5*n) + .12*np.sin(2*np.pi*4.02*f*n)*np.exp(-11*n)
    return x*np.minimum(1, n/0.004)*np.minimum(1, (d-n)/0.05)
def pad(m, d):
    n = np.arange(int(d*SR))/SR; f = hz(m)
    x = np.sin(2*np.pi*f*n)+.5*np.sin(2*np.pi*f*1.003*n)+.2*np.sin(4*np.pi*f*n)
    return x*np.minimum(1, n/0.5)*np.minimum(1, (d-n)/0.5)

# ---- 歌 ----
FP = 5.0  # WORLD の1フレーム(ミリ秒)
_cache = {}
def _phrase(say):
    """フレーズを読ませて WORLD で分解し、音素の境目(フレーム)と一緒に返す。"""
    import pyworld as pw
    if say in _cache: return _cache[say]
    L = pyopenjtalk.extract_fullcontext(say)
    # 歌では無声化した母音(きた の き など)も声に出す
    L = [re.sub(r"(?<=[\^\-+=])([AIUEO])(?=[\-+=/])", lambda m: m[1].lower(), re.sub(r"^([AIUEO])\^", lambda m: m[1].lower()+"^", l)) for l in L]
    ph = [re.search(r"-(\w+)\+", l)[1] for l in L]
    x, _ = pyopenjtalk.synthesize(L); x = np.ascontiguousarray(x/32768.0)
    # 先頭から k 個だけ合成した長さ = k 個目の音素の終わり。speed を変えると長さの配分が k ごとに変わり、境目がずれるので使わない
    ends = [len(pyopenjtalk.synthesize(L[:k])[0])/SR*1000/FP for k in range(1, len(L)+1)]
    f0, t = pw.harvest(x, SR, frame_period=FP); sp = pw.cheaptrick(x, f0, t, SR); ap = pw.d4c(x, f0, t, SR)
    M = []; c = None; start = 0
    for p, e in zip(ph, ends):
        if p in ("sil", "pau"): c = None
        elif p in ("a", "i", "u", "e", "o", "N", "cl"): M.append((p, int(start if c is None else c), int(start), int(e))); c = None
        elif c is None: c = start
        start = e
    _cache[say] = sp, ap, f0 > 0, M; return _cache[say]

def sing(say, notes, spb, formant=1.0, octave=0):
    """notes=[(かな, MIDI番号, 拍数)] で say を歌う。母音が拍の頭に来る。返り値は (波形, 先頭の余白[秒])。"""
    import pyworld as pw
    sp, ap, vo, M = _phrase(say)
    LEAD = 50; pos = 0.0; items = []; F = lambda b: b*spb*1000/FP
    for k, mid, d in notes:
        s = LEAD+F(pos); pos += d
        if k != "r": items.append((mid+octave, s, LEAD+F(pos)))
    assert len(items) == len(M), f"{say}: 音符 {len(items)} と音 {len(M)} の数が違う"
    N = LEAD+int(F(pos))+40; src = np.zeros(N); amp = np.zeros(N); f0 = np.zeros(N); voiced = np.zeros(N, bool); pf = None
    for j, ((mid, s, e), (p, c0, v0, v1)) in enumerate(zip(items, M)):
        s, e = int(s), int(e); c = min(v0-c0, 40); more = j+1 < len(items); nxt = more and items[j+1][1]-e < 1.5
        ve = int(items[j+1][1])-min(M[j+1][2]-M[j+1][1], 40) if nxt else e-4
        n = max(ve-s, 8); m = v1-v0; q = int(m*.35)
        if n >= m: idx = np.concatenate([np.arange(q), np.linspace(q, m-q-1, n-2*q), np.arange(m-q, m)])+v0
        else: idx = np.linspace(v0, v1-1, n)
        idx = np.concatenate([np.arange(v0-c, v0), idx]); a = s-c; idx = idx[:N-a]; n = len(idx)
        src[a:a+n] = idx; t = (np.arange(n)-c)*FP/1000
        f = np.full(n, hz(mid)); joined = pf is not None and j and s-items[j-1][2] < 1.5
        if joined: f = pf*(f/pf)**np.clip((np.arange(n)-max(0, c-6)+1)/14, 0, 1)
        pf = hz(mid)
        if e-s > 110: f = f*2**(np.clip((t-.28)/.25, 0, 1)*.2*np.sin(2*np.pi*5.3*t)/12)
        f0[a:a+n] = f; v = vo[np.clip(idx.round().astype(int), 0, len(vo)-1)].copy(); v[c:] = p != "cl"; voiced[a:a+n] = v
        env = np.ones(n)*(p != "cl")
        if not nxt: r = min(18, n); env[-r:] *= np.linspace(1, 0, r)
        amp[a:a+n] = env
    i0 = np.clip(src.astype(int), 0, len(sp)-1); i1 = np.minimum(i0+1, len(sp)-1); k = (src-i0)[:, None]
    P = np.exp((1-k)*np.log(sp[i0]+1e-16)+k*np.log(sp[i1]+1e-16)); A = (1-k)*ap[i0]+k*ap[i1]
    if formant != 1:
        b = np.arange(P.shape[1]); P = np.array([np.interp(b/formant, b, r) for r in P]); A = np.array([np.interp(b/formant, b, r) for r in A])
    P = np.maximum(P*amp[:, None]**2, 1e-14)
    x = pw.synthesize(np.where(voiced, f0, 0.0), np.ascontiguousarray(P), np.ascontiguousarray(np.clip(A, 0, 1)), SR, FP)
    norm = lambda x: x*.13/np.sqrt(np.mean(x[np.abs(x) > .01]**2)); x = norm(x)
    # 飛び出して大きい音だけを抑える
    w = np.hanning(2880); e = np.sqrt(np.convolve(x**2, w/w.sum(), "same")); x = norm(x*np.where(e > .11, (np.maximum(e, 1e-6)/.11)**-.6, 1))
    # どの音符も鳴っているか(歌い出しの欠けを防ぐ)
    lv = [np.sqrt(np.mean(x[int(s*FP/1000*SR):int((s+min(e-s, 50))*FP/1000*SR)]**2)) for (_, s, e), M_ in zip(items, M) if M_[0] != "cl"]
    assert min(lv) > .025, f"{say}: 鳴っていない音符がある {np.round(lv, 3)}"
    return x, LEAD*FP/1000
