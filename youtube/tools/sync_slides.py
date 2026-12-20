#!/usr/bin/env python3
"""音声に合わせてスライドの切り替え時間を出し、確認用の動画を作る。

使い方:
  python3 youtube/tools/sync_slides.py youtube/slides/day01 音声.mp3 読み上げ原稿.txt [--video 出力.mp4]

- 読み上げ原稿は ElevenLabs に渡した文章（[pause]／[long pause] 入り）。
- スライドの出し方は youtube/slides/dayXX/timing.json に書く。
- 結果は youtube/slides/dayXX/timing.md（時間の表）と timing.csv。
"""
import csv
import math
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


def units(text):
    """原稿を文に分ける。「」の途中では切らない。"""
    segs = re.split(r"\[(?:long )?pause\]", text)
    out = []
    for i, s in enumerate(segs):
        raw = [x.strip() for x in re.split(r"(?<=[。？！])(?![」』])\s*|\n", re.sub(r"\[[^\]]*\]", "", s)) if x.strip()]
        sents = []
        for x in raw:
            if sents and sents[-1].count("「") > sents[-1].count("」"):
                sents[-1] += x
            else:
                sents.append(x)
        for k, x in enumerate(sents):
            out.append({"seg": i, "text": x, "first": k == 0})
    return out

def align_sentences(audio, text):
    """文ごとの始まりと終わりを、全体の話す速さと無音の位置から決める。
    （[pause]の区切りには長めの無音を選び、1文ずつの長さが文字数に合うようにする）"""
    U = units(text)
    tot = duration(audio)
    sil = [(a, b) for a, b in silences(audio, min_len=0.18) if a > 0.3 and b < tot - 0.3]
    mid = [(a + b) / 2 for a, b in sil]
    L = [b - a for a, b in sil]
    n = len(U)
    ch = [len(clean(u["text"])) for u in U]
    el = [u["text"].count("…") / 2 for u in U]
    # 話す速さ（字/秒）を全体から決める
    speech = tot - sum(L)
    r = sum(ch) / max(1, speech - sum(el) * 0.8)
    exp = [ch[i] / r + el[i] * 0.8 for i in range(n)]
    ptype = [U[i + 1]["first"] for i in range(n - 1)]  # 境界 i は U[i] と U[i+1] の間
    INF = float("inf")
    M = len(sil)
    def ucost(i, t0, t1, ih):
        # t0..t1 は話している区間（両端の無音を除く）。ih は中の無音の長さ合計
        d = max(0.05, t1 - t0 - ih)
        return (math.log(d / exp[i])) ** 2 * 4
    def bcost(i, j):
        if ptype[i]:
            return 0 if L[j] >= 0.8 else (0.8 - L[j]) * 40  # 段落の区切りは長い無音に置く
        return max(0, L[j] - 1.0) * 6
    W = 60
    cum = [0]
    for l in L: cum.append(cum[-1] + l)
    cost = [[INF] * M for _ in range(n - 1)]
    back = [[-1] * M for _ in range(n - 1)]
    for j in range(M):
        ih = cum[j]  # 0..sil[j] の中の無音
        cost[0][j] = ucost(0, 0, sil[j][0], ih) + bcost(0, j)
    for i in range(1, n - 1):
        for j in range(i, M):
            best, arg = INF, -1
            for jp in range(max(0, j - W), j):
                c = cost[i - 1][jp]
                if c == INF: continue
                ih = cum[j] - cum[jp + 1]
                c += ucost(i, sil[jp][1], sil[j][0], ih)
                if c < best: best, arg = c, jp
            cost[i][j] = best + bcost(i, j)
            back[i][j] = arg
    best, jl = INF, -1
    for j in range(M):
        if cost[n - 2][j] == INF: continue
        c = cost[n - 2][j] + ucost(n - 1, sil[j][1], tot, cum[M] - cum[j + 1])
        if c < best: best, jl = c, j
    picks = [jl]
    for i in range(n - 2, 0, -1):
        picks.append(back[i][picks[-1]])
    picks.reverse()
    edges = [0.0] + [mid[j] for j in picks] + [tot]
    for i, u in enumerate(U):
        u["start"], u["end"] = edges[i], edges[i + 1]
    return U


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

    text = Path(script).read_text()
    segs = re.split(r"\[(?:long )?pause\]", text)
    seg_text = [clean(s) for s in segs]
    total = duration(audio)
    sents = align_sentences(audio, text)

    # 段落ごとの開始・終了（文の位置から出す）
    seg_start = [min(u["start"] for u in sents if u["seg"] == i) for i in range(len(segs))]
    seg_end = [max(u["end"] for u in sents if u["seg"] == i) for i in range(len(segs))]

    timing = json.loads((slide_dir / "timing.json").read_text())
    pngs = sorted((slide_dir / "png").glob("*.png"))
    by_id = {re.sub(r"^\d+-", "", p.stem): p for p in pngs}

    starts = []
    for cue in timing["cues"]:
        i = cue["seg"]
        t = seg_start[i]
        if "at" in cue:
            hit = [u for u in sents if u["seg"] == i and clean(cue["at"]) in clean(u["text"])]
            if not hit:
                raise SystemExit(f"「{cue['at']}」が段落{i}に見つかりません。")
            t = hit[0]["start"]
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
