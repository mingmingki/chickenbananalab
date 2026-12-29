"""ABCHICKEND BIM PRO — IFC 해석·물량 엔진.

IFC 파일 하나를 읽어 다음을 만든다 (Django와 무관한 순수 모듈이라 따로 시험할 수 있다).

* 3D 뷰어용 형상 (객체별 삼각형, 모델 중심 기준 좌표, float32/uint32 바이너리)
* 프로젝트·층·부재 트리와 객체 속성
* 콘크리트·거푸집·철근 산출과 그 근거·계산식
* 검증 결과: 개구부, 부재 간 중복(겹침), 중복 객체, 형상 폐합, IFC 수량(Qto)과의 차이

원칙 — 모르면 추정해서 채우지 않는다.
* 재질을 확인하지 못한 부재는 콘크리트 합계에 넣지 않고 "재질 미확인"으로 따로 둔다.
* 철근은 IFC 안의 철근 객체(IfcReinforcingBar 등)에서 읽은 값만 "실측(모델값)"으로 쓴다.
  철근 객체가 없으면 실측 철근은 0이 아니라 "없음"이고, 철근콘크리트비 참고범위로 만든
  추정 범위는 따로, 추정이라고 표시해서만 보여 준다.
"""
from __future__ import annotations

import gzip
import json
import math
import multiprocessing
import os
import re
import time
from collections import Counter, defaultdict

import numpy as np

from .quantity_calc import REBAR_UNIT_WEIGHT, REBAR_WASTE_FACTOR, TYPICAL_REBAR_RATIO_KG_M3

ENGINE_VERSION = "bimpro-1.1"
STEEL_DENSITY = 7850.0  # kg/m³

# 부재 분류 — 표시 순서이기도 하다.
CATEGORIES = ["기초", "기둥", "벽", "보", "슬래브", "계단", "기타"]
_CLASS_CATEGORY = [
    ("IfcFooting", "기초"), ("IfcPile", "기초"),
    ("IfcColumn", "기둥"),
    ("IfcCurtainWall", "기타"),
    ("IfcWall", "벽"),
    ("IfcBeam", "보"),
    ("IfcSlab", "슬래브"), ("IfcRoof", "슬래브"),
    ("IfcStairFlight", "계단"), ("IfcStair", "계단"),
]
# 겹침 공제 우선순위 — 숫자가 작은 부재가 겹친 체적을 가져가고, 큰 쪽에서 공제한다.
OVERLAP_PRIORITY = {"기초": 1, "기둥": 2, "벽": 3, "보": 4, "슬래브": 5, "계단": 6, "기타": 7}
# 철근콘크리트비 참고범위(quantity_calc) — 벽은 그 표에서 "전단벽"이다.
_RATIO_KEY = {"기초": "기초", "기둥": "기둥", "벽": "전단벽", "보": "보", "슬래브": "슬래브", "계단": "계단"}

# 형상이 없거나 물량 대상이 아닌 클래스
_SKIP_CLASSES = ("IfcOpeningElement", "IfcSpace", "IfcVirtualElement", "IfcAnnotation", "IfcGrid",
                 "IfcSpatialZone", "IfcSite", "IfcBuilding", "IfcBuildingStorey", "IfcProject")
_REBAR_CLASSES = ("IfcReinforcingBar", "IfcReinforcingMesh", "IfcTendon", "IfcTendonAnchor",
                  "IfcReinforcingElement")

KS_REBAR_DIAMETER_MM = {
    "D10": 9.53, "D13": 12.7, "D16": 15.9, "D19": 19.1, "D22": 22.2,
    "D25": 25.4, "D29": 28.6, "D32": 31.8, "D35": 34.9, "D38": 38.1,
}

SMALL_OPENING_M2 = 0.5  # 이 면적 이하 개구부는 "소규모 개구부"로 표시만 한다(공제 여부는 적용 기준 확인)
MAX_REBAR_GEOMETRY = 20000  # 이보다 많으면 철근 형상은 만들지 않고 속성값으로만 산출
# 형상 계산 스레드 수. 스레드마다 OpenCascade 메모리를 따로 쓴다 — 서버 기본은 1,
# 여유가 있으면 settings.BIM_GEOMETRY_THREADS로 늘린다.
GEOMETRY_THREADS = 1
PAIR_CHUNK = 1_000_000  # 면×면·점×면 비교표를 한 번에 만드는 최대 칸 수(메모리 상한)
# 이미 면으로 쪼개져 있는 객체(가구·설비·위생기구 등)는 이 면 수부터 가벼운 형상 엔진으로 만든다.
# 정밀 엔진(OpenCASCADE)은 면을 다시 꿰매느라 2만 면짜리 객체 하나에 1~2GB를 쓴다.
FACETED_MIN_FACES = 200
# 구조·콘크리트 부재는 물량이 걸려 있어 정밀 엔진을 쓰고, 면이 이만큼 많을 때만 가벼운 엔진을 시도한다.
FACETED_HEAVY_FACES = 3000


