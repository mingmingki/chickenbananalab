"""Floor-by-floor colored plans for the upload check: walls by material, from the CAD itself.

Every plan sheet (title-block frame whose title says 평면도) is drawn from its own lines plus
the xref drawings it inserts, and each line is colored by what its layer says it is:
concrete (골조), masonry (조적), ALC, dry walls (건식벽) and openings (창호). Text, hatches,
dimensions, center lines and everything else is left out, which keeps a sheet near 300 KB.

Pure module (no Django): the web job converts the DWGs and runs `main()` in a separate
low-priority process so the drawing walk never holds the web worker's memory.
"""
from __future__ import annotations

import functools
import html
import json
import logging
import math
import os
import re
import sys
import unicodedata
from collections import defaultdict

logger = logging.getLogger(__name__)

FLOOR_VIEWS_VERSION = 1
CATEGORIES = ("frame", "beam", "masonry", "alc", "dry", "opening", "other")
CATEGORY_LABELS = {"frame": "골조(콘크리트)", "beam": "보", "masonry": "조적", "alc": "ALC",
                   "dry": "건식벽", "opening": "창호", "other": "분류 안 된 선"}
# first match wins; anything that matches none is not drawn
_LAYER_RULES = (
    ("skip", re.compile(r"text|bubble|dim|defpoint|(^|[-_ ])cen($|[-_ ])|center|sym|title|form|keyplan|"
                        r"hat|해치|print|점형|_name$|name$|grid|axis|leader", re.I)),
    ("beam", re.compile(r"str_(beam|girder)", re.I)),
    ("frame", re.compile(r"conc|콘크리트|str_(col|wall|conc|fdn|found|slab_edge)|옹벽", re.I)),
    # finishes and ceilings name a material but draw no wall: a board lining (마감 석고보드),
    # a ceiling grid (경량철골천장틀)
    ("skip", re.compile(r"마감|천장|천정|ceil|fin(ish)?($|[-_ ])", re.I)),
    ("masonry", re.compile(r"brick|벽돌|조적|블록|블럭|block|masonry", re.I)),
    ("alc", re.compile(r"alc", re.I)),
    ("dry", re.compile(r"석고|gboard|gyp|건식|경량|drywall|(^|[-_ ])dry($|[-_ ])|stud", re.I)),
    ("opening", re.compile(r"win|door|창호|문틀", re.I)),
)
_PLAN_EXCLUDE = re.compile(r"배근|일람|상세|단면|입면|창호|방화|동선|장애인|배치|구적|위치|결정|단열|방수|결로|코아|코어|"
                           r"확대|면적|성능|마감|안내|계획도|조경")
_SHEET_FILE = re.compile(r"^[A-Z]{1,2}[-_ ]?\d", re.I)
_SHEET_NUMBER = re.compile(r"^\s*[A-Z]{1,3}[-_]\d{2,4}(?:[~\-]\d+)?[\s_.]+(?=\S)", re.I)
_FOUNDATION_PLAN = re.compile(r"기초(바닥|및주심|및지중보)?평면")  # not a "기초바닥 영구배수 평면도", which is of the drains
MAX_SUBPATHS_PER_VIEW = 60000
MAX_OTHER_SUBPATHS = 5000  # unclassified lines shown faintly on structural plans, to trace a missed member
MIN_OTHER_MM = 150.0      # shorter unclassified lines (hatching, symbols) are left out
OTHER_KINDS = ("LINE", "LWPOLYLINE", "POLYLINE")
OTHER_DEPTH = 2           # an xref inside the sheet and a block in it; deeper blocks are symbols
MIN_EXTENT_MM = 30.0
# words of the drawing laid under the coloured members on the layout check, so a person checks the
# layout against the drawing itself (marks, room names, grid bubbles); dimensions are left out
MAX_TEXTS_PER_DRAWING = 30000
MAX_TEXTS_PER_VIEW = 2500
MAX_TEXT_CHARS = 40
MIN_TEXT_MM = 60.0  # smaller words (hatch notes, symbol tags) are left out


def _nfc(text):
    return unicodedata.normalize("NFC", str(text or ""))


def layer_category(layer):
    """Material category of a layer name (xref layers 'XREF|name' use the part after '|')."""
    rule = _layer_rule(layer)
    return None if rule == "skip" else rule


# offices that name their layers by one letter: C concrete, B brick or block (F finish lines, H
# hatching, X the cross of a shaft: no wall); also as a bound xref's layer ("XREF-평면$0$C")
_LETTER_LAYERS = {"C": "frame", "B": "masonry"}


@functools.lru_cache(maxsize=16384)  # asked once per drawn object: a drawing has a few hundred layer names
def _layer_rule(layer):
    base = _nfc(layer).split("|")[-1]
    letter = _LETTER_LAYERS.get(re.split(r"\$\d+\$", base)[-1].strip())
    if letter:
        return letter
    for name, rule in _LAYER_RULES:
        if rule.search(base):
            return name
    return None


# names an office gives the walls and windows of its architectural drawings; read there only: on a
# structural sheet the same letters are a detail's outline or a member's bars
_ARCH_LAYERS = (
    ("frame", re.compile(r"^con([-_ ]|$)", re.I)),       # "CON", "CON-지하주차장"
    ("masonry", re.compile(r"^bw\d{0,2}$", re.I)),        # brick wall
    ("opening", re.compile(r"^(wd|wid|dor)([-_ ]|$)|^w-(fr|gl)$", re.I)),
)


def arch_layer_category(layer):
    """layer_category of an architectural drawing's layer: also by its office's short names."""
    rule = _layer_rule(layer)
    if rule:
        return None if rule == "skip" else rule
    base = re.split(r"\$\d+\$", _nfc(layer).split("|")[-1])[-1].strip()
    return next((name for name, short in _ARCH_LAYERS if short.search(base)), None)


def plan_key(name, row):
    """Stable id of one plan frame of one file: links its picture, its 3D storey and people's fixes."""
    import hashlib
    box = ",".join(str(round(float(v))) for v in row.get("frame_bbox") or [])
    raw = f"{name}|{row.get('drawing_number') or ''}|{box}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def is_plan_title(title):
    text = re.sub(r"\s+", "", _nfc(title))
    return "평면도" in text and not _PLAN_EXCLUDE.search(text)


FACILITY_NAME = re.compile(r"관리사무소|관리동|경로당|커뮤니티|주민공동|주민운동|근린생활|근생|어린이집|보육|도서관|"
                           r"피트니스|휘트니스|독서실|경비실|상가|복리")


_WHOLE_PLAN = re.compile(r"^(?:\d{3,4}동)?(?:(?:및|,|·)?(?:" + FACILITY_NAME.pattern + r")(?:시설)?)+(?:건축)?평면도$")


def _facility_name(raw):
    """'관리사무소 및 경로당 1층 구조평면도' → '관리사무소 및 경로당' (the floor and sheet words left out)."""
    name = re.sub(r"\(.*?\)|(구조)?평면도|구조도|지하\s*\d+\s*층|지상\s*\d+\s*층|\d+\s*층|PIT\s*층|피트\s*층|"
                  r"기초|지붕|옥탑|기준층|[~∼]", " ", raw)
    name = re.sub(r"\s+", " ", name).strip(" ,·-")
    return name or "부대시설"


def floor_of(title):
    """{building, floor, group, order, discipline} from a sheet title such as
    '101동 지하 2층 평면도', '지하2층 지하주차장 평면도' or '66A형 단위세대 평면도 (확장형)'."""
    raw = _SHEET_NUMBER.sub("", _nfc(title))  # "S-102 101동 …" is not of a building 2101동
    text = re.sub(r"\s+", "", raw)
    discipline = "struct" if "구조" in text or "주심도" in text or _FOUNDATION_PLAN.search(text) else "arch"
    building = None
    match = re.search(r"(\d{3,4})동", text)
    if match:
        building = match.group(1) + "동"
    elif "지하주차장" in text or "주차장" in text:
        building = "지하주차장"
    elif "단위세대" in text:
        building = "단위세대"
    elif "부대" in text:
        building = "부대시설"
    elif FACILITY_NAME.search(text):
        building = _facility_name(raw)
    if building == "단위세대":
        unit = re.search(r"(\d{2,3}[A-Z0-9]*?)(형|타입|TYPE)", text, re.I)
        extra = re.search(r"\((기본형|확장형)\)", text)
        label = (unit.group(1) + "형" if unit else "단위세대") + (" " + extra.group(1) if extra else "")
        return {"building": building, "floor": label, "group": "unit", "order": 0, "discipline": discipline}
    # "4~23층" / "4-23층" / "지상4~지상23층": a range whose first number has no 층
    span = re.search(r"(지하|지상)?(\d+)층?[~∼\-](지하|지상)?(\d+)층", text)
    floors = re.findall(r"(지하|지상)?(\d+)층", text)
    if span and (span.group(1) or "") != "지하" and (span.group(3) or "") != "지하":
        floors = [(span.group(1) or "", span.group(2)), (span.group(3) or "", span.group(4))]
    if "기초" in text:
        out = {"building": building or "기타", "floor": "기초", "group": "basement", "order": -99, "discipline": discipline}
        if floors and floors[0][0] == "지하":  # "지하2층 기초구조평면도": the mat lies at that storey
            out["storey"] = f"B{int(floors[0][1])}"
        return out
    if "옥탑" in text:
        # a penthouse sheet: "옥탑1층" is the penthouse, never the first floor
        return dict(_roof_floor(text), building=building or "기타", discipline=discipline)
    if building and building.endswith("동") and re.search(r"(지하)?주차장지붕", text) and not re.search(r"\d+층", text):
        # a tower's "parking deck roof" plan is its ground-floor slab: the tower's 1st floor
        return {"building": building, "floor": "1층", "group": "ground", "order": 1, "discipline": discipline}
    if floors:
        under, first = floors[0][0] == "지하", int(floors[0][1])
        if under:
            return {"building": building or "기타", "floor": f"지하{first}층", "group": "basement",
                    "order": -first, "discipline": discipline}
        if len(floors) > 1 and floors[-1][0] != "지하":
            label = f"{first}~{int(floors[-1][1])}층"
        else:
            label = f"{first}층"
        return {"building": building or "기타", "floor": label, "group": "ground", "order": first,
                "discipline": discipline}
    if "지붕" in text:
        return dict(_roof_floor(text), building=building or "기타", discipline=discipline)
    if "기준층" in text:
        return {"building": building or "기타", "floor": "기준층", "group": "ground", "order": 50,
                "discipline": discipline}
    if _WHOLE_PLAN.match(text):  # "301동 근린생활시설 평면도": the only floor of a one-storey building
        return {"building": building, "floor": "1층", "group": "ground", "order": 1, "discipline": discipline, "whole": True}
    return {"building": building or "기타", "floor": raw.replace("평면도", "").strip() or "평면",
            "group": "other", "order": 950, "discipline": discipline}


ROOF_FLOORS = {"R": ("지붕·옥탑", 900), "PH": ("옥탑층", 901), "PHR": ("옥탑지붕", 902)}


def _roof_floor(text):
    """The roof (R), the penthouse (PH) or the penthouse roof (PHR) of a roof-group title; a sheet
    naming more than one of them ("지붕, 옥탑, 옥탑지붕") is one sheet at the lowest it names."""
    rest = text.replace("옥탑지붕", "")
    parts = [key for key, named in (("R", "지붕" in rest), ("PH", "옥탑" in rest), ("PHR", "옥탑지붕" in text)) if named]
    key = parts[0] if parts else "R"
    floor, order = ROOF_FLOORS[key]
    return {"floor": floor, "group": "roof", "order": order}


def is_plan_file(name):
    """A sheet-set file worth converting for plans (by its name, before it is read)."""
    text = re.sub(r"\s+", "", _nfc(os.path.basename(name)))
    return bool(_SHEET_FILE.match(text)) and "평면도" in text and not _PLAN_EXCLUDE.search(text)


# what a file name says when its drawings hold no plans of their own, or none that can be measured
_NO_PLAN_FILE = re.compile(r"표지|목록|목차|개요|일반사항|조감|투시|사진|위치|지적|법규|교통|내역|계산서|계획서|시방|단위세대|"
                           r"입면|창호|전개|부분도|잡상세|INDEX|LIST|COVER", re.I)
_XREF_NAME = re.compile(r"^(xr(ef)?|x)[-_ ]", re.I)
MAX_UNSURE_FILES = 12


def may_hold_plans(name):
    """A drawing set named only by what it is of ("301동 근생 구조도", "근린생활시설"): the plans of a
    small building, its sections and schedules often share one file, and only the sheet titles
    inside tell. Such a file is opened and asked (``holds_plans``)."""
    base = _nfc(os.path.basename(name))
    text = re.sub(r"\s+", "", base)
    if is_plan_file(name) or _XREF_NAME.match(base) or is_form_key(_key(base)):
        return False
    return not _NO_PLAN_FILE.search(text) and not _PLAN_EXCLUDE.search(text)


def plan_files(names):
    """(files that are plans by their names, files to open and ask) of one upload. A structural set
    is always asked, beside the site's framing plans only one named after a building. Architectural
    sets are asked only when no architectural plan is there by its name (a site's facility sheets
    repeat rooms its floor plans already draw) or for a small building whose structural set is there
    too (its sections and windows are nowhere else), and files without a sheet number only when
    nothing else is a plan (they are usually xrefs)."""
    from .quantity_facilities import facility_of
    names = list(names)
    named = [n for n in names if is_plan_file(n)]
    unsure = [n for n in names if may_hold_plans(n)]
    if any(_is_structural_file(n) for n in named):
        # beside a site's framing plans only the sets of its other buildings: a "지하주차장 주심도" labels
        # the columns of floors they draw already, a gate or a fence ("문주 구조도") is no building
        unsure = [n for n in unsure if not _is_structural_file(n) or "주심도" not in _nfc(n)
                  and (facility_of(n) or re.search(r"\d{3,4}\s*동", _nfc(os.path.basename(n))))]
    asked = [n for n in unsure if _is_structural_file(n) and _SHEET_FILE.match(_nfc(os.path.basename(n)))]
    if not any(not _is_structural_file(n) for n in named):
        asked += [n for n in unsure if n not in asked and _SHEET_FILE.match(_nfc(os.path.basename(n)))]
    else:
        framed = {found[0] for found in map(facility_of, asked) if found}
        asked += [n for n in unsure if n not in asked and _SHEET_FILE.match(_nfc(os.path.basename(n))) and (facility_of(n) or ("",))[0] in framed]
    if not named and not any(_is_structural_file(n) for n in asked):
        asked += [n for n in unsure if n not in asked]
    order = {name: i for i, name in enumerate(names)}
    # structural sets first: the takeoff needs them
    asked.sort(key=lambda n: (0 if _is_structural_file(n) else 1, order[n]))
    return named, asked[:MAX_UNSURE_FILES]


_DXF_TEXT = re.compile(r"\n[ \t]*1[ \t]*\r?\n([^\r\n]{2,120})")
_LEVEL_TITLE = re.compile(r"(단면도|입면도)\s*[\d\-()A-Z']*\s*$")


def sheet_kinds(dxf_text):
    """{"plan", "level", "openings", "finish"} a drawing holds, by the titles written in it: floor
    plans, sections or elevations of the building (not of a detail), the window and door schedule
    and the finish schedule."""
    found = set()
    for match in _DXF_TEXT.finditer(dxf_text):
        text = _nfc(match.group(1)).strip()
        if len(text) > 60 or not ("도" in text or "표" in text):
            continue
        compact = re.sub(r"\s+", "", text)
        if "창호일람" in compact or "창호표" in compact:
            found.add("openings")
        elif "마감표" in compact and not CAPTION_REFERENCE.search(text):
            found.add("finish")
        if is_plan_title(text) and not CAPTION_REFERENCE.search(text):
            found.add("plan")
        elif _LEVEL_TITLE.search(text) and not LEVEL_FILE_EXCLUDE.search(text) and "부분" not in text:
            found.add("level")
        if len(found) == 4:
            break
    return found


def is_reference_file(name):
    """Files that are probably xrefs or title-block forms (not numbered sheet sets)."""
    base = _nfc(os.path.basename(name))
    return not _SHEET_FILE.match(base) or bool(re.match(r"^xr[-_ ]", base, re.I))


def referenced_files(dxf_text):
    """Base names (no extension) of the .dwg files a DXF text references as xrefs."""
    names = set()
    for path in re.findall(r"\n\s*1\r?\n([^\r\n]{1,260}\.dwg)\r?\n", dxf_text, re.I):
        names.add(_key(re.split(r"[\\/]", path)[-1]))
    return names


def _key(name):
    base = _nfc(name).rsplit("/", 1)[-1]
    base = re.sub(r"\.(dwg|dxf)$", "", base, flags=re.I)
    return base.casefold().strip()


reference_key = _key
_FORM_KEY = re.compile(r"form|시트|sheet|도곽|양식|title|border", re.I)


def is_form_key(key):
    """A title-block xref (its name says form, sheet, 시트, 도곽...): used to find sheets, never members."""
    return bool(_FORM_KEY.search(key or ""))


_KEY_MAP = re.compile(r"key\s*[-_ ]?\s*(map|plan)|키\s*[-_ ]?\s*(플랜|맵)", re.I)


def is_key_map(name):
    """A key map (the small site plan in a sheet's corner: "XR-KEY MAP", "XR-keyplan"): its building
    outlines are drawn on layer 0 in pairs and would be read as walls, so it is never walked."""
    return bool(_KEY_MAP.search(_nfc(name).split("$0$")[-1]))


# ── drawing walk ──────────────────────────────

def _quick_corners(entity, kind):
    """A few points spanning a plain entity, in its own coordinates (no curve flattening)."""
    try:
        if kind == "LINE":
            a, b = entity.dxf.start, entity.dxf.end
            return [(a.x, a.y), (b.x, b.y)]
        if kind == "LWPOLYLINE":
            points = entity.get_points("xy")
            if not points:
                return None
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            return [(min(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys)), (max(xs), min(ys))]
        if kind in ("ARC", "CIRCLE"):
            c, r = entity.dxf.center, entity.dxf.radius
            return [(c.x - r, c.y - r), (c.x + r, c.y + r), (c.x - r, c.y + r), (c.x + r, c.y - r)]
    except Exception:
        return None
    return None


