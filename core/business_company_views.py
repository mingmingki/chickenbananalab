from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.shortcuts import redirect, get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.http import HttpResponseBadRequest
from .admin_home_views import _admin_required
from .business_company_models import BusinessFinanceRecord, BusinessWorkItem

class FinanceForm(forms.ModelForm):
    class Meta:
        model = BusinessFinanceRecord
        fields = ["provider","kind","currency","amount","date","status","reference","description"]
    def clean_date(self):
        day = self.cleaned_data["date"]
        if day > timezone.localdate() and self.data.get("status") == "confirmed":
            raise forms.ValidationError("미래 결제를 확인 금액으로 기록할 수 없습니다.")
        return day

@never_cache
@user_passes_test(_admin_required)
@require_POST
@csrf_protect
def finance_record(request):
    form = FinanceForm(request.POST)
    if form.is_valid():
        form.save()
        messages.success(request,"정산·청구 기록을 저장했습니다.")
    else:
        messages.error(request,"금액·날짜·필수 증빙 참조·중복 여부를 확인하세요.")
    return redirect("business_center")

@never_cache
@user_passes_test(_admin_required)
@require_POST
@csrf_protect
def work_action(request, pk):
    work = get_object_or_404(BusinessWorkItem,pk=pk)
    action = request.POST.get("action")
    if action == "approve" and work.kind == "external" and work.status == "review":
        work.status = "ready"
    elif action == "done" and work.status in {"ready","review","queued","blocked"}:
        work.status = "done"
    elif action == "reopen" and work.status == "done":
        work.status = "review"
    else:
        return HttpResponseBadRequest("허용되지 않은 상태 변경입니다.")
    work.save(update_fields=["status","updated_at"])
    messages.success(request,"업무 상태를 변경했습니다. 외부 게시·결제·주문은 실행하지 않습니다.")
    return redirect("business_center")
