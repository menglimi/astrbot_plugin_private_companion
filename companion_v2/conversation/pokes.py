"""Policy and supervised model response for native poke notifications."""

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from logging import getLogger
import random
from time import monotonic

from companion_v2.conversation.foreground import BackgroundPromptTrigger, PromptMaterial, PromptRequest, SealedForegroundContext
from companion_v2.execution.models import (Lane, TaskContext, TaskDefinition, TaskError, TaskRegistration, TaskResult,
    TaskSpec, digest, require)
from companion_v2.execution.runner import ExactTaskRunner
from companion_v2.execution.service import outcome
from companion_v2.model_gateway.models import ModelTaskProfile


logger = getLogger(__name__)
DEFAULT_REPLIES = (
    "嗯？怎么了？",
    "在呢，说吧。",
    "刚看到，找我有事？",
    "我在，直说就行。",
    "唔，刚回过神，怎么啦？",
    "这会儿刚好有空，聊两句？",
    "收到信号，什么事？",
    "刚忙完手头这点事，你说。",
    "嗯哼，突然敲我干嘛？",
    "在听呢。",
    "怎么突然想起来找我了？",
    "人还在，没睡着呢。",
)
MAX_BACK_TIMES = 5
SUPER_POKE_DEFAULT_PROBABILITY = 0.01
SUPER_POKE_DEFAULT_TIMES = 5
SUPER_POKE_DEFAULT_COOLDOWN_SECONDS = 300
SUPER_POKE_MIN_SCOPE_GAP_SECONDS = 60
SUPER_POKE_MAX_TRACKED_KEYS = 256
RECENT_POKE_TTL_SECONDS = 1800
RECENT_POKE_MAX_PER_SCOPE = 6
RECENT_POKE_MAX_SCOPES = 256
POKE_FLAVOR_HINTS = (
    "顺口带一句自己手头正在做的小事或眼前画面，自然把话头接过来。",
    "带着轻快的好奇随口一问，看看对方是不是刚想到什么有意思的事。",
    "带一点刚从走神里回过味来、或微微犯困的松弛慵懒劲儿，随口应一声。",
    "像熟识老友打照面那样带着淡淡笑意稳稳接住，温润自然不客套。",
    "故意端起一点一本正经的冷幽默小反差，轻巧好玩又不显刻意。",
    "先给一个三五个字的短促真实反应，像手机刚震了一下随手敲出来的字。",
    "带一点嘴硬、微嗔或熟人间的俏皮回敬，表面嫌弃里透着亲近。",
    "顺手抛一个眼下时段的轻巧小念头或日常小槽点，把聊天节奏带活。",
)
PLAYFUL_BURST_FLAVOR_HINT = "这次你打算俏皮或带点小傲娇地连戳回去两三下。顺着当下的心情随口回敬一句，不用解释次数。"
SUPER_POKE_FLAVOR_HINT = "这次你被逗上头或彻底炸毛，打算一口气连戳回去反击！顺着真实脾气鲜活回一句，不用解释次数和触发规则。"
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
POKE_BACK_INTENSITIES = ("normal", "playful_burst", "super_burst")
SUPER_POKE_TRIGGER_MODES = ("laya_semantic", "hybrid", "probability")
DEFAULT_SUPER_POKE_TRIGGER_MODE = "laya_semantic"
# Explicit LLM tool poke limits are decoupled from passive auto-poke-back MAX_BACK_TIMES (5).
# 0 means unlimited (aligned with qq_emoji_react); natural finger-tap jitter and gentle burst
# backoff keep rapid pokes human-paced without artificial low caps.
MAX_TOOL_POKE_TIMES = 50
POKE_TOOL_SCHEMA_MAX_TIMES = 30
MAX_TOOL_RATE_LIMIT_PER_MIN = 300
DEFAULT_TOOL_MAX_TIMES = 5
DEFAULT_TOOL_RATE_LIMIT_PER_MIN = 12
DEFAULT_POKE_PACING_MIN_MS = 350
DEFAULT_POKE_PACING_MAX_MS = 700
ACTIVE_POKE_PACING_MIN_MS = 350
ACTIVE_POKE_PACING_MAX_MS = 700
POKE_LONG_BURST_BACKOFF_THRESHOLD = 6
POKE_LONG_BURST_EXTRA_MIN_MS = 80
POKE_LONG_BURST_EXTRA_MAX_MS = 200


