"""The staff page of what the quantity tool has learned (학습 현황): what is kept in the brain
(quantity_brain), what of it is already used on new drawings and what still waits for more jobs,
and the newest answers with a way to take a wrong one out.

Plain data for the template; nothing here changes the store except ``forget``.
"""
from __future__ import annotations

import datetime
import json
from zoneinfo import ZoneInfo

from . import quantity_brain as qb
from .quantity_assumed import EDITABLE, LEARNED_CHOICES

KST = ZoneInfo("Asia/Seoul")
KIND_LABELS = {"confirm": "확인", "correct": "고침", "check": "기준 현장", "value": "입력한 값",
               "choice": "고른 값", "ask": "도면 질문"}
ROLE_LABELS = {"wall": "벽", "wall_below": "아래층 벽", "wall_above": "위층 벽", "column": "기둥", "beam": "보",
               "outline": "외곽선", "opening": "개구부", "stair": "계단", None: "부재 아님", qb.NONE: "부재 아님"}
VALUE_LABELS = {"foundation:tower": ("기초 두께 (주동)", "m"), "foundation:parking": ("기초 두께 (지하주차장)", "m")}
MAX_NAMES = 300
MAX_WORDS = 80
MAX_GAPS = 60
GAP_LEVELS = {"missing": "빠짐", "default": "기본값", "check": "확인"}


def when(at):
    if not at:
        return ""
    return datetime.datetime.fromtimestamp(float(at), KST).strftime("%Y-%m-%d %H:%M")


def value_label(name):
    """(label, unit) of a learned value or choice name ("override:slab_thickness", "foundation:tower")."""
    if name in VALUE_LABELS:
        return VALUE_LABELS[name]
    key = str(name or "").split(":", 1)[-1]
    spec = EDITABLE.get(key)
    if spec:
        return spec["label"], spec.get("unit", "")
    return str(name), ""


def shown_value(name, value):
    """A value or choice as a person reads it (on/off choices in words)."""
    key = str(name or "").split(":", 1)[-1]
    spec = EDITABLE.get(key) or {}
    if isinstance(value, bool):
        return spec.get("on", "넣기") if value else "빼기"
    if isinstance(value, (int, float)):
        return f"{value:g}{value_label(name)[1]}"
    return str(value)


def event_text(kind, payload):
    """One line of what an answer said."""
    if kind in qb.LAYER_KINDS and isinstance(payload, dict):
        items = [f"{name} → {ROLE_LABELS.get(role, role)}" for name, role in payload.items()]
        more = f" 외 {len(items) - 4}개" if len(items) > 4 else ""
        return f"레이어 {len(items)}개: " + ", ".join(items[:4]) + more
    if kind in ("value", "choice") and isinstance(payload, dict):
        name = payload.get("name")
        return f"{value_label(name)[0]} = {shown_value(name, payload.get('value'))}"
    if kind == "ask" and isinstance(payload, dict):
        text = str(payload.get("text") or "")[:80]
        answer = str(payload.get("answer") or "")[:80]
        return f"질문: {text}" + (f" / 답: {answer}" if answer else "") + (" (받아들임)" if payload.get("accepted") else "")
    return json.dumps(payload, ensure_ascii=False)[:160]


def page_data(brain, kind=None, limit=100, users=None, job_titles=None, recent=None):
    """Everything the page shows. ``users``: {owner id: name}; ``job_titles``: {job id: title};
    ``recent``: the newest events (brain.events) when already read."""
    users, job_titles = users or {}, job_titles or {}
    summary = brain.summary()
    known = brain.knowledge()
    names = []
    for name, info in known["names"].items():
        used = info["jobs"] >= qb.NAME_MIN_JOBS and info["share"] >= qb.NAME_MIN_SHARE
        names.append({"name": name, "role": ROLE_LABELS.get(info["role"], info["role"]), "jobs": info["jobs"],
                      "share": round(info["share"] * 100), "used": used,
                      "status": "새 도면에 씀" if used else (f"현장 {qb.NAME_MIN_JOBS - info['jobs']}개 더 필요"
                                                         if info["jobs"] < qb.NAME_MIN_JOBS else "답이 갈림")})
    names.sort(key=lambda n: (not n["used"], -n["jobs"], n["name"]))
    words = []
    for word, votes in known["words"].items():
        total = sum(votes.values())
        role, count = max(votes.items(), key=lambda item: item[1])
        used = count >= qb.WORD_MIN_VOTES and count / total >= qb.WORD_MIN_SHARE and role != qb.NONE
        words.append({"word": word, "role": ROLE_LABELS.get(role, role), "votes": count, "total": total,
                      "share": round(count * 100 / total), "used": used})
    words.sort(key=lambda w: (not w["used"], -w["total"], w["word"]))
    values = []
    for name, median in sorted(known["values"].items()):
        label, _unit = value_label(name)
        values.append({"name": name, "label": label, "value": shown_value(name, round(median, 3)),
                       "jobs": known.get("value_jobs", {}).get(name, 0)})
    trusted = qb.trusted_choices(known)
    choices = []
    for name, info in sorted(known.get("choices", {}).items()):
        key = name.split(":", 1)[-1]
        carried = key in LEARNED_CHOICES
        used = carried and name in trusted
        if not carried:
            status = "이 현장에만 씀"
        elif used:
            status = "새 도면에 씀"
        elif info["jobs"] < qb.CHOICE_MIN_JOBS:
            status = f"현장 {qb.CHOICE_MIN_JOBS - info['jobs']}개 더 필요"
        else:
            status = "답이 갈림"
        choices.append({"name": name, "label": value_label(name)[0], "value": shown_value(name, info["value"]),
                        "jobs": info["jobs"], "total": info["total"], "share": round(info["share"] * 100),
                        "used": used, "status": status})
    events = []
    for event in recent if recent is not None else brain.events(limit=limit, kind=kind):
        events.append({"id": event["id"], "at": when(event["at"]), "kind": event["kind"],
                       "kind_label": KIND_LABELS.get(event["kind"], event["kind"]),
                       "owner": users.get(event["owner"]) or (event["owner"] or "-"),
                       "job": job_titles.get(event["job"]) or (event["job"][:12] if event["job"] else "-"),
                       "text": event_text(event["kind"], event["payload"])})
    kinds = [{"kind": k, "label": KIND_LABELS.get(k, k), "count": c}
             for k, c in sorted(summary["kinds"].items(), key=lambda item: -item[1])]
    gaps = [dict(g, last=when(g["last"]), level_label=GAP_LEVELS.get(g["level"], g["level"] or "-"),
                 share=round(g["share"] * 100) if g.get("share") is not None else None)
            for g in brain.gaps()][:MAX_GAPS]
    return {"summary": dict(summary, first=when(summary["first"]), last=when(summary["last"])), "kinds": kinds,
            "names": names[:MAX_NAMES], "names_total": len(names), "names_used": sum(n["used"] for n in names),
            "words": words[:MAX_WORDS], "words_used": sum(w["used"] for w in words),
            "values": values, "choices": choices, "events": events, "kind": kind or "", "gaps": gaps,
            "seed_jobs": len({job for job, _k, _p in qb.seed_events(brain.seed)}) if brain.seed else 0,
            "rules": {"name_jobs": qb.NAME_MIN_JOBS, "name_share": round(qb.NAME_MIN_SHARE * 100),
                      "word_votes": qb.WORD_MIN_VOTES, "word_share": round(qb.WORD_MIN_SHARE * 100),
                      "choice_jobs": qb.CHOICE_MIN_JOBS, "choice_share": round(qb.CHOICE_MIN_SHARE * 100)}}
