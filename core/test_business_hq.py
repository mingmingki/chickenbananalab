"""7~9차: 글로벌 시장조사, 100점 평가, MVP 기획·개발관리, 글로벌 마케팅. 네트워크 없이 고정 응답으로 검사."""
import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import business_marketing as marketing
from . import business_opportunity as opp
from . import business_planner as planner
from . import business_research as research
from .business_cases import CASES, app_store_ids
from .business_flow_models import BusinessProject
from .business_hq_models import (BusinessCampaign, BusinessMarketSignal, BusinessOpportunity, BusinessProductPlan,
                                 BusinessResearchRun)
from .models import BusinessJob

NOW = timezone.now()


def hn_payload(titles, total=None):
    return json.dumps({"nbHits": total if total is not None else len(titles), "hits": [
        {"objectID": str(1000 + i), "title": t, "points": 5 + i, "num_comments": i, "created_at": "2026-12-01T10:00:00Z"}
        for i, t in enumerate(titles)]}).encode()


def appstore_payload(counts):
    return json.dumps({"resultCount": len(counts), "results": [
        {"kind": "software", "trackId": 100000 + i, "trackName": f"App {i}", "price": 0.0, "formattedPrice": "Free",
         "averageUserRating": 4.5, "userRatingCount": c, "primaryGenreName": "Productivity", "sellerName": "Seller"}
        for i, c in enumerate(counts)]}).encode()


GITHUB = json.dumps({"total_count": 2, "items": [
    {"id": 1, "full_name": "octo/tool", "html_url": "https://github.com/octo/tool", "stargazers_count": 1200,
     "language": "Python", "created_at": "2026-12-10T00:00:00Z", "description": "<b>Fast</b> tool", "topics": ["cli"]},
    {"id": 2, "full_name": "bad/repo", "html_url": "https://evil.example/bad/repo"}]}).encode()

PH = b"""<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>tag:www.producthunt.com,2005:Post/123</id><published>2026-12-18T10:00:00-08:00</published>
<link rel="alternate" type="text/html" href="https://www.producthunt.com/products/invoicely"/><title>Invoicely</title>
<content type="html">&lt;p&gt;Invoice maker for freelancers&lt;/p&gt;</content></entry>
<entry><id>tag:x</id><link rel="alternate" href="https://evil.example/x"/><title>Bad</title></entry></feed>"""


