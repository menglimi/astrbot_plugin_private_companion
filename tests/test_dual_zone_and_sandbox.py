"""Tests for dual-zone system prompts, zero-placebo consumption, and persona prompt A/B sandbox."""

from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path
import sys
import threading
import types
from types import SimpleNamespace
import unittest
from unittest.mock import patch


REPO_ROOT = Path(__file__).resolve().parents[1]


class _FakeQuery(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class _FakeConversation:
    def __init__(self, umo: str, cid: str, messages: list[dict], *, title: str = "测试会话"):
        self.user_id = umo
        self.cid = cid
        self.title = title
        self.history = json.dumps(messages, ensure_ascii=False)
        self.updated_at = "2026-12-06T10:00:00+00:00"


class _FakeConversationManager:
    def __init__(self):
        self.session_conversations: dict[str, str] = {}
        self.store: dict[tuple[str, str], _FakeConversation] = {}
        self.write_calls = 0

    def seed(self, umo: str, cid: str, messages: list[dict], *, title: str = "测试会话"):
        self.session_conversations[umo] = cid
        self.store[(umo, cid)] = _FakeConversation(umo, cid, messages, title=title)

    async def get_conversations(self, umo: str | None = None):
        if umo is None:
            return list(self.store.values())
        return [conv for (u, _), conv in self.store.items() if u == umo]

    async def get_curr_conversation_id(self, umo: str):
        return self.session_conversations.get(umo)

    async def get_conversation(self, umo: str, cid: str, create_if_not_exists: bool = False):
        return self.store.get((umo, cid))

    async def update_conversation(self, *args, **kwargs):
        self.write_calls += 1


def _install_fake_astrbot_request(query: dict | None = None, body: dict | None = None, username: str = "admin"):
    req_obj = SimpleNamespace(
        query=_FakeQuery(query or {}),
        username=username,
        headers={},
        body_called=False,
    )

    async def _body():
        req_obj.body_called = True
        return json.dumps(body or {}, ensure_ascii=False).encode("utf-8")

    req_obj.body = _body
    astrbot_mod = sys.modules.setdefault("astrbot", types.ModuleType("astrbot"))
    api_mod = sys.modules.setdefault("astrbot.api", types.ModuleType("astrbot.api"))
    web_mod = types.ModuleType("astrbot.api.web")
    web_mod.request = req_obj
    astrbot_mod.api = api_mod
    api_mod.web = web_mod
    sys.modules["astrbot.api.web"] = web_mod
    return req_obj


class DualZonePromptCatalogTests(unittest.TestCase):
    def test_every_catalog_and_preset_key_has_real_production_consumer(self):
        """Enforce zero unconsumed placebo prompt keys across the catalog and sandbox presets."""
        from companion_v2.system_prompts import catalog, preview

        source_files = [
            p for p in (
                list((REPO_ROOT / "companion_v2").rglob("*.py"))
                + list((REPO_ROOT / "astrbot_host").rglob("*.py"))
            )
            if "system_prompts" not in p.parts and p.name != "soul_sandbox_api.py"
        ]
        corpus = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in source_files)

        missing_catalog = [entry.key for entry in catalog.ENTRIES if entry.key not in corpus]
        self.assertEqual(missing_catalog, [], f"unconsumed catalog keys found: {missing_catalog}")

        missing_presets = [
            key for key in preview.DIRECTOR_PRESET_PROMPTS
            if key not in catalog.FIELD_DEFAULTS or key not in corpus
        ]
        self.assertEqual(missing_presets, [], f"unconsumed preset keys found: {missing_presets}")

    def test_dual_zone_compose_preserves_locked_protocols_even_when_edited_or_disabled(self):
        from companion_v2.foundation.refs import SubjectKind
        from companion_v2.system_prompts import catalog, dual_zone
        from companion_v2.system_prompts.context import SystemPromptContext

        self.assertGreaterEqual(len(dual_zone.LOCKED_PROTOCOLS), 8)
        for key, expected_protocol in dual_zone.LOCKED_PROTOCOLS.items():
            entry = catalog.ENTRY_BY_KEY[key]
            self.assertTrue(entry.is_dual_zone)
            self.assertEqual(entry.locked_protocol, expected_protocol)

            # Custom style edit preserves Zone 2 verbatim
            custom = dual_zone.compose_dual_zone_prompt(key, "用温柔简洁的自然口吻回复")
            self.assertIn("用温柔简洁的自然口吻回复", custom)
            self.assertTrue(dual_zone.verify_protocol_integrity(custom, key))

            # Disabling optional Zone 1 still preserves Zone 2 verbatim
            disabled = dual_zone.compose_dual_zone_prompt(key, "", disabled=True)
            self.assertTrue(dual_zone.verify_protocol_integrity(disabled, key))

        # SystemPromptContext.compose reads role overrides and keeps locked protocol intact
        ctx = SimpleNamespace(
            scope=SimpleNamespace(installation_id="inst", bot_id="bot"),
            role_binding=SimpleNamespace(role=SimpleNamespace(kind=SubjectKind.BOT, subject_id="role-1")),
        )
        values = dict(catalog.FIELD_DEFAULTS)
        values["contact_compose"] = "用轻松随手发消息的语气主动打招呼"
        values["journal_diary"] = ""
        snapshot = SimpleNamespace(fields={
            f"system.prompts.{k}": SimpleNamespace(value=v) for k, v in values.items()
        })
        prompts = SystemPromptContext(runtime=SimpleNamespace(configuration_store=object()))
        with patch("companion_v2.system_prompts.context.target_for", return_value=object()), \
             patch.object(prompts.owner, "read", return_value=snapshot):
            composed_contact = prompts.compose(ctx, "contact_compose")
            self.assertIn("用轻松随手发消息的语气主动打招呼", composed_contact)
            self.assertTrue(dual_zone.verify_protocol_integrity(composed_contact, "contact_compose"))

            composed_diary = prompts.compose(ctx, "journal_diary")
            self.assertTrue(dual_zone.verify_protocol_integrity(composed_diary, "journal_diary"))

    def test_companion_v2_system_prompts_ast_purity(self):
        """Ensure system_prompts modules inside companion_v2 never import astrbot or astrbot_host."""
        for name in ("dual_zone.py", "catalog.py", "context.py", "preview.py"):
            src = (REPO_ROOT / "companion_v2" / "system_prompts" / name).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=name)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(alias.name.startswith(("astrbot", "astrbot_host")), f"{name}: {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(node.module.startswith(("astrbot", "astrbot_host")), f"{name}: {node.module}")


class SoulSandboxTests(unittest.TestCase):
    def test_compare_variants_honors_role_saved_variant_a_and_keeps_kv_cache_clean(self):
        from companion_v2.system_prompts.preview import compare_prompt_variants

        saved_role_prompts = {
            "contact_compose": "角色专属自定义主动开场：喜欢从刚听完的钢琴曲切入。",
        }
        cmp_default_a = compare_prompt_variants(
            scene_key="contact",
            variant_a_prompts=None,
            variant_b_preset="director_compact",
        )
        cmp_custom_a = compare_prompt_variants(
            scene_key="contact",
            variant_a_prompts=saved_role_prompts,
            variant_b_preset="director_compact",
        )
        self.assertEqual(cmp_custom_a["variant_a_custom_count"], 1)
        self.assertIn("刚听完的钢琴曲切入", cmp_custom_a["variant_a"]["full_text"])
        self.assertNotEqual(
            cmp_default_a["variant_a"]["system_hash"],
            cmp_custom_a["variant_a"]["system_hash"],
        )

        # Adding history window must only affect user_context, NEVER system_hash!
        cmp_with_hist = compare_prompt_variants(
            scene_key="contact",
            variant_a_prompts=saved_role_prompts,
            variant_b_prompts=saved_role_prompts,
            history_window=[
                {"role": "user", "content": "晚安"},
                {"role": "assistant", "content": "晚安，早点睡"},
            ],
        )
        self.assertEqual(cmp_with_hist["history_turns"], 2)
        self.assertEqual(
            cmp_with_hist["variant_a"]["system_hash"],
            cmp_custom_a["variant_a"]["system_hash"],
        )
        self.assertEqual(cmp_with_hist["diff"]["kv_cache_status"], "preserved")

    def test_soul_sandbox_api_is_independent_auth_upfront_and_side_effect_free(self):
        from astrbot_host import soul_sandbox_api as ssa
        from companion_v2.execution.models import TaskError

        # Confirm zero import coupling with context_editor_api
        src = (REPO_ROOT / "astrbot_host" / "soul_sandbox_api.py").read_text(encoding="utf-8")
        self.assertNotIn("context_editor_api", src)

        conv_mgr = _FakeConversationManager()
        umo = "onebot:FriendMessage:50001"
        conv_mgr.seed(umo, "cid-1", [{"role": "user", "content": "你好"}])
        unmanaged_umo = "onebot:FriendMessage:50002"
        conv_mgr.seed(unmanaged_umo, "cid-2", [{"role": "user", "content": "其它窗口"}])

        async def inventory(*, settings=None):
            return [
                {"native": True, "managed": True, "unified_msg_origin": umo},
                {"native": True, "managed": False, "unified_msg_origin": unmanaged_umo},
            ]

        controller = SimpleNamespace(
            context=SimpleNamespace(conversation_manager=conv_mgr),
            session_topology=SimpleNamespace(inventory=inventory),
            _terminated=False,
        )
        api = ssa.SoulSandboxWebAPI(controller)

        # 1. Unauthenticated request rejected off-loop BEFORE reading body
        auth_threads: list[int] = []
        loop_threads: list[int] = []

        def _deny(ctrl, username):
            auth_threads.append(threading.get_ident())
            raise TaskError("dashboard_identity_required", "login required")

        async def _unauth():
            loop_threads.append(threading.get_ident())
            req = _install_fake_astrbot_request(body={"scene_key": "reply"})
            ssa.request = req
            with patch.object(ssa, "require_controller_management_operator", side_effect=_deny), \
                 patch.object(ssa, "current_request_username", return_value=""):
                res = await api.compare()
            return res, req.body_called

        res, body_called = asyncio.run(_unauth())
        self.assertEqual(res["status"], "error")
        self.assertEqual(res["data"]["code"], "dashboard_identity_required")
        self.assertFalse(body_called)
        self.assertNotEqual(auth_threads[0], loop_threads[0])

        # 2. Authenticated presets + compare + dry-run with real variant_a_prompts & 0 side effects
        with patch.object(ssa, "require_controller_management_operator", return_value="admin"), \
             patch.object(ssa, "current_request_username", return_value="admin"):
            ssa.request = _install_fake_astrbot_request(query={})
            presets = asyncio.run(api.presets())
            self.assertEqual(presets["status"], "ok")
            self.assertIn("editable_items", presets["data"])
            self.assertEqual([row["cid"] for row in presets["data"]["conversations"]], ["cid-1"])

            ssa.request = _install_fake_astrbot_request(body={"umo": unmanaged_umo, "cid": "cid-2"})
            refused = asyncio.run(api.compare())
            self.assertEqual(refused["status"], "error")
            self.assertEqual(refused["data"]["code"], "soul_sandbox_history_unavailable")
            self.assertIn("scene_override_keys", presets["data"])
            self.assertIn("reply_style", presets["data"]["scene_override_keys"]["reply"])

            ssa.request = _install_fake_astrbot_request(body={
                "scene_key": "reply",
                "variant_a_prompts": {"reply_style": "角色已保存的温柔短句风格"},
                "variant_b_preset": "director_compact",
                "umo": umo,
                "cid": "cid-1",
                "sample_input": "今晚睡不着",
            })
            dry = asyncio.run(api.dry_run())
            self.assertEqual(dry["status"], "ok")
            self.assertEqual(dry["data"]["dry_run"]["deliveries_sent"], 0)
            self.assertTrue(dry["data"]["dry_run"]["live_history_untouched"])
            self.assertEqual(dry["data"]["dry_run"]["mode"], "static_assembly_preview")
            self.assertIn("角色已保存的温柔短句风格", dry["data"]["comparison"]["variant_a"]["full_text"])
            self.assertEqual(dry["data"]["comparison"]["history_turns"], 2)
            self.assertEqual(conv_mgr.write_calls, 0)


if __name__ == "__main__":
    unittest.main()
