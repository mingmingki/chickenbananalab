"""Owner-only, branded test storefront; real collection is deliberately unavailable."""
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.http import Http404,HttpResponse,HttpResponseBadRequest
from django.shortcuts import get_object_or_404,redirect,render
from django.urls import reverse
from django.core import signing
from urllib.parse import urlencode
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect,csrf_exempt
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

# Cross-site payment authentication cannot rely on a SameSite session cookie.
# The provider signature and time-limited signed order state are checked on POST.
# No database mutation/approval happens until the owner logs in and explicitly confirms.
AUTH_SALT="abc.store.nice.auth.v1"
STATE_SALT="abc.store.nice.state.v1"

def state_payload(order):
    return {"token":str(order.token),"buyer":order.buyer_id,"order":order.order_id,"amount":order.amount_krw}

def sign_state(order):
    return signing.dumps(state_payload(order),salt=STATE_SALT)

def valid_state(order,value):
    try:return signing.loads(value,salt=STATE_SALT,max_age=1800)==state_payload(order)
    except (signing.BadSignature,TypeError,ValueError):return False

def auth_ticket(order,tid):
    return signing.dumps({**state_payload(order),"tid":tid},salt=AUTH_SALT)

def ticket_tid(order,value):
    try:
        payload=signing.loads(value,salt=AUTH_SALT,max_age=900)
        if not isinstance(payload,dict):return None
        tid=payload.pop("tid",None)
        return tid if payload==state_payload(order) and gateway.key_valid(tid) else None
    except (signing.BadSignature,TypeError,ValueError):return None

@never_cache
@require_GET
def order_page(request,token):
    order=own_order(request,token)
    cfg=gateway.config()
    checkout=None
    ticket=request.GET.get("auth","")
    if cfg and order.state=="created" and ticket_tid(order,ticket):
        return headers(render(request,"core/business_test_checkout.html",dict(order=order,price=f"{order.amount_krw:,}",returned=True,auth_ticket=ticket)))
    if cfg and order.state=="created" and order.listing.enabled and store.matches_candidate(order.listing):
        checkout=dict(clientId=cfg["client"],method="card",amount=order.amount_krw,orderId=order.order_id,
            goodsName=order.listing.title.encode("utf-8")[:40].decode("utf-8","ignore"),returnUrl=cfg["origin"]+reverse("business_test_return",args=[token]),
            mallReserved=sign_state(order))
    return headers(render(request,"core/business_test_checkout.html",dict(order=order,checkout=checkout,
       gateway_ready=bool(cfg),price=f"{order.amount_krw:,}")))

@csrf_exempt
@never_cache
@require_POST
def payment_return(request,token):
    # NICEPAY sends application/x-www-form-urlencoded POST from a separate origin.
    # This narrowly exempt endpoint cannot approve or alter any order.
    if request.content_type!="application/x-www-form-urlencoded" or not gateway.config():
        return headers(HttpResponseBadRequest("테스트 인증 요청이 아닙니다."))
    order=get_object_or_404(BusinessTestOrder.objects.filter(state="created"),token=token)
    data=request.POST
    if not (valid_state(order,data.get("mallReserved","")) and gateway.valid_auth(data) and
            store.valid_return(order,data.get("orderId"),data.get("amount"),data.get("tid"))):
        return headers(HttpResponseBadRequest("테스트 인증 검증 실패. 승인하지 않았습니다."))
    response=redirect(reverse("business_test_order",args=[token])+"?"+urlencode({"auth":auth_ticket(order,data["tid"])}))
    response.status_code=303
    return headers(response)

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
        tid=ticket_tid(order,request.POST.get("auth_ticket",""))
        if not tid:return HttpResponseBadRequest("유효한 나이스페이 인증 결과가 필요합니다.")
        ok=store.verify_order(order.pk,request.user,order.order_id,str(order.amount_krw),tid)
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
