#!/usr/bin/env bash
# 使い方: kids-anime/build.sh ep01 [静止画にする秒 ...]   秒を渡すと静止画だけ書き出す
set -euo pipefail
cd "$(dirname "$0")"; EP=episodes/$1; OUT=build/$1; ID=$1; shift; PY=.venv/bin/python
[ -x $PY ] || { python3 -m venv .venv; .venv/bin/pip -q install -r requirements.txt; }
export NODE_PATH="${NODE_PATH:-$(npm root -g)}"
# 歌の話は song.py、お話は audio.py
if grep -q '"kind": *"song"' $EP/episode.json; then $PY -W ignore tools/song.py $EP $OUT; else $PY tools/audio.py $EP $OUT; fi
if [ $# -gt 0 ]; then node tools/render.js $EP $OUT "$@"; exit; fi
node tools/render.js $EP $OUT
# 音量をそろえる(2パスで一定の増幅だけにする)
M=$(ffmpeg -hide_banner -i $OUT/mix.wav -af loudnorm=I=-16:TP=-2:LRA=11:print_format=json -f null - 2>&1 | sed -n '/^{/,/^}/p')
G=$(echo "$M" | $PY -c 'import json,sys; print(-16-float(json.load(sys.stdin)["input_i"]))')
ffmpeg -y -v error -i $OUT/video.mp4 -i $OUT/mix.wav -c:v copy -af "volume=${G}dB,alimiter=limit=0.75:level=false:attack=2:release=60" -ar 48000 -ac 2 -c:a aac -b:a 192k -movflags +faststart $OUT/$ID.mp4
$PY tools/verify.py $EP $OUT $OUT/$ID.mp4 | tee $OUT/verify.txt
