"""Reconcile the public first-party app catalog with the operational product board.

Only exact, recently observed store identities from the existing country scanner
and already-public, curated MOBILE_APPS facts are used. Never infer unpublished
products, overwrite owner-entered facts, submit apps, or publish external posts.
"""
from datetime import timedelta
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from .business_app_intel_models import BusinessAppSource
from .business_company_models import BusinessWorkItem
from .business_flow_models import BusinessPolicy, BusinessProject
from .business_global_sources import app_store_id
from .business_outreach_coverage import COVERAGE_KEY, COUNTRIES, MOBILE_HOLD
from .mobile_apps import MOBILE_APPS
from .models import BusinessJob

# Match only known first-party identities, not fuzzy brand / title similarity.
PROJECT_NAMES = {
    "app": ("CALCULATOR PRO",),
    "pdf": ("PDF PRO",),
    "notes": ("NOTES PRO", "NOTES"),
    "compressor": ("COMPRESSOR PRO",),
    "cleaner": ("CLEANER PRO", "PHOTO CLEANER PRO"),
    "camera": ("CAMERA PRO",),
    "chess": ("CHESS",),
    "hangul": ("한글", "HANGUL", "ABCHICKEND 한글"),
    "english": ("ABCD English", "ENGLISH", "ENGLISH PRO"),
}
PAGE = "https://www.abchickend.com/program/download/"
MAX_EVIDENCE_AGE = timedelta(days=14)
KEY_PREFIX = "owned-catalog:"

def verified_markets(countries, aid, now):
    """Only the scanner's strict identity-checked records, not an assigned country."""
    found = []
    if not isinstance(countries, dict):
        return found
    for code, row in countries.items():
        if code not in COUNTRIES or code in MOBILE_HOLD or not isinstance(row, dict) or row.get("lookup_state") != "checked":
            continue
        stamp = row.get("last_lookup_success")
        try:
            date = parse_datetime(stamp) if isinstance(stamp,str) else None
        except ValueError:
            continue
        if not date or timezone.is_naive(date) or not now-MAX_EVIDENCE_AGE <= date <= now+timedelta(minutes=5):
            continue
        apps=row.get("apps") or {}
        if not isinstance(apps,dict):
            continue
        a=apps.get(aid,{})
        expected = f"https://apps.apple.com/{code.lower()}/app/id{aid}"
        if isinstance(a,dict) and a.get("state") == "listed" and a.get("url") == expected:
            found.append((code,date,expected))
    return sorted(found,key=lambda row:(row[0]!="KR",row[0]!="US",-row[1].timestamp(),row[0]))

def match_project(app, projects):
    aliases = {x.casefold() for x in PROJECT_NAMES[app["key"]]}
    candidates = [p for p in projects if p.name.casefold() in aliases or app_store_id(p.store_url) == app["store_id"]]
    if len(candidates)>1:
        return None,"multiple_project_matches"
    if not candidates:
        return None,""
    p=candidates[0]
    # Never replace a conflicting identity/explicitly paused or pre-release project.
    if not p.is_active or p.kind!="ios" or p.stage not in ("unset","released","growth"):
        return None,"project_state_requires_owner"
    if p.store_url and app_store_id(p.store_url)!=app["store_id"]:
        return None,"conflicting_store_id"
    return p,""

def record(app, *, state, detail, evidence, project=None, linked=False, changed=False):
    BusinessWorkItem.objects.update_or_create(key=KEY_PREFIX+app["store_id"],defaults={
        "role":"agent_app","kind":"app_catalog","status":"done" if state=="linked" else "blocked",
        "priority":3,"title":app["name"]+" · 공개 카탈로그 연결",
        "detail":detail,"source_url":evidence[0][2] if evidence else "",
        "payload":{"app_key":app["key"],"store_id":app["store_id"],"catalog_state":state,
                   "project_id":project.pk if project else None,"market_count":len(evidence),
                   "verified_market":evidence[0][0] if evidence else "",
                   "verified_at":evidence[0][1].isoformat() if evidence else "",
                   "apple_report_linked":linked,"changed":changed,"external_writes":0}})
 
