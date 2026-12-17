"""QQ 表情贴图能力放宽、双 65002 协同登记与主动连戳并发锁/中途撤回回归测试。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_tools import CoreReplyToolSession
from astrbot_host.qq_emoji_react import (
    DEFAULT_MAX_MESSAGES_PER_TURN,
    DEFAULT_MAX_PER_MESSAGE,
    DEFAULT_MAX_PER_TURN,
    DEFAULT_PACING_MAX_MS,
    DEFAULT_PACING_MIN_MS,
    GroupEmojiRateLimiter,
    MAX_MAX_MESSAGES_PER_TURN,
    MAX_MAX_PER_MESSAGE,
    MAX_MAX_PER_TURN,
    QQEmojiReactTool,
    QQ_RETCODE_EMOJI_LIMIT_REACHED,
    RecentGroupMessageRegistry,
    TOOL_DESCRIPTION as EMOJI_TOOL_DESCRIPTION,
    TOOL_INSTRUCTION as EMOJI_TOOL_INSTRUCTION,
    inject_qq_emoji_react_tool,
)
from astrbot_host.settings import (
    HostControlError,
    QQEmojiReactSettings,
    parse_qq_emoji_react_settings,
)
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef


def _make_group_event(profile: str = "standard", *, bot=None, message_id: str = "-300400"):
    extras = {
        CORE_REPLY_CONTEXT_EXTRA: {
            "prepared": {
                "channel": "group",
                "event_id": message_id,
                "native_input": NS(quotes=()),
                "group_tool_profile": profile,
            },
            "authorize": AsyncMock(return_value=Outcome.success(True)),
            "_require_authorization_result": lambda outcome: outcome.unwrap(),
        }
    }
    return NS(
        bot=bot,
        unified_msg_origin="onebot_qq:GroupMessage:90001",
        message_obj=NS(
            message_id=message_id,
            group_id="90001",
            type="GroupMessage",
            sender=NS(user_id="20001", nickname="小星", card=""),
            raw_message={
                "message_id": int(message_id),
                "message_type": "group",
                "group_id": 90001,
                "self_id": 10001,
            },
        ),
        get_platform_name=lambda: "aiocqhttp",
        get_group_id=lambda: "90001",
        is_private_chat=lambda: False,
        is_stopped=lambda: False,
        get_extra=lambda k=None, d=None: extras if k is None else extras.get(k, d),
        set_extra=lambda k, v: extras.__setitem__(k, v),
    )


class QQEmojiReactCapLiberationAndCoordinationTests(unittest.IsolatedAsyncioTestCase):
    async def test_emoji_react_supports_qq_native_20_limits_natural_guidance_and_standard_group_profile(self):
        self.assertEqual(DEFAULT_MAX_PER_TURN, 0)
        self.assertEqual(DEFAULT_MAX_PER_MESSAGE, 0)
        self.assertEqual(DEFAULT_MAX_MESSAGES_PER_TURN, 0)
        self.assertGreaterEqual(MAX_MAX_PER_TURN, 20)
        self.assertGreaterEqual(MAX_MAX_PER_MESSAGE, 20)
        self.assertGreaterEqual(MAX_MAX_MESSAGES_PER_TURN, 20)
        self.assertEqual((DEFAULT_PACING_MIN_MS, DEFAULT_PACING_MAX_MS), (220, 450))

        schema = json.loads((Path(__file__).resolve().parents[1] / "_conf_schema.json").read_text(encoding="utf-8-sig"))
        items = schema["qq_emoji_react"]["items"]
        self.assertGreaterEqual(items["max_per_turn"]["max"], 20)
        self.assertGreaterEqual(items["max_per_message"]["max"], 20)
        self.assertGreaterEqual(items["max_messages_per_turn"]["max"], 20)

        parsed = parse_qq_emoji_react_settings(
            {
                "qq_emoji_react": {
                    "max_per_turn": 20,
                    "max_per_message": 20,
                    "max_messages_per_turn": 20,
                    "group_rate_limit_per_min": 40,
                    "pacing_min_ms": 220,
                    "pacing_max_ms": 450,
                    "allow_private": False,
                }
            },
            strict=True,
        )
        self.assertEqual(
            parsed,
            QQEmojiReactSettings(
                max_per_turn=20,
                max_per_message=20,
                max_messages_per_turn=20,
                group_rate_limit_per_min=40,
                pacing_min_ms=220,
                pacing_max_ms=450,
                allow_private=False,
            ),
        )
        with self.assertRaises(HostControlError):
            parse_qq_emoji_react_settings({"qq_emoji_react": {"pacing_min_ms": 500, "pacing_max_ms": 200}}, strict=True)

        for prompt_text in (EMOJI_TOOL_DESCRIPTION, EMOJI_TOOL_INSTRUCTION):
            self.assertNotIn("1–3 个", prompt_text)
            self.assertNotIn("1-3 个", prompt_text)
            self.assertNotIn("最多贴 1 个", prompt_text)
            self.assertNotIn("最多贴一次", prompt_text)
            self.assertIn("平淡", prompt_text)
            self.assertIn("热闹", prompt_text)
            self.assertIn("65001", prompt_text)

        calls: list[dict] = []

        class _Bot:
            async def call_action(self, action, **params):
                if len(calls) >= 20:
                    return {"status": "failed", "retcode": QQ_RETCODE_EMOJI_LIMIT_REACHED, "wording": "65001"}
                calls.append(params)
                return {"status": "ok", "retcode": 0}

        ev_standard = _make_group_event("standard", bot=_Bot())
        req_standard = NS(func_tool=None, system_prompt="base", extra_user_content_parts=[])
        self.assertTrue(inject_qq_emoji_react_tool(ev_standard, req_standard))
        self.assertIn("qq_emoji_react", [t.name for t in req_standard.func_tool.tools])

        ev_lean = _make_group_event("lean", bot=_Bot())
        req_lean = NS(func_tool=None, system_prompt="base", extra_user_content_parts=[])
        self.assertFalse(inject_qq_emoji_react_tool(ev_lean, req_lean))

        sleeps: list[float] = []

        async def record_sleep(delay: float):
            sleeps.append(delay)

        tool = QQEmojiReactTool(
            ev_standard,
            config={"qq_emoji_react": {"max_per_message": 20, "max_per_turn": 20, "max_messages_per_turn": 20}},
            recent_registry=RecentGroupMessageRegistry(),
            rate_limiter=GroupEmojiRateLimiter(),
            sleep_fn=record_sleep,
        )
        batch_22 = [str(0x1F600 + i) for i in range(22)]
        res = json.loads(await tool.call(NS(context=NS(event=ev_standard)), emojis=batch_22))
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["counts"]["applied"], 20)
        self.assertEqual(res["counts"]["skipped_after_limit"], 2)
        self.assertEqual(len(sleeps), 19)
        self.assertTrue(all(0.22 <= d <= 0.60 for d in sleeps))

    async def test_qq_emoji_react_65002_coordinates_pre_reply_on_both_exception_and_dict_branches(self):
        coordinated: list[tuple] = []

        async def _fake_coord(event, **kwargs):
            coordinated.append((event, kwargs))

        class _Err65002(RuntimeError):
            retcode = 65002

        ev_exc = _make_group_event(
            "standard",
            bot=NS(call_action=AsyncMock(side_effect=_Err65002("65002 already reacted"))),
            message_id="1001",
        )
        tool_exc = QQEmojiReactTool(ev_exc)
        with patch("astrbot_host.qq_emoji_react.coordinate_tool_reaction", side_effect=_fake_coord):
            res_exc = json.loads(await tool_exc.call(NS(context=NS(event=ev_exc)), message_id="1001", emoji="212"))
        self.assertTrue(res_exc["ok"], res_exc)
        self.assertEqual(res_exc["status"], "already_applied")
        self.assertEqual(len(coordinated), 1)

        ev_dict = _make_group_event(
            "standard",
            bot=NS(call_action=AsyncMock(return_value={"status": "failed", "retcode": 65002, "wording": "already"})),
            message_id="1002",
        )
        tool_dict = QQEmojiReactTool(ev_dict)
        with patch("astrbot_host.qq_emoji_react.coordinate_tool_reaction", side_effect=_fake_coord):
            res_dict = json.loads(await tool_dict.call(NS(context=NS(event=ev_dict)), message_id="1002", emoji="212"))
        self.assertTrue(res_dict["ok"], res_dict)
        self.assertEqual(res_dict["status"], "already_applied")
        self.assertEqual(len(coordinated), 2)

    async def test_poke_combo_checks_midway_abort_and_serializes_concurrent_calls(self):
        scope = ScopeRef("inst-1", "qq", ScopeKind.PRIVATE, "123456", "bot-1", "999999", "conv-1", "sess-1")
        ctx = NS(scope=scope, key="priv-1")

        pokes_sent: list[tuple] = []
        state = {"prepared": {"context": ctx, "channel": "private"}}
        extras = {CORE_REPLY_CONTEXT_EXTRA: state}

        async def _fake_call(action, **params):
            pokes_sent.append((action, params))
            if len(pokes_sent) == 1:
                state["recall_aborted"] = True
            return {"status": "ok"}

        ev = NS(
            bot=NS(call_action=_fake_call),
            unified_msg_origin="onebot_qq:FriendMessage:123456",
            get_extra=lambda k=None, d=None: extras if k is None else extras.get(k, d),
            set_extra=lambda k, v: extras.__setitem__(k, v),
        )
        sess = object.__new__(CoreReplyToolSession)
        sess.context = ctx
        sess.event = ev
        sess.state = state
        sess.prepared = state["prepared"]
        sess.application = NS(config={})
        sess.assert_current = lambda: None

        with patch("companion_v2.conversation.pokes.sample_poke_pacing_seconds", return_value=0.001):
            out = await sess.poke({"times": 4})
        self.assertEqual(out["state"], "partial")
        self.assertTrue(out["payload"]["aborted_midway"])
        self.assertEqual(out["payload"]["delivered_times"], 1)
        self.assertEqual(len(pokes_sent), 1)
        self.assertEqual(state["interaction_poke_delivered"], 1)

        state2 = {"prepared": {"context": ctx, "channel": "private"}}
        extras2 = {CORE_REPLY_CONTEXT_EXTRA: state2}
        concurrent_pokes: list[tuple] = []

        async def _slow_call(action, **params):
            await asyncio.sleep(0.005)
            concurrent_pokes.append((action, params))
            return {"status": "ok"}

        ev2 = NS(
            bot=NS(call_action=_slow_call),
            unified_msg_origin="onebot_qq:FriendMessage:123456",
            get_extra=lambda k=None, d=None: extras2 if k is None else extras2.get(k, d),
            set_extra=lambda k, v: extras2.__setitem__(k, v),
        )
        sess2 = object.__new__(CoreReplyToolSession)
        sess2.context = ctx
        sess2.event = ev2
        sess2.state = state2
        sess2.prepared = state2["prepared"]
        sess2.application = NS(config={})
        sess2.assert_current = lambda: None

        with patch("companion_v2.conversation.pokes.sample_poke_pacing_seconds", return_value=0.001):
            r1, r2 = await asyncio.gather(sess2.poke({"times": 3}), sess2.poke({"times": 4}))
        self.assertEqual(len(concurrent_pokes), 5)
        self.assertEqual(state2["interaction_poke_delivered"], 5)
        self.assertEqual(r1["payload"]["delivered_times"] + r2["payload"]["delivered_times"], 5)


if __name__ == "__main__":
    unittest.main()
