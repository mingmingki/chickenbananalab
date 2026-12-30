"""What the drawings did not say, asked of a person on the plans of the review page.

Where the free CAD reading cannot settle something it goes on with a guess; this module turns
those guesses into questions, each pinned to the plan picture where the person can see it:

* ``layer``   — a layer no rule reads whose lines are drawn like walls (quantity_arch.unread_layers):
  its lines are shown on the plan; is it 조적, ALC, 건식벽, a concrete wall or no wall?
* ``room``    — a space without a name, or one space holding the names of several rooms (a door
  not read between them): its middle is marked; what is it finished as?
* ``opening`` — a window or door type the window and door schedule does not size: where some of
  them stand is marked; what are its width and height?
* ``value``   — a value a schedule should have given but was not read (slab bars, the bars of
  unmarked walls, a beam's depth ...): the same edit box as the assumed values.

The answers come back with the review page's feedback (``answers``, checked by
``clean_answers``) and the architectural takeoff uses them (quantity_arch_takeoff.build):
answered layers add their walls, answered rooms take their finishes, answered sizes replace the
block width and assumed height. Plan coordinates go to the picture's own (10 mm units, y down).
"""
from __future__ import annotations

import re

from .quantity_arch_finishes import ANSWER_CLASSES, CLASS_LABELS, room_key
from .quantity_arch_rooms import room_class

LAYER_CHOICES = (("masonry", "조적"), ("alc", "ALC"), ("dry", "건식벽"), ("frame", "콘크리트 벽 (구조에서 셈)"), ("none", "벽 아님"))
ROOM_CHOICES = tuple((key, CLASS_LABELS.get(key, "마감 없음 (샤프트·빈 곳)") if key != "none" else "마감 없음 (샤프트·빈 곳)")
                     for key in ANSWER_CLASSES)
VALUE_KEYS = ("slab_bars", "plain_wall_bars", "foundation_bars", "beam_depth", "slab_thickness", "ceiling_height")
MIN_ROOM_M2 = 1.5
MIN_CLEAR_M = 1.5  # an open roof has only the height of its parapet: no walls to ask about there
MAX_ROOMS_PER_PLAN = 30
MAX_QUESTIONS = {"layer": 30, "room": 120, "opening": 60, "value": len(VALUE_KEYS)}
OPENING_M = (0.2, 12.0)


def clean_answers(raw):
    """{"layers": {layer: kind}, "rooms": {plan id: {room key: class}}, "openings": {type: {"w", "h"}}}
    from a feedback file or the web page, with only known kinds, classes and sizes in range."""
    raw = raw if isinstance(raw, dict) else {}
    layers = {}
    for layer, kind in list((raw.get("layers") or {}).items())[:200] if isinstance(raw.get("layers"), dict) else []:
        if isinstance(layer, str) and kind in dict(LAYER_CHOICES):
            layers[layer[:120]] = kind
    rooms = {}
    for plan, given in list((raw.get("rooms") or {}).items())[:300] if isinstance(raw.get("rooms"), dict) else []:
        if not isinstance(plan, str) or not isinstance(given, dict):
            continue
        kept = {key: value for key, value in list(given.items())[:300]
                if isinstance(key, str) and re.fullmatch(r"-?\d{1,5}\.\d,-?\d{1,5}\.\d", key) and value in ANSWER_CLASSES}
        if kept:
            rooms[plan[:40]] = kept
    openings = {}
    for name, size in list((raw.get("openings") or {}).items())[:300] if isinstance(raw.get("openings"), dict) else []:
        if not isinstance(name, str) or not isinstance(size, dict):
            continue
        try:
            w, h = float(size.get("w")), float(size.get("h"))
        except (TypeError, ValueError):
            continue
        if OPENING_M[0] <= w <= OPENING_M[1] and OPENING_M[0] <= h <= OPENING_M[1]:
            openings[name[:120]] = {"w": round(w, 3), "h": round(h, 3)}
    return {"layers": layers, "rooms": rooms, "openings": openings}


def _picture_height(svg):
    found = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg or "")
    return float(found.group(2)) if found else None


def _spots(points, svg):
    """Plan points (frame metres) in the picture's units."""
    height = _picture_height(svg)
    if height is None:
        return []
    return [[round(x * 100), round(height - y * 100)] for x, y in points]


def _storeys(labels):
    labels = list(dict.fromkeys(labels))
    if len(labels) <= 2:
        return " · ".join(labels)
    return f"{labels[0]}~{labels[-1]} ({len(labels)}개 층)"


def _short(name):
    return str(name or "").split("$0$")[-1].split("|")[-1]


