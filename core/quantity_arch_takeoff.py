"""Architectural takeoff by floor from CAD (no AI): walls by material and the windows and doors.

Built from the measures of each architectural plan (quantity_arch.measure, kept on the floor-view)
and the storey heights of the structural model (quantity_floor_views.build_model):

* wall area of each material (조적, ALC, 건식벽) = wall length × clear height (the storey height less
  the slab above it), plus the wall left above each door and above/below each window that sits in
  that material (the plan's wall lines break at openings, so their length leaves them out);
* windows and doors counted by type on each storey (the tag beside each one, else its block name);
  a plan for "2~5층" counts for each of those storeys. A type found in the window and door
  schedule (창호일람표, quantity_arch_schedule) takes its width and height from there; the others
  keep the width of their block and an assumed height. Each type's area (width × height) adds up
  to the window and door area of the storey, and the counts are set against the schedule's.

The rooms the walls enclose give the finishes (quantity_arch_finishes): floor, wall and ceiling
finishes by room name, baseboard, waterproofing and plaster.

Concrete walls belong to the structural takeoff. Unit plans (단위세대) are not floors of a building
and are left out. What is assumed (heights of doors and windows, the slab under the walls, default
storey heights) is listed and can be changed (quantity_assumed).
"""
from __future__ import annotations

import math

from . import quantity_arch_finishes as finishes_of
from . import quantity_floor_views as fv
from .quantity_arch_schedule import listed_type, types_for
from .quantity_floor_takeoff import slabs_above
from .quantity_assumed import ARCH_KEYS, Assumed, clean_overrides, pick, said

ARCH_TAKEOFF_VERSION = 2
WALL_KINDS = ("masonry", "alc", "dry")
WALL_LABELS = {"masonry": "조적", "alc": "ALC", "dry": "건식벽"}
SLAB_MM = 210.0          # the slab above a wall: walls run from floor to slab soffit
DOOR_HEIGHT = 2.1        # the wall left above a door is the clear height less this
WINDOW_HEIGHT = 1.5      # the wall left below and above a window in a partition


def _label(key):
    if key.startswith("B") and key[1:].isdigit():
        return f"지하{key[1:]}층"
    if key.isdigit():
        return f"{key}층"
    return {"R": "지붕층", "PH": "옥탑층", "PHR": "옥탑지붕"}.get(key, key)


def _wall_length(view):
    return sum((w or {}).get("length") or 0 for w in ((view.get("arch") or {}).get("walls") or {}).values())


def _sized(opening, types, door_h, window_h):
    """The opening with the size it is counted at: the one written in its circle on the plan, the
    schedule's, else its block width and the assumed height."""
    listed = listed_type(types, opening["name"], opening["width"])
    if opening.get("size") and listed.get("from") != "person":
        listed = {"width": opening["size"][0], "height": opening["size"][1], "from": "plan"}
    door = opening["kind"] == "door"
    width = listed.get("width") or opening["width"]
    height = listed.get("height") or (door_h if door else window_h)
    source = listed["from"] if listed.get("from") in ("person", "plan") else "schedule"  # person: given on the review page
    return dict(opening, width=round(width, 3), height=round(height, 3), block_width=opening["width"],
                width_from=source if listed.get("width") else "block",
                height_from=source if listed.get("height") else "assumed",
                area=round(width * height * opening["count"], 2))


def _chosen_views(views):
    """{(building, storey key): the architectural plan of that storey} (of two sheets for one floor,
    the one drawing more walls); unit plans and plans that failed to measure are left out."""
    chosen = {}
    for view in views or []:
        arch = view.get("arch") or {}
        if view.get("discipline") != "arch" or not arch or arch.get("error") or view.get("group") in ("unit", "other"):
            continue
        for key in fv._storey_keys(view):
            spot = (view.get("building"), key)
            if spot in chosen and bool(view.get("whole")) != bool(chosen[spot].get("whole")):
                better = not view.get("whole")  # a sheet naming the storey goes before one naming only the building
            else:
                better = spot not in chosen or _wall_length(view) > _wall_length(chosen[spot])
            if better:
                chosen[spot] = view
    return chosen


GAP_OVER_SIZE_M = 0.06  # an opening in the wall is cut this much wider than its window at most
GAPS_FOUND_SHARE = 0.5   # of a storey's openings (by width) that must find their type


