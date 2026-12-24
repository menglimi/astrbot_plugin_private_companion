"""Regression checks for #1511: foreground core-reply telemetry/inspector do not advertise role_profile."""

from datetime import datetime, timezone
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_telemetry import prepare_core_reply_telemetry
from companion_v2.conversation.live_injection_inspector import BLOCK_METADATA
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import (
    AuthenticatedHostPrincipal,
    ResolvedIdentity,
    RoleBinding,
)


def _sample_context(now: datetime) -> TaskContext:
    del now
    scope = ScopeRef(
        installation_id="inst-1511",
        platform="onebot",
        kind=ScopeKind.PRIVATE,
        native_scope_id="user-1",
        bot_id="bot-1",
        account_id="acc-1",
        conversation_id="conv-user-1",
        session_id="sess-user-1",
    )
    user = SubjectRef("inst-1511", SubjectKind.HUMAN, "user-1")
    role = SubjectRef("inst-1511", SubjectKind.BOT, "role-1")
    principal = AuthenticatedHostPrincipal("inst-1511", "host-1", "onebot", "user-1")
    actor = ResolvedIdentity(principal, user, "bind-1", 1, 1)
    binding = RoleBinding(scope, role, 1)
    return TaskContext(actor, binding, AudienceRef(scope, (user,)))


class SelfProfileForegroundHygieneTests(unittest.TestCase):
    def test_live_injection_inspector_omits_stale_role_profile_entry(self):
        self.assertNotIn("role_profile", BLOCK_METADATA)
        self.assertIn("expression_preferences", BLOCK_METADATA)
        self.assertIn("task_prompt", BLOCK_METADATA)
        self.assertIn("relationship_profile", BLOCK_METADATA)

    def test_core_reply_telemetry_does_not_treat_role_profile_as_injected_stable_purpose(self):
        now = datetime(2026, 12, 23, 16, 0, tzinfo=timezone.utc)
        context = _sample_context(now)
        extras = {
            CORE_REPLY_CONTEXT_EXTRA: {
                "prepared": {
                    "context": context,
                    "event_id": "ev-1511",
                    "turn_id": "turn-1511",
                    "channel": "private",
                    "stable_prompt_instruction": "【表达偏好】\n自然回答",
                    "prompt_instruction": "",
                    "context_materials": [
                        {"owner": "private_companion.v2", "purpose": "expression_preferences", "state": "ready"},
                        {"owner": "private_companion.v2", "purpose": "role_profile", "state": "ready"},
                    ],
                    "preparation_steps": [],
                },
                "event_ref": "ev-1511",
                "received_at": now,
            }
        }
        event = NS(
            get_extra=lambda key, default=None: extras.get(key, default),
            set_extra=lambda key, value: extras.__setitem__(key, value),
        )
        req = NS(system_prompt="当前人格\n\n【表达偏好】\n自然回答", func_tool=None)
        app = NS(runtime=None)
        state = prepare_core_reply_telemetry(
            event,
            req,
            application=app,
            submit=lambda *_args, **_kwargs: None,
            now=lambda: now,
        )
        self.assertIsNotNone(state)
        by_purpose = {item["purpose"]: item["state"] for item in state["record"]["materials"]}
        self.assertEqual(by_purpose["expression_preferences"], "ready")
        self.assertEqual(by_purpose["role_profile"], "not_injected")


if __name__ == "__main__":
    unittest.main()
