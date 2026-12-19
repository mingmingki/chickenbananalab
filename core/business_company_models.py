"""Staff-only operations records; never a trading or payment interface."""
from django.db import models
from .business_hq_models import UNITS

ROLES = [
    ("agent_ceo", "AI 총괄 · 전략"), ("agent_finance", "AI CFO · 재무"),
    ("agent_research", "AI 리서치 · 이슈"), ("agent_content", "AI 콘텐츠 · 작성"),
    ("agent_quality", "AI 편집 · 검수"), ("agent_distribution", "AI 홍보 · 배포"),
    ("agent_app", "AI 제품 · 출시"), ("agent_affiliate", "AI 제휴 · 상품"),
    ("agent_trade", "AI 트레이드 · 손익"),
]
PROVIDERS = [
    ("admob", "Google AdMob"), ("adsense", "Google AdSense"), ("adfit", "카카오 AdFit"),
    ("coupang", "쿠팡 파트너스"), ("apple", "App Store"), ("play", "Google Play"),
    ("openai", "OpenAI API"), ("chatgpt", "ChatGPT 구독"), ("claude", "Claude 구독"),
    ("anthropic", "Anthropic API"), ("googlecloud", "Google Cloud"), ("domain", "도메인·호스팅"),
    ("other", "기타"),
]
STATES = [("queued", "업무 대기"), ("review", "검토·승인 대기"), ("ready", "승인·실행 준비"),
          ("blocked", "연결·자료 필요"), ("done", "완료")]

class BusinessWorkItem(models.Model):
    key = models.CharField(max_length=180, unique=True)
    role = models.CharField(max_length=30, choices=ROLES, db_index=True)
    kind = models.CharField(max_length=30)
    title = models.CharField(max_length=240)
    detail = models.TextField(blank=True)
    source_url = models.URLField(max_length=700, blank=True)
    status = models.CharField(max_length=12, choices=STATES, default="queued", db_index=True)
    priority = models.PositiveSmallIntegerField(default=5)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["priority", "-updated_at", "-id"]

class BusinessFinanceRecord(models.Model):
    provider = models.CharField(max_length=24, choices=PROVIDERS)
    kind = models.CharField(max_length=8, choices=[("revenue", "수익"), ("cost", "비용")])
    currency = models.CharField(max_length=3, choices=[("KRW", "KRW"), ("USD", "USD")])
    amount = models.DecimalField(max_digits=16, decimal_places=4)
    date = models.DateField(db_index=True)
    status = models.CharField(max_length=12, choices=[("confirmed", "확인"), ("estimated", "예상")])
    reference = models.CharField(max_length=140)
    description = models.CharField(max_length=240)
    # 7~11차: 사업별 손익. 비어 있으면 출처별 기본 사업으로 묶는다.
    unit = models.CharField(max_length=12, choices=UNITS, blank=True, default="")
    project = models.ForeignKey("core.BusinessProject", null=True, blank=True, on_delete=models.SET_NULL, related_name="finance_records")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "reference"], name="bc_finance_unique_ref"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="bc_finance_positive"),
        ]

class BusinessBudget(models.Model):
    month = models.DateField(unique=True)
    cap_krw = models.PositiveIntegerField(default=30000)
    reserved_krw = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(reserved_krw__lte=models.F("cap_krw")), name="bc_budget_within_cap")]

class BusinessAIReservation(models.Model):
    key = models.CharField(max_length=180, unique=True)
    budget = models.ForeignKey(BusinessBudget, on_delete=models.PROTECT)
    amount_krw = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
