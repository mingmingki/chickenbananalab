"""Private digital product pipeline. Approval is not publication or a sale."""
from django.db import models
from django.conf import settings

class BusinessDigitalProduct(models.Model):
    STATES=[('draft','상품 기획'),('review','검수 대기'),('approved','판매 준비 승인'),('rejected','보류')]
    key=models.CharField(max_length=40,unique=True)
    title=models.CharField(max_length=160)
    audience=models.CharField(max_length=240)
    hypothesis=models.TextField(max_length=1600)
    demand=models.JSONField(default=dict)
    suggested_price_krw=models.PositiveIntegerField(default=6600)
    state=models.CharField(max_length=12,choices=STATES,default='draft',db_index=True)
    artifact=models.BinaryField(default=bytes,editable=False)
    artifact_sha256=models.CharField(max_length=64,blank=True,editable=False)
    artifact_version=models.CharField(max_length=20,blank=True)
    approved_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    approved_at=models.DateTimeField(null=True,blank=True)
    review_note=models.CharField(max_length=500,blank=True)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        ordering=['-created_at','-pk']
        constraints=[models.CheckConstraint(condition=models.Q(suggested_price_krw__gte=100,suggested_price_krw__lte=1000000),name='bc_digital_price_range')]
