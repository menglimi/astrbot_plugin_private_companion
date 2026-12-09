"""Regression tests for old AstrBot compatibility, cross-plugin mood/timezone bridge, and end_turn dedup."""

from __future__ import annotations

from copy import deepcopy
import sys
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.tool import ToolSet
from astrbot.core.astr_agent_context import AstrAgentContext
from astrbot.core.message.components import Plain
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.provider.entities import ProviderRequest
from astrbot.core.star.context import Context

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA, prepare_core_reply_event
from astrbot_host.core_reply_native_send import (
    CurrentReplySendTool,
    SendMessageToUserTool,
    inject_core_reply_send_tool,
)
from astrbot_host.core_reply_presentation import present_core_reply_message
from astrbot_host.integration_registry import UnifiedCompanionExtensionAPI
from astrbot_host.live_provider_catalog import (
    get_live_provider,
    list_live_providers,
    live_provider_ids,
)
from astrbot_host.native_extensions.live.agent_turn import (
    has_agent_turn_service,
    run_bili_live_agent_turn,
)
from companion_v2.conversation.text_processing import (
    has_turn_done_sentinel,
    strip_internal_expression_protocol,
)
from companion_v2.foundation.outcome import Outcome
from tests.test_core_reply_pipeline import PipelineEvent


def _make_rerank_provider(pid: str, *, closed: bool = False, terminated: bool = False):
    return NS(
        provider_config={"id": pid, "type": "vllm_rerank", "model": f"m-{pid}"},
        meta=lambda: NS(id=pid, name=pid),
        rerank=AsyncMock(return_value=[]),
        _terminated=terminated,
        _client=NS(closed=closed),
    )


def _make_embedding_provider(pid: str, *, closed: bool = False, terminated: bool = False):
    return NS(
        provider_config={"id": pid, "type": "openai_embedding", "model": f"e-{pid}"},
        meta=lambda: NS(id=pid, name=pid),
        get_embedding=AsyncMock(return_value=[0.1, 0.2]),
        _terminated=terminated,
        client=NS(is_closed=closed),
    )


class IntegrationBridgeMoodAndTimezoneTests(unittest.TestCase):
    def _make_api(self, *, state_doc=None, terminated=False, role_id="role-a"):
        ctx = NS(role_binding=NS(role=NS(subject_id=role_id)))
        role_state = NS(read=lambda _ctx, **kwargs: state_doc)
        app = NS(
            runtime=None,
            role_state=role_state,
            now=lambda: "2026-12-08T01:00:00+00:00",
            life_runtime=NS(routines={"r1": NS(context=ctx, _retired=False, _closed=False)}),
            state_maintenance=NS(bindings={}),
        )
        session = NS(application=app)
        controller = NS(session=session, last_session=session, _terminated=terminated, runtime=None)
        api = UnifiedCompanionExtensionAPI.__new__(UnifiedCompanionExtensionAPI)
        api.controller = controller
        return api

    def test_get_companion_mood_and_get_live_mood_project_axes_and_string(self):
        state_doc = {
            "updated_at": "2026-12-08T01:00:00+00:00",
            "values": {
                "mood": {
                    "baseline": 6,
                    "joy": 8,
                    "anger": 1,
                    "sorrow": 2,
                    "fear": 1,
                    "description": "刚练完曲子，心情挺轻松",
                    "intensity": "moderate",
                }
            },
            "mood_dynamics": {"effective": {"joy": 9, "anger": 1, "sorrow": 1, "fear": 1}},
        }
        api = self._make_api(state_doc=state_doc)
        mood = api.get_companion_mood()
        self.assertIsNotNone(mood)
        self.assertEqual(mood["mood"], "happy")
        self.assertEqual(mood["mood_label"], "开心")
        self.assertEqual(mood["dominant_axis"], "joy")
        self.assertEqual(mood["mood_axes"]["joy"], 9)
        self.assertEqual(mood["mood_axes"]["sadness"], 1)
        self.assertEqual(mood["mood_summary"], "刚练完曲子，心情挺轻松")
        self.assertEqual(api.get_live_mood(), mood)

        # String mood fallback
        api_str = self._make_api(state_doc={"updated_at": "2026-12-08T01:05:00+00:00", "values": {"mood": "安静听雨"}})
        str_mood = api_str.get_companion_mood()
        self.assertEqual(str_mood["mood"], "calm")
        self.assertEqual(str_mood["mood_summary"], "安静听雨")

        # Terminated host returns None safely
        api_stopped = self._make_api(state_doc=state_doc, terminated=True)
        self.assertIsNone(api_stopped.get_companion_mood())
        self.assertIsNone(api_stopped.get_live_mood())

    def test_get_timezone_policy_safe_fallback_without_pr1151_and_delegates_when_present(self):
        api = self._make_api(state_doc=None)
        with patch.dict(sys.modules, {"companion_v2.role_work.life.timezone_policy": None}):
            policy = api.get_timezone_policy()
            alias = api.get_role_timezone_policy()
        self.assertEqual(policy, alias)
        self.assertEqual(policy["schema"], "companion.timezone-policy.v1")
        for key in (
            "timezone_mode",
            "configured_mode",
            "mode_explicit",
            "user_timezone",
            "configured_role_timezone",
            "effective_role_timezone",
            "role_timezone",
            "is_cross_timezone",
            "effective_timezone",
            "planning_timezone",
        ):
            self.assertIn(key, policy)
        self.assertEqual(policy["user_timezone"], "Asia/Shanghai")
        self.assertEqual(policy["effective_role_timezone"], "Asia/Shanghai")
        self.assertFalse(policy["is_cross_timezone"])

        # Delegates transparently when companion_v2.role_work.life.timezone_policy exists
        fake_mod = ModuleType("companion_v2.role_work.life.timezone_policy")
        fake_mod.resolve_role_timezone_policy = lambda _rt, _ctx: NS(
            document=lambda: {
                "timezone_mode": "role_city",
                "configured_mode": "role_city",
                "mode_explicit": True,
                "user_timezone": "Asia/Shanghai",
                "configured_role_timezone": "UTC",
                "effective_role_timezone": "UTC",
                "role_timezone": "UTC",
                "is_cross_timezone": True,
            }
        )
        with patch.dict(sys.modules, {"companion_v2.role_work.life.timezone_policy": fake_mod}):
            delegated = api.get_timezone_policy()
        self.assertEqual(delegated["schema"], "companion.timezone-policy.v1")
        self.assertEqual(delegated["timezone_mode"], "role_city")
        self.assertEqual(delegated["effective_role_timezone"], "UTC")
        self.assertTrue(delegated["is_cross_timezone"])


