"""歌の話(episode.json の kind が song)から mix.wav と timeline.json を書き出す。拍が映像の時間を決める。"""
import json, re, sys, wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
from synth import SR, bell, hz, pad, sing, speak
ep, out = Path(sys.argv[1]), Path(sys.argv[2])
E = json.loads((ep/"episode.json").read_text()); FPS = E["fps"]; SPB = 60/E["bpm"]; rng = np.random.default_rng(5)

def voice_of(l):
    v = E["voices"][l["who"]]
    if "chant" in l:                       # 掛け声: 2拍ごとに3回
        assert l["say"] == "、".join([l["chant"].strip("！")]*3)
        x = speak(l["chant"], v["speed"], v["tone"]); y = np.zeros(int(4*SPB*SR)+len(x)+2400)
        for i in range(3): k = int(i*2*SPB*SR); y[k:k+len(x)] += x*1.15
        return y, 0.0
    if "notes" not in l: return speak(l["say"], v["speed"], v["tone"]), 0.0
    n = [(a, int(b), float(c)) for a, b, c in (q.split(":") for q in l["notes"].split())]
    kana = "".join(q[0] for q in n if q[0] != "r")
    assert kana == l["say"], f'音符の歌詞 {kana} が say {l["say"]} と違う'
    x, lead = sing(l["say"], n, SPB, v["formant"], v["octave"]); return x*.8, lead

def marks(l, a):
    """字幕の1文字ごとの、色が変わる時刻。"""
    n = len(re.sub(r"[ 、。！？…]", "", l["text"])); o = []
    if "chant" in l: w = n//3; return [round(a+(i//w)*2*SPB, 3) for i in range(n)]
    if "notes" not in l: return None
    pos = 0.0
    for q in l["notes"].split():
        k, _, d = q.split(":")
        if k != "r": o += [round(a+pos*SPB, 3)]*len(k)
        pos += float(d)
    assert len(o) == n, l["text"]; return o

def pluck(m, d=1.2):                      # ウクレレ風の弦
    n = int(SR/hz(m)); b = rng.uniform(-1, 1, n); b = (b+np.roll(b, 1)+np.roll(b, 2))/3; o = np.empty(int(d*SR)); k = 0
    while k < len(o): o[k:k+n] = b[:len(o)-k]; b = .996*(.5*b+.5*np.roll(b, 1)); k += n
    return o*np.minimum(1, (d-np.arange(len(o))/SR)/.1)
def bass(m, d):
    t = np.arange(int(d*SR))/SR; f = hz(m); return (np.sin(2*np.pi*f*t)+.3*np.sin(4*np.pi*f*t))*np.minimum(1, t/.008)*np.exp(-2.2*t)*np.minimum(1, (d-t)/.04)
def kick():
    t = np.arange(int(.22*SR))/SR; return np.sin(2*np.pi*(52*t+4.2*(1-np.exp(-30*t))/1.0))*np.exp(-16*t)
def noise(d, dec, hp):
    n = int(d*SR); X = np.fft.rfft(rng.standard_normal(n)); f = np.fft.rfftfreq(n, 1/SR); X *= 1/(1+(hp/np.maximum(f, 1))**4)/(1+(f/11000)**4)
    x = np.fft.irfft(X, n); return x/np.abs(x).max()*np.exp(-dec*np.arange(n)/SR)*np.minimum(1, np.arange(n)/60)
CH = {"C": (48, [60, 64, 67]), "F": (41, [60, 65, 69]), "G": (43, [59, 62, 67])}

