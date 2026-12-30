"""Per-sheet drawing identity from CAD title blocks and PDF title-block text.

Identity sources, strongest first:
  1. CAD title-block cells located by the form's own labels (도면번호/DRAWING NO., 도면명, 축척).
     A form found in another file of the same upload is borrowed by name (xref forms).
  2. For a frame block without a readable form, a number cell learned from every insert
     carrying exactly one sheet number at the same insert-local position.
  3. A PDF page's sheet number at the document's dominant title-block text position.
  4. Page order between two such PDF numbers, only when the page count equals the CAD
     sheet count in between. This is marked inferred, never verified.
File names, drawing-index rows and body references never establish identity.
"""
from __future__ import annotations

import logging
import math
import os
import re
import subprocess
import tempfile
import unicodedata
from collections import Counter, defaultdict
from xml.etree import ElementTree as ET

NUMBER_RE = re.compile(r"^[A-Z]{1,3}\d{0,2}-\d{2,4}[A-Z]?$")  # S-111, S02-001, S1-511, A03-101
LABEL_PATTERNS = {
    "number": re.compile(r"도\s*면\s*번\s*호|DRAWING\s*N(?:O\b|O\.|UMBER)|DWG\.?\s*NO|SHEET\s*N(?:O\b|O\.|UMBER)", re.I),
    "title": re.compile(r"도\s*면\s*명|DRAWING\s*(?:TITLE|NAME)|SHEET\s*TITLE", re.I),
    "scale": re.compile(r"축\s*척|\bSCALE\b", re.I),
}
OTHER_LABEL = re.compile(
    r"작\s*성\s*일\s*자|\bDATE\b|승\s*인|APPROVED|검\s*토|CHECKED|설\s*계|DESIGNED|\bDRAWN\b|"
    r"공\s*사\s*명|\bPROJECT\b|비\s*고|\bREMARKS?\b|일\s*련\s*번\s*호|\bSERIAL\b", re.I)
MAX_TEXTS = 20000
MAX_INSERTS = 5000
MAX_BLOCK_TEXTS = 20000
MAX_OLE_TABLES = 60  # Excel objects read per drawing
MAX_DIMENSIONS = 5000
MAX_BLOCK_DEPTH = 8
INDEX_TITLE = re.compile(r"도면목록|DRAWINGINDEX|DRAWINGLIST|SHEETINDEX|SHEETLIST", re.I)
SCALE_LIKE = re.compile(r"^(?:NONE|N\.?S\.?|\d+\s*/\s*\d+|1\s*:\s*\d+|A\d\s*[:=].*)$", re.I)
MARK_RE = re.compile(r"^(?=.*[A-Z])(?=.*\d)[A-Z0-9][A-Z0-9\-]{0,11}$")
NOT_A_MARK = re.compile(r"^\d+-?U?H?D\d+$|^U?H?D\d+$|\d+X\d+|@|^\d+MM$|^B?\d+F(?:-B?\d+F)?$")
MAX_SHEET_MARKS = 400
LEARN_TOLERANCE = 4.0
MAX_LEARN_TEXTS = 2000
MAX_LEARN_CANDIDATES = 300
PDF_TOLERANCE = 8.0
logger = logging.getLogger(__name__)


def _norm(text):
    return unicodedata.normalize("NFKC", str(text or "")).strip()


def _compact(text):
    return re.sub(r"\s+", "", _norm(text)).casefold()


def _title_key(text):
    """Spacing, punctuation and the floor suffix are drafting style, not a different title."""
    return re.sub(r"[\s.,·・()\[\]~\-_:]|층", "", _norm(text)).casefold()


def _title_score(a, b):
    """2 same title, 1 one contains the other, 0 otherwise or missing."""
    a, b = _title_key(a), _title_key(b)
    if not a or not b:
        return 0
    return 2 if a == b else 1 if a in b or b in a else 0


def normalize_number(text):
    value = re.sub(r"\s+", "", _norm(text)).upper()
    return value if NUMBER_RE.match(value) else None


def natural_key(number):
    match = re.match(r"^([A-Z]+)-(\d+)([A-Z]?)$", number or "")
    return (match.group(1), int(match.group(2)), match.group(3)) if match else ("~", 0, number or "")


def number_prefix(number):
    return natural_key(number)[0]


def block_key(name):
    """A form's comparable name: no folder, no extension, no xref-dependent prefix."""
    value = _norm(name).replace("\\", "/").rsplit("/", 1)[-1]
    value = re.sub(r"\.(dwg|dxf)$", "", value, flags=re.I).split("|")[-1]
    return value.casefold()


