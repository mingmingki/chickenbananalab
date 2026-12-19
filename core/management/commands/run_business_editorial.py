import logging

from django.core.management.base import BaseCommand
from core.business_editorial import process_next

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help="Process one owner-requested private article draft, then release one scheduled auto post if due."
    def handle(self,*args,**kwargs):
        self.stdout.write(process_next())
        # 매분 도는 작업이라 여기서 공개 예약 시간이 된 자동 글을 한 편씩 공개한다(core.natural_post).
        # 이 서비스는 인터넷이 열려 있어 공개 직후 검색엔진 알림(IndexNow)도 나간다.
        try:
            from core import natural_post
            released = natural_post.release_due()
        except Exception:
            logger.exception("natural publish failed")
            self.stdout.write("natural_publish_error")
            return
        if released:
            self.stdout.write(f"natural_publish:{released}")
