"""운영자가 글을 직접 읽고 확인했는지 기록한다.

구글 게시자 정책은 "사람의 검토나 선별 없이 자동 생성된 콘텐츠"가 있는 화면에 광고를 허용하지 않는다
(https://support.google.com/publisherpolicies/answer/11190248).
GPT 가치 검토는 사람의 검토가 아니므로, 예약된 자동 글은 운영자가 확인한 뒤에만 공개한다.
"""
import hashlib

from django.db.models import Q
from django.utils import timezone


def fingerprint(post):
    return hashlib.sha256(f"{post.title}\n{post.content}".encode("utf-8")).hexdigest()


def is_checked(post):
    """확인한 뒤 제목·본문이 그대로인지."""
    return bool(post.owner_checked_at) and post.owner_checked_print == fingerprint(post)


def mark(post, now=None):
    post.owner_checked_at = now or timezone.now()
    post.owner_checked_print = fingerprint(post)
    type(post).objects.filter(pk=post.pk).update(
        owner_checked_at=post.owner_checked_at, owner_checked_print=post.owner_checked_print)


def clear(post):
    post.owner_checked_at, post.owner_checked_print = None, ""
    type(post).objects.filter(pk=post.pk).update(owner_checked_at=None, owner_checked_print="")


def ai_posts():
    """AI로 초안을 만든 글: 검토 기록이 있거나 자동글 대기열에서 나온 글."""
    from .models import AIAutoKeywordQueue, Post

    queued = AIAutoKeywordQueue.objects.filter(generated_post__isnull=False).values("generated_post")
    return Post.objects.filter(Q(ai_review_passed__isnull=False) | Q(pk__in=queued))


def is_ai_post(post):
    return post.ai_review_passed is not None or post.ai_auto_keyword_items.exists()


def needs_check():
    """운영자가 읽어 봐야 할 AI 글: 이미 공개됐거나 GPT 검토를 통과한 초안."""
    return ai_posts().filter(owner_checked_at__isnull=True).exclude(post_type="video").filter(
        Q(is_published=True) | Q(ai_review_passed=True))
