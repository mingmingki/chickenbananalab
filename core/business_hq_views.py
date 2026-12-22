"""AI 본부 화면 (7~11차). 사장님(superuser)만. 바꾸는 요청은 POST + CSRF."""
import os
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.core.paginator import Paginator
from django.core.exceptions import ValidationError
from django.db.models import Case, Count, IntegerField, Value, When
from django.http import Http404, HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from . import business_autonomy as autonomy
from . import business_jobs
from . import business_marketing as marketing
from . import business_opportunity as opp
from . import business_planner as planner
from . import business_research as research
from . import business_revenue as revenue
from . import business_savings as savings
from . import natural_post
from . import post_rules
from .business_cases import case_rows
from .business_company_models import BusinessFinanceRecord, BusinessWorkItem
from .business_data_views import owner
from .business_flow_models import BusinessPolicy, BusinessProject
from .business_hq_models import (SAVING_CATEGORIES, UNITS, BusinessSaving, BusinessCampaign, BusinessDecision, BusinessMarketSignal, BusinessOpportunity,
                                 BusinessProductPlan, BusinessResearchRun)
from .models import BusinessJob


def owner_view(methods):
    def wrap(view):
        view = never_cache(user_passes_test(owner)(methods(view)))
        return view
    return wrap


def _page(request, template, tab, **context):
    policy = BusinessPolicy.current()
    context.update(tab=tab, halted=policy.halted, halted_at=policy.halted_at, meter=autonomy.budget_meter(),
                   now=timezone.now())
    return render(request, f"core/{template}", context)


# ---------------------------------------------------------------------------
# 한눈에

@owner_view(require_GET)
def home(request):
    opp.seed_library()
    jobs = list(BusinessJob.objects.all())
    plans = list(BusinessProductPlan.objects.exclude(state="dropped").select_related("opportunity", "project")[:6])
    for plan in plans:
        plan.release = planner.release_progress(plan)
    money = revenue.report()
    decision = BusinessDecision.objects.first()
    return _page(request, "business_hq_home.html", "home",
                 ranking=opp.ranking(6), plans=plans, money=money, staff=autonomy.employees(jobs),
                 report=autonomy.report_24h(), decision=decision, health=research.source_health(),
                 post_rules=post_rules.RULES, post_rules_blog_note=post_rules.BLOG_NOTE,
                 approvals=BusinessWorkItem.objects.filter(status="review").count(),
                 pending_campaigns=BusinessCampaign.objects.filter(state="draft").count())


# ---------------------------------------------------------------------------
# 12차 사업 프로세스
@owner_view(require_GET)
def pipeline_board(request):
    from .business_pipeline import overview
    return _page(request, "business_hq_pipeline.html", "pipeline", pipeline=overview())


@owner_view(require_POST)
@csrf_protect
def pipeline_action(request):
    if request.POST.get("action") != "draft_once":
        return HttpResponseBadRequest("지원하지 않는 작업입니다.")
    if BusinessPolicy.current().halted:
        messages.warning(request, "전체 긴급 중지 중입니다.")
    elif not BusinessJob.objects.filter(key="agent_ceo", state="active").exists():
        messages.warning(request, "CEO 직원 가동이 필요합니다.")
    else:
        from .business_pipeline import next_candidate
        if not next_candidate():
            messages.info(request, "평가된 신규 후보가 없거나 기획 승인 대기 한도에 도달했습니다.")
        else:
            # Only deterministic planning; do not invoke the existing full product handler
            # (which can also queue editorial or digital-product work).
            result = autonomy.app_duties()
            if result["plans_created"]:
                messages.success(request, "MVP 기획서 1개 생성 완료. 개발 승인 전이며 직원 예약은 그대로입니다.")
            elif result["hq_errors"]:
                messages.error(request, "기획 생성에 실패했습니다. 운영 로그를 확인하세요.")
            else:
                messages.info(request, "오늘 기획 한도에 도달했거나 후보 상태가 바뀌었습니다.")
    return redirect("business_hq_pipeline")


# ---------------------------------------------------------------------------
# 7차 글로벌 시장조사

