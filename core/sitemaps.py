from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from .models import Post, Video
from .views import LIST_ONLY_CATEGORY_SLUGS, tech_hub_has_posts


# Sites 프레임워크의 도메인은 DB 값(기본 example.com)이고 프록시 뒤에서는 요청이
# http로 보이므로, 사이트맵 주소는 설정의 실제 서비스 주소(SITE_DOMAIN)로 고정한다.
class SiteSitemap(Sitemap):
    protocol = "https"

    def get_domain(self, site=None):
        return settings.SITE_DOMAIN


class StaticViewSitemap(SiteSitemap):
    priority = 0.8
    changefreq = "weekly"

    # 예전 카테고리(부동산·금융·일상)는 어디에서도 링크되지 않고 noindex라 넣지 않는다.
    # Dynamo·4D/5D·툴추천은 허브(bim·program) 안의 구역이라 따로 넣지 않는다.
    # 건축(architecture)은 홈의 "건설 실무 보기"가 여는 건설 허브다.
    PAGES = [
        "home",
        "architecture",
        "construction_work",
        "construction_tech",
        "construction_real",
        "bim",
        "tech",
        "program",
        "program_download_page",
        "calc_hub",
        "worksite_tools",
        "about",
        "contact",
        "terms",
        "privacy",
    ]

    def items(self):
        # 글 목록만 있는 카테고리는 글이 있을 때만 넣는다(없으면 noindex인 빈 페이지).
        filled = set(
            Post.objects.filter(
                is_published=True, category__in=LIST_ONLY_CATEGORY_SLUGS
            ).values_list("category", flat=True)
        )
        # 테크 허브도 테크 글이 하나도 없으면 빈 페이지(noindex)라 넣지 않는다.
        tech_filled = tech_hub_has_posts()
        return [
            name for name in self.PAGES
            if (name not in LIST_ONLY_CATEGORY_SLUGS or name in filled)
            and (name != "tech" or tech_filled)
        ]

    def location(self, item):
        return reverse(item)


class GlobalAppsSitemap(SiteSitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        from .global_catalog_data import LANGUAGES
        return list(LANGUAGES)

    def location(self, item):
        return reverse("global_catalog", args=[item])


class PostSitemap(SiteSitemap):
    changefreq = "daily"
    priority = 0.9

    def items(self):
        return Post.objects.filter(is_published=True).order_by("-updated_at", "-created_at")

    def lastmod(self, obj):
        return obj.updated_at

    def location(self, obj):
        return obj.get_absolute_url()


class CalcSitemap(SiteSitemap):
    """무료 건설 계산기 페이지(/calc/<slug>/)."""
    changefreq = "monthly"
    priority = 0.8

    def items(self):
        from .calculators import SLUGS
        return list(SLUGS)

    def location(self, item):
        return reverse("calc_tool", args=[item])


class WorksiteFormSitemap(SiteSitemap):
    """건설양식 페이지(/tools/forms/<slug>/)."""
    changefreq = "monthly"
    priority = 0.7

    def items(self):
        from .worksite_forms import FORMS
        return [form["slug"] for form in FORMS]

    def location(self, item):
        return reverse("worksite_form", args=[item])


class VideoSitemap(SiteSitemap):
    """공개 가로 영상(/videos/<번호>/). 쇼츠는 글이 거의 없는 화면이라 noindex이고 사이트맵에서도 뺀다."""

    changefreq = "weekly"
    priority = 0.6

    def items(self):
        from .videos import public_videos

        return list(public_videos("long")[:500])

    def lastmod(self, video):
        return video.updated_at
