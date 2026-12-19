"""Price-interest experiments: no orders, checkout or personal contact details."""
import uuid
from django.conf import settings
from django.db import models
from .business_digital_models import BusinessDigitalProduct

CHOICES=[("yes","제안 가격에 구매 의향 있음"),("price","가격이 부담됨"),
         ("features","기능을 더 확인하고 싶음"),("no","현재 필요 없음")]

SOURCES=[("unknown","미확인·기존 응답"),("direct","직접 링크"),("website","자체 홈페이지"),("blog","국내 블로그"),("global","해외 커뮤니티")]
LINK_SOURCES={key for key,_ in SOURCES if key!="unknown"}

class BusinessProductPilot(models.Model):
    STATES=[("draft","공개 전 초안"),("running","조사 중"),("completed","종료·검토"),("stopped","중단")]
    product=models.ForeignKey(BusinessDigitalProduct,on_delete=models.PROTECT,related_name="pilots")
    token=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    price_krw=models.PositiveIntegerField()
    artifact_sha256=models.CharField(max_length=64,editable=False)
    state=models.CharField(max_length=12,choices=STATES,default="draft",db_index=True)
    started_at=models.DateTimeField(null=True,blank=True)
    ends_at=models.DateTimeField(null=True,blank=True)
    approved_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta:
        ordering=["-created_at","-pk"]
        constraints=[
            models.CheckConstraint(condition=models.Q(price_krw__gte=100,price_krw__lte=1000000),name="bc_pilot_price_range"),
            models.UniqueConstraint(fields=["product"],condition=models.Q(state__in=["draft","running"]),name="bc_pilot_one_open"),
        ]

class BusinessProductPilotResponse(models.Model):
    pilot=models.ForeignKey(BusinessProductPilot,on_delete=models.PROTECT,related_name="responses")
    # Random per-pilot browser nonce digest, no account identity, address, contact or fingerprint.
    nonce_digest=models.CharField(max_length=64,editable=False)
    choice=models.CharField(max_length=12,choices=CHOICES)
    source=models.CharField(max_length=12,choices=SOURCES,default="unknown")
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=["pilot","nonce_digest"],name="bc_pilot_response_once"),
                     models.CheckConstraint(condition=models.Q(choice__in=[c[0] for c in CHOICES]),name="bc_pilot_choice"),
                     models.CheckConstraint(condition=models.Q(source__in=[c[0] for c in SOURCES]),name="bc_pilot_source")]
