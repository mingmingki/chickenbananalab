"""Owner-only experiment management; one bounded public App Store tracking route."""
from datetime import timedelta
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.db import DatabaseError, IntegrityError, transaction
from django.http import HttpResponseBadRequest, HttpResponseRedirect, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST, require_safe
from django.urls import reverse
from django.core.paginator import Paginator
from django.db.models import Count
from .business_data_views import owner
from .business_growth_models import BusinessGrowthExperiment as Experiment, BusinessGrowthObservation as Observation, BusinessGrowthLink, CHANNELS, METRICS
from .business_growth import eligible, eligible_projects, safe_https, outcome, CASES, global_candidates, candidate_project, draft_candidate, tracking_link, track_destination, create_tracking, record_click, recommendation, finance_signals
from .business_flow import MAIN_ORIGIN, LINK_BOTS
from .middleware import is_internal_user
from .business_company_models import BusinessWorkItem

class ExperimentForm(forms.ModelForm):
    class Meta:
        model = Experiment
        fields = ['project','channel','metric','title','hypothesis','source_url','target','days']
    def clean_project(self):
        p = self.cleaned_data['project']
        if not eligible(p):
            raise forms.ValidationError('출시 확인, 기능 근거, HTTPS 소개 링크가 필요합니다.')
        return p
    def clean_target(self):
        n = self.cleaned_data['target']
        if not 1 <= n <= 1000000: raise forms.ValidationError('목표 1~1,000,000')
        return n
    def clean_days(self):
        n = self.cleaned_data['days']
        if not 1 <= n <= 30: raise forms.ValidationError('기간 1~30일')
        return n
    def clean_source_url(self):
        url = self.cleaned_data['source_url']
        if not safe_https(url): raise forms.ValidationError('HTTPS 근거 링크가 필요합니다.')
        return url

class ObservationForm(forms.ModelForm):
    class Meta:
        model = Observation
        fields = ['value','observed_on','evidence']
    def clean_evidence(self):
        evidence = self.cleaned_data['evidence'].strip()
        if len(evidence)<8: raise forms.ValidationError('보고서/추적 데이터 및 기준을 기록하세요.')
        return evidence
    def clean_value(self):
        value = self.cleaned_data['value']
        if not 0 <= value <= 10000000: raise forms.ValidationError('측정 단위를 확인하세요.')
        return value