def _outside_limit(corners, matrix, limit):
    xs, ys = [], []
    for x, y in corners:
        p = matrix.transform((x, y, 0))
        xs.append(p.x)
        ys.append(p.y)
    return max(xs) < limit[0] or min(xs) > limit[2] or max(ys) < limit[1] or min(ys) > limit[3]


def _walk(doc, entities, matrix, inherit, xrefs, out, depth=0, classify=None, describe=None, kinds=None, limit=None):
    """Member paths in drawing coordinates. ``limit`` (a drawing-coordinate box, e.g. the plan
    frames or an xref's clip window) skips plain entities that cannot reach it before any curve is
    flattened, which is most of a site-wide xref inserted once per sheet."""
    from ezdxf import path as ezpath
    from ezdxf.math import Matrix44
    from .quantity_geometry import multiline_lines
    for entity in entities:
        kind = entity.dxftype()
        layer = entity.dxf.get("layer", "0")
        if layer == "0" and inherit:
            layer = inherit
        if kind == "INSERT":
            block = doc.blocks.get(entity.dxf.name)
            if block is None or depth > 8 or is_key_map(entity.dxf.name):
                continue
            try:
                placed = Matrix44.chain(entity.matrix44(), matrix)
            except Exception:
                continue
            clip = _clip_polygon(entity, matrix)
            target_out = [] if clip else out
            inner = limit
            if clip and not clip[1]:
                xs, ys = [p[0] for p in clip[0]], [p[1] for p in clip[0]]
                box = (min(xs), min(ys), max(xs), max(ys))
                inner = box if limit is None else (max(box[0], limit[0]), max(box[1], limit[1]),
                                                   min(box[2], limit[2]), min(box[3], limit[3]))
            if block.block_record.is_xref:
                path = block.block.dxf.get("xref_path", "") or entity.dxf.name
                target = xrefs.get(_key(re.split(r"[\\/]", path)[-1])) or xrefs.get(_key(entity.dxf.name))
                if target is not None and not is_form_key(_key(path)):
                    _walk(target, target.modelspace(), placed, None, xrefs, target_out, depth + 1, classify, describe, kinds, inner)
            else:
                _walk(doc, block, placed, layer, xrefs, target_out, depth + 1, classify, describe, kinds, inner)
            if clip:
                polygon, inverted = clip
                out.extend(item for item in target_out if _kept_by_clip(item, polygon, inverted))
            continue
        if kind == "MLINE":  # a beam or a wall drawn as one object: its edges are plain lines
            _walk(doc, multiline_lines(entity), matrix, inherit, xrefs, out, depth, classify, describe, kinds, limit)
            continue
        if kind not in (kinds or ("LINE", "LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE")):
            continue
        category = describe(entity, doc, layer) if describe else (classify or layer_category)(layer)
        if category is None:
            continue
        if isinstance(category, tuple) and category[0] == "other" and (kind not in OTHER_KINDS or depth > OTHER_DEPTH):
            continue  # unclassified lines: straight ones near the drawing's top only (curves and symbol blocks cost the most)
        if limit is not None:
            corners = _quick_corners(entity, kind)
            if corners and _outside_limit(corners, matrix, limit):
                continue
        try:
            path = ezpath.make_path(entity).transform(matrix)
            points = [(p.x, p.y) for p in path.flattening(40)]
        except Exception:
            continue
        if len(points) < 2:
            continue
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        if max(xs) - min(xs) < MIN_EXTENT_MM and max(ys) - min(ys) < MIN_EXTENT_MM:
            continue
        out.append((category, min(xs), min(ys), max(xs), max(ys), points))


