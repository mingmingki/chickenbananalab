"""카테고리 화면(2026-12-17 개편): 모든 카테고리가 같은 틀을 쓰고, 한 글은 한 번만 보인다."""
import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from . import category_hub
from .models import HomeProgramDownload, Post

NO_SUBSCRIPTIONS = {"items": [], "error": "", "message": "", "updated_at": "", "total_count": 0}


def subscription(name, **extra):
    return {
        "name": name, "region": "경기", "address": "경기도 시흥시", "supply_count": "301", "announcement": "12.11",
        "special": "12.21", "rank1": "12.22", "rank2": "12.23", "winner": "12.30", "status": "접수중",
        "status_code": "open", "url": "https://www.applyhome.co.kr/x", "constructor": "", **extra,
    }


def make_post(title, category, days_ago=0, **extra):
    post = Post.objects.create(title=title, category=category, content="본문", is_published=extra.pop("is_published", True), **extra)
    Post.objects.filter(pk=post.pk).update(created_at=timezone.now() - timedelta(days=days_ago))
    return post


def titles(html):
    return re.findall(r'<a class="ct-post[^"]*"[^>]*>.*?<h3>(.*?)</h3>', html, re.S)


def tabs(html):
    block = re.search(r'<div class="ct-tabs">(.*?)</div>', html, re.S)
    return re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', block.group(1)) if block else []