class ResearchParsingTests(TestCase):
    def test_parsers_keep_only_validated_rows(self):
        rows, total = research.parse_hn(hn_payload(["Ask HN: I wish there was a better invoice maker"], total=64))
        self.assertEqual((len(rows), total), (1, 64))
        self.assertEqual(rows[0]["url"], "https://news.ycombinator.com/item?id=1000")
        rows, _ = research.parse_github(GITHUB)
        self.assertEqual([r["external_id"] for r in rows], ["1"])
        self.assertEqual(rows[0]["title"], "octo/tool — Fast tool")
        rows, _ = research.parse_producthunt(PH)
        self.assertEqual(len(rows), 1)
        self.assertIn("Invoice maker", rows[0]["title"])
        rows, _ = research.parse_appstore(appstore_payload([10, 20]))
        self.assertEqual(rows[1]["metrics"]["rating_count"], 20)
        self.assertEqual(rows[0]["url"], "https://apps.apple.com/us/app/id100000")

    def test_format_changes_and_urls_fail_closed(self):
        for parser, raw in ((research.parse_hn, b"{}"), (research.parse_github, b"[]"), (research.parse_appstore, b"nope"),
                            (research.parse_producthunt, b"<rss/>")):
            with self.assertRaises(research.ResearchError):
                parser(raw)
        for url, source in (("https://evil.example/api/v1/search", "hn"), ("http://hn.algolia.com/api/v1/search", "hn"),
                            ("https://api.github.com/repos/x/y", "github")):
            with self.assertRaises(research.ResearchError):
                research.fetch(url, source)

    def test_failed_query_is_recorded_as_unknown_not_zero(self):
        with patch.object(research, "fetch", side_effect=research.ResearchError("NETWORK_UNAVAILABLE")):
            run = research.run_query("hn", "complaint:wish", research.complaint_url("x", NOW), kind="complaint")
        self.assertEqual((run.status, run.error_code, run.items), ("unavailable", "NETWORK_UNAVAILABLE", 0))
        self.assertIsNone(run.total_hits)
        self.assertFalse(BusinessMarketSignal.objects.exists())

    def test_complaints_are_classified_to_opportunities(self):
        opp.seed_library()
        opportunities = list(BusinessOpportunity.objects.all())
        payload = hn_payload(["Ask HN: is there a tool like an invoice maker for freelancers?", "Ask HN: something else entirely"])
        with patch.object(research, "fetch", return_value=payload):
            run = research.run_query("hn", "complaint:tool", research.complaint_url("x", NOW), kind="complaint",
                                     classify_with=opportunities)
        self.assertEqual(run.status, "ok")
        topics = set(BusinessMarketSignal.objects.values_list("topic", flat=True))
        self.assertEqual(topics, {"invoice-quote-kr", ""})

    def test_failed_scheduled_research_is_retried_after_three_hours(self):
        def run(status, trigger, ago):
            started = NOW - ago
            BusinessResearchRun.objects.create(source="appstore", query="competition:x", day=timezone.localdate(started),
                                               trigger=trigger, status=status, started_at=started)
        self.assertFalse(research.recently_done("appstore", "competition:x", 7, NOW))
        run("unavailable", "schedule", timedelta(hours=1))
        self.assertTrue(research.recently_done("appstore", "competition:x", 7, NOW))
        self.assertFalse(research.recently_done("appstore", "competition:x", 7, NOW + timedelta(hours=3)))
        run("ok", "manual", timedelta(days=2))
        self.assertTrue(research.recently_done("appstore", "competition:x", 7, NOW + timedelta(hours=3)))
        self.assertFalse(research.recently_done("appstore", "competition:x", 7, NOW + timedelta(days=6)))

    def test_related_terms_and_reclassify_group_old_rows(self):
        opp.seed_library()
        opportunities = list(BusinessOpportunity.objects.all())
        self.assertEqual(research.classify("Ask HN: Is there a good open-source alternative to Adobe Acrobat?", opportunities),
                         "pdf-offline-toolkit")
        self.assertEqual(research.classify("Ask HN: Translation app for contracts", opportunities), "ai-doc-translate")
        self.assertEqual(research.classify("Ask HN: Alternative to Proton Mail?", opportunities), "")
        # 짧은 연관어(bim)는 단어 전체만 인정한다.
        self.assertEqual(research.classify("Bimodal latency in Go", opportunities), "")
        old = BusinessMarketSignal.objects.create(source="hn", kind="complaint", external_id="1", title="Frustrated with Anki sync",
                                                  url="https://news.ycombinator.com/item?id=1", observed_at=NOW)
        dup = BusinessMarketSignal.objects.create(source="hn", kind="complaint", external_id="2", title="Zapier is too pricey",
                                                  url="https://news.ycombinator.com/item?id=2", observed_at=NOW)
        BusinessMarketSignal.objects.create(source="hn", kind="complaint", external_id="2", topic="smb-automation", title="Zapier is too pricey",
                                            url="https://news.ycombinator.com/item?id=2", observed_at=NOW)
        self.assertEqual(research.reclassify(opportunities, now=NOW), 1)
        old.refresh_from_db()
        self.assertEqual(old.topic, "flashcards-study")
        self.assertFalse(BusinessMarketSignal.objects.filter(pk=dup.pk).exists())

    def test_manual_daily_limit_and_scheduled_scan_needs_active_research(self):
        opp.seed_library()
        with patch.object(research, "fetch", return_value=GITHUB):
            for _ in range(research.MANUAL_DAILY_LIMIT):
                research.manual_scan("github")
            with self.assertRaises(research.ResearchError):
                research.manual_scan("github")
            self.assertEqual(research.scheduled_scan()["research_requests"], 0)
        BusinessJob.objects.filter(key="agent_research").update(state="active")

        def fake(url, source):
            return {"hn": hn_payload(["Ask HN: I wish there was a pdf editor"]), "github": GITHUB, "producthunt": PH,
                    "appstore": appstore_payload([5000, 300]), "lookup": appstore_payload([1])}[source]
        with patch.object(research, "fetch", side_effect=fake):
            first = research.scheduled_scan()
            self.assertEqual(first["research_requests"], research.PER_RUN_REQUESTS)
            second = research.scheduled_scan()
        # 신선한 조사는 건너뛰고 남은 후보로 넘어간다. 같은 요청을 반복하지 않는다.
        queries = list(BusinessResearchRun.objects.filter(trigger="schedule").values_list("query", flat=True))
        self.assertEqual(len(queries), len(set(queries)))
        self.assertGreater(second["research_requests"], 0)


