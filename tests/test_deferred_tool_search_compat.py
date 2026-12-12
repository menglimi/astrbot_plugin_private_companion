"""Compatibility tests for AstrBot deferred_tool_search (astrbot_tool_search / astrbot_invoke_tool)."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace as NS
import unittest

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_tool_dispatch import _cached_images_from_image_parts
from astrbot_host.core_reply_tool_guard import (
    DEFERRED_TOOL_META_NAMES,
    mark_managed_turn,
    observe_round,
)
from astrbot_host.core_reply_tools import (
    CoreReplyToolSession,
    native_call_id,
    native_tool_name,
    observe_core_tool_calls,
    unwrap_deferred_tool_call,
)
from astrbot_host.core_reply_wire_projection import project_wire_messages


class _FakeEvent:
    def __init__(self, umo: str = "qq:FriendMessage:u1"):
        self.unified_msg_origin = umo
        self._extra: dict = {}

    def get_extra(self, key, default=None):
        return self._extra.get(key, default)

    def set_extra(self, key, value):
        self._extra[key] = value


class _StubSession(CoreReplyToolSession):
    def __init__(self):
        self.native_response = None
        self.native_run_context = None
        self.native_calls = []

    def assert_current(self):
        return None


class _SimpleToolSet:
    def __init__(self, names):
        self._names = list(names)
        self.tools = [NS(name=n) for n in self._names]

    def names(self):
        return list(self._names)


class DeferredToolSearchCompatTests(unittest.IsolatedAsyncioTestCase):
    def test_unwrap_deferred_tool_call_handles_dict_json_str_and_passthrough(self):
        self.assertEqual(
            unwrap_deferred_tool_call(
                "astrbot_invoke_tool",
                {"name": "companion_v2_image_edit", "arguments": {"prompt": "sunny park"}},
            ),
            ("companion_v2_image_edit", {"prompt": "sunny park"}),
        )
        self.assertEqual(
            unwrap_deferred_tool_call(
                "astrbot_invoke_tool",
                {"name": "companion_v2_image_edit", "arguments": json.dumps({"prompt": "sunny park"})},
            ),
            ("companion_v2_image_edit", {"prompt": "sunny park"}),
        )
        self.assertEqual(
            unwrap_deferred_tool_call(
                "astrbot_invoke_tool",
                json.dumps({"name": "companion_v2_image_generate", "arguments": {"prompt": "garden"}}),
            ),
            ("companion_v2_image_generate", {"prompt": "garden"}),
        )
        self.assertEqual(
            unwrap_deferred_tool_call("astrbot_invoke_tool", {"name": "companion_v2_status_get"}),
            ("companion_v2_status_get", {}),
        )
        self.assertEqual(
            unwrap_deferred_tool_call("companion_v2_image_edit", {"prompt": "direct"}),
            ("companion_v2_image_edit", {"prompt": "direct"}),
        )

    def test_observe_and_native_call_id_unwrap_astrbot_invoke_tool(self):
        event = _FakeEvent()
        session = _StubSession()
        event.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"_tool_session": session})
        run_context = NS(context=NS(event=event), messages=[])

        edit_args = {"prompt": "outdoor sunny portrait", "reference_ids": ["ref_1"]}
        gen_args = {"prompt": "warm afternoon coffee"}
        response = NS(
            is_chunk=False,
            tools_call_name=["astrbot_invoke_tool", "astrbot_invoke_tool"],
            tools_call_args=[
                {"name": native_tool_name("image.edit"), "arguments": edit_args},
                {"name": native_tool_name("image.generate"), "arguments": json.dumps(gen_args)},
            ],
            tools_call_ids=["call_deferred_edit_1", "call_deferred_gen_2"],
        )

        self.assertTrue(observe_core_tool_calls(event, response, run_context))
        self.assertEqual(native_call_id(run_context, "image.edit", edit_args), "call_deferred_edit_1")
        self.assertEqual(native_call_id(run_context, "image.generate", gen_args), "call_deferred_gen_2")

    def test_native_call_id_history_fallback_unwraps_astrbot_invoke_tool(self):
        event = _FakeEvent()
        edit_args = {"prompt": "sunny outdoor park", "reference_ids": ["r1"]}
        assistant_msg = {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "call_hist_deferred_1",
                    "function": {
                        "name": "astrbot_invoke_tool",
                        "arguments": json.dumps(
                            {"name": native_tool_name("image.edit"), "arguments": edit_args},
                            ensure_ascii=False,
                        ),
                    },
                }
            ],
        }
        wrapper = NS(context=NS(event=event), messages=[assistant_msg])
        self.assertEqual(native_call_id(wrapper, "image.edit", edit_args), "call_hist_deferred_1")

    def test_tool_guard_allows_deferred_meta_tools_without_warning(self):
        event = _FakeEvent()
        mark_managed_turn(event, channel="private", event_ref="ev-deferred-1")
        req = NS(func_tool=_SimpleToolSet([native_tool_name("image.edit"), "web_search"]))
        state = {"runner": NS(tool_schema_mode="deferred_tool_search", provider=NS(provider_config={"id": "p1"}))}
        resp = NS(
            tools_call_name=["astrbot_tool_search", "astrbot_invoke_tool"],
            tools_call_args=[
                {"query": "image edit"},
                {"name": native_tool_name("image.edit"), "arguments": {"prompt": "hi"}},
            ],
            tools_call_ids=["c_search", "c_invoke"],
            completion_text="",
        )
        with self.assertNoLogs("astrbot_host.core_reply_tool_guard", level=logging.WARNING):
            gap = observe_round(event, state, req, resp)
        self.assertIsNone(gap)

        # Genuinely undeclared tools still warn and build a gap.
        bad_resp = NS(
            tools_call_name=["nonexistent_tool"],
            tools_call_args=[{}],
            tools_call_ids=["c_bad"],
            completion_text="",
        )
        with self.assertLogs("astrbot_host.core_reply_tool_guard", level=logging.WARNING) as cm:
            bad_gap = observe_round(event, state, req, bad_resp)
        self.assertIsNotNone(bad_gap)
        self.assertTrue(any("tool_not_in_request" in line and "nonexistent_tool" in line for line in cm.output))

    def test_wire_projection_preserves_deferred_meta_and_active_deferred_companion_tools(self):
        event = _FakeEvent()
        mark_managed_turn(event, channel="private", event_ref="ev-wire-deferred")
        req = NS(func_tool=_SimpleToolSet(["web_search", native_tool_name("image.edit")]))
        wire_func_tool = _SimpleToolSet(["web_search", *sorted(DEFERRED_TOOL_META_NAMES)])
        messages = [
            {"role": "user", "content": "帮我改张图"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": "c_search", "function": {"name": "astrbot_tool_search", "arguments": '{"query":"image"}'}},
                ],
            },
            {"role": "tool", "tool_call_id": "c_search", "content": '{"matches":[]}'},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "c_invoke",
                        "function": {
                            "name": "astrbot_invoke_tool",
                            "arguments": json.dumps(
                                {"name": native_tool_name("image.edit"), "arguments": {"prompt": "park"}}
                            ),
                        },
                    },
                    {"id": "c_direct_edit", "function": {"name": native_tool_name("image.edit"), "arguments": "{}"}},
                    {
                        "id": "c_unmounted",
                        "function": {"name": "companion_v2_group_participation_choose", "arguments": "{}"},
                    },
                ],
            },
            {"role": "tool", "tool_call_id": "c_invoke", "content": '{"effect":"executed"}'},
            {"role": "tool", "tool_call_id": "c_direct_edit", "content": '{"effect":"executed"}'},
            {"role": "tool", "tool_call_id": "c_unmounted", "content": '{"effect":"none"}'},
        ]

        projected, stats = project_wire_messages(
            messages,
            event=event,
            req=req,
            func_tool=wire_func_tool,
        )
        dumped = json.dumps(projected, ensure_ascii=False)
        self.assertIn("astrbot_tool_search", dumped)
        self.assertIn("astrbot_invoke_tool", dumped)
        self.assertIn(native_tool_name("image.edit"), dumped)
        self.assertNotIn("companion_v2_group_participation_choose", dumped)
        self.assertEqual(stats.undeclared_calls_dropped, 1)

    def test_cached_images_from_image_parts_matches_deferred_proxy_call(self):
        resp = NS(
            tools_call_name=["astrbot_invoke_tool"],
            tools_call_args=[{"name": native_tool_name("image.edit"), "arguments": {"prompt": "park"}}],
            tools_call_ids=["call_img_99"],
        )
        parts = [
            NS(type="text", text=f"[Image from tool '{native_tool_name('image.edit')}', path='/tmp/call_img_99_0.png']"),
            NS(type="image_url", image_url=NS(id="/tmp/call_img_99_0.png", url="data:image/png;base64,AA==")),
        ]
        found = list(_cached_images_from_image_parts(parts, resp))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].tool_name, native_tool_name("image.edit"))
        self.assertEqual(found[0].tool_call_id, "call_img_99")


if __name__ == "__main__":
    unittest.main()
