"""Serialize media follow-ups and preserve per-sender order before AstrBot core.

AstrBot's ``follow_up.py`` captures any inbound event from the same sender on
an active ``unified_msg_origin`` before ``InternalAgentSubStage`` builds the
multimodal request. On hosts that reduce captured events to plain text
placeholders (for example ``[图片]``), a media message sent while the previous
turn is still running loses its attachment and never enters the vision/media
pipeline.

This guard runs at the plugin handoff right before an admitted turn enters
AstrBot's core pipeline:

* Pure-text follow-ups with no waiting/unstarted media turn ahead of them pass
  through immediately, keeping AstrBot's native in-run text follow-up intact.
* Media-bearing follow-ups (``Image``, ``Video``, ``Record``, ``File``,
  ``Forward``/``Node``/``Nodes``, media-bearing or unresolved ``Reply``, and
  pre-attached multimodal ``provider_request``) wait until active core turns
  for the same ``(umo, sender_id)`` finish and any live host runner clears, so
  the media event enters AstrBot cleanly as a full multimodal turn.
* Subsequent plain-text turns from the same sender queue behind a waiting or
  not-yet-started media turn in strict arrival order, and release once that
  media turn reaches ``on_agent_begin`` (holding AstrBot's session lock with
  its runner registered) or finishes. Different chats and different group
  senders are never blocked.

Because each AstrBot event runs in its own ``asyncio.Task``, waiting here never
blocks ``EventBus.dispatch`` or other conversations, and coexists without extra
latency when an upstream AstrBot build also skips media in ``follow_up.py``.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import hashlib
import logging
import math
import time
from typing import Any
import weakref

from companion_v2.decision.prompt import (
    FOLLOWUP_RELATION_CHOICES,
    followup_relation_question,
    render_followup_relation_state,
)


logger = logging.getLogger(__name__)

MEDIA_COMPONENT_KINDS = frozenset({
    "image",
    "video",
    "record",
    "audio",
    "file",
    "forward",
    "node",
    "nodes",
})
REPLY_COMPONENT_KINDS = frozenset({"reply"})
MEDIA_PART_TYPES = frozenset({"image_url", "audio_url", "input_audio"})
DEFAULT_WAIT_TIMEOUT_SECONDS = 180.0
DEFAULT_MAX_LIVE_WAIT_TIMEOUT_SECONDS = 900.0
DEFAULT_LIGHT_GROUP_WAIT_TIMEOUT_SECONDS = 45.0
DEFAULT_LIGHT_GROUP_LIVE_HARD_TIMEOUT_SECONDS = 300.0
DEFAULT_PASSIVE_STALENESS_TTL_SECONDS = 90.0
DEFAULT_PASSIVE_STALENESS_MIN_NEWER_MESSAGES = 3
DEFAULT_DELAYED_MENTION_AGE_NOTICE_SECONDS = 180.0
DEFAULT_HOST_POLL_INTERVAL_SECONDS = 0.05
DEFAULT_IMAGE_REF_DEDUP_WINDOW_SECONDS = 180.0
GROUP_MULTITARGET_MAX_SPEAKERS = 4
GROUP_MULTITARGET_EXTRA = "_companion_v2_group_multitarget"
HEAVY_TURN_EXTRA = "_companion_v2_heavy_turn"
DELAYED_TURN_AGE_EXTRA = "_companion_v2_delayed_turn_age"
_IMAGE_REF_DEDUP_MAX_KEYS = 512
_MAX_COMPONENT_DEPTH = 6
_ACTIVE_FOLLOWUP_GUARDS: "weakref.WeakSet[CoreReplyFollowUpGuard]" = weakref.WeakSet()
SUPERSEDED_BY_QUOTING_TURN = "superseded_by_quoting_turn"
SUPERSEDED_BY_NEWER_SAME_SPEAKER_TURN = "superseded_by_newer_same_speaker_turn"
SUPERSEDED_GROUP_REASONS = frozenset({SUPERSEDED_BY_QUOTING_TURN, SUPERSEDED_BY_NEWER_SAME_SPEAKER_TURN})
GROUP_TURN_LEDGER_TTL_SECONDS = 300.0
GROUP_TURN_LEDGER_MAX_ENTRIES = 64
_GROUP_TURN_LEDGER_MAX_GROUPS = 256


def _attr_or_key(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _component_kind(part: Any) -> str:
    kind = _attr_or_key(part, "type")
    value = getattr(kind, "value", getattr(kind, "name", kind))
    if isinstance(value, str) and value.strip():
        return value.strip().casefold()
    name = type(part).__name__
    return name.strip().casefold() if isinstance(name, str) else ""


def _nonempty_identifier(value: Any) -> bool:
    if value is None or isinstance(value, bool):
        return False
    text = str(value).strip()
    return bool(text) and text != "0"


def event_umo(event: Any) -> str:
    """Resolve the session origin key AstrBot's follow-up registry indexes by."""
    if event is None:
        return ""
    origin = getattr(event, "unified_msg_origin", None)
    if isinstance(origin, str) and origin.strip():
        return origin.strip()
    getter = getattr(event, "get_session_id", None)
    if callable(getter):
        try:
            value = getter()
        except Exception:
            value = None
        if isinstance(value, str) and value.strip():
            return value.strip()
    value = getattr(event, "session_id", None)
    return value.strip() if isinstance(value, str) and value.strip() else ""


def event_sender_id(event: Any) -> str:
    """Resolve the sender identifier AstrBot's follow-up matcher compares."""
    if event is None:
        return ""
    getter = getattr(event, "get_sender_id", None)
    if callable(getter):
        try:
            value = getter()
        except Exception:
            value = None
        if value is not None and str(value).strip():
            return str(value).strip()
    sender = getattr(getattr(event, "message_obj", None), "sender", None)
    user_id = getattr(sender, "user_id", None)
    if user_id is not None and str(user_id).strip():
        return str(user_id).strip()
    return ""


def _event_messages(event: Any) -> tuple[Any, ...]:
    getter = getattr(event, "get_messages", None)
    if callable(getter):
        try:
            messages = getter()
            if isinstance(messages, (list, tuple)):
                return tuple(messages)
        except Exception:
            pass
    raw = getattr(getattr(event, "message_obj", None), "message", None)
    return tuple(raw) if isinstance(raw, (list, tuple)) else ()


def _provider_request_has_media(request: Any) -> bool:
    if request is None:
        return False
    if _attr_or_key(request, "image_urls") or _attr_or_key(request, "audio_urls"):
        return True
    parts = _attr_or_key(request, "extra_user_content_parts")
    if isinstance(parts, (list, tuple)):
        for part in parts:
            part_type = _attr_or_key(part, "type")
            if isinstance(part_type, str) and part_type.strip().casefold() in MEDIA_PART_TYPES:
                return True
    return False


def event_media_kinds(event: Any) -> tuple[str, ...]:
    """Return normalized media kinds that must not be collapsed into text follow-up."""
    found: list[str] = []
    seen: set[int] = set()

    def visit(items: Any, *, quoted: bool, depth: int) -> None:
        if depth > _MAX_COMPONENT_DEPTH or not isinstance(items, (list, tuple)):
            return
        for part in items:
            marker = id(part)
            if marker in seen:
                continue
            seen.add(marker)
            kind = _component_kind(part)
            if kind in MEDIA_COMPONENT_KINDS:
                normalized = "record" if kind == "audio" else kind
                found.append(f"reply_{normalized}" if quoted else normalized)
                continue
            if kind in REPLY_COMPONENT_KINDS:
                chain = _attr_or_key(part, "chain")
                if isinstance(chain, (list, tuple)) and chain:
                    visit(chain, quoted=True, depth=depth + 1)
                elif not quoted and _nonempty_identifier(_attr_or_key(part, "id")):
                    # Nested 2nd-hop replies (quoted=True) are truncated by
                    # OneBot adapters (get_reply=False) and are NOT unresolved
                    # media on the outer message. Top-level replies whose text
                    # is already resolved are also plain text.
                    reply_text = _attr_or_key(part, "message_str") or _attr_or_key(part, "text")
                    if not (isinstance(reply_text, str) and reply_text.strip()):
                        found.append("reply_unresolved")

    visit(_event_messages(event), quoted=False, depth=0)

    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            provider_request = getter("provider_request")
        except Exception:
            provider_request = None
        if _provider_request_has_media(provider_request):
            found.append("provider_request_media")

    return tuple(dict.fromkeys(found))


def event_requires_media_serialization(event: Any) -> bool:
    """Whether this event carries media that text-only follow-up would lose."""
    return bool(event_media_kinds(event))


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def _image_component_sha256(part: Any) -> str | None:
    """Compute a stable SHA-256 fingerprint for an image component or locator."""
    import base64
    from .core_reply_media import extract_bare_image_md5

    explicit = _attr_or_key(part, "sha256")
    if isinstance(explicit, str) and len(explicit.strip()) == 64:
        return explicit.strip().lower()
    raw_bytes = _attr_or_key(part, "bytes")
    if isinstance(raw_bytes, (bytes, bytearray)) and raw_bytes:
        return hashlib.sha256(bytes(raw_bytes)).hexdigest()
    file_ref = _attr_or_key(part, "file")
    url_ref = _attr_or_key(part, "url")
    locator_ref = _attr_or_key(part, "locator")
    for candidate in (file_ref, url_ref, locator_ref):
        if not isinstance(candidate, str) or not candidate.strip():
            continue
        stripped = candidate.strip()
        if stripped.startswith("base64://"):
            b64 = stripped.removeprefix("base64://").strip()
            try:
                return hashlib.sha256(base64.b64decode(b64, validate=False)).hexdigest()
            except Exception:
                return _sha256_text(stripped)
        md5_hex = extract_bare_image_md5(stripped)
        if md5_hex is not None:
            return _sha256_text(f"md5:{md5_hex}")
    for candidate in (file_ref, url_ref, locator_ref):
        if isinstance(candidate, str) and candidate.strip():
            return _sha256_text(f"ref:{candidate.strip()}")
    return None


def extract_event_image_fingerprints(event: Any) -> tuple[str, ...]:
    """Extract stable SHA-256 fingerprints for direct, quoted, or cached bare images."""
    found: list[str] = []
    seen_objs: set[int] = set()

    def visit(items: Any, *, depth: int) -> None:
        if depth > _MAX_COMPONENT_DEPTH or not isinstance(items, (list, tuple)):
            return
        for part in items:
            marker = id(part)
            if marker in seen_objs:
                continue
            seen_objs.add(marker)
            kind = _component_kind(part)
            if kind == "image":
                fp = _image_component_sha256(part)
                if fp:
                    found.append(fp)
            elif kind in REPLY_COMPONENT_KINDS:
                chain = _attr_or_key(part, "chain")
                if isinstance(chain, (list, tuple)) and chain:
                    visit(chain, depth=depth + 1)

    visit(_event_messages(event), depth=0)

    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            bare = getter("_companion_v2_recent_bare_images")
        except Exception:
            bare = None
        if isinstance(bare, Mapping):
            for loc in bare.get("locators") or ():
                fp = _image_component_sha256(loc)
                if fp:
                    found.append(fp)
    return tuple(dict.fromkeys(found))


def is_blocking_group_media(event: Any, media_kinds: tuple[str, ...]) -> bool:
    """Whether a group message should block multi-target batching as a media turn.

    Direct attachments (``image``, ``video``, ``record``, ``file``, ``forward``,
    etc.) and unresolved quotes always serialize as media turns. A pure-text
    group message that merely quotes an earlier image (``media_kinds ==
    ("reply_image",)``) is treated as plain text for multi-target batching
    unless it has empty text (pointing straight at the quoted image) or an
    explicit ``TurnIntentBundle`` / functional command marks it as an active
    media/image request.
    """
    if not media_kinds:
        return False
    if any(kind != "reply_image" for kind in media_kinds):
        return True
    # Only ``("reply_image",)`` remains: check whether the speaker actually
    # asked for visual/image processing or just sent text reacting to an old pic.
    plain_text = _event_plain_text(event).strip()
    if not plain_text:
        return True
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            from .turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
            bundle = getter(TURN_INTENT_BUNDLE_EXTRA)
        except Exception:
            bundle = None
        core = None
        try:
            core = getter("_companion_v2_core_reply_context")
        except Exception:
            core = None
        if bundle is None and isinstance(core, Mapping):
            prepared = core.get("prepared")
            if isinstance(prepared, Mapping):
                bundle = prepared.get("laya_turn_bundle")
        if bundle is not None:
            media_req = str(getattr(bundle, "media_request", "") or "").strip().lower()
            if media_req and media_req not in {"none", "text_only"}:
                return True
        if isinstance(core, Mapping):
            command = core.get("functional_command")
            if getattr(command, "intent", None) in {"image_generate", "image_edit"}:
                return True
    return False


FOLLOWUP_LAYA_TIMEOUT_SECONDS = 0.8


