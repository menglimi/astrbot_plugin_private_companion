"""Per-target private-text debounce with latest-event ownership.

Each eligible event is registered synchronously at intake. The latest event
owns the eventual core reply, so its native event ID and authorization remain
aligned with AstrBot's current event sequence. This module has no SDK calls or
storage writes; the caller decides whether a message is eligible.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
import logging
import os
import time
from typing import Any
from urllib.parse import urlparse

from companion_v2.conversation import debounce_log
from companion_v2.conversation.media.models import MAX_INPUT_IMAGES
from companion_v2.conversation.private_debounce import (
    DEFAULT_IMAGE_HOLD_TTL_MINUTES,
    MAX_MERGED_CHARS,
    Policy,
    has_deferral_or_media_cue,
    merge_texts,
    quiet_seconds,
)
from .core_reply_forwards import (
    describe_forward_debounce_entries,
    describe_forward_debounce_entry,
    format_forward_debounce_combined_text,
)


logger = logging.getLogger(__name__)

_UNSET = object()

DEFAULT_LAYA_UNFINISHED_EXTENSION_SECONDS = 2.5
DEFAULT_LAYA_UNCERTAIN_EXTENSION_SECONDS = 1.2

STICKER_IMAGE_SUBTYPES = frozenset({"1", "2", "3", "4", "7", "8", "9"})
_NON_PURE_IMAGE_KINDS = frozenset({"Face", "Forward", "Node", "Nodes"})

_STICKER_SUMMARY_KEYWORDS = (
    "动画表情",
    "表情包",
    "贴纸",
    "商城表情",
    "超级表情",
    "斗图",
    "热图",
)
_STICKER_SUMMARY_EXACT = frozenset({"[sticker]", "[gif]", "[emoji]", "[mface]"})


def _attachment_kind(part: Any) -> str:
    raw = getattr(part, "type", None)
    kind = getattr(raw, "value", getattr(raw, "name", raw))
    if isinstance(kind, str) and kind:
        return kind
    return type(part).__name__


def _event_has_non_pure_image_parts(event: Any) -> bool:
    parts = getattr(getattr(event, "message_obj", None), "message", None)
    if not isinstance(parts, (list, tuple)):
        return False
    return any(_attachment_kind(part) in _NON_PURE_IMAGE_KINDS for part in parts)


def _is_pure_image_input(text: Any, attachments: tuple[Any, ...] | list[Any], event: Any = None) -> bool:
    if str(text or "").strip():
        return False
    if not attachments:
        return False
    if event is not None and _event_has_non_pure_image_parts(event):
        return False
    return all(_attachment_kind(part) == "Image" for part in attachments)


def is_sticker_image_subtype(value: Any) -> bool:
    """Whether an OneBot/NTQQ image sub_type explicitly identifies a sticker/meme.

    Matches only known QQ sticker/meme sub-types (``1, 2, 3, 4, 7, 8, 9``) so
    ordinary photos (``0``) and NTQQ screenshots/special albums (e.g. ``13``)
    are not misclassified as stickers.
    """
    if value is None or type(value) is bool:
        return False
    text = str(value).strip().lower()
    return text in STICKER_IMAGE_SUBTYPES


_is_nonzero_subtype = is_sticker_image_subtype


def _is_sticker_summary(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    cleaned = value.strip()
    if not cleaned:
        return False
    if cleaned.lower() in _STICKER_SUMMARY_EXACT:
        return True
    return any(keyword in cleaned for keyword in _STICKER_SUMMARY_KEYWORDS)


def _is_animated_image_ref(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    cleaned = value.strip()
    try:
        from .core_reply_perception import _animated_gif_ref
        if _animated_gif_ref(cleaned):
            return True
    except Exception:
        pass
    lowered = cleaned.lower()
    if lowered.startswith("data:image/gif"):
        return True
    if not lowered.startswith(("base64://", "data:")):
        try:
            path_part = urlparse(cleaned).path if "://" in cleaned else cleaned
        except ValueError:
            path_part = cleaned
        if path_part.lower().endswith(".gif"):
            return True
    return False


def _raw_segment_is_sticker_or_animated(segment: Mapping[str, Any]) -> bool:
    seg_type = str(segment.get("type") or "").strip().lower()
    if seg_type == "mface":
        return True
    raw_data = segment.get("data")
    data = raw_data if isinstance(raw_data, Mapping) else segment
    if _is_nonzero_subtype(data.get("sub_type")) or _is_nonzero_subtype(data.get("subType")):
        return True
    for key in ("emoji_id", "emoji_package_id"):
        val = data.get(key)
        if val is not None and type(val) is not bool and str(val).strip() not in {"", "0", "none", "null"}:
            return True
    if _is_sticker_summary(data.get("summary")):
        return True
    for key in ("path", "file", "url", "filename"):
        if _is_animated_image_ref(data.get(key)):
            return True
    return False


def _image_part_is_sticker_or_animated(part: Any, raw_seg: Mapping[str, Any] | None = None) -> bool:
    if raw_seg is not None and _raw_segment_is_sticker_or_animated(raw_seg):
        return True
    if getattr(part, "is_sticker", False) is True or getattr(part, "is_animated", False) is True:
        return True
    if _is_nonzero_subtype(getattr(part, "sub_type", None)) or _is_nonzero_subtype(getattr(part, "subType", None)):
        return True
    for attr in ("emoji_id", "emoji_package_id"):
        val = getattr(part, attr, None)
        if val is not None and type(val) is not bool and str(val).strip() not in {"", "0", "none", "null"}:
            return True
    if _is_sticker_summary(getattr(part, "summary", None)):
        return True
    for attr in ("path", "file", "url"):
        if _is_animated_image_ref(getattr(part, attr, None)):
            return True
    return False


def is_sticker_or_animated_image(event: Any, attachments: tuple[Any, ...] | list[Any]) -> bool:
    """Whether an image-only message represents stickers, memes, or animated GIF/WebP/APNG."""
    raw_message = getattr(getattr(event, "message_obj", None), "raw_message", None)
    if isinstance(raw_message, Mapping):
        raw_sticker = raw_message.get("sticker")
        if raw_sticker is not None and raw_sticker is not False:
            return True
        nested_message = raw_message.get("message")
        if isinstance(nested_message, Mapping):
            nested_sticker = nested_message.get("sticker")
            if nested_sticker is not None and nested_sticker is not False:
                return True
        elif getattr(nested_message, "sticker", None) is not None:
            return True
    if getattr(getattr(raw_message, "message", None), "sticker", None) is not None:
        return True
    if getattr(raw_message, "sticker", None) is not None:
        return True
    image_parts = [part for part in (attachments or ()) if _attachment_kind(part) == "Image"]
    if not image_parts:
        return False
    raw_image_segs: list[Mapping[str, Any]] = []
    if isinstance(raw_message, Mapping):
        raw_chain = raw_message.get("message")
        if isinstance(raw_chain, (list, tuple)):
            raw_image_segs = [
                seg for seg in raw_chain
                if isinstance(seg, Mapping)
                and str(seg.get("type") or "").strip().lower() in {"image", "mface"}
            ]
    if len(raw_image_segs) == len(image_parts):
        return all(
            _image_part_is_sticker_or_animated(part, raw_seg)
            for part, raw_seg in zip(image_parts, raw_image_segs)
        )
    if all(_image_part_is_sticker_or_animated(part) for part in image_parts):
        return True
    return bool(raw_image_segs) and all(_raw_segment_is_sticker_or_animated(seg) for seg in raw_image_segs)


def _extract_message_id(event: Any) -> str | None:
    message_obj = getattr(event, "message_obj", None)
    raw_id = getattr(message_obj, "message_id", None)
    if raw_id is None or not str(raw_id).strip():
        raw_msg = getattr(message_obj, "raw_message", None)
        if isinstance(raw_msg, Mapping):
            for key in ("message_id", "msg_id"):
                candidate = raw_msg.get(key)
                if candidate is not None and str(candidate).strip():
                    raw_id = candidate
                    break
    text = str(raw_id).strip() if raw_id is not None else ""
    if not text or text.casefold() in {"none", "null"}:
        return None
    return text


def _extract_event_scope_key(event: Any) -> tuple[str, str, str] | None:
    platform_id = getattr(getattr(event, "platform_meta", None), "id", None)
    message_obj = getattr(event, "message_obj", None)
    account_id = getattr(message_obj, "self_id", None)
    sender = getattr(message_obj, "sender", None)
    peer_id = getattr(sender, "user_id", None)
    if not (platform_id and account_id and peer_id):
        return None
    return (str(platform_id).strip(), str(account_id).strip(), str(peer_id).strip())


_STEERED_EVENT_EXTRA_KEYS = (
    "_steer_captured",
    "_follow_up_captured",
    "follow_up_capture",
    "_is_steered_follow_up",
    "_steered_follow_up",
    "_follow_up_ticket",
    "_steer_receipt",
)
_STEERED_EVENT_ATTRS = (
    "_steer_captured",
    "_follow_up_captured",
    "follow_up_capture",
    "_is_steered_follow_up",
)


def _extract_event_umo(event: Any) -> str:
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


def _extract_event_sender_id(event: Any) -> str:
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


def is_steered_followup_event(event: Any) -> bool:
    """Whether *event* is already marked as a host-steered follow-up."""
    if event is None:
        return False
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        for key in _STEERED_EVENT_EXTRA_KEYS:
            try:
                if getter(key):
                    return True
            except Exception:
                continue
    for attr in _STEERED_EVENT_ATTRS:
        try:
            if getattr(event, attr, False):
                return True
        except Exception:
            continue
    return False


def _runner_event_of(runner: Any) -> Any:
    if runner is None:
        return None
    direct = getattr(getattr(getattr(runner, "run_context", None), "context", None), "event", None)
    if direct is not None:
        return direct
    turn_event = getattr(getattr(runner, "input", None), "event", None)
    if turn_event is not None:
        return turn_event
    inner = getattr(getattr(runner, "session", None), "_runner", None)
    if inner is not None and inner is not runner:
        return getattr(getattr(getattr(inner, "run_context", None), "context", None), "event", None)
    return None


def _runner_is_stopped_or_done(candidate: Any) -> bool:
    if candidate is None:
        return True
    done_attr = getattr(candidate, "done", None)
    if callable(done_attr):
        try:
            if done_attr():
                return True
        except Exception:
            pass
    elif done_attr is True:
        return True
    aborted_attr = getattr(candidate, "was_aborted", None)
    if callable(aborted_attr):
        try:
            if aborted_attr():
                return True
        except Exception:
            pass
    stop_check = getattr(candidate, "_is_stop_requested", None)
    if callable(stop_check):
        try:
            if stop_check():
                return True
        except Exception:
            pass
    if (
        getattr(candidate, "cancellation_requested", False)
        or getattr(candidate, "_cancel_requested", False)
        or getattr(candidate, "_stop_task", None) is not None
    ):
        return True
    return False


def _event_in_runner_pending_follow_ups(runner: Any, event: Any) -> bool:
    message_id = _extract_message_id(event)
    if not message_id or runner is None:
        return False
    inner = getattr(getattr(runner, "session", None), "_runner", None)
    for candidate in (runner, inner):
        pending = getattr(candidate, "_pending_follow_ups", None) if candidate is not None else None
        if not isinstance(pending, (list, tuple, set)):
            continue
        for ticket in pending:
            ticket_mid = getattr(ticket, "message_id", None)
            if ticket_mid is not None and str(ticket_mid).strip() == message_id:
                return True
    return False


def _host_runner_is_active_for_followup(runner: Any, incoming_event: Any) -> bool:
    """Whether *runner* is a live host runner/turn on the same session for another event."""
    if runner is None or _runner_is_stopped_or_done(runner):
        return False
    inner = getattr(getattr(runner, "session", None), "_runner", None)
    if inner is not None and inner is not runner and _runner_is_stopped_or_done(inner):
        return False
    runner_event = _runner_event_of(runner)
    if runner_event is incoming_event:
        return False
    if runner_event is not None:
        getter = getattr(runner_event, "get_extra", None)
        if callable(getter):
            try:
                if getter("agent_stop_requested") or getter("_companion_v2_soft_barge_in_aborted"):
                    return False
            except Exception:
                pass
        incoming_sender = _extract_event_sender_id(incoming_event)
        active_sender = _extract_event_sender_id(runner_event)
        if incoming_sender and active_sender and incoming_sender != active_sender:
            return False
        return True
    return any(
        hasattr(runner, attr)
        for attr in ("done", "follow_up", "steer", "_pending_follow_ups", "step", "run_context", "input", "session")
    )


def _cleanup_temp_files(paths: tuple[str, ...] | list[str]) -> None:
    for path in paths:
        if not isinstance(path, str) or not path:
            continue
        try:
            os.unlink(path)
        except OSError:
            pass


@dataclass
class HeldImageEntry:
    ticket: int
    event: Any
    text: str
    created_at: Any
    attachments: tuple[Any, ...]
    message_id: str | None = None
    temp_files: tuple[str, ...] = ()
    verified_local_paths: frozenset[str] = frozenset()


@dataclass
class HeldImageSlot:
    key: str
    entries: list[HeldImageEntry] = field(default_factory=list)
    created: float = 0.0
    updated: float = 0.0
    scope_key: tuple[str, str, str] | None = None
    ttl_seconds: float | None = float(DEFAULT_IMAGE_HOLD_TTL_MINUTES * 60)

    @property
    def image_count(self) -> int:
        return sum(
            1
            for entry in self.entries
            for part in entry.attachments
            if _attachment_kind(part) == "Image"
        )


@dataclass
class Pending:
    key: str
    owner: Any
    entries: list[tuple[Any, str, Any]]
    tickets: list[int]
    owner_ticket: int
    created: float
    latest_received: float
    policy: Policy | None = None
    state: str = "collecting"
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    version: int = 0
    wake_logged: bool = False
    followups_logged: int = 0
    force_ready: bool = False
    attachments: list[Any] = field(default_factory=list)
    context: Any = None
    event_ref: str | None = None
    last_judged_text: str | None = None
    semantic_calls: int = 0
    waiting_for_reply_input: bool = False
    semantic_launches: int = 0
    deferral_cue_active: bool = False
    deferral_satisfied: bool = False
    recent_dialogue: tuple[dict[str, str], ...] = ()
    settle_override_seconds: float | None = None
    rollback_count: int = 0
    rollback_source: Any = None
    rollback_payload: Any = None
    prewarm_task: asyncio.Task[Any] | None = None
    prewarm_bundle: Any = None
    parallel_semantic_task: asyncio.Task[Any] | None = None
    parallel_semantic_text: str | None = None
    parallel_semantic_classifier: Any = None
    parallel_semantic_refund: Any = None
    entry_attachments: list[tuple[Any, ...]] = field(default_factory=list)
    entry_is_sticker: list[bool] = field(default_factory=list)
    text_started: float | None = None
    configured: bool = False
    settle_deadline: float | None = None
    _sticker_clamped_deadline: bool = False
    expired_ready: bool = False
    semantic_extended_until: float = 0.0
    onnx_in_flight: bool = False

    @property
    def latest_text(self):
        return self.entries[-1][1] if self.entries else ""

    @property
    def latest_ticket(self):
        return max(self.tickets, default=-1)

    @property
    def is_pure_image_burst(self) -> bool:
        if self.text_started is not None or not self.attachments:
            return False
        if not all(_attachment_kind(part) == "Image" for part in self.attachments):
            return False
        return all(not str(entry[1] or "").strip() for entry in self.entries)

    @property
    def is_pure_sticker_or_animated_burst(self) -> bool:
        return (
            self.is_pure_image_burst
            and bool(self.entry_is_sticker)
            and all(self.entry_is_sticker)
        )


@dataclass(frozen=True)
class Reservation:
    pending: Pending
    ticket: int

    @property
    def key(self):
        return self.pending.key


DEFAULT_RESOLUTION_TIMEOUT_SECONDS = 30.0
MAX_SEMANTIC_JUDGMENTS_PER_TURN = 3
MAX_SEMANTIC_LAUNCHES_PER_TURN = 6


class PrivateDebounce:
    """Shared per-target debounce state for one running plugin instance."""

    def __init__(self, policy=None, *, clock=time.monotonic, log_enabled=True,
                 resolution_timeout=DEFAULT_RESOLUTION_TIMEOUT_SECONDS,
                 semantic=None, laya_semantic=None,
                 active_runners_getter=None, host_context=None):
        self.semantic = semantic
        self.laya_semantic = laya_semantic
        self.policy = policy
        self._clock = clock
        self._log_enabled = log_enabled
        self._resolution_timeout = (float(resolution_timeout)
                                    if resolution_timeout is not None and resolution_timeout > 0 else None)
        self._active_runners_getter = active_runners_getter
        self._host_context = host_context
        self._pending: dict[str, Pending] = {}
        self._held_images: dict[str, HeldImageSlot] = {}
        self._active_prewarm_tasks: set[asyncio.Task[Any]] = set()
        self._active_semantic_tasks: set[asyncio.Task[Any]] = set()
        self._lock = asyncio.Lock()
        self._sequence = 0
        self._closed = False

    def _resolve_active_host_runners(self) -> Mapping[str, Any] | None:
        if callable(self._active_runners_getter):
            try:
                runners = self._active_runners_getter()
            except Exception:
                return None
            return runners if isinstance(runners, Mapping) else None
        try:
            from .astrbot_compat import active_host_runners
            runners = active_host_runners(self._host_context)
        except Exception:
            return None
        return runners if isinstance(runners, Mapping) else None

    def has_active_host_runner(self, event: Any) -> bool:
        """Whether AstrBot already has an active running runner for *event*'s session."""
        if event is None:
            return False
        umo = _extract_event_umo(event)
        if not umo:
            return False
        runners = self._resolve_active_host_runners()
        if runners is None:
            return False
        try:
            runner = runners.get(umo)
        except Exception:
            return False
        if runner is None:
            return False
        if _event_in_runner_pending_follow_ups(runner, event):
            return True
        return _host_runner_is_active_for_followup(runner, event)

    def should_bypass_for_active_runner(
        self,
        event: Any,
        *,
        attachments=(),
        initial_entries=(),
        rollback_count: int = 0,
    ) -> bool:
        """Whether *event* should bypass debounce to avoid dropping/clobbering host steer."""
        if event is None:
            return False
        if is_steered_followup_event(event):
            return True
        if rollback_count > 0 or initial_entries:
            return False
        if attachments:
            return False
        return self.has_active_host_runner(event)

    def _is_live(self, pending):
        return self._pending.get(pending.key) is pending

    def has_active(self, key: str) -> bool:
        """Whether ``key`` currently has a collecting or active debounce burst."""
        pending = self._pending.get(key)
        return pending is not None and pending.state in {"collecting", "active"}

    def has_active_pure_image(self, key: str) -> bool:
        """Whether ``key`` currently has a collecting/active non-sticker pure-image burst."""
        pending = self._pending.get(key)
        return (
            pending is not None
            and pending.state in {"collecting", "active"}
            and pending.is_pure_image_burst
            and not pending.is_pure_sticker_or_animated_burst
        )

    def _prune_expired_held_slot(
        self,
        key: str,
        *,
        ttl_seconds: Any = _UNSET,
    ) -> HeldImageSlot | None:
        """Drop and clean up a held-image slot if it has exceeded its configured TTL."""
        slot = self._held_images.get(key)
        if slot is None:
            return None
        effective_ttl = slot.ttl_seconds if ttl_seconds is _UNSET else ttl_seconds
        if effective_ttl is not None and effective_ttl > 0 and (self._clock() - slot.updated) > effective_ttl:
            self._held_images.pop(key, None)
            removed = slot.image_count
            for entry in slot.entries:
                _cleanup_temp_files(entry.temp_files)
            if self._log_enabled:
                logger.info(
                    "[CompanionV2] 私聊无限图片暂存已过期自动清理 target=%s removed_images=%d ttl_s=%.0f",
                    key, removed, effective_ttl,
                )
            return None
        return slot

    @staticmethod
    def _collect_verified_local_paths(attachments: tuple[Any, ...] | list[Any]) -> frozenset[str]:
        verified: set[str] = set()
        for part in attachments:
            if _attachment_kind(part) != "Image":
                continue
            for attr in ("path", "file", "url"):
                val = getattr(part, attr, None)
                if isinstance(val, str):
                    cleaned = val.strip()
                    if cleaned and not cleaned.startswith(("http://", "https://", "data:", "base64://")) and os.path.isfile(cleaned):
                        verified.add(cleaned)
        return frozenset(verified)

    @staticmethod
    def _surviving_held_attachments(entry: HeldImageEntry) -> tuple[Any, ...]:
        """Drop held images whose previously verified local file has since vanished."""
        if not entry.verified_local_paths:
            return entry.attachments
        surviving: list[Any] = []
        for part in entry.attachments:
            if _attachment_kind(part) != "Image":
                surviving.append(part)
                continue
            verified_refs = [
                str(getattr(part, attr, "") or "").strip()
                for attr in ("path", "file", "url")
                if str(getattr(part, attr, "") or "").strip() in entry.verified_local_paths
            ]
            if verified_refs and not any(os.path.isfile(ref) for ref in verified_refs):
                continue
            surviving.append(part)
        return tuple(surviving)

    @staticmethod
    async def _localize_held_attachments(
        attachments: tuple[Any, ...] | list[Any],
        owner_event: Any,
    ) -> tuple[str, ...]:
        """Eagerly localize remote Image URLs before holding so OneBot rkey URLs cannot expire."""
        localized: list[str] = []
        for part in attachments:
            if _attachment_kind(part) != "Image":
                continue
            existing_local = ""
            for attr in ("path", "file"):
                val = getattr(part, attr, None)
                if isinstance(val, str) and val.strip() and os.path.isfile(val.strip()):
                    existing_local = val.strip()
                    break
            if existing_local:
                continue
            converter = getattr(part, "convert_to_file_path", None)
            if not callable(converter):
                continue
            try:
                result = await converter()
            except Exception as error:
                logger.debug(
                    "[CompanionV2] 私聊暂存图片预本地化跳过 error_type=%s",
                    type(error).__name__,
                )
                continue
            local_path = str(result or "").strip()
            if not local_path:
                continue
            try:
                if hasattr(part, "path"):
                    part.path = local_path
            except Exception:
                pass
            try:
                if hasattr(part, "file"):
                    part.file = local_path
            except Exception:
                pass
            if local_path not in localized:
                localized.append(local_path)
            untrack = getattr(owner_event, "untrack_temporary_local_file", None)
            if callable(untrack):
                try:
                    untrack(local_path)
                except Exception:
                    pass
        return tuple(localized)

    def has_held_images(self, key: str, *, ttl_seconds: Any = _UNSET) -> bool:
        """Whether ``key`` currently has unexpired static images held by infinite image debounce."""
        slot = self._prune_expired_held_slot(key, ttl_seconds=ttl_seconds)
        return slot is not None and slot.image_count > 0

    def held_image_count(self, key: str, *, ttl_seconds: Any = _UNSET) -> int:
        """Return the number of unexpired static images currently held for ``key``."""
        slot = self._prune_expired_held_slot(key, ttl_seconds=ttl_seconds)
        return slot.image_count if slot is not None else 0

    def clear_held_images(self, key: str) -> int:
        """Drop all infinitely held images for ``key`` and clean up their temp files."""
        slot = self._held_images.pop(key, None)
        if slot is None:
            return 0
        removed = slot.image_count
        for entry in slot.entries:
            _cleanup_temp_files(entry.temp_files)
        return removed

    def remove_recalled_held_image(
        self,
        message_id: Any,
        *,
        target_key: str | None = None,
        scope_key: tuple[str, str, str] | None = None,
    ) -> int:
        """Remove held image entries matching a recalled native ``message_id``."""
        normalized_id = str(message_id).strip() if message_id is not None else ""
        if not normalized_id or normalized_id.casefold() in {"none", "null"}:
            return 0
        candidate_keys: list[str] = []
        if isinstance(target_key, str) and target_key:
            if target_key in self._held_images:
                candidate_keys.append(target_key)
        elif scope_key is not None:
            for key, slot in self._held_images.items():
                if slot.scope_key == scope_key:
                    candidate_keys.append(key)
        else:
            candidate_keys = list(self._held_images)
        removed_images = 0
        for key in candidate_keys:
            slot = self._held_images.get(key)
            if slot is None:
                continue
            kept: list[HeldImageEntry] = []
            for entry in slot.entries:
                if entry.message_id == normalized_id:
                    removed_images += sum(
                        1 for part in entry.attachments if _attachment_kind(part) == "Image"
                    )
                    _cleanup_temp_files(entry.temp_files)
                else:
                    kept.append(entry)
            if kept:
                slot.entries = kept
            else:
                self._held_images.pop(key, None)
        return removed_images

    def _detach(self, pending):
        if self._pending.get(pending.key) is pending:
            self._pending.pop(pending.key, None)

    @property
    def closed(self):
        return self._closed

    def _quiet_for(self, pending: Pending) -> float:
        policy = pending.policy
        if policy is None:
            return 0.0
        return quiet_seconds(
            pending.latest_text,
            policy,
            input_count=len(pending.entries),
            has_attachment=bool(pending.attachments),
            deferral_satisfied=pending.deferral_satisfied,
            settle_override_seconds=pending.settle_override_seconds,
            image_only_burst=pending.is_pure_image_burst,
            debounce_hold=True if pending.deferral_cue_active else None,
        )

    def _timing(self, pending):
        policy = pending.policy
        if policy is None:
            return ""
        quiet = self._quiet_for(pending) * 1000
        return debounce_log.timing(
            quiet_ms=quiet,
            min_ms=policy.min_seconds * 1000,
            max_ms=policy.max_seconds * 1000,
            total_ms=policy.total_seconds * 1000,
        )

    def _ensure_wake_logged(self, pending):
        if not self._log_enabled or pending.wake_logged or not pending.entries:
            return
        first_event, first_raw = pending.entries[0][0], pending.entries[0][1]
        first_text = describe_forward_debounce_entry(first_event, first_raw)
        pending.wake_logged = True
        debounce_log.wake(
            "private", "private_message", first_text,
            target=pending.key, timing_text=self._timing(pending))
        self._log_followups(pending)

    def _log_followups(self, pending):
        if not self._log_enabled or not pending.wake_logged:
            return
        while pending.followups_logged < len(pending.entries) - 1:
            index = pending.followups_logged + 1
            entry_event, entry_raw = pending.entries[index][0], pending.entries[index][1]
            text = describe_forward_debounce_entry(entry_event, entry_raw)
            pending.followups_logged = index
            debounce_log.followup(
                "private", text, target=pending.key, count=index + 1,
                elapsed_ms=max(0.0, (self._clock() - pending.created) * 1000),
                timing_text=self._timing(pending),
            )

    @staticmethod
    def _cancel_parallel_semantic(pending: Pending) -> None:
        sem_task = pending.parallel_semantic_task
        refund = pending.parallel_semantic_refund
        pending.parallel_semantic_task = None
        pending.parallel_semantic_text = None
        pending.parallel_semantic_classifier = None
        pending.parallel_semantic_refund = None
        if sem_task is not None and not sem_task.done():
            sem_task.cancel()
            if callable(refund):
                refund(refund_launch=False)

    @classmethod
    def _cancel_prewarm(cls, pending: Pending) -> None:
        task = pending.prewarm_task
        pending.prewarm_task = None
        if task is not None and not task.done():
            task.cancel()
        cls._cancel_parallel_semantic(pending)

    def reserve(
        self,
        key,
        event,
        text,
        *,
        received_at=None,
        policy_override: Policy | None = None,
        attachments=(),
        settle_override_seconds: float | None = None,
        rollback_count: int = 0,
        initial_entries: tuple[tuple[Any, str, Any], ...] | list[tuple[Any, str, Any]] = (),
        initial_attachments: tuple[Any, ...] | list[Any] = (),
        prewarm_bundle: Any = None,
        debounce_hold: bool | None = None,
        prototype_router: Any = None,
        query_vector: Any = None,
    ):
        """Register an event before the handler's first await.

        AstrBot's event loop runs this synchronous method atomically, preserving
        intake order even if later context capture has different latency.
        Supports plain text, ``[Reply/Quote]``, ``[Image]``, and mixed inputs
        both as burst starters and as follow-ups.
        """
        if self._closed or not isinstance(key, str) or not key:
            return None
        policy = self.policy if policy_override is None else policy_override
        if policy is not None and not policy.any_active:
            return None
        incoming_attachments = tuple(attachments or ())
        if self.should_bypass_for_active_runner(
            event,
            attachments=incoming_attachments,
            initial_entries=initial_entries,
            rollback_count=rollback_count,
        ):
            if self._log_enabled:
                logger.info(
                    "[CompanionV2] 检测到活跃宿主 Runner 或追发引导消息，旁路私聊防抖 target=%s",
                    key,
                )
            return None
        received = self._clock() if received_at is None else received_at
        pending = self._pending.get(key)
        created_at = getattr(event, "created_at", None)
        stale_collecting = (
            pending is not None
            and pending.state == "collecting"
            and self._resolution_timeout is not None
            and (received - pending.latest_received) >= self._resolution_timeout
        )
        if stale_collecting:
            self._cancel_prewarm(pending)
            pending.state = "aborted"
            pending.wake.set()
            self._pending.pop(key, None)
            pending = None

        incoming_has_image = any(_attachment_kind(part) == "Image" for part in incoming_attachments)
        incoming_has_cue = has_deferral_or_media_cue(
            text,
            debounce_hold=debounce_hold,
            prototype_router=prototype_router,
            query_vector=query_vector,
        )
        incoming_pure_image = _is_pure_image_input(text, incoming_attachments, event=event)
        incoming_is_sticker = bool(
            incoming_pure_image and is_sticker_or_animated_image(event, incoming_attachments)
        )
        initial_has_non_pure_image = bool(initial_entries) and (
            any(str(item[1] or "").strip() for item in initial_entries)
            or not initial_attachments
            or any(_attachment_kind(part) != "Image" for part in initial_attachments)
        )

        if (
            pending is not None
            and pending.state not in {"finished", "aborted", "closed", "bypass", "held"}
            and not pending.force_ready
            and pending.is_pure_sticker_or_animated_burst
            and incoming_pure_image
            and not incoming_is_sticker
            and not initial_has_non_pure_image
        ):
            self._transfer_pending_files_to_owner(pending, pending.owner)
            self._cancel_prewarm(pending)
            pending.configured = True
            pending.state = "bypass"
            self._detach(pending)
            pending.wake.set()
            pending = None

        if pending is None or pending.state in {"finished", "aborted", "closed", "bypass", "held"}:
            seeded_attachments = [*initial_attachments, *incoming_attachments]
            if seeded_attachments:
                kinds = [_attachment_kind(part) for part in seeded_attachments]
                if kinds.count("Image") > MAX_INPUT_IMAGES or kinds.count("Reply") > 1:
                    return None
            entries = [*initial_entries, (event, text, created_at)]
            tickets: list[int] = []
            entry_attachments: list[tuple[Any, ...]] = []
            entry_is_sticker: list[bool] = []
            # Assign strictly increasing global sequence tickets for any replayed
            # entries first, then for the new owning event (never reusing prior tickets).
            for idx, _ in enumerate(initial_entries):
                self._sequence += 1
                tickets.append(self._sequence)
                entry_attachments.append(tuple(initial_attachments) if idx == 0 else ())
                entry_is_sticker.append(False)
            self._sequence += 1
            ticket = self._sequence
            tickets.append(ticket)
            entry_attachments.append(incoming_attachments)
            entry_is_sticker.append(incoming_is_sticker)
            text_started = None if (incoming_pure_image and not initial_has_non_pure_image) else received
            any_prior_cue = any(has_deferral_or_media_cue(item[1]) for item in initial_entries)
            deferral_active = (incoming_has_cue and not incoming_has_image) or (
                any_prior_cue and not incoming_has_image and not any(
                    _attachment_kind(part) == "Image" for part in initial_attachments
                )
            )
            deferral_satisfied = bool(any_prior_cue and incoming_has_image and not incoming_has_cue)
            pending = Pending(
                key=key,
                owner=event,
                entries=entries,
                tickets=tickets,
                owner_ticket=ticket,
                created=received,
                latest_received=received,
                policy=policy,
                state="active" if policy is not None else "collecting",
                attachments=seeded_attachments,
                deferral_cue_active=deferral_active,
                deferral_satisfied=deferral_satisfied,
                settle_override_seconds=settle_override_seconds,
                rollback_count=max(0, int(rollback_count or 0)),
                prewarm_bundle=prewarm_bundle,
                entry_attachments=entry_attachments,
                entry_is_sticker=entry_is_sticker,
                text_started=text_started,
            )
            self._pending[key] = pending
            return Reservation(pending, ticket)

        if pending.force_ready:
            return None

        if (
            pending.is_pure_image_burst
            and not pending.is_pure_sticker_or_animated_burst
            and incoming_is_sticker
            and not initial_entries
            and not initial_attachments
        ):
            return None

        combined_attachments = (*pending.attachments, *initial_attachments, *incoming_attachments)
        if initial_attachments or incoming_attachments:
            combined_types = [_attachment_kind(part) for part in combined_attachments]
            if combined_types.count("Image") > MAX_INPUT_IMAGES or combined_types.count("Reply") > 1:
                self.flush(key)
                return None
        if (
            pending.attachments
            and pending.state == "active"
            and pending.configured
            and pending.owner is not event
        ):
            self._transfer_attachment_files(pending.attachments, pending.owner, event)
        if initial_attachments:
            pending.attachments.extend(initial_attachments)
        pending.attachments.extend(incoming_attachments)
        for idx, item in enumerate(initial_entries):
            self._sequence += 1
            pending.entries.append(item)
            pending.tickets.append(self._sequence)
            pending.entry_attachments.append(tuple(initial_attachments) if idx == 0 else ())
            pending.entry_is_sticker.append(False)
            if pending.text_started is None and str(item[1] or "").strip():
                pending.text_started = received
        # Debounce Iron Rule (a): a pure sticker arriving after a pending text batch
        # NEVER extends the text debounce timer (new_deadline <= old_deadline).
        # Debounce Iron Rule (b): an already-expired pending batch waiting for LLM
        # consumption coalesces cleanly without re-extending wait time infinitely.
        had_pending_text = pending.text_started is not None
        pure_sticker_after_text = bool(
            had_pending_text
            and incoming_is_sticker
            and not str(text or "").strip()
            and not initial_entries
        )
        prior_deadline: float | None = None
        if pending.policy is not None:
            prior_quiet = max(
                pending.latest_received + self._quiet_for(pending),
                pending.semantic_extended_until,
            )
            if pending.text_started is not None:
                prior_total = pending.text_started + pending.policy.total_seconds
            elif pending.policy.image_wait_seconds is not None:
                prior_image_total = min(
                    120.0,
                    max(pending.policy.total_seconds, pending.policy.effective_image_wait_seconds * 2.0),
                )
                prior_total = pending.created + prior_image_total
            else:
                prior_total = pending.created + pending.policy.total_seconds
            prior_deadline = min(prior_quiet, prior_total)
            if pending.settle_deadline is not None:
                prior_deadline = min(prior_deadline, pending.settle_deadline)
        semantic_in_flight = bool(
            pending.parallel_semantic_task is not None
            or pending.onnx_in_flight
        )
        already_expired_batch = bool(
            pending.expired_ready
            or (
                pending.state == "active"
                and not semantic_in_flight
                and prior_deadline is not None
                and received >= prior_deadline
            )
        )
        self._sequence += 1
        ticket = self._sequence
        pending.entries.append((event, text, created_at))
        pending.tickets.append(ticket)
        pending.entry_attachments.append(incoming_attachments)
        pending.entry_is_sticker.append(incoming_is_sticker)
        if pending.text_started is None and not incoming_pure_image:
            pending.text_started = received
        pending.created = min(pending.created, received)
        if incoming_has_cue:
            pending.deferral_cue_active = not incoming_has_image
            pending.deferral_satisfied = False
        elif pending.deferral_cue_active and incoming_has_image:
            pending.deferral_cue_active = False
            pending.deferral_satisfied = True
        elif pending.deferral_satisfied and str(text or "").strip():
            pending.deferral_satisfied = False
        if settle_override_seconds is not None and not pure_sticker_after_text and not already_expired_batch:
            pending.settle_override_seconds = settle_override_seconds
        if rollback_count > pending.rollback_count:
            pending.rollback_count = int(rollback_count)
        if prewarm_bundle is not None and pending.prewarm_bundle is None:
            pending.prewarm_bundle = prewarm_bundle
        pending.version += 1
        pending.owner = event
        pending.owner_ticket = ticket
        if already_expired_batch:
            pending.expired_ready = True
            pending._sticker_clamped_deadline = False
            pending.settle_override_seconds = 0.0
            clamp_target = prior_deadline if prior_deadline is not None else received
            pending.settle_deadline = (
                min(pending.settle_deadline, clamp_target)
                if pending.settle_deadline is not None
                else clamp_target
            )
        elif pure_sticker_after_text:
            if prior_deadline is not None:
                pending.settle_deadline = (
                    min(pending.settle_deadline, prior_deadline)
                    if pending.settle_deadline is not None
                    else prior_deadline
                )
                pending._sticker_clamped_deadline = True
        else:
            pending.latest_received = received
            pending.semantic_extended_until = 0.0
            pending.settle_deadline = None
            pending._sticker_clamped_deadline = False
        pending.wake.set()
        if pending.state == "active":
            self._log_followups(pending)
        return Reservation(pending, ticket)

    @staticmethod
    def _private_text_parts(event):
        message_obj = getattr(event, "message_obj", None)
        kind = getattr(getattr(message_obj, "type", None), "value",
                       getattr(message_obj, "type", None))
        if kind != "FriendMessage":
            return None
        try:
            parts = tuple(message_obj.message)
        except (AttributeError, TypeError):
            return None
        if not parts:
            return None
        getter = getattr(event, "get_platform_name", None)
        official = callable(getter) and getter() in {"qq_official", "qq_official_webhook"}
        bodies = []
        has_face = False
        for part in parts:
            kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
            text = getattr(part, "text", None)
            if kind == "Plain" and isinstance(text, str):
                bodies.append(part)
            elif kind == "Face":
                has_face = True
            elif not (official and kind == "At" and getattr(part, "qq", None) == "qq_official"):
                return None
        return (parts, bodies) if (bodies or has_face) else None

    @staticmethod
    def private_plain_text(event):
        """Read plain private text, including QQ Official's synthetic bot mention."""
        parsed = PrivateDebounce._private_text_parts(event)
        if parsed is None:
            return None
        text = "".join(part.text for part in parsed[1])
        return text if text.strip() else None

    @staticmethod
    def private_trailing_media(event):
        """Read the caption and native image or quote components of a trailing message."""
        message_obj = getattr(event, "message_obj", None)
        kind = getattr(getattr(message_obj, "type", None), "value",
                       getattr(message_obj, "type", None))
        if kind != "FriendMessage":
            return None
        try:
            parts = tuple(message_obj.message)
        except (AttributeError, TypeError):
            return None
        if not parts:
            return None
        getter = getattr(event, "get_platform_name", None)
        official = callable(getter) and getter() in {"qq_official", "qq_official_webhook"}
        texts = []
        attachments = []
        for part in parts:
            part_kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
            if part_kind in ("Image", "Reply"):
                attachments.append(part)
            elif part_kind == "Plain" and isinstance(getattr(part, "text", None), str):
                texts.append(part.text)
            elif part_kind == "Face":
                continue
            elif official and part_kind == "At" and getattr(part, "qq", None) == "qq_official":
                continue
            else:
                return None
        return ("".join(texts), attachments) if attachments else None

    @staticmethod
    def _transfer_attachment_files(attachments, source, destination):
        """Move cleanup responsibility for paths AstrBot tracked on the prior event."""
        owned = getattr(source, "_temporary_local_files", ())
        untrack = getattr(source, "untrack_temporary_local_file", None)
        track = getattr(destination, "track_temporary_local_file", None)
        if not owned or not callable(untrack) or not callable(track):
            return
        for attachment in attachments:
            for part in (attachment, *(getattr(attachment, "chain", None) or ())):
                attrs = ("file_", "path", "url") if hasattr(part, "file_") else ("file", "path", "url")
                for attr in attrs:
                    path = getattr(part, attr, None)
                    if isinstance(path, str) and path in owned:
                        track(path)
                        untrack(path)

    @staticmethod
    def _detach_attachment_files(attachments, source) -> tuple[str, ...]:
        """Untrack AstrBot temporary files on ``source`` while images are held across turns."""
        owned = getattr(source, "_temporary_local_files", ())
        untrack = getattr(source, "untrack_temporary_local_file", None)
        if not owned or not callable(untrack):
            return ()
        detached: list[str] = []
        for attachment in attachments:
            for part in (attachment, *(getattr(attachment, "chain", None) or ())):
                attrs = ("file_", "path", "url") if hasattr(part, "file_") else ("file", "path", "url")
                for attr in attrs:
                    path = getattr(part, attr, None)
                    if isinstance(path, str) and path in owned and path not in detached:
                        untrack(path)
                        detached.append(path)
        return tuple(detached)

    @classmethod
    def _detach_attachment_files_from_events(cls, attachments, *sources) -> tuple[str, ...]:
        """Detach matching temporary files from all given events, deduplicating paths."""
        detached: list[str] = []
        seen_sources: list[Any] = []
        for source in sources:
            if source is None or any(source is existing for existing in seen_sources):
                continue
            seen_sources.append(source)
            for path in cls._detach_attachment_files(attachments, source):
                if path not in detached:
                    detached.append(path)
        return tuple(detached)

    @staticmethod
    def _reattach_attachment_files(temp_files: tuple[str, ...], destination) -> None:
        """Hand detached temporary files to the owning event that will run the turn."""
        track = getattr(destination, "track_temporary_local_file", None)
        if not temp_files or not callable(track):
            return
        for path in temp_files:
            if isinstance(path, str) and path:
                track(path)

    def _transfer_pending_files_to_owner(self, pending: Pending, owner_event: Any) -> None:
        if not pending.attachments:
            return
        for prior, _, _ in pending.entries:
            if prior is not owner_event:
                self._transfer_attachment_files(pending.attachments, prior, owner_event)

    def _store_pending_as_held(
        self,
        pending: Pending,
        owner_event: Any,
        *,
        ttl_seconds: float | None = float(DEFAULT_IMAGE_HOLD_TTL_MINUTES * 60),
        extra_temp_files: tuple[str, ...] = (),
    ) -> HeldImageSlot:
        now = self._clock()
        slot = self._held_images.get(pending.key)
        if slot is None:
            slot = HeldImageSlot(
                key=pending.key,
                created=now,
                updated=now,
                scope_key=_extract_event_scope_key(owner_event),
                ttl_seconds=ttl_seconds,
            )
            self._held_images[pending.key] = slot
        else:
            slot.updated = now
            slot.ttl_seconds = ttl_seconds
            if slot.scope_key is None:
                slot.scope_key = _extract_event_scope_key(owner_event)
        entry_atts = (
            pending.entry_attachments
            if len(pending.entry_attachments) == len(pending.entries)
            else [tuple(pending.attachments) if idx == 0 else () for idx in range(len(pending.entries))]
        )
        for idx, (ticket, (ev, txt, cat), atts) in enumerate(zip(pending.tickets, pending.entries, entry_atts)):
            detached = self._detach_attachment_files_from_events(atts, ev, owner_event)
            if idx == 0 and extra_temp_files:
                merged_temp = list(detached)
                for path in extra_temp_files:
                    if path not in merged_temp:
                        merged_temp.append(path)
                temp_files = tuple(merged_temp)
            else:
                temp_files = detached
            slot.entries.append(
                HeldImageEntry(
                    ticket=ticket,
                    event=ev,
                    text=txt,
                    created_at=cat,
                    attachments=tuple(atts),
                    message_id=_extract_message_id(ev),
                    temp_files=temp_files,
                    verified_local_paths=self._collect_verified_local_paths(atts),
                )
            )
        return slot

    def _prepend_held_slot(
        self,
        pending: Pending,
        slot: HeldImageSlot,
        owner_event: Any,
        *,
        overflow_to_hold: bool = False,
    ) -> tuple[int, HeldImageSlot | None]:
        """Prepend held images onto ``pending`` while strictly obeying ``MAX_INPUT_IMAGES``."""
        live_entries: list[HeldImageEntry] = []
        for item in slot.entries:
            surviving_atts = self._surviving_held_attachments(item)
            if surviving_atts:
                live_entries.append(
                    HeldImageEntry(
                        ticket=item.ticket,
                        event=item.event,
                        text=item.text,
                        created_at=item.created_at,
                        attachments=surviving_atts,
                        message_id=item.message_id,
                        temp_files=item.temp_files,
                        verified_local_paths=item.verified_local_paths,
                    )
                )
            else:
                _cleanup_temp_files(item.temp_files)
        if not live_entries:
            return 0, None
        live_slot = HeldImageSlot(
            key=slot.key,
            entries=live_entries,
            created=slot.created,
            updated=slot.updated,
            scope_key=slot.scope_key,
            ttl_seconds=slot.ttl_seconds,
        )
        held_images = live_slot.image_count
        pending_images = sum(1 for part in pending.attachments if _attachment_kind(part) == "Image")
        if held_images <= 0:
            return 0, None

        if held_images + pending_images <= MAX_INPUT_IMAGES:
            prepended_entries = [(item.event, item.text, item.created_at) for item in live_slot.entries]
            prepended_tickets = [item.ticket for item in live_slot.entries]
            prepended_attachments = [part for item in live_slot.entries for part in item.attachments]
            prepended_entry_atts = [tuple(item.attachments) for item in live_slot.entries]
            prepended_stickers = [False for _ in live_slot.entries]
            for item in live_slot.entries:
                self._reattach_attachment_files(item.temp_files, owner_event)
            pending.entries = [*prepended_entries, *pending.entries]
            pending.tickets = [*prepended_tickets, *pending.tickets]
            pending.attachments = [*prepended_attachments, *pending.attachments]
            pending.entry_attachments = [*prepended_entry_atts, *pending.entry_attachments]
            pending.entry_is_sticker = [*prepended_stickers, *pending.entry_is_sticker]
            return held_images, None

        if overflow_to_hold and held_images < MAX_INPUT_IMAGES:
            # Pure static image arrival pushed total past MAX_INPUT_IMAGES (e.g. 7 held + 2 in one bubble).
            # Flush the first MAX_INPUT_IMAGES immediately and retain overflow in a fresh HeldImageSlot.
            budget = MAX_INPUT_IMAGES - held_images
            prepended_entries = [(item.event, item.text, item.created_at) for item in live_slot.entries]
            prepended_tickets = [item.ticket for item in live_slot.entries]
            prepended_attachments = [part for item in live_slot.entries for part in item.attachments]
            prepended_entry_atts = [tuple(item.attachments) for item in live_slot.entries]
            prepended_stickers = [False for _ in live_slot.entries]
            for item in live_slot.entries:
                self._reattach_attachment_files(item.temp_files, owner_event)

            kept_pending_atts: list[Any] = []
            new_pending_entry_atts: list[tuple[Any, ...]] = []
            overflow_entries: list[HeldImageEntry] = []
            existing_entry_atts = (
                pending.entry_attachments
                if len(pending.entry_attachments) == len(pending.entries)
                else [tuple(pending.attachments) if idx == 0 else () for idx in range(len(pending.entries))]
            )
            for (ev, txt, cat), atts in zip(pending.entries, existing_entry_atts):
                kept_here: list[Any] = []
                overflow_here: list[Any] = []
                for part in atts:
                    if _attachment_kind(part) == "Image":
                        if budget > 0:
                            kept_here.append(part)
                            kept_pending_atts.append(part)
                            budget -= 1
                        else:
                            overflow_here.append(part)
                    else:
                        kept_here.append(part)
                        kept_pending_atts.append(part)
                new_pending_entry_atts.append(tuple(kept_here))
                if overflow_here:
                    self._sequence += 1
                    overflow_temp = self._detach_attachment_files_from_events(
                        overflow_here, ev, owner_event
                    )
                    overflow_entries.append(
                        HeldImageEntry(
                            ticket=self._sequence,
                            event=ev,
                            text=txt,
                            created_at=cat,
                            attachments=tuple(overflow_here),
                            message_id=_extract_message_id(ev),
                            temp_files=overflow_temp,
                            verified_local_paths=self._collect_verified_local_paths(overflow_here),
                        )
                    )
            pending.entries = [*prepended_entries, *pending.entries]
            pending.tickets = [*prepended_tickets, *pending.tickets]
            pending.attachments = [*prepended_attachments, *kept_pending_atts]
            pending.entry_attachments = [*prepended_entry_atts, *new_pending_entry_atts]
            pending.entry_is_sticker = [*prepended_stickers, *pending.entry_is_sticker]
            remainder = None
            if overflow_entries:
                now = self._clock()
                remainder = HeldImageSlot(
                    key=pending.key,
                    entries=overflow_entries,
                    created=now,
                    updated=now,
                    scope_key=live_slot.scope_key or _extract_event_scope_key(owner_event),
                    ttl_seconds=live_slot.ttl_seconds,
                )
            return held_images, remainder

        # Mixed/text arrival where held + incoming exceeds MAX_INPUT_IMAGES: keep all
        # incoming attachments and carry as many held images as fit in remaining budget.
        budget = max(0, MAX_INPUT_IMAGES - pending_images)
        carried_entries: list[tuple[Any, str, Any]] = []
        carried_tickets: list[int] = []
        carried_attachments: list[Any] = []
        carried_entry_atts: list[tuple[Any, ...]] = []
        carried_stickers: list[bool] = []
        carried_count = 0
        for item in live_slot.entries:
            kept_item_atts: list[Any] = []
            for part in item.attachments:
                if _attachment_kind(part) == "Image":
                    if budget > 0:
                        kept_item_atts.append(part)
                        budget -= 1
                        carried_count += 1
                else:
                    kept_item_atts.append(part)
            if kept_item_atts:
                carried_entries.append((item.event, item.text, item.created_at))
                carried_tickets.append(item.ticket)
                carried_attachments.extend(kept_item_atts)
                carried_entry_atts.append(tuple(kept_item_atts))
                carried_stickers.append(False)
                self._reattach_attachment_files(item.temp_files, owner_event)
            else:
                _cleanup_temp_files(item.temp_files)
        if carried_entries:
            pending.entries = [*carried_entries, *pending.entries]
            pending.tickets = [*carried_tickets, *pending.tickets]
            pending.attachments = [*carried_attachments, *pending.attachments]
            pending.entry_attachments = [*carried_entry_atts, *pending.entry_attachments]
            pending.entry_is_sticker = [*carried_stickers, *pending.entry_is_sticker]
        return carried_count, None

    async def drain_images_for_non_text_event(
        self,
        key: str,
        event: Any,
        *,
        ttl_seconds: Any = _UNSET,
    ) -> tuple[tuple[tuple[Any, str, Any], ...], tuple[Any, ...]]:
        """Drain unexpired held images and any active pure-image burst onto a non-text follow-up (e.g. Record)."""
        if self._closed or not isinstance(key, str) or not key or event is None:
            return (), ()
        async with self._lock:
            existing_parts = getattr(getattr(event, "message_obj", None), "message", ()) or ()
            existing_image_count = sum(1 for part in existing_parts if _attachment_kind(part) == "Image")
            budget = max(0, MAX_INPUT_IMAGES - existing_image_count)
            drained_entries: list[tuple[Any, str, Any]] = []
            drained_attachments: list[Any] = []

            slot = self._prune_expired_held_slot(key, ttl_seconds=ttl_seconds)
            if slot is not None:
                self._held_images.pop(key, None)
                for item in slot.entries:
                    surviving_atts = self._surviving_held_attachments(item)
                    kept_here: list[Any] = []
                    for part in surviving_atts:
                        if _attachment_kind(part) == "Image":
                            if budget > 0:
                                kept_here.append(part)
                                budget -= 1
                        else:
                            kept_here.append(part)
                    if kept_here:
                        drained_entries.append((item.event, item.text, item.created_at))
                        drained_attachments.extend(kept_here)
                        self._reattach_attachment_files(item.temp_files, event)
                    else:
                        _cleanup_temp_files(item.temp_files)

            pending = self._pending.get(key)
            if (
                pending is not None
                and pending.state in {"collecting", "active"}
                and pending.is_pure_image_burst
                and not pending.is_pure_sticker_or_animated_burst
            ):
                self._cancel_prewarm(pending)
                self._detach(pending)
                pending.state = "superseded"
                pending.wake.set()
                entry_atts = (
                    pending.entry_attachments
                    if len(pending.entry_attachments) == len(pending.entries)
                    else [tuple(pending.attachments) if idx == 0 else () for idx in range(len(pending.entries))]
                )
                for (ev, txt, cat), atts in zip(pending.entries, entry_atts):
                    kept_here = []
                    for part in atts:
                        if _attachment_kind(part) == "Image":
                            if budget > 0:
                                kept_here.append(part)
                                budget -= 1
                        else:
                            kept_here.append(part)
                    if kept_here:
                        self._transfer_attachment_files(kept_here, ev, event)
                        if pending.owner is not ev:
                            self._transfer_attachment_files(kept_here, pending.owner, event)
                        drained_entries.append((ev, txt, cat))
                        drained_attachments.extend(kept_here)

            if self._log_enabled and drained_attachments:
                logger.info(
                    "[CompanionV2] 私聊暂存/待合并图片已随语音消息并入本轮 target=%s carried_images=%d",
                    key,
                    sum(1 for part in drained_attachments if _attachment_kind(part) == "Image"),
                )
            return tuple(drained_entries), tuple(drained_attachments)

    @staticmethod
    def replace_private_plain_text(event, text):
        """Replace only the body while retaining the latest native event identity and inline Face parts."""
        message_obj = getattr(event, "message_obj", None)
        parsed = PrivateDebounce._private_text_parts(event)
        if parsed is None:
            return False
        parts, bodies = parsed
        try:
            output = []
            if bodies:
                bodies[0].text = text
                body_added = False
                for part in parts:
                    kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
                    if kind == "Plain":
                        if not body_added:
                            output.append(part)
                            body_added = True
                    else:
                        output.append(part)
            else:
                output = list(parts)
                if str(text or "").strip():
                    try:
                        from astrbot.core.message.components import Plain
                        plain_part: Any = Plain(text=text)
                    except Exception:
                        from types import SimpleNamespace
                        plain_part = SimpleNamespace(type="Plain", text=text)
                    insert_at = 1 if (
                        output
                        and getattr(getattr(output[0], "type", None), "value", getattr(output[0], "type", None)) == "At"
                        and getattr(output[0], "qq", None) == "qq_official"
                    ) else 0
                    output.insert(insert_at, plain_part)
            message_obj.message = output
            message_obj.message_str = text
            event.message_str = text
        except (AttributeError, TypeError):
            return False
        return True

    async def join(self, key, event, text, policy=None, *, received_at=None):
        """Compatibility wrapper for direct users of the state machine."""
        if policy is not None and self.policy is None:
            self.policy = policy
        return self.reserve(key, event, text, received_at=received_at)

    async def configure(
        self,
        reservation,
        event,
        policy,
        *,
        context=None,
        event_ref=None,
        recent_dialogue=None,
        prewarm_starter=None,
    ):
        """Install the first available policy, or bypass an unconfigured turn."""
        pending = reservation.pending
        async with self._lock:
            if self._closed or pending.state == "closed":
                return "closed"
            if pending.state == "held":
                return "held"
            if pending.owner_ticket != reservation.ticket or pending.owner is not event:
                return "configuring" if pending.state == "collecting" else "superseded"
            if context is not None:
                pending.context = context
            if event_ref is not None:
                pending.event_ref = event_ref
            if recent_dialogue is not None:
                bounded = []
                for item in list(recent_dialogue)[-2:]:
                    if not isinstance(item, dict):
                        continue
                    speaker = item.get("speaker") or item.get("role")
                    body = str(item.get("text") or "").strip()[:150]
                    if speaker in {"user", "assistant"} and body:
                        bounded.append({"speaker": speaker, "text": body})
                if bounded:
                    pending.recent_dialogue = tuple(bounded)
            if pending.state == "aborted":
                return "aborted"
            if pending.state == "bypass":
                return "bypass"
            if pending.state == "finished" or not self._is_live(pending):
                return "finished"
            hold_ttl = getattr(policy, "image_hold_ttl_seconds", _UNSET) if policy is not None else _UNSET
            if self.should_bypass_for_active_runner(
                event,
                attachments=pending.attachments,
                rollback_count=pending.rollback_count,
            ):
                if not pending.is_pure_sticker_or_animated_burst:
                    if self._prune_expired_held_slot(pending.key, ttl_seconds=hold_ttl) is not None:
                        held_slot = self._held_images.pop(pending.key, None)
                        if held_slot is not None:
                            self._prepend_held_slot(pending, held_slot, event)
                self._transfer_pending_files_to_owner(pending, event)
                self._cancel_prewarm(pending)
                pending.policy = policy
                pending.configured = True
                pending.state = "bypass"
                self._detach(pending)
                pending.wake.set()
                return "bypass"
            if policy is None or not policy.any_active:
                # Once one message has entered an active burst, retain its
                # window policy so already-suppressed inputs still get a reply.
                if pending.state == "active" and pending.configured:
                    return "active"
                if not pending.is_pure_sticker_or_animated_burst:
                    if self._prune_expired_held_slot(pending.key, ttl_seconds=hold_ttl) is not None:
                        held_slot = self._held_images.pop(pending.key, None)
                        if held_slot is not None:
                            self._prepend_held_slot(pending, held_slot, event)
                self._transfer_pending_files_to_owner(pending, event)
                self._cancel_prewarm(pending)
                pending.configured = True
                pending.state = "bypass"
                self._detach(pending)
                pending.wake.set()
                return "bypass"
            if pending.state == "active" and pending.configured:
                if pending.policy != policy:
                    pending.policy = policy
                    pending.version += 1
                    pending.wake.set()
                self._maybe_start_prewarm(pending, prewarm_starter)
                self._ensure_wake_logged(pending)
                return "active"

            pure_image = pending.is_pure_image_burst
            pure_sticker_or_animated = pending.is_pure_sticker_or_animated_burst

            if pure_sticker_or_animated:
                self._transfer_pending_files_to_owner(pending, event)
                self._cancel_prewarm(pending)
                pending.policy = policy
                pending.configured = True
                pending.state = "bypass"
                self._detach(pending)
                pending.wake.set()
                return "bypass"

            if pure_image:
                if not policy.image_active:
                    if self._prune_expired_held_slot(pending.key, ttl_seconds=hold_ttl) is not None:
                        held_slot = self._held_images.pop(pending.key, None)
                        if held_slot is not None:
                            self._prepend_held_slot(pending, held_slot, event)
                    self._transfer_pending_files_to_owner(pending, event)
                    self._cancel_prewarm(pending)
                    pending.policy = policy
                    pending.configured = True
                    pending.state = "bypass"
                    self._detach(pending)
                    pending.wake.set()
                    return "bypass"

                if policy.image_infinite:
                    existing_slot = self._prune_expired_held_slot(pending.key, ttl_seconds=hold_ttl)
                    held_count = existing_slot.image_count if existing_slot is not None else 0
                    incoming_count = sum(
                        1 for part in pending.attachments if _attachment_kind(part) == "Image"
                    )
                    if held_count + incoming_count < MAX_INPUT_IMAGES:
                        localized_files = await self._localize_held_attachments(pending.attachments, event)
                        slot = self._store_pending_as_held(
                            pending,
                            event,
                            ttl_seconds=policy.image_hold_ttl_seconds,
                            extra_temp_files=localized_files,
                        )
                        self._cancel_prewarm(pending)
                        pending.policy = policy
                        pending.configured = True
                        pending.state = "held"
                        self._detach(pending)
                        pending.wake.set()
                        if self._log_enabled:
                            logger.info(
                                "[CompanionV2] 私聊图片无限防抖暂存 target=%s held_images=%d cap=%d",
                                pending.key, slot.image_count, MAX_INPUT_IMAGES,
                            )
                        return "held"

                    popped_slot = self._held_images.pop(pending.key, None)
                    if popped_slot is not None:
                        _, remainder = self._prepend_held_slot(
                            pending, popped_slot, event, overflow_to_hold=True
                        )
                        if remainder is not None:
                            self._held_images[pending.key] = remainder
                    self._transfer_pending_files_to_owner(pending, event)
                    pending.policy = policy
                    pending.configured = True
                    pending.state = "active"
                    pending.force_ready = True
                    self._maybe_start_prewarm(pending, prewarm_starter)
                    pending.version += 1
                    pending.wake.set()
                    self._ensure_wake_logged(pending)
                    if self._log_enabled:
                        logger.info(
                            "[CompanionV2] 私聊图片无限防抖凑满上限自动送出 target=%s images=%d",
                            pending.key, len(pending.attachments),
                        )
                    return "active"

                # Timed pure-image debounce: drain any previously held images first.
                if self._prune_expired_held_slot(pending.key, ttl_seconds=hold_ttl) is not None:
                    popped_slot = self._held_images.pop(pending.key, None)
                    if popped_slot is not None:
                        self._prepend_held_slot(pending, popped_slot, event)
                        if sum(1 for part in pending.attachments if _attachment_kind(part) == "Image") >= MAX_INPUT_IMAGES:
                            pending.force_ready = True
                self._transfer_pending_files_to_owner(pending, event)
                pending.policy = policy
                pending.configured = True
                pending.state = "active"
                self._maybe_start_prewarm(pending, prewarm_starter)
                pending.version += 1
                pending.wake.set()
                self._ensure_wake_logged(pending)
                return "active"

            # Text / mixed / reply / forward / face turn: always drain any unexpired held static images.
            if self._prune_expired_held_slot(pending.key, ttl_seconds=hold_ttl) is not None:
                held_slot = self._held_images.pop(pending.key, None)
                if held_slot is not None:
                    carried, _ = self._prepend_held_slot(pending, held_slot, event)
                    if self._log_enabled and carried > 0:
                        logger.info(
                            "[CompanionV2] 私聊暂存图片已随文字并入本轮 target=%s carried_images=%d",
                            pending.key, carried,
                        )
            self._transfer_pending_files_to_owner(pending, event)
            if not policy.text_active:
                self._cancel_prewarm(pending)
                pending.policy = policy
                pending.configured = True
                pending.state = "bypass"
                self._detach(pending)
                pending.wake.set()
                return "bypass"
            pending.policy = policy
            pending.configured = True
            pending.state = "active"
            self._maybe_start_prewarm(pending, prewarm_starter)
            pending.version += 1
            pending.wake.set()
            self._ensure_wake_logged(pending)
            return "active"

    def _maybe_start_prewarm(self, pending: Pending, prewarm_starter) -> None:
        if (
            self._closed
            or not callable(prewarm_starter)
            or pending.prewarm_task is not None
            or pending.prewarm_bundle is not None
        ):
            return
        try:
            coro = prewarm_starter()
            if coro is None:
                return
            task = asyncio.create_task(coro, name=f"companion:debounce-prewarm:{pending.key}")
            self._active_prewarm_tasks.add(task)

            def _capture(done_task: asyncio.Task[Any]) -> None:
                self._active_prewarm_tasks.discard(done_task)
                if done_task.cancelled():
                    return
                try:
                    exc = done_task.exception()
                except Exception:
                    return
                if exc is not None:
                    logger.debug(
                        "[CompanionV2] 防抖期预热任务降级 key=%s error_type=%s",
                        pending.key, type(exc).__name__,
                    )
                    return
                try:
                    pending.prewarm_bundle = done_task.result()
                except Exception:
                    pass

            task.add_done_callback(_capture)
            pending.prewarm_task = task
        except Exception as error:
            logger.debug("[CompanionV2] 防抖期预热启动跳过 error_type=%s", type(error).__name__)

    @staticmethod
    async def harvest_prewarm(reservation, *, timeout: float = 0.05):
        """Return the burst's pre-warmed bundle without blocking past ``timeout``.

        Never swallows an outer caller cancellation (``asyncio.CancelledError``);
        only treats cancellation of the prewarm task itself as a soft miss.
        """
        pending = reservation.pending
        if pending.prewarm_bundle is not None:
            return pending.prewarm_bundle
        task = pending.prewarm_task
        if task is None:
            return None
        if task.done():
            if not task.cancelled():
                try:
                    if task.exception() is None:
                        pending.prewarm_bundle = task.result()
                except Exception:
                    return None
            return pending.prewarm_bundle
        if timeout <= 0:
            return None
        try:
            result = await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
            pending.prewarm_bundle = result
            return result
        except asyncio.TimeoutError:
            return pending.prewarm_bundle
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if (current is not None and callable(getattr(current, "cancelling", None))
                    and current.cancelling() > 0) or not task.cancelled():
                raise
            return pending.prewarm_bundle
        except Exception:
            return pending.prewarm_bundle

    async def wait_for_resolution(self, reservation, event, *, timeout=None):
        """Wait until the latest event installs a policy or releases the burst."""
        pending = reservation.pending
        limit = self._resolution_timeout if timeout is None else timeout
        deadline = (self._clock() + float(limit)) if (limit is not None and limit > 0) else None
        while True:
            remaining = None
            async with self._lock:
                if self._closed or pending.state == "closed":
                    return "closed"
                if pending.state == "collecting":
                    version = pending.version
                    pending.wake.clear()
                    if pending.version != version:
                        continue
                    if deadline is not None:
                        remaining = deadline - self._clock()
                        if remaining <= 0:
                            if self._pending.get(pending.key) is pending:
                                self._pending.pop(pending.key, None)
                            pending.state = "aborted"
                            pending.wake.set()
                            return "aborted"
                elif pending.state == "active":
                    return "active" if (pending.owner_ticket == reservation.ticket
                                         and pending.owner is event) else "superseded"
                elif pending.state == "bypass":
                    if pending.owner_ticket == reservation.ticket and pending.owner is event:
                        return "bypass"
                    return "superseded" if len(pending.entries) > 1 else "bypass"
                else:
                    return pending.state
            try:
                if remaining is None:
                    await pending.wake.wait()
                else:
                    await asyncio.wait_for(pending.wake.wait(), timeout=remaining)
            except asyncio.TimeoutError:
                async with self._lock:
                    if self._closed or pending.state == "closed":
                        return "closed"
                    if pending.state == "collecting":
                        if self._pending.get(pending.key) is pending:
                            self._pending.pop(pending.key, None)
                        pending.state = "aborted"
                        pending.wake.set()
                        return "aborted"
                    if pending.state == "active":
                        return "active" if (pending.owner_ticket == reservation.ticket
                                             and pending.owner is event) else "superseded"
                    if pending.state == "bypass":
                        if pending.owner_ticket == reservation.ticket and pending.owner is event:
                            return "bypass"
                        return "superseded" if len(pending.entries) > 1 else "bypass"
                    return pending.state
            except asyncio.CancelledError:
                raise

    def _semantic_backend(self, policy):
        mode = getattr(policy, "semantic_mode", None)
        if mode is None:
            mode = "onnx" if getattr(policy, "semantic_enabled", False) else "off"
        if mode == "laya":
            return mode, self.laya_semantic
        if mode == "onnx":
            return mode, self.semantic
        return "off", None

    @staticmethod
    async def _run_laya_classifier(
        classifier,
        text: str,
        remaining: float,
        *,
        context,
        input_parts: tuple[str, ...],
        event_ref: str | None,
        recent_dialogue: tuple[dict[str, str], ...],
        elapsed_ms: int,
        input_count: int,
        attachment_kinds: tuple[str, ...],
    ) -> tuple[str | None, bool]:
        """Run Laya classifier and return ``(turn_state | None, fast_path)``."""
        if hasattr(classifier, "classify_turn_state"):
            outcome = await classifier.classify_turn_state(
                text,
                remaining,
                context=context,
                input_parts=input_parts,
                event_ref=event_ref,
                recent_dialogue=recent_dialogue,
                elapsed_ms=elapsed_ms,
                input_count=input_count,
                attachment_kinds=attachment_kinds,
            )
            if not isinstance(outcome, dict):
                return None, False
            return outcome.get("turn_state"), bool(outcome.get("fast_path"))
        decision = await classifier.check_incomplete(
            text,
            remaining,
            context=context,
            input_parts=input_parts,
            event_ref=event_ref,
        )
        if decision is True:
            return "unfinished", False
        if decision is False:
            return "complete", False
        return None, False

    async def wait_for_quiet(self, reservation, event):
        """Wait until this event is still latest after its quiet window.

        When ``semantic_mode == "laya"`` on an ambiguous burst, launches the
        single-head turn completeness check at ``t=0ms`` concurrently with the
        base quiet timer so network latency is completely hidden behind the
        timer (0ms extra critical-path overhead).
        """
        pending = reservation.pending
        judged_version, extended_until = None, 0.0
        parallel_base_deadline = 0.0
        try:
            while True:
                run_onnx = False
                onnx_classifier = None
                onnx_text = ""
                onnx_remaining = 0.0
                collect_parallel = False
                task_to_collect: asyncio.Task[Any] | None = None
                collect_text = ""
                collect_classifier: Any = None
                async with self._lock:
                    if self._closed or pending.state == "closed":
                        return "closed"
                    if pending.state != "active":
                        return pending.state
                    if pending.owner_ticket != reservation.ticket or pending.owner is not event:
                        return "superseded"
                    if not self._is_live(pending):
                        return pending.state
                    if pending.force_ready:
                        return "ready"
                    if self.should_bypass_for_active_runner(
                        event,
                        attachments=pending.attachments,
                        rollback_count=pending.rollback_count,
                    ):
                        self._cancel_parallel_semantic(pending)
                        self._detach(pending)
                        pending.state = "bypass"
                        pending.wake.set()
                        return "bypass"
                    version = pending.version
                    policy = pending.policy
                    if policy is None:
                        return "bypass"
                    base_quiet = self._quiet_for(pending)
                    base_quiet_deadline = pending.latest_received + base_quiet
                    quiet_deadline = base_quiet_deadline
                    if pending.text_started is not None:
                        total_deadline = pending.text_started + policy.total_seconds
                    elif policy.image_wait_seconds is not None:
                        image_total = min(
                            120.0,
                            max(policy.total_seconds, policy.effective_image_wait_seconds * 2.0),
                        )
                        total_deadline = pending.created + image_total
                    else:
                        total_deadline = pending.created + policy.total_seconds
                    if pending.settle_deadline is not None:
                        total_deadline = min(total_deadline, pending.settle_deadline)
                    if judged_version == version:
                        quiet_deadline = max(quiet_deadline, extended_until)
                    now = self._clock()
                    timeout = min(quiet_deadline, total_deadline) - now
                    semantic_eligible = policy.text_active and not pending.is_pure_image_burst
                    semantic_mode, classifier = (
                        self._semantic_backend(policy) if semantic_eligible else ("off", None)
                    )

                    # Layer 1: Fire Laya concurrently at t=0ms alongside the base quiet timer.
                    # Reuse an in-flight/completed task on Pending if combined text is unchanged
                    # (e.g., whitespace-only follow-up) so we never make redundant HTTP calls.
                    # Reserve a semantic slot at launch; refund if local fast-path hits or if a
                    # newer bubble cancels this in-flight task, while bounding total launches
                    # with MAX_SEMANTIC_LAUNCHES_PER_TURN to guard against burst storms.
                    if semantic_mode == "laya":
                        raw_combined = format_forward_debounce_combined_text(pending.entries)
                        combined_text = (
                            raw_combined[-MAX_MERGED_CHARS:]
                            if len(raw_combined) > MAX_MERGED_CHARS
                            else raw_combined
                        ) or self.combined(reservation)
                    else:
                        combined_text = ""
                    if (
                        pending.parallel_semantic_task is not None
                        and (semantic_mode != "laya" or pending.parallel_semantic_text != combined_text)
                    ):
                        self._cancel_parallel_semantic(pending)

                    can_launch_laya = (
                        semantic_mode == "laya"
                        and classifier is not None
                        and judged_version != version
                        and now < total_deadline
                        and not pending.deferral_satisfied
                        and pending.semantic_calls < MAX_SEMANTIC_JUDGMENTS_PER_TURN
                        and pending.semantic_launches < MAX_SEMANTIC_LAUNCHES_PER_TURN
                    )
                    if can_launch_laya:
                        if combined_text == pending.last_judged_text:
                            judged_version = version
                        elif pending.parallel_semantic_task is None:
                            input_parts = (
                                describe_forward_debounce_entries(pending.entries)
                                or tuple(item[1] for item in pending.entries)
                            )
                            attachment_kinds = tuple(_attachment_kind(p) for p in pending.attachments)
                            elapsed_ms = round(max(0.0, (now - pending.created) * 1000))
                            parallel_base_deadline = base_quiet_deadline
                            pending.parallel_semantic_text = combined_text
                            pending.parallel_semantic_classifier = classifier
                            pending.semantic_calls += 1
                            pending.semantic_launches += 1
                            slot_state = {"refunded": False}

                            def _refund_slot(
                                *,
                                refund_launch: bool = False,
                                _pending: Pending = pending,
                                _slot: dict[str, bool] = slot_state,
                            ) -> None:
                                if _slot["refunded"]:
                                    return
                                _slot["refunded"] = True
                                _pending.semantic_calls = max(0, _pending.semantic_calls - 1)
                                if refund_launch:
                                    _pending.semantic_launches = max(0, _pending.semantic_launches - 1)

                            task = asyncio.create_task(
                                self._run_laya_classifier(
                                    classifier,
                                    combined_text,
                                    total_deadline - now,
                                    context=pending.context,
                                    input_parts=input_parts,
                                    event_ref=pending.event_ref,
                                    recent_dialogue=pending.recent_dialogue,
                                    elapsed_ms=elapsed_ms,
                                    input_count=len(pending.entries),
                                    attachment_kinds=attachment_kinds,
                                ),
                                name=f"companion:laya-debounce:{pending.key}",
                            )

                            self._active_semantic_tasks.add(task)

                            def _on_semantic_done(
                                done_task: asyncio.Task[tuple[str | None, bool]],
                                _refund=_refund_slot,
                            ) -> None:
                                self._active_semantic_tasks.discard(done_task)
                                if done_task.cancelled():
                                    _refund(refund_launch=False)
                                    return
                                try:
                                    _, was_fast_path = done_task.result()
                                except Exception:
                                    return
                                if was_fast_path:
                                    _refund(refund_launch=True)

                            task.add_done_callback(_on_semantic_done)
                            pending.parallel_semantic_task = task
                            pending.parallel_semantic_refund = _refund_slot
                        else:
                            parallel_base_deadline = base_quiet_deadline

                    if timeout <= 0:
                        if pending.parallel_semantic_task is not None and judged_version != version:
                            collect_parallel = True
                            task_to_collect = pending.parallel_semantic_task
                            collect_text = pending.parallel_semantic_text or ""
                            collect_classifier = pending.parallel_semantic_classifier
                        elif (
                            semantic_mode == "onnx"
                            and classifier is not None
                            and now < total_deadline
                            and judged_version != version
                            and pending.semantic_calls < MAX_SEMANTIC_JUDGMENTS_PER_TURN
                        ):
                            raw_onnx = format_forward_debounce_combined_text(pending.entries)
                            candidate_text = (
                                (raw_onnx[-MAX_MERGED_CHARS:] if len(raw_onnx) > MAX_MERGED_CHARS else raw_onnx)
                                or self.combined(reservation)
                            )
                            if candidate_text == pending.last_judged_text:
                                judged_version = version
                            else:
                                run_onnx = True
                                onnx_classifier = classifier
                                onnx_text = candidate_text
                                onnx_remaining = total_deadline - now
                        if not collect_parallel and not run_onnx:
                            pending.expired_ready = True
                            return "ready"
                    pending.wake.clear()
                    if pending.version != version:
                        continue

                if collect_parallel and task_to_collect is not None:
                    if not task_to_collect.done():
                        wait_limit = max(0.05, total_deadline - self._clock())
                        wake_waiter = asyncio.create_task(pending.wake.wait())
                        try:
                            done, _ = await asyncio.wait(
                                {task_to_collect, wake_waiter},
                                timeout=wait_limit,
                                return_when=asyncio.FIRST_COMPLETED,
                            )
                            if wake_waiter in done and not task_to_collect.done():
                                # Keep task available on pending if next event has identical combined text.
                                continue
                            if task_to_collect not in done:
                                task_to_collect.cancel()
                                turn_state, fast_path = None, False
                            else:
                                turn_state, fast_path = task_to_collect.result()
                        except asyncio.CancelledError:
                            task_to_collect.cancel()
                            raise
                        except Exception:
                            turn_state, fast_path = None, False
                        finally:
                            if not wake_waiter.done():
                                wake_waiter.cancel()
                    else:
                        try:
                            turn_state, fast_path = task_to_collect.result()
                        except Exception:
                            turn_state, fast_path = None, False

                    async with self._lock:
                        if pending.parallel_semantic_task is task_to_collect:
                            pending.parallel_semantic_task = None
                            pending.parallel_semantic_text = None
                            pending.parallel_semantic_classifier = None
                            pending.parallel_semantic_refund = None
                        if pending.state != "active":
                            continue
                        if collect_text and turn_state is not None:
                            pending.last_judged_text = collect_text
                        if pending.version != version:
                            continue
                        judged_version = version
                        pending.last_judged_text = collect_text
                        if turn_state == "unfinished":
                            ext = min(
                                float(getattr(
                                    collect_classifier,
                                    "unfinished_extension_seconds",
                                    DEFAULT_LAYA_UNFINISHED_EXTENSION_SECONDS,
                                )),
                                float(getattr(
                                    collect_classifier,
                                    "wait_seconds",
                                    DEFAULT_LAYA_UNFINISHED_EXTENSION_SECONDS,
                                )),
                            )
                            extended_until = max(parallel_base_deadline, self._clock()) + ext
                            pending.semantic_extended_until = extended_until
                            action = "wait"
                        elif turn_state == "uncertain":
                            ext = min(
                                float(getattr(
                                    collect_classifier,
                                    "uncertain_extension_seconds",
                                    DEFAULT_LAYA_UNCERTAIN_EXTENSION_SECONDS,
                                )),
                                float(getattr(
                                    collect_classifier,
                                    "wait_seconds",
                                    DEFAULT_LAYA_UNCERTAIN_EXTENSION_SECONDS,
                                )),
                            )
                            extended_until = max(parallel_base_deadline, self._clock()) + ext
                            pending.semantic_extended_until = extended_until
                            action = "wait"
                        else:
                            extended_until = 0.0
                            pending.semantic_extended_until = 0.0
                            action = "reply"
                        if self._log_enabled:
                            logger.info(
                                "私聊语义收口 mode=laya inputs=%d result=%s action=%s",
                                len(pending.entries),
                                turn_state or "fallback",
                                action,
                            )
                    continue

                if run_onnx and onnx_classifier is not None:
                    score_fn = onnx_classifier.score
                    accepts_session_key = False
                    try:
                        import inspect
                        inspect_target = getattr(score_fn, "side_effect", None)
                        if not callable(inspect_target):
                            inspect_target = score_fn
                        params = inspect.signature(inspect_target).parameters
                        accepts_session_key = (
                            "session_key" in params
                            or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
                        )
                    except (TypeError, ValueError):
                        accepts_session_key = False
                    pending.onnx_in_flight = True
                    try:
                        if accepts_session_key:
                            score = await score_fn(onnx_text, onnx_remaining, session_key=pending.key)
                        else:
                            score = await score_fn(onnx_text, onnx_remaining)
                    finally:
                        pending.onnx_in_flight = False
                    incomplete = score is not None and score < onnx_classifier.threshold
                    wait_seconds = onnx_classifier.wait_seconds
                    async with self._lock:
                        if pending.version != version or pending.state != "active":
                            continue
                        judged_version = version
                        pending.last_judged_text = onnx_text
                        pending.semantic_calls += 1
                        extended_until = pending.latest_received + wait_seconds if incomplete else 0.0
                        pending.semantic_extended_until = extended_until
                        if self._log_enabled:
                            logger.info(
                                "私聊语义收口 mode=onnx inputs=%d result=%s action=%s",
                                len(pending.entries),
                                score,
                                "wait" if incomplete else "reply",
                            )
                    continue

                try:
                    await asyncio.wait_for(pending.wake.wait(), timeout=timeout)
                except asyncio.TimeoutError:
                    continue
        except asyncio.CancelledError:
            if pending.owner_ticket == reservation.ticket and pending.owner is event:
                self._cancel_parallel_semantic(pending)
            raise

    async def wait_for_reply_input(self, reservation, event, *, seconds):
        """Keep this burst available while the optional reply decision waits."""
        pending = reservation.pending
        deadline = self._clock() + seconds
        while True:
            if self._closed or pending.state == "closed":
                return "closed"
            if pending.owner_ticket != reservation.ticket or pending.owner is not event:
                return "superseded"
            if not self._is_live(pending) or pending.state != "active":
                return pending.state
            remaining = deadline - self._clock()
            if pending.force_ready or remaining <= 0:
                return "ready"
            pending.wake.clear()
            try:
                await asyncio.wait_for(pending.wake.wait(), timeout=remaining)
            except asyncio.TimeoutError:
                continue

    def release_reply_wait(self, key):
        """Release a waiting burst when an input cannot join its text merge."""
        pending = self._pending.get(key)
        if pending is not None and pending.waiting_for_reply_input:
            self.flush(key)

    async def finish(self, reservation, event):
        """Atomically close the turn only for its latest event."""
        pending = reservation.pending
        async with self._lock:
            if (not self._is_live(pending) or pending.state != "active"
                    or pending.owner_ticket != reservation.ticket
                    or pending.owner is not event or self._closed):
                return None
            self._detach(pending)
            pending.state = "finished"
            self._cancel_parallel_semantic(pending)
            ordered = sorted(zip(pending.tickets, pending.entries), key=lambda item: item[0])
            entries = tuple(entry for _, entry in ordered)
            if pending.wake_logged:
                debounce_log.settled(
                    "private", target=pending.key, inputs=len(entries),
                    followups=max(0, len(entries) - 1),
                    waited_ms=max(0.0, (self._clock() - pending.created) * 1000),
                    timing_text=self._timing(pending),
                )
            return entries

    async def abort(self, reservation, *, event):
        pending = reservation.pending
        async with self._lock:
            if (not self._is_live(pending)
                    or pending.owner_ticket != reservation.ticket or pending.owner is not event):
                return False
            self._cancel_prewarm(pending)
            self._detach(pending)
            if pending.state not in {"finished", "closed"}:
                pending.state = "aborted"
                if pending.wake_logged:
                    debounce_log.cancelled("private", target=pending.key, reason="aborted")
            pending.wake.set()
            return True

    def flush(self, key):
        """End a collecting or active window at the next event-loop turn without dropping it."""
        pending = self._pending.get(key)
        if pending is None or pending.state not in {"active", "collecting"}:
            return False
        pending.force_ready = True
        pending.wake.set()
        return True

    @staticmethod
    def superseded_by_same_event(reservation, event):
        """Whether a stale handler aliases the event object owned by a newer ticket."""
        pending = reservation.pending
        return pending.owner is event and pending.owner_ticket != reservation.ticket

    @staticmethod
    def combined(reservation, entries=None):
        pending = reservation.pending
        items = pending.entries if entries is None else entries
        return merge_texts(item[1] for item in items)

    async def close(self):
        semantic_tasks: list[asyncio.Task[Any]] = []
        async with self._lock:
            self._closed = True
            pending = tuple(self._pending.values())
            self._pending.clear()
            held_slots = tuple(self._held_images.values())
            self._held_images.clear()
            for slot in held_slots:
                for entry in slot.entries:
                    _cleanup_temp_files(entry.temp_files)
            for item in pending:
                sem_task = item.parallel_semantic_task
                if sem_task is not None:
                    semantic_tasks.append(sem_task)
                self._cancel_prewarm(item)
                item.state = "closed"
                item.wake.set()
            prewarm_tasks = tuple(self._active_prewarm_tasks)
            self._active_prewarm_tasks.clear()
            tracked_semantic = tuple(self._active_semantic_tasks)
            self._active_semantic_tasks.clear()
        seen_ids: set[int] = set()
        cancelling: list[asyncio.Task[Any]] = []
        for task in (*prewarm_tasks, *semantic_tasks, *tracked_semantic):
            if task is not None and not task.done() and id(task) not in seen_ids:
                seen_ids.add(id(task))
                cancelling.append(task)
        for task in cancelling:
            cancelling_count = getattr(task, "cancelling", None)
            if not (callable(cancelling_count) and cancelling_count() > 0):
                task.cancel()
        if cancelling:
            await asyncio.wait(cancelling, timeout=0.5)
        if self.semantic is not None:
            aclose = getattr(self.semantic, "aclose", None)
            if callable(aclose):
                await aclose()
            else:
                self.semantic.close()
        if self.laya_semantic is not None:
            self.laya_semantic.close()


