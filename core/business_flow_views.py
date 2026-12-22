"""앱·글·홍보 흐름 화면. 사장님 계정만 쓴다(추적 링크와 개발 상황 수신은 예외)."""
import json
import os

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.core.paginator import Paginator
from django.http import Http404, HttpResponseBadRequest, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST, require_safe

from . import business_flow as flow
from .business_company import current_budget
from .business_company_models import BusinessWorkItem
from .business_data_views import owner
from .business_editorial import RESERVE_KRW
from .business_flow_models import CHANNELS, KINDS, BusinessPolicy, BusinessProject, BusinessPromotion
from .middleware import is_internal_user
from .trade_revenue import signature_ok

STATUS_MAX_BODY = 65536


def owner_only(view):
    return never_cache(user_passes_test(owner)(view))


class ProjectForm(forms.ModelForm):
    class Meta:
        model = BusinessProject
        fields = ["name", "kind", "summary", "audience", "facts", "price", "store_url", "page_url"]

    def clean_name(self):
        name = flow.clean_name(self.cleaned_data["name"])
        if not name or BusinessProject.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("이름이 비었거나 이미 있습니다.")
        return name

    def clean_facts(self):
        facts = self.cleaned_data["facts"]
        if len(facts) > 4000:
            raise forms.ValidationError("기능은 4,000자까지 적을 수 있습니다.")
        return facts

    def _https(self, field):
        url = self.cleaned_data[field]
        if url and not url.startswith("https://"):
            raise forms.ValidationError("https:// 주소만 넣을 수 있습니다.")
        return url

    def clean_store_url(self):
        return self._https("store_url")

    def clean_page_url(self):
        return self._https("page_url")


class PolicyForm(forms.Form):
    auto_draft = forms.BooleanField(required=False)
    auto_publish = forms.BooleanField(required=False)
    monthly_cap_krw = forms.IntegerField(min_value=0, max_value=30000)  # 11차: 월 30,000원 강제 한도
    app_rules = forms.CharField(max_length=3000, required=False)


def form_errors(request, form):
    messages.error(request, " ".join(str(error) for errors in form.errors.values() for error in errors)[:300])


@owner_only
@require_GET
def board(request):
    unset = BusinessProject.objects.filter(is_active=True, stage="unset")
    return render(request, "core/business_flow.html", {
        "tab": "board", "summary": flow.summary(), "actions": flow.today_actions(), "board": flow.board(), "unset": unset,
        "kinds": KINDS, "stages": flow.STAGE_CHOICES, "policy": BusinessPolicy.current(), "budget": current_budget(),
        "reserve": RESERVE_KRW, "hidden": BusinessProject.objects.filter(is_active=False),
    })


@owner_only
@require_POST
def project_add(request):
    """이름을 한 줄에 하나씩 적어 한 번에 여러 개 등록한다."""
    stage, kind = request.POST.get("stage", ""), request.POST.get("kind", "")
    if stage not in dict(flow.STAGE_CHOICES) or kind not in dict(KINDS):
        return HttpResponseBadRequest("단계나 종류가 맞지 않습니다.")
    names = [name for name in dict.fromkeys(flow.clean_name(line) for line in request.POST.get("names", "").splitlines()) if name][:60]
    added = []
    for name in names:
        if not BusinessProject.objects.filter(name__iexact=name).exists():
            project = BusinessProject.objects.create(name=name, kind=kind)
            flow.set_stage(project, stage)
            added.append(project)
    if not added:
        messages.warning(request, "새로 등록한 앱이 없습니다. 이름이 비었거나 이미 있습니다.")
    elif len(added) == 1:
        messages.success(request, f"{added[0].name}을(를) 등록했습니다.")
        return redirect("business_project", pk=added[0].pk)
    else:
        messages.success(request, f"앱 {len(added)}개를 등록했습니다.")
    return redirect("business_flow")


@owner_only
@require_POST
def stage_all(request):
    stage = request.POST.get("stage", "")
    if stage not in dict(flow.STAGE_CHOICES):
        return HttpResponseBadRequest("단계가 맞지 않습니다.")
    ids = [int(value) for value in request.POST.getlist("project") if value.isdecimal()]
    projects = list(BusinessProject.objects.filter(pk__in=ids, stage="unset"))
    for project in projects:
        flow.set_stage(project, stage)
    if projects:
        messages.success(request, f"앱 {len(projects)}개를 {flow.STAGE_LABELS[stage]} 단계로 옮겼습니다.")
    else:
        messages.warning(request, "앱을 먼저 골라 주세요.")
    return redirect("business_flow")


