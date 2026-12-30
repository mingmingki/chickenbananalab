"""Schedule tables, plan notes and foundation specs read from one CAD frame's texts.

Texts come from one identified frame: model space plus texts kept inside blocks, without the
frame's own title-block values. Two table layouts are read:
  label column  row labels (부호, SIZE, MAIN BAR, HOOP BAR, 상부근, 하부근, 늑근, ...) in the left
                column and one column per mark (column and beam schedules); a position row
                (양단부 / 중앙부 / ALL) under the marks splits a mark into sub-columns.
  header row    column labels in one header row or a stacked header band (층별, 두께, 수직근,
                수평근 / NO., TYPE, D, Lx, Ly ...); rows per floor range under a mark written
                above the header (wall schedules) or one row per mark (footing schedules).
Cells keep the text as drawn; "↑" copies the nearest value above in the same column (or below
when nothing is above, which is recorded). Notes say where another plan must be read
(참고/참조) or which mark an unlabelled member takes (미표기 기둥 : C1). Foundation plans
without member labels keep their rebar and size texts. All of this is evidence for review;
member values are compared, never replaced, and no quantity is verified here.
"""
from __future__ import annotations

import math
import re
import statistics
import unicodedata

from . import quantity_sheet_identity as sid

MAX_TABLE_MARKS = 300
MAX_NOTES = 12
MAX_SPECS = 30
DITTO = {"↑", "〃", "″", "\""}

ROW_LABELS = (
    ("mark", r"부호|MARK|SYMBOL"),
    ("size", r"SIZE|단면크기|크기|B(?:\(MM\))?[X×]D(?:\(MM\))?|B(?:\(MM\))?[X×]H(?:\(MM\))?"),
    ("main_bar", r"MAINBAR|MAINREBAR|주근"),
    ("hoop_end", r"(?:HOOPBAR|HOOP|띠철근|후프)\((?:END|단부)\)|T/?B근"),  # T/B근: the top and bottom zones
    ("hoop_mid", r"(?:HOOPBAR|HOOP|띠철근|후프)\((?:MID|CENTER|중앙부?)\)|주대근"),
    ("hoop", r"HOOPBAR|HOOP|띠철근|후프"),
    ("tie_bar", r"TIEBAR|TIE|보조띠철근"),
    ("top_bar", r"상부근|상부주근|TOPBAR|TOP"),
    ("bottom_bar", r"하부근|하부주근|BOTTOMBAR|BOTBAR|BOTTOM|BOT\.?"),
    ("stirrup", r"늑근|스터럽|STIRRUPS?|STR\.?"),
    ("skin_bar", r"SKINBAR|측면근|SIDEBAR"),
)
POSITION_WORDS = {"ALL", "전단면", "양단부", "중앙부", "단부", "중앙", "END", "ENDS", "MID", "CENTER",
                  "외단부", "내단부", "BOTHENDS", "EXT.", "INT."}
HEADER_LABELS = (
    ("levels", r"층별|층|구분층|LEVEL|FLOOR|STORY"),
    ("fck", r"FCK(?:\(MPA\))?|강도(?:\(MPA\))?"),
    ("thickness", r"두께(?:\(MM\))?|벽두께|THK\.?|THICK(?:NESS)?|WALLTHK\.?"),
    ("vertical_bar", r"수직(?:철)?근|VERT\.?|VERTICAL(?:BAR)?|V-?BAR"),
    ("horizontal_bar", r"수평(?:철)?근|HORI\.?|HORIZ\.?|HORIZONTAL(?:BAR)?|H-?BAR"),
    ("closed_hoop", r"CLOSEDHOOP|폐쇄형?띠철근"),
    ("remark", r"비고|REMARKS?|NOTES?"),
    ("mark", r"NO\.?|부호|MARK|SYMBOL|WALL|벽체|벽체부호"),
    ("type", r"TYPE|형식"),
    ("depth", r"D(?:\(MM\))?"),
    ("length_x", r"LX(?:\(MM\))?"),
    ("length_y", r"LY(?:\(MM\))?"),
    ("column_x", r"CX(?:\(MM\))?"),
    ("column_y", r"CY(?:\(MM\))?"),
    ("height", r"H(?:\(MM\))?"),
)
PARENT_LABELS = (("footing_size", r"FOOTINGSIZE|기초크기"), ("column_size", r"COLUMNSIZE|기둥크기"),
                 ("rebar", r"RE-?BAR(?:SCHEDULE)?|배근|철근"))
# Foundation schedules (기초 일람표) also give a mat's or a wall footing's bars by column (상부근 X방향,
# 하부근, 보강근, 배력근) and a wall footing's width. Read only on sheets titled as foundations, so
# every other schedule reads exactly as before.
FOUNDATION_HEADER_LABELS = (
    ("top_bar", r"상부근|상부|상단근|TOP(?:BAR)?"),
    ("bottom_bar", r"하부근|하부|하단근|BOT(?:TOM)?\.?(?:BAR)?"),
    ("extra_bar", r"보강근|추가근|추가보강근|ADD(?:ITIONAL)?\.?(?:BAR)?"),
    ("dist_bar", r"배력근|길이방향근?|LONG(?:ITUDINAL)?\.?(?:BAR)?|DIST(?:RIBUTION)?\.?(?:BAR)?"),
    ("width", r"B(?:\(MM\))?|폭|기초폭|WIDTH"),
)
FOUNDATION_ROW_LABELS = (
    ("thickness", r"두께(?:\(MM\))?|기초두께|THK\.?|THICK(?:NESS)?"),
    ("extra_bar", r"보강근|추가근|추가보강근|ADD(?:ITIONAL)?\.?(?:BAR)?"),
    ("dist_bar", r"배력근|길이방향근?|LONG(?:ITUDINAL)?\.?(?:BAR)?|DIST(?:RIBUTION)?\.?(?:BAR)?"),
    ("width", r"폭|기초폭|WIDTH"),
)
BAR_KEYS = ("top_bar", "bottom_bar", "extra_bar", "dist_bar", "rebar")
DIRECTIONS = (("_x", r"X|X방향|X-?DIR\.?|단변|단변방향|가로|가로방향"), ("_y", r"Y|Y방향|Y-?DIR\.?|장변|장변방향|세로|세로방향"))
STIRRUP_WORD = re.compile(r"늑근|스터럽|STIRRUPS?|STR\.?")
GENERIC_LEAF = re.compile(r"^(?:\d|\(MM\))$")
LEVEL_PREFIX = re.compile(r"^(-\d{1,2}|B\d{1,2}|R|PH|P|\d{1,2})(?=[A-Z])(.+)$")
SPEC_PATTERNS = (("rebar", re.compile(r"(?:[A-Z]{0,3}D)\d{2}\s*@\s*\d{2,4}", re.I)),
                 ("size", re.compile(r"\d{3,5}\s*[X×x]\s*\d{3,5}(?:\s*[X×x]\s*\d{3,5})?")),
                 ("thickness", re.compile(r"(?:THK|T)\s*[.=:]?\s*\d{3,4}|MAT[_\-\s]?\d\.\d{1,2}(?![\d.])", re.I)))
SPEC_LABEL = re.compile(r"^[가-힣][가-힣A-Za-z0-9()]{1,7}$")


def _key(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(text or ""))).upper()


def _width(text, height):
    return height * sum(1.0 if unicodedata.east_asian_width(ch) in ("W", "F") else 0.75 for ch in str(text))


def _center(text):
    return text["x"] + _width(text["text"], text["h"]) / 2


def _label(patterns, text):
    key = _key(text)
    return next((name for name, pattern in patterns if re.fullmatch(pattern, key)), None)


def _header_label(text, foundation=False):
    return _label(HEADER_LABELS, text) or (_label(FOUNDATION_HEADER_LABELS, text) if foundation else None)


def _direction(text):
    """"_x" / "_y" for a direction sub-header (X방향, 단변, Y, 장변 ...)."""
    return _label(DIRECTIONS, text)


def is_foundation_title(title):
    """A sheet whose title names foundations (기초 일람표, FOOTING SCHEDULE, MAT 기초 ...)."""
    return bool(re.search(r"기초|FOUNDATION|FOOTING|FTG|MAT", _key(title)))


def schedule_mark(text):
    """A mark as written in a schedule; a level-prefixed mark such as "-1G1" is kept as is."""
    mark = sid.normalize_mark(text)
    if mark:
        return mark
    key = _key(text)
    return key if re.fullmatch(r"-\d{1,2}[A-Z][A-Z0-9]{0,10}", key) and re.search(r"\d$", key) else None


def level_prefix(mark):
    """("B1", "G1") for "-1G1", ("R", "G1") for "RG1"; None when the rest is not a mark."""
    match = LEVEL_PREFIX.match(mark or "")
    if not match or not sid.normalize_mark(match.group(2)):
        return None
    prefix = match.group(1)
    level = ("B" + prefix[1:] if prefix.startswith("-") else "PH" if prefix in ("P", "PH")
             else str(int(prefix)) if prefix.isdigit() else prefix)
    return level, match.group(2)


def _level_span(low, high):
    def rank(level):
        return -int(level[1:]) if level.startswith("B") else int(level)
    a, b = rank(low), rank(high)
    if a > b:
        a, b = b, a
    return ["B" + str(-n) if n < 0 else str(n) for n in range(a, b + 1) if n != 0]


