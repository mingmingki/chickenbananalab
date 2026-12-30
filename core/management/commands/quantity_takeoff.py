"""Free CAD quantity takeoff of a drawing folder, without the web page and without AI.

    python manage.py quantity_takeoff <folder or files ...> --out 수량산출.xlsx

Takes the structural and architectural CAD of one project (DWG, DXF or ZIP; folders are read
recursively) and runs exactly what the page's free CAD path runs: the floor job (DWG → DXF with
the free converter, plans by floor, the schedules and the window and door schedule), then the
floor takeoff, the rebar and the architectural takeoff, and writes the same Excel the page
downloads (요약, 층별 집계, 층별 철근, 건축 집계, 창호 집계, 임의로 정한 것, 검토 사항).

Where the drawings say nothing the takeoff goes on with an assumed value and lists it in
'임의로 정한 것'. ``--set key=value`` changes one (the keys of quantity_assumed.EDITABLE, e.g.
slab_bars=HD13@200, plain_wall_bars=D10@250, foundation_bars=HD19@300, slab_thickness=210) and
``--foundation 101동=1.5`` gives a building's mat thickness in metres.

``--review 검토.html`` writes the 2D·3D review page (the 3D turns freely; the plan, the section of
the storeys and the quantities of each storey beside it). Fixes made there (storey heights, assumed
values, foundations, members) are downloaded as a feedback file and come back with
``--feedback 피드백.json``. ``--cache 현장.cache.json.gz`` keeps the read drawings, so running again
with feedback takes seconds instead of reading every DWG again.
"""
import gzip
import json
import os
import re
import shutil
import tempfile
import time
import unicodedata

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.test import RequestFactory, override_settings

CAD_EXTENSIONS = (".dwg", ".dxf", ".zip")


ARCHIVE_FOLDER = re.compile(r"아카이브|archive|^old$|backup|백업|이전\s*도면|구버전|폐기|^_?trash", re.I)


