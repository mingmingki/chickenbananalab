"""Phase 13: read-only app catalog, Sales & Trends and AdMob app reports.
Never promotes estimated proceeds to confirmed settlements or infers links by name.
"""
import csv
import gzip
import io
import re
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlsplit, parse_qs

from django.db import transaction
from django.db.models import Sum, Min, Max
from django.utils import timezone

from . import business_data as data
from .business_app_intel_models import BusinessAppSource, BusinessAppDaily, BusinessAppSync
from .business_connection_models import BusinessDataConnection
from .business_company import halted
from .business_flow_models import BusinessProject

APPLE_INITIAL = {"1","1F","1T","F1","1E","1EP","1EU"}
APPLE_IAP = {"IA1","IA1-M","IA9","IA9-M","IAY","IAY-M","FI1"}
RELEASED = {"READY_FOR_DISTRIBUTION","READY_FOR_SALE"}
SYNC_INTERVAL = timedelta(hours=6)
APPLE_BASE = "https://api.appstoreconnect.apple.com"
ADMOB_BASE = "https://admob.googleapis.com/v1"
KEYS = [("apple_catalog","apple"),("apple_sales","apple"),("admob_apps","admob")]


def identifier(value):
    if not isinstance(value,str) or not value.strip() or len(value)>200 or any(ord(ch)<32 for ch in value):
        raise data.DataError("INVALID_APP_IDENTIFIER")
    return value.strip()


def apple_pages(creds,path,params,limit=200):
    params=dict(params)
    rows=[]; seen=set()
    for _ in range(4):
        result=data.request_json("GET",APPLE_BASE+path,token=data.apple_token(creds,params,path=path),params=params)
        part=result.get("data")
        if not isinstance(part,list): raise data.DataError("APPLE_FORMAT")
        rows.extend(part)
        if len(rows)>limit: raise data.DataError("APPLE_PAGE_LIMIT")
        nxt=(result.get("links") or {}).get("next")
        if not nxt: return rows
        parsed=urlsplit(nxt)
        cursor=parse_qs(parsed.query).get("cursor",[])
        if parsed.scheme!="https" or parsed.netloc!="api.appstoreconnect.apple.com" or parsed.path!=path or len(cursor)!=1 or not 1<=len(cursor[0])<=512 or cursor[0] in seen:
            raise data.DataError("APPLE_INVALID_CURSOR")
        seen.add(cursor[0]);params["cursor"]=cursor[0]
    raise data.DataError("APPLE_PAGE_LIMIT")


def catalog(creds):
    apps=apple_pages(creds,"/v1/apps",{"fields[apps]":"name,bundleId,sku","limit":100},limit=100)
    rows=[]
    for app in apps:
        a=app.get("attributes") or {}; sku=identifier(a.get("sku")); aid=str(app.get("id",""))
        if not re.fullmatch(r"[0-9]{5,24}",aid): raise data.DataError("INVALID_APPLE_ID")
        versions=[]; error=""
        try:
            for v in apple_pages(creds,"/v1/apps/"+aid+"/appStoreVersions",{"filter[platform]":"IOS","limit":100}):
                at=v.get("attributes") or {}
                state=str(at.get("appVersionState") or at.get("appStoreState") or "")[:60]
                number=str(at.get("versionString") or "")[:40]
                if at.get("platform")=="IOS" and number and state:
                    versions.append(dict(version=number,state=state,created=str(at.get("createdDate") or "")[:40]))
            versions.sort(key=lambda v:(v["created"],tuple(int(x) for x in re.findall(r"\d+",v["version"])[:6])),reverse=True)
        except data.DataError as exc:
            error=str(exc)[:80]
        rows.append(dict(external_id=sku,name=str(a.get("name") or sku)[:200],apple_id=aid,
                         bundle_id=str(a.get("bundleId") or "")[:200],versions=versions[:30],status_error=error))
    if len({r["external_id"] for r in rows})!=len(rows):raise data.DataError("DUPLICATE_APPLE_SKU")
    return rows


