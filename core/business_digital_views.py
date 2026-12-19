"""Owner-only private product studio. No checkout, publication or external integrations."""
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest, Http404
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST
from .business_data_views import owner
from .business_digital_models import BusinessDigitalProduct
from .business_digital import CATALOG, demand_snapshot, propose, build_product, verified_artifact, listing_text
from .business_company_models import BusinessWorkItem

@never_cache
@user_passes_test(owner)
@require_GET
def studio(request):
    products=list(BusinessDigitalProduct.objects.defer('artifact').all())
    for p in products:p.listing=listing_text(p)
    existing={p.key for p in products}
    candidates=[dict(key=k,**c,demand=demand_snapshot(k)) for k,c in CATALOG.items() if k not in existing]
    return render(request,'core/business_digital.html',dict(tab='digital',products=products,candidates=candidates))

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def create(request):
    key=request.POST.get('key','')
    if key not in CATALOG:return HttpResponseBadRequest('지원하지 않는 상품입니다.')
    obj,new=propose(key)
    messages.success(request,'비공개 상품 초안을 만들었습니다.' if new else '이미 동일 상품이 있습니다.')
    return redirect('business_digital')

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
@transaction.atomic
def action(request,pk):
    obj=get_object_or_404(BusinessDigitalProduct.objects.select_for_update(),pk=pk)
    op=request.POST.get('action')
    if op=='build' and obj.state=='draft':
        if not build_product(obj.pk):return HttpResponseBadRequest('상품 제작 상태를 확인하세요.')
        messages.success(request,'오프라인 도구 ZIP과 무결성 검사를 완료했습니다. 검수 전 공개하지 않습니다.')
    elif op=='approve' and obj.state=='review':
        checks=('tested','rights','price_confirmed')
        try:price=int(request.POST.get('price',''))
        except (ValueError,TypeError):price=0
        note=request.POST.get('note','').strip()
        if (not all(request.POST.get(x)=='yes' for x in checks) or not 100<=price<=1000000
                or not 8<=len(note)<=500 or not verified_artifact(obj)):
            messages.error(request,'테스트·사용권·가격 확인, 검수 기록 및 파일 무결성을 확인하십시오.')
            return redirect('business_digital')
        obj.suggested_price_krw=price;obj.state='approved';obj.approved_by=request.user;obj.approved_at=timezone.now();obj.review_note=note
        obj.save(update_fields=['suggested_price_krw','state','approved_by','approved_at','review_note','updated_at'])
        BusinessWorkItem.objects.filter(key=f'digital-review:{obj.pk}',status='review').update(status='done',updated_at=timezone.now())
        messages.success(request,'판매 준비 승인 기록을 저장했습니다. 공개 판매와 결제는 별도 작업입니다.')
    elif op=='reject' and obj.state in ('draft','review'):
        obj.state='rejected';obj.save(update_fields=['state','updated_at'])
        BusinessWorkItem.objects.filter(key=f'digital-review:{obj.pk}',status='review').update(status='done',updated_at=timezone.now())
        messages.success(request,'보류했습니다. 기존 파일과 수요 기록은 보존합니다.')
    else:return HttpResponseBadRequest('현재 상태에서 허용되지 않는 명령입니다.')
    return redirect('business_digital')

@never_cache
@user_passes_test(owner)
@require_GET
def download(request,pk):
    obj=get_object_or_404(BusinessDigitalProduct,pk=pk)
    if obj.state not in ('review','approved','rejected') or not verified_artifact(obj):
        raise Http404
    response=HttpResponse(bytes(obj.artifact),content_type='application/zip')
    response['Content-Disposition']=f'attachment; filename="abchickend-{obj.key}-{obj.artifact_version}.zip"'
    response['Cache-Control']='private, no-store'
    response['X-Content-Type-Options']='nosniff'
    response['X-Robots-Tag']='noindex, nofollow'
    return response