class PrivateDeliveryDedup:
    """Suppress a repeated delivery of the same native message id.

    AstrBot can emit one platform message more than once (adapter reconnect,
    duplicate acknowledgement, or a file upload event arriving beside the
    message event).  The private text debounce is not a substitute: media and
    file messages do not enter it, and the duplicate can arrive while the first
    reply is still running.  Keys are scoped per target and expire quickly, so
    a deliberate re-send later still reaches the model.
    """

    def __init__(self, ttl_seconds=120.0, limit=512, *, clock=time.monotonic):
        if type(ttl_seconds) not in (int, float) or ttl_seconds <= 0:
            raise ValueError("dedup window must be positive")
        if type(limit) is not int or limit <= 0:
            raise ValueError("dedup limit must be a positive integer")
        self.ttl_seconds = float(ttl_seconds)
        self.limit = limit
        self._clock = clock
        self._seen: dict[tuple[str, str], float] = {}

    def duplicate(self, key: tuple[str, str]) -> bool:
        """Record one delivery and report whether it is already in the window."""
        now = self._clock()
        previous = self._seen.get(key)
        if previous is not None and now - previous < self.ttl_seconds:
            return True
        if len(self._seen) >= self.limit:
            self._prune(now)
            if len(self._seen) >= self.limit:
                oldest = min(self._seen, key=self._seen.get)
                self._seen.pop(oldest, None)
        self._seen[key] = now
        return False

    def _prune(self, now: float) -> None:
        expired = [key for key, at in self._seen.items() if now - at >= self.ttl_seconds]
        for key in expired:
            del self._seen[key]
