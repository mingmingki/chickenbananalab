"""Internal metadata scheduler. Does not invoke the legacy AI writer."""
import signal
import threading

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections
from core.business_jobs import tick


class Command(BaseCommand):
    help = "Run due allowlisted internal jobs; all definitions are paused initially."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--once", action="store_true")
        mode.add_argument("--loop", action="store_true")
        parser.add_argument("--poll-seconds", type=int, default=30)

    def handle(self, *args, **options):
        if not 1 <= options["poll_seconds"] <= 300:
            raise CommandError("--poll-seconds must be between 1 and 300")
        if options["once"]:
            self.stdout.write(f"Completed {tick()} internal job(s).")
            return
        stop = threading.Event()
        previous = {}
        # systemd SIGTERM exits after the current bounded internal report.
        for sig in (signal.SIGTERM, signal.SIGINT):
            previous[sig] = signal.signal(sig, lambda *_: stop.set())
        try:
            while not stop.is_set():
                close_old_connections()
                self.stdout.write(f"Completed {tick()} internal job(s).")
                stop.wait(options["poll_seconds"])
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            close_old_connections()
