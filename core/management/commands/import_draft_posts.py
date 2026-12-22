import json
import re
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.auto_post_quality import check_auto_post, recent_posts_for_comparison
from core.cbl_category_policy import CBL_PUBLIC_CATEGORY_CODE_SET
from core.models import Post


DEFAULT_DIR = Path(settings.BASE_DIR) / "core" / "data" / "draft_posts"
HEADER = re.compile(r"\A<!--(?P<meta>.*?)-->\s*(?P<body>.*)\Z", re.S)


def read_draft(path):
    """첫 줄의 <!--{JSON}--> 머리와 그 아래 HTML 본문을 읽는다."""
    match = HEADER.match(Path(path).read_text(encoding="utf-8"))
    if not match:
        raise CommandError(f"{path.name}: 첫 줄에 <!--{{...}}--> 머리가 없습니다.")
    meta = json.loads(match.group("meta"))
    for key in ("category", "title"):
        if not meta.get(key):
            raise CommandError(f"{path.name}: {key}가 비어 있습니다.")
    if meta["category"] not in CBL_PUBLIC_CATEGORY_CODE_SET:
        raise CommandError(f"{path.name}: 현재 카테고리가 아닙니다: {meta['category']}")
    meta["content"] = match.group("body").strip()
    return meta


class Command(BaseCommand):
    help = (
        "core/data/draft_posts의 글을 비공개 초안으로 넣습니다. "
        "같은 제목의 글이 이미 있으면 건너뛰고, 품질 기준에 못 미치면 넣지 않습니다."
    )

    def add_arguments(self, parser):
        parser.add_argument("--dir", default=str(DEFAULT_DIR), help="초안 HTML 파일이 있는 폴더")
        parser.add_argument("--dry-run", action="store_true", help="넣지 않고 결과만 보여 줍니다.")

    def handle(self, *args, **options):
        folder = Path(options["dir"])
        files = sorted(folder.glob("*.html"))
        if not files:
            raise CommandError(f"{folder}에 초안 파일(.html)이 없습니다.")

        existing = recent_posts_for_comparison()
        created = skipped = rejected = 0
        for path in files:
            draft = read_draft(path)
            title = draft["title"]
            if Post.objects.filter(title=title).exists():
                skipped += 1
                self.stdout.write(f"건너뜀(같은 제목 있음): {title}")
                continue

            problems = check_auto_post(title, draft["content"], existing_posts=existing, news_rules=False)  # 사장님이 직접 넣는 글
            if problems:
                rejected += 1
                self.stdout.write(self.style.WARNING(f"넣지 않음: {title} / " + " / ".join(problems)))
                continue

            if not options["dry_run"]:
                Post.objects.create(
                    category=draft["category"],
                    title=title,
                    content=draft["content"],
                    tags=draft.get("tags", ""),
                    meta_description=draft.get("meta_description", "")[:160],
                    is_published=False,
                    ai_review_passed=True,
                    ai_review_note="품질 검사 통과 · 가치 검토는 공개하기를 누를 때 합니다.",
                )
            existing.append((title, draft["content"]))
            created += 1
            self.stdout.write(self.style.SUCCESS(f"비공개 초안으로 넣음: {title}"))

        verb = "넣을" if options["dry_run"] else "넣은"
        self.stdout.write(f"{verb} 초안 {created}개, 건너뜀 {skipped}개, 기준 미달 {rejected}개")
