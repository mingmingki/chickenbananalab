from urllib.parse import urlencode
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.shortcuts import redirect, get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from django.urls import reverse
from django.utils import timezone
from django.http import HttpResponseBadRequest
from .admin_home_views import _admin_required
from .business_company_models import BusinessFinanceRecord, BusinessWorkItem
from .business_data_views import owner
from .business_data import audit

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
@user_passes_test(owner)
@require_POST
@csrf_protect
def finance_edit(request, pk):
    """잘못 적은 장부를 고치거나 지운다. 바꾸기 전 값은 감사 기록에 남긴다."""
    record = get_object_or_404(BusinessFinanceRecord, pk=pk)
    before = f"{record.date} {record.kind} {record.amount} {record.currency} {record.reference}"[:120]
    action = request.POST.get("action")
    if action == "delete":
        audit(record.provider, "ledger_delete", before, request.user)
        record.delete()
        messages.success(request, "장부에서 지웠습니다.")
    elif action == "save":
        form = FinanceForm(request.POST, instance=record)
        if form.is_valid():
            audit(record.provider, "ledger_edit", before, request.user)
            form.save()
            messages.success(request, "장부를 고쳤습니다.")
        else:
            messages.error(request, "금액·날짜·증빙 번호를 확인하세요.")
    else:
        return HttpResponseBadRequest("지원하지 않는 동작입니다.")
    return redirect(reverse("business_center") + "#company-finance")

def back_to_tasks(request):
    """보던 목록(상태·담당·쪽)이나 앱 화면으로 돌아간다."""
    if request.POST.get("project", "").isdecimal():
        return redirect("business_project", pk=int(request.POST["project"]))
    query = {key: request.POST.get(key, "") for key in ("tasks", "role", "specialist", "tpage")}
    query = {key: value for key, value in query.items() if value and len(value) <= 30}
    return redirect(reverse("business_center") + ("?" + urlencode(query) if query else "") + "#tasks")

@never_cache
@user_passes_test(_admin_required)
@require_POST
@csrf_protect
def work_action(request, pk):
    work = get_object_or_404(BusinessWorkItem,pk=pk)
    action = request.POST.get("action")
    if action == "approve" and work.kind in {"external", "community_outreach"} and work.status == "review":
        work.status = "ready"
    elif action == "done" and work.status in {"ready","review","queued","blocked"}:
        work.status = "done"
    elif action == "reopen" and work.status == "done":
        work.status = "review"
    else:
        return HttpResponseBadRequest("허용되지 않은 상태 변경입니다.")
    work.save(update_fields=["status","updated_at"])
    messages.success(request,"업무 상태를 바꿨습니다.")
    return back_to_tasks(request)
