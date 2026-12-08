"""자동글 생성 페이지가 시작한 백그라운드 작업(글 쓰기·추천 새로 받기)과 그 상태.

글 한 편은 본문·팩트체크·가치 검토·사진까지 1분 안팎이 걸려서 웹 요청 안에서 쓰면
nginx(60초)가 끊는다. 그래서 시간별 자동글과 같은 명령(run_ai_auto_writer --items / --refill)을
서버에서 따로 돌리고, 지금 도는 작업은 파일 하나(.django_cache/auto_writer_run.json)에 적는다.
명령이 끝나면 finish()로 결과를 적는다. 2시간이 지나도 끝났다는 기록이 없으면 멈춘 것으로 본다.
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

STALE_AFTER = timedelta(hours=2)
KIND_WRITE = "write"
KIND_REFILL = "refill"


def state_path():
    return Path(settings.BASE_DIR) / ".django_cache" / "auto_writer_run.json"


def read():
    try:
        data = json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(data):
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def started_at(data):
    try:
        return datetime.fromisoformat(str(data.get("started_at") or ""))
    except ValueError:
        return None


def is_running(data=None):
    data = read() if data is None else data
    started = started_at(data) if data else None
    if not started or data.get("finished_at"):
        return False
    return timezone.now() - started < STALE_AFTER


def _launch(args):
    """manage.py run_ai_auto_writer를 웹 작업자와 떨어진 프로세스로 띄운다.

    sh가 곧바로 끝나고 실제 명령은 init 아래로 넘어가서, 웹 작업자에 끝난 자식 프로세스가 남지 않는다.
    출력은 시간별 자동글(cron)과 같은 ai_auto_writer.log에 붙는다.
    """
    base = Path(settings.BASE_DIR)
    command = [sys.executable, str(base / "manage.py"), "run_ai_auto_writer", *args]
    subprocess.run(
        ["/bin/sh", "-c", 'nohup "$@" >> "$CBL_AUTO_WRITER_LOG" 2>&1 &', "sh", *command],
        cwd=str(base),
        env={**os.environ, "CBL_AUTO_WRITER_LOG": str(base / "ai_auto_writer.log")},
        check=True,
        timeout=10,
    )


def start(kind, item_ids=()):
    data = {"kind": kind, "item_ids": [int(item_id) for item_id in item_ids], "started_at": timezone.now().isoformat()}
    _write(data)
    args = ["--refill"] if kind == KIND_REFILL else ["--items", ",".join(str(item_id) for item_id in data["item_ids"])]
    try:
        _launch(args)
    except Exception as error:
        finish(False, f"작업을 시작하지 못했습니다({type(error).__name__}).")
        raise
    return data


def finish(ok, message=""):
    data = read()
    if not data:
        return
    data.update(finished_at=timezone.now().isoformat(), ok=bool(ok), message=str(message)[:300])
    _write(data)
