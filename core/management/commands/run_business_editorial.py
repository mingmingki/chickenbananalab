from django.core.management.base import BaseCommand
from core.business_editorial import process_next
class Command(BaseCommand):
    help="Process one owner-requested private article draft."
    def handle(self,*args,**kwargs):
        self.stdout.write(process_next())