class ScoringTests(TestCase):
    def setUp(self):
        opp.seed_library()
        self.pdf = BusinessOpportunity.objects.get(key="pdf-offline-toolkit")

    def test_without_public_data_scores_are_estimates_and_bounded(self):
        opp.score_all()
        for o in BusinessOpportunity.objects.all():
            self.assertLessEqual(o.total, 100)
            self.assertEqual(set(o.scores), {"difficulty", "cost", "competition", "revenue", "reuse"})
            self.assertEqual(o.scores["competition"]["basis"], "estimate")
            self.assertEqual(o.scores["reuse"]["basis"], "internal")
            self.assertTrue(all(0 <= p["score"] <= 20 for p in o.scores.values()))
            self.assertEqual(o.total, sum(p["score"] for p in o.scores.values()))

    def test_public_data_turns_estimates_into_measurements_with_source_and_date(self):
        research.store("appstore", "competitor", research.parse_appstore(appstore_payload([400000, 300000]))[0], topic=self.pdf.key)
        BusinessResearchRun.objects.create(source="hn", query=f"demand:{self.pdf.key}", day=NOW.date(), trigger="manual",
                                           status="ok", total_hits=800, started_at=NOW)
        opp.score(self.pdf)
        comp, rev = self.pdf.scores["competition"], self.pdf.scores["revenue"]
        self.assertEqual((comp["basis"], comp["score"]), ("data", 4))
        self.assertIn("700,000", comp["note"])
        self.assertTrue(comp["sources"][0]["date"])
        # PDFgear는 무료라 '유료 가격 확인' 근거가 아니다 → 참고 사례 항목은 추정, 나머지는 실측.
        self.assertEqual(rev["basis"], "mixed")
        rows = opp.breakdown(self.pdf)
        self.assertEqual(rows[2]["basis_label"], "실측")

    def test_paid_reference_cases_count_as_verified_revenue_evidence(self):
        self.assertFalse(CASES["pdfgear"]["paid_verified"])
        self.assertTrue(CASES["photoroom"]["paid_verified"])
        self.assertFalse(CASES["keepa"]["paid_verified"])
        photo = BusinessOpportunity.objects.get(key="ai-product-photo")
        opp.score(photo)
        self.assertTrue(any("Photoroom" in s["label"] for s in photo.scores["revenue"]["sources"]))
        self.assertIn("1455009060", app_store_ids())
        self.assertTrue(all(p["text"] for c in CASES.values() for p in c["prices"]))

    def test_reuse_counts_skills_still_to_learn(self):
        opp.score_all()
        takeoff = BusinessOpportunity.objects.get(key="construction-takeoff")
        automation = BusinessOpportunity.objects.get(key="smb-automation")
        self.assertEqual(takeoff.scores["reuse"]["score"], 20)
        self.assertEqual(automation.scores["reuse"]["score"], 13)
        self.assertIn("외부 서비스 연결 커넥터", automation.scores["reuse"]["note"])

    def test_overlap_with_existing_app_is_flagged(self):
        BusinessProject.objects.create(name="PDF PRO", summary="PDF 편집")
        result = opp.overlap(self.pdf)
        self.assertEqual(result["level"], "high")
        self.assertIn("PDF PRO", result["advice"])
        none = opp.overlap(BusinessOpportunity.objects.get(key="form-builder-kr"))
        self.assertEqual(none["level"], "none")

    def test_owner_opportunity_from_complaint_signal(self):
        signal = BusinessMarketSignal.objects.create(source="hn", kind="complaint", external_id="9", title="I wish there was a receipt scanner",
                                                     url="https://news.ycombinator.com/item?id=9", observed_at=NOW)
        o = opp.create_owner_opportunity(title="영수증 정리", customer="1인 사업자", problem="영수증이 쌓인다",
                                         keyword="Receipt Scanner", category="업무 문서", signal=signal)
        signal.refresh_from_db()
        self.assertEqual((o.key, o.origin, signal.topic), ("receipt-scanner", "signal", "receipt-scanner"))
        self.assertGreater(o.total, 0)
        self.assertEqual(o.scores["reuse"]["score"], 0)
        other = opp.create_owner_opportunity(title="영수증 정리 2", customer="1인 사업자", problem="영수증", keyword="receipt app",
                                             category="", skills=["ios", "gpt", "rocket", "ios"])
        self.assertEqual(other.skills, ["ios", "gpt"])
        self.assertEqual(other.scores["reuse"]["score"], 20)
        with self.assertRaises(ValueError):
            opp.create_owner_opportunity(title="x", customer="y", problem="z", keyword="<script>", category="")


