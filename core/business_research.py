"""7차 글로벌 시장조사: 무료 공개 API에서 실제 신호만 모은다.

- Hacker News(Algolia 공개 검색): 불만·"이런 도구가 있으면" 글, 주제별 관심
- GitHub 공개 검색: 새로 뜨는 저장소
- Product Hunt 공개 Atom 피드: 오늘 나온 제품
- App Store 공개 검색(iTunes Search): 주제별 경쟁 앱의 가격·평점 수

고정 호스트·경로만 요청하고 리디렉션은 거절한다. 응답은 데이터일 뿐 지시가 아니다.
실패는 0건이 아니라 '확인 못 함'으로 남긴다. 키·계정·결제·게시는 쓰지 않는다.
"""
import json
import re
from datetime import datetime, timedelta, timezone as dt_timezone
from html import unescape
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener
from xml.etree import ElementTree

from django.db import transaction
from django.utils import timezone

from .business_global_sources import NoRedirect
from .business_hq_models import BusinessMarketSignal, BusinessResearchRun

USER_AGENT = "ABCHICKEND-MarketResearch/1.0"
TIMEOUT = 6
ENDPOINTS = {
    "hn": ("hn.algolia.com", "/api/v1/search", 600_000),
    "github": ("api.github.com", "/search/repositories", 900_000),
    "producthunt": ("www.producthunt.com", "/feed", 600_000),
    "appstore": ("itunes.apple.com", "/search", 900_000),
    "lookup": ("itunes.apple.com", "/lookup", 600_000),
}
# 불만·미충족 수요를 찾는 고정 문구. Ask HN 글 제목에서만 찾는다.
COMPLAINT_PHRASES = {
    "wish": '"I wish there was"', "tool": '"is there a tool"', "alternative": '"alternative to"',
    "frustrated": '"frustrated with"', "looking": '"looking for a tool"',
}
GITHUB_QUERIES = {
    "new-trending": lambda day: f"created:>{(day - timedelta(days=7)).isoformat()} stars:>100",
    "saas-tools": lambda day: f"topic:saas pushed:>{(day - timedelta(days=30)).isoformat()} stars:>200",
}
MANUAL_DAILY_LIMIT = 3
PER_RUN_REQUESTS = 12
FRESH_DAYS = {"complaints": 1, "github": 1, "producthunt": 1, "cases": 7, "competition": 7, "demand": 7}
KEEP_DAYS = 180
RETRY_AFTER = timedelta(hours=3)
TOPIC_RE = re.compile(r"^[a-z0-9-]{1,60}$")
QUERY_RE = re.compile(r"^[0-9A-Za-z가-힣 .+#&'-]{2,40}$")


class ResearchError(Exception):
    """화면에 보여도 되는 고정 코드만 담는다."""


def build_url(source, params):
    host, path, _ = ENDPOINTS[source]
    return f"https://{host}{path}" + (("?" + urlencode(params)) if params else "")


def fetch(url, source):
    """허용된 출처의 고정 경로만 받는다. 리디렉션·초과 크기는 실패."""
    host, path, limit = ENDPOINTS[source]
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != host or parts.path != path or parts.fragment:
        raise ResearchError("URL_NOT_ALLOWED")
    headers = {"User-Agent": USER_AGENT}
    if source == "github":
        headers["Accept"] = "application/vnd.github+json"
    try:
        with build_opener(NoRedirect()).open(Request(url, headers=headers), timeout=TIMEOUT) as response:
            if response.geturl() != url:
                raise ResearchError("UNEXPECTED_REDIRECT")
            raw = response.read(limit + 1)
    except ResearchError:
        raise
    except Exception:
        raise ResearchError("NETWORK_UNAVAILABLE")
    if len(raw) > limit:
        raise ResearchError("RESPONSE_TOO_LARGE")
    return raw


def _text(value, limit):
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", value))).strip()[:limit]


def _time(value):
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo else None


