"""Owner controls and public opt-in survey. ZIP and real payment never exposed."""
import re
import secrets
from django.contrib import messages
from django.conf import settings
from django.contrib.auth.decorators import user_passes_test
from django.http import Http404,HttpResponseBadRequest
from django.shortcuts import get_object_or_404,redirect,render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST
from .business_data_views import owner
from .business_digital import CATALOG
from .business_digital_models import BusinessDigitalProduct
from .business_pilot_models import BusinessProductPilot,CHOICES,LINK_SOURCES
from .business_pilot import prepare,start,close,is_open,respond,results,recommendation,DAYS,MIN_RESPONSES,YES_TARGET,channel_results

COOKIE="abc_pilot_response"
# Synthetic examples of implemented calculations; not customer data or usage reports.
EXAMPLES={
    "household-budget":("식비 예산 100,000원 · 지출 120,000원","차액 +20,000원"),
    "study-tracker":("영어 목표 60분 · 실제 45분","달성률 75%"),
    "seller-inventory":("기초 10개 · 입고 5개 · 출고 3개","잔여 재고 12개"),
    "budget-compare":("비교 수량 10㎡ · 단가 1,000원 / 1,200원","계획 10,000원 · 비교 12,000원"),
    "progress-log":("목표 20㎡ · 실적 15㎡","실적률 75%"),
    "inspection-log":("조치 상태 대기 1건 · 보완 1건 · 완료 1건","상태별 기록 1건씩"),
}

def blocked_user(request):
    return request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser)

def public_headers(response):
    response["X-Robots-Tag"]="noindex, nofollow"
    response["Referrer-Policy"]="no-referrer"
    response["X-Content-Type-Options"]="nosniff"
    return response

def cookie_data(request,token):
    value=request.get_signed_cookie(COOKIE,default="",salt=str(token),max_age=DAYS*86400)
    nonce,_,source=value.partition(".")
    if not re.fullmatch(r"[0-9a-f]{64}",nonce):return "","unknown"
    return nonce,source if source in LINK_SOURCES else "unknown"

def campaign_drafts(pilot):
    domain=getattr(settings,"SITE_DOMAIN","")
    if not re.fullmatch(r"[a-zA-Z0-9.-]+",domain) or not is_open(pilot):
        return []
    base="https://"+domain+reverse("business_pilot_survey",args=[pilot.token])
    price=f"{pilot.price_krw:,}"
    english={
      "household-budget":"a Korean-language household budget and expense tracker",
      "study-tracker":"a Korean-language weekly study-goal tracker",
      "seller-inventory":"a Korean-language inventory tracker for small sellers",
      "budget-compare":"a Korean-language construction cost comparison tool",
      "progress-log":"a Korean-language progress tracker",
      "inspection-log":"a Korean-language inspection-action tracker",
    }[pilot.product.key]
    title=CATALOG[pilot.product.key]["title"]
    return [
      {"code":"website","label":"자체 홈페이지","text":f"ABCHICKEND {title} 출시 전 구매 의향 조사입니다. 제안 가격 {price}원, 결제나 예약은 받지 않습니다.\n{base}?src=website"},
      {"code":"blog","label":"국내 블로그","text":f"{title}를 검수했습니다. 한국어 오프라인 웹 도구의 가격·기능을 살펴보고 구매 의향을 알려주세요. 제안 가격 {price}원 · 실제 판매 및 결제 없음.\n{base}?src=blog"},
      {"code":"global","label":"해외 채널 영어 초안","text":f"ABCHICKEND is inviting feedback on {english} for desktop browsers. Proposed one-time price: KRW {price}. The survey and tool are currently in Korean. No purchase, preorder or payment is taken.\n{base}?src=global"},
    ]

def survey_context(pilot,preview=False,**kwargs):
    config=CATALOG[pilot.product.key]
    return dict(pilot=pilot,title=config["title"],audience=config["audience"],note=config["note"],
                choices=CHOICES,price_label=f"{pilot.price_krw:,}",preview=preview,example=EXAMPLES.get(pilot.product.key),**kwargs)

