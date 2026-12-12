"""Resolve an owner's task choice after a delivered continue clarification."""
from dataclasses import dataclass
import re
from time import monotonic

from .bridge import BridgeError
from .control import authorize_control

TTL_SECONDS = 300


@dataclass(frozen=True)
class ContinueClarification:
    scope: tuple
    bindings: tuple
    message_id: str
    prompt: str
    expires_at: float


@dataclass
class _ContinueOffer:
    clarification: ContinueClarification
    append_prompt: bool
    delivered_tail: str = ""


def _message_id(event):
    value = getattr(getattr(event, "message_obj", None), "message_id", None)
    return str(value) if value is not None else ""


def _scope(event, context):
    return (event.unified_msg_origin, event.get_platform_id(), str(event.get_self_id()),
            str(event.get_sender_id()), context.key, context.role_binding.revision)


def _bindings(service, scope, *, preloaded_bindings=None):
    owner, *route = scope
    source = preloaded_bindings if preloaded_bindings is not None else service.store.bindings(owner)
    return [
        session for _, session in source
        if [session.get(key) for key in ("platform_id", "account_id", "peer_id",
                                         "role_key", "role_revision")] == route
    ]


def _title(session):
    return " ".join(str(session.get("title") or session["externalSessionId"]).split())


def _signature(sessions):
    return tuple(sorted((s["externalSessionId"], s["sessionId"], _title(s)) for s in sessions))


def _title_key(text):
    return re.sub(r"[\s，,。.!！:：、？?]+", "", text).casefold()


def _matching_title(text, sessions):
    title_key = _title_key(text)
    return [
        session for session in sessions
        if (title_key and title_key == _title_key(_title(session)))
        or text.casefold() == session["externalSessionId"].casefold()
    ]


def _explicit_continue(text):
    text = re.sub(r"^DSH\s+", "", text.strip(), flags=re.I)
    text = re.sub(r"^(?:修好了|已经修好了)[，,\s]+", "", text)
    text = re.sub(r"^帮我(?:喊|说|发)(?:一声|一句)?", "", text).strip()
    try:
        authorize_control(text, "continue")
    except ValueError:
        return False
    return True


def prepare_clarification(service, event, context, *, append=False, preloaded_bindings=None):
    message_id = _message_id(event)
    if not message_id or not _explicit_continue(str(event.message_str or "")):
        return None
    scope = _scope(event, context)
    sessions = _bindings(service, scope, preloaded_bindings=preloaded_bindings)
    if len(sessions) < 2:
        return None
    signature = _signature(sessions)
    offered = service._continue_offers.get(event)
    if offered and offered.clarification.scope == scope and offered.clarification.bindings == signature:
        offered.append_prompt = offered.append_prompt or append
        return offered.clarification
    choices = "、".join(f"「{_title(session)}」" for session in sessions)
    prompt = f"要继续哪个 DSH 任务？请回复完整任务名：{choices}。"
    clarification = ContinueClarification(scope, signature, message_id, prompt, monotonic() + TTL_SECONDS)
    service._continue_offers[event] = _ContinueOffer(clarification, append_prompt=append)
    return clarification


def confirm_clarification(service, event, text):
    offered = service._continue_offers.get(event)
    if offered is None:
        return
    clarification = offered.clarification
    now = monotonic()
    if clarification.expires_at <= now:
        service._continue_offers.pop(event)
        return
    # Delivery acknowledgements can arrive one reply bubble at a time.
    prompt = "".join(clarification.prompt.split())
    delivered = offered.delivered_tail + "".join(text.split())
    if prompt not in delivered:
        offered.delivered_tail = delivered[-len(prompt):]
        return
    service._continue_offers.pop(event)
    for scope, previous in list(service._continue_clarifications.items()):
        if previous.expires_at <= now:
            service._continue_clarifications.pop(scope)
    if clarification.bindings == _signature(_bindings(service, clarification.scope)):
        service._continue_clarifications[clarification.scope] = clarification


def resolve_continue(service, event, context, task_id):
    scope = _scope(event, context)
    sessions = _bindings(service, scope)
    if not sessions:
        raise BridgeError("当前私聊和角色下没有可继续的已绑定任务。")

    text = str(event.message_str or "").strip()
    clarification = service._continue_clarifications.get(scope)
    message_id = _message_id(event)
    if clarification and (clarification.expires_at <= monotonic()
                          or clarification.bindings != _signature(sessions)
                          or not message_id or clarification.message_id == message_id):
        clarification = None
    if _explicit_continue(text):
        if len(sessions) > 1:
            if prepare_clarification(service, event, context, append=True):
                raise BridgeError("请选择回复中列出的任务名称。")
            raise BridgeError("请在同一条消息中发送“任务名 继续”。")
        candidates = sessions
    elif re.match(r"^DSH\s+\S+\s*[:：]", text, re.I):
        session = service.select(event.unified_msg_origin, task_id)
        authorize_control(service.control_text(text, session, None, require_task=True), "continue")
        candidates = [session] if session in sessions else []
    else:
        candidates = _matching_title(text, sessions) if clarification else []
        for session in sessions:
            title = _title(session)
            if text.casefold().startswith(title.casefold()) and _explicit_continue(
                text[len(title):].lstrip(" :：，,")
            ):
                named = _matching_title(title, sessions)
                if candidates and candidates != named:
                    raise BridgeError("这条消息可匹配多个任务，请使用 DSH 任务ID: 继续。")
                candidates = named
                break

    if len(candidates) != 1:
        raise BridgeError("请说“任务名 继续”，或在收到选择提示后回复唯一的任务名称。")
    session = candidates[0]
    if task_id and task_id != session["externalSessionId"]:
        raise BridgeError("本轮任务名与工具目标不一致，请重新选择。")
    return session, clarification