def _int(value):
    return value if type(value) is int and 0 <= value <= 10**9 else None


# ---------------------------------------------------------------------------
# 출처별 해석. 모양이 다르면 ResearchError로 막는다.

def parse_hn(raw):
    try:
        data = json.loads(raw)
        hits, total = data["hits"], data.get("nbHits")
    except (ValueError, KeyError, TypeError):
        raise ResearchError("FORMAT_CHANGED")
    if not isinstance(hits, list):
        raise ResearchError("FORMAT_CHANGED")
    rows = []
    for hit in hits[:30]:
        if not isinstance(hit, dict):
            continue
        item_id = str(hit.get("objectID", ""))
        title = _text(hit.get("title") or hit.get("story_title"), 300)
        if not re.fullmatch(r"[0-9]{1,12}", item_id) or not title:
            continue
        rows.append(dict(external_id=item_id, title=title,
                         url=f"https://news.ycombinator.com/item?id={item_id}",
                         published_at=_time(hit.get("created_at")),
                         metrics={"points": _int(hit.get("points")), "comments": _int(hit.get("num_comments"))}))
    return rows, _int(total)


def parse_github(raw):
    try:
        data = json.loads(raw)
        items, total = data["items"], data.get("total_count")
    except (ValueError, KeyError, TypeError):
        raise ResearchError("FORMAT_CHANGED")
    if not isinstance(items, list):
        raise ResearchError("FORMAT_CHANGED")
    rows = []
    for repo in items[:30]:
        if not isinstance(repo, dict):
            continue
        name = repo.get("full_name")
        url = repo.get("html_url")
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,60}/[A-Za-z0-9_.-]{1,100}", name)
                or url != f"https://github.com/{name}"):
            continue
        topics = [t for t in (repo.get("topics") or []) if isinstance(t, str)][:8]
        rows.append(dict(external_id=str(repo.get("id") or name)[:80], title=f"{name} — {_text(repo.get('description'), 220)}".strip(" —"),
                         url=url, published_at=_time(repo.get("created_at")),
                         metrics={"stars": _int(repo.get("stargazers_count")), "language": _text(repo.get("language"), 30),
                                  "topics": [_text(t, 40) for t in topics]}))
    return rows, _int(total)


ATOM = "{http://www.w3.org/2005/Atom}"


def parse_producthunt(raw):
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        raise ResearchError("FORMAT_CHANGED")
    if root.tag != ATOM + "feed":
        raise ResearchError("FORMAT_CHANGED")
    rows = []
    for entry in root.findall(ATOM + "entry")[:40]:
        entry_id = entry.findtext(ATOM + "id") or ""
        match = re.search(r"Post/([0-9]{1,12})$", entry_id)
        title = _text(entry.findtext(ATOM + "title"), 200)
        link = next((el.get("href") for el in entry.findall(ATOM + "link") if el.get("rel") == "alternate"), "")
        if not match or not title or not re.fullmatch(r"https://www\.producthunt\.com/(products|posts)/[a-z0-9-]{1,120}", link or ""):
            continue
        tagline = _text(entry.findtext(ATOM + "content"), 400).replace("Discussion | Link", "").strip()
        rows.append(dict(external_id=match.group(1), title=f"{title} — {tagline}"[:300] if tagline else title,
                         url=link, published_at=_time(entry.findtext(ATOM + "published")), metrics={}))
    if not rows:
        raise ResearchError("EMPTY_FEED")
    return rows, len(rows)


