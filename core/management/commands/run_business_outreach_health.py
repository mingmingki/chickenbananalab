"""Inspect/report outreach cycles without posting or collecting credentials."""
import json

from django.core.management.base import BaseCommand, CommandError
from core.business_outreach_health import record_cycle, snapshot, persist_health, MAIL_STATES, OUTCOMES

class Command(BaseCommand):
    help = "Read watchdog status or explicitly record a verified connector cycle and refresh the AI center."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--cycle-id")
        parser.add_argument("--mail", choices=sorted(MAIL_STATES))
        parser.add_argument("--outcome", choices=sorted(OUTCOMES))

    def handle(self, *args, **o):
        try:
            if o["cycle_id"]:
                if not o["apply"]:
                    raise ValueError("cycle reporting requires --apply")
                created = record_cycle(o["cycle_id"], o["mail"], o["outcome"])
            else:
                if o["mail"] or o["outcome"]:
                    raise ValueError("mail and outcome require cycle-id")
                created = None
            result = persist_health() if o["apply"] else snapshot()
            result["cycle_created"] = created
            self.stdout.write(json.dumps(result, ensure_ascii=False))
        except (ValueError, TypeError) as exc:
            raise CommandError(str(exc)) from exc
