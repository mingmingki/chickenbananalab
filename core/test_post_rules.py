"""글 쓰는 AI 직원의 글 규칙(core/post_rules.py), 2026-12-22 애드센스 대응."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core import post_rules, trending_topics
from core.auto_post_quality import check_auto_post
from core.models import AIAutoKeywordQueue

# 2026-12-22에 숨긴 소식 정리형 글 제목(일부)
HIDDEN = [
    "69.1조 원 제3차 고속도로 건설계획 확정: 신설·확장 사업과 수주 검토",
    "2026 도시정비사업 수주 경쟁: 현대건설 14조 원 돌파, 삼성물산·GS건설 비교",
    "2026 공공 건설공사 안전관리 평가: LH·서울시 매우 미흡, 현장 대응 체크리스트",
    "103.6조 원 제5차 국가철도망 계획안: GTX·철도 건설시장과 시공 리스크",
    "2027 국토교통부 예산 69.4조 원 확정: SOC 21.4조 원과 공공공사 발주 전망",
    "대우건설 AI 활용 확대: 계약문서 검토부터 플랜트 설계·스마트 시공까지",
    "현대산업개발 HDSeeSite 개발 보도 분석: AI 균열 탐지와 BIM 검측 실무",
    "GS건설·현대건설·현대엔지니어링 건설로봇 공동검증, 현장 도입 전 무엇을 측정할까",
    "Apple Group Purchases: BIM·도면 협업 앱의 팀 구독 좌석 설정",
    "iOS·iPadOS 27.2 App Replacement: 건설·BIM 현장 앱 이전 실무",
    "Rhino 9 출시: BIM·건설 설계에서 살펴볼 기능과 도입 점검법",
    "철도공단 BIM 국제표준 ISO 19650 인증 갱신, 설계사 납품 파일은 무엇이 달라질까",
    "모듈러주택 2만가구 목표, 2100가구를 발주했는데 착공은 왜 150가구일까",
]
# 지금 공개 중인 실무 글 제목(걸리면 안 된다)
KEPT = [
    "시중노임단가를 실행예산 노무비에 반영할 때, 계산 근거는 어떻게 남길까요?",
    "민간 건설공사 전자대금지급 의무화, 2027년 시행 전 원·하도급 준비사항",
    "2026 건축기사 시험일정 완벽 공개와 현직자의 생생한 합격 비법",
    "2026년 BIM자격증 BIM운용전문가 시험 일정, 실무자가 먼저 챙길 준비사항",
    "파이프 서포트 설치, 높이 3.5m와 4m에서 달라지는 규정과 간격 계산",
    "BIM 물량표 공종별 증감은 엑셀 피벗테이블의 합계와 행 개수로 읽어요 📊",
    "도면 PDF 합치기, A1·A3가 섞인 세트에서 순서와 크기가 꼬이지 않게",
    "모듈러주택 가격, 공장 제작비와 설치비 견적은 어디까지 포함될까",
    "청약 가점 계산 방법: 84점 만점 구조부터 실수 포인트까지",
    "AB치킨D집(ABCHICKEND ZIP) 소개🎈｜파일 압축·해제를 간편하게 [Mac,Windows]",
    "아이패드로 PDF 도면에 검토 의견 다는 순서",
]


class PostRulesTests(TestCase):
    def test_news_style_titles_are_caught(self):
        for title in HIDDEN:
            self.assertTrue(post_rules.title_problem(title), title)

    def test_practical_titles_pass(self):
        for title in KEPT:
            self.assertEqual(post_rules.title_problem(title), "", title)

    def test_news_topics_only_for_construction_categories(self):
        news = "웹 검색 이슈 · Notion이 12월 16일 Custom Blocks 공개"
        self.assertEqual(post_rules.topic_problem("Notion Custom Blocks로 업무 화면 만들기", news, "tool_recommend"),
                         "건설·BIM 밖의 IT 소식")
        self.assertEqual(post_rules.topic_problem("Notion으로 공정 회의록 템플릿 만드는 법", "검색 수요 · 네이버", "tool_recommend"), "")
        self.assertEqual(post_rules.topic_problem("시중노임단가 개정 뒤 실행예산 노무비 다시 계산하는 법", "뉴스 이슈 · 언론 3곳", "construction_work"), "")
        self.assertTrue(post_rules.topic_problem("정릉동 재개발 885가구 계획, 높이 완화가 설계에 미치는 영향", "뉴스 이슈 · 언론 2곳", "construction_real"))

    def test_quality_check_blocks_news_titles_except_owner_posts(self):
        body = "<h2>a</h2><p>" + "가" * 2000 + "</p><h2>b</h2><h2>c</h2><ul><li>1</li><li>2</li><li>3</li></ul>"
        title = "Rhino 9 출시: BIM·건설 설계에서 살펴볼 기능과 도입 점검법"
        self.assertTrue(any(p.startswith("글 규칙 위반") for p in check_auto_post(title, body)))
        self.assertFalse(any(p.startswith("글 규칙 위반") for p in check_auto_post(title, body, news_rules=False)))

    def test_topic_suggestions_drop_rule_breaking_topics(self):
        issues = [
            {"category": "construction_work", "text": "국토부 2027 예산 확정", "origin": "web", "source": {"title": "웹"}},
            {"category": "tech_ai_development", "text": "Zoom 전사 고지", "origin": "web", "source": {"title": "웹"}},
            {"category": "construction_work", "text": "시중노임단가 공표", "origin": "web", "source": {"title": "웹"}},
        ]
        response = "\n".join([
            "construction_work\t1\t2027 국토교통부 예산 69조 원 확정, 공공공사 발주 전망\t예산\t",
            "tech_ai_development\t2\tZoom 전사 고지 설정을 회사 정책과 맞추는 법\t정책\t",
            "construction_work\t3\t2027년 시중노임단가로 실행예산 노무비 다시 계산하기\t노무비\t",
        ])
        topics = trending_topics.parse_topics(response, ["construction_work", "tech_ai_development"], issues)
        keywords = [item["keyword"] for items in topics.values() for item in items]
        self.assertEqual(keywords, ["2027년 시중노임단가로 실행예산 노무비 다시 계산하기"])


class WriterQueueRuleTests(TestCase):
    def test_writer_skips_queued_topics_that_break_the_rules(self):
        from io import StringIO
        from django.utils import timezone
        from core.management.commands.run_ai_auto_writer import Command
        from core.models import AIAutoWriterSetting
        bad = AIAutoKeywordQueue.objects.create(category="construction_work", keyword="2026 도시정비사업 수주 경쟁, 현대건설 14조 원 돌파",
                                                reason="뉴스 이슈 · 언론 5곳", status="waiting", order=1)
        good = AIAutoKeywordQueue.objects.create(category="construction_work", keyword="작업일보 양식, 인원·장비 칸 쓰는 법",
                                                 reason="검색 수요 · 네이버에서 꾸준히 찾는 주제", status="waiting", order=2)
        command = Command(stdout=StringIO())
        setting = AIAutoWriterSetting.load()
        names = [f.name for f in AIAutoWriterSetting._meta.fields]
        picked = command.pick_next(setting, names, timezone.now(), False, False, False, 0, False)
        self.assertEqual(picked.pk, good.pk)
        bad.refresh_from_db()
        self.assertEqual(bad.status, "failed")
        self.assertIn("글 규칙", bad.error_message)


class HqRulesCardTests(TestCase):
    def test_ai_hq_home_shows_the_post_rules(self):
        owner = get_user_model().objects.create_superuser("rules-owner", "", "pw")
        self.client.force_login(owner)
        from django.urls import reverse
        html = self.client.get(reverse("business_hq_home")).content.decode()
        self.assertIn("글 쓰는 AI 직원의 글 규칙", html)
        for title, _text in post_rules.RULES:
            self.assertIn(title, html)


class BlogSideRuleTests(TestCase):
    """abchickendblog.com 쪽: 이 사이트의 AI 직원이 블로그 글을 쓸 때(구글 소식 사용법 글 등)."""

    def test_foreign_company_announcement_titles_are_caught(self):
        self.assertTrue(post_rules.title_problem("Gemini Helium과 Hydrogen, 내 업무엔 뭐가 맞을까요? 구글 2026 연구 성과로 나눠 보기"))
        self.assertEqual(post_rules.title_problem("크롬 탭 그룹으로 업무 탭을 나눠 두는 법"), "")

    def test_writer_prompt_uses_site_rules_except_owner_apps(self):
        from core import business_writer
        values = dict(purpose="howto", topic="크롬 탭 그룹", source="자료", titles=[])
        blog = business_writer.write_prompt(site="blog", **values)
        main = business_writer.write_prompt(site="main", **values)
        own = business_writer.write_prompt(site="blog", own_app=True, **values)
        self.assertIn(post_rules.BLOG_WRITING_RULES, blog)
        self.assertIn(post_rules.WRITING_RULES, main)
        self.assertNotIn("2026-12-22 애드센스 대응", own)

    def test_judge_applies_title_rule_except_owner_apps(self):
        from unittest import mock
        from core import business_writer
        draft = {"title": "Rhino 9 출시: 살펴볼 기능", "content": "<p>짧은 글</p>", "summary": "", "promo": {}}
        with mock.patch.object(business_writer, "check_facts", return_value=(9, [], [])) as facts:
            blocking, _score, _problems = business_writer._judge(draft, "자료", [], "blog", False)
            self.assertTrue(any("글 규칙" in item for item in blocking))
            self.assertIn("2026-12-22 글 규칙", facts.call_args.args[2])
            blocking, _score, _problems = business_writer._judge(draft, "자료", [], "blog", True)
            self.assertFalse(any("글 규칙" in item for item in blocking))
            self.assertEqual(facts.call_args.args[2], "")

    def test_google_research_posts_are_no_longer_sources(self):
        from core import business_autoblog
        self.assertFalse(business_autoblog.source_allowed("https://blog.google/innovation-and-ai/models-and-research/gemini-models/example/"))
        self.assertTrue(business_autoblog.source_allowed("https://blog.google/products/chrome/example/"))

    def test_ai_hq_home_mentions_the_blog(self):
        user = get_user_model().objects.create_superuser("hq-blog", "hq-blog@example.com", "pw")
        self.client.force_login(user)
        response = self.client.get(reverse("business_hq_home"))
        self.assertContains(response, "abchickendblog.com 자동글에도 같은 규칙")