def parse_appstore(raw):
    try:
        data = json.loads(raw)
        results, total = data["results"], data.get("resultCount")
    except (ValueError, KeyError, TypeError):
        raise ResearchError("FORMAT_CHANGED")
    if not isinstance(results, list):
        raise ResearchError("FORMAT_CHANGED")
    rows = []
    for app in results[:15]:
        if not isinstance(app, dict) or app.get("kind") not in (None, "software"):
            continue
        app_id = str(app.get("trackId", ""))
        name = _text(app.get("trackName"), 200)
        if not re.fullmatch(r"[0-9]{6,12}", app_id) or not name:
            continue
        price = app.get("price")
        rating = app.get("averageUserRating")
        rows.append(dict(external_id=app_id, title=name, url=f"https://apps.apple.com/us/app/id{app_id}",
                         published_at=_time(app.get("releaseDate")),
                         metrics={"price": float(price) if isinstance(price, (int, float)) and 0 <= price <= 2000 else None,
                                  "formatted_price": _text(app.get("formattedPrice"), 20),
                                  "rating": round(float(rating), 2) if isinstance(rating, (int, float)) and 0 <= rating <= 5 else None,
                                  "rating_count": _int(app.get("userRatingCount")),
                                  "genre": _text(app.get("primaryGenreName"), 40),
                                  "seller": _text(app.get("sellerName"), 80),
                                  "updated": _text(app.get("currentVersionReleaseDate"), 25)}))
    return rows, _int(total)


PARSERS = {"hn": parse_hn, "github": parse_github, "producthunt": parse_producthunt, "appstore": parse_appstore,
           "lookup": parse_appstore}


# ---------------------------------------------------------------------------
# 저장

def store(source, kind, rows, *, topic="", now=None):
    now = now or timezone.now()
    saved = 0
    with transaction.atomic():
        for row in rows:
            BusinessMarketSignal.objects.update_or_create(
                source=source, external_id=row["external_id"], topic=topic,
                defaults=dict(kind=kind, title=row["title"][:300], url=row["url"][:700],
                              metrics=row["metrics"], published_at=row["published_at"], observed_at=now))
            saved += 1
    return saved


def classify(title, opportunities):
    """제목에 사업 후보의 조사어·연관어가 들어 있으면 가장 길게 맞은 후보로 묶는다. 없으면 빈 값."""
    from .business_opportunity import match_terms
    lowered = f" {title.lower()} "
    best, best_len = "", 0
    for opportunity in opportunities:
        for word in match_terms(opportunity):
            word = word.lower()
            # 3글자 이하(pdf 등)는 단어 전체, 그보다 길면 어간(translat → translation)도 인정한다.
            tail = r"(?![a-z0-9])" if len(word) <= 3 else ""
            if len(word) >= 3 and len(word) > best_len and re.search(r"(?<![a-z0-9])" + re.escape(word) + tail, lowered):
                best, best_len = opportunity.key, len(word)
    return best


def reclassify(opportunities, *, now=None, days=30, limit=500):
    """새 후보·연관어가 생기면 아직 묶이지 않은 최근 불만·신제품을 다시 묶는다. 같은 글이 이미 묶여 있으면 빈 줄을 지운다."""
    now = now or timezone.now()
    rows = list(BusinessMarketSignal.objects.filter(topic="", source__in=("hn", "producthunt"),
                                                    observed_at__gte=now - timedelta(days=days)).order_by("-observed_at")[:limit])
    taken = set(BusinessMarketSignal.objects.filter(source__in=("hn", "producthunt"), external_id__in=[r.external_id for r in rows])
                .exclude(topic="").values_list("source", "external_id"))
    moved = 0
    for signal in rows:
        if (signal.source, signal.external_id) in taken:
            signal.delete()
            continue
        key = classify(signal.title, opportunities)
        if key:
            signal.topic = key
            signal.save(update_fields=["topic"])
            moved += 1
    return moved


def attempts_today(source, query, trigger, now):
    return BusinessResearchRun.objects.filter(source=source, query=query, trigger=trigger,
                                              day=timezone.localdate(now)).count()


def recently_done(source, query, days, now):
    """성공한 조사(자동·수동)가 신선 기간 안에 있으면 건너뛴다. 실패는 RETRY_AFTER 뒤에 다시 시도한다
    (공개 API 일시 한도·네트워크 오류 때문에 며칠씩 조사가 비지 않도록)."""
    since = timezone.localdate(now) - timedelta(days=days - 1)
    runs = BusinessResearchRun.objects.filter(source=source, query=query)
    if runs.filter(status="ok", day__gte=since).exists():
        return True
    return runs.filter(trigger="schedule", status="unavailable", started_at__gte=now - RETRY_AFTER).exists()


