"""動画編集スタジオ（video/editor）のプロジェクトJSONを、ffmpeg で高画質に書き出す。

アプリと同じカット・並べ方・字幕で作り、音量は -14 LUFS にそろえる。
使い方:
    python3 video/tools/render_project.py <元の動画> <プロジェクト.json> [出力.mp4]
出力を省くと video/output/<プロジェクトのファイル名>.mp4 に書き出す。
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASP = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}
FONT = "Noto Sans CJK JP"
BRK = "、。！？!?,. はがをにでともへてやの"


def plain(t):
    return t.replace("【", "").replace("】", "")


def word_ends(t):
    """改行してよい位置（その文字の後で改行できる）。単語の切れ目を調べる"""
    p = plain(t)
    try:
        import pyopenjtalk
        toks = pyopenjtalk.run_frontend(p)
        if sum(len(w["string"]) for w in toks) != len(p):
            raise ValueError
        ok, pos = set(), 0
        for w in toks:
            if pos and w["chain_flag"] != 1 and w["pos"] not in ("記号", "助詞", "助動詞") \
                    and w["pos_group1"] not in ("接尾", "非自立"):
                ok.add(pos - 1)
            pos += len(w["string"])
        return ok
    except Exception:
        return {i for i, ch in enumerate(p) if ch in BRK}


def wrap_lines(text, mx):
    """アプリの wrapLines と同じ折り返し"""
    out = []
    for line in text.replace("\n", "／").split("／"):
        line = line.strip()
        if not line:
            continue
        while len(plain(line)) > mx:
            plen = len(plain(line))
            target = min(mx, -(-plen // -(-plen // mx)))
            cnt, best, best_sc = 0, -1, 1e9
            ends = word_ends(line)
            for i, ch in enumerate(line):
                if ch in "【】":
                    continue
                cnt += 1
                if cnt > mx:
                    break
                sc = abs(cnt - target) - (6 if ch in "、。！？!?" else 0) + (0 if (cnt - 1) in ends else 20)
                need = -(-plen // mx)   # 必要な行数。残りがその行数に収まる位置だけ選ぶ
                if cnt >= 2 and plen - cnt <= mx * (need - 1) and sc < best_sc:
                    best, best_sc = i, sc
            if best < 0:
                break
            head, tail = line[:best + 1], line[best + 1:]
            if tail.startswith("】"):
                head, tail = head + "】", tail[1:]
            if head.count("【") > head.count("】"):
                head, tail = head + "】", "【" + tail
            out.append(head)
            line = tail
        if line:
            out.append(line)
    return out


def ass_color(hexc):
    h = hexc.lstrip("#")
    return f"&H00{h[4:6]}{h[2:4]}{h[0:2]}&".upper()


def ass_line(line, st):
    s = line.replace("{", "｛").replace("}", "｝")
    return s.replace("【", r"{\c" + ass_color(st["em"]) + "}").replace("】", r"{\c" + ass_color(st["fg"]) + "}")


def ts(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def out_caps(segs, caps):
    keeps = [s for s in segs if s["keep"]]

    def to_out(t):
        o = 0.0
        for s in keeps:
            if t >= s["e"]:
                o += s["e"] - s["s"]
            else:
                if t > s["s"]:
                    o += t - s["s"]
                break
        return o

    r = []
    for c in caps:
        a = b = None
        for s in keeps:
            x, y = max(s["s"], c["s"]), min(s["e"], c["e"])
            if y > x:
                if a is None:
                    a = to_out(x)
                b = to_out(y)
        if a is not None and b - a > 0.05 and c["text"].strip():
            r.append((a, b, c["text"]))
    return r


def text_event(text, st, W, H, size, ypct, mx, layer, a, b):
    lines = wrap_lines(text, mx)
    widest = max(len(plain(l)) for l in lines) * size + st["ol"] * 2
    if widest > W * 0.92:
        size = int(size * W * 0.92 / widest)
    body = r"\N".join(ass_line(l, st) for l in lines)
    tags = r"{\an5\pos(%d,%d)\fs%d\bord%d\c%s}" % (W // 2, int(H * ypct / 100), size, st["ol"], ass_color(st["fg"]))
    return f"Dialogue: {layer},{ts(a)},{ts(b)},Default,,0,0,0,,{tags}{body}"


def main():
    src, prj = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    st, segs, caps = prj["style"], prj["segs"], prj["caps"]
    W, H = ASP.get(st.get("asp", "9:16"), (1080, 1920))
    out = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "video" / "output" / f"{prj.get('outName', 'output')}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    keeps = [s for s in segs if s["keep"] and s["e"] - s["s"] > 0.02]
    total = sum(s["e"] - s["s"] for s in keeps)

    probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                       "stream=width,height:stream_side_data=rotation", "-of", "json", str(src)],
                                      capture_output=True, text=True, check=True).stdout)["streams"][0]
    vw, vh = probe["width"], probe["height"]
    rot = next((abs(int(d.get("rotation", 0))) for d in probe.get("side_data_list", []) if "rotation" in d), 0)
    if rot in (90, 270):
        vw, vh = vh, vw
    c = st["crop"]
    sx, sy = int(vw * c["l"]) // 2 * 2, int(vh * c["t"]) // 2 * 2
    sw, sh = max(8, int(vw * (1 - c["l"] - c["r"])) // 2 * 2), max(8, int(vh * (1 - c["t"] - c["b"])) // 2 * 2)
    cover, contain = max(W / sw, H / sh), min(W / sw, H / sh)
    ev = lambda v: max(2, int(round(v / 2)) * 2)

    tmp = Path(tempfile.mkdtemp())
    events = []
    if st.get("title"):
        events.append(text_event(st["title"], st, W, H, int(st["ts"] * W / 1080), st["tp"], max(st["max"], 12), 1, 0, total))
    for a, b, t in out_caps(segs, caps):
        events.append(text_event(t, st, W, H, int(st["fs"] * W / 1080), st["pos"], st["max"], 0, a, b))
    (tmp / "subs.ass").write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{FONT},74,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,8,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(events) + "\n", encoding="utf-8")

    ins, fc = [], []
    for i, s in enumerate(keeps):
        d = s["e"] - s["s"]
        ins += ["-ss", f"{s['s']:.3f}", "-t", f"{d:.3f}", "-i", str(src)]
        fc.append(f"[{i}:v]fps=30,setpts=PTS-STARTPTS[v{i}];[{i}:a]asetpts=PTS-STARTPTS,"
                  f"afade=t=in:d=0.02,afade=t=out:st={max(0, d - 0.03):.3f}:d=0.03[a{i}]")
    n = len(keeps)
    fc.append("".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[cv][ca]")
    base = f"[cv]crop={sw}:{sh}:{sx}:{sy},setsar=1"
    fit = st.get("fit", "blur")
    if fit == "fill":
        k = cover * st.get("zoom", 1)
        dw, dh = ev(sw * k), ev(sh * k)
        x = int((dw - W) / 2 * (1 + st.get("panX", 0)))
        y = int((dh - H) / 2 * (1 + st.get("panY", 0)))
        fc.append(f"{base},scale={dw}:{dh},crop={W}:{H}:{max(0, min(dw - W, x))}:{max(0, min(dh - H, y))}[pv]")
    elif fit == "fit":
        dw, dh = ev(sw * contain), ev(sh * contain)
        fc.append(f"{base},scale={dw}:{dh},pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black[pv]")
    else:
        dw, dh = ev(sw * contain), ev(sh * contain)
        bw, bh = ev(sw * cover), ev(sh * cover)
        fc.append(f"{base},split[f0][b0];[b0]scale={bw}:{bh},crop={W}:{H},scale={ev(W / 20)}:{ev(H / 20)},"
                  f"scale={W}:{H}:flags=bicubic,boxblur=20:2,drawbox=t=fill:color=black@{st.get('dim', 0.35)}[bg];"
                  f"[f0]scale={dw}:{dh}[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2[pv]")
    ass = str(tmp / "subs.ass").replace(":", r"\:")
    fc.append(f"[pv]format=yuv420p,ass='{ass}'[vo]")

    # 音量: 1回目で測り、2回目で -14 LUFS にそろえる
    mix = tmp / "mix.wav"
    afc = ";".join(fc[:-2]) + ";[cv]nullsink"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", afc, "-map", "[ca]", str(mix)], check=True)
    m = subprocess.run(["ffmpeg", "-i", str(mix), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True).stderr
    j = json.loads(m[m.rindex("{"):m.rindex("}") + 1])
    ln = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:"
          f"measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")
    fc.append(f"[ca]{ln},aresample=48000[ao]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", ";".join(fc), "-map", "[vo]", "-map", "[ao]",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-movflags", "+faststart", str(out)], check=True)
    print(f"完成: {out}（{total:.1f}秒・{W}×{H}）")


if __name__ == "__main__":
    main()
