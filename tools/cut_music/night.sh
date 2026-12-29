#!/bin/zsh
# 한 번에 하나씩: 조건 → (곡 → 소리 → 판정) 세 바퀴. 끊기면 다시 돌려도 이어서 한다.
# CUT_MUSIC_LAB=실험실폴더 ./night.sh
T=${0:A:h}; L=${CUT_MUSIC_LAB:?실험실 폴더를 적어 주세요}; O=$L/out; PY=($L/venv/bin/python -I); mkdir -p $O
export PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.5 PYTORCH_MPS_LOW_WATERMARK_RATIO=0.4
nice -n 10 $PY $T/make.py $T/songs.json $O cond
for w in music sound; do nice -n 10 $PY $T/make.py $T/songs.json $O $w; done
nice -n 10 $PY $T/judge.py $T/songs.json $O $O/judge.json
