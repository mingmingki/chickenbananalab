from django.conf import settings
from django.contrib.sites.models import Site
from django.core.management.base import BaseCommand
from django.db import models, transaction

from core.brand import LEGACY_DOMAINS, move_links_to_domain, rebrand_text
from core.models import Post

SKIP_FIELDS = {"slug", "category", "post_type"}


def post_text_fields():
    return [
        field.name
        for field in Post._meta.get_fields()
        if isinstance(field, (models.CharField, models.TextField))
        and not field.choices
        and field.name not in SKIP_FIELDS
    ]


def changed_preview(old, new, width=40):
    start = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
    lo = max(0, start - width)
    return old[lo:start + width].replace("\n", " "), new[lo:start + width].replace("\n", " ")


class Command(BaseCommand):
    help = (
        "저장된 글 안의 옛 사이트 이름(ChickenBanana Lab, 치킨바나나랩, AB Chicken D Lab)을 "
        "ABCHICKEND 로 바꾸고, "
        "SITE_DOMAIN 이 새 도메인이면 글 속 옛 도메인 링크도 바꿉니다. "
        "기본은 미리보기이며 --apply 를 붙여야 저장합니다."
    )

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="바꾼 내용을 실제로 저장합니다.")

    def handle(self, *args, **options):
        apply = options["apply"]
        domain = settings.SITE_DOMAIN
        move_links = domain not in LEGACY_DOMAINS
        fields = post_text_fields()

        changes = []
        field_counts = {}
        for post in Post.objects.only("pk", *fields).order_by("pk").iterator():
            updates = {}
            for name in fields:
                old = getattr(post, name) or ""
                new = rebrand_text(old)
                if move_links:
                    new = move_links_to_domain(new, domain)
                if new != old:
                    updates[name] = new
                    field_counts[name] = field_counts.get(name, 0) + 1
            if updates:
                changes.append((post, updates))

        self.stdout.write(f"사이트 주소: https://{domain}")
        if not move_links:
            self.stdout.write("SITE_DOMAIN 이 아직 옛 도메인이라 글 속 링크는 바꾸지 않습니다.")
        self.stdout.write(f"바뀔 글: {len(changes)}개")
        for name, count in sorted(field_counts.items()):
            self.stdout.write(f"  - {name}: {count}개")
        for post, updates in changes[:10]:
            name, new = next(iter(updates.items()))
            before, after = changed_preview(getattr(post, name) or "", new)
            self.stdout.write(f"  #{post.pk} {name}")
            self.stdout.write(f"    전: {before}")
            self.stdout.write(f"    후: {after}")

        site = Site.objects.filter(pk=settings.SITE_ID).first()
        site_needs_update = site is None or site.domain != domain or site.name != settings.SITE_NAME
        if site_needs_update:
            current = f"{site.domain} / {site.name}" if site else "없음"
            self.stdout.write(f"사이트 정보: {current} → {domain} / {settings.SITE_NAME}")

        if not apply:
            self.stdout.write(self.style.WARNING("미리보기입니다. 저장하려면 --apply 를 붙여 다시 실행하세요."))
            return

        with transaction.atomic():
            for post, updates in changes:
                # update() 로 저장해 수정일·검토 상태 같은 다른 값은 건드리지 않는다.
                Post.objects.filter(pk=post.pk).update(**updates)
            if site_needs_update:
                Site.objects.update_or_create(
                    pk=settings.SITE_ID,
                    defaults={"domain": domain, "name": settings.SITE_NAME},
                )
        self.stdout.write(self.style.SUCCESS(f"저장했습니다: 글 {len(changes)}개"))
