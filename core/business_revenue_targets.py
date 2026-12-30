"""Revenue-first operating targets based on existing app reports; no new API or spend."""
from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from .business_app_intel import source_rows
from .business_company import halted
from .business_company_models import BusinessWorkItem
from .mobile_apps import MOBILE_APPS

GOALS = {"daily_active_users":1000,"daily_pro_purchases":5,"weekly_pro_purchases":35,
         "monthly_pro_purchases":150,"ad_match_rate_pct":80}
KEY = "revenue-targets:goal:v1"
FOCUS = ("pdf","notes","app","camera")
# Only a scenario: not an exchange rate quote, forecast, or confirmed proceeds.
SCENARIO = {"rpm_usd":"0.16","ads_per_dau_day":5,"days":30,"krw_per_usd":1400,
            "net_krw_per_pro":5000,"ad_krw_per_month":33600,"pro_krw_per_month":750000}

def number(v):
    return None if v is None else str(v)

def sum_known(values):
    known = [Decimal(v) for v in values if v is not None]
    return str(sum(known)) if known else None

def pct(a,b):
    if a is None or b is None or b<=0 or not 0<=a<=b:
        return None
    return str(round(Decimal(a)*100/Decimal(b),1))

def build_report(data,app_catalog=MOBILE_APPS,now=None):
    now=now or timezone.now()
    sync={s.key:{"state":s.state,"detail":s.detail,
                 "last_success":s.last_success.isoformat() if s.last_success else None}
          for s in data["sync"]}
    apples={}
    ads=[]
    for r in data["rows"]:
        source=r["source"]
        if source.provider=="apple" and source.apple_id:
            apples.setdefault(source.apple_id,[]).append(r)
        elif source.provider=="admob":
            m=r["stats"]
            ads.append({"name":source.name,"source_id":source.pk,
                        "project_id":source.project_id,
                        "requests":m["requests"],"matched":m["matched"],"impressions":m["impressions"],
                        "match_pct":pct(m["matched"],m["requests"]),
                        "last_day":m["last"].isoformat() if m["last"] else None,
                        "proceeds_by_currency":{a["currency"]:number(a["amount"]) for a in r["amounts"]}})
    apps=[]
    for a in app_catalog:
        candidates=apples.get(a["store_id"],[])
        row=candidates[0] if len(candidates)==1 else None
        m=row["stats"] if row else {}
        apps.append({"key":a["key"],"app":a["name"],"store_id":a["store_id"],
                     "download_units":number(m.get("downloads")),"net_iap_units":number(m.get("iap")),
                     "last_day":m["last"].isoformat() if m.get("last") else None,
                     "proceeds_by_currency":{p["currency"]:number(p["amount"]) for p in row["amounts"]} if row else {},
                     "coverage":"observed_rows" if m.get("last") else "ambiguous_source" if len(candidates)>1 else "no_rows",
                     "released":bool(row and row.get("released") and not row["source"].status_error)})
    # Net units are not distinct users or confirmed PRO SKU units.
    # Sort within the designated paid-product focus using positive observed purchase units,
    # then positive observed downloads; fall back to the stated strategic order.
    def rank(app):
        return (-max(Decimal(app["net_iap_units"] or 0),0),
                -max(Decimal(app["download_units"] or 0),0),FOCUS.index(app["key"]))
    focus=sorted((a for a in apps if a["key"] in FOCUS and a["released"]),key=rank)
    amounts={}
    for app in apps:
        for cur,amt in app["proceeds_by_currency"].items():
            if amt is not None:
                amounts[cur]=amounts.get(cur,Decimal(0))+Decimal(amt)
    return {"window_start":data["start"].isoformat(),"window_end":data["end"].isoformat(),
            "catalog_apps":len(apps),"apps_with_report_rows":sum(a["coverage"]=="observed_rows" for a in apps),
            "download_units_observed":sum_known(a["download_units"] for a in apps),
            "net_iap_units_observed":sum_known(a["net_iap_units"] for a in apps),
            "proceeds_by_currency":{k:str(v) for k,v in sorted(amounts.items())},
            "dau_actual":None,"pro_purchases_verified":None,"pro_gap_verified":None,
            "goals":GOALS,"scenario_only":SCENARIO,"app_rows":apps,"ad_rows":ads,
            "sync":sync,"promotion_focus":[a["key"] for a in focus],
            "as_of":now.isoformat(),"attribution":"카탈로그 클릭은 스토어 이동 요청이며 설치·구매로 자동 귀속하지 않음.",
            "coverage_note":"Apple 일별 판매 보고서 관측 행만 합산(반품 포함 순수량). 미수집은 0이 아님. DAU·PRO SKU·실제 구매 전환율은 미확인. 통화별 개발자 수익은 정산 확정액이 아님."}