def parse_level_text(text):
    """Floor range of a schedule row ("1F - 13F", "B2F~B1F", "지하2층~지상1층"); None if unreadable."""
    key = _key(text).replace("~", "-")
    match = re.fullmatch(r"(B?)(\d{1,3})F?(?:-(B?)(\d{1,3})F?)?", key)
    if match:
        low = ("B" if match.group(1) else "") + str(int(match.group(2)))
        if match.group(4) is None:
            return [low]
        return _level_span(low, ("B" if match.group(3) else "") + str(int(match.group(4))))
    if key in ("RF", "ROOF", "지붕", "지붕층"):
        return ["R"]
    span = re.fullmatch(r"(지하|지상)?(\d{1,3})층?-(지하|지상)?(\d{1,3})층?", key)
    if span:  # "지하2층~지상1층": a column row running from the basement up
        low = ("B" if span.group(1) == "지하" else "") + str(int(span.group(2)))
        high = ("B" if (span.group(3) or span.group(1)) == "지하" else "") + str(int(span.group(4)))
        return _level_span(low, high)
    from . import quantity_member_links
    return quantity_member_links.parse_zone_levels(text)


def _rows_by_y(texts):
    """Texts grouped into rows (top first); a text joins a row within 0.6 of the taller height."""
    rows = []
    for text in sorted(texts, key=lambda t: -t["y"]):
        if rows and abs(rows[-1][0] - text["y"]) <= 0.6 * max(rows[-1][1], text["h"]):
            rows[-1][2].append(text)
            rows[-1][1] = max(rows[-1][1], text["h"])
        else:
            rows.append([text["y"], text["h"], [text]])
    return [(y, h, sorted(items, key=lambda t: t["x"])) for y, h, items in rows]


def _nearest(columns, x, limit):
    best = min(columns, key=lambda column: abs(column["x"] - x)) if columns else None
    return best if best is not None and abs(best["x"] - x) <= limit else None


def _spacing(xs, fallback):
    xs = sorted(xs)
    gaps = [b - a for a, b in zip(xs, xs[1:]) if b - a > 0]
    return min(gaps) if gaps else fallback


# ── header-row tables (walls, footings) ─────────────────────────────────────

def _header_tables(texts, claimed, foundation=False):
    tables = []
    rows = _rows_by_y([t for t in texts if id(t) not in claimed])
    headerish = lambda t: (_header_label(t["text"], foundation) or _label(PARENT_LABELS, t["text"])
                           or GENERIC_LEAF.match(_key(t["text"])) or (foundation and _direction(t["text"])))
    for index, (y, h, items) in enumerate(rows):
        keys = [_header_label(t["text"], foundation) for t in items]
        recognized = [k for k in keys if k]
        if len(recognized) < 3 or not ({"levels", "mark"} & set(recognized)) \
                or any(id(t) in claimed for t, k in zip(items, keys) if k):
            continue  # (another table's rows at the same height as this header do not hide it)
        band = [(y, h, items)]
        for step in (-1, 1):
            position = index + step
            while 0 <= position < len(rows) and len(band) < 4:
                other_y, other_h, other = rows[position]
                edge = band[0] if step < 0 else band[-1]
                if abs(edge[0] - other_y) > 2.6 * max(edge[1], other_h):
                    break
                if sum(1 for t in other if headerish(t)) < max(1, 0.6 * len(other)):
                    break
                band.insert(0, rows[position]) if step < 0 else band.append(rows[position])
                position += step
        start_key = next(k for k in keys if k in ("levels", "mark"))
        starts = [t for t, k in zip(items, keys) if k == start_key]
        for number, start in enumerate(starts):
            left = start["x"] - 2 * start["h"]
            right = starts[number + 1]["x"] - 2 * start["h"] if number + 1 < len(starts) else float("inf")
            table = _read_header_table(rows, band, left, right, start_key, claimed, foundation)
            if table:
                tables.extend(table)
            if table and start_key == "mark" and number + 1 == len(starts):
                tables.extend(_copied_header_tables(rows, band, start, claimed, foundation))
    return tables


def _copied_header_tables(rows, band, start, claimed, foundation=False):
    """A schedule drawn as side-by-side copies under one header (a wall list in three column
    groups, the header written over the first): each column of marks right of the header reads
    with the header's columns moved over to it."""
    columns = _recognized_columns(_leaf_columns(band, start["x"] - 2 * start["h"], float("inf"), foundation))
    mark_column = next((c for c in columns if c["key"] == "mark"), None)
    if mark_column is None or len(columns) < 3:
        return []
    h = start["h"]
    width = max(c["x"] for c in columns) - min(c["x"] for c in columns) + 4 * h
    band_bottom = band[-1][0]
    marks = sorted((t for _y, _h, items in rows for t in items
                    if id(t) not in claimed and _center(t) > mark_column["x"] + width - 2 * h and schedule_mark(t["text"])
                    and abs(band_bottom - t["y"]) <= 400 * h), key=_center)
    groups = []
    for mark in marks:
        if groups and abs(_center(mark) - groups[-1][0]) <= 3 * h:
            groups[-1][1].append(mark)
        else:
            groups.append([_center(mark), [mark]])
    tables = []
    for x, members in groups:
        if len(members) < 2:
            continue
        shift = x - mark_column["x"]
        left = start["x"] - 2 * h + shift
        tables += _read_header_table(rows, band, left, left + width, "mark", claimed, foundation,
                                     fixed_columns=[dict(c, x=c["x"] + shift) for c in columns])
    return tables


def _recognized_columns(columns):
    """The header's own columns: labels it names, and unnamed ones no farther right than its last
    named column (texts of a copy drawn beside the header are not its columns)."""
    named = [c["x"] for c in columns if not c["key"].startswith("col_")]
    if not named:
        return columns
    spacing = _spacing(sorted(named), 0.0) or 0.0
    return [c for c in columns if not c["key"].startswith("col_") or c["x"] <= max(named) + spacing]


def _leaf_columns(band, left, right, foundation=False):
    """Lowest header cells of a header band; a stacked label takes its upper label as parent.
    On a foundation schedule a direction under a bar label (상부근 / X방향) keys "top_bar_x"."""
    band_rows = [[t for t in items if left <= _center(t) < right] for _y, _h, items in band]
    parent_of, has_child = {}, set()
    for level, items in enumerate(band_rows):
        for text in items:
            for upper in reversed(band_rows[:level]):
                near = [u for u in upper if abs(_center(u) - _center(text)) <= _width(u["text"], u["h"]) / 2 + 3 * u["h"]]
                if near:
                    parent = min(near, key=lambda u: abs(_center(u) - _center(text)))
                    parent_of[id(text)] = parent
                    has_child.add(id(parent))
                    break
            if id(text) not in parent_of and (GENERIC_LEAF.match(_key(text["text"])) or (foundation and _direction(text["text"]))):
                # "1", "2", "(mm)" mean nothing alone; a centred parent label may be drawn wider or narrower.
                near = [u for upper in band_rows[:level] for u in upper
                        if abs(_center(u) - _center(text)) <= _width(u["text"], u["h"]) / 2 + 8 * u["h"]]
                if near:
                    parent = min(near, key=lambda u: abs(_center(u) - _center(text)))
                    parent_of[id(text)] = parent
                    has_child.add(id(parent))
    columns = []
    for items in band_rows:
        for text in items:
            if id(text) in has_child:
                continue
            parent = parent_of.get(id(text))
            own = _header_label(text["text"], foundation)
            parent_key = parent and (_label(PARENT_LABELS, parent["text"]) or _header_label(parent["text"], foundation))
            leaf = _key(text["text"])
            direction = _direction(text["text"]) if foundation else None
            parent_direction = _direction(parent["text"]) if foundation and parent is not None else None
            if parent_key == "rebar" and leaf.isdigit():
                key = "rebar_" + leaf
            elif GENERIC_LEAF.match(leaf) and parent_key:
                key = parent_key
            elif direction and parent_key in BAR_KEYS:
                key = parent_key + direction
            elif parent_direction and own in BAR_KEYS:
                key = own + parent_direction
            else:
                key = own or "col_" + leaf.lower()
            label = (parent["text"] + " " + text["text"]) if parent is not None else text["text"]
            columns.append({"key": key, "label": label, "x": _center(text), "text": text})
    keys = [c["key"] for c in columns]
    for column in columns:
        if keys.count(column["key"]) > 1:
            same = sorted(c["x"] for c in columns if c["key"] == column["key"])
            column["key"] = column["key"] + "_" + str(same.index(column["x"]) + 1)
    return columns


