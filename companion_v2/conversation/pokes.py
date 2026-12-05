"""Policy and supervised model response for native poke notifications."""

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from logging import getLogger
from math import isfinite

from companion_v2.conversation.foreground import BackgroundPromptTrigger, PromptMaterial, PromptRequest, SealedForegroundContext
from companion_v2.execution.models import (Lane, TaskContext, TaskDefinition, TaskError, TaskRegistration, TaskResult,
    TaskSpec, digest, require)
from companion_v2.execution.runner import ExactTaskRunner
from companion_v2.execution.service import outcome
from companion_v2.model_gateway.models import ModelTaskProfile


logger = getLogger(__name__)
DEFAULT_REPLIES = ("在呢，怎么啦？", "收到你的戳戳啦。", "我在这里。")
MAX_BACK_TIMES = 5
SUPER_POKE_DEFAULT_PROBABILITY = 0.01
SUPER_POKE_DEFAULT_TIMES = 5
SUPER_POKE_DEFAULT_COOLDOWN_SECONDS = 300
SUPER_POKE_MIN_SCOPE_GAP_SECONDS = 60
SUPER_POKE_MAX_TRACKED_KEYS = 256
POKE_FLAVOR_HINTS = (
    "带一点俏皮打趣的嗔怪，像被熟人轻轻戳了胳膊那样自然接住。",
    "带一点小小害羞或被吓一跳的可爱反应，短促鲜活，不端着。",
    "带一点傲娇或不服气的反将一军，嘴硬里藏着亲近感。",
    "带一点慵懒犯困或刚回过神来的松弛感，随口搭一句。",
    "带一点好奇凑近、逗对方开口的俏皮劲儿，像眨着眼反问。",
    "带一点坏笑和准备反戳回去的跃跃欲试，生动又轻快。",
    "带一点温柔宠溺的笑意，自然接住这份小互动。",
    "带一点一本正经装严肃的小幽默，反差感轻松好玩。",
)
SUPER_POKE_FLAVOR_HINT = (
    "触发了超稀有的「五连反戳暴击」彩蛋！你准备连续反戳回去五下，"
    "按角色性格来一句又傲娇又好玩的反击短句（俏皮、鲜活、不生硬）。"
)
SUPER_POKE_REPLIES = (
    "居然偷袭我！吃我五连反戳暴击！",
    "哼，戳一下可不够，看我连戳五下戳回来！",
    "好哇敢戳我，五连反戳警告！",
    "嘿嘿，触发隐藏反击啦——连戳五下不许躲！",
    "这下可被我抓到了，五连反戳奉上！",
    "才不白白被戳呢，连戳五下反击回来！",
)
POKE_RESPONSE_MODES = ("independent", "weighted_pool", "after_reply_legacy")
DEFAULT_POKE_RESPONSE_MODE = "independent"
POKE_DECISION_ENGINES = ("auto_jev", "llm", "rules_only")
DEFAULT_POKE_DECISION_ENGINE = "auto_jev"
POKE_ACTIONS = ("ignore", "poke_back_only", "reply_only", "reply_and_poke_back")
MODEL_REPLY_KIND = "conversation.poke_reply"
MODEL_REPLY_OWNER = "conversation.pokes"
MODEL_REPLY_PROMPT = (
    "把这次戳一戳当作轻量互动，按角色个性与当下状态自然回应，可以俏皮、亲近、犯困或简短接住。不推断对方为什么戳、当时的情绪或你们的关系，不编造刚发生的事；保持一条适合直接发送的简短正文，不解释选择或复述规则，最终输出遵循本轮宿主提供的回复格式。\n"
    "输出必须是 JSON 对象，格式：{\"text\": \"回复正文\", \"claims\": [{\"id\": \"c1\", \"kind\": \"subjective\", \"statement\": \"与正文相同的一句话\", \"evidence\": null}]}。"
    "text 与 statement 都不要句号；不要输出 JSON 之外的任何文字。"
)
CONTEXT_STREAM_PROMPT = (
    "拍一拍发生几秒后，你看到了群里刚刚的聊天时间线（附在通知文本里，含每条消息的时间与发言人，其中标有「戳你的人」的是本次戳一戳的发起者，标有「我」的是你自己刚发过的消息）。"
    "请严格按以下规则判断是否需要接话：\n"
    "1. 只关注拍一拍发生前后几十秒内、还没有被你或群友接住的最新内容，绝不把更早已经聊完或回复过的旧话题重新翻出来念叨；\n"
    "2. 注意区分发言人，切勿把其他群友的发言错当成这次戳你的人说的话；\n"
    "3. 如果最新消息里有明显没聊完的话题、有人在问问题、或有人提到你/点你名字需要接住，就回一句简短自然的话接住；\n"
    "4. 如果话题已经被接住、只是普通闲聊互怼、或与你无关，只输出 [SKIP]，不要输出任何别的内容。\n"
    "需要回应时保持一条适合直接发送的简短正文，按角色个性与当下状态自然说话，"
    "单条内部不换行，不解释选择或复述规则，最终输出遵循本轮宿主提供的回复格式。\n"
    "输出必须是 JSON 对象，格式：{\"text\": \"回复正文\", \"claims\": [{\"id\": \"c1\", \"kind\": \"subjective\", \"statement\": \"与正文相同的一句话\", \"evidence\": null}]}。"
    "text 与 statement 都不要句号；判[SKIP]时输出 JSON：{\"text\": \"[SKIP]\", \"claims\": [{\"id\": \"c1\", \"kind\": \"subjective\", \"statement\": \"[SKIP]\", \"evidence\": null}]}。"
    "不要输出 JSON 之外的任何文字。"
)


