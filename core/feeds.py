"""최근 공개 글 RSS. 네이버 서치어드바이저·구글 서치콘솔에 제출해 새 글을 빨리 알린다."""

from django.conf import settings
from django.contrib.syndication.views import Feed
from django.utils.html import strip_tags

from .models import Post


class LatestPostsFeed(Feed):
    title = f"{settings.SITE_NAME} 최신 글"
    link = "/"
    description = "건설 실무, BIM, IT 자동화, 직접 만든 프로그램과 자료"

    def items(self):
        return Post.objects.filter(is_published=True).order_by("-created_at")[:30]

    def item_title(self, item):
        return item.title

    def item_description(self, item):
        text = item.meta_description or item.summary or strip_tags(item.content or "")
        return " ".join(str(text).split())[:300]

    def item_link(self, item):
        return item.get_absolute_url()

    def item_pubdate(self, item):
        return item.created_at

    def item_updateddate(self, item):
        return item.updated_at
