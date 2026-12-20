"""Phase 14: evidence-based app growth, read-only competitor snapshots and review-only assignments."""
import json
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from django.db import transaction, IntegrityError
from django.utils import timezone
from django.db.models import Count, Sum
from .business_app_intel import source_rows, claim, finish, RELEASED
from .business_app_intel_models import BusinessAppSync
from .business_company import halted
from .business_company_models import BusinessWorkItem
from .business_flow_models import BusinessPromotion
from .business_growth_models import BusinessGrowthExperiment
from .business_growth import eligible, outcome, global_candidates, candidate_project
from .business_global_sources import _fixed_get

# US storefront references verified from public App Store listings, 2026-12-20.
# Price is base download price, not the price of a subscription or IAP.
COMPETITORS = {
 "284666222":("CALCULATOR PRO","PCalc","공학·단위 변환, RPN, 기록, 기수 변환","유료 다운로드 + 인앱 구매"),
 "487127942":("CALCULATOR PRO","Calculator⁼","일반·공학 계산, 수식 편집, 기록, 환율 변환","무료 + 인앱 구매"),
 "329218549":("CHESS","Chess.com","온라인 대국, 강의, 퍼즐, 봇, 변형 체스","무료 + 인앱 구매"),
 "1662361230":("CHESS","Lichess","온라인·오프라인 대국, 퍼즐, 게임 분석","무료·무광고"),
 "6473627334":("CLEANER PRO","Photo Cleaner","스와이프, 중복·유사 사진, 저장공간 확보","무료 + 인앱 구매"),
 "1583884012":("CLEANER PRO","Swipewipe","월별 스와이프 정리, 추억·사진 탐색","무료 + 인앱 구매"),
 "743974925":("PDF PRO","PDF Expert","주석, 서명, 편집, 변환, 페이지 구성","무료 다운로드 + 프리미엄 기능"),
}
POLICY="https://help.producthunt.com/en/articles/17734384-5-how-to-promote-your-launch-and-what-to-avoid"
# A small-sample guard, not a statistical significance claim.
MIN_DOWNLOADS=30
MIN_AD_REQUESTS=100

def _ratio(a,b):
    if a is None or b is None or b<=0 or a<0 or a>b:return None
    return round(100*Decimal(a)/Decimal(b),1)

def _snapshot(aid):
    payload=json.loads(_fixed_get("https://itunes.apple.com/lookup?id="+aid+"&country=us",500_000))
    apps=[r for r in payload.get("results",[]) if str(r.get("trackId"))==aid]
    if len(apps)!=1:raise ValueError("APP_ID_MISMATCH")
    app=apps[0]
    price=Decimal(str(app["price"]))
    if app.get("currency")!="USD" or not price.is_finite() or not 0<=price<=10000:raise ValueError("PRICE_INVALID")
    rating=app.get("averageUserRating")
    count=app.get("userRatingCount")
    if type(count) is not int or count<0:count=None
    if type(rating) not in (int,float) or not 0<=rating<=5:rating=None
    return {"base_price_usd":str(price),"rating":rating,"rating_count":count,"version":str(app.get("version",""))[:40],
            "fetched_at":timezone.now().isoformat(),"storefront":"US","name":str(app.get("trackName",""))[:150]}

def refresh_competitors(force=False):
    if halted():return "HALTED"
    now=timezone.now(); key="app_competitors"
    existing=BusinessAppSync.objects.filter(key=key).first()
    if not force and existing and existing.last_success and now-existing.last_success<timedelta(days=7):return "NOT_DUE"
    if not claim(key,now,force):return "NOT_DUE"
    count=0
    for aid,(group,name,features,model) in COMPETITORS.items():
        if halted():break
        try:data=_snapshot(aid)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,InvalidOperation):continue
        # Store only selected typed public metadata; never store or execute remote descriptions.
        BusinessWorkItem.objects.update_or_create(key="app-growth-benchmark:"+aid,defaults={
            "role":"agent_research","kind":"app_growth_benchmark","title":name,"detail":"미국 App Store 공개 메타데이터",
            "source_url":"https://apps.apple.com/us/app/id"+aid,"status":"done","priority":5,"payload":data})
        count+=1
    return finish(key,"ok" if count==len(COMPETITORS) else "partial" if count else "unavailable",f"미국 스토어 공개 메타데이터 {count}/{len(COMPETITORS)}개",count==len(COMPETITORS))

