# CUT 배경 음악 만드는 도구

CUT 웹판에 들어 있는 배경 음악은 이 도구로 우리 Mac(메모리 16GB)에서 만들었습니다. 이용자의 영상이나 소리는 쓰지 않습니다.
완성된 m4a 파일은 저장소에 넣지 않고 서버의 `media/cut-music/<PACK>/`에 둡니다. `<PACK>`은 `core/static/core/cut/js/songs.js`의 `PACK`입니다.

## 쓰는 모델

| 하는 일 | 모델 | 허가 |
| --- | --- | --- |
| 음악 만들기 | [ACE-Step 1.5](https://huggingface.co/ACE-Step/Ace-Step1.5) turbo, 코드 커밋 2e59c9d00d62c86ddb3d3b779203a20663f001f7 | MIT |
| 글과 맞는지 보기 | [clap-htsat-unfused](https://huggingface.co/laion/clap-htsat-unfused) | Apache 2.0 |
| 사람 목소리가 섞였는지 보기 | [ast-finetuned-audioset-10-10-0.4593](https://huggingface.co/MIT/ast-finetuned-audioset-10-10-0.4593), 커밋 f826b80d28226b62986cc218e5cec390b1096902 | BSD 3-Clause |
| 듣기 좋은 정도와 음질을 숫자로 보기 (고를 때만 씀) | [audiobox-aesthetics](https://huggingface.co/facebook/audiobox-aesthetics), 커밋 9b1dd8e5df9af7216e836a98974fe3b82c56ded6 | CC BY 4.0 |
| 박자와 마디 찾기 | [beat_this](https://github.com/CPJKU/beat_this) | MIT |

실험실 폴더(`CUT_MUSIC_LAB`)에는 `repo/`(ACE-Step 코드), `checkpoints/`(acestep-v15-turbo, vae, Qwen3-Embedding-0.6B), `clap/`, `tagger/`, `taste/`, `taste-code/`, `beat.ckpt`, `venv/`가 있어야 합니다.
파이썬 묶음: torch, mlx, transformers 4.57, diffusers, beat-this, soundfile, soxr, scipy. 소리를 재고 m4a로 만들 때 ffmpeg을 씁니다.

## 순서

1. `list.py`(1~50번), `list2.py`(51~153번): 곡 이름, 분위기, 빠르기, 조, 만들 때 쓰는 글. 두 목록을 합친 것이 `songs.json`입니다. 번호는 편집 내용에 적히므로 바꾸거나 다시 쓰지 않습니다.
2. `night.sh 목록.json 나올폴더`: 조건(`cond`) → 음악(`music`) → 소리(`sound`) → 숫자(`judge.py`, `voices.py`, `taste.py`). 곡마다 씨앗(seeds)을 바꾸어 여러 후보를 만듭니다.
3. `voices.json`은 사람 목소리, `taste.json`은 듣기 좋은 정도입니다. `judge.json`의 voice는 믿을 만하지 않아서 쓰지 않습니다.
4. 세 파일의 숫자(글과 맞는 순위 rank, 고른 박자 steady, 목소리 human, 듣기 좋은 정도 CE·CU·PQ, 가장 약한 곳 low)를 견주어 `picks.json`에 고른 씨앗을 적습니다. 약한 곡은 씨앗을 바꾸어 다시 만듭니다. 두 번 다 약하면 넣지 않습니다(153번 ‘하얀 방’). `songs.json`에는 있고 `picks.json`에 없는 곡이 뺀 곡입니다.
5. `pack.py songs.json out judge.json picks.json 나올폴더 songs.js`: 크기를 맞추고(-15 LUFS), 이어 붙일 수 있는 자리와 끝나는 박자를 찾고, m4a와 `songs.js`를 만듭니다. 곡을 더할 때는 끝에 `--old 이미 내보낸 폴더`를 붙입니다. 그러면 전에 넣은 곡은 파일과 자료를 그대로 옮기므로, 이미 만든 영상의 음악이 바뀌지 않습니다.
6. m4a를 서버에 올리고 `songs.js`를 `core/static/core/cut/js/`에 넣습니다. 폴더 이름이 바뀌어도 옛 폴더는 지우지 않습니다(열어 둔 편집기가 씁니다). 어떤 글에 어떤 곡을 고를지는 `scene.js`의 `TUNES`와 `ONLY`에 있습니다. `python manage.py test core.test_cut_web`이 곡 수와 이용 조건 화면을 검사합니다.

`check.py`는 크기, 빈 곳, 튐, 높은 소리를 따로 재는 도구입니다. 숫자는 듣는 일을 대신하지 못합니다. 넣기 전에 사람이 한 번 들어야 합니다.

가야금, 해금, 대금 같은 국악기는 모델이 비슷하게 흉내 낸 소리입니다. 실제 악기 소리라고 적지 않고 “느낌”이라고 적습니다.
