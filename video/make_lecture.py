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
READING = re.compile(r"\{([^{}|]+)\|([^{}]+)\}")


def display_text(t):
    """{表記|読み} → 表記"""
    return READING.sub(r"\1", t)


def speech_text(t):
    """{表記|読み} → 読み（合成音声に渡す文）"""
    return READING.sub(r"\2", t)


def parse_inline(text, base):
    """**黄色**  ==ピンク==  __水色__ の色指定を (文字, 色) の列にする。"""
    text = display_text(text)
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
    return re.sub(r"\*\*|==|__", "", display_text(text))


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
                elif parts[0] == "thumbnail":  # 動画には入れず、サムネイル画像だけ作る
                    slide["thumbnail"] = True
                    slide["instant"] = True
                elif parts[0] == "chapter":  # [chapter] / [chapter タイトル]
                    slide["chapter"] = " ".join(parts[1:]) or True
                elif len(parts) > 1:
                    slide[parts[0]] = float(parts[1])
            continue
        if s.startswith("> "):  # 直前の行のナレーション
            if slide["items"]:
                # ナレーションのない行が続いていたら、まとめて1つのナレーションで書く
                its = slide["items"]
                k = len(its) - 1
                if not its[k].get("say"):
                    while k > 0 and not any(its[k - 1].get(x) for x in ("say", "join", "audio")):
                        k -= 1
                for j in range(k + 1, len(its)):
                    its[j]["join"] = True
                its[k]["say"] = (its[k].get("say", "") + s[2:]).strip()
            else:
                slide["heading_say"] = (slide.get("heading_say", "") + s[2:]).strip()
            continue
        if s.startswith("@image ") or s.startswith("@clip "):
            # @image 画像.png  /  @clip 動画.mp4 3-9 （3秒目から9秒目まで）
            kind, rest = s.split(" ", 1)
            parts = rest.strip().split()
            item = {"text": "", "media": parts[0], "kind": kind[1:]}
            try:  # 縦長か横長かで、黒板の文字の幅を変える
                mp = os.path.join(os.path.dirname(os.path.abspath(path)), parts[0])
                mw, mh = probe_size(mp) if kind == "@clip" else Image.open(mp).size
                item["aspect"] = mw / mh
            except Exception:
                item["aspect"] = 4 / 3
            if kind == "@clip" and len(parts) > 1 and "-" in parts[1]:
                a, b = parts[1].split("-")
                item["range"] = (float(a), float(b))
            slide["items"].append(item)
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
        elif s.startswith("-> "):  # 流れ図： -> A | B | C
            slide["items"].append({"text": "", "flow": [x.strip() for x in s[3:].split("|")]})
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
    media_items = [it for it in slide.get("items", []) if isinstance(it, dict) and it.get("media")]
    if media_items:  # 写真・動画は右側に貼る。文字は左側に書く（縦長の動画なら文字を広く）
        portrait = media_items[0].get("aspect", 4 / 3) < 1
        split = 0.66 if portrait else 0.5
        media_x0 = L.pad_l + maxw * (split if not L.vertical else 0.0)
        maxw_text = maxw * (split - 0.03) if not L.vertical else maxw
    else:
        maxw_text = maxw
    y = L.top
    rng = np.random.default_rng(len(slide.get("heading", "")) + 7)

    def text_line(chars, x, y, size, strokes):
        font = ImageFont.truetype(FONT, int(size))
        cx = x
        bottom = y
        prev = ""
        for ch, col in chars:
            cw = font.getlength(ch)
            if prev == "・" and ch in "「『（":  # 「・「」の二重の空きを詰める
                cx -= cw * 0.45
            prev = ch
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

    # ---- 見出し（位置は常に上で固定。下げるのは本文だけ）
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

    y += y_off
    # ---- 本文
    centered = False
    media_y = y
    for it in slide.get("items", []):
        if isinstance(it, str):
            it = {"text": it}
        if it.get("media"):  # 写真・動画（マグネットで留めた写真の見た目）
            if L.vertical:
                mx0, my0, mx1, my1 = L.pad_l, y, W - L.pad_r, min(L.bottom, y + (W - L.pad_l - L.pad_r) * 0.75)
                y = my1 + L.body * 0.5
            else:
                top_m = L.top if it.get("aspect", 4 / 3) < 1 else media_y + L.body * 0.2
                mx0, my0, mx1, my1 = media_x0, top_m, W - L.pad_r, L.bottom - L.body * 0.1
            st = Stroke("m", (int(mx0), int(my0), int(mx1), int(my1)), 0.35, "media")
            st.media = it
            groups.append(dict(strokes=[st], say=it.get("say"), audio=it.get("audio"),
                               pause=it.get("pause", 0.5)))
            continue
        if it.get("flow"):  # 流れ図：箱を矢印でつなぐ
            size = L.body * scale * 0.95
            font = ImageFont.truetype(FONT, int(size))
            n = len(it["flow"])
            arrow = size * 1.6
            pad = size * 0.45
            widths = [font.getlength(display_text(t)) * track + pad * 2 for t in it["flow"]]
            total_w = sum(widths) + arrow * (n - 1)
            if total_w > maxw_text:  # 入りきらないときは小さくする
                k = maxw_text / total_w
                size *= k
                font = ImageFont.truetype(FONT, int(size))
                arrow, pad = arrow * k, pad * k
                widths = [w * k for w in widths]
                total_w = maxw_text
            x = L.pad_l + (maxw_text - total_w) / 2
            fb = font.getbbox("あ")
            strokes = []
            bh = size * 1.25 + pad
            y0, y1 = y + fb[1] - pad * 0.7, y + fb[1] - pad * 0.7 + bh
            bc = it.get("box_color", "blue")
            lw = max(4, size / 11)
            for k_, t in enumerate(it["flow"]):
                bx0, bx1 = x, x + widths[k_]
                # 人が書く順番：先に文字、あとで囲む
                text_line(parse_inline(t, "white"), bx0 + pad, y, size, strokes)
                chalk_line(bx0, y0, bx1, y0, bc, lw, 0.2, strokes)
                chalk_line(bx1, y0, bx1, y1, bc, lw, 0.1, strokes)
                chalk_line(bx1, y1, bx0, y1, bc, lw, 0.2, strokes)
                chalk_line(bx0, y1, bx0, y0, bc, lw, 0.1, strokes)
                x = bx1
                if k_ < n - 1:
                    ay = (y0 + y1) / 2
                    ax0, ax1 = x + arrow * 0.15, x + arrow * 0.85
                    aw = lw * 1.5
                    chalk_line(ax0, ay, ax1, ay, "yellow", aw, 0.15, strokes)
                    chalk_line(ax1 - size * 0.35, ay - size * 0.3, ax1, ay, "yellow", aw, 0.08, strokes)
                    chalk_line(ax1 - size * 0.35, ay + size * 0.3, ax1, ay, "yellow", aw, 0.08, strokes)
                    x += arrow
            y = y1 + size * 0.7
            if it.get("join") and len(groups) > (1 if slide.get("heading") else 0):
                groups[-1]["strokes"] += strokes
            else:
                groups.append(dict(strokes=strokes, say=it.get("say"), audio=it.get("audio"),
                                   pause=it.get("pause", 0.5)))
            continue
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
        lines = wrap_chars(chars, font, maxw_text - indent - (size * 0.4 if it.get("box") else 0), track)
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
            y += size * 1.3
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
        y += size * it.get("gap", 0.22)
        if it.get("join") and len(groups) > (1 if slide.get("heading") else 0):
            groups[-1]["strokes"] += strokes  # 前の行と同じナレーションで書く
        else:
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


