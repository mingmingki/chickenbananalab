from django import template
from django.urls import reverse

from core import naver_export

register = template.Library()


@register.filter
def naver_copy(post):
    """관리자용 '네이버 블로그용 복사' 버튼이 클립보드에 넣을 제목·본문과, 썸네일 저장 주소."""
    data = naver_export.build(post)
    # 화면에 글자 넣은 썸네일이 그려지는 글만(동영상 글은 썸네일을 따로 그리지 않는다).
    if post.thumbnail and post.post_type != "video":
        data["thumbnail_upload_url"] = reverse("post_naver_thumbnail", args=[post.pk])
    return data