def _text_item(entity, matrix, out, limit):
    """(text, x, y, height, angle°, anchor, shift) of one TEXT/MTEXT/ATTRIB in drawing coordinates;
    shift moves the baseline down by that share of the height (text drawn from its top or middle)."""
    import math
    from ezdxf.math import Vec3
    kind = entity.dxftype()
    try:
        raw = entity.plain_text() if kind == "MTEXT" else entity.dxf.get("text", "")
    except Exception:
        return
    text = " ".join(str(raw or "").split())[:MAX_TEXT_CHARS]
    if not text:
        return
    try:
        if kind == "MTEXT":
            height = float(entity.dxf.get("char_height", 0) or 0)
            rotation = float(entity.get_rotation() or 0)
            corner = int(entity.dxf.get("attachment_point", 1) or 1)
            anchor = ("start", "middle", "end")[(corner - 1) % 3]
            shift = (1.0, 0.5, 0.0)[min(2, (corner - 1) // 3)]
            where = entity.dxf.insert
        else:
            height = float(entity.dxf.get("height", 0) or 0)
            rotation = float(entity.dxf.get("rotation", 0) or 0)
            halign, valign = int(entity.dxf.get("halign", 0) or 0), int(entity.dxf.get("valign", 0) or 0)
            anchor = {1: "middle", 2: "end", 4: "middle"}.get(halign, "start")
            shift = {2: 0.5, 3: 1.0}.get(valign, 0.5 if halign == 4 else 0.0)
            where = entity.dxf.align_point if (halign or valign) and entity.dxf.hasattr("align_point") else entity.dxf.insert
        point = matrix.transform(Vec3(where))
        size = height * matrix.transform_direction(Vec3(0, 1, 0)).magnitude
        turn = math.radians(rotation)
        way = matrix.transform_direction(Vec3(math.cos(turn), math.sin(turn), 0))
    except Exception:
        return
    if size < MIN_TEXT_MM:
        return
    if limit is not None and not (limit[0] <= point.x <= limit[2] and limit[1] <= point.y <= limit[3]):
        return
    out.append((text, float(point.x), float(point.y), size, math.degrees(math.atan2(way.y, way.x)), anchor, shift))


def _walk_texts(doc, entities, matrix, xrefs, out, depth=0, limit=None):
    """The words written on a drawing (in blocks, attributes and xrefs too), in drawing coordinates."""
    from ezdxf.math import Matrix44
    for entity in entities:
        if len(out) >= MAX_TEXTS_PER_DRAWING:
            return
        kind = entity.dxftype()
        if kind in ("TEXT", "MTEXT"):
            _text_item(entity, matrix, out, limit)
            continue
        if kind != "INSERT" or depth > 6 or is_key_map(entity.dxf.name):
            continue
        block = doc.blocks.get(entity.dxf.name)
        if block is None:
            continue
        try:
            placed = Matrix44.chain(entity.matrix44(), matrix)
        except Exception:
            continue
        clip = _clip_polygon(entity, matrix)
        found = [] if clip else out
        for attrib in entity.attribs:  # attributes sit in the insert's own space already
            _text_item(attrib, matrix, found, limit)
        if block.block_record.is_xref:
            path = block.block.dxf.get("xref_path", "") or entity.dxf.name
            target = xrefs.get(_key(re.split(r"[\\/]", path)[-1])) or xrefs.get(_key(entity.dxf.name))
            if target is not None and not is_form_key(_key(path)):
                _walk_texts(target, target.modelspace(), placed, xrefs, found, depth + 1, limit)
        else:
            _walk_texts(doc, block, placed, xrefs, found, depth + 1, limit)
        if clip:
            polygon, inverted = clip
            out.extend(item for item in found if _inside(polygon, item[1], item[2]) != inverted)


def _text_svg(texts, box):
    """The words inside one frame as SVG text (1 unit = 10 mm, y down), biggest first when capped."""
    x0, y0, x1, y1 = box
    inside = [t for t in texts if x0 <= t[1] <= x1 and y0 <= t[2] <= y1]
    if len(inside) > MAX_TEXTS_PER_VIEW:
        inside = sorted(inside, key=lambda t: -t[3])[:MAX_TEXTS_PER_VIEW]
    parts = []
    for text, x, y, size, angle, anchor, shift in inside:
        sx, sy, fs = (x - x0) / 10.0, (y1 - y) / 10.0, size / 10.0
        if shift:
            # a text placed by its top or middle: move the baseline down along the text's own up
            # direction (world up (-sin, cos) is (-sin, -cos) in the picture, whose y runs down)
            turn = math.radians(angle)
            sx, sy = sx + math.sin(turn) * fs * shift, sy + math.cos(turn) * fs * shift
        rotate = f' transform="rotate({-angle:.0f} {sx:.0f} {sy:.0f})"' if abs(angle) > 0.5 else ""
        lead = f' text-anchor="{anchor}"' if anchor != "start" else ""
        parts.append(f'<text x="{sx:.0f}" y="{sy:.0f}" font-size="{fs:.0f}"{lead}{rotate}>{html.escape(text, quote=False)}</text>')
    return f'<g class="fv-text">{"".join(parts)}</g>' if parts else ""


def _frames_limit(rows):
    """The box around a drawing's plan frames (None when a frame is the whole drawing)."""
    boxes = [row["frame_bbox"] for row in rows if row.get("frame_bbox")]
    if not boxes or any(b[2] - b[0] > 1e11 for b in boxes):
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def _clip_polygon(insert, matrix):
    """The XCLIP boundary of an INSERT as a polygon in drawing coordinates, or None.

    Sheets often insert one big xref several times and clip each copy to a small window;
    without this the whole xref would spill into the neighbouring sheets.
    """
    try:
        from ezdxf import xclip
        clip = xclip.XClip(insert)
        if not clip.has_clipping_path or not clip.is_clipping_enabled:
            return None
        path = clip.get_wcs_clipping_path()
        points = [matrix.transform((v.x, v.y, 0)) for v in path.vertices]
        if len(points) == 2:  # a rectangle given by two corners
            (ax, ay), (bx, by) = (points[0].x, points[0].y), (points[1].x, points[1].y)
            polygon = [(ax, ay), (bx, ay), (bx, by), (ax, by)]
        else:
            polygon = [(p.x, p.y) for p in points]
        inverted = bool(getattr(clip, "is_inverted_clip", False))
        return (polygon, inverted) if len(polygon) >= 3 else None
    except Exception:
        return None


def _inside(polygon, x, y):
    hit = False
    j = len(polygon) - 1
    for i, (xi, yi) in enumerate(polygon):
        xj, yj = polygon[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            hit = not hit
        j = i
    return hit


def _kept_by_clip(item, polygon, inverted):
    _category, ax, ay, bx, by, points = item
    inside = _inside(polygon, (ax + bx) / 2, (ay + by) / 2) or any(_inside(polygon, x, y) for x, y in points[:: max(1, len(points) // 8)])
    return inside != inverted


# ── lines left out of a structural plan ───────────
# Lines people erased are left out of both the picture's members and the 3D/takeoff model; the
# picture still shows them, dashed red, so a person can bring one back. Stray lines the reading
# finds (a lone line far from the plan, a line past its frame with no face beside it) are only
# suggested: drawn over in orange as "suspect" and left in the quantities until a person erases
# them, since a lone line can still close a slab outline (left out automatically they changed some
# projects' concrete by 2 to 30 %).
STRAY_GAP_M = 3.0         # member lines closer than this belong to one group
STRAY_OUTSIDE = 0.5       # a line more than half outside its frame is no member of the plan in it
MATCH_TOL_M = 0.03        # a person's erased line is found again within this (pictures round to 1 cm)


class _Segments:
    """Segments in frame-local metres, found again in either direction within MATCH_TOL_M."""

    CELL = 0.2

    def __init__(self, segments=()):
        self.cells = defaultdict(list)
        self.count = 0
        for seg in segments:
            self.add(seg)

    def add(self, seg):
        x0, y0, x1, y1 = (float(v) for v in seg[:4])
        self.cells[(round((x0 + x1) / 2 / self.CELL), round((y0 + y1) / 2 / self.CELL))].append((x0, y0, x1, y1))
        self.count += 1

    def has(self, x0, y0, x1, y1):
        if not self.count:
            return False
        cx, cy = round((x0 + x1) / 2 / self.CELL), round((y0 + y1) / 2 / self.CELL)
        tol = MATCH_TOL_M
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for a0, b0, a1, b1 in self.cells.get((cx + dx, cy + dy), ()):
                    if (abs(a0 - x0) <= tol and abs(b0 - y0) <= tol and abs(a1 - x1) <= tol and abs(b1 - y1) <= tol) or \
                            (abs(a0 - x1) <= tol and abs(b0 - y1) <= tol and abs(a1 - x0) <= tol and abs(b1 - y0) <= tol):
                        return True
        return False


class LeftOut:
    """The member lines left out of one structural frame: why(segment) → "person", "table",
    "detail", "neighbour" or None."""

    def __init__(self, stray=(), erase=(), keep=(), table=(), detail=(), neighbour=()):
        self.stray, self.erase, self.keep = _Segments(stray), _Segments(erase), _Segments(keep)
        self.drawn = {"table": _Segments(table), "detail": _Segments(detail), "neighbour": _Segments(neighbour)}

    @classmethod
    def find(cls, paths, box, lines=None, frame_drawn=True, detail=(), neighbour=()):
        """``detail``, ``neighbour``: segments of a part section in the frame and of the building next
        door (quantity_plan_parts), frame-local like the rest."""
        lines = lines if isinstance(lines, dict) else {}
        return cls(_stray_segments(paths, box, outside=frame_drawn), _clean_segments(lines.get("erase")),
                   _clean_segments(lines.get("keep")), _table_segments(paths, box), detail, neighbour)

    def why(self, x0, y0, x1, y1):
        """Why a segment is left out ("person", "table": the rows of a table drawn on a member layer,
        "detail": a part section beside the plan, "neighbour": the building next door), or None:
        suspects stay in."""
        if self.keep.has(x0, y0, x1, y1):
            return None
        if self.erase.has(x0, y0, x1, y1):
            return "person"
        for why, segments in self.drawn.items():
            if segments.has(x0, y0, x1, y1):
                return why
        return None

    def suspect(self, x0, y0, x1, y1):
        """A stray line the reading found, not yet erased or kept by a person."""
        return self.stray.has(x0, y0, x1, y1) and not self.keep.has(x0, y0, x1, y1) and not self.erase.has(x0, y0, x1, y1)


def _clean_segments(items, limit=20000):
    out = []
    for item in (items or [])[:limit]:
        try:
            seg = [float(v) for v in item[:4]]
        except (TypeError, ValueError):
            continue
        if len(seg) == 4 and all(math.isfinite(v) and abs(v) < 1e6 for v in seg):
            out.append(seg)
    return out


def _inside_share(seg, width, height):
    """Share of a segment's length inside the frame [0, width] x [0, height] (Liang-Barsky)."""
    x0, y0, x1, y1 = seg
    dx, dy = x1 - x0, y1 - y0
    lo, hi = 0.0, 1.0
    for p, q in ((-dx, x0), (dx, width - x0), (-dy, y0), (dy, height - y0)):
        if p == 0:
            if q < 0:
                return 0.0
            continue
        t = q / p
        if p < 0:
            lo = max(lo, t)
        else:
            hi = min(hi, t)
        if lo > hi:
            return 0.0
    return hi - lo


def _has_pair(segs):
    """Two parallel lines 5 cm to 1.3 m apart running side by side (the faces of a wall or a beam)."""
    if len(segs) > 200:
        return True
    for i, a in enumerate(segs):
        ax, ay = a[2] - a[0], a[3] - a[1]
        la = math.hypot(ax, ay)
        if la < 0.05:
            continue
        ux, uy = ax / la, ay / la
        for b in segs[i + 1:]:
            bx, by = b[2] - b[0], b[3] - b[1]
            lb = math.hypot(bx, by)
            if lb < 0.05 or abs(ux * by / lb - uy * bx / lb) > 0.03:
                continue
            gap = abs((b[0] - a[0]) * uy - (b[1] - a[1]) * ux)
            if not 0.05 <= gap <= 1.3:
                continue
            t0, t1 = (b[0] - a[0]) * ux + (b[1] - a[1]) * uy, (b[2] - a[0]) * ux + (b[3] - a[1]) * uy
            if max(t0, t1) > 0 and min(t0, t1) < la:
                return True
    return False


def _faced(seg, others):
    """Another line runs beside ``seg``, parallel, 5 cm to 1.3 m away (it is one face of a member)."""
    ax, ay = seg[2] - seg[0], seg[3] - seg[1]
    la = math.hypot(ax, ay)
    if la < 0.05:
        return False
    ux, uy = ax / la, ay / la
    for b in others:
        if b is seg:
            continue
        bx, by = b[2] - b[0], b[3] - b[1]
        lb = math.hypot(bx, by)
        if lb < 0.05 or abs(ux * by / lb - uy * bx / lb) > 0.03:
            continue
        gap = abs((b[0] - seg[0]) * uy - (b[1] - seg[1]) * ux)
        if not 0.05 <= gap <= 1.3:
            continue
        t0, t1 = (b[0] - seg[0]) * ux + (b[1] - seg[1]) * uy, (b[2] - seg[0]) * ux + (b[3] - seg[1]) * uy
        if max(t0, t1) > 0 and min(t0, t1) < la:
            return True
    return False


def _stray_segments(paths, box, outside=True):
    """Member segments (frame-local metres) that are no part of the plan in one frame: mostly
    outside the frame with no parallel face beside it (a frame read smaller than its plan leaves
    real walls running past it, and those have two faces), or a group with no two parallel faces
    (no wall or beam in it) at least STRAY_GAP_M away from every other member line. Kept on purpose: groups with faces (a short
    wall apart, a column drawn as four lines), closed outlines (columns of a parking deck stand
    apart by design), stairs and the floor above. People erase the rest themselves.
    ``outside``: False when the frame is only the drawn extent (a drawing without a frame), whose
    edge walls may run past it."""
    x0, y0, x1, y1 = box
    width, height = (x1 - x0) / 1000.0, (y1 - y0) / 1000.0
    segs, stray, off_sheet = [], [], []
    for category, ax, ay, bx, by, points in paths:
        if bx < x0 or ax > x1 or by < y0 or ay > y1:
            continue
        local = [((px - x0) / 1000.0, (py - y0) / 1000.0) for px, py in points]
        closed = len(local) >= 4 and abs(local[0][0] - local[-1][0]) < 0.005 and abs(local[0][1] - local[-1][1]) < 0.005
        fixed = closed or category in ("stair", "above")
        for (px, py), (qx, qy) in zip(local, local[1:]):
            if abs(px - qx) + abs(py - qy) < 0.005:
                continue
            seg = (px, py, qx, qy)
            if outside and not fixed and _inside_share(seg, width, height) < STRAY_OUTSIDE:
                off_sheet.append(seg)
            else:
                segs.append((seg, fixed))
    if off_sheet:
        # lines past the frame are stray only without a face beside them
        cell, near = 2.0, defaultdict(list)
        for item in [s_[0] for s_ in segs] + off_sheet:
            for cx in range(math.floor(min(item[0], item[2]) / cell), math.floor(max(item[0], item[2]) / cell) + 1):
                for cy in range(math.floor(min(item[1], item[3]) / cell), math.floor(max(item[1], item[3]) / cell) + 1):
                    near[(cx, cy)].append(item)
        for seg in off_sheet:
            around, seen = [], set()
            for cx in range(math.floor((min(seg[0], seg[2]) - 1.3) / cell), math.floor((max(seg[0], seg[2]) + 1.3) / cell) + 1):
                for cy in range(math.floor((min(seg[1], seg[3]) - 1.3) / cell), math.floor((max(seg[1], seg[3]) + 1.3) / cell) + 1):
                    for other in near.get((cx, cy), ()):
                        if id(other) not in seen:
                            seen.add(id(other))
                            around.append(other)
            if _faced(seg, around):
                segs.append((seg, False))
            else:
                stray.append(seg)
    if not segs:
        return stray
    parent = list(range(len(segs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    owner, half = {}, STRAY_GAP_M / 2
    for i, ((px, py, qx, qy), _fixed) in enumerate(segs):
        for cx in range(math.floor((min(px, qx) - half) / STRAY_GAP_M), math.floor((max(px, qx) + half) / STRAY_GAP_M) + 1):
            for cy in range(math.floor((min(py, qy) - half) / STRAY_GAP_M), math.floor((max(py, qy) + half) / STRAY_GAP_M) + 1):
                first = owner.setdefault((cx, cy), i)
                if first != i:
                    parent[find(i)] = find(first)
    groups = defaultdict(list)
    for i in range(len(segs)):
        groups[find(i)].append(i)
    length = lambda seg: math.hypot(seg[2] - seg[0], seg[3] - seg[1])
    weight = {root: sum(length(segs[i][0]) for i in members) for root, members in groups.items()}
    main = max(weight, key=weight.get)
    for root, members in groups.items():
        if root == main or any(segs[i][1] for i in members):
            continue
        lines = [segs[i][0] for i in members]
        if not _has_pair(lines):
            stray.extend(lines)
    return stray


TABLE_ROWS = 6          # this many parallel lines of one length, evenly spaced, are a table's rows
TABLE_SPACING_M = 1.5   # rows at most this far apart
TABLE_EVEN = 0.05       # spacing alike within 5 %
TABLE_ALIGN_M = 0.05    # rows starting and ending together within this


def _table_segments(paths, box):
    """Member-layer segments (frame-local metres) drawing a table, not a member: TABLE_ROWS or more
    parallel lines of one length starting and ending together, evenly spaced (a notes or revision
    table drawn on a wall layer beside the title block), with the lines closing its ends. Walls
    never run so: their faces pair at the wall's thickness, then a room apart."""
    x0, y0, _x1, _y1 = box
    lines = []
    for category, ax, ay, bx, by, points in paths:
        if category in ("stair", "above") or bx < box[0] or ax > box[2] or by < box[1] or ay > box[3]:
            continue
        local = [((px - x0) / 1000.0, (py - y0) / 1000.0) for px, py in points]
        lines.extend((p[0], p[1], q[0], q[1]) for p, q in zip(local, local[1:]))
    found = []
    for across in (False, True):  # horizontal rows, then vertical
        rows = defaultdict(list)
        for seg in lines:
            a, b = (seg[1], seg[3]) if across else (seg[0], seg[2])
            c, d = (seg[0], seg[2]) if across else (seg[1], seg[3])
            if abs(c - d) > 0.005 or abs(a - b) < 0.3:
                continue  # not straight along this way, or too short to be a row
            lo, hi = min(a, b), max(a, b)
            rows[(round(lo / TABLE_ALIGN_M), round(hi / TABLE_ALIGN_M))].append((c, seg, lo, hi))
        for items in rows.values():
            items.sort(key=lambda item: item[0])
            run = [items[0]] if items else []
            for item in items[1:] + [None]:
                gaps = [run[i + 1][0] - run[i][0] for i in range(len(run) - 1)]
                step = item[0] - run[-1][0] if item else None
                if item and 0.01 < step <= TABLE_SPACING_M and (not gaps or abs(step - gaps[0]) <= TABLE_EVEN * gaps[0]):
                    run.append(item)
                    continue
                if len(run) >= TABLE_ROWS:
                    found.extend(r[1] for r in run)
                    lo, hi, first, last = run[0][2], run[0][3], run[0][0], run[-1][0]
                    for seg in lines:  # the lines closing the table's ends: across the rows, at their ends
                        a, b = (seg[1], seg[3]) if across else (seg[0], seg[2])
                        c, d = (seg[0], seg[2]) if across else (seg[1], seg[3])
                        if abs(a - b) <= 0.005 and (abs(a - lo) <= TABLE_ALIGN_M or abs(a - hi) <= TABLE_ALIGN_M) \
                                and min(c, d) >= first - TABLE_SPACING_M and max(c, d) <= last + TABLE_SPACING_M:
                            found.append(seg)
                run = [item] if item else []
    return found


def _runs(local, left_out):
    """A polyline split where its segments are left out: [(points, why)] with why None for kept runs."""
    if not left_out or len(local) < 2:
        return [(local, None)]
    runs, run, current = [], [local[0]], None
    for a, b in zip(local, local[1:]):
        why = left_out.why(a[0], a[1], b[0], b[1])
        if why != current:
            if len(run) >= 2:
                runs.append((run, current))
            run, current = [a], why
        run.append(b)
    if len(run) >= 2:
        runs.append((run, current))
    return runs


def _ask_paths(paths, box, layers):
    """SVG paths (class fv-ask, hidden until the review page shows them) of the lines of the layers
    asked about, in the picture's units (10 mm, y down)."""
    x0, y0, x1, y1 = box
    by_layer = defaultdict(list)
    for category, ax, ay, bx, by, points in paths:
        if not (isinstance(category, tuple) and category[0] == "other" and category[1] in layers):
            continue
        if bx < x0 or ax > x1 or by < y0 or ay > y1 or len(by_layer[category[1]]) >= 4000:
            continue
        by_layer[category[1]].append("M" + " L".join(f"{round((px - x0) / 10.0)} {round((y1 - py) / 10.0)}" for px, py in points))
    return "".join(f'<path class="fv-ask" data-layer="{html.escape(layer, quote=True)}" d="{" ".join(parts)}"/>'
                   for layer, parts in by_layer.items())


def _svg(paths, box, other=True, left_out=None, texts=None):
    """Plan picture of one frame (1 unit = 10 mm, y down). A path category may be (category, layer):
    the path then carries the layer, so a person picking a line in the editor learns its layer.
    ``texts`` (from _walk_texts): the drawing's words, laid first so the members draw over them."""
    x0, y0, x1, y1 = box
    width, height = (x1 - x0) / 10.0, (y1 - y0) / 10.0
    groups, counts, total, others = defaultdict(list), defaultdict(int), 0, 0
    ordered = sorted(paths, key=lambda p: (p[0][0] if isinstance(p[0], tuple) else p[0]) == "other")
    for category, ax, ay, bx, by, points in ordered:
        if bx < x0 or ax > x1 or by < y0 or ay > y1:
            continue
        if total >= MAX_SUBPATHS_PER_VIEW:
            break
        kind = category[0] if isinstance(category, tuple) else category
        if kind == "other":
            if not other or others >= MAX_OTHER_SUBPATHS or max(bx - ax, by - ay) < MIN_OTHER_MM:
                continue
            others += 1
        local = [((px - x0) / 1000.0, (py - y0) / 1000.0) for px, py in points] if left_out else None
        pieces = _runs(local, left_out) if local else [(None, None)]
        drawn = False
        for piece, why in pieces:
            coords, last = [], None
            for lx, ly in (piece if piece is not None else ()):
                pair = (round(lx * 100), round(height - ly * 100))
                if pair != last:
                    coords.append(f"{pair[0]} {pair[1]}")
                    last = pair
            if piece is None:
                for px, py in points:
                    pair = (round((px - x0) / 10.0), round((y1 - py) / 10.0))
                    if pair != last:
                        coords.append(f"{pair[0]} {pair[1]}")
                        last = pair
            if len(coords) < 2:
                continue
            target = ("removed", why) if why else category
            groups[target].append("M" + "L".join(coords))
            if why:
                counts["removed"] += 1
            else:
                drawn = True
                if piece is not None and left_out is not None:
                    for (ax_, ay_), (bx_, by_) in zip(piece, piece[1:]):
                        if left_out.suspect(ax_, ay_, bx_, by_):
                            groups[("suspect", "stray")].append(
                                f"M{round(ax_ * 100)} {round(height - ay_ * 100)}L{round(bx_ * 100)} {round(height - by_ * 100)}")
                            counts["suspect"] += 1
        if not drawn:
            continue
        counts[kind] += 1
        total += 1

    def attr(text):
        return html.escape(str(text), quote=True)
    rank = {c: i for i, c in enumerate(CATEGORIES)}
    rank["removed"] = len(rank) + 1  # drawn last, over the lines they lie on
    rank["suspect"] = len(rank) + 2

    def path(c):
        d = "".join(groups[c])
        if isinstance(c, tuple) and c[0] in ("removed", "suspect"):
            return f'<path class="fv-{c[0]}" data-why="{attr(c[1])}" d="{d}"/>'
        if isinstance(c, tuple):
            return f'<path class="fv-{c[0]}" data-layer="{attr(c[1])}" d="{d}"/>'
        return f'<path class="fv-{c}" d="{d}"/>'
    body = (_text_svg(texts, box) if texts else "") + "".join(
        path(c) for c in sorted(groups, key=lambda c: (rank.get(c[0] if isinstance(c, tuple) else c, 99), str(c))))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
           f'preserveAspectRatio="xMidYMid meet">{body}</svg>')
    return svg, dict(counts)


VIEW_OF_ROLE = {"wall": "frame", "column": "frame", "beam": "beam"}


OPENING_BLOCK_NAME = re.compile(r"DOOR|WINDOW|WIN[-_ ]|창호|^창|^문", re.I)


def _is_opening_insert(layer, name, category=layer_category):
    """A window or door insert: on a window/door layer, or named like one."""
    return category(layer) == "opening" or bool(OPENING_BLOCK_NAME.search(_nfc(name)))


def _split_whole(row, captions, paths):
    """The plans of a one-storey building's architectural sheet, each under its own caption (the
    floor plan over the roof plan): split_frame on the lines of its walls, windows and doors."""
    if not any(floor_of(caption["text"]).get("whole") for caption in captions):
        return [row]
    drawn = [p for p in paths if (p[0][0] if isinstance(p[0], tuple) else p[0]) not in ("other", "beam")]
    return split_frame(row, captions, drawn)


def _plan_views(name, doc, rows, xrefs, roles=None, left_out_for=None, texts_out=None, captions_for=None):
    """Views of one drawing's plan frames; `xrefs` maps reference keys to loaded documents.
    ``roles`` (layer → member role, read from the drawing) colours the structural members of an
    office whose layer names the name rules do not know. ``left_out_for(row)``: the LeftOut of a
    structural frame (stray and erased lines, drawn dashed apart from the members).
    ``captions_for(row)``: the plan captions inside an architectural frame (frame_captions)."""
    from ezdxf.math import Matrix44
    plans = [row for row in rows if row.get("frame_bbox") and is_plan_title(row.get("drawing_title"))]
    if not plans:
        return []
    from . import quantity_layer_roles as layer_roles
    with_other = any(floor_of(row.get("drawing_title"))["discipline"] == "struct" for row in plans)
    category_of = layer_category if with_other else arch_layer_category

    known = {}

    def classify(layer):  # asked once per drawn object; the answer depends on the layer name alone
        if layer not in known:
            known[layer] = _classify(layer)
        return known[layer]

    def _classify(layer):
        base = _nfc(layer).split("|")[-1]
        role = (roles or {}).get(base)
        category = VIEW_OF_ROLE.get(role) if role else category_of(layer)
        if category is None:
            # not a member as read: shown faintly on structural plans (a missed beam can be traced),
            # measured on architectural ones (a wall layer no rule knows is asked about), except
            # sheet clutter
            if _layer_rule(layer) == "skip" or layer_roles.surely_not_member(base):
                return None
            category = "other"
        return (category, layer_roles.base_name(base))
    paths = []
    _walk(doc, doc.modelspace(), Matrix44(), None, xrefs, paths, classify=classify, limit=_frames_limit(plans))
    texts = []
    try:
        _walk_texts(doc, doc.modelspace(), Matrix44(), xrefs, texts, limit=_frames_limit(plans))
    except Exception:  # the words are only a backdrop: the picture never depends on them
        logger.warning("floor_view_texts_failed file=%s", name, exc_info=True)
        texts = []
    if texts_out is not None:
        texts_out.extend(texts)  # the member marks the 3D reads beam depths by
    whole = [row for row in plans if row["frame_bbox"][2] - row["frame_bbox"][0] > 1e11]
    if whole and paths:
        # a one-sheet drawing read without a frame: the drawn extent, ignoring a few stray objects
        xs = sorted(v for p in paths for v in (p[1], p[3]))
        ys = sorted(v for p in paths for v in (p[2], p[4]))
        cut = lambda values, q: values[min(len(values) - 1, max(0, int(q * (len(values) - 1))))]
        box = [cut(xs, 0.01), cut(ys, 0.01), cut(xs, 0.99), cut(ys, 0.99)]
        for row in whole:
            row["frame_bbox"] = [round(v, 3) for v in box]
            row["frame_estimated"] = True  # the drawn extent, not a drawn frame: lines may run past it
    if captions_for:
        split = []
        for row in plans:
            try:
                split.extend([row] if floor_of(row["drawing_title"])["discipline"] == "struct" else _split_whole(row, captions_for(row), paths))
            except Exception:  # the sheet is then one plan, as titled
                logger.warning("arch_split_failed file=%s", name, exc_info=True)
                split.append(row)
        plans = split
    # architectural frames also get their measures: walls by material, windows and doors
    arch_rows = [row for row in plans if floor_of(row["drawing_title"])["discipline"] != "struct"]
    inserts, tags, names, printed = [], [], [], {}
    if arch_rows:
        try:
            from . import quantity_arch
            tags, names = [], []  # the type tags (AW1, SD-2 ...) beside the windows and doors; the room names
            printed = {"sizes": [], "ceilings": []}  # the sizes written with the tags, the rooms' ceiling heights
            inserts = quantity_arch.opening_inserts(doc, xrefs, _frames_limit(arch_rows),
                                                    lambda layer, block: _is_opening_insert(layer, block, category_of),
                                                    lambda path: _key(re.split(r"[\\/]", path)[-1]), tags=tags,
                                                    layer_kind=category_of, names=names, printed=printed)
        except Exception:
            inserts, tags, names, printed = [], [], [], {}
    views = []
    for row in plans:
        structural = floor_of(row["drawing_title"])["discipline"] == "struct"
        left_out = left_out_for(row) if structural and left_out_for else None
        svg, counts = _svg(paths, row["frame_bbox"], other=structural, left_out=left_out, texts=texts)
        if not any(v for k, v in counts.items() if k != "other"):
            continue
        floor = floor_of(row["drawing_title"])
        variant = "구조평면" if floor["discipline"] == "struct" else "건축평면"
        if "보완" in _nfc(name):
            variant += " (보완)"
        view = dict(floor, file=name, sheet=row.get("drawing_number"), title=row.get("drawing_title"),
                    variant=variant, counts=counts, svg=svg, plan_id=plan_key(name, row))
        if not structural:
            try:
                from . import quantity_arch
                view["arch"] = quantity_arch.measure(paths, row["frame_bbox"], inserts, tags, names, printed, alone=bool(view.get("whole")))
            except Exception as exc:  # the pictures never depend on the measures
                view["arch"] = {"error": str(exc)[:200]}
            asked = set((view["arch"] or {}).get("unread_layers") or {})
            if asked:  # their lines go into the picture hidden; the review page shows them with the question
                view["svg"] = svg.replace("</svg>", _ask_paths(paths, row["frame_bbox"], asked) + "</svg>", 1)
        views.append(view)
    return views


def _finish(views, warnings):
    order = {"basement": 0, "ground": 1, "roof": 2, "unit": 3, "other": 4}

    def building_rank(name):
        match = re.match(r"(\d+)동$", name)
        if match:
            return (0, int(match.group(1)), name)
        return ({"지하주차장": 1, "부대시설": 2, "단위세대": 3}.get(name, 4), 0, name)

    views.sort(key=lambda v: (building_rank(v["building"]), order.get(v["group"], 9), v["order"],
                              v["floor"], v["discipline"] != "arch", v["variant"], v.get("sheet") or ""))
    seen = defaultdict(int)
    for view in views:
        seen[(view["building"], view["floor"], view["variant"])] += 1
    for view in views:
        if seen[(view["building"], view["floor"], view["variant"])] > 1 and view.get("sheet"):
            view["variant"] = f'{view["variant"]} {view["sheet"]}'
    return {"version": FLOOR_VIEWS_VERSION, "views": views, "warnings": warnings,
            "legend": [{"key": key, "label": CATEGORY_LABELS[key]} for key in CATEGORIES]}


def build_views(docs, evidence_by_name):
    """Views for every plan frame of documents already in memory (tests and small sets).

    docs: {file name: ezdxf document} (plans, their xrefs and title-block forms).
    evidence_by_name: {file name: sheet evidence} from quantity_sheet_identity.
    """
    from . import quantity_sheet_identity as identity
    sheets = identity.resolve_cad_sheets(evidence_by_name)
    xrefs = {_key(name): doc for name, doc in docs.items()}
    views, warnings = [], []
    for name, rows in sheets.items():
        if name not in docs:
            continue
        missing = sorted(ref for ref in _xref_names(docs[name]) if ref not in xrefs and not is_form_key(ref))
        if missing:
            warnings.append({"file": name, "missing_xrefs": missing})
        views.extend(_plan_views(name, docs[name], rows, xrefs))
    return _finish(views, warnings)


# ── 3D model data (structural plans) ───────────
_MODEL_RULES = (
    ("wall", re.compile(r"str_(conc|core|wall)$", re.I)),
    ("col", re.compile(r"str_col$", re.I)),
    ("beam", re.compile(r"str_(beam|girder)(-[a-z]+)?$", re.I)),
    ("outline", re.compile(r"str_outline$", re.I)),
    ("open", re.compile(r"str_open$", re.I)),
    ("stair", re.compile(r"(^|[_-])a-stair$", re.I)),
    ("above", re.compile(r"str_conc_above$", re.I)),
)
DEFAULT_STOREY_M = {"basement": 3.5, "1": 3.25, "ground": 2.85, "roof": 3.0}
PARAPET_M = 1.2  # walls standing on the penthouse roof: its parapets (assumed height)
LEVEL_FILE = re.compile(r"단면도|입면도")
LEVEL_FILE_EXCLUDE = re.compile(r"단위세대|코아|코어|상세|계단|경사로|창호|부대|경비")


def model_category(layer):
    """Structural member family of a layer for the 3D model (cut walls, columns, beams, slab edges)."""
    base = _nfc(layer).split("|")[-1]
    for name, rule in _MODEL_RULES:
        if rule.search(base):
            return name
    return None


def is_level_file(name):
    """Section / elevation sheets whose EL marks give the storey heights."""
    text = re.sub(r"\s+", "", _nfc(os.path.basename(name)))
    return bool(_SHEET_FILE.match(text)) and bool(LEVEL_FILE.search(text)) and not LEVEL_FILE_EXCLUDE.search(text)


def _loops(segments, tolerance=0.02):
    """Closed polygons chained from loose edge segments (slab edges are drawn as LINEs)."""
    def key(point):
        return (round(point[0] / tolerance), round(point[1] / tolerance))
    adjacency, points = defaultdict(list), {}
    for index, (a, b) in enumerate(segments):
        ka, kb = key(a), key(b)
        if ka == kb:
            continue
        points[ka], points[kb] = a, b
        adjacency[ka].append((kb, index))
        adjacency[kb].append((ka, index))
    used, loops = set(), []
    for start in list(adjacency):
        for nxt, edge in adjacency[start]:
            if edge in used:
                continue
            path, current, prev_edge = [start], nxt, edge
            used.add(edge)
            while current != start and len(path) < 5000:
                path.append(current)
                options = [(n, e) for n, e in adjacency[current] if e not in used]
                if not options:
                    break
                current, prev_edge = options[0]
                used.add(prev_edge)
            if current == start and len(path) >= 3:
                polygon = [points[k] for k in path]
                if abs(_area(polygon)) >= 4.0:
                    loops.append(polygon)
    return loops


def _area(polygon):
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(polygon, polygon[1:] + polygon[:1])) / 2.0


def _hull(points):
    points = sorted(set(points))
    if len(points) < 3:
        return points
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _line_reach(segments, minx, miny, cell, shape):
    """Per grid cell the lowest and highest x and y the lines inside it reach (inf and -inf without
    one): [low x, low y, high x, high y]."""
    import numpy as np
    xs, ys = [], []
    for ax, ay, bx, by in (seg[:4] for seg in segments):
        t = np.linspace(0.0, 1.0, int(max(abs(bx - ax), abs(by - ay)) / (cell * 0.5)) + 2)
        xs.append(ax + (bx - ax) * t)
        ys.append(ay + (by - ay) * t)
    x, y = np.concatenate(xs), np.concatenate(ys)
    at = (np.clip(((y - miny) / cell).astype(int), 0, shape[0] - 1), np.clip(((x - minx) / cell).astype(int), 0, shape[1] - 1))
    low_x, low_y = np.full(shape, np.inf), np.full(shape, np.inf)
    high_x, high_y = np.full(shape, -np.inf), np.full(shape, -np.inf)
    np.minimum.at(low_x, at, x)
    np.minimum.at(low_y, at, y)
    np.maximum.at(high_x, at, x)
    np.maximum.at(high_y, at, y)
    return low_x, low_y, high_x, high_y


def _footprint(segments, cell=0.15, close_cells=2):
    """Floor area enclosed by member lines, as rectangles [x0, y0, x1, y1] in metres.

    Slab edges are drawn as loose lines broken at every wall, so the enclosed area is found on
    a grid instead: lines are drawn, small gaps (window and door gaps up to about 2*close_cells
    cells) are closed, the outside is flood-filled and what is left is the floor. Its outer edges
    lie on the lines themselves, not on the cells they cross.
    """
    import numpy as np
    from .quantity_floor_takeoff import _and, _dil4, _erode4, _fill, _not, _raster
    if not segments:
        return [], (lambda x, y: True)
    xs = [v for seg in segments for v in (seg[0], seg[2])]
    ys = [v for seg in segments for v in (seg[1], seg[3])]
    minx, miny = min(xs) - 1.0, min(ys) - 1.0
    width, height = max(xs) + 1.0 - minx, max(ys) + 1.0 - miny
    cell = max(cell, width / 1200.0, height / 1200.0)
    nx, ny = int(width / cell) + 1, int(height / cell) + 1
    grid = _raster([tuple(seg[:4]) for seg in segments], minx, miny, cell, (ny, nx))
    for _ in range(close_cells):
        grid = _dil4(grid)
    open_cells = _not(grid)
    border = np.zeros((ny, nx), dtype=bool)
    border[0, :] = border[-1, :] = True
    border[:, 0] = border[:, -1] = True
    outside = _fill(_and(border, open_cells), open_cells)
    # the closing grew the walls outward; shrink the floor back by the same amount
    floor = _not(outside)
    for _ in range(close_cells):
        floor = _erode4(floor)
    rects, open_runs = [], {}
    for gy in range(ny):
        row = floor[gy]
        edges = np.flatnonzero(np.diff(np.concatenate(([0], row.astype(np.int8), [0]))))
        runs = [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2])]
        next_runs = {}
        for run in runs:
            if run in open_runs:
                next_runs[run] = open_runs.pop(run)
            else:
                next_runs[run] = gy
        for (a, b), start_row in open_runs.items():
            rects.append([a, start_row, b, gy])
        open_runs = next_runs
    for (a, b), start_row in open_runs.items():
        rects.append([a, start_row, b, ny])
    r = lambda v: round(v, 2)

    def is_outside(x, y):
        """Outside the floor as finally shaped (after the gap-closing growth is taken back)."""
        gx, gy = int((x - minx) / cell), int((y - miny) / cell)
        if gx < 0 or gy < 0 or gx >= nx or gy >= ny:
            return True
        return not floor[gy, gx]

    def is_outside_grown(x, y):
        """Outside the grown lines (used with a probe longer than the growth)."""
        gx, gy = int((x - minx) / cell), int((y - miny) / cell)
        if gx < 0 or gy < 0 or gx >= nx or gy >= ny:
            return True
        return bool(outside[gy, gx])

    is_outside.grown = is_outside_grown
    is_outside.reach = close_cells * cell

    low_x, low_y, high_x, high_y = _line_reach(segments, minx, miny, cell, (ny, nx))

    def edge(reach, pick, fallback):
        value = float(pick(reach)) if reach.size else math.inf
        return value if math.isfinite(value) else fallback
    out = []
    for a, y0, b, y1 in rects:
        if (b - a) * (y1 - y0) * cell * cell < 0.1:
            continue
        # a run ends where the floor ends; its first and last rows may go on into the next rectangle
        left = edge(low_x[y0:y1, a], np.min, minx + a * cell)
        right = edge(high_x[y0:y1, b - 1], np.max, minx + b * cell)
        below = miny + y0 * cell if y0 > 0 and floor[y0 - 1, a:b].any() else edge(low_y[y0, a:b], np.min, miny + y0 * cell)
        above = miny + y1 * cell if y1 < ny and floor[y1, a:b].any() else edge(high_y[y1 - 1, a:b], np.max, miny + y1 * cell)
        if right > left and above > below:
            out.append([r(left), r(below), r(right), r(above)])
    return out, is_outside


MEMBER_MARK = re.compile(r"^\(?((?:[0-9]{1,2}|B[0-9])?[A-Z]{1,5}[0-9]{1,3}[A-Z]?)(?:[)(\s].*)?$")
MAX_MARKS_PER_PLAN = 4000


def _member_marks(texts, box):
    """Member marks written on one frame (TG1, B1TC2, 2G3 …) as [x, y, mark] in the frame's metres,
    at the middle of the word: the 3D reads a beam's depth by the mark beside it."""
    x0, y0, x1, y1 = box
    out = []
    for text, x, y, size, angle, anchor, shift in texts or ():
        if not (x0 <= x <= x1 and y0 <= y <= y1) or len(text) > 24:
            continue
        found = MEMBER_MARK.match(text.strip().upper())
        if not found:
            continue
        mark = found.group(1)
        # the word's middle: half its width along the text from where it is anchored
        run = {"start": 0.5, "middle": 0.0, "end": -0.5}.get(anchor, 0.5) * len(text) * size * 0.8
        turn = math.radians(angle)
        cx = x + math.cos(turn) * run - math.sin(turn) * size * (0.5 - (shift or 0))
        cy = y + math.sin(turn) * run + math.cos(turn) * size * (0.5 - (shift or 0))
        out.append([round((cx - x0) / 1000.0, 2), round((cy - y0) / 1000.0, 2), mark])
        if len(out) >= MAX_MARKS_PER_PLAN:
            break
    return out


def small_set(name, titles, plans=()):
    """True when a drawing set is of one small building by the floors its sheets name: three storeys at
    most, nothing below the ground, its roof among them. How such a sheet is drawn (the slab ending
    at its beams, the building next door drawn along, a part section beside the plan) is read only
    there: on a tower's or a deck's plans the same lines mean something else. ``titles``: of the
    set's structural plans; ``plans``: the names of the upload's other plan files (one file a floor)."""
    from .quantity_facilities import facility_of
    from .quantity_floor_takeoff import SMALL_BUILDING
    floors = [floor_of(title) for title in titles]
    buildings = {floor.get("building") for floor in floors}
    floors += [floor for floor in (floor_of(other) for other in plans if other != name and is_plan_file(other))
               if floor["discipline"] == "struct" and floor.get("building") in buildings]
    keys = {key for floor in floors for key in _storey_keys(floor)}
    storeys = [int(key) for key in keys if key.isdigit()]
    if "지하주차장" in buildings or not storeys or max(storeys) > SMALL_BUILDING[0] or any(key.startswith("B") for key in keys):
        return False
    return bool(facility_of(name)) or bool(keys & {"R", "PH", "PHR"})


def _plan_model(paths, box, left_out=None, raw_out=None, framed=False):
    """Members of one structural frame in metres, frame-local (x right, y up), plus the takeoff
    measures (wall section area, faces, openings) taken on the unrounded lines. ``left_out``
    (LeftOut): stray and erased segments, not members (a column loses its outline whole).
    ``raw_out`` (a dict) receives the unrounded walls, columns, stairs and slab the measures were
    taken on, so a podium plan can be measured again once the 3D layout has placed the towers.
    ``framed``: a small building's sheet (small_set), whose slab may end at its beams."""
    from . import quantity_floor_takeoff as takeoff
    x0, y0, x1, y1 = box
    r = lambda v: round(v, 2)
    walls, beams, edges, cols, opens = [], [], [], [], []
    raw = {"wall": [], "col": [], "open": [], "stair": [], "above": []}
    left = defaultdict(int)
    for category, ax, ay, bx, by, points in paths:
        if bx < x0 or ax > x1 or by < y0 or ay > y1:
            continue
        whole = [((px - x0) / 1000.0, (py - y0) / 1000.0) for px, py in points]
        closed = len(whole) >= 4 and abs(whole[0][0] - whole[-1][0]) < 0.005 and abs(whole[0][1] - whole[-1][1]) < 0.005
        runs = _runs(whole, left_out)
        if closed and category == "col" and len(runs) > 1:
            runs = [(whole, "stray" if any(why == "stray" for _p, why in runs) else "person")]  # a column whole
        for local, why in runs:
            if why:
                left[why] += len(local) - 1
                continue
            _plan_model_path(category, local, closed and len(runs) == 1, walls, beams, edges, cols, opens, raw, r)
    return _plan_model_finish(walls, beams, edges, cols, opens, raw, r, takeoff, dict(left), raw_out, framed)


def _plan_model_path(category, local, closed, walls, beams, edges, cols, opens, raw, r):
    """One drawn polyline (or a kept piece of it) into the plan's member lists."""
    if category == "col" and closed and _wall_outline(local):
        category = "wall"  # some offices draw each wall piece as a closed outline
    if category == "col" and closed:
        cols.append([[r(x), r(y)] for x, y in local[:-1]])
        raw["col"].append(local[:-1])
        return
    if category in ("stair", "above"):
        raw[category].append(local)
        return
    if category in ("wall", "col"):
        raw["wall"].append(local)
    elif category == "open":
        raw["open"].append(local)
    target = {"wall": walls, "col": walls, "beam": beams, "outline": edges, "open": opens}[category]
    for (ax_, ay_), (bx_, by_) in zip(local, local[1:]):
        if abs(ax_ - bx_) + abs(ay_ - by_) < 0.05:
            continue
        target.append(((ax_, ay_), (bx_, by_)) if category == "outline" else [r(ax_), r(ay_), r(bx_), r(by_)])


def _plan_model_finish(walls, beams, edges, cols, opens, raw, r, takeoff, left, raw_out=None, may_frame=False):
    flights = _wall_layer_stairs(raw["wall"])
    if flights:  # stairs drawn on the wall layer: counted as stairs, not as walls
        raw["wall"], treads = flights
        raw["stair"].extend(treads)
        walls[:] = [[r(ax), r(ay), r(bx), r(by)] for line in raw["wall"] for (ax, ay), (bx, by) in zip(line, line[1:])
                    if abs(ax - bx) + abs(ay - by) >= 0.05]
    from .quantity_plan_parts import crossed_openings
    solid, crossed = crossed_openings(raw["wall"])
    closing = []  # openings drawn as a crossed box: no wall there, but they still close the floor's edge
    if crossed:
        raw["wall"] = solid
        closing = [[*o["ends"]] for o in crossed]
        walls[:] = [[r(ax), r(ay), r(bx), r(by)] for line in solid for (ax, ay), (bx, by) in zip(line, line[1:])
                    if abs(ax - bx) + abs(ay - by) >= 0.05]
    found = _line_columns(raw["wall"])
    raw["holes"] = []
    if found:  # columns drawn on the wall layer: drawn and counted as columns, not as walls
        left_lines, polys = found
        for poly in polys:
            cols.append([[r(x), r(y)] for x, y in poly])
            raw["col"].append(poly)
        raw["holes"] = polys  # their sides still close the walls framing into them (measure)
        walls[:] = [[r(ax), r(ay), r(bx), r(by)] for line in left_lines for (ax, ay), (bx, by) in zip(line, line[1:])
                    if abs(ax - bx) + abs(ay - by) >= 0.05]
    twice = takeoff.drawn_twice(raw["col"])
    if twice:  # a column drawn over another one: one section, counted and shown once
        cols[:] = [c for i, c in enumerate(cols) if i not in twice]
        raw["col"][:] = [c for i, c in enumerate(raw["col"]) if i not in twice]
    outline = [[a[0], a[1], b[0], b[1]] for a, b in edges]
    edge_lines = walls + outline + closing + [[c[i][0], c[i][1], c[(i + 1) % len(c)][0], c[(i + 1) % len(c)][1]]
                                              for c in cols for i in range(len(c))]
    slab, is_outside = _footprint(edge_lines)
    framed_slab = False
    if may_frame and beams and not outline:
        # a framed floor whose sheet draws no slab edge: the slab ends at the beams around it
        framed, framed_outside = _footprint(edge_lines + [b[:4] for b in beams])
        size = lambda rects: sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in rects)
        if size(framed) > FRAMED_SLAB_GROWS * size(slab):
            slab, is_outside, edge_lines = framed, framed_outside, edge_lines + [b[:4] for b in beams]
            framed_slab = True
    _flag_outer_faces(walls, is_outside, append=True)
    area = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in slab)
    hull = _hull([(w[0], w[1]) for w in edge_lines] + [(w[2], w[3]) for w in edge_lines])
    hull_area = abs(_area(hull)) if len(hull) >= 3 else 0.0
    model = {"walls": walls, "beams": beams, "cols": cols, "slab": slab, "opens": opens,
             "slab_area": round(area, 1), "slab_approximate": False}
    if framed_slab:
        model["slab_framed"] = True
    if left:
        model["left_out"] = left  # segments left out: {"stray": n, "person": n}
    sub_slabs = []
    if hull_area and area < 0.35 * hull_area:
        # windows break the outer wall lines and some offices draw no slab edge: bridge gaps up to
        # about 3 m around the main group of lines (a key map or a stray line is left out)
        main = _main_cluster([line[:4] for line in edge_lines])
        main_hull = _hull([(w[0], w[1]) for w in main] + [(w[2], w[3]) for w in main])
        main_hull_area = abs(_area(main_hull)) if len(main_hull) >= 3 else 0.0
        bridged, bridged_outside = _footprint(main, close_cells=10)
        bridged_area = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in bridged)
        if main_hull_area and bridged_area >= 0.5 * main_hull_area:
            slab, is_outside, area = bridged, bridged_outside, bridged_area
            hull, hull_area = main_hull, main_hull_area
            _flag_outer_faces(walls, is_outside, append=False)  # again, against the bridged outline
            model.update(slab=slab, slab_area=round(area, 1), slab_bridged=True)
    if hull_area and area < 0.35 * hull_area:
        # one frame may hold several small plans side by side (roof, penthouse, penthouse roof)
        sub_slabs = _separate_slabs(edge_lines)
        # an open outline (basements joined to a parking deck): the outer hull stands in
        model.update(slab=[], slab_polygon=[[r(x), r(y)] for x, y in hull], slab_area=round(hull_area, 1),
                     slab_approximate=True)
    if len(sub_slabs) >= 2:
        model["sub_slabs"] = sub_slabs
    try:
        model["measure"] = takeoff.measure_plan(raw["wall"], raw["col"], raw["open"], raw["stair"],
                                                None if model["slab_approximate"] else is_outside,
                                                above=raw["above"], slab_rects=slab, holes=raw.get("holes") or ())
        model["gaps"] = model["measure"].pop("window_gap_lines", None) or []
        _count_crossed(model, crossed, is_outside)
        model["hull_area"] = round(hull_area, 1)
        model["measure"]["outline"] = round(sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in edges), 1)
        if raw_out is not None:
            raw_out.update(wall=raw["wall"], col=raw["col"], slab=[list(rect) for rect in slab], holes=raw.get("holes") or [],
                           open=raw["open"], stair=raw["stair"], above=raw["above"],
                           outside=None if model["slab_approximate"] else is_outside)
    except Exception as exc:  # the colored plans and the 3D model must not depend on the takeoff
        model["measure"] = {"error": str(exc)[:200]}
    return model


FRAMED_SLAB_GROWS = 1.05  # the floor within the beams stands in for the one within the walls when this much larger


PENTHOUSE_MIN_M2 = 6.0  # walls on a roof closing less than this are parapets and hatches, not a penthouse


def _open_roof(model):
    """True when the walls a roof sheet draws close no room of their own (no stair hall, no
    machine room): what stands on that roof are parapets and the curbs of its openings."""
    if not model.get("slab_framed") and not model.get("slab_approximate"):
        return False
    rects, _outside = _footprint([w[:4] for w in model.get("walls") or []])
    return all(area < PENTHOUSE_MIN_M2 for area in _patches(rects))


def _patches(rects):
    """Areas of the pieces a set of rectangles falls into."""
    left, areas = list(rects), []
    while left:
        stack, area = [left.pop()], 0.0
        while stack:
            r = stack.pop()
            area += (r[2] - r[0]) * (r[3] - r[1])
            near = [q for q in left if q[0] <= r[2] + 0.02 and q[2] >= r[0] - 0.02 and q[1] <= r[3] + 0.02 and q[3] >= r[1] - 0.02]
            for q in near:
                left.remove(q)
            stack.extend(near)
        areas.append(area)
    return areas


def _count_crossed(model, crossed, is_outside):
    """Openings of the outer walls drawn as a crossed box, beside those found as gaps between wall
    ends (_window_gaps): the shop front between two columns has no wall end to be found by."""
    measure, gaps = model["measure"], model["gaps"]
    if model["slab_approximate"]:
        return
    for o in crossed:
        x0, y0, x1, y1 = o["ends"]
        mx, my, half = (x0 + x1) / 2, (y0 + y1) / 2, o["t"] / 2
        if any(math.hypot((g[0] + g[2]) / 2 - mx, (g[1] + g[3]) / 2 - my) <= max(half + 0.3, 0.25 * o["length"]) for g in gaps):
            continue
        nx, ny = -(y1 - y0) / o["length"], (x1 - x0) / o["length"]
        out_a, out_b = (is_outside(mx + s * nx * (half + 0.5), my + s * ny * (half + 0.5)) for s in (1, -1))
        if out_a == out_b:
            continue  # inside the building
        if out_a:
            nx, ny = -nx, -ny  # the way into the wall
        gaps.append([round(v, 2) for v in (x0 - nx * half, y0 - ny * half, x1 - nx * half, y1 - ny * half, o["t"])]
                    + [round(nx, 3), round(ny, 3)])
        measure["window_gaps"] = round(measure.get("window_gaps", 0) + o["length"], 2)
        measure["window_gap_count"] = measure.get("window_gap_count", 0) + 1
        measure["window_gap_area"] = round(measure.get("window_gap_area", 0) + o["length"] * o["t"], 3)


WALL_OUTLINE_MAX_T = 0.35  # m: a closed outline this thin ...
WALL_OUTLINE_MIN_RATIO = 4.0  # ... and this many times longer than thick is a wall piece, not a column


COLUMN_OUTLINE_MIN_SIDE = 0.3  # m: a closed rectangle on a wall layer with both sides at least this ...
COLUMN_OUTLINE_MAX_SIDE = 2.0  # ... and none longer than this (a pit or a shaft is bigger) is a column


def _column_outline(points):
    """A closed rectangle on a wall layer shaped like a column: four square corners, both sides
    between COLUMN_OUTLINE_MIN_SIDE and COLUMN_OUTLINE_MAX_SIDE, not a thin wall piece."""
    pts = points[:-1] if len(points) > 1 and points[0] == points[-1] else list(points)
    if len(pts) == 5 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 0.005:
        pts = pts[:-1]
    if len(pts) != 4:
        return False
    sides = []
    for i in range(4):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % 4]
        cx, cy = pts[(i + 2) % 4]
        ux, uy, vx, vy = bx - ax, by - ay, cx - bx, cy - by
        lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
        if lu < 1e-6 or lv < 1e-6 or abs(ux * vx + uy * vy) > 0.05 * lu * lv:
            return False  # not a square corner
        sides.append(lu)
    if abs(sides[0] - sides[2]) > 0.02 or abs(sides[1] - sides[3]) > 0.02:
        return False
    short, long_ = min(sides), max(sides)
    return short >= COLUMN_OUTLINE_MIN_SIDE and long_ <= COLUMN_OUTLINE_MAX_SIDE and not _wall_outline(pts + [pts[0]])


