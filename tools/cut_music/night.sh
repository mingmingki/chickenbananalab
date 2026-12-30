#!/bin/zsh
# 한 번에 하나씩: 조건 → 13곡씩 (곡 → 소리 → 숫자). 끊기면 다시 돌려도 이어서 한다.
# CUT_MUSIC_LAB=실험실폴더 ./night.sh [곡 목록.json] [나올 폴더]
T=${0:A:h}; export CUT_MUSIC_LAB=${CUT_MUSIC_LAB:?실험실 폴더를 적어 주세요} PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.5 PYTORCH_MPS_LOW_WATERMARK_RATIO=0.4
S=${${1:-$T/songs.json}:A}; O=${${2:-$CUT_MUSIC_LAB/out}:A}; PY=(nice -n 10 $CUT_MUSIC_LAB/venv/bin/python -I); mkdir -p $O
$PY $T/make.py $S $O cond || exit 1
ids=($(/usr/bin/python3 -I -c "import json,sys;print(*[s['id'] for s in json.load(open(sys.argv[1]))])" $S))
for ((i = 1; i <= $#ids; i += 13)); do g=(${ids[i,i+12]})
  for w in music sound; do $PY $T/make.py $S $O $w $g; done
  $PY $T/judge.py $S $O $O/judge.json; $PY $T/voices.py $O $O/voices.json; $PY $T/taste.py $O $O/taste.json; echo "=== $((i + 12)) / $#ids $(date +%H:%M)"
done
echo "=== 끝 $S $(date)"
