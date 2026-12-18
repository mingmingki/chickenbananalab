from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST
from .business_data_views import owner
from .business_market import COUNTRIES,latest_charts,opportunity_signals,scan,market_product_proposal

@never_cache
@user_passes_test(owner)
@require_GET
def board(request):
    markets=latest_charts()
    return render(request,"core/business_market.html",{"tab":"market","markets":markets,"opportunities":opportunity_signals(markets)})

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def refresh(request):
    country=request.POST.get("country")
    if country not in COUNTRIES:
        return HttpResponseBadRequest("지원하지 않는 시장입니다.")
    n=scan(country)
    messages.info(request,"무료·유료 차트 수집을 시도했습니다. 아래 수집 상태를 확인하세요." if n else "오늘 이미 수집을 시도했습니다. 다음 조사일에 다시 확인합니다.")
    return redirect("business_market")

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def propose_market(request):
    product,created=market_product_proposal(request.POST.get("key"))
    if product is None:
        return HttpResponseBadRequest("최근 시장 참고 근거가 있는 지원 상품만 기획할 수 있습니다.")
    messages.success(request,"시장 참고 근거를 보존한 비공개 초안을 만들었습니다." if created else "이미 동일 상품이 있습니다.")
    return redirect("business_digital")
