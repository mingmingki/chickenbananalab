"""One operating organization: scheduled workers and routed specialist queues.

Specialists are logical assignments, not additional model calls or worker processes.
All work stays under the original role, scheduler, budget and approval gates.
"""
from django.db.models import Case, CharField, Count, Q, Value, When
from .business_company_models import ROLES, BusinessWorkItem
from .business_community_outreach import DESK_LABELS

# Ordered per-worker rules. Last desk is the fallback for that worker.
# Region queues retain existing persistent regional_desk ownership.
def kinds(*values):
    return Q(kind__in=values)

def prefix(*values):
    result = Q(key__startswith=values[0])
    for value in values[1:]:
        result |= Q(key__startswith=value)
    return result

DESKS = {
    "agent_ceo": [
        ("ceo_recovery", "장애·복구", prefix("hq:agent_ceo:stuck:", "hq:agent_ceo:failed:")),
        ("ceo_approval", "사업 승인·위험", prefix("hq:agent_ceo:approve:")),
        ("ceo_strategy", "전략·업무 배정", None),
    ],
    "agent_finance": [
        ("fin_revenue", "앱·광고 수익 개선", kinds("app_growth_review") | prefix("hq:agent_finance:improve:")),
        ("fin_records", "정산·영수증·장부", kinds("finance")),
        ("fin_budget", "예산·비용·절약", None),
    ],
    "agent_research": [
        ("research_competition", "경쟁 앱·시장 데이터", kinds("app_growth_benchmark", "market_chart", "hq")),
        ("research_sources", "연결·출처 확인", kinds("connection")),
        ("research_topics", "공식 자료·콘텐츠 발굴", None),
    ],
    "agent_content": [
        ("content_editorial", "글 작성·편집 요청", kinds("editorial_draft", "article")),
        ("content_news", "공식 출처 자동 초안", None),
    ],
    "agent_quality": [
        ("quality_app", "앱 기능·가격 근거", kinds("app_growth_evidence")),
        ("quality_editorial", "글·이미지·출처 검수", kinds("article", "rss_article", "editorial_draft")),
        ("quality_seo", "SEO·콘텐츠 품질", None),
    ],
    "agent_distribution": [
        *[("region_" + key, label + (" 담당" if key != "global" else ""),
           kinds("community_outreach", "outreach_team") & Q(payload__regional_desk=key))
          for key, label in DESK_LABELS.items() if key != "global"],
        ("promotion_aso", "앱 스토어·전환 개선", kinds("app_growth_review")),
        ("promotion_content", "블로그·소셜 홍보 문구", kinds("external", "global_promo") | prefix("hq:agent_distribution:kit:", "hq:agent_distribution:campaign-review")),
        ("region_global", "글로벌 홍보 총괄", None),
    ],
    "agent_app": [
        ("app_planning", "MVP·제품 기획", kinds("hq") & prefix("hq:agent_app:plan:")),
        ("app_release", "앱 출시·개발 현황", kinds("app","app_catalog")),
        ("app_execution", "개발 인수인계·디지털 상품", None),
    ],
    "agent_affiliate": [
        ("affiliate_catalog", "제휴 상품·출처·고지", None),
    ],
    "agent_trade": [
        ("trade_report", "실현손익·데이터 연결 (읽기 전용)", None),
    ],
}
LABELS = {key: label for desks in DESKS.values() for key, label, _ in desks}
DESK_ROLES = {key: role for role, desks in DESKS.items() for key, _, _ in desks}

def with_desk(rows):
    """One disjoint routing rule per record; fallback absorbs new/unknown kinds."""
    rules = []
    for role, desks in DESKS.items():
        for key, _, condition in desks:
            match = Q(role=role)
            if condition is not None:
                match &= condition
            rules.append(When(match, then=Value(key)))
    return rows.annotate(specialist_key=Case(*rules, default=Value(""), output_field=CharField()))

def board():
    """Read actual records; tracking rows are NOT contacts or publications."""
    counts = {}
    for row in with_desk(BusinessWorkItem.objects.all()).order_by().values("specialist_key", "status").annotate(n=Count("pk")):
        counts.setdefault(row["specialist_key"], {})[row["status"]] = row["n"]
    result = {}
    for role, desks in DESKS.items():
        result[role] = []
        for key, label, _ in desks:
            states = counts.get(key, {})
            result[role].append(dict(key=key, label=label, pending=sum(v for k,v in states.items() if k != "done"),
                                     review=states.get("review",0), blocked=states.get("blocked",0),
                                     done=states.get("done",0)))
    return result

def specialist_choices():
    return [(key, label, dict(ROLES)[role]) for role, desks in DESKS.items() for key,label,_ in desks]