def _read_header_table(rows, band, left, right, start_key, claimed, foundation=False, fixed_columns=None):
    columns = fixed_columns if fixed_columns is not None else _recognized_columns(_leaf_columns(band, left, right, foundation))
    keys = {c["key"] for c in columns}
    if len(columns) < 3:
        return []
    band_top, band_bottom = band[0][0], band[-1][0]
    height = statistics.median(t["h"] for _y, _h, items in band for t in items)
    limit = 0.75 * _spacing([c["x"] for c in columns], 10 * height)
    reach = min(right, max(c["x"] for c in columns) + 2 * limit)  # texts beside the header are not its cells
    band_ids = {id(t) for _y, _h, items in band for t in items if left <= _center(t) < reach}
    mark_column = next((c for c in columns if c["key"] == "mark"), None)
    level_column = next((c for c in columns if c["key"] == "levels"), None)
    copy = fixed_columns is not None  # a copy beside the header may start above the header's own rows
    data, last_y, pending = [], (None if copy else band_bottom), {}
    for y, h, items in rows:
        if not copy and y >= band_bottom - 0.6 * h:
            continue
        inside = [t for t in items if left <= _center(t) < right and id(t) not in claimed]
        if not inside:
            continue
        if not data and not any(_center(t) < reach for t in inside):
            continue  # a row of the column group beside this one starts higher up: not this table's end
        if copy and not data and not schedule_mark(" ".join(t["text"] for t in inside if _nearest(columns, _center(t), limit) is mark_column)) \
                and not any(parse_level_text(t["text"]) and not re.fullmatch(r"\d{1,3}", _key(t["text"])) for t in inside):
            continue  # above the copy's first row (a lone "1" of a drawing caption is no floor)
        gap = (last_y - y) if last_y is not None else 0.0
        if gap > (8 if not data else 4) * max(height, h):
            break
        if sum(1 for t in inside if _center(t) < reach and _label(HEADER_LABELS, t["text"])) >= 3:
            break  # the next header below (a header of the table beside this one is not)
        cells = {}
        for text in inside:
            column = _nearest(columns, _center(text), limit)
            if column is not None:
                cells.setdefault(column["key"], []).append(text)
        if not data and not cells:
            continue  # only texts of a table beside this one at this height: this table's first row is lower
        values = {key: " ".join(t["text"] for t in sorted(found, key=lambda t: t["x"])) for key, found in cells.items()}
        if start_key == "mark" and level_column is not None:
            # a mark column beside floor rows: a mark spans several floor ranges and is written
            # on one of them (often the middle one); a row needs a mark or a floor range. A value
            # drawn between two floor rows (a merged cell) fills the row above, then the next.
            level_text = values.get("levels")
            if not schedule_mark(values.get("mark")) and not (level_text and (level_text in DITTO or parse_level_text(level_text))):
                if not data or set(values) & {"mark", "levels"}:
                    break
                for key, value in values.items():
                    data[-1][0].setdefault(key, value)
                    pending.setdefault(key, value)
                data[-1][1].extend(t for found in cells.values() for t in found)
                last_y = y
                continue
            for key, value in pending.items():
                values.setdefault(key, value)
            pending = {}
        elif start_key == "mark":
            if not mark_column or not schedule_mark(values.get("mark")):
                break
        else:
            level_text = values.get("levels")
            if not level_text or not (level_text in DITTO or parse_level_text(level_text)):
                break
        data.append((values, [t for found in cells.values() for t in found]))
        last_y = y
    if not data:
        return []
    for _values, used in data:
        claimed.update(id(t) for t in used)
    claimed.update(band_ids)
    resolved = _resolve_dittos([values for values, _used in data])
    labels = {c["key"]: c["label"] for c in columns}
    category = ("walls" if {"vertical_bar", "horizontal_bar"} & keys
                else "foundations" if {"length_x", "length_y", "depth"} & keys else None)
    if foundation and category is None:
        # a mat or wall footing table; a grade beam table (지중보) names its stirrups
        stirrups = any(STIRRUP_WORD.fullmatch(_key(c["text"]["text"])) for c in columns)
        category = "beams" if stirrups else "foundations"
    if start_key == "mark" and level_column is not None:
        ys = [min(t["y"] for t in used) if used else 0.0 for _values, used in data]
        marked = [(i, schedule_mark(values.get("mark"))) for i, (values, _d) in enumerate(resolved) if schedule_mark(values.get("mark"))]
        if not marked:
            return []
        groups = {}
        for i, (values, dittos) in enumerate(resolved):
            owner = min(marked, key=lambda item: (abs(ys[item[0]] - ys[i]), item[0]))[1]  # the nearest mark row
            values = dict(values)
            values.pop("mark", None)
            level_text = values.pop("levels", None)
            if level_text is None and not values:
                continue
            groups.setdefault(owner, []).append({"position": None, "levels_text": level_text,
                                                 "levels": parse_level_text(level_text), "values": values, "ditto": dittos})
        return [{"mark": mark, "category": category, "layout": "header_row", "labels": labels, "rows": rows}
                for mark, rows in groups.items()]
    if start_key == "mark":
        tables = []
        for values, dittos in resolved:
            mark = schedule_mark(values.pop("mark", None))
            tables.append({"mark": mark, "category": category, "layout": "header_row", "labels": labels,
                           "rows": [{"position": None, "levels_text": None, "levels": None,
                                     "values": values, "ditto": dittos}]})
        return tables
    candidates = [t for y, h, items in rows if band_top < y <= band_top + 4.5 * height
                  for t in items if left <= _center(t) < right and schedule_mark(t["text"]) and id(t) not in claimed]
    if not candidates:
        return []
    mark_text = min(candidates, key=lambda t: (t["y"] - band_top, abs(_center(t) - (left + min(right, left + 400 * height)) / 2)))
    claimed.add(id(mark_text))
    table_rows = []
    for values, dittos in resolved:
        level_text = values.pop("levels", None)
        table_rows.append({"position": None, "levels_text": level_text, "levels": parse_level_text(level_text),
                           "values": values, "ditto": dittos})
    return [{"mark": schedule_mark(mark_text["text"]), "category": category, "layout": "header_row",
             "labels": labels, "rows": table_rows}]


def _resolve_dittos(rows):
    resolved = [(dict(values), []) for values in rows]
    for index, (values, dittos) in enumerate(resolved):
        for key, value in list(values.items()):
            if value not in DITTO:
                continue
            above = next((resolved[i][0][key] for i in range(index - 1, -1, -1)
                          if resolved[i][0].get(key) not in (None,) + tuple(DITTO)), None)
            below = next((rows[i][key] for i in range(index + 1, len(rows))
                          if rows[i].get(key) not in (None,) + tuple(DITTO)), None)
            values[key] = above if above is not None else below
            dittos.append(key if above is not None else key + ":from_below")
    return resolved


# ── label-column tables (columns, beams) ────────────────────────────────────

LOCATION_ROW = (("levels", r"위치|LOCATION|적용층|층별"),)  # "지하2층~지상1층" under a column mark


def _section_size(dimensions, x, x_limit, top, bottom):
    """"B X D" of a column section drawn in one schedule cell: the longest dimension across and
    the longest one up (sub-dimensions of covers and bars are shorter); one alone is a square."""
    inside = [d for d in dimensions or [] if abs(d["x"] - x) <= x_limit and bottom < d["y"] < top and 100 <= d["value"] <= 5000]
    across = max((d["value"] for d in inside if d["axis"] == "x"), default=None)
    up = max((d["value"] for d in inside if d["axis"] == "y"), default=None)
    if across is None and up is None:
        return None
    across, up = across or up, up or across
    return f"{across:.0f} X {up:.0f}"


END_WORDS = {"단부", "양단부", "외단부", "내단부", "END", "ENDS", "BOTHENDS", "EXT.", "INT."}
CENTRE_WORDS = {"중앙부", "중앙", "MID", "CENTER"}


def _position_units(items):
    """Position headers (left to right) grouped by member: an end with its centre ("단부 중앙부"),
    an inner end, centre and outer end ("내단부 중앙부 외단부"), or one whole-section column ("전단면")."""
    units = []
    for text in items:
        key = _key(text["text"])
        last = [_key(t["text"]) for t in units[-1]] if units else []
        if key in CENTRE_WORDS and len(last) == 1 and last[0] in END_WORDS:
            units[-1].append(text)
        elif (key in END_WORDS and len(last) == 2 and last[1] in CENTRE_WORDS
              and {last[0], key} <= {"외단부", "내단부", "EXT.", "INT."} and last[0] != key):
            units[-1].append(text)
        else:
            units.append([text])
    return units


