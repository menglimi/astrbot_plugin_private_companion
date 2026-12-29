"""Regression tests for QZone error redaction preserving valid JSON masks."""

from __future__ import annotations

import json
import time
import unittest

from companion_v2.qzone.protocol import redact_secret_text
from companion_v2.sources.privacy import redact_secret_text as redact_privacy_secret_text


class QzoneErrorRedactionTests(unittest.TestCase):
    def test_preserves_valid_json_for_qzonetoken_csrf_and_pt4_token(self):
        raw = '{"qzonetoken": "TOKEN999", "csrf_token": "CSRF888", "pt4_token": "PT4777", "skey": "MYSECRET"}'
        redacted = redact_secret_text(raw, limit=240)
        self.assertEqual(
            redacted,
            '{"qzonetoken": "***", "csrf_token": "***", "pt4_token": "***", "skey": "***"}',
        )
        parsed = json.loads(redacted)
        self.assertEqual(
            parsed,
            {"qzonetoken": "***", "csrf_token": "***", "pt4_token": "***", "skey": "***"},
        )

    def test_preserves_valid_json_for_numeric_gtk_and_mixed_api_key(self):
        raw = '{"g_tk": 123456, "csrf_token": "abc999", "api_key": "sk-secret1234567890abcdef"}'
        redacted = redact_secret_text(raw, limit=240)
        parsed = json.loads(redacted)
        self.assertEqual(parsed, {"g_tk": "***", "csrf_token": "***", "api_key": "***"})

    def test_preserves_valid_json_for_bearer_and_basic_auth_payloads(self):
        cases = (
            ('{"Authorization": "Bearer secret1234567890"}', "secret1234567890", None),
            ('{"Authorization": "Bearer secret1234567890", "code": 401}', "secret1234567890", 401),
            ('{"error": "Authorization: Bearer tok123456", "code": 401}', "tok123456", 401),
            ('{"error": "Authorization: Basic dXNlcjpzZWNyZXRwYXNz", "code": 401}', "dXNlcjpzZWNyZXRwYXNz", 401),
            ('{"error": "Proxy-Authorization: Basic dXNlcjpzZWNyZXRwYXNz", "code": 401}', "dXNlcjpzZWNyZXRwYXNz", 401),
            ('{"Authorization": "Basic dXNlcjpzZWNyZXRwYXNz", "code": 401}', "dXNlcjpzZWNyZXRwYXNz", 401),
        )
        for raw, secret, expected_code in cases:
            for fn_name, fn in (
                ("qzone", lambda text: redact_secret_text(text, limit=300)),
                ("privacy", lambda text: redact_privacy_secret_text(text, placeholder="***", preserve_quotes=True)),
            ):
                with self.subTest(fn=fn_name, raw=raw):
                    out = fn(raw)
                    self.assertNotIn(secret, out)
                    self.assertIn("***", out)
                    parsed = json.loads(out)
                    if expected_code is not None:
                        self.assertEqual(parsed["code"], expected_code)
                    if "error" in parsed and "Basic" in raw:
                        self.assertIn("Basic ***", parsed["error"])
                    if "error" in parsed and "Bearer" in raw:
                        self.assertIn("Bearer ***", parsed["error"])

    def test_preserves_valid_json_for_numeric_secret_values(self):
        cases = (
            ('{"token": 123456, "ok": false}', {"token": "***", "ok": False}),
            ('{"api_key": 999888}', {"api_key": "***"}),
            ('{"custom_token": 777666, "uin": 10001, "ok": true}', {"custom_token": "***", "uin": "***", "ok": True}),
        )
        for raw, expected in cases:
            with self.subTest(raw=raw):
                out = redact_secret_text(raw, limit=240)
                parsed = json.loads(out)
                self.assertEqual(parsed, expected)

    def test_preserves_valid_json_for_escaped_and_mixed_quotes(self):
        raw = '{"skey": "sec\'ret", "p_skey": "a\\"b", "token": "tok\\"en", "ok": true}'
        out = redact_secret_text(raw, limit=240)
        self.assertNotIn("sec'ret", out)
        self.assertNotIn('a\\"b', out)
        self.assertNotIn('tok\\"en', out)
        parsed = json.loads(out)
        self.assertEqual(parsed, {"skey": "***", "p_skey": "***", "token": "***", "ok": True})

        nested = json.dumps({
            "raw": json.dumps({
                "Authorization": "Bearer nestedSecret999",
                "error": "Authorization: Basic bmVzdGVkOnBhc3M=",
            }),
            "code": 401,
        })
        nested_out = redact_secret_text(nested, limit=400)
        self.assertNotIn("nestedSecret999", nested_out)
        self.assertNotIn("bmVzdGVkOnBhc3M=", nested_out)
        outer = json.loads(nested_out)
        self.assertEqual(outer["code"], 401)
        inner = json.loads(outer["raw"])
        self.assertEqual(inner["Authorization"], "Bearer ***")
        self.assertEqual(inner["error"], "Authorization: Basic ***")

    def test_preserves_valid_json_for_nested_assignments_urls_and_basic_headers(self):
        nested_cases = (
            (
                json.dumps({"raw": json.dumps({"error": "token=secret123"})}),
                "secret123",
                lambda outer: json.loads(outer["raw"])["error"] == "token=***",
            ),
            (
                json.dumps({"raw": json.dumps({"error": "api_key=secret123"})}),
                "secret123",
                lambda outer: json.loads(outer["raw"])["error"] == "api_key=***",
            ),
            (
                json.dumps({"raw": json.dumps({"error": "token: secret123"})}),
                "secret123",
                lambda outer: json.loads(outer["raw"])["error"] == "token: ***",
            ),
            (
                json.dumps({"raw": json.dumps({"error": "secret: mypass999"})}),
                "mypass999",
                lambda outer: json.loads(outer["raw"])["error"] == "secret: ***",
            ),
            (
                json.dumps({"error": 'password="secret123"'}),
                "secret123",
                lambda outer: outer["error"] == 'password="***"',
            ),
            (
                json.dumps({"error": 'token="mysecret999"'}),
                "mysecret999",
                lambda outer: outer["error"] == 'token="***"',
            ),
            (
                json.dumps({"error": 'api_key="mysecret999"'}),
                "mysecret999",
                lambda outer: outer["error"] == 'api_key="***"',
            ),
            (
                json.dumps({"error": 'token=abc"def'}),
                "abc",
                lambda outer: outer["error"] == 'token=***"def',
            ),
            (
                json.dumps({"raw": json.dumps({"token": "nestedTok888", "ok": True})}),
                "nestedTok888",
                lambda outer: json.loads(outer["raw"]) == {"token": "***", "ok": True},
            ),
            (
                json.dumps({"raw": json.dumps({"token": 654321, "ok": True})}),
                "654321",
                lambda outer: json.loads(outer["raw"]) == {"token": "***", "ok": True},
            ),
            (
                json.dumps({"raw": json.dumps({"url": "https://api.example.com/v1?api_key=secret123"})}),
                "secret123",
                lambda outer: json.loads(outer["raw"])["url"] == "https://api.example.com/v1?api_key=***",
            ),
            (
                json.dumps({"raw": json.dumps({"Authorization": "Basic bmVzdGVkOnBhc3M="})}),
                "bmVzdGVkOnBhc3M=",
                lambda outer: json.loads(outer["raw"])["Authorization"] == "Basic ***",
            ),
            (
                json.dumps({"raw": json.dumps({"Proxy-Authorization": "Basic bmVzdGVkOnBhc3M="})}),
                "bmVzdGVkOnBhc3M=",
                lambda outer: json.loads(outer["raw"])["Proxy-Authorization"] == "Basic ***",
            ),
        )
        for raw, secret, check in nested_cases:
            for fn_name, fn in (
                ("qzone", lambda text: redact_secret_text(text, limit=400)),
                ("privacy", lambda text: redact_privacy_secret_text(text, placeholder="***", preserve_quotes=True)),
            ):
                with self.subTest(fn=fn_name, raw=raw):
                    out = fn(raw)
                    self.assertNotIn(secret, out)
                    self.assertIn("***", out)
                    parsed = json.loads(out)
                    self.assertTrue(check(parsed), f"unexpected parsed payload: {parsed!r} from {out!r}")

    def test_redacts_nested_qzone_json_quoted_pairs_and_single_quoted_dicts(self):
        nested_qzone = json.dumps({
            "raw": json.dumps({
                "g_tk": 123456,
                "uin": 987654321,
                "p_uin": "o0987654321",
                "skey": "@AbCdEf123",
                "p_skey": "XyZ987654",
                "bkn": -12345,
                "ok": True,
            }),
        })
        for fn_name, fn in (
            ("qzone", lambda text: redact_secret_text(text, limit=1000)),
            ("privacy", lambda text: redact_privacy_secret_text(text, placeholder="***", preserve_quotes=True)),
        ):
            with self.subTest(fn=fn_name, case="nested_qzone_json"):
                out = fn(nested_qzone)
                for secret in ("123456", "987654321", "o0987654321", "@AbCdEf123", "XyZ987654", "-12345"):
                    self.assertNotIn(secret, out)
                outer = json.loads(out)
                inner = json.loads(outer["raw"])
                self.assertEqual(
                    inner,
                    {
                        "g_tk": "***",
                        "uin": "***",
                        "p_uin": "***",
                        "skey": "***",
                        "p_skey": "***",
                        "bkn": "***",
                        "ok": True,
                    },
                )

        quoted_skey_cases = (
            (
                json.dumps({"error": 'skey="secret123"'}),
                lambda outer: outer["error"] == 'skey="***"',
            ),
            (
                json.dumps({"error": "skey='secret123'"}),
                lambda outer: outer["error"] == "skey='***'",
            ),
            (
                json.dumps({"raw": json.dumps({"error": 'skey="secret123"'})}),
                lambda outer: json.loads(outer["raw"])["error"] == 'skey="***"',
            ),
            (
                json.dumps({"error": "{'g_tk': 123456, 'skey': 'secret123'}"}),
                lambda outer: outer["error"] == "{'g_tk': '***', 'skey': '***'}",
            ),
            (
                json.dumps({"raw": json.dumps({"error": "{'g_tk': 123456, 'skey': 'secret123'}"})}),
                lambda outer: json.loads(outer["raw"])["error"] == "{'g_tk': '***', 'skey': '***'}",
            ),
        )
        for raw, check in quoted_skey_cases:
            with self.subTest(raw=raw):
                out = redact_secret_text(raw, limit=600)
                self.assertNotIn("secret123", out)
                self.assertNotIn("123456", out)
                parsed = json.loads(out)
                self.assertTrue(check(parsed), f"unexpected parsed payload: {parsed!r} from {out!r}")

        plain_skey = redact_secret_text('skey="secret123" p_skey=\'secret456\'', limit=200)
        self.assertEqual(plain_skey, 'skey="***" p_skey=\'***\'')

        url_qzone = redact_secret_text(
            "https://user.qzone.qq.com/cgi-bin/emotion?g_tk=123456&uin=987654&ok=1",
            limit=240,
        )
        self.assertEqual(
            url_qzone,
            "https://user.qzone.qq.com/cgi-bin/emotion?g_tk=***&uin=***&ok=1",
        )

    def test_preserves_valid_json_when_nested_secrets_end_with_backslashes(self):
        cases = (
            (
                json.dumps({"raw": json.dumps({"token": "secret123\\", "ok": True})}),
                "secret123",
                lambda outer: json.loads(outer["raw"]) == {"token": "***", "ok": True},
            ),
            (
                json.dumps({"raw": json.dumps({"token": "secret123\\\\", "ok": True})}),
                "secret123",
                lambda outer: json.loads(outer["raw"]) == {"token": "***", "ok": True},
            ),
            (
                json.dumps({"raw": json.dumps({"token": "\\", "ok": True})}),
                "\\",
                lambda outer: json.loads(outer["raw"]) == {"token": "***", "ok": True},
            ),
            (
                json.dumps({"error": 'password="secret123\\\\", user="alice"'}),
                "secret123",
                lambda outer: outer["error"] == 'password="***", user="alice"',
            ),
        )
        for raw, secret, check in cases:
            for fn_name, fn in (
                ("qzone", lambda text: redact_secret_text(text, limit=600)),
                ("privacy", lambda text: redact_privacy_secret_text(text, placeholder="***", preserve_quotes=True)),
            ):
                with self.subTest(fn=fn_name, raw=raw):
                    out = fn(raw)
                    if secret != "\\":
                        self.assertNotIn(secret, out)
                    parsed = json.loads(out)
                    self.assertTrue(check(parsed), f"unexpected parsed payload: {parsed!r} from {out!r}")

    def test_redacts_double_and_triple_nested_quoted_passwords_and_basic_auth(self):
        cases = (
            (
                json.dumps({"raw": json.dumps({"error": 'password="secret123"'})}),
                "secret123",
                lambda outer: json.loads(outer["raw"])["error"] == 'password="***"',
            ),
            (
                json.dumps({"raw": json.dumps({"error": 'Authorization: "Basic dXNlcjpwYXNz"'})}),
                "dXNlcjpwYXNz",
                lambda outer: json.loads(outer["raw"])["error"] == 'Authorization: "Basic ***"',
            ),
            (
                json.dumps({"raw": json.dumps({"error": 'Proxy-Authorization: "Basic dXNlcjpwYXNz"'})}),
                "dXNlcjpwYXNz",
                lambda outer: json.loads(outer["raw"])["error"] == 'Proxy-Authorization: "Basic ***"',
            ),
            (
                json.dumps({
                    "outer": json.dumps({
                        "mid": json.dumps({
                            "error": 'password="secret123"',
                            "token": "tok\\",
                            "Authorization": "Basic dXNlcjpwYXNz",
                            "ok": True,
                        }),
                    }),
                }),
                "secret123",
                lambda outer: json.loads(json.loads(outer["outer"])["mid"]) == {
                    "error": 'password="***"',
                    "token": "***",
                    "Authorization": "Basic ***",
                    "ok": True,
                },
            ),
        )
        for raw, secret, check in cases:
            for fn_name, fn in (
                ("qzone", lambda text: redact_secret_text(text, limit=800)),
                ("privacy", lambda text: redact_privacy_secret_text(text, placeholder="***", preserve_quotes=True)),
            ):
                with self.subTest(fn=fn_name, raw=raw):
                    out = fn(raw)
                    self.assertNotIn(secret, out)
                    self.assertNotIn("dXNlcjpwYXNz", out)
                    parsed = json.loads(out)
                    self.assertTrue(check(parsed), f"unexpected parsed payload: {parsed!r} from {out!r}")

    def test_handles_deep_nesting_embedded_json_and_non_sensitive_usage_fields(self):
        # 1) Deeply nested JSON-in-JSON beyond depth cap stays safe (no RecursionError)
        deep = json.dumps({"token": "deepSecret999", "ok": True})
        for _ in range(11):
            deep = json.dumps({"raw": deep})
        out_deep = redact_privacy_secret_text(deep, placeholder="***", preserve_quotes=True)
        parsed_deep = json.loads(out_deep)
        self.assertIsInstance(parsed_deep, dict)

        # 2) Deeply nested container dicts stay safe without RecursionError and redact leaf secrets
        container = {"token": "containerSecret777", "ok": True}
        for _ in range(150):
            container = {"nested": container}
        out_container = redact_privacy_secret_text(json.dumps(container), placeholder="***", preserve_quotes=True)
        self.assertNotIn("containerSecret777", out_container)
        cur = json.loads(out_container)
        for _ in range(150):
            cur = cur["nested"]
        self.assertEqual(cur, {"token": "***", "ok": True})

        # 3) Embedded JSON in plain text prefix and quoted secret containing braces
        embedded = "HTTP 500 body: " + json.dumps({"raw": json.dumps({"g_tk": 123456, "skey": "secret123"})})
        embedded_out = redact_secret_text(embedded, limit=600)
        self.assertNotIn("123456", embedded_out)
        self.assertNotIn("secret123", embedded_out)
        self.assertEqual(
            json.loads(json.loads(embedded_out.split("body: ", 1)[1])["raw"]),
            {"g_tk": "***", "skey": "***"},
        )

        quoted_with_braces = "password='mysecret {\"ok\": true}'"
        self.assertEqual(
            redact_privacy_secret_text(quoted_with_braces, placeholder="***", preserve_quotes=True),
            "password='***'",
        )

        # 4) Non-sensitive usage token counters stay intact while sensitive nested containers redact
        usage = json.dumps({
            "usage": {"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165},
            "Set-Cookie": "sid=topsecret",
            "cookies": {"raw": "uin=o123; skey=abc"},
            "pwd": "mypassword",
        })
        usage_out = json.loads(redact_privacy_secret_text(usage, placeholder="***", preserve_quotes=True))
        self.assertEqual(usage_out["usage"], {"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165})
        self.assertEqual(usage_out["Set-Cookie"], "***")
        self.assertEqual(usage_out["cookies"], "***")
        self.assertEqual(usage_out["pwd"], "***")

    def test_redacts_generic_api_keys_bearer_basic_and_urls(self):
        samples = (
            ("api_key=sk-1234567890abcdef123456 failed", "sk-1234567890abcdef123456"),
            ("https://api.example.com/v1?api_key=secret_q_99&x=1", "secret_q_99"),
            ("DEEPSEEK_API_KEY=sk-ds9876543210abcdef123456", "sk-ds9876543210abcdef123456"),
            ("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abcdef123456.sig123456", "eyJhbGciOiJIUzI1NiJ9"),
            ("Authorization: Basic dXNlcjpzZWNyZXRwYXNz", "dXNlcjpzZWNyZXRwYXNz"),
        )
        for raw, secret in samples:
            with self.subTest(secret=secret):
                out = redact_secret_text(raw, limit=240)
                self.assertNotIn(secret, out)
                self.assertIn("***", out)

    def test_embedded_json_scanner_linear_time_for_unclosed_quote_and_url_braces(self):
        payloads = (
            ("unclosed_double_quote", '"' + "{" * 16000),
            ("unclosed_single_quote", "'" + "{" * 16000),
            ("url_braces", "https://example.com/" + "{" * 16000),
            ("url_braces_then_json", "https://example.com/" + "{" * 16000 + ' {"token": "secret123"}'),
        )
        for name, raw in payloads:
            for fn_name, fn in (
                ("privacy", lambda text: redact_privacy_secret_text(text)),
                ("qzone", lambda text: redact_secret_text(text, limit=240)),
            ):
                with self.subTest(case=name, fn=fn_name):
                    start = time.perf_counter()
                    out = fn(raw)
                    elapsed = time.perf_counter() - start
                    self.assertLess(elapsed, 0.05, f"{name}/{fn_name} took {elapsed:.4f}s")
                    self.assertNotIn("secret123", out)

    def test_embedded_json_duplicate_keys_never_reemit_raw_secret(self):
        cases = (
            (
                'HTTP 500: {"api_key": "sk-1234567890abcdef123456", "api_key": null}',
                "sk-1234567890abcdef123456",
            ),
            (
                'HTTP 500: {"token": "secret123", "token": null}',
                "secret123",
            ),
            (
                'HTTP 500: {"msg": "Bearer sk-1234567890abcdef123456", "msg": "ok"}',
                "sk-1234567890abcdef123456",
            ),
            (
                'err: {"a": {"skey": "secret123", "skey": "***"}}',
                "secret123",
            ),
        )
        for raw, secret in cases:
            for fn_name, fn in (
                ("privacy", lambda text: redact_privacy_secret_text(text)),
                ("qzone", lambda text: redact_secret_text(text, limit=300)),
            ):
                with self.subTest(fn=fn_name, raw=raw):
                    out = fn(raw)
                    self.assertNotIn(secret, out)
                    prefix, payload = out.split(": ", 1)
                    self.assertTrue(prefix)
                    self.assertIsInstance(json.loads(payload), dict)

    def test_redacts_secret_bearing_json_dict_keys(self):
        cases = (
            (
                '{"https://user:supersecret@example.com/a": "v"}',
                "supersecret",
                lambda parsed: any(
                    k.startswith("https://user:") and k.endswith("@example.com/a") and "supersecret" not in k
                    for k in parsed
                ),
            ),
            (
                '{"sk-1234567890abcdef123456": "v"}',
                "sk-1234567890abcdef123456",
                lambda parsed: list(parsed.values()) == ["v"],
            ),
            (
                '{"eyJhbGciOiJIUzI1NiJ9.abcdef123456.sig123456": "v"}',
                "eyJhbGciOiJIUzI1NiJ9",
                lambda parsed: list(parsed.values()) == ["v"],
            ),
            (
                '{"https://api.example.com/v1?key=AIzaSyDummyKey1234567890abcd": "v"}',
                "AIzaSyDummyKey1234567890abcd",
                lambda parsed: list(parsed.values()) == ["v"],
            ),
        )
        for raw, secret, check in cases:
            for fn_name, fn in (
                ("privacy", lambda text: redact_privacy_secret_text(text)),
                ("qzone", lambda text: redact_secret_text(text, limit=300)),
            ):
                with self.subTest(fn=fn_name, raw=raw):
                    out = fn(raw)
                    self.assertNotIn(secret, out)
                    parsed = json.loads(out)
                    self.assertTrue(check(parsed), f"unexpected parsed payload: {parsed!r}")

        qzone_key = redact_secret_text('{"skey=secret123": "v"}', limit=240)
        self.assertNotIn("secret123", qzone_key)
        self.assertEqual(json.loads(qzone_key), {"skey=***": "v"})

    def test_redacts_quoted_plain_text_bearer_and_basic_credentials(self):
        cases = (
            ('Authorization: Bearer "secret123456"', "secret123456", "Authorization: Bearer <hidden>", 'Authorization: Bearer "***"'),
            ("Authorization: Bearer 'secret123456'", "secret123456", "Authorization: Bearer <hidden>", "Authorization: Bearer '***'"),
            ('Authorization: Basic "dXNlcjpwYXNz"', "dXNlcjpwYXNz", "Authorization: Basic <hidden>", 'Authorization: Basic "***"'),
            ("Proxy-Authorization: Basic 'dXNlcjpwYXNz'", "dXNlcjpwYXNz", "Proxy-Authorization: Basic <hidden>", "Proxy-Authorization: Basic '***'"),
            ('Authorization: Bearer "secret123456', "secret123456", "Authorization: Bearer <hidden>", "Authorization: Bearer ***"),
            ('Authorization: Basic "dXNlcjpwYXNz', "dXNlcjpwYXNz", "Authorization: Basic <hidden>", "Authorization: Basic ***"),
        )
        for raw, secret, expected_privacy, expected_qzone in cases:
            with self.subTest(raw=raw):
                out_privacy = redact_privacy_secret_text(raw)
                self.assertNotIn(secret, out_privacy)
                self.assertEqual(out_privacy, expected_privacy)

                out_qzone = redact_secret_text(raw, limit=240)
                self.assertNotIn(secret, out_qzone)
                self.assertEqual(out_qzone, expected_qzone)

        json_wrapped = json.dumps({"error": 'Authorization: Bearer "secret123456" / Authorization: Basic "dXNlcjpwYXNz"'})
        for fn_name, fn in (
            ("privacy", lambda text: redact_privacy_secret_text(text, placeholder="***", preserve_quotes=True)),
            ("qzone", lambda text: redact_secret_text(text, limit=300)),
        ):
            with self.subTest(fn=fn_name, case="json_wrapped_quoted_scheme"):
                out = fn(json_wrapped)
                self.assertNotIn("secret123456", out)
                self.assertNotIn("dXNlcjpwYXNz", out)
                parsed = json.loads(out)
                self.assertEqual(
                    parsed["error"],
                    'Authorization: Bearer "***" / Authorization: Basic "***"',
                )

        # Empty quoted Bearer/Basic header in malformed JSON must not swallow the next key
        empty_bearer = '{"Authorization": "Bearer ", "code": 401'
        self.assertEqual(
            redact_privacy_secret_text(empty_bearer, placeholder="***", preserve_quotes=True),
            empty_bearer,
        )
        empty_basic = '{"Authorization": "Basic ", "code": 401'
        self.assertEqual(
            redact_privacy_secret_text(empty_basic, placeholder="***", preserve_quotes=True),
            empty_basic,
        )


if __name__ == "__main__":
    unittest.main()
