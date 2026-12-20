#!/usr/bin/env python3
"""音声に合わせてスライドの切り替え時間を出し、確認用の動画を作る。

使い方:
  python3 youtube/tools/sync_slides.py youtube/slides/day01 音声.mp3 読み上げ原稿.txt [--video 出力.mp4]

- 読み上げ原稿は ElevenLabs に渡した文章（[pause]／[long pause] 入り）。
- スライドの出し方は youtube/slides/dayXX/timing.json に書く。
- 結果は youtube/slides/dayXX/timing.md（時間の表）と timing.csv。
"""
import csv
import json
import re
import subprocess
import sys
from pathlib import Path


def duration(audio):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", audio], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def silences(audio, noise="-35dB", min_len=0.35):
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", audio, "-af",
         f"silencedetect=noise={noise}:d={min_len}", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", out)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", out)]
    return [(s, e) for s, e in zip(starts, ends)]


def clean(text):
    return re.sub(r"\[[^\]]*\]|\s", "", text)


def align(n_bounds, sil, seg_chars, total):
    """区切り（[pause]）の位置に当たる無音を、順番を守って選ぶ。"""
    cum, expected = 0, []
    for c in seg_chars[:-1]:
        cum += c
        expected.append(cum / sum(seg_chars) * total)
    m = len(sil)
    if m < n_bounds:
        raise SystemExit(f"無音が {m} か所しか見つかりません（必要 {n_bounds}）。")
    mid = [(s + e) / 2 for s, e in sil]
    length = [e - s for s, e in sil]
    INF = float("inf")
    # cost[i][j]: i番目の区切りに j番目の無音を使ったときの最小コスト
    cost = [[INF] * m for _ in range(n_bounds)]
    back = [[-1] * m for _ in range(n_bounds)]

    def c(i, j):
        return abs(mid[j] - expected[i]) / 8.0 - length[j] * 3.0

    for j in range(m):
        cost[0][j] = c(0, j)
    for i in range(1, n_bounds):
        best, arg = INF, -1
        for j in range(i, m):
            if cost[i - 1][j - 1] < best:
                best, arg = cost[i - 1][j - 1], j - 1
            cost[i][j] = best + c(i, j)
            back[i][j] = arg
    j = min(range(m), key=lambda k: cost[n_bounds - 1][k])
    picks = []
    for i in range(n_bounds - 1, -1, -1):
        picks.append(j)
        j = back[i][j]
    picks.reverse()
    return [sil[p] for p in picks]


def fmt(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"


def main():
    args = sys.argv[1:]
    video = None
    if "--video" in args:
        k = args.index("--video")
        video = args[k + 1]
        del args[k:k + 2]
    slide_dir, audio, script = Path(args[0]), args[1], args[2]

    segs = re.split(r"\[(?:long )?pause\]", Path(script).read_text())
    seg_text = [clean(s) for s in segs]
    total = duration(audio)
    sil = silences(audio)
    bounds = align(len(segs) - 1, sil, [len(s) for s in seg_text], total)

    # 段落ごとの開始・終了（無音の真ん中で切る）
    edges = [0.0] + [(s + e) / 2 for s, e in bounds] + [total]
    seg_start = edges[:-1]
    seg_end = edges[1:]

    timing = json.loads((slide_dir / "timing.json").read_text())
    pngs = sorted((slide_dir / "png").glob("*.png"))
    by_id = {re.sub(r"^\d+-", "", p.stem): p for p in pngs}

    starts = []
    for cue in timing["cues"]:
        i = cue["seg"]
        t = seg_start[i]
        if "at" in cue:
            pos = seg_text[i].find(clean(cue["at"]))
            if pos < 0:
                raise SystemExit(f"「{cue['at']}」が段落{i}に見つかりません。")
            # 段落の中で、文字数の割合から時間を出し、近い無音に寄せる
            guess = t + (seg_end[i] - t) * pos / len(seg_text[i])
            near = [((s + e) / 2) for s, e in sil if seg_start[i] < s and e < seg_end[i]]
            if near:
                cand = min(near, key=lambda x: abs(x - guess))
                if abs(cand - guess) < 3.0:
                    guess = cand
            t = guess
        if cue["slide"] not in by_id:
            raise SystemExit(f"スライド {cue['slide']} の画像がありません。")
        starts.append((t, cue["slide"]))

    rows = []
    for k, (t, sid) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else total
        rows.append((k + 1, sid, t, end))

    with open(slide_dir / "timing.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["順番", "スライド", "画像", "開始(秒)", "終了(秒)", "長さ(秒)"])
        for n, sid, s, e in rows:
            w.writerow([n, sid, by_id[sid].name, f"{s:.2f}", f"{e:.2f}", f"{e - s:.2f}"])

    lines = [f"# 音声とスライドの時間合わせ（音声の長さ {fmt(total)}）", "",
             "CapCutでは、この「開始」の時間にスライドを切り替えます。",
             "🎥 のところは、画面録画を上に重ねます。", "",
             "| 順番 | 開始 | 終了 | 長さ | 画像 |", "|---|---|---|---|---|"]
    for n, sid, s, e in rows:
        mark = " 🎥" if sid.startswith("rec") else ""
        lines.append(f"| {n} | {fmt(s)} | {fmt(e)} | {e - s:.1f}秒 | {by_id[sid].name}{mark} |")
    (slide_dir / "timing.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))

    if video:
        lst = Path(video).with_suffix(".txt")
        with open(lst, "w") as f:
            for n, sid, s, e in rows:
                f.write(f"file '{by_id[sid].resolve()}'\nduration {e - s:.3f}\n")
            f.write(f"file '{by_id[rows[-1][1]].resolve()}'\n")
        subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
             "-f", "concat", "-safe", "0", "-i", str(lst), "-i", audio,
             "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "medium",
             "-tune", "stillimage", "-crf", "18", "-c:a", "aac", "-b:a", "192k",
             "-shortest", "-movflags", "+faststart", video], check=True)
        print("動画:", video)


if __name__ == "__main__":
    main()
