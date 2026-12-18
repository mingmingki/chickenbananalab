"""Owner-only, branded test storefront; real collection is deliberately unavailable."""
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.http import Http404,HttpResponse,HttpResponseBadRequest
from django.shortcuts import get_object_or_404,redirect,render
from django.urls import reverse
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST
from .business_digital_models import BusinessDigitalProduct
from .business_store_models import BusinessTestListing,BusinessTestOrder
from . import business_store as store
from . import business_store_gateway as gateway

def headers(response):
    response["Referrer-Policy"]="no-referrer"
    response["X-Robots-Tag"]="noindex, nofollow"
    response["X-Content-Type-Options"]="nosniff"
    return response

@never_cache
@user_passes_test(store.owner)
@require_GET
def board(request):
    products=BusinessDigitalProduct.objects.filter(state="approved",test_listing__isnull=True).defer("artifact")
    listings=BusinessTestListing.objects.select_related("product").defer("artifact","product__artifact")
    orders=BusinessTestOrder.objects.filter(buyer=request.user).select_related("listing").defer("listing__artifact","payment_key")[:60]
    return headers(render(request,"core/business_test_store.html",dict(tab="test_store",products=products,
        listings=listings,orders=orders,gateway_ready=bool(gateway.config()),metrics=store.metrics(request.user))))

@never_cache
@user_passes_test(store.owner)
@require_POST
@csrf_protect
def prepare(request,pk):
    get_object_or_404(BusinessDigitalProduct,pk=pk)
    listing,new=store.prepare_listing(pk)
    if not listing:return HttpResponseBadRequest("검수·무결성 확인된 상품만 가능합니다.")
    messages.success(request,"테스트 상품을 준비했습니다." if new else "이미 테스트 상품이 있습니다.")
    return redirect("business_test_store")

@never_cache
@user_passes_test(store.owner)
@require_POST
@csrf_protect
def listing_action(request,pk):
    get_object_or_404(BusinessTestListing,pk=pk)
    op=request.POST.get("action")
    if op=="enable" and request.POST.get("test_only")=="yes":ok=store.set_listing(pk,True)
    elif op=="disable":ok=store.set_listing(pk,False)
    else:return HttpResponseBadRequest("테스트 전용 승인 확인이 필요합니다.")
    if not ok:return HttpResponseBadRequest("파일·상품 승인·가격을 확인하세요.")
    return redirect("business_test_store")

@never_cache
@user_passes_test(store.owner)
@require_POST
@csrf_protect
def order_create(request,pk):
    if request.POST.get("test_only")!="yes":return HttpResponseBadRequest("테스트 주문 확인이 필요합니다.")
    order,new=store.make_order(pk,request.user)
    if not order:return HttpResponseBadRequest("테스트 설정, 상품 가격 또는 파일 상태를 확인하세요.")
    return redirect("business_test_order",token=order.token)

def own_order(request,token):
    if not store.owner(request.user):raise Http404
    return get_object_or_404(BusinessTestOrder.objects.select_related("listing__product").defer(
        "listing__artifact","listing__product__artifact"),token=token,buyer=request.user)

@never_cache
@require_GET
def order_page(request,token):
    order=own_order(request,token)
    cfg=gateway.config()
    checkout=None
    if cfg and order.state=="created" and order.listing.enabled and store.matches_candidate(order.listing):
        checkout=dict(clientKey=cfg["client"],customerKey=salted_hmac("abc.store.test.customer",str(request.user.pk)).hexdigest(),
            amount=order.amount_krw,orderId=order.order_id,orderName=order.listing.title,
            successUrl=cfg["origin"]+reverse("business_test_return",args=[token]),
            failUrl=cfg["origin"]+reverse("business_test_failure",args=[token]))
    return headers(render(request,"core/business_test_checkout.html",dict(order=order,checkout=checkout,
       gateway_ready=bool(cfg),price=f"{order.amount_krw:,}")))

@never_cache
@require_GET
def payment_return(request,token):
    order=own_order(request,token)
    # GET callback is informational only. No automatic server payment approval.
    if order.state!="created":return headers(redirect("business_test_order",token=token))
    if not gateway.config() or not store.valid_return(order,request.GET.get("orderId"),request.GET.get("amount"),request.GET.get("paymentKey")):
        return headers(HttpResponseBadRequest("테스트 주문번호·금액·인증 키를 확인하세요. 승인하지 않았습니다."))
    return headers(render(request,"core/business_test_checkout.html",dict(order=order,price=f"{order.amount_krw:,}",
        returned=True,return_key=request.GET["paymentKey"])))

@never_cache
@require_GET
def failure(request,token):
    own_order(request,token)
    messages.warning(request,"테스트 결제창을 완료하지 못했습니다. 승인이나 결제 완료로 기록하지 않습니다.")
    return headers(redirect("business_test_order",token=token))

@never_cache
@require_POST
@csrf_protect
def order_action(request,token):
    order=own_order(request,token)
    op=request.POST.get("action")
    if op=="confirm":
        if request.POST.get("test_only")!="yes":return HttpResponseBadRequest("테스트 승인 확인이 필요합니다.")
        ok=store.verify_order(order.pk,request.user,request.POST.get("orderId"),request.POST.get("amount"),request.POST.get("paymentKey"))
        messages.info(request,"서버 테스트 승인 확인 완료." if ok else "승인 미확인. 재승인 대신 결제 상태 조회를 사용하세요.")
    elif op=="lookup":
        ok=store.reconcile(order.pk,request.user)
        messages.info(request,"테스트 승인 상태를 확인했습니다." if ok else "테스트 승인 상태를 확인할 수 없습니다.")
    elif op=="abandon":
        if not store.abandon(order.pk,request.user):return HttpResponseBadRequest("승인 요청 기록이 있는 주문은 임의 삭제할 수 없습니다.")
    else:return HttpResponseBadRequest("지원하지 않는 명령입니다.")
    return redirect("business_test_order",token=token)

@never_cache
@require_POST
@csrf_protect
def file_download(request,token):
    order=own_order(request,token)
    result=store.download(order.pk,request.user)
    if not result:raise Http404
    data,name=result
    response=HttpResponse(data,content_type="application/zip")
    response["Content-Disposition"]=f'attachment; filename="{name}"'
    return headers(response)
