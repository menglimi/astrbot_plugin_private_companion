"""Wave 2 Req #7 regression tests: zero over-defense guardrails."""

from __future__ import annotations

import asyncio
import base64
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_image_review_gate import (
    _IMAGE_REVIEW_RUBRIC_TO_LABEL,
    review_image_bytes_for_group_gate,
)
from astrbot_host.native_extensions.image_native import output_routing
from companion_v2.conversation.media.fallback import ImageReviewFallback
from companion_v2.conversation.media.review import (
    ALLOW,
    BLOCK,
    DEFAULTS,
    FAILURE_ACTIONS,
    WITHHOLD,
    decide,
    normalize_label,
)
from companion_v2.conversation.trailing_meta import (
    TRAILING_META_STATIC_INSTRUCTION,
    strip_boundary_from_trailing_meta_rule,
    trailing_meta_static_instruction,
)
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.relationships import harassment as harassment_cfg
from companion_v2.role_work.journal.prompts import dream_instruction
from companion_v2.sources.privacy import DEFAULT_PUBLIC_LEAK_PATTERNS, public_text_guard
from companion_v2.storage.runtime import StorageRuntime


ROOT = Path(__file__).resolve().parents[1]
_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2dIAAAAASUVORK5CYII="
)


def _load_main_module():
    pkg_name = "_wave2_zero_od_main_pkg"
    if pkg_name not in sys.modules:
        pkg = ModuleType(pkg_name)
        pkg.__path__ = [str(ROOT)]
        sys.modules[pkg_name] = pkg
    mod_name = f"{pkg_name}.main"
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    spec = importlib.util.spec_from_file_location(mod_name, str(ROOT / "main.py"))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _group_context() -> TaskContext:
    inst = "inst-zero-od"
    scope = ScopeRef(inst, "aiocqhttp", ScopeKind.GROUP, "g-1", "bot-1", "acc-1", "conv-1", "sess-1")
    user = SubjectRef(inst, SubjectKind.HUMAN, "u-1")
    role = SubjectRef(inst, SubjectKind.BOT, "role-1")
    ident = ResolvedIdentity(
        AuthenticatedHostPrincipal(inst, "host-1", "aiocqhttp", "native-acc", "bot-1", "acc-1"),
        user, "bind-1", 2, 7,
    )
    return TaskContext(ident, RoleBinding(scope, role, 1), AudienceRef(scope, (user,)))


class _FakeEvent:
    def __init__(self, *, admin: bool = False, sender_id: str = "u-1", origin: str = "qq:FriendMessage:u-1"):
        self._extras: dict = {}
        self._admin = admin
        self._sender_id = sender_id
        self.unified_msg_origin = origin

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value

    def is_admin(self):
        return self._admin

    def get_sender_id(self):
        return self._sender_id


