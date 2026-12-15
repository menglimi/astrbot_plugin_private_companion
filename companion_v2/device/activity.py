"""Read the dashboard's phone diary from scoped task and skill receipts."""

import base64
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from io import BytesIO
from itertools import islice
import json
import re
from zoneinfo import ZoneInfo

from PIL import Image

from companion_v2.agenda.planning_config import DEFAULTS as PLANNING_DEFAULTS
from companion_v2.conversation.media.models import MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS
from companion_v2.execution.models import TaskContext, TaskError, digest

from .action_service import ARCHIVED_STATES, PhoneTaskRecord, QUEUE_PREFIX
from .decider import summary_text
from .review import NO_PROGRESS_CODES, STEP_JUDGMENTS, step_judgment, summarize_steps


PAGE_SIZE = 24
_ACTIVE = ("active", "awaiting_confirmation")
_ORDER_RESULT_UNKNOWN = "phone_checkout_outcome_unknown"
_TASK_ID = re.compile(r"phone-[0-9a-f]{32}")
_REVIEW_REVISION = re.compile(r"[0-9a-f]{64}")
_ACTIONS = {
    "launch": "打开应用", "tap": "点击", "tap_text": "点击文字", "swipe": "滑动", "type": "输入",
    "key": "按键", "wait_text": "等待页面文字", "force_stop": "结束应用", "done": "确认结果", "fail": "结束尝试",
}
_PHASES = {
    "queued": "等待后台执行",
    "checking_device": "正在检查手机状态",
    "observing": "正在观察当前画面",
    "deciding": "正在根据画面决定下一步",
    "executing": "正在执行操作",
    "summarizing": "正在整理读屏结果",
    "checking_order": "正在核对订单画面",
}
_REASONS = {
    "adb_no_device": "选定的手机离线或尚未授权",
    "adb_not_found": "找不到配置的 ADB 程序",
    "adb_screen_off": "手机屏幕处于关闭状态",
    "adb_unlock_required": "手机处于锁屏或解锁状态无法确认",
    "adb_recent_input": "手机刚被使用，或无法确认已经空闲",
    "adb_foreground_unknown": "无法确认当前前台应用",
    "adb_other_app_active": "另一个应用正在手机前台使用",
    "adb_phone_page_changed": "读取时前台应用发生变化",
    "adb_page_text_unavailable": "应用未提供可读取的页面文字",
    "adb_launch_failed": "Android 未能打开选定的应用",
    "adb_timeout": "手机没有及时响应",
    "phone_disabled": "手机操作已关闭",
    "phone_proactive_disabled": "按日程使用手机已关闭",
    "phone_subject_denied": "当前私聊未获手机使用权限",
    "phone_package_revoked": "该应用已移出允许列表",
    "phone_device_changed": "选定的手机已更换",
    "phone_role_unavailable": "原来的角色或私聊已不可用",
    "phone_role_busy": "角色正在聊天或进行其他活动",
    "phone_role_asleep": "角色正在睡觉",
    "phone_user_task_pending": "优先处理了用户交办的手机任务",
    "phone_launch_disabled": "手机设置未开放启动应用",
    "phone_steps_invalid": "当前步数设置不足以打开并读取应用",
    "life_schedule_changed": "日程已变更、取消或结束",
    "life_schedule_expired": "到时仍未能开始或完成这项日程",
    "calendar_unavailable": "该日程已不可用",
    "calendar_disabled": "角色日历已关闭",
    "phone_step_stalled": "上一步操作的结果未确认",
    "phone_exhausted": "已达到本次任务的步数上限",
    "phone_task_expired": "手机任务超时",
    "phone_checkout_expired": "订单确认已过期",
    "phone_checkout_changed": "订单复核未通过，尚未点击支付",
    "phone_checkout_outcome_unknown": "付款结果待核对",
    "phone_checkout_declined": "用户取消了订单确认",
    "phone_checkout_revised": "用户发起了新的订单调整",
    "phone_cancelled": "任务已取消",
    "model_task_unregistered": "手机任务尚未配置模型",
    "phone_model_failed": "手机模型未能返回可用结果",
    "phone_screen_result_invalid": "手机模型未返回可用的页面摘要",
}
_CHECK_PHASES = {"before_payment": "付款前复核", "after_payment": "提交操作后核对"}
_CHECK_REASONS = {
    "approval_expired": "订单确认已过期",
    "device_or_permission_changed": "已确认的设备或点击权限发生变化",
    "button_unavailable": "当前画面无法定位已确认的付款按钮",
    "order_details_changed": "当前订单信息与确认单不一致",
    "foreground_unavailable": "无法核实当前前台应用",
    "foreground_changed": "美团已离开前台",
    "frame_changed": "结账画面已变化，无法重新核实订单",
    "verified": "订单复核通过，准备执行已确认的操作",
    "device_changed": "用于核对订单的手机已更换",
    "paid": "订单页面显示付款成功或商家已接单",
    "cutlery_visible": "画面显示餐具选项，继续处理本单",
    "waiting_for_result": "暂未看到可确认付款的页面，等待下一次核对",
    "result_not_visible": "多次核对后仍无法确认付款结果",
    "payment_check_timed_out": "付款结果核对已超时",
    "phone_checkout_access_changed": "手机操作配置或此私聊窗口的授权已变更",
}
_RECEIPT_SQL = """SELECT key, value, julianday(COALESCE(
    NULLIF(json_extract(value, '$.finished_at'), ''),
    NULLIF(json_extract(value, '$.notice_at'), ''),
    NULLIF(json_extract(value, '$.history[#-1].at'), ''),
    json_extract(value, '$.created_at'))) AS clock
    FROM runtime_metadata WHERE key >= ? AND key < ? AND json_valid(value)
      AND json_extract(value, '$.archive_removed') IS NOT 1
      AND json_extract(value, '$.context.audience.scope.kind') = 'private'
      AND json_extract(value, '$.context.audience.scope.bot_id') = ?
      AND json_extract(value, '$.context.audience.scope.session_id') = ?
      AND COALESCE(NULLIF(json_extract(value, '$.archive_context_key'), ''), ?) = ?"""


