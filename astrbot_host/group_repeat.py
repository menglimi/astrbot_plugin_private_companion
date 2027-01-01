"""Smart group repeat actions: multi-line pool, N-1 speculative prefetch, freshness gate & prewarm pool."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import inspect
from io import BytesIO
import json
import logging
import math
from pathlib import Path
import random
import re
import time
from typing import Any

from astrbot.api.event import MessageEventResult
from astrbot.core.message.components import Image, Plain, Reply
from PIL import Image as PillowImage

from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.media.models import open_bounded_image
from companion_v2.conversation.group_interjection import REPEAT_FOLLOW, REPEAT_INTERRUPT
from companion_v2.conversation.group_timing import clean_group_text, repeat_burst, repeat_signature
from companion_v2.conversation.native_participation import _speech_record
from companion_v2.conversation.participation import (
    group_participation_settings,
    parse_interrupt_text_pool,
    resolve_interrupt_image_candidates,
)
from companion_v2.conversation.repeat_actions import (
    GroupRepeatActions,
    PREWARM_MAX_LINES,
    choose_non_repeating_image,
    choose_non_repeating_line,
)
from companion_v2.decision.prompt import (
    GROUP_REPEAT_BURST_KIND_CHOICES,
    GROUP_REPEAT_MEDIA_CHOICE_CHOICES,
    GROUP_REPEAT_WORTHY_CHOICES,
    build_group_repeat_questions,
    group_repeat_worthy_question,
    render_group_repeat_worthy_state,
)
from companion_v2.execution.models import TaskError, digest, require, stamp
from companion_v2.memory.group.access import owner_key


logger = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 20 * 1024 * 1024
GROUP_REPEAT_LAYA_MIN_CONFIDENCE = 0.60
GROUP_REPEAT_LAYA_TIMEOUT_SECONDS = 1.0
PREFETCH_TTL_SECONDS = 20.0
PREWARM_TARGET_LINES = 14
_DEFAULT_INTERRUPT_TIMEOUT_SECONDS = 8.0
TEXT_THEN_IMAGE_PAUSE_MIN_SECONDS = 0.8
TEXT_THEN_IMAGE_PAUSE_MAX_SECONDS = 1.4
_REPEAT_ROUTER_TASK_KINDS = ("conversation.poke_reply", "conversation.reply")
_LEADING_BULLET_RE = re.compile(r"^\s*(?:[-*•·]+|\d+[.)、:：])\s*")
_SURROUNDING_QUOTES = "\"'「」『』“”‘’`"


def _event_native_message_id(event: Any, fallback: str = "") -> str:
    msg = getattr(event, "message_obj", None)
    raw_id = getattr(msg, "message_id", None)
    if raw_id is not None and str(raw_id).strip():
        return str(raw_id).strip()
    return str(fallback or "").strip()


def _persona_pool_hash(persona_instruction: str, custom_pool: Sequence[str]) -> str:
    return digest([str(persona_instruction or "").strip()[:1600], list(custom_pool or ())])


def _extract_llm_text(response: Any) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    for attr in ("completion_text", "text", "content"):
        val = getattr(response, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    chain = getattr(response, "result_chain", None)
    components = getattr(chain, "chain", None) if chain is not None else None
    if isinstance(components, (list, tuple)):
        parts = [str(getattr(item, "text", "") or "").strip() for item in components]
        joined = " ".join(part for part in parts if part).strip()
        if joined:
            return joined
    return ""


def sanitize_interrupt_line(raw: Any, *, burst_signature: str = "") -> str:
    """Clean one generated interrupt line and enforce the Echo Guard."""
    text = _extract_llm_text(raw) if not isinstance(raw, str) else raw
    if not text:
        return ""
    first_line = ""
    for candidate in text.splitlines():
        stripped = _LEADING_BULLET_RE.sub("", candidate).strip().strip(_SURROUNDING_QUOTES).strip()
        if stripped:
            first_line = stripped
            break
    if not first_line:
        return ""
    compact = " ".join(first_line.split()).strip()
    if not compact or len(compact) > 80:
        return ""
    if burst_signature and repeat_signature(compact) == burst_signature:
        return ""
    return compact


def parse_prewarm_lines(raw: Any, *, limit: int = PREWARM_MAX_LINES) -> tuple[str, ...]:
    """Parse 12-16 clean in-character interrupt lines from a stateless prewarm LLM response."""
    text = _extract_llm_text(raw) if not isinstance(raw, str) else raw
    if not text:
        return ()
    candidates: list[str] = []
    stripped = text.strip()
    if stripped.startswith("[") or "```" in stripped:
        fenced = re.sub(r"^```(?:json)?\s*|\s*```$", "", stripped, flags=re.IGNORECASE | re.DOTALL).strip()
        if fenced.startswith("["):
            try:
                parsed = json.loads(fenced)
                if isinstance(parsed, list):
                    candidates.extend(str(item or "") for item in parsed)
            except (TypeError, ValueError):
                pass
    if not candidates:
        candidates = stripped.splitlines()
    cleaned: list[str] = []
    for item in candidates:
        line = _LEADING_BULLET_RE.sub("", str(item or "")).strip().strip(_SURROUNDING_QUOTES).strip()
        line = " ".join(line.split()).strip()
        if 2 <= len(line) <= 60 and line not in cleaned:
            cleaned.append(line)
        if len(cleaned) >= max(1, int(limit)):
            break
    return tuple(cleaned)


def build_interrupt_prompts(
    *,
    persona_instruction: str,
    burst_text: str,
    recent_turns: Sequence[Mapping[str, Any]] = (),
    recent_interrupts: Sequence[str] = (),
    style_examples: Sequence[str] = (),
    mode: str = "hybrid",
) -> tuple[str, str]:
    """Build stateless system/user prompts for one in-character repeat interruption."""
    persona = str(persona_instruction or "").strip()[:1600]
    system_parts = []
    if persona:
        system_parts.append(persona)
    system_parts.append(
        "【群聊打断复读（无状态短句）】\n"
        "群里大家正在连续刷屏复读同一句话。请严格保持上面原人格的说话口吻，即兴发一句 4 到 30 字以内的"
        "自然、俏皮、不端架子的打断短句。\n"
        "规则：只输出这一句纯文本；不要加引号、编号、解释或动作说明；绝对不要照着重复正在刷屏的原句。"
    )
    system_prompt = "\n\n".join(system_parts)

    user_parts = [f"正在刷屏复读的原句：{str(burst_text or '').strip()[:80]}"]
    recent_lines = [
        str(item.get("text") or "").strip()
        for item in (recent_turns or ())[-6:]
        if isinstance(item, Mapping) and str(item.get("text") or "").strip()
    ]
    if recent_lines:
        user_parts.append("最近几条群聊：\n" + "\n".join(f"- {line[:80]}" for line in recent_lines))
    if mode == "hybrid" and style_examples:
        examples = " / ".join(f"「{line}」" for line in list(style_examples)[:6])
        user_parts.append(f"口吻参考示例（借鉴风格和长度，自由发挥，不要照搬）：{examples}")
    if recent_interrupts:
        used = " / ".join(f"「{line}」" for line in list(recent_interrupts)[-6:])
        user_parts.append(f"最近用过的打断语（请换新花样，不要重复）：{used}")
    user_parts.append("请直接输出一句新的打断短句：")
    return system_prompt, "\n".join(user_parts)


def build_prewarm_prompts(
    *,
    persona_instruction: str,
    style_examples: Sequence[str] = (),
    count: int = PREWARM_TARGET_LINES,
) -> tuple[str, str]:
    """Build stateless prompts for idle background pre-warming of 12-16 persona interrupt lines."""
    persona = str(persona_instruction or "").strip()[:1600]
    system_parts = []
    if persona:
        system_parts.append(persona)
    system_parts.append(
        "【群聊打断复读备选池预热】\n"
        "请严格按照以上原人格的说话习惯，一次性想出多句适合在群友刷屏复读时用来俏皮打断的短句。"
        "每句 4 到 26 字，彼此句式和角度不同，不端客服腔，不重复。"
    )
    system_prompt = "\n\n".join(system_parts)
    user_parts = [f"请生成 {max(12, min(16, int(count)))} 句贴合原人格的群聊打断复读短句，每行一句，不要编号，不要引号，不要多余说明。"]
    if style_examples:
        examples = " / ".join(f"「{line}」" for line in list(style_examples)[:6])
        user_parts.append(f"口吻参考示例（不要原样抄写，顺着这种感觉发散）：{examples}")
    return system_prompt, "\n".join(user_parts)


def _read_banter_fast_path_provider_id(*, controller: Any = None, config_reader: Any = None) -> str:
    cfg = None
    if callable(config_reader):
        try:
            cfg = config_reader()
        except Exception:
            cfg = None
    if cfg is None and controller is not None:
        base = getattr(controller, "controller", controller)
        cfg = getattr(base, "config", None)
    if not isinstance(cfg, Mapping):
        return ""
    runtime_cfg = cfg.get("runtime")
    if isinstance(runtime_cfg, Mapping):
        pid = str(runtime_cfg.get("group_banter_fast_path_provider_id") or "").strip()
        if pid:
            return pid
    return ""


def resolve_group_repeat_provider(
    *,
    host_context: Any,
    application: Any = None,
    context: Any = None,
    provider_id: str = "",
    controller: Any = None,
    config_reader: Any = None,
    umo: str | None = None,
    at: Any = None,
) -> tuple[Any | None, str]:
    """Resolve chat provider for repeat interruption strictly honoring user choice.

    Priority:
    1. User-selected ``group_repeat_interrupt_provider_id`` (if non-empty and live).
    2. Auto chain: ``group_banter_fast_path_provider_id`` -> ``conversation.poke_reply``
       -> ``conversation.reply`` -> live default chat provider.
    """
    if host_context is None:
        return None, ""
    from .live_provider_catalog import get_live_provider, list_live_text_providers, provider_id_of

    def _usable(prov: Any) -> bool:
        return prov is not None and callable(getattr(prov, "text_chat", None))

    explicit = str(provider_id or "").strip()
    if explicit:
        picked = get_live_provider(host_context, explicit, kind="text")
        if _usable(picked):
            return picked, provider_id_of(picked) or explicit
        logger.debug("[CompanionV2] 群复读指定打断模型暂不可用，回落自动链 provider_id=%s", explicit)

    candidate_ids: list[str] = []
    banter_pid = _read_banter_fast_path_provider_id(controller=controller, config_reader=config_reader)
    if banter_pid:
        candidate_ids.append(banter_pid)

    router = getattr(application, "router", None) or getattr(getattr(application, "gateway", None), "router", None)
    configuration = getattr(application, "configuration", None) or getattr(router, "configuration", None)
    if router is not None and configuration is not None and context is not None:
        try:
            target = ConfigTarget(
                context.scope.installation_id,
                ConfigLayer.WINDOW,
                context.role_binding.role,
                context.scope,
            )
        except Exception:
            target = None
        profiles = getattr(router, "profiles", None) or {}
        if target is not None:
            for kind in _REPEAT_ROUTER_TASK_KINDS:
                profile = profiles.get(kind)
                if profile is None:
                    continue
                try:
                    outcome = configuration.read(
                        context.actor, target=target, group_id=profile.group, observed_at=at,
                    )
                    snapshot = outcome.unwrap() if getattr(outcome, "is_success", False) else None
                    if snapshot is not None:
                        apply_default = getattr(router, "apply_provider_default", None)
                        provider_default = getattr(router, "provider_default", None)
                        if callable(apply_default) and callable(provider_default):
                            try:
                                snapshot = apply_default(
                                    profile, snapshot, provider_default(context, profile, snapshot)
                                )
                            except Exception:
                                pass
                        for suffix in (".provider", ".fallback"):
                            field_item = snapshot.fields.get(profile.group + suffix)
                            pid = str(getattr(field_item, "value", "") or "").strip()
                            if pid and pid not in candidate_ids:
                                candidate_ids.append(pid)
                except Exception:
                    pass
                default_pid = str(getattr(profile, "default_provider", "") or "").strip()
                if default_pid and default_pid not in candidate_ids:
                    candidate_ids.append(default_pid)

    for pid in candidate_ids:
        picked = get_live_provider(host_context, pid, kind="text")
        if _usable(picked):
            return picked, provider_id_of(picked) or pid

    get_using = getattr(host_context, "get_using_provider", None)
    if callable(get_using):
        for call_kwargs in ({"umo": umo}, {}):
            try:
                picked = get_using(**call_kwargs)
            except TypeError:
                continue
            except Exception:
                picked = None
            if _usable(picked):
                return picked, provider_id_of(picked)

    for picked in list_live_text_providers(host_context):
        if _usable(picked):
            return picked, provider_id_of(picked)
    return None, ""


async def _generate_interrupt_line(
    *,
    provider: Any,
    persona_instruction: str,
    burst_text: str,
    burst_signature: str,
    recent_turns: Sequence[Mapping[str, Any]],
    recent_interrupts: Sequence[str],
    style_examples: Sequence[str],
    mode: str,
    thinking_effort: str,
    timeout_seconds: float,
    controller: Any = None,
    config: Any = None,
) -> str:
    """Stateless one-shot auxiliary LLM call for one repeat interruption line."""
    from .aux_llm import safe_aux_text_chat

    system_prompt, prompt = build_interrupt_prompts(
        persona_instruction=persona_instruction,
        burst_text=burst_text,
        recent_turns=recent_turns,
        recent_interrupts=recent_interrupts,
        style_examples=style_examples,
        mode=mode,
    )
    raw = await asyncio.wait_for(
        safe_aux_text_chat(
            provider,
            prompt=prompt,
            system_prompt=system_prompt,
            contexts=[],
            max_tokens=96,
            thinking_effort=thinking_effort,
            controller=controller,
            config=config,
        ),
        timeout=max(0.1, float(timeout_seconds)),
    )
    return sanitize_interrupt_line(raw, burst_signature=burst_signature)


@dataclass
class _PrefetchEntry:
    owner: str
    signature: str
    burst_text: str
    created_at: float
    task: asyncio.Task[str] | None = None
    result: str | None = None
    done: bool = False
    cancelled: bool = False


@dataclass
class _ActiveGeneration:
    owner: str
    signature: str
    last_repeat_msg_id: str
    cancel_after_other_msgs: int
    other_msgs_since_burst: int = 0
    seen_other_event_ids: set[str] = field(default_factory=set)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[str] | None = None


class GroupRepeatRuntime:
    """Per-session in-memory coordinator for speculative prefetch, freshness gate & prewarm refills."""

    def __init__(self, *, prefetch_ttl_seconds: float = PREFETCH_TTL_SECONDS):
        self.prefetch_ttl_seconds = float(prefetch_ttl_seconds)
        self._prefetches: dict[str, _PrefetchEntry] = {}
        self._active: dict[str, _ActiveGeneration] = {}
        self._prewarm_inflight: dict[str, asyncio.Task[Any]] = {}
        self._tasks: set[asyncio.Task[Any]] = set()
        self._closed = False

    def _track_task(self, task: asyncio.Task[Any]) -> asyncio.Task[Any]:
        self._tasks.add(task)

        def _cleanup(finished: asyncio.Task[Any]) -> None:
            self._tasks.discard(finished)
            if not finished.cancelled():
                try:
                    finished.exception()
                except Exception:
                    pass

        task.add_done_callback(_cleanup)
        return task

    def _cancel_prefetch(self, owner: str) -> None:
        entry = self._prefetches.pop(owner, None)
        if entry is None:
            return
        entry.cancelled = True
        if entry.task is not None and not entry.task.done():
            entry.task.cancel()

    def active_other_msgs(self, owner: str) -> int:
        active = self._active.get(owner)
        return active.other_msgs_since_burst if active is not None else 0

    def has_prefetch(self, owner: str, signature: str = "") -> bool:
        entry = self._prefetches.get(owner)
        if entry is None or entry.cancelled:
            return False
        if time.monotonic() - entry.created_at > self.prefetch_ttl_seconds:
            self._cancel_prefetch(owner)
            return False
        return not signature or entry.signature == signature

    def on_group_message(
        self,
        owner: str,
        *,
        text: str,
        event_id: str,
        message_id: str = "",
    ) -> None:
        """O(1) freshness hook called on every authenticated group message.

        - If an interrupt generation is in-flight for ``owner`` and this message
          is NOT part of the repeat burst, increment ``other_msgs_since_burst``
          (deduplicated by ``event_id``) and dynamically cancel if ``>= K``.
        - If an ``N-1`` speculative prefetch is pending/cached for ``owner`` and
          the burst was broken by a non-repeat message, silently cancel & discard it.
        """
        if self._closed or not owner:
            return
        sig = repeat_signature(clean_group_text(text))
        active = self._active.get(owner)
        if active is not None:
            if sig and sig == active.signature:
                if message_id or event_id:
                    active.last_repeat_msg_id = str(message_id or event_id)
            else:
                ev_key = str(event_id or message_id or f"anon:{time.monotonic_ns()}")
                if ev_key not in active.seen_other_event_ids:
                    active.seen_other_event_ids.add(ev_key)
                    active.other_msgs_since_burst += 1
                    if (
                        active.cancel_after_other_msgs > 0
                        and active.other_msgs_since_burst >= active.cancel_after_other_msgs
                    ):
                        active.cancel_event.set()
                        if active.task is not None and not active.task.done():
                            active.task.cancel()

        prefetch = self._prefetches.get(owner)
        if prefetch is not None and sig != prefetch.signature:
            self._cancel_prefetch(owner)

    def maybe_prefetch_from_observation(
        self,
        *,
        session: Any,
        context: Any,
        native: Any,
        settings: Mapping[str, Any],
        participation: Any,
        event: Any = None,
    ) -> bool:
        """Launch silent ``N-1`` speculative prefetch when the streak is 1 message away from firing."""
        if self._closed:
            return False
        mode = str(settings.get("group_repeat_interrupt_mode") or "pool")
        if mode not in ("llm", "hybrid") or not settings.get("group_repeat_interrupt_speculative_prefetch", True):
            return False
        if not settings.get("enable_group_repeat_follow", True):
            return False
        decision_engine = str(settings.get("group_repeat_decision_engine") or "probability")
        if decision_engine == "probability" and (
            float(settings.get("group_repeat_interrupt_probability") or 0.0) <= 0.0
            and float(settings.get("group_repeat_interrupt_probability_step") or 0.0) <= 0.0
        ):
            return False
        threshold = int(settings.get("group_repeat_trigger_threshold") or 4)
        if threshold < 2:
            return False
        text = clean_group_text(native.text)
        sig = repeat_signature(text)
        if not sig:
            return False
        owner = owner_key(context)
        existing = self._prefetches.get(owner)
        now_mono = time.monotonic()
        if (
            existing is not None
            and not existing.cancelled
            and existing.signature == sig
            and (now_mono - existing.created_at) <= self.prefetch_ttl_seconds
        ):
            return False

        # Compute current streak directly from admitted in-memory observations.
        admission = getattr(participation, "admission", None)
        obs_items = list(admission.observations.get(admission._key(context), ())) if admission is not None else []
        current = {
            "kind": "member",
            "speaker_id": context.actor.principal.native_account_id,
            "received_at": stamp(native.at),
            "text": text,
            "event_id": native.event_id,
        }
        if not any(item.get("event_id") == native.event_id for item in obs_items):
            obs_items.append(current)
        burst = repeat_burst(sig, obs_items, at=native.at, window_seconds=settings["group_repeat_window_seconds"])
        if burst is None:
            return False
        count = burst["distinct"] if settings.get("group_repeat_count_distinct_users_only") else burst["count"]
        if count != threshold - 1:
            return False

        self._cancel_prefetch(owner)
        entry = _PrefetchEntry(owner=owner, signature=sig, burst_text=burst["text"], created_at=now_mono)
        self._prefetches[owner] = entry
        config_reader = getattr(session, "_config_reader", None)
        raw_cfg = config_reader() if callable(config_reader) else None
        umo = getattr(event, "unified_msg_origin", None)

        async def _run_prefetch() -> str:
            try:
                visible, used_today = await asyncio.to_thread(
                    _other_speech_count, participation, context, native, settings, native.at,
                )
                actions = GroupRepeatActions(participation.runtime)
                allowed = await asyncio.to_thread(
                    actions.can_prefetch,
                    context,
                    at=native.at,
                    burst_signature=sig,
                    settings=settings,
                    used_today=used_today,
                    timezone_name=participation.messages.timezone_name,
                )
                if not allowed or entry.cancelled:
                    entry.result = ""
                    entry.done = True
                    return ""
                provider, _ = resolve_group_repeat_provider(
                    host_context=getattr(session, "native_context", None),
                    application=getattr(session, "application", None),
                    context=context,
                    provider_id=str(settings.get("group_repeat_interrupt_provider_id") or ""),
                    config_reader=config_reader,
                    umo=umo,
                    at=native.at,
                )
                if provider is None or entry.cancelled:
                    entry.result = ""
                    entry.done = True
                    return ""
                recent = await asyncio.to_thread(actions.recent_interrupts, context)
                style_examples = parse_interrupt_text_pool(settings.get("group_repeat_interrupt_text") or "")
                generated = await _generate_interrupt_line(
                    provider=provider,
                    persona_instruction=native.instruction,
                    burst_text=burst["text"],
                    burst_signature=sig,
                    recent_turns=visible,
                    recent_interrupts=recent,
                    style_examples=style_examples,
                    mode=mode,
                    thinking_effort=str(settings.get("group_repeat_interrupt_thinking_effort") or "follow"),
                    timeout_seconds=float(
                        settings.get("group_repeat_interrupt_timeout_seconds") or _DEFAULT_INTERRUPT_TIMEOUT_SECONDS
                    ),
                    config=raw_cfg,
                )
                if entry.cancelled:
                    entry.result = ""
                    entry.done = True
                    return ""
                entry.result = generated
                entry.done = True
                return generated
            except asyncio.CancelledError:
                entry.cancelled = True
                entry.done = True
                raise
            except Exception as error:
                logger.debug("[CompanionV2] 群复读 N-1 提前抢跑静默降级 error_type=%s", type(error).__name__)
                entry.result = ""
                entry.done = True
                return ""

        entry.task = self._track_task(asyncio.create_task(_run_prefetch()))
        return True

    async def resolve_live_interrupt(
        self,
        *,
        owner: str,
        signature: str,
        burst_text: str,
        last_repeat_msg_id: str,
        provider: Any | None,
        persona_instruction: str,
        recent_turns: Sequence[Mapping[str, Any]],
        recent_interrupts: Sequence[str],
        style_examples: Sequence[str],
        mode: str,
        thinking_effort: str,
        timeout_seconds: float,
        cancel_after_other_msgs: int,
        controller: Any = None,
        config: Any = None,
    ) -> dict[str, Any]:
        """Consume a matching N-1 prefetch (or run one live call) guarded by the freshness gate."""
        active = _ActiveGeneration(
            owner=owner,
            signature=signature,
            last_repeat_msg_id=str(last_repeat_msg_id or ""),
            cancel_after_other_msgs=max(0, int(cancel_after_other_msgs)),
        )
        self._active[owner] = active
        try:
            now_mono = time.monotonic()
            prefetch = self._prefetches.pop(owner, None)
            reused_task: asyncio.Task[str] | None = None
            source = "live_llm"
            wait_budget = max(0.1, float(timeout_seconds))

            if (
                prefetch is not None
                and not prefetch.cancelled
                and prefetch.signature == signature
                and (now_mono - prefetch.created_at) <= self.prefetch_ttl_seconds
            ):
                if prefetch.done:
                    cleaned = sanitize_interrupt_line(prefetch.result or "", burst_signature=signature)
                    if cleaned:
                        return {
                            "cancelled": False,
                            "text": cleaned,
                            "source": "prefetch_hit",
                            "other_msgs": active.other_msgs_since_burst,
                            "last_repeat_msg_id": active.last_repeat_msg_id,
                        }
                elif prefetch.task is not None and not prefetch.task.done():
                    reused_task = prefetch.task
                    source = "prefetch_inflight"
                    elapsed = max(0.0, now_mono - prefetch.created_at)
                    wait_budget = max(0.05, float(timeout_seconds) - elapsed)
            elif prefetch is not None and prefetch.task is not None and not prefetch.task.done():
                prefetch.cancelled = True
                prefetch.task.cancel()

            if reused_task is None:
                if provider is None:
                    return {
                        "cancelled": False,
                        "text": "",
                        "source": "no_provider",
                        "other_msgs": active.other_msgs_since_burst,
                        "last_repeat_msg_id": active.last_repeat_msg_id,
                    }
                reused_task = self._track_task(
                    asyncio.create_task(
                        _generate_interrupt_line(
                            provider=provider,
                            persona_instruction=persona_instruction,
                            burst_text=burst_text,
                            burst_signature=signature,
                            recent_turns=recent_turns,
                            recent_interrupts=recent_interrupts,
                            style_examples=style_examples,
                            mode=mode,
                            thinking_effort=thinking_effort,
                            timeout_seconds=wait_budget,
                            controller=controller,
                            config=config,
                        )
                    )
                )

            active.task = reused_task
            cancel_waiter = asyncio.create_task(active.cancel_event.wait())
            try:
                done, _pending = await asyncio.wait(
                    {reused_task, cancel_waiter},
                    timeout=wait_budget,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if active.cancel_event.is_set() or (
                    active.cancel_after_other_msgs > 0
                    and active.other_msgs_since_burst >= active.cancel_after_other_msgs
                ):
                    if not reused_task.done():
                        reused_task.cancel()
                    return {
                        "cancelled": True,
                        "text": "",
                        "source": "interleaved_cancelled",
                        "other_msgs": active.other_msgs_since_burst,
                        "last_repeat_msg_id": active.last_repeat_msg_id,
                    }
                if reused_task in done:
                    try:
                        raw_text = reused_task.result()
                    except asyncio.CancelledError:
                        if active.cancel_event.is_set():
                            return {
                                "cancelled": True,
                                "text": "",
                                "source": "interleaved_cancelled",
                                "other_msgs": active.other_msgs_since_burst,
                                "last_repeat_msg_id": active.last_repeat_msg_id,
                            }
                        raw_text = ""
                    except Exception as error:
                        logger.debug("[CompanionV2] 群复读即兴打断生成降级 error_type=%s", type(error).__name__)
                        raw_text = ""
                    cleaned = sanitize_interrupt_line(raw_text, burst_signature=signature)
                    return {
                        "cancelled": False,
                        "text": cleaned,
                        "source": source if cleaned else "live_empty_or_echo",
                        "other_msgs": active.other_msgs_since_burst,
                        "last_repeat_msg_id": active.last_repeat_msg_id,
                    }
                # User timeout reached before completion.
                if not reused_task.done():
                    reused_task.cancel()
                return {
                    "cancelled": False,
                    "text": "",
                    "source": "timeout",
                    "other_msgs": active.other_msgs_since_burst,
                    "last_repeat_msg_id": active.last_repeat_msg_id,
                }
            finally:
                if not cancel_waiter.done():
                    cancel_waiter.cancel()
                    try:
                        await cancel_waiter
                    except asyncio.CancelledError:
                        pass
        finally:
            if self._active.get(owner) is active:
                self._active.pop(owner, None)

    def schedule_prewarm_refill(
        self,
        *,
        actions: GroupRepeatActions,
        context: Any,
        persona_hash: str,
        provider: Any | None,
        persona_instruction: str,
        style_examples: Sequence[str],
        thinking_effort: str,
        timeout_seconds: float,
        now_fn: Any,
        controller: Any = None,
        config: Any = None,
    ) -> bool:
        """Schedule a stateless background refill of 12-16 persona interrupt lines (zero KV-cache pollution)."""
        if self._closed or provider is None:
            return False
        key = actions._prewarm_key(context, persona_hash=persona_hash)
        existing = self._prewarm_inflight.get(key)
        if existing is not None and not existing.done():
            return False

        async def _refill() -> None:
            from .aux_llm import safe_aux_text_chat

            try:
                system_prompt, prompt = build_prewarm_prompts(
                    persona_instruction=persona_instruction,
                    style_examples=style_examples,
                    count=PREWARM_TARGET_LINES,
                )
                # Prewarm runs asynchronously in idle background; allow generous headroom bounded by user timeout.
                prewarm_timeout = max(float(timeout_seconds), 10.0)
                raw = await asyncio.wait_for(
                    safe_aux_text_chat(
                        provider,
                        prompt=prompt,
                        system_prompt=system_prompt,
                        contexts=[],
                        max_tokens=512,
                        thinking_effort=thinking_effort,
                        controller=controller,
                        config=config,
                    ),
                    timeout=prewarm_timeout,
                )
                lines = parse_prewarm_lines(raw, limit=PREWARM_MAX_LINES)
                if lines:
                    at = now_fn() if callable(now_fn) else None
                    await asyncio.to_thread(
                        actions.save_prewarm_pool, context, lines, persona_hash=persona_hash, at=at,
                    )
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.debug("[CompanionV2] 群复读后台预热人设打断池降级 error_type=%s", type(error).__name__)
            finally:
                if self._prewarm_inflight.get(key) is asyncio.current_task():
                    self._prewarm_inflight.pop(key, None)

        task = self._track_task(asyncio.create_task(_refill()))
        self._prewarm_inflight[key] = task
        return True

    async def close(self) -> None:
        self._closed = True
        for active in self._active.values():
            active.cancel_event.set()
        pending = list(self._tasks)
        for task in pending:
            if not task.done():
                task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._prefetches.clear()
        self._active.clear()
        self._prewarm_inflight.clear()
        self._tasks.clear()


def _supports_classify_kwarg(fn: Any, kwarg: str) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_KEYWORD or param.name == kwarg:
            return True
    return False


def _laya_supports_multimodal(laya_service: Any) -> bool:
    if laya_service is None:
        return False
    for attr in ("supports_multimodal_images", "supports_multimodal"):
        val = getattr(laya_service, attr, None)
        if isinstance(val, bool):
            return val
    client = getattr(laya_service, "client", None)
    if client is not None:
        for attr in ("supports_multimodal_images", "supports_multimodal"):
            val = getattr(client, attr, None)
            if isinstance(val, bool):
                return val
    return False


def _text_then_image_pause_seconds() -> float:
    return random.uniform(TEXT_THEN_IMAGE_PAUSE_MIN_SECONDS, TEXT_THEN_IMAGE_PAUSE_MAX_SECONDS)


def _read_interrupt_image_bytes(path: str, *, application: Any = None, context: Any = None) -> tuple[bytes, str] | None:
    """Read and validate raw bytes + MIME for a local interrupt image or ``sticker:<id>`` ref."""
    if not path or type(path) is not str:
        return None
    cleaned = path.strip()
    if not cleaned:
        return None
    payload: bytes | None = None
    if cleaned.startswith("sticker:"):
        from .group_repeat_gallery import load_sticker_image_bytes

        payload = load_sticker_image_bytes(application, context, cleaned)
        if not payload or len(payload) > MAX_IMAGE_BYTES:
            return None
    else:
        try:
            source = Path(cleaned).expanduser()
            with source.open("rb") as stream:
                payload = stream.read(MAX_IMAGE_BYTES + 1)
        except OSError:
            return None
        if not payload or len(payload) > MAX_IMAGE_BYTES:
            return None
    try:
        with open_bounded_image(payload, image_module=PillowImage) as image:
            fmt = str(image.format or "").upper()
            if fmt not in {"PNG", "JPEG", "GIF", "WEBP", "BMP"}:
                return None
            image.verify()
        mime_map = {
            "PNG": "image/png",
            "JPEG": "image/jpeg",
            "GIF": "image/gif",
            "WEBP": "image/webp",
            "BMP": "image/bmp",
        }
        return payload, mime_map[fmt]
    except (OSError, ValueError, SyntaxError, PillowImage.DecompressionBombError):
        return None


def _build_gd2_lowres_image_blocks(
    candidates: Sequence[Mapping[str, Any]],
    *,
    application: Any = None,
    context: Any = None,
    limit: int = 4,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Attach up to 4 candidate images at ``low`` resolution for GD2 multimodal single-call picking."""
    blocks: list[dict[str, Any]] = []
    valid_candidates: list[dict[str, Any]] = []
    for item in candidates or ():
        if len(blocks) >= max(1, int(limit)):
            break
        if not isinstance(item, Mapping):
            continue
        raw_info = _read_interrupt_image_bytes(
            str(item.get("path") or ""), application=application, context=context,
        )
        if raw_info is None:
            continue
        raw_bytes, mime_type = raw_info
        blocks.append({
            "type": "image",
            "mime_type": mime_type,
            "data": base64.b64encode(raw_bytes).decode("ascii"),
            "resolution": "low",
        })
        valid_candidates.append(dict(item))
    return blocks, valid_candidates


