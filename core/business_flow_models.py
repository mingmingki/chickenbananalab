"""앱 → 글 → 홍보 → 성과를 잇는 기록. 외부 게시·결제·스토어 제출은 하지 않는다."""
from django.db import models

STAGES = [
    ("unset", "단계 선택 전"), ("idea", "기획"), ("build", "개발"), ("qa", "점검"),
    ("store", "출시 준비"), ("released", "출시"), ("growth", "성장"),
]
KINDS = [("ios", "iPhone·iPad"), ("mac", "Mac"), ("windows", "Windows"), ("web", "웹"), ("other", "기타")]
SITES = [("main", "ABCHICKEND"), ("blog", "ABCHICKENDBLOG")]
CHANNELS = [
    ("naver", "네이버 블로그"), ("threads", "스레드·X"), ("instagram", "인스타그램"),
    ("kakao", "카카오톡"), ("shorts", "쇼츠 대본"),
]


class BusinessPolicy(models.Model):
    """한 줄만 쓴다(pk=1). 사장님이 화면에서 바꾸는 운영 원칙."""
    auto_draft = models.BooleanField("단계가 바뀌면 글 초안 자동 작성", default=True)
    # 기본은 꺼짐: 검수를 통과해도 사람이 공개를 눌러야 한다.
    auto_publish = models.BooleanField("검수 통과 글 자동 공개", default=False)
    monthly_cap_krw = models.PositiveIntegerField("월 AI 한도", default=30000)
    app_rules = models.TextField("앱 공통 규칙", blank=True, default="")
    # 11차: 전체 긴급 중지. 켜져 있으면 예약 실행·AI 예약·수동 실행을 모두 막는다.
    halted = models.BooleanField("전체 긴급 중지", default=False)
    halted_at = models.DateTimeField(null=True, blank=True)
    # 10차: 통합 손익 환산용 환율. 사장님이 적은 값만 쓰고, 없으면 환산하지 않는다.
    usd_krw_rate = models.DecimalField("USD→KRW 환산 환율", max_digits=10, decimal_places=2, null=True, blank=True)
    fx_noted_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def current(cls):
        return cls.objects.get_or_create(pk=1)[0]


class BusinessProject(models.Model):
    name = models.CharField("이름", max_length=120, unique=True)
    kind = models.CharField("종류", max_length=10, choices=KINDS, default="ios")
    stage = models.CharField("단계", max_length=10, choices=STAGES, default="unset", db_index=True)
    stage_changed_at = models.DateTimeField(null=True, blank=True)
    summary = models.CharField("한 줄 소개", max_length=200, blank=True, default="")
    audience = models.CharField("누구를 위한 앱", max_length=200, blank=True, default="")
    # 글은 여기 적힌 사실만 쓴다. 한 줄에 하나.
    facts = models.TextField("확인된 기능·특징", blank=True, default="")
    price = models.CharField("가격", max_length=80, blank=True, default="")
    store_url = models.URLField("스토어 주소", max_length=500, blank=True, default="")
    page_url = models.URLField("소개 페이지", max_length=500, blank=True, default="")
    is_active = models.BooleanField(default=True)
    # 맥의 tools/app_status_export.py가 보내는 개발 상황(버전, 빌드, 최근 커밋).
    dev = models.JSONField(default=dict, blank=True)
    dev_synced_at = models.DateTimeField(null=True, blank=True)
    # 8차: GitHub 저장소(소유자/이름). 읽기 전용 조회 결과만 저장한다.
    github_repo = models.CharField("GitHub 저장소", max_length=100, blank=True, default="")
    github_status = models.JSONField(default=dict, blank=True)
    github_synced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def fact_lines(self):
        return [line.strip(" -•·\t") for line in self.facts.splitlines() if line.strip(" -•·\t")]


class BusinessPromotion(models.Model):
    project = models.ForeignKey(BusinessProject, null=True, blank=True, on_delete=models.SET_NULL, related_name="promotions")
    site = models.CharField(max_length=8, choices=SITES)
    post_id = models.PositiveIntegerField()
    post_title = models.CharField(max_length=200)
    channel = models.CharField(max_length=12, choices=CHANNELS)
    body = models.TextField()
    code = models.CharField(max_length=12, unique=True)
    target_url = models.URLField(max_length=700)
    state = models.CharField(max_length=8, default="draft", db_index=True, choices=[
        ("draft", "올리기 전"), ("posted", "올림"), ("skipped", "안 올림")])
    posted_url = models.URLField(max_length=700, blank=True, default="")
    posted_at = models.DateTimeField(null=True, blank=True)
    clicks = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["site", "post_id", "channel"], name="bc_promo_once")]


class BusinessPromotionDay(models.Model):
    promotion = models.ForeignKey(BusinessPromotion, on_delete=models.CASCADE, related_name="days")
    day = models.DateField(db_index=True)
    clicks = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["promotion", "day"], name="bc_promo_day_once")]
