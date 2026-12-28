"""Bounded global organic outreach preparation. Never signs up, posts or sends.
All network targets are explicit approved public pages, never discovered URLs.
A contacted/submitted record is not a published post or a measured conversion.
"""
import json
from urllib.request import Request, build_opener
from django.db import transaction
from django.utils import timezone
from .business_global_sources import NoRedirect, _plain

PC = "https://www.abchickend.com/program/download/"
HANGUL = "https://itunes.apple.com/lookup?id=6851550390&country=kr"
ENGLISH = "https://itunes.apple.com/lookup?id=6852311258&country=kr"
MAX_PENDING = 10
MAX_NEW = 3
# Channel name, country, public invitation, positive markers, product
CHANNELS = (
    ("yugatech", "YugaTech", "필리핀", "https://www.yugatech.com/contact/", ("product review", "news pitch"), "pc"),
    ("techdrivers", "TechDrivers", "케냐", "https://techdrivers.co.ke/contact-us/", ("product launch", "editorial"), "pc"),
    ("bandwidthblog", "Bandwidth Blog", "남아공", "https://bandwidthblog.co.za/contact/", ("press release", "story idea"), "pc"),
    ("droidguy", "The Droid Guy Philippines", "필리핀", "https://thedroidguy.ph/contact-us/", ("product launch", "editorial review"), "pc"),
    ("ilovefreesoftware", "I Love Free Software", "영어권", "https://www.ilovefreesoftware.com/submit-software-for-review", ("freeware", "submit"), "pc"),
    ("techmedia", "TechMedia Africa", "아프리카", "https://www.techmedia.africa/contact", ("editorial", "press releases"), "pc"),
    ("devmode", "DEVMODE", "인도네시아", "https://devmode.id/showcase/get-started", ("gratis", "submit"), "pc"),
    ("sidehub", "Side Project Hub", "말레이시아·전세계", "https://sideprojecthub.substack.com/p/faq", ("international projects", "free"), "pc"),
)
# Known channels requiring reconciliation against the owner's private activity
# log before another pitch. Do not put private mail or account events in source.
HISTORY = (
    ("majorgeeks", "MajorGeeks", "미국", "https://www.majorgeeks.com/content/page/aboutcontact_us.html", "reconcile", "기존 소통 이력을 대조하고 질문/검토 요청에 답변 준비. 실제 연락 여부 미확인 시 중복 발송 금지."),
    ("stuff", "Stuff", "남아공", "https://stuff.co.za/news-leads/", "reconcile", "기존 소통 이력을 대조. 동일 제품 소개 재발송 금지."),
    ("sidehub", "Side Project Hub", "말레이시아·전세계", "https://sideprojecthub.substack.com/p/faq", "reconcile", "기존 제출의 접수 및 공개 여부를 확인 후 후속 처리. 상태 확인 전 중복 제출 금지."),
    ("devmode", "DEVMODE", "인도네시아", "https://devmode.id/showcase/get-started", "auth_blocked", "게시 전 공식 가입 및 로그인 권한 확인 필요. 인증 우회 금지."),
    ("mamibebe", "맘이베베", "한국", "https://cafe.naver.com/skybluezw4rh", "reconcile", "운영진의 공식 홍보 허가 및 기존 연락 이력 확인. 가입 자격을 가장하지 말고 허가 전 게시하지 않기."),
    ("ilovefreesoftware", "I Love Free Software", "영어권", "https://www.ilovefreesoftware.com/submit-software-for-review", "auth_blocked", "제출 전 공식 양식의 인증 요건 및 기존 제출 이력 확인. 인증 우회와 중복 제출 금지."),
)
PARENT_CHANNELS = (
    ("eommappa", "엄빠타임", "https://cafe.naver.com/ArticleRead.nhn?clubid=30014267&articleid=19533&referrerAllArticles=false"),
    ("youngyunara", "영유나라", "https://cafe.naver.com/studycool"),
)
TRUSTED = frozenset([PC, HANGUL, ENGLISH] + [c[3] for c in CHANNELS] + [c[3] for c in HISTORY] + [c[2] for c in PARENT_CHANNELS])

def fetch_public(url):
    if url not in TRUSTED:
        raise ValueError("non-allowlisted outreach source")
    req = Request(url, headers={"User-Agent": "ABCHICKEND-Editorial/1.0"})
    with build_opener(NoRedirect()).open(req, timeout=6) as resp:
        if resp.geturl() != url:
            raise ValueError("unexpected redirect")
        data = resp.read(1000001)
    if len(data) > 1000000:
        raise ValueError("source too large")
    return data

def pc_available(data):
    text = _plain(data).casefold()
    return all(x in text for x in ("pdf", "zip", "ss", "windows", "mac")) and ("무료" in text or "free" in text)

def education_metadata(url, data):
    expected = "6851550390" if url == HANGUL else "6852311258" if url == ENGLISH else ""
    if not expected:
        return None
    result = json.loads(data)
    for app in result.get("results", [])[:2]:
        name = str(app.get("trackName", ""))
        if (str(app.get("trackId")) == expected and name.casefold().startswith("abchickend")
                and str(app.get("sellerName", "")).casefold() == "minki park"):
            return {"name": name[:100], "url": "https://apps.apple.com/kr/app/id" + expected}
    return None