def _parse_confidence(answer: Any) -> float | None:
    if not isinstance(answer, Mapping):
        return None
    raw_conf = answer.get("answer_confidence")
    if type(raw_conf) in (int, float) and not isinstance(raw_conf, bool) and math.isfinite(raw_conf):
        return float(raw_conf)
    return None


async def evaluate_group_repeat_worthiness(
    text: str,
    *,
    planned_action: str = "follow",
    visible=(),
    laya_service=None,
    turn_intent_bundle=None,
    min_confidence: float = GROUP_REPEAT_LAYA_MIN_CONFIDENCE,
    timeout_seconds: float = GROUP_REPEAT_LAYA_TIMEOUT_SECONDS,
    candidate_lines: Sequence[str] = (),
    candidate_images: Sequence[Mapping[str, Any]] = (),
    include_media_choice: bool = False,
    recent_interrupt_minutes_ago: float | None = None,
    interrupt_cooldown_minutes: int | None = None,
    recent_interrupts: Sequence[str] = (),
    application: Any = None,
    context: Any = None,
    force_single_call: bool = False,
) -> dict:
    """Single-call Laya/GD2 evaluation: worthiness + burst_kind + semantic line/image/media pick.

    - Consumes a fresh piggybacked ``TurnIntentBundle.group_repeat_worthy`` with 0 extra RTT
      when no extra semantic selection or live single-call evaluation is needed.
    - Otherwise makes **strictly 1** batched ``classify_questions`` call (0 extra per-request fee)
      piggybacking ``group_repeat_worthy`` + ``group_repeat_burst_kind`` + optional
      ``group_repeat_best_line`` + optional ``group_repeat_best_image`` (labeled text OR GD2
      multimodal ``low`` up to 4 unlabeled images) + optional ``group_repeat_media_choice``.
    """
    needs_semantic_pick = (
        len([line for line in (candidate_lines or ()) if str(line).strip()]) >= 2
        or len([img for img in (candidate_images or ()) if isinstance(img, Mapping) and str(img.get("path") or "").strip()]) >= 2
        or bool(include_media_choice)
    )
    classify_fn = getattr(laya_service, "classify_questions", None)

    if turn_intent_bundle is not None and not (force_single_call and callable(classify_fn)) and not (needs_semantic_pick and callable(classify_fn)):
        from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle

        coerced = coerce_turn_intent_bundle(turn_intent_bundle)
        bundle_verdict = getattr(coerced, "group_repeat_worthy", None) if coerced is not None else None
        if (
            coerced is not None
            and coerced.has_head("group_repeat_worthy")
            and bundle_verdict in GROUP_REPEAT_WORTHY_CHOICES
        ):
            verdict = bundle_verdict
            confidence = coerced.confidence_for("group_repeat_worthy")
            skip = verdict == "skip_serious" and (confidence is None or confidence >= float(min_confidence))
            return {
                "status": "ok",
                "verdict": verdict,
                "burst_kind": None,
                "burst_kind_confidence": None,
                "allow": not skip,
                "confidence": confidence,
                "selected_line": None,
                "selected_image": None,
                "media_choice": None,
                "source": "laya_bundle",
            }
    if not callable(classify_fn):
        return {
            "status": "skipped",
            "verdict": "join_meme",
            "burst_kind": None,
            "burst_kind_confidence": None,
            "allow": True,
            "confidence": None,
            "selected_line": None,
            "selected_image": None,
            "media_choice": None,
        }

    recent_lines = [
        str(item.get("text") or "").strip()
        for item in (visible or ())[-6:]
        if isinstance(item, dict) and str(item.get("text") or "").strip()
    ]

    valid_img_candidates = [
        dict(item) for item in (candidate_images or ())
        if isinstance(item, Mapping) and str(item.get("path") or "").strip()
    ]
    can_multimodal = (
        len(valid_img_candidates) >= 2
        and _laya_supports_multimodal(laya_service)
        and _supports_classify_kwarg(classify_fn, "images")
    )
    has_unlabeled_images = any(not str(item.get("label") or "").strip() for item in valid_img_candidates)
    image_blocks: list[dict[str, Any]] = []
    effective_img_candidates: Sequence[Mapping[str, Any]] = valid_img_candidates
    use_multimodal = False
    if can_multimodal and has_unlabeled_images:
        image_blocks, loaded_candidates = await asyncio.to_thread(
            _build_gd2_lowres_image_blocks,
            valid_img_candidates,
            application=application,
            context=context,
            limit=4,
        )
        if len(loaded_candidates) >= 2:
            effective_img_candidates = loaded_candidates
            use_multimodal = True
        else:
            image_blocks = []

    questions, line_map, image_map = build_group_repeat_questions(
        include_burst_kind=True,
        candidate_lines=candidate_lines,
        candidate_images=effective_img_candidates,
        multimodal_images=use_multimodal,
        include_media_choice=bool(include_media_choice),
    )

    try:
        state = render_group_repeat_worthy_state(
            text,
            planned_action=planned_action,
            recent_lines=recent_lines,
            recent_interrupt_minutes_ago=recent_interrupt_minutes_ago,
            interrupt_cooldown_minutes=interrupt_cooldown_minutes,
            recent_interrupts=recent_interrupts,
            decision_fields=list(questions.keys()),
        )
        call_kwargs: dict[str, Any] = {
            "logical_source": "group_repeat",
            "timeout_seconds": timeout_seconds,
        }
        if _supports_classify_kwarg(classify_fn, "allow_partial"):
            call_kwargs["allow_partial"] = True
        if use_multimodal and image_blocks:
            call_kwargs["images"] = image_blocks
            if _supports_classify_kwarg(classify_fn, "image_resolution"):
                call_kwargs["image_resolution"] = "low"
        result = await asyncio.wait_for(
            classify_fn(state, questions, **call_kwargs),
            timeout=max(0.2, float(timeout_seconds) + 0.2),
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] 群复读 Laya 玩梗判断降级 error_type=%s", type(error).__name__)
        return {
            "status": "skipped",
            "verdict": "join_meme",
            "burst_kind": None,
            "burst_kind_confidence": None,
            "allow": True,
            "confidence": None,
            "selected_line": None,
            "selected_image": None,
            "media_choice": None,
        }
    if not isinstance(result, dict) or result.get("status") != "ok":
        return {
            "status": "skipped",
            "verdict": "join_meme",
            "burst_kind": None,
            "burst_kind_confidence": None,
            "allow": True,
            "confidence": None,
            "selected_line": None,
            "selected_image": None,
            "media_choice": None,
        }
    answers = result.get("answers") or {}
    answer = answers.get("group_repeat_worthy")
    if not isinstance(answer, dict):
        return {
            "status": "skipped",
            "verdict": "join_meme",
            "burst_kind": None,
            "burst_kind_confidence": None,
            "allow": True,
            "confidence": None,
            "selected_line": None,
            "selected_image": None,
            "media_choice": None,
        }
    verdict = str(answer.get("choice") or "").strip()
    if verdict not in GROUP_REPEAT_WORTHY_CHOICES:
        return {
            "status": "skipped",
            "verdict": "join_meme",
            "burst_kind": None,
            "burst_kind_confidence": None,
            "allow": True,
            "confidence": None,
            "selected_line": None,
            "selected_image": None,
            "media_choice": None,
        }
    confidence = _parse_confidence(answer)

    burst_kind_ans = answers.get("group_repeat_burst_kind")
    burst_kind = None
    burst_kind_conf = None
    if isinstance(burst_kind_ans, Mapping):
        raw_kind = str(burst_kind_ans.get("choice") or "").strip()
        if raw_kind in GROUP_REPEAT_BURST_KIND_CHOICES:
            burst_kind = raw_kind
            burst_kind_conf = _parse_confidence(burst_kind_ans)

    selected_line = None
    best_line_ans = answers.get("group_repeat_best_line")
    if isinstance(best_line_ans, Mapping):
        line_key = str(best_line_ans.get("choice") or "").strip()
        if line_key in line_map:
            selected_line = line_map[line_key]

    selected_image = None
    best_img_ans = answers.get("group_repeat_best_image")
    if isinstance(best_img_ans, Mapping):
        img_key = str(best_img_ans.get("choice") or "").strip()
        if img_key in image_map:
            selected_image = dict(image_map[img_key])

    media_choice = None
    media_ans = answers.get("group_repeat_media_choice")
    if isinstance(media_ans, Mapping):
        mc = str(media_ans.get("choice") or "").strip()
        if mc in GROUP_REPEAT_MEDIA_CHOICE_CHOICES:
            media_choice = mc

    skip_by_worthy = verdict == "skip_serious" and (confidence is None or confidence >= float(min_confidence))
    skip_by_kind = burst_kind == "serious_or_notice"
    return {
        "status": "ok",
        "verdict": verdict,
        "burst_kind": burst_kind,
        "burst_kind_confidence": burst_kind_conf,
        "allow": not (skip_by_worthy or skip_by_kind),
        "confidence": confidence,
        "selected_line": selected_line,
        "selected_image": selected_image,
        "media_choice": media_choice,
    }


