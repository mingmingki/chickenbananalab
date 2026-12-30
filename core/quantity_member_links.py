"""Schedule definitions linked to plan label occurrences, from CAD only.

A mark is "defined" when it appears inside a schedule sheet (일람표) and "placed" when
it is labelled on a floor plan on a member-name layer (e.g. 0_STR_COL_NAME). Grid
bubbles and other layers never count. Unit-type plans (단위세대) are typical plans:
listed, never added to occurrences. A plan's section and levels come from its title;
totals multiply only by a level range read from that title. Labels are evidence for a
reviewer, not a verified member count; member counts are compared, never replaced.

Labels kept inside pasted blocks count like model-space labels. A plan note saying another
area's plans must be read ("주차장 부분은 주차장 구조평면도 참고") makes that area's marks on
this plan reference copies: listed, never counted. A mark's area comes from the schedules
defining it. Schedule tables give each mark's section and rebar values; a level-prefixed
schedule mark ("-1G1", "RG1") defines the plain label ("G1") on that level when only the
plain label is drawn on plans.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from collections import Counter

from . import quantity_schedules as schedules
from . import quantity_sheet_identity as sid

CATEGORIES = ("foundations", "columns", "beams", "slabs", "walls", "stairs")
LAYER_CATEGORIES = (("columns", r"COL"), ("walls", r"WALL"), ("beams", r"BEAM|GIRDER|GDR"),
                    ("foundations", r"FDN|FOOT|FTG|FOUND|PILE"), ("slabs", r"SLAB"), ("stairs", r"STAIR"))
NAME_LAYER = re.compile(r"NAME|MARK|TAG|TEX|TXT", re.I)  # "2TEX(BEAM)", "S-BEAM-TXT": member labels too
TITLE_CATEGORIES = (("walls", ("벽체", "외벽", "옹벽", "wall")), ("columns", ("기둥", "column")),
                    ("foundations", ("기초", "footing", "foundation")), ("slabs", ("슬래브", "슬라브", "slab")),
                    ("stairs", ("계단", "stair")), ("beams", ("보일람", "보배근", "girder", "beam")))
SCHEDULE_WORDS = ("일람표", "schedule")


def _compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or ""))).casefold()


def layer_category(layer):
    if not layer or not NAME_LAYER.search(layer):
        return None
    return next((category for category, pattern in LAYER_CATEGORIES if re.search(pattern, layer, re.I)), None)


def title_category(title):
    compact = _compact(title)
    if not compact:
        return None
    return next((category for category, words in TITLE_CATEGORIES if any(w in compact for w in words)), None)


def _levels(text):
    compact = _compact(text)
    if "기초" in compact and "일람" not in compact:
        return ["FDN"]  # a foundation plan is one level, whichever floor it sits on
    span = re.search(r"(지하|지상)?(\d+)층?~(지하|지상)?(\d+)층", compact)
    if span:
        low_basement = span.group(1) == "지하"
        high_basement = (span.group(3) or span.group(1)) == "지하"
        low, high = int(span.group(2)), int(span.group(4))
        if not low_basement and not high_basement and low <= high:
            return [str(n) for n in range(low, high + 1)]
        if low_basement and high_basement:
            return ["B" + str(n) for n in range(max(low, high), min(low, high) - 1, -1)]
        return None
    single = re.findall(r"(지하|지상)?(\d+)층", compact)
    if len(single) == 1:
        prefix, number = single[0]
        return [("B" if prefix == "지하" else "") + str(int(number))]
    if not single and "지붕" in compact and "옥탑" not in compact:
        return ["R"]
    return None


def parse_zone_levels(zone):
    """An AI zone ("지하1층", "1층", "기준층(2~15층)") as levels; unknown stays None."""
    return _levels(zone)


def parse_sheet_scope(title):
    compact = _compact(title)
    section = re.search(r"(\d{2,4})동", compact)
    if section:
        section = section.group(1) + "동"
    elif "지하주차장" in compact:
        section = "지하주차장"
    elif "주차장" in compact:
        section = "주차장"
    else:
        section = None
    if any(word in compact for word in SCHEDULE_WORDS):
        kind = "schedule"
    elif "단위세대" in compact:
        kind = "unit_type_plan"
    elif "평면도" in compact or "기초" in compact or "주심도" in compact:
        kind = "floor_plan"  # 주심도: the column layout of a floor, often the only sheet labelling its columns
    else:
        kind = "other"
    return {"section": section, "levels": _levels(title) if kind == "floor_plan" else None, "kind": kind}


def _section_match(member_section, sheet_section):
    a, b = _compact(member_section), _compact(sheet_section)
    if not a or a in ("미상", "전체") or not b:
        return True
    return a == b or a in b or b in a


def _compact_row(row):
    """A schedule row as stored: values plus only the keys that say something."""
    kept = {"values": row.get("values") or {}}
    for key in ("position", "levels_text"):
        if row.get(key):
            kept[key] = row[key]
    if row.get("ditto"):
        kept["ditto"] = row["ditto"]
    return kept


def _place(ref, plans):
    """Section and levels of a placement; older results stored them on the placement itself."""
    plan = plans[ref["plan"]] if isinstance(ref.get("plan"), int) and 0 <= ref["plan"] < len(plans) else {}
    return dict(ref, section=ref.get("section", plan.get("section")), levels=ref.get("levels", plan.get("levels")))


def _geometry_summary(geometry):
    """Per-family totals of a plan's measured linework (the per-mark values sit on placements)."""
    if not geometry:
        return None
    return {family: {"measured_mm": data["measured_mm"], "labelled_mm": data["labelled_mm"],
                     "unlabelled": data["unlabelled"]}
            for family, data in geometry.items() if family in ("beams", "walls")} or None