@owner_view(require_GET)
def research_board(request):
    opp.seed_library()
    if not BusinessOpportunity.objects.filter(scored_at__isnull=False).exists():
        opp.score_all()
    rows = opp.ranking()
    for row in rows:
        row.parts = opp.breakdown(row)
    # 새로 뜨는 것 = GitHub 신규 인기 저장소 + Product Hunt 신제품. 후보별 HN 관심 글은 후보 화면에서 본다.
    signals = BusinessMarketSignal.objects.filter(kind="trend", source__in=("github", "producthunt")).order_by("-observed_at", "-pk")
    trends = Paginator(signals, 10).get_page(request.GET.get("page"))
    titles = dict(BusinessOpportunity.objects.values_list("key", "title"))
    for signal in trends:
        signal.topic_title = titles.get(signal.topic, signal.topic)
    return _page(request, "business_hq_research.html", "research", ranking=rows, criteria=opp.CRITERIA,
                 health=research.source_health(), complaints=opp.complaint_groups(),
                 trends=trends, cases=case_rows(),
                 opportunities=BusinessOpportunity.objects.exclude(status="dropped").order_by("title"),
                 runs=BusinessResearchRun.objects.all()[:12], skills=opp.SKILLS.items())


@owner_view(require_POST)
@csrf_protect
def research_scan(request):
    group = request.POST.get("group", "")
    if group not in ("complaints", "github", "producthunt", "cases") and not (
            group.startswith("opportunity:") and BusinessOpportunity.objects.filter(key=group.split(":", 1)[1]).exists()):
        return HttpResponseBadRequest("지원하지 않는 조사입니다.")
    try:
        runs = research.manual_scan(group)
    except research.ResearchError as exc:
        messages.warning(request, "오늘 수동 조사 한도(3회)에 도달했습니다." if str(exc) == "MANUAL_DAILY_LIMIT" else "조사할 수 없습니다.")
        return redirect("business_hq_research")
    ok = sum(r.status == "ok" for r in runs)
    messages.success(request, f"공개 조사 {len(runs)}건 중 {ok}건 수집 · 점수를 다시 계산했습니다. 실패는 '확인 못 함'으로 남깁니다.")
    return redirect("business_hq_research")


@owner_view(require_POST)
@csrf_protect
def opportunity_create(request):
    signal = None
    if request.POST.get("signal"):
        signal = BusinessMarketSignal.objects.filter(pk=request.POST.get("signal"), kind="complaint").first()
    try:
        o = opp.create_owner_opportunity(title=request.POST.get("title", ""), customer=request.POST.get("customer", ""),
                                         problem=request.POST.get("problem", ""), keyword=request.POST.get("keyword", ""),
                                         category=request.POST.get("category", ""), signal=signal,
                                         skills=request.POST.getlist("skills"))
    except ValueError:
        messages.error(request, "이름·고객·문제·영문 조사어(2~40자)를 확인하세요.")
        return redirect("business_hq_research")
    messages.success(request, "사업 후보를 만들고 점수를 매겼습니다. 실측 근거는 '이 후보 조사'로 채우세요.")
    return redirect("business_hq_opportunity", pk=o.pk)


@owner_view(require_GET)
def opportunity_page(request, pk):
    o = get_object_or_404(BusinessOpportunity, pk=pk)
    data = opp.inputs(o)
    from .business_cases import CASES
    return _page(request, "business_hq_opportunity.html", "research", o=o, parts=opp.breakdown(o), data=data,
                 competitors=opp.competitors(o, timezone.now()), cases=[CASES[k] for k in o.references if k in CASES],
                 complaints=BusinessMarketSignal.objects.filter(kind="complaint", topic=o.key).order_by("-published_at")[:10],
                 interest=BusinessMarketSignal.objects.filter(source="hn", kind="trend", topic=o.key).order_by("-published_at")[:8],
                 plans=o.plans.order_by("-version"))


