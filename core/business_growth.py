"""Local-only CEO review, no implicit resumption or external action."""
from django.db import IntegrityError, transaction
from django.db.models import F, Q, Sum
from datetime import timedelta
from django.utils import timezone
from .business_growth_models import BusinessGrowthExperiment, BusinessGrowthLink, BusinessGrowthClickDay
from .business_company_models import BusinessWorkItem
from .business_flow_models import BusinessProject
from urllib.parse import urlsplit

def safe_https(value):
    try:
        url = urlsplit(value)
        return url.scheme == 'https' and bool(url.hostname) and not (url.username or url.password)
    except (ValueError, TypeError):
        return False

def eligible(project):
    # Released status alone is insufficient; require a verified product fact and a link.
    # Not-yet-released BIM and other projects are never proposed or started.
    return bool(project.is_active and project.stage in ('released','growth') and project.fact_lines
                and any(safe_https(url) for url in (project.store_url, project.page_url)))

def eligible_projects():
    return [p for p in BusinessProject.objects.filter(is_active=True,stage__in=['released','growth']) if eligible(p)]

def tracking_link(exp):
    try:
        return exp.tracking_link
    except BusinessGrowthLink.DoesNotExist:
        return None

def track_destination(link):
    """Only a canonical numeric Apple ID, never a user-controlled redirect target."""
    from .business_global_sources import app_store_id
    import re
    exp=link.experiment
    if (not exp.started_at or exp.metric!='clicks' or not eligible(exp.project)
        or not re.fullmatch(r'[0-9]{6,12}',link.store_id)
        or app_store_id(exp.project.store_url)!=link.store_id):
        return None
    return 'https://apps.apple.com/app/id'+link.store_id

def create_tracking(exp):
    from .business_global_sources import app_store_id
    if exp.metric!='clicks' or exp.state!='running' or not exp.started_at or not eligible(exp.project):
        return None
    store_id=app_store_id(exp.project.store_url)
    if not store_id:
        return None
    return BusinessGrowthLink.objects.get_or_create(experiment=exp,defaults={'store_id':store_id})[0]

def record_click(link, *, now=None):
    """Count only while the exact experiment window is open. No user/IP history."""
    now=now or timezone.now()
    # Conditional update guards closure and expiry even if the caller read stale state.
    with transaction.atomic():
        changed=BusinessGrowthLink.objects.filter(pk=link.pk,
            experiment__state='running',experiment__started_at__lte=now,
            experiment__review_at__gt=now,experiment__metric='clicks',
            experiment__project__is_active=True,experiment__project__stage__in=('released','growth')
            ).update(clicks=F('clicks')+1,last_counted_at=now)
        if not changed:
            return False
        day,_=BusinessGrowthClickDay.objects.get_or_create(link=link,day=timezone.localdate(now))
        BusinessGrowthClickDay.objects.filter(pk=day.pk).update(clicks=F('clicks')+1)
    return True

def outcome(exp, latest=None):
    link=tracking_link(exp)
    if link is not None:
        # This number means requests recorded by this dedicated link, not people or installs.
        return {'known':True,'value':link.clicks,'percent':min(100,round(100*link.clicks/exp.target)),
                'met':link.clicks>=exp.target,'source':'tracking','label':'전용 추적 링크 기록'}
    if latest is None:
        latest = exp.observations.first()
    if latest is None:
        return {'known':False,'value':None,'percent':None,'met':None,'source':'missing','label':'근거 미확인'}
    return {'known':True,'value':latest.value,'percent':min(100,round(100*latest.value/exp.target)), 'met':latest.value>=exp.target,'source':'manual','label':'운영자 증빙'}

def recommendation(exp, result=None, now=None):
    result = result if result is not None else outcome(exp)
    now=now or timezone.now()
    if exp.state=='draft':
        return '출시 정보와 채널 정책 확인 후 측정 시작'
    if exp.state=='stopped':
        return '중단됨 · 재시작은 별도 실험으로 승인'
    if not exp.review_at or now<exp.review_at:
        return '기간 종료까지 동일한 지표와 채널로 측정'
    if not result['known']:
        return '증빙 확보 우선 · 성과 미확인 상태에서 확대 금지'
    if result['met']:
        return '달성 · 다음 소규모 검증 후보. 매출 증가를 의미하지 않음'
    if result['value']==0:
        return '측정값 0 · 실제 링크 노출 및 채널 등록 여부부터 확인'
    return '목표 미달 · 가설/채널/문구 중 한 가지 조정 후 새 실험 검토'

