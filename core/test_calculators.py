import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import signing
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from core import business_flow as flow
from core import calculators as calc
from core.calc_models import BusinessLead, CalcDailyStat
from core.calc_views import STARTED_SALT
from core.models import VisitLog

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 27_0 like Mac OS X) AppleWebKit/605.1.15"
BOT = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


def started(seconds_ago=10):
    return signing.dumps(str(timezone.now().timestamp() - seconds_ago), salt=STARTED_SALT)


def lead_post(**changes):
    data = {"topic": "automation", "name": "한빛건설", "contact": "pm@example.com",
            "message": "물량 집계 엑셀을 도면에서 자동으로 채우고 싶습니다.", "agree": "1",
            "source": "calc-concrete", "started": started(), "website": ""}
    data.update(changes)
    return data


class CalculatorPageTests(TestCase):
    def test_hub_lists_every_calculator(self):
        html = self.client.get("/calc/").content.decode()
        for tool in calc.TOOLS:
            self.assertIn(f'href="/calc/{tool["slug"]}/"', html)
            self.assertIn(tool["ko"]["name"], html)

    def test_each_calculator_page_renders_with_data_and_tracked_buttons(self):
        for tool in calc.TOOLS:
            slug = tool["slug"]
            response = self.client.get(f"/calc/{slug}/")
            self.assertEqual(response.status_code, 200, slug)
            html = response.content.decode()
            self.assertIn(f"<title>{tool['ko']['title']} | ABCHICKEND</title>", html)
            self.assertIn('id="calc-data"', html)
            self.assertIn(f'href="/calc/{slug}/to/quantity/" rel="nofollow"', html)
            self.assertIn(f'href="/calc/{slug}/to/contact/" rel="nofollow"', html)
            self.assertIn("계산 방법", html)
            self.assertIn("csrftoken", response.cookies)

    def test_calculator_data_matches_standard_values(self):
        self.assertAlmostEqual(calc.REBAR_KG_PER_M["D13"], 0.995)
        self.assertAlmostEqual(calc.REBAR_KG_PER_M["D25"], 3.98)
        self.assertEqual(calc.BRICKS_PER_M2["1.0B"], 149)
        self.assertAlmostEqual(calc.PYEONG_M2, 3.305785, places=5)
        html = self.client.get("/calc/rebar-weight/").content.decode()
        data = json.loads(html.split('id="calc-data" type="application/json">')[1].split("</script>")[0])
        self.assertEqual(data["slug"], "rebar-weight")
        self.assertEqual(data["rebar"]["D22"], 3.04)

    def test_mortar_foam_and_site_values_match_sources(self):
        # 표준품셈 9-1-1 (할증 포함), 한일 레미탈 표준사용량, KS F 4039 기포 품별 결합재.
        self.assertEqual(calc.MORTAR_MIX["1:3"], [510, 1.10])
        self.assertEqual(calc.MORTAR_MIX["1:2"], [680, 0.98])
        self.assertEqual(calc.CEMENT_BAG_KG, 40)
        self.assertEqual(calc.REMITAL_KG_PER_M3["floor"], 1950)
        self.assertEqual(calc.REMITAL_KG_PER_M3["plaster"], 1750)
        self.assertEqual(calc.FOAM_KG_PER_M3, {"0.4": 300, "0.5": 400, "0.6": 500})
        walls = {w[0]: w for w in calc.WALL_TYPES}
        self.assertEqual(walls["1.0B"][2:4], (149, 0.049))
        self.assertEqual(walls["B190"][2:4], (12.5, 0.010))
        soils = {s[0]: s for s in calc.SOILS}
        self.assertEqual(soils["sandy"][1:4], ((1.20, 1.30), (0.85, 0.90), (1.7, 1.9)))
        self.assertIsNone(soils["hard_rock"][3])
        for slug in ("mortar", "floor-screed", "tile", "earthwork", "units"):
            html = self.client.get(f"/calc/{slug}/").content.decode()
            data = json.loads(html.split('id="calc-data" type="application/json">')[1].split("</script>")[0])
            self.assertEqual(data["slug"], slug)
            self.assertEqual(data["remital"]["floor"], 1950)
            self.assertEqual(data["foam"]["0.5"], 400)
            self.assertIn("근거", html, slug)

    def test_worksite_tabs_have_short_names_and_full_titles(self):
        html = self.client.get("/calc/floor-screed/").content.decode()
        self.assertIn('title="방통·기포 계산기"', html)
        self.assertIn(">몰탈·레미탈<", html)

    def test_english_switch_shows_english_calculator(self):
        self.client.cookies["cbl_lang"] = "en"
        html = self.client.get("/calc/concrete/").content.decode()
        self.assertIn("Concrete volume calculator", html)
        self.assertIn("Copy result", html)

    def test_unknown_calculator_is_404(self):
        self.assertEqual(self.client.get("/calc/nothing/").status_code, 404)

    def test_sitemap_and_footer_link_calculators(self):
        xml = self.client.get("/sitemap.xml").content.decode()
        self.assertIn("/calc/</loc>", xml)
        for slug in calc.SLUGS:
            self.assertIn(f"/calc/{slug}/</loc>", xml)
        html = self.client.get("/").content.decode()
        footer = html[html.index('<footer class="cbl-footer-v5">'):]
        self.assertIn('href="/calc/"', footer)


