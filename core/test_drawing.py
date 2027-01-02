"""ABCHICKEND DRAWING: the public page, the login gate, and the files the drawing page asks for."""
import json
import re
import zlib
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import TestCase

from .drawing_views import FONTS, SCRIPTS, VERSION
from .site_language import EN_TEXT, has_hangul

FOLDER = Path(__file__).resolve().parent / "static/core/drawing"


def static_name(url):
    return url.split("?")[0].split("/static/", 1)[1]


class DrawingPageTests(TestCase):
    def setUp(self):
        self.member = get_user_model().objects.create_user("painter", password="painter-pass-1")

    def test_intro_is_public_and_login_returns_to_the_drawing_page(self):
        response = self.client.get("/drawing/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('data-qi-authenticated="false"', html)
        self.assertIn('data-qi-start-url="/drawing/app/"', html)
        self.assertIn('name="next" value="/drawing/app/"', html)
        self.assertIn("/accounts/google/login/?next=%2Fdrawing%2Fapp%2F", html)

    def test_every_picture_of_the_intro_exists(self):
        html = self.client.get("/drawing/").content.decode()
        pictures = set(re.findall(r'(/static/core/drawing/[^"?]+)', html))
        self.assertGreaterEqual(len(pictures), 9)
        for url in pictures:
            self.assertIsNotNone(finders.find(static_name(url)), url)

    def test_drawing_page_needs_login(self):
        response = self.client.get("/drawing/app/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/accounts/login/?next=/drawing/app/")

    def test_member_gets_the_page_with_every_file(self):
        self.client.force_login(self.member)
        response = self.client.get("/drawing/app/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        html = response.content.decode()
        self.assertIn("noindex", html)
        order = re.findall(r'<script defer src="/static/core/drawing/(\w+)\.js\?v=' + VERSION, html)
        self.assertEqual(order, list(SCRIPTS))
        for url in set(re.findall(r'(/static/core/[^"\'?\s]+)', html)):
            if "*" not in url:
                self.assertIsNotNone(finders.find(static_name(url)), url)
        for name in FONTS:
            self.assertIn(f"fonts/{name}.woff2", html)

    def test_every_place_has_names_a_picture_and_its_shape(self):
        code = (FOLDER / "places.js").read_text(encoding="utf-8")
        ids = re.findall(r'"id":\s*"([a-z0-9_]+)"', code, flags=re.I)
        self.assertEqual(len(ids), 92)
        self.assertEqual(len(set(ids)), 92)
        self.assertEqual({p.stem for p in (FOLDER / "places").glob("*.webp")}, set(ids))
        # 장소의 모양은 raw deflate로 줄인 WebAssembly다(place-worker.js가 푼다).
        shape = zlib.decompress((FOLDER / "places/places.bin").read_bytes(), -15)
        self.assertEqual(shape[:8], b"\0asm\x01\0\0\0")
        signs = json.loads((FOLDER / "places/signs.json").read_text(encoding="utf-8"))
        self.assertGreater(len(signs["en"]), 100)
        for words in signs.values():
            self.assertEqual(len(words), len(signs["en"]))
        self.client.force_login(self.member)
        html = self.client.get("/drawing/app/").content.decode()
        for name in ("place-worker.js", "places/places.bin", "places/signs.json", "places/*.webp"):
            self.assertIn(f"/static/core/drawing/{name}?v={VERSION}", html)

    def test_movement_has_its_files_and_every_text_in_english(self):
        # 인물을 그리고 관절을 움직이는 계산은 raw deflate로 줄인 WebAssembly다(figure-worker.js가 푼다).
        code = zlib.decompress((FOLDER / "figures/figures.bin").read_bytes(), -15)
        self.assertEqual(code[:8], b"\0asm\x01\0\0\0")
        self.client.force_login(self.member)
        html = self.client.get("/drawing/app/").content.decode()
        for name in ("drawing/figure-worker.js", "drawing/figures/figures.bin", "drawing/film-worker.js", "cut/vendor/mediabunny.js"):
            self.assertIn(f"/static/core/{name}?v={VERSION}", html)
        words = (FOLDER / "words.js").read_text(encoding="utf-8")
        names = (FOLDER / "figures.js").read_text(encoding="utf-8")
        lists = re.findall(r"AB\.(?:folk|routines|moves|falls|lenses) = (\[\[.*?\]\]);", names)
        self.assertEqual(len(lists), 5)
        korean = re.findall(r"\['\w+', '([^']+)'", "".join(lists))
        self.assertGreater(len(korean), 50)
        for text in korean + ["움직임", "캐릭터 넣기", "이 레이어 움직이기", "GIF · 영상으로 저장"]:
            self.assertIn(f"'{text}': '", words, text)

    def test_pose_figure_and_things_have_their_files_and_english(self):
        code = zlib.decompress((FOLDER / "dolls/dolls.bin").read_bytes(), -15)
        self.assertEqual(code[:8], b"\0asm\x01\0\0\0")
        table = (FOLDER / "dolls.js").read_text(encoding="utf-8")
        table = re.search(r"AB\.dollNames = (\{.*?\n  \});", table, flags=re.S).group(1)
        names = json.loads(re.sub(r"^  (\w+):", r'"\1":', table, flags=re.M))
        self.assertEqual([len(names[k]) for k in ("kinds", "poses", "duos", "things")], [4, 28, 6, 93])
        self.assertEqual(len({t[0] for t in names["things"]}), 93)
        for row in names["kinds"] + names["hands"] + names["poses"] + names["duos"] + names["shelves"] + names["things"]:
            self.assertTrue(has_hangul(row[1]) and row[2] and not has_hangul(row[2]), row)
        pictures = {f"pose-{k[0]}" for k in names["kinds"]} | {"pairs"} | {f"things-{s[0]}" for s in names["shelves"]}
        self.assertEqual({p.stem for p in (FOLDER / "dolls").glob("*.webp")}, pictures)
        self.client.force_login(self.member)
        html = self.client.get("/drawing/app/").content.decode()
        for name in ("dolls/dolls.bin", "dolls/*.webp"):
            self.assertIn(f"/static/core/drawing/{name}?v={VERSION}", html)
        words = (FOLDER / "words.js").read_text(encoding="utf-8")
        used = set()
        for name in ("doll.js", "dollview.js"):
            used |= {t for t in re.findall(r"T\('([^']+)'\)", (FOLDER / name).read_text(encoding="utf-8")) if has_hangul(t)}
        self.assertGreater(len(used), 60)
        self.assertEqual(sorted(t for t in used if f"'{t}': " not in words), [])

    def test_panels_and_webtoon_have_every_text_in_english(self):
        words = (FOLDER / "words.js").read_text(encoding="utf-8")
        used = set()
        for name in ("cuts.js", "toon.js", "toonview.js"):
            used |= {t for t in re.findall(r"T\('([^']+)'\)", (FOLDER / name).read_text(encoding="utf-8")) if has_hangul(t)}
        self.assertGreater(len(used), 90)
        self.assertEqual(sorted(t for t in used if f"'{t}': " not in words), [])
        styles = re.search(r"AB\.cutStyles = \[(.*?)\n  \];", (FOLDER / "cuts.js").read_text(encoding="utf-8"), flags=re.S).group(1)
        names = re.findall(r"\{ko: '([^']+)'", styles)
        self.assertEqual([len(names), len(set(names))], [20, 20])
        self.assertEqual([t for t in names if f"'{t}': " not in words], [])

    def test_balloons_sounds_and_marks_have_every_text_in_english(self):
        words = (FOLDER / "words.js").read_text(encoding="utf-8")
        table = (FOLDER / "comic.js").read_text(encoding="utf-8")
        used = {t for t in re.findall(r"T\('([^']+)'\)", table + (FOLDER / "comicview.js").read_text(encoding="utf-8")) if has_hangul(t)}
        self.assertGreater(len(used), 20)
        self.assertEqual(sorted(t for t in used if f"'{t}': " not in words), [])
        names = {}
        for name, count in (("balloons", 19), ("wordLooks", 20)):
            part = re.search(rf"AB\.{name} = \[(.*?)\n  \];", table, flags=re.S).group(1)
            names[name] = re.findall(r"\{id: '(\w+)', ko: '([^']+)'", part)
            self.assertEqual([len(names[name]), len(dict(names[name]))], [count, count])
        marks = re.findall(r"^    (\w+): \{ko: '([^']+)'", re.search(r"AB\.marks = \{(.*?)\n  \};", table, flags=re.S).group(1), flags=re.M)
        self.assertEqual(len(marks), 33)
        self.assertEqual([k for _, k in names["balloons"] + names["wordLooks"] + marks if f"'{k}': " not in words], [])
        # 효과음은 말마다 제 영어를 갖고 있고, 준비된 꾸미기만 쓴다.
        sounds = re.search(r"AB\.sounds = \[(.*?)\n  \];", table, flags=re.S).group(1)
        self.assertEqual([k for k in re.findall(r"^    \['\w+', '([^']+)', \[", sounds, flags=re.M) if f"'{k}': " not in words], [])
        sounds = re.findall(r"\['([^']+)', '([^']+)', '(\w+)'\]", sounds)
        self.assertEqual(len(sounds), 62)
        self.assertEqual([s for s in sounds if not has_hangul(s[0]) or has_hangul(s[1]) or s[2] not in dict(names["wordLooks"])], [])

    def test_examples_are_there_and_the_guide_has_every_text_in_english(self):
        words = (FOLDER / "words.js").read_text(encoding="utf-8")
        code = (FOLDER / "samples.js").read_text(encoding="utf-8")
        rows = re.findall(r"\{id: '(\w+)', file: '([\w.]+)', size: (\d+), ko: '([^']+)', note: '([^']+)', name: '([^']+)'", code)
        self.assertEqual([r[0] for r in rows], ["toon", "four", "move", "reel", "stand", "paint"])
        for key, name, size, *_ in rows:
            self.assertEqual((FOLDER / "samples" / name).stat().st_size, int(size), name)
            self.assertTrue((FOLDER / f"samples/{key}.webp").is_file(), key)
        guide = (FOLDER / "lesson.js").read_text(encoding="utf-8")
        steps = re.findall(r"\btext: '([^']+)'", guide) + [t for pair in re.findall(r"\btext: \['([^']+)', '([^']+)'\]", guide) for t in pair]
        self.assertGreater(len(steps), 35)
        names = re.findall(r"\{id: '\w+', icon: '\w+', ko: '([^']+)', note: '([^']+)'", guide)
        self.assertEqual(len(names), 10)
        used = set(steps) | {t for n in names for t in n} | {t for r in rows for t in r[3:5]}
        used |= {t for t in re.findall(r"T\('([^']+)'\)", code + guide) if has_hangul(t)}
        self.assertEqual(sorted(t for t in used if f"'{t}': " not in words), [])
        self.assertEqual([r[5] for r in rows if has_hangul(r[5])], [])
        self.client.force_login(self.member)
        html = self.client.get("/drawing/app/").content.decode()
        for name in ("samples/*", "samples/*.webp", "samples.js", "lesson.js"):
            self.assertIn(f"/static/core/drawing/{name}?v={VERSION}", html)

    def test_folders_flats_and_references_have_every_text_in_english(self):
        words = (FOLDER / "words.js").read_text(encoding="utf-8")
        used = set()
        for name in ("stack.js", "layerview.js", "flats.js", "refer.js"):
            used |= {t for t in re.findall(r"T\('([^']+)'\)", (FOLDER / name).read_text(encoding="utf-8")) if has_hangul(t)}
        tones = re.search(r"AB\.flatTones = (.*?)\n", (FOLDER / "flats.js").read_text(encoding="utf-8")).group(1)
        used |= {t for t in re.findall(r"'([^']+)'", tones) if has_hangul(t)}
        self.assertGreater(len(used), 60)
        self.assertEqual(sorted(t for t in used if f"'{t}': " not in words), [])
        self.client.force_login(self.member)
        html = self.client.get("/drawing/app/").content.decode()
        spots = [html.index(f"/static/core/drawing/{n}.js?v={VERSION}") for n in ("easel", "stack", "layerview", "flats", "refer", "app")]
        self.assertEqual(spots, sorted(spots))

    def test_line_tool_has_its_files_and_every_text_in_english(self):
        words = (FOLDER / "words.js").read_text(encoding="utf-8")
        tool = (FOLDER / "linetool.js").read_text(encoding="utf-8")
        modes = re.search(r"AB\.lineModes = (.*?)\n", tool).group(1)
        names = {t for t in re.findall(r"'([^']+)'", modes) if has_hangul(t)}
        self.assertTrue({"당기기", "고르기", "선 지우기", "잇기"} <= names)
        app = (FOLDER / "app.js").read_text(encoding="utf-8")
        bar = app[app.index("    lineBar: function"):]
        bar = bar[:bar.index("\n    },\n")]
        names |= {t for t in re.findall(r"'([^'\n]+)'", bar) if has_hangul(t)}
        names |= {t for t in re.findall(r"T\('([^']+)'\)", tool + (FOLDER / "lines.js").read_text(encoding="utf-8")) if has_hangul(t)}
        self.assertGreater(len(names), 30)
        self.assertEqual(sorted(t for t in names if f"'{t}': " not in words), [])
        self.client.force_login(self.member)
        html = self.client.get("/drawing/app/").content.decode()
        spots = [html.index(f"/static/core/drawing/{n}.js?v={VERSION}") for n in ("easel", "stack", "lines", "linetool", "lesson", "app")]
        self.assertEqual(spots, sorted(spots))

    def test_animation_has_its_files_and_every_text_in_english(self):
        words = (FOLDER / "words.js").read_text(encoding="utf-8")
        used = set()
        for name in ("reel.js", "reelview.js", "tween.js", "film.js"):
            code = re.sub(r"^\s*(//|/\*| {3}).*$", lambda m: "" if m.group(1) != "   " else m.group(0), (FOLDER / name).read_text(encoding="utf-8"), flags=re.M)
            used |= {t for t in re.findall(r"'((?:[^'\\\n]|\\.)*)'", code) if has_hangul(t)}
        # 영어에서는 말의 차례가 달라 따로 잇는 조각들
        used -= {"번째 장", "과 ", " 사이", "이름이 ‘", "’인 레이어 ", "개"}
        self.assertGreater(len(used), 90)
        self.assertEqual(sorted(t for t in used if f"'{t}': " not in words), [])
        formats = re.search(r"AB\.reelFormats = (.*?);\n", (FOLDER / "brush.js").read_text(encoding="utf-8"), flags=re.S).group(1)
        names = [t for t in re.findall(r"'([^']+)'", formats) if has_hangul(t)]
        self.assertEqual(len(names), 3)
        self.assertEqual([t for t in names if f"'{t}': " not in words], [])
        for name in ("move-reel.mp4", "move-reel.webp", "pc-reel.webp", "phone-reel.webp", "reel-1.webp", "reel-5.webp"):
            self.assertTrue((FOLDER / "intro" / name).is_file(), name)
        self.client.force_login(self.member)
        html = self.client.get("/drawing/app/").content.decode()
        spots = [html.index(f"/static/core/drawing/{n}.js?v={VERSION}") for n in ("easel", "stack", "lines", "reel", "tween", "film", "reelview", "lesson", "app")]
        self.assertEqual(spots, sorted(spots))

    def test_no_easel_data_hides_a_method_of_the_same_name(self):
        # 웹툰의 위아래 그림(k.beside)과 할 일(beside: function)이 같은 이름이라 칸과 말풍선을 못 넣은 일이 있었다.
        own = "".join((FOLDER / n).read_text(encoding="utf-8") for n in ("easel.js", "stack.js", "lines.js", "reel.js", "tween.js"))
        methods = {"reel"} | set(re.findall(r"\b(\w+): function", own)) | set(re.findall(r"^  E\.(\w+) = function", own, flags=re.M)) | set(re.findall(r"^    (\w+): \{get: function", own, flags=re.M))
        self.assertTrue({"add", "makeFolder", "nextTo", "veil", "linesOf", "recall", "turnTo", "span", "tween"} <= methods)
        data = set(re.findall(r"\bthis\.(\w+) = (?!=)", own))
        for path in FOLDER.glob("*.js"):
            data |= set(re.findall(r"\b(?:k|easel)\.(\w+) = (?!=)", path.read_text(encoding="utf-8")))
        self.assertIn("beside", data)
        self.assertEqual(methods & data, set())

    def test_no_desk_data_hides_a_method_of_the_same_name(self):
        # 물건(this.home)과 할 일(home: function)이 같은 이름이면 그 할 일을 부를 때 멈춘다.
        code = (FOLDER / "app.js").read_text(encoding="utf-8")
        methods = set(re.findall(r"^    (\w+): function", code, flags=re.M))
        self.assertIn("home", methods)
        self.assertEqual(methods & set(re.findall(r"\b(?:this|d)\.(\w+) = (?!=)", code)), set())

    def test_no_two_shaders_share_a_name(self):
        # 같은 이름을 다시 쓰면 앞의 도구가 조용히 망가진다.
        base = (FOLDER / "shaders.js").read_text(encoding="utf-8")
        used = re.findall(r"^    (\w+): \[", base, flags=re.M)
        added = re.findall(r"(?:Object\.assign\(AB\.shaders, \{|^    |, )(\w+): \[\w+_VS", (FOLDER / "show.js").read_text(encoding="utf-8"), flags=re.M)
        self.assertIn("bent", used)
        self.assertEqual(added, ["jointed", "punch", "flake"])
        self.assertEqual(set(used) & set(added), set())
        later = re.findall(r"^  AB\.shaders\.(\w+) = ", "".join(p.read_text(encoding="utf-8") for p in sorted(FOLDER.glob("*.js"))), flags=re.M)
        self.assertIn("ghost", later)
        self.assertEqual([len(later), set(later) & set(used + added)], [len(set(later)), set()])

    def test_pictures_never_go_to_the_server(self):
        for path in FOLDER.glob("*.js"):
            code = path.read_text(encoding="utf-8")
            for word in ("XMLHttpRequest", "sendBeacon", "WebSocket", "method: 'POST'", 'method: "POST"', "FormData"):
                self.assertNotIn(word, code, path.name)
        self.client.force_login(self.member)
        self.assertEqual(self.client.post("/drawing/app/").status_code, 405)

    def test_home_card_opens_the_intro_or_the_drawing_page(self):
        def card():
            html = self.client.get("/").content.decode()
            return html[html.index("cbl-svc-card--drawing"):html.index("cbl-svc-card--pc")]
        self.assertIn('class="cbl-svc-btn" href="/drawing/"', card())
        self.client.force_login(self.member)
        self.assertIn('class="cbl-svc-btn" href="/drawing/app/"', card())

    def test_sitemap_has_the_intro_only(self):
        xml = "".join(self.client.get(u).content.decode() for u in self.sitemaps())
        self.assertIn("/drawing/</loc>", xml)
        self.assertNotIn("/drawing/app/", xml)

    def sitemaps(self):
        first = self.client.get("/sitemap.xml").content.decode()
        return ["/sitemap.xml"] + [re.sub(r"^https?://[^/]+", "", u) for u in re.findall(r"<loc>([^<]+\.xml[^<]*)</loc>", first)]

    def test_every_korean_text_of_the_intro_has_english(self):
        html = self.client.get("/drawing/").content.decode()
        part = html[html.index('<div class="qi dw"'):html.index("core/js/quantity_intro.js")]
        part = re.sub(r"<!--.*?-->|<svg.*?</svg>", "", part, flags=re.S)
        texts = [" ".join(t.split()) for t in re.findall(r">([^<>]+)<", part)]
        texts += re.findall(r'(?:alt|aria-label)="([^"]+)"', part)
        missing = sorted({t for t in texts if has_hangul(t) and t.replace("&#x27;", "'") not in EN_TEXT})
        self.assertEqual(missing, [])
