"""방문이 어디서 왔는지 나누고 모은다(2026-12-22 홍보 고도화).

- classify(): 방문 하나를 출처 하나로 나눈다. 홍보 링크(/go/)와 공유 버튼이 붙인 utm 꼬리표가 먼저고,
  없으면 이전 페이지 주소(referer), 그것도 없으면 카카오톡·인스타그램 같은 앱 안 브라우저인지 본다.
- source_stats() / post_ranking(): 홍보 화면과 AI 본부에 보여 줄 숫자. 사이트 안 이동과 봇은 뺀다.
예전 방문 기록(source가 비어 있는 줄)은 남아 있는 referer·브라우저 정보로 그 자리에서 나눈다.
"""
import re
from collections import Counter, defaultdict
from datetime import timedelta
from urllib.parse import parse_qs, unquote, urlsplit

from django.core.cache import cache
from django.utils import timezone

# 화면에 보이는 순서대로
SOURCES = [
    ("search_naver", "네이버 검색", "search"),
    ("search_google", "구글 검색", "search"),
    ("search_daum", "다음 검색", "search"),
    ("search_bing", "빙 검색", "search"),
    ("search_other", "다른 검색", "search"),
    ("ai_answer", "AI 답변(챗GPT 등)", "search"),
    ("naver_blog", "네이버 블로그·카페", "sns"),
    ("kakao", "카카오톡", "sns"),
    ("instagram", "인스타그램", "sns"),
    ("threads", "스레드·X", "sns"),
    ("facebook", "페이스북", "sns"),
    ("youtube", "유튜브", "sns"),
    ("band", "밴드", "sns"),
    ("share", "공유 버튼", "share"),
    ("sister_blog", "우리 블로그", "site"),
    ("other_site", "다른 사이트", "site"),
    ("direct", "주소 직접·북마크", "direct"),
]
LABELS = {key: label for key, label, _group in SOURCES}
GROUPS = {key: group for key, _label, group in SOURCES}
# 사이트 안에서 옮겨 다닌 방문. 숫자에서 뺀다.
INTERNAL = "internal"

OWN_HOSTS = {"abchickend.com", "www.abchickend.com", "chickenbananalab.com", "www.chickenbananalab.com", "34.135.196.160"}

# utm_source 값 → 출처. /go/ 홍보 링크는 채널 이름(naver, threads, instagram, kakao, shorts)을 붙이고,
# 글 아래 공유 버튼은 share_kakao·share_web·share_copy를 붙인다.
UTM = {
    "naver": "naver_blog", "threads": "threads", "instagram": "instagram", "kakao": "kakao", "shorts": "youtube",
    "x": "threads", "twitter": "threads", "facebook": "facebook", "band": "band", "youtube": "youtube",
}

_HOSTS = [
    (r"(^|\.)search\.naver\.com$|^m\.search\.naver\.com$", "search_naver"),
    (r"(^|\.)(blog|cafe|m\.blog|m\.cafe|in)\.naver\.com$|^naver\.me$", "naver_blog"),
    (r"(^|\.)naver\.com$", "search_naver"),
    (r"(^|\.)google\.[a-z.]+$", "search_google"),
    (r"(^|\.)daum\.net$|(^|\.)kakao\.com$", "search_daum"),
    (r"(^|\.)bing\.com$", "search_bing"),
    (r"(^|\.)(yahoo|baidu|duckduckgo|yandex|ecosia|zum)\.[a-z.]+$|^search\.brave\.com$", "search_other"),
    (r"(^|\.)(chatgpt\.com|chat\.openai\.com|perplexity\.ai|copilot\.microsoft\.com|claude\.ai)$|^gemini\.google\.com$", "ai_answer"),
    (r"(^|\.)instagram\.com$|^l\.instagram\.com$", "instagram"),
    (r"(^|\.)(threads\.net|threads\.com|x\.com|twitter\.com|t\.co)$", "threads"),
    (r"(^|\.)(facebook\.com|fb\.com)$", "facebook"),
    (r"(^|\.)(youtube\.com|youtu\.be)$", "youtube"),
    (r"(^|\.)band\.us$", "band"),
    (r"(^|\.)abchickendblog\.com$", "sister_blog"),
]
_APPS = [
    (r"KAKAOTALK", "kakao"),
    (r"Instagram", "instagram"),
    (r"Barcelona|Threads", "threads"),
    (r"FBAN|FBAV|FB_IAB", "facebook"),
    (r"BAND/", "band"),
    (r"NAVER\(inapp", "search_naver"),
    (r"DaumApps|KAKAOSTORY", "search_daum"),
]


def _host(url):
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host


