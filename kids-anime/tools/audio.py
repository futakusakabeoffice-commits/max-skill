"""脚本から声・音楽・効果音を合成し、timeline.json と mix.wav を書き出す。"""
import json, sys, wave
from pathlib import Path
import numpy as np, pyopenjtalk
SR = 48000
ep, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
E = json.loads((ep/"episode.json").read_text()); FPS = E["fps"]

def speak(line):
    v = E["voices"][line["who"]]
    x, sr = pyopenjtalk.tts(line["say"], speed=v["speed"], half_tone=v["tone"])
    assert sr == SR
    x = x / 32768.0
    on = np.where(np.abs(x) > 0.01)[0]
    x = x[max(0, on[0]-1200): on[-1]+3600]
    n = 400; x[:n] *= np.linspace(0, 1, n); x[-2400:] *= np.linspace(1, 0, 2400)
    return x * 0.13 / np.sqrt(np.mean(x[np.abs(x) > 0.01]**2))

t = 0.0; scenes = []; clips = []; cue = {}
for s in E["scenes"]:
    a = t; t += s["lead"]; lines = []
    for i, l in enumerate(s["lines"]):
        x = speak(l); d = len(x)/SR
        clips.append((t, x, l["who"]))
        gap = l.get("gap", 0) if i < len(s["lines"])-1 else s["tail"]
        cue[l["id"]] = t
        # 字幕は声のあとも少し残す(次の字幕とは重ねない)
        lines.append(dict(id=l["id"], who=l["who"], text=l["text"], caption=l.get("caption", True),
                          s=round(t, 3), e=round(t+d, 3), capEnd=round(t+d+min(gap*0.8, 0.8), 3)))
        t += d + gap
    scenes.append(dict(id=s["id"], s=round(a, 3), e=round(t, 3), lines=lines))
DUR = np.ceil(t*FPS)/FPS; N = int(DUR*SR); SC = {s["id"]: s for s in scenes}
scenes[-1]["e"] = DUR

voice = np.zeros(N); env = {w: np.zeros(int(DUR*FPS)+1) for w in E["voices"]}
hop = SR//FPS
for a, x, w in clips:
    i = int(a*SR); voice[i:i+len(x)] += x
    for k in range(len(x)//hop):
        f = int(a*FPS)+k
        if f < len(env[w]): env[w][f] = min(1, np.sqrt(np.mean(x[k*hop:(k+1)*hop]**2))/0.17)

rng = np.random.default_rng(7)
music = np.zeros(N+SR*4); sfx = np.zeros(N+SR*4)
hz = lambda m: 440*2**((m-69)/12)
def put(buf, a, x, g=1.0):
    i = int(a*SR)
    if i < 0 or i >= len(buf): return
    x = x[:len(buf)-i]; buf[i:i+len(x)] += x*g
def bell(m, d=1.6):
    n = np.arange(int(d*SR))/SR; f = hz(m)
    x = np.sin(2*np.pi*f*n)*np.exp(-3*n) + .35*np.sin(4*np.pi*f*n)*np.exp(-5*n) + .12*np.sin(2*np.pi*4.02*f*n)*np.exp(-11*n)
    return x*np.minimum(1, n/0.004)*np.minimum(1, (d-n)/0.05)
def pad(m, d):
    n = np.arange(int(d*SR))/SR; f = hz(m)
    x = np.sin(2*np.pi*f*n)+.5*np.sin(2*np.pi*f*1.003*n)+.2*np.sin(4*np.pi*f*n)
    return x*np.minimum(1, n/0.5)*np.minimum(1, (d-n)/0.5)
# 音楽: オリジナルの 4 小節進行を場面で弾き分ける
beat = 60/92; bar = 4*beat
prog = {"calm":[(48,[60,64,67]),(45,[57,60,64]),(41,[57,60,65]),(43,[59,62,67])],
        "sad":[(45,[57,60,64]),(41,[57,60,65]),(48,[60,64,67]),(43,[59,62,67])]}
mel = [[76,None,79,None,84,None,79,None],[76,None,72,None,76,None,None,None],
       [77,None,81,None,79,None,77,None],[74,None,79,None,None,None,None,None]]
k = 0; a = 0.0
while a < DUR:
    sc = next((s["id"] for s in scenes if s["s"] <= a+0.1 < s["e"]), "end")
    base, ch = prog["sad" if sc == "meet" else "calm"][k % 4]
    put(music, a, pad(base, bar+.5), .05)
    for m in ch: put(music, a, pad(m, bar+.5), .018)
    arp = [ch[0], ch[1], ch[2], ch[1]]*2
    for i, m in enumerate(arp): put(music, a+i*beat/2, bell(m), .035)
    if sc in ("title", "sky", "bloom", "rainbow", "end"):
        for i, m in enumerate(mel[k % 4]):
            if m: put(music, a+i*beat/2, bell(m, 2), .05)
    a += bar; k += 1
# 効果音
def drop(f0=900):
    n = np.arange(int(.22*SR))/SR
    return np.sin(2*np.pi*(f0*n+1800*n*n))*np.exp(-18*n)*np.minimum(1, n/.003)
DROP = 0.62  # しずくが落ちるまでの秒数(anim.js と共有)
for i, c in enumerate(("c1", "c2", "c3")): put(sfx, cue[c]+0.15+DROP, drop(760+i*140), .22)
r = SC["rain"]; d = r["e"]-r["s"]; n = np.arange(int(d*SR))/SR
w = np.fft.rfft(rng.standard_normal(len(n))); f = np.fft.rfftfreq(len(n), 1/SR)
w *= (f > 500)/(1+(f/2600)**2); x = np.fft.irfft(w, len(n)); x /= np.abs(x).max()
put(sfx, r["s"], x*np.minimum(1, n/1.2)*np.minimum(1, (d-n)/1.0), .10)
for i, m in enumerate((72, 76, 79, 84, 88)): put(sfx, cue["b1"]-.35+i*.09, bell(m, 2), .07)
for i, m in enumerate((72, 74, 76, 77, 79, 81, 83)): put(sfx, cue[f"w{i+1}"], bell(m, 1.8), .09)
# 声のあいだは音楽を下げる
g = np.interp(np.arange(N)/SR, np.arange(int(DUR*50))/50,
    np.convolve([1.0 if any(c[0]-.1 < i/50 < c[0]+len(c[1])/SR+.1 for c in clips) else 0.0 for i in range(int(DUR*50))], np.ones(15)/15, "same"))
mix = voice + music[:N]*(1.15-.6*g) + sfx[:N]
mix *= np.minimum(1, (DUR-np.arange(N)/SR)/1.8)
mix /= max(1, np.abs(mix).max()/.95)
with wave.open(str(out/"mix.wav"), "wb") as h:
    h.setnchannels(1); h.setsampwidth(2); h.setframerate(SR); h.writeframes((mix*32767).astype("<i2").tobytes())
(out/"timeline.json").write_text(json.dumps(dict(title=E["title"], fps=FPS, width=E["width"], height=E["height"], duration=DUR,
    drop=DROP, scenes=scenes, env={w: [round(float(v), 2) for v in e] for w, e in env.items()}), ensure_ascii=False))
print(f"audio ok: {DUR:.2f}s")
