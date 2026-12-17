"""Owner-only image vault and durable reviews of real operational outcomes."""
from django.db import models

class BusinessAsset(models.Model):
    RIGHTS = [("owned","직접 제작·촬영"),("licensed","사용 허가 확인"),("ai","AI 생성 설명 이미지")]
    name = models.CharField(max_length=160)
    rights = models.CharField(max_length=12,choices=RIGHTS)
    category = models.CharField(max_length=30,default="기타")
    source = models.CharField(max_length=700,blank=True)
    sha256 = models.CharField(max_length=64,unique=True)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    size_bytes = models.PositiveIntegerField()
    data = models.BinaryField(editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-created_at","-pk"]

class BusinessLearningDay(models.Model):
    day = models.DateField(unique=True)
    observations = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ["-day"]