def _label_column_tables(texts, claimed, foundation=False, dimensions=None):
    row_labels = (ROW_LABELS + FOUNDATION_ROW_LABELS if foundation else ROW_LABELS) + LOCATION_ROW
    free = [t for t in texts if id(t) not in claimed]
    anchors = [t for t in free if _label(row_labels, t["text"]) == "mark"]
    tables = []
    for anchor in anchors:
        h = anchor["h"]
        mark_row = sorted((t for t in free if t is not anchor and abs(t["y"] - anchor["y"]) <= 0.6 * max(h, t["h"])
                           and t["x"] > anchor["x"] + h and schedule_mark(t["text"])), key=lambda t: t["x"])
        # another table beside this one ("기둥일람표 | 보일람표") starts at its own 부호: its marks are its own
        beside = min((a["x"] for a in anchors if a is not anchor and mark_row and abs(a["y"] - anchor["y"]) <= 0.6 * h
                      and a["x"] > mark_row[0]["x"]), default=math.inf)
        mark_row = [t for t in mark_row if t["x"] < beside]
        if not mark_row:
            continue
        mark_xs = [_center(t) for t in mark_row]
        mark_spacing = _spacing(mark_xs, 30 * h)
        # labels stand under the 부호 anchor: a label column narrower than a mark cell ends halfway
        # between the anchor and the first mark
        anchor_centre = _center(dict(anchor, text=re.sub(r"\s+", "", str(anchor["text"]))))
        label_limit = max(mark_xs[0] - 0.5 * mark_spacing, (anchor_centre + mark_row[0]["x"]) / 2)
        lower = [a for a in anchors if a is not anchor and a["y"] < anchor["y"] - h and abs(a["x"] - anchor["x"]) <= 4 * h]
        bottom = max((a["y"] for a in lower), default=float("-inf"))
        # a row label spread out with spaces ("주             근") is as wide as its letters
        labels = sorted((t for t in free if bottom + 0.6 * h < t["y"] < anchor["y"] - 0.6 * h
                         and _center(dict(t, text=re.sub(r"\s+", "", str(t["text"])))) < label_limit
                         and abs(t["x"] - anchor["x"]) <= 8 * h
                         and _label(row_labels, t["text"]) not in (None, "mark")), key=lambda t: -t["y"])
        if not labels:
            continue
        # values only: the labels repeated down the right edge of a table are no values
        right_texts = [t for t in free if bottom + 0.6 * h < t["y"] < anchor["y"] - 0.6 * h and label_limit <= _center(t) and t["x"] < beside
                       and _label(row_labels, t["text"]) is None]
        first_label_y = labels[0]["y"]
        columns = [{"mark": t["text"], "position": None, "x": x} for t, x in zip(mark_row, mark_xs)]
        for _y, _h, items in _rows_by_y([t for t in right_texts if t["y"] > first_label_y + 0.6 * h]):
            if items and all(_key(t["text"]) in POSITION_WORDS for t in items):
                bounds = [(a + b) / 2 for a, b in zip(mark_xs, mark_xs[1:])]
                units = _position_units(sorted(items, key=_center))
                columns = []
                for unit_index, unit in enumerate(units):
                    for text in unit:
                        x = _center(text)
                        # one mark per end/centre group when they pair up one to one: a mark written at
                        # the left of its cell sits nearer the next mark's columns than its own centre one
                        owner = unit_index if len(units) == len(mark_row) else sum(1 for bound in bounds if x > bound)
                        columns.append({"mark": mark_row[owner]["text"], "position": text["text"], "x": x})
                claimed.update(id(t) for t in items)
                break
        limit = 0.6 * _spacing([c["x"] for c in columns], 30 * h)
        cells = {}
        for label in labels:
            key = _label(row_labels, label["text"])
            row_texts = [t for t in right_texts if abs(t["y"] - label["y"]) <= 0.6 * max(label["h"], t["h"])]
            for text in row_texts:
                column = _nearest(columns, _center(text), limit)
                if column is not None:
                    cells.setdefault((id(column), key), []).append(text)
                    claimed.add(id(text))
            claimed.add(id(label))
        claimed.add(id(anchor))
        claimed.update(id(t) for t in mark_row)
        found_keys = {key for _column, key in cells}
        category = ("beams" if {"top_bar", "bottom_bar", "stirrup"} & found_keys
                    else "columns" if {"main_bar", "hoop", "hoop_mid", "hoop_end"} & found_keys else None)
        if foundation and "stirrup" not in found_keys and not {"main_bar", "hoop", "hoop_mid", "hoop_end"} & found_keys \
                and {"top_bar", "bottom_bar", "thickness", "extra_bar", "dist_bar", "width", "size"} & found_keys:
            category = "foundations"  # a mat or footing table: bars and thickness, no stirrups
        names = {_label(row_labels, t["text"]): t["text"] for t in labels}
        by_mark = {}
        for column in columns:
            values = {key: " ".join(t["text"] for t in sorted(cells[(id(column), key)], key=lambda t: t["x"]))
                      for key in names if (id(column), key) in cells}
            levels_text = values.pop("levels", None)
            if category == "columns" and "size" not in values and dimensions:
                size = _section_size(dimensions, column["x"], limit, anchor["y"] - 0.6 * h, first_label_y + 0.6 * h)
                if size:
                    values["size"] = size
            by_mark.setdefault(column["mark"], []).append({"position": column["position"], "levels_text": levels_text,
                                                           "levels": parse_level_text(levels_text) if levels_text else None,
                                                           "values": values, "ditto": []})
        names.pop("levels", None)
        for mark_text, rows in by_mark.items():
            if any(row["values"] for row in rows):
                tables.append({"mark": schedule_mark(mark_text), "category": category, "layout": "label_column",
                               "labels": names, "rows": rows})
    return tables


# ── one box per mark (beam schedules drawn as cards) ─────────────────────────

BOX_EMPTY = {"-", "—", "–", "", "N/A"}
BOX_BAR_KEYS = {"top_bar", "bottom_bar", "stirrup", "main_bar", "hoop", "hoop_mid", "hoop_end"}


def _box_tables(texts, claimed):
    """Boxes of one mark each: the mark above a column of row labels (B(mm) X D(mm), 상부근, 하부근,
    스터럽 ...), each label's values to its right (END / CENTER / END, "-" where a zone repeats the
    first) and a size that may sit under its label. The first value of each row is kept."""
    free = [t for t in texts if id(t) not in claimed]
    labels = [(t, _label(ROW_LABELS, t["text"])) for t in free]
    labels = [(t, key) for t, key in labels if key not in (None, "mark")]
    if not labels:
        return []
    marks = [t for t in free if schedule_mark(t["text"]) and _label(ROW_LABELS, t["text"]) is None]
    tables = []
    for mark in marks:
        if id(mark) in claimed:
            continue
        h = mark["h"]
        lower = [m["y"] for m in marks if m is not mark and abs(m["x"] - mark["x"]) <= 3 * h and m["y"] < mark["y"] - h]
        floor = max(lower, default=mark["y"] - 40 * h)
        column = sorted(((t, key) for t, key in labels if id(t) not in claimed and abs(t["x"] - mark["x"]) <= 3 * h
                         and floor < t["y"] < mark["y"] - 0.5 * h), key=lambda item: -item[0]["y"])
        if len({key for _t, key in column} & BOX_BAR_KEYS) < 2:
            continue
        values, names, used = {}, {}, [mark]
        for label, key in column:
            lh = label["h"]
            others = [t["x"] for t, _k in labels if t is not label and abs(t["y"] - label["y"]) <= 0.6 * lh and t["x"] > label["x"] + 2 * lh]
            right = min(others, default=float("inf"))
            row = sorted((t for t in free if t is not label and id(t) not in claimed
                          and abs(t["y"] - label["y"]) <= 0.6 * max(lh, t["h"])
                          and label["x"] + _width(label["text"], lh) <= t["x"] < right), key=lambda t: t["x"])
            used += row
            value = next((t["text"] for t in row if _key(t["text"]) not in BOX_EMPTY), None)
            if value is None and key == "size":  # "(900X1400)" written under its label
                under = [t for t in free if id(t) not in claimed and 0 < label["y"] - t["y"] <= 6 * max(lh, t["h"])
                         and abs(_center(t) - _center(label)) <= 4 * lh and parse_size(t["text"])]
                if under:
                    value = max(under, key=lambda t: t["y"])["text"]
                    used.append(max(under, key=lambda t: t["y"]))
            if value is not None and key not in values:
                values[key] = value
                names[key] = label["text"]
            used.append(label)
        found = set(values)
        category = ("beams" if {"top_bar", "bottom_bar", "stirrup"} & found
                    else "columns" if {"main_bar", "hoop", "hoop_mid", "hoop_end"} & found else None)
        if not category:
            continue
        claimed.update(id(t) for t in used)
        tables.append({"mark": schedule_mark(mark["text"]), "category": category, "layout": "box", "labels": names,
                       "rows": [{"position": None, "levels_text": None, "levels": None, "values": values, "ditto": []}]})
    return tables


# ── beam tables whose row labels are not text (drawn as lines or a picture) ───

def _value_shape(text):
    """"size" / "bars" / "spaced" for a beam schedule cell, by what it says ("500 X 1,300", "5-D19",
    "D10 @ 300"; "180 X 건축치수" is a size whose depth follows the architecture)."""
    key = _key(text)
    if parse_spaced(text):
        return "spaced"
    if parse_bars(text):
        return "bars"
    if re.search(r"\d{2,4}[X×*](?:\d|건축)", key.replace(",", "")):
        return "size"
    return None


def _unlabelled_beam_tables(texts, claimed):
    """A beam schedule whose row labels are drawn, not written: a row of marks, the position row
    under it (ALL / 양단부 / 중앙부) and per position a column of cells read by their shape in the
    usual order: the section (B X D), the top bars, the bottom bars, the stirrups."""
    free = [t for t in texts if id(t) not in claimed]
    rows = _rows_by_y(free)
    tables = []
    for index, (y, h, items) in enumerate(rows):
        positions = [t for t in items if _key(t["text"]) in POSITION_WORDS]
        if len(positions) < 2 or len(positions) < 0.8 * len(items):
            continue
        above = [t for yy, hh, row in rows if 0 < yy - y <= 6 * h for t in row if schedule_mark(t["text"]) and id(t) not in claimed]
        if not above:
            continue
        marks = sorted(above, key=_center)
        mark_xs = [_center(m) for m in marks]
        bounds = [(a + b) / 2 for a, b in zip(mark_xs, mark_xs[1:])]
        spacing = _spacing(sorted(_center(p) for p in positions), 20 * h)
        lower_marks = [yy for yy, _hh, row in rows if yy < y and any(schedule_mark(t["text"]) for t in row)]
        floor = max(lower_marks, default=y - 60 * h)
        cells = [t for yy, _hh, row in rows if floor < yy < y - 0.5 * h for t in row if id(t) not in claimed]
        by_mark = {}
        used = list(positions) + marks
        for position in sorted(positions, key=_center):
            x = _center(position)
            owner = marks[sum(1 for bound in bounds if x > bound)]
            column = sorted((t for t in cells if abs(_center(t) - x) <= 0.45 * spacing and _value_shape(t["text"])),
                            key=lambda t: -t["y"])
            values, bars_seen = {}, 0
            for cell in column:
                shape = _value_shape(cell["text"])
                if shape == "size" and "size" not in values:
                    values["size"] = cell["text"]
                elif shape == "bars" and bars_seen < 2:
                    values["top_bar" if bars_seen == 0 else "bottom_bar"] = cell["text"]
                    bars_seen += 1
                elif shape == "spaced" and bars_seen == 2 and "stirrup" not in values:
                    values["stirrup"] = cell["text"].lstrip(": ")
                else:
                    continue
                used.append(cell)
            if values.get("top_bar") or values.get("stirrup"):
                by_mark.setdefault(owner["text"], []).append({"position": position["text"], "levels_text": None, "levels": None,
                                                              "values": values, "ditto": []})
        for mark_text, mark_rows in by_mark.items():
            tables.append({"mark": schedule_mark(mark_text), "category": "beams", "layout": "unlabelled",
                           "labels": {"size": "(B X D)", "top_bar": "(상부근)", "bottom_bar": "(하부근)", "stirrup": "(늑근)"},
                           "rows": mark_rows})
        if by_mark:
            claimed.update(id(t) for t in used)
    return tables


