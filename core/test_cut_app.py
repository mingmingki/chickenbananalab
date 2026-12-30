"""맥·윈도우·휴대폰 프로그램의 로그인(core/cut_app_views.py)."""

import base64
import hashlib
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlencode, urlsplit

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from .cut_app_views import LIFE, STAY, STAY_STAFF
from .program_models import AppTicket, ProgramMember

VERIFIER = "v" * 20 + "-._~" + "A1" * 12
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
STATE = "state-0123456789"


def address(**more):
    return "/cut/app/?" + urlencode({"device": "mac", "challenge": CHALLENGE, "state": STATE, **more})


class CutAppLoginTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("editor", password="editor-pass-1")

    def ticket(self, **more):
        self.client.force_login(self.member)
        response = self.client.post(address(**more))
        self.assertEqual(response.status_code, 302)
        return response["Location"]

    def code(self, **more):
        return parse_qs(urlsplit(self.ticket(**more)).query)["code"][0]

    def enter(self, client=None, header="cut", **sent):
        headers = {"X-ABCHICKEND-App": header} if header else {}
        return (client or Client()).post("/cut/app/enter/", json.dumps(sent), content_type="application/json", headers=headers)

    def test_guest_can_log_in_and_comes_back_to_the_same_address(self):
        html = self.client.get(address()).content.decode()
        here = address()
        self.assertIn("/accounts/google/login/?" + urlencode({"next": here}), html.replace("&amp;", "&"))
        self.assertIn(f'name="next" value="{here}"', html.replace("&amp;", "&"))
        response = self.client.post("/accounts/login/", {"username": "editor", "password": "editor-pass-1", "next": here})
        self.assertRedirects(response, here)
        self.assertIn("ABCHICKEND CUT에 로그인할까요?", self.client.get(here).content.decode())
        self.assertFalse(AppTicket.objects.exists())  # 보기만 해서는 표가 나오지 않는다

    def test_guest_gets_no_ticket(self):
        response = self.client.post(address())
        self.assertEqual(response.status_code, 200)
        self.assertFalse(AppTicket.objects.exists())

    def test_ticket_goes_to_the_program_and_nowhere_else(self):
        self.assertTrue(self.ticket().startswith("abchickendcut://login?code="))
        self.assertIn("state=" + STATE, self.ticket())
        self.assertTrue(self.ticket(device="win", port="51234").startswith("http://127.0.0.1:51234/login?code="))
        for bad in ({"port": "80"}, {"port": "99999"}, {"port": "51234@evil.com"}, {"port": "1.1"}, {"device": "tv"},
                    {"state": "x"}, {"state": "a b" * 9}, {"challenge": "short"}, {"challenge": CHALLENGE + "="}):
            self.assertEqual(self.client.post(address(**bad)).status_code, 400, bad)
        self.assertEqual(self.client.get("/cut/app/").status_code, 400)

    def test_ticket_needs_the_real_form(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.member)
        self.assertEqual(strict.post(address()).status_code, 403)
        self.assertFalse(AppTicket.objects.exists())

    def test_code_itself_is_not_kept(self):
        code = self.code()
        self.assertEqual(AppTicket.objects.get().code, hashlib.sha256(code.encode()).hexdigest())

    def test_program_gets_a_login_that_lasts(self):
        app = Client()
        response = self.enter(app, code=self.code(), verifier=VERIFIER)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {"name": "editor", "studio": "/cut/studio/"})
        self.assertIn("sessionid", response.cookies)
        self.assertEqual(int(response.cookies["sessionid"]["max-age"]), STAY)
        page = app.get("/cut/studio/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context["conf"]["app"], "mac")
        self.assertEqual(int(page.cookies["sessionid"]["max-age"]), STAY)  # 쓸 때마다 다시 센다
        self.assertEqual(app.get("/cut/api/films/").json(), {"films": []})
        self.assertTrue(ProgramMember.objects.filter(user=self.member, program="cut").exists())

    def test_browser_login_is_not_a_program(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get("/cut/studio/").context["conf"]["app"], "")

    def test_staff_login_is_shorter(self):
        self.member.is_staff = True
        self.member.save()
        response = self.enter(code=self.code(), verifier=VERIFIER)
        self.assertEqual(int(response.cookies["sessionid"]["max-age"]), STAY_STAFF)

    def test_ticket_works_once(self):
        code = self.code()
        self.assertEqual(self.enter(code=code, verifier=VERIFIER).status_code, 200)
        self.assertEqual(self.enter(code=code, verifier=VERIFIER).status_code, 400)

    def test_stolen_ticket_is_useless_and_burnt(self):
        code = self.code()
        response = self.enter(code=code, verifier="w" * 48)
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("sessionid", response.cookies)
        self.assertEqual(self.enter(code=code, verifier=VERIFIER).status_code, 400)

    def test_old_ticket_is_useless(self):
        code = self.code()
        AppTicket.objects.update(made=timezone.now() - LIFE - timedelta(seconds=1))
        self.assertEqual(self.enter(code=code, verifier=VERIFIER).status_code, 400)
        self.code()
        self.assertEqual(AppTicket.objects.count(), 1)  # 지난 표는 새 표를 만들 때 지운다

    def test_another_site_cannot_log_a_browser_in(self):
        code = self.code()
        self.assertEqual(self.enter(header="", code=code, verifier=VERIFIER).status_code, 400)
        self.assertEqual(self.enter(header="other", code=code, verifier=VERIFIER).status_code, 400)
        self.assertEqual(Client().get("/cut/app/enter/").status_code, 405)

    def test_strange_input_is_refused(self):
        for sent in ({}, {"code": 1, "verifier": VERIFIER}, {"code": "x"}, {"code": "x", "verifier": "short"}, {"code": "x" * 5000, "verifier": VERIFIER}):
            self.assertEqual(self.enter(**sent).status_code, 400, sent)
        response = Client().post("/cut/app/enter/", b"[1]", content_type="application/json", headers={"X-ABCHICKEND-App": "cut"})
        self.assertEqual(response.status_code, 400)

    def test_blocked_member_cannot_enter(self):
        code = self.code()
        User.objects.update(is_active=False)
        self.assertEqual(self.enter(code=code, verifier=VERIFIER).status_code, 400)

    def test_ended_trial_gets_no_ticket(self):
        ProgramMember.objects.create(user=self.member, program="cut", started=timezone.now() - timedelta(days=99), seen=timezone.now())
        self.client.force_login(self.member)
        with override_settings(PROGRAM_PLANS={"cut": "trial"}):
            response = self.client.post(address())
        self.assertContains(response, "무료로 쓰는 기간이 끝났습니다")
        self.assertFalse(AppTicket.objects.exists())

    def test_last_page_and_english(self):
        self.assertContains(self.client.get("/cut/app/?done=1"), "로그인했습니다")
        self.client.cookies["cbl_lang"] = "en"
        self.client.force_login(self.member)
        self.assertContains(self.client.get(address()), "Log in to ABCHICKEND CUT?")
