from core import views as core_views
from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.http import HttpResponse
from django.templatetags.static import static as static_url
from django.views.generic.base import RedirectView

from django.contrib.sitemaps.views import sitemap
from core import indexnow
from core.feeds import LatestPostsFeed
from core.sitemaps import CalcSitemap, StaticViewSitemap, PostSitemap, VideoSitemap, WorksiteFormSitemap, GlobalAppsSitemap
from core.views import robots_txt


sitemaps = {
    "static": StaticViewSitemap,
    "global-apps": GlobalAppsSitemap,
    "posts": PostSitemap,
    "calc": CalcSitemap,
    "forms": WorksiteFormSitemap,
    "videos": VideoSitemap,
}


def ads_txt(request):
    content = "google.com, pub-7026110887847114, DIRECT, f08c47fec0942fa0\n"
    return HttpResponse(content, content_type="text/plain")


def app_ads_txt(request):
    # Google AdMob 앱 광고 인증. ads.txt(웹 AdSense)와 따로 둔다.
    content = "google.com, pub-7026110887847114, DIRECT, f08c47fec0942fa0\n"
    return HttpResponse(content, content_type="text/plain")


urlpatterns = [
    # CBL CAD DWG BEST DXF URLS V1 START
    # 기존 프론트가 /api/cblcad/dwg-to-dxf/ 를 호출하면 이 새 백엔드가 먼저 잡는다.
    path("api/cblcad/dwg-to-dxf/", core_views.cblcad_oda_removed_api, name="cblcad_dwg_to_dxf_best_v1"),
    # 직접 테스트용 별도 엔드포인트
    path("api/cblcad/dwg-to-best-dxf/", core_views.cblcad_oda_removed_api, name="cblcad_dwg_to_best_dxf_v1"),
    # CBL CAD DWG BEST DXF URLS V1 END

    path("cblcad/", core_views.cblcad_direct_view, name="cblcad_direct"),

    path("tools/cad/", core_views.webcad_tool, name="webcad_tool"),

    path("admin/", admin.site.urls),

    # AdSense ads.txt
    path("ads.txt", ads_txt, name="ads_txt"),
    # AdMob app-ads.txt (www 없는 주소에서도 이동 없이 바로 보인다)
    path("app-ads.txt", app_ads_txt, name="app_ads_txt"),

    # Browsers and crawlers ask for /favicon.ico at the root.
    path("favicon.ico", RedirectView.as_view(url=static_url("core/images/favicon.ico"), permanent=True)),

    # sitemap / robots
    path(
        "sitemap.xml",
        sitemap,
        {"sitemaps": sitemaps},
        name="django.contrib.sitemaps.views.sitemap",
    ),
    path("robots.txt", robots_txt, name="robots_txt"),
    # 최근 글 RSS(서치어드바이저·서치콘솔 제출용)
    path("rss/", LatestPostsFeed(), name="rss"),
    # IndexNow 키 파일(검색엔진이 키 주인을 확인한다)
    re_path(r"^(?P<key_value>[A-Za-z0-9-]{8,128})\.txt$", indexnow.key_file, name="indexnow_key"),

    # Django 기본 로그인/로그아웃
    path("accounts/", include("django.contrib.auth.urls")),

    # Google 로그인 / django-allauth
    path("accounts/", include("allauth.urls")),

    # 내 사이트
    path("", include("core.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