if __name__ == "__main__":
    out.mkdir(parents=True, exist_ok=True)
    scenes = []; allv = []; t = 0.0
    with ProcessPoolExecutor(4) as ex: V = iter(list(ex.map(voice_of, [l for s in E["scenes"] for l in s["lines"]])))
    for s in E["scenes"]:
        d = s["bars"]*4*SPB; lines = []
        for l in s["lines"]:
            x, lead = next(V); a = t+l["beat"]*SPB; on = np.where(np.abs(x) > .012)[0]
            allv.append((a-lead, x, l["who"]))
            lines.append(dict(id=l["id"], who=l["who"], text=l["text"], caption=l.get("caption", True), sung="notes" in l or "chant" in l, beat=round(a, 4), marks=marks(l, a),
                              s=round(a-lead+on[0]/SR, 3), e=round(a-lead+on[-1]/SR, 3)))
        scenes.append(dict(id=s["id"], s=round(t, 4), e=round(t+d, 4), lines=lines)); t += d
    flat = [l for s in scenes for l in s["lines"]]
    for i, l in enumerate(flat): l["capEnd"] = round(min(l["e"]+.6, flat[i+1]["s"]-.12 if i+1 < len(flat) else l["e"]+.8), 3)
    DUR = np.ceil(t*FPS)/FPS; scenes[-1]["e"] = DUR; N = int(DUR*SR)
    voice = np.zeros(N+SR); band = np.zeros(N+SR*3); hop = SR//FPS; env = {w: np.zeros(int(DUR*FPS)+2) for w in E["voices"]}
    def put(b, a, x, g=1.0):
        i = int(max(0, a)*SR); x = x[:len(b)-i]; b[i:i+len(x)] += x*g
    for a, x, w in allv:
        put(voice, a, x)
        for k in range(len(x)//hop):
            f = int(a*FPS)+k
            if 0 <= f < len(env[w]): env[w][f] = max(env[w][f], min(1, np.sqrt(np.mean(x[k*hop:(k+1)*hop]**2))/.17))
    K, CL, SH = kick(), noise(.16, 34, 900), noise(.06, 70, 5000)
    for s, S in zip(E["scenes"], scenes):
        for b, c in enumerate(s["chords"].split()):
            a = S["s"]+b*4*SPB; root, ch = CH[c]; last = s["id"] == "end" and b == s["bars"]-1; soft = s["id"] == "title" and b == 0
            put(band, a, pad(root+12, 4*SPB+.3), .016)
            if last:
                for m in ch+[ch[0]+12]: put(band, a, bell(m+12, 2), .05); put(band, a, pluck(m, 2), .05)
                put(band, a, bass(root, 1.6), .13); continue
            for q in (0, 2): put(band, a+q*SPB, bass(root if q == 0 else root+7, SPB*1.6), .13)
            for q in (1, 2.5, 3):
                for i, m in enumerate(ch): put(band, a+(q*SPB)+i*.012, pluck(m, .7), .05)
            if not soft:
                for q in (0, 2): put(band, a+q*SPB, K, .16)
                for q in (1, 3): put(band, a+q*SPB, CL, .045)
                for q in range(8): put(band, a+q*SPB/2, SH, .016 if q % 2 else .009)
            # 歌のない小節は鉄琴のメロディー
            busy = any(l["s"] < a+3*SPB and l["e"] > a+.3 for l in S["lines"])
            if not busy:
                for q, i in ((0, 0), (.5, 1), (1, 2), (2, 1), (2.5, 2), (3, 0)): put(band, a+q*SPB, bell(ch[i]+12), .05)
        # 動きの音(ぴょん・のっし・ぱた)は歌の拍に合わせる
    g = np.interp(np.arange(N)/SR, np.arange(int(DUR*50))/50, np.convolve([1.0 if any(l["s"]-.05 < i/50 < l["e"] for l in flat) else 0.0 for i in range(int(DUR*50))], np.ones(9)/9, "same"))
    mix = voice[:N]*1.1 + band[:N]*(1.5-.4*g); mix *= np.minimum(1, (DUR-np.arange(N)/SR)/1.2); mix /= max(1, np.abs(mix).max()/.95)
    for name, x in (("mix", mix), ("voice", voice[:N]*.8)):
        with wave.open(str(out/f"{name}.wav"), "wb") as h: h.setnchannels(1); h.setsampwidth(2); h.setframerate(SR); h.writeframes((np.clip(x, -1, 1)*32767).astype("<i2").tobytes())
    (out/"timeline.json").write_text(json.dumps(dict(title=E["title"], fps=FPS, width=E["width"], height=E["height"], duration=DUR, bpm=E["bpm"], spb=SPB, scenes=scenes,
        env={w: [round(float(v), 2) for v in e] for w, e in env.items()}), ensure_ascii=False))
    print(f"song ok: {DUR:.2f}s")