def max_scale(slide, L, top=1.15):
    """はみ出さない最大の文字倍率。"""
    for sc in [x for x in [1.8, 1.6, 1.45, 1.3] if x <= top] + \
            [1.15, 1.1, 1.05, 1.0, 0.95, 0.9, 0.85, 0.8, 0.75, 0.7]:
        if layout_slide(slide, L, sc)[4] <= L.bottom:
            return sc
    print(f"警告: 「{slide.get('heading', '')}」は文字を小さくしても黒板からはみ出します。"
          "行を減らすかスライドを分けてください", file=sys.stderr)
    return 0.7


def place_slide(slide, L, scale, page_label):
    """縦型は、板書のかたまりを安全領域の上下中央より少し上に置く。
    横型も、板書が少ないときは少し下げて、黒板の下が空きすぎないようにする。"""
    y_off = 0.0
    h = layout_slide(slide, L, scale)[4] - L.top
    has_media = any(isinstance(it, dict) and it.get("media") for it in slide.get("items", []))
    if L.vertical:
        y_off = max(0.0, (L.bottom - L.top - h) * 0.4)
    elif h < (L.bottom - L.top) * 0.6 and not has_media:
        y_off = (L.bottom - L.top - h) * 0.2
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


def erase_sweeps(W, H, var=0):
    return max(4, math.ceil(1.1 * W / (min(W, H) * 0.26 * 0.8))) + (var % 3) - 1


def eraser_path(er, W, H, var=0):
    """0..1 の進み具合 → 黒板消しの中心。上下に1往復するごとに右へずれる。
    var でスライドごとに往復回数・振れ方を少し変える。"""
    ew = min(W, H) * 0.26
    sweeps = erase_sweeps(W, H, var)
    k = er * sweeps
    step = math.floor(k)
    frac = k - step
    # 往復の終わり際に次の列へ移る（拭き残しの三角形を作らない）
    shift = smoothstep(0.75, 1.0, frac)
    x = -0.03 * W + (step + float(shift)) * (1.1 * W / sweeps) + ew * 0.35
    tri = frac * 2 if frac < 0.5 else 2 - frac * 2
    tri = tri * tri * (3 - 2 * tri)
    if step % 2 == 1:
        tri = 1 - tri
    wob = 0.015 * math.sin(var * 1.7 + k * 2.1)
    y = H * (0.03 + 0.94 * tri + wob)
    return x, y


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
            sw = sweeps(t0) if callable(sweeps) else sweeps
            s = eraser_sound(rng, dur, sw) * rng.uniform(0.85, 1.1)
            i = int(t0 * SR)
            out[i:i + len(s)] += s[: len(out) - i] * 0.2 * min(1.0, dur / 1.3)
    # 教室の空気感（ごく小さいノイズ）で完全な無音をなくす
    room = np.convolve(rng.normal(0, 1, len(out)), np.ones(60) / 60, "same")
    out += room * 0.035
    return out