def interrupt_image(path, *, application: Any = None, context: Any = None):
    """Use only the administrator's configured, readable local image or owned sticker reference."""
    raw_info = _read_interrupt_image_bytes(path, application=application, context=context)
    if raw_info is None:
        return None
    payload, _mime = raw_info
    return Image.fromBytes(payload)


def _observe(operation, *args, **kwargs):
    """Optional receipts must not prevent an already authorized literal send."""
    try:
        return operation(*args, **kwargs)
    except Exception as error:
        logger.warning("[CompanionV2] 群复读记录降级 error_type=%s", type(error).__name__)
        return None


def _other_speech_count(participation, context, native, settings, at):
    visible, turns = participation.admission.native_participation_history(
        context, native.instruction, at=at, max_age_hours=max(48, settings["group_context_max_age_hours"]))
    # The action store reserves repeat sends, including unknown outcomes. Count
    # other native replies here so successful repeats do not consume quota twice.
    record = _speech_record(tuple(turn for turn in turns if turn.get("reason") != "repeat"), visible, at=at,
        policy=participation._interjection_policy(settings, {}), timezone_name=participation.messages.timezone_name)
    return visible, record["used_today"]


async def receive_group_repeat(controller, event, target, admission, *, prepared=None):
    """Handle group repeat follow or smart interruption (pool / llm / hybrid)."""
    if prepared is None:
        prepared = require(await controller.prepare_core_reply(event, target, group_admission=admission))
    context, native = prepared["context"], prepared["native_input"]
    session = controller.session
    participation = session.application.tools.group_participation
    settings = await asyncio.to_thread(group_participation_settings, participation.runtime, context)
    from companion_v2.role_work.life.rest_gate import group_sleep_mute_decision
    sleep_mute = await asyncio.to_thread(
        group_sleep_mute_decision,
        participation.runtime,
        context,
        now=controller.now(),
        mute_enabled=settings["sleep_mute_group_enabled"],
        allow_wake=settings["sleep_mute_group_allow_wake"],
        mentioned=False,
        text=clean_group_text(native.text),
    )
    if sleep_mute["muted"]:
        logger.info(
            "[CompanionV2] 角色睡眠中，群复读静默跳过 event_ref=%s source=%s",
            native.event_id, sleep_mute.get("sleep_source") or "sleep",
        )
        return {
            "action": "skip",
            "state": "skipped",
            "reason": sleep_mute["reason"],
        }
    visible, used_today = await asyncio.to_thread(
        _other_speech_count, participation, context, native, settings, native.at,
    )
    text = clean_group_text(native.text)
    current = {"kind": "member", "speaker_id": context.actor.principal.native_account_id,
               "received_at": stamp(native.at), "text": text, "event_id": native.event_id}
    visible = (*visible, current) if current not in visible else visible
    burst = repeat_burst(repeat_signature(text), visible, at=native.at,
                         window_seconds=settings["group_repeat_window_seconds"])
    actions = GroupRepeatActions(participation.runtime)
    decision_engine = str(settings.get("group_repeat_decision_engine") or "probability")
    confidence_threshold = float(settings.get("group_repeat_laya_confidence_threshold", GROUP_REPEAT_LAYA_MIN_CONFIDENCE))
    cooldown_minutes = int(settings.get("group_repeat_interrupt_cooldown_minutes", 5) or 0)
    media_strategy = str(settings.get("group_repeat_interrupt_media_strategy") or "image_only")

    turn_bundle = prepared.get("laya_turn_bundle") if isinstance(prepared, dict) else None
    laya_service = None
    laya_resolver = getattr(session.application, "laya_decision_resolver", None)
    if callable(laya_resolver):
        try:
            laya_service = laya_resolver(context)
        except Exception:
            laya_service = None
    laya_available = bool(
        (laya_service is not None and callable(getattr(laya_service, "classify_questions", None)))
        or turn_bundle is not None
    )

    operation = await asyncio.to_thread(
        actions.plan, context, native.event_id, text, at=native.at, burst=burst, settings=settings,
        used_today=used_today, timezone_name=participation.messages.timezone_name,
        laya_available=laya_available,
    )
    owner = owner_key(context)
    repeat_runtime: GroupRepeatRuntime | None = getattr(session, "group_repeat_runtime", None)
    if operation["state"] != "planned":
        if repeat_runtime is not None:
            repeat_runtime._cancel_prefetch(owner)
        return {"action": operation["action"], "state": operation["state"], "reason": operation["reason"]}

    # Prepare non-recently-used candidate lines & images for single-call piggybacked semantic selection.
    custom_pool = parse_interrupt_text_pool(settings["group_repeat_interrupt_text"])
    recent_lines_used = await asyncio.to_thread(actions.recent_interrupts, context)
    recent_images_used = await asyncio.to_thread(actions.recent_interrupt_images, context)
    recent_interrupt_age = await asyncio.to_thread(actions.last_interrupt_age_minutes, context, at=native.at)
    interrupt_cooled = cooldown_minutes <= 0 or recent_interrupt_age is None or recent_interrupt_age >= float(cooldown_minutes)

    non_echo_lines = [line for line in custom_pool if repeat_signature(line) != operation["signature"]] or list(custom_pool)
    fresh_lines = [line for line in non_echo_lines if line not in set(recent_lines_used)] or non_echo_lines

    all_image_candidates = resolve_interrupt_image_candidates(settings)
    recent_img_set = set(recent_images_used)
    fresh_images = [
        item for item in all_image_candidates
        if str(item.get("id") or item.get("path")) not in recent_img_set
        and str(item.get("path") or "") not in recent_img_set
    ] or list(all_image_candidates)

    laya_verdict = None
    laya_burst_kind = None
    laya_selected_line = None
    laya_selected_image = None
    laya_media_choice = None

    if turn_bundle is not None or laya_service is not None:
        want_line_pick = len(fresh_lines) >= 2 and str(settings.get("group_repeat_interrupt_mode") or "pool") == "pool"
        want_image_pick = len(fresh_images) >= 2
        want_media_choice = media_strategy == "mixed" and bool(all_image_candidates)
        worthiness = await evaluate_group_repeat_worthiness(
            text,
            planned_action=operation["action"],
            visible=visible,
            laya_service=laya_service,
            turn_intent_bundle=turn_bundle,
            min_confidence=confidence_threshold,
            candidate_lines=fresh_lines if want_line_pick else (),
            candidate_images=fresh_images if want_image_pick else (),
            include_media_choice=want_media_choice,
            recent_interrupt_minutes_ago=recent_interrupt_age,
            interrupt_cooldown_minutes=cooldown_minutes,
            recent_interrupts=recent_lines_used,
            application=session.application,
            context=context,
            force_single_call=operation["action"] == "pending_laya",
        )
        laya_status = worthiness.get("status")
        laya_verdict = worthiness.get("verdict") if laya_status == "ok" else None
        laya_burst_kind = worthiness.get("burst_kind") if laya_status == "ok" else None
        laya_selected_line = worthiness.get("selected_line") if laya_status == "ok" else None
        laya_selected_image = worthiness.get("selected_image") if laya_status == "ok" else None
        laya_media_choice = worthiness.get("media_choice") if laya_status == "ok" else None
        conf = worthiness.get("confidence") if laya_status == "ok" else None

        # Handle pending_laya (auto_jev / laya_only) when Laya call did not succeed.
        if operation["action"] == "pending_laya" and laya_status != "ok":
            if decision_engine == "auto_jev":
                fallback_op = await asyncio.to_thread(
                    actions.fallback_probability_draw,
                    context,
                    native.event_id,
                    text,
                    at=native.at,
                    burst=burst,
                    settings=settings,
                )
                if fallback_op is None or fallback_op.get("state") != "planned":
                    if repeat_runtime is not None:
                        repeat_runtime._cancel_prefetch(owner)
                    return {
                        "action": (fallback_op or {}).get("action", ""),
                        "state": "skipped",
                        "reason": (fallback_op or {}).get("reason", "repeat_probability_skip"),
                    }
                operation = fallback_op
            else:
                if repeat_runtime is not None:
                    repeat_runtime._cancel_prefetch(owner)
                await asyncio.to_thread(
                    _observe, actions.skip, context, native.event_id,
                    reason="repeat_laya_unavailable", release_burst=True,
                )
                return {
                    "action": "",
                    "state": "skipped",
                    "reason": "repeat_laya_unavailable",
                }
        elif laya_status == "ok":
            # Idea C: Hard social etiquette guard — serious_or_notice / skip_serious -> strictly silent skip.
            if not worthiness.get("allow", True) or laya_burst_kind == "serious_or_notice":
                if repeat_runtime is not None:
                    repeat_runtime._cancel_prefetch(owner)
                await asyncio.to_thread(
                    _observe, actions.skip, context, native.event_id, reason="laya_repeat_skip_serious",
                )
                logger.info(
                    "[CompanionV2] 群复读经 Laya 语义过滤跳过 event_ref=%s action=%s verdict=%s burst_kind=%s",
                    native.event_id, operation["action"], laya_verdict, laya_burst_kind,
                )
                return {
                    "action": operation["action"],
                    "state": "skipped",
                    "reason": "laya_repeat_skip_serious",
                    "laya_verdict": laya_verdict,
                    **({"burst_kind": laya_burst_kind} if laya_burst_kind else {}),
                }

            # Idea C: Hard social etiquette guard — celebration_blessing NEVER interrupts!
            if laya_burst_kind == "celebration_blessing":
                can_warm_follow = laya_verdict == "join_meme" and (conf is None or conf >= confidence_threshold)
                if can_warm_follow:
                    updated = await asyncio.to_thread(
                        actions.update_planned_action,
                        context,
                        native.event_id,
                        action="follow",
                        text=text,
                        image_path="",
                        image_id="",
                        reason="repeat_follow_celebration",
                    )
                    if updated is not None:
                        operation = updated
                else:
                    if repeat_runtime is not None:
                        repeat_runtime._cancel_prefetch(owner)
                    await asyncio.to_thread(
                        _observe, actions.skip, context, native.event_id,
                        reason="laya_repeat_celebration_no_interrupt",
                    )
                    return {
                        "action": "skip",
                        "state": "skipped",
                        "reason": "laya_repeat_celebration_no_interrupt",
                        "laya_verdict": laya_verdict,
                        "burst_kind": laya_burst_kind,
                    }
            elif operation["action"] == "pending_laya":
                # Idea D: Pure Laya / Auto-JEV semantic trigger gated by user confidence threshold.
                meets_conf = conf is None or conf >= confidence_threshold
                if not meets_conf:
                    if repeat_runtime is not None:
                        repeat_runtime._cancel_prefetch(owner)
                    await asyncio.to_thread(
                        _observe, actions.skip, context, native.event_id,
                        reason="laya_repeat_low_confidence", release_burst=True,
                    )
                    return {
                        "action": "",
                        "state": "skipped",
                        "reason": "laya_repeat_low_confidence",
                        "laya_verdict": laya_verdict,
                        **({"burst_kind": laya_burst_kind} if laya_burst_kind else {}),
                    }
                if laya_verdict == "interrupt_playful":
                    if not interrupt_cooled:
                        if repeat_runtime is not None:
                            repeat_runtime._cancel_prefetch(owner)
                        await asyncio.to_thread(
                            _observe, actions.skip, context, native.event_id,
                            reason="repeat_interrupt_cooldown", release_burst=True,
                        )
                        return {
                            "action": "interrupt",
                            "state": "skipped",
                            "reason": "repeat_interrupt_cooldown",
                            "laya_verdict": laya_verdict,
                        }
                    picked_text = (
                        laya_selected_line
                        or choose_non_repeating_line(custom_pool, recent_lines_used, burst_signature=operation["signature"])
                        or settings["group_repeat_interrupt_text"].strip()
                    )
                    picked_img_entry = laya_selected_image or choose_non_repeating_image(all_image_candidates, recent_images_used)
                    updated = await asyncio.to_thread(
                        actions.update_planned_action,
                        context,
                        native.event_id,
                        action="interrupt",
                        text=picked_text,
                        image_path=str((picked_img_entry or {}).get("path") or ""),
                        image_id=str((picked_img_entry or {}).get("id") or (picked_img_entry or {}).get("path") or ""),
                        reason="repeat_interrupt_laya",
                    )
                    if updated is not None:
                        operation = updated
                else:
                    updated = await asyncio.to_thread(
                        actions.update_planned_action,
                        context,
                        native.event_id,
                        action="follow",
                        text=text,
                        image_path="",
                        image_id="",
                        reason="repeat_follow_laya",
                    )
                    if updated is not None:
                        operation = updated
            else:
                # Probability mode: bias follow -> playful interrupt when allowed & cooled.
                if (
                    laya_verdict == "interrupt_playful"
                    and operation["action"] == "follow"
                    and float(settings.get("group_repeat_interrupt_probability") or 0.0) > 0.0
                    and (conf is None or conf >= confidence_threshold)
                    and interrupt_cooled
                ):
                    biased_text = (
                        laya_selected_line
                        or choose_non_repeating_line(custom_pool, recent_lines_used, burst_signature=operation["signature"])
                        or settings["group_repeat_interrupt_text"].strip()
                    )
                    picked_img_entry = laya_selected_image or choose_non_repeating_image(all_image_candidates, recent_images_used)
                    updated = await asyncio.to_thread(
                        actions.update_planned_action,
                        context,
                        native.event_id,
                        action="interrupt",
                        text=biased_text,
                        image_path=str((picked_img_entry or {}).get("path") or ""),
                        image_id=str((picked_img_entry or {}).get("id") or (picked_img_entry or {}).get("path") or ""),
                        reason="repeat_interrupt_laya_playful",
                    )
                    if updated is not None:
                        operation = updated
                elif operation["action"] == "interrupt":
                    # Apply piggybacked semantic line/image picks when available.
                    patch_kwargs: dict[str, Any] = {}
                    if laya_selected_line and str(settings.get("group_repeat_interrupt_mode") or "pool") == "pool":
                        patch_kwargs["text"] = laya_selected_line
                    if laya_selected_image is not None:
                        patch_kwargs["image_path"] = str(laya_selected_image.get("path") or "")
                        patch_kwargs["image_id"] = str(laya_selected_image.get("id") or laya_selected_image.get("path") or "")
                    if patch_kwargs:
                        updated = await asyncio.to_thread(
                            actions.update_planned_action, context, native.event_id, **patch_kwargs,
                        )
                        if updated is not None:
                            operation = updated

    # Resolve candidate interrupt image (honoring GD2 pick -> non-repeating ring -> legacy path).
    chosen_image_entry: dict[str, Any] | None = None
    image = None
    if operation["action"] == "interrupt":
        ordered_candidates: list[dict[str, Any]] = []
        if laya_selected_image is not None:
            ordered_candidates.append(dict(laya_selected_image))
        if operation.get("image_path"):
            ordered_candidates.append({
                "id": operation.get("image_id") or operation["image_path"],
                "path": operation["image_path"],
                "source": "upload",
                "label": "",
            })
        ring_pick = choose_non_repeating_image(all_image_candidates, recent_images_used)
        if ring_pick is not None:
            ordered_candidates.append(ring_pick)
        for item in all_image_candidates:
            ordered_candidates.append(item)

        seen_try_paths: set[str] = set()
        for cand in ordered_candidates:
            cand_path = str(cand.get("path") or "").strip()
            if not cand_path or cand_path in seen_try_paths:
                continue
            seen_try_paths.add(cand_path)
            loaded_img = await asyncio.to_thread(
                interrupt_image, cand_path, application=session.application, context=context,
            )
            if loaded_img is not None:
                image = loaded_img
                chosen_image_entry = dict(cand)
                break
        if all_image_candidates and image is None:
            logger.info("[CompanionV2] 群复读打断图均不可用，回落打断语 event_ref=%s", native.event_id)

    # Idea B: Resolve delivery mode (image_only / mixed / text_then_image).
    effective_media = "text"
    if operation["action"] == "interrupt" and image is not None:
        if media_strategy == "text_then_image":
            effective_media = "text_then_image"
        elif media_strategy == "mixed":
            if laya_media_choice in GROUP_REPEAT_MEDIA_CHOICE_CHOICES:
                effective_media = laya_media_choice
            else:
                effective_media = "image" if random.random() < 0.5 else "text"
        else:
            effective_media = "image"
    need_text_interrupt = operation["action"] == "interrupt" and effective_media in ("text", "text_then_image")

    interrupt_source = "pool"
    quoted_message_id = ""
    final_text = operation["text"]

    if need_text_interrupt:
        mode = str(settings.get("group_repeat_interrupt_mode") or "pool")
        recent = recent_lines_used
        if mode in ("llm", "hybrid"):
            if repeat_runtime is None:
                repeat_runtime = GroupRepeatRuntime()
                try:
                    session.group_repeat_runtime = repeat_runtime
                except Exception:
                    pass
            host_context = getattr(controller, "context", None) or getattr(session, "native_context", None)
            config_reader = getattr(session, "_config_reader", None)
            provider, _provider_id = resolve_group_repeat_provider(
                host_context=host_context,
                application=session.application,
                context=context,
                provider_id=str(settings.get("group_repeat_interrupt_provider_id") or ""),
                controller=controller,
                config_reader=config_reader,
                umo=getattr(event, "unified_msg_origin", None),
                at=controller.now(),
            )
            thinking_effort = str(settings.get("group_repeat_interrupt_thinking_effort") or "follow")
            timeout_seconds = float(
                settings.get("group_repeat_interrupt_timeout_seconds") or _DEFAULT_INTERRUPT_TIMEOUT_SECONDS
            )
            cancel_after = int(settings.get("group_repeat_interrupt_cancel_after_other_msgs", 2))
            quote_on_interleave = bool(settings.get("group_repeat_interrupt_quote_on_interleave", True))
            prewarm_enabled = bool(settings.get("group_repeat_interrupt_prewarm_enabled", True))
            persona_hash = _persona_pool_hash(native.instruction, custom_pool)
            msg_id = _event_native_message_id(event, fallback=native.event_id)

            live = await repeat_runtime.resolve_live_interrupt(
                owner=owner,
                signature=operation["signature"],
                burst_text=(burst or {}).get("text") or text,
                last_repeat_msg_id=msg_id,
                provider=provider,
                persona_instruction=native.instruction,
                recent_turns=visible,
                recent_interrupts=recent,
                style_examples=custom_pool,
                mode=mode,
                thinking_effort=thinking_effort,
                timeout_seconds=timeout_seconds,
                cancel_after_other_msgs=cancel_after,
                controller=controller,
            )
            if live.get("cancelled"):
                await asyncio.to_thread(
                    _observe, actions.skip, context, native.event_id,
                    reason="repeat_interleaved_cancelled", release_burst=True,
                )
                logger.info(
                    "[CompanionV2] 群复读打断因切话题动态取消（不扣额度）event_ref=%s other_msgs=%s",
                    native.event_id, live.get("other_msgs"),
                )
                return {
                    "action": "interrupt",
                    "state": "skipped",
                    "reason": "repeat_interleaved_cancelled",
                    "other_msgs": live.get("other_msgs", 0),
                    **({"laya_verdict": laya_verdict} if laya_verdict else {}),
                }

            candidate_text = str(live.get("text") or "").strip()
            if candidate_text:
                final_text = candidate_text
                interrupt_source = str(live.get("source") or "live_llm")
            else:
                # Pillar 3: 0ms fallback to prewarmed persona pool (in hybrid mode) -> custom pool.
                prewarm_line = ""
                needs_refill = False
                if mode == "hybrid" and prewarm_enabled:
                    prewarm_line, needs_refill = await asyncio.to_thread(
                        actions.pop_prewarm_line,
                        context,
                        persona_hash=persona_hash,
                        burst_signature=operation["signature"],
                        recent=recent,
                    )
                    if needs_refill and provider is not None:
                        repeat_runtime.schedule_prewarm_refill(
                            actions=actions,
                            context=context,
                            persona_hash=persona_hash,
                            provider=provider,
                            persona_instruction=native.instruction,
                            style_examples=custom_pool,
                            thinking_effort=thinking_effort,
                            timeout_seconds=timeout_seconds,
                            now_fn=controller.now,
                            controller=controller,
                        )
                if prewarm_line:
                    final_text = prewarm_line
                    interrupt_source = "prewarm_pool"
                else:
                    final_text = (
                        laya_selected_line
                        or choose_non_repeating_line(custom_pool, recent, burst_signature=operation["signature"])
                        or operation["text"]
                    )
                    interrupt_source = "custom_pool_fallback"

            # Keep prewarmed persona pool warm in idle background (hybrid + prewarm_enabled).
            if mode == "hybrid" and prewarm_enabled and provider is not None and interrupt_source != "prewarm_pool":
                status = await asyncio.to_thread(actions.prewarm_status, context, persona_hash=persona_hash)
                if status["needs_refill"]:
                    repeat_runtime.schedule_prewarm_refill(
                        actions=actions,
                        context=context,
                        persona_hash=persona_hash,
                        provider=provider,
                        persona_instruction=native.instruction,
                        style_examples=custom_pool,
                        thinking_effort=thinking_effort,
                        timeout_seconds=timeout_seconds,
                        now_fn=controller.now,
                        controller=controller,
                    )

            other_msgs = int(live.get("other_msgs") or 0)
            if (
                quote_on_interleave
                and other_msgs > 0
                and (cancel_after == 0 or other_msgs < cancel_after)
                and live.get("last_repeat_msg_id")
            ):
                quoted_message_id = str(live["last_repeat_msg_id"])

            if final_text != operation["text"]:
                updated = await asyncio.to_thread(
                    actions.update_planned_action, context, native.event_id, text=final_text,
                )
                if updated is not None:
                    operation = updated
        else:
            if repeat_runtime is not None:
                repeat_runtime._cancel_prefetch(owner)
            if laya_selected_line:
                final_text = laya_selected_line
                interrupt_source = "laya_pool_pick"
                if final_text != operation["text"]:
                    updated = await asyncio.to_thread(
                        actions.update_planned_action, context, native.event_id, text=final_text,
                    )
                    if updated is not None:
                        operation = updated
            else:
                interrupt_source = "pool"
    elif repeat_runtime is not None:
        repeat_runtime._cancel_prefetch(owner)

    used_image_key = ""
    if effective_media == "image" and image is not None:
        primary_message = MessageEventResult(chain=[image])
        followup_image_message = None
        used_image_key = str((chosen_image_entry or {}).get("id") or (chosen_image_entry or {}).get("path") or "")
    elif effective_media == "text_then_image" and image is not None:
        text_chain = [Reply(id=quoted_message_id), Plain(final_text)] if quoted_message_id else [Plain(final_text)]
        primary_message = MessageEventResult(chain=text_chain)
        followup_image_message = MessageEventResult(chain=[image])
        used_image_key = str((chosen_image_entry or {}).get("id") or (chosen_image_entry or {}).get("path") or "")
    else:
        text_chain = [Reply(id=quoted_message_id), Plain(final_text)] if quoted_message_id else [Plain(final_text)]
        primary_message = MessageEventResult(chain=text_chain)
        followup_image_message = None

    ledger = participation.admission
    await asyncio.to_thread(
        _observe, ledger.record_core_reply, context, native.event_id,
        instruction=native.instruction, reason="repeat", mentioned=False, at=native.at,
    )
    await asyncio.to_thread(
        _observe, ledger.mark_core_participation, context, native.event_id, mode="reply",
        reason=operation["reason"],
        act=REPEAT_FOLLOW if operation["action"] == "follow" else REPEAT_INTERRUPT,
        signature=operation["signature"],
    )
    require(await controller.authorize_core_reply(event, target, prepared))
    _, used_today = await asyncio.to_thread(
        _other_speech_count, participation, context, native, settings, controller.now(),
    )
    if not await asyncio.to_thread(
        actions.begin, context, native.event_id,
        used_today=used_today, limit=settings["group_interject_max_daily"],
    ):
        saved = await asyncio.to_thread(actions.read, context, native.event_id)
        return {"action": saved["action"], "state": saved["state"], "reason": saved["reason"]}
    await asyncio.to_thread(
        _observe, ledger.mark_core_reply, context, native.event_id, stage="send_started", at=controller.now(),
    )

    async def send_repeat(message):
        if getattr(getattr(event, "platform_meta", None), "name", None) == "discord":
            from .core_reply_media_delivery import send_discord_core_reply

            async def authorize():
                require(await controller.authorize_core_reply(event, target, prepared))

            state = {"prepared": prepared, "_authorize_delivery": authorize}
            if not await send_discord_core_reply(event, state, message):
                raise TaskError("discord_message_rejected", "Discord rejected the repeat")
        else:
            await event.send(message)

    try:
        await send_repeat(primary_message)
    except BaseException as error:
        await asyncio.to_thread(_observe, actions.finish, context, native.event_id, state="unknown", at=controller.now())
        await asyncio.to_thread(
            _observe, ledger.mark_core_reply, context, native.event_id, stage="send_unknown", at=controller.now(),
        )
        await asyncio.to_thread(
            _observe, ledger.mark_core_reply, context, native.event_id, stage="completed", at=controller.now(),
        )
        if isinstance(error, Exception):
            raise TaskError("group_repeat_send_unknown", "repeat send outcome is unknown; it will not be replayed") from error
        raise

    followup_sent = False
    if followup_image_message is not None:
        pause_sec = _text_then_image_pause_seconds()
        try:
            if pause_sec > 0:
                await asyncio.sleep(pause_sec)
            await send_repeat(followup_image_message)
            followup_sent = True
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning(
                "[CompanionV2] 群复读先字后图连击补发图片降级 event_ref=%s error_type=%s",
                native.event_id, type(error).__name__,
            )
            used_image_key = ""
            effective_media = "text"

    courtesy = getattr(session, "group_courtesy", None)
    if courtesy is not None:
        courtesy.note_sent(event)
    await asyncio.to_thread(
        _observe, actions.finish, context, native.event_id,
        state="returned", at=controller.now(), image_used=used_image_key,
    )
    await asyncio.to_thread(
        _observe, ledger.mark_core_reply, context, native.event_id, stage="send_returned", at=controller.now(),
    )
    await asyncio.to_thread(
        _observe, ledger.mark_core_reply, context, native.event_id, stage="completed", at=controller.now(),
    )
    observer = session.core_reply_observations
    if observer is not None:
        # observer.output schedules an asyncio task on the running loop; keep it on the loop thread.
        _observe(observer.output, prepared, "" if effective_media == "image" else final_text, state="send_returned")
    logger.info(
        "[CompanionV2] 群复读动作 event_ref=%s action=%s source=%s quoted=%s media=%s send_state=returned platform_confirmed=false",
        native.event_id,
        operation["action"],
        interrupt_source if operation["action"] == "interrupt" else "follow",
        bool(quoted_message_id),
        effective_media,
    )
    return {
        "action": operation["action"],
        "state": "returned",
        "reason": operation["reason"],
        "media": effective_media,
        "text": "" if effective_media == "image" else final_text,
        **({"image_id": used_image_key, "image_path": str((chosen_image_entry or {}).get("path") or "")} if used_image_key else {}),
        **({"followup_image_sent": True} if followup_sent else {}),
        **({"interrupt_source": interrupt_source} if operation["action"] == "interrupt" else {}),
        **({"quoted": True, "quoted_message_id": quoted_message_id} if quoted_message_id else {}),
        **({"laya_verdict": laya_verdict} if laya_verdict else {}),
        **({"burst_kind": laya_burst_kind} if laya_burst_kind else {}),
    }
