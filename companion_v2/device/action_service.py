"""Run one supervised phone step at a time for the original private requester."""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
import base64
import hashlib
import json
import logging
from pathlib import Path

from companion_v2.conversation.foreground import (BackgroundPromptTrigger, PromptRequest,
                                                   SealedForegroundContext)
from companion_v2.conversation.media.models import ImageDescriptor
from companion_v2.conversation.native_turns import foreground_busy
from companion_v2.delivery.history import HistoricalText
from companion_v2.delivery.media import payload_hash
from companion_v2.delivery.plan import DeliveryContent
from companion_v2.delivery.service import DeliveryRequest
from companion_v2.execution.models import (Lane, ProviderBinding, SideEffect, TaskContext, TaskDefinition,
    TaskError, TaskRegistration, TaskResult, TaskSpec, digest, encode, require, stamp)
from companion_v2.execution.runner import CAPACITY_REFUSALS, ExactTaskRunner
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import ScopeKind, SourceRef, VersionRef
from companion_v2.model_gateway.models import ModelTaskProfile
from companion_v2.model_gateway.service import BackgroundValidationError
from companion_v2.sources.privacy import redact_text
from companion_v2.storage.runtime import StorageWriterBusyError

from .adb import AdbClient, AdbError
from .annotate import annotate_screen, image_mime_type, image_size
from .calendar_use import CalendarPhoneUse, DEFERRED, SKIPPED
from .configuration import PhoneSettings, PhoneSettingsReader, load_settings
from .contact_context import QQ_PACKAGE, REQUESTER_QQ_SEARCH_TEXT, qq_contact_guidance
from .checkout import (CANCEL_COMMAND, CHECKOUT_OUTCOME_UNKNOWN, MEITUAN_CUTLERY_SUBMIT,
                       MEITUAN_PACKAGE, QUICK_APPROVAL, REVIEW_COMMAND, CheckoutDecision,
                       address_picker_visible, checkout_boundary, checkout_frame, checkout_pause_notice,
                       checkout_screenshot, checkout_semantic_proof, checkout_status_bar,
                       checkout_visible, meituan_checkout_proof, meituan_coupon_target,
                       meituan_cutlery_action, meituan_express_at, payment_package, payment_result,
                       recheck_checkout, tap_position)
from .decider import (INSTRUCTION, SCREEN_READ_INSTRUCTION, DecisionError, checkout_instruction,
                      decision_prompt, parse_decision, parse_recorded_decision)
from .prompt_image import PhonePromptImage
from .review import NAVIGATION_ACTIONS, PHONE_TASK_PREFIX, observed_app, summarize_steps
from .session import LAUNCH_SETTLE_SECONDS, PhoneAction, PhoneObservation, PhoneSession, PhoneStep, parse_action
from .skills import PhoneSkillMemory, SkillScreen, takeout_guidance

KIND = "phone.act"
OWNER = "device.phone"
NOTICE_OWNER = "phone.notice"
logger = logging.getLogger(__name__)
REVISED_TASK = "phone_task_revised"
QUEUE_PREFIX = PHONE_TASK_PREFIX
ARCHIVED_STATES = ("done", "failed", "skipped", "cancelled", "uncertain")
MAX_TASKS = 32
MAX_GOAL_CHARS = 500
STEP_TIMEOUT_SECONDS = 120
MAX_STEPS = 20
STEP_DELAY_SECONDS = 6.0
REPLAY_SETTLE_SECONDS = 1.5
PAYMENT_CHECK_INTERVAL = timedelta(seconds=3)
PAYMENT_CHECK_WINDOW = timedelta(seconds=45)
MAX_PAYMENT_CHECKS = 4
MAX_ORDER_CHECKS_PER_STEP = 8
TASK_LIFETIME_SECONDS = 7200
DECISION_RETRY_SECONDS = {
    "phone_decision_invalid": 2,
    "phone_screen_result_invalid": 2,
    "model_output_truncated": 2,
    "model_timeout": 5,
    "model_transport_failed": 5,
    "phone_model_rate_limited": 30,
}
CONTINUABLE_OUTCOMES = {"phone_exhausted", "phone_decision_invalid", "phone_model_failed",
                        "phone_model_rate_limited"}
NOTICE_LIFETIME = timedelta(minutes=5)
CHECKOUT_REVIEW_NOTICE = (
    "我还看不到这笔订单的付款结果。请先查看手机上的订单记录，核对后回复「"
    + REVIEW_COMMAND + "」。"
)
ROLE_INSTRUCTION = "按手机动作协议输出一个 JSON 对象。用角色口吻写 done 或 fail 的 reason。"
RECORD_INSTRUCTION = (
    '\n普通动作可以附 did 和 learned，分别写已确认的进度和新经验。confirm_checkout 只填结账协议字段。'
    '出现新经验时保留前文仍有用的观察。省略预测、凭据、账号、详细地址和联系方式。'
    '\n有上一步操作且当前画面能够核实时，加 previous_step，'
    '其中 effect 为 progress 或 no_progress，evidence 写当前画面上能核对的依据。'
    '打开错误门店的店内搜索、等待错误范围内的内容、把输入框里的文字当结果，都属于 no_progress。'
    '如果上一步已验证一条可复用的导航路径，可以在 previous_step 内加 '
    'practice 对象，condition 写界面条件，method 写已成功的通用操作。'
    '同一界面条件下如果之前验证过一条无效路径，可附 avoid 对象，其中 step 为那一步的编号，'
    'method 写应避开的通用操作。'
    '省略具体联系人、商品、坐标和任何提交、发送、付款操作。无法核实时省略 previous_step。'
)
SCREEN_CAPTURE_ERRORS = {
    "adb_screen_off": "我没能确认屏幕亮起，这次没读到新画面。请点亮手机后再让我看一次。",
    "adb_unlock_required": "我还没能确认手机已解锁。麻烦在手机上解一下锁。",
    "adb_no_device": "我没连上已授权的手机，可以在「手机使用」里看一下连接。",
    "adb_multiple_devices": "现在连了几台手机，先在「手机使用」里选一下要用的那台。",
    "adb_timeout": "手机这次没及时回应，可以在「手机使用」里看一下连接。",
    "adb_screenshot_secure": "这个页面禁止截屏，我看不到里面的内容。",
}


def phone_profile(provider, *, max_output_tokens=1024):
    return ModelTaskProfile(KIND, Lane.BACKGROUND, provider,
        "按当前屏幕做一步手机操作决定；只输出一个 JSON 动作。",
        max_output_tokens=max_output_tokens, timeout_seconds=STEP_TIMEOUT_SECONDS,
        capabilities=("text", "image"))


@dataclass(frozen=True)
class PhoneTaskRecord:
    task_id: str
    context_json: str
    goal: str
    state: str
    step: int
    max_steps: int
    history: tuple[dict, ...]
    created_at: str
    next_at: str
    expires_at: str
    inflight_at: str = ""
    outcome: str = ""
    shopping: bool = False
    checkout: dict | None = None
    notice: str = ""
    resume_checkout: bool = False
    screen_read: bool = False
    notice_at: str = ""
    proactive: dict | None = None
    doing: str = ""
    learned: str = ""
    finished_at: str = ""
    local_date: str = ""
    archive_context_key: str = ""
    phase: str = ""
    archive_removed: bool = False
    checkout_reviewed_at: str = ""
    review: dict | None = None
    step_reviews: dict | None = None
    decision_retry: bool = False
    continued_from: str = ""

    def decision_identity(self, step):
        identity = [self.task_id, step]
        if self.decision_retry:
            identity.append("fresh-screen")
        return identity

    @property
    def public_state(self):
        return "uncertain" if self.outcome == CHECKOUT_OUTCOME_UNKNOWN else self.state

    @property
    def payment_started(self):
        checkout = self.checkout or {}
        return bool(checkout.get("payment_started_at") or checkout.get("meituan_stage"))

    def document(self) -> dict:
        value = {"version": 1, "task_id": self.task_id, "context": json.loads(self.context_json),
                 "goal": self.goal, "state": self.state, "step": self.step,
                 "max_steps": self.max_steps, "history": list(self.history),
                 "created_at": self.created_at, "next_at": self.next_at,
                 "expires_at": self.expires_at}
        if self.inflight_at:
            value["inflight_at"] = self.inflight_at
        if self.outcome:
            value["outcome"] = self.outcome
        if self.shopping:
            value["shopping"] = True
        if self.checkout is not None:
            value["checkout"] = self.checkout
        if self.notice:
            value["notice"] = self.notice
        if self.notice_at:
            value["notice_at"] = self.notice_at
        if self.resume_checkout:
            value["resume_checkout"] = True
        if self.screen_read:
            value["screen_read"] = True
        if self.decision_retry:
            value["decision_retry"] = True
        if self.continued_from:
            value["continued_from"] = self.continued_from
        if self.archive_removed:
            value["archive_removed"] = True
        for field in ("proactive", "doing", "learned", "finished_at", "local_date", "archive_context_key", "phase",
                      "checkout_reviewed_at", "review", "step_reviews"):
            item = getattr(self, field)
            if item:
                value[field] = item
        return value

    @classmethod
    def parse(cls, value: dict) -> "PhoneTaskRecord":
        required = {"version", "task_id", "context", "goal", "state", "step", "max_steps",
                    "history", "created_at", "next_at", "expires_at"}
        optional = {"decision_retry", "continued_from", "inflight_at", "outcome", "shopping",
                    "checkout", "notice", "notice_at",
                    "resume_checkout", "screen_read", "proactive", "doing", "learned", "finished_at",
                    "local_date", "archive_context_key", "phase", "archive_removed", "checkout_reviewed_at",
                    "review", "step_reviews"}
        if type(value) is not dict or set(value) - (required | optional) or not required <= set(value):
            raise ValueError("stored phone task has an unexpected shape")
        if value["version"] != 1 or value["state"] not in ("active", "awaiting_confirmation", *ARCHIVED_STATES):
            raise ValueError("stored phone task has an unknown version or state")
        proactive = value.get("proactive")
        if proactive is not None and (not isinstance(proactive, dict) or not
                {"id", "sequence", "start", "end", "package", "device"} <= proactive.keys()):
            raise ValueError("stored scheduled phone task is incomplete")
        if not isinstance(value["history"], list) or any(
                not isinstance(item, dict) or not isinstance(item.get("action"), dict) for item in value["history"]):
            raise ValueError("stored phone receipts have an unexpected shape")
        return cls(str(value["task_id"]), json.dumps(value["context"], ensure_ascii=False, sort_keys=True),
                   str(value["goal"]), str(value["state"]), int(value["step"]), int(value["max_steps"]),
                   tuple(value["history"]), str(value["created_at"]), str(value["next_at"]),
                   str(value["expires_at"]), str(value.get("inflight_at") or ""),
                   str(value.get("outcome") or ""), value.get("shopping") is True,
                   value.get("checkout"), str(value.get("notice") or ""),
                   value.get("resume_checkout") is True, value.get("screen_read") is True,
                   str(value.get("notice_at") or ""), proactive,
                   str(value.get("doing") or ""), str(value.get("learned") or ""),
                   str(value.get("finished_at") or ""), str(value.get("local_date") or ""),
                   str(value.get("archive_context_key") or ""), str(value.get("phase") or ""),
                   value.get("archive_removed") is True, str(value.get("checkout_reviewed_at") or ""),
                   value.get("review"), value.get("step_reviews"),
                   decision_retry=value.get("decision_retry") is True,
                   continued_from=str(value.get("continued_from") or ""))


