"""ABCHICKEND CUT 웹판: 소개 화면, 로그인, 편집기 화면이 부르는 파일, 편집 내용 저장, 무료·구독 문."""
import json
import re
import uuid
from datetime import timedelta
from pathlib import Path
from unittest import mock

from allauth.socialaccount.models import SocialApp
from django.contrib.auth import get_user_model
from django.contrib.sites.models import Site
from django.contrib.staticfiles import finders
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from . import cut_views
from .program_access import access
from .program_models import CutFilm, ProgramMember
from .site_language import EN_PATTERNS, EN_TEXT, has_hangul

FOLDER = Path(__file__).resolve().parent / "static/core/cut"
User = get_user_model()


def static_name(url):
    return url.split("?")[0].split("/static/", 1)[1]


def in_english(text):
    text = text.replace("&#x27;", "'")
    return text in EN_TEXT or any(re.match(p, text) for p, _ in EN_PATTERNS)


class CutPageTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("editor", password="editor-pass-1")

    def page(self, url="/cut/"):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_intro_is_public_and_every_login_opens_the_editor(self):
        html = self.page()
        self.assertIn("/accounts/google/login/?next=%2Fcut%2Fstudio%2F", html)
        self.assertIn('name="next" value="/cut/studio/"', html)
        self.assertIn("next=%2Fcut%2Fstudio%2F", re.search(r'class="ci-new" href="([^"]+)"', html).group(1))
        self.client.force_login(self.member)
        html = self.page()
        self.assertIn('href="/cut/studio/">편집기 열기', html)
        self.assertNotIn("Google로 계속하기", html)
        self.assertFalse(ProgramMember.objects.exists())  # 보기만 한 것은 쓴 것으로 세지 않는다

    def test_every_file_of_the_intro_exists(self):
        files = set(re.findall(r'(/static/core/cut/[^"?]+)', self.page()))
        self.assertGreaterEqual(len(files), 22)
        for url in files:
            self.assertIsNotNone(finders.find(static_name(url)), url)

    def test_password_login_goes_straight_to_the_editor(self):
        response = self.client.post("/accounts/login/", {
            "username": "editor", "password": "editor-pass-1", "next": "/cut/studio/"})
        self.assertRedirects(response, "/cut/studio/")

    def test_editor_needs_login(self):
        response = self.client.get("/cut/studio/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/accounts/login/?next=/cut/studio/")

    def test_editor_page_has_every_file(self):
        self.client.force_login(self.member)
        response = self.client.get("/cut/studio/")
        self.assertIn("no-store", response["Cache-Control"])
        html = response.content.decode()
        self.assertIn("noindex", html)
        names = json.loads(re.search(r'<script type="importmap">(.*?)</script>', html, re.S).group(1))["imports"]
        for url in list(names.values()) + re.findall(r'(/static/core/[^"\'?\s]+)', html):
            if not url.endswith(("/", "/*")):
                self.assertIsNotNone(finders.find(static_name(url)), url)
        asked = set()
        for path in (FOLDER / "js").glob("*.js"):
            asked |= set(re.findall(r'(?:from|import)\s*\(?\s*"(@?[a-z][^"]*)"', path.read_text(encoding="utf-8")))
        self.assertTrue({"@cut/app", "@cut/model"} <= asked | set(names))
        self.assertEqual({a for a in asked if a.startswith("@cut/")} - set(names), set())
        self.assertEqual(ProgramMember.objects.get(user=self.member).program, "cut")

    def test_app_information_for_installing(self):
        response = self.client.get("/cut/app.webmanifest")
        self.assertEqual(response["Content-Type"], "application/manifest+json")
        data = json.loads(response.content)
        self.assertEqual((data["start_url"], data["scope"]), ("/cut/studio/", "/cut/"))
        for icon in data["icons"]:
            self.assertIsNotNone(finders.find(static_name(icon["src"])), icon["src"])

    def test_numbers_on_the_intro_match_the_lists_of_the_editor(self):
        code = (FOLDER / "js/data.js").read_text(encoding="utf-8")

        def rows(name):
            body = re.search(r"export const " + name + r"=\[\n(.*?)\n?\];", code, re.S).group(1)
            return len([line for line in body.split("\n") if line.strip()])

        def value(name):
            return json.loads(re.search(r"export const " + name + r"=(.*?);?$", code, re.M).group(1))

        self.assertEqual(cut_views.COUNTS, {
            "titles": rows("TITLES"), "lines": rows("LINES_STILL") + rows("LINES_SPOKEN"),
            "stickers": rows("STICKERS"), "fonts": len(value("FONTS")), "looks": rows("LOOKS"),
            "effects": len(value("EFFECTS")), "joins": len(value("JOIN_NAMES")) - 1,
            "boards": rows("BOARDS"), "sounds": len(value("SOUNDS")), "voices": len(self.voices()),
            "songs": len(self.songs()), "templates": len(self.templates()),
            "places": len(self.places()), "themes": len(self.themes()),
            "live": len(self.moving()), "photos": len(self.photos())})
        self.assertEqual(len([p for p in (FOLDER / "stickers").iterdir()]), cut_views.COUNTS["stickers"])

    def voices(self):
        code = (FOLDER / "js/voice.js").read_text(encoding="utf-8")
        return re.findall(r'\["([FM]\d)", "', re.search(r"export const VOICES = (.*?);", code).group(1))

    def places(self):
        """DRAWING 웹판의 입체 배경 이름."""
        code = (FOLDER.parent / "drawing/places.js").read_text(encoding="utf-8")
        return re.findall(r"""[{,]\s*["']?id["']?\s*:\s*["']([a-z]+)["']""", code)

    def moving(self):
        code = (FOLDER / "js/live.js").read_text(encoding="utf-8")
        return [x for x in re.findall(r'^add\("(\w+)", "([^"]+)", "(\w+)"', code, re.M) if x[0] != "grad"]

    def photos(self):
        code = (FOLDER / "js/photos.js").read_text(encoding="utf-8")
        return json.loads(re.search(r"export const PHOTOS = (\[.*\]);", code, re.S).group(1))

    def test_every_photo_can_be_shown_and_its_source_is_known(self):
        code = (FOLDER / "js/photos.js").read_text(encoding="utf-8")
        groups = json.loads(re.search(r"export const PHOTO_GROUPS = (\[.*?\]);", code).group(1))
        photos = self.photos()
        self.assertEqual({x["group"] for x in photos}, {g for g, _ in groups})
        self.assertEqual(len({x["id"] for x in photos}), len(photos))
        for x in photos:
            self.assertTrue(has_hangul(x["name"]) and has_hangul(x["words"]), x["id"])
            self.assertTrue(1000 <= max(x["w"], x["h"]) <= 2400, x["id"])
            self.assertTrue(set(x["fits"].split()) <= set(self.places()) | {"night", "evening", "rain", "winter", "autumn", "any"}, x["id"])
        sources = cut_views.photo_sources()
        self.assertEqual([s["id"] for s in sources], [x["id"] for x in photos])
        for s in sources:
            # Unsplash의 사진은 2017년 6월 4일까지 올라온 것만 CC0이다.
            self.assertRegex(s["proof"], r"^(Commons|Wayback|number) 201[3-7]-\d\d-\d\d$", s["id"])
            self.assertLessEqual(s["proof"].split(" ")[1], "2017-06-04", s["id"])
            self.assertTrue(s["page"].startswith("https://commons.wikimedia.org/wiki/File:") and s["by"], s["id"])
        self.client.force_login(self.member)
        html = self.client.get("/cut/studio/").content.decode()
        self.assertIn("/media/cut-photos/", html)
        self.assertIn("/cut/photos/", html)
        html = self.page("/cut/photos/")
        self.assertIn(f"사진 {len(photos)}장의 원본과 찍은 사람", html)
        self.assertEqual(html.count("https://commons.wikimedia.org/wiki/File:"), len(photos))
        self.assertIn('href="/cut/photos/"', self.page())

    def themes(self):
        code = (FOLDER / "js/story.js").read_text(encoding="utf-8")
        return re.findall(r'^  \{ id: "(\w+)", name:', code, re.M)

    def test_story_knows_every_drawn_place(self):
        # 글로 쇼츠 만들기: 배경 92곳마다 찾는 낱말과 작은 그림이 있어야 한다.
        code = (FOLDER / "js/scene.js").read_text(encoding="utf-8")
        words = re.findall(r'^  ([a-z]+): "', code, re.M)
        self.assertEqual(sorted(words), sorted(self.places()))
        self.assertEqual(sorted(p.stem for p in (FOLDER.parent / "drawing/places").glob("*.webp")), sorted(words))

    def test_editor_knows_where_the_drawn_places_are(self):
        self.client.force_login(self.member)
        html = self.client.get("/cut/studio/").content.decode()
        names = json.loads(re.search(r'<script type="importmap">(.*?)</script>', html, re.S).group(1))["imports"]
        self.assertTrue({"@cut/story", "@cut/scene", "@cut/place"} <= set(names))
        address = re.search(r"/static/core/drawing/\*\?v=[\w-]+", html).group(0)
        code = (FOLDER / "js/place.js").read_text(encoding="utf-8")
        used = set(re.findall(r'url\("([\w./-]+)"\)', code)) | {n + ".js" for n in re.findall(r'"([a-z]+)"', re.search(r"opening = \(async(.*)", code).group(1))}
        self.assertTrue({"places.js", "place-worker.js", "places/places.bin"} <= used, used)
        for name in used:
            self.assertIsNotNone(finders.find("core/drawing/" + name), name + " " + address)

    def test_every_voice_has_a_sample(self):
        self.assertEqual({f"{v}.mp3" for v in self.voices()}, {p.name for p in (FOLDER / "voices").iterdir()})
        worker = (FOLDER / "js/voice-worker.js").read_text(encoding="utf-8")
        self.assertEqual(json.loads(re.search(r"VOICES = (\[.*?\])", worker).group(1)), self.voices())

    def test_editor_knows_where_the_voice_files_and_the_terms_are(self):
        self.client.force_login(self.member)
        html = self.client.get("/cut/studio/").content.decode()
        self.assertIn("/media/cut-voice/", html)
        self.assertIn("/cut/voice/", html)
        names = json.loads(re.search(r'<script type="importmap">(.*?)</script>', html, re.S).group(1))["imports"]
        self.assertIn("@cut/voice", names)
        self.assertNotIn("@cut/voice-worker", names)

    def test_terms_of_the_voices(self):
        # 모델의 허가가 정한 이용 제한 (a)~(m) 13가지와 허가서 원문, 바꾼 점을 알린다.
        html = self.page("/cut/voice/")
        banned = re.search(r"<ol>(.*?)</ol>", html, re.S).group(1)
        self.assertEqual(banned.count("<li>"), 13)
        self.assertIn("AI가 만든 목소리라고 밝혀야 합니다", html)
        self.assertIn("8비트로 바꾸었습니다", html)
        licence = re.search(r'/static/(core/cut/vendor/Open-RAIL-M\.txt)', html).group(1)
        self.assertIn("Attachment A", Path(finders.find(licence)).read_text(encoding="utf-8"))
        self.assertIn('href="/cut/voice/"', self.page("/terms/"))
        self.assertIn("AI 목소리로 읽은 글", self.page("/privacy/"))

    def songs(self):
        code = (FOLDER / "js/songs.js").read_text(encoding="utf-8")
        found = re.findall(r'^\{id:"(m\d+)",name:"([^"]+)",group:"(\w+)",say:"([^"]+)",(.*)\},?$', code, re.M)
        self.assertEqual(len(found), code.count("{id:"))
        return found

    def test_every_song_can_be_shown_and_fitted(self):
        groups = re.findall(r'\["(\w+)", "', re.search(
            r"MUSIC_GROUPS = (.*?);", (FOLDER / "js/music.js").read_text(encoding="utf-8")).group(1))
        songs = self.songs()
        self.assertEqual({s[2] for s in songs}, set(groups))
        self.assertEqual(len({s[0] for s in songs}), len(songs))
        self.assertEqual(len({s[1] for s in songs}), len(songs))
        for number, name, _group, say, rest in songs:
            values = dict(re.findall(r'(\w+):"?([\w.]*)"?', rest))
            beats = len(values["beats"]) // 2
            # The last loud beat; a quiet ending of up to about 17 seconds may follow it.
            self.assertTrue(60 < beats < 400 and beats - 48 < int(values["end"]) <= beats, name)
            self.assertEqual(len(values["jumps"]) % 6, 0, name)
            for i in range(0, len(values["jumps"]), 6):
                jump = values["jumps"][i:i + 6]
                self.assertTrue(int(jump[:2], 36) <= beats and int(jump[2:4], 36) <= beats, name)
            self.assertTrue(30 < float(values["length"]) < 180, name)
            self.assertGreaterEqual(int(re.search(r"first:(-?\d+)", rest).group(1)), 0, name)
            self.assertTrue(has_hangul(name + say), number)

    def test_songs_for_an_occasion_are_songs_of_the_list(self):
        code = (FOLDER / "js/scene.js").read_text(encoding="utf-8")
        only = set(re.findall(r"\b(m\d+): /", re.search(r"const ONLY = \{(.*?)\};", code).group(1)))
        self.assertTrue(only)
        self.assertEqual(only - {s[0] for s in self.songs()}, set())
        groups = {s[2] for s in self.songs()}
        about = re.search(r"const TUNES = \{(.*?)\n\};", code, re.S).group(1)
        self.assertEqual(set(re.findall(r"(\w+): /", about)), groups)
        fits = re.search(r"const FITS = \{(.*?)\};", code).group(1)
        self.assertEqual(set(re.findall(r'"(\w+)"', fits)) - groups, set())

    def test_songs_of_the_intro_are_songs_of_the_list(self):
        names = {number: name for number, name, *_ in self.songs()}
        shown = re.findall(r'data-voice="/media/cut-music/v\d+-\w+/(m\d+)\.m4a"><span><b>([^<]+)</b>', self.page())
        self.assertEqual(len(shown), 8)
        for number, name in shown:
            self.assertEqual(names[number], name)

    def test_editor_and_pages_know_where_the_music_and_its_terms_are(self):
        self.client.force_login(self.member)
        html = self.client.get("/cut/studio/").content.decode()
        self.assertIn("/media/cut-music/", html)
        self.assertIn("/cut/music/", html)
        html = self.page("/cut/music/")
        self.assertIn(f"배경 음악 {len(self.songs())}곡", html)
        self.assertIn("AI로 만들었습니다", html)
        self.assertIn("MIT License", html)
        self.assertIn('href="/cut/music/"', self.page("/terms/"))
        self.assertIn('href="/cut/music/"', self.page())

    def templates(self):
        code = (FOLDER / "js/templates.js").read_text(encoding="utf-8")
        body = code[code.index("export const TEMPLATES = ["):]
        return {part.split('"', 1)[0]: part for part in re.split(r'\n    id: "', body)[1:]}

    def test_everything_a_template_uses_exists(self):
        code = (FOLDER / "js/data.js").read_text(encoding="utf-8")
        ready = (FOLDER / "js/ready.js").read_text(encoding="utf-8")
        groups = set(re.findall(r'\["(\w+)", "', re.search(
            r"TEMPLATE_GROUPS = (.*?);", (FOLDER / "js/templates.js").read_text(encoding="utf-8")).group(1)))
        songs = {s[0] for s in self.songs()}
        known = set(re.findall(r'"([^"\n]+)"', code))
        used = {}
        for name, part in self.templates().items():
            used[name] = re.search(r'group: "(\w+)"', part).group(1)
            self.assertIn(re.search(r'song: "(m\d+)"', part).group(1), songs, name)
            looks = set(re.findall(r'look: "([^"]+)"', part))
            noises = set(re.findall(r'R\.noise\((?:\w+ \? )?"([^"]+)"', part))
            effects = set(re.findall(r'R\.tint\("([^"]+)"', part))
            stickers = set(re.findall(r'R\.stick\("([^"]+)"', part))
            self.assertEqual((looks | noises | effects | stickers) - known, set(), name)
            joins = re.search(r"joins: \[(.*?)\]", part)
            self.assertEqual(set(re.findall(r'"(\w+)"', joins.group(1) if joins else "")) - known, set(), name)
        self.assertEqual(set(used.values()), groups)
        fonts = re.search(r"const F = \{(.*?)\};", (FOLDER / "js/templates.js").read_text(encoding="utf-8")).group(1)
        self.assertEqual(set(re.findall(r'"([^"]+)"', fonts)) - known, set())
        self.assertEqual(set(re.findall(r'R\.noise\("([^"]+)"', ready)) - known, set())

    def test_every_template_has_a_picture(self):
        self.assertEqual({f"{name}.webp" for name in self.templates()}, {p.name for p in (FOLDER / "ready").iterdir()})
        shown = re.findall(r"core/cut/ready/(\w+)\.webp", self.page())
        self.assertEqual(len(shown), 5)
        for name in shown:
            self.assertTrue((FOLDER / "intro" / f"t-{name}.mp4").is_file(), name)
        self.client.force_login(self.member)
        self.assertIn("/media/cut-ready/", self.client.get("/cut/studio/").content.decode())

    def test_home_card_opens_the_intro_or_the_editor(self):
        def card():
            html = self.page("/")
            return html[html.index("cbl-svc-card--cut"):html.index("cbl-svc-card--drawing")]
        self.assertIn('class="cbl-svc-btn" href="/cut/"', card())
        self.client.force_login(self.member)
        self.assertIn('class="cbl-svc-btn" href="/cut/studio/"', card())

    def test_sitemap_has_the_intro_only(self):
        first = self.page("/sitemap.xml")
        parts = [re.sub(r"^https?://[^/]+", "", u) for u in re.findall(r"<loc>([^<]+\.xml[^<]*)</loc>", first)]
        xml = first + "".join(self.page(u) for u in parts)
        self.assertIn("/cut/</loc>", xml)
        self.assertNotIn("/cut/studio/", xml)

    def test_every_korean_text_of_the_intro_has_english(self):
        missing = set()
        ended = override_settings(PROGRAM_PLANS={"cut": "trial"})
        for state in ("guest", "member", "ended"):
            if state != "guest":
                self.client.force_login(self.member)
            if state == "ended":
                old = timezone.now() - timedelta(days=90)
                ProgramMember.objects.create(user=self.member, program="cut", started=old, seen=old)
                ended.enable()
                self.addCleanup(ended.disable)
            html = self.page()
            title = re.search(r"<title>(.*?)</title>", html).group(1)
            part = re.sub(r"<!--.*?-->|<svg.*?</svg>|<script.*?</script>|<style.*?</style>", "", html[html.index("<body"):], flags=re.S)
            texts = [title] + [" ".join(t.split()) for t in re.findall(r">([^<>]+)<", part)]
            texts += re.findall(r'(?:alt|aria-label|placeholder)="([^"]+)"', part)
            missing |= {t for t in texts if has_hangul(t) and not in_english(t)}
        self.assertEqual(missing - {"한국어", "Language / 언어"}, set())

    def test_privacy_page_tells_what_is_stored(self):
        html = self.page("/privacy/")
        self.assertIn("영상 편집기 ABCHICKEND CUT 이용 정보", html)
        self.assertIn("서버로 보내지 않습니다", html)


