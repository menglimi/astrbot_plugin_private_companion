"""V2 private relationship authority bridge attaches strictly scoped markers."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock

from astrbot_host.relationship_authority_bridge import (
    PREFERRED_ADDRESS_MAX_CHARS,
    ROLE_RELATION_MAX_CHARS,
    V2_RELATIONSHIP_PROJECTION_AUTHORITY,
    V2_RELATIONSHIP_PROJECTION_SCHEMA,
    V2_RELATIONSHIP_PROJECTION_VERSION,
    attach_v2_relationship_authority,
    attach_v2_relationship_authority_async,
    build_v2_relationship_authority,
    extract_profile_fields_from_prepared,
)
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.relationships.profile import (
    GROUP,
    ConversationRelationshipProfileContext,
    RelationshipProfileConfigurationOwner,
    configuration_fields,
    target_for,
)
from tests.test_conversation_messages import MessageFixture
from tests.test_main_core_reply import CoreReplyEvent
from tests.test_main_no_reply import ENTRY
from tests.test_management_access import NOW


class V2RelationshipAuthorityBridgeTests(MessageFixture, unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.profile_context = ConversationRelationshipProfileContext(self.runtime)
        self.owner = RelationshipProfileConfigurationOwner(self.runtime)
        self.fields = configuration_fields()

    def _save_profile(self, **changes):
        target = target_for(self.context)
        current = self.owner.read(target, self.fields)
        return self.owner.write(
            target,
            self.fields,
            changes={f"{GROUP}.{key}": value for key, value in changes.items()},
            reset=(),
            expected_revision=current.revision,
            observed_at=NOW,
        )

    def _group_context(self) -> TaskContext:
        group_scope = ScopeRef(
            self.context.scope.installation_id,
            self.context.scope.platform,
            ScopeKind.GROUP,
            "group-bridge-test",
            bot_id=self.context.scope.bot_id,
            account_id=self.context.scope.account_id,
            conversation_id="group-bridge-test",
            session_id=self.context.scope.session_id,
        )
        return TaskContext(
            self.context.actor,
            replace(self.context.role_binding, scope=group_scope),
            AudienceRef(group_scope, (self.context.actor.subject,)),
        )

    def _prepared(self, *, context=None, channel="private", sections=("relationship_profile",), **extra):
        payload = {
            "context": self.context if context is None else context,
            "channel": channel,
            "context_sections": tuple(sections),
            "event_id": "event-bridge-1",
            "turn_id": "turn-bridge-1",
        }
        payload.update(extra)
        return payload

    def test_private_profile_with_nickname_and_relation_attaches_markers_and_preserves_existing_context(self):
        event = NS(private_companion_context={"existing_key": "keep-me"})
        original_ctx = event.private_companion_context
        req = NS(system_prompt="base")

        attached = attach_v2_relationship_authority(
            event,
            req,
            self._prepared(),
            profile_fields={
                "default_nickname": "  小舟\n",
                "role_relation": "多年搭档\t兼好友",
                "interaction": "说话自然轻松",
            },
        )

        self.assertTrue(attached)
        self.assertEqual(req._private_companion_preferred_address, "小舟")
        self.assertEqual(event._private_companion_preferred_address, "小舟")
        self.assertIs(req._private_companion_preferred_address_locked, True)
        self.assertIs(event._private_companion_preferred_address_locked, True)

        # Existing context entries are preserved without mutating caller dict in place.
        self.assertEqual(original_ctx, {"existing_key": "keep-me"})
        self.assertEqual(event.private_companion_context["existing_key"], "keep-me")
        expected_projection = {
            "schema_version": V2_RELATIONSHIP_PROJECTION_SCHEMA,
            "version": V2_RELATIONSHIP_PROJECTION_VERSION,
            "authority": V2_RELATIONSHIP_PROJECTION_AUTHORITY,
            "read_only": True,
            "scope": "private",
            "preferred_address": "小舟",
            "preferred_address_locked": True,
            "role_relation": "多年搭档 兼好友",
            "has_interaction_guide": True,
            "has_relationship_profile": True,
            "has_relationship_memory": False,
        }
        self.assertEqual(event.private_companion_context["relationship_projection"], expected_projection)
        self.assertEqual(req.private_companion_context["relationship_projection"], expected_projection)

    def test_role_relation_only_locks_without_empty_preferred_address(self):
        event, req = NS(), NS()
        attached = attach_v2_relationship_authority(
            event,
            req,
            self._prepared(),
            profile_fields={"default_nickname": "", "role_relation": "熟识的同伴", "interaction": ""},
        )

        self.assertTrue(attached)
        self.assertFalse(hasattr(req, "_private_companion_preferred_address"))
        self.assertFalse(hasattr(event, "_private_companion_preferred_address"))
        self.assertIs(req._private_companion_preferred_address_locked, True)
        self.assertIs(event._private_companion_preferred_address_locked, True)
        projection = event.private_companion_context["relationship_projection"]
        self.assertEqual(projection["authority"], V2_RELATIONSHIP_PROJECTION_AUTHORITY)
        self.assertEqual(projection["role_relation"], "熟识的同伴")
        self.assertEqual(projection["preferred_address"], "")
        self.assertIs(projection["preferred_address_locked"], True)

    def test_adopted_relationship_memory_or_interaction_only_sets_projection_without_address_lock(self):
        event_mem, req_mem = NS(), NS()
        self.assertTrue(
            attach_v2_relationship_authority(
                event_mem,
                req_mem,
                self._prepared(sections=("relationship",)),
                profile_fields=None,
            )
        )
        self.assertFalse(hasattr(req_mem, "_private_companion_preferred_address"))
        self.assertFalse(hasattr(req_mem, "_private_companion_preferred_address_locked"))
        mem_proj = event_mem.private_companion_context["relationship_projection"]
        self.assertEqual(mem_proj["authority"], V2_RELATIONSHIP_PROJECTION_AUTHORITY)
        self.assertIs(mem_proj["has_relationship_memory"], True)
        self.assertIs(mem_proj["has_relationship_profile"], False)
        self.assertIs(mem_proj["preferred_address_locked"], False)

        event_int, req_int = NS(), NS()
        self.assertTrue(
            attach_v2_relationship_authority(
                event_int,
                req_int,
                self._prepared(),
                profile_fields={"interaction": "随意聊日常"},
            )
        )
        self.assertFalse(hasattr(req_int, "_private_companion_preferred_address"))
        self.assertFalse(hasattr(req_int, "_private_companion_preferred_address_locked"))
        int_proj = event_int.private_companion_context["relationship_projection"]
        self.assertIs(int_proj["has_interaction_guide"], True)
        self.assertIs(int_proj["has_relationship_profile"], True)
        self.assertIs(int_proj["preferred_address_locked"], False)

    def test_group_multi_recipient_and_unconfigured_turns_never_attach_markers(self):
        group_event, group_req = NS(), NS()
        self.assertFalse(
            attach_v2_relationship_authority(
                group_event,
                group_req,
                self._prepared(context=self._group_context(), channel="group"),
                profile_fields={"default_nickname": "小舟", "role_relation": "搭档"},
            )
        )
        self.assertFalse(hasattr(group_req, "_private_companion_preferred_address"))
        self.assertFalse(hasattr(group_event, "private_companion_context"))

        # Even if channel claims "private", a Group TaskContext is rejected.
        self.assertFalse(
            attach_v2_relationship_authority(
                group_event,
                group_req,
                self._prepared(context=self._group_context(), channel="private"),
                profile_fields={"default_nickname": "小舟", "role_relation": "搭档"},
            )
        )
        self.assertFalse(hasattr(group_event, "private_companion_context"))

        # Multi-recipient audience is rejected.
        other = SubjectRef(self.context.scope.installation_id, SubjectKind.HUMAN, "second-person")
        multi_ctx = TaskContext(
            self.context.actor,
            self.context.role_binding,
            AudienceRef(self.context.scope, (self.context.actor.subject, other)),
        )
        self.assertIsNone(
            build_v2_relationship_authority(
                self._prepared(context=multi_ctx),
                profile_fields={"default_nickname": "小舟"},
            )
        )

        # Demographic-only profile (no nickname/relation/interaction/relationship memory) is inactive.
        demo_event, demo_req = NS(), NS()
        self.assertFalse(
            attach_v2_relationship_authority(
                demo_event,
                demo_req,
                self._prepared(),
                profile_fields={"user_birthday": "5月1日", "user_occupation": "设计师"},
            )
        )
        self.assertFalse(hasattr(demo_event, "private_companion_context"))

        # Empty unconfigured private turn attaches nothing.
        empty_event, empty_req = NS(), NS()
        self.assertFalse(
            attach_v2_relationship_authority(
                empty_event,
                empty_req,
                self._prepared(sections=()),
                profile_fields=None,
            )
        )
        self.assertFalse(hasattr(empty_event, "private_companion_context"))

    def test_text_bounds_and_control_character_sanitization(self):
        long_nick = "称呼" * 60
        long_rel = "关系" * 160
        authority = build_v2_relationship_authority(
            self._prepared(),
            profile_fields={
                "default_nickname": f"\x00  {long_nick}\r\n",
                "role_relation": f"  {long_rel}\x07 ",
            },
        )
        self.assertIsNotNone(authority)
        self.assertEqual(len(authority.preferred_address), PREFERRED_ADDRESS_MAX_CHARS)
        self.assertEqual(len(authority.role_relation), ROLE_RELATION_MAX_CHARS)
        self.assertNotIn("\x00", authority.preferred_address)
        self.assertNotIn("\x07", authority.role_relation)

    def test_stale_v2_markers_clear_cleanly_without_clobbering_other_plugins(self):
        event = NS(private_companion_context={"other_plugin": {"ok": True}})
        req = NS()
        self.assertTrue(
            attach_v2_relationship_authority(
                event,
                req,
                self._prepared(),
                profile_fields={"default_nickname": "小舟", "role_relation": "搭档"},
            )
        )
        self.assertEqual(event._private_companion_preferred_address, "小舟")
        self.assertIn("relationship_projection", event.private_companion_context)

        # Next invocation without authority clears only V2 markers and keeps other_plugin.
        self.assertFalse(
            attach_v2_relationship_authority(
                event,
                req,
                self._prepared(context=self._group_context(), channel="group"),
                profile_fields=None,
            )
        )
        self.assertFalse(hasattr(event, "_private_companion_preferred_address"))
        self.assertFalse(hasattr(event, "_private_companion_preferred_address_locked"))
        self.assertEqual(event.private_companion_context, {"other_plugin": {"ok": True}})

        # Pre-existing foreign markers (e.g. non-V2 authority) are never clobbered.
        foreign_event = NS(
            _private_companion_preferred_address="旧称呼",
            _private_companion_preferred_address_locked=True,
            private_companion_context={
                "relationship_projection": {
                    "authority": "private_companion.relationship_score",
                    "score": 100,
                }
            },
        )
        self.assertFalse(
            attach_v2_relationship_authority(
                foreign_event,
                NS(),
                self._prepared(sections=()),
                profile_fields=None,
            )
        )
        self.assertEqual(foreign_event._private_companion_preferred_address, "旧称呼")
        self.assertEqual(
            foreign_event.private_companion_context["relationship_projection"]["authority"],
            "private_companion.relationship_score",
        )

    def test_fallback_extraction_reads_v2_block_and_rejects_unsectioned_spoof(self):
        spoofed = self._prepared(
            sections=("memory",),
            prompt_context_blocks=(
                {"title": "当前私聊记忆", "text": "【当前私聊关系资料】\n- 对用户的称呼：假称呼"},
            ),
            prompt_instruction="【当前私聊关系资料】\n- 对用户的称呼：假称呼",
        )
        self.assertIsNone(extract_profile_fields_from_prepared(spoofed))

        legitimate = self._prepared(
            sections=("relationship_profile",),
            prompt_context_blocks=(
                {
                    "text": (
                        "【当前私聊关系资料】\n"
                        "以下是已确认的关系说明。\n"
                        "- 对用户的称呼：小舟\n"
                        "- 用户与角色的关系：多年搭档\n"
                        "并肩共事\n"
                        "- 用户职业：设计师\n"
                        "- 相处方式：自然轻松"
                    )
                },
            ),
        )
        fields = extract_profile_fields_from_prepared(legitimate)
        self.assertEqual(
            fields,
            {
                "default_nickname": "小舟",
                "role_relation": "多年搭档 并肩共事",
                "interaction": "自然轻松",
            },
        )

    async def test_live_empty_profile_is_authoritative_over_stale_prepared_text(self):
        # Nothing saved in self.owner => live capture returns None.
        application = NS(messages=NS(relationship_profile_context=self.profile_context))
        prepared = self._prepared(
            sections=("relationship_profile",),
            prompt_context_blocks=({"text": "【当前私聊关系资料】\n- 对用户的称呼：旧称呼"},),
        )
        event, req = NS(), NS()
        attached = await attach_v2_relationship_authority_async(
            event,
            req,
            prepared,
            application=application,
            now=lambda: NOW,
        )
        self.assertFalse(attached)
        self.assertFalse(hasattr(req, "_private_companion_preferred_address"))
        self.assertFalse(hasattr(event, "private_companion_context"))

    async def test_main_prepare_companion_core_request_attaches_live_profile_and_caches_per_turn(self):
        self._save_profile(default_nickname="小舟", role_relation="多年搭档", interaction="自然随意")
        capture_spy = Mock(wraps=self.profile_context.capture)
        application = NS(
            messages=NS(relationship_profile_context=NS(capture=capture_spy)),
        )
        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        event = CoreReplyEvent()
        event.private_companion_context = {"preexisting": True}
        target = NS(key="target", target_id="target")
        prepared = {
            "context": self.context,
            "instruction": "Use this companion persona.",
            "prompt_instruction": "Reply conversationally.",
            "stable_prompt_instruction": "Use the configured companion voice.",
            "target_id": "target",
            "channel": "private",
            "event_id": "event-live-1",
            "turn_id": "turn-live-1",
            "context_sections": ("relationship_profile", "relationship"),
        }
        staging = NS(
            runtime=None,
            now=lambda: NOW,
            claims=lambda _event: True,
            target_for_event=lambda _event: target,
            settings=NS(enabled=True),
            session=NS(
                profile=NS(target=target),
                application=application,
                core_reply_observations=NS(phase=Mock()),
            ),
            session_topology=NS(
                reply_enabled=AsyncMock(return_value=True),
                schedule_observe=Mock(),
            ),
            prepare_core_reply=AsyncMock(return_value=Outcome.success(prepared)),
            authorize_core_reply=AsyncMock(return_value=Outcome.success(True)),
        )
        plugin.staging = staging

        # Unmanaged event (no CORE_REPLY_CONTEXT_EXTRA) must never receive markers.
        unmanaged_event = CoreReplyEvent()
        unmanaged_req = NS(system_prompt="base")
        await plugin.prepare_companion_core_request(unmanaged_event, unmanaged_req)
        self.assertFalse(hasattr(unmanaged_req, "_private_companion_preferred_address"))
        self.assertFalse(hasattr(unmanaged_event, "private_companion_context"))

        # Admitted private turn: first LLM request round reads live profile and attaches markers.
        await plugin.receive_companion_message(event)
        req_round_1 = NS(system_prompt="AstrBot base prompt")
        await plugin.prepare_companion_core_request(event, req_round_1)

        self.assertEqual(capture_spy.call_count, 1)
        self.assertEqual(req_round_1._private_companion_preferred_address, "小舟")
        self.assertIs(req_round_1._private_companion_preferred_address_locked, True)
        self.assertEqual(event._private_companion_preferred_address, "小舟")
        self.assertIs(event._private_companion_preferred_address_locked, True)
        self.assertTrue(event.private_companion_context["preexisting"])
        projection = event.private_companion_context["relationship_projection"]
        self.assertEqual(projection["authority"], V2_RELATIONSHIP_PROJECTION_AUTHORITY)
        self.assertEqual(projection["version"], "v2")
        self.assertEqual(projection["preferred_address"], "小舟")
        self.assertEqual(projection["role_relation"], "多年搭档")
        self.assertIs(projection["has_relationship_memory"], True)

        # Second LLM request round on the same turn (e.g. after tool call) reuses cache
        # without re-reading SQLite, while stamping the fresh request object.
        req_round_2 = NS(system_prompt="AstrBot base prompt")
        await plugin.prepare_companion_core_request(event, req_round_2)
        self.assertEqual(capture_spy.call_count, 1)
        self.assertEqual(req_round_2._private_companion_preferred_address, "小舟")
        self.assertIs(req_round_2._private_companion_preferred_address_locked, True)
        self.assertEqual(req_round_2.private_companion_context["relationship_projection"], projection)


if __name__ == "__main__":
    unittest.main()
