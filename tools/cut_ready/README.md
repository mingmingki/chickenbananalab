# CUT 완성형 템플릿을 보여 주는 영상과 그림

편집기의 "템플릿" 목록에 나오는 보기 영상은 템플릿마다 실제 편집기로 만든 것입니다. 사진은 모두 CC0(출처를 적지 않아도 되고 광고에도 쓸 수 있음)이며, 어디에서 왔는지는 `photos.json`에 있습니다.

- 보기 영상 `<id>.mp4`: 저장소에 넣지 않고 서버의 `media/cut-ready/<SHOWN>/`에 둡니다. `<SHOWN>`은 `js/templates.js`에 있습니다.
- 그림 `<id>.webp`: `core/static/core/cut/ready/`
- 소개 화면용 짧은 영상 `t-<id>.mp4`: `core/static/core/cut/intro/`

## 다시 만들기

1. `photos.json`의 사진을 이 폴더의 `stock/<이름>.jpg`로 받습니다. 배경 음악 m4a는 `media/cut-music/<PACK>/`에 둡니다. `out/` 폴더도 만듭니다.
2. `npm i playwright-core`, ffmpeg, cwebp, Chrome이 있어야 합니다.
3. `python3 serve.py 8931`을 켜고 `node make.mjs all out/ready`를 실행합니다. 몇 개만 만들려면 `node make.mjs sea,pet out/ready`.

템플릿을 고치면 `SHOWN`의 번호를 올리고 새 폴더에 올립니다. 옛 폴더는 새 화면이 나간 다음에 지웁니다.
