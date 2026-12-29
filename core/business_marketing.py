"""9차 글로벌 마케팅: 국가별 무료 채널, 한국어·영어 문구, SEO, 블로그·쇼츠 기획, 채널 성과.

외부 채널에 올리는 일은 하지 않는다. 문구는 '승인 전' 초안으로 만들고, 사장님이 승인해야
추적 링크가 켜진다. 올린 뒤에는 사장님이 주소를 적는다. 유료 광고 채널은 목록에 넣지 않는다.
"""
import re
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone

from .business_hq_models import BusinessCampaign, BusinessCampaignDay, BusinessMarketingKit, new_code

MAIN_ORIGIN = "https://www.abchickend.com"
TARGET_HOSTS = {"www.abchickend.com", "abchickendblog.com", "www.abchickendblog.com", "apps.apple.com"}
COUNTRIES = {"KR": "한국", "US": "미국", "JP": "일본", "GB": "영국"}
B2B = {"업무 자동화", "웹 SaaS", "건설·BIM", "업무 문서", "크리에이터 커머스", "콘텐츠 자동화"}
DEV = {"업무 자동화", "웹 SaaS", "콘텐츠 자동화"}

# (key, 나라, 이름, 언어, 종류, 맞는 분야 또는 "*", 규칙, 규칙 주소). 모두 무료로 올릴 수 있는 채널.
CHANNELS = [
    ("naver_blog", "KR", "네이버 블로그", "ko", "blog", "*", "직접 만든 앱임을 밝히고, 써 보지 않은 후기는 쓰지 않는다.", "https://blog.naver.com/"),
    ("naver_cafe", "KR", "네이버 카페 (관련 카페)", "ko", "community", "*", "카페마다 홍보 게시판·규칙을 먼저 확인한다. 규칙이 없으면 올리지 않는다.", "https://section.cafe.naver.com/"),
    ("disquiet", "KR", "디스콰이엇 (메이커 커뮤니티)", "ko", "community", "*", "만든 사람의 이야기와 배운 점 위주. 투표 요청 금지.", "https://disquiet.io/"),
    ("instagram_kr", "KR", "인스타그램", "ko", "social", "*", "광고성 게시물은 표시. 실제 화면만 쓴다.", "https://help.instagram.com/"),
    ("youtube_shorts_kr", "KR", "유튜브 쇼츠", "ko", "shorts", "*", "실제 앱 화면 녹화와 AI 음성 표시.", "https://support.google.com/youtube/"),
    ("naver_search", "KR", "네이버 서치어드바이저 (검색 등록)", "ko", "seo", "*", "사이트맵·소개 페이지 제출. 게시물 없음.", "https://searchadvisor.naver.com/"),
    ("product_hunt", "US", "Product Hunt", "en", "launch", "*", "직접 만든 제품만, 투표 요청 금지. 하루 한 번 출시.", "https://www.producthunt.com/launch"),
    ("show_hn", "US", "Hacker News · Show HN", "en", "community", DEV, "바로 써 볼 수 있어야 한다. 투표·댓글 요청 금지.", "https://news.ycombinator.com/showhn.html"),
    ("reddit", "US", "Reddit (관련 서브레딧)", "en", "community", "*", "서브레딧마다 자기 홍보 규칙 확인. 규칙 없으면 올리지 않는다.", "https://www.redditinc.com/policies/content-policy"),
    ("indie_hackers", "US", "Indie Hackers", "en", "community", "*", "만든 과정과 숫자 공유. 숫자는 실제 값만.", "https://www.indiehackers.com/"),
    ("x_en", "US", "X (영어)", "en", "social", "*", "개발 과정 공유. 자동 게시 금지.", "https://help.x.com/"),
    ("youtube_shorts_en", "US", "YouTube Shorts (English)", "en", "shorts", "*", "실제 화면 녹화.", "https://support.google.com/youtube/"),
    ("alternativeto", "US", "AlternativeTo", "en", "directory", "*", "무료 일반 등록만. 허위 대체 관계·리뷰 금지.", "https://alternativeto.net/faq/"),
    ("google_search", "US", "Google Search Console (검색 등록)", "en", "seo", "*", "사이트맵 제출. 게시물 없음.", "https://search.google.com/search-console/about"),
    ("x_jp", "JP", "X (일본어)", "ja", "social", "*", "일본어 현지화 확인 후. 자동 게시 금지.", "https://help.x.com/ja"),
    ("note_jp", "JP", "note", "ja", "blog", "*", "제품 이야기 글. 일본어 확인 후.", "https://note.com/"),
    ("linkedin", "GB", "LinkedIn", "en", "social", B2B, "업무용 도구만. 개인 계정 게시.", "https://www.linkedin.com/help/linkedin"),
    ("reddit_uk", "GB", "Reddit (영국 커뮤니티)", "en", "community", B2B, "서브레딧 규칙 확인 후.", "https://www.redditinc.com/policies/content-policy"),
]
CHANNEL_BY_KEY = {c[0]: c for c in CHANNELS}
LIMITS = {"blog": 900, "community": 900, "social": 500, "shorts": 700, "launch": 330, "directory": 400, "seo": 300}