def _default_decode(value):
    value = re.sub(r"\\U\+([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), value or "")
    try:
        from ezdxf.lldxf.encoding import decode_mif_to_unicode, has_mif_encoding
        return decode_mif_to_unicode(value) if has_mif_encoding(value) else value
    except Exception:
        return value


def _entity_text(entity, decode):
    kind = entity.dxftype()
    if kind == "MTEXT":
        raw = entity.plain_text()
    elif kind == "ATTDEF":
        raw = entity.dxf.get("prompt") or entity.dxf.get("tag") or ""
    else:
        raw = entity.dxf.get("text", "")
    return _norm(decode(raw))


def _height(entity):
    for key in ("height", "char_height"):
        value = entity.dxf.get(key) if entity.dxf.is_supported(key) else None
        if value:
            return float(value)
    return 1.0


def _turn(entity):
    """{"turn": degrees} of a text written along another direction than the sheet's own, else {}."""
    try:
        angle = entity.get_rotation() if entity.dxftype() == "MTEXT" else entity.dxf.get("rotation", 0)
        angle = round(float(angle or 0) % 360.0, 1)
    except Exception:
        return {}
    return {"turn": angle} if 1.0 < angle < 359.0 else {}


def _template(entities, decode, base):
    """Cells of a title-block form, from its own labels. None without a number label."""
    from ezdxf import bbox as ezbbox

    entities = list(entities)
    labels = []
    for entity in entities:
        if entity.dxftype() not in ("TEXT", "MTEXT", "ATTDEF"):
            continue
        text = _entity_text(entity, decode)
        kind = next((name for name, pattern in LABEL_PATTERNS.items() if pattern.search(text)), None)
        if kind is None and not OTHER_LABEL.search(text):
            continue
        point = entity.dxf.insert
        labels.append({"kind": kind or "other", "x": float(point.x) - base[0],
                       "y": float(point.y) - base[1], "h": _height(entity)})
    if [label["kind"] for label in labels].count("number") != 1:
        return None
    try:
        extents = ezbbox.extents(entities, fast=True)
        extent = [float(extents.extmin.x) - base[0], float(extents.extmin.y) - base[1],
                  float(extents.extmax.x) - base[0], float(extents.extmax.y) - base[1]]
    except Exception:
        return None
    if not all(math.isfinite(v) for v in extent):
        return None
    cells = {}
    for label in labels:
        kind = label["kind"]
        if kind == "other" or kind in cells:
            continue
        h = label["h"]
        below = [other["y"] + other["h"] for other in labels if other is not label
                 and other["y"] < label["y"] - 0.5 * h and abs(other["x"] - label["x"]) <= 6 * h]
        right = [other["x"] for other in labels if other is not label
                 and abs(other["y"] - label["y"]) <= h and other["x"] > label["x"] + h]
        cells[kind] = [label["x"] - 2 * h, max(below) if below else extent[1],
                       min(right) - 0.5 * h if right else extent[2], label["y"] + 1.5 * h]
    return {"cells": cells, "extent": extent}


def _block_texts(doc, name, decode, cache, depth=0):
    """Texts of one block definition in block coordinates, nested blocks included (cached by name)."""
    if name in cache:
        return cache[name]
    cache[name] = []  # a block that refers to itself stops here
    block = doc.blocks.get(name)
    if block is None or block.block_record.is_xref or depth > MAX_BLOCK_DEPTH:
        return []
    rows = []
    for entity in block:
        kind = entity.dxftype()
        if kind in ("TEXT", "MTEXT"):
            text = _entity_text(entity, decode)
            if text:
                point = entity.dxf.insert
                rows.append((float(point.x), float(point.y), float(point.z), text, _height(entity), entity.dxf.get("layer")))
        elif kind == "INSERT":
            rows.extend(_placed_texts(entity, _block_texts(doc, entity.dxf.name, decode, cache, depth + 1)))
            for attrib in entity.attribs:
                text = _entity_text(attrib, decode)
                if text:
                    point = attrib.dxf.insert
                    rows.append((float(point.x), float(point.y), float(point.z), text, _height(attrib), attrib.dxf.get("layer")))
        if len(rows) >= MAX_BLOCK_TEXTS:
            break
    cache[name] = rows
    return rows


def _placed_texts(insert, rows):
    """Block texts moved to where the insert puts them; layer 0 takes the insert's layer."""
    if not rows:
        return []
    matrix = insert.matrix44()
    scale = abs(float(insert.dxf.get("yscale", 1) or 1))
    layer = insert.dxf.get("layer")
    placed = []
    for x, y, z, text, height, own_layer in rows:
        point = matrix.transform((x, y, z))
        placed.append((float(point.x), float(point.y), float(point.z), text, height * scale,
                       layer if own_layer in (None, "0") else own_layer))
    return placed


def _xref_reference(insert, block, decode):
    """The file an xref insert names and its XCLIP window (drawing coordinates), when it has one:
    a sheet often inserts one site-wide xref per frame, each clipped to its own part."""
    found = {}
    try:
        path = decode(block.block.dxf.get("xref_path", "") or "")
        if path:
            found["xref_file"] = block_key(path)
    except Exception:
        pass
    try:
        from ezdxf import xclip
        clip = xclip.XClip(insert)
        if clip.has_clipping_path and clip.is_clipping_enabled:
            points = [(float(v.x), float(v.y)) for v in clip.get_wcs_clipping_path().vertices]
            if len(points) == 2:
                (ax, ay), (bx, by) = points
                points = [(ax, ay), (bx, ay), (bx, by), (ax, by)]
            if len(points) >= 3:
                found["clip"] = points
                found["clip_inverted"] = bool(getattr(clip, "is_inverted_clip", False))
    except Exception:
        pass
    return found


def _point_in(polygon, x, y):
    hit, j = False, len(polygon) - 1
    for i, (xi, yi) in enumerate(polygon):
        xj, yj = polygon[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            hit = not hit
        j = i
    return hit


def _xref_files(evidence_by_file):
    """{comparable name: file} of the drawings that can stand in for an xref insert."""
    return {block_key(name): name for name in evidence_by_file}


def file_geometry(file, evidence_by_file, names=None):
    """Member lines of one drawing with those of the xrefs it inserts (placed and clipped as drawn):
    plan sets often keep the whole framing in one xref and give each sheet only the labels. A
    family the drawing draws itself is never taken from an xref as well."""
    evidence = evidence_by_file.get(file) or {}
    own = evidence.get("geometry") or {}
    segments, paths = list(own.get("segments") or []), list(own.get("paths") or [])
    names = names if names is not None else _xref_files(evidence_by_file)
    own_families = {s[4] for s in segments}
    added = False
    for insert in evidence.get("inserts") or []:
        if not insert.get("xref"):
            continue
        source = names.get(insert.get("xref_file") or "") or names.get(insert.get("name") or "")
        if not source or source == file:
            continue
        other = evidence_by_file.get(source) or {}
        geometry = other.get("geometry") or {}
        if not geometry.get("segments"):
            continue
        bx, by = (other.get("base") or (0.0, 0.0))[:2]
        angle = math.radians(insert.get("rotation") or 0.0)
        cos, sin = math.cos(angle), math.sin(angle)
        sx, sy = insert.get("sx") or 1.0, insert.get("sy") or insert.get("sx") or 1.0
        ix, iy = insert["x"], insert["y"]
        clip, inverted = insert.get("clip"), bool(insert.get("clip_inverted"))

        def place(x, y):
            x, y = (x - bx) * sx, (y - by) * sy
            return ix + x * cos - y * sin, iy + x * sin + y * cos

        def kept(x, y):
            return not clip or _point_in(clip, x, y) != inverted

        for ax, ay, cx, cy, family in geometry["segments"]:
            if family in own_families:
                continue
            (px, py), (qx, qy) = place(ax, ay), place(cx, cy)
            if kept((px + qx) / 2, (py + qy) / 2):
                segments.append((px, py, qx, qy, family))
                added = True
        for family, points in geometry.get("paths") or []:
            if family in own_families:
                continue
            moved = [place(x, y) for x, y in points]
            if any(kept(x, y) for x, y in moved):
                paths.append((family, moved))
    if not added:
        return own
    return {"segments": segments, "paths": paths, "truncated": bool(own.get("truncated"))}


def extract_sheet_evidence(doc, decode=None, source_member_sha=None):
    """Compact title-block evidence of one drawing; resolved across files later.

    `texts` (model space and insert attributes) identify sheets. `block_texts` are texts drawn
    inside ordinary blocks (pasted content, labels kept in blocks); they are member evidence
    only, never title-block identity. Xrefs and title-block forms are not opened.
    """
    decode = decode or _default_decode
    base = tuple(doc.header.get("$INSBASE", (0, 0, 0)))[:2]
    msp = doc.modelspace()
    templates, form_blocks = [], set()
    for block in doc.blocks:
        if block.name.startswith("*") or block.block_record.is_xref:
            continue
        point = block.block.dxf.base_point
        template = _template(block, decode, (float(point.x), float(point.y)))
        if template:
            templates.append(dict(template, name=block_key(block.name)))
            form_blocks.add(block.name)
    from . import quantity_ole_tables

    inserts, texts, block_texts, cache, dimensions = [], [], [], {}, []
    ole = {"read": 0, "unread": 0}
    for entity in msp:
        kind = entity.dxftype()
        if kind == "INSERT" and len(inserts) < MAX_INSERTS:
            block = doc.blocks.get(entity.dxf.name)
            inserts.append({"name": block_key(decode(entity.dxf.name)), "raw_name": decode(entity.dxf.name),
                            "xref": bool(block is not None and block.block_record.is_xref),
                            "handle": entity.dxf.get("handle"),
                            "x": float(entity.dxf.insert.x), "y": float(entity.dxf.insert.y),
                            "sx": float(entity.dxf.get("xscale", 1) or 1), "sy": float(entity.dxf.get("yscale", 1) or 1),
                            "rotation": float(entity.dxf.get("rotation", 0) or 0)})
            if inserts[-1]["xref"]:
                inserts[-1].update(_xref_reference(entity, block, decode))
            for attrib in entity.attribs:
                if len(texts) < MAX_TEXTS:
                    texts.append({"text": _entity_text(attrib, decode), "x": float(attrib.dxf.insert.x),
                                  "y": float(attrib.dxf.insert.y), "h": _height(attrib),
                                  "layer": attrib.dxf.get("layer"), "handle": attrib.dxf.get("handle")})
            if (block is not None and not block.block_record.is_xref and entity.dxf.name not in form_blocks
                    and len(block_texts) < MAX_BLOCK_TEXTS):
                try:
                    placed = _placed_texts(entity, _block_texts(doc, entity.dxf.name, decode, cache))
                except Exception:
                    placed = []
                for x, y, _z, text, height, layer in placed[:MAX_BLOCK_TEXTS - len(block_texts)]:
                    block_texts.append({"text": text, "x": x, "y": y, "h": height, "layer": layer,
                                        "insert": entity.dxf.get("handle")})
        elif kind in ("TEXT", "MTEXT") and len(texts) < MAX_TEXTS:
            text = _entity_text(entity, decode)
            if text:
                texts.append({"text": text, "x": float(entity.dxf.insert.x), "y": float(entity.dxf.insert.y),
                              "h": _height(entity), "layer": entity.dxf.get("layer"), "handle": entity.dxf.get("handle"),
                              **_turn(entity)})
        elif kind == "DIMENSION" and len(dimensions) < MAX_DIMENSIONS:
            found = _dimension(entity)
            if found:
                dimensions.append(found)
        elif kind == "OLE2FRAME" and len(block_texts) < MAX_BLOCK_TEXTS and ole["read"] + ole["unread"] < MAX_OLE_TABLES:
            # a schedule pasted as an Excel object: its cells, laid out where the drawing shows
            # them, are member evidence like texts inside blocks (never title-block identity)
            try:
                cells = quantity_ole_tables.entity_texts(entity)
            except quantity_ole_tables.Unreadable as exc:
                ole["unread"] += 1
                logger.info("quantity_ole_table_unread handle=%s reason=%s", entity.dxf.get("handle"), str(exc)[:120])
                cells = []
            except Exception as exc:  # tables are extra evidence; identity must not depend on them
                ole["unread"] += 1
                logger.warning("quantity_ole_table_failed handle=%s error=%s", entity.dxf.get("handle"), str(exc)[:200])
                cells = []
            if cells:
                ole["read"] += 1
                block_texts.extend(cells[:MAX_BLOCK_TEXTS - len(block_texts)])
    from . import quantity_geometry
    try:
        geometry = quantity_geometry.collect_segments(doc, skip_blocks=form_blocks)
    except Exception as exc:  # member lengths are extra evidence; identity must not depend on them
        logger.warning("quantity_geometry_collect_failed error=%s", str(exc)[:200])
        geometry = {"segments": [], "paths": [], "truncated": False}
    return {"version": 2, "source_member_sha": source_member_sha, "base": [float(base[0]), float(base[1])],
            "self_template": _template(msp, decode, base), "templates": templates,
            "inserts": inserts, "texts": texts, "block_texts": block_texts, "geometry": geometry,
            "dimensions": dimensions, "ole_tables": ole,
            "truncated": len(inserts) >= MAX_INSERTS or len(texts) >= MAX_TEXTS,
            "block_texts_truncated": len(block_texts) >= MAX_BLOCK_TEXTS}


def _to_local(insert, x, y):
    dx, dy = x - insert["x"], y - insert["y"]
    angle = -math.radians(insert["rotation"])
    sx = insert["sx"] or 1.0
    sy = insert["sy"] or sx
    return ((dx * math.cos(angle) - dy * math.sin(angle)) / sx, (dx * math.sin(angle) + dy * math.cos(angle)) / sy)


def _to_world(insert, x, y):
    angle = math.radians(insert["rotation"])
    x, y = x * insert["sx"], y * insert["sy"]
    return (insert["x"] + x * math.cos(angle) - y * math.sin(angle), insert["y"] + x * math.sin(angle) + y * math.cos(angle))


def _inside(cell, point):
    return cell[0] <= point[0] <= cell[2] and cell[1] <= point[1] <= cell[3]


def _learn_number_cell(inserts, number_texts):
    """One number per insert at one shared local position, or nothing."""
    number_texts = number_texts[:MAX_LEARN_TEXTS]  # bounded work on unusually dense drawings
    local = [[(_to_local(insert, t["x"], t["y"]), t) for t in number_texts] for insert in inserts]
    candidates = [pair for row in local[:3] for pair in row][:MAX_LEARN_CANDIDATES]
    for candidate, _text in candidates:
        hits = [[t for point, t in row if math.dist(point, candidate) <= LEARN_TOLERANCE] for row in local]
        if all(len(row_hits) <= 1 for row_hits in hits) and sum(len(row_hits) for row_hits in hits) >= max(2, math.ceil(0.8 * len(inserts))):
            return candidate
    return None


def _cells_for_learned(point, library):
    for template in library:
        number_cell = template["cells"].get("number")
        if number_cell and _inside(number_cell, point):
            return template, "learned_number_cell"
    margin = LEARN_TOLERANCE
    return {"cells": {"number": [point[0] - margin, point[1] - margin, point[0] + margin, point[1] + margin]},
            "extent": None}, "learned_number_cell"


def _sheet(file, evidence, insert, template, method, texts):
    cells = template["cells"]
    found = defaultdict(list)
    for text in texts:
        point = _to_local(insert, text["x"], text["y"])
        for field, cell in cells.items():
            if _inside(cell, point):
                found[field].append((point, text))
    numbers = []
    for _point, text in found.get("number", []):
        number = normalize_number(text["text"])
        if number and number not in numbers:
            numbers.append(number)

    def joined(field):
        rows = sorted(found.get(field, []), key=lambda pair: (-round(pair[0][1], 1), pair[0][0]))
        values = [text["text"] for _point, text in rows if text["text"] and not normalize_number(text["text"])]
        return " ".join(values) or None

    title = joined("title") if "title" in cells else None
    status = ("conflict" if len(numbers) > 1 else "identified" if numbers and title
              else "number_only" if numbers else "title_only" if title else "unidentified")
    frame_bbox = None
    if template.get("extent"):
        x0, y0, x1, y1 = template["extent"]
        corners = [_to_world(insert, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        frame_bbox = [min(c[0] for c in corners), min(c[1] for c in corners),
                      max(c[0] for c in corners), max(c[1] for c in corners)]
    used = {text["handle"] for pairs in found.values() for _point, text in pairs if text.get("handle")}
    return {"file": file, "source_member_sha": evidence.get("source_member_sha"),
            "frame_handle": insert.get("handle"), "frame_block": insert.get("raw_name"),
            "method": method, "drawing_number": numbers[0] if len(numbers) == 1 else None,
            "number_candidates": numbers, "drawing_title": title,
            "scale": joined("scale") if "scale" in cells else None,
            "identity_status": status, "frame_bbox": frame_bbox, "text_handles": sorted(used)}


def normalize_mark(text):
    value = re.sub(r"\s+", "", _norm(text)).upper()
    if not MARK_RE.match(value) or NOT_A_MARK.search(value) or normalize_number(value):
        return None
    return value


def _dimension(entity):
    """A linear dimension as {value, x, y, axis}: where its number sits, and "x" when it measures
    across (a column section's width) or "y" when it measures up (its depth)."""
    try:
        value = entity.dxf.get("actual_measurement")
        if value is None:
            value = entity.get_measurement()
        value = float(getattr(value, "magnitude", value))
        a, b = entity.dxf.get("defpoint2"), entity.dxf.get("defpoint3")
        middle = entity.dxf.get("text_midpoint")
    except Exception:
        return None
    if a is None or b is None or not value > 0:
        return None
    if middle is None:
        middle = ((a.x + b.x) / 2, (a.y + b.y) / 2)
    angle = float(entity.dxf.get("angle", 0) or 0) % 180.0
    if entity.dxf.get("dimtype", 0) & 7 == 1:  # aligned: measured along its own points
        angle = math.degrees(math.atan2(b.y - a.y, b.x - a.x)) % 180.0
    axis = "x" if min(angle, 180.0 - angle) < 10 else "y" if abs(angle - 90.0) < 10 else None
    if axis is None:
        return None
    line = entity.dxf.get("defpoint")
    ends = sorted((a.y, b.y) if axis == "y" else (a.x, b.x))
    return {"value": round(value, 1), "x": float(middle[0]), "y": float(middle[1]), "axis": axis,
            "ends": [round(float(v), 1) for v in ends],  # from where to where it measures
            "at": round(float((line.x if axis == "y" else line.y) if line is not None else (middle[0] if axis == "y" else middle[1])), 1)}


FRAME_MARGIN = 0.02  # tables and notes drawn a little past the form's border still belong to its sheet


def _box_distance(box, x, y):
    x0, y0, x1, y1 = box
    return math.hypot(max(x0 - x, 0.0, x - x1), max(y0 - y, 0.0, y - y1))


def _in_frame(sheet, others, x, y):
    """Inside the frame, or just past its border and nearer to it than to any other frame."""
    box = sheet["frame_bbox"]
    gap = _box_distance(box, x, y)
    if gap == 0:
        return True
    reach = FRAME_MARGIN * max(box[2] - box[0], box[3] - box[1])
    if gap > reach:
        return False
    return all(_box_distance(other["frame_bbox"], x, y) > gap for other in others or ()
               if other is not sheet and other.get("frame_bbox"))


def frame_dimensions(sheet, evidence, others=()):
    """Dimensions whose number sits inside one frame (or just past its border, see frame_texts)."""
    if not sheet.get("frame_bbox"):
        return []
    return [d for d in evidence.get("dimensions") or [] if _in_frame(sheet, others, d["x"], d["y"])]


def frame_texts(sheet, evidence, others=()):
    """Texts inside one frame, model space and block contents, without its own title-block values.
    With ``others`` (the file's other frames), texts just past the border that no other frame is
    nearer to count too: a schedule's first column often starts a little left of the form."""
    if not sheet.get("frame_bbox"):
        return []
    own = set(sheet.get("text_handles") or [])
    rows = [dict(text, source="model_space") for text in evidence.get("texts", [])
            if _in_frame(sheet, others, text["x"], text["y"]) and text.get("handle") not in own]
    rows += [dict(text, source="block") for text in evidence.get("block_texts", [])
             if _in_frame(sheet, others, text["x"], text["y"])]
    return rows


PLAIN_LABEL_LAYER = re.compile(r"^0?$|TEXT|TXT|TEX|NAME|MARK|TAG", re.I)


def plain_label_layer(layer):
    """A layer that says nothing of the member ("0", "TEXT", "D 0 TEXT"): a mark written on it is
    read by what the schedules define it as."""
    return bool(PLAIN_LABEL_LAYER.search(str(layer or "").strip()))


SPLIT_PIECE = re.compile(r"^-?[A-Z0-9]{1,3}$")
SPLIT_LETTERS = re.compile(r"^[A-Z]{1,3}$")


def join_split_marks(texts):
    """Marks typed as separate texts side by side ("B" "G" "1A" → "BG1A", "1r" "G" "1" → "1RG1"):
    some schedules write the level prefix, the member letters and the number in their own text
    sizes. Pieces on one baseline, each starting within one letter of the end of the one before,
    join when they read [prefix] letters number and the whole is a mark; everything else is kept."""
    pieces = []
    for index, text in enumerate(texts):
        key = re.sub(r"\s+", "", _norm(text.get("text"))).upper()
        if SPLIT_PIECE.match(key) and text.get("h"):
            pieces.append((index, key))
    if len(pieces) < 2:
        return texts
    pieces.sort(key=lambda item: (texts[item[0]]["y"], texts[item[0]]["x"]))
    rows, current = [], []
    for item in pieces:
        text = texts[item[0]]
        if current and abs(text["y"] - texts[current[-1][0]]["y"]) > 0.3 * max(text["h"], texts[current[-1][0]]["h"]):
            rows.append(current)
            current = []
        current.append(item)
    if current:
        rows.append(current)
    joined, used = [], set()
    for row in rows:
        row.sort(key=lambda item: texts[item[0]]["x"])
        chains, chain = [], [row[0]]
        for item in row[1:]:
            last, text = texts[chain[-1][0]], texts[item[0]]
            end = last["x"] + 0.75 * last["h"] * len(chain[-1][1])
            if 0 < text["x"] - last["x"] and text["x"] - end <= 0.9 * max(last["h"], text["h"]):
                chain.append(item)
            else:
                chains.append(chain)
                chain = [item]
        chains.append(chain)
        for chain in chains:
            keys = [key for _i, key in chain]
            for start in range(len(keys)):
                for stop in (start + 3, start + 2):
                    part = keys[start:stop]
                    if stop > len(keys) or len(part) < 2:
                        continue
                    letters = 1 if len(part) == 3 else 0
                    if not (SPLIT_LETTERS.match(part[letters]) and part[-1][:1].isdigit()):
                        continue
                    mark = normalize_mark("".join(part))
                    indexes = [i for i, _k in chain[start:stop]]
                    if mark and not used.intersection(indexes):
                        first, letter, last = texts[indexes[0]], texts[indexes[letters]], texts[indexes[-1]]
                        height = max(texts[i]["h"] for i in indexes)
                        middle = (first["x"] + last["x"] + 0.75 * last["h"] * len(part[-1])) / 2
                        # placed so its middle is where the pieces' middle was: tables pair marks by x
                        joined.append(dict(letter, text=mark, x=middle - 0.375 * height * len(mark), y=first["y"],
                                           h=height, joined=len(indexes)))
                        used.update(indexes)
    if not joined:
        return texts
    return [text for index, text in enumerate(texts) if index not in used] + joined


def sheet_marks(sheet, evidence, texts=None):
    """Member-mark labels inside one frame, counted per layer (title block excluded).

    Labels kept inside pasted blocks count too; `in_blocks` says how many came from blocks.
    """
    counts, in_blocks = defaultdict(Counter), Counter()
    for text in frame_texts(sheet, evidence) if texts is None else texts:
        mark = normalize_mark(text["text"])
        if mark:
            counts[mark][text.get("layer") or ""] += 1
            if text.get("source") == "block":
                in_blocks[mark] += 1
    rows = [{"mark": mark, "count": sum(layers.values()), "layers": dict(layers), "in_blocks": in_blocks[mark]}
            for mark, layers in counts.items()]
    rows.sort(key=lambda row: (-row["count"], row["mark"]))
    return rows[:MAX_SHEET_MARKS]


def schedule_families(sheets):
    """{mark: "walls" | "beams"} of the marks the schedule tables define as one of them: labels
    drawn on a plain layer (inside a block of marks on layer 0) are read by what their schedule says."""
    found = {}
    for rows in sheets.values():
        for sheet in rows:
            for table in sheet.get("tables") or []:
                if table.get("category") in ("walls", "beams") and table.get("mark"):
                    found.setdefault(table["mark"], set()).add(table["category"])
    return {mark: next(iter(kinds)) for mark, kinds in found.items() if len(kinds) == 1}


CAPTION_REFERENCE = re.compile(r"참\s*조|참\s*고|REFER|SEE\s", re.I)
CAPTION_PLAN = re.compile(r"평면도|주심도")
CAPTION_TITLE_SHARE = 0.4  # a plan caption is set in type at least this share of the title block's


def plan_captions(sheet, evidence, texts):
    """Captions of the plans drawn in one floor-plan frame ("101동 지하1층 구조평면도"): plan titles
    naming floors, in type at least CAPTION_TITLE_SHARE of the title block's, notes referring to
    another plan left out. [{"text", "x" (middle), "y", "h", "levels"}]."""
    from .quantity_member_links import parse_sheet_scope
    if parse_sheet_scope(sheet.get("drawing_title"))["kind"] != "floor_plan" and not sheet.get("plans_title"):
        return []
    own = set(sheet.get("text_handles") or [])
    title_h = max((t.get("h") or 0 for t in evidence.get("texts", []) if t.get("handle") in own), default=0)
    found, seen = [], set()
    for text in texts:
        value = re.sub(r"\s+", " ", _norm(text.get("text"))).strip()
        height = float(text.get("h") or 0)
        if not CAPTION_PLAN.search(value) or CAPTION_REFERENCE.search(value) or height < CAPTION_TITLE_SHARE * title_h:
            continue
        levels = parse_sheet_scope(value)["levels"]
        key = (value, round(float(text["x"])), round(float(text["y"])))
        if not levels or key in seen:
            continue
        seen.add(key)
        found.append({"text": value, "x": float(text["x"]) + len(value) * 0.4 * height, "y": float(text["y"]),
                      "h": height, "levels": tuple(levels)})
    return found


def _caption_bands(captions, frame, below):
    """One box per caption: the plan over it (``below``: captions under their drawings) up to the
    next caption over it, or under it down to the next caption under it; captions side by side
    share the width at the midpoints between them."""
    tall = 3.0 * max([c["h"] for c in captions] + [1.0])
    boxes = []
    for caption in captions:
        row = sorted((c for c in captions if abs(c["y"] - caption["y"]) <= tall), key=lambda c: c["x"])
        at = next(i for i, c in enumerate(row) if c is caption)
        left = (row[at - 1]["x"] + caption["x"]) / 2.0 if at > 0 else frame[0]
        right = (caption["x"] + row[at + 1]["x"]) / 2.0 if at + 1 < len(row) else frame[2]
        pad = 2.0 * (caption["h"] or 1.0)
        if below:
            over = [c["y"] for c in captions if c["y"] > caption["y"] + tall and left <= c["x"] <= right]
            boxes.append([left, caption["y"] - pad, right, (min(over) - pad) if over else frame[3]])
        else:
            under = [c["y"] for c in captions if c["y"] < caption["y"] - tall and left <= c["x"] <= right]
            boxes.append([left, (max(under) + pad) if under else frame[1], right, caption["y"] + pad])
    return boxes


def plan_parts(sheet, evidence, texts):
    """Parts of a frame drawing plans of different floors under their own captions (a basement
    plan over the ground floor's, the second floor beside the typical floor): [{"frame_bbox",
    "drawing_title", "texts"}], [] when the frame draws one floor. Captions sit under their
    drawings on most sheets, over them on some: the side keeping more member marks in the parts
    is the sheet's."""
    captions = plan_captions(sheet, evidence, texts)
    if len({c["levels"] for c in captions}) < 2 or not sheet.get("frame_bbox"):
        return []
    marks = [t for t in texts if normalize_mark(t.get("text"))]
    best = None
    for below in (True, False):
        boxes = _caption_bands(captions, sheet["frame_bbox"], below)
        kept = sum(1 for t in marks if any(b[0] <= t["x"] <= b[2] and b[1] <= t["y"] <= b[3] for b in boxes))
        if best is None or kept > best[0]:
            best = (kept, boxes)
    building = re.search(r"\d{2,4}\s*동", _norm(sheet.get("drawing_title") or ""))
    parts = []
    for caption, box in zip(captions, best[1]):
        title = caption["text"]
        if building and not re.search(r"\d{2,4}\s*동", title):
            title = re.sub(r"\s+", "", building.group(0)) + " " + title
        inside = [t for t in texts if box[0] <= t["x"] <= box[2] and box[1] <= t["y"] <= box[3]]
        parts.append({"frame_bbox": [round(v, 3) for v in box], "drawing_title": title, "texts": inside})
    return parts


def attach_sheet_identity(parsed, evidence_by_file):
    """Store per-file sheets (with mark labels, tables and notes) and index rows on the parse result.
    A frame drawing plans of several floors under their own captions also gets ``parts``: one
    sheet per caption with its own marks, measures and levels (the frame itself stays whole for
    the sheet registry)."""
    from . import quantity_geometry, quantity_levels, quantity_schedules

    sheets = resolve_cad_sheets(evidence_by_file)
    frame_text = {}
    for file, rows in sheets.items():
        for sheet in rows:
            texts = frame_text[id(sheet)] = join_split_marks(frame_texts(sheet, evidence_by_file[file], rows))
            sheet["marks"] = sheet_marks(sheet, evidence_by_file[file], texts)
            try:
                sheet.update(quantity_schedules.read_sheet_content(texts, sheet.get("drawing_title"),
                                                                   frame_dimensions(sheet, evidence_by_file[file], rows)))
            except Exception as exc:  # tables are extra evidence; identity must not depend on them
                logger.warning("quantity_sheet_content_failed file=%s error=%s", file, str(exc)[:200])
                sheet.update(tables=[], notes=[], specs=[])
            try:
                parts = plan_parts(sheet, evidence_by_file[file], texts)
            except Exception as exc:  # a frame left whole only loses the floor split
                logger.warning("quantity_plan_parts_failed file=%s error=%s", file, str(exc)[:200])
                parts = []
            if parts:
                sheet["parts"] = []
                for part in parts:
                    piece = {k: v for k, v in sheet.items() if k not in ("marks", "tables", "parts", "geometry", "levels")}
                    piece.update(frame_bbox=part["frame_bbox"], drawing_title=part["drawing_title"],
                                 split_from=sheet.get("drawing_title"), tables=[])
                    piece["marks"] = sheet_marks(piece, evidence_by_file[file], part["texts"])
                    frame_text[id(piece)] = part["texts"]
                    sheet["parts"].append(piece)
    hints = schedule_families(sheets)
    names = _xref_files(evidence_by_file)
    for file, rows in sheets.items():
        try:
            geometry = file_geometry(file, evidence_by_file, names)
        except Exception as exc:
            logger.warning("quantity_xref_geometry_failed file=%s error=%s", file, str(exc)[:200])
            geometry = evidence_by_file[file].get("geometry")
        for sheet in [s for row in rows for s in [row] + list(row.get("parts") or [])]:
            texts = frame_text[id(sheet)]
            try:
                measured = quantity_geometry.measure_sheet(sheet, geometry, texts, normalize_mark, hints)
            except Exception as exc:
                logger.warning("quantity_geometry_measure_failed file=%s error=%s", file, str(exc)[:200])
                measured = None
            if measured:
                sheet["geometry"] = measured
            try:
                levels = quantity_levels.read_sheet_levels(texts)
            except Exception as exc:
                logger.warning("quantity_levels_read_failed file=%s error=%s", file, str(exc)[:200])
                levels = None
            if levels:
                sheet["levels"] = levels
    for file in evidence_by_file:
        if isinstance(parsed.get(file), dict):
            parsed[file]["sheets"] = sheets.get(file, [])
    for entry in parse_drawing_index(sheets, evidence_by_file):
        target = parsed.get(entry["index_file"])
        if isinstance(target, dict):
            target.setdefault("index_entries", []).append(entry)
    return parsed


def resolve_cad_sheets(evidence_by_file):
    """{file: [sheet, ...]} for every drawing; forms are shared within the upload."""
    library, by_name = [], {}
    for file, evidence in evidence_by_file.items():
        if evidence.get("self_template"):
            template = dict(evidence["self_template"], name=block_key(file))
            library.append(template)
            by_name.setdefault(template["name"], template)
        for template in evidence.get("templates", []):
            library.append(template)
            by_name.setdefault(template["name"], template)
    result = {}
    for file, evidence in evidence_by_file.items():
        texts = evidence.get("texts", [])
        groups = defaultdict(list)
        for insert in evidence.get("inserts", []):
            groups[insert["name"]].append(insert)
        rows, claimed = [], set()
        for name, inserts in groups.items():
            template = by_name.get(name)
            if not template:
                continue
            for insert in inserts:
                row = _sheet(file, evidence, insert, template, "template_labels", texts)
                claimed.update(row["text_handles"])
                rows.append(row)
        unknown = sorted((name for name in groups if name not in by_name and len(groups[name]) <= 200),
                         key=lambda name: (-len(groups[name]), name))
        for name in unknown:
            number_texts = [t for t in texts if normalize_number(t["text"]) and t.get("handle") not in claimed]
            if not number_texts:
                break
            point = _learn_number_cell(groups[name], number_texts)
            if point is None:
                continue
            template, method = _cells_for_learned(point, library)
            available = [t for t in texts if t.get("handle") not in claimed]
            for insert in groups[name]:
                row = _sheet(file, evidence, insert, template, method, available)
                claimed.update(row["text_handles"])
                rows.append(row)
        _complete_frames(rows, evidence, texts)
        rows = _drop_nested_frames(rows)
        if not rows:
            rows = _fallback_rows(file, evidence, texts, groups)
        _prefer_floor_titles(rows, texts)
        _name_one_storey(rows, texts)
        rows.sort(key=lambda row: (natural_key(row["drawing_number"]), row["frame_bbox"] or [0, 0]))
        result[file] = rows
    return result


NESTED_SHARE = 0.3  # a guessed frame this much inside a form's frame is a block within that sheet


def _overlap(a, b):
    return max(min(a[2], b[2]) - max(a[0], b[0]), 0.0) * max(min(a[3], b[3]) - max(a[1], b[1]), 0.0)


def _drop_nested_frames(rows):
    """Frames guessed from a repeated block (not a known form) lying mostly inside a frame placed
    from a known form: a block repeated within the sheets (a key plan's box, a level note), whose
    'title' is a caption of the sheet's own drawings and 'number' a nearby note ("FSL-50")."""
    known = [r["frame_bbox"] for r in rows if r.get("method") == "template_labels" and r.get("frame_bbox")]
    if not known:
        return rows
    kept = []
    for row in rows:
        box = row.get("frame_bbox")
        if row.get("method") != "template_labels" and box:
            area = (box[2] - box[0]) * (box[3] - box[1])
            if area > 0 and any(_overlap(box, other) >= NESTED_SHARE * area for other in known):
                continue
        kept.append(row)
    return kept


FLOOR_WORDS = re.compile(r"\d+\s*층|지하|지상|지붕|옥탑|기초|기준층|PIT|피트", re.I)


def _prefer_floor_titles(rows, texts):
    """A title-block name without a floor ("101동 바닥 구조 평면도 1", a sheet's running name) gives way
    to the drawing's own caption inside the frame that names the floor ("101동 3~25층 바닥 구조 평면도")."""
    for row in rows:
        title, box = row.get("drawing_title") or "", row.get("frame_bbox")
        if not box or "평면도" not in re.sub(r"\s+", "", title) or FLOOR_WORDS.search(title):
            continue
        own = [t for t in texts if re.sub(r"\s+", " ", t.get("text") or "").strip() == title]
        height = max((t.get("h") or 0 for t in own), default=0)
        x0, y0, x1, y1 = box
        captions = [t for t in texts if x0 <= t["x"] <= x1 and y0 <= t["y"] <= y1 and t.get("text")
                    and FLOOR_WORDS.search(t["text"]) and "평면도" in re.sub(r"\s+", "", t["text"])
                    and (t.get("h") or 0) >= 0.4 * height]  # a list of sheets in small type is not a caption
        if captions:
            best = max(captions, key=lambda t: (t.get("h") or 0, len(t["text"])))
            row["sheet_title"] = title
            row["drawing_title"] = re.sub(r"\s+", " ", best["text"]).strip()


ONE_STOREY_COLUMNS = re.compile(r"주심도|기둥배치도|기둥위치도|벽체부호도")
ONE_STOREY_FRAMING = re.compile(r"구조평면도|구조평면$|바닥구조평면도")


def _name_one_storey(rows, texts):
    """The sheet of a one-storey building names no floor: "203동 주심도" (its columns and walls) and
    "203동 구조평면도" (the beams and slab over them) share a frame. The two captions get the floors
    they stand for, 1층 and 지붕층, so the sheet reads like any other with two plans; ``said`` keeps
    the words of the drawing and ``plans_title`` names the frame's plans."""
    for row in rows:
        title, box = row.get("drawing_title") or "", row.get("frame_bbox")
        if not box or FLOOR_WORDS.search(title) or not ONE_STOREY_COLUMNS.search(re.sub(r"\s+", "", title)):
            continue
        own = set(row.get("text_handles") or [])
        height = max((t.get("h") or 0 for t in texts if t.get("handle") in own), default=0)
        columns, framing, other = [], [], False
        for text in texts:
            value = re.sub(r"\s+", "", _norm(text.get("said") or text.get("text")))  # the same answer when read again
            if (not (box[0] <= text["x"] <= box[2] and box[1] <= text["y"] <= box[3]) or text.get("handle") in own
                    or len(value) > 40 or CAPTION_REFERENCE.search(value) or (text.get("h") or 0) < CAPTION_TITLE_SHARE * height):
                continue
            if not (ONE_STOREY_COLUMNS.search(value) or "평면도" in value or ONE_STOREY_FRAMING.search(value)):
                continue
            if FLOOR_WORDS.search(value):
                other = True
            elif ONE_STOREY_COLUMNS.search(value) and not ONE_STOREY_FRAMING.search(value):
                columns.append(text)
            elif ONE_STOREY_FRAMING.search(value) and not ONE_STOREY_COLUMNS.search(value):
                framing.append(text)
        if other or len(columns) != 1 or len(framing) != 1:
            continue
        building = re.search(r"\d{2,4}\s*동", _norm(title))
        name = re.sub(r"\s+", "", building.group(0)) + " " if building else ""
        for text, floor in ((columns[0], "1층"), (framing[0], "지붕층")):
            text.update(said=text.get("said") or text.get("text"), text=f"{name}{floor} 구조평면도")
        row["plans_title"] = f"{name}1층 구조평면도, 지붕층 구조평면도"
        row["with_tables"] = "일람" in title  # its schedules share the frame: not everything drawn is a plan


TITLE_TEXT = re.compile(r"평면도|단면도|입면도|일람표|상세도|배근도|계획도|구조도|목록|리스트|"
                        r"PLAN|SECTION|ELEVATION|SCHEDULE|DETAIL", re.I)
A_SERIES = 1 / math.sqrt(2)
FORM_NAME = re.compile(r"FORM|도곽|FRAME|TITLE|SHEET|양식|도면틀|BORDER", re.I)


def _spacing(values):
    values = sorted({round(v) for v in values})
    gaps = [b - a for a, b in zip(values, values[1:]) if b - a > 100]
    return min(gaps) if gaps else None


def _fallback_rows(file, evidence, texts, groups):
    """Sheets when neither a form nor a number cell was found (the form xref is missing and the
    numbers were inside it): frames from a repeated form-named insert, else the whole drawing as
    one sheet. Titles are the largest title-like texts; numbers only when one sits in the frame."""
    titles = [t for t in texts if TITLE_TEXT.search(t.get("text") or "")]
    if not titles:
        return []

    def row_for(box, handle, block, method):
        inside = [t for t in titles if box[0] <= t["x"] <= box[2] and box[1] <= t["y"] <= box[3]]
        if not inside:
            return None
        top = max(inside, key=lambda t: (t.get("h") or 0, len(t["text"])))
        numbers = []
        for text in texts:
            number = normalize_number(text.get("text"))
            if number and box[0] <= text["x"] <= box[2] and box[1] <= text["y"] <= box[3] and number not in numbers:
                numbers.append(number)
        return {"file": file, "source_member_sha": evidence.get("source_member_sha"), "frame_handle": handle,
                "frame_block": block, "method": method, "drawing_number": numbers[0] if len(numbers) == 1 else None,
                "number_candidates": numbers, "drawing_title": re.sub(r"\s+", " ", top["text"]).strip(), "scale": None,
                "identity_status": "identified" if len(numbers) == 1 else "title_only", "frame_bbox": [round(v, 3) for v in box],
                "text_handles": [top.get("handle")] if top.get("handle") else []}

    candidates = [inserts for name, inserts in groups.items()
                  if len(inserts) >= 2 and FORM_NAME.search(inserts[0].get("raw_name") or name or "")]
    best = []
    for inserts in candidates:
        dx, dy = _spacing(i["x"] for i in inserts), _spacing(i["y"] for i in inserts)
        if dx and not dy:
            dy = dx * A_SERIES
        elif dy and not dx:
            dx = dy / A_SERIES
        if not dx:
            continue
        for ox, oy in ((0, 0), (-1, 0), (0, -1), (-1, -1)):
            made = [row_for([i["x"] + ox * dx, i["y"] + oy * dy, i["x"] + (ox + 1) * dx, i["y"] + (oy + 1) * dy],
                            i.get("handle"), i.get("raw_name"), "form_repeat_spacing") for i in inserts]
            made = [r for r in made if r]
            if len(made) > len(best):
                best = made
    if best:
        return best
    whole = row_for([-1e12, -1e12, 1e12, 1e12], None, None, "whole_drawing")
    return [whole] if whole else []


def _complete_frames(rows, evidence, texts):
    """Frames without a known form: the form is repeated once per sheet, so its size is the
    spacing between copies (A-series proportion when there is one row), placed so that each frame
    holds a drawing title; a missing title is the frame's largest title-like text.

    The copies used to learn the number cell may be a small block in a corner of each sheet, so the
    frames are anchored on a repeated insert named like a form when there is one."""
    by_handle = {insert.get("handle"): insert for insert in evidence.get("inserts", [])}
    groups = defaultdict(list)
    for row in rows:
        if not row.get("frame_bbox") and by_handle.get(row.get("frame_handle")):
            groups[row.get("frame_block")].append(row)
    titles = [t for t in texts if TITLE_TEXT.search(t.get("text") or "")]
    named = defaultdict(list)
    for insert in evidence.get("inserts", []):
        if FORM_NAME.search(insert.get("raw_name") or insert.get("name") or ""):
            named[insert.get("name")].append(insert)
    for block, members in groups.items():
        inserts = [by_handle[row["frame_handle"]] for row in members]
        dx, dy = _spacing(i["x"] for i in inserts), _spacing(i["y"] for i in inserts)
        if dx and not dy:
            dy = dx * A_SERIES
        elif dy and not dx:
            dx = dy / A_SERIES
        if not dx:
            continue
        anchors = [inserts]
        for copies in named.values():
            # sheets side by side repeat across, sheets stacked repeat upward: compare like with like
            across, up = _spacing(i["x"] for i in copies), _spacing(i["y"] for i in copies)
            if len(copies) >= 2 and ((across and abs(across - dx) <= 0.01 * dx) or (up and abs(up - dy) <= 0.01 * dy)):
                anchors.insert(0, copies)
        margin = 0.005 * dx

        def owner(insert, boxes):
            """The frame an insert lies well inside (an insert on a frame edge also touches the next one)."""
            return next((b for b in boxes if b[0] + margin < insert["x"] < b[2] - margin
                         and b[1] + margin < insert["y"] < b[3] - margin), None)
        best = None
        for rank, anchor in enumerate(anchors):
            for ox, oy in ((0, 0), (-1, 0), (0, -1), (-1, -1)):
                boxes = [[i["x"] + ox * dx, i["y"] + oy * dy, i["x"] + (ox + 1) * dx, i["y"] + (oy + 1) * dy] for i in anchor]
                hits = sum(1 for b in boxes if any(b[0] <= t["x"] <= b[2] and b[1] <= t["y"] <= b[3] for t in titles))
                same = anchor is inserts
                placed = boxes if same else [owner(i, boxes) for i in inserts]
                held = sum(1 for b in placed if b is not None)
                score = (held, hits, -rank)
                if best is None or score > best[0]:
                    best = (score, placed)
        if not best or best[0][1] < max(1, len(inserts) // 2):
            continue
        for row, box in zip(members, best[1]):
            if box is None:
                continue
            row["frame_bbox"] = [round(v, 3) for v in box]
            row["method"] = (row.get("method") or "") + "+repeat_spacing"
            # a number cell learned from the copies may point into the neighbouring frame: the
            # number written inside this frame wins
            inside = []
            for text in texts:
                number = normalize_number(text.get("text"))
                if number and box[0] <= text["x"] <= box[2] and box[1] <= text["y"] <= box[3] and number not in inside:
                    inside.append(number)
            if len(inside) == 1:
                row["drawing_number"], row["number_candidates"] = inside[0], inside
            elif not inside:
                row["drawing_number"], row["number_candidates"] = None, []
    for row in rows:
        if row.get("drawing_title") or not row.get("frame_bbox"):
            continue
        x0, y0, x1, y1 = row["frame_bbox"]
        inside = [t for t in titles if x0 <= t["x"] <= x1 and y0 <= t["y"] <= y1]
        if inside:
            top = max(inside, key=lambda t: (t.get("h") or 0, len(t["text"])))
            row["drawing_title"] = re.sub(r"\s+", " ", top["text"]).strip()
            if row.get("identity_status") == "number_only":
                row["identity_status"] = "identified"


def parse_drawing_index(sheets_by_file, evidence_by_file):
    """Rows of CAD drawing-index sheets, in reading order. Used only to order sheets."""
    entries = []
    index_sheets = [s for rows in sheets_by_file.values() for s in rows
                    if s.get("frame_bbox") and INDEX_TITLE.search(_compact(s.get("drawing_title")))]
    index_sheets.sort(key=lambda s: (natural_key(s["drawing_number"]), s["file"], s["frame_bbox"][0], -s["frame_bbox"][1]))
    for sheet in index_sheets:
        x0, y0, x1, y1 = sheet["frame_bbox"]
        own = set(sheet.get("text_handles") or [])
        texts = [t for t in (evidence_by_file.get(sheet["file"]) or {}).get("texts", [])
                 if x0 <= t["x"] <= x1 and y0 <= t["y"] <= y1 and t.get("handle") not in own]
        numbers = sorted((t for t in texts if normalize_number(t["text"])), key=lambda t: t["x"])
        columns = []
        for text in numbers:
            if columns and abs(text["x"] - columns[-1][0]) <= 5 * max(text["h"], 1.0):
                columns[-1][1].append(text)
            else:
                columns.append([text["x"], [text]])
        for position, (column_x, members) in enumerate(columns):
            right = columns[position + 1][0] if position + 1 < len(columns) else x1
            for number in sorted(members, key=lambda t: -t["y"]):
                row = sorted((t for t in texts if t is not number and abs(t["y"] - number["y"]) <= 0.6 * number["h"]
                              and number["x"] < t["x"] < right and not normalize_number(t["text"])),
                             key=lambda t: t["x"])
                entries.append({"drawing_number": normalize_number(number["text"]),
                                "drawing_title": next((t["text"] for t in row if not SCALE_LIKE.match(t["text"])), None),
                                "scale": next((t["text"] for t in row if SCALE_LIKE.match(t["text"])), None),
                                "index_file": sheet["file"], "index_frame": sheet.get("frame_handle")})
    return entries


def _slot(number, sheet, *, source, index_title=None, warnings=None):
    return {"drawing_number": number, "drawing_title": (sheet or {}).get("drawing_title") or index_title,
            "index_title": index_title, "source": source, "cad_sheet": sheet, "alternates": [],
            "warnings": list(warnings or [])}


def _sequence_numeric(frames):
    """Number order; the same sheet drawn again in another file (same title) is one slot."""
    slots = []
    for frame in frames:
        version_of = next((slot for slot in slots if slot["drawing_number"] == frame["drawing_number"]
                           and frame["file"] not in {slot["cad_sheet"]["file"], *(a["file"] for a in slot["alternates"])}
                           and _title_score(slot["cad_sheet"].get("drawing_title"), frame.get("drawing_title")) == 2), None)
        if version_of:
            version_of["alternates"].append(frame)
            if "cad_multiple_versions" not in version_of["warnings"]:
                version_of["warnings"].append("cad_multiple_versions")
        else:
            slots.append(_slot(frame["drawing_number"], frame, source="cad_frames"))
    return slots


def _sequence_from_index(entries, frames, issues):
    """Index order; same-number sheets are told apart by title, revisions collapse."""
    unused, matched_numbers, slots = list(frames), set(), []
    for entry in entries:
        number, title = entry["drawing_number"], entry["drawing_title"]
        candidates = [f for f in unused if f["drawing_number"] == number]
        warnings, pick = [], None
        if candidates:
            pick = max(candidates, key=lambda f: (_title_score(f.get("drawing_title"), title), -candidates.index(f)))
        else:
            loose = [f for f in unused if f["drawing_number"] in matched_numbers
                     and _title_score(f.get("drawing_title"), title) >= 1]
            if loose:
                pick = loose[0]
                warnings.append("cad_number_differs_from_index")
        if pick is None:
            slots.append(_slot(number, None, source="drawing_index", index_title=title,
                               warnings=["index_entry_without_cad_sheet"]))
            continue
        unused.remove(pick)
        matched_numbers.add(pick["drawing_number"])
        if title and pick.get("drawing_title") and _title_score(pick["drawing_title"], title) == 0:
            warnings.append("cad_title_differs_from_index")
        slot = _slot(number, pick, source="drawing_index", index_title=title, warnings=warnings)
        for other in [f for f in unused if f["drawing_number"] == pick["drawing_number"] and f["file"] != pick["file"]
                      and _title_score(f.get("drawing_title"), pick.get("drawing_title")) == 2]:
            unused.remove(other)
            slot["alternates"].append(other)
        if slot["alternates"]:
            slot["warnings"].append("cad_multiple_versions")
        slots.append(slot)
    # The index defines the drawing set; an unlisted frame is reported, not aligned to pages.
    for frame in unused:
        issues.append({"reason": "cad_sheet_not_in_index", "drawing_number": frame["drawing_number"], "file": frame["file"]})
    return slots


def build_sheet_registry(sheets_by_file, evidence_by_file=None, index_entries=None):
    sheets = [row for rows in sheets_by_file.values() for row in rows]
    sheets.sort(key=lambda row: (natural_key(row["drawing_number"]), row["file"], row.get("frame_bbox") or [0, 0]))
    issues = []
    counts = Counter(row["drawing_number"] for row in sheets if row["drawing_number"])
    for number in sorted(counts, key=natural_key):
        if counts[number] > 1:
            issues.append({"reason": "cad_duplicate_number", "drawing_number": number, "count": counts[number]})
    for row in sheets:
        if row["identity_status"] in ("conflict", "unidentified", "title_only"):
            issues.append({"reason": "cad_sheet_" + row["identity_status"], "file": row["file"],
                           "frame_handle": row.get("frame_handle")})
    if index_entries is not None:
        entries = list(index_entries)
    else:
        entries = parse_drawing_index(sheets_by_file, evidence_by_file) if evidence_by_file else []
    sequence = {}
    index_numbers = {s["drawing_number"] for s in sheets if s["drawing_number"] and INDEX_TITLE.search(_compact(s.get("drawing_title")))}
    prefixes = {number_prefix(s["drawing_number"]) for s in sheets if s["drawing_number"]}
    prefixes |= {number_prefix(e["drawing_number"]) for e in entries}
    for prefix in sorted(prefixes):
        frames = [s for s in sheets if s["drawing_number"] and number_prefix(s["drawing_number"]) == prefix]
        listed = [e for e in entries if number_prefix(e["drawing_number"]) == prefix]
        if listed and all(e["drawing_number"] in index_numbers for e in listed) and len(frames) > len(listed):
            # an index read as nothing but its own number (the list itself is drawn as blocks or a
            # picture) cannot define the set: every other frame would be left out
            issues.append({"reason": "drawing_index_unread", "prefix": prefix, "listed": len(listed), "frames": len(frames)})
            listed = []
        sequence[prefix] = _sequence_from_index(listed, frames, issues) if listed else _sequence_numeric(frames)
    return {"sheets": sheets, "sequence": sequence, "index_entries": entries, "issues": issues}


def parse_pdf_title_block_numbers(xml_text):
    xml_text = re.sub(r"<!DOCTYPE[^>]*>", "", xml_text)
    xml_text = re.sub(r'\sxmlns="[^"]*"', "", xml_text)
    root = ET.fromstring(xml_text)
    pages = []
    for page in root.iter("page"):
        words = [(w.text or "", float(w.get("xMin")), float(w.get("yMin"))) for w in page.iter("word")]
        numbers = [(normalize_number(text), x, y) for text, x, y in words if normalize_number(text)]
        pages.append({"words": len(words), "numbers": numbers})
    support = Counter()
    candidates = [(x, y) for page in pages for _n, x, y in page["numbers"]]
    for point in set((round(x), round(y)) for x, y in candidates):
        support[point] = sum(1 for page in pages if any(math.dist(point, (x, y)) <= PDF_TOLERANCE
                                                         for _n, x, y in page["numbers"]))
    position = None
    if support:
        point, count = max(support.items(), key=lambda item: (item[1], -item[0][1]))
        if count >= 2:  # one page alone cannot tell a title block from a body reference
            position = point
    result = []
    for index, page in enumerate(pages, 1):
        row = {"page": index, "drawing_number": None, "text_available": page["words"] > 0,
               "title_block_position": list(position) if position else None, "reason": None}
        if not page["words"]:
            row["reason"] = "no_text_layer"
        elif position is None:
            row["reason"] = "title_block_position_unknown"
        else:
            values = sorted({n for n, x, y in page["numbers"] if math.dist(position, (x, y)) <= PDF_TOLERANCE})
            if len(values) == 1:
                row["drawing_number"] = values[0]
            else:
                row["reason"] = "multiple_numbers_in_title_block" if values else "no_number_in_title_block"
        result.append(row)
    return result


def pdf_title_block_numbers(pdf_bytes, timeout=120):
    with tempfile.TemporaryDirectory(prefix="cbl_qty_pdf_") as work:
        path = os.path.join(work, "source.pdf")
        with open(path, "wb") as handle:
            handle.write(pdf_bytes)
        result = subprocess.run(["pdftotext", "-bbox", path, "-"], capture_output=True, timeout=timeout)
    if result.returncode != 0:
        return []
    return parse_pdf_title_block_numbers(result.stdout.decode("utf-8", errors="replace"))


def _cad_ref(sheet):
    return {"file": sheet["file"], "frame_handle": sheet.get("frame_handle"),
            "drawing_number": sheet.get("drawing_number"), "drawing_title": sheet.get("drawing_title"),
            "source_member_sha": sheet.get("source_member_sha"), "method": sheet.get("method"),
            "frame_bbox": sheet.get("frame_bbox")}


def assign_pdf_identities(page_numbers, registry):
    """PDF page identities from title-block numbers and bounded page order."""
    rows = [{"page": p["page"], "drawing_number": p.get("drawing_number"), "drawing_title": None,
             "identity_status": "unidentified", "source_method": None, "cad_sheet": None,
             "warnings": [], "reason": p.get("reason"), "text_available": p.get("text_available")}
            for p in page_numbers]
    prefixes = Counter(number_prefix(row["drawing_number"]) for row in rows if row["drawing_number"])
    if not prefixes:
        return rows
    prefix = prefixes.most_common(1)[0][0]
    sequence = (registry.get("sequence") or {}).get(prefix)
    if sequence is None:
        sequence = _sequence_numeric([s for s in registry["sheets"]
                                      if s["drawing_number"] and number_prefix(s["drawing_number"]) == prefix])
    counts = Counter(s["drawing_number"] for s in sequence)
    anchors = []
    for row in rows:
        number = row["drawing_number"]
        if not number:
            continue
        row["source_method"] = "pdf_title_block_text"
        if counts.get(number, 0) == 0:
            row["identity_status"] = "number_only"
            row["reason"] = "no_cad_sheet_with_number"
            continue
        row["identity_status"] = "identified"
        if counts[number] > 1:
            row["warnings"].append("cad_duplicate_number")
            continue
        index = next(i for i, s in enumerate(sequence) if s["drawing_number"] == number)
        _apply_slot(row, sequence[index])
        anchors.append((row["page"], index))
    if not anchors:
        return rows
    if any(b[1] <= a[1] for a, b in zip(anchors, anchors[1:])):
        for row in rows:
            if not row["drawing_number"]:
                row["reason"] = "title_block_numbers_out_of_order"
        return rows
    by_page = {row["page"]: row for row in rows}
    bounds = [(0, -1)] + anchors + [(len(rows) + 1, len(sequence))]
    for (page0, index0), (page1, index1) in zip(bounds, bounds[1:]):
        gap_pages = [by_page[p] for p in range(page0 + 1, page1) if p in by_page]
        gap_sheets = sequence[index0 + 1:index1]
        if not gap_pages and not gap_sheets:
            continue
        if len(gap_pages) != len(gap_sheets):
            for row in gap_pages:
                if not row["drawing_number"]:
                    row["reason"] = "page_count_differs_from_cad_sheets"
            continue
        if any(row["drawing_number"] and row["drawing_number"] != sheet["drawing_number"]
               for row, sheet in zip(gap_pages, gap_sheets)):
            for row in gap_pages:
                if not row["drawing_number"]:
                    row["reason"] = "order_conflicts_with_page_number"
            continue
        for row, slot in zip(gap_pages, gap_sheets):
            if not row["drawing_number"]:
                row.update(drawing_number=slot["drawing_number"], identity_status="inferred_order",
                           source_method="page_order_between_title_block_numbers", reason=None)
            _apply_slot(row, slot)
            if counts[slot["drawing_number"]] > 1 and "cad_duplicate_number" not in row["warnings"]:
                row["warnings"].append("cad_duplicate_number")
    return rows


def _apply_slot(row, slot):
    row["drawing_title"] = slot.get("drawing_title")
    row["index_title"] = slot.get("index_title")
    sheet = slot.get("cad_sheet") if "cad_sheet" in slot else slot
    row["cad_sheet"] = _cad_ref(sheet) if sheet else None
    row["cad_alternates"] = [_cad_ref(other) for other in slot.get("alternates", [])]
    for warning in slot.get("warnings", []):
        if warning not in row["warnings"]:
            row["warnings"].append(warning)