class CategoryPageTests(TestCase):
    def setUp(self):
        patcher = mock.patch("core.views.get_latest_subscription_items", return_value=dict(NO_SUBSCRIPTIONS))
        self.subscriptions = patcher.start()
        self.addCleanup(patcher.stop)

    def html(self, path, **params):
        response = self.client.get(path, params)
        self.assertEqual(response.status_code, 200, path)
        return response.content.decode()

    def test_every_category_uses_the_same_frame(self):
        for path in (
            "/architecture/", "/construction-work/", "/construction-tech/", "/construction-realestate/",
            "/bim/", "/tech/", "/program/", "/realestate/", "/finance/", "/life/",
        ):
            html = self.html(path)
            self.assertIn('<header class="ct-hero">', html, path)
            self.assertEqual(len(re.findall(r"<h1>", html)), 1, path)
            self.assertNotIn("05:47", html, path)  # 예전 화면이 모든 영상에 붙이던 가짜 재생 시간

    def test_hub_lists_each_post_once_newest_first(self):
        make_post("현장 글", "construction_work", 1)
        make_post("기술 글", "construction_tech", 2)
        make_post("부동산 글", "construction_real", 3)
        make_post("레빗 글", "bim")
        make_post("숨긴 글", "construction_work", is_published=False)
        self.assertEqual(titles(self.html("/architecture/")), ["현장 글", "기술 글", "부동산 글"])

    def test_construction_tabs_link_to_their_own_pages(self):
        make_post("현장 글", "construction_work", 1)
        make_post("기술 글", "construction_tech", 2)
        html = self.html("/construction-tech/")
        self.assertEqual(titles(html), ["기술 글"])
        # 글이 없는 건설부동산 탭은 나오지 않는다.
        self.assertEqual(tabs(html), [("/architecture/", "전체"), ("/construction-work/", "건설실무"), ("/construction-tech/", "건설기술")])
        self.assertIn('<a href="/construction-tech/" class="is-active" aria-current="page">건설기술</a>', html)

    def test_bim_tabs_filter_on_the_same_page(self):
        make_post("레빗 글", "bim", 1)
        make_post("공정 글", "four_d_five_d", 2)
        html = self.html("/bim/")
        self.assertEqual(titles(html), ["레빗 글", "공정 글"])
        self.assertEqual(tabs(html), [("/bim/", "전체"), ("/bim/?section=bim", "REVIT/BIM"), ("/bim/?section=four_d_five_d", "4D/5D")])
        self.assertEqual(titles(self.html("/bim/", section="four_d_five_d")), ["공정 글"])
        self.assertEqual(titles(self.html("/bim/", section="program")), ["레빗 글", "공정 글"])

    def test_one_kind_of_post_needs_no_tabs(self):
        make_post("레빗 글", "bim")
        self.assertEqual(tabs(self.html("/bim/")), [])

    def test_pages_keep_the_chosen_tab(self):
        for number in range(category_hub.PER_PAGE + 2):
            make_post(f"공정 {number}", "four_d_five_d", number)
        make_post("레빗 글", "bim", 50)
        first = self.html("/bim/", section="four_d_five_d")
        self.assertEqual(len(titles(first)), category_hub.PER_PAGE)
        self.assertIn('href="?section=four_d_five_d&amp;page=2"', first)
        second = self.html("/bim/", section="four_d_five_d", page=2)
        self.assertEqual(titles(second), [f"공정 {category_hub.PER_PAGE}", f"공정 {category_hub.PER_PAGE + 1}"])

    def test_empty_category_points_to_the_latest_posts(self):
        html = self.html("/tech/")
        self.assertIn("아직 올라온 글이 없어요", html)
        self.assertIn('class="ct-line-btn" href="/latest/"', html)
        self.assertNotIn("동영상/쇼츠</h2>", html)

    def test_videos_have_their_own_section(self):
        make_post("레빗 글", "bim", 1)
        html = self.html("/bim/")
        self.assertNotIn('id="ctVideoTitle"', html)
        for number in range(category_hub.VIDEO_LIMIT + 1):
            make_post(f"영상 {number}", "bim", number, post_type="video", youtube_url="https://youtu.be/x")
        html = self.html("/bim/")
        self.assertIn('id="ctVideoTitle"', html)
        self.assertEqual(titles(html), ["레빗 글"] + [f"영상 {number}" for number in range(category_hub.VIDEO_LIMIT)])
        self.assertIn('href="/latest/?type=video&amp;cat=bim"', html)

    def test_subscription_schedule(self):
        self.subscriptions.return_value = {
            **NO_SUBSCRIPTIONS, "updated_at": "12.17 02:05",
            "items": [subscription(f"단지 {number}") for number in range(9)],
        }
        for path, expected in (("/architecture/", 6), ("/construction-realestate/", 6), ("/realestate/", 9)):
            html = self.html(path)
            self.assertEqual(html.count('<span class="ct-status open">접수중</span>'), expected, path)
            self.assertIn("12.17 02:05 기준", html)
        self.assertNotIn("아파트 청약 일정", self.html("/construction-work/"))

    def test_subscription_failure_shows_the_message(self):
        self.subscriptions.return_value = {**NO_SUBSCRIPTIONS, "error": "청약정보를 불러오지 못했습니다."}
        self.assertIn("청약정보를 불러오지 못했습니다.", self.html("/architecture/"))

    def test_program_downloads_for_visitors_and_staff(self):
        HomeProgramDownload.objects.create(title="ABCHICKEND PDF_Windows", file="home_programs/a.exe", is_public=True, order=1)
        HomeProgramDownload.objects.create(title="숨긴 프로그램", file="home_programs/b.exe", is_public=False, order=2)
        HomeProgramDownload.objects.create(title="파일 없는 프로그램", is_public=True, order=3)
        html = self.html("/program/")
        self.assertIn('<strong>ABCHICKEND PDF</strong><span class="ct-os">Windows</span>', html)
        self.assertIn("/media/home_programs/a.exe", html)
        self.assertNotIn("숨긴 프로그램", html)
        self.assertNotIn("파일 없는 프로그램", html)
        self.assertNotIn("글 올리기", html)

        self.client.force_login(User.objects.create_user("staff", is_staff=True))
        html = self.html("/program/")
        self.assertIn("숨긴 프로그램", html)
        self.assertIn('<span class="ct-nofile">파일 없음</span>', html)
        self.assertIn('href="/post/add/?category=program">글 올리기</a>', html)

    def test_program_title_split(self):
        self.assertEqual(category_hub.split_program_title("ChickenBananaLabZIP_macOS"), ("ChickenBananaLabZIP", "macOS"))
        self.assertEqual(category_hub.split_program_title("my_tool"), ("my_tool", ""))