def channels_for(category, countries):
    return [c for c in CHANNELS if c[1] in countries and (c[5] == "*" or category in c[5])]


def countries_for(plan):
    """나라 고르기: 한국·미국 기본, iOS 소비자 앱은 일본, 업무용 웹은 영국을 더한다."""
    countries = ["KR", "US"]
    if plan.spec.get("platform") == "ios" and plan.opportunity.category not in B2B:
        countries.append("JP")
    if plan.opportunity.category in B2B and plan.spec.get("platform") == "web":
        countries.append("GB")
    return countries


def _released(plan):
    return bool(plan.project_id and plan.project.stage in ("released", "growth"))


def _cut(text, limit):
    text = re.sub(r"[ \t]+", " ", text).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def josa(word, pair):
    """한국어 조사: 받침이 있으면 pair[0], 없으면 pair[1]. 끝 괄호는 빼고 본다. 한글이 아니면 '을(를)' 꼴."""
    base = re.sub(r"\s*[(\[（][^()\[\]（）]*[)\]）]\s*$", "", word).rstrip()
    last = base[-1:] if base else ""
    if not ("가" <= last <= "힣"):
        return f"{word}{pair[0]}({pair[1]})"
    final = (ord(last) - 0xAC00) % 28
    has = final != 0 and not (pair[0] == "으로" and final == 8)
    return word + (pair[0] if has else pair[1])


def _list_en(items):
    """영어 나열: 둘째부터는 첫 글자를 소문자로 (AI 같은 약어는 그대로)."""
    out = []
    for i, item in enumerate(items):
        if i and len(item) > 1 and item[0].isupper() and not item[1].isupper():
            item = item[0].lower() + item[1:]
        out.append(item)
    return ", ".join(out)


def copy_ko(plan, kind):
    spec, o = plan.spec, plan.opportunity
    free = [f["name"] for f in spec["features"] if f["tier"] == "free"][:3]
    paid = [f["name"] for f in spec["features"] if f["tier"] == "paid"][:2]
    status = "지금 받을 수 있습니다." if _released(plan) else "아직 출시 전이며, 먼저 써 볼 분의 의견을 받고 있습니다."
    # 서버 파이썬 3.10: f-string 안에 같은 따옴표를 쓰지 않도록 조사는 미리 붙인다.
    title_obj, customer_obj = josa(plan.title, ("을", "를")), josa(o.customer, ("을", "를"))
    if kind == "blog":
        body = (f"[직접 만든 서비스] {plan.title}\n\n{o.problem}\n그래서 {customer_obj} 위해 {title_obj} 만들고 있습니다.\n\n"
                f"무료로 할 수 있는 것: {', '.join(free)}\n유료 기능(예정): {', '.join(paid) or '없음'}\n\n{status}")
    elif kind == "community":
        body = (f"안녕하세요, {title_obj} 직접 만들고 있는 1인 개발자입니다.\n{o.problem}\n"
                f"지금은 {', '.join(free)}까지 됩니다. {status}\n어떤 점이 더 필요할지 의견 주시면 반영하겠습니다.")
    elif kind == "social":
        body = f"{o.problem}\n→ {plan.title}: {', '.join(free[:2])}\n{status}\n#1인개발 #앱개발 #{o.category.split('·')[0].replace(' ', '')}"
    elif kind == "shorts":
        body = shorts_script(plan, "ko")
    elif kind == "launch":
        body = f"{plan.title} — {o.problem}"
    elif kind == "seo":
        body = "검색 등록: 소개 페이지 주소와 사이트맵을 제출합니다. (게시물 없음)"
    else:
        body = f"{plan.title}: {', '.join(free)}"
    return _cut(body, LIMITS.get(kind, 600))


