"""배경 사진을 받아 편집기가 쓰는 크기로 줄이고 목록을 만든다.

    python -I pack.py <picks.json> <facts.json> <받은 원본 폴더> <만든 사진 폴더> <저장소 폴더>

picks.json   [{title, name, group, words, fits, at}]      고른 사진(사람이 눈으로 보고 고른 것). at은 focus.py가 적는다
facts.json   {title: {by, page, url, thumb, w, h, proof}}  위키미디어 공용에 적힌 내용

만드는 것
  <만든 사진 폴더>/<PACK>/<id>.webp, <id>-s.webp     서버의 media/cut-photos/<PACK>/ 로 옮긴다
  core/static/core/cut/js/photos.js                  편집기의 목록
  core/cut_photos.json                               /cut/photos/ 에 보이는 원본과 찍은 사람
"""
import hashlib
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps

GROUPS = [["sky", "하늘"], ["sea", "바다"], ["land", "산·숲"], ["flower", "꽃·잎"], ["season", "가을·겨울"], ["city", "도시"], ["road", "길·여행"],
          ["night", "밤·불빛"], ["food", "카페·음식"], ["home", "집·방"], ["work", "일·공부"], ["play", "운동·놀이"], ["animal", "동물"], ["pattern", "무늬·벽"]]
AGENT = {"User-Agent": "cut-background-picker/1.0 (python-urllib)"}
LONG, SMALL, LAST = 2400, 320, "2017-06-04"
picks, facts, raw, out, repo = json.loads(Path(sys.argv[1]).read_text()), json.loads(Path(sys.argv[2]).read_text()), *map(Path, sys.argv[3:6])
key = lambda title: "p" + hashlib.md5(title.encode()).hexdigest()[:7]


def fetch(x, to):
    # 공용이 부탁하는 대로 원본 대신 정해진 크기의 작은 그림을 받는다(https://w.wiki/GHai)
    size = 3840 if x["w"] > 3840 else 1920 if x["w"] > 1920 else 0
    url = re.sub(r"/500px-", f"/{size}px-", x["thumb"].split("?")[0]) if size else x["url"].split("?")[0]
    for turn in range(6):
        try:
            to.write_bytes(urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=90).read())
            time.sleep(1.2)
            return
        except Exception as error:  # noqa: BLE001
            print("  다시", to.name, error, flush=True)
            time.sleep(max(int(getattr(error, "headers", None) and error.headers.get("Retry-After") or 0), 20 + 20 * turn))
    raise SystemExit(f"받지 못함: {url}")


raw.mkdir(parents=True, exist_ok=True)
work = out / "work"
work.mkdir(parents=True, exist_ok=True)
rows, sources = [], []
for n, p in enumerate(picks):
    x, k = facts[p["title"]], key(p["title"])
    assert x["proof"].split(" ")[1] <= LAST, p["title"]
    assert p["group"] in dict(GROUPS), p
    big, small, was = work / f"{k}.webp", work / f"{k}-s.webp", raw / f"{k}.jpg"
    if not (big.exists() and small.exists()):
        if not was.exists():
            fetch(x, was)
        im = ImageOps.exif_transpose(Image.open(was)).convert("RGB")
        im.thumbnail((LONG, LONG), Image.LANCZOS)
        im.save(big, quality=80, method=6)
        s = im.copy()
        s.thumbnail((SMALL, SMALL * 2) if im.width >= im.height else (SMALL * 3 // 4, SMALL * 2), Image.LANCZOS)
        s.save(small, quality=72, method=6)
    w, h = Image.open(big).size
    row = {"id": k, "name": p["name"], "group": p["group"], "w": w, "h": h, "words": p["words"], "fits": p["fits"]}
    if any(abs(v - 0.5) > 0.03 for v in p.get("at", [])):
        row["at"] = p["at"]
    rows.append(row)
    sources.append({"id": k, "name": p["name"], "by": re.sub(r"\s*https?://\S+", "", x["by"]).strip() or x["by"], "page": x["page"], "proof": x["proof"]})
    if n % 25 == 0:
        print(n, len(picks), time.strftime("%X"), flush=True)
order = [g for g, _ in GROUPS]
rows.sort(key=lambda r: order.index(r["group"]))
at = {r["id"]: i for i, r in enumerate(rows)}
sources.sort(key=lambda s: at[s["id"]])
assert len(at) == len(rows) == len({r["name"] for r in rows}), "같은 이름이나 사진이 둘 있음"
h = hashlib.sha256()
for r in rows:
    h.update((work / f"{r['id']}.webp").read_bytes())
pack = "v1-" + h.hexdigest()[:10]
here = out / pack
here.mkdir(exist_ok=True)
for r in rows:
    for tail in ("", "-s"):
        (here / f"{r['id']}{tail}.webp").write_bytes((work / f"{r['id']}{tail}.webp").read_bytes())
js = "// Photos that come with the program (CC0). Made by tools/cut_back/pack.py; where each one comes from: core/cut_photos.json\n"
js += f'export const PHOTO_PACK = "{pack}";\nexport const PHOTO_GROUPS = {json.dumps([g for g in GROUPS if any(r["group"] == g[0] for r in rows)], ensure_ascii=False)};\nexport const PHOTOS = [\n'
js += ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n];\n"
(repo / "core/static/core/cut/js/photos.js").write_text(js, encoding="utf-8")
(repo / "core/cut_photos.json").write_text("[\n" + ",\n".join(json.dumps(s, ensure_ascii=False) for s in sources) + "\n]\n", encoding="utf-8")
print(pack, len(rows), sum(f.stat().st_size for f in here.iterdir()) // 1000000, "MB")