@owner_view(require_POST)
@csrf_protect
def opportunity_action(request, pk):
    o = get_object_or_404(BusinessOpportunity, pk=pk)
    action = request.POST.get("action")
    if action == "plan":
        plan = planner.create_plan(o, created_by="owner")
        messages.success(request, f"MVP 기획서 v{plan.version}를 만들었습니다. 개발 지시문을 복사해 쓸 수 있습니다.")
        return redirect("business_hq_plan", pk=plan.pk)
    if action == "rescore":
        opp.score(o)
        messages.success(request, "저장된 실측 신호로 점수를 다시 계산했습니다.")
    elif action == "drop":
        o.status = "dropped"
        o.save(update_fields=["status", "updated_at"])
        messages.success(request, "보류했습니다. CEO 우선순위에서 빠집니다.")
    elif action == "restore":
        o.status = "candidate" if not o.plans.exists() else "planned"
        o.save(update_fields=["status", "updated_at"])
        messages.success(request, "다시 후보로 돌렸습니다.")
    else:
        return HttpResponseBadRequest("지원하지 않는 작업입니다.")
    return redirect("business_hq_opportunity", pk=o.pk)


# ---------------------------------------------------------------------------
# 8차 상품기획·개발관리

@owner_view(require_GET)
def products(request):
    plans = list(BusinessProductPlan.objects.select_related("opportunity", "project").order_by("state", "-updated_at"))
    for plan in plans:
        plan.done_pct, plan.release = planner.progress(plan), planner.release_progress(plan)
    projects = list(BusinessProject.objects.filter(is_active=True).order_by("name"))
    for project in projects:
        project.progress = planner.STAGE_PROGRESS.get(project.stage, 0)
    return _page(request, "business_hq_products.html", "products", plans=plans, projects=projects,
                 top=[o for o in opp.ranking(5) if not o.plans.exists()][:3],
                 token_ready=bool(os.environ.get(planner.GITHUB_TOKEN_ENV)))


@owner_view(require_GET)
def plan_page(request, pk):
    plan = get_object_or_404(BusinessProductPlan.objects.select_related("opportunity", "project"), pk=pk)
    return _page(request, "business_hq_plan.html", "products", plan=plan, spec=plan.spec, o=plan.opportunity,
                 done_pct=planner.progress(plan), release=planner.release_progress(plan),
                 kit=getattr(plan, "marketing_kit", None), ai_krw=planner.PLAN_AI_KRW)


@owner_view(require_POST)
@csrf_protect
def plan_action(request, pk):
    plan = get_object_or_404(BusinessProductPlan, pk=pk)
    action = request.POST.get("action")
    if action == "milestone":
        planner.toggle_milestone(plan, request.POST.get("key", ""))
    elif action == "approve":
        if planner.approve(plan, request.user):
            messages.success(request, "개발 승인: 앱 보드에 연결했습니다. 스토어 제출·결제·게시는 하지 않습니다.")
    elif action == "ai_review":
        planner.request_ai_review(plan)
        messages.success(request, f"AI 보강을 요청했습니다. 제품 직원이 실행될 때 월 한도 안에서 {planner.PLAN_AI_KRW}원을 예약하고 처리합니다.")
    elif action == "kit":
        if plan.state == "draft":
            messages.warning(request, "개발 승인 후에 마케팅 묶음을 만듭니다.")
        else:
            _, made = marketing.build_kit(plan)
            messages.success(request, f"국가별 홍보 문구 {made}건을 새로 만들었습니다." if made else
                             "승인 전 문구를 새 기획서 내용으로 고쳤습니다. 승인·올린 문구는 그대로 둡니다.")
            return redirect("business_hq_marketing")
    elif action in ("building", "released", "dropped"):
        allowed = {"building": ("approved",), "released": ("approved", "building"), "dropped": ("draft", "approved", "building")}
        if plan.state in allowed[action]:
            if action == "released":
                from .business_pipeline import release_ready
                if not release_ready(plan):
                    messages.warning(request, "출시로 표시하려면 모든 일정 체크, 앱 보드의 출시 단계, HTTPS 출시 링크를 확인하세요.")
                    return redirect("business_hq_plan", pk=plan.pk)
            plan.state = action
            plan.save(update_fields=["state", "updated_at"])
            status = {"building": "building", "released": "launched", "dropped": "dropped"}[action]
            BusinessOpportunity.objects.filter(pk=plan.opportunity_id).update(status=status, updated_at=timezone.now())
    elif action == "repo":
        if not plan.project_id:
            messages.warning(request, "개발 승인 후 저장소를 연결합니다.")
        else:
            repo = request.POST.get("repo", "").strip()
            if repo and not planner.REPO_RE.fullmatch(repo):
                messages.error(request, "저장소는 소유자/이름 형식으로 적으세요.")
            else:
                plan.project.github_repo = repo
                plan.project.save(update_fields=["github_repo", "updated_at"])
                if repo:
                    status = planner.sync_github(plan.project, force=True)
                    messages.info(request, "GitHub 현황을 읽었습니다." if status and status.get("ok") else
                                  "GitHub를 읽지 못했습니다. 비공개 저장소는 읽기 전용 토큰(환경변수)이 필요합니다.")
    else:
        return HttpResponseBadRequest("지원하지 않는 작업입니다.")
    return redirect("business_hq_plan", pk=plan.pk)


