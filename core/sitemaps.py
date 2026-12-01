from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from .models import Post


class StaticViewSitemap(Sitemap):
    # 예전 카테고리(부동산·금융·일상)는 어디에서도 링크되지 않고 category.html에서
    # noindex 처리되므로 넣지 않는다. 건축(architecture)·테크(tech)는 홈에서
    # 건설 실무/테크 허브로 연결되므로 남긴다.
    priority = 0.8
    changefreq = "weekly"

    def items(self):
        return [
            "home",
            "architecture",
            "construction_work",
            "construction_tech",
            "construction_real",
            "bim",
            "dynamo_automation",
            "four_d_five_d",
            "tech",
            "program",
            "tool_recommend",
            "about",
            "contact",
            "terms",
            "privacy",
        ]

    def location(self, item):
        return reverse(item)


class PostSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.9

    def items(self):
        return Post.objects.filter(is_published=True).order_by("-updated_at", "-created_at")

    def lastmod(self, obj):
        return obj.updated_at

    def location(self, obj):
        return obj.get_absolute_url()
