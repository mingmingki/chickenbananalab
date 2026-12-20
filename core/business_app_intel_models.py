"""Provider-specific app metrics and controlled development handoffs."""
from django.conf import settings
from django.db import models

class BusinessAppSource(models.Model):
    provider = models.CharField(max_length=12, choices=[("apple","Apple"),("admob","AdMob")])
    external_id = models.CharField(max_length=200)
    name = models.CharField(max_length=200, blank=True)
    apple_id = models.CharField(max_length=24, blank=True)
    bundle_id = models.CharField(max_length=200, blank=True)
    versions = models.JSONField(default=list, blank=True)
    status_error = models.CharField(max_length=80, blank=True)
    catalog_at = models.DateTimeField(null=True, blank=True)
    observed_at = models.DateTimeField()
    project = models.ForeignKey("core.BusinessProject", on_delete=models.SET_NULL, null=True, blank=True, related_name="app_sources")
    class Meta:
        constraints = [models.UniqueConstraint(fields=["provider","external_id"], name="abc_app_source_unique")]
        ordering = ["provider","name","external_id"]

class BusinessAppDaily(models.Model):
    source = models.ForeignKey(BusinessAppSource, on_delete=models.CASCADE, related_name="daily")
    day = models.DateField(db_index=True)
    currency = models.CharField(max_length=3, blank=True)
    proceeds = models.DecimalField(max_digits=20, decimal_places=6)
    downloads = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    iap_units = models.DecimalField(max_digits=18, decimal_places=2, null=True)
    impressions = models.PositiveBigIntegerField(null=True)
    requests = models.PositiveBigIntegerField(null=True)
    matched = models.PositiveBigIntegerField(null=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["source","day","currency"], name="abc_app_daily_unique")]

class BusinessAppSync(models.Model):
    key = models.CharField(max_length=30, unique=True)
    state = models.CharField(max_length=16, default="pending")
    last_attempt = models.DateTimeField(null=True, blank=True)
    last_success = models.DateTimeField(null=True, blank=True)
    detail = models.CharField(max_length=160, blank=True)

class BusinessDevExecution(models.Model):
    key = models.CharField(max_length=100, unique=True)
    project = models.ForeignKey("core.BusinessProject", on_delete=models.PROTECT)
    plan = models.ForeignKey("core.BusinessProductPlan", on_delete=models.PROTECT, null=True, blank=True)
    title = models.CharField(max_length=180)
    repo = models.CharField(max_length=100)
    prompt = models.TextField()
    state = models.CharField(max_length=12, default="ready", choices=[
        ("ready","개발 전달 대기"),("handed","개발 전달 기록"),("qa","검수 대기"),
        ("blocked","보완 필요"),("accepted","검수 확인"),("cancelled","보류")])
    engine = models.CharField(max_length=8, blank=True, choices=[("codex","Codex"),("claude","Claude")])
    evidence = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