def benchmarks():
    records={w.key.rsplit(":",1)[-1]:w.payload for w in BusinessWorkItem.objects.filter(kind="app_growth_benchmark")}
    result=[]
    for aid,(group,name,features,model) in COMPETITORS.items():
        result.append(dict(group=group,name=name,features=features,model=model,source="https://apps.apple.com/us/app/id"+aid,data=records.get(aid),feature_checked="2026-12-20"))
    return result

def fresh_released(row,now):
    s=row["source"]
    return bool(s.project_id and s.project.is_active and s.project.stage in ("released","growth") and not s.status_error
                and s.catalog_at and now-s.catalog_at<=timedelta(days=1) and row["released"])

def overview(now=None):
    now=now or timezone.now()
    data=source_rows();rows=[];actions=[]
    for r in data["rows"]:
        s=r["source"];m=r["stats"];p=s.project
        days=s.daily.filter(day__range=(data["start"],data["end"])).values("day").distinct().count()
        row=dict(r,days=days,match_rate=None,show_rate=None,ecpm=[],sample="미수집",priority="관측",advice="")
        if s.provider=="apple":
            n=m["downloads"];iap=m["iap"]
            if not fresh_released(r,now):
                row.update(priority="대기",advice="출시·스토어 상태 확인 전 홍보 제외")
            elif not p.fact_lines:
                row.update(priority="1순위",advice="검증된 기능·가격 정보 등록 후 홍보 준비")
                actions.append((s,"facts","agent_quality",1,"앱 기능·가격 근거 확인",row["advice"]))
            elif n is None or n<MIN_DOWNLOADS or days<4:
                row.update(priority="2순위",sample="표본 부족",advice="구매율 판단 금지 · 무료 유입 채널과 스토어 소개 페이지부터 검증")
                actions.append((s,"traffic","agent_distribution",2,"유입 실험 검토",row["advice"]))
            else:
                row.update(sample="관측 가능",advice="다운로드·구매 단위 변화 관찰; 동일 사용자 전환율은 별도 App Analytics 필요")
                if iap is not None and iap<=0 and "인앱결제 없음" not in p.price:
                    actions.append((s,"purchase","agent_app",3,"구매 흐름 점검",row["advice"]))
        else:
            req,matched,imp=m["requests"],m["matched"],m["impressions"]
            row.update(match_rate=_ratio(matched,req),show_rate=_ratio(imp,matched))
            # Use only same-currency impression rows; multiple currencies are never added.
            for a in r["amounts"]:
                im=s.daily.filter(day__range=(data["start"],data["end"]),currency=a["currency"]).aggregate(v=Sum("impressions"))["v"]
                if im and im>0:
                    row["ecpm"].append(dict(currency=a["currency"],value=round(a["amount"]*1000/im,4)))
            if not s.project_id:
                row.update(sample="표본 부족" if req is not None and (req<MIN_AD_REQUESTS or days<4) else "미수집" if req is None else "관측 가능",priority="1순위",advice="광고 보고서 원본 앱 ID와 출시 앱 설정 일치 확인 · 자동 귀속 금지")
                actions.append((s,"identity","agent_finance",1,"AdMob 앱 식별자 연결 확인",row["advice"]))
            elif req is None or req<MIN_AD_REQUESTS or days<4:
                row.update(sample="표본 부족",advice="광고 요청·응답·노출의 추가 관측 필요")
            else:
                row.update(sample="관측 가능",advice="광고 요청 대비 응답·응답 대비 노출 추세 검토")
                if row["match_rate"] is not None and row["match_rate"]<50:
                    actions.append((s,"match","agent_quality",2,"광고 응답률 진단", "광고 승인·광고 단위·지역별 요청 점검. 인위적 광고 클릭 금지."))
                if row["show_rate"] is not None and row["show_rate"]<50:
                    actions.append((s,"show","agent_app",2,"광고 표시 흐름 검수","실제 기기에서 광고가 화면에 정상 표시되는지 점검. 실광고 클릭 금지."))
        rows.append(row)
    ids={r["source"].project_id for r in rows if r["source"].project_id}
    promotions=list(BusinessPromotion.objects.filter(project_id__in=ids).values("project__name","channel","state").annotate(n=Count("pk"),clicks=Sum("clicks")).order_by("project__name","channel","state"))
    experiments=[dict(exp=e,result=outcome(e)) for e in BusinessGrowthExperiment.objects.filter(project_id__in=ids).select_related("project").order_by("-created_at")[:30]]
    channels=[w for w in global_candidates()[:30] if candidate_project(w)][:12]
    return dict(start=data["start"],end=data["end"],rows=rows,actions=actions,promotions=promotions,experiments=experiments,
                benchmarks=benchmarks(),channels=channels,work=list(BusinessWorkItem.objects.filter(kind="app_growth_review").order_by("priority","-created_at")[:40]),
                sync=data["sync"])

