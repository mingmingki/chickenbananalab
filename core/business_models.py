"""Durable definitions and audit records for the internal operations worker."""
import uuid
from .business_company_models import ROLES

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class BusinessJob(models.Model):
    KEY_CHOICES = [("content_inventory", "콘텐츠 인벤토리"),
                   ("duplicate_quality", "중복·품질 메타데이터 점검")] + ROLES
    key = models.CharField(max_length=50, unique=True, choices=KEY_CHOICES)
    name = models.CharField(max_length=100)
    state = models.CharField(max_length=10, choices=[("paused", "일시중지"), ("active", "예약 활성")], default="paused")
    interval_minutes = models.PositiveIntegerField(default=1440, validators=[MinValueValidator(5), MaxValueValidator(10080)])
    daily_limit = models.PositiveIntegerField(default=4, validators=[MinValueValidator(1), MaxValueValidator(100)])
    max_attempts = models.PositiveSmallIntegerField(default=3, validators=[MinValueValidator(1), MaxValueValidator(3)])
    retry_attempt = models.PositiveSmallIntegerField(default=0)
    run_requested = models.BooleanField(default=False)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="business_job_requests")
    next_run_at = models.DateTimeField(null=True, blank=True, db_index=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    claim_token = models.UUIDField(null=True, blank=True, editable=False)
    claimed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]
        constraints = [
            models.CheckConstraint(condition=models.Q(interval_minutes__gte=5, interval_minutes__lte=10080), name="bc_job_interval_bounds"),
            models.CheckConstraint(condition=models.Q(daily_limit__gte=1, daily_limit__lte=100), name="bc_job_daily_bounds"),
            models.CheckConstraint(condition=models.Q(max_attempts__gte=1, max_attempts__lte=3), name="bc_job_retry_bounds"),
        ]

    def __str__(self):
        return self.name


class BusinessJobRun(models.Model):
    job = models.ForeignKey(BusinessJob, on_delete=models.PROTECT, related_name="runs")
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=12, choices=[("running", "실행 중"), ("succeeded", "완료"), ("failed", "실패")], default="running")
    trigger = models.CharField(max_length=10, choices=[("manual", "수동"), ("schedule", "예약")])
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="business_job_runs")
    attempt = models.PositiveSmallIntegerField(default=1)
    started_at = models.DateTimeField(db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    summary = models.CharField(max_length=500, blank=True)
    error_code = models.CharField(max_length=40, blank=True)
    result = models.JSONField(default=dict, blank=True)
    # Unknown until an approved integration supplies actual billed cost/currency.
    cost_amount = models.DecimalField(max_digits=12, decimal_places=6, null=True, blank=True)
    cost_currency = models.CharField(max_length=3, blank=True)

    class Meta:
        ordering = ["-started_at", "-id"]
        indexes = [models.Index(fields=["job", "started_at"], name="bc_run_job_started")]
        constraints = [models.UniqueConstraint(fields=["job"], condition=models.Q(status="running"), name="bc_one_running_per_job")]
