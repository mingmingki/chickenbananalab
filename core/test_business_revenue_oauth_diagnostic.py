from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase
from core.business_data import request_json, DataError

class RevenueOAuthDiagnosticTests(SimpleTestCase):
    def response(self, body):
        resp = MagicMock()
        resp.status_code = 400
        resp.iter_content.return_value = iter([body])
        cm = MagicMock()
        cm.__enter__.return_value = resp
        return cm

    def check_error(self, body, expected, grant="refresh_token", url="https://oauth2.googleapis.com/token"):
        with patch("core.business_data.requests.request", return_value=self.response(body)):
            with self.assertRaisesMessage(DataError, expected):
                request_json("POST", url, data={"grant_type":grant})
    def test_expired(self):
        self.check_error(b'{"error":"invalid_grant","error_description":"not retained"}',"OAUTH_REAUTH_REQUIRED")
    def test_client(self):
        self.check_error(b'{"error":"invalid_client"}',"OAUTH_CLIENT_CONFIG_REQUIRED")
    def test_scope(self):
        self.check_error(b'{"error":"invalid_scope"}',"OAUTH_SCOPE_REVIEW_REQUIRED")
    def test_unexpected(self):
        self.check_error(b'{"error":["unknown"]}',"OAUTH_REFRESH_HTTP_400")
    def test_malformed(self):
        self.check_error(b'not json',"OAUTH_REFRESH_HTTP_400")
    def test_provider_endpoint_unchanged(self):
        self.check_error(b'{"error":"invalid_grant"}',"PROVIDER_HTTP_400",url="https://admob.googleapis.com/v1/accounts")
    def test_authorization_code_unchanged(self):
        self.check_error(b'{"error":"invalid_grant"}',"PROVIDER_HTTP_400",grant="authorization_code")
