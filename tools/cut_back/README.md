# ABCHICKEND CUT 웹판의 배경

| 무엇 | 어디에 있나 | 어떻게 만드나 |
| --- | --- | --- |
| 움직이는 배경 62개 | `core/static/core/cut/js/live.js` | 그래픽 칩이 그리는 짧은 프로그램. 직접 썼다 |
| 목록에 보이는 작은 그림 | `core/static/core/cut/img/live.webp`, `over.webp` | `node sheets.mjs <편집기 주소> <img 폴더>` |
| 소개 화면의 모음 | `core/static/core/cut/intro/backs-*.{mp4,webp}` | `intro.mjs`, `places-intro.mjs`, `pack.py`가 만든 사진 |
| 배경 사진 | 서버의 `media/cut-photos/<PACK>/` (저장소에는 없음) | `pack.py` |
| 사진 목록 | `js/photos.js`, `core/cut_photos.json` | `pack.py` |

`*.mjs`는 Playwright를 여는 `lab.mjs`(시험 폴더)와 함께 둔 자리에서 돌린다.

## 사진을 고르는 규칙

위키미디어 공용의 "Images from Unsplash"에 있는 사진만 본다. Unsplash의 사진은 **2017년 6월 4일까지 올라온 것만 CC0**이고,
그 뒤의 것은 다른 조건이라 쓰지 않는다. 그래서 한 장마다 다음을 모두 확인한다.

1. 공용에 적힌 허가가 `cc0`이고, 아직 확인을 기다리는 분류(`review needed`)에 들어 있지 않다.
2. 그날까지 이미 공개되어 있었다는 증거가 하나 있다(`proof`).
   - `Commons 날짜`: 그날까지 공용에 올라왔다.
   - `Wayback 날짜`: 그날까지 웹 보관소에 그 사진이나 사진 페이지가 저장되었다.
   - `number 날짜`: Unsplash가 사진 파일 이름에 넣은 시각과, 공용에 적힌 날짜가 모두 6월 1일까지다.
3. 사람 얼굴, 상표, 간판, 조각이나 벽화 같은 작품, 개인 집처럼 주인이 드러나는 것은 뺀다. 눈으로 한 장씩 보고 고른다.

곡과 마찬가지로 사진을 더하거나 빼면 `PACK` 이름이 바뀐다. 먼저 새 폴더를 서버에 올리고 나서 배포한다.
사진의 `id`는 원본 이름에서 나오므로 그대로이고, 이미 만든 영상은 새 묶음에서도 같은 사진을 찾는다.
**이미 배포한 사진은 목록에서 빼지 않는다.** 빼면 그 사진을 쓴 영상이 비어 보인다.

## 세로 영상에서 보이는 자리

가로 사진을 세로 영상에 넣으면 가운데 3분의 1만 보인다. 그래서 사진마다 눈길이 가는 자리를 재어 `at`에 적어 두고, 편집기가 그 자리를 가운데에 놓는다(`js/back.js`의 `aim`).

1. `swiftc -O focus.swift -o focus` 뒤에 `./focus <만든 사진 폴더>/work/p???????.webp > eye.jsonl` (맥에서만 됨)
2. `python -I focus.py eye.jsonl <만든 사진 폴더>/work picks.json [고친 값.json] [모음 그림 폴더]`: 모음 그림을 보고 어긋난 것만 `고친 값.json`에 적는다.
3. `pack.py`를 다시 돌린다. 이미 만든 사진은 다시 받지 않는다.
