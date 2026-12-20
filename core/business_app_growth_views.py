from django.contrib import messages
from django.shortcuts import redirect
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST
from .business_hq_views import owner_view, _page
from .business_app_growth import overview, prepare
from .models import BusinessJob
from .business_company import halted

@owner_view(require_GET)
def board(request):
    info=overview()
    return _page(request,"business_hq_growth_intel.html","growth_intel",growth=info,
                 roles=dict(BusinessJob.objects.filter(key__startswith="agent_").values_list("key","state")))

@owner_view(require_POST)
@csrf_protect
def action(request):
    if halted():
        messages.warning(request,"전체 긴급 중지 상태입니다.")
    else:
        result=prepare()
        messages.success(request,f"검토 업무 {result['tasks']}개 · 실험 초안 {result['drafts']}개 추가. 기존 상태 유지.")
    return redirect("business_hq_growth_intel")
