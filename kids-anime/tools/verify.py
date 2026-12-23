"""完成動画が CLAUDE.md の数値ルールを満たすか調べる。1つでも FAIL なら終了コード 1。"""
import json, re, subprocess, sys
from pathlib import Path
import numpy as np, pyopenjtalk
ep, out, mp4 = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
E = json.loads((ep/"episode.json").read_text()); T = json.loads((out/"timeline.json").read_text())
bad = 0
def check(name, ok, info=""):
    global bad; bad += not ok; print(("PASS" if ok else "FAIL"), name, info)
run = lambda *a: subprocess.run(a, capture_output=True, check=True)
P = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", mp4).stdout)
v = next(s for s in P["streams"] if s["codec_type"] == "video"); a = next(s for s in P["streams"] if s["codec_type"] == "audio")
dur = float(P["format"]["duration"])
check("解像度", (v["width"], v["height"]) == (1920, 1080), f'{v["width"]}x{v["height"]}')
check("fps", v["r_frame_rate"] == "24/1", v["r_frame_rate"])
check("長さ 60-120秒", 60 <= dur <= 120, f"{dur:.2f}s")
check("映像と音の長さの差 0.1秒以内", abs(float(v["duration"])-float(a["duration"])) <= .1, f'{v["duration"]} / {a["duration"]}')
log = run("ffmpeg", "-hide_banner", "-i", mp4, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-").stderr.decode().split("Summary:")[-1]
I = float(re.search(r"I:\s+(-?[\d.]+) LUFS", log)[1]); TP = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", log)[1])
check("音量 -16±1.5 LUFS", abs(I+16) <= 1.5, f"{I}"); check("トゥルーピーク -1 dBTP以下", TP <= -1, f"{TP}")

M = [float(x) for x in re.findall(r" M:\s*(-?[\d.]+)", run("ffmpeg", "-hide_banner", "-i", mp4, "-vn", "-af", "ebur128", "-f", "null", "-").stderr.decode())]
check("瞬間音量の最大 -9 LUFS以下", max(M) <= -9, f"{max(M)}")
# 点滅: 画面を 16x9 マスに分け、各マスの相対輝度が 10% 以上(暗い側 0.8 未満)で上下した回数を数える。
# 画面の 25% 以上のマスで、1秒間に往復(上下1組)が 3 回を超えたら不合格。
raw = run("ffmpeg", "-v", "error", "-i", mp4, "-vf", "scale=64:36:flags=area", "-pix_fmt", "rgb24", "-f", "rawvideo", "-").stdout
F = (np.frombuffer(raw, np.uint8).reshape(-1, 36, 64, 3)/255.0)
L = np.where(F <= .04045, F/12.92, ((F+.055)/1.055)**2.4) @ [.2126, .7152, .0722]
L = L.reshape(len(L), 9, 4, 16, 4).mean((2, 4)).reshape(len(L), -1)
check("フレーム数", len(L) == round(T["duration"]*24), f"{len(L)}")
trans = np.zeros_like(L, bool)
for c in range(L.shape[1]):
    lo = hi = L[0, c]; d = 0
    for i, x in enumerate(L[:, c]):
        if d >= 0: hi = max(hi, x)
        if d <= 0: lo = min(lo, x)
        if d <= 0 and x-lo >= .1 and lo < .8: trans[i, c] = True; d = 1; hi = x
        elif d >= 0 and hi-x >= .1 and x < .8: trans[i, c] = True; d = -1; lo = x
cnt = np.array([(trans[i:i+24].sum(0) > 6).mean() for i in range(len(L)-23)])
check("点滅 1秒3回以内", cnt.max() < .25, f"超過マスの最大割合 {cnt.max():.0%}")
jump = np.abs(np.diff(L.mean(1))).max(); check("画面全体の急な明暗なし(1フレーム10%未満)", jump < .1, f"{jump:.1%}")

lines = [l for s in T["scenes"] for l in s["lines"]]; caps = [l for l in lines if l["caption"]]
check("脚本と timeline の字幕が一致", [l["text"] for s in E["scenes"] for l in s["lines"]] == [l["text"] for l in lines])
ng = [(l["text"], round(l["s"]-l["beat"], 2)) for l in lines if l.get("marks") and not -.1 <= l["s"]-l["beat"] <= .1]; check("歌い出しが拍に合う", not ng, str(ng or ""))
check("声の重なりなし", all(p["e"] <= n["s"] for p, n in zip(lines, lines[1:])))
check("字幕の重なりなし", all(p["capEnd"] <= n["s"]-.05 for p, n in zip(caps, caps[1:])))
ng = [l["text"] for l in caps if re.search(r"[^ぁ-ゖァ-ヶー 、。！？…]", l["text"])]; check("字幕はかなのみ", not ng, str(ng or ""))
ng = [l["text"] for l in caps if len(l["text"]) > 26]; check("字幕26文字以内", not ng, str(ng or ""))
ng = [(l["text"], round(l["capEnd"]-l["s"], 2)) for l in caps if l["capEnd"]-l["s"] < (.7 if len(l["text"].strip("！。")) <= 4 else 1.2)]
check("字幕の表示時間", not ng, str(ng or ""))
# 読み間違い(例: 黄色→オーショク)を見つけるため、字幕と読み上げの読みを比べる。長音と母音の書き分けはそろえる
def yomi(s):
    k = "".join(pyopenjtalk.g2p(w, kana=True) for w in s.split()); k = re.sub(r"[^ァ-ヶー]", "", k)
    k = k.replace("オウ", "オー").replace("ョウ", "ョー").replace("ヲ", "オ"); return re.sub(r"(.)\1", r"\1ー", k)
src = [l for s in E["scenes"] for l in s["lines"]]
ng = [(l["text"], yomi(l["text"]), yomi(l["say"])) for l in src if yomi(l["text"]) != yomi(l["say"])]; check("字幕と読み上げの読みが一致", not ng, str(ng or ""))
call = [i for i, l in enumerate(lines[:-1]) if "いっしょに" in l["text"] or l["text"] in ("いち！", "に！", "さん！")]
check("呼びかけ後の間 0.8秒以上", all(lines[i+1]["s"]-lines[i]["e"] >= .8 for i in call))
ng = [(s["id"], round(s["e"]-s["s"], 1)) for s in T["scenes"] if s["e"]-s["s"] < 3]; check("カット3秒以上", not ng, str(ng or ""))
print("結果:", "すべて PASS" if not bad else f"FAIL {bad} 件"); sys.exit(bool(bad))