class PlannerTests(TestCase):
    def setUp(self):
        opp.seed_library()
        self.o = BusinessOpportunity.objects.get(key="flashcards-study")
        self.user = get_user_model().objects.create_superuser("owner-plan", password="x")

    def test_plan_has_spec_free_paid_screens_and_safe_prompts(self):
        plan = planner.create_plan(self.o)
        self.o.refresh_from_db()
        self.assertEqual((plan.version, self.o.status), (1, "planned"))
        tiers = {f["tier"] for f in plan.spec["features"]}
        self.assertEqual(tiers, {"free", "paid"})
        self.assertGreaterEqual(len(plan.spec["screens"]), 4)
        for prompt in (plan.prompt_claude, plan.prompt_codex):
            self.assertIn("feature/flashcards-study-mvp", prompt)
        self.assertIn("실제 결제", plan.prompt_claude)
        self.assertIn("No real payments", plan.prompt_codex)
        self.assertEqual(planner.create_plan(self.o).version, 2)

    def test_approval_links_app_board_and_progress(self):
        plan = planner.create_plan(self.o)
        self.assertEqual(planner.release_progress(plan), 0)
        planner.toggle_milestone(plan, "spec")
        self.assertEqual(planner.progress(plan), 14)
        self.assertTrue(planner.approve(plan, self.user))
        self.assertFalse(planner.approve(plan, self.user))
        plan.refresh_from_db()
        self.assertEqual((plan.state, plan.project.stage, plan.project.name), ("approved", "idea", "Flashcards with spaced repetition"))
        plan.project.stage = "store"
        plan.project.save()
        self.assertEqual(planner.release_progress(plan), 80)

    def test_github_status_is_read_only_and_fails_closed(self):
        project = BusinessProject.objects.create(name="Repo App", github_repo="octo/app")
        repo = {"pushed_at": "2026-12-18T00:00:00Z", "default_branch": "main", "private": True, "open_issues_count": 3}
        commits = [{"commit": {"committer": {"date": "2026-12-17T00:00:00Z"}}}, {"commit": {"committer": {"date": "2026-12-18T00:00:00Z"}}}]
        with patch.object(planner, "_github", side_effect=[repo, commits, [{}]]):
            status = planner.sync_github(project, force=True)
        self.assertEqual((status["commits_7d"], status["open_prs"], status["last_commit_at"]), (2, 1, "2026-12-18T00:00:00Z"))
        with patch.object(planner, "_github", side_effect=planner.GitHubError("UNAVAILABLE_OR_PRIVATE")):
            status = planner.sync_github(project, force=True)
        self.assertEqual((status["ok"], status["error"]), (False, "UNAVAILABLE_OR_PRIVATE"))
        project.github_repo = "not a repo"
        self.assertIsNone(planner.sync_github(project, force=True))
        with self.assertRaises(planner.GitHubError):
            planner._github("/user/repos")

    def test_ai_review_respects_monthly_cap_and_halt(self):
        from .business_company import current_budget
        from .business_flow_models import BusinessPolicy
        plan = planner.create_plan(self.o)
        planner.request_ai_review(plan)
        budget = current_budget()
        budget.reserved_krw = 29900
        budget.save()
        with patch("core.gpt_ai.is_configured", return_value=True), patch("core.gpt_ai.generate_text") as call:
            planner.process_ai_reviews()
            call.assert_not_called()
        plan.refresh_from_db()
        self.assertEqual(plan.ai_state, "budget")
        budget.reserved_krw = 0
        budget.save()
        planner.request_ai_review(plan)
        BusinessPolicy.objects.update_or_create(pk=1, defaults={"halted": True})
        with patch("core.gpt_ai.is_configured", return_value=True), patch("core.gpt_ai.generate_text") as call:
            self.assertEqual(planner.process_ai_reviews(), 0)
            call.assert_not_called()
        BusinessPolicy.objects.filter(pk=1).update(halted=False)
        answer = json.dumps({"user_stories": ["학습자는 오늘 복습할 카드만 본다"], "missing_features": [], "risks": ["x" * 500],
                             "first_week": ["카드 만들기"], "price_check": "평생 구매가 맞다"})
        with patch("core.gpt_ai.is_configured", return_value=True), patch("core.gpt_ai.generate_text", return_value=answer):
            self.assertEqual(planner.process_ai_reviews(), 1)
        plan.refresh_from_db()
        self.assertEqual(plan.ai_state, "done")
        self.assertEqual(len(plan.ai_review["risks"][0]), 200)
        self.assertEqual(current_budget().reserved_krw, planner.PLAN_AI_KRW)