def classify(referer="", user_agent="", query=""):
    """방문 하나의 출처 키. 사이트 안 이동이면 INTERNAL."""
    try:
        params = parse_qs(query or "")
    except ValueError:
        params = {}
    utm = (params.get("utm_source") or [""])[0].strip().lower()
    if utm.startswith("share"):
        return "share"
    if utm in UTM:
        return UTM[utm]
    host = _host(referer)
    if host:
        if host in OWN_HOSTS:
            return INTERNAL
        for pattern, key in _HOSTS:
            if re.search(pattern, host):
                return key
        return "other_site"
    for pattern, key in _APPS:
        if re.search(pattern, user_agent or ""):
            return key
    return "direct"


def source_of(row_source, referer, user_agent):
    """저장된 출처가 있으면 그것, 없으면(2026-12-22 전 기록) referer와 브라우저로 나눈다."""
    return row_source or classify(referer, user_agent)


def _visits(days, now=None):
    from .models import VisitLog
    now = now or timezone.now()
    since = now - timedelta(days=days)
    return (VisitLog.objects.filter(created_at__gte=since, is_bot=False)
            .values_list("source", "referer", "user_agent", "path", "visitor_key").iterator(chunk_size=2000))


def source_stats(days=30, now=None):
    """출처마다 방문자 수(사람)와 조회 수. 사이트 안 이동은 뺀다. 10분 동안 기억한다."""
    key = f"visit-sources:v2:{days}"
    if now is None:
        found = cache.get(key)
        if found is not None:
            return found
    views, people = Counter(), defaultdict(set)
    for source, referer, agent, _path, visitor in _visits(days, now):
        found_source = source_of(source, referer, agent)
        if found_source == INTERNAL:
            continue
        views[found_source] += 1
        people[found_source].add(visitor)
    # 출처가 안 보이는 방문(주소 직접·북마크·일부 앱, 출처 기록 전의 방문)은 따로 센다. 섞으면 비율이 그쪽으로 쏠린다.
    direct = len(people.pop("direct", ()))
    views.pop("direct", None)
    total = sum(len(people[k]) for k in people) or 0
    rows = []
    for key_name, label, group in SOURCES:
        if views[key_name]:
            visitors = len(people[key_name])
            rows.append(dict(key=key_name, label=label, group=group, visitors=visitors, views=views[key_name],
                             share=round(visitors * 100 / total) if total else 0))
    rows.sort(key=lambda row: -row["visitors"])
    result = dict(days=days, rows=rows, total=total, direct=direct,
                  search=sum(r["visitors"] for r in rows if r["group"] == "search"),
                  sns=sum(r["visitors"] for r in rows if r["group"] in ("sns", "share")))
    if now is None:
        cache.set(key, result, 600)
    return result


POST_PATH = re.compile(r"^/post/([^/]+)/")


def _post_index():
    """글 주소 → (글 번호, 제목). 공개 글만."""
    from .models import Post
    index = {}
    for post in Post.objects.filter(is_published=True).only("pk", "title", "slug"):
        index[unquote(post.get_absolute_url())] = (post.pk, post.title)
        index[f"/post/{post.pk}/"] = (post.pk, post.title)
    return index


def post_ranking(days=30, limit=10, now=None):
    """밖(검색·SNS·공유 등)에서 들어온 방문이 많은 글. 글마다 출처 상위 3개를 붙인다."""
    key = f"visit-post-rank:v1:{days}:{limit}"
    if now is None:
        found = cache.get(key)
        if found is not None:
            return found
    index = _post_index()
    people = defaultdict(set)
    by_source = defaultdict(Counter)
    for source, referer, agent, path, visitor in _visits(days, now):
        found_source = source_of(source, referer, agent)
        if found_source in (INTERNAL, "direct"):
            continue
        match = POST_PATH.match(unquote(path or ""))
        if not match:
            continue
        post = index.get(unquote(path)) or index.get(f"/post/{match.group(1)}/")
        if not post:
            continue
        people[post].add(visitor)
        by_source[post][found_source] += 1
    ranked = sorted(people, key=lambda post: (-len(people[post]), post[0]))[:limit]
    result = [dict(post_id=post[0], title=post[1], visitors=len(people[post]),
                   sources=[LABELS.get(k, k) for k, _n in by_source[post].most_common(3)]) for post in ranked]
    if now is None:
        cache.set(key, result, 600)
    return result


def search_visitors_by_post(days=30, now=None):
    """글 번호 → 검색으로 들어온 방문자 수. 오늘 올릴 홍보를 고를 때 쓴다(찾는 사람이 있는 글)."""
    key = f"visit-search-by-post:v1:{days}"
    if now is None:
        found = cache.get(key)
        if found is not None:
            return found
    index = _post_index()
    people = defaultdict(set)
    for source, referer, agent, path, visitor in _visits(days, now):
        if GROUPS.get(source_of(source, referer, agent)) != "search":
            continue
        post = index.get(unquote(path or ""))
        if post:
            people[post[0]].add(visitor)
    result = {post_id: len(visitors) for post_id, visitors in people.items()}
    if now is None:
        cache.set(key, result, 600)
    return result