@transaction.atomic
def prepare():
    """CEO assigns private review work and drafts only; preserve pause and old decisions."""
    if halted():return {"tasks":0,"drafts":0}
    from .models import BusinessJob
    if not BusinessJob.objects.filter(key="agent_ceo",state="active").exists():return {"tasks":0,"drafts":0}
    info=overview(); made=0; drafts=0
    for s,code,role,priority,title,detail in info["actions"]:
        p=s.project
        url=("https://apps.apple.com/app/id"+s.apple_id) if s.provider=="apple" and s.apple_id.isdigit() else "https://admob.google.com/"
        work,created=BusinessWorkItem.objects.get_or_create(key=f"app-growth:{s.pk}:{code}",defaults={
            "role":role,"kind":"app_growth_review","status":"review","priority":priority,
            "title":f"{s.name or s.external_id} · {title}"[:240],"detail":detail+" · 지출·외부 게시·개발 실행 없음",
            "source_url":url,"payload":{"source_id":s.pk,"project_id":s.project_id,"approval_required":True,
               "paid":False,"window_start":info["start"].isoformat(),"window_end":info["end"].isoformat()}})
        made+=int(created)
        # One lifetime draft per project/channel; approval remains explicit. No fake channel attribution.
        if code=="traffic" and p and eligible(p) and work.status=="review" and not BusinessGrowthExperiment.objects.filter(project=p,channel="community",metric="clicks").exists():
            if BusinessGrowthExperiment.objects.filter(state="draft").count()>=12:continue
            try:
                with transaction.atomic():
                    _,new=BusinessGrowthExperiment.objects.get_or_create(source_work=work,defaults=dict(project=p,channel="community",metric="clicks",title=f"{p.name} · 무료 커뮤니티 유입 검증"[:180],
                      hypothesis="기존 출시 페이지 또는 관련 커뮤니티에서 운영자 승인 후 전용 링크를 공유한다. Product Hunt의 기존 출시 페이지는 피드백 요청만 하고 투표 요청·보상·다중 계정·스팸 금지. 목표 7일 10회 링크 요청은 검증 가설이며 사람 수·설치·매출이 아니다.",
                      source_url=POLICY,target=10,days=7))
                drafts+=int(new)
            except IntegrityError:pass
    return {"tasks":made,"drafts":drafts}