def copy_en(plan, kind):
    spec, o = plan.spec, plan.opportunity
    name = spec.get("title_en") or plan.title
    problem = spec.get("problem_en") or o.problem
    free = [f["name_en"] or f["name"] for f in spec["features"] if f["tier"] == "free"][:3]
    paid = [f["name_en"] or f["name"] for f in spec["features"] if f["tier"] == "paid"][:2]
    status = "Available now." if _released(plan) else "Not launched yet — looking for early feedback."
    if kind == "community":
        body = (f"Hi, I'm a solo developer building {name}.\n{problem}\n"
                f"Right now it can: {_list_en(free)}. {status}\nWhat would make this useful for you?")
    elif kind == "social":
        body = f"{problem}\nBuilding {name}: {_list_en(free[:2])}.\n{status} #buildinpublic #indiedev"
    elif kind == "launch":
        body = f"{name} — {problem}"
    elif kind == "directory":
        body = f"{name}: {_list_en(free)}. Paid: {_list_en(paid) or 'none'}. {status}"
    elif kind == "shorts":
        body = shorts_script(plan, "en")
    elif kind == "seo":
        body = "Search registration: submit the landing page and sitemap. (No post.)"
    else:
        body = f"{name}\n\n{problem}\n\nFree: {_list_en(free)}\nPaid (planned): {_list_en(paid) or 'none'}\n\n{status}"
    return _cut(body, LIMITS.get(kind, 600))


def copy_for(plan, channel):
    key, country, name, lang, kind, *_ = channel
    if lang == "ko":
        return copy_ko(plan, kind)
    body = copy_en(plan, kind)
    if lang == "ja":
        return "[일본어 현지화 필요 — 게시 전 번역 확인]\n" + body
    return body


def shorts_script(plan, lang):
    spec, o = plan.spec, plan.opportunity
    feats = [(f["name"] if lang == "ko" else f["name_en"] or f["name"]) for f in spec["features"] if f["tier"] == "free"][:2]
    if lang == "ko":
        scenes = [("0~5초", "문제 상황 화면", o.problem), ("5~15초", "앱 화면 녹화", f"{plan.title}로 {feats[0] if feats else '핵심 작업'}"),
                  ("15~25초", "결과 화면", f"{feats[1] if len(feats) > 1 else '결과 저장'}까지 한 번에"), ("25~30초", "앱 이름", "직접 만든 앱입니다. 의견 주세요.")]
    else:
        name = spec.get("title_en") or plan.title
        scenes = [("0-5s", "Problem", spec.get("problem_en") or o.problem), ("5-15s", "Screen recording", f"{name}: {feats[0] if feats else 'core task'}"),
                  ("15-25s", "Result", f"{feats[1] if len(feats) > 1 else 'Save the result'} in one go"), ("25-30s", "Name", "Built by a solo developer. Feedback welcome.")]
    return "\n".join(f"{t} · {screen} · {line}" for t, screen, line in scenes)


def seo_pack(plan):
    o, spec = plan.opportunity, plan.spec
    name_en = spec.get("title_en") or plan.title
    keywords = list(dict.fromkeys(o.keywords))[:5]
    free = [f["name"] for f in spec["features"] if f["tier"] == "free"][:3]
    title_ko = _cut(f"{plan.title} — {o.customer}를 위한 도구", 60)
    title_en = _cut(f"{name_en} — {keywords[0].title() if keywords else 'Tool'}", 60)
    aso_keywords = ",".join(k.replace(" ", "") for k in keywords)[:100]
    pack = dict(
        title_ko=title_ko, title_en=title_en,
        description_ko=_cut(f"{o.problem} 무료로 {', '.join(free)}.", 155),
        description_en=_cut(f"{spec.get('problem_en') or o.problem} Free: {', '.join(f['name_en'] for f in spec['features'] if f['tier'] == 'free')[:100]}.", 155),
        slug=o.key, keywords=keywords,
        outline=["이 문제가 생기는 이유", f"{plan.title}로 해결하는 순서", "무료와 유료 차이", "자주 묻는 질문"],
        aso=dict(name=_cut(name_en, 30), subtitle=_cut(spec.get("problem_en") or o.problem, 30), keywords=aso_keywords),
        checks=[], basis="AI 초안 · 검색량 미확인")
    for label, value, limit in (("검색 제목(한)", pack["title_ko"], 60), ("검색 제목(영)", pack["title_en"], 60),
                                ("검색 설명(한)", pack["description_ko"], 155), ("검색 설명(영)", pack["description_en"], 155),
                                ("앱 이름", pack["aso"]["name"], 30), ("앱 부제", pack["aso"]["subtitle"], 30), ("앱 키워드", aso_keywords, 100)):
        pack["checks"].append(dict(label=label, length=len(value), limit=limit, ok=0 < len(value) <= limit))
    return pack


