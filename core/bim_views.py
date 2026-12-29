"""ABCHICKEND BIM PRO — 작업공간 페이지와 API.

* 페이지(/bim/)는 누구나 열 수 있고, 프로젝트·업로드·산출은 로그인한 본인 것만 다룬다.
* IFC 해석은 웹 프로세스 밖의 자식 프로세스(`manage.py bim_analyze`)에서 돈다. 동시에 BIM_MAX_CONCURRENT개
  (기본 1개 — 나머지는 '대기'). 큰 모델은 형상 계산에 1GB 가까운 메모리를 쓸 수 있어, 메모리가 모자라면
  웹(gunicorn) 대신 이 자식 프로세스가 먼저 정리되도록 OOM 우선 대상으로 둔다.
* 원본·결과 파일은 공개 media가 아닌 BIM_DATA_DIR에 둔다.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import shutil
import threading
import time
from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.db import close_old_connections
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import bim_engine as be
from .bim_models import BimAdjustment, BimModelVersion, BimProject

log = logging.getLogger(__name__)

MAX_UPLOAD_MB = int(getattr(settings, "BIM_MAX_UPLOAD_MB", 100))
MAX_CONCURRENT = int(getattr(settings, "BIM_MAX_CONCURRENT", 1))
GEOMETRY_THREADS = int(getattr(settings, "BIM_GEOMETRY_THREADS", 1))
MAX_VERSIONS_PER_USER = int(getattr(settings, "BIM_MAX_VERSIONS_PER_USER", 30))
STALE_MINUTES = 45

_slots = threading.Semaphore(MAX_CONCURRENT)
_running = set()
_running_lock = threading.Lock()


def data_root() -> str:
    return str(getattr(settings, "BIM_DATA_DIR", os.path.join(str(settings.BASE_DIR), "var", "bim")))


def version_dir(v: BimModelVersion) -> str:
    return os.path.join(data_root(), str(v.project_id), str(v.id))


def _err(msg, status=400, **extra):
    return JsonResponse({"ok": False, "error": msg, **extra}, status=status)


def _need_login(request):
    if not request.user.is_authenticated:
        return _err("로그인이 필요합니다.", status=401)
    return None


def _own_project(request, pid):
    return BimProject.objects.filter(pk=pid, owner=request.user).first()


def _own_version(request, vid):
    return BimModelVersion.objects.filter(pk=vid, project__owner=request.user).select_related("project").first()


def _version_json(v: BimModelVersion):
    _mark_stale(v)
    return {
        "id": v.id, "label": v.label, "name": v.original_name, "size": v.file_size, "status": v.status,
        "progress": v.progress, "message": v.message, "error": v.error, "schema": v.schema,
        "engine": v.engine_version, "elements": v.element_count,
        "created": timezone.localtime(v.created_at).strftime("%Y-%m-%d %H:%M"),
        "processed": timezone.localtime(v.processed_at).strftime("%Y-%m-%d %H:%M") if v.processed_at else None,
    }


def _mark_stale(v: BimModelVersion):
    """서버 재시작 등으로 끊긴 처리 — 계속 '처리 중'으로 두지 않는다."""
    if v.status in (v.STATUS_PROCESSING, v.STATUS_QUEUED):
        with _running_lock:
            alive = v.id in _running
        if not alive and v.updated_at < timezone.now() - timedelta(minutes=STALE_MINUTES):
            v.status = v.STATUS_ERROR
            v.error = "처리가 중단되었습니다(서버 재시작 등). 다시 처리를 눌러 주세요."
            v.save(update_fields=["status", "error", "updated_at"])


# ─────────────────────────────────────────────
# 백그라운드 해석
# ─────────────────────────────────────────────
def run_analysis(version_id: int):
    """모델 하나를 해석해 결과 파일을 쓰고 상태를 기록한다.

    운영에서는 `manage.py bim_analyze <id>` 자식 프로세스 안에서 돈다(_process 참고).
    """
    try:
        v = BimModelVersion.objects.get(pk=version_id)
    except BimModelVersion.DoesNotExist:
        return
    try:
        last = {"t": 0.0}

        def progress(pct, msg):
            now = time.time()
            if now - last["t"] < 0.8 and pct < 100:
                return
            last["t"] = now
            BimModelVersion.objects.filter(pk=version_id).update(
                progress=min(99, pct), message=msg[:250], updated_at=timezone.now())

        out = version_dir(v)
        src = os.path.join(out, "model.ifc")
        result, props, geo, rgeo = be.analyze_ifc(src, progress=progress, threads=GEOMETRY_THREADS)
        be.write_outputs(out, result, props, geo, rgeo)
        v.refresh_from_db()
        v.status = v.STATUS_READY
        v.progress = 100
        v.message = f"완료 ({result['meta']['seconds']}초)"
        v.schema = result["meta"]["schema"] or ""
        v.engine_version = result["engine"]
        v.element_count = result["meta"]["counts"]["elements"]
        v.processed_at = timezone.now()
        v.save()
    except ImportError as exc:
        BimModelVersion.objects.filter(pk=version_id).update(
            status=BimModelVersion.STATUS_ERROR, message="해석 실패", updated_at=timezone.now(),
            error=f"서버에 IFC 해석 모듈(ifcopenshell)이 설치되어 있지 않습니다: {exc}")
    except be.BimEngineError as exc:
        BimModelVersion.objects.filter(pk=version_id).update(
            status=BimModelVersion.STATUS_ERROR, error=str(exc)[:2000], message="해석 실패", updated_at=timezone.now())
    except MemoryError:
        BimModelVersion.objects.filter(pk=version_id).update(
            status=BimModelVersion.STATUS_ERROR, message="해석 실패", updated_at=timezone.now(),
            error=MEMORY_MESSAGE)
    except Exception as exc:  # noqa: BLE001 — 사용자에게 실패를 그대로 알린다
        log.exception("BIM PRO 해석 실패 version=%s", version_id)
        BimModelVersion.objects.filter(pk=version_id).update(
            status=BimModelVersion.STATUS_ERROR, error=f"해석 중 오류: {type(exc).__name__}: {str(exc)[:1500]}",
            message="해석 실패", updated_at=timezone.now())


ANALYSIS_TIMEOUT_SECONDS = int(getattr(settings, "BIM_ANALYSIS_TIMEOUT_SECONDS", 1800))
# 해석 하나가 쓸 수 있는 메모리(실제+스왑). 넘으면 사이트가 느려지기 전에 해석만 멈춘다. 0이면 끔.
MAX_MEMORY_MB = int(getattr(settings, "BIM_MAX_MEMORY_MB", 1000))
MEMORY_MESSAGE = ("모델이 커서 서버 메모리가 부족해 해석을 멈췄습니다. 가구·설비를 빼고 내보내거나, "
                  "층·동별로 나눈 IFC로 올려 주세요.")


def _process_memory_mb(pid: int):
    """프로세스가 쓰는 메모리(실제+스왑, MB). 리눅스가 아니거나 이미 끝났으면 None."""
    try:
        with open(f"/proc/{pid}/status", encoding="ascii", errors="ignore") as f:
            kb = [int(line.split()[1]) for line in f if line.startswith(("VmRSS:", "VmSwap:"))]
    except (OSError, ValueError, IndexError):
        return None
    return sum(kb) / 1024 if kb else None


def _watch(cmd, env=None):
    """자식 프로세스를 끝까지 지켜본다 → (종료 코드 | "timeout" | "memory", stderr 끝부분)."""
    import subprocess
    import tempfile

    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, cwd=str(settings.BASE_DIR), env=env,
                                stdout=subprocess.DEVNULL, stderr=err)
        deadline = time.monotonic() + ANALYSIS_TIMEOUT_SECONDS
        code = None
        while code is None:
            try:
                code = proc.wait(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                pass
            used = _process_memory_mb(proc.pid) if MAX_MEMORY_MB else None
            if used is not None and used > MAX_MEMORY_MB:
                code = "memory"
            elif time.monotonic() > deadline:
                code = "timeout"
        if code in ("memory", "timeout"):
            proc.kill()
            proc.wait()
        err.seek(0, os.SEEK_END)
        err.seek(max(0, err.tell() - 1500))
        return code, err.read().decode("utf-8", "replace")


def _run_child(version_id: int):
    """웹 프로세스 밖(자식 프로세스)에서 해석한다.

    형상 계산은 큰 모델에서 1GB 가까이 쓸 수 있다. 웹 프로세스 안에서 돌면 메모리가 모자랄 때
    사이트 전체(gunicorn)가 죽을 수 있으니, 자식 프로세스가 스스로 OOM 우선 대상(oom_score_adj=1000)이
    되고 우선순위도 낮춘다. 자식이 죽어도 웹은 그대로이고 모델은 '오류'로 표시된다.
    """
    import sys

    manage = os.path.join(str(settings.BASE_DIR), "manage.py")
    cmd = [sys.executable, manage, "bim_analyze", str(version_id)]
    code, tail = _watch(cmd)
    if isinstance(code, int) and code < 0 and code != -9:
        # 가벼운 형상 엔진이 손상된 형상에서 죽는 경우를 대비해, 정밀 엔진만으로 한 번 더 한다.
        log.warning("BIM PRO 자식 프로세스 비정상 종료 version=%s code=%s — 정밀 엔진으로 재시도", version_id, code)
        code, tail = _watch(cmd, env={**os.environ, "BIM_FACETED_FAST": "0"})
    v = BimModelVersion.objects.filter(pk=version_id).first()
    if v is None or v.status in (v.STATUS_READY, v.STATUS_ERROR):
        return
    if code == "timeout":
        msg = f"해석이 {ANALYSIS_TIMEOUT_SECONDS // 60}분 안에 끝나지 않아 멈췄습니다. 모델을 나눠 올려 주세요."
    elif code in ("memory", -9, 137):
        msg = MEMORY_MESSAGE
    else:
        log.error("BIM PRO 자식 프로세스 실패 version=%s code=%s %s", version_id, code, tail)
        msg = f"해석 프로세스가 비정상 종료되었습니다(코드 {code})."
    BimModelVersion.objects.filter(pk=version_id).update(
        status=BimModelVersion.STATUS_ERROR, message="해석 실패", error=msg, updated_at=timezone.now())


def _process(version_id: int):
    close_old_connections()
    if not BimModelVersion.objects.filter(pk=version_id).exists():
        return
    with _running_lock:
        _running.add(version_id)
    try:
        BimModelVersion.objects.filter(pk=version_id).update(
            status=BimModelVersion.STATUS_QUEUED, progress=0, message="처리 순서를 기다리는 중", error="",
            updated_at=timezone.now())
        with _slots:
            BimModelVersion.objects.filter(pk=version_id).update(
                status=BimModelVersion.STATUS_PROCESSING, updated_at=timezone.now())
            if getattr(settings, "BIM_PROCESS_INLINE", False):
                run_analysis(version_id)
            else:
                _run_child(version_id)
    except Exception as exc:  # noqa: BLE001
        log.exception("BIM PRO 처리 시작 실패 version=%s", version_id)
        BimModelVersion.objects.filter(pk=version_id).update(
            status=BimModelVersion.STATUS_ERROR, error=f"해석을 시작하지 못했습니다: {exc}", message="해석 실패",
            updated_at=timezone.now())
    finally:
        with _running_lock:
            _running.discard(version_id)
        close_old_connections()


def start_processing(version_id: int, background: bool = True):
    if background and not getattr(settings, "BIM_PROCESS_INLINE", False):
        threading.Thread(target=_process, args=(version_id,), daemon=True, name=f"bim-{version_id}").start()
    else:
        _process(version_id)


# ─────────────────────────────────────────────
# 페이지
# ─────────────────────────────────────────────
def bim_pro(request):
    from django.urls import reverse
    from urllib.parse import urlencode

    here = reverse("bim_pro")
    return render(request, "core/bim_pro.html", {
        "is_authenticated": request.user.is_authenticated,
        "max_upload_mb": MAX_UPLOAD_MB,
        "login_url": reverse("login") + "?" + urlencode({"next": here}),
        "google_login_url": reverse("google_login") + "?" + urlencode({"next": here}),
    })


# ─────────────────────────────────────────────
# 프로젝트
# ─────────────────────────────────────────────
def api_projects(request):
    if (r := _need_login(request)):
        return r
    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()[:120] or "새 프로젝트"
        p = BimProject.objects.create(owner=request.user, name=name)
        return JsonResponse({"ok": True, "project": {"id": p.id, "name": p.name, "versions": []}})
    out = []
    for p in BimProject.objects.filter(owner=request.user).prefetch_related("versions"):
        out.append({"id": p.id, "name": p.name, "versions": [_version_json(v) for v in p.versions.all()]})
    return JsonResponse({"ok": True, "projects": out, "max_upload_mb": MAX_UPLOAD_MB})


@require_POST
def api_project_action(request, pid):
    if (r := _need_login(request)):
        return r
    p = _own_project(request, pid)
    if p is None:
        return _err("프로젝트를 찾을 수 없습니다.", 404)
    action = request.POST.get("action")
    if action == "rename":
        p.name = (request.POST.get("name") or "").strip()[:120] or p.name
        p.save(update_fields=["name", "updated_at"])
        return JsonResponse({"ok": True})
    if action == "delete":
        if request.POST.get("confirm") != p.name:
            return _err("삭제하려면 프로젝트 이름을 정확히 입력해야 합니다.")
        shutil.rmtree(os.path.join(data_root(), str(p.id)), ignore_errors=True)
        p.delete()
        return JsonResponse({"ok": True})
    return _err("알 수 없는 작업입니다.")


@require_POST
def api_upload(request, pid):
    if (r := _need_login(request)):
        return r
    p = _own_project(request, pid)
    if p is None:
        return _err("프로젝트를 찾을 수 없습니다.", 404)
    f = request.FILES.get("file")
    if f is None:
        return _err("IFC 파일을 선택해 주세요.")
    name = os.path.basename(f.name or "model.ifc")
    if not name.lower().endswith(".ifc"):
        return _err("IFC(.ifc) 파일만 올릴 수 있습니다. (.ifczip·.rvt·.dwg는 지원하지 않습니다)")
    if f.size > MAX_UPLOAD_MB * 1024 * 1024:
        return _err(f"파일이 너무 큽니다. 최대 {MAX_UPLOAD_MB}MB까지 올릴 수 있습니다.")
    if BimModelVersion.objects.filter(project__owner=request.user).count() >= MAX_VERSIONS_PER_USER:
        return _err(f"모델은 계정당 {MAX_VERSIONS_PER_USER}개까지 보관할 수 있습니다. 쓰지 않는 모델을 지워 주세요.")
    busy = BimModelVersion.objects.filter(project__owner=request.user,
                                          status__in=[BimModelVersion.STATUS_QUEUED, BimModelVersion.STATUS_PROCESSING])
    for b in busy:
        _mark_stale(b)
    if busy.filter(status__in=[BimModelVersion.STATUS_QUEUED, BimModelVersion.STATUS_PROCESSING]).exists():
        return _err("이미 처리 중인 모델이 있습니다. 끝난 뒤 다시 올려 주세요.", 409)
    head = f.read(64)
    f.seek(0)
    if b"ISO-10303-21" not in head:
        return _err("IFC(STEP) 형식이 아닙니다. 파일 첫 줄이 ISO-10303-21 이어야 합니다.")
    v = BimModelVersion.objects.create(project=p, label=(request.POST.get("label") or "").strip()[:80],
                                       original_name=name[:255], file_size=f.size, uploaded_by=request.user)
    out = version_dir(v)
    os.makedirs(out, exist_ok=True)
    h = hashlib.sha256()
    with open(os.path.join(out, "model.ifc"), "wb") as dst:
        for chunk in f.chunks():
            h.update(chunk)
            dst.write(chunk)
    v.sha256 = h.hexdigest()
    v.save(update_fields=["sha256"])
    p.save(update_fields=["updated_at"])
    start_processing(v.id)
    return JsonResponse({"ok": True, "version": _version_json(v)})


@require_POST
def api_version_action(request, vid):
    if (r := _need_login(request)):
        return r
    v = _own_version(request, vid)
    if v is None:
        return _err("모델을 찾을 수 없습니다.", 404)
    action = request.POST.get("action")
    if action == "label":
        v.label = (request.POST.get("label") or "").strip()[:80]
        v.save(update_fields=["label", "updated_at"])
        return JsonResponse({"ok": True})
    if action == "delete":
        if v.status in (v.STATUS_PROCESSING, v.STATUS_QUEUED) and v.id in _running:
            return _err("처리 중인 모델은 지울 수 없습니다.", 409)
        shutil.rmtree(version_dir(v), ignore_errors=True)
        v.delete()
        return JsonResponse({"ok": True})
    if action == "reprocess":
        if v.id in _running:
            return _err("이미 처리 중입니다.", 409)
        if not os.path.exists(os.path.join(version_dir(v), "model.ifc")):
            return _err("원본 IFC가 없습니다. 다시 올려 주세요.")
        v.status, v.progress, v.message, v.error = v.STATUS_QUEUED, 0, "다시 처리 대기", ""
        v.save()
        start_processing(v.id)
        return JsonResponse({"ok": True})
    return _err("알 수 없는 작업입니다.")


@require_GET
def api_version_status(request, vid):
    if (r := _need_login(request)):
        return r
    v = _own_version(request, vid)
    if v is None:
        return _err("모델을 찾을 수 없습니다.", 404)
    return JsonResponse({"ok": True, "version": _version_json(v)})


def _ready(request, vid):
    v = _own_version(request, vid)
    if v is None:
        return None, _err("모델을 찾을 수 없습니다.", 404)
    if v.status != v.STATUS_READY:
        return None, _err("아직 처리가 끝나지 않았습니다.", 409)
    return v, None


def _gzip_file_response(path, content_type):
    if not os.path.exists(path):
        return _err("결과 파일이 없습니다. 다시 처리해 주세요.", 404)
    resp = FileResponse(open(path, "rb"), content_type=content_type)
    resp["Content-Encoding"] = "gzip"
    resp["Cache-Control"] = "private, max-age=3600"
    return resp


@require_GET
def api_result(request, vid):
    if (r := _need_login(request)):
        return r
    v, err = _ready(request, vid)
    if err:
        return err
    return _gzip_file_response(os.path.join(version_dir(v), "result.json.gz"), "application/json; charset=utf-8")


@require_GET
def api_geometry(request, vid, kind):
    if (r := _need_login(request)):
        return r
    v, err = _ready(request, vid)
    if err:
        return err
    name = {"main": "geometry.bin.gz", "rebar": "rebar.bin.gz"}.get(kind)
    if name is None:
        return _err("알 수 없는 형상입니다.", 404)
    return _gzip_file_response(os.path.join(version_dir(v), name), "application/octet-stream")


@require_GET
def api_props(request, vid, key):
    if (r := _need_login(request)):
        return r
    v, err = _ready(request, vid)
    if err:
        return err
    props = _props_cached(version_dir(v))
    data = props.get(key)
    if data is None:
        return _err("객체를 찾을 수 없습니다.", 404)
    return JsonResponse({"ok": True, "props": data})


_props_cache = {}
_props_lock = threading.Lock()


def _props_cached(out_dir):
    path = os.path.join(out_dir, "props.json.gz")
    mtime = os.path.getmtime(path) if os.path.exists(path) else 0
    with _props_lock:
        hit = _props_cache.get(out_dir)
        if hit and hit[0] == mtime:
            return hit[1]
    data = be.read_props(out_dir) if mtime else {}
    with _props_lock:
        if len(_props_cache) > 4:
            _props_cache.clear()
        _props_cache[out_dir] = (mtime, data)
    return data


def _result_cached(v):
    out = version_dir(v)
    path = os.path.join(out, "result.json.gz")
    mtime = os.path.getmtime(path)
    key = ("r", out)
    with _props_lock:
        hit = _props_cache.get(key)
        if hit and hit[0] == mtime:
            return hit[1]
    data = be.read_result(out)
    with _props_lock:
        if len(_props_cache) > 8:
            _props_cache.clear()
        _props_cache[key] = (mtime, data)
    return data


def _adjustments(v, include_inactive=False):
    qs = v.adjustments.all() if include_inactive else v.adjustments.filter(active=True)
    out = []
    for a in qs.select_related("created_by"):
        out.append({"id": a.id, "element_key": a.element_key, "field": a.field, "value": a.value,
                    "original_value": a.original_value, "reason": a.reason, "active": a.active,
                    "created_at": timezone.localtime(a.created_at).strftime("%Y-%m-%d %H:%M"),
                    "created_by": a.created_by.get_username() if a.created_by else ""})
    return out


def _adj_for_engine(adjs):
    return [{"key": a["element_key"], "field": a["field"], "value": a["value"], "reason": a["reason"]}
            for a in adjs if a["active"]]


@require_GET
def api_takeoff(request, vid):
    if (r := _need_login(request)):
        return r
    v, err = _ready(request, vid)
    if err:
        return err
    result = _result_cached(v)
    adjs = _adjustments(v, include_inactive=True)
    summary = be.summarize(result, _adj_for_engine(adjs))
    budget = be.build_budget(summary, v.project.unit_prices or {}, v.project.budget_settings or {})
    return JsonResponse({"ok": True, "summary": summary, "adjustments": adjs, "budget": budget,
                         "unit_prices": v.project.unit_prices or {}, "budget_settings": v.project.budget_settings or {},
                         "budget_items": [{"key": k, "name": n, "spec": s, "unit": u} for k, n, s, u in be.BUDGET_ITEMS]})


@require_POST
def api_adjust(request, vid):
    if (r := _need_login(request)):
        return r
    v, err = _ready(request, vid)
    if err:
        return err
    action = request.POST.get("action", "add")
    if action == "cancel":
        a = BimAdjustment.objects.filter(pk=request.POST.get("id"), version=v, active=True).first()
        if a is None:
            return _err("조정을 찾을 수 없습니다.", 404)
        a.active = False
        a.save(update_fields=["active"])
        return JsonResponse({"ok": True})
    keys = [k for k in (request.POST.get("keys") or request.POST.get("key") or "").split(",") if k]
    field = request.POST.get("field")
    reason = (request.POST.get("reason") or "").strip()
    if field not in be.ADJUST_FIELDS:
        return _err("조정할 항목이 올바르지 않습니다.")
    if not reason:
        return _err("조정 사유를 적어 주세요. 산출서에 그대로 남습니다.")
    if not keys or len(keys) > 5000:
        return _err("조정할 부재를 선택해 주세요.")
    raw = request.POST.get("value")
    if field == "include":
        value = 1.0 if raw in ("1", "true", "on") else 0.0
    else:
        try:
            value = float(raw)
        except (TypeError, ValueError):
            return _err("숫자를 입력해 주세요.")
        if value < 0 or value > 1e7:
            return _err("값이 범위를 벗어났습니다.")
    result = _result_cached(v)
    by_k = {el["k"]: el for el in result["elements"]}
    created = 0
    for k in keys:
        el = by_k.get(k)
        if el is None:
            continue
        orig = {
            "include": 1.0 if (el["mat"]["class"] == "cip" and "conc" in el) else 0.0,
            "concrete_m3": (el.get("conc") or {}).get("m3"),
            "formwork_m2": (el.get("form") or {}).get("m2"),
            "rebar_kg": (el.get("rebar") or {}).get("kg"),
        }[field]
        BimAdjustment.objects.filter(version=v, element_key=k, field=field, active=True).update(active=False)
        BimAdjustment.objects.create(version=v, element_key=k, field=field, value=value, original_value=orig,
                                     reason=reason[:255], created_by=request.user)
        created += 1
    if not created:
        return _err("선택한 부재를 모델에서 찾지 못했습니다.")
    return JsonResponse({"ok": True, "created": created})


# ─────────────────────────────────────────────
# 단가·실행예산
# ─────────────────────────────────────────────
PRICE_FIELDS = ("material", "labor", "expense")


def _clean_price_row(row):
    out = {}
    for k in ("name", "spec", "unit", "source"):
        if row.get(k) not in (None, ""):
            out[k] = str(row[k])[:120]
    for k in PRICE_FIELDS:
        val = row.get(k)
        if val in (None, ""):
            continue
        try:
            f = float(str(val).replace(",", ""))
        except ValueError:
            raise ValueError(f"단가 '{val}'는 숫자가 아닙니다.")
        if f < 0 or f > 1e10:
            raise ValueError("단가가 범위를 벗어났습니다.")
        out[k] = f
    return out


def _valid_price_key(key):
    base = key.split("@", 1)[0]
    if base not in {k for k, *_ in be.BUDGET_ITEMS}:
        return False
    if "@" in key:
        suffix = key.split("@", 1)[1]
        return base == "concrete_material" and suffix.isdigit() and 10 <= int(suffix) <= 100
    return True


@require_POST
def api_prices(request, pid):
    if (r := _need_login(request)):
        return r
    p = _own_project(request, pid)
    if p is None:
        return _err("프로젝트를 찾을 수 없습니다.", 404)
    try:
        payload = json.loads(request.POST.get("data") or "{}")
    except json.JSONDecodeError:
        return _err("단가 데이터 형식이 올바르지 않습니다.")
    prices = {}
    try:
        for key, row in (payload.get("prices") or {}).items():
            if not _valid_price_key(key):
                return _err(f"알 수 없는 단가 항목: {key}")
            clean = _clean_price_row(row or {})
            if clean:
                prices[key] = clean
    except ValueError as exc:
        return _err(str(exc))
    loss = {}
    for k in ("concrete", "formwork", "rebar"):
        val = (payload.get("loss") or {}).get(k)
        if val in (None, ""):
            continue
        try:
            f = float(val)
        except (TypeError, ValueError):
            return _err("할증률은 숫자여야 합니다.")
        if not 0 <= f <= 50:
            return _err("할증률은 0~50% 범위여야 합니다.")
        loss[k] = f
    p.unit_prices = prices
    p.budget_settings = {"loss": loss}
    p.save(update_fields=["unit_prices", "budget_settings", "updated_at"])
    return JsonResponse({"ok": True})


_PRICE_HEADERS = {"코드": "key", "품명": "name", "규격": "spec", "단위": "unit", "재료비": "material",
                  "노무비": "labor", "경비": "expense", "출처": "source"}


def _read_price_table(f):
    name = (f.name or "").lower()
    rows = []
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook

        wb = load_workbook(f, read_only=True, data_only=True)
        ws = wb.active
        it = ws.iter_rows(values_only=True)
        header = [str(c or "").strip() for c in next(it, [])]
        for vals in it:
            rows.append({header[i]: vals[i] for i in range(min(len(header), len(vals)))})
    elif name.endswith(".csv"):
        raw = f.read()
        for enc in ("utf-8-sig", "cp949"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError("CSV 인코딩을 읽을 수 없습니다(UTF-8 또는 CP949).")
        rows = list(csv.DictReader(io.StringIO(text)))
    else:
        raise ValueError("단가표는 .xlsx 또는 .csv만 불러올 수 있습니다.")
    out = {}
    for row in rows:
        mapped = {_PRICE_HEADERS[k.strip()]: v for k, v in row.items() if k and k.strip() in _PRICE_HEADERS}
        key = str(mapped.pop("key", "") or "").strip()
        if not key:
            continue
        if not _valid_price_key(key):
            raise ValueError(f"알 수 없는 코드 '{key}' — 템플릿의 코드를 써 주세요.")
        clean = _clean_price_row(mapped)
        if clean:
            out[key] = clean
    if not out:
        raise ValueError("불러올 단가가 없습니다. 템플릿의 머리글(코드·품명·재료비·노무비·경비)을 확인해 주세요.")
    return out


@require_POST
def api_prices_import(request, pid):
    if (r := _need_login(request)):
        return r
    p = _own_project(request, pid)
    if p is None:
        return _err("프로젝트를 찾을 수 없습니다.", 404)
    f = request.FILES.get("file")
    if f is None:
        return _err("단가표 파일을 선택해 주세요.")
    if f.size > 5 * 1024 * 1024:
        return _err("단가표 파일은 5MB까지입니다.")
    try:
        prices = _read_price_table(f)
    except ValueError as exc:
        return _err(str(exc))
    except Exception as exc:  # noqa: BLE001
        return _err(f"단가표를 읽지 못했습니다: {exc}")
    merged = dict(p.unit_prices or {})
    merged.update(prices)
    p.unit_prices = merged
    p.save(update_fields=["unit_prices", "updated_at"])
    return JsonResponse({"ok": True, "imported": len(prices), "unit_prices": merged})


@require_GET
def api_prices_template(request):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "단가표"
    ws.append(["코드", "품명", "규격", "단위", "재료비", "노무비", "경비", "출처"])
    for key, name, spec, unit in be.BUDGET_ITEMS:
        ws.append([key, name, spec, unit, None, None, None, ""])
    ws.append(["concrete_material@24", "레미콘", "fck 24MPa (강도별 단가 예시 — 필요 없으면 지우세요)", "㎥", None, None, None, ""])
    for col, w in zip("ABCDEFGH", (24, 16, 40, 6, 12, 12, 12, 24)):
        ws.column_dimensions[col].width = w
    ws2 = wb.create_sheet("안내")
    ws2.append(["단가는 비워 둔 채로 제공됩니다. 회사 단가·견적 단가를 입력해 불러오세요."])
    ws2.append(["코드는 바꾸지 마세요. 레미콘을 강도별로 나누려면 concrete_material@강도(MPa) 코드로 줄을 추가합니다."])
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote("BIM_PRO_단가표_양식.xlsx")
    return resp


# ─────────────────────────────────────────────
# 비교·엑셀
# ─────────────────────────────────────────────
@require_GET
def api_compare(request, vid):
    if (r := _need_login(request)):
        return r
    v, err = _ready(request, vid)
    if err:
        return err
    base, err = _ready(request, request.GET.get("base"))
    if err:
        return err
    if base.id == v.id:
        return _err("서로 다른 두 모델을 골라 주세요.")
    cmp = be.compare_results(_result_cached(base), _result_cached(v),
                             _adj_for_engine(_adjustments(base)), _adj_for_engine(_adjustments(v)))
    return JsonResponse({"ok": True, "compare": cmp,
                         "base": {"id": base.id, "label": base.label or base.original_name},
                         "new": {"id": v.id, "label": v.label or v.original_name}})


@require_GET
def api_excel(request, vid):
    if (r := _need_login(request)):
        return r
    v, err = _ready(request, vid)
    if err:
        return err
    from .bim_export import build_workbook

    result = _result_cached(v)
    adjs = _adjustments(v, include_inactive=True)
    compare = base_label = None
    if request.GET.get("base"):
        base, err = _ready(request, request.GET.get("base"))
        if err:
            return err
        if base.id != v.id:
            compare = be.compare_results(_result_cached(base), result, _adj_for_engine(_adjustments(base)),
                                         _adj_for_engine(adjs))
            base_label = base.label or base.original_name
    data = build_workbook(v.project.name, {"label": v.label, "original_name": v.original_name}, result, adjs,
                          v.project.unit_prices, v.project.budget_settings, compare, base_label)
    stem = os.path.splitext(v.original_name)[0]
    fname = f"BIM_PRO_수량산출_{stem}_{timezone.localtime().strftime('%Y%m%d')}.xlsx"
    resp = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(fname)
    return resp
