"""Public multilingual product catalog; click attribution only, no visitor profiling."""
import re
from urllib.parse import urlencode
from django.conf import settings
from django.db import transaction
from django.db.models import F, Sum
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_safe
from datetime import timedelta
from .global_catalog_data import LANGUAGES
from .mobile_apps import MOBILE_APPS, APP_BY_KEY, store_url
from .post_tools_models import PostToolClick
from .business_company_models import BusinessWorkItem

PRODUCT_KEYS = ("app","pdf","notes","compressor","cleaner","camera","chess","hangul","english")
PC_KEYS = ("pdf","ss","zip")
CATALOG_KEY = "community-outreach:global-conversion:v1"

def canonical(lang):
    return "https://" + settings.SITE_DOMAIN + reverse("global_catalog", args=[lang])

def catalog_context(lang):
    if lang not in LANGUAGES:
        raise Http404
    t = LANGUAGES[lang]
    texts = dict(zip(PRODUCT_KEYS,t["app"]))
    apps = []
    for app in MOBILE_APPS:
        key = app["key"]
        if key not in texts:
            continue
        version = re.search(r"\d+(?:\.\d+)?",app["requires"])
        apps.append({"key":key,"name":app["name"],"description":texts[key],
                     "icon_path":"core/images/apps/"+app["icon"]+".webp",
                     "requires":"iOS "+version.group()+"+" if version else "iOS",
                     "note":t["chess"] if key=="chess" else t["free"]+" · "+t["pro"],
                     "href":reverse("global_catalog_go",args=[lang,key])})
    pcs = [{"name":"ABCHICKEND "+key.upper(),"description":desc,
            "href":reverse("program_download_page")+"#pd-"+key}
           for key,desc in zip(PC_KEYS,t["pc"])]
    return {"lang":lang,"t":t,"apps":apps,"pcs":pcs,"canonical":canonical(lang),
            "alternates":[{"lang":k,"name":v["name"],"url":reverse("global_catalog", args=[k]),"absolute":canonical(k)} for k,v in LANGUAGES.items()]}

@require_safe
def catalog(request,lang):
    return render(request,"core/global_catalog.html",catalog_context(lang))

def click_key(lang,key):
    return "global-"+lang+"-"+key

def destination(lang,key):
    if lang not in LANGUAGES or key not in PRODUCT_KEYS or key not in APP_BY_KEY:
        raise Http404
    base=store_url(key)
    token=str(getattr(settings,"APPLE_CAMPAIGN_PROVIDER_TOKEN","") or "").strip()
    return base+"?"+urlencode({"pt":token,"ct":click_key(lang,key),"mt":"8"}) if token else base

@require_safe
def go(request,lang,key):
    target=destination(lang,key)
    from .calc_views import counted
    if request.method=="GET" and counted(request):
        try:
            with transaction.atomic():
                row,_=PostToolClick.objects.get_or_create(day=timezone.localdate(),tool=click_key(lang,key),post_id=0)
                PostToolClick.objects.filter(pk=row.pk).update(clicks=F("clicks")+1)
        except Exception:
            pass  # Conversion path remains available even if statistics fail.
    response=HttpResponseRedirect(target)
    response["X-Robots-Tag"]="noindex, nofollow"
    response["Cache-Control"]="no-store"
    return response

def sync_catalog_metrics(now=None):
    now=now or timezone.now()
    today=timezone.localdate(now)
    rows=PostToolClick.objects.filter(day__gte=today-timedelta(days=6),day__lte=today,tool__startswith="global-",post_id=0).values("tool").annotate(total=Sum("clicks"))
    counts={lang:{key:0 for key in PRODUCT_KEYS} for lang in LANGUAGES}
    for row in rows:
        parts=row["tool"].split("-")
        if len(parts)==3 and parts[1] in counts and parts[2] in counts[parts[1]]:
            counts[parts[1]][parts[2]]=row["total"]
    totals={lang:sum(entries.values()) for lang,entries in counts.items()}
    total=sum(totals.values())
    data={"date":today.isoformat(),"languages":list(LANGUAGES),"products":list(PRODUCT_KEYS),
          "7d_clicks":total,"by_language":totals,"by_product_language":counts,
          "note":"공식 앱스토어 이동 요청 집계(봇 필터 적용), 설치·구매·수익은 아님. 방문 조회와 별도."}
    BusinessWorkItem.objects.update_or_create(key=CATALOG_KEY,defaults={
        "role":"agent_distribution","kind":"outreach_conversion","title":"해외 언어별 앱 전환 경로 · 8개 언어",
        "source_url":canonical("en"),"status":"review","priority":1,
        "detail":"최근 7일 실제 App Store 이동 클릭 "+str(total)+"회 · "+", ".join(k+" "+str(v) for k,v in totals.items())+" · 설치/구매/매출 미확인.",
        "payload":data})
    return data
