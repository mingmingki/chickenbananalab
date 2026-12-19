"""Evidence-backed growth experiments. No external posting, payments or AI calls."""
from django.db import models
from django.conf import settings
import uuid
from .business_flow_models import BusinessProject

CHANNELS = [('store','App Store 최적화'),('community','관련 커뮤니티'),('directory','해외 앱 디렉터리'),('website','자체 홈페이지'),('newsletter','뉴스레터'),('digital','디지털 상품')]
METRICS = [('clicks','추적 링크 클릭'),('downloads','확인된 다운로드'),('sales','확인된 결제 건수'),('leads','확인된 문의')]
STATES = [('draft','실험 초안'),('running','측정 중'),('review','검토 필요'),('completed','완료'),('stopped','중단')]

class BusinessGrowthExperiment(models.Model):
    project = models.ForeignKey(BusinessProject, on_delete=models.PROTECT, related_name='growth_experiments')
    source_work = models.OneToOneField('core.BusinessWorkItem', null=True, blank=True, on_delete=models.PROTECT, related_name='growth_experiment')
    channel = models.CharField(max_length=16, choices=CHANNELS)
    metric = models.CharField(max_length=16, choices=METRICS)
    title = models.CharField(max_length=180)
    hypothesis = models.TextField(max_length=2000)
    source_url = models.URLField(max_length=700)
    target = models.PositiveIntegerField()
    days = models.PositiveSmallIntegerField(default=7)
    state = models.CharField(max_length=12, choices=STATES, default='draft', db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    review_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [
            models.CheckConstraint(condition=models.Q(target__gte=1), name='bc_growth_positive_target'),
            models.CheckConstraint(condition=models.Q(days__gte=1, days__lte=30), name='bc_growth_days_1_30'),
            models.UniqueConstraint(fields=['project','channel','metric'], condition=models.Q(state__in=['draft','running','review']), name='bc_growth_one_open'),
        ]

class BusinessGrowthObservation(models.Model):
    experiment = models.ForeignKey(BusinessGrowthExperiment, on_delete=models.PROTECT, related_name='observations')
    value = models.PositiveIntegerField()
    observed_on = models.DateField()
    evidence = models.CharField(max_length=500)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ['-observed_on','-pk']
        constraints = [models.UniqueConstraint(fields=['experiment','observed_on'], name='bc_growth_one_observation_day')]

class BusinessGrowthLink(models.Model):
    """One immutable App Store destination per explicitly started click experiment."""
    experiment = models.OneToOneField(BusinessGrowthExperiment,on_delete=models.PROTECT,related_name='tracking_link')
    token = models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    store_id = models.CharField(max_length=12,editable=False)
    clicks = models.PositiveBigIntegerField(default=0)
    last_counted_at = models.DateTimeField(null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

class BusinessGrowthClickDay(models.Model):
    link = models.ForeignKey(BusinessGrowthLink,on_delete=models.PROTECT,related_name='days')
    day = models.DateField()
    clicks = models.PositiveBigIntegerField(default=0)
    class Meta:
        ordering = ['-day']
        constraints = [models.UniqueConstraint(fields=['link','day'],name='bc_growth_click_day_once')]
