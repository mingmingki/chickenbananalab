"""Read authorized-executor queue and reconcile verified external evidence."""
import json
import sys
from django.core.management.base import BaseCommand, CommandError
from core.business_outreach_bridge import queue_snapshot, record_events

class Command(BaseCommand):
    help = "Export outreach queue or import verified connector receipts (no external writes)."
    def add_arguments(self, parser):
        parser.add_argument("--record", action="store_true", help="Read JSON array from stdin")
        parser.add_argument("--apply", action="store_true", help="Explicitly persist verified receipts")
        parser.add_argument("--limit", type=int, default=25)

    def handle(self, *args, **options):
        try:
            if options["record"]:
                if not options["apply"]:
                    raise ValueError("--record requires --apply")
                raw = sys.stdin.read(100001)
                if len(raw) > 100000:
                    raise ValueError("receipt input too large")
                result = record_events(json.loads(raw))
            else:
                result = queue_snapshot(max(1, min(options["limit"], 50)))
            self.stdout.write(json.dumps(result, ensure_ascii=False))
        except (ValueError, TypeError) as exc:
            raise CommandError(str(exc)) from exc