@never_cache
@user_passes_test(owner)
@require_GET
def board(request):
    page = Paginator(Experiment.objects.select_related('project').annotate(observation_count=Count('observations')).order_by('-created_at','-pk'),20).get_page(request.GET.get('page'))
    rows = []
    now = timezone.now()
    for exp in page:
        latest = exp.observations.first()
        link=tracking_link(exp)
        result=outcome(exp,latest)
        rows.append(dict(exp=exp, latest=latest, result=result, eligible=eligible(exp.project),
                         advice=recommendation(exp,result,now), link=link,
                         share_url=MAIN_ORIGIN+reverse('business_growth_go',args=[link.token]) if link and track_destination(link) else '',
                         click_days=list(link.days.all()[:7]) if link else [],
                         due=bool(exp.review_at and exp.review_at<=now)))
    return render(request,'core/business_growth.html',dict(tab='growth',rows=rows,page=page,projects=eligible_projects(),
        channels=CHANNELS,metrics=METRICS,cases=CASES,today=timezone.localdate(),finance=finance_signals(now),
        candidates=[w for w in global_candidates()[:30] if candidate_project(w)][:8]))

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def create(request):
    form = ExperimentForm(request.POST)
    if form.is_valid():
        try:
            with transaction.atomic(): form.save()
            messages.success(request,'비공개 실험 초안을 저장했습니다. 자동 실행이나 외부 게시를 하지 않습니다.')
        except IntegrityError:
            messages.error(request,'같은 상품·채널·지표의 열린 실험이 있습니다.')
    else:
        messages.error(request,'입력 확인: '+ ' / '.join(str(v) for values in form.errors.values() for v in values))
    return redirect('business_growth')

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
@transaction.atomic
def action(request,pk):
    exp=get_object_or_404(Experiment.objects.select_for_update(),pk=pk)
    op=request.POST.get('action')
    now=timezone.now()
    if op=='start' and exp.state=='draft' and eligible(exp.project):
        exp.state='running'; exp.started_at=now; exp.review_at=now+timedelta(days=exp.days)
        exp.save(update_fields=['state','started_at','review_at','updated_at'])
        link=create_tracking(exp)
        if link:
            messages.success(request,'측정 기간 시작. 전용 추적 링크가 발급되었습니다. 외부에 게시하지 않았습니다.')
        else:
            messages.success(request,'측정 기간 시작. 증빙 입력 방식이며, 외부 게시·비용 결제·AI 재가동은 하지 않습니다.')
    elif op=='stop' and exp.state in ('draft','running','review'):
        exp.state='stopped'; exp.save(update_fields=['state','updated_at'])
        BusinessWorkItem.objects.filter(key=f'growth-review:{exp.pk}',status='review').update(status='done',updated_at=now)
        messages.success(request,'실험 중단. 기존 관측 기록은 보존합니다.')
    elif op=='complete' and exp.state in ('running','review') and outcome(exp)['known'] and exp.review_at and now>=exp.review_at:
        exp.state='completed'; exp.save(update_fields=['state','updated_at'])
        BusinessWorkItem.objects.filter(key=f'growth-review:{exp.pk}',status='review').update(status='done',updated_at=now)
        messages.success(request,'근거가 있는 실험을 완료했습니다. 목표 달성 여부는 관측값 기준입니다.')
    elif op=='observe' and exp.state in ('running','review') and exp.started_at and tracking_link(exp) is None:
        form=ObservationForm(request.POST)
        if form.is_valid() and timezone.localdate(exp.started_at)<=form.cleaned_data['observed_on']<=min(timezone.localdate(now),timezone.localdate(exp.review_at or now)):
            try:
                with transaction.atomic():
                    obj=form.save(commit=False);obj.experiment=exp;obj.recorded_by=request.user;obj.save()
                messages.success(request,'증빙을 기록했습니다. 회계장부에는 합산하지 않습니다.')
            except IntegrityError:
                messages.error(request,'같은 날짜의 관측 기록이 이미 있습니다.')
        else:
            messages.error(request,'실험 시작 이후 과거 또는 오늘 날짜, 유효한 측정값 및 증빙이 필요합니다.')
    else:
        return HttpResponseBadRequest('현재 상태에서 허용되지 않는 명령입니다.')
    return redirect('business_growth')

@never_cache
@user_passes_test(owner)
@require_POST
@csrf_protect
def candidate(request,pk):
    work=get_object_or_404(global_candidates(),pk=pk)
    if draft_candidate(work):
        messages.success(request,'검증된 해외 무료 등록 후보를 실험 초안으로 변환했습니다.')
    else:
        messages.error(request,'출시 근거 또는 같은 채널의 열린 실험을 확인하세요.')
    return redirect('business_growth')

@never_cache
@require_safe
def go(request,token):
    """Opaque route: canonical Apple destination only, no user-supplied URLs or IP storage."""
    link=get_object_or_404(BusinessGrowthLink.objects.select_related('experiment__project'),token=token)
    target=track_destination(link)
    if not target:
        raise Http404
    ua=request.META.get('HTTP_USER_AGENT','')
    purpose=' '.join(str(request.META.get(k,'')) for k in ('HTTP_PURPOSE','HTTP_SEC_PURPOSE','HTTP_X_PURPOSE')).lower()
    if (request.method=='GET' and ua and not LINK_BOTS.search(ua) and not is_internal_user(getattr(request,'user',None))
            and not any(k in purpose for k in ('prefetch','prerender','preview'))):
        try:
            record_click(link)
        except DatabaseError:
            # A failed counter must not interrupt an actual customer. Counts are recorded redirects only.
            pass
    response=HttpResponseRedirect(target)
    response['X-Robots-Tag']='noindex, nofollow'
    response['Referrer-Policy']='no-referrer'
    return response