# One ceiling, two derived layers -- the same shape role.state.maintain uses.  The
# declared budget bounds the whole poke task, queueing behind another background
# owner included; the model round expires first so the text it returns can still be
# parsed and sent before the task deadline.  15 s was below this provider's normal
# latency: in 48 h 20 of 38 poke rounds stopped at exactly 15.0-15.3 s while
# role.state.maintain (22.8 s average) and proactive.compose (28.4 s average)
# finished on the same provider.
POKE_BUDGET_SECONDS = 60
POKE_MARGIN_SECONDS = 15
POKE_PROVIDER_TIMEOUT_SECONDS = POKE_BUDGET_SECONDS - POKE_MARGIN_SECONDS
POKE_DEFAULT_OUTPUT_TOKENS = 4096


def poke_reply_profile(provider, *, max_output_tokens=POKE_DEFAULT_OUTPUT_TOKENS):
    return ModelTaskProfile(MODEL_REPLY_KIND, Lane.BACKGROUND, provider,
        "依据已配置角色身份回应当前戳一戳互动。", max_output_tokens=max_output_tokens,
        capabilities=("text",), timeout_seconds=POKE_PROVIDER_TIMEOUT_SECONDS)


@dataclass(frozen=True)
class PokeDecision:
    action: str
    should_reply: bool
    should_poke_back: bool
    source: str = "rules"

    @classmethod
    def from_action(cls, action: str, *, source: str = "rules") -> "PokeDecision":
        if action not in POKE_ACTIONS:
            raise ValueError(f"unknown poke action: {action!r}")
        return cls(
            action=action,
            should_reply=action in ("reply_only", "reply_and_poke_back"),
            should_poke_back=action in ("poke_back_only", "reply_and_poke_back"),
            source=source,
        )


