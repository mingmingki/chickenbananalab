from unittest.mock import patch
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from core import business_community_outreach as o
from core.business_company_models import BusinessWorkItem
from core.models import BusinessJob
from core.business_flow_models import BusinessPolicy

class OutreachRulesTests(SimpleTestCase):
    def test_allowlist_and_availability(self):
        with self.assertRaises(ValueError):
            o.fetch_public("https://example.test")
        self.assertTrue(o.pc_available(b"<p>Free PDF SS ZIP Windows Apple Silicon Mac</p>"))
        self.assertFalse(o.pc_available(b"<p>PDF SS ZIP Windows Mac</p>"))

    def test_seller_validation(self):
        self.assertIsNone(o.education_metadata(o.HANGUL,b'{"results":[{"trackId":6851550390,"trackName":"ABCHICKEND Hangul","sellerName":"Other"}]}'))
        self.assertEqual(o.education_metadata(o.HANGUL,b'{"results":[{"trackId":6851550390,"trackName":"ABCHICKEND Hangul","sellerName":"Minki Park"}]}')["name"],"ABCHICKEND Hangul")

class OutreachDailyTests(TestCase):
    def setUp(self):
        p=patch('core.business_outreach_coverage.scan_country_coverage',return_value={})
        p.start()
        self.addCleanup(p.stop)

    def test_no_writes_or_network_when_paused(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="paused")
        with patch.object(o,"fetch_public") as fetch:
            self.assertTrue(o.scan_outreach()["paused"])
            fetch.assert_not_called()

    def test_daily_unique_and_truthful_outcomes(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="active")
        BusinessPolicy.objects.filter(pk=1).update(halted=False)
        def fake(url):
            if url == o.PC:
                return b"<p>Free PDF SS ZIP Windows Mac</p>"
            for _,_,_,source,markers,_ in o.CHANNELS:
                if url==source:
                    return ("<p>"+" ".join(markers)+"</p>").encode()
            raise OSError("unknown")
        with patch.object(o,"fetch_public",side_effect=fake) as fetch:
            out=o.scan_outreach()
            self.assertGreater(out["new"],0)
            self.assertLessEqual(out["new"],o.MAX_NEW)
            self.assertEqual(out["spend_krw"],0)
            previous=fetch.call_count
            self.assertTrue(o.scan_outreach()["already_scanned"])
            self.assertEqual(fetch.call_count,previous)
        history=BusinessWorkItem.objects.get(key="community-outreach:devmode")
        self.assertEqual(history.status,"blocked")
        self.assertFalse(history.payload["actual_publication"])
        draft=BusinessWorkItem.objects.get(key="community-outreach:yugatech")
        self.assertEqual(draft.payload["outreach_state"],"draft")
        self.assertEqual(draft.status,"review")
        self.assertTrue(draft.payload["approval_required"])
        self.assertFalse(draft.payload["actual_publication"])

class OutreachScaleTests(TestCase):
    def setUp(self):
        p=patch('core.business_outreach_coverage.scan_country_coverage',return_value={})
        p.start()
        self.addCleanup(p.stop)
        BusinessJob.objects.filter(key="agent_distribution").update(state="active")
        BusinessPolicy.objects.filter(pk=1).update(halted=False)

    def test_ios_owner_and_country(self):
        data = b'{"results":[{"trackId":6846139109,"trackName":"ABCHICKEND Calculator","sellerName":"Minki Park"}]}'
        self.assertEqual(o.ios_metadata(o.CALC,data)["country"],"us")
        self.assertIsNone(o.ios_metadata(o.CAM_MY,data))
        self.assertIsNone(o.ios_metadata(o.CALC,data.replace(b"Minki Park",b"Someone else")))

    def test_v2_news_and_app_validation(self):
        keys={"softonic","appsafari","businesstech_ng"}
        def fake(url):
            if url==o.PC:
                return b"Free PDF SS ZIP Windows Mac"
            if url==o.CALC:
                return b'{"results":[{"trackId":6846139109,"trackName":"ABCHICKEND Calculator","sellerName":"Minki Park"}]}'
            for key,_,_,source,markers,_ in o.CHANNELS:
                if key in keys and url==source:
                    return (" ".join(markers)).encode()
            raise OSError("unavailable")
        with patch.object(o,"fetch_public",side_effect=fake):
            result=o.scan_outreach()
        self.assertEqual(result["new"],3)
        self.assertEqual(result["external_writes"],0)
        self.assertEqual(BusinessWorkItem.objects.get(key="community-outreach:businesstech_ng").payload["outreach_state"],"rule_review")
        self.assertEqual(BusinessWorkItem.objects.get(key="community-outreach:appsafari").payload["products"][0]["country"],"us")

    def test_prior_scan_daily_cap(self):
        day=timezone.localdate().isoformat()
        BusinessWorkItem.objects.create(key="community-outreach:scan:"+day,kind="outreach_scan",role="agent_distribution",
                                        title="previous",status="done",payload={"new":o.MAX_NEW})
        with patch.object(o,"fetch_public") as fetch:
            result=o.scan_outreach()
        self.assertEqual(result["new"],0)
        fetch.assert_not_called()