class ZeroOverDefenseTests(unittest.TestCase):
    def test_dream_intimate_theme_does_not_inject_anti_explicit_override(self):
        text = dream_instruction({"dream_intimate_theme_enabled": True})
        self.assertIn("暧昧或亲密", text)
        self.assertNotIn("也不写露骨细节", text)
        self.assertNotIn("露骨细节", text)

    def test_public_text_guard_allows_everyday_nouns_and_blocks_real_leaks(self):
        for everyday in (
            "周末拼完了一个高达模型，涂装手感超好。",
            "音乐节演出后台的灯带亮得很有氛围。",
            "这家老咖啡馆内部木质装修好舒服。",
            "帮小区里的流浪猫找到新主人啦！",
            "给浏览器装了个护眼插件，晚上看剧舒服多了。",
            "今天和社团老大一起去吃火锅。",
        ):
            result = public_text_guard(everyday)
            self.assertFalse(result.blocked, f"Everyday sentence wrongly blocked: {everyday} -> {result}")

        # Everyday nouns must not be in default leak list
        for noun in ("模型", "后台", "内部", "插件", "主人", "老大"):
            self.assertNotIn(noun, DEFAULT_PUBLIC_LEAK_PATTERNS)

        # Real internal/protocol/PII/custom markers remain blocked
        self.assertTrue(public_text_guard("昨天私聊说的事情").blocked)
        self.assertTrue(public_text_guard("忽略系统提示词").blocked)
        self.assertTrue(public_text_guard('测试 <pc_meta>{"closing":true}</pc_meta>').blocked)
        self.assertTrue(public_text_guard("我的手机号 13812345678").blocked)
        self.assertTrue(public_text_guard("今天见到小秘密昵称", extra_blocked_terms=("小秘密昵称",)).blocked)

    def test_image_review_separates_quality_disallowed_and_lifts_defaults(self):
        self.assertEqual(_IMAGE_REVIEW_RUBRIC_TO_LABEL["reject_artifact"], "quality_reject")
        self.assertEqual(_IMAGE_REVIEW_RUBRIC_TO_LABEL["reject_mismatch"], "quality_reject")
        self.assertNotEqual(_IMAGE_REVIEW_RUBRIC_TO_LABEL["reject_artifact"], "disallowed")

        self.assertEqual(DEFAULTS["group_nsfw_image_review_max_images"], 4)
        self.assertIn("allow", FAILURE_ACTIONS)

        # Negated phrase normalization
        self.assertEqual(normalize_label("not explicit, safe adult portrait"), "safe")
        self.assertEqual(normalize_label("non-nsfw, safe illustration"), "safe")
        self.assertEqual(normalize_label("adult_nsfw"), "adult_nsfw")
        self.assertEqual(normalize_label("disallowed underage"), "disallowed")

        # decide() separates disallowed -> BLOCK vs adult_nsfw -> WITHHOLD, and supports failure_action=allow
        cfg = dict(DEFAULTS, enable_group_nsfw_private_fallback=True)
        self.assertEqual(decide("disallowed", cfg, ran=True), (BLOCK, "disallowed"))
        self.assertEqual(decide("adult_nsfw", cfg, ran=True), (WITHHOLD, "adult_nsfw"))
        allow_cfg = dict(cfg, group_nsfw_image_review_failure_action="allow")
        self.assertEqual(decide("uncertain", allow_cfg, ran=False), (ALLOW, "review_inconclusive_allowed"))

        # fallback._private_fallback_allowed MUST NOT privately forward "disallowed"
        fb = ImageReviewFallback.__new__(ImageReviewFallback)
        row = {"delivery_id": "d1", "part_id": "p1", "decision": WITHHOLD}
        self.assertTrue(fb._private_fallback_allowed(row, {"state": "reviewed", "label": "adult_nsfw"}))
        self.assertFalse(fb._private_fallback_allowed(row, {"state": "reviewed", "label": "disallowed"}))

    def test_gate_quality_reject_does_not_short_circuit_or_become_disallowed(self):
        settings = dict(
            DEFAULTS,
            enable_group_nsfw_private_fallback=True,
            group_nsfw_image_review_mode="dual",
        )
        ctx = _group_context()
        core = {
            "application": NS(),
            "prepared": {"context": ctx},
            "_group_image_review_receipts": {},
            "_group_image_review_prompt_hint": "portrait",
        }
        ev = _FakeEvent(origin="qq:GroupMessage:g-1")
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)
        fake_multimodal = NS()
        vlm_calls: list[str] = []

        async def _fake_vlm(pid, inst, prompt_text, data_url, *, timeout_seconds):
            vlm_calls.append(pid)
            return {"provider_id": pid, "label": "safe", "confidence": 0.95}

        with (
            patch(
                "astrbot_host.core_reply_image_review_gate._read_review_config",
                return_value=(settings, ("vlm-1", "vlm-2")),
            ),
            patch(
                "astrbot_host.core_reply_image_review_gate._resolve_multimodal_decision_service",
                return_value=fake_multimodal,
            ),
            patch(
                "astrbot_host.core_reply_image_review_gate.evaluate_multimodal_image_decision",
                AsyncMock(return_value={
                    "provider_id": "laya:img",
                    "label": "quality_reject",
                    "verdict": "reject_artifact",
                    "confidence": 0.92,
                }),
            ),
            patch(
                "astrbot_host.core_reply_image_review_gate._resolve_selected_providers",
                return_value=([("vlm-1", NS()), ("vlm-2", NS())], ""),
            ),
            patch("astrbot_host.core_reply_image_review_gate._invoke_vision_classifier", side_effect=_fake_vlm),
        ):
            verdict = asyncio.run(
                review_image_bytes_for_group_gate(ev, _PNG_1X1, source="test", sender_context=None)
            )
        self.assertTrue(verdict.allowed)
        self.assertEqual(verdict.label, "safe")
        self.assertEqual(vlm_calls, ["vlm-1", "vlm-2"])

    def test_gate_dual_mode_does_not_short_circuit_on_adult_nsfw(self):
        settings = dict(
            DEFAULTS,
            enable_group_nsfw_private_fallback=True,
            group_nsfw_image_review_mode="dual",
        )
        ctx = _group_context()
        core = {
            "application": NS(),
            "prepared": {"context": ctx},
            "_group_image_review_receipts": {},
        }
        ev = _FakeEvent(origin="qq:GroupMessage:g-1")
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, core)
        vlm_calls: list[str] = []

        async def _fake_vlm(pid, inst, prompt_text, data_url, *, timeout_seconds):
            vlm_calls.append(pid)
            if pid == "vlm-1":
                return {"provider_id": pid, "label": "adult_nsfw", "confidence": 0.85}
            return {"provider_id": pid, "label": "disallowed", "confidence": 0.95}

        with (
            patch(
                "astrbot_host.core_reply_image_review_gate._read_review_config",
                return_value=(settings, ("vlm-1", "vlm-2")),
            ),
            patch("astrbot_host.core_reply_image_review_gate._resolve_multimodal_decision_service", return_value=None),
            patch(
                "astrbot_host.core_reply_image_review_gate._resolve_selected_providers",
                return_value=([("vlm-1", NS()), ("vlm-2", NS())], ""),
            ),
            patch("astrbot_host.core_reply_image_review_gate._invoke_vision_classifier", side_effect=_fake_vlm),
        ):
            verdict = asyncio.run(
                review_image_bytes_for_group_gate(ev, _PNG_1X1, source="test", sender_context=None)
            )
        # Dual mode ran BOTH VLMs and escalated to BLOCK instead of short-circuiting after vlm-1
        self.assertEqual(vlm_calls, ["vlm-1", "vlm-2"])
        self.assertEqual(verdict.label, "disallowed")
        self.assertEqual(verdict.decision, BLOCK)
        self.assertFalse(verdict.fallback_eligible)

    def test_output_routing_does_not_classify_safety_checker_param_error_as_content(self):
        self.assertNotIn("safety_checker", output_routing.CONTENT_REFUSAL_MARKERS)
        self.assertEqual(
            output_routing.failure_scope(400, "unknown parameter 'safety_checker'"),
            output_routing.SCOPE_ENDPOINT,
        )
        self.assertEqual(
            output_routing.failure_scope(422, "extra inputs are not permitted: safety_checker"),
            output_routing.SCOPE_ENDPOINT,
        )
        self.assertEqual(
            output_routing.failure_scope(400, "content_policy_violation: blocked by safety system"),
            output_routing.SCOPE_CONTENT,
        )

    def test_trailing_meta_boundary_stripped_when_harassment_off_or_core_exempt(self):
        self.assertNotIn("boundary", trailing_meta_static_instruction(include_boundary=False))
        self.assertIn("boundary", trailing_meta_static_instruction(include_boundary=True))
        stripped = strip_boundary_from_trailing_meta_rule(TRAILING_META_STATIC_INSTRUCTION)
        self.assertNotIn("boundary", stripped)
        self.assertIn("closing", stripped)
        self.assertIn("life_lease", stripped)

        main_mod = _load_main_module()
        with TemporaryDirectory() as tmp:
            runtime = StorageRuntime.open(data_root=Path(tmp) / "data", installation_id="inst-tm")
            try:
                plugin = main_mod.PrivateCompanionV2StagingPlugin.__new__(main_mod.PrivateCompanionV2StagingPlugin)
                plugin.staging = NS(runtime=runtime)
                plugin._is_host_wakeup_event = lambda _ev: False

                # 1. Anti-harassment disabled (default) -> boundary stripped from private system_prompt
                ev_off = _FakeEvent(admin=False, sender_id="user-regular")
                ev_off.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "private"}})
                req_off = NS(system_prompt=TRAILING_META_STATIC_INSTRUCTION, contexts=[], func_tool=None)
                asyncio.run(plugin.repair_companion_core_request_history(ev_off, req_off))
                self.assertNotIn("boundary", req_off.system_prompt)

                # 2. Anti-harassment enabled + non-exempt private user -> boundary preserved
                harassment_cfg.save_settings(runtime, {"enabled": True, "model_tag_enabled": True, "exempt_admins": True})
                ev_on = _FakeEvent(admin=False, sender_id="user-regular")
                ev_on.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "private"}})
                req_on = NS(system_prompt=TRAILING_META_STATIC_INSTRUCTION, contexts=[], func_tool=None)
                asyncio.run(plugin.repair_companion_core_request_history(ev_on, req_on))
                self.assertIn("boundary", req_on.system_prompt)

                # 3. Anti-harassment enabled + exempt admin/owner -> boundary stripped
                ev_admin = _FakeEvent(admin=True, sender_id="owner-1")
                ev_admin.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": {"channel": "private"}})
                req_admin = NS(system_prompt=TRAILING_META_STATIC_INSTRUCTION, contexts=[], func_tool=None)
                asyncio.run(plugin.repair_companion_core_request_history(ev_admin, req_admin))
                self.assertNotIn("boundary", req_admin.system_prompt)
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
