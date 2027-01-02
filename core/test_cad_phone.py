"""The editor on a phone: no notice sends anybody away, the page has an arrangement of its own there."""
from django.test import SimpleTestCase

from .test_cad_dwg_save_integrity import _html
from .test_cad_small_building import module


class CadPhoneTests(SimpleTestCase):
    def test_nobody_is_sent_to_a_pc(self):
        html = _html()
        self.assertNotIn("PC에서 이용해 주세요", html)
        self.assertNotIn("cblMobilePcNotice", html)
        self.assertEqual(html.count('<meta name="viewport"'), 1)

    def test_phones_and_small_tablets_get_the_bar(self):
        hand = module(_html(), "CBL_HAND_V1")
        self.assertIn("(max-width:640px),(max-width:920px) and (pointer:coarse),(max-height:480px) and (pointer:coarse)", hand)
        for name in ("열기", "도면", "3D", "전체", "줄자", "더보기", "물량표", "저장"):
            with self.subTest(button=name):
                self.assertIn("'%s']" % name, hand)

    def test_fingers_and_pens_on_the_drawing(self):
        hand = module(_html(), "CBL_HAND_V1")
        for part in ("pointerType!=='touch'", "pointerType==='pen'", "touchAction='none'", "new WheelEvent('wheel'", "send('contextmenu'"):
            with self.subTest(part=part):
                self.assertIn(part, hand)