async def classify_followup_relation(
    followup_text: str,
    *,
    active_turn_text: str = "",
    laya_service: Any = None,
    timeout_seconds: float = FOLLOWUP_LAYA_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Optional lightweight Laya check classifying a mid-turn plain-text follow-up.

    Returns ``supplement`` (default / silent fallback), ``new_topic``, or ``closing_ack``.
    """
    text = str(followup_text or "").strip()
    if not text:
        return {"status": "skipped", "relation": "supplement", "confidence": None}
    classify_fn = getattr(laya_service, "classify_questions", None)
    if not callable(classify_fn):
        return {"status": "skipped", "relation": "supplement", "confidence": None}
    try:
        state = render_followup_relation_state(text, active_turn_text=active_turn_text)
        questions = followup_relation_question()
        result = await asyncio.wait_for(
            classify_fn(
                state,
                questions,
                logical_source="followup_guard",
                timeout_seconds=timeout_seconds,
            ),
            timeout=max(0.2, float(timeout_seconds) + 0.15),
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] 追发语义判断 Laya 降级 error_type=%s", type(error).__name__)
        return {"status": "skipped", "relation": "supplement", "confidence": None}
    if not isinstance(result, Mapping) or result.get("status") != "ok":
        return {"status": "skipped", "relation": "supplement", "confidence": None}
    answer = (result.get("answers") or {}).get("followup_relation")
    if not isinstance(answer, Mapping):
        return {"status": "skipped", "relation": "supplement", "confidence": None}
    relation = str(answer.get("choice") or "").strip()
    if relation not in FOLLOWUP_RELATION_CHOICES:
        return {"status": "skipped", "relation": "supplement", "confidence": None}
    raw_conf = answer.get("answer_confidence")
    confidence = (
        float(raw_conf)
        if type(raw_conf) in (int, float) and not isinstance(raw_conf, bool) and math.isfinite(raw_conf)
        else None
    )
    return {"status": "ok", "relation": relation, "confidence": confidence}


def _event_stopped_or_suppressed(event: Any) -> bool:
    if event is None:
        return True
    if getattr(event, "call_llm", False):
        return True
    checker = getattr(event, "is_stopped", None)
    if callable(checker):
        try:
            if checker():
                return True
        except Exception:
            pass
    return False


def _default_active_runners() -> Mapping[str, Any] | None:
    try:
        from .astrbot_compat import active_host_runners
    except Exception:
        return None
    return active_host_runners()


def _default_host_serializes_media() -> bool:
    """Whether AstrBot core natively defers media follow-ups in arrival order."""
    import importlib

    try:
        follow_up = importlib.import_module("astrbot.core.pipeline.process_stage.follow_up")
    except Exception:
        return False
    if not hasattr(follow_up, "_FOLLOW_UP_ORDER_STATE"):
        return False
    if callable(getattr(follow_up, "extract_plain_steering_text", None)):
        return True
    try:
        mention_render = importlib.import_module("astrbot.core.message.mention_render")
    except Exception:
        return False
    return callable(getattr(mention_render, "extract_plain_steering_text", None))


def _event_message_id(event: Any) -> str:
    if event is None:
        return ""
    message_obj = getattr(event, "message_obj", None)
    raw = getattr(message_obj, "raw_message", None)
    raw_mid = raw.get("message_id") if isinstance(raw, Mapping) else getattr(raw, "message_id", None)
    for candidate in (getattr(message_obj, "message_id", None), raw_mid):
        if candidate is None or isinstance(candidate, bool):
            continue
        if isinstance(candidate, int):
            if candidate != 0:
                return str(candidate)
        elif isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return ""


def _event_created_at(event: Any) -> float | None:
    """Host arrival time in seconds (millisecond stamps are normalized)."""
    message_obj = getattr(event, "message_obj", None)
    for raw in (getattr(event, "created_at", None), getattr(message_obj, "timestamp", None)):
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            continue
        value = float(raw)
        if math.isfinite(value) and value > 0:
            return value / 1000.0 if value > 1e11 else value
    return None


def _event_is_explicit_group_address(event: Any, *, mention_only: bool = False) -> bool:
    """Whether a group message @-mentions the bot or replies to the bot's own message.

    Events whose bot account cannot be verified count as explicit, so the
    supersede check fails open and never silences a real invitation.
    """
    account_id = ""
    getter = getattr(event, "get_self_id", None)
    if callable(getter):
        try:
            account_id = str(getter() or "").strip()
        except Exception:
            account_id = ""
    if not account_id:
        account_id = str(getattr(getattr(event, "message_obj", None), "self_id", "") or "").strip()
    if not account_id:
        return not mention_only
    try:
        from .group_admission import group_trigger_facts
        facts = group_trigger_facts(event, account_id)
    except Exception:
        return not mention_only
    return bool(facts.get("mentioned") or (not mention_only and facts.get("quoted_bot")))


def _event_display_name(event: Any, fallback: str = "") -> str:
    if event is None:
        return fallback
    getter = getattr(event, "get_sender_name", None)
    if callable(getter):
        try:
            name = getter()
            if isinstance(name, str) and name.strip():
                return name.strip()
        except Exception:
            pass
    sender = getattr(getattr(event, "message_obj", None), "sender", None)
    for attr in ("card", "nickname", "name"):
        value = getattr(sender, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return fallback


def _event_plain_text(event: Any) -> str:
    if event is None:
        return ""
    for candidate in (
        getattr(event, "message_str", None),
        getattr(getattr(event, "message_obj", None), "message_str", None),
    ):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    parts: list[str] = []
    for part in _event_messages(event):
        if _component_kind(part) in {"plain", "text"}:
            text = _attr_or_key(part, "text", "")
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
    return " ".join(parts).strip()


def _event_quoted_text(event: Any) -> str:
    for part in _event_messages(event):
        if _component_kind(part) not in REPLY_COMPONENT_KINDS:
            continue
        for attr in ("message_str", "text"):
            value = _attr_or_key(part, attr, "")
            if isinstance(value, str) and value.strip():
                return value.strip()
        chain = _attr_or_key(part, "chain")
        if isinstance(chain, (list, tuple)):
            bits = []
            for item in chain:
                if _component_kind(item) in {"plain", "text"}:
                    t = _attr_or_key(item, "text", "")
                    if isinstance(t, str) and t.strip():
                        bits.append(t.strip())
            if bits:
                return " ".join(bits).strip()
    return ""


def _event_quoted_message_ids(event: Any) -> tuple[str, ...]:
    """Extract deduplicated non-zero quoted Reply message IDs from ``event``."""
    found: list[str] = []
    for part in _event_messages(event):
        if _component_kind(part) not in REPLY_COMPONENT_KINDS:
            continue
        rid = _attr_or_key(part, "id")
        if _nonempty_identifier(rid):
            normalized = str(rid).strip()
            if normalized not in found:
                found.append(normalized)
    raw_msg = getattr(getattr(event, "message_obj", None), "raw_message", None)
    raw_chain = raw_msg.get("message") if isinstance(raw_msg, Mapping) else None
    if isinstance(raw_chain, (list, tuple)):
        for seg in raw_chain:
            if not isinstance(seg, Mapping) or str(seg.get("type") or "").strip().lower() != "reply":
                continue
            data = seg.get("data")
            rid = data.get("id") if isinstance(data, Mapping) else seg.get("id")
            if _nonempty_identifier(rid):
                normalized = str(rid).strip()
                if normalized not in found:
                    found.append(normalized)
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            core = getter("_companion_v2_core_reply_context")
        except Exception:
            core = None
        prepared = core.get("prepared") if isinstance(core, Mapping) else None
        captured = prepared.get("native_input") if isinstance(prepared, Mapping) else None
        for quote in getattr(captured, "quotes", ()):
            rid = getattr(quote, "message_id", None)
            if _nonempty_identifier(rid):
                normalized = str(rid).strip()
                if normalized not in found:
                    found.append(normalized)
    return tuple(found)


def _event_quoted_image_locators(event: Any) -> tuple[Any, ...]:
    """Capture quoted image locators so absorbed ``reply_image`` slots remain accessible."""
    try:
        from .core_reply_media import _QuotedImages, frozen_image_locators
        locators = frozen_image_locators(event, include_recent=False, include_multitarget=False)
    except Exception:
        return ()
    return tuple(item for item in locators if isinstance(item, _QuotedImages))


def _event_slot_gate_context(event: Any) -> dict[str, Any]:
    """Snapshot per-speaker turn gate inputs from an event before batch absorption."""
    result: dict[str, Any] = {}
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return result
    bundle = None
    try:
        from .turn_intent_router import TURN_INTENT_BUNDLE_EXTRA
        bundle = getter(TURN_INTENT_BUNDLE_EXTRA)
    except Exception:
        bundle = None
    core = None
    try:
        core = getter("_companion_v2_core_reply_context")
    except Exception:
        core = None
    prepared = core.get("prepared") if isinstance(core, Mapping) else None
    if isinstance(prepared, Mapping):
        if bundle is None:
            bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
        if prepared.get("laya_decision") is not None:
            result["laya_decision"] = prepared.get("laya_decision")
        if prepared.get("voice_reply_policy") is not None:
            result["voice_reply_policy"] = prepared.get("voice_reply_policy")
        if prepared.get("voice_explicit_request"):
            result["voice_explicit_request"] = True
        if prepared.get("voice_primary_mention"):
            result["voice_primary_mention"] = True
        if "reaction_reply_enabled" in prepared:
            result["reaction_reply_enabled"] = bool(prepared.get("reaction_reply_enabled"))
    if bundle is not None:
        result["laya_turn_bundle"] = bundle
    return result


def _runner_event(runner: Any) -> Any:
    run_context = getattr(runner, "run_context", None)
    context = getattr(run_context, "context", None)
    runner_event = getattr(context, "event", None)
    if runner_event is None:
        runner_event = getattr(getattr(runner, "input", None), "event", None)
    return runner_event


def runner_is_live(
    runner: Any,
    *,
    exclude_event: Any = None,
) -> bool:
    """Whether a host runner or active turn is currently running on this session."""
    if runner is None:
        return False
    done_attr = getattr(runner, "done", None)
    if callable(done_attr):
        try:
            if done_attr():
                return False
        except Exception:
            pass
    elif isinstance(done_attr, bool) and done_attr:
        return False
    stop_check = getattr(runner, "_is_stop_requested", None)
    if callable(stop_check):
        try:
            if stop_check():
                return False
        except Exception:
            pass
    if (
        getattr(runner, "cancellation_requested", False)
        or getattr(runner, "_cancel_requested", False)
        or getattr(runner, "_stop_task", None) is not None
    ):
        return False
    runner_event = _runner_event(runner)
    if runner_event is None or runner_event is exclude_event:
        return False
    getter = getattr(runner_event, "get_extra", None)
    if callable(getter):
        try:
            if getter("agent_stop_requested"):
                return False
        except Exception:
            pass
    return True


def runner_can_capture_followup(
    runner: Any,
    sender_id: str,
    *,
    exclude_event: Any = None,
) -> bool:
    """Mirror AstrBot ``try_capture_follow_up`` eligibility without mutating state."""
    if not sender_id or not runner_is_live(runner, exclude_event=exclude_event):
        return False
    runner_event = _runner_event(runner)
    active_sender_id = event_sender_id(runner_event)
    if not active_sender_id or active_sender_id != sender_id:
        return False
    return True


def _private_output_interrupted(event: Any) -> bool:
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA, private_reply_interrupt_pending

    getter = getattr(event, "get_extra", None)
    state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    return isinstance(state, Mapping) and bool(
        state.get("reply_interrupted") or private_reply_interrupt_pending(state)
    )


@dataclass
class _ActiveTurn:
    key: tuple[str, str]
    event: Any
    owner_task: asyncio.Task[Any] | None
    is_media: bool
    is_heavy: bool = False
    heavy_reason: str = ""
    started: bool = False
    finished: bool = False
    on_turn_done: Callable[[Any, asyncio.Task[Any]], Any] | None = None
    _done_callback: Callable[[asyncio.Task[Any]], Any] | None = None


def _event_is_explicit_group_mention(event: Any) -> bool:
    """Return True when a group event explicitly @-mentions the bot (vs passive/ambient followup)."""
    if event is None:
        return False
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            core = getter("_companion_v2_core_reply_context")
        except Exception:
            core = None
        prepared = core.get("prepared") if isinstance(core, Mapping) else None
        if isinstance(prepared, Mapping):
            admission = prepared.get("group_admission")
            if isinstance(admission, Mapping):
                if "mentioned" in admission:
                    return bool(admission.get("mentioned"))
                if str(admission.get("reason") or "").strip() == "explicit_mention":
                    return True
            if prepared.get("voice_primary_mention"):
                return True
    if getattr(event, "is_at_or_wake_command", False):
        return True
    bot_id = ""
    self_getter = getattr(event, "get_self_id", None)
    if callable(self_getter):
        try:
            bot_id = str(self_getter() or "").strip()
        except Exception:
            bot_id = ""
    if not bot_id:
        bot_id = str(getattr(getattr(event, "message_obj", None), "self_id", "") or "").strip()
    for part in _event_messages(event):
        kind = _component_kind(part)
        if kind == "atall":
            return True
        if kind != "at":
            continue
        target = str(_attr_or_key(part, "qq", "") or _attr_or_key(part, "account", "") or "").strip()
        if not target:
            continue
        if target.lower() == "all":
            return True
        if bot_id and target == bot_id:
            return True
    return False


def _event_group_scroll_info(event: Any, umo: str) -> tuple[str, int]:
    """Read group scroll key and inbound sequence attached by GroupScrollDistanceTracker."""
    scroll_key = ""
    inbound_seq = 0
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            from .core_reply_outbound import GROUP_INBOUND_SEQ_EXTRA, GROUP_SCROLL_KEY_EXTRA
            raw_key = getter(GROUP_SCROLL_KEY_EXTRA)
            raw_seq = getter(GROUP_INBOUND_SEQ_EXTRA)
        except Exception:
            raw_key = None
            raw_seq = None
        if isinstance(raw_key, str) and raw_key.strip():
            scroll_key = raw_key.strip()
        if type(raw_seq) is int and raw_seq > 0:
            inbound_seq = raw_seq
        if not scroll_key or inbound_seq <= 0:
            try:
                core = getter("_companion_v2_core_reply_context")
            except Exception:
                core = None
            prepared = core.get("prepared") if isinstance(core, Mapping) else None
            if isinstance(prepared, Mapping):
                if not scroll_key:
                    p_key = prepared.get("group_scroll_key")
                    if isinstance(p_key, str) and p_key.strip():
                        scroll_key = p_key.strip()
                if inbound_seq <= 0:
                    p_seq = prepared.get("group_inbound_seq")
                    if type(p_seq) is int and p_seq > 0:
                        inbound_seq = p_seq
    if not scroll_key:
        scroll_key = str(umo or "").strip()
    return scroll_key, inbound_seq


def _format_delay_age_notice(waited_seconds: float) -> tuple[int, str]:
    delay_minutes = max(1, int(round(max(0.0, float(waited_seconds)) / 60.0)))
    return delay_minutes, f"[延迟 {delay_minutes} 分钟]"


def _prepend_delay_notice_to_text(text: str, notice: str) -> str:
    body = str(text or "").strip()
    if not notice:
        return body
    if not body:
        return notice
    if body.startswith(notice) or body.startswith("[延迟 "):
        return body
    return f"{notice} {body}"


def _attach_delayed_turn_age_notice(event: Any, waited_seconds: float) -> str:
    """Attach compact ``[延迟 X 分钟]`` age metadata onto a delayed group @ turn (0 system_prompt bytes)."""
    delay_minutes, notice = _format_delay_age_notice(waited_seconds)
    if event is None:
        return notice
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        try:
            setter(
                DELAYED_TURN_AGE_EXTRA,
                {
                    "waited_seconds": round(max(0.0, float(waited_seconds)), 1),
                    "delay_minutes": delay_minutes,
                    "notice": notice,
                },
            )
        except Exception:
            pass
    try:
        current = str(getattr(event, "message_str", "") or "").strip()
        if current:
            event.message_str = _prepend_delay_notice_to_text(current, notice)
    except Exception:
        pass
    message_obj = getattr(event, "message_obj", None)
    if message_obj is not None:
        try:
            cur_obj = str(getattr(message_obj, "message_str", "") or "").strip()
            if cur_obj:
                message_obj.message_str = _prepend_delay_notice_to_text(cur_obj, notice)
        except Exception:
            pass
        chain = getattr(message_obj, "message", None)
        if isinstance(chain, list):
            for part in chain:
                if _component_kind(part) in {"plain", "text"}:
                    part_text = _attr_or_key(part, "text", "")
                    if isinstance(part_text, str) and part_text.strip():
                        try:
                            part.text = _prepend_delay_notice_to_text(part_text, notice)
                        except Exception:
                            pass
                        break
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            from .core_reply import CORE_REPLY_CONTEXT_EXTRA
            core = getter(CORE_REPLY_CONTEXT_EXTRA)
            if isinstance(core, dict):
                prepared = core.get("prepared")
                if isinstance(prepared, dict):
                    prev_text = str(prepared.get("text") or "").strip()
                    if prev_text:
                        prepared["text"] = _prepend_delay_notice_to_text(prev_text, notice)
                    native = prepared.get("native_input")
                    if native is not None and hasattr(native, "text"):
                        prev_native = str(getattr(native, "text", "") or "").strip()
                        if prev_native:
                            try:
                                setattr(native, "text", _prepend_delay_notice_to_text(prev_native, notice))
                            except Exception:
                                pass
        except Exception:
            pass
    return notice


def _suppress_expired_waiter_event(event: Any) -> None:
    """Safely mark an expired passive waiter suppressed so host core never replies."""
    if event is None:
        return
    try:
        from .event_routing import suppress_default_reply
        suppress_default_reply(event)
    except Exception:
        call_llm = getattr(event, "should_call_llm", None)
        if callable(call_llm):
            try:
                call_llm(True)
            except Exception:
                pass
        else:
            try:
                event.call_llm = True
            except Exception:
                pass


@dataclass
class _QueuedWaiter:
    seq: int
    event: Any
    owner_task: asyncio.Task[Any] | None
    is_media: bool
    media_kinds: tuple[str, ...]
    sender_id: str = ""
    message_id: str = ""
    display_name: str = ""
    text: str = ""
    event_ref: str = ""
    quoted_text: str = ""
    quoted_message_ids: tuple[str, ...] = ()
    image_locators: tuple[Any, ...] = ()
    channel: str = ""
    image_fingerprints: tuple[str, ...] = ()
    explicit_mention: bool = False
    enqueued_at: float = 0.0
    inbound_scroll_key: str = ""
    inbound_seq: int = 0
    guard_arrival_seq: int = 0
    absorbed_by_leader: bool = False
    superseded_duplicate: bool = False
    recalled: bool = False
    stale_expired: bool = False
    bypassed_once: bool = False
    yielding_to_batch: bool = False
    folded_message_ids: list[str] = field(default_factory=list)
    folded_texts: list[str] = field(default_factory=list)


@dataclass
class _KeyState:
    active_turns: list[_ActiveTurn] = field(default_factory=list)
    waiters: deque[_QueuedWaiter] = field(default_factory=deque)
    wake: asyncio.Event = field(default_factory=asyncio.Event)


@dataclass
class _GroupTurnLedger:
    """Bounded memory of admitted turns in one group.

    ``quoted_ids`` maps message IDs those turns quoted to the record time;
    ``speaker_latest`` maps a sender to ``(arrival_time, record_time)`` of their
    newest admitted turn. Both stay in record-time order for front pruning.
    """

    quoted_ids: OrderedDict[str, float] = field(default_factory=OrderedDict)
    speaker_latest: OrderedDict[str, tuple[float, float]] = field(default_factory=OrderedDict)

    def prune(self, now: float) -> bool:
        while self.quoted_ids and now - next(iter(self.quoted_ids.values())) > GROUP_TURN_LEDGER_TTL_SECONDS:
            self.quoted_ids.popitem(last=False)
        while (self.speaker_latest
               and now - next(iter(self.speaker_latest.values()))[1] > GROUP_TURN_LEDGER_TTL_SECONDS):
            self.speaker_latest.popitem(last=False)
        return bool(self.quoted_ids or self.speaker_latest)

    @staticmethod
    def put(store: OrderedDict, key: str, value: Any) -> None:
        store.pop(key, None)
        store[key] = value
        while len(store) > GROUP_TURN_LEDGER_MAX_ENTRIES:
            store.popitem(last=False)


class CoreReplyFollowUpGuard:
    """In-memory per-``(umo, sender_id)`` media barrier and arrival-order guard."""

    def __init__(
        self,
        *,
        wait_timeout_seconds: float = DEFAULT_WAIT_TIMEOUT_SECONDS,
        max_live_wait_timeout_seconds: float | None = None,
        light_group_wait_timeout_seconds: float = DEFAULT_LIGHT_GROUP_WAIT_TIMEOUT_SECONDS,
        light_group_live_hard_timeout_seconds: float | None = None,
        passive_staleness_ttl_seconds: float = DEFAULT_PASSIVE_STALENESS_TTL_SECONDS,
        passive_staleness_min_newer_messages: int = DEFAULT_PASSIVE_STALENESS_MIN_NEWER_MESSAGES,
        delayed_mention_age_notice_seconds: float = DEFAULT_DELAYED_MENTION_AGE_NOTICE_SECONDS,
        host_poll_interval_seconds: float = DEFAULT_HOST_POLL_INTERVAL_SECONDS,
        image_ref_dedup_window_seconds: float = DEFAULT_IMAGE_REF_DEDUP_WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        active_runners_getter: Callable[[], Mapping[str, Any] | None] = _default_active_runners,
        host_serializes_media: bool | Callable[[], bool] | None = None,
        host_context: Any = None,
    ) -> None:
        if type(wait_timeout_seconds) not in (int, float) or wait_timeout_seconds <= 0:
            raise ValueError("follow-up media wait timeout must be positive")
        if type(light_group_wait_timeout_seconds) not in (int, float) or light_group_wait_timeout_seconds <= 0:
            raise ValueError("light_group_wait_timeout_seconds must be positive")
        if type(passive_staleness_ttl_seconds) not in (int, float) or passive_staleness_ttl_seconds < 0:
            raise ValueError("passive_staleness_ttl_seconds must be non-negative")
        if type(passive_staleness_min_newer_messages) is not int or passive_staleness_min_newer_messages < 0:
            raise ValueError("passive_staleness_min_newer_messages must be a non-negative int")
        if type(delayed_mention_age_notice_seconds) not in (int, float) or delayed_mention_age_notice_seconds < 0:
            raise ValueError("delayed_mention_age_notice_seconds must be non-negative")
        if type(host_poll_interval_seconds) not in (int, float) or host_poll_interval_seconds <= 0:
            raise ValueError("follow-up host poll interval must be positive")
        if type(image_ref_dedup_window_seconds) not in (int, float) or image_ref_dedup_window_seconds < 0:
            raise ValueError("image_ref_dedup_window_seconds must be non-negative")
        self._wait_timeout_seconds = float(wait_timeout_seconds)
        self._light_group_wait_timeout_seconds = float(light_group_wait_timeout_seconds)
        if max_live_wait_timeout_seconds is None:
            self._max_live_wait_timeout_seconds = max(
                self._wait_timeout_seconds * 5.0,
                DEFAULT_MAX_LIVE_WAIT_TIMEOUT_SECONDS if self._wait_timeout_seconds >= 60.0 else self._wait_timeout_seconds * 5.0,
            )
        else:
            if type(max_live_wait_timeout_seconds) not in (int, float) or max_live_wait_timeout_seconds < self._wait_timeout_seconds:
                raise ValueError("max_live_wait_timeout_seconds must be >= wait_timeout_seconds")
            self._max_live_wait_timeout_seconds = float(max_live_wait_timeout_seconds)
        if light_group_live_hard_timeout_seconds is None:
            default_light_live = (
                DEFAULT_LIGHT_GROUP_LIVE_HARD_TIMEOUT_SECONDS
                if self._wait_timeout_seconds >= 60.0
                else self._max_live_wait_timeout_seconds
            )
            self._light_group_live_hard_timeout_seconds = min(
                self._max_live_wait_timeout_seconds,
                max(self._light_group_wait_timeout_seconds, default_light_live),
            )
        else:
            if (
                type(light_group_live_hard_timeout_seconds) not in (int, float)
                or light_group_live_hard_timeout_seconds <= 0
            ):
                raise ValueError("light_group_live_hard_timeout_seconds must be positive")
            self._light_group_live_hard_timeout_seconds = float(light_group_live_hard_timeout_seconds)
        self._passive_staleness_ttl_seconds = float(passive_staleness_ttl_seconds)
        self._passive_staleness_min_newer_messages = int(passive_staleness_min_newer_messages)
        self._delayed_mention_age_notice_seconds = float(delayed_mention_age_notice_seconds)
        self._host_poll_interval_seconds = float(host_poll_interval_seconds)
        self._image_ref_dedup_window_seconds = float(image_ref_dedup_window_seconds)
        self._clock = clock
        self._active_runners_getter = active_runners_getter
        self._host_context = host_context
        if host_serializes_media is None:
            self._host_serializes_media_getter = (
                _default_host_serializes_media
                if active_runners_getter is _default_active_runners
                else (lambda: False)
            )
        elif isinstance(host_serializes_media, bool):
            fixed = host_serializes_media
            self._host_serializes_media_getter = lambda _v=fixed: _v
        elif callable(host_serializes_media):
            self._host_serializes_media_getter = host_serializes_media
        else:
            raise TypeError("host_serializes_media must be a bool, callable, or None")
        self._keys: dict[tuple[str, str], _KeyState] = {}
        self._group_waiters: dict[str, deque[_QueuedWaiter]] = {}
        self._group_wakes: dict[str, asyncio.Event] = {}
        self._recent_image_refs: OrderedDict[tuple[str, str, str], tuple[float, str]] = OrderedDict()
        self._group_live_progress: dict[str, tuple[int, tuple[Any, ...], float]] = {}
        self._group_arrival_seq: dict[str, int] = {}
        self._group_turn_ledgers: OrderedDict[str, _GroupTurnLedger] = OrderedDict()
        self._seq = 0
        self._closed = False
        _ACTIVE_FOLLOWUP_GUARDS.add(self)

    def _group_turn_ledger(self, umo: str, now: float, *, create: bool = False) -> _GroupTurnLedger | None:
        ledger = self._group_turn_ledgers.get(umo)
        if ledger is not None:
            if not ledger.prune(now) and not create:
                self._group_turn_ledgers.pop(umo, None)
                return None
            self._group_turn_ledgers.move_to_end(umo)
        elif create:
            ledger = self._group_turn_ledgers[umo] = _GroupTurnLedger()
            while len(self._group_turn_ledgers) > _GROUP_TURN_LEDGER_MAX_GROUPS:
                self._group_turn_ledgers.popitem(last=False)
        return ledger

    def record_group_turn(self, event: Any) -> None:
        """Remember an admitted group turn: what it quoted and when its sender spoke."""
        umo = event_umo(event)
        if self._closed or not umo:
            return
        now = self._clock()
        ledger = self._group_turn_ledger(umo, now, create=True)
        for quoted_id in _event_quoted_message_ids(event):
            ledger.put(ledger.quoted_ids, quoted_id, now)
        sender_id = event_sender_id(event)
        created_at = _event_created_at(event)
        if sender_id and created_at is not None:
            previous = ledger.speaker_latest.get(sender_id)
            latest = created_at if previous is None else max(previous[0], created_at)
            ledger.put(ledger.speaker_latest, sender_id, (latest, now))
        if self._group_waiters.get(umo):
            self._notify_group(umo)

    def record_quoted_message_ids(self, umo: str, quoted_ids: Any) -> None:
        """Supplement consumed quoted message IDs for ``umo`` (e.g. after async Reply resolution)."""
        clean_umo = str(umo or "").strip()
        if self._closed or not clean_umo:
            return
        items = [str(item).strip() for item in (quoted_ids or ()) if _nonempty_identifier(item)]
        if not items:
            return
        now = self._clock()
        ledger = self._group_turn_ledger(clean_umo, now, create=True)
        for qid in items:
            ledger.put(ledger.quoted_ids, qid, now)
        if self._group_waiters.get(clean_umo):
            self._notify_group(clean_umo)

    def clear_group_turn_ledger(self, umo: str) -> bool:
        """Clear the per-group supersede ledger (e.g. on ``/reset`` or ``/new``)."""
        clean_umo = str(umo or "").strip()
        if not clean_umo:
            return False
        return self._group_turn_ledgers.pop(clean_umo, None) is not None

    def superseded_group_reason(self, event: Any) -> str:
        """Return why a late passive group message is already covered by an admitted turn.

        Rule A: an admitted turn quoted this very message. Rule B: the same
        sender already has a newer admitted turn. @bot messages and direct
        replies to the bot are never superseded.
        """
        umo = event_umo(event)
        if self._closed or not umo:
            return ""
        ledger = self._group_turn_ledger(umo, self._clock())
        if ledger is None:
            return ""
        reason = ""
        message_id = _event_message_id(event)
        if message_id and message_id in ledger.quoted_ids:
            reason = SUPERSEDED_BY_QUOTING_TURN
        else:
            sender_id = event_sender_id(event)
            latest = ledger.speaker_latest.get(sender_id) if sender_id else None
            created_at = _event_created_at(event)
            if latest is not None and created_at is not None and math.floor(created_at) < math.floor(latest[0]):
                reason = SUPERSEDED_BY_NEWER_SAME_SPEAKER_TURN
        if reason and _event_is_explicit_group_address(event):
            return ""
        return reason

    def _prune_recent_image_refs(self, now: float) -> None:
        window = self._image_ref_dedup_window_seconds
        if window <= 0:
            self._recent_image_refs.clear()
            return
        for key, (recorded_at, _) in tuple(self._recent_image_refs.items()):
            if (now - recorded_at) > window:
                self._recent_image_refs.pop(key, None)

    def record_reference_image_sha256(
        self,
        umo: str,
        sender_id: str,
        fingerprints: tuple[str, ...] | list[str] | str,
        *,
        caption: str = "",
        now: float | None = None,
    ) -> None:
        """Record reference-image SHA-256 hashes for short-window same-speaker dedup."""
        if not umo or not sender_id or self._image_ref_dedup_window_seconds <= 0:
            return
        items = (fingerprints,) if isinstance(fingerprints, str) else tuple(fingerprints or ())
        ts = self._clock() if now is None else float(now)
        self._prune_recent_image_refs(ts)
        caption_hash = _sha256_text(caption.strip().casefold())
        for fp in items:
            clean = str(fp or "").strip().lower()
            if not clean:
                continue
            key = (umo, sender_id, clean)
            if key in self._recent_image_refs:
                self._recent_image_refs.move_to_end(key)
            elif len(self._recent_image_refs) >= _IMAGE_REF_DEDUP_MAX_KEYS:
                self._recent_image_refs.popitem(last=False)
            self._recent_image_refs[key] = ts, caption_hash

    def find_recent_duplicate_image_ref(
        self,
        umo: str,
        sender_id: str,
        fingerprints: tuple[str, ...] | list[str] | str,
        *,
        caption: str = "",
        now: float | None = None,
    ) -> str | None:
        """Return matching SHA-256 if this speaker submitted the same ref image recently."""
        if not umo or not sender_id or self._image_ref_dedup_window_seconds <= 0:
            return None
        items = (fingerprints,) if isinstance(fingerprints, str) else tuple(fingerprints or ())
        if not items:
            return None
        ts = self._clock() if now is None else float(now)
        self._prune_recent_image_refs(ts)
        caption_hash = _sha256_text(caption.strip().casefold()) if caption.strip() else None
        for fp in items:
            clean = str(fp or "").strip().lower()
            if not clean:
                continue
            key = (umo, sender_id, clean)
            recent = self._recent_image_refs.get(key)
            if recent is not None and (caption_hash is None or recent[1] == caption_hash):
                return clean
        return None

    def _host_serializes_media(self) -> bool:
        try:
            return bool(self._host_serializes_media_getter())
        except Exception:
            return False

    @staticmethod
    def _attach_done_callback(
        event: Any,
        owner_task: asyncio.Task[Any] | None,
        on_turn_done: Callable[[Any, asyncio.Task[Any]], Any] | None,
    ) -> None:
        if owner_task is None or not callable(on_turn_done):
            return

        def _on_done(done_task: asyncio.Task[Any]) -> None:
            try:
                on_turn_done(event, done_task)
            except Exception:
                logger.warning(
                    "[CompanionV2] 核心轮次收尾回调异常",
                    exc_info=True,
                )

        owner_task.add_done_callback(_on_done)

    @property
    def closed(self) -> bool:
        return self._closed

    @staticmethod
    def _current_task() -> asyncio.Task[Any] | None:
        try:
            return asyncio.current_task()
        except RuntimeError:
            return None

    @staticmethod
    def _notify(state: _KeyState) -> None:
        previous = state.wake
        state.wake = asyncio.Event()
        previous.set()

    def _get_group_wake(self, umo: str) -> asyncio.Event:
        wake = self._group_wakes.get(umo)
        if wake is None:
            wake = asyncio.Event()
            self._group_wakes[umo] = wake
        return wake

    def _notify_group(self, umo: str) -> None:
        if not umo:
            return
        previous = self._group_wakes.get(umo)
        if previous is not None:
            self._group_wakes[umo] = asyncio.Event()
            previous.set()

    def _maybe_drop_group_state(self, umo: str) -> None:
        waiters = self._group_waiters.get(umo)
        if waiters is not None and not waiters:
            self._group_waiters.pop(umo, None)
            self._group_live_progress.pop(umo, None)
            self._group_arrival_seq.pop(umo, None)
            previous = self._group_wakes.pop(umo, None)
            if previous is not None:
                previous.set()

    def _get_or_create_state(self, key: tuple[str, str]) -> _KeyState:
        state = self._keys.get(key)
        if state is None:
            state = _KeyState()
            self._keys[key] = state
        return state

    def _maybe_drop_state(self, key: tuple[str, str]) -> None:
        state = self._keys.get(key)
        if state is not None and not state.active_turns and not state.waiters:
            self._keys.pop(key, None)

    def _prune_finished(self, key: tuple[str, str], state: _KeyState | None) -> bool:
        if state is None or not state.active_turns:
            return False
        kept: list[_ActiveTurn] = []
        changed = False
        for turn in state.active_turns:
            if turn.finished or (turn.owner_task is not None and turn.owner_task.done()):
                turn.finished = True
                turn.started = True
                changed = True
                continue
            kept.append(turn)
        if changed:
            state.active_turns[:] = kept
            self._notify(state)
            self._notify_group(key[0])
            self._maybe_drop_state(key)
        return changed

    def _group_active_turns(
        self,
        umo: str,
        *,
        event: Any = None,
        current_task: asyncio.Task[Any] | None = None,
    ) -> list[_ActiveTurn]:
        turns: list[_ActiveTurn] = []
        for key in tuple(self._keys):
            if key[0] != umo:
                continue
            state = self._keys.get(key)
            self._prune_finished(key, state)
            state = self._keys.get(key)
            if state is None:
                continue
            turns.extend(
                self._other_active_turns(
                    state,
                    event=event,
                    current_task=current_task,
                )
            )
        return turns

    def _resolve_host_runner(self, umo: str) -> Any:
        agent = getattr(self._host_context, "agent", None)
        runtimes = getattr(agent, "_runtimes", None)
        runtime = runtimes.get("astrbot") if isinstance(runtimes, Mapping) else None
        active_turn = getattr(runtime, "active_turn", None)
        try:
            if callable(active_turn):
                turn = active_turn(umo)
                runner = getattr(getattr(turn, "session", None), "_runner", None)
                execution = getattr(getattr(runner, "run_context", None), "context", None)
                if getattr(execution, "event", None) is not getattr(getattr(turn, "input", None), "event", None):
                    return None
                return runner
            runners = self._active_runners_getter()
            return runners.get(umo) if isinstance(runners, Mapping) else None
        except Exception:
            return None

    @staticmethod
    def _runner_progress_signature(runner: Any) -> tuple[Any, ...]:
        run_context = getattr(runner, "run_context", None)
        messages = getattr(run_context, "messages", None)
        msg_count = len(messages) if isinstance(messages, (list, tuple)) else 0
        step_used = getattr(runner, "_step_budget_used", None)
        stats = getattr(runner, "stats", None)
        usage = getattr(stats, "token_usage", None)
        total_tokens = getattr(usage, "total", None)
        parts = getattr(runner, "_message_parts", None)
        part_count = len(parts) if isinstance(parts, (list, tuple)) else 0
        state = getattr(runner, "_state", getattr(runner, "state", None))
        return (msg_count, step_used, total_tokens, part_count, str(state))

    def _is_host_runner_actively_progressing(
        self,
        umo: str,
        *,
        exclude_event: Any = None,
        now: float,
    ) -> bool:
        """Return True when a live host runner on ``umo`` is still actively running.

        Prevents premature 180s queue-timeout leakage into AstrBot's blind FIFO
        ``session_lock`` while the active turn is legitimately executing tools or
        streaming, while still allowing safe release if the prior turn is dead/orphaned
        or genuinely stalled past ``max_live_wait_timeout_seconds``.
        """
        runner = self._resolve_host_runner(umo)
        if not runner_is_live(runner, exclude_event=exclude_event):
            self._group_live_progress.pop(umo, None)
            return False
        sig = self._runner_progress_signature(runner)
        runner_id = id(runner)
        prev = self._group_live_progress.get(umo)
        if prev is None or prev[0] != runner_id or prev[1] != sig:
            self._group_live_progress[umo] = (runner_id, sig, now)
            return True
        # Runner is still explicitly live on this umo; allow waiting while within
        # the bounded live-wait ceiling (enforced by caller) even during long
        # single-request thinking/tool execution where counters update at boundaries.
        return True

    @staticmethod
    def _has_actively_progressing_handoff_turn(turns: Sequence[_ActiveTurn]) -> bool:
        """Return True when a prior active turn has already entered AstrBot's core pipeline.

        Covers pre-agent hooks (e.g. ``on_llm_request`` media/video understanding) that
        legitimately run before ``on_agent_begin`` attaches a live host runner, so the
        cross-speaker isolation queue extends cleanly up to ``live_hard_deadline`` instead
        of prematurely timing out into AstrBot's blind FIFO session lock.
        """
        from .core_reply import CORE_REPLY_CONTEXT_EXTRA

        for turn in turns:
            if turn.finished:
                continue
            task = turn.owner_task
            if task is None or task.done():
                continue
            ev = turn.event
            if ev is None or _event_stopped_or_suppressed(ev):
                continue
            getter = getattr(ev, "get_extra", None)
            if not callable(getter):
                continue
            try:
                core_state = getter(CORE_REPLY_CONTEXT_EXTRA)
            except Exception:
                core_state = None
            if not isinstance(core_state, Mapping):
                continue
            if core_state.get("_core_handoff_timeout") is True:
                continue
            if (
                core_state.get("_core_handoff_complete") is True
                or core_state.get("_core_request_seen") is True
            ):
                return True
        return False

    @staticmethod
    def _event_mentions_other_only(event: Any, bot_account_id: str | None = None) -> bool:
        """Return True when a group follow-up explicitly @-mentions someone other than the bot."""
        message_obj = getattr(event, "message_obj", None)
        components = getattr(message_obj, "message", None)
        if not isinstance(components, (list, tuple)) or not components:
            return False
        bot_id = str(bot_account_id or "").strip()
        if not bot_id:
            getter = getattr(event, "get_self_id", None)
            if callable(getter):
                try:
                    bot_id = str(getter() or "").strip()
                except Exception:
                    bot_id = ""
        if not bot_id:
            bot_id = str(getattr(message_obj, "self_id", "") or "").strip()
        mentioned_bot = False
        mentioned_other = False
        for part in components:
            kind = _component_kind(part)
            if kind == "atall":
                return False
            if kind != "at":
                continue
            target = str(_attr_or_key(part, "qq", "") or _attr_or_key(part, "account", "") or "").strip()
            if not target:
                continue
            if target.lower() == "all":
                return False
            if bot_id and target == bot_id:
                mentioned_bot = True
            else:
                mentioned_other = True
        return mentioned_other and not mentioned_bot

    @staticmethod
    def _append_text_to_waiter_event(target_event: Any, followup_text: str) -> None:
        if target_event is None or not followup_text:
            return
        try:
            current = str(getattr(target_event, "message_str", "") or "").strip()
            combined = f"{current}\n{followup_text}".strip() if current else followup_text
            target_event.message_str = combined
        except Exception:
            combined = followup_text
        message_obj = getattr(target_event, "message_obj", None)
        if message_obj is not None:
            try:
                cur_obj = str(getattr(message_obj, "message_str", "") or "").strip()
                message_obj.message_str = f"{cur_obj}\n{followup_text}".strip() if cur_obj else combined
            except Exception:
                pass
            chain = getattr(message_obj, "message", None)
            if isinstance(chain, list):
                try:
                    from astrbot.core.message.components import Plain
                    chain.append(Plain(f"\n{followup_text}"))
                except Exception:
                    pass
        getter = getattr(target_event, "get_extra", None)
        if callable(getter):
            try:
                from .core_reply import CORE_REPLY_CONTEXT_EXTRA
                core = getter(CORE_REPLY_CONTEXT_EXTRA)
                if isinstance(core, dict):
                    prepared = core.get("prepared")
                    if isinstance(prepared, dict):
                        prev_text = str(prepared.get("text") or "").strip()
                        prepared["text"] = f"{prev_text}\n{followup_text}".strip() if prev_text else combined
                        native = prepared.get("native_input")
                        if native is not None and hasattr(native, "text"):
                            try:
                                prev_native = str(getattr(native, "text", "") or "").strip()
                                setattr(native, "text", f"{prev_native}\n{followup_text}".strip() if prev_native else combined)
                            except Exception:
                                pass
            except Exception:
                pass

    def _find_foldable_group_waiter(
        self,
        umo: str,
        sender_id: str,
        *,
        exclude_event: Any = None,
    ) -> _QueuedWaiter | None:
        waiters = self._group_waiters.get(umo)
        if not waiters:
            return None
        candidate: _QueuedWaiter | None = None
        for waiter in waiters:
            if waiter.event is exclude_event:
                continue
            if (
                waiter.recalled
                or waiter.stale_expired
                or waiter.absorbed_by_leader
                or waiter.superseded_duplicate
                or _event_stopped_or_suppressed(waiter.event)
            ):
                continue
            if waiter.owner_task is not None and waiter.owner_task.done():
                continue
            if waiter.sender_id != sender_id:
                continue
            if waiter.is_media:
                # Never fold plain text ahead of or across the speaker's own queued media turn.
                candidate = None
                continue
            candidate = waiter
        return candidate

    def has_unstarted_group_waiter(self, event: Any) -> bool:
        """Return True when this event's speaker already has a foldable unstarted group waiter."""
        if self._closed or event is None:
            return False
        umo = event_umo(event)
        sender_id = event_sender_id(event)
        if not umo or not sender_id or event_media_kinds(event):
            return False
        return self._find_foldable_group_waiter(umo, sender_id, exclude_event=event) is not None

    def fold_same_speaker_group_followup(
        self,
        event: Any,
        *,
        text: str | None = None,
        event_ref: str = "",
        bot_account_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Fold a same-speaker plain-text follow-up into their unstarted queued group waiter."""
        if self._closed or event is None:
            return None
        umo = event_umo(event)
        sender_id = event_sender_id(event)
        if not umo or not sender_id:
            return None
        if event_media_kinds(event):
            return None
        if self._event_mentions_other_only(event, bot_account_id=bot_account_id):
            return None
        target = self._find_foldable_group_waiter(umo, sender_id, exclude_event=event)
        if target is None:
            return None
        followup_text = (text if isinstance(text, str) else _event_plain_text(event)).strip()
        if not followup_text:
            return None
        existing_lines = [line.strip() for line in target.text.splitlines() if line.strip()]
        if followup_text not in existing_lines:
            target.text = f"{target.text}\n{followup_text}".strip() if target.text else followup_text
            target.folded_texts.append(followup_text)
            self._append_text_to_waiter_event(target.event, followup_text)
        mid = _event_message_id(event)
        if mid and mid != target.message_id and mid not in target.folded_message_ids:
            target.folded_message_ids.append(mid)
        if _event_is_explicit_group_mention(event):
            target.explicit_mention = True
        logger.info(
            "[CompanionV2] 群聊同发言人追发已合并至排队轮次 event_ref=%s target_event_ref=%s folded_count=%d",
            event_ref or "unknown",
            target.event_ref or "unknown",
            len(target.folded_texts),
        )
        return {
            "folded": True,
            "target_event_ref": target.event_ref,
            "target_message_id": target.message_id,
            "folded_count": len(target.folded_texts),
            "combined_text": target.text,
        }

    def _has_live_host_runner_any_sender(
        self,
        umo: str,
        *,
        exclude_event: Any = None,
    ) -> bool:
        runner = self._resolve_host_runner(umo)
        return runner_is_live(runner, exclude_event=exclude_event)

    def _live_host_runner_sender(
        self,
        umo: str,
        *,
        exclude_event: Any = None,
    ) -> str:
        runner = self._resolve_host_runner(umo)
        if not runner_is_live(runner, exclude_event=exclude_event):
            return ""
        return event_sender_id(_runner_event(runner))

    def has_active_group_turn(self, event: Any) -> bool:
        """Whether any speaker currently holds an active turn on this group ``umo``."""
        if self._closed or event is None:
            return False
        umo = event_umo(event)
        if not umo:
            return False
        turns = self._group_active_turns(
            umo,
            event=event,
            current_task=self._current_task(),
        )
        return bool(turns) or self._has_live_host_runner_any_sender(
            umo,
            exclude_event=event,
        )

    @staticmethod
    def _other_active_turns(
        state: _KeyState | None,
        *,
        event: Any,
        current_task: asyncio.Task[Any] | None,
    ) -> list[_ActiveTurn]:
        if state is None or not state.active_turns:
            return []
        return [
            turn
            for turn in state.active_turns
            if not turn.finished
            and turn.event is not event
            and (current_task is None or turn.owner_task is not current_task)
        ]

    def _has_live_host_runner(
        self,
        umo: str,
        sender_id: str,
        *,
        exclude_event: Any = None,
    ) -> bool:
        runner = self._resolve_host_runner(umo)
        return runner_can_capture_followup(
            runner,
            sender_id,
            exclude_event=exclude_event,
        )

    def _has_interrupted_private_turn(self, umo, sender_id, event, other_turns) -> bool:
        if any(_private_output_interrupted(turn.event) for turn in other_turns):
            return True
        runner = self._resolve_host_runner(umo)
        return runner_can_capture_followup(runner, sender_id, exclude_event=event) and (
            _private_output_interrupted(_runner_event(runner))
        )

    def has_active_turn(self, event: Any) -> bool:
        """Whether another core turn is currently active for this ``(umo, sender_id)``."""
        if self._closed:
            return False
        umo = event_umo(event)
        sender_id = event_sender_id(event)
        if not umo or not sender_id:
            return False
        key = (umo, sender_id)
        state = self._keys.get(key)
        self._prune_finished(key, state)
        state = self._keys.get(key)
        other_turns = self._other_active_turns(
            state,
            event=event,
            current_task=self._current_task(),
        )
        return bool(other_turns) or self._has_live_host_runner(
            umo,
            sender_id,
            exclude_event=event,
        )

    def has_pending_media_barrier(
        self,
        event: Any,
        *,
        owner_event: Any = None,
    ) -> bool:
        """Whether a queued waiter or unstarted media turn sits ahead of ``event``."""
        if self._closed:
            return False
        umo = event_umo(event)
        sender_id = event_sender_id(event)
        if not umo or not sender_id:
            return False
        key = (umo, sender_id)
        if self._group_waiters.get(umo):
            return True
        state = self._keys.get(key)
        self._prune_finished(key, state)
        state = self._keys.get(key)
        if state is None:
            return False
        if state.waiters:
            return True
        current_task = self._current_task()
        return any(
            turn.is_media
            and not turn.started
            and not turn.finished
            and turn.event is not owner_event
            for turn in self._other_active_turns(
                state,
                event=event,
                current_task=current_task,
            )
        )

    def _register_active_turn(
        self,
        key: tuple[str, str],
        event: Any,
        owner_task: asyncio.Task[Any] | None,
        *,
        is_media: bool,
        on_turn_done: Callable[[Any, asyncio.Task[Any]], Any] | None = None,
    ) -> _ActiveTurn:
        state = self._get_or_create_state(key)
        turn = _ActiveTurn(
            key=key,
            event=event,
            owner_task=owner_task,
            is_media=is_media,
            on_turn_done=on_turn_done,
        )
        state.active_turns.append(turn)
        if owner_task is not None:
            def _on_task_done(done_task: asyncio.Task[Any]) -> None:
                self._complete_turn(turn)
                callback = turn.on_turn_done
                if callable(callback):
                    try:
                        callback(event, done_task)
                    except Exception:
                        logger.warning(
                            "[CompanionV2] 核心轮次收尾回调异常",
                            exc_info=True,
                        )

            turn._done_callback = _on_task_done
            owner_task.add_done_callback(_on_task_done)
        return turn

    def _complete_turn(self, turn: _ActiveTurn) -> bool:
        if turn.finished:
            return False
        turn.finished = True
        turn.started = True
        state = self._keys.get(turn.key)
        if state is not None:
            try:
                state.active_turns.remove(turn)
            except ValueError:
                pass
            self._notify(state)
            self._notify_group(turn.key[0])
            self._maybe_drop_state(turn.key)
        else:
            self._notify_group(turn.key[0])
        return True

    def _host_holds_exclusive_session_lock(
        self,
        umo: str,
        *,
        exclude_event: Any = None,
    ) -> bool:
        """Return True when the host holds an exclusive per-UMO execution lock.

        Releasing group waiters early via ``mark_heavy_turn`` while AstrBot's
        ``AgentSession._execution_lock`` is held cannot run them concurrently;
        it only leaks waiters out of ``_group_waiters`` into the blind FIFO
        session lock, losing folding, multi-target batching, and staleness TTL.
        """
        agent = getattr(self._host_context, "agent", None)
        runtimes = getattr(agent, "_runtimes", None)
        runtime = runtimes.get("astrbot") if isinstance(runtimes, Mapping) else None
        active_turn_fn = getattr(runtime, "active_turn", None)
        if callable(active_turn_fn):
            try:
                turn = active_turn_fn(umo)
            except Exception:
                turn = None
            if turn is not None:
                turn_event = getattr(getattr(turn, "input", None), "event", None)
                if turn_event is None or turn_event is not exclude_event:
                    session = getattr(turn, "session", None)
                    if bool(getattr(session, "supports_concurrent_light_lane", False)):
                        return False
                    exec_lock = getattr(session, "_execution_lock", None)
                    locked_fn = getattr(exec_lock, "locked", None)
                    if callable(locked_fn):
                        try:
                            if locked_fn():
                                return True
                        except Exception:
                            pass
                    runner = getattr(session, "_runner", None)
                    if runner_is_live(runner, exclude_event=exclude_event):
                        return True
        runner = self._resolve_host_runner(umo)
        if runner_is_live(runner, exclude_event=exclude_event):
            if not bool(getattr(runner, "supports_concurrent_light_lane", False)):
                return True
        return False

    def _is_live_host_runner_heavy(
        self,
        umo: str,
        other_speaker_turns: list[_ActiveTurn],
        *,
        exclude_event: Any = None,
    ) -> bool:
        """Return True when the live host runner on ``umo`` is executing a marked heavy job
        AND the host does not hold an exclusive per-UMO session lock."""
        if self._host_holds_exclusive_session_lock(umo, exclude_event=exclude_event):
            return False
        runner = self._resolve_host_runner(umo)
        if not runner_is_live(runner, exclude_event=exclude_event):
            return False
        runner_event = _runner_event(runner)
        if runner_event is not None:
            getter = getattr(runner_event, "get_extra", None)
            if callable(getter):
                try:
                    if getter(HEAVY_TURN_EXTRA):
                        return True
                except Exception:
                    pass
            if any(t.is_heavy and t.event is runner_event for t in other_speaker_turns):
                return True
        host_sender = event_sender_id(runner_event)
        if host_sender:
            sender_turns = [t for t in other_speaker_turns if t.key[1] == host_sender]
            if sender_turns and all(t.is_heavy for t in sender_turns):
                return True
        return False

    def mark_heavy_turn(self, event: Any, *, reason: str = "image_gen") -> bool:
        """Promote an active turn to the heavy media lane.

        When the host holds an exclusive per-UMO session lock, waiters remain in
        ``_group_waiters`` so folding and multi-target batching stay intact.
        """
        if self._closed or event is None:
            return False
        setter = getattr(event, "set_extra", None)
        if callable(setter):
            try:
                setter(HEAVY_TURN_EXTRA, {"heavy": True, "reason": str(reason or "heavy")})
            except Exception:
                pass
        umo = event_umo(event)
        sender_id = event_sender_id(event)
        current_task = self._current_task()
        candidate_keys: list[tuple[str, str]] = []
        if umo and sender_id and (umo, sender_id) in self._keys:
            candidate_keys.append((umo, sender_id))
        else:
            candidate_keys.extend(tuple(self._keys))

        marked = False
        exclusive_locked = bool(umo) and self._host_holds_exclusive_session_lock(umo)
        for key in candidate_keys:
            state = self._keys.get(key)
            if state is None:
                continue
            key_changed = False
            for turn in state.active_turns:
                if turn.finished:
                    continue
                if turn.event is event or (
                    current_task is not None and turn.owner_task is current_task
                ):
                    if not turn.is_heavy:
                        turn.is_heavy = True
                        turn.heavy_reason = str(reason or "heavy")
                        turn.started = True
                        key_changed = True
                    marked = True
            if key_changed:
                self._notify(state)
                if not exclusive_locked:
                    self._notify_group(key[0])
        if marked and umo:
            if exclusive_locked:
                logger.info(
                    "[CompanionV2] 群聊轮次进入重任务通道，宿主会话锁互斥保留隔离队列合并 umo=%s reason=%s",
                    umo,
                    reason or "heavy",
                )
            else:
                logger.info(
                    "[CompanionV2] 群聊轮次进入重任务通道，释放其他群成员轻回复队列 umo=%s reason=%s",
                    umo,
                    reason or "heavy",
                )
        return marked

    def mark_agent_begin(self, event: Any) -> bool:
        """Mark an active turn as having entered AstrBot's agent runner.

        ``on_agent_begin`` fires after ``InternalAgentSubStage`` has acquired
        ``session_lock`` and registered the active runner, so queued plain-text
        follow-ups behind a media turn can safely release without overtaking it.
        """
        if self._closed or event is None:
            return False
        umo = event_umo(event)
        sender_id = event_sender_id(event)
        current_task = self._current_task()
        candidate_keys: list[tuple[str, str]] = []
        if umo and sender_id and (umo, sender_id) in self._keys:
            candidate_keys.append((umo, sender_id))
        else:
            candidate_keys.extend(tuple(self._keys))

        marked = False
        for key in candidate_keys:
            state = self._keys.get(key)
            if state is None:
                continue
            key_changed = False
            for turn in state.active_turns:
                if turn.finished or turn.started:
                    continue
                if turn.event is event or (
                    current_task is not None and turn.owner_task is current_task
                ):
                    turn.started = True
                    key_changed = True
                    marked = True
            if key_changed:
                self._notify(state)
                self._notify_group(key[0])
        return marked

    def finish_turn(self, event: Any) -> bool:
        """Explicitly release an active turn slot once the core turn ends."""
        if event is None:
            return False
        removed = False
        for key in tuple(self._keys):
            state = self._keys.get(key)
            if state is None:
                continue
            for turn in tuple(state.active_turns):
                if turn.event is event:
                    if (
                        not callable(turn.on_turn_done)
                        and turn.owner_task is not None
                        and turn._done_callback is not None
                    ):
                        try:
                            turn.owner_task.remove_done_callback(turn._done_callback)
                        except Exception:
                            pass
                    if self._complete_turn(turn):
                        removed = True
        return removed

    @staticmethod
    def _scope_matches_waiter(scope_or_key: Any, umo: str, event: Any) -> bool:
        if not scope_or_key:
            return False
        if isinstance(scope_or_key, str):
            raw = scope_or_key.strip()
            if not raw:
                return False
            if umo and raw == umo:
                return True
            parts = raw.split("|")
            if len(parts) == 6:
                _inst, _plat, _bot, _acct, kind_val, native_scope = parts
                if umo and native_scope and (
                    umo.endswith(f":{native_scope}") or f":{native_scope}" in umo
                ):
                    if kind_val == "group" and "GroupMessage" in umo:
                        return True
                    if kind_val == "private" and "FriendMessage" in umo:
                        return True
                    if "GroupMessage" not in umo and "FriendMessage" not in umo:
                        return True
        else:
            native_scope = str(getattr(scope_or_key, "native_scope_id", "") or "").strip()
            kind = getattr(scope_or_key, "kind", None)
            kind_val = str(getattr(kind, "value", kind) or "").strip()
            if umo and native_scope and umo.endswith(f":{native_scope}"):
                if kind_val == "group" and "GroupMessage" in umo:
                    return True
                if kind_val == "private" and "FriendMessage" in umo:
                    return True
                if not kind_val:
                    return True
        try:
            from .core_reply import CORE_REPLY_CONTEXT_EXTRA, core_reply_recall_scope_key

            target_key = core_reply_recall_scope_key(scope_or_key)
            getter = getattr(event, "get_extra", None)
            core = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
            prepared = core.get("prepared") if isinstance(core, Mapping) else None
            if target_key and isinstance(prepared, Mapping):
                ctx = prepared.get("context")
                ev_key = (
                    core_reply_recall_scope_key(getattr(ctx, "scope", None))
                    or core_reply_recall_scope_key(prepared.get("scope_key"))
                )
                if ev_key and ev_key == target_key:
                    return True
        except Exception:
            pass
        return False

    def evict_recalled_message(self, scope_or_key: Any, message_id: Any) -> int:
        """Evict recalled queued waiters from the guard inbox and mark recalled batch slots."""
        if self._closed or message_id is None or isinstance(message_id, bool):
            return 0
        normalized_mid = str(message_id).strip()
        if not normalized_mid or normalized_mid == "0":
            return 0

        evicted = 0
        # 1. Evict from unified group inbox waiters.
        for umo in tuple(self._group_waiters):
            waiters = self._group_waiters.get(umo)
            if not waiters:
                continue
            removed_any = False
            for waiter in tuple(waiters):
                w_mid = waiter.message_id or _event_message_id(waiter.event)
                if w_mid != normalized_mid:
                    continue
                if not self._scope_matches_waiter(scope_or_key, umo, waiter.event):
                    continue
                waiter.recalled = True
                try:
                    waiters.remove(waiter)
                except ValueError:
                    pass
                removed_any = True
                evicted += 1
            if removed_any:
                self._notify_group(umo)
                self._maybe_drop_group_state(umo)

        # 2. Evict from per-sender private waiters.
        for key in tuple(self._keys):
            state = self._keys.get(key)
            if state is None:
                continue
            removed_any = False
            for waiter in tuple(state.waiters):
                w_mid = waiter.message_id or _event_message_id(waiter.event)
                if w_mid != normalized_mid:
                    continue
                if not self._scope_matches_waiter(scope_or_key, key[0], waiter.event):
                    continue
                waiter.recalled = True
                try:
                    state.waiters.remove(waiter)
                except ValueError:
                    pass
                removed_any = True
                evicted += 1
            if removed_any:
                self._notify(state)
                self._maybe_drop_state(key)

            # 3. Also mark recalled slots inside an active multi-target batch turn.
            for turn in tuple(state.active_turns):
                getter = getattr(turn.event, "get_extra", None)
                bundle = getter(GROUP_MULTITARGET_EXTRA) if callable(getter) else None
                if not isinstance(bundle, Mapping):
                    continue
                if not self._scope_matches_waiter(scope_or_key, key[0], turn.event):
                    continue
                for slot in bundle.get("slots") or ():
                    if not isinstance(slot, dict):
                        continue
                    slot_mids = tuple(slot.get("message_ids") or ())
                    if normalized_mid == slot.get("quote_msg_id") or normalized_mid in slot_mids:
                        if not slot.get("recalled"):
                            slot["recalled"] = True
                            evicted += 1
        return evicted

    def _newer_group_messages_since(self, umo: str, waiter: _QueuedWaiter) -> int:
        """Count newer group messages observed since *waiter* entered the inbox."""
        newer = 0
        if waiter.inbound_scroll_key and waiter.inbound_seq > 0:
            try:
                from .core_reply_outbound import group_scroll_distance_tracker
                newer = max(
                    newer,
                    group_scroll_distance_tracker().distance_since(
                        waiter.inbound_scroll_key,
                        waiter.inbound_seq,
                    ),
                )
            except Exception:
                pass
        if waiter.guard_arrival_seq > 0:
            current_seq = self._group_arrival_seq.get(umo, 0)
            newer = max(newer, max(0, current_seq - waiter.guard_arrival_seq))
        return newer

    def _is_passive_waiter_stale(
        self,
        umo: str,
        waiter: _QueuedWaiter,
        now: float,
    ) -> tuple[bool, float, int]:
        """Whether a non-@ passive/bare-image waiter exceeded staleness TTL + message drift."""
        age = max(0.0, float(now) - float(waiter.enqueued_at))
        if waiter.explicit_mention or self._passive_staleness_ttl_seconds <= 0:
            return False, age, 0
        if age < self._passive_staleness_ttl_seconds:
            return False, age, 0
        newer = self._newer_group_messages_since(umo, waiter)
        if newer < self._passive_staleness_min_newer_messages:
            return False, age, newer
        return True, age, newer

    def _prune_stale_passive_waiters(
        self,
        umo: str,
        waiters: deque[_QueuedWaiter],
        *,
        now: float,
        exclude: _QueuedWaiter | None = None,
    ) -> int:
        """Mark and remove stale passive waiters so they never head-of-line block fresh turns."""
        expired = 0
        for cand in list(waiters):
            if cand is exclude:
                continue
            if (
                cand.recalled
                or cand.stale_expired
                or cand.absorbed_by_leader
                or cand.superseded_duplicate
                or _event_stopped_or_suppressed(cand.event)
            ):
                continue
            if cand.owner_task is not None and cand.owner_task.done():
                continue
            stale, _age, _newer = self._is_passive_waiter_stale(umo, cand, now)
            if not stale:
                continue
            cand.stale_expired = True
            _suppress_expired_waiter_event(cand.event)
            try:
                waiters.remove(cand)
            except ValueError:
                pass
            expired += 1
        if expired:
            self._notify_group(umo)
        return expired

    def _find_non_media_batch_leader(
        self,
        umo: str,
        waiters: deque[_QueuedWaiter],
        *,
        now: float,
    ) -> tuple[_QueuedWaiter | None, int]:
        """Return ``(oldest_eligible_non_media_waiter, distinct_batchable_speaker_count)``.

        Preserves strict same-speaker order behind any queued media waiter of that
        same speaker, while allowing other speakers' non-media text to bypass a
        waiting ``is_media`` waiter.
        """
        blocked_media_speakers: set[str] = set()
        leader: _QueuedWaiter | None = None
        speakers: list[str] = []
        for cand in list(waiters):
            if (
                cand.recalled
                or cand.stale_expired
                or cand.absorbed_by_leader
                or cand.superseded_duplicate
                or _event_stopped_or_suppressed(cand.event)
            ):
                continue
            if cand.owner_task is not None and cand.owner_task.done():
                continue
            stale, _age, _newer = self._is_passive_waiter_stale(umo, cand, now)
            if stale:
                continue
            if cand.is_media:
                blocked_media_speakers.add(cand.sender_id)
                continue
            if cand.sender_id in blocked_media_speakers:
                continue
            if leader is None:
                leader = cand
            if cand.sender_id not in speakers and len(speakers) < GROUP_MULTITARGET_MAX_SPEAKERS:
                speakers.append(cand.sender_id)
        return leader, len(speakers)

    def _should_yield_media_to_non_media_batch(
        self,
        umo: str,
        media_waiter: _QueuedWaiter,
        waiters: deque[_QueuedWaiter],
        *,
        now: float,
    ) -> bool:
        """Yield a waiting media turn once when eligible non-media speakers can drain past it."""
        if not media_waiter.is_media or media_waiter.bypassed_once:
            return False
        leader, speaker_count = self._find_non_media_batch_leader(umo, waiters, now=now)
        if leader is None:
            return False
        if speaker_count >= 2:
            return True
        return (not media_waiter.explicit_mention) and leader.explicit_mention

    def _fold_remaining_same_speaker_waiters(
        self,
        leader: _QueuedWaiter,
        waiters: deque[_QueuedWaiter],
    ) -> int:
        """Fold any trailing same-speaker non-media waiters (deduplicating repeated lines)."""
        if leader.is_media:
            return 0
        folded = 0
        existing_lines = [line.strip() for line in leader.text.splitlines() if line.strip()]
        seen_self = False
        for cand in list(waiters):
            if cand is leader:
                seen_self = True
                continue
            if not seen_self or cand.sender_id != leader.sender_id:
                continue
            if (
                cand.recalled
                or cand.stale_expired
                or cand.absorbed_by_leader
                or cand.superseded_duplicate
                or _event_stopped_or_suppressed(cand.event)
            ):
                continue
            if cand.owner_task is not None and cand.owner_task.done():
                continue
            if cand.is_media:
                break
            cand_text = str(cand.text or "").strip()
            if cand_text and cand_text not in existing_lines:
                existing_lines.append(cand_text)
                leader.text = f"{leader.text}\n{cand_text}".strip() if leader.text else cand_text
                leader.folded_texts.append(cand_text)
                self._append_text_to_waiter_event(leader.event, cand_text)
            if cand.message_id and cand.message_id != leader.message_id and cand.message_id not in leader.folded_message_ids:
                leader.folded_message_ids.append(cand.message_id)
            for fid in cand.folded_message_ids:
                if fid and fid != leader.message_id and fid not in leader.folded_message_ids:
                    leader.folded_message_ids.append(fid)
            if cand.explicit_mention:
                leader.explicit_mention = True
            cand.absorbed_by_leader = True
            try:
                waiters.remove(cand)
            except ValueError:
                pass
            folded += 1
        return folded

    def _drain_group_multitarget_batch(
        self,
        umo: str,
        leader: _QueuedWaiter,
        waiters: deque[_QueuedWaiter],
        *,
        now: float | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Collect up to GROUP_MULTITARGET_MAX_SPEAKERS queued non-media speakers into one turn."""
        if leader.is_media:
            return ()
        current_now = self._clock() if now is None else float(now)
        speaker_order: list[str] = [leader.sender_id]
        by_speaker: dict[str, list[_QueuedWaiter]] = {leader.sender_id: [leader]}
        blocked_media_speakers: set[str] = set()
        absorbed: list[_QueuedWaiter] = []

        for cand in list(waiters):
            if cand is leader:
                continue
            if (
                cand.recalled
                or cand.stale_expired
                or cand.absorbed_by_leader
                or cand.superseded_duplicate
                or _event_stopped_or_suppressed(cand.event)
                or self.superseded_group_reason(cand.event)
            ):
                continue
            if cand.owner_task is not None and cand.owner_task.done():
                continue
            stale, _age, _newer = self._is_passive_waiter_stale(umo, cand, current_now)
            if stale:
                cand.stale_expired = True
                _suppress_expired_waiter_event(cand.event)
                try:
                    waiters.remove(cand)
                except ValueError:
                    pass
                continue
            if cand.is_media:
                # Never merge cross-speaker media/image turns into a multi-target batch;
                # also keep later text from the same speaker behind their own media turn.
                blocked_media_speakers.add(cand.sender_id)
                continue
            if cand.sender_id in blocked_media_speakers:
                continue
            if cand.sender_id not in by_speaker:
                if len(speaker_order) >= GROUP_MULTITARGET_MAX_SPEAKERS:
                    continue
                speaker_order.append(cand.sender_id)
                by_speaker[cand.sender_id] = [cand]
                absorbed.append(cand)
            else:
                by_speaker[cand.sender_id].append(cand)
                absorbed.append(cand)

        if len(speaker_order) < 2:
            return ()

        slots: list[dict[str, Any]] = []
        for idx, spk in enumerate(speaker_order, start=1):
            spk_waiters = by_speaker[spk]
            texts: list[str] = []
            seen_texts: set[str] = set()
            for w in spk_waiters:
                t = str(w.text or "").strip()
                if t and t not in seen_texts:
                    seen_texts.add(t)
                    texts.append(t)
            all_mids = []
            for w in spk_waiters:
                if w.message_id:
                    all_mids.append(w.message_id)
                all_mids.extend(mid for mid in w.folded_message_ids if mid)
            mids = tuple(dict.fromkeys(all_mids))
            quoted_mids = tuple(dict.fromkeys(
                qid for w in spk_waiters for qid in w.quoted_message_ids if qid
            ))
            locators: list[Any] = []
            seen_loc_mids: set[str] = set()
            for w in spk_waiters:
                for loc in w.image_locators:
                    loc_mid = str(getattr(loc, "message_id", "") or "").strip()
                    if loc_mid and loc_mid in seen_loc_mids:
                        continue
                    if loc_mid:
                        seen_loc_mids.add(loc_mid)
                    locators.append(loc)
            gate_ctx: dict[str, Any] = {}
            for w in spk_waiters:
                ctx = _event_slot_gate_context(w.event)
                if ctx.get("laya_turn_bundle") is not None:
                    gate_ctx["laya_turn_bundle"] = ctx["laya_turn_bundle"]
                if ctx.get("laya_decision") is not None:
                    gate_ctx["laya_decision"] = ctx["laya_decision"]
                if ctx.get("voice_reply_policy") is not None:
                    gate_ctx["voice_reply_policy"] = ctx["voice_reply_policy"]
                if ctx.get("voice_explicit_request"):
                    gate_ctx["voice_explicit_request"] = True
                if ctx.get("voice_primary_mention"):
                    gate_ctx["voice_primary_mention"] = True
                if ctx.get("reaction_reply_enabled"):
                    gate_ctx["reaction_reply_enabled"] = True
                elif "reaction_reply_enabled" in ctx and "reaction_reply_enabled" not in gate_ctx:
                    gate_ctx["reaction_reply_enabled"] = False
            quote_msg_id = mids[-1] if mids else ""
            display_name = next((w.display_name for w in spk_waiters if w.display_name), spk)
            quoted_text = next((w.quoted_text for w in spk_waiters if w.quoted_text), "")
            slot_text = "\n".join(texts).strip()
            slot_delay_notice = ""
            slot_waited_seconds = 0.0
            if self._delayed_mention_age_notice_seconds > 0 and any(w.explicit_mention for w in spk_waiters):
                earliest_enqueued = min(
                    (w.enqueued_at for w in spk_waiters if w.enqueued_at > 0.0),
                    default=0.0,
                )
                if earliest_enqueued > 0.0:
                    slot_waited_seconds = max(0.0, current_now - earliest_enqueued)
                    if slot_waited_seconds >= self._delayed_mention_age_notice_seconds:
                        _mins, slot_delay_notice = _format_delay_age_notice(slot_waited_seconds)
                        slot_text = _prepend_delay_notice_to_text(slot_text, slot_delay_notice)
            slot_entry: dict[str, Any] = {
                "slot": str(idx),
                "sender_id": spk,
                "display_name": display_name,
                "quote_msg_id": quote_msg_id,
                "message_ids": mids,
                "quoted_message_ids": quoted_mids,
                "image_locators": tuple(locators),
                "text": slot_text,
                "quoted_text": quoted_text,
                "event_ref": spk_waiters[0].event_ref,
                "recalled": False,
            }
            if slot_delay_notice:
                slot_entry["delay_notice"] = slot_delay_notice
                slot_entry["waited_seconds"] = round(slot_waited_seconds, 1)
            if gate_ctx:
                slot_entry.update(gate_ctx)
            slots.append(slot_entry)

        for cand in absorbed:
            cand.absorbed_by_leader = True
            try:
                waiters.remove(cand)
            except ValueError:
                pass

        slots_tuple = tuple(slots)
        bundle = {
            "slots": slots_tuple,
            "slot_map": {item["slot"]: item for item in slots_tuple},
            "speaker_count": len(slots_tuple),
        }
        setter = getattr(leader.event, "set_extra", None)
        if callable(setter):
            try:
                setter(GROUP_MULTITARGET_EXTRA, bundle)
            except Exception:
                pass
        return slots_tuple

    async def _enter_group(
        self,
        event: Any,
        *,
        umo: str,
        sender_id: str,
        media_kinds: tuple[str, ...],
        is_media: bool,
        current_task: asyncio.Task[Any] | None,
        event_ref: str,
        on_turn_done: Callable[[Any, asyncio.Task[Any]], Any] | None,
        defer_text_behind_active: bool,
    ) -> dict[str, Any]:
        """Group-scoped cross-speaker isolation and multi-target inbox inside this guard."""
        key = (umo, sender_id)
        superseded = self.superseded_group_reason(event)
        if superseded:
            logger.info(
                "[CompanionV2] 群聊迟到被动消息已被后续轮次覆盖，静默跳过 event_ref=%s reason=%s",
                event_ref or "unknown",
                superseded,
            )
            return {
                "waited": False,
                "waited_ms": 0,
                "reason": superseded,
                "media_kinds": media_kinds,
                "had_active_turn": True,
                "multitarget_slots": (),
            }
        serialize_behind_active = is_media or bool(defer_text_behind_active)
        image_fingerprints = extract_event_image_fingerprints(event) if is_media else ()

        # An explicit @ or a new question is a new turn, even with the same quoted photo.
        caption = _event_plain_text(event)
        if image_fingerprints and not _event_is_explicit_group_address(event, mention_only=True):
            dup_fp = self.find_recent_duplicate_image_ref(umo, sender_id, image_fingerprints, caption=caption)
            if dup_fp is not None:
                logger.info(
                    "[CompanionV2] 群聊同发言人短窗重复参考图去重跳过 event_ref=%s sha256=%s",
                    event_ref or "unknown",
                    dup_fp[:12],
                )
                return {
                    "waited": False,
                    "waited_ms": 0,
                    "reason": "duplicate_image_ref",
                    "duplicate_image_sha256": dup_fp,
                    "media_kinds": media_kinds,
                    "had_active_turn": True,
                    "multitarget_slots": (),
                }

        other_group_turns = self._group_active_turns(umo, event=event, current_task=current_task)
        host_live_any = self._has_live_host_runner_any_sender(umo, exclude_event=event)
        host_sender = self._live_host_runner_sender(umo, exclude_event=event) if host_live_any else ""
        same_sender_turns = [t for t in other_group_turns if t.key[1] == sender_id]
        other_speaker_turns = [t for t in other_group_turns if t.key[1] != sender_id]
        other_speaker_host = bool(host_live_any and (not host_sender or host_sender != sender_id))
        host_exclusive_lock = self._host_holds_exclusive_session_lock(umo, exclude_event=event)
        blocking_other_turns = (
            other_speaker_turns
            if host_exclusive_lock
            else [t for t in other_speaker_turns if not t.is_heavy]
        )
        other_speaker_host_heavy = other_speaker_host and self._is_live_host_runner_heavy(
            umo, other_speaker_turns, exclude_event=event,
        )
        blocking_other_host = other_speaker_host and not other_speaker_host_heavy

        group_waiters = self._group_waiters.get(umo)
        if group_waiters:
            for stale in tuple(group_waiters):
                if (
                    stale.recalled
                    or stale.stale_expired
                    or stale.absorbed_by_leader
                    or (stale.owner_task is not None and stale.owner_task.done())
                ):
                    try:
                        group_waiters.remove(stale)
                    except ValueError:
                        pass
            self._maybe_drop_group_state(umo)
            group_waiters = self._group_waiters.get(umo)

        arrival_seq = self._group_arrival_seq.get(umo, 0) + 1
        self._group_arrival_seq[umo] = arrival_seq
        if group_waiters:
            # New inbound traffic in this group may trip message-drift staleness on
            # already-queued passive waiters; wake them so expired ones drop promptly.
            self._prune_stale_passive_waiters(umo, group_waiters, now=self._clock())
            self._maybe_drop_group_state(umo)
            group_waiters = self._group_waiters.get(umo)

        has_group_queued = bool(group_waiters)
        has_unstarted_same_media = any(
            turn.is_media and not turn.started and not turn.finished
            for turn in same_sender_turns
        )

        if serialize_behind_active:
            should_wait = has_group_queued or bool(other_group_turns) or host_live_any
        else:
            should_wait = (
                has_group_queued
                or bool(blocking_other_turns)
                or blocking_other_host
                or has_unstarted_same_media
            )

        if not should_wait:
            had_active = bool(same_sender_turns) or (host_live_any and host_sender == sender_id)
            bypassed_heavy = (not serialize_behind_active) and (
                bool(other_speaker_turns) or other_speaker_host_heavy
            )
            if is_media and image_fingerprints:
                self.record_reference_image_sha256(umo, sender_id, image_fingerprints, caption=caption)
            self.record_group_turn(event)
            self._register_active_turn(
                key,
                event,
                current_task,
                is_media=is_media,
                on_turn_done=on_turn_done,
            )
            return {
                "waited": False,
                "waited_ms": 0,
                "reason": "heavy_lane_bypass" if bypassed_heavy else "immediate",
                "media_kinds": media_kinds,
                "had_active_turn": had_active,
                "multitarget_slots": (),
            }

        if not serialize_behind_active and has_group_queued:
            folded = self.fold_same_speaker_group_followup(event, event_ref=event_ref)
            if folded is not None:
                return {
                    "waited": False,
                    "waited_ms": 0,
                    "reason": "folded_into_queued_waiter",
                    "folded_into_event_ref": folded["target_event_ref"],
                    "media_kinds": media_kinds,
                    "had_active_turn": True,
                    "multitarget_slots": (),
                }

        waiters = self._group_waiters.setdefault(umo, deque())
        # 2) If this speaker already has an earlier queued waiter with the same
        #    reference image SHA-256, supersede the stale queued copy so only
        #    the speaker's latest retry runs.
        if is_media and image_fingerprints:
            fp_set = set(image_fingerprints)
            evicted_dup = False
            for prior in list(waiters):
                if (
                    prior.sender_id == sender_id
                    and not prior.recalled
                    and not prior.absorbed_by_leader
                    and not prior.superseded_duplicate
                    and not prior.explicit_mention
                    and prior.text.strip().casefold() == caption.casefold()
                    and fp_set.intersection(prior.image_fingerprints)
                ):
                    prior.superseded_duplicate = True
                    try:
                        waiters.remove(prior)
                    except ValueError:
                        pass
                    evicted_dup = True
            if evicted_dup:
                self._notify_group(umo)
        queued_ahead = len(waiters)
        started_at = self._clock()
        scroll_key, inbound_seq = _event_group_scroll_info(event, umo)
        explicit_mention = _event_is_explicit_group_mention(event)
        self._seq += 1
        waiter = _QueuedWaiter(
            seq=self._seq,
            event=event,
            owner_task=current_task,
            is_media=serialize_behind_active,
            media_kinds=media_kinds,
            sender_id=sender_id,
            message_id=_event_message_id(event),
            display_name=_event_display_name(event, sender_id),
            text=caption,
            event_ref=event_ref,
            quoted_text=_event_quoted_text(event),
            quoted_message_ids=_event_quoted_message_ids(event),
            image_locators=_event_quoted_image_locators(event) if "reply_image" in media_kinds else (),
            channel="group",
            image_fingerprints=image_fingerprints,
            explicit_mention=explicit_mention,
            enqueued_at=started_at,
            inbound_scroll_key=scroll_key,
            inbound_seq=inbound_seq,
            guard_arrival_seq=arrival_seq,
        )
        waiters.append(waiter)
        if is_media:
            logger.info(
                "[CompanionV2] 群聊媒体等待前序轮次结束 event_ref=%s media_kinds=%s "
                "active_turns=%d host_runner=%s queued_ahead=%d",
                event_ref or "unknown",
                ",".join(media_kinds),
                len(other_group_turns),
                host_live_any,
                queued_ahead,
            )
        else:
            logger.info(
                "[CompanionV2] 群聊消息进入跨人隔离队列等待 event_ref=%s "
                "active_turns=%d host_runner=%s queued_ahead=%d",
                event_ref or "unknown",
                len(other_group_turns),
                host_live_any,
                queued_ahead,
            )

        if not serialize_behind_active and self._wait_timeout_seconds >= 60.0:
            light_cap = min(self._wait_timeout_seconds, self._light_group_wait_timeout_seconds)
            probe_step = light_cap
            deadline = started_at + light_cap
            live_hard_deadline = started_at + max(light_cap, self._light_group_live_hard_timeout_seconds)
        else:
            probe_step = self._wait_timeout_seconds
            deadline = started_at + self._wait_timeout_seconds
            live_hard_deadline = started_at + self._max_live_wait_timeout_seconds
        live_extensions = 0
        reason = "serialized"
        stopped = False
        registered = False
        multitarget_slots: tuple[dict[str, Any], ...] = ()
        delay_notice = ""
        stale_newer_messages = 0

        try:
            while True:
                if self._closed:
                    reason = "closed"
                    break
                if waiter.recalled:
                    reason = "recalled"
                    stopped = True
                    break
                if waiter.stale_expired:
                    stale_newer_messages = self._newer_group_messages_since(umo, waiter)
                    reason = "stale_followup_expired"
                    stopped = True
                    break
                if waiter.absorbed_by_leader:
                    reason = "multitarget_batched"
                    stopped = True
                    break
                if waiter.superseded_duplicate:
                    reason = "duplicate_image_ref"
                    stopped = True
                    break
                if _event_stopped_or_suppressed(event):
                    reason = "stopped"
                    stopped = True
                    break
                superseded = self.superseded_group_reason(event)
                if superseded:
                    reason = superseded
                    stopped = True
                    break

                now = self._clock()
                stale_self, _stale_age, stale_newer = self._is_passive_waiter_stale(umo, waiter, now)
                if stale_self:
                    waiter.stale_expired = True
                    stale_newer_messages = stale_newer
                    _suppress_expired_waiter_event(event)
                    reason = "stale_followup_expired"
                    stopped = True
                    break

                # Prune dead/evicted/stale waiters ahead so a cancelled or zombie task never starves the queue.
                while waiters and waiters[0] is not waiter and (
                    waiters[0].recalled
                    or waiters[0].stale_expired
                    or waiters[0].absorbed_by_leader
                    or waiters[0].superseded_duplicate
                    or _event_stopped_or_suppressed(waiters[0].event)
                    or (waiters[0].owner_task is not None and waiters[0].owner_task.done())
                ):
                    waiters.popleft()
                self._prune_stale_passive_waiters(umo, waiters, now=now, exclude=waiter)

                is_head = bool(waiters) and waiters[0] is waiter
                other_group_turns = self._group_active_turns(
                    umo,
                    event=event,
                    current_task=current_task,
                )
                host_live_any = self._has_live_host_runner_any_sender(
                    umo,
                    exclude_event=event,
                )
                media_bypass_eligible = False
                bypassed_media_head: _QueuedWaiter | None = None
                if not is_head and not serialize_behind_active and waiters and waiters[0].is_media:
                    text_leader, batchable_speakers = self._find_non_media_batch_leader(umo, waiters, now=now)
                    if text_leader is waiter:
                        head_media = waiters[0]
                        if (
                            (not head_media.bypassed_once and (
                                batchable_speakers >= 2
                                or (not head_media.explicit_mention and waiter.explicit_mention)
                            ))
                            or (
                                (bool(other_group_turns) or host_live_any)
                                and not self._host_holds_exclusive_session_lock(umo, exclude_event=event)
                            )
                        ):
                            media_bypass_eligible = True
                            bypassed_media_head = head_media

                if is_head or media_bypass_eligible:
                    if serialize_behind_active:
                        if not other_group_turns and not host_live_any:
                            if waiter.yielding_to_batch:
                                waiter.yielding_to_batch = False
                                waiter.bypassed_once = True
                            elif self._should_yield_media_to_non_media_batch(umo, waiter, waiters, now=now):
                                waiter.yielding_to_batch = True
                                self._notify_group(umo)
                                await asyncio.sleep(0)
                                continue
                            reason = "prior_turn_finished"
                            break
                    else:
                        if not other_group_turns and not host_live_any:
                            if bypassed_media_head is not None:
                                bypassed_media_head.bypassed_once = True
                                bypassed_media_head.yielding_to_batch = False
                            multitarget_slots = self._drain_group_multitarget_batch(
                                umo, waiter, waiters, now=now,
                            )
                            reason = (
                                "multitarget_batch"
                                if multitarget_slots
                                else "media_bypass" if bypassed_media_head is not None
                                else "prior_turn_finished"
                            )
                            break
                        # Same-sender text queued behind same-sender media that just began,
                        # or lightweight text whose blocking peer entered the heavy media lane
                        # on a host without an exclusive per-UMO execution lock.
                        other_speaker_turns = [t for t in other_group_turns if t.key[1] != sender_id]
                        host_exclusive_lock = self._host_holds_exclusive_session_lock(umo, exclude_event=event)
                        blocking_other_turns = (
                            other_speaker_turns
                            if host_exclusive_lock
                            else [t for t in other_speaker_turns if not t.is_heavy]
                        )
                        host_sender = (
                            self._live_host_runner_sender(umo, exclude_event=event)
                            if host_live_any
                            else ""
                        )
                        other_speaker_host = bool(
                            host_live_any and (not host_sender or host_sender != sender_id)
                        )
                        other_speaker_host_heavy = other_speaker_host and self._is_live_host_runner_heavy(
                            umo, other_speaker_turns, exclude_event=event,
                        )
                        blocking_other_host = other_speaker_host and not other_speaker_host_heavy
                        same_sender_turns = [t for t in other_group_turns if t.key[1] == sender_id]
                        has_unstarted_media = any(
                            t.is_media and not t.started and not t.finished
                            for t in same_sender_turns
                        )
                        if not blocking_other_turns and not blocking_other_host and not has_unstarted_media:
                            if bypassed_media_head is not None:
                                bypassed_media_head.bypassed_once = True
                            if other_speaker_turns or other_speaker_host_heavy:
                                multitarget_slots = self._drain_group_multitarget_batch(
                                    umo, waiter, waiters, now=now,
                                )
                                reason = (
                                    "multitarget_batch"
                                    if multitarget_slots
                                    else "heavy_lane_bypass"
                                )
                            else:
                                reason = "prior_media_started"
                            break

                remaining = deadline - now
                handoff_progressing = False
                if remaining <= 0:
                    host_progressing = (
                        host_live_any
                        and self._is_host_runner_actively_progressing(
                            umo, exclude_event=event, now=now,
                        )
                    )
                    handoff_progressing = (
                        not host_progressing
                        and self._has_actively_progressing_handoff_turn(other_group_turns)
                    )
                    if (host_progressing or handoff_progressing) and now < live_hard_deadline:
                        live_extensions += 1
                        deadline = min(live_hard_deadline, now + probe_step)
                        remaining = deadline - now
                        if live_extensions == 1:
                            logger.info(
                                "[CompanionV2] 群聊前序宿主轮次仍在活跃运行，继续留在隔离队列保留多目标合并 "
                                "event_ref=%s stage=%s waited_ms=%d",
                                event_ref or "unknown",
                                "host_runner" if host_progressing else "core_handoff",
                                round(max(0.0, now - started_at) * 1000),
                            )
                    elif (
                        not is_head
                        and not other_group_turns
                        and not host_live_any
                        and waiters
                        and waiters[0] is not waiter
                        and now < live_hard_deadline
                    ):
                        # Prior turn just finished; wake the head waiter and allow a brief
                        # grace slice so it can drain multitarget_batch before we time out.
                        self._notify_group(umo)
                        deadline = min(
                            live_hard_deadline,
                            now + max(self._host_poll_interval_seconds * 4, 0.05),
                        )
                        remaining = deadline - now
                    else:
                        reason = "timeout"
                        break

                if (
                    not waiter.explicit_mention
                    and self._passive_staleness_ttl_seconds > 0
                    and self._newer_group_messages_since(umo, waiter) >= self._passive_staleness_min_newer_messages
                ):
                    stale_remaining = (started_at + self._passive_staleness_ttl_seconds) - now
                    if stale_remaining <= 0:
                        continue
                    remaining = min(remaining, stale_remaining)

                if (host_live_any or handoff_progressing) and (is_head or media_bypass_eligible or remaining <= self._host_poll_interval_seconds * 2):
                    step_timeout = min(remaining, self._host_poll_interval_seconds)
                else:
                    step_timeout = remaining

                wake = self._get_group_wake(umo)
                try:
                    await asyncio.wait_for(wake.wait(), timeout=step_timeout)
                except asyncio.TimeoutError:
                    continue

            if not self._closed and not stopped:
                if not multitarget_slots:
                    if not serialize_behind_active:
                        self._fold_remaining_same_speaker_waiters(waiter, waiters)
                    waited_now = max(0.0, self._clock() - started_at)
                    if (
                        waiter.explicit_mention
                        and self._delayed_mention_age_notice_seconds > 0
                        and waited_now >= self._delayed_mention_age_notice_seconds
                    ):
                        delay_notice = _attach_delayed_turn_age_notice(event, waited_now)
                if is_media and image_fingerprints:
                    self.record_reference_image_sha256(umo, sender_id, image_fingerprints, caption=caption)
                self.record_group_turn(event)
                # Always register the released turn (including 180s timeout releases)
                # so subsequent group speakers serialize cleanly instead of colliding
                # concurrently and producing duplicate replies.
                self._register_active_turn(
                    key,
                    event,
                    current_task,
                    is_media=is_media,
                    on_turn_done=on_turn_done,
                )
                registered = True
                if reason == "timeout":
                    # Mark as already started so same-sender follow-ups do not stall
                    # behind an unstarted-media barrier while other speakers remain isolated.
                    self.mark_agent_begin(event)
        finally:
            current_waiters = self._group_waiters.get(umo)
            if current_waiters is not None:
                try:
                    current_waiters.remove(waiter)
                except ValueError:
                    pass
            self._notify_group(umo)
            self._maybe_drop_group_state(umo)

        waited_ms = round(max(0.0, self._clock() - started_at) * 1000)
        if reason == "timeout":
            logger.warning(
                "[CompanionV2] 群聊跨人隔离等待前序轮次超时，安全放行继续处理 "
                "event_ref=%s media_kinds=%s waited_ms=%d",
                event_ref or "unknown",
                ",".join(media_kinds) or "text",
                waited_ms,
            )
        elif reason == "stale_followup_expired":
            logger.info(
                "[CompanionV2] 群聊非@排队消息已过期跳过 event_ref=%s media_kinds=%s waited_ms=%d newer_messages=%d",
                event_ref or "unknown",
                ",".join(media_kinds) or "text",
                waited_ms,
                stale_newer_messages,
            )
        elif reason == "multitarget_batch":
            logger.info(
                "[CompanionV2] 群聊多目标收件箱合并出队 event_ref=%s speakers=%d waited_ms=%d",
                event_ref or "unknown",
                len(multitarget_slots),
                waited_ms,
            )
        elif reason == "multitarget_batched":
            logger.info(
                "[CompanionV2] 群聊消息已并入多目标批次由队首统一回复 event_ref=%s waited_ms=%d",
                event_ref or "unknown",
                waited_ms,
            )
        elif reason == "recalled":
            logger.info(
                "[CompanionV2] 群聊排队消息已撤回，从隔离队列移除 event_ref=%s waited_ms=%d",
                event_ref or "unknown",
                waited_ms,
            )
        elif reason in SUPERSEDED_GROUP_REASONS:
            logger.info(
                "[CompanionV2] 群聊迟到被动消息已被后续轮次覆盖，静默跳过 event_ref=%s reason=%s waited_ms=%d",
                event_ref or "unknown",
                reason,
                waited_ms,
            )
        elif registered:
            logger.info(
                "[CompanionV2] 群聊隔离等待结束并进入核心管线 event_ref=%s "
                "reason=%s media_kinds=%s waited_ms=%d",
                event_ref or "unknown",
                reason,
                ",".join(media_kinds) or "text",
                waited_ms,
            )

        current_state = self._keys.get(key)
        other_after = self._other_active_turns(
            current_state,
            event=event,
            current_task=current_task,
        )
        had_active_after = bool(other_after) or self._has_live_host_runner(
            umo,
            sender_id,
            exclude_event=event,
        )
        outcome: dict[str, Any] = {
            "waited": True,
            "waited_ms": waited_ms,
            "reason": reason,
            "media_kinds": media_kinds,
            "had_active_turn": had_active_after,
            "multitarget_slots": multitarget_slots,
        }
        if delay_notice:
            outcome["delay_notice"] = delay_notice
        return outcome

    async def enter(
        self,
        event: Any,
        *,
        event_ref: str = "",
        channel: str = "",
        on_turn_done: Callable[[Any, asyncio.Task[Any]], Any] | None = None,
        defer_text_behind_active: bool = False,
    ) -> dict[str, Any]:
        """Serialize media follow-ups, isolate group speakers, and keep arrival order."""
        if self._closed:
            return {
                "waited": False,
                "waited_ms": 0,
                "reason": "closed",
                "media_kinds": (),
                "had_active_turn": False,
                "multitarget_slots": (),
            }
        umo = event_umo(event)
        sender_id = event_sender_id(event)
        media_kinds = event_media_kinds(event)
        is_media = (
            is_blocking_group_media(event, media_kinds)
            if channel == "group"
            else bool(media_kinds)
        )
        if not umo or not sender_id:
            return {
                "waited": False,
                "waited_ms": 0,
                "reason": "unkeyed",
                "media_kinds": media_kinds,
                "had_active_turn": False,
                "multitarget_slots": (),
            }

        current_task = self._current_task()
        if channel == "group":
            return await self._enter_group(
                event,
                umo=umo,
                sender_id=sender_id,
                media_kinds=media_kinds,
                is_media=is_media,
                current_task=current_task,
                event_ref=event_ref,
                on_turn_done=on_turn_done,
                defer_text_behind_active=defer_text_behind_active,
            )

        key = (umo, sender_id)
        self._prune_finished(key, self._keys.get(key))
        state = self._keys.get(key)
        other_turns = self._other_active_turns(state, event=event, current_task=current_task)
        protect_delivery = channel == "private" and self._has_interrupted_private_turn(
            umo, sender_id, event, other_turns,
        )
        serialize_behind_active = is_media or bool(defer_text_behind_active) or protect_delivery
        host_live = self._has_live_host_runner(umo, sender_id, exclude_event=event)
        if self._host_serializes_media() and not (defer_text_behind_active or protect_delivery):
            self._attach_done_callback(event, current_task, on_turn_done)
            return {
                "waited": False,
                "waited_ms": 0,
                "reason": "host_serialized",
                "media_kinds": media_kinds,
                "had_active_turn": host_live,
            }

        has_queued = bool(state is not None and state.waiters)
        has_unstarted_media = any(
            turn.is_media and not turn.started and not turn.finished
            for turn in other_turns
        )
        should_wait = (
            (has_queued or bool(other_turns) or host_live)
            if serialize_behind_active
            else (has_queued or has_unstarted_media)
        )

        if not should_wait:
            had_active = bool(other_turns) or host_live
            self._register_active_turn(
                key,
                event,
                current_task,
                is_media=is_media,
                on_turn_done=on_turn_done,
            )
            return {
                "waited": False,
                "waited_ms": 0,
                "reason": "immediate",
                "media_kinds": media_kinds,
                "had_active_turn": had_active,
            }

        state = self._get_or_create_state(key)
        queued_ahead = len(state.waiters)
        self._seq += 1
        waiter = _QueuedWaiter(
            seq=self._seq,
            event=event,
            owner_task=current_task,
            is_media=serialize_behind_active,
            media_kinds=media_kinds,
            sender_id=sender_id,
            message_id=_event_message_id(event),
            event_ref=event_ref,
            channel=channel,
        )
        state.waiters.append(waiter)
        if protect_delivery:
            logger.info(
                "[CompanionV2] 前一轮的私聊分段发送已被打断，追发将独立进入核心管线 event_ref=%s",
                event_ref or "unknown",
            )
        elif is_media:
            logger.info(
                "[CompanionV2] 媒体追发等待前序核心回复结束 event_ref=%s channel=%s "
                "media_kinds=%s active_turns=%d host_runner=%s queued_ahead=%d",
                event_ref or "unknown",
                channel or "unknown",
                ",".join(media_kinds),
                len(other_turns),
                host_live,
                queued_ahead,
            )
        else:
            logger.info(
                "[CompanionV2] 追发文本按顺序等待前序媒体轮次启动 event_ref=%s channel=%s "
                "queued_ahead=%d",
                event_ref or "unknown",
                channel or "unknown",
                queued_ahead,
            )

        started_at = self._clock()
        deadline = started_at + self._wait_timeout_seconds
        reason = "serialized"
        stopped = False
        registered = False

        try:
            while True:
                if self._closed:
                    reason = "closed"
                    break
                if waiter.recalled:
                    reason = "recalled"
                    stopped = True
                    break
                if _event_stopped_or_suppressed(event):
                    reason = "stopped"
                    stopped = True
                    break
                self._prune_finished(key, state)
                is_head = bool(state.waiters) and state.waiters[0] is waiter
                other_turns = self._other_active_turns(
                    state,
                    event=event,
                    current_task=current_task,
                )
                host_live = False
                if is_head:
                    if serialize_behind_active:
                        host_live = self._has_live_host_runner(
                            umo,
                            sender_id,
                            exclude_event=event,
                        )
                        if not other_turns and not host_live:
                            reason = "prior_turn_finished"
                            break
                    else:
                        has_unstarted_media = any(
                            turn.is_media and not turn.started and not turn.finished
                            for turn in other_turns
                        )
                        if not has_unstarted_media:
                            reason = "prior_media_started"
                            break

                remaining = deadline - self._clock()
                if remaining <= 0:
                    interrupted_private_turn = protect_delivery and self._has_interrupted_private_turn(
                        umo, sender_id, event, other_turns,
                    )
                    if not interrupted_private_turn:
                        reason = "timeout"
                        break
                    # Releasing into a live interrupted runner would let the host
                    # consume the follow-up while that runner can no longer send it.
                    if reason == "serialized":
                        logger.warning(
                            "[CompanionV2] 私聊分段通道仍在收尾，继续保护追发回复 event_ref=%s waited_ms=%d",
                            event_ref or "unknown",
                            round(max(0.0, self._clock() - started_at) * 1000),
                        )
                        reason = "interrupted_output_wait"
                    remaining = 1.0

                if serialize_behind_active and is_head and not other_turns and host_live:
                    step_timeout = min(remaining, self._host_poll_interval_seconds)
                else:
                    step_timeout = remaining

                wake = state.wake
                try:
                    await asyncio.wait_for(wake.wait(), timeout=step_timeout)
                except asyncio.TimeoutError:
                    continue

            if not self._closed and not stopped:
                if reason == "timeout":
                    # Do not register a timed-out turn into active_turns, so a stalled
                    # prior turn cannot cascade into repeated wait timeouts for later events.
                    self._attach_done_callback(event, current_task, on_turn_done)
                else:
                    self._register_active_turn(
                        key,
                        event,
                        current_task,
                        is_media=is_media,
                        on_turn_done=on_turn_done,
                    )
                    registered = True
        finally:
            try:
                state.waiters.remove(waiter)
            except ValueError:
                pass
            self._notify(state)
            self._maybe_drop_state(key)

        waited_ms = round(max(0.0, self._clock() - started_at) * 1000)
        if reason == "timeout":
            logger.warning(
                "[CompanionV2] 媒体追发等待前序核心回复超时，安全放行继续处理 "
                "event_ref=%s channel=%s media_kinds=%s waited_ms=%d",
                event_ref or "unknown",
                channel or "unknown",
                ",".join(media_kinds) or "text",
                waited_ms,
            )
        elif registered:
            logger.info(
                "[CompanionV2] 追发消息结束等待并进入核心管线 event_ref=%s channel=%s "
                "reason=%s media_kinds=%s waited_ms=%d",
                event_ref or "unknown",
                channel or "unknown",
                reason,
                ",".join(media_kinds) or "text",
                waited_ms,
            )

        current_state = self._keys.get(key)
        other_after = self._other_active_turns(
            current_state,
            event=event,
            current_task=current_task,
        )
        had_active_after = bool(other_after) or self._has_live_host_runner(
            umo,
            sender_id,
            exclude_event=event,
        )
        return {
            "waited": True,
            "waited_ms": waited_ms,
            "reason": reason,
            "media_kinds": media_kinds,
            "had_active_turn": had_active_after,
        }

    async def classify_text_followup(
        self,
        event: Any,
        *,
        active_turn_text: str = "",
        laya_service: Any = None,
        timeout_seconds: float = FOLLOWUP_LAYA_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        """Classify an in-flight plain-text follow-up without blocking media serialization."""
        if self._closed or event is None or event_requires_media_serialization(event):
            return {"status": "skipped", "relation": "supplement", "should_defer": False, "should_ignore_ack": False}
        if not self.has_active_turn(event):
            return {"status": "skipped", "relation": "supplement", "should_defer": False, "should_ignore_ack": False}
        text = str(getattr(event, "message_str", "") or "").strip()
        outcome = await classify_followup_relation(
            text,
            active_turn_text=active_turn_text,
            laya_service=laya_service,
            timeout_seconds=timeout_seconds,
        )
        relation = outcome.get("relation") or "supplement"
        return {
            **outcome,
            "should_defer": outcome.get("status") == "ok" and relation == "new_topic",
            "should_ignore_ack": outcome.get("status") == "ok" and relation == "closing_ack",
        }

    def close(self) -> None:
        """Unblock all waiters immediately during plugin shutdown or reload."""
        self._closed = True
        states = tuple(self._keys.values())
        self._keys.clear()
        for state in states:
            for turn in tuple(state.active_turns):
                turn.finished = True
                turn.started = True
                if turn.owner_task is not None and turn._done_callback is not None:
                    try:
                        turn.owner_task.remove_done_callback(turn._done_callback)
                    except Exception:
                        pass
            state.active_turns.clear()
            state.waiters.clear()
            self._notify(state)
        group_wakes = tuple(self._group_wakes.values())
        self._group_waiters.clear()
        self._group_wakes.clear()
        self._group_arrival_seq.clear()
        self._recent_image_refs.clear()
        self._group_turn_ledgers.clear()
        for wake in group_wakes:
            wake.set()


def mark_active_turn_heavy(event: Any, *, reason: str = "image_gen") -> bool:
    """Mark an in-flight turn as heavy across all active follow-up guards."""
    if event is None:
        return False
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        try:
            setter(HEAVY_TURN_EXTRA, {"heavy": True, "reason": str(reason or "heavy")})
        except Exception:
            pass
    marked = False
    for guard in tuple(_ACTIVE_FOLLOWUP_GUARDS):
        try:
            if guard.mark_heavy_turn(event, reason=reason):
                marked = True
        except Exception:
            pass
    return marked


def group_event_superseded_reason(event: Any) -> str:
    """Return the supersede reason any active follow-up guard reports for ``event``."""
    for guard in tuple(_ACTIVE_FOLLOWUP_GUARDS):
        try:
            reason = guard.superseded_group_reason(event)
        except Exception:
            continue
        if reason:
            return reason
    return ""


def record_followup_quoted_message_ids(event: Any, quoted_ids: Any) -> None:
    """Supplement consumed quoted message IDs across active guards for ``event``."""
    umo = event_umo(event)
    if not umo:
        return
    for guard in tuple(_ACTIVE_FOLLOWUP_GUARDS):
        try:
            guard.record_quoted_message_ids(umo, quoted_ids)
        except Exception:
            pass


def record_followup_quoted_image_hashes(
    event: Any,
    *,
    md5s: Any = (),
    sha256s: Any = (),
) -> None:
    """Record quoted-image MD5 and content SHA-256 fingerprints across active guards."""
    collected: list[str] = []
    for value in (md5s or ()):
        if isinstance(value, str) and value.strip():
            collected.append(_sha256_text(f"md5:{value.strip().lower()}"))
    for value in (sha256s or ()):
        if isinstance(value, str):
            clean = value.strip().lower()
            if len(clean) == 64:
                collected.append(clean)
    fingerprints = tuple(dict.fromkeys(collected))
    if not fingerprints:
        return
    umo, sender_id = event_umo(event), event_sender_id(event)
    for guard in tuple(_ACTIVE_FOLLOWUP_GUARDS):
        try:
            guard.record_reference_image_sha256(umo, sender_id, fingerprints, caption=_event_plain_text(event))
        except Exception:
            pass


def record_followup_quoted_image_md5s(event: Any, md5s: Any) -> None:
    """Record quoted-image MD5 fingerprints resolved after an empty ``Reply.chain``."""
    record_followup_quoted_image_hashes(event, md5s=md5s)


def evict_recalled_followup_waiters(scope_or_key: Any, message_id: Any) -> int:
    """Evict a recalled message from all active follow-up guards."""
    total = 0
    for guard in tuple(_ACTIVE_FOLLOWUP_GUARDS):
        try:
            total += guard.evict_recalled_message(scope_or_key, message_id)
        except Exception:
            pass
    return total


def active_followup_guard_host_contexts() -> tuple[Any, ...]:
    """Return distinct host contexts attached to active follow-up guards."""
    contexts: list[Any] = []
    seen: set[int] = set()
    for guard in tuple(_ACTIVE_FOLLOWUP_GUARDS):
        ctx = getattr(guard, "_host_context", None)
        if ctx is not None and id(ctx) not in seen:
            seen.add(id(ctx))
            contexts.append(ctx)
    return tuple(contexts)
