"""AI 본부 직원 중 인터넷이 필요한 일을 한 번 실행한다 (systemd 타이머가 1시간마다 부른다).

- 리서치 직원 가동 중: 공개 자료 조사(HN·GitHub·Product Hunt·App Store), App Store 차트, 100점 재평가
- 제품 직원 가동 중: 기획서 AI 보강(월 한도 안), GitHub 개발 현황 읽기
전체 긴급 중지 중이거나 직원이 일시중지면 아무것도 하지 않는다. 외부에 게시·결제·매매는 하지 않는다.
"""
import json

from django.core.management.base import BaseCommand

from core.business_autonomy import online_duties


class Command(BaseCommand):
    help = "AI HQ network duties (public research, App Store charts, GitHub status, budgeted AI review)."

    def handle(self, *args, **options):
        # Keep monitoring separate from outreach execution; no extra AI or network calls.
        try:
            from core.business_outreach_health import persist_health
            health = persist_health()
            self.stdout.write(json.dumps({"outreach_health": health["connector_state"],
                                          "today_receipts": health["today_receipts"]}, ensure_ascii=False))
        except Exception:
            self.stderr.write("OUTREACH_HEALTH_UPDATE_FAILED")
        try:
            from core.global_catalog import sync_catalog_metrics
            conversion = sync_catalog_metrics()
            self.stdout.write(json.dumps({"global_catalog_7d_clicks": conversion["7d_clicks"]}, ensure_ascii=False))
        except Exception:
            self.stderr.write("GLOBAL_CATALOG_METRICS_FAILED")
        try:
            from core.business_revenue_targets import persist_targets
            self.stdout.write(json.dumps({"revenue_targets": persist_targets()}, ensure_ascii=False, default=str))
        except Exception:
            self.stderr.write("REVENUE_TARGETS_UPDATE_FAILED")
        self.stdout.write(json.dumps(online_duties(), ensure_ascii=False, sort_keys=True, default=str))