def blog_plan(plan):
    o = plan.opportunity
    word = o.keywords[0] if o.keywords else plan.title
    return [
        dict(title=f"{o.customer}가 자주 겪는 문제: {o.problem.split('.')[0]}", kind="문제 해설", keyword=word, site="main"),
        dict(title=f"{plan.title} 사용법 — 처음부터 결과까지", kind="사용법", keyword=word, site="main"),
        dict(title=f"무료로 먼저 해 보는 {o.category} 작업 정리", kind="비교·정리", keyword=word, site="blog"),
        dict(title=f"{plan.title} 자주 묻는 질문", kind="FAQ", keyword=word, site="main"),
        dict(title=f"How I'm building {plan.spec.get('title_en') or plan.title} as a solo developer", kind="영문 개발기", keyword=word, site="main"),
    ]


def target_url(plan):
    project = plan.project
    for url in ((project.store_url, project.page_url) if project else ()):
        if url and urlsplit(url).netloc in TARGET_HOSTS and urlsplit(url).scheme == "https":
            return url
    return MAIN_ORIGIN + "/"


@transaction.atomic
def build_kit(plan):
    """기획서 하나에 마케팅 묶음 하나. 다시 만들면 '승인 전' 문구만 새로 쓴다."""
    countries = countries_for(plan)
    kit, _ = BusinessMarketingKit.objects.get_or_create(plan=plan)
    kit.seo, kit.blog, kit.countries = seo_pack(plan), blog_plan(plan), countries
    kit.shorts = [dict(lang="ko", script=shorts_script(plan, "ko")), dict(lang="en", script=shorts_script(plan, "en"))]
    kit.save()
    target = target_url(plan)
    made = 0
    for channel in channels_for(plan.opportunity.category, countries):
        key, country, _, lang, kind, *_ = channel
        campaign = kit.campaigns.filter(channel=key, country=country, lang=lang).first()
        if campaign is None:
            for _attempt in range(3):
                try:
                    with transaction.atomic():
                        BusinessCampaign.objects.create(kit=kit, channel=key, country=country, lang=lang,
                                                        body=copy_for(plan, channel), code=new_code(), target_url=target)
                    made += 1
                    break
                except IntegrityError:
                    continue
        elif campaign.state == "draft":
            campaign.body, campaign.target_url = copy_for(plan, channel), target
            campaign.save(update_fields=["body", "target_url", "updated_at"])
    return kit, made


# ---------------------------------------------------------------------------
# 승인 → 올림 → 클릭·전환

def approve(campaign, user, body=None):
    if campaign.state not in ("draft", "skipped"):
        return False
    if body is not None:
        body = body.strip()
        if not 1 <= len(body) <= 3000:
            return False
        campaign.body = body
    campaign.state, campaign.approved_by, campaign.approved_at = "approved", user, timezone.now()
    campaign.save(update_fields=["body", "state", "approved_by", "approved_at", "updated_at"])
    return True


def mark_posted(campaign, url):
    parts = urlsplit(url or "")
    if campaign.state != "approved" or parts.scheme != "https" or not parts.netloc or len(url) > 700:
        return False
    campaign.state, campaign.posted_url, campaign.posted_at = "posted", url, timezone.now()
    campaign.save(update_fields=["state", "posted_url", "posted_at", "updated_at"])
    return True


def skip(campaign):
    if campaign.state == "posted":
        return False
    campaign.state = "skipped"
    campaign.save(update_fields=["state", "updated_at"])
    return True


def short_url(campaign):
    return f"{MAIN_ORIGIN}/go/m/{campaign.code}/"