@transaction.atomic
def review_due(now=None):
    """Existing CEO worker can flag reviews; it cannot start experiments or post externally."""
    now = now or timezone.now()
    due = list(BusinessGrowthExperiment.objects.select_related('project').filter(state='running',review_at__lte=now).order_by('review_at')[:30])
    count = 0
    for exp in due:
        if not BusinessGrowthExperiment.objects.filter(pk=exp.pk,state='running').update(state='review',updated_at=now):
            continue
        result = outcome(exp)
        if not result['known']:
            detail = '측정 근거 없음. 0으로 간주하지 않고 증빙 확보 후 검토하세요.'
        elif result['met']:
            detail = f"목표 {exp.target} / 관측 {result['value']}. 근거 확인 후 다음 실험 승인 여부를 결정하세요."
        else:
            detail = f"목표 {exp.target} / 관측 {result['value']}. 원인 검토 및 중단 또는 새 실험 설계를 추천합니다."
        BusinessWorkItem.objects.get_or_create(key=f'growth-review:{exp.pk}', defaults=dict(
            role='agent_ceo',kind='growth',title=f'수익화 실험 검토: {exp.title}'[:240],
            detail=detail+' '+recommendation(exp,result,now),status='review',priority=2,payload={'growth_id':exp.pk}))
        count += 1
    return count

CASES = [
    ('Felix Craft','AI 직원 운영과 매일 병목 개선','https://www.nateliason.com/blog/inside-felix','CEO 검토 및 예외 승인'),
    ('TypingMind','Product Hunt 출시와 기능 중심 홍보','https://news.tonydinh.com/p/making-22k-in-7-days-the-story','출시 앱의 소규모 홍보 실험'),
    ('The Rundown AI','전문 뉴스레터와 스폰서','https://tollbit.forbes.com/video/33adcf75-1621-4a7e-bdfb-f70f49ff6e44/how-this-college-dropout-is-monetizing-the-ai-wave-with-education-startup-the-rundown','전문 콘텐츠에서 문의 추적'),
    ('Photo AI','명확한 문제를 해결하는 유료 도구','https://levels.io/photoai-40870-line-index-php-105k-mo-revenue/','유료 기능의 실결제 검증'),
]

def global_candidates():
    """Only the existing verified App Store / channel policy discovery outputs."""
    return BusinessWorkItem.objects.filter(kind='global_promo',status__in=['review','ready'],
            growth_experiment__isnull=True,payload__approval_required=True,payload__paid=False).order_by('priority','pk')

def candidate_project(work):
    project_id = work.payload.get('project_id')
    if type(project_id) is not int or project_id<=0:
        return None
    project = BusinessProject.objects.filter(pk=project_id).first()
    if not project or not eligible(project) or not safe_https(work.source_url):
        return None
    from .business_global_sources import CHANNELS as VERIFIED_CHANNELS, app_store_id
    if work.source_url not in {v[1] for v in VERIFIED_CHANNELS.values()}:
        return None
    if not app_store_id(project.store_url) or app_store_id(project.store_url)!=app_store_id(work.payload.get('app_store_url','')):
        return None
    return project

def draft_candidate(work):
    """No calls: use a durable verified candidate; do not publish or approve it."""
    p = candidate_project(work)
    if not p or not global_candidates().filter(pk=work.pk).exists():
        return False
    # Directory channel has one active measurement per project; other candidates wait.
    if BusinessGrowthExperiment.objects.filter(project=p,channel='directory',metric='downloads',
                                               state__in=['draft','running','review']).exists():
        return False
    try:
        with transaction.atomic():
            _, created = BusinessGrowthExperiment.objects.get_or_create(source_work=work,defaults=dict(
                project=p,channel='directory',metric='downloads',title=work.title[:180],
                source_url=work.source_url,target=10,days=7,
                hypothesis='가설: 검증된 무료 앱 등록 채널이 신규 유입을 만든다. 운영자 승인 후 등록하고 등록 URL 및 App Store Connect 설치 지표를 대조한다. 채널별 설치 귀속이 확인되지 않으면 성과를 미확인으로 둔다. 목표 10건/7일은 검증용 가설이며 예상 매출이 아니다.'))
            return created
    except IntegrityError:
        return False

