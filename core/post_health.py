"""글 점검: 공개 글에서 사람이 일일이 찾던 문제를 한 번에 모은다.

2026-12-21 사용자가 "사진이 부족한 글, 표 정보가 부족한 글"을 직접 찾아 달라고 한 일을
관리 화면에서 늘 볼 수 있게 만든 것이다. 글 본문만 읽고 바깥 주소로는 나가지 않는다.
결과는 10분 동안 캐시에 두어 관리 홈이 느려지지 않게 한다.
"""
from collections import Counter
from html import unescape
import re
from urllib.parse import unquote, urlsplit

from django.contrib.auth.decorators import user_passes_test
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from .models import Post

CACHE_KEY = "post_health:v1:{scope}"
CACHE_SECONDS = 10 * 60
SHORT_TEXT_CHARS = 1500

# 점검 항목. 순서 = 화면에 보이는 순서(손볼 가치가 큰 것부터).
ISSUES = [
    ("broken_image", "깨진 사진", "본문 사진 파일이 서버에 없습니다. 방문자에게 빈 칸으로 보입니다."),
    ("broken_link", "끊어진 내부 링크", "본문이 없는 글이나 비공개 글로 연결됩니다."),
    ("no_thumbnail", "썸네일 없음", "목록과 검색·공유 미리보기에 사진이 나오지 않습니다."),
    ("no_image", "본문 사진 없음", "본문에 사진·그림이 하나도 없습니다."),
    ("thin_table", "빈칸 많은 표", "표에 빈칸이 많거나, 내용 줄이 1줄뿐입니다."),
    ("short", "짧은 글", f"본문 글자가 {SHORT_TEXT_CHARS:,}자보다 적습니다."),
    ("no_description", "검색 설명 없음", "검색 결과 아래에 나오는 설명(요약)이 비어 있습니다."),
    ("same_title", "같은 제목", "같은 제목의 공개 글이 2개 이상입니다."),
]
ISSUE_LABELS = {key: label for key, label, _ in ISSUES}

LIST_FIELDS = (
    "id", "slug", "title", "category", "post_type", "content", "thumbnail", "content_image",
    "summary", "meta_description", "views", "is_published", "created_at", "updated_at",
)

