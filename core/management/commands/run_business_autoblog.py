from django.core.management.base import BaseCommand
from core.business_autoblog import queue_daily

class Command(BaseCommand):
    help = "Queue at most one daily source-grounded private blog draft using the shared AI budget."
    def add_arguments(self, parser):
        parser.add_argument("--discover-only", action="store_true")
    def handle(self, *args, **options):
        self.stdout.write(queue_daily(discover_only=options["discover_only"]))
