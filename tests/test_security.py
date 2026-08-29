import sys
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))

import security


class SecurityTestCase(unittest.TestCase):
    def test_local_auth_is_disabled_by_default(self):
        identity = security.authenticate({}, {})
        self.assertEqual("local@localhost", identity.email)

    def test_managed_runtime_fails_closed_without_iap_config(self):
        with self.assertRaisesRegex(RuntimeError, "IAP_AUDIENCE"):
            security.validate_security_config(
                {
                    "K_SERVICE": "gem-command-center",
                    "COMMAND_CENTER_ALLOWED_DOMAIN": "gemifi.co",
                }
            )

    @mock.patch("security.verify_iap_jwt")
    def test_iap_identity_requires_signed_claims_and_allowed_domain(self, verify):
        verify.return_value = {
            "iss": "https://cloud.google.com/iap",
            "sub": "accounts.google.com:123",
            "email": "Shane@Gemifi.co",
        }
        identity = security.authenticate(
            {"X-Goog-IAP-JWT-Assertion": "signed-token"},
            {
                "COMMAND_CENTER_AUTH_MODE": "iap",
                "IAP_AUDIENCE": "/projects/123/locations/europe-west1/services/gem-command-center",
                "COMMAND_CENTER_ALLOWED_DOMAIN": "gemifi.co",
            },
        )
        self.assertEqual("shane@gemifi.co", identity.email)
        verify.assert_called_once()

    @mock.patch("security.verify_iap_jwt")
    def test_iap_identity_rejects_other_domains(self, verify):
        verify.return_value = {
            "iss": "https://cloud.google.com/iap",
            "sub": "accounts.google.com:456",
            "email": "person@example.com",
        }
        with self.assertRaisesRegex(security.AuthError, "email_domain_not_allowed"):
            security.authenticate(
                {"X-Goog-IAP-JWT-Assertion": "signed-token"},
                {
                    "COMMAND_CENTER_AUTH_MODE": "iap",
                    "IAP_AUDIENCE": "expected-audience",
                    "COMMAND_CENTER_ALLOWED_DOMAIN": "gemifi.co",
                },
            )

    def test_iap_identity_rejects_missing_signed_token(self):
        with self.assertRaisesRegex(security.AuthError, "missing_iap_token"):
            security.authenticate(
                {},
                {
                    "COMMAND_CENTER_AUTH_MODE": "iap",
                    "IAP_AUDIENCE": "expected-audience",
                    "COMMAND_CENTER_ALLOWED_DOMAIN": "gemifi.co",
                },
            )

    def test_mutations_require_json_and_csrf_header(self):
        valid, reason = security.validate_mutation_request(
            {"Content-Type": "application/json", "Host": "127.0.0.1:8765"}, {}
        )
        self.assertFalse(valid)
        self.assertEqual("csrf_header_required", reason)

    def test_mutations_reject_cross_origin(self):
        valid, reason = security.validate_mutation_request(
            {
                "Content-Type": "application/json",
                "X-Command-Center-CSRF": "1",
                "Host": "command-center.run.app",
                "X-Forwarded-Proto": "https",
                "Origin": "https://attacker.example",
            },
            {"K_SERVICE": "gem-command-center"},
        )
        self.assertFalse(valid)
        self.assertEqual("origin_not_allowed", reason)

    def test_mutations_allow_same_origin(self):
        valid, reason = security.validate_mutation_request(
            {
                "Content-Type": "application/json; charset=utf-8",
                "X-Command-Center-CSRF": "1",
                "Host": "command-center.run.app",
                "X-Forwarded-Proto": "https",
                "Origin": "https://command-center.run.app",
                "Sec-Fetch-Site": "same-origin",
            },
            {"K_SERVICE": "gem-command-center"},
        )
        self.assertTrue(valid)
        self.assertEqual("", reason)


if __name__ == "__main__":
    unittest.main()
