"""
AI 구조산출 자동화 — views.py
구조도면 ZIP(DWG) + 구조/건축 PDF 합본을 받아 AI로 수량 추출

필요 패키지:
    pip install ezdxf pdf2image pillow openai openpyxl
    apt-get install poppler-utils  (pdf2image 의존, macOS는 brew install poppler)
"""

import base64
import hashlib
import io
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import zipfile
from functools import wraps

import ezdxf
from ezdxf.lldxf.encoding import decode_mif_to_unicode, has_mif_encoding
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from pdf2image import convert_from_bytes, pdfinfo_from_bytes
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from urllib.parse import urlencode
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .views import (admin_required, _CBLAcadSharpBusy, _cbl_decode_dxf_unicode_escapes_v1,
                    _cbl_free_dwg_to_dxf_text_v1, _cbl_free_dwg_unreadable_objects_v1)
from .quantity_ai import QUANTITY_AI_MODEL, get_ai_client, image_part
from .quantity_calc import compute_structural_quantities, compute_massing_model, REBAR_UNIT_WEIGHT
from .quantity_state import QuantityStateStore, RETENTION_SECONDS, worker_alive
from .table_semantic_model import parse_typed_scalars
from .quantity_sources import build_source_manifest, attach_member_sources, valid_member_bbox
from . import quantity_sheet_identity
from . import quantity_cad_estimate
from . import quantity_job_inputs
from . import quantity_levels
from . import quantity_member_links
from . import quantity_pdf_pages

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
#  접근 제한: 이 수량산출 도구는 요청 1건마다 AI API 비용이 실제로 발생한다.
#  로그인/권한 체크 없이 공개돼 있으면 누구든(봇 포함) 파일 없이/의미없는 파일로 반복
#  호출해서 크레딧을 소모시킬 수 있다 — 아직 결제 시스템을 붙이기 전(관리자 테스트 단계)
#  이므로, 실제로 비용이 드는 화면/엔드포인트는 전부 관리자(스태프/슈퍼유저)만 쓸 수
#  있게 막는다. 나중에 결제 시스템이 붙으면 이 제한을 결제 여부 체크로 바꾸면 된다.
# ─────────────────────────────────────────────
_QUANTITY_JOB_START_VIEWS = {
    "api_quantity_overview_check", "api_quantity_general_notes_check",
    "api_quantity_overview_revise", "api_quantity_basement_plan_check",
    "api_quantity_drawing_coordination_check", "api_run_quantity",
}
_QUANTITY_JOB_READ_VIEWS = {
    "api_quantity_progress", "api_quantity_cancel", "api_quantity_confirm_review",
    "api_quantity_resume",
}


def _job_inputs():
    """Kept uploads and finished AI steps of main analysis jobs, beside the job state."""
    return quantity_job_inputs.JobInputStore(_quantity_state().path.parent / "inputs")


def _quantity_state():
    path = getattr(settings, "QUANTITY_STATE_DB", None) or os.path.join(
        str(settings.BASE_DIR), "var", "quantity", "state.sqlite3")
    return QuantityStateStore(path)


def _quantity_request_fingerprint(request):
    values = {key: request.POST.getlist(key) for key in sorted(request.POST)
              if key != "csrfmiddlewaretoken"}
    files = []
    for key in sorted(request.FILES):
        for upload in request.FILES.getlist(key):
            position = upload.tell()
            digest = hashlib.sha256()
            try:
                for chunk in upload.chunks():
                    digest.update(chunk)
            finally:
                upload.seek(position)
            files.append((key, upload.name, digest.hexdigest()))
    return hashlib.sha256(json.dumps({"values": values, "files": files},
                                    ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _admin_only_json(view_func):
    """Admin APIs bind jobs to their owner and deduplicate identical kickoffs."""
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not admin_required(request.user):
            return JsonResponse({"error": "관리자만 사용할 수 있는 기능입니다."}, status=403)
        name = view_func.__name__
        tracked = name in _QUANTITY_JOB_START_VIEWS or name in _QUANTITY_JOB_READ_VIEWS
        job_id = (request.POST.get("job_id") or request.GET.get("job_id")) if tracked else None
        state = _quantity_state()
        starting = name in _QUANTITY_JOB_START_VIEWS and bool(job_id)
        if job_id and len(job_id) > 256:
            return JsonResponse({"error": "job_id가 너무 깁니다."}, status=400)
        if name in _QUANTITY_JOB_READ_VIEWS and job_id:
            record = state.get("job", job_id)
            if not record:
                return JsonResponse({"error": "저장된 작업을 찾을 수 없습니다.", "found": False}, status=404)
            if record.get("owner") != str(request.user.pk):
                return JsonResponse({"error": "다른 사용자의 분석 작업입니다."}, status=403)
        if starting:
            status = state.begin_job(job_id, request.user.pk, name, _quantity_request_fingerprint(request))
            if status == "forbidden":
                return JsonResponse({"error": "다른 사용자의 분석 작업입니다."}, status=403)
            if status == "conflict":
                return JsonResponse({"error": "이 작업 ID는 다른 입력에 사용됐습니다. 새 작업으로 시작해 주세요."}, status=409)
            if status == "duplicate":
                record = state.get("job", job_id)
                if record.get("kickoff") is not None:
                    return JsonResponse(record["kickoff"], status=record.get("kickoff_status", 200))
                return JsonResponse({"error": "작업을 등록 중입니다. 잠시 후 다시 확인해 주세요."}, status=409)
        try:
            response = view_func(request, *args, **kwargs)
        except BaseException:
            if starting:
                state.release_job(job_id)
            raise
        if starting:
            if response.status_code < 400:
                state.update("job", job_id, {"kickoff": json.loads(response.content),
                                             "kickoff_status": response.status_code})
            else:
                state.release_job(job_id)
        return response
    return _wrapped

# ─────────────────────────────────────────────
#  개발용 추출 결과 캐시: 팝업 UI/계산 로직을 다듬는 동안 같은 도면으로 반복 테스트하면
#  로직만 바뀌었을 뿐인데도 매번 AI(구조부재 추출)를 다시 호출해서 비용이 든다.
#  QTY_DEV_CACHE=1 환경변수가 켜져 있을 때만 동작하며, 기본값(꺼짐)에서는 실제 서비스
#  동작에 전혀 영향을 주지 않는다 — 같은 PDF+DWG 조합이면 이전에 저장해둔 추출 결과를
#  그대로 재사용하고(AI 호출 0회), 처음 보는 조합이면 평소처럼 호출한 뒤 결과를
#  로컬 임시 폴더에 저장해 다음 테스트부터 재사용한다. 실제 물량 계산(quantity_calc)과
#  검토 팝업(UI)은 캐시와 무관하게 매번 새로 돈다 — 아끼는 건 AI 호출뿐이다.
# ─────────────────────────────────────────────
_DEV_CACHE_ENABLED = os.environ.get("QTY_DEV_CACHE", "").strip().lower() in ("1", "true", "yes")
_DEV_CACHE_DIR = os.path.join(tempfile.gettempdir(), "cbl_qty_dev_cache")


def _dev_cache_key(pdf_bytes, dwg_data):
    h = hashlib.sha256()
    h.update(pdf_bytes or b"")
    try:
        h.update(json.dumps(_ai_cad_summary(dwg_data), ensure_ascii=False, sort_keys=True, default=str).encode("utf-8"))
    except Exception:
        pass
    return h.hexdigest()


def _dev_cache_load(cache_key):
    path = os.path.join(_DEV_CACHE_DIR, cache_key + ".json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data["notes"] = ["[개발 캐시] 이전에 같은 도면으로 추출한 결과를 그대로 재사용했습니다 — AI를 다시 호출하지 않았습니다."] + list(data.get("notes") or [])
        return data
    except Exception:
        return None


def _dev_cache_save(cache_key, result):
    try:
        os.makedirs(_DEV_CACHE_DIR, exist_ok=True)
        with open(os.path.join(_DEV_CACHE_DIR, cache_key + ".json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
    except Exception:
        pass


# ─────────────────────────────────────────────
#  진행률 표시: api_run_quantity가 한 번의 긴 HTTP 요청 안에서 여러 단계(입면/건축분석/
#  구조부재 배치추출)를 거치는 동안, 프론트엔드가 별도로 폴링해서 "지금 어디까지 됐는지"를
#  볼 수 있게 하는 아주 단순한 인메모리 진행상황 저장소.
#  - 로컬 단일 프로세스 개발 서버 기준으로 설계했다(멀티 워커/멀티 서버 배포에서는 각
#    워커가 자기 메모리만 보므로 폴링이 다른 워커로 튀면 못 볼 수 있음 — 지금 용도엔 충분).
#  - job_id는 프론트엔드가 요청 시작 전에 만들어서 업로드와 함께 보내고, 그 값으로 폴링한다.
#  - 오래된 항목이 계속 쌓이지 않도록, 조회/기록 시마다 일정 시간(_PROGRESS_TTL_SEC)이 지난
#    항목은 같이 청소한다.
# ─────────────────────────────────────────────
_PROGRESS_TTL_SEC = 60 * 30  # 30분 이상 조회 없는 job은 정리




def _progress_set(job_id, stage, current, total, label="", stage_index=1, total_stages=1):
    if job_id:
        _quantity_state().put("progress", job_id, {
            "stage": stage, "current": current, "total": max(total, 1), "label": label,
            "stage_index": stage_index, "total_stages": max(total_stages, 1),
            "_updated_at": time.time(),
        }, ttl=_PROGRESS_TTL_SEC)


def _progress_clear(job_id):
    if job_id:
        _quantity_state().pop("progress", job_id)


def _progress_get(job_id):
    return _quantity_state().get("progress", job_id)


# ─────────────────────────────────────────────
#  결과 저장소: api_run_quantity는 이제 AI 작업을 백그라운드 스레드로 던져놓고
#  즉시 응답한다(진행률 폴링 저장소와 같은 이유 — 응답을 안 보내고 몇 분~몇십 분씩
#  연결을 붙잡고 있으면, 그 사이 브라우저/OS/공유기 어딘가의 유휴 커넥션 타임아웃에
#  걸려 "네트워크 오류: Load failed"로 끊길 수 있다. 이때 서버는 클라이언트가
#  끊긴 걸 알 방법이 없어 AI 호출을 계속 실행하므로, 돈은 나가는데 사용자는
#  결과를 영영 못 받는 상황이 생긴다 — 실제로 재현된 문제다).
#  백그라운드 스레드가 끝나면 최종 결과(성공/실패 모두)를 여기에 job_id로 저장해두고,
#  프론트엔드는 기존에 쓰던 진행률 폴링(api_quantity_progress)을 그대로 계속 돌리다가
#  done=true가 오면 같이 담겨온 결과를 쓴다. 폴링 연결이 중간에 한두 번 끊겨도 다음
#  폴링에서 다시 시도하면 그만이라, 몇 초짜리 요청이 반복되는 구조가 몇십 분짜리
#  요청 하나보다 훨씬 안전하다.
# ─────────────────────────────────────────────
_RESULT_TTL_SEC = RETENTION_SECONDS  # 재접속 및 서버 재시작 후 7일간 재사용




def _result_set(job_id, payload):
    if job_id:
        _quantity_state().put("result", job_id, dict(payload, _created_at=time.time()), ttl=_RESULT_TTL_SEC)


def _result_get(job_id):
    return _quantity_state().get("result", job_id)


# ─────────────────────────────────────────────
#  취소 요청: 사용자가 분석 도중 "취소" 버튼을 누르면, 그 job_id를 이 집합에 넣어둔다.
#  api_run_quantity가 각 단계(건축분석/입면검토/구조부재 배치추출)를 시작하기 직전에
#  이 집합을 확인해서, 이미 취소 요청이 온 경우 그 단계부터는 건너뛰고 지금까지
#  모인 결과만 반환한다. 이미 AI에 보낸(진행 중인) 배치 1개는 어차피 끝까지
#  가야 하지만, 아직 시작 안 한 나머지 배치는 호출 자체를 안 해서 비용을 아낀다.
#  진행률 저장소와 동일하게 로컬 단일 프로세스 개발 서버 기준의 단순 구현이다.
# ─────────────────────────────────────────────


def _cancel_request(job_id):
    if job_id:
        _quantity_state().put("cancel", job_id, True)


def _is_cancelled(job_id):
    return bool(_quantity_state().get("cancel", job_id))


def _cancel_clear(job_id):
    if job_id:
        _quantity_state().pop("cancel", job_id)


# ─────────────────────────────────────────────
#  도면 확인(검토) 단계: 구조 부재 추출(AI)까지만 끝내고 실제 물량 계산은 바로
#  하지 않는다 — 대신 추출된 members를 job_id로 임시 저장해두고, 채팅창에 "도면 확인"
#  버튼을 띄운다. 사용자가 색칠된 도면 팝업을 보고 틀린 부재를 체크/수정한 뒤 "진행"을
#  누르면, 그 수정사항(corrections)과 함께 job_id로 이 저장소에서 members를 꺼내와
#  보정한 다음에야 실제 물량 계산(compute_structural_quantities)을 실행한다.
#  진행률/취소 저장소와 동일하게 로컬 단일 프로세스 기준의 단순 인메모리 구현이다.
#  리뷰는 사람이 직접 보고 판단하는 단계라 진행률 저장소(30분)보다 TTL을 넉넉하게 둔다.
# ─────────────────────────────────────────────
_EXTRACTION_TTL_SEC = RETENTION_SECONDS  # 미확정 부재를 7일간 보관




def _extraction_store_set(job_id, members, elevation_data):
    if job_id:
        _quantity_state().put("extraction", job_id, {
            "members": members, "elevation_data": elevation_data, "_created_at": time.time(),
        }, ttl=_EXTRACTION_TTL_SEC)


def _extraction_store_pop(job_id):
    return _quantity_state().pop("extraction", job_id)


def _extraction_store_get(job_id):
    return _quantity_state().get("extraction", job_id)


# ─────────────────────────────────────────────
#  확인 절차 상태머신 (review_id) — 지피티 독립 검토에서 지적된 실제 구멍을 막기 위해
#  추가했다: api_run_quantity가 confirmed_general_spec 없이도 바로 본 산출을 시작할 수
#  있었고, 있어도 브라우저가 보내는 JSON을 서버가 그대로 신뢰했다 — API를 직접 두드리면
#  개요/구조일반사항 확인을 생략하거나 임의의 구조일반사항을 주입할 수 있었다는 뜻이다.
#
#  이제는 프론트가 흐름을 시작할 때 review_id 하나를 만들어 모든 단계(개요확인→
#  개요확정→구조일반사항확인→구조일반사항확정→지하주차장평면도확인→확정→본추출→
#  부재검토→계산) 내내 재사용하고, 서버가 이 review_id로 "지금까지 실제로 어디까지
#  확정됐는지"를 기억한다. 각 단계 엔드포인트는 자기 앞 단계가 서버 기록상 확정돼
#  있는지 확인한 뒤에만 진행하고, 아니면 409를 돌려준다 — 클라이언트가 무슨 값을
#  같이 보내든 서버 기록이 이긴다(general_spec도 서버가 들고 있는 값을 쓰지, 요청에
#  실려온 값을 신뢰하지 않는다).
#
#  progress 폴링용 job_id(_PROGRESS_STORE/_RESULT_STORE 키)와는 별개의 개념이다 —
#  job_id는 호출마다 새로 만들어도 되는 일회성 폴링 토큰이고, review_id는 세션
#  전체에서 하나만 만들어 계속 재사용하는 "이 확인 절차가 지금 어디까지 왔는지"의
#  단일 진실 공급원이다.
# ─────────────────────────────────────────────
_REVIEW_TTL_SEC = RETENTION_SECONDS  # 확인 단계와 원본 해시를 7일간 보관

REVIEW_STAGE_ORDER = ["overview", "general_spec", "drawing_coordination", "basement_plan"]
MEMBER_REBAR_CHECK_KEYS = (
    "columns", "walls", "beams", "slabs", "foundations", "parking",
)


def _empty_member_rebar_check_state():
    """4단계 부재별 판독의 독립 캐시 슬롯. 실제 판독 endpoint는 후속 작업에서 연결한다."""
    return {
        key: {"status": "locked", "result": None, "error": None, "updated_at": None}
        for key in MEMBER_REBAR_CHECK_KEYS
    }


def _sha256_bytes(value):
    return hashlib.sha256(value or b"").hexdigest() if value is not None else None


def _review_file_hashes(structural_pdf_bytes=None, architectural_pdf_bytes=None,
                        structural_zip_bytes=None, architectural_zip_bytes=None):
    return {
        "structural_pdf": _sha256_bytes(structural_pdf_bytes),
        "architectural_pdf": _sha256_bytes(architectural_pdf_bytes),
        "structural_zip": _sha256_bytes(structural_zip_bytes),
        "architectural_zip": _sha256_bytes(architectural_zip_bytes),
    }


def _canonical_review_id(user_id, file_hashes):
    """로그인 사용자와 업로드 파일 내용에 종속된, 클라이언트가 위조할 수 없는 상태 키."""
    material = json.dumps(
        {"user_id": str(user_id), "files": file_hashes},
        sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return "qtyrev-" + hashlib.sha256(material).hexdigest()


def _matching_uploaded_files(record, current_hashes):
    expected = (record or {}).get("_file_hashes") or {}
    for key, current in current_hashes.items():
        if current is not None and expected.get(key) != current:
            return False
    return True




def _review_ensure(review_id, user_id=None, file_hashes=None):
    now = time.time()
    return _quantity_state().get_or_create("review", review_id, {
        "overview": None, "overview_confirmed": False, "overview_page_detection": None,
        "general_spec": None, "general_spec_confirmed": False,
        "drawing_coordination": None, "drawing_coordination_confirmed": False,
        "basement_plan": None, "basement_plan_confirmed": False,
        "member_rebar_checks": _empty_member_rebar_check_state(), "extraction_started": False,
        "_user_id": str(user_id) if user_id is not None else None,
        "_file_hashes": dict(file_hashes or {}), "_created_at": now, "_updated_at": now,
    }, ttl=_REVIEW_TTL_SEC)


def _review_get(review_id):
    return _quantity_state().get("review", review_id)


def _review_update(review_id, **fields):
    return _quantity_state().update("review", review_id, dict(fields, _updated_at=time.time()), ttl=_REVIEW_TTL_SEC)


def _review_require_stage(review_id, required_confirmed_field, stage_label):
    """review_id가 required_confirmed_field(예: "general_spec_confirmed")까지 확정된
    상태인지 확인한다. 통과하면 (record, None)을, 실패하면 (None, JsonResponse) 를
    반환한다 — 호출부는 두 번째 값이 있으면 그대로 return하면 된다."""
    rec = _review_get(review_id)
    if rec is None:
        return None, JsonResponse({
            "error": "확인 절차 세션을 찾을 수 없습니다 — 시간이 너무 지났거나 잘못된 review_id입니다. "
                     "개요 확인부터 다시 진행해 주세요.",
        }, status=404)
    if not rec.get(required_confirmed_field):
        return None, JsonResponse({
            "error": f"{stage_label} 확정이 되지 않았습니다 — 이전 단계를 먼저 확인/확정해 주세요.",
        }, status=409)
    return rec, None


def _review_reset_confirmations_from(review_id, stage):
    """stage 및 그 이후 단계(REVIEW_STAGE_ORDER 기준)의 *_confirmed 플래그를 전부 False로
    되돌린다. 지피티 독립 검토에서 지적된 문제: 개요/구조일반사항을 다시 확인하거나
    "아니요, 수정할게요"로 재검토한 뒤에도 이미 확정(confirmed=True)돼 있던 플래그가
    그대로 남아있었다 — 새로 받아온 데이터가 이전에 사람이 눈으로 보고 확정한 데이터와
    다를 수 있는데도, 서버 기록상으로는 여전히 "확정됨"으로 남아 있었다는 뜻이다.
    이제 overview-check/overview-revise/basement-plan-check가 데이터를 새로 쓸 때마다
    그 단계부터 이후 모든 단계의 확정을 무효화해서, 사용자가 매번 새 데이터를 다시
    "예, 맞습니다"로 확인해야만 본 추출까지 갈 수 있게 한다."""
    try:
        idx = REVIEW_STAGE_ORDER.index(stage)
    except ValueError:
        return
    reset_fields = {f"{s}_confirmed": False for s in REVIEW_STAGE_ORDER[idx:]}
    _review_update(review_id, **reset_fields)


# 체크리스트에 보여주고, 사용자가 고칠 수 있게 허용할 카테고리별 핵심 필드.
# 처음엔 치수/개수/철근규격만 추렸었는데, 정작 철근량 계산에 제일 크게 영향을 주는
# rebar_spacing_m(간격)·main_rebar_count(개수) 등이 빠져있으면 검토 화면에서 고쳐봤자
# 계산에 반영이 안 되는 항목이 생겨서 — 각 카테고리 스키마의 실제 계산용 필드를 전부 포함시킨다.
# (mark/zone/section/bbox/openings처럼 목록형이거나 식별용인 필드만 편집 대상에서 제외)
_MEMBER_SUMMARY_FIELDS = {
    "foundations": [
        "length_m", "width_m", "thickness_m", "count",
        "rebar_size", "rebar_spacing_m",
        "dowel_bar_size", "dowel_bar_count", "dowel_has_hook",
    ],
    "columns": [
        "width_m", "depth_m", "height_m", "count",
        "main_rebar_size", "main_rebar_count",
        "tie_rebar_size", "tie_spacing_m", "has_hook",
    ],
    "beams": [
        "width_m", "depth_m", "length_m", "count",
        "main_rebar_size", "main_rebar_count",
        "stirrup_size", "stirrup_spacing_m", "has_hook", "is_top_bar",
    ],
    "slabs": [
        "area_m2", "thickness_m", "count",
        "rebar_size", "rebar_spacing_m", "has_hook", "is_top_bar", "is_deck_slab",
    ],
    "walls": [
        "length_m", "height_m", "thickness_m", "count",
        "rebar_size", "rebar_spacing_m", "has_hook", "end_condition", "is_single_face",
    ],
    "stairs": [
        "width_m", "length_m", "thickness_m", "count",
        "rebar_size", "rebar_spacing_m",
        "distribution_rebar_size", "distribution_rebar_spacing_m",
        "is_top_bar", "has_hook",
    ],
}

# 위 필드 중 참/거짓 값인 것들 — 검토 팝업에서 텍스트 입력 대신 체크박스로 보여주기 위한 목록.
_MEMBER_BOOLEAN_FIELDS = {
    "has_hook", "is_top_bar", "is_deck_slab", "dowel_has_hook", "is_single_face",
}

# extract_structural_members()가 남기는 notes 중, "이 결과는 온전하지 않다"는 신호로 볼 수 있는
# 문구들 — 이런 note가 하나라도 있으면 검토 팝업에서 "일부만 인식됨"을 눈에 띄게 알려야 한다.
# 그냥 notes 목록 맨 아래 묻혀 있으면 사용자가 놓치고 "확정" 취급해버릴 위험이 크다(실제로
# 지적받은 문제 — AI 응답이 잘리거나 배치가 실패해도 지금까지는 조용히 부분 결과로
# 진행할 수 있었다).
_INCOMPLETE_EXTRACTION_MARKERS = [
    "부재 목록 형식 오류",
    "도중에 잘려", "렌더링 중 오류가 발생했습니다", "취소를 요청하여", "JSON 파싱 오류",
    "AI 부재 추출 요청 중 오류", "PDF 페이지 수 확인 중 오류",
    "읽을 수 있는 페이지가 없습니다", "OPENAI_QUANTITY_API_KEY가 설정되지", "CAD 보조 판독 미완료",
]


def _extraction_incomplete_reasons(members):
    """members["notes"]를 훑어서 추출이 불완전했다고 볼 수 있는 사유만 골라 돌려준다.
    빈 리스트면 완전하다고 간주한다(마커에 해당하는 note가 하나도 없었다는 뜻)."""
    reasons = []
    for note in members.get("notes") or []:
        if not isinstance(note, str):
            continue
        if any(marker in note for marker in _INCOMPLETE_EXTRACTION_MARKERS):
            reasons.append(note)
    return reasons


def _build_review_checklist(members):
    """members 딕셔너리를 프론트엔드 검토 팝업의 왼쪽 체크리스트용 평평한 리스트로 변환한다.
    각 항목은 review_id(카테고리:인덱스)로 식별되며, 이 review_id는 나중에 corrections에서
    "이 항목을 지워라/이 필드를 이 값으로 바꿔라"를 지정할 때 그대로 사용된다."""
    checklist = []
    for cat_key, label in _CATEGORY_KEY_TO_LABEL.items():
        for i, it in enumerate(members.get(cat_key) or []):
            if not isinstance(it, dict):
                continue
            fields = {}
            for f in _MEMBER_SUMMARY_FIELDS.get(cat_key, []):
                if f in it:
                    fields[f] = it.get(f)
            bbox = it.get("bbox") if isinstance(it.get("bbox"), dict) else None
            rebar_layers = it.get("rebar_layers")
            checklist.append({
                "review_id": f"{cat_key}:{i}",
                "category": label,
                "mark": it.get("mark") or "",
                "zone": it.get("zone") or "",
                "section": it.get("section") or "",
                "fields": fields,
                # 필드 중 어떤 게 참/거짓 값인지 알려줘서, 프론트가 그 필드만 텍스트 입력 대신
                # 체크박스로 그릴 수 있게 한다 (has_hook 같은 걸 "true"라고 글자로 치게 하면 실수하기 쉬움).
                "bool_fields": sorted(f for f in fields if f in _MEMBER_BOOLEAN_FIELDS),
                "bbox_page": bbox.get("page") if bbox else None,
                "dedup_flag": it.get("_dedup_flag") or None,
                "source_refs": it.get("source_refs") or [],
                "source_review": it.get("source_review") or {},
                "plan_evidence": it.get("plan_evidence") or {},
                "schedule_evidence": it.get("schedule_evidence") or {},
                "geometry_evidence": it.get("geometry_evidence") or {},
                "height_evidence": it.get("height_evidence") or {},
                # 세분화 배근(rebar_layers)은 role/size/spacing_m/count 등을 담은 리스트라
                # 위 fields(스칼라 값 전용)와 형태가 달라 따로 내려준다 — 프론트는 이걸
                # 읽기전용 요약 + 편집용 JSON 텍스트영역으로 보여준다.
                "rebar_layers": rebar_layers if isinstance(rebar_layers, list) else None,
            })
    return checklist


_VALID_REBAR_SIZES = set(REBAR_UNIT_WEIGHT.keys())
_VALID_WALL_END_CONDITIONS = {"일자형", "T자형", "모서리"}
_MAX_REASONABLE_NUMERIC = 100000  # 오타로 0을 몇 개 더 붙인 값 등을 걸러내는 상한 — 실제 치수/간격/개수 범위를 크게 벗어남


def _validate_correction_field(field, value):
    """검토 팝업에서 들어온 수정값 1개가 계산에 안전하게 들어가도 되는 값인지 확인한다.
    유효하면 (True, 정제된 값), 무효하면 (False, 사유 문자열)을 돌려준다.

    이게 없으면(원래 없었음) 수정 팝업에 count=-1 같은 값을 넣었을 때 그대로 계산에
    들어가 콘크리트/거푸집 물량이 음수로 나오는 문제가 실제로 있었다 — 치수/간격/개수
    필드는 양수인지, 철근 규격은 실제 존재하는 규격인지 정도는 최소한으로 걸러낸다."""
    if field in _MEMBER_BOOLEAN_FIELDS:
        if isinstance(value, bool):
            return True, value
        return False, f"{field}={value!r}: 참/거짓 값이어야 합니다"

    if field.endswith("_size"):
        if isinstance(value, str) and value in _VALID_REBAR_SIZES:
            return True, value
        return False, f"{field}={value!r}: 허용되지 않는 철근 규격입니다"

    if field == "end_condition":
        if value is None or value == "" or (isinstance(value, str) and value in _VALID_WALL_END_CONDITIONS):
            return True, value
        return False, f"end_condition={value!r}: 일자형/T자형/모서리 중 하나여야 합니다"

    if isinstance(value, bool):
        return False, f"{field}={value!r}: 참/거짓은 숫자로 사용할 수 없습니다"

    # 나머지(길이/두께/간격/개수 등)는 전부 숫자 필드 — 음수·NaN·비정상적으로 큰 값을 막는다.
    try:
        num = float(value)
    except (TypeError, ValueError):
        return False, f"{field}={value!r}: 숫자가 아닙니다"
    if not math.isfinite(num) or num <= 0:
        return False, f"{field}={value!r}: 0보다 큰 숫자여야 합니다"
    if num > _MAX_REASONABLE_NUMERIC:
        return False, f"{field}={value!r}: 비정상적으로 큰 값입니다"
    if field == "count" or field.endswith("_count"):
        if num != int(num):
            return False, f"{field}={value!r}: 정수(개수)여야 합니다"
        return True, int(num)
    return True, num


_VALID_REBAR_LAYER_ROLES = {
    "주근", "후프", "타이", "스터럽", "수직근", "수평근",
    "단부보강근", "모서리보강근", "교차부보강근", "개구부보강근", "배력근",
}


def _validate_rebar_layers_correction(value):
    """검토 팝업에서 세분화 배근(rebar_layers) 전체를 사용자가 JSON으로 고쳐 넣었을 때
    계산에 안전하게 들어가도 되는 형태인지 검증한다. 유효하면 (True, 정제된 리스트),
    무효하면 (False, 사유 문자열)을 돌려준다.

    rebar_layers는 스칼라 값이 아니라 role/size/spacing_m/count 등을 담은 딕셔너리의
    리스트라 _validate_correction_field(숫자·철근규격·참거짓만 다룸)로는 검증할 수 없어서
    따로 만들었다. 항목 하나하나의 최종 방어는 quantity_calc._valid_rebar_layers가 실제
    계산 시점에도 한 번 더 하지만(그 함수는 안전을 위해 조용히 걸러내고 경고만 남김),
    검토 화면에서 미리 걸러 알려줘야 사용자가 "저장했는데 왜 반영이 안 되지"라고
    헷갈리지 않는다."""
    if value in (None, ""):
        return True, []
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return False, "세분화배근: JSON 형식이 아닙니다"
    if value == []:
        return True, []
    if not isinstance(value, list):
        return False, "세분화배근: 목록(JSON 배열) 형태여야 합니다"
    cleaned = []
    for i, layer in enumerate(value):
        if not isinstance(layer, dict):
            return False, f"세분화배근[{i}]: 각 항목은 객체({{...}}) 형태여야 합니다"
        role = layer.get("role")
        if not isinstance(role, str) or role not in _VALID_REBAR_LAYER_ROLES:
            return False, f"세분화배근[{i}]: role={role!r}은 허용되지 않는 배근 종류입니다"
        size = layer.get("size")
        if size is not None and (not isinstance(size, str) or size not in _VALID_REBAR_SIZES):
            return False, f"세분화배근[{i}]: size={size!r}은 허용되지 않는 철근 규격입니다"
        for numf in ("spacing_m", "zone_length_m"):
            v = layer.get(numf)
            if v is not None:
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    return False, f"세분화배근[{i}].{numf}={layer.get(numf)!r}: 숫자가 아닙니다"
                if not math.isfinite(v) or v <= 0:
                    return False, f"세분화배근[{i}].{numf}={layer.get(numf)!r}: 0보다 큰 숫자여야 합니다"
                layer[numf] = v
        if layer.get("count") is not None:
            try:
                c = float(layer.get("count"))
            except (TypeError, ValueError):
                return False, f"세분화배근[{i}].count={layer.get('count')!r}: 숫자가 아닙니다"
            if not math.isfinite(c) or c <= 0 or c != int(c):
                return False, f"세분화배근[{i}].count={layer.get('count')!r}: 0보다 큰 정수(개수)여야 합니다"
            layer["count"] = int(c)
        cleaned.append(layer)
    return True, cleaned


def _sanitize_raw_members(members):
    """AI가 추출한 원본 부재 데이터를 실제 계산(compute_structural_quantities)에
    넣기 전에 마지막으로 한 번 더 검증한다.

    검토 팝업에서 사용자가 직접 고친 필드는 _apply_member_corrections가
    _validate_correction_field로 이미 검증하지만, 사용자가 건드리지 않은 나머지 필드
    (실무에서는 대부분의 필드가 여기 해당한다)는 AI 원본값이 그대로 계산에
    들어간다 — count=0이 `it.get("count", 1) or 1` 폴백 때문에 조용히 1로 바뀌거나,
    count=-2 같은 값이 그대로 들어가 콘크리트/거푸집/철근량이 통째로 음수로 계산되는
    문제가 실제로 재현/확인됐다. 이 함수는 카테고리별 계산용 필드(_MEMBER_SUMMARY_FIELDS)를
    전부 훑어서 무효한 값(음수/0/NaN/비정수 개수 등)이 있으면 그 필드만 None으로 비운다
    (항목 전체를 지우지는 않는다 — 필드 하나가 이상하다고 나머지 정상 값까지 버릴 필요는
    없어서다). 필드가 None이 되면 quantity_calc.py에 이미 있는 "치수 누락시 계산 제외"
    "철근정보 없으면 정보없음 처리" 로직이 그대로 안전하게 이어받는다."""
    cleaned = json.loads(json.dumps(members))
    rejected_notes = []
    for cat_key, label in _CATEGORY_KEY_TO_LABEL.items():
        for it in cleaned.get(cat_key) or []:
            if not isinstance(it, dict):
                continue
            mark = it.get("mark") or "무명"
            for field in _MEMBER_SUMMARY_FIELDS.get(cat_key, []):
                if field not in it or it[field] is None:
                    continue
                ok, result = _validate_correction_field(field, it[field])
                if ok:
                    it[field] = result
                else:
                    it[field] = None
                    rejected_notes.append(f"{label} {mark}: 원본 추출값 {result} — 계산에 반영하지 않고 비웠습니다.")
    if rejected_notes:
        cleaned["notes"] = list(cleaned.get("notes") or []) + rejected_notes
    return cleaned


def _apply_member_corrections(members, corrections):
    """검토 팝업에서 받은 corrections(제거/수정 목록)를 members에 반영한다.
    review_id 형식은 "카테고리:인덱스"이며, _build_review_checklist가 만든 것과
    반드시 같은 순서/인덱스 기준이어야 한다(그 사이에 members가 바뀌면 안 됨).

    Returns: (corrected_members, rejected_notes) — rejected_notes는 값이 유효하지
    않아 반영하지 않은 수정 건에 대한 설명 리스트다(원래 값은 그대로 유지됨).
    무효한 값을 조용히 버리기만 하면 사용자가 "수정했는데 왜 그대로지"라고 헷갈릴
    수 있어서, 호출부(api_quantity_confirm_review)가 이 리스트를 결과 warnings에 같이 붙인다.

    사용자가 고치지 않은 나머지 필드(AI 원본값)는 마지막에 _sanitize_raw_members로
    한 번 더 걸러서 반환한다 — 그래서 이 함수의 반환값은 "사용자 수정 반영 + 원본값
    안전성 검증"까지 끝난, 곧바로 계산에 넣어도 되는 상태다."""
    corrected = json.loads(json.dumps(members))  # 얕은 복사로는 중첩 dict가 공유돼서 깊은 복사 사용
    removals = set()
    edits = {}
    for c in (corrections or []):
        if not isinstance(c, dict):
            continue
        rid = c.get("review_id")
        if not rid:
            continue
        action = c.get("action")
        if action == "remove":
            removals.add(rid)
        elif action == "edit":
            edits[rid] = c.get("fields") or {}

    rejected_notes = []
    for cat_key in _CATEGORY_KEY_TO_LABEL.keys():
        items = corrected.get(cat_key) or []
        new_items = []
        for i, it in enumerate(items):
            rid = f"{cat_key}:{i}"
            if rid in removals:
                continue
            if rid in edits and isinstance(it, dict):
                allowed = set(_MEMBER_SUMMARY_FIELDS.get(cat_key, []))
                label = _CATEGORY_KEY_TO_LABEL.get(cat_key, cat_key)
                mark = it.get("mark") or "무명"
                for k, v in edits[rid].items():
                    if k == "rebar_layers":
                        # rebar_layers는 스칼라 값이 아니라 리스트라 _MEMBER_SUMMARY_FIELDS
                        # (allowed)에 들어있지 않다 — 여기서 따로 처리한다.
                        ok, result = _validate_rebar_layers_correction(v)
                        if ok:
                            if result:
                                it["rebar_layers"] = result
                            else:
                                it.pop("rebar_layers", None)
                        else:
                            rejected_notes.append(f"{label} {mark}: {result} — 이 수정은 반영하지 않고 기존 값을 유지했습니다.")
                        continue
                    if k not in allowed:
                        continue
                    ok, result = _validate_correction_field(k, v)
                    if ok:
                        it[k] = result
                    else:
                        rejected_notes.append(f"{label} {mark}: {result} — 이 수정은 반영하지 않고 기존 값을 유지했습니다.")
            new_items.append(it)
        corrected[cat_key] = new_items

    # 사용자가 건드리지 않은 나머지 필드(AI 원본값)까지 마지막으로 한 번 더 검증한다.
    sanitized = _sanitize_raw_members(corrected)
    sanitize_notes = sanitized.get("notes") or []
    original_note_count = len(corrected.get("notes") or [])
    # _sanitize_raw_members가 새로 덧붙인 note만 rejected_notes에 합쳐서 반환한다
    # (원래 있던 notes는 corrected에 이미 있으니 중복으로 다시 붙이지 않는다).
    new_sanitize_notes = sanitize_notes[original_note_count:] if len(sanitize_notes) > original_note_count else []
    return sanitized, rejected_notes + new_sanitize_notes


def _ai_response_text(response):
    return str(getattr(response, "text", "") or "").strip()


def _ai_response_diagnostics(response):
    """AI 응답 본문을 저장하지 않고 종료 사유·토큰·길이만 진단한다."""
    text = _ai_response_text(response)
    return {
        "candidate_count": 1,
        "candidates": [{
            "index": 0,
            "finish_reason": getattr(response, "finish_reason", None),
            "part_count": 1 if text else 0,
            "text_length": len(text),
        }],
        "prompt_block_reason": None,
        "usage": {
            "prompt_token_count": getattr(response, "input_tokens", None),
            "candidates_token_count": getattr(response, "output_tokens", None),
            "thoughts_token_count": getattr(response, "reasoning_tokens", None),
            "total_token_count": getattr(response, "total_tokens", None),
        },
    }


def _try_repair_truncated_json(raw_clean):
    """
    AI 응답이 max_output_tokens 한도에 걸려 중간에 잘렸을 때, 마지막으로 완전히 끝난
    항목까지만 남기고 열린 배열/객체를 강제로 닫아서 부분 복구를 시도한다.
    (전체 파싱 실패로 데이터를 통째로 버리는 것보다, 끝부분 몇 개 항목만 못 읽더라도
    앞부분 데이터는 건지는 게 낫기 때문 — 실제로 큰 프로젝트에서 이 문제가 발생했음)
    실패하면 None을 반환해서 호출부가 기존처럼 에러 처리하게 한다.
    """
    depth_stack = []
    in_str = False
    escape = False
    safe_cutoffs = []  # (그 지점까지의 인덱스, 그 시점의 열린 괄호 스택)
    for i, ch in enumerate(raw_clean):
        if escape:
            escape = False
            continue
        if ch == "\\" and in_str:
            escape = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch in "{[":
            depth_stack.append(ch)
        elif ch in "}]":
            if depth_stack:
                depth_stack.pop()
            safe_cutoffs.append((i + 1, list(depth_stack)))
        elif ch == "," and depth_stack:
            safe_cutoffs.append((i, list(depth_stack)))

    for cutoff_idx, stack_snapshot in reversed(safe_cutoffs[-200:]):
        candidate = raw_clean[:cutoff_idx].rstrip().rstrip(",")
        closing = "".join("]" if c == "[" else "}" for c in reversed(stack_snapshot))
        attempt = candidate + closing
        try:
            return json.loads(attempt)
        except json.JSONDecodeError:
            continue
    return None


def _code_matches_filename(code: str, filename_upper: str) -> bool:
    """
    도면 코드가 파일명에 존재하는지 확인한다.

    실제 현장 도면은 'S-001~002', 'S-111~130'처럼 여러 도면번호를 구간(~)으로
    묶어 파일명을 짓는 경우가 많다. 단순 substring 매칭("S-002" in filename)은
    "S-001~002"에서 "S-002"를 놓치므로, 구간 표기를 해석해서 코드가 그 구간에
    포함되는지까지 확인한다.
    """
    if code in filename_upper:
        return True

    m = re.match(r"^([A-Z]+)-(\d+)$", code)
    if not m:
        return False
    prefix, num_str = m.group(1), m.group(2)
    num = int(num_str)

    for fm in re.finditer(re.escape(prefix) + r"-(\d+)(?:~(\d+))?", filename_upper):
        low = int(fm.group(1))
        high = int(fm.group(2)) if fm.group(2) else low
        if low <= num <= high:
            return True
    return False


def _normalize_for_match(s):
    """한글 NFC/NFD·전각 기호·공백 차이를 없앤 파일명/텍스트 매칭 전처리."""
    value = unicodedata.normalize("NFKC", str(s or ""))
    value = value.replace("～", "~").replace("∼", "~")
    return re.sub(r"[\s,_()（）\[\]{}]+", "", value).upper()


def _filename_matches_keywords(filename_norm, keywords, exclude_keywords=None):
    """정규화된 파일명(filename_norm)에 keywords 중 하나라도 포함되고,
    exclude_keywords는 하나도 포함되지 않으면 True."""
    if not any(_normalize_for_match(kw) in filename_norm for kw in keywords):
        return False
    if exclude_keywords and any(_normalize_for_match(kw) in filename_norm for kw in exclude_keywords):
        return False
    return True


# ─────────────────────────────────────────────
#  필수 구조도면 목록 (도면번호: 도면명)
# ─────────────────────────────────────────────
REQUIRED_STRUCTURAL = {
    "S-001": "구조설계개요 및 시방서",
    "S-002": "사용자재표 (콘크리트/철근 규격)",
    "S-101": "기초평면도",
    "S-102": "기초상세도",
    "S-103": "지하층 골조평면도 (지하주차장 구조 포함)",
    "S-104": "지하외벽 배근도",
    "S-105": "기준층 골조평면도 (반복되는 표준층)",
    "S-106": "지하주차장 램프 평면도/입단면도",
    "S-201": "기둥배근도",
    "S-202": "기둥일람표",
    "S-203": "보배근도",
    "S-204": "슬래브 배근도 (층별)",
    "S-301": "전단벽 배근도",
    "S-302": "계단 배근도",
    "S-401": "지붕층 골조평면도",
    "S-402": "옥탑층 골조평면도",
    "S-501": "부재일람표 요약본",
}

# 2026-07-27 1차 지적: "웬만한거 다있으면 넘어가... 개요 구조일반사항 기초평면도
# 벽체 기둥일람표 주요한거 있으면 그냥 넘어가" — 15개 도면 전부를 엄격히 대조하니
# 실제로는 큰 문제 없는 프로젝트에서도 매번 같은 몇 개(S-203/S-204/S-302 등)가
# "누락"으로 뜨면서 업로드 흐름을 방해했다. 이후 계산에 실제로 꼭 필요한 핵심
# 항목만 "누락 도면" 경고 대상으로 좁혔다.
#
# 2026-07-27 2차 지적: "지하주차장 평면도 각동 각층 평면도 기준층 평면도 램프
# 평입단면도 등 안필요해?? 그런거를 확인하라고" — 첫 좁힌 목록(S-001/002/101/202/301)이
# 실제 물량산출(층별 기둥/보/슬래브/벽체 부재 추출)에 정작 핵심인 지하층/기준층
# 골조평면도와 램프 도면을 빠뜨리고 있었다. 이 세 가지(지하층 골조평면도,
# 기준층 골조평면도, 램프 평입단면도)를 핵심 목록에 추가했었다.
#
# 2026-07-27 3차(가장 중요한) 지적: "처음에 할때 구조평면도 하면 거기 캐드에 다들어있어" +
# 실제 프로젝트(부천 현장)의 구조/건축 폴더 파일 목록을 직접 받아본 결과, 지금까지 쓰던
# S-001~S-501 코드 체계는 전부 내가 임의로 지어낸 것이었고 실제 설계사무소 도면번호
# 규칙과 전혀 안 맞았다 (이 프로젝트는 예: 구조일반사항=S-011~022, 동기초 구조평면도=
# S-201~202, 기둥일람표=S-301, 벽체일람표=S-311~324, 지하주차장 구조평면도=S-401~403,
# 동(기준층 포함) 구조평면도=S-111~130 사용 — 내가 가정한 번호와 겹치는 게 거의 없었다).
# 도면번호 규칙은 설계사무소마다 다르고 업계 표준이 없어서, 코드 기반 매칭 자체가
# 근본적으로 신뢰할 수 없는 방식이었다. 그래서 도면번호가 아니라 파일명에 실제로 적힌
# 한글 도면명(예: "기초", "지하주차장", "기둥일람표")으로 매칭하는 방식으로 전면 교체한다
# — 이미 낱장 PDF 파일명 힌트(_classify_filename_hint)에서 검증된 것과 같은 접근이다.
# 주의: "각동 각층" 전체(동별로 기준층이 다 다른 경우 각 동마다 몇 장씩)까지는 파일명
# 규칙만으로 일반화해서 자동 판별하기 어렵다 — 최소 그 종류의 도면이 한 장이라도
# 있는지는 확인하지만, 동별 층별 전수 커버리지까지 보장하진 못한다는 한계는 있다
# (사용자에게 그대로 알려야 함).
_STRUCTURAL_CRITICAL_ITEMS = [
    {
        "key": "general_spec",
        "name": "구조일반사항 / 구조설계개요",
        "filename_keywords": ["구조일반사항", "구조설계개요", "설계개요"],
        "content_keywords": ["구조설계개요", "설계기준", "구조일반사항", "내진설계", "허용지내력", "설계하중"],
    },
    {
        "key": "foundation_plan",
        "name": "기초(동기초) 구조평면도",
        "filename_keywords": ["기초"],
        "content_keywords": ["기초", "FOOTING", "PILE", "매트기초", "독립기초", "줄기초"],
    },
    {
        "key": "basement_parking_plan",
        "name": "지하주차장 구조평면도",
        "filename_keywords": ["지하주차장", "지하층"],
        "content_keywords": ["지하주차장", "골조평면도", "주차", "지하"],
    },
    {
        "key": "typical_floor_plan",
        "name": "동(기준층 포함) 구조평면도",
        "filename_keywords": ["구조평면도", "골조평면도"],
        "exclude_keywords": ["기초", "지하주차장", "지하층"],
        "content_keywords": ["구조평면도", "골조평면도", "기준층"],
    },
    {
        "key": "column_schedule",
        "name": "기둥 일람표",
        "filename_keywords": ["기둥일람표"],
        "content_keywords": ["기둥", "COLUMN", "일람표"],
    },
    {
        "key": "wall_schedule",
        "name": "벽체(전단벽) 일람표",
        "filename_keywords": ["벽체일람표", "전단벽일람표", "전단벽"],
        "content_keywords": ["전단벽", "내력벽", "WALL", "벽체", "일람표"],
    },
]

# 구버전 코드에서 참조하던 이름 — 항목 개수/설명 문구에 쓰기 위해 남겨둔다.
REQUIRED_STRUCTURAL_CRITICAL = [item["key"] for item in _STRUCTURAL_CRITICAL_ITEMS]

REQUIRED_ARCHITECTURAL = {
    "A-000": "건축 일반사항 / 범례",
    "A-001": "배치도",
    "A-101": "1층 평면도",
    "A-102": "2층 평면도",
    "A-103": "지붕층 평면도",
    "A-201": "입면도 (정면/배면/측면)",
    "A-301": "단면도",
    "A-401": "창호도",
    "A-501": "내부마감표",
    "A-601": "계단 상세도",
}

# a foundation plan named only by its kind ("S03-002 기초평면도"): one sheet for the towers and the
# parking deck alike, so it stands for both unless its name says which part it is
FOUNDATION_PLAN_NAMES = {"any": ["기초평면도", "기초구조평면도", "기초골조평면도", "기초평면", "FOUNDATIONPLAN"],
                         "unless": ["주차장", "주동", "아파트", "단위세대", "동기초", "상세", "일람표"]}
# the same for a basement outer wall schedule and a slab schedule named only by their kind
# ("지하외벽 일람표", "데크상세도 및 슬래브 배근도"): they serve the towers and the parking deck alike
PART_WORDS = ["주차장", "주동", "아파트", "단위세대", "동"]
BASEMENT_WALL_SCHEDULE_NAMES = {"any": ["지하외벽일람표", "지하외벽배근도"], "unless": PART_WORDS}
SLAB_SCHEDULE_NAMES = {"any": ["슬래브배근도", "슬라브배근도", "슬래브일람표", "슬라브일람표"], "unless": PART_WORDS}
# one parking schedule sheet for every member ("주차장 일람표,배근도")
PARKING_SCHEDULE_NAMES = {"any": ["주차장일람표", "주차장배근도", "주차장구조일람표"], "unless": []}
# a sheet named only by its kind ("A-301~316 입면도r") is the buildings' own one
SHEET_CODE_RE = re.compile(r"^(?:(?:XREF|XR)[-_ ]*|[A-Za-z]{0,4}[-_ ]?\d[\dA-Za-z~,.\-_ ]*[\s_]+)", re.I)
SHEET_REVISION_RE = re.compile(r"(\s*\([^)]*\)|[-_ ]?(?:rev\d*|r|o|수정|최종|보완)|[-_ ]\d+)+$", re.I)


def _bare_sheet_name(filename):
    stem = os.path.splitext(os.path.basename(unicodedata.normalize("NFC", filename or "")))[0].strip()
    return SHEET_REVISION_RE.sub("", SHEET_CODE_RE.sub("", stem)).replace(" ", "")

CAD_PRECHECK_STRUCTURAL_ITEMS = [
    {"key": "general_spec", "name": "구조일반사항 / 구조설계개요",
     "filename_any": ["구조일반사항", "구조설계개요", "설계개요"],
     "content_any": ["구조일반사항", "구조설계개요", "설계기준", "내진설계"]},
    {"key": "building_structure_plan", "name": "동·단위세대·기준층 구조평면도",
     "filename_any": ["구조평면도", "골조평면도"],
     "filename_exclude": ["동기초", "주차장", "기초"],
     "content_any": ["구조평면도", "골조평면도", "기준층", "단위세대"]},
    {"key": "building_foundation_plan", "name": "동기초 구조평면도",
     "filename_all_groups": [["기초"], ["동", "주동", "아파트"]],
     "filename_exclude": ["주차장"],
     "filename_shared": FOUNDATION_PLAN_NAMES,
     "content_any": ["기초", "FOUNDATION", "FOOTING"]},
    {"key": "parking_foundation_plan", "name": "지하주차장 기초 구조평면도",
     "filename_all_groups": [["주차장"], ["기초"]],
     "filename_shared": FOUNDATION_PLAN_NAMES,
     "content_any": ["주차장", "기초", "FOUNDATION", "FOOTING"]},
    {"key": "parking_structure_plan", "name": "지하주차장 구조평면도",
     "filename_all_groups": [["주차장"], ["구조평면도", "골조평면도"]],
     "filename_exclude": ["기초"],
     "content_any": ["지하주차장", "구조평면도", "골조평면도"]},
    {"key": "building_column_schedule", "name": "주동 기둥일람표",
     "filename_all_groups": [["기둥"], ["일람표", "배근도"], ["아파트", "주동", "단위세대", "동"]],
     "filename_exclude": ["주차장"],
     "content_any": ["기둥", "COLUMN", "일람표"]},
    {"key": "parking_column_schedule", "name": "지하주차장 기둥일람표",
     "filename_all_groups": [["주차장"], ["기둥"], ["일람표", "배근도"]],
     "filename_shared": PARKING_SCHEDULE_NAMES,
     "content_any": ["주차장", "기둥", "COLUMN", "일람표"]},
    {"key": "building_wall_schedule", "name": "주동 벽체·전단벽·지하외벽 일람표/배근도",
     "filename_all_groups": [["벽체", "전단벽", "지하외벽", "벽일람표", "벽배근도"], ["일람표", "배근도"]],
     "filename_exclude": ["주차장"],
     "filename_shared": BASEMENT_WALL_SCHEDULE_NAMES,
     "content_any": ["벽체", "전단벽", "지하외벽", "WALL"]},
    {"key": "parking_wall_schedule", "name": "지하주차장 벽체·지하외벽 일람표/배근도",
     "filename_all_groups": [["주차장"], ["벽체", "전단벽", "지하외벽", "벽일람표", "벽배근도"], ["일람표", "배근도"]],
     "filename_shared": [BASEMENT_WALL_SCHEDULE_NAMES, PARKING_SCHEDULE_NAMES],
     "content_any": ["주차장", "벽체", "지하외벽", "WALL"]},
    {"key": "building_beam_schedule", "name": "주동 보 일람표",
     "filename_all_groups": [["보일람표", "보 일람표", "보배근도", "보 배근도"],
                             ["아파트", "주동", "단위세대", "동"]],
     "filename_exclude": ["주차장"],
     "content_any": ["보일람표", "보 일람표", "BEAM", "배근"]},
    {"key": "parking_beam_schedule", "name": "지하주차장 보 일람표",
     "filename_all_groups": [["주차장"], ["보일람표", "보 일람표", "보배근도", "보 배근도"]],
     "filename_shared": PARKING_SCHEDULE_NAMES,
     "content_any": ["주차장", "보일람표", "BEAM", "배근"]},
    {"key": "building_slab_rebar", "name": "주동 슬래브 배근도",
     "filename_all_groups": [["슬래브", "슬라브"], ["배근도", "일람표"], ["아파트", "주동", "단위세대", "동"]],
     "filename_exclude": ["주차장"],
     "filename_shared": SLAB_SCHEDULE_NAMES,
     "content_any": ["슬래브", "슬라브", "SLAB", "배근"]},
    {"key": "parking_slab_rebar", "name": "지하주차장 슬래브 배근도",
     "filename_all_groups": [["주차장"], ["슬래브", "슬라브"], ["배근도", "일람표"]],
     "filename_shared": [SLAB_SCHEDULE_NAMES, PARKING_SCHEDULE_NAMES],
     "content_any": ["주차장", "슬래브", "슬라브", "SLAB", "배근"]},
]

CAD_PRECHECK_ARCHITECTURAL_ITEMS = [
    {"key": "building_plans", "name": "주동 평면도",
     "filename_all_groups": [["평면도"], ["주동", "동평면", "연결평면"]],
     "filename_exclude": ["구조", "주차장", "코아", "코어", "부대시설"],
     "filename_bare": ["평면도", "층평면도", "전층평면도"],
     "content_any": ["주동", "동평면", "FLOOR PLAN"]},
    {"key": "unit_plans", "name": "단위세대 평면도",
     "filename_all_groups": [["평면도"], ["단위세대"]],
     "filename_exclude": ["구조", "주차장", "코아", "코어", "부대시설"],
     "content_any": ["단위세대", "평면도", "FLOOR PLAN"]},
    {"key": "building_elevations", "name": "주동 입면도",
     "filename_any": ["동입면도", "주동입면도", "주동 입면도"],
     "filename_bare": ["입면도", "전체입면도"],
     "content_any": ["입면도", "ELEVATION"]},
    {"key": "building_sections", "name": "주동 단면도",
     "filename_all_groups": [["단면도"], ["주동", "동단면", "주단면"]],
     "filename_exclude": ["코아", "코어", "주차장", "부대시설"],
     "filename_bare": ["단면도", "전체단면도"],
     "content_any": ["단면도", "SECTION"]},
    {"key": "core_plans", "name": "코어 확대평면도",
     "filename_all_groups": [["코아", "코어", "계단실"], ["평면도", "평면상세", "확대평면", "코아상세", "코어상세"]],
     "filename_exclude": ["주차장", "부대시설", "근린"],
     "content_any": ["코아", "코어", "CORE", "평면도", "PLAN"]},
    {"key": "core_sections", "name": "코어 단면도",
     "filename_all_groups": [["코아", "코어", "계단실"], ["단면도", "단면상세", "코아상세", "코어상세"]],
     "filename_exclude": ["주차장", "부대시설", "근린"],
     "content_any": ["코아", "코어", "CORE", "단면도", "SECTION"]},
    {"key": "parking_plans", "name": "지하주차장 평면도",
     "filename_all_groups": [["주차장"], ["평면도"]],
     "filename_exclude": ["구조", "기초", "경사로", "램프"],
     "content_any": ["지하주차장", "평면도", "PARKING"]},
    {"key": "parking_sections", "name": "지하주차장 종·횡단면도",
     "filename_all_groups": [["주차장"], ["단면도", "종단면", "횡단면", "종횡"]],
     "content_any": ["주차장", "종단면", "횡단면", "SECTION"]},
    {"key": "parking_ramps", "name": "주차장 램프/경사로 평면·단면·상세도",
     "filename_all_groups": [["램프", "경사로"], ["평면", "단면", "상세"]],
     "content_any": ["램프", "경사로", "RAMP"]},
    {"key": "amenity_drawings", "name": "부대시설 평면·입면·단면도",
     "filename_all_groups": [["부대시설", "부대복리", "경비실", "관리사무소", "주민공동", "경로당", "보육시설",
                              "어린이집", "작은도서관"]],
     "filename_exclude": ["면적", "일람표", "마감표", "성능", "배치", "구조"],
     "content_any": ["부대시설", "경비실", "평면도", "입면도", "단면도"],
     "content_components": [["평면도", "PLAN"], ["입면도", "ELEVATION"], ["단면도", "SECTION"]]},
    {"key": "finish_schedule", "name": "실내재료마감표",
     "filename_any": ["실내재료마감표", "재료마감표"],
     "content_any": ["재료마감표", "FINISH"]},
    {"key": "window_schedule", "name": "창호일람표",
     "filename_any": ["창호일람표", "창호도"],
     "content_any": ["창호일람표", "창호도", "WINDOW"]},
    {"key": "overview_reference", "name": "사업개요·동별개요·면적산출표 (참고/검산)",
     "filename_any": ["사업개요", "동별개요", "면적산출", "면적 산출"],
     "content_any": ["사업개요", "동별개요", "건축면적", "연면적"], "reference": True},
]

CAD_PRECHECK_ALLOWED_EXTENSIONS = {".dwg", ".dxf"}
CAD_PRECHECK_EXCLUDED_EXTENSIONS = {".bak", ".dwl", ".dwl2", ".cdc", ".txt", ".err"}


def _zip_name_quality(value):
    """깨진 ZIP 이름보다 한글/NFC 이름을 우선하기 위한 보수적인 품질 점수."""
    hangul = sum(
        "\uac00" <= char <= "\ud7a3" or "\u1100" <= char <= "\u11ff"
        or "\u3130" <= char <= "\u318f"
        for char in value
    )
    controls = sum(unicodedata.category(char).startswith("C") for char in value)
    mojibake = sum(char in "ßäàåÇÑ⌐⌫⌂╡╕│┤¡" for char in value)
    replacements = value.count("\ufffd")
    return (hangul, -(controls + replacements), -mojibake)


def _decode_zip_member_name(zip_info):
    """ZIP UTF-8 플래그를 존중하고, 비플래그 CP437 오해석만 안전하게 복구한다."""
    raw_name = str(zip_info.filename or "")
    normalized_raw = unicodedata.normalize("NFC", raw_name)
    if zip_info.flag_bits & 0x800:
        return {
            "decoded_name": normalized_raw,
            "raw_name": raw_name,
            "decode_method": "utf8_flag",
        }

    try:
        original_bytes = raw_name.encode("cp437")
    except UnicodeEncodeError:
        return {
            "decoded_name": normalized_raw,
            "raw_name": raw_name,
            "decode_method": "unchanged",
        }

    candidates = []
    for encoding, method in (
        ("utf-8", "legacy_cp437_to_utf8"),
        ("cp949", "legacy_cp437_to_cp949"),
        ("euc-kr", "legacy_cp437_to_cp949"),
    ):
        try:
            candidate = unicodedata.normalize("NFC", original_bytes.decode(encoding))
        except UnicodeDecodeError:
            continue
        candidates.append((
            candidate,
            "unchanged" if candidate == normalized_raw else method,
        ))
        if encoding == "cp949":
            break

    if not candidates:
        return {
            "decoded_name": normalized_raw,
            "raw_name": raw_name,
            "decode_method": "failed",
        }

    decoded_name, decode_method = max(
        candidates,
        key=lambda item: (_zip_name_quality(item[0]), item[1] == "legacy_cp437_to_utf8"),
    )
    return {
        "decoded_name": decoded_name,
        "raw_name": raw_name,
        "decode_method": decode_method,
    }


def _is_macos_zip_metadata(member_path):
    parts = str(member_path or "").replace("\\", "/").split("/")
    basename = parts[-1] if parts else ""
    return (
        any(part.upper() == "__MACOSX" for part in parts)
        or basename.startswith("._")
        or basename in {".DS_Store", ".localized"}
    )


# ─────────────────────────────────────────────
#  뷰: 메인 페이지
# ─────────────────────────────────────────────
def quantity_main(request):
    """Public introduction of the quantity workflow; starting it needs a login."""
    user = request.user
    start_url = reverse("quantity_start")
    return render(request, "core/quantity_intro.html", {
        "is_authenticated": user.is_authenticated,
        "can_start": admin_required(user),
        "start_url": start_url,
        "google_login_url": reverse("google_login") + "?" + urlencode({"next": start_url}),
        "restricted": request.GET.get("beta") == "restricted" and user.is_authenticated and not admin_required(user),
    })


def quantity_start(request):
    """Open the guided workflow. Login first; during the beta only staff accounts may run it."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if not admin_required(request.user):
        return HttpResponseRedirect(reverse("quantity_main") + "?beta=restricted")
    return HttpResponseRedirect(reverse("home") + "?quantity=1")


def _cad_source_folder(upload_name, member_path):
    parts = [
        _normalize_for_match(part)
        for part in str(member_path or "").replace("\\", "/").split("/")[:-1]
    ]
    upload_hint = _normalize_for_match(os.path.splitext(upload_name or "")[0])
    if any("XREF" in part for part in parts) or "XREF" in upload_hint:
        return "XRef"
    if any("구조" in part for part in parts) or "구조" in upload_hint:
        return "구조"
    if any("건축" in part for part in parts) or "건축" in upload_hint:
        return "건축"
    return "루트/기타"


def _cad_item_matches(record, item):
    filename_norm = _normalize_for_match(record["filename"])
    shared = item.get("filename_shared") or []
    for names in shared if isinstance(shared, list) else [shared]:
        if any(_normalize_for_match(word) in filename_norm for word in names["any"]) and not any(
                _normalize_for_match(word) in filename_norm for word in names["unless"]):
            return True
    if item.get("filename_bare") and _bare_sheet_name(record["filename"]) in item["filename_bare"]:
        return True
    if any(_normalize_for_match(word) in filename_norm for word in item.get("filename_exclude", [])):
        return False
    if item.get("filename_any") and not any(
        _normalize_for_match(word) in filename_norm for word in item["filename_any"]
    ):
        return False
    for alternatives in item.get("filename_all_groups", []):
        if not any(_normalize_for_match(word) in filename_norm for word in alternatives):
            return False
    return True


def _collect_cad_precheck_inventory(uploaded_files):
    """모든 업로드와 ZIP 하위 경로를 열거한다. 내용 파싱 상한은 이 단계에 적용하지 않는다."""
    records = []
    excluded = []
    zip_stats = []
    scan_errors = []
    seen_uploads = set()
    accepted_upload_names = []

    for upload_index, uploaded in enumerate(uploaded_files):
        upload_name = unicodedata.normalize("NFC", os.path.basename(uploaded.name or "upload"))
        upload_role = getattr(uploaded, "_quantity_cad_role", None)
        raw = uploaded.read()
        upload_digest = hashlib.sha256(raw).hexdigest()
        upload_key = (upload_name, len(raw), upload_digest)
        if upload_key in seen_uploads:
            continue
        seen_uploads.add(upload_key)
        accepted_upload_names.append(upload_name)
        ext = os.path.splitext(upload_name)[1].lower()

        if ext in CAD_PRECHECK_ALLOWED_EXTENSIONS:
            records.append({
                "upload_name": upload_name, "path": upload_name, "raw_path": upload_name,
                "filename": upload_name, "decode_method": "unchanged",
                "source_folder": _cad_source_folder(upload_name, upload_name),
                "extension": ext, "data": raw, "upload_index": upload_index,
                "upload_role": upload_role,
            })
            continue
        if ext != ".zip":
            excluded.append({"upload": upload_name, "path": upload_name, "reason": "지원하지 않는 업로드 형식"})
            continue

        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                infos = zf.infolist()
                zip_stats.append({"name": upload_name, "entry_count": len(infos)})
                logger.info(
                    "quantity_cad_precheck_zip upload=%s total_entries=%s",
                    upload_name, len(infos),
                )
                decode_counts = {}
                cad_log_count = 0
                for info in infos:
                    if info.is_dir():
                        continue
                    decoded = _decode_zip_member_name(info)
                    raw_member_path = decoded["raw_name"].replace("\\", "/")
                    member_path = decoded["decoded_name"].replace("\\", "/")
                    decode_method = decoded["decode_method"]
                    decode_counts[decode_method] = decode_counts.get(decode_method, 0) + 1
                    if _is_macos_zip_metadata(member_path) or _is_macos_zip_metadata(raw_member_path):
                        reason = "macOS 메타데이터"
                        excluded.append({
                            "upload": upload_name, "path": member_path,
                            "raw_path": raw_member_path, "reason": reason,
                        })
                        logger.info(
                            "quantity_cad_precheck_excluded upload=%s path=%s reason=%s",
                            upload_name, member_path, reason,
                        )
                        continue
                    member_ext = os.path.splitext(member_path)[1].lower()
                    if member_ext not in CAD_PRECHECK_ALLOWED_EXTENSIONS:
                        reason = (
                            "기본도면 제외 확장자" if member_ext in CAD_PRECHECK_EXCLUDED_EXTENSIONS
                            else "CAD 도면이 아닌 파일"
                        )
                        excluded.append({"upload": upload_name, "path": member_path, "reason": reason})
                        logger.info(
                            "quantity_cad_precheck_excluded upload=%s path=%s reason=%s",
                            upload_name, member_path, reason,
                        )
                        continue
                    try:
                        member_data = zf.read(info)
                    except Exception as exc:
                        scan_errors.append(f"{upload_name}:{member_path}: {str(exc)[:160]}")
                        continue
                    source_folder = _cad_source_folder(upload_name, member_path)
                    records.append({
                        "upload_name": upload_name,
                        "path": member_path,
                        "raw_path": raw_member_path,
                        "filename": unicodedata.normalize("NFC", os.path.basename(member_path)),
                        "decode_method": decode_method,
                        "source_folder": source_folder,
                        "extension": member_ext,
                        "data": member_data,
                        "upload_index": upload_index,
                        "upload_role": upload_role,
                    })
                    if cad_log_count < 30:
                        logger.info(
                            "quantity_cad_precheck_cad upload_name=%s raw_path=%s "
                            "decoded_path=%s decode_method=%s source_folder=%s extension=%s",
                            upload_name, raw_member_path, member_path, decode_method,
                            source_folder, member_ext,
                        )
                        cad_log_count += 1
                logger.info(
                    "quantity_cad_precheck_decode_summary upload=%s method_counts=%s "
                    "cad_path_logs=%s",
                    upload_name, decode_counts, cad_log_count,
                )
        except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
            scan_errors.append(f"{upload_name}: {str(exc)[:160]}")
            logger.warning(
                "quantity_cad_precheck_zip_failed upload=%s error=%s",
                upload_name, str(exc)[:200],
            )

    unique_records = []
    duplicates = []
    by_content = {}
    for record in records:
        digest = hashlib.sha256(record["data"]).hexdigest()
        duplicate_key = (_normalize_for_match(record["filename"]), digest)
        location = {
            "upload_name": record["upload_name"], "path": record["path"],
            "source_folder": record["source_folder"],
        }
        if duplicate_key in by_content:
            canonical = by_content[duplicate_key]
            canonical.setdefault("duplicate_locations", []).append(location)
            duplicates.append({"filename": record["filename"], "locations": [
                {"upload_name": canonical["upload_name"], "path": canonical["path"],
                 "source_folder": canonical["source_folder"]},
                location,
            ]})
            continue
        record["content_sha256"] = digest
        record["duplicate_locations"] = []
        by_content[duplicate_key] = record
        unique_records.append(record)

    folder_counts = {"구조": 0, "건축": 0, "XRef": 0, "루트/기타": 0}
    for record in records:
        folder_counts[record["source_folder"]] = folder_counts.get(record["source_folder"], 0) + 1
    logger.info(
        "quantity_cad_precheck_inventory uploads=%s upload_names=%s cad_count=%s "
        "folder_counts=%s excluded_count=%s scan_error_count=%s",
        len(seen_uploads), accepted_upload_names, len(records),
        folder_counts, len(excluded), len(scan_errors),
    )
    return {
        "records": unique_records, "all_cad_count": len(records), "zip_stats": zip_stats,
        "folder_counts": folder_counts, "excluded": excluded, "duplicates": duplicates,
        "scan_errors": scan_errors, "scan_complete": not scan_errors,
        "upload_count": len(seen_uploads), "upload_names": accepted_upload_names,
    }


def _parse_precheck_candidates(candidate_records, background=False):
    """체크리스트 후보를 먼저 배치하고, 그 후보에만 DWG 파싱 안전 상한을 적용한다."""
    selected = candidate_records[:DWG_ZIP_PARSE_MAX_FILES]
    capped = len(candidate_records) > len(selected)
    if capped:
        logger.warning(
            "quantity_cad_precheck_parse_capped candidate_count=%s cap=%s",
            len(candidate_records), DWG_ZIP_PARSE_MAX_FILES,
        )
    if not selected:
        return {}, set(), capped

    buffer = io.BytesIO()
    synthetic_to_record = {}
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for index, record in enumerate(selected):
            synthetic_path = f"{index:04d}/{record['path'].lstrip('/')}"
            zf.writestr(synthetic_path, record["data"])
            synthetic_to_record[synthetic_path] = record
    try:
        parsed_raw = parse_dwg_from_zip(buffer.getvalue(), background=background)
    except Exception as exc:
        logger.warning("quantity_cad_precheck_content_parse_failed error=%s", str(exc)[:200])
        parsed_raw = {}

    parsed_by_digest = {}
    attempted = set()
    for synthetic_path, record in synthetic_to_record.items():
        attempted.add(record["content_sha256"])
        info = parsed_raw.get(synthetic_path)
        if info is None:
            info = {"error": "CAD 내용 파싱 결과를 찾지 못했습니다."}
        parsed_by_digest[record["content_sha256"]] = info
    return parsed_by_digest, attempted, capped


# A sheet-set file ("S-101~130 동 구조평면도.dwg") holds many drawings, so a drawing inside one is
# found by its title (the text drawn in its frame) even when no file is named for it. A few such
# files that no item's file name picked are opened too.
PRECHECK_SHEET_SET = re.compile(r"\d+\s*[~∼]\s*\d+|\d+\s*,\s*\d+")
PRECHECK_EXTRA_SHEET_SETS = 12
PRECHECK_TITLE_WORDS = re.compile(r"평면도|일람표|배근도|일반사항|설계개요|입면도|단면도|PLAN|SCHEDULE", re.I)
PRECHECK_TITLE_EXCLUDE = re.compile(r"참\s*조|참\s*고|REFER|SEE\s", re.I)


PRECHECK_AREA_WORDS = {"아파트", "주동", "단위세대", "동", "주차장"}


def _precheck_title_hit(item, parsed, records_by_digest):
    """(record, title) of a drawing title inside an opened file that names this item, else None.
    A title naming no area ("기둥 일람표") is the common one of the towers and the parking deck."""
    area_groups = [g for g in item.get("filename_all_groups", []) if set(g) <= PRECHECK_AREA_WORDS]
    loose = dict(item, filename_all_groups=[g for g in item.get("filename_all_groups", []) if g not in area_groups])
    for digest, info in parsed.items():
        record = records_by_digest.get(digest)
        if not record or not info or "error" in info or record["source_folder"] == "XRef":
            continue
        for row in info.get("source_texts") or []:
            title = re.sub(r"\s+", " ", str(row.get("text") or "")).strip()
            if len(title) > 60 or not PRECHECK_TITLE_WORDS.search(title) or PRECHECK_TITLE_EXCLUDE.search(title):
                continue
            names_area = any(word in title for word in PRECHECK_AREA_WORDS)
            if _cad_item_matches({"filename": title}, item if names_area else loose):
                return record, title
    return None


def _build_cad_precheck(uploaded_files):
    inventory = _collect_cad_precheck_inventory(uploaded_files)
    all_items = CAD_PRECHECK_STRUCTURAL_ITEMS + CAD_PRECHECK_ARCHITECTURAL_ITEMS
    candidates_by_key = {
        item["key"]: [record for record in inventory["records"] if _cad_item_matches(record, item)]
        for item in all_items
    }
    prioritized = []
    seen_digests = set()
    for item in all_items:
        for record in candidates_by_key[item["key"]]:
            digest = record["content_sha256"]
            if digest not in seen_digests:
                prioritized.append(record)
                seen_digests.add(digest)
    sheet_sets = [record for record in inventory["records"] if record["content_sha256"] not in seen_digests
                  and record["source_folder"] != "XRef" and PRECHECK_SHEET_SET.search(record["filename"])]
    for record in sheet_sets[:PRECHECK_EXTRA_SHEET_SETS]:
        prioritized.append(record)
        seen_digests.add(record["content_sha256"])
    parsed, attempted, parse_capped = _parse_precheck_candidates(prioritized)
    records_by_digest = {record["content_sha256"]: record for record in prioritized}

    def classify(item):
        candidates = candidates_by_key[item["key"]]
        files = [{
            "filename": record["filename"], "path": record["path"],
            "raw_path": record.get("raw_path", record["path"]),
            "decode_method": record.get("decode_method", "unchanged"),
            "upload_name": record["upload_name"], "source_folder": record["source_folder"],
            "duplicate_locations": record.get("duplicate_locations") or [],
        } for record in candidates]
        hit = None if candidates else _precheck_title_hit(item, parsed, records_by_digest)
        if hit:
            record, title = hit
            files = [{"filename": record["filename"], "path": record["path"], "raw_path": record.get("raw_path", record["path"]),
                      "decode_method": record.get("decode_method", "unchanged"), "upload_name": record["upload_name"],
                      "source_folder": record["source_folder"], "duplicate_locations": record.get("duplicate_locations") or [],
                      "title": title}]
            status, reason = "confirmed", f"'{record['filename']}' 파일 안에 '{title}' 도면이 있습니다."
        elif not candidates:
            status = "missing" if inventory["scan_complete"] else "scan_incomplete"
            reason = (
                "모든 업로드와 하위 폴더에서 파일명 후보를 찾지 못했습니다."
                if status == "missing" else "일부 업로드를 열거하지 못해 파일 없음으로 단정할 수 없습니다."
            )
        else:
            status = "candidate_unverified"
            primary_candidates = [
                record for record in candidates if record["source_folder"] != "XRef"
            ]
            reason = (
                "XRef에서 후보를 찾았지만 본 도면의 기본도면을 대신할 수 없어 확인이 필요합니다."
                if not primary_candidates
                else "파일은 찾았지만 실제 내용 확인이 필요합니다."
            )
            parsed_texts = []
            for record in primary_candidates:
                info = parsed.get(record["content_sha256"])
                if not info or "error" in info:
                    continue
                parsed_texts.extend(info.get("texts") or [])
            text_norm = _normalize_for_match(" ".join(parsed_texts))
            content_found = any(
                _normalize_for_match(word) in text_norm for word in item["content_any"]
            )
            components_found = all(
                any(_normalize_for_match(word) in text_norm for word in alternatives)
                for alternatives in item.get("content_components", [])
            )
            if content_found and components_found:
                status = "confirmed"
                reason = "파일명 후보와 CAD 본문을 확인했습니다."
        logger.info(
            "quantity_cad_precheck_item key=%s candidates=%s status=%s parse_results=%s",
            item["key"], [record["path"] for record in candidates], status,
            [
                "not_attempted" if record["content_sha256"] not in attempted
                else "failed" if "error" in parsed.get(record["content_sha256"], {})
                else "parsed"
                for record in candidates
            ],
        )
        return {
            "key": item["key"], "name": item["name"], "status": status,
            "reference": bool(item.get("reference")), "files": files, "reason": reason,
        }

    structural = [classify(item) for item in CAD_PRECHECK_STRUCTURAL_ITEMS]
    architectural = [classify(item) for item in CAD_PRECHECK_ARCHITECTURAL_ITEMS]
    final_statuses = [item["status"] for item in structural + architectural]
    final_status = (
        "scan_incomplete" if not inventory["scan_complete"]
        else "missing" if "missing" in final_statuses
        else "candidate_unverified" if "candidate_unverified" in final_statuses
        else "confirmed"
    )
    logger.info(
        "quantity_cad_precheck_complete final_status=%s parse_capped=%s",
        final_status, parse_capped,
    )
    return {
        "structural_checklist": structural,
        "architectural_checklist": architectural,
        "scan": {
            "complete": inventory["scan_complete"], "status": final_status,
            "upload_count": inventory["upload_count"], "upload_names": inventory["upload_names"],
            "zip_stats": inventory["zip_stats"], "cad_count": inventory["all_cad_count"],
            "folder_counts": inventory["folder_counts"], "excluded": inventory["excluded"],
            "duplicates": inventory["duplicates"], "errors": inventory["scan_errors"],
            "cad_files": [{
                "filename": record["filename"], "path": record["path"],
                "raw_path": record.get("raw_path", record["path"]),
                "decode_method": record.get("decode_method", "unchanged"),
                "upload_name": record["upload_name"], "source_folder": record["source_folder"],
                "duplicate_locations": record.get("duplicate_locations") or [],
            } for record in inventory["records"]],
            "parse_candidate_count": len(prioritized),
            "parse_limit": DWG_ZIP_PARSE_MAX_FILES, "parse_capped": parse_capped,
        },
    }


def _collect_request_cad_uploads(request):
    """신규 다중 필드와 기존 단일 필드를 합치되 동일 업로드 객체는 한 번만 반환한다."""
    uploaded_files = []
    seen_objects = set()
    for field in ("cad_files", "zip_file", "structural_zip", "architectural_zip", "cad_file"):
        for uploaded in request.FILES.getlist(field):
            if field in ("zip_file", "structural_zip", "cad_file"):
                setattr(uploaded, "_quantity_cad_role", "structural")
            elif field == "architectural_zip":
                setattr(uploaded, "_quantity_cad_role", "architectural")
            if id(uploaded) in seen_objects:
                continue
            seen_objects.add(id(uploaded))
            uploaded_files.append(uploaded)
    return uploaded_files


def _ordered_cad_records(records, checklist):
    ordered = []
    seen = set()
    for item in checklist:
        for record in records:
            digest = record["content_sha256"]
            if digest not in seen and _cad_item_matches(record, item):
                ordered.append(record)
                seen.add(digest)
    for record in records:
        digest = record["content_sha256"]
        if digest not in seen:
            ordered.append(record)
            seen.add(digest)
    return ordered


def _cad_records_to_zip(records):
    if not records:
        return None
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for index, record in enumerate(records):
            upload_dir = os.path.splitext(record["upload_name"])[0] or f"upload_{index}"
            member_path = f"{upload_dir}/{record['path'].lstrip('/')}"
            zf.writestr(member_path, record["data"])
    return buffer.getvalue()


def _merge_uploaded_cad_sets(uploaded_files):
    """여러 ZIP/DWG/DXF를 구조·건축 통합 ZIP으로 합친다.

    모든 경로를 먼저 열거한 뒤 체크리스트 후보를 ZIP 앞쪽에 배치하므로 실제 파서의
    60개 안전 상한이 적용돼도 기본도면 후보가 일반 참고도면 뒤에서 잘리지 않는다.
    """
    if not uploaded_files:
        return None, None, {"upload_count": 0, "cad_count": 0}
    inventory = _collect_cad_precheck_inventory(uploaded_files)
    structural_records = []
    architectural_records = []
    for record in inventory["records"]:
        name_norm = _normalize_for_match(record["filename"])
        is_structural = (
            record.get("upload_role") == "structural"
            or record["source_folder"] == "구조" or name_norm.startswith("S-")
            or any(_cad_item_matches(record, item) for item in CAD_PRECHECK_STRUCTURAL_ITEMS)
        )
        is_architectural = (
            record.get("upload_role") == "architectural"
            or record["source_folder"] == "건축" or name_norm.startswith("A-")
            or any(_cad_item_matches(record, item) for item in CAD_PRECHECK_ARCHITECTURAL_ITEMS)
        )
        if is_structural:
            structural_records.append(record)
        if is_architectural:
            architectural_records.append(record)
        if not is_structural and not is_architectural:
            # 기존 structural_zip/cad_file의 분류 불가능한 CAD도 조용히 버리지 않는다.
            structural_records.append(record)

    structural_records = _ordered_cad_records(
        structural_records, CAD_PRECHECK_STRUCTURAL_ITEMS,
    )
    architectural_records = _ordered_cad_records(
        architectural_records, CAD_PRECHECK_ARCHITECTURAL_ITEMS,
    )
    logger.info(
        "quantity_cad_merge_for_run uploads=%s total_cad=%s structural=%s architectural=%s "
        "scan_complete=%s",
        inventory["upload_count"], inventory["all_cad_count"],
        len(structural_records), len(architectural_records), inventory["scan_complete"],
    )
    return (
        _cad_records_to_zip(structural_records),
        _cad_records_to_zip(architectural_records),
        {
            "upload_count": inventory["upload_count"],
            "upload_names": inventory["upload_names"],
            "cad_count": inventory["all_cad_count"],
            "structural_count": len(structural_records),
            "architectural_count": len(architectural_records),
            "scan_complete": inventory["scan_complete"],
            "scan_errors": inventory["scan_errors"],
        },
    )


# ─────────────────────────────────────────────
#  API: CAD ZIP/DWG/DXF 기본도면 사전검토
# ─────────────────────────────────────────────
@require_POST
@_admin_only_json
def api_check_zip(request):
    uploaded_files = _collect_request_cad_uploads(request)
    if not uploaded_files:
        return JsonResponse({"error": "검토할 CAD ZIP/DWG/DXF 파일이 없습니다."}, status=400)

    logger.info(
        "quantity_cad_precheck_received upload_count=%s upload_names=%s",
        len(uploaded_files), [uploaded.name for uploaded in uploaded_files],
    )
    payload = _build_cad_precheck(uploaded_files)
    floor_job = request.POST.get("floor_views_job_id")
    floor_job = floor_job.strip() if isinstance(floor_job, str) else ""
    if floor_job:
        # The same upload feeds the floor-by-floor colored plans, so nothing is sent twice.
        payload["floor_views"] = _start_floor_views_job(request, floor_job[:200], uploaded_files)
    return JsonResponse(payload)


# ─────────────────────────────────────────────
#  층별 색칠 평면(업로드 단계 확인용): 평면도와 그 외부참조만 DXF로 바꾼 뒤, 별도의
#  낮은 우선순위 프로세스(core.quantity_floor_views)에서 재료별로 칠한다. AI는 쓰지 않는다.
# ─────────────────────────────────────────────
FLOOR_VIEWS_CONVERT_SECONDS = 300
# a 3-tower set with its parking deck took 894 s on the 2-CPU server (live check 2026-12-28)
FLOOR_VIEWS_RENDER_SECONDS = int(os.getenv("QUANTITY_FLOOR_RENDER_SECONDS", "1800"))
FLOOR_VIEWS_MIN_FREE_MB = 750


def _floor_view_inputs(uploaded_files):
    """(name, bytes) of the plan sheets, possible xrefs, section sheets, the other structural sheets
    (schedules, slab and wall bars: the CAD-only takeoff reads them) and the architectural window
    and finish schedules among the uploads (ZIPs unpacked)."""
    from . import quantity_floor_views
    from .quantity_arch_finish_schedule import is_finish_schedule_file
    found, names, maybe = [], set(), set()

    def keep(name, data):
        name = unicodedata.normalize("NFC", os.path.basename(name or ""))
        if not name.lower().endswith((".dwg", ".dxf")) or not data:
            return
        if not (quantity_floor_views.is_plan_file(name) or quantity_floor_views.is_reference_file(name)
                or quantity_floor_views.is_level_file(name) or quantity_floor_views._is_structural_file(name)
                or quantity_floor_views.is_opening_schedule_file(name) or is_finish_schedule_file(name)):
            if not quantity_floor_views.may_hold_plans(name):
                return
            maybe.add(name)
        base, ext, n = name[:-4], name[-4:], 2
        while name in names:
            name, n = f"{base} ({n}){ext}", n + 1
        names.add(name)
        found.append((name, data))

    for uploaded in uploaded_files:
        try:
            uploaded.seek(0)
        except Exception:
            pass
        data = uploaded.read()
        if (uploaded.name or "").lower().endswith(".zip"):
            try:
                archive = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile:
                continue
            for info in archive.infolist():
                member = _decode_zip_member_name(info)["decoded_name"].replace("\\", "/")
                if _is_macos_zip_metadata(member) or info.is_dir():
                    continue
                if member.lower().endswith((".dwg", ".dxf")):
                    keep(member, archive.read(info))
        else:
            keep(uploaded.name, data)
    if maybe:  # sets named only by their building: kept when they are to be opened and asked
        _named, asked = quantity_floor_views.plan_files([name for name, _data in found])
        found = [(name, data) for name, data in found if name not in maybe or name in asked]
    return found


def _start_floor_views_job(request, job_id, uploaded_files):
    from . import quantity_floor_views
    try:
        inputs = _floor_view_inputs(uploaded_files)
    except Exception as exc:
        logger.warning("quantity_floor_views_inputs_failed error=%s", str(exc)[:200])
        return {"started": False, "reason": "평면도 파일을 읽지 못했어요."}
    named, asked = quantity_floor_views.plan_files([name for name, _data in inputs])
    plans = named + asked
    if not plans:
        return {"started": False, "reason": "평면도 캐드 파일을 찾지 못했어요."}
    digest = hashlib.sha256("\n".join(sorted(
        f"{name}:{_sha256_bytes(data)}" for name, data in inputs)).encode("utf-8")).hexdigest()
    status = _quantity_state().begin_job(job_id, request.user.pk, "api_quantity_floor_views", digest)
    if status == "duplicate":
        return {"started": True, "job_id": job_id, "plans": len(plans)}
    if status != "new":
        return {"started": False, "reason": "이 작업 ID는 쓸 수 없어요. 새로 시작해 주세요."}
    _progress_set(job_id, "queued", 0, 1, "평면도를 준비하고 있어요")
    threading.Thread(target=_run_floor_views_job, args=(job_id, inputs), daemon=True).start()
    return {"started": True, "job_id": job_id, "plans": len(plans)}


def _wait_for_free_memory(minimum_mb=FLOOR_VIEWS_MIN_FREE_MB, timeout=180):
    """On Linux, wait (up to `timeout` s) until MemAvailable reaches `minimum_mb`."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            with open("/proc/meminfo", encoding="ascii") as handle:
                available = next(int(line.split()[1]) // 1024 for line in handle if line.startswith("MemAvailable:"))
        except (OSError, StopIteration, ValueError):
            return True
        if available >= minimum_mb:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(5)


FLOOR_CACHE_SECONDS = 24 * 60 * 60


def _quantity_dir():
    state = getattr(settings, "QUANTITY_STATE_DB", None)
    return os.path.dirname(state) if state else os.path.join(str(settings.BASE_DIR), "var", "quantity")


def _brain():
    from .quantity_brain import Brain
    return Brain(os.path.join(_quantity_dir(), "brain.sqlite3"))


def _floor_cache_dir(job_id):
    return os.path.join(_quantity_dir(), "floor_cache", hashlib.sha256(job_id.encode("utf-8")).hexdigest()[:24])


def _prune_floor_cache():
    root = os.path.join(_quantity_dir(), "floor_cache")
    if not os.path.isdir(root):
        return
    cutoff = time.time() - FLOOR_CACHE_SECONDS
    for name in os.listdir(root):
        path = os.path.join(root, name)
        try:
            if os.path.getmtime(path) < cutoff:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            continue


def _keep_floor_inputs(job_id, manifest, plans, level_names):
    """Keep the converted drawings for a day, so a corrected reading can run again without uploads."""
    import gzip
    cache = _floor_cache_dir(job_id)
    os.makedirs(cache, exist_ok=True)
    stored = []
    for index, entry in enumerate(manifest):
        target = os.path.join(cache, f"{index:03d}.dxf.gz")
        with open(entry["dxf"], "rb") as source, gzip.open(target, "wb", compresslevel=3) as packed:
            shutil.copyfileobj(source, packed)
        stored.append(dict(entry, dxf=os.path.basename(target)))
    with open(os.path.join(cache, "manifest.json"), "w", encoding="utf-8") as handle:
        json.dump({"files": stored, "plans": plans, "levels": level_names}, handle, ensure_ascii=False)


# a small server reads a 20-sheet schedule DWG in minutes: the whole reading is bounded, and so is
# one drawing, so a huge report cannot take the time of the schedules
CAD_LINKS_TIME_BUDGET_SECONDS = int(os.getenv("QUANTITY_CAD_LINKS_SECONDS", "900"))
CAD_LINKS_FILE_SECONDS = int(os.getenv("QUANTITY_CAD_LINKS_FILE_SECONDS", "300"))
# what a structural sheet gives the schedule reading, best first: member schedules, then bar
# drawings and details, then plans; drawing lists and design reports hold no member sizes
LINKS_ORDER = (re.compile(r"일람표|SCHEDULE", re.I), re.compile(r"배근도|상세도|DETAIL", re.I),
               re.compile(r"평면도|PLAN", re.I))
LINKS_LAST = re.compile(r"도면\s*목록|목록표|계획서|계산서|DRAWING\s*LIST|INDEX", re.I)


def _links_order(files, opened):
    """The structural files in the order the schedule reading takes them: those already converted
    for the floor pictures (no cost), the member schedules, bar drawings and details, plans, the
    rest, and last the drawing lists and design reports (any office's names, by their words)."""
    def rank(item):
        name = unicodedata.normalize("NFC", os.path.basename(item["name"]))
        if item["name"] in opened:
            return 0
        if LINKS_LAST.search(name):
            return 9
        return next((1 + i for i, pattern in enumerate(LINKS_ORDER) if pattern.search(name)), 5)
    return sorted(files, key=rank)


def _cad_member_links(job_id, files, manifest, reading=None):
    """The schedules linked to the plan marks, read from the structural CAD alone (no AI): the
    same reading the AI run attaches, here for the CAD-only path. Plans already opened for the
    pictures are not converted again; the time is bounded and a file that fails is left out."""
    from . import quantity_floor_views as fv
    opened = {entry["name"]: entry for entry in manifest}
    structural = _links_order([f for f in files if fv._is_structural_file(f["name"])], opened)
    if not structural:
        return None
    _wait_for_free_memory()  # read in this process, one drawing at a time
    deadline = time.monotonic() + CAD_LINKS_TIME_BUDGET_SECONDS
    dwg_data, evidence, seen = {}, {}, set()
    for index, item in enumerate(structural):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            logger.warning("quantity_cad_links_time_budget job=%s read=%s of=%s left=%s", job_id[:16], len(dwg_data),
                           len(structural), [f["name"][:40] for f in structural[index:index + 8]])
            if reading is not None:
                reading["links_skipped"] = [f["name"] for f in structural[index:]][:100]
            break
        _progress_set(job_id, "schedules", index, len(structural) + 1, f"일람표 읽는 중 ({index + 1}/{len(structural)})")
        try:
            with open(item["path"], "rb") as handle:
                identity = {"source_member_sha": _sha256_bytes(handle.read()), "normalized_member_path": item["name"]}
            if identity["source_member_sha"] in seen:  # the same sheet uploaded from two folders
                continue
            seen.add(identity["source_member_sha"])
            if item["name"] in opened:
                doc = fv._read(opened[item["name"]])  # the converted text is UTF-8 whatever code page its header names
            elif item["path"].lower().endswith(".dxf"):
                doc = ezdxf.readfile(item["path"])
            else:
                text, _metadata = _cbl_free_dwg_to_dxf_text_v1(item["path"], timeout=min(remaining, CAD_LINKS_FILE_SECONDS),
                                                                wait=remaining, background=True)
                doc = ezdxf.read(io.StringIO(text))
            dwg_data[item["name"]] = dict(_extract_dxf_quantities(doc), **identity)
            evidence[item["name"]] = quantity_sheet_identity.extract_sheet_evidence(doc, decode=_cad_text, source_member_sha=identity["source_member_sha"])
            if reading is not None and (evidence[item["name"]].get("ole_tables") or {}).get("unread"):
                reading.setdefault("ole_unread", []).append({"name": item["name"],
                                                             "count": evidence[item["name"]]["ole_tables"]["unread"]})
        except Exception as exc:
            logger.warning("quantity_cad_links_file_failed job=%s file=%s error=%s", job_id[:16], item["name"][:60], str(exc)[:160])
            if reading is not None:
                reading["links_failed"].append(item["name"])
        finally:
            doc = None
    if not dwg_data:
        return None
    # the title-block form tells where each sheet's number, title and edges are; without it a sheet
    # set inserting the form at another size loses its frames, and the marks on its plans with them
    for entry in manifest:
        if entry["name"] in evidence or not fv.is_form_key(fv.reference_key(entry["name"])):
            continue
        try:
            form = quantity_sheet_identity.extract_sheet_evidence(fv._read(entry), decode=_cad_text)
            evidence[entry["name"]] = dict(form, inserts=[])  # only its title-block template is used
        except Exception as exc:
            logger.warning("quantity_cad_links_form_failed job=%s file=%s error=%s", job_id[:16], entry["name"][:60], str(exc)[:160])
    try:
        quantity_sheet_identity.attach_sheet_identity(dwg_data, evidence)
        return quantity_member_links.build_member_links(dwg_data)
    except Exception as exc:
        logger.warning("quantity_cad_links_failed job=%s error=%s", job_id[:16], str(exc)[:200])
        return None


def _cad_opening_schedule(job_id, files, manifest, reading=None, inside=()):
    """The window and door schedule (창호일람표) read from the architectural CAD (no AI): each type's
    size and count, for the architectural takeoff. Bounded in time like the structural schedules.
    ``inside``: files whose sheets hold such a schedule though their names do not say so."""
    from . import quantity_arch_schedule
    from . import quantity_floor_views as fv
    read = _read_arch_sheets(job_id, [f for f in files if fv.is_opening_schedule_file(f["name"]) or f["name"] in inside], manifest, "창호일람표",
                             quantity_arch_schedule.read_opening_schedule, reading)
    merged = quantity_arch_schedule.merge(read)
    return merged if merged["types"] else None


def _cad_finish_schedule(job_id, files, manifest, reading=None, inside=()):
    """The finish schedule (실내재료마감표) read from the architectural CAD (no AI): each room's
    finishes and ceiling height, for the finishes of the architectural takeoff."""
    from . import quantity_arch_finish_schedule as fs
    read = _read_arch_sheets(job_id, [f for f in files if fs.is_finish_schedule_file(f["name"]) or f["name"] in inside], manifest, "마감표",
                             fs.read_finish_schedule, reading)
    merged = fs.merge(read)
    return merged if merged["rooms"] else None


def _read_arch_sheets(job_id, sheets, manifest, label, reader, reading=None):
    """[reader(texts, sheet name)] of architectural schedule sheets, read one at a time within the
    schedules' time budget (a sheet that fails is left out, and kept in ``reading`` to tell the person)."""
    from . import quantity_arch_schedule
    from . import quantity_floor_views as fv
    if not sheets:
        return []
    opened = {entry["name"]: entry for entry in manifest}
    deadline = time.monotonic() + CAD_LINKS_TIME_BUDGET_SECONDS
    read = []
    for index, item in enumerate(sheets):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            if reading is not None:
                reading["arch_skipped"] += [{"name": f["name"], "label": label} for f in sheets[index:]][:50]
            break
        _progress_set(job_id, "schedules", index, len(sheets) + 1, f"{label} 읽는 중 ({index + 1}/{len(sheets)})")
        try:
            if item["name"] in opened:
                doc = fv._read(opened[item["name"]])  # the converted text is UTF-8 whatever code page its header names
            elif item["path"].lower().endswith(".dxf"):
                doc = ezdxf.readfile(item["path"])
            else:
                text, _metadata = _cbl_free_dwg_to_dxf_text_v1(item["path"], timeout=min(remaining, CAD_LINKS_FILE_SECONDS),
                                                                wait=remaining, background=True)
                doc = ezdxf.read(io.StringIO(text))
            sheet = os.path.splitext(item["name"])[0]
            read.append(reader(quantity_arch_schedule.drawing_texts(doc, decode=_cad_text), sheet))
        except Exception as exc:
            logger.warning("quantity_arch_schedule_file_failed job=%s file=%s error=%s", job_id[:16], item["name"][:60], str(exc)[:160])
            if reading is not None:
                reading["arch_failed"].append({"name": item["name"], "label": label})
        finally:
            doc = None
    return read


def _floor_openings(floor_job):
    """The window and door schedule read with a floor job (None without one)."""
    return _quantity_state().get("floor_openings", floor_job) or None


def _excavation_answer(body):
    """The excavation method the person chose at the start (오픈컷 / CIP등 흙막이공사 / their own words)."""
    value = (body or {}).get("excavation")
    return value.strip()[:60] if isinstance(value, str) else None


def _floor_finishes(floor_job):
    """The finish schedule read with a floor job (None without one)."""
    return _quantity_state().get("floor_finishes", floor_job) or None


def _opening_heights(floor_job, result):
    """The outer openings' heights per storey from the window and door schedule (empty without one)."""
    from . import quantity_arch_takeoff
    schedule = _floor_openings(floor_job)
    if not schedule:
        return {}
    floor_views = ((result or {}).get("results") or {}).get("floor_views") or {}
    try:
        return quantity_arch_takeoff.opening_heights(floor_views.get("views") or [], floor_views.get("model") or {}, schedule)
    except Exception:
        logger.exception("quantity_opening_heights_failed job=%s", floor_job[:16])
        return {}


def _floor_links(floor_job):
    """The CAD schedule links read with a floor job (None when there were no structural files)."""
    return (_quantity_state().get("floor_links", floor_job) or {}).get("links")


def _render_floor_views(job_id, work, manifest):
    """Run the colored plans + 3D model + layer reading in a low-priority process; store the result."""
    try:
        brain = _brain()
        manifest["knowledge"] = brain.knowledge(exclude_job=job_id)  # what every other job taught
        manifest["corrections"] = brain.corrections(job_id)         # this job's own answers
    except Exception as exc:
        logger.warning("quantity_brain_read_failed error=%s", str(exc)[:200])
        manifest["knowledge"], manifest["corrections"] = {}, {}
    try:
        manifest["lines"] = _floor_lines(job_id)  # lines people erased or brought back, per plan
    except Exception as exc:
        logger.warning("quantity_floor_lines_read_failed job=%s error=%s", job_id[:16], str(exc)[:200])
    _progress_set(job_id, "render", 1, 2, "층별로 색을 칠하고 있어요")
    _wait_for_free_memory()
    manifest_path = os.path.join(work, "manifest.json")
    out_path = os.path.join(work, "floor_views.json")
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False)
    command = [sys.executable, "-m", "core.quantity_floor_views", manifest_path, out_path]
    if shutil.which("nice"):
        command = ["nice", "-n", "15"] + command
    try:
        run = subprocess.run(command, cwd=str(settings.BASE_DIR), timeout=FLOOR_VIEWS_RENDER_SECONDS,
                             capture_output=True)
    except subprocess.TimeoutExpired:
        # a big project: keep what was read in time (structural plans go first)
        partial = out_path + ".partial"
        if not os.path.exists(partial):
            raise
        with open(partial, encoding="utf-8") as handle:
            result = json.load(handle)
        _result_set(job_id, {"ok": True, "results": {"floor_views": result}})
        logger.warning("quantity_floor_views_partial job=%s views=%s", job_id[:16], len(result.get("views") or []))
        return
    if run.returncode != 0 or not os.path.exists(out_path):
        logger.warning("quantity_floor_views_render_failed code=%s stderr=%s", run.returncode,
                       run.stderr.decode("utf-8", errors="replace")[-500:])
        _result_set(job_id, {"ok": False, "error": "평면도를 칠하지 못했어요."})
        return
    with open(out_path, encoding="utf-8") as handle:
        result = json.load(handle)
    _result_set(job_id, {"ok": True, "results": {"floor_views": result}})


def _run_floor_views_job(job_id, inputs):
    from . import quantity_floor_views as fv
    try:
        _prune_floor_cache()
        with tempfile.TemporaryDirectory(prefix="cbl_qty_fv_") as work:
            files = []
            for index, (name, data) in enumerate(inputs):
                path = os.path.join(work, f"{index:03d}{os.path.splitext(name)[1].lower()}")
                with open(path, "wb") as handle:
                    handle.write(data)
                files.append({"name": name, "path": path})
            inputs = None  # the bytes live on disk from here on
            named, asked = fv.plan_files([f["name"] for f in files])
            plans = [f for f in files if f["name"] in named or f["name"] in asked]
            level_files = [f for f in files if fv.is_level_file(f["name"]) and f not in plans]
            refs = {fv.reference_key(f["name"]): f for f in files
                    if fv.is_reference_file(f["name"]) and f not in plans}
            manifest, needed, level_names, not_plans = [], set(), [], set()
            holding = {"openings": set(), "finish": set()}  # schedules kept inside a building's one drawing set
            reading = {"convert_failed": [], "links_failed": [], "links_skipped": [], "arch_failed": [], "arch_skipped": []}

            def to_dxf(item):
                if item["path"].endswith(".dxf"):
                    with open(item["path"], "rb") as handle:
                        text = handle.read().decode("utf-8", errors="ignore")
                    return {"name": item["name"], "dxf": item["path"], "raw": True}, text
                text, _metadata = _cbl_free_dwg_to_dxf_text_v1(
                    item["path"], timeout=FLOOR_VIEWS_CONVERT_SECONDS, wait=FLOOR_VIEWS_CONVERT_SECONDS, background=True)
                out = item["path"] + ".dxf"
                with open(out, "w", encoding="utf-8") as handle:
                    handle.write(text)
                return {"name": item["name"], "dxf": out, "raw": False}, text

            for index, item in enumerate(plans):
                _progress_set(job_id, "convert", index, len(plans) + 1, f"평면도 여는 중 ({index + 1}/{len(plans)})")
                try:
                    entry, text = to_dxf(item)
                except Exception as exc:
                    logger.warning("quantity_floor_views_convert_failed file=%s error=%s", item["name"], str(exc)[:200])
                    reading["convert_failed"].append({"name": item["name"], "kind": "plan"})
                    continue
                if item["name"] in asked:  # named only by its building: its sheet titles say what it holds
                    kinds = fv.sheet_kinds(text)
                    for kind in kinds & set(holding):
                        holding[kind].add(item["name"])
                    if "plan" not in kinds and "level" not in kinds:
                        not_plans.add(item["name"])
                        continue
                    if "level" in kinds:
                        level_names.append(item["name"])
                    if "plan" not in kinds:
                        not_plans.add(item["name"])
                manifest.append(entry)
                needed |= fv.referenced_files(text)
            plans = [f for f in plans if f["name"] not in not_plans]
            needed |= {key for key in refs if fv.is_form_key(key)}
            for key in sorted(needed):
                if key not in refs:
                    continue
                _progress_set(job_id, "convert", len(plans), len(plans) + 1, "외부참조 도면 여는 중")
                try:
                    entry, _text = to_dxf(refs[key])
                except Exception as exc:
                    logger.warning("quantity_floor_views_convert_failed file=%s error=%s", key, str(exc)[:200])
                    reading["convert_failed"].append({"name": refs[key]["name"], "kind": "xref"})
                    continue
                manifest.append(entry)
            for item in level_files:
                _progress_set(job_id, "convert", len(plans), len(plans) + 1, "단면도에서 층고 읽는 중")
                try:
                    entry, _text = to_dxf(item)
                except Exception as exc:
                    logger.warning("quantity_floor_views_convert_failed file=%s error=%s", item["name"], str(exc)[:200])
                    reading["convert_failed"].append({"name": item["name"], "kind": "level"})
                    continue
                manifest.append(entry)
                level_names.append(item["name"])
            if not plans:  # every file opened to be asked, and none of them draws a floor plan
                _result_set(job_id, {"ok": False, "error": "올린 도면에서 평면도를 찾지 못했어요. 도면 제목에 "
                                                         "'평면도'가 적힌 도면을 함께 올려 주세요."})
                return
            if not any(entry["name"] in {p["name"] for p in plans} for entry in manifest):
                _result_set(job_id, {"ok": False, "error": "평면도 캐드 파일을 열지 못했어요. AutoCAD에서 DWG 2018 형식으로 "
                                                         "다시 저장(또는 DXF로 내보내기)해 올려 주세요."})
                return
            plan_names = [p["name"] for p in plans]
            try:
                _keep_floor_inputs(job_id, manifest, plan_names, level_names)
            except Exception as exc:  # a re-run is a convenience; the reading itself goes on
                logger.warning("quantity_floor_views_cache_failed job=%s error=%s", job_id[:16], str(exc)[:200])
            try:
                links = _cad_member_links(job_id, files, manifest, reading)
                if links:
                    _quantity_state().put("floor_links", job_id, {"links": links}, ttl=_RESULT_TTL_SEC)
            except Exception as exc:  # the pictures and the 3D do not depend on the schedules
                logger.warning("quantity_cad_links_failed job=%s error=%s", job_id[:16], str(exc)[:200])
            try:
                openings = _cad_opening_schedule(job_id, files, manifest, reading, holding["openings"])
                if openings:
                    _quantity_state().put("floor_openings", job_id, openings, ttl=_RESULT_TTL_SEC)
            except Exception as exc:  # the architectural takeoff goes on with the block widths
                logger.warning("quantity_opening_schedule_failed job=%s error=%s", job_id[:16], str(exc)[:200])
            try:
                finishes = _cad_finish_schedule(job_id, files, manifest, reading, holding["finish"])
                if finishes:
                    _quantity_state().put("floor_finishes", job_id, finishes, ttl=_RESULT_TTL_SEC)
            except Exception as exc:  # the finishes go on by the room names
                logger.warning("quantity_finish_schedule_failed job=%s error=%s", job_id[:16], str(exc)[:200])
            # what could not be read, told to the person with the results (quantity_feedback)
            _quantity_state().put("floor_reading", job_id, reading, ttl=_RESULT_TTL_SEC)
            _render_floor_views(job_id, work, {"files": manifest, "plans": plan_names, "levels": level_names})
    except subprocess.TimeoutExpired:
        _result_set(job_id, {"ok": False, "error": "평면도를 칠하는 데 시간이 너무 오래 걸려 멈췄어요."})
    except Exception as exc:
        logger.exception("quantity_floor_views_failed job=%s", job_id)
        _result_set(job_id, {"ok": False, "error": "평면도를 칠하지 못했어요: " + str(exc)[:160]})
    finally:
        _progress_clear(job_id)


def _rerun_floor_views_job(job_id):
    """Read the kept drawings again (after the reading of their layers was corrected)."""
    import gzip
    try:
        cache = _floor_cache_dir(job_id)
        with open(os.path.join(cache, "manifest.json"), encoding="utf-8") as handle:
            kept = json.load(handle)
        with tempfile.TemporaryDirectory(prefix="cbl_qty_fv_") as work:
            files = []
            for entry in kept["files"]:
                target = os.path.join(work, entry["dxf"][:-3])
                with gzip.open(os.path.join(cache, entry["dxf"]), "rb") as packed, open(target, "wb") as out:
                    shutil.copyfileobj(packed, out)
                files.append(dict(entry, dxf=target))
            os.utime(cache)  # kept for another day from now
            _render_floor_views(job_id, work, {"files": files, "plans": kept.get("plans") or [],
                                               "levels": kept.get("levels") or []})
    except subprocess.TimeoutExpired:
        _result_set(job_id, {"ok": False, "error": "평면도를 다시 읽는 데 시간이 너무 오래 걸려 멈췄어요."})
    except Exception as exc:
        logger.exception("quantity_floor_views_rerun_failed job=%s", job_id)
        _result_set(job_id, {"ok": False, "error": "평면도를 다시 읽지 못했어요: " + str(exc)[:160]})
    finally:
        _progress_clear(job_id)


DRAWING_PROFILE_MAX_LAYERS = 400


@require_POST
@_admin_only_json
def api_quantity_drawing_profile(request):
    """Keep how a drawing's layers should be read (the user confirmed or corrected it), and
    optionally read the kept drawings again with it.

    Body (JSON): {"floor_job_id", "layers": {layer: role or null}, "corrected": bool, "rerun": bool}.
    Only the owner of the floor job may teach from it."""
    from . import quantity_layer_roles as roles
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    floor_job = body.get("floor_job_id")
    floor_job = floor_job.strip()[:200] if isinstance(floor_job, str) else ""
    job = _quantity_state().get("job", floor_job) if floor_job else None
    if not job or job.get("owner") != str(request.user.pk) or job.get("operation") != "api_quantity_floor_views":
        return JsonResponse({"error": "층별 확인 작업을 찾을 수 없어요."}, status=404)
    layers = body.get("layers")
    if not isinstance(layers, dict) or not layers:
        return JsonResponse({"error": "레이어 정보가 없어요."}, status=400)
    clean = {}
    for name, role in list(layers.items())[:DRAWING_PROFILE_MAX_LAYERS]:
        if isinstance(name, str) and name.strip():
            clean[roles.base_name(name)[:200]] = role if role in roles.ROLES else None
    try:
        kept = _brain().learn(clean, owner=request.user.pk, job=floor_job, kind="correct" if body.get("corrected") else "confirm")
    except Exception:
        logger.exception("quantity_brain_learn_failed job=%s", floor_job[:16])
        return JsonResponse({"error": "배운 내용을 저장하지 못했어요."}, status=500)
    rerun = bool(body.get("rerun"))
    if rerun:
        if not os.path.exists(os.path.join(_floor_cache_dir(floor_job), "manifest.json")):
            return JsonResponse({"ok": True, "learned": kept, "rerun": False,
                                 "error": "보관된 도면이 없어(하루 지남) 다시 읽으려면 업로드를 다시 해 주세요."})
        _quantity_state().pop("result", floor_job)
        _progress_set(floor_job, "queued", 0, 1, "고친 내용으로 다시 읽는 중")
        threading.Thread(target=_rerun_floor_views_job, args=(floor_job,), daemon=True).start()
    return JsonResponse({"ok": True, "learned": kept, "rerun": rerun})


FLOOR_TAKEOFF_MAX_BODY = 8 * 1024 * 1024


FLOOR_EDITS_MAX_BODY = 2 * 1024 * 1024


@require_POST
@_admin_only_json
def api_quantity_floor_rebar(request):
    """층별 철근(N층 기준): 층별 수량과 같은 규칙으로 일람표 배근을 CAD 길이·면적에 깐다. AI는 쓰지 않는다.

    Body (JSON): {"floor_job_id", "member_links"(선택), "general_spec"(선택: 강종·이음/정착 표)}."""
    from . import quantity_brain, quantity_floor_rebar, quantity_floor_takeoff
    if len(request.body or b"") > FLOOR_TAKEOFF_MAX_BODY:
        return JsonResponse({"error": "요청이 너무 커요."}, status=413)
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    floor_job = body.get("floor_job_id")
    floor_job = floor_job.strip()[:200] if isinstance(floor_job, str) else ""
    job = _quantity_state().get("job", floor_job) if floor_job else None
    if not job or job.get("owner") != str(request.user.pk) or job.get("operation") != "api_quantity_floor_views":
        return JsonResponse({"error": "층별 확인 작업을 찾을 수 없어요."}, status=404)
    result = _result_get(floor_job) or {}
    model = _floor_model(floor_job, result)
    if not result.get("ok") or not model.get("buildings"):
        return JsonResponse({"error": "층별 확인 결과에 구조 평면이 없어요."}, status=409)
    links = body.get("member_links")
    links = links if isinstance(links, dict) and links.get("marks") else _floor_links(floor_job)
    spec = body.get("general_spec") if isinstance(body.get("general_spec"), dict) else None
    edits = _floor_edits(floor_job)
    foundations = _floor_foundations(floor_job, body)
    try:
        learned, overrides = _learned_values(floor_job), _floor_overrides(floor_job, body)
        takeoff = quantity_floor_takeoff.build_takeoff(model, links, edits=edits, foundations=foundations,
                                                       learned=learned, overrides=overrides,
                                                       opening_heights=_opening_heights(floor_job, result),
                                                       excavation=_excavation_answer(body))
        extras = body.get("extras") if isinstance(body.get("extras"), dict) else None
        rebar = quantity_floor_rebar.build_rebar(model, links, takeoff, general_spec=spec, edits=edits, extras=extras,
                                                 overrides=overrides, learned=learned)
        rebar["review_notes"] = quantity_brain.review_notes("rebar")
    except Exception:
        logger.exception("quantity_floor_rebar_failed job=%s", floor_job[:16])
        return JsonResponse({"error": "층별 철근을 계산하지 못했어요."}, status=500)
    rebar["feedback"] = _floor_feedback(floor_job, result, links, takeoff, rebar, owner=request.user.pk)
    return JsonResponse({"ok": True, "rebar": rebar})


def _floor_edits(floor_job):
    return (_quantity_state().get("floor_edits", floor_job) or {}).get("edits") or []


def _floor_feedback(floor_job, result, links=None, takeoff=None, rebar=None, arch=None, part="structure", owner=None):
    """담당자 확인: what this job could not do, for the person (quantity_feedback.collect), with the
    items they already marked 확인했어요. The list, without file names, is kept per job for staff
    (the learning page). Never costs the results: a failure here is logged and gives an empty list."""
    from . import quantity_feedback
    try:
        kept = _quantity_state().get("floor_edits", floor_job) or {}
        checked = quantity_feedback.clean_checked(kept.get("checked"))
        floor_views = ((result or {}).get("results") or {}).get("floor_views") or {}
        if part == "arch":
            items = quantity_feedback.rank(quantity_feedback.arch_items(arch), checked)
        else:
            items = quantity_feedback.collect(_quantity_state().get("floor_reading", floor_job) or {}, floor_views, links,
                                              takeoff, rebar, arch, checked)
    except Exception:
        logger.exception("quantity_feedback_failed job=%s", floor_job[:16])
        return []
    try:
        _brain().note_gaps(floor_job, part, quantity_feedback.summary(items), owner=owner)
    except Exception as exc:
        logger.warning("quantity_feedback_note_failed job=%s error=%s", floor_job[:16], str(exc)[:200])
    return items


def _floor_storey_heights(floor_job):
    from .quantity_review import clean_storey_heights
    return clean_storey_heights((_quantity_state().get("floor_edits", floor_job) or {}).get("storey_heights") or {})


def _floor_model(floor_job, result=None):
    """The floor job's 3D model with the storey heights people set on the review page."""
    from .quantity_review import apply_storey_heights
    result = result if result is not None else (_result_get(floor_job) or {})
    model = ((result.get("results") or {}).get("floor_views") or {}).get("model") or {}
    return apply_storey_heights(model, _floor_storey_heights(floor_job)) if model else model


def _learn_foundations(floor_job, foundations, owner):
    """Foundation thickness people entered, kept for every drawing (tower and parking deck apart)."""
    model = (((_result_get(floor_job) or {}).get("results") or {}).get("floor_views") or {}).get("model") or {}
    from .quantity_floor_takeoff import small_building

    def lowest_area(building):
        index = ((building.get("levels") or [{}])[0] or {}).get("plan")
        plans = building.get("plans") or []
        return float((plans[index] if isinstance(index, int) and index < len(plans) else {}).get("hull_area") or 0)
    kinds = {b.get("name"): ("parking" if b.get("name") == "지하주차장" or not any((l.get("key") or "").isdigit() for l in b.get("levels") or [])
                             else "tower") for b in model.get("buildings") or []
             if not (lowest_area(b) and small_building(b.get("levels"), lowest_area(b)))}  # a guard house says nothing of a tower's mat
    try:
        brain = _brain()
        for name, thickness in foundations.items():
            if name in kinds:
                brain.learn_value(f"foundation:{kinds[name]}", thickness, owner=owner, job=floor_job)
    except Exception:
        logger.exception("quantity_brain_value_failed job=%s", floor_job[:16])


def _floor_overrides(floor_job, body=None):
    """Values a person set in place of an assumption (quantity_assumed.EDITABLE): the request's,
    else the ones kept with the floor job."""
    from .quantity_assumed import clean_overrides
    given = (body or {}).get("overrides")
    if not isinstance(given, dict):
        given = (_quantity_state().get("floor_edits", floor_job) or {}).get("overrides") or {}
    return clean_overrides(given)


def _learn_overrides(floor_job, overrides, owner, before=None):
    """Every value people set in place of an assumption is kept as an answer (only the ones that
    changed since the last save): numbers (slab thickness, beam depth, ...) give other jobs their
    median, choices (grade, bar texts, ...) are used once enough jobs agree (quantity_assumed)."""
    from .quantity_assumed import EDITABLE
    before = before or {}
    try:
        brain = _brain()
        for key, value in overrides.items():
            if key not in EDITABLE or before.get(key) == value:
                continue
            if EDITABLE[key]["kind"] == "number":
                brain.learn_value("override:" + key, value, owner=owner, job=floor_job)
            else:
                brain.learn_choice("override:" + key, value, owner=owner, job=floor_job)
    except Exception:
        logger.exception("quantity_brain_override_failed job=%s", floor_job[:16])


def _learned_values(floor_job):
    """What every other job taught, for the takeoff: numbers' medians and the choices enough jobs agree on."""
    from .quantity_brain import trusted_choices
    try:
        known = _brain().knowledge(exclude_job=floor_job)
        return dict(known.get("values") or {}, **trusted_choices(known))
    except Exception:
        return {}


def _floor_foundations(floor_job, body=None):
    """Foundation thickness (m) per building a person gave: the request's, else the kept ones."""
    given = (body or {}).get("foundations")
    if not isinstance(given, dict):
        given = (_quantity_state().get("floor_edits", floor_job) or {}).get("foundations") or {}
    clean = {}
    for name, value in list(given.items())[:200]:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if isinstance(name, str) and 0.1 <= number <= 5.0:
            clean[name[:100]] = round(number, 3)
    return clean


FLOOR_LINES_MAX_PER_PLAN = 20000


def _clean_floor_lines(lines):
    """{plan id: {"erase": [[x0, y0, x1, y1] m], "keep": [...]}}: people's erased lines and the
    left-out lines they brought back, per plan frame (sheet metres, as the pictures give them)."""
    out = {}
    if not isinstance(lines, dict):
        return out
    for plan, item in list(lines.items())[:2000]:
        if not isinstance(plan, str) or not plan.strip() or not isinstance(item, dict):
            continue
        clean = {}
        for key in ("erase", "keep"):
            segs = []
            for seg in (item.get(key) or [])[:FLOOR_LINES_MAX_PER_PLAN]:
                if not isinstance(seg, (list, tuple)) or len(seg) != 4:
                    continue
                try:
                    values = [round(float(v), 3) for v in seg]
                except (TypeError, ValueError):
                    continue
                if all(math.isfinite(v) and abs(v) < 1e5 for v in values) and (values[0], values[1]) != (values[2], values[3]):
                    segs.append(values)
            if segs:
                clean[key] = segs
        if clean:
            out[plan.strip()[:40]] = clean
    return out


def _floor_lines(floor_job):
    return (_quantity_state().get("floor_lines", floor_job) or {}).get("lines") or {}


@require_POST
@_admin_only_json
def api_quantity_floor_lines(request):
    """Lines people erased from (or brought back to) the plan reading of one floor job.

    Body (JSON): {"floor_job_id", "lines": {plan: {"erase": [...], "keep": [...]}}, "rerun": bool}
    saves the whole set and, with "rerun", reads the kept drawings again without the erased lines
    (so the walls are measured again, not guessed); without "lines" it returns the saved set."""
    if len(request.body or b"") > FLOOR_EDITS_MAX_BODY:
        return JsonResponse({"error": "요청이 너무 커요."}, status=413)
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    floor_job = body.get("floor_job_id")
    floor_job = floor_job.strip()[:200] if isinstance(floor_job, str) else ""
    job = _quantity_state().get("job", floor_job) if floor_job else None
    if not job or job.get("owner") != str(request.user.pk) or job.get("operation") != "api_quantity_floor_views":
        return JsonResponse({"error": "층별 확인 작업을 찾을 수 없어요."}, status=404)
    if "lines" not in body:
        return JsonResponse({"ok": True, "lines": _floor_lines(floor_job)})
    if not isinstance(body.get("lines"), dict):
        return JsonResponse({"error": "지운 선이 없어요."}, status=400)
    lines = _clean_floor_lines(body["lines"])
    _quantity_state().put("floor_lines", floor_job, {"lines": lines, "owner": str(request.user.pk)}, ttl=_RESULT_TTL_SEC)
    rerun = bool(body.get("rerun"))
    if rerun:
        if not os.path.exists(os.path.join(_floor_cache_dir(floor_job), "manifest.json")):
            return JsonResponse({"ok": True, "lines": lines, "rerun": False,
                                 "error": "보관된 도면이 없어(하루 지남) 다시 읽으려면 업로드를 다시 해 주세요."})
        _quantity_state().pop("result", floor_job)
        _progress_set(floor_job, "queued", 0, 1, "지운 선을 빼고 다시 읽는 중")
        threading.Thread(target=_rerun_floor_views_job, args=(floor_job,), daemon=True).start()
    return JsonResponse({"ok": True, "lines": lines, "rerun": rerun})


PLAN_ASK_MAX_BODY = 4 * 1024 * 1024
PLAN_ASK_LOCK_SEC = 300


def _plan_ask_image(body):
    """(bytes, mime, (width, height)) of the marked part's picture drawn in the browser, or None."""
    data = body.get("image")
    match = re.match(r"^data:(image/(?:png|jpeg));base64,([A-Za-z0-9+/=]+)$", data) if isinstance(data, str) else None
    if not match:
        return None
    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except (ValueError, TypeError):
        return None
    from . import quantity_plan_ask
    if not raw or len(raw) > quantity_plan_ask.MAX_IMAGE_BYTES:
        return None
    try:
        width, height = int(body.get("width") or 0), int(body.get("height") or 0)
    except (TypeError, ValueError):
        width = height = 0
    width, height = min(max(width, 0), 4096), min(max(height, 0), 4096)
    return raw, match.group(1), (width, height)


@require_POST
@_admin_only_json
def api_quantity_plan_ask(request):
    """A question about one marked spot of a plan picture, answered by the AI with proposed fixes.

    Body (JSON): {"floor_job_id", "plan", "box": [x0, y0, x1, y1] (sheet metres), "text", "image": data
    URL (png/jpeg), "width", "height", "confirm": bool}. Without "confirm" nothing is sent: the answer
    is what would be sent and its estimated tokens (and money when prices are set). With
    {"accepted": [...], "rejected": n} it only keeps what the person took (brain, kind "ask")."""
    from . import quantity_ai, quantity_plan_ask
    if len(request.body or b"") > PLAN_ASK_MAX_BODY:
        return JsonResponse({"error": "요청이 너무 커요."}, status=413)
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    floor_job = body.get("floor_job_id")
    floor_job = floor_job.strip()[:200] if isinstance(floor_job, str) else ""
    job = _quantity_state().get("job", floor_job) if floor_job else None
    if not job or job.get("owner") != str(request.user.pk) or job.get("operation") != "api_quantity_floor_views":
        return JsonResponse({"error": "층별 확인 작업을 찾을 수 없어요."}, status=404)
    text = str(body.get("text") or "").strip()[:quantity_plan_ask.MAX_TEXT]
    if isinstance(body.get("accepted"), list):
        accepted = quantity_edits_clean_kinds(body["accepted"])
        try:
            _brain().remember("ask", {"text": text, "answer": str(body.get("answer") or "")[:500], "accepted": accepted,
                                      "rejected": int(body.get("rejected") or 0)}, owner=request.user.pk, job=floor_job)
        except Exception:
            logger.exception("quantity_plan_ask_remember_failed job=%s", floor_job[:16])
        return JsonResponse({"ok": True})
    plan = body.get("plan")
    plan = plan.strip()[:40] if isinstance(plan, str) else ""
    try:
        box = [float(v) for v in (body.get("box") or [])][:4]
    except (TypeError, ValueError):
        box = []
    if len(box) != 4 or not all(math.isfinite(v) and abs(v) < 1e5 for v in box):
        return JsonResponse({"error": "표시한 구역이 없어요."}, status=400)
    box = [min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])]
    if box[2] - box[0] > 300 or box[3] - box[1] > 300 or box[2] - box[0] < 0.2 or box[3] - box[1] < 0.2:
        return JsonResponse({"error": "표시한 구역이 너무 크거나 작아요."}, status=400)
    if not text:
        return JsonResponse({"error": "무엇이 이상한지 적어 주세요."}, status=400)
    result = _result_get(floor_job) or {}
    views = ((result.get("results") or {}).get("floor_views") or {}).get("views") or []
    view = next((v for v in views if v.get("plan_id") == plan and v.get("svg")), None)
    if not view:
        return JsonResponse({"error": "이 평면을 찾지 못했어요."}, status=404)
    lines = quantity_plan_ask.svg_lines(view["svg"], box)
    image = _plan_ask_image(body)
    estimate = quantity_plan_ask.estimate(text, lines, image[2] if image else (0, 0))
    sending = {"lines": len(lines), "image_kb": round(len(image[0]) / 1024) if image else 0, "text": len(text)}
    if not body.get("confirm"):
        return JsonResponse({"ok": True, "estimate": estimate, "sending": sending})
    client = quantity_ai.get_ai_client()
    if client is None:
        return JsonResponse({"error": "AI 키가 설정되지 않아 물어볼 수 없어요."}, status=503)
    lock = f"{request.user.pk}"
    if _quantity_state().get("plan_ask_lock", lock):
        return JsonResponse({"error": "앞의 질문에 답하는 중이에요. 끝나면 다시 물어봐 주세요."}, status=429)
    _quantity_state().put("plan_ask_lock", lock, {"at": time.time()}, ttl=PLAN_ASK_LOCK_SEC)
    try:
        answer = quantity_plan_ask.ask(client, text, lines, box, image[:2] if image else None, plan,
                                       plan_note=" · ".join(str(v) for v in (view.get("building"), view.get("floor"), view.get("sheet")) if v))
    except TimeoutError:
        return JsonResponse({"error": "AI 답이 늦어 멈췄어요. 잠시 뒤 다시 해 주세요."}, status=504)
    except Exception:
        logger.exception("quantity_plan_ask_failed job=%s", floor_job[:16])
        return JsonResponse({"error": "AI에게 묻지 못했어요."}, status=502)
    finally:
        _quantity_state().pop("plan_ask_lock", lock)
    return JsonResponse({"ok": True, "estimate": estimate, "sending": sending, **answer})


def quantity_edits_clean_kinds(items):
    """The kinds and ops of accepted fixes, for the brain (no coordinates)."""
    out = []
    for item in items[:100]:
        if isinstance(item, dict) and item.get("kind") in ("wall", "beam", "column", "opening") and item.get("op") in ("add", "remove"):
            out.append(f'{item["op"]}:{item["kind"]}')
    return out


@require_POST
@_admin_only_json
def api_quantity_floor_edits(request):
    """People's fixes to the plan reading of one floor job (members added or taken out).

    Body (JSON): {"floor_job_id", "edits": [...]} saves the whole list (quantity_edits.clean);
    without "edits" it returns the saved list. Only the owner of the floor job may read or change it."""
    from . import quantity_edits
    if len(request.body or b"") > FLOOR_EDITS_MAX_BODY:
        return JsonResponse({"error": "요청이 너무 커요."}, status=413)
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    floor_job = body.get("floor_job_id")
    floor_job = floor_job.strip()[:200] if isinstance(floor_job, str) else ""
    job = _quantity_state().get("job", floor_job) if floor_job else None
    if not job or job.get("owner") != str(request.user.pk) or job.get("operation") != "api_quantity_floor_views":
        return JsonResponse({"error": "층별 확인 작업을 찾을 수 없어요."}, status=404)
    kept = _quantity_state().get("floor_edits", floor_job) or {}
    from .quantity_feedback import clean_checked
    if not any(key in body for key in ("edits", "foundations", "overrides", "storey_heights", "answers", "checked")):
        return JsonResponse({"ok": True, "edits": kept.get("edits") or [], "foundations": kept.get("foundations") or {},
                             "overrides": kept.get("overrides") or {}, "storey_heights": kept.get("storey_heights") or {},
                             "answers": kept.get("answers") or {}, "checked": clean_checked(kept.get("checked"))})
    if "edits" in body and not isinstance(body.get("edits"), list):
        return JsonResponse({"error": "고친 내용이 없어요."}, status=400)
    edits = quantity_edits.clean(body["edits"]) if "edits" in body else (kept.get("edits") or [])
    foundations = _floor_foundations(floor_job, body) if "foundations" in body else (kept.get("foundations") or {})
    if "foundations" in body and foundations:
        before = kept.get("foundations") or {}
        _learn_foundations(floor_job, {k: v for k, v in foundations.items() if before.get(k) != v}, request.user.pk)
    overrides = _floor_overrides(floor_job, body) if "overrides" in body else _floor_overrides(floor_job)
    if "overrides" in body and overrides:
        _learn_overrides(floor_job, overrides, request.user.pk, before=kept.get("overrides") or {})
    from .quantity_review import clean_storey_heights
    storey_heights = (clean_storey_heights(body.get("storey_heights")) if "storey_heights" in body
                      else clean_storey_heights(kept.get("storey_heights") or {}))
    from .quantity_review_questions import clean_answers
    answers = clean_answers(body.get("answers") if "answers" in body else kept.get("answers"))
    checked = clean_checked(body.get("checked") if "checked" in body else kept.get("checked"))
    _quantity_state().put("floor_edits", floor_job, {"edits": edits, "foundations": foundations, "overrides": overrides,
                                                     "storey_heights": storey_heights, "answers": answers,
                                                     "checked": checked, "owner": str(request.user.pk)},
                          ttl=_RESULT_TTL_SEC)
    return JsonResponse({"ok": True, "edits": edits, "foundations": foundations, "overrides": overrides,
                         "storey_heights": storey_heights, "answers": answers, "checked": checked})


LEARNING_EVENTS_SHOWN = 100


def quantity_learning(request):
    """관리자용 학습 현황: 사람들이 검토 화면에서 확인·고친 답이 얼마나 쌓였고, 그중 무엇이 벌써 새 도면에
    쓰이는지, 최근 답(틀린 답은 골라 지울 수 있게)."""
    from django.contrib.auth import get_user_model
    from . import quantity_learning as ql
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if not admin_required(request.user):
        return HttpResponse("관리자만 사용할 수 있는 기능입니다.", status=403)
    kind = request.GET.get("kind") if request.GET.get("kind") in ql.KIND_LABELS else None
    try:
        brain = _brain()
        recent = brain.events(limit=LEARNING_EVENTS_SHOWN, kind=kind)
        owners = {e["owner"] for e in recent if str(e["owner"]).isdigit()}
        users = {str(u.pk): u.get_username() for u in get_user_model().objects.filter(pk__in=owners)}
        titles = {}
        for job in {e["job"] for e in recent if e["job"]}:
            title = (_quantity_state().get("job", job) or {}).get("title")
            if title:
                titles[job] = str(title)[:40]
        data = ql.page_data(brain, kind=kind, users=users, job_titles=titles, recent=recent)
    except Exception:
        logger.exception("quantity_learning_page_failed")
        return HttpResponse("학습 기록을 읽지 못했어요.", status=500)
    data["kind_options"] = [{"kind": k, "label": label} for k, label in ql.KIND_LABELS.items()]
    data["shown_limit"] = LEARNING_EVENTS_SHOWN
    response = render(request, "core/quantity_learning.html", data)
    response["Cache-Control"] = "no-store"
    return response


@require_POST
@_admin_only_json
def api_quantity_learning_forget(request):
    """Take wrong answers out of the learning store. Body (JSON): {"ids": [event id, ...]}."""
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    ids = body.get("ids") if isinstance(body, dict) else None
    if not isinstance(ids, list) or not ids:
        return JsonResponse({"error": "지울 기록을 골라 주세요."}, status=400)
    try:
        gone = _brain().forget(ids)
    except Exception:
        logger.exception("quantity_brain_forget_failed")
        return JsonResponse({"error": "기록을 지우지 못했어요."}, status=500)
    logger.info("quantity_brain_forget user=%s count=%s ids=%s", request.user.pk, gone, ids[:20])
    return JsonResponse({"ok": True, "forgotten": gone})


def quantity_floor_review(request, floor_job):
    """2D·3D 도면 검토 페이지: 층별 확인 작업의 3D, 층마다 평면·단면(층고)·수량. 여기서 고친 층고·정한 값·
    기초·부재는 floor-edits로 저장되고 다시 열면 그 값으로 다시 계산된다. 작업을 시작한 사람만 볼 수 있다."""
    from django.middleware.csrf import get_token
    from . import quantity_arch_takeoff, quantity_floor_rebar, quantity_floor_takeoff, quantity_review
    if not admin_required(request.user):
        return HttpResponse("관리자만 사용할 수 있는 기능입니다.", status=403)
    floor_job = (floor_job or "").strip()[:200]
    job = _quantity_state().get("job", floor_job) if floor_job else None
    if not job or job.get("owner") != str(request.user.pk) or job.get("operation") != "api_quantity_floor_views":
        return HttpResponse("층별 확인 작업을 찾을 수 없어요.", status=404)
    result = _result_get(floor_job) or {}
    floor_views = (result.get("results") or {}).get("floor_views") or {}
    model = _floor_model(floor_job, result)
    if not result.get("ok") or not model.get("buildings"):
        return HttpResponse("층별 확인 결과에 구조 평면이 없어요.", status=409)
    kept = _quantity_state().get("floor_edits", floor_job) or {}
    links, edits = _floor_links(floor_job), _floor_edits(floor_job)
    foundations, overrides, learned = _floor_foundations(floor_job), _floor_overrides(floor_job), _learned_values(floor_job)
    try:
        takeoff = quantity_floor_takeoff.build_takeoff(model, links, edits=edits, foundations=foundations,
                                                       learned=learned, overrides=overrides,
                                                       opening_heights=_opening_heights(floor_job, result))
        rebar = quantity_floor_rebar.build_rebar(model, links, takeoff, general_spec=None, edits=edits, extras=None,
                                                 overrides=overrides, learned=learned)
        arch = quantity_arch_takeoff.build(floor_views.get("views") or [], model, overrides=overrides, learned=learned,
                                           schedule=_floor_openings(floor_job), finish_schedule=_floor_finishes(floor_job), links=_floor_links(floor_job),
                                           answers=kept.get("answers"))
    except Exception:
        logger.exception("quantity_floor_review_failed job=%s", floor_job[:16])
        return HttpResponse("수량을 계산하지 못했어요.", status=500)
    feedback = {"storey_heights": kept.get("storey_heights") or {}, "overrides": kept.get("overrides") or {},
                "foundations": kept.get("foundations") or {}, "edits": edits, "answers": kept.get("answers") or {},
                "checked": kept.get("checked") or []}
    data = quantity_review.review_data(model, takeoff, rebar, arch, floor_views.get("views") or [],
                                       title=str(job.get("title") or "층별 확인"), feedback=feedback)
    data["checklist"] = _floor_feedback(floor_job, result, links, takeoff, rebar, arch, owner=request.user.pk)
    html = quantity_review.render_html(data, {"save_url": "/api/quantity/floor-edits/", "floor_job_id": floor_job,
                                              "cad_url": "/tools/cad/?" + urlencode({"mode": "free-dwg", "takeoff": floor_job}),
                                              "csrf": get_token(request)})
    response = HttpResponse(html, content_type="text/html; charset=utf-8")
    response["Cache-Control"] = "no-store"
    return response


@require_GET
@_admin_only_json
def api_quantity_floor_solids(request, floor_job):
    """층별 확인 작업의 벽·기둥·보·슬래브를 CAD 3D로 열 때 쓰는 자료 (/tools/cad/?mode=free-dwg&takeoff=작업).
    수량은 바꾸지 않는다. 작업을 시작한 사람만 볼 수 있다."""
    from django.templatetags.static import static
    from . import quantity_floor_takeoff, quantity_review
    floor_job = (floor_job or "").strip()[:200]
    job = _quantity_state().get("job", floor_job) if floor_job else None
    if not job or job.get("owner") != str(request.user.pk) or job.get("operation") != "api_quantity_floor_views":
        return JsonResponse({"error": "수량산출 작업을 찾을 수 없습니다. 수량산출 화면에서 다시 열어 주세요."}, status=404)
    result = _result_get(floor_job) or {}
    model = _floor_model(floor_job, result)
    if not result.get("ok") or not model.get("buildings"):
        return JsonResponse({"error": "이 작업에는 3D로 세울 구조 평면이 없습니다."}, status=409)
    edits = _floor_edits(floor_job)
    try:
        takeoff = quantity_floor_takeoff.build_takeoff(model, _floor_links(floor_job), edits=edits,
                                                       foundations=_floor_foundations(floor_job), learned=_learned_values(floor_job),
                                                       overrides=_floor_overrides(floor_job), opening_heights=_opening_heights(floor_job, result))
    except Exception:
        logger.exception("quantity_floor_solids_failed job=%s", floor_job[:16])
        return JsonResponse({"error": "수량산출 결과를 읽지 못했습니다."}, status=500)
    data = quantity_review.solids_data(model, takeoff, title=str(job.get("title") or ""), edits=edits)
    with open(quantity_review.ASSETS["mass3d"], "rb") as handle:  # a new viewer is never taken from the browser's cache
        version = hashlib.sha256(handle.read()).hexdigest()[:12]
    response = JsonResponse({"ok": True, "script": static("core/js/quantity_mass3d.js") + "?v=" + version, **data},
                            json_dumps_params={"ensure_ascii": False, "separators": (",", ":")})
    response["Cache-Control"] = "no-store"
    return response


@require_POST
@_admin_only_json
def api_quantity_floor_takeoff(request):
    """층별 수량(N층 = N층 벽·기둥 + N+1층 바닥 슬래브·보)을 CAD로 계산한다. AI는 쓰지 않는다.

    Body (JSON): {"floor_job_id": 층별 확인 작업, "member_links": AI 판독 결과의 CAD 일람표 연결(선택)}.
    층별 확인 작업은 요청한 사람의 것만 쓴다."""
    from . import quantity_floor_takeoff
    if len(request.body or b"") > FLOOR_TAKEOFF_MAX_BODY:
        return JsonResponse({"error": "요청이 너무 커요."}, status=413)
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    floor_job = body.get("floor_job_id")
    floor_job = floor_job.strip()[:200] if isinstance(floor_job, str) else ""
    job = _quantity_state().get("job", floor_job) if floor_job else None
    if not job or job.get("owner") != str(request.user.pk) or job.get("operation") != "api_quantity_floor_views":
        return JsonResponse({"error": "층별 확인 작업을 찾을 수 없어요."}, status=404)
    result = _result_get(floor_job) or {}
    model = _floor_model(floor_job, result)
    if not result.get("ok") or not model.get("buildings"):
        return JsonResponse({"error": "층별 확인 결과에 구조 평면이 없어요."}, status=409)
    links = body.get("member_links")
    links = links if isinstance(links, dict) and links.get("marks") else _floor_links(floor_job)
    edits = _floor_edits(floor_job)
    foundations = _floor_foundations(floor_job, body)
    try:
        takeoff = quantity_floor_takeoff.build_takeoff(model, links, edits=edits, foundations=foundations,
                                                       learned=_learned_values(floor_job), overrides=_floor_overrides(floor_job, body),
                                                       opening_heights=_opening_heights(floor_job, result),
                                                       excavation=_excavation_answer(body))
        from . import quantity_brain
        takeoff["review_notes"] = quantity_brain.review_notes("takeoff")
    except Exception:
        logger.exception("quantity_floor_takeoff_failed job=%s", floor_job[:16])
        return JsonResponse({"error": "층별 수량을 계산하지 못했어요."}, status=500)
    takeoff["feedback"] = _floor_feedback(floor_job, result, links, takeoff, owner=request.user.pk)
    return JsonResponse({"ok": True, "takeoff": takeoff})


@require_POST
@_admin_only_json
def api_quantity_floor_arch(request):
    """건축 층별 수량(조적·ALC·건식벽 면적, 창·문 개수)을 CAD 건축 평면으로 계산한다. AI는 쓰지 않는다.

    Body (JSON): {"floor_job_id": 층별 확인 작업, "overrides": 사람이 정한 값(선택)}. 층별 확인 작업은 요청한
    사람의 것만 쓴다. 건축 평면이 없으면 buildings가 빈 결과를 돌려준다."""
    from . import quantity_arch_takeoff
    if len(request.body or b"") > FLOOR_TAKEOFF_MAX_BODY:
        return JsonResponse({"error": "요청이 너무 커요."}, status=413)
    try:
        body = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    if not isinstance(body, dict):
        return JsonResponse({"error": "잘못된 요청입니다."}, status=400)
    floor_job = body.get("floor_job_id")
    floor_job = floor_job.strip()[:200] if isinstance(floor_job, str) else ""
    job = _quantity_state().get("job", floor_job) if floor_job else None
    if not job or job.get("owner") != str(request.user.pk) or job.get("operation") != "api_quantity_floor_views":
        return JsonResponse({"error": "층별 확인 작업을 찾을 수 없어요."}, status=404)
    result = _result_get(floor_job) or {}
    floor_views = (result.get("results") or {}).get("floor_views") or {}
    if not result.get("ok"):
        return JsonResponse({"error": "층별 확인 결과가 아직 없어요."}, status=409)
    try:
        arch = quantity_arch_takeoff.build(floor_views.get("views") or [], _floor_model(floor_job, result),
                                           overrides=_floor_overrides(floor_job, body), learned=_learned_values(floor_job),
                                           schedule=_floor_openings(floor_job), finish_schedule=_floor_finishes(floor_job), links=_floor_links(floor_job),
                                           answers=(_quantity_state().get("floor_edits", floor_job) or {}).get("answers"))
    except Exception:
        logger.exception("quantity_floor_arch_failed job=%s", floor_job[:16])
        return JsonResponse({"error": "건축 수량을 계산하지 못했어요."}, status=500)
    arch["feedback"] = _floor_feedback(floor_job, result, arch=arch, part="arch", owner=request.user.pk)
    return JsonResponse({"ok": True, "arch": arch})


# ─────────────────────────────────────────────
#  DWG: AB치킨D캐드와 같은 무료 변환기(ACadSharp)로 DXF로 바꿔 읽는다.
#  ODA File Converter는 라이선스 때문에 쓰지 않는다.
#  ZIP 하나의 DWG 변환 시간에 상한을 둔다: 요청 안에서 바로 도는 api_check_zip은
#  예전 ODA 일괄 변환처럼 90초(nginx 제한 안), 백그라운드 작업은 600초.
#  백그라운드 작업은 변환기 첫 슬롯만 써서 편집기 열기/저장 몫을 남긴다.
# ─────────────────────────────────────────────
DWG_CONVERT_TIME_BUDGET_SECONDS = 90
DWG_CONVERT_BACKGROUND_TIME_BUDGET_SECONDS = 600
QUANTITY_DWG_UNREADABLE_MESSAGE = "DWG를 읽지 못했습니다. CAD에서 DXF로 내보내서 다시 업로드해 주세요."
QUANTITY_DWG_BUSY_MESSAGE = "DWG 변환기가 다른 도면을 처리하느라 이 파일은 읽지 못했습니다. 잠시 후 다시 시도해 주세요."


def _quantity_dwg_time_budget_message(time_budget):
    return (f"DWG 변환 시간(ZIP당 {time_budget:g}초)을 넘겨 이 파일은 읽지 못했습니다. "
            "파일 수를 줄이거나 DXF로 내보내서 다시 업로드해 주세요.")


def _cad_text(value):
    """편집기에 보이는 대로: \\U+XXXX와 \\M+ 코드로 남은 글자를 푼다."""
    if "\\" not in value:
        return value
    value = _cbl_decode_dxf_unicode_escapes_v1(value)
    return decode_mif_to_unicode(value) if has_mif_encoding(value) else value


# ─────────────────────────────────────────────
#  DWG/DXF 파싱: ezdxf로 레이어/텍스트/치수/도형(길이·면적·블록개수) 추출
# ─────────────────────────────────────────────
def _polygon_area(pts):
    """슐레이스 공식으로 폐곡선 면적(부호 없음) 계산"""
    area = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def _polygon_centroid(pts):
    """폐곡선 도심(centroid) 계산 — point-in-polygon 판정용 대표점"""
    n = len(pts)
    A = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        A += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    A *= 0.5
    if abs(A) < 1e-9:
        return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)
    return (cx / (6 * A), cy / (6 * A))


def _point_in_polygon(pt, poly):
    """레이캐스팅 알고리즘으로 점이 폐곡선 내부에 있는지 판정"""
    x, y = pt
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _outline_vertices(pts):
    """폐곡선 꼭짓점에서 마지막 닫는 점과 연속 중복점을 뺀다."""
    out = []
    for p in pts:
        if not out or (p[0], p[1]) != out[-1]:
            out.append((p[0], p[1]))
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


def _same_outline(pts_a, pts_b):
    """같은 외곽선을 두 번 그린 것인지: 시작점·방향과 상관없이 꼭짓점이 모두 겹친다."""
    a, b = _outline_vertices(pts_a), _outline_vertices(pts_b)
    if len(a) != len(b) or not a:
        return False
    xs = [p[0] for p in a]
    ys = [p[1] for p in a]
    tol = 1e-6 * max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    return all(any(abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol for q in b) for p in a)


def _drop_duplicate_outlines(sorted_polys):
    """면적 내림차순 폐곡선에서 겹쳐 그린 같은 외곽선은 하나만 남긴다.

    두 벌이 남으면 좌표 끝자리 차이로 한쪽이 다른 쪽의 "개구부"가 되어 면적이
    통째로 빠지거나(변환기마다 결과가 달랐다), 면적이 같으면 두 번 더해졌다.
    """
    def box(pts):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def scale_tol(bbox):
        return 1e-6 * max(bbox[2] - bbox[0], bbox[3] - bbox[1], 1.0)

    kept = []
    i, n = 0, len(sorted_polys)
    while i < n:
        # 면적이 사실상 같은 폐곡선끼리만 겹쳤을 수 있다.
        j = i + 1
        while j < n and sorted_polys[j - 1][1] - sorted_polys[j][1] <= 1e-6 * sorted_polys[j - 1][1]:
            j += 1
        band = sorted_polys[i:j]
        i = j
        if len(band) == 1:
            kept.append(band[0])
            continue
        # 같은 크기의 기둥 수천 개처럼 면적만 같은 경우를 위해 왼쪽 아래 모서리로
        # 격자를 나눠 근처 것끼리만 비교한다(칸 크기 >= 허용 오차).
        boxes = [box(pts) for pts, _ in band]
        cell = max(scale_tol(b) for b in boxes)
        grid = {}
        for (pts, area), bbox in zip(band, boxes):
            tol = scale_tol(bbox)
            gx, gy = math.floor(bbox[0] / cell), math.floor(bbox[1] / cell)
            duplicate = any(
                abs(k_area - area) <= 1e-6 * max(k_area, area)
                and all(abs(u - v) <= tol for u, v in zip(bbox, k_bbox))
                and _same_outline(pts, k_pts)
                for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                for k_pts, k_area, k_bbox in grid.get((gx + dx, gy + dy), ())
            )
            if not duplicate:
                grid.setdefault((gx, gy), []).append((pts, area, bbox))
                kept.append((pts, area))
    return kept


def _split_outer_and_holes(polys):
    """
    같은 레이어의 폐곡선 리스트를 콘크리트 외곽선(outer)과 그 안에 뚫린
    개구부(hole)로 분리한다. 별도 레이어 이름 규칙에 의존하지 않고,
    순수 기하학적 포함관계(centroid가 더 큰 폴리곤 안에 있는지)만으로 판단한다.
    "선(콘크리트 외곽선)만 따서" 개구부를 자동으로 인식하기 위한 로직.
    Returns: (outer_area_sum, hole_area_sum, hole_count)
    """
    if not polys:
        return 0.0, 0.0, 0
    # 면적 큰 순서로 정렬 — 더 큰 폴리곤이 outer 후보
    sorted_polys = _drop_duplicate_outlines(sorted(polys, key=lambda p: p[1], reverse=True))
    is_hole = [False] * len(sorted_polys)

    for i, (pts_i, area_i) in enumerate(sorted_polys):
        centroid_i = _polygon_centroid(pts_i)
        for j in range(i):
            if is_hole[j]:
                continue
            pts_j, area_j = sorted_polys[j]
            if area_j <= area_i:
                continue
            if _point_in_polygon(centroid_i, pts_j):
                is_hole[i] = True
                break

    outer_area = sum(a for (_, a), hole in zip(sorted_polys, is_hole) if not hole)
    hole_area = sum(a for (_, a), hole in zip(sorted_polys, is_hole) if hole)
    hole_count = sum(1 for hole in is_hole if hole)
    return outer_area, hole_area, hole_count


def _extract_dxf_quantities(doc):
    """ezdxf Document에서 레이어별 도형 통계(길이/면적/블록 개수) + 텍스트/치수를 뽑는다.

    닫힌 폴리곤(벽체/슬래브 콘크리트 외곽선 등)은 같은 레이어 안에서 다른 폴리곤을
    감싸고 있으면 그 안쪽 폴리곤을 "개구부(hole)"로 인식해 콘크리트 순면적에서
    자동으로 빼준다 (레이어 이름 규칙에 의존하지 않는 순수 기하 판정).
    """
    msp = doc.modelspace()

    layer_names = [_cad_text(l.dxf.name) for l in doc.layers]
    texts = []
    source_texts = []
    dimensions = []
    block_counts = {}
    layer_stats = {}  # layer -> {"length": float, "count": int}
    closed_polys = {}  # layer -> [(points, area), ...]

    def stat(layer):
        return layer_stats.setdefault(layer, {"length": 0.0, "count": 0})

    for entity in msp:
        dxftype = entity.dxftype()
        layer = _cad_text(getattr(entity.dxf, "layer", "0"))
        s = stat(layer)
        s["count"] += 1

        try:
            if dxftype == "LINE":
                sp, ep = entity.dxf.start, entity.dxf.end
                s["length"] += ((ep.x - sp.x) ** 2 + (ep.y - sp.y) ** 2) ** 0.5
            elif dxftype in ("LWPOLYLINE", "POLYLINE"):
                pts = list(entity.get_points("xy")) if dxftype == "LWPOLYLINE" else [
                    (v.dxf.location.x, v.dxf.location.y) for v in entity.vertices
                ]
                length = 0.0
                for i in range(len(pts) - 1):
                    length += ((pts[i + 1][0] - pts[i][0]) ** 2 + (pts[i + 1][1] - pts[i][1]) ** 2) ** 0.5
                is_closed = getattr(entity, "is_closed", False)
                if is_closed and len(pts) >= 3:
                    length += ((pts[0][0] - pts[-1][0]) ** 2 + (pts[0][1] - pts[-1][1]) ** 2) ** 0.5
                    area = _polygon_area(pts)
                    if area > 0:
                        closed_polys.setdefault(layer, []).append((pts, area))
                s["length"] += length
            elif dxftype == "HATCH":
                # 근사 면적(바운딩 박스 기반 - 정밀하지 않음, 참고용)
                try:
                    bbox = entity.paths[0].source_boundary_objects
                except Exception:
                    pass
            elif dxftype == "INSERT":
                name = _cad_text(entity.dxf.name)
                block_counts[name] = block_counts.get(name, 0) + 1
            elif dxftype in ("TEXT", "MTEXT"):
                t = entity.dxf.text if dxftype == "TEXT" else entity.text
                if t and t.strip():
                    decoded_text = _cad_text(t.strip())
                    texts.append(decoded_text[:200])
                    if len(source_texts) < 5000:
                        insert = getattr(entity.dxf, "insert", None)
                        source_texts.append({"text": decoded_text[:2000],
                                             "handle": getattr(entity.dxf, "handle", None),
                                             "layer": layer, "space": "modelspace",
                                             "insert": [float(v) for v in insert] if insert is not None else None,
                                             "text_truncated": len(decoded_text) > 2000})
            elif dxftype == "DIMENSION":
                # 무료 변환기의 DXF에는 측정값(코드 42)이 없어 정의점으로 잰다.
                val = entity.dxf.get("actual_measurement")
                if val is None:
                    val = entity.get_measurement()
                dimensions.append(round(val, 2))
        except Exception:
            pass

    # 레이어별 폐곡선을 outer(콘크리트 외곽선)/hole(개구부)로 분리해서
    # net_closed_area(개구부 제외 순면적)를 계산한다.
    opening_stats = {
        layer: _split_outer_and_holes(polys)
        for layer, polys in closed_polys.items()
    }

    # 도면 단위가 mm인지 m인지 알 수 없으므로 원시값(도면 단위) 그대로 반환하고
    # 어떤 단위인지는 AI가 텍스트/치수 정보를 보고 판단하도록 note를 남긴다.
    layer_summary = {}
    for layer, v in layer_stats.items():
        outer_area, hole_area, hole_count = opening_stats.get(layer, (0.0, 0.0, 0))
        layer_summary[layer] = {
            "entity_count": v["count"],
            "total_length": round(v["length"], 2),
            "net_closed_area": round(outer_area - hole_area, 2),
            "opening_area": round(hole_area, 2),
            "opening_count": hole_count,
        }

    unit = {1: ("inch", .0254), 2: ("ft", .3048), 4: ("mm", .001),
            5: ("cm", .01), 6: ("m", 1.0)}.get(doc.header.get("$INSUNITS"))
    measurement_tokens = []
    for index, text in enumerate(texts[:120]):
        for token in parse_typed_scalars(text):
            measurement_tokens.append(dict(token, text_index=index, source_text=text))

    return {
        "layers": layer_names[:40],
        "drawing_unit": unit[0] if unit else None,
        "meters_per_unit": unit[1] if unit else None,
        "unit_source": "$INSUNITS" if unit else "unconfirmed",
        "text_measurement_tokens": measurement_tokens,
        "source_texts": source_texts,
        "text_coverage": {"total": len(texts), "retained": len(source_texts),
                          "truncated": len(texts) > len(source_texts) or
                          any(row["text_truncated"] for row in source_texts)},
        "layer_geometry": layer_summary,
        "block_counts": block_counts,
        "texts": texts[:120],
        "dimensions": dimensions[:120],
        "unit_note": "length/area 값은 도면 원본 단위(대부분 mm) 기준 원시값입니다. 실제 축척/단위는 texts, dimensions, 도면 제목을 참고해 판단하세요.",
        "opening_note": "net_closed_area는 같은 레이어 안에서 다른 폐곡선에 완전히 둘러싸인 폴리곤을 개구부(hole)로 자동 인식해 뺀 순면적입니다. opening_count가 0보다 크면 해당 레이어(주로 벽체/슬래브 콘크리트 외곽선)에 뚫린 구멍이 있다는 뜻이니, walls/slabs의 openings 필드를 채울 때 이 값을 실제 도면 이미지와 대조해 참고하세요.",
    }


# 2026-07-27: parse_dwg_from_zip은 원래 REQUIRED_STRUCTURAL/REQUIRED_ARCHITECTURAL의
# 임의로 지어낸 도면번호(target_codes)에 매칭되는 파일만 골라 파싱했다. 그 코드 체계가
# 실제 프로젝트 번호 규칙과 전혀 안 맞는다는 게 확인된 이상, api_run_quantity 본 산출
# 파이프라인에서 이 함수를 호출할 때마다 매칭되는 파일이 0개라서 dwg_data가 항상 빈
# 딕셔너리로 나왔을 가능성이 크다(= 구조/건축 PDF 기반 AI 추출은 정상 진행되지만,
# ZIP으로 올린 DWG의 기하 데이터가 보조 검증용으로 전혀 반영되지 않고 조용히 버려졌다).
# 도면번호는 사무소마다 달라 신뢰할 수 없으므로, keywords가 주어지면 파일명 키워드로
# 필터링하고(핵심 항목 확인용), keywords=None이면 ZIP 안의 모든 dwg/dxf를 대상으로
# 한다(본 산출 파이프라인의 보조 기하 데이터 추출용 — 특정 목록에만 의존하지 않는다).
# 파일이 지나치게 많은 ZIP에서 변환/파싱이 오래 걸리는 것을 막기 위해 개수 상한을 둔다.
DWG_ZIP_PARSE_MAX_FILES = 60


def parse_dwg_from_zip(zip_bytes, keywords=None, time_budget=None, background=False):
    """
    ZIP 바이트에서 DWG/DXF 파일을 찾아 파싱한다.
    keywords가 None이면 ZIP 안의 모든 .dwg/.dxf 파일이 대상(최대 DWG_ZIP_PARSE_MAX_FILES개).
    keywords가 주어지면 파일명(공백 무시, 대소문자 무시)에 그 중 하나라도 포함된 파일만
    대상으로 한다.
    DWG(바이너리 AutoCAD 포맷)는 ezdxf가 직접 읽지 못하므로 AB치킨D캐드의 무료
    변환기로 DXF로 바꿔 파싱한다(ZIP당 time_budget초 안에서, ODA는 쓰지 않는다).
    background=True는 백그라운드 작업용: 예산이 길고 변환기 첫 슬롯만 쓴다.
    Returns: { filename: { layers, layer_geometry, block_counts, texts, dimensions, ... } | {"error": ...} }
    """
    result = {}
    zf = zipfile.ZipFile(io.BytesIO(zip_bytes))

    matched_members = []
    for info in zf.infolist():
        decoded = _decode_zip_member_name(info)
        member = decoded["decoded_name"].replace("\\", "/")
        if _is_macos_zip_metadata(member) or _is_macos_zip_metadata(decoded["raw_name"]):
            continue
        ext = os.path.splitext(member)[1].lower()
        if ext not in (".dwg", ".dxf"):
            continue
        if keywords is None:
            matched_members.append((info, member))
            continue
        basename_norm = _normalize_for_match(os.path.basename(member))
        if any(_normalize_for_match(kw) in basename_norm for kw in keywords):
            matched_members.append((info, member))

    if not matched_members:
        return result

    if len(matched_members) > DWG_ZIP_PARSE_MAX_FILES:
        logger.warning(
            "quantity_parse_dwg_from_zip_capped total=%s cap=%s",
            len(matched_members), DWG_ZIP_PARSE_MAX_FILES,
        )
        for _info, skipped_name in matched_members[DWG_ZIP_PARSE_MAX_FILES:]:
            result[skipped_name] = {"error": "CAD 파일 개수 상한으로 이번 분석에서 읽지 못했습니다.", "skipped": True}
        matched_members = matched_members[:DWG_ZIP_PARSE_MAX_FILES]

    if time_budget is None:
        time_budget = DWG_CONVERT_BACKGROUND_TIME_BUDGET_SECONDS if background else DWG_CONVERT_TIME_BUDGET_SECONDS
    deadline = time.monotonic() + time_budget
    sheet_evidence = {}

    def keep_sheet_evidence(name, doc, identity):
        # Title-block evidence stays local: it identifies sheets, it is never sent to AI.
        try:
            sheet_evidence[name] = quantity_sheet_identity.extract_sheet_evidence(
                doc, decode=_cad_text, source_member_sha=identity["source_member_sha"])
        except Exception as exc:
            logger.warning("quantity_sheet_evidence_failed member=%s error=%s", name, str(exc)[:200])

    with tempfile.TemporaryDirectory(prefix="cbl_qty_") as work_dir:
        for idx, (info, member) in enumerate(matched_members):
            ext = os.path.splitext(member)[1].lower()
            # 전체 ZIP 경로를 키로 유지해 구조/건축/XRef의 동명 파일이 서로 덮어쓰지 않게 한다.
            out_name = member
            # 파일명 충돌 방지를 위해 인덱스 접두어 사용
            local_path = os.path.join(work_dir, f"{idx:03d}_{os.path.basename(member)}")
            source_bytes = zf.read(info)
            source_identity = {"source_member_sha": _sha256_bytes(source_bytes),
                               "normalized_member_path": member}
            with open(local_path, "wb") as f:
                f.write(source_bytes)

            if ext == ".dwg":
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    result[out_name] = {"error": _quantity_dwg_time_budget_message(time_budget)}
                    continue
                try:
                    dxf_text, metadata = _cbl_free_dwg_to_dxf_text_v1(
                        local_path, timeout=remaining, wait=remaining, background=background)
                    doc = ezdxf.read(io.StringIO(dxf_text))
                except subprocess.TimeoutExpired:
                    result[out_name] = {"error": _quantity_dwg_time_budget_message(time_budget)}
                    continue
                except _CBLAcadSharpBusy:
                    result[out_name] = {"error": QUANTITY_DWG_BUSY_MESSAGE}
                    continue
                except Exception as e:
                    logger.warning("quantity_dwg_convert_failed member=%s error=%s", member, str(e)[:300])
                    result[out_name] = {"error": QUANTITY_DWG_UNREADABLE_MESSAGE}
                    continue
                try:
                    result[out_name] = dict(_extract_dxf_quantities(doc), **source_identity)
                except Exception as e:
                    result[out_name] = {"error": str(e)}
                    continue
                keep_sheet_evidence(out_name, doc, source_identity)
                # 변환기가 읽지 못한 객체는 물량에서 빠져 있다(편집기도 열 때 알린다).
                unreadable = _cbl_free_dwg_unreadable_objects_v1(metadata.get("notifications"))
                if unreadable:
                    result[out_name]["unreadable_objects"] = unreadable
                continue

            try:
                doc = ezdxf.readfile(local_path)
                result[out_name] = dict(_extract_dxf_quantities(doc), **source_identity)
            except Exception as e:
                result[out_name] = {"error": str(e)}
                continue
            keep_sheet_evidence(out_name, doc, source_identity)

    try:
        quantity_sheet_identity.attach_sheet_identity(result, sheet_evidence)
    except Exception as exc:
        logger.warning("quantity_sheet_identity_failed error=%s", str(exc)[:200])
    return result


def _check_critical_content(zip_bytes):
    """_STRUCTURAL_CRITICAL_ITEMS 각 항목에 대해, 파일명에 그 도면 종류를 나타내는
    한글 키워드가 있는 파일을 찾는 것에서 그치지 않고, 실제로 그 DWG/DXF를 열어
    (parse_dwg_from_zip 재사용) 예상 키워드가 도면 텍스트에 실제로 있는지까지 확인한다.
    도면번호(S-001 등)가 아니라 파일명에 실제로 적힌 한글 도면명으로 매칭한다 —
    번호 체계는 사무소마다 달라 코드 기반 매칭은 신뢰할 수 없다는 게 확인됐다.

    Returns: {key: {"exists": bool, "content_verified": bool|None, "reason": str}}
    - exists=False: 파일명 매칭 자체가 안 됨(파일이 없음)
    - content_verified=True: 파일을 열어봤고 예상 키워드를 실제로 찾음
    - content_verified=False: 파일은 열었지만 예상 키워드를 못 찾음(엉뚱한 내용일 가능성)
    - content_verified=None: 파일은 있는데 열어보지 못함(DWG를 변환하지 못한 경우 등) — 이
      경우 "확인 안 됨"을 "확인됨"으로 속이지 않고 정직하게 이유를 남긴다."""
    try:
        # ZIP 안의 모든 dwg/dxf를 한 번만 파싱해서 각 항목이 재사용한다
        # (항목별로 다시 열지 않아 변환/파싱 비용을 아낀다).
        parsed = parse_dwg_from_zip(zip_bytes)
    except Exception as e:
        parsed = {}
        logger.warning("quantity_check_zip_content_parse_failed error=%s", str(e)[:200])

    result = {}
    for item in _STRUCTURAL_CRITICAL_ITEMS:
        key = item["key"]
        fname_kw = item["filename_keywords"]
        excl_kw = item.get("exclude_keywords") or []
        matched_entries = [
            (fname, info) for fname, info in parsed.items()
            if _filename_matches_keywords(_normalize_for_match(os.path.basename(fname)), fname_kw, excl_kw)
        ]
        if not matched_entries:
            result[key] = {"exists": False, "content_verified": False, "reason": "파일명에서 이 도면 종류로 보이는 파일을 찾지 못했습니다"}
            continue

        keywords = item["content_keywords"]
        verified = False
        conversion_failed = False
        fail_reason = ""
        for fname, info in matched_entries:
            if "error" in info:
                conversion_failed = True
                fail_reason = info["error"]
                continue
            all_text = " ".join(info.get("texts") or []).upper().replace(" ", "")
            if any(kw.upper().replace(" ", "") in all_text for kw in keywords):
                verified = True
                break

        if verified:
            result[key] = {"exists": True, "content_verified": True, "reason": ""}
        elif conversion_failed:
            result[key] = {"exists": True, "content_verified": None, "reason": fail_reason}
        else:
            result[key] = {
                "exists": True, "content_verified": False,
                "reason": "파일은 찾았지만 도면 텍스트에서 예상 키워드를 찾지 못했습니다 — 실제 내용을 확인해 주세요",
            }
    return result


# ─────────────────────────────────────────────
#  PDF → 이미지 변환
# ─────────────────────────────────────────────
# 도면집은 모든 본 산출 단계에서 몇 쪽씩 나눠 읽는다(구조 EXTRACTION_BATCH_PAGE_SIZE,
# 건축 ARCHITECTURAL_BATCH_PAGE_SIZE) — 요청 크기, 응답 길이, 서버 메모리가 전체 쪽수와
# 무관하게 일정하다. 이 상한은 실수로 올린 초대형 파일의 비용만 막는 안전장치이고, 넘는 쪽은
# 결과에 "읽지 않았다"는 안내가 남는다. 2026-10-21 이전에는 80쪽이었고, 건축도면은 그 80쪽을
# 한 번의 요청으로 보내서 81쪽 이후(실제 도면집에서는 입면·단면도 전부)가 경고 없이 빠졌다.
MAX_PDF_PAGES_TO_AI = int(os.environ.get("QTY_MAX_PDF_PAGES", "300"))
ARCHITECTURAL_BATCH_PAGE_SIZE = 8

# 도면 쪽은 항상 필요한 몇 쪽만 그때그때 렌더링한다(_render_pdf_page_range) — 도면집 전체를
# 한 번에 렌더링하면 장당 수~수십 MB라 수백 쪽에서 서버 메모리를 넘는다. 어차피
# image_to_jpeg_bytes()에서 최종적으로 1536px로 축소하므로 120dpi면 충분하다.
PDF_RENDER_DPI = 120
OVERVIEW_TABLE_RENDER_DPI = 220
OVERVIEW_TABLE_IMAGE_MAX_SIZE = (3000, 3000)


def _render_pdf_page_range(pdf_bytes, first_page, last_page, dpi=PDF_RENDER_DPI, timeout=None):
    """PDF의 지정된 페이지 범위만 렌더링한다. 대형 PDF를 배치 단위로 나눠 필요한
    페이지만 그때그때 렌더링하고 곧바로 버려서, 전체 페이지를 한꺼번에 메모리에
    올려두지 않게 하기 위함이다."""
    return convert_from_bytes(
        pdf_bytes, dpi=dpi, first_page=first_page, last_page=last_page,
        timeout=timeout,
    )


# ─────────────────────────────────────────────
#  일람표/구조일반사항 페이지 자동 감지
#  — 실제 프로젝트에서 확인된 문제: 보/계단 등의 "마크"는 평면도(N번째 배치)에 있는데,
#  그 마크의 실제 치수가 담긴 부재일람표는 도면집 앞쪽(다른 배치)에 몰려있는 경우가 많다.
#  배치는 서로 독립적으로 AI에 보내지므로, 평면도만 본 배치는 그 일람표 내용을
#  전혀 모른 채로 "마크만 확인, 치수 미확인"으로 남게 된다. 이걸 완화하기 위해
#  일람표/구조일반사항으로 보이는 페이지를 텍스트 키워드로 미리 찾아서, 모든 배치의
#  이미지에 함께 끼워 넣는다(자기 배치 범위와 겹치는 페이지는 중복이라 제외).
# ─────────────────────────────────────────────
_SCHEDULE_PAGE_KEYWORDS = [
    "일람표", "SCHEDULE", "구조일반사항", "GENERAL NOTE", "이음길이표", "정착길이표",
    "사용재료", "재료강도", "표준상세",
]
SCHEDULE_PAGE_MAX_CHECK = 40  # 일람표는 관례상 도면집 앞쪽에 몰려있어 앞부분만 훑는다
SCHEDULE_PAGE_MAX_RESULTS = 6  # 배치마다 끼워넣을 페이지 수를 제한해서 토큰 증가폭을 억제


def _detect_schedule_pages(pdf_bytes, total_pages,
                            max_check_pages=SCHEDULE_PAGE_MAX_CHECK,
                            max_results=SCHEDULE_PAGE_MAX_RESULTS):
    """Use explicitly titled schedules/notes; body references and indexes are not context."""
    upto = min(total_pages, max_check_pages)
    if upto <= 0:
        return []
    texts = _extract_pdf_page_texts(pdf_bytes, first_page=1, last_page=upto)
    manifest = build_source_manifest(texts, document_sha=_sha256_bytes(pdf_bytes), total_pages=upto)
    return manifest["context_pages"][:max_results]


_LOCAL_ONLY_CAD_KEYS = {"source_texts", "sheets", "index_entries"}


def _ai_cad_summary(dwg_data):
    """Keep the detailed source index local; send the bounded CAD summary to AI."""
    return {name: {key: value for key, value in data.items() if key not in _LOCAL_ONLY_CAD_KEYS}
            for name, data in (dwg_data or {}).items()}


def _attach_member_links(members, dwg_data, arch_dwg_data=None):
    """CAD plan-label, schedule, length and height evidence per member, and the CAD-based
    concrete reference; never changes values, never blocks extraction."""
    try:
        links = quantity_member_links.build_member_links(dwg_data)
        members = quantity_member_links.attach_plan_evidence(members, links)
        members = quantity_member_links.attach_schedule_evidence(members, links)
        members = quantity_member_links.attach_geometry_evidence(members, links)
        try:
            links["levels"] = quantity_levels.build_level_table(dwg_data, arch_dwg_data)
            members = quantity_levels.attach_height_evidence(members, links["levels"])
        except Exception as exc:
            logger.warning("quantity_levels_failed error=%s", str(exc)[:200])
        members["member_links"] = links
    except Exception as exc:
        logger.warning("quantity_member_links_failed error=%s", str(exc)[:200])
    return members


def _refresh_member_evidence(members):
    """Compare reviewed counts, sections and rebar with the same CAD evidence again."""
    links = members.get("member_links") if isinstance(members, dict) else None
    if links:
        try:
            members = quantity_member_links.attach_plan_evidence(members, links)
            members = quantity_member_links.attach_schedule_evidence(members, links)
            members = quantity_member_links.attach_geometry_evidence(members, links)
            if links.get("levels"):
                members = quantity_levels.attach_height_evidence(members, links["levels"])
        except Exception as exc:
            logger.warning("quantity_member_links_refresh_failed error=%s", str(exc)[:200])
    return members


def _build_source_manifest(dwg_data, pdf_bytes):
    total = 0
    texts = {}
    if pdf_bytes:
        try:
            total = len(PdfReader(io.BytesIO(pdf_bytes)).pages)
            texts = _extract_pdf_page_texts(pdf_bytes, first_page=1, last_page=total)
        except Exception:
            # Invalid/unreadable document must still be visible; no invented pages.
            manifest = build_source_manifest({}, document_sha=_sha256_bytes(pdf_bytes),
                                             total_pages=0, cad_data=dwg_data)
            manifest["issues"].append({"reason": "pdf_unreadable"})
            manifest["identity_complete"] = False
            return manifest
    title_numbers = []
    if pdf_bytes:
        try:
            title_numbers = quantity_sheet_identity.pdf_title_block_numbers(pdf_bytes)
        except Exception as exc:
            logger.warning("quantity_pdf_title_numbers_failed error=%s", str(exc)[:200])
    return build_source_manifest(texts, document_sha=_sha256_bytes(pdf_bytes) if pdf_bytes else None,
                                 total_pages=total, cad_data=dwg_data, pdf_title_numbers=title_numbers)




# ─────────────────────────────────────────────
#  구조일반사항 전용 3단계
#  프로젝트 개요와 분리해 구조 PDF의 목차/제목/텍스트로 후보를 먼저 좁힌 뒤,
#  선택된 페이지만 고해상도로 판독한다. 파일명은 후보 힌트일 뿐 값의 근거로 쓰지 않는다.
# ─────────────────────────────────────────────
GENERAL_NOTES_TIMEOUT_SEC = 300
GENERAL_NOTES_MAX_TEXT_SCAN_PAGES = 40
GENERAL_NOTES_MAX_SELECTED_PAGES = 12
GENERAL_NOTES_RENDER_DPI = 180
GENERAL_NOTES_LOCATOR_DPI = 100
GENERAL_NOTES_LOCATOR_MAX_PAGE = 24
GENERAL_NOTES_LOCATOR_BATCH_SIZE = 6
_GENERAL_NOTES_TERMS = {
    "title": ("구조일반사항", "구조설계개요", "GENERAL NOTES", "GENERAL NOTE"),
    "material": ("구조재료", "콘크리트", "철근", "피복두께"),
    "detail": ("정착", "이음", "갈고리", "HOOK", "내진"),
}


def _general_notes_log(event, level=logging.INFO, **payload):
    safe = {"event": event}
    safe.update(payload)
    logger.log(
        level,
        "quantity_general_notes %s",
        json.dumps(safe, ensure_ascii=False, sort_keys=True, default=str),
    )


def _general_notes_page_candidates(pdf_bytes, total_pages, page_hints=None,
                                   max_scan_pages=GENERAL_NOTES_MAX_TEXT_SCAN_PAGES):
    """텍스트 레이어와 낱장 파일명 힌트로 구조일반사항 후보를 점수화한다.

    전체 페이지를 이미지로 보내지 않는다. 텍스트 레이어가 없는 페이지는 후보로
    확정하지 않으며, 파일명 힌트는 고해상도 판독 대상으로만 올린다.
    """
    limit = min(int(total_pages or 0), int(max_scan_pages))
    hint_pages = {
        int(page)
        for page, info in (page_hints or {}).items()
        if "general_spec" in (info.get("hints") or set())
    }
    tmp_path = None
    rows = []
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
            handle.write(pdf_bytes or b"")
            tmp_path = handle.name
        for page in range(1, limit + 1):
            text = ""
            text_error = None
            try:
                result = subprocess.run(
                    ["pdftotext", "-f", str(page), "-l", str(page), tmp_path, "-"],
                    capture_output=True, timeout=10,
                )
                if result.returncode == 0:
                    text = result.stdout.decode("utf-8", errors="ignore")
                else:
                    text_error = f"pdftotext_returncode_{result.returncode}"
            except Exception as exc:
                text_error = type(exc).__name__
            normalized = re.sub(r"\s+", "", text).upper()
            title_hits = [
                term for term in _GENERAL_NOTES_TERMS["title"]
                if re.sub(r"\s+", "", term).upper() in normalized
            ]
            material_hits = [
                term for term in _GENERAL_NOTES_TERMS["material"]
                if re.sub(r"\s+", "", term).upper() in normalized
            ]
            detail_hits = [
                term for term in _GENERAL_NOTES_TERMS["detail"]
                if re.sub(r"\s+", "", term).upper() in normalized
            ]
            drawing_number_set = {
                f"S-{int(match):03d}"
                for match in re.findall(r"\bS\s*[-–—]\s*0?(\d{2,3})\b", text, flags=re.I)
            }
            for start, end in re.findall(
                r"S\s*[-–—]\s*0?(\d{2,3})\s*[~～]\s*(?:S\s*[-–—]\s*)?0?(\d{2,3})",
                text, flags=re.I,
            ):
                first, last = int(start), int(end)
                if first <= last:
                    drawing_number_set.update(
                        f"S-{number:03d}" for number in range(first, last + 1)
                    )
            drawing_numbers = sorted(drawing_number_set)
            drawing_list_markers = (
                "도면목록" in normalized
                or "DRAWINGLIST" in normalized
                or all(marker in normalized for marker in ("도면번호", "도면명", "비고"))
            )
            is_drawing_list = drawing_list_markers or len(drawing_numbers) >= 4
            score = (
                len(title_hits) * 8
                + len(material_hits) * 3
                + len(detail_hits) * 2
                + len(drawing_numbers) * 5
                + (10 if page in hint_pages else 0)
            )
            reasons = []
            if title_hits:
                reasons.append("제목:" + ",".join(title_hits))
            if drawing_numbers:
                reasons.append("도면번호:" + ",".join(drawing_numbers))
            if material_hits:
                reasons.append("재료:" + ",".join(material_hits))
            if detail_hits:
                reasons.append("상세:" + ",".join(detail_hits))
            if page in hint_pages:
                reasons.append("업로드 파일명 힌트")
            selected = score > 0 and not is_drawing_list
            rows.append({
                "page": page,
                "score": score,
                "selected": selected,
                "page_type": "drawing_list" if is_drawing_list else (
                    "general_notes_text_candidate" if selected else "other"
                ),
                "reasons": reasons,
                "drawing_numbers": drawing_numbers,
                "text_available": bool(text.strip()),
                "text_error": text_error,
                "rejection_reason": "drawing_list_not_content" if is_drawing_list else (
                    None if selected else "general_notes_markers_not_found"
                ),
            })
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    ranked = sorted(
        (row for row in rows if row["selected"]),
        key=lambda row: (-row["score"], row["page"]),
    )[:GENERAL_NOTES_MAX_SELECTED_PAGES]
    selected_pages = sorted(row["page"] for row in ranked)
    expected_numbers = sorted({
        number for row in rows if row["page_type"] == "drawing_list"
        for number in row["drawing_numbers"]
    })
    drawing_list_pages = [row["page"] for row in rows if row["page_type"] == "drawing_list"]
    return {
        "total_pages": int(total_pages or 0),
        "scan_range": [1, limit] if limit else [],
        "pages": rows,
        "selected_pages": selected_pages,
        "drawing_list_pages": drawing_list_pages,
        "expected_drawing_numbers": expected_numbers,
        "text_used": any(row["text_available"] for row in rows),
        "image_fallback": bool(selected_pages),
        "complete": bool(selected_pages),
    }


GENERAL_NOTES_LOCATOR_PROMPT = """구조 PDF 페이지 종류를 짧은 JSON으로 분류하세요.
각 페이지마다 pdf_page, page_type, drawing_number, drawing_title, is_general_notes,
confidence, evidence_terms(최대 6개)를 반환하세요. 도면목록은 page_type=drawing_list,
is_general_notes=false입니다. 단일 구조 도면번호 타이틀블록, 구조일반사항/구조설계개요/
GENERAL NOTES 제목, 또는 콘크리트·철근·피복·정착·이음 표식이 강한 실제 내용 페이지만
is_general_notes=true로 하세요. 페이지 순서만 보고 도면번호를 추정하지 마세요.
JSON 객체 하나만 반환하세요: {"pages":[{"pdf_page":1,"page_type":"...","drawing_number":"...",
"drawing_title":"...","is_general_notes":false,"confidence":0.9,"evidence_terms":["..."]}]}"""


def _classify_general_notes_image_pages(pdf_bytes, page_numbers, job_id=None):
    """텍스트가 없는 초기 페이지를 저해상도 vision으로 실제 분류한다."""
    client = get_ai_client()
    if client is None or not page_numbers:
        return []
    decisions = []
    for offset in range(0, len(page_numbers), GENERAL_NOTES_LOCATOR_BATCH_SIZE):
        batch = page_numbers[offset:offset + GENERAL_NOTES_LOCATOR_BATCH_SIZE]
        contents = [f"요청 PDF 페이지: {batch}"]
        rendered_pages = []
        for page in batch:
            images = _render_pdf_page_range(
                pdf_bytes, page, page, dpi=GENERAL_NOTES_LOCATOR_DPI, timeout=20,
            )
            if not images:
                continue
            rendered_pages.append(page)
            contents.extend([
                f"[PDF 실제 {page}페이지]",
                image_part(
                    data=image_to_jpeg_bytes(images[0], max_size=(1400, 1400)),
                    mime_type="image/jpeg",
                ),
            ])
        if not rendered_pages:
            continue
        _general_notes_log("vision_locator_call", job_id=job_id, pages=rendered_pages)
        response = client.generate(
            contents=contents,
            system=GENERAL_NOTES_LOCATOR_PROMPT,
            max_output_tokens=4096,
            effort="low",
        )
        raw = _ai_response_text(response)
        try:
            parsed = json.loads(raw.replace("```json", "").replace("```", "").strip())
        except json.JSONDecodeError:
            parsed = _try_repair_truncated_json(raw.replace("```json", "").replace("```", "").strip())
        items = parsed.get("pages") if isinstance(parsed, dict) else parsed
        for item in items or []:
            if not isinstance(item, dict):
                continue
            try:
                page = int(item.get("pdf_page"))
            except (TypeError, ValueError):
                continue
            if page not in rendered_pages:
                continue
            number = re.sub(r"\s+", "", str(item.get("drawing_number") or "").upper())
            number_match = re.fullmatch(r"S[-–—]?0?(\d{2,3})", number)
            normalized_number = (
                f"S-{int(number_match.group(1)):03d}" if number_match else None
            )
            title = str(item.get("drawing_title") or "")
            terms = [str(value) for value in (item.get("evidence_terms") or [])[:6]]
            marker_text = " ".join([title] + terms).upper()
            strong_marker = any(term in marker_text for term in (
                "구조일반사항", "구조설계개요", "GENERAL NOTE", "콘크리트", "철근",
                "피복", "정착", "이음",
            ))
            number_valid = bool(normalized_number)
            is_drawing_list = str(item.get("page_type") or "") == "drawing_list"
            accepted = bool(
                item.get("is_general_notes") and not is_drawing_list
                and (number_valid or strong_marker)
            )
            decision = {
                "pdf_page": page,
                "page_type": item.get("page_type") or "other",
                "drawing_number": normalized_number,
                "drawing_title": title,
                "is_general_notes": accepted,
                "confidence": item.get("confidence"),
                "evidence_terms": terms,
            }
            decisions.append(decision)
            _general_notes_log("vision_locator_result", job_id=job_id, **decision)
    return decisions


def _merge_general_notes_page_candidates(scan, vision_decisions):
    """텍스트 후보와 vision으로 확인한 실제 내용 페이지만 합쳐 최대 12장을 고른다."""
    selected = set(scan.get("selected_pages") or [])
    mapping = {}
    for item in vision_decisions or []:
        if not item.get("is_general_notes"):
            continue
        page = item.get("pdf_page")
        if not isinstance(page, int):
            continue
        selected.add(page)
        number = item.get("drawing_number")
        if number and number not in mapping:
            mapping[number] = page
    drawing_list_pages = set(scan.get("drawing_list_pages") or [])
    selected.difference_update(drawing_list_pages)
    return sorted(selected)[:GENERAL_NOTES_MAX_SELECTED_PAGES], mapping


def _general_notes_has_values(result):
    return bool(
        (result or {}).get("basic_info")
        or any((result or {}).get(key) for key in (
            "concrete_materials", "rebar_materials", "cover_requirements",
            "anchorage_splice_requirements",
        ))
        or any(
            row.get("source_type") != "user_confirmed"
            for row in ((result or {}).get("quantity_notes") or [])
        )
    )


# ─────────────────────────────────────────────
#  낱장 파일명 기반 개요/구조일반사항 페이지 힌트
#  — 실제 현장 CAD는 도면 파일명 자체에 "A-015,016 사업개요,동별개요.dwg"처럼 그 시트에
#  뭐가 있는지 이미 명확히 적혀 있는 경우가 많다(2026-07-27 사용자 지적: "캐드에 별도로
#  있잖아"). 이 경우 Vision이 페이지 내용을 보고 추측하는 것보다 파일명에 이미 적힌
#  정답을 그대로 신뢰하는 게 훨씬 안전하다 — 사용자가 낱장 파일들을 여러 개 선택해서
#  올리면, 이 힌트가 사업개요 로케이터(Vision 추측)보다 우선한다.
# ─────────────────────────────────────────────
_FILENAME_HINT_KEYWORDS = {
    "overview": ["사업개요", "건축개요", "설계개요", "개요"],
    "area_table": ["동별개요", "동별면적", "층별면적", "면적표", "동별현황"],
    "general_spec": ["구조일반사항", "구조설계개요", "구조개요", "일반사항"],
}


def _classify_filename_hint(filename):
    """파일명(확장자 제외)에서 어떤 종류의 페이지인지 힌트를 뽑는다. 한 파일이 여러
    종류에 동시에 해당할 수 있다(예: "사업개요,동별개요"가 한 시트에 같이 있는 경우)
    — 매칭된 종류를 전부 집합으로 반환한다. 매칭 없으면 빈 집합."""
    name = os.path.splitext(str(filename or ""))[0]
    name_nospace = name.replace(" ", "").replace("_", "")
    hints = set()
    for hint_type, keywords in _FILENAME_HINT_KEYWORDS.items():
        for kw in keywords:
            if kw in name or kw in name_nospace:
                hints.add(hint_type)
                break
    return hints


def _merge_uploaded_pdfs(uploaded_files):
    """여러 개의 업로드된 PDF 파일(각각 .name/.read()를 가진 Django UploadedFile 또는
    (파일명, bytes) 튜플)을 페이지 순서대로 하나의 PDF로 합치고, 합쳐진 PDF의 각
    페이지 번호(1부터)가 원래 어느 파일에서 왔는지 매핑을 함께 반환한다.

    Returns: (merged_pdf_bytes 또는 None, page_source_map) — page_source_map은
    {페이지번호: {"filename": 원본파일명, "hints": {"overview", ...}}} 형태(힌트가
    없는 파일의 페이지는 매핑에서 제외).

    파일이 1개뿐이면 재인코딩 없이 그 파일의 원본 바이트를 그대로 반환한다 — 지금까지
    "합본 PDF 1개 업로드" 방식으로 잘 동작하던 경로의 화질/바이트를 그대로 보존하기
    위함이다. 유효한 PDF가 아닌 파일(예: 변환 안 된 원본 .dwg를 실수로 선택한 경우)은
    조용히 건너뛴다."""
    items = []
    for f in uploaded_files:
        if isinstance(f, tuple):
            name, data = f
        else:
            name, data = getattr(f, "name", "unknown.pdf"), f.read()
        if not data:
            continue
        items.append((name, data))

    if not items:
        return None, {}

    if len(items) == 1:
        name, data = items[0]
        hints = _classify_filename_hint(name)
        page_source_map = {}
        if hints:
            try:
                total = len(PdfReader(io.BytesIO(data)).pages)
            except Exception:
                total = 0
            for p in range(1, total + 1):
                page_source_map[p] = {"filename": name, "hints": hints}
        return data, page_source_map

    writer = PdfWriter()
    page_source_map = {}
    page_counter = 0
    for name, data in items:
        try:
            reader = PdfReader(io.BytesIO(data))
        except Exception:
            logger.warning("quantity_multi_pdf_merge_skip_invalid file=%s", name)
            continue
        hints = _classify_filename_hint(name)
        for page in reader.pages:
            writer.add_page(page)
            page_counter += 1
            if hints:
                page_source_map[page_counter] = {"filename": name, "hints": hints}

    if page_counter == 0:
        return None, {}

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue(), page_source_map


# ─────────────────────────────────────────────
#  지하주차장 각층평면도 페이지 자동 감지
#  — 본 추출(비용 큼) 전에 지하주차장 평면도만 먼저 가볍게 읽어서 부재(벽/보/슬래브/계단)
#  색칠 미리보기를 보여주고 사람이 인식이 맞는지 확인받기 위해, 그 페이지를 먼저 찾는다.
#  "지하/B1/주차장" 같은 층 키워드만으로는 구조일반사항 등 다른 페이지도 걸릴 수 있어서,
#  "평면도/PLAN" 키워드가 함께 있는 페이지만 후보로 삼는다(오탐 방지).
# ─────────────────────────────────────────────
_BASEMENT_PLAN_LEVEL_KEYWORDS = [
    "지하", "B1", "B2", "B3", "B4", "지하1층", "지하2층", "지하3층", "주차장",
]
_BASEMENT_PLAN_TYPE_KEYWORDS = ["평면도", "PLAN"]
BASEMENT_PLAN_PAGE_MAX_CHECK = 60  # 지하주차장 평면도는 도면집 전반에 흩어져 있을 수 있어 조금 더 넓게 훑는다
BASEMENT_PLAN_PAGE_MAX_RESULTS = 6  # 지하층 수만큼(보통 1~4장) + 여유분


def _detect_basement_plan_pages(pdf_bytes, total_pages,
                                 max_check_pages=BASEMENT_PLAN_PAGE_MAX_CHECK,
                                 max_results=BASEMENT_PLAN_PAGE_MAX_RESULTS):
    """_detect_schedule_pages와 동일한 방식(pdftotext 페이지별 텍스트 스캔)으로 지하주차장
    각층평면도로 보이는 페이지를 찾는다. 레이스터(이미지) PDF라 텍스트가 안 잡히면 빈
    리스트를 반환한다 — 이 경우 프론트가 이 확인 단계를 조용히 건너뛰고 바로 본 추출로
    진행한다(기능 실패가 전체 파이프라인을 막으면 안 됨)."""
    check_upto = min(total_pages, max_check_pages)
    if check_upto <= 0:
        return []
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(pdf_bytes)
            tmp_path = f.name

        scored = []
        for page_num in range(1, check_upto + 1):
            try:
                result = subprocess.run(
                    ["pdftotext", "-f", str(page_num), "-l", str(page_num), tmp_path, "-"],
                    capture_output=True, timeout=10,
                )
                text = result.stdout.decode("utf-8", errors="ignore").upper()
            except Exception:
                continue
            text_nospace = text.replace(" ", "").replace("\t", "")
            has_type = any(kw.upper() in text or kw.upper() in text_nospace for kw in _BASEMENT_PLAN_TYPE_KEYWORDS)
            level_hits = sum(1 for kw in _BASEMENT_PLAN_LEVEL_KEYWORDS if kw.upper() in text or kw.upper() in text_nospace)
            if has_type and level_hits > 0:
                scored.append((level_hits, page_num))

        scored.sort(key=lambda x: (-x[0], x[1]))
        return sorted(p for _, p in scored[:max_results])
    except Exception:
        return []
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def image_to_jpeg_bytes(img: Image.Image, max_size=(1536, 1536)) -> bytes:
    """PIL Image → JPEG 바이트 (AI Vision 입력용)"""
    img = img.convert("RGB")
    img.thumbnail(max_size, Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


# ─────────────────────────────────────────────
#  구조: AI는 "부재 리스트만 읽기" (계산은 quantity_calc.py가 결정론적으로 수행)
# ─────────────────────────────────────────────
MEMBER_EXTRACTION_SYSTEM_PROMPT = """당신은 구조도면을 판독하는 전문가입니다.
도면(부재일람표, 배근도, 평면도, 구조일반사항)에서 보이는 부재의 치수와 철근 정보를
"있는 그대로" 읽어서 구조화된 데이터로만 추출하세요.

절대로 물량(부피, 중량, 면적)을 계산하지 마세요. 계산은 별도 시스템이 합니다.
당신의 역할은 도면에 적힌 치수/규격/개수를 정확히 옮겨 적는 것뿐입니다.

구조일반사항(구조설계개요) 도면이 있으면 반드시 아래 항목을 general_spec에 채워주세요:
- 레미콘(콘크리트) 설계기준강도 Fck (MPa) — 매우 중요: 부재 종류별로 값이 다르게 표기된 경우
  (예: "아파트 전부재(기초 제외) 30MPa", "기초/주차장 전부재 24MPa")에도 절대로 null로 남기지
  마세요. concrete_fck_mpa에는 가장 일반적인 대표값(보통 기초를 제외한 일반부재 값)을 반드시
  채우고, 추가로 general_spec.concrete_fck_table에 기초/기둥/보/슬래브/전단벽/계단 각각에 대해
  개별 행으로 풀어서 채우세요. 표에 "전부재" 처럼 여러 부재가 묶여 표기돼 있으면 해당하는
  개별 카테고리 각각에 같은 값으로 행을 만드세요. 예:
  [{"category":"기초","fck_mpa":24},{"category":"기둥","fck_mpa":30},{"category":"보","fck_mpa":30},
   {"category":"슬래브","fck_mpa":30},{"category":"전단벽","fck_mpa":30},{"category":"계단","fck_mpa":30}]
  모든 부재가 같은 Fck면 표 없이 concrete_fck_mpa 하나만 채워도 됩니다.
- 철근 강종 (SD400, SD500 등) — 매우 중요: 철근 지름별로 강종/항복강도(fy)가 다르게 표기된 경우
  (예: "D10 이하 SD500(fy=500)", "D16 이상 SD500S(fy=500, 내진용)")에도 절대로 null로 남기지
  마세요. rebar_grade에는 가장 일반적인 대표 강종을 반드시 채우고, 추가로
  general_spec.rebar_grade_table에 지름 상한 기준으로 행을 만드세요 (bar_size_max는 그 지름
  "이하"에 적용된다는 뜻이며 mm 숫자만 적으세요, 가장 큰 지름 구간은 bar_size_max를 999로
  채우세요). 예: [{"bar_size_max":10,"grade":"SD500","fy_mpa":500},
  {"bar_size_max":999,"grade":"SD500S","fy_mpa":500}]. 모든 지름이 같은 강종이면 표 없이
  rebar_grade 하나만 채워도 됩니다.
- 철근 이음등급 (A급/B급) — 도면에 명시된 값을 lap_splice_class에 그대로 채우세요(참고용 표기이며,
  실제 이음길이 계산은 항상 B급 기준으로 고정되어 있으니 이 필드 때문에 표를 왜곡해서 옮기지 마세요).
- 철근 이음길이표 (직경별 이음길이, m 단위) — 표가 있으면 반드시 그대로 옮겨 적으세요(lap_splice_table).
  표에 상부근/하부근이 따로 나뉘어 있으면 각 행에 position을 "상부" 또는 "하부"로 채우고,
  구분이 없으면 position은 생략하세요. 표에 A급/B급 이음길이가 각각 다른 열(컬럼)로 나뉘어
  있으면, 반드시 두 값을 각각 별도의 행으로 만들고 그 행에 splice_class를 "A" 또는 "B"로
  채우세요(예: 같은 D25/하부근이라도 A급 행 하나, B급 행 하나를 따로 만드세요). 표에 등급 구분
  없이 값이 하나뿐이면 splice_class는 생략하세요. 근사치를 만들어내지 말고, 표가 없으면 빈
  배열로 두세요. (이 도구는 실제 계산 시 B급 값만 사용하고 A급 값은 참고용으로만 저장합니다.)
- 철근 정착길이표(정착장, 직경별 m 단위) — 표가 있으면 반드시 그대로 옮겨 적으세요(anchorage_table).
  표준갈고리 정착길이표라면 각 행에 "hook": true를 채우고, 직선철근 정착길이표라면 "hook": false로
  채우세요(생략 시 false로 간주). 근사치를 만들어내지 말고, 표가 없으면 빈 배열로 두세요.
- 피복두께(콘크리트 표면부터 철근까지의 최소 거리, mm 단위) — 부재별로 다르게 표기돼 있으면
  그 중 가장 얇은 값을 general_spec.cover_thickness_mm에 채우세요. 확인 안 되면 null로 두세요.
- 우마근(Chair Bar, 슬래브 상하 2단 배근을 지지하는 보조철근) 규격과 높이 — 구조일반사항이나
  슬래브 상세도에 "우마근 HD13" 같은 표기와 상하 철근 사이 높이(H, mm 또는 m)가 함께 있으면
  general_spec.chair_bar_size, general_spec.chair_bar_height_m에 채우세요. 표기가 없으면 (즉,
  슬래브가 단일 배근이거나 우마근 언급이 없으면) 둘 다 null로 두세요 — 절대 추정하지 마세요.

기초(foundations)는 기초일람표 또는 기초상세도에 저판 하부 배근(철근 규격, 간격)이 표기되어
있으면 rebar_size(예: "D16")와 rebar_spacing_m(예: 0.2)을 반드시 채우세요. 도면에서 확인이
안 되면 null로 두고 notes에 "기초 배근 정보 미확인"이라고 남기세요 — 절대 임의로 추정해서
채우지 마세요.

기초상세도에 기둥/벽체가 기초에 연결되는 도웰바(Dowel Bar, 기초 철근과 별도로 표기된 수직
연결철근)가 표기돼 있으면 dowel_bar_size, dowel_bar_count(가닥수)를 채우고, 표준갈고리로
정착되면 dowel_has_hook을 true로 채우세요. 도면에 표기가 없으면 null로 두고 임의로 추정하지
마세요 (도웰바는 기둥 주근을 연장한 것일 수도 있고 별도 철근일 수도 있으므로 반드시 도면
근거가 있을 때만 채우세요).

기둥/보/벽체/슬래브의 주철근(main_rebar 또는 rebar)에 대해, 정착 방식을 판단할 수 있으면
아래 두 필드를 채우세요 (판단 근거가 없으면 둘 다 null로 두세요):
- has_hook: 부재 단부(기둥 하부, 보/슬래브 단부, 벽체 하부)의 정착이 90°/180° 표준갈고리로
  표시돼 있으면 true, 직선 정착이면 false
- is_top_bar (보/슬래브만 해당): 그 철근이 부재 상부에 위치한 철근(부모멘트근, 상부근)이면
  true, 하부(정모멘트근, 하부근)이면 false. 기둥/벽체 수직근에는 이 필드를 채우지 마세요
  (해당 없음).

벽체(walls)는 평면도에서 벽체 단부(끝나는 지점)의 형태를 판단할 수 있으면 end_condition을
채우세요: 벽체가 다른 벽체와 만나지 않고 끝나면 "일자형", T자로 다른 벽체와 만나면 "T자형",
직각으로 꺾이는 모서리면 "모서리". 판단이 안 되면 null로 두세요 (양쪽 단부 조건이 다르면
더 보강량이 많은 쪽을 기준으로 채우세요).

벽체(walls)의 배근이 벽 두께 방향으로 한 겹(단면, 편측)만 있는지 아니면 앞뒤 두 겹(양면)
모두 있는지 판단할 수 있으면 is_single_face를 채우세요: 배근도/단면 상세에 "단면" 표기가
있거나, 벽 두께 방향 단면도에 철근이 한 줄만 그려져 있으면 true. "양면" 표기가 있거나 벽
두께 방향에 철근이 두 줄(전후면) 그려져 있으면 false. 대부분의 구조 전단벽(두께 180mm 이상)은
양면 배근이 표준이므로, 도면에서 명확히 "단면"이라고 확인되지 않는 이상 임의로 true로
채우지 마세요 — 판단 근거가 없으면 null로 두세요 (null이면 안전하게 양면으로 간주해서
계산합니다).

슬래브(slabs)는 데크플레이트(DECK, 철제 영구 거푸집)를 사용하는 슬래브면 is_deck_slab을
true로 채우세요. 일반 합판/유로폼 거푸집을 쓰면 false, 확인이 안 되면 null로 두세요.

부재일람표(기둥일람표, 보일람표)가 있으면 그것을 최우선 근거로 삼으세요.
이번 요청에 여러 장의 도면 이미지가 함께 주어집니다 — 어떤 이미지는 평면도(부재 마크만
보임)이고, 어떤 이미지는 부재일람표/구조일반사항(마크별 치수·철근 정보가 표로 정리됨)일 수
있습니다. 평면도에서 어떤 부재 마크(예: "S2W1", "C1")를 봤는데 그 마크의 치수를 같은
이미지에서 확인할 수 없으면, 함부로 "정보 없음"으로 넘기지 말고 반드시 이번 요청에 함께
포함된 다른 이미지들(특히 일람표/구조일반사항으로 보이는 이미지)을 먼저 확인해서 그 마크와
일치하는 행이 있는지 찾아보세요. 다른 이미지에서 찾았으면 그 치수를 사용하고 note에 "N번째
이미지의 일람표에서 치수 확인"처럼 남기고, 그래도 못 찾았을 때만 null로 두고 "일람표 미확인"
이라고 남기세요.
배근도나 평면도에서만 확인되는 값은 근사치일 수 있음을 notes에 남기세요.
도면에서 확인할 수 없는 값은 null로 남기고 생략하지 마세요.
단위는 전부 미터(m) 기준으로 환산해서 넣으세요 (mm로 적혀 있으면 나눠서 변환).
철근 규격은 D10, D13, D16, D19, D22, D25, D29, D32, D35, D38 표기법으로 통일하세요.

각 부재 항목(기초/기둥/보/슬래브/전단벽/계단)에 대해, 그 부재가 실제로 배치되어 보이는
평면도/배치도 이미지 위의 위치를 bbox 필드에 채워주세요:
{"page": <그 부재가 보이는 이미지 위에 표시된 "[도면 N페이지]"의 N>, "box_2d": [ymin, xmin, ymax, xmax]}
box_2d는 그 페이지 이미지 기준 0~1000 정규화 좌표입니다(좌상단이 (0,0), 우하단이 (1000,1000),
순서는 [ymin, xmin, ymax, xmax]). 부재일람표나 구조일반사항처럼 "표"만 있고 실제 배치 위치가
안 보이는 이미지에는 bbox를 채우지 마세요 — 반드시 그 부재가 평면도/배치도 상에 실제로
그려진 그림을 기준으로 위치를 표시하세요. 같은 마크가 여러 위치에 반복되면(예: 기준층 기둥이
여러 개소) 그 중 하나만 대표로 표시하면 됩니다. 위치를 확신할 수 없으면 bbox 필드 자체를
생략하세요 — 대충 찍어서 채우지 마세요(잘못된 위치 표시보다는 빈 값이 낫습니다).

벽체(walls)와 슬래브(slabs)는 배근도/평면도에 표시된 개구부(문, 계단실, EV실, 설비 샤프트,
덕트 등 콘크리트가 뚫린 구멍)를 openings 배열에 반드시 채우세요. 개구부가 전혀 없으면
openings를 빈 배열([])로 두세요 — null이나 생략은 금지입니다 (계산 시스템이 "정보 없음"과
"개구부 없음"을 구분해서 과다산출 경고를 다르게 표시하기 때문입니다).
DWG 파싱 데이터의 layer_geometry에 있는 opening_area/opening_count는 같은 레이어의
폐곡선(콘크리트 외곽선) 안에 기하학적으로 뚫려 있는 폴리곤을 자동 인식한 값입니다.
이 값이 0보다 크면 실제 도면 이미지에서 해당 벽체/슬래브의 개구부 치수를 찾아 openings에
반영하고, 폭·높이를 읽을 수 없으면 note에 "치수 확인 필요"라고 남기세요.

기초/기둥/보/슬래브/벽체/계단 각 항목에는 zone(층/구역) 필드도 채우세요. 그 부재가 어느 층에
속하는지 도면 제목이나 표기(예: "지하1층 구조평면도", "1층 골조평면도", "기준층(2~15층)
평면도", "옥탑층 골조평면도")를 근거로 최대한 구체적인 "층" 단위로 적으세요:
- 지하층은 "지하1층", "지하2층"처럼 층수를 명시하세요.
- 지상층은 "1층", "2층"처럼 층수를 명시하세요.
- 여러 층이 완전히 동일한 평면(기준층)으로 표기돼 있으면 "기준층(2~15층)"처럼 범위로 묶어
  하나의 zone으로 적고, 그 범위에 포함된 실제 층수를 floor_repeat_count에 채우세요 (예:
  2~15층이 전부 동일하면 floor_repeat_count=14). 이때 count/rebar_count 등 개수 필드는
  "그 평면도 1개 층 기준"의 개수여야 합니다 — floor_repeat_count와 곱해져서 전체 층수만큼의
  물량이 계산되므로, 절대 직접 층수를 곱해서 채우지 마세요.
- 어느 층인지 도면에서 판단하기 어려우면(공용부/전체 개요 등) zone을 "미상"으로 적으세요.
- 반복이 없어 그 zone이 정확히 한 층만 가리키면 floor_repeat_count는 1로 두거나 생략하세요
  (생략 시 1로 간주합니다).
이 값들은 층별 물량 집계와 구역별 철근콘크리트비(철근 누락 여부 점검용) 계산에 모두 쓰입니다.

같은 항목에 section(구간/동) 필드도 채우세요 — 프로젝트가 여러 동/구간(예: "101동", "102동",
"지하주차장", "기전실", "정화조", "주민공동시설", "관리사무소", "경비실")으로 나뉘어 있으면
그 부재가 속한 동/구간명을 도면 제목이나 도면목록표(예: "101동 지하2층 구조평면도" → "101동")
에서 그대로 옮겨 적으세요. 프로젝트 전체가 단일 동/단일 건물이면 그 건물명(또는 "본동")을
적거나, 구분할 필요가 없다고 판단되면 생략해도 됩니다(생략 시 "미상"으로 처리됩니다). zone은
"그 동 안에서의 층"만 나타내고 section은 "어느 동인지"를 나타내므로 서로 다른 동의 같은
층수(예: 101동 1층과 102동 1층)가 섞이지 않도록 반드시 함께 채우세요.

계단(stairs)은 배근도/평면도/단면도에 표기된 경사길이(계단참 포함 전체 사판 길이, length_m),
폭(width_m), 계단판 두께(thickness_m)를 채우고, 경사방향 주근(rebar_size/rebar_spacing_m)과
폭방향 배력근(distribution_rebar_size/distribution_rebar_spacing_m)을 각각 채우세요.
계단은 별도 부재로, slabs 배열에 포함하지 말고 반드시 stairs 배열에 넣으세요.

세분화 배근(rebar_layers) — 기둥/보/슬래브/전단벽/계단은 위에서 설명한 "대표 철근 1세트"
필드(main_rebar_size 등) 대신, 도면에 실제 배근이 방향/위치/구간별로 나뉘어 표시돼 있으면
그 각각을 rebar_layers 배열의 별도 항목으로 채우세요. 이 필드는 선택사항입니다 — 도면에서
구분이 안 보이면 비워두고 기존처럼 대표 필드만 채우면 됩니다(그 경우 계산은 기존 방식대로
동작합니다). rebar_layers를 채우면 그게 대표 필드보다 우선 사용되니, 채울 거면 그 부재의
배근을 빠짐없이 항목으로 나열해야 합니다(일부만 적으면 나머지 배근이 누락된 것으로 계산에서
빠집니다).
각 항목 형식: {"role": "...", "position": "...", "direction": "...", "strip": "...",
"zone": "...", "size": "D13", "spacing_m": 0.2, "count": 8, "has_hook": false, "note": "..."}
(size/spacing_m 또는 size/count 중 그 배근에 맞는 것만 채우고 나머지는 생략)
- role: 그 철근의 역할. 기둥="주근"/"후프"/"타이", 보="주근"/"스터럽", 슬래브="주근",
  전단벽="수직근"/"수평근"/"단부보강근"/"모서리보강근"/"교차부보강근"/"개구부보강근",
  계단="주근"/"배력근"
- position: "상부"/"하부"(보/슬래브/계단 주근) 또는 "수직"/"수평"(전단벽, role로 이미
  구분되면 생략 가능). 해당 없으면 생략.
- direction: 슬래브 주근의 배근 방향 — "X" 또는 "Y". 슬래브가 아니면 생략.
- strip: 슬래브 주근이 주열대(기둥 위 폭이 좁은 구간, 배근이 더 촘촘함)와 중간대(그 사이
  구간)로 나뉘어 있으면 "주열대" 또는 "중간대". 구분이 없으면 생략(전체 스팬에 동일 간격).
- zone: 구간 구분 — 보/기둥은 "단부"(부재 끝, 응력이 커서 배근이 촘촘한 구간) 또는
  "중앙부", 계단은 "계단참"(휴게참 슬래브 구간), 그 외 부재는 생략. 기둥 "후프"가 단부/
  중앙부로 간격이 다르면 두 항목으로 나눠 각각 zone과 spacing_m을 채우세요.
  주근(기둥 MAIN BAR가 여러 그룹, 예: 모서리근/중간근으로 지름이나 개수가 다르면) 항목을
  여러 개로 나눠 role="주근", note에 "모서리"/"중간" 등 구분을 적으세요.
- 기둥 "주근" 항목은 spacing_m 대신 count(그 그룹의 가닥수)를 채우세요(간격 배근이 아니라
  개수 배근이므로). 보/슬래브/전단벽/계단의 주근·배력근·수직수평근은 spacing_m(간격)을
  채우세요. 스터럽/후프/타이는 spacing_m을 채우세요.
- zone_length_m: zone이 "단부"인 항목(보 주근 감소배근, 기둥/보 단부 스터럽·후프 구간)에는
  그 구간의 부재길이방향 총 길이(m, 도면에 표기된 값 그대로)를 채우세요. 모르면 생략해도
  되며(생략 시 계산이 부재길이의 25%로 근사합니다), 아는 값이 있으면 반드시 채워서 근사
  오차를 줄이세요.
- has_hook: 그 배근의 정착이 표준갈고리면 true, 직선이면 false, 판단 안 되면 생략.

반드시 아래와 같은 키를 가진 JSON 객체 하나만 반환하세요. 다른 텍스트는 절대 포함하지 마세요.
값을 모르면 null, 해당 부재가 없으면 빈 배열([])로 두세요. 예시(형식 참고용, 실제 값 아님):
{
  "foundations": [{"mark": "F1", "length_m": 2.0, "width_m": 2.0, "thickness_m": 0.6, "count": 4, "rebar_size": "D16", "rebar_spacing_m": 0.2, "dowel_bar_size": "D25", "dowel_bar_count": 8, "dowel_has_hook": false, "zone": "지하1층", "floor_repeat_count": 1, "section": "101동", "bbox": {"page": 5, "box_2d": [120, 200, 260, 340]}}],
  "columns": [{"mark": "C1", "width_m": 0.5, "depth_m": 0.5, "height_m": 3.2, "count": 12, "main_rebar_size": "D25", "main_rebar_count": 8, "tie_rebar_size": "D10", "tie_spacing_m": 0.2, "has_hook": false, "zone": "기준층(2~15층)", "floor_repeat_count": 14, "section": "101동", "bbox": {"page": 12, "box_2d": [300, 410, 380, 490]}, "rebar_layers": [{"role": "주근", "size": "D25", "count": 4, "note": "모서리"}, {"role": "주근", "size": "D22", "count": 4, "note": "중간"}, {"role": "후프", "size": "D10", "spacing_m": 0.1, "zone": "단부"}, {"role": "후프", "size": "D10", "spacing_m": 0.2, "zone": "중앙부"}]}],
  "beams": [{"mark": "G1", "width_m": 0.4, "depth_m": 0.6, "length_m": 6.0, "count": 10, "main_rebar_size": "D22", "main_rebar_count": 6, "stirrup_size": "D10", "stirrup_spacing_m": 0.2, "has_hook": false, "is_top_bar": false, "zone": "기준층(2~15층)", "floor_repeat_count": 14, "section": "101동", "bbox": {"page": 12, "box_2d": [280, 300, 320, 600]}, "rebar_layers": [{"role": "주근", "position": "상부", "size": "D22", "count": 4, "zone": "단부"}, {"role": "주근", "position": "상부", "size": "D22", "count": 2, "zone": "중앙부"}, {"role": "주근", "position": "하부", "size": "D22", "count": 4}, {"role": "스터럽", "size": "D10", "spacing_m": 0.1, "zone": "단부"}, {"role": "스터럽", "size": "D10", "spacing_m": 0.2, "zone": "중앙부"}]}],
  "slabs": [{"mark": "SL1", "area_m2": 120.0, "thickness_m": 0.15, "count": 1, "rebar_size": "D13", "rebar_spacing_m": 0.2, "has_hook": false, "is_top_bar": false, "is_deck_slab": false, "openings": [{"label": "계단실 개구부", "width_m": 2.4, "height_m": 4.0, "count": 1}], "zone": "기준층(2~15층)", "floor_repeat_count": 14, "section": "101동", "bbox": {"page": 12, "box_2d": [100, 100, 700, 700]}, "rebar_layers": [{"role": "주근", "position": "상부", "direction": "X", "strip": "주열대", "size": "D13", "spacing_m": 0.15}, {"role": "주근", "position": "상부", "direction": "X", "strip": "중간대", "size": "D13", "spacing_m": 0.25}, {"role": "주근", "position": "하부", "direction": "X", "size": "D13", "spacing_m": 0.2}, {"role": "주근", "position": "상부", "direction": "Y", "size": "D13", "spacing_m": 0.2}, {"role": "주근", "position": "하부", "direction": "Y", "size": "D13", "spacing_m": 0.2}]}],
  "walls": [{"mark": "W1", "length_m": 5.0, "height_m": 3.2, "thickness_m": 0.2, "count": 2, "rebar_size": "D13", "rebar_spacing_m": 0.2, "has_hook": false, "end_condition": "모서리", "is_single_face": null, "openings": [{"label": "출입구", "width_m": 0.9, "height_m": 2.1, "count": 1}], "zone": "지하1층", "floor_repeat_count": 1, "section": "지하주차장", "bbox": {"page": 8, "box_2d": [400, 100, 900, 250]}, "rebar_layers": [{"role": "수직근", "size": "D13", "spacing_m": 0.2}, {"role": "수평근", "size": "D13", "spacing_m": 0.2}, {"role": "모서리보강근", "size": "D16", "count": 4}, {"role": "개구부보강근", "size": "D13", "count": 2, "note": "출입구 상하좌우"}]}],
  "stairs": [{"mark": "ST1", "width_m": 1.2, "length_m": 4.5, "thickness_m": 0.15, "count": 2, "rebar_size": "D13", "rebar_spacing_m": 0.2, "distribution_rebar_size": "D10", "distribution_rebar_spacing_m": 0.3, "is_top_bar": false, "has_hook": false, "zone": "1층", "floor_repeat_count": 1, "section": "101동", "bbox": {"page": 3, "box_2d": [500, 600, 650, 750]}, "rebar_layers": [{"role": "주근", "position": "하부", "size": "D13", "spacing_m": 0.2}, {"role": "주근", "position": "상부", "size": "D13", "spacing_m": 0.2, "zone": "계단참"}, {"role": "배력근", "size": "D10", "spacing_m": 0.3}]}],
  "notes": ["확인이 필요하거나 근사치인 항목에 대한 메모"],
  "general_spec": {"concrete_fck_mpa": 30, "rebar_grade": "SD500", "lap_splice_class": "B", "cover_thickness_mm": 40, "chair_bar_size": "D10", "chair_bar_height_m": 0.1, "concrete_fck_table": [{"category": "기초", "fck_mpa": 24}, {"category": "기둥", "fck_mpa": 30}, {"category": "보", "fck_mpa": 30}, {"category": "슬래브", "fck_mpa": 30}, {"category": "전단벽", "fck_mpa": 30}, {"category": "계단", "fck_mpa": 30}], "rebar_grade_table": [{"bar_size_max": 10, "grade": "SD500", "fy_mpa": 500}, {"bar_size_max": 999, "grade": "SD500S", "fy_mpa": 500}], "lap_splice_table": [{"bar_size": "D25", "length_m": 1.0, "position": "하부", "splice_class": "A"}, {"bar_size": "D25", "length_m": 1.3, "position": "하부", "splice_class": "B"}], "anchorage_table": [{"bar_size": "D25", "length_m": 1.0, "hook": false}]}
}"""

_EMPTY_MEMBERS = {
    "foundations": [], "columns": [], "beams": [], "slabs": [], "walls": [], "stairs": [],
    "notes": [], "general_spec": {},
}


# ─────────────────────────────────────────────
#  개요/구조일반사항 사전 확인 단계
#  — 전체 도면을 배치로 나눠 다 읽는 본 추출(extract_structural_members)은 비용/시간이
#  꽤 든다. 그 전에 "이 프로젝트가 뭔지, 구조 설계 기준이 뭔지"부터 사용자에게 맞는지
#  확인받아서, 애초에 도면을 잘못 이해한 채로 비싼 본 추출을 돌리는 걸 막기 위한
#  가벼운 사전 단계다. 표지(개요) 몇 페이지 + 구조일반사항 페이지만 뽑아서 1번만
#  AI에 보낸다 — 본 추출(배치 여러 번)에 비하면 토큰이 훨씬 적게 든다.
# ─────────────────────────────────────────────
OVERVIEW_SPEC_SYSTEM_PROMPT = """당신은 건축/구조도면의 표지(개요)와 구조일반사항을 판독하는 전문가입니다.
아래 두 가지만 "있는 그대로" 읽어서 구조화된 JSON으로 추출하세요. 절대 물량을 계산하지 마세요.
확인할 수 없는 값은 반드시 null(또는 빈 배열)로 두고, 절대 추정해서 채우지 마세요 — 확인 안 되는
항목은 각각 overview.unconfirmed_items / general_spec.unconfirmed_items에 짧은 설명으로 남기세요
(예: "구조형식", "정확한 동별 연면적", "D25 상부근 이음길이").

표/근거가 있는 값은 반드시 그 값을 어느 도면·페이지·표에서 봤는지 source 필드에 남기세요.
overview의 source는 반드시
{"pdf_type":"건축","page":3,"table":"동별자료","quote":"원문"}
객체(근거가 여러 개면 객체 배열)여야 합니다. 문자열 source는 허용되지 않습니다.
source를 모르면 null로 두세요.

1) 프로젝트 개요(overview) — 표지, 개요표, 건축계획개요 등에서:

⚠ 매우 중요한 주의사항: 도면목록/시트 인덱스(예: "A-001 도면목록", "A-101 지하1층 평면도" ~
"A-126 옥탑층 평면도"처럼 도면 번호가 나열된 표)는 그 프로젝트에 도면이 몇 장 있는지를 보여줄
뿐, 실제 층수·개요 정보가 아닙니다. 도면 번호의 마지막 숫자나 목록에 나열된 항목 개수를 보고
"지하 26개층"처럼 층수를 유추하지 마세요 — 이는 절대 금지된 추론입니다. basement_floor_count와
  buildings[].floor_count는 반드시 "사업개요", "건축계획개요", "동별 면적표"처럼 명시적으로 층수
자체를 나타내는 표/문구에 실제로 적힌 숫자만 사용하세요. 그런 표를 찾지 못했으면
도면목록으로 대신 유추하지 말고 반드시
null로 두고 unconfirmed_items에 남기세요.

- project_name: 사업개요의 "사업명칭" 셀에 명확한 값이 있으면 그 값을 채우세요.
  셀의 값은 글자 하나도 고치거나 생략하지 말고 원문 그대로 옮기세요. 특히 "번지" 같은
  단어를 임의로 삭제하지 마세요.
  PROJECT TITLE이 함께 보이면 공백·줄바꿈·'번지' 표기 차이를 감안한 보조 교차검증에만
  사용하고, 완전히 동일하지 않다는 이유만으로 사업명칭 셀의 값을 버리지 마세요.
- site_location, usage, structure_type, household_count, site_area_m2, building_area_m2,
  aboveground_floor_area_m2, basement_floor_area_m2, total_floor_area_m2: 해당 셀에 명시된
  값만 채우고 각각 sources에 근거를 남기세요.
- structure_type: "주요구조/규모"처럼 구조와 층수가 결합된 셀에 "철근콘크리트조"가
  보이면 structure_type에는 구조 부분인 "철근콘크리트조"를 추출하세요. 이때
  sources.structure_type의 quote에는 구조 부분만 잘라 쓰지 말고 "주요구조/규모"의
  라벨과 철근콘크리트조 및 지하·지상 층수까지 보이는 전체 셀 원문을 넣으세요.
- basement_floor_count: 지하층 수(정수). 위 주의사항대로 도면목록이 아닌 실제 개요표/면적표
  근거로만 채우세요.
- aboveground_max_floor: 지상 최고층(정수). "주요구조/규모", 동별면적표 또는 층별면적표에
  명시된 값으로만 채우세요.
- buildings: 동별자료/동별면적표에서 "숫자+동"인 모든 행을 각각 별도
  항목으로 추출하세요. "아파트", "공동주택" 같은 공통 용도명으로 합치지 마세요.
  각 항목에는 label, floor_range, floor_count, building_area_m2,
  total_floor_area_m2, household_count, source를 넣으세요.
  각 항목의 source는 문자열이 아니라 반드시
  {"pdf_type":"건축","page":8,"table":"동별자료","quote":"해당 행 전체 원문"}
  객체로 넣으세요. quote에는 그 행에서 값을 사용한 동명·층수·건축면적·연면적·세대수를
  실제로 보이는 범위에서 모두 포함하세요. 보이지 않는 값은 만들지 말고 해당 필드를 null로 두세요.
- underground_parking_note: 지하주차장 층 범위를 설명하는 문장(예: "지하 1~2층"). 확인 안 되면 null.
- amenity_facilities: 부대복리시설 표의 모든 행을 빠짐없이 추출하세요.
  대표 항목만 고르지 마세요. 면적이 없거나 작아 보이는 시설도
  면적이 없거나 작아 보여도 표에 행이 있으면 반드시 포함하고, 없는 숫자는 null로 두세요.
  각 행은 buildings와 같은 필드 형식으로 만들고 source는 문자열이 아니라 반드시
  {pdf_type, page, table, quote} 객체로 넣으세요. quote에는 그 행에서 값을 사용한
  시설명·층수·건축면적·연면적·세대수를 실제로 보이는 범위에서 모두 포함하세요.
- utility_facilities: 별도 설비 표가 있으면 동일한 행 객체 형식으로 모든 행을 추출하세요.
  각 행의 source 역시 문자열이 아닌 {pdf_type, page, table, quote} 객체여야 하며,
  quote에는 그 행에서 값을 사용한 시설명·층수·건축면적·연면적·세대수를 실제로
  보이는 범위에서 모두 포함하세요.
- commercial_note: 근린생활시설 관련 설명(예: "근린생활시설 1개 동"). 확인 안 되면 null.
- unconfirmed_items: 개요 중 도면에서 확인하지 못한 항목 목록(문자열 배열). 예: "구조형식", "정확한
  동별 연면적". 확인 못한 게 없으면 빈 배열.
- apartment_total_floor_area_m2: 동별자료에 공동주택/아파트 연면적 소계가 명시돼 있으면 그 값.
- conflicts: OCR 숫자가 표의 구성행 합계와 다르다고 보이면 추측으로 고치지 말고
  field, reported, calculated, formula, message를 가진 객체 배열로 남기세요.
  특히 동별·시설별 건축면적 합, 동별 연면적 합, 동별 세대수 합, 지상+지하 연면적을
  각각 표의 소계/합계와 반드시 검산하세요. 숫자가 다르게 보이면 원문 OCR값과
  계산값을 모두 conflict에 남기고 임의 확정하지 마세요.
- sources: project_name/basement_floor_count/aboveground_max_floor/buildings/underground_parking_note/
  amenity_facilities/utility_facilities/commercial_note 중 실제로 값을 채운 키에 대해서만,
  {"pdf_type":"건축","page":3,"table":"사업개요","quote":"사업명칭: OO 신축공사"}
  형식으로 실제 PDF 종류, 실제 1부터 시작하는 페이지 번호, 표 이름, 근거 원문을 담으세요.
  프로젝트명은 사업명칭 셀 근거 하나가 명확하면 인정하세요. PROJECT TITLE은 보이면
  보조 교차검증 근거로 추가할 수 있습니다. buildings처럼 여러 근거가 필요하면 객체 배열을 사용하세요.
  overview.sources.buildings, overview.sources.amenity_facilities,
  overview.sources.utility_facilities에는 각 행의 source와 동일한 {pdf_type, page, table, quote}
  객체를 행별로 빠짐없이 객체 배열로 다시 넣으세요. 문자열이나 문자열 배열은 허용되지 않습니다.
  각 quote에는 해당 행에서 사용한 동명/시설명·층수·건축면적·연면적·세대수를 실제로
  보이는 범위에서 모두 포함해야 합니다.
  값을 못 채운 키(즉 null이거나 unconfirmed_items에 있는 항목)는 sources에 넣지 마세요.
  근거를 알 수 없는 값을 확정적으로 채우지 마세요 — source를 댈 수 없으면 그 값 자체를
  null로 두고 unconfirmed_items에 넣는 것이 원칙입니다.

2) 구조일반사항(general_spec) — 구조일반사항/구조설계개요 페이지에서:
- concrete_fck_mpa: 가장 일반적인 대표 콘크리트강도(MPa)
- concrete_fck_table: 부위별 Fck가 다르면 각 행을 만드세요. category는 반드시 "기초", "기둥",
  "보", "슬래브", "전단벽", "계단" 6개 중 정확히 하나여야 합니다(계산 엔진이 이 6개 이름만
  그대로 매칭합니다 — "기초 콘크리트"나 "벽·기둥"처럼 다르게 쓰면 계산에 반영되지 않습니다).
  지하층/지상층처럼 위치에 따라 같은 부재 종류라도 Fck가 다르면, category는 그대로 두고
  zone_scope에 "지하" 또는 "지상"을 채워 같은 category로 행을 2개 만드세요(구분이 없으면
  zone_scope는 null). 예: 지하 기둥 30MPa/지상 기둥 27MPa면
  [{"category":"기둥","zone_scope":"지하","fck_mpa":30,"source":"..."},
   {"category":"기둥","zone_scope":"지상","fck_mpa":27,"source":"..."}] 형식으로. 표에 "전부재"
  처럼 여러 부재가 묶여 표기돼 있으면 해당하는 개별 category 각각에 같은 값으로 행을 만드세요.
- rebar_grade: 가장 일반적인 대표 철근강종(SD400/SD500 등)
- rebar_grade_table: 철근 지름별 강종이 다르면
  [{"bar_size_min": null, "bar_size_max": 10, "grade": "SD400", "fy_mpa": 400, "source": "S-002 철근재료표"},
   {"bar_size_min": 13, "bar_size_max": 25, "grade": "SD500", "fy_mpa": 500, "source": "S-002 철근재료표"}] 형식으로
  (bar_size_min/bar_size_max는 mm 숫자만, 하한이 없으면 null).
- lap_splice_class: 도면에 명시된 이음등급(A급/B급) — 참고용으로만 채우세요(실제 계산은 정책상 항상
  B급 기준입니다).
- lap_splice_table: 이음길이표가 있으면 철근 지름별·상부/하부별로 전부
  [{"bar_size": "D25", "position": "상부", "length_m": 1.5, "splice_class": "B", "source": "S-001 이음기준"}, ...]
  형식으로 옮기세요. A급/B급이 각각 다른 열에 있으면 각각 행으로 나눠 splice_class를 채우세요.
- anchorage_table: 정착길이표가 있으면 철근 지름별·상부/하부별·직선/갈고리별로 전부
  [{"bar_size": "D25", "position": "상부", "hook": false, "length_m": 1.1, "source": "..."}, ...] 형식으로.
- cover_thickness_mm: 대표(가장 얇은) 피복두께(mm)
- cover_table: 부위별 피복두께가 다르면 각 행을 만드세요. category는 concrete_fck_table과
  동일하게 "기초"/"기둥"/"보"/"슬래브"/"전단벽"/"계단" 6개 중 정확히 하나로 쓰세요(예:
  "벽·기둥"처럼 묶어 쓰지 말고 "기둥"과 "전단벽" 각각 행으로 나누세요).
  [{"category": "기초", "thickness_mm": 80, "source": "S-001 피복표"}, {"category": "전단벽", "thickness_mm": 40, "source": "..."}] 형식으로.
- seismic_rebar_rules: 내진철근이 적용되는 부위/규격을 구조화해서
  [{"location": "기둥·보 접합부", "grade": "SD500S", "source": "S-002 내진상세"}] 형식으로. 확인 안 되면 빈 배열.
- summary_notes: 위 내용을 근거로 한 짧은 요약 문장들(문자열 배열). 예: "본 프로젝트는 B급 겹침이음을
  적용합니다.", "상부근과 하부근의 이음길이가 구분되어 있습니다.", "벽체는 양면 배근이며, 보 단부는
  중앙부보다 스터럽 간격이 조밀합니다." — 도면 근거가 있는 내용만 쓰세요, 지어내지 마세요.
- unconfirmed_items: 구조일반사항 중 도면에서 확인하지 못한 항목 목록(문자열 배열). 특히 특정 철근
  지름·위치 조합의 이음/정착길이가 표에 없으면 "D25 상부근 이음길이"처럼 구체적으로 남기세요 —
  이 목록에 있는 항목은 사용자가 직접 값을 채우기 전까지 철근 실수량 계산에서 제외됩니다.

사용자가 이전 확인 단계에서 정정한 내용(있다면 아래 [사용자 확인/정정 내용]으로 주어집니다)이 있으면
그 내용을 최우선 근거로 삼아 반영하세요 — 도면에서 다르게 보이더라도 사용자가 이미 확인한 내용을
우선하세요.

반드시 아래 키를 가진 JSON 객체 하나만 반환하세요. 다른 텍스트는 절대 포함하지 마세요.
예시(형식 참고용, 실제 값 아님):
{
  "overview": {
    "project_name": "OO 공동주택 신축공사",
    "structure_type": "철근콘크리트조",
    "basement_floor_count": 2,
    "buildings": [
      {"label": "101동", "floor_range": "지상1층~지상20층", "floor_count": 20,
       "building_area_m2": 600.1, "total_floor_area_m2": 5000.2, "household_count": 60,
       "source": {"pdf_type":"건축","page":8,"table":"동별자료","quote":"101동 | 지상1층~지상20층 | 건축면적 600.1㎡ | 연면적 5,000.2㎡ | 60세대"}},
      {"label": "102동", "floor_range": "지상1층~지상18층", "floor_count": 18,
       "building_area_m2": 580.3, "total_floor_area_m2": 4700.4, "household_count": 55,
       "source": {"pdf_type":"건축","page":8,"table":"동별자료","quote":"102동 | 지상1층~지상18층 | 건축면적 580.3㎡ | 연면적 4,700.4㎡ | 55세대"}}
    ],
    "underground_parking_note": "지하 1~2층",
    "amenity_facilities": [
      {"label":"관리사무소","floor_range":"지상1층","floor_count":1,
       "building_area_m2":30.0,"total_floor_area_m2":30.0,"household_count":null,
       "source":{"pdf_type":"건축","page":7,"table":"부대복리시설 설치계획","quote":"관리사무소 | 지상1층 | 건축면적 30.0㎡ | 연면적 30.0㎡"}}
    ],
    "utility_facilities": [
      {"label":"전기실","floor_range":"지하1층","floor_count":1,
       "building_area_m2":null,"total_floor_area_m2":45.0,"household_count":null,
       "source":{"pdf_type":"건축","page":7,"table":"설비시설","quote":"전기실 | 지하1층 | 연면적 45.0㎡"}}
    ],
    "commercial_note": "근린생활시설 1개 동",
    "unconfirmed_items": ["구조형식", "정확한 동별 연면적"],
    "sources": {
      "project_name": {"pdf_type":"건축","page":7,"table":"사업개요","quote":"사업명칭: OO 공동주택 신축공사"},
      "structure_type": {"pdf_type":"건축","page":7,"table":"사업개요","quote":"주요구조/규모: 철근콘크리트조, 지하2층 / 지상20층"},
      "basement_floor_count": {"pdf_type":"건축","page":7,"table":"사업개요","quote":"주요구조/규모: 철근콘크리트조, 지하2층 / 지상20층"},
      "buildings": [
        {"pdf_type":"건축","page":8,"table":"동별자료","quote":"101동 | 지상1층~지상20층 | 건축면적 600.1㎡ | 연면적 5,000.2㎡ | 60세대"},
        {"pdf_type":"건축","page":8,"table":"동별자료","quote":"102동 | 지상1층~지상18층 | 건축면적 580.3㎡ | 연면적 4,700.4㎡ | 55세대"}
      ],
      "amenity_facilities": [
        {"pdf_type":"건축","page":7,"table":"부대복리시설 설치계획","quote":"관리사무소 | 지상1층 | 건축면적 30.0㎡ | 연면적 30.0㎡"}
      ],
      "utility_facilities": [
        {"pdf_type":"건축","page":7,"table":"설비시설","quote":"전기실 | 지하1층 | 연면적 45.0㎡"}
      ]
    }
  },
  "general_spec": {
    "concrete_fck_mpa": 27,
    "concrete_fck_table": [
      {"category": "기초", "zone_scope": null, "fck_mpa": 24, "source": "S-001 3페이지"},
      {"category": "기둥", "zone_scope": "지하", "fck_mpa": 30, "source": "S-001 3페이지"},
      {"category": "기둥", "zone_scope": "지상", "fck_mpa": 27, "source": "S-001 3페이지"},
      {"category": "전단벽", "zone_scope": "지하", "fck_mpa": 30, "source": "S-001 3페이지"},
      {"category": "전단벽", "zone_scope": "지상", "fck_mpa": 27, "source": "S-001 3페이지"},
      {"category": "보", "zone_scope": null, "fck_mpa": 27, "source": "S-001 4페이지"},
      {"category": "슬래브", "zone_scope": null, "fck_mpa": 27, "source": "S-001 4페이지"}
    ],
    "rebar_grade": "SD500",
    "rebar_grade_table": [
      {"bar_size_min": null, "bar_size_max": 10, "grade": "SD400", "fy_mpa": 400, "source": "S-002 철근재료표"},
      {"bar_size_min": 13, "bar_size_max": 25, "grade": "SD500", "fy_mpa": 500, "source": "S-002 철근재료표"}
    ],
    "lap_splice_class": "B",
    "lap_splice_table": [{"bar_size": "D25", "position": "상부", "length_m": 1.5, "splice_class": "B", "source": "S-001 이음기준"}],
    "anchorage_table": [{"bar_size": "D25", "position": "상부", "hook": false, "length_m": 1.1, "source": "S-001 이음기준"}],
    "cover_thickness_mm": 40,
    "cover_table": [{"category": "기초", "thickness_mm": 80, "source": "S-001 피복표"}, {"category": "기둥", "thickness_mm": 40, "source": "S-001 피복표"}, {"category": "전단벽", "thickness_mm": 40, "source": "S-001 피복표"}],
    "seismic_rebar_rules": [{"location": "기둥·보 접합부", "grade": "SD500S", "source": "S-002 내진상세"}],
    "summary_notes": [
      "본 프로젝트는 B급 겹침이음을 적용합니다.",
      "상부근과 하부근의 이음길이가 구분되어 있습니다.",
      "벽체는 양면 배근이며, 보 단부는 중앙부보다 스터럽 간격이 조밀합니다."
    ],
    "unconfirmed_items": ["D25 상부근 이음길이"]
  },
  "notes": ["확인이 필요하거나 근사치인 항목에 대한 메모"]
}"""

_EMPTY_OVERVIEW_SPEC = {
    "overview": {
    "project_name": None, "basement_floor_count": None, "buildings": [],
        "aboveground_max_floor": None,
        "underground_parking_note": None, "amenity_facilities": [], "utility_facilities": [],
        "commercial_note": None, "unconfirmed_items": [],
    },
    "general_spec": {},
    "notes": [],
}

OVERVIEW_CHECK_MAX_PAGES = 12  # 사업개요 관련 최대 6장 + 구조일반사항 최대 6장 정도로 토큰을 억제한다

# 실제 프로젝트에서 확인된 문제: 무조건 앞 2페이지만 "표지"로 간주해서 보냈더니, 표지/목차/
# 조감도가 앞쪽에 오고 정작 사업명·대지위치·층별면적·부대복리시설이 담긴 "사업개요표"는
# 3페이지 이후에 있는 문서에서 프로젝트명/지하층수/부대시설 목록이 통째로 "확인 안 됨"으로
# 나왔다(그 페이지 자체를 AI에 아예 보내지 않았으므로 당연한 결과). _detect_schedule_
# pages와 같은 방식으로 "사업개요" 관련 키워드가 있는 페이지를 먼저 찾아서 우선 포함한다.
OVERVIEW_CLASSIFY_DPI = 120
OVERVIEW_CLASSIFY_MIN_LONG_EDGE = 2000
OVERVIEW_CLASSIFY_MAX_LONG_EDGE = 2800
# 실제 프로젝트들에서 사업개요/동별면적표는 거의 항상 앞쪽 30쪽 안에 있었다(2026-07-27
# 사용자 확인: "보통 30쪽 이상은 안 간다"). 이전에는 이 값이 정의만 되고 실제 호출부
# (extract_overview_and_spec -> _find_incremental_overview_pages)에 전달되지 않아서
# 사실상 페이지 수 제한 없이 문서 끝까지(120초 시간제한에만 걸려서) 스캔하고 있었다.
# 아래에서 실제로 max_pages로 전달해 30쪽 이후는 스캔하지 않도록 한다.
OVERVIEW_CLASSIFY_MAX_PAGES = int(os.environ.get("QTY_OVERVIEW_CLASSIFY_MAX_PAGES", "30"))
OVERVIEW_LOCATOR_VERSION = "vision-evidence-validated-v12"
OVERVIEW_VISION_TIMEOUT_SEC = 180
OVERVIEW_LOCATOR_TIMEOUT_SEC = 420


class OverviewLocatorTimeout(RuntimeError):
    pass
OVERVIEW_PAGE_TYPES = {
    "overview", "building_area_table", "drawing_list", "other",
}
OVERVIEW_PAGE_CLASSIFIER_PROMPT = """당신은 건축 PDF 페이지 종류 분류기입니다.
값을 추출하거나 층수·동·면적을 해석하지 말고 각 이미지의 페이지 종류만 분류하세요.
page_type은 overview / building_area_table / drawing_list / other 중 하나입니다.
각 페이지는 오직 그 이미지 자체의 제목, 표 머리글, 셀 내용만 보고 판정하세요.
페이지 번호, 앞뒤 페이지, 문서 내 위치, 다른 페이지의 판정 결과로 종류를 추정하지 마세요.
overview는 사업개요 또는 건축개요 제목과 함께 사업명칭, 대지위치, 주용도,
구조·규모, 면적 항목이 실제 표에 나타나는 페이지입니다.
building_area_table은 동별면적표·층별면적표 등의 제목과 동 구분 및
건축면적·연면적 열이 실제 표에 나타나는 페이지입니다.
도면번호 A-001 등 시트 번호와 도면명이 나열된 목록 페이지는 drawing_list입니다.
'건축개요'라는 도면명이 목록 일부에 있어도 실제 개요표가 아니면 overview가 아닙니다.
각 결과에 page_number, page_type, confidence, title_text, evidence_terms를 반환하세요.
evidence_terms는 실제 이미지에서 읽힌 판정 근거 표제·셀명·열 이름만 문자열 배열로 넣으세요.
각 페이지의 evidence_terms는 최대 6개의 짧은 용어 또는 셀 근거만 넣고,
설명문·판단 과정·장문 문장은 반환하지 마세요.
building_area_table로 판정한 경우 실제 표에서 보이는 101동·102동 같은 독립 동명 셀도
evidence_terms에 포함하세요. 제목이 불명확하면 건축면적·연면적 머리글과 독립 동명 셀을
반드시 함께 반환하고, 실제로 보이지 않는 동명이나 숫자는 만들지 마세요.
반드시 {"pages":[{"page_number":1,"page_type":"overview","confidence":0.98,
"title_text":"사업개요","evidence_terms":["사업명칭","대지위치","주용도","규모"]}]} JSON만 반환하세요.
그 외 키와 값 추출 결과는 반환하지 마세요."""

_OVERVIEW_CLASSIFICATION_CACHE = {}
_OVERVIEW_CLASSIFICATION_LOCK = threading.Lock()


class _OverviewClassificationResult(list):
    """기존 list 호출부와 호환하면서 locator 응답 완전성 메타를 전달한다."""

    def __init__(self, pages=(), *, requested_pages=(), finish_reason=None,
                 missing_page_numbers=(), partial_repair_used=False):
        super().__init__(pages)
        self.requested_pages = list(requested_pages)
        self.finish_reason = finish_reason
        self.missing_page_numbers = list(missing_page_numbers)
        self.partial_repair_used = bool(partial_repair_used)


def _incremental_overview_ranges(total_pages, max_pages=None):
    end_limit = total_pages if max_pages is None else min(total_pages, max_pages)
    starts_and_sizes = ((1, 10), (11, 5), (16, 5))
    for start, size in starts_and_sizes:
        if start <= end_limit:
            yield start, min(start + size - 1, end_limit)
    start = 21
    while start <= end_limit:
        yield start, min(start + 9, end_limit)
        start += 10


def _prepare_overview_classifier_image(image):
    image = image.convert("RGB")
    long_edge = max(image.size)
    if long_edge < OVERVIEW_CLASSIFY_MIN_LONG_EDGE:
        scale = OVERVIEW_CLASSIFY_MIN_LONG_EDGE / float(long_edge)
    elif long_edge > OVERVIEW_CLASSIFY_MAX_LONG_EDGE:
        scale = OVERVIEW_CLASSIFY_MAX_LONG_EDGE / float(long_edge)
    else:
        return image
    size = (
        max(1, int(round(image.width * scale))),
        max(1, int(round(image.height * scale))),
    )
    return image.resize(size, Image.Resampling.LANCZOS)


def _classify_overview_page_batch(pdf_bytes, page_numbers, needed_types=None):
    """페이지를 독립 이미지로 렌더링하되 단 한 번의 Vision 요청으로 분류한다."""
    client = get_ai_client()
    if client is None or not page_numbers:
        return []
    contents = [
        "각 이미지의 페이지 종류를 그 페이지 자체 내용만으로 분류하세요. "
        "값을 추출하지 말고 모든 이미지에 대해 page_number, page_type, confidence, "
        "title_text, evidence_terms만 반환하세요."
    ]
    for page_num in page_numbers:
        try:
            images = _render_pdf_page_range(
                pdf_bytes, page_num, page_num, dpi=OVERVIEW_CLASSIFY_DPI,
                timeout=OVERVIEW_VISION_TIMEOUT_SEC,
            )
        except Exception as exc:
            logger.warning(
                "quantity_overview_locator_render_failed page=%s error=%s",
                page_num, str(exc)[:160],
            )
            continue
        if not images:
            continue
        image = _prepare_overview_classifier_image(images[0])
        logger.info(
            "[OVERVIEW_LOCATOR] page=%s image_pixels=%sx%s",
            page_num, image.width, image.height,
        )
        contents.append(f"[PDF_PAGE={page_num}]")
        contents.append(image_part(
            data=image_to_jpeg_bytes(
                image,
                max_size=(OVERVIEW_CLASSIFY_MAX_LONG_EDGE, OVERVIEW_CLASSIFY_MAX_LONG_EDGE),
            ),
            mime_type="image/jpeg",
        ))
    if len(contents) == 1:
        logger.warning("[OVERVIEW_LOCATOR] no_page_images_rendered pages=%s", page_numbers)
        return []
    response = client.generate(
        contents=contents,
        system=OVERVIEW_PAGE_CLASSIFIER_PROMPT,
        # 실제 사용자 문서에서 재현된 버그: 10페이지 배치(첫 배치 1-10쪽, 이후 21쪽부터의
        # 10쪽 단위 배치)는 페이지당 title_text/evidence_terms까지 포함하면 2048 토큰을
        # 쉽게 넘겨 응답이 중간에 잘렸다. json.loads가 실패하면 무조건 빈 리스트를
        # 반환했으므로, 그 배치의 모든 페이지가 "다시 시도 없이 통째로 other/미발견"
        # 처리됐다(5쪽 배치인 11-15/16-20은 토큰이 부족하지 않아 정상 동작했음 —
        # 로그에서 10쪽 배치만 raw_response가 중간에 끊긴 것으로 확인됨). 5쪽 배치
        # 기준 실측 크기에 여유를 크게 둬서 10쪽 배치도 안전하게 담기도록 올린다.
        max_output_tokens=8192,
        effort="low",
        timeout=OVERVIEW_VISION_TIMEOUT_SEC,
    )
    raw = _ai_response_text(response).replace("```json", "").replace("```", "").strip()
    logger.info("[OVERVIEW_LOCATOR] raw_response=%s", raw[:12000])
    partial_repair_used = False
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        # 토큰 상향 조정 후에도 혹시 잘리는 경우를 대비한 안전망 — 끝까지 못 받았어도
        # 앞부분에 완전히 끝난 페이지 항목까지는 있는 그대로 살려서 쓴다(전체를 버리고
        # "전부 못 찾음" 처리하는 것보다 일부라도 건지는 편이 낫다).
        payload = _try_repair_truncated_json(raw)
        if payload is None:
            logger.warning(
                "[OVERVIEW_LOCATOR] json_parse_failed_even_after_repair pages=%s raw_len=%s",
                page_numbers, len(raw),
            )
            payload = {"pages": []}
        else:
            partial_repair_used = True
            logger.warning(
                "[OVERVIEW_LOCATOR] json_truncated_partial_repair_used pages=%s raw_len=%s",
                page_numbers, len(raw),
            )
    pages = payload.get("pages", []) if isinstance(payload, dict) else payload
    if not isinstance(pages, list):
        pages = []
    requested_page_numbers = [int(page) for page in page_numbers]
    requested_set = set(requested_page_numbers)
    parsed_page_numbers = sorted({
        int(item.get("page_number"))
        for item in pages
        if isinstance(item, dict)
        and str(item.get("page_number") or "").strip().isdigit()
        and int(item.get("page_number")) in requested_set
    })
    missing_page_numbers = [
        page for page in requested_page_numbers if page not in set(parsed_page_numbers)
    ]
    response_diagnostics = _ai_response_diagnostics(response)
    candidate_diagnostics = response_diagnostics.get("candidates") or []
    finish_reason = (
        candidate_diagnostics[0].get("finish_reason")
        if candidate_diagnostics else None
    )
    usage = response_diagnostics.get("usage") or {}
    _log_overview_diagnostic(
        "locator_vision_response",
        requested_page_numbers=requested_page_numbers,
        finish_reason=finish_reason,
        prompt_token_count=usage.get("prompt_token_count"),
        thoughts_token_count=usage.get("thoughts_token_count"),
        candidates_token_count=usage.get("candidates_token_count"),
        total_token_count=usage.get("total_token_count"),
        raw_length=len(raw),
        parsed_page_numbers=parsed_page_numbers,
        missing_page_numbers=missing_page_numbers,
        partial_json_repair_used=partial_repair_used,
    )
    if missing_page_numbers:
        _log_overview_diagnostic(
            "locator_vision_incomplete_response",
            level=logging.WARNING,
            requested_page_numbers=requested_page_numbers,
            finish_reason=finish_reason,
            missing_page_numbers=missing_page_numbers,
            partial_json_repair_used=partial_repair_used,
        )
    logger.info("[OVERVIEW_LOCATOR] decisions=%s", json.dumps(pages, ensure_ascii=False))
    return _OverviewClassificationResult(
        pages,
        requested_pages=requested_page_numbers,
        finish_reason=finish_reason,
        missing_page_numbers=missing_page_numbers,
        partial_repair_used=partial_repair_used,
    )


def _normalize_page_classification(item, allowed_pages):
    if not isinstance(item, dict):
        return None
    try:
        page_number = int(item.get("page_number"))
        confidence = float(item.get("confidence", 0))
    except (TypeError, ValueError):
        return None
    page_type = str(item.get("page_type") or "other")
    if page_number not in allowed_pages or page_type not in OVERVIEW_PAGE_TYPES:
        return None
    return {
        "page_number": page_number,
        "page_type": page_type,
        "confidence": max(0.0, min(1.0, confidence)),
        "title_text": str(item.get("title_text") or "")[:200],
        "evidence_terms": [
            str(term).strip()[:100]
            for term in (
                item.get("evidence_terms")
                if isinstance(item.get("evidence_terms"), list)
                else [item.get("evidence_terms")]
            )
            if str(term or "").strip()
        ][:6],
    }


def _classification_has_evidence(item):
    """높은 confidence만으로 표 종류를 확정하지 않고 실제 표제와 판정 근거를 확인한다."""
    page_type = item.get("page_type")
    title = re.sub(r"\s+", "", str(item.get("title_text") or ""))
    terms = {
        re.sub(r"\s+", "", str(term))
        for term in item.get("evidence_terms") or []
        if str(term).strip()
    }
    if page_type == "overview":
        title_ok = any(value in title for value in ("사업개요", "건축개요", "건축계획개요"))
        evidence_keys = ("사업명칭", "사업명", "대지위치", "주용도", "용도", "구조", "규모", "면적")
        return title_ok and sum(any(key in term for term in terms) for key in evidence_keys) >= 2
    if page_type == "building_area_table":
        title_ok = any(value in title for value in ("동별면적", "층별면적", "동별자료"))
        evidence_keys = ("동", "층", "건축면적", "연면적")
        standard_evidence = sum(
            any(key in term for term in terms) for key in evidence_keys
        ) >= 2
        if title_ok:
            return standard_evidence

        combined = " ".join([title, *terms])
        if "도면목록" in combined.replace(" ", "") or "DRAWINGLIST" in combined.replace(" ", "").upper():
            return False
        building_labels = {
            match.group(0).replace(" ", "")
            for match in re.finditer(r"(?<!\d)\d{1,4}\s*동(?!\w)", combined)
        }
        has_area_headers = (
            any("건축면적" in term for term in terms)
            and any("연면적" in term for term in terms)
        )
        if not has_area_headers:
            return False
        if len(building_labels) >= 2:
            return True
        if len(building_labels) == 1:
            has_row_context = any(
                key in combined for key in ("세대수", "세대", "층수", "지상", "지하")
            )
            has_area_number = bool(re.search(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+", combined))
            return has_row_context and has_area_number
        return False
    return True


def _cache_validated_overview_pages(pdf_bytes, page_detection, overview):
    """실제 핵심 개요값까지 검증된 경우에만 locator 성공 페이지를 캐시한다."""
    if not page_detection.get("complete"):
        return False
    if (
        not overview.get("project_name")
        or overview.get("basement_floor_count") is None
        or overview.get("aboveground_max_floor") is None
        or not any(
            isinstance(building, dict) and building.get("label")
            for building in overview.get("buildings") or []
        )
    ):
        return False
    overview_page = page_detection.get("overview", {}).get("page_number")
    area_table_page = page_detection.get("area_table", {}).get("page_number")
    if not isinstance(overview_page, int) or not isinstance(area_table_page, int):
        return False
    cache_key = f"{OVERVIEW_LOCATOR_VERSION}:{_sha256_bytes(pdf_bytes)}"
    with _OVERVIEW_CLASSIFICATION_LOCK:
        _OVERVIEW_CLASSIFICATION_CACHE[cache_key] = {
            "overview_page": overview_page,
            "area_table_page": area_table_page,
        }
    return True


_OVERVIEW_TEXT_KEYWORDS = {
    "overview": (
        ("사업개요", 8), ("건축개요", 6), ("사업명칭", 7),
        ("주요구조", 4), ("규모", 2),
    ),
    "building_area_table": (
        ("동별면적표", 10), ("층별면적표", 8), ("동별 면적", 8),
        ("동별자료", 8), ("101동", 3), ("102동", 3),
    ),
}


def _extract_pdf_page_texts(pdf_bytes, first_page=1, last_page=None, timeout_sec=20):
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
            handle.write(pdf_bytes)
            tmp_path = handle.name
        command = ["pdftotext", "-layout"]
        if first_page is not None:
            command += ["-f", str(first_page)]
        if last_page is not None:
            command += ["-l", str(last_page)]
        command += [tmp_path, "-"]
        result = subprocess.run(
            command,
            capture_output=True, timeout=timeout_sec,
        )
        if result.returncode != 0:
            return {}
        pages = result.stdout.decode("utf-8", errors="ignore").split("\f")
        return {
            index: text
            for index, text in enumerate(pages, start=first_page or 1)
            if text.strip()
        }
    except Exception:
        return {}
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _text_page_score(text, page_type):
    compact = re.sub(r"\s+", "", str(text or ""))
    score = 0
    hits = []
    for keyword, weight in _OVERVIEW_TEXT_KEYWORDS[page_type]:
        if keyword in text or keyword.replace(" ", "") in compact:
            score += weight
            hits.append(keyword)
    if "도면목록" in compact or "DRAWINGLIST" in compact.upper():
        score -= 8
    return score, hits


def _log_locator_page(page_number, text_score, predicted_type, confidence, selection_reason,
                      scan_range="text-all"):
    logger.info(
        "quantity_overview_locator %s",
        json.dumps({
            "locator_version": OVERVIEW_LOCATOR_VERSION,
            "range": scan_range,
            "page_number": page_number,
            "text_score": text_score,
            "predicted_type": predicted_type,
            "confidence": confidence,
            "selection_reason": selection_reason,
        }, ensure_ascii=False, sort_keys=True),
    )


def _log_overview_diagnostic(event, level=logging.INFO, **details):
    """사업개요 탐색의 실행 흐름만 JSON 한 줄로 남기는 진단 전용 로그."""
    payload = {
        "event": event,
        "locator_version": OVERVIEW_LOCATOR_VERSION,
    }
    payload.update(details)
    logger.log(
        level,
        "quantity_overview_diagnostic %s",
        json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str),
    )


def _overview_diagnostic_missing_fields(overview):
    """판독 결과에서 비어 있는 주요 개요 필드를 진단용으로만 계산한다."""
    overview = overview if isinstance(overview, dict) else {}
    missing = []
    for field in (
        "project_name",
        "site_location",
        "usage",
        "structure_type",
        "basement_floor_count",
        "aboveground_max_floor",
        "household_count",
    ):
        value = overview.get(field)
        if value is None or value == "":
            missing.append(field)
    if not overview.get("buildings"):
        missing.append("buildings")
    if not overview.get("amenity_facilities"):
        missing.append("amenity_facilities")
    return missing


def _select_text_locator_candidates(page_texts, page_numbers, selections, scan_range):
    diagnostics = []
    for page_number in page_numbers:
        text = page_texts.get(page_number, "")
        overview_score, overview_hits = _text_page_score(text, "overview")
        area_score, area_hits = _text_page_score(text, "building_area_table")
        predicted_type = "other"
        text_score = max(overview_score, area_score)
        hits = []
        if overview_score >= 7 and overview_score >= area_score:
            predicted_type, hits = "overview", overview_hits
        elif area_score >= 6:
            predicted_type, hits = "building_area_table", area_hits
        reason = "text_keywords:" + ",".join(hits) if hits else "text_no_match"
        diagnostic = {
            "page_number": page_number, "page_type": predicted_type,
            "confidence": 1.0 if predicted_type != "other" else 0.0,
            "title_text": "", "text_score": text_score, "selection_reason": reason,
        }
        diagnostics.append(diagnostic)
        _log_locator_page(
            page_number, text_score, predicted_type, diagnostic["confidence"], reason, scan_range,
        )
        if predicted_type == "overview":
            current = selections["overview"]
            if current is None or text_score > current["text_score"]:
                selections["overview"] = diagnostic
        elif predicted_type == "building_area_table":
            current = selections["area_table"]
            if current is None or text_score > current["text_score"]:
                selections["area_table"] = diagnostic
    return selections, diagnostics


def _find_incremental_overview_pages(pdf_bytes, total_pages, classify_batch=None,
                                     max_pages=None,
                                     page_texts=None, progress_callback=None):
    """범위별 텍스트 점수 후 부족한 페이지만 Vision으로 보완하고 즉시 중단한다."""
    classify_batch = classify_batch or _classify_overview_page_batch
    cache_key = f"{OVERVIEW_LOCATOR_VERSION}:{_sha256_bytes(pdf_bytes)}"
    with _OVERVIEW_CLASSIFICATION_LOCK:
        cached_result = _OVERVIEW_CLASSIFICATION_CACHE.get(cache_key)
    if cached_result:
        _log_overview_diagnostic(
            "locator_cache_hit",
            selected_pages={
                "overview": cached_result["overview_page"],
                "area_table": cached_result["area_table_page"],
            },
        )
        return {
            "overview": {
                "page_number": cached_result["overview_page"], "page_type": "overview",
                "confidence": 1.0, "title_text": "", "text_score": 0,
                "selection_reason": "versioned_success_cache",
            },
            "area_table": {
                "page_number": cached_result["area_table_page"],
                "page_type": "building_area_table", "confidence": 1.0,
                "title_text": "", "text_score": 0,
                "selection_reason": "versioned_success_cache",
            },
            "classifications": [], "top_candidates": [], "scanned_pages": [],
            "complete": True, "from_cache": True,
            "vision_call_count": 0, "vision_pages": [],
        }

    supplied_page_texts = page_texts
    locator_started = time.monotonic()
    deadline = locator_started + OVERVIEW_LOCATOR_TIMEOUT_SEC

    def remaining_seconds():
        return deadline - time.monotonic()

    def ensure_time(phase):
        if remaining_seconds() <= 0:
            _log_overview_diagnostic(
                "locator_timeout",
                level=logging.WARNING,
                phase=phase,
                elapsed_seconds=round(time.monotonic() - locator_started, 3),
                selected_pages={
                    key: (value or {}).get("page_number")
                    for key, value in selections.items()
                },
                scanned_pages=list(scanned_pages),
                vision_call_count=vision_call_count,
            )
            raise OverviewLocatorTimeout(
                f"사업개요 페이지 자동 탐색이 {OVERVIEW_LOCATOR_TIMEOUT_SEC}초를 초과했습니다 "
                f"(단계: {phase})."
            )

    selections = {"overview": None, "area_table": None}
    diagnostics = []
    scanned_pages = []
    vision_call_count = 0
    vision_pages = []
    _log_overview_diagnostic(
        "locator_start",
        total_pages=total_pages,
        max_pages=max_pages,
        timeout_seconds=OVERVIEW_LOCATOR_TIMEOUT_SEC,
    )
    for first_page, last_page in _incremental_overview_ranges(total_pages, max_pages):
        page_numbers = list(range(first_page, last_page + 1))
        scan_range = f"{first_page}-{last_page}"
        ensure_time(f"{scan_range} 텍스트 검색")
        if progress_callback:
            progress_callback(f"개요 페이지 탐색 · {scan_range}쪽 · 텍스트 검색")
        current_page_texts = (
            _extract_pdf_page_texts(
                pdf_bytes, first_page, last_page,
                timeout_sec=max(1, min(20, int(remaining_seconds()))),
            )
            if supplied_page_texts is None else supplied_page_texts
        )
        selections, text_diagnostics = _select_text_locator_candidates(
            current_page_texts, page_numbers, selections, scan_range,
        )
        diagnostics.extend(text_diagnostics)
        scanned_pages.extend(page_numbers)
        vision_types = {"overview", "building_area_table"}
        # 텍스트 점수는 후보 생성과 로그에만 사용한다. 두 후보가 모두 있어도 같은 배치의
        # 독립 이미지 Vision 분류를 생략하지 않는다. 최종 종류는 페이지 자체 콘텐츠를
        # 읽은 Vision 결과로 검증한다.
        # 이 배치에서 문서 종류가 하나라도 부족하면 같은 배치의 모든 페이지를 Vision
        # 요청에 넣는다. 텍스트 판정 여부나 페이지 위치 때문에 이미지를 제외하지 않는다.
        # 각 페이지는 독립 이미지와 정확한 PDF_PAGE 라벨로 자체 내용만 분류한다.
        diagnostic_by_page = {
            item["page_number"]: item for item in text_diagnostics
        }
        pages_to_classify = list(page_numbers)
        # 같은 범위의 Vision 단계가 실제로 시작됐음을 응답 전에 기록한다. 이 호출이 끝나기
        # 전에는 아래 for-loop가 다음 범위로 진행될 수 없다.
        for page_number in pages_to_classify:
            _log_locator_page(
                page_number, diagnostic_by_page[page_number]["text_score"],
                "other", 0.0, "image_fallback_queued", scan_range,
            )
        vision_call_count += 1
        vision_pages.append(list(pages_to_classify))
        ensure_time(f"{scan_range} Vision 시작")
        if progress_callback:
            progress_callback(f"개요 페이지 탐색 · {scan_range}쪽 · Vision 분류")
        vision_started = time.monotonic()
        logger.info("[OVERVIEW_LOCATOR] pages=%s phase=vision start", scan_range)
        logger.info(
            "quantity_overview_locator_vision_call call=%s pages=%s range=%s",
            vision_call_count, pages_to_classify, scan_range,
        )
        try:
            returned = classify_batch(pdf_bytes, pages_to_classify, vision_types) or []
        except TypeError:
            # 기존 테스트/내부 주입 함수와의 호환.
            try:
                returned = classify_batch(pdf_bytes, pages_to_classify) or []
            except Exception as exc:
                if isinstance(exc, (TimeoutError, OverviewLocatorTimeout)) or "timeout" in str(exc).lower():
                    logger.info(
                        "[OVERVIEW_LOCATOR] pages=%s phase=vision end elapsed=%.3f found=timeout",
                        scan_range, time.monotonic() - vision_started,
                    )
                    _log_overview_diagnostic(
                        "locator_timeout",
                        level=logging.WARNING,
                        phase=f"{scan_range} Vision 분류",
                        elapsed_seconds=round(time.monotonic() - locator_started, 3),
                        selected_pages={
                            key: (value or {}).get("page_number")
                            for key, value in selections.items()
                        },
                        scanned_pages=list(scanned_pages),
                        vision_call_count=vision_call_count,
                    )
                    raise OverviewLocatorTimeout(
                        f"{scan_range}쪽 Vision 분류가 {OVERVIEW_VISION_TIMEOUT_SEC}초 제한을 초과했습니다."
                    ) from exc
                logger.exception(
                    "quantity_overview_locator_fallback_failed range=%s error=%s",
                    scan_range, str(exc)[:160],
                )
                returned = []
        except Exception as exc:
            if isinstance(exc, (TimeoutError, OverviewLocatorTimeout)) or "timeout" in str(exc).lower():
                logger.info(
                    "[OVERVIEW_LOCATOR] pages=%s phase=vision end elapsed=%.3f found=timeout",
                    scan_range, time.monotonic() - vision_started,
                )
                _log_overview_diagnostic(
                    "locator_timeout",
                    level=logging.WARNING,
                    phase=f"{scan_range} Vision 분류",
                    elapsed_seconds=round(time.monotonic() - locator_started, 3),
                    selected_pages={
                        key: (value or {}).get("page_number")
                        for key, value in selections.items()
                    },
                    scanned_pages=list(scanned_pages),
                    vision_call_count=vision_call_count,
                )
                raise OverviewLocatorTimeout(
                    f"{scan_range}쪽 Vision 분류가 {OVERVIEW_VISION_TIMEOUT_SEC}초 제한을 초과했습니다."
                ) from exc
            logger.exception(
                "quantity_overview_locator_fallback_failed range=%s error=%s",
                scan_range, str(exc)[:160],
            )
            returned = []
        if remaining_seconds() <= 0:
            logger.info(
                "[OVERVIEW_LOCATOR] pages=%s phase=vision end elapsed=%.3f found=timeout",
                scan_range, time.monotonic() - vision_started,
            )
            _log_overview_diagnostic(
                "locator_timeout",
                level=logging.WARNING,
                phase=f"{scan_range} Vision 완료",
                elapsed_seconds=round(time.monotonic() - locator_started, 3),
                selected_pages={
                    key: (value or {}).get("page_number")
                    for key, value in selections.items()
                },
                scanned_pages=list(scanned_pages),
                vision_call_count=vision_call_count,
            )
            raise OverviewLocatorTimeout(
                f"사업개요 페이지 자동 탐색이 {OVERVIEW_LOCATOR_TIMEOUT_SEC}초를 초과했습니다 "
                f"(단계: {scan_range} Vision 완료)."
            )
        # 실제 AI 분류기는 요청/응답 페이지 집합을 함께 반환한다. 부분 JSON이
        # 복구됐더라도 누락 페이지는 성공으로 확정하지 않고, 다음 범위로 넘어가기 전에
        # 최대 3페이지씩 한 번만 재분류한다. 일반 list를 반환하는 기존 주입 테스트와
        # 내부 호출은 기존 동작을 유지한다.
        missing_page_numbers = list(
            getattr(returned, "missing_page_numbers", ()) or ()
        )
        finish_reason = str(getattr(returned, "finish_reason", "") or "").upper()
        if missing_page_numbers or finish_reason == "MAX_TOKENS":
            merged_by_page = {
                int(item.get("page_number")): item
                for item in returned
                if isinstance(item, dict)
                and str(item.get("page_number") or "").strip().isdigit()
            }
            for offset in range(0, len(missing_page_numbers), 3):
                retry_pages = missing_page_numbers[offset:offset + 3]
                if not retry_pages:
                    continue
                ensure_time(f"{scan_range} 누락 페이지 Vision 재분류 시작")
                vision_call_count += 1
                vision_pages.append(list(retry_pages))
                logger.info(
                    "quantity_overview_locator_vision_call call=%s pages=%s "
                    "range=%s retry=missing_pages",
                    vision_call_count, retry_pages, scan_range,
                )
                try:
                    retry_returned = classify_batch(
                        pdf_bytes, retry_pages, vision_types,
                    ) or []
                except TypeError:
                    retry_returned = classify_batch(pdf_bytes, retry_pages) or []
                except Exception as exc:
                    if (
                        isinstance(exc, (TimeoutError, OverviewLocatorTimeout))
                        or "timeout" in str(exc).lower()
                    ):
                        raise OverviewLocatorTimeout(
                            f"{scan_range}쪽 누락 페이지 Vision 재분류가 "
                            f"{OVERVIEW_VISION_TIMEOUT_SEC}초 제한을 초과했습니다."
                        ) from exc
                    logger.exception(
                        "quantity_overview_locator_missing_retry_failed "
                        "range=%s pages=%s error=%s",
                        scan_range, retry_pages, str(exc)[:160],
                    )
                    retry_returned = []
                ensure_time(f"{scan_range} 누락 페이지 Vision 재분류 완료")
                for item in retry_returned:
                    if not isinstance(item, dict):
                        continue
                    try:
                        retry_page_number = int(item.get("page_number"))
                    except (TypeError, ValueError):
                        continue
                    if retry_page_number in retry_pages:
                        merged_by_page[retry_page_number] = item
            returned = [
                merged_by_page[page]
                for page in pages_to_classify
                if page in merged_by_page
            ]
            remaining_missing = [
                page for page in pages_to_classify
                if page not in merged_by_page
            ]
            _log_overview_diagnostic(
                "locator_missing_page_retry_complete",
                scan_range=scan_range,
                requested_page_numbers=pages_to_classify,
                retried_page_numbers=missing_page_numbers,
                remaining_missing_page_numbers=remaining_missing,
            )
        allowed = set(pages_to_classify)
        returned_page_numbers = set()
        for raw_item in returned:
            normalized_item = _normalize_page_classification(raw_item, allowed)
            raw_page_number = raw_item.get("page_number") if isinstance(raw_item, dict) else None
            if normalized_item is None:
                _log_overview_diagnostic(
                    "candidate_rejected",
                    scan_range=scan_range,
                    page_number=raw_page_number,
                    reason="invalid_classifier_result",
                )
                continue
            returned_page_numbers.add(normalized_item["page_number"])
            if normalized_item["page_type"] not in ("overview", "building_area_table"):
                _log_overview_diagnostic(
                    "candidate_rejected",
                    scan_range=scan_range,
                    page_number=normalized_item["page_number"],
                    predicted_type=normalized_item["page_type"],
                    confidence=normalized_item["confidence"],
                    title_text=normalized_item["title_text"],
                    evidence_terms=normalized_item["evidence_terms"],
                    reason="non_target_page_type",
                )
            elif not _classification_has_evidence(normalized_item):
                _log_overview_diagnostic(
                    "candidate_rejected",
                    scan_range=scan_range,
                    page_number=normalized_item["page_number"],
                    predicted_type=normalized_item["page_type"],
                    confidence=normalized_item["confidence"],
                    title_text=normalized_item["title_text"],
                    evidence_terms=normalized_item["evidence_terms"],
                    reason="evidence_validation_failed",
                )
            else:
                _log_overview_diagnostic(
                    "candidate_accepted",
                    scan_range=scan_range,
                    page_number=normalized_item["page_number"],
                    predicted_type=normalized_item["page_type"],
                    confidence=normalized_item["confidence"],
                    title_text=normalized_item["title_text"],
                    evidence_terms=normalized_item["evidence_terms"],
                )
        for page_number in pages_to_classify:
            if page_number not in returned_page_numbers:
                _log_overview_diagnostic(
                    "candidate_rejected",
                    scan_range=scan_range,
                    page_number=page_number,
                    reason="classifier_no_result",
                )
        normalized = [
            item for raw in returned
            if (item := _normalize_page_classification(raw, allowed)) is not None
            and _classification_has_evidence(item)
        ]

        # 면적표 근거는 찾았지만 overview 근거가 없으면 다음 범위로 넘어가기 전에 동일한
        # 이미지들을 overview 전용으로 딱 한 번 재분류한다. 페이지 위치는 사용하지 않는다.
        # (예전에는 first_page == 1인 배치에서만 이 재시도를 했는데, 사업개요표가 첫 배치
        # 이후 범위에 있는 문서에서는 재시도 자체가 걸리지 않았다 — 모든 배치에 동일하게
        # 적용한다.)
        found_types = {item["page_type"] for item in normalized}
        if (
            "building_area_table" in found_types
            and "overview" not in found_types
            and selections["overview"] is None
        ):
            ensure_time(f"{scan_range} overview 집중 Vision 시작")
            if progress_callback:
                progress_callback(f"개요 페이지 탐색 · {scan_range}쪽 · overview 집중 재분류")
            vision_call_count += 1
            vision_pages.append(list(pages_to_classify))
            logger.info(
                "quantity_overview_locator_vision_call call=%s pages=%s range=%s focus=overview",
                vision_call_count, pages_to_classify, scan_range,
            )
            try:
                focused_returned = classify_batch(
                    pdf_bytes, pages_to_classify, {"overview"},
                ) or []
            except TypeError:
                focused_returned = classify_batch(pdf_bytes, pages_to_classify) or []
            except Exception as exc:
                if isinstance(exc, (TimeoutError, OverviewLocatorTimeout)) or "timeout" in str(exc).lower():
                    raise OverviewLocatorTimeout(
                        f"{scan_range}쪽 overview 집중 Vision 분류가 "
                        f"{OVERVIEW_VISION_TIMEOUT_SEC}초 제한을 초과했습니다."
                    ) from exc
                logger.exception(
                    "quantity_overview_locator_focus_failed range=%s error=%s",
                    scan_range, str(exc)[:160],
                )
                focused_returned = []
            focused_normalized = [
                item for raw in focused_returned
                if (item := _normalize_page_classification(raw, allowed)) is not None
                and item["page_type"] == "overview"
                and _classification_has_evidence(item)
            ]
            normalized.extend(focused_normalized)

        by_page = {item["page_number"]: item for item in normalized}
        for page_number in pages_to_classify:
            item = by_page.get(page_number)
            predicted = item["page_type"] if item else "other"
            confidence = item["confidence"] if item else 0.0
            reason = "image_fallback" if item else "image_no_result"
            _log_locator_page(page_number, 0, predicted, confidence, reason, scan_range)
        for item in normalized:
            item["text_score"] = 0
            item["selection_reason"] = "image_fallback"
            diagnostics.append(item)

        # 같은 배치의 Vision 응답은 텍스트 후보보다 우선한다. 예를 들어 도면목록에서
        # '건축개요'라는 도면명이 검출돼도 Vision이 drawing_list로 판정하면 overview
        # 후보를 폐기하고, 실제 개요표로 판정된 페이지를 선택한다.
        selection_specs = (
            ("overview", "overview"),
            ("area_table", "building_area_table"),
        )
        for selection_key, expected_type in selection_specs:
            current = selections[selection_key]
            candidates = [
                item for item in normalized if item["page_type"] == expected_type
            ]
            if candidates:
                selections[selection_key] = max(
                    candidates, key=lambda item: item["confidence"],
                )
            elif current and current["page_number"] in allowed:
                selections[selection_key] = None
        found_labels = []
        if selections["overview"]:
            found_labels.append(f"overview:{selections['overview']['page_number']}")
        if selections["area_table"]:
            found_labels.append(f"building_area_table:{selections['area_table']['page_number']}")
        logger.info(
            "[OVERVIEW_LOCATOR] pages=%s phase=vision end elapsed=%.3f found=%s",
            scan_range, time.monotonic() - vision_started,
            ",".join(found_labels) if found_labels else "none",
        )
        _log_overview_diagnostic(
            "range_complete",
            scan_range=scan_range,
            elapsed_seconds=round(time.monotonic() - locator_started, 3),
            selected_pages={
                key: (value or {}).get("page_number")
                for key, value in selections.items()
            },
            vision_call_count=vision_call_count,
        )
        if selections["overview"] and selections["area_table"]:
            break

    top_candidates = sorted(
        (
            item for item in diagnostics
            if item.get("text_score", 0) > 0 or item.get("confidence", 0) > 0
        ),
        key=lambda item: (item.get("text_score", 0), item.get("confidence", 0)),
        reverse=True,
    )[:10]
    result = {
        "overview": selections["overview"],
        "area_table": selections["area_table"],
        "classifications": diagnostics,
        "top_candidates": top_candidates,
        "scanned_pages": scanned_pages,
        "vision_call_count": vision_call_count,
        "vision_pages": vision_pages,
        "complete": bool(selections["overview"] and selections["area_table"]),
    }
    _log_overview_diagnostic(
        "locator_complete",
        complete=result["complete"],
        elapsed_seconds=round(time.monotonic() - locator_started, 3),
        selected_pages={
            key: (value or {}).get("page_number")
            for key, value in selections.items()
        },
        scanned_pages=scanned_pages,
        vision_call_count=vision_call_count,
        vision_pages=vision_pages,
    )
    # 페이지 발견만으로는 캐시하지 않는다. 고해상도 실제 값 추출 후 프로젝트명·층수·동
    # 검증까지 통과한 경우에만 extract_overview_and_spec에서 성공 페이지를 캐시한다.
    return result


def _tile_page_image(image, columns=2, rows=2, overlap_ratio=0.04):
    """A1 전체 축소 대신 원본 렌더의 표 영역을 겹치는 타일로 잘라 반환한다."""
    width, height = image.size
    tiles = []
    for row in range(rows):
        for col in range(columns):
            x0 = int(col * width / columns)
            y0 = int(row * height / rows)
            x1 = int((col + 1) * width / columns)
            y1 = int((row + 1) * height / rows)
            pad_x, pad_y = int(width * overlap_ratio), int(height * overlap_ratio)
            box = (max(0, x0 - pad_x), max(0, y0 - pad_y),
                   min(width, x1 + pad_x), min(height, y1 + pad_y))
            tiles.append(image.crop(box))
    return tiles


def extract_overview_and_spec(structural_pdf_bytes=None, architectural_pdf_bytes=None,
                              correction_context=None, progress_callback=None,
                              architectural_page_hints=None, structural_page_hints=None):
    """표지(개요) 몇 페이지 + 구조일반사항 페이지만 뽑아서 가볍게 1번만 AI에 보내
    프로젝트 개요와 구조일반사항을 추출한다. 본 추출(extract_structural_members)보다
    훨씬 적은 페이지/토큰만 쓰는 사전 확인용 함수다.

    correction_context: 사용자가 이전 확인 단계에서 "아니요"를 누르고 입력한 정정 텍스트.
    주어지면 프롬프트에 최우선 근거로 반영하라고 명시해서 재요청한다(재검토).

    architectural_page_hints/structural_page_hints: 사용자가 낱장 파일(예: "A-015,016
    사업개요,동별개요.dwg")을 여러 개 선택해서 올린 경우 _merge_uploaded_pdfs가 만든
    {페이지번호: {"filename":..., "hints": {"overview", "area_table", "general_spec"}}}
    매핑. 파일명 자체에 내용이 명시돼 있으면 Vision 추측보다 이 힌트를 우선 신뢰한다
    (2026-07-27 사용자 지적: "캐드에 별도로 있잖아")."""
    client = get_ai_client()
    if client is None:
        _log_overview_diagnostic(
            "extractor_stopped",
            level=logging.WARNING,
            stage="client_initialization",
            reason="ai_client_unavailable",
        )
        return dict(_EMPTY_OVERVIEW_SPEC, notes=["OPENAI_QUANTITY_API_KEY가 설정되지 않았습니다. .env 확인 후 서버를 재시작해 주세요."])

    if not structural_pdf_bytes and not architectural_pdf_bytes:
        _log_overview_diagnostic(
            "extractor_stopped",
            level=logging.WARNING,
            stage="input_validation",
            reason="no_pdf_input",
        )
        return dict(_EMPTY_OVERVIEW_SPEC, notes=["개요/구조일반사항을 확인할 PDF가 없습니다."])

    _log_overview_diagnostic(
        "extractor_start",
        has_architectural_pdf=bool(architectural_pdf_bytes),
        has_structural_pdf=bool(structural_pdf_bytes),
        architectural_hint_pages=len(architectural_page_hints or {}),
        structural_hint_pages=len(structural_page_hints or {}),
    )

    # 먼저 저해상도 이미지로 페이지 "종류"만 증분 분류한다. 값 추출은 이 단계에서 금지하고,
    # overview + 동별/층별면적표로 확정된 실제 페이지만 아래에서 고해상도 타일로 다시 렌더한다.
    overview_pairs = []  # (라벨, PIL Image)
    page_detection = {}
    try:
        cover_bytes = architectural_pdf_bytes or structural_pdf_bytes
        cover_source = "건축" if architectural_pdf_bytes else "구조"
        cover_page_hints = architectural_page_hints if architectural_pdf_bytes else structural_page_hints
        cover_info = pdfinfo_from_bytes(cover_bytes)
        cover_total = int(cover_info.get("Pages", 0) or 0)

        # 파일명 힌트로 이미 확정된 페이지가 있으면 그 자체를 최우선 신뢰한다 — 파일명이
        # "사업개요"/"동별개요"라고 명시하면 그게 정답이므로, Vision한테 다시 추측시킬
        # 필요가 없다(틀릴 여지 자체가 없어짐). 둘 다 힌트로 나오면 Vision 로케이터
        # 자체를 건너뛰어 비용/시간도 아낀다.
        hint_selected = {"overview": None, "area_table": None}
        if cover_page_hints:
            for page_num in sorted(cover_page_hints):
                info = cover_page_hints[page_num]
                hints = info.get("hints") or set()
                if "overview" in hints and hint_selected["overview"] is None:
                    hint_selected["overview"] = {
                        "page_number": page_num, "page_type": "overview",
                        "confidence": 1.0, "title_text": info.get("filename") or "",
                        "text_score": 0, "selection_reason": "filename_hint",
                    }
                if "area_table" in hints and hint_selected["area_table"] is None:
                    hint_selected["area_table"] = {
                        "page_number": page_num, "page_type": "building_area_table",
                        "confidence": 1.0, "title_text": info.get("filename") or "",
                        "text_score": 0, "selection_reason": "filename_hint",
                    }

        if hint_selected["overview"] and hint_selected["area_table"]:
            logger.info(
                "[OVERVIEW_LOCATOR] filename_hint_short_circuit overview=%s area_table=%s",
                hint_selected["overview"]["page_number"], hint_selected["area_table"]["page_number"],
            )
            selected = dict(
                hint_selected, complete=True, classifications=[], top_candidates=[],
                scanned_pages=[], vision_call_count=0, vision_pages=[],
                from_filename_hint=True,
            )
        else:
            selected = _find_incremental_overview_pages(
                cover_bytes, cover_total, max_pages=OVERVIEW_CLASSIFY_MAX_PAGES,
                progress_callback=progress_callback,
            )
            # 힌트로 확정된 쪽이 있으면 Vision 결과보다 그 힌트를 우선한다(파일명이
            # 명시적으로 알려주는 정답이 Vision의 추측보다 신뢰도가 높음).
            if hint_selected["overview"]:
                selected["overview"] = hint_selected["overview"]
            if hint_selected["area_table"]:
                selected["area_table"] = hint_selected["area_table"]
        page_detection = selected
        _log_overview_diagnostic(
            "pages_selected",
            cover_source=cover_source,
            total_pages=cover_total,
            complete=bool(selected.get("overview") and selected.get("area_table")),
            selected_pages={
                "overview": (selected.get("overview") or {}).get("page_number"),
                "area_table": (selected.get("area_table") or {}).get("page_number"),
            },
            selection_reasons={
                "overview": (selected.get("overview") or {}).get("selection_reason"),
                "area_table": (selected.get("area_table") or {}).get("selection_reason"),
            },
            scanned_pages=selected.get("scanned_pages") or [],
            vision_call_count=selected.get("vision_call_count", 0),
        )

        # 이전에는 overview/area_table 둘 다 찾았을 때만(selected["complete"]) 페이지를
        # 보냈다 — 그래서 동별면적표는 찾았는데 사업개요 페이지만 못 찾은 흔한 경우에도
        # "둘 다 못 찾음" 취급으로 이미 찾은 동별면적표 페이지까지 통째로 버리고 완전히
        # 빈 결과를 반환했다(실제 사용자 프로젝트에서 재현됨 — 101동/102동/부대시설처럼
        # 동별면적표만으로 읽을 수 있는 값까지 전부 "확인 안 됨"으로 나온 원인).
        # 이제는 둘 중 하나라도 찾았으면 그 페이지만이라도 보내고, 나머지 값은 기존처럼
        # unconfirmed_items/근거없음으로 정직하게 남긴다 — 이미 만들어둔 "핵심 항목
        # 미확인시 확인버튼 차단" 게이트가 그 나머지를 안전하게 막아준다.
        if selected.get("overview") or selected.get("area_table"):
            page_types = (
                ("overview", selected.get("overview")),
                ("area_table", selected.get("area_table")),
            )
            seen_pages = set()
            for role, info in page_types:
                if not info:
                    continue
                page_num = int(info["page_number"])
                if page_num in seen_pages or not (1 <= page_num <= cover_total):
                    continue
                seen_pages.add(page_num)
                images = _render_pdf_page_range(
                    cover_bytes, page_num, page_num, dpi=OVERVIEW_TABLE_RENDER_DPI,
                )
                if not images:
                    continue
                for tile_index, tile in enumerate(_tile_page_image(images[0]), start=1):
                    overview_pairs.append((
                        f"{cover_source} PDF 실제 {page_num}페이지 "
                        f"{info['page_type']} 표 타일 {tile_index}/4",
                        tile,
                    ))
    except OverviewLocatorTimeout:
        raise
    except Exception as exc:
        logger.exception(
            "quantity_overview_page_preparation_failed error=%s",
            str(exc)[:200],
        )
        _log_overview_diagnostic(
            "extractor_error",
            level=logging.ERROR,
            stage="page_detection_or_render",
            error=str(exc)[:200],
        )
        pass

    # 구조일반사항 페이지: 파일명 힌트(예: "S-002 구조일반사항.dwg")가 있으면 그 페이지를
    # 최우선으로 쓰고, 없으면 기존 일람표 자동감지를 재사용한다(구조 PDF에서만 찾는다 —
    # 구조일반사항은 관례상 구조도면집에 있음). max_results는 이전에 4로 하드코딩돼 있어
    # 실제 설계 의도(모듈 상수 SCHEDULE_PAGE_MAX_RESULTS=6, OVERVIEW_CHECK_MAX_PAGES 주석
    # 참고: "구조일반사항 최대 6장")보다 낮게 잡혀 있었다 — 구조일반사항이 4페이지를
    # 넘는 프로젝트에서 뒷부분 표(정착길이/피복두께 등)가 잘려나가는 원인이었다.
    spec_pairs = []
    if structural_pdf_bytes:
        try:
            spec_info = pdfinfo_from_bytes(structural_pdf_bytes)
            spec_total = int(spec_info.get("Pages", 0) or 0)
            spec_pages_from_hints = sorted(
                p for p, info in (structural_page_hints or {}).items()
                if "general_spec" in (info.get("hints") or set()) and 1 <= p <= spec_total
            )
            if spec_pages_from_hints:
                logger.info(
                    "[OVERVIEW_LOCATOR] general_spec_filename_hint pages=%s",
                    spec_pages_from_hints,
                )
                spec_pages = spec_pages_from_hints[:SCHEDULE_PAGE_MAX_RESULTS]
            else:
                spec_pages = _detect_schedule_pages(
                    structural_pdf_bytes, spec_total, max_results=SCHEDULE_PAGE_MAX_RESULTS,
                )
            for p in spec_pages:
                if len(overview_pairs) + len(spec_pairs) >= OVERVIEW_CHECK_MAX_PAGES:
                    break
                imgs = _render_pdf_page_range(
                    structural_pdf_bytes, p, p, dpi=PDF_RENDER_DPI,
                )
                if imgs:
                    spec_pairs.append((f"구조도면 {p}페이지(구조일반사항 추정)", imgs[0]))
        except Exception:
            pass

    all_pairs = overview_pairs + spec_pairs
    if not overview_pairs:
        result = _fill_overview_spec_defaults(dict(
            _EMPTY_OVERVIEW_SPEC,
            notes=["사업개요 또는 동별면적표를 자동으로 찾지 못했습니다"],
        ))
        result["page_detection"] = page_detection
        result["locator_failed"] = True
        _log_overview_diagnostic(
            "extractor_complete",
            locator_failed=True,
            selected_pages={
                "overview": (page_detection.get("overview") or {}).get("page_number"),
                "area_table": (page_detection.get("area_table") or {}).get("page_number"),
            },
            missing_fields=_overview_diagnostic_missing_fields(result.get("overview")),
            unconfirmed_items=(result.get("overview") or {}).get("unconfirmed_items") or [],
            notes=result.get("notes") or [],
        )
        return result

    contents = ["아래 도면 이미지를 보고 개요와 구조일반사항을 읽어서 추출해주세요."]
    if correction_context:
        contents.append(f"\n[사용자 확인/정정 내용]\n{correction_context}\n")
    for label, img in all_pairs:
        contents.append(f"[{label}]")
        contents.append(image_part(
            data=image_to_jpeg_bytes(img, max_size=OVERVIEW_TABLE_IMAGE_MAX_SIZE),
            mime_type="image/jpeg",
        ))

    try:
        _log_overview_diagnostic(
            "value_extraction_start",
            image_count=len(all_pairs),
            image_labels=[label for label, _image in all_pairs],
        )
        response = client.generate(
            contents=contents,
            system=OVERVIEW_SPEC_SYSTEM_PROMPT,
            max_output_tokens=8192,
            effort="low",
        )
    except Exception as e:
        _log_overview_diagnostic(
            "extractor_error",
            level=logging.ERROR,
            stage="value_extraction_request",
            error=str(e)[:200],
        )
        return dict(_EMPTY_OVERVIEW_SPEC, notes=[f"AI 개요/구조일반사항 판독 요청 중 오류가 발생했습니다: {str(e)[:200]}"])

    raw = _ai_response_text(response)
    _log_overview_diagnostic(
        "value_extraction_raw_response",
        raw_length=len(raw),
        raw_preview=raw[:12000],
        response_diagnostics=_ai_response_diagnostics(response),
    )
    try:
        raw_clean = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(raw_clean)
    except json.JSONDecodeError:
        data = _try_repair_truncated_json(raw.replace("```json", "").replace("```", "").strip())
        if data is None:
            _log_overview_diagnostic(
                "extractor_error",
                level=logging.ERROR,
                stage="value_extraction_json_parse",
                raw_length=len(raw),
            )
            return dict(_EMPTY_OVERVIEW_SPEC, notes=[f"JSON 파싱 오류 - 원본 응답 확인 필요: {raw[:300]}"])

    parsed_overview = data.get("overview") if isinstance(data, dict) else {}
    parsed_overview = parsed_overview if isinstance(parsed_overview, dict) else {}
    parsed_sources = parsed_overview.get("sources")
    parsed_sources = parsed_sources if isinstance(parsed_sources, dict) else {}
    _log_overview_diagnostic(
        "value_extraction_before_validation",
        extracted_fields={
            field: parsed_overview.get(field)
            for field in (
                "project_name",
                "site_location",
                "usage",
                "structure_type",
                "basement_floor_count",
                "aboveground_max_floor",
                "household_count",
            )
        },
        building_count=len(parsed_overview.get("buildings") or []),
        amenity_facility_count=len(parsed_overview.get("amenity_facilities") or []),
        source_keys=sorted(parsed_sources),
        unconfirmed_items=parsed_overview.get("unconfirmed_items") or [],
    )

    data = _fill_overview_spec_defaults(data)
    data["page_detection"] = page_detection
    data["locator_failed"] = False
    _cache_validated_overview_pages(
        cover_bytes, page_detection, data.get("overview") or {},
    )
    _log_overview_diagnostic(
        "extractor_complete",
        locator_failed=False,
        selected_pages={
            "overview": (page_detection.get("overview") or {}).get("page_number"),
            "area_table": (page_detection.get("area_table") or {}).get("page_number"),
        },
        missing_fields=_overview_diagnostic_missing_fields(data.get("overview")),
        unconfirmed_items=(data.get("overview") or {}).get("unconfirmed_items") or [],
        notes=data.get("notes") or [],
    )
    return data


_MAX_REASONABLE_BASEMENT_FLOORS = 10  # 국내 실제 프로젝트에서 지하 10개층을 넘는 사례는 극히 이례적
_MAX_REASONABLE_ABOVEGROUND_FLOORS = 100  # 초고층이라도 국내 주거동이 100층을 넘는 사례는 없음
_MAX_REASONABLE_ROOFTOP_FLOORS = 10


def _source_items(source):
    if isinstance(source, dict):
        return [source]
    if isinstance(source, list):
        return [item for item in source if isinstance(item, dict)]
    return []


def _source_quote(source):
    return " ".join(str(item.get("quote") or "") for item in _source_items(source)).strip()


def _source_is_complete(source):
    items = _source_items(source)
    return bool(items) and all(
        item.get("pdf_type") and isinstance(item.get("page"), int) and item.get("quote")
        for item in items
    )


def _source_uses_drawing_list(source):
    return any(
        "도면목록" in (str(item.get("table") or "") + str(item.get("quote") or "")).replace(" ", "")
        or "DRAWINGLIST" in str(item.get("quote") or "").replace(" ", "").upper()
        for item in _source_items(source)
    )


def _parse_explicit_floor_count(text, level):
    """도면번호가 아니라 '지하 2층/지상13층/옥탑 1층' 명시 문구만 파싱한다."""
    text = str(text or "")
    label = {"basement": "지하", "aboveground": "지상", "rooftop": "옥탑"}[level]
    matches = re.findall(rf"{label}\s*([0-9]{{1,3}})\s*층", text)
    return max((int(value) for value in matches), default=None)


def _normalize_project_title(value):
    value = re.sub(r"\s+", "", str(value or "")).lower()
    return value.replace("번지", "")


def _business_name_cell_value(source):
    """근거 quote에서 셀 라벨만 제거하고 값의 원문 표기는 그대로 보존한다."""
    for item in _source_items(source):
        quote = str(item.get("quote") or "")
        match = re.search(r"사업명(?:칭)?\s*(?:[:：]\s*)?(.+)", quote, flags=re.S)
        if match:
            value = re.sub(r"^[\s|:：\-–—]+", "", match.group(1))
            return value.strip()
    return None


def _as_number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _sum_numbers(items, key):
    values = [_as_number(item.get(key)) for item in items if isinstance(item, dict)]
    values = [value for value in values if value is not None]
    return (round(sum(values), 2), values) if values else (None, [])


def _format_sum(values):
    return " + ".join(f"{value:.2f}".rstrip("0").rstrip(".") for value in values)


def _source_supports_number(source, value):
    """쉼표·공백·단위·정수/소수 표기만 무시하고 quote의 독립 숫자와 정확히 비교한다."""
    expected = _as_number(value)
    if expected is None:
        return True
    quote = _source_quote(source)
    tokens = re.findall(
        r"(?<![\d.])[-+]?(?:\d{1,3}(?:\s*,\s*\d{3})+|\d+)(?:\.\d+)?(?![\d.])",
        quote,
    )
    return any(
        math.isclose(expected, parsed, rel_tol=0, abs_tol=1e-9)
        for parsed in (_as_number(token.replace(" ", "")) for token in tokens)
        if parsed is not None
    )


def _validate_overview_arithmetic(overview):
    """표 구성행 합계를 독립 계산하고 OCR 표시값과 다르면 conflict로 남긴다."""
    validations = []
    conflicts = []

    def compare(field, reported, calculated, values, label, replace_with_calculated=False):
        if calculated is None or reported is None:
            return
        matched = math.isclose(reported, calculated, rel_tol=0, abs_tol=0.01)
        entry = {
            "field": field, "reported": round(reported, 2), "calculated": calculated,
            "formula": _format_sum(values), "status": "matched" if matched else "conflict",
            "message": f"{label} 일치" if matched else f"{label} 표시값과 구성행 합계 불일치",
        }
        validations.append(entry)
        if not matched:
            conflicts.append(dict(entry))
            if replace_with_calculated:
                overview[field] = calculated

    buildings = overview.get("buildings") or []

    building_floor_sum, building_floor_values = _sum_numbers(buildings, "total_floor_area_m2")
    compare(
        "apartment_total_floor_area_m2",
        _as_number(overview.get("apartment_total_floor_area_m2")),
        building_floor_sum, building_floor_values, "공동주택 연면적 소계",
        replace_with_calculated=False,
    )

    household_sum, household_values = _sum_numbers(buildings, "household_count")
    compare(
        "household_count", _as_number(overview.get("household_count")),
        household_sum, household_values, "세대수", replace_with_calculated=False,
    )

    above = _as_number(overview.get("aboveground_floor_area_m2"))
    basement = _as_number(overview.get("basement_floor_area_m2"))
    total = _as_number(overview.get("total_floor_area_m2"))
    if above is not None and basement is not None:
        compare(
            "total_floor_area_m2", total, round(above + basement, 2),
            [above, basement], "전체 연면적", replace_with_calculated=False,
        )

    overview["validations"] = validations
    overview["conflicts"] = conflicts
    return overview


def _sanity_check_overview(data):
    """AI가 사업개요를 읽으면서 도면목록/시트 인덱스의 도면 번호(예: "A-101"~"A-126")를
    실제 층수로 착각해 "지하 26개층"처럼 명백히 비현실적인 값을 만들어내는 사례가 실제로
    확인됐다(2026-07-26, 사용자 프로젝트에서 재현). 프롬프트 지시만으로 완전히 막힌다는
    보장이 없어서, 코드에서 한 번 더 상식적인 범위를 벗어난 값을 걸러 null로 되돌리고
    unconfirmed_items에 사유를 남긴다. 미확인 값은 이후 도면 판독과 최종 검산에서
    참고할 수 있도록 null/미확인 상태 그대로 유지한다."""
    overview = data.get("overview")
    if not isinstance(overview, dict):
        return data
    unconfirmed = overview.get("unconfirmed_items")
    if not isinstance(unconfirmed, list):
        unconfirmed = []
        overview["unconfirmed_items"] = unconfirmed
    sources = overview.get("sources")
    if not isinstance(sources, dict):
        sources = {}
        overview["sources"] = sources

    bfc_source = sources.get("basement_floor_count")
    bfc = _parse_explicit_floor_count(_source_quote(bfc_source), "basement")
    if not _source_is_complete(bfc_source) or _source_uses_drawing_list(bfc_source) or bfc is None:
        overview["basement_floor_count"] = None
        sources.pop("basement_floor_count", None)
        unconfirmed.append("지하층 수(명시 문구와 페이지 근거가 없어 제외됨)")
    else:
        overview["basement_floor_count"] = bfc

    above_source = sources.get("aboveground_max_floor")
    above = _parse_explicit_floor_count(_source_quote(above_source), "aboveground")
    if not _source_is_complete(above_source) or _source_uses_drawing_list(above_source) or above is None:
        overview["aboveground_max_floor"] = None
        sources.pop("aboveground_max_floor", None)
        unconfirmed.append("지상 최고층(명시 문구와 페이지 근거가 없어 제외됨)")
    else:
        overview["aboveground_max_floor"] = above

    project_sources = _source_items(sources.get("project_name"))
    project_quotes = [str(item.get("quote") or "") for item in project_sources]
    has_business_name = any("사업명" in quote for quote in project_quotes)
    project_name = str(overview.get("project_name") or "").strip()
    raw_business_name = _business_name_cell_value(project_sources)
    if raw_business_name:
        # 비교용 정규화와 표시용 원문을 분리한다. 표시값에서는 '번지' 등을 절대 삭제하지 않는다.
        overview["project_name"] = raw_business_name
        project_name = raw_business_name
    normalized_name = _normalize_project_title(project_name)
    business_name_matches = any(
        "사업명" in quote and normalized_name
        and normalized_name in _normalize_project_title(quote)
        for quote in project_quotes
    )
    if not (
        _source_is_complete(project_sources) and not _source_uses_drawing_list(project_sources)
        and has_business_name and business_name_matches
    ):
        overview["project_name"] = None
        sources.pop("project_name", None)
        unconfirmed.append("프로젝트명(사업개요의 사업명칭 셀 근거가 없음)")
    project_title_quotes = [
        quote for quote in project_quotes if "PROJECT TITLE" in quote.upper()
    ]
    if project_title_quotes and normalized_name:
        overview["project_title_crosscheck"] = (
            "matched" if any(
                normalized_name in _normalize_project_title(quote)
                for quote in project_title_quotes
            ) else "mismatch"
        )
    else:
        overview["project_title_crosscheck"] = "not_available"

    for key, label in (
        ("site_location", "대지 위치"), ("usage", "용도"), ("structure_type", "구조"),
        ("household_count", "세대수"), ("site_area_m2", "대지면적"),
        ("building_area_m2", "건축면적"), ("aboveground_floor_area_m2", "지상 연면적"),
        ("basement_floor_area_m2", "지하 연면적"), ("total_floor_area_m2", "전체 연면적"),
    ):
        if overview.get(key) is not None and (
            not _source_is_complete(sources.get(key))
            or _source_uses_drawing_list(sources.get(key))
        ):
            overview[key] = None
            sources.pop(key, None)
            unconfirmed.append(f"{label}(페이지 원문 근거가 없음)")

    for key, label, empty_value in (
        ("underground_parking_note", "지하주차장", None),
        ("commercial_note", "근린생활시설", None),
    ):
        value = overview.get(key)
        if value and (
            not _source_is_complete(sources.get(key))
            or _source_uses_drawing_list(sources.get(key))
        ):
            overview[key] = empty_value
            sources.pop(key, None)
            unconfirmed.append(f"{label}(페이지 원문 근거가 없음)")

    normalized_buildings = []
    for b in overview.get("buildings") or []:
        if not isinstance(b, dict):
            continue
        label = str(b.get("label") or "").strip()
        source = b.get("source")
        if not re.fullmatch(r"\d+\s*동", label):
            continue
        label = re.sub(r"\s+", "", label)
        if (
            not _source_is_complete(source) or _source_uses_drawing_list(source)
            or label not in _source_quote(source).replace(" ", "")
        ):
            unconfirmed.append(f"{label}(동별자료 행 원문 근거가 없음)")
            continue
        row = {
            "label": label,
            "floor_range": b.get("floor_range"),
            "floor_count": _as_number(b.get("floor_count")),
            "building_area_m2": _as_number(b.get("building_area_m2")),
            "total_floor_area_m2": _as_number(b.get("total_floor_area_m2")),
            "household_count": _as_number(b.get("household_count")),
            "source": source,
        }
        for field, field_label in (
            ("floor_count", "층수"),
            ("building_area_m2", "건축면적"),
            ("total_floor_area_m2", "연면적"),
            ("household_count", "세대수"),
        ):
            if row[field] is not None and not _source_supports_number(source, row[field]):
                row[field] = None
                unconfirmed.append(
                    f"{label} {field_label}(동별자료 행 source.quote에 해당 숫자가 없어 제외됨)"
                )
        if row["floor_count"] is not None:
            row["floor_count"] = int(row["floor_count"])
        if row["household_count"] is not None:
            row["household_count"] = int(row["household_count"])
        normalized_buildings.append(row)
    overview["buildings"] = normalized_buildings
    if not normalized_buildings:
        sources.pop("buildings", None)
        unconfirmed.append("동 목록(숫자+동 형식의 독립 행 근거가 없음)")

    def normalize_facility_rows(rows, category_label):
        normalized = []
        for facility in rows or []:
            if not isinstance(facility, dict) or not str(facility.get("label") or "").strip():
                continue
            source = facility.get("source")
            if not _source_is_complete(source) or _source_uses_drawing_list(source):
                continue
            facility_label = str(facility["label"]).strip()
            row = {
                "label": facility_label,
                "source": source,
            }
            for field, field_label in (
                ("building_area_m2", "건축면적"),
                ("total_floor_area_m2", "연면적"),
                ("household_count", "세대수"),
            ):
                value = _as_number(facility.get(field))
                if value is not None and not _source_supports_number(source, value):
                    value = None
                    unconfirmed.append(
                        f"{category_label} {facility_label} {field_label}"
                        "(행 source.quote에 해당 숫자가 없어 제외됨)"
                    )
                if field == "household_count" and value is not None:
                    value = int(value)
                row[field] = value
            normalized.append(row)
        return normalized

    overview["amenity_facilities"] = normalize_facility_rows(
        overview.get("amenity_facilities"), "부대시설",
    )
    overview["utility_facilities"] = normalize_facility_rows(
        overview.get("utility_facilities"), "설비시설",
    )
    _validate_overview_arithmetic(overview)
    overview["unconfirmed_items"] = list(dict.fromkeys(unconfirmed))

    return data


def _fill_overview_spec_defaults(data):
    """extract_overview_and_spec / revise_overview_and_spec_with_text가 공통으로 쓰는
    기본값 채우기. 응답에 일부 키가 빠져도 프론트가 죽지 않도록 방어한다."""
    data = dict(data or {})
    data.setdefault("overview", {})
    data["overview"] = dict(data["overview"] or {})
    data["overview"].setdefault("project_name", None)
    data["overview"].setdefault("basement_floor_count", None)
    data["overview"].setdefault("aboveground_max_floor", None)
    data["overview"].setdefault("buildings", [])
    data["overview"].setdefault("apartment_total_floor_area_m2", None)
    data["overview"].setdefault("validations", [])
    data["overview"].setdefault("conflicts", [])
    for key in (
        "site_location", "usage", "structure_type", "household_count", "site_area_m2",
        "building_area_m2", "aboveground_floor_area_m2", "basement_floor_area_m2",
        "total_floor_area_m2",
    ):
        data["overview"].setdefault(key, None)
    data["overview"].setdefault("underground_parking_note", None)
    data["overview"].setdefault("amenity_facilities", [])
    data["overview"].setdefault("utility_facilities", [])
    data["overview"].setdefault("commercial_note", None)
    data["overview"].setdefault("unconfirmed_items", [])
    data["overview"].setdefault("sources", {})
    if not isinstance(data["overview"]["sources"], dict):
        data["overview"]["sources"] = {}
    data.setdefault("general_spec", {})
    data["general_spec"] = dict(data["general_spec"] or {})
    data["general_spec"].setdefault("concrete_fck_table", [])
    data["general_spec"].setdefault("rebar_grade_table", [])
    data["general_spec"].setdefault("lap_splice_table", [])
    data["general_spec"].setdefault("anchorage_table", [])
    data["general_spec"].setdefault("cover_table", [])
    data["general_spec"].setdefault("seismic_rebar_rules", [])
    data["general_spec"].setdefault("summary_notes", [])
    data["general_spec"].setdefault("unconfirmed_items", [])
    data.setdefault("notes", [])
    data = _sanity_check_overview(data)
    return data


def revise_overview_and_spec_with_text(prior_result, correction_text):
    """이전 개요/구조일반사항 추출 결과(prior_result)에 사용자의 정정 텍스트만 반영해서
    수정된 JSON을 만든다. 도면 이미지를 다시 보내지 않고 텍스트만 주고받으므로
    extract_overview_and_spec()(이미지 재전송)보다 훨씬 저렴하다 — 사용자가 "아니요"를
    누르고 정정 내용을 입력했을 때, 전체 도면을 다시 읽는 대신 이 함수로 가볍게 재검토한다."""
    client = get_ai_client()
    if client is None:
        return dict(prior_result or _EMPTY_OVERVIEW_SPEC, notes=["OPENAI_QUANTITY_API_KEY가 설정되지 않았습니다. .env 확인 후 서버를 재시작해 주세요."])
    if not correction_text:
        return _fill_overview_spec_defaults(prior_result or _EMPTY_OVERVIEW_SPEC)

    prompt = (
        "아래는 이전에 도면에서 읽은 프로젝트 개요/구조일반사항 JSON입니다. 사용자가 이 중 일부가 "
        "틀렸다고 정정 내용을 알려줬습니다. 정정 내용을 최우선 근거로 반영해서 전체 JSON을 다시 "
        "만들어 반환하세요 — 정정과 무관한 값은 그대로 유지하세요. 정정 내용에 없는 값을 새로 "
        "추측해서 바꾸지 마세요. 정정으로 새롭게 확인된 항목은 unconfirmed_items에서 제거하고, "
        "그 항목의 overview.sources 값을 \"사용자 확인\"으로 갱신하세요(도면 근거가 아니라 "
        "사용자가 직접 알려준 값임을 구분할 수 있어야 합니다).\n\n"
        f"[이전 추출 결과]\n{json.dumps(prior_result or {}, ensure_ascii=False)[:8000]}\n\n"
        f"[사용자 정정 내용]\n{correction_text}\n"
    )

    try:
        response = client.generate(
            contents=[prompt],
            system=OVERVIEW_SPEC_SYSTEM_PROMPT,
            max_output_tokens=8192,
        )
    except Exception as e:
        return dict(prior_result or _EMPTY_OVERVIEW_SPEC, notes=[f"AI 재검토 요청 중 오류가 발생했습니다: {str(e)[:200]}"])

    raw = _ai_response_text(response)
    try:
        raw_clean = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(raw_clean)
    except json.JSONDecodeError:
        data = _try_repair_truncated_json(raw.replace("```json", "").replace("```", "").strip())
        if data is None:
            return dict(prior_result or _EMPTY_OVERVIEW_SPEC, notes=[f"JSON 파싱 오류 - 원본 응답 확인 필요: {raw[:300]}"])

    return _fill_overview_spec_defaults(data)


# 대형 프로젝트(수십~백 페이지)를 한 번의 AI 호출에 몰아넣으면 부재가 많을수록
# 응답 JSON이 커져서 max_output_tokens(65536)를 넘어 잘리거나, 요청 자체가 타임아웃/오류로
# 실패해서 "전체 결과 0건"이 되는 문제가 실제로 발생했다. 그래서 페이지를 이 크기 단위로
# 나눠 순차 호출하고 결과를 합친다 — 배치 하나가 실패해도 나머지 배치의 데이터는 살아남는다.
# 15페이지였을 때 실제 대형 아파트 프로젝트(경성빌라 참고 사례)에서 배치 6개 중 4개가
# max_output_tokens에 걸려 응답이 중간에 잘리는 게 확인돼서 8로 낮췄다 — 배치당 예상
# 출력 토큰을 줄여 잘림 위험을 낮추는 대신, AI 호출 횟수(=비용)는 그만큼 늘어난다.
EXTRACTION_BATCH_PAGE_SIZE = 8


# (mark, zone, section)이 같은 항목끼리 중복 여부를 판단할 때 비교할 "핵심 치수" 필드들.
# 이 필드들이 서로 크게 다르면 배치 중복 추출이 아니라 같은 mark를 쓰는 진짜 다른
# 부재(예: 같은 W1이라도 위치마다 실제 길이가 다른 경우)일 가능성이 커서 자동으로
# 지우지 않는다 — ChatGPT 2차 검토에서 지적받은 "같은 mark/zone/section이 항상 같은
# 부재라고 단정할 수 없다"는 위험에 대한 대응.
_DEDUP_DIMENSION_FIELDS = {
    "foundations": ["length_m", "width_m", "thickness_m"],
    "columns": ["width_m", "depth_m", "height_m"],
    "beams": ["width_m", "depth_m", "length_m"],
    "slabs": ["area_m2", "thickness_m"],
    "walls": ["length_m", "height_m", "thickness_m"],
    "stairs": ["width_m", "length_m", "thickness_m"],
}


def _dims_roughly_match(a, b, fields, rel_tol=0.03, abs_tol=0.02):
    """두 항목의 핵심 치수 필드가 (둘 다 값이 있는 경우에 한해) 오차범위 내로 같은지 본다.
    한쪽만 값이 있으면(다른 배치가 그 필드를 못 읽었을 뿐일 수 있어서) 그 필드는 판단에서
    제외한다 — 값이 있는 필드끼리만 비교해서, 둘 다 있는데 실제로 다르면 다른 부재로 본다."""
    for f in fields:
        av, bv = a.get(f), b.get(f)
        if av is None or bv is None:
            continue
        if not isinstance(av, (int, float)) or not isinstance(bv, (int, float)):
            continue
        if abs(av - bv) > max(abs_tol, rel_tol * max(abs(av), abs(bv))):
            return False
    return True


def _dedupe_category_items(items, cat_key=None):
    """Collapse repeated extraction only at an identical, valid PDF location."""
    result, removed, flagged = [], 0, 0
    for item in items:
        if not isinstance(item, dict) or not item.get("mark"):
            result.append(item)
            continue
        key = (item.get("mark"), item.get("zone") or "", item.get("section") or "")
        same_mark = [existing for existing in result if isinstance(existing, dict) and
                     (existing.get("mark"), existing.get("zone") or "", existing.get("section") or "") == key]
        duplicate = None
        for existing in same_mark:
            box, previous = item.get("bbox"), existing.get("bbox")
            valid = valid_member_bbox(box) and valid_member_bbox(previous)
            same_location = valid and all(box[f] == previous[f] for f in ("page", "x", "y", "w", "h"))
            if valid and not same_location:
                continue
            overlap = (set(item) & set(existing)) - {"bbox", "notes", "source_refs", "source_review", "_dedup_flag"}
            conflict = any(item[k] not in (None, "", []) and existing[k] not in (None, "", [])
                           and item[k] != existing[k] for k in overlap)
            if not same_location or conflict:
                note = ("같은 mark/구역의 원본 위치가 없거나 값이 다릅니다 — 개수·위치·치수를 확인해 주세요.")
                item["_dedup_flag"] = existing["_dedup_flag"] = note
                flagged += 1
                continue
            duplicate = existing
            break
        if duplicate is not None:
            # Enrich missing fields without dropping the original evidence.
            for field, value in item.items():
                if duplicate.get(field) in (None, "", []) and value not in (None, "", []):
                    duplicate[field] = value
            removed += 1
        else:
            result.append(item)
    return result, removed, flagged



def _merge_extracted_members(batch_results: list) -> dict:
    """extract_structural_members()가 배치별로 얻은 결과 리스트를 하나로 합친다.
    - foundations/columns/beams/slabs/walls/stairs: 배열을 이어붙인 뒤 중복 추출을 걸러낸다
      (_dedupe_category_items — 일람표 페이지 반복 전송으로 같은 부재가 두 번 뽑힐 수 있어서).
    - notes: 배치별 메모를 순서대로 이어붙인다(각 메모에 이미 배치 태그가 붙어 있음).
    - general_spec: 구조일반사항은 보통 도면 앞쪽 한 곳에만 있으므로, 스칼라 필드는
      처음 나온 non-null 값을, 표(테이블) 필드는 처음 나온 비어있지 않은 표를 채택한다
      (여러 배치에 같은 정보가 중복 추출돼도 뒤에 나온 값으로 덮어쓰지 않는다)."""
    merged = {
        "foundations": [], "columns": [], "beams": [], "slabs": [], "walls": [], "stairs": [],
        "notes": [], "general_spec": {},
    }
    scalar_fields = [
        "concrete_fck_mpa", "rebar_grade", "lap_splice_class", "cover_thickness_mm",
        "chair_bar_size", "chair_bar_height_m",
    ]
    table_fields = ["concrete_fck_table", "rebar_grade_table", "lap_splice_table", "anchorage_table"]

    for data in batch_results:
        for key in ("foundations", "columns", "beams", "slabs", "walls", "stairs"):
            merged[key].extend(data.get(key) or [])
        merged["notes"].extend(data.get("notes") or [])

        gs = data.get("general_spec") or {}
        for field in scalar_fields:
            if merged["general_spec"].get(field) in (None, "") and gs.get(field) not in (None, ""):
                merged["general_spec"][field] = gs[field]
        for field in table_fields:
            if not merged["general_spec"].get(field) and gs.get(field):
                merged["general_spec"][field] = gs[field]

    dedup_total = 0
    for key, label in _CATEGORY_KEY_TO_LABEL.items():
        merged[key], removed, flagged = _dedupe_category_items(merged[key], key)
        if removed:
            dedup_total += removed
            merged["notes"].append(f"{label}: 배치 간 중복 추출된 항목 {removed}건을 병합했습니다(같은 mark/zone/section 기준).")
        if flagged:
            merged["notes"].append(
                f"{label}: 같은 mark/zone/section인데 치수가 달라 자동 병합하지 않고 둘 다 남긴 항목이 "
                f"{flagged}건 있습니다 — 검토 화면에서 실제로 다른 부재인지 확인해 주세요."
            )

    return merged


def _apply_confirmed_general_spec_override(result, confirmed_general_spec):
    """사용자가 개요/구조일반사항 사전 확인 단계에서 이미 확인한 general_spec을, 본 추출
    결과의 general_spec 위에 강제로 덮어쓴다. 배치 프롬프트에 이미 확인된 값을 우선하라고
    안내는 해두었지만(_extract_structural_members_one_batch의 confirmed_note), AI가
    그래도 다르게 읽어올 가능성을 코드 차원에서 한 번 더 막기 위한 마지막 안전장치다 —
    사용자가 직접 확인한 값이 AI가 다시 읽은 값보다 항상 우선해야 한다."""
    if not confirmed_general_spec:
        return result
    result = dict(result)
    gs = dict(result.get("general_spec") or {})
    overridden_fields = []
    # AI판독값 vs 사용자확정값 병행 보관 — 사용자가 "나중에 산출 근거도 추적할 수 있게"
    # 요청한 감사(audit) 기록. 덮어쓰기 전에 이 본 추출이 자체적으로 읽은 값(ai_value)을
    # 먼저 남겨두고, 그 다음에 사용자 확정값(confirmed_value)으로 덮어쓴다 — 나중에 결과를
    # 다시 열어봤을 때 "AI는 뭐라고 읽었고 사람은 뭐라고 확정했는지"를 함께 볼 수 있다.
    audit = []
    for k, v in confirmed_general_spec.items():
        if v in (None, "", []):
            continue
        ai_value = gs.get(k)
        gs[k] = v
        overridden_fields.append(k)
        audit.append({"field": k, "ai_value": ai_value, "confirmed_value": v})
    # 사용자가 개요/구조일반사항 사전 확인 단계를 실제로 거쳤다는 표시.
    # quantity_calc.py의 get_splice_length/get_anchorage_length가 이 플래그를 보고,
    # 표에서 못 찾은 이음/정착길이 항목을 공식으로 추정하지 않고 완전히 제외한다
    # (사용자가 명시적으로 요청한 정책: "확정 전까지 계산제외").
    gs["_confirmed"] = True
    result["general_spec"] = gs
    if audit:
        result["general_spec_confirmation_audit"] = audit
    if overridden_fields:
        result["notes"] = list(result.get("notes") or []) + [
            f"사용자가 사전 확인 단계에서 확인한 구조일반사항({', '.join(overridden_fields)})을 "
            "그대로 반영했습니다."
        ]
    return result


def _extract_structural_members_one_batch(client, dwg_data, image_batch, batch_idx, total_batches, page_numbers=None, confirmed_general_spec=None):
    """extract_structural_members()의 배치 1개를 처리한다. 실패해도 예외를 던지지 않고
    _EMPTY_MEMBERS(+오류 메모)를 반환해서, 이 배치가 실패해도 다른 배치는 계속 처리되게 한다.

    page_numbers: image_batch와 같은 길이의 리스트로, 각 이미지가 실제 PDF의 몇 페이지인지
    알려준다. 반드시 넘겨야 한다 — 안 넘기면(None) 이미지 순번(1,2,3...)을 페이지 번호처럼
    라벨링하게 되는데, 이 배치가 예를 들어 16~30페이지 범위라면 실제로는 16페이지인 이미지가
    "1페이지"로 잘못 표시되는 문제가 있었다(과거 버그). 부재 위치(bbox.page)를 실제 페이지
    번호와 연결해서 도면에 색칠 미리보기를 그리려면 이 번호가 정확해야 한다.

    confirmed_general_spec: 사용자가 개요/구조일반사항 사전 확인 단계에서 이미 확인/정정한
    general_spec(dict). 주어지면 이 배치가 구조일반사항 페이지를 못 보거나 다르게 읽더라도
    이미 확인된 값을 최우선으로 쓰라고 명시해서, 사전 확인 단계에서 잡은 실수가 본 추출에서
    다시 반복되지 않게 한다."""
    is_multi_batch = total_batches > 1
    batch_tag = f"[배치 {batch_idx}/{total_batches}] " if is_multi_batch else ""

    def _tag_notes(note_list):
        return [f"{batch_tag}{n}" for n in note_list] if is_multi_batch else list(note_list)

    if page_numbers is None:
        # 하위 호환: 실제 페이지 번호를 모르면 순번으로라도 라벨링한다(이전 동작과 동일).
        page_numbers = list(range(1, len(image_batch) + 1))

    confirmed_note = ""
    if confirmed_general_spec:
        confirmed_note = (
            "\n\n[사용자가 이미 확인한 구조일반사항 — 이 값을 general_spec에 그대로 반영하세요. "
            "도면에서 다르게 보이더라도 아래 값을 우선하세요]\n"
            f"{json.dumps(confirmed_general_spec, ensure_ascii=False)[:4000]}\n"
        )

    contents = [
        f"[구조도면 DWG 파싱 데이터]\n"
        f"{json.dumps(_ai_cad_summary(dwg_data), ensure_ascii=False, indent=2)[:60000]}\n\n"
        "위 데이터와 아래 도면 이미지를 보고, 부재일람표/배근도에 적힌 치수와 철근 정보를 "
        "그대로 읽어서 스키마에 맞게 추출해주세요. 계산하지 말고 읽기만 하세요. "
        "일람표·상세도의 마크는 치수/배근 정의이며 실제 부재 개수가 아닙니다. "
        "실제 배치·개수는 평면도 근거로 읽고 bbox.page는 실제 부재를 확인한 페이지로 표시하세요. "
        "같은 마크의 부재가 다른 페이지·위치에 있으면 각각 보존하세요."
        + (
            f"\n\n※ 이 요청은 전체 도면 중 {batch_idx}/{total_batches}번째 배치입니다. "
            "이 배치에 포함된 이미지에서 실제로 보이는 부재만 추출하세요 — 다른 배치에 있을 "
            "부재를 추측해서 채우거나 이 배치에 없는 부재를 생략하지 마세요."
            if is_multi_batch else ""
        )
        + confirmed_note
    ]
    for i, img in enumerate(image_batch):
        page_label = page_numbers[i] if i < len(page_numbers) else (i + 1)
        contents.append(f"[도면 {page_label}페이지]")
        contents.append(image_part(data=image_to_jpeg_bytes(img), mime_type="image/jpeg"))

    try:
        response = client.generate(
            contents=contents,
            system=MEMBER_EXTRACTION_SYSTEM_PROMPT,
            max_output_tokens=65536,
        )
    except Exception as e:
        return dict(_EMPTY_MEMBERS, notes=_tag_notes([f"AI 부재 추출 요청 중 오류가 발생했습니다: {str(e)[:200]}"]))

    raw = _ai_response_text(response)

    try:
        raw_clean = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(raw_clean)
    except json.JSONDecodeError:
        data = _try_repair_truncated_json(raw.replace("```json", "").replace("```", "").strip())
        if data is None:
            return dict(_EMPTY_MEMBERS, notes=_tag_notes([f"JSON 파싱 오류 - 원본 응답 확인 필요: {raw[:300]}"]))
        data.setdefault("notes", [])
        data["notes"].append(
            "AI 응답이 도중에 잘려(max_output_tokens 한도) 마지막 일부 부재는 누락됐을 수 있습니다 "
            "— 부분 복구된 데이터입니다. 개수가 적어 보이면 도면을 더 잘게 나눠서 재실행해 주세요."
        )

    # 응답에 일부 키가 빠져도 계산 엔진이 죽지 않도록 방어
    for key in ("foundations", "columns", "beams", "slabs", "walls", "stairs", "notes"):
        data.setdefault(key, [])
    data.setdefault("general_spec", {})

    data["notes"] = _tag_notes(data.get("notes") or [])
    return data


_AI_STEP_FAILURE_MARKERS = ("요청 중 오류", "JSON 파싱 오류", "OPENAI_QUANTITY_API_KEY", "렌더링 중 오류")


def _ai_step_failed(value):
    """A step that never got a usable AI answer is not kept, so a resume asks again. A
    truncated answer that was repaired is kept: it was paid for and asking again rarely helps."""
    if not isinstance(value, dict) or value.get("error"):
        return True
    texts = [value.get("summary")] + list(value.get("notes") or [])
    return any(isinstance(text, str) and any(marker in text for marker in _AI_STEP_FAILURE_MARKERS)
               for text in texts)


def _cad_summary_key(dwg_data):
    """The CAD part of what an AI step sees; a saved step is reused only for the same one."""
    encoded = json.dumps(_ai_cad_summary(dwg_data or {}), ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def extract_structural_members(dwg_data: dict, pdf_bytes, progress_cb=None, cancel_cb=None, confirmed_general_spec=None,
                               steps=None) -> dict:
    """
    DWG 파싱 데이터 + 구조도면 PDF(원본 바이트) 를 AI Vision에 보내
    '부재 리스트만' 구조화된 JSON으로 추출한다 (계산은 하지 않음).
    실제 물량 계산은 quantity_calc.compute_structural_quantities가 결정론적으로 수행한다.

    confirmed_general_spec: 개요/구조일반사항 사전 확인 단계에서 사용자가 이미 확인/정정한
    general_spec. 주어지면 모든 배치 요청에 함께 실어보내서, 본 추출이 사전 확인 단계에서
    잡은 실수(Fck/철근강종/이음등급 등)를 다시 반복하지 않게 한다.

    두 가지 방식으로 대형 프로젝트(수십~백 페이지)에서의 실패를 막는다:
    1) AI 호출을 EXTRACTION_BATCH_PAGE_SIZE 페이지 단위로 나눠 순차 호출 후 병합
       — 한 번에 몰아넣으면 응답이 max_output_tokens를 넘어 잘리거나 요청이 타임아웃/
       오류로 실패해서 전체 결과가 0건이 되는 문제를 막는다.
    2) PDF 페이지도 한꺼번에 다 렌더링하지 않고 배치 단위로 그때그때만 렌더링한다
       — 79페이지 같은 대형 도면집을 한 번에 전부 이미지로 뽑으면(pdf2image가 전체를
       메모리에 올림) 수 GB 메모리가 필요해져 서버가 죽거나(MemoryError) 매우 느려질
       수 있기 때문이다.
    배치 1개(렌더링이든 AI 호출이든)가 실패해도 다른 배치의 데이터는 그대로 살아남는다.

    progress_cb(idx, total_batches)가 주어지면, 각 배치를 처리하기 직전에 호출해서
    "지금 몇 배치째"인지 외부(예: 진행률 폴링 저장소)에 알릴 수 있게 한다. 필수 아님 —
    None이면 그냥 진행률 보고를 생략한다(기존 호출부와 호환).

    cancel_cb()가 주어지고 True를 반환하면, 다음 배치를 아예 AI에 보내지 않고
    루프를 즉시 멈춘다(이미 시작된 배치 1개는 어차피 끝까지 처리— AI 호출 자체를
    중간에 끊을 방법은 없다). 사용자가 "취소"를 누른 뒤 아직 시작 안 한 배치들의
    비용을 아끼기 위한 용도다. None이면 취소 체크를 생략한다.

    steps (quantity_job_inputs.StepStore): finished batches of an interrupted job. A batch
    whose saved key matches (same uploads, CAD summary, pages, confirmed spec, prompt and
    model) is reused instead of calling the AI again; every new batch that got an answer is
    saved for a later resume.
    """
    cache_key = _dev_cache_key(pdf_bytes, dwg_data) if _DEV_CACHE_ENABLED else None
    if cache_key:
        cached = _dev_cache_load(cache_key)
        if cached is not None:
            if progress_cb:
                progress_cb(1, 1)
            return _apply_confirmed_general_spec_override(cached, confirmed_general_spec)

    client = get_ai_client()
    if client is None:
        return dict(_EMPTY_MEMBERS, notes=["OPENAI_QUANTITY_API_KEY가 설정되지 않았습니다. .env 확인 후 서버를 재시작해 주세요."])

    cad_key = _cad_summary_key(dwg_data) if steps else None
    if not pdf_bytes:
        # PDF가 없고 DWG 데이터만 있는 경우(구조 ZIP만 업로드) — 배치 없이 한 번만 호출
        if progress_cb:
            progress_cb(1, 1)
        one_result = steps.load("structural-cad-only", cad_key) if steps else None
        if one_result is None:
            one_result = _extract_structural_members_one_batch(client, dwg_data, [], 1, 1, confirmed_general_spec=confirmed_general_spec)
            if steps and not _ai_step_failed(one_result):
                steps.save("structural-cad-only", one_result, cad_key)
        result = _merge_extracted_members([one_result])
        if cache_key:
            _dev_cache_save(cache_key, result)
        return _apply_confirmed_general_spec_override(result, confirmed_general_spec)

    try:
        info = pdfinfo_from_bytes(pdf_bytes)
        actual_pages = int(info.get("Pages", 0) or 0)
        total_pages = min(actual_pages, MAX_PDF_PAGES_TO_AI)
    except Exception as e:
        return dict(_EMPTY_MEMBERS, notes=[f"구조도면 PDF 페이지 수 확인 중 오류가 발생했습니다: {str(e)[:200]}"])

    if total_pages <= 0:
        return dict(_EMPTY_MEMBERS, notes=["구조도면 PDF에서 읽을 수 있는 페이지가 없습니다 — 파일이 비어있거나 손상됐을 수 있습니다."])

    # 페이지가 MAX_PDF_PAGES_TO_AI(80장)를 넘으면 그 이후 페이지는 아예 처리하지 않고
    # 조용히 잘려나갔다 — 대형 프로젝트(80장 초과 도면집)에서 결과가 "완전"해 보이지만
    # 실제로는 일부 부재가 통째로 누락될 수 있는 위험한 상황이라, 반드시 눈에 띄는 note를
    # 남긴다. 이 문구는 _INCOMPLETE_EXTRACTION_MARKERS에도 등록해서, 검토 팝업의 "불완전
    # 추출" 경고 배너(진행 전 확인 강제)가 이 경우도 자동으로 잡아내게 한다.
    page_cap_truncated = actual_pages > MAX_PDF_PAGES_TO_AI
    page_cap_note = None
    if page_cap_truncated:
        page_cap_note = (
            f"구조도면 PDF가 총 {actual_pages}페이지인데, 한 번에 처리 가능한 최대 페이지 수"
            f"({MAX_PDF_PAGES_TO_AI}장)를 넘어서 {MAX_PDF_PAGES_TO_AI + 1}페이지부터 "
            f"{actual_pages}페이지까지({actual_pages - MAX_PDF_PAGES_TO_AI}페이지)는 도중에 잘려 "
            "처리하지 못했습니다 — 해당 페이지의 부재는 결과에서 완전히 누락됩니다. 도면을 나눠서 "
            "여러 번 업로드하거나, 필요한 페이지만 추려서 다시 시도해 주세요."
        )

    page_ranges = [
        (start, min(start + EXTRACTION_BATCH_PAGE_SIZE - 1, total_pages))
        for start in range(1, total_pages + 1, EXTRACTION_BATCH_PAGE_SIZE)
    ]
    total_batches = len(page_ranges)

    # 일람표/구조일반사항으로 보이는 페이지를 미리 찾아서, 각 배치 이미지에 함께 끼워
    # 넣는다 — 여러 배치로 나눠 처리할 때만 의미가 있다(배치가 1개면 어차피 전체를 다
    # 보내므로 불필요). 페이지 텍스트가 안 뽑히는 PDF면 schedule_pages가 그냥 빈 리스트로
    # 나오고, 이 기능만 조용히 꺼진다(에러 아님).
    schedule_pages = []
    schedule_page_images = {}
    if total_batches > 1:
        try:
            schedule_pages = _detect_schedule_pages(pdf_bytes, total_pages)
        except Exception:
            schedule_pages = []
        for p in schedule_pages:
            try:
                imgs = _render_pdf_page_range(pdf_bytes, p, p)
                if imgs:
                    schedule_page_images[p] = imgs[0]
            except Exception:
                continue
        # 렌더링까지 실제로 성공한 페이지만 남긴다(감지는 됐는데 렌더링이 실패한 페이지 제외)
        schedule_pages = [p for p in schedule_pages if p in schedule_page_images]

    batch_results = []
    schedule_note_added = False
    for idx, (first_page, last_page) in enumerate(page_ranges, 1):
        if cancel_cb and cancel_cb():
            batch_results.append(dict(
                _EMPTY_MEMBERS,
                notes=[f"사용자가 취소를 요청하여 배치 {idx}/{total_batches}부터 남은 페이지({first_page}~{total_pages}페이지)는 처리하지 않았습니다."],
            ))
            break
        if progress_cb:
            progress_cb(idx, total_batches)
        step_name = f"structural-{first_page:04d}-{last_page:04d}"
        step_parts = (cad_key, [p for p in schedule_pages if not (first_page <= p <= last_page)],
                      first_page, last_page, total_batches)
        saved = steps.load(step_name, *step_parts) if steps else None
        if saved is not None:
            batch_results.append(saved)
            schedule_note_added = schedule_note_added or bool(step_parts[1])
            continue
        try:
            image_batch = _render_pdf_page_range(pdf_bytes, first_page, last_page)
        except Exception as e:
            tag = f"[배치 {idx}/{total_batches}] " if total_batches > 1 else ""
            batch_results.append(dict(
                _EMPTY_MEMBERS,
                notes=[f"{tag}PDF {first_page}~{last_page}페이지 렌더링 중 오류가 발생했습니다: {str(e)[:200]}"],
            ))
            continue

        # 이 배치 자체 범위와 겹치지 않는 일람표 페이지만 앞에 붙인다(겹치면 이미 image_batch
        # 안에 들어있으니 중복 전송할 필요 없음). 이렇게 하면 평면도만 보이는 배치도 같은
        # 요청 안에서 부재 마크의 실제 치수(일람표)를 함께 보고 매칭할 수 있다.
        extra_pairs = [
            (p, img) for p, img in schedule_page_images.items()
            if not (first_page <= p <= last_page)
        ]
        extra_images = [img for _, img in extra_pairs]
        combined_batch = extra_images + image_batch
        # image_batch의 각 이미지는 first_page..last_page 순서 그대로이므로, 실제 페이지
        # 번호를 그 순서에 맞춰 만들어 붙인다 — 이래야 AI에게 보여주는 "[도면 N페이지]"
        # 라벨과 부재 위치(bbox.page)가 실제 PDF 페이지 번호와 정확히 일치한다.
        combined_page_numbers = [p for p, _ in extra_pairs] + list(range(first_page, last_page + 1))

        one_result = _extract_structural_members_one_batch(
            client, dwg_data, combined_batch, idx, total_batches, page_numbers=combined_page_numbers,
            confirmed_general_spec=confirmed_general_spec,
        )
        if extra_images and not schedule_note_added:
            schedule_note_added = True
            one_result = dict(one_result)
            one_result["notes"] = list(one_result.get("notes") or []) + [
                f"일람표/구조일반사항으로 추정되는 페이지({', '.join(str(p) for p in schedule_pages)})를 "
                "모든 배치 이미지에 함께 포함해서, 평면도만 보이는 배치에서도 부재 마크의 치수를 "
                "찾을 수 있도록 했습니다."
            ]
        if steps and not _ai_step_failed(one_result):
            steps.save(step_name, one_result, *step_parts)
        batch_results.append(one_result)
        del image_batch  # 다음 배치로 넘어가기 전에 명시적으로 메모리 해제

    result = _merge_extracted_members(batch_results)
    if page_cap_note:
        result["notes"] = [page_cap_note] + list(result.get("notes") or [])
    if cache_key:
        _dev_cache_save(cache_key, result)
    return _apply_confirmed_general_spec_override(result, confirmed_general_spec)


# ─────────────────────────────────────────────
#  색칠된 도면 미리보기: AI가 채운 bbox(부재 위치)를 원본 도면 페이지 위에
#  부재종류별 색상 박스로 그려서, 의뢰인이 채팅창에서 "빠진 벽/보가 있는지" 눈으로
#  직접 확인할 수 있게 한다. bbox가 없는 항목/페이지는 조용히 건너뛴다(이 기능이
#  실패하거나 데이터가 없어도 나머지 수량산출 결과에는 영향이 없어야 한다).
# ─────────────────────────────────────────────
_CATEGORY_KEY_TO_LABEL = {
    "foundations": "기초", "columns": "기둥", "beams": "보",
    "slabs": "슬래브", "walls": "전단벽", "stairs": "계단",
}
# 이미지 위에 직접 그려 넣는 라벨은 일부러 영문 약어를 쓴다 — PIL의 기본 폰트는 한글
# 글리프가 없어서(운영 서버에 한글 지원 폰트가 없을 수도 있음), 한글로 그리면 네모(tofu)로
# 깨져 보인다. 한글 부재종류 이름은 categories 필드(HTML/채팅창 텍스트)로만 노출하고,
# 픽셀에 직접 굽는 라벨은 폰트 의존성 없는 영문 약어로 통일한다.
_CATEGORY_SHORT_LABEL = {
    "기초": "FTG", "기둥": "COL", "보": "BEAM",
    "슬래브": "SLAB", "전단벽": "WALL", "계단": "STAIR",
}
_CATEGORY_BBOX_COLOR = {
    "기초": (230, 126, 34),   # 주황
    "기둥": (155, 89, 182),   # 보라
    "보": (231, 76, 60),      # 빨강
    "슬래브": (52, 152, 219), # 파랑 (바닥)
    "전단벽": (241, 196, 15), # 노랑 (벽체)
    "계단": (46, 204, 113),   # 초록
}
ANNOTATED_PAGE_MAX_PAGES = 12  # 채팅창에 한 번에 띄울 색칠 페이지 수 상한(응답 크기 제한용)


def _draw_member_boxes_on_image(img: Image.Image, boxes):
    """boxes: [(category_label_kr, mark, box_2d[ymin,xmin,ymax,xmax](0~1000 정규화), color_rgb), ...]
    반투명 채우기 + 테두리 + 라벨 텍스트를 원본 이미지 위에 겹쳐 그린 새 이미지를 반환한다
    (원본은 건드리지 않음). RGBA 오버레이를 따로 그려서 알파 합성해야 실제로 반투명하게
    보인다 — RGB 이미지에 바로 그리면 PIL이 알파를 무시하고 불투명하게 그려버린다.
    라벨 텍스트는 category_label_kr을 영문 약어(_CATEGORY_SHORT_LABEL)로 바꿔서 그린다
    (한글 폰트 미설치 서버에서도 깨지지 않도록)."""
    base = img.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = base.size
    for category_label, mark, box_2d, color in boxes:
        try:
            ymin, xmin, ymax, xmax = (float(v) for v in box_2d)
        except (TypeError, ValueError):
            continue
        x0, y0 = xmin / 1000.0 * w, ymin / 1000.0 * h
        x1, y1 = xmax / 1000.0 * w, ymax / 1000.0 * h
        if x1 <= x0 or y1 <= y0:
            continue
        draw.rectangle([x0, y0, x1, y1], outline=color + (255,), width=3, fill=color + (55,))
        short_label = _CATEGORY_SHORT_LABEL.get(category_label, category_label)
        label = f"{short_label} {mark}".strip() if mark else short_label
        text_y = max(0, y0 - 14)
        draw.rectangle([x0, text_y, x0 + 7 * len(label) + 4, text_y + 13], fill=color + (200,))
        # 라벨 배경색 밝기에 따라 글자색을 흰/검 중에서 고른다 — 노랑처럼 밝은 배경에
        # 흰 글자를 고정으로 쓰면 안 보여서(전단벽 색을 노랑으로 바꾸면서 실제로 발생), YIQ
        # 공식으로 인지 밝기를 계산해 128 기준으로 나눈다.
        brightness = color[0] * 0.299 + color[1] * 0.587 + color[2] * 0.114
        text_color = (0, 0, 0, 255) if brightness > 150 else (255, 255, 255, 255)
        draw.text((x0 + 2, text_y), label, fill=text_color)
    return Image.alpha_composite(base, overlay).convert("RGB")


def build_annotated_pages(pdf_bytes, members: dict, max_pages=ANNOTATED_PAGE_MAX_PAGES):
    """추출된 members(foundations/columns/beams/slabs/walls/stairs)의 bbox 필드를 모아
    페이지별로 묶고, 그 페이지의 원본 이미지를 다시 렌더링해서 부재종류별 색상 박스를
    그린 뒤 base64 JPEG로 인코딩한다.
    Returns: [{"page": int, "image_data_url": str, "categories": [...], "member_count": int}, ...]
    (페이지 번호 오름차순). pdf_bytes가 없거나 bbox 데이터가 하나도 없으면 빈 리스트를
    반환한다 — 이 기능은 있으면 좋은 보조 기능이라, 실패해도 예외를 던지지 않고 조용히
    빈 리스트로 넘어간다(호출부에서 굳이 try/except로 감싸지 않아도 되게)."""
    if not pdf_bytes or not isinstance(members, dict):
        return []

    page_boxes = {}
    for key, label in _CATEGORY_KEY_TO_LABEL.items():
        color = _CATEGORY_BBOX_COLOR[label]
        for it in (members.get(key) or []):
            if not isinstance(it, dict):
                continue
            bbox = it.get("bbox")
            if not isinstance(bbox, dict):
                continue
            page = bbox.get("page")
            box_2d = bbox.get("box_2d")
            if not isinstance(page, (int, float)) or not (isinstance(box_2d, list) and len(box_2d) == 4):
                continue
            try:
                page = int(page)
            except (TypeError, ValueError):
                continue
            mark = it.get("mark") or ""
            page_boxes.setdefault(page, []).append((label, mark, box_2d, color))

    return _render_page_boxes_to_annotated(pdf_bytes, page_boxes, max_pages)


def _render_page_boxes_to_annotated(pdf_bytes, page_boxes, max_pages):
    """page_boxes: {page_num: [(category_label_kr, mark, box_2d, color_rgb), ...]} 를 받아
    해당 페이지들만 다시 렌더링하고 부재종류별 색상 박스를 그린 뒤 base64 JPEG 미리보기
    리스트로 반환한다. build_annotated_pages(본 추출 후 전체 부재 색칠)와
    build_basement_plan_preview(본 추출 전 지하주차장 평면도만 가볍게 색칠) 둘 다 이
    렌더링 로직을 공유한다."""
    if not page_boxes:
        return []

    annotated = []
    for page in sorted(page_boxes.keys())[:max_pages]:
        try:
            imgs = _render_pdf_page_range(pdf_bytes, page, page)
            if not imgs:
                continue
            annotated_img = _draw_member_boxes_on_image(imgs[0], page_boxes[page])
            jpeg_bytes = image_to_jpeg_bytes(annotated_img, max_size=(1400, 1400))
            data_url = "data:image/jpeg;base64," + base64.b64encode(jpeg_bytes).decode("ascii")
            annotated.append({
                "page": page,
                "image_data_url": data_url,
                "categories": sorted({b[0] for b in page_boxes[page]}),
                "member_count": len(page_boxes[page]),
            })
        except Exception:
            continue

    return annotated


# ─────────────────────────────────────────────
#  지하주차장 각층평면도 사전 확인 — 본 추출(전체 도면 배치 읽기, 비용 큼) 전에
#  지하주차장 평면도로 감지된 몇 페이지만 가볍게 읽어서 벽/보/슬래브/계단 등 부재 위치만
#  뽑고, build_annotated_pages와 같은 색상 규칙으로 색칠 미리보기를 만든다. 치수/철근은
#  아직 안 읽는다 — "AI가 부재 종류를 제대로 구분하는지"만 사람이 눈으로 먼저 확인하고,
#  틀렸으면 본 추출을 시작하기 전에 바로잡을 수 있게 하기 위한 사전 점검용이다.
# ─────────────────────────────────────────────
BASEMENT_PLAN_CHECK_SYSTEM_PROMPT = """당신은 지하주차장 구조평면도를 판독하는 전문가입니다.
주어진 평면도 이미지에서 보이는 구조부재의 위치만 표시하세요. 치수나 철근 정보는 아직 읽지
마세요 — 이 단계는 부재 종류 인식이 맞는지 사람이 색깔로 먼저 확인하기 위한 사전 점검입니다
(치수/철근은 나중 단계에서 따로 정밀하게 읽습니다).

이미지에 보이는 구조부재마다 아래 정보를 남기세요:
- category: "기초", "기둥", "보", "슬래브", "전단벽", "계단" 중 하나 (반드시 이 6개 중 하나만 쓰세요)
- mark: 도면에 표기된 부재기호(예: W1, G2, C3, SL1). 표기가 안 보이면 null.
- bbox: {"page": <그 부재가 보이는 이미지 위에 표시된 "[도면 N페이지]"의 N>, "box_2d": [ymin, xmin, ymax, xmax]}
  (0~1000 정규화 좌표, 좌상단이 (0,0), 우하단이 (1000,1000))

같은 종류/같은 모양이 반복돼도 평면도에 보이는 개별 위치마다 각각 항목을 만드세요(개수로 묶지
마세요) — 이 단계는 "AI가 벽/보/슬래브/계단을 제대로 구분하는지" 시각적으로 검증하는 용도입니다.

사용자가 이전 확인 단계에서 정정한 내용(있다면 [사용자 확인/정정 내용]으로 주어집니다)이 있으면
그 내용을 최우선 근거로 반영하세요.

반드시 아래 키를 가진 JSON 객체 하나만 반환하세요. 다른 텍스트는 절대 포함하지 마세요.
{
  "members": [
    {"category": "전단벽", "mark": "W1", "bbox": {"page": 1, "box_2d": [400, 100, 900, 250]}},
    {"category": "보", "mark": "G1", "bbox": {"page": 1, "box_2d": [280, 300, 320, 600]}}
  ],
  "notes": ["확인이 필요한 사항"]
}"""

_EMPTY_BASEMENT_PLAN_CHECK = {"members": [], "notes": []}


def extract_basement_plan_members(pdf_bytes, page_numbers, correction_context=None):
    """지하주차장 각층평면도로 감지된 페이지(page_numbers)만 가볍게 읽어서 부재 종류별
    위치(bbox)만 뽑는다 — 본 추출(extract_structural_members)처럼 치수/철근까지 전부 읽지
    않고 "어디에 뭐가 있는지"만 확인해서, 본 추출 전에 색칠 미리보기로 사람이 눈으로
    검증할 수 있게 한다. 페이지 수가 적어(보통 지하층 수만큼, 몇 장) 본 추출보다 훨씬 싸다."""
    client = get_ai_client()
    if client is None:
        return dict(_EMPTY_BASEMENT_PLAN_CHECK, notes=["OPENAI_QUANTITY_API_KEY가 설정되지 않았습니다. .env 확인 후 서버를 재시작해 주세요."])
    if not pdf_bytes or not page_numbers:
        return dict(_EMPTY_BASEMENT_PLAN_CHECK)

    contents = []
    if correction_context:
        contents.append(
            "[사용자 확인/정정 내용 — 최우선 반영]\n" + str(correction_context)[:2000] + "\n"
        )

    page_count = 0
    for page_num in page_numbers:
        try:
            imgs = _render_pdf_page_range(pdf_bytes, page_num, page_num)
        except Exception:
            continue
        if not imgs:
            continue
        contents.append(f"[도면 {page_num}페이지]")
        contents.append(image_part(data=image_to_jpeg_bytes(imgs[0]), mime_type="image/jpeg"))
        page_count += 1

    if page_count == 0:
        return dict(_EMPTY_BASEMENT_PLAN_CHECK, notes=["지하주차장 평면도로 보이는 페이지를 렌더링하지 못했습니다."])

    try:
        response = client.generate(
            contents=contents,
            system=BASEMENT_PLAN_CHECK_SYSTEM_PROMPT,
            max_output_tokens=16384,
        )
    except Exception as e:
        return dict(_EMPTY_BASEMENT_PLAN_CHECK, notes=[f"지하주차장 평면도 사전 확인 요청 중 오류가 발생했습니다: {str(e)[:200]}"])

    raw = _ai_response_text(response)
    try:
        raw_clean = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(raw_clean)
    except json.JSONDecodeError:
        data = _try_repair_truncated_json(raw.replace("```json", "").replace("```", "").strip())
        if data is None:
            return dict(_EMPTY_BASEMENT_PLAN_CHECK, notes=[f"JSON 파싱 오류 - 원본 응답 확인 필요: {raw[:300]}"])

    if not isinstance(data, dict):
        return dict(_EMPTY_BASEMENT_PLAN_CHECK, notes=["예상치 못한 응답 형식입니다."])
    data.setdefault("members", [])
    data.setdefault("notes", [])
    return data


def build_basement_plan_preview(pdf_bytes, members, max_pages=BASEMENT_PLAN_PAGE_MAX_RESULTS):
    """extract_basement_plan_members()가 뽑은 부재 목록을 build_annotated_pages와 동일한
    색상 규칙(_CATEGORY_BBOX_COLOR)으로 색칠해서 미리보기 이미지 리스트를 만든다."""
    if not pdf_bytes or not members:
        return []
    page_boxes = {}
    for it in members:
        if not isinstance(it, dict):
            continue
        label = it.get("category")
        color = _CATEGORY_BBOX_COLOR.get(label)
        if not color:
            continue
        bbox = it.get("bbox")
        if not isinstance(bbox, dict):
            continue
        page = bbox.get("page")
        box_2d = bbox.get("box_2d")
        if not isinstance(page, (int, float)) or not (isinstance(box_2d, list) and len(box_2d) == 4):
            continue
        try:
            page = int(page)
        except (TypeError, ValueError):
            continue
        mark = it.get("mark") or ""
        page_boxes.setdefault(page, []).append((label, mark, box_2d, color))
    return _render_page_boxes_to_annotated(pdf_bytes, page_boxes, max_pages)


# ─────────────────────────────────────────────
#  건축 입면도/단면도 검토: 층고 + 개구부(창호) 목록 읽기
#  (계산에 쓰이는 게 아니라, 구조 부재 데이터의 층고 누락을 메꾸고
#   개구부 정보의 정합성을 대조하기 위한 참고 데이터)
# ─────────────────────────────────────────────
ELEVATION_SECTION_SYSTEM_PROMPT = """당신은 건축 입면도/단면도를 판독하는 전문가입니다.
입면도(정면/배면/측면)와 단면도에서 아래 두 가지만 "있는 그대로" 읽어서 추출하세요.
계산하지 말고, 도면에 적힌 값을 옮겨 적기만 하세요.

1) 층고(floor_heights): 각 층의 바닥~바닥(FL~FL) 또는 바닥~천장 높이.
   단면도에 GL(지반), 1FL, 2FL... 식으로 레벨이 표기돼 있으면 그 차이로 계산해서 읽어주세요.
   같은 층고가 반복되면 "기준층" 등으로 대표해서 하나만 적고, repeat_count에 몇 개 층이
   그 층고로 반복되는지 적어주세요 (예: 2~15층이 전부 2.9m면 level="기준층(2~15층)",
   height_m=2.9, repeat_count=14). 반복 여부를 모르면 repeat_count=1로 두세요.

2) 개구부(openings): 입면도에 보이는 창호/출입구 등 벽면 개구부 목록.
   위치(어느 입면, 몇 층인지)와 폭/높이, 같은 크기가 반복되면 개수(count)로 묶어서 적으세요.
   정확한 치수를 알 수 없으면 note에 "치수 확인 필요"라고 남기고 width_m/height_m은 null로 두세요.

단위는 전부 미터(m) 기준으로 환산해서 넣으세요 (mm로 적혀 있으면 나눠서 변환).
도면에서 확인할 수 없는 값은 빈 배열로 두고 억지로 만들어내지 마세요.

반드시 아래와 같은 키를 가진 JSON 객체 하나만 반환하세요. 다른 텍스트는 절대 포함하지 마세요.
예시(형식 참고용, 실제 값 아님):
{
  "floor_heights": [{"level": "1층", "height_m": 3.6, "repeat_count": 1, "note": "GL~1FL"}, {"level": "기준층(2~15층)", "height_m": 2.9, "repeat_count": 14, "note": ""}],
  "openings": [{"location": "정면 2~15층 반복", "width_m": 1.5, "height_m": 1.8, "count": 42, "note": "거실 창호"}],
  "notes": ["확인이 필요하거나 근사치인 항목에 대한 메모"]
}"""

_EMPTY_ELEVATION_SECTION = {"floor_heights": [], "openings": [], "notes": []}


def _image_label(page_labels, index):
    return page_labels[index] if page_labels and index < len(page_labels) else f"{index + 1}페이지"


def _batch_instruction(batch):
    """Told to the AI when it sees one batch of a drawing set: read only what these pages show."""
    if not batch:
        return ""
    index, total, span = batch
    return (f"\n\n※ 이 요청은 도면집을 나눠 보내는 {index}/{total}번째 묶음({span})입니다. 이 묶음 이미지에서 "
            "실제로 보이는 것만 읽고, 다른 묶음에 있을 내용을 추측해 채우지 마세요. note에는 근거가 된 쪽을 적어 주세요.")


def extract_elevation_section_data(dwg_data: dict, pdf_images: list, page_labels=None, batch=None) -> dict:
    """
    건축 입면도/단면도(DWG 파싱 데이터 + PDF 이미지)에서 층고와 개구부(창호) 목록만
    구조화된 JSON으로 추출한다. 물량 계산에는 관여하지 않고, quantity_calc.py가
    구조 부재 데이터의 층고 누락 보완 / 개구부 정합성 대조용 참고자료로만 사용한다.
    """
    client = get_ai_client()
    if client is None:
        return dict(_EMPTY_ELEVATION_SECTION, notes=["OPENAI_QUANTITY_API_KEY가 설정되지 않았습니다. .env 확인 후 서버를 재시작해 주세요."])

    if not pdf_images:
        return dict(_EMPTY_ELEVATION_SECTION)

    contents = [
        f"[건축 입면/단면 DWG 파싱 데이터]\n"
        f"{json.dumps(_ai_cad_summary(dwg_data), ensure_ascii=False, indent=2)[:60000]}\n\n"
        "위 데이터와 아래 입면도/단면도 이미지를 보고 층고와 개구부 목록을 읽어서 추출해주세요."
        + _batch_instruction(batch)
        + ("\n개구부 location에는 동/건물 이름과 입면 이름을 함께 적어 주세요(예: 101동 정면 2~15층) — "
           "묶음별 결과를 합칠 때 같은 줄은 하나로 합쳐집니다." if batch else "")
    ]

    for i, img in enumerate(pdf_images[:MAX_PDF_PAGES_TO_AI]):
        contents.append(f"[도면 {_image_label(page_labels, i)}]")
        contents.append(image_part(data=image_to_jpeg_bytes(img), mime_type="image/jpeg"))

    try:
        response = client.generate(
            contents=contents,
            system=ELEVATION_SECTION_SYSTEM_PROMPT,
            max_output_tokens=32768,
        )
    except Exception as e:
        return dict(_EMPTY_ELEVATION_SECTION, notes=[f"AI 입면/단면 판독 요청 중 오류가 발생했습니다: {str(e)[:200]}"])

    raw = _ai_response_text(response)

    try:
        raw_clean = raw.replace("```json", "").replace("```", "").strip()
        data = json.loads(raw_clean)
    except json.JSONDecodeError:
        data = _try_repair_truncated_json(raw.replace("```json", "").replace("```", "").strip())
        if data is None:
            return dict(_EMPTY_ELEVATION_SECTION, notes=[f"JSON 파싱 오류 - 원본 응답 확인 필요: {raw[:300]}"])
        data.setdefault("notes", [])
        data["notes"].append(
            "AI 응답이 도중에 잘려(max_output_tokens 한도) 마지막 일부 항목은 누락됐을 수 있습니다 "
            "— 부분 복구된 데이터입니다."
        )

    for key in ("floor_heights", "openings", "notes"):
        data.setdefault(key, [])
    return data


ARCHITECTURAL_SYSTEM_PROMPT = """당신은 건설 건축 수량산출 전문가입니다.
건축도면(PDF 이미지)과 DWG 파싱 데이터를 분석하여 수량을 산출합니다.

반드시 아래 JSON 형식으로만 응답하세요:
{
  "items": [
    {
      "category": "공종 대분류 (예: 조적, 미장, 타일, 창호, 도장, 내장재)",
      "sub_category": "세부 항목",
      "quantity": 숫자,
      "unit": "단위",
      "confidence": "high/medium/low",
      "note": "산출 근거"
    }
  ],
  "summary": "전체 산출 요약",
  "warnings": ["주의 사항"],
  "missing_info": ["확인 불가 항목"]
}"""


def analyze_with_ai(dwg_data: dict, pdf_images: list, system_prompt: str, drawing_type: str,
                        page_labels=None, batch=None) -> dict:
    """
    DWG 파싱 데이터 + PDF 이미지를 AI Vision으로 분석
    Returns: 수량산출 결과 dict
    """
    client = get_ai_client()
    if client is None:
        return {
            "items": [],
            "summary": "OPENAI_QUANTITY_API_KEY가 설정되지 않았습니다.",
            "warnings": [".env 파일에 OPENAI_QUANTITY_API_KEY를 추가한 뒤 서버를 재시작해 주세요."],
            "missing_info": [],
        }

    # contents 구성: 파싱 데이터 텍스트 + 도면 이미지(최대 MAX_PDF_PAGES_TO_AI 페이지)
    contents = [
        f"[{drawing_type} DWG 파싱 데이터]\n"
        f"{json.dumps(_ai_cad_summary(dwg_data), ensure_ascii=False, indent=2)[:60000]}\n\n"
        "위 데이터의 layer_geometry(레이어별 도형 개수/길이/닫힌면적), block_counts(블록 삽입 개수), "
        "texts(도면 내 문자)를 실제 수량 산출의 근거로 적극 활용하고, 아래 도면 이미지와 교차 검증해 주세요."
        + _batch_instruction(batch)
    ]

    for i, img in enumerate(pdf_images[:MAX_PDF_PAGES_TO_AI]):
        contents.append(f"[도면 {_image_label(page_labels, i)}]")
        contents.append(image_part(data=image_to_jpeg_bytes(img), mime_type="image/jpeg"))

    try:
        response = client.generate(
            contents=contents,
            system=system_prompt,
            max_output_tokens=32768,
        )
    except Exception as e:
        return {
            "items": [],
            "summary": f"AI 분석 요청 중 오류가 발생했습니다: {str(e)[:200]}",
            "warnings": [],
            "missing_info": [],
        }

    raw = _ai_response_text(response)

    # JSON 파싱
    try:
        raw_clean = raw.replace("```json", "").replace("```", "").strip()
        return json.loads(raw_clean)
    except json.JSONDecodeError:
        repaired = _try_repair_truncated_json(raw.replace("```json", "").replace("```", "").strip())
        if repaired is not None:
            repaired.setdefault("items", [])
            repaired.setdefault("warnings", [])
            repaired["warnings"].append(
                "AI 응답이 도중에 잘려(max_output_tokens 한도) 마지막 일부 항목은 누락됐을 수 있습니다 "
                "— 부분 복구된 데이터입니다."
            )
            repaired.setdefault("summary", "일부 데이터가 잘려 복구된 결과입니다.")
            repaired.setdefault("missing_info", [])
            return repaired
        return {
            "items": [],
            "summary": "JSON 파싱 오류 - 원본 응답 확인 필요",
            "warnings": [raw[:500]],
            "missing_info": [],
        }


# ─────────────────────────────────────────────
#  건축도면 전체 읽기: 쪽마다 어떤 도면인지 맞춘 뒤 몇 쪽씩 나눠 읽고 합친다. 입면/단면 검토는
#  그중 입면도·단면도 쪽만 읽는다.
# ─────────────────────────────────────────────
_ELEVATION_SHEET_TITLE = re.compile(r"입\s*면|단\s*면|ELEVATION|SECTION", re.IGNORECASE)
_ELEVATION_PAGE_TEXT = re.compile(r"입\s*면\s*도|단\s*면\s*도")
_ELEVATION_SOURCE_TEXT = {
    "cad_titles": "CAD 도면 제목으로 찾은 입면·단면도",
    "pdf_text": "PDF의 도면명으로 찾은 입면·단면도",
    "all_pages": "입면·단면도 쪽을 따로 찾지 못해 전체",
}


def _pdf_page_count(pdf_bytes):
    try:
        return int((pdfinfo_from_bytes(pdf_bytes) or {}).get("Pages", 0) or 0)
    except Exception:
        return 0


def _page_span(pages):
    """"12~19쪽" for consecutive pages, "12, 15, 30쪽" otherwise."""
    if len(pages) > 1 and pages == list(range(pages[0], pages[-1] + 1)):
        return f"{pages[0]}~{pages[-1]}쪽"
    return ", ".join(str(page) for page in pages) + "쪽"


def _architectural_page_plan(pdf_bytes, dwg_data):
    """Page count, a label per page and the elevation/section pages of an architectural PDF.

    Drawing numbers printed on the pages, aligned with the CAD sheet list, tell which drawing
    each page is; elevation and section pages are those whose CAD title says so. Without CAD
    titles the drawing names in the PDF text are used, and without those every page is reviewed.
    """
    total = _pdf_page_count(pdf_bytes)
    texts = _extract_pdf_page_texts(pdf_bytes, 1, total, timeout_sec=180) if total else {}
    titles = quantity_pdf_pages.cad_sheet_titles(dwg_data)
    page_map = quantity_pdf_pages.map_pages(texts, titles, total)
    elevation = quantity_pdf_pages.pages_titled(page_map, titles, _ELEVATION_SHEET_TITLE)
    source = "cad_titles"
    if not elevation:
        elevation, source = sorted(p for p, text in texts.items() if _ELEVATION_PAGE_TEXT.search(text)), "pdf_text"
    if not elevation:
        elevation, source = list(range(1, total + 1)), "all_pages"
    return {"total": total, "identified_pages": len(page_map), "elevation_source": source,
            "elevation_pages": elevation[:MAX_PDF_PAGES_TO_AI],
            "labels": {page: quantity_pdf_pages.page_label(page, page_map, titles) for page in page_map}}


def _read_pages_in_batches(pdf_bytes, pages, read_batch, step_prefix, steps=None, step_parts=(),
                           progress_cb=None, cancel_cb=None, labels=None):
    """Render and read a few pages at a time, so the request size, the answer length and the
    memory stay the same whatever the number of pages. Finished batches are kept for a resume
    and reused when their key matches. Returns [(pages, result)]; result is None for the
    batches left after a cancel, and has "error" when its pages could not be rendered."""
    size = ARCHITECTURAL_BATCH_PAGE_SIZE
    chunks = [pages[i:i + size] for i in range(0, len(pages), size)]
    done = []
    for index, chunk in enumerate(chunks, 1):
        if cancel_cb and cancel_cb():
            done.extend((rest, None) for rest in chunks[index - 1:])
            break
        if progress_cb:
            progress_cb(index, len(chunks))
        name = f"{step_prefix}-{chunk[0]:04d}-{chunk[-1]:04d}"
        parts = tuple(step_parts) + (chunk, len(chunks))
        result = steps.load(name, *parts) if steps else None
        if result is None:
            images, page_labels = [], []
            for page in chunk:
                try:
                    rendered = _render_pdf_page_range(pdf_bytes, page, page)
                except Exception:
                    rendered = []
                if rendered:
                    images.append(rendered[0])
                    page_labels.append((labels or {}).get(page) or f"{page}쪽")
            if images:
                result = read_batch(images, page_labels, (index, len(chunks), _page_span(chunk)))
                if steps and not _ai_step_failed(result):
                    steps.save(name, result, *parts)
            else:
                result = {"error": f"{_page_span(chunk)} 렌더링 중 오류가 발생했습니다"}
            del images
        done.append((chunk, result))
    return done


def _batch_problem(result):
    """Why a batch gave nothing usable, or None."""
    if not isinstance(result, dict):
        return "응답 형식 오류"
    if result.get("error"):
        return str(result["error"])[:200]
    if _ai_step_failed(result):
        texts = [result.get("summary")] + list(result.get("notes") or [])
        return next((str(text)[:200] for text in texts if text), "AI 요청 실패")
    return None


def analyze_architectural_drawings(dwg_data, pdf_bytes, plan=None, steps=None, progress_cb=None, cancel_cb=None):
    """Architectural quantities from every page of the set, read in batches and joined. The AI
    sees one batch at a time, so each item is tagged with the pages it came from."""
    cad_key = _cad_summary_key(dwg_data) if steps else None
    if not pdf_bytes:
        result = steps.load("architectural-cad-only", cad_key) if steps else None
        if result is None:
            result = analyze_with_ai(dwg_data, [], ARCHITECTURAL_SYSTEM_PROMPT, "건축도면")
            if steps and not _ai_step_failed(result):
                steps.save("architectural-cad-only", result, cad_key)
        return result
    plan = plan or _architectural_page_plan(pdf_bytes, dwg_data)
    if plan["total"] <= 0:
        return {"items": [], "summary": "", "warnings": [], "missing_info": [
            "건축도면 PDF에서 읽을 수 있는 페이지가 없습니다 — 파일이 비어있거나 손상됐을 수 있습니다."]}
    pages = list(range(1, min(plan["total"], MAX_PDF_PAGES_TO_AI) + 1))
    parts = _read_pages_in_batches(
        pdf_bytes, pages,
        lambda images, labels, batch: analyze_with_ai(dwg_data, images, ARCHITECTURAL_SYSTEM_PROMPT, "건축도면",
                                                          page_labels=labels, batch=batch),
        "architectural", steps=steps, step_parts=(cad_key,), progress_cb=progress_cb, cancel_cb=cancel_cb,
        labels=plan["labels"])
    items, warnings, missing = [], [], []
    for chunk, result in parts:
        span = _page_span(chunk)
        if result is None:
            missing.append(f"사용자가 취소를 요청하여 {span}은 처리하지 않았습니다.")
            continue
        problem = _batch_problem(result)
        if problem:
            missing.append(f"[{span}] 건축 수량산출을 읽지 못했습니다: {problem}")
            continue
        for item in result.get("items") or []:
            if isinstance(item, dict):
                items.append(dict(item, note=f"[{span}] {item.get('note') or ''}".strip()))
        warnings += [f"[{span}] {text}" for text in result.get("warnings") or [] if isinstance(text, str)]
        missing += [f"[{span}] {text}" for text in result.get("missing_info") or [] if isinstance(text, str)]
    if len(pages) < plan["total"]:
        missing.insert(0, f"건축도면 PDF {plan['total']}쪽 중 처리 한도({len(pages)}쪽)를 넘는 {len(pages) + 1}~"
                          f"{plan['total']}쪽은 읽지 않았습니다 — 해당 쪽의 항목은 결과에 없습니다.")
    summary = (f"건축도면 {len(pages)}쪽을 {len(parts)}묶음으로 나눠 읽고 항목을 이어 붙였습니다. 같은 항목이 여러 쪽"
               "(평면·일람표 등)에 나오면 중복될 수 있으니 비고의 쪽 근거를 확인해 주세요.")
    return {"items": items, "summary": summary, "warnings": [summary] + warnings, "missing_info": missing,
            "pages_read": len(pages), "batches": len(parts)}


def review_elevations_and_sections(dwg_data, pdf_bytes, plan=None, steps=None, progress_cb=None, cancel_cb=None):
    """Floor heights and openings from the elevation and section pages only, read in batches.
    A floor read in several batches is kept once (the first value); a different value read
    elsewhere is reported in the notes. Identical openings are kept once."""
    if not pdf_bytes:
        return dict(_EMPTY_ELEVATION_SECTION)
    plan = plan or _architectural_page_plan(pdf_bytes, dwg_data)
    pages = plan["elevation_pages"]
    if not pages:
        return dict(_EMPTY_ELEVATION_SECTION, notes=["건축도면 PDF에서 읽을 수 있는 페이지가 없습니다."])
    cad_key = _cad_summary_key(dwg_data) if steps else None
    parts = _read_pages_in_batches(
        pdf_bytes, pages,
        lambda images, labels, batch: extract_elevation_section_data(dwg_data, images, page_labels=labels, batch=batch),
        "elevation", steps=steps, step_parts=(cad_key, plan["elevation_source"]), progress_cb=progress_cb,
        cancel_cb=cancel_cb, labels=plan["labels"])
    heights, order, conflicts, openings, seen, notes = {}, [], [], [], set(), []
    for chunk, result in parts:
        span = _page_span(chunk)
        if result is None:
            notes.append(f"사용자가 취소를 요청하여 {span}은 처리하지 않았습니다.")
            continue
        problem = _batch_problem(result)
        if problem:
            notes.append(f"[{span}] 입면/단면을 읽지 못했습니다: {problem}")
            continue
        for row in result.get("floor_heights") or []:
            level = re.sub(r"\s+", "", str(row.get("level") or "")) if isinstance(row, dict) else ""
            if not level:
                continue
            if level not in heights:
                heights[level] = dict(row, note=f"[{span}] {row.get('note') or ''}".strip())
                order.append(level)
                continue
            first, other = heights[level].get("height_m"), row.get("height_m")
            if isinstance(first, (int, float)) and isinstance(other, (int, float)) and abs(first - other) > 0.005:
                conflicts.append(f"{row.get('level')} {first}m / {other}m({span})")
        for row in result.get("openings") or []:
            if not isinstance(row, dict):
                continue
            key = json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)
            if key not in seen:
                seen.add(key)
                openings.append(dict(row, note=f"[{span}] {row.get('note') or ''}".strip()))
        notes += [f"[{span}] {text}" for text in result.get("notes") or [] if isinstance(text, str)]
    if conflicts:
        notes.insert(0, "층고가 도면마다 다르게 읽힌 층이 있습니다(먼저 읽은 값을 사용): " + "; ".join(conflicts[:10]))
    notes.insert(0, f"{_ELEVATION_SOURCE_TEXT[plan['elevation_source']]} {len(pages)}쪽을 읽었습니다.")
    return {"floor_heights": [heights[level] for level in order], "openings": openings, "notes": notes,
            "pages_read": pages}


GENERAL_NOTES_SYSTEM_PROMPT = """구조도면의 구조일반사항만 판독하세요. 구조평면도, 건축
평·입·단면도, 개구부, 부재 수량, 3D 및 물량은 판독하거나 계산하지 마세요. 없는 값은
추정하지 말고 null/빈 배열로 두세요. 모든 값/행에는
{"file_type":"구조 PDF","pdf_page":null,"drawing_number":"실제 보이는 도면번호 또는 null",
"drawing_title":"실제 보이는 도면명","quote":"조건을 포함한 실제 원문",
"method":"pdf_image","confidence":0.95} 형식의 evidence를 넣으세요. 파일명은 값의
근거가 아닙니다. 범위별 값은 별도 행으로 유지하고 실제 충돌은 덮어쓰지 마세요.
응답 최상위 source_text에는 선택된 페이지에서 실제 판독한 원문만 페이지·구역 제목과
함께 전사하세요. evidence.quote는 source_text에 문자 그대로 존재하는 일부여야 합니다.
concrete_materials는 반드시 "구조재료 및 강도" 제목 아래의 프로젝트 적용 문장에서만
추출하고 evidence.quote에 그 제목/문맥과 적용 위치 문장을 함께 넣으세요. 이음길이·
정착길이·피복두께 구역의 행은 숫자와 무관하게 lookup 데이터이며 프로젝트 적용 재료가
아닙니다. 철근 재료표의 실제 직경 범위·강종·fy를 그대로 분리하고 원문에 없는 강종을
생성하지 마세요. JSON 키는 source_text,
basic_info(structure_system, foundation_type, design_codes,
soil_bearing_capacity, groundwater_buoyancy, seismic_design; 각 값은 value/unit/evidence),
concrete_materials(location,member_type,floor_scope,fck_mpa,slump_mm,aggregate_mm,
exposure_condition,evidence), rebar_materials(diameter_min_mm,diameter_max_mm,grade,
fy_mpa,member_scope,material_type,evidence), cover_requirements(member_type,
exposure_condition,location,thickness_mm,evidence), anchorage_splice_requirements
(requirement_type,bar_size,position,concrete_fck_mpa,value,unit,splice_class,
top_bar_factor,seismic_condition,conditions,evidence), quantity_notes(category,text,
affected_work,evidence), conflicts(field,scope,values,message,evidences),
unconfirmed_items입니다. JSON 객체 하나만 반환하세요."""


def _empty_general_notes_result(reason=None):
    result = {
        "basic_info": {}, "concrete_materials": [], "rebar_materials": [],
        "cover_requirements": [], "anchorage_splice_requirements": [],
        "quantity_notes": [], "conflicts": [], "validation_rejections": [],
        "lookup_data": {"splice_length_rows": [], "anchorage_rows": [], "cover_fck_rows": []},
        "source_text": "",
        "unconfirmed_items": ["구조방식", "기초형식", "적용 구조설계기준", "콘크리트 재료",
                              "철근 재료", "피복두께", "정착·이음 기준"],
        "selected_pages": [], "page_candidates": [], "notes": [reason] if reason else [],
    }
    return _general_notes_add_legacy_fields(result)


def _general_notes_evidence_valid(evidence, selected_pages):
    if not isinstance(evidence, dict):
        return False
    file_type = str(evidence.get("file_type") or "")
    if "PDF" in file_type:
        page_valid = (
            isinstance(evidence.get("pdf_page"), int)
            and evidence["pdf_page"] in set(selected_pages or [])
        )
    elif "CAD" in file_type:
        page_valid = evidence.get("pdf_page") is None and evidence.get("method") == "cad_text"
    else:
        page_valid = False
    return bool(
        page_valid and evidence.get("drawing_number") and evidence.get("drawing_title")
        and str(evidence.get("quote") or "").strip()
        and evidence.get("method")
        and isinstance(evidence.get("confidence"), (int, float))
    )


def _general_notes_quote_supports(evidence, value):
    if value in (None, ""):
        return True
    quote = re.sub(r"\s+", "", str((evidence or {}).get("quote") or "")).upper()
    expected = re.sub(r"\s+", "", str(value)).upper()
    if isinstance(value, (int, float)):
        return _source_supports_number({"quote": quote}, value)
    return expected in quote


def _general_notes_normalize_source(value):
    return re.sub(r"\s+", "", str(value or "")).upper()


def _general_notes_quote_in_source(evidence, source_text):
    quote = _general_notes_normalize_source((evidence or {}).get("quote"))
    source = _general_notes_normalize_source(source_text)
    return bool(quote and source and quote in source)


def _general_notes_row_fields_supported(group, row, evidence):
    fields = {
        "concrete_materials": (
            "fck_mpa", "location", "member_type", "floor_scope",
        ),
        "rebar_materials": (
            "grade", "fy_mpa", "diameter_min_mm", "diameter_max_mm", "member_scope",
        ),
    }.get(group, ())
    return all(
        value in (None, "") or _general_notes_quote_supports(evidence, value)
        for value in (row.get(field) for field in fields)
    )


def _general_notes_is_material_strength_statement(evidence):
    quote = re.sub(r"\s+", "", str((evidence or {}).get("quote") or "")).upper()
    return "구조재료및강도" in quote and not any(
        marker in quote for marker in ("이음길이표", "정착길이표", "피복두께표")
    )


def _general_notes_is_lookup_row(group, row):
    quote = re.sub(r"\s+", "", str(((row or {}).get("evidence") or {}).get("quote") or "")).upper()
    if group == "anchorage_splice_requirements":
        return "표" in quote and any(marker in quote for marker in ("이음", "정착"))
    if group == "cover_requirements":
        return "피복두께" in quote and "표" in quote
    return False


def _general_notes_add_legacy_fields(result):
    concrete = []
    for row in result.get("concrete_materials") or []:
        category = {"벽": "전단벽", "지하외벽": "전단벽", "내부벽": "전단벽"}.get(
            row.get("member_type"), row.get("member_type"),
        )
        if category in ("기초", "기둥", "보", "슬래브", "전단벽", "계단"):
            concrete.append({"category": category, "zone_scope": row.get("location") or row.get("floor_scope"),
                             "fck_mpa": row.get("fck_mpa"), "source": row.get("evidence")})
    rebar = [{"bar_size_min": r.get("diameter_min_mm"), "bar_size_max": r.get("diameter_max_mm"),
              "grade": r.get("grade"), "fy_mpa": r.get("fy_mpa"), "source": r.get("evidence")}
             for r in result.get("rebar_materials") or []]
    cover = []
    for row in result.get("cover_requirements") or []:
        category = {"벽": "전단벽", "지하외벽": "전단벽", "내부벽": "전단벽",
                    "토양에 접하는 부재": "전단벽"}.get(row.get("member_type"), row.get("member_type"))
        if category in ("기초", "기둥", "보", "슬래브", "전단벽", "계단"):
            cover.append({"category": category, "thickness_mm": row.get("thickness_mm"),
                          "condition": row.get("exposure_condition") or row.get("location"),
                          "source": row.get("evidence")})
    laps, anchors = [], []
    for row in result.get("anchorage_splice_requirements") or []:
        common = {"bar_size": row.get("bar_size"), "position": row.get("position"),
                  "length_m": row.get("value") if row.get("unit") == "m" else None,
                  "source": row.get("evidence")}
        if "이음" in str(row.get("requirement_type") or ""):
            laps.append({**common, "splice_class": row.get("splice_class")})
        elif row.get("requirement_type") in ("인장정착", "압축정착", "갈고리"):
            anchors.append({**common, "hook": row.get("requirement_type") == "갈고리"})
    fcks = [r.get("fck_mpa") for r in result.get("concrete_materials") or [] if r.get("fck_mpa") is not None]
    grades = [r.get("grade") for r in result.get("rebar_materials") or [] if r.get("grade")]
    covers = [r.get("thickness_mm") for r in result.get("cover_requirements") or [] if r.get("thickness_mm") is not None]
    result.update({
        "concrete_fck_mpa": fcks[0] if fcks else None, "concrete_fck_table": concrete,
        "rebar_grade": grades[0] if grades else None, "rebar_grade_table": rebar,
        "lap_splice_class": None, "lap_splice_table": laps, "anchorage_table": anchors,
        "cover_thickness_mm": min(covers) if covers else None, "cover_table": cover,
        "seismic_rebar_rules": [],
        "summary_notes": [r.get("text") for r in result.get("quantity_notes") or [] if r.get("text")],
    })
    return result


def _validate_general_notes_result(data, selected_pages, overview=None, source_text=None):
    data = data if isinstance(data, dict) else {}
    result = _empty_general_notes_result()
    source_text = str(source_text if source_text is not None else data.get("source_text") or "")
    result["source_text"] = source_text
    result["selected_pages"] = list(selected_pages or [])
    rejected = []
    basic = data.get("basic_info") if isinstance(data.get("basic_info"), dict) else {}
    for field, item in basic.items():
        evidence = item.get("evidence") if isinstance(item, dict) else None
        if not _general_notes_evidence_valid(evidence, selected_pages):
            rejected.append(f"{field}: 구조화 근거 누락")
        elif not _general_notes_quote_in_source(evidence, source_text):
            rejected.append(f"{field}: evidence.quote 원문 불일치")
        elif not _general_notes_quote_supports(evidence, item.get("value")):
            rejected.append(f"{field}: 원문에 값 없음")
        else:
            result["basic_info"][field] = item
    specs = {
        "concrete_materials": ("fck_mpa", ("location", "member_type", "floor_scope")),
        "rebar_materials": ("grade", ("diameter_min_mm", "diameter_max_mm", "member_scope")),
        "cover_requirements": ("thickness_mm", ("member_type", "exposure_condition", "location")),
        "anchorage_splice_requirements": ("value", ("requirement_type", "bar_size", "conditions")),
        "quantity_notes": ("text", ("category", "affected_work")),
    }
    for group, (value_field, scopes) in specs.items():
        for index, row in enumerate(data.get(group) or []):
            evidence = row.get("evidence") if isinstance(row, dict) else None
            reason = None
            if _general_notes_is_lookup_row(group, row):
                if (
                    not _general_notes_evidence_valid(evidence, selected_pages)
                    or not _general_notes_quote_in_source(evidence, source_text)
                ):
                    rejected.append(f"{group}[{index}]: lookup 원문 불일치")
                    continue
                lookup_key = (
                    "splice_length_rows"
                    if "이음" in str(row.get("requirement_type") or "")
                    else "anchorage_rows"
                ) if group == "anchorage_splice_requirements" else "cover_fck_rows"
                result["lookup_data"][lookup_key].append(row)
                continue
            if not _general_notes_evidence_valid(evidence, selected_pages):
                reason = "구조화 근거 누락"
            elif not _general_notes_quote_in_source(evidence, source_text):
                reason = "evidence.quote 원문 불일치"
            elif row.get(value_field) in (None, "") or not _general_notes_quote_supports(evidence, row.get(value_field)):
                reason = f"{value_field} 원문 근거 없음"
            elif not _general_notes_row_fields_supported(group, row, evidence):
                reason = "필드별 원문 근거 없음"
            elif group == "concrete_materials" and not _general_notes_is_material_strength_statement(evidence):
                reason = "구조재료 및 강도 적용 문장 아님"
            elif not any(row.get(field) not in (None, "") for field in scopes):
                reason = "적용 범위/조건 없음"
            elif group == "anchorage_splice_requirements" and not row.get("unit"):
                reason = "단위 없음"
            if reason:
                rejected.append(f"{group}[{index}]: {reason}")
            else:
                result[group].append(row)
    result["conflicts"] = [c for c in data.get("conflicts") or []
                           if isinstance(c, dict) and len(c.get("evidences") or []) >= 2]
    result["validation_rejections"] = rejected
    result["unconfirmed_items"] = list(dict.fromkeys(list(data.get("unconfirmed_items") or []) + rejected))
    for group, label in (("concrete_materials", "콘크리트 재료"), ("rebar_materials", "철근 재료"),
                         ("cover_requirements", "피복두께"),
                         ("anchorage_splice_requirements", "정착·이음 기준")):
        if not result[group] and label not in result["unconfirmed_items"]:
            result["unconfirmed_items"].append(label)
    structure_item = result["basic_info"].get("structure_system") or {}
    old, new = str((overview or {}).get("structure_type") or ""), str(structure_item.get("value") or "")
    if old and new and not (old == new or ("철근콘크리트" in old and "철근콘크리트" in new)):
        result["conflicts"].append({"field": "structure_system", "scope": "프로젝트 개요 교차검증",
                                    "values": [old, new], "message": "개요 구조형식과 충돌",
                                    "evidences": [structure_item.get("evidence")]})
    result["quantity_notes"].append({
        "category": "이음 정책",
        "text": "전 부재 B급 인장이음 적용",
        "affected_work": "전 부재",
        "source_type": "user_confirmed",
        "provenance": "사용자 확정조건",
        "evidence": None,
    })
    return _general_notes_add_legacy_fields(result)

def _run_general_notes_job(job_id, review_id, structural_pdf_bytes, structural_page_hints,
                           cad_candidate_records=None):
    started = time.monotonic()
    try:
        _progress_set(job_id, "general_spec", 0, 1, "구조일반사항을 확인하고 있어요...",
                      stage_index=1, total_stages=1)
        rec = _review_get(review_id) or {}
        cad_context = []
        if cad_candidate_records:
            parsed, attempted, capped = _parse_precheck_candidates(cad_candidate_records, background=True)
            for record in cad_candidate_records:
                info = parsed.get(record.get("content_sha256")) or {}
                if "error" in info:
                    _general_notes_log("cad_parse", job_id=job_id, path=record.get("path"),
                                       success=False, error=str(info.get("error"))[:160])
                    continue
                texts = [str(value) for value in info.get("texts") or [] if str(value).strip()]
                if texts:
                    cad_context.append({"path": record.get("path"),
                                        "filename": record.get("filename"),
                                        "text": "\n".join(texts)})
                _general_notes_log("cad_parse", job_id=job_id, path=record.get("path"),
                                   success=bool(texts), parse_capped=capped,
                                   attempted=record.get("content_sha256") in attempted)
        result = extract_general_notes(
            structural_pdf_bytes, structural_page_hints, rec.get("overview"),
            job_id=job_id, timeout_seconds=GENERAL_NOTES_TIMEOUT_SEC,
            cad_context=cad_context,
        )
        _review_update(review_id, general_spec=result)
        _review_reset_confirmations_from(review_id, "general_spec")
        _result_set(job_id, {"ok": True, "results": {"general_spec": result}})
    except TimeoutError as exc:
        _general_notes_log("job_timeout", level=logging.WARNING, job_id=job_id,
                           stage="candidate_or_extraction",
                           elapsed_seconds=round(time.monotonic() - started, 3),
                           error=str(exc)[:200])
        _result_set(job_id, {"ok": False, "error": f"구조일반사항 확인 시간 초과: {str(exc)[:200]}"})
    except Exception as exc:
        logger.exception("quantity_general_notes_job_failed job_id=%s error=%s", job_id, str(exc)[:200])
        _general_notes_log("job_error", level=logging.ERROR, job_id=job_id,
                           elapsed_seconds=round(time.monotonic() - started, 3),
                           error=str(exc)[:200])
        _result_set(job_id, {"ok": False, "error": f"구조일반사항 확인 중 오류: {str(exc)[:200]}"})
    finally:
        _progress_clear(job_id)


def _run_overview_check_job(job_id, review_id, structural_pdf_bytes, architectural_pdf_bytes,
                            correction_context, architectural_page_hints=None,
                            structural_page_hints=None):
    try:
        _log_overview_diagnostic(
            "job_start",
            job_id=job_id,
            review_id=review_id,
        )
        _progress_set(job_id, "overview", 0, 1, "프로젝트 개요를 확인하고 있어요...",
                      stage_index=1, total_stages=1)
        data = extract_overview_and_spec(
            structural_pdf_bytes, architectural_pdf_bytes, correction_context,
            progress_callback=lambda label: _progress_set(
                job_id, "overview_locator", 0, 1, label,
                stage_index=1, total_stages=1,
            ),
            architectural_page_hints=architectural_page_hints,
            structural_page_hints=structural_page_hints,
        )
        # review_id 상태머신에 이 단계에서 실제로 읽은 overview/general_spec을 기록해둔다 —
        # 사용자가 이후 "확정" 버튼을 누르면(api_quantity_review_confirm) 이 값이 확정된다.
        # 기존 결합 extractor가 호환성상 general_spec도 반환하지만, 3단계 전용 endpoint가
        # 실제 구조 PDF 근거로 다시 판독하기 전에는 review 상태에 저장하지 않는다.
        _review_update(
            review_id,
            overview=data.get("overview"),
            overview_page_detection=data.get("page_detection"),
            general_spec=None,
        )
        # 새 데이터로 덮어썼으니 overview 및 그 이후 단계(general_spec/basement_plan)의
        # 기존 확정은 전부 무효화한다 — 이 review_id로 이전에 이미 확정까지 갔었더라도
        # (예: 같은 세션으로 다른 도면을 다시 확인하는 경우) 새 데이터를 다시 확인받아야 한다.
        _review_reset_confirmations_from(review_id, "overview")
        _result_set(job_id, {"ok": True, "results": data})
        _log_overview_diagnostic(
            "job_complete",
            job_id=job_id,
            review_id=review_id,
            ok=True,
            locator_failed=bool(data.get("locator_failed")),
            missing_fields=_overview_diagnostic_missing_fields(data.get("overview")),
        )
    except OverviewLocatorTimeout as e:
        _log_overview_diagnostic(
            "job_timeout",
            level=logging.WARNING,
            job_id=job_id,
            review_id=review_id,
            stage="overview_locator",
            error=str(e)[:300],
        )
        _result_set(job_id, {
            "ok": False,
            "error": f"사업개요 페이지 자동 탐색 시간 초과: {str(e)[:300]}",
        })
    except Exception as e:
        logger.exception(
            "quantity_overview_job_failed job_id=%s review_id=%s error=%s",
            job_id, review_id, str(e)[:300],
        )
        _log_overview_diagnostic(
            "job_error",
            level=logging.ERROR,
            job_id=job_id,
            review_id=review_id,
            stage="overview_check",
            error=str(e)[:300],
        )
        _result_set(job_id, {"ok": False, "error": f"개요/구조일반사항 확인 중 오류가 발생했습니다: {str(e)[:300]}"})
    finally:
        _progress_clear(job_id)


QUANTITY_DRAWING_NOTES_MAX_CHARS = 2000


def _drawing_notes_from_request(request):
    """The upload step's drawing notes, trimmed and capped; None when empty."""
    text = (request.POST.get("drawing_notes") or "").strip()
    return text[:QUANTITY_DRAWING_NOTES_MAX_CHARS] or None


def _with_drawing_notes(correction_context, drawing_notes):
    """Adds the drawing notes to the user context the overview prompt already carries."""
    if not drawing_notes:
        return correction_context
    block = ("[사용자 도면 메모 — 업로드 단계 누락 점검에서 입력. 도면이 다른 파일에 함께 "
             "들어 있다는 등 도면 위치 안내로 참고]\n" + drawing_notes)
    return f"{correction_context}\n\n{block}" if correction_context else block


# The project's basic facts as the person answered them on the first cards (1. 프로젝트 확인).
# They are remembered, not read: they help the AI find the right pages and are compared with
# what the drawings say, but never stand in for a value the drawings give.
# (key, label, kind, unit); a number's allowed range is in QUANTITY_PROJECT_PROFILE_RANGES.
QUANTITY_PROJECT_PROFILE_FIELDS = (
    ("project_name", "프로젝트명", "text", ""),
    ("project_type", "프로젝트 유형", "text", ""),
    ("structure_type", "주요 구조", "text", ""),
    ("building_count", "동 수", "int", "개 동"),
    ("basement_floors", "지하 층수", "int", "개층"),
    ("above_floors", "지상 최고층", "int", "층"),
    ("parking", "지하주차장", "text", ""),
    ("foundation_type", "기초 형식", "text", ""),
    ("excavation_type", "터파기·흙막이", "text", ""),
    ("drawing_phase", "도면 단계", "text", ""),
)
QUANTITY_PROJECT_PROFILE_RANGES = {"building_count": (1, 200), "basement_floors": (0, 20), "above_floors": (1, 150)}
QUANTITY_PROJECT_PROFILE_TEXT_MAX = 80
_PROJECT_PROFILE_UNKNOWN = {"모름", "잘 모르겠어요", "도면에서 확인", "-"}


def _clean_project_profile(raw):
    """The start cards' answers: known fields only, text trimmed and capped, whole numbers in
    range. Unknown answers (모름, blank, out of range) are left out. None when nothing is left."""
    if isinstance(raw, (str, bytes)):
        try:
            raw = json.loads(raw or "null")
        except ValueError:
            return None
    if not isinstance(raw, dict):
        return None
    profile = {}
    for key, _label, kind, _unit in QUANTITY_PROJECT_PROFILE_FIELDS:
        value = raw.get(key)
        if value is None or isinstance(value, (bool, dict, list)):
            continue
        if kind == "int":
            text = str(value).strip()
            if not re.fullmatch(r"\d{1,3}", text):
                continue
            low, high = QUANTITY_PROJECT_PROFILE_RANGES[key]
            if low <= int(text) <= high:
                profile[key] = int(text)
        else:
            text = re.sub(r"\s+", " ", str(value)).strip()[:QUANTITY_PROJECT_PROFILE_TEXT_MAX]
            if text and text not in _PROJECT_PROFILE_UNKNOWN:
                profile[key] = text
    return profile or None


def _project_profile_from_request(request):
    """The project_profile field (JSON) of an overview check; None when absent or empty."""
    return _clean_project_profile(request.POST.get("project_profile") or "")


def _project_profile_rows(profile):
    """(label, shown value) per answered field, in card order."""
    rows = []
    for key, label, _kind, unit in QUANTITY_PROJECT_PROFILE_FIELDS:
        if (profile or {}).get(key) is not None:
            rows.append((label, f"{profile[key]}{unit}"))
    return rows


def _with_project_profile(correction_context, profile):
    """Adds the start cards' answers to the user context, marked as a hint and not a correction:
    the overview prompt puts user corrections first, and these answers are from memory."""
    rows = _project_profile_rows(profile)
    if not rows:
        return correction_context
    block = ("[사용자 기본정보 — 시작 단계에서 사용자가 기억으로 답한 값입니다. 정정 내용이 아니므로 "
             "값의 근거로 쓰지 마세요. 사업개요·동별자료·기초 도면을 찾는 참고로만 쓰고, overview 값은 "
             "반드시 도면에서 읽은 그대로 채우세요. 도면에 없는 값을 이 정보로 채우지 마세요]\n" +
             "\n".join(f"- {label}: {value}" for label, value in rows))
    return f"{correction_context}\n\n{block}" if correction_context else block


@require_POST
@_admin_only_json
def api_quantity_overview_check(request):
    """개요/구조일반사항 사전 확인을 백그라운드로 시작한다. 본 추출(api_run_quantity)과
    완전히 동일한 kickoff+폴링 패턴이다 — 다만 표지/구조일반사항 몇 페이지만 쓰므로
    훨씬 빠르고 저렴하다.
    POST 필드: job_id(필수, 폴링용 일회성 토큰), review_id(필수, 이 확인 절차 세션 전체를
    식별하는 값 — 프론트가 흐름 시작 시 한 번만 만들어서 이후 모든 단계에 재사용해야 함),
    structural_pdf, architectural_pdf(둘 다 선택, 최소 1개는 있어야 함),
    correction_context(선택 — 사용자가 이전 확인에서 입력한 정정 텍스트, 재검토용)."""
    job_id = request.POST.get("job_id") or None
    if not job_id:
        return JsonResponse({"error": "job_id가 없습니다."}, status=400)

    # 낱장 파일(예: "A-015,016 사업개요,동별개요.dwg"처럼 파일명 자체에 내용이 적힌
    # 개별 PDF들)을 여러 개 선택해서 올릴 수도 있으므로 getlist로 전부 받는다 —
    # 예전에는 get()이라 프론트가 여러 파일을 보내도 그중 하나만 쓰였다.
    structural_pdf_files = request.FILES.getlist("structural_pdf")
    architectural_pdf_files = request.FILES.getlist("architectural_pdf")
    if not structural_pdf_files and not architectural_pdf_files:
        return JsonResponse({"error": "구조 또는 건축 PDF가 최소 1개는 필요합니다."}, status=400)

    structural_pdf_bytes, structural_page_hints = _merge_uploaded_pdfs(structural_pdf_files)
    architectural_pdf_bytes, architectural_page_hints = _merge_uploaded_pdfs(architectural_pdf_files)
    cad_uploads = _collect_request_cad_uploads(request)
    structural_zip_bytes, architectural_zip_bytes, _cad_merge_info = (
        _merge_uploaded_cad_sets(cad_uploads)
    )
    file_hashes = _review_file_hashes(
        structural_pdf_bytes, architectural_pdf_bytes,
        structural_zip_bytes, architectural_zip_bytes,
    )
    review_id = _canonical_review_id(request.user.pk, file_hashes)
    # 파일 내용이 달라지면 canonical id가 달라지고 새 레코드가 만들어지므로 이전 개요와
    # 모든 confirmed 상태가 새 파일에 승계되지 않는다.
    rec = _review_ensure(review_id, request.user.pk, file_hashes)
    correction_context = (request.POST.get("correction_context") or "").strip() or None
    force = str(request.POST.get("force") or "").lower() in {"1", "true", "yes"}
    # Notes typed on the upload step's drawing check ("the schedule is inside S-311" ...).
    # They reach the AI with the overview check and stay on the review record.
    drawing_notes = _drawing_notes_from_request(request)
    notes_changed = drawing_notes != rec.get("drawing_notes")
    if notes_changed:
        _review_update(review_id, drawing_notes=drawing_notes)
    # The start cards' answers stay on the record (the Excel and later checks read them). A
    # change alone does not read the drawings again: they are only a hint to the AI, and the
    # comparison with the drawings is made on screen ("다시 확인" reads again on request).
    project_profile = _project_profile_from_request(request)
    if project_profile != rec.get("project_profile"):
        _review_update(review_id, project_profile=project_profile)
    if (rec.get("overview") is not None and not force and not correction_context
            and not notes_changed):
        _result_set(job_id, {
            "ok": True,
            "results": {
                "overview": rec["overview"],
                "general_spec": rec.get("general_spec"),
                "page_detection": rec.get("overview_page_detection"),
            },
            "cache_hit": True,
        })
        return JsonResponse({
            "accepted": True, "job_id": job_id, "review_id": review_id, "cache_hit": True,
        })
    _progress_set(job_id, "queued", 0, 1, "대기열에 등록됨", stage_index=1, total_stages=1)
    thread = threading.Thread(
        target=_run_overview_check_job,
        args=(job_id, review_id, structural_pdf_bytes, architectural_pdf_bytes,
              _with_project_profile(_with_drawing_notes(correction_context, drawing_notes), project_profile)),
        kwargs={
            "architectural_page_hints": architectural_page_hints,
            "structural_page_hints": structural_page_hints,
        },
        daemon=True,
    )
    thread.start()
    return JsonResponse({"accepted": True, "job_id": job_id, "review_id": review_id})


@require_POST
@_admin_only_json
def api_quantity_general_notes_check(request):
    """개요 확정 뒤에만 실행되는 구조일반사항 전용 3단계."""
    job_id = request.POST.get("job_id") or None
    review_id = request.POST.get("review_id") or None
    if not job_id or not review_id:
        return JsonResponse({"error": "job_id와 review_id가 필요합니다."}, status=400)
    rec, err = _review_require_stage(review_id, "overview_confirmed", "프로젝트 개요")
    if err:
        return err
    if rec.get("_user_id") != str(request.user.pk):
        return JsonResponse({"error": "다른 사용자의 확인 절차입니다."}, status=403)
    structural_files = request.FILES.getlist("structural_pdf")
    cad_uploads = _collect_request_cad_uploads(request)
    if not structural_files and not cad_uploads:
        return JsonResponse({"error": "구조 PDF 또는 구조일반사항 CAD 후보가 필요합니다."}, status=400)
    structural_pdf_bytes, page_hints = _merge_uploaded_pdfs(structural_files)
    cad_names = [str(getattr(item, "name", "") or "") for item in cad_uploads]
    cad_inventory = _collect_cad_precheck_inventory(cad_uploads) if cad_uploads else {"records": []}
    general_item = CAD_PRECHECK_STRUCTURAL_ITEMS[0]
    cad_candidates = [
        record for record in cad_inventory.get("records") or []
        if _cad_item_matches(record, general_item)
    ]
    structural_zip_bytes, architectural_zip_bytes, _info = _merge_uploaded_cad_sets(cad_uploads)
    current_hashes = _review_file_hashes(
        structural_pdf_bytes=structural_pdf_bytes,
        structural_zip_bytes=structural_zip_bytes,
        architectural_zip_bytes=architectural_zip_bytes,
    )
    if not _matching_uploaded_files(rec, current_hashes):
        return JsonResponse({"error": "개요 확인 때와 업로드 파일이 다릅니다."}, status=409)
    force = str(request.POST.get("force") or "").lower() in {"1", "true", "yes"}
    if rec.get("general_spec") is not None and not force:
        _result_set(job_id, {
            "ok": True, "results": {"general_spec": rec["general_spec"]}, "cache_hit": True,
        })
        return JsonResponse({"accepted": True, "job_id": job_id, "cache_hit": True})
    _general_notes_log("job_received", job_id=job_id, review_id=review_id,
                       structural_pdf_names=[getattr(f, "name", "") for f in structural_files],
                       cad_candidate_names=cad_names,
                       cad_filename_only=True)
    _progress_set(job_id, "queued", 0, 1, "대기열에 등록됨", stage_index=1, total_stages=1)
    threading.Thread(
        target=_run_general_notes_job,
        args=(job_id, review_id, structural_pdf_bytes, page_hints, cad_candidates),
        daemon=True,
    ).start()
    return JsonResponse({"accepted": True, "job_id": job_id})


def _run_overview_revise_job(job_id, review_id, prior_result, correction_text, revision_stage):
    try:
        _progress_set(job_id, "overview_revise", 0, 1, "정정 내용 반영해서 재검토 중", stage_index=1, total_stages=1)
        data = revise_overview_and_spec_with_text(prior_result, correction_text)
        # 재검토 결과로 review 기록을 갱신한다. 정정된 새 데이터이므로, 혹시 이전에
        # 이미 확정돼 있던 게 있다면(예: 사용자가 확정 후 다시 이 단계로 돌아와 재검토한
        # 경우) 그 확정은 더 이상 유효하지 않다 — overview/general_spec/basement_plan
        # confirmed를 전부 무효화해서 사용자가 새 결과를 다시 확인하게 한다.
        _review_update(review_id, overview=data.get("overview"), general_spec=data.get("general_spec"))
        _review_reset_confirmations_from(review_id, revision_stage)
        _result_set(job_id, {"ok": True, "results": data})
    except Exception as e:
        _result_set(job_id, {"ok": False, "error": f"재검토 중 오류가 발생했습니다: {str(e)[:300]}"})
    finally:
        _progress_clear(job_id)


@require_POST
@_admin_only_json
def api_quantity_overview_revise(request):
    """개요/구조일반사항 "아니요" 정정을 텍스트 전용으로 재검토한다. api_quantity_overview_check와
    달리 도면 이미지를 다시 보내지 않는다 — 이전 추출 결과(JSON)와 사용자 정정 텍스트만 AI에
    보내서 토큰을 크게 아낀다.
    POST 필드: job_id(필수), review_id(필수), prior_result(필수, JSON 문자열), correction_text(필수)."""
    job_id = request.POST.get("job_id") or None
    if not job_id:
        return JsonResponse({"error": "job_id가 없습니다."}, status=400)

    review_id = request.POST.get("review_id") or None
    if not review_id:
        return JsonResponse({"error": "review_id가 없습니다."}, status=400)
    rec = _review_get(review_id)
    if rec is None or rec.get("_user_id") != str(request.user.pk):
        return JsonResponse({
            "error": "확인 절차 세션을 찾을 수 없습니다 — 시간이 너무 지났거나 잘못된 review_id입니다. "
                     "개요 확인부터 다시 진행해 주세요.",
        }, status=404)

    correction_text = (request.POST.get("correction_text") or "").strip()
    if not correction_text:
        return JsonResponse({"error": "정정 내용이 없습니다."}, status=400)

    # 브라우저 prior_result는 변조되거나 오래된 값일 수 있으므로 서버 저장값만 사용한다.
    prior_result = {
        "overview": rec.get("overview") or {},
        "general_spec": rec.get("general_spec") or {},
    }
    revision_stage = request.POST.get("stage") or "overview"
    if revision_stage not in ("overview", "general_spec"):
        return JsonResponse({"error": "재검토 단계가 올바르지 않습니다."}, status=400)

    _progress_set(job_id, "queued", 0, 1, "대기열에 등록됨", stage_index=1, total_stages=1)
    thread = threading.Thread(
        target=_run_overview_revise_job,
        args=(job_id, review_id, prior_result, correction_text, revision_stage),
        daemon=True,
    )
    thread.start()
    return JsonResponse({"accepted": True, "job_id": job_id})


# ─────────────────────────────────────────────
#  API: 지하주차장 각층평면도 사전 확인
#  — 구조일반사항 확인이 끝난 뒤, 본 추출(비용 큼) 전에 지하주차장 평면도로 보이는
#  페이지만 찾아서 부재 위치를 가볍게 읽고 색칠 미리보기를 만든다. 사용자가 색으로
#  부재 인식이 맞는지 확인한 뒤에만 비싼 본 추출을 시작한다.
# ─────────────────────────────────────────────
def _run_basement_plan_check_job(job_id, review_id, structural_pdf_bytes, correction_context):
    try:
        _progress_set(job_id, "basement_plan", 0, 1, "지하주차장 평면도 부재 인식 확인 중", stage_index=1, total_stages=1)

        if not structural_pdf_bytes:
            result = {
                "skipped": True, "reason": "구조 PDF가 없어 이 확인은 건너뜁니다.",
                "pages": [], "members": [], "annotated": [],
            }
            _review_update(review_id, basement_plan=result)
            _review_reset_confirmations_from(review_id, "basement_plan")
            _result_set(job_id, {"ok": True, "results": result})
            return

        total_pages = 0
        try:
            info = pdfinfo_from_bytes(structural_pdf_bytes)
            total_pages = int(info.get("Pages", 0) or 0)
        except Exception:
            total_pages = 0

        pages = _detect_basement_plan_pages(structural_pdf_bytes, total_pages)
        if not pages:
            result = {
                "skipped": True, "reason": "지하주차장 평면도로 보이는 페이지를 찾지 못했습니다.",
                "pages": [], "members": [], "annotated": [],
            }
            _review_update(review_id, basement_plan=result)
            _review_reset_confirmations_from(review_id, "basement_plan")
            _result_set(job_id, {"ok": True, "results": result})
            return

        data = extract_basement_plan_members(structural_pdf_bytes, pages, correction_context)
        annotated = build_basement_plan_preview(structural_pdf_bytes, data.get("members") or [])
        result = {
            "skipped": False,
            "pages": pages,
            "members": data.get("members") or [],
            "notes": data.get("notes") or [],
            "annotated": annotated,
        }
        _review_update(review_id, basement_plan=result)
        _review_reset_confirmations_from(review_id, "basement_plan")
        _result_set(job_id, {"ok": True, "results": result})
    except Exception as e:
        _result_set(job_id, {"ok": False, "error": f"지하주차장 평면도 확인 중 오류가 발생했습니다: {str(e)[:300]}"})
    finally:
        _progress_clear(job_id)


@require_POST
@_admin_only_json
def api_quantity_basement_plan_check(request):
    """본 추출 전, 지하주차장 각층평면도만 가볍게 읽어서 부재(벽/보/슬래브/계단 등) 색칠
    미리보기를 만든다. 지하주차장 평면도로 보이는 페이지를 못 찾으면 skipped=True로
    응답해서, 프론트가 이 확인 단계를 건너뛰고 바로 본 추출로 진행할 수 있게 한다.
    구조일반사항이 아직 확정되지 않은 review_id로는 진행할 수 없다(409) — 확인 순서를
    건너뛰고 API를 직접 두드리는 경로를 막기 위함.
    POST 필드: job_id(필수), review_id(필수, 구조일반사항까지 확정돼 있어야 함),
    structural_pdf(필수), correction_context(선택 — "아니요" 정정 재검토용, 해당 페이지
    이미지를 다시 보내되 이 몇 장뿐이라 여전히 저렴함)."""
    job_id = request.POST.get("job_id") or None
    if not job_id:
        return JsonResponse({"error": "job_id가 없습니다."}, status=400)

    review_id = request.POST.get("review_id") or None
    if not review_id:
        return JsonResponse({"error": "review_id가 없습니다."}, status=400)
    rec, err = _review_require_stage(review_id, "general_spec_confirmed", "구조일반사항")
    if err:
        return err
    if rec.get("_user_id") != str(request.user.pk):
        return JsonResponse({"error": "다른 사용자의 확인 세션입니다."}, status=403)

    # getlist: overview-check 단계와 똑같이 낱장 파일 여러 개를 받을 수 있어야 하고,
    # 병합 결과 바이트가 그 단계와 정확히 같아야 아래 해시 비교(_matching_uploaded_files)가
    # 통과한다 — 병합 로직(_merge_uploaded_pdfs)을 그대로 재사용해서 이를 보장한다.
    structural_pdf_files = request.FILES.getlist("structural_pdf")
    if not structural_pdf_files:
        return JsonResponse({"error": "구조 PDF가 필요합니다."}, status=400)

    structural_pdf_bytes, _structural_page_hints = _merge_uploaded_pdfs(structural_pdf_files)
    if not _matching_uploaded_files(
        rec, _review_file_hashes(structural_pdf_bytes=structural_pdf_bytes),
    ):
        _review_reset_confirmations_from(review_id, "overview")
        return JsonResponse({
            "error": "업로드 파일이 바뀌었습니다. 이전 개요와 확정 상태를 초기화했으니 개요부터 다시 확인해 주세요.",
        }, status=409)
    correction_context = (request.POST.get("correction_context") or "").strip() or None

    _progress_set(job_id, "queued", 0, 1, "대기열에 등록됨", stage_index=1, total_stages=1)
    thread = threading.Thread(
        target=_run_basement_plan_check_job,
        args=(job_id, review_id, structural_pdf_bytes, correction_context),
        daemon=True,
    )
    thread.start()
    return JsonResponse({"accepted": True, "job_id": job_id})


@require_POST
@_admin_only_json
def api_quantity_review_confirm(request):
    """개요/구조일반사항/지하주차장 평면도 각 단계를 "확정"한다 — 화면에서 사용자가
    "예, 맞습니다"를 눌렀을 때만 호출돼야 한다. 확정 후에는 그 값이 review_id 기록에
    영구히 남아 이후 단계(특히 api_run_quantity)가 클라이언트가 보내는 값이 아니라
    이 서버 기록을 신뢰하게 된다.
    POST 필드: review_id(필수), stage(필수, "overview" | "general_spec" | "basement_plan")."""
    review_id = request.POST.get("review_id") or None
    if not review_id:
        return JsonResponse({"error": "review_id가 없습니다."}, status=400)

    stage = request.POST.get("stage") or None
    if stage not in REVIEW_STAGE_ORDER:
        return JsonResponse({"error": f"알 수 없는 stage입니다: {stage!r}"}, status=400)

    rec = _review_get(review_id)
    if rec is None:
        return JsonResponse({
            "error": "확인 절차 세션을 찾을 수 없습니다 — 시간이 너무 지났거나 잘못된 review_id입니다. "
            "개요 확인부터 다시 진행해 주세요.",
        }, status=404)
    if rec.get("_user_id") != str(request.user.pk):
        return JsonResponse({"error": "다른 사용자의 확인 세션입니다."}, status=403)

    # 이 stage 앞 단계까지는 이미 확정돼 있어야 한다(순서를 건너뛰고 임의 stage를
    # 확정하는 걸 막기 위함). overview는 첫 단계라 앞 단계가 없다.
    stage_idx = REVIEW_STAGE_ORDER.index(stage)
    if stage_idx > 0:
        prior_stage = REVIEW_STAGE_ORDER[stage_idx - 1]
        if not rec.get(f"{prior_stage}_confirmed"):
            return JsonResponse({
                "error": f"이전 단계({prior_stage})가 아직 확정되지 않았습니다.",
            }, status=409)

    # 확정하려는 stage 자체의 데이터가 서버에 저장돼 있어야 한다(확인 호출을 아예
    # 건너뛰고 바로 확정만 두드리는 경로를 막기 위함). 예외: basement_plan은 애초에
    # "지하주차장 구조 PDF가 아예 없으면 확인 자체가 성립하지 않는" 선택적 단계다 —
    # 프론트가 구조 PDF가 없을 때 이 확인 호출 자체를 건너뛰므로 rec["basement_plan"]이
    # None으로 남을 수 있는데, 그 경우 api_run_quantity 쪽에서도 어차피 structural_pdf/
    # structural_zip이 없으면 구조 부재 추출 자체가 실행되지 않으므로 확정만 통과시켜도
    # "AI 부재인식을 확인 안 하고 넘어가는" 구멍이 생기지 않는다.
    if rec.get(stage) is None and stage != "basement_plan":
        return JsonResponse({
            "error": f"{stage} 확인 데이터가 없습니다 — 먼저 확인을 실행해 주세요.",
        }, status=409)

    ok = _review_update(review_id, **{f"{stage}_confirmed": True})
    if not ok:
        return JsonResponse({"error": "확정 처리 중 세션을 찾지 못했습니다."}, status=404)

    return JsonResponse({"ok": True, "review_id": review_id, "stage": stage, "confirmed": True})


# ─────────────────────────────────────────────
#  API: 수량산출 실행 (메인 엔드포인트)
# ─────────────────────────────────────────────
@require_POST
@_admin_only_json
def api_run_quantity(request):
    """
    파일 4개 받아서 수량산출을 백그라운드 스레드로 시작하고 즉시 응답한다.
    - structural_zip: 구조도면 ZIP (DWG)
    - structural_pdf: 구조도면 합본 PDF
    - architectural_zip: 건축도면 ZIP (DWG)
    - architectural_pdf: 건축도면 합본 PDF

    예전에는 이 요청 하나가 AI 배치 호출을 전부 끝낼 때까지(실제 도면 기준
    수십 분 걸릴 수 있음) 응답을 내보내지 않고 연결을 계속 붙잡고 있었다. 문제는
    응답 바이트가 1바이트도 안 나가는 채로 이렇게 오래 연결이 떠 있으면, 브라우저/
    OS/공유기 등 어딘가의 유휴(idle) 커넥션 타임아웃에 걸려 "네트워크 오류:
    Load failed"로 끊겨버릴 수 있다는 것 — 실제로 재현됐다. 이때 서버는 클라이언트가
    끊긴 걸 알 방법이 없어서 이미 시작한 AI 호출들을 계속 실행한다: 돈은
    나가는데 사용자는 결과를 영영 못 받는 최악의 조합이다.

    그래서 지금은 실제 작업(파일 파싱 + AI 호출)을 별도 스레드(_run_quantity_job)로
    던져놓고, 이 뷰는 파일을 바이트로 읽어 확보한 뒤 곧장 {"accepted": true, "job_id"}를
    돌려준다. 프론트엔드는 이미 갖고 있던 진행률 폴링(api_quantity_progress)을
    계속 돌리다가 done=true가 되면 같이 담겨오는 결과를 쓴다. 폴링은 몇 초짜리
    요청이 반복되는 구조라 중간에 한두 번 끊겨도 다음 폴링에서 다시 잡히고,
    서버 쪽 작업 자체는 브라우저 연결 상태와 무관하게 끝까지 실행된다.
    """
    cad_uploads = _collect_request_cad_uploads(request)
    # getlist: overview-check 단계와 동일하게 낱장 PDF 여러 개를 받을 수 있어야 하고,
    # 병합 결과가 그 단계와 바이트 단위로 똑같아야 아래 해시 비교가 통과한다 —
    # _merge_uploaded_pdfs를 그대로 재사용해서 이를 보장한다.
    structural_pdf_files = request.FILES.getlist("structural_pdf")
    architectural_pdf_files = request.FILES.getlist("architectural_pdf")

    if not any([cad_uploads, structural_pdf_files, architectural_pdf_files]):
        return JsonResponse({"error": "파일이 없습니다."}, status=400)

    # job_id는 프론트엔드가 업로드와 함께 보내는 임의 문자열이다. 백그라운드로
    # 처리한 결과를 나중에 어디로 돌려줘야 할지 이 값 하나로 찾으므로, 이제는
    # (진행률 표시가 선택사항이던 예전과 달리) 필수값이다.
    job_id = request.POST.get("job_id") or None
    if not job_id:
        return JsonResponse({"error": "job_id가 없습니다 — 새로고침 후 다시 시도해 주세요."}, status=400)

    # review_id 상태머신 강제: 개요→구조일반사항→지하주차장 평면도 확인을 전부
    # 확정하지 않고서는 본 추출(비용이 큰 실제 작업)을 시작할 수 없다. 클라이언트가
    # confirmed_general_spec을 뭘 보내든, 아래에서 서버가 review_id 기록으로 직접
    # 확정된 general_spec을 가져와 덮어쓴다 — API를 직접 두드려 임의의 구조일반사항을
    # 주입하거나 확인 단계를 생략하는 경로를 막기 위함.
    review_id = request.POST.get("review_id") or None
    if not review_id:
        return JsonResponse({"error": "review_id가 없습니다 — 개요/구조일반사항 확인부터 다시 진행해 주세요."}, status=400)
    review_rec, err = _review_require_stage(review_id, "basement_plan_confirmed", "지하주차장 평면도")
    if err:
        return err
    if review_rec.get("_user_id") != str(request.user.pk):
        return JsonResponse({"error": "다른 사용자의 확인 세션입니다."}, status=403)

    # 백그라운드 스레드에서는 Django의 request/FILES 객체를 더 이상 안전하게 쓸 수
    # 없다(요청-응답 주기가 끝나면 내부적으로 임시파일 등이 정리될 수 있음). 그래서
    # 응답을 만들기 전, 즉 요청이 아직 살아있는 지금 필요한 바이트를 전부 메모리로
    # 읽어두고 그 바이트만 스레드에 넘긴다.
    structural_zip_bytes, architectural_zip_bytes, cad_merge_info = (
        _merge_uploaded_cad_sets(cad_uploads)
    )
    structural_pdf_bytes, _structural_page_hints = _merge_uploaded_pdfs(structural_pdf_files)
    architectural_pdf_bytes, _architectural_page_hints = _merge_uploaded_pdfs(architectural_pdf_files)
    logger.info(
        "quantity_run_cad_uploads upload_count=%s upload_names=%s cad_count=%s "
        "structural_count=%s architectural_count=%s scan_complete=%s",
        cad_merge_info.get("upload_count"), cad_merge_info.get("upload_names"),
        cad_merge_info.get("cad_count"), cad_merge_info.get("structural_count"),
        cad_merge_info.get("architectural_count"), cad_merge_info.get("scan_complete"),
    )
    current_hashes = _review_file_hashes(
        structural_pdf_bytes, architectural_pdf_bytes,
        structural_zip_bytes, architectural_zip_bytes,
    )
    if not _matching_uploaded_files(review_rec, current_hashes):
        _review_reset_confirmations_from(review_id, "overview")
        return JsonResponse({
            "error": "업로드 파일이 바뀌었습니다. 이전 개요와 모든 확정 상태를 초기화했습니다.",
        }, status=409)

    # 개요/구조일반사항 사전 확인 단계에서 사용자가 확정한 general_spec — 클라이언트가
    # 보낸 값이 아니라 review_id 기록에 서버가 직접 저장해둔 값을 쓴다(신뢰의 기준점을
    # 서버로 옮김). general_spec_confirmed까지 확정돼야 이 함수까지 올 수 있으므로
    # (basement_plan_confirmed는 general_spec_confirmed보다 뒤 단계) 이 시점에는
    # review_rec["general_spec"]이 반드시 채워져 있다.
    confirmed_general_spec = review_rec.get("general_spec") or None

    progress_stages = []
    if architectural_zip_bytes or architectural_pdf_bytes:
        progress_stages += ["architectural", "elevation"]
    if structural_zip_bytes or structural_pdf_bytes:
        progress_stages.append("structural")
    progress_total_stages = len(progress_stages) or 1

    # 스레드가 실제로 시작해서 첫 _report_progress를 부르기 전까지는 진행률
    # 저장소가 비어있어, 그 짧은 틈에 프론트가 첫 폴링을 하면 found=false를 받고
    # "아직 시작 안 했나?"로 헷갈릴 수 있다. 미리 "대기열에 등록됨" 상태를 하나
    # 넣어둬서 그 틈을 없앤다.
    _progress_set(job_id, "queued", 0, 1, "대기열에 등록됨", stage_index=1, total_stages=progress_total_stages)

    thread = threading.Thread(
        target=_quantity_job_thread,
        args=(job_id, request.user.pk,
              {"structural_zip": structural_zip_bytes, "structural_pdf": structural_pdf_bytes,
               "architectural_zip": architectural_zip_bytes, "architectural_pdf": architectural_pdf_bytes},
              {"review_id": review_id, "confirmed_general_spec": confirmed_general_spec,
               "progress_stages": progress_stages}),
        daemon=True,
    )
    thread.start()

    return JsonResponse({"accepted": True, "job_id": job_id})


# Bump when what an AI step sees changes outside the prompts, model and inputs in _job_step_base,
# so steps saved by older code are not reused by a resume.
_JOB_STEP_VERSION = 2


def _job_step_base(meta):
    """Everything shared by the AI steps of one job; part of every saved step's key."""
    prompts = "\x00".join((MEMBER_EXTRACTION_SYSTEM_PROMPT, ARCHITECTURAL_SYSTEM_PROMPT,
                           ELEVATION_SECTION_SYSTEM_PROMPT))
    return {"version": _JOB_STEP_VERSION, "model": QUANTITY_AI_MODEL,
            "prompts": hashlib.sha256(prompts.encode("utf-8")).hexdigest(),
            "batch_pages": EXTRACTION_BATCH_PAGE_SIZE, "max_pages": MAX_PDF_PAGES_TO_AI,
            "architectural_batch_pages": ARCHITECTURAL_BATCH_PAGE_SIZE,
            "inputs": {name: info.get("sha256") for name, info in (meta.get("files") or {}).items()},
            "general_spec": (meta.get("settings") or {}).get("confirmed_general_spec")}


def _quantity_job_thread(job_id, owner, inputs, job_settings, kept=None):
    """Background body of a main analysis. Keeps the uploads (and, as the job goes, each
    finished AI step) so the owner can resume the job after a server restart, runs the job,
    and drops the kept files once a result is stored. `kept` is the saved record on a resume."""
    store = _job_inputs()
    if kept is None:
        kept = store.save(job_id, owner, inputs, job_settings)
    steps = store.steps(job_id, _job_step_base(kept)) if kept else None
    stages = list(job_settings.get("progress_stages") or [])
    try:
        _run_quantity_job(job_id, inputs.get("structural_zip"), inputs.get("structural_pdf"),
                          inputs.get("architectural_zip"), inputs.get("architectural_pdf"),
                          stages, len(stages) or 1, job_settings.get("confirmed_general_spec"), steps=steps)
    finally:
        try:
            if _result_get(job_id) is not None:
                store.discard(job_id)
        except Exception:  # the kept folder then expires on its own
            logger.warning("quantity_job_inputs_not_discarded job=%s", job_id[:16])


_STEP_KINDS = (("architectural-", "건축도면 분석 묶음"), ("elevation-", "입면/단면 검토 묶음"),
               ("structural-", "구조 부재 추출 배치"))


def _resume_note(reused):
    parts = [f"{label} {count}개" for prefix, label in _STEP_KINDS
             for count in [sum(1 for name in reused if name.startswith(prefix))] if count]
    return ("이어서 실행: 서버가 멈추기 전에 끝난 AI 단계(" + ", ".join(parts) + ")는 저장된 결과를 "
            "다시 사용했습니다 — 이 단계들은 AI를 다시 호출하지 않았습니다.")


def _run_quantity_job(job_id, structural_zip_bytes, structural_pdf_bytes,
                       architectural_zip_bytes, architectural_pdf_bytes,
                       progress_stages, progress_total_stages, confirmed_general_spec=None, steps=None):
    """api_run_quantity가 백그라운드 스레드로 실행시키는 실제 작업 본체.
    HTTP 요청/응답과 완전히 분리돼 있어서, 이 함수를 시작시킨 브라우저 연결이
    중간에 끊기든 말든 이 함수는 끝까지 실행되고, 최종 결과는 _RESULT_STORE에
    job_id로 저장된다 — 나중에 같은 job_id로 폴링하면(페이지를 새로고침해서
    다시 접속해도) 결과를 받을 수 있다."""

    def _report_progress(stage, current, total, label):
        try:
            stage_idx = progress_stages.index(stage) + 1
        except ValueError:
            stage_idx = 1
        _progress_set(job_id, stage, current, total, label,
                       stage_index=stage_idx, total_stages=progress_total_stages)

    def _cancelled():
        return _is_cancelled(job_id)

    results = {}
    elevation_data = None
    arch_dwg_data = {}  # architectural CAD also gives floor levels to the structural evidence
    cancelled_note_added = False

    def _note_cancelled_once():
        nonlocal cancelled_note_added
        if not cancelled_note_added:
            cancelled_note_added = True
            return "사용자가 취소를 요청하여 이후 단계는 처리하지 않았습니다 — 여기까지 처리된 결과만 표시합니다."
        return None

    try:
        try:
            # ── 건축 수량산출 + 입면도/단면도 검토 (구조 계산보다 먼저 실행 —
            #    여기서 읽은 층고/개구부를 구조 계산의 층고 대체값/개구부 대조에 사용) ──
            if (architectural_zip_bytes or architectural_pdf_bytes) and _cancelled():
                results["architectural"] = {"items": [], "missing_info": [_note_cancelled_once() or "사용자가 취소를 요청했습니다."], "warnings": []}
            elif architectural_zip_bytes or architectural_pdf_bytes:
                arch_dwg_data = {}

                if architectural_zip_bytes:
                    # 2026-07-27: REQUIRED_ARCHITECTURAL의 임의 코드(A-001 등)로 필터링하면
                    # 실제 프로젝트 파일명과 안 맞아 매칭 0건이 될 수 있으므로, ZIP 안의
                    # 모든 dwg/dxf를 대상으로 한다(코드 목록에 의존하지 않음).
                    arch_dwg_data = parse_dwg_from_zip(architectural_zip_bytes, background=True)

                # 건축 PDF는 쪽마다 어떤 도면인지(도면번호·제목) 먼저 맞춰 둔다. 건축 수량은 전체 쪽을,
                # 입면/단면 검토는 입면·단면도 쪽만 몇 쪽씩 나눠 읽는다(쪽수 제한·한꺼번에 렌더링 없음).
                arch_plan = _architectural_page_plan(architectural_pdf_bytes, arch_dwg_data) if architectural_pdf_bytes else None

                if arch_dwg_data or (arch_plan and arch_plan["total"]):
                    _report_progress("architectural", 0, 1, "건축도면 분석 중")
                    try:
                        results["architectural"] = analyze_architectural_drawings(
                            arch_dwg_data, architectural_pdf_bytes, plan=arch_plan, steps=steps, cancel_cb=_cancelled,
                            progress_cb=lambda i, n: _report_progress("architectural", i, n, f"건축도면 분석 묶음 {i}/{n} 처리 중"),
                        )
                    except Exception as e:
                        results["architectural"] = {"error": str(e), "items": [], "missing_info": [f"건축 수량산출 처리 중 오류가 발생했습니다: {str(e)[:300]}"], "warnings": []}
                    _report_progress("architectural", 1, 1, "건축도면 분석 완료")

                    if _cancelled():
                        elevation_data = dict(_EMPTY_ELEVATION_SECTION, notes=[_note_cancelled_once() or "사용자가 취소를 요청했습니다."])
                    else:
                        # 입면도/단면도 검토: 층고 + 개구부(창호) 목록만 별도로 읽음
                        _report_progress("elevation", 0, 1, "입면/단면 검토 중")
                        try:
                            elevation_data = review_elevations_and_sections(
                                arch_dwg_data, architectural_pdf_bytes, plan=arch_plan, steps=steps, cancel_cb=_cancelled,
                                progress_cb=lambda i, n: _report_progress("elevation", i, n, f"입면/단면 검토 묶음 {i}/{n} 처리 중"),
                            )
                        except Exception as e:
                            elevation_data = dict(_EMPTY_ELEVATION_SECTION, notes=[f"입면/단면 검토 중 오류: {str(e)[:200]}"])
                        _report_progress("elevation", 1, 1, "입면/단면 검토 완료")
                else:
                    # 파일은 올렸지만 CAD도 PDF 쪽도 읽을 게 없어서 분석을 아예 시작도 못한 경우 —
                    # 이 사유를 architectural.missing_info에 남겨서 프론트엔드가 결과가 0건일 때
                    # "왜"인지 보여줄 수 있게 한다.
                    results["architectural"] = {"items": [], "missing_info": [
                        "건축도면 파일에서 읽을 수 있는 데이터가 없습니다 — ZIP/PDF가 비어있거나 손상됐을 수 있습니다."
                    ], "warnings": []}

            # ── 구조 수량산출 ──
            if structural_zip_bytes or structural_pdf_bytes:
                dwg_data = {}

                if structural_zip_bytes:
                    # 2026-07-27: 여기서 REQUIRED_STRUCTURAL의 임의 코드(S-001~S-501 등)로
                    # 필터링하던 게 실제 프로젝트(부천 현장 등)의 실제 도면번호 규칙과 전혀
                    # 안 맞아 항상 매칭 0건 -> dwg_data가 매번 빈 딕셔너리로 나왔을 가능성이
                    # 크다(구조 PDF 기반 AI 추출은 그대로 진행되지만, ZIP으로 올린 DWG의
                    # 기하 데이터가 보조 자료로 전혀 반영되지 않고 조용히 버려진 것). 도면번호
                    # 목록에 의존하지 않고 ZIP 안의 모든 dwg/dxf를 대상으로 바꾼다.
                    dwg_data = parse_dwg_from_zip(structural_zip_bytes, background=True)

                # structural_pdf_bytes는 이미 파라미터로 받은 원본 바이트 그대로 사용한다 —
                # 여기서 미리 전부 이미지로 렌더링하지 않는다(대형 도면집을 한꺼번에
                # 렌더링하면 메모리를 너무 많이 써서 서버가 죽을 수 있다). extract_structural_
                # members()가 배치 단위로 필요한 페이지만 그때그때 렌더링한다.

                if _cancelled() and (dwg_data or structural_pdf_bytes):
                    results["structural"] = {
                        "items": [],
                        "missing_info": [_note_cancelled_once() or "사용자가 취소를 요청했습니다."],
                        "warnings": [],
                    }
                elif dwg_data or structural_pdf_bytes:
                    try:
                        # 1단계: AI는 '읽기'만 (구조화된 부재 리스트). progress_cb로 배치별
                        # 진행상황("배치 3/6 처리 중")을 폴링 저장소에 실시간으로 남긴다. cancel_cb는
                        # 취소 요청이 들어오면 아직 시작 안 한 배치들을 건너뛰게 한다(비용 절약).
                        def _structural_progress_cb(idx, total):
                            _report_progress("structural", idx, total, f"구조 부재 추출 배치 {idx}/{total} 처리 중")

                        members = extract_structural_members(
                            dwg_data, structural_pdf_bytes, progress_cb=_structural_progress_cb, cancel_cb=_cancelled,
                            confirmed_general_spec=confirmed_general_spec, steps=steps,
                        )
                        if steps and steps.reused:
                            members.setdefault("notes", []).append(_resume_note(steps.reused))
                        source_manifest = _build_source_manifest(dwg_data, structural_pdf_bytes)
                        members = attach_member_sources(members, source_manifest)
                        members = _attach_member_links(members, dwg_data, arch_dwg_data)
                        input_coverage = []
                        for filename, parsed in (dwg_data or {}).items():
                            reason = parsed.get("error")
                            if not reason and parsed.get("unreadable_objects"):
                                reason = "일부 CAD 객체를 읽지 못했습니다"
                            input_coverage.append({"file": filename, "status": "incomplete" if reason else "parsed", "reason": reason})
                            if reason:
                                members.setdefault("notes", []).append(f"CAD 보조 판독 미완료: {filename} — {reason}")
                        members["input_coverage"] = input_coverage
                        # 색칠된 도면 미리보기 — AI가 채운 bbox(부재 위치)를 원본 페이지 위에
                        # 색상 박스로 그려서, 의뢰인이 채팅창에서 놓친 벽/보가 있는지 직접 확인할
                        # 수 있게 한다. bbox 데이터가 없거나 실패해도 예외를 던지지 않는 보조
                        # 기능이라, 여기서 문제가 생겨도 이후 흐름에는 영향이 없다.
                        try:
                            annotated_pages = build_annotated_pages(structural_pdf_bytes, members)
                        except Exception as e:
                            annotated_pages = []
                            results.setdefault("structural_warnings_pre", []).append(
                                f"색칠된 도면 미리보기 생성 중 오류가 발생했습니다: {str(e)[:200]}"
                            )

                        if job_id and not _cancelled():
                            # ── 실제 물량 계산 전에 사용자 확인을 거치게 한다 ──
                            # 여기서 바로 계산하지 않고 members를 job_id로 저장해두고, 프론트가
                            # "도면 확인" 팝업에서 사용자 확인/수정을 받은 뒤 /api/quantity/confirm-review/
                            # 로 다시 요청해야 실제 계산(compute_structural_quantities)이 실행된다.
                            _extraction_store_set(job_id, members, elevation_data)
                            incomplete_reasons = _extraction_incomplete_reasons(members)
                            results["structural"] = {
                                "review_required": True,
                                "job_id": job_id,
                                "annotated_pages": annotated_pages,
                                "checklist": _build_review_checklist(members),
                                "warnings": results.pop("structural_warnings_pre", []),
                                # 응답 잘림/배치 실패/취소 등으로 이 추출 결과가 온전하지 않을 때, 검토
                                # 팝업이 "체크리스트만 보면 끝"이 아니라 눈에 띄게 경고하고 명시적 확인을
                                # 받게 하기 위한 플래그 — 조용히 부분 결과로 확정 계산까지 가는 걸 막는다.
                                "extraction_incomplete": bool(incomplete_reasons),
                                "incomplete_reasons": incomplete_reasons[:5],
                                "input_coverage": input_coverage,
                                "source_manifest": source_manifest,
                                "member_links": members.get("member_links") or {},
                            }
                        else:
                            # job_id가 없는 경우를 위한 방어적 fallback — 리뷰 단계 없이 바로 계산.
                            # 검토 팝업을 거치지 않으므로 _apply_member_corrections의 검증도 못 받는다 —
                            # 그래서 여기서 직접 _sanitize_raw_members를 거쳐 원본값(count=0/음수 등)을
                            # 계산에 넣기 전에 한 번 더 걸러낸다.
                            incomplete_reasons = _extraction_incomplete_reasons(members)
                            sanitized_members = _sanitize_raw_members(members)
                            results["structural"] = compute_structural_quantities(sanitized_members, elevation_data)
                            results["structural"]["source_manifest"] = source_manifest
                            results["structural"]["member_links"] = members.get("member_links") or {}
                            results["structural"]["_raw_members"] = sanitized_members  # 디버그/검증용
                            if elevation_data:
                                results["structural"]["_elevation_section"] = elevation_data  # 디버그/검증용
                            results["structural"]["massing"] = compute_massing_model(sanitized_members, elevation_data)
                            results["structural"]["annotated_pages"] = annotated_pages
                            results["structural"]["extraction_incomplete"] = bool(incomplete_reasons)
                            results["structural"]["incomplete_reasons"] = incomplete_reasons[:5]
                            for w in results.pop("structural_warnings_pre", []):
                                results["structural"].setdefault("warnings", []).append(w)
                    except Exception as e:
                        results["structural"] = {
                            "error": str(e), "items": [],
                            "missing_info": [f"구조 수량산출 처리 중 오류가 발생했습니다: {str(e)[:300]}"],
                            "warnings": [],
                        }
                else:
                    # 파일은 올렸지만 dwg_data/structural_pdf_bytes 둘 다 비어서(빈 ZIP, 빈 PDF 등)
                    # 추출을 아예 시작도 못한 경우 — 이전에는 이 경우 results에 "structural" 키
                    # 자체가 생기지 않아, 프론트엔드에서 "왜 실패했는지" 전혀 알 수 없는 상태로
                    # 그냥 "추출하지 못했어요"만 표시됐다. 실제 원인을 missing_info에 남겨서
                    # 화면에 보이도록 한다.
                    results["structural"] = {
                        "items": [],
                        "missing_info": ["구조도면 파일에서 읽을 수 있는 데이터가 없습니다 — ZIP/PDF가 비어있거나 손상됐을 수 있습니다."],
                        "warnings": [],
                    }
        finally:
            # 작업이 끝나면(성공/실패 무관) 진행률/취소 항목을 정리한다. 결과는 그 앞에
            # _result_set으로 먼저 저장해둬야, 정리와 폴링이 같은 순간에 겹쳐도 프론트가
            # "진행 중도 아니고 결과도 없음" 틈새를 보지 않는다.
            _result_set(job_id, {"ok": True, "results": results})
            _progress_clear(job_id)
            _cancel_clear(job_id)
    except Exception as e:
        # 위 로직 내부의 각 단계는 이미 자체적으로 try/except를 갖고 있어 개별 오류를
        # results 안에 담아 처리하지만, 혹시 그 바깥에서 예상 못한 예외가 튀어나오는
        # 경우까지의 안전망이다 — 이게 없으면 스레드가 조용히 죽어버리고 프론트는
        # 영원히 "진행 중"만 보게 된다(그리고 그 시점까지 쓴 AI 비용은 그냥 날아간다).
        _result_set(job_id, {"ok": False, "error": f"수량산출 처리 중 예상치 못한 오류가 발생했습니다: {str(e)[:300]}"})
        _progress_clear(job_id)
        _cancel_clear(job_id)


@require_POST
@_admin_only_json
def api_quantity_confirm_review(request):
    """도면 확인 팝업에서 "진행" 버튼을 눌렀을 때 호출되는 엔드포인트.
    api_run_quantity가 job_id로 임시 저장해둔 추출 결과(members)를 꺼내와서,
    사용자가 체크리스트에서 지정한 corrections(제거/수정)을 반영한 뒤에야
    실제 물량 계산(compute_structural_quantities)을 실행한다.
    corrections 형식(JSON 문자열, POST의 "corrections" 필드):
      [{"review_id": "columns:3", "action": "remove"},
       {"review_id": "walls:5", "action": "edit", "fields": {"count": 4, "length_m": 3.6}}]
    """
    job_id = request.POST.get("job_id") or None
    if not job_id:
        return JsonResponse({"error": "job_id가 없습니다."}, status=400)

    raw_corrections = request.POST.get("corrections") or "[]"
    try:
        corrections = json.loads(raw_corrections)
        if not isinstance(corrections, list) or not all(isinstance(item, dict) for item in corrections):
            raise ValueError("corrections must be a list of objects")
        correction_hash = hashlib.sha256(json.dumps(corrections, sort_keys=True, allow_nan=False).encode()).hexdigest()
    except (TypeError, ValueError):
        return JsonResponse({"error": "수정사항은 올바른 JSON 배열이어야 합니다. 검토 내용을 다시 확인해 주세요."}, status=400)
    state = _quantity_state()
    cached = state.get("confirmation", job_id)
    if cached:
        if cached["fingerprint"] != correction_hash:
            return JsonResponse({"error": "이미 다른 수정사항으로 확정된 작업입니다. 새 검토 작업을 시작해 주세요."}, status=409)
        return JsonResponse(cached["response"])
    if not state.claim_confirmation(job_id, correction_hash):
        return JsonResponse({"error": "이 작업의 계산을 처리 중입니다. 잠시 후 다시 확인해 주세요."}, status=409)

    # Another request may have committed between the first lookup and our claim.
    cached = state.get("confirmation", job_id)
    if cached:
        state.pop("confirmation_lock", job_id)
        if cached["fingerprint"] != correction_hash:
            return JsonResponse({"error": "이미 다른 수정사항으로 확정된 작업입니다. 새 검토 작업을 시작해 주세요."}, status=409)
        return JsonResponse(cached["response"])

    # pop이 아니라 get(읽기 전용)으로 꺼낸다 — 여기서 바로 지워버리면, 아래 계산 중
    # 예외가 나서 500을 반환했을 때 저장 데이터가 이미 사라져서 사용자가 재시도할
    # 방법이 없어(AI 추출부터 다시 해야 함) 비용 낭비가 컸다. 계산이 실제로
    # 성공했을 때만 아래에서 별도로 pop해서 지운다.
    stored = _extraction_store_get(job_id)
    if not stored:
        state.pop("confirmation_lock", job_id)
        return JsonResponse({
            "error": "검토할 추출 결과를 찾을 수 없습니다 — 보관 기간(7일)이 지났거나 "
                     "이미 처리된 job_id일 수 있습니다. 도면을 다시 업로드해서 분석해 주세요.",
        }, status=404)

    members = stored.get("members") or _EMPTY_MEMBERS
    try:
        valid_ids = {item["review_id"] for item in _build_review_checklist(members)}
        seen_ids = set()
        for correction in corrections:
            member_id = correction.get("review_id")
            action = correction.get("action")
            invalid = (not isinstance(member_id, str) or member_id not in valid_ids or
                       member_id in seen_ids or not isinstance(action, str) or action not in {"edit", "remove"})
            if not invalid and action == "edit":
                fields = correction.get("fields")
                allowed = set(_MEMBER_SUMMARY_FIELDS.get(member_id.split(":")[0], [])) | {"rebar_layers"}
                invalid = not isinstance(fields, dict) or not fields or not set(fields).issubset(allowed)
                if not invalid:
                    for name, value in fields.items():
                        valid, _detail = (_validate_rebar_layers_correction(value) if name == "rebar_layers"
                                          else _validate_correction_field(name, value))
                        if not valid:
                            invalid = True
                            break
            if invalid:
                state.pop("confirmation_lock", job_id)
                return JsonResponse({"error": "수정 대상·작업·값이 올바르지 않습니다. 검토 내용을 고친 뒤 다시 확정해 주세요."}, status=400)
            seen_ids.add(member_id)
    except (TypeError, ValueError, AttributeError):
        state.pop("confirmation_lock", job_id)
        return JsonResponse({"error": "수정사항의 형식이 올바르지 않습니다. 검토 데이터를 고친 뒤 다시 확정해 주세요."}, status=400)
    elevation_data = stored.get("elevation_data")

    try:
        corrected_members, rejected_notes = _apply_member_corrections(members, corrections)
        corrected_members = _refresh_member_evidence(corrected_members)
        structural_results = compute_structural_quantities(corrected_members, elevation_data)
        structural_results["source_manifest"] = corrected_members.get("source_manifest") or {}
        structural_results["member_links"] = corrected_members.get("member_links") or {}
        structural_results["_raw_members"] = corrected_members  # 디버그/검증용
        if elevation_data:
            structural_results["_elevation_section"] = elevation_data  # 디버그/검증용
        structural_results["massing"] = compute_massing_model(corrected_members, elevation_data)
        applied_count = len(corrections)
        if applied_count > 0:
            structural_results.setdefault("warnings", []).insert(
                0, f"도면 확인 단계에서 {applied_count}건의 수정사항이 반영됐습니다."
            )
        for note in rejected_notes:
            structural_results.setdefault("warnings", []).append(note)

        # 추출이 애초에 불완전했다면(응답 잘림/배치 실패/취소) 검토 팝업 단계에서 이미
        # 경고했지만, 확정 계산 결과(엑셀/최종 요약)에도 이 사실이 묻히지 않게 계속 남긴다.
        incomplete_reasons = _extraction_incomplete_reasons(members)
        structural_results["extraction_incomplete"] = bool(incomplete_reasons)
        structural_results["input_coverage"] = members.get("input_coverage") or []
        if incomplete_reasons:
            structural_results.setdefault("warnings", []).insert(
                0, "⚠ 이 결과는 도면 인식이 불완전한 상태(응답 잘림/배치 실패 등)에서 확정됐습니다 — "
                   "전문가 검토 없이 확정 물량으로 사용하지 마세요."
            )
    except Exception as e:
        state.pop("confirmation_lock", job_id)
        # 계산 실패 — 저장 데이터를 지우지 않았으니(_extraction_store_get을 썼음) 같은
        # job_id/corrections로 다시 POST하면 AI 재추출 없이 재시도할 수 있다.
        return JsonResponse({
            "error": f"수정사항 반영 후 물량 계산 중 오류가 발생했습니다: {str(e)[:300]} "
                     "— 도면을 다시 분석하지 않아도 같은 화면에서 다시 시도할 수 있습니다.",
        }, status=500)

    response = {"ok": True, "results": {"structural": structural_results}}
    try:
        state.finish_confirmation(job_id, correction_hash, response)
    except Exception:
        state.pop("confirmation_lock", job_id)
        logger.exception("quantity_confirmation_commit_failed job_id=%s", job_id)
        return JsonResponse({"error": "계산 결과를 저장하지 못했습니다. 검토 데이터는 유지됩니다. 다시 확정해 주세요."}, status=500)
    return JsonResponse(response)



@require_POST
@_admin_only_json
def api_quantity_cancel(request):
    """취소 요청 엔드포인트. 프론트엔드가 "취소" 버튼을 누르면 job_id를 담아 호출한다.
    api_run_quantity가 아직 처리 중이면(같은 job_id로 폴링 저장소에 진행상황이 있으면)
    다음 체크포인트(다음 배치/다음 단계 시작 전)에서 이 요청을 확인하고 이후 단계를
    건너뛴다. 이미 시작된 AI 호출 1개는 중간에 끊을 방법이 없어 끝까지 처리된다."""
    job_id = request.POST.get("job_id") or None
    if not job_id:
        return JsonResponse({"error": "job_id가 없습니다."}, status=400)
    _cancel_request(job_id)
    return JsonResponse({"ok": True})


def _interrupted_payload(job_id, owner):
    info = _job_inputs().resume_info(job_id, owner)
    payload = {"found": True, "done": True, "ok": False, "interrupted": True, "resumable": bool(info)}
    if info:
        payload.update(saved_steps=info["saved_steps"], structural_batches=info["structural_batches"],
                       resume_until=info["expires_at"])
        payload["error"] = ("분석을 실행하던 서버 작업이 중단됐습니다(서버 재시작 등). 올린 파일"
                            + (f"과 끝난 AI 단계 {info['saved_steps']}개가" if info["saved_steps"] else "이")
                            + " 저장돼 있어 이어서 실행할 수 있습니다.")
    else:
        payload["error"] = "분석을 실행하던 서버 작업이 중단됐습니다. 저장된 확인 결과는 유지됩니다. 분석을 다시 시작해 주세요."
    return payload


@require_POST
@_admin_only_json
def api_quantity_resume(request):
    """Continue a main analysis whose server worker stopped (for example a restart during a deploy).

    Only the job's owner can resume, only when its worker is gone and no result was stored, and
    only from the uploads kept for that job. AI steps that finished before the stop are reused,
    so only the remaining steps call the AI. Nothing resumes on its own."""
    job_id = request.POST.get("job_id") or None
    if not job_id:
        return JsonResponse({"error": "job_id가 없습니다."}, status=400)
    if _result_get(job_id) is not None:
        return JsonResponse({"error": "이미 끝난 작업입니다. 저장된 결과를 열어 주세요."}, status=409)
    job = _quantity_state().get("job", job_id) or {}
    if job.get("operation") != "api_run_quantity":
        return JsonResponse({"error": "이어서 실행할 수 있는 분석 작업이 아닙니다."}, status=400)
    store = _job_inputs()
    loaded = store.load(job_id, request.user.pk)
    if loaded is None:
        return JsonResponse({"error": "이어서 실행할 업로드 파일이 남아 있지 않습니다(보관 기간 경과 등). "
                                      "파일을 다시 올려 새로 시작해 주세요.", "resumable": False}, status=410)
    inputs, job_settings, kept = loaded
    claim = _quantity_state().claim_resume(job_id, request.user.pk)
    if claim == "running":
        return JsonResponse({"error": "아직 실행 중인 작업입니다. 진행 상황을 확인해 주세요."}, status=409)
    if claim != "resumed":
        return JsonResponse({"error": "저장된 작업을 찾을 수 없습니다."}, status=404)
    info = store.resume_info(job_id, request.user.pk) or {}
    stages = list(job_settings.get("progress_stages") or [])
    try:
        _cancel_clear(job_id)
        _progress_set(job_id, "queued", 0, 1, "이어서 실행 대기 중", stage_index=1, total_stages=len(stages) or 1)
        threading.Thread(target=_quantity_job_thread, args=(job_id, request.user.pk, inputs, job_settings, kept),
                         daemon=True).start()
    except BaseException:
        _quantity_state().update("job", job_id, {"pid": 0})  # shown as interrupted again, not running
        raise
    logger.info("quantity_job_resumed job=%s saved_steps=%s", job_id[:16], info.get("saved_steps"))
    return JsonResponse({"accepted": True, "job_id": job_id, "saved_steps": info.get("saved_steps", 0),
                         "structural_batches": info.get("structural_batches", 0)})


@require_http_methods(["GET", "POST"])
@_admin_only_json
def api_quantity_progress(request):
    """진행률 폴링 엔드포인트. 프론트엔드가 api_run_quantity 요청을 보낸 직후부터
    주기적으로(예: 1.5초마다) job_id를 담아 호출해서 지금 어느 단계/배치까지 됐는지 읽는다.

    api_run_quantity가 백그라운드 스레드로 바뀌면서, 이 엔드포인트가 진행상황뿐 아니라
    "다 끝났을 때 최종 결과"까지 같이 실어 나르는 역할을 겸한다 — 별도의 결과 조회
    엔드포인트를 새로 안 만들고, 프론트가 이미 돌리고 있던 폴링 루프 하나로 충분하게
    했다. 결과 저장소(_RESULT_STORE)를 먼저 확인해서 있으면 done=true와 함께 그대로
    돌려주고, 없으면 진행 중 저장소(_PROGRESS_STORE)를 본다. 둘 다 없으면(아직 시작
    전이거나 TTL로 이미 정리된 경우) found=false로 응답한다 — 프론트는 이 경우 "진행
    중"으로만 표시하고 굳이 오류 취급하지 않는다."""
    job_id = request.POST.get("job_id") or request.GET.get("job_id") or None
    if not job_id:
        return JsonResponse({"found": False})

    result = _result_get(job_id)
    if result is not None:
        payload = {"found": True, "done": True}
        payload.update({k: v for k, v in result.items() if k != "_created_at"})
        return JsonResponse(payload)

    job = _quantity_state().get("job", job_id)
    if job and not worker_alive(job.get("pid")):
        return JsonResponse(_interrupted_payload(job_id, request.user.pk))

    progress = _progress_get(job_id)
    if not progress:
        return JsonResponse({"found": False, "done": False})
    return JsonResponse({
        "found": True,
        "done": False,
        "stage": progress.get("stage"),
        "current": progress.get("current"),
        "total": progress.get("total"),
        "label": progress.get("label"),
        "stage_index": progress.get("stage_index"),
        "total_stages": progress.get("total_stages"),
    })


@require_http_methods(["GET"])
@_admin_only_json
def api_quantity_jobs(request):
    """List this user's recent main analysis jobs without returning drawing content."""
    state = _quantity_state()
    jobs = []
    for job in state.owner_jobs(request.user.pk):
        if job["operation"] != "api_run_quantity":
            continue
        result = state.get("result", job["job_id"])
        structural = ((result or {}).get("results") or {}).get("structural") or {}
        component_errors = any(isinstance(value, dict) and value.get("error")
                               for value in ((result or {}).get("results") or {}).values())
        status = ("failed" if result and (result.get("ok") is False or structural.get("error")) else
                  "review_required" if structural.get("review_required") else
                  "partial" if structural.get("extraction_incomplete") or component_errors else
                  "completed" if result else
                  "running" if worker_alive(job.get("pid")) else "interrupted")
        row = {"job_id": job["job_id"], "created_at": job["created_at"], "status": status}
        if status == "interrupted":
            row["resumable"] = _job_inputs().resume_info(job["job_id"], request.user.pk) is not None
        jobs.append(row)
        if len(jobs) >= 20:
            break
    return JsonResponse({"ok": True, "jobs": jobs, "retention_days": 7})


# ─────────────────────────────────────────────
#  API: 엑셀 다운로드
# ─────────────────────────────────────────────
_XLSX_FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@", "\t", "\r")


def _xlsx_injection_guard(value):
    """엑셀/구글시트 수식 인젝션(CSV/XLSX Injection) 방지.

    openpyxl은 셀 값이 "="로 시작하는 문자열이면 자동으로 그 셀을 수식(formula) 타입으로
    인식해서 저장한다 — 즉 AI가 도면에서 읽어온 mark/note/zone 같은 텍스트에 우연히
    (또는 악의적으로 조작된 도면 파일을 통해 의도적으로) "=1+1", "=CMD(...)" 같은 문자열이
    들어있으면, 그게 그대로 실행 가능한 엑셀 수식이 돼서 파일을 여는 사람의 PC에서
    임의 동작(외부 프로그램 실행 등, 구버전 Excel의 DDE 취약점 포함)으로 이어질 수 있다.
    "+", "-", "@"로 시작하는 값도 일부 스프레드시트 프로그램에서 수식으로 해석될 수 있어
    함께 막는다. 이런 문자로 시작하면 앞에 작은따옴표를 붙여 순수 텍스트로 강제한다."""
    if isinstance(value, str) and value[:1] in _XLSX_FORMULA_TRIGGER_CHARS:
        return "'" + value
    return value


def _level_name(level):
    if level in _LEVEL_NAMES:
        return _LEVEL_NAMES[level]
    return ("지하" + level[1:] + "층") if level.startswith("B") else (level + "층")


def _append_level_rows(sheet, type_name, data):
    """CAD storey heights per section and level, beside the heights the AI read from elevations."""
    table = (data.get("member_links") or {}).get("levels") or {}
    ai_heights = {}
    for row in ((data.get("_elevation_section") or {}).get("floor_heights") or []):
        for level in quantity_member_links.parse_zone_levels(row.get("level")) or []:
            ai_heights.setdefault(level, row.get("height_m"))
    conflicts = {}
    for conflict in table.get("conflicts") or []:
        conflicts.setdefault((conflict["section"], conflict["level"]), []).append(conflict)
    for section, info in sorted((table.get("sections") or {}).items()):
        levels = set(info.get("elevations") or {}) | set(info.get("heights") or {})
        for level in sorted(levels, key=lambda lv: quantity_levels.rank(lv) if quantity_levels.rank(lv) is not None else 9999):
            height = (info.get("heights") or {}).get(level) or {}
            notes = [_LEVEL_CONFLICT_TEXT[c["reason"]].format(values=", ".join(map(str, c.get("values") or [])))
                     for c in conflicts.get((section, level), []) if c.get("reason") in _LEVEL_CONFLICT_TEXT]
            sheet.append([_xlsx_injection_guard(v) for v in [type_name, section, _level_name(level)]]
                         + [(info.get("elevations") or {}).get(level, ""), height.get("height_m", ""),
                            _xlsx_injection_guard(_LEVEL_SOURCE_LABELS.get(height.get("source"), "")),
                            _xlsx_injection_guard(", ".join(height.get("sheets") or [])),
                            ai_heights.get(level, "") if level not in ("GL",) else "",
                            _xlsx_injection_guard(" / ".join(notes))])


def _append_estimate_rows(sheet, type_name, data):
    """CAD-based gross concrete per mark and plan, then totals beside the AI-based calculation."""
    links = data.get("member_links") or {}
    if not links.get("marks"):
        return
    try:  # rebuilt from the stored links and levels, so it never goes stale or takes storage
        estimate = quantity_cad_estimate.estimate(links, links.get("levels") or {})
    except Exception as exc:
        logger.warning("quantity_cad_estimate_failed error=%s", str(exc)[:200])
        return
    for row in estimate.get("rows") or []:
        levels = row.get("levels") or []
        heights = row.get("height_m") or []
        notes = ["두께는 CAD 실측값(일람표 없음)"] if "measured_thickness" in (row.get("notes") or []) else []
        sheet.append([_xlsx_injection_guard(v) for v in [
            type_name, _ESTIMATE_CATEGORY_LABELS.get(row["category"], row["category"]), row.get("mark") or "",
            row.get("drawing_number") or "", row.get("section") or "", "~".join(levels)]]
            + [row.get("floors") or "", row.get("count") if row.get("count") is not None else "",
               row.get("length_m") if row.get("length_m") is not None else "",
               _xlsx_injection_guard(row.get("member_section") or ""), ", ".join(str(h) for h in heights),
               row.get("concrete_m3"), _xlsx_injection_guard(", ".join(notes))])
    if not estimate.get("rows"):
        return
    ai_totals = {}
    for item in data.get("items") or []:
        if item.get("category") == "콘크리트" and isinstance(item.get("quantity"), (int, float)):
            ai_totals[item.get("sub_category")] = ai_totals.get(item.get("sub_category"), 0) + item["quantity"]
    sheet.append([])
    sheet.append(["구분", "공종", "CAD 기반 합계(m³)", "AI 계산 합계(m³)", "차이(%)", "메모"])
    for category, total in (estimate.get("totals_m3") or {}).items():
        ai = ai_totals.get(_ESTIMATE_AI_SUBCATEGORY.get(category))
        diff = round(100 * (ai - total) / total) if ai is not None and total else ""
        sheet.append([type_name, _ESTIMATE_CATEGORY_LABELS.get(category, category), total,
                      round(ai, 2) if ai is not None else "", diff,
                      "개구부·보와 슬래브·기둥과 벽 겹침 공제 전, 부호가 표기된 부재만 포함"])
    left_out = estimate.get("left_out") or {}
    if left_out:
        sheet.append([type_name, "제외", "", "", "", ", ".join(f"{_ESTIMATE_LEFT_OUT_LABELS.get(k, k)} {v}건"
                                                              for k, v in sorted(left_out.items()))])


def _append_geometry_rows(sheet, type_name, links):
    """Measured beam/wall lengths per plan and mark, and each plan's unlabelled remainder."""
    plans = links.get("plans") or []

    def width_text(widths):
        parts = sorted(((int(w), v) for w, v in (widths or {}).items()), key=lambda p: -p[1])
        return ", ".join(f"{w}mm {v / 1000:.1f}m" for w, v in parts)

    def place(plan_index):
        plan = plans[plan_index] if isinstance(plan_index, int) and 0 <= plan_index < len(plans) else {}
        levels = plan.get("levels") or []
        floors = len(levels) if levels else ""
        level_text = "~".join([levels[0], levels[-1]]) if len(levels) > 1 else (levels[0] if levels else "")
        return plan, level_text, floors

    for row in links.get("marks") or []:
        if row.get("category") not in _GEOMETRY_FAMILY_LABELS:
            continue
        for kind, refs in (("", row.get("occurrences") or []), ("다른 영역 참고 표기(합계 제외)", row.get("reference_copies") or [])):
            for ref in refs:
                measured = ref.get("measured")
                if not measured:
                    continue
                plan, level_text, floors = place(ref.get("plan"))
                length = round(measured.get("length_mm", 0) / 1000.0, 1)
                sheet.append([_xlsx_injection_guard(v) for v in [
                    type_name, plan.get("drawing_number") or "", plan.get("drawing_title") or "", plan.get("section") or "",
                    level_text]] + [floors, _GEOMETRY_FAMILY_LABELS[row["category"]], _xlsx_injection_guard(row.get("mark") or ""),
                    measured.get("runs") or 0, length, round(length * floors, 1) if floors and not kind else "",
                    _xlsx_injection_guard(width_text(measured.get("widths"))), _xlsx_injection_guard(kind)])
    for index, plan in enumerate(plans):
        for family, data in (plan.get("geometry") or {}).items():
            unlabelled = data.get("unlabelled") or {}
            if not data.get("measured_mm"):
                continue
            _plan, level_text, floors = place(index)
            share = round(100 * data.get("labelled_mm", 0) / data["measured_mm"])
            sheet.append([_xlsx_injection_guard(v) for v in [
                type_name, plan.get("drawing_number") or "", plan.get("drawing_title") or "", plan.get("section") or "",
                level_text]] + [floors, _GEOMETRY_FAMILY_LABELS.get(family, family), "(부호 없음)",
                unlabelled.get("runs") or 0, round(unlabelled.get("length_mm", 0) / 1000.0, 1), "",
                _xlsx_injection_guard(width_text(unlabelled.get("widths"))),
                _xlsx_injection_guard(f"잰 길이 {data['measured_mm'] / 1000:.1f}m 중 {share}%가 부호에 배정됨")])


def _append_schedule_rows(schedule_sheet, notes_sheet, type_name, links):
    """Schedule definitions (one row per schedule row) and plan notes/specs for Excel."""
    plans = links.get("plans") or []
    for row in links.get("marks") or []:
        label = _CATEGORY_KEY_TO_LABEL.get(row.get("category"), row.get("category") or "")
        flags = ", ".join(_MEMBER_LINK_FLAG_LABELS.get(f, f) for f in row.get("flags") or [])
        for spec in row.get("specs") or []:
            for table_row in quantity_member_links.spec_rows(spec, links):
                values = dict(table_row.get("values") or {})
                shown = []
                for _name, keys in _SCHEDULE_COLUMNS:
                    if keys == ("length_x", "length_y"):
                        parts = [values.pop(k) for k in keys if values.get(k)]
                        shown.append(" X ".join(parts))
                    else:
                        parts = [values.pop(k) for k in keys if values.get(k)]
                        shown.append(" / ".join(parts))
                plan = plans[spec["plan"]] if isinstance(spec.get("plan"), int) and 0 <= spec["plan"] < len(plans) else {}
                names = plan.get("table_labels") or {}
                other = ", ".join(f"{names.get(k, k)} {v}" for k, v in values.items() if v)
                ditto = [d.split(":")[0] for d in table_row.get("ditto") or []]
                note = flags
                if ditto:
                    note = (note + ", " if note else "") + "↑ 표시를 이어 읽은 칸: " + ", ".join(names.get(d, d) for d in ditto)
                schedule_sheet.append([_xlsx_injection_guard(v) for v in [
                    label, row.get("mark") or "", spec.get("drawing_number") or "", spec.get("schedule_mark") or "",
                    ", ".join(spec.get("levels") or []), table_row.get("position") or "", table_row.get("levels_text") or "",
                    *shown, other, note]])
    for plan in plans:
        status = _PLAN_STATUS_LABELS.get(plan.get("status"), "")
        for note in plan.get("notes") or []:
            notes_sheet.append([_xlsx_injection_guard(v) for v in [
                type_name, plan.get("drawing_number") or "", plan.get("drawing_title") or "", status,
                _NOTE_KIND_LABELS.get(note.get("kind"), note.get("kind") or ""), note.get("text") or ""]]
                + ["", plan.get("reference_copy_labels") or ""])
        for spec in plan.get("specs") or []:
            notes_sheet.append([_xlsx_injection_guard(v) for v in [
                type_name, plan.get("drawing_number") or "", plan.get("drawing_title") or "", status,
                _SPEC_KIND_LABELS.get(spec.get("kind"), spec.get("kind") or ""),
                ((spec.get("label") + " ") if spec.get("label") else "") + (spec.get("text") or "")]]
                + [spec.get("count") or "", ""])


def _sanitize_for_excel(obj):
    """results(=AI 추출 결과가 섞여 있는 JSON)를 엑셀로 옮기기 전에 재귀적으로 훑어서
    모든 문자열값에 _xlsx_injection_guard를 적용한다. write_sheet를 비롯한 모든 시트
    작성 코드가 어디서 값을 꺼내 쓰든 이 한 번의 전처리로 전부 보호되게 하기 위함이다
    (각 ws.cell(value=...) 호출부마다 개별적으로 방어하는 것보다 훨씬 빠뜨리기 어렵다)."""
    if isinstance(obj, dict):
        return {k: _sanitize_for_excel(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_for_excel(v) for v in obj]
    return _xlsx_injection_guard(obj)


_PLAN_EVIDENCE_LABELS = {
    "count_matches": "일치", "count_differs": "AI·CAD 개수 다름", "cad_counts_vary_by_floor": "층별 CAD 개수 다름",
    "no_matching_cad_plan": "같은 동·층 CAD 표기 없음", "mark_not_on_cad_plans": "CAD 평면 표기 없음",
    "zone_unknown": "층 해석 불가", "no_cad_plan_marks": "CAD 근거 없음",
    "reference_copy_only": "같은 동·층은 다른 영역 참고 표기뿐", "foundation_plan_specs": "기초 평면 문구만 있음",
}
_MEMBER_LINK_FLAG_LABELS = {
    "defined_not_on_plans": "일람표에만 있음(평면 표기 없음)", "on_plans_not_defined": "평면에만 있음(일람표 정의 없음)",
    "floor_count_unknown": "층수 미확인 도면 포함(합계 보류)", "schedule_category_differs": "일람표 제목의 부재 종류가 평면 표기와 다름",
    "table_category_differs": "일람표 표 항목의 부재 종류가 평면 표기와 다름",
    "reference_copies_not_counted": "다른 영역 참고 표기는 합계 제외",
    "unlabelled_default_on_plans": "평면 주기상 미표기 부재도 이 부호(표기 개수보다 많을 수 있음)",
    "placed_in_two_areas": "동·주차장 평면 양쪽에 표기(일람표 영역 불명, 중복 여부 확인)",
}
_SCHEDULE_EVIDENCE_LABELS = {
    "schedule_matches": "일치", "schedule_differs": "AI·일람표 값 다름", "schedule_not_compared": "비교할 값 없음",
    "no_schedule_row_for_level": "이 층 범위 행 없음", "not_in_schedule": "일람표 정의 없음", "no_schedule_tables": "일람표 값 없음",
}
_PLAN_STATUS_LABELS = {
    "labelled": "부재 표기 있음", "reference_copies_only": "다른 영역 참고 표기만 있음",
    "specs_only": "부재 표기 없음(기초 문구만)", "no_member_labels": "부재 표기 없음",
}
_NOTE_KIND_LABELS = {"reference": "다른 도면 참고 안내", "unlabelled_default": "미표기 부재 부호"}
_GEOMETRY_EVIDENCE_LABELS = {
    "length_matches": "일치", "length_differs": "AI·CAD 길이 다름", "cad_length_only": "CAD 길이만 있음",
    "cad_lengths_vary_by_floor": "층별 CAD 길이 다름", "no_cad_length": "CAD 실측 없음",
}
_GEOMETRY_FAMILY_LABELS = {"beams": "보", "walls": "벽체"}
_LEVEL_SOURCE_LABELS = {"elevation": "입면·단면 EL 차이", "section_detail": "단면 상세 레벨선 간격"}
_LEVEL_NAMES = {"R": "지붕층", "PH": "옥탑층", "PHR": "옥탑지붕", "GL": "지반(GL)"}
_LEVEL_CONFLICT_TEXT = {
    "elevation_differs_between_drawings": "도면마다 EL이 다릅니다({values}) — 다수 값을 썼습니다",
    "several_elevations_in_one_drawing": "한 도면 안에 EL이 여러 개라 층고 계산에서 뺐습니다",
    "storey_height_out_of_range": "층 순서와 EL이 맞지 않아 층고를 계산하지 않았습니다({values})",
    "section_detail_differs_from_elevation": "단면 상세 간격과 입면 EL 층고가 다릅니다({values})",
}
_ESTIMATE_CATEGORY_LABELS = {"foundations": "기초", "columns": "기둥", "beams": "보", "walls": "벽체"}
_ESTIMATE_AI_SUBCATEGORY = {"foundations": "기초", "columns": "기둥", "beams": "보", "walls": "전단벽"}
_ESTIMATE_LEFT_OUT_LABELS = {
    "floor_count_unknown": "층 범위를 모르는 평면", "no_schedule_size": "일람표 크기 없음", "no_cad_length": "CAD 실측 길이 없음",
    "no_schedule_section": "일람표 단면 없음", "no_storey_height": "층고 없음", "no_thickness": "두께 없음",
}
_SPEC_KIND_LABELS = {"rebar": "배근 문구", "size": "크기 문구", "thickness": "두께 문구"}
# Schedule columns shown in Excel, in reading order; other cells go to "기타".
_SCHEDULE_COLUMNS = [
    ("단면", ("size",)), ("주근", ("main_bar",)), ("상부근", ("top_bar",)), ("하부근", ("bottom_bar",)),
    ("띠철근", ("hoop", "hoop_mid", "hoop_end")), ("늑근", ("stirrup",)), ("두께", ("thickness", "depth")),
    ("수직근", ("vertical_bar",)), ("수평근", ("horizontal_bar",)), ("기초 크기", ("length_x", "length_y")),
    ("기초 배근", ("rebar_1", "rebar_2")),
]
_IDENTITY_STATUS_LABELS = {
    "identified": "확인됨", "inferred_order": "순서로 추정", "number_only": "번호만 확인",
    "title_only": "도면명만 확인", "conflict": "번호 충돌", "unidentified": "식별 불가",
    "multi_sheet": "도면 여러 장", "unreadable": "읽을 수 없음", "incomplete_text": "글자 일부 누락",
}
_IDENTITY_METHOD_LABELS = {
    "explicit_text_fields": "도면번호·도면명 글자", "pdf_title_block_text": "PDF 표제란 번호",
    "page_order_between_title_block_numbers": "표제란 번호 사이 페이지 순서(CAD 도면목록 기준)",
    "cad_title_block": "CAD 표제란", "template_labels": "CAD 표제란(칸 라벨)",
    "learned_number_cell": "CAD 표제란(번호 위치 학습)",
}
_IDENTITY_WARNING_LABELS = {
    "cad_duplicate_number": "CAD에 같은 번호가 여러 장",
    "cad_multiple_versions": "같은 도면의 CAD 버전이 여러 개",
    "cad_number_differs_from_index": "CAD 표제란 번호가 도면목록과 다름",
    "cad_title_differs_from_index": "CAD 도면명이 도면목록과 다름",
    "index_entry_without_cad_sheet": "도면목록에 있으나 CAD 도곽 없음",
}


QUANTITY_PROFILE_SHEET = "기본정보"
QUANTITY_PROFILE_CHECKS_MAX = 20


def _write_project_profile_sheet(ws, profile, checks, navy_fill, header_font, body_font, left, thin):
    """기본정보: 시작 단계에서 답한 프로젝트 정보와, 그 값이 도면 판독과 달랐던 항목."""
    from openpyxl.styles import Font
    ws.cell(row=1, column=1, value="프로젝트 기본정보 (시작 단계 입력값 — 도면 판독값이 아닙니다)").font = Font(
        name="맑은 고딕", bold=True, size=13)
    for col, text in enumerate(["항목", "입력값"], 1):
        cell = ws.cell(row=3, column=col, value=text)
        cell.font, cell.fill, cell.border = header_font, navy_fill, thin
    rows = _project_profile_rows(profile) or [("입력값", "없음")]
    row = 4
    for label, value in rows:
        for col, text in enumerate([label, _xlsx_injection_guard(value)], 1):
            cell = ws.cell(row=row, column=col, value=text)
            cell.font, cell.border, cell.alignment = body_font, thin, left
        row += 1
    if checks:
        row += 1
        ws.cell(row=row, column=1, value="도면 판독과 다른 항목 (도면을 다시 보거나 입력값을 고쳐 주세요)").font = Font(
            name="맑은 고딕", bold=True, size=11, color="9A3412")
        row += 1
        for text in checks:
            cell = ws.cell(row=row, column=1, value=_xlsx_injection_guard(text))
            cell.font, cell.alignment = body_font, left
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
            row += 1
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 60


def _project_profile_checks(raw):
    """The on-screen comparison lines the browser sends with the Excel request: text, capped."""
    if not isinstance(raw, list):
        return []
    lines = [re.sub(r"\s+", " ", str(item)).strip()[:200] for item in raw if isinstance(item, str)]
    return [line for line in lines if line][:QUANTITY_PROFILE_CHECKS_MAX]


def _write_review_notes_sheet(ws, navy_fill, header_font, body_font, left, thin):
    """검토 사항: 여러 현장을 보며 알게 된 것 — 도면에 없는 항목, 가정한 값, 추가 예정."""
    from .quantity_brain import review_notes
    headers = ["항목", "상태", "현장에서 본 것", "처리"]
    for col, text in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=text)
        cell.font, cell.fill, cell.border = header_font, navy_fill, thin
    for row, note in enumerate(review_notes(), 2):
        for col, value in enumerate([note["topic"], note["status_label"], note["seen"], note["handling"]], 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font, cell.border, cell.alignment = body_font, thin, left
    for letter, width in zip("ABCD", (24, 14, 70, 60)):
        ws.column_dimensions[letter].width = width


def _write_summary_sheet(ws, takeoff, rebar, navy_fill, header_font, body_font, center, left, thin, arch=None):
    """요약: 동별 콘크리트·거푸집·철근 합계와 전체 합계, 건축 벽·창호 합계, 임의로 정한 값의 수 (근사 행은 합계에서 뺐다)."""
    from openpyxl.styles import Font
    ws.cell(row=1, column=1, value="수량산출 요약 (CAD 평면·일람표 기준 추정)").font = Font(name="맑은 고딕", bold=True, size=13)
    headers = ["동", "콘크리트(㎥)", "거푸집(㎡)", "철근 순중량(t)", "근사라 합계에서 뺀 콘크리트(㎥)"]
    for col, text in enumerate(headers, 1):
        cell = ws.cell(row=3, column=col, value=text)
        cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
    rebar_by = {b.get("name"): (b.get("totals") or {}).get("total") or 0 for b in (rebar or {}).get("buildings") or []}
    sums = [0.0, 0.0, 0.0, 0.0]
    row = 4
    for building in takeoff.get("buildings") or []:
        totals, approx = building.get("totals") or {}, building.get("approximate_totals") or {}
        values = [(totals.get("concrete") or {}).get("total") or 0, (totals.get("formwork") or {}).get("total") or 0,
                  (rebar_by.get(building.get("name")) or 0) / 1000.0, (approx.get("concrete") or {}).get("total") or 0]
        for col, value in enumerate([building.get("name")] + [round(v, 2) for v in values], 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font, cell.border, cell.alignment = body_font, thin, left if col == 1 else center
        sums = [a + b for a, b in zip(sums, values)]
        row += 1
    for col, value in enumerate(["합계"] + [round(v, 2) for v in sums], 1):
        cell = ws.cell(row=row, column=col, value=value)
        cell.font, cell.border, cell.alignment = Font(name="맑은 고딕", bold=True), thin, left if col == 1 else center
    if rebar:
        ws.cell(row=row + 2, column=1, value=f"철근 할증 {((rebar.get('loss_factor') or 1) - 1) * 100:.0f}% 포함 "
                                              f"{(rebar.get('with_loss_kg') or 0) / 1000:,.2f} t").font = body_font
    earth = (takeoff.get("earthwork") or {}).get("totals") or {}
    outside = (takeoff.get("exterior") or {}).get("totals") or {}
    if earth.get("excavation") or outside.get("wall"):
        row += 3
        ws.cell(row=row, column=1, value=f"토공 ({(takeoff.get('earthwork') or {}).get('method') or ''}) · 외부").font = Font(name="맑은 고딕", bold=True)
        row += 1
        for col, text in enumerate(["굴착(㎥)", "되메우기(㎥)", "잔토처리(㎥)", "외벽 마감(㎡)", "지하 외벽 방수(㎡)", "지붕 방수(㎡)"], 1):
            cell = ws.cell(row=row, column=col, value=text)
            cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
        row += 1
        for col, value in enumerate([earth.get("excavation"), earth.get("backfill"), earth.get("surplus"), outside.get("wall"),
                                     outside.get("basement_waterproof"), outside.get("roof_waterproof")], 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font, cell.border, cell.alignment = body_font, thin, center
        row -= 2
    arch_buildings = (arch or {}).get("buildings") or []
    if arch_buildings:
        labels = arch.get("wall_labels") or {"masonry": "조적", "alc": "ALC", "dry": "건식벽"}
        row += 5
        ws.cell(row=row, column=1, value="건축 (CAD 건축 평면 기준 추정)").font = Font(name="맑은 고딕", bold=True)
        row += 1
        for col, text in enumerate(["동"] + [f"{labels[k]}(㎡)" for k in ("masonry", "alc", "dry")] + ["문(개)", "창(개)", "창호 면적(㎡)"], 1):
            cell = ws.cell(row=row, column=col, value=text)
            cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
        for building in arch_buildings:
            row += 1
            totals = building.get("totals") or {}
            values = [building.get("name")] + [totals.get(k) or 0 for k in ("masonry", "alc", "dry", "doors", "windows")] + \
                     [round((totals.get("door_area") or 0) + (totals.get("window_area") or 0), 2)]
            for col, value in enumerate(values, 1):
                cell = ws.cell(row=row, column=col, value=value)
                cell.font, cell.border, cell.alignment = body_font, thin, left if col == 1 else center
        finish_rows = _finish_material_rows(arch_buildings)
        if finish_rows:
            row += 2
            ws.cell(row=row, column=1, value="마감 (실 이름으로 정한 마감재 · 동 합계)").font = Font(name="맑은 고딕", bold=True)
            row += 1
            for col, text in enumerate(["구분", "마감재", "수량", "단위"], 1):
                cell = ws.cell(row=row, column=col, value=text)
                cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
            for values in finish_rows:
                row += 1
                for col, value in enumerate(values, 1):
                    cell = ws.cell(row=row, column=col, value=value)
                    cell.font, cell.border, cell.alignment = body_font, thin, left if col < 3 else center
        row -= 1  # the note below goes two rows under the last building
    assumed = (takeoff.get("assumed") or []) + ((rebar or {}).get("assumed") or []) + ((arch or {}).get("assumed") or [])
    waiting = sum(1 for item in assumed if item.get("left_out"))
    ws.cell(row=row + 3, column=1, value=f"도면에 없어 임의로 정한 값 {len(assumed)}개"
                                         + (f" (확인하면 합계에 들어가는 것 {waiting}개)" if waiting else "")
                                         + " — '임의로 정한 것' 시트를 확인해 주세요.").font = body_font
    for letter, width in zip("ABCDEF", (16, 16, 16, 18, 30, 10)):
        ws.column_dimensions[letter].width = width


def _write_assumed_sheet(ws, takeoff, rebar, navy_fill, header_font, body_font, left, thin, arch=None):
    """임의로 정한 것: 도면에 없어 이 작업이 가정한 값 — 어디에 썼고, 얼마가 걸렸고, 어떻게 바꾸는지."""
    headers = ["구분", "항목", "정한 값", "쓴 곳", "걸린 양", "근사·확인 전이라 합계에서 빠진 몫", "바꾸는 법"]
    for col, text in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=text)
        cell.font, cell.fill, cell.border = header_font, navy_fill, thin
    row = 2
    for group, result in (("콘크리트", takeoff), ("철근", rebar), ("건축", arch)):
        for item in (result or {}).get("assumed") or []:
            unit = item.get("unit") or ""
            amount = lambda value: (f"{value / 1000:,.2f} t" if unit == "kg" else f"{value:,.1f} {unit}") if value else ""
            values = [group, item.get("label"), item.get("value"), " · ".join(item.get("where") or []),
                      amount(item.get("amount") or 0), amount(item.get("left_out") or 0), item.get("change")]
            for col, value in enumerate(values, 1):
                cell = ws.cell(row=row, column=col, value=value)
                cell.font, cell.border, cell.alignment = body_font, thin, left
            row += 1
    if row == 2:
        ws.cell(row=2, column=1, value="이 작업은 도면에 없는 값을 임의로 정하지 않았어요.").font = body_font
    for letter, width in zip("ABCDEFG", (10, 24, 30, 40, 14, 22, 50)):
        ws.column_dimensions[letter].width = width
    ws.freeze_panes = "A2"


def _write_feedback_sheet(ws, items, navy_fill, header_font, body_font, left, thin):
    """담당자 확인: 도면에서 못 한 것 (quantity_feedback) — 빠짐, 기본값, 확인 순서로, 무엇이 얼마나 걸렸고 무엇을 하면 되는지."""
    headers = ["구분", "못 한 것", "수량에 미친 영향", "왜", "할 일", "예", "확인"]
    for col, text in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=text)
        cell.font, cell.fill, cell.border = header_font, navy_fill, thin
    row = 2
    for entry in (items if isinstance(items, list) else [])[:200]:
        if not isinstance(entry, dict):
            continue
        examples = entry.get("examples") if isinstance(entry.get("examples"), list) else []
        values = [entry.get("level_label"), entry.get("title"), entry.get("impact"), entry.get("why"), entry.get("action"),
                  ", ".join(str(e)[:80] for e in examples[:20]), "확인함" if entry.get("checked") else ""]
        for col, value in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=str(value)[:1000] if value is not None else "")
            cell.font, cell.border, cell.alignment = body_font, thin, left
        row += 1
    if row == 2:
        ws.cell(row=2, column=1, value="도면에서 못 읽은 것이 없어요.").font = body_font
    for letter, width in zip("ABCDEFG", (10, 44, 44, 44, 44, 40, 10)):
        ws.column_dimensions[letter].width = width
    ws.freeze_panes = "A2"


def _write_questions_sheet(ws, questions, navy_fill, header_font, body_font, left, thin):
    """도면 검토 요청: 도면에서 못 읽어 사람에게 묻는 것 (quantity_review_questions) — 검토 페이지의 평면에 표시돼요."""
    kinds = {"layer": "벽처럼 그려진 레이어", "room": "실", "opening": "창호 크기", "value": "일람표 값"}
    headers = ["구분", "물어보는 것", "자세히", "쓴 곳", "걸린 양", "답"]
    for col, text in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=text)
        cell.font, cell.fill, cell.border = header_font, navy_fill, thin
    row = 2
    for question in questions if isinstance(questions, list) else []:
        if not isinstance(question, dict):
            continue
        answer = question.get("answer")
        if isinstance(answer, dict):
            answer = f"{answer.get('w')} × {answer.get('h')} m"
        else:
            answer = dict(question.get("choices") or []).get(answer, answer)
        values = [kinds.get(question.get("kind"), question.get("kind")), question.get("title"), question.get("detail"),
                  question.get("where"), f"{question.get('amount') or 0:,.1f} {question.get('unit') or ''}", answer or "아직 답 없음"]
        for col, value in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=str(value) if value is not None else "")
            cell.font, cell.border, cell.alignment = body_font, thin, left
        row += 1
    ws.cell(row=row + 1, column=1, value="검토 페이지(--review)의 '도면 검토 요청'에서 평면에 표시된 곳을 보고 답하면, "
                                         "피드백 파일(--feedback)로 다시 계산해 반영해요.").font = body_font
    for letter, width in zip("ABCDEF", (18, 44, 56, 30, 14, 24)):
        ws.column_dimensions[letter].width = width
    ws.freeze_panes = "A2"


def _write_site_sheet(ws, takeoff, navy_fill, header_font, body_font, center, left, thin):
    """토공·외부: 굴착 구간마다 굴착·되메우기·잔토처리·버림콘크리트·흙막이, 동마다 외벽 마감·지하 외벽 방수·지붕 방수·단열."""
    from openpyxl.styles import Font
    earth, outside = takeoff.get("earthwork") or {}, takeoff.get("exterior") or {}
    ws.cell(row=1, column=1, value="토공·외부 — CAD 기초 외곽·층 레벨로 낸 추정 (지반은 단면도의 GL, 없으면 1층 바닥)").font = Font(name="맑은 고딕", bold=True, size=13)
    ws.cell(row=2, column=1, value=f"굴착 방식: {earth.get('method') or '-'} · 작업 여유폭 {earth.get('margin') or '-'}m"
                                   + (f" · 경사 1:{earth['slope']}" if earth.get("slope") else "") + " · 잔토 운반은 토량환산계수 L 1.25").font = body_font
    headers = ["구간", "기초 면적(㎡)", "기초 둘레(m)", "굴착 깊이(m)", "굴착(㎥)", "되메우기(㎥)", "잔토처리(㎥)", "잔토 운반(㎥, L)", "버림콘크리트(㎥)",
               "흙막이 길이(m)", "흙막이 면적(㎡)", "지반 기준"]
    row = 4
    for col, text in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col, value=text)
        cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
    for group in earth.get("groups") or []:
        row += 1
        values = [" + ".join(group.get("parts") or []), group.get("area"), group.get("perimeter"), group.get("depth"), group.get("excavation"),
                  group.get("backfill"), group.get("surplus"), group.get("surplus_loose"), group.get("lean"), group.get("shoring_length"),
                  group.get("shoring_area"), {"drawing": "GL (단면도)", "towers": "위 동들의 GL (단면도)", "deck_roof": "주차장 지붕 (가정)"}.get(group.get("ground_from"), "1층 바닥 (가정)")]
        for col, value in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font, cell.border, cell.alignment = body_font, thin, left if col == 1 else center
    totals = earth.get("totals") or {}
    row += 1
    for col, value in enumerate(["합계", None, None, None, totals.get("excavation"), totals.get("backfill"), totals.get("surplus"),
                                 totals.get("surplus_loose"), totals.get("lean"), totals.get("shoring_length"), totals.get("shoring_area")], 1):
        cell = ws.cell(row=row, column=col, value=value)
        cell.font, cell.border, cell.alignment = Font(name="맑은 고딕", bold=True), thin, left if col == 1 else center
    row += 3
    ws.cell(row=row - 1, column=1, value=f"외부 — 외벽 마감재: {outside.get('finish') or '-'}").font = Font(name="맑은 고딕", bold=True)
    for col, text in enumerate(["동", "외벽 마감(㎡)", "외벽 창·문(㎡)", "지하 외벽 방수(㎡)", "지붕 슬래브(㎡)", "지붕 방수(㎡)", "지붕 단열(㎡)", "지붕 슬래브 위치"], 1):
        cell = ws.cell(row=row, column=col, value=text)
        cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
    for building in outside.get("buildings") or []:
        row += 1
        roof = building.get("roof") or {}
        values = [building.get("name"), building.get("wall"), building.get("openings"), building.get("basement_waterproof"),
                  roof.get("area"), roof.get("waterproof"), roof.get("insulation"), (roof.get("storey") or "") + " 위"]
        for col, value in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font, cell.border, cell.alignment = body_font, thin, left if col in (1, 8) else center
    for letter, width in zip("ABCDEFGHIJKL", (22, 12, 12, 12, 12, 13, 13, 15, 15, 13, 14, 18)):
        ws.column_dimensions[letter].width = width


FINISH_SURFACES = (("floor", "바닥"), ("wall", "벽"), ("ceiling", "천장"))


def _finish_material_rows(buildings):
    """[(surface, material, quantity, unit)] of the finishes of all buildings added."""
    total = {"floor": {}, "wall": {}, "ceiling": {}, "waterproof": 0.0, "plaster": 0.0, "base": 0.0}
    for building in buildings:
        finishes = (building.get("totals") or {}).get("finishes") or {}
        for surface, _label in FINISH_SURFACES:
            for material, value in (finishes.get(surface) or {}).items():
                total[surface][material] = total[surface].get(material, 0.0) + (value or 0)
        for key in ("waterproof", "plaster", "base"):
            total[key] += finishes.get(key) or 0
    rows = [(label, material, round(value, 1), "㎡") for surface, label in FINISH_SURFACES for material, value in sorted(total[surface].items())]
    for key, label, material, unit in (("waterproof", "방수", "욕실·발코니 방수", "㎡"), ("plaster", "미장", "조적·ALC 벽 면", "㎡"),
                                       ("base", "걸레받이", "거실·침실·공용부", "m")):
        if total[key]:
            rows.append((label, material, round(total[key], 1), unit))
    return rows


def _write_finish_sheets(wb, arch, navy_fill, header_font, body_font, center, left, thin):
    """마감 집계(층별): 동·층마다 마감재별 바닥·벽·천장 면적, 걸레받이·방수·미장. 실별 면적: 실마다 면적·둘레·마감."""
    from openpyxl.styles import Font
    buildings = arch.get("buildings") or []
    materials = []
    for building in buildings:
        for row in building.get("rows") or []:
            for surface, _label in FINISH_SURFACES:
                for material in ((row.get("finishes") or {}).get(surface) or {}):
                    if (surface, material) not in materials:
                        materials.append((surface, material))
    labels = dict(FINISH_SURFACES)
    ws = wb.create_sheet("마감 집계(층별)")
    ws.cell(row=1, column=1, value="마감 집계 — 건축 평면의 실(방)과 실 이름으로 정한 마감재 (벽은 반자 높이까지, 창·문 뺌)").font = \
        Font(name="맑은 고딕", bold=True, size=13)
    headers = ["층", "반자 높이(m)"] + [f"{labels[s]}: {m}(㎡)" for s, m in materials] + ["걸레받이(m)", "방수(㎡)", "미장(㎡)", "실(개)", "이름 없는 실(㎡)"]
    row = 3
    for building in buildings:
        ws.cell(row=row, column=1, value=f"[{building.get('name')}]").font = Font(name="맑은 고딕", bold=True)
        row += 1
        for col, text in enumerate(headers, 1):
            cell = ws.cell(row=row, column=col, value=text)
            cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
        for item in building.get("rows") or []:
            finish = item.get("finishes") or {}
            if not finish.get("rooms"):
                continue
            row += 1
            values = [item.get("label"), finish.get("height")] + [(finish.get(s) or {}).get(m, 0) for s, m in materials] + \
                     [finish.get("base") or 0, finish.get("waterproof") or 0, finish.get("plaster") or 0,
                      len([r for r in finish.get("rooms") or [] if r.get("class")]), (finish.get("unnamed") or {}).get("area") or 0]
            for col, value in enumerate(values, 1):
                cell = ws.cell(row=row, column=col, value=value)
                cell.font, cell.border, cell.alignment = body_font, thin, left if col == 1 else center
        total = (building.get("totals") or {}).get("finishes") or {}
        row += 1
        values = ["합계", None] + [(total.get(s) or {}).get(m, 0) for s, m in materials] + \
                 [total.get("base") or 0, total.get("waterproof") or 0, total.get("plaster") or 0, total.get("rooms") or 0,
                  (total.get("unnamed") or {}).get("area") or 0]
        for col, value in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font, cell.border, cell.alignment = Font(name="맑은 고딕", bold=True), thin, left if col == 1 else center
        row += 2
    ws.column_dimensions["A"].width = 12
    ws = wb.create_sheet("실별 면적")
    headers = ["동", "층", "실 이름", "구분", "바닥 면적(㎡)", "둘레(m)", "바닥 마감", "벽 마감", "벽 면적(㎡)", "창·문 뺀 면적(㎡)",
               "천장 마감", "걸레받이(m)", "방수(㎡)", "미장(㎡)", "반자 높이(m)", "마감 출처"]
    for col, text in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=text)
        cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
    from .quantity_arch_finishes import CLASS_LABELS
    row = 1
    for building in buildings:
        for item in building.get("rows") or []:
            for room in (item.get("finishes") or {}).get("rooms") or []:
                row += 1
                values = [building.get("name"), item.get("label"), "·".join(room.get("names") or []) or "(이름 없음)",
                          CLASS_LABELS.get(room.get("class"), "이름 없는 실"), room.get("area"), room.get("perimeter"),
                          room.get("floor"), room.get("wall_finish"), room.get("wall"), room.get("openings"), room.get("ceiling"),
                          room.get("base"), room.get("waterproof"), room.get("plaster"), room.get("height"),
                          ("마감표: " + (room.get("schedule_row") or "")) if room.get("source") == "schedule" else
                          ("실 이름 기준" if room.get("class") else "")]
                for col, value in enumerate(values, 1):
                    cell = ws.cell(row=row, column=col, value=value)
                    cell.font, cell.border, cell.alignment = body_font, thin, left
    for letter, width in zip("ABCDEFGHIJKLMNOP", (10, 10, 16, 14, 11, 9, 10, 10, 11, 14, 11, 10, 9, 9, 11, 18)):
        ws.column_dimensions[letter].width = width
    ws.freeze_panes = "A2"


def _write_floor_arch_sheets(wb, arch, navy_fill, header_font, body_font, center, left, thin):
    """건축 집계(층별): 동마다 층 행(조적·ALC·건식벽 면적, 문·창 개수)과 합계. 창호 집계: 동별 창·문 종류(블록)별 개수."""
    from openpyxl.styles import Font
    labels = arch.get("wall_labels") or {"masonry": "조적", "alc": "ALC", "dry": "건식벽"}
    ws = wb.create_sheet("건축 집계(층별)")
    ws.cell(row=1, column=1, value="건축 층별 집계 — CAD 건축 평면 기준 추정 (벽 면적 = 길이 × (층고 − 슬래브) + 문·창 위아래 벽)").font = Font(name="맑은 고딕", bold=True, size=13)
    headers = ["층", "층고(m)", "벽 높이(m)"] + [f"{labels[k]}(㎡)" for k in ("masonry", "alc", "dry")] + \
              [f"{labels[k]} 두께(mm)" for k in ("masonry", "alc", "dry")] + ["문(개)", "창(개)", "문 면적(㎡)", "창 면적(㎡)", "도면"]
    row = 3
    for building in arch.get("buildings") or []:
        ws.cell(row=row, column=1, value=f"[{building.get('name')}]").font = Font(name="맑은 고딕", bold=True)
        row += 1
        for col, text in enumerate(headers, 1):
            cell = ws.cell(row=row, column=col, value=text)
            cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
        row += 1
        for item in building.get("rows") or []:
            walls = item.get("walls") or {}
            values = [item.get("label"), item.get("height"), item.get("clear")] + \
                     [(walls.get(k) or {}).get("area") or 0 for k in ("masonry", "alc", "dry")] + \
                     [round(((walls.get(k) or {}).get("thickness") or 0) * 1000) or None for k in ("masonry", "alc", "dry")] + \
                     [item.get("doors") or 0, item.get("windows") or 0, item.get("door_area") or 0, item.get("window_area") or 0, item.get("sheet")]
            for col, value in enumerate(values, 1):
                cell = ws.cell(row=row, column=col, value=value)
                cell.font, cell.border, cell.alignment = body_font, thin, left if col in (1, len(values)) else center
            row += 1
        totals = building.get("totals") or {}
        values = ["합계", None, None] + [totals.get(k) or 0 for k in ("masonry", "alc", "dry")] + [None, None, None] + \
                 [totals.get("doors") or 0, totals.get("windows") or 0, totals.get("door_area") or 0, totals.get("window_area") or 0, None]
        for col, value in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font, cell.border, cell.alignment = Font(name="맑은 고딕", bold=True), thin, left if col == 1 else center
        row += 2
    for letter, width in zip("ABCDEFGHIJKLMN", (12, 9, 10, 11, 11, 11, 13, 13, 13, 8, 8, 11, 11, 12)):
        ws.column_dimensions[letter].width = width
    wo = wb.create_sheet("창호 집계")
    source = {"schedule": "창호일람표", "plan": "평면 표기", "person": "입력값", "block": "블록 크기", "assumed": "가정값"}
    headers = ["동", "구분", "종류", "개수", "폭(m)", "높이(m)", "면적(㎡)", "폭 출처", "높이 출처", "블록", "있는 층"]
    for col, text in enumerate(headers, 1):
        cell = wo.cell(row=1, column=col, value=text)
        cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
    row = 2
    for building in arch.get("buildings") or []:
        for item in building.get("openings") or []:
            values = [building.get("name"), "문" if item.get("kind") == "door" else "창", item.get("name"), item.get("count"),
                      item.get("width"), item.get("height"), item.get("area"), source.get(item.get("width_from"), ""),
                      source.get(item.get("height_from"), ""), ", ".join(item.get("blocks") or []), ", ".join(item.get("floors") or [])]
            for col, value in enumerate(values, 1):
                cell = wo.cell(row=row, column=col, value=value)
                cell.font, cell.border, cell.alignment = body_font, thin, left
            row += 1
    check = arch.get("schedule") or {}
    row += 1
    wo.cell(row=row, column=1, value="창호일람표 대조 (평면 개수는 전체 동 합계)" if check.get("read") else
            "창호일람표를 찾지 못했어요: 폭은 블록 크기, 높이는 가정값이에요.").font = Font(name="맑은 고딕", bold=True)
    if check.get("read"):
        row += 1
        for col, text in enumerate(["종류", "폭(m)", "높이(m)", "평면 개수", "일람표 수량", "비고"], 1):
            cell = wo.cell(row=row, column=col, value=text)
            cell.font, cell.fill, cell.border, cell.alignment = header_font, navy_fill, thin, center
        for item in check.get("types") or []:
            row += 1
            note = "일람표에 없음" if not item.get("listed") else ("평면에서 못 찾음" if not item.get("plans") else
                                                              ("개수 다름" if item.get("code") in (check.get("differ") or []) else ""))
            for col, value in enumerate([item.get("code"), item.get("width"), item.get("height"), item.get("plans"), item.get("schedule"), note], 1):
                cell = wo.cell(row=row, column=col, value=value)
                cell.font, cell.border, cell.alignment = body_font, thin, left
    for letter, width in zip("ABCDEFGHIJK", (12, 8, 12, 8, 8, 8, 10, 11, 11, 18, 40)):
        wo.column_dimensions[letter].width = width


def _write_floor_rebar_sheet(ws, rebar, navy_fill, yellow_fill, header_font, body_font, center, left, thin):
    """층별 철근: 동마다 층 행(부재별 kg)과 직경·강종별 합계(t). 근사 행은 회색, 합계에서 뺀다."""
    from .quantity_floor_rebar import KINDS, KIND_LABELS
    headers = ["층"] + [f"{KIND_LABELS[k]}(kg)" for k in KINDS] + ["계(kg)", "비고"]
    last = len(headers)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
    ws.cell(row=1, column=1, value=f"층별 철근 — {rebar.get('rule') or 'N층 기준'} (CAD 평면·일람표 기준 추정)")
    ws.cell(row=1, column=1).font = Font(name="맑은 고딕", bold=True, color="FFFFFF", size=13)
    ws.cell(row=1, column=1).fill = navy_fill
    ws.cell(row=1, column=1).alignment = center
    missing = rebar.get("not_included") or []
    note = (f"순중량 {rebar.get('net_kg', 0) / 1000:.1f}t, 할증 {((rebar.get('loss_factor') or 1) - 1) * 100:.0f}% 포함 "
            f"{rebar.get('with_loss_kg', 0) / 1000:.1f}t. " + (f"빠진 항목: {', '.join(missing)}. " if missing else "")
            + "회색 행(근사)은 합계에서 뺐습니다. 도면에 없어 임의로 정한 값은 '임의로 정한 것' 시트에 있습니다.")
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=last)
    ws.cell(row=2, column=1, value=note).alignment = left
    ws.row_dimensions[2].height = 30
    grey = PatternFill("solid", fgColor="EEEEEE")
    row = 3
    for building in rebar.get("buildings") or []:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last)
        ws.cell(row=row, column=1, value=f"[{building.get('name') or ''}]").font = Font(name="맑은 고딕", bold=True, color="073A5B", size=11)
        ws.cell(row=row, column=1).fill = yellow_fill
        row += 1
        for col, text in enumerate(headers, 1):
            cell = ws.cell(row=row, column=col, value=text)
            cell.font, cell.fill, cell.alignment, cell.border = header_font, navy_fill, center, thin
        row += 1
        for item in building.get("rows") or []:
            kg = item.get("kg") or {}
            values = [item.get("label")] + [kg.get(k, 0) for k in KINDS] + [kg.get("total", 0),
                      ("근사 · " if item.get("approximate") else "") + " / ".join(item.get("notes") or [])]
            for col, value in enumerate(values, 1):
                cell = ws.cell(row=row, column=col, value=value)
                cell.font, cell.border = body_font, thin
                cell.alignment = left if col in (1, last) else center
                if item.get("approximate"):
                    cell.fill = grey
            row += 1
        totals = building.get("totals") or {}
        values = ["합계"] + [totals.get(k, 0) for k in KINDS] + [totals.get("total", 0), "근사 행 제외"]
        for col, value in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font, cell.border = Font(name="맑은 고딕", bold=True), thin
            cell.alignment = left if col in (1, last) else center
        row += 2
    ws.cell(row=row, column=1, value="직경·강종별 (근사 행 제외)").font = Font(name="맑은 고딕", bold=True, size=11)
    row += 1
    for col, text in enumerate(["규격", "강종", "순중량(t)", "할증 포함(t)"], 1):
        cell = ws.cell(row=row, column=col, value=text)
        cell.font, cell.fill, cell.alignment, cell.border = header_font, navy_fill, center, thin
    row += 1
    factor = rebar.get("loss_factor") or 1
    for bar, kg in (rebar.get("by_bar") or {}).items():
        size, _sep, grade = bar.partition("|")
        for col, value in enumerate([size, grade, round(kg / 1000, 3), round(kg * factor / 1000, 3)], 1):
            cell = ws.cell(row=row, column=col, value=value)
            cell.font, cell.border, cell.alignment = body_font, thin, center
        row += 1
    ws.column_dimensions["A"].width = 12
    for letter in "BCDEFG":
        ws.column_dimensions[letter].width = 16
    ws.column_dimensions[chr(ord("A") + last - 1)].width = 80


def _write_floor_takeoff_sheet(ws, takeoff, navy_fill, yellow_fill, light_fill, header_font, body_font, center, left, thin):
    """층별 집계표: 동마다 층 행, 콘크리트(부재별)와 거푸집(종류별). 근사 행은 회색, 합계에서 뺀다."""
    from .quantity_floor_takeoff import CONCRETE_KEYS, CONCRETE_LABELS, FORM_KEYS, FORM_LABELS, FORM_PARTS, FORM_PART_LABELS
    headers = (["층", "층고(m)"] + [f"{CONCRETE_LABELS[k]}(㎥)" for k in CONCRETE_KEYS] + ["콘크리트 계(㎥)"]
               + [f"{FORM_LABELS[k]}(㎡)" for k in FORM_KEYS] + ["거푸집 계(㎡)"]
               + [f"{FORM_PART_LABELS[k]}(㎡)*" for k in FORM_PARTS] + ["비고"])
    last = len(headers)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
    ws.cell(row=1, column=1, value=f"층별 집계 — {takeoff.get('rule') or 'N층 기준'} (CAD 평면·일람표 기준 추정)")
    ws.cell(row=1, column=1).font = Font(name="맑은 고딕", bold=True, color="FFFFFF", size=13)
    ws.cell(row=1, column=1).fill = navy_fill
    ws.cell(row=1, column=1).alignment = center
    missing = takeoff.get("not_included") or []
    note = ((f"빠진 항목: {', '.join(missing)}. " if missing else "")
            + "회색 행(근사)은 합계에서 뺐습니다. 도면에 없어 임의로 정한 값(슬래브 두께, 보 춤 등)은 '임의로 정한 것' 시트에 있습니다. "
            + "* 보 옆면·밑면은 따로 보여 드리는 값이에요 — 앞의 거푸집 종류(보 옆면은 수직, 보 밑면은 슬래브 밑면과 같은 수평)에 이미 들어 있어 거푸집 계에 또 더하지 않았어요.")
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=last)
    ws.cell(row=2, column=1, value=note).alignment = left
    ws.row_dimensions[2].height = 30
    row = 3
    grey = PatternFill("solid", fgColor="EEEEEE")
    for building in takeoff.get("buildings") or []:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last)
        ws.cell(row=row, column=1, value=f"[{building.get('name') or ''}]").font = Font(name="맑은 고딕", bold=True, color="073A5B", size=11)
        ws.cell(row=row, column=1).fill = yellow_fill
        row += 1
        for col, text in enumerate(headers, 1):
            cell = ws.cell(row=row, column=col, value=text)
            cell.font, cell.fill, cell.alignment, cell.border = header_font, navy_fill, center, thin
        row += 1
        for item in building.get("rows") or []:
            concrete, form, parts = item.get("concrete") or {}, item.get("formwork") or {}, item.get("form_parts") or {}
            values = ([item.get("label"), item.get("height")] + [concrete.get(k, 0) for k in CONCRETE_KEYS]
                      + [concrete.get("total", 0)] + [form.get(k, 0) for k in FORM_KEYS] + [form.get("total", 0)]
                      + [parts.get(k, 0) for k in FORM_PARTS]
                      + [("근사 · " if item.get("approximate") else "") + " / ".join(item.get("notes") or [])])
            for col, value in enumerate(values, 1):
                cell = ws.cell(row=row, column=col, value=value)
                cell.font, cell.border = body_font, thin
                cell.alignment = left if col in (1, last) else center
                if item.get("approximate"):
                    cell.fill = grey
            row += 1
        for label, block in (("합계", building.get("totals") or {}), ("근사 행 합계(참고)", building.get("approximate_totals") or {})):
            concrete, form, parts = block.get("concrete") or {}, block.get("formwork") or {}, block.get("form_parts") or {}
            values = ([label, ""] + [concrete.get(k, 0) for k in CONCRETE_KEYS] + [concrete.get("total", 0)]
                      + [form.get(k, 0) for k in FORM_KEYS] + [form.get("total", 0)]
                      + [parts.get(k, 0) for k in FORM_PARTS] + [""])
            for col, value in enumerate(values, 1):
                cell = ws.cell(row=row, column=col, value=value)
                cell.font = Font(name="맑은 고딕", bold=True, size=10)
                cell.fill, cell.border = light_fill, thin
                cell.alignment = left if col == 1 else center
            row += 1
        row += 1
    widths = [12, 8] + [10] * (len(CONCRETE_KEYS) + 1) + [11] * (len(FORM_KEYS) + 1) + [11] * len(FORM_PARTS) + [60]
    for col, width in enumerate(widths[:last], 1):
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "B3"


def _write_storeys_sheet(ws, takeoff, rebar, arch, navy_fill, yellow_fill, header_font, body_font, center, left, thin):
    """3D 층 구성: 동마다 위층부터, 3D 모델의 층(바닥 EL·층고·쓴 평면)과 그 층의 콘크리트·거푸집·철근·건축 수량.
    층고를 사람이 고친 층은 노란색으로 표시한다."""
    headers = ["층", "바닥 EL(m)", "층고(m)", "층고 출처", "벽·기둥 평면", "슬래브·보 평면", "슬래브 면적(㎡)",
               "콘크리트(㎥)", "거푸집(㎡)", "철근(t)", "조적(㎡)", "ALC(㎡)", "건식벽(㎡)", "창(개)", "문(개)", "비고"]
    last = len(headers)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
    ws.cell(row=1, column=1, value="3D 층 구성 — 층마다 레벨·층고와 수량 (위층부터, 2D·3D 검토 페이지와 같은 값)")
    ws.cell(row=1, column=1).font = Font(name="맑은 고딕", bold=True, color="FFFFFF", size=13)
    ws.cell(row=1, column=1).fill, ws.cell(row=1, column=1).alignment = navy_fill, center
    rebar_rows = {b.get("name"): {r.get("key"): r for r in b.get("rows") or []} for b in (rebar or {}).get("buildings") or []}
    arch_rows = {b.get("name"): {r.get("key"): r for r in b.get("rows") or []} for b in (arch or {}).get("buildings") or []}
    grey, person_fill = PatternFill("solid", fgColor="EEEEEE"), PatternFill("solid", fgColor="FFF2B3")
    row = 2
    for building in takeoff.get("buildings") or []:
        name = building.get("name") or ""
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last)
        ws.cell(row=row, column=1, value=f"[{name}]").font = Font(name="맑은 고딕", bold=True, color="073A5B", size=11)
        ws.cell(row=row, column=1).fill = yellow_fill
        row += 1
        for col, text in enumerate(headers, 1):
            cell = ws.cell(row=row, column=col, value=text)
            cell.font, cell.fill, cell.alignment, cell.border = header_font, navy_fill, center, thin
        row += 1
        for item in reversed(building.get("rows") or []):
            bars = (rebar_rows.get(name) or {}).get(item.get("key")) or {}
            kg = bars.get("kg")
            kg = kg.get("total") if isinstance(kg, dict) else kg
            walls = (arch_rows.get(name) or {}).get(item.get("key")) or {}
            areas = walls.get("walls") or {}

            def area(kind):
                value = areas.get(kind)
                return round(float(value.get("area") or 0), 1) if isinstance(value, dict) else (value or None)
            sheets = item.get("sheets") or {}
            person = item.get("height_from") == "person"
            values = [item.get("label"), item.get("elevation") if item.get("key") != "FT" else None, item.get("height"),
                      "사람이 고침" if person else ("기초 두께" if item.get("key") == "FT" else "도면"),
                      sheets.get("vertical") or "", sheets.get("horizontal") or "",
                      (item.get("measures") or {}).get("slab_area"),
                      (item.get("concrete") or {}).get("total", 0), (item.get("formwork") or {}).get("total", 0),
                      round((kg or 0) / 1000.0, 3) if kg is not None else None,
                      area("masonry"), area("alc"), area("dry"), walls.get("windows"), walls.get("doors"),
                      "근사 — 합계에서 뺌" if item.get("approximate") else ""]
            for col, value in enumerate(values, 1):
                cell = ws.cell(row=row, column=col, value=value)
                cell.font, cell.border = body_font, thin
                cell.alignment = left if col in (1, 5, 6, last) else center
                if item.get("approximate"):
                    cell.fill = grey
                if person and col in (3, 4):
                    cell.fill = person_fill
            row += 1
        row += 1
    for col, width in enumerate([10, 11, 9, 11, 14, 14, 13, 12, 12, 9, 10, 10, 10, 8, 8, 22], 1):
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "B2"


def _build_excel_response(request):
    """
    수량산출 결과 JSON을 받아 엑셀 파일로 반환
    Body: { "results": { "structural": {...}, "architectural": {...} },
            "project_profile": {...}(선택, 시작 단계 기본정보), "project_profile_checks": [...](선택) }
    """
    try:
        body = json.loads(request.body)
        results = _sanitize_for_excel(body.get("results", {}))
        project_profile = _clean_project_profile(body.get("project_profile"))
        profile_checks = _project_profile_checks(body.get("project_profile_checks"))
    except (json.JSONDecodeError, AttributeError):
        return HttpResponse("잘못된 요청입니다.", status=400)

    wb = openpyxl.Workbook()

    # 스타일 정의
    navy_fill = PatternFill("solid", fgColor="073A5B")
    yellow_fill = PatternFill("solid", fgColor="F9C20A")
    green_fill = PatternFill("solid", fgColor="41a86b")
    light_fill = PatternFill("solid", fgColor="F0FAF4")
    header_font = Font(name="맑은 고딕", bold=True, color="FFFFFF", size=11)
    sub_header_font = Font(name="맑은 고딕", bold=True, color="073A5B", size=10)
    body_font = Font(name="맑은 고딕", size=10)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)
    thin = Border(
        left=Side(style="thin"),
        right=Side(style="thin"),
        top=Side(style="thin"),
        bottom=Side(style="thin"),
    )

    def write_sheet(ws, data, sheet_title):
        ws.title = sheet_title

        # 제목 행
        ws.merge_cells("A1:G1")
        ws["A1"] = f"AI 수량산출 결과 — {sheet_title}"
        ws["A1"].font = Font(name="맑은 고딕", bold=True, color="FFFFFF", size=13)
        ws["A1"].fill = navy_fill
        ws["A1"].alignment = center
        ws.row_dimensions[1].height = 32

        # 요약
        summary = data.get("summary", "")
        ws.merge_cells("A2:G2")
        ws["A2"] = f"요약: {summary}"
        ws["A2"].font = Font(name="맑은 고딕", italic=True, color="073A5B", size=10)
        ws["A2"].alignment = left
        ws.row_dimensions[2].height = 20

        # 컬럼 헤더
        headers = ["No.", "공종", "세부 항목", "수량", "단위", "신뢰도", "비고"]
        col_widths = [6, 18, 30, 12, 8, 10, 35]
        for i, (h, w) in enumerate(zip(headers, col_widths), 1):
            cell = ws.cell(row=3, column=i, value=h)
            cell.font = header_font
            cell.fill = PatternFill("solid", fgColor="1a5276") if i % 2 == 0 else navy_fill
            cell.alignment = center
            cell.border = thin
            ws.column_dimensions[cell.column_letter].width = w
        ws.row_dimensions[3].height = 22

        # 데이터 행
        items = data.get("items", []) or []
        for idx, item in enumerate(items, 1):
            row = idx + 3
            confidence_color = {
                "high": "D5F5E3",
                "medium": "FEF9E7",
                "low": "FADBD8",
            }.get(item.get("confidence", "medium"), "FFFFFF")

            values = [
                idx,
                item.get("category", ""),
                item.get("sub_category", ""),
                item.get("quantity", ""),
                item.get("unit", ""),
                {"high": "높음", "medium": "보통", "low": "낮음"}.get(item.get("confidence", ""), ""),
                item.get("note", ""),
            ]
            for col, val in enumerate(values, 1):
                cell = ws.cell(row=row, column=col, value=val)
                cell.font = body_font
                cell.fill = PatternFill("solid", fgColor=confidence_color)
                cell.alignment = center if col in (1, 4, 5, 6) else left
                cell.border = thin
            ws.row_dimensions[row].height = 18

        # 합계 행 (콘크리트 m³ / 철근 ton)
        last_row = len(items) + 4
        ws.merge_cells(f"A{last_row}:C{last_row}")
        ws[f"A{last_row}"] = "합계 (참고)"
        ws[f"A{last_row}"].font = sub_header_font
        ws[f"A{last_row}"].fill = light_fill
        ws[f"A{last_row}"].alignment = center
        ws[f"A{last_row}"].border = thin

        concrete_total = sum(
            item.get("quantity", 0) or 0
            for item in items if item.get("unit") == "m³"
        )
        rebar_total = sum(
            item.get("quantity", 0) or 0
            for item in items if item.get("unit") == "ton"
        )
        ws[f"D{last_row}"] = round(concrete_total, 2)
        ws[f"D{last_row}"].font = sub_header_font
        ws[f"D{last_row}"].fill = light_fill
        ws[f"D{last_row}"].border = thin
        ws[f"E{last_row}"] = f"m³(콘크리트) / {round(rebar_total,2)}ton(철근)"
        ws[f"E{last_row}"].font = body_font
        ws[f"E{last_row}"].fill = light_fill
        ws.merge_cells(f"E{last_row}:G{last_row}")
        ws[f"E{last_row}"].border = thin

        # 경고 사항
        warnings = data.get("warnings", [])
        if warnings:
            warn_row = last_row + 2
            ws[f"A{warn_row}"] = "⚠ 주의사항"
            ws[f"A{warn_row}"].font = Font(name="맑은 고딕", bold=True, color="E74C3C")
            for i, w in enumerate(warnings):
                ws[f"A{warn_row+1+i}"] = f"• {w}"
                ws[f"A{warn_row+1+i}"].font = Font(name="맑은 고딕", size=9, color="922B21")
                ws.merge_cells(f"A{warn_row+1+i}:G{warn_row+1+i}")

        # 누락 정보
        missing = data.get("missing_info", [])
        if missing:
            m_row = last_row + 2 + len(warnings) + 2
            ws[f"A{m_row}"] = "확인 필요 항목"
            ws[f"A{m_row}"].font = Font(name="맑은 고딕", bold=True, color="1A5276")
            for i, m in enumerate(missing):
                ws[f"A{m_row+1+i}"] = f"• {m}"
                ws[f"A{m_row+1+i}"].font = Font(name="맑은 고딕", size=9, color="1A5276")
                ws.merge_cells(f"A{m_row+1+i}:G{m_row+1+i}")

        ws.freeze_panes = "A4"

    def write_floor_breakdown_sheet(ws, floor_breakdown):
        """구조 부재를 구간(동/섹션) x 층(zone) 기준 물량 소계로 펼쳐서 보여주는 시트.
        compute_floor_breakdown()이 만든 [{"section", "concrete_m3", "formwork_m2", "rebar_kg",
        "floors": [{"zone", "concrete_m3", "formwork_m2", "rebar_kg", "categories":[...]}]}]
        중첩 리스트를 그대로 받아 그린다. 슬래브/보(수평재)는 이미 시공순서 기준(물리적 바로
        위층)으로 재배정된 상태로 들어온다 — compute_floor_breakdown() 참고."""
        ws.title = "층별 수량산출"

        ws.merge_cells("A1:E1")
        ws["A1"] = "AI 수량산출 결과 — 구간(동)x층별 소계 (시공순서 기준, 기준층 반복·철근 할증 적용)"
        ws["A1"].font = Font(name="맑은 고딕", bold=True, color="FFFFFF", size=13)
        ws["A1"].fill = navy_fill
        ws["A1"].alignment = center
        ws.row_dimensions[1].height = 32

        headers = ["구간/층", "부재종류", "콘크리트(m³)", "거푸집(m²)", "철근(ton)"]
        col_widths = [22, 18, 14, 14, 14]
        for i, (h, w) in enumerate(zip(headers, col_widths), 1):
            cell = ws.cell(row=2, column=i, value=h)
            cell.font = header_font
            cell.fill = navy_fill
            cell.alignment = center
            cell.border = thin
            ws.column_dimensions[cell.column_letter].width = w
        ws.row_dimensions[2].height = 22

        row = 3
        grand_concrete = 0.0
        grand_formwork = 0.0
        grand_rebar_kg = 0.0

        for section in floor_breakdown:
            sec_row = row
            ws.cell(row=sec_row, column=1, value=f"[{section.get('section', '미상')}] 구간 합계")
            ws.cell(row=sec_row, column=2, value="")
            ws.cell(row=sec_row, column=3, value=section.get("concrete_m3", 0))
            ws.cell(row=sec_row, column=4, value=section.get("formwork_m2", 0))
            ws.cell(row=sec_row, column=5, value=round((section.get("rebar_kg", 0) or 0) / 1000, 3))
            for col in range(1, 6):
                c = ws.cell(row=sec_row, column=col)
                c.font = Font(name="맑은 고딕", bold=True, color="FFFFFF", size=10)
                c.fill = navy_fill
                c.alignment = center if col != 1 else left
                c.border = thin
            ws.merge_cells(start_row=sec_row, start_column=1, end_row=sec_row, end_column=2)
            ws.row_dimensions[sec_row].height = 20
            row += 1

            for floor in section.get("floors", []):
                zone_row = row
                ws.cell(row=zone_row, column=1, value="  " + floor.get("zone", "미상"))
                ws.cell(row=zone_row, column=2, value="(층 소계)")
                ws.cell(row=zone_row, column=3, value=floor.get("concrete_m3", 0))
                ws.cell(row=zone_row, column=4, value=floor.get("formwork_m2", 0))
                ws.cell(row=zone_row, column=5, value=round((floor.get("rebar_kg", 0) or 0) / 1000, 3))
                for col in range(1, 6):
                    c = ws.cell(row=zone_row, column=col)
                    c.font = sub_header_font
                    c.fill = yellow_fill if col == 1 else light_fill
                    c.alignment = center if col != 1 else left
                    c.border = thin
                ws.row_dimensions[zone_row].height = 20
                row += 1

                for cat in floor.get("categories", []):
                    ws.cell(row=row, column=1, value="")
                    ws.cell(row=row, column=2, value="    " + cat.get("category", ""))
                    ws.cell(row=row, column=3, value=cat.get("concrete_m3", 0))
                    ws.cell(row=row, column=4, value=cat.get("formwork_m2", 0))
                    ws.cell(row=row, column=5, value=round((cat.get("rebar_kg", 0) or 0) / 1000, 3))
                    for col in range(1, 6):
                        c = ws.cell(row=row, column=col)
                        c.font = body_font
                        c.alignment = center if col != 2 else left
                        c.border = thin
                    ws.row_dimensions[row].height = 18
                    row += 1

            grand_concrete += section.get("concrete_m3", 0) or 0
            grand_formwork += section.get("formwork_m2", 0) or 0
            grand_rebar_kg += section.get("rebar_kg", 0) or 0
            row += 1  # 구간 사이 여백

        ws.cell(row=row, column=1, value="전체 합계")
        ws.cell(row=row, column=2, value="")
        ws.cell(row=row, column=3, value=round(grand_concrete, 3))
        ws.cell(row=row, column=4, value=round(grand_formwork, 2))
        ws.cell(row=row, column=5, value=round(grand_rebar_kg / 1000, 3))
        for col in range(1, 6):
            c = ws.cell(row=row, column=col)
            c.font = Font(name="맑은 고딕", bold=True, color="FFFFFF", size=10)
            c.fill = green_fill
            c.alignment = center if col != 1 else left
            c.border = thin
        ws.row_dimensions[row].height = 20

        ws.freeze_panes = "A3"

    floor_takeoff = results.get("floor_takeoff")
    floor_rebar = results.get("floor_rebar")
    has_floor_takeoff = isinstance(floor_takeoff, dict) and bool(floor_takeoff.get("buildings"))
    # "AI 없이 CAD로만 진행": no AI reading, so the floor sheets lead and the AI-only sheets are left out
    cad_only = has_floor_takeoff and not any(results.get(k) for k in ("structural", "architectural"))
    CAD_ONLY_SHEETS = ("요약", "담당자 확인", "층별 집계(N층 기준)", "토공·외부", "층별 철근(N층 기준)", "건축 집계(층별)", "창호 집계", "마감 집계(층별)",
                       "실별 면적", "임의로 정한 것", "도면 검토 요청", "검토 사항", "3D 층 구성")
    floor_arch = results.get("floor_arch")

    # 구조 시트
    if "structural" in results and results["structural"].get("items"):
        ws_s = wb.active
        write_sheet(ws_s, results["structural"], "구조 수량산출")
    elif not cad_only:
        wb.active.title = "구조 수량산출"
        wb.active["A1"] = "구조도면 데이터 없음"

    # 층별 수량산출 시트 (zone/floor_repeat_count 판독이 되어 소계가 있을 때만 생성)
    struct_floor_breakdown = (results.get("structural") or {}).get("floor_breakdown") or []
    if struct_floor_breakdown:
        ws_floor = wb.create_sheet("층별 수량산출")
        write_floor_breakdown_sheet(ws_floor, struct_floor_breakdown)

    # 층별 집계(N층 기준): CAD 평면·일람표로 낸 층별 콘크리트·거푸집 (화면의 2D 수량산출 표와 같다)
    if has_floor_takeoff:
        if cad_only:
            ws_summary = wb.active
            ws_summary.title = "요약"
            _write_summary_sheet(ws_summary, floor_takeoff, floor_rebar if isinstance(floor_rebar, dict) else None,
                                 navy_fill, header_font, body_font, center, left, thin,
                                 floor_arch if isinstance(floor_arch, dict) else None)
        if results.get("floor_feedback"):
            _write_feedback_sheet(wb.create_sheet("담당자 확인"), results["floor_feedback"], navy_fill, header_font, body_font,
                                  left, thin)
        ws_floor_takeoff = wb.create_sheet("층별 집계(N층 기준)")
        _write_floor_takeoff_sheet(ws_floor_takeoff, floor_takeoff,
                                   navy_fill, yellow_fill, light_fill, header_font, body_font, center, left, thin)
        if (floor_takeoff.get("earthwork") or {}).get("groups") or (floor_takeoff.get("exterior") or {}).get("buildings"):
            _write_site_sheet(wb.create_sheet("토공·외부"), floor_takeoff, navy_fill, header_font, body_font, center, left, thin)
    if isinstance(floor_rebar, dict) and floor_rebar.get("buildings"):
        _write_floor_rebar_sheet(wb.create_sheet("층별 철근(N층 기준)"), floor_rebar,
                                 navy_fill, yellow_fill, header_font, body_font, center, left, thin)
    if isinstance(floor_arch, dict) and floor_arch.get("buildings"):
        _write_floor_arch_sheets(wb, floor_arch, navy_fill, header_font, body_font, center, left, thin)
        if any(room.get("class") for b in floor_arch["buildings"] for r in b.get("rows") or []
               for room in (r.get("finishes") or {}).get("rooms") or []):
            _write_finish_sheets(wb, floor_arch, navy_fill, header_font, body_font, center, left, thin)
    if has_floor_takeoff:
        _write_assumed_sheet(wb.create_sheet("임의로 정한 것"), floor_takeoff,
                             floor_rebar if isinstance(floor_rebar, dict) else None, navy_fill, header_font, body_font, left, thin,
                             floor_arch if isinstance(floor_arch, dict) else None)
        if results.get("floor_questions"):
            _write_questions_sheet(wb.create_sheet("도면 검토 요청"), results["floor_questions"], navy_fill, header_font, body_font, left, thin)
        _write_review_notes_sheet(wb.create_sheet("검토 사항"), navy_fill, header_font, body_font, left, thin)
        _write_storeys_sheet(wb.create_sheet("3D 층 구성"), floor_takeoff, floor_rebar if isinstance(floor_rebar, dict) else None,
                             floor_arch if isinstance(floor_arch, dict) else None, navy_fill, yellow_fill, header_font, body_font,
                             center, left, thin)

    # 건축 시트
    if "architectural" in results and results["architectural"].get("items"):
        ws_a = wb.create_sheet("건축 수량산출")
        write_sheet(ws_a, results["architectural"], "건축 수량산출")

    # 통합 시트
    ws_total = wb.create_sheet("통합 요약")
    ws_total["A1"] = "AI 구조산출 자동화 — 통합 요약"
    ws_total["A1"].font = Font(name="맑은 고딕", bold=True, color="FFFFFF", size=13)
    ws_total["A1"].fill = navy_fill
    ws_total.merge_cells("A1:E1")
    ws_total["A1"].alignment = center
    ws_total.row_dimensions[1].height = 32

    row = 3
    for type_key, type_name in [("structural", "구조"), ("architectural", "건축")]:
        data = results.get(type_key, {})
        items = data.get("items", []) or []
        if not items:
            continue

        ws_total[f"A{row}"] = f"[{type_name} 수량산출 요약]"
        ws_total[f"A{row}"].font = Font(name="맑은 고딕", bold=True, color="073A5B", size=11)
        ws_total.merge_cells(f"A{row}:E{row}")
        row += 1

        categories = {}
        for item in items:
            cat = item.get("category", "기타")
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(item)

        for cat, cat_items in categories.items():
            ws_total[f"A{row}"] = cat
            ws_total[f"A{row}"].font = Font(name="맑은 고딕", bold=True, size=10)
            ws_total[f"A{row}"].fill = light_fill
            ws_total.merge_cells(f"A{row}:E{row}")
            row += 1
            for item in cat_items:
                ws_total[f"B{row}"] = item.get("sub_category", "")
                ws_total[f"C{row}"] = item.get("quantity", "")
                ws_total[f"D{row}"] = item.get("unit", "")
                ws_total[f"E{row}"] = {"high": "●", "medium": "◐", "low": "○"}.get(
                    item.get("confidence", ""), "?"
                )
                for col in "BCDE":
                    ws_total[f"{col}{row}"].font = body_font
                    ws_total[f"{col}{row}"].border = thin
                row += 1
        row += 1

    for col_letter, width in zip("ABCDE", [30, 35, 12, 8, 8]):
        ws_total.column_dimensions[col_letter].width = width

    sources_sheet = wb.create_sheet("도면 출처")
    sources_sheet.append(["구분", "원본 종류", "페이지/파일", "도면번호", "도면명", "역할", "식별 상태", "원본 식별자",
                          "식별 근거", "확인 필요", "연결된 CAD 도곽"])
    members_sheet = wb.create_sheet("부재 출처")
    members_sheet.append(["구분", "공종", "부재번호", "구역", "위치 상태", "확인사항", "페이지/파일", "원본 식별자",
                          "CAD 비교", "CAD 평면 개수", "CAD 비교 메모", "일람표 비교", "일람표 비교 메모",
                          "CAD 실측 비교", "CAD 실측 길이(m)", "CAD 실측 메모"])
    levels_sheet = wb.create_sheet("CAD 층고")
    levels_sheet.append(["구분", "동·영역", "층", "바닥 EL(m)", "층고(m)", "근거", "근거 도면", "AI가 읽은 층고(m)", "확인사항"])
    estimate_sheet = wb.create_sheet("CAD 기반 물량(참고)")
    estimate_sheet.append(["구분", "공종", "부호", "도면번호", "동", "층", "층수", "개수", "길이(m)", "단면·두께",
                           "층고(m)", "콘크리트(m³)", "메모"])
    geometry_sheet = wb.create_sheet("CAD 실측 치수")
    geometry_sheet.append(["구분", "도면번호", "도면명", "동", "층", "층수", "공종", "부호", "구간 수",
                           "한 층 길이(m)", "층수 반영 길이(m)", "폭·두께별 길이", "확인사항"])
    links_sheet = wb.create_sheet("부재 배치 근거")
    links_sheet.append(["공종", "부호", "구분", "일람표", "평면도", "도면명", "동", "층", "층수",
                        "평면 표기 개수", "평면 표기 합계", "부호 전체 합계", "확인사항"])
    schedule_sheet = wb.create_sheet("일람표 정의")
    schedule_sheet.append(["공종", "부호", "일람표", "일람표 부호", "적용 층(부호 접두)", "구분", "층 범위"]
                          + [name for name, _keys in _SCHEDULE_COLUMNS] + ["기타", "확인사항"])
    notes_sheet = wb.create_sheet("도면 주기·문구")
    notes_sheet.append(["구분", "도면번호", "도면명", "평면 상태", "종류", "내용", "개수", "참고 표기 제외 개수"])
    for type_key, type_name in [("structural", "구조"), ("architectural", "건축")]:
        data = results.get(type_key) or {}
        manifest = data.get("source_manifest") or {}
        for kind, rows in [("PDF", manifest.get("pdf_pages") or []), ("CAD", manifest.get("cad_files") or []),
                           ("CAD 도곽", manifest.get("cad_sheets") or [])]:
            for row in rows:
                place = row.get("page") if kind == "PDF" else row.get("file")
                cad_sheet = row.get("cad_sheet") or {}
                sources_sheet.append([type_name, kind,
                    _xlsx_injection_guard(str(place or "")),
                    _xlsx_injection_guard(row.get("drawing_number") or ""),
                    _xlsx_injection_guard(row.get("drawing_title") or ""),
                    _xlsx_injection_guard(row.get("role") or ""),
                    _xlsx_injection_guard(_IDENTITY_STATUS_LABELS.get(row.get("identity_status"), row.get("identity_status") or "")),
                    _xlsx_injection_guard(row.get("source_id") or ""),
                    _xlsx_injection_guard(_IDENTITY_METHOD_LABELS.get(row.get("source_method") or row.get("method"), "")),
                    _xlsx_injection_guard(", ".join(_IDENTITY_WARNING_LABELS.get(w, w) for w in row.get("identity_warnings") or [])),
                    _xlsx_injection_guard(cad_sheet.get("file") or "")])
        for category in _CATEGORY_KEY_TO_LABEL:
            for member in (data.get("_raw_members") or {}).get(category) or []:
                review = member.get("source_review") or {}
                plan = member.get("plan_evidence") or {}
                schedule = member.get("schedule_evidence") or {}
                geometry = member.get("geometry_evidence") or {}
                refs = member.get("source_refs") or [{}]
                for ref in refs:
                    members_sheet.append([type_name, _CATEGORY_KEY_TO_LABEL[category],
                        _xlsx_injection_guard(member.get("mark") or ""),
                        _xlsx_injection_guard(member.get("zone") or ""),
                        _xlsx_injection_guard(review.get("status") or "missing_location"),
                        _xlsx_injection_guard(review.get("note") or "원본 위치 확인 필요"),
                        _xlsx_injection_guard(str(ref.get("page") or ref.get("file") or "")),
                        _xlsx_injection_guard(ref.get("source_id") or ""),
                        _xlsx_injection_guard(_PLAN_EVIDENCE_LABELS.get(plan.get("status"), plan.get("status") or "")),
                        plan.get("cad_count") if isinstance(plan.get("cad_count"), int) else "",
                        _xlsx_injection_guard(plan.get("note") or ""),
                        _xlsx_injection_guard(_SCHEDULE_EVIDENCE_LABELS.get(schedule.get("status"), schedule.get("status") or "")),
                        _xlsx_injection_guard(schedule.get("note") or ""),
                        _xlsx_injection_guard(_GEOMETRY_EVIDENCE_LABELS.get(geometry.get("status"), geometry.get("status") or "")),
                        geometry.get("cad_length_m") if isinstance(geometry.get("cad_length_m"), (int, float)) else "",
                        _xlsx_injection_guard(geometry.get("note") or "")])
        link_plans = (data.get("member_links") or {}).get("plans") or []
        for row in (data.get("member_links") or {}).get("marks") or []:
            label = _CATEGORY_KEY_TO_LABEL.get(row.get("category"), row.get("category") or "")
            definitions = ", ".join(d.get("drawing_number") or "?" for d in row.get("definitions") or [])
            flags = ", ".join(_MEMBER_LINK_FLAG_LABELS.get(f, f) for f in row.get("flags") or [])
            placements = ([("평면 배치", o) for o in row.get("occurrences") or []]
                          + [("단위세대 평면(참고)", o) for o in row.get("typical_plans") or []]
                          + [("다른 영역 참고 표기(합계 제외)", o) for o in row.get("reference_copies") or []]) or [("일람표만", {})]
            for kind, place in placements:
                plan_index = place.get("plan")
                sheet_info = link_plans[plan_index] if isinstance(plan_index, int) and 0 <= plan_index < len(link_plans) else {}
                place = dict(sheet_info, **place)
                levels = place.get("levels") or []
                floors = len(levels) if levels else ""
                links_sheet.append([label, _xlsx_injection_guard(row.get("mark") or ""), kind,
                    _xlsx_injection_guard(definitions), _xlsx_injection_guard(place.get("drawing_number") or ""),
                    _xlsx_injection_guard(place.get("drawing_title") or ""), _xlsx_injection_guard(place.get("section") or ""),
                    _xlsx_injection_guard("~".join([levels[0], levels[-1]]) if len(levels) > 1 else (levels[0] if levels else "")),
                    floors, place.get("count", ""),
                    place["count"] * floors if kind == "평면 배치" and floors and isinstance(place.get("count"), int) else "",
                    row.get("label_total") if row.get("label_total") is not None else "",
                    _xlsx_injection_guard(flags)])
        _append_schedule_rows(schedule_sheet, notes_sheet, type_name, data.get("member_links") or {})
        _append_geometry_rows(geometry_sheet, type_name, data.get("member_links") or {})
        _append_level_rows(levels_sheet, type_name, data)
        _append_estimate_rows(estimate_sheet, type_name, data)
    for sheet in [sources_sheet, members_sheet, links_sheet]:
        sheet.freeze_panes = "A2"
        for column, width in zip("ABCDEFGHIJKLM", [12, 20, 30, 30, 40, 75, 30, 90, 28, 45, 45, 16, 45]):
            sheet.column_dimensions[column].width = width
    for sheet in [schedule_sheet, notes_sheet, geometry_sheet, levels_sheet, estimate_sheet]:
        sheet.freeze_panes = "A2"
        for column in range(1, sheet.max_column + 1):
            sheet.column_dimensions[get_column_letter(column)].width = 16
        sheet.column_dimensions["F" if sheet is notes_sheet else "S"].width = 60

    coverage_sheet = wb.create_sheet("분석 범위")
    coverage_sheet.append(["구분", "분석 상태", "파일/항목", "사유"])
    for type_key, type_name in [("structural", "구조"), ("architectural", "건축")]:
        data = results.get(type_key) or {}
        if not data:
            continue
        partial = bool(data.get("extraction_incomplete"))
        coverage_sheet.append([type_name, "부분 결과 / 확인 필요" if partial else "완전성 검증 필요", "", ""])
        for item in data.get("input_coverage") or []:
            coverage_sheet.append([type_name, item.get("status", ""), _xlsx_injection_guard(item.get("file", "")), _xlsx_injection_guard(item.get("reason") or "")])
        for warning in list(data.get("warnings") or []) + list(data.get("missing_info") or []):
            coverage_sheet.append([type_name, "확인 필요", "", _xlsx_injection_guard(str(warning))])
    for column, width in zip("ABCD", [12, 30, 55, 90]):
        coverage_sheet.column_dimensions[column].width = width
    coverage_sheet.freeze_panes = "A2"

    if cad_only:
        for sheet in list(wb.worksheets):
            if sheet.title not in CAD_ONLY_SHEETS:
                wb.remove(sheet)

    # 기본정보: the start cards' answers lead the workbook; the result sheet stays the one that opens
    if project_profile or profile_checks:
        opens = wb.active
        profile_sheet = wb.create_sheet(QUANTITY_PROFILE_SHEET, 0)
        _write_project_profile_sheet(profile_sheet, project_profile, profile_checks,
                                     navy_fill, header_font, body_font, left, thin)
        wb.active = wb.index(opens)

    # 응답
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    response = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="CBL_수량산출결과.xlsx"'
    return response


@require_POST
@_admin_only_json
def api_download_excel(request):
    """엑셀 다운로드 뷰. 실제 생성 작업은 _build_excel_response()가 담당하고, 여기서는
    그 과정에서 나는 모든 예외를 잡아서 사용자에게 실패 사유를 그대로 보여준다 — 예전에는
    (예: results 구조가 예상과 달라 openpyxl에서 KeyError/TypeError가 나는 경우) 예외가
    Django 500 에러로 그대로 터져서, 사용자는 이유를 알 수 없는 "엑셀 다운로드에 실패했어요"
    메시지만 봐야 했다."""
    try:
        return _build_excel_response(request)
    except Exception as e:
        return HttpResponse(f"엑셀 생성 중 오류가 발생했습니다: {str(e)[:300]}", status=500)

# CBL_QUANTITY_GENERAL_NOTES_SOURCE_GROUNDED_V5
# 후보 도면의 실제 구조재료 적용문을 전사하고, 적용값은 원문 구역에서 로컬 구조화한다.
GENERAL_NOTES_OVERVIEW_TRANSCRIPTION_PROMPT_V5 = """이 이미지는 구조일반사항 후보 도면입니다.
도면번호·도면명과 구조재료 적용문이 보이는 영역을 우선 전사하세요. 특정 도면번호나
목차번호를 전제로 하지 마세요. 값을 해석하거나 요약하지 말고 보이는 원문만 전사하세요.
특히 6. 구조재료 및 강도의 콘크리트와 철근 문장은 숫자, 이하/이상, 강종, fy,
괄호 안 적용조건까지 원문 그대로 보존하세요. 보이지 않는 내용을 만들지 마세요.
JSON 객체 하나만 반환하세요.
{"drawing_number":"실제 보이는 도면번호 또는 null","drawing_title":"실제 도면명",
 "source_text":"구조재료 적용문을 포함한 실제 원문 전사"}"""


def _cbl_v5_evidence(section_path, quote, pdf_page=None, drawing_number=None,
                     drawing_title="구조일반사항", file_type="구조 PDF",
                     method="pdf_transcription"):
    return {
        "file_type": file_type, "pdf_page": pdf_page,
        "drawing_number": drawing_number, "drawing_title": drawing_title,
        "section_path": section_path, "quote": quote, "method": method,
        "confidence": 0.9,
    }


def _cbl_v5_clean_line(value):
    line = re.sub(r"^[\s>*·•-]+", "", str(value or "").strip())
    return re.sub(r"\s+", " ", line).strip()


def _cbl_v5_section(source_text, start_pattern, end_pattern=None):
    text = str(source_text or "")
    start = re.search(start_pattern, text, flags=re.I)
    if not start:
        return ""
    tail = text[start.start():]
    if end_pattern:
        start_length = start.end() - start.start()
        end = re.search(end_pattern, tail[start_length:], flags=re.I)
        if end:
            return tail[:start_length + end.start()]
    return tail


def _cbl_v5_crop_overview(image):
    if not isinstance(image, Image.Image):
        return image
    width, height = image.size
    # 고정된 도면 좌측 패널을 가정하지 않는다. 전체 페이지를 먼저 판독해
    # 구조재료 적용문과 표 영역을 의미적으로 구분하도록 전달한다.
    return image.copy()


def _cbl_v5_parse_source(source_text, pdf_page=None, drawing_number=None,
                         drawing_title="구조일반사항", file_type="구조 PDF",
                         method="pdf_transcription"):
    source_text = str(source_text or "").strip()
    data = {
        "source_text": source_text, "basic_info": {},
        "concrete_materials": [], "rebar_materials": [],
        "cover_requirements": [], "anchorage_splice_requirements": [],
        "quantity_notes": [], "conflicts": [], "unconfirmed_items": [],
    }
    material = _cbl_v5_section(
        source_text,
        r"(?:^|\n)\s*(?:\d+(?:\.\d+)?\s*[.)]?\s*)?(?:구조재료\s*및\s*강도|구조재료|구조재료표|STRUCTURAL\s+MATERIALS?)",
        r"(?:^|\n)\s*(?:\d+(?:\.\d+)?\s*[.)]?\s*)?(?:특기사항|GENERAL\s+NOTES|피복|정착|이음)",
    )
    if not material:
        data["unconfirmed_items"].append("구조재료 및 강도 원문 구역")
        return data

    all_lines = [_cbl_v5_clean_line(v) for v in source_text.splitlines()
                 if _cbl_v5_clean_line(v)]
    lines = [_cbl_v5_clean_line(v) for v in material.splitlines()
             if _cbl_v5_clean_line(v)]
    heading = next((line for line in all_lines if re.search(
        r"구조재료\s*및\s*강도|구조재료|STRUCTURAL\s+MATERIALS?", line,
        re.I,
    )), "구조재료 및 강도")
    base = heading
    concrete_path = base + " > 콘크리트 적용"
    rebar_path = base + " > 철근 적용"

    def basic(key, value, quote, section, unit=None, scope=None):
        if value in (None, ""):
            return
        data["basic_info"][key] = {
            "value": value, "unit": unit, "scope": scope,
            "evidence": _cbl_v5_evidence(
                section, quote, pdf_page, drawing_number, drawing_title,
                file_type, method,
            ),
        }

    for line in all_lines:
        numbered = re.sub(r"^\s*\d+(?:\.\d+)?\s*", "", line).strip()
        matches = (
            (r"아파트\s*[:：]\s*(.+)", "structure_system_apartment",
             "구조형식", "아파트"),
            (r"지하주차장\s*[:：]\s*(.+)", "structure_system_parking",
             "구조형식", "지하주차장"),
            (r"지진력저항시스템\s*[:：]\s*(.+)", "seismic_force_resisting_system",
             "내진형식", None),
            (r"내진설계범주\s*[:：]\s*(.+)", "seismic_design_category",
             "내진형식", None),
            (r"아파트\s*기초\s*[:：]\s*(.+)", "foundation_type_apartment",
             "기초형식", "아파트"),
            (r"지하주차장\s*기초\s*[:：]\s*(.+)", "foundation_type_parking",
             "기초형식", "지하주차장"),
        )
        for pattern, key, section, scope in matches:
            if re.search(pattern, line):
                basic(key, re.split(r"[:：]", line, maxsplit=1)[1].strip(),
                      line, section, scope=scope)
                break
        else:
            if "건축구조기준" in numbered and "(" in numbered:
                basic("design_code_building", numbered, line, base + " > 2. 설계기준")
            elif "콘크리트구조 설계" in numbered and "(" in numbered:
                basic("design_code_concrete", numbered, line, base + " > 2. 설계기준")

    foundation_scope = None
    for line in all_lines:
        if re.search(r"아파트\s*기초\s*[:：]", line):
            foundation_scope = "아파트 기초"
            continue
        if re.search(r"지하주차장\s*기초\s*[:：]", line):
            foundation_scope = "지하주차장 기초"
            continue
        bearing = re.search(
            r"설계요구지내력\s*=\s*(\d+(?:\.\d+)?)\s*kN\s*/\s*m(?:2|²)",
            line, flags=re.I,
        )
        if bearing and foundation_scope:
            key = ("soil_bearing_capacity_apartment"
                   if foundation_scope == "아파트 기초"
                   else "soil_bearing_capacity_parking")
            raw = bearing.group(1)
            basic(key, float(raw) if "." in raw else int(raw), line,
                  "기초형식", unit="kN/m²",
                  scope=foundation_scope)
            foundation_scope = None
        groundwater = re.search(
            r"(지하외벽|기초\s*및\s*내수압슬래브)\s*[:：]\s*(.+)", line,
        )
        if groundwater:
            scope = re.sub(r"\s+", " ", groundwater.group(1)).strip()
            key = ("groundwater_external_wall" if "지하외벽" in scope
                   else "groundwater_foundation_slab")
            basic(key, groundwater.group(2).strip(), line,
                  "기초형식 > 지하수위", scope=scope)

    for line in lines:
        fck = re.search(r"\bF\s*CK\s*=\s*(\d+(?:\.\d+)?)\s*MPA\b",
                        line, flags=re.I)
        if not fck:
            continue
        prefix = re.sub(r"^\s*\d+\s*[.)]\s*", "",
                        line[:fck.start()].strip(" :：,")).strip()
        member = re.search(r"(전\s*부재(?:\s*\([^)]*\))?)", prefix)
        member_type = (re.sub(r"\s+", " ", member.group(1)).strip()
                       if member else prefix)
        location = prefix[:member.start()].strip(" ,:：") if member else prefix
        raw = fck.group(1)
        data["concrete_materials"].append({
            "location": location or None, "member_type": member_type or None,
            "floor_scope": None,
            "fck_mpa": float(raw) if "." in raw else int(raw),
            "slump_mm": None, "aggregate_mm": None,
            "exposure_condition": None,
            "evidence": _cbl_v5_evidence(
                concrete_path, line, pdf_page, drawing_number, drawing_title,
                file_type, method,
            ),
        })

    for line in lines:
        match = re.search(
            r"D\s*(\d+)\s*(이하|이상)\s*[:：]?\s*"
            r"(SD\s*\d+\s*S?)\s*,?\s*FY\s*=\s*(\d+(?:\.\d+)?)\s*MPA",
            line, flags=re.I,
        )
        if not match:
            continue
        diameter = int(match.group(1))
        comparison = match.group(2)
        grade = re.sub(r"\s+", "", match.group(3)).upper()
        raw = match.group(4)
        data["rebar_materials"].append({
            "diameter_min_mm": diameter if comparison == "이상" else None,
            "diameter_max_mm": diameter if comparison == "이하" else None,
            "diameter_rule": f"D{diameter} {comparison}",
            "grade": grade,
            "fy_mpa": float(raw) if "." in raw else int(raw),
            "member_scope": None,
            "material_type": "내진용 철근" if grade.endswith("S") else "일반철근",
            "evidence": _cbl_v5_evidence(
                rebar_path, line, pdf_page, drawing_number, drawing_title,
                file_type, method,
            ),
        })

    for line in lines:
        scope = re.search(r"내진용\s*철근\s*[:：]\s*(.+)", line)
        if scope and "적용" in scope.group(1):
            data["quantity_notes"].append({
                "category": "내진용 철근 적용범위", "text": line,
                "affected_work": scope.group(1).strip(),
                "evidence": _cbl_v5_evidence(
                    rebar_path, line, pdf_page, drawing_number, drawing_title,
                    file_type, method,
                ),
            })
    for line in all_lines:
        if re.search(r"(?:시공이음|끊어치기|보강근|버림콘크리트|무근콘크리트|개구부)", line):
            data["quantity_notes"].append({
                "category": "구조 특기사항", "text": line,
                "affected_work": "기초·터파기·배수",
                "evidence": _cbl_v5_evidence(
                    "특기사항", line, pdf_page,
                    drawing_number, drawing_title, file_type, method,
                ),
            })
    return data


_cbl_v5_original_material_statement = _general_notes_is_material_strength_statement
def _general_notes_is_material_strength_statement(evidence):
    quote = re.sub(r"\s+", "", str((evidence or {}).get("quote") or "")).upper()
    section = re.sub(r"\s+", "", str((evidence or {}).get("section_path") or "")).upper()
    return "구조재료및강도" in (section or quote) and not any(
        marker in quote for marker in ("이음길이표", "정착길이표", "피복두께표")
    )


_cbl_v5_original_classifier = _classify_general_notes_image_pages
def _cbl_v5_classify_general_notes(pdf_bytes, page_numbers, job_id=None):
    decisions = []
    size = max(1, int(GENERAL_NOTES_LOCATOR_BATCH_SIZE))
    for offset in range(0, len(page_numbers), size):
        batch = page_numbers[offset:offset + size]
        decisions.extend(_cbl_v5_original_classifier(
            pdf_bytes, batch, job_id=job_id,
        ) or [])
        material_markers = ("구조재료", "콘크리트", "fck", "mpa", "철근", "sd", "fy")
        if any(
            row.get("is_general_notes") and any(
                marker in str(term).lower()
                for term in (row.get("evidence_terms") or [])
                for marker in material_markers
            )
            for row in decisions
        ):
            _general_notes_log(
                "vision_locator_candidate_found", job_id=job_id,
                scanned_through_page=max(batch),
            )
            break
    return decisions

def _cbl_v5_select_material_page(scan, decisions, selected, mapping):
    scan_by_page = {int(row.get("page")): row for row in (scan or {}).get("pages") or []
                    if row.get("page") is not None}
    candidates = []
    for row in decisions or []:
        if not row.get("is_general_notes") or row.get("page_type") == "drawing_list":
            continue
        terms = " ".join(str(v) for v in (row.get("evidence_terms") or []))
        scan_row = scan_by_page.get(int(row.get("pdf_page") or 0), {})
        haystack = (terms + " " + " ".join(str(v) for v in scan_row.get("reasons") or [])).lower()
        score = sum(5 for marker in ("구조재료", "콘크리트", "fck", "mpa", "철근", "sd", "fy")
                    if marker in haystack)
        candidates.append((score, int(row["pdf_page"]), row))
    candidates.sort(key=lambda item: (-item[0], item[1]))
    for score, page, row in candidates:
        _general_notes_log("material_page_score", page=page, score=score,
                           drawing_number=row.get("drawing_number"),
                           evidence_terms=row.get("evidence_terms") or [])
    page = candidates[0][1] if candidates and candidates[0][0] > 0 else None
    if page is None:
        page = min(selected) if selected else None
    drawing_list_pages = set((scan or {}).get("drawing_list_pages") or [])
    return None if page in drawing_list_pages else page


def _cbl_v5_finish_result(result):
    result = result or _empty_general_notes_result(
        "구조일반사항 내용을 확인하지 못했습니다."
    )
    result["unconfirmed_items"] = [
        item for item in (result.get("unconfirmed_items") or [])
        if item not in ("피복두께", "정착·이음 기준")
    ]
    result["deferred_items"] = [
        "피복두께는 부재별 배근 확인 단계에서 해당 부재 조건표를 적용합니다.",
        "정착·이음 길이는 실제 부재·철근직경·콘크리트강도 확인 후 해당 표 행을 적용합니다.",
    ]
    result["lap_splice_class"] = "B"
    notes = result.setdefault("quantity_notes", [])
    if not any(row.get("source_type") == "user_confirmed"
               and "B급" in str(row.get("text") or "") for row in notes):
        notes.append({
            "category": "이음 정책",
            "text": "전 부재 B급 인장이음 적용",
            "affected_work": "전 부재",
            "source_type": "user_confirmed",
            "provenance": "사용자 확정조건",
            "evidence": None,
        })
    return result


def extract_general_notes(structural_pdf_bytes, page_hints=None, overview=None,
                          job_id=None, timeout_seconds=GENERAL_NOTES_TIMEOUT_SEC,
                          cad_context=None):
    started = time.monotonic()
    total_pages = (int(pdfinfo_from_bytes(structural_pdf_bytes).get("Pages", 0) or 0)
                   if structural_pdf_bytes else 0)
    scan = (_general_notes_page_candidates(
        structural_pdf_bytes, total_pages, page_hints,
    ) if structural_pdf_bytes else {
        "pages": [], "scan_range": [], "selected_pages": [], "text_used": False,
        "image_fallback": False, "drawing_list_pages": [],
        "expected_drawing_numbers": [],
    })
    for row in scan.get("pages") or []:
        _general_notes_log("page_candidate", job_id=job_id, **row)

    vision_pages = []
    if structural_pdf_bytes and total_pages:
        start_page = (max(scan.get("drawing_list_pages") or [0]) + 1
                      if scan.get("drawing_list_pages") else 1)
        end_page = min(total_pages, GENERAL_NOTES_LOCATOR_MAX_PAGE)
        text_by_page = {row["page"]: row for row in scan.get("pages") or []}
        vision_pages = [
            page for page in range(start_page, end_page + 1)
            if page not in set(scan.get("drawing_list_pages") or [])
            and not (text_by_page.get(page) or {}).get("text_available")
        ]
    decisions = (_cbl_v5_classify_general_notes(
        structural_pdf_bytes, vision_pages, job_id=job_id,
    ) if vision_pages else [])
    selected, mapping = _merge_general_notes_page_candidates(scan, decisions)
    page = _cbl_v5_select_material_page(scan, decisions, selected, mapping)
    selected_pages = [page] if isinstance(page, int) else []

    cad_context = [
        row for row in (cad_context or [])
        if str(row.get("text") or "").strip()
    ]
    result = None
    if selected_pages:
        remaining = timeout_seconds - (time.monotonic() - started)
        if remaining <= 0:
            raise TimeoutError("구조일반사항 페이지 렌더링 시간 초과")
        images = _render_pdf_page_range(
            structural_pdf_bytes, page, page, dpi=GENERAL_NOTES_RENDER_DPI,
            timeout=max(10, int(remaining)),
        )
        if images:
            panel = _cbl_v5_crop_overview(images[0])
            _general_notes_log(
                "overview_panel_selected", job_id=job_id, pdf_page=page,
                source_size=list(images[0].size), crop_size=list(panel.size),
                included_drawing_number=None,
                excluded_sections=[
                    "B. 설계도서 일반사항", "C. 철근콘크리트 일반사항",
                ],
            )
            client = get_ai_client()
            if client is None:
                raise ValueError("OPENAI_QUANTITY_API_KEY가 설정되지 않았습니다.")
            response = client.generate(
                contents=[
                    f"[구조 PDF 실제 {page}페이지 · 도면번호는 이미지에서 확인]",
                    image_part(
                        data=image_to_jpeg_bytes(panel, max_size=(1600, 2600)),
                        mime_type="image/jpeg",
                    ),
                ],
                system=GENERAL_NOTES_OVERVIEW_TRANSCRIPTION_PROMPT_V5,
                max_output_tokens=4096,
                effort="low",
            )
            raw = _ai_response_text(response)
            diagnostics = _ai_response_diagnostics(response)
            first_candidate = (diagnostics.get("candidates") or [{}])[0]
            usage = diagnostics.get("usage") or {}
            _general_notes_log(
                "overview_transcription_response", job_id=job_id,
                pdf_page=page,
                finish_reason=first_candidate.get("finish_reason"),
                prompt_token_count=usage.get("prompt_token_count"),
                candidates_token_count=usage.get("candidates_token_count"),
                thoughts_token_count=usage.get("thoughts_token_count"),
                total_token_count=usage.get("total_token_count"),
                raw_length=len(raw),
            )
            cleaned = raw.replace("```json", "").replace("```", "").strip()
            try:
                transcript = json.loads(cleaned)
            except json.JSONDecodeError:
                transcript = _try_repair_truncated_json(cleaned)
            if not isinstance(transcript, dict):
                raise ValueError("구조개요 전사 JSON 파싱 실패")
            source_text = str(transcript.get("source_text") or "").strip()
            actual_number = str(transcript.get("drawing_number") or "").strip() or None
            actual_title = str(transcript.get("drawing_title") or "구조일반사항").strip()
            parsed = _cbl_v5_parse_source(
                source_text, pdf_page=page, drawing_number=actual_number,
                drawing_title=str(
                    actual_title
                ),
            )
            result = _validate_general_notes_result(
                parsed, [page], overview, source_text=source_text,
            )
            if actual_number:
                mapping[actual_number] = page

    fallback_reason = None
    if cad_context and not _general_notes_has_values(result):
        fallback_reason = ("no_pdf_content_candidate" if not selected_pages
                           else "empty_pdf_extraction")
        source_text = "\n".join(str(row.get("text") or "")
                                for row in cad_context)
        primary = cad_context[0]
        cad_drawing_number = re.search(
            r"\b([SA]-\s*\d{3}(?:\s*[~,\-/]\s*\d{3})?)\b",
            str(primary.get("filename") or primary.get("path") or ""), re.I,
        )
        parsed = _cbl_v5_parse_source(
            source_text, pdf_page=None,
            drawing_number=(cad_drawing_number.group(1).replace(" ", "")
                            if cad_drawing_number else "CAD-구조일반사항"),
            drawing_title=str(primary.get("filename") or "구조일반사항"),
            file_type="구조 CAD", method="cad_text",
        )
        result = _validate_general_notes_result(
            parsed, [], overview, source_text=source_text,
        )

    result = _cbl_v5_finish_result(result)
    result["page_candidates"] = scan.get("pages") or []
    result["selected_pages"] = selected_pages
    result["diagnostics"] = {
        "total_pages": total_pages,
        "scan_range": scan.get("scan_range") or [],
        "pdf_text_used": scan.get("text_used", False),
        "image_fallback": bool(vision_pages),
        "drawing_number_page_mapping": mapping,
        "cad_fallback_reason": fallback_reason,
        "material_source_page": page,
        "deferred_drawing_numbers": [],
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }
    _general_notes_log(
        "extraction_complete", job_id=job_id,
        extracted_counts={
            key: len(result.get(key) or []) for key in (
                "concrete_materials", "rebar_materials",
                "cover_requirements", "anchorage_splice_requirements",
                "quantity_notes",
            )
        },
        validation_rejections=result.get("validation_rejections") or [],
        missing_required=result.get("unconfirmed_items") or [],
        conflict_count=len(result.get("conflicts") or []),
        elapsed_seconds=result["diagnostics"]["elapsed_seconds"],
    )
    return result


def _cbl_v5_compact_spec(spec):
    spec = spec or {}
    return {
        "basic_info": {
            key: {
                "value": item.get("value"), "unit": item.get("unit"),
                "scope": item.get("scope"),
            }
            for key, item in (spec.get("basic_info") or {}).items()
            if isinstance(item, dict) and item.get("value") not in (None, "")
        },
        "concrete_materials": [
            {key: row.get(key) for key in (
                "location", "member_type", "floor_scope", "fck_mpa",
            )} for row in spec.get("concrete_materials") or []
        ],
        "rebar_materials": [
            {key: row.get(key) for key in (
                "diameter_min_mm", "diameter_max_mm", "diameter_rule",
                "grade", "fy_mpa", "material_type",
            )} for row in spec.get("rebar_materials") or []
        ],
        "lap_splice_class": spec.get("lap_splice_class") or "B",
        "quantity_policies": [
            {"text": row.get("text"), "source_type": row.get("source_type")}
            for row in spec.get("quantity_notes") or []
            if row.get("source_type") == "user_confirmed"
        ],
    }


_cbl_v5_original_member_batch = _extract_structural_members_one_batch
def _extract_structural_members_one_batch(
    client, dwg_data, image_batch, batch_idx, total_batches,
    page_numbers=None, confirmed_general_spec=None,
):
    compact = (_cbl_v5_compact_spec(confirmed_general_spec)
               if confirmed_general_spec else None)
    return _cbl_v5_original_member_batch(
        client, dwg_data, image_batch, batch_idx, total_batches,
        page_numbers=page_numbers, confirmed_general_spec=compact,
    )


# CBL_DRAWING_COORDINATION_V1
# 구조·건축 PDF의 실제 타이틀블록과 대표 상세를 대조한다. 물량/3D는 만들지 않는다.
DRAWING_COORDINATION_LOCATOR_BATCH = 12
DRAWING_COORDINATION_DETAIL_BATCH = 6
DRAWING_COORDINATION_MAX_DETAIL_PAGES = 54
DRAWING_COORDINATION_IMAGE_PROBE_PAGES = {
    "구조": 48,
    "건축": 72,
}

DRAWING_COORDINATION_LOCATOR_PROMPT = """각 이미지의 타이틀블록을 읽어 JSON만 반환하세요.
{"pages":[{"pdf_page":1,"drawing_number":"S-101","drawing_title":"...",
"drawing_type":"structural_plan|foundation_plan|architectural_plan|elevation|section|
core_plan|core_section|parking_plan|parking_section|ramp|amenity|window_schedule|other",
"building_scope":"101동/102동/주동/지하주차장/공통 또는 null",
"floor_scope":"지하2층/1층/기준층/옥탑층/전체 또는 null",
"confidence":0.0,"evidence_terms":["실제로 보이는 짧은 표기"]}]}
페이지 순서나 파일명으로 도면번호를 추정하지 마세요. 도면목록은 other입니다."""

DRAWING_COORDINATION_DETAIL_PROMPT = """구조·건축 도면의 동·층·레벨·코어·램프·개구부만
실제로 보이는 범위에서 JSON으로 옮기세요. 물량 계산과 3D/매스 생성은 금지합니다.
{"sheets":[{"pdf_page":1,"drawing_number":"A-401","drawing_title":"...",
"building_scope":"101동","floor_scope":"1층",
"levels":[{"label":"1FL","elevation_m":0.0,"floor_height_m":3.2,"quote":"실제 표기"}],
"structural_scope":["벽체","기둥","보","슬래브","기초"],
"cores":[{"type":"엘리베이터|계단","label":"...","location":"...","quote":"..."}],
"openings":[{"type":"창호|출입문|슬래브 오픈구|설비 샤프트|전기 샤프트|배관 샤프트|
PIT|VOID|램프|지하외벽 개구부|내력벽 개구부","label":"...","location":"...",
"floor_scope":"...","width_m":null,"height_m":null,"quote":"실제 표기"}],
"ramps":[{"label":"...","slope":null,"level_from":null,"level_to":null,"quote":"..."}],
"unconfirmed":[],"confidence":0.0}]}
보이지 않는 값은 null로 두고 근거를 만들지 마세요."""


def _drawing_coordination_log(event, **payload):
    logger.info("quantity_drawing_coordination %s", json.dumps(
        {"event": event, **payload}, ensure_ascii=False, sort_keys=True, default=str,
    ))


def _coordination_title_crop(image):
    if not isinstance(image, Image.Image):
        return image
    width, height = image.size
    if width >= height:
        return image.crop((int(width * .60), 0, width, height))
    return image.crop((int(width * .50), int(height * .52), width, height))


def _coordination_json(raw):
    cleaned = str(raw or "").replace("```json", "").replace("```", "").strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return _try_repair_truncated_json(cleaned) or {}


def _coordination_probe_pages(pdf_bytes, discipline, total):
    """텍스트 레이어가 있는 후보와 초기 이미지 구간만 locator에 전달한다.

    도면집 전체를 매 페이지 이미지로 보내면 200페이지 이상에서 시간 제한을
    소진한다. pdftotext는 한 번만 실행하고, 도면번호/도면명 표식이 있는 페이지와
    도면목록 뒤의 초기 이미지 구간을 합쳐 실제 후보를 놓치지 않게 한다.
    """
    limit = min(int(total or 0), int(DRAWING_COORDINATION_IMAGE_PROBE_PAGES.get(
        discipline, 48)))
    pages = set(range(1, limit + 1))
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
            handle.write(pdf_bytes or b"")
            tmp_path = handle.name
        proc = subprocess.run(
            ["pdftotext", "-layout", tmp_path, "-"],
            capture_output=True, timeout=90,
        )
        text = proc.stdout.decode("utf-8", errors="ignore")
        for page, chunk in enumerate(text.split("\f"), 1):
            if page > total:
                break
            if re.search(r"\b[SA]-\s*\d{3}", chunk, re.I) or any(
                marker in chunk for marker in (
                    "도면목록", "도면번호", "구조평면", "기초", "주차장",
                    "평면도", "입면도", "단면도", "코어", "경사로", "창호",
                )
            ):
                pages.add(page)
    except Exception:
        pass
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    selected = sorted(page for page in pages if 1 <= page <= total)
    return selected, limit


def _locate_coordination_pages(pdf_bytes, discipline, job_id=None):
    total = int((pdfinfo_from_bytes(pdf_bytes) or {}).get("Pages", 0) or 0)
    client = get_ai_client()
    if not client:
        raise ValueError("OPENAI_QUANTITY_API_KEY가 설정되지 않았습니다.")
    rows = {}
    probe_pages, probe_limit = _coordination_probe_pages(pdf_bytes, discipline, total)
    _drawing_coordination_log(
        "locator_probe", job_id=job_id, discipline=discipline,
        total_pages=total, probe_limit=probe_limit,
        probe_page_count=len(probe_pages), probe_pages=probe_pages,
    )
    for offset in range(0, len(probe_pages), DRAWING_COORDINATION_LOCATOR_BATCH):
        requested = probe_pages[offset:offset + DRAWING_COORDINATION_LOCATOR_BATCH]
        contents, rendered = [f"분야={discipline}, PDF 페이지={requested}"], []
        for page in requested:
            images = _render_pdf_page_range(pdf_bytes, page, page, dpi=90, timeout=25)
            if not images:
                continue
            rendered.append(page)
            contents.extend([
                f"[PDF 실제 {page}페이지]",
                image_part(data=image_to_jpeg_bytes(
                    _coordination_title_crop(images[0]), max_size=(850, 1200),
                ), mime_type="image/jpeg"),
            ])
        if not rendered:
            continue
        response = client.generate(
            contents=contents,
            system=DRAWING_COORDINATION_LOCATOR_PROMPT,
            max_output_tokens=4096,
            effort="low",
        )
        parsed = _coordination_json(_ai_response_text(response))
        items = parsed.get("pages") if isinstance(parsed, dict) else parsed
        for item in items or []:
            if not isinstance(item, dict):
                continue
            try:
                page = int(item.get("pdf_page"))
            except (TypeError, ValueError):
                continue
            if page in rendered:
                rows[page] = item
        diagnostics = _ai_response_diagnostics(response)
        _drawing_coordination_log(
            "locator_batch", job_id=job_id, discipline=discipline,
            requested_pages=rendered,
            parsed_pages=sorted(page for page in rows if page in rendered),
            finish_reason=((diagnostics.get("candidates") or [{}])[0]).get("finish_reason"),
            usage=diagnostics.get("usage_metadata"),
        )
    return [rows[page] for page in sorted(rows)], total


def _coordination_target_pages(locator_rows):
    wanted = {
        "structural_plan", "foundation_plan", "architectural_plan", "elevation",
        "section", "core_plan", "core_section", "parking_plan",
        "parking_section", "ramp", "amenity", "window_schedule",
    }
    groups = {}
    for row in locator_rows:
        kind = str(row.get("drawing_type") or "other")
        if kind in wanted:
            groups.setdefault(kind, []).append(int(row["pdf_page"]))
    # 각 도면 종류를 먼저 한 장씩 포함한 뒤 남은 상한을 채운다.  단순히
    # locator 응답 순서로 자르면 앞쪽 평면도만 남고 램프/단면/창호표가
    # 조용히 누락될 수 있다.
    normalized = {kind: sorted(set(pages)) for kind, pages in groups.items()}
    # 각 종류의 첫/마지막 도면은 범위 확인에 중요하므로 상한 안에 우선 예약한다.
    tails = {kind: pages[-1] for kind, pages in normalized.items() if pages}
    selected = []
    selection_limit = max(0, DRAWING_COORDINATION_MAX_DETAIL_PAGES - len(tails))
    index = 0
    kinds = list(normalized)
    while kinds and len(selected) < selection_limit:
        next_kinds = []
        for kind in kinds:
            pages = normalized[kind]
            usable = pages[:-1] if len(pages) > 1 else pages
            if index < len(usable):
                selected.append(usable[index])
            if index + 1 < len(usable):
                next_kinds.append(kind)
            if len(selected) >= selection_limit:
                break
        kinds = next_kinds
        index += 1
    selected.extend(tails.values())
    return sorted(set(selected))[:DRAWING_COORDINATION_MAX_DETAIL_PAGES]


def _extract_coordination_details(pdf_bytes, discipline, locator_rows, job_id=None):
    client = get_ai_client()
    selected = _coordination_target_pages(locator_rows)
    locator = {int(row["pdf_page"]): row for row in locator_rows}
    details = {}
    empty_pages = []
    for offset in range(0, len(selected), DRAWING_COORDINATION_DETAIL_BATCH):
        batch = selected[offset:offset + DRAWING_COORDINATION_DETAIL_BATCH]
        contents, rendered = [
            "locator=" + json.dumps([locator[p] for p in batch], ensure_ascii=False),
        ], []
        for page in batch:
            images = _render_pdf_page_range(pdf_bytes, page, page, dpi=150, timeout=30)
            if not images:
                continue
            rendered.append(page)
            contents.extend([
                f"[PDF 실제 {page}페이지]",
                image_part(data=image_to_jpeg_bytes(
                    images[0], max_size=(1800, 1800),
                ), mime_type="image/jpeg"),
            ])
        if not rendered:
            continue
        response = client.generate(
            contents=contents,
            system=DRAWING_COORDINATION_DETAIL_PROMPT,
            max_output_tokens=8192,
            effort="low",
        )
        parsed = _coordination_json(_ai_response_text(response))
        for item in (parsed.get("sheets") if isinstance(parsed, dict) else []) or []:
            if not isinstance(item, dict):
                continue
            try:
                page = int(item.get("pdf_page"))
            except (TypeError, ValueError):
                continue
            if page not in rendered:
                continue
            source = locator.get(page) or {}
            item["drawing_number"] = item.get("drawing_number") or source.get("drawing_number")
            item["drawing_title"] = item.get("drawing_title") or source.get("drawing_title")
            item["discipline"] = discipline
            details[page] = item
        _drawing_coordination_log(
            "detail_batch", job_id=job_id, discipline=discipline,
            pages=rendered, extracted_pages=sorted(
                page for page in details if page in rendered
            ),
        )
        empty_pages.extend(page for page in rendered if page not in details)

    # 여러 장을 한 번에 보낸 응답이 일부 페이지를 생략할 수 있으므로,
    # 해당 페이지에 한해서만 1회 단일 페이지 재시도를 한다. 다른 도면을
    # 다시 호출하지 않으며, 추출 실패를 확인된 값으로 승격하지 않는다.
    for page in empty_pages:
        source = locator.get(page) or {}
        images = _render_pdf_page_range(pdf_bytes, page, page, dpi=150, timeout=30)
        if not images:
            continue
        try:
            response = client.generate(
                contents=[
                    "이 한 장의 도면에서 실제로 보이는 레벨, 구조범위, 코어, 개구부, 램프만 JSON으로 추출하세요.",
                    "locator=" + json.dumps(source, ensure_ascii=False),
                    f"[PDF 실제 {page}페이지]",
                    image_part(data=image_to_jpeg_bytes(
                        images[0], max_size=(1800, 1800),
                    ), mime_type="image/jpeg"),
                ],
                system=DRAWING_COORDINATION_DETAIL_PROMPT,
                max_output_tokens=4096,
                effort="low",
            )
            parsed = _coordination_json(_ai_response_text(response))
            candidates = (parsed.get("sheets") if isinstance(parsed, dict) else []) or []
            for item in candidates:
                if not isinstance(item, dict):
                    continue
                try:
                    item_page = int(item.get("pdf_page"))
                except (TypeError, ValueError):
                    continue
                if item_page != page:
                    continue
                item["drawing_number"] = item.get("drawing_number") or source.get("drawing_number")
                item["drawing_title"] = item.get("drawing_title") or source.get("drawing_title")
                item["discipline"] = discipline
                details[page] = item
                break
            _drawing_coordination_log(
                "detail_retry", job_id=job_id, discipline=discipline,
                page=page, extracted=page in details,
                finish_reason=((_ai_response_diagnostics(response).get("candidates") or [{}])[0]).get("finish_reason"),
            )
        except Exception as exc:
            _drawing_coordination_log(
                "detail_retry_failed", job_id=job_id, discipline=discipline,
                page=page, error=str(exc)[:240],
            )
    return [details[p] for p in sorted(details)], selected


def _coordination_cross_check(structural_sheets, architectural_sheets):
    conflicts, unconfirmed, values = [], [], {}
    for sheet in structural_sheets + architectural_sheets:
        scope = (sheet.get("building_scope"), sheet.get("floor_scope"))
        for level in sheet.get("levels") or []:
            if level.get("elevation_m") is None:
                continue
            values.setdefault((scope, level.get("label")), []).append({
                "value": level.get("elevation_m"), "discipline": sheet.get("discipline"),
                "page": sheet.get("pdf_page"), "drawing_number": sheet.get("drawing_number"),
                "quote": level.get("quote"),
            })
        if not all(scope):
            unconfirmed.append({
                "pdf_page": sheet.get("pdf_page"),
                "drawing_number": sheet.get("drawing_number"),
                "reason": "동 또는 적용 층 확인 불가",
            })
    for key, evidence in values.items():
        if len({str(row["value"]) for row in evidence}) > 1:
            conflicts.append({
                "type": "도면 간 레벨 충돌", "building_floor": key[0],
                "level": key[1], "evidence": evidence,
            })
    return conflicts, unconfirmed


def extract_drawing_coordination(structural_pdf_bytes, architectural_pdf_bytes,
                                 *, structural_cad_bytes=None,
                                 architectural_cad_bytes=None, job_id=None):
    started = time.monotonic()
    struct_map, struct_total = _locate_coordination_pages(
        structural_pdf_bytes, "구조", job_id,
    )
    arch_map, arch_total = _locate_coordination_pages(
        architectural_pdf_bytes, "건축", job_id,
    )
    struct_sheets, struct_selected = _extract_coordination_details(
        structural_pdf_bytes, "구조", struct_map, job_id,
    )
    arch_sheets, arch_selected = _extract_coordination_details(
        architectural_pdf_bytes, "건축", arch_map, job_id,
    )
    conflicts, unconfirmed = _coordination_cross_check(struct_sheets, arch_sheets)
    cad_diagnostics = {}
    for label, cad_bytes in (("structural", structural_cad_bytes),
                             ("architectural", architectural_cad_bytes)):
        if not cad_bytes:
            cad_diagnostics[label] = {"provided": False, "parsed": 0}
            continue
        try:
            parsed_cad = parse_dwg_from_zip(cad_bytes, background=True)
            cad_diagnostics[label] = {
                "provided": True,
                "parsed": sum(1 for value in parsed_cad.values() if "error" not in value),
                "errors": {key: value.get("error") for key, value in parsed_cad.items()
                           if isinstance(value, dict) and value.get("error")},
                "paths": list(parsed_cad),
            }
        except Exception as exc:
            cad_diagnostics[label] = {
                "provided": True, "parsed": 0,
                "errors": {"inventory": str(exc)[:240]}, "paths": [],
            }
    result = {
        "page_maps": {"structural": struct_map, "architectural": arch_map},
        "selected_pages": {
            "structural": struct_selected, "architectural": arch_selected,
        },
        "structural_sheets": struct_sheets,
        "architectural_sheets": arch_sheets,
        "conflicts": conflicts, "unconfirmed_items": unconfirmed,
        "diagnostics": {
            "structural_total_pages": struct_total,
            "architectural_total_pages": arch_total,
            "elapsed_seconds": round(time.monotonic() - started, 3),
            "quantities_generated": False, "geometry_generated": False,
            "cad_diagnostics": cad_diagnostics,
        },
    }
    _drawing_coordination_log(
        "complete", job_id=job_id, structural_map_count=len(struct_map),
        architectural_map_count=len(arch_map),
        structural_detail_count=len(struct_sheets),
        architectural_detail_count=len(arch_sheets),
        conflict_count=len(conflicts), unconfirmed_count=len(unconfirmed),
        elapsed_seconds=result["diagnostics"]["elapsed_seconds"],
    )
    return result


def _run_drawing_coordination_job(job_id, review_id, structural_bytes,
                                  architectural_bytes, structural_cad_bytes=None,
                                  architectural_cad_bytes=None):
    try:
        _progress_set(job_id, "drawing_coordination", 0, 1,
                      "구조평면도와 건축 평·입·단면도를 대조하고 있어요...",
                      stage_index=1, total_stages=1)
        result = extract_drawing_coordination(
            structural_bytes, architectural_bytes,
            structural_cad_bytes=structural_cad_bytes,
            architectural_cad_bytes=architectural_cad_bytes,
            job_id=job_id,
        )
        _review_update(review_id, drawing_coordination=result)
        _review_reset_confirmations_from(review_id, "drawing_coordination")
        _result_set(job_id, {"ok": True, "results": {"drawing_coordination": result}})
    except Exception as exc:
        _result_set(job_id, {"ok": False, "error":
                    f"구조·건축 도면 대조 중 오류가 발생했습니다: {str(exc)[:300]}"})
    finally:
        _progress_clear(job_id)


@require_POST
@_admin_only_json
def api_quantity_drawing_coordination_check(request):
    job_id, review_id = request.POST.get("job_id"), request.POST.get("review_id")
    if not job_id or not review_id:
        return JsonResponse({"error": "job_id와 review_id가 필요합니다."}, status=400)
    rec, err = _review_require_stage(review_id, "general_spec_confirmed", "구조일반사항")
    if err:
        return err
    if rec.get("_user_id") != str(request.user.pk):
        return JsonResponse({"error": "다른 사용자의 확인 세션입니다."}, status=403)
    structural_files = request.FILES.getlist("structural_pdf")
    architectural_files = request.FILES.getlist("architectural_pdf")
    if not structural_files or not architectural_files:
        return JsonResponse({"error": "구조 PDF와 건축 PDF가 모두 필요합니다."}, status=400)
    structural_bytes, _ = _merge_uploaded_pdfs(structural_files)
    architectural_bytes, _ = _merge_uploaded_pdfs(architectural_files)
    structural_cad_files = request.FILES.getlist("structural_cad")
    architectural_cad_files = request.FILES.getlist("architectural_cad")
    structural_cad_bytes, _, _ = _merge_uploaded_cad_sets(structural_cad_files)
    architectural_cad_bytes, _, _ = _merge_uploaded_cad_sets(architectural_cad_files)
    hashes = _review_file_hashes(
        structural_pdf_bytes=structural_bytes,
        architectural_pdf_bytes=architectural_bytes,
        structural_zip_bytes=structural_cad_bytes,
        architectural_zip_bytes=architectural_cad_bytes,
    )
    if not _matching_uploaded_files(rec, hashes):
        return JsonResponse({"error":
            "업로드 파일이 바뀌었습니다. 프로젝트 개요부터 다시 확인해 주세요."}, status=409)
    _progress_set(job_id, "queued", 0, 1, "대기열에 등록됨",
                  stage_index=1, total_stages=1)
    threading.Thread(
        target=_run_drawing_coordination_job,
        args=(job_id, review_id, structural_bytes, architectural_bytes,
              structural_cad_bytes, architectural_cad_bytes),
        daemon=True,
    ).start()
    return JsonResponse({"accepted": True, "job_id": job_id})
