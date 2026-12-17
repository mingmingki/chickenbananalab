"""Only sanitized financial aggregates. No orders, credentials, positions or raw journal."""
from django.db import models


class TradeRevenueSnapshot(models.Model):
    observed_at = models.DateTimeField(unique=True)
    received_at = models.DateTimeField(auto_now_add=True)
    payload = models.JSONField()
    digest = models.CharField(max_length=64)

    class Meta:
        ordering = ["-observed_at"]