# ── wall sections (basement retaining walls drawn as sections, bars written beside them) ──

SECTION_BAR = re.compile(r"^(?P<bar>[A-Z]{0,3}D\d{2}@[\d,]+)\((?P<face>INT|EXT)\.?(?P<dir>VER|HOR)?\.?\)(?P<add>:?ADDBAR)?$")
SECTION_DIRECTION = {"VER": "vertical", "VER.": "vertical", "VERT.": "vertical", "수직근": "vertical",
                     "HOR": "horizontal", "HOR.": "horizontal", "HORI.": "horizontal", "수평근": "horizontal"}
SECTION_THK = re.compile(r"^(?:THK|T)\.?[:=]?(\d{2,4})(?:MM)?$")


def _wall_section_tables(texts, claimed):
    """Walls drawn as sections, one per mark (지하외벽 일람표: RW1, RW2 ...): under the mark, per
    level ("B1" closing each block) the bars "HD 16 @ 200 (INT.)" / "(EXT.)" grouped by a VER. or
    HOR. word on the right, "THK:400mm" on the left and "HD 19 @ 200 (EXT.VER) : ADD BAR"."""
    free = [t for t in texts if id(t) not in claimed]
    bars = [(t, SECTION_BAR.match(_key(t["text"]))) for t in free]
    bars = [(t, m) for t, m in bars if m]
    if len(bars) < 2:
        return []
    marks = [t for t in free if schedule_mark(t["text"]) and not SECTION_BAR.match(_key(t["text"]))
             and not parse_level_text(t["text"])  # "B1" closing a level block is no wall mark here
             and any(t["y"] > b["y"] and abs(b["x"] - t["x"]) <= 10 * t["h"] for b, _m in bars)]
    tables = []
    for mark in marks:
        h, x0 = mark["h"], mark["x"]
        bottom = max((o["y"] for o in marks if o is not mark and o["y"] < mark["y"] and abs(o["x"] - x0) <= 10 * h),
                     default=float("-inf"))
        within = lambda t: bottom < t["y"] < mark["y"]
        own = [(t, m) for t, m in bars if within(t) and abs(t["x"] - x0) <= 10 * h]
        if not own:
            continue
        levels = sorted((t for t in free if within(t) and abs(t["x"] - x0) <= 10 * h and len(_key(t["text"])) <= 6
                         and parse_level_text(t["text"]) and not SECTION_BAR.match(_key(t["text"]))), key=lambda t: -t["y"])
        words = [t for t in free if within(t) and 0 < t["x"] - x0 <= 20 * h and _key(t["text"]) in SECTION_DIRECTION]
        thicknesses = [t for t in free if within(t) and 0 < x0 - t["x"] <= 12 * h and SECTION_THK.match(_key(t["text"]))]
        tops = [mark["y"]] + [t["y"] for t in levels]
        blocks = [(levels[i] if i < len(levels) else None, tops[i], levels[i]["y"] if i < len(levels) else bottom)
                  for i in range(max(len(levels), 1))]
        rows, used = [], [mark] + levels
        for level, top, low in blocks:
            values = {}
            for text, found in own:
                if not low < text["y"] < top:
                    continue
                direction = SECTION_DIRECTION.get((found.group("dir") or "") + ".") if found.group("dir") else None
                if direction is None:
                    above = [w for w in words if low < w["y"] < top and w["y"] >= text["y"] - 0.6 * text["h"]]
                    word = min(above, key=lambda w: w["y"] - text["y"], default=None)
                    direction = SECTION_DIRECTION[_key(word["text"])] if word else None
                    if word:
                        used.append(word)
                if direction is None:
                    continue
                key = "add_bar" if found.group("add") else f"{direction}_bar" + ("_ext" if found.group("face") == "EXT" else "")
                values.setdefault(key, found.group("bar"))
                used.append(text)
            thick = [t for t in thicknesses if low < t["y"] < top]
            if thick:
                values["thickness"] = SECTION_THK.match(_key(thick[0]["text"])).group(1)
                used.append(thick[0])
            if values.get("vertical_bar") or values.get("vertical_bar_ext"):
                values.setdefault("vertical_bar", values.get("vertical_bar_ext"))
                values.setdefault("horizontal_bar", values.get("horizontal_bar_ext"))
                text = level["text"] if level else None
                rows.append({"position": None, "levels_text": text, "levels": parse_level_text(text) if text else None,
                             "values": {k: v for k, v in values.items() if v}, "ditto": []})
        if rows:
            claimed.update(id(t) for t in used)
            tables.append({"mark": schedule_mark(mark["text"]), "category": "walls", "layout": "wall_section",
                           "labels": {"vertical_bar": "VER.", "horizontal_bar": "HOR.", "thickness": "THK"}, "rows": rows})
    return tables


DETAIL_HEAD = re.compile(r"^(?:BASE|RETAINING)?WALLDETAIL[-:]?(?P<mark>[A-Z0-9\-]{1,10}?)"
                         r"(?:\((?:THK|T)\.?[:=]?(?P<thk>\d{1,2}(?:,\d{3})|\d{2,4})MM\))?$")
DETAIL_BAR = re.compile(r"^(?P<bar>[A-Z]{0,3}D\d{2}@[\d,]+)(?P<add>\(ADD\.?BAR\))?$")
DETAIL_ALONE_HALF = 25  # half-width (text heights) of a detail whose header has no neighbour on its row


def _level_below(level):
    """The storey under ``level`` ("1" → "B1", "B1" → "B2", "3" → "2")."""
    if level.startswith("B"):
        return "B" + str(int(level[1:]) + 1)
    return str(int(level) - 1) if int(level) > 1 else "B1"


def _wall_detail_tables(texts, claimed):
    """Walls drawn as sections side by side, a header over each ("BASEWALL DETAIL BW1 (THK:400mm)"):
    floor labels ("1F", "B1", "B2") down the section close each storey band; in a band the first
    row of bars ("UHD19@200", one per face) is the vertical bars, the next row the horizontal ones,
    and "HD13@200(ADD.BAR)" the extra verticals. Ties ("HD10@200(V)x200(H)") are left out."""
    free = [t for t in texts if id(t) not in claimed]
    heads = []
    for text in free:
        found = DETAIL_HEAD.match(_key(text["text"]))
        if found and schedule_mark(found.group("mark")):
            heads.append((text, found))
    if not heads:
        return []
    centers = {id(t): _center(t) for t, _f in heads}
    tables = []
    for head, found in heads:
        h, x, y = head["h"], centers[id(head)], head["y"]
        row = sorted((centers[id(t)] for t, _f in heads if abs(t["y"] - y) <= 2 * h and t is not head))
        left = max((c for c in row if c < x), default=None)
        right = min((c for c in row if c > x), default=None)
        half = DETAIL_ALONE_HALF * h
        lo = (left + x) / 2 if left is not None else x - ((right - x) / 2 if right is not None else half)
        hi = (right + x) / 2 if right is not None else x + ((x - left) / 2 if left is not None else half)
        below = [t["y"] for t, _f in heads if t["y"] < y - 2 * h and lo < centers[id(t)] < hi]
        bottom = max(below, default=float("-inf"))
        inside = [t for t in free if t is not head and lo <= _center(t) < hi and bottom < t["y"] < y]
        bars = [(t, DETAIL_BAR.match(_key(t["text"]))) for t in inside]
        bars = [(t, m) for t, m in bars if m]
        if not bars:
            continue
        labels = {}
        for t in inside:
            levels = parse_level_text(t["text"]) if len(_key(t["text"])) <= 4 else None
            if levels and len(levels) == 1 and not DETAIL_BAR.match(_key(t["text"])):
                labels.setdefault(levels[0], t)
        labels = sorted(labels.values(), key=lambda t: -t["y"])
        bands = [(None, labels[0], y)] if labels else [(None, None, y)]
        bands += [(upper, lower, upper["y"]) for upper, lower in zip(labels, labels[1:])]
        rows, used = [], [head] + labels
        for upper, lower, top in bands:
            low = lower["y"] if lower else bottom
            mine = sorted(((t, m) for t, m in bars if low < t["y"] < top), key=lambda b: -b[0]["y"])
            plain = [(t, m) for t, m in mine if not m.group("add")]
            lines = []
            for text, match in plain:
                if lines and abs(lines[-1][0][0]["y"] - text["y"]) <= text["h"]:
                    lines[-1].append((text, match))
                else:
                    lines.append([(text, match)])
            values = {}
            for line, key in zip(lines, ("vertical_bar", "horizontal_bar")):
                line.sort(key=lambda b: b[0]["x"])
                values[key] = line[0][1].group("bar")
                if len(line) > 1:
                    values[key + "_ext"] = line[-1][1].group("bar")
                used += [t for t, _m in line]
            extra = [(t, m) for t, m in mine if m.group("add")]
            if extra:
                values["add_bar"] = extra[0][1].group("bar")
                used.append(extra[0][0])
            if not values.get("vertical_bar"):
                continue
            if found.group("thk"):
                values["thickness"] = found.group("thk").replace(",", "")
            levels_text = None
            if lower is not None:
                below_label = lower["text"].strip()
                if upper is not None:
                    top_level = _level_below(parse_level_text(upper["text"])[0])
                    span = _level_span(parse_level_text(lower["text"])[0], top_level)
                    below_label = span[0] + "~" + span[-1] if len(span) > 1 else span[0]
                levels_text = below_label
            rows.append({"position": None, "levels_text": levels_text,
                         "levels": parse_level_text(levels_text) if levels_text else None, "values": values, "ditto": []})
        if rows:
            claimed.update(id(t) for t in used)
            tables.append({"mark": schedule_mark(found.group("mark")), "category": "walls", "layout": "wall_detail",
                           "labels": {"vertical_bar": "VER.", "horizontal_bar": "HOR.", "thickness": "THK"}, "rows": rows})
    return tables


