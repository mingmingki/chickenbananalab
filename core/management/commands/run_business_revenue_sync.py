from django.core.management.base import BaseCommand
from core.business_data import SCOPES,sync,cipher,DataError
class Command(BaseCommand):
    help="Read-only Google revenue estimate sync; no new AI costs."
    def handle(self,*args,**kwargs):
        try: cipher()
        except DataError:
            self.stdout.write("SECRET_STORAGE_UNAVAILABLE");return
        for provider in SCOPES:
            self.stdout.write(provider+":"+sync(provider))
