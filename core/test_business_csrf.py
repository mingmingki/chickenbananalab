"""Regression tests for HTTPS form submissions without an Origin header."""
import os
import re
from unittest.mock import patch
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from core.business_connection_models import BusinessDataConnection


class BusinessCsrfTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user("csrf-owner", is_superuser=True, is_staff=True)
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.owner)
        env = patch.dict(os.environ, {"ABC_BUSINESS_DATA_FERNET_KEY": Fernet.generate_key().decode()})
        env.start()
        self.addCleanup(env.stop)

    def test_owner_forms_keep_same_origin_referrer(self):
        for route in ("business_connections", "business_assets", "business_editorial"):
            with self.subTest(route=route):
                response = self.client.get(reverse(route), secure=True)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'name="referrer" content="same-origin"')

    def test_https_oauth_configure_without_origin(self):
        path = reverse("business_connections")
        page = self.client.get(path, secure=True)
        policy = re.search(r'name="referrer" content="([^"]+)"', page.content.decode()).group(1)
        token = self.client.cookies[settings.CSRF_COOKIE_NAME].value
        form = {
            "csrfmiddlewaretoken": token,
            "client_id": "123456789012-synthetic.apps.googleusercontent.com",
            "client_secret": "synthetic-secret-never-used",
            "confirm": "yes",
        }
        target = reverse("business_google_configure")
        # Strict CSRF stays on: without Origin or Referer, or with cross-site
        # Referer, the POST must still be rejected even with a valid token.
        self.assertEqual(self.client.post(target, form, secure=True).status_code, 403)
        self.assertEqual(self.client.post(target, form, secure=True, HTTP_REFERER="https://evil.example/").status_code, 403)
        self.assertFalse(BusinessDataConnection.objects.exists())
        # Simulate a browser that supplies only a same-origin Referer, according
        # to the policy actually rendered by the form page.
        headers = {"HTTP_REFERER": "https://testserver" + path} if policy == "same-origin" else {}
        result = self.client.post(target, form, secure=True, **headers)
        self.assertEqual(result.status_code, 302)
        self.assertTrue(BusinessDataConnection.objects.filter(provider="google_client", state="configured").exists())