BAR_DETAIL_HEAD = re.compile(r"^(?P<mark>[A-Z]{0,3}W\d{1,2}[A-Z]?)(?:벽체|벽)?배근(?:도|상세도?)?$")
BAR_DETAIL_BAR = re.compile(r"^(?P<bar>[A-Z]{0,3}D\d{2}@[\d,]+)\((?P<way>수직|수평|VER|HOR)\.?근?\)$")
BAR_DETAIL_THK = re.compile(r"^\(?(?:THK|T)\.?[:=]?(\d{2,4})(?:MM)?\)?$")
BAR_DETAIL_REACH = 25  # text heights around the head its bars are written in


def _wall_bar_details(texts, claimed):
    """One wall type drawn as a detail with its bars written out: "W1 벽체 배근도", "(Thk=200mm)",
    "HD13@200(수직근)", "HD10@200(수평근)". Each bar goes to the nearest head over it."""
    free = [(t, _key(t["text"])) for t in texts if id(t) not in claimed]
    heads = [(t, m) for t, key in free if (m := BAR_DETAIL_HEAD.match(key)) and schedule_mark(m.group("mark"))]
    values, used = {}, {}
    for text, key in free if heads else ():
        bar, thick = BAR_DETAIL_BAR.match(key), BAR_DETAIL_THK.match(key)
        if not (bar or thick):
            continue
        near = [(abs(_center(text) - _center(head)) + head["y"] - text["y"], i) for i, (head, _m) in enumerate(heads)
                if 0 < head["y"] - text["y"] <= BAR_DETAIL_REACH * head["h"]
                and abs(_center(text) - _center(head)) <= BAR_DETAIL_REACH * head["h"]]
        if not near:
            continue
        index = min(near)[1]
        name = "thickness" if thick else "vertical_bar" if bar.group("way") in ("수직", "VER") else "horizontal_bar"
        if name not in values.setdefault(index, {}):
            values[index][name] = thick.group(1) if thick else bar.group("bar")
            used.setdefault(index, []).append(text)
    tables = []
    for index, found in values.items():
        if not (found.get("vertical_bar") and found.get("horizontal_bar")):
            continue
        claimed.update(id(t) for t in used[index] + [heads[index][0]])
        tables.append({"mark": schedule_mark(heads[index][1].group("mark")), "category": "walls", "layout": "wall_bar_detail",
                       "labels": {"vertical_bar": "수직근", "horizontal_bar": "수평근", "thickness": "THK"},
                       "rows": [{"position": None, "levels_text": None, "levels": None, "values": found, "ditto": []}]})
    return tables


def read_tables(texts, foundation=False, dimensions=None):
    """Schedule tables of one frame. ``foundation``: the sheet is titled as foundations, so bar,
    direction and width columns of mat and wall footing tables are read too. ``dimensions``: the
    frame's dimensions, which size a column drawn as a section with dimension lines."""
    claimed = set()
    tables = _header_tables(texts, claimed, foundation) + _label_column_tables(texts, claimed, foundation, dimensions)
    tables += _box_tables(texts, claimed)
    if not foundation:
        tables += _wall_bar_details(texts, claimed)
        tables += _wall_detail_tables(texts, claimed)
        tables += _wall_section_tables(texts, claimed)
        tables += _unlabelled_beam_tables(texts, claimed)
    return [t for t in tables if t["mark"]][:MAX_TABLE_MARKS]


# ── notes and foundation specs ──────────────────────────────────────────────

NOTE_START = re.compile(r"^\s*(?:\d{1,2}\s*[.)]|[*※]|\(\d{1,2}\))")
REFERENCE = re.compile(r"참\s*고|참\s*조|REFER|SEE\s", re.I)
UNLABELLED = re.compile(r"(?:미\s*표\s*기|표\s*기\s*(?:하지|되지|가)?\s*(?:않은|없는))\s*(?P<word>[^:：]{1,12}?)\s*[:：]\s*"
                        r"(?P<mark>(?:-?\d{1,2}(?=[A-Za-z]{1,4}\d))?[A-Za-z][A-Za-z0-9\-]{0,10})")  # "BS1", "1S1"


def _next_line(texts, line, direction):
    h = line["h"]
    found = [t for t in texts if t is not line and abs(t["x"] - line["x"]) <= 1.5 * h
             and 0 < direction * (line["y"] - t["y"]) <= 2.6 * max(h, t["h"])]
    return min(found, key=lambda t: abs(line["y"] - t["y"])) if found else None


def _full_note(texts, hit):
    start, steps = hit, 0
    while not NOTE_START.match(start["text"]) and steps < 4:
        previous = _next_line(texts, start, -1)
        if previous is None:
            break
        start, steps = previous, steps + 1
    lines, current = [start], start
    for _ in range(6):
        following = _next_line(texts, current, 1)
        if following is None or NOTE_START.match(following["text"]):
            break
        lines.append(following)
        current = following
    return re.sub(r"\s+", " ", " ".join(line["text"] for line in lines)).strip()


def area_of(text):
    """parking / building from a plan title, a section name or a note subject; None if neither."""
    compact = _key(text)
    if "주차장" in compact or "PARKING" in compact:
        return "parking"
    if re.search(r"아파트|주동|\d{2,4}동|동구조|APT", compact):
        return "building"
    return None


def classify_note(text):
    unlabelled = UNLABELLED.search(text)
    if unlabelled:
        from . import quantity_member_links
        word = unlabelled.group("word").strip()
        return {"kind": "unlabelled_default", "text": text, "member_word": word,
                "category": quantity_member_links.title_category(word),
                "mark": sid.normalize_mark(unlabelled.group("mark"))}
    if REFERENCE.search(text) and re.search(r"평면|PLAN|도면", text, re.I) and not re.search(r"일반사항|상세|표준", text):
        subject = re.match(r"^\s*(?:\d{1,2}\s*[.)]\s*)?(.*?)(?:부분|영역|구간|부위)", text)
        return {"kind": "reference", "text": text, "area": area_of(subject.group(1)) if subject else None}
    return None


def read_notes(texts):
    notes, seen = [], set()
    for hit in texts:
        if not (REFERENCE.search(hit["text"]) or UNLABELLED.search(hit["text"])):
            continue
        note = classify_note(_full_note(texts, hit))
        if note and note["text"] not in seen:
            seen.add(note["text"])
            notes.append(note)
        if len(notes) >= MAX_NOTES:
            break
    return notes


def read_specs(texts):
    """Rebar, size and thickness texts of a foundation plan (non-plotting Defpoints excluded)."""
    found, order = {}, []
    labels = [t for t in texts if SPEC_LABEL.match(t["text"])]
    for text in texts:
        if str(text.get("layer") or "").casefold() == "defpoints":
            continue
        kind = next((name for name, pattern in SPEC_PATTERNS if pattern.search(text["text"])), None)
        if kind is None:
            continue
        key = (kind, text["text"])
        if key not in found:
            found[key] = {"count": 0, "labels": {}}
            order.append(key)
        found[key]["count"] += 1
        if kind == "size" and len(text["text"]) <= 25:  # a pit or opening size names what it sizes
            near = [t for t in labels if abs(t["x"] - text["x"]) + abs(t["y"] - text["y"]) <= 6 * max(t["h"], text["h"])]
            if near:
                label = min(near, key=lambda t: abs(t["x"] - text["x"]) + abs(t["y"] - text["y"]))["text"]
                found[key]["labels"][label] = found[key]["labels"].get(label, 0) + 1
    rows = [{"kind": kind, "text": value, "count": found[(kind, value)]["count"],
             "label": max(found[(kind, value)]["labels"], key=found[(kind, value)]["labels"].get, default=None)}
            for kind, value in order]
    rows.sort(key=lambda row: -row["count"])
    return rows[:MAX_SPECS]


