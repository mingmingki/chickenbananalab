"""Financial data integrations. Secrets are encrypted using a separately held key."""
from django.db import models
import uuid

class BusinessDataConnection(models.Model):
    provider = models.CharField(max_length=24, unique=True)
    sealed = models.TextField(blank=True, default="", editable=False)
    revision = models.UUIDField(default=uuid.uuid4, editable=False)
    state = models.CharField(max_length=16, default="disconnected", choices=[
        ("disconnected","미연결"),("configured","설정 완료"),("authorized","인증 승인 · 조회 대기"),
        ("connected","보고서 수집 성공"),("error","재인증 또는 오류 확인")])
    requested = models.BooleanField(default=False)
    last_attempt = models.DateTimeField(null=True, blank=True)
    last_success = models.DateTimeField(null=True, blank=True)
    last_message = models.CharField(max_length=160, blank=True)
    account_count = models.PositiveSmallIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

class BusinessRevenueDaily(models.Model):
    """Provider reports are estimated/accrual, never confirmed settlement."""
    provider = models.CharField(max_length=24, db_index=True)
    account_digest = models.CharField(max_length=64)
    day = models.DateField(db_index=True)
    currency = models.CharField(max_length=3)
    amount = models.DecimalField(max_digits=20, decimal_places=6)
    observed_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["provider","account_digest","day","currency"],name="bc_report_daily_unique")]

class BusinessDataAudit(models.Model):
    provider = models.CharField(max_length=24, db_index=True)
    action = models.CharField(max_length=40)
    result = models.CharField(max_length=120)
    actor_id = models.PositiveIntegerField(null=True,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-created_at","-id"]
