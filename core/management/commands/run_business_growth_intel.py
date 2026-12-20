from django.core.management.base import BaseCommand
from core.business_app_growth import refresh_competitors,prepare

class Command(BaseCommand):
    help="Collect public competitor metadata and private growth-review drafts. No external writes or paid AI."
    def add_arguments(self,parser):
        parser.add_argument("--refresh",action="store_true")
        parser.add_argument("--prepare",action="store_true")
    def handle(self,*args,**opts):
        if opts["refresh"]:self.stdout.write("COMPETITORS:"+refresh_competitors(force=True))
        if opts["prepare"]:self.stdout.write("GROWTH:"+str(prepare()))
