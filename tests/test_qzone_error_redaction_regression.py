"""qzone.protocol.redact_secret_text 回归测试（#secretmask-4）。

qzone 的 ``redact_secret_text`` 被 service/diagnostics/qzone_client 当作通用错误文本
脱敏器使用。这里锁定两点：服务端凭据形态（api_key=sk-...、?api_key=、环境变量赋值、
JSON 字段）必须委托统一 privacy 脱敏器遮掉；原有 QQ cookie 键（skey/p_skey/g_tk 等）
的掩码与“先脱敏后按 limit 截断”的行为不退化。
"""

import inspect
import unittest

from companion_v2.qzone import protocol as P


class QzoneSecretRedactionRegressionTests(unittest.TestCase):
    def test_generic_api_key_assignments_are_redacted(self):
        secret = "sk-" + "ant-api03-" + "abcdefghij" + "klmnopqrstuvwxyz"
        for raw in (
            f"api_key={secret}",
            f"api_key={secret} timeout after 10s",
            f"DEEPSEEK_API_KEY={secret}",
            f"reason=api_key={secret}; retry=false",
        ):
            cleaned = P.redact_secret_text(raw, limit=200)
            self.assertNotIn(secret, cleaned, raw)
            self.assertNotIn("abcdefghijklmnopqrstuvwxyz", cleaned, raw)
            self.assertIn("api_key=", cleaned.lower(), raw)

    def test_api_key_url_query_is_redacted_and_host_is_kept(self):
        secret = "sk-" + "proj-" + "abcdefghijklmnopqrstuvwxyz" + "0123456789"
        raw = f"POST https://api.example.com/v1/chat?api_key={secret}&stream=1 failed: 502"
        cleaned = P.redact_secret_text(raw)
        self.assertNotIn(secret, cleaned)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz", cleaned)
        self.assertIn("https://api.example.com/v1/chat?api_key=", cleaned)
        self.assertIn("stream=1", cleaned)

    def test_json_api_key_field_is_redacted(self):
        secret = "sk-proj-abcdefghijklmnop"
        raw = '{"api_key": "' + secret + '", "model": "deepseek-chat", "http_status": 401}'
        cleaned = P.redact_secret_text(raw, limit=200)
        self.assertNotIn(secret, cleaned)
        self.assertNotIn("abcdefghijklmnop", cleaned)
        self.assertIn("api_key", cleaned)
        self.assertIn("deepseek-chat", cleaned)

    def test_standalone_sk_token_is_redacted(self):
        secret = "sk-" + "proj-" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ" + "0123456789"
        cleaned = P.redact_secret_text(f"upstream rejected token {secret} with HTTP 401")
        self.assertNotIn(secret, cleaned)
        self.assertNotIn("ABCDEFGHIJKLMNOPQRSTUVWXYZ", cleaned)
        self.assertIn("HTTP 401", cleaned)

    def test_qq_cookie_pairs_keep_original_masking(self):
        raw = "uin=o12345; skey=@abcdef; p_skey=xyz123; g_tk=123456; bkn=654321"
        self.assertEqual(
            P.redact_secret_text(raw),
            "uin=***; skey=***; p_skey=***; g_tk=***; bkn=***",
        )
        self.assertEqual(P.redact_secret_text("p_skey=SECRETVALUE123 code=-3000"),
                         "p_skey=*** code=-3000")

    def test_qq_cookie_json_fields_keep_original_masking(self):
        self.assertEqual(
            P.redact_secret_text('{"p_skey": "xyz123", "g_tk": 123456}'),
            '{"p_skey": "***", "g_tk": "***"}',
        )
        # 单引号 JSON 键原有正则会把引号归一成双引号；qzonetoken 可能先被统一脱敏器
        # 按 token 赋值遮成 <hidden>，这里只锁定凭据不泄漏、键位仍保留。
        cleaned = P.redact_secret_text(
            "{'skey': 'SECRET', 'qzonetoken': 'TOKEN999', 'uin': 'o10001'}"
        )
        for leaked in ("SECRET", "TOKEN999", "o10001"):
            self.assertNotIn(leaked, cleaned)
        self.assertEqual(
            P.redact_secret_text('{"skey": "MYSECRET", "uin": "o10001", "bkn": 123}'),
            '{"skey": "***", "uin": "***", "bkn": "***"}',
        )

    def test_generic_and_qq_cookie_secrets_both_redacted_in_same_text(self):
        api_secret = "sk-" + "ant-api03-" + "abcdefghij" + "klmnopqrstuvwxyz"
        raw = (f"HTTP 500 api_key={api_secret} "
               "cookie=uin=o12345; p_skey=QQSECRETPK; skey=QQSECRETSK; g_tk=987654")
        cleaned = P.redact_secret_text(raw, limit=200)
        for leaked in (api_secret, "abcdefghijklmnopqrstuvwxyz", "QQSECRETPK", "QQSECRETSK", "987654"):
            self.assertNotIn(leaked, cleaned)
        self.assertIn("api_key=<hidden>", cleaned)
        self.assertIn("p_skey=***", cleaned)
        self.assertIn("skey=***", cleaned)
        self.assertIn("g_tk=***", cleaned)

    def test_redaction_happens_before_limit_truncation(self):
        secret = "sk-" + "ant-api03-" + "AAAABBBB" + "CCCCDDDD" + "EEEEFFFF"
        raw = "x" * 140 + f" api_key={secret}"
        cleaned = P.redact_secret_text(raw, limit=160)
        self.assertLessEqual(len(cleaned), 160)
        self.assertNotIn(secret, cleaned)
        self.assertNotIn("AAAABBBBCCCCDDDD", cleaned)
        self.assertIn("api_key=<hidden>", cleaned)

    def test_long_secret_never_survives_small_limit_boundary(self):
        secret = "sk-" + "proj-" + "A" * 300
        cleaned = P.redact_secret_text(f"api_key={secret}", limit=20)
        self.assertEqual(cleaned, "api_key=<hidden>")
        self.assertLessEqual(len(cleaned), 20)

    def test_long_text_default_limit_is_bounded_after_redaction(self):
        secret = "sk-" + "proj-" + "abcdefghijklmnopqrstuvwxyz" + "0123456789"
        raw = ("log line\n\t" * 40) + f"api_key={secret} trailing"
        cleaned = P.redact_secret_text(raw)
        self.assertLessEqual(len(cleaned), 160)
        self.assertNotIn("\n", cleaned)
        self.assertNotIn("\t", cleaned)
        self.assertNotIn(secret, cleaned)

    def test_signature_and_edge_inputs_unchanged(self):
        signature = inspect.signature(P.redact_secret_text)
        parameters = list(signature.parameters.values())
        self.assertEqual([item.name for item in parameters], ["text", "limit"])
        self.assertIs(parameters[1].kind, inspect.Parameter.KEYWORD_ONLY)
        self.assertEqual(parameters[1].default, 160)
        self.assertEqual(P.redact_secret_text(None), "")
        self.assertEqual(P.redact_secret_text(""), "")
        self.assertIsInstance(P.redact_secret_text(12345), str)
        self.assertEqual(P.redact_secret_text(12345), "12345")
        self.assertIn("redact_secret_text", P.__all__)

    def test_ordinary_diagnostic_text_is_not_mangled(self):
        raw = "QQ 空间返回 HTTP 502，接口响应缺少 JSON (retry 2/3)"
        self.assertEqual(P.redact_secret_text(raw), raw)


if __name__ == "__main__":
    unittest.main()