class PhoneActivityDiary:
    def __init__(self, app, context):
        self.app, self.context = app, context
        self.service = app.phone_actions
        self.now = app.now()
        settings = app.role_state.settings(context)[0]
        self.zone = ZoneInfo(settings.get("planning_timezone", PLANNING_DEFAULTS["planning_timezone"]))
        self.today = self.now.astimezone(self.zone).date()

    def _record(self, value):
        try:
            record = PhoneTaskRecord.parse(json.loads(value))
            original = TaskContext.restore(json.loads(record.context_json))
            if self.context.same_window(original):
                return record
        except (ValueError, TypeError, KeyError):
            pass
        return None

    @staticmethod
    def _state(record):
        # The page can be imported while the original task service is still live.
        return "uncertain" if record.outcome == _ORDER_RESULT_UNKNOWN else record.state

    def _owned_record(self, record_id):
        if isinstance(record_id, str) and _TASK_ID.fullmatch(record_id):
            record = self.service._read(record_id)
            if (record is not None and record.task_id == record_id and not record.archive_removed
                    and record.archive_context_key in ("", self.context.key)
                    and self.context.same_window(TaskContext.restore(json.loads(record.context_json)))):
                return record
        raise TaskError("phone_activity_record_unavailable", "the phone activity is unavailable")

    def detail(self, record_id):
        record = self._owned_record(record_id)
        return self._public(record, steps=True, screenshots=self._screenshot_names())

    @staticmethod
    def _review_revision(record):
        return digest([record.task_id, record.step_reviews or {}])

    def edit_step(self, record_id, revision, *, step, judgment, note):
        if (type(step) is not int or step < 1 or type(judgment) is not str or judgment not in STEP_JUDGMENTS
                or type(note) is not str or len(note) > 240 or type(revision) is not str
                or not _REVIEW_REVISION.fullmatch(revision)):
            raise TaskError("phone_activity_request_invalid", "invalid phone step review")
        with self.app.runtime.transaction():
            record = self._owned_record(record_id)
            if record.state not in ARCHIVED_STATES or step > len(record.history):
                raise TaskError("phone_activity_record_unavailable", "this step cannot be reviewed")
            if self._review_revision(record) != revision:
                raise TaskError("phone_activity_revision_conflict", "another review changed this record")
            reviews = dict(record.step_reviews or {})
            note = summary_text(note)[:240]
            if judgment or note:
                reviews[str(step)] = {"judgment": judgment, "note": note}
            else:
                reviews.pop(str(step), None)
            self.service._save(replace(record, step_reviews=reviews or None))
        return {"item": self.detail(record_id)}

    def _screenshot_path(self, record, step, filenames):
        if (record.screen_read or record.proactive or record.state not in ARCHIVED_STATES
                or not _TASK_ID.fullmatch(record.task_id) or not 1 <= step <= len(record.history)):
            return None
        for suffix in (".png", ".jpg"):
            name = f"{record.task_id}-{step - 1}{suffix}"
            if name in filenames:
                return self.app.runtime.data_root / "phone" / name
        return None

    def _screenshot_names(self):
        try:
            return {path.name for path in (self.app.runtime.data_root / "phone").iterdir()}
        except OSError:
            return set()

    def screenshot(self, record_id, step):
        if _TASK_ID.fullmatch(record_id) is None:
            raise TaskError("phone_activity_screenshot_unavailable", "the phone screenshot is unavailable")
        record = self.service._read(record_id)
        if (record is None or record.task_id != record_id or record.archive_removed
                or record.archive_context_key not in ("", self.context.key)
                or not self.context.same_window(TaskContext.restore(json.loads(record.context_json)))
                or not any(item.get("step") == step and item.get("observation") for item in record.history)):
            raise TaskError("phone_activity_screenshot_unavailable", "the phone screenshot is unavailable")
        try:
            path = self._screenshot_path(record, step, self._screenshot_names())
            if path is not None and path.resolve() == self.app.runtime.data_root.resolve() / "phone" / path.name:
                with path.open("rb") as stream:
                    data = stream.read(MAX_IMAGE_BYTES + 1)
                if len(data) <= MAX_IMAGE_BYTES:
                    with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as picture:
                        if picture.width * picture.height <= MAX_IMAGE_PIXELS:
                            picture.thumbnail((900, 1600), Image.Resampling.LANCZOS)
                            output = BytesIO()
                            picture.convert("RGB").save(output, format="JPEG", quality=85)
                            return {"data_url": "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")}
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
        raise TaskError("phone_activity_screenshot_unavailable", "the phone screenshot is unavailable")

    def _rows(self, states, *, start=None, end=None, before=""):
        scope = self.context.scope
        sql = _RECEIPT_SQL + " AND json_extract(value, '$.state') IN (" + ",".join("?" for _ in states) + ")"
        params = [QUEUE_PREFIX, QUEUE_PREFIX + "\uffff", scope.bot_id, scope.session_id,
                  self.context.key, self.context.key, *states]
        if start is not None:
            sql += " AND clock >= julianday(?)"
            params.append(start.astimezone(timezone.utc).isoformat())
        if end is not None:
            sql += " AND clock < julianday(?)"
            params.append(end.astimezone(timezone.utc).isoformat())
        cursor = None
        if before:
            row = self.app.runtime.read_one(sql + " AND key = ?", (*params, QUEUE_PREFIX + before))
            if row is None or row["clock"] is None or not self._record(row["value"]):
                raise TaskError("phone_activity_cursor_invalid", "the diary page has changed")
            cursor = (row["clock"], row["clock"], row["key"])
        while True:
            boundary = " AND (clock < ? OR (clock = ? AND key < ?))" if cursor else ""
            rows = self.app.runtime.read_all(sql + boundary + " AND clock IS NOT NULL "
                                            "ORDER BY clock DESC, key DESC LIMIT 48",
                                            (*params, *(cursor or ())))
            for row in rows:
                record = self._record(row["value"])
                if record is not None:
                    yield record
            if len(rows) < 48:
                return
            cursor = (rows[-1]["clock"], rows[-1]["clock"], rows[-1]["key"])

    def _public(self, record, *, steps=False, screenshots=()):
        history = record.history
        last = history[-1] if history else {}
        at = record.finished_at or record.notice_at or last.get("at") or record.created_at
        day = datetime.fromisoformat(at).astimezone(self.zone).date().isoformat()
        scheduled = record.proactive or {}
        verified = sum(bool(item.get("ok") and item.get("skill_verified")) for item in history)
        saved_steps = verified if record.state == "done" and not record.shopping else 0
        reused = sum(bool(item.get("ok") and item.get("skill_verified") and item.get("skill_reused"))
                     for item in history)
        review = record.review or summarize_steps(history)
        actions = [item for item in history if item.get("ok") and
                   item.get("action", {}).get("kind") not in (None, "done", "fail")]
        doing = record.doing
        if not doing and actions:
            verbs = dict.fromkeys(_ACTIONS.get(item["action"]["kind"], "操作") for item in actions)
            doing = ("已提交" if len(actions) == 1 and scheduled else "执行了") + "、".join(verbs)
        if not doing and record.screen_read and last:
            doing = "查看了当前手机画面"
        detail = summary_text(last.get("detail"))
        checkout_reviewed = bool(getattr(record, "checkout_reviewed_at", ""))
        if record.state == "done":
            reason = (summary_text(record.notice) if detail in ("", "完成") or record.outcome == "phone_order_paid"
                      else detail)
        elif last.get("action", {}).get("kind") == "fail" and last.get("code") == record.outcome:
            reason = detail
        elif checkout_reviewed:
            reason = "交办人已核对订单记录"
        else:
            reason = _REASONS.get(record.outcome) or summary_text(record.notice)
        result = {
            "id": record.task_id, "date": day, "at": at, "starts_at": record.next_at if record.step == 0 else "",
            "goal": summary_text(record.goal), "title": summary_text(scheduled.get("title")),
            "package": scheduled.get("package") or next((
                item["action"]["package"] for item in reversed(actions)
                if item["action"].get("package") and item["action"]["kind"] == "launch"), ""),
            "source": "calendar" if scheduled else "screen" if record.screen_read else "request",
            "state": self._state(record), "running": bool(record.inflight_at), "step": record.step,
            "checkout_reviewed": checkout_reviewed,
            "code": record.outcome, "reason": reason, "doing": summary_text(doing),
            "learned": summary_text(record.learned), "verified": verified, "saved_steps": saved_steps,
            "reused": reused, "ineffective": len(review["ineffective"]),
            "manually_reviewed": len(record.step_reviews or {}),
            "review": {key: review[key] for key in ("ineffective", "unconfirmed", "latest_progress")},
            "phase": _PHASES.get(record.phase, "") if record.inflight_at else "",
        }
        if steps:
            result["notice_status"] = self.service.notice_status(record, self.now)
            result["review_revision"] = self._review_revision(record) if record.state in ARCHIVED_STATES else ""
            result["steps"] = [{
                "number": number,
                "label": _ACTIONS.get(item.get("action", {}).get("kind"), "操作"),
                "at": item.get("at", ""), "ok": bool(item.get("ok")),
                "verified": bool(item.get("skill_verified")), "code": item.get("code", ""),
                "effect": (item.get("assessment") or {}).get("effect", ""),
                "evidence": (NO_PROGRESS_CODES.get(item.get("code")) or
                             summary_text((item.get("assessment") or {}).get("evidence"))),
                "decision": summary_text(item["action"].get("reason")),
                "receipt": summary_text(item.get("detail")),
                "judgment": step_judgment(item),
                "manual": (record.step_reviews or {}).get(str(number)),
                "screenshot": bool(item.get("observation") and self._screenshot_path(record, number, screenshots)),
            } for number, item in enumerate(history, 1)]
            result["order_checks"] = [
                {"at": check["at"], "phase": _CHECK_PHASES[check["phase"]],
                 "reason": _CHECK_REASONS.get(check["code"]) or _REASONS.get(check["code"]) or "无法完成本次核对",
                 "code": check["code"]}
                for item in history for check in item.get("order_checks", ())
            ]
        return result

    def overview(self, settings):
        start = datetime.combine(self.today, time.min, self.zone)
        counts = {"total": 0, "done": 0, "failed": 0, "skipped": 0, "cancelled": 0, "uncertain": 0, "learned": 0}
        recent = []
        for record in self._rows(ARCHIVED_STATES, start=start, end=start + timedelta(days=1)):
            counts["total"] += 1
            counts[self._state(record)] += 1
            counts["learned"] += bool(record.learned or (record.review or {}).get("practices") or (
                record.state == "done" and not record.shopping
                and any(item.get("skill_verified") and item.get("ok") for item in record.history)))
            if len(recent) < 4:
                recent.append(self._public(record))
        current = next(self._rows(_ACTIVE), None)
        return {"counts": counts, "recent": recent, "current": self._public(current, steps=True) if current else None,
                "schedule": self.service.scheduled.status(self.context, settings, self.now)}

    def live(self):
        start = datetime.combine(self.today, time.min, self.zone)
        current = next(self._rows(_ACTIVE), None)
        latest = next(self._rows(ARCHIVED_STATES, start=start, end=start + timedelta(days=1)), None)
        return {"current": self._public(current, steps=True) if current else None,
                "latest": self._public(latest, steps=True, screenshots=self._screenshot_names()) if latest else None,
                "latest_today": latest.task_id if latest else ""}

    def skills(self):
        return {"items": self.service.skills.learned(self.context),
                "practices": self.service.skills.practices(self.context, managed=True)}

    def experience(self):
        start = datetime.combine(self.today - timedelta(days=29), time.min, self.zone)
        items = []
        for record in self._rows(ARCHIVED_STATES, start=start):
            item = self._public(record)
            if (item["learned"] or item["verified"] or item["ineffective"]
                    or item["review"]["latest_progress"] or item["review"]["unconfirmed"]):
                items.append(item)
            if len(items) == PAGE_SIZE:
                break
        return {"items": items, "practices": self.service.skills.practices(self.context),
                "ineffective_targets": self.service.skills.recent_ineffective_count(self.context, self.now)}

    def history(self, *, before="", day=""):
        start = datetime.combine(date.fromisoformat(day), time.min, self.zone) if day else None
        rows = list(islice(self._rows(ARCHIVED_STATES, start=start,
                                     end=start + timedelta(days=1) if start is not None else None,
                                     before=before), PAGE_SIZE + 1))
        screenshots = self._screenshot_names() if rows else ()
        items = [self._public(record, steps=True, screenshots=screenshots) for record in rows[:PAGE_SIZE]]
        return {"items": items, "before": items[-1]["id"] if len(rows) > PAGE_SIZE else ""}
