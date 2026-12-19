"""Bounded public App Store chart research; no paid API or external writes."""
import json
import re
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from urllib.request import Request, build_opener
from django.utils import timezone
from .business_global_sources import NoRedirect
from .business_company_models import BusinessWorkItem

COUNTRIES = {"us":"미국", "kr":"한국", "jp":"일본", "gb":"영국"}
CHARTS = {"top-free":"무료 인기", "top-paid":"유료 인기"}
BASE = "https://rss.marketingtools.apple.com/api/v2/"
MAX_BYTES = 350_000
GENRES = {"Productivity":"생산성", "Utilities":"유틸리티", "Education":"교육",
          "Finance":"금융·가계", "Business":"사업", "Photo & Video":"사진·영상",
          "Shopping":"쇼핑", "Lifestyle":"생활", "Reference":"참고",
          "Entertainment":"엔터테인먼트", "Music":"음악", "Games":"게임",
          "Health & Fitness":"건강·운동", "Social Networking":"소셜",
          "Travel":"여행", "Graphics & Design":"그래픽·디자인"}

def chart_url(country, chart):
    if country not in COUNTRIES or chart not in CHARTS:
        raise ValueError("unknown chart")
    return BASE + country + "/apps/" + chart + "/50/apps.json"

def fetch_chart(country, chart):
    url = chart_url(country, chart)
    with build_opener(NoRedirect()).open(Request(url, headers={"User-Agent":"ABCHICKEND-MarketResearch/1.0"}), timeout=6) as response:
        if response.geturl() != url:
            raise ValueError("unexpected redirect")
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("too large")
    return raw

