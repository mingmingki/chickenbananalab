"""
AI건설 구인구직 — job_views.py
전체 화면 단계식 구직자 영상 면접 + GPT 분석 결과표(core/gpt_ai.py)

필요 패키지:
    pip install openai reportlab
"""

import io
import json
import logging
import os
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from . import gpt_ai, job_questions
from .models import JobInterviewAttempt

logger = logging.getLogger(__name__)

# 2026-12-08 사용자 요청("지피티로"): 면접 받아쓰기·결과표 분석도 블로그와 같은 GPT 설정
# (core/gpt_ai.py, OPENAI_BLOG_API_KEY)을 쓴다. 예전에는 서버에 없는 OPENAI_API_KEY를 찾아
# 운영에서 늘 "AI 면접은 지금 준비 중"이었다. 호출은 AI 사용량 표에 남는다.
INTERVIEW_MODEL = os.environ.get("OPENAI_BLOG_INTERVIEW_MODEL", "").strip() or gpt_ai.TEXT_MODEL
NOT_READY_MESSAGE = "AI 면접을 지금 쓸 수 없습니다(GPT 설정 필요)."


def interview_analysis_available():
    """면접 입구에서 받아쓰기·분석을 쓸 수 있는지 확인합니다."""
    return gpt_ai.is_configured()


# ─────────────────────────────────────────────
#  경력 / 직무 / 실무 질문 데이터
# ─────────────────────────────────────────────
CAREER_LEVELS = {
    "신입": {"label": "신입 (0~2년)", "years": "0~2년"},
    "중견": {"label": "중견 (3~7년)", "years": "3~7년"},
    "시니어": {"label": "시니어 (8년+)", "years": "8년 이상"},
}

JOB_FIELDS = {
    "공사": "공사",
    "공무": "공무",
    "견적/예산": "견적/예산",
    "BIM": "설계·BIM",
}

# 면접 한 번에 쓸 수 있는 AI 호출: 문항마다 세 번까지 받아쓰기(실패 뒤 재시도 포함), 분석 다섯 번
TRANSCRIBE_PER_QUESTION = 3
ANALYZE_PER_ATTEMPT = 5


def normalize_job_field(field):
    """현재 직무 4종과 이전 견적/예산 값을 같은 내부 키로 정규화합니다."""
    value = str(field or "").strip()
    if "공무" in value or "계약" in value:
        return "공무"
    if "공사" in value or "현장" in value:
        return "공사"
    if any(keyword in value for keyword in ("견적", "예산", "수량", "원가")):
        return "견적/예산"
    if "BIM" in value.upper() or "설계" in value or "자동화" in value:
        return "BIM"
    return "공사"


# OpenAI 분석 시스템 프롬프트
# CBL_AI_JOB_AI_PDF_REPORT_V1
ANALYSIS_SYSTEM_PROMPT = """당신은 건축·건설 시공, 공무, 견적·예산, 설계·BIM 채용을 평가하는 전문 면접관입니다.
지원자의 경력단계와 지원 직무를 기준으로 오직 제공된 전사 답변의 내용만 평가하세요.

평가기준:
- 전문지식: 공법, 도면, 계약, 원가, BIM 등 직무 지식의 정확성
- 실무대응력: 현장 절차, 보고, 협의, 기록, 후속조치의 구체성
- 문제해결력: 원인분석, 대안비교, 리스크 통제의 논리성
- 의사소통: 답변의 구조, 명료성, 근거 제시 수준
- 성장가능성: 경력단계 대비 학습 태도와 역할 확장 가능성

질문 유형별로 보는 점:
- 자기소개, 지원동기·인성: 직무와의 연결, 진정성 있는 근거, 조직 적응 태도
- 직무 지식: 개념과 절차의 정확성
- 상황 대처: 우선순위, 보고·협의, 후속조치까지 이어지는 판단
- 경험: 상황, 과제, 본인의 행동, 결과가 구체적인지

각 점수는 1~5점입니다. 답변에 근거가 없으면 추측하지 말고 낮게 평가하며, 외모·목소리·성별·나이·억양 등 직무와 무관한 특성은 평가하지 마세요.
강점과 개선사항은 답변에서 확인되는 구체적인 근거를 포함하세요."""

