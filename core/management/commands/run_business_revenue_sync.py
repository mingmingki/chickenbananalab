from django.core.management.base import BaseCommand
from core.business_data import REPORT_PROVIDERS,sync,cipher,DataError
class Command(BaseCommand):
    help="Read-only revenue estimate sync; no new AI costs."
    def handle(self,*args,**kwargs):
        try: cipher()
        except DataError:
            self.stdout.write("SECRET_STORAGE_UNAVAILABLE");return
        for provider in REPORT_PROVIDERS:
            self.stdout.write(provider+":"+sync(provider))
