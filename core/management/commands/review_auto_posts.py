from django.core.management.base import BaseCommand
from django.utils import timezone

from core.auto_post_quality import COMPARE_RECENT_POSTS, review_post
from core.models import AIAutoKeywordQueue, Post


class Command(BaseCommand):
    help = (
        "이미 공개된 시간별 AI 자동글을 품질·가치 기준으로 다시 검토합니다. "
        "기본은 결과만 보여 주고, --unpublish를 주면 미달 글을 비공개로 돌리고 결과를 글에 적습니다."
    )

    def add_arguments(self, parser):
        parser.add_argument("--unpublish", action="store_true", help="미달 글을 비공개로 돌립니다.")
        parser.add_argument("--limit", type=int, default=0, help="최근 글부터 이 개수만 검토합니다(0은 전부).")

    def handle(self, *args, **options):
        auto_ids = AIAutoKeywordQueue.objects.filter(generated_post__isnull=False).values("generated_post")
        posts = Post.objects.filter(pk__in=auto_ids, is_published=True).order_by("-created_at")
        if options["limit"] > 0:
            posts = posts[:options["limit"]]
        posts = list(posts)

        total = len(posts)
        self.stdout.write(f"공개된 자동글 {total}개를 검토합니다. Gemini 가치 검토 때문에 글마다 몇 초씩 걸립니다.")
        failed = 0
        for number, post in enumerate(posts, start=1):
            # 비슷한 글끼리는 먼저 쓴 글을 남기도록, 이 글보다 앞서 만든 글과만 겹침을 본다.
            older = list(
                Post.objects.filter(created_at__lt=post.created_at)
                .exclude(pk=post.pk)
                .order_by("-created_at")
                .values_list("title", "content")[:COMPARE_RECENT_POSTS]
            )
            passed, note = review_post(post.title, post.content, keyword=post.title, existing_posts=older)
            mark = "통과" if passed else "미달"
            self.stdout.write(f"[{number}/{total}] {mark} · {post.title} · {note}")
            if not passed:
                failed += 1
            if options["unpublish"]:
                fields = {"ai_review_passed": passed, "ai_review_note": note}
                if not passed:
                    fields.update(is_published=False, updated_at=timezone.now())
                Post.objects.filter(pk=post.pk).update(**fields)

        if options["unpublish"]:
            self.stdout.write(self.style.SUCCESS(f"검토 {total}개 · 미달 {failed}개를 비공개로 돌렸습니다."))
        else:
            self.stdout.write(
                f"검토 {total}개 · 미달 {failed}개. 아무것도 바꾸지 않았습니다. "
                "미달 글을 비공개로 돌리려면 --unpublish를 붙여 다시 실행하세요."
            )
