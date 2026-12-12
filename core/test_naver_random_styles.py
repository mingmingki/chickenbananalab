from types import SimpleNamespace
from bs4 import BeautifulSoup
from django.test import SimpleTestCase
from core import naver_export

class RandomNaverStylesTests(SimpleTestCase):
    def test_five_distinct_styles_preserve_content(self):
        post = SimpleNamespace(title="복사에서 제외할 제목", thumbnail="cover.png", tag_list=["테스트"],
            content='<h2>소제목</h2><p>본문 <mark>중요</mark> <a href="https://example.com">출처</a></p><p class="cbl-ai-emphasis-box">핵심</p><figure><img src="/media/body.png"><figcaption>사진 설명</figcaption></figure><table><tr><th>항목</th><th>값</th></tr><tr><td>이름</td><td>내용</td></tr></table>')
        data = naver_export.build(post, "https://www.example.com")
        variants = data["variants"]
        self.assertEqual(len(variants), 5)
        self.assertEqual(len({v["id"] for v in variants}), 5)
        self.assertEqual(len({v["html"] for v in variants}), 5)
        base = BeautifulSoup(data["html"], "html.parser")
        for v in variants:
            soup = BeautifulSoup(v["html"], "html.parser")
            self.assertEqual(soup.get_text(), base.get_text())
            self.assertEqual([a["href"] for a in soup.find_all("a")], [a["href"] for a in base.find_all("a")])
            self.assertEqual([i["src"] for i in soup.find_all("img")], ["https://www.example.com/media/body.png"])
            self.assertEqual(len(soup.find_all("tr")), 2)
            self.assertIn("font-size:", soup.h2["style"])
            self.assertIn("bgcolor", soup.th.attrs)
            self.assertNotIn("cover.png", v["html"])
            self.assertNotIn(post.title, v["html"])
        self.assertEqual(len({BeautifulSoup(v["html"], "html.parser").th["bgcolor"] for v in variants}), 5)
