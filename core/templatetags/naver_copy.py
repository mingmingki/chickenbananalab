from django import template

from core import naver_export

register = template.Library()


@register.filter
def naver_copy(post):
    """관리자용 '네이버 블로그용 복사' 버튼이 클립보드에 넣을 HTML과 글자."""
    return naver_export.build(post)
