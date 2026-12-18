"""One optional native reaction on the current authenticated Discord DM."""

import asyncio

import discord
from astrbot.core.agent.tool import FunctionTool

from companion_v2.adapters.astrbot.discord_private import event_session
from companion_v2.adapters.astrbot.native import native_platform_client
from companion_v2.execution.models import TaskError

from .core_reply import CORE_REPLY_CONTEXT_EXTRA, assert_core_reply_connection
from .fast_toolset import build_fast_toolset
from .private_turn_lifecycle import is_soft_barge_in_aborted

NAME = "discord_react"
EMOJI = ("👍", "❤️", "😂", "🎉", "😮", "🥹", "😢", "🤔", "👀", "🔥", "✅", "🙏", "🫂", "✨", "🥰", "🤣")


class DiscordReaction(FunctionTool):
    def __init__(self, event, state):
        super().__init__(
            name=NAME, description="给用户当前这条 Discord 私信添加一个原生表情回应。用户要求或情绪合适时使用，每条至多一次。",
            parameters={"type": "object", "properties": {"emoji": {"type": "string", "enum": list(EMOJI)}},
                        "required": ["emoji"], "additionalProperties": False})
        self._event = event
        self._state = state
        self._prepared = state["prepared"]
        self._raw = event.message_obj.raw_message
        self._id = self._raw.id

    def _current(self):
        event, state = self._event, self._state
        if (event.get_extra(CORE_REPLY_CONTEXT_EXTRA) is not state or state.get("prepared") is not self._prepared
                or event.is_stopped() or is_soft_barge_in_aborted(event)
                or any(state.get(k) for k in ("recall_aborted", "reply_interrupted", "silent_suppressed"))
                or event.message_obj.raw_message is not self._raw or self._raw.id != self._id):
            return False
        scope = self._prepared["context"].scope
        platform = self._prepared["connection_lease"].platform
        assert_core_reply_connection(event)
        return (event_session(event) == scope.session_id and event.platform_meta.id == scope.platform
                and str(self._raw.author.id) == scope.native_scope_id
                and native_platform_client(platform) is event.client)

    async def call(self, context, **kwargs):
        emoji = kwargs.get("emoji")
        if set(kwargs) != {"emoji"} or emoji not in EMOJI:
            return "请选择一个支持的表情。"
        if getattr(getattr(context, "context", None), "event", None) is not self._event:
            return "当前私信已变化。"
        try:
            if not self._current():
                return "当前私信已失效。"
            await self._state["_authorize_delivery"](notify_denial=False)
            if not self._current() or self._state.get("_discord_reaction_attempted"):
                return "当前消息已处理或失效，不再操作。"
            self._state["_discord_reaction_attempted"] = True
            await asyncio.wait_for(self._raw.add_reaction(emoji), timeout=5)
        except (TaskError, ValueError, discord.DiscordException, OSError, asyncio.TimeoutError):
            return "未确认表情回应成功，请勿重试，继续正常回复。"
        return "已添加表情回应。"


def inject_discord_reaction(event, request):
    state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    prepared = state.get("prepared") if isinstance(state, dict) else None
    if (not prepared or prepared.get("channel") != "private" or event.platform_meta.name != "discord"
            or not callable(state.get("_authorize_delivery")) or not prepared.get("connection_lease")
            or not prepared.get("context")):
        return False
    profile = prepared.get("private_tool_profile")
    if profile == "none" or (profile == "custom" and "interaction" not in prepared.get("private_tool_groups", ())):
        return False
    tools = [t for t in getattr(request.func_tool, "tools", ()) if t.name != NAME]
    tools.append(DiscordReaction(event, state))
    request.func_tool = build_fast_toolset(sorted(tools, key=lambda t: t.name))
    return True