def parse_chart(raw, country, chart, now):
    if len(raw) > MAX_BYTES:
        raise ValueError("too large")
    payload = json.loads(raw)
    feed = payload["feed"]
    if feed["country"] != country or feed["id"] != chart_url(country, chart):
        raise ValueError("chart identity mismatch")
    published = parsedate_to_datetime(feed["updated"])
    if not published.tzinfo or not now-timedelta(days=2) <= published <= now+timedelta(hours=2):
        raise ValueError("stale or invalid chart")
    entries = feed["results"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 50:
        raise ValueError("empty or invalid chart")
    rows, seen = [], set()
    for rank, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            raise ValueError("invalid app")
        app_id = str(entry.get("id", ""))
        name = entry.get("name")
        if not re.fullmatch(r"[0-9]{6,12}", app_id) or app_id in seen or not isinstance(name, str) or not 1 <= len(name.strip()) <= 220:
            raise ValueError("invalid app identity")
        seen.add(app_id)
        genres = entry.get("genres", [])
        if not isinstance(genres, list):
            raise ValueError("invalid genres")
        # Never infer a genre from a missing value or from the product name.
        labels = list(dict.fromkeys(GENRES[g.get("name")] for g in genres[:8]
                     if isinstance(g, dict) and g.get("name") in GENRES))
        rows.append({"rank":rank, "name":name.strip(), "app_id":app_id,
                     "genres":labels, "url":"https://apps.apple.com/"+country+"/app/id"+app_id})
    return {"rows":rows, "published":published.isoformat()}

def scan(country, now=None):
    """One attempt per chart/country/day; failures remain explicit, not zeros."""
    if country not in COUNTRIES:
        raise ValueError("unknown country")
    now = now or timezone.now()
    date = timezone.localdate(now).isoformat()
    created = 0
    for chart, label in CHARTS.items():
        url = chart_url(country, chart)
        record, new = BusinessWorkItem.objects.get_or_create(
            key=f"market-chart:{date}:{country}:{chart}",
            defaults=dict(role="agent_research", kind="market_chart",
              title=f"{COUNTRIES[country]} · {label}", source_url=url,
              detail="시장 참고용 순위이며 다운로드 횟수·매출·자체 구매 수요가 아닙니다.",
              status="blocked", payload={"country":country,"chart":chart,"date":date,"health":"pending"}))
        if not new:
            continue
        created += 1
        try:
            result = parse_chart(fetch_chart(country, chart),country,chart,now)
            record.payload = {**record.payload, **result, "health":"ok"}
            record.status = "done"
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            record.payload = {**record.payload,"health":"unavailable"}
        record.save(update_fields=["payload","status","updated_at"])
    return created

def scheduled_scan(now=None):
    """Existing research agent only; cover four markets over four days."""
    from .models import BusinessJob
    if not BusinessJob.objects.filter(key="agent_research", state="active").exists():
        return 0
    now = now or timezone.now()
    date = timezone.localdate(now)
    return scan(tuple(COUNTRIES)[date.toordinal() % len(COUNTRIES)], now)

def latest_charts():
    result = []
    for country, name in COUNTRIES.items():
        charts = []
        for chart, label in CHARTS.items():
            record = BusinessWorkItem.objects.filter(kind="market_chart",
                key__endswith=f":{country}:{chart}").order_by("-created_at","-pk").first()
            charts.append({"label":label,"source":chart_url(country,chart),
                           "data":record.payload if record else None})
        result.append({"country":country,"name":name,"charts":charts})
    return result

# A chart genre is an initial research clue, not evidence of demand for our product.
OPPORTUNITIES = [
    ("문서·생활 유틸리티", ("생산성","유틸리티"), "PDF·계산기·클리너", "파일 변환·문서 정리 중 아직 해결되지 않은 불편 파악"),
    ("학습 관리", ("교육","참고"), "학습 목표 기록", "학부모·학생의 실제 학습 기록 방식 확인"),
    ("사진·영상 제작", ("사진·영상","그래픽·디자인"), "카메라·동영상 도구", "반복적인 이미지·쇼츠 제작 작업의 수요 비교"),
    ("소상공인 관리", ("사업","쇼핑"), "재고 기록·오늘의 발견", "실제 판매자 재고·가격 비교 필요 조사"),
    ("생활 계획", ("생활","생산성"), "플래너", "일정·습관 기록 중 반복 사용 기능 확인"),
    ("개인 가계 기록", ("금융·가계",), "월간 예산·지출 기록", "자체 오프라인 예산 도구의 이용 가능성 검증"),
]
MARKET_PRODUCT_KEYS={"학습 관리":"study-tracker","소상공인 관리":"seller-inventory","개인 가계 기록":"household-budget"}

def opportunity_signals(markets,now=None):
    today=timezone.localdate(now or timezone.now())
    result=[]
    for title,genres,fit,next_step in OPPORTUNITIES:
        evidence=[]
        for market in markets:
            for chart in market["charts"]:
                data=chart["data"] or {}
                if data.get("health")!="ok":
                    continue
                try:
                    published=timezone.localtime(datetime.fromisoformat(data["published"])).date()
                    if not today-timedelta(days=2)<=published<=today:
                        continue
                except (ValueError,TypeError,KeyError):
                    continue
                matches=[app for app in data["rows"] if set(app["genres"]).intersection(genres)]
                if matches:
                    best=min(matches,key=lambda app:app["rank"])
                    evidence.append({"market":market["name"],"chart":chart["label"],"date":data["date"],
                                     "count":len(matches),"best":best,"source":chart["source"],"published":data["published"]})
        result.append({"title":title,"fit":fit,"next_step":next_step,"evidence":evidence,"product_key":MARKET_PRODUCT_KEYS.get(title)})
    return result

def market_product_proposal(key,now=None):
    """Fresh chart evidence can seed a private hypothesis, never a purchase count."""
    from .business_digital import CATALOG,demand_snapshot
    from .business_digital_models import BusinessDigitalProduct
    if key not in MARKET_PRODUCT_KEYS.values():
        return None,False
    now=now or timezone.now()
    signal=next((o for o in opportunity_signals(latest_charts(),now) if o["product_key"]==key),None)
    if not signal or not signal["evidence"]:
        return None,False
    config=CATALOG[key]
    demand=demand_snapshot(key,now)
    demand["market_reference"]={"observed_at":now.isoformat(),"category":signal["title"],
        "evidence":signal["evidence"],"interpretation":"외부 차트 카테고리 참고 근거 · 구매 수요 아님"}
    return BusinessDigitalProduct.objects.get_or_create(key=key,defaults=dict(
        title=config["title"],audience=config["audience"],hypothesis=config["hypothesis"],
        demand=demand,suggested_price_krw=config["price"]))

def prepare_market_product():
    """One private market hypothesis at most, only while CEO is active."""
    from .models import BusinessJob
    from .business_digital_models import BusinessDigitalProduct
    if not BusinessJob.objects.filter(key="agent_ceo",state="active").exists():
        return 0
    for key in MARKET_PRODUCT_KEYS.values():
        if BusinessDigitalProduct.objects.filter(key=key).exists():
            continue
        _,created=market_product_proposal(key)
        if created:
            return 1
    return 0
