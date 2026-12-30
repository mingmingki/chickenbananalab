from unittest.mock import patch
from django.test import SimpleTestCase, RequestFactory, override_settings
from django.http import Http404
from django.urls import reverse
from core.global_catalog import LANGUAGES, PRODUCT_KEYS, catalog_context, destination, catalog, go

class GlobalCatalogTests(SimpleTestCase):
    def test_languages_complete(self):
        self.assertEqual(len(LANGUAGES),8)
        for lang in LANGUAGES:
            context=catalog_context(lang)
            self.assertEqual([a["key"] for a in context["apps"]],list(PRODUCT_KEYS))
            self.assertEqual(len(context["pcs"]),3)
            self.assertEqual(len(context["alternates"]),8)
            self.assertTrue(all(a["description"] for a in context["apps"]))
    def test_vietnamese_render(self):
        r=catalog(RequestFactory().get("/program/apps/vi/"),"vi")
        self.assertEqual(r.status_code,200)
        self.assertContains(r,"Tiếng Việt")
        self.assertContains(r,"ABCHICKEND PDF PRO")
        self.assertContains(r,"ABCHICKEND NOTES PRO")
        self.assertContains(r,'hreflang="fil"')
    def test_invalid_language(self):
        with self.assertRaises(Http404):catalog_context("bad")
    def test_invalid_key(self):
        with self.assertRaises(Http404):destination("vi","https://bad.test")
    @override_settings(APPLE_CAMPAIGN_PROVIDER_TOKEN="")
    def test_destination_without_token(self):
        self.assertEqual(destination("vi","pdf"),"https://apps.apple.com/app/id6852885685")
    @override_settings(APPLE_CAMPAIGN_PROVIDER_TOKEN="test")
    def test_campaign(self):
        self.assertIn("ct=global-fil-notes",destination("fil","notes"))
    def test_head_is_not_counted(self):
        with patch("core.calc_views.counted",side_effect=AssertionError("HEAD must not call counted")):
            self.assertEqual(go(RequestFactory().head("/"),"en","pdf").status_code,302)
    def test_route(self):
        self.assertEqual(reverse("global_catalog",args=["vi"]),"/program/apps/vi/")