def _plan_area(scope, title):
    return schedules.area_of(scope.get("section")) or schedules.area_of(title)


def build_member_links(cad_data):
    sheets_by_file = {f: d.get("sheets") or [] for f, d in (cad_data or {}).items() if isinstance(d, dict)}
    index_entries = [e for d in (cad_data or {}).values() if isinstance(d, dict) for e in d.get("index_entries") or []]
    registry = sid.build_sheet_registry(sheets_by_file, index_entries=index_entries)
    rows, plans, row_sets, row_set_index, plan_geometry = {}, [], [], {}, []

    def row_set(table_rows):
        """Schedule rows are stored once; many marks share the same rows."""
        compact = [_compact_row(r) for r in table_rows]
        key = json.dumps(compact, ensure_ascii=False, sort_keys=True)
        if key not in row_set_index:
            row_set_index[key] = len(row_sets)
            row_sets.append(compact)
        return row_set_index[key]

    def plan_ref(slot, sheet, scope):
        """Sheet details live once in `plans`; placements carry its index and number."""
        title = sheet.get("drawing_title") or slot.get("index_title")
        plans.append({"drawing_number": sheet.get("drawing_number"), "drawing_title": sheet.get("drawing_title"),
                      "index_title": slot.get("index_title"), "file": sheet.get("file"),
                      "frame_handle": sheet.get("frame_handle"), "section": scope["section"],
                      "levels": scope["levels"], "kind": scope["kind"], "labelled_marks": 0,
                      "area": _plan_area(scope, slot.get("index_title") or title),
                      "notes": [dict(n) for n in sheet.get("notes") or []], "specs": list(sheet.get("specs") or []),
                      "reference_copy_labels": 0, "labels_in_blocks": 0,
                      "geometry": _geometry_summary(sheet.get("geometry"))})
        plan_geometry.append(sheet.get("geometry") or {})
        return len(plans) - 1

    def row(category, mark):
        return rows.setdefault((category, mark), {"category": category, "mark": mark, "definitions": [], "specs": [],
                                                   "occurrences": [], "typical_plans": [], "reference_copies": [],
                                                   "unlabelled_default_plans": [], "flags": []})

    def flag(target, name):
        if name not in target["flags"]:
            target["flags"].append(name)

    slots = [slot for sequence in registry["sequence"].values() for slot in sequence if slot.get("cad_sheet")]
    schedule_slots, plan_slots = [], []
    for slot in slots:
        sheet = slot["cad_sheet"]
        scope = parse_sheet_scope(sheet.get("drawing_title") or slot.get("index_title"))
        if any(word in _compact(slot.get("index_title")) for word in SCHEDULE_WORDS):
            scope["kind"] = "schedule"
        if scope["kind"] == "schedule":
            schedule_slots.append((plan_ref(slot, sheet, scope), sheet, slot, scope))
        if scope["kind"] in ("floor_plan", "unit_type_plan") or sheet.get("plans_title") and sheet.get("parts"):
            # a frame drawing several floors under their own captions: one plan per caption, so
            # each floor's marks stay its own (the basement's beams apart from the ground floor's)
            for part in sheet.get("parts") or [sheet]:
                part_scope = parse_sheet_scope(part.get("drawing_title")) if part is not sheet else scope
                plan_slots.append((plan_ref(slot, part, part_scope), part, slot, part_scope))
            details = [t for t in sheet.get("tables") or [] if t.get("layout") == "wall_bar_detail"]
            if details and scope["kind"] != "schedule":  # "W1 벽체 배근도" drawn beside the plan: a schedule row
                schedule_slots.append((plan_slots[-1][0], dict(sheet, tables=details, marks=[]), slot, scope))

    # What the schedules define each mark as: a label on a plain layer ("0", inside a block of
    # marks) is read by that when its layer says nothing
    defined_as = {}
    for _plan, sheet, _slot, _scope in schedule_slots:
        for table in sheet.get("tables") or []:
            if table.get("category") in CATEGORIES and table.get("mark"):
                defined_as.setdefault(table["mark"], set()).add(table["category"])

    # Plan labels per member-name layer, before deciding which of them are counted.
    labels, placed, placed_levels = [], {}, {}
    for plan, sheet, _slot, scope in plan_slots:
        for entry in sheet.get("marks") or []:
            layered = {}
            for layer, count in entry["layers"].items():
                category = layer_category(layer)
                if not category and sid.plain_label_layer(layer) and len(defined_as.get(entry["mark"], ())) == 1:
                    category = next(iter(defined_as[entry["mark"]]))
                if category:
                    layered[category] = layered.get(category, 0) + count
            if not layered:
                continue
            category = max(layered, key=layered.get)
            labels.append((plan, entry["mark"], category, layered[category], scope,
                           min(entry.get("in_blocks", 0), layered[category])))
            placed.setdefault(entry["mark"], set()).add(category)
            placed_levels.setdefault(entry["mark"], set()).update(scope["levels"] or [])

    # Schedule marks: a level-prefixed mark defines the plain label on that level.
    homes, defined = {}, []
    for plan, sheet, slot, scope in schedule_slots:
        area = schedules.area_of(slot.get("index_title")) or schedules.area_of(sheet.get("drawing_title"))
        tables = {}
        for table in sheet.get("tables") or []:
            tables.setdefault(table["mark"], []).append(table)
        marks = list(dict.fromkeys([entry["mark"] for entry in sheet.get("marks") or []] + list(tables)))
        plans[plan]["table_labels"] = {k: v for t in sheet.get("tables") or [] for k, v in (t.get("labels") or {}).items()}
        for mark in marks:
            target, levels = mark, None
            prefixed = schedules.level_prefix(mark)
            if mark not in placed and prefixed and prefixed[1] in placed and prefixed[0] in placed_levels.get(prefixed[1], ()):
                target, levels = prefixed[1], [prefixed[0]]
            homes.setdefault(target, set()).add(area)
            defined.append((plan, sheet, slot, scope, mark, target, levels, tables.get(mark) or []))

    for plan, mark, category, count, scope, in_blocks in labels:
        info = plans[plan]
        referenced = {n["area"] for n in info["notes"] if n["kind"] == "reference" and n.get("area")} - {info["area"]}
        home = homes.get(mark, set()) - {None}
        target = row(category, mark)
        ref = {"plan": plan, "drawing_number": info["drawing_number"], "count": count}
        measured = ((plan_geometry[plan].get(category) or {}).get("marks") or {}).get(mark)
        if measured:
            ref["measured"] = measured  # CAD linework lengths of this mark on this plan
        if in_blocks:
            ref["in_blocks"] = in_blocks
            info["labels_in_blocks"] += in_blocks
        if referenced and home and home <= referenced:
            ref["note"] = next(n["text"] for n in info["notes"] if n["kind"] == "reference" and n.get("area") in home)
            target["reference_copies"].append(ref)
            info["reference_copy_labels"] += count
            continue
        info["labelled_marks"] += count
        if scope["kind"] == "floor_plan":
            target["occurrences"].append(ref)  # section and levels live on plans[ref["plan"]]
        else:
            target["typical_plans"].append(ref)

    for plan, sheet, slot, scope, mark, target_mark, levels, tables in defined:
        on_plans = placed.get(target_mark)
        table_category = next((t["category"] for t in tables if t.get("category")), None)
        if table_category == "foundations" and (title_category(sheet.get("drawing_title")) == "slabs" or (
                schedules.SLAB_MARK.match(target_mark) and not schedules.is_foundation_title(sheet.get("drawing_title"))
                and (sheet.get("slab_thickness") or {}).get("marks", {}).get(mark))):
            table_category = "slabs"  # bars and a thickness without stirrups: a slab list reads like a mat's
        if on_plans and len(on_plans) == 1:
            category = next(iter(on_plans))
        else:
            category = (table_category or title_category(slot.get("index_title"))
                        or title_category(sheet.get("drawing_title")) or "unknown")
        target = row(category, target_mark)
        definition = {"plan": plan, "drawing_number": sheet.get("drawing_number")}
        if target_mark != mark:
            definition.update(schedule_mark=mark, levels=levels)
        if definition not in target["definitions"]:
            target["definitions"].append(definition)
        for table in tables:
            spec = {"plan": plan, "drawing_number": sheet.get("drawing_number"), "schedule_mark": mark,
                    "category": table.get("category"), "layout": table.get("layout"),
                    "rows": row_set(table.get("rows") or [])}
            if levels:
                spec["levels"] = levels
            target["specs"].append(spec)
        title_categories = {c for c in (title_category(sheet.get("drawing_title")), title_category(slot.get("index_title"))) if c}
        if title_categories and (category not in title_categories or len(title_categories) > 1):
            flag(target, "schedule_category_differs")
        if table_category and table_category != category:
            flag(target, "table_category_differs")

    for plan, info in enumerate(plans):
        for note in info["notes"]:
            if note["kind"] != "unlabelled_default" or not note.get("mark"):
                continue
            categories = [note["category"]] if note.get("category") else sorted(placed.get(note["mark"], ())) or ["unknown"]
            for category in categories:
                target = row(category, note["mark"])
                target["unlabelled_default_plans"].append({"plan": plan, "drawing_number": info["drawing_number"],
                                                            "note": note["text"]})
                flag(target, "unlabelled_default_on_plans")
        if info["kind"] in ("floor_plan", "unit_type_plan"):
            info["status"] = ("labelled" if info["labelled_marks"] else "reference_copies_only" if info["reference_copy_labels"]
                              else "specs_only" if info["specs"] else "no_member_labels")
        else:
            info["status"] = "schedule" if info["kind"] == "schedule" else None

    for target in rows.values():
        known = [o for o in target["occurrences"] if plans[o["plan"]]["levels"]]
        target["label_total_known_part"] = sum(o["count"] * len(plans[o["plan"]]["levels"]) for o in known)
        target["label_total"] = target["label_total_known_part"] if len(known) == len(target["occurrences"]) else None
        if len(known) != len(target["occurrences"]):
            flag(target, "floor_count_unknown")
        if target["definitions"] and not target["occurrences"]:
            flag(target, "defined_not_on_plans")
        if (target["occurrences"] or target["typical_plans"]) and not target["definitions"]:
            flag(target, "on_plans_not_defined")
        if target["reference_copies"]:
            flag(target, "reference_copies_not_counted")
        areas = {plans[o["plan"]]["area"] for o in target["occurrences"]} - {None}
        if len(areas) > 1 and not (homes.get(target["mark"], set()) - {None}):
            flag(target, "placed_in_two_areas")
    ordered = sorted(rows.values(), key=lambda r: (CATEGORIES.index(r["category"]) if r["category"] in CATEGORIES else 99,
                                                    re.sub(r"\d+", lambda m: m.group().zfill(6), r["mark"])))
    slab_marks, slab_defaults, slab_sources, slab_files = {}, [], [], {}
    for file, sheets in sheets_by_file.items():
        for sheet in sheets:
            found = sheet.get("slab_thickness") or {}
            if found:
                slab_sources.append(sheet.get("drawing_number"))
                kept = slab_files.setdefault(file, {"marks": {}, "default": None})
                kept["marks"].update({m: mm for m, mm in (found.get("marks") or {}).items() if m not in kept["marks"]})
                kept["default"] = kept["default"] or found.get("default")
            for mark, mm in (found.get("marks") or {}).items():
                slab_marks.setdefault(mark, mm)
            if found.get("default"):
                slab_defaults.append(found["default"])
    slab_thickness = None
    if slab_marks or slab_defaults:
        slab_thickness = {"marks": slab_marks,
                          "default": max(set(slab_defaults), key=slab_defaults.count) if slab_defaults else None,
                          "sources": sorted({s for s in slab_sources if s}), "files": slab_files}
    grade_rules = [tuple(rule) for sheets in sheets_by_file.values() for sheet in sheets for rule in sheet.get("rebar_grades") or []]
    grades = schedules.rebar_grade_tables(grade_rules)
    return {"schema": "quantity_member_links_v2", "marks": ordered, "plans": plans, "schedule_rows": row_sets,
            "issues": registry["issues"], "quantity_verified": False, "slab_thickness": slab_thickness,
            "rebar_grade_table": grades["general"], "rebar_grade_transfer": grades["transfer"]}