def is_foundation_plan(title):
    compact = _key(title)
    return ("기초" in compact or "FOUNDATION" in compact or "FOOTING" in compact) and "일람" not in compact \
        and "SCHEDULE" not in compact


# the steel grade by bar size as the drawings write it: "fy = 400 MPa(HD13이하)", "fy = 500 MPa (KS D 3504
# SD 500, D16이상의 철근)", "SD500 : D16~D25". A rule names one strength and one size bound or range.
GRADE_FY = re.compile(r"F\s*Y\s*=?\s*(\d{3})\s*(?:MPA|N/MM)|SD\s*(\d{3})(?!\d)", re.I)
GRADE_BOUND = re.compile(r"(?:H|S|U)?D\s*(\d{2})\s*(이하|이상|미만|초과)")
GRADE_RANGE = re.compile(r"(?:H|S|U)?D\s*(\d{2})\s*[~∼\-]\s*(?:H|S|U)?D?\s*(\d{2})(?!\d)")


GRADE_EXCEPT = re.compile(r"제외|EXCEPT")
GRADE_TRANSFER = re.compile(r"전이|TRANSFER")


def read_rebar_grades(texts):
    """[(fy MPa, smallest bar size, largest bar size, scope)] rules written on a sheet (None: no
    bound). scope: None for every bar, "transfer" for the transfer storey's beams and columns
    ("전이층 보, 기둥 주근의 D16이상"), "other" for the rest ("...을 제외한 D16이상")."""
    rules = []
    for text in texts:
        raw = str(text.get("text") or "")
        if len(raw) > 160:
            continue
        upper = raw.upper()
        strengths = {int(a or b) for a, b in GRADE_FY.findall(upper)}
        strengths = {fy for fy in strengths if fy in (300, 350, 400, 500, 550, 600, 700)}
        if len(strengths) != 1:
            continue  # no strength, or several in one line (a lap table title, a list of grades)
        fy = strengths.pop()
        bounds = GRADE_BOUND.findall(upper)
        ranges = GRADE_RANGE.findall(upper)
        if len(bounds) + len(ranges) != 1:
            continue
        if bounds:
            size, way = int(bounds[0][0]), bounds[0][1]
            rule = (fy, None, size if way == "이하" else size - 1) if way in ("이하", "미만") else (fy, size if way == "이상" else size + 1, None)
        else:
            low, high = sorted((int(ranges[0][0]), int(ranges[0][1])))
            rule = (fy, low, high)
        scope = "other" if GRADE_EXCEPT.search(upper) else "transfer" if GRADE_TRANSFER.search(upper) else None
        rules.append(rule + (scope,))
    return rules


def rebar_grade_tables(rules):
    """{"general": rows, "transfer": rows} for general_spec["rebar_grade_table"]: the rules for every
    bar (and for the bars other than the transfer members'), and those for the transfer members."""
    rules = [tuple(r) + (None,) * (4 - len(r)) for r in rules or []]
    return {"general": rebar_grade_table([r for r in rules if r[3] in (None, "other")]),
            "transfer": rebar_grade_table([r for r in rules if r[3] == "transfer"])}


def rebar_grade_table(rules):
    """general_spec["rebar_grade_table"] rows from the rules of all sheets (the most written strength
    wins a size), or None. Sizes no rule covers below a bound are taken as SD400, the usual grade."""
    if not rules:
        return None
    sizes = (10, 13, 16, 19, 22, 25, 29, 32, 35, 38, 41, 51)
    votes = {}
    for fy, low, high, *_scope in rules:
        for size in sizes:
            if (low is None or size >= low) and (high is None or size <= high):
                votes.setdefault(size, {}).setdefault(fy, 0)
                votes[size][fy] += 1
    if not votes:
        return None
    chosen = {size: max(v.items(), key=lambda kv: (kv[1], -kv[0]))[0] for size, v in votes.items()}
    table, previous = [], None
    for size in sizes:
        fy = chosen.get(size, 400)
        if table and fy == previous:
            table[-1]["bar_size_max"] = size
        else:
            table.append({"bar_size_max": size, "fy_mpa": fy, "grade": f"SD{fy}"})
        previous = fy
    table[-1]["bar_size_max"] = None  # the last rule runs on to the largest bars
    return table


def read_sheet_content(texts, title, dimensions=None):
    content = {"tables": read_tables(texts, foundation=is_foundation_title(title), dimensions=dimensions), "notes": read_notes(texts),
               "specs": read_specs(texts) if is_foundation_plan(title) else []}
    grades = read_rebar_grades(texts)
    if grades:
        content["rebar_grades"] = grades
    if SLAB_TITLE.search(_key(title)) or any(SLAB_CAPTION.match(_key(t.get("text"))) for t in texts):
        thickness = read_slab_thickness(texts)
        if thickness:
            content["slab_thickness"] = thickness
    return content


SLAB_TITLE = re.compile(r"슬[래라]브|SLAB|데크|DECK")
SLAB_CAPTION = re.compile(r"^슬[래라]브(일람표|리스트)|^SLAB(DATA)?(LIST|SCHEDULE)")
SLAB_MARK = re.compile(r"^-?\d{0,2}[A-Z]{0,3}S\d{1,2}[A-Z]?$")
THK_HEADER = re.compile(r"^(THK\.?|두께|THICKNESS)(\(MM\))?$")
MARK_HEADER = re.compile(r"^(MARK|SLABNO\.?|부호|기호)$")
THK_NOTE = re.compile(r"THK\.?\s*(\d{2,4})", re.I)
MARK_THK_NOTE = re.compile(r"^\s*([A-Z0-9-]+)\s*[:=]\s*THK\.?\s*[:=]?\s*(\d{2,4})", re.I)
THK_MM = re.compile(r"^(\d{2,4})MM$")


def _slab_marks(text):
    """Slab marks named in one schedule cell: "RS1 (근생)" → RS1, "-1LS1, 1LS1" → both."""
    cell = re.sub(r"\(.*?\)", "", _key(text))
    return [part for part in re.split(r"[,/]", cell) if SLAB_MARK.match(part)]


def read_slab_thickness(texts):
    """Slab thickness in mm by mark from a slab schedule (a MARK or SLAB NO. column and a THK.
    column), from a deck slab list (the mark and "150mm" side by side) and from notes naming one
    mark ("SS1: THK 150 (B1 ~ 1F)"); the default from notes such as ": THK.210". Other notes with
    a parenthesis ("THK.180 (욕실부분)", "FS1(THK. 300)") name exceptions and are not the default."""
    marks, default = {}, None
    for header in texts:
        if not THK_HEADER.match(_key(header["text"])):
            continue
        h = header.get("h") or 100.0
        mark_headers = [t for t in texts if MARK_HEADER.match(_key(t["text"])) and abs(t["y"] - header["y"]) < 3 * h]
        if not mark_headers:
            continue
        mark_x = min(mark_headers, key=lambda t: abs(t["x"] - header["x"]))["x"]
        span = abs(header["x"] - mark_x) or 10 * h
        for value in texts:
            digits = _key(value["text"]).replace(",", "")
            if value["y"] >= header["y"] - h or not digits.isdigit() or not 80 <= int(digits) <= 1500:
                continue
            if abs(value["x"] - header["x"]) > 0.6 * span:
                continue
            row = [t for t in texts if abs(t["y"] - value["y"]) < 0.8 * h and abs(t["x"] - mark_x) < 0.6 * span
                   and _slab_marks(t["text"])]
            if row:
                for mark in _slab_marks(min(row, key=lambda t: abs(t["x"] - mark_x))["text"]):
                    marks.setdefault(mark, int(digits))
    for text in texts:
        found = THK_MM.match(_key(text["text"]))
        h = text.get("h") or 100.0
        if not found or not 80 <= int(found.group(1)) <= 1500:
            continue
        left = [t for t in texts if abs(t["y"] - text["y"]) < 0.5 * h and 0 < text["x"] - t["x"] < 10 * h
                and len(_slab_marks(t["text"])) == 1 and _key(t["text"]) == _slab_marks(t["text"])[0]]
        if left:
            marks.setdefault(_key(max(left, key=lambda t: t["x"])["text"]), int(found.group(1)))
    for text in texts:
        named = MARK_THK_NOTE.match(_key(text["text"]))
        if named and SLAB_MARK.match(named.group(1)):
            marks.setdefault(named.group(1), int(named.group(2)))
            continue
        found = THK_NOTE.search(text["text"])
        if found and "(" not in text["text"] and default is None:
            default = int(found.group(1))
    if not marks and default is None:
        return None
    return {"marks": marks, "default": default}


# ── values and comparison with extracted members ────────────────────────────

def parse_size(text):
    match = re.search(r"(\d[\d,]*)\s*[X×x*]\s*(\d[\d,]*)", str(text or ""))
    return tuple(sorted(int(v.replace(",", "")) for v in match.groups())) if match else None


def parse_bars(text):
    groups = re.findall(r"(\d+)\s*-\s*[A-Z]{0,3}D(\d{2})", _key(text))
    return [(int(count), int(diameter)) for count, diameter in groups]


def parse_spaced(text):
    match = re.search(r"[A-Z]{0,3}D(\d{2})@(\d[\d,]*)", _key(text))
    return (int(match.group(1)), int(match.group(2).replace(",", ""))) if match else None