STAIR_TREAD_M = (0.235, 0.325)  # m from one step to the next in plan
STAIR_TREAD_LENGTH = (0.8, 4.0)  # m: how wide a flight is
STAIR_TREADS_MIN = 6  # lines, one step apart, that make a flight


def _wall_layer_stairs(lines):
    """Flights of stairs drawn on the wall layer: at least STAIR_TREADS_MIN lines side by side, all as
    long as each other and one step apart, which no walls are. Read as walls, every two of them would
    be the faces of a wall and the stairwell solid concrete.
    Returns (the wall lines left, the lines of the stairs) or None; what lies within the flights
    (handrails, the arrow, the cut line) goes with them, the walls round them stay."""
    segs = []  # (a, b, line index)
    for li, line in enumerate(lines):
        segs.extend((a, b, li) for a, b in zip(line, line[1:]) if abs(a[0] - b[0]) + abs(a[1] - b[1]) > 0.005)
    turned = defaultdict(list)  # by direction: (offset across, start, end along, segment)
    for i, (a, b, _li) in enumerate(segs):
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        if STAIR_TREAD_LENGTH[0] <= length <= STAIR_TREAD_LENGTH[1]:
            turned[round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0) % 180].append(i)
    flights = []  # (unit along the treads, first and last tread across, start and end along)
    for angle, _members in sorted(turned.items()):
        # drawn a hair apart in direction, treads can fall on both sides of a rounded degree
        members = turned[angle] + turned.get((angle + 1) % 180, [])
        if len(members) < STAIR_TREADS_MIN:
            continue
        a, b, _li = segs[turned[angle][0]]
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        rows = []
        for i in members:
            p, q, _li = segs[i]
            along = sorted((p[0] * ux + p[1] * uy, q[0] * ux + q[1] * uy))
            rows.append(((p[1] + q[1]) / 2 * ux - (p[0] + q[0]) / 2 * uy, along[0], along[1]))
        rows.sort()
        used = set()
        for k, first in enumerate(rows):
            if k in used:
                continue
            run, last = [k], first
            treads = [first[0]]
            for j in range(k + 1, len(rows)):
                row = rows[j]
                if row[0] - treads[-1] > STAIR_TREAD_M[1]:
                    break
                if abs(row[1] - first[1]) > 0.12 or abs(row[2] - first[2]) > 0.12:
                    continue
                if row[0] - last[0] <= 0.07:  # the nosing, or the same line drawn again
                    run.append(j)
                elif row[0] - treads[-1] >= STAIR_TREAD_M[0]:
                    treads.append(row[0])
                    run.append(j)
                    last = row
            steps = [q - p for p, q in zip(treads, treads[1:])]
            if len(treads) >= STAIR_TREADS_MIN and max(steps) - min(steps) <= 0.04:
                used.update(run)
                flights.append(((ux, uy), treads[0], max(rows[j][0] for j in run), min(rows[j][1] for j in run), max(rows[j][2] for j in run)))
    if not flights:
        return None
    # two flights side by side are one stair: what lies between them is their handrail
    wells = []
    for (ux, uy), low, high, start, end in flights:
        for well in wells:
            (vx, vy), wl, wh, ws, we = well
            if abs(ux * vy - uy * vx) > 0.02 or (ux * vx + uy * vy) < 0:
                continue
            if min(high, wh) - max(low, wl) > 0.6 * min(high - low, wh - wl) and max(start, ws) - min(end, we) <= 0.6:
                well[1:] = [min(low, wl), max(high, wh), min(start, ws), max(end, we)]
                break
        else:
            wells.append([(ux, uy), low, high, start, end])
    left, stairs, touched = [], [], False
    for line in lines:
        kept = [line[0]]
        for a, b in zip(line, line[1:]):
            inside = False
            for (ux, uy), low, high, start, end in wells:
                along = [p[0] * ux + p[1] * uy for p in (a, b)]
                across = [p[1] * ux - p[0] * uy for p in (a, b)]
                if min(along) < start - 0.03 or max(along) > end + 0.03 or min(across) < low - 0.03 or max(across) > high + 0.03:
                    continue
                # a wall's face runs along the end of the treads
                if max(along) - start < 0.03 or end - min(along) < 0.03:
                    continue
                inside = True
                break
            if inside:
                touched = True
                stairs.append([a, b])
                if len(kept) > 1:
                    left.append(kept)
                kept = [b]
            else:
                kept.append(b)
        if len(kept) > 1:
            left.append(kept)
    return (left, stairs) if touched else None


