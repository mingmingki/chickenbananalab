"""What the quantity tool has learned from people checking its work — one store for every drawing.

There are countless design offices and the next drawing can come from any of them, so nothing here
is kept per office. Every answer people give (this layer is a wall, that one is not a member, the
mat is 1.2 m thick) is kept as an event (who, when, which job, what), and the knowledge used on the
next drawing is the sum over all of them:

- layer names with the role people confirmed, used on a new drawing only when at least two jobs
  agree (most of the time) and the geometry does not contradict it;
- the words inside layer names ("CONC", "벽체", "GIRDER") with the roles of the layers they were
  in, a hint when the geometry alone cannot decide;
- values people entered (foundation thickness), whose median replaces a fixed assumption;
- choices people made where the drawings say nothing (the grade of unmarked bars, a plain wall's
  bars, the outer face of a basement wall), used on a new drawing when at least two jobs agree.

A job's own answers apply to that job at once (when its drawings are read again). Plain SQLite
next to the job state, kept for good, never sent to an AI.

Facts checked by hand while building the tool (reference projects: drawings, the 3D review, manual
takeoffs) ship with the code in core/data/quantity_brain_seed.json; each project counts as one job,
like any other, so they are reviewed and changed through the code, not by writing to the store.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import statistics
import time
from collections import Counter, defaultdict
from contextlib import contextmanager

ROLES = ("wall", "wall_below", "wall_above", "column", "beam", "outline", "opening", "stair")
NONE = "none"                # "not a member", as a vote
NAME_MIN_JOBS = 2            # a layer name is trusted on new drawings after this many jobs ...
NAME_MIN_SHARE = 0.8         # ... agreeing this much
WORD_MIN_VOTES = 3           # a word in layer names is a hint after this many votes ...
WORD_MIN_SHARE = 0.75        # ... this much for one role
MAX_EVENTS_READ = 20000
CHOICE_MIN_JOBS = 2          # a choice people made is used on new drawings after this many jobs ...
CHOICE_MIN_SHARE = 0.75      # ... agreeing this much
LAYER_KINDS = ("confirm", "correct", "check")  # events whose payload is {layer name: role}
SEED_PATH = os.path.join(os.path.dirname(__file__), "data", "quantity_brain_seed.json")


def seed_events(path=SEED_PATH):
    """[(job, kind, payload)] of the facts checked by hand (one job per reference project)."""
    try:
        with open(path, encoding="utf-8") as handle:
            seed = json.load(handle)
    except (OSError, ValueError):
        return []
    out = []
    for job, info in (seed.get("jobs") or {}).items():
        layers = {str(n)[:200]: (r if r in ROLES else None) for n, r in (info.get("layers") or {}).items()}
        if layers:
            out.append((job, "check", layers))
        for name, value in (info.get("values") or {}).items():
            if isinstance(value, (int, float)):
                out.append((job, "value", {"name": name, "value": float(value)}))
    return out


def words_of(name):
    """Words of a layer name: Latin runs of 2+ letters and Hangul runs ("0_STR_CONC" → STR, CONC)."""
    return [w for w in re.findall(r"[A-Z]{2,}|[가-힣]{2,}", str(name or "").upper())]


class Brain:
    def __init__(self, path, seed=SEED_PATH):
        self.path = path
        self.seed = seed

    @contextmanager
    def connection(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("CREATE TABLE IF NOT EXISTS event (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, "
                               "profile TEXT, owner TEXT, job TEXT, kind TEXT NOT NULL, payload TEXT NOT NULL)")
            # what each job could not do (quantity_feedback.summary), the latest per job and part:
            # not answers, so never read as knowledge; staff see which gaps come back on many drawings
            connection.execute("CREATE TABLE IF NOT EXISTS job_gap (job TEXT NOT NULL, part TEXT NOT NULL, at REAL NOT NULL, "
                               "owner TEXT, items TEXT NOT NULL, PRIMARY KEY (job, part))")
            yield connection
            connection.commit()
        finally:
            connection.close()

    def learn(self, layers, owner=None, job=None, kind="confirm"):
        """Keep people's answers {layer name: role or None}. Returns how many were kept."""
        layers = {str(name)[:200]: (role if role in ROLES else None) for name, role in (layers or {}).items()}
        if not layers:
            return 0
        with self.connection() as c:
            c.execute("INSERT INTO event (at, owner, job, kind, payload) VALUES (?,?,?,?,?)",
                      (time.time(), str(owner or ""), str(job or "")[:200], kind, json.dumps(layers, ensure_ascii=False)))
        return len(layers)

    def learn_value(self, name, value, owner=None, job=None):
        """Keep a value a person entered (e.g. name "foundation:tower", value 1.2)."""
        with self.connection() as c:
            c.execute("INSERT INTO event (at, owner, job, kind, payload) VALUES (?,?,?,?,?)",
                      (time.time(), str(owner or ""), str(job or "")[:200], "value",
                       json.dumps({"name": str(name)[:60], "value": float(value)})))

    def learn_choice(self, name, value, owner=None, job=None):
        """Keep a choice a person made (e.g. name "override:grade", value "SD500"; a bar text; on/off)."""
        if not isinstance(value, (str, bool)):
            return
        with self.connection() as c:
            c.execute("INSERT INTO event (at, owner, job, kind, payload) VALUES (?,?,?,?,?)",
                      (time.time(), str(owner or ""), str(job or "")[:200], "choice",
                       json.dumps({"name": str(name)[:60], "value": value if isinstance(value, bool) else value[:60]},
                                  ensure_ascii=False)))

    def remember(self, kind, payload, owner=None, job=None):
        """Keep another kind of answer for later learning (e.g. kind "ask": a question about a marked
        spot of a plan, what the AI proposed and what the person accepted). Not read as layer roles."""
        with self.connection() as c:
            c.execute("INSERT INTO event (at, owner, job, kind, payload) VALUES (?,?,?,?,?)",
                      (time.time(), str(owner or ""), str(job or "")[:200], str(kind)[:20], json.dumps(payload, ensure_ascii=False)[:20000]))

    def _events(self):
        with self.connection() as c:
            rows = c.execute("SELECT job, kind, payload FROM event ORDER BY id DESC LIMIT ?", (MAX_EVENTS_READ,)).fetchall()
        return [(job, kind, json.loads(payload)) for job, kind, payload in rows]

    def corrections(self, job):
        """The latest answer per layer name given in one job (applied to that job as they are)."""
        latest = {}
        for event_job, kind, payload in self._events():  # newest first
            if event_job != job or kind not in LAYER_KINDS:
                continue
            for name, role in payload.items():
                latest.setdefault(name, role)
        return latest

    def knowledge(self, exclude_job=None):
        """The sum of every job's answers: {"names": {name: {"role", "jobs", "share"}}, "words":
        {word: {role: votes}}, "values": {name: median}}. A job's latest answer per name counts once,
        and a job's value its latest entry."""
        per_job = defaultdict(dict)
        per_job_values = defaultdict(dict)
        per_job_choices = defaultdict(dict)
        for job, kind, payload in self._events() + (seed_events(self.seed) if self.seed else []):  # newest first, the seed last
            if kind == "value":
                per_job_values[job].setdefault(payload.get("name"), payload.get("value"))
                continue
            if kind == "choice":
                if not (exclude_job and job == exclude_job) and isinstance(payload.get("value"), (str, bool)):
                    per_job_choices[job].setdefault(payload.get("name"), payload.get("value"))
                continue
            if kind not in LAYER_KINDS:
                continue
            if exclude_job and job == exclude_job:
                continue
            for name, role in payload.items():
                per_job[job].setdefault(name, role or NONE)
        votes = defaultdict(Counter)
        words = defaultdict(Counter)
        for answers in per_job.values():
            for name, role in answers.items():
                votes[name][role] += 1
                for word in set(words_of(name)):
                    words[word][role] += 1
        names = {}
        for name, counter in votes.items():
            role, count = counter.most_common(1)[0]
            names[name] = {"role": None if role == NONE else role, "jobs": count, "share": round(count / sum(counter.values()), 3)}
        values = defaultdict(list)
        for entries in per_job_values.values():
            for name, value in entries.items():
                if isinstance(value, (int, float)):
                    values[name].append(value)
        picked = defaultdict(Counter)
        for entries in per_job_choices.values():
            for name, value in entries.items():
                picked[name][json.dumps(value, ensure_ascii=False)] += 1
        choices = {}
        for name, counter in picked.items():
            value, count = counter.most_common(1)[0]
            choices[name] = {"value": json.loads(value), "jobs": count, "total": sum(counter.values()),
                             "share": round(count / sum(counter.values()), 3)}
        return {"names": names, "words": {w: dict(c) for w, c in words.items()},
                "values": {k: statistics.median(vs) for k, vs in values.items() if vs},
                "value_jobs": {k: len(vs) for k, vs in values.items() if vs}, "choices": choices}

    def events(self, limit=50, kind=None):
        """The newest events (all kinds, or one), each with its id so a wrong one can be taken out."""
        with self.connection() as c:
            if kind:
                rows = c.execute("SELECT id, at, owner, job, kind, payload FROM event WHERE kind = ? ORDER BY id DESC LIMIT ?",
                                 (kind, limit)).fetchall()
            else:
                rows = c.execute("SELECT id, at, owner, job, kind, payload FROM event ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{"id": r[0], "at": r[1], "owner": r[2], "job": r[3], "kind": r[4], "payload": json.loads(r[5])} for r in rows]

    def forget(self, ids):
        """Take wrong answers out for good (by event id). Returns how many were taken out."""
        clean = []
        for i in list(ids or [])[:500]:
            if isinstance(i, bool):
                continue
            if isinstance(i, int) or (isinstance(i, str) and i.isdigit()):
                clean.append(int(i))
        ids = clean
        if not ids:
            return 0
        with self.connection() as c:
            cursor = c.execute(f"DELETE FROM event WHERE id IN ({','.join('?' * len(ids))})", ids)
            return cursor.rowcount

    def note_gaps(self, job, part, items, owner=None):
        """Keep what one job could not do ([{"id", "level", "title", "share", "checked"}], no file names),
        replacing what the same job and part kept before."""
        if not job:
            return
        with self.connection() as c:
            c.execute("INSERT OR REPLACE INTO job_gap (job, part, at, owner, items) VALUES (?,?,?,?,?)",
                      (str(job)[:200], str(part)[:20], time.time(), str(owner or ""),
                       json.dumps(list(items or [])[:200], ensure_ascii=False)[:60000]))

    def gaps(self, limit_jobs=300):
        """What jobs could not do, by item id over the newest jobs: [{"id", "level", "jobs", "checked",
        "last", "title" (the newest), "share" (the largest)}], the most frequent first."""
        with self.connection() as c:
            rows = c.execute("SELECT job, at, items FROM job_gap WHERE job IN (SELECT job FROM job_gap GROUP BY job "
                             "ORDER BY MAX(at) DESC LIMIT ?) ORDER BY at", (limit_jobs,)).fetchall()
        by_id = {}
        for job, at, items in rows:
            for entry in json.loads(items or "[]"):
                if not isinstance(entry, dict) or not entry.get("id"):
                    continue
                gap = by_id.setdefault(entry["id"], {"id": entry["id"], "level": entry.get("level"), "jobs": set(),
                                                     "checked": set(), "last": at, "title": "", "share": None})
                gap["jobs"].add(job)
                if entry.get("checked"):
                    gap["checked"].add(job)
                gap["last"], gap["title"], gap["level"] = at, entry.get("title") or gap["title"], entry.get("level") or gap["level"]
                if isinstance(entry.get("share"), (int, float)):
                    gap["share"] = max(gap["share"] or 0.0, float(entry["share"]))
        out = [dict(g, jobs=len(g["jobs"]), checked=len(g["checked"])) for g in by_id.values()]
        return sorted(out, key=lambda g: (-g["jobs"], -(g["share"] or 0), g["id"]))

    def summary(self):
        """How much has been kept: events per kind, jobs, people, first and last time."""
        with self.connection() as c:
            kinds = dict(c.execute("SELECT kind, COUNT(*) FROM event GROUP BY kind").fetchall())
            jobs, owners, first, last = c.execute(
                "SELECT COUNT(DISTINCT job), COUNT(DISTINCT owner), MIN(at), MAX(at) FROM event").fetchone()
        return {"events": sum(kinds.values()), "kinds": kinds, "jobs": jobs or 0, "owners": owners or 0,
                "first": first, "last": last}


NOTE_STATUS = {"added": "적용", "assumed": "가정·확인 필요", "planned": "추가 예정", "known": "알고 있음"}


def review_notes(applies=None, path=SEED_PATH):
    """What was learned while building and checking the tool across projects (what the drawings
    leave out, what is assumed, what is still to come): [{id, topic, status, status_label, seen,
    handling}], those for one part ("takeoff", "rebar", "reading", "3d") when ``applies`` is given."""
    try:
        with open(path, encoding="utf-8") as handle:
            notes = json.load(handle).get("notes") or []
    except (OSError, ValueError):
        return []
    out = []
    for note in notes:
        if applies and applies not in (note.get("applies") or []):
            continue
        out.append({"id": note.get("id"), "topic": note.get("topic"), "status": note.get("status"),
                    "status_label": NOTE_STATUS.get(note.get("status"), note.get("status")),
                    "seen": note.get("seen"), "handling": note.get("handling")})
    return out


def trusted_names(knowledge, names):
    """{layer name: role or None} for the names of a drawing that enough jobs agree on."""
    out = {}
    for name in names:
        info = ((knowledge or {}).get("names") or {}).get(name)
        if info and info["jobs"] >= NAME_MIN_JOBS and info["share"] >= NAME_MIN_SHARE:
            out[name] = info["role"]
    return out


def trusted_choices(knowledge):
    """{name: value} of the choices enough jobs agree on (used where the drawings say nothing)."""
    out = {}
    for name, info in ((knowledge or {}).get("choices") or {}).items():
        if info["jobs"] >= CHOICE_MIN_JOBS and info["share"] >= CHOICE_MIN_SHARE:
            out[name] = info["value"]
    return out


def word_hint(knowledge, name):
    """The role the words of a layer name point to (or None), from every job's answers."""
    total = Counter()
    for word in set(words_of(name)):
        total.update(((knowledge or {}).get("words") or {}).get(word) or {})
    if not total:
        return None
    role, count = total.most_common(1)[0]
    if count >= WORD_MIN_VOTES and count / sum(total.values()) >= WORD_MIN_SHARE and role != NONE:
        return role
    return None