def builtin_bgm(seconds, seed=5):
    """著作権の心配がない、やわらかいピアノ風のBGMをその場で作る。
    80BPM・16小節で1周し、8小節ごとに伴奏の型や音域を変えて単調さを減らす。"""
    bpm = 80
    beat = 60 / bpm
    bar = beat * 4
    prog = [[60, 64, 67, 72], [57, 60, 64, 69], [53, 57, 60, 65], [55, 59, 62, 67],   # C Am F G
            [52, 55, 60, 64], [57, 60, 64, 69], [50, 53, 57, 62], [55, 59, 62, 67],   # Em Am Dm G
            [53, 57, 60, 65], [55, 59, 62, 67], [52, 55, 60, 64], [57, 60, 64, 69],   # F G Em Am
            [50, 53, 57, 62], [55, 59, 62, 67], [53, 57, 60, 65], [55, 59, 62, 65]]   # Dm G F G7
    patterns = [[0, 2, 1, 3, 2, 1, 3, 2], [0, 1, 2, 3, 2, 1, 2, 3],
                [1, 3, 2, 3, 0, 3, 2, 3], [0, 2, 3, 2, 1, 2, 3, 1]]
    n_bars = len(prog)
    L = int(SR * bar * n_bars)
    loop = np.zeros(L + SR * 3)
    rng = np.random.default_rng(seed)

    def note(midi, dur, amp):
        f = 440 * 2 ** ((midi - 69) / 12)
        n = int(SR * dur)
        t = np.arange(n) / SR
        env = np.exp(-t / (dur * 0.45)) * np.minimum(1, t / 0.006)
        tone = np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t) * np.exp(-t / 0.3) \
            + 0.1 * np.sin(6 * np.pi * f * t) * np.exp(-t / 0.12)
        return tone * env * amp

    def put(x, t0):
        i = int(t0 * SR)
        loop[i:i + len(x)] += x[: len(loop) - i]

    for b, ch in enumerate(prog):
        t0 = b * bar
        section = b // 4
        pat = patterns[section % len(patterns)]
        if section != 1:  # 2つ目の4小節はベースを抜いて軽く
            put(note(ch[0] - 12, bar * 0.95, 0.45), t0)
        octave = 12 if section == 2 else 0
        for k, idx in enumerate(pat):
            if section == 3 and k % 4 == 3:
                continue  # 休符で息つぎ
            nt = note(ch[idx] + octave, beat * 1.5, 0.2 * rng.uniform(0.75, 1.0))
            put(nt, t0 + k * beat / 2 + rng.uniform(0, 0.012))
        if b % 4 == 3:  # 4小節ごとに高い音を1つ
            put(note(ch[3] + 12, beat * 2, 0.1), t0 + beat * 3)
    tail = loop[L:]
    loop = loop[:L].copy()
    loop[: len(tail)] += tail  # くり返しのつなぎ目を自然に
    reps = int(seconds * SR / L) + 2
    out = np.tile(loop, reps)[: int(seconds * SR)]
    return out / max(1e-6, np.abs(out).max())


def duck_gain(voice, base, duck=0.3):
    """話している間だけ BGM を下げる音量カーブ。"""
    hop = SR // 100
    n = len(voice) // hop + 1
    env = np.array([np.abs(voice[i * hop:(i + 1) * hop]).max() if i * hop < len(voice) else 0
                    for i in range(n)])
    # 文と文の短い間では戻さない（約0.7秒続けて無音のときだけ戻す）
    active = (np.convolve(env > 0.02, np.ones(70), "same") > 0).astype(float)
    g = np.empty(n)
    cur = 1.0
    for i in range(n):
        tgt = duck if active[i] else 1.0
        rate = 0.12 if tgt < cur else 0.008  # 下げるのは速く、戻すのはゆっくり
        cur += (tgt - cur) * rate
        g[i] = cur
    return np.repeat(g, hop)[: len(voice)] * base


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
    size = int(W * 0.062) if vertical else int(H * 0.045)
    font = ImageFont.truetype(FONT, size)
    maxw = W * (0.8 if vertical else 0.7)
    lines = ["".join(c for c, _ in l) for l in wrap_chars([(c, None) for c in text], font, maxw, 1.0)][:2]
    lw = max(font.getlength(l) for l in lines)
    pad = size * 0.45
    bw, bh = int(lw + pad * 2), int(len(lines) * size * 1.35 + pad * 1.4)
    im = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=int(size * 0.3), fill=(0, 0, 0, 150))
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
    x, sr = pyopenjtalk.tts(re.sub(r"\*\*|==|__", "", speech_text(text)).replace("|", ""),
                            speed=speed, half_tone=pitch)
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
    speed = float(lesson.get("voice_speed", 1.15))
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
def load_audio(path):
    """音声ファイルを 48kHz モノラルの float 配列で読む。"""
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-f", "f32le",
                          "-ac", "1", "-ar", str(SR), "-"], capture_output=True, check=True)
    return np.frombuffer(out.stdout, np.float32).astype(np.float64)


