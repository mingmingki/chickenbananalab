"""대기 중인 쇼츠를 차례로 만든다(core/shorts_runs.py 참고).

    python manage.py make_shorts            # 대기열이 빌 때까지 만든다
    python manage.py make_shorts --post 12  # 한 편만 바로 만든다(대기열과 상관없이)
"""

import fcntl
import logging
import time

from django.conf import settings
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.utils import timezone

from core import shorts_edit, shorts_maker, shorts_runs
from core.models import Post

logger = logging.getLogger(__name__)


def _old_files(post):
    names = []
    if post.shorts_video:
        names.append(post.shorts_video.name)
        names += shorts_maker.side_files(post.shorts_video.name)
    if getattr(post, "shorts_cover", None):
        names.append(post.shorts_cover.name)
    return [name for name in names if name]


def make_one(post):
    old_files = _old_files(post)
    Post.objects.filter(pk=post.pk).update(shorts_status="processing", shorts_error="")
    started = time.monotonic()
    # 편집기에서 '영상 다시 만들기'를 눌렀으면 그 대본으로 만든다(GPT 대본을 새로 쓰지 않는다).
    draft = shorts_edit.queued_draft(settings.BASE_DIR, post.pk)
    begun = shorts_edit.now_stamp()
    try:
        result = shorts_maker.make_for_post(post, draft=draft) if draft else shorts_maker.make_for_post(post)
    except Exception as error:
        message = str(error) or type(error).__name__
        Post.objects.filter(pk=post.pk).update(shorts_status="failed", shorts_error=message[:2000])
        if draft is not None:  # 고친 대본은 남겨 두되, 나중에 'AI로 새로 만들기'가 이걸 집어 가지 않게
            shorts_edit.save_draft(settings.BASE_DIR, post.pk, draft, queued=False)
        logger.warning("쇼츠 실패 post=%s: %s", post.pk, message[:300])
        return False
    shorts_edit.clear_draft(settings.BASE_DIR, post.pk, before=begun)  # 만드는 동안 새로 저장한 초안은 남긴다
    video, cover = result["video"], result.get("cover") or ""
    keep = {video, cover, *shorts_maker.side_files(video)}
    fields = dict(shorts_video=video, shorts_cover=cover, shorts_status="done", shorts_error="")
    if draft is None or not post.shorts_created_at:  # 편집해서 다시 만든 것은 처음 만든 날을 그대로 둔다
        fields["shorts_created_at"] = timezone.now()
    Post.objects.filter(pk=post.pk).update(**fields)
    for name in old_files:
        if name not in keep:
            try:
                default_storage.delete(name)
            except OSError:
                pass
    logger.info("쇼츠 완료 post=%s (%.0f초)", post.pk, time.monotonic() - started)
    return True


class Command(BaseCommand):
    help = "대기 중인 쇼츠를 만든다."

    def add_arguments(self, parser):
        parser.add_argument("--post", type=int, help="이 글 하나만 바로 만든다")

    def handle(self, *args, **options):
        if options.get("post"):
            post = Post.objects.get(pk=options["post"])
            ok = make_one(post)
            self.stdout.write(("완료: " if ok else "실패: ") + post.title)
            return

        path = shorts_runs.lock_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return  # 다른 make_shorts가 돌고 있다. 그쪽이 대기열을 마저 처리한다.
            # 잠금을 잡았으니 "만드는 중"으로 남은 글은 멈춘 작업이다. 다시 대기열로 돌린다.
            Post.objects.filter(shorts_status="processing").update(shorts_status="queued")
            done = 0
            while True:
                post = Post.objects.filter(shorts_status="queued").order_by("id").first()
                if post is None:
                    break
                make_one(post)
                done += 1
        if done:
            self.stdout.write(f"{timezone.localtime():%Y-%m-%d %H:%M} 쇼츠 {done}편 처리")
