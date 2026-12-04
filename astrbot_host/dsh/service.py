"""Optional, private-owner DSH bridge orchestrator.

Polling reads only subscribed sessions. Human controls and internal report
rounds use different admission paths; external task text never grants control.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from pathlib import Path
import re

from .bridge import BridgeClient, BridgeError
from .progress import read_progress, safe_text
from .provenance import is_internal
from .store import BridgeStore
from .task_selection import confirm_clarification, resolve_continue

logger = logging.getLogger(__name__)


def identity(session):
    return {k: session[k] for k in ("sessionId", "externalSessionId")}


def stable_id(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class DshTasks:
    def __init__(self, plugin):
        self.plugin = plugin
        self.context = plugin.context
        self.options = dict(plugin.config.get("dsh_tasks") or {})
        self.store = BridgeStore(plugin.staging.data_root / "dsh" / "bridge.sqlite3")
        endpoint = self.options.get("endpoint_path") or str(Path.home() / ".agents-anywhere" / "dsh-bridge" / "endpoint.json")
        self.client = BridgeClient(Path(endpoint), namespace=self.store.namespace)
        self._task = None
        self._locks = {}
        self._closed = False
        self._last_error = None
        self._report_tasks = {}
        from weakref import WeakKeyDictionary
        self._presentations = WeakKeyDictionary()
        self._continue_offers = WeakKeyDictionary()
        self._continue_clarifications = {}

    @staticmethod
    def notice_version(notice):
        actions = [{"actionId": a.get("actionId"), "uiSchema": (a.get("input") or {}).get("uiSchema")}
                   for a in notice.get("actions", [])]
        return stable_id(notice.get("noticeId", notice.get("notice_id")), notice.get("revision"), actions)

    def decorate_response(self, event, response):
        if not response or getattr(response, "role", None) != "assistant" or getattr(response, "tools_call_name", None):
            return
        offered = self._presentations.get(event, ())
        continue_offer = self._continue_offers.get(event)
        choice = continue_offer.clarification.prompt if continue_offer and continue_offer.append_prompt else ""
        if not offered and not choice:
            return
        from .reply import render_notice
        notices = "\n\n".join(render_notice(notice) for _, notice in offered)
        text = str(getattr(response, "completion_text", "") or "")
        appendix = [part for part in (notices, choice) if part and part not in text]
        if appendix:
            response.completion_text = "\n\n".join([text, *appendix] if text else appendix)
            for part in getattr(getattr(response, "result_chain", None), "chain", ()) or ():
                if type(getattr(part, "text", None)) is str:
                    part.text = response.completion_text
                    break

    def confirm_notice(self, owner, session, notice):
        self.store.observe(owner, session["externalSessionId"], "presented:" + str(notice["noticeId"]), self.notice_version(notice))

    def confirm_sent(self, event, text):
        for session, notice in self._presentations.get(event, ()):
            if "作答目标：" + str(notice["noticeId"]) in text:
                self.confirm_notice(event.unified_msg_origin, session, notice)
        confirm_clarification(self, event, text)

    @staticmethod
    def control_text(text, session, notice, *, require_task=False, require_notice=False):
        sid, nid = session["externalSessionId"], notice.get("noticeId") if notice else None
        prefix = r"DSH\s+" + re.escape(sid) + (r"\s+" + re.escape(nid) if nid else "")
        match = re.fullmatch(prefix + r"\s*[:：]\s*(.+)", text.strip(), re.I | re.S)
        if match:
            return match[1]
        if nid and not require_notice:
            match = re.fullmatch(r"DSH\s+" + re.escape(sid) + r"\s*[:：]\s*(.+)", text.strip(), re.I | re.S)
            if match:
                return match[1]
        if require_task or require_notice:
            raise BridgeError("多个目标时请发送：DSH 任务ID 请求ID: 同意（继续任务时省略请求ID）。")
        return text

    def live_report_binding(self, owner, session):
        """Return the still-authorized exact binding, or None after revocation."""
        if str(session.get("peer_id")) not in {str(x) for x in self.options.get("owner_ids", [])}:
            return None
        for binding_owner, bound in self.store.bindings(owner):
            if binding_owner != owner or bound.get("externalSessionId") != session.get("externalSessionId"):
                continue
            keys = ("peer_id", "account_id", "platform_id", "role_key", "role_revision")
            if all(bound.get(key) == session.get(key) for key in keys):
                return bound
        return None

    def start(self):
        self._task = asyncio.create_task(self._run(), name="companion-dsh-monitor")
        return self

    async def close(self):
        self._closed = True
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        for task in self._report_tasks.values():
            task.cancel()
        await asyncio.gather(*self._report_tasks.values(), return_exceptions=True)
        self._report_tasks.clear()
        await self.client.close()
        self.store.close()

    def allowed(self, event):
        # First version reconstructs only OneBot private routes, not arbitrary
        # public/group audiences. owner_ids is explicit and defaults empty.
        return (not is_internal(event)
                and event.get_platform_name() == "aiocqhttp"
                and not event.get_group_id()
                and str(event.get_sender_id()) in {str(x) for x in self.options.get("owner_ids", [])}
                and self.plugin.staging.claims(event))

    async def authorize(self, event):
        if not self.allowed(event):
            raise BridgeError("DSH 操作仅向已配置的主人私聊开放。")
        from ..core_reply import CORE_REPLY_CONTEXT_EXTRA
        state = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        prepared = state.get("prepared") if isinstance(state, dict) else None
        if not isinstance(prepared, dict):
            raise BridgeError("本轮没有经过陪伴回复身份校验。")
        result = await self.plugin.staging.authorize_core_reply(event, self.plugin.staging.target_for_event(event), prepared)
        if result.failure is not None:
            raise BridgeError("私聊身份、角色或连接已变化，请重新发起。")
        return prepared["context"]

    def select(self, owner, task_id):
        sessions = [session for _, session in self.store.bindings(owner)]
        if task_id:
            sessions = [s for s in sessions if s["externalSessionId"] == task_id]
        if len(sessions) != 1:
            raise BridgeError("请指定一个已绑定的任务ID；多个任务时不能猜测目标。")
        return sessions[0]

    def check_binding(self, session, context):
        if session.get("role_key") != context.key or session.get("role_revision") != context.role_binding.revision:
            raise BridgeError("任务绑定对应的人格或会话已变化，请重新绑定。")

    async def tool(self, event, operation, task_id="", notice_id="", input_json="", detail=False):
        try:
            context = await self.authorize(event)
            owner = event.unified_msg_origin
            if operation == "list":
                available = await self.client.sessions()
                bound = {s["externalSessionId"] for _, s in self.store.bindings(owner)}
                return {"ok": True, "tasks": [{"task_id": s["externalSessionId"],
                    "title": safe_text(s.get("title"), 200), "bound": s["externalSessionId"] in bound}
                    for s in available[:100]], "truncated": len(available) > 100}
            if operation in ("bind", "unbind"):
                text = str(event.message_str or "").strip()
                verb = "绑定" if operation == "bind" else "解绑"
                if not re.fullmatch(r"(?:DSH\s*)?" + verb + r"\s*" + re.escape(task_id), text, re.I):
                    raise BridgeError("绑定变更请明确发送：DSH " + verb + " 任务ID")
                if not task_id:
                    raise BridgeError("请提供任务ID。")
                if operation == "unbind":
                    self.store.unbind(owner, task_id)
                    return {"ok": True, "unbound": task_id}
                available = await self.client.sessions()
                session = next((s for s in available if s.get("externalSessionId") == task_id), None)
                if session is None:
                    raise BridgeError("找不到这个DSH会话。")
                session = {**identity(session), "title": safe_text(session.get("title"), 200),
                           "role_key": context.key, "role_revision": context.role_binding.revision,
                           "platform_id": event.get_platform_id(), "account_id": str(event.get_self_id()),
                           "peer_id": str(event.get_sender_id())}
                self.store.bind(owner, session)
                return {"ok": True, "bound": task_id}
            clarification = None
            if operation == "continue":
                session, clarification = resolve_continue(self, event, context, task_id)
            else:
                session = self.select(owner, task_id)
            self.check_binding(session, context)
            if operation == "progress":
                from .summaries import detailed_requested, summarize_progress
                if detail and not detailed_requested(event.message_str):
                    raise BridgeError("详细读取需要本轮用户明确要求再详细一些或查看近十条回复。")
                progress = await read_progress(self.client, session, detailed=detail)
                progress = await summarize_progress(self, owner, session, progress, detailed=detail)
                if not detail:
                    full_notices = (await self.client.request("session.getNotices", identity(session))).get("notices", [])
                    notices = [n for n in full_notices if n.get("status") == "open" and n.get("responseRequired") is True]
                    self._presentations[event] = [(session, notice) for notice in notices]
                return {"ok": True, "progress": progress}
            from .control import authorize_control
            lock = self._locks.setdefault(owner, asyncio.Lock())
            async with lock:
                if operation not in {"continue", "allow-once", "reject", "submit", "cancel"}:
                    raise BridgeError("未知DSH操作。")
                await self.client.connect()
                if self.client.features.get("readOnly"):
                    raise BridgeError("DSH桥接当前只读。")
                notices = (await self.client.request("session.getNotices", identity(session))).get("notices", [])
                pending = [n for n in notices if n.get("status") == "open" and n.get("responseRequired")]
                notice = None
                if operation == "continue":
                    state = await self.client.request("session.getState", identity(session))
                    if pending or state.get("status") not in {"idle", "error", "interrupted"}:
                        raise BridgeError("任务正在执行、状态未知或仍等待作答，请先查看状态。")
                else:
                    choices = [n for n in pending if not notice_id or n.get("noticeId") == notice_id]
                    if len(choices) != 1:
                        raise BridgeError("请指定当前仍等待的请求ID；多个请求时不能猜测。")
                    notice = choices[0]
                    allowed_actions = {a.get("actionId") for a in notice.get("actions", [])}
                    if operation not in allowed_actions:
                        raise BridgeError("该请求不支持这个操作。")
                if notice is not None:
                    shown = self.store.observation(owner, session["externalSessionId"], "presented:" + str(notice["noticeId"]))
                    if shown != self.notice_version(notice):
                        raise BridgeError("这个请求尚未向你完整展示或内容已变化，请先查询任务进度。")
                text = "继续" if operation == "continue" else self.control_text(
                    str(event.message_str or ""), session, notice,
                    require_task=len(self.store.bindings(owner)) > 1, require_notice=len(pending) > 1,
                )
                data = json.loads(input_json) if input_json else None
                authorize_control(text, operation, notice, data)
                current_context = await self.authorize(event)
                live_session = self.select(owner, session["externalSessionId"])
                self.check_binding(live_session, current_context)
                if identity(live_session) != identity(session):
                    raise BridgeError("任务绑定已变化，请重新查询任务进度。")
                if operation == "continue":
                    selected, current_clarification = resolve_continue(self, event, current_context, task_id)
                    if selected != live_session or current_clarification is not clarification:
                        raise BridgeError("任务选择已变化，请重新发送继续指令。")
                # One mutation per authenticated human platform message, even
                # if the model changes the target/decision on its second call.
                key = stable_id("control", owner, str(event.message_obj.message_id))
                intent_key = stable_id("control", owner, clarification.message_id) if clarification else None
                if not self.store.reserve(key, intent_key=intent_key):
                    receipt = self.store.receipt(key) or (self.store.receipt(intent_key) if intent_key else None)
                    return {"ok": False, "receipt": receipt,
                            "message": "本条用户消息已提交过操作；结果未知时请先查询，不得再次执行。"}
                if clarification:
                    self._continue_clarifications.pop(clarification.scope)
                if operation == "continue":
                    result = await self.client.request("session.startTurn", {
                        **identity(session), "content": "请继续先前尚未完成的任务，先检查当前状态，避免重复已经完成的操作。",
                        "clientMessageId": "companion-" + key})
                else:
                    result = await self.client.request("session.respondInteraction", {
                        **identity(session), "noticeId": notice["noticeId"], "actionId": operation,
                        **({"inputData": data} if operation == "submit" else {})})
                self.store.finish(key, result, intent_key=intent_key)
                return {"ok": result.get("ok") is not False and result.get("accepted", True), "receipt": result}
        except (BridgeError, ValueError, KeyError) as error:
            return {"ok": False, "error": safe_text(str(error), 500)}

    async def _poll(self, owner, session):
        if str(session.get("peer_id")) not in {str(x) for x in self.options.get("owner_ids", [])}:
            return
        sid = session["externalSessionId"]
        snapshot = await self.client.snapshot(session, limit=100)
        ends = [item for item in snapshot.get("items", []) if item.get("type") == "turn.end"]
        latest = ends[-1] if ends else None
        previous = self.store.observation(owner, sid, "last_end")
        marker = [latest.get("id"), latest.get("revision")] if latest else []
        if previous is not None and marker and marker != previous:
            self.store.enqueue(stable_id(owner, sid, "end", marker), owner, sid,
                               {"kind": "error" if (latest.get("content") or {}).get("reason", {}).get("kind") == "error" else "turn_ended",
                                "status": latest.get("status"),
                                "sequence": latest.get("source", {}).get("lastSeq")})
        self.store.observe(owner, sid, "last_end", marker)
        notices = (await self.client.request("session.getNotices", identity(session))).get("notices", [])
        for notice in notices:
            if notice.get("status") != "open" or not notice.get("responseRequired"):
                continue
            marker = [notice.get("noticeId"), notice.get("revision")]
            self.store.enqueue(stable_id(owner, sid, "notice", marker), owner, sid,
                               {"kind": "interaction", "notice_id": notice["noticeId"], "revision": notice.get("revision")})

    async def _deliver_pending(self, session, report):
        from .reply import deliver_report
        try:
            await deliver_report(self, session, report)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning("[CompanionV2] DSH task report deferred error_type=%s", type(error).__name__)

    async def _run(self):
        backoff = 0
        while not self._closed:
            try:
                was_connected = self.client.connected
                await self.client.connect()
                if not was_connected:
                    logger.info("[CompanionV2] DSH bridge authenticated; owner tools ready")
                bindings = self.store.bindings()
                if bindings:
                    for owner, session in bindings:
                        try:
                            await self._poll(owner, session)
                        except asyncio.CancelledError:
                            raise
                        except Exception as error:
                            if not self.client.connected:
                                raise
                            logger.warning("[CompanionV2] DSH task poll skipped error_type=%s", type(error).__name__)
                    self._report_tasks = {k: t for k, t in self._report_tasks.items() if not t.done()}
                    pending = sorted(self.store.pending_reports(), key=lambda r: r["payload"].get("kind") == "turn_ended")
                    for report in pending:
                        if report["id"] in self._report_tasks or len(self._report_tasks) >= 4:
                            continue
                        # Reserve capacity for urgent notices while one summary is running.
                        routine = report["payload"].get("kind") == "turn_ended"
                        if routine and any(k.startswith("routine:") for k in self._report_tasks):
                            continue
                        matches = [s for owner, s in bindings if owner == report["owner"] and s["externalSessionId"] == report["external_id"]]
                        if not matches:
                            self.store.report_state(report["id"], "expired")
                            continue
                        task_key = ("routine:" if routine else "") + report["id"]
                        if task_key in self._report_tasks:
                            continue
                        self._report_tasks[task_key] = asyncio.create_task(
                            self._deliver_pending(matches[0], report), name="companion-dsh-report")
                self._last_error = None
                backoff = 0
            except asyncio.CancelledError:
                raise
            except Exception as error:
                # No provider content, token, question, or task output in logs.
                code = type(error).__name__
                if code != self._last_error:
                    logger.warning("[CompanionV2] DSH bridge paused error_type=%s", code)
                    self._last_error = code
                backoff = min(backoff + 1, 6)
            await asyncio.sleep(min(60, max(3, int(self.options.get("poll_seconds", 5))) * (2 ** backoff)))
