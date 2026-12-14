"""台本（script.json）から解説動画を作る。

ナレーション（合成音声）・スライド・字幕・BGM を作り、1本の MP4 にまとめる。
使い方:
    python3 video/tools/build_explainer.py <script.json> <出力ファイル名（拡張子なし）>
例:
    python3 video/tools/build_explainer.py video/work/20261214_youtube_生成AI入門/script.json \
        20261214_youtube_生成AI入門_v1
"""
import html
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pyopenjtalk

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
SR = 48000
W, H = 1920, 1080
SPEED = 1.15          # 話す速さ
PAUSE = {"。": 0.45, "？": 0.45, "！": 0.45, "、": 0.18}
SCENE_HEAD = 0.5      # 場面の最初の間（秒）
SCENE_TAIL = 0.7      # 場面の最後の間（秒）
LINE_MAX = 16         # 字幕1行の最大文字数
FONT = "Noto Sans CJK JP"


# ---------- ナレーション ----------
def speech_text(text, reading):
    t = plain(text)
    for k in sorted(reading, key=len, reverse=True):
        t = t.replace(k, reading[k])
    return t


def tts(text):
    x, sr = pyopenjtalk.tts(text, speed=SPEED)
    assert sr == SR
    return x.astype(np.float32)


def silence(sec):
    return np.zeros(int(SR * sec), dtype=np.float32)


# ---------- 字幕 ----------
def plain(t):
    return t.replace("【", "").replace("】", "").replace("／", "")


def emphasis_mask(t):
    """【】で囲んだ文字の位置を返す（括弧は除いた文字列基準）"""
    mask, on = [], False
    for ch in t:
        if ch == "【":
            on = True
        elif ch == "】":
            on = False
        elif ch != "／":
            mask.append(on)
    return mask


BREAK_AFTER = "、。はがをにでともへてや"


def word_starts(s):
    """改行してよい位置（文節の頭）。形態素解析で調べ、合わなければ文字の種類で代用する"""
    toks = pyopenjtalk.run_frontend(s)
    if sum(len(w["string"]) for w in toks) != len(s):
        return {i for i in range(1, len(s)) if s[i - 1] in BREAK_AFTER}
    starts, pos = set(), 0
    for w in toks:
        if pos and w["chain_flag"] != 1 and w["pos"] not in ("記号", "助詞", "助動詞") \
                and w["pos_group1"] not in ("接尾", "非自立"):
            starts.add(pos)
        pos += len(w["string"])
    return starts


def best_break(s, lo, hi):
    """s を2行に分ける位置（文節の切れ目だけ。「、」の後を優先し、真ん中寄り）"""
    ok = word_starts(s)
    best, score = None, 1e9
    for i in range(max(lo, 1), min(hi, len(s) - 1) + 1):
        if i not in ok or len(s[:i]) > LINE_MAX or len(s[i:]) > LINE_MAX:
            continue
        sc = abs(i - len(s) / 2) - (8 if s[i - 1] == "、" else 0)
        if sc < score:
            best, score = i, sc
    return best


def split_caption(t):
    """1つの字幕を 16文字×2行 以内に収める。長すぎる場合は複数の字幕に分ける。"""
    p = plain(t)
    if len(p) <= LINE_MAX or "／" in t:   # ／ は台本で指定した改行位置
        return [t]
    # 2行に分けると言葉の途中で切れる場合は、「、」で別の字幕に分ける
    if len(p) <= LINE_MAX * 2 and best_break(p, 1, len(p) - 1):
        return [t]
    commas = [k + 1 for k, ch in enumerate(p[:-1]) if ch == "、"]
    if commas:
        cut = min(commas, key=lambda k: abs(k - len(p) / 2))
        mask = emphasis_mask(t)
        return split_caption(rebuild(p[:cut], mask[:cut])) + split_caption(rebuild(p[cut:], mask[cut:]))
    if len(p) <= LINE_MAX * 2:
        return [t]
    # 2つの字幕に分ける（、の位置を優先）
    cut = best_break(p, 1, len(p) - 1) or len(p) // 2
    mask = emphasis_mask(t)
    return [rebuild(p[:cut], mask[:cut]), rebuild(p[cut:], mask[cut:])]


