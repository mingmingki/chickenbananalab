"""AI 본부(7~11차) 기록: 공개 시장 신호, 사업 후보와 100점 평가, MVP 기획,
글로벌 마케팅 승인 흐름, 사업별 손익 설정, CEO 결정 기록.

외부 게시·결제·광고 집행·매매는 여기서 하지 않는다. 사람이 승인한 상태만 저장한다.
"""
import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

SIGNAL_SOURCES = [
    ("hn", "Hacker News"), ("github", "GitHub"), ("producthunt", "Product Hunt"),
    ("appstore", "App Store 검색"), ("lookup", "App Store 앱 정보"),
]
SIGNAL_KINDS = [("trend", "트렌드"), ("complaint", "불만·미충족 수요"), ("competitor", "경쟁 앱")]


class BusinessMarketSignal(models.Model):
    """공개 API에서 실제로 받은 한 건. 점수나 추정치는 넣지 않는다."""
    source = models.CharField(max_length=16, choices=SIGNAL_SOURCES)
    kind = models.CharField(max_length=12, choices=SIGNAL_KINDS)
    external_id = models.CharField(max_length=80)
    topic = models.CharField(max_length=60, blank=True, default="", db_index=True)
    title = models.CharField(max_length=300)
    url = models.URLField(max_length=700)
    metrics = models.JSONField(default=dict, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    observed_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ["-observed_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["source", "external_id", "topic"], name="bc_signal_once")]


class BusinessResearchRun(models.Model):
    """출처·조사어별 시도 기록. 실패는 0건이 아니라 '확인 못 함'으로 남긴다."""
    source = models.CharField(max_length=16, choices=SIGNAL_SOURCES + [("charts", "App Store 차트")])
    query = models.CharField(max_length=80)
    day = models.DateField(db_index=True)
    trigger = models.CharField(max_length=10, choices=[("schedule", "예약"), ("manual", "수동")])
    status = models.CharField(max_length=12, default="running", choices=[
        ("running", "조사 중"), ("ok", "수집"), ("unavailable", "확인 못 함")])
    items = models.PositiveIntegerField(default=0)
    total_hits = models.PositiveIntegerField(null=True, blank=True)
    error_code = models.CharField(max_length=40, blank=True)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at", "-pk"]


OPPORTUNITY_STATES = [
    ("candidate", "후보"), ("planned", "기획 중"), ("building", "개발 중"),
    ("launched", "출시"), ("dropped", "보류"),
]


class BusinessOpportunity(models.Model):
    key = models.SlugField(max_length=60, unique=True)
    title = models.CharField(max_length=120)
    title_en = models.CharField(max_length=120, blank=True, default="")
    category = models.CharField(max_length=40)
    customer = models.CharField(max_length=200)
    problem = models.TextField(max_length=1200)
    origin = models.CharField(max_length=10, default="library", choices=[
        ("library", "기본 후보"), ("signal", "공개 신호"), ("owner", "사장님 입력")])
    keywords = models.JSONField(default=list, blank=True)
    references = models.JSONField(default=list, blank=True)
    skills = models.JSONField(default=list, blank=True)
    scores = models.JSONField(default=dict, blank=True)
    total = models.PositiveSmallIntegerField(default=0, db_index=True, validators=[MaxValueValidator(100)])
    scored_at = models.DateTimeField(null=True, blank=True)
    overlap = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=OPPORTUNITY_STATES, default="candidate", db_index=True)
    project = models.ForeignKey("core.BusinessProject", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="opportunities")
    source_signal = models.ForeignKey(BusinessMarketSignal, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="opportunities")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-total", "key"]
        constraints = [models.CheckConstraint(condition=models.Q(total__lte=100), name="bc_opportunity_total_100")]

    def __str__(self):
        return self.title


PLAN_STATES = [
    ("draft", "기획 초안"), ("approved", "개발 승인"), ("building", "개발 중"),
    ("released", "출시"), ("dropped", "보류"),
]
AI_STATES = [("none", "요청 없음"), ("queued", "AI 보강 대기"), ("done", "AI 보강 완료"),
             ("budget", "예산 한도로 보류"), ("failed", "AI 보강 실패")]


class BusinessProductPlan(models.Model):
    opportunity = models.ForeignKey(BusinessOpportunity, on_delete=models.PROTECT, related_name="plans")
    version = models.PositiveSmallIntegerField(default=1)
    title = models.CharField(max_length=160)
    spec = models.JSONField(default=dict)
    prompt_claude = models.TextField(blank=True, default="")
    prompt_codex = models.TextField(blank=True, default="")
    state = models.CharField(max_length=10, choices=PLAN_STATES, default="draft", db_index=True)
    ai_state = models.CharField(max_length=8, choices=AI_STATES, default="none")
    ai_review = models.JSONField(default=dict, blank=True)
    project = models.ForeignKey("core.BusinessProject", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="product_plans")
    created_by = models.CharField(max_length=20, default="agent_app")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["opportunity", "version"], name="bc_plan_version_once")]