class MarketingTests(TestCase):
    def setUp(self):
        opp.seed_library()
        self.user = get_user_model().objects.create_superuser("owner-mkt", password="x")
        self.plan = planner.create_plan(BusinessOpportunity.objects.get(key="flashcards-study"))
        planner.approve(self.plan, self.user)
        self.plan.refresh_from_db()

    def test_kit_has_country_channels_ko_en_seo_and_drafts_only(self):
        kit, made = marketing.build_kit(self.plan)
        self.assertEqual(kit.countries, ["KR", "US", "JP"])
        campaigns = list(kit.campaigns.all())
        self.assertEqual(made, len(campaigns))
        self.assertTrue(all(c.state == "draft" for c in campaigns))
        self.assertEqual({c.lang for c in campaigns}, {"ko", "en", "ja"})
        self.assertTrue(all(c.body.startswith("[일본어 현지화 필요") for c in campaigns if c.lang == "ja"))
        self.assertFalse(kit.campaigns.filter(channel="linkedin").exists())
        for c in campaigns:
            kind = marketing.CHANNEL_BY_KEY[c.channel][4]
            self.assertLessEqual(len(c.body), marketing.LIMITS[kind])
        self.assertTrue(all(check["ok"] for check in kit.seo["checks"]))
        self.assertEqual(len(kit.blog), 5)
        self.assertEqual(marketing.build_kit(self.plan)[1], 0)

    def test_tracking_link_only_after_approval_and_counts_people(self):
        kit, _ = marketing.build_kit(self.plan)
        campaign = kit.campaigns.get(channel="naver_blog")
        url = reverse("business_campaign_go", args=[campaign.code])
        self.assertEqual(self.client.get(url, HTTP_USER_AGENT="Mozilla/5.0").status_code, 404)
        self.assertTrue(marketing.approve(campaign, self.user, "직접 만든 앱입니다."))
        response = self.client.get(url, HTTP_USER_AGENT="Mozilla/5.0 iPhone")
        self.assertEqual(response.status_code, 302)
        self.assertIn("utm_source=naver_blog", response["Location"])
        self.assertTrue(response["Location"].startswith("https://www.abchickend.com/"))
        self.client.get(url, HTTP_USER_AGENT="facebookexternalhit/1.1")
        self.client.force_login(self.user)
        self.client.get(url, HTTP_USER_AGENT="Mozilla/5.0")
        campaign.refresh_from_db()
        self.assertEqual(campaign.clicks, 1)

    def test_conversions_need_posted_state_and_evidence(self):
        kit, _ = marketing.build_kit(self.plan)
        campaign = kit.campaigns.get(channel="product_hunt")
        today = timezone.localdate()
        self.assertFalse(marketing.record_conversions(campaign, today, 2, "App Store Connect"))
        marketing.approve(campaign, self.user)
        self.assertFalse(marketing.mark_posted(campaign, "http://insecure.example/post"))
        self.assertTrue(marketing.mark_posted(campaign, "https://www.producthunt.com/posts/x"))
        self.assertFalse(marketing.record_conversions(campaign, today, 2, ""))
        self.assertFalse(marketing.record_conversions(campaign, today + timedelta(days=1), 2, "future"))
        self.assertTrue(marketing.record_conversions(campaign, today, 2, "App Store Connect 12/19"))
        self.assertTrue(marketing.record_conversions(campaign, today, 3, "App Store Connect 정정"))
        for _ in range(6):
            marketing.count_click(campaign, "Mozilla/5.0")
        campaign.refresh_from_db()
        self.assertEqual((campaign.conversions, campaign.clicks), (3, 6))
        row = next(r for r in marketing.channel_report() if r["key"] == "m:product_hunt")
        self.assertEqual((row["clicks"], row["conversions"], row["rate"]), (6, 3, 50.0))

    def test_korean_particles_and_english_lists_read_naturally(self):
        self.assertEqual(marketing.josa("암기 카드·간격 반복 학습", ("을", "를")), "암기 카드·간격 반복 학습을")
        self.assertEqual(marketing.josa("수험생·어학 학습자", ("을", "를")), "수험생·어학 학습자를")
        self.assertEqual(marketing.josa("PDF 문서 번역·요약 (한↔영)", ("을", "를")), "PDF 문서 번역·요약 (한↔영)을")
        self.assertEqual(marketing.josa("PDF PRO", ("을", "를")), "PDF PRO을(를)")
        self.assertEqual(marketing._list_en(["Create cards", "Spaced reviews", "AI examples"]), "Create cards, spaced reviews, AI examples")
        kit, _ = marketing.build_kit(self.plan)
        self.assertNotIn("을(를)", kit.campaigns.get(channel="naver_blog").body)

    def test_no_paid_ad_channels_and_only_safe_targets(self):
        self.assertFalse(any("광고" in c[2] or "ads" in c[0] for c in marketing.CHANNELS))
        campaign = BusinessCampaign(kit=marketing.build_kit(self.plan)[0], channel="x_en", country="US", lang="en",
                                    body="b", code="abc", target_url="https://evil.example/")
        self.assertEqual(marketing.destination(campaign), "https://www.abchickend.com/")
        self.assertEqual(BusinessProductPlan.objects.count(), 1)