class BimEngineError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 해석 실패."""


# ─────────────────────────────────────────────
# 재질 판정
# ─────────────────────────────────────────────
_NON_CIP_WORDS = ("block", "masonry", "brick", "screed", "mortar", "grout", "plaster", "render",
                  "블록", "벽돌", "몰탈", "모르타르", "미장", "조적", "panel", "precast", "pre-cast",
                  "프리캐스트", "pc판", "hollow core", "hollowcore")
_PRECAST_WORDS = ("panel", "precast", "pre-cast", "프리캐스트", "pc판", "hollow core", "hollowcore")
_CONCRETE_WORDS = ("concrete", "beton", "콘크리트", "레미콘", "cast-in-place", "cast in place",
                   "cast in situ", "cast-in-situ", "in-situ", "insitu", "철근콘크리트", "stahlbeton",
                   "leichtbeton", "fck")
_NON_CONCRETE_WORDS = ("steel", "metal", "강재", "철골", "강판", "wood", "timber", "lumber", "softwood",
                       "plywood", "목재", "합판", "aluminum", "aluminium", "알루미늄", "glass", "유리",
                       "gypsum", "석고", "plaster", "board", "drywall", "insulation", "단열", "stud", "osb",
                       "carpet", "tile", "타일", "ceramic", "membrane", "damp", "barrier", "epdm", "air",
                       "rubble", "hardcore", "gravel", "sand", "soil", "잡석", "grass", "asphalt", "roofing",
                       "finish", "paint", "resin", "stone", "석재", "holz", "brick", "masonry", "block",
                       "벽돌", "블록", "조적", "sheathing", "flooring", "cladding", "vinyl", "rubber", "polystyrene",
                       "mineral wool", "glazing", "copper", "zinc")
_REMICON_RE = re.compile(r"\b(\d{2})\s*-\s*(\d{2,3})\s*-\s*(\d{2,3})\b")
_FCK_RE = re.compile(r"(?:fck|\bc)\s*=?\s*(\d{2})(?:\s*/\s*\d{2})?\b|(\d{2})\s*mpa", re.I)
_RC_WORD_RE = re.compile(r"\brc\b", re.I)


def _material_word_class(name: str) -> str:
    """재질 이름 하나 → cip / precast / non_concrete / unknown."""
    n = (name or "").lower()
    if not n.strip():
        return "unknown"
    concrete = any(w in n for w in _CONCRETE_WORDS) or bool(_REMICON_RE.search(n)) or bool(_RC_WORD_RE.search(n))
    if concrete:
        if any(w in n for w in _PRECAST_WORDS):
            return "precast"
        if any(w in n for w in _NON_CIP_WORDS):
            return "non_concrete"  # 콘크리트 블록·몰탈·스크리드 등은 현장타설 구조체가 아니다
        return "cip"
    if any(w in n for w in _NON_CONCRETE_WORDS):
        return "non_concrete"
    return "unknown"


def _fck_from_text(text: str):
    t = text or ""
    m = _REMICON_RE.search(t)
    if m:
        v = int(m.group(2))
        if 15 <= v <= 100:
            return v
    for m in _FCK_RE.finditer(t):
        v = int(m.group(1) or m.group(2))
        if 15 <= v <= 100:
            return v
    return None


def _material_layers(ifc_el):
    """(재질명, 두께 m 또는 None, 비율 또는 None) 목록과 재질 구성 종류."""
    import ifcopenshell.util.element as ue

    mat = ue.get_material(ifc_el, should_skip_usage=True)
    if mat is None:
        # 객체 자체에 없으면 타입에서
        t = ue.get_type(ifc_el)
        if t is not None:
            mat = ue.get_material(t, should_skip_usage=True)
    if mat is None:
        return [], None
    kind = mat.is_a()
    out = []
    if mat.is_a("IfcMaterial"):
        out.append((mat.Name or "", None, None))
    elif mat.is_a("IfcMaterialLayerSet"):
        for layer in mat.MaterialLayers or []:
            out.append(((layer.Material.Name if layer.Material else "") or "", float(layer.LayerThickness or 0), None))
    elif mat.is_a("IfcMaterialList"):
        for m in mat.Materials or []:
            out.append((m.Name or "", None, None))
    elif mat.is_a("IfcMaterialConstituentSet"):
        for c in mat.MaterialConstituents or []:
            frac = getattr(c, "Fraction", None)
            out.append(((c.Material.Name if c.Material else "") or "", None, float(frac) if frac else None))
    elif mat.is_a("IfcMaterialProfileSet"):
        for p in mat.MaterialProfiles or []:
            out.append(((p.Material.Name if p.Material else "") or "", None, None))
    else:
        for m in ue.get_materials(ifc_el) or []:
            out.append((getattr(m, "Name", "") or "", None, None))
    return out, kind


def classify_material(layers, kind, length_scale=1.0, extra_text=""):
    """재질 구성 → 콘크리트 판정 dict.

    class: cip(현장타설 콘크리트) / precast / non_concrete / mixed / unknown
    ratio: 부재 체적 중 현장타설 콘크리트 비율(다층 재료는 층 두께 비율)
    """
    names = [n for n, _t, _f in layers]
    fck = _fck_from_text(" ".join(names) + " " + (extra_text or ""))
    if not layers:
        return {"class": "unknown", "ratio": 0.0, "names": [], "fck": fck,
                "basis": "IFC에 재질 정보가 없음 — 콘크리트 여부를 확인할 수 없어 합계에서 제외"}
    classes = [_material_word_class(n) for n in names]
    if len(layers) == 1 or len(set(classes)) == 1:
        c = classes[0]
        basis = {
            "cip": f"재질명 '{names[0]}' → 현장타설 콘크리트",
            "precast": f"재질명 '{names[0]}' → 프리캐스트/패널 (현장타설 합계 제외)",
            "non_concrete": f"재질명 '{names[0]}' → 콘크리트 아님",
            "unknown": f"재질명 '{names[0]}' 로는 콘크리트 여부를 판단할 수 없음 — 합계 제외",
        }[c]
        if len(layers) > 1:
            basis = basis.replace(f"'{names[0]}'", "'" + "', '".join(names) + "'")
        return {"class": c, "ratio": 1.0 if c in ("cip", "precast") else 0.0, "names": names, "fck": fck,
                "basis": basis}

    # 여러 재질이 섞여 있다
    thick = [t for _n, t, _f in layers]
    fracs = [f for _n, _t, f in layers]
    if all(t is not None for t in thick) and sum(thick) > 0:
        total = sum(thick)
        cip = sum(t for t, c in zip(thick, classes) if c == "cip")
        unknown = sum(t for t, c in zip(thick, classes) if c == "unknown")
        ratio = cip / total
        parts = [f"{n}({t * length_scale * 1000:.0f}mm)" for (n, t, _f), c in zip(layers, classes) if c == "cip"]
        if cip <= 0:
            cls = "unknown" if unknown > 0 else "non_concrete"
            return {"class": cls, "ratio": 0.0, "names": names, "fck": fck,
                    "basis": "다층 재료에 현장타설 콘크리트 층이 없음" + (" (재질 미확인 층 포함)" if unknown else "")}
        basis = (f"다층 재료 — 콘크리트 층 두께 합 {cip * length_scale * 1000:.0f}mm / 전체 {total * length_scale * 1000:.0f}mm"
                 f" = 비율 {ratio:.3f} [{', '.join(parts)}]")
        if unknown > 0:
            basis += " · 재질 미확인 층 있음"
        return {"class": "cip", "ratio": round(ratio, 4), "names": names, "fck": fck, "basis": basis,
                "layered": True}
    if all(f is not None for f in fracs) and sum(fracs) > 0:
        cip = sum(f for f, c in zip(fracs, classes) if c == "cip")
        if cip > 0:
            ratio = cip / sum(fracs)
            return {"class": "cip", "ratio": round(ratio, 4), "names": names, "fck": fck, "layered": True,
                    "basis": f"구성 재료 비율(Fraction)로 콘크리트 비율 {ratio:.3f}"}
    if "cip" in classes:
        return {"class": "mixed", "ratio": 0.0, "names": names, "fck": fck,
                "basis": "콘크리트와 다른 재료가 섞여 있으나 비율 정보가 없음 — 합계 제외(수동 확인 필요)"}
    if "unknown" in classes:
        return {"class": "unknown", "ratio": 0.0, "names": names, "fck": fck,
                "basis": "재질 일부를 판단할 수 없음 — 합계 제외"}
    return {"class": "non_concrete", "ratio": 0.0, "names": names, "fck": fck, "basis": "콘크리트 재료 없음"}


def category_of(ifc_class: str, element=None) -> str:
    for cls, cat in _CLASS_CATEGORY:
        if element is not None:
            if element.is_a(cls):
                return cat
        elif ifc_class == cls or ifc_class.startswith(cls):
            return cat
    return "기타"


# ─────────────────────────────────────────────
# 메시 기하 계산
# ─────────────────────────────────────────────
_RAY_DIR = np.array([0.6123724, 0.5571479, 0.5609127])
_RAY_DIR = _RAY_DIR / np.linalg.norm(_RAY_DIR)


def mesh_metrics(verts: np.ndarray, faces: np.ndarray) -> dict:
    """체적·면적·폐합 여부. verts (n,3) m, faces (m,3)."""
    if len(faces) == 0:
        return {"volume": 0.0, "closed": False, "area": 0.0, "sign": 1.0}
    tri = verts[faces]
    v0, v1, v2 = tri[:, 0], tri[:, 1], tri[:, 2]
    cross = np.cross(v1 - v0, v2 - v0)
    area = 0.5 * np.linalg.norm(cross, axis=1)
    c = verts.mean(axis=0)
    a0, a1, a2 = v0 - c, v1 - c, v2 - c
    signed = float(np.einsum("ij,ij->i", a0, np.cross(a1, a2)).sum() / 6.0)
    # 폐합 검사: 닫힌 면이면 부호 체적이 기준점과 무관하다(T자 이음이 있어도 성립).
    # 기준점을 부재 크기만큼 옮겨 다시 구해 보고 달라지면 열린 형상이다.
    span = np.maximum(verts.max(axis=0) - verts.min(axis=0), 1e-3)
    d = c + span * np.array([1.37, -0.71, 1.13])
    b0, b1, b2 = v0 - d, v1 - d, v2 - d
    signed2 = float(np.einsum("ij,ij->i", b0, np.cross(b1, b2)).sum() / 6.0)
    closed = abs(signed - signed2) <= 1e-7 + 1e-4 * max(abs(signed), float(np.prod(span)) * 1e-3)
    return {"volume": abs(signed), "closed": bool(closed), "area": float(area.sum()),
            "sign": 1.0 if signed >= 0 else -1.0}


def face_orientation_areas(verts, faces, sign=1.0):
    """삼각형별 면적·외향 법선 — (area(m,), normal(m,3))."""
    tri = verts[faces]
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) * sign
    norm = np.linalg.norm(cross, axis=1)
    area = 0.5 * norm
    with np.errstate(invalid="ignore", divide="ignore"):
        normal = np.where(norm[:, None] > 0, cross / norm[:, None], 0.0)
    return area, normal


def points_inside_mesh(points: np.ndarray, tris: np.ndarray) -> np.ndarray:
    """광선 교차 횟수(홀짝)로 점이 닫힌 메시 안에 있는지. points (n,3), tris (m,3,3)."""
    n = len(points)
    if n == 0 or len(tris) == 0:
        return np.zeros(n, dtype=bool)
    v0 = tris[:, 0]
    e1 = tris[:, 1] - v0
    e2 = tris[:, 2] - v0
    pvec = np.cross(_RAY_DIR, e2)
    det = np.einsum("ij,ij->i", e1, pvec)
    ok = np.abs(det) > 1e-12
    v0, e1, e2, pvec, det = v0[ok], e1[ok], e2[ok], pvec[ok], det[ok]
    if len(v0) == 0:
        return np.zeros(n, dtype=bool)
    inv = 1.0 / det
    out = np.zeros(n, dtype=bool)
    chunk = max(1, int(300_000 // max(1, len(v0))))  # 한 칸에 약 150바이트 — 한 번에 50MB 안쪽
    for s in range(0, n, chunk):
        p = points[s:s + chunk]
        tvec = p[:, None, :] - v0[None, :, :]
        u = np.einsum("nmk,mk->nm", tvec, pvec) * inv
        qvec = np.cross(tvec, e1[None, :, :])
        v = np.einsum("nmk,k->nm", qvec, _RAY_DIR) * inv
        t = np.einsum("nmk,mk->nm", qvec, e2) * inv
        hit = (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-9)
        out[s:s + chunk] = (hit.sum(axis=1) % 2) == 1
    return out


def _subdivide_points(tri_pts: np.ndarray, area: np.ndarray, target=0.0225, kmax=6):
    """삼각형마다 k×k 등분한 작은 삼각형의 중심점 — (점, 소속 삼각형 번호, 작은 삼각형 면적)."""
    pts, owner, sub_area = [], [], []
    k_all = np.clip(np.ceil(np.sqrt(area / target)), 1, kmax).astype(int)
    for k in np.unique(k_all):
        idx = np.nonzero(k_all == k)[0]
        bary = []
        for i in range(k):
            for j in range(k - i):
                bary.append(((i + 1 / 3) / k, (j + 1 / 3) / k))
                if i + j < k - 1:
                    bary.append(((i + 2 / 3) / k, (j + 2 / 3) / k))
        b = np.array(bary)  # (k², 2)
        t = tri_pts[idx]
        e1 = t[:, 1] - t[:, 0]
        e2 = t[:, 2] - t[:, 0]
        p = t[:, 0][:, None, :] + b[None, :, 0:1] * e1[:, None, :] + b[None, :, 1:2] * e2[:, None, :]
        pts.append(p.reshape(-1, 3))
        owner.append(np.repeat(idx, len(b)))
        sub_area.append(np.repeat(area[idx] / (k * k), len(b)))
    if not pts:
        return np.zeros((0, 3)), np.zeros(0, int), np.zeros(0)
    return np.concatenate(pts), np.concatenate(owner), np.concatenate(sub_area)


def _clip_polygon(subject, clip):
    """볼록 다각형 clip(반시계)로 subject를 자른다 (Sutherland–Hodgman, 2D)."""
    out = subject
    n = len(clip)
    for i in range(n):
        if not out:
            break
        ax, ay = clip[i]
        bx, by = clip[(i + 1) % n]
        inp = out
        out = []
        m = len(inp)
        for k in range(m):
            px, py = inp[k]
            qx, qy = inp[(k + 1) % m]
            pin = (bx - ax) * (py - ay) - (by - ay) * (px - ax) >= -1e-12
            qin = (bx - ax) * (qy - ay) - (by - ay) * (qx - ax) >= -1e-12
            if pin:
                out.append((px, py))
            if pin != qin:
                dx, dy = qx - px, qy - py
                den = (bx - ax) * dy - (by - ay) * dx
                if abs(den) > 1e-18:
                    t = ((by - ay) * (px - ax) - (bx - ax) * (py - ay)) / den
                    out.append((px + t * dx, py + t * dy))
    return out


def _poly_area(poly):
    if len(poly) < 3:
        return 0.0
    s = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % len(poly)]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def coplanar_contact(tri_a, n_a, tri_b, n_b, tol=0.003, same_direction=False):
    """A 삼각형마다, 같은 평면에 붙어 있는 B 삼각형과 겹치는 면적(정확한 다각형 교차).

    기본은 마주 보는 면(법선 반대). same_direction=True면 같은 쪽을 보는 겹친 면
    (부재가 서로 겹쳐 한 면을 공유하는 경우)을 구한다.
    tri_a (n,3,3), n_a (n,3) 외향 법선; tri_b (m,3,3), n_b (m,3). 반환 (n,)
    """
    out = np.zeros(len(tri_a))
    if len(tri_a) == 0 or len(tri_b) == 0:
        return out
    amin, amax = tri_a.min(axis=1), tri_a.max(axis=1)
    bmin, bmax = tri_b.min(axis=1), tri_b.max(axis=1)
    # A×B 표는 면이 많으면 수 GB가 된다 — A를 나눠서 만든다(결과는 같다).
    found_i, found_j = [], []
    chunk = max(1, PAIR_CHUNK // len(tri_b))
    for s in range(0, len(tri_a), chunk):
        e = s + chunk
        na = n_a[s:e]
        dots = na @ n_b.T
        dist = np.abs(np.einsum("nmk,nk->nm", tri_b[None, :, 0, :] - tri_a[s:e, None, 0, :], na))
        box = np.all((amin[s:e, None, :] <= bmax[None, :, :] + tol) & (bmin[None, :, :] <= amax[s:e, None, :] + tol), axis=2)
        cand = ((dots > 0.999) if same_direction else (dots < -0.999)) & (dist < tol) & box
        ci, cj = np.nonzero(cand)
        found_i.append(ci + s)
        found_j.append(cj)
    ii, jj = np.concatenate(found_i), np.concatenate(found_j)
    for i in np.unique(ii):
        nrm = n_a[i]
        u = tri_a[i, 1] - tri_a[i, 0]
        u = u / (np.linalg.norm(u) or 1.0)
        w = np.cross(nrm, u)
        o = tri_a[i, 0]
        clip = [((p - o) @ u, (p - o) @ w) for p in tri_a[i]]
        sa = sum(clip[k][0] * clip[(k + 1) % 3][1] - clip[(k + 1) % 3][0] * clip[k][1] for k in range(3))
        if sa < 0:
            clip = clip[::-1]
        total = 0.0
        for j in jj[ii == i]:
            subj = [((p - o) @ u, (p - o) @ w) for p in tri_b[j]]
            total += _poly_area(_clip_polygon(subj, clip))
        out[i] = total
    return out


def convex_planes(tri_pts, normals, tol=1e-5):
    """메시가 볼록이면 면 평면 목록 (n, d) — n·x ≤ d 가 안쪽. 볼록이 아니면 None."""
    if len(tri_pts) == 0:
        return None
    d = np.einsum("ij,ij->i", normals, tri_pts[:, 0, :])
    key = np.round(np.hstack([normals, d[:, None]]) / 1e-6).astype(np.int64)
    _u, first = np.unique(key, axis=0, return_index=True)
    n, dd = normals[first], d[first]
    verts = tri_pts.reshape(-1, 3)
    # 정점×평면 표도 나눠서 본다 — 면이 많은 부재는 대개 볼록이 아니라 첫 조각에서 끝난다.
    chunk = max(1, PAIR_CHUNK // len(verts))
    for s in range(0, len(n), chunk):
        if np.any(verts @ n[s:s + chunk].T - dd[None, s:s + chunk] > tol):
            return None
    return n, dd


def _clip_poly_planes(poly, planes, strict=False):
    """3D 평면 다각형을 볼록 다면체(planes) 안쪽만 남기게 자른다. strict면 경계 위는 밖으로 본다."""
    n_arr, d_arr = planes
    eps = -1e-9 if strict else 1e-9
    for nrm, dv in zip(n_arr, d_arr):
        if not poly:
            return []
        out = []
        m = len(poly)
        for k in range(m):
            p, q = poly[k], poly[(k + 1) % m]
            fp, fq = float(nrm @ p - dv), float(nrm @ q - dv)
            if fp <= eps:
                out.append(p)
            if (fp <= eps) != (fq <= eps) and abs(fp - fq) > 1e-15:
                t = fp / (fp - fq)
                out.append(p + t * (q - p))
        poly = out
    return poly


def _poly3_area(poly):
    if len(poly) < 3:
        return 0.0
    acc = np.zeros(3)
    for k in range(1, len(poly) - 1):
        acc += np.cross(poly[k] - poly[0], poly[k + 1] - poly[0])
    return float(np.linalg.norm(acc) / 2.0)


def clipped_area_in_convex(tri, planes):
    """삼각형(3,3) 중 볼록 다면체(planes) 안에 든 면적 — 평면마다 잘라 낸다."""
    return _poly3_area(_clip_poly_planes([tri[0], tri[1], tri[2]], planes))


def convex_overlap_volume(ta, na, pla, tb, nb, plb):
    """두 볼록 다면체가 겹친 체적 — 겹친 부분의 경계면(A면∩B, B면∩A)으로 발산정리 적분."""
    vol = 0.0
    bmin, bmax = tb.reshape(-1, 3).min(axis=0), tb.reshape(-1, 3).max(axis=0)
    amin, amax = ta.reshape(-1, 3).min(axis=0), ta.reshape(-1, 3).max(axis=0)
    for tri, nrm, planes, lo, hi, strict in ((ta, na, plb, bmin, bmax, False), (tb, nb, pla, amin, amax, True)):
        tmin, tmax = tri.min(axis=1), tri.max(axis=1)
        idx = np.nonzero(np.all(tmax >= lo - 1e-6, axis=1) & np.all(tmin <= hi + 1e-6, axis=1))[0]
        for i in idx:
            poly = _clip_poly_planes([tri[i][0], tri[i][1], tri[i][2]], planes, strict=strict)
            a = _poly3_area(poly)
            if a > 0:
                vol += float(nrm[i] @ poly[0]) * a / 3.0
    return max(0.0, vol)


def _bbox_overlap(a, b, pad=0.0):
    return (a[0] - pad <= b[3] and b[0] - pad <= a[3] and a[1] - pad <= b[4] and b[1] - pad <= a[4]
            and a[2] - pad <= b[5] and b[2] - pad <= a[5])


def _principal_dims(verts):
    """정점 구름의 주축 치수(큰 순) — 개구부 크기 추정용."""
    if len(verts) < 4:
        return [0.0, 0.0, 0.0]
    c = verts - verts.mean(axis=0)
    try:
        _u, _s, vt = np.linalg.svd(c, full_matrices=False)
    except np.linalg.LinAlgError:
        return [0.0, 0.0, 0.0]
    proj = c @ vt.T
    dims = sorted((proj.max(axis=0) - proj.min(axis=0)).tolist(), reverse=True)
    return dims


# ─────────────────────────────────────────────
# IFC 읽기 도우미
# ─────────────────────────────────────────────
def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _clean_value(v):
    if isinstance(v, (int, float, str, bool)) or v is None:
        if isinstance(v, float) and not math.isfinite(v):
            return None
        return v
    if isinstance(v, (list, tuple)):
        return [_clean_value(x) for x in v][:50]
    return str(v)


def _psets(el):
    import ifcopenshell.util.element as ue

    out = {}
    try:
        data = ue.get_psets(el)
    except Exception:  # noqa: BLE001 — 손상된 속성집합은 건너뛴다
        return out
    for pname, props in data.items():
        out[pname] = {k: _clean_value(v) for k, v in props.items() if k != "id"}
    return out


def _storey_of(el):
    import ifcopenshell.util.element as ue

    seen = 0
    node = el
    container = None
    while node is not None and seen < 8:
        container = ue.get_container(node)
        if container is not None:
            break
        node = ue.get_aggregate(node)
        seen += 1
    seen = 0
    while container is not None and not container.is_a("IfcBuildingStorey") and seen < 6:
        if container.is_a("IfcSpace") or container.is_a("IfcSpatialZone"):
            container = ue.get_aggregate(container)
        else:
            break
        seen += 1
    return container if container is not None and container.is_a("IfcBuildingStorey") else None


def _qto_values(psets, volume_scale, area_scale, length_scale):
    """Qto_*BaseQuantities에서 체적·면적을 m 단위로."""
    out = {}
    for pname, props in psets.items():
        if not pname.startswith("Qto_") and "BaseQuantities" not in pname:
            continue
        for k, v in props.items():
            f = _num(v)
            if f is None:
                continue
            if k in ("NetVolume", "GrossVolume"):
                out[k] = round(f * volume_scale, 6)
            elif k in ("NetSideArea", "GrossSideArea", "NetArea", "GrossArea", "NetFootprintArea",
                       "GrossFootprintArea", "OuterSurfaceArea", "CrossSectionArea"):
                out[k] = round(f * area_scale, 6)
            elif k in ("Length", "Width", "Height", "Depth", "Perimeter"):
                out[k] = round(f * length_scale, 6)
            elif k in ("Weight", "NetWeight", "GrossWeight"):
                out[k] = round(f, 4)
    return out


# ─────────────────────────────────────────────
# 형상 반복기
# ─────────────────────────────────────────────
def _faceted_face_count(items, cache):
    """형상 항목이 모두 '평평한 면 묶음'이면 면 수, 하나라도 아니면 None (곡면·돌출·불리언은 정밀 엔진이 맡는다)."""
    total = 0
    for it in items:
        iid = it.id()
        if iid not in cache:
            cache[iid] = _faceted_item_faces(it, cache)
        if cache[iid] is None:
            return None
        total += cache[iid]
    return total


def _faceted_item_faces(it, cache):
    if it.is_a("IfcMappedItem"):
        return _faceted_face_count(it.MappingSource.MappedRepresentation.Items, cache)
    if it.is_a("IfcPolygonalFaceSet"):
        return len(it.Faces)
    if it.is_a("IfcTriangulatedFaceSet"):
        return len(it.CoordIndex)
    if it.is_a("IfcFacetedBrep"):
        shells = [it.Outer] + list(getattr(it, "Voids", None) or [])
    elif it.is_a("IfcFaceBasedSurfaceModel"):
        shells = it.FbsmFaces
    elif it.is_a("IfcShellBasedSurfaceModel"):
        shells = it.SbsmBoundary
    else:
        return None
    n = 0
    for sh in shells:
        for face in sh.CfsFaces:
            if face.is_a() != "IfcFace" or not all(b.Bound.is_a("IfcPolyLoop") for b in face.Bounds):
                return None
            n += 1
    return n


def _loop_area(pts):
    """평면 다각형 면적(Newell) — 오목해도 맞다."""
    x = y = z = 0.0
    x1, y1, z1 = pts[-1]
    for x2, y2, z2 in pts:
        x += (y1 - y2) * (z1 + z2)
        y += (z1 - z2) * (x1 + x2)
        z += (x1 - x2) * (y1 + y2)
        x1, y1, z1 = x2, y2, z2
    return math.sqrt(x * x + y * y + z * z) / 2.0


def _faceted_area(items, cache):
    """IFC에 적힌 다각형에서 바로 구한 겉넓이(파일 단위²). 가벼운 엔진이 면을 빠뜨렸는지 견줄 기준값.

    구할 수 없으면(비등방 축척 등) None.
    """
    total = 0.0
    for it in items:
        iid = it.id()
        if iid not in cache:
            cache[iid] = _faceted_item_area(it, cache)
        if cache[iid] is None:
            return None
        total += cache[iid]
    return total


def _faceted_item_area(it, cache):
    if it.is_a("IfcMappedItem"):
        target = it.MappingTarget
        if target.is_a("IfcCartesianTransformationOperator3DnonUniform"):
            return None
        a = _faceted_area(it.MappingSource.MappedRepresentation.Items, cache)
        scale = target.Scale if target.Scale is not None else 1.0
        return None if a is None else a * scale * scale
    if it.is_a("IfcTessellatedFaceSet"):
        co = it.Coordinates.CoordList
        pn = getattr(it, "PnIndex", None)

        def loop(ix):
            return [co[(pn[i - 1] if pn else i) - 1] for i in ix]

        if it.is_a("IfcTriangulatedFaceSet"):
            return sum(_loop_area(loop(ix)) for ix in it.CoordIndex)
        total = 0.0
        for face in it.Faces:
            total += _loop_area(loop(face.CoordIndex))
            for hole in getattr(face, "InnerCoordIndices", None) or []:
                total -= _loop_area(loop(hole))
        return total
    if it.is_a("IfcFacetedBrep"):
        shells = [it.Outer] + list(getattr(it, "Voids", None) or [])
    elif it.is_a("IfcFaceBasedSurfaceModel"):
        shells = it.FbsmFaces
    else:
        shells = it.SbsmBoundary
    total = 0.0
    for sh in shells:
        for face in sh.CfsFaces:
            areas = [_loop_area([p.Coordinates for p in b.Bound.Polygon]) for b in face.Bounds]
            total += 2 * max(areas) - sum(areas)  # 바깥 테두리 − 구멍들
    return total


def _is_equipment(p):
    """물량과 상관없는 객체(가구·설비·위생기구·창호 등)인지 — 구조 부재이거나 콘크리트가 섞이면 아니다."""
    if category_of(p.is_a(), p) != "기타":
        return False
    layers, kind = _material_layers(p)
    return classify_material(layers, kind)["class"] in ("non_concrete", "unknown")


def light_meshes(model, products, voided_ids, length_scale, threads=None):
    """이미 면으로 쪼개진 객체를 가벼운 엔진(cgal-simple)으로 만든다 → ({id: (v, f)}, 간이 형상 id 집합).

    가벼운 엔진은 평평하지 않은 면 등을 말없이 빠뜨릴 때가 있다. 그래서 IFC 원본 다각형 면적과 견줘
    맞는 것만 쓰고, 나머지는 돌려주지 않는다(부르는 쪽이 정밀 엔진으로 만든다).
      - 구조·콘크리트 부재: 면이 FACETED_HEAVY_FACES 이상일 때만 시도, 닫힌 형상 + 면적 일치(0.01%)여야 쓴다.
      - 가구·설비 등: 면적 일치(0.1%)면 쓴다. 면이 아주 많으면 어긋나도 표시용으로 쓰고 '간이 형상'으로 알린다.
    """
    if os.environ.get("BIM_FACETED_FAST") == "0":
        return {}, set()
    counts, areas = {}, {}
    cand = {}
    for p in products:
        if p.id() in voided_ids or getattr(p, "Representation", None) is None:
            continue
        reps = [r for r in p.Representation.Representations if r.RepresentationIdentifier in ("Body", "Facetation")]
        if len(reps) != 1:
            continue
        n = _faceted_face_count(reps[0].Items, counts)
        if n is None or n < FACETED_MIN_FACES:
            continue
        equipment = _is_equipment(p)
        if not equipment and n < FACETED_HEAVY_FACES:
            continue
        cand[p.id()] = (p, n, equipment, reps[0].Items)
    out, rough = {}, set()
    for eid, v, f in _iterate(model, _settings(), include=[c[0] for c in cand.values()], threads=threads,
                              library="cgal-simple"):
        if not len(f):
            continue
        _p, n, equipment, items = cand[eid]
        raw = _faceted_area(items, areas)
        mm = mesh_metrics(v, f)
        diff = abs(mm["area"] - raw * length_scale ** 2) / max(mm["area"], 1e-9) if raw else None
        if equipment:
            if diff is not None and diff <= 1e-3:
                out[eid] = (v, f)
            elif n >= FACETED_HEAVY_FACES:
                out[eid] = (v, f)
                rough.add(eid)
        elif diff is not None and diff <= 1e-4 and mm["closed"]:
            out[eid] = (v, f)
    return out, rough


def _iterate(model, settings, include=None, exclude=None, threads=None, on_progress=None, library=None):
    import ifcopenshell.geom

    threads = max(1, min(int(threads or GEOMETRY_THREADS), multiprocessing.cpu_count()))
    kwargs = {}
    if include is not None:
        if not include:
            return
        kwargs["include"] = include
    if exclude is not None:
        kwargs["exclude"] = exclude
    if library is not None:
        kwargs["geometry_library"] = library
    it = ifcopenshell.geom.iterator(settings, model, threads, **kwargs)
    if not it.initialize():
        return
    while True:
        sh = it.get()
        g = sh.geometry
        verts = np.asarray(g.verts, dtype=np.float64).reshape(-1, 3)
        faces = np.asarray(g.faces, dtype=np.int64).reshape(-1, 3)
        yield int(sh.id), verts, faces
        if on_progress is not None:
            try:
                on_progress(it.progress())
            except Exception:  # noqa: BLE001
                on_progress = None
        if not it.next():
            break


def _settings(**opts):
    import ifcopenshell.geom

    s = ifcopenshell.geom.settings()
    s.set("use-world-coords", True)
    for k, v in opts.items():
        s.set(k, v)
    return s


# ─────────────────────────────────────────────
# 본 해석
# ─────────────────────────────────────────────
def analyze_ifc(path: str, progress=None, threads=None) -> tuple[dict, dict, bytes, bytes]:
    """IFC 파일 → (result, props, geometry_bytes, rebar_geometry_bytes).

    result: 트리·객체·물량·검증 (JSON 직렬화 가능)
    props: 객체 키 → 속성(속성집합 포함) — 선택한 객체를 보여 줄 때만 쓴다
    geometry_bytes: 주 객체 float32 정점 + uint32 인덱스 (result["geometry"]가 위치를 기록,
                    객체의 geo = [정점 시작, 정점 수, 인덱스 시작, 인덱스 수], 인덱스는 객체 안 정점 번호)
    rebar_geometry_bytes: 철근 형상 — 같은 형식, result["rebar_geometry"]
    """
    import ifcopenshell
    import ifcopenshell.util.element as ue
    import ifcopenshell.util.unit as uu

    t0 = time.time()

    def step(pct, msg):
        if progress:
            progress(int(pct), msg)

    step(2, "IFC 파일 여는 중")
    try:
        model = ifcopenshell.open(path)
    except Exception as exc:  # noqa: BLE001
        raise BimEngineError(f"IFC 파일을 읽을 수 없습니다: {exc}") from exc
    schema = model.schema
    try:
        length_scale = uu.calculate_unit_scale(model)
        area_scale = uu.calculate_unit_scale(model, "AREAUNIT")
        volume_scale = uu.calculate_unit_scale(model, "VOLUMEUNIT")
    except Exception:  # noqa: BLE001
        length_scale = area_scale = volume_scale = 1.0

    products = [p for p in model.by_type("IfcElement") if not p.is_a("IfcOpeningElement")
                and not p.is_a("IfcVirtualElement")]
    if not products:
        raise BimEngineError("IFC 안에 건물 객체(IfcElement)가 없습니다.")

    # GlobalId가 겹치는 손상 파일도 있다 — 겹치면 STEP 번호를 키로 쓴다.
    guid_count = Counter(p.GlobalId for p in products)
    dup_guid = [g for g, c in guid_count.items() if c > 1]

    def key_of(p):
        return p.GlobalId if guid_count.get(p.GlobalId) == 1 else f"#{p.id()}"

    rebar_products = [p for p in products if p.is_a("IfcReinforcingElement")]
    rebar_ids = {p.id() for p in rebar_products}
    main_products = [p for p in products if p.id() not in rebar_ids]
    by_id = {p.id(): p for p in products}

    # ── 층 ──
    storeys = []
    for s in model.by_type("IfcBuildingStorey"):
        elev = _num(s.Elevation)
        storeys.append({"k": s.GlobalId, "id": s.id(), "name": s.Name or s.LongName or f"층 #{s.id()}",
                        "elev": round(elev * length_scale, 4) if elev is not None else None})
    storeys.sort(key=lambda s: (s["elev"] is None, s["elev"] if s["elev"] is not None else 0, s["name"]))
    storey_key = {s["id"]: s["k"] for s in storeys}

    projects = model.by_type("IfcProject")
    buildings = model.by_type("IfcBuilding")
    sites = model.by_type("IfcSite")

    # ── 형상 (주 객체) ──
    step(8, "3D 형상 만드는 중")
    last = {"p": -1}

    def geo_progress(pct):
        p = 8 + int(pct * 0.32)
        if p != last["p"]:
            last["p"] = p
            step(p, f"3D 형상 만드는 중 ({pct}%)")

    voids = defaultdict(list)  # host id → [opening]
    for rel in model.by_type("IfcRelVoidsElement"):
        host = rel.RelatingBuildingElement
        op = rel.RelatedOpeningElement
        if host is not None and op is not None:
            voids[host.id()].append(op)

    # 이미 면으로 쪼개진 무거운 객체는 가벼운 엔진으로, 나머지(물량이 걸린 부재 포함)는 정밀 엔진으로
    meshes, rough_ids = light_meshes(model, main_products, set(voids), length_scale, threads=threads)
    precise = [p for p in main_products if p.id() not in meshes]
    for eid, v, f in _iterate(model, _settings(), include=precise, on_progress=geo_progress, threads=threads):
        if len(f):
            meshes[eid] = (v, f)
    step(40, "개구부 형상 확인 중")

    # 개구부가 있는 호스트: 개구부를 빼지 않은 체적(총체적)도 구한다
    hosts = [by_id[h] for h in voids if h in by_id and h not in rebar_ids]
    gross_meshes = {}
    if hosts:
        for eid, v, f in _iterate(model, _settings(**{"disable-opening-subtractions": True}), include=hosts, threads=threads):
            if len(f):
                gross_meshes[eid] = (v, f)
    opening_meshes = {}
    all_openings = [op for ops in voids.values() for op in ops]
    if all_openings:
        for eid, v, f in _iterate(model, _settings(), include=all_openings, threads=threads):
            opening_meshes[eid] = (v, f)

    # 철근 형상(표시·개수 검산용, 원 분할 6각으로 가볍게)
    step(52, "철근 형상 확인 중")
    rebar_meshes = {}
    rebar_geometry_skipped = False
    if rebar_products:
        if len(rebar_products) <= MAX_REBAR_GEOMETRY:
            for eid, v, f in _iterate(model, _settings(**{"circle-segments": 6}), include=rebar_products, threads=threads):
                if len(f):
                    rebar_meshes[eid] = (v, f)
        else:
            rebar_geometry_skipped = True

    # ── 좌표 원점: 주 객체 범위의 중심(1m 단위) — float32 정밀도를 지키려고 ──
    all_pts = [v.min(axis=0) for v, _f in meshes.values()] + [v.max(axis=0) for v, _f in meshes.values()]
    if not all_pts:
        all_pts = [v.min(axis=0) for v, _f in rebar_meshes.values()] + [v.max(axis=0) for v, _f in rebar_meshes.values()]
    if not all_pts:
        raise BimEngineError("형상을 하나도 만들지 못했습니다. IFC 형상 표현(Representation)을 확인해 주세요.")
    pts = np.array(all_pts)
    origin = np.round((pts.min(axis=0) + pts.max(axis=0)) / 2.0)

    step(58, "부재·재질 분류 중")
    elements = []
    props = {}
    flags_global = []
    el_index = {}
    for p in main_products:
        eid = p.id()
        k = key_of(p)
        cat = category_of(p.is_a(), p)
        ptype = getattr(p, "PredefinedType", None)
        type_obj = ue.get_type(p)
        layers, mat_kind = _material_layers(p)
        psets = _psets(p)
        extra = " ".join(str(v) for ps in psets.values() for kk, v in ps.items()
                         if isinstance(v, str) and ("strength" in kk.lower() or "강도" in kk or "grade" in kk.lower()))
        mat = classify_material(layers, mat_kind, length_scale, extra)
        st = _storey_of(p)
        el = {
            "k": k, "id": eid, "guid": p.GlobalId, "cls": p.is_a(), "pt": str(ptype) if ptype else None,
            "name": p.Name or "", "type": (type_obj.Name if type_obj is not None else "") or "",
            "tag": getattr(p, "Tag", None) or "",
            "storey": storey_key.get(st.id()) if st is not None else None,
            "cat": cat, "mat": mat, "geo": None, "bb": None, "flags": [],
        }
        props[k] = {
            "attributes": {
                "GlobalId": p.GlobalId, "Class": p.is_a(), "Name": p.Name, "Description": p.Description,
                "ObjectType": getattr(p, "ObjectType", None), "Tag": getattr(p, "Tag", None),
                "PredefinedType": str(ptype) if ptype else None,
                "Type": type_obj.Name if type_obj is not None else None,
                "Storey": st.Name if st is not None else None,
                "STEP": f"#{eid}",
            },
            "materials": {"kind": mat_kind, "layers": [
                {"name": n, "thickness_mm": round(t * length_scale * 1000, 1) if t is not None else None,
                 "fraction": fr} for n, t, fr in layers]},
            "psets": psets,
        }
        el["_qto"] = _qto_values(psets, volume_scale, area_scale, length_scale)
        el_index[eid] = len(elements)
        elements.append(el)

    # ── 객체별 형상 지표 ──
    step(62, "체적·면적 계산 중")
    tris_by_el = {}
    for el in elements:
        mv = meshes.get(el["id"])
        q = {"qto": el.pop("_qto")}
        if mv is None:
            el["q"] = q
            if el["cls"] not in ("IfcStair", "IfcRoof", "IfcCurtainWall", "IfcElementAssembly"):
                el["flags"].append({"lv": "warn", "code": "G2", "msg": "형상을 만들지 못함 — 물량 산출 불가"})
            continue
        v, f = mv
        mm = mesh_metrics(v, f)
        area, normal = face_orientation_areas(v, f, mm["sign"])
        nz = normal[:, 2]
        q.update({
            "vol_net": round(mm["volume"], 6), "closed": mm["closed"],
            "a_top": round(float(area[nz > 0.7].sum()), 4),
            "a_bot": round(float(area[nz < -0.7].sum()), 4),
            "a_side": round(float(area[(nz <= 0.7) & (nz >= -0.7)].sum()), 4),
        })
        gm = gross_meshes.get(el["id"])
        if gm is not None:
            gmm = mesh_metrics(*gm)
            q["vol_gross"] = round(gmm["volume"], 6)
            q["vol_open"] = round(max(0.0, gmm["volume"] - mm["volume"]), 6)
        el["q"] = q
        el["bb"] = [round(x, 4) for x in (v.min(axis=0) - origin).tolist() + (v.max(axis=0) - origin).tolist()]
        el["_abs_bb"] = np.concatenate([v.min(axis=0), v.max(axis=0)])
        if el["mat"]["class"] != "non_concrete":  # 콘크리트가 아닌 객체는 접합·겹침 계산에 쓰지 않는다
            tris_by_el[el["id"]] = (v[f], area, normal)
        if el["id"] in rough_ids:
            el["flags"].append({"lv": "info", "code": "G3",
                                "msg": "면이 아주 많은 가구·설비 객체 — 표시용 간이 형상(일부 면이 빠질 수 있음, 합계와 무관)"})
        if not mm["closed"] and el["mat"]["class"] != "non_concrete":
            el["flags"].append({"lv": "warn", "code": "G1",
                                "msg": "형상이 닫혀 있지 않음 — 체적 신뢰도 낮음(모델 확인 필요)"})
        qn = q["qto"].get("NetVolume")
        if qn and mm["volume"] > 0 and el["mat"]["class"] == "cip":
            diff = abs(mm["volume"] - qn) / qn
            if diff > 0.05:
                el["flags"].append({"lv": "info", "code": "Q1",
                                    "msg": f"IFC 수량 NetVolume {qn:.3f}㎥와 형상 체적 {mm['volume']:.3f}㎥ 차이 {diff * 100:.1f}%"})

    # ── 중복 객체(같은 클래스·같은 위치·같은 체적) ──
    sig = defaultdict(list)
    for el in elements:
        if el.get("bb") and el["q"].get("vol_net"):
            s = (el["cls"], tuple(round(x, 3) for x in el["bb"]), round(el["q"]["vol_net"], 4))
            sig[s].append(el)
    duplicates = []
    for group in sig.values():
        if len(group) > 1:
            keys = [g["k"] for g in group]
            duplicates.append({"keys": keys, "cls": group[0]["cls"], "vol": group[0]["q"]["vol_net"]})
            for g in group:
                g["flags"].append({"lv": "warn", "code": "D1",
                                   "msg": f"같은 위치·같은 형상의 객체 {len(group)}개 — 중복 모델링 의심"})

    # ── 콘크리트 대상 ──
    # conc_els: 자동으로 합계에 넣는 현장타설 콘크리트(겹침 공제는 이들끼리만)
    # solid_els: 콘크리트로 확인된 모든 부재(현장타설+프리캐스트) — 거푸집 접합면 공제와 철근 호스트 후보
    # calc_els: 물량을 미리 계산해 두는 부재 — 위 둘 + 재질 미확인 구조부재(사람이 포함시키면 그 값을 쓴다)
    def _has_geo(el):
        return el["id"] in tris_by_el and (el.get("q") or {}).get("vol_net", 0) > 0

    conc_els = [el for el in elements if el["mat"]["class"] == "cip" and _has_geo(el)]
    solid_els = [el for el in elements if el["mat"]["class"] in ("cip", "precast") and _has_geo(el)]
    calc_els = solid_els + [el for el in elements if el["mat"]["class"] in ("unknown", "mixed")
                            and el["cat"] != "기타" and _has_geo(el)]
    conc_ids = [el["id"] for el in conc_els]
    conc_bb = np.array([el["_abs_bb"] for el in conc_els]) if conc_els else np.zeros((0, 6))
    solid_ids = [el["id"] for el in solid_els]
    solid_bb = np.array([el["_abs_bb"] for el in solid_els]) if solid_els else np.zeros((0, 6))

    def _near(bbs, ids, bb, exclude_id, pad):
        if len(bbs) == 0:
            return []
        m = ((bbs[:, 0] - pad <= bb[3]) & (bb[0] - pad <= bbs[:, 3]) &
             (bbs[:, 1] - pad <= bb[4]) & (bb[1] - pad <= bbs[:, 4]) &
             (bbs[:, 2] - pad <= bb[5]) & (bb[2] - pad <= bbs[:, 5]))
        return [i for i in np.nonzero(m)[0].tolist() if ids[i] != exclude_id]

    def neighbours(bb, exclude_id, pad=0.02):
        return _near(conc_bb, conc_ids, bb, exclude_id, pad)

    # ── 겹침(중복 체적) ──
    step(70, "부재 간 겹침 확인 중")
    convex_cache = {}
    overlaps = []
    overlap_deduct = defaultdict(float)
    checked = set()
    for i, a in enumerate(conc_els):
        for j in neighbours(a["_abs_bb"], a["id"], pad=0.0):
            if (min(i, j), max(i, j)) in checked:
                continue
            checked.add((min(i, j), max(i, j)))
            b = conc_els[j]
            lo = np.maximum(a["_abs_bb"][:3], b["_abs_bb"][:3])
            hi = np.minimum(a["_abs_bb"][3:], b["_abs_bb"][3:])
            dim = hi - lo
            if np.any(dim < 0.005):
                continue
            box_vol = float(np.prod(dim))
            if box_vol < 0.0005:
                continue
            for x in (a, b):
                if x["id"] not in convex_cache:
                    tx, _ax, nx = tris_by_el[x["id"]]
                    convex_cache[x["id"]] = convex_planes(tx, nx)
            pla, plb = convex_cache[a["id"]], convex_cache[b["id"]]
            if pla is not None and plb is not None and a["q"].get("closed") and b["q"].get("closed"):
                ta, _aa, na_ = tris_by_el[a["id"]]
                tb, _ab, nb_ = tris_by_el[b["id"]]
                vol = convex_overlap_volume(ta, na_, pla, tb, nb_, plb)
                how = "정확(볼록 다면체 교차)"
            else:
                n_ax = np.clip(np.ceil(dim / max(0.01, (box_vol / 1500.0) ** (1 / 3))), 2, 14).astype(int)
                axes = [lo[d] + (np.arange(n_ax[d]) + 0.5) * dim[d] / n_ax[d] for d in range(3)]
                g = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
                ina = points_inside_mesh(g, tris_by_el[a["id"]][0])
                if not ina.any():
                    continue
                inb = points_inside_mesh(g[ina], tris_by_el[b["id"]][0])
                frac = float(inb.sum()) / len(g)
                vol = frac * box_vol
                how = f"표본 추정({len(g)}점)"
            if vol < 0.001:
                continue
            pa, pb = OVERLAP_PRIORITY.get(a["cat"], 9), OVERLAP_PRIORITY.get(b["cat"], 9)
            if pa < pb or (pa == pb and a["id"] < b["id"]):
                keep, lose = a, b
            else:
                keep, lose = b, a
            same = a["cat"] == b["cat"]
            vol_c = vol * min(lose["mat"]["ratio"], keep["mat"]["ratio"])
            overlap_deduct[lose["id"]] += vol_c
            overlaps.append({"a": keep["k"], "b": lose["k"], "a_cat": keep["cat"], "b_cat": lose["cat"],
                             "a_name": keep["name"], "b_name": lose["name"],
                             "vol": round(vol, 4), "deducted": round(vol_c, 4), "same_cat": same, "how": how,
                             "lv": "warn" if same else "info"})
            msg = (f"{keep['cat']} '{keep['name'] or keep['k']}'와 {vol:.3f}㎥ 겹침 → 이 부재에서 공제"
                   + (" (같은 종류 부재끼리 겹침 — 모델 오류 의심)" if same else ""))
            lose["flags"].append({"lv": "warn" if same else "info", "code": "V1", "msg": msg})

    # ── 콘크리트·거푸집 ──
    step(78, "콘크리트·거푸집 산출 중")
    for el in calc_els:
        q = el["q"]
        auto = el["mat"]["class"] == "cip"
        ratio = el["mat"]["ratio"] if el["mat"]["class"] in ("cip", "precast") and el["mat"]["ratio"] > 0 else 1.0
        base = q["vol_net"] * ratio
        ded = min(overlap_deduct.get(el["id"], 0.0), base) if auto else 0.0
        m3 = max(0.0, base - ded)
        parts = [f"형상 체적 {q['vol_net']:.4f}㎥"]
        if q.get("vol_open"):
            parts[0] = (f"총체적 {q['vol_gross']:.4f}㎥ − 개구부 {q['vol_open']:.4f}㎥ = "
                        f"순체적 {q['vol_net']:.4f}㎥")
        if ratio < 1:
            parts.append(f"× 콘크리트 비율 {ratio:.3f}")
        if ded > 0:
            parts.append(f"− 겹침 공제 {ded:.4f}㎥")
        formula = " ".join(parts) + f" = {m3:.4f}㎥"
        if not auto:
            formula += (" (프리캐스트 — 수동 포함 시 적용)" if el["mat"]["class"] == "precast"
                        else " (재질 미확인 — 수동 포함 시 적용, 겹침 공제 없음)")
        el["conc"] = {"m3": round(m3, 4), "overlap": round(ded, 4), "formula": formula, "auto": auto}

        # 거푸집: 부재별 규칙 + 콘크리트 부재(현장타설·프리캐스트)와 맞닿은 면 공제
        #  - 상부면(위를 보는 면)은 넣지 않는다.
        #  - 기초·기둥·벽은 바닥에 놓인 밑면을 넣지 않되, 밑면보다 높은 곳의 아랫면(인방 밑 등)은 넣는다.
        #  - 개구부 마구리(개구부를 뚫어 생긴 면)는 방향과 상관없이 넣는다 — 박스아웃 거푸집.
        tri_pts, area, normal = tris_by_el[el["id"]]
        nz = normal[:, 2]
        cat = el["cat"]
        top = nz > 0.7
        bot = nz < -0.7
        side = ~top & ~bot
        zmin = float(el["_abs_bb"][2])
        tri_zmax = tri_pts[:, :, 2].max(axis=1)
        elevated_bot = bot & (tri_zmax > zmin + 0.01)
        reveal = np.zeros(len(area), dtype=bool)
        gm = gross_meshes.get(el["id"])
        if gm is not None and q.get("vol_open", 0) > 1e-6:
            cen = tri_pts.mean(axis=1) + normal * 0.005
            reveal = points_inside_mesh(cen, gm[0][gm[1]])
        is_base = (el["pt"] or "").upper() == "BASESLAB"
        if cat in ("기초", "기둥", "벽"):
            use = side | elevated_bot | reveal
            rule = "측면 (바닥 밑면·상부면 제외)"
        elif cat == "슬래브":
            use = side | reveal | ((bot & (not is_base)) | (elevated_bot & is_base))
            rule = "하부+측면" if not is_base else "측면 (기초판 BASESLAB — 바닥 밑면 제외)"
        elif cat in ("보", "계단"):
            use = side | bot | reveal
            rule = "측면+하부"
        else:
            use = side | bot | reveal
            rule = "측면+하부 (부재 유형 미확인 — 기준 확인 필요)"
        a_side = float(area[use & side & ~reveal].sum())
        a_bot = float(area[use & bot & ~reveal].sum())
        a_rev = float(area[use & reveal].sum())
        contact = 0.0
        sel = np.nonzero(use & (area > 1e-8))[0]
        nb = _near(solid_bb, solid_ids, el["_abs_bb"], el["id"], 0.02)
        if len(sel) and nb:
            # 1) 맞붙은 면(같은 평면에서 마주 봄): 다각형 교차로 정확히.
            #    우선순위가 높은 부재와 겹쳐 같은 면을 공유하면(같은 방향) 그 면은 상대 부재 거푸집이다.
            exact = np.zeros(len(sel))
            my_pr = OVERLAP_PRIORITY.get(cat, 9)
            for j in nb:
                other = solid_els[j]
                tb, _ab, nbn = tris_by_el[other["id"]]
                exact += coplanar_contact(tri_pts[sel], normal[sel], tb, nbn)
                o_pr = OVERLAP_PRIORITY.get(other["cat"], 9)
                if o_pr < my_pr or (o_pr == my_pr and other["id"] < el["id"]):
                    exact += coplanar_contact(tri_pts[sel], normal[sel], tb, nbn, same_direction=True)
            exact = np.minimum(exact, area[sel])
            contact += float(exact.sum())
            # 2) 맞붙은 면이 없는 삼각형: 다른 부재 속에 파묻힌 부분을 표본점으로.
            #    일부만 파묻힌 삼각형은 16배 촘촘하게 다시 잰다.
            rest = sel[exact <= 1e-9]

            def embedded(idx, target, kmax):
                pts, owner, sub_a = _subdivide_points(tri_pts[idx], area[idx], target=target, kmax=kmax)
                pts = pts + normal[idx][owner] * 0.01
                hit = np.zeros(len(pts), dtype=bool)
                for j in nb:
                    ob = solid_els[j]["_abs_bb"]
                    cand = np.nonzero(~hit & np.all(pts >= ob[:3] - 1e-6, axis=1) & np.all(pts <= ob[3:] + 1e-6, axis=1))[0]
                    if len(cand) == 0:
                        continue
                    inside = points_inside_mesh(pts[cand], tris_by_el[solid_ids[j]][0])
                    hit[cand[inside]] = True
                return owner, sub_a, hit

            if len(rest):
                # 볼록한 이웃(기둥·보·기초 등 대부분)은 평면으로 잘라 정확히, 볼록이 아니면 표본점
                emb = np.zeros(len(rest))
                sampled_nb = []
                shifted = tri_pts[rest] + normal[rest][:, None, :] * 0.01
                for j in nb:
                    oid = solid_ids[j]
                    if oid not in convex_cache:
                        tb, _ab, nbn = tris_by_el[oid]
                        convex_cache[oid] = convex_planes(tb, nbn)
                    planes = convex_cache[oid]
                    ob = solid_els[j]["_abs_bb"]
                    tmin, tmax = shifted.min(axis=1), shifted.max(axis=1)
                    near_idx = np.nonzero(np.all(tmax >= ob[:3] - 1e-6, axis=1) & np.all(tmin <= ob[3:] + 1e-6, axis=1))[0]
                    if len(near_idx) == 0:
                        continue
                    if planes is None:
                        sampled_nb.append(j)
                        continue
                    for t in near_idx:
                        emb[t] += clipped_area_in_convex(shifted[t], planes)
                contact += float(np.minimum(emb, area[rest]).sum())
                if sampled_nb:
                    nb_saved = nb
                    nb = sampled_nb
                    left = rest[emb < area[rest] - 1e-9]
                    if len(left):
                        owner, sub_a, hit = embedded(left, 0.01, 40)
                        n_hit = np.bincount(owner, weights=hit.astype(float), minlength=len(left))
                        n_all = np.bincount(owner, minlength=len(left))
                        full = (n_hit == n_all) & (n_all > 0)
                        partial = (n_hit > 0) & ~full
                        contact += float(area[left][full].sum())
                        if partial.any():
                            _o2, sub_a2, hit2 = embedded(left[partial], 0.01 / 16, 160)
                            contact += float(sub_a2[hit2].sum())
                    nb = nb_saved
        total = max(0.0, a_side + a_bot + a_rev - contact)
        form_parts = []
        if a_side:
            form_parts.append(f"측면 {a_side:.3f}㎡")
        if a_bot:
            form_parts.append(f"하부 {a_bot:.3f}㎡")
        if a_rev:
            form_parts.append(f"개구부 마구리 {a_rev:.3f}㎡")
        formula = " + ".join(form_parts) if form_parts else "0"
        if contact > 0:
            formula += f" − 다른 콘크리트 부재와 맞닿은 면 {contact:.3f}㎡"
        formula += f" = {total:.3f}㎡"
        el["form"] = {"m2": round(total, 4), "side": round(a_side, 4), "bot": round(a_bot, 4),
                      "reveal": round(a_rev, 4), "contact": round(contact, 4), "rule": rule, "formula": formula}
        if el["mat"].get("layered"):
            el["flags"].append({"lv": "info", "code": "M2",
                                "msg": "다층 재료 부재 — 콘크리트는 층 두께 비율, 거푸집은 부재 외곽면 기준(근사)"})

    for el in elements:
        if el["mat"]["class"] in ("unknown", "mixed") and el["cat"] != "기타" and el.get("q", {}).get("vol_net"):
            el["flags"].append({"lv": "warn", "code": "M1",
                                "msg": "재질 미확인 — 콘크리트 합계에서 제외됨 (수동으로 포함 가능)"})
        elif el["mat"]["class"] == "precast" and el.get("q", {}).get("vol_net"):
            el["flags"].append({"lv": "info", "code": "M3",
                                "msg": "프리캐스트/패널로 판정 — 현장타설 합계에서 제외됨 (수동으로 포함 가능)"})

    # ── 개구부 검증 ──
    step(86, "개구부 검증 중")
    openings = []
    filled_ids = set()
    for host_id, ops in voids.items():
        host = by_id.get(host_id)
        if host is None:
            continue
        host_el = elements[el_index[host_id]] if host_id in el_index else None
        for op in ops:
            fills = []
            for rel in getattr(op, "HasFillings", None) or []:
                fe = rel.RelatedBuildingElement
                if fe is not None:
                    fills.append(fe)
                    filled_ids.add(fe.id())
            om = opening_meshes.get(op.id())
            opsets = _psets(op)
            oq = _qto_values(opsets, volume_scale, area_scale, length_scale)
            w, h = oq.get("Width"), oq.get("Height")
            if w and h:
                a_op, basis = w * h, f"IFC 수량 {w:.3f}×{h:.3f}m"
            elif om is not None and len(om[0]):
                d = _principal_dims(om[0])
                a_op, basis = d[0] * d[1], f"개구부 형상 주축 {d[0]:.3f}×{d[1]:.3f}m"
            else:
                a_op, basis = None, "크기 확인 불가"
            rec = {"k": op.GlobalId, "host": host_el["k"] if host_el else f"#{host_id}",
                   "host_cat": host_el["cat"] if host_el else None, "name": op.Name or "",
                   "fill": [f.is_a() + (f" '{f.Name}'" if f.Name else "") for f in fills],
                   "area": round(a_op, 4) if a_op else None, "basis": basis, "checks": []}
            if not fills:
                rec["checks"].append({"lv": "info", "msg": "채움 객체 없음(빈 개구부 — 설비·샤프트 등 확인)"})
            if a_op is not None and a_op <= SMALL_OPENING_M2:
                rec["checks"].append({"lv": "info",
                                      "msg": f"소규모 개구부({SMALL_OPENING_M2}㎡ 이하) — 공제 여부 적용 기준 확인"})
            if host_el and host_el.get("q", {}).get("vol_gross") is not None and host_el["q"].get("vol_open", 0) < 1e-6:
                rec["checks"].append({"lv": "warn", "msg": "호스트 형상에서 개구부 체적이 빠지지 않음 — 위치 확인"})
            openings.append(rec)
    for p in main_products:
        if (p.is_a("IfcDoor") or p.is_a("IfcWindow")) and p.id() not in filled_ids:
            el = elements[el_index[p.id()]]
            el["flags"].append({"lv": "warn", "code": "O4",
                                "msg": "개구부와 연결되지 않은 창호 — 벽·슬래브에서 공제되지 않았을 수 있음"})

    # ── 철근 ──
    step(90, "철근 산출 중")
    bars = []
    rebar_by_host = defaultdict(lambda: {"kg": 0.0, "n": 0})
    host_els = calc_els
    host_bb = np.array([el["_abs_bb"] for el in host_els]) if host_els else np.zeros((0, 6))
    for p in rebar_products:
        k = key_of(p)
        psets = _psets(p)
        type_obj = ue.get_type(p)
        d = _num(getattr(p, "NominalDiameter", None))
        if d is None and type_obj is not None:
            d = _num(getattr(type_obj, "NominalDiameter", None))
        d_m = d * length_scale if d else None
        L = _num(getattr(p, "BarLength", None))
        if L is None:
            for ps in psets.values():
                if "BarLength" in ps and _num(ps["BarLength"]):
                    L = _num(ps["BarLength"])
                    break
        if L is None and type_obj is not None:
            L = _num(getattr(type_obj, "BarLength", None))
        L_m = L * length_scale if L else None
        mv = rebar_meshes.get(p.id())
        geo_vol = mesh_metrics(*mv)["volume"] if mv is not None else None
        name_text = " ".join(filter(None, [p.Name, getattr(p, "ObjectType", None),
                                           type_obj.Name if type_obj is not None else None]))
        ks = None
        m_ks = re.search(r"\b(?:H|S|U)?D\s?(10|13|16|19|22|25|29|32|35|38)\b", name_text, re.I)
        if m_ks:
            ks = "D" + m_ks.group(1)
        elif d_m:
            for code, dia in KS_REBAR_DIAMETER_MM.items():
                if abs(d_m * 1000 - dia) <= 0.25:
                    ks = code
                    break
        n_bars = 1
        flags = []
        if p.is_a("IfcReinforcingBar") and d_m and L_m:
            # 6각 분할 단면적 보정(정육각형/원 = 0.827)
            nominal_vol = math.pi / 4 * d_m * d_m * L_m
            if geo_vol:
                poly = (6 / (2 * math.pi)) * math.sin(2 * math.pi / 6)
                r = geo_vol / (nominal_vol * poly)
                if r > 1.5 and abs(r - round(r)) < 0.2:
                    n_bars = int(round(r))
                elif abs(r - 1) > 0.2:
                    flags.append(f"형상 체적/공칭 체적 비 {r:.2f} — 길이·지름 속성 확인 필요")
            if ks:
                unit = REBAR_UNIT_WEIGHT[ks]
                kg = unit * L_m * n_bars
                basis = f"{ks} {unit:.3f}kg/m(KS 단위중량) × {L_m:.3f}m" + (f" × {n_bars}본" if n_bars > 1 else "")
            else:
                unit = math.pi / 4 * d_m * d_m * STEEL_DENSITY
                kg = unit * L_m * n_bars
                basis = (f"π/4×{d_m * 1000:.1f}mm²×7,850kg/㎥ = {unit:.3f}kg/m × {L_m:.3f}m"
                         + (f" × {n_bars}본" if n_bars > 1 else ""))
            src = "IFC 철근 속성(지름·길이)"
        elif geo_vol:
            kg = geo_vol * STEEL_DENSITY
            basis = f"철근 형상 체적 {geo_vol * 1e6:.1f}cm³ × 7,850kg/㎥ (6각 근사 — 실제보다 약 17% 작을 수 있음)"
            src = "IFC 철근 형상"
            flags.append("지름·길이 속성이 없어 형상 체적으로 계산 — 근사")
        else:
            kg = None
            basis = "지름·길이·형상이 없어 계산 불가"
            src = None
            flags.append("계산 불가")
        # 호스트: 철근 중심·경로 점이 가장 많이 들어 있는 부재(콘크리트 또는 재질 미확인 구조부재)
        host_k = None
        if mv is not None and host_els:
            vv = mv[0]
            samples = np.vstack([vv.mean(axis=0)[None, :], vv[np.linspace(0, len(vv) - 1, 7).astype(int)]])
            lo_s, hi_s = samples.min(axis=0), samples.max(axis=0)
            cand = np.nonzero(np.all(hi_s >= host_bb[:, :3] - 0.05, axis=1) & np.all(lo_s <= host_bb[:, 3:] + 0.05, axis=1))[0]
            best, best_n = None, 0
            for j in cand:
                inside = int(points_inside_mesh(samples, tris_by_el[host_els[j]["id"]][0]).sum())
                if inside > best_n:
                    best, best_n = j, inside
            if best is not None:
                host_k = host_els[best]["k"]
        if host_k is None:
            agg = ue.get_aggregate(p)
            if agg is not None and agg.id() in el_index and elements[el_index[agg.id()]]["mat"]["class"] in ("cip", "precast"):
                host_k = elements[el_index[agg.id()]]["k"]
        st = _storey_of(p)
        bar = {"k": k, "id": p.id(), "cls": p.is_a(), "name": p.Name or "", "ks": ks,
               "d_mm": round(d_m * 1000, 2) if d_m else None, "L_m": round(L_m, 4) if L_m else None,
               "n": n_bars, "kg": round(kg, 4) if kg is not None else None, "basis": basis, "src": src,
               "host": host_k, "storey": storey_key.get(st.id()) if st is not None else None,
               "geo": None, "flags": flags}
        if mv is not None:
            bar["_mesh"] = mv
        bars.append(bar)
        if host_k and kg is not None:
            rebar_by_host[host_k]["kg"] += kg
            rebar_by_host[host_k]["n"] += n_bars
        props[k] = {"attributes": {"GlobalId": p.GlobalId, "Class": p.is_a(), "Name": p.Name,
                                   "NominalDiameter_mm": round(d_m * 1000, 2) if d_m else None,
                                   "BarLength_m": round(L_m, 4) if L_m else None,
                                   "Host": host_k, "STEP": f"#{p.id()}"},
                    "materials": {"kind": None, "layers": []}, "psets": psets}

    el_by_k = {el["k"]: el for el in elements}
    for hk, r in rebar_by_host.items():
        el = el_by_k.get(hk)
        if el is not None:
            el["rebar"] = {"kg": round(r["kg"], 3), "n": r["n"],
                           "formula": f"이 부재 안의 IFC 철근 {r['n']}본 Σ(단위중량×길이) = {r['kg']:.2f}kg"}
            if el["mat"]["class"] in ("unknown", "mixed"):
                el["flags"].append({"lv": "info", "code": "R4",
                                    "msg": f"재질 미확인이지만 철근 {r['n']}본이 들어 있음 — 콘크리트 부재일 가능성(확인 후 포함)"})
    # 철근이 호스트된 부재의 층이 없으면 철근 층을 따르고, 철근 층은 호스트 층을 따른다
    for b in bars:
        if b["host"] and el_by_k.get(b["host"], {}).get("storey"):
            b["storey"] = el_by_k[b["host"]]["storey"]

    # ── 형상 바이너리 — 주 객체와 철근을 따로(철근은 켤 때만 내려받는다) ──
    step(95, "뷰어 데이터 저장 중")

    def packer():
        state = {"pos": [], "idx": [], "v": 0, "i": 0}

        def pack(obj, v, f):
            vv = (v - origin).astype(np.float32)
            ff = f.astype(np.uint32)
            obj["geo"] = [state["v"], len(vv), state["i"], int(ff.size)]
            state["pos"].append(vv.reshape(-1))
            state["idx"].append(ff.reshape(-1))
            state["v"] += len(vv)
            state["i"] += int(ff.size)

        def done():
            pos = np.concatenate(state["pos"]) if state["pos"] else np.zeros(0, np.float32)
            idx = np.concatenate(state["idx"]) if state["idx"] else np.zeros(0, np.uint32)
            meta = {"format": "f32-positions+u32-indices", "vertices": int(state["v"]),
                    "indices": int(state["i"]), "index_offset_bytes": int(pos.size * 4)}
            return pos.astype("<f4").tobytes() + idx.astype("<u4").tobytes(), meta
        return pack, done

    pack_main, done_main = packer()
    for el in elements:
        mv = meshes.get(el["id"])
        if mv is not None:
            pack_main(el, *mv)
    geometry_bytes, geo_meta = done_main()
    pack_bar, done_bar = packer()
    for b in bars:
        mv = b.pop("_mesh", None)
        if mv is not None:
            pack_bar(b, *mv)
            b["bb"] = [round(x, 4) for x in (mv[0].min(axis=0) - origin).tolist() + (mv[0].max(axis=0) - origin).tolist()]
    rebar_bytes, rebar_meta = done_bar()

    for el in elements:
        el.pop("_abs_bb", None)

    # ── 전체 검증 목록 ──
    if dup_guid:
        flags_global.append({"lv": "warn", "code": "I1",
                             "msg": f"GlobalId가 겹치는 객체 {len(dup_guid)}종 — STEP 번호로 구분함"})
    if not storeys:
        flags_global.append({"lv": "warn", "code": "S1",
                             "msg": "IFC에 층(IfcBuildingStorey)이 없음 — 모든 부재가 '층 미지정'으로 묶임"})
    unassigned = sum(1 for el in elements if el["storey"] is None and el.get("q", {}).get("vol_net"))
    if storeys and unassigned:
        flags_global.append({"lv": "info", "code": "S2", "msg": f"층에 속하지 않은 부재 {unassigned}개"})
    if not rebar_products:
        flags_global.append({"lv": "info", "code": "R1",
                             "msg": "IFC에 철근 객체가 없음 — 실측 철근 수량 없음 (추정 범위는 참고로만 따로 표시)"})
    else:
        unhosted = [b for b in bars if not b["host"]]
        if unhosted:
            flags_global.append({"lv": "warn", "code": "R2",
                                 "msg": f"콘크리트 부재 안에서 찾지 못한 철근 {len(unhosted)}개 — 층·부재 미배정으로 합산"})
        if rebar_geometry_skipped:
            flags_global.append({"lv": "info", "code": "R3",
                                 "msg": f"철근 객체가 {len(rebar_products)}개로 많아 철근 형상은 만들지 않음(속성값으로만 산출)"})
    no_cip = sum(1 for el in elements if el["mat"]["class"] == "cip")
    unknown_struct = sum(1 for el in elements if el["mat"]["class"] in ("unknown", "mixed")
                         and el["cat"] != "기타" and el.get("q", {}).get("vol_net"))
    if no_cip == 0:
        flags_global.append({"lv": "warn", "code": "M0",
                             "msg": "현장타설 콘크리트로 판정된 부재가 없음 — 재질 미확인 부재는 수동으로 포함할 수 있음"})
    if unknown_struct:
        flags_global.append({"lv": "warn", "code": "M1",
                             "msg": f"재질 미확인 구조 부재 {unknown_struct}개 — 콘크리트 합계에서 제외됨"})

    proj = projects[0] if projects else None
    result = {
        "engine": ENGINE_VERSION,
        "meta": {
            "schema": schema,
            "project": (proj.Name or proj.LongName) if proj is not None else None,
            "site": sites[0].Name if sites else None,
            "building": buildings[0].Name if buildings else None,
            "application": _application(model),
            "length_unit_m": length_scale,
            "origin": origin.tolist(),
            "seconds": round(time.time() - t0, 1),
            "counts": {"elements": len(elements), "rebars": len(bars), "openings": len(openings),
                       "with_geometry": sum(1 for el in elements if el["geo"])},
        },
        "storeys": storeys,
        "elements": elements,
        "bars": bars,
        "openings": openings,
        "overlaps": overlaps,
        "duplicates": duplicates,
        "flags": flags_global,
        "geometry": geo_meta,
        "rebar_geometry": rebar_meta,
    }
    step(100, "완료")
    return result, props, geometry_bytes, rebar_bytes


def _application(model):
    try:
        apps = model.by_type("IfcApplication")
        if apps:
            a = apps[0]
            return " ".join(filter(None, [a.ApplicationFullName, a.Version]))
    except Exception:  # noqa: BLE001
        pass
    try:
        return model.header.file_name.originating_system
    except Exception:  # noqa: BLE001
        return None


# ─────────────────────────────────────────────
# 수동 조정 반영·집계
# ─────────────────────────────────────────────
ADJUST_FIELDS = {
    "include": "콘크리트 산출 포함/제외",
    "concrete_m3": "콘크리트(㎥)",
    "formwork_m2": "거푸집(㎡)",
    "rebar_kg": "철근(kg)",
}


def effective_elements(result: dict, adjustments: list[dict]) -> list[dict]:
    """수동 조정을 반영한 객체별 산출값.

    adjustments: [{"key", "field", "value", "reason"}] — 같은 키·항목은 나중 것이 이긴다.
    반환 행: k, storey, cat, included, conc, form, rebar(실측), 각 값의 원래값과 조정 여부
    """
    adj = {}
    for a in adjustments:
        adj[(a["key"], a["field"])] = a
    rows = []
    for el in result["elements"]:
        k = el["k"]
        q = el.get("q") or {}
        has_geo = bool(q.get("vol_net"))
        auto_inc = el["mat"]["class"] == "cip" and "conc" in el
        inc_adj = adj.get((k, "include"))
        included = auto_inc
        if inc_adj is not None:
            included = bool(inc_adj["value"])
        if not included and not auto_inc and inc_adj is None and not has_geo:
            continue
        conc0 = el.get("conc", {}).get("m3")
        form0 = el.get("form", {}).get("m2")
        if included and conc0 is None and has_geo:
            # 재질 미확인 부재를 사람이 포함시켰다 — 형상 체적 그대로(비율 1), 거푸집은 근사 규칙
            conc0 = q["vol_net"]
            cat = el["cat"]
            if cat in ("기초", "기둥", "벽"):
                form0 = q.get("a_side", 0.0)
            elif cat == "슬래브":
                form0 = q.get("a_side", 0.0) + q.get("a_bot", 0.0)
            else:
                form0 = q.get("a_side", 0.0) + q.get("a_bot", 0.0)
        rebar0 = (el.get("rebar") or {}).get("kg")
        row = {"k": k, "storey": el["storey"], "cat": el["cat"], "cls": el["cls"], "name": el["name"],
               "included": included, "auto_included": auto_inc,
               "fck": el["mat"].get("fck"),
               "conc0": conc0, "form0": form0, "rebar0": rebar0,
               "conc": conc0 if included else 0.0, "form": form0 if included else 0.0,
               "rebar": rebar0, "adjusted": []}
        for field, col in (("concrete_m3", "conc"), ("formwork_m2", "form"), ("rebar_kg", "rebar")):
            a = adj.get((k, field))
            if a is not None and a.get("value") is not None:
                row[col] = float(a["value"])
                row["adjusted"].append(field)
        if inc_adj is not None:
            row["adjusted"].append("include")
        rows.append(row)
    return rows


def summarize(result: dict, adjustments: list[dict] | None = None) -> dict:
    """층×부재 집계. 철근은 실측(IFC 철근)과 추정 범위를 절대 섞지 않는다."""
    rows = effective_elements(result, adjustments or [])
    storey_names = {s["k"]: s["name"] for s in result["storeys"]}
    order = [s["k"] for s in result["storeys"]] + [None]
    table = {}
    totals = {"conc": 0.0, "form": 0.0, "rebar_kg": 0.0, "est_lo": 0.0, "est_hi": 0.0, "n": 0}
    has_rebar_objects = bool(result.get("bars"))
    for r in rows:
        if not r["included"]:
            continue
        key = (r["storey"], r["cat"])
        t = table.setdefault(key, {"storey": r["storey"], "storey_name": storey_names.get(r["storey"], "층 미지정"),
                                   "cat": r["cat"], "n": 0, "conc": 0.0, "form": 0.0, "rebar_kg": 0.0,
                                   "rebar_n_el": 0, "est_lo": 0.0, "est_hi": 0.0, "est_n_el": 0, "adjusted": 0})
        t["n"] += 1
        t["conc"] += r["conc"] or 0.0
        t["form"] += r["form"] or 0.0
        if r["adjusted"]:
            t["adjusted"] += 1
        if r["rebar"] is not None:
            t["rebar_kg"] += r["rebar"]
            t["rebar_n_el"] += 1
        else:
            lo_hi = TYPICAL_REBAR_RATIO_KG_M3.get(_RATIO_KEY.get(r["cat"], ""), None)
            if lo_hi and r["conc"]:
                t["est_lo"] += r["conc"] * lo_hi[0]
                t["est_hi"] += r["conc"] * lo_hi[1]
                t["est_n_el"] += 1
    # 콘크리트 부재 밖에서 찾은 철근(호스트 미확인)은 층·부재 없이 합계에만 넣고,
    # 합계에서 제외된 부재(프리캐스트·재질 미확인 등) 안의 철근은 따로 보여 준다.
    unhosted = sum(b["kg"] or 0 for b in result.get("bars", []) if not b["host"] and b["kg"])
    excluded_rebar = sum(r["rebar"] or 0 for r in rows if not r["included"] and r["rebar"])
    lines = []
    for sk in order:
        for cat in CATEGORIES:
            t = table.get((sk, cat))
            if t:
                for f in ("conc", "form", "rebar_kg", "est_lo", "est_hi"):
                    t[f] = round(t[f], 4)
                lines.append(t)
                totals["conc"] += t["conc"]
                totals["form"] += t["form"]
                totals["rebar_kg"] += t["rebar_kg"]
                totals["est_lo"] += t["est_lo"]
                totals["est_hi"] += t["est_hi"]
                totals["n"] += t["n"]
    totals["rebar_kg"] += unhosted
    by_cat = {}
    for t in lines:
        c = by_cat.setdefault(t["cat"], {"cat": t["cat"], "n": 0, "conc": 0.0, "form": 0.0, "rebar_kg": 0.0,
                                         "est_lo": 0.0, "est_hi": 0.0})
        for f in ("n", "conc", "form", "rebar_kg", "est_lo", "est_hi"):
            c[f] += t[f]
    by_fck = defaultdict(float)
    for r in rows:
        if r["included"]:
            by_fck[r["fck"]] += r["conc"] or 0.0
    excluded = [r for r in rows if not r["included"] and r["conc0"] is not None]
    return {
        "lines": lines,
        "by_cat": [by_cat[c] for c in CATEGORIES if c in by_cat],
        "by_fck": [{"fck": k, "conc": round(v, 4)} for k, v in sorted(by_fck.items(), key=lambda x: (x[0] is None, x[0] or 0))],
        "totals": {k: round(v, 4) if isinstance(v, float) else v for k, v in totals.items()},
        "rebar_unhosted_kg": round(unhosted, 4),
        "rebar_excluded_kg": round(excluded_rebar, 4),
        "rebar_source": "measured" if has_rebar_objects else "none",
        "excluded_count": len(excluded),
        "rows": rows,
    }


# ─────────────────────────────────────────────
# 설계변경 전후 비교
# ─────────────────────────────────────────────
def compare_results(base: dict, new: dict, base_adj=None, new_adj=None) -> dict:
    """GlobalId로 객체를 맞춰 추가·삭제·변경과 물량 증감을 구한다."""
    def index(res):
        out = {}
        for el in res["elements"]:
            out[el["guid"]] = el
        return out

    a, b = index(base), index(new)
    # 층은 GlobalId가 아니라 이름으로 맞춘다(내보낼 때마다 층 ID가 바뀌는 프로그램이 있다)
    storey_a = {s["k"]: s["name"] for s in base["storeys"]}
    storey_b = {s["k"]: s["name"] for s in new["storeys"]}
    ra = {r["k"]: r for r in effective_elements(base, base_adj or [])}
    rb = {r["k"]: r for r in effective_elements(new, new_adj or [])}
    changes = []
    for guid in sorted(set(a) | set(b)):
        ea, eb = a.get(guid), b.get(guid)
        if ea is None:
            status = "added"
        elif eb is None:
            status = "removed"
        else:
            reasons = []
            va, vb = (ea.get("q") or {}).get("vol_net") or 0, (eb.get("q") or {}).get("vol_net") or 0
            if abs(va - vb) > max(1e-4, 0.001 * max(va, vb)):
                reasons.append(f"체적 {va:.3f}→{vb:.3f}㎥")
            if ea.get("bb") and eb.get("bb"):
                oa = np.array(base["meta"]["origin"])
                ob = np.array(new["meta"]["origin"])
                ba = np.array(ea["bb"]) + np.concatenate([oa, oa])
                bb = np.array(eb["bb"]) + np.concatenate([ob, ob])
                if np.max(np.abs(ba - bb)) > 0.002:
                    reasons.append("위치·크기 변경")
            if ea["cls"] != eb["cls"]:
                reasons.append(f"클래스 {ea['cls']}→{eb['cls']}")
            if ea["mat"]["names"] != eb["mat"]["names"]:
                reasons.append("재질 변경")
            if ea["type"] != eb["type"]:
                reasons.append(f"타입 {ea['type']}→{eb['type']}")
            sa_name = storey_a.get(ea["storey"]) if ea["storey"] else None
            sb_name = storey_b.get(eb["storey"]) if eb["storey"] else None
            if sa_name != sb_name:
                reasons.append(f"층 {sa_name or '미지정'}→{sb_name or '미지정'}")
            status = "modified" if reasons else "same"
        if status == "same":
            continue
        e = eb or ea
        qa = ra.get(ea["k"]) if ea else None
        qb = rb.get(eb["k"]) if eb else None

        def val(r, f):
            return (r or {}).get(f) or 0.0 if (r and r.get("included")) else 0.0
        changes.append({
            "guid": guid, "status": status, "k_new": eb["k"] if eb else None, "k_old": ea["k"] if ea else None,
            "cls": e["cls"], "cat": e["cat"], "name": e["name"], "storey_new": eb["storey"] if eb else None,
            "reasons": (reasons if status == "modified" else []),
            "d_conc": round(val(qb, "conc") - val(qa, "conc"), 4),
            "d_form": round(val(qb, "form") - val(qa, "form"), 4),
            "d_rebar": round(((qb or {}).get("rebar") or 0) - ((qa or {}).get("rebar") or 0), 3),
        })
    sa, sb = summarize(base, base_adj), summarize(new, new_adj)
    cats = []
    ca = {c["cat"]: c for c in sa["by_cat"]}
    cb = {c["cat"]: c for c in sb["by_cat"]}
    for cat in CATEGORIES:
        if cat in ca or cat in cb:
            x, y = ca.get(cat, {}), cb.get(cat, {})
            cats.append({"cat": cat,
                         "conc_old": round(x.get("conc", 0), 3), "conc_new": round(y.get("conc", 0), 3),
                         "form_old": round(x.get("form", 0), 3), "form_new": round(y.get("form", 0), 3),
                         "rebar_old": round(x.get("rebar_kg", 0), 2), "rebar_new": round(y.get("rebar_kg", 0), 2)})
    counts = Counter(c["status"] for c in changes)
    return {"changes": changes, "by_cat": cats,
            "totals_old": sa["totals"], "totals_new": sb["totals"],
            "counts": {"added": counts.get("added", 0), "removed": counts.get("removed", 0),
                       "modified": counts.get("modified", 0)},
            "rebar_source_old": sa["rebar_source"], "rebar_source_new": sb["rebar_source"]}


# ─────────────────────────────────────────────
# 실행예산
# ─────────────────────────────────────────────
BUDGET_ITEMS = [
    # key, 품명, 규격, 단위, 수량 산출
    ("concrete_material", "레미콘", "현장타설 콘크리트", "㎥"),
    ("concrete_placing", "콘크리트 타설", "펌프카 타설 포함 여부는 단가 기준", "㎥"),
    ("formwork", "거푸집", "설치·해체", "㎡"),
    ("rebar_material", "철근 재료", "이형철근", "ton"),
    ("rebar_work", "철근 가공·조립", "", "ton"),
]
DEFAULT_LOSS = {"concrete": 0.0, "formwork": 0.0, "rebar": round((REBAR_WASTE_FACTOR - 1) * 100, 2)}


def build_budget(summary: dict, unit_prices: dict, settings: dict | None = None) -> dict:
    """집계 + 단가 → 실행예산. 단가가 없는 항목은 금액을 만들지 않고 '단가 미입력'으로 둔다.

    unit_prices: {key: {"material":, "labor":, "expense":, "source":, "name":, "spec":}}
                 레미콘은 강도별 키 concrete_material@24 처럼 따로 둘 수 있다.
    settings: {"loss": {"concrete": %, "formwork": %, "rebar": %}}
    """
    loss = dict(DEFAULT_LOSS)
    loss.update(((settings or {}).get("loss") or {}))
    tot = summary["totals"]
    rebar_t = (tot.get("rebar_kg") or 0) / 1000.0
    measured = summary["rebar_source"] == "measured" and rebar_t > 0
    lines = []

    def price(key):
        p = unit_prices.get(key) or {}
        vals = [_num(p.get(x)) for x in ("material", "labor", "expense")]
        if all(v is None for v in vals):
            return None, p
        return [v or 0.0 for v in vals], p

    def add(key, name, spec, unit, qty, qty_basis, note=""):
        pr, p = price(key)
        line = {"key": key, "name": p.get("name") or name, "spec": p.get("spec") or spec, "unit": unit,
                "qty": round(qty, 4) if qty is not None else None, "qty_basis": qty_basis, "note": note,
                "source": p.get("source") or ""}
        if pr is None or qty is None:
            line.update({"unit_price": None, "amount": None, "status": "단가 미입력" if pr is None else "수량 없음"})
        else:
            m, l, e = pr
            line.update({"unit_price": {"material": m, "labor": l, "expense": e, "total": m + l + e},
                         "amount": {"material": round(m * qty), "labor": round(l * qty), "expense": round(e * qty),
                                    "total": round((m + l + e) * qty)},
                         "status": "산출"})
        lines.append(line)

    lc = loss.get("concrete") or 0
    # 레미콘: 강도별로 단가가 따로 있으면 강도별 줄
    by_fck = summary.get("by_fck") or []
    fck_specific = [f for f in by_fck if f["fck"] and unit_prices.get(f"concrete_material@{f['fck']}")]
    rest = tot["conc"] - sum(f["conc"] for f in fck_specific)
    for f in fck_specific:
        add(f"concrete_material@{f['fck']}", "레미콘", f"fck {f['fck']}MPa", "㎥", f["conc"] * (1 + lc / 100),
            f"콘크리트 {f['conc']:.3f}㎥ × (1+할증 {lc}%)")
    if rest > 1e-9 or not fck_specific:
        add("concrete_material", "레미콘", "현장타설 콘크리트", "㎥", rest * (1 + lc / 100),
            f"콘크리트 {rest:.3f}㎥ × (1+할증 {lc}%)")
    add("concrete_placing", "콘크리트 타설", "", "㎥", tot["conc"], f"콘크리트 {tot['conc']:.3f}㎥")
    lf = loss.get("formwork") or 0
    add("formwork", "거푸집", "설치·해체", "㎡", tot["form"] * (1 + lf / 100),
        f"거푸집 {tot['form']:.3f}㎡ × (1+할증 {lf}%)")
    lr = loss.get("rebar") or 0
    if measured:
        add("rebar_material", "철근 재료", "이형철근", "ton", rebar_t * (1 + lr / 100),
            f"IFC 철근(실측) {rebar_t:.3f}ton × (1+할증 {lr}%)")
        add("rebar_work", "철근 가공·조립", "", "ton", rebar_t, f"IFC 철근(실측) {rebar_t:.3f}ton")
    else:
        for key, name in (("rebar_material", "철근 재료"), ("rebar_work", "철근 가공·조립")):
            add(key, name, "", "ton", None, "IFC 철근 객체 없음 — 실측 수량 없음",
                note="추정치를 실측처럼 넣지 않음")
    priced = [l for l in lines if l["amount"]]
    total = {k: sum(l["amount"][k] for l in priced) for k in ("material", "labor", "expense", "total")}
    reference = None
    if not measured and tot.get("est_hi"):
        pr, _p = price("rebar_material")
        pw, _p2 = price("rebar_work")
        if pr or pw:
            unit_sum = (sum(pr) if pr else 0) + (sum(pw) if pw else 0)
            reference = {"label": "철근 추정 범위 기준 참고금액 (합계 미포함)",
                         "lo_t": round(tot["est_lo"] / 1000, 3), "hi_t": round(tot["est_hi"] / 1000, 3),
                         "lo": round(unit_sum * tot["est_lo"] / 1000), "hi": round(unit_sum * tot["est_hi"] / 1000)}
    missing = [l["name"] for l in lines if l["status"] != "산출"]
    return {"lines": lines, "total": total, "loss": loss, "missing": missing, "reference": reference,
            "complete": not missing}


# ─────────────────────────────────────────────
# 저장
# ─────────────────────────────────────────────
def write_outputs(out_dir: str, result: dict, props: dict, geometry: bytes, rebar_geometry: bytes = b""):
    os.makedirs(out_dir, exist_ok=True)
    with gzip.open(os.path.join(out_dir, "rebar.bin.gz"), "wb", compresslevel=6) as f:
        f.write(rebar_geometry)
    with gzip.open(os.path.join(out_dir, "result.json.gz"), "wt", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"))
    with gzip.open(os.path.join(out_dir, "props.json.gz"), "wt", encoding="utf-8") as f:
        json.dump(props, f, ensure_ascii=False, separators=(",", ":"))
    with gzip.open(os.path.join(out_dir, "geometry.bin.gz"), "wb", compresslevel=6) as f:
        f.write(geometry)


def read_result(out_dir: str) -> dict:
    with gzip.open(os.path.join(out_dir, "result.json.gz"), "rt", encoding="utf-8") as f:
        return json.load(f)


def read_props(out_dir: str) -> dict:
    with gzip.open(os.path.join(out_dir, "props.json.gz"), "rt", encoding="utf-8") as f:
        return json.load(f)