def parse_mm(text):
    key = _key(text).replace(",", "")
    return int(key) if key.isdigit() else None


def _diameter(value):
    match = re.search(r"(\d{2})", str(value or ""))
    return int(match.group(1)) if match else None


def _mm(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(round(value * 1000))


def _values(rows, keys):
    return [row["values"][key] for row in rows for key in keys if row["values"].get(key)]


def _compare_section(ai_a, ai_b, texts):
    sizes = {parse_size(t) for t in texts} - {None}
    if not sizes:
        return "cad_missing"
    a, b = _mm(ai_a), _mm(ai_b)
    if a is None and b is None:
        return "ai_missing"
    if a is not None and b is not None:
        return "match" if any(all(abs(x - y) <= 1 for x, y in zip(sorted((a, b)), size)) for size in sizes) else "differs"
    one = a if a is not None else b
    return "match" if any(abs(one - v) <= 1 for size in sizes for v in size) else "differs"


def _compare_bars(size, count, texts):
    groups = [parse_bars(t) for t in texts]
    groups = [g for g in groups if g]
    if not groups:
        return "cad_missing"
    diameter = _diameter(size)
    if diameter is None and not isinstance(count, int):
        return "ai_missing"
    ok_size = diameter is None or any(diameter == d for g in groups for _c, d in g)
    totals = {sum(c for c, _d in g) for g in groups} | {c for g in groups for c, _d in g}
    ok_count = not isinstance(count, int) or isinstance(count, bool) or count in totals
    return "match" if ok_size and ok_count else "differs"


def _compare_spaced(size, spacing_m, texts):
    spaced = {parse_spaced(t) for t in texts} - {None}
    if not spaced:
        return "cad_missing"
    diameter, spacing = _diameter(size), _mm(spacing_m)
    if diameter is None and spacing is None:
        return "ai_missing"
    ok = any((diameter is None or diameter == d) and (spacing is None or spacing == s) for d, s in spaced)
    return "match" if ok else "differs"


def _compare_mm(value_m, texts):
    values = {parse_mm(t) for t in texts} - {None}
    if not values:
        return "cad_missing"
    value = _mm(value_m)
    if value is None:
        return "ai_missing"
    return "match" if any(abs(value - v) <= 1 for v in values) else "differs"


def _ai_size(a, b):
    parts = [str(_mm(v)) for v in (a, b) if _mm(v) is not None]
    return "×".join(parts) or None


def _ai_spaced(size, spacing):
    spacing = _mm(spacing)
    return (str(size or "") + ("@" + str(spacing) if spacing is not None else "")) or None


def compare_member(category, item, rows):
    """Field-by-field comparison of one extracted member with schedule rows of its mark."""
    fields = []

    def add(field, label, ai, cad_texts, status):
        fields.append({"field": field, "label": label, "ai": ai,
                       "cad": ", ".join(dict.fromkeys(cad_texts)) or None, "status": status})

    get = item.get
    if category == "columns":
        sizes = _values(rows, ["size"])
        add("section", "단면", _ai_size(get("width_m"), get("depth_m")), sizes,
            _compare_section(get("width_m"), get("depth_m"), sizes))
        bars = _values(rows, ["main_bar"])
        add("main_bar", "주근", (f"{get('main_rebar_count')}-{get('main_rebar_size')}"
                                 if get("main_rebar_size") or get("main_rebar_count") else None),
            bars, _compare_bars(get("main_rebar_size"), get("main_rebar_count"), bars))
        hoops = _values(rows, ["hoop", "hoop_mid", "hoop_end"])
        add("hoop", "띠철근", _ai_spaced(get("tie_rebar_size"), get("tie_spacing_m")), hoops,
            _compare_spaced(get("tie_rebar_size"), get("tie_spacing_m"), hoops))
    elif category == "beams":
        sizes = _values(rows, ["size"])
        add("section", "단면", _ai_size(get("width_m"), get("depth_m")), sizes,
            _compare_section(get("width_m"), get("depth_m"), sizes))
        bars = _values(rows, ["top_bar", "bottom_bar", "main_bar"])
        add("main_bar", "주근(상부·하부)", (f"{get('main_rebar_count')}-{get('main_rebar_size')}"
                                         if get("main_rebar_size") or get("main_rebar_count") else None),
            bars, _compare_bars(get("main_rebar_size"), get("main_rebar_count"), bars))
        stirrups = _values(rows, ["stirrup"])
        add("stirrup", "늑근", _ai_spaced(get("stirrup_size"), get("stirrup_spacing_m")), stirrups,
            _compare_spaced(get("stirrup_size"), get("stirrup_spacing_m"), stirrups))
    elif category == "walls":
        thickness = _values(rows, ["thickness"])
        add("thickness", "두께", str(_mm(get("thickness_m"))) if _mm(get("thickness_m")) is not None else None,
            thickness, _compare_mm(get("thickness_m"), thickness))
        bars = _values(rows, ["vertical_bar", "horizontal_bar"])
        add("rebar", "수직·수평근", _ai_spaced(get("rebar_size"), get("rebar_spacing_m")), bars,
            _compare_spaced(get("rebar_size"), get("rebar_spacing_m"), bars))
    elif category == "foundations":
        depth = _values(rows, ["depth", "thickness"])
        add("thickness", "두께", str(_mm(get("thickness_m"))) if _mm(get("thickness_m")) is not None else None,
            depth, _compare_mm(get("thickness_m"), depth))
        plan_sizes = [f"{row['values']['length_x']} X {row['values']['length_y']}" for row in rows
                      if row["values"].get("length_x") and row["values"].get("length_y")]
        add("plan_size", "평면 크기", _ai_size(get("length_m"), get("width_m")), plan_sizes,
            _compare_section(get("length_m"), get("width_m"), plan_sizes))
        bars = _values(rows, ["rebar_1", "rebar_2", "rebar", "bottom_bar", "bottom_bar_x", "bottom_bar_y"])
        add("rebar", "배근", _ai_spaced(get("rebar_size"), get("rebar_spacing_m")), bars,
            _compare_spaced(get("rebar_size"), get("rebar_spacing_m"), bars))
    return fields


_NOTES = {
    "schedule_matches": "CAD 일람표({sheets})와 같습니다: {fields}.",
    "schedule_differs": "CAD 일람표({sheets})와 다릅니다: {fields} — 확인이 필요합니다.",
    "schedule_not_compared": "CAD 일람표({sheets})에 이 부호가 있으나 비교할 값이 없습니다.",
    "no_schedule_row_for_level": "CAD 일람표({sheets})에 이 층 범위의 행이 없습니다.",
    "not_in_schedule": "CAD 일람표에서 이 부호의 정의를 찾지 못했습니다.",
    "no_schedule_tables": "비교할 CAD 일람표 값이 없습니다.",
}
_STATUS_WORDS = {"match": "같음", "differs": "다름"}


def _field_text(field):
    if field["status"] == "match":
        return f"{field['label']} {field['cad']}"
    return f"{field['label']} AI {field['ai']} / CAD {field['cad']}"


def schedule_evidence(category, item, specs, levels, section_match):
    """Evidence for one member from the schedule specs of its mark (never changes the member)."""
    evidence = {"status": None, "sheets": [], "fields": [], "flags": [], "quantity_verified": False}
    candidates = [spec for spec in specs if section_match(item.get("section"), spec.get("section"))]
    if levels is not None:
        prefixed = [spec for spec in candidates if spec.get("levels") is not None]
        if prefixed:
            matching = [spec for spec in prefixed if set(spec["levels"]) & set(levels)]
            candidates = matching + [spec for spec in candidates if spec.get("levels") is None]
    if not candidates:
        evidence["status"] = "not_in_schedule"
        return evidence
    evidence["sheets"] = sorted({spec.get("drawing_number") or "?" for spec in candidates})
    if len(evidence["sheets"]) > 1:
        evidence["flags"].append("multiple_schedule_sheets")
    rows = [dict(row, levels=row.get("levels") or (parse_level_text(row["levels_text"]) if row.get("levels_text") else None))
            for spec in candidates for row in spec["rows"]]
    if levels is not None and any(row.get("levels") for row in rows):
        level_rows = [row for row in rows if row.get("levels") and set(row["levels"]) & set(levels)]
        if not level_rows:
            evidence["status"] = "no_schedule_row_for_level"
            return evidence
        rows = level_rows
    if any(d.endswith(":from_below") for row in rows for d in row.get("ditto") or []):
        evidence["flags"].append("ditto_from_below")
    fields = compare_member(category, item, rows)
    evidence["fields"] = fields
    statuses = {f["status"] for f in fields}
    evidence["status"] = ("schedule_differs" if "differs" in statuses
                          else "schedule_matches" if "match" in statuses else "schedule_not_compared")
    return evidence


def note_for(evidence):
    compared = [f for f in evidence.get("fields") or [] if f["status"] in _STATUS_WORDS]
    if evidence["status"] == "schedule_differs":
        compared = [f for f in compared if f["status"] == "differs"]
    note = _NOTES[evidence["status"]].format(sheets=", ".join(evidence.get("sheets") or []) or "-",
                                             fields=", ".join(_field_text(f) for f in compared) or "-")
    if "ditto_from_below" in evidence.get("flags", []):
        note += " 일부 값은 \"↑\" 표시로 아래 행에서 이어 읽었습니다."
    return note
