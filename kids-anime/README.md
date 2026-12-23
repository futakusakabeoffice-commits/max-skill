# AIで作る子供向けアニメ

| 話 | 題名 | 学び | 長さ |
|---|---|---|---|
| ep01 | くものこ ぽわんと ちいさなめ | 1から3まで数える・虹の7色 | 約74秒 |
| ep02 | まねっこ どうぶつ(歌と踊り) | どうぶつの動きと音のことば | 約99秒 |

脚本・キャラクター・動きのコードはAIが作成し、声と音楽もプログラムで合成している。有料の生成サービスは使っていない。

## 作り方
```bash
kids-anime/build.sh ep01            # 声 → 映像 → 結合 → 自動検証(約1分)
kids-anime/build.sh ep01 10 25 60   # 指定した秒の静止画だけ書き出す
```
完成動画は `kids-anime/build/ep01/ep01.mp4`(git 管理外)。必要なもの: Node.js と Playwright(Chromium)、Python 3、ffmpeg。

## ファイル
- `episodes/<話>/episode.json` … 脚本。字幕 `text`、読み上げ `say`、声、間
- `episodes/<話>/anim.js` … 絵と動き
- `episodes/<話>/review.md` … サブエージェントの評価記録
- `tools/` … 音声合成(お話 `audio.py`、歌 `song.py`)、共通の絵 `cast.js`、書き出し、自動検証

歌の話は `episode.json` に `"kind": "song"` と `bpm` を書き、歌詞に `notes`(かな:音の高さ:拍数、`r` は休み)を付ける。`chant` は2拍ごと3回の掛け声。

ルールと合格基準はリポジトリ直下の `CLAUDE.md`、評価担当は `.claude/agents/`。

## 素材とライセンス
| 素材 | 出どころ | ライセンス |
|---|---|---|
| 声 | HTS Voice "Mei"(MMDAgent Project Team, 名古屋工業大学)、Open JTalk / pyopenjtalk で合成 | 声: CC BY 3.0(**公開時にクレジット表記が必要**)、Open JTalk: 修正BSD、pyopenjtalk: MIT |
| 歌声の加工 | WORLD / pyworld(声に音程と長さを付ける道具) | WORLD: 修正BSD、pyworld: MIT |
| 書体 | Zen Maru Gothic | SIL OFL 1.1(`fonts/OFL.txt`) |
| 絵・音楽・効果音 | このリポジトリのコードで生成 | オリジナル |

クレジット表記の例: `声: HTS Voice "Mei" © 2009-2013 Nagoya Institute of Technology (MMDAgent Project Team), CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/) / Open JTalk で音声を合成し、高さ・速さ・声質を変更。歌声は WORLD で音程と長さを付けて再合成`