def own_sets(links):
    """Files that hold the floor plans and the schedules of one building together ("301동 근생 구조도"):
    what they define is theirs, whatever another building of the site calls by the same mark."""
    kinds, sections = {}, {}
    for plan in (links or {}).get("plans") or []:
        if plan.get("file"):
            kinds.setdefault(plan["file"], set()).add(plan.get("kind"))
            if plan.get("kind") == "floor_plan":
                sections.setdefault(plan["file"], set()).add(plan.get("section"))
    return {file for file, found in kinds.items() if {"floor_plan", "schedule"} <= found and len(sections[file]) == 1}


_DONGS = re.compile(r"(?<!\d)(\d{3,4}(?:\s*[,.·~∼\-]\s*\d{3,4})*)\s*동")


def _file_rank(file, name):
    """How near a drawing file stands to a building by its name: 0 it names the building, 1 it names
    none (the site's common sheets), 2 it is another building's."""
    text = unicodedata.normalize("NFC", os.path.basename(file or ""))
    dongs = set()
    for found in _DONGS.findall(text):
        numbers = [int(n) for n in re.findall(r"\d+", found)]
        dongs.update(numbers)
        if re.search(r"[~∼\-]", found):
            dongs.update(range(min(numbers), min(max(numbers), min(numbers) + 60) + 1))
    parking, number = "주차장" in text, re.match(r"(\d{3,4})동", name or "")
    if name == "지하주차장":
        return 0 if parking else 2 if dongs else 1
    if number:
        return 0 if int(number.group(1)) in dongs else 2 if dongs or parking else 1
    return 1