@dataclass(frozen=True)
class PokePolicy:
    enabled: bool = False
    trigger_probability: float = 1.0
    replies: tuple[str, ...] = DEFAULT_REPLIES
    back_probability: float = 0.0
    back_times: int = 1
    model_reply_enabled: bool = False
    model_reply_probability: float = 0.3
    context_reply_enabled: bool = False
    context_delay_seconds: int = 5
    poke_response_mode: str = DEFAULT_POKE_RESPONSE_MODE
    poke_decision_engine: str = DEFAULT_POKE_DECISION_ENGINE
    super_poke_enabled: bool = True
    super_poke_probability: float = SUPER_POKE_DEFAULT_PROBABILITY
    super_poke_times: int = SUPER_POKE_DEFAULT_TIMES
    super_poke_cooldown_seconds: int = SUPER_POKE_DEFAULT_COOLDOWN_SECONDS

    @classmethod
    def parse(cls, value):
        if value is None:
            value = {}
        if type(value) is not dict or set(value) - {
                "enabled", "trigger_probability", "replies", "back_probability", "back_times",
                "model_reply_enabled", "model_reply_probability",
                "context_reply_enabled", "context_delay_seconds",
                "poke_response_mode", "poke_decision_engine",
                "super_poke_enabled", "super_poke_probability",
                "super_poke_times", "super_poke_cooldown_seconds"}:
            raise ValueError("poke settings contain unknown fields")
        enabled = value.get("enabled", False)
        replies = value.get("replies", list(DEFAULT_REPLIES))
        model_reply_enabled = value.get("model_reply_enabled", False)
        context_reply_enabled = value.get("context_reply_enabled", False)
        context_delay_seconds = value.get("context_delay_seconds", 5)
        poke_response_mode = value.get("poke_response_mode", DEFAULT_POKE_RESPONSE_MODE)
        poke_decision_engine = value.get("poke_decision_engine", DEFAULT_POKE_DECISION_ENGINE)
        super_poke_enabled = value.get("super_poke_enabled", True)
        super_poke_times = value.get("super_poke_times", SUPER_POKE_DEFAULT_TIMES)
        super_poke_cooldown_seconds = value.get("super_poke_cooldown_seconds", SUPER_POKE_DEFAULT_COOLDOWN_SECONDS)
        if (type(enabled) is not bool or type(model_reply_enabled) is not bool
                or type(context_reply_enabled) is not bool
                or type(super_poke_enabled) is not bool
                or type(context_delay_seconds) is not int or not 0 <= context_delay_seconds <= 30
                or type(super_poke_times) is not int or not 2 <= super_poke_times <= MAX_BACK_TIMES
                or type(super_poke_cooldown_seconds) is not int or not 0 <= super_poke_cooldown_seconds <= 86400
                or type(poke_response_mode) is not str or poke_response_mode not in POKE_RESPONSE_MODES
                or type(poke_decision_engine) is not str or poke_decision_engine not in POKE_DECISION_ENGINES
                or type(replies) is not list or not 1 <= len(replies) <= 20):
            raise ValueError("poke switch or replies are invalid")
        if any(type(item) is not str or not item.strip() or len(item) > 120 for item in replies):
            raise ValueError("poke replies must be short nonempty strings")

        def probability(name, default):
            number = value.get(name, default)
            if type(number) not in (int, float) or not isfinite(number) or not 0 <= number <= 1:
                raise ValueError("poke probability must be between zero and one")
            return float(number)

        back_times = value.get("back_times", 1)
        if type(back_times) is not int or not 1 <= back_times <= MAX_BACK_TIMES:
            raise ValueError("poke back count must be between one and five")

        return cls(
            enabled,
            probability("trigger_probability", 1.0),
            tuple(item.strip() for item in replies),
            probability("back_probability", 0.0),
            back_times,
            model_reply_enabled,
            probability("model_reply_probability", 0.3),
            context_reply_enabled,
            context_delay_seconds,
            poke_response_mode,
            poke_decision_engine,
            super_poke_enabled,
            probability("super_poke_probability", SUPER_POKE_DEFAULT_PROBABILITY),
            super_poke_times,
            super_poke_cooldown_seconds,
        )

    @staticmethod
    def _fraction(event_key, purpose):
        return int(digest([event_key, purpose])[:13], 16) / 0x10000000000000

    def pick_reply(self, event_key) -> str:
        index = int(digest([event_key, "reply"])[:13], 16) % len(self.replies)
        return self.replies[index]

    @staticmethod
    def pick_flavor_hint(event_key, *, super_poke: bool = False) -> str:
        if super_poke:
            return SUPER_POKE_FLAVOR_HINT
        index = int(digest([event_key, "flavor"])[:13], 16) % len(POKE_FLAVOR_HINTS)
        return POKE_FLAVOR_HINTS[index]

    @staticmethod
    def pick_super_poke_reply(event_key) -> str:
        index = int(digest([event_key, "super_poke_reply"])[:13], 16) % len(SUPER_POKE_REPLIES)
        return SUPER_POKE_REPLIES[index]

    def should_super_poke(self, event_key) -> bool:
        return (self.enabled and self.trigger_probability > 0.0
                and self.back_probability > 0.0
                and self.super_poke_enabled and self.super_poke_probability > 0.0
                and self._fraction(event_key, "super_poke") < self.super_poke_probability)

    def should_reply(self, event_key) -> bool:
        return self.enabled and self._fraction(event_key, "trigger") < self.trigger_probability

    def should_poke_back(self, event_key) -> bool:
        return self.enabled and self._fraction(event_key, "back") < self.back_probability

    def reply_for(self, event_key):
        if not self.should_reply(event_key):
            return None
        return self.pick_reply(event_key)

    def use_model_reply(self, event_key):
        return (self.model_reply_enabled
                and self._fraction(event_key, "model_reply") < self.model_reply_probability)

    def poke_back(self, event_key):
        return self._fraction(event_key, "back") < self.back_probability

    def clamp_action(self, action: str) -> str:
        """Keep a model-selected action inside the operator's hard probability/mode rails."""
        if action not in POKE_ACTIONS:
            return "ignore"
        allow_reply = self.trigger_probability > 0.0
        allow_back = self.back_probability > 0.0
        reply = action in ("reply_only", "reply_and_poke_back") and allow_reply
        back = action in ("poke_back_only", "reply_and_poke_back") and allow_back
        if self.poke_response_mode == "after_reply_legacy" and not reply:
            back = False
        if reply and back:
            return "reply_and_poke_back"
        if reply:
            return "reply_only"
        if back:
            return "poke_back_only"
        return "ignore"

    def allowed_actions(self) -> tuple[str, ...]:
        allowed = ["ignore"]
        allow_reply = self.trigger_probability > 0.0
        allow_back = self.back_probability > 0.0
        if allow_back and self.poke_response_mode != "after_reply_legacy":
            allowed.append("poke_back_only")
        if allow_reply:
            allowed.append("reply_only")
        if allow_reply and allow_back:
            allowed.append("reply_and_poke_back")
        return tuple(allowed)

    def decide_local(self, event_key) -> PokeDecision:
        """Decide decoupled text reply & poke-back using deterministic local probabilities."""
        if not self.enabled:
            return PokeDecision.from_action("ignore", source="disabled")
        mode = self.poke_response_mode
        if mode == "after_reply_legacy":
            if not self.should_reply(event_key):
                return PokeDecision.from_action("ignore", source="rules")
            action = "reply_and_poke_back" if self.should_poke_back(event_key) else "reply_only"
            return PokeDecision.from_action(action, source="rules")
        if mode == "weighted_pool":
            r = self.trigger_probability
            b = self.back_probability
            w_ignore = max(0.0, 1.0 - max(r, b))
            w_back = b
            w_reply = r
            w_both = r * b
            total = w_ignore + w_back + w_reply + w_both
            if total <= 0.0:
                return PokeDecision.from_action("ignore", source="rules")
            draw = self._fraction(event_key, "weighted_pool") * total
            cursor = 0.0
            for action, weight in (
                ("ignore", w_ignore),
                ("poke_back_only", w_back),
                ("reply_only", w_reply),
                ("reply_and_poke_back", w_both),
            ):
                if weight <= 0.0:
                    continue
                cursor += weight
                if draw < cursor:
                    return PokeDecision.from_action(action, source="rules")
            return PokeDecision.from_action("reply_and_poke_back" if w_both > 0 else "ignore", source="rules")
        # Default: independent Bernoulli draws unlocking all 4 outcomes (including poke_back_only).
        reply = self.should_reply(event_key)
        back = self.should_poke_back(event_key)
        if reply and back:
            action = "reply_and_poke_back"
        elif reply:
            action = "reply_only"
        elif back:
            action = "poke_back_only"
        else:
            action = "ignore"
        return PokeDecision.from_action(action, source="rules")