class SignupReturnTests(TestCase):
    form = {"username": "newcutter", "password1": "Zebra-lamp-71", "password2": "Zebra-lamp-71", "terms_agree": "on"}

    def setUp(self):
        # 가입 화면의 Google 단추가 찾는 설정(시험용 값)
        SocialApp.objects.create(provider="google", name="Google", client_id="test", secret="test").sites.add(Site.objects.get_current())

    def test_new_member_lands_in_the_editor(self):
        html = self.client.get("/signup/?next=/cut/studio/").content.decode()
        self.assertIn('name="next" value="/cut/studio/"', html)
        self.assertRedirects(self.client.post("/signup/", {**self.form, "next": "/cut/studio/"}), "/cut/studio/")

    def test_plain_signup_still_goes_to_the_profile(self):
        self.assertNotIn('name="next"', self.client.get("/signup/").content.decode())
        self.assertEqual(self.client.post("/signup/", self.form).url, "/profile/setup/")

    def test_other_sites_are_not_followed(self):
        for i, bad in enumerate(("https://example.com/", "//example.com/", "javascript:alert(1)")):
            self.assertNotIn('name="next"', self.client.get("/signup/", {"next": bad}).content.decode())
            response = self.client.post("/signup/", {**self.form, "username": f"cutter{i}", "next": bad})
            self.assertEqual(response.url, "/profile/setup/")
            self.client.logout()