def own_links(links, building):
    """The links as one building reads them: a mark defined in several places by the schedules of its
    own set when it has one, else without those of the other buildings' sets, the schedules in files
    named after the building first ("1S1" is 250 mm in the parking deck's list and 150 mm in a
    tower's); notes for unmarked members and slab thicknesses the same way. The links themselves
    when nothing tells the files apart."""
    if not building:
        return links
    sets, plans = own_sets(links), links.get("plans") or []
    ranks = {file: _file_rank(file, building.get("name")) for file in {p.get("file") for p in plans}}
    if not sets and len(set(ranks.values())) < 2:
        return links
    sheets = {level.get("sheet") for level in building.get("levels") or []}
    mine = {p["file"] for p in plans if p.get("file") in sets and p.get("kind") == "floor_plan" and p.get("drawing_number") in sheets
            and (p.get("section") or "") in (building.get("name") or "")}
    if mine == {p.get("file") for p in plans}:
        return links

    def file_of(ref):
        index = ref.get("plan")
        return plans[index].get("file") if isinstance(index, int) and 0 <= index < len(plans) else None

    def ours(ref):
        return file_of(ref) in mine if mine else file_of(ref) not in sets
    marks = []
    for item in links.get("marks") or []:
        specs, notes = item.get("specs") or [], item.get("unlabelled_default_plans") or []
        kept = sorted([spec for spec in specs if ours(spec)] or specs, key=lambda spec: ranks.get(file_of(spec), 1))
        noted = [note for note in notes if ours(note)]
        placed = [o for o in item.get("occurrences") or [] if ours(o)] if mine else item.get("occurrences")
        if kept != specs or len(noted) != len(notes) or placed is not None and len(placed) != len(item.get("occurrences") or []):
            item = dict(item, specs=kept, unlabelled_default_plans=noted, occurrences=placed)
            if mine:
                item.pop("label_total", None)
        marks.append(item)
    slab = links.get("slab_thickness")
    files = (slab or {}).get("files") or {}
    theirs = {file: found for file, found in files.items() if (file in mine if mine else file not in sets)}
    if theirs and (len(theirs) != len(files) or len({ranks.get(file, 1) for file in theirs}) > 1):
        first, defaults = {}, [found["default"] for found in theirs.values() if found.get("default")]
        for file in sorted(theirs, key=lambda file: ranks.get(file, 1)):
            for mark, mm in theirs[file]["marks"].items():
                first.setdefault(mark, mm)
        slab = dict(slab, marks=first, default=max(set(defaults), key=defaults.count) if defaults else None, files=theirs)
    # the notes of a foundation plan ("MAT THK : 1000") are of its own building
    own = [plan if not plan.get("specs") or (plan.get("file") in mine if mine else plan.get("file") not in sets) else dict(plan, specs=[])
           for plan in plans]
    return dict(links, marks=marks, slab_thickness=slab, plans=own)