CAMPAIGN_STATES = [("draft", "승인 전"), ("approved", "승인 · 직접 올리기"), ("posted", "올림"), ("skipped", "안 올림")]


class BusinessMarketingKit(models.Model):
    plan = models.OneToOneField(BusinessProductPlan, on_delete=models.CASCADE, related_name="marketing_kit")
    seo = models.JSONField(default=dict)
    blog = models.JSONField(default=list)
    shorts = models.JSONField(default=list)
    countries = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class BusinessCampaign(models.Model):
    """채널 하나에 올릴 문구. 승인 전에는 추적 링크가 동작하지 않는다."""
    kit = models.ForeignKey(BusinessMarketingKit, on_delete=models.CASCADE, related_name="campaigns")
    channel = models.CharField(max_length=30)
    country = models.CharField(max_length=4)
    lang = models.CharField(max_length=2, choices=[("ko", "한국어"), ("en", "English"), ("ja", "日本語")])
    body = models.TextField(max_length=3000)
    code = models.CharField(max_length=12, unique=True)
    target_url = models.URLField(max_length=700)
    state = models.CharField(max_length=10, choices=CAMPAIGN_STATES, default="draft", db_index=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    approved_at = models.DateTimeField(null=True, blank=True)
    posted_url = models.URLField(max_length=700, blank=True, default="")
    posted_at = models.DateTimeField(null=True, blank=True)
    clicks = models.PositiveIntegerField(default=0)
    conversions = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["country", "channel", "lang"]
        constraints = [models.UniqueConstraint(fields=["kit", "channel", "country", "lang"], name="bc_campaign_once")]


class BusinessCampaignDay(models.Model):
    campaign = models.ForeignKey(BusinessCampaign, on_delete=models.CASCADE, related_name="days")
    day = models.DateField(db_index=True)
    clicks = models.PositiveIntegerField(default=0)
    conversions = models.PositiveIntegerField(default=0)
    evidence = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["campaign", "day"], name="bc_campaign_day_once")]


UNITS = [
    ("web_ads", "웹 광고 (AdSense·AdFit)"), ("affiliate", "제휴 (쿠팡 파트너스)"),
    ("apps", "앱 (AdMob·앱 판매)"), ("digital", "디지털 상품"),
    ("trade", "치킨바나나트레이드"), ("common", "공통 비용"),
]


class BusinessUnitSetting(models.Model):
    """손익분기점 계산에 쓰는 사장님 입력값. 비어 있으면 '미확인'."""
    unit = models.CharField(max_length=12, choices=UNITS, unique=True)
    monthly_fixed_krw = models.PositiveIntegerField(null=True, blank=True)
    unit_price_krw = models.PositiveIntegerField(null=True, blank=True)
    fee_pct = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True,
                                  validators=[MinValueValidator(0), MaxValueValidator(90)])
    note = models.CharField(max_length=200, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)


class BusinessDecision(models.Model):
    """CEO의 하루 결정: 우선순위, 직원 배정, 24시간 보고."""
    day = models.DateField(unique=True)
    priorities = models.JSONField(default=list)
    assignments = models.JSONField(default=list)
    report = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-day"]


SAVING_CATEGORIES = [("cloud", "서버·클라우드"), ("subscription", "구독"), ("ai", "AI 사용료"), ("domain", "도메인"), ("other", "기타")]
SAVING_STATES = [("candidate", "절약 후보"), ("done", "절약함"), ("dismissed", "안 함")]
SAVING_SOURCES = [("ai", "AI 점검"), ("owner", "사장님 입력")]


class BusinessSaving(models.Model):
    """아낀 돈. 장부의 청구액은 이미 줄어든 값이라, 아낀 돈은 '안 했으면 냈을 돈'으로 따로 본다."""
    key = models.CharField(max_length=120, unique=True)
    title = models.CharField("내용", max_length=140)
    category = models.CharField(max_length=14, choices=SAVING_CATEGORIES, default="other")
    monthly_krw = models.PositiveIntegerField("매달 줄어드는 돈", null=True, blank=True)
    one_time_krw = models.PositiveIntegerField("한 번 아낀 돈", null=True, blank=True)
    confirmed = models.BooleanField("청구서로 확인", default=False)
    state = models.CharField(max_length=10, choices=SAVING_STATES, default="candidate", db_index=True)
    source = models.CharField(max_length=6, choices=SAVING_SOURCES, default="owner")
    detail = models.CharField(max_length=300, blank=True, default="")
    started_on = models.DateField("절약 시작일", null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["state", "-monthly_krw", "-created_at"]

def new_code():
    return uuid.uuid4().hex[:10]
