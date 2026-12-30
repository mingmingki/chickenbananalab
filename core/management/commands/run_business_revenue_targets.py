import json
from django.core.management.base import BaseCommand
from core.business_revenue_targets import build_report, persist_targets
from core.business_app_intel import source_rows

class Command(BaseCommand):
    help = "Read revenue targets and existing evidence; --apply updates AI Center work."
    def add_arguments(self,parser):
        parser.add_argument("--apply",action="store_true")
    def handle(self,*args,**options):
        result=persist_targets() if options["apply"] else build_report(source_rows())
        self.stdout.write(json.dumps(result,ensure_ascii=False,default=str))