def spec_rows(spec, matrix):
    """Rows of one schedule spec; `rows` is an index into matrix["schedule_rows"]."""
    rows = spec.get("rows")
    if isinstance(rows, int) and not isinstance(rows, bool):
        pool = (matrix or {}).get("schedule_rows") or []
        return pool[rows] if 0 <= rows < len(pool) else []
    return rows or []


_NOTES = {
    "count_matches": "CAD 평면 표기 {cad}개와 같습니다({plans}). 실제 개수 확인은 필요합니다.",
    "count_differs": "AI {ai}개, CAD 평면 표기 {cad}개({plans}) — 확인이 필요합니다.",
    "cad_counts_vary_by_floor": "층별 CAD 평면 표기 개수가 다릅니다({plans}) — 층별로 나눠 확인해 주세요.",
    "no_matching_cad_plan": "같은 동·층의 CAD 평면도에서 이 부호 표기를 찾지 못했습니다(표기된 도면: {plans}).",
    "mark_not_on_cad_plans": "CAD 평면도에서 이 부호 표기를 찾지 못했습니다.",
    "zone_unknown": "층 정보를 해석하지 못해 CAD 평면 표기와 비교하지 못했습니다.",
    "no_cad_plan_marks": "비교할 CAD 평면도 부호 근거가 없습니다.",
    "reference_copy_only": "같은 동·층 평면({copies})의 이 부호는 다른 영역 참고용 표기라 세지 않았습니다(주기: {note}). "
                           "해당 영역 평면도({plans})로 확인해 주세요.",
    "foundation_plan_specs": "기초 평면({specs_plans})에 부재 표기 대신 문구가 있습니다: {specs}.",
}