def drawn_opening_heights(model, schedule):
    """{(building, storey key): metres} from the structural plans themselves: each opening of the
    outer walls takes the height of the schedule's types as wide as it (4.15 m for a 4.13 m shop
    front). For storeys no architectural plan with tagged windows was read for."""
    out = {}
    for building in (model or {}).get("buildings") or []:
        sizes = {(w, h) for t in types_for(schedule, building.get("name"), building.get("facility")).values()
                 for w, h in (t.get("sizes") or [(t.get("width"), t.get("height"))]) if w and h}
        if not sizes:
            continue
        plans = building.get("plans") or []
        for level in building.get("levels") or []:
            index = level.get("plan")
            if not (level.get("key") or "").isdigit() or not isinstance(index, int) or index >= len(plans):
                continue
            total = found = weighted = 0.0
            for gap in plans[index].get("gaps") or []:
                width = math.hypot(gap[2] - gap[0], gap[3] - gap[1])
                total += width
                over = {(w, h): abs(width - w - 0.02) for w, h in sizes if -0.02 <= width - w <= GAP_OVER_SIZE_M}
                if over:
                    near = [h for (_w, h), off in over.items() if off <= min(over.values()) + 0.005]
                    found += width
                    weighted += width * sum(near) / len(near)
            if found and found >= GAPS_FOUND_SHARE * total:
                out[(building.get("name"), level["key"])] = round(weighted / found, 3)
    return out


def opening_heights(views, model, schedule):
    """The outer openings' heights for the structural takeoff: by the tags of the architectural plans,
    and by the widths on the structural plans for the buildings without tagged windows."""
    tagged = outer_opening_heights(views, schedule)
    named = {name for name, _key in tagged}
    return {**{spot: h for spot, h in drawn_opening_heights(model, schedule).items() if spot[0] not in named}, **tagged}


def outer_opening_heights(views, schedule):
    """{(building, storey key): metres}: the height of the windows (and of a one-storey building's
    outside doors) set in the concrete walls of each storey, from their circles on the plan or the
    window and door schedule (weighted by width), for the
    structural takeoff's wall above and below the outer openings; (building, None) is the
    building's own, for its storeys without an architectural plan. Types the schedule does not
    give a height leave no value (the takeoff keeps its assumed one)."""
    out, whole = {}, {}
    for (name, key), view in _chosen_views(views).items():
        types = types_for(schedule, name, view.get("facility"))
        width_sum = weighted = 0.0
        for opening in (view.get("arch") or {}).get("openings") or []:
            listed = listed_type(types, opening.get("name"), opening.get("width"))
            count = (opening.get("on") or {}).get("frame") or 0
            if opening.get("size"):  # written in its circle on the plan
                listed = dict(listed, width=opening["size"][0], height=opening["size"][1])
            if opening.get("kind") != "window":  # the doors in concrete are mostly inside (core)
                count = opening.get("outside") or 0
            if listed.get("height") and count:
                width = (listed.get("width") or opening.get("width") or 0) * count
                width_sum += width
                weighted += width * listed["height"]
        if width_sum:
            out[(name, key)] = round(weighted / width_sum, 3)
            total = whole.setdefault(name, [0.0, 0.0])
            total[0] += width_sum
            total[1] += weighted
    for name, (width_sum, weighted) in whole.items():
        out[(name, None)] = round(weighted / width_sum, 3)
    return out


def with_answers(types, answers):
    """The schedule's types and the window and door sizes people gave on the review page
    ({type name: {"w", "h"}}, by the name the plans show)."""
    given = ((answers or {}).get("openings") or {})
    if not given:
        return types
    out = dict(types)
    for name, size in given.items():
        out[name] = dict(out.get(name) or {}, code=name, width=size.get("w"), height=size.get("h"), count=(out.get(name) or {}).get("count"),
                         sheet="검토 페이지", **{"from": "person"})
    return out


def answered_walls(arch, answers):
    """The plan's walls by material with the layers people said are walls added (their length,
    measured when the plan was read: quantity_arch.unread_layers)."""
    walls = {k: dict(v) for k, v in ((arch or {}).get("walls") or {}).items()}
    for layer, measured in ((arch or {}).get("unread_layers") or {}).items():
        kind = ((answers or {}).get("layers") or {}).get(layer)
        if kind not in WALL_KINDS:
            continue
        have = walls.get(kind)
        if have:
            length = have["length"] + measured["length"]
            have["thickness"] = round((have["thickness"] * have["length"] + measured["thickness"] * measured["length"]) / length, 3)
            have["length"] = round(length, 2)
        else:
            walls[kind] = {"length": measured["length"], "thickness": measured["thickness"]}
        walls[kind]["answered"] = round(walls[kind].get("answered", 0) + measured["length"], 2)
    return walls