# ---------------------------------------------------------------------------
# 9차 글로벌 마케팅

@owner_view(require_GET)
def marketing_board(request):
    state = request.GET.get("state", "draft")
    state = state if state in ("draft", "approved", "posted", "skipped") else "draft"
    # 한국 → 미국 → 일본 → 영국, 나라 안에서는 채널 목록 순서.
    country_order = Case(*[When(country=c, then=Value(i)) for i, c in enumerate(marketing.COUNTRIES)],
                         default=Value(99), output_field=IntegerField())
    channel_order = Case(*[When(channel=c[0], then=Value(i)) for i, c in enumerate(marketing.CHANNELS)],
                         default=Value(99), output_field=IntegerField())
    campaigns = (BusinessCampaign.objects.filter(state=state).select_related("kit__plan__opportunity")
                 .order_by("-kit__plan_id", country_order, channel_order, "pk"))
    rows = Paginator(campaigns, 12).get_page(request.GET.get("page"))
    for campaign in rows:
        channel = marketing.CHANNEL_BY_KEY.get(campaign.channel)
        campaign.channel_name = channel[2] if channel else campaign.channel
        campaign.rule, campaign.rule_url = (channel[6], channel[7]) if channel else ("", "")
        campaign.link = marketing.short_url(campaign)
    counts = dict(BusinessCampaign.objects.values_list("state").annotate(n=Count("pk")))
    kits = BusinessProductPlan.objects.filter(marketing_kit__isnull=False).select_related("marketing_kit", "opportunity")
    by_country = {}
    for key, country, name, lang, kind, fits, rule, url in marketing.CHANNELS:
        by_country.setdefault(country, []).append(dict(key=key, name=name, lang=lang, kind=kind, rule=rule, url=url))
    from . import post_tools
    week = {r["tool"]: r["clicks"] for r in post_tools.click_summary(7, limit=50)}
    tool_clicks = [{**r, "month": r["clicks"], "clicks": week.get(r["tool"], 0)} for r in post_tools.click_summary(30)]
    from . import growth_loop, visit_sources
    return _page(request, "business_hq_marketing.html", "marketing", campaigns=rows, state=state, counts=counts, tool_clicks=tool_clicks,
                 sources=visit_sources.source_stats(30), growth=growth_loop.status(),
                 report=marketing.channel_report(), kits=kits, by_country=by_country, countries=marketing.COUNTRIES,
                 ready=BusinessProductPlan.objects.filter(state__in=("approved", "building", "released"), marketing_kit__isnull=True))


@owner_view(require_POST)
@csrf_protect
def campaign_action(request, pk):
    campaign = get_object_or_404(BusinessCampaign, pk=pk)
    action = request.POST.get("action")
    if action == "approve":
        ok = marketing.approve(campaign, request.user, request.POST.get("body"))
        messages.success(request, "승인했습니다. 문구를 복사해 직접 올린 뒤 주소를 적어 주세요.") if ok else messages.error(request, "문구 길이를 확인하세요.")
    elif action == "posted":
        if not marketing.mark_posted(campaign, request.POST.get("url", "").strip()):
            messages.error(request, "승인한 문구만, https 주소로 기록할 수 있습니다.")
    elif action == "skip":
        marketing.skip(campaign)
    elif action == "conversions":
        try:
            day = date.fromisoformat(request.POST.get("day", ""))
            count = int(request.POST.get("count", ""))
        except ValueError:
            return HttpResponseBadRequest("날짜와 숫자를 확인하세요.")
        if not marketing.record_conversions(campaign, day, count, request.POST.get("evidence", "")):
            messages.error(request, "올린 문구에만, 증빙과 함께 오늘까지의 날짜로 기록할 수 있습니다.")
        else:
            messages.success(request, "확인된 전환을 기록했습니다.")
    else:
        return HttpResponseBadRequest("지원하지 않는 작업입니다.")
    return redirect(f"{reverse('business_hq_marketing')}?state={request.POST.get('return_state', 'draft')}")