def _plan_names(occurrences):
    return ", ".join(sorted({o["drawing_number"] or "?" for o in occurrences})) or "-"


def _overlaps(levels, other):
    return bool(levels and other and set(levels) & set(other))


def _foundation_specs(item, plans, section):
    """Spec texts of label-less foundation plans in the member's section, and the AI rebar check."""
    found = [(index, plan) for index, plan in enumerate(plans) if plan.get("kind") == "floor_plan"
             and "FDN" in (plan.get("levels") or []) and plan.get("specs") and _section_match(section, plan.get("section"))]
    if not found:
        return None
    specs = [spec for _index, plan in found for spec in plan["specs"]]
    shown = ", ".join(((spec["label"] + " ") if spec.get("label") else "") + spec["text"]
                      + (f" ×{spec['count']}" if spec["count"] > 1 else "") for spec in specs[:6])
    extra = ""
    ai = schedules.parse_spaced(f"{item.get('rebar_size') or ''}@{schedules._mm(item.get('rebar_spacing_m')) or ''}")
    if ai:
        same = any(schedules.parse_spaced(spec["text"]) == ai for spec in specs if spec["kind"] == "rebar")
        extra = (f" AI 배근 D{ai[0]}@{ai[1]}과 같은 문구가 있습니다." if same
                 else f" AI 배근 D{ai[0]}@{ai[1]}은 이 문구에 없습니다.")
    return {"plans": [{"plan": index, "drawing_number": plan["drawing_number"]} for index, plan in found],
            "text": shown, "extra": extra}


def attach_plan_evidence(members, matrix):
    """Add CAD label evidence to each member; counts are compared, never replaced."""
    index = {(row["category"], row["mark"]): row for row in (matrix or {}).get("marks", [])}
    plans = (matrix or {}).get("plans", [])
    has_marks = any(plan.get("labelled_marks") or plan.get("reference_copy_labels") for plan in plans)
    for category in CATEGORIES:
        for item in members.get(category) or []:
            if not isinstance(item, dict):
                continue
            mark = sid.normalize_mark(item.get("mark")) or re.sub(r"\s+", "", str(item.get("mark") or "")).upper()
            evidence = {"status": None, "ai_count": item.get("count"), "cad_count": None, "cad_floors": None,
                        "plans": [], "flags": [], "quantity_verified": False}
            row = index.get((category, mark))
            occurrences = [_place(o, plans) for o in (row or {}).get("occurrences") or []]
            levels = ["FDN"] if category == "foundations" else parse_zone_levels(item.get("zone"))
            note_values = {}
            if not has_marks:
                evidence["status"] = "no_cad_plan_marks"
            elif not occurrences:
                evidence["status"] = "mark_not_on_cad_plans"
                if row and row.get("typical_plans"):
                    evidence["flags"].append("on_typical_plans_only")
            else:
                candidates = [o for o in occurrences if _section_match(item.get("section"), o["section"])]
                if levels is None:
                    evidence["status"] = "zone_unknown"
                    evidence["plans"] = candidates
                else:
                    overlapping = [o for o in candidates if _overlaps(o["levels"], levels)]
                    if not overlapping:
                        evidence["status"] = "no_matching_cad_plan"
                        evidence["plans"] = candidates
                    else:
                        evidence["plans"] = overlapping
                        counts = {o["count"] for o in overlapping}
                        covered = set().union(*(set(o["levels"]) for o in overlapping)) & set(levels)
                        evidence["cad_floors"] = len(covered)
                        if len(counts) > 1:
                            evidence["status"] = "cad_counts_vary_by_floor"
                        else:
                            evidence["cad_count"] = counts.pop()
                            evidence["status"] = ("count_matches" if item.get("count") == evidence["cad_count"]
                                                  else "count_differs")
                        repeat = item.get("floor_repeat_count")
                        if isinstance(repeat, int) and not isinstance(repeat, bool) and repeat != evidence["cad_floors"]:
                            evidence["flags"].append("floor_repeat_differs")
            if evidence["status"] in ("mark_not_on_cad_plans", "no_matching_cad_plan") and row and levels is not None:
                copies = [c for c in map(lambda c: _place(c, plans), row.get("reference_copies") or [])
                          if _section_match(item.get("section"), c["section"]) and _overlaps(c["levels"], levels)]
                if copies:
                    evidence["status"] = "reference_copy_only"
                    evidence["reference_copies"] = [{k: c[k] for k in ("plan", "drawing_number", "count")} for c in copies]
                    evidence["plans"] = [o for o in occurrences if _overlaps(o["levels"], levels)] or occurrences
                    note_values.update(copies=_plan_names(copies), note=copies[0].get("note") or "-")
            if evidence["status"] in ("mark_not_on_cad_plans", "no_matching_cad_plan", "no_cad_plan_marks") \
                    and category == "foundations":
                found = _foundation_specs(item, plans, item.get("section"))
                if found:
                    evidence["status"] = "foundation_plan_specs"
                    evidence["spec_plans"] = found["plans"]
                    note_values.update(specs_plans=_plan_names(found["plans"]), specs=found["text"])
                    note_values["extra"] = found["extra"]
            note = _NOTES[evidence["status"]].format(ai=evidence["ai_count"], cad=evidence["cad_count"],
                                                     plans=_plan_names(evidence["plans"]),
                                                     **{k: v for k, v in note_values.items() if k != "extra"})
            note += note_values.get("extra", "")
            if "floor_repeat_differs" in evidence["flags"]:
                note += f" 반복 층수: AI {item.get('floor_repeat_count')}개 층, 도면명 기준 {evidence['cad_floors']}개 층."
            defaults = [d for d in map(lambda d: _place(d, plans), (row or {}).get("unlabelled_default_plans") or [])
                        if _section_match(item.get("section"), d["section"]) and (levels is None or _overlaps(d["levels"], levels))]
            if defaults and evidence["status"] not in ("no_cad_plan_marks",):
                evidence["flags"].append("unlabelled_default")
                note += (f" 평면 주기({_plan_names(defaults)})에 따르면 표기가 없는 부재도 이 부호입니다"
                         f"(\"{defaults[0]['note']}\") — 표기 개수보다 실제 개수가 많을 수 있습니다.")
            evidence["plans"] = [{k: o[k] for k in ("plan", "drawing_number", "count", "section", "levels") if k in o}
                                 for o in evidence["plans"]]
            evidence["note"] = note
            item["plan_evidence"] = evidence
    return members


