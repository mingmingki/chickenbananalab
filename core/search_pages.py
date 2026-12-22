"""글이 아닌 페이지도 바뀌면 검색엔진(IndexNow: 네이버·빙)에 알린다(2026-12-22 홍보 고도화).

글은 공개·수정 때 core/indexnow.py가 바로 알린다. 계산기·건설양식·소개·약관·가로 영상 페이지는
그런 저장 순간이 없어서, 페이지를 만드는 파일(템플릿·내용 파일)이나 영상의 수정 시각으로 '지문'을 만들고
지난번에 보낸 지문과 다를 때만 보낸다. 같은 주소를 바뀌지 않았는데 다시 보내지 않는다.
인터넷이 되는 1시간 주기 서비스(run_business_online_duties)가 홍보 직원이 켜져 있을 때 부른다.
"""
import hashlib
from pathlib import Path

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from . import indexnow
from .promotion_models import SearchPing

CORE = Path(__file__).resolve().parent
TEMPLATES = CORE / "templates" / "core"

# 이름 붙은 페이지 → 그 페이지를 만드는 파일. 홈·카테고리 목록은 새 글마다 바뀌고 글 알림으로 충분해서 뺀다.
STATIC_PAGES = {
    "about": ["templates/core/about.html"],
    "calc_hub": ["templates/core/calc_hub.html", "calculators.py"],
    "worksite_tools": ["templates/core/worksite_tools.html", "worksite_forms.py"],
    "program_download_page": ["templates/core/program_download.html"],
    "contact": ["templates/core/contact.html"],
    "terms": ["templates/core/terms.html"],
    "privacy": ["templates/core/privacy.html"],
}
CALC_FILES = ["templates/core/calc_tool.html", "calculators.py"]
FORM_FILES = ["templates/core/worksite_form.html", "worksite_forms.py", "worksite_form_guides.py"]


def _files_hash(names, extra=""):
    digest = hashlib.sha256(extra.encode("utf-8"))
    for name in names:
        path = CORE / name
        digest.update(name.encode("utf-8"))
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def pages():
    """(전체 주소, 지문) 목록."""
    from .calculators import SLUGS
    from .videos import public_videos
    from .worksite_forms import FORMS

    origin = "https://" + settings.SITE_DOMAIN
    found = []
    for name, files in STATIC_PAGES.items():
        try:
            found.append((origin + reverse(name), _files_hash(files, name)))
        except Exception:
            continue
    for slug in SLUGS:
        found.append((origin + reverse("calc_tool", args=[slug]), _files_hash(CALC_FILES, slug)))
    for form in FORMS:
        found.append((origin + reverse("worksite_form", args=[form["slug"]]), _files_hash(FORM_FILES, form["slug"])))
    for video in public_videos("long")[:500]:
        stamp = video.updated_at.isoformat() if video.updated_at else ""
        found.append((origin + video.get_absolute_url(), hashlib.sha256(f"video:{video.pk}:{stamp}".encode()).hexdigest()))
    return found


def changed_pages():
    sent = dict(SearchPing.objects.values_list("url", "fingerprint"))
    return [(url, mark) for url, mark in pages() if sent.get(url) != mark]


def notify_changed_pages(now=None):
    """바뀐 페이지만 보내고 기록한다. 보낼 수 없는 환경(개발 PC·시험)이면 기록하지 않는다."""
    if not indexnow.ENABLED or not indexnow._is_public_site():
        return {"pages_changed": 0, "sent": False}
    changed = changed_pages()
    if not changed:
        return {"pages_changed": 0, "sent": False}
    indexnow.submit([url for url, _mark in changed])
    now = now or timezone.now()
    for url, mark in changed:
        SearchPing.objects.update_or_create(url=url, defaults=dict(fingerprint=mark, sent_at=now))
    return {"pages_changed": len(changed), "sent": True}