@require_GET
def campaign_go(request, code):
    campaign = BusinessCampaign.objects.select_related("kit__plan__opportunity").filter(code=code).first()
    if campaign is None or campaign.state not in ("approved", "posted"):
        raise Http404
    if not (request.user.is_authenticated and request.user.is_staff):
        marketing.count_click(campaign, request.META.get("HTTP_USER_AGENT", ""))
    response = HttpResponseRedirect(marketing.destination(campaign))
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = "noindex"
    return response


# ---------------------------------------------------------------------------
# 10차 수익 최적화

@owner_view(require_GET)
def revenue_board(request):
    return _page(request, "business_hq_revenue.html", "revenue", money=revenue.report(), units=UNITS,
                 records=revenue.unassigned_records(), projects=BusinessProject.objects.filter(is_active=True).order_by("name"),
                 policy=BusinessPolicy.current())


def _int_or_none(value, high):
    value = (value or "").strip().replace(",", "")
    if not value:
        return None
    number = int(value)
    if not 0 <= number <= high:
        raise ValueError
    return number


@owner_view(require_POST)
@csrf_protect
def revenue_action(request):
    action = request.POST.get("action")
    try:
        if action == "setting":
            fee = (request.POST.get("fee_pct") or "").strip()
            revenue.save_setting(request.POST.get("unit", ""), monthly_fixed_krw=_int_or_none(request.POST.get("fixed"), 10**9),
                                 unit_price_krw=_int_or_none(request.POST.get("price"), 10**8),
                                 fee_pct=Decimal(fee) if fee else None, note=request.POST.get("note", ""))
            messages.success(request, "손익분기 기준을 저장했습니다.")
        elif action == "rate":
            raw = (request.POST.get("rate") or "").strip().replace(",", "")
            revenue.set_rate(Decimal(raw) if raw else None)
            messages.success(request, "환산 환율을 저장했습니다. 환산 값은 '추정'으로 표시합니다." if raw else "환율을 지웠습니다. USD·USDT는 환산하지 않습니다.")
        elif action == "assign":
            record = get_object_or_404(BusinessFinanceRecord, pk=request.POST.get("record"))
            project = BusinessProject.objects.filter(pk=request.POST.get("project") or 0).first()
            revenue.assign(record, request.POST.get("unit", ""), project)
            messages.success(request, "장부 기록의 사업을 정했습니다.")
        else:
            return HttpResponseBadRequest("지원하지 않는 작업입니다.")
    except ValidationError:
        messages.error(request, "수수료는 0~90%, 금액은 0 이상이어야 합니다.")
    except (ValueError, InvalidOperation, ArithmeticError):
        messages.error(request, "숫자 범위를 확인하세요.")
    return redirect("business_hq_revenue")


# ---------------------------------------------------------------------------
# 절약: 아낀 돈도 번 돈

@owner_view(require_GET)
def savings_board(request):
    return _page(request, "business_hq_savings.html", "savings", saving=savings.summary(), fixed=savings.fixed_costs(),
                 categories=SAVING_CATEGORIES)


@owner_view(require_POST)
@csrf_protect
def savings_action(request):
    action = request.POST.get("action")
    try:
        if action == "scan":
            made = savings.scan()
            messages.success(request, f"장부를 점검했습니다. 새 절약 후보 {made}건." if made else "장부를 점검했습니다. 새 절약 후보는 없습니다.")
        elif action == "add":
            done = request.POST.get("state") == "done"
            savings.add(title=request.POST.get("title", ""), category=request.POST.get("category", "other"),
                        monthly_krw=_int_or_none(request.POST.get("monthly"), 10**8),
                        one_time_krw=_int_or_none(request.POST.get("one_time"), 10**9),
                        done=done, detail=request.POST.get("detail", ""))
            messages.success(request, "아낀 돈으로 기록했습니다." if done else "절약 후보로 기록했습니다.")
        elif action in ("done", "dismiss", "reopen", "confirm"):
            saving = get_object_or_404(BusinessSaving, pk=request.POST.get("saving") or 0)
            savings.decide(saving, action)
            messages.success(request, {"done": "절약함으로 바꿨습니다. 오늘부터 아낀 돈에 쌓입니다.", "dismiss": "안 하기로 했습니다.",
                                       "reopen": "다시 후보로 돌렸습니다.", "confirm": "청구서 확인 표시를 바꿨습니다."}[action])
        else:
            return HttpResponseBadRequest("지원하지 않는 작업입니다.")
    except (ValueError, InvalidOperation, ArithmeticError):
        messages.error(request, "내용과 금액을 확인하세요. 금액은 0 이상의 원 단위 숫자입니다.")
    return redirect("business_hq_savings")