def _line_columns(lines, tol=0.01):
    """Columns some offices draw on the wall layer: four wall lines (separate lines, or one closed
    outline) that close a small rectangle by themselves, shaped like a column (_column_outline).
    A rectangle with other wall faces running along it just outside (the inside of a duct or a
    shaft, a hole between walls) and rectangles inside one another are left as walls.
    Returns (the wall lines left, the column rectangles) or None."""
    segs = []  # (a, b, line index, segment index)
    for li, line in enumerate(lines):
        for si, (a, b) in enumerate(zip(line, line[1:])):
            if abs(a[0] - b[0]) + abs(a[1] - b[1]) > 0.005:
                segs.append((a, b, li, si))
    lo, hi = COLUMN_OUTLINE_MIN_SIDE - 0.005, COLUMN_OUTLINE_MAX_SIDE + 0.005
    grid = defaultdict(list)

    def cell(p):
        return int(math.floor(p[0] / tol)), int(math.floor(p[1] / tol))

    for i, (a, b, _li, _si) in enumerate(segs):
        if lo <= math.hypot(b[0] - a[0], b[1] - a[1]) <= hi:
            grid[cell(a)].append(i)
            grid[cell(b)].append(i)

    def near(p):
        cx, cy = cell(p)
        return [i for dx in (-1, 0, 1) for dy in (-1, 0, 1) for i in grid.get((cx + dx, cy + dy), ())]

    def other(i, p):
        a, b = segs[i][0], segs[i][1]
        if math.hypot(a[0] - p[0], a[1] - p[1]) <= tol:
            return b
        if math.hypot(b[0] - p[0], b[1] - p[1]) <= tol:
            return a
        return None

    used, found = set(), []
    for i, (a, b, _li, _si) in enumerate(segs):
        if i in used or not lo <= math.hypot(b[0] - a[0], b[1] - a[1]) <= hi:
            continue
        hit = None
        for j in near(b):
            if hit or j == i or j in used or (c := other(j, b)) is None:
                continue
            for k in near(c):
                if hit or k in (i, j) or k in used or (d := other(k, c)) is None:
                    continue
                for m in near(d):
                    if m in (i, j, k) or m in used or (e := other(m, d)) is None:
                        continue
                    if math.hypot(e[0] - a[0], e[1] - a[1]) <= tol and _column_outline([a, b, c, d, a]):
                        hit = ((i, j, k, m), [a, b, c, d])
                        break
        if hit:
            used.update(hit[0])
            found.append(hit)
    if not found:
        return None
    # the segments by 1 m cells along their length: the checks below look near each rectangle only
    area_cells = defaultdict(set)
    for n, (p, q, _li, _si) in enumerate(segs):
        steps = max(1, int(math.hypot(q[0] - p[0], q[1] - p[1]) / 0.5))
        for k in range(steps + 1):
            area_cells[(int(math.floor(p[0] + (q[0] - p[0]) * k / steps)),
                        int(math.floor(p[1] + (q[1] - p[1]) * k / steps)))].add(n)

    def around(poly, pad):
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        return {n for cx in range(int(math.floor(min(xs) - pad)), int(math.floor(max(xs) + pad)) + 1)
                for cy in range(int(math.floor(min(ys) - pad)), int(math.floor(max(ys) + pad)) + 1)
                for n in area_cells.get((cx, cy), ())}

    def inside(poly, x, y):
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        return min(xs) + 0.01 < x < max(xs) - 0.01 and min(ys) + 0.01 < y < max(ys) - 0.01

    def walled(poly, ids):
        """Sides with another wall face parallel just outside them (0.08–0.45 m away)."""
        near_ids = around(poly, 0.5)
        cx, cy = sum(p[0] for p in poly) / 4, sum(p[1] for p in poly) / 4
        count = 0
        for n in range(4):
            (ax, ay), (bx, by) = poly[n], poly[(n + 1) % 4]
            length = math.hypot(bx - ax, by - ay)
            ux, uy = (bx - ax) / length, (by - ay) / length
            nx, ny = -uy, ux
            if (cx - ax) * nx + (cy - ay) * ny > 0:
                nx, ny = -nx, -ny  # outward
            mx, my = (ax + bx) / 2, (ay + by) / 2
            for s_i in near_ids:
                p, q = segs[s_i][0], segs[s_i][1]
                if s_i in ids:
                    continue
                qx, qy = q[0] - p[0], q[1] - p[1]
                ql = math.hypot(qx, qy)
                if ql < 0.1 or abs(qx * uy - qy * ux) > 0.05 * ql:
                    continue  # not parallel
                off = (p[0] - mx) * nx + (p[1] - my) * ny
                if not 0.08 <= off <= 0.45:
                    continue
                t0, t1 = sorted(((p[0] - mx) * ux + (p[1] - my) * uy, (q[0] - mx) * ux + (q[1] - my) * uy))
                if t0 <= 0.0 <= t1:
                    count += 1
                    break
        return count

    keep = []
    for ids, poly in found:
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        nested = any(o is not poly and (inside(o, xs[0], ys[0]) or inside(poly, o[0][0], o[0][1])) for _i, o in found)
        crossed = any(n not in ids and (inside(poly, segs[n][0][0], segs[n][0][1]) or inside(poly, segs[n][1][0], segs[n][1][1]))
                      for n in around(poly, 0.0))
        if not nested and not crossed and walled(poly, ids) < 2:
            keep.append((ids, poly))
    if not keep:
        return None
    taken = defaultdict(set)
    for ids, _poly in keep:
        for n in ids:
            taken[segs[n][2]].add(segs[n][3])
    left = []
    for li, line in enumerate(lines):
        if li not in taken:
            left.append(line)
            continue
        run = [line[0]]
        for si in range(len(line) - 1):
            if si in taken[li]:
                if len(run) >= 2:
                    left.append(run)
                run = [line[si + 1]]
            else:
                run.append(line[si + 1])
        if len(run) >= 2:
            left.append(run)
    return left, [poly for _ids, poly in keep]


def _wall_outline(points):
    """A closed outline shaped like a wall piece: thin (2·area/perimeter, the thickness of a
    long strip) and long for its thickness. Columns are squat."""
    pts = points[:-1] if len(points) > 1 and points[0] == points[-1] else points
    if len(pts) < 4:
        return False
    area = abs(_area(pts))
    perimeter = sum(math.hypot(pts[(i + 1) % len(pts)][0] - pts[i][0], pts[(i + 1) % len(pts)][1] - pts[i][1]) for i in range(len(pts)))
    if area <= 0 or perimeter <= 0:
        return False
    thickness = 2 * area / perimeter
    length = perimeter / 2 - thickness
    return thickness <= WALL_OUTLINE_MAX_T and length >= WALL_OUTLINE_MIN_RATIO * thickness


def _flag_outer_faces(walls, is_outside, append):
    """5th value 1: an exterior face (one side of it is outside the building). The probe reaches
    past the gap-closing growth, so only an outer face has open air on one side."""
    outside = getattr(is_outside, "grown", is_outside)
    reach = max(0.5, getattr(is_outside, "reach", 0.3) + 0.1)
    for wall in walls:
        ax, ay, bx, by = wall[:4]
        length = math.hypot(bx - ax, by - ay) or 1.0
        nx_, ny_ = (by - ay) / length * reach, -(bx - ax) / length * reach
        mx, my = (ax + bx) / 2, (ay + by) / 2
        flag = 1 if outside(mx + nx_, my + ny_) != outside(mx - nx_, my - ny_) else 0
        if append:
            wall.append(flag)
        else:
            wall[4] = flag


