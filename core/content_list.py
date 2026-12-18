"""홈 '더보기'가 여는 콘텐츠 목록과 통합 검색.

- /latest/ : 최신 콘텐츠(글) 또는 동영상/쇼츠 전체 목록. 홈의 탭(전체·건설·BIM·테크·프로그램)과
  같은 묶음으로 거르고, 12개씩 나눠 보여 준다.
- /search/ : 글과 동영상을 검색한다. 본문은 HTML 태그를 뺀 글자로만 맞춰 보므로
  'div'처럼 태그 이름으로 검색해도 모든 글이 걸리지 않는다.
"""
from html import unescape

from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.utils.html import strip_tags

from .cbl_category_policy import CBL_CATEGORY_LABELS
from .models import Post

PER_PAGE = 12

CONSTRUCTION = ("construction_work", "construction_tech", "construction_real")
BIM = ("bim", "dynamo_automation", "four_d_five_d")
TECH = ("tech_ai_development", "tech_data_security", "tech_server_software")
PROGRAM = ("program", "tool_recommend")

# 홈의 탭과 같은 순서·이름. (탭 이름, 그 탭에 드는 카테고리)
GROUPS = {
    "all": ("전체", CONSTRUCTION + BIM + TECH + PROGRAM),
    "architecture": ("건설", CONSTRUCTION),
    "bim": ("BIM", BIM),
    "tech": ("테크", TECH),
    "program": ("프로그램", PROGRAM),
}

# 검색어가 이 낱말이면 그 분류의 글도 함께 찾는다. 예전 카테고리(건축·테크·부동산)도 포함한다.
CATEGORY_WORDS = {
    "건설": CONSTRUCTION + ("architecture",),
    "건축": CONSTRUCTION + ("architecture",),
    "건설실무": ("construction_work",),
    "시공": ("construction_work",),
    "건설기술": ("construction_tech",),
    "건설부동산": ("construction_real", "realestate"),
    "부동산": ("construction_real", "realestate"),
    "bim": BIM,
    "비아이엠": BIM,
    "다이나모": ("dynamo_automation",),
    "dynamo": ("dynamo_automation",),
    "테크": TECH + ("tech",),
    "기술": TECH + ("tech",),
    "프로그램": PROGRAM,
    "툴": PROGRAM,
    "금융": ("finance",),
    "일상": ("life",),
}


def _views():
    # views.py가 크고 이 모듈을 가져오지 않으므로, 쓰는 순간에 불러 순환을 피한다.
    from . import views
    return views


def video_group(post):
    """홈 동영상 칸과 같은 규칙으로 영상의 탭을 정한다."""
    category = str(post.category or "")
    if category in BIM:
        return "bim"
    if category == "tech" or category in TECH:
        return "tech"
    if category in PROGRAM:
        return "program"
    return "architecture"


def list_posts(kind, group):
    """kind('post'|'video')와 탭에 맞는 공개 글을 최신순으로 돌려준다."""
    views = _views()
    published = Post.objects.filter(is_published=True).order_by("-created_at", "-id")
    if kind == "video":
        videos = published.filter(views.cbl_video_post_q()).distinct()
        return [post for post in videos if group == "all" or video_group(post) == group]

    allowed = set(GROUPS[group][1])
    posts = []
    for post in published.exclude(views.cbl_video_post_q()):
        effective = views.cbl_effective_category_key(post)
        if effective not in allowed:
            continue
        post.category = effective  # 홈 카드와 같은 분류 이름을 보여 준다(DB에는 저장하지 않음).
        posts.append(post)
    return posts


def _with_labels(posts):
    """카드에 보일 분류 이름. 예전 카테고리 글은 홈과 같은 규칙으로 가까운 분류 이름을 붙인다."""
    views = _views()
    for post in posts:
        key = views.cbl_effective_category_key(post) or post.category
        post.display_category = CBL_CATEGORY_LABELS.get(key, "")
    return posts


def _page_links(page):
    if page.paginator.num_pages <= 1:
        return []
    return list(page.paginator.get_elided_page_range(page.number, on_each_side=2, on_ends=1))


def content_list(request):
    if request.GET.get("type") == "video":  # 영상은 글 목록과 따로: 영상 모음으로
        from django.shortcuts import redirect

        return redirect("video_home")
    kind = "post"
    group = request.GET.get("cat") if request.GET.get("cat") in GROUPS else "all"
    page = Paginator(list_posts(kind, group), PER_PAGE).get_page(request.GET.get("page"))
    _with_labels(page.object_list)
    return render(request, "core/content_list.html", {
        "kind": kind,
        "group": group,
        # 글 목록에서는 글이 없는 분류 탭을 숨긴다(지금 고른 탭과 '전체'는 늘 보인다).
        "groups": [
            (key, label) for key, (label, _categories) in GROUPS.items()
            if kind == "video" or key in ("all", group) or list_posts(kind, key)
        ],
        "page": page,
        "page_links": _page_links(page),
        "heading": "동영상/쇼츠" if kind == "video" else "최신 콘텐츠",
        "show_video_badge": kind == "video",
    })


def plain_text(html):
    return " ".join(unescape(strip_tags(html or "")).replace("\xa0", " ").split())


def search_terms(query):
    return [term for term in " ".join(str(query or "").split()).casefold().split(" ") if term][:6]


def _term_filter(term):
    found = (
        Q(title__icontains=term)
        | Q(summary__icontains=term)
        | Q(meta_description__icontains=term)
        | Q(tags__icontains=term)
        | Q(content__icontains=term)
    )
    if term in CATEGORY_WORDS:
        found |= Q(category__in=CATEGORY_WORDS[term])
    return found


def _score(post, terms):
    """모든 낱말이 들어 있으면 점수(제목이 가장 높음), 하나라도 없으면 None."""
    title = str(post.title or "").casefold()
    side = " ".join(str(value or "") for value in (post.summary, post.meta_description, post.tags)).casefold()
    body = None
    total = 0
    for term in terms:
        if term in title:
            total += 5
        elif term in side:
            total += 3
        elif term in CATEGORY_WORDS and post.category in CATEGORY_WORDS[term]:
            total += 2
        else:
            if body is None:
                body = plain_text(post.content).casefold()
            if term not in body:
                return None
            total += 1
    return total


def search_posts(query):
    terms = search_terms(query)
    if not terms:
        return []
    candidates = Post.objects.filter(is_published=True)
    for term in terms:
        candidates = candidates.filter(_term_filter(term))
    scored = []
    for post in candidates.order_by("-created_at", "-id"):
        score = _score(post, terms)
        if score is not None:
            scored.append((score, post))
    # 점수가 같으면 최신 글이 먼저 온다(정렬은 안정적이므로 위의 최신순이 유지된다).
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [post for _score_value, post in scored]


def search(request):
    query = " ".join(str(request.GET.get("q", "")).split())[:80]
    results = search_posts(query) if query else []
    page = Paginator(results, PER_PAGE).get_page(request.GET.get("page"))
    _with_labels(page.object_list)
    recent = [] if query else _with_labels(list_posts("post", "all")[:8])
    return render(request, "core/search.html", {
        "query": query,
        "result_count": len(results),
        "page": page,
        "page_links": _page_links(page),
        "recent_posts": recent,
    })
