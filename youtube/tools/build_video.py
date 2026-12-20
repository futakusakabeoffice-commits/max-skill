#!/usr/bin/env python3
"""スライド・画面録画・音声・テロップ・犬のワイプを1本の動画にまとめる。

使い方:
  python3 youtube/tools/build_video.py youtube/slides/day01 \\
      --audio 音声.mp3 --extra 追加ナレーション.mp3 --rec 録画フォルダ --work 作業フォルダ --out 完成.mp4

- 録画フォルダには rec1.mp4 〜 rec4.mp4 を置く（edit.json の recordings の名前）。
- 編集の指示は youtube/slides/dayXX/edit.json、スライドの出し方は timing.json。
- 読み上げ原稿は youtube/slides/dayXX/tts-dayXX.txt。
"""
import argparse
import csv
import json
import re
import subprocess
from pathlib import Path

import sync_slides as ss

FPS = 30
TOOLS = Path(__file__).resolve().parent


def run(cmd):
    subprocess.run(cmd, check=True)


def sentences(audio, text):
    """文ごとの始まりと終わりの時間を出す（sync_slides.align_sentences）。"""
    return [{"seg": u["seg"], "start": u["start"], "end": u["end"], "text": u["text"]}
            for u in ss.align_sentences(audio, text)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slide_dir")
    ap.add_argument("--audio", required=True)
    ap.add_argument("--bgm", help="BGM（利用許可のあるもの）。edit.json の bgm で音量を決める")
    ap.add_argument("--extra")
    ap.add_argument("--rec", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    sd, work = Path(a.slide_dir), Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    edit = json.loads((sd / "edit.json").read_text())
    tts = next(sd.glob("tts-*.txt")).read_text()
    P = edit["panel"]

    # ---- 1. 音声（間を足す・追加ナレーションを入れる） ----
    inserts = sorted(edit["inserts"], key=lambda x: x["at"])
    extra_len = ss.duration(a.extra) if a.extra else 0.0

    def ins_len(i):
        return i["silence"] + (extra_len + i.get("after", 0) if i.get("audio") else 0)

    def O(t, plus=0.0, start=False):
        # 区切りちょうどで始まるもの（スライド・文）は、足した間のあとに置く
        return t + sum(ins_len(i) for i in inserts if i["at"] < t or (start and i["at"] <= t + 0.005)) + plus

    main_len = ss.duration(a.audio)
    total = O(main_len) + edit.get("tail_hold", 0)
    parts, labels, k, prev = [], [], 0, 0.0
    fc = ["[0:a]asplit=%d%s" % (len(inserts) + 1, "".join(f"[a{j}]" for j in range(len(inserts) + 1)))]
    for ii, i in enumerate(inserts):
        fc.append(f"[a{ii}]atrim={prev}:{i['at']},asetpts=PTS-STARTPTS[m{k}]"); labels.append(f"[m{k}]"); k += 1
        fc.append(f"anullsrc=r=44100:cl=mono,atrim=0:{i['silence']}[s{k}]"); labels.append(f"[s{k}]"); k += 1
        if i.get("audio"):
            fc.append("[1:a]asetpts=PTS-STARTPTS[x]"); labels.append("[x]")
            fc.append(f"anullsrc=r=44100:cl=mono,atrim=0:{i['after']}[s{k}]"); labels.append(f"[s{k}]"); k += 1
        prev = i["at"]
    fc.append(f"[a{len(inserts)}]atrim={prev},asetpts=PTS-STARTPTS[m{k}]"); labels.append(f"[m{k}]"); k += 1
    fc.append(f"anullsrc=r=44100:cl=mono,atrim=0:{edit.get('tail_hold', 0) or 0.01}[s{k}]"); labels.append(f"[s{k}]")
    norm = []
    for j, l in enumerate(labels):
        fc.append(f"{l}aformat=sample_rates=44100:channel_layouts=mono[n{j}]"); norm.append(f"[n{j}]")
    fc.append("".join(norm) + f"concat=n={len(norm)}:v=0:a=1[aout]")
    audio_out = work / "audio.m4a"
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", a.audio] + (["-i", a.extra] if a.extra else []) + [
        "-filter_complex", ";".join(fc), "-map", "[aout]", "-c:a", "aac", "-b:a", "192k", str(audio_out)]
    run(cmd)

    # ---- 2. テロップの文と時間 ----
    sents = sentences(a.audio, tts)
    for s in sents:
        s["o0"], s["o1"] = O(s["start"], start=True), O(s["end"])
    ex_ins = next((i for i in inserts if i.get("audio")), None)
    if ex_ins and a.extra:
        base = O(ex_ins["at"]) + ex_ins["silence"]
        for s in sentences(a.extra, ex_ins["text"]):
            sents.append({"seg": "extra", "text": s["text"], "o0": base + s["start"], "o1": base + s["end"]})
    sents.sort(key=lambda s: s["o0"])

    # ---- 3. スライドの区間 ----
    rows = list(csv.DictReader(open(sd / "timing.csv")))
    slides = []
    for r in rows:
        slides.append({"id": r["スライド"], "png": sd / "png" / r["画像"],
                       "o0": O(float(r["開始(秒)"]), start=True), "o1": O(float(r["終了(秒)"]))})
    for s0, s1 in zip(slides, slides[1:]):
        s0["o1"] = s1["o0"]  # すき間を作らない
    slides[-1]["o1"] = total

    def slide_at(t):
        for s in slides:
            if s["o0"] <= t < s["o1"]:
                return s
        return slides[-1]

    # ---- 4. 下の層：スライドと画面録画（1600×900） ----
    segdir = work / "seg"
    segdir.mkdir(exist_ok=True)
    seglist = []
    for n, s in enumerate(slides):
        f0, f1 = round(s["o0"] * FPS), round(s["o1"] * FPS)
        out = segdir / f"{n:03d}.mp4"
        rec = edit["recordings"].get(s["id"])
        enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-pix_fmt", "yuv420p", "-r", str(FPS),
               "-frames:v", str(f1 - f0), str(out)]
        if not rec:
            run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(FPS), "-i", str(s["png"]),
                 "-vf", f"scale={P['w']}:{P['h']}:flags=lanczos"] + enc)
        else:
            files = []
            for p in rec["pieces"]:
                f = p.get("file", rec["file"])
                if f not in files:
                    files.append(f)
            parts, t = [], s["o0"]
            for j, p in enumerate(rec["pieces"]):
                end = O(p["end"], p.get("plus", 0)) if "end" in p else s["o1"]
                sa, sb = p["src"]
                k = (end - t) / (sb - sa)
                src = files.index(p.get("file", rec["file"]))
                f = [f"[{src}:v]trim={sa}:{sb},setpts=(PTS-STARTPTS)*{k:.5f},fps={FPS},setsar=1"]
                # 個人情報などをぼかす（録画の元の大きさでの位置 [x, y, 幅, 高さ]）
                for bi, (bx, by, bw, bh) in enumerate(p.get("blur", [])):
                    f.append(f"split[q{j}m{bi}][q{j}c{bi}];[q{j}c{bi}]crop={bw}:{bh}:{bx}:{by},boxblur=25:3[q{j}b{bi}];"
                             f"[q{j}m{bi}][q{j}b{bi}]overlay={bx}:{by}")
                crop = edit["crops"][p["crop"]]
                if crop == "fit":
                    # 縦長（スマホ）の録画：ぼかした同じ映像を背景にして、真ん中に全体を出す
                    f.append(f"split[q{j}f][q{j}g];[q{j}g]scale={P['w']}:{P['h']}:force_original_aspect_ratio=increase,"
                             f"crop={P['w']}:{P['h']},boxblur=40:4,eq=brightness=-0.15[q{j}bg];"
                             f"[q{j}f]scale=-2:{P['h']}:flags=lanczos[q{j}fg];[q{j}bg][q{j}fg]overlay=(W-w)/2:0")
                else:
                    cx, cy, cw, ch = crop
                    f.append(f"crop={cw}:{ch}:{cx}:{cy},scale={P['w']}:{P['h']}:flags=lanczos")
                parts.append(",".join(f) + f",setsar=1[p{j}]")
                t = end
            n_p = len(rec["pieces"])
            g = ";".join(parts) + ";" + "".join(f"[p{j}]" for j in range(n_p)) + \
                f"concat=n={n_p}:v=1:a=0,tpad=stop_mode=clone:stop_duration=2[v]"
            ins = []
            for f in files:
                ins += ["-i", str(Path(a.rec) / (f + ".mp4"))]
            run(["ffmpeg", "-y", "-v", "error"] + ins + ["-filter_complex", g, "-map", "[v]"] + enc)
        seglist.append(out)
    (work / "panel.txt").write_text("".join(f"file '{p.resolve()}'\n" for p in seglist))
    panel = work / "panel.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(work / "panel.txt"), "-c", "copy", str(panel)])

    # ---- 5. 上の層：テロップ・犬・目次・枠 ----
    chap_from = [c["from"] for c in edit["chapters"]]
    order = [s["id"] for s in slides]

    def chapter_of(sid):
        idx = order.index(sid)
        best = 0
        for ci, f in enumerate(chap_from):
            if order.index(f) <= idx:
                best = ci
        return best

    dogcfg = edit["dog"]

    def dog_for(sent, sid):
        if sent:
            for key, d in dogcfg["sentences"]:
                if key in sent["text"]:
                    return d
            if sent.get("seg") == "extra":
                return dogcfg["slides"].get("extra", dogcfg["default"])
        return dogcfg["slides"].get(sid, dogcfg["default"])

    cuts = {0.0, total}
    for s in sents:
        cuts.update([s["o0"], s["o1"]])
    for s in slides:
        cuts.add(s["o0"])
    cuts = sorted(c for c in cuts if 0 <= c <= total)
    states, timeline = {}, []
    for t0, t1 in zip(cuts, cuts[1:]):
        if t1 - t0 < 1e-3:
            continue
        mid = (t0 + t1) / 2
        sl = slide_at(mid)
        sent = next((s for s in sents if s["o0"] <= mid < s["o1"]), None)
        rec = edit["recordings"].get(sl["id"])
        st = {"caption": sent["text"] if sent else "", "dog": dog_for(sent, sl["id"]),
              "chapter": chapter_of(sl["id"]), "badge": rec["label"] if rec else ""}
        key = json.dumps(st, ensure_ascii=False, sort_keys=True)
        if key not in states:
            states[key] = dict(st, id=f"o{len(states):04d}")
        if timeline and timeline[-1][2] == states[key]["id"]:
            timeline[-1][1] = t1
        else:
            timeline.append([t0, t1, states[key]["id"]])
    sfile = work / "states.json"
    sfile.write_text(json.dumps({"panel": P, "chapters": [c["name"] for c in edit["chapters"]],
                                 "states": list(states.values())}, ensure_ascii=False))
    ovl = work / "ovl"
    run(["node", str(TOOLS / "render_overlay.js"), str(sfile), str(ovl), str(TOOLS.parent / "assets" / "dog")])
    lines = []
    for t0, t1, sid in timeline:
        d = (round(t1 * FPS) - round(t0 * FPS)) / FPS
        lines.append(f"file '{(ovl / (sid + '.png')).resolve()}'\nduration {d:.6f}\n")
    lines.append(f"file '{(ovl / (timeline[-1][2] + '.png')).resolve()}'\n")
    (work / "ovl.txt").write_text("".join(lines))

    # ---- 6. 重ねて書き出す ----
    nfr = round(total * FPS)
    g = (f"color=c=0xF3E6D3:s=1920x1080:r={FPS}[bg];[bg][0:v]overlay={P['x']}:{P['y']}[b];"
         f"[1:v]fps={FPS},format=rgba[o];[b][o]overlay=0:0:format=auto,format=yuv420p[v]")
    if a.bgm:
        # BGM：声の下で小さく流し、声があるときはさらに下げる。最初と最後はフェード。
        # 先に音だけ混ぜておく（映像と一緒に混ぜると最後で止まらないことがある）
        bc = edit.get("bgm", {})
        db, fade = bc.get("db", -24), bc.get("fade", 3)
        loops = int(total // ss.duration(a.bgm)) + 1
        mixed = work / "mix.m4a"
        run(["ffmpeg", "-y", "-v", "error", "-i", str(audio_out), "-stream_loop", str(loops), "-i", a.bgm,
             "-filter_complex",
             f"[1:a]atrim=0:{total:.3f},asetpts=PTS-STARTPTS,aformat=sample_rates=44100:channel_layouts=stereo,"
             f"volume={db}dB,afade=t=in:d=1.5,afade=t=out:st={max(0, total - fade):.3f}:d={fade}[bg];"
             f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,asplit[vo][key];"
             f"[bg][key]sidechaincompress=threshold=0.02:ratio=4:attack=80:release=600[duck];"
             f"[vo][duck]amix=inputs=2:duration=longest:normalize=0,atrim=0:{total:.3f}[aout]",
             "-map", "[aout]", "-c:a", "aac", "-b:a", "192k", str(mixed)])
        audio_out = mixed
    run(["ffmpeg", "-y", "-v", "error", "-stats", "-i", str(panel), "-f", "concat", "-safe", "0", "-i", str(work / "ovl.txt"),
         "-i", str(audio_out), "-filter_complex", g, "-map", "[v]", "-map", "2:a", "-frames:v", str(nfr),
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(FPS), "-c:a", "copy",
         "-movflags", "+faststart", a.out])

    # テロップの文字起こし（YouTubeに字幕としてアップロードできる）
    def ts(t):
        h, r = divmod(t, 3600)
        m, s = divmod(r, 60)
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"
    srt = "".join(f"{i + 1}\n{ts(s['o0'])} --> {ts(s['o1'])}\n{s['text']}\n\n" for i, s in enumerate(sents))
    Path(a.out).with_suffix(".srt").write_text(srt)
    print(f"完成: {a.out}（{int(total // 60)}分{total % 60:.1f}秒）")


if __name__ == "__main__":
    main()