INTERVIEW_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "object",
            "properties": {
                "expertise": {"type": "integer", "minimum": 1, "maximum": 5},
                "field_response": {"type": "integer", "minimum": 1, "maximum": 5},
                "problem_solving": {"type": "integer", "minimum": 1, "maximum": 5},
                "communication": {"type": "integer", "minimum": 1, "maximum": 5},
                "growth_potential": {"type": "integer", "minimum": 1, "maximum": 5},
            },
            "required": ["expertise", "field_response", "problem_solving", "communication", "growth_potential"],
            "additionalProperties": False,
        },
        "summary": {"type": "string"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "improvements": {"type": "array", "items": {"type": "string"}},
        "recommendation": {"type": "string"},
        "fit_jobs": {"type": "array", "items": {"type": "string"}},
        "question_feedback": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "q_index": {"type": "integer"},
                    "score": {"type": "integer", "minimum": 1, "maximum": 5},
                    "feedback": {"type": "string"},
                },
                "required": ["q_index", "score", "feedback"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["scores", "summary", "strengths", "improvements", "recommendation", "fit_jobs", "question_feedback"],
    "additionalProperties": False,
}


def _score_grade(scores):
    keys = ("expertise", "field_response", "problem_solving", "communication", "growth_potential")
    cleaned = {}
    for key in keys:
        try:
            cleaned[key] = min(5, max(1, int(scores.get(key, 1))))
        except (TypeError, ValueError):
            cleaned[key] = 1
    overall = round(sum(cleaned.values()) / 25 * 100)
    grade = "S" if overall >= 90 else "A" if overall >= 80 else "B" if overall >= 70 else "C" if overall >= 60 else "D"
    return cleaned, overall, grade


# ─────────────────────────────────────────────
#  뷰: 메인 페이지
# ─────────────────────────────────────────────
def job_main(request):
    """AI건설 구인구직 소개 페이지. AI 수량산출 자동화 소개와 같은 틀이다."""
    start_url = reverse("job_start")
    return render(request, "core/job_intro.html", {
        "start_url": start_url,
        "google_login_url": reverse("google_login") + "?" + urlencode({"next": start_url}),
        "daily_limit": settings.JOB_INTERVIEW_DAILY_LIMIT,
    })


def remaining_today(user):
    """오늘 더 볼 수 있는 면접 횟수. 관리자 계정은 제한이 없다(None)."""
    if user.is_staff:
        return None
    midnight = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    used = JobInterviewAttempt.objects.filter(user=user, used_at__gte=midnight).count()
    return max(0, settings.JOB_INTERVIEW_DAILY_LIMIT - used)


@login_required
def job_start(request):
    """AI 영상 면접 화면. 유료 AI를 쓰므로 로그인한 회원만 들어온다."""
    ready = interview_analysis_available()
    remaining = remaining_today(request.user)
    return render(request, "core/job_start.html", {
        "job_interview_ready": ready,
        "can_start": ready and remaining != 0,
        "job_modes": job_questions.MODES,
        "remaining": remaining,
        "daily_limit": settings.JOB_INTERVIEW_DAILY_LIMIT,
    })


def _error(message, status):
    return JsonResponse({"ok": False, "error": message}, status=status)


def _limit_error():
    return _error(f"오늘 볼 수 있는 면접 {settings.JOB_INTERVIEW_DAILY_LIMIT}번을 모두 봤어요. 내일 다시 이용해 주세요.", 429)


LOGIN_MESSAGE = "로그인이 풀렸어요. 다시 로그인한 뒤 이용해 주세요."
NO_ATTEMPT_MESSAGE = "진행 중인 면접을 찾지 못했어요. 다른 창에서 새 면접을 시작했다면 그 창에서 이어 주세요."
RETRY_LIMIT_MESSAGE = "이 면접에서 다시 시도할 수 있는 횟수를 넘었어요. 새 면접으로 진행해 주세요."