# ---------------------------------------------------------------------------
# 11차 AI 자율 운영

@owner_view(require_GET)
def ops_board(request):
    jobs = list(BusinessJob.objects.all())
    runs, research_runs = autonomy.timeline()
    hq_work = BusinessWorkItem.objects.filter(kind="hq").exclude(status="done").order_by("priority", "-updated_at")
    return _page(request, "business_hq_ops.html", "ops", staff=autonomy.employees(jobs), report=autonomy.report_24h(),
                 decision=BusinessDecision.objects.first(), decisions=BusinessDecision.objects.all()[:7],
                 runs=runs[:60], research_runs=research_runs[:30], stuck=autonomy.stuck_runs(),
                 hq_work=hq_work[:40], priorities=autonomy.priorities(5), publish_plans=natural_post.waiting_summary(8))


@owner_view(require_POST)
@csrf_protect
def ops_action(request):
    action = request.POST.get("action")
    job = BusinessJob.objects.filter(pk=request.POST.get("job") or 0).first()
    if action == "halt":
        autonomy.set_halt(True)
        messages.warning(request, "전체 긴급 중지: 예약·수동 실행과 AI 비용 예약을 모두 막았습니다. 진행 중인 실행은 끝까지 갑니다.")
    elif action == "resume_all":
        autonomy.set_halt(False)
        messages.success(request, "긴급 중지를 풀었습니다. 직원별 예약 상태는 그대로입니다.")
    elif action == "pause_all":
        for pk in BusinessJob.objects.filter(key__startswith="agent_").values_list("pk", flat=True):
            business_jobs.set_paused(pk, True)
        messages.success(request, "AI 직원 9명의 예약을 모두 일시중지했습니다.")
    elif action == "start_all":
        if BusinessPolicy.current().halted:
            messages.warning(request, "긴급 중지 중입니다. 먼저 재개하세요.")
        else:
            for pk in BusinessJob.objects.filter(key__startswith="agent_").values_list("pk", flat=True):
                business_jobs.set_paused(pk, False)
            messages.success(request, "AI 직원 예약을 모두 켰습니다. 외부 게시·결제·매매는 여전히 하지 않습니다.")
    elif action in ("pause", "resume", "run") and job:
        code = business_jobs.request_run(job.pk, user=request.user) if action == "run" else business_jobs.set_paused(job.pk, action == "pause")
        labels = {"QUEUED": "실행을 요청했습니다.", "UPDATED": "상태를 바꿨습니다.", "HALTED": "긴급 중지 중이라 실행하지 않습니다.",
                  "RUNNING": "이미 실행 중입니다.", "ALREADY_PENDING": "이미 대기 중입니다.", "DAILY_LIMIT": "오늘 실행 한도에 도달했습니다.",
                  "BACKOFF": "재시도 대기 중입니다."}
        messages.info(request, labels.get(code, code))
    elif action == "recover":
        ok = autonomy.recover_run(int(request.POST.get("run") or 0))
        messages.success(request, "멈춘 실행을 실패로 정리하고 해당 직원을 일시중지했습니다.") if ok else messages.error(request, "1시간 넘게 멈춘 실행만 정리할 수 있습니다.")
    elif action == "decide":
        decision = autonomy.decide()
        messages.success(request, f"CEO 결정을 갱신했습니다. 새 배정 {len(decision.assignments)}건.")
    else:
        return HttpResponseBadRequest("지원하지 않는 작업입니다.")
    return redirect(request.POST.get("next") if request.POST.get("next") in ("business_hq_home", "business_hq_ops") else "business_hq_ops")