def paste_u8(frame, sprite, ox, oy):
    """uint8 の画面に RGBA(float) の絵を重ねる。"""
    sh, sw = sprite.shape[:2]
    H, W = frame.shape[:2]
    ox, oy = int(ox), int(oy)
    x0, y0, x1, y1 = max(0, ox), max(0, oy), min(W, ox + sw), min(H, oy + sh)
    if x1 <= x0 or y1 <= y0:
        return
    sp = sprite[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
    a = sp[..., 3:4] / 255.0
    reg = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = np.clip(reg * (1 - a) + sp[..., :3] * a, 0, 255).astype(np.uint8)


def paste_chalk_u8(frame, sprite, shadow, tip, x, y):
    paste_u8(frame, shadow, x - tip[0] + 6, y - tip[1] + 9)
    paste_u8(frame, sprite, x - tip[0], y - tip[1])


def probe_size(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=p=0", path],
                         capture_output=True, text=True, check=True)
    w, h = out.stdout.strip().split("\n")[0].split(",")[:2]
    return int(w), int(h)


def make_media(item, box, base_dir, fps, seed):
    """写真・動画を、白い縁・影・マグネットつきの「黒板に貼った写真」にする。"""
    path = os.path.join(base_dir, item["media"])
    bx0, by0, bx1, by1 = box
    bw, bh = bx1 - bx0, by1 - by0
    border = max(8, int(min(bw, bh) * 0.025))
    if item.get("kind") == "clip":
        sw, sh = probe_size(path)
    else:
        img = Image.open(path).convert("RGB")
        sw, sh = img.size
    phone = sh > sw  # 縦長はスマホの画面のように見せる
    if phone:
        border = max(10, int(bw * 0.035))
    k = min((bw - border * 2 - 16) / sw, (bh - border * 2 - 16) / sh)
    cw, ch = int(sw * k) // 2 * 2, int(sh * k) // 2 * 2
    fw, fh = cw + border * 2, ch + border * 2
    ox = bx0 + (bw - fw) / 2
    oy = by0 + (bh - fh) / 2
    # 影 + 白い縁 + マグネット
    pad = 30
    frame = Image.new("RGBA", (fw + pad * 2, fh + pad * 2), (0, 0, 0, 0))
    sh_ = Image.new("L", frame.size, 0)
    ImageDraw.Draw(sh_).rectangle((pad + 6, pad + 10, pad + fw + 6, pad + fh + 10), fill=110)
    sh_ = sh_.filter(ImageFilter.GaussianBlur(9))
    frame.putalpha(sh_)
    d = ImageDraw.Draw(frame)
    if phone:  # 黒い縁・角丸のスマホ
        d.rounded_rectangle((pad, pad, pad + fw - 1, pad + fh - 1), radius=int(border * 1.8),
                            fill=(22, 22, 26, 255), outline=(90, 90, 96, 255), width=2)
        d.rounded_rectangle((pad + fw * 0.38, pad + border * 0.3, pad + fw * 0.62, pad + border * 0.75),
                            radius=int(border * 0.3), fill=(8, 8, 10, 255))
    else:  # マグネットで留めた写真
        d.rectangle((pad, pad, pad + fw - 1, pad + fh - 1), fill=(244, 242, 236, 255))
        mag = max(10, border * 1.3)
        for mx, col in [(pad + fw * 0.18, (220, 70, 70)), (pad + fw * 0.82, (60, 120, 210))]:
            d.ellipse((mx - mag, pad - mag * 0.6, mx + mag, pad + mag * 1.4), fill=col + (255,))
            d.ellipse((mx - mag * 0.45, pad - mag * 0.3, mx, pad + mag * 0.2), fill=(255, 255, 255, 120))
    base = np.asarray(frame).astype(np.float32)
    m = dict(x=ox - pad, y=oy - pad, base=base, inner=(pad + border, pad + border, cw, ch),
             cx=ox + fw / 2, kind=item.get("kind", "image"))
    if m["kind"] == "clip":
        a, b = item.get("range", (0.0, 8.0))
        out = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-ss", str(a), "-t", str(b - a), "-i", path,
             "-vf", f"scale={cw}:{ch},fps={fps}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            capture_output=True, check=True)
        m["frames"] = np.frombuffer(out.stdout, np.uint8).reshape(-1, ch, cw, 3)
    else:
        m["frames"] = np.asarray(img.resize((cw, ch), Image.LANCZOS))[None]
    return m


def draw_media(frame, m, t_since, appear=0.35, fps=30):
    """貼った写真・動画を描く。t_since は貼ってからの秒数。"""
    r = min(1.0, max(0.0, t_since / appear))
    e = 1 - (1 - r) ** 3
    dy = (1 - e) * -40
    spr = m["base"].copy()
    if r < 1:
        spr[..., 3] *= e
    paste_u8(frame, spr, m["x"], m["y"] + dy)
    fi_ = min(len(m["frames"]) - 1, int(max(0.0, t_since) * fps))
    ix, iy, cw, ch = m["inner"]
    x0, y0 = int(m["x"] + ix), int(m["y"] + iy + dy)
    H, W = frame.shape[:2]
    if 0 <= y0 and y0 + ch <= H and 0 <= x0 and x0 + cw <= W:
        img = m["frames"][fi_]
        if r < 1:
            reg = frame[y0:y0 + ch, x0:x0 + cw].astype(np.float32)
            frame[y0:y0 + ch, x0:x0 + cw] = (reg * (1 - e) + img * e).astype(np.uint8)
        else:
            frame[y0:y0 + ch, x0:x0 + cw] = img


def fmt_clock(t):
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def slide_layers(slide_layout):
    """レイアウト結果から、描画に使う配列（チョークのかすれ・にじみ・影）を作る。"""
    tl, ll, tex = slide_layout
    tarr, larr = np.asarray(tl).astype(np.float32), np.asarray(ll).astype(np.float32)
    ta = np.asarray(Image.fromarray(tarr[..., 3].astype(np.uint8))
                    .filter(ImageFilter.MaxFilter(3)), np.float32) / 255.0
    ta = np.minimum(ta, blur(tarr[..., 3] / 255.0, 0.8) * 1.6)
    la = larr[..., 3] / 255.0
    ta_t, la_t = ta * tex, la * tex
    ta_t = np.clip(ta_t * 0.9 + blur(ta_t, 2.5) * 0.35, 0, 1)
    la_t = np.clip(la_t * 0.9 + blur(la_t, 2.5) * 0.35, 0, 1)
    both = np.maximum(ta, la)
    shadow = np.roll(blur(both, 3), 2, axis=0) * 0.35
    return dict(trgb=tarr[..., :3], ta=ta_t, lrgb=larr[..., :3], la=la_t, shadow=shadow,
                ghost_src=blur(both, 8, down=2))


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
    cshadow = cs.copy()
    cshadow[..., :3] = 0
    cshadow[..., 3] *= 0.3
    es, ew, eh = eraser_sprite(W, H)
    erase_t = float(lesson.get("erase_time", 1.0 if vertical else 1.3))
    thumb_slides = [sl for sl in lesson["slides"] if sl.get("thumbnail")]
    lesson["slides"] = [sl for sl in lesson["slides"] if not sl.get("thumbnail")]
    slides = lesson["slides"]
    n_sl = len(slides)
    show_pages = lesson.get("page_numbers", n_sl > 1 and not vertical)
    first_instant = lesson.get("hook_instant", vertical)
    prepare_voice(lesson, base_dir, out)
    # 文字の大きさはできるだけ全スライドでそろえる（内容の多いスライドだけ小さくする）
    scales = [max_scale(sl, L) for sl in slides]
    target = min([sc for sc in scales if sc >= 1.0] or [min(scales)])

    def do_layout(si):
        label = f"{si + 1} / {n_sl}" if show_pages else None
        return place_slide(slides[si], L, min(target, scales[si]), label)

    # ---- 1. 段取り：各スライドの書き順と時間を決める（重い画像処理はしない）
    plan = []
    has_voice = False
    for si, slide in enumerate(slides):
        tl, ll, groups, pstrokes, _ = do_layout(si)
        alpha = np.asarray(tl)[..., 3]
        cs_px = [float(np.count_nonzero(alpha[s.box[1]:s.box[3], max(0, s.box[0]):s.box[2]] > 76))
                 for g in groups for s in g["strokes"] if s.kind == "char"]
        med = np.median(cs_px) if cs_px else 1.0
        instant = slide.get("instant") or (si == 0 and first_instant)
        t = 0.0 if instant else 0.25
        timeline, srt = [], []
        for g in groups:
            base_durs = []
            for s in g["strokes"]:
                if s.kind == "char":
                    x0, y0, x1, y1 = s.box
                    px = float(np.count_nonzero(alpha[y0:y1, max(0, x0):x1] > 76))
                    k = np.clip(0.7 + 0.6 * px / med, 0.7, 1.5) * rng.uniform(0.9, 1.1)
                    base_durs.append(char_time * k)
                    hh, ww = y1 - max(0, y0), x1 - max(0, x0)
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
                if not instant and s.kind != "media":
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
        any_voice = any(g.get("audio") for g in groups)
        default_hold = 0.5 if any_voice else (1.5 if vertical else 2.2)
        hold = float(slide.get("hold", default_hold))
        if instant and not any_voice:
            hold = float(slide.get("hold", 3.0))
        if si == n_sl - 1:
            hold += float(lesson.get("end_screen", 0))  # YouTube の終了画面用
        plan.append(dict(strokes=pstrokes + [s for g in groups for s in g["strokes"]],
                         dur=t + hold, groups=groups, timeline=timeline, srt=srt))
        del tl, ll, alpha

    starts, t = [], 0.0
    for i, p in enumerate(plan):
        starts.append(t)
        t += p["dur"] + (erase_t if i < len(plan) - 1 else 0)
    total = t + 0.3
    nframes = int(total * fps)
    # 次のスライドの最初のナレーションは、黒板消しの途中から話し始める
    lead_t = float(lesson.get("voice_lead", erase_t * 0.6))
    for i, p in enumerate(plan):
        if i == 0:
            continue
        for g in p["groups"]:
            if g.get("audio"):
                if g["start"] < 1.0:
                    g["lead"] = lead_t
                break
    print(f"動画の長さ: {fmt_clock(total)}（{n_sl}枚）", file=sys.stderr)

    # 焼き込み字幕（縦型は標準でオン）
    subs = []
    if lesson.get("subtitles", vertical):
        for i, p in enumerate(plan):
            for a, b, text, g in p["srt"]:
                a, b = a - g.get("lead", 0), b - g.get("lead", 0)
                img = subtitle_image(plain(text).replace("|", ""), W, H, vertical)
                subs.append((starts[i] + a, starts[i] + b, img, (W - img.shape[1]) / 2,
                             H * (0.745 if vertical else 0.84)))

    # ---- 2. 描画
    tmp_video = out + ".video.mp4"
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264",
         "-preset", lesson.get("preset", "fast"), "-tune", "stillimage", "-crf", "19",
         "-pix_fmt", "yuv420p", "-r", str(fps), tmp_video],
        stdin=subprocess.PIPE)

    ghost = np.zeros((H, W), np.float32)
    scratch = np.zeros((H, W), np.float32)
    board_cur = board.copy()
    cur = -1
    thumb = None
    sub_i = 0
    import time as _time
    t_begin = _time.time()

    def stroke_pen(s, end):
        if s.kind == "media":
            return (s.box[0] + 20, s.box[1] + 20)
        if s.kind == "char":
            x0, y0, x1, y1 = s.box
            return ((x1 if end else x0 + (x1 - x0) * 0.1), (y0 + y1) / 2)
        return s.pen_to if end else s.pen_from

    for fi in range(nframes):
        ft = fi / fps
        while cur + 1 < n_sl and starts[cur + 1] <= ft:
            # 新しいスライド：配列を作り直し、次の黒板（消し跡つき）を用意する
            cur += 1
            tl, ll, _, _, _ = do_layout(cur)
            P = slide_layers((tl, ll, tex))
            del tl, ll
            if cur > 0:
                board_cur = board_next
            ghost = np.clip(ghost * 0.25 + P["ghost_src"] * 0.05, 0, 0.06)
            board_next = board * (1 - ghost[..., None]) + GHOST_RGB * ghost[..., None]
            done_t = np.zeros((H, W), np.float32)
            done_l = np.zeros((H, W), np.float32)
            canvas = np.clip(board_cur, 0, 255).astype(np.uint8)
            applied = 0
            erase_mask = np.zeros((H, W), np.float32)
            erase_prev = 0.0
            pen = None
            medias = [(st, make_media(st.media, st.box, base_dir, fps, cur))
                      for st in plan[cur]["strokes"] if st.kind == "media"]
        si = cur
        p = plan[si]
        lt = ft - starts[si]

        def comp(box, part_t=None, part_l=None):
            """box の範囲だけ合成し直して canvas に書く。"""
            x0, y0, x1, y1 = box
            x0, y0 = max(0, x0 - 4), max(0, y0 - 4)
            x1, y1 = min(W, x1 + 4), min(H, y1 + 6)
            r = (slice(y0, y1), slice(x0, x1))
            mt, ml = done_t[r], done_l[r]
            if part_t is not None:
                mt = np.maximum(mt, part_t[r])
            if part_l is not None:
                ml = np.maximum(ml, part_l[r])
            f = board_cur[r] * (1 - (P["shadow"][r] * np.maximum(mt, ml))[..., None])
            la = (P["la"][r] * ml)[..., None]
            f = f * (1 - la) + P["lrgb"][r] * la
            ta = (P["ta"][r] * mt)[..., None]
            f = f * (1 - ta) + P["trgb"][r] * ta
            canvas[r] = np.clip(f, 0, 255).astype(np.uint8)

        # 書き終えた線・文字を確定し、書いている途中の1つを描く
        active_pen = None
        while applied < len(p["strokes"]):
            s = p["strokes"][applied]
            if lt < s.start:
                break
            r_ = 1.0 if s.dur <= 0 else min(1.0, (lt - s.start) / s.dur)
            if s.kind == "media":  # 写真・動画は上から重ねて描く
                if r_ >= 1.0:
                    applied += 1
                    continue
                break
            x0, y0, x1, y1 = s.box
            x0, y0 = max(0, x0), max(0, y0)
            if r_ >= 1.0:
                (done_t if s.layer == "t" else done_l)[y0:y1, x0:x1] = 1.0
                comp(s.box)
                applied += 1
                continue
            tmp = np.zeros((y1 - y0, x1 - x0), np.float32)
            if s.kind == "char":
                f = s.field[: y1 - y0, : x1 - x0]
                tmp[: f.shape[0], : f.shape[1]] = 1 - smoothstep(r_ * 1.15 - 0.15, r_ * 1.15 + 0.03, f)
                hh, ww = y1 - y0, x1 - x0
                active_pen = (x0 + ww * min(1, r_ * 1.15 / 0.65 * 0.75 + 0.1),
                              y0 + hh * (0.35 + 0.4 * r_))
            else:
                (ax, ay), (bx, by) = s.pen_from, s.pen_to
                px, py = ax + (bx - ax) * r_, ay + (by - ay) * r_
                if s.kind == "hline":
                    lo, hi = sorted([ax, px])
                    tmp[:, max(0, int(lo) - 4 - x0):max(0, int(hi) + 1 - x0)] = 1.0
                else:
                    lo, hi = sorted([ay, py])
                    tmp[max(0, int(lo) - 4 - y0):max(0, int(hi) + 1 - y0), :] = 1.0
                active_pen = (px, py)
            scratch[y0:y1, x0:x1] = tmp
            comp(s.box, scratch if s.layer == "t" else None, scratch if s.layer == "l" else None)
            scratch[y0:y1, x0:x1] = 0
            break
        last_end = p["strokes"][applied - 1] if applied > 0 else None
        next_start = p["strokes"][applied] if applied < len(p["strokes"]) else None
        if next_start is not None and lt >= next_start.start:
            next_start = None  # 書いている途中

        if active_pen is not None:
            pen = active_pen
        elif last_end is not None and next_start is not None and last_end.dur > 0:
            # 次に書く場所へ移動（間が長いときは直前まで待つ）
            a, b = stroke_pen(last_end, True), stroke_pen(next_start, False)
            end_t = last_end.start + last_end.dur
            gap = next_start.start - end_t
            if gap <= 1.2:
                mv = min(gap, 0.7)
                u = float(np.clip((lt - (next_start.start - mv)) / max(mv, 1e-3), 0, 1))
                u = u * u * (3 - 2 * u)
                pen = (a[0] + (b[0] - a[0]) * u,
                       a[1] + (b[1] - a[1]) * u - math.sin(u * math.pi) * H * 0.02)
            else:
                # 説明している間は、チョークを文字から少し離して軽く揺らす。長いときはチョーク受けへ
                tray = gap > 1.5
                rest = (W * 0.86, H * 0.985) if tray else \
                    (min(W * 0.88, a[0] + W * 0.03), min(H * 0.85, a[1] + H * 0.06))
                since, until = lt - end_t, next_start.start - lt
                if since < 0.5:
                    u = smoothstep(0, 1, since / 0.5)
                    pen = (a[0] + (rest[0] - a[0]) * u, a[1] + (rest[1] - a[1]) * u)
                elif until < 0.7:
                    u = smoothstep(0, 1, 1 - until / 0.7)
                    pen = (rest[0] + (b[0] - rest[0]) * u, rest[1] + (b[1] - rest[1]) * u)
                elif tray:
                    pen = None
                else:
                    pen = (rest[0] + math.sin(lt * 2.4) * 3, rest[1] + math.sin(lt * 1.7) * 4)
        elif last_end is not None and next_start is None and last_end.dur > 0:
            # 書き終えたらチョーク受けに戻す
            a, b = stroke_pen(last_end, True), (W * 0.86, H * 0.985)
            u = float(np.clip((lt - last_end.start - last_end.dur - 0.25) / 0.9, 0, 1))
            u = u * u * (3 - 2 * u)
            pen = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u) if u < 1 else None
        else:
            pen = None

        erasing = lt > p["dur"] and si < n_sl - 1
        if erasing:
            er = min(1.0, (lt - p["dur"]) / erase_t)
            for k in range(12):
                u = erase_prev + (er - erase_prev) * (k + 1) / 12
                ex, ey = eraser_path(u, W, H, si)
                ey0, ey1 = int(max(0, ey - eh * 0.6)), int(min(H, ey + eh * 0.6))
                ex0, ex1 = int(max(0, ex - ew * 0.5)), int(min(W, ex + ew * 0.5))
                erase_mask[ey0:ey1, ex0:ex1] = 1.0
            erase_prev = er
            E = blur(erase_mask, min(W, H) * 0.025, down=4)
            E = np.maximum(E, smoothstep(0.97, 1.0, er))  # 最後は確実に消す
            vis = 1 - E
            mt, ml = done_t * vis, done_l * vis
            f = board_cur * (1 - E[..., None]) + board_next * E[..., None]
            f = f * (1 - (P["shadow"] * np.maximum(done_t, done_l) * vis ** 3)[..., None])
            la = (P["la"] * ml)[..., None]
            f = f * (1 - la) + P["lrgb"] * la
            ta = (P["ta"] * mt)[..., None]
            f = f * (1 - ta) + P["trgb"] * ta
            frame = np.clip(f, 0, 255).astype(np.uint8)
            ex, ey = eraser_path(er, W, H, si)
            for st, m in medias:  # 黒板消しが通ったら写真を外す
                if lt >= st.start and ex < m["cx"]:
                    draw_media(frame, m, lt - st.start, fps=fps)
            paste_u8(frame, es, ex - es.shape[1] / 2, ey - es.shape[0] / 2)
        else:
            frame = canvas.copy()
            for st, m in medias:
                if lt >= st.start:
                    draw_media(frame, m, lt - st.start, fps=fps)
            if pen is not None:
                paste_chalk_u8(frame, cs, cshadow, ctip, pen[0], pen[1])
        while sub_i < len(subs) and subs[sub_i][1] <= ft:
            sub_i += 1
        if sub_i < len(subs) and subs[sub_i][0] <= ft:  # 焼き込み字幕
            _, _, img, ox, oy = subs[sub_i]
            paste_u8(frame, img, ox, oy)
        if si == 0 and thumb is None and lt >= p["dur"] - 0.05:
            thumb = frame.copy() if not subs else canvas.copy()
        ff.stdin.write(frame.tobytes())
        if fi % (fps * 10) == 0 and fi:
            el = _time.time() - t_begin
            print(f"\r描画中 {fi * 100 // nframes}%（残り約{fmt_clock(el / fi * (nframes - fi))}）",
                  end="", file=sys.stderr)
    ff.stdin.close()
    ff.wait()
    print(f"\r描画完了（{fmt_clock(_time.time() - t_begin)}）            ", file=sys.stderr)

    stem = os.path.splitext(out)[0]
    if thumb_slides:  # サムネイル専用のスライド
        ts = thumb_slides[0]
        tl, ll, groups, _, _ = place_slide(ts, L, max_scale(ts, L, top=1.8), None)
        P = slide_layers((tl, ll, tex))
        f = board * (1 - P["shadow"][..., None])
        f = f * (1 - P["la"][..., None]) + P["lrgb"] * P["la"][..., None]
        f = f * (1 - P["ta"][..., None]) + P["trgb"] * P["ta"][..., None]
        thumb = np.clip(f, 0, 255).astype(np.uint8)
        for g in groups:
            for st in g["strokes"]:
                if st.kind == "media":
                    draw_media(thumb, make_media(st.media, st.box, base_dir, fps, 0), 9.0, fps=fps)
    if thumb is not None:
        Image.fromarray(thumb).save(stem + ".jpg", quality=92)

    # ---- 字幕ファイル
    srt_items = [(starts[i] + a - g.get("lead", 0), starts[i] + b - g.get("lead", 0),
                  plain(text).replace("|", ""))
                 for i, p in enumerate(plan) for a, b, text, g in p["srt"]]
    if srt_items:
        with open(stem + ".srt", "w", encoding="utf-8") as f:
            for n, (a, b, text) in enumerate(srt_items, 1):
                f.write(f"{n}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n\n")

    # ---- チャプター（YouTube の説明欄に貼る）
    chapters = []
    for i, sl in enumerate(slides):
        c = sl.get("chapter")
        if c or i == 0:
            title = c if isinstance(c, str) and c else plain(sl.get("heading") or "はじめに")
            chapters.append((0.0 if i == 0 else starts[i], title.replace("|", "")))
    if len(chapters) >= 3:
        with open(stem + ".chapters.txt", "w", encoding="utf-8") as f:
            for a, title in chapters:
                f.write(f"{fmt_clock(a)} {title}\n")

    # ---- 説明欄の下書き（YouTube にそのまま貼れる）
    desc = []
    if lesson.get("title"):
        desc += [lesson["title"], ""]
    if lesson.get("description"):
        desc += [lesson["description"], ""]
    if len(chapters) >= 3:
        desc += ["■ 目次"] + [f"{fmt_clock(a)} {t}" for a, t in chapters] + [""]
    credits = []
    if has_voice and not lesson.get("voice_dir") and lesson.get("voice", "openjtalk") == "openjtalk":
        credits.append('音声合成: Open JTalk / HTS Voice "Mei" (c) Nagoya Institute of Technology (CC BY 3.0)')
    if lesson.get("voice_credit"):
        credits.append(lesson["voice_credit"])
    credits.append("フォント: Klee One (SIL Open Font License 1.1)")
    desc += ["■ クレジット"] + credits + ["", "※ この動画は、AIによる音声合成と自動生成の映像を使って作っています。"]
    with open(stem + ".description.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(desc) + "\n")

    # ---- 音：チョーク音・黒板消し音・ナレーションを1本にまとめる
    timeline = []
    for i, p in enumerate(plan):
        timeline += [(k, starts[i] + a, d) for k, a, d in p["timeline"]]
        if i < len(plan) - 1:
            timeline.append(("erase", starts[i] + p["dur"], erase_t))
    mix = np.zeros(int(SR * (total + 1)))
    voice_track = np.zeros_like(mix)
    erase_var = {round(starts[i] + p["dur"], 3): i for i, p in enumerate(plan)}
    if lesson.get("chalk_sound", True):
        sfx = build_sfx(timeline, total, rng,
                        lambda t0: erase_sweeps(W, H, erase_var.get(round(t0, 3), 0)))
        mix[: len(sfx)] += sfx[: len(mix)] * float(lesson.get("chalk_volume", 0.25 if has_voice else 1.0))
    for i, p in enumerate(plan):
        for g in p["groups"]:
            if g.get("audio"):
                v = load_audio(g["audio"])
                a = int((starts[i] + g["start"] - g.get("lead", 0)) * SR)
                n = min(len(v), len(mix) - a)
                if n > 0:
                    voice_track[a:a + n] += v[:n]
    mix += voice_track
    # BGM（標準は内蔵のやわらかいピアノ。bgm: none で無し、bgm: 曲.mp3 で差し替え）
    bgm = lesson.get("bgm", "builtin" if has_voice else "none")
    if bgm and bgm != "none":
        music = builtin_bgm(len(mix) / SR) if bgm == "builtin" else \
            np.resize(load_audio(os.path.join(base_dir, bgm)), len(mix))
        music = np.resize(music, len(mix)) / max(1e-6, np.abs(music).max())
        level = float(lesson.get("bgm_volume", 0.07))
        g = duck_gain(voice_track, level) if has_voice else level
        fade = np.minimum(1, np.arange(len(mix)) / SR / 2.0) * \
            np.minimum(1, (total - np.arange(len(mix)) / SR).clip(0) / 3.0)
        mix += music * g * fade
    mix_path = stem + ".mix.wav"
    write_wav(mix_path, mix * 0.9)
    lufs = -14 if has_voice else -20
    chain = f"[1:a]loudnorm=I={lufs}:TP=-1.5:LRA=11,aresample={SR}[aout]"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp_video, "-i", mix_path,
                    "-filter_complex", chain, "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ac", "2",
                    "-t", f"{total:.2f}", out], check=True)
    os.remove(tmp_video)
    os.remove(mix_path)
    print(f"完成: {out}（{fmt_clock(total)}）", file=sys.stderr)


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
    if "--check-reading" in flags:  # 合成音声の読み方を一覧にする（誤読の確認用）
        import pyopenjtalk
        path = os.path.splitext(out)[0] + ".reading.txt"
        with open(path, "w", encoding="utf-8") as f:
            for n, (d, sk, _) in enumerate(say_items(lesson), 1):
                text = re.sub(r"\*\*|==|__", "", speech_text(d[sk])).replace("|", "")
                f.write(f"{n:03d} {plain(d[sk]).replace('|', '')}\n    {pyopenjtalk.g2p(text, kana=True)}\n")
        print(f"書き出しました: {path}", file=sys.stderr)
        return
    if "--horizontal" in flags:
        lesson["format"] = "horizontal"
        lesson.pop("size", None)
    render(lesson, out, os.path.dirname(os.path.abspath(src)))


if __name__ == "__main__":
    main()
