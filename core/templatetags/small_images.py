"""{% load small_images %} {{ post.thumbnail|small }} / {{ post.thumbnail|small:1280 }}"""
from django import template

from core import small_images

register = template.Library()


@register.filter
def small(value, width=small_images.CARD):
    try:
        width = int(width)
    except (TypeError, ValueError):
        width = small_images.CARD
    return small_images.small_url(value, width)