@owner_only
@require_GET
def project_page(request, pk):
    project = get_object_or_404(BusinessProject, pk=pk)
    policy = BusinessPolicy.current()
    order = [key for key, _label in flow.STAGE_CHOICES]
    position = order.index(project.stage) if project.stage in order else -1
    promotions = BusinessPromotion.objects.filter(project=project)
    return render(request, "core/business_project.html", {
        "tab": "board", "project": project, "kinds": KINDS, "facts_ready": flow.facts_ready(project), "min_facts": flow.MIN_FACTS,
        "steps": [dict(key=key, label=label, now=index == position, past=index < position)
                  for index, (key, label) in enumerate(flow.STAGE_CHOICES)],
        "next_stage": flow.STAGE_CHOICES[position + 1] if position + 1 < len(order) else None,
        "tasks": BusinessWorkItem.objects.filter(kind="flow", payload__project_id=project.pk).order_by("status", "id"),
        "drafts": [dict(row=row, url=flow.edit_url(row) if row.result_post_id else "") for row in project.requests.all()[:20]],
        "posts": flow.published_posts(project), "channels": flow.channel_clicks(promotions),
        "has_promotions": promotions.exists(), "brief": flow.brief(project, policy),
        "draft_choices": [(f"{site}:{purpose}", f"{label} · {name}") for site, label in (("main", "ABCHICKEND"), ("blog", "블로그"))
                          for purpose, name in (("devlog", "개발 이야기"), ("intro", "소개"), ("howto", "사용법"),
                                                ("faq", "자주 묻는 질문"), ("update", "새 소식"))],
        "quiet": flow.dev_quiet_days(project, timezone.now()),
    })


@owner_only
@require_POST
def project_save(request, pk):
    project = get_object_or_404(BusinessProject, pk=pk)
    form = ProjectForm(request.POST, instance=project)
    if form.is_valid():
        flow.sync_tasks(form.save())
        messages.success(request, "저장했습니다.")
    else:
        form_errors(request, form)
    return redirect("business_project", pk=pk)


@owner_only
@require_POST
def project_action(request, pk):
    project = get_object_or_404(BusinessProject, pk=pk)
    action = request.POST.get("action")
    if action == "stage":
        if request.POST.get("stage") not in dict(flow.STAGE_CHOICES):
            return HttpResponseBadRequest("단계가 맞지 않습니다.")
        results = flow.set_stage(project, request.POST["stage"])
        messages.success(request, f"{project.get_stage_display()} 단계로 옮겼습니다.")
        if "QUEUED" in results:
            messages.success(request, f"글 초안 {results.count('QUEUED')}개를 맡겼습니다.")
        for code in dict.fromkeys(results):
            if code not in ("QUEUED", "ALREADY"):
                messages.warning(request, "글 초안은 맡기지 않았습니다. " + flow.DRAFT_TEXT[code])
    elif action == "draft":
        site, _, purpose = request.POST.get("draft", "").partition(":")
        if site not in flow.CATEGORY or purpose not in flow.TOPICS:
            return HttpResponseBadRequest("글 종류가 맞지 않습니다.")
        code = flow.queue_draft(project, site, purpose, user=request.user)
        (messages.success if code == "QUEUED" else messages.warning)(request, flow.DRAFT_TEXT[code])
    elif action in ("hide", "show"):
        project.is_active = action == "show"
        project.save(update_fields=["is_active", "updated_at"])
        messages.success(request, "보드에 다시 올렸습니다." if project.is_active else "보드에서 내렸습니다. 기록은 남아 있습니다.")
        return redirect("business_flow")
    else:
        return HttpResponseBadRequest("지원하지 않는 동작입니다.")
    return redirect("business_project", pk=pk)


@owner_only
@require_POST
def policy_save(request):
    form = PolicyForm(request.POST)
    if form.is_valid():
        flow.set_policy(**form.cleaned_data)
        messages.success(request, "운영 원칙을 저장했습니다.")
    else:
        form_errors(request, form)
    return redirect(reverse("business_flow") + "#policy")


