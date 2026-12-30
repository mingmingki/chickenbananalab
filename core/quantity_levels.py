"""Floor levels and storey heights read from CAD, and height evidence for members.

Two kinds of level marks are read from each identified frame:
  elevation marks  a floor name paired with an elevation, "3층 바닥" beside "(EL+22.30)"
                   (or one text such as "GL±0=EL+16.20"), as on building elevations and sections;
  section marks    floor names on level lines of a section detail ("지하1층 SL", "주차장 지붕 SL",
                   "GL."); storey heights are the drawn distances between neighbouring lines.
The sheet title gives the section (101동, 주차장); a detail that names 주동 applies to the
buildings. Storey height of a level = elevation of the next level up minus its own. When
both kinds exist for one level and differ, the difference is reported. Heights are
floor-to-floor values from the drawings, not verified quantities.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict

EL_VALUE = re.compile(r"(?:EL|(?<![A-Z])S\.?L|(?<![A-Z\d])F\.?L)\.?\s*[=:]?\s*(?P<sign>[+＋\-−±])?\s*"
                      r"(?P<value>\d+(?:,\d{3})*(?:\.\d+)?)", re.I)
GL_DATUM = re.compile(r"G\.?\s*L\s*[±+]\s*0(?![.\d])", re.I)  # "GL±0=EL+16.20": the site's datum ground
SECTION_MARK = re.compile(r"\bS\.?L\b|^\s*G\.?\s*L\.?\s*$|\bF\.?L\b", re.I)
# a legend pairing a building's ground with its ground floor: "GL = EL+10.40 / 1FL+11.00"
GROUND_PAIR = re.compile(r"G\.?\s*L\s*[=:]?\s*(?:E\.?L\.?)?\s*(?P<gl>[+\-]?\s*\d+(?:\.\d+)?)\s*[/,]\s*"
                         r"(?:1\s*F\.?\s*L|1\s*층\s*(?:F\.?L|바닥)?)\s*[=:]?\s*(?P<fl>[+\-]?\s*\d+(?:\.\d+)?)", re.I)
TOLERANCE_M = 0.02
MAX_FLOOR = 99
TYPICAL_STOREY_M = (2.4, 4.5)  # unmarked floors between two marked ones share the gap only in this range


def _norm(text):
    return unicodedata.normalize("NFKC", str(text or "")).strip()


def level_key(text):
    """B2 / 1 / R (roof) / PH (penthouse) / PHR (penthouse roof) / GL, or None."""
    text = _norm(text)
    compact = re.sub(r"\s+", "", text)
    if "옥탑지붕" in compact:
        return "PHR"
    if "옥탑" in compact:
        return "PH"
    if "지붕" in compact:
        return "R"
    match = re.search(r"(지하)?(\d{1,3})층", compact)
    if match and int(match.group(2)) <= MAX_FLOOR:  # "101층 도로" is a 101동 road mistyped
        return ("B" if match.group(1) else "") + str(int(match.group(2)))
    match = re.search(r"\b(B)?(\d{1,2})\s*F(?:L)?\b", text.upper())
    if match:
        return ("B" if match.group(1) else "") + str(int(match.group(2)))
    if re.search(r"G\.?\s*L", text.upper()):
        return "GL"
    return None


def rank(level):
    """Order of levels from the lowest basement to the penthouse roof."""
    if level == "GL":
        return 0.5
    if level.startswith("B"):
        return -int(level[1:])
    if level.isdigit():
        return int(level)
    return {"R": 1000, "PH": 1001, "PHR": 1002}.get(level)


def parse_elevation(text):
    """Metres of a level mark: "EL+22.30", "SL +4.70", "FL-3.60", "G.L +11.00". A legend line naming
    several values ("GL = EL+9.70 / 1FL+10.30") is no level of its own."""
    text = _norm(text)
    found = list(EL_VALUE.finditer(text))
    if len(found) != 1 or len(re.findall(r"\d+\.\d+", text)) > 1:
        return None
    match = found[0]
    value = float(match.group("value").replace(",", ""))
    if value > 500:  # written in millimetres
        value /= 1000.0
    return -value if match.group("sign") in ("-", "−") else value


def section_area(text):
    compact = re.sub(r"\s+", "", _norm(text))
    if "주차장" in compact:
        return "주차장"
    match = re.search(r"(\d{2,4})동", compact)
    if match:
        return match.group(1) + "동"
    if "주동" in compact or "아파트" in compact:
        return "주동"
    return None


def ground_pairs(texts):
    """[(GL, 1st floor level)] in metres from the legend lines of a sloping site ("GL = EL+ 9.70 /
    1FL+10.30", one line per building): each building's ground beside its ground floor."""
    out = []
    for text in texts:
        match = GROUND_PAIR.search(_norm(text["text"]))
        if not match:
            continue
        gl, fl = (float(match.group(k).replace(" ", "")) for k in ("gl", "fl"))
        gl, fl = (v / 1000.0 if abs(v) > 500 else v for v in (gl, fl))
        if abs(fl - gl) <= 3.0 and (round(gl, 3), round(fl, 3)) not in out:
            out.append((round(gl, 3), round(fl, 3)))
    return out


def read_sheet_levels(texts):
    """Elevation marks {level: elevation_m} and section-detail storey heights of one frame."""
    named = [t for t in texts if level_key(t["text"]) and parse_elevation(t["text"]) is None and len(t["text"]) <= 24]
    els = []  # [text, value, key or None, the names beside it]
    for text in texts:
        value = parse_elevation(text["text"])
        if value is None:
            continue
        key, near = level_key(text["text"]), []
        if key is None:
            h = max(float(text.get("h") or 1.0), 1.0)
            near = [u for u in named if abs(u["y"] - text["y"]) <= 2.5 * max(h, u.get("h") or 1.0)
                    and abs(u["x"] - text["x"]) <= 40 * h]
        els.append([text, value, key, near])
    # the sheet's own way of writing a level mark: the name above its "(EL+…)" (or below, or on
    # its line), read from the marks with one name beside them; a mark between two names (a roof
    # just under the G.L line) takes the one on that side
    sides = Counter(_side(text, near[0]) for text, _v, key, near in els if key is None and len(near) == 1)
    side, count = sides.most_common(1)[0] if sides else (None, 0)
    side = side if side and count >= 3 and count >= 0.75 * sum(sides.values()) else None
    for mark in els:
        text, _value, key, near = mark
        if key is None and near:
            same = [u for u in near if _side(text, u) == side] if side else []
            pick = min(same or near, key=lambda u: abs(u["x"] - text["x"]) + abs(u["y"] - text["y"]))
            mark[2] = level_key(pick["text"])
    # one level line of a section drawn twice in its column with two values ("지하1층 바닥" copied
    # onto the roof line): the value the sheet's other columns give stays, the copy is left out
    resolved = [m for m in els if m[2]]
    el_columns = []
    for mark in sorted(resolved, key=lambda m: m[0]["x"]):
        h = max(float(mark[0].get("h") or 1.0), 1.0)
        for column in el_columns:
            if abs(column[0][0]["x"] - mark[0]["x"]) <= 3 * h:
                column.append(mark)
                break
        else:
            el_columns.append([mark])
    sheet_values = defaultdict(Counter)
    for _text, value, key, _near in resolved:
        sheet_values[key][round(value, 3)] += 1
    dropped = set()
    for column in el_columns:
        by_key = defaultdict(list)
        for mark in column:
            by_key[mark[2]].append(mark)
        for key, same in by_key.items():
            if len({round(m[1], 3) for m in same}) > 1:
                keep = max(same, key=lambda m: sheet_values[key][round(m[1], 3)])
                if sheet_values[key][round(keep[1], 3)] > 1:
                    dropped.update(id(m) for m in same if round(m[1], 3) != round(keep[1], 3))
    elevations = defaultdict(Counter)
    for mark in resolved:
        if id(mark) not in dropped:
            elevations[mark[2]][round(mark[1], 3)] += 1
    # a stepped deck roof: each section column gives its roof with the ground line above it
    roof_ground = []
    for column in el_columns:
        roofs = {round(m[1], 3) for m in column if m[2] == "R" and id(m) not in dropped}
        grounds = {round(m[1], 3) for m in column if m[2] == "GL" and id(m) not in dropped}
        if len(roofs) == 1 and len(grounds) == 1:
            pair = [roofs.pop(), grounds.pop()]
            if pair not in roof_ground:
                roof_ground.append(pair)
    datum = Counter(round(parse_elevation(t["text"]), 3) for t in texts
                    if GL_DATUM.search(_norm(t["text"])) and parse_elevation(t["text"]) is not None)
    marks = [t for t in texts if SECTION_MARK.search(_norm(t["text"])) and level_key(t["text"])]
    columns = []
    for mark in sorted(marks, key=lambda t: t["x"]):
        for column in columns:
            if abs(column[0]["x"] - mark["x"]) <= 30 * max(float(mark.get("h") or 1.0), 1.0):
                column.append(mark)
                break
        else:
            columns.append([mark])
    heights = []
    for column in columns:
        ordered = sorted(column, key=lambda t: t["y"])
        for low, high in zip(ordered, ordered[1:]):
            a, b = level_key(low["text"]), level_key(high["text"])
            if a == b or rank(a) is None or rank(b) is None or rank(a) >= rank(b):
                continue
            heights.append({"from": a, "to": b, "height_m": round((high["y"] - low["y"]) / 1000.0, 3),
                            "area": section_area(low["text"]) or section_area(high["text"])})
    result = {}
    if elevations:
        result["elevations"] = {level: values.most_common(1)[0][0] for level, values in elevations.items()}
        conflicts = {level: sorted(values) for level, values in elevations.items()
                     if max(values) - min(values) > TOLERANCE_M}
        if conflicts:
            result["elevation_conflicts"] = conflicts
    unique = []
    for row in heights:
        if row not in unique:
            unique.append(row)
    if unique:
        result["section_heights"] = unique
    pairs = ground_pairs(texts)
    if pairs:
        result["ground_pairs"] = pairs
    if roof_ground and datum:
        result["roof_ground"] = roof_ground
        result["datum_gl"] = datum.most_common(1)[0][0]
    return result or None


SECTION_TITLE = re.compile(r"단면도|입면도")
CHAIN_JOIN_MM = 30.0             # dimensions touching end to end on one line within this are one chain
CHAIN_LINE_MM = 100.0
PARAPET_M = (0.2, 1.8)           # the top link of a chain over the roof slab
STOREY_M = (2.4, 8.0)


def height_chains(dimensions):
    """Chains of dimensions measuring up a section or an elevation, each as its values in metres
    from the top down: small buildings are drawn with "600 / 4,610 / 1,000" beside them and no
    floor names. Only chains of two links or more."""
    links = [d for d in dimensions or () if d.get("axis") == "y" and len(d.get("ends") or ()) == 2 and d["ends"][1] > d["ends"][0]]
    chains = []
    for link in sorted(links, key=lambda d: -d["ends"][1]):
        chain = next((c for c in chains if abs(c[-1]["ends"][0] - link["ends"][1]) <= CHAIN_JOIN_MM
                      and abs(c[-1]["at"] - link["at"]) <= CHAIN_LINE_MM), None)
        if chain:
            chain.append(link)
        else:
            chains.append([link])
    return [[round((d["ends"][1] - d["ends"][0]) / 1000.0, 3) for d in chain] for chain in chains if len(chain) >= 2]


def chain_storeys(chains, storeys):
    """What the height chains of a building with ``storeys`` floors above ground say: {"parapet": m,
    "heights": [the values met for each storey, the top one first]}, or None. A chain counts when
    a parapet tops it and every storey under it has a storey's height."""
    parapets, heights = Counter(), [Counter() for _ in range(storeys)]
    for chain in chains or ():
        if len(chain) < storeys + 1 or not PARAPET_M[0] <= chain[0] <= PARAPET_M[1]:
            continue
        found = chain[1:storeys + 1]
        if all(STOREY_M[0] <= h <= STOREY_M[1] for h in found):
            parapets[chain[0]] += 1
            for counter, h in zip(heights, found):
                counter[h] += 1
    if not parapets:
        return None
    return {"parapet": parapets.most_common(1)[0][0], "heights": [sorted(counter) for counter in heights]}


def stepped_heights(values, marks, tolerance=0.06):
    """The floor of a building on sloping ground steps from bay to bay under one level roof: its
    chains give several heights and its plan a level mark in each bay ("SL:52.00"). When the lowest
    height over the highest floor and the greatest over the lowest reach the same roof, that roof's
    level; None otherwise."""
    if not values or not marks:
        return None
    low, high = min(marks), max(marks)
    roof = high + min(values)
    return round(roof, 3) if abs(low + max(values) - roof) <= tolerance else None


def _side(mark, name):
    """Where a level name sits from its elevation mark: "above", "below" or "line" (beside it)."""
    h = max(float(mark.get("h") or 1.0), 1.0)
    dy = float(name["y"]) - float(mark["y"])
    return "above" if dy > 0.5 * h else "below" if dy < -0.5 * h else "line"


def _storeys(elevations, uncertain=()):
    """{level: height_m} from elevations; neighbouring floors only, never through an uncertain level."""
    ordered = sorted((level for level in elevations if level != "GL" and rank(level) is not None), key=rank)
    out, rejected = {}, []
    for low, high in zip(ordered, ordered[1:]):
        adjacent = (rank(high) - rank(low) == 1 or (low.startswith("B") and high in ("1", "R"))
                    or (low.isdigit() and high == "R") or (low == "R" and high in ("PH", "PHR")) or (low == "PH" and high == "PHR"))
        if not adjacent or low in uncertain or high in uncertain:
            continue
        height = round(elevations[high] - elevations[low], 3)
        if 0 < height <= 12:
            out[low] = height
        else:
            rejected.append({"level": low, "values": [elevations[low], elevations[high]], "reason": "storey_height_out_of_range"})
    # typical floors a section leaves unmarked ("지상2층" and "지상15층" only): the gap shared evenly
    for low, high in zip(ordered, ordered[1:]):
        if not (low.isdigit() and high.isdigit()) or int(high) - int(low) < 2 or low in uncertain or high in uncertain:
            continue
        each = round((elevations[high] - elevations[low]) / (int(high) - int(low)), 3)
        if TYPICAL_STOREY_M[0] <= each <= TYPICAL_STOREY_M[1]:
            for floor in range(int(low), int(high)):
                out.setdefault(str(floor), each)
        else:
            rejected.append({"level": low, "values": [elevations[low], elevations[high]], "reason": "storey_height_out_of_range"})
    return out, rejected


def build_level_table(*cad_sets):
    """Storey heights per section from every identified frame of the uploads."""
    from . import quantity_member_links as links

    by_section = defaultdict(lambda: {"elevations": defaultdict(Counter), "sheets": defaultdict(set), "mixed": set(),
                                      "datum": Counter(), "roof_ground": [], "roofs": set(), "chains": []})
    section_rows = defaultdict(list)
    pairs = Counter()
    for cad in cad_sets:
        for data in (cad or {}).values():
            if not isinstance(data, dict):
                continue
            for sheet in data.get("sheets") or []:
                levels = sheet.get("levels")
                if not levels:
                    continue
                pairs.update(tuple(pair) for pair in levels.get("ground_pairs") or [])
                title = sheet.get("drawing_title") or ""
                section = links.parse_sheet_scope(title)["section"] or section_area(title) or "공통"
                for level, value in (levels.get("elevations") or {}).items():
                    by_section[section]["elevations"][level][value] += 1
                    by_section[section]["sheets"][level].add(sheet.get("drawing_number") or "?")
                by_section[section]["chains"].extend(c for c in levels.get("chains") or [] if c not in by_section[section]["chains"])
                by_section[section]["mixed"].update(levels.get("elevation_conflicts") or {})  # one drawing, several values
                if levels.get("datum_gl") is not None:
                    by_section[section]["datum"][levels["datum_gl"]] += 1
                    by_section[section]["roof_ground"].extend(tuple(p) for p in levels.get("roof_ground") or [])
                by_section[section]["roofs"].update((levels.get("elevation_conflicts") or {}).get("R") or [])
                for row in levels.get("section_heights") or []:
                    area = row.get("area") or section_area(title) or section
                    section_rows[area].append(dict(row, sheet=sheet.get("drawing_number")))
    sections, conflicts = {}, []
    for section, data in by_section.items():
        elevations, uncertain = {}, set(data["mixed"])
        for level, values in data["elevations"].items():
            ranked = values.most_common()
            elevations[level] = ranked[0][0]
            if max(values) - min(values) > TOLERANCE_M:
                # a clear majority across drawings still decides; otherwise the level stays open
                if len(ranked) > 1 and ranked[0][1] < 2 * ranked[1][1]:
                    uncertain.add(level)
                conflicts.append({"section": section, "level": level, "values": sorted(values),
                                  "reason": "elevation_differs_between_drawings"})
        roofs = set(data["elevations"].get("R") or ()) | data["roofs"]  # across drawings and within one
        if roofs and max(roofs) - min(roofs) > TOLERANCE_M and data["datum"]:
            # a stepped deck roof (it follows the sloping ground): the roof under the site's datum
            # ground (GL±0), where the buildings stand, is the one the deck storey reaches
            datum = data["datum"].most_common(1)[0][0]
            under = {r for r, g in data["roof_ground"] if abs(g - datum) <= TOLERANCE_M}
            if under and max(under) - min(under) <= TOLERANCE_M:
                elevations["R"] = min(under)
                uncertain.discard("R")
                data["mixed"].discard("R")
                conflicts.append({"section": section, "level": "R", "values": sorted(roofs), "chosen": min(under),
                                  "reason": "stepped_roof_under_datum_ground"})
        for level in sorted(data["mixed"]):
            conflicts.append({"section": section, "level": level, "values": [elevations.get(level)],
                              "reason": "several_elevations_in_one_drawing"})
        storeys, rejected = _storeys(elevations, uncertain)
        conflicts.extend(dict(row, section=section) for row in rejected)
        heights = {level: {"height_m": h, "source": "elevation", "sheets": sorted(data["sheets"][level])}
                   for level, h in storeys.items()}
        sections[section] = {"elevations": elevations, "heights": heights, "uncertain": sorted(uncertain),
                             **({"chains": data["chains"]} if data["chains"] else {})}
    for area, rows in section_rows.items():
        target = sections.setdefault(area, {"elevations": {}, "heights": {}})
        values = defaultdict(Counter)
        sheets = defaultdict(set)
        for row in rows:
            values[row["from"]][row["height_m"]] += 1
            sheets[row["from"]].add(row["sheet"] or "?")
        for level, counter in values.items():
            height = counter.most_common(1)[0][0]
            if not 0 < height <= 12:
                continue
            known = target["heights"].get(level)
            if known and abs(known["height_m"] - height) > 0.05:
                conflicts.append({"section": area, "level": level, "values": [known["height_m"], height],
                                  "reason": "section_detail_differs_from_elevation"})
                continue
            if not known:
                target["heights"][level] = {"height_m": height, "source": "section_detail", "sheets": sorted(sheets[level])}
    table = {"schema": "quantity_levels_v1", "sections": sections, "conflicts": conflicts}
    if pairs:  # the site's ground beside each ground floor (a sloping site): [[GL, 1FL]]
        table["ground_pairs"] = [list(pair) for pair in sorted(pairs)]
    return table


def ground_for_floor(table, first_floor, reach=0.2):
    """The GL a legend pairs with a ground floor at ``first_floor`` (m; the legend may give the
    finished floor and the plans the slab, so within ``reach``), else None."""
    if first_floor is None:
        return None
    near = sorted((abs(fl - first_floor), gl) for gl, fl in (table or {}).get("ground_pairs") or [])
    if near and near[0][0] <= reach and (len(near) == 1 or near[1][0] - near[0][0] > 0.05):
        return round(near[0][1], 3)
    return None


def storey_height(table, section, level):
    """(height_m, source row) for a level of a section; buildings fall back to 주동 details.

    Without a known section the height is used only when every named section agrees.
    """
    from . import quantity_member_links as links

    sections = (table or {}).get("sections") or {}
    if not section or str(section).strip() in ("미상", "전체"):
        found = {name: (info.get("heights") or {}).get(level) for name, info in sections.items() if name != "공통"}
        values = {row["height_m"] for row in found.values() if row}
        if len(values) == 1:
            name, row = next((n, r) for n, r in found.items() if r)
            return row["height_m"], dict(row, section=name)
        return None, None
    candidates = [name for name in sections if name != "공통" and links._section_match(section, name)]
    exact = re.sub(r"\s+", "", str(section))
    candidates.sort(key=lambda name: re.sub(r"\s+", "", name) != exact)  # the same name before a partial match
    if re.search(r"\d+동", str(section)):
        candidates.append("주동")
    for name in candidates + ["공통"]:
        row = (sections.get(name) or {}).get("heights", {}).get(level)
        if row:
            return row["height_m"], dict(row, section=name)
    return None, None


_NOTES = {
    "height_matches": "AI 높이 {ai}m가 CAD 층고 {cad}m와 같습니다.",
    "height_within_slab": "AI 높이 {ai}m는 CAD 층고(바닥~바닥) {cad}m보다 {diff}m 낮습니다 — 슬래브 두께를 뺀 값이면 맞습니다.",
    "height_differs": "AI 높이 {ai}m, CAD 층고(바닥~바닥) {cad}m — 확인이 필요합니다.",
    "cad_height_only": "CAD 층고(바닥~바닥)는 {cad}m입니다(AI 높이 없음).",
    "no_cad_height": "이 동·층의 CAD 층고를 찾지 못했습니다.",
}
_SOURCE = {"elevation": "입면·단면 EL", "section_detail": "단면 상세 레벨선 간격"}


def _level_text(level):
    names = {"R": "지붕층", "PH": "옥탑층", "PHR": "옥탑지붕"}
    if level in names:
        return names[level]
    return ("지하" + level[1:] + "층") if level.startswith("B") else (level + "층")


def attach_height_evidence(members, table):
    """Compare extracted wall/column heights with CAD storey heights (never replaced)."""
    from . import quantity_member_links as links

    for category in ("walls", "columns"):
        for item in members.get(category) or []:
            if not isinstance(item, dict):
                continue
            levels = links.parse_zone_levels(item.get("zone")) or []
            found = []
            for level in levels:
                height, row = storey_height(table, item.get("section"), level)
                if height is not None:
                    found.append((level, height, row))
            grouped = defaultdict(set)
            for _l, _h, row in found:
                grouped[(row["section"], row["source"])].update(row["sheets"])
            evidence = {"status": "no_cad_height", "cad_height_m": None, "ai_height_m": item.get("height_m"),
                        "sources": [f"{section} {_SOURCE[source]} ({', '.join(sorted(sheets))})"
                                    for (section, source), sheets in sorted(grouped.items())],
                        "quantity_verified": False}
            counts = Counter(h for _l, h, _r in found)
            ai = item.get("height_m")
            numeric = isinstance(ai, (int, float)) and not isinstance(ai, bool)
            cad = None
            if counts:
                cad = counts.most_common(1)[0][0]  # the typical storey of the range
                evidence["cad_height_m"] = cad
                others = [f"{_level_text(level)} {h}m" for level, h, _r in found if h != cad]
                if others:
                    evidence["other_heights"] = others
                if not numeric:
                    evidence["status"] = "cad_height_only"
                elif abs(ai - cad) <= 0.05:
                    evidence["status"] = "height_matches"
                elif 0 < cad - ai <= 0.35:
                    evidence["status"] = "height_within_slab"
                else:
                    evidence["status"] = "height_differs"
            note = _NOTES[evidence["status"]].format(ai=ai, cad=cad if cad is not None else "-",
                                                     diff=round(cad - ai, 2) if cad is not None and numeric else "")
            if evidence.get("other_heights"):
                note += " 범위 안 다른 층고: " + ", ".join(evidence["other_heights"]) + "."
            if evidence["sources"]:
                note += " 근거: " + "; ".join(evidence["sources"]) + "."
            evidence["note"] = note
            item["height_evidence"] = evidence
    return members
