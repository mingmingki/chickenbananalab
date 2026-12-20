from django.core.management.base import BaseCommand
from core.business_app_intel import sync_due

class Command(BaseCommand):
    help="Read-only app-specific reports and status; no paid AI and no external writes."
    def add_arguments(self, parser):
        parser.add_argument("--force",action="store_true")
    def handle(self,*args,**kwargs):
        for key,value in sync_due(force=kwargs["force"]).items():
            self.stdout.write(key+":"+value)
