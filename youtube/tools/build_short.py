#!/usr/bin/env python3
"""ショート動画（縦 1080x1920）を1本にまとめる。

使い方:
  python3 youtube/tools/build_short.py youtube/slides/day03 \\
      --audio 音声.mp3 --rec 録画フォルダ --work 作業フォルダ --out 完成.mp4 [--bgm bgm.mp3]

- 編集の指示は youtube/slides/dayXX/short.json（場面・テロップの時間・録画の使う位置）。
- 録画フォルダに short.json の files の名前で録画を置く。まだ無い録画は「仮の枠」になる。
- テロップの時間は音声の秒。最後の場面は音声の終わり + tail まで。
- inserts: [{"at": 音声の秒, "silence": 秒}] で、声の無い間を足して画面を長く見せられる。
  at より後の時間（場面・テロップ・cuts）は、自動で後ろにずれる。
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
    inserts = sorted(cfg.get("inserts", []), key=lambda x: x["at"])
    total = voice + sum(x["silence"] for x in inserts) + cfg.get("tail", 1.0)

    def O(t):
        """音声の秒 → 完成動画の秒（足した間の分だけずらす）"""
        return t + sum(x["silence"] for x in inserts if x["at"] <= t)
    scenes = cfg["scenes"]
    for sc in scenes:
        sc["start"] = O(sc["start"])
        for c in sc.get("captions", []):
            c[0] = O(c[0])
        for p in sc.get("panels", []):
            for c in p.get("cuts", []):
                c["at"] = O(c["at"])

    # ---- 1. 場面を、テロップと録画の切り替え（cuts）ごとの区切り（セグメント）に分ける ----
    # 録画の cuts: [{"at": 音声の秒, "from": 録画の秒, "speed": 速さ, "crop": [...], "align": ...}]
    # at から録画の from 秒目を流す（speed=2 なら2倍速）。cuts が無いときは場面の始まりから from を流す。
    segs, states, caps_all = [], [], []
    for i, sc in enumerate(scenes):
        s_end = scenes[i + 1]["start"] if i + 1 < len(scenes) else total
        caps = sc.get("captions") or [[sc["start"], ""]]
        caps_all += [(max(t, sc["start"]), caps[j + 1][0] if j + 1 < len(caps) else s_end, text)
                     for j, (t, text) in enumerate(caps)]
        srcs = sc.get("panels", [])
        cuts = sorted({sc["start"], *(t for t, _ in caps[1:]),
                       *(c["at"] for p in srcs for c in p.get("cuts", [])[1:])})
        lay = TWO if sc["kind"] == "compare" else FULL if sc["kind"] == "rec" else []
        for j, t0 in enumerate(cuts):
            t1 = cuts[j + 1] if j + 1 < len(cuts) else s_end
            text = [c[1] for c in caps if c[0] <= t0 + 1e-6][-1] if caps[0][0] <= t0 + 1e-6 else caps[0][1]
            sid = f"s{len(segs):02d}"
            panels, use = [], []
            for k, box in enumerate(lay):
                p = dict(box)
                src = srcs[k] if k < len(srcs) else {}
                p["chip"] = src.get("chip", "")
                p["chipb"] = bool(src.get("accent"))
                p["chipr"] = sc["kind"] == "compare"
                f = files.get(src.get("file", ""))
                if not (f and f.exists()):
                    p["ph"] = src.get("placeholder", "ここに画面録画")
                cs = src.get("cuts") or [{"at": sc["start"]}]
                cur = [c for c in cs if c["at"] <= t0 + 1e-6] or cs[:1]
                u = {**src, **cur[-1]}
                u["off"] = u.get("from", 0.0) + (0 if u.get("hold") else (t0 - cur[-1]["at"]) * u.get("speed", 1))
                panels.append(p)
                use.append(u)
            states.append(dict(id=sid, caption=text, dog=sc.get("dog", "normal"), note=sc.get("note", ""),
                               panels=panels, card=sc.get("card")))
            segs.append(dict(id=sid, t0=t0, t1=t1, panels=panels, srcs=use))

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
            off = src["off"]
            ins += ["-ss", f"{off:.3f}", "-i", str(files[src["file"]])]
            f = f"[{n}:v]"
            if src.get("crop"):
                x, y, w, h = src["crop"]
                f += f"crop={w}:{h}:{x}:{y},"
            ay = {"top": "0", "bottom": "ih-oh"}.get(src.get("align", "center"), "(ih-oh)/2")
            f += (f"scale={p['w']}:{p['h']}:force_original_aspect_ratio=increase,crop={p['w']}:{p['h']}:(iw-ow)/2:{ay},"
                  f"setpts=(PTS-STARTPTS)/{src.get('speed', 1)},fps={FPS},setsar=1")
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
    cutp = [0.0] + [x["at"] for x in inserts] + [voice + 10]
    g = [f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,asplit={len(cutp) - 1}" +
         "".join(f"[a{i}]" for i in range(len(cutp) - 1))]
    parts = []
    for i in range(len(cutp) - 1):
        g.append(f"[a{i}]atrim={cutp[i]:.3f}:{cutp[i + 1]:.3f},asetpts=PTS-STARTPTS[p{i}]")
        parts.append(f"[p{i}]")
        if i < len(inserts):
            g.append(f"anullsrc=r=44100:cl=stereo,atrim=0:{inserts[i]['silence']:.3f}[z{i}]")
            parts.append(f"[z{i}]")
    g.append("".join(parts) + f"concat=n={len(parts)}:v=0:a=1,apad,atrim=0:{total:.3f}[aout]")
    run(["ffmpeg", "-y", "-v", "error", "-i", a.audio, "-filter_complex", ";".join(g), "-map", "[aout]",
         "-c:a", "aac", "-b:a", "192k", str(audio_out)])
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
    srt = "".join(f"{i + 1}\n{ts(a0)} --> {ts(a1)}\n{tx}\n\n"
                  for i, (a0, a1, tx) in enumerate(c for c in caps_all if c[2]))
    Path(a.out).with_suffix(".srt").write_text(srt)
    print(f"完成: {a.out}（{total:.1f}秒）")


if __name__ == "__main__":
    main()