def _member_specs(row_index, category, mark, levels):
    row = row_index.get((category, mark))
    if row and row.get("specs"):
        return row["specs"], levels
    prefixed = schedules.level_prefix(mark)
    if prefixed:
        base = row_index.get((category, prefixed[1]))
        if base:
            return [spec for spec in base.get("specs") or [] if spec.get("levels") and prefixed[0] in spec["levels"]], [prefixed[0]]
    return (row or {}).get("specs") or [], levels


def attach_schedule_evidence(members, matrix):
    """Compare extracted section and rebar values with CAD schedule rows of the same mark."""
    row_index = {(row["category"], row["mark"]): row for row in (matrix or {}).get("marks", [])}
    plans = (matrix or {}).get("plans", [])
    has_specs = any(row.get("specs") for row in row_index.values())
    for category in CATEGORIES:
        for item in members.get(category) or []:
            if not isinstance(item, dict):
                continue
            if not has_specs:
                evidence = {"status": "no_schedule_tables", "sheets": [], "fields": [], "flags": [], "quantity_verified": False}
            else:
                mark = schedules.schedule_mark(item.get("mark")) or re.sub(r"\s+", "", str(item.get("mark") or "")).upper()
                levels = None if category == "foundations" else parse_zone_levels(item.get("zone"))
                specs, levels = _member_specs(row_index, category, mark, levels)
                specs = [dict(spec, section=_place(spec, plans)["section"], rows=spec_rows(spec, matrix)) for spec in specs]
                evidence = schedules.schedule_evidence(category, item, specs, levels, _section_match)
            evidence["note"] = schedules.note_for(evidence)
            item["schedule_evidence"] = evidence
    return members


_GEOMETRY_NOTES = {
    "length_matches": "CAD 실측 길이 {cad}와 AI 길이 합계 {ai}가 같습니다(5% 이내).",
    "length_differs": "CAD 실측 길이 {cad}, AI 길이 합계 {ai} — {diff}% 차이, 확인이 필요합니다.",
    "cad_length_only": "CAD 실측 길이 {cad}입니다(AI 길이 없음).",
    "cad_lengths_vary_by_floor": "층별 CAD 실측 길이가 다릅니다({cad}) — 층별로 나눠 확인해 주세요.",
    "no_cad_length": "같은 동·층 CAD 평면에서 이 부호의 선 길이를 재지 못했습니다.",
}


def _width_text(widths):
    parts = sorted(((int(w), length) for w, length in (widths or {}).items()), key=lambda p: -p[1])
    return ", ".join(f"{w}mm {length / 1000:.1f}m" for w, length in parts[:3])