class RegionalDeskTests(TestCase):
    def setUp(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="active")
        BusinessPolicy.objects.filter(pk=1).update(halted=False)

    def test_classification(self):
        self.assertEqual(o.regional_desk("북아프리카"),"north_africa")
        self.assertEqual(o.regional_desk("인도네시아"),"southeast_asia")
        self.assertEqual(o.regional_desk("말레이시아·전세계"),"southeast_asia")
        self.assertEqual(o.regional_desk("전세계·macOS"),"global")
        self.assertEqual(o.regional_desk("케냐·아프리카"),"sub_saharan")
        self.assertEqual(o.regional_desk("일본"),"east_asia")
        self.assertEqual(o.regional_desk("유럽"),"europe")

    def test_durable_regional_totals_and_no_publish(self):
        BusinessWorkItem.objects.create(key="sample:regional",role="agent_distribution",
            kind="community_outreach",title="Sample",status="review",
            payload={"region":"모로코","outreach_state":"draft","actual_publication":False})
        result=o.sync_regional_desks()
        self.assertEqual(result["north_africa"]["channels"],1)
        self.assertEqual(result["north_africa"]["published_verified"],0)
        self.assertEqual(BusinessWorkItem.objects.filter(kind="outreach_team").count(),11)
        o.sync_regional_desks()
        self.assertEqual(BusinessWorkItem.objects.filter(kind="outreach_team").count(),11)
        self.assertEqual(BusinessWorkItem.objects.get(key="sample:regional").payload["regional_desk"],"north_africa")

class CountryCoverageTests(TestCase):
    def setUp(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="active")
        BusinessPolicy.objects.filter(pk=1).update(halted=False)

    def test_country_reference_and_rotation(self):
        from core import business_outreach_coverage as c
        self.assertEqual(len(c.COUNTRIES),175)
        self.assertEqual(set(d for _,d in c.COUNTRIES.values()),set(c.DESK_ORDER))
        rows={code:c.blank_country(code) for code in c.COUNTRIES}
        for day in range(7):
            picks=c.choose_countries(rows,"last_focus_assigned",25)
            self.assertEqual(len(picks),25)
            self.assertTrue(all(not rows[x]["last_focus_assigned"] for x in picks))
            for code in picks:
                rows[code]["last_focus_assigned"]=str(day+1)
        self.assertTrue(all(row["last_focus_assigned"] for row in rows.values()))
        self.assertNotIn("CN",c.choose_countries(rows,"last_lookup_attempt",175,mobile=True))

    def test_listing_validation(self):
        import json
        from core import business_outreach_coverage as c
        data={"resultCount":1,"results":[{"trackId":6846139109,"trackName":"ABCHICKEND Calculator Pro",
              "sellerName":"MINKI PARK","trackViewUrl":"https://apps.apple.com/ph/app/calculator/id6846139109","price":0,"currency":"PHP"}]}
        result=c.parse_lookup("PH",json.dumps(data).encode())
        self.assertEqual(result["6846139109"]["state"],"listed")
        self.assertEqual(result["6850429385"]["state"],"not_returned")
        self.assertEqual(c.parse_lookup("KE",json.dumps(data).encode())["6846139109"]["state"],"unverified")
        with self.assertRaises(ValueError):
            c.lookup_url("CN")
        with self.assertRaises(ValueError):
            c.lookup_url("https://example.com")

    def test_durable_daily_scan(self):
        from core import business_outreach_coverage as c
        with patch.object(c,"fetch_storefront",return_value=b'{"resultCount":0,"results":[]}') as fetch:
            result=c.scan_country_coverage()
            self.assertEqual(result["lookup_success"],15)
            self.assertEqual(result["listed_app_market_pairs"],0)
            self.assertEqual(result["with_channel_evidence"],0)
            self.assertEqual(len(result["research_focus"]),25)
            self.assertEqual(fetch.call_count,15)
            self.assertTrue(c.scan_country_coverage()["already_scanned"])
            self.assertEqual(fetch.call_count,15)
        payload=BusinessWorkItem.objects.get(key=c.COVERAGE_KEY).payload
        self.assertEqual(len(payload["countries"]),175)
        self.assertEqual(payload["countries"]["CN"]["lookup_state"],"policy_hold")
        self.assertEqual(payload["summary"]["external_writes"],0)

    def test_halted_no_scan(self):
        from core import business_outreach_coverage as c
        BusinessJob.objects.filter(key="agent_distribution").update(state="paused")
        with patch.object(c,"fetch_storefront") as fetch:
            self.assertTrue(c.scan_country_coverage()["paused"])
            fetch.assert_not_called()
        self.assertFalse(BusinessWorkItem.objects.filter(key=c.COVERAGE_KEY).exists())

class EnglishBrandValidationTests(SimpleTestCase):
    def test_renamed_english_app_still_requires_identity(self):
        import json
        from core import business_outreach_coverage as c
        record={"trackId":6852311258,"trackName":"ABCD English: ABC & Phonics","sellerName":"MINKI PARK",
                "trackViewUrl":"https://apps.apple.com/kr/app/abcd-english-abc-phonics/id6852311258?uo=4",
                "bundleId":"com.abchickend.english"}
        data=json.dumps({"resultCount":1,"results":[record]}).encode()
        self.assertEqual(c.parse_lookup("KR",data)["6852311258"]["state"],"listed")
        self.assertEqual(o.education_metadata(o.ENGLISH,data)["name"],"ABCD English: ABC & Phonics")
        bad=data.replace(b"com.abchickend.english",b"com.other.english")
        self.assertEqual(c.parse_lookup("KR",bad)["6852311258"]["state"],"unverified")
        self.assertIsNone(o.education_metadata(o.ENGLISH,bad))
        self.assertEqual(c.parse_lookup("PH",data)["6852311258"]["state"],"unverified")
