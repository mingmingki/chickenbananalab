"""Owner-only operational controls and photo library."""
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.core.paginator import Paginator
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST
from django.utils import timezone
from PIL import Image, UnidentifiedImageError
from .business_data_views import owner
from .business_ops_models import BusinessAsset
from .business_ops import ASSET_CATEGORIES, EMPLOYEES, MAX_INPUT, MAX_IMAGES, store_asset
from .business_flow_models import BusinessPolicy
from .models import BusinessJob,Post
from . import business_jobs
from .business_editorial import blog_rows
from urllib.parse import quote

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def control(request):
    action=request.POST.get("action")
    if action in ("publish_on","publish_off"):
        policy=BusinessPolicy.current()
        policy.auto_publish=action=="publish_on"
        policy.save(update_fields=["auto_publish","updated_at"])
        messages.success(request,"새 공식 출처 글의 자동 공개 정책을 변경했습니다. 과거 초안은 공개하지 않습니다.")
        return redirect("business_center")
    if action not in ("start","pause","run"):
        return HttpResponseBadRequest("지원하지 않는 운영 명령입니다.")
    jobs=list(BusinessJob.objects.filter(key__in=EMPLOYEES).values_list("pk","state"))
    queued=0
    for pk,state in jobs:
        if action=="pause":
            business_jobs.set_paused(pk,True)
        elif action=="start":
            business_jobs.set_paused(pk,False)
            queued+=business_jobs.request_run(pk,user=request.user)=="QUEUED"
        elif state=="active":
            queued+=business_jobs.request_run(pk,user=request.user)=="QUEUED"
    if action=="pause":
        messages.success(request,"향후 자동 업무를 일시중지했습니다. 이미 실행 중인 작업은 완료될 수 있습니다.")
    elif action=="start":
        messages.success(request,f"자동 운영을 켰습니다. 지금 점검 {queued}건 예약 · AI 글 작성은 기존 예약 시각과 월 한도를 따릅니다.")
    else:
        messages.success(request,f"활성 직원의 내부 점검 {queued}건 예약. 기존 일시중지/예산/실행 한도는 유지합니다.")
    return redirect("business_center")

def thumb_url(site,name):
    # Only a safe, existing stored media reference. No user URL fetch.
    if not name or name.startswith("/") or ".." in name.split("/") or "\\" in name or ":" in name:return ""
    origin="https://www.abchickend.com" if site=="메인" else "https://abchickendblog.com"
    return origin+"/media/"+quote(name,safe="/")

@never_cache
@user_passes_test(owner)
@require_GET
def assets(request):
    references=[]
    for p in Post.objects.filter(is_published=True).exclude(thumbnail="").exclude(thumbnail__isnull=True).only("pk","title","thumbnail").order_by("-created_at")[:18]:
        url=thumb_url("메인",p.thumbnail.name)
        if url:references.append(dict(site="ABCHICKEND",title=p.title,url=url,edit_id=p.pk,main=True))
    for pk,title,name in blog_rows("SELECT id,title,thumbnail FROM core_post WHERE is_published=1 AND thumbnail IS NOT NULL AND thumbnail<>'' ORDER BY created_at DESC LIMIT 18"):
        url=thumb_url("블로그",name)
        if url:references.append(dict(site="ABCHICKENDBLOG",title=title,url=url,edit_id=pk,main=False))
    page=Paginator(BusinessAsset.objects.defer("data"),24).get_page(request.GET.get("page"))
    return render(request,"core/business_assets.html",dict(assets=page,references=references,rights=BusinessAsset.RIGHTS,
                    categories=ASSET_CATEGORIES,limit=MAX_IMAGES))

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def asset_upload(request):
    image=request.FILES.get("image")
    if not image or image.size>MAX_INPUT:
        messages.error(request,"JPG·PNG·WebP 이미지(8MB 이하)를 선택하세요.")
        return redirect("business_assets")
    try:
        asset,created=store_asset(image.read(),name=request.POST.get("name","").strip(),rights=request.POST.get("rights",""),
                                  category=request.POST.get("category",""),source=request.POST.get("source","").strip())
        messages.success(request,"사진을 비공개 보관했습니다." if created else "동일한 사진이 이미 있습니다.")
    except (ValueError,OSError,UnidentifiedImageError,Image.DecompressionBombError):
        messages.error(request,"이미지 형식, 용량, 이름, 사용 권한과 보관 한도를 확인하세요.")
    return redirect("business_assets")

@never_cache
@user_passes_test(owner)
@require_GET
def asset_image(request,pk):
    asset=get_object_or_404(BusinessAsset,pk=pk)
    response=HttpResponse(bytes(asset.data),content_type="image/jpeg")
    response["Content-Disposition"]=f'inline; filename="abc-asset-{pk}.jpg"'
    response["X-Content-Type-Options"]="nosniff"
    response["Cache-Control"]="private, no-store"
    return response