_IMG_SRC = re.compile(r"<img\b[^>]*?\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.I)
_SVG_OR_PICTURE = re.compile(r"<(svg|picture|video|iframe)\b", re.I)
_HREF = re.compile(r"<a\b[^>]*?\bhref\s*=\s*[\"']([^\"']+)[\"']", re.I)
_TABLE = re.compile(r"<table\b.*?</table>", re.I | re.S)
_ROW = re.compile(r"<tr\b.*?</tr>", re.I | re.S)
_CELL = re.compile(r"<(td|th)\b[^>]*>(.*?)</\1>", re.I | re.S)
_TAG = re.compile(r"<[^>]+>")
_SCRIPT_STYLE = re.compile(r"<(script|style)\b.*?</\1>", re.I | re.S)
_SPACE = re.compile(r"\s+")
_SITE_HOSTS = {"", "abchickend.com", "www.abchickend.com"}


def visible_text(html):
    text = _TAG.sub(" ", _SCRIPT_STYLE.sub(" ", html or ""))
    return _SPACE.sub(" ", unescape(text)).strip()


def _site_path(url):
    """우리 사이트 주소면 경로를, 바깥 주소면 None을 돌려준다."""
    url = unescape(url or "").strip()
    if not url or url.startswith(("#", "mailto:", "tel:", "data:", "javascript:")):
        return None
    parts = urlsplit(url)
    if parts.scheme and parts.scheme not in ("http", "https"):
        return None
    if (parts.netloc or "").lower() not in _SITE_HOSTS:
        return None
    if not parts.netloc and not parts.path.startswith("/"):
        return None
    return unquote(parts.path)


def media_name(url):
    """/media/… 사진이면 저장소 안 이름을, 아니면 None."""
    path = _site_path(url)
    if not path or not path.startswith("/media/"):
        return None
    return path[len("/media/"):]


def _file_exists(field):
    name = getattr(field, "name", "") or ""
    if not name:
        return False
    try:
        return default_storage.exists(name)
    except Exception:
        return True  # 저장소를 못 읽으면 깨졌다고 단정하지 않는다.


def thin_tables(html):
    """빈칸이 많거나 내용 줄이 1줄뿐인 표의 수."""
    count = 0
    for table in _TABLE.findall(html or ""):
        rows = []
        for row in _ROW.findall(table):
            cells = [visible_text(inner) for _tag, inner in _CELL.findall(row)]
            if cells:
                rows.append(cells)
        if not rows:
            continue
        body = rows[1:] if len(rows) > 1 else rows
        cells = [cell for row in body for cell in row]
        empty = sum(1 for cell in cells if cell in ("", "-", "–", "—"))
        if len(body) < 2 or (cells and empty >= 2 and empty * 4 >= len(cells)):
            count += 1
    return count


class _LinkIndex:
    """본문 링크가 가리키는 글이 공개돼 있는지 빠르게 확인한다."""

    def __init__(self):
        from .natural_post_models import PostSlugRedirect

        rows = list(Post.objects.values_list("id", "slug", "is_published"))
        self.published_ids = {pk for pk, _slug, published in rows if published}
        self.slug_published = {slug: published for _pk, slug, published in rows if slug}
        self.moved = dict(
            PostSlugRedirect.objects.values_list("old_slug", "post__is_published")
        )

    def is_broken(self, path):
        if path.startswith("/post/slug/"):
            slug = path[len("/post/slug/"):].strip("/")
            if not slug:
                return False
            if slug in self.slug_published:
                return not self.slug_published[slug]
            if slug in self.moved:
                return not self.moved[slug]
            return True
        match = re.fullmatch(r"/post/(\d+)/?", path)
        if match:
            return int(match.group(1)) not in self.published_ids
        return False


def check_post(post, links, same_titles):
    """글 하나의 문제 목록: [(key, 자세한 설명)]."""
    html = post.content or ""
    problems = []
    is_video = post.post_type == "video"

    image_srcs = _IMG_SRC.findall(html)
    missing = []
    for src in image_srcs:
        name = media_name(src)
        if name:
            try:
                if not default_storage.exists(name):
                    missing.append(name)
            except Exception:
                pass
    if missing:
        problems.append(("broken_image", f"{len(missing)}장 · {missing[0].rsplit('/', 1)[-1]}"))

    broken_links = []
    for href in _HREF.findall(html):
        path = _site_path(href)
        if path and links.is_broken(path):
            broken_links.append(path)
    if broken_links:
        problems.append(("broken_link", f"{len(broken_links)}곳 · {broken_links[0][:60]}"))

    if not is_video:
        if not post.thumbnail:
            problems.append(("no_thumbnail", "썸네일을 넣지 않았습니다"))
        elif not _file_exists(post.thumbnail):
            problems.append(("no_thumbnail", "썸네일 파일이 서버에 없습니다"))

        has_picture = bool(image_srcs) or bool(post.content_image) or bool(_SVG_OR_PICTURE.search(html))
        if not has_picture:
            problems.append(("no_image", "본문 사진 0장"))

    tables = thin_tables(html)
    if tables:
        problems.append(("thin_table", f"표 {tables}개"))

    if not is_video:
        length = len(visible_text(html))
        if length < SHORT_TEXT_CHARS:
            problems.append(("short", f"{length:,}자"))

    if not (post.meta_description or "").strip() and not (post.summary or "").strip():
        problems.append(("no_description", "요약·검색 설명 모두 비어 있음"))

    if post.is_published and _title_key(post.title) in same_titles:
        problems.append(("same_title", f"같은 제목 {same_titles[_title_key(post.title)]}개"))
    return problems


def _title_key(title):
    return _SPACE.sub(" ", (title or "").strip()).lower()


def build_report(scope="published"):
    """scope: published(공개 글) 또는 all(초안 포함)."""
    queryset = Post.objects.only(*LIST_FIELDS).order_by("-views", "-created_at")
    if scope != "all":
        queryset = queryset.filter(is_published=True)
    published_titles = Counter(
        _title_key(title) for title in Post.objects.filter(is_published=True).values_list("title", flat=True)
    )
    same_titles = {key: count for key, count in published_titles.items() if key and count > 1}
    links = _LinkIndex()

    rows = []
    counts = Counter()
    checked = 0
    for post in queryset.iterator(chunk_size=200):
        checked += 1
        problems = check_post(post, links, same_titles)
        if not problems:
            continue
        for key, _detail in problems:
            counts[key] += 1
        rows.append({
            "id": post.pk,
            "title": post.title,
            "url": post.get_absolute_url(),
            "category": post.get_category_display() if post.category else "",
            "views": post.views,
            "is_published": post.is_published,
            "updated_at": post.updated_at,
            "thumbnail": post.thumbnail.url if post.thumbnail else "",
            "problems": [
                {"key": key, "label": ISSUE_LABELS[key], "detail": detail} for key, detail in problems
            ],
        })
    return {
        "scope": scope,
        "checked": checked,
        "rows": rows,
        "counts": {key: counts.get(key, 0) for key, _label, _help in ISSUES},
    }


def get_report(scope="published", refresh=False):
    scope = "all" if scope == "all" else "published"
    key = CACHE_KEY.format(scope=scope)
    report = None if refresh else cache.get(key)
    if report is None:
        report = build_report(scope)
        cache.set(key, report, CACHE_SECONDS)
    return report


def cached_summary():
    """관리 홈용: 캐시에 있는 공개 글 점검 결과만 쓴다(없으면 None, 관리 홈에서 새로 계산하지 않음)."""
    return cache.get(CACHE_KEY.format(scope="published"))


# ---- 화면 ----------------------------------------------------------------
def _admin_required(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


@never_cache
@user_passes_test(_admin_required)
def post_health_page(request):
    scope = "all" if request.GET.get("scope") == "all" else "published"
    issue = request.GET.get("issue", "")
    if issue not in ISSUE_LABELS:
        issue = ""
    report = get_report(scope, refresh=request.GET.get("refresh") == "1")
    rows = report["rows"]
    if issue:
        rows = [row for row in rows if any(p["key"] == issue for p in row["problems"])]
    cards = [
        {"key": key, "label": label, "help": help_text, "count": report["counts"].get(key, 0)}
        for key, label, help_text in ISSUES
    ]
    return render(request, "core/post_health.html", {
        "scope": scope,
        "issue": issue,
        "issue_label": ISSUE_LABELS.get(issue, ""),
        "cards": cards,
        "rows": rows[:300],
        "row_total": len(rows),
        "checked": report["checked"],
        "problem_posts": len(report["rows"]),
        "short_chars": SHORT_TEXT_CHARS,
    })
