"""시기별로 검색이 몰리는 키워드를 미리 쓰게 하는 달력(건설·BIM·IT).

검색 글은 검색량이 오르기 2~6주 전에 올라가 있어야 그때 상위에 잡힌다. 그래서 날짜마다
'지금 써 둘 시즌 키워드'를 카테고리별 출발 키워드에 더한다(naver_searchad.seed_keywords).
기간은 (시작 월-일, 끝 월-일)이고, 끝이 시작보다 앞이면 해를 넘기는 기간이다.
"""

from django.utils import timezone

# (시작, 끝, 카테고리, [출발 키워드])
SEASONS = [
    # 단가·기준 발표: 시중노임단가(1월·9월), 표준품셈·표준시장단가(1월·7월)
    ("12-15", "02-15", "construction_work", ["시중노임단가", "건설업 노임단가", "표준품셈 개정"]),
    ("08-15", "09-30", "construction_work", ["하반기 노임단가", "시중노임단가"]),
    ("06-10", "07-31", "construction_work", ["표준품셈 개정", "표준시장단가"]),
    # 계절 공사 관리
    ("11-01", "02-28", "construction_work", ["동절기 콘크리트 타설", "한중 콘크리트 양생"]),
    ("02-01", "03-31", "construction_work", ["해빙기 공사 관리"]),
    ("05-20", "08-10", "construction_work", ["장마철 공사 관리", "서중 콘크리트"]),
    # 자격증 일정(큐넷 연간 일정 발표 전후)
    ("12-01", "03-15", "construction_work", ["건축기사 시험일정", "토목기사 시험일정"]),
    ("12-01", "03-15", "bim", ["BIM 교육과정", "레빗 독학", "BIM 자격증"]),
    # 공사비·재건축
    ("12-01", "02-28", "construction_real", ["공사비 인상", "건설공사비지수"]),
    # 연말정산 서류·보안
    ("01-05", "02-15", "program", ["연말정산 PDF 합치기", "PDF 용량 줄이기"]),
    ("11-20", "01-15", "tech_data_security", ["택배 스미싱", "연말 보안 점검"]),
    ("12-01", "01-31", "tool_recommend", ["새해 업무 자동화", "일정관리 앱 추천"]),
]


def _md(value):
    month, day = value.split("-")
    return int(month), int(day)


def is_active(start, end, today):
    current = (today.month, today.day)
    start, end = _md(start), _md(end)
    if start <= end:
        return start <= current <= end
    return current >= start or current <= end


def seasonal_seeds(category, today=None):
    """오늘 써 둘 시즌 출발 키워드(겹치지 않게, 앞에 있는 것부터)."""
    today = today or timezone.localdate()
    seeds = []
    for start, end, season_category, keywords in SEASONS:
        if season_category != category or not is_active(start, end, today):
            continue
        for keyword in keywords:
            if keyword not in seeds:
                seeds.append(keyword)
    return seeds
