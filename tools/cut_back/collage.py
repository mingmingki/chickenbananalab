"""고른 사진으로 모음 그림 두 장을 만든다: 편집기 첫 화면과 미디어 칸(img/backs.webp), 소개 화면(intro/backs-photo.webp).

    python -I collage.py <만든 사진 폴더/PACK> <저장소 폴더>
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageOps

pack, repo = Path(sys.argv[1]), Path(sys.argv[2])
names = {s["name"]: s["id"] for s in json.loads((repo / "core/cut_photos.json").read_text(encoding="utf-8"))}
FIRST = ["야자수 세 그루", "카페 탁자의 라떼", "빌딩 가득한 야경", "겹겹이 푸른 산", "유채꽃밭", "올려다본 파란 철골"]
NINE = ["에메랄드빛 섬", "카페 탁자의 라떼", "해 질 녘 빌딩숲", "초록 숲의 폭포", "올려다본 파란 철골", "진분홍 벚꽃",
        "파란 소파가 있는 거실", "바라보는 아기 고양이", "은하수"]


def sheet(list_, cols, size, gap, to, quality=80):
    rows, W, H = -(-len(list_) // cols), *size
    w, h = (W - gap * (cols - 1)) / cols, (H - gap * (rows - 1)) / rows
    out = Image.new("RGB", size, "#17171c")
    for i, name in enumerate(list_):
        x, y = round(i % cols * (w + gap)), round(i // cols * (h + gap))
        a, b = round((i % cols + 1) * w + i % cols * gap), round((i // cols + 1) * h + i // cols * gap)
        out.paste(ImageOps.fit(Image.open(pack / f"{names[name]}.webp").convert("RGB"), (a - x, b - y), Image.LANCZOS), (x, y))
    out.save(to, quality=quality, method=6)
    print(to.name, to.stat().st_size)


sheet(FIRST, 3, (900, 450), 6, repo / "core/static/core/cut/img/backs.webp")
sheet(NINE, 3, (800, 450), 4, repo / "core/static/core/cut/intro/backs-photo.webp", 82)
