from django.db import models


class PostSlugRedirect(models.Model):
    """바뀐 글 주소. 옛 주소로 들어오면 새 주소로 영구 이동(301)한다."""

    old_slug = models.CharField("옛 주소", max_length=255, unique=True)
    post = models.ForeignKey("core.Post", on_delete=models.CASCADE, related_name="old_slugs")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = verbose_name_plural = "글 옛 주소"

    def __str__(self):
        return self.old_slug


class PostPublishPlan(models.Model):
    """자동 글 공개 예약. 한꺼번에 몰리지 않게 사람 활동 시간에 나눠 공개한다."""

    STATES = [("waiting", "공개 대기"), ("published", "공개함"), ("cancelled", "취소")]

    post = models.OneToOneField("core.Post", on_delete=models.CASCADE, related_name="publish_plan")
    due_at = models.DateTimeField("공개 예정", db_index=True)
    source = models.CharField("만든 곳", max_length=40, blank=True)
    state = models.CharField(max_length=12, choices=STATES, default="waiting", db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["due_at", "pk"]
        verbose_name = verbose_name_plural = "자동 글 공개 예약"

    def __str__(self):
        return f"{self.post_id} {self.state} {self.due_at:%m-%d %H:%M}"