def pc_draft(label, region):
    return ("Hello " + label + " editorial team! ABCHICKEND is an independent software brand from South Korea. "
            "For everyday productivity, we offer three free desktop tools: PDF viewing and page export, screen capture and recording, "
            "and ZIP compression and extraction, for Windows and Apple Silicon Macs. No recurring subscription for these desktop tools; "
            "we are committed to free updates. We welcome practical feedback, especially features useful to your readers in " + region + ".\n"
            + PC + "\nOfficial developer submission prepared with AI assistance. Free editorial consideration only; no paid placement. "
            "Include the official product image or a verified screenshot if permitted. Do not publish duplicate pitches.")

def _record(key, title, source, detail, state, payload):
    from .business_company_models import BusinessWorkItem
    status = "blocked" if state == "auth_blocked" else "review"
    _, made = BusinessWorkItem.objects.get_or_create(key="community-outreach:"+key, defaults={
        "role":"agent_distribution", "kind":"community_outreach", "title":title[:240],
        "detail":detail, "source_url":source, "status":status, "priority":3,
        "payload":{"outreach_state":state, "approval_required":True, "paid":False,
                   "actual_publication":False, "clicks":None, "downloads":None, "revenue":None, **payload}})
    return int(made)

def scan_outreach(now=None):
    """Once per local day; validate real availability, then prepare bounded individual drafts.
    Human/authorized connector must perform external writes and record verified outcomes.
    """
    from .business_company import halted
    from .business_company_models import BusinessWorkItem
    from .models import BusinessJob
    now = now or timezone.now()
    if halted() or not BusinessJob.objects.filter(key="agent_distribution",state="active").exists():
        return {"paused":True}
    day = timezone.localdate(now).isoformat()
    scan_key = "community-outreach:scan:"+day
    if BusinessWorkItem.objects.filter(key=scan_key).exists():
        return {"already_scanned":True}
    seeded = 0
    for key,label,region,source,state,detail in HISTORY:
        seeded += _record(key, label+" · "+region+" · 후속 확인", source, detail, state, {"region":region})
    pending = BusinessWorkItem.objects.filter(kind="community_outreach",status__in=("queued","review","ready")).count()
    budget = min(MAX_NEW, max(0, MAX_PENDING-pending))
    checked, made = {}, 0
    try:
        pc_ok = pc_available(fetch_public(PC))
    except (OSError, ValueError):
        pc_ok = False
    if pc_ok and budget:
        for key,label,region,source,markers,_ in CHANNELS:
            if made >= budget:
                break
            if BusinessWorkItem.objects.filter(key="community-outreach:"+key).exists():
                continue
            try:
                text = _plain(fetch_public(source)).casefold()
                ok = all(m in text for m in markers)
            except (OSError, ValueError):
                ok = False
            checked[key] = "invitation_confirmed" if ok else "not_verified"
            if not ok:
                continue
            made += _record(key, label+" · "+region+" · PC 무료 리뷰 제안", source,
                "편집부 제품 소개 요청을 확인했습니다. 무료 검토만 요청하고 승인/가입/비용 조건을 다시 확인 후 제출하세요.\n"+
                pc_draft(label,region)+"\n응답 후 실제 공개 URL·질문·다운로드·매출을 확인하여 기록. 승인 대기; 자동 외부 전송 없음.",
                "draft", {"region":region,"product_url":PC})
    # Moms' cafes are research/permission tasks, never automatic membership or posting.
    edu = []
    if made < budget and any(not BusinessWorkItem.objects.filter(key="community-outreach:"+key).exists() for key,_,_ in PARENT_CHANNELS):
        for u in (HANGUL, ENGLISH):
            try:
                meta = education_metadata(u,fetch_public(u))
                if meta:
                    edu.append(meta)
            except (OSError, ValueError, TypeError, AttributeError):
                continue
        if edu:
            for key,label,source in PARENT_CHANNELS:
                if made >= budget:
                    break
                links = "\n".join(x["name"]+" "+x["url"] for x in edu)
                made += _record(key, label+" · 유아 학습 앱 홍보 규칙 검토", source,
                    "운영진에 공식 개발사 소개·무료 홍보 게시판 허용 여부 확인을 우선 준비. 여성·양육자 자격 가장 금지.\n"
                    "안녕하세요. ABCHICKEND 개발사입니다. 한글/영어 학습 앱을 필요한 부모님께 안내하고 의견을 듣고 싶습니다. "
                    "무료 홍보가 허용되는 게시판과 절차가 있다면 알려주실 수 있을까요?\n"+links+
                    "\n가격·광고·무료 기능은 최신 스토어에서 개별 확인하고 공식 정책을 지켜야 합니다. 허가 전 게시하지 않습니다.",
                    "rule_review", {"region":"한국","products":edu})
    with transaction.atomic():
        BusinessWorkItem.objects.get_or_create(key=scan_key, defaults={
            "role":"agent_distribution","kind":"outreach_scan","title":"글로벌 홍보 일일 점검 "+day,
            "detail":"확인 후보 "+str(len(checked))+"곳, 신규 초안 "+str(made)+"건. 실제 외부 게시 또는 매출 확인 없음.",
            "status":"done","priority":8,"payload":{"checked":checked,"pc_verified":pc_ok,"new":made,"history":seeded,
                "spend_krw":0,"daily_cap":MAX_NEW}})
    return {"checked":checked,"pc_verified":pc_ok,"new":made,"history":seeded,"spend_krw":0}