def rebuild(p, mask):
    out, on = "", False
    for ch, m in zip(p, mask):
        if m and not on:
            out += "【"
        if not m and on:
            out += "】"
        on = m
        out += ch
    return out + ("】" if on else "")


def caption_lines(t):
    p = plain(t)
    mask = emphasis_mask(t)
    if "／" in t:
        i = len(plain(t.split("／")[0]))
    elif len(p) <= LINE_MAX:
        return [(p, mask)]
    else:
        i = None
    i = i or best_break(p, 1, len(p) - 1) or LINE_MAX
    return [(p[:i], mask[:i]), (p[i:], mask[i:])]


def ass_text(t):
    parts = []
    for line, mask in caption_lines(t):
        s, on = "", False
        for ch, m in zip(line, mask):
            if m != on:
                s += r"{\c&H00D7FF&}" if m else r"{\c&HFFFFFF&}"
                on = m
            s += ch
        if on:
            s += r"{\c&HFFFFFF&}"
        parts.append(s)
    return r"\N".join(parts)


def ts_ass(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ts_srt(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


ASS_HEAD = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{FONT},62,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,2,0,1,6,2,2,80,80,46,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


# ---------- スライド ----------
CSS = f"""
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:{W}px;height:{H}px;overflow:hidden;font-family:'{FONT}',sans-serif;color:#f8fafc;
 background:radial-gradient(1200px 700px at 85% -10%,#1e3a8a 0%,transparent 60%),
 radial-gradient(900px 600px at -10% 110%,#134e4a 0%,transparent 55%),#0b1222}}
.bar{{position:absolute;top:0;left:0;height:10px;background:linear-gradient(90deg,#fbbf24,#f97316)}}
.brand{{position:absolute;top:44px;right:90px;font-size:26px;color:#94a3b8;letter-spacing:.1em}}
.head{{position:absolute;top:70px;left:110px;display:flex;align-items:center;gap:30px}}
.num{{font-size:30px;font-weight:700;color:#0b1222;background:#fbbf24;border-radius:14px;padding:8px 18px}}
h1{{font-size:76px;font-weight:900;letter-spacing:.02em}}
.body{{position:absolute;top:230px;left:110px;right:110px;bottom:250px}}
.hid{{opacity:.16}}
.card{{background:rgba(255,255,255,.06);border:2px solid rgba(255,255,255,.10);border-radius:28px}}
.card.now{{border-color:#fbbf24;box-shadow:0 0 0 4px rgba(251,191,36,.18)}}
.y{{color:#fbbf24}} .m{{color:#94a3b8}}
"""


def esc(s):
    return html.escape(s).replace("&lt;br&gt;", "<br>")


def rv(k, step):
    """k 番目の要素を表示するか（step 以下なら表示、ちょうど今なら強調）"""
    if step < k:
        return "r hid"
    return "r now" if step == k else "r"


def slide_html(sl, step, idx, total, brand):
    t = sl["type"]
    head = ""
    if t != "cover":
        num = f'<div class="num">{sl["num"]}</div>' if "num" in sl else ""
        head = f'<div class="head">{num}<h1>{esc(sl["title"])}</h1></div>'
    b = ""
    if t == "cover":
        b = f"""<div style="position:absolute;left:150px;top:150px">
          <div style="font-size:40px;color:#fbbf24;font-weight:700;letter-spacing:.15em">{esc(sl['kicker'])}</div>
          <div style="font-size:150px;font-weight:900;line-height:1.15;margin-top:30px">{esc(sl['title'])}</div>
          <div style="font-size:46px;color:#cbd5e1;margin-top:40px">{esc(sl['sub'])}</div></div>
          <div style="position:absolute;right:150px;top:200px;width:420px;height:420px;border-radius:50%;
            background:conic-gradient(from 200deg,#fbbf24,#f97316,#38bdf8,#22c55e,#fbbf24);opacity:.9;filter:blur(2px)"></div>
          <div style="position:absolute;right:210px;top:260px;width:300px;height:300px;border-radius:50%;background:#0b1222;
            display:flex;align-items:center;justify-content:center;font-size:110px;font-weight:900">AI</div>"""
    elif t == "compare":
        def side(d, k, accent):
            return f"""<div class="card {rv(k, step)}" style="flex:1;padding:50px 56px">
              <div style="font-size:36px;color:{accent};font-weight:700">{esc(d['label'])}</div>
              <div style="font-size:68px;font-weight:900;margin:22px 0 30px">{esc(d['main'])}</div>
              <div style="font-size:38px;line-height:1.7;color:#cbd5e1">{esc(d['ex'])}</div></div>"""
        b = f"""<div style="display:flex;gap:60px;align-items:stretch;height:100%">{side(sl['left'], 1, '#94a3b8')}
          <div class="{rv(2, step)}" style="align-self:center;font-size:80px;color:#fbbf24">→</div>
          {side(sl['right'], 2, '#fbbf24')}</div>"""
    elif t == "grid":
        cells = "".join(f"""<div class="card {rv(k, step)}" style="padding:34px 40px;display:flex;gap:30px;align-items:center">
            <div style="font-size:76px">{ic}</div><div><div style="font-size:50px;font-weight:900">{esc(n)}</div>
            <div style="font-size:30px;color:#cbd5e1;margin-top:8px">{esc(d)}</div></div></div>"""
                        for k, (ic, n, d) in enumerate(sl["items"], 1))
        b = f'<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:34px;height:100%">{cells}</div>'
    elif t == "flow":
        boxes = []
        for k, (n, d) in enumerate(sl["steps"], 1):
            arrow = "" if k == len(sl["steps"]) else f'<div class="{rv(k + 1, step)}" style="font-size:70px;color:#fbbf24;align-self:center">▶</div>'
            boxes.append(f"""<div class="card {rv(k, step)}" style="flex:1;padding:44px 40px">
              <div style="font-size:34px;color:#fbbf24;font-weight:700">STEP {k}</div>
              <div style="font-size:52px;font-weight:900;margin:18px 0 22px">{esc(n)}</div>
              <div style="font-size:32px;line-height:1.6;color:#cbd5e1">{esc(d)}</div></div>{arrow}""")
        b = f"""<div style="display:flex;gap:26px;height:430px">{''.join(boxes)}</div>
          <div class="{rv(len(sl['steps']) + 1, step)}" style="margin-top:44px;font-size:40px;text-align:center">
          {esc(sl['note']).replace('大規模言語モデル（LLM）', '<span class=y>大規模言語モデル（LLM）</span>')}</div>"""
    elif t == "cards":
        cs = "".join(f"""<div class="card {rv(k, step)}" style="flex:1;padding:50px 46px">
            <div style="font-size:70px;font-weight:900">{esc(n)}</div>
            <div style="font-size:32px;color:#fbbf24;margin:10px 0 30px">{esc(co)}</div>
            <div style="font-size:36px;line-height:1.6;color:#cbd5e1">{esc(d)}</div></div>"""
                     for k, (n, co, d) in enumerate(sl["items"], 1))
        b = f"""<div style="display:flex;gap:40px;height:440px">{cs}</div>
          <div class="{rv(len(sl['items']) + 1, step)}" style="margin-top:40px;font-size:40px;text-align:center">{esc(sl['note'])}</div>"""
    elif t in ("list", "warn"):
        mark = "⚠" if t == "warn" else None
        rows = "".join(f"""<div class="card {rv(k, step)}" style="display:flex;align-items:center;gap:44px;padding:{'34px' if t == 'list' else '28px'} 50px">
            <div style="min-width:{'190px' if t == 'list' else '90px'};font-size:{'52px' if t == 'list' else '60px'};font-weight:900;color:#fbbf24">{mark or esc(n)}</div>
            <div>{'' if t == 'list' else f'<div style="font-size:50px;font-weight:900;margin-bottom:10px">{esc(n)}</div>'}
            <div style="font-size:{'42px' if t == 'list' else '36px'};color:{'#f8fafc' if t == 'list' else '#cbd5e1'}">{esc(d)}</div></div></div>"""
                       for k, (n, d) in enumerate(sl["items"], 1))
        b = f'<div style="display:flex;flex-direction:column;gap:26px">{rows}</div>'
    elif t == "tips":
        order = [1, 2, 4]  # 3つ目のコツは、例のあとに出す
        cs = "".join(f"""<div class="card {rv(order[i], step)}" style="flex:1;padding:40px 44px">
            <div style="font-size:34px;color:#fbbf24;font-weight:700">コツ {i + 1}</div>
            <div style="font-size:54px;font-weight:900;margin:14px 0 20px">{esc(n)}</div>
            <div style="font-size:32px;line-height:1.6;color:#cbd5e1">{esc(d)}</div></div>"""
                     for i, (n, d) in enumerate(sl["items"]))
        b = f"""<div style="display:flex;gap:36px;height:360px">{cs}</div>
          <div class="card {rv(3, step)}" style="margin-top:40px;padding:34px 46px;font-size:38px;line-height:1.6;
            background:rgba(251,191,36,.10)">{esc(sl['example'])}</div>"""
    elif t == "summary":
        rows = "".join(f"""<div class="{rv(k, step)}" style="font-size:46px;padding:16px 0;display:flex;gap:28px">
            <span class="y" style="font-weight:900">✓</span>{esc(s)}</div>""" for k, s in enumerate(sl["items"], 1))
        b = f"""<div style="display:flex;gap:60px"><div style="flex:1">{rows}</div></div>
          <div class="{rv(len(sl['items']) + 1, step)}" style="position:absolute;right:0;bottom:0;font-size:44px;font-weight:900;
            color:#0b1222;background:#fbbf24;border-radius:20px;padding:22px 40px">{esc(sl['cta'])}</div>"""
    prog = f'<div class="bar" style="width:{W * idx / total:.0f}px"></div>'
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head>
<body>{prog}<div class="brand">{esc(brand)}</div>{head}<div class="body">{b}</div></body></html>"""


# ---------- BGM（自作のやわらかい和音。著作権の心配なし） ----------
def make_bgm(sec):
    t = np.arange(int(SR * sec)) / SR
    chords = [[57, 60, 64, 67], [53, 57, 60, 64], [55, 59, 62, 67], [52, 55, 59, 64]]  # Am7 Fmaj7 G Em7
    bar = 4.0
    out = np.zeros_like(t)
    for i in range(int(np.ceil(sec / bar))):
        a, e = int(i * bar * SR), min(int((i + 1) * bar * SR + SR), len(t))
        seg = t[a:e] - i * bar
        env = np.minimum(1, seg / 1.2) * np.clip((bar + 1 - seg) / 1.2, 0, 1)
        for n in chords[i % 4]:
            f = 440 * 2 ** ((n - 69) / 12)
            out[a:e] += env * (np.sin(2 * np.pi * f * seg) + 0.25 * np.sin(2 * np.pi * 2 * f * seg)) / 4
    fade = np.minimum(1, np.minimum(t / 2, (sec - t) / 3))
    return (out * fade * 0.3).astype(np.float32)


def write_wav(path, x):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def run(cmd):
    subprocess.run(cmd, check=True, capture_output=True)


def main():
    script_path = Path(sys.argv[1]).resolve()
    out_name = sys.argv[2]
    work = script_path.parent
    build = work / "build"
    (build / "slides").mkdir(parents=True, exist_ok=True)
    out_dir = ROOT / "video" / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    sc = json.loads(script_path.read_text(encoding="utf-8"))
    reading = sc.get("reading", {})

    voice, caps, shots = [], [], []   # shots: (画像, 開始秒)
    now = 0.0
    total = len(sc["scenes"])
    for si, scene in enumerate(sc["scenes"]):
        voice.append(silence(SCENE_HEAD))
        steps_seen = {0: now}
        now += SCENE_HEAD
        for line in scene["lines"]:
            if isinstance(line, str):
                line = {"t": line}
            if "step" in line:
                steps_seen[line["step"]] = now
            x = tts(speech_text(line["t"], reading)) / 32768.0
            dur = len(x) / SR
            chunks = split_caption(line["t"])
            lens = [len(plain(c)) for c in chunks]
            st = now
            for c, n in zip(chunks, lens):
                d = dur * n / sum(lens)
                caps.append((st, st + d, c))
                st += d
            gap = PAUSE.get(plain(line["t"])[-1], 0.25)
            voice += [x, silence(gap)]
            now += dur + gap
        voice.append(silence(SCENE_TAIL))
        now += SCENE_TAIL
        for step, start in sorted(steps_seen.items()):
            name = f"s{si:02d}_{step:02d}"
            (build / "slides" / f"{name}.html").write_text(
                slide_html(scene["slide"], step, si + 1, total, sc["title"]), encoding="utf-8")
            shots.append((build / "slides" / f"{name}.png", start))
    length = now
    print(f"長さ: {int(length // 60)}分{length % 60:.0f}秒 / 字幕 {len(caps)}件 / スライド {len(shots)}枚")

    # 字幕（ASS は焼き込み用、SRT は配布用）
    ass = ASS_HEAD + "".join(
        f"Dialogue: 0,{ts_ass(a)},{ts_ass(b)},Default,,0,0,0,,{ass_text(t)}\n" for a, b, t in caps)
    (work / "subtitles.ass").write_text(ass, encoding="utf-8")
    srt = "".join(f"{i}\n{ts_srt(a)} --> {ts_srt(b)}\n{chr(10).join(l for l, _ in caption_lines(t))}\n\n"
                  for i, (a, b, t) in enumerate(caps, 1))
    (work / "subtitles.srt").write_text(srt, encoding="utf-8")
    (out_dir / f"{out_name}.srt").write_text(srt, encoding="utf-8")

    # 音声
    v = np.concatenate(voice)
    write_wav(build / "voice.wav", v)
    write_wav(build / "bgm.wav", make_bgm(len(v) / SR))

    # スライド画像
    subprocess.run(["node", str(TOOLS / "slides.js"), str(build)], check=True)

    # 映像の並び（concat 用リスト）
    lines = []
    for i, (img, st) in enumerate(shots):
        end = shots[i + 1][1] if i + 1 < len(shots) else length
        lines += [f"file '{img}'", f"duration {end - st:.3f}"]
    lines.append(f"file '{shots[-1][0]}'")
    (build / "shots.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 音: 声 -16 LUFS、BGM はその 20dB 下 → 全体を -14 LUFS にそろえる
    run(["ffmpeg", "-y", "-i", str(build / "voice.wav"), "-i", str(build / "bgm.wav"), "-filter_complex",
         "[0]loudnorm=I=-16:TP=-2:LRA=11[v];[1]loudnorm=I=-36:TP=-9:LRA=11[m];"
         "[v][m]amix=inputs=2:duration=first:normalize=0,aresample=48000[a]",
         "-map", "[a]", "-ar", "48000", str(build / "mix.wav")])
    m = subprocess.run(["ffmpeg", "-i", str(build / "mix.wav"), "-af",
                        "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    j = json.loads(m[m.rindex("{"):m.rindex("}") + 1])
    norm = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:"
            f"measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")

    out = out_dir / f"{out_name}.mp4"
    ass_path = str(work / "subtitles.ass").replace(":", r"\:").replace("'", r"\'")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(build / "shots.txt"), "-i", str(build / "mix.wav"),
         "-vf", f"fps=30,format=yuv420p,ass='{ass_path}'",
         "-af", norm + ",aresample=48000",
         "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-tune", "stillimage",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", "-shortest", str(out)])
    print(f"完成: {out}")


if __name__ == "__main__":
    main()
