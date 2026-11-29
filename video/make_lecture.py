#!/usr/bin/env python3
"""黒板に板書していく「映像授業」スライド動画を作るスクリプト。

使い方:
    python3 make_lecture.py 台本.md 出力.mp4            # テキスト台本（おすすめ）
    python3 make_lecture.py 台本.json 出力.mp4          # JSON台本
    python3 make_lecture.py 台本.md 出力.mp4 --vertical # 縦型(9:16)で出力

台本の書き方は README.md を参照。
同時に「出力.srt」（ナレーション文がある場合）と「出力.jpg」（サムネイル）も書き出す。
"""
import json
import math
import os
import re
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, "fonts", "KleeOne-SemiBold.ttf")
SR = 48000

CHALK = {
    "white": (248, 248, 242),
    "yellow": (252, 224, 105),
    "pink": (248, 150, 172),
    "blue": (135, 200, 252),
    "orange": (252, 172, 88),
    "gray": (170, 182, 175),
}
GHOST_RGB = np.array([205, 215, 205], np.float32)
PUNCT = "、。，．！？!?"


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def blur(a, radius, down=1):
    """float32 0..1 配列をぼかす（down>1 なら縮小してからぼかして高速化）。"""
    H, W = a.shape
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    if down > 1:
        im = im.resize((max(1, W // down), max(1, H // down)), Image.BILINEAR)
        im = im.filter(ImageFilter.GaussianBlur(radius / down)).resize((W, H), Image.BILINEAR)
    else:
        im = im.filter(ImageFilter.GaussianBlur(radius))
    return np.asarray(im, np.float32) / 255.0


# ================================================================ 黒板の下地
def make_board(W, H, seed=1):
    rng = np.random.default_rng(seed)
    img = np.ones((H, W, 3), np.float32) * np.array([36, 64, 52], np.float32)
    # 横長の低周波ムラ
    small = rng.normal(0, 1, (H // 40 + 2, W // 120 + 2)).astype(np.float32)
    big = np.asarray(Image.fromarray(small).resize((W, H), Image.BICUBIC))
    img += big[..., None] * 3.0
    # 細かい粒子
    img += rng.normal(0, 2.0, (H, W, 1)).astype(np.float32)
    # 消しゴムで拭いた跡（傾いた横長の楕円）
    marks = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(marks)
    for _ in range(11):
        cx, cy = rng.uniform(0, W), rng.uniform(0, H)
        ew, eh = rng.uniform(0.3, 0.6) * W / 2, rng.uniform(0.05, 0.12) * H / 2
        tmp = Image.new("L", (W, H), 0)
        ImageDraw.Draw(tmp).ellipse((cx - ew, cy - eh, cx + ew, cy + eh),
                                    fill=int(rng.uniform(110, 255)))
        tmp = tmp.rotate(rng.uniform(-6, 6), center=(cx, cy))
        marks = Image.fromarray(np.maximum(np.asarray(marks), np.asarray(tmp)))
    m = blur(np.asarray(marks, np.float32) / 255.0, min(W, H) * 0.03, down=4)
    img += m[..., None] * 8.0
    # 周辺減光
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = ((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2
    img *= (1 - 0.2 * np.clip(d, 0, 1.4))[..., None]

    # 木枠（2次元の木目、面取り）
    f = max(14, int(min(W, H) * 0.035))
    wood = np.array([118, 78, 44], np.float32)

    def grain(h, w, horizontal):
        g = rng.normal(0, 1, (max(2, h // 3), max(2, w // 40)) if horizontal
                       else (max(2, h // 40), max(2, w // 3))).astype(np.float32)
        g = np.asarray(Image.fromarray(g).resize((w, h), Image.BICUBIC))
        fine = rng.normal(0, 1, (h, 1) if horizontal else (1, w)).astype(np.float32)
        return wood + (g * 9 + fine * 5)[..., None]

    img[:f] = grain(f, W, True)
    img[H - f:] = grain(f, W, True)
    img[:, :f] = grain(H, f, False)
    img[:, W - f:] = grain(H, f, False)
    # 外側のハイライトと内側の影
    img[:2, :] += 30
    img[:, :2] += 30
    img[f - 2:f, f:W - f] += 40
    img[f:H - f, f - 2:f] += 40
    img[f:f + 4, f:W - f] *= 0.55
    img[f:H - f, f:f + 4] *= 0.6
    img[H - f:H - f + 2, f:W - f] += 35  # チョーク受けの上面
    # チョーク受けに置いたチョーク
    ty = H - f + 3
    ch = max(8, f // 3)
    for i, c in enumerate(["white", "yellow", "pink"]):
        L = int(W * 0.04)
        x = W - f - int(W * 0.2) + i * int(W * 0.055)
        col = np.array(CHALK[c], np.float32)
        shade = np.linspace(1.05, 0.72, ch)[:, None, None]
        img[ty:ty + ch, x:x + L] = col * shade
        img[ty + ch:ty + ch + 3, x + 2:x + L + 2] *= 0.6
    return np.clip(img, 0, 255)


def chalk_texture(H, W, seed):
    """チョークのかすれ。粗い粒 + まばらな抜け。"""
    rng = np.random.default_rng(seed)
    coarse = rng.uniform(0.72, 1.0, (H // 3 + 1, W // 3 + 1)).astype(np.float32)
    coarse = np.asarray(Image.fromarray(coarse).resize((W, H), Image.NEAREST))
    holes = np.where(rng.random((H, W)) < 0.03, 0.35, 1.0).astype(np.float32)
    return coarse * holes


# ================================================================ 台本の読み込み
def parse_inline(text, base):
    """**黄色**  ==ピンク==  __水色__ の色指定を (文字, 色) の列にする。"""
    out, color = [], base
    tokens = re.split(r"(\*\*|==|__)", text)
    state = None
    cmap = {"**": "yellow", "==": "pink", "__": "blue"}
    for tk in tokens:
        if tk in cmap:
            state = None if state == tk else tk
            continue
        col = cmap[state] if state else base
        out += [(ch, col) for ch in tk]
    return out


def plain(text):
    return re.sub(r"\*\*|==|__", "", text)


def load_markdown(path):
    """テキスト台本を読み込む。書き方は README.md。"""
    lines = open(path, encoding="utf-8").read().splitlines()
    lesson = {"slides": []}
    i = 0
    if lines and lines[0].strip() == "---":  # 先頭の設定
        i = 1
        while i < len(lines) and lines[i].strip() != "---":
            if ":" in lines[i]:
                k, v = lines[i].split(":", 1)
                v = v.strip()
                try:
                    v = json.loads(v)
                except ValueError:
                    pass
                lesson[k.strip()] = v
            i += 1
        i += 1
    slide = None

    def new_slide():
        nonlocal slide
        slide = {"items": []}
        lesson["slides"].append(slide)

    for raw in lines[i:]:
        s = raw.rstrip()
        if not s.strip():
            continue
        if s.strip() == "---":
            slide = None
            continue
        if slide is None:
            new_slide()
        m = re.match(r"^\[(.+)\]$", s.strip())
        if m:  # [instant] [hold 3] などのスライド設定
            for opt in m.group(1).split(","):
                parts = opt.split()
                if parts[0] == "instant":
                    slide["instant"] = True
                elif len(parts) > 1:
                    slide[parts[0]] = float(parts[1])
            continue
        if s.startswith("> "):  # 直前の行のナレーション
            target = slide["items"][-1] if slide["items"] else slide
            if slide["items"]:
                target["say"] = (target.get("say", "") + s[2:]).strip()
            else:
                slide["heading_say"] = (slide.get("heading_say", "") + s[2:]).strip()
            continue
        if s.startswith("@audio "):
            if slide["items"]:
                slide["items"][-1]["audio"] = s[7:].strip()
            else:
                slide["heading_audio"] = s[7:].strip()
            continue
        if s.startswith("# "):
            slide["heading"] = s[2:]
        elif s.startswith("+ "):
            slide["items"].append({"text": s[2:], "color": "orange", "size": "L"})
        elif s.startswith("- "):
            slide["items"].append({"text": s[2:], "indent": 1})
        elif s.startswith("! "):
            slide["items"].append({"text": s[2:], "box": True, "size": "L"})
        elif s.startswith("~ "):
            slide["items"].append({"text": s[2:], "underline": True})
        elif s.startswith("= "):
            slide["items"].append({"text": s[2:], "size": "XL", "align": "center"})
        else:
            slide["items"].append({"text": s})
    return lesson


# ================================================================ レイアウト
class Stroke:
    def __init__(self, layer, box, weight, kind, pen_from=None, pen_to=None, gap=0.0):
        self.layer = layer      # "t" 文字 / "l" 線
        self.box = box          # (x0,y0,x1,y1)
        self.weight = weight    # 書く時間の基準（秒）
        self.kind = kind        # "char" / "hline" / "vline"
        self.pen_from = pen_from
        self.pen_to = pen_to
        self.gap = gap          # 書いた後の間
        self.start = 0.0
        self.dur = 0.0
        self.field = None       # 文字の塗り広げ順


SIZES = {"S": 0.85, "M": 1.0, "L": 1.12, "XL": 1.3}


class Layout:
    def __init__(self, W, H, vertical):
        self.W, self.H, self.vertical = W, H, vertical
        if vertical:
            self.pad_l, self.pad_r = int(W * 0.07), int(W * 0.12)
            self.top, self.bottom = int(H * 0.14), int(H * 0.72)
            self.body = 0.085 * W
        else:
            self.pad_l, self.pad_r = int(W * 0.07), int(W * 0.07)
            self.top, self.bottom = int(H * 0.075), int(H * 0.92)
            self.body = 0.072 * H


NO_HEAD = set(PUNCT + "）」』】〕・ー〜ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々")
_PARSER = None


def chunks_of(text):
    """文節に分ける（BudouX があれば使う）。"""
    global _PARSER
    try:
        if _PARSER is None:
            import budoux
            _PARSER = budoux.load_default_japanese_parser()
        return _PARSER.parse(text)
    except ImportError:
        return list(text)


def wrap_chars(chars, font, maxw, track):
    """文節の区切りで改行し、行の長さをそろえる。「|」は強制改行。"""
    out = []
    seg = []
    for ch, col in chars + [("|", None)]:
        if ch == "|":
            out += _wrap_segment(seg, font, maxw, track)
            seg = []
        else:
            seg.append((ch, col))
    return [l for l in out if l]


def _wrap_segment(chars, font, maxw, track):
    if not chars:
        return []
    text = "".join(c for c, _ in chars)
    # 文節 → 文字位置の区間。行幅より長い文節は1文字ずつに分ける
    units, i = [], 0
    for ck in chunks_of(text):
        j = i + len(ck)
        if font.getlength(ck) * track > maxw:
            units += [(k, k + 1) for k in range(i, j)]
        else:
            units.append((i, j))
        i = j
    # 行頭禁則：禁則文字で始まる単位は前の単位にくっつける
    merged = []
    for a, b in units:
        if merged and text[a] in NO_HEAD:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    units = merged
    widths = [font.getlength(text[a:b]) * track for a, b in units]
    # 貪欲法で行数を決める
    n_lines, w = 1, 0.0
    for uw in widths:
        if w + uw > maxw and w > 0:
            n_lines += 1
            w = uw
        else:
            w += uw
    # 同じ行数で一番長い行が最短になる区切りを探す（行の長さをそろえる）
    k = len(units)
    pref = [0.0]
    for uw in widths:
        pref.append(pref[-1] + uw)
    INF = float("inf")
    best = [[INF] * (k + 1) for _ in range(n_lines + 1)]
    back = [[0] * (k + 1) for _ in range(n_lines + 1)]
    best[0][0] = 0.0
    for l in range(1, n_lines + 1):
        for e in range(1, k + 1):
            for s in range(l - 1, e):
                lw = pref[e] - pref[s]
                if lw > maxw and e - s > 1:
                    continue
                v = max(best[l - 1][s], lw)
                if v < best[l][e]:
                    best[l][e], back[l][e] = v, s
    if best[n_lines][k] == INF:
        cuts = []
        acc = 0.0
        for idx, uw in enumerate(widths):
            if acc + uw > maxw and acc > 0:
                cuts.append(idx)
                acc = 0.0
            acc += uw
        bounds = [0] + cuts + [k]
    else:
        bounds = [k]
        e = k
        for l in range(n_lines, 0, -1):
            e = back[l][e]
            bounds.append(e)
        bounds = bounds[::-1]
    lines = []
    for s, e in zip(bounds[:-1], bounds[1:]):
        if e > s:
            a, b = units[s][0], units[e - 1][1]
            lines.append(chars[a:b])
    return lines


def layout_slide(slide, L, scale, page_label=None, y_off=0.0):
    W, H = L.W, L.H
    tlayer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    llayer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td, ld = ImageDraw.Draw(tlayer), ImageDraw.Draw(llayer)
    groups = []  # [{strokes, audio, say, pause}]
    track = 0.94
    maxw = W - L.pad_l - L.pad_r
    y = L.top
    rng = np.random.default_rng(len(slide.get("heading", "")) + 7)

    def text_line(chars, x, y, size, strokes):
        font = ImageFont.truetype(FONT, int(size))
        cx = x
        bottom = y
        for ch, col in chars:
            cw = font.getlength(ch)
            if ch.strip():
                td.text((cx, y), ch, font=font, fill=CHALK[col] + (255,))
                bb = td.textbbox((cx, y), ch, font=font)
                box = (int(bb[0]) - 3, int(bb[1]) - 3, int(bb[2]) + 4, int(bb[3]) + 4)
                bottom = max(bottom, bb[3])
                gap = 0.15 if ch in PUNCT else 0.0
                strokes.append(Stroke("t", box, 1.0, "char", gap=gap))
            elif strokes:
                strokes[-1].gap += 0.05
            cx += cw * track
        return cx, bottom

    def chalk_line(x0, y0, x1, y1, col, width, weight, strokes):
        n = 28
        r = np.random.default_rng(int(x0 * 7 + y0))
        pts = []
        for i in range(n + 1):
            u = i / n
            wob = r.normal(0, width * 0.12)
            pts.append((x0 + (x1 - x0) * u + (wob if x0 == x1 else 0),
                        y0 + (y1 - y0) * u + (wob if y0 == y1 else 0)))
        ld.line(pts, fill=CHALK[col] + (255,), width=int(width), joint="curve")
        pad = int(width * 2)
        box = (int(min(x0, x1)) - pad, int(min(y0, y1)) - pad,
               int(max(x0, x1)) + pad, int(max(y0, y1)) + pad)
        kind = "vline" if abs(x1 - x0) < abs(y1 - y0) else "hline"
        s = Stroke("l", box, weight, kind, (x0, y0), (x1, y1))
        strokes.append(s)

    y += y_off
    # ---- 見出し
    if slide.get("heading"):
        size = L.body * 1.45 * scale
        font = ImageFont.truetype(FONT, int(size))
        hc = slide.get("heading_color", "yellow")
        strokes = []
        right = L.pad_l
        for line in wrap_chars(parse_inline(slide["heading"], hc), font, maxw, track):
            right, bottom = text_line(line, L.pad_l, y, size, strokes)
            y += size * 1.3
        uy = bottom + size * 0.14
        chalk_line(L.pad_l - size * 0.1, uy, min(right + size * 0.25, W - L.pad_r), uy,
                   hc, max(3, size / 15), 0.45, strokes)
        groups.append(dict(strokes=strokes, say=slide.get("heading_say"),
                           audio=slide.get("heading_audio"), pause=0.35))
        y = uy + size * 0.55

    # ---- 本文
    centered = False
    for it in slide.get("items", []):
        if isinstance(it, str):
            it = {"text": it}
        sz = it.get("size", "M")
        size = L.body * scale * (SIZES[sz] if isinstance(sz, str) else sz / 0.072)
        font = ImageFont.truetype(FONT, int(size))
        base = it.get("color", "white")
        ind = it.get("indent", 0)
        center = it.get("align", "center" if centered else "left") == "center"
        centered = centered or center
        if center:
            ind = 0
        indent = ind * size * 1.2
        bullet = it.get("bullet", "・" if ind else "")
        chars = parse_inline(bullet + it["text"], base)
        if it.get("box"):
            indent += size * 0.35
        x = L.pad_l + indent
        lines = wrap_chars(chars, font, maxw - indent - (size * 0.4 if it.get("box") else 0), track)
        strokes = []
        top_y = y
        right = x
        bottom = y
        spans = []
        for li, line in enumerate(lines):
            lx = x + (font.getlength(bullet) * track if li and bullet else 0)
            if center:
                lw = sum(font.getlength(c) * track for c, _ in line)
                lx = (W - lw) / 2
                x = min(x, lx) if li else lx
            r, b = text_line(line, lx, y, size, strokes)
            spans.append((lx, r, b))
            right, bottom = max(right, r), b
            y += size * 1.38
        if it.get("underline"):
            for lx, r, b in spans:  # 行ごとに下線
                uy = b + size * 0.12
                chalk_line(lx, uy, r, uy, it.get("underline_color", "yellow"),
                           max(3, size / 13), 0.4, strokes)
            y = max(y, uy + size * 0.3)
        if it.get("box"):
            bc = it.get("box_color", "pink")
            fb = ImageFont.truetype(FONT, int(size)).getbbox("あ")
            x0, x1 = x - size * 0.35, right + size * 0.35
            y0, y1 = top_y + fb[1] - size * 0.25, bottom + size * 0.25
            w = max(3, size / 15)
            chalk_line(x0, y0, x1, y0, bc, w, 0.25, strokes)
            chalk_line(x1, y0, x1, y1, bc, w, 0.14, strokes)
            chalk_line(x1, y1, x0, y1, bc, w, 0.25, strokes)
            chalk_line(x0, y1, x0, y0, bc, w, 0.14, strokes)
            y = y1 + size * 0.45
        y += size * it.get("gap", 0.3)
        groups.append(dict(strokes=strokes, say=it.get("say"), audio=it.get("audio"),
                           pause=it.get("pause", 0.5)))

    # ---- ページ番号（最初から書いてある）
    pstrokes = []
    if page_label:
        ps = L.body * 0.55
        pf = ImageFont.truetype(FONT, int(ps))
        pw = pf.getlength(page_label)
        px = W - L.pad_r - pw
        py = H - int(min(W, H) * 0.035) - ps * 1.6
        td.text((px, py), page_label, font=pf, fill=CHALK["gray"] + (255,))
        bb = td.textbbox((px, py), page_label, font=pf)
        pstrokes.append(Stroke("t", (int(bb[0]) - 3, int(bb[1]) - 3, int(bb[2]) + 4,
                                     int(bb[3]) + 4), 0, "char"))

    return tlayer, llayer, groups, pstrokes, y - y_off


def max_scale(slide, L):
    """はみ出さない最大の文字倍率。"""
    for sc in [1.15, 1.1, 1.05, 1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7]:
        if layout_slide(slide, L, sc)[4] <= L.bottom:
            return sc
    print(f"警告: 「{slide.get('heading', '')}」は文字を小さくしても黒板からはみ出します。"
          "行を減らすかスライドを分けてください", file=sys.stderr)
    return 0.7


def place_slide(slide, L, scale, page_label):
    """縦型は、板書のかたまりを安全領域の上下中央より少し上に置く。"""
    y_off = 0.0
    if L.vertical:
        h = layout_slide(slide, L, scale)[4] - L.top
        y_off = max(0.0, (L.bottom - L.top - h) * 0.4)
    return layout_slide(slide, L, scale, page_label, y_off)


# ================================================================ チョーク・黒板消し
def chalk_sprite(scale):
    Lc, Hc = int(100 * scale), int(20 * scale)
    s = Image.new("RGBA", (Lc, Hc), (0, 0, 0, 0))
    arr = np.zeros((Hc, Lc, 4), np.float32)
    grad = np.linspace(232, 196, Lc)[None, :]
    cyl = (1.0 - 0.25 * (np.linspace(-1, 1, Hc) ** 2))[:, None]
    tone = grad * cyl
    noise = np.random.default_rng(3).normal(0, 5, (Hc, Lc))
    for c, k in enumerate([1.0, 1.0, 0.97]):
        arr[..., c] = tone * k + noise
    arr[..., 3] = 255
    s = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")
    mask = Image.new("L", (Lc, Hc), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle((Hc // 3, 0, Lc - 1, Hc - 1), radius=Hc // 3, fill=255)
    md.polygon([(0, Hc * 0.35), (Hc // 3 + 2, 0), (Hc // 3 + 2, Hc - 1), (0, Hc * 0.65)], fill=255)
    s.putalpha(mask)
    big = Image.new("RGBA", (Lc * 2 + 20, Lc * 2 + 20), (0, 0, 0, 0))
    c0 = Lc + 10
    big.paste(s, (c0, c0 - Hc // 2), s)
    big = big.rotate(-38, resample=Image.BICUBIC, center=(c0, c0))
    return np.asarray(big).astype(np.float32), (c0, c0)


def eraser_sprite(W, H):
    ew, eh = int(min(W, H) * 0.26), int(min(W, H) * 0.095)
    im = Image.new("RGBA", (ew + 16, eh + 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((10, 12, ew + 10, eh + 12), radius=eh // 4, fill=(0, 0, 0, 90))  # 影
    d.rounded_rectangle((2, 2, ew, eh), radius=eh // 4, fill=(120, 84, 52, 255))
    d.rounded_rectangle((2, 2, ew, eh * 0.55), radius=eh // 4, fill=(146, 104, 66, 255))
    d.line((eh // 4, 4, ew - eh // 4, 4), fill=(186, 146, 104, 255), width=3)
    d.rounded_rectangle((ew * 0.3, eh * 0.22, ew * 0.7, eh * 0.4), radius=4,
                        fill=(90, 60, 36, 255))
    d.rounded_rectangle((6, eh * 0.78, ew - 4, eh), radius=eh // 6, fill=(150, 150, 146, 255))
    return np.asarray(im).astype(np.float32), ew, eh


def paste_sprite(frame, sprite, ox, oy):
    sh, sw = sprite.shape[:2]
    H, W = frame.shape[:2]
    ox, oy = int(ox), int(oy)
    x0, y0, x1, y1 = max(0, ox), max(0, oy), min(W, ox + sw), min(H, oy + sh)
    if x1 <= x0 or y1 <= y0:
        return
    sp = sprite[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
    a = sp[..., 3:4] / 255.0
    frame[y0:y1, x0:x1] = frame[y0:y1, x0:x1] * (1 - a) + sp[..., :3] * a


def paste_chalk(frame, sprite, tip, x, y):
    # 落ち影
    sh = sprite.copy()
    sh[..., :3] = 0
    sh[..., 3] *= 0.3
    paste_sprite(frame, sh, x - tip[0] + 6, y - tip[1] + 9)
    paste_sprite(frame, sprite, x - tip[0], y - tip[1])


def eraser_path(er, W, H):
    """0..1 の進み具合 → 黒板消しの中心。縦に往復しながら右へ。"""
    ew = min(W, H) * 0.26
    sweeps = max(4, math.ceil(1.1 * W / (ew * 0.8)))
    x = W * (-0.03 + 1.1 * er)
    ph = (er * sweeps) % 2
    tri = ph if ph < 1 else 2 - ph
    tri = tri * tri * (3 - 2 * tri)
    y = H * (0.08 + 0.84 * tri)
    return x, y


ERASE_SWEEPS = lambda W, H: max(4, math.ceil(1.1 * W / (min(W, H) * 0.26 * 0.8)))


# ================================================================ 音（チョーク・黒板消し）
def chalk_tick(rng, dur):
    n = int(SR * dur)
    noise = rng.normal(0, 1, n)
    # 高域を強めたかすれ音
    hp = np.diff(noise, prepend=0)
    k = int(rng.integers(3, 7))
    bp = hp - np.convolve(hp, np.ones(k) / k, "same")
    t = np.arange(n) / SR
    env = (1 - np.exp(-t / 0.002)) * np.exp(-t / (dur * 0.35))
    gran = (rng.random(n) < 0.25) * 0.6 + 0.4  # ザラザラ
    click = np.zeros(n)
    m = min(n, int(SR * 0.006))
    click[:m] = rng.normal(0, 1, m) * np.exp(-np.arange(m) / (SR * 0.0015)) * 1.6
    return (bp * env * gran + click) * rng.uniform(0.7, 1.0)


def eraser_sound(rng, dur, sweeps):
    n = int(SR * dur)
    noise = rng.normal(0, 1, n)
    lp = np.convolve(noise, np.ones(18) / 18, "same")
    t = np.arange(n) / SR
    mod = 0.35 + 0.65 * np.abs(np.sin(np.pi * sweeps * t / dur))
    env = np.minimum(1, t / 0.05) * np.minimum(1, (dur - t) / 0.1)
    return lp * mod * env * 2.2


def build_sfx(timeline, total, rng, sweeps=7):
    out = np.zeros(int(SR * (total + 1)))
    last = -1.0
    for kind, t0, dur in timeline:
        if kind == "char":
            # 1文字に1〜2回。1秒に9回を超えないように間引く
            for j in range(1 if dur < 0.1 else 2):
                tt = t0 + j * dur * 0.5 + rng.uniform(0, 0.02)
                if tt - last < 0.11:
                    continue
                last = tt
                tk = chalk_tick(rng, rng.uniform(0.035, 0.07))
                i = int(tt * SR)
                out[i:i + len(tk)] += tk[: len(out) - i] * 0.22
        elif kind == "line":
            n = int(SR * dur)
            noise = rng.normal(0, 1, n)
            hp = np.diff(noise, prepend=0)
            t = np.arange(n) / SR
            env = np.minimum(1, t / 0.02) * np.minimum(1, (dur - t) / 0.03).clip(0)
            g = (rng.random(n) < 0.3) * 0.6 + 0.4
            i = int(t0 * SR)
            out[i:i + n] += (hp * env * g)[: len(out) - i] * 0.06
        elif kind == "erase":
            s = eraser_sound(rng, dur, sweeps)
            i = int(t0 * SR)
            out[i:i + len(s)] += s[: len(out) - i] * 0.12 * min(1.0, dur / 1.7)
    # 教室の空気感（ごく小さいノイズ）で完全な無音をなくす
    room = np.convolve(rng.normal(0, 1, len(out)), np.ones(60) / 60, "same")
    out += room * 0.012
    return out


def write_wav(path, x):
    x = np.clip(x, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def ffprobe_dur(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(out.stdout.strip())


def srt_time(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def subtitle_image(text, W, H, vertical):
    size = int(W * 0.052) if vertical else int(H * 0.045)
    font = ImageFont.truetype(FONT, size)
    maxw = W * (0.8 if vertical else 0.7)
    lines = ["".join(c for c, _ in l) for l in wrap_chars([(c, None) for c in text], font, maxw, 1.0)][:2]
    lw = max(font.getlength(l) for l in lines)
    pad = size * 0.45
    bw, bh = int(lw + pad * 2), int(len(lines) * size * 1.35 + pad * 1.4)
    im = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=int(size * 0.3), fill=(0, 0, 0, 120))
    for i, l in enumerate(lines):
        x = (bw - font.getlength(l)) / 2
        y = pad * 0.6 + i * size * 1.35
        d.text((x, y), l, font=font, fill=(255, 255, 255, 255),
               stroke_width=max(2, size // 14), stroke_fill=(0, 0, 0, 255))
    return np.asarray(im).astype(np.float32)


# ================================================================ ナレーション
def say_items(lesson):
    """ナレーション文を持つ場所を順に返す: (dict, 文のキー, 音声のキー)。"""
    for sl in lesson["slides"]:
        if sl.get("heading_say"):
            yield sl, "heading_say", "heading_audio"
        for it in sl.get("items", []):
            if isinstance(it, dict) and it.get("say"):
                yield it, "say", "audio"


def trim_silence(src, dst):
    af = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
          "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08,"
          "areverse")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af", af,
                    "-ar", str(SR), "-ac", "1", dst], check=True)


def tts_openjtalk(text, path, speed, pitch):
    import pyopenjtalk
    x, sr = pyopenjtalk.tts(plain(text).replace("|", ""), speed=speed, half_tone=pitch)
    x = x / max(1e-6, np.abs(x).max()) * 0.85
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def prepare_voice(lesson, base_dir, out):
    """ナレーション音声を用意する。
    1. @audio で指定した音声
    2. voice_dir のフォルダにある音声を、ナレーション文の順に割り当て（001.wav, 002.wav …）
    3. どちらもなければ合成音声（Open JTalk）で作る（voice: none で無効）
    前後の無音は切り詰める。"""
    items = list(say_items(lesson))
    if not items:
        return
    cache = os.path.splitext(out)[0] + "_voice"
    os.makedirs(cache, exist_ok=True)
    files = []
    if lesson.get("voice_dir"):
        vd = os.path.join(base_dir, lesson["voice_dir"])
        files = sorted(f for f in os.listdir(vd)
                       if f.lower().endswith((".wav", ".mp3", ".m4a", ".ogg")))
        files = [os.path.join(vd, f) for f in files]
        if len(files) != len(items):
            print(f"警告: ナレーション文は{len(items)}個、音声ファイルは{len(files)}個です。"
                  "順番に割り当てます", file=sys.stderr)
    engine = lesson.get("voice", "openjtalk")
    speed = float(lesson.get("voice_speed", 1.1))
    pitch = float(lesson.get("voice_pitch", 0.0))
    for n, (d, sk, ak) in enumerate(items):
        src = None
        if d.get(ak):
            src = os.path.join(base_dir, d[ak])
        elif n < len(files):
            src = files[n]
        elif engine == "openjtalk":
            src = os.path.join(cache, f"tts_{n + 1:03d}.wav")
            print(f"\r合成音声を作成中 {n + 1}/{len(items)}", end="", file=sys.stderr)
            tts_openjtalk(d[sk], src, speed, pitch)
        if src:
            dst = os.path.join(cache, f"{n + 1:03d}.wav")
            trim_silence(src, dst)
            d[ak] = dst
    print("", file=sys.stderr)


# ================================================================ 本体
def render(lesson, out, base_dir):
    vertical = lesson.get("format") == "vertical" or lesson.get("size") == "vertical"
    W, H = (1080, 1920) if vertical else (1920, 1080)
    if isinstance(lesson.get("size"), str) and "x" in lesson["size"]:
        W, H = map(int, lesson["size"].split("x"))
        vertical = H > W
    fps = int(lesson.get("fps", 30))
    speed = float(lesson.get("speed", 1.6 if vertical else 1.0))
    char_time = float(lesson.get("char_time", 0.085)) / speed
    L = Layout(W, H, vertical)
    rng = np.random.default_rng(11)

    board = make_board(W, H)
    tex = chalk_texture(H, W, 7)
    cs, ctip = chalk_sprite(min(W, H) / 1080)
    es, ew, eh = eraser_sprite(W, H)
    erase_t = float(lesson.get("erase_time", 1.0 if vertical else 2.0))
    n_sl = len(lesson["slides"])
    show_pages = lesson.get("page_numbers", n_sl > 1 and not vertical)
    first_instant = lesson.get("hook_instant", vertical)
    prepare_voice(lesson, base_dir, out)
    # 文字の大きさはできるだけ全スライドでそろえる（内容の多いスライドだけ小さくする）
    scales = [max_scale(sl, L) for sl in lesson["slides"]]
    target = min([sc for sc in scales if sc >= 1.0] or [min(scales)])

    plan = []
    has_voice = False
    for si, slide in enumerate(lesson["slides"]):
        label = f"{si + 1} / {n_sl}" if show_pages else None
        tl, ll, groups, pstrokes, _ = place_slide(slide, L, min(target, scales[si]), label)
        tarr, larr = np.asarray(tl).astype(np.float32), np.asarray(ll).astype(np.float32)
        ta = np.asarray(Image.fromarray(tarr[..., 3].astype(np.uint8))
                        .filter(ImageFilter.MaxFilter(3)), np.float32) / 255.0
        ta = np.minimum(ta, blur(tarr[..., 3] / 255.0, 0.8) * 1.6)
        la = larr[..., 3] / 255.0
        ta_t = ta * tex
        la_t = la * tex
        tglow, lglow = blur(ta_t, 2.5), blur(la_t, 2.5)
        ta_t = np.clip(ta_t * 0.9 + tglow * 0.35, 0, 1)
        la_t = np.clip(la_t * 0.9 + lglow * 0.35, 0, 1)
        shadow = np.roll(blur(np.maximum(ta, la), 3), 2, axis=0) * 0.35
        # 文字の複雑さ（画素数）で書く時間を変える
        cs_px = []
        for g in groups:
            for s in g["strokes"]:
                if s.kind == "char":
                    x0, y0, x1, y1 = s.box
                    cs_px.append(float(np.count_nonzero(ta[y0:y1, x0:x1] > 0.3)))
        med = np.median(cs_px) if cs_px else 1.0
        instant = slide.get("instant") or (si == 0 and first_instant)
        t = 0.0 if instant else 0.25
        timeline = []
        srt = []
        for g in groups:
            base_durs = []
            for s in g["strokes"]:
                if s.kind == "char":
                    x0, y0, x1, y1 = s.box
                    px = float(np.count_nonzero(ta[y0:y1, x0:x1] > 0.3))
                    k = np.clip(0.7 + 0.6 * px / med, 0.7, 1.5) * rng.uniform(0.9, 1.1)
                    base_durs.append(char_time * k)
                    hh, ww = y1 - y0, x1 - x0
                    yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
                    s.field = xx / max(ww, 1) * 0.65 + yy / max(hh, 1) * 0.35
                else:
                    base_durs.append(s.weight / speed)
            write = sum(base_durs) + sum(s.gap for s in g["strokes"]) / speed
            adur = 0.0
            if g.get("audio"):
                g["audio"] = os.path.join(base_dir, g["audio"])
                adur = ffprobe_dur(g["audio"])
                has_voice = True
            factor = 1.0
            if adur:  # ナレーションの7割の時間で書き終える
                factor = float(np.clip(adur * 0.7 / max(write, 0.01), 0.55, 1.8))
            g_start = t
            for s, bd in zip(g["strokes"], base_durs):
                s.start = t if not instant else 0.0
                s.dur = bd * factor if not instant else 0.0
                if not instant:
                    timeline.append(("char" if s.kind == "char" else "line", t, s.dur))
                    t += s.dur + s.gap / speed * factor
            if instant:  # 板書は最初からあるが、ナレーションは順に流す
                g_end = g_start + (adur + 0.35 if adur else 0.0)
            else:
                g_end = max(t, g_start + adur) + (0.35 if adur else g["pause"] / speed)
            if g.get("say"):
                srt.append([g_start, max(g_end, g_start + adur) - 0.05, g["say"], g])
            g["start"] = g_start
            t = g_end
        for s in pstrokes:
            s.start, s.dur = 0.0, 0.0
        write_t = t
        # 書き終えてからの静止
        default_hold = (1.2 if any(g.get("audio") for g in groups) else
                        (1.5 if vertical else 2.2))
        hold = float(slide.get("hold", default_hold))
        if instant and not any(g.get("audio") for g in groups):
            hold = float(slide.get("hold", 3.0))
        dur = write_t + hold
        strokes = pstrokes + [s for g in groups for s in g["strokes"]]
        plan.append(dict(trgb=tarr[..., :3], ta=ta_t, lrgb=larr[..., :3], la=la_t,
                         shadow=shadow, strokes=strokes, dur=dur, groups=groups,
                         timeline=timeline, srt=srt,
                         ghost_src=blur(np.maximum(ta, la), 8, down=2)))

    starts, t = [], 0.0
    for i, p in enumerate(plan):
        starts.append(t)
        t += p["dur"] + (erase_t if i < len(plan) - 1 else 0)
    total = t + 0.3
    nframes = int(total * fps)

    # 焼き込み字幕（縦型は標準でオン）
    subs = []
    if lesson.get("subtitles", vertical):
        for i, p in enumerate(plan):
            for a, b, text, _ in p["srt"]:
                img = subtitle_image(plain(text), W, H, vertical)
                ox = (W - img.shape[1]) / 2
                oy = H * (0.745 if vertical else 0.84)
                subs.append((starts[i] + a, starts[i] + b, img, ox, oy))

    # 消し跡を重ねた黒板（スライドごと）
    boards = []
    ghost = np.zeros((H, W), np.float32)
    for i, p in enumerate(plan):
        g = ghost[..., None]
        boards.append(board * (1 - g) + GHOST_RGB * g)
        ghost = np.clip(ghost * 0.25 + p["ghost_src"] * 0.05, 0, 0.06)

    tmp_video = out + ".video.mp4"
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264",
         "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(fps), tmp_video],
        stdin=subprocess.PIPE)

    cur = -1
    pen = None
    erase_mask = None
    thumb = None
    for fi in range(nframes):
        ft = fi / fps
        si = max(i for i, s in enumerate(starts) if s <= ft)
        p = plan[si]
        lt = ft - starts[si]
        if si != cur:
            cur = si
            done_t = np.zeros((H, W), np.float32)
            done_l = np.zeros((H, W), np.float32)
            applied = set()
            erase_mask = np.zeros((H, W), np.float32)
            erase_prev = 0.0
        mt, ml = done_t.copy(), done_l.copy()
        active_pen = None
        last_end = None
        next_start = None
        for idx, s in enumerate(p["strokes"]):
            if idx in applied:
                last_end = s
                continue
            if lt < s.start:
                next_start = s
                break
            x0, y0, x1, y1 = s.box
            x0, y0 = max(0, x0), max(0, y0)
            r = 1.0 if s.dur <= 0 else min(1.0, (lt - s.start) / s.dur)
            tgt_done = done_t if s.layer == "t" else done_l
            tgt = mt if s.layer == "t" else ml
            if r >= 1.0:
                tgt_done[y0:y1, x0:x1] = 1.0
                tgt[y0:y1, x0:x1] = 1.0
                applied.add(idx)
                last_end = s
                continue
            if s.kind == "char":
                f = s.field[: y1 - y0, : x1 - x0]
                part = 1 - smoothstep(r * 1.15 - 0.15, r * 1.15 + 0.03, f)
                tgt[y0:y1, x0:x1] = np.maximum(tgt[y0:y1, x0:x1], part)
                hh, ww = y1 - y0, x1 - x0
                e = r * 1.15
                active_pen = (x0 + ww * min(1, e / 0.65 * 0.75 + 0.1),
                              y0 + hh * (0.35 + 0.4 * r))
            else:
                (ax, ay), (bx, by) = s.pen_from, s.pen_to
                px, py = ax + (bx - ax) * r, ay + (by - ay) * r
                if s.kind == "hline":
                    lo, hi = sorted([ax, px])
                    tgt[y0:y1, max(0, int(lo) - 4):int(hi) + 1] = 1.0
                else:
                    lo, hi = sorted([ay, py])
                    tgt[max(0, int(lo) - 4):int(hi) + 1, x0:x1] = 1.0
                active_pen = (px, py)
            break

        def stroke_pen(s, end):
            if s.kind == "char":
                x0, y0, x1, y1 = s.box
                return ((x1 if end else x0 + (x1 - x0) * 0.1), (y0 + y1) / 2)
            return s.pen_to if end else s.pen_from

        if active_pen is not None:
            pen = active_pen
        elif last_end is not None and next_start is not None and last_end.dur > 0:
            a = stroke_pen(last_end, True)
            b = stroke_pen(next_start, False)
            gap = next_start.start - (last_end.start + last_end.dur)
            u = np.clip((lt - last_end.start - last_end.dur) / max(gap, 1e-3), 0, 1)
            u = u * u * (3 - 2 * u)
            pen = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u - math.sin(u * math.pi) * H * 0.02)
        elif last_end is not None and next_start is None and last_end.dur > 0:
            # 書き終えたらチョーク受けに戻す
            a = stroke_pen(last_end, True)
            b = (W * 0.86, H * 0.985)
            u = np.clip((lt - last_end.start - last_end.dur - 0.25) / 0.9, 0, 1)
            u = u * u * (3 - 2 * u)
            pen = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u) if u < 1 else None
        else:
            pen = None

        base = boards[si]
        erasing = lt > p["dur"] and si < len(plan) - 1
        vis = 1.0
        if erasing:
            er = min(1.0, (lt - p["dur"]) / erase_t)
            # 前回からの軌跡を消しマスクに足す
            for k in range(12):
                u = erase_prev + (er - erase_prev) * (k + 1) / 12
                ex, ey = eraser_path(u, W, H)
                ey0, ey1 = int(max(0, ey - eh * 0.6)), int(min(H, ey + eh * 0.6))
                ex0, ex1 = int(max(0, ex - ew * 0.5)), int(min(W, ex + ew * 0.5))
                erase_mask[ey0:ey1, ex0:ex1] = 1.0
            erase_prev = er
            E = blur(erase_mask, min(W, H) * 0.025, down=4)
            E = np.maximum(E, smoothstep(0.93, 1.0, er))  # 最後は確実に消す
            nb = boards[si + 1]
            base = base * (1 - E[..., None]) + nb * E[..., None]
            vis = (1 - E)
        frame = base * (1 - (p["shadow"] * np.maximum(mt, ml) * vis ** 3)[..., None])
        la = (p["la"] * ml * vis)[..., None]
        frame = frame * (1 - la) + p["lrgb"] * la
        ta = (p["ta"] * mt * vis)[..., None]
        frame = frame * (1 - ta) + p["trgb"] * ta
        if erasing:
            ex, ey = eraser_path(er, W, H)
            spr = es
            paste_sprite(frame, spr, ex - spr.shape[1] / 2, ey - spr.shape[0] / 2)
        elif pen is not None:
            paste_chalk(frame, cs, ctip, pen[0], pen[1])
        for a0, a1, img, ox, oy in subs:  # 焼き込み字幕
            if a0 <= ft < a1:
                paste_sprite(frame, img, ox, oy)
        f8 = np.clip(frame, 0, 255).astype(np.uint8)
        if si == 0 and thumb is None and lt >= p["dur"] - 0.05:
            thumb = f8.copy()
        ff.stdin.write(f8.tobytes())
        if fi % (fps * 5) == 0:
            print(f"\r描画中 {fi * 100 // nframes}%", end="", file=sys.stderr)
    ff.stdin.close()
    ff.wait()
    print("\r描画完了      ", file=sys.stderr)

    stem = os.path.splitext(out)[0]
    if thumb is not None:
        Image.fromarray(thumb).save(stem + ".jpg", quality=92)

    # ---- 字幕
    srt_items = []
    for i, p in enumerate(plan):
        for a, b, text, _ in p["srt"]:
            srt_items.append((starts[i] + a, starts[i] + b, plain(text)))
    if srt_items:
        with open(stem + ".srt", "w", encoding="utf-8") as f:
            for n, (a, b, text) in enumerate(srt_items, 1):
                f.write(f"{n}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n\n")

    # ---- 音
    timeline = []
    for i, p in enumerate(plan):
        timeline += [(k, starts[i] + a, d) for k, a, d in p["timeline"]]
        if i < len(plan) - 1:
            timeline.append(("erase", starts[i] + p["dur"], erase_t))
    sfx_path = stem + ".sfx.wav"
    sfx = build_sfx(timeline, total, rng, ERASE_SWEEPS(W, H)) if lesson.get("chalk_sound", True) else \
        np.zeros(int(SR * total))
    write_wav(sfx_path, sfx)
    inputs = ["-i", sfx_path]
    chains, labels, idx = [], [], 1
    sfx_gain = lesson.get("chalk_volume", 0.25 if has_voice else 1.0)
    chains.append(f"[1:a]volume={sfx_gain}[s]")
    labels.append("[s]")
    idx = 2
    for i, p in enumerate(plan):
        for g in p["groups"]:
            if g.get("audio"):
                inputs += ["-i", g["audio"]]
                ms = int((starts[i] + g["start"]) * 1000)
                chains.append(f"[{idx}:a]aresample={SR},adelay={ms}|{ms}[v{idx}]")
                labels.append(f"[v{idx}]")
                idx += 1
    if lesson.get("bgm"):
        inputs += ["-stream_loop", "-1", "-i", os.path.join(base_dir, lesson["bgm"])]
        chains.append(f"[{idx}:a]volume={lesson.get('bgm_volume', 0.06)}[bgm]")
        labels.append("[bgm]")
    lufs = -14 if has_voice else -20
    chains.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0,"
                  f"loudnorm=I={lufs}:TP=-1.5:LRA=11,aresample={SR}[aout]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_video, *inputs,
                    "-filter_complex", ";".join(chains), "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ac", "2",
                    "-t", f"{total:.2f}", out], check=True)
    os.remove(tmp_video)
    os.remove(sfx_path)
    print(f"完成: {out}（{total:.1f}秒）", file=sys.stderr)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = [a for a in sys.argv[1:] if a.startswith("--")]
    if len(args) < 2:
        print(__doc__)
        sys.exit(1)
    src, out = args
    if src.endswith(".json"):
        lesson = json.load(open(src, encoding="utf-8"))
    else:
        lesson = load_markdown(src)
    if "--vertical" in flags:
        lesson["format"] = "vertical"
        lesson.pop("size", None)
    if "--export-say" in flags:  # ナレーション文を1行ずつ書き出す（VOICEVOX などに読み込ませる用）
        path = os.path.splitext(out)[0] + ".say.txt"
        with open(path, "w", encoding="utf-8") as f:
            for d, sk, _ in say_items(lesson):
                f.write(plain(d[sk]).replace("|", "") + "\n")
        print(f"書き出しました: {path}", file=sys.stderr)
        return
    if "--horizontal" in flags:
        lesson["format"] = "horizontal"
        lesson.pop("size", None)
    render(lesson, out, os.path.dirname(os.path.abspath(src)))


if __name__ == "__main__":
    main()