@never_cache
@user_passes_test(owner)
@require_GET
def board(request):
    pilots=list(BusinessProductPilot.objects.select_related("product").defer("product__artifact")[:60])
    for p in pilots:
        p.result=results(p);p.recommendation=recommendation(p,p.result);p.open=is_open(p)
        p.expired=bool(p.state=="running" and p.ends_at and p.ends_at<=timezone.now())
        p.channels=channel_results(p)
        p.campaigns=campaign_drafts(p) if p.open else []
    products=BusinessDigitalProduct.objects.filter(state="approved").exclude(pilots__state__in=["draft","running"])
    return render(request,"core/business_pilot.html",dict(tab="pilot",pilots=pilots,products=products,
                days=DAYS,min_responses=MIN_RESPONSES,yes_target=YES_TARGET))

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def create(request,pk):
    get_object_or_404(BusinessDigitalProduct,pk=pk)
    p,new=prepare(pk)
    if p is None:return HttpResponseBadRequest("승인·무결성 확인된 상품만 가능합니다.")
    messages.success(request,"비공개 조사 초안을 만들었습니다." if new else "이미 진행 전 또는 진행 중인 조사가 있습니다.")
    return redirect("business_pilot")

@never_cache
@user_passes_test(owner)
@require_GET
def preview(request,pk):
    pilot=get_object_or_404(BusinessProductPilot.objects.select_related("product").defer("product__artifact"),pk=pk)
    if pilot.product.key not in CATALOG:raise Http404
    return public_headers(render(request,"core/business_pilot_public.html",survey_context(pilot,preview=True)))

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def action(request,pk):
    get_object_or_404(BusinessProductPilot,pk=pk)
    op=request.POST.get("action")
    if op=="start" and all(request.POST.get(k)=="yes" for k in ("reviewed","publish_confirm","no_payment")):
        ok=start(pk,request.user)
    elif op=="stop":
        ok=close(pk,stop=True)
    elif op=="finish":
        ok=close(pk)
    else:return HttpResponseBadRequest("명령 또는 공개 승인 확인이 필요합니다.")
    if not ok:return HttpResponseBadRequest("상품·실험 상태를 확인하세요.")
    messages.success(request,"조사 상태를 변경했습니다. 결제와 외부 홍보는 실행하지 않았습니다.")
    return redirect("business_pilot")

def get_open(token):
    pilot=get_object_or_404(BusinessProductPilot.objects.select_related("product").defer("product__artifact"),token=token)
    if not is_open(pilot):raise Http404
    return pilot

@never_cache
@require_GET
def survey(request,token):
    pilot=get_open(token)
    preview=blocked_user(request)
    response=public_headers(render(request,"core/business_pilot_public.html",survey_context(pilot,preview=preview)))
    if not preview and not cookie_data(request,token)[0]:
        source=request.GET.get("src","direct")
        if source not in LINK_SOURCES:source="direct"
        response.set_signed_cookie(COOKIE,secrets.token_hex(32)+"."+source,salt=str(token),max_age=DAYS*86400,
            httponly=True,secure=True,samesite="Lax",path=reverse("business_pilot_survey",args=[token]))
    return response

@never_cache
@require_POST
@csrf_protect
def submit(request,token):
    pilot=get_open(token)
    if blocked_user(request):
        return HttpResponseBadRequest("관리자 테스트는 집계하지 않습니다.")
    nonce,source=cookie_data(request,token)
    choice=request.POST.get("choice")
    if not nonce or choice not in dict(CHOICES):
        return HttpResponseBadRequest("조사 화면에서 선택 후 제출해 주세요.")
    created=respond(token,nonce,choice,source=source)
    if created is None:raise Http404
    return public_headers(render(request,"core/business_pilot_public.html",survey_context(pilot,submitted=True,duplicate=not created)))
