"""ABCHICKEND BIM PRO 저장 모델.

IFC 원본과 해석 결과 파일은 공개 media가 아니라 BIM_DATA_DIR(기본 BASE_DIR/var/bim) 아래에 둔다.
"""
from django.contrib.auth.models import User
from django.db import models


class BimProject(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="bim_projects")
    name = models.CharField(max_length=120)
    # 단가표: {항목키: {"name", "spec", "unit", "material", "labor", "expense", "source"}}
    unit_prices = models.JSONField(default=dict, blank=True)
    # 실행예산 설정: {"loss": {"concrete": %, "formwork": %, "rebar": %}}
    budget_settings = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.name} ({self.owner_id})"


class BimModelVersion(models.Model):
    STATUS_QUEUED = "queued"
    STATUS_PROCESSING = "processing"
    STATUS_READY = "ready"
    STATUS_ERROR = "error"
    STATUS_CHOICES = [
        (STATUS_QUEUED, "대기"),
        (STATUS_PROCESSING, "처리 중"),
        (STATUS_READY, "완료"),
        (STATUS_ERROR, "오류"),
    ]

    project = models.ForeignKey(BimProject, on_delete=models.CASCADE, related_name="versions")
    label = models.CharField(max_length=80, blank=True)
    original_name = models.CharField(max_length=255)
    file_size = models.BigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_QUEUED)
    progress = models.PositiveSmallIntegerField(default=0)
    message = models.CharField(max_length=255, blank=True)
    error = models.TextField(blank=True)
    schema = models.CharField(max_length=20, blank=True)
    engine_version = models.CharField(max_length=20, blank=True)
    element_count = models.IntegerField(default=0)
    uploaded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.project_id}:{self.label or self.original_name}"


class BimAdjustment(models.Model):
    """사람이 바꾼 값 — 지우지 않고 active=False로 남겨 이력을 보존한다."""

    FIELD_CHOICES = [
        ("include", "콘크리트 산출 포함/제외"),
        ("concrete_m3", "콘크리트(㎥)"),
        ("formwork_m2", "거푸집(㎡)"),
        ("rebar_kg", "철근(kg)"),
    ]

    version = models.ForeignKey(BimModelVersion, on_delete=models.CASCADE, related_name="adjustments")
    element_key = models.CharField(max_length=64)
    field = models.CharField(max_length=16, choices=FIELD_CHOICES)
    value = models.FloatField(null=True, blank=True)
    original_value = models.FloatField(null=True, blank=True)
    reason = models.CharField(max_length=255)
    active = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
