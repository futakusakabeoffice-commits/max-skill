#!/usr/bin/env python3
"""黒板に板書していく「映像授業」スライド動画を作るスクリプト。

使い方:
    python3 make_lecture.py lesson.json out.mp4

lesson.json の形式は README.md を参照。
"""
import json
import math
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, "fonts", "KleeOne-SemiBold.ttf")

CHALK = {
    "white": (240, 240, 232),
    "yellow": (250, 222, 110),
    "pink": (245, 150, 170),
    "blue": (140, 200, 250),
    "orange": (250, 170, 90),
}


# ---------------------------------------------------------------- 黒板の下地
def make_board(W, H, seed=1):
    rng = np.random.default_rng(seed)
    base = np.array([38, 66, 54], np.float32)  # 深緑
    img = np.ones((H, W, 3), np.float32) * base
    # 低周波のムラ（消し跡）
    small = rng.normal(0, 1, (H // 60 + 2, W // 60 + 2)).astype(np.float32)
    big = np.array(Image.fromarray(small).resize((W, H), Image.BICUBIC))
    img += big[..., None] * 3.5
    # 細かい粒子
    img += rng.normal(0, 2.2, (H, W, 1)).astype(np.float32)
    # 横方向の消しゴム跡
    for _ in range(14):
        y = rng.integers(0, H)
        h = rng.integers(H // 30, H // 10)
        x0 = rng.integers(-W // 4, W // 2)
        x1 = x0 + rng.integers(W // 3, W)
        streak = np.zeros((H, W), np.float32)
        streak[max(0, y):min(H, y + h), max(0, x0):min(W, x1)] = 1
        streak = np.array(Image.fromarray((streak * 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(float(h) / 2))).astype(np.float32) / 255.0
        img += streak[..., None] * rng.uniform(2, 5)
    # 周辺減光
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = ((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2
    img *= (1 - 0.22 * np.clip(d, 0, 1.4))[..., None]
    # 木枠
    f = max(10, int(min(W, H) * 0.022))
    wood = np.array([112, 74, 42], np.float32)
    grain = rng.normal(0, 8, (1, W)).astype(np.float32)
    for sl in [(slice(0, f), slice(None)), (slice(H - f, H), slice(None))]:
        img[sl] = wood + grain[0][None, :, None].repeat(f, 0)[:, sl[1]] * 0.6
    graincol = rng.normal(0, 8, (H, 1)).astype(np.float32)
    for sl in [(slice(None), slice(0, f)), (slice(None), slice(W - f, W))]:
        img[sl] = wood + graincol[:, :, None].repeat(f, 1)[sl[0]] * 0.6
    img[f:f + 3, f:W - f] *= 0.6  # 枠の影
    img[f:H - f, f:f + 3] *= 0.7
    # チョーク受けに置いたチョーク
    tray_y = H - f
    for i, c in enumerate(["white", "yellow", "pink"]):
        x = W - f - int(W * 0.18) + i * int(W * 0.045)
        img[tray_y - 6:tray_y, x:x + int(W * 0.03)] = CHALK[c]
    return np.clip(img, 0, 255)


def chalk_texture(H, W, seed):
    """チョークのかすれ（0..1 の濃さマップ）。"""
    rng = np.random.default_rng(seed)
    n = rng.uniform(0.55, 1.0, (H, W)).astype(np.float32)
    # 縦方向にわずかに流れる筋
    streak = rng.uniform(0.85, 1.0, (1, W)).astype(np.float32)
    return n * streak


# ---------------------------------------------------------------- レイアウト
def wrap(text, font, maxw):
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if font.getlength(cur + ch) > maxw and cur:
            # 行頭禁則（句読点を行頭に置かない）
            if ch in "、。，．）」』！？ー":
                cur += ch
                continue
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


class Stroke:
    """1文字 or 1本の線。reveal は 0..1。"""

    def __init__(self, box, dur, kind="char", start=0.0):
        self.box = box  # (x0,y0,x1,y1)
        self.dur = dur
        self.kind = kind
        self.start = start


def layout_slide(slide, W, H, speed):
    """スライドを描画し、全体のチョーク層と書き順のストロークを返す。"""
    pad_x = int(W * 0.075)
    pad_top = int(H * 0.085)
    maxw = W - pad_x * 2
    unit = min(W, H)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    strokes = []
    t = 0.0
    y = pad_top

    def add_text(line, x, y, size, color, char_t):
        nonlocal t
        font = ImageFont.truetype(FONT, size)
        cx = x
        for ch in line:
            w = font.getlength(ch)
            if ch.strip():
                d.text((cx, y), ch, font=font, fill=color + (255,))
                bb = d.textbbox((cx, y), ch, font=font)
                strokes.append(Stroke((int(bb[0]) - 2, int(bb[1]) - 4,
                                       int(bb[2]) + 3, int(bb[3]) + 4),
                                      char_t, "char", t))
                t += char_t
            else:
                t += char_t * 0.4
            cx += w
        return cx

    def add_line(x0, y0, x1, y1, color, width, dur):
        nonlocal t
        # 手書きらしく少し揺らす
        pts = []
        n = 24
        rng = np.random.default_rng(int(x0 + y0))
        for i in range(n + 1):
            u = i / n
            pts.append((x0 + (x1 - x0) * u,
                        y0 + (y1 - y0) * u + rng.normal(0, width * 0.15)))
        d.line(pts, fill=color + (255,), width=width, joint="curve")
        strokes.append(Stroke((int(min(x0, x1)), int(min(y0, y1)) - width * 2,
                               int(max(x0, x1)), int(max(y0, y1)) + width * 2),
                              dur, "hline", t))
        t += dur

    # 見出し
    if slide.get("heading"):
        size = int(unit * slide.get("heading_size", 0.085))
        font = ImageFont.truetype(FONT, size)
        col = CHALK[slide.get("heading_color", "yellow")]
        for line in wrap(slide["heading"], font, maxw):
            ex = add_text(line, pad_x, y, size, col, 0.13 / speed)
            y += int(size * 1.25)
        add_line(pad_x, y + size * 0.05, min(ex + size * 0.3, W - pad_x),
                 y + size * 0.05, col, max(3, size // 14), 0.45 / speed)
        y += int(size * 0.55)
        t += 0.35

    # 本文
    for it in slide.get("items", []):
        if isinstance(it, str):
            it = {"text": it}
        size = int(unit * it.get("size", 0.06))
        font = ImageFont.truetype(FONT, size)
        col = CHALK[it.get("color", "white")]
        indent = int(it.get("indent", 0) * size * 1.4)
        bullet = it.get("bullet", "・" if it.get("indent", 0) else "")
        x = pad_x + indent
        text = bullet + it["text"]
        lines = wrap(text, font, maxw - indent)
        first_y = y
        right = x
        for i, line in enumerate(lines):
            lx = x if i == 0 else x + (font.getlength(bullet) if bullet else 0)
            ex = add_text(line, lx, y, size, col, it.get("char_time", 0.11) / speed)
            right = max(right, ex)
            y += int(size * 1.35)
        if it.get("underline"):
            uy = y - size * 0.28
            add_line(x, uy, right, uy, CHALK[it.get("underline_color", "yellow")],
                     max(3, size // 12), 0.4 / speed)
        if it.get("box"):
            bc = CHALK[it.get("box_color", "pink")]
            m = size * 0.25
            x0, y0, x1, y1 = x - m, first_y - m * 0.6, right + m, y - size * 0.25
            w = max(3, size // 14)
            add_line(x0, y0, x1, y0, bc, w, 0.25 / speed)
            add_line(x1, y0, x1, y1, bc, w, 0.12 / speed)
            add_line(x1, y1, x0, y1, bc, w, 0.25 / speed)
            add_line(x0, y1, x0, y0, bc, w, 0.12 / speed)
            y += int(size * 0.2)
        y += int(size * it.get("gap", 0.35))
        t += it.get("pause", 0.6)

    if y > H * 0.95:
        print(f"警告: 「{slide.get('heading', '')}」の板書が黒板からはみ出しています",
              file=sys.stderr)
    return layer, strokes, t


# ---------------------------------------------------------------- チョーク
def chalk_sprite(scale):
    w, h = int(150 * scale), int(26 * scale)
    im = Image.new("RGBA", (w + 40, w + 40), (0, 0, 0, 0))
    s = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(s)
    sd.rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 3,
                         fill=(245, 245, 238, 255), outline=(200, 200, 190, 255))
    sd.rectangle((w * 0.55, 0, w * 0.58, h), fill=(225, 225, 215, 255))
    im.paste(s, (20, (w + 40) // 2 - h // 2), s)
    im = im.rotate(-35, resample=Image.BICUBIC, center=(20, (w + 40) // 2))
    arr = np.array(im).astype(np.float32)
    # 先端 = 回転中心
    tip = (20, (w + 40) // 2)
    # 影
    return arr, tip


def paste_sprite(frame, sprite, tip, x, y):
    sh, sw = sprite.shape[:2]
    ox, oy = int(x - tip[0]), int(y - tip[1])
    H, W = frame.shape[:2]
    x0, y0 = max(0, ox), max(0, oy)
    x1, y1 = min(W, ox + sw), min(H, oy + sh)
    if x1 <= x0 or y1 <= y0:
        return
    sp = sprite[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
    a = sp[..., 3:4] / 255.0
    # 落ち影
    sy0, sy1 = min(H, y0 + 8), min(H, y1 + 8)
    if sy1 > sy0:
        frame[sy0:sy1, x0:x1] *= (1 - a[: sy1 - sy0] * 0.35)
    frame[y0:y1, x0:x1] = frame[y0:y1, x0:x1] * (1 - a) + sp[..., :3] * a


# ---------------------------------------------------------------- 書き出し
def ffprobe_dur(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(out.stdout.strip())


def render(lesson, out):
    W, H = map(int, lesson.get("size", "1920x1080").split("x"))
    fps = int(lesson.get("fps", 30))
    speed = float(lesson.get("speed", 1.0))
    board = make_board(W, H)
    tex = chalk_texture(H, W, 7)
    sprite, tip = chalk_sprite(min(W, H) / 1080)
    base_dir = os.path.dirname(os.path.abspath(lesson["_path"]))

    plan = []
    for si, slide in enumerate(lesson["slides"]):
        layer, strokes, write_t = layout_slide(slide, W, H, speed)
        hold = float(slide.get("hold", 2.5))
        dur = write_t + hold
        audio = slide.get("audio")
        if audio:
            audio = os.path.join(base_dir, audio)
            adur = ffprobe_dur(audio)
            if adur > dur:
                hold += adur - dur
                dur = adur
        arr = np.array(layer).astype(np.float32)
        rgb = arr[..., :3]
        alpha = arr[..., 3] / 255.0 * tex
        # チョークのにじみ
        glow = np.array(Image.fromarray((alpha * 255).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(2.5))).astype(np.float32) / 255.0
        alpha = np.clip(alpha * 0.92 + glow * 0.25, 0, 1)
        plan.append(dict(rgb=rgb, alpha=alpha, strokes=strokes,
                         write_t=write_t, dur=dur, audio=audio))

    erase_t = 0.9
    total = sum(p["dur"] for p in plan) + erase_t * (len(plan) - 1) + 0.5
    nframes = int(total * fps)

    tmp_video = out + ".video.mp4"
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264",
         "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", tmp_video],
        stdin=subprocess.PIPE)

    # タイムライン: [書く dur][消す erase_t] ...
    starts, t = [], 0.0
    for i, p in enumerate(plan):
        starts.append(t)
        t += p["dur"] + (erase_t if i < len(plan) - 1 else 0)

    ghost = np.zeros((H, W), np.float32)  # 前の板書の消し残り
    last_si = -1
    for fi in range(nframes):
        ft = fi / fps
        si = max(i for i, s in enumerate(starts) if s <= ft)
        p = plan[si]
        lt = ft - starts[si]
        if si != last_si and si > 0:
            ghost = np.clip(plan[si - 1]["alpha"] * 0.06 + ghost * 0.4, 0, 0.1)
            last_si = si
        mask = np.zeros((H, W), np.float32)
        pen = None
        for s in p["strokes"]:
            if lt <= s.start:
                break
            r = min(1.0, (lt - s.start) / s.dur)
            x0, y0, x1, y1 = s.box
            x0, y0 = max(0, x0), max(0, y0)
            xr = int(x0 + (x1 - x0) * r)
            if s.kind == "char":
                # 文字は左上から右下へ斜めに塗り広げる
                if r >= 1:
                    mask[y0:y1, x0:x1] = 1
                else:
                    hh, ww = y1 - y0, x1 - x0
                    yy, xx = np.mgrid[0:hh, 0:ww]
                    diag = (xx / max(ww, 1) * 0.6 + yy / max(hh, 1) * 0.4)
                    mask[y0:y1, x0:x1] = np.maximum(
                        mask[y0:y1, x0:x1], (diag <= r * 1.05).astype(np.float32))
                    pen = (x0 + ww * r * 0.9, y0 + hh * (0.3 + 0.5 * r))
            else:
                mask[y0:y1, x0:xr] = 1
                if r < 1:
                    pen = (xr, (y0 + y1) / 2)
        frame = board.copy()
        a = p["alpha"] * mask
        a = np.maximum(a, ghost)
        # 消している最中
        if lt > p["dur"] and si < len(plan) - 1:
            er = (lt - p["dur"]) / erase_t
            band = int(W * er * 1.1)
            fade = np.ones((H, W), np.float32)
            fade[:, :band] = 0.06
            a = np.maximum(p["alpha"] * fade, ghost)
            ex = min(W - 1, band)
            # 黒板消し
            bw, bh = int(W * 0.07), int(H * 0.5)
            ey = int(H * 0.25 + math.sin(er * 18) * H * 0.18)
            x0, x1 = max(0, ex - bw // 2), min(W, ex + bw // 2)
            frame[ey:ey + bh // 3, x0:x1] = (90, 60, 40)
            frame[ey + bh // 3 - 12: ey + bh // 3, x0:x1] = (180, 180, 175)
        frame = frame * (1 - a[..., None]) + p["rgb"] * a[..., None]
        if pen is not None:
            paste_sprite(frame, sprite, tip, pen[0], pen[1])
        ff.stdin.write(np.clip(frame, 0, 255).astype(np.uint8).tobytes())
        if fi % (fps * 5) == 0:
            print(f"\r描画中 {fi * 100 // nframes}%", end="", file=sys.stderr)
    ff.stdin.close()
    ff.wait()
    print("\r描画完了      ", file=sys.stderr)

    # 音声（ナレーション / BGM）
    inputs = []
    for p in plan:
        if p["audio"]:
            inputs += ["-i", p["audio"]]
    bgm = lesson.get("bgm")
    if bgm:
        inputs += ["-stream_loop", "-1", "-i", os.path.join(base_dir, bgm)]
    if not inputs:
        os.replace(tmp_video, out)
        return
    idx = 1
    chains, labels = [], []
    for i, p in enumerate(plan):
        if p["audio"]:
            ms = int(starts[i] * 1000)
            chains.append(f"[{idx}:a]adelay={ms}|{ms}[a{i}]")
            labels.append(f"[a{i}]")
            idx += 1
    if bgm:
        chains.append(f"[{idx}:a]volume={lesson.get('bgm_volume', 0.12)}[bgm]")
        labels.append("[bgm]")
    chains.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0[aout]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_video, *inputs,
                    "-filter_complex", ";".join(chains), "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-t", f"{total:.2f}", out], check=True)
    os.remove(tmp_video)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    with open(sys.argv[1], encoding="utf-8") as f:
        lesson = json.load(f)
    lesson["_path"] = sys.argv[1]
    render(lesson, sys.argv[2])