def collect(arch, views, answers=None, assumed=None, overrides=None):
    """The questions of a takeoff: [{"id", "kind", "title", "detail", "building", "storeys",
    "plan_id", "spots", "layer", "choices", "answer", "amount", "unit", ...}], the ones resting on
    the most first in each kind."""
    answers = clean_answers(answers)
    by_plan = {view.get("plan_id"): view for view in views or [] if view.get("plan_id")}
    rows_of = {}
    for building in (arch or {}).get("buildings") or []:
        for row in building.get("rows") or []:
            rows_of.setdefault(row.get("plan_id"), []).append((building["name"], row))
    out = []

    # layers drawn like walls that no rule reads
    layers = {}
    for plan_id, rows in rows_of.items():
        view = by_plan.get(plan_id) or {}
        if max((float(row.get("clear") or 0) for _name, row in rows), default=0) < MIN_CLEAR_M:
            continue
        for layer, measured in ((view.get("arch") or {}).get("unread_layers") or {}).items():
            item = layers.setdefault(layer, {"area": 0.0, "length": measured["length"], "thickness": measured["thickness"],
                                             "plan_id": plan_id, "points": measured.get("spots") or [], "where": []})
            for name, row in rows:
                item["area"] += measured["length"] * float(row.get("clear") or 0)
                item["where"].append(f"{name} {row.get('label')}")
    for layer, item in sorted(layers.items(), key=lambda kv: -kv[1]["area"])[:MAX_QUESTIONS["layer"]]:
        view = by_plan.get(item["plan_id"]) or {}
        out.append({"id": f"layer:{layer}", "kind": "layer", "layer": layer, "plan_id": item["plan_id"],
                    "title": f"'{layer}' 레이어의 선이 벽처럼 그려져 있어요",
                    "detail": f"두께 약 {item['thickness'] * 1000:.0f}mm, 한 평면에 {item['length']:.0f}m · 무엇인지 알려 주면 벽 면적에 넣어요",
                    "where": _storeys(item["where"]), "spots": _spots(item["points"], view.get("svg")),
                    "choices": [list(c) for c in LAYER_CHOICES], "answer": answers["layers"].get(layer),
                    "amount": round(item["area"], 1), "unit": "㎡"})

    # rooms without a name, or one space under several rooms' names
    rooms = []
    for plan_id, rows in rows_of.items():
        view = by_plan.get(plan_id) or {}
        given = answers["rooms"].get(plan_id) or {}
        first_name, first_row = rows[0]
        found = []
        for room in (first_row.get("finishes") or {}).get("rooms") or []:
            if float(room.get("area") or 0) < MIN_ROOM_M2 or room.get("x") is None:
                continue
            names = room.get("names") or []
            classes = {room_class([n]) for n in names} - {None, "shaft"}
            key = room_key(room)
            if names and len(classes) < 2 and key not in given:
                continue
            found.append((room, names, classes, key))
        found.sort(key=lambda item: -float(item[0].get("area") or 0))
        for room, names, classes, key in found[:MAX_ROOMS_PER_PLAN]:
            merged = len(classes) >= 2
            rooms.append({"id": f"room:{plan_id}:{key}", "kind": "room", "plan_id": plan_id, "room": key,
                          "title": ("여러 실이 한 공간으로 읽혔어요: " + "/".join(names[:5])) if merged else "이름이 없는 실이에요",
                          "detail": (f"{room['area']:.1f}㎡ · 사이 문이 안 읽혔을 수 있어요. 마감을 고르면 그대로 넣어요" if merged
                                     else f"{room['area']:.1f}㎡ · 마감을 고르면 넣고, 지금은 마감에서 빠져 있어요"),
                          "building": first_name, "where": _storeys(f"{name} {row.get('label')}" for name, row in rows),
                          "spots": _spots([(room["x"], room["y"])] + [tuple(p) for p in room.get("labels") or []][:8], view.get("svg")),
                          "choices": [list(c) for c in ROOM_CHOICES], "answer": given.get(key),
                          "amount": round(float(room["area"]) * len(rows), 1), "unit": "㎡"})
    out += sorted(rooms, key=lambda q: -q["amount"])[:MAX_QUESTIONS["room"]]

    # windows and doors the schedule does not size
    openings = {}
    for plan_id, rows in rows_of.items():
        for name, row in rows:
            for opening in row.get("openings") or []:
                if opening.get("height_from") not in ("assumed", "person"):
                    continue
                short = _short(opening.get("name"))
                item = openings.setdefault(short, {"count": 0, "kind": opening.get("kind"), "width": opening.get("width"),
                                                   "height": opening.get("height"), "plan_id": plan_id,
                                                   "points": opening.get("spots") or [], "where": [], "area": 0.0})
                item["count"] += opening.get("count") or 0
                item["area"] += float(opening.get("area") or 0)
                item["where"].append(f"{name} {row.get('label')}")
    for short, item in sorted(openings.items(), key=lambda kv: -kv[1]["area"])[:MAX_QUESTIONS["opening"]]:
        view = by_plan.get(item["plan_id"]) or {}
        given = answers["openings"].get(short)
        label = "문" if item["kind"] == "door" else "창"
        out.append({"id": f"opening:{short}", "kind": "opening", "opening": short, "plan_id": item["plan_id"],
                    "title": f"{label} '{short}'의 크기를 창호일람표에서 못 찾았어요",
                    "detail": f"{item['count']}개 · 지금 폭 {item['width']:.2f}m(블록) × 높이 {item['height']:.2f}m(가정)",
                    "where": _storeys(item["where"]), "spots": _spots(item["points"], view.get("svg")),
                    "fields": {"w": (given or {}).get("w") or item["width"], "h": (given or {}).get("h") or item["height"]},
                    "answer": given, "amount": round(item["area"], 1), "unit": "㎡"})

    # values a schedule should have given
    for entry in assumed or []:
        if entry.get("key") in VALUE_KEYS and entry.get("edit") and entry.get("amount"):
            out.append({"id": f"value:{entry['key']}", "kind": "value", "key": entry["key"], "plan_id": None, "spots": [],
                        "title": f"{entry.get('label')}: 도면(일람표)에서 못 읽었어요",
                        "detail": f"지금 {entry.get('value')} · 일람표·배근도의 값을 넣으면 다시 계산해요",
                        "where": ", ".join((entry.get("where") or [])[:3]), "answer": (overrides or {}).get(entry["key"]),
                        "amount": round(float(entry.get("amount") or 0), 1), "unit": entry.get("unit") or ""})
    return out
