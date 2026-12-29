"""Public introduction page, guarded start and the guided stage hooks of the quantity workflow."""
import re

from django.contrib.auth import get_user_model
from django.test import TestCase


class QuantityIntroTests(TestCase):
    def setUp(self):
        users = get_user_model().objects
        self.member = users.create_user("member", password="member-pass-1")
        self.staff = users.create_user("staff", password="staff-pass-1", is_staff=True)

    def test_intro_is_public_and_offers_login_with_return_to_start(self):
        response = self.client.get("/quantity/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('data-qi-authenticated="false"', html)
        self.assertIn('data-qi-can-start="false"', html)
        self.assertIn('action="/accounts/login/"', html)
        self.assertIn('name="next" value="/quantity/start/"', html)
        self.assertIn("/accounts/google/login/?next=%2Fquantity%2Fstart%2F", html)
        self.assertEqual(len(re.findall(r"data-qi-start>", html)), 6)  # hero, four steps, notice
        for step in ("프로젝트 확인", "도면 업로드", "AI 판독·검토", "수량산출·엑셀"):
            self.assertIn(step, html)

    def test_start_requires_login(self):
        response = self.client.get("/quantity/start/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/accounts/login/?next=/quantity/start/")

    def test_member_without_beta_access_returns_to_the_notice(self):
        self.client.force_login(self.member)
        response = self.client.get("/quantity/start/")
        self.assertEqual(response.url, "/quantity/?beta=restricted")
        html = self.client.get(response.url).content.decode()
        self.assertIn('data-qi-restricted="true"', html)
        self.assertIn('data-qi-can-start="false"', html)

    def test_staff_starts_the_guided_workflow(self):
        self.client.force_login(self.staff)
        self.assertIn('data-qi-can-start="true"', self.client.get("/quantity/").content.decode())
        response = self.client.get("/quantity/start/")
        self.assertEqual(response.url, "/?quantity=1")

    def test_quantity_apis_stay_staff_only(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get("/api/quantity/jobs/").status_code, 403)

    def test_home_card_links_to_intro_and_stage_loads_before_the_workflow(self):
        html = self.client.get("/").content.decode()
        card = html[html.index('cbl-svc-card--quantity'):html.index('cbl-svc-card--cad')]
        self.assertIn('class="cbl-svc-btn" href="/quantity/"', card)
        self.assertNotIn("cblOpenBetaGate('quantity')", card)
        # 작업 창은 관리자만 열 수 있으므로 방문자 첫 화면에는 싣지 않는다(2026-12-23).
        self.assertNotIn('id="cblQuantityMessengerModal"', html)
        self.assertNotIn("core/js/quantity_stage.js", html)
        self.assertNotIn("core/js/quantity_resume.js", html)
        self.client.force_login(self.member)
        self.assertNotIn("core/js/quantity_stage.js", self.client.get("/").content.decode())
        self.client.force_login(self.staff)
        html = self.client.get("/").content.decode()
        stage = html.index("core/js/quantity_stage.js")
        workflow = html.index('var modal = document.getElementById("cblQuantityMessengerModal");')
        self.assertLess(stage, workflow)
        self.assertIn("window.cblQuantityStage.botSaid(html)", html)
        self.assertIn("window.cblQuantityStage.intro(startFlow)", html)


class HomeLayoutTests(TestCase):
    def test_service_cards_share_one_structure_and_keep_their_actions(self):
        html = self.client.get("/").content.decode()
        # 2026-12-29: 두 묶음(건설 4개, 오피스 생활 4개). AI 구인구직은 홈에서 뺐다.
        groups = [part.split("</section>")[0] for part in html.split('<section class="cbl-svc-group"')[1:]]
        cards = [[c.split('"')[0].removeprefix("cbl-svc-card--") for c in group.split('class="cbl-svc-card ')[1:]] for group in groups]
        self.assertEqual(cards, [["quantity", "cad", "bim", "tools"], ["cut", "drawing", "pc", "mobile"]])
        self.assertIn(">건설 / 건설IT</h2>", groups[0])
        self.assertIn(">오피스 생활 프로그램</h2>", groups[1])
        section = "".join(groups)
        for part in ('class="cbl-svc-icon', 'class="cbl-svc-title"', 'class="cbl-svc-btn'):
            self.assertEqual(section.count(part), 8, part)
        # 건설 실무도구 카드는 설명 문장 대신 계산기 · 양식 바로가기 두 줄을 쓴다.
        self.assertEqual(section.count('class="cbl-svc-text"'), 7)
        self.assertEqual(section.count('class="cbl-tools-row"'), 2)
        self.assertIn('class="cbl-svc-btn" href="/tools/"', section)
        self.assertIn('class="cbl-svc-btn" href="/bim-pro/"', section)
        self.assertIn('class="cbl-svc-btn" href="/program/download/"', section)
        self.assertIn('class="cbl-svc-btn" href="/program/download/#pd-mobile"', section)
        # CUT은 비공개라 누를 곳이 없다.
        cut = section[section.index("cbl-svc-card--cut"):section.index("cbl-svc-card--drawing")]
        self.assertIn('<span class="cbl-svc-btn is-soon">출시 준비 중</span>', cut)
        self.assertNotIn("href=", cut)
        self.assertNotIn("href=\"/job/", html)
        self.assertNotIn("AI건설 구인구직으로", html)  # 배너의 구인구직 장면
        self.assertNotIn("비공개라 링크 없이", html)
        self.assertNotIn("cblProgramDownloadModal", section)
        self.assertIn('class="cbl-svc-btn cbl-webcad-start-btn" onclick="return cblStartCadFromHomeV1();"', section)
        self.assertIn("core/css/home_layout.css", html)

    def test_header_auth_links_are_not_cloned_by_script(self):
        html = self.client.get("/about/").content.decode()
        self.assertNotIn("cblHeaderAuthRightOverlay", html)
        account = html[html.index('class="cbl-header-v7-account"'):html.index('class="cbl-header-v7-icons"')]
        self.assertIn(">회원가입</a>", account)
        self.assertIn(">로그인</a>", account)