class CutFilmTests(TestCase):
    def setUp(self):
        self.one = User.objects.create_user("one", password="one-pass-1")
        self.two = User.objects.create_user("two", password="two-pass-1")
        self.client.force_login(self.one)
        self.key = str(uuid.uuid4())

    def put(self, key=None, client=None, **sent):
        body = {"film": json.dumps({"tracks": [], "글자": "안녕"}, ensure_ascii=False), "name": "산책", "seconds": 12.5, "rev": 0, **sent}
        return (client or self.client).put(f"/cut/api/films/{key or self.key}/", json.dumps(body), content_type="application/json")

    def test_save_read_list_delete(self):
        self.assertEqual(self.put().json()["rev"], 1)
        self.assertEqual(self.put(rev=1, name="산책 2").json()["rev"], 2)
        film = self.client.get(f"/cut/api/films/{self.key}/").json()
        self.assertEqual((film["name"], film["rev"], json.loads(film["film"])["글자"]), ("산책 2", 2, "안녕"))
        self.assertEqual([f["id"] for f in self.client.get("/cut/api/films/").json()["films"]], [self.key])
        self.assertEqual(self.client.delete(f"/cut/api/films/{self.key}/").status_code, 200)
        self.assertEqual(self.client.get(f"/cut/api/films/{self.key}/").status_code, 404)

    def test_an_older_copy_does_not_overwrite(self):
        self.put()
        self.put(rev=1)
        answer = self.put(rev=1, name="예전 것")
        self.assertEqual((answer.status_code, answer.json()["rev"]), (409, 2))
        self.assertEqual(CutFilm.objects.get().name, "산책")
        self.assertEqual(self.put(rev=-1, name="이 기기 것").json()["rev"], 3)

    def test_other_members_and_guests_see_nothing(self):
        self.put()
        other = Client()
        other.force_login(self.two)
        self.assertEqual(other.get("/cut/api/films/").json()["films"], [])
        self.assertEqual(other.get(f"/cut/api/films/{self.key}/").status_code, 404)
        other.delete(f"/cut/api/films/{self.key}/")
        self.assertEqual(CutFilm.objects.filter(owner=self.one).count(), 1)
        self.assertEqual(self.put(client=other).json()["rev"], 1)  # 같은 번호라도 자기 것으로 따로 저장된다
        self.assertEqual(CutFilm.objects.count(), 2)
        guest = Client()
        self.assertEqual(guest.get("/cut/api/films/").status_code, 401)
        self.assertEqual(self.put(client=guest).status_code, 401)

    def test_csrf_is_checked(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.one)
        self.assertEqual(self.put(client=strict).status_code, 403)

    def test_broken_or_too_big_contents(self):
        for bad in ({"film": "{"}, {"film": "[]"}, {"film": 3}, {"seconds": "x"}, {"rev": "x"}, {"name": 5}):
            self.assertEqual(self.put(**bad).status_code, 400, bad)
        self.assertEqual(self.client.put(f"/cut/api/films/{self.key}/", "nope", content_type="application/json").status_code, 400)
        self.assertEqual(self.put(key="../../etc").status_code, 404)
        with mock.patch.object(cut_views, "MAX_FILM", 40):
            self.assertEqual(self.put().status_code, 413)
        with mock.patch.object(cut_views, "MAX_STORED", 10):
            self.assertEqual(self.put().status_code, 413)
        self.assertEqual(CutFilm.objects.count(), 0)

    def test_number_of_films_is_limited(self):
        with mock.patch.object(cut_views, "MAX_FILMS", 2):
            codes = [self.put(key=str(uuid.uuid4())).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_deleting_the_member_deletes_the_contents(self):
        self.put()
        self.one.delete()
        self.assertEqual((CutFilm.objects.count(), ProgramMember.objects.count()), (0, 0))


class ProgramAccessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("payer", password="payer-pass-1")

    def since(self, days, **more):
        when = timezone.now() - timedelta(days=days)
        ProgramMember.objects.update_or_create(user=self.user, program="cut", defaults={"started": when, "seen": when, **more})

    def test_free_for_everyone_now(self):
        self.since(400)
        self.assertEqual(access(self.user, "cut").plan, "free")
        self.assertTrue(access(self.user, "drawing").allowed)

    @override_settings(PROGRAM_PLANS={"cut": "trial"})
    def test_one_free_month_then_subscription(self):
        self.assertEqual(access(self.user, "cut").days_left, 30)
        self.since(29)
        self.assertTrue(access(self.user, "cut").allowed)
        self.since(31)
        self.assertEqual(access(self.user, "cut").plan, "ended")
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get("/cut/studio/"), "/cut/")
        self.assertIn("무료로 쓰는 기간이 끝났습니다", self.client.get("/cut/").content.decode())
        saved = self.client.put(f"/cut/api/films/{uuid.uuid4()}/", json.dumps({"film": "{}"}), content_type="application/json")
        self.assertEqual(saved.status_code, 402)
        self.assertEqual(self.client.get("/cut/api/films/").status_code, 200)  # 만들어 둔 것은 계속 꺼내 볼 수 있다
        self.since(31, paid_until=timezone.now() + timedelta(days=3))
        self.assertEqual(access(self.user, "cut").plan, "paid")

    def test_members_from_the_free_time_get_a_full_month(self):
        self.since(400)
        day = (timezone.localtime() - timedelta(days=10)).strftime("%Y-%m-%d")
        with override_settings(PROGRAM_PLANS={"cut": "trial"}, PROGRAM_TRIAL_FROM={"cut": day}):
            left = access(self.user, "cut")
            self.assertEqual(left.plan, "trial")
            self.assertIn(left.days_left, (19, 20))
