"""카테고리 화면(/architecture/, /bim/, /construction-work/ …)에 보일 글과 분류 탭을 고른다.

글 묶음은 /latest/와 같은 content_list.GROUPS를 쓴다. 그래서 홈 탭, 최신 콘텐츠, 카테고리
화면이 같은 글을 같은 분류 이름으로 보여 준다. 한 글이 한 화면에 두 번 나오지 않도록
구역을 나눠 쌓지 않고 분류 탭으로 거른다.
"""
from django.core.paginator import Paginator
from django.urls import reverse

from . import content_list
from .cbl_category_policy import CBL_CATEGORY_LABELS

# 맨 위 큰 글 1개 + 3열 카드 4줄.
PER_PAGE = 13
VIDEO_LIMIT = 6
SUBSCRIPTION_LIMIT = 6

INTROS = {
    "architecture": ("건설", "현장 실무와 건설기술, 건설 부동산 이야기를 모았습니다."),
    "construction_work": ("건설실무", "시공, 공정, 견적, 원가처럼 현장에서 부딪히는 일을 다룹니다."),
    "construction_tech": ("건설기술", "스마트건설, 모듈러, 자동화 같은 새 기술을 다룹니다."),
    "construction_real": ("건설부동산", "분양, 청약, 재건축과 공사비 흐름을 다룹니다."),
    "bim": ("REVIT/BIM", "Revit, Dynamo, 4D/5D를 쓰다 막히는 지점을 풀어 봅니다."),
    "tech": ("테크", "AI와 개발, 데이터와 보안, 서버 이야기를 다룹니다."),
    "program": ("업무용 프로그램", "도면과 문서를 다루는 프로그램과 업무 도구를 소개합니다."),
}


def hub_of(slug):
    """그 화면이 드는 묶음. 예전 카테고리(부동산·금융·일상)는 묶음이 없어 None."""
    for key, (_label, categories) in content_list.GROUPS.items():
        if key != "all" and (slug == key or slug in categories):
            return key
    return None


def section_url(hub, category):
    # 건설 세부 분류만 자기 주소가 있다. 나머지는 묶음 화면으로 301 되므로 ?section=으로 거른다.
    if hub == "architecture":
        return reverse(category)
    return f"{reverse(hub)}?section={category}"


def build(slug, page_info, legacy_posts, params):
    hub = hub_of(slug)
    title, intro = INTROS.get(slug, (page_info["title"], page_info["description"]))
    section, tabs, videos, query = "", [], [], ""

    if hub:
        posts = content_list.list_posts("post", hub)
        categories = content_list.GROUPS[hub][1]
        if slug in categories and slug != hub:
            section = slug
        elif hub != "architecture" and params.get("section") in categories:
            section = params["section"]
            query = f"section={section}&"

        filled = {post.category for post in posts}
        shown = [key for key in categories if key in filled or key == section]
        if section or len(shown) > 1:
            tabs = [{"label": "전체", "url": reverse(hub), "active": not section}] + [
                {"label": CBL_CATEGORY_LABELS[key], "url": section_url(hub, key), "active": key == section}
                for key in shown
            ]
        if section:
            posts = [post for post in posts if post.category == section]
        videos = [
            post for post in content_list.list_posts("video", hub)
            if not section or post.category == section
        ]
    else:
        posts = list(legacy_posts)

    page = Paginator(posts, PER_PAGE).get_page(params.get("page"))
    content_list._with_labels(page.object_list)
    return {
        "hub": hub,
        "heading": title,
        "intro": intro,
        "tabs": tabs,
        "section": section,
        "page_obj": page,
        "page_links": content_list._page_links(page),
        "page_query": query,
        "videos": videos[:VIDEO_LIMIT] if page.number == 1 else [],
        "video_more_url": f"{reverse('content_list')}?type=video&cat={hub}" if len(videos) > VIDEO_LIMIT else "",
    }


def split_program_title(title):
    """'이름_macOS'처럼 끝에 붙은 운영체제를 떼어 (이름, 운영체제)로 돌려준다."""
    name, _, platform = str(title or "").rpartition("_")
    if name and platform.casefold() in ("macos", "windows"):
        return name, platform
    return str(title or ""), ""
