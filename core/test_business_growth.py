from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from .business_growth import review_due, outcome
from .business_growth_models import BusinessGrowthExperiment, BusinessGrowthObservation
from .business_flow_models import BusinessProject
from .business_company_models import BusinessWorkItem
from .models import BusinessJob

class GrowthTests(TestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_superuser('growthowner','owner@example.com','test')
        self.client.force_login(self.user)
        self.project=BusinessProject.objects.create(name='Released',stage='released',facts='Confirmed feature',store_url='https://apps.apple.com/test')
        self.data=dict(project=self.project.pk,channel='store',metric='downloads',title='English launch',hypothesis='Improve relevant metadata',source_url='https://example.com/research',target=10,days=7)
    def create(self):
        self.assertEqual(self.client.post(reverse('business_growth_create'), self.data).status_code,302)
        return BusinessGrowthExperiment.objects.get()
    def act(self, exp, action, **extra):
        return self.client.post(reverse('business_growth_action',args=[exp.pk]),dict(action=action,**extra))
    def test_draft_and_pause_unchanged(self):
        before=list(BusinessJob.objects.values_list('pk','state','run_requested'))
        e=self.create()
        self.assertEqual(e.state,'draft')
        self.assertFalse(outcome(e)['known'])
        self.assertEqual(self.act(e,'start').status_code,302)
        self.assertEqual(list(BusinessJob.objects.values_list('pk','state','run_requested')),before)
        self.assertEqual(self.client.get(reverse('business_growth')).status_code,200)
    def test_unreleased_and_duplicate(self):
        p=BusinessProject.objects.create(name='Unreleased BIM',stage='build',facts='Draft',page_url='https://example.com/bim')
        self.client.post(reverse('business_growth_create'),dict(self.data,project=p.pk))
        self.assertEqual(BusinessGrowthExperiment.objects.count(),0)
        e=self.create()
        self.client.post(reverse('business_growth_create'),self.data)
        self.assertEqual(BusinessGrowthExperiment.objects.count(),1)
        self.project.stage='build';self.project.save()
        self.assertEqual(self.act(e,'start').status_code,400)
    def test_observation_evidence_and_review(self):
        e=self.create()
        self.act(e,'start')
        today=timezone.localdate().isoformat()
        self.act(e,'observe',value=0,observed_on=today,evidence='Official App Store report')
        self.act(e,'observe',value=100,observed_on=today,evidence='Duplicate same day')
        self.assertEqual(BusinessGrowthObservation.objects.count(),1)
        self.assertEqual(outcome(e)['value'],0)
        self.assertFalse(outcome(e)['met'])
        self.assertEqual(self.act(e,'complete').status_code,400)
        self.assertEqual(review_due(timezone.now()+timedelta(days=8)),1)
        self.assertEqual(review_due(timezone.now()+timedelta(days=8)),0)
        self.assertTrue(BusinessWorkItem.objects.filter(key=f'growth-review:{e.pk}').exists())
        e.refresh_from_db();self.assertEqual(e.state,'review')
        BusinessGrowthExperiment.objects.filter(pk=e.pk).update(review_at=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.act(e,'complete').status_code,302)
        e.refresh_from_db();self.assertEqual(e.state,'completed')
    def test_invalid_and_roles(self):
        e=self.create()
        self.act(e,'start')
        self.act(e,'observe',value=5,observed_on=timezone.localdate()+timedelta(days=1),evidence='Not an actual report')
        self.assertFalse(BusinessGrowthObservation.objects.exists())
        self.client.logout()
        self.assertEqual(self.client.get(reverse('business_growth')).status_code,302)
        self.client.force_login(get_user_model().objects.create_user('staff',is_staff=True))
        self.assertEqual(self.client.get(reverse('business_growth')).status_code,302)
        self.assertEqual(self.act(e,'stop').status_code,302)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('business_growth_action',args=[e.pk])).status_code,405)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.user)
        self.assertEqual(csrf.post(reverse('business_growth_action',args=[e.pk]),{'action':'stop'}).status_code,403)

    def test_verified_candidate_draft_is_bounded_and_idempotent(self):
        from .business_growth import prepare_candidates
        self.project.store_url='https://apps.apple.com/us/app/id123456789'
        self.project.save()
        work=BusinessWorkItem.objects.create(key='global-growth:test:softonic',role='agent_distribution',kind='global_promo',title='Test — Softonic',source_url='https://developers.softonic.com/publish-ios-app/',status='review',payload={'project_id':self.project.pk,'app_store_url':self.project.store_url,'approval_required':True,'paid':False})
        self.assertEqual(prepare_candidates(),1)
        self.assertEqual(prepare_candidates(),0)
        self.assertEqual(BusinessGrowthExperiment.objects.get(source_work=work).state,'draft')
        work.refresh_from_db();self.assertEqual(work.status,'review')
