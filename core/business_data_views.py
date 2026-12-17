"""Owner-only connection center; no passwords or reusable browser sessions."""
import base64
import hashlib
import secrets
import time
import uuid
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.shortcuts import render,redirect
from django.http import HttpResponseBadRequest,HttpResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.debug import sensitive_post_parameters
from django.utils import timezone
from . import business_data as data
from .business_connection_models import BusinessDataConnection

def owner(user):
    return bool(user.is_authenticated and user.is_active and user.is_superuser)

def error(request,exc):
    message=str(exc) if isinstance(exc,data.DataError) else "CONNECTION_ERROR"
    messages.error(request,"작업을 완료하지 못했습니다: "+message[:120])
    return redirect("business_connections")

@never_cache
@user_passes_test(owner)
@require_GET
def connections(request):
    return render(request,"core/business_connections.html",data.overview())

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
@sensitive_post_parameters()
def configure(request):
    try:
        if request.POST.get("confirm")!="yes": raise data.DataError("CONFIRM_REQUIRED")
        data.configure_client(request.POST.get("client_id","").strip(),request.POST.get("client_secret","").strip(),request.user)
        messages.success(request,"OAuth 클라이언트를 암호화하여 저장했습니다. 이제 Google 계정 연결을 누르세요.")
    except Exception as exc:return error(request,exc)
    return redirect("business_connections")

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def google_start(request,provider):
    if provider not in data.SCOPES:return HttpResponseBadRequest("지원하지 않는 플랫폼입니다.")
    try:
        state=secrets.token_urlsafe(32); verifier=secrets.token_urlsafe(64)
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        target=data.auth_url(provider,state,challenge)
        config=BusinessDataConnection.objects.get(provider="google_client",state="configured")
        request.session["bc_oauth"]={"state":state,"verifier":verifier,"provider":provider,"user":request.user.pk,
                                    "at":int(time.time()),"revision":str(config.revision)}
        return redirect(target)
    except Exception as exc:return error(request,exc)

@never_cache
@require_GET
def google_callback(request):
    if not owner(request.user):
        # Do not propagate short-lived authorization codes into login next URLs.
        return redirect('business_connections')
    # One-shot state, session bound, PKCE. Never render or log provider response.
    flow=request.session.pop("bc_oauth",None)
    returned_state=request.GET.get("state","")
    if not flow or flow.get("user")!=request.user.pk or abs(time.time()-flow.get("at",0))>600 or not returned_state.isascii() or len(returned_state)>128 or not secrets.compare_digest(flow.get("state",""),returned_state):
        return error(request,data.DataError("OAUTH_SESSION_EXPIRED_OR_INVALID"))
    if request.GET.get("error"):
        return error(request,data.DataError("GOOGLE_CONSENT_CANCELLED"))
    provider=flow.get("provider"); code=request.GET.get("code","")
    if provider not in data.SCOPES or not 1<=len(code)<=4096:
        return error(request,data.DataError("INVALID_GOOGLE_CALLBACK"))
    try:
        config=BusinessDataConnection.objects.get(provider="google_client",state="configured")
        if str(config.revision)!=flow.get("revision"):raise data.DataError("CLIENT_CHANGED_RESTART")
        refresh=data.exchange_code(provider,code,flow["verifier"])
        data.save_grant(provider,refresh,request.user,client_revision=flow['revision'])
        messages.success(request,"읽기 전용 Google 인증 승인. 다음 보고서 수집 시 자동 조회합니다.")
    except Exception as exc:return error(request,exc)
    return redirect("business_connections")

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
@sensitive_post_parameters()
def apple_configure(request):
    try:
        if request.POST.get("confirm")!="yes":raise data.DataError("CONFIRM_REQUIRED")
        f=request.FILES.get("private_key")
        if not f or f.size>8192:raise data.DataError("INVALID_APPLE_TEAM_KEY")
        data.configure_apple(request.POST.get("issuer_id","").strip(),request.POST.get("key_id","").strip(),
                             request.POST.get("vendor_number","").strip(),f.read(8193).decode("ascii"),request.user)
        messages.success(request,"App Store Connect Sales 팀 키 암호화 등록. 다음 실제 보고서 수집을 기다립니다.")
    except Exception as exc:return error(request,exc)
    return redirect("business_connections")

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def connection_action(request,provider):
    if provider not in data.REPORT_PROVIDERS:return HttpResponseBadRequest("지원하지 않는 플랫폼입니다.")
    action=request.POST.get("action")
    if action=="disconnect":
        data.disconnect(provider,request.user)
        messages.success(request,"저장된 연동 토큰 삭제 완료. 기존 보고서는 기록으로 유지합니다.")
    elif action=="sync":
        changed=BusinessDataConnection.objects.filter(provider=provider,state__in=["authorized","connected","error"]).exclude(sealed="").update(requested=True)
        messages.info(request,"다음 워커 실행 시 조회합니다." if changed else "먼저 보고서 전용 인증이 필요합니다.")
    else:return HttpResponseBadRequest("지원하지 않는 동작입니다.")
    return redirect("business_connections")

@never_cache
@user_passes_test(owner)
@require_GET
def csv_template(request):
    r=HttpResponse("\ufeff"+",".join(data.CSV_FIELDS)+"\r\n",content_type="text/csv; charset=utf-8")
    r["Content-Disposition"]='attachment; filename="abchickend_finance_import_template.csv"'
    return r

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
@sensitive_post_parameters()
def csv_import(request):
    file=request.FILES.get("report")
    if not file or file.size>1_000_000:return error(request,data.DataError("FILE_MISSING_OR_TOO_LARGE"))
    try:
        added,skipped=data.import_csv(file.read(1_000_001),request.user)
        messages.success(request,f"장부 등록 {added}건, 동일 증빙 중복 제외 {skipped}건.")
    except Exception as exc:return error(request,exc)
    return redirect("business_connections")
