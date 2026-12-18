from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from .business_digital import CATALOG, VERSION, package, check_package, demand_snapshot, prepare_products, propose, build_next, verified_artifact, listing_text
from .business_digital_models import BusinessDigitalProduct
from .business_company_models import BusinessWorkItem
from .calc_models import CalcDailyStat, FormDownloadStat
from .models import BusinessJob

class DigitalTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser('studioowner','owner@example.com','test-only')
        self.client.force_login(self.owner)
    def test_packages_real_and_reproducible(self):
        for key in CATALOG:
            raw=package(key)
            self.assertEqual(raw,package(key))
            self.assertTrue(check_package(raw,key,VERSION))
            self.assertFalse(check_package(raw[:-20],key,VERSION))
            with ZipFile(BytesIO(raw)) as z:
                self.assertIn('index.html',z.namelist())
                self.assertIn('README.txt',z.namelist())
                self.assertIn(b'connect-src',z.read('index.html'))
                self.assertIn(key.encode(),z.read('config.js'))
                self.assertIn(b'normalizeImport',z.read('app.js'))
                self.assertNotIn(b'fetch(',z.read('app.js'))
    def test_demand_zero_missing_and_bounds(self):
        today=timezone.localdate()
        self.assertIsNone(demand_snapshot('progress-log')['total'])
        FormDownloadStat.objects.create(form='daily-report',fmt='pdf',day=today,count=0)
        self.assertEqual(demand_snapshot('progress-log')['total'],0)
        self.assertEqual(prepare_products(),0)
        FormDownloadStat.objects.create(form='weekly-schedule',fmt='pdf',day=today,count=7)
        FormDownloadStat.objects.create(form='daily-report',fmt='docx',day=today-timedelta(days=31),count=100)
        FormDownloadStat.objects.create(form='meeting-minutes',fmt='pdf',day=today+timedelta(days=1),count=100)
        CalcDailyStat.objects.create(tool='concrete',day=today,uses=300)
        self.assertEqual(demand_snapshot('progress-log')['total'],7)
        self.assertEqual(prepare_products(max_new=0),0)
        self.assertEqual(prepare_products(),1)
        self.assertEqual(BusinessDigitalProduct.objects.get().key,'progress-log')
        self.assertEqual(prepare_products(),1)
        self.assertEqual(prepare_products(),0)
        self.assertEqual(BusinessDigitalProduct.objects.count(),2)
    def test_private_build_review_no_restart(self):
        before=list(BusinessJob.objects.values_list('pk','state','run_requested'))
        self.client.post(reverse('business_digital_create'),{'key':'budget-compare'})
        obj=BusinessDigitalProduct.objects.get()
        self.assertEqual(obj.state,'draft')
        self.assertEqual(listing_text(obj),'')
        path=reverse('business_digital_action',args=[obj.pk])
        download=reverse('business_digital_download',args=[obj.pk])
        self.assertEqual(self.client.get(download).status_code,404)
        self.assertEqual(build_next(),1)
        self.assertEqual(build_next(),0)
        obj.refresh_from_db()
        self.assertEqual(obj.state,'review')
        self.assertTrue(verified_artifact(obj))
        self.assertEqual(sha256(bytes(obj.artifact)).hexdigest(),obj.artifact_sha256)
        r=self.client.get(download)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r['Content-Type'],'application/zip')
        self.assertIn('no-store',r['Cache-Control'])
        self.assertEqual(bytes(obj.artifact),r.content)
        self.assertEqual(self.client.get(reverse('business_digital')).status_code,200)
        self.client.post(path,{'action':'approve','price':6600,'note':'Verified calculation and printing'})
        obj.refresh_from_db();self.assertEqual(obj.state,'review')
        self.client.post(path,{'action':'approve','price':6600,'note':'Verified calculation and printing','tested':'yes','rights':'yes','price_confirmed':'yes'})
        obj.refresh_from_db();self.assertEqual(obj.state,'approved')
        self.assertEqual(obj.approved_by,self.owner)
        self.assertIn('6,600원',listing_text(obj))
        self.assertContains(self.client.get(reverse('business_digital')),'소개 초안 복사')
        self.assertTrue(BusinessWorkItem.objects.filter(key=f'digital-review:{obj.pk}',status='done').exists())
        self.assertEqual(list(BusinessJob.objects.values_list('pk','state','run_requested')),before)
        self.assertEqual(self.client.post(path,{'action':'approve'}).status_code,400)
    def test_owner_permissions_and_corrupt_artifact(self):
        obj,_=propose('inspection-log')
        path=reverse('business_digital_action',args=[obj.pk])
        self.assertEqual(self.client.post(path,{'action':'build'}).status_code,302)
        obj.refresh_from_db();self.assertEqual(obj.state,'review')
        download=reverse('business_digital_download',args=[obj.pk])
        public=Client()
        self.assertEqual(public.get(download).status_code,302)
        staff=get_user_model().objects.create_user('staff',is_staff=True)
        public.force_login(staff)
        self.assertEqual(public.get(download).status_code,302)
        self.assertEqual(public.post(path,{'action':'approve'}).status_code,302)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post(path,{'action':'reject'}).status_code,403)
        obj.artifact=b'bad';obj.save(update_fields=['artifact'])
        self.assertEqual(self.client.get(download).status_code,404)
        self.client.post(path,{'action':'approve','price':6600,'note':'Verified calculation and printing','tested':'yes','rights':'yes','price_confirmed':'yes'})
        obj.refresh_from_db();self.assertEqual(obj.state,'review')