def display(report):
    def shown(v):return "미확인" if v is None else str(v)
    sync=report["sync"]
    return (f'{report["window_start"]}~{report["window_end"]} 관측 · '
            f'출시 카탈로그 {report["catalog_apps"]}개 중 보고서 행 {report["apps_with_report_rows"]}개 앱 · '
            f'다운로드 순수량 {shown(report["download_units_observed"])} · 인앱구입 순수량 {shown(report["net_iap_units_observed"])} · '
            f'PRO 구매/DAU 미확인 · 목표 DAU 1,000·PRO 5건/일(주 35건) · '
            f'Apple {sync.get("apple_sales",{}).get("detail","미수집")} · '
            f'AdMob {sync.get("admob_apps",{}).get("state","미수집")} '
            f'{sync.get("admob_apps",{}).get("detail","")} · 매치율 목표 80%(보장 아님). '
            +report["coverage_note"])

@transaction.atomic
def persist_targets():
    from .models import BusinessJob
    if halted():
        return {"state":"HALTED"}
    active=set(BusinessJob.objects.filter(state="active",key__startswith="agent_").values_list("key",flat=True))
    if "agent_ceo" not in active:
        return {"state":"PAUSED"}
    report=build_report(source_rows())
    BusinessWorkItem.objects.update_or_create(key=KEY,defaults={
        "role":"agent_ceo","kind":"revenue_target","title":"매출 중심 운영 목표 · 실제 판매/광고 성과",
        "status":"review","priority":1,"detail":display(report),"payload":report})
    tasks=[
        ("distribution","agent_distribution","고의도 글로벌 유입 → PRO 구매","PDF 필기/서명, NOTES 공부·회의, 계산기 공학·건설, CAMERA 실시간 필터의 확인된 기능으로 현지어 실사용 안내. 공개 확인된 앱만 공식 제품 링크 공유. 7일 앱별 판매·광고·이동 요청을 대조하되 클릭을 구매로 귀속하지 않는다."),
        ("ad-quality","agent_quality","AdMob 매치율·수집 오류 점검","AdMob 보고서 연결 상태, 앱 승인·광고 단위·app-ads.txt·지역별 광고 응답·동의·정책 확인. 응답률 목표 80%는 가설. 테스트 광고만 사용, 실광고 클릭·인위적 요청·광고량 자동 증대 금지."),
        ("purchase","agent_app","PRO 구매·복원 흐름 검증","공식 출시 상태 및 무료/PRO 기능·가격 설명, 실제 기기의 테스트 환경에서 구매 버튼·복원 흐름을 확인. 가격·기능 게이트·앱 심사·광고 정책 변경 및 실제 결제는 이 작업에서 하지 않는다."),
        ("finance","agent_finance","실매출·사용자 데이터 연결 확인","Apple 판매 보고서 수집일·IAP SKU 단위·AdMob 보고서 오류 확인. DAU와 유입별 실제 설치/구매는 검증된 연결이 있을 때만 집계. 통화별 개발자 수익과 확정 정산액, 비용을 구분. 유료 홍보는 별도 승인.")]
    for code,role,title,detail in tasks:
        if role in active:
            BusinessWorkItem.objects.get_or_create(key="revenue-targets:"+code+":v1",defaults={
                "role":role,"kind":"revenue_target","title":title,
                "status":"review","priority":1,"detail":detail,
                "payload":{"report_key":KEY,"paid":False,"targets":GOALS}})
    return {"state":"ok","window_start":report["window_start"],"window_end":report["window_end"],
            "download_units_observed":report["download_units_observed"],
            "net_iap_units_observed":report["net_iap_units_observed"],
            "apps_with_report_rows":report["apps_with_report_rows"],
            "promotion_focus":report["promotion_focus"],"sync":report["sync"]}