def _schedule_width(category, item, row_index, matrix):
    """Beam width (b of "b X h") or wall thickness from the schedule rows of this mark, in mm."""
    from . import quantity_schedules as schedules
    mark = schedules.schedule_mark(item.get("mark")) or str(item.get("mark") or "").upper()
    specs, levels = _member_specs(row_index, category, mark, parse_zone_levels(item.get("zone")))
    if levels is not None:  # a level-prefixed schedule mark ("-1G1", "RG1") applies to its own level only
        specs = [spec for spec in specs if not spec.get("levels") or set(spec["levels"]) & set(levels)]
    values = set()
    for spec in specs:
        for row in spec_rows(spec, matrix):
            row_levels = schedules.parse_level_text(row["levels_text"]) if row.get("levels_text") else None
            if levels and row_levels and not set(levels) & set(row_levels):
                continue
            if category == "beams":
                size = schedules.parse_size(row["values"].get("size"))
                match = re.search(r"(\d[\d,]*)\s*[X×x*]", str(row["values"].get("size") or ""))
                value = int(match.group(1).replace(",", "")) if size and match else None
            else:
                value = schedules.parse_mm(row["values"].get("thickness"))
            if value:
                values.add(value)
    return sorted(values)


def attach_geometry_evidence(members, matrix):
    """Compare extracted beam/wall lengths and widths with CAD linework measured on the same plans."""
    matrix = matrix or {}
    plans = matrix.get("plans", [])
    index = {(row["category"], row["mark"]): row for row in matrix.get("marks", [])}
    for category in ("beams", "walls"):
        for item in members.get(category) or []:
            if not isinstance(item, dict):
                continue
            mark = sid.normalize_mark(item.get("mark")) or re.sub(r"\s+", "", str(item.get("mark") or "")).upper()
            row = index.get((category, mark))
            levels = parse_zone_levels(item.get("zone"))
            evidence = {"status": "no_cad_length", "cad_length_m": None, "ai_length_m": None, "cad_runs": None,
                        "widths": {}, "schedule_width_mm": _schedule_width(category, item, index, matrix),
                        "plans": [], "quantity_verified": False}
            matched = []
            if row and levels is not None:
                for occurrence in row.get("occurrences") or []:
                    placed = _place(occurrence, plans)
                    if (occurrence.get("measured") and _section_match(item.get("section"), placed["section"])
                            and _overlaps(placed["levels"], levels)):
                        matched.append(placed)
            if matched:
                lengths = sorted({round(o["measured"]["length_mm"] / 1000.0, 1) for o in matched})
                evidence["plans"] = [{"plan": o["plan"], "drawing_number": o["drawing_number"],
                                      "length_m": round(o["measured"]["length_mm"] / 1000.0, 1),
                                      "runs": o["measured"]["runs"]} for o in matched]
                widths = Counter()
                for o in matched:
                    widths.update({w: v for w, v in o["measured"]["widths"].items()})
                evidence["widths"] = dict(widths.most_common(4))
                if len(lengths) > 1:
                    evidence["status"] = "cad_lengths_vary_by_floor"
                else:
                    evidence["cad_length_m"] = lengths[0]
                    evidence["cad_runs"] = matched[0]["measured"]["runs"]
                    length, count = item.get("length_m"), item.get("count")
                    numeric = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
                    if numeric(length) and numeric(count) and lengths[0] > 0:
                        evidence["ai_length_m"] = round(length * count, 1)
                        diff = abs(evidence["ai_length_m"] - lengths[0]) / lengths[0]
                        evidence["status"] = "length_matches" if diff <= 0.05 else "length_differs"
                        evidence["difference_pct"] = round(diff * 100)
                    else:
                        evidence["status"] = "cad_length_only"
            cad = (f"{evidence['cad_length_m']}m" if evidence["cad_length_m"] is not None
                   else ", ".join(f"{p['drawing_number']} {p['length_m']}m" for p in evidence["plans"]) or "-")
            note = _GEOMETRY_NOTES[evidence["status"]].format(cad=cad, ai=f"{evidence['ai_length_m']}m",
                                                              diff=evidence.get("difference_pct"))
            if evidence["widths"]:
                label = "폭" if category == "beams" else "두께"
                note += f" 잰 {label}: {_width_text(evidence['widths'])}."
                schedule = evidence["schedule_width_mm"]
                if schedule:
                    total = sum(evidence["widths"].values()) or 1
                    other = sum(v for w, v in evidence["widths"].items() if all(abs(int(w) - s) > 10 for s in schedule))
                    named = ", ".join(map(str, schedule)) + "mm"
                    if other >= 0.5 * total:
                        note += (f" 잰 길이의 {round(100 * other / total)}%가 일람표 {label} {named}와 다릅니다"
                                 f" — 평면에 그려진 {label} 또는 부호 배정을 확인해 주세요.")
                        evidence["width_differs_from_schedule"] = True
                    elif other:
                        note += f" 일람표 {label} {named}와 다른 조각 {other / 1000:.1f}m가 섞여 있습니다."
            evidence["note"] = note
            item["geometry_evidence"] = evidence
    return members
