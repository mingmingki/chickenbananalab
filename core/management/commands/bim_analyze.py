"""BIM PRO: IFC 모델 하나를 해석한다 — 웹 요청이 띄우는 자식 프로세스 (core.bim_views._run_child)."""
import os

from django.core.management.base import BaseCommand


def _yield_to_web():
    """메모리가 모자랄 때 웹(gunicorn)보다 이 프로세스가 먼저 정리되게 하고, CPU 우선순위도 낮춘다."""
    try:
        with open("/proc/self/oom_score_adj", "w") as f:
            f.write("1000")
    except OSError:
        pass
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass


class Command(BaseCommand):
    help = "BIM PRO: 업로드된 IFC 모델 하나를 해석한다(웹 프로세스와 분리된 자식 프로세스용)."

    def add_arguments(self, parser):
        parser.add_argument("version_id", type=int)

    def handle(self, *args, **options):
        _yield_to_web()
        from core.bim_views import run_analysis

        run_analysis(options["version_id"])
