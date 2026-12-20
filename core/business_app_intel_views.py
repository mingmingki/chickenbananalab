"""Owner-only app operating board, explicit write actions."""
from django.contrib import messages
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST
from django.db.models import Count, Sum
from .business_hq_views import owner_view, _page
from .business_app_intel_models import BusinessAppSource, BusinessDevExecution
from .business_flow_models import BusinessProject, BusinessPromotion
from .business_company import halted
from . import business_app_intel as intel, business_dev_execution as dev

@owner_view(require_GET)
def board(request):
    projects=BusinessProject.objects.filter(is_active=True)
    promotions=BusinessPromotion.objects.filter(project__isnull=False).values("project__name","state").annotate(n=Count("pk"),clicks=Sum("clicks")).order_by("project__name","state")
    return _page(request,"business_hq_apps.html","apps",intel=intel.source_rows(),projects=projects,
                 tickets=BusinessDevExecution.objects.select_related("project","plan").order_by("-updated_at")[:100],promotions=promotions,marketing_drafts=intel.marketing_drafts())

@owner_view(require_POST)
@csrf_protect
def action(request):
    if halted():
        messages.warning(request,"전체 긴급 중지 상태입니다.");return redirect("business_hq_apps")
    a=request.POST.get("action")
    ok=False
    if a=="reconcile":
        messages.info(request,f"승인된 기획의 개발 티켓 {dev.reconcile()}개 준비.");return redirect("business_hq_apps")
    if a in ("link","release","improvement"):
        s=get_object_or_404(BusinessAppSource,pk=request.POST.get("source") if str(request.POST.get("source","")).isdigit() else 0)
        if a=="link":
            pid=request.POST.get("project","")
            p=get_object_or_404(BusinessProject,pk=int(pid),is_active=True) if pid.isdigit() else None
            if pid and p is None:return HttpResponseBadRequest("잘못된 프로젝트")
            intel.link_source(s,p);ok=True
        elif a=="release":ok=intel.apply_release(s)
        else:ok=dev.improvement(s.pk)
    elif a in ("handoff","record","verify","accept"):
        t=get_object_or_404(BusinessDevExecution,pk=request.POST.get("ticket") if str(request.POST.get("ticket","")).isdigit() else 0)
        if a=="handoff":ok=dev.handoff(t,request.POST.get("engine"))
        elif a=="record":
            try:ok=dev.record(t,request.POST.get("pr",""),request.POST.get("sha",""),int(request.POST.get("passed","")),int(request.POST.get("failed","")))
            except ValueError:pass
        elif a=="verify":ok=dev.verify(t)
        else:ok=dev.accept(t)
    else:return HttpResponseBadRequest("지원하지 않는 작업")
    if ok:messages.success(request,"운영 기록을 업데이트했습니다.")
    else:messages.warning(request,"작업 조건 또는 검증을 통과하지 못했습니다. 기존 상태를 확인하세요.")
    return redirect("business_hq_apps")

@owner_view(require_GET)
def export(request,pk):
    t=get_object_or_404(BusinessDevExecution,pk=pk)
    if not dev.allowed(t) or t.state not in ("handed","qa","blocked","accepted"):return HttpResponseBadRequest("승인 및 전달 기록 필요")
    response=JsonResponse(dict(ticket=t.pk,repo=t.repo,engine=t.engine,title=t.title,prompt=t.prompt),json_dumps_params={"ensure_ascii":False,"indent":2})
    response["Content-Disposition"]=f'attachment; filename="abchickend-dev-{t.pk}.json"'
    return response