class CoreReplyNativeSendEndTurnCompatTests(unittest.IsolatedAsyncioTestCase):
    def _build_env(self, *, host_has_end_turn: bool):
        event = PipelineEvent()
        platform = NS(meta=lambda: NS(id="qq-main"), send_by_session=AsyncMock())
        host = Context.__new__(Context)
        host.platform_manager = NS(platform_insts=[platform])
        host.astrbot_config_mgr = NS(get_conf=lambda _: {})
        authorize = AsyncMock(return_value=Outcome.success(True))
        prepare_core_reply_event(
            event,
            {"event_id": "compat-native-send", "context": object(), "channel": "group"},
            authorize=authorize,
            on_sent=lambda _p, _t: None,
            on_delivery=lambda _stage: None,
        )
        original = SendMessageToUserTool()
        params = deepcopy(original.parameters)
        props = params.setdefault("properties", {})
        if host_has_end_turn:
            props["end_turn"] = {"type": "boolean", "description": "Host end_turn parameter."}
        else:
            props.pop("end_turn", None)
        original.parameters = params
        recorded_kwargs: list[dict] = []

        async def _fake_original_call(local_ctx, **kwargs):
            recorded_kwargs.append(dict(kwargs))
            if not host_has_end_turn and ("end_turn" in kwargs or "finish_turn" in kwargs):
                raise TypeError("unexpected keyword argument on old AstrBot")
            text = kwargs["messages"][0]["text"]
            await local_ctx.context.context.send_message(
                event.unified_msg_origin, MessageChain(chain=[Plain(text)]),
            )
            return "Message sent successfully."

        original.call = _fake_original_call
        request = ProviderRequest(func_tool=ToolSet(tools=[original]))
        self.assertTrue(inject_core_reply_send_tool(event, request))
        tool = request.func_tool.get_tool(original.name)
        self.assertIsInstance(tool, CurrentReplySendTool)
        wrapper = ContextWrapper(context=AstrAgentContext(context=host, event=event))
        return event, wrapper, tool, recorded_kwargs

    async def test_reuses_host_end_turn_without_adding_duplicate_finish_turn(self):
        event, wrapper, tool, recorded_kwargs = self._build_env(host_has_end_turn=True)
        props = tool.parameters["properties"]
        self.assertIn("end_turn", props)
        self.assertNotIn("finish_turn", props)
        self.assertTrue(tool._host_supports_end_turn)

        # Direct end_turn=True passes through cleanly
        res1 = await tool.call(
            wrapper,
            messages=[{"type": "plain", "text": "已收到"}],
            end_turn=True,
        )
        self.assertIn("sent", res1.lower())
        self.assertEqual(recorded_kwargs[-1].get("end_turn"), True)
        self.assertNotIn("finish_turn", recorded_kwargs[-1])

        # Legacy finish_turn=False is compatibly mapped to end_turn=False
        await tool.call(
            wrapper,
            messages=[{"type": "plain", "text": "先发一句"}],
            finish_turn=False,
        )
        self.assertEqual(recorded_kwargs[-1].get("end_turn"), False)
        self.assertNotIn("finish_turn", recorded_kwargs[-1])
        self.assertIs(event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_last_native_send_finish_turn"], False)

    async def test_old_astrbot_without_end_turn_keeps_finish_turn_and_pc_turn_done_sentinel(self):
        event, wrapper, tool, recorded_kwargs = self._build_env(host_has_end_turn=False)
        props = tool.parameters["properties"]
        self.assertIn("finish_turn", props)
        self.assertIn("可选", props["finish_turn"]["description"])
        self.assertIn("<pc_turn_done/>", props["finish_turn"]["description"])
        self.assertNotIn("Optional.", props["finish_turn"]["description"])
        self.assertNotIn("end_turn", props)
        self.assertFalse(tool._host_supports_end_turn)

        # Passing either finish_turn or end_turn never leaks unsupported kwargs to old AstrBot
        res = await tool.call(
            wrapper,
            messages=[{"type": "plain", "text": "旧版宿主测试"}],
            end_turn=True,
        )
        self.assertIn("sent", res.lower())
        self.assertIn("<pc_turn_done/>", res)
        self.assertNotIn("end_turn", recorded_kwargs[-1])
        self.assertNotIn("finish_turn", recorded_kwargs[-1])

        # Sentinel is cleanly recognized and stripped without leaking literal tags (preserving code spans)
        self.assertTrue(has_turn_done_sentinel("<pc_turn_done/>"))
        self.assertEqual(strip_internal_expression_protocol("<pc_turn_done/>").strip(), "")
        self.assertIn("<pc_turn_done/>", strip_internal_expression_protocol("示例 `<pc_turn_done/>` 保留"))
        self.assertIsNone(present_core_reply_message(event, "<pc_turn_done/>"))
        self.assertTrue(event.get_extra(CORE_REPLY_CONTEXT_EXTRA)["_turn_done_sentinel"])


class OldAstrBotZombieProviderFilterTests(unittest.TestCase):
    def test_old_astrbot_without_get_all_rerank_providers_filters_zombies_via_inst_map(self):
        live_rr = _make_rerank_provider("rerank-live")
        zombie_rr = _make_rerank_provider("rerank-zombie")
        closed_rr = _make_rerank_provider("rerank-closed", closed=True)
        live_emb = _make_embedding_provider("emb-live")
        zombie_emb = _make_embedding_provider("emb-zombie")

        # Simulate AstrBot v4.29.4 / unpatched v4.30.3: no context.get_all_rerank_providers,
        # and provider_manager.*_provider_insts still holds reloaded/terminated zombies.
        pm = NS(
            inst_map={"rerank-live": live_rr, "rerank-closed": closed_rr, "emb-live": live_emb},
            rerank_provider_insts=[zombie_rr, closed_rr, live_rr],
            embedding_provider_insts=[zombie_emb, live_emb],
        )
        ctx = NS(provider_manager=pm)

        self.assertEqual(list_live_providers(ctx, kind="rerank"), (live_rr,))
        self.assertEqual(live_provider_ids(ctx, kind="rerank"), frozenset({"rerank-live"}))
        self.assertIs(get_live_provider(ctx, "rerank-live", kind="rerank"), live_rr)
        self.assertIsNone(get_live_provider(ctx, "rerank-zombie", kind="rerank"))
        self.assertIsNone(get_live_provider(ctx, "rerank-closed", kind="rerank"))

        self.assertEqual(list_live_providers(ctx, kind="embedding"), (live_emb,))
        self.assertIsNone(get_live_provider(ctx, "emb-zombie", kind="embedding"))

        # Even when all providers are terminated (inst_map == {}), zombies left in *_insts are ignored.
        pm_empty = NS(inst_map={}, rerank_provider_insts=[zombie_rr], embedding_provider_insts=[zombie_emb])
        ctx_empty = NS(provider_manager=pm_empty)
        self.assertEqual(list_live_providers(ctx_empty, kind="rerank"), ())
        self.assertEqual(list_live_providers(ctx_empty, kind="embedding"), ())


class LiveAgentTurnCompatGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_v4294_without_astrbot_api_agents_never_raises_module_not_found(self):
        ctx_with_agent = NS(agent=NS(run_turn=AsyncMock()))
        ctx_old = NS()
        with patch.dict(sys.modules, {"astrbot.api.agents": None}):
            self.assertFalse(has_agent_turn_service(ctx_with_agent))
            self.assertFalse(has_agent_turn_service(ctx_old))
            result = await run_bili_live_agent_turn(
                ctx_with_agent,
                umo="qq:FriendMessage:100",
                conversation_id="c1",
                prompt="hello",
                recall_query="hi",
                events=[],
                source_event=object(),
            )
            self.assertIsNone(result)

        fake_agents = ModuleType("astrbot.api.agents")
        fake_agents.PlainInput = lambda *, text: NS(text=text)
        fake_agents.TurnStatus = NS(COMPLETED="completed")
        fake_agents.chain_from_content = lambda content: MessageChain([Plain(str(content))])
        with patch.dict(sys.modules, {"astrbot.api.agents": fake_agents}):
            self.assertTrue(has_agent_turn_service(ctx_with_agent))
            self.assertFalse(has_agent_turn_service(ctx_old))
            self.assertFalse(has_agent_turn_service(None))


if __name__ == "__main__":
    unittest.main()
