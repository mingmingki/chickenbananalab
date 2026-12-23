#!/usr/bin/env python3
"""terrain-2k.png 손질: 바닷가 한두 칸은 사진에 바닷물 빛이 섞여 사막 해안까지 '풀밭'으로 잡힌다.
메마른 땅의 바닷가 칸은 안쪽 땅의 값으로 다시 채우고, 하얀 모래톱·파도를 얼음으로 잘못 본 자리도 지운다.
(make-terrain.py 를 다시 돌렸으면 그다음에 한 번 돌린다)

실행: python3 scripts/fix-coast.py
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

TEX = Path(__file__).resolve().parent.parent / 'public' / 'textures' / 'earth'
STEP = ((1, 0), (-1, 0), (0, 1), (0, -1))


def sstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def shift(a, dy, dx):
    return np.roll(np.roll(a, dy, 0), dx, 1)


def spread(val, valid, steps):
    v = np.where(valid[..., None], val, 0.0); ok = valid.astype(np.float32)
    for _ in range(steps):
        acc = sum(shift(v * ok[..., None], *d) for d in STEP); cnt = sum(shift(ok, *d) for d in STEP)
        fill = (ok == 0) & (cnt > 0)
        v = np.where(fill[..., None], acc / np.maximum(cnt, 1)[..., None], v); ok = np.where(fill, 1.0, ok)
    return v, ok > 0


def blur(x, r):
    return np.asarray(Image.fromarray(np.clip(x * 255 + 0.5, 0, 255).astype(np.uint8), 'L').filter(ImageFilter.GaussianBlur(r))).astype(np.float32) / 255.0


ter = np.asarray(Image.open(TEX / 'terrain-2k.png').convert('RGB')).astype(np.float32) / 255.0
aux = np.asarray(Image.open(TEX / 'aux-2k.png').convert('RGB')).astype(np.float32) / 255.0
H, W = ter.shape[:2]
lat = np.abs(90.0 - (np.arange(H) + 0.5) / H * 180.0)[:, None]
water = aux[..., 1] > 0.5
near = water.copy()
for _ in range(3):                         # 물가에서 세 칸까지
    near |= sum(shift(near.astype(np.uint8), *d) for d in STEP) > 0

inner, got = spread(ter, ~near, 14)        # 안쪽 땅의 값을 바닷가와 바다 쪽으로 번지게
k = sstep(0.30, 0.62, inner[..., 1]) * (1.0 - sstep(0.30, 0.55, inner[..., 0]))   # 안쪽이 메마르고 숲이 없는 곳만
k = k * (1.0 - sstep(31.5, 35.5, lat))      # 지중해·카스피해 둘레는 바닷가가 정말로 푸르다
k = blur(np.where(near & got, k, 0.0), 1.0) * (near & got)
out = ter * (1 - k[..., None]) + inner * k[..., None]
ice = ter[..., 2] * np.maximum(sstep(48.0, 58.0, lat), sstep(0.30, 0.5, aux[..., 0]) * ~near)   # 얼음은 극지방이나 높은 산에만
out[..., 2] = ice
print('고친 칸', int((np.abs(out - ter).max(-1) > 0.04).sum()))
Image.fromarray(np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8), 'RGB').save(TEX / 'terrain-2k.png', optimize=True)