def _main_cluster(lines, gap=2.0):
    """The group of lines (joined within ``gap`` m) holding most of the drawn length."""
    if not lines:
        return []
    parent = list(range(len(lines)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    boxes = [(min(l[0], l[2]) - gap, min(l[1], l[3]) - gap, max(l[0], l[2]) + gap, max(l[1], l[3]) + gap) for l in lines]
    order = sorted(range(len(lines)), key=lambda i: boxes[i][0])
    active = []
    for i in order:
        active = [j for j in active if boxes[j][2] >= boxes[i][0]]
        for j in active:
            if boxes[j][1] <= boxes[i][3] and boxes[i][1] <= boxes[j][3]:
                parent[find(i)] = find(j)
        active.append(i)
    weight = defaultdict(float)
    for i, l in enumerate(lines):
        weight[find(i)] += math.hypot(l[2] - l[0], l[3] - l[1])
    root = max(weight, key=weight.get)
    return [l for i, l in enumerate(lines) if find(i) == root]


def _separate_slabs(lines, gap=3.0, min_lines=12):
    """Closed slab areas of plans drawn apart inside one frame, largest first (m²)."""
    parent = list(range(len(lines)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    boxes = [(min(l[0], l[2]) - gap, min(l[1], l[3]) - gap, max(l[0], l[2]) + gap, max(l[1], l[3]) + gap) for l in lines]
    order = sorted(range(len(lines)), key=lambda i: boxes[i][0])
    active = []
    for i in order:
        active = [j for j in active if boxes[j][2] >= boxes[i][0]]
        for j in active:
            if boxes[j][1] <= boxes[i][3] and boxes[i][1] <= boxes[j][3]:
                parent[find(i)] = find(j)
        active.append(i)
    groups = defaultdict(list)
    for i, line in enumerate(lines):
        groups[find(i)].append(line)
    areas = []
    for group in groups.values():
        if len(group) < min_lines:
            continue
        rects, _outside = _footprint([line[:4] for line in group])
        area = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1 in rects)
        hull = _hull([(w[0], w[1]) for w in group] + [(w[2], w[3]) for w in group])
        hull_area = abs(_area(hull)) if len(hull) >= 3 else 0.0
        if area >= 5 and hull_area and area >= 0.35 * hull_area:
            areas.append(round(area, 1))
    return sorted(areas, reverse=True)


def _storey_keys(floor):
    """Level keys a plan covers: '지하2층' → ['B2'], '3~13층' → ['3', ..., '13'], '지붕·옥탑' → ['R']."""
    label = floor["floor"]
    if floor["group"] == "basement":
        match = re.search(r"지하(\d+)층", label)
        return ["B" + match.group(1)] if match else ["FT"]
    if floor["group"] == "roof":
        return [next((key for key, (label, _order) in ROOF_FLOORS.items() if label == floor["floor"]), "R")]
    match = re.match(r"(\d+)~(\d+)층", label)
    if match:
        return [str(n) for n in range(int(match.group(1)), int(match.group(2)) + 1)]
    match = re.match(r"(\d+)층", label)
    return [match.group(1)] if match else []


def _level_order(key):
    if key == "FT":
        return -100
    if key.startswith("B"):
        return -int(key[1:])
    if key.isdigit():
        return int(key)
    return {"R": 500, "PH": 501, "PHR": 502}.get(key, 999)


TYPICAL_STOREY_RANGE_M = (2.4, 4.5)
STOREY_RANGE_M = (2.2, 8.0)  # a storey height a section gives, beside a parapet's or a whole building's


def _elevations(keys, table, section):
    """Floor elevation (m) of each level key; read from the level table, gaps filled with the storey
    heights its own sections are dimensioned with, else with defaults."""
    sections = (table or {}).get("sections") or {}
    drawn = (sections.get(section) or {}).get("heights") or {}
    known = {}

    def storey(key):
        height = (drawn.get(key) or {}).get("height_m") or 0
        if STOREY_RANGE_M[0] <= height <= STOREY_RANGE_M[1]:
            return height
        return DEFAULT_STOREY_M["basement" if key.startswith("B") else "1" if key == "1" else "ground"]
    for name in (section, "주동", "공통"):
        info = sections.get(name) or {}
        for level, value in (info.get("elevations") or {}).items():
            known.setdefault(level, value)
    if "1" not in known and "GL" in known:
        known["1"] = known["GL"]
    if "1" in known and "1" not in keys and "R" in keys and not any(k.isdigit() for k in keys):
        # a parking deck: its roof is the ground floor of the towers, unless that makes its top
        # basement taller than a basement storey (a deck under sloping ground and roads)
        below = [known[k] for k in keys if k.startswith("B") and k in known]
        if not below or known["1"] - max(below) <= TYPICAL_STOREY_RANGE_M[1]:
            known.setdefault("R", known["1"])
    ordered = sorted(set(keys), key=_level_order)
    # typical floors a section leaves unmarked between two marked ones ("2층" and "15층" only)
    # share the gap evenly instead of stepping by the default height
    marked = [i for i, key in enumerate(ordered) if key in known]
    for i, j in zip(marked, marked[1:]):
        between = ordered[i + 1:j]
        if not between or not all(k.isdigit() for k in [ordered[i]] + between):
            continue
        each = (known[ordered[j]] - known[ordered[i]]) / (j - i)
        if TYPICAL_STOREY_RANGE_M[0] <= each <= TYPICAL_STOREY_RANGE_M[1]:
            for n, key in enumerate(between, 1):
                known[key] = round(known[ordered[i]] + n * each, 3)
    first = next((i for i, key in enumerate(ordered) if key in known), None)
    result = {}
    if first is not None:
        # below the first known level: each storey's height downward from it
        result[ordered[first]] = known[ordered[first]]
        for i in range(first - 1, -1, -1):
            key = ordered[i]
            result[key] = round(result[ordered[i + 1]] - storey(key), 3)
    last = None
    for i, key in enumerate(ordered):
        if key in result and (first is None or i <= first):
            last = (key, result[key])
            continue
        if key in known:
            result[key] = known[key]
        elif last is not None:
            prev_key, prev_elev = last
            result[key] = round(prev_elev + storey(prev_key), 3)
        else:
            result[key] = 0.0
        last = (key, result[key])
    return result


def _section_level(table, section, key):
    """The elevation the sections give a level of this building (its own, 주동 or 공통), or None."""
    sections = (table or {}).get("sections") or {}
    for name in (section, "주동", "공통"):
        value = ((sections.get(name) or {}).get("elevations") or {}).get(key)
        if value is not None:
            return value
    return None


def _ground_elev(table, section, keys, elevations=None):
    """The ground level (GL, m) of a building from the sections and elevations, in the datum of its
    floor levels: only when the same drawings also give one of its floors. On a sloping site a
    legend pairs each building's GL with its ground floor ("GL = EL+10.40 / 1FL+11.00"); the pair
    of this building's ground floor wins over a GL mark on its sheets (one sheet often draws
    several buildings' sections)."""
    from .quantity_levels import ground_for_floor
    paired = ground_for_floor(table, (elevations or {}).get("1")) if "1" in keys else None
    if paired is not None:
        return paired
    sections = (table or {}).get("sections") or {}
    known = {}
    for name in (section, "주동", "공통"):
        for level, value in ((sections.get(name) or {}).get("elevations") or {}).items():
            known.setdefault(level, value)
    if "GL" in known and any(key in known for key in keys if key != "GL"):
        return round(float(known["GL"]), 3)
    return None


def _level_marks(texts, box):
    """Floor level marks written on a plan ("SL:52.00", "FL +10.30") as [x, y, m] in its metres."""
    from .quantity_levels import parse_elevation
    x0, y0, x1, y1 = box
    found = []
    for text, x, y, size, *_rest in texts or ():
        if x0 <= x <= x1 and y0 <= y <= y1 and len(text) <= 16 and re.search(r"S\.?L", text, re.I):
            value = parse_elevation(text)
            if value is not None:
                found.append([round((x - x0) / 1000.0, 2), round((y - y0) / 1000.0, 2), round(value, 3)])
    return found[:200]


LOW_STOREYS = 5


def _drawn_heights(table, section, keys, rows, storeys):
    """Storey heights of a small building whose sections name no floors, from the height chains
    beside them ("600 / 4,610"): {key: {"height", "note"}} with "R" for the roof's parapet. The
    floor may step from bay to bay under one roof: the level marks of its plan then give the mean."""
    from . import quantity_levels as levels
    floors = [k for k in keys if k.isdigit()]
    info = ((table or {}).get("sections") or {}).get(section) or {}
    named = [k for k in floors + ["R"] if k in (info.get("elevations") or {})]
    if (not floors or floors != [str(n) for n in range(1, len(floors) + 1)] or len(named) > 1  # one level alone gives no height
            or len(floors) > LOW_STOREYS or "PH" in keys or "PHR" in keys):  # a tower's chain has its penthouse on top
        return {}
    said = levels.chain_storeys(info.get("chains"), len(floors))
    if not said:
        return {}
    out = {}
    for key, values in zip(reversed(floors), said["heights"]):
        height, note = sum(values) / len(values), f"층고 {values[0]:g}m는 단면도·입면도의 높이 치수예요"
        if values[-1] - values[0] > 0.05:
            model = rows[storeys[key]]["model"]
            roof = levels.stepped_heights(values, [m[2] for m in model.get("level_marks") or []]) if key == floors[0] else None
            if roof is not None:
                height = roof - _mean_floor(model)
            note = f"바닥이 자리마다 높이가 달라(층고 {values[0]:g}~{values[-1]:g}m) 평균 {height:.2f}m로 봤어요"
        out[key] = {"height": round(height, 3), "note": note}
    out["R"] = {"height": said["parapet"], "note": None}
    return out


def _mean_floor(model):
    """The floor level under a plan's walls and columns: each takes the level mark nearest to it."""
    marks = model["level_marks"]
    total = weight = 0.0
    points = [((w[0] + w[2]) / 2, (w[1] + w[3]) / 2, 0.1 * math.hypot(w[2] - w[0], w[3] - w[1])) for w in model.get("walls") or []]
    points += [(sum(p[0] for p in c) / len(c), sum(p[1] for p in c) / len(c), abs(_area([tuple(p) for p in c]))) for c in model.get("cols") or []]
    for x, y, w in points:
        total += w * min(marks, key=lambda m: math.hypot(m[0] - x, m[1] - y))[2]
        weight += w
    return total / weight if weight else sum(m[2] for m in marks) / len(marks)


FOUNDATION_STOREY_WALL_SHARE = 0.25  # of the storey above's wall section: less is a mat's edge, not a storey


def _draws_storey(foundation, above):
    """True when a foundation sheet draws the walls of the storey on the mat (as much wall section
    as a quarter of the storey above's), not only footings and the mat's edge."""
    own = float((((foundation or {}).get("model") or {}).get("measure") or {}).get("area") or 0)
    upper = float((((above or {}).get("model") or {}).get("measure") or {}).get("area") or 0)
    return own >= 20.0 and own >= FOUNDATION_STOREY_WALL_SHARE * upper


def build_model(plans, table, site=True, raw=None):
    """Buildings as stacks of storeys from structural plans.

    plans: [{"floor": floor_of(...), "sheet", "model": _plan_model(...)}].
    A plan's walls stand on its own level up to the next one; its slab, beams and openings sit at
    the top of that storey (the takeoff rule "N층 = N층 수직재 + N+1층 바닥 수평재").
    """
    by_building = defaultdict(list)
    for plan in plans:
        by_building[plan["floor"]["building"]].append(plan)
    buildings = []
    for name, rows in by_building.items():
        storeys, foundation = {}, None
        for index, plan in enumerate(rows):
            if plan["floor"]["floor"] == "기초":
                if foundation is None or plan["floor"].get("storey") or not rows[foundation]["floor"].get("storey"):
                    foundation = index  # of several, the one that says which storey stands on it
                continue
            for key in _storey_keys(plan["floor"]):
                storeys.setdefault(key, index)
        keys = sorted(storeys, key=_level_order)
        if not keys:
            continue
        top = keys[-1]
        upper = {"R": "PH", "PH": "PHR"}.get(top) or (str(int(top) + 1) if top.isdigit() else ("1" if top == "B1" else None))
        if upper == "PH" and not _section_level(table, name, "PH") and _section_level(table, name, "PHR"):
            upper = "PHR"  # the sections give the penthouse roof only: the top storey (the penthouse) reaches it
        # the storey a foundation sheet names ("지하2층 기초"), when no plan of its own gives it: the
        # level the mat lies at (for the excavation), not a storey of the takeoff
        mat = rows[foundation]["floor"].get("storey") if foundation is not None else None
        mat = mat if mat and mat not in storeys and _level_order(mat) < _level_order(keys[0]) else None
        if mat and _draws_storey(rows[foundation], rows[storeys[keys[0]]]):
            # "지하2층 기초구조평면도" with the walls and columns standing on the mat and no 지하2층 plan of
            # its own: that storey reads its walls from the foundation sheet (its slab is the floor above)
            storeys[mat] = foundation
            keys = sorted(storeys, key=_level_order)
        elevations = _elevations(sorted(keys + ([upper] if upper else []) + ([mat] if mat else []), key=_level_order), table, name)
        levels, drawn, raised = [], _drawn_heights(table, name, keys, rows, storeys), 0.0
        for position, key in enumerate(keys):
            nxt = keys[position + 1] if position + 1 < len(keys) else upper
            base = elevations.get(key, 0.0)
            height = round((elevations.get(nxt) - base) if nxt in elevations else DEFAULT_STOREY_M["ground"], 3)
            if key == "PHR" and nxt is None:
                height = PARAPET_M  # nothing stands on the penthouse roof but its parapets
            elif not 1.5 <= height <= 12:
                height = DEFAULT_STOREY_M["basement" if key.startswith("B") else "ground"]
            label = ("지하" + key[1:] + "층") if key.startswith("B") else ROOF_FLOORS[key][0] if key in ROOF_FLOORS else key + "층"
            bare = key == "R" and nxt == upper and any(k.isdigit() for k in keys) and _open_roof(rows[storeys[key]]["model"])
            if key == "R" and (bare or "PH" in keys or "PHR" in keys):
                label = "지붕층"  # no penthouse on it, or one with storeys of its own
            level = {"key": key, "label": label, "elev": round(base + raised, 3), "height": height,
                     "plan": storeys[key], "sheet": rows[storeys[key]].get("sheet")}
            if key in drawn and key != "R":
                level.update(height=drawn[key]["height"], height_note=drawn[key]["note"])
                raised += level["height"] - height
            elif bare:
                # a building without a penthouse: what stands on its roof are the parapets
                said = (drawn.get("R") or {}).get("height")
                level.update(height=said or PARAPET_M, open_roof=True, **({"parapet": said} if said else {}),
                             height_note=f"옥탑이 없어 지붕 위 벽은 난간벽으로 보고 높이 {said or PARAPET_M:g}m"
                                         + ("(단면도 치수)로 봤어요" if said else "로 봤어요"))
            levels.append(level)
        building = {"name": name, "levels": levels, "foundation": foundation,
                    "ground_elev": _ground_elev(table, name, keys, elevations), "plans": [plan["model"] for plan in rows]}
        facility = {row["floor"].get("facility") for row in rows}
        if len(facility) == 1 and None not in facility:
            building["facility"] = facility.pop()
        sections = (table or {}).get("sections") or {}
        if mat and any(mat in ((sections.get(sec) or {}).get("elevations") or {}) for sec in (name, "주동", "공통")):
            building["mat_elev"] = elevations[mat]  # only a level the sections give, never a default storey down
        if foundation is not None:
            try:
                from .quantity_plan_parts import mat_outline
                drawn_mat = mat_outline(rows[foundation]["model"])
            except Exception:  # a refinement: the mat is then as large as the lowest floor
                logger.warning("mat_outline_failed", exc_info=True)
                drawn_mat = None
            if drawn_mat:
                building["mat"] = drawn_mat
        buildings.append(building)
    model = {"version": 1, "buildings": buildings, "heights_from_drawings": bool((table or {}).get("sections"))}
    if site:
        for plan in plans:
            plan["model"].pop("level_marks", None)  # read above, in the sheet's own place: the layout turns the plans
        from . import quantity_site
        try:
            model["site"] = quantity_site.assemble(buildings)
        except Exception as exc:  # the 3D layout must never cost the takeoff
            model["site"] = {"error": str(exc)[:200]}
        else:
            try:
                standing = clear_deck_roof(buildings, model["site"], raw or {})
                if standing:
                    model["site"]["ground_floors_on_deck_roof"] = standing
            except Exception as exc:  # nor what the deck's roof sheet shows of the towers
                model["site"]["deck_roof_error"] = str(exc)[:200]
            try:
                placed = site_regions(buildings, model["site"], raw or {})
                if placed:
                    model["site"]["regions_from_layout"] = placed
            except Exception as exc:  # nor the tower parts of the podium
                model["site"]["regions_error"] = str(exc)[:200]
        _note_beams_on_walls(buildings)
    return model


def _note_walls_from_below(roof, roof_plan, plan, clear=False):
    """A roof sheet often draws the walls of the storey below again, under its beams: ``from_below``
    is their share of the roof's wall lines (they are no parapets) and ``edge_free`` the metres of
    roof edge without a wall of its own. ``clear``: the plan is this roof's alone, so what is not
    counted on it (those walls, the columns ending under it) leaves the model too."""
    from .quantity_floor_takeoff import _sides, roof_edge_free
    walls, below = [w[:4] for w in roof_plan.get("walls") or []], [w[:4] for w in plan.get("walls") or []]
    below += [side for c in plan.get("cols") or [] for side in _sides(c)]
    total = again = 0.0
    own = []
    for wall in walls:
        length = math.hypot(wall[2] - wall[0], wall[3] - wall[1])
        if length <= 0:
            continue
        ux, uy = (wall[2] - wall[0]) / length, (wall[3] - wall[1]) / length
        on = 0.0
        for x0, y0, x1, y1 in below:
            if max(abs(ux * (y0 - wall[1]) - uy * (x0 - wall[0])), abs(ux * (y1 - wall[1]) - uy * (x1 - wall[0]))) > 0.05:
                continue
            a, b = sorted((ux * (x0 - wall[0]) + uy * (y0 - wall[1]), ux * (x1 - wall[0]) + uy * (y1 - wall[1])))
            on += max(min(b, length) - max(a, 0.0), 0.0)
        total += length
        if on >= 0.7 * length:
            again += length
        else:
            own.append(wall)
    if again:
        roof["from_below"] = round(again / total, 3)
    if roof.get("parapet"):
        roof["edge_free"] = round(roof_edge_free(roof_plan if roof_plan.get("slab") else plan, {"walls": own}), 2)
    if clear:
        roof_plan.update(walls=own, cols=[])


def _note_beams_on_walls(buildings):
    """``under_beams`` of each storey: the wall section with a beam of the plan above lying on it
    (``gaps_under_beams``: m and m² of the openings in its outer walls under one). After the layout,
    which sets a building's plans in one place."""
    from .quantity_floor_takeoff import gaps_under_beams, walls_under_beams
    for building in buildings:
        plans, levels, known = building["plans"], building["levels"], {}
        for level, above in zip(levels, levels[1:]):
            pair = (level["plan"], above["plan"])
            if pair not in known:
                try:
                    known[pair] = (walls_under_beams(plans[pair[0]].get("walls"), plans[pair[1]].get("beams"), plans[pair[0]].get("cols"),
                                                     (plans[pair[0]].get("measure") or {}).get("area")),
                                   gaps_under_beams(plans[pair[0]].get("gaps"), plans[pair[1]].get("beams")))
                except Exception:  # a refinement: the walls then keep their whole height
                    logger.warning("walls_under_beams_failed", exc_info=True)
                    known[pair] = (0.0, (0.0, 0.0))
            if above.get("open_roof"):
                try:
                    _note_walls_from_below(above, plans[above["plan"]], plans[level["plan"]],
                                           sum(1 for one in levels if one.get("plan") == above["plan"]) == 1)
                except Exception:  # a refinement: they are then counted as parapets
                    logger.warning("walls_from_below_failed", exc_info=True)
            section, over = known[pair]
            if section:
                level["under_beams"] = section
            if over[0]:
                level["gaps_under_beams"] = list(over)


LAYOUT_REGION_MIN_M2 = 50.0  # a tower outline smaller than this is a stray piece, not a footprint
LAYOUT_REGION_COVER = 0.5  # the deck slab must cover half a tower's outline for the tower to stand on it


def _sheet_point(x, y, moved):
    """A site point back in a plan's own sheet coordinates (the inverse of quantity_site.move_plan)."""
    if not moved:
        return x, y
    x, y = x - float(moved.get("dx") or 0), y - float(moved.get("dy") or 0)
    for _ in range(int(moved.get("turn") or 0) % 4):
        x, y = y, -x
    return x, y


DECK_ROOF_MIN_M2 = 0.5  # ㎡ of tower wall on the deck's roof sheet worth measuring that sheet again


def clear_deck_roof(buildings, site, raw):
    """The parking deck's roof plan without the ground floors that stand on it.

    The sheet of a deck's roof usually draws the first storey of every tower as well. Those walls,
    columns and stairs are counted in the towers' own rows, so once the 3D layout has placed the
    towers the deck's roof plan is measured again on its unrounded lines (``raw``) without them:
    what lies on a tower's ground-floor lines, and the stairs inside that floor when the tower's
    plan draws stairs of its own (they stay openings of the slab). A sheet with tower outlines of
    its own (``regions``) is left alone, the takeoff cuts those out.
    Returns the names of the towers found on it."""
    from . import quantity_floor_takeoff as takeoff
    from . import quantity_site
    host = next((b for b in buildings if b.get("name") == (site or {}).get("host")), None)
    plan = quantity_site._plan_of(host, "R") if host else None
    kept = (raw or {}).get((plan or {}).get("id"))
    before = (plan or {}).get("measure")
    if not kept or not isinstance(before, dict) or before.get("error") or before.get("regions"):
        return []
    if any(level.get("plan") is not None and level.get("key") != "R" and quantity_site._plan_of(host, level.get("key")) is plan
           for level in host.get("levels") or []):
        return []  # one sheet for the roof and a storey below it: its walls are that storey's too
    here = lambda x, y: _sheet_point(x, y, plan.get("moved"))
    walls = [[a, b] for line in kept.get("wall") or [] for a, b in zip(line, line[1:])]
    cols, stairs = list(kept.get("col") or []), list(kept.get("stair") or [])
    on_walls, on_cols, on_stairs, names = [False] * len(walls), [False] * len(cols), [False] * len(stairs), []
    for building in buildings:
        if building is host or not (building.get("site") or {}).get("placed"):
            continue
        pair = next((key for key, deck in quantity_site._pairs(building, host) if deck == "R"), None)
        ground = quantity_site._plan_of(building, pair) if pair else None
        lines = [[*here(x0, y0), *here(x1, y1)] for x0, y0, x1, y1 in
                 quantity_site.spun_lines(building, quantity_site._wall_lines(ground or {}))]
        if not lines:
            continue
        hit = quantity_site._on_grid([[a[0], a[1], b[0], b[1]] for a, b in walls], lines)
        hit_cols = quantity_site.outlines_on(cols, lines)
        hit_stairs = [False] * len(stairs)
        hull = takeoff._hull([(l[0], l[1]) for l in lines] + [(l[2], l[3]) for l in lines])
        if ((ground.get("measure") or {}).get("stairs")) and len(hull) >= 3:
            hit_stairs = [takeoff._inside_convex(hull, sum(p[0] for p in line) / len(line), sum(p[1] for p in line) / len(line))
                          for line in stairs]
        if any(hit) or any(hit_cols):
            names.append(building.get("name"))
        on_walls = [a or b for a, b in zip(on_walls, hit)]
        on_cols = [a or b for a, b in zip(on_cols, hit_cols)]
        on_stairs = [a or b for a, b in zip(on_stairs, hit_stairs)]
    if not names:
        return []
    walls = [w for w, on in zip(walls, on_walls) if not on]
    cols = [c for c, on in zip(cols, on_cols) if not on]
    treads = [line for line, on in zip(stairs, on_stairs) if on]
    stairs = [line for line, on in zip(stairs, on_stairs) if not on]
    holes = [c for c in kept.get("holes") or [] if any(c is k or c == k for k in cols)]
    after = takeoff.measure_plan(walls, cols, kept.get("open") or [], stairs, kept.get("outside"),
                                 above=kept.get("above") or [], slab_rects=kept.get("slab") or [], holes=holes)
    gaps = after.pop("window_gap_lines", None) or []
    gone = {key: round(max(float(before.get(key) or 0) - float(after.get(key) or 0), 0.0), 2) for key in ("area", "col_area")}
    hall = takeoff.measure_plan([], [], [], treads)["stairs"] if treads else []
    if gone["area"] + gone["col_area"] < DECK_ROOF_MIN_M2 and not hall:
        return []
    after["openings"] = list(after.get("openings") or []) + hall  # the slab stays open over the towers' stairs
    if before.get("outline") is not None:
        after["outline"] = before["outline"]
    after["towers_out"] = {"names": sorted(n for n in names if n), "wall": gone["area"], "column": gone["col_area"],
                           "stair": round(sum(hall), 1)}
    moved = plan.get("moved") or {}
    shown = {"gaps": gaps}  # the drawn plan has been moved into place, its opening lines with it
    quantity_site.move_plan(shown, int(moved.get("turn") or 0), float(moved.get("dx") or 0), float(moved.get("dy") or 0))
    plan["measure"], plan["gaps"] = after, shown["gaps"]
    kept.update(wall=walls, col=cols, stair=stairs, holes=holes)
    return after["towers_out"]["names"]


def site_regions(buildings, site, raw):
    """Tower parts of the podium plans, from where the 3D layout set each tower on the deck.

    The takeoff splits a parking deck's basements, foundation and roof by tower using outlines
    drawn on the deck plans (the walls of the floor above). Many offices draw none; then the
    towers' ground-floor outlines, placed on the deck by the 3D layout, stand in. The podium
    plans are measured again inside those outlines on their unrounded lines (``raw``: plan id →
    walls, columns, slab) and each region carries its tower's name. Returns the tower names."""
    from . import quantity_floor_takeoff as takeoff
    from . import quantity_site
    host = next((b for b in buildings if b.get("name") == (site or {}).get("host")), None)
    if host is None or not raw:
        return []
    plans = host.get("plans") or []
    if any((plan.get("measure") or {}).get("regions") for plan in plans):
        return []  # the deck plans draw the floors above: their own outlines stay
    towers, lines = [], []
    for building in buildings:
        levels = building.get("levels") or []
        if building is host or not (building.get("site") or {}).get("placed"):
            continue
        if not any((level.get("key") or "").startswith("B") for level in levels):
            continue  # a tower standing on the deck without a basement of its own takes nothing below
        ground = next((l for l in levels if l.get("key") == "1"), None) or \
            next((l for l in levels if (l.get("key") or "").isdigit()), None)
        index = (ground or {}).get("plan")
        own = building.get("plans") or []
        walls = (own[index].get("walls") or []) if isinstance(index, int) and index < len(own) else []
        walls = quantity_site.spun_lines(building, walls)  # a tower turned a few degrees on the deck
        hull = takeoff._hull([(w[0], w[1]) for w in walls] + [(w[2], w[3]) for w in walls])
        if len(hull) >= 3 and takeoff._polygon_area(hull) >= LAYOUT_REGION_MIN_M2:
            towers.append((building.get("name"), hull))
            lines += [w[:4] for w in walls]
    towers.sort(key=lambda item: item[0] or "")
    if not towers:
        return []
    measured = {}
    for plan in plans:
        kept = raw.get(plan.get("id"))
        measure = plan.get("measure")
        if not kept or not isinstance(measure, dict) or measure.get("error"):
            continue
        polygons = [[_sheet_point(x, y, plan.get("moved")) for x, y in hull] for _name, hull in towers]
        above = [(*_sheet_point(a, b, plan.get("moved")), *_sheet_point(c, d, plan.get("moved"))) for a, b, c, d in lines]
        parts = takeoff.measure_regions(kept.get("wall") or [], kept.get("col") or [], kept.get("slab") or [], polygons,
                                        holes=kept.get("holes") or (), above=above)
        for (name, _hull), part in zip(towers, parts):
            part.update(name=name, source="layout")
        if parts:
            measured[id(plan)] = (measure, parts)
    # a tower set beside the deck (its own basement drawn apart) has no deck slab under it: it keeps
    # its own basement plans; only towers the deck runs under are cut out of it, and those whose
    # basement walls the deck's basement plans draw too (the layout found them there)
    drawn = {b.get("name") for b in buildings
             if any(str(key).startswith("B") for key in ((b.get("site") or {}).get("levels") or []))}
    under = {name for index, (name, hull) in enumerate(towers)
             if any(float(parts[index].get("slab_area") or 0) >= LAYOUT_REGION_COVER * takeoff._polygon_area(hull)
                    or (name in drawn and float(parts[index].get("area") or 0) > 0)
                    for _measure, parts in measured.values())}
    if not under:
        return []
    for measure, parts in measured.values():
        measure["regions"] = [part for part in parts if part.get("name") in under]
    return [name for name, _hull in towers if name in under]


def level_table(evidence_by_name):
    """quantity_levels table from the sheet evidence of section / elevation drawings (+ forms)."""
    from . import quantity_levels as levels
    from . import quantity_sheet_identity as identity
    from .quantity_facilities import facility_of
    cad = {}
    for name, rows in identity.resolve_cad_sheets(evidence_by_name).items():
        sheets = []
        for row in rows:
            found = levels.read_sheet_levels(identity.frame_texts(row, evidence_by_name[name]))
            if levels.SECTION_TITLE.search(re.sub(r"\s+", "", _nfc(row.get("drawing_title")))):
                chains = levels.height_chains(identity.frame_dimensions(row, evidence_by_name[name]))
                if chains:
                    found = dict(found or {}, chains=chains)
            if found:
                sheets.append(dict(row, levels=found))
        cad[name] = {"sheets": sheets}
    table = levels.build_level_table(cad)
    apart = {name for name in cad if facility_of(name)}
    if apart:
        # a facility's sections say "301동" like the tower's: where both are drawn, the 동 (and what
        # goes for the whole site) is read from the other files, the facility's stay its own
        others = levels.build_level_table({name: data for name, data in cad.items() if name not in apart})
        if others["sections"]:
            table["sections"].pop("공통", None)
            table["sections"].update(others["sections"])
            table["conflicts"] = others["conflicts"]
        table["facilities"] = {name: found for name in sorted(apart)
                               for found in [levels.build_level_table({name: cad[name]})["sections"]] if found}
    return table


ROLE_CATEGORY = {"wall": "wall", "column": "col", "beam": "beam", "outline": "outline", "opening": "open",
                 "stair": "stair", "wall_above": "above"}


def _describe(entity, doc, layer):
    from . import quantity_layer_roles as roles
    name = _nfc(layer).split("|")[-1]
    if roles.surely_not_member(name):
        return None  # dimensions, text, symbols: not worth turning into paths
    return (name, roles.linetype_class(roles.entity_linetype(entity, doc)))


def structural_members(doc, xrefs, frames, knowledge=None, corrections=None):
    """Member lines of a drawing's structural frames by layer role (geometry first, names as a hint).

    Returns (members for _plan_model, role report, {layer: role}, the layer of each member). Falls
    back to the layer-name rules when no layer reads as a cut wall. ``corrections``: this job's own answers (they win); ``knowledge``:
    what every other job's answers taught (quantity_brain), used where the geometry allows."""
    from ezdxf.math import Matrix44
    from . import quantity_layer_roles as roles
    limit = None if any(x1 - x0 > 1e11 for x0, y0, x1, y1 in frames) else (
        min(f[0] for f in frames), min(f[1] for f in frames), max(f[2] for f in frames), max(f[3] for f in frames))
    raw = []  # first look: straight lines only, enough to tell walls from beams and hatches
    _walk(doc, doc.modelspace(), Matrix44(), None, xrefs, raw, describe=_describe,
          kinds=("LINE", "LWPOLYLINE", "POLYLINE"), limit=limit)

    def in_frames(ax, ay, bx, by):
        return any(not (bx < x0 or ax > x1 or by < y0 or ay > y1) for x0, y0, x1, y1 in frames)
    inside = [(key[0], key[1], points) for key, ax, ay, bx, by, points in raw if in_frames(ax, ay, bx, by)]
    del raw
    from . import quantity_brain as brain
    layers = {layer for layer, _lt, _points in inside}
    names = {roles.base_name(layer) for layer in layers}
    known = {name: role for name, role in (corrections or {}).items() if name in names} or None
    learned = brain.trusted_names(knowledge, names - set(known or {})) or None
    hints = {layer: hint for layer in layers if (hint := brain.word_hint(knowledge, roles.base_name(layer)))} or None
    from .quantity_plan_parts import without_crosses
    judged = roles.judge(without_crosses(inside), known=known, learned=learned, hints=hints)
    del inside
    category_of = {layer: ROLE_CATEGORY[info["role"]] for layer, info in judged.items() if info["role"] in ROLE_CATEGORY}
    method = "geometry"
    if "wall" not in category_of.values():
        category_of, method = None, "layer_names"

    def member(layer):
        name = _nfc(layer).split("|")[-1]
        category = category_of.get(name) if category_of is not None else model_category(layer)
        return (category, name) if category else None
    drawn = []  # second look: the member layers only, arcs included
    _walk(doc, doc.modelspace(), Matrix44(), None, xrefs, drawn, classify=member, limit=limit)
    members, layers_of = [(item[0][0],) + item[1:] for item in drawn], [item[0][1] for item in drawn]
    del drawn
    report = [{"layer": layer, "role": info["role"], "reason": info["reason"], "by": info["by"], "m": info["m"],
               "linetype": info["linetype"], "pair": info["pair"], "width": info["width"]}
              for layer, info in sorted(judged.items(), key=lambda kv: -kv[1]["m"])
              if info["role"] or info["m"] >= 50][:40]
    used = {"person": len(known or {}), "shared": sum(1 for info in judged.values() if info["by"] == "learned"),
            "words": len(hints or {})} if (known or learned or hints) else None
    member_roles = {layer: info["role"] for layer, info in judged.items() if info["role"]} if category_of is not None else {}
    return members, {"method": method, "layers": report, "learned": used}, member_roles, layers_of


def _xref_names(doc):
    names = set()
    for block in doc.blocks:
        try:
            if block.block_record.is_xref:
                names.add(_key(re.split(r"[\\/]", block.block.dxf.get("xref_path", "") or block.name)[-1]))
        except Exception:
            continue
    return names


def _read(item):
    import ezdxf
    if item.get("raw"):
        return ezdxf.readfile(item["dxf"])
    with open(item["dxf"], encoding="utf-8", errors="replace") as handle:  # converter output: decoded text
        return ezdxf.read(handle)


def main(manifest_path, out_path):
    """Run from the web job: manifest = {"files": [{"name", "dxf", "raw"}], "plans": [names]}.

    One plan drawing at a time, with only the xrefs it inserts, so memory stays near the
    largest single plan (about 300-500 MB) instead of the whole upload.
    """
    import gc
    from . import quantity_plan_parts as parts
    from . import quantity_sheet_identity as identity
    with open(manifest_path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    items = {item["name"]: item for item in manifest.get("files", [])}
    plans = [name for name in manifest.get("plans") or [] if name in items]
    # structural plans first: the 3D model and the takeoff need them, the colours can wait
    plans.sort(key=lambda name: (0 if _is_structural_file(name) else 1, _nfc(name)))
    others = {_key(name): item for name, item in items.items() if name not in plans}
    forms, failed = {}, []
    for key, item in others.items():
        if not is_form_key(key):
            continue
        try:
            doc = _read(item)
        except Exception:
            failed.append(item["name"])
            continue
        evidence = identity.extract_sheet_evidence(doc)
        evidence["inserts"] = []  # only its title-block template is used
        forms[item["name"]] = evidence
        del doc
    level_evidence = dict(forms)
    for name in manifest.get("levels") or []:
        if name not in items:
            continue
        try:
            doc = _read(items[name])
            level_evidence[name] = identity.extract_sheet_evidence(doc)
        except Exception:
            failed.append(name)
            continue
        del doc
    try:
        table = level_table(level_evidence)
    except Exception:
        table = {}
    views, warnings, model_plans, layer_roles = [], [], [], {}
    raw_plans = {}  # plan id → unrounded lines of basement and roof plans (podium candidates)
    xref_cache = {}  # the next sheet set of a series usually inserts the same xrefs
    for name in plans:
        try:
            doc = _read(items[name])
        except Exception:
            failed.append(name)
            continue
        evidence = dict(forms)
        evidence[name] = identity.extract_sheet_evidence(doc)
        rows = [dict(row, drawing_title=row["plans_title"]) if row.get("plans_title") else row  # a one-storey building's sheet
                for row in identity.resolve_cad_sheets(evidence).get(name, [])]
        wanted = {ref for ref in _xref_names(doc) if ref in others and not is_form_key(ref)}
        for ref in [ref for ref in xref_cache if ref not in wanted]:
            del xref_cache[ref]  # only the xrefs of this drawing stay loaded
        gc.collect()
        for ref in sorted(wanted - set(xref_cache)):
            try:
                xref_cache[ref] = _read(others[ref])
            except Exception:
                failed.append(others[ref]["name"])
        xrefs = {ref: xref_cache[ref] for ref in wanted if ref in xref_cache}
        missing = sorted(ref for ref in _xref_names(doc) if ref not in xrefs and not is_form_key(ref))
        if missing:
            warnings.append({"file": name, "missing_xrefs": missing})
        structural = [row for row in rows if row.get("frame_bbox") and is_plan_title(row.get("drawing_title"))
                      and floor_of(row["drawing_title"])["discipline"] == "struct"]
        members, member_roles, member_layers, details, small = [], {}, [], [], False
        if structural:
            members, role_report, member_roles, member_layers = structural_members(
                doc, xrefs, [row["frame_bbox"] for row in structural], manifest.get("knowledge"), manifest.get("corrections"))
            layer_roles[name] = role_report
            try:
                small = small_set(name, [title for row in structural for title in [row["drawing_title"]] + [
                    caption["text"] for caption in frame_captions(row, evidence[name])]], plans)
            except Exception:  # read like any other set then
                logger.warning("small_set_failed file=%s", name, exc_info=True)
            try:  # a part section drawn beside a small building's plan is no part of it
                found = set().union(*(parts.detail_drawings(members, row["frame_bbox"], evidence[name].get("texts"), is_plan_title)
                                      for row in structural if small))
                details = [members[i][5] for i in sorted(found)]
                if found:
                    kept = [i for i in range(len(members)) if i not in found]
                    split_members = [members[i] for i in kept]
                else:
                    split_members = members
            except Exception as exc:
                warnings.append({"file": name, "details_failed": str(exc)[:200]})
                split_members = members
            try:  # a frame drawing two towers (or a roof and its penthouse) under their own captions
                rows = split_frames(rows, evidence[name], split_members)
                structural = [row for row in rows if row.get("frame_bbox") and is_plan_title(row.get("drawing_title"))
                              and floor_of(row["drawing_title"])["discipline"] == "struct"]
            except Exception as exc:  # never cost the plans their pictures
                warnings.append({"file": name, "split_failed": str(exc)[:200]})
        left_out, file_texts = {}, []

        def left_out_for(row, members=members, name=name, texts=evidence[name].get("texts"), layers=member_layers,
                         details=details, file_texts=file_texts, small=small):
            key = plan_key(name, row)
            if key not in left_out:
                box, next_door = row["frame_bbox"], []
                try:
                    if small:  # (on a deck's plan the note sends to the towers standing on it)
                        next_door = parts.other_building(members, layers, box, texts, _member_marks(file_texts, box),
                                                         floor_of(row["drawing_title"]).get("building"))
                except Exception:  # only a help: the plan is read either way
                    logger.warning("neighbour_lines_failed file=%s", name, exc_info=True)
                left_out[key] = LeftOut.find(members, box, (manifest.get("lines") or {}).get(key),
                                             frame_drawn=not row.get("frame_estimated"),
                                             detail=parts.local_segments(details, box), neighbour=next_door)
            return left_out[key]
        views.extend(_plan_views(name, doc, rows, xrefs, member_roles, left_out_for, file_texts,  # also settles one-sheet frames
                                 lambda row, evidence=evidence[name]: frame_captions(row, evidence)))
        for row in structural:
            floor = floor_of(row["drawing_title"])
            # podium candidates (basements, roofs, a site's ground floor: the deck's roof, _as_deck)
            # keep their lines until the 3D layout is known
            deck_roof = floor.get("building") == "기타" and floor.get("floor") == "1층"
            kept = {} if floor.get("group") in ("basement", "roof") or deck_roof else None
            model = _plan_model(members, row["frame_bbox"], left_out_for(row), kept, framed=small)
            marks = _member_marks(file_texts, row["frame_bbox"])
            if marks:
                model["marks"] = marks
            stands = _level_marks(file_texts, row["frame_bbox"])
            if stands:
                model["level_marks"] = stands
            model["id"] = plan_key(name, row)
            if kept:
                raw_plans[model["id"]] = kept
            model_plans.append({"floor": floor, "sheet": row.get("drawing_number"), "model": model, "file": name})
        del members
        del doc, xrefs, evidence
        gc.collect()
        _write(out_path + ".partial", _assemble(views, warnings, model_plans, table, failed, layer_roles, partial=True))
    _write(out_path, _assemble(views, warnings, model_plans, table, failed, layer_roles, raw=raw_plans))
    try:
        os.remove(out_path + ".partial")
    except OSError:
        pass


# ── frames that draw several plans, each under its own caption ──
CAPTION_REFERENCE = re.compile(r"참\s*조|참\s*고|REFER|SEE\s", re.I)
SPLIT_GAP_MM = 3000.0   # member lines this far apart belong to different drawings
SPLIT_MARGIN_MM = 500.0
TWIN_SIZE = 0.02    # one plan drawn twice on a sheet: outlines alike within 2 %
TWIN_LINES = 0.1    # and member lines within 10 %


def frame_captions(row, evidence):
    """Plan captions drawn inside a frame ("102동 3~25층 구조평면도", "옥탑지붕 구조평면도"): plan titles
    naming a building or a floor, in type at least 40 % of the title block's, notes that refer to
    another plan left out. [{"text", "x", "y", "key": (building, floor)}]."""
    from . import quantity_sheet_identity as identity
    own = set(row.get("text_handles") or [])
    title_h = max((t.get("h") or 0 for t in evidence.get("texts", []) if t.get("handle") in own), default=0)
    out = []
    for text in identity.frame_texts(row, evidence):
        value = re.sub(r"\s+", " ", _nfc(text.get("text"))).strip()
        if not is_plan_title(value) or CAPTION_REFERENCE.search(value) or (text.get("h") or 0) < 0.4 * title_h:
            continue
        floor = floor_of(value)
        if floor["group"] in ("other", "unit"):
            continue
        out.append({"text": value, "x": float(text["x"]) + len(value) * 0.4 * float(text.get("h") or 0),
                    "y": float(text["y"]), "h": float(text.get("h") or 0), "key": (floor["building"], floor["floor"])})
    return out


def _line_groups(segments, gap):
    """Bounding boxes of the groups of segments lying within about ``gap`` of each other: the
    ``gap``-sized cells they cover, joined where cells touch (side or corner)."""
    cells = defaultdict(list)
    for i, (x0, y0, x1, y1) in enumerate(segments):
        for gx in range(int(math.floor(x0 / gap)), int(math.floor(x1 / gap)) + 1):
            for gy in range(int(math.floor(y0 / gap)), int(math.floor(y1 / gap)) + 1):
                cells[(gx, gy)].append(i)
    seen, boxes = set(), []
    for start in cells:
        if start in seen:
            continue
        seen.add(start)
        stack, box = [start], None
        while stack:
            cx, cy = stack.pop()
            for i in cells[(cx, cy)]:
                x0, y0, x1, y1 = segments[i]
                box = [x0, y0, x1, y1] if box is None else [min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y1)]
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    near = (cx + dx, cy + dy)
                    if near in cells and near not in seen:
                        seen.add(near)
                        stack.append(near)
        boxes.append(box)
    return boxes


def _box_distance(box, x, y):
    dx = max(box[0] - x, 0.0, x - box[2])
    dy = max(box[1] - y, 0.0, y - box[3])
    return math.hypot(dx, dy)


def _caption_on_side(box, captions, below):
    """The nearest caption under (``below``) or over a line group; None when none is. A caption
    centred under two drawings (a pair of penthouses) is under both."""
    middle = (box[1] + box[3]) / 2.0
    side = [c for c in captions if (c["y"] < middle if below else c["y"] > middle)]
    if not side:
        return None
    return min(side, key=lambda c: (max(box[1] - c["y"], 0.0) if below else max(c["y"] - box[3], 0.0))
               + max(box[0] - c["x"], 0.0, c["x"] - box[2]))


def caption_groups(groups, captions, strict=False):
    """[(box, caption)]: each line group with the caption of its drawing. Plan titles sit under
    their drawings (on some sheets over them), so with plans stacked on a sheet the caption under a
    group is its own even where the caption of the drawing below lies nearer (a deep plan reaching
    past it). The side giving more captions a drawing is the sheet's; a group with no caption on
    that side takes its nearest one (``strict``: None, on a sheet that also holds schedules)."""
    best = None
    for below in (True, False):
        picks = [(box, _caption_on_side(box, captions, below)) for box in groups]
        score = len({id(c) for _b, c in picks if c is not None})
        if best is None or score > best[0]:
            best = (score, picks)
    return [(box, c if c is not None or strict else min(captions, key=lambda c: _box_distance(box, c["x"], c["y"])))
            for box, c in best[1]]


TITLE_MARK_LINES = 12  # a group of member lines this small, caption-sized and level with a caption
TITLE_MARK_SIZE = 15.0  # caption heights across at most: belongs to the title


def _title_mark(box, lines, captions):
    """A few member-layer lines, caption-sized, on a caption's baseline (a title symbol, a legend
    swatch beside "101동 2층 구조평면도"): part of the caption, not a drawing."""
    if lines > TITLE_MARK_LINES:
        return False
    for caption in captions:
        h = caption.get("h") or 0.0
        if h and max(box[2] - box[0], box[3] - box[1]) <= TITLE_MARK_SIZE * h and box[1] - 3 * h <= caption["y"] <= box[3] + 3 * h:
            return True
    return False


def twin_captions(by_index, captions, title):
    """Indexes of captions whose drawing repeats another caption's of the same floor: the main
    line groups (the most lines of each) alike in size within TWIN_SIZE and in lines within
    TWIN_LINES. The copy under the sheet's own title stays, else the first."""
    own = re.sub(r"\s+", "", _nfc(title or ""))
    order = sorted(by_index, key=lambda i: (re.sub(r"\s+", "", captions[i]["text"]) != own, i))
    kept, dropped = [], set()
    for i in order:
        box, lines = max(by_index[i], key=lambda item: item[1])
        size = (box[2] - box[0], box[3] - box[1])
        twin = any(captions[j]["key"] == captions[i]["key"] and lines and other_lines
                   and all(abs(a - b) <= TWIN_SIZE * max(a, b, 1.0) for a, b in zip(size, other))
                   and abs(lines - other_lines) <= TWIN_LINES * max(lines, other_lines)
                   for j, other, other_lines in kept)
        if twin:
            dropped.add(i)
        else:
            kept.append((i, size, lines))
    return dropped


def split_frame(row, captions, members):
    """Sub-frames of a frame drawing several plans under their own captions (two towers side by
    side, a roof and its penthouse roof, a basement over the ground floor): the frame's member
    lines grouped by gaps over 3 m, each group going to its drawing's caption (caption_groups).
    A plan the sheet draws twice under two captions of one floor (the piles and the mat's bars
    over the same walls) keeps one copy (twin_captions). Returns [row] unchanged unless two or
    more captions naming different plans each get lines, or a copy was left out."""
    if len(captions) < 2:
        return [row]
    x0, y0, x1, y1 = row["frame_bbox"]
    segments = [(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)) for _c, ax, ay, bx, by, _p in members
                if not (bx < x0 or ax > x1 or by < y0 or ay > y1)]
    if not segments:
        return [row]
    counted = []
    for box in _line_groups(segments, SPLIT_GAP_MM):
        lines = sum(1 for s in segments if box[0] <= s[0] and s[2] <= box[2] and box[1] <= s[1] and s[3] <= box[3])
        if not _title_mark(box, lines, captions):
            counted.append((box, lines))
    by_index = defaultdict(list)  # caption index → [(box, lines)]
    index = {id(c): i for i, c in enumerate(captions)}
    for (box, caption), (_box, lines) in zip(caption_groups([b for b, _n in counted], captions, bool(row.get("with_tables"))), counted):
        if caption is not None:
            by_index[index[id(caption)]].append((box, lines))
    dropped = twin_captions(by_index, captions, row.get("drawing_title"))
    by_caption = defaultdict(list)
    for i, items in by_index.items():
        if i not in dropped:
            by_caption[captions[i]["key"]].extend((box, captions[i]) for box, _n in items)
    if len(by_caption) < 2 and not dropped:
        return [row]
    out = []
    for key, items in by_caption.items():
        caption = max((c for _b, c in items), key=lambda c: len(c["text"]))
        box = [max(min(b[0] for b, _c in items) - SPLIT_MARGIN_MM, x0), max(min(b[1] for b, _c in items) - SPLIT_MARGIN_MM, y0),
               min(max(b[2] for b, _c in items) + SPLIT_MARGIN_MM, x1), min(max(b[3] for b, _c in items) + SPLIT_MARGIN_MM, y1)]
        title = caption["text"]
        if not floor_of(title)["building"] or floor_of(title)["building"] == "기타":
            title = (floor_of(row["drawing_title"])["building"] + " " + title)  # "옥탑지붕 구조평면도" under 101동's title
        out.append(dict(row, frame_bbox=[round(v, 3) for v in box], drawing_title=title,
                        split_from=row.get("drawing_title"), frame_estimated=True))
    out.sort(key=lambda r: (r["frame_bbox"][0], -r["frame_bbox"][1]))
    return out


def split_frames(rows, evidence, members):
    """Every structural plan frame split by its captions (see split_frame); other rows unchanged."""
    out = []
    for row in rows:
        if row.get("frame_bbox") and is_plan_title(row.get("drawing_title")) and \
                floor_of(row["drawing_title"])["discipline"] == "struct" and row["frame_bbox"][2] - row["frame_bbox"][0] < 1e11:
            out.extend(split_frame(row, frame_captions(row, evidence), members))
        else:
            out.append(row)
    return out


def is_opening_schedule_file(name):
    """An architectural window and door schedule (창호일람표, 창호도) by its file name."""
    text = re.sub(r"\s+", "", _nfc(os.path.basename(name)))
    return "창호" in text and not _is_structural_file(name) and "평면도" not in text


def _is_structural_file(name):
    text = re.sub(r"\s+", "", _nfc(os.path.basename(name)))
    return "구조" in text or bool(re.match(r"^S\d*[-_ ]", text, re.I))


def site_deck_titles(floors):
    """True when sheets titled without a building ("지하1층 구조평면도") are the site's parking deck:
    the project has towers and those sheets only cover basements, the ground floor or the
    foundation (a one-building project keeps its untitled sheets as that building)."""
    towers = any(re.fullmatch(r"\d{3,4}동", f.get("building") or "") for f in floors)
    untitled = [f for f in floors if f.get("building") == "기타"]
    return bool(towers and untitled and all(f["group"] == "basement" or f["floor"] in ("1층", "기초") for f in untitled))


def _as_deck(floor):
    """An untitled site sheet read as the parking deck: its ground floor is the deck's roof."""
    floor = dict(floor, building="지하주차장")
    if floor["floor"] == "1층":
        floor.update(floor="지붕·옥탑", group="roof", order=900)
    return floor


def _name_facilities(model_plans, views):
    """A site numbers its shops and offices like the tower they stand by: "301동 근린생활시설" is not a
    storey of 301동. When the structural sets of one 동 are of another building too, those of a
    facility get its name; ``facility`` says it of a building that keeps the bare number."""
    from .quantity_facilities import set_of
    sets, seen = defaultdict(set), defaultdict(set)
    for plan in model_plans:
        sets[plan["floor"].get("building")].add(set_of(plan.get("file"), plan["floor"].get("building")))
    for view in views:  # a building without structural plans: by its other sheets
        seen[view.get("building")].add(set_of(view.get("file"), view.get("building")))
    sets = {**seen, **sets}

    def renamed(floor, file):
        building = floor.get("building")
        facility = set_of(file, building)
        if not facility or building not in sets:
            return floor
        return dict(floor, building=f"{building} {facility}") if sets[building] - {facility} else dict(floor, facility=facility)
    return ([dict(p, floor=renamed(p["floor"], p.get("file"))) for p in model_plans], [renamed(v, v.get("file")) for v in views])


def _facility_heights(table, model_plans):
    """The level table with each facility's own sections under the name its building goes by."""
    from .quantity_facilities import own_files, set_of, split_name
    apart = (table or {}).get("facilities") or {}
    own = {}
    for plan in model_plans if apart else ():
        name = plan["floor"].get("building")
        number, facility = split_name(name)
        facility = facility or set_of(plan.get("file"), number)
        if name in own or not facility or (name in (table.get("sections") or {}) and name == number):
            continue
        merged = {"elevations": {}, "heights": {}, "uncertain": [], "chains": []}
        for file in own_files(apart, number, facility):
            sections = apart[file]
            info = sections.get(number) or (next(iter(sections.values())) if len(sections) == 1 else {})
            for field in ("elevations", "heights"):
                for level, value in (info.get(field) or {}).items():
                    merged[field].setdefault(level, value)
            merged["uncertain"] += [level for level in info.get("uncertain") or [] if level not in merged["uncertain"]]
            merged["chains"] += [chain for chain in info.get("chains") or [] if chain not in merged["chains"]]
        if any(merged.values()):
            own[name] = merged
    return dict(table, sections={**(table.get("sections") or {}), **own}) if own else table


def _assemble(views, warnings, model_plans, table, failed, layer_roles, partial=False, raw=None):
    model_plans, views = _name_facilities(model_plans, views)
    table = _facility_heights(table, model_plans)
    if site_deck_titles([p["floor"] for p in model_plans] + [v for v in views]):
        model_plans = [dict(p, floor=_as_deck(p["floor"])) if p["floor"].get("building") == "기타" else p for p in model_plans]
        views = [_as_deck(v) if v.get("building") == "기타" and v.get("group") != "unit" else v for v in views]
    result = _finish(list(views), list(warnings))
    result["model"] = build_model(model_plans, table, site=not partial, raw=raw)
    result["levels"] = table
    result["unreadable"] = sorted(set(failed))
    result["layer_roles"] = layer_roles
    if partial:
        result["partial"] = True
    return result


def _write(path, result):
    """Atomic write, so a reader never sees half a file (the web job may read the partial one)."""
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False)
    os.replace(temporary, path)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