def prepare_candidates(max_new=2):
    if max_new<=0 or BusinessGrowthExperiment.objects.filter(state='draft').count()>=12:
        return 0
    limit=min(max_new, 12-BusinessGrowthExperiment.objects.filter(state='draft').count())
    created=0
    for work in global_candidates()[:30]:
        created+=int(draft_candidate(work))
        if created>=limit:
            break
    return created

def finance_signals(now=None):
    """Company/account-level confirmed ledger vs estimated provider reports.
    Direct project attribution is unavailable; do not synthesize campaign ROI.
    No cross-currency addition and no imputation of missing values.
    """
    from .business_company_models import BusinessFinanceRecord
    from .business_connection_models import BusinessRevenueDaily
    from django.db.models import Max
    today=timezone.localdate(now or timezone.now())
    month=today.replace(day=1)
    confirmed=BusinessFinanceRecord.objects.filter(status='confirmed',date__range=(month,today))
    reports=BusinessRevenueDaily.objects.filter(day__range=(month,today))
    lines=(('앱 판매·앱 광고',('apple','admob','play')),
           ('웹 광고',('adsense','adfit')),('제휴 수익',('coupang',)))
    rows=[]
    for label,providers in lines:
        for currency in ('KRW','USD'):
            ledger=confirmed.filter(provider__in=providers,currency=currency,kind='revenue').aggregate(amount=Sum('amount'),last=Max('date'))
            estimate=reports.filter(provider__in=providers,currency=currency).aggregate(amount=Sum('amount'),last=Max('day'))
            rows.append(dict(label=label,currency=currency,confirmed=ledger['amount'],confirmed_day=ledger['last'],
                             estimated=estimate['amount'],reported_day=estimate['last']))
    totals=[]
    for currency in ('KRW','USD'):
        counts=confirmed.filter(currency=currency).aggregate(revenue=Sum('amount',filter=Q(kind='revenue')),
                                                           cost=Sum('amount',filter=Q(kind='cost')))
        r,c=counts['revenue'],counts['cost']
        totals.append(dict(currency=currency,revenue=r,cost=c,net=r-c if r is not None and c is not None else None))
    return dict(rows=rows,totals=totals,month=month,through=today)

def prepare_owned_drafts(max_new=2):
    """Verified own product, own published-product page, one lifetime private web candidate."""
    if max_new<=0:
        return 0
    from .business_global_sources import app_store_id
    from .business_flow import LINK_HOSTS
    limit=min(max_new, max(0,12-BusinessGrowthExperiment.objects.filter(state='draft').count()))
    if limit<=0:
        return 0
    # Reuse the previously verified Apple ID from global discovery. No extra requests.
    sources=BusinessWorkItem.objects.filter(kind='global_promo',status__in=['review','ready','done'],
            payload__approval_required=True,payload__paid=False).order_by('priority','pk')[:60]
    created=0
    for work in sources:
        p=candidate_project(work)
        if not p or not app_store_id(p.store_url):
            continue
        try:
            page=urlsplit(p.page_url)
            if page.scheme!='https' or page.netloc not in LINK_HOSTS or not page.path or page.path=='/' or page.query or page.fragment:
                continue
        except (ValueError,TypeError):
            continue
        # Don't redo unsuccessful or completed campaigns automatically.
        if BusinessGrowthExperiment.objects.filter(project=p,channel='website',metric='clicks').exists():
            continue
        try:
            with transaction.atomic():
                BusinessGrowthExperiment.objects.create(project=p,channel='website',metric='clicks',
                    title=f'{p.name} · 자체 소개 페이지 유입 실험'[:180],source_url=p.page_url,
                    target=10,days=7,hypothesis='출시 제품의 실제 소개 페이지에서 구매/설치 안내를 개선해 스토어 이동을 검증한다. 운영자가 페이지와 채널 정책을 확인하고 측정 시작 후 발급된 전용 링크를 허용된 위치에 직접 연결한다. 7일 동안 링크 기록 10건은 소규모 검증 목표이며 예상 설치나 매출이 아니다.')
            created+=1
        except IntegrityError:
            continue
        if created>=limit:
            break
    return created

def prepare_growth_drafts(max_new=2):
    # At most two private drafts across both sources in each CEO execution.
    count=prepare_candidates(max_new)
    return count+prepare_owned_drafts(max_new-count)
