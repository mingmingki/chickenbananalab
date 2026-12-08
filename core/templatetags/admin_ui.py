"""관리 화면에서 쓰는 작은 표시용 필터."""
from django import template

register = template.Library()


@register.filter
def comma(value):
    """1234 → "1,234". 숫자가 아니면 그대로 돌려준다."""
    try:
        return f"{int(value or 0):,}"
    except (TypeError, ValueError):
        return value
