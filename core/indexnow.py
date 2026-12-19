"""글을 공개하거나 고치면 IndexNow로 네이버·빙 등 검색엔진에 바로 알린다.

사이트맵만 두면 검색엔진이 언제 다시 올지 모른다. IndexNow는 바뀐 주소를 검색엔진에 직접 보내서
새 글이 몇 시간 안에 수집되게 한다(abchickendblog.com과 같은 모듈)(네이버 서치어드바이저와 빙이 받는다).

키는 INDEXNOW_KEY 환경 변수를 쓰고, 없으면 SECRET_KEY에서 한 방향 해시로 만든다(키 자체는 공개돼도 되는 값이고,
해시라서 SECRET_KEY는 드러나지 않는다). 검색엔진은 https://사이트/<키>.txt 로 키를 확인한다.
"""

import hashlib
import re
import sys
import threading

import requests
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.http import Http404, HttpResponse

ENDPOINTS = (
    "https://searchadvisor.naver.com/indexnow",
    "https://api.indexnow.org/indexnow",
)
REQUEST_TIMEOUT_SECONDS = 8
# 같은 글을 잠깐 사이에 여러 번 저장해도(공개 → 썸네일 → 검토 메모) 한 번만 알린다.
DEBOUNCE_SECONDS = 60 * 60

ENABLED = not (len(sys.argv) > 1 and sys.argv[1] == "test")


def key():
    value = str(getattr(settings, "INDEXNOW_KEY", "") or "").strip()
    if re.fullmatch(r"[A-Za-z0-9-]{8,128}", value):
        return value
    return hashlib.sha256(("indexnow:" + settings.SECRET_KEY).encode("utf-8")).hexdigest()[:32]


def key_file(request, key_value):
    """https://사이트/<키>.txt — 검색엔진이 키 주인을 확인하는 파일."""
    if key_value != key():
        raise Http404()
    return HttpResponse(key(), content_type="text/plain; charset=utf-8")


def _is_public_site():
    """운영 서버에서만 보낸다. 개발용(DEBUG)이나 INDEXNOW_ENABLED=False면 보내지 않는다.

    개발 PC에서 만든 시험 글도 SITE_DOMAIN(운영 주소)으로 알려지는 일을 막는다.
    """
    if settings.DEBUG or not getattr(settings, "INDEXNOW_ENABLED", True):
        return False
    domain = str(getattr(settings, "SITE_DOMAIN", "") or "")
    return bool(domain) and "." in domain and not domain.startswith(("localhost", "127."))


def submit(urls):
    """주소 목록을 검색엔진에 보낸다. 실패는 기록만 하고 넘어간다."""
    urls = [url for url in dict.fromkeys(urls) if url]
    if not urls or not ENABLED or not _is_public_site():
        return
    host = settings.SITE_DOMAIN
    payload = {"host": host, "key": key(), "keyLocation": f"https://{host}/{key()}.txt", "urlList": urls}
    for endpoint in ENDPOINTS:
        try:
            response = requests.post(endpoint, json=payload, timeout=REQUEST_TIMEOUT_SECONDS)
            print("[INDEXNOW]", endpoint, response.status_code, len(urls))
        except Exception as error:
            print("[INDEXNOW_ERROR]", endpoint, f"{type(error).__name__}: {error}")


def notify_post(post):
    """공개 글 하나를 알린다. 저장을 막지 않게 따로 돌린다."""
    if not ENABLED or not _is_public_site() or not getattr(post, "is_published", False) or not post.pk:
        return
    marker = f"indexnow:post:{post.pk}"
    if not cache.add(marker, 1, DEBOUNCE_SECONDS):
        return
    url = f"https://{settings.SITE_DOMAIN}{post.get_absolute_url()}"
    # 저장이 확정된 뒤에 보낸다(검색엔진이 바로 와도 글이 보이게).
    transaction.on_commit(lambda: threading.Thread(target=submit, args=([url],), name=f"indexnow-{post.pk}").start())


# 글 내용이 바뀌지 않는 저장. 조회수(글을 열 때마다 저장)까지 알리면 같은 주소를 한 시간마다
# 다시 보내게 되는데, 검색엔진은 바뀐 주소만 보내라고 한다(2026-12-19).
QUIET_FIELDS = frozenset({"views", "updated_at", "ai_review_note", "ai_review_passed"})


def on_post_saved(sender, instance, update_fields=None, **kwargs):
    if update_fields is not None and set(update_fields) <= QUIET_FIELDS:
        return
    try:
        notify_post(instance)
    except Exception as error:
        print("[INDEXNOW_ERROR]", f"post={getattr(instance, 'pk', '')}", f"{type(error).__name__}: {error}")