def apple_app_rows(raw,vendor,day):
    # Existing strict format, date, refund and proceeds validation remains the gate.
    validated=data.parse_apple(raw,vendor,day)
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
        expanded=f.read(data.APPLE_MAX_EXPANDED+1)
    if len(expanded)>data.APPLE_MAX_EXPANDED:raise data.DataError("REPORT_TOO_LARGE")
    reader=csv.DictReader(io.StringIO(expanded.decode("utf-8-sig"),newline=""),delimiter="	",strict=True)
    fields=set(reader.fieldnames or [])
    if not {"SKU","Title","Product Type Identifier","Parent Identifier","Apple Identifier"}.issubset(fields):
        raise data.DataError("APPLE_APP_FIELDS_MISSING")
    proceeds_field="Developer Proceeds" if "Developer Proceeds" in fields else "Developer Proceeds (per unit)"
    totals={}; names={}
    for row in reader:
        typ=row["Product Type Identifier"].strip();parent=row["Parent Identifier"].strip()
        if typ in APPLE_IAP and not parent:raise data.DataError("APPLE_IAP_PARENT_MISSING")
        sku=identifier(parent or row["SKU"])
        cur=row["Currency of Proceeds"].strip()
        if cur:cur=data.currency_code(cur)
        units=Decimal(row["Units"]);amount=units*Decimal(row[proceeds_field])
        if not cur and amount:raise data.DataError("REPORT_CURRENCY_UNKNOWN")
        key=(sku,day,cur)
        r=totals.setdefault(key,dict(external_id=sku,day=day,currency=cur,proceeds=Decimal(0),downloads=Decimal(0),iap_units=Decimal(0)))
        r["proceeds"]+=amount
        if typ in APPLE_INITIAL:r["downloads"]+=units
        if typ in APPLE_IAP:r["iap_units"]+=units
        if not parent:
            aid=row["Apple Identifier"].strip()
            names[sku]=(str(row["Title"] or sku)[:200],aid if re.fullmatch(r"[0-9]{5,24}",aid) else "")
    rows=[]
    for row in totals.values():
        row["proceeds"]=data.decimal_value(row["proceeds"])
        row["name"],row["apple_id"]=names.get(row["external_id"],("",""))
        rows.append(row)
    # Reconcile each nonblank currency with original account parser (no double counting).
    actual=defaultdict(Decimal)
    for r in rows:
        if r["currency"]:actual[r["currency"]]+=r["proceeds"]
    expected={r[2]:r[3] for r in validated}
    if any(actual.get(k,0)!=v for k,v in expected.items()) or any(v and k not in expected for k,v in actual.items()):
        raise data.DataError("APPLE_APP_TOTAL_MISMATCH")
    return rows


def count_metric(m,key):
    raw=m[key]["integerValue"]
    if isinstance(raw,bool) or not re.fullmatch(r"\d{1,18}",str(raw)):raise data.DataError("INVALID_ADMOB_COUNT")
    return int(raw)


def admob_app_rows(report,account,start,end):
    data.parse_admob(report,account,start,end)
    header=next(r["header"] for r in report if "header" in r)
    cur=data.currency_code(header["localizationSettings"]["currencyCode"])
    rows=[]
    for entry in report:
        if "row" not in entry:continue
        r=entry["row"];fields=r["dimensionValues"]; app=fields["APP"]
        aid=identifier(app["value"])
        if not re.fullmatch(r"ca-app-pub-\d{8,30}~\d{3,30}",aid) or not aid.startswith("ca-app-"+account.split("/")[-1]+"~"):
            raise data.DataError("INVALID_ADMOB_APP_ID")
        day=data.date_from(fields["DATE"]["value"]);m=r["metricValues"]
        rows.append(dict(external_id=aid,name=str(app.get("displayLabel") or "")[:200],day=day,currency=cur,
            proceeds=data.decimal_value(Decimal(str(m["ESTIMATED_EARNINGS"]["microsValue"]))/1_000_000),
            impressions=count_metric(m,"IMPRESSIONS"),requests=count_metric(m,"AD_REQUESTS"),matched=count_metric(m,"MATCHED_REQUESTS")))
    if len({(r["external_id"],r["day"],r["currency"]) for r in rows})!=len(rows):
        raise data.DataError("DUPLICATE_APP_DAILY_ROWS")
    return rows


def admob_collect(creds,start,end):
    access=data.refresh_access(creds["refresh_token"])
    res=data.request_json("GET",ADMOB_BASE+"/accounts",token=access,params={"pageSize":50})
    accounts=res.get("account",[])
    if not isinstance(accounts,list) or not accounts or res.get("nextPageToken") or len(accounts)>50:
        raise data.DataError("ACCOUNT_NOT_FOUND_OR_PAGINATED")
    rows=[]
    for a in accounts:
        aid=str(a.get("name",""))
        if not re.fullmatch(r"accounts/pub-\d{8,30}",aid):raise data.DataError("INVALID_ACCOUNT_ID")
        report=data.request_json("POST",ADMOB_BASE+"/"+aid+"/networkReport:generate",token=access,body={"reportSpec":{
            "dateRange":{"startDate":data.dct(start),"endDate":data.dct(end)},"dimensions":["DATE","APP"],
            "metrics":["ESTIMATED_EARNINGS","IMPRESSIONS","AD_REQUESTS","MATCHED_REQUESTS"],
            "localizationSettings":{"currencyCode":data.currency_code(a.get("currencyCode"))},"maxReportRows":100000}})
        rows.extend(admob_app_rows(report,aid,start,end))
    if len({(r["external_id"],r["day"],r["currency"]) for r in rows})!=len(rows):raise data.DataError("DUPLICATE_APP_DAILY_ROWS")
    return rows


