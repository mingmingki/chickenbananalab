"""글 아래 공유 버튼(2026-12-22 홍보 고도화).

읽은 사람이 카카오톡·휴대폰 공유창·링크 복사로 글을 퍼뜨린다. 공유되는 주소에는 utm 꼬리표
(share_kakao 등)를 붙여서, 그 주소로 들어온 사람은 방문 출처에 "공유 버튼"으로 잡힌다.
버튼을 누른 횟수만 센다(무엇을 누가 보냈는지는 남기지 않는다).
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Sum
from django.http import Http404, HttpResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .promotion_models import SHARE_CHANNELS, PostShareClick

CHANNELS = dict(SHARE_CHANNELS)


def record(post_id, channel, now=None):
    day = timezone.localdate(now or timezone.now())
    with transaction.atomic():
        row, _ = PostShareClick.objects.get_or_create(day=day, post_id=post_id, channel=channel)
        PostShareClick.objects.filter(pk=row.pk).update(clicks=F("clicks") + 1)


# 숫자만 올리는 요청이라 CSRF 토큰을 받지 않는다(페이지가 캐시돼 있어도 센다). 공개 글·정해진 방법만 받는다.
@csrf_exempt
@never_cache
@require_POST
def share_click(request, post_id, channel):
    from .calc_views import counted
    from .models import Post

    if channel not in CHANNELS or not Post.objects.filter(pk=post_id, is_published=True).exists():
        raise Http404
    if counted(request):
        try:
            record(post_id, channel)
        except Exception:
            pass
    return HttpResponse(status=204)


def share_stats(days=30, now=None):
    """공유 방법마다 누른 횟수와, 가장 많이 공유된 글 5개."""
    from .models import Post

    since = timezone.localdate(now or timezone.now()) - timedelta(days=days - 1)
    rows = PostShareClick.objects.filter(day__gte=since)
    by_channel = {row["channel"]: row["n"] for row in rows.order_by().values("channel").annotate(n=Sum("clicks"))}
    top = list(rows.order_by().values("post_id").annotate(n=Sum("clicks")).order_by("-n", "post_id")[:5])
    titles = dict(Post.objects.filter(pk__in=[row["post_id"] for row in top]).values_list("pk", "title"))
    return dict(
        days=days,
        channels=[dict(key=key, label=label, clicks=by_channel.get(key, 0)) for key, label in SHARE_CHANNELS],
        total=sum(by_channel.values()),
        top=[dict(post_id=row["post_id"], title=titles.get(row["post_id"], f"글 {row['post_id']}"), clicks=row["n"])
             for row in top if row["post_id"] in titles],
    )