def _current_attempt(request, attempt_id):
    """지금 이 브라우저에서 진행 중인 면접만 돌려준다."""
    try:
        attempt_id = int(attempt_id)
    except (TypeError, ValueError):
        return None
    if request.session.get("job_attempt") != attempt_id:
        return None
    return JobInterviewAttempt.objects.filter(pk=attempt_id, user=request.user).first()


# ─────────────────────────────────────────────
#  API: 면접 시작 — 질문 출제
# ─────────────────────────────────────────────
@require_POST
def api_get_questions(request):
    """
    경력·직무·진행 방식을 받아 유형별 질문 다섯 개를 낸다.
    Body: { "career": "중견", "field": "공무", "mode": "practice" }
    """
    if not request.user.is_authenticated:
        return _error(LOGIN_MESSAGE, 401)
    try:
        body = json.loads(request.body)
        career = str(body.get("career", ""))
        field = body.get("field", "")
        mode = body.get("mode", "")
    except (json.JSONDecodeError, AttributeError):
        return _error("잘못된 요청입니다.", 400)
    if not interview_analysis_available():
        return _error(NOT_READY_MESSAGE, 503)
    if remaining_today(request.user) == 0:
        return _limit_error()

    career_key = next((key for key in CAREER_LEVELS if key in career), "중견")
    field_key = normalize_job_field(field)
    mode_key = mode if mode in job_questions.MODES else "practice"
    last = JobInterviewAttempt.objects.filter(user=request.user)[:3]
    recent = [item["question"] for attempt in last for item in attempt.questions]
    questions = job_questions.pick(field_key, career_key, recent=recent)
    attempt = JobInterviewAttempt.objects.create(
        user=request.user, career=career_key, field=field_key, mode=mode_key, questions=questions,
    )
    request.session["job_attempt"] = attempt.pk
    request.session["job_answers"] = []
    request.session.pop("job_result", None)

    return JsonResponse({
        "ok": True,
        "attempt": attempt.pk,
        "questions": [{**item, **job_questions.KINDS[item["kind"]]} for item in questions],
    })


# ─────────────────────────────────────────────
#  API: 질문별 영상/음성 답변 전사
# ─────────────────────────────────────────────
def _reserve_transcription(attempt):
    """받아쓰기 한 번을 잡아 둔다. 첫 번째면 오늘의 면접 횟수로 센다. 안 되면 오류 응답을 돌려준다."""
    row = JobInterviewAttempt.objects.filter(pk=attempt.pk)
    if attempt.used_at is None:
        if remaining_today(attempt.user) == 0:
            return _limit_error()
        row.update(used_at=timezone.now())
    limit = len(attempt.questions) * TRANSCRIBE_PER_QUESTION
    if not row.filter(transcribe_count__lt=limit).update(transcribe_count=F("transcribe_count") + 1):
        return _error(RETRY_LIMIT_MESSAGE, 429)
    return None


