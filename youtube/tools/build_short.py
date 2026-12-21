#!/usr/bin/env python3
"""ショート動画（縦 1080x1920）を1本にまとめる。

使い方:
  python3 youtube/tools/build_short.py youtube/slides/day03 \\
      --audio 音声.mp3 --rec 録画フォルダ --work 作業フォルダ --out 完成.mp4 [--bgm bgm.mp3]

- 編集の指示は youtube/slides/dayXX/short.json（場面・テロップの時間・録画の使う位置）。
- 録画フォルダに short.json の files の名前で録画を置く。まだ無い録画は「仮の枠」になる。
- テロップの時間は音声の秒。最後の場面は音声の終わり + tail まで。
"""
import argparse
import json
import subprocess
from pathlib import Path

import sync_slides as ss

FPS = 30
TOOLS = Path(__file__).resolve().parent
W, H = 1080, 1920
# 録画の場所（1つ／上下2つ）
FULL = [dict(x=60, y=380, w=960, h=940)]
TWO = [dict(x=60, y=380, w=960, h=460), dict(x=60, y=860, w=960, h=460)]


def run(cmd):
    subprocess.run(cmd, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--rec", default=".")
    ap.add_argument("--work", default="work_short")
    ap.add_argument("--out", required=True)
    ap.add_argument("--bgm", help="BGM（make_bgm.py で作ったオリジナル曲など）")
    a = ap.parse_args()
    d = Path(a.dir)
    cfg = json.loads((d / "short.json").read_text())
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    rec = Path(a.rec)
    files = {k: rec / v for k, v in cfg["files"].items()}

    voice = ss.duration(a.audio)
    total = voice + cfg.get("tail", 1.0)
    scenes = cfg["scenes"]

    # ---- 1. 場面をテロップごとの区切り（セグメント）に分ける ----
    segs, states = [], []
    for i, sc in enumerate(scenes):
        s_end = scenes[i + 1]["start"] if i + 1 < len(scenes) else total
        caps = sc.get("captions") or [[sc["start"], ""]]
        for j, (t0, text) in enumerate(caps):
            t0 = max(t0, sc["start"]) if j else sc["start"]
            t1 = caps[j + 1][0] if j + 1 < len(caps) else s_end
            sid = f"s{len(segs):02d}"
            lay = TWO if sc["kind"] == "compare" else FULL if sc["kind"] == "rec" else []
            srcs = sc.get("panels", [])
            panels = []
            for k, box in enumerate(lay):
                p = dict(box)
                src = srcs[k] if k < len(srcs) else {}
                p["chip"] = src.get("chip", "")
                p["chipb"] = bool(src.get("accent"))
                f = files.get(src.get("file", ""))
                if not (f and f.exists()):
                    p["ph"] = src.get("placeholder", "ここに画面録画")
                panels.append(p)
            states.append(dict(id=sid, caption=text, dog=sc.get("dog", "normal"), note=sc.get("note", ""),
                               panels=panels, card=sc.get("card")))
            segs.append(dict(id=sid, t0=t0, t1=t1, sc=sc, panels=panels, srcs=srcs, text=text))

    (work / "states.json").write_text(json.dumps({"title": cfg["title"], "states": states}, ensure_ascii=False))
    run(["node", str(TOOLS / "render_short.js"), str(work / "states.json"), str(work / "ovl"),
         str(TOOLS.parent / "assets" / "dog")])

    # ---- 2. セグメントごとに映像を作る ----
    lst = []
    for sg in segs:
        dur = sg["t1"] - sg["t0"]
        nfr = max(1, round(sg["t1"] * FPS) - round(sg["t0"] * FPS))
        ins = ["-f", "lavfi", "-i", f"color=c=0xF3E6D3:s={W}x{H}:r={FPS}:d={dur + 1:.3f}"]
        g, last, n = [], "0:v", 1
        for k, p in enumerate(sg["panels"]):
            if "ph" in p:
                continue
            src = sg["srcs"][k]
            # 録画のどこから使うか：from（場面の始まりの位置）+ 場面の中で進んだ時間。hold=true は止めた絵
            off = src.get("from", 0.0) + (0 if src.get("hold") else sg["t0"] - sg["sc"]["start"])
            ins += ["-ss", f"{off:.3f}", "-i", str(files[src["file"]])]
            f = f"[{n}:v]"
            if src.get("crop"):
                x, y, w, h = src["crop"]
                f += f"crop={w}:{h}:{x}:{y},"
            ay = {"top": "0", "bottom": "ih-oh"}.get(src.get("align", "center"), "(ih-oh)/2")
            f += (f"scale={p['w']}:{p['h']}:force_original_aspect_ratio=increase,crop={p['w']}:{p['h']}:(iw-ow)/2:{ay},"
                  f"fps={FPS},setsar=1")
            if src.get("hold"):
                f += ",trim=end_frame=1"
            f += f",tpad=stop_mode=clone:stop_duration={dur + 1:.3f}[p{k}]"
            g.append(f)
            g.append(f"[{last}][p{k}]overlay={p['x']}:{p['y']}[b{k}]")
            last, n = f"b{k}", n + 1
        ins += ["-loop", "1", "-i", str(work / "ovl" / f"{sg['id']}.png")]
        g.append(f"[{n}:v]format=rgba[o];[{last}][o]overlay=0:0:format=auto,format=yuv420p[v]")
        out = work / f"{sg['id']}.mp4"
        run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", ";".join(g), "-map", "[v]",
             "-frames:v", str(nfr), "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p",
             "-r", str(FPS), str(out)])
        lst.append(f"file '{out.resolve()}'\n")
    (work / "list.txt").write_text("".join(lst))

    # ---- 3. 音（声 + 最後の余白、BGM） ----
    audio_out = work / "voice.m4a"
    run(["ffmpeg", "-y", "-v", "error", "-i", a.audio, "-af", f"apad,atrim=0:{total:.3f}",
         "-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(audio_out)])
    if a.bgm:
        bc = cfg.get("bgm", {})
        db, fade = bc.get("db", -24), bc.get("fade", 2)
        loops = int(total // ss.duration(a.bgm)) + 1
        mixed = work / "mix.m4a"
        run(["ffmpeg", "-y", "-v", "error", "-i", str(audio_out), "-stream_loop", str(loops), "-i", a.bgm,
             "-filter_complex",
             f"[1:a]atrim=0:{total:.3f},asetpts=PTS-STARTPTS,aformat=sample_rates=44100:channel_layouts=stereo,"
             f"volume={db}dB,afade=t=in:d=0.5,afade=t=out:st={max(0, total - fade):.3f}:d={fade}[bg];"
             f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,asplit[vo][key];"
             f"[bg][key]sidechaincompress=threshold=0.02:ratio=4:attack=80:release=600[duck];"
             f"[vo][duck]amix=inputs=2:duration=longest:normalize=0,atrim=0:{total:.3f}[aout]",
             "-map", "[aout]", "-c:a", "aac", "-b:a", "192k", str(mixed)])
        audio_out = mixed

    # ---- 4. つなげて書き出す ----
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(work / "list.txt"),
         "-i", str(audio_out), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-r", str(FPS), "-c:a", "copy", "-movflags", "+faststart", a.out])

    def ts(t):
        m, s = divmod(t, 60)
        return f"00:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"
    srt = "".join(f"{i + 1}\n{ts(s['t0'])} --> {ts(s['t1'])}\n{s['text']}\n\n"
                  for i, s in enumerate(x for x in segs if x["text"]))
    Path(a.out).with_suffix(".srt").write_text(srt)
    print(f"完成: {a.out}（{total:.1f}秒）")


if __name__ == "__main__":
    main()