def build(views, model=None, overrides=None, learned=None, schedule=None, finish_schedule=None, answers=None, links=None):
    """{"buildings": [{"name", "rows": [per storey], "totals", "openings": [by type]}], "assumed",
    "schedule": the check against the window and door schedule, ...}. ``answers``: what people
    answered on the review page (quantity_review_questions.clean_answers): the layers that are walls,
    what rooms are, the sizes of windows and doors the schedule does not give. ``links``: the member
    links, which give the thickness of the structural slab over each storey."""
    from .quantity_review_questions import clean_answers
    answers = clean_answers(answers)
    types = with_answers((schedule or {}).get("types") or {}, answers)
    facilities = {view.get("building"): view["facility"] for view in views or [] if view.get("facility")}
    types_of = lambda building: with_answers(types_for(schedule, building, facilities.get(building)), answers)
    overrides = clean_overrides(overrides)
    slab_mm, slab_from = pick("slab_thickness", overrides, learned, SLAB_MM)
    door_h, door_from = pick("door_height", overrides, learned, DOOR_HEIGHT)
    window_h, window_from = pick("window_opening_height", overrides, learned, WINDOW_HEIGHT)
    ceiling_h, ceiling_from = pick("ceiling_height", overrides, learned, finishes_of.CEILING_HEIGHT)
    rise, rise_from = pick("waterproof_rise", overrides, learned, finishes_of.WATERPROOF_RISE)
    slab = slab_mm / 1000.0
    levels = {(b.get("name"), l.get("key")): l for b in (model or {}).get("buildings") or [] for l in b.get("levels") or []}
    slabs = {(b.get("name"), key): t for b in (model or {}).get("buildings") or [] for key, t in slabs_above(b, links, slab_mm).items()}
    heights_drawn = bool((model or {}).get("heights_from_drawings"))
    chosen = _chosen_views(views)
    assumed = Assumed()
    buildings, default_heights = {}, []
    for (name, key), view in sorted(chosen.items(), key=lambda item: (item[0][0] or "", fv._level_order(item[0][1]))):
        level = levels.get((name, key))
        group = "basement" if key.startswith("B") else ("roof" if key in ("R", "PH", "PHR") else "ground")
        height = float(level.get("height")) if level and level.get("height") else fv.DEFAULT_STOREY_M[group]
        over = 0.0 if (level or {}).get("open_roof") else slabs.get((name, key), slab)  # nothing covers an open roof
        clear = max(height - over, 0.0)
        arch = view["arch"]
        listed = types_of(name)
        openings = [_sized(o, listed, door_h, window_h) for o in arch.get("openings") or []]
        walls, notes = {}, []
        guessed = {"door": 0.0, "window": 0.0}  # wall area resting on an assumed opening height
        drawn = answered_walls(arch, answers)
        for kind in WALL_KINDS:
            wall = drawn.get(kind)
            if not wall:
                continue
            area = wall["length"] * clear
            above = 0.0
            for opening in openings:
                on = (opening.get("on") or {}).get(kind) or 0
                if on:
                    part = on * opening["width"] * max(clear - opening["height"], 0.0)
                    above += part
                    if opening["height_from"] == "assumed":
                        guessed[opening["kind"]] += part
            walls[kind] = {"length": round(wall["length"], 2), "thickness": wall["thickness"],
                           "area": round(area + above, 2), "above_openings": round(above, 2)}
        doors = sum(o["count"] for o in openings if o["kind"] == "door")
        windows = sum(o["count"] for o in openings if o["kind"] == "window")
        storey = _label(key) if not level else (level.get("label") or _label(key))
        row = {"key": key, "label": storey, "height": round(height, 3), "clear": round(clear, 3), "walls": walls,
               "doors": doors, "windows": windows, "sheet": view.get("sheet"), "plan_id": view.get("plan_id"),
               "door_area": round(sum(o["area"] for o in openings if o["kind"] == "door"), 2),
               "window_area": round(sum(o["area"] for o in openings if o["kind"] == "window"), 2),
               "openings": openings, "notes": notes}
        sized = {o["name"]: (o["width"], o["height"]) for o in openings}

        def sizes(opening_name, opening_kind, width, sized=sized):
            return sized.get(opening_name) or (width, door_h if opening_kind == "door" else window_h)
        finished = finishes_of.storey_finishes(arch.get("rooms"), clear, sizes, ceiling_h, rise, finish_schedule,
                                               (answers.get("rooms") or {}).get(view.get("plan_id")))
        row["finishes"] = finished
        if any(w["above_openings"] for w in walls.values()):
            notes.append("문 위 벽, 창 위·아래 벽 포함 (" + ("창호일람표 높이" if not any(guessed.values()) else
                         f"일람표에 없는 종류는 문 {door_h:g}m · 창 {window_h:g}m로 봤어요") + ")")
        buildings.setdefault(name, []).append(row)
        wall_area = sum(w["area"] for w in walls.values())
        if wall_area and over and (name, key) not in slabs:
            assumed.add("slab_thickness", "벽 위 슬래브 두께 (벽 높이 = 층고 − 슬래브)", said(f"{slab_mm:.0f}mm", slab_from), name, storey,
                        sum(w["length"] for w in walls.values()) * slab, "㎡", "구조 슬래브 두께와 같은 값이에요",
                        raw=round(slab_mm), person=slab_from == "person")
        # the opening heights assumed for the types the schedule does not give (their own area rests on it too)
        door_area = guessed["door"] + sum(o["area"] for o in openings if o["kind"] == "door" and o["height_from"] == "assumed")
        window_area = guessed["window"] + sum(o["area"] for o in openings if o["kind"] == "window" and o["height_from"] == "assumed")
        if door_area > 0.001:
            assumed.add("door_height", "문 높이 (창호일람표에 없는 문)", said(f"{door_h:g}m", door_from), name, storey, door_area, "㎡",
                        "창호일람표 CAD를 올리면 종류별 높이를 써요", raw=door_h, person=door_from == "person")
        if window_area > 0.001:
            assumed.add("window_opening_height", "창 높이 (창호일람표에 없는 창)", said(f"{window_h:g}m", window_from), name, storey, window_area, "㎡",
                        "창호일람표 CAD를 올리면 종류별 높이를 써요", raw=window_h, person=window_from == "person")
        if not heights_drawn and wall_area:
            default_heights.append((name, storey, round(height, 3), wall_area))
        if finished["wall_by_height"]:
            assumed.add("ceiling_height", "반자 높이 (벽 마감 높이)", said(f"{ceiling_h:g}m", ceiling_from), name, storey,
                        finished["wall_by_height"], "㎡", "실내재료마감표·단면상세도의 반자 높이로 바꿔 주세요",
                        raw=ceiling_h, person=ceiling_from == "person")
        if finished["rule_area"]:
            assumed.add("finish_rules", "실별 마감재 (실 이름으로 정함)" if not finish_schedule else "실별 마감재 (마감표에 없는 실은 실 이름으로)",
                        "거실·침실 강마루·벽지 · 욕실 타일·방수 · 발코니 타일·도장 · 공용부 타일·도장 · 기계실 에폭시",
                        name, storey, finished["rule_area"], "㎡",
                        "실내재료마감표 CAD(파일 이름에 '마감표')를 올리면 표에 적힌 마감재를 써요" if not finish_schedule
                        else "마감표의 실 이름과 평면의 실 이름이 같아야 표의 마감재를 써요")
        if finished["rise_area"]:
            assumed.add("waterproof_rise", "욕실 벽 방수 높이", said(f"{rise:g}m", rise_from), name, storey, finished["rise_area"], "㎡",
                        "방수 상세도의 치켜올림 높이로 바꿔 주세요", raw=rise, person=rise_from == "person")
        if finished["unnamed"]["count"]:
            assumed.add("unnamed_rooms", "이름 없는 실 (마감에서 뺐어요)", f"{finished['unnamed']['count']}개", name, storey,
                        finished["unnamed"]["area"], "㎡", "평면의 실 이름(거실·욕실 …)이 그 실 안에 있어야 마감을 넣어요",
                        counted=False)
    if default_heights:  # the heights used, storey by storey: "1층 3.25m · 2층~5층 2.85m"
        by_height = {}
        for _name, storey, height, _area in default_heights:
            floors = by_height.setdefault(height, [])
            if storey not in floors:
                floors.append(storey)
        text = " · ".join((f[0] if len(f) == 1 else f"{f[0]}~{f[-1]}") + f" {h:g}m" for h, f in by_height.items()) + " (기본값)"
        for name, storey, _height, area in default_heights:
            assumed.add("arch_storey_height", "층고", text, name, storey, area, "㎡", "단면도·입면도의 층 레벨(EL)을 올리면 그 높이를 써요")
    out = []
    for name, rows in buildings.items():
        totals = {kind: round(sum(r["walls"].get(kind, {}).get("area", 0) for r in rows), 1) for kind in WALL_KINDS}
        totals.update(doors=sum(r["doors"] for r in rows), windows=sum(r["windows"] for r in rows),
                      door_area=round(sum(r["door_area"] for r in rows), 2), window_area=round(sum(r["window_area"] for r in rows), 2),
                      finishes=finishes_of.add_up(r.get("finishes") for r in rows))
        by_type, own_types = {}, types_of(name)
        for r in rows:
            for o in r["openings"]:
                item = by_type.setdefault(o["name"], {
                    "name": o["name"], "kind": o["kind"], "count": 0, "width": o["width"], "height": o["height"], "area": 0.0,
                    "width_from": o["width_from"], "height_from": o["height_from"], "blocks": list(o.get("blocks") or []),
                    "schedule_count": listed_type(own_types, o["name"]).get("count"), "floors": []})
                item["count"] += o["count"]
                item["area"] = round(item["area"] + o["area"], 2)
                item["floors"].append(r["label"])
        out.append({"name": name, "rows": rows, "totals": totals,
                    "openings": sorted(by_type.values(), key=lambda t: (t["kind"], t["name"]))})
    assumed.keep_unused(overrides, ("door_height", "window_opening_height", "ceiling_height", "waterproof_rise"))
    check = schedule_check(out, types)
    missing = ["콘크리트 벽(구조 산출에 포함)"] + ([] if finish_schedule else ["실내재료마감표 (마감재는 실 이름으로 정했어요)"])
    rooms = [room for b in out for r in b["rows"] for room in (r.get("finishes") or {}).get("rooms") or []]
    if not rooms:
        missing.append("마감 (건축 평면에서 실을 찾지 못했어요)")
    elif not any(room.get("class") for room in rooms):
        missing.append("마감 (실 이름이 없어 마감재를 정하지 못했어요)")
    if not types:
        missing.append("창호일람표(없어서 창·문 폭은 블록 크기, 높이는 가정값으로 봤어요)")
    elif check["not_listed"]:
        missing.append("창호일람표에 없는 종류의 크기(블록 폭·가정 높이로 봤어요)")
    return {"version": ARCH_TAKEOFF_VERSION, "buildings": out, "assumed": assumed.items(), "overrides": overrides,
            "wall_labels": WALL_LABELS, "schedule": check, "finish_check": finish_check(out, finish_schedule), "not_included": missing}


