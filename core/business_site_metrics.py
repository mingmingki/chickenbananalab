"""Read-only per-site metrics. Missing sources are unknown, never zero."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from django.db.models import Count, Q, Sum

from .models import Post, VisitLog


def main_site_metrics(start, end):
    posts = Post.objects.aggregate(
        total=Count("pk"), published=Count("pk", filter=Q(is_published=True)),
        drafts=Count("pk", filter=Q(is_published=False)), views=Sum("views"),
    )
    visits = VisitLog.objects.filter(created_at__gte=start, created_at__lt=end, is_bot=False)
    result = visits.aggregate(visits=Count("pk"), visitors=Count("visitor_key", distinct=True))
    return {"connected": True, **posts, **result, "views": posts["views"] or 0,
            "visit_basis": "비봇 방문 로그 / 추정 방문자"}


def blog_site_metrics(day, path=None):
    """Query only fixed aggregates in an explicitly configured independent DB.

    Never create/open writable DB files, inspect visitor keys, or return raw errors.
    The explicit operator configuration is not sourced from HTTP request data.
    """
    configured = path if path is not None else os.environ.get("ABCHICKEND_BLOG_DB_PATH")
    if not configured:
        return {"connected": False}
    try:
        source = Path(configured).resolve(strict=True)
        if not source.is_file():
            return {"connected": False}
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
            conn.execute("PRAGMA query_only=ON")
            conn.execute("BEGIN")
            total, published, views = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(CASE WHEN is_published=1 THEN 1 ELSE 0 END),0), COALESCE(SUM(views),0) FROM core_post"
            ).fetchone()
            visitors, visits = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(visits),0) FROM core_sitedailyvisitor WHERE day=?", (str(day),)
            ).fetchone()
            queue = dict(conn.execute("SELECT status, COUNT(*) FROM core_aiautokeywordqueue GROUP BY status"))
            return {"connected": True, "total": total, "published": published, "drafts": total-published,
                    "views": views, "visitors": visitors, "visits": visits,
                    "waiting": queue.get("waiting",0), "processing": queue.get("processing",0),
                    "done": queue.get("done",0), "failed": queue.get("failed",0),
                    "visit_basis": "일별 브라우저 추정 방문자 / 기록 방문"}
    except (OSError, ValueError, sqlite3.Error):
        return {"connected": False}