def lock_connection(conn):
    return BusinessDataConnection.objects.filter(pk=conn.pk,revision=conn.revision,state__in=["authorized","connected","error"]).exclude(sealed="").update(updated_at=timezone.now())


@transaction.atomic
def persist_catalog(conn,rows):
    if not lock_connection(conn):return False
    now=timezone.now()
    for r in rows:
        source,_=BusinessAppSource.objects.get_or_create(provider="apple",external_id=r["external_id"],defaults={"observed_at":now})
        source.name=r["name"];source.apple_id=r["apple_id"];source.bundle_id=r["bundle_id"];source.observed_at=now
        source.status_error=r["status_error"]
        if not r["status_error"]:
            source.versions=r["versions"];source.catalog_at=now
        source.save()
    return True


@transaction.atomic
def persist_daily(conn,days,rows):
    if not days or not lock_connection(conn):return False
    now=timezone.now();sources={}
    for r in rows:
        key=r["external_id"]
        if key in sources: continue
        source,_=BusinessAppSource.objects.get_or_create(provider=conn.provider,external_id=key,defaults={"observed_at":now})
        source.observed_at=now
        if r.get("name") and (not source.name or not source.catalog_at):source.name=r["name"]
        if r.get("apple_id") and not source.apple_id:source.apple_id=r["apple_id"]
        source.save()
        sources[key]=source
    BusinessAppDaily.objects.filter(source__provider=conn.provider,day__in=days).delete()
    fields=("day","currency","proceeds","downloads","iap_units","impressions","requests","matched")
    BusinessAppDaily.objects.bulk_create([BusinessAppDaily(source=sources[r["external_id"]],**{k:r[k] for k in fields if k in r}) for r in rows],batch_size=500)
    return True


@transaction.atomic
def claim(key,now,force=False):
    state,_=BusinessAppSync.objects.get_or_create(key=key)
    # first write locks the row, then the due check.
    BusinessAppSync.objects.filter(pk=state.pk).update(key=key)
    state.refresh_from_db()
    if state.state=="running" and state.last_attempt and now-state.last_attempt<timedelta(minutes=30):return False
    if not force and state.last_attempt and now-state.last_attempt<SYNC_INTERVAL:return False
    state.state="running";state.last_attempt=now;state.detail="";state.save()
    return True


def finish(key,state,detail,ok=False):
    values={"state":state,"detail":detail[:160]}
    if ok:values["last_success"]=timezone.now()
    BusinessAppSync.objects.filter(key=key).update(**values)
    return state


def sync_one(key,provider,force=False):
    if halted():return "HALTED"
    if not claim(key,timezone.now(),force):return "NOT_DUE"
    conn=BusinessDataConnection.objects.filter(provider=provider,state__in=["authorized","connected","error"]).exclude(sealed="").first()
    if not conn:return finish(key,"disconnected","보고서 연결 없음")
    try:
        creds=data.unseal(conn.sealed)
        if key=="apple_catalog":
            rows=catalog(creds)
            if not persist_catalog(conn,rows):return finish(key,"unavailable","REVOKED_DURING_SYNC")
            errors=sum(bool(r["status_error"]) for r in rows)
            return finish(key,"partial" if errors else "ok",f"앱 {len(rows)}개 · 버전 확인 실패 {errors}개",not errors)
        if key=="apple_sales":
            end=data.apple_report_end();days=[];rows=[]
            for i in range(7):
                day=end-timedelta(days=i)
                raw=data.download_apple(creds,day)
                if raw is not None:
                    rows.extend(apple_app_rows(raw,creds["vendor_number"],day));days.append(day)
            if not days:raise data.DataError("APPLE_REPORT_NOT_AVAILABLE")
        else:
            end=timezone.localdate()-timedelta(days=1);start=end-timedelta(days=6)
            rows=admob_collect(creds,start,end);days=[start+timedelta(days=i) for i in range(7)]
        if not persist_daily(conn,days,rows):return finish(key,"unavailable","REVOKED_DURING_SYNC")
        return finish(key,"ok",f"{len(days)}/7일 응답 · {len(rows)}개 앱·통화 일별 행",True)
    except Exception as exc:
        return finish(key,"unavailable",str(exc) if isinstance(exc,data.DataError) else "REPORT_FORMAT_OR_NETWORK_ERROR")


def sync_due(force=False):
    return {key:sync_one(key,provider,force) for key,provider in KEYS}


