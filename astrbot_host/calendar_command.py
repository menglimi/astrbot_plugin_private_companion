"""Recognize explicit private calendar commands."""

from dataclasses import dataclass
from datetime import datetime
import logging

from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind

from .binding import is_private_message, message_text
from .private_notice import send_private_notice
from .recalls import authenticate_notice_route


logger = logging.getLogger(__name__)


_COMMANDS = {
    "待接受约定": ("pending", False),
    "生成日程": ("daily", False),
    "刷新日程": ("daily", True),
    "重新生成日程": ("daily", True),
    "生成周日程": ("horizon", False),
    "刷新周日程": ("horizon", True),
    "重新生成周日程": ("horizon", True),
}


@dataclass(frozen=True)
class CalendarCommand:
    mode: str
    refresh: bool


@dataclass(frozen=True)
class CalendarConfirmation:
    identifier: str
    revision: int


def parse_calendar_command(text):
    if type(text) is not str:
        return None
    words = text.strip().split()
    if words and words[0].startswith("/"):
        words[0] = words[0][1:]
    if words[:1] == ["陪伴"]:
        words = words[1:]
    if len(words) == 3 and words[0] == "接受约定":
        identifier, revision = words[1:]
        if (len(identifier) <= 512 and revision.isascii() and revision.isdecimal()
                and len(revision) <= 15 and int(revision) > 0):
            return CalendarConfirmation(identifier, int(revision))
    if len(words) != 1:
        return None
    request = _COMMANDS.get(words[0])
    return CalendarCommand(*request) if request else None


async def receive_calendar_command(controller, event, session, *, target=None):
    if not is_private_message(event):
        return None
    command = parse_calendar_command(message_text(event))
    if command is None:
        return None
    try:
        route = authenticate_notice_route(controller, event, ScopeKind.PRIVATE, expected_post="message")
    except TaskError as error:
        return Outcome.failed(error.code, str(error))
    if route is None:
        return Outcome.failed("host_calendar_command_route", "calendar command needs its configured private route")
    args = (event,) if target is None else (event, target)
    try:
        if isinstance(command, CalendarConfirmation):
            await session.accept_calendar_commitment(
                *args, identifier=command.identifier, expected_revision=command.revision)
            text = "已接受约定。"
        elif command.mode == "pending":
            items = await session.pending_calendar_commitments(*args)
            text = pending_commitments_text(items)
        else:
            report = await session.plan_calendar(*args, mode=command.mode, refresh=command.refresh)
            text = calendar_result_text(report)
    except TaskError as error:
        logger.warning(
            "[CompanionV2] 日程命令执行未完成 command=%s code=%s",
            type(command).__name__,
            error.code,
        )
        if isinstance(command, CalendarConfirmation):
            text = "无法接受这版约定，请在当前私聊对应的日程页查看最新状态。"
        else:
            text = calendar_error_text(error.code)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        logger.warning(
            "[CompanionV2] 日程命令参数或状态异常 command=%s error_type=%s",
            type(command).__name__,
            type(error).__name__,
        )
        text = "日程操作暂时无法完成，请检查陪伴小屋中的日程配置后重试。"
    receipt = await send_private_notice(controller, event, text=text, route=route)
    if receipt.get("state") != "delivered":
        return Outcome.failed("calendar_command_reply_not_sent",
                              "calendar command result could not be delivered")
    return Outcome.success("calendar-command:delivered")


def calendar_result_text(report):
    if report.get("state") == "succeeded":
        saved = report.get("saved", 0)
        rejected = report.get("rejected", ())
        replaced = report.get("replaced", 0)
        horizon = report.get("mode") == "horizon"
        text = ("未来日程已生成，共写入 %d 项。" if horizon else "今天的日程已生成，共写入 %d 项。") % saved
        if replaced:
            text += "已替换 %d 项旧的自动日程。" % replaced
        if rejected:
            text += "另有 %d 项未能写入。" % len(rejected)
        return text
    if report.get("state") == "already_attempted":
        return "这条日程生成请求已经处理过，没有重复写入。"
    code = report.get("code") or report.get("state") or "planning_incomplete"
    return calendar_error_text(code)


def pending_commitments_text(items):
    """Show a few copyable confirmations in the authenticated private window."""
    rows = []
    for item in items[:8]:
        identifier = item.get("id")
        revision = item.get("revision")
        title = " ".join(str(item.get("title") or "未命名约定").split())[:48]
        start_text = item.get("next_start")
        if (not isinstance(identifier, str) or not identifier or any(char.isspace() for char in identifier)
                or type(revision) is not int or revision < 1 or not isinstance(start_text, str)):
            continue
        try:
            start = datetime.fromisoformat(start_text)
        except ValueError:
            continue
        rows.append(
            f"{len(rows) + 1}. {title} · {start:%m-%d %H:%M}\n"
            f"/陪伴 接受约定 {identifier} {revision}"
        )
    if not rows:
        return "目前没有待接受的未来约定。"
    return "待接受的约定，确认前查看时间后发送对应命令即可。\n\n" + "\n\n".join(rows)


def calendar_error_text(code):
    messages = {
        "calendar_disabled": "角色日程总开关已关闭，请在「陪伴小屋」的日程与规划设置中开启后重试。",
        "planning_disabled": "自动规划已关闭，请在「陪伴小屋」的日程与规划设置中开启后重试。",
        "planning_mode_inactive": "当前使用连续日程模式；请切换到「日程编排」后再生成计划。",
        "calendar_access_denied": "当前角色没有日历写入权限，日程没有更改。",
        "calendar_write_denied": "当前角色没有日历写入权限，日程没有更改。",
        "scope_not_granted": "当前角色没有日历写入权限，日程没有更改。",
        "identity_capability_denied": "当前角色没有日历写入权限，日程没有更改。",
        "model_task_unregistered": "后台模型任务 calendar.plan 尚未配置，日程没有更改。",
        "planning_settings_changed": "生成期间日程设置发生变化，请重新发送命令。",
        "planning_calendar_changed": "生成期间日历内容发生变化，新计划没有写入；请重新发送命令。",
        "planning_role_changed": "当前角色绑定已变化，请确认角色后重新发送命令。",
        "private_access_dialogue_denied": "当前私聊没有陪伴对话权限。",
    }
    return messages.get(code, "日程生成未完成（%s），请检查日程、授权和后台模型配置。" % code)