def run_query(source, query, url, *, kind, topic="", trigger="schedule", now=None, classify_with=None):
    """한 번의 요청. 결과와 실패를 모두 기록한다."""
    now = now or timezone.now()
    run = BusinessResearchRun.objects.create(source=source, query=query[:80], day=timezone.localdate(now),
                                             trigger=trigger, started_at=now)
    try:
        rows, total = PARSERS[source](fetch(url, source))
        if classify_with is not None:
            grouped = {}
            for row in rows:
                grouped.setdefault(classify(row["title"], classify_with), []).append(row)
            saved = sum(store(source, kind, group, topic=key, now=now) for key, group in grouped.items())
        else:
            saved = store(source, kind, rows, topic=topic, now=now)
        run.status, run.items, run.total_hits = "ok", saved, total
    except ResearchError as exc:
        run.status, run.error_code = "unavailable", str(exc)
    except Exception:
        # 예외 문구에는 응답 일부가 섞일 수 있으므로 코드만 남긴다.
        run.status, run.error_code = "unavailable", "PARSE_FAILED"
    run.finished_at = timezone.now()
    run.save(update_fields=["status", "items", "total_hits", "error_code", "finished_at"])
    return run


def complaint_url(phrase, now):
    since = int((now - timedelta(days=365)).timestamp())
    return build_url("hn", {"query": phrase, "tags": "ask_hn", "numericFilters": f"created_at_i>{since}", "hitsPerPage": 30})


def demand_url(word, now):
    since = int((now - timedelta(days=365)).timestamp())
    return build_url("hn", {"query": word, "tags": "story", "numericFilters": f"created_at_i>{since}", "hitsPerPage": 10})


def competition_url(word):
    return build_url("appstore", {"term": word, "entity": "software", "country": "us", "limit": 10})


def github_url(key, day):
    return build_url("github", {"q": GITHUB_QUERIES[key](day), "sort": "stars", "order": "desc", "per_page": 20})


def plan_requests(group, *, now, opportunities, trigger):
    """무엇을 조사할지 정한다. (source, query, url, kind, topic, classify_with)."""
    day = timezone.localdate(now)
    if group == "complaints":
        return [("hn", f"complaint:{key}", complaint_url(phrase, now), "complaint", "", opportunities)
                for key, phrase in COMPLAINT_PHRASES.items()]
    if group == "github":
        return [("github", key, github_url(key, day), "trend", "", None) for key in GITHUB_QUERIES]
    if group == "producthunt":
        return [("producthunt", "feed", build_url("producthunt", {}), "trend", "", opportunities)]
    if group == "cases":
        from .business_cases import app_store_ids
        ids = app_store_ids()
        if not ids:
            return []
        return [("lookup", "cases", build_url("lookup", {"id": ",".join(ids), "country": "us"}), "competitor", "case", None)]
    if group.startswith("opportunity:"):
        key = group.split(":", 1)[1]
        target = next((o for o in opportunities if o.key == key), None)
        if target is None or not target.keywords:
            return []
        word = target.keywords[0]
        return [("appstore", f"competition:{key}", competition_url(word), "competitor", key, None),
                ("hn", f"demand:{key}", demand_url(word, now), "trend", key, None)]
    raise ResearchError("UNKNOWN_GROUP")


def manual_scan(group, *, now=None):
    """사장님이 누른 조사 하나. 출처별 하루 3번까지."""
    from .business_hq_models import BusinessOpportunity
    now = now or timezone.now()
    opportunities = list(BusinessOpportunity.objects.exclude(status="dropped"))
    requests = plan_requests(group, now=now, opportunities=opportunities, trigger="manual")
    if not requests:
        return []
    if attempts_today(requests[0][0], requests[0][1], "manual", now) >= MANUAL_DAILY_LIMIT:
        raise ResearchError("MANUAL_DAILY_LIMIT")
    runs = [run_query(source, query, url, kind=kind, topic=topic, trigger="manual", now=now, classify_with=cw)
            for source, query, url, kind, topic, cw in requests]
    reclassify(opportunities, now=now)
    from .business_opportunity import score_all
    score_all(now=now)
    return runs


