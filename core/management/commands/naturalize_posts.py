"""이미 저장된 글의 자동화 흔적을 한 번에 정리한다(core.natural_post).

- 본문 class 이름의 ai/human 표시와 'AI 생성 … 이미지' 그림 설명
- 기계식 글 주소(날짜+16진수) → 제목 주소, 옛 주소는 301 이동으로 보존

기본은 미리보기(아무것도 바꾸지 않음). --apply 를 붙여야 저장한다.
글 내용·공개 여부·등록일·수정일은 바꾸지 않는다.
"""
import json

from django.core.management.base import BaseCommand
from django.db import transaction

from core import natural_post
from core.models import Post, PostSlugRedirect


class Command(BaseCommand):
    help = "Remove visible automation traces from saved posts (dry run unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        apply = options["apply"]
        markup, slugs = [], []
        for post in Post.objects.only("pk", "title", "slug", "content", "is_published").iterator():
            cleaned = natural_post.neutral_markup(post.content)
            if cleaned != (post.content or ""):
                markup.append(post.pk)
                if apply:
                    # save()를 거치지 않아 수정일·검색엔진 알림이 바뀌지 않는다.
                    Post.objects.filter(pk=post.pk).update(content=cleaned)
            if natural_post.looks_machine(post.slug):
                old = post.slug
                if apply:
                    with transaction.atomic():
                        new = self._title_slug(post)
                        Post.objects.filter(pk=post.pk).update(slug=new)
                        PostSlugRedirect.objects.update_or_create(old_slug=old, defaults={"post_id": post.pk})
                else:
                    new = self._title_slug(post)
                slugs.append({"id": post.pk, "published": post.is_published, "old": old, "new": new})
        self.stdout.write(json.dumps({
            "applied": apply, "markup_posts": len(markup), "markup_ids": markup[:50], "slugs": slugs,
        }, ensure_ascii=False, sort_keys=True))

    @staticmethod
    def _title_slug(post):
        from django.utils.text import slugify

        base = slugify(post.title or "", allow_unicode=True)[:180]
        if not base or natural_post.looks_machine(base):
            base = f"post-{post.pk}"
        slug, counter = base, 1
        while Post.objects.filter(slug=slug).exclude(pk=post.pk).exists() or PostSlugRedirect.objects.filter(old_slug=slug).exists():
            slug = f"{base}-{counter}"
            counter += 1
        return slug
