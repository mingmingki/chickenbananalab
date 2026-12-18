"""Local-only CEO review, no implicit resumption or external action."""
from django.db import IntegrityError, transaction
from django.utils import timezone
from .business_growth_models import BusinessGrowthExperiment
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

def outcome(exp, latest=None):
    if latest is None:
        latest = exp.observations.first()
    if latest is None:
        return {'known':False,'value':None,'percent':None,'met':None}
    return {'known':True,'value':latest.value,'percent':min(100,round(100*latest.value/exp.target)), 'met':latest.value>=exp.target}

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
            detail=detail,status='review',priority=2,payload={'growth_id':exp.pk}))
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
    if BusinessGrowthExperiment.objects.filter(state='draft').count()>=12:
        return 0
    limit=min(max_new, 12-BusinessGrowthExperiment.objects.filter(state='draft').count())
    created=0
    for work in global_candidates()[:30]:
        created+=int(draft_candidate(work))
        if created>=limit:
            break
    return created