class SuperPokeRateLimiter:
    """Bounded anti-flood rate limiter for the rare 5-poke counterattack easter egg."""

    def __init__(self, *, max_keys: int = SUPER_POKE_MAX_TRACKED_KEYS,
                 scope_gap_seconds: int = SUPER_POKE_MIN_SCOPE_GAP_SECONDS):
        self._max_keys = max(8, int(max_keys))
        self._scope_gap_seconds = max(0, int(scope_gap_seconds))
        self._by_sender: dict[tuple[str, str], float] = {}
        self._by_scope: dict[str, float] = {}

    def _evict(self, bucket: dict):
        while len(bucket) > self._max_keys:
            bucket.pop(next(iter(bucket)))

    def allow(self, scope_key: str, sender_id: str, *, at,
              cooldown_seconds: int = SUPER_POKE_DEFAULT_COOLDOWN_SECONDS,
              record: bool = True) -> bool:
        now_ts = at.timestamp() if hasattr(at, "timestamp") else float(at)
        cooldown = max(0, int(cooldown_seconds))
        sender_key = (str(scope_key), str(sender_id))
        last_sender = self._by_sender.get(sender_key)
        if last_sender is not None and (now_ts - last_sender) < cooldown:
            return False
        scope_gap = min(cooldown, self._scope_gap_seconds) if cooldown > 0 else 0
        last_scope = self._by_scope.get(str(scope_key))
        if scope_gap > 0 and last_scope is not None and (now_ts - last_scope) < scope_gap:
            return False
        if record:
            self._by_sender.pop(sender_key, None)
            self._by_sender[sender_key] = now_ts
            self._evict(self._by_sender)
            scope_id = str(scope_key)
            self._by_scope.pop(scope_id, None)
            self._by_scope[scope_id] = now_ts
            self._evict(self._by_scope)
        return True


