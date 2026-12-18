"""쇼츠 만들기 대기열(abchickendblog.com과 같은 방식).

쇼츠 한 편은 GPT 대본·AI 목소리·인코딩에 1~3분이 걸린다. 웹 요청 안에서 만들면 gunicorn 시간 제한에
걸리므로 관리 화면은 글을 "대기(queued)"로 바꾸고 manage.py make_shorts를 웹 작업자와 떨어진 프로세스로 띄운다.
make_shorts는 잠금 파일로 한 번에 하나만 돌고, 대기 중인 글이 없어질 때까지 차례로 만든다.
"""

import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings


def lock_path():
    return Path(settings.BASE_DIR) / ".django_cache" / "make_shorts.lock"


def log_path():
    return Path(settings.BASE_DIR) / "logs" / "shorts.log"


def launch():
    """make_shorts를 백그라운드로 띄운다. 이미 돌고 있으면 새 프로세스는 잠금을 못 얻고 바로 끝난다."""
    base = Path(settings.BASE_DIR)
    log_path().parent.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, str(base / "manage.py"), "make_shorts"]
    subprocess.run(
        ["/bin/sh", "-c", 'nohup nice -n 10 "$@" >> "$ABC_SHORTS_LOG" 2>&1 &', "sh", *command],
        cwd=str(base),
        env={**os.environ, "ABC_SHORTS_LOG": str(log_path())},
        check=True,
        timeout=10,
    )


def queue(post, *, start=True):
    """글을 쇼츠 대기열에 넣는다. 띄우기에 실패하면 False(다음 make_shorts가 집어 간다)."""
    from .models import Post

    Post.objects.filter(pk=post.pk).update(shorts_status="queued", shorts_error="")
    post.shorts_status = "queued"
    post.shorts_error = ""
    if start:
        try:
            launch()
        except (OSError, subprocess.SubprocessError):
            return False
    return True
