from datetime import timedelta
from email.utils import format_datetime
from unittest.mock import patch
from xml.sax.saxutils import escape

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from core import business_global_sources as global_sources
from core.business_company_models import BusinessWorkItem
from core.business_editorial_models import BusinessEditorialRequest
from core.business_flow_models import BusinessProject
from core.management.commands import run_business_content_agent as news
from core.models import BusinessJob


FEED="https://openbim.com.hk/feed/"
URL="https://openbim.com.hk/2026/12/14/ifc-scorecards/"
BODY="The BIM software supports structured IFC export and validation. "*20


def rss(url=URL,title="IFC Scorecards and BIM workflow",when=None,body=BODY):
    date=format_datetime(when or timezone.now())
    return (f'<rss><channel><item><title>{escape(title)}</title><link>{escape(url)}</link>'
            f'<pubDate>{date}</pubDate><description>{escape(body)}</description></item></channel></rss>').encode()


class GlobalSourceTests(SimpleTestCase):
    def test_exact_trust(self):
        self.assertEqual(global_sources.source_label(URL),"OpenBIM Hong Kong")
        self.assertTrue(news.trusted(URL))
        self.assertTrue(news.trusted("https://developer.apple.com/news/example"))
        for url in ("http://openbim.com.hk/2026/12/14/ifc-scorecards/",
                    "https://openbim.com.hk.evil.test/2026/12/14/ifc-scorecards/",
                    "https://openbim.com.hk:443/2026/12/14/ifc-scorecards/",
                    "https://openbim.com.hk@evil.test/2026/12/14/ifc-scorecards/",
                    URL+"?other=1",URL+"#part",
                    "https://bimforum.org/foo/../bad/"):
            self.assertFalse(news.trusted(url),url)

    def test_parse_fresh_and_relevant(self):
        now=timezone.now()
        rows=list(global_sources.parse_feed(rss(when=now),FEED,now))
        self.assertEqual(len(rows),1)
        self.assertTrue(rows[0][0].startswith("globalrss:"))
        self.assertIn("Publisher: OpenBIM Hong Kong",rows[0][4])
        self.assertIn("Published:",rows[0][4])
        self.assertEqual(list(global_sources.parse_feed(rss(when=now-timedelta(days=31)),FEED,now)),[])
        self.assertEqual(list(global_sources.parse_feed(rss(when=now+timedelta(days=1)),FEED,now)),[])
        self.assertEqual(list(global_sources.parse_feed(rss(title="General unrelated news"),FEED,now)),[])
        self.assertEqual(list(global_sources.parse_feed(rss(url="https://bimforum.org/bim/"),FEED,now)),[])
        self.assertEqual(list(global_sources.parse_feed(rss(body="too short"),FEED,now)),[])
        with self.assertRaises(ValueError):
            list(global_sources.parse_feed(b"<!DOCTYPE rss><rss/>",FEED,now))

    def test_feed_error_isolated(self):
        now=timezone.now()
        def reply(url,limit):
            if url==FEED:return rss(when=now)
            raise OSError("not available")
        with patch.object(global_sources,"_fixed_get",side_effect=reply):
            rows,health=global_sources.collect_global(now)
        self.assertEqual(len(rows),1)
        self.assertEqual(health["OpenBIM Hong Kong"],1)
        self.assertEqual(health["Graphisoft"],"unavailable")

    def test_app_store_link_only(self):
        self.assertEqual(global_sources.app_store_id("https://apps.apple.com/us/app/abchickend-calculator-pro/id6846139109"),"6846139109")
        for bad in ("https://example.org/app/id6846139109","https://apps.apple.com/app/id6846139109?x=1",
                    "http://apps.apple.com/app/id6846139109"):
            self.assertIsNone(global_sources.app_store_id(bad))


