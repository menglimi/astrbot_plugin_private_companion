"""Regression tests for Authorization Basic (base64) and socks5 proxy URL redaction.

Both are required to be redacted by all three shared redaction entry points in
``companion_v2.sources.privacy`` (``redact_text`` / ``redact_secret_text`` /
``redact_public_text``) and to keep the existing Bearer / ``api_key=`` behaviour.
"""

import unittest

from companion_v2.sources.privacy import (
    REDACTED,
    redact_public_text,
    redact_secret_text,
    redact_text,
)

BASIC_B64 = "dXNlcjpwYXNzMTIzNDU="


class AuthorizationBasicRedactionTests(unittest.TestCase):
    def test_basic_and_proxy_authorization_headers_redact_base64(self):
        cases = (
            ("Authorization: Basic " + BASIC_B64, "Authorization: "),
            ("Proxy-Authorization: Basic " + BASIC_B64, "Proxy-Authorization: "),
        )
        for sample, kept_prefix in cases:
            with self.subTest(sample=sample):
                text_out = redact_text(sample)
                self.assertEqual(text_out, kept_prefix + REDACTED)
                self.assertNotIn(BASIC_B64, text_out)

                secret_out = redact_secret_text(sample)
                self.assertEqual(secret_out, kept_prefix + "<hidden>")
                self.assertNotIn(BASIC_B64, secret_out)

                public_out = redact_public_text(sample)
                self.assertEqual(public_out, kept_prefix + REDACTED)
                self.assertNotIn(BASIC_B64, public_out)
                # Idempotent on the already-redacted text.
                self.assertEqual(redact_text(text_out), text_out)

    def test_basic_header_lowercase_and_embedded_sentence(self):
        sample = "连接失败 authorization: basic " + BASIC_B64 + ", retry"
        for fn in (redact_text, redact_public_text):
            out = fn(sample)
            self.assertNotIn(BASIC_B64, out)
            self.assertEqual(out, "连接失败 authorization: " + REDACTED + ", retry")
        secret_out = redact_secret_text(sample)
        self.assertNotIn(BASIC_B64, secret_out)
        self.assertEqual(secret_out, "连接失败 authorization: <hidden>, retry")


class SocksProxyUrlRedactionTests(unittest.TestCase):
    def test_socks5_userinfo_is_redacted_and_host_port_preserved(self):
        sample = "socks5://alice:supersecretpass@proxy.example.com:1080 连接失败"
        text_out = redact_text(sample)
        self.assertEqual(text_out, "socks5://alice:" + REDACTED + "@proxy.example.com:1080 连接失败")
        self.assertNotIn("supersecretpass", text_out)

        secret_out = redact_secret_text(sample)
        self.assertEqual(secret_out, "socks5://alice:<hidden>@proxy.example.com:1080 连接失败")
        self.assertNotIn("supersecretpass", secret_out)

        public_out = redact_public_text(sample)
        self.assertEqual(public_out, "socks5://alice:" + REDACTED + "@proxy.example.com:1080 连接失败")
        self.assertNotIn("supersecretpass", public_out)

    def test_socks5h_and_socks4a_userinfo_are_redacted(self):
        for scheme in ("socks5h", "socks4a"):
            sample = f"{scheme}://alice:supersecretpass@proxy.example.com:1080"
            with self.subTest(scheme=scheme):
                self.assertEqual(
                    redact_text(sample),
                    f"{scheme}://alice:{REDACTED}@proxy.example.com:1080",
                )
                self.assertEqual(
                    redact_secret_text(sample),
                    f"{scheme}://alice:<hidden>@proxy.example.com:1080",
                )
                self.assertEqual(
                    redact_public_text(sample),
                    f"{scheme}://alice:{REDACTED}@proxy.example.com:1080",
                )


class ExistingRedactionContractRegressionTests(unittest.TestCase):
    def test_bearer_and_api_key_behaviour_unchanged(self):
        bearer = "Authorization: Bearer super_secret_bearer_tok_999"
        self.assertEqual(redact_text(bearer), "Authorization: " + REDACTED + " " + REDACTED)
        self.assertEqual(redact_secret_text(bearer), "Authorization: Bearer <hidden>")
        self.assertEqual(redact_public_text(bearer), "Authorization: " + REDACTED + " " + REDACTED)
        self.assertEqual(redact_text("Bearer abcdefgh12345678"), "Bearer " + REDACTED)
        self.assertEqual(redact_secret_text("Bearer abcdefgh12345678"), "Bearer <hidden>")

        self.assertEqual(redact_text("api_key=live_secret_value_abc123"), "api_key=" + REDACTED)
        self.assertEqual(redact_secret_text("api_key=live_secret_value_abc123"), "api_key=<hidden>")
        self.assertEqual(redact_public_text("api_key=live_secret_value_abc123"), "api_key=" + REDACTED)

    def test_http_url_redaction_form_unchanged(self):
        sample = "http://alice:supersecretpass@example.com:8080/x"
        self.assertEqual(redact_text(sample), "http://alice:" + REDACTED + "@example.com:8080/x")
        self.assertEqual(redact_secret_text(sample), "http://alice:<hidden>@example.com:8080/x")
        self.assertEqual(redact_public_text(sample), "http://alice:" + REDACTED + "@example.com:8080/x")


if __name__ == "__main__":
    unittest.main()
