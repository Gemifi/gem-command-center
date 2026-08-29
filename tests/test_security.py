import sys
import threading
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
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

    def test_iap_verification_is_concurrent_after_request_initialization(self):
        verifier_barrier = threading.Barrier(2)

        def verify_concurrently(token, request, **kwargs):
            verifier_barrier.wait(timeout=2)
            return {"token": token}

        verify = mock.Mock(side_effect=verify_concurrently)
        cachecontrol_module = types.ModuleType("cachecontrol")
        requests_module = types.ModuleType("requests")
        google_module = types.ModuleType("google")
        google_auth_module = types.ModuleType("google.auth")
        google_transport_module = types.ModuleType("google.auth.transport")
        google_requests_module = types.ModuleType("google.auth.transport.requests")
        google_oauth2_module = types.ModuleType("google.oauth2")
        id_token_module = types.ModuleType("google.oauth2.id_token")
        id_token_module.verify_token = verify
        google_transport_module.requests = google_requests_module
        google_auth_module.transport = google_transport_module
        google_oauth2_module.id_token = id_token_module
        google_module.auth = google_auth_module
        google_module.oauth2 = google_oauth2_module
        fake_modules = {
            "cachecontrol": cachecontrol_module,
            "requests": requests_module,
            "google": google_module,
            "google.auth": google_auth_module,
            "google.auth.transport": google_transport_module,
            "google.auth.transport.requests": google_requests_module,
            "google.oauth2": google_oauth2_module,
            "google.oauth2.id_token": id_token_module,
        }

        with mock.patch.dict(sys.modules, fake_modules):
            with mock.patch.object(security, "_IAP_REQUEST", object()):
                with ThreadPoolExecutor(max_workers=2) as executor:
                    futures = [
                        executor.submit(security.verify_iap_jwt, token, "audience")
                        for token in ("first", "second")
                    ]
                    results = [future.result(timeout=3) for future in futures]

        self.assertEqual([{"token": "first"}, {"token": "second"}], results)
        self.assertEqual(2, verify.call_count)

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