class CalculatorCountTests(TestCase):
    def test_first_use_is_counted_for_people_only(self):
        url = reverse("calc_event")
        body = json.dumps({"tool": "concrete"})
        self.assertEqual(self.client.post(url, body, content_type="application/json", HTTP_USER_AGENT=IPHONE).json(), {"ok": True})
        self.client.post(url, body, content_type="application/json", HTTP_USER_AGENT=BOT)
        self.assertEqual(CalcDailyStat.objects.get(tool="concrete").uses, 1)
        self.assertEqual(self.client.post(url, json.dumps({"tool": "x"}), content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(url, "nope", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_owner_use_is_not_counted(self):
        owner = get_user_model().objects.create_superuser("owner", "o@example.com", "pw")
        self.client.force_login(owner)
        self.client.post(reverse("calc_event"), json.dumps({"tool": "brick"}), content_type="application/json", HTTP_USER_AGENT=IPHONE)
        self.assertFalse(CalcDailyStat.objects.filter(tool="brick", uses__gt=0).exists())

    def test_event_needs_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse("calc_event"), json.dumps({"tool": "concrete"}), content_type="application/json", HTTP_USER_AGENT=IPHONE)
        self.assertEqual(response.status_code, 403)
        client.get("/calc/concrete/")
        token = client.cookies["csrftoken"].value
        response = client.post(reverse("calc_event"), json.dumps({"tool": "concrete"}), content_type="application/json",
                               HTTP_USER_AGENT=IPHONE, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)

    def test_buttons_count_and_go_to_quantity_or_contact(self):
        response = self.client.get("/calc/concrete/to/quantity/", HTTP_USER_AGENT=IPHONE)
        self.assertRedirects(response, "/quantity/", fetch_redirect_response=False)
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
        response = self.client.get("/calc/brick/to/contact/", HTTP_USER_AGENT=IPHONE)
        self.assertEqual(response["Location"], "/contact/?topic=automation&from=calc-brick#ask")
        self.client.get("/calc/brick/to/contact/", HTTP_USER_AGENT=BOT)
        self.assertEqual(CalcDailyStat.objects.get(tool="concrete").quantity_clicks, 1)
        self.assertEqual(CalcDailyStat.objects.get(tool="brick").contact_clicks, 1)
        self.assertEqual(self.client.get("/calc/brick/to/elsewhere/").status_code, 404)

    def test_stats_join_visits_and_counts(self):
        now = timezone.now()
        VisitLog.objects.create(path="/calc/concrete/", visitor_key="a", created_at=now)
        VisitLog.objects.create(path="/calc/concrete/", visitor_key="a", created_at=now)
        VisitLog.objects.create(path="/calc/concrete/", visitor_key="b", created_at=now)
        VisitLog.objects.create(path="/calc/concrete/", visitor_key="bot", is_bot=True, created_at=now)
        calc.record("concrete", "uses")
        calc.record("concrete", "uses")
        calc.record("concrete", "quantity_clicks")
        row = next(r for r in calc.tool_stats() if r["slug"] == "concrete")
        self.assertEqual(row["week"], {"visitors": 2, "uses": 2, "quantity": 1, "contact": 0})
        self.assertEqual(row["month"]["uses"], 2)


@patch("core.calculators.notify_lead")
class ContactFormTests(TestCase):
    def test_form_is_shown_with_topic_and_source_from_link(self, notify):
        html = self.client.get("/contact/?topic=quantity&from=calc-formwork").content.decode()
        self.assertIn('id="ask"', html)
        self.assertIn('<option value="quantity" selected>', html)
        self.assertIn('name="source" value="calc-formwork"', html)
        html = self.client.get("/contact/?from=<script>").content.decode()
        self.assertIn('name="source" value=""', html)

    def test_valid_message_is_saved_and_owner_is_told(self, notify):
        response = self.client.post("/contact/", lead_post(), HTTP_USER_AGENT=IPHONE)
        self.assertEqual(response["Location"], "/contact/?sent=1#ask")
        lead = BusinessLead.objects.get()
        self.assertEqual((lead.topic, lead.name, lead.source, lead.state), ("automation", "한빛건설", "calc-concrete", "new"))
        self.assertTrue(lead.ip_hash)
        notify.assert_called_once()
        self.assertIn("문의를 받았습니다", self.client.get("/contact/?sent=1").content.decode())

    def test_robots_get_a_thank_you_but_nothing_is_saved(self, notify):
        self.client.post("/contact/", lead_post(website="http://spam.example"))
        self.client.post("/contact/", lead_post(started=started(0)))
        self.client.post("/contact/", lead_post(started="forged"))
        self.assertFalse(BusinessLead.objects.exists())
        notify.assert_not_called()

    def test_missing_consent_or_contact_shows_the_reason(self, notify):
        response = self.client.post("/contact/", lead_post(agree=""))
        self.assertEqual(response.status_code, 400)
        self.assertIn("개인정보 수집·이용에 동의해 주세요.", response.content.decode())
        response = self.client.post("/contact/", lead_post(contact="나중에"))
        self.assertIn("연락받을 이메일이나 전화번호를 적어 주세요.", response.content.decode())
        self.assertIn("한빛건설", response.content.decode())  # 적은 내용은 그대로 남는다
        response = self.client.post("/contact/", lead_post(contact="010-1234-5678"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(BusinessLead.objects.get().phone_digits, "01012345678")

    def test_too_many_from_one_place_are_refused(self, notify):
        for _ in range(calc.LEAD_PER_IP_HOUR):
            self.client.post("/contact/", lead_post(), REMOTE_ADDR="10.0.0.1")
        response = self.client.post("/contact/", lead_post(), REMOTE_ADDR="10.0.0.1")
        self.assertIn("문의가 많이 몰렸어요", response.content.decode())
        self.assertEqual(BusinessLead.objects.count(), calc.LEAD_PER_IP_HOUR)
        self.client.post("/contact/", lead_post(), REMOTE_ADDR="10.0.0.2")
        self.assertEqual(BusinessLead.objects.count(), calc.LEAD_PER_IP_HOUR + 1)

    def test_link_spam_is_kept_aside_without_alert(self, notify):
        links = " ".join(f"https://x{n}.example" for n in range(5))
        self.client.post("/contact/", lead_post(message="좋은 제안 " + links))
        self.assertEqual(BusinessLead.objects.get().state, "spam")
        notify.assert_not_called()

    def test_leads_older_than_a_year_are_deleted(self, notify):
        old = BusinessLead.objects.create(name="옛 문의", contact="a@b.co", message="오래된 문의입니다")
        BusinessLead.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=366))
        self.client.post("/contact/", lead_post())
        self.assertEqual(list(BusinessLead.objects.values_list("name", flat=True)), ["한빛건설"])

    def test_privacy_policy_lists_the_form(self, notify):
        html = self.client.get("/privacy/").content.decode()
        self.assertIn("문의하기 양식으로 받은 이름 또는 회사명, 연락처, 문의 내용은 받은 날부터 1년 동안 보관한 뒤 파기합니다.", html)


class CenterToolsTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser("owner", "o@example.com", "pw")
        self.lead = BusinessLead.objects.create(topic="quantity", name="한빛건설", contact="010-2222-3333",
                                                message="수량산출 베타를 써 보고 싶어요", source="calc-concrete")

    def test_only_the_owner_can_open(self):
        staff = get_user_model().objects.create_user("staff", "s@example.com", "pw", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("business_tools")).status_code, 302)
        self.assertEqual(self.client.post(reverse("business_lead_action", args=[self.lead.pk]), {"state": "done"}).status_code, 302)
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.state, "new")

    def test_owner_sees_leads_and_moves_them(self):
        self.client.force_login(self.owner)
        html = self.client.get(reverse("business_tools")).content.decode()
        self.assertIn("한빛건설", html)
        self.assertIn('href="tel:01022223333"', html)
        self.assertIn("콘크리트 물량", html)
        self.assertIn("새 문의 1", html)
        self.assertIn("콘크리트 물량 계산기", html)
        self.assertIn(">답장했어요</button>", html)
        response = self.client.post(reverse("business_lead_action", args=[self.lead.pk]), {"state": "replied", "back": "new"})
        self.assertEqual(response["Location"], reverse("business_tools") + "?state=new")
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.state, "replied")
        html = self.client.get(reverse("business_tools") + "?state=replied").content.decode()
        self.assertIn("한빛건설", html)

    def test_new_leads_come_first_in_todays_actions(self):
        actions = flow.today_actions()
        self.assertEqual(actions[0]["group"], "문의")
        self.assertEqual(actions[0]["title"], "새 문의 1건 답장하기")
        self.lead.state = "replied"
        self.lead.save()
        self.assertFalse(any(a["group"] == "문의" for a in flow.today_actions()))

    def test_center_links_to_tools_page(self):
        self.client.force_login(self.owner)
        self.assertIn(reverse("business_tools"), self.client.get(reverse("business_flow")).content.decode())
        self.assertIn(reverse("business_tools"), self.client.get(reverse("business_center")).content.decode())
