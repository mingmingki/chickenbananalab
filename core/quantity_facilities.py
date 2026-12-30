"""The small buildings of a housing site and the drawing files that are theirs.

A site numbers its shops, offices and guard houses like the tower they stand by ("301동 근생",
"203동 관리사무소"), so their sheets say "301동" and "203동" like the tower's own. The file names tell
them apart. What a facility's files say (its storey heights, its windows) is the facility's, and
the tower's sheets never lend it theirs.
"""
from __future__ import annotations

import os
import re
import unicodedata

FACILITIES = (("관리사무소", r"관리사무소|관리동"), ("경로당", r"경로당"), ("근린생활시설", r"근린생활(?:시설)?|근생|상가"),
              ("어린이집", r"어린이집|보육시설"), ("주민공동시설", r"주민공동(?:시설)?|커뮤니티|주민운동(?:시설)?|피트니스|휘트니스|독서실|도서관"),
              ("경비실", r"경비실"))
OF_OTHERS = re.compile(r"아파트|주동|주차장|단위세대")  # a set that draws more than the facility


def _plain(name):
    text = unicodedata.normalize("NFC", os.path.basename(str(name or "")))
    return re.sub(r"(?<=[가-힣])\s+(?=[가-힣])", "", text)


def facility_of(name):
    """(facility, its 동 or None) of a file whose name says it draws one small building only
    ("S-811~814 301동 근생 구조도" → ("근린생활시설", "301동")); None for every other file, also for a
    tower's set that draws a facility along ("101동 및 근린생활시설 입면도")."""
    text = _plain(name)
    found = [(label, words) for label, words in FACILITIES if re.search(words, text)]
    if len(found) != 1 or OF_OTHERS.search(text):
        return None
    label, words = found[0]
    numbered = set(re.findall(r"(\d{3,4})\s*동", text))
    own = set(re.findall(r"(?<![\d,~·&])(\d{3,4})\s*동[\s_\-(]*(?:" + words + ")", text))
    if not numbered and not own:
        return label, None
    return (label, own.pop() + "동") if len(own) == 1 and numbered <= own else None


def set_of(file, building):
    """The facility a plan of ``building`` ("301동") is of by its file's name, else None."""
    found = facility_of(file) if re.fullmatch(r"\d{3,4}동", building or "") else None
    return found[0] if found and found[1] in (None, building) else None


def split_name(building):
    """("203동", "관리사무소") of a building named by its facility, (name, None) of any other."""
    match = re.fullmatch(r"(\d{3,4}동)\s+(\S+)", building or "")
    return (match.group(1), match.group(2)) if match and match.group(2) in {label for label, _w in FACILITIES} else (building, None)


def own_files(files, number, facility):
    """The files among ``files`` that draw this facility: those naming its 동, else the only set of
    its kind on the site (a guard house drawn once, whatever 동 its sheets put it by)."""
    kind = {file: found for file in files for found in [facility_of(file)] if found and found[0] == facility}
    own = [file for file, found in kind.items() if found[1] == number]
    return own or (list(kind) if len({found[1] for found in kind.values()}) == 1 else [])
