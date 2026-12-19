"""글 아래 도구 상자 클릭 집계 (core/post_tools.py)."""
from django.db import models


class PostToolClick(models.Model):
    """하루 · 도구 · 글마다 사람이 누른 횟수."""
    day = models.DateField(db_index=True)
    tool = models.CharField(max_length=40)
    post_id = models.PositiveIntegerField(null=True, blank=True)
    clicks = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["day", "tool", "post_id"], name="post_tool_click_unique")]
        ordering = ["-day", "-clicks"]

    def __str__(self):
        return f"{self.day} {self.tool} #{self.post_id}: {self.clicks}"