def source_rows():
    end=timezone.localdate()-timedelta(days=1);start=end-timedelta(days=6)
    result=[]
    for s in BusinessAppSource.objects.select_related("project"):
        q=s.daily.filter(day__range=(start,end))
        summary=q.aggregate(first=Min("day"),last=Max("day"),downloads=Sum("downloads"),iap=Sum("iap_units"),
                            impressions=Sum("impressions"),requests=Sum("requests"),matched=Sum("matched"))
        amounts=list(q.exclude(currency="").values("currency").annotate(amount=Sum("proceeds")).order_by("currency"))
        latest=s.versions[0] if s.versions else None
        released=next((r for r in s.versions if r.get("state") in RELEASED),None)
        tip=""
        if s.provider=="admob" and summary["requests"] is not None and summary["requests"]>0:
            if summary["matched"]==0:tip="광고 요청에 응답 없음 · 앱 승인·광고 단위·정책 점검"
            elif summary["impressions"]==0:tip="광고 응답은 있으나 노출 없음 · 화면 로딩·광고 표시 점검"
            elif summary["matched"] and summary["impressions"]/summary["matched"]<0.25:tip="광고 응답 대비 노출 적음 · 표시 흐름 검토"
        if s.provider=="apple" and summary["downloads"] and summary["downloads"]>=30 and summary["iap"]==0:
            tip="다운로드 기록은 있으나 인앱 구입 순수량 0 · 가격·구매 흐름 점검"
        result.append(dict(source=s,stats=summary,amounts=amounts,latest=latest,released=released,tip=tip))
    return dict(rows=result,start=start,end=end,sync=list(BusinessAppSync.objects.order_by("key")))


def link_source(source,project):
    # One explicit source identity can only be associated to one project.
    source.project=project
    source.save(update_fields=["project"])


@transaction.atomic
def apply_release(source):
    """Owner confirms a mapped provider status, not a store submission."""
    if source.provider!="apple" or not source.project_id or source.status_error or not source.catalog_at or timezone.now()-source.catalog_at>timedelta(days=1):
        return False
    if not source.apple_id or not any(v.get("state") in RELEASED for v in source.versions):
        return False
    p=source.project
    if p.stage=="growth":return True
    p.stage="released";p.stage_changed_at=timezone.now()
    p.store_url="https://apps.apple.com/app/id"+source.apple_id
    p.save(update_fields=["stage","stage_changed_at","store_url","updated_at"])
    return True


def marketing_drafts():
    """Copy-ready, no-claim launch drafts; only recently verified released apps."""
    drafts=[]
    now=timezone.now()
    for s in BusinessAppSource.objects.filter(provider="apple",project__isnull=False,project__is_active=True,status_error="",catalog_at__gte=now-timedelta(days=1)).select_related("project"):
        if not re.fullmatch(r"[0-9]{5,24}",s.apple_id) or not any(v.get("state") in RELEASED for v in s.versions):continue
        p=s.project
        url="https://apps.apple.com/app/id"+s.apple_id
        facts=p.fact_lines
        english=[]; japanese=[]
        # Translations only when the corresponding verified project fact exists.
        for fact in facts:
            if fact=="일반·공학 계산기와 계산 기록, 복사·붙여넣기":
                english.append("Standard and scientific calculations, history, and copy/paste.")
                japanese.append("標準・科学計算、計算履歴、コピー＆ペースト。")
            elif fact=="스와이프로 보관·검토 선택, 동일 및 흐린 사진·스크린샷 찾기":
                english.append("Swipe to keep or review photos, and find duplicates, blurry photos and screenshots.")
                japanese.append("スワイプで写真を整理し、重複・ぼやけた写真やスクリーンショットを確認。")
            elif fact=="Pro는 1회 인앱 구매: 유사 사진 정리·압축 기능 및 광고 제거":
                english.append("Optional one-time Pro purchase for similar-photo cleanup, compression and an ad-free experience.")
                japanese.append("買い切りのProで類似写真整理・圧縮・広告非表示。")
            elif fact=="컴퓨터 연습과 로컬 2인 대결":
                english.append("Practice against the computer or play locally with a friend.")
                japanese.append("コンピュータとの対局や、2人でのローカル対戦。")
            elif fact=="전술 퍼즐과 오프닝 학습, 초보자 튜토리얼":
                english.append("Explore tactical puzzles, openings, and beginner tutorials.")
                japanese.append("戦術パズル、オープニング学習、初心者向けチュートリアル。")
        name=s.name or p.name
        ko="\n".join([f"{name} · App Store",p.summary,*facts[:2],f"앱 확인: {url}"])
        en="\n".join([f"Discover {name} on the App Store.",*english,f"View the app: {url}"])
        ja="\n".join([f"App Storeで{name}をチェック。",*japanese,url])
        drafts.append(dict(id=s.pk,name=name,missing_facts=not bool(facts),ko=ko,en=en,ja=ja))
    return drafts
