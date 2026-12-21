"""이미 저장된 글을 다시 조사해 고쳐 쓴다. 먼저 미리보기 파일을 만들고, 확인한 뒤 그 파일을 그대로 적용한다.

python manage.py improve_posts --ids 843,844 --out preview.json   # 글은 바뀌지 않는다
python manage.py improve_posts --apply preview.json               # 미리보기를 만든 뒤 바뀐 글은 건너뛴다
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core import post_pipeline
from core.models import Post


class Command(BaseCommand):
    help = "저장된 글을 조사·검토·고쳐 쓰기로 다듬는다(미리보기 → 적용)."

    def add_arguments(self, parser):
        parser.add_argument("--ids", default="", help="글 번호(쉼표로 구분)")
        parser.add_argument("--out", default="improve_posts.json", help="미리보기 파일")
        parser.add_argument("--apply", default="", help="적용할 미리보기 파일")

    def handle(self, *args, **options):
        if options["apply"]:
            return self.apply(Path(options["apply"]))
        ids = [int(part) for part in options["ids"].split(",") if part.strip().isdigit()]
        if not ids:
            raise CommandError("--ids 또는 --apply를 주세요.")
        self.preview(ids, Path(options["out"]))

    def preview(self, ids, out):
        rows = []
        for post in Post.objects.filter(pk__in=ids).order_by("pk"):
            self.stdout.write(f"#{post.pk} {post.title}")
            try:
                content, result, found = post_pipeline.improve_saved(post, log=self.stdout.write)
            except Exception as error:
                self.stdout.write(self.style.ERROR(f"  고치지 못함: {type(error).__name__}: {str(error)[:200]}"))
                continue
            changed = content != post.content
            rows.append({
                "id": post.pk, "title": post.title, "passed": result.passed and changed,
                "note": f"{result.note} · 조사 출처 {len(found.sources)}개", "before": post.content, "after": content,
            })
            self.stdout.write(f"  → {'적용할 수 있음' if rows[-1]['passed'] else '적용하지 않음'} · {result.note[:120]}")
            out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    def apply(self, path):
        for row in json.loads(path.read_text(encoding="utf-8")):
            post = Post.objects.filter(pk=row["id"]).first()
            if not row["passed"]:
                self.stdout.write(f"#{row['id']} 기준에 못 미쳐 건너뜀")
            elif post is None or post.content != row["before"]:
                self.stdout.write(self.style.WARNING(f"#{row['id']} 미리보기 뒤에 바뀌었거나 없는 글이라 건너뜀"))
            else:
                post.content, post.ai_review_passed, post.ai_review_note = row["after"], True, row["note"]
                post.save(update_fields=["content", "ai_review_passed", "ai_review_note", "updated_at"])
                self.stdout.write(self.style.SUCCESS(f"#{post.pk} 고침 · {post.title}"))