class PhoneActionService:
    def __init__(self, runtime, *, notify=None, settings_reader=None,
                 client_factory=None) -> None:
        self.runtime = runtime
        self.notify = notify or (lambda: None)
        # A caller-supplied reader is for tests; production attaches the
        # configuration service and reads the role group through the task context.
        self._settings_reader = settings_reader
        self._client_factory = client_factory
        self.skills = PhoneSkillMemory(runtime)
        self.scheduled = CalendarPhoneUse(self)
        self.pending: dict[str, PhoneTaskRecord] = {}
        self._workers: dict[str, asyncio.Task] = {}
        self._settled_steps = set()
        self._observing_steps: set[str] = set()
        self.runner = None
        self.tasks = self.gateway = self.app = None
        self._closed = False
        self.registrations = (TaskRegistration(TaskDefinition(
            KIND, OWNER, KIND, Lane.BACKGROUND, side_effect=SideEffect.LOCAL,
            binding=ProviderBinding(OWNER, "local", "1", "phone-1"),
            timeout_seconds=STEP_TIMEOUT_SECONDS, max_attempts=1, concurrency=1), self.validate),)

    # -- lifecycle -----------------------------------------------------

    def attach(self, app):
        self.app, self.tasks, self.gateway = app, app.tasks, app.gateway
        if self._settings_reader is None:
            self._settings_reader = PhoneSettingsReader(app.configuration,
                                                        fallback_root=self.runtime.data_root)
        self.runner = ExactTaskRunner(self.tasks, frozenset({KIND}), self.generate,
                                      waiting=app.background_waiting)
        return self

    # -- settings and records ------------------------------------------

    def settings(self, context) -> PhoneSettings:
        if self._settings_reader is None or self.tasks is None:
            return load_settings(self.runtime.data_root)
        return self._settings_reader.read(context, self.tasks.now())

    def available(self, context) -> bool:
        """The reply tool is offered only where a task could actually run."""
        if context is None or context.scope.kind is not ScopeKind.PRIVATE:
            return False
        try:
            settings = self.settings(context)
        except (ValueError, TaskError):
            return False
        return settings.enabled and settings.permits(context)

    def _key(self, task_id: str) -> str:
        return QUEUE_PREFIX + task_id

    def _read(self, task_id: str) -> PhoneTaskRecord | None:
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (self._key(task_id),))
        if row is None:
            return None
        try:
            return PhoneTaskRecord.parse(json.loads(row["value"]))
        except (TypeError, ValueError):
            return None

    def _records(self) -> tuple[PhoneTaskRecord, ...]:
        prefix = QUEUE_PREFIX
        rows = self.runtime.read_all(
            """SELECT value FROM runtime_metadata WHERE key >= ? AND key < ? AND json_valid(value)
               AND (json_extract(value, '$.archive_removed') IS NOT 1 OR json_extract(value, '$.notice_at') IS NOT NULL)
               ORDER BY CASE WHEN json_extract(value, '$.state') IN ('active', 'awaiting_confirmation')
                        THEN CASE WHEN json_type(value, '$.proactive') = 'object' THEN 1 ELSE 0 END
                        ELSE 2 END, json_extract(value, '$.created_at') DESC LIMIT ?""",
            (prefix, prefix + "\uffff", MAX_TASKS))
        return self._parse_records(rows)

    @staticmethod
    def _parse_records(rows) -> tuple[PhoneTaskRecord, ...]:
        records = []
        for row in rows:
            try:
                records.append(PhoneTaskRecord.parse(json.loads(row["value"])))
            except (TypeError, ValueError):
                continue
        return tuple(records)

    def current_notice_keys(self, source_refs: set[str]) -> set[str]:
        """Only the current notice is retained when a phone task advances."""
        if not source_refs:
            return set()
        keys = tuple(self._key(task_id) for task_id in source_refs)
        placeholders = ", ".join("?" for _ in keys)
        rows = self.runtime.read_all(
            f"SELECT value FROM runtime_metadata WHERE key IN ({placeholders})", keys)
        return {self._notice_key(record) for record in self._parse_records(rows) if record.notice and not record.archive_removed}

    def _save(self, record: PhoneTaskRecord) -> bool:
        if record.state in ARCHIVED_STATES and record.review is None and not record.archive_removed:
            record = replace(record, review=summarize_steps(record.history))
        value = json.dumps(record.document(), ensure_ascii=False, sort_keys=True)
        with self.runtime.transaction() as connection:
            cursor = connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                WHERE (json_extract(runtime_metadata.value, '$.archive_removed') IS NOT 1
                       OR json_extract(excluded.value, '$.archive_removed') = 1)
                  AND (json_extract(runtime_metadata.value, '$.outcome') IS NOT ?
                       OR json_extract(excluded.value, '$.outcome') IS ?)""",
                (self._key(record.task_id), value, REVISED_TASK, REVISED_TASK))
            return cursor.rowcount == 1

    def remove_archive(self, context, identifiers, at):
        with self.runtime.transaction():
            for identifier in identifiers:
                record = self._read(identifier)
                if (record is None or record.state not in ARCHIVED_STATES
                        or record.archive_context_key not in ("", context.key)
                        or not context.same_window(TaskContext.restore(json.loads(record.context_json)))):
                    raise TaskError("phone_activity_record_unavailable", "an original phone record is unavailable")
                if record.archive_removed:
                    continue
                keep_notice = bool(record.notice and record.notice_at
                                   and at < datetime.fromisoformat(record.notice_at) + NOTICE_LIFETIME)
                # Keep the task identity so a deleted calendar occurrence or read request cannot run twice.
                self._save(replace(record, goal="", history=(), doing="", learned="", proactive=None, review=None,
                                   step_reviews=None,
                                   shopping=False, checkout=None, resume_checkout=False, archive_removed=True,
                                   notice=record.notice if keep_notice else "",
                                   notice_at=record.notice_at if keep_notice else ""))
        return list(identifiers)

    def _progress(self, record, phase):
        with self.runtime.transaction():
            current = self._read(record.task_id)
            if (current is None or current.state != "active" or current.step != record.step
                    or current.inflight_at != record.inflight_at):
                raise TaskError("phone_task_changed", "the phone task changed during its step")
            updated = replace(record, phase=phase)
            self._save(updated)
        return updated

    @staticmethod
    def scheduled_id(role, item):
        return "phone-plan-" + digest([role, item["id"], item["sequence"]])[:32]

    def create_scheduled(self, context, item, activity, settings, at):
        identifier = self.scheduled_id(self.app.calendar.records.role_key(context), item)
        with self.runtime.transaction():
            if self._read(identifier) is not None:
                return False
            window = {key: item[key] for key in ("id", "sequence", "title", "start", "end")}
            window.update(package=activity.package, device=self.scheduled.device_key(settings))
            record = PhoneTaskRecord(identifier, encode(context), activity.goal, "active", 0,
                                     min(2, settings.max_steps), (), stamp(at), stamp(at), item["end"],
                                     proactive=window, archive_context_key=context.key)
            self._save(record)
        return True

    def _validate_scheduled(self, record, context, settings, at):
        if not settings.enabled:
            raise TaskError("phone_disabled", "the phone channel was disabled")
        if not settings.permits(context):
            raise TaskError("phone_subject_denied", "the original private window is no longer allowed")
        self.scheduled.validate(record, context, settings, at)

    def _finish_scheduled_step(self, record, *, code):
        now = self.tasks.now()
        current = self._read(record.task_id)
        if current is None or current.state != "active" or current.step != record.step:
            return
        if code in DEFERRED and now < datetime.fromisoformat(current.expires_at):
            self._save(replace(current, inflight_at="", phase="", outcome=code,
                               next_at=stamp(now + timedelta(seconds=15))))
            return
        self._finish(current, state="skipped" if code in SKIPPED or code in DEFERRED else "failed", code=code)

    # -- creation ------------------------------------------------------

    def create_screen_read(self, context: TaskContext, question: str, *, request_id: str) -> dict:
        if not request_id:
            raise TaskError("phone_screen_request_invalid", "a screen read needs its original message ID")
        return self.create(context, question, max_steps=1, screen_request_id=request_id)

    def _unreviewed_checkout(self, context):
        rows = self.runtime.read_all("""SELECT value FROM runtime_metadata
            WHERE key >= ? AND key < ? AND json_valid(value)
            AND json_extract(value, '$.outcome') = ?
            AND json_extract(value, '$.checkout_reviewed_at') IS NULL
            AND json_extract(value, '$.context.audience.scope.session_id') = ?
            AND json_extract(value, '$.context.audience.scope.bot_id') = ?
            ORDER BY json_extract(value, '$.created_at') DESC""",
            (QUEUE_PREFIX, QUEUE_PREFIX + "\uffff", CHECKOUT_OUTCOME_UNKNOWN,
             context.scope.session_id, context.scope.bot_id))
        for row in rows:
            try:
                record = PhoneTaskRecord.parse(json.loads(row["value"]))
                if context.same_window(TaskContext.restore(json.loads(record.context_json))):
                    return record
            except (KeyError, TypeError, ValueError):
                continue
        return None

    def review_checkout(self, context, *, received_at):
        """Record a review by the original private requester."""
        now = self.tasks.now()
        require(self.tasks.check_context_access(context, action=KIND, observed_at=now))
        with self.runtime.transaction():
            record = self._unreviewed_checkout(context)
            if (record is None or received_at <
                    datetime.fromisoformat(record.finished_at or record.notice_at or record.created_at)):
                raise TaskError("phone_checkout_review_unavailable", "no matching checkout needs review")
            self._save(replace(record, checkout_reviewed_at=stamp(now)))

    def create(self, context: TaskContext, goal: str, *, delay_minutes: int | None = None,
               max_steps: int | None = None, shopping: bool = False, resume_checkout: bool = False,
               screen_request_id: str = "", revise_current: bool = False,
               continue_previous: bool = False) -> dict:
        if context.scope.kind is not ScopeKind.PRIVATE or context.audience.recipients != (context.actor.subject,):
            raise TaskError("phone_private_required", "a phone task belongs to one private window")
        goal = (goal or "").strip()
        if not goal or len(goal) > MAX_GOAL_CHARS:
            raise TaskError("phone_goal_invalid", "a phone goal needs 1 to 500 characters")
        settings = self.settings(context)
        if not settings.enabled:
            raise TaskError("phone_disabled", "the phone channel is not enabled for this role")
        if not settings.permits(context):
            raise TaskError("phone_subject_denied", "this window is not in the phone allowlist")
        steps = settings.max_steps if max_steps is None else int(max_steps)
        if not 1 <= steps <= settings.max_steps:
            raise TaskError("phone_steps_invalid", "requested steps exceed the configured budget")
        delay = int(delay_minutes or 0)
        if not 0 <= delay <= 1440:
            raise TaskError("phone_delay_invalid", "phone task delay must be within one day")
        now = self.tasks.now() if self.tasks is not None else datetime.now().astimezone()
        if self.tasks is not None:
            # Refuse at registration instead of retrying a task whose steps can
            # never be authorized; the step still rechecks this boundary.
            require(self.tasks.check_context_access(context, action=KIND, observed_at=now))
        screen_read = bool(screen_request_id)
        identity = [context.key, "screen-read", screen_request_id] if screen_read else [context.key, goal, stamp(now)]
        identifier = "phone-" + digest(identity)[:32]
        record = PhoneTaskRecord(
            identifier, json.dumps(json.loads(encode(context)), ensure_ascii=False, sort_keys=True),
            goal, "active", 0, steps, (), stamp(now),
            stamp(now + timedelta(minutes=delay)),
            stamp(now + timedelta(minutes=delay, seconds=TASK_LIFETIME_SECONDS)),
            shopping=shopping or resume_checkout, resume_checkout=resume_checkout, screen_read=screen_read,
            archive_context_key=context.key)
        with self.runtime.transaction():
            prior = self._read(identifier) if screen_read else None
            if prior is not None:
                record = prior
            else:
                records = tuple(item for item in self._records()
                                if not item.proactive and datetime.fromisoformat(item.expires_at) > now)
                revised_task_id = ""
                if continue_previous:
                    record = self._continue_previous(record, context, records)
                    revise_current = resume_checkout = False
                elif revise_current:
                    record, revised_task_id = self._revise_current(
                        record, context, records, now, keep_delay=delay_minutes is None,
                        max_steps=settings.max_steps if max_steps is None else None,
                    )
                if record.shopping and self._unreviewed_checkout(context) is not None:
                    raise TaskError("phone_checkout_review_required", CHECKOUT_REVIEW_NOTICE)
                previous = None
                if resume_checkout and not revise_current:
                    previous = next((item for item in records if item.shopping
                                     and context.same_window(TaskContext.restore(json.loads(item.context_json)))), None)
                if any(item.state == "active" or (item.state == "awaiting_confirmation"
                       and item is not previous and not screen_read)
                       for item in records if item.task_id != revised_task_id):
                    raise TaskError("phone_busy", "the phone already has an active task or checkout")
                if resume_checkout and not revise_current:
                    if previous is None or previous.state not in ("awaiting_confirmation", "failed", "uncertain"):
                        raise TaskError("phone_checkout_unavailable", "没有可从当前结账页接续的手机订单。")
                    if previous.state == "awaiting_confirmation":
                        self._save(replace(previous, state="cancelled", checkout=None, notice="",
                                           outcome="phone_checkout_revised", finished_at=stamp(now)))
                self._save(record)
        self.notify()
        result = {"task_id": record.task_id, "state": record.state, "goal": record.goal,
                  "max_steps": record.max_steps, "starts_at": record.next_at}
        if record.continued_from:
            result["continued"] = True
        if revise_current:
            result["revised"] = True
        return result

    @staticmethod
    def _continue_previous(draft, context, records):
        # Inspect the latest task first. A newer cancellation or completion closes the old request.
        previous = next((item for item in records if not item.screen_read
                         and context.same_window(TaskContext.restore(json.loads(item.context_json)))), None)
        if previous and previous.state == "active":
            raise TaskError("phone_busy", "原手机任务仍在进行。")
        if previous and previous.state == "awaiting_confirmation":
            raise TaskError("phone_checkout_pending", "订单正在等待单独确认。")
        recheck = bool(previous and previous.shopping and previous.outcome == "phone_checkout_changed")
        if (previous is None or previous.state != "failed" or not (recheck or previous.outcome in CONTINUABLE_OUTCOMES)
                or not previous.goal or previous.checkout or previous.inflight_at or draft.screen_read
                or any(item.get("code") == "phone_action_started" for item in previous.history)):
            raise TaskError("phone_continuation_unavailable", "当前私聊没有可接续的手机任务。")
        checkout = previous.shopping and (recheck or previous.resume_checkout or draft.resume_checkout
                                          or any(item.get("address_picker") for item in previous.history[-4:]))
        return replace(draft, task_id="phone-" + digest([previous.task_id, draft.task_id, "continue"])[:32],
                       continued_from=previous.task_id, goal=previous.goal, shopping=previous.shopping,
                       max_steps=min(draft.max_steps, previous.max_steps), resume_checkout=checkout)

    def _continuation_hint(self, record):
        if not record.continued_from or record.step:
            return ""
        previous = self._read(record.continued_from)
        hint = "\n接续之前中断的同一目标。先核对当前画面和已有结果，只做尚缺的步骤，避免重复添加、发送或提交。"
        if previous and previous.history:
            last = previous.history[-1]
            status = "命令已执行，结果需核实" if last.get("ok") else "未成功"
            hint += f"上次共 {previous.step} 步，最后动作 {last['action'].get('kind')}（{status}）。"
            progress = (previous.review or {}).get("latest_progress")
            if progress:
                hint += "上次确认的进展（仅供比对）：" + encode(progress["evidence"])
        return hint

    def _revise_current(self, draft, context, records, now, *, keep_delay, max_steps):
        previous = next((item for item in records
                         if item.state in ("active", "awaiting_confirmation") and not item.screen_read
                         and context.same_window(TaskContext.restore(json.loads(item.context_json)))), None)
        if previous is None:
            raise TaskError("phone_revision_unavailable", "当前私聊没有待修改的手机任务。")
        checkout = previous.checkout or {}
        action_started = previous.history and previous.history[-1].get("code") == "phone_action_started"
        if (checkout.get("payment_started_at") or checkout.get("meituan_stage")
                or (checkout.get("approved") and action_started)):
            raise TaskError("phone_checkout_in_progress", "原订单已进入付款核对，请先等核对结果。")

        next_at = draft.next_at
        expires_at = draft.expires_at
        if keep_delay and previous.step == 0 and previous.next_at > next_at:
            next_at = previous.next_at
            expires_at = previous.expires_at
        updated = replace(
            draft, task_id="phone-" + digest([previous.task_id, draft.task_id, "revision"])[:32],
            shopping=previous.shopping or draft.shopping,
            next_at=next_at, expires_at=expires_at,
            max_steps=min(previous.max_steps, max_steps) if max_steps is not None else draft.max_steps,
        )
        self._save(replace(previous, state="cancelled", checkout=None, notice="", notice_at="",
                           outcome=REVISED_TASK, finished_at=stamp(now), phase=""))
        return updated, previous.task_id

    def cancel(self, task_id: str) -> bool:
        with self.runtime.transaction():
            record = self._read(task_id)
            if record is None or record.payment_started or record.state not in ("active", "awaiting_confirmation"):
                return False
            self._finish(record, state="cancelled", code="phone_cancelled")
        return True

    def status(self, context, task_id):
        record = self._read(task_id) if isinstance(task_id, str) and len(task_id) <= 64 else None
        if record is None or TaskContext.restore(json.loads(record.context_json)).key != context.key:
            raise TaskError("phone_task_unavailable", "no phone task belongs to this private route")
        notice = record.notice
        if record.public_state == "uncertain":
            notice = ("已登记交办人核对过订单记录。" if record.checkout_reviewed_at else CHECKOUT_REVIEW_NOTICE)
        return {"task_id": record.task_id, "state": record.public_state, "step": record.step,
                "max_steps": record.max_steps, "code": record.outcome, "notice": notice,
                "learned": record.learned, "review": record.review or summarize_steps(record.history),
                "reused_steps": sum(bool(item.get("skill_reused") and item.get("skill_verified"))
                                    for item in record.history)}

    def answer_checkout(self, context, token, *, approve, received_at=None):
        now = self.tasks.now()
        require(self.tasks.check_context_access(context, action=KIND, observed_at=now))
        with self.runtime.transaction():
            matching = []
            for record in self._records():
                checkout = record.checkout
                if record.state != "awaiting_confirmation" or not checkout:
                    continue
                if token is not None and checkout["token"] != token:
                    continue
                original = TaskContext.restore(json.loads(record.context_json))
                if (not context.same_window(original)
                        or datetime.fromisoformat(checkout["expires_at"]) <= now):
                    continue
                if token is None:
                    receipt = self.runtime.read_one("""SELECT delivered_at FROM background_deliveries
                        WHERE owner = ? AND origin_key = ? AND state = 'delivered'
                        AND json_extract(request_json, '$.logical_key') = ?""",
                        (NOTICE_OWNER, context.key, self._notice_key(record)))
                    if (receipt is None or not receipt["delivered_at"] or received_at is None
                            or datetime.fromisoformat(receipt["delivered_at"]) > received_at):
                        continue
                matching.append(record)
            if len(matching) == 1:
                record = matching[0]
                if approve and not self.available(context):
                    raise TaskError("phone_disabled", "the phone channel is disabled")
                self._save(replace(record, state="active" if approve else "cancelled",
                                   next_at=stamp(now), notice="",
                                   finished_at="" if approve else stamp(now),
                                   outcome="" if approve else "phone_checkout_declined",
                                   checkout={**record.checkout, "approved": stamp(now)} if approve else None))
                self.notify()
                return
        raise TaskError("phone_checkout_unavailable", "there is no matching unexpired checkout")

    def _notice_record(self, request):
        record = self._read(request.source_ref)
        if (record is None or not record.notice or not self.available(request.context)
                or request.logical_key != self._notice_key(record)
                or TaskContext.restore(json.loads(record.context_json)) != request.context):
            raise TaskError("phone_notice_unavailable", "the original private phone notice is unavailable")
        return record

    @outcome
    def delivery_content(self, request, at):
        record = self._notice_record(request)
        if record.state == "awaiting_confirmation" and datetime.fromisoformat(record.checkout["expires_at"]) <= at:
            raise TaskError("phone_notice_expired", "the original checkout expired")
        return self._notice_content(record, request.context)

    @outcome
    def history_text(self, request, at):
        record = self._notice_record(request)
        if record.archive_removed:
            raise TaskError("phone_notice_unavailable", "the original private phone notice was removed")
        picture = self._notice_picture(record, request.context)
        if picture is None:
            return HistoricalText(record.notice)
        _, source, descriptor = picture
        manifest = json.loads(encode({"source": source, "parent": source, "descriptor": descriptor}))
        return HistoricalText(record.notice, image_manifests=(manifest,))

    @staticmethod
    def _checkout_picture(task_id, step, descriptor):
        identifier = "phone-checkout-" + digest([task_id, step, descriptor.content_hash])[:32]
        suffix = ".jpg" if descriptor.mime_type == "image/jpeg" else ".png"
        return identifier, identifier + suffix

    def _notice_picture(self, record, context):
        picture = record.checkout.get("screenshot") if record.state == "awaiting_confirmation" else None
        if picture is None:
            return None
        try:
            descriptor = ImageDescriptor(**picture["descriptor"])
            identifier, filename = self._checkout_picture(record.task_id, record.step, descriptor)
            source = SourceRef(identifier, OWNER, context.scope, VersionRef(identifier, 1),
                               datetime.fromisoformat(picture["issued_at"]))
        except (TypeError, KeyError, ValueError, TaskError) as error:
            raise TaskError("phone_checkout_screenshot_unavailable", "the original checkout screenshot is unavailable") from error
        return filename, source, descriptor

    def _notice_content(self, record, context):
        picture = self._notice_picture(record, context)
        if picture is None:
            return DeliveryContent(record.notice)
        filename, source, descriptor = picture
        try:
            with (Path(self.runtime.data_root) / "phone" / filename).open("rb") as stream:
                data = stream.read(descriptor.byte_count + 1)
            image = PhonePromptImage(source, source, descriptor, base64.b64encode(data).decode("ascii"))
        except (OSError, TypeError, ValueError, TaskError) as error:
            raise TaskError("phone_checkout_screenshot_unavailable", "the original checkout screenshot is unavailable") from error
        return DeliveryContent(record.notice, (image,))

    def _queue_notice(self, record, at):
        if self.app is None or record.proactive or not record.notice or not record.notice_at:
            return
        issued = datetime.fromisoformat(record.notice_at)
        deadline = issued + NOTICE_LIFETIME
        if at >= deadline:
            if record.archive_removed:
                self._save(replace(record, notice="", notice_at=""))
            return
        key = self._notice_key(record)
        if self.app.outbound.contains("outbound-" + digest([NOTICE_OWNER, key])):
            return
        context = TaskContext.restore(json.loads(record.context_json))
        try:
            content = self._notice_content(record, context)
        except TaskError as error:
            logger.warning("Phone notice will be sent as text: %s", error.code)
            checkout = {key: value for key, value in record.checkout.items() if key != "screenshot"}
            record = replace(record, checkout=checkout)
            self._save(record)
            content = DeliveryContent(record.notice)
        request = DeliveryRequest(NOTICE_OWNER, key,
                                  context, record.task_id, payload_hash(content.text, content.images),
                                  issued, deadline)
        result = self.app.outbound.queue(request)
        if result.failure:
            logger.warning("Phone notice could not be queued: %s", result.failure.code)
        self.notify()

    @staticmethod
    def _notice_key(record):
        return digest([record.task_id, record.step, record.notice])

    def notice_status(self, record, at):
        if record.proactive or not record.notice or not record.notice_at:
            return ""
        delivery_id = "outbound-" + digest([NOTICE_OWNER, self._notice_key(record)])
        row = self.runtime.read_one("SELECT state FROM background_deliveries WHERE delivery_id = ?", (delivery_id,))
        if row is not None:
            return row["state"]
        return "expired" if at >= datetime.fromisoformat(record.notice_at) + NOTICE_LIFETIME else "pending"

    # -- scheduling ----------------------------------------------------

    @outcome
    def advance(self):
        """Submit at most one step for each due record; never observes the phone here."""
        if self._closed or self.runner is None or self.tasks is None or self._workers:
            return 0
        return self.launch_prepared_step(self.prepare_due_step())

    def prepare_due_step(self):
        now = self.tasks.now()
        self.scheduled.scan(now)
        records = self._records()
        for record in records:
            if record.state == "awaiting_confirmation":
                if datetime.fromisoformat(record.checkout["expires_at"]) <= now:
                    self._save(replace(record, state="cancelled", checkout=None, notice="",
                                       outcome="phone_checkout_expired", finished_at=stamp(now)))
                else:
                    self._queue_notice(record, now)
                continue
            if record.state != "active":
                self._queue_notice(record, now)
                continue
            try:
                due = datetime.fromisoformat(record.next_at)
                expires = datetime.fromisoformat(record.expires_at)
            except ValueError:
                continue
            if now >= expires or (record.step >= record.max_steps and not record.checkout):
                if record.proactive:
                    self._finish(record, state="skipped" if not record.inflight_at else "failed",
                                 code="phone_step_stalled" if record.inflight_at else record.outcome or "life_schedule_expired")
                elif now >= due:
                    self._interrupt(record, "phone_task_expired", "手机任务已超时，请核对手机上的实际进度。")
                continue
            if now < due:
                continue
            payment_started_at = (record.checkout or {}).get("payment_started_at")
            payment_deadline = (datetime.fromisoformat(payment_started_at) + PAYMENT_CHECK_WINDOW
                                if payment_started_at else None)
            if payment_deadline is not None and now >= payment_deadline:
                self._interrupt(record, "payment_check_timed_out", CHECKOUT_REVIEW_NOTICE)
                continue
            try:
                context = TaskContext.restore(json.loads(record.context_json))
                settings = self.settings(context)
                if record.proactive and not record.inflight_at:
                    self._validate_scheduled(record, context, settings, now)
                    self.scheduled.require_idle_role(context, now, records)
            except (ValueError, KeyError, TypeError) as error:
                if record.proactive and not record.inflight_at:
                    self._finish_scheduled_step(record, code=getattr(error, "code", "phone_role_unavailable"))
                continue
            if not settings.enabled or not settings.permits(context):
                if record.payment_started:
                    self._interrupt(record, "phone_checkout_access_changed", CHECKOUT_REVIEW_NOTICE)
                continue
            if (record.step == 0 and not record.proactive and not record.inflight_at
                    and foreground_busy(self.runtime, context, at=now)):
                continue
            if record.inflight_at:
                try:
                    if now - datetime.fromisoformat(record.inflight_at) < timedelta(minutes=3):
                        continue
                except ValueError:
                    pass
                # A step that stayed inflight well past its own deadline never
                # produced a receipt.  Treat it as an unknown action rather than
                # retrying a tap whose effect nobody observed.
                self._interrupt(record, "phone_step_stalled", "上一步手机操作的结果未确认，请查看手机上的实际进度。")
                continue
            inflight = replace(record, inflight_at=stamp(now), phase="queued")
            if not self._save(inflight):
                continue
            identity = record.decision_identity(record.step)
            if record.proactive:
                identity.append(inflight.inflight_at)
            if record.checkout and record.checkout.get("payment_checks"):
                identity.append(record.checkout["payment_checks"])
            identifier = "phone-step-" + digest(identity)[:32]
            deadline = now + timedelta(seconds=STEP_TIMEOUT_SECONDS)
            if payment_deadline is not None:
                deadline = min(deadline, payment_deadline)
            spec = TaskSpec(identifier, context, KIND, identifier, identifier, now,
                            min(deadline, expires) if record.proactive else deadline)
            self.pending[identifier] = record
            try:
                require(self.tasks.submit(spec))
            except TaskError as error:
                self.pending.pop(identifier, None)
                if record.proactive and error.code not in CAPACITY_REFUSALS and error.code != "task_storage_full":
                    self._finish_scheduled_step(record, code=error.code)
                else:
                    self._save(replace(record, inflight_at="", phase="", outcome=error.code,
                                       next_at=stamp(now + timedelta(seconds=60))))
                if error.code in CAPACITY_REFUSALS or error.code == "task_storage_full":
                    break
                continue
            return spec
        return None

    def launch_prepared_step(self, spec):
        if spec is None:
            return 0
        identifier = spec.task_id
        if self._closed:
            self.pending.pop(identifier, None)
            return 0
        if identifier in self._workers:
            return 0
        worker = asyncio.create_task(self._run_step(spec), name="companion:phone:" + identifier)
        self._workers[identifier] = worker
        worker.add_done_callback(lambda done: self._step_done(identifier, done))
        self.notify()
        return 1

    async def _run_step(self, spec):
        identifier = spec.task_id
        result = None
        try:
            result = await self.runner.run(spec.context, identifier)
        except Exception as error:
            logger.warning("[CompanionV2][phone] step task failed step=%s error_type=%s",
                           identifier, type(error).__name__)
        record = self.pending.get(identifier)
        if record is not None and identifier not in self._settled_steps:
            self._finish_unsettled_step(record, result)

    def _finish_unsettled_step(self, record, result):
        stored = self._read(record.task_id)
        if not (stored and stored.state == "active" and stored.step == record.step and stored.inflight_at):
            return
        if stored.proactive:
            # A refused worker can leave an exact reason without touching the phone.
            code = (result.failure.code if result.failure else result.unwrap().stop_code) if result else None
            unknown = len(stored.history) > len(record.history)
            self._finish_scheduled_step(stored, code="phone_step_stalled" if unknown or not code else code)
        else:
            self._interrupt(stored, "phone_step_stalled", "手机操作中断了。请先查看手机上的实际进度。")

    def _step_done(self, identifier, worker) -> None:
        self._workers.pop(identifier, None)
        self.pending.pop(identifier, None)
        self._settled_steps.discard(identifier)
        if not worker.cancelled() and (error := worker.exception()) is not None:
            logger.warning("[CompanionV2][phone] step finalization deferred step=%s error_type=%s",
                           identifier, type(error).__name__)
        self.notify()

    @property
    def active_handles(self):
        return (self.runner.active_handles if self.runner else ()) + tuple(self._workers)

    def cancel_running(self):
        self._closed = True
        for worker in tuple(self._workers.values()):
            worker.cancel()

    async def close(self):
        self.cancel_running()
        if self._workers:
            await asyncio.gather(*tuple(self._workers.values()), return_exceptions=True)
        if self.runner:
            await self.runner.close()

    # -- one step ------------------------------------------------------

    @outcome
    def validate(self, spec, at):
        record = self.pending.get(spec.task_id)
        if record is None:
            raise TaskError("phone_task_unavailable", "the prepared phone step is no longer held")
        stored = self._read(record.task_id)
        # An ADB call already in progress owns the device until that call returns.
        # Superseded decisions still cannot cross the action boundary below.
        draining = (stored is not None and stored.outcome == REVISED_TASK and stored.step == record.step
                    and (spec.task_id in self._observing_steps or (
                        len(stored.history) > len(record.history)
                        and stored.history[-1].get("code") == "phone_action_started")))
        if (stored is None or (stored.state == "cancelled" and not draining)
                or (spec.task_id not in self._settled_steps and not draining
                    and (stored.state != "active" or stored.step != record.step))):
            raise TaskError("phone_task_changed", "the phone task changed before its step ran")
        settings = self.settings(spec.context)
        if record.proactive and spec.task_id not in self._settled_steps:
            self._validate_scheduled(record, spec.context, settings, at)
        if not settings.enabled:
            raise TaskError("phone_disabled", "the phone channel was disabled before this step")
        if not settings.permits(spec.context):
            raise TaskError("phone_subject_denied", "this window is no longer in the phone allowlist")
        require(self.tasks.check_context_access(spec.context, action=KIND, observed_at=at))
        return True

    def _require_active_step(self, record):
        current = self._read(record.task_id)
        if (current is None or current.state != "active" or current.step != record.step
                or current.decision_retry != record.decision_retry):
            raise TaskError("phone_task_changed", "the phone task changed before its step ran")
        return current

    async def generate(self, run):
        record = self.pending.get(run.task.task_id)
        if record is None:
            raise TaskError("phone_task_unavailable", "the prepared phone step is no longer held")
        stored = self._require_active_step(record)
        settings = self.settings(run.task.spec.context)
        if stored.proactive:
            return await self.scheduled.execute(run, stored, settings)
        if not settings.enabled:
            raise TaskError("phone_disabled", "the phone channel was disabled before this step")
        if not settings.permits(run.task.spec.context):
            raise TaskError("phone_subject_denied", "this window is no longer in the phone allowlist")
        stored = self._progress(stored, "checking_device")
        try:
            client = await asyncio.to_thread(self._client_factory, settings) if self._client_factory else await asyncio.to_thread(settings.client)
        except (AdbError, ValueError) as error:
            self._interrupt(stored, getattr(error, "code", "phone_device_unavailable"),
                            "手机连接失败，请检查手机和 ADB 连接。")
            raise TaskError("phone_device_unavailable", str(error)) from error
        session = PhoneSession(client, goal=stored.goal, max_steps=stored.max_steps,
                               max_seconds=STEP_TIMEOUT_SECONDS - 10, allowed=settings.allowed,
                               ime=settings.unicode_input,
                               ime_restore_seconds=settings.ime_restore_seconds)
        at = self.tasks.now()
        stored = self._progress(stored, "observing")
        self._require_active_step(stored)
        self._observing_steps.add(run.task.task_id)
        try:
            if stored.screen_read:
                observation = await asyncio.to_thread(session.observe, stored.step, read_only=True, wake_for_read=True)
            elif stored.payment_started:
                observation = await asyncio.to_thread(session.observe, stored.step, read_only=True)
            else:
                observation = await asyncio.to_thread(session.observe, stored.step)
        except AdbError as error:
            notice = SCREEN_CAPTURE_ERRORS.get(error.code, "我这次没能读到手机画面。")
            self._interrupt(stored, error.code, notice)
            raise TaskError(error.code, str(error)) from error
        finally:
            self._observing_steps.discard(run.task.task_id)
        self._require_active_step(stored)
        if stored.screen_read:
            stored = self._progress(stored, "summarizing")
            return await self._describe_screen(run, stored, observation, at)
        if stored.checkout:
            stored = self._progress(stored, "checking_order")
            return await self._approved_checkout(run, stored, observation, session, settings)
        context = run.task.spec.context
        package = observed_app(observation)
        screen = SkillScreen.capture(observation)
        observed = self._observe_previous_step(stored, screen, observation)
        if observed is not stored:
            self.skills.observe_tap(context, observed.history[-1], at)
            stored = observed
        avoided = self.skills.ineffective_targets(context, screen, at)
        fresh_decision = stored.decision_retry or (stored.step == 0 and bool(stored.continued_from))
        if not fresh_decision and screen is not None and "tap" in settings.allowed:
            reused = self.skills.recall(context, stored.goal, stored.shopping, screen, observation, stored.history,
                                       avoided=avoided)
            if reused is not None:
                return await self._execute(run, stored, observation, session, reused,
                                           skill_tap=screen.tap(observation, reused), reused=True, package=package)
        history = tuple(_history_step(item) for item in stored.history)
        stored = self._progress(stored, "deciding")
        image = await asyncio.to_thread(self._prompt_image, record, observation, run, at)
        ordering = ""
        allowed = settings.allowed
        if stored.shopping and "tap" in allowed:
            ordering = checkout_instruction(settings.payment_confirmation) + "\n" + takeout_guidance(stored.goal, observation)
            allowed += ("confirm_checkout",)
        ordering += self._continuation_hint(stored)
        if stored.resume_checkout:
            ordering += ("\n本单从手机当前结账页接续。地址、红包、配送等选项弹层也属于当前订单，先处理打开的弹层。"
                         "保留当前订单里符合目标的商品和数量，之后按最新要求核对或调整地址、配送、优惠。"
                         "完成后用 confirm_checkout 登记修改后的订单。当前没有这笔订单时，用 fail 请用户打开对应的结账页。")
        if stored.shopping:
            address_step = next((step for step in reversed(stored.history)
                                 if step.get("address_picker") and step.get("ok") and step["action"].get("reason")), None)
            if address_step:
                ordering += ("\n本任务最后一次在地址列表中的操作依据：" + address_step["action"]["reason"]
                             + "。将当时的标签和地标同当前收货栏比对；切换地址后以新选择为准。")
        if avoided:
            positions = "、".join(f"({x}, {y})" for x, y in (screen.targets[target] for target in avoided[-4:]))
            ordering += (f"\n操作经验：相同页面上点击 {positions} 曾没有产生可观察的变化。"
                         "优先根据当前画面寻找其他入口；当前状态表明点击会生效时可以重新判断。")
        contacts, requester_qq = await asyncio.to_thread(
            qq_contact_guidance, self.app.messages, context, stored.goal, observation, at,
            can_type="type" in allowed,
        )
        experience = ""
        if stored.learned:
            experience += "\n本次任务已确认的经验：" + encode(stored.learned)
        ineffective = summarize_steps(stored.history)["ineffective"][-4:]
        if ineffective:
            experience += ("\n本次已经确认未推进的操作。画面条件仍相同时，优先换入口或定位方式。"
                           + encode(ineffective))
        practice_allowed = bool(package) and not checkout_visible(observation) and not address_picker_visible(observation)
        if practice_allowed:
            practices = await self.runtime.run_read_async(
                self.skills.practices, context, package=package, shopping=stored.shopping)
            if practices:
                experience += ("\n同应用、同类任务中曾验证的导航方式。只在界面条件吻合时参考，"
                               "以当前任务授权和最新画面为准。" + encode(practices))
        guidance = RECORD_INSTRUCTION
        if stored.decision_retry:
            guidance = ("\n刚才这一步尚未执行，现已重新读屏。依据新画面重新判断，只按动作示例填必要字段。"
                        "省略回顾和经验。保留 done、fail 的 reason 和结账协议要求的全部信息。")
        request = self._prompt_request(run, at, image,
            INSTRUCTION + guidance + ordering + contacts + experience +
            "\n本轮允许的动作：" + ", ".join(sorted(allowed)) +
            "\n\n" + decision_prompt(stored.goal, observation, history, screenshot_attached=image is not None,
                                      remaining_steps=stored.max_steps - stored.step))
        try:
            action, doing, learned, assessment = await self._generate_decision(
                run, request, lambda text: parse_recorded_decision(text, checkout=stored.shopping),
            )
        except (DecisionError, TaskError) as error:
            return await self._decision_failure(run, stored, error)
        stored = replace(stored, doing=doing or stored.doing, learned=learned or stored.learned)
        if assessment and (image is not None or observation.elements):
            stored = self._record_assessment(stored, assessment, package if practice_allowed else "")
        if isinstance(action, CheckoutDecision):
            return await self._offer_checkout(run, stored, observation, action, settings, client)
        if stored.shopping:
            action = meituan_coupon_target(observation, action)
        if action.kind not in settings.allowed:
            self._finish(stored, state="failed", code="phone_action_forbidden",
                         notice=f"当前手机配置没有开放这一步操作（{action.kind}）。")
            raise TaskError("phone_action_forbidden", "the configured phone channel forbids this action")
        if checkout_boundary(observation, action):
            step = PhoneStep(stored.step + 1, action, False,
                             "付款操作未执行：先按结账协议核对商品、规格、金额和收货地址",
                             "phone_payment_confirmation_required",
                             observation.screenshot_sha256, started_at=stamp(self.tasks.now()))
            return await self._commit(run, self._with_step(stored, step, state="failed",
                outcome="phone_payment_confirmation_required", notice="我先停在结账页，订单明细还没核对完。"))
        started = stamp(self.tasks.now())
        if action.kind == "done" and not action.reason:
            action = PhoneAction("fail", reason="我还没核对清楚结果，先停在这里了。")
        if action.kind == "done":
            step = PhoneStep(stored.step + 1, action, True, action.reason or "完成",
                             observation_sha256=observation.screenshot_sha256, started_at=started)
            notice = redact_text(action.reason)
            return await self._commit(run, self._with_step(stored, step, state="done", notice=notice),
                                learn=not stored.shopping)
        if action.kind == "fail":
            step = PhoneStep(stored.step + 1, action, False, action.reason or "放弃",
                             code="phone_task_failed", observation_sha256=observation.screenshot_sha256,
                             started_at=started)
            notice = redact_text(action.reason) or "我先停在这里了，这一步还没办成。"
            return await self._commit(run, self._with_step(stored, step, state="failed",
                outcome=step.code, notice=notice))
        return await self._execute(run, stored, observation, session, action,
                                   skill_tap=screen.tap(observation, action) if screen else None,
                                   requester_qq=requester_qq, package=package if practice_allowed else "")

    async def _decision_failure(self, run, record, error):
        # Only the model call can reach here. A new observation must never repeat an issued action.
        self._require_active_step(record)
        delay = DECISION_RETRY_SECONDS.get(error.code)
        if delay and not record.decision_retry and not record.checkout:
            retry_at = self.tasks.now() + timedelta(seconds=delay)
            if retry_at < datetime.fromisoformat(record.expires_at):
                logger.info("[CompanionV2][phone] fresh observation scheduled task=%s step=%d reason=%s delay=%ds",
                            record.task_id, record.step + 1, error.code, delay)
                retry = replace(record, decision_retry=True, inflight_at="", next_at=stamp(retry_at), outcome="")
                return await self._commit(run, retry)

        code = error.code
        if record.screen_read:
            if code in ("model_capability_mismatch", "model_provider_unavailable", "model_task_unregistered"):
                notice = "已取得手机画面。请在「模型与连接」为手机操作配置支持图片输入的模型。"
            elif code == "phone_model_rate_limited":
                notice = "已取得手机画面，视觉模型暂时被限流。"
            else:
                notice = "重新读屏后仍未取得可用的画面解读。" if record.decision_retry else "视觉模型未返回可用的手机画面解读。"
        elif code == "phone_model_rate_limited":
            notice = "手机视觉模型暂时被限流，这一步还没执行。稍后可回复「继续」。"
        elif isinstance(error, DecisionError):
            notice = "重新读屏后仍没能确定下一步。" if record.decision_retry else "没能确定下一步。"
            notice += "这一步还没执行，可以回复「继续」接着处理。"
        else:
            code = "phone_model_failed"
            notice = "手机视觉决策失败，这一步还没执行。"
        self._finish(record, state="failed", code=code, notice=notice)
        if isinstance(error, DecisionError):
            raise TaskError(code, str(error)) from error
        raise error

    async def _generate_decision(self, run, request, parse):
        def validate(completion):
            text = completion.draft.text if completion.draft is not None else ""
            try:
                return parse(text)
            except DecisionError as error:
                detail = str(error)
                if detail.startswith("phone action contains unknown fields"):
                    detail = "只填写所选动作需要的字段和协议允许的可选字段"
                elif detail == "checkout needs visible order details and its button":
                    detail = ("confirm_checkout 省略顶层 reason，必填 merchant、item、options、amount、"
                              "address_hint 和 button 对象。明细不足时先核实")
                feedback = f"{detail}。这一步尚未执行。按同一画面重发单个 kind 动作，省略经验和回顾。"
                raise BackgroundValidationError(error, feedback) from error

        _, decision = await self.gateway.generate_with_validation_retry(run, request, validate)
        return decision

    @staticmethod
    def _prompt_request(run, at, image, instruction):
        context = run.task.spec.context
        trigger = BackgroundPromptTrigger(digest([run.task.task_id, "phone-step"]),
                                          context.actor.principal, context.scope, at)
        phone_schema = {
            "type": "object",
            "required": ["kind"],
            "additionalProperties": True,
            "properties": {
                "kind": {"type": "string"},
                "text": {"type": "string"},
                "x": {"type": "integer"},
                "y": {"type": "integer"},
                "to_x": {"type": "integer"},
                "to_y": {"type": "integer"},
                "package": {"type": "string"},
                "key": {"type": "string"},
                "seconds": {"type": "number"},
                "reason": {"type": "string"},
                "did": {"type": "string"},
                "learned": {"type": "string"},
                "previous_step": {"type": "object"},
            },
        }
        return PromptRequest(trigger, ROLE_INSTRUCTION, SealedForegroundContext((), (), ()),
                             instruction, context.role_binding, output_format="phone_action",
                             response_format="json_object",
                             response_schema_json=json.dumps(phone_schema),
                             images=(image,) if image is not None else ())

    async def _describe_screen(self, run, record, observation, at):
        image = await asyncio.to_thread(self._prompt_image, record, observation, run, at)
        if image is None:
            self._finish(record, state="failed", code="phone_screen_image_unavailable", notice="本次未取得可读取的手机截图。")
            raise TaskError("phone_screen_image_unavailable", "the current screen image is unavailable")
        request = self._prompt_request(run, at, image, SCREEN_READ_INSTRUCTION +
            f"\ngoal: {record.goal}\n\nobservation:\n{observation.prompt_text(annotated=False)}")

        def parse_screen(text):
            result = parse_decision(text)
            if result.kind not in ("done", "fail") or not result.reason:
                raise DecisionError("phone_screen_result_invalid", "读屏只允许 done 或 fail，并填写 reason")
            return result

        try:
            result = await self._generate_decision(run, request, parse_screen)
        except (DecisionError, TaskError) as error:
            return await self._decision_failure(run, record, error)
        answer = redact_text(result.reason)
        ok = result.kind == "done"
        step = PhoneStep(1, PhoneAction(result.kind), ok, answer, "" if ok else "phone_screen_unclear",
                         observation.screenshot_sha256, started_at=stamp(at))
        return await self._commit(run, self._with_step(record, step, state="done" if ok else "failed",
                                                outcome=step.code, notice=answer,
                                                doing="查看当前手机画面", learned=answer if ok else ""))

    @staticmethod
    def _record_assessment(record, assessment, package):
        if not record.history:
            return record
        previous = record.history[-1]
        if not previous.get("ok") or previous.get("code"):
            return record
        practice = assessment.pop("practice", None)
        if (practice and package and previous.get("package") == package
                and previous["action"].get("kind") in NAVIGATION_ACTIONS
                and not previous.get("address_picker")):
            avoid = practice.pop("avoid", None)
            if avoid and any(step.get("step") == avoid["step"] and step.get("package") == package
                             and ((step.get("assessment") or {}).get("effect") == "no_progress"
                                  or step.get("code") == "phone_action_ineffective")
                             for step in record.history[:-1]):
                practice["avoid"] = avoid
            assessment["practice"] = {**practice, "package": package}
        assessed = {**previous, "assessment": assessment}
        if assessment["effect"] == "no_progress":
            assessed.pop("skill_verified", None)
        return replace(record, history=(*record.history[:-1], assessed))

    @staticmethod
    def _observe_previous_step(record, screen, observation):
        if record.decision_retry:
            return record
        if not record.history:
            return record
        previous = record.history[-1]
        tap = previous.get("skill_tap")
        if not previous.get("ok") or previous.get("code"):
            return record
        if (previous["action"].get("kind") in NAVIGATION_ACTIONS and observation.screenshot
                and (screen is None or not screen.checkout)
                and previous.get("observation") == observation.screenshot_sha256[:16]):
            previous = {**previous, "code": "phone_action_ineffective",
                        "detail": "操作前后截图一致，请按当前画面重新判断"}
        elif tap and screen is not None and tap["screen"] != screen.key:
            previous = {**previous, "skill_verified": True}
        else:
            return record
        return replace(record, history=(*record.history[:-1], previous))

    async def _execute(self, run, stored, observation, session, action, *, skill_tap=None, reused=False,
                       next_checkout=None, requester_qq="", package=""):
        # Mark the action before touching the device.  If this process dies
        # between the tap and the receipt, the step stays inflight and the
        # scheduler retires the whole task as an unknown action instead of
        # repeating a side effect nobody observed.
        started = stamp(self.tasks.now())
        if next_checkout is not None:
            next_checkout = {**next_checkout, "payment_started_at": started, "payment_checks": 0}
        address_picker = (stored.shopping and stored.checkout is None and action.kind in ("tap", "tap_text", "key")
                          and address_picker_visible(observation))
        pending_step = PhoneStep(stored.step + 1, action, False, "动作已开始，结果未记录",
                                 "phone_action_started", observation.screenshot_sha256,
                                 started_at=started)
        on_device = replace(stored, history=(*stored.history, pending_step.document()),
                            checkout=next_checkout if next_checkout is not None else stored.checkout)
        with self.runtime.transaction():
            self._require_active_step(stored)
            run.begin_effect()
            self._progress(on_device, "executing")
        qq_search = action.kind == "type" and action.text == REQUESTER_QQ_SEARCH_TEXT
        try:
            if (action.kind == "tap_text" and checkout_visible(observation)
                    and tap_position(observation, action) is None):
                raise AdbError("adb_text_not_found", "当前结账画面无此文字节点，请根据截图重新定位")
            if qq_search:
                if not requester_qq:
                    raise AdbError("phone_qq_search_unavailable", "当前没有可用于这一步的交办人 QQ 号")
                if await asyncio.to_thread(session.client.foreground_package) != QQ_PACKAGE:
                    raise AdbError("phone_qq_search_unavailable", "输入 QQ 号前需要回到 QQ 搜索框")
                await asyncio.to_thread(session.execute, replace(action, text=requester_qq))
                detail = "已输入交办人的 QQ 号，请核对搜索结果"
            else:
                detail = await asyncio.to_thread(session.execute, action)
            ok, code = True, ""
        except AdbError as error:
            detail = "QQ 号输入未完成，请核对应用和搜索框" if qq_search else str(error)
            ok, code = False, error.code
        step = PhoneStep(stored.step + 1, action, ok, detail, code,
                         observation.screenshot_sha256, started_at=started)
        completed = self._with_step(stored, step, skill_tap=skill_tap, reused=reused,
                                    address_picker=address_picker, package=package)
        consecutive = bool(stored.history and not stored.history[-1]["ok"])
        if stored.checkout and not ok:
            self._interrupt(replace(completed, checkout=on_device.checkout), code, CHECKOUT_REVIEW_NOTICE)
            return TaskResult("uncertain", "unknown", result_ref=stored.task_id)
        if not ok and consecutive:
            return await self._commit(run, replace(completed, state="failed",
                outcome="phone_repeated_failure", notice="连续两步操作失败，请查看当前手机页面。"), began=True)
        if stored.step + 1 >= stored.max_steps and next_checkout is None:
            return await self._commit(run, replace(completed, state="failed",
                outcome="phone_exhausted", notice="本轮手机操作步数已用完。回复「继续」可从当前画面接着处理。"), began=True)
        if action.kind == "launch":
            delay = LAUNCH_SETTLE_SECONDS
        else:
            delay = (REPLAY_SETTLE_SECONDS if reused or next_checkout is not None or code == "adb_text_not_found"
                     else STEP_DELAY_SECONDS)
        return await self._commit(run, replace(completed, checkout=next_checkout,
            next_at=stamp(self.tasks.now() + timedelta(seconds=delay))), began=True)

    @staticmethod
    def _with_step(record, step, *, skill_tap=None, reused=False, address_picker=False, package="", **changes):
        item = step.document()
        if skill_tap is not None:
            item["skill_tap"] = skill_tap
        if reused:
            item["skill_reused"] = True
        if address_picker:
            item["address_picker"] = True
        if package:
            item["package"] = package
        return replace(record, step=step.step, history=(*record.history, item), decision_retry=False,
                       inflight_at="", phase="", **changes)

    async def _commit(self, run, record, *, began=False, learn=False):
        at = self.tasks.now()
        if not record.inflight_at or record.state != "active":
            record = replace(record, phase="")
        if record.state in ARCHIVED_STATES:
            record = replace(record, finished_at=stamp(at))
            if record.state in ("failed", "uncertain"):
                record = self._review_failure(record)
        if record.notice:
            record = replace(record, notice_at=stamp(at))

        def save_receipt():
            with self.runtime.transaction():
                if not began:
                    run.begin_effect()
                run.record_operation(run.task.task_id)
                saved = self._save(record)
                if saved and learn:
                    self.skills.remember(run.task.spec.context, record.goal, record.shopping, record.history, at)
                return saved

        saved = save_receipt()
        self._settled_steps.add(run.task.task_id)
        try:
            if saved:
                self._queue_notice(record, at)
        except StorageWriterBusyError:
            logger.info("[CompanionV2][phone] notice deferred task=%s", record.task_id)
        return TaskResult("succeeded", "committed", result_ref=record.task_id,
                          operation_id=run.task.task_id, receipt_ref=run.task.task_id)

    async def _offer_checkout(self, run, record, observation, decision, settings, client):
        position = tap_position(observation, decision.button)
        if (position is None or not observation.screenshot or decision.button.kind not in settings.allowed
                or "tap" not in settings.allowed):
            return await self._commit(run, replace(record, state="failed", inflight_at="", checkout=None,
                outcome="phone_checkout_unverifiable", notice="当前画面没有可核对的付款按钮，我先停在结账页。"))
        status_bar_height = await asyncio.to_thread(checkout_status_bar, client, observation)
        if status_bar_height is not None and position[1] < status_bar_height:
            return await self._commit(run, replace(record, state="failed", inflight_at="", checkout=None,
                outcome="phone_checkout_unverifiable", notice="当前付款位置落在系统状态栏，已暂停。"))
        order = decision.document()
        frame = await asyncio.to_thread(checkout_frame, observation, form=True, status_bar_height=status_bar_height)
        semantic_proof = await asyncio.to_thread(checkout_semantic_proof, observation, decision, position,
                                                status_bar_height=status_bar_height)
        token = digest([record.task_id, record.step, frame, order])[:10]
        now = self.tasks.now()
        expires = min(datetime.fromisoformat(record.expires_at), now + timedelta(minutes=10))
        checkout = {"token": token, "order": order, "position": list(position), "frame": frame, "form_frame": True,
                    "serial": settings.serial or settings.connect, "expires_at": stamp(expires)}
        selected_serial = getattr(client, "serial", None)
        if isinstance(selected_serial, str) and selected_serial:
            checkout["selected_serial"] = selected_serial
        package = payment_package(observation, position, decision.button.text)
        if package:
            checkout["payment_package"] = package
        if status_bar_height is not None:
            checkout["status_bar_height"] = status_bar_height
        if semantic_proof is not None:
            checkout["semantic_proof"] = semantic_proof
        automatic = (not (record.continued_from and record.resume_checkout)
                     and decision.permits_automatic_payment(settings.payment_confirmation))
        first_checkout = not any(item.get("code") in {"phone_checkout_pending", "phone_checkout_auto_approved"}
                                 for item in record.history)
        if automatic:
            checkout.update(approved=stamp(now), automatic=True)
            step = PhoneStep(record.step + 1, PhoneAction("wait_text", text=decision.button.text),
                             True, "付款策略已放行，等待订单复核", "phone_checkout_auto_approved",
                             observation.screenshot_sha256, started_at=stamp(now))
            return await self._commit(run, self._with_step(record, step, checkout=checkout, notice=""),
                                learn=first_checkout)
        return await self._request_checkout_confirmation(run, record, observation, decision, checkout,
                                                         learn=first_checkout)

    async def _request_checkout_confirmation(self, run, record, observation, decision, checkout, *, learn=False):
        now = self.tasks.now()
        checkout = {key: value for key, value in checkout.items() if key not in {"approved", "automatic"}}
        if self.app.outbound.sender.supports_images:
            try:
                screenshot = await asyncio.to_thread(checkout_screenshot, observation.screenshot)
                _, filename = self._checkout_picture(record.task_id, record.step + 1, screenshot.descriptor)
                if await asyncio.to_thread(self._store_screenshot, filename, screenshot.content):
                    checkout["screenshot"] = {"descriptor": asdict(screenshot.descriptor), "issued_at": stamp(now)}
            except (OSError, ValueError, TaskError) as error:
                logger.warning("Checkout screenshot could not be prepared: %s", getattr(error, "code", type(error).__name__))
        notice = (f"我把这单核对好了，等你确认。\n"
                  f"{decision.merchant} · {decision.item}\n{decision.options}\n"
                  f"实付 ¥{decision.amount} · {decision.address_hint}\n"
                  f"想下这单的话，10 分钟内回复「{QUICK_APPROVAL}」，我会再核对一遍。"
                  f"要取消就回复「{CANCEL_COMMAND}」。")
        step = PhoneStep(record.step + 1, PhoneAction("wait_text", text=decision.button.text),
                         True, "等待用户确认这一笔订单", "phone_checkout_pending",
                         observation.screenshot_sha256, started_at=stamp(now))
        return await self._commit(run, self._with_step(record, step, state="awaiting_confirmation",
                                                checkout=checkout, notice=notice), learn=learn)

    async def _approved_checkout(self, run, record, observation, session, settings):
        checkout = record.checkout
        selected_serial = checkout.get("selected_serial")
        same_device = (checkout["serial"] == (settings.serial or settings.connect)
                       and (not selected_serial or selected_serial == getattr(session.client, "serial", None)))
        if record.payment_started:
            if not same_device:
                return await self._unconfirmed_payment(run, record, "device_changed")
            return await self._check_payment(run, record, observation, session)
        if not checkout.get("approved") or datetime.fromisoformat(checkout["expires_at"]) <= self.tasks.now():
            return await self._checkout_changed(run, record, "approval_expired")
        if not same_device or "tap" not in settings.allowed:
            return await self._checkout_changed(run, record, "device_or_permission_changed")
        x, y = checkout["position"]
        if not observation.screenshot or not (0 <= x < observation.width and 0 <= y < observation.height):
            return await self._checkout_changed(run, record, "button_unavailable")
        if checkout.get("form_proof") and not checkout.get("semantic_proof"):
            # Existing confirmation records keep their original evidence format.
            frame = await asyncio.to_thread(checkout_frame, observation, form=checkout.get("form_frame") is True)
            if not observation.ui_dump_degraded or frame != checkout["frame"]:
                decision = CheckoutDecision.parse(checkout["form_order"])
                proof = await asyncio.to_thread(meituan_checkout_proof, observation, decision, (x, y))
                if proof != checkout["form_proof"]:
                    return await self._checkout_changed(run, record, "order_details_changed")
                try:
                    foreground = await asyncio.to_thread(session.client.foreground_package)
                except AdbError:
                    return await self._checkout_changed(run, record, "foreground_unavailable")
                if foreground != MEITUAN_PACKAGE:
                    return await self._checkout_changed(run, record, "foreground_changed")
        else:
            try:
                decision = CheckoutDecision.parse(checkout["order"]) if "order" in checkout else None
            except ValueError:
                return await self._checkout_changed(run, record, "order_unreadable")
            if decision is None and (checkout.get("semantic_proof") or checkout.get("automatic")):
                return await self._checkout_changed(run, record, "order_unreadable")
            observation, reason = await asyncio.to_thread(recheck_checkout, observation, session, checkout, decision)
            self._require_active_step(record)
            if reason:
                return await self._checkout_changed(run, record, reason)
            if checkout.get("automatic"):
                current_policy = self.settings(run.task.spec.context).payment_confirmation
                if not decision.permits_automatic_payment(current_policy):
                    return await self._request_checkout_confirmation(run, record, observation, decision, checkout)
        if datetime.fromisoformat(checkout["expires_at"]) <= self.tasks.now():
            return await self._checkout_changed(run, record, "approval_expired")
        if meituan_express_at(observation, x, y):
            next_checkout = {**checkout, "meituan_stage": "express_tapped", "payment_package": MEITUAN_PACKAGE}
        else:
            next_checkout = checkout
        record = self._with_order_check(record, "before_payment", "verified")
        reason = "按角色付款设置完成订单复核" if checkout.get("automatic") else "用户已确认这笔订单"
        return await self._execute(run, record, observation, session,
                                   PhoneAction("tap", x=x, y=y, reason=reason),
                                   next_checkout=next_checkout)

    def _with_order_check(self, record, phase, code):
        history = getattr(record, "history", ())
        if not history:
            return record
        # Extend the action receipt so records remain readable by older runners.
        last = history[-1]
        checks = [*last.get("order_checks", ()), {"at": stamp(self.tasks.now()), "phase": phase, "code": code}]
        updated = {**last, "order_checks": checks[-MAX_ORDER_CHECKS_PER_STEP:]}
        return replace(record, history=(*history[:-1], updated))

    async def _checkout_changed(self, run, record, reason):
        logger.info("[CompanionV2][phone] checkout recheck stopped task=%s reason=%s", record.task_id, reason)
        record = self._with_order_check(record, "before_payment", reason)
        return await self._commit(run, replace(record, state="failed", checkout=None, inflight_at="",
            outcome="phone_checkout_changed", notice=checkout_pause_notice(reason)))

    async def _unconfirmed_payment(self, run, record, reason):
        logger.info("[CompanionV2][phone] payment result unconfirmed task=%s reason=%s", record.task_id, reason)
        record = self._with_order_check(record, "after_payment", reason)
        return await self._commit(run, replace(record, state="uncertain", checkout=None, inflight_at="",
            outcome=CHECKOUT_OUTCOME_UNKNOWN, notice=CHECKOUT_REVIEW_NOTICE))

    async def _check_payment(self, run, record, observation, session):
        checkout = record.checkout
        stage = checkout.get("meituan_stage")
        package = checkout.get("payment_package", MEITUAN_PACKAGE if "payment_started_at" not in checkout else "")
        paid = payment_result(observation, package)
        if paid:
            app_name = "美团" if package == MEITUAN_PACKAGE else "应用"
            record = self._with_order_check(record, "after_payment", "paid")
            return await self._commit(run, replace(record, state="done", checkout=None, inflight_at="",
                outcome="phone_order_paid", notice=f"这单付好了，{app_name}显示「{paid}」。"))
        now = self.tasks.now()
        started = checkout.get("payment_started_at") or stamp(now)
        deadline = datetime.fromisoformat(started) + PAYMENT_CHECK_WINDOW
        if (stage in {"express_tapped", "cutlery_selected"} and checkout.get("approved") and "tap" in session.allowed
                and now < min(deadline, datetime.fromisoformat(checkout["expires_at"]))):
            needs_cutlery = "需要餐具" in record.goal and "不需要餐具" not in record.goal
            action = meituan_cutlery_action(observation, choose=stage == "express_tapped", needs_cutlery=needs_cutlery)
            if action is not None and tap_position(observation, action) is not None:
                next_stage = "submitted" if action.text == MEITUAN_CUTLERY_SUBMIT else "cutlery_selected"
                record = self._with_order_check(record, "after_payment", "cutlery_visible")
                return await self._execute(run, record, observation, session, action,
                                           next_checkout={**checkout, "meituan_stage": next_stage})

        checks = checkout.get("payment_checks", 0) + 1
        next_at = now + PAYMENT_CHECK_INTERVAL
        if checks >= MAX_PAYMENT_CHECKS or next_at >= deadline:
            return await self._unconfirmed_payment(run, record, "result_not_visible")
        # Each follow-up read has its own worker without consuming an action.
        record = self._with_order_check(record, "after_payment", "waiting_for_result")
        return await self._commit(run, replace(record, inflight_at="", next_at=stamp(next_at),
            checkout={**checkout, "payment_started_at": started, "payment_checks": checks,
                      "payment_package": package}))

    def _prompt_image(self, record: PhoneTaskRecord, observation: PhoneObservation, run, at):
        if not observation.screenshot:
            return None
        try:
            if record.screen_read:
                captured = checkout_screenshot(observation.screenshot)
                content, descriptor = captured.content, captured.descriptor
            else:
                content = annotate_screen(observation.screenshot, observation.elements, boxes=observation.stable)
                width, height = image_size(content)
                descriptor = ImageDescriptor(0, image_mime_type(content), width, height, len(content),
                                             hashlib.sha256(content).hexdigest())
            identifier = "phone-shot-" + digest(record.decision_identity(observation.step))[:32]
            source = SourceRef(identifier, "device.phone", run.task.spec.context.scope,
                               VersionRef(identifier, 1), at)
            image = PhonePromptImage(source, source, descriptor, base64.b64encode(content).decode("ascii"))
        except (ImportError, OSError, ValueError, TypeError, TaskError):
            return None
        if not record.screen_read:
            suffix = ".jpg" if descriptor.mime_type == "image/jpeg" else ".png"
            self._store_screenshot(f"{record.task_id}-{observation.step}{suffix}", content)
        return image

    def _store_screenshot(self, filename: str, data: bytes) -> bool:
        folder = Path(self.runtime.data_root) / "phone"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / filename).write_bytes(data)
        except OSError:
            return False
        try:
            files = sorted((*folder.glob("*.png"), *folder.glob("*.jpg")),
                           key=lambda path: path.stat().st_mtime, reverse=True)
            for old in files[40:]:
                old.unlink(missing_ok=True)
        except OSError:
            pass
        return True

    def _finish(self, record, *, state, code, notice=""):
        at = self.tasks.now() if self.tasks is not None else datetime.now().astimezone()
        finished = replace(record, state=state, inflight_at="", phase="", checkout=None, outcome=code,
                           notice=notice, notice_at=stamp(at) if notice else "", finished_at=stamp(at))
        if state in ("failed", "uncertain"):
            finished = self._review_failure(finished)
        if self._save(finished):
            self._queue_notice(finished, at)

    @staticmethod
    def _review_failure(record):
        review = summarize_steps(record.history)
        notice = record.notice
        if (notice and not record.proactive and record.outcome != "phone_checkout_changed"
                and record.outcome not in SCREEN_CAPTURE_ERRORS):
            progress = review["latest_progress"]
            if progress:
                notice += "\n最后确认的进展是" + progress["evidence"].rstrip("。") + "。"
            if review["unconfirmed"] and record.outcome != CHECKOUT_OUTCOME_UNKNOWN:
                steps = "、".join(str(number) for number in review["unconfirmed"])
                notice += f"\n第 {steps} 步的结果待确认。"
        return replace(record, review=review, notice=notice)

    def _interrupt(self, record, code, notice):
        if record.payment_started:
            logger.info("[CompanionV2][phone] payment result unconfirmed task=%s reason=%s", record.task_id, code)
            record = self._with_order_check(record, "after_payment", code)
            self._finish(record, state="uncertain", code=CHECKOUT_OUTCOME_UNKNOWN, notice=CHECKOUT_REVIEW_NOTICE)
        else:
            if record.checkout:
                record = self._with_order_check(record, "before_payment", code)
            self._finish(record, state="failed", code=code, notice=notice)


def _history_step(item: dict) -> PhoneStep:
    """Restore the prompt-facing part of a step; unknown documents are skipped."""
    try:
        parsed = parse_action(item.get("action") or {})
    except ValueError:
        parsed = PhoneAction("fail", reason="unreadable history")
    return PhoneStep(int(item.get("step") or 0), parsed, bool(item.get("ok")),
                     str(item.get("detail") or ""), str(item.get("code") or ""),
                     str(item.get("observation") or ""), str(item.get("at") or ""))
