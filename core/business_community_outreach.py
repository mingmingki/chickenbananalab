"""Bounded global organic outreach preparation. Never signs up, posts or sends.
All network targets are explicit approved public pages, never discovered URLs.
A contacted/submitted record is not a published post or a measured conversion.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request, build_opener
from django.db import transaction
from django.utils import timezone
from .business_global_sources import NoRedirect, _plain

PC = "https://www.abchickend.com/program/download/"
HANGUL = "https://itunes.apple.com/lookup?id=6851550390&country=kr"
ENGLISH = "https://itunes.apple.com/lookup?id=6852311258&country=kr"
MAX_PENDING = 40
MAX_NEW = 10
CALC = "https://itunes.apple.com/lookup?id=6846139109&country=us"
COMPRESS = "https://itunes.apple.com/lookup?id=6850429385&country=us"
CAM_MY = "https://itunes.apple.com/lookup?id=6849810116&country=my"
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
    ("softonic","Softonic Publishing Center","전세계·다국어","https://developers.softonic.com/help/getting-started/",["registration is free","windows","ios"],"both"),
    ("appsafari","AppSafari","영어권·전세계","https://appsafari.com/submit/",["reviews are free","app developer"],"ios"),
    ("openmac","OpenMac","전세계·macOS","https://openmac.dev/about/",["free","submit a tool","mac-compatible"],"pc"),
    ("freesoftwarex","FreeSoftwareX","전세계","https://www.freesoftwarex.com/submit.html",["listing is free","official website"],"pc"),
    ("techrationale","TechRationale","전세계","https://techrationale.com/product-submissions/",["developers","editorial consideration"],"pc"),
    ("mado","窓の杜","일본","https://forest.watch.impress.co.jp/info/sakusya/sakusya3.html",["作者様","ソフト公開","無料"],"pc"),
    ("sooftware","Sooftware","전세계·다국어","https://www.sooftware.com/submit",["windows","mac","submit"],"pc"),
    ("smartphone_my","Smartphone Malaysia","말레이시아","https://www.smartphone.com.my/contact-us/",["product reviews","press releases"],"ios_my"),
    ("businesstech_ng","BusinessTech Nigeria","나이지리아","https://businesstech.ng/submit-a-tip/",["upcoming product","software","editorial"],"research"),
    ("techwoof","Techwoof Africa","케냐·아프리카","https://techwoofafrica.com/contact-us/",["story pitches","african tech readers"],"research"),
    ("techreviewafrica","Tech Review Africa","가나·아프리카","https://techreviewafrica.com/contact",["news items","african continent"],"research"),
    ("afritechconnect","Afritech Connect","아프리카","https://afritechconnect.com/about",["how-to guides","collaboration idea"],"research"),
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
TRUSTED = frozenset([PC, HANGUL, ENGLISH, CALC, COMPRESS, CAM_MY] + [c[3] for c in CHANNELS] + [c[3] for c in HISTORY] + [c[2] for c in PARENT_CHANNELS])

# Logical desks share one distribution worker, one budget and one approval queue.
REGIONAL_DESKS = (
    ("east_asia","동아시아",("한국","일본","대만","홍콩","마카오","몽골","중국","동아시아")),
    ("southeast_asia","동남아시아",("필리핀","인도네시아","베트남","태국","말레이시아","싱가포르","미얀마","캄보디아","라오스","브루나이","동티모르","동남아")),
    ("south_asia","남아시아",("인도","파키스탄","방글라데시","스리랑카","네팔","부탄","몰디브","남아시아")),
    ("middle_east_central","중동·중앙아시아",("중동","중앙아시아","사우디","아랍에미리트","카타르","이스라엘","튀르키예","카자흐","우즈베크","쿠웨이트","오만","바레인","요르단","레바논","이라크","아제르바이잔","아르메니아","조지아","키르기스","타지크","투르크메니")),
    ("north_africa","북아프리카",("북아프리카","이집트","모로코","알제리","튀니지","리비아","수단","서사하라")),
    ("sub_saharan","사하라 이남 아프리카",("아프리카","남아공","케냐","가나","나이지리아","탄자니아","우간다","르완다","세네갈","에티오피아","카메룬","콩고","앙골라","잠비아","짐바브웨","보츠와나","모잠비크","마다가스카르")),
    ("europe","유럽",("유럽","영국","프랑스","독일","스페인","포르투갈","이탈리아","네덜란드","스웨덴","노르웨이","덴마크","핀란드","폴란드","오스트리아","스위스","벨기에","아일랜드","그리스","체코","헝가리","루마니아","우크라이나")),
    ("north_america","북미",("북미","미국","캐나다")),
    ("latin_america","중남미·카리브",("중남미","라틴","카리브","멕시코","브라질","아르헨티나","칠레","콜롬비아","페루","코스타리카","파나마","우루과이","에콰도르")),
    ("oceania","오세아니아",("오세아니아","호주","뉴질랜드","피지","태평양")),
)
DESK_LABELS = {key:label for key,label,_ in REGIONAL_DESKS}
DESK_LABELS["global"] = "글로벌 홍보 총괄"

def regional_desk(region):
    raw = str(region or "").strip()
    # Match longer regional terms first; mixed global-local regions have one owner.
    matches = [(len(t),key) for key,_,terms in REGIONAL_DESKS for t in terms if t in raw]
    return max(matches)[1] if matches else "global"

def sync_regional_desks(now=None):
    """Backfill team ownership and durable dashboard work queues without external writes."""
    from .business_company import halted
    from .business_company_models import BusinessWorkItem
    from .models import BusinessJob
    if halted() or not BusinessJob.objects.filter(key="agent_distribution",state="active").exists():
        return {"paused":True}
    now = now or timezone.now()
    totals = {key:{"channels":0,"review":0,"ready":0,"blocked":0,"follow_up":0,"published_verified":0} for key in DESK_LABELS}
    with transaction.atomic():
        for item in BusinessWorkItem.objects.filter(kind="community_outreach").select_for_update():
            p = dict(item.payload or {})
            key = regional_desk(p.get("region"))
            if p.get("regional_desk") != key:
                p["regional_desk"] = key
                p["regional_desk_label"] = DESK_LABELS[key]
                item.payload = p
                item.save(update_fields=["payload"])
            stats = totals[key]
            stats["channels"] += 1
            if item.status in ("review","ready","blocked"):
                stats[item.status] += 1
            if p.get("outreach_state") == "reconcile":
                stats["follow_up"] += 1
            if p.get("outreach_state")=="published" and p.get("actual_publication") is True and p.get("publication_url"):
                stats["published_verified"] += 1
        for key,label in DESK_LABELS.items():
            stats = totals[key]
            scope = "중복 디렉터리 관리·지역팀 통합" if key=="global" else "관할 국가 순환 조사·현지어 홍보·규칙/앱 가용성 검증"
            detail = (scope+" | 등록 채널 "+str(stats["channels"])+"곳 · 검토 "+str(stats["review"])+" · 승인 "+str(stats["ready"])+" · 차단 "+str(stats["blocked"])+" · 공개 증빙 "+str(stats["published_verified"])+"건. "
                      +"현재 등록 채널이 없으면 신규 발굴 대상입니다. 173개국 실제 검토 완료로 간주하지 않습니다. 공통 승인·월 예산 한도 적용.")
            BusinessWorkItem.objects.update_or_create(key="community-outreach:desk:"+key,defaults={
                "role":"agent_distribution","kind":"outreach_team","title":"지역 담당 · "+label,
                "detail":detail,"status":"queued","priority":6,
                "payload":{"regional_desk":key,"regional_desk_label":label,"stats":stats,"scope":scope,
                           "updated_at":now.isoformat(),"independent_worker":False,"external_writes":0}})
    return totals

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
        if (str(app.get("trackId")) == expected and (name.casefold().startswith("abchickend")
                or (expected=="6852311258" and app.get("bundleId")=="com.abchickend.english"))
                and str(app.get("sellerName", "")).casefold() == "minki park"):
            return {"name": name[:100], "url": "https://apps.apple.com/kr/app/id" + expected}
    return None

def ios_metadata(url, data):
    targets = {CALC: ("6846139109","us"), COMPRESS: ("6850429385","us"), CAM_MY: ("6849810116","my")}
    if url not in targets:
        return None
    expected,country = targets[url]
    for app in json.loads(data).get("results",[])[:2]:
        name = str(app.get("trackName",""))
        if (str(app.get("trackId"))==expected and name.casefold().startswith("abchickend")
                and str(app.get("sellerName","")).casefold()=="minki park"):
            return {"name":name[:100],"url":"https://apps.apple.com/"+country+"/app/id"+expected,"country":country}
    return None

def _check(channel):
    try:
        content = _plain(fetch_public(channel[3])).casefold()
        return channel[0],"invitation_confirmed" if all(m in content for m in channel[4]) else "not_verified"
    except (OSError, ValueError):
        return channel[0],"not_verified"

def _app(url):
    try:
        return ios_metadata(url,fetch_public(url))
    except (OSError,ValueError,AttributeError,TypeError):
        return None

def ios_draft(label, region, apps):
    return ("Hello "+label+" team! ABCHICKEND is an independent developer from South Korea. "
            "We would welcome independent feedback from readers in "+region+" on our currently listed iOS apps:\n"
            +"\n".join(x["name"]+" "+x["url"] for x in apps)
            +"\nPlease check local pricing, availability and optional purchases at the official store. "
            "We seek free editorial consideration only, no paid placement or guaranteed positive coverage. AI-assisted official developer introduction.")

def pc_draft(label, region):
    if region == "일본":
        return ("窓の杜編集部様、韓国の個人開発ブランドABCHICKENDです。"
                "PDF閲覧・ページ抽出、画面キャプチャー・録画、ZIP圧縮・解凍の無料ツールをご紹介します。"
                "WindowsとApple Silicon Mac向け。サブスクリプション不要、無料アップデートを継続する方針です。"
                "最新バージョン・公開日・対応OSを公式サイトから確認してご検討ください。"
                "有料広告ではなく独立した編集判断を希望します。AIの支援を受けた開発者からの紹介です。\n"+PC)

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
                   "actual_publication":False, "clicks":None, "downloads":None, "revenue":None, **payload,
                   "regional_desk":regional_desk(payload.get("region")),
                   "regional_desk_label":DESK_LABELS[regional_desk(payload.get("region"))]}})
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
    from .business_outreach_coverage import scan_country_coverage
    coverage = scan_country_coverage(now)
    day = timezone.localdate(now).isoformat()
    scan_key = "community-outreach:scan:v2:"+day
    if BusinessWorkItem.objects.filter(key=scan_key).exists():
        return {"already_scanned":True,"country_coverage":coverage}
    seeded = 0
    for key,label,region,source,state,detail in HISTORY:
        seeded += _record(key, label+" · "+region+" · 후속 확인", source, detail, state, {"region":region})
    pending = BusinessWorkItem.objects.filter(kind="community_outreach",status__in=("queued","review","ready")).count()
    previous = BusinessWorkItem.objects.filter(key="community-outreach:scan:"+day).first()
    previous_new = int((previous.payload or {}).get("new",0)) if previous else 0
    budget = min(max(0,MAX_NEW-previous_new), max(0,MAX_PENDING-pending))
    checked, made = {}, 0
    existing = set(BusinessWorkItem.objects.filter(kind="community_outreach").values_list("key",flat=True))
    by_desk = {}
    for c in CHANNELS:
        if "community-outreach:"+c[0] not in existing:
            by_desk.setdefault(regional_desk(c[2]), []).append(c)
    candidates = []
    while any(by_desk.values()) and len(candidates)<24:
        for group in by_desk.values():
            if group and len(candidates)<24:
                candidates.append(group.pop(0))
    try:
        pc_ok = pc_available(fetch_public(PC)) if budget else False
    except (OSError, ValueError):
        pc_ok = False
    products = {}
    if budget and candidates:
        with ThreadPoolExecutor(max_workers=4) as pool:
            checked = dict(pool.map(_check,candidates))
            urls = set()
            if any(c[-1] in ("ios","both") and checked[c[0]]=="invitation_confirmed" for c in candidates):
                urls.update((CALC,COMPRESS))
            if any(c[-1]=="ios_my" and checked[c[0]]=="invitation_confirmed" for c in candidates):
                urls.add(CAM_MY)
            ordered = sorted(urls)
            products = dict(zip(ordered,pool.map(_app,ordered)))
    reserve = min(max(0,budget-1),2,sum("community-outreach:"+p[0] not in existing for p in PARENT_CHANNELS))
    for key,label,region,source,markers,product in candidates:
        if made >= budget-reserve or checked.get(key)!="invitation_confirmed":
            continue
        app_urls = (CAM_MY,) if product=="ios_my" else (CALC,COMPRESS)
        apps = [products[u] for u in app_urls if products.get(u)] if product in ("ios","ios_my","both") else []
        pc = product in ("pc","both","research") and pc_ok
        if not pc and not apps:
            continue
        state = "rule_review" if product=="research" else "draft"
        note = "공식 안내 및 제품 확인. 기존 등록·접촉, 무료 조건·실제 버전·라이선스·계정/약관 조건 검증 후 승인. 외부 자동 전송 없음."
        if key=="softonic":
            note += " 기존 등록 검색·공식 개발자 소유권과 등록 절차 먼저 확인. 18개 언어 등록은 플랫폼 안내 기준."
        if key=="businesstech_ng":
            note += " 수신 이메일 도메인 불일치 검증 필요."
        if state=="rule_review":
            detail = note+"\n아프리카 현지 독자에 대한 실제 뉴스 관련성·허용 여부 조사. 일반 광고를 뉴스로 위장하지 않으며 확인 전 연락하지 않음."
        else:
            detail = note+"\n"+(pc_draft(label,region)+"\n" if pc else "")+(ios_draft(label,region,apps) if apps else "")
        made += _record(key,label+" · "+region+" · "+("규칙 조사" if state=="rule_review" else "제품 소개 검토"),
                        source,detail,state,{"region":region,"product_url":PC if pc else apps[0]["url"],
                        "products":apps,"pc_verified":pc,"source_checked_at":now.isoformat(),"next_action":note})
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
    desk_totals = sync_regional_desks(now)
    states = {}
    for status,payload in BusinessWorkItem.objects.filter(kind="community_outreach").values_list("status","payload"):
        p = payload or {}
        state = p.get("outreach_state","unknown")
        marker = "published_verified" if (state=="published" and p.get("actual_publication") is True and p.get("publication_url")) else ("approved_ready" if status=="ready" else state)
        states[marker] = states.get(marker,0)+1
    with transaction.atomic():
        BusinessWorkItem.objects.get_or_create(key=scan_key, defaults={
            "role":"agent_distribution","kind":"outreach_scan","title":"글로벌 홍보 일일 점검 "+day,
            "detail":"확인 후보 "+str(len(checked))+"곳, 공식 안내 확인 "+str(sum(v=="invitation_confirmed" for v in checked.values()))+"곳, 신규 검토 "+str(made)+"건. 이번 실행 외부 게시/판매 없음.",
            "status":"done","priority":8,"payload":{"checked":checked,"pc_verified":pc_ok,"new":made,"history":seeded,
                "spend_krw":0,"daily_cap":MAX_NEW,"pending_cap":MAX_PENDING,"states":states,"regional_desks":desk_totals,"country_coverage":coverage,"previous_new":previous_new,"external_writes":0}})
    return {"checked":checked,"pc_verified":pc_ok,"new":made,"history":seeded,"spend_krw":0,"states":states,"external_writes":0,"catalog_size":len(CHANNELS),"regional_desks":desk_totals,"country_coverage":coverage}