def collect(paths):
    """The CAD files of the given files and folders (folders recursively, macOS ._ files left out).

    A project folder as it is kept often holds the same sheets more than once: an archive of old
    issues, the xref-bound copies next to the working ones. Archive folders are left out (unless
    nothing else is there) and a file name met in several folders is read once: the newest copy,
    then the working copy over the xref-bound one, then the one nearest the top."""
    found, archived = [], []
    for path in paths:
        if os.path.isdir(path):
            for root, dirs, names in os.walk(path):
                dirs[:] = sorted(d for d in dirs if not d.startswith((".", "__MACOSX")))
                parts = unicodedata.normalize("NFC", os.path.relpath(root, path)).split(os.sep)  # macOS keeps names as NFD
                into = archived if any(ARCHIVE_FOLDER.search(part) for part in parts) else found
                for name in sorted(names):
                    if name.lower().endswith(CAD_EXTENSIONS) and not name.startswith("._"):
                        into.append(os.path.join(root, name))
        elif os.path.isfile(path) and path.lower().endswith(CAD_EXTENSIONS):
            found.append(path)
        elif not os.path.exists(path):
            raise CommandError(f"없는 경로예요: {path}")
    found = found or archived
    best = {}
    for path in found:
        key = unicodedata.normalize("NFC", os.path.basename(path)).lower()
        folders = unicodedata.normalize("NFC", os.path.dirname(path)).lower().split(os.sep)
        # the day it was saved (copies made the same day are the same issue), then the working copy
        # over the xref-bound one, then the one nearest the top
        rank = (int(os.path.getmtime(path) // 86400), not any("bind" in f for f in folders), -path.count(os.sep))
        if key not in best or rank > best[key][0]:
            best[key] = (rank, path)
    kept = {path for _rank, path in best.values()}
    return [path for path in found if path in kept]


def parse_settings(pairs):
    """{key: value} from "key=value" texts, checked like the page's edit boxes (clean_overrides)."""
    from core.quantity_assumed import EDITABLE, clean_overrides
    raw = {}
    for pair in pairs or []:
        key, _sep, value = pair.partition("=")
        key, value = key.strip(), value.strip()
        spec = EDITABLE.get(key)
        if not spec:
            raise CommandError(f"바꿀 수 없는 값이에요: {key} (가능: {', '.join(EDITABLE)})")
        if spec["kind"] == "toggle":
            raw[key] = value.lower() in ("1", "true", "yes", "on", "예", "넣기")
        elif spec["kind"] == "number":
            raw[key] = value
        else:
            raw[key] = value
    clean = clean_overrides(raw)
    rejected = sorted(set(raw) - set(clean))
    if rejected:
        raise CommandError("값의 형식이나 범위가 맞지 않아요: " + ", ".join(f"{k}={raw[k]}" for k in rejected))
    return clean


def parse_foundations(pairs):
    out = {}
    for pair in pairs or []:
        name, _sep, value = pair.partition("=")
        try:
            number = float(value)
        except ValueError:
            raise CommandError(f"기초 두께는 '동=m' 형식이에요: {pair}")
        if not 0.1 <= number <= 5.0:
            raise CommandError(f"기초 두께는 0.1~5.0m 사이로 넣어 주세요: {pair}")
        out[name.strip()] = number
    return out


def read_feedback(path):
    """A review page's feedback file, checked (quantity_review.clean_feedback)."""
    from core.quantity_review import clean_feedback
    try:
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError) as exc:
        raise CommandError(f"피드백 파일을 읽지 못했어요: {path} ({exc})")
    return clean_feedback(raw)


def load_cache(path):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            kept = json.load(handle)
    except (OSError, ValueError):
        return None
    return kept if isinstance(kept, dict) and kept.get("floor_views") else None


def save_cache(path, read):
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        json.dump({k: read.get(k) for k in ("floor_views", "links", "openings", "finishes", "reading")}, handle, ensure_ascii=False, default=str)


def read_drawings(files, workdir, log=None):
    """{"floor_views", "links", "openings"} of a project's CAD files: the page's floor job."""
    from core import quantity_views as qv
    say = log or (lambda text: None)
    uploads = []
    for path in files:
        with open(path, "rb") as handle:
            uploads.append(SimpleUploadedFile(os.path.basename(path), handle.read()))
    inputs = qv._floor_view_inputs(uploads)
    uploads = None
    if not inputs:
        raise CommandError("평면도·일람표로 쓸 DWG/DXF를 찾지 못했어요.")
    with override_settings(QUANTITY_STATE_DB=os.path.join(workdir, "state.sqlite3")):
        job_id = f"cli-{int(time.time() * 1000)}"
        qv._quantity_state().begin_job(job_id, 0, "api_quantity_floor_views", "cli")
        say(f"도면 {len(inputs)}개를 읽는 중이에요 (평면도 {_plan_count([n for n, _d in inputs])}개)")
        qv._run_floor_views_job(job_id, inputs)
        result = qv._result_get(job_id) or {}
        if not result.get("ok"):
            raise CommandError("평면도를 읽지 못했어요: " + str(result.get("error") or "알 수 없는 오류"))
        return {"floor_views": result["results"]["floor_views"], "links": qv._floor_links(job_id),
                "openings": qv._floor_openings(job_id), "finishes": qv._floor_finishes(job_id),
                "reading": qv._quantity_state().get("floor_reading", job_id) or {}}


def compute(read, overrides=None, foundations=None, feedback=None):
    """The floor takeoff, the rebar and the architectural takeoff of read drawings, with the fixes
    of a review page (storey heights, assumed values, foundations, members) applied."""
    from core import quantity_arch_takeoff, quantity_floor_rebar, quantity_floor_takeoff
    from core.quantity_review import apply_storey_heights
    feedback = feedback or {}
    floor_views, links, openings = read["floor_views"], read["links"], read["openings"]
    model = floor_views.get("model") or {}
    if not model.get("buildings"):
        raise CommandError("구조 평면도에서 층을 찾지 못했어요. 구조 CAD(평면도)가 들어 있는지 확인해 주세요.")
    model = apply_storey_heights(model, feedback.get("storey_heights"))
    overrides = dict(feedback.get("overrides") or {}, **(overrides or {}))       # the command line wins
    foundations = dict(feedback.get("foundations") or {}, **(foundations or {}))
    edits = feedback.get("edits") or []
    heights = quantity_arch_takeoff.opening_heights(floor_views.get("views") or [], floor_views.get("model") or {}, openings) if openings else {}
    floor = quantity_floor_takeoff.build_takeoff(model, links, edits=edits, foundations=foundations, learned={},
                                                 overrides=overrides, opening_heights=heights)
    rebar = quantity_floor_rebar.build_rebar(model, links, floor, general_spec=None, edits=edits, extras=None,
                                             overrides=overrides, learned={})
    answers = feedback.get("answers") or {}
    arch = quantity_arch_takeoff.build(floor_views.get("views") or [], model, overrides=overrides, learned={},
                                       schedule=openings, finish_schedule=read.get("finishes"), answers=answers, links=links)
    from core.quantity_review_questions import collect
    assumed = [a for part in (floor, rebar, arch) for a in (part or {}).get("assumed") or []]
    questions = collect(arch, floor_views.get("views") or [], answers, assumed, overrides)
    from core import quantity_feedback
    checklist = quantity_feedback.collect(read.get("reading"), floor_views, links, floor, rebar, arch,
                                          quantity_feedback.clean_checked(feedback.get("checked")))
    return {"floor_views": floor_views, "model": model, "links": links, "openings": openings, "finishes": read.get("finishes"), "takeoff": floor,
            "rebar": rebar, "arch": arch, "questions": questions, "checklist": checklist,
            "feedback": {"storey_heights": feedback.get("storey_heights") or {}, "overrides": overrides,
                         "foundations": foundations, "edits": edits, "answers": answers}}


def takeoff(files, overrides=None, foundations=None, workdir=None, log=None, feedback=None):
    """{"floor_views", "model", "links", "openings", "takeoff", "rebar", "arch", "feedback"} of a project's CAD files."""
    return compute(read_drawings(files, workdir, log), overrides, foundations, feedback)


def review_html(result, title):
    from core import quantity_review
    data = quantity_review.review_data(result["model"], result["takeoff"], result["rebar"], result["arch"],
                                       result["floor_views"].get("views") or [], title=title, feedback=result.get("feedback"))
    data["checklist"] = result.get("checklist") or []
    return quantity_review.render_html(data)


def _plan_count(names):
    from core import quantity_floor_views as fv
    named, asked = fv.plan_files(names)
    return len(named) + len(asked)


def excel_bytes(result):
    """The Excel the page downloads for the free CAD path."""
    from core import quantity_views as qv
    body = json.dumps({"results": {"floor_takeoff": result["takeoff"], "floor_rebar": result["rebar"],
                                   "floor_arch": result["arch"], "floor_questions": result.get("questions") or [],
                                   "floor_feedback": result.get("checklist") or []}},
                      ensure_ascii=False, default=str)
    # the storeys of the 3D (elevation, height, plan) go to the '3D 층 구성' sheet
    request = RequestFactory().post("/api/quantity/download-excel/", data=body, content_type="application/json")
    response = qv._build_excel_response(request)
    if response.status_code != 200:
        raise CommandError("엑셀을 만들지 못했어요: " + response.content.decode("utf-8", errors="replace")[:300])
    return response.content


def summary_lines(result):
    lines = []
    rebar = {b["name"]: b for b in result["rebar"].get("buildings") or []}
    arch = {b["name"]: b for b in (result.get("arch") or {}).get("buildings") or []}
    for building in result["takeoff"].get("buildings") or []:
        totals = building.get("totals") or {}
        rough = building.get("approximate_totals") or {}
        concrete = (totals.get("concrete") or {}).get("total", 0)
        formwork = (totals.get("formwork") or {}).get("total", 0)
        kg = ((rebar.get(building["name"]) or {}).get("totals") or {}).get("total", 0)
        line = f"{building['name']}: 콘크리트 {concrete:,.0f}㎥ · 거푸집 {formwork:,.0f}㎡ · 철근 {kg / 1000:,.1f}t"
        rough_concrete = (rough.get("concrete") or {}).get("total", 0)
        if rough_concrete:
            line += f" (근사로 합계에서 뺀 콘크리트 {rough_concrete:,.0f}㎥)"
        walls = (arch.get(building["name"]) or {}).get("totals") or {}
        if walls:
            line += (f" · 조적 {walls.get('masonry', 0):,.0f}㎡ · ALC {walls.get('alc', 0):,.0f}㎡ · 건식벽 {walls.get('dry', 0):,.0f}㎡"
                     f" · 창 {walls.get('windows', 0)} · 문 {walls.get('doors', 0)}")
        lines.append(line)
    questions = result.get("questions") or []
    if questions:
        kinds = {"layer": "벽처럼 그려진 레이어", "room": "실", "opening": "창호 크기", "value": "일람표 값"}
        open_ones = [q for q in questions if not q.get("answer")]
        lines.append(f"도면에서 못 읽어 검토가 필요한 것 {len(open_ones)}가지 (답한 것 {len(questions) - len(open_ones)}): "
                     + ", ".join(f"{label} {sum(1 for q in open_ones if q['kind'] == kind)}" for kind, label in kinds.items()
                                 if any(q["kind"] == kind for q in open_ones))
                     + " — --review 검토.html 의 '도면 검토 요청'에서 평면에 표시된 곳을 보고 답해 주세요")
    assumed = [a for part in ("takeoff", "rebar", "arch") for a in (result.get(part) or {}).get("assumed") or []]
    if assumed:
        lines.append(f"도면에 없어 정한 값 {len(assumed)}가지 (엑셀 '임의로 정한 것' 시트):")
        for item in assumed:
            lines.append(f"  - {item['label']}: {item['value']}")
    return lines


class Command(BaseCommand):
    help = "도면 폴더(DWG/DXF/ZIP)만으로 무료 CAD 수량산출을 하고 화면과 같은 엑셀을 만들어요. AI는 쓰지 않아요."

    def add_arguments(self, parser):
        parser.add_argument("paths", nargs="+", help="구조·건축 CAD 폴더나 파일 (DWG, DXF, ZIP)")
        parser.add_argument("--out", default="수량산출.xlsx", help="만들 엑셀 파일 (기본: 수량산출.xlsx)")
        parser.add_argument("--json", dest="json_out", help="수량 결과를 JSON으로도 저장")
        parser.add_argument("--set", dest="settings", action="append", metavar="KEY=VALUE",
                            help="임의로 정한 값을 바꿔요 (예: slab_bars=HD13@200, plain_wall_bars=D10@250)")
        parser.add_argument("--foundation", action="append", metavar="동=m", help="기초 두께 (예: 101동=1.5)")
        parser.add_argument("--keep", help="작업 폴더(변환한 도면, 작업 기록)를 지우지 않고 이 경로에 남겨요")
        parser.add_argument("--review", help="2D·3D 도면 검토 페이지(HTML)를 이 파일로 만들어요")
        parser.add_argument("--feedback", help="검토 페이지에서 받은 피드백 파일(JSON): 층고·정한 값·기초·부재 고친 것을 반영해요")
        parser.add_argument("--cache", help="읽은 도면을 이 파일(.json.gz)에 남기고, 있으면 도면을 다시 읽지 않고 써요")
        parser.add_argument("--title", help="검토 페이지 제목 (기본: 폴더 이름)")

    def handle(self, *args, **options):
        cache = options.get("cache")
        read = load_cache(cache) if cache and os.path.exists(cache) else None
        files = collect(options["paths"]) if read is None else []
        if read is None and not files:
            raise CommandError("DWG/DXF/ZIP 파일이 없어요.")
        overrides = parse_settings(options.get("settings"))
        foundations = parse_foundations(options.get("foundation"))
        feedback = read_feedback(options["feedback"]) if options.get("feedback") else None
        workdir = options.get("keep") or tempfile.mkdtemp(prefix="cbl_qty_cli_")
        os.makedirs(workdir, exist_ok=True)
        started = time.time()
        title = options.get("title") or os.path.basename(os.path.normpath(options["paths"][0])) or "수량산출"
        try:
            if read is None:
                read = read_drawings(files, workdir, log=lambda text: self.stdout.write(text))
                if cache:
                    save_cache(cache, read)
            else:
                self.stdout.write(f"읽어 둔 도면을 써요: {cache}")
            result = compute(read, overrides, foundations, feedback)
            if feedback:
                fb = result["feedback"]
                answers = fb.get("answers") or {}
                self.stdout.write(f"피드백 반영: 층고 {sum(len(v) for v in fb['storey_heights'].values())}개 층, "
                                  f"정한 값 {len(fb['overrides'])}개, 기초 {len(fb['foundations'])}개, 부재 {len(fb['edits'])}건, "
                                  f"검토 답 {len(answers.get('layers') or {}) + sum(len(v) for v in (answers.get('rooms') or {}).values()) + len(answers.get('openings') or {})}건")
            if options.get("review"):
                with open(options["review"], "w", encoding="utf-8") as handle:
                    handle.write(review_html(result, title))
            with open(options["out"], "wb") as handle:
                handle.write(excel_bytes(result))
            if options.get("json_out"):
                with open(options["json_out"], "w", encoding="utf-8") as handle:
                    views = result["floor_views"]
                    kept = {k: v for k, v in result.items() if k != "floor_views"}
                    # the 3D model (storeys, heights, plans and their measures) and the section levels; not the pictures
                    kept.update(levels=views.get("levels"), unreadable=views.get("unreadable"), warnings=views.get("warnings"))
                    json.dump(kept, handle, ensure_ascii=False, default=str)
        finally:
            if not options.get("keep"):
                shutil.rmtree(workdir, ignore_errors=True)
        for line in summary_lines(result):
            self.stdout.write(line)
        self.stdout.write(self.style.SUCCESS(f"{options['out']} 를 만들었어요 ({time.time() - started:.0f}초)."))
