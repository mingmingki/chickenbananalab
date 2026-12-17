from django.db import models
from django.conf import settings
import uuid

class BusinessEditorialRequest(models.Model):
    request_id=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    target=models.CharField(max_length=8,choices=[("main","ABCHICKEND"),("blog","ABCHICKENDBLOG")])
    mode=models.CharField(max_length=8,choices=[("manual","직접 작성"),("ai","AI 작성 요청")])
    category=models.CharField(max_length=30)
    title=models.CharField(max_length=180)
    body=models.TextField()
    source_url=models.URLField(max_length=700,blank=True)
    state=models.CharField(max_length=10,db_index=True,default="queued",choices=[
        ("queued","대기"),("running","작성 중"),("saved","초안 저장 완료"),("blocked","예산·검토 필요"),("failed","실패·확인 필요")])
    result_post_id=models.PositiveIntegerField(null=True,blank=True)
    result_title=models.CharField(max_length=200,blank=True)
    result_slug=models.CharField(max_length=220,blank=True)
    note=models.CharField(max_length=240,blank=True)
    requester=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL)
    created_at=models.DateTimeField(auto_now_add=True)
    started_at=models.DateTimeField(null=True,blank=True)
    finished_at=models.DateTimeField(null=True,blank=True)
    class Meta:
        ordering=["-created_at","-id"]