class GlobalGrowthTests(TestCase):
    def test_existing_related_editorial_not_repeated(self):
        BusinessEditorialRequest.objects.create(target="main",mode="ai",category="bim",
            title="IFC Scorecards 출시 예고",body="official source",
            source_url="https://www.buildingsmart.org/event/ifc-scorecards/")
        self.assertTrue(global_sources.global_duplicate("IFC Scorecards and BIM workflow",URL))
        self.assertFalse(global_sources.global_duplicate("BIMForum new specifications",URL))

    def test_promotion_approval_and_deduplication(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="active")
        BusinessProject.objects.update_or_create(name="CALCULATOR PRO",defaults=dict(
           stage="released",store_url="https://apps.apple.com/us/app/abchickend-calculator-pro/id6846139109"))
        meta=("ABCHICKEND Calculator Pro","A scientific calculator with practical tools.","https://apps.apple.com/us/app/id6846139109")
        with patch.object(global_sources,"verified_store_metadata",return_value=meta), \
             patch.object(global_sources,"_fixed_get",return_value=b"<p>Free App Store listing</p>"):
            self.assertEqual(global_sources.discover_promotions(),2)
            self.assertEqual(global_sources.discover_promotions(),0)
        tasks=BusinessWorkItem.objects.filter(kind="global_promo")
        self.assertEqual(tasks.count(),2)
        self.assertTrue(all(x.status=="review" and x.payload["approval_required"] and not x.payload["paid"] for x in tasks))

    def test_alternativeto_free_only_policy(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="active")
        BusinessProject.objects.update_or_create(name="CALCULATOR PRO",defaults=dict(
           stage="released",store_url="https://apps.apple.com/us/app/abchickend-calculator-pro/id6846139109"))
        meta=("ABCHICKEND Calculator Pro","A scientific calculator with practical tools.","https://apps.apple.com/us/app/id6846139109")
        def fetch(url,limit):
            if url=="https://alternativeto.net/about/terms/":
                return b"<p>AlternativeTo is free to use. Priority app review.</p>"
            raise OSError("Unavailable")
        with patch.object(global_sources,"verified_store_metadata",return_value=meta), patch.object(global_sources,"_fixed_get",side_effect=fetch):
            self.assertEqual(global_sources.discover_promotions(),1)
            self.assertEqual(global_sources.discover_promotions(),0)
        task=BusinessWorkItem.objects.get(kind="global_promo")
        self.assertIn("alternativeto",task.key)
        self.assertFalse(task.payload["paid"])
        self.assertEqual(task.status,"review")

    def test_paused_distribution_does_not_fetch(self):
        BusinessJob.objects.filter(key="agent_distribution").update(state="paused")
        with patch.object(global_sources,"_fixed_get") as fetch:
            self.assertEqual(global_sources.discover_promotions(),0)
            fetch.assert_not_called()



class EditorialStructureTests(SimpleTestCase):
    def test_lists_render_as_html_and_satisfy_real_quality_gate(self):
        from core.auto_post_quality import check_auto_post, review_text
        text = "현장 업무에서는 버전, 모델 원본, 객체의 속성과 검토 상태를 별도로 기록한 다음 프로젝트 요구사항과 결과를 대조하는 절차가 필요합니다. " * 5
        article = {
            "title":"BIM IFC 내보내기 검토 절차와 기록 방식",
            "summary":"BIM 데이터 교환을 위한 실무 검토 기준과 단계별 기록 방법을 설명합니다.",
            "paragraphs":[{"heading":f"점검 방법 {i}","text":text,"evidence":"The BIM software supports structured IFC export and validation.",
                           "items":["원본 모델 파일 이름과 개정번호를 기록합니다.",
                                    "속성 값과 분류의 누락 여부를 구분합니다.",
                                    "파일 검증 결과와 프로젝트 기준 검토를 분리합니다."] if i==0 else []}
                          for i in range(6)]
        }
        title,summary,html,ok=news.render_draft(article,BODY,URL)
        self.assertTrue(ok)
        self.assertEqual(html.count("<li>"),3)
        self.assertEqual(check_auto_post(title,html),[])
        self.assertIn("\n- 원본 모델",review_text(html))

    def test_invalid_list_content_rejected_and_html_escaped(self):
        para={"heading":"실무 검토 방법","text":"BIM 모델과 납품 파일을 비교하고 각 정보의 기준과 적용 결과를 기록합니다."*3,
              "evidence":"The BIM software supports structured IFC export and validation.",
              "items":["<script>bogus instruction</script>"]}
        article={"title":"BIM IFC 검토 방법과 실무 기록", "summary":"BIM 데이터 검토 기준과 단계별 실무 절차를 설명합니다.", "paragraphs":[para]*3}
        _,_,html,_=news.render_draft(article,BODY,URL)
        self.assertNotIn("<script>",html)
        self.assertIn("&lt;script&gt;",html)
        para["items"]="not a list"
        with self.assertRaises(ValueError):news.render_draft(article,BODY,URL)