@transaction.atomic
def sync_catalog(now=None):
    """Idempotently reconcile the curated products; one worker, no paid AI calls."""
    now=now or timezone.now()
    policy=BusinessPolicy.objects.filter(pk=1).first()
    if not policy or policy.halted or not BusinessJob.objects.filter(key="agent_app",state="active").exists():
        return {"paused":True,"linked":0,"changed":0,"apple_reports":0,"blocked":0}
    # Lock the existing scanner record to serialize reconciliation; no network call.
    coverage=BusinessWorkItem.objects.select_for_update().filter(key=COVERAGE_KEY).first()
    countries=(coverage.payload or {}).get("countries",{}) if coverage else {}
    result={"linked":0,"changed":0,"apple_reports":0,"blocked":0}
    projects=list(BusinessProject.objects.select_for_update().all())
    for app in MOBILE_APPS:
        aid=app["store_id"]
        evidence=verified_markets(countries,aid,now)
        p,reason=match_project(app,projects)
        if not evidence:
            reason="fresh_storefront_evidence_needed"
        # Exact authenticated Apple source association only; no AdMob guesses.
        sources=list(BusinessAppSource.objects.select_for_update().filter(provider="apple",apple_id=aid))
        if len(sources)>1 or (sources and sources[0].project_id and (not p or sources[0].project_id!=p.pk)):
            reason="conflicting_apple_source"
        if reason:
            record(app,state=reason,detail="자동 연결 보류 · "+reason, evidence=evidence,project=p)
            result["blocked"]+=1
            continue
        changed=False
        if p is None:
            p=BusinessProject.objects.create(name=PROJECT_NAMES[app["key"]][0],kind="ios",stage="unset")
            projects.append(p)
            changed=True
        updates=[]
        if p.stage=="unset":
            p.stage="released"
            p.stage_changed_at=now
            updates.extend(["stage","stage_changed_at"])
        defaults={"summary":app["tagline"],"facts":"\n".join(app["features"]),
                  "price":app["note"],"store_url":"https://apps.apple.com/app/id"+aid,
                  "page_url":PAGE+"#pd-"+app["icon"]}
        for field,value in defaults.items():
            if not getattr(p,field):
                setattr(p,field,value)
                updates.append(field)
        if updates:
            p.save(update_fields=updates+["updated_at"])
            changed=True
        linked=False
        if sources:
            s=sources[0]
            if s.project_id==p.pk:
                linked=True
            elif (s.external_id and not s.status_error and s.catalog_at
                  and now-timedelta(days=2)<=s.catalog_at<=now+timedelta(minutes=5)
                  and any(isinstance(v,dict) and v.get("state") in ("READY_FOR_DISTRIBUTION","READY_FOR_SALE") for v in s.versions)):
                # Apple daily reports are keyed by SKU, not numeric App Store ID.
                # The authenticated catalog's exact apple_id, release evidence,
                # uniqueness and unambiguous project mapping are the join key.
                s.project=p
                s.save(update_fields=["project"])
                linked=True
                changed=True
        record(app,state="linked",detail="공식 스토어 "+str(len(evidence))+"개 지역 확인 · 공개 소개/제품 보드 연결. 사용자 입력은 유지.",
               evidence=evidence,project=p,linked=linked,changed=changed)
        result["linked"]+=1
        result["changed"]+=int(changed)
        result["apple_reports"]+=int(linked)
    return result

def performance(now=None):
    """Public-page funnel metrics; a link click is not an installation or sale."""
    from .post_tools_models import PostToolClick
    from .models import ProgramDownload
    now=now or timezone.now()
    since=timezone.localdate(now)-timedelta(days=6)
    counts=dict(PostToolClick.objects.filter(day__gte=since,day__lte=timezone.localdate(now),
            tool__in=[app["key"] for app in MOBILE_APPS]).values("tool").annotate(n=Sum("clicks")).values_list("tool","n"))
    audit={w.key[len(KEY_PREFIX):]:w.payload or {} for w in BusinessWorkItem.objects.filter(kind="app_catalog",key__startswith=KEY_PREFIX)}
    apps=[]
    for app in MOBILE_APPS:
        info=audit.get(app["store_id"],{})
        apps.append(dict(name=app["name"],key=app["key"],clicks=counts.get(app["key"],0),
                         linked=info.get("catalog_state")=="linked",markets=info.get("market_count",0),
                         apple_report_linked=bool(info.get("apple_report_linked")),project_id=info.get("project_id")))
    pcs=[]
    for p in ProgramDownload.objects.filter(slug__in=("chickenbananalab-pdf","chickenbananalab-ss","chickenbananalab-zip")):
        count=(int(p.mac_download_count or 0) if p.mac_is_public and p.mac_file else 0)+(int(p.windows_download_count or 0) if p.windows_is_public and p.windows_file else 0)
        pcs.append(dict(name=p.name,downloads=count))
    return dict(apps=apps,linked=sum(x["linked"] for x in apps),total=len(apps),apple_reports=sum(x["apple_report_linked"] for x in apps),
                clicks=sum(x["clicks"] for x in apps),pcs=pcs,pc_downloads=sum(x["downloads"] for x in pcs))

def prepare_intro(now=None):
    """At most one pending first-party intro and one new request per day.
    Existing editor worker reserves shared budget; no auto-publish for app articles
    until real app screenshot / quality requirements are met.
    """
    from .business_editorial_models import BusinessEditorialRequest
    from .business_flow import queue_draft, facts_ready
    now=now or timezone.now()
    policy=BusinessPolicy.objects.filter(pk=1).first()
    if not policy or policy.halted or not policy.auto_draft:
        return "PAUSED"
    roles=("agent_app","agent_content","agent_quality")
    if BusinessJob.objects.filter(key__in=roles,state="active").count()!=len(roles):
        return "PAUSED"
    rows=performance(now)["apps"]
    ids=[row["project_id"] for row in rows if row["linked"] and row["project_id"]]
    prior=BusinessEditorialRequest.objects.filter(project_id__in=ids,purpose="intro")
    if prior.filter(state__in=("queued","running","saved"),published_at__isnull=True).exists():
        return "PREVIOUS_INTRO_PENDING"
    if prior.filter(created_at__date=timezone.localdate(now)).exists():
        return "DAILY_LIMIT"
    previous=set(prior.values_list("project_id",flat=True))
    for row in sorted(rows,key=lambda r:(-r["clicks"],r["name"])):
        if not row["linked"] or not row["project_id"] or row["project_id"] in previous:
            continue
        p=BusinessProject.objects.filter(pk=row["project_id"],is_active=True,stage__in=("released","growth")).first()
        if not p or not facts_ready(p):
            continue
        return queue_draft(p,"main","intro",now=now)
    return "NO_NEW_VERIFIED_PROJECT"
