import uuid
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST
from .business_data_views import owner
from .business_editorial import TARGET_CATEGORIES,queue_request,EditorialError,RESERVE_KRW
from .business_editorial_models import BusinessEditorialRequest
from .business_company_models import BusinessBudget
from .business_company import month_start

class EditorialForm(forms.Form):
    request_id=forms.UUIDField()
    target=forms.ChoiceField(choices=[("main","ABCHICKEND"),("blog","ABCHICKENDBLOG")])
    mode=forms.ChoiceField(choices=[("manual","직접 작성"),("ai","AI 작성 요청")])
    category=forms.CharField(max_length=30)
    title=forms.CharField(max_length=180,min_length=3)
    body=forms.CharField(max_length=7000,min_length=5)
    source_url=forms.URLField(max_length=700,required=False)
    def clean(self):
        cleaned=super().clean()
        if cleaned.get("category") not in dict(TARGET_CATEGORIES.get(cleaned.get("target"),[])):
            raise forms.ValidationError("선택 사이트의 카테고리를 골라 주세요.")
        if cleaned.get("mode")=="ai" and len(cleaned.get("body",""))<30:
            raise forms.ValidationError("AI 작성은 확인 가능한 참고자료나 메모를 30자 이상 입력하세요.")
        url=cleaned.get("source_url","")
        if url and not url.startswith(("https://","http://")):raise forms.ValidationError("참고자료 주소는 HTTPS/HTTP만 가능합니다.")
        return cleaned

@never_cache
@user_passes_test(owner)
@require_GET
def editorial(request):
    target=request.GET.get("target","blog")
    if target not in TARGET_CATEGORIES:target="blog"
    return render(request,"core/business_editorial.html",{
        "request_id":uuid.uuid4(),"target":target,"categories":TARGET_CATEGORIES,"requests":BusinessEditorialRequest.objects.all()[:50],
        "budget":BusinessBudget.objects.filter(month=month_start()).first(),"reserve":RESERVE_KRW
    })

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def editorial_submit(request):
    form=EditorialForm(request.POST)
    if not form.is_valid():
        messages.error(request,"입력 정보를 확인해 주세요. "+" ".join(str(err) for errs in form.errors.values() for err in errs)[:240])
        return redirect("business_editorial")
    values=dict(form.cleaned_data)
    nonce=values.pop("request_id")
    try:
        req,created=queue_request(request.user,nonce,values)
        messages.success(request,"작성 요청 등록. 다음 예약 실행에서 비공개 초안을 저장합니다." if created else "이미 등록된 요청입니다.")
    except EditorialError:
        messages.error(request,"요청 등록 실패.")
    return redirect("business_editorial")