def sample_poke_pacing_seconds(
    min_ms: int = DEFAULT_POKE_PACING_MIN_MS,
    max_ms: int = DEFAULT_POKE_PACING_MAX_MS,
    *,
    step_index: int = 0,
) -> float:
    """Return a human finger-tap jitter interval in seconds with gentle backoff on >=6 pokes."""
    low = max(0, int(min_ms))
    high = max(low, int(max_ms))
    if high <= 0:
        return 0.0
    base_ms = float(low) if low == high else random.uniform(low, high)
    if int(step_index) >= POKE_LONG_BURST_BACKOFF_THRESHOLD - 1:
        base_ms += random.uniform(POKE_LONG_BURST_EXTRA_MIN_MS, POKE_LONG_BURST_EXTRA_MAX_MS)
    return base_ms / 1000.0
MODEL_REPLY_KIND = "conversation.poke_reply"
MODEL_REPLY_OWNER = "conversation.pokes"
MODEL_REPLY_PROMPT = (
    "聊天窗口里刚传来对方的一次轻触互动。顺着角色真实的脾气、说话习惯、此刻状态与本轮风味提示随手回一句——"
    "完全不必围着这个提醒动作本身打转，可以顺嘴提手头的事、反问一句、迷糊应一声、冷幽默接招，或按角色性子傲娇回敬、顺势反戳。"
    "只写一条鲜活简短、像真人随手发出的单行聊天短句，不写动作括号旁白，不解释规则，也不编造没发生的事。\n"
    "输出必须是 JSON 对象，格式：{\"text\": \"回复正文\", \"claims\": [{\"id\": \"c1\", \"kind\": \"subjective\", \"statement\": \"与正文相同的一句话\", \"evidence\": null}]}。"
    "不要输出 JSON 之外的任何文字。"
)
CONTEXT_STREAM_PROMPT = (
    "对方刚向你发起了一次互动提醒，附上了最近几十秒内的几条群聊记录（标有「戳你的人」的是发起互动的群友，标有「我」的是你自己刚说过的话）。"
    "按下面四点决定要不要顺势接话：\n"
    "1. 只看最近几十秒内还没接住的新话头，不翻更早已经聊完的旧账；\n"
    "2. 认准说话人，别把旁人的话安到发起互动的群友头上；\n"
    "3. 如果正有人抛话头、问问题、提到你，或者对方就是想拉你一起凑个热闹，就按角色真实性格随口接一句简短鲜活的群聊短句；\n"
    "4. 如果话题已经收住或与你无关，直接输出 [SKIP]。\n"
    "回复保持单行简短自然，像群里熟人随口搭话，不解释规则。\n"
    "输出必须是 JSON 对象，格式：{\"text\": \"回复正文\", \"claims\": [{\"id\": \"c1\", \"kind\": \"subjective\", \"statement\": \"与正文相同的一句话\", \"evidence\": null}]}。"
    "决定不接话时输出：{\"text\": \"[SKIP]\", \"claims\": [{\"id\": \"c1\", \"kind\": \"subjective\", \"statement\": \"[SKIP]\", \"evidence\": null}]}。"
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
    intensity: str = "normal"
    intensity_from_semantic: bool = False

    @classmethod
    def from_action(
        cls,
        action: str,
        *,
        source: str = "rules",
        intensity: str = "normal",
        intensity_from_semantic: bool = False,
    ) -> "PokeDecision":
        if action not in POKE_ACTIONS:
            raise ValueError(f"unknown poke action: {action!r}")
        normalized_intensity = intensity if intensity in POKE_BACK_INTENSITIES else "normal"
        return cls(
            action=action,
            should_reply=action in ("reply_only", "reply_and_poke_back"),
            should_poke_back=action in ("poke_back_only", "reply_and_poke_back"),
            source=source,
            intensity=normalized_intensity,
            intensity_from_semantic=bool(intensity_from_semantic),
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
    super_poke_enabled: bool = False
    super_poke_probability: float = SUPER_POKE_DEFAULT_PROBABILITY
    super_poke_times: int = SUPER_POKE_DEFAULT_TIMES
    super_poke_cooldown_seconds: int = SUPER_POKE_DEFAULT_COOLDOWN_SECONDS
    super_poke_trigger_mode: str = DEFAULT_SUPER_POKE_TRIGGER_MODE
    tool_max_times: int = DEFAULT_TOOL_MAX_TIMES
    tool_rate_limit_per_min: int = DEFAULT_TOOL_RATE_LIMIT_PER_MIN
    poke_pacing_min_ms: int = DEFAULT_POKE_PACING_MIN_MS
    poke_pacing_max_ms: int = DEFAULT_POKE_PACING_MAX_MS
    super_poke_back_only_enabled: bool = False

    @classmethod
    def parse(cls, value):
        if value is None:
            value = {}
        if type(value) is not dict or set(value) - {
                "enabled", "trigger_probability", "replies", "back_probability", "back_times",
                "model_reply_enabled", "model_reply_probability",
                "context_reply_enabled", "context_delay_seconds",
                "poke_response_mode", "poke_decision_engine",
                "super_poke_enabled", "super_poke_back_only_enabled", "super_poke_probability",
                "super_poke_times", "super_poke_cooldown_seconds",
                "super_poke_trigger_mode", "tool_max_times", "tool_rate_limit_per_min",
                "poke_pacing_min_ms", "poke_pacing_max_ms"}:
            raise ValueError("poke settings contain unknown fields")
        enabled = value.get("enabled", False)
        replies = value.get("replies", list(DEFAULT_REPLIES))
        model_reply_enabled = value.get("model_reply_enabled", False)
        context_reply_enabled = value.get("context_reply_enabled", False)
        context_delay_seconds = value.get("context_delay_seconds", 5)
        poke_response_mode = value.get("poke_response_mode", DEFAULT_POKE_RESPONSE_MODE)
        poke_decision_engine = value.get("poke_decision_engine", DEFAULT_POKE_DECISION_ENGINE)
        super_poke_enabled = value.get("super_poke_enabled", False)
        super_poke_back_only_enabled = value.get("super_poke_back_only_enabled", False)
        super_poke_times = value.get("super_poke_times", SUPER_POKE_DEFAULT_TIMES)
        super_poke_cooldown_seconds = value.get("super_poke_cooldown_seconds", SUPER_POKE_DEFAULT_COOLDOWN_SECONDS)
        super_poke_trigger_mode = value.get("super_poke_trigger_mode", DEFAULT_SUPER_POKE_TRIGGER_MODE)
        tool_max_times = value.get("tool_max_times", DEFAULT_TOOL_MAX_TIMES)
        tool_rate_limit_per_min = value.get("tool_rate_limit_per_min", DEFAULT_TOOL_RATE_LIMIT_PER_MIN)
        poke_pacing_min_ms = value.get("poke_pacing_min_ms", DEFAULT_POKE_PACING_MIN_MS)
        poke_pacing_max_ms = value.get("poke_pacing_max_ms", DEFAULT_POKE_PACING_MAX_MS)
        if (type(enabled) is not bool or type(model_reply_enabled) is not bool
                or type(context_reply_enabled) is not bool
                or type(super_poke_enabled) is not bool
                or type(super_poke_back_only_enabled) is not bool
                or type(context_delay_seconds) is not int or not 0 <= context_delay_seconds <= 30
                or type(super_poke_times) is not int or not 2 <= super_poke_times <= MAX_BACK_TIMES
                or type(super_poke_cooldown_seconds) is not int or not 0 <= super_poke_cooldown_seconds <= 86400
                or type(poke_response_mode) is not str or poke_response_mode not in POKE_RESPONSE_MODES
                or type(poke_decision_engine) is not str or poke_decision_engine not in POKE_DECISION_ENGINES
                or type(super_poke_trigger_mode) is not str or super_poke_trigger_mode not in SUPER_POKE_TRIGGER_MODES
                or type(tool_max_times) is not int or not 0 <= tool_max_times <= MAX_TOOL_POKE_TIMES
                or type(tool_rate_limit_per_min) is not int or not 0 <= tool_rate_limit_per_min <= MAX_TOOL_RATE_LIMIT_PER_MIN
                or type(poke_pacing_min_ms) is not int or not 100 <= poke_pacing_min_ms <= 2000
                or type(poke_pacing_max_ms) is not int or not 100 <= poke_pacing_max_ms <= 3000
                or poke_pacing_min_ms > poke_pacing_max_ms
                or type(replies) is not list or not 1 <= len(replies) <= 20):
            raise ValueError("poke switch or replies are invalid")
        if any(type(item) is not str or not item.strip() or len(item) > 120 for item in replies):
            raise ValueError("poke replies must be short nonempty strings")

        def probability(name, default):
            number = value.get(name, default)
            if type(number) not in (int, float) or not 0 <= number <= 1:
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
            super_poke_trigger_mode,
            tool_max_times,
            tool_rate_limit_per_min,
            poke_pacing_min_ms,
            poke_pacing_max_ms,
            super_poke_back_only_enabled=super_poke_back_only_enabled,
        )

    @staticmethod
    def _fraction(event_key, purpose):
        return int(digest([event_key, purpose])[:13], 16) / 0x10000000000000

    def pick_reply(self, event_key) -> str:
        index = int(digest([event_key, "reply"])[:13], 16) % len(self.replies)
        return self.replies[index]

    @staticmethod
    def pick_flavor_hint(event_key, *, super_poke: bool = False, intensity: str = "normal") -> str:
        if super_poke or intensity == "super_burst":
            return SUPER_POKE_FLAVOR_HINT
        if intensity == "playful_burst":
            return PLAYFUL_BURST_FLAVOR_HINT
        index = int(digest([event_key, "flavor"])[:13], 16) % len(POKE_FLAVOR_HINTS)
        return POKE_FLAVOR_HINTS[index]

    def resolve_playful_burst_times(self, event_key) -> int:
        """Map ``playful_burst`` to 2 or 3 pokes, clamped to configured bounds."""
        desired = 2 if self._fraction(event_key, "playful_burst") < 0.5 else 3
        upper = max(self.back_times, min(MAX_BACK_TIMES, self.super_poke_times))
        return max(self.back_times, min(upper, desired))

    @staticmethod
    def pick_super_poke_reply(event_key) -> str:
        index = int(digest([event_key, "super_poke_reply"])[:13], 16) % len(SUPER_POKE_REPLIES)
        return SUPER_POKE_REPLIES[index]

    def should_super_poke(self, event_key, *, decision: PokeDecision | None = None) -> bool:
        if decision is not None and (
            not decision.should_poke_back or not (decision.should_reply or self.super_poke_back_only_enabled)
        ):
            return False
        return (self.enabled and self.trigger_probability > 0.0
                and self.super_poke_times > self.back_times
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


class ToolPokeRateLimiter:
    """Bounded per-scope sliding 60-second anti-flood limiter for active interaction.poke."""

    def __init__(self, *, window_seconds: float = 60.0, max_scopes: int = SUPER_POKE_MAX_TRACKED_KEYS):
        self._window_seconds = max(1.0, float(window_seconds))
        self._max_scopes = max(8, int(max_scopes))
        self._events: dict[str, list[float]] = {}

    def _prune(self, scope_key: str, now_ts: float) -> list[float]:
        cutoff = now_ts - self._window_seconds
        alive = [ts for ts in self._events.get(scope_key, ()) if ts >= cutoff]
        if alive:
            self._events[scope_key] = alive
        else:
            self._events.pop(scope_key, None)
        return alive

    def remaining(self, scope_key: str, *, limit_per_min: int, now_ts: float | None = None) -> int | None:
        limit = int(limit_per_min)
        if limit <= 0:
            return None
        current = monotonic() if now_ts is None else float(now_ts)
        alive = self._prune(str(scope_key), current)
        return max(0, limit - len(alive))

    def record(self, scope_key: str, *, count: int = 1, now_ts: float | None = None) -> None:
        hits = max(0, int(count))
        if hits <= 0:
            return
        key = str(scope_key)
        current = monotonic() if now_ts is None else float(now_ts)
        alive = list(self._prune(key, current))
        alive.extend([current] * hits)
        self._events.pop(key, None)
        self._events[key] = alive[-512:]
        while len(self._events) > self._max_scopes:
            self._events.pop(next(iter(self._events)))


class RecentPokeReplyBuffer:
    """Bounded per-scope TTL ring buffer of recent poke replies to prevent mode collapse."""

    def __init__(self, *, ttl_seconds: int = RECENT_POKE_TTL_SECONDS,
                 max_per_scope: int = RECENT_POKE_MAX_PER_SCOPE,
                 max_scopes: int = RECENT_POKE_MAX_SCOPES):
        self._ttl_seconds = max(1, int(ttl_seconds))
        self._max_per_scope = max(1, int(max_per_scope))
        self._max_scopes = max(8, int(max_scopes))
        self._entries: dict[str, list[tuple[float, str]]] = {}

    @staticmethod
    def _ts(at) -> float:
        return at.timestamp() if hasattr(at, "timestamp") else float(at)

    def _prune_scope(self, scope_key: str, now_ts: float) -> list[tuple[float, str]]:
        items = self._entries.get(scope_key)
        if not items:
            return []
        cutoff = now_ts - self._ttl_seconds
        alive = [(ts, text) for ts, text in items if ts >= cutoff]
        if alive:
            self._entries[scope_key] = alive[-self._max_per_scope:]
        else:
            self._entries.pop(scope_key, None)
        return self._entries.get(scope_key, [])

    def recent(self, scope_key: str, *, at) -> tuple[str, ...]:
        key = str(scope_key or "").strip()
        if not key:
            return ()
        alive = self._prune_scope(key, self._ts(at))
        return tuple(text for _, text in alive)

    def record(self, scope_key: str, text: str, *, at) -> None:
        key = str(scope_key or "").strip()
        clean = " ".join(str(text or "").split()).strip()
        if not key or not clean:
            return
        now_ts = self._ts(at)
        alive = list(self._prune_scope(key, now_ts))
        alive.append((now_ts, clean[:120]))
        self._entries.pop(key, None)
        self._entries[key] = alive[-self._max_per_scope:]
        while len(self._entries) > self._max_scopes:
            self._entries.pop(next(iter(self._entries)))


@dataclass(frozen=True)
class PokeReplyJob:
    context: TaskContext
    role_instruction: str
    event_key: str
    mode: str = "reply"
    recent_context: str = ""
    poker_label: str = ""
    super_poke: bool = False
    recent_count: int = 1
    poke_back_times: int = 0
    poke_intensity: str = "normal"


class PokeReplyModel:
    """Generate one ephemeral response without recording a human conversation turn."""

    def __init__(self, runtime, *, now):
        self.runtime, self.now = runtime, now
        self.app = self.tasks = self.gateway = self.runner = None
        self.pending = {}
        self.results = {}
        self.invocations = set()
        self.closed = False
        self._recent_replies = RecentPokeReplyBuffer()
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
                    recent_context: str = "", poker_label: str = "", super_poke: bool = False,
                    recent_count: int = 1, poke_back_times: int = 0, poke_intensity: str = "normal"):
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
        normalized_intensity = poke_intensity if poke_intensity in POKE_BACK_INTENSITIES else "normal"
        job = PokeReplyJob(context, role_instruction, event_key, mode,
                           str(recent_context or "").strip(), str(poker_label or "").strip(),
                           bool(super_poke), recent_count,
                           max(0, int(poke_back_times or 0)), normalized_intensity)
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
        notice_text = f"「{poker_label}」刚刚戳了你一下。" if poker_label else "对方刚刚戳了你一下。"
        if job.recent_count > 1:
            notice_text += f"这是对方在本会话近十分钟内第 {job.recent_count} 次戳你。"
        poke_back_times = max(0, int(getattr(job, "poke_back_times", 0) or 0))
        if poke_back_times >= 4:
            notice_text += f"你这轮决定一口气连戳回去 {poke_back_times} 下反击。"
        elif poke_back_times >= 2:
            notice_text += f"你这轮决定顺手连戳回去 {poke_back_times} 下逗逗对方。"
        elif poke_back_times == 1:
            notice_text += "你这轮顺手回戳了对方 1 下。"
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
        scope_key = str(getattr(job.context.scope, "key", None) or job.context.key)
        if not context_mode:
            flavor_hint = PokePolicy.pick_flavor_hint(
                job.event_key,
                super_poke=bool(getattr(job, "super_poke", False)),
                intensity=str(getattr(job, "poke_intensity", "normal") or "normal"),
            )
            notice_text += "\n本轮互动风味参考：" + flavor_hint
        recent_used = self._recent_replies.recent(scope_key, at=at)
        if recent_used:
            history_summary = " / ".join(f"「{item}」" for item in recent_used)
            notice_text += (
                "\n刚才已用过的回应（请换不同的开头、句式和角度，不要复读）："
                + history_summary
            )
        material = PromptMaterial(MODEL_REPLY_OWNER, "native_poke_notice", notice_text)
        prompt_text = CONTEXT_STREAM_PROMPT if context_mode else MODEL_REPLY_PROMPT
        request = PromptRequest(
            trigger,
            job.role_instruction,
            SealedForegroundContext((material,), (), ()),
            prompt_text,
            job.context.role_binding,
            output_format="poke_reply",
            response_format="json_object",
        )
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
        self._recent_replies.record(scope_key, text, at=at)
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
