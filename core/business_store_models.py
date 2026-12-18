"""Owner-only DIGITAL STORE SANDBOX. These records are never real sales."""
import uuid
from django.conf import settings
from django.db import models
from .business_digital_models import BusinessDigitalProduct

class BusinessTestListing(models.Model):
    product=models.OneToOneField(BusinessDigitalProduct,on_delete=models.PROTECT,related_name="test_listing")
    title=models.CharField(max_length=160)
    price_krw=models.PositiveIntegerField()
    artifact=models.BinaryField(editable=False)
    artifact_sha256=models.CharField(max_length=64,editable=False)
    artifact_version=models.CharField(max_length=20,editable=False)
    enabled=models.BooleanField(default=False)
    created_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(price_krw__gte=100,price_krw__lte=1000000),name="bc_test_listing_price")]

class BusinessTestOrder(models.Model):
    STATES=[("created","테스트 주문"),("confirming","승인 요청 중"),("pending","확인 필요"),
            ("approved","테스트 승인"),("revoked","접근 종료")]
    listing=models.ForeignKey(BusinessTestListing,on_delete=models.PROTECT,related_name="orders")
    buyer=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="business_test_orders")
    token=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    amount_krw=models.PositiveIntegerField()
    state=models.CharField(max_length=12,choices=STATES,default="created",db_index=True)
    payment_key=models.CharField(max_length=200,null=True,blank=True,unique=True,editable=False)
    provider_state=models.CharField(max_length=40,blank=True)
    approved_at=models.DateTimeField(null=True,blank=True)
    downloads=models.PositiveIntegerField(default=0)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    @property
    def order_id(self):
        return "abc_nice_test_"+self.token.hex
    class Meta:
        ordering=["-created_at"]
        constraints=[models.CheckConstraint(condition=models.Q(amount_krw__gte=100,amount_krw__lte=1000000),name="bc_test_order_amount"),
            models.UniqueConstraint(fields=["listing","buyer"],condition=models.Q(state__in=["created","confirming","pending","approved"]),name="bc_test_order_open")]
