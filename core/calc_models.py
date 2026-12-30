"""무료 건설 계산기 사용 기록과 사이트 문의(의뢰) 기록."""
from django.db import models

# 이름만 바뀐 것 때문에 마이그레이션을 만들지 않도록 여기 글자는 그대로 두고, 보이는 이름은 TOPIC_NAMES로 바꾼다.
LEAD_TOPICS = [
    ("automation", "업무 자동화 의뢰"),
    ("quantity", "자동 수량산출"),
    ("cad", "ABCHICKEND CAD"),
    ("ad", "광고·제휴"),
    ("other", "기타"),
]
TOPIC_NAMES = {**dict(LEAD_TOPICS), "cad": "ABCHICKEND BIMCAD"}
LEAD_STATES = [("new", "새 문의"), ("replied", "답장함"), ("done", "끝"), ("spam", "스팸")]


class CalcDailyStat(models.Model):
    """계산기별 하루 집계. 페이지 방문은 VisitLog에서 따로 센다."""
    tool = models.CharField(max_length=30)
    day = models.DateField(db_index=True)
    uses = models.PositiveIntegerField(default=0)
    quantity_clicks = models.PositiveIntegerField(default=0)
    contact_clicks = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tool", "day"], name="calc_daily_unique")]


class BusinessLead(models.Model):
    topic = models.CharField("문의 종류", max_length=12, choices=LEAD_TOPICS, default="automation")
    name = models.CharField("이름 또는 회사명", max_length=60)
    contact = models.CharField("연락처", max_length=120)
    message = models.TextField("문의 내용", max_length=3000)
    source = models.CharField("들어온 곳", max_length=60, blank=True, default="")
    state = models.CharField(max_length=8, choices=LEAD_STATES, default="new", db_index=True)
    ip_hash = models.CharField(max_length=64, blank=True, default="", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def get_topic_display(self):
        return TOPIC_NAMES.get(self.topic, self.topic)

    def __str__(self):
        return f"{self.get_topic_display()} · {self.name}"

    @property
    def is_email(self):
        return "@" in self.contact

    @property
    def phone_digits(self):
        digits = "".join(ch for ch in self.contact if ch.isdigit() or ch == "+")
        return digits if len(digits) >= 8 else ""


class FormDownloadStat(models.Model):
    """건설실무 양식 내려받기 하루 집계 (양식 · 파일 형식별)."""
    form = models.CharField(max_length=40)
    fmt = models.CharField(max_length=8)
    day = models.DateField(db_index=True)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["form", "fmt", "day"], name="form_download_daily_unique")]
