"""The card-by-card quantity workflow: upload cards, drawing-check notes and their way to the AI."""
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from core import quantity_views as views

HOME = Path(__file__).with_name("templates").joinpath("core", "home.html")


class WizardTemplateTests(SimpleTestCase):
    def setUp(self):
        self.html = HOME.read_text()

    def test_deck_assets_load_before_the_workflow(self):
        workflow = self.html.index('var modal = document.getElementById("cblQuantityMessengerModal");')
        self.assertLess(self.html.index("core/js/quantity_deck.js"), workflow)
        self.assertLess(self.html.index("core/css/quantity_deck.css"), workflow)
        self.assertIn("window.cblQuantityDeck.create(flowEl", self.html)

    def test_upload_step_runs_one_upload_card_then_check_then_floors_then_ai_question(self):
        order = [
            "프로젝트 확인이 끝났습니다.<br>다음, 도면 업로드로 넘어갈게요.",
            "도면을 올려주세요.",
            '"구조 기본도면 " + structural.length + "개 중 " + foundStruct + "개를 찾았어요."',
            "어느 파일에 있나요? (예: S-311 파일 안에 있음)",
            "층별 레이아웃이에요. 도면 위에 겹쳐 보여드려요. 맞는지 확인해 주세요.",
            "어떻게 읽어 갈까요?",  # free CAD-only or paid AI reading
        ]
        position = self.html.index("async function startUploadStep()")
        for text in order:
            position = self.html.index(text, position)  # each one after the previous one
        # one card takes all four: structure and architecture, CAD and PDF, structure first
        self.assertIn('var UPLOAD_SLOTS = [["cad", "struct"], ["cad", "arch"], ["pdf", "struct"], ["pdf", "arch"]];', self.html)
        self.assertIn('"pdf|struct": "낱장·합본 모두 · AI 판독용 (선택)"', self.html)
        self.assertNotIn("async function showPdfUploadCard()", self.html)

    def test_moving_on_buttons_act_once(self):
        self.assertIn('row.setAttribute("data-used", "1");', self.html)
        for button in ("qty-summary-go", "qty-missing-go", "qty-floor-go", "qty-ai-back"):
            self.assertIn(f'onceClick(row.querySelector("#{button}")', self.html)

    def test_the_3d_review_comes_after_the_ai_reading_and_before_the_takeoff(self):
        self.assertLess(self.html.index("core/js/quantity_mass3d.js"),
                        self.html.index('var modal = document.getElementById("cblQuantityMessengerModal");'))
        finish = self.html.index("async function finishQuantityAnalysisFlow(data, cancelRequestedFlag) {")
        body = self.html[finish:finish + 4000]
        self.assertLess(body.index("massSteps(false)"), body.index("lastAnalysisResults = data.results || {};"))
        stage = self.html.index("function massSteps(leave) {")
        order = ["전체 매스를 세웠어요.", "철근을 입혔어요.", "거푸집을 입혔어요.", "맞아요 → 2D 수량산출"]
        position = stage
        for text in order:
            position = self.html.index(text, position)

    def test_notes_travel_with_the_overview_check(self):
        self.assertIn('fd.append("drawing_notes", state.drawingNotes)', self.html)
        self.assertIn('lines.push("- [층별 확인] "', self.html)

    def test_check_starts_the_floor_job_from_the_same_upload(self):
        self.assertIn('fd.append("floor_views_job_id", floorJobId)', self.html)
        upload_next = self.html.index('onceClick(next, function () {\n      addUser(uploadSummaryText());')
        self.assertIn("runCheckZip();", self.html[upload_next:upload_next + 400])
        check = self.html.index("async function runCheckZip() {")
        self.assertIn("var run = kickCheck();", self.html[check:check + 500])


class DrawingNotesTests(SimpleTestCase):
    def test_notes_join_the_user_context(self):
        self.assertIsNone(views._with_drawing_notes(None, None))
        self.assertEqual(views._with_drawing_notes("고쳐주세요", None), "고쳐주세요")
        only = views._with_drawing_notes(None, "- 구조 기본도면 '벽체일람표': S-311 파일 안")
        self.assertIn("[사용자 도면 메모", only)
        self.assertIn("S-311 파일 안", only)
        both = views._with_drawing_notes("지하 2개층", "메모")
        self.assertTrue(both.startswith("지하 2개층\n\n[사용자 도면 메모"))

    def test_notes_are_trimmed_and_capped(self):
        factory = RequestFactory()
        self.assertIsNone(views._drawing_notes_from_request(factory.post("/", {"drawing_notes": "   "})))
        long = views._drawing_notes_from_request(factory.post("/", {"drawing_notes": "가" * 5000}))
        self.assertEqual(len(long), views.QUANTITY_DRAWING_NOTES_MAX_CHARS)


class _NoThread:
    started = []

    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self.args = args

    def start(self):
        _NoThread.started.append(self.args)


class OverviewCheckNotesTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        override = override_settings(QUANTITY_STATE_DB=str(Path(tmp.name) / "state.sqlite3"))
        override.enable()
        self.addCleanup(override.disable)
        staff = get_user_model().objects.create_user("staff", password="staff-pass-1", is_staff=True)
        self.client.force_login(staff)
        _NoThread.started = []

    def post(self, notes=None, job="job-1"):
        data = {"job_id": job, "review_id": "rev-x",
                "structural_pdf": SimpleUploadedFile("s.pdf", b"%PDF-1.4 tiny", content_type="application/pdf")}
        if notes is not None:
            data["drawing_notes"] = notes
        with patch.object(views.threading, "Thread", _NoThread):
            return self.client.post("/api/quantity/overview-check/", data)

    def test_notes_reach_the_ai_context_and_a_change_reruns_a_cached_overview(self):
        response = self.post("- 일람표: S-111 파일 뒤쪽")
        self.assertEqual(response.status_code, 200)
        review_id = response.json()["review_id"]
        context = _NoThread.started[-1][4]
        self.assertIn("S-111 파일 뒤쪽", context)
        self.assertEqual(views._review_get(review_id)["drawing_notes"], "- 일람표: S-111 파일 뒤쪽")

        views._review_update(review_id, overview={"project_name": "x"})
        cached = self.post("- 일람표: S-111 파일 뒤쪽", job="job-2")
        self.assertTrue(cached.json().get("cache_hit"))
        self.assertEqual(len(_NoThread.started), 1)

        changed = self.post("- 일람표: S-311 파일", job="job-3")
        self.assertFalse(changed.json().get("cache_hit", False))
        self.assertIn("S-311 파일", _NoThread.started[-1][4])

    def test_without_notes_the_context_is_unchanged(self):
        self.post()
        self.assertIsNone(_NoThread.started[-1][4])


class BackNavigationTests(SimpleTestCase):
    """← 이전 beside the forward buttons on every card: nobody starts over to fix a card or two back."""

    def setUp(self):
        self.html = HOME.read_text()

    def test_every_card_of_the_first_two_steps_goes_back(self):
        self.assertIn("var BACK_BUTTON = '<button type=\"button\" class=\"qd-btn qd-back\" data-back>← 이전</button>';", self.html)
        # the project questions, the confirm card, the upload, the check, the floors and the ready card
        self.assertIn('function (val) { state.answers.structureType = val; profileNext("structure"); }, profileBack("structure"));', self.html)
        self.assertIn('function (val) { state.answers.excavationType = val; profileNext("excavation"); }, profileBack("excavation"));', self.html)
        summary_back = self.html.index('onceClick(row.querySelector("#qty-summary-back"), function () {')
        self.assertIn("profileAsk(cards[cards.length - 1])();", self.html[summary_back:summary_back + 300])
        self.assertIn('onceClick(row.querySelector("#qty-upload-back"), function () { showSummary(); });', self.html)
        self.assertIn("BACK_BUTTON.replace(\"data-back\", 'data-back id=\"qty-missing-add\"", self.html)
        self.assertIn('onceClick(row.querySelector("#qty-floor-back"), function () {', self.html)
        self.assertIn('if (state.floorJob && state.floorJob.status !== "none") showFloorCheckCard(); else runCheckZip();', self.html)
        # the AI path's first cards go back without reading again
        self.assertIn("}, function () { showAiStartCard(); });", self.html)
        self.assertIn("}, function () { runOverviewCheck(); });  // the overview read before (not read again)", self.html)
        # the drawing coordination: its start, its result (kept, shown again without reading) and the member card
        self.assertIn('onceClick(box.querySelector("#qty-coordination-back"), function () { runGeneralNotesCheck(state.stageCache.overview); });', self.html)
        self.assertIn('state.stageCache.coordination = (data.results || {}).drawing_coordination || {};  // kept for ← 이전', self.html)
        self.assertIn('}, function () { showDrawingCoordinationStart(); });', self.html)
        self.assertIn('onceClick(back.querySelector("#qty-member-back"), function () {', self.html)

    def test_the_cad_cards_are_steps_that_go_both_ways(self):
        runner = self.html[self.html.index("async function runSteps(steps) {"):][:500]
        self.assertIn('if (result === "back") way = -1;', runner)
        self.assertIn('else if (result !== "skip") way = 1;', runner)
        self.assertIn('return review(massReviewRow("rebar", "맞아요 → 거푸집 입히기", true), "철근");', self.html)
        self.assertIn("var run = state.massRun && state.massRun.model === model ? state.massRun", self.html)  # one viewer
        gate = self.html[self.html.index("function gateRow(note, buttons, noBack) {"):][:400]
        self.assertIn("(noBack ? '' : BACK_BUTTON)", gate)
        summary = self.html[self.html.index("async function summaryStep(flow) {"):][:4000]
        self.assertIn('onceClick(row.querySelector("[data-back]"), function () { resolve("back"); });', summary)

    def test_a_card_gone_back_to_comes_from_the_left_and_the_steps_follow(self):
        deck = HOME.parents[2].joinpath("static", "core", "js", "quantity_deck.js").read_text()
        self.assertIn("back: function () { goingBack = true; if (current) current.answered = true; },", deck)
        self.assertIn('el.className = "qd-card is-entering" + (back ? " is-back" : "")', deck)
        stage = HOME.parents[2].joinpath("static", "core", "js", "quantity_stage.js").read_text()
        self.assertIn("currentStep = n;", stage)