@require_POST
def api_transcribe_answer(request):
    if not request.user.is_authenticated:
        return _error(LOGIN_MESSAGE, 401)
    attempt = _current_attempt(request, request.POST.get("attempt"))
    if attempt is None:
        return _error(NO_ATTEMPT_MESSAGE, 409)
    try:
        q_index = int(request.POST.get("q_index", ""))
        item = attempt.questions[q_index] if q_index >= 0 else None
    except (ValueError, IndexError):
        item = None
    if item is None:
        return _error("질문 번호가 올바르지 않습니다.", 400)
    try:
        duration = max(0, int(float(request.POST.get("duration", 0))))
    except (ValueError, OverflowError):
        duration = 0

    media = request.FILES.get("media")
    if media is None:
        return JsonResponse({"ok": False, "error": "전사할 음성 파일이 없습니다."}, status=400)

    if media.size <= 0:
        return JsonResponse({"ok": False, "error": "빈 음성 파일입니다."}, status=400)
    if media.size > 25 * 1024 * 1024:
        return JsonResponse({"ok": False, "error": "질문별 음성 파일은 25MB 이하여야 합니다."}, status=413)

    allowed_ext = {".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".wav", ".webm"}
    original_name = Path(media.name or "answer.webm").name
    suffix = Path(original_name).suffix.lower()
    if suffix not in allowed_ext:
        content_type = (media.content_type or "").lower()
        suffix = ".mp4" if "mp4" in content_type else ".webm"
        original_name = f"answer{suffix}"

    if not interview_analysis_available():
        return _error(NOT_READY_MESSAGE, 503)
    refused = _reserve_transcription(attempt)
    if refused is not None:
        return refused

    try:
        transcript = gpt_ai.transcribe(
            (original_name, media.read(), media.content_type or "application/octet-stream"),
            prompt="건축·건설 면접입니다. 철근콘크리트, 거푸집, 기성, 설계변경, 실행예산, 수량산출, Revit, Navisworks, Dynamo, BIM 용어를 정확히 전사하세요.",
        )
        if not transcript:
            transcript = "(음성 답변을 인식하지 못했습니다.)"
    except Exception:
        logger.exception("AI 면접 음성 전사 실패")
        return JsonResponse({"ok": False, "error": "음성 전사에 실패했습니다. 잠시 뒤 다시 시도해 주세요."}, status=502)

    answer = {
        "q_index": q_index,
        "kind": job_questions.KINDS[item["kind"]]["label"],
        "question": item["question"],
        "answer": transcript[:12000],
        "duration": duration,
    }
    answers = [a for a in request.session.get("job_answers", []) if a["q_index"] != q_index]
    request.session["job_answers"] = sorted(answers + [answer], key=lambda a: a["q_index"])

    return JsonResponse({"ok": True, "answer": answer})


# ─────────────────────────────────────────────
#  API: GPT 면접 분석
# ─────────────────────────────────────────────
@require_POST
def api_analyze_interview(request):
    """이 면접에서 받아쓴 답변을 직무·경력 기준으로 구조화 분석합니다."""
    if not request.user.is_authenticated:
        return _error(LOGIN_MESSAGE, 401)
    try:
        body = json.loads(request.body)
    except (json.JSONDecodeError, AttributeError):
        return JsonResponse({"ok": False, "error": "잘못된 요청입니다."}, status=400)

    if not isinstance(body, dict):
        return _error("잘못된 요청입니다.", 400)
    attempt = _current_attempt(request, body.get("attempt"))
    if attempt is None:
        return _error(NO_ATTEMPT_MESSAGE, 409)

    profile = body.get("profile", {}) if isinstance(body.get("profile", {}), dict) else {}
    # 브라우저가 보낸 글이 아니라 서버가 받아쓴 답변만 평가한다.
    answers = request.session.get("job_answers", [])
    if not answers:
        return _error("분석할 면접 답변이 없습니다.", 400)

    career_key, field = attempt.career, attempt.field
    clean_profile = {
        "name": str(profile.get("name", "미입력"))[:100],
        "region": str(profile.get("region", "미입력"))[:100],
        "career": career_key,
        "field": field,
    }

    qa_parts = []
    for answer in answers:
        qa_parts.append(
            f"질문 {answer['q_index'] + 1} [{answer['kind']}]: {answer['question']}\n"
            f"전사 답변: {answer['answer'] or '(답변 없음)'}\n"
            f"답변 시간: {answer['duration']}초"
        )

    user_prompt = (
        f"지원 경력단계: {CAREER_LEVELS[career_key]['label']}\n"
        f"지원 직무: {JOB_FIELDS.get(field, field)}\n"
        f"답변한 문항: 전체 {len(attempt.questions)}문항 중 {len(answers)}문항\n\n"
        + "\n\n".join(qa_parts)
        + "\n\n각 질문별 피드백의 q_index는 위 질문 번호에서 1을 뺀 값으로 작성하세요. "
          "전사가 불명확하거나 답변이 없으면 그 한계를 평가에 명시하세요."
    )

    if not interview_analysis_available():
        return _error(NOT_READY_MESSAGE, 503)
    reserved = JobInterviewAttempt.objects.filter(
        pk=attempt.pk, analyze_count__lt=ANALYZE_PER_ATTEMPT,
    ).update(analyze_count=F("analyze_count") + 1)
    if not reserved:
        return _error(RETRY_LIMIT_MESSAGE, 429)

    try:
        raw = gpt_ai.generate_structured(
            [
                {"role": "system", "content": ANALYSIS_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            schema=INTERVIEW_RESULT_SCHEMA,
            name="construction_interview_report",
            model=INTERVIEW_MODEL,
            max_output_tokens=2400,
        )
        if not raw:
            raise ValueError("GPT 응답에 분석 본문이 없습니다.")
        result = json.loads(raw)
        scores, overall_score, grade = _score_grade(result.get("scores", {}))
        result["scores"] = scores
        result["overall_score"] = overall_score
        result["grade"] = grade
    except Exception:
        logger.exception("AI 면접 구조화 분석 실패")
        return JsonResponse({"ok": False, "error": "AI 면접 분석에 실패했습니다. 잠시 뒤 다시 시도해 주세요."}, status=502)

    request.session["job_result"] = result
    request.session["job_profile"] = clean_profile

    return JsonResponse({"ok": True, "result": result, "remaining": remaining_today(request.user)})


# ─────────────────────────────────────────────
#  API: PDF 보고서 다운로드
# ─────────────────────────────────────────────
def api_download_report(request):
    """
    분석 결과를 PDF로 다운로드
    GET 요청, 세션에서 결과 불러옴
    """
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable
        )
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from xml.sax.saxutils import escape as xml_escape
    except ImportError:
        return HttpResponse("reportlab 패키지가 설치되지 않았습니다. pip install reportlab", status=500)

    result = request.session.get("job_result", {})
    profile = request.session.get("job_profile", {})
    answers = request.session.get("job_answers", [])

    if not result:
        return HttpResponse("분석 결과가 없습니다. 먼저 면접을 진행해 주세요.", status=404)

    # macOS·Linux 한글 폰트를 찾고, 없으면 ReportLab 내장 한국어 CID 폰트를 사용합니다.
    font_name = "CBLKorean"
    font_candidates = [
        getattr(settings, "CBL_PDF_FONT_PATH", ""),
        os.path.expanduser("~/Library/Fonts/NanumGothic.ttf"),
        "/Library/Fonts/NanumGothic.ttf",
        "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    ]
    registered = False
    for font_path in font_candidates:
        if font_path and os.path.isfile(font_path):
            try:
                pdfmetrics.registerFont(TTFont(font_name, font_path))
                registered = True
                break
            except Exception:
                continue
    if not registered:
        pdfmetrics.registerFont(UnicodeCIDFont("HYSMyeongJo-Medium"))
        font_name = "HYSMyeongJo-Medium"

    def safe_text(value):
        return xml_escape(str(value if value is not None else ""))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=20*mm, rightMargin=20*mm,
        topMargin=20*mm, bottomMargin=20*mm,
    )

    CB_NAVY   = colors.HexColor("#073A5B")
    CB_YELLOW = colors.HexColor("#F9C20A")
    CB_GREEN  = colors.HexColor("#41a86b")
    CB_LIGHT  = colors.HexColor("#f0faf4")
    CB_GRAY   = colors.HexColor("#f8faf9")

    styles = getSampleStyleSheet()

    def style(name, **kw):
        kw.setdefault("fontName", font_name)
        return ParagraphStyle(name, **kw)

    s_title    = style("title",    fontSize=18, textColor=CB_NAVY,  spaceAfter=4,  leading=24, fontName=font_name)
    s_subtitle = style("sub",      fontSize=11, textColor=colors.HexColor("#69736d"), spaceAfter=12, leading=16)
    s_h2       = style("h2",       fontSize=13, textColor=CB_NAVY,  spaceAfter=6,  leading=18, fontName=font_name)
    s_body     = style("body",     fontSize=10, textColor=colors.HexColor("#151a17"), spaceAfter=4, leading=15)
    s_muted    = style("muted",    fontSize=9,  textColor=colors.HexColor("#69736d"), spaceAfter=3, leading=13)
    s_green    = style("green",    fontSize=10, textColor=CB_GREEN, fontName=font_name)
    s_bullet   = style("bullet",   fontSize=10, textColor=colors.HexColor("#151a17"), leftIndent=12, leading=15)

    story = []

    # ── 제목 ──
    story.append(Paragraph("AI 면접 분석 보고서", s_title))
    story.append(Paragraph(
        f"ABCHICKEND · 건설 AI 구인구직 · {datetime.now().strftime('%Y년 %m월 %d일')}",
        s_subtitle
    ))
    story.append(HRFlowable(width="100%", thickness=1.5, color=CB_NAVY, spaceAfter=12))

    # ── 프로필 ──
    story.append(Paragraph("지원자 프로필", s_h2))
    field_key = normalize_job_field(profile.get("field", "공사"))
    profile_data = [
        ["이름", profile.get("name", "미입력"),   "경력", profile.get("career", "미입력")],
        ["직무", JOB_FIELDS.get(field_key, field_key), "희망지역", profile.get("region", "미입력")],
    ]
    profile_table = Table(profile_data, colWidths=[25*mm, 55*mm, 25*mm, 55*mm])
    profile_table.setStyle(TableStyle([
        ("FONTNAME",    (0,0),(-1,-1), font_name),
        ("FONTSIZE",    (0,0),(-1,-1), 10),
        ("TEXTCOLOR",   (0,0),(0,-1),  CB_NAVY),
        ("TEXTCOLOR",   (2,0),(2,-1),  CB_NAVY),
        ("FONTNAME",    (0,0),(0,-1),  font_name),
        ("FONTNAME",    (2,0),(2,-1),  font_name),
        ("BACKGROUND",  (0,0),(0,-1),  CB_GRAY),
        ("BACKGROUND",  (2,0),(2,-1),  CB_GRAY),
        ("GRID",        (0,0),(-1,-1), 0.5, colors.HexColor("#dfe5e1")),
        ("PADDING",     (0,0),(-1,-1), 6),
        ("VALIGN",      (0,0),(-1,-1), "MIDDLE"),
    ]))
    story.append(profile_table)
    story.append(Spacer(1, 12))

    # ── 종합 등급 ──
    grade = result.get("grade", "B")
    grade_color = {
        "S": "#24633c", "A": "#1a5276",
        "B": "#d97706", "C": "#dc2626", "D": "#7f8c8d"
    }.get(grade, "#073A5B")

    story.append(Paragraph("종합 평가", s_h2))
    story.append(Paragraph(
        f'<font color="{grade_color}" size="22"><b>{safe_text(grade)}등급 · {int(result.get("overall_score", 0))}점</b></font>',
        style("grade", fontSize=22, spaceAfter=4, leading=28)
    ))
    story.append(Paragraph(safe_text(result.get("summary", "")), s_body))
    story.append(Spacer(1, 10))

    # ── 역량 점수 ──
    story.append(Paragraph("역량 평가", s_h2))
    scores = result.get("scores", {})
    score_labels = {
        "expertise":       "전문 지식",
        "field_response":  "실무 대응력",
        "problem_solving": "문제 해결력",
        "communication":   "커뮤니케이션",
        "growth_potential":"성장 가능성",
    }
    score_data = [["항목", "점수", "평가"]]
    for key, label in score_labels.items():
        sc = scores.get(key, 3)
        stars = "★" * sc + "☆" * (5 - sc)
        eval_text = {5:"탁월", 4:"우수", 3:"보통", 2:"미흡", 1:"개선필요"}.get(sc, "보통")
        score_data.append([label, stars, eval_text])

    score_table = Table(score_data, colWidths=[55*mm, 55*mm, 50*mm])
    score_table.setStyle(TableStyle([
        ("FONTNAME",   (0,0),(-1,-1), font_name),
        ("FONTSIZE",   (0,0),(-1,-1), 10),
        ("BACKGROUND", (0,0),(-1,0),  CB_NAVY),
        ("TEXTCOLOR",  (0,0),(-1,0),  colors.white),
        ("BACKGROUND", (0,1),(-1,-1), CB_LIGHT),
        ("ROWBACKGROUNDS", (0,1),(-1,-1), [colors.white, CB_LIGHT]),
        ("GRID",       (0,0),(-1,-1), 0.5, colors.HexColor("#dfe5e1")),
        ("PADDING",    (0,0),(-1,-1), 6),
        ("ALIGN",      (1,0),(1,-1),  "CENTER"),
        ("ALIGN",      (2,0),(2,-1),  "CENTER"),
        ("TEXTCOLOR",  (1,1),(-1,-1), CB_NAVY),
    ]))
    story.append(score_table)
    story.append(Spacer(1, 12))

    # ── 강점 ──
    story.append(Paragraph("강점", s_h2))
    for s in result.get("strengths", []):
        story.append(Paragraph(f"✓  {safe_text(s)}", s_bullet))
    story.append(Spacer(1, 8))

    # ── 개선 사항 ──
    story.append(Paragraph("개선 필요 사항", s_h2))
    for imp in result.get("improvements", []):
        story.append(Paragraph(f"•  {safe_text(imp)}", s_bullet))
    story.append(Spacer(1, 8))

    # ── 적합 직무 ──
    story.append(Paragraph("추천 직무", s_h2))
    fit_jobs = result.get("fit_jobs", [])
    fit_text = "  /  ".join(fit_jobs)
    story.append(Paragraph(safe_text(fit_text), s_green))
    story.append(Spacer(1, 8))

    # ── 채용 추천 ──
    story.append(Paragraph("채용 추천 의견", s_h2))
    story.append(Paragraph(safe_text(result.get("recommendation", "")), s_body))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#dfe5e1"), spaceBefore=12))

    # ── 면접 Q&A ──
    story.append(Spacer(1, 8))
    story.append(Paragraph("면접 질문 및 답변 기록", s_h2))
    for a in answers:
        story.append(Paragraph(
            f"AI 면접관 Q{a['q_index']+1} [{safe_text(a.get('kind', '질문'))}]  {safe_text(a['question'])}",
            style("q", fontSize=10, textColor=CB_NAVY, spaceAfter=3, leading=15, fontName=font_name)
        ))
        ans_text = a.get("answer") or "(답변 없음 / 시간 초과)"
        story.append(Paragraph(f"지원자: {safe_text(ans_text)}", s_body))
        story.append(Paragraph(
            f"답변 시간: {a.get('duration', 0)}초",
            s_muted
        ))
        story.append(Spacer(1, 6))

    # ── 질문별 AI 피드백 ──
    feedback_items = result.get("question_feedback", [])
    if feedback_items:
        story.append(Spacer(1, 6))
        story.append(Paragraph("질문별 AI 피드백", s_h2))
        for item in feedback_items:
            q_number = int(item.get("q_index", 0)) + 1
            q_score = min(5, max(1, int(item.get("score", 1))))
            story.append(Paragraph(
                f"Q{q_number} · {q_score}/5 — {safe_text(item.get('feedback', ''))}",
                s_body,
            ))

    # ── 푸터 ──
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#dfe5e1"), spaceBefore=8))
    story.append(Paragraph(
        "본 보고서는 ABCHICKEND AI건설 구인구직 시스템이 자동 생성한 참고 자료입니다.",
        s_muted
    ))

    doc.build(story)

    buf.seek(0)
    filename = f"CBL_interview_report_{datetime.now().strftime('%Y%m%d')}.pdf"

    response = HttpResponse(buf.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response
