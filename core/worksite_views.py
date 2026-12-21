"""건설실무 도구 페이지(/tools/): 계산 프로그램으로 가는 길과 양식 내려받기."""
from datetime import timedelta
from pathlib import Path

from django.db import transaction
from django.db.models import F, Sum
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_safe

from . import calculators as calc
from . import worksite_form_guides as form_guides
from . import worksite_forms as wf
from . import worksite_nav
from .calc_models import FormDownloadStat
from .calc_views import counted, site_lang
from .models import Post

FORM_DIR = Path(__file__).resolve().parent / "form_files"


def form_view(form):
    return {
        "slug": form["slug"],
        "title": form["title"],
        "subtitle": form.get("subtitle", ""),
        "group": form["group"],
        "summary": form["summary"],
        "orientation": form["orientation"],
        "preview": reverse("worksite_form_preview", args=[form["slug"]]),
        "files": [
            {"fmt": key, "label": label, "url": reverse("worksite_form_download", args=[form["slug"], key])}
            for key, label, _mime in wf.FORMATS
        ],
        # 화면에 보이는 받기 버튼 순서: PDF · 한글(HWPX) · Word. 예전 한글용 HWP는 아래 링크로.
        "buttons": [
            {"fmt": key, "label": label, "note": note, "url": reverse("worksite_form_download", args=[form["slug"], key])}
            for key, label, note in (("pdf", "PDF", "바로 인쇄"), ("hwpx", "한글", "HWPX"), ("docx", "Word", "DOCX"))
        ],
        "hwp_url": reverse("worksite_form_download", args=[form["slug"], "hwp"]),
    }


def form_sections(form):
    """양식 화면 옆에 보여 줄 구성: 블록 제목과 칸 이름."""
    out = []
    if form.get("approval"):
        out.append({"title": "결재란", "detail": " · ".join(form["approval"])})
    seen_info = set()
    for kind, data in form["blocks"]:
        if kind == "info":
            labels = tuple(label for row in data for label, _ in row)
            if labels in seen_info:
                continue
            seen_info.add(labels)
            out.append({"title": "기본 정보", "detail": " · ".join(labels)})
        elif kind == "grid":
            rows = data["rows"]
            if isinstance(rows, int):
                detail = " · ".join(name for name, _ in data["cols"])
            else:
                detail = " · ".join(rows)
            out.append({"title": data["title"], "detail": detail})
        elif kind == "box":
            out.append({"title": data["title"], "detail": "자유 기록 칸"})
    return out


@require_safe
def worksite_tools(request):
    lang = site_lang(request)
    return render(request, "core/worksite_tools.html", {
        "calc_tools": calc.all_tools(lang),
        "forms": [form_view(form) for form in wf.FORMS],
        "form_count": len(wf.FORMS),
        "calc_start": reverse("calc_tool", args=[calc.TOOLS[0]["slug"]]),
        "forms_start": reverse("worksite_form", args=[wf.FORMS[0]["slug"]]),
    })


@require_safe
def form_index(request):
    return redirect("worksite_form", slug=wf.FORMS[0]["slug"])


def form_guide(slug):
    """양식 아래 '쓰는 법'. 같이 볼 글은 공개된 것만 번호 순서대로."""
    guide = form_guides.guide_for(slug)
    if not guide:
        return None
    ids = list(guide.get("related") or [])
    found = {post.pk: post for post in Post.objects.filter(pk__in=ids, is_published=True)}
    return {**guide, "posts": [found[pk] for pk in ids if pk in found]}


@require_safe
def form_page(request, slug):
    form = wf.FORM_BY_SLUG.get(slug)
    if form is None:
        raise Http404
    return render(request, "core/worksite_form.html", {
        "form": form_view(form),
        "sections": form_sections(form),
        "guide": form_guide(slug),
        "sw": worksite_nav.switch("forms", slug, "ko"),
        "form_count": len(wf.FORMS),
    })


@require_safe
def form_preview(request, slug):
    if slug not in wf.FORM_BY_SLUG:
        raise Http404
    path = FORM_DIR / f"{slug}.jpg"
    if not path.is_file():
        raise Http404
    response = FileResponse(path.open("rb"), content_type="image/jpeg")
    response["Cache-Control"] = "public, max-age=86400"
    return response


def record_download(slug, fmt, *, now=None):
    day = timezone.localdate(now or timezone.now())
    with transaction.atomic():
        row, _ = FormDownloadStat.objects.get_or_create(form=slug, fmt=fmt, day=day)
        FormDownloadStat.objects.filter(pk=row.pk).update(count=F("count") + 1)


@require_safe
def form_download(request, slug, fmt):
    form = wf.FORM_BY_SLUG.get(slug)
    if form is None or fmt not in wf.FORMAT_KEYS:
        raise Http404
    path = FORM_DIR / wf.stored_name(slug, fmt)
    if not path.is_file():
        raise Http404
    if request.method == "GET" and counted(request):
        try:
            record_download(slug, fmt)
        except Exception:
            pass
    response = FileResponse(path.open("rb"), as_attachment=True, filename=wf.file_name(form, fmt),
                            content_type=wf.FORMAT_MIME[fmt])
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Cache-Control"] = "private, no-store"
    return response


def download_stats(now=None, days=30):
    """센터 화면용: 양식별 최근 7일 · 30일 내려받기 (형식별 포함)."""
    now = now or timezone.now()
    today = timezone.localdate(now)
    rows = []
    for form in wf.FORMS:
        row = {"slug": form["slug"], "title": form["title"]}
        for key, span in (("week", 7), ("month", days)):
            since_day = today - timedelta(days=span - 1)
            per_fmt = dict(
                FormDownloadStat.objects.filter(form=form["slug"], day__gte=since_day)
                .values_list("fmt").annotate(total=Sum("count")).values_list("fmt", "total")
            )
            row[key] = {"total": sum(per_fmt.values()), **{fmt: per_fmt.get(fmt, 0) for fmt in wf.FORMAT_KEYS}}
        rows.append(row)
    rows.sort(key=lambda r: (-r["month"]["total"], wf.FORMS.index(wf.FORM_BY_SLUG[r["slug"]])))
    return rows
