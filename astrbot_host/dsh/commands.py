"""Literal owner commands. No model, intent guessing, or control mutations."""
import re
import logging
from uuid import uuid4

logger = logging.getLogger(__name__)

_DIRECT_EVENTS = set()


def is_direct_command(event):
    return id(event) in _DIRECT_EVENTS


HELP = ("DSH 指令（不调用模型）\n"
        "DSH 列表 / 列出DSH任务\n"
        "DSH 绑定 任务ID\n"
        "DSH 解绑 任务ID\n"
        "DSH 帮助\n"
        "绑定后可自然询问进度、要求继续或选择选项；这些仍由角色理解并调用工具。")


def parse_command(text):
    text = str(text or "").strip()
    if re.fullmatch(r"/?(?:DSH\s*(?:列表|任务|列出任务)|列出\s*DSH\s*任务)", text, re.I):
        return "list", ""
    if re.fullmatch(r"/?DSH\s*(?:帮助|help)", text, re.I):
        return "help", ""
    match = re.fullmatch(r"DSH\s*(绑定|解绑)(?:\s+(\S{1,512}))?", text, re.I)
    if match:
        return ("bind" if match[1] == "绑定" else "unbind"), match[2] or ""
    return None


def render_result(result):
    if not result.get("ok"):
        return "DSH：" + str(result.get("error") or result.get("message") or "操作未完成。")
    if "bound" in result:
        return "已绑定 DSH 任务：" + result["bound"] + "\n之后可以直接询问进度；解绑不会停止原任务。"
    if "unbound" in result:
        return "已解绑 DSH 任务：" + result["unbound"] + "\n原任务仍保留在 DSH 中。"
    tasks = result.get("tasks", [])
    lines = ["DSH 任务列表（已绑定的会主动汇报）"]
    for task in tasks:
        lines.extend([("[已绑定] " if task.get("bound") else "[未绑定] ") + (task.get("title") or "未命名任务"),
                      "任务ID：" + task["task_id"]])
    if not tasks:
        lines.append("当前没有可见任务。")
    if result.get("truncated"):
        lines.append("任务过多，本次仅展示前 100 个。")
    lines.append("绑定：DSH 绑定 任务ID\n解绑：DSH 解绑 任务ID")
    return "\n".join(lines)


async def handle_command(plugin, event):
    command = parse_command(event.message_str)
    service = getattr(plugin, "_dsh_tasks", None)
    if command is None or service is None or not service.allowed(event):
        return False
    # Claim before awaiting: this message must never reach the ordinary LLM turn.
    event.stop_event()
    operation, task_id = command
    from ..core_reply import prepare_core_reply_event, finish_core_reply_presence, CORE_REPLY_CONTEXT_EXTRA
    from companion_v2.conversation.native_turns import end_inflight_turn
    staging = plugin.staging
    target = staging.target_for_event(event)
    _DIRECT_EVENTS.add(id(event))
    try:
        admission = await staging.prepare_core_reply(event, target)
    finally:
        _DIRECT_EVENTS.discard(id(event))
    if admission.failure is not None:
        return True
    prepared = admission.unwrap()
    try:
        prepared.update(event_ref=uuid4().hex, origin_key=prepared["context"].key)
        callbacks = plugin._core_reply_delivery_callbacks(event, prepared, target=target)
        # Fixed command receipts do not request voice, reaction assets or model work.
        callbacks["prepare_send"] = None
        callbacks["on_sent"] = None
        prepare_core_reply_event(event, prepared, owner=plugin._core_reply_owner_token(), **callbacks)
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        state["delivery_guard_active"] = True
        if operation == "help":
            await service.authorize(event)
            text = HELP
        elif operation in {"bind", "unbind"} and not task_id:
            await service.authorize(event)
            text = "用法：DSH " + ("绑定" if operation == "bind" else "解绑") + " 任务ID\n先发送 DSH 列表 获取准确任务ID。"
        else:
            text = render_result(await service.tool(event, operation, task_id=task_id))
        for offset in range(0, len(text), 2500):
            await event.send(event.plain_result(text[offset:offset + 2500]))
        logger.info("[CompanionV2] DSH direct command handled operation=%s model_used=false", operation)
        return True
    finally:
        runtime = getattr(getattr(staging, "session", None), "runtime", None)
        if runtime is not None:
            end_inflight_turn(runtime, prepared["context"].key, prepared.get("turn_id"))
        finish_core_reply_presence(event, force=True)