@dataclass(frozen=True)
class PokeReplyJob:
    context: TaskContext
    role_instruction: str
    event_key: str
    mode: str = "reply"
    recent_context: str = ""
    poker_label: str = ""
    super_poke: bool = False


class PokeReplyModel:
    """Generate one ephemeral response without recording a human conversation turn."""

    def __init__(self, runtime, *, now):
        self.runtime, self.now = runtime, now
        self.app = self.tasks = self.gateway = self.runner = None
        self.pending = {}
        self.results = {}
        self.invocations = set()
        self.closed = False
        self.registrations = (TaskRegistration(TaskDefinition(
            MODEL_REPLY_KIND, MODEL_REPLY_OWNER, "conversation.reply", Lane.BACKGROUND,
            timeout_seconds=POKE_BUDGET_SECONDS, max_attempts=1, concurrency=4), self.validate),)

    def attach(self, app):
        if app.runtime is not self.runtime:
            raise ValueError("poke model task must share its original runtime")
        self.app, self.tasks, self.gateway = app, app.tasks, app.gateway
        self.runner = ExactTaskRunner(self.tasks, frozenset({MODEL_REPLY_KIND}), self.generate,
                                      waiting=app.background_waiting)

    @outcome
    def validate(self, spec, at):
        self.app.require_running()
        job = self.pending.get(spec.task_id)
        if self.closed or job is None or job.context != spec.context or digest(job) != spec.request_ref:
            raise TaskError("poke_model_input_unavailable", "the original poke context is unavailable")
        require(self.tasks.check_context_access(job.context, action="conversation.reply", observed_at=at))
        return True

    async def reply(self, context, role_instruction, event_key, *, mode: str = "reply",
                    recent_context: str = "", poker_label: str = "", super_poke: bool = False):
        """Run one supervised poke reply attempt and return its text.

        The empty string means the model deliberately chose not to join a
        context stream (``[SKIP]``).  A failed attempt raises its stable
        ``TaskError`` code instead of returning ``None``: the owners would read
        ``None`` as "nothing to say" or as a preset fallback, and the code would
        never reach their logs.
        """
        if self.closed or self.runner is None:
            raise TaskError("poke_model_unavailable", "the supervised poke model is unavailable")
        if mode not in ("reply", "context"):
            raise TaskError("poke_model_context_invalid", "the poke reply mode is invalid")
        if not isinstance(context, TaskContext) or not isinstance(role_instruction, str) or not role_instruction.strip():
            raise TaskError("poke_model_context_invalid", "the original role context is unavailable")
        task_id = ("poke-context-reply-" if mode == "context" else "poke-reply-") + digest(event_key)
        job = PokeReplyJob(context, role_instruction, event_key, mode,
                           str(recent_context or "").strip(), str(poker_label or "").strip(),
                           bool(super_poke))
        self.pending[task_id] = job
        invocation = asyncio.current_task()
        self.invocations.add(invocation)
        try:
            now = self.tasks.now()
            submitted = require(self.tasks.submit(TaskSpec(task_id, context, MODEL_REPLY_KIND, digest(job),
                event_key, now, now + timedelta(seconds=POKE_BUDGET_SECONDS))))
            if submitted.state != "created":
                # The deterministic task id already owns this poke attempt (for
                # example a row left by a host restart). The ledger is
                # authoritative and a second submission cannot run, so say that
                # instead of reporting an empty reply.
                raise TaskError("poke_model_already_submitted",
                                "the original poke attempt is already recorded")
            outcome = await self.runner.run(context, task_id)
            if outcome.failure is not None:
                raise TaskError(outcome.failure.code, outcome.failure.reason)
            attempt = outcome.unwrap()
            code = attempt.stop_code
            if code is not None:
                # A failed attempt is not "nothing to say": hand its stable code
                # to the owner instead of collapsing it into an empty reply.
                raise TaskError(code, "the poke model attempt did not produce a reply")
            if task_id not in self.results:
                raise TaskError("poke_model_result_missing", "the poke model attempt produced no result")
            return self.results.pop(task_id, None)
        finally:
            self.pending.pop(task_id, None)
            self.results.pop(task_id, None)
            self.invocations.discard(invocation)

    async def generate(self, run):
        job = self.pending[run.task.task_id]
        at = self.tasks.now()
        trigger = BackgroundPromptTrigger("poke-" + digest(job.event_key), job.context.actor.principal,
                                          job.context.scope, at)
        poker_label = str(getattr(job, "poker_label", "") or "").strip()
        if poker_label:
            notice_text = f"当前聊天中收到了一次来自「{poker_label}」的戳一戳提示。"
        else:
            notice_text = "当前聊天中收到了一次戳一戳提示。"
        role_state = getattr(self.app, "role_state", None)
        if role_state is not None:
            try:
                view = role_state.read(job.context, at=at, injection=True)
                values = view.get("values") if isinstance(view, dict) else None
                if isinstance(values, dict):
                    parts = []
                    if isinstance(values.get("energy"), int):
                        parts.append(f"精力={values['energy']}")
                    for key, label in (("sleep", "作息"), ("busy", "状态")):
                        if isinstance(values.get(key), str) and values[key].strip():
                            parts.append(f"{label}={values[key].strip()[:60]}")
                    mood_val = values.get("mood")
                    if isinstance(mood_val, str) and mood_val.strip():
                        parts.append(f"心情={mood_val.strip()[:60]}")
                    elif isinstance(mood_val, dict) and isinstance(mood_val.get("description"), str) and mood_val["description"].strip():
                        parts.append(f"心情={mood_val['description'].strip()[:60]}")
                    if parts:
                        notice_text += "（角色当前自身状态参考：" + "，".join(parts) + "）"
            except Exception:
                pass
        recent_text = str(getattr(job, "recent_context", "") or "").strip()
        if recent_text:
            notice_text += "\n" + recent_text
        context_mode = job.mode == "context"
        if not context_mode:
            flavor_hint = PokePolicy.pick_flavor_hint(
                job.event_key, super_poke=bool(getattr(job, "super_poke", False)))
            notice_text += "\n本轮互动风味参考：" + flavor_hint
        material = PromptMaterial(MODEL_REPLY_OWNER, "native_poke_notice", notice_text)
        prompt_text = CONTEXT_STREAM_PROMPT if context_mode else MODEL_REPLY_PROMPT
        request = PromptRequest(trigger, job.role_instruction,
            SealedForegroundContext((material,), (), ()), prompt_text, job.context.role_binding)
        try:
            completion = await self.gateway.generate(run, request)
        except TaskError as error:
            # One model session per task: ``LocalModelGateway.open_session``
            # records the task's single ``model_requests`` row in the same
            # transaction that adopts the plan, and no code path releases it.
            # A second ``generate`` for this run therefore cannot reach a
            # provider; it can only raise ``model_request_already_started``
            # (open_session's own sentinel check) before the first attempt's
            # cause is ever inspected. Retrying here used to replace the true
            # failure -- ``model_usage_unknown`` after a transport failure,
            # ``model_timeout``, a wire-contract rejection -- with that
            # sentinel and hid it from every owner log. Keep the first, honest
            # failure and let the owner fall back. The retries that are sound
            # (one contract fallback to another provider, one raised ceiling)
            # already live inside the gateway and stay bounded there.
            logger.warning("[CompanionV2] 戳一戳模型回复失败，不重试同一任务 mode=%s task=%s kind=%s code=%s",
                           job.mode, run.task.task_id, MODEL_REPLY_KIND, error.code)
            raise
        draft = completion.draft
        text = draft.text.strip() if draft is not None and draft.action == "text" else ""
        if context_mode and (text == "[SKIP]" or text.upper() == "SKIP"):
            run.validate()
            self.results[run.task.task_id] = ""
            return TaskResult("succeeded", result_ref=digest(""))
        if not text or len(text) > 240:
            if completion.call_id:
                self.gateway.ledger.discard(completion.call_id)
            raise TaskError("poke_model_output_invalid", "the poke response was empty or too long")
        run.validate()
        self.results[run.task.task_id] = text
        return TaskResult("succeeded", result_ref=digest(text))

    @property
    def active_handles(self):
        return ((self.runner.active_handles if self.runner is not None else ())
                + tuple("poke-model-" + str(id(task)) for task in self.invocations))

    async def close(self):
        self.closed = True
        if self.runner is not None:
            await self.runner.close()
        if self.invocations:
            await asyncio.wait(tuple(self.invocations), timeout=0.25)