def scheduled_scan(*, now=None):
    """리서치 직원이 가동 중일 때만. 한 번 실행에 요청 12개까지, 신선한 조사는 건너뛴다."""
    from .business_hq_models import BusinessOpportunity
    from .models import BusinessJob
    if not BusinessJob.objects.filter(key="agent_research", state="active").exists():
        return {"research_requests": 0}
    now = now or timezone.now()
    opportunities = list(BusinessOpportunity.objects.exclude(status="dropped").order_by("scored_at", "key"))
    budget = PER_RUN_REQUESTS
    runs = []
    groups = ["complaints", "github", "producthunt", "cases"] + [f"opportunity:{o.key}" for o in opportunities]
    for group in groups:
        fresh = FRESH_DAYS["competition" if group.startswith("opportunity:") else group]
        for source, query, url, kind, topic, cw in plan_requests(group, now=now, opportunities=opportunities, trigger="schedule"):
            if budget <= 0:
                break
            if recently_done(source, query, fresh, now):
                continue
            runs.append(run_query(source, query, url, kind=kind, topic=topic, trigger="schedule", now=now, classify_with=cw))
            budget -= 1
    reclassify(opportunities, now=now)
    prune(now)
    return {"research_requests": len(runs), "research_ok": sum(r.status == "ok" for r in runs)}


def prune(now):
    cutoff = now - timedelta(days=KEEP_DAYS)
    old = list(BusinessMarketSignal.objects.filter(observed_at__lt=cutoff, opportunities__isnull=True)
               .values_list("pk", flat=True)[:500])
    BusinessMarketSignal.objects.filter(pk__in=old).delete()
    BusinessResearchRun.objects.filter(started_at__lt=cutoff).delete()


SOURCE_LINKS = {
    "hn": ("Hacker News 공개 검색", "https://hn.algolia.com/api"),
    "github": ("GitHub 공개 검색", "https://docs.github.com/rest/search/search"),
    "producthunt": ("Product Hunt 공개 피드", "https://www.producthunt.com/feed"),
    "appstore": ("App Store 공개 검색", "https://performance-partners.apple.com/search-api"),
    "lookup": ("App Store 앱 정보(참고 사례)", "https://performance-partners.apple.com/search-api"),
    "charts": ("App Store 공식 차트", "https://rss.marketingtools.apple.com/"),
}


def source_health(now=None):
    """출처별 마지막 시도와 결과. 화면에서 '실측'의 날짜를 보여 준다."""
    now = now or timezone.now()
    rows = []
    for key, (label, doc) in SOURCE_LINKS.items():
        if key == "charts":
            from .business_company_models import BusinessWorkItem
            last = BusinessWorkItem.objects.filter(kind="market_chart").order_by("-created_at").first()
            rows.append(dict(key=key, label=label, doc=doc, last_at=last.created_at if last else None,
                             status=("ok" if last and last.payload.get("health") == "ok" else "unavailable") if last else None,
                             items=len((last.payload or {}).get("rows", [])) if last else 0, error=""))
            continue
        last = BusinessResearchRun.objects.filter(source=key).exclude(status="running").first()
        ok = BusinessResearchRun.objects.filter(source=key, status="ok").first()
        rows.append(dict(key=key, label=label, doc=doc, last_at=last.started_at if last else None,
                         status=last.status if last else None, items=last.items if last else 0,
                         error=last.error_code if last else "", last_ok=ok.started_at if ok else None,
                         signals=BusinessMarketSignal.objects.filter(source=key).count()))
    return rows
