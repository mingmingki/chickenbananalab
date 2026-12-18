from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from .business_growth import finance_signals, outcome, record_click, recommendation, review_due
from .business_growth_models import BusinessGrowthExperiment, BusinessGrowthLink, BusinessGrowthClickDay, BusinessGrowthObservation
from .business_flow_models import BusinessProject, BusinessPolicy
from .business_company_models import BusinessFinanceRecord, BusinessWorkItem
from .business_connection_models import BusinessRevenueDaily
from .models import BusinessJob

class GrowthTrackingTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser('tracker','owner@example.com','test-only')
        self.client.force_login(self.owner)
        self.product=BusinessProject.objects.create(name='Calculator',kind='ios',stage='released',facts='Scientific calculator',store_url='https://apps.apple.com/us/app/calculator/id123456789')
        self.exp=BusinessGrowthExperiment.objects.create(project=self.product,channel='community',metric='clicks',title='English community outreach',hypothesis='Measure direct link',target=2,days=7,source_url='https://example.com/research')
        self.action=reverse('business_growth_action',args=[self.exp.pk])
        self.visitor=Client()
        self.ua={'HTTP_USER_AGENT':'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) AppleWebKit/605.1.15 Safari/604.1'}

    def start(self):
        before=list(BusinessJob.objects.values_list('pk','state','run_requested'))
        self.assertEqual(self.client.post(self.action,{'action':'start'}).status_code,302)
        self.assertEqual(list(BusinessJob.objects.values_list('pk','state','run_requested')),before)
        self.exp.refresh_from_db()
        self.link=BusinessGrowthLink.objects.get(experiment=self.exp)
        self.url=reverse('business_growth_go',args=[self.link.token])

    def test_live_count_and_real_destination(self):
        self.assertFalse(BusinessGrowthLink.objects.exists())
        self.start()
        self.assertEqual(self.link.clicks,0)
        self.assertTrue(outcome(self.exp)['known'])
        self.assertContains(self.client.get(reverse('business_growth')),self.url)
        r=self.visitor.get(self.url,**self.ua)
        self.assertEqual(r.status_code,302)
        self.assertEqual(r['Location'],'https://apps.apple.com/app/id123456789')
        self.assertEqual(r['X-Robots-Tag'],'noindex, nofollow')
        self.assertEqual(r['Referrer-Policy'],'no-referrer')
        self.assertIn('no-store',r['Cache-Control'])
        self.visitor.get(self.url+'?url=https://evil.example',**self.ua)
        self.link.refresh_from_db()
        self.assertEqual(self.link.clicks,2)
        self.assertEqual(BusinessGrowthClickDay.objects.get(link=self.link).clicks,2)
        self.exp=BusinessGrowthExperiment.objects.get(pk=self.exp.pk)
        self.assertTrue(outcome(self.exp)['met'])
        self.assertContains(self.client.get(reverse('business_growth')),'전용 링크의 기록된 요청')

    def test_bots_preview_and_owner_not_counted(self):
        self.start()
        self.client.get(self.url,**self.ua)
        self.visitor.head(self.url,**self.ua)
        self.visitor.get(self.url,HTTP_USER_AGENT='Googlebot')
        self.visitor.get(self.url,HTTP_USER_AGENT='facebookexternalhit/1.1')
        self.visitor.get(self.url,HTTP_SEC_PURPOSE='prefetch',**self.ua)
        self.visitor.get(self.url)
        self.link.refresh_from_db()
        self.assertEqual(self.link.clicks,0)
        self.assertFalse(BusinessGrowthClickDay.objects.exists())
        self.assertEqual(self.visitor.post(self.url,{'x':'1'}).status_code,405)

    def test_expiry_and_stop_prevent_count(self):
        self.start()
        self.assertFalse(record_click(self.link,now=self.exp.started_at-timedelta(seconds=1)))
        self.assertFalse(record_click(self.link,now=self.exp.review_at))
        BusinessGrowthExperiment.objects.filter(pk=self.exp.pk).update(review_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.visitor.get(self.url,**self.ua).status_code,302)
        self.link.refresh_from_db()
        self.assertEqual(self.link.clicks,0)
        self.assertEqual(review_due(),1)
        self.exp.refresh_from_db()
        self.assertEqual(self.exp.state,'review')
        self.assertIn('측정값 0',BusinessWorkItem.objects.get(key=f'growth-review:{self.exp.pk}').detail)
        self.assertEqual(self.client.post(self.action,{'action':'complete'}).status_code,302)
        self.exp.refresh_from_db()
        self.assertEqual(self.exp.state,'completed')
        self.visitor.get(self.url,**self.ua)
        self.link.refresh_from_db()
        self.assertEqual(self.link.clicks,0)

    def test_destination_changed_or_unreleased_fail(self):
        self.start()
        self.product.store_url='https://apps.apple.com/app/id987654321'
        self.product.save()
        self.assertEqual(self.visitor.get(self.url,**self.ua).status_code,404)
        self.product.store_url='https://apps.apple.com/app/id123456789'
        self.product.stage='build';self.product.save()
        self.assertEqual(self.visitor.get(self.url,**self.ua).status_code,404)
        self.link.refresh_from_db();self.assertEqual(self.link.clicks,0)

    def test_manual_measurement_not_mixed(self):
        self.start()
        r=self.client.post(self.action,{'action':'observe','value':500,'observed_on':timezone.localdate(),'evidence':'Claimed screenshot'})
        self.assertEqual(r.status_code,400)
        self.assertFalse(BusinessGrowthObservation.objects.exists())
        self.exp.refresh_from_db();self.assertEqual(outcome(self.exp)['value'],0)
        self.client.post(self.action,{'action':'stop'})
        self.visitor.get(self.url,**self.ua)
        self.link.refresh_from_db();self.assertEqual(self.link.clicks,0)

    def test_noncanonical_url_does_not_create_redirect(self):
        self.product.store_url='https://evil.example/app/id123456789'
        self.product.save()
        self.assertEqual(self.client.post(self.action,{'action':'start'}).status_code,302)
        self.assertFalse(BusinessGrowthLink.objects.exists())
        self.exp.refresh_from_db();self.assertFalse(outcome(self.exp)['known'])

    def test_finance_signals_separate_ledgers_and_reports(self):
        today=timezone.localdate()
        def ledger(provider,kind,currency,amount,status,ref):
            return BusinessFinanceRecord.objects.create(provider=provider,kind=kind,currency=currency,amount=Decimal(amount),date=today,status=status,reference=ref,description='test evidence')
        ledger('apple','revenue','USD','12.00','confirmed','actual1')
        ledger('admob','revenue','USD','5.00','estimated','estimate1')
        ledger('openai','cost','USD','3.00','confirmed','cost1')
        ledger('coupang','revenue','KRW','1000','confirmed','actual2')
        BusinessRevenueDaily.objects.create(provider='admob',account_digest='x'*64,day=today,currency='USD',amount=Decimal('6.75'))
        info=finance_signals()
        app=next(r for r in info['rows'] if r['label']=='앱 판매·앱 광고' and r['currency']=='USD')
        self.assertEqual(app['confirmed'],Decimal('12'))
        self.assertEqual(app['estimated'],Decimal('6.75'))
        usd=next(r for r in info['totals'] if r['currency']=='USD')
        krw=next(r for r in info['totals'] if r['currency']=='KRW')
        self.assertEqual(usd['net'],Decimal('9'))
        self.assertIsNone(krw['net'])
        self.assertContains(self.client.get(reverse('business_growth')),'공급사 예상/발생액')

    def test_owned_draft_from_verified_candidate_safe_and_one_time(self):
        from .business_growth import prepare_owned_drafts
        self.product.page_url='https://www.abchickend.com/apps/calculator/'
        self.product.save()
        BusinessWorkItem.objects.create(key='global-growth:calculator:softonic',role='agent_distribution',
           kind='global_promo',title='Verified',source_url='https://developers.softonic.com/publish-ios-app/',status='review',
           payload={'project_id':self.product.pk,'app_store_url':self.product.store_url,'approval_required':True,'paid':False})
        before=list(BusinessJob.objects.values_list('pk','state','run_requested'))
        self.assertEqual(prepare_owned_drafts(max_new=0),0)
        self.assertEqual(prepare_owned_drafts(),1)
        self.assertEqual(prepare_owned_drafts(),0)
        self.assertEqual(list(BusinessJob.objects.values_list('pk','state','run_requested')),before)
        draft=BusinessGrowthExperiment.objects.get(project=self.product,channel='website')
        self.assertEqual(draft.state,'draft')
        self.assertEqual(draft.metric,'clicks')
        self.assertFalse(BusinessGrowthLink.objects.exists())
        draft.state='stopped';draft.save()
        self.assertEqual(prepare_owned_drafts(),0)
