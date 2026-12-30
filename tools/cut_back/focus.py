"""세로 영상에서 사진의 어디를 보일지 정해 picks.json에 적는다("at": [가로, 세로], 0~1).

    swiftc -O focus.swift -o focus && ./focus <만든 사진 폴더/work>/p???????.webp > eye.jsonl    눈길이 가는 자리(맥의 Vision)
    python -I focus.py eye.jsonl <만든 사진 폴더/work> picks.json [고친 값.json] [모음 그림을 둘 폴더]

고친 값.json: {id: 가로 자리}. 모음 그림을 보고 어긋난 것만 사람이 적는다. numpy와 Pillow가 있어야 한다.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

eyes = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
folder, picks_file = Path(sys.argv[2]), Path(sys.argv[3])
fixed = json.loads(Path(sys.argv[4]).read_text()) if len(sys.argv) > 4 else {}
picks = json.loads(picks_file.read_text())
key = lambda title: "p" + hashlib.md5(title.encode()).hexdigest()[:7]


def best(look, things, part):
    """길이 part인 창 가운데 눈길이 가장 많이 담기는 자리. 비슷하면 가운데."""
    a, o = np.array(look), np.array(things)
    v = a / max(a.sum(), 1e-9) + 0.35 * o / max(o.sum(), 1e-9)
    n, w = len(v), max(1, part * len(v))
    sums, xs, top = np.concatenate([[0], np.cumsum(v)]), np.linspace(0, n, n + 1), None
    for s in np.linspace(0, n - w, 81):
        middle = (s + w / 2) / n
        q = np.interp(s + w, xs, sums) - np.interp(s, xs, sums) - 0.2 * abs(middle - 0.5) * v.sum()
        if top is None or q > top[0] + 1e-9:
            top = (q, middle)
    return round(float(top[1]), 2)


at = {}
for e in eyes:
    w, h = Image.open(folder / f"{e['id']}-s.webp").size
    wide, tall = min(1, h * 9 / 16 / w), min(1, w * 9 / 16 / h)
    at[e["id"]] = [best(e["ax"], e["ox"], wide) if wide < 0.98 else 0.5, best(e["ay"], e["oy"], tall) if tall < 0.98 else 0.5]
for k, v in fixed.items():
    at[k][0] = v
for p in picks:
    p["at"] = at[key(p["title"])]
picks_file.write_text(json.dumps(picks, ensure_ascii=False, indent=0))
print(len(picks), "가운데가 아닌 것", sum(abs(p["at"][0] - 0.5) > 0.06 for p in picks))
if len(sys.argv) > 5:
    for n in range(0, len(picks), 48):
        sheet = Image.new("RGB", (12 * 125, 4 * 330), "#222")
        d = ImageDraw.Draw(sheet)
        for i, p in enumerate(picks[n:n + 48]):
            k = key(p["title"])
            im, x, y = Image.open(folder / f"{k}-s.webp").convert("RGB"), i % 12 * 125, i // 12 * 330
            w, h = im.size
            c = min(w, h * 9 / 16)
            a = min(max(p["at"][0] * w - c / 2, 0), w - c)
            cut = im.crop((round(a), 0, round(a + c), h))
            cut = cut.resize((116, round(116 * cut.height / cut.width)))
            cut.thumbnail((116, 206))
            sheet.paste(cut, (x + 4, y + 16))
            im.thumbnail((120, 96))
            sheet.paste(im, (x + 2, y + 228))
            d.text((x + 4, y + 2), k, fill="white")
        sheet.save(Path(sys.argv[5]) / f"focus-{n // 48}.jpg", quality=84)