@owner_only
@require_GET
def promotions(request):
    state = request.GET.get("state", "draft")
    if state not in ("draft", "posted", "skipped"):
        state = "draft"
    keys = list(dict.fromkeys(BusinessPromotion.objects.filter(state=state).values_list("site", "post_id")))
    page = Paginator(keys, 8).get_page(request.GET.get("page"))
    groups = []
    for site, post_id in page:
        rows = list(BusinessPromotion.objects.filter(site=site, post_id=post_id).select_related("project"))
        rows.sort(key=lambda row: [key for key, _label in CHANNELS].index(row.channel))
        groups.append(dict(site=site, post_id=post_id, first=rows[0], clicks=sum(row.clicks for row in rows),
                           rows=[dict(row=row, link=flow.short_url(row)) for row in rows]))
    from . import growth_loop, post_share, visit_sources
    for group in groups:
        for entry in group["rows"]:
            entry["opens"] = flow.open_links(entry["row"])
    return render(request, "core/business_promotions.html", {
        "tab": "promo", "state": state, "groups": groups, "page": page, "channels": flow.channel_clicks(BusinessPromotion.objects.all()),
        "states": [("draft", "올리기 전"), ("posted", "올림"), ("skipped", "안 올림")],
        # 2026-12-22 홍보 고도화
        "picks": flow.today_picks(), "sources": visit_sources.source_stats(30), "sources7": visit_sources.source_stats(7),
        "ranking": visit_sources.post_ranking(30), "shares": post_share.share_stats(30), "growth": growth_loop.status(),
    })


@owner_only
@require_POST
def promotion_action(request, pk):
    promotion = get_object_or_404(BusinessPromotion, pk=pk)
    action = request.POST.get("action")
    if action == "save":
        body = request.POST.get("body", "").strip()
        if not 1 <= len(body) <= 3000:
            return HttpResponseBadRequest("문구는 1~3,000자입니다.")
        promotion.body = body
        messages.success(request, "문구를 저장했습니다.")
    elif action == "posted":
        url = request.POST.get("posted_url", "").strip()
        if url and (not url.startswith("https://") or len(url) > 700):
            messages.error(request, "올린 글 주소는 https://로 시작해야 합니다.")
            return redirect("business_promotions")
        promotion.state, promotion.posted_at = "posted", timezone.now()
        promotion.posted_url = url or promotion.posted_url
        messages.success(request, f"{promotion.get_channel_display()}에 올린 것으로 적었습니다.")
    elif action in ("skipped", "draft"):
        promotion.state = action
        messages.success(request, "건너뛰었습니다." if action == "skipped" else "올리기 전으로 되돌렸습니다.")
    else:
        return HttpResponseBadRequest("지원하지 않는 동작입니다.")
    promotion.save()
    state = request.POST.get("state", "draft")
    return redirect(f"{reverse('business_promotions')}?state={state if state in ('draft', 'posted', 'skipped') else 'draft'}")


@never_cache
@require_safe
def go(request, code):
    """홍보 글에 붙이는 짧은 주소. 우리 사이트 글로만 보낸다."""
    promotion = BusinessPromotion.objects.filter(code=code).first()
    if promotion is None:
        raise Http404
    if request.method == "GET" and not is_internal_user(getattr(request, "user", None)):
        try:
            flow.count_click(promotion, request.META.get("HTTP_USER_AGENT", ""))
        except Exception:
            pass  # 세지 못해도 읽으러 온 사람은 글로 보낸다.
    response = HttpResponseRedirect(flow.destination(promotion))
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@owner_only
@require_POST
def status_upload(request):
    file = request.FILES.get("status")
    if not file or file.size > STATUS_MAX_BODY:
        messages.error(request, "개발 상황 파일을 골라 주세요.")
        return redirect("business_flow")
    try:
        created, updated = flow.import_status(json.loads(file.read().decode("utf-8")))
        messages.success(request, f"개발 상황을 반영했습니다. 새 앱 {created}개, 갱신 {updated}개.")
    except (ValueError, TypeError, UnicodeError):
        messages.error(request, "파일을 읽지 못했습니다. 맥에서 새로 만든 파일인지 확인해 주세요.")
    return redirect("business_flow")


@csrf_exempt  # 브라우저가 아니라 맥의 스크립트가 본문 전체를 HMAC으로 서명해 보낸다.
@never_cache
@require_POST
def status_ingress(request):
    key = os.environ.get("ABCHICKEND_APP_STATUS_KEY", "")
    if len(key) < 32:
        raise Http404
    try:
        if not 1 <= int(request.META.get("CONTENT_LENGTH") or 0) <= STATUS_MAX_BODY:
            return JsonResponse({"ok": False}, status=413)
        body = request.body
        if not signature_ok(body, key, request.headers.get("X-ABCHICKEND-App-Signature")):
            return JsonResponse({"ok": False}, status=403)
        created, updated = flow.import_status(json.loads(body.decode("utf-8")))
    except (ValueError, TypeError, UnicodeError):
        return JsonResponse({"ok": False}, status=400)
    return JsonResponse({"ok": True, "created": created, "updated": updated})
