import re
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from .models import Post


def make_post(title, category="construction_work", content="본문", days_ago=0, **extra):
    post = Post.objects.create(title=title, category=category, content=content, is_published=extra.pop("is_published", True), **extra)
    Post.objects.filter(pk=post.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
    post.refresh_from_db()
    return post


def card_titles(html):
    return re.findall(r'<a class="cbl-list-card"[^>]*>.*?<h3>(.*?)</h3>', html, re.S)


class ContentListTests(TestCase):
    def setUp(self):
        make_post("겨울철 타설", "construction_work", days_ago=1)
        make_post("레빗 패밀리", "bim", days_ago=2)
        make_post("서버 점검", "tech_server_software", days_ago=3)
        make_post("숨긴 글", "construction_work", is_published=False)
        make_post("BIM 영상", "bim", post_type="video", youtube_url="https://youtu.be/x", days_ago=4)

    def test_lists_all_current_posts_newest_first_without_videos(self):
        response = self.client.get("/latest/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertEqual(card_titles(html), ["겨울철 타설", "레빗 패밀리", "서버 점검"])
        self.assertIn('<meta name="robots" content="noindex, follow">', html)

    def test_category_tab_keeps_only_that_group(self):
        html = self.client.get("/latest/", {"cat": "bim"}).content.decode()
        self.assertEqual(card_titles(html), ["레빗 패밀리"])
        self.assertIn('class="active" aria-current="page">BIM</a>', html)

    def test_unknown_category_falls_back_to_all(self):
        html = self.client.get("/latest/", {"cat": "zzz"}).content.decode()
        self.assertEqual(len(card_titles(html)), 3)

    def test_video_list_shows_only_videos(self):
        html = self.client.get("/latest/", {"type": "video"}).content.decode()
        self.assertEqual(card_titles(html), ["BIM 영상"])
        self.assertIn("<h1>동영상/쇼츠</h1>", html)
        html = self.client.get("/latest/", {"type": "video", "cat": "architecture"}).content.decode()
        self.assertEqual(card_titles(html), [])
        self.assertIn("아직 이 분류에 올라온 동영상/쇼츠가 없습니다.", html)

    def test_pages_hold_twelve_cards(self):
        for index in range(14):
            make_post(f"추가 글 {index}", "construction_tech", days_ago=10 + index)
        first = self.client.get("/latest/", {"cat": "architecture"}).content.decode()
        second = self.client.get("/latest/", {"cat": "architecture", "page": 2}).content.decode()
        self.assertEqual(len(card_titles(first)), 12)
        self.assertEqual(len(card_titles(second)), 3)
        self.assertIn('href="?cat=architecture&amp;page=2"', first)


class HomeMoreLinkTests(TestCase):
    def test_more_links_open_the_content_list(self):
        html = self.client.get("/").content.decode()
        self.assertIn('<a href="/latest/" class="cblx-latest-more-mobileclean" data-cbl-latest-more>', html)
        self.assertIn('more.href="/latest/?cat="', html)
        self.assertIn('href="/latest/?type=video&amp;cat=all" data-cbl-video-more', html)
        self.assertNotIn("openCblVideoLibrary('video')\">더보기", html)


class SearchTests(TestCase):
    def test_html_tags_in_the_body_do_not_match(self):
        make_post("공정표 작성", content='<div class="cbl-ai-human-style"><p>공정 관리</p></div>')
        html = self.client.get("/search/", {"q": "div"}).content.decode()
        self.assertIn("검색 결과 <b>0개</b>", html)
        html = self.client.get("/search/", {"q": "공정 관리"}).content.decode()
        self.assertEqual(card_titles(html), ["공정표 작성"])

    def test_bim_matches_the_bim_group_in_any_case(self):
        make_post("모델 검토 순서", "bim", days_ago=1)
        make_post("드론 측량", "construction_tech", days_ago=2)
        upper = card_titles(self.client.get("/search/", {"q": "BIM"}).content.decode())
        lower = card_titles(self.client.get("/search/", {"q": "bim"}).content.decode())
        self.assertEqual(upper, ["모델 검토 순서"])
        self.assertEqual(upper, lower)

    def test_every_word_must_appear_and_title_hits_come_first(self):
        make_post("콘크리트 양생 기간", content="겨울 관리", days_ago=5)
        make_post("현장 점검표", content="콘크리트 양생 일정을 적는다", days_ago=1)
        make_post("콘크리트 단가", content="단가표", days_ago=0)
        html = self.client.get("/search/", {"q": "콘크리트 양생"}).content.decode()
        self.assertEqual(card_titles(html), ["콘크리트 양생 기간", "현장 점검표"])

    def test_unpublished_posts_are_not_found(self):
        make_post("비공개 메모", is_published=False)
        html = self.client.get("/search/", {"q": "비공개"}).content.decode()
        self.assertIn("검색 결과가 없습니다.", html)

    def test_results_are_paged_and_keep_the_query(self):
        for index in range(13):
            make_post(f"철근 배근 {index}", days_ago=index)
        html = self.client.get("/search/", {"q": "철근"}).content.decode()
        self.assertEqual(len(card_titles(html)), 12)
        self.assertIn("검색 결과 <b>13개</b>", html)
        self.assertIn('href="?q=%EC%B2%A0%EA%B7%BC&amp;page=2"', html)

    def test_empty_search_shows_recent_posts(self):
        make_post("최근 글 하나")
        html = self.client.get("/search/").content.decode()
        self.assertIn("최근 올라온 글", html)
        self.assertEqual(card_titles(html), ["최근 글 하나"])


class NewPostNoticeTests(TestCase):
    def test_bell_lists_recent_public_posts(self):
        newest = make_post("새 공정 글", "construction_work", days_ago=0)
        make_post("BIM 영상", "bim", post_type="video", youtube_url="https://youtu.be/x", days_ago=1)
        make_post("숨긴 글", is_published=False)
        html = self.client.get("/about/").content.decode()
        panel = html[html.index('id="cblNoticePanel"'):html.index("CBL_NEW_POST_NOTICE_START")]
        self.assertIn("새 공정 글", panel)
        self.assertIn("오늘", panel)
        self.assertIn("동영상", panel)
        self.assertNotIn("숨긴 글", panel)
        self.assertIn(f'data-latest="{int(newest.created_at.timestamp())}"', html)
        self.assertIn('href="/latest/">최신 콘텐츠 전체 보기', panel)

    def test_bell_without_posts_says_so(self):
        html = self.client.get("/about/").content.decode()
        self.assertIn('data-latest="0"', html)
        self.assertIn("아직 등록된 글이 없습니다.", html)


class ContactEmailTests(TestCase):
    def test_contact_pages_use_the_site_address(self):
        for path in ("/contact/", "/terms/", "/privacy/", "/about/"):
            html = self.client.get(path).content.decode()
            self.assertIn("abchickend@gmail.com", html, path)
            self.assertNotIn("pminki3@gmail.com", html, path)
            self.assertNotIn("chickenbananalab@gmail.com", html, path)