def destination(campaign):
    parts = urlsplit(campaign.target_url)
    if parts.scheme != "https" or parts.netloc not in TARGET_HOSTS:
        return MAIN_ORIGIN + "/"
    query = urlencode({"utm_source": campaign.channel, "utm_medium": campaign.country.lower(),
                       "utm_campaign": campaign.kit.plan.opportunity.key})
    if parts.netloc == "apps.apple.com":
        return f"https://{parts.netloc}{parts.path}"
    return f"https://{parts.netloc}{parts.path}?{query}"


def count_click(campaign, user_agent, *, now=None):
    from .business_flow import LINK_BOTS
    if campaign.state not in ("approved", "posted") or not user_agent or LINK_BOTS.search(user_agent):
        return False
    day = timezone.localdate(now or timezone.now())
    with transaction.atomic():
        BusinessCampaign.objects.filter(pk=campaign.pk).update(clicks=F("clicks") + 1)
        row, _ = BusinessCampaignDay.objects.get_or_create(campaign=campaign, day=day)
        BusinessCampaignDay.objects.filter(pk=row.pk).update(clicks=F("clicks") + 1)
    return True


@transaction.atomic
def record_conversions(campaign, day, count, evidence):
    """확인된 설치·구매 수. 증빙(정산표 번호·화면 이름) 없이는 받지 않는다. 같은 날은 덮어쓴다."""
    evidence = (evidence or "").strip()
    if campaign.state != "posted" or not 0 <= count <= 100000 or not 3 <= len(evidence) <= 300 or day > timezone.localdate():
        return False
    row, _ = BusinessCampaignDay.objects.get_or_create(campaign=campaign, day=day)
    row.conversions, row.evidence = count, evidence
    row.save(update_fields=["conversions", "evidence"])
    total = BusinessCampaignDay.objects.filter(campaign=campaign).aggregate(n=Sum("conversions"))["n"] or 0
    BusinessCampaign.objects.filter(pk=campaign.pk).update(conversions=total, updated_at=timezone.now())
    return True


def channel_report(days=30, *, now=None):
    """채널별 유입(클릭)과 확인된 전환. 기존 홍보 문구·클릭 실험·구매 의향 응답도 함께 본다."""
    from .business_flow_models import BusinessPromotionDay, CHANNELS as PROMO_CHANNELS
    from .business_growth_models import BusinessGrowthClickDay
    from .business_pilot_models import BusinessProductPilotResponse, SOURCES
    since = timezone.localdate(now or timezone.now()) - timedelta(days=days - 1)
    rows = {}

    def row(key, label, origin):
        return rows.setdefault(key, dict(key=key, label=label, origin=origin, clicks=0, conversions=None, intents=None))

    for item in (BusinessCampaignDay.objects.filter(day__gte=since).values("campaign__channel", "campaign__country")
                 .annotate(clicks=Sum("clicks"), conversions=Sum("conversions"))):
        channel = CHANNEL_BY_KEY.get(item["campaign__channel"])
        entry = row(f"m:{item['campaign__channel']}", channel[2] if channel else item["campaign__channel"], f"AI 비즈니스센터 캠페인 · {item['campaign__country']}")
        entry["clicks"] += item["clicks"] or 0
        entry["conversions"] = (entry["conversions"] or 0) + (item["conversions"] or 0)
    labels = dict(PROMO_CHANNELS)
    for item in BusinessPromotionDay.objects.filter(day__gte=since).values("promotion__channel").annotate(clicks=Sum("clicks")):
        row(f"p:{item['promotion__channel']}", labels.get(item["promotion__channel"], item["promotion__channel"]), "글 홍보 문구")["clicks"] += item["clicks"] or 0
    for item in BusinessGrowthClickDay.objects.filter(day__gte=since).values("link__experiment__channel").annotate(clicks=Sum("clicks")):
        row(f"g:{item['link__experiment__channel']}", item["link__experiment__channel"], "앱 클릭 실험")["clicks"] += item["clicks"] or 0
    for source, label in SOURCES:
        count = BusinessProductPilotResponse.objects.filter(created_at__date__gte=since, source=source).count()
        if count:
            row(f"s:{source}", label, "구매 의향 조사")["intents"] = count
    result = sorted(rows.values(), key=lambda r: (-(r["conversions"] or 0), -r["clicks"], r["label"]))
    for entry in result:
        entry["rate"] = round(100 * entry["conversions"] / entry["clicks"], 1) if entry["conversions"] is not None and entry["clicks"] else None
    return result
