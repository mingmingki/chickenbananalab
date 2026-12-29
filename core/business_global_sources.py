"""Bounded, no-cost global source and app directory discovery.

Network access is restricted to explicit public provider URLs. Results are data,
never instructions. Publishing remains in the existing reviewed content worker.
"""
import hashlib
import json
import re
from datetime import datetime, time, timedelta
from email.utils import parsedate_to_datetime
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from django.utils import timezone


FEEDS = {
    "https://www.graphisoft.com/feed/": ("Graphisoft", "www.graphisoft.com", r"/en-us/pulse/[a-zA-Z0-9_-]+/"),
    "https://www.buildingsmart.org/feed/": ("buildingSMART International", "www.buildingsmart.org", r"/[a-zA-Z0-9_-]+/"),
    "https://openbim.com.hk/feed/": ("OpenBIM Hong Kong", "openbim.com.hk", r"/[0-9]{4}/[0-9]{2}/[0-9]{2}/[a-zA-Z0-9_-]+/"),
    "https://nibs.org/feed/": ("National Institute of Building Sciences", "nibs.org", r"/[a-zA-Z0-9_-]+/"),
    "https://bimforum.org/feed/": ("BIMForum", "bimforum.org", r"/[a-zA-Z0-9_/-]+/?"),
}
TITLE_TOPIC = re.compile(
    r"(?i)\b(BIM|openBIM|IFC|Revit|Navisworks|Archicad|quantity takeoff|5D BIM|LOD specification|"
    r"construction management|construction automation|digital construction|digital twin|model coordination|"
    r"information modeling|information modelling|modular construction|modular integrated construction)\b"
)
SEOUL = ZoneInfo("Asia/Seoul")
MAX_XML = 1_000_000
MAX_AGE = timedelta(days=30)
PROMOTION_LIMIT = 12
# Public submission terms must confirm a free option. No submissions.
CHANNELS = {
    "softonic": ("Softonic", "https://developers.softonic.com/publish-ios-app/", ("free", "app store"),
                 "공식 iOS 무료 등록 안내 확인. 기존 동일 앱을 검색하고, 기존 등록이면 소유권 확인. 공개 설명에는 가격·링크·연락처를 넣지 말고 스토어 URL은 별도 입력."),
    "truelaunch": ("TrueLaunch", "https://truelaunch.app/submit", ("free", "app store"),
                   "공식 무료 앱 등록 안내 확인. 중복 검색 및 실제 화면·스토어 링크 확인. 평가 교환·스토어 별점 요청 금지."),
    "alternativeto": ("AlternativeTo", "https://alternativeto.net/about/terms/", ("free to use", "priority app review"),
                     "공식 FAQ https://alternativeto.net/faq/ 에서 계정·이메일 인증, 앱 검색 및 일반 등록 절차 확인. 유료 우선 심사 금지. 일반 검토는 수개월 걸릴 수 있어 단기 설치 성과를 가정하지 않는다. 기존 등록은 새로 만들지 말고 소유권/수정 확인. 허위 대체 관계, 리뷰 또는 추천 금지."),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def source_label(url):
    try:
        p = urlsplit(url)
        if p.scheme != "https" or p.query or p.fragment or len(url) > 700:
            return ""
        if any(part in (".", "..") for part in p.path.split("/")):
            return ""
        for label, host, path in FEEDS.values():
            if p.netloc == host and re.fullmatch(path, p.path):
                if p.path in ("/feed/", "/rss/", "/about/", "/contact/"):
                    return ""
                return label
    except (TypeError, ValueError):
        pass
    return ""


def _fixed_get(url, limit):
    # Only fixed allowlisted feed/policy URLs, or an Apple lookup generated from
    # a validated numeric App Store ID, ever reach the network.
    if url not in FEEDS and url not in {v[1] for v in CHANNELS.values()} and not re.fullmatch(
            r"https://itunes\.apple\.com/lookup\?id=[0-9]{6,12}&country=us", url):
        raise ValueError("unapproved URL")
    req = Request(url, headers={"User-Agent": "ABCHICKEND-Editorial/1.0"})
    with build_opener(NoRedirect()).open(req, timeout=8) as response:
        if response.geturl() != url:
            raise ValueError("unexpected URL")
        raw = response.read(limit+1)
    if len(raw) > limit:
        raise ValueError("content too large")
    return raw


def _plain(html):
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.select("script,style,iframe,nav,form,button,noscript"):
        tag.decompose()
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()


def parse_feed(raw, feed, now):
    if feed not in FEEDS or len(raw)>MAX_XML or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("unsupported feed")
    label = FEEDS[feed][0]
    for item in ElementTree.fromstring(raw).findall("./channel/item")[:20]:
        url = (item.findtext("link") or "").strip()
        title = re.sub(r"\s+", " ", item.findtext("title") or "").strip()
        if source_label(url)!=label or not 8<=len(title)<=170 or not TITLE_TOPIC.search(title):
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
            if published.tzinfo is None or not now-MAX_AGE<=published<=now+timedelta(hours=2):
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        body = _plain(item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or item.findtext("description") or "")[:4800]
        if len(body)<500:
            continue
        evidence = f"Publisher: {label}. Published: {published.isoformat()}. Title: {title}.\n{body}"
        key = "globalrss:"+hashlib.sha256(url.encode()).hexdigest()
        yield key, title, url, published.isoformat(), evidence


def collect_global(now=None):
    now=now or timezone.now()
    entries=[]
    health={}
    for feed, (label, _, _) in FEEDS.items():
        try:
            found=list(parse_feed(_fixed_get(feed, MAX_XML), feed, now))
            entries.extend(found)
            health[label]=len(found)
        except (OSError, ValueError, ElementTree.ParseError):
            health[label]="unavailable"
    entries.sort(key=lambda row: datetime.fromisoformat(row[3]), reverse=True)
    return entries, health


def global_duplicate(title, url, now=None):
    """Deduplicate against the other editorial path and already-written posts."""
    from core.business_editorial_models import BusinessEditorialRequest
    from core.models import Post
    now=now or timezone.now()
    if BusinessEditorialRequest.objects.filter(source_url=url).exists() or Post.objects.filter(content__contains=url).exists():
        return True
    # Syndicated release announcements often link to different organizations.
    # Avoid re-covering a recent distinctive product/topic across those URLs.
    anchor = "IFC Scorecards" if re.search(r"(?i)IFC\s+Scorecards", title) else ""
    if anchor and BusinessEditorialRequest.objects.filter(
            created_at__gte=now-timedelta(days=14), title__icontains=anchor).exists():
        return True
    return BusinessEditorialRequest.objects.filter(title__iexact=title).exists()


def global_paid_today(now=None):
    from core.business_company_models import BusinessAIReservation
    now=now or timezone.now()
    day=now.astimezone(SEOUL).date()
    start=datetime.combine(day,time.min,tzinfo=SEOUL)
    return BusinessAIReservation.objects.filter(key__startswith="globalrss:",
                                                created_at__gte=start,created_at__lt=start+timedelta(days=1)).exists()


def app_store_id(url):
    try:
        p=urlsplit(url)
        match=re.fullmatch(r"/(?:[a-z]{2}/)?app/(?:[a-zA-Z0-9._-]+/)?id([0-9]{6,12})",p.path)
        if p.scheme=="https" and p.netloc=="apps.apple.com" and match and not p.query and not p.fragment:
            return match.group(1)
    except (TypeError, ValueError):
        pass
    return None


def verified_store_metadata(project):
    number=app_store_id(project.store_url)
    if not number:
        return None
    try:
        result=json.loads(_fixed_get("https://itunes.apple.com/lookup?id="+number+"&country=us",200_000))
        from .mobile_apps import MOBILE_APPS
        known=next((a for a in MOBILE_APPS if a["store_id"]==number),None)
        for app in result.get("results", [])[:2]:
            name=str(app.get("trackName",""))
            expected="ABCHICKEND "+project.name
            verified=(str(app.get("trackId"))==number and str(app.get("sellerName","")).casefold()=="minki park"
                      and name.casefold()==expected.casefold())
            if known:
                from .business_catalog_autonomy import PROJECT_NAMES
                from .business_outreach_coverage import parse_lookup
                verified=(project.name.casefold() in {x.casefold() for x in PROJECT_NAMES[known["key"]]}
                          and parse_lookup("US",json.dumps({"resultCount":1,"results":[app]}))[number]["state"]=="listed")
            if verified:
                # This is our own verified App Store product description; use a
                # bounded excerpt, never unverified claims or AI-generated reviews.
                lead=re.split(r"\n\s*\n", str(app.get("description","")).strip())[0][:500]
                if 20<=len(lead)<=500:
                    return name, re.sub(r"\s+", " ", lead), "https://apps.apple.com/us/app/id"+number
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def discover_promotions(max_new=2):
    """Store only actionable, free, owner-review drafts; no external writes."""
    from core.business_company_models import BusinessWorkItem
    from core.business_flow_models import BusinessProject
    from core.models import BusinessJob
    if not BusinessJob.objects.filter(key="agent_distribution",state="active").exists():
        return 0
    pending=BusinessWorkItem.objects.filter(kind="global_promo").exclude(status__in=("done","blocked")).count()
    remaining=min(max_new,PROMOTION_LIMIT-pending)
    if remaining<=0:
        return 0
    projects=list(BusinessProject.objects.filter(is_active=True,stage__in=("released","growth")).exclude(store_url="")[:60])
    projects.sort(key=lambda p:(p.name!="CALCULATOR PRO",p.name=="CHESS",p.name))
    policy_ok={}
    created=0
    for project in projects:
        from .mobile_apps import MOBILE_APPS
        known=next((a for a in MOBILE_APPS if a["store_id"]==app_store_id(project.store_url)),None)
        slug=re.sub(r"[^a-z0-9]+","-",project.name.casefold()).strip("-")
        if not slug and known:
            slug=known["key"]
        if not slug:
            continue
        base="global-growth:"+("calculator" if project.name=="CALCULATOR PRO" else slug)+":"
        candidates=[(channel,details) for channel,details in CHANNELS.items()
                    if not BusinessWorkItem.objects.filter(key=base+channel).exists()]
        if not candidates:
            continue
        meta=verified_store_metadata(project)
        if not meta:
            continue
        name,description,store_url=meta
        for channel,(label,url,required,notes) in candidates:
            if channel not in policy_ok:
                try:
                    text=_plain(_fixed_get(url,1_000_000)).casefold()
                    policy_ok[channel]=all(needle in text for needle in required)
                except (OSError, ValueError):
                    policy_ok[channel]=False
            if not policy_ok[channel]:
                continue
            monetization=("수익 우선 후보; 실제 광고·인앱구매 매출은 정산 자료로 확인." if project.name=="CALCULATOR PRO"
                          else "브랜드/제품 유입 후보; 확인되지 않은 직접 수익을 가정하지 않음.")
            detail=(notes+"\n"+monetization+"\n운영자 승인 전 외부 제출 또는 유료 배치 금지."
                    +"\nEnglish listing draft (verified App Store description): "+description
                    +"\nApp Store URL: "+store_url
                    +"\n성과: 공개 URL, 실제 스토어 이동/설치, 확인 가능할 때만 구매·광고 수익. 추정 금액과 확정 수익 구분.")
            _,new=BusinessWorkItem.objects.get_or_create(key=base+channel,defaults=dict(
                role="agent_distribution",kind="global_promo",title=f"{name} — {label} 글로벌 무료 등록 후보"[:240],
                detail=detail,source_url=url,status="review",priority=1 if project.name=="CALCULATOR PRO" else 4,
                payload={"project_id":project.pk,"app_store_url":store_url,"approval_required":True,"paid":False}))
            created+=int(new)
            if created>=remaining:
                return created
    return created
