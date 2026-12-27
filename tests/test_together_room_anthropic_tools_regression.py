"""Together 房间工具面向原生 Anthropic 路由时必须投影根级组合器 schema (#S3q-1b)."""

from __future__ import annotations

import importlib
import json
import logging
import sys
import types
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch


def _module(name, **attrs):
    mod = types.ModuleType(name)
    mod.__path__ = []
    for key, value in attrs.items():
        setattr(mod, key, value)
    return mod


class _Filter:
    def __getattr__(self, _name):
        return lambda *args, **kwargs: (lambda fn: fn) if not args else args[0]


class _ToolSchema:
    def __init__(self, name, description, parameters, **kwargs):
        self.name, self.description, self.parameters = name, description, parameters
        for key, value in kwargs.items():
            setattr(self, key, value)


class _FunctionTool(_ToolSchema):
    handler = None


class _ToolSet:
    def __init__(self, tools=None):
        self.tools = list(tools or [])


def _astrbot_stubs():
    """仅测试替身：真实宿主缺依赖时也能导入并构造房间工具。"""
    specs = {
        "astrbot": {"__version__": "4.30.3"},
        "astrbot.api": {"logger": logging.getLogger("together.test_stub"), "AstrBotConfig": dict},
        "astrbot.api.event": {"AstrMessageEvent": type("AstrMessageEvent", (), {}), "filter": _Filter()},
        "astrbot.api.star": {"Context": type("Context", (), {})},
        "astrbot.api.web": {"request": NS()},
        "astrbot.core": {"sp": NS()},
        "astrbot.core.utils": {},
        "astrbot.core.utils.astrbot_path": {
            "get_astrbot_data_path": lambda: "/tmp",
            "get_astrbot_config_path": lambda: "/tmp/nonexistent-together-config.json",
            "get_astrbot_temp_path": lambda: "/tmp",
        },
        "astrbot.core.agent": {},
        "astrbot.core.agent.tool": {"FunctionTool": _FunctionTool, "ToolSet": _ToolSet},
        # 参数校验器与房间工具构造无关，测试环境未装 jsonschema/mcp 时用替身占位。
        "astrbot_host.core_reply_tools": {"_validate_tool_arguments_async": None},
        "mcp": {},
        "mcp.types": {
            "CallToolResult": type("CallToolResult", (), {}),
            "ImageContent": type("ImageContent", (), {}),
            "TextContent": type("TextContent", (), {}),
        },
    }
    stubs = {}
    for name, attrs in specs.items():
        if name in sys.modules:
            continue
        try:
            importlib.import_module(name)
        except Exception:
            stubs[name] = _module(name, **attrs)
    return stubs


ROOT_KEYS = ("allOf", "anyOf", "oneOf")
# 根级组合器的第三方扩展 schema：与 companion_v2.conversation.external_tools 的封闭子集不同来源。
ROOT_COMBINER_SCHEMA = {
    "type": "object",
    "properties": {"task": {"type": "string"}, "owner": {"type": "string"}},
    "required": ["task"],
    "allOf": [{"required": ["owner"]}],
    "additionalProperties": False,
}


class _RuntimeBase:
    token_usage = None

    def _record_token_usage(self, *args, **kwargs):
        return None


class _Turn:
    def __init__(self, tools):
        self.tools = tools
        self.actions = set()

    async def still_authorized(self):
        return True


class _Provider:
    def __init__(self, provider_type):
        self.provider_config = {"type": provider_type}
        self.received = []

    async def text_chat(self, **kwargs):
        self.received.append(kwargs)
        return NS(
            completion_text="已完成", tools_call_name=[], tools_call_args=[], tools_call_ids=[],
        )


class TogetherRoomAnthropicToolsRegressionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._modules = patch.dict(sys.modules, _astrbot_stubs())
        self._modules.start()
        self.addCleanup(self._modules.stop)
        from astrbot_host.native_extensions.together import model_methods
        self.model_methods = model_methods
        runtime_cls = type("_Runtime", (_RuntimeBase, model_methods.TogetherModelMethods), {})
        self.runtime = runtime_cls()

    def _extension_turn(self):
        parameters_json = json.dumps(ROOT_COMBINER_SCHEMA, ensure_ascii=False)
        tool = NS(name="room_tool_demo", description="查询任务", parameters_json=parameters_json)
        return _Turn({"room_tool_demo": tool}), parameters_json

    async def _run(self, provider_type):
        provider = _Provider(provider_type)
        turn, parameters_json = self._extension_turn()
        reply = await self.runtime._generate_with_room_memory_tools(
            None,
            provider=provider,
            usage_task="together_realtime_reply",
            prompt="查询任务",
            system_prompt="系统提示",
            contexts=[],
            image_urls=None,
            usage_prompt="用量",
            include_memory=False,
            extension_turn=turn,
        )
        self.assertEqual(reply, "已完成")
        self.assertEqual(len(provider.received), 1)
        return provider.received[0]["func_tool"], parameters_json

    async def test_anthropic_provider_gets_projected_room_tool_schema(self):
        tool_set, parameters_json = await self._run("anthropic_chat_completion")
        by_name = {tool.name: tool for tool in tool_set.tools}
        self.assertIn("room_tool_demo", by_name)
        parameters = by_name["room_tool_demo"].parameters
        for key in ROOT_KEYS:
            self.assertNotIn(key, parameters)
        self.assertEqual(parameters["if"], {})
        self.assertEqual(parameters["then"], {"allOf": ROOT_COMBINER_SCHEMA["allOf"]})
        self.assertEqual(parameters["properties"], ROOT_COMBINER_SCHEMA["properties"])
        self.assertEqual(parameters["required"], ROOT_COMBINER_SCHEMA["required"])
        # 注册的扩展工具声明本身不能被改写。
        self.assertEqual(json.loads(parameters_json), ROOT_COMBINER_SCHEMA)

    async def test_other_provider_keeps_original_room_tool_schema(self):
        tool_set, _ = await self._run("openai_chat_completion")
        by_name = {tool.name: tool for tool in tool_set.tools}
        self.assertEqual(by_name["room_tool_demo"].parameters, ROOT_COMBINER_SCHEMA)