def finish_check(buildings, finish_schedule):
    """The plan rooms against the finish schedule: the rows read, the rows a plan room used, the
    rows no plan room used, and the plan room names finished by their name instead."""
    rows = (finish_schedule or {}).get("rooms") or {}
    used, by_name = set(), set()
    for building in buildings:
        for row in building["rows"]:
            for room in (row.get("finishes") or {}).get("rooms") or []:
                if room.get("source") == "schedule":
                    used.add(room.get("schedule_row"))
                elif room.get("class") and room.get("names"):
                    by_name.add("·".join(room["names"]))
    labels = sorted({entry.get("label") for entry in rows.values()})
    return {"read": bool(rows), "rows": labels, "used": sorted(label for label in labels if label in used),
            "unused": sorted(label for label in labels if label not in used), "by_name": sorted(by_name)}


def schedule_check(buildings, types):
    """The plans against the window and door schedule: each type's count in the plans (all
    buildings) and in the schedule, the schedule's types the plans never show, and the plan types
    the schedule does not list (a plan block found by its letters and width counts for its type)."""
    counted = {}
    for building in buildings:
        for item in building["openings"]:
            key = listed_type(types, item["name"]).get("code") or item["name"]
            counted[key] = counted.get(key, 0) + item["count"]
    rows = []
    for key in sorted(set(counted) | set(types), key=lambda k: ((types.get(k) or {}).get("kind") or "", k)):
        listed = types.get(key) or {}
        rows.append({"code": key, "kind": listed.get("kind"), "plans": counted.get(key, 0), "schedule": listed.get("count"),
                     "width": listed.get("width"), "height": listed.get("height"), "listed": key in types})
    return {"read": bool(types), "types": rows,
            "matched": sum(1 for r in rows if r["listed"] and r["plans"]),
            "not_in_plans": [r["code"] for r in rows if r["listed"] and not r["plans"]],
            "not_listed": [r["code"] for r in rows if not r["listed"]],
            "differ": [r["code"] for r in rows if r["listed"] and r["plans"] and r["schedule"] is not None and r["schedule"] != r["plans"]]}
