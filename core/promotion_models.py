"""홍보 고도화(2026-12-22): 글 공유 버튼 집계, 검색엔진 알림 기록.

외부 사이트에 글을 올리는 일은 하지 않는다. 공유는 읽은 사람이 직접 누르고, 검색엔진 알림은
IndexNow로 "이 주소가 바뀌었다"만 보낸다(글 공개 때 이미 하던 일과 같다).
"""
from django.db import models

# share: 휴대폰·PC의 공유 창(카카오톡·문자 등이 뜬다). 카카오 SDK는 쓰지 않는다(외부 스크립트·도메인 등록 없이 동작).
SHARE_CHANNELS = [("share", "카카오톡·문자 공유"), ("naver", "네이버 공유"), ("copy", "링크 복사")]


class PostShareClick(models.Model):
    """하루 · 글 · 공유 방법마다 사람이 누른 횟수."""
    day = models.DateField(db_index=True)
    post_id = models.PositiveIntegerField()
    channel = models.CharField(max_length=10, choices=SHARE_CHANNELS)
    clicks = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["day", "post_id", "channel"], name="post_share_click_unique")]
        ordering = ["-day", "-clicks"]

    def __str__(self):
        return f"{self.day} #{self.post_id} {self.channel}: {self.clicks}"


class SearchPing(models.Model):
    """글이 아닌 페이지(계산기·양식·영상 등)를 검색엔진에 알린 기록. 내용이 바뀐 페이지만 다시 보낸다."""
    url = models.CharField(max_length=500, unique=True)
    fingerprint = models.CharField(max_length=64)
    sent_at = models.DateTimeField()

    def __str__(self):
        return self.url


class GrowthDay(models.Model):
    """성장 엔진(2026-12-22 초고도화)의 하루 기록: 무엇을 재고, 무엇을 골랐고, 무엇을 했는지.

    data: trend(이번 주·지난주), rising·steady·sleeping 글, hubs(내부 링크에서 앞세울 글), channels(채널 성적),
    picks(오늘 올릴 홍보), follow_ups(후속 글감), pages(검색엔진 알림).
    """
    day = models.DateField(unique=True)
    data = models.JSONField(default=dict, blank=True)
    brief_sent_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-day"]

    def __str__(self):
        return f"성장 엔진 {self.day}"
