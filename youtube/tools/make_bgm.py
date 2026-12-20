#!/usr/bin/env python3
"""動画用のBGMを、その場で作曲して書き出す（著作権の心配がないオリジナル曲）。

使い方:
  python3 youtube/tools/make_bgm.py 出力.mp3 [--bpm 92] [--seed 1]

- 明るく静かなループ曲（ピアノのような分散和音・やわらかいパッド・ベース・小さなシェイカー）。
- ループの最後と最初がつながるので、build_video.py で動画の長さまでくり返して使える。
- BGMの音量は edit.json の "bgm": {"db": -24} で決める（声のときは自動で少し下がる）。
"""
import argparse
import subprocess
import tempfile
import wave

import numpy as np

SR = 44100


def midi(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def tone(freq, dur, amp, harm=(1.0, 0.35, 0.12, 0.05), decay=3.0, attack=0.012):
    t = np.arange(int(dur * SR)) / SR
    w = sum(h * np.sin(2 * np.pi * freq * (k + 1) * t) * np.exp(-decay * (k + 1) * 0.6 * t)
            for k, h in enumerate(harm))
    env = np.minimum(1, t / attack) * np.exp(-decay * t)
    env *= np.minimum(1, (dur - t) / 0.08)  # 音の終わりで「プチッ」とならないように
    return amp * w * env


def pad(freqs, dur, amp):
    t = np.arange(int(dur * SR)) / SR
    w = sum(np.sin(2 * np.pi * f * t) + 0.5 * np.sin(2 * np.pi * f * 1.003 * t + 1.0) for f in freqs)
    env = np.minimum(1, t / 0.8) * np.minimum(1, (dur - t) / 0.8)
    return amp * w * env / len(freqs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--bpm", type=float, default=92)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    beat = 60 / a.bpm
    bar = beat * 4
    # C - G/B - Am - F を2周（2周目は少し形を変える）
    prog = [(48, [60, 64, 67, 72]), (47, [59, 62, 67, 71]), (45, [57, 60, 64, 69]), (41, [57, 60, 65, 69]),
            (48, [60, 64, 67, 72]), (43, [59, 62, 67, 74]), (45, [57, 60, 64, 72]), (41, [53, 60, 65, 69])]
    bars_per_chord = 2
    total = bar * bars_per_chord * len(prog)
    n = int(total * SR)
    buf = np.zeros(n + 6 * SR)

    def put(x, t0):
        i = int(t0 * SR)
        buf[i:i + len(x)] += x

    arp_pat = [0, 1, 2, 3, 2, 1, 2, 3]
    for ci, (root, ch) in enumerate(prog):
        t0 = ci * bars_per_chord * bar
        put(pad([midi(m) for m in ch[:3]], bars_per_chord * bar + 0.8, 0.10), t0)
        for b in range(bars_per_chord * 4):
            put(tone(midi(root - 12 + 12), beat * 1.5, 0.22, harm=(1.0, 0.2), decay=2.2), t0 + b * beat)
        for e in range(bars_per_chord * 8):
            note = ch[arp_pat[e % 8]] + (12 if (e // 8) % 2 and e % 4 == 3 else 0)
            vel = 0.13 + 0.03 * (e % 2 == 0) + rng.uniform(-0.01, 0.01)
            put(tone(midi(note), beat * 2.5, vel, decay=2.6), t0 + e * beat / 2 + rng.uniform(0, 0.008))
        for e in range(bars_per_chord * 8):  # シェイカー（裏拍を小さく）
            if e % 2:
                noise = rng.standard_normal(int(0.07 * SR))
                noise = np.convolve(noise, np.ones(6) / 6, mode="same")  # 高すぎる音を丸める
                env = np.exp(-np.arange(len(noise)) / SR * 45) * np.minimum(1, np.arange(len(noise)) / (0.004 * SR))
                noise = noise * env
                put(0.015 * noise, t0 + e * beat / 2)
    # 最後にはみ出した余韻を頭に足して、ループをなめらかにつなぐ
    loop = buf[:n].copy()
    tail = buf[n:]
    loop[:len(tail)] += tail
    # 部屋っぽい響き（短いディレイを2つ）
    for d, g in ((0.11, 0.18), (0.23, 0.10)):
        k = int(d * SR)
        loop = loop + g * np.roll(loop, k)
    loop /= np.max(np.abs(loop)) * 1.12
    st = np.stack([loop, np.roll(loop, int(0.012 * SR)) * 0.96], axis=1)
    pcm = (st * 32767).astype(np.int16)
    with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
        with wave.open(tmp.name, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", tmp.name, "-af", "loudnorm=I=-16:TP=-2",
                        "-ar", "44100", "-b:a", "192k", a.out], check=True)
    print(f"BGM: {a.out}（{total:.1f}秒のループ）")


if __name__ == "__main__":
    main()
