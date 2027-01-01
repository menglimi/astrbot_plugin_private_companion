"""Apply captured V2 group reply decorations at AstrBot's send boundary."""

import asyncio
from collections import OrderedDict, deque
from collections.abc import Mapping
from datetime import datetime, timezone
import logging
import re
import time
from typing import Any

from astrbot.core.message.components import At, AtAll, Image, Plain, Record, Reply
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.conversation.group_view_rhythm import (
    resolve_short_message_alias,
    should_attach_probabilistic_quote,
)
from companion_v2.conversation.outbound_plan import outbound_plan, resolve_reply_quote_policy
from companion_v2.conversation.passive_cadence import SameTargetReplyTracker as _SameTargetReplyTracker
from companion_v2.conversation.peer_echo_breaker import PeerEchoLoopBreaker as _PeerEchoLoopBreaker
from companion_v2.delivery.components import order_rank
from companion_v2.delivery.plan import account_id_is_valid
from companion_v2.execution.models import TaskError
from companion_v2.expression.post_reply_sticker import (
    DEFAULT_POST_REPLY_STICKER_CONTEXT_BORROW_ENABLED,
    DEFAULT_POST_REPLY_STICKER_MIN_SCORE,
    DEFAULT_POST_REPLY_STICKER_PLACEMENT_MODE,
    DEFAULT_POST_REPLY_STICKER_PROBABILITY,
    GroupStickerBorrowBuffer,
    PostReplyStickerDecision,
    PostReplyStickerMatcher,
    normalize_post_reply_sticker_placement_mode,
)
from companion_v2.expression.sticker_aesthetic_gate import (
    DEFAULT_POST_REPLY_STICKER_AESTHETIC_GATE_ENABLED,
    DEFAULT_POST_REPLY_STICKER_AESTHETIC_MIN_ALIGNMENT,
    filter_aesthetically_aligned_borrowed_stickers,
)
from companion_v2.foundation.refs import ScopeKind
from .core_reply import CORE_REPLY_CONTEXT_EXTRA, sent_core_text
from .core_reply_presentation import CONTROL_TYPES


logger = logging.getLogger(__name__)
MEMORY_OUTGOING_SEGMENTS_EXTRA = "_memory_outgoing_segments"
GROUP_SCROLL_KEY_EXTRA = "_companion_v2_group_scroll_key"
GROUP_INBOUND_SEQ_EXTRA = "_companion_v2_group_inbound_seq"
GROUP_INBOUND_MONOTONIC_EXTRA = "_companion_v2_group_inbound_monotonic"
DEFAULT_GROUP_AUTO_QUOTE_DISTANCE_THRESHOLD = 2
DEFAULT_GROUP_AUTO_QUOTE_ELAPSED_SECONDS = 25.0
DEFAULT_CLARITY_FORCE_QUOTE_DISTANCE = 8
DEFAULT_CLARITY_FORCE_QUOTE_ELAPSED_SECONDS = 60.0
DEFAULT_PREV_SELF_LIFT_DISTANCE = 3
RECOMMENDED_GROUP_AUTO_QUOTE_POLICY = "smart_pushed"
GROUP_AUTO_QUOTE_POLICIES = frozenset(("smart_pushed", "probabilistic", "auto", "always", "never"))
_SCROLL_TRACKER_MAX_GROUPS = 512

# Purely structural skip protocol controls (Message #46 design lock-in):
# NEVER inspect, regex-match, or censor free-form natural-language prose or RP
# inner monologue (内心戏). Only exact standalone protocol sentinels or exact
# standalone ``<pc_reply action="skip"/>`` control tags are recognized as skip.
STRUCTURAL_SKIP_SENTINELS = frozenset({"<pc_skip/>", "<pc_skip></pc_skip>", "[[PC_SKIP]]"})
_STANDALONE_STRUCTURAL_SKIP_TAG_RE = re.compile(
    r"""^\s*<pc_reply\b[^>]*\b(?:action|mode)\s*=\s*["']skip["'][^>]*(?:/>|>\s*</pc_reply>)\s*$""",
    re.IGNORECASE,
)
_LEADING_MESSAGE_ALIAS_RE = re.compile(r"^\s*\[(m[1-9]\d{0,2})\](?:\s+|$)")


def is_structural_skip_control(text: str | None) -> bool:
    """Return True ONLY when the entire stripped output is an exact structural skip sentinel/tag.

    Natural-language prose and RP inner monologue (even mentioning waiting,
    staying quiet, or internal thoughts) ALWAYS return False.
    """
    if not isinstance(text, str):
        return False
    stripped = text.strip()
    if not stripped:
        return False
    if stripped in STRUCTURAL_SKIP_SENTINELS:
        return True
    return bool(_STANDALONE_STRUCTURAL_SKIP_TAG_RE.match(stripped))


class GroupScrollDistanceTracker:
    """Monotonic per-group message counter and speaker history for adaptive quoting.

    Tracks both how many newer group messages have arrived since a target message
    entered the pipeline and whether any other participant spoke in between, so
    group replies reliably attach ``Reply(id)`` whenever clarity requires it.
    """

    def __init__(self, *, max_groups: int = _SCROLL_TRACKER_MAX_GROUPS, history_limit: int = 128) -> None:
        self._max_groups = max(16, int(max_groups))
        self._history_limit = max(16, int(history_limit))
        self._seqs: OrderedDict[str, int] = OrderedDict()
        self._history: dict[str, deque[tuple[int, str, bool]]] = {}
        self._snippets: dict[str, deque[dict[str, Any]]] = {}
        self._message_seqs: dict[str, OrderedDict[str, int]] = {}

    def observe_message(
        self,
        group_key: str,
        *,
        message_id: str = "",
        sender_id: str = "",
        is_bot: bool = False,
        now=None,
        text: str = "",
        display_name: str = "",
    ) -> int:
        key = str(group_key or "").strip()
        if not key:
            return 0
        mid = str(message_id or "").strip()
        msg_map = self._message_seqs.get(key)
        if msg_map is None:
            msg_map = OrderedDict()
            self._message_seqs[key] = msg_map
        if mid and mid in msg_map:
            return msg_map[mid]
        seq = self._seqs.get(key, 0) + 1
        self._seqs[key] = seq
        self._seqs.move_to_end(key)
        if mid:
            msg_map[mid] = seq
            if len(msg_map) > self._history_limit:
                msg_map.popitem(last=False)
        history = self._history.get(key)
        if history is None:
            history = deque(maxlen=self._history_limit)
            self._history[key] = history
        history.append((seq, str(sender_id or "").strip(), bool(is_bot)))
        snippets = self._snippets.get(key)
        if snippets is None:
            snippets = deque(maxlen=self._history_limit)
            self._snippets[key] = snippets
        clean_text = " ".join(str(text or "").split()).strip()[:240]
        clean_name = " ".join(str(display_name or "").split()).strip()[:48]
        ts = time.monotonic() if now is None else now
        snippets.append(
            {
                "seq": seq,
                "speaker_id": str(sender_id or "").strip(),
                "display_name": clean_name,
                "text": clean_text,
                "is_bot": bool(is_bot),
                "monotonic_ts": float(ts) if isinstance(ts, (int, float)) else time.monotonic(),
            }
        )
        while len(self._seqs) > self._max_groups:
            evicted_key, _ = self._seqs.popitem(last=False)
            self._history.pop(evicted_key, None)
            self._snippets.pop(evicted_key, None)
            self._message_seqs.pop(evicted_key, None)
        return seq

    def message(self, group_key: str, message_id: str) -> int | None:
        key = str(group_key or "").strip()
        mid = str(message_id or "").strip()
        if not key or not mid:
            return None
        msg_map = self._message_seqs.get(key)
        return msg_map.get(mid) if msg_map else None

    def new_human_messages_since(
        self,
        group_key: str,
        *,
        inbound_seq: int,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        """Return bounded non-bot messages observed strictly after ``inbound_seq``."""
        key = str(group_key or "").strip()
        if not key or inbound_seq <= 0:
            return []
        snippets = self._snippets.get(key)
        if not snippets:
            return []
        out = [
            {
                "speaker_id": item["speaker_id"],
                "display_name": item["display_name"] or item["speaker_id"],
                "text": item["text"],
            }
            for item in snippets
            if item["seq"] > inbound_seq and not item["is_bot"] and item["text"]
        ]
        return out[-max(1, int(limit)):]

    def current_seq(self, group_key: str) -> int:
        key = str(group_key or "").strip()
        return self._seqs.get(key, 0) if key else 0

    def distance_since(self, group_key: str, inbound_seq: int) -> int:
        if not group_key or inbound_seq <= 0:
            return 0
        current = self.current_seq(group_key)
        return max(0, current - int(inbound_seq))

    def has_intervening_other_speaker(
        self,
        group_key: str,
        *,
        inbound_seq: int,
        target_sender_id: str = "",
    ) -> bool:
        """Return True when any non-bot message from another speaker arrived after ``inbound_seq``."""
        key = str(group_key or "").strip()
        if not key or inbound_seq <= 0:
            return False
        current = self.current_seq(key)
        if current <= inbound_seq:
            return False
        history = self._history.get(key)
        if not history:
            return False
        # If more than history_limit messages scrolled past, conservatively treat as intervened.
        if history[0][0] > inbound_seq + 1:
            return True
        normalized_target = str(target_sender_id or "").strip()
        for seq, sender, is_bot in history:
            if seq <= inbound_seq or is_bot:
                continue
            if not normalized_target or not sender or sender != normalized_target:
                return True
        return False

    def clear(self) -> None:
        self._seqs.clear()
        self._history.clear()
        self._snippets.clear()
        self._message_seqs.clear()


_GROUP_SCROLL_TRACKER = GroupScrollDistanceTracker()

_SAME_TARGET_REPLY_TRACKER = _SameTargetReplyTracker()
_PEER_ECHO_LOOP_BREAKER = _PeerEchoLoopBreaker()
_BOUND_HOST_ECHO_BREAKER_REF: Any = None


def peer_echo_loop_breaker(application: Any = None, prepared: Mapping[str, Any] | None = None) -> _PeerEchoLoopBreaker:
    """Return the unified pure-domain peer-bot echo loop breaker for *application* (or module fallback)."""
    global _BOUND_HOST_ECHO_BREAKER_REF
    app = application
    if app is None and isinstance(prepared, Mapping):
        app = prepared.get("application")
    admission = getattr(getattr(getattr(app, "tools", None), "group_participation", None), "admission", None)
    breaker = getattr(admission, "echo_breaker", None)
    if breaker is not None:
        import weakref
        prev_bound = _BOUND_HOST_ECHO_BREAKER_REF() if _BOUND_HOST_ECHO_BREAKER_REF is not None else None
        if prev_bound is not breaker:
            early_peers = _PEER_ECHO_LOOP_BREAKER.known_peer_bot_ids()
            if early_peers:
                breaker.register_peer_bot_ids(early_peers)
            try:
                _BOUND_HOST_ECHO_BREAKER_REF = weakref.ref(breaker)
            except TypeError:
                _BOUND_HOST_ECHO_BREAKER_REF = None
        return breaker
    if _BOUND_HOST_ECHO_BREAKER_REF is not None:
        bound = _BOUND_HOST_ECHO_BREAKER_REF()
        if bound is not None:
            return bound
    return _PEER_ECHO_LOOP_BREAKER


def collect_host_peer_bot_ids(
    native_context: Any,
    *,
    exclude_self_id: str = "",
    breaker: _PeerEchoLoopBreaker | None = None,
) -> frozenset[str]:
    """Automatically collect self IDs of other bot adapters on the same AstrBot host."""
    own = str(exclude_self_id or "").strip()
    # Refuse to register when own self ID is unknown so this bot never self-flags as a peer bot.
    if native_context is None or not own:
        return frozenset()
    found: set[str] = set()
    platforms = ()
    pm = getattr(native_context, "platform_manager", None)
    if pm is not None:
        get_insts = getattr(pm, "get_insts", None)
        if callable(get_insts):
            try:
                platforms = tuple(get_insts() or ())
            except Exception:
                platforms = ()
    for plat in platforms:
        candidates = []
        for attr in ("self_id", "bot_self_id", "account_id"):
            val = getattr(plat, attr, None)
            if val is not None and str(val).strip():
                candidates.append(str(val).strip())
        meta = plat.meta() if callable(getattr(plat, "meta", None)) else getattr(plat, "meta", None)
        for attr in ("self_id", "id"):
            val = getattr(meta, attr, None) if meta is not None else None
            if val is not None and str(val).strip().isdigit():
                candidates.append(str(val).strip())
        client = getattr(plat, "bot", None) or getattr(plat, "client", None)
        wsr_map = getattr(client, "_wsr_api_clients", None)
        if isinstance(wsr_map, Mapping):
            for k in wsr_map.keys():
                if str(k).strip():
                    candidates.append(str(k).strip())
        for cid in candidates:
            if cid and cid != own:
                found.add(cid)
    if found:
        target_breaker = breaker if breaker is not None else peer_echo_loop_breaker()
        target_breaker.register_peer_bot_ids(found)
    return frozenset(found)


def _event_sender_platform_is_bot(event: Any) -> bool:
    msg_obj = getattr(event, "message_obj", None)
    sender = getattr(msg_obj, "sender", None)
    if sender is None:
        return False
    if isinstance(sender, Mapping):
        return sender.get("is_bot") is True
    return getattr(sender, "is_bot", False) is True


def _extract_rich_send_media_source(entry: Any) -> str:
    if isinstance(entry, str):
        return entry.strip()
    if isinstance(entry, Mapping):
        candidates = (
            entry.get("file_path"),
            entry.get("path"),
            entry.get("url"),
            entry.get("file"),
        )
    else:
        candidates = (
            getattr(entry, "file_path", ""),
            getattr(entry, "url", ""),
            getattr(entry, "path", ""),
            getattr(entry, "file", ""),
        )
    for raw in candidates:
        text = str(raw or "").strip()
        if text:
            return text
    return ""


def _resolve_rich_send_image(ref: str, mapping: Any) -> Image | None:
    if not isinstance(mapping, Mapping):
        return None
    entry = mapping.get(ref)
    if entry is None:
        return None
    if isinstance(entry, Image):
        return entry
    path = _extract_rich_send_media_source(entry)
    if not path:
        return None
    if path.startswith(("http://", "https://")):
        return Image.fromURL(path)
    return Image.fromFileSystem(path)


def _is_rich_send_orchestrator_enabled(prepared: Mapping[str, Any] | None) -> bool:
    if not isinstance(prepared, Mapping):
        return False
    outbound = prepared.get("outbound_settings")
    if isinstance(outbound, Mapping) and outbound.get("rich_send_orchestrator_enabled") is True:
        return True
    pres = prepared.get("presentation_settings")
    if isinstance(pres, Mapping) and pres.get("rich_send_orchestrator_enabled") is True:
        return True
    return False


def start_core_reply_rich_send_orchestrator(
    event,
    req=None,
    *,
    application=None,
    invoker=None,
    timeout_seconds: float | None = None,
):
    """Launch default-OFF hot-prefix parallel rich-send orchestration without mutating ``req``."""
    getter = getattr(event, "get_extra", None)
    core = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    if not isinstance(core, dict):
        return None
    prepared = core.get("prepared")
    if not isinstance(prepared, Mapping) or not _is_rich_send_orchestrator_enabled(prepared):
        return None
    if core.get("_rich_send_plan") is not None or core.get("_rich_send_plan_task") is not None:
        return core.get("_rich_send_plan_task")

    from companion_v2.conversation.rich_send_orchestrator import (
        DEFAULT_RICH_SEND_TIMEOUT_SECONDS,
        HotPrefixRichSendOrchestrator,
        HotPrefixSnapshot,
    )

    alias_map = prepared.get("message_alias_map")
    alias_meta = prepared.get("message_alias_meta")
    valid_aliases = tuple(
        str(k).strip() for k in (alias_map.keys() if isinstance(alias_map, Mapping) else ())
        if str(k).strip()
    )
    member_ids: list[str] = []
    if isinstance(alias_meta, Mapping):
        for entry in alias_meta.values():
            if isinstance(entry, Mapping):
                sid = str(entry.get("speaker_id") or "").strip()
                if sid and sid not in member_ids:
                    member_ids.append(sid)
    native = prepared.get("native_input")
    cur_sid = str(getattr(getattr(native, "principal", None), "native_account_id", "") or "").strip()
    if cur_sid and cur_sid not in member_ids:
        member_ids.append(cur_sid)

    emoji_map: dict[str, Any] = dict(core.get("_rich_send_emoji_map") or {})
    if prepared.get("channel") == "group":
        borrow_key = _group_borrow_scope_key(event, prepared)
        if borrow_key:
            try:
                recent_entries = _GROUP_STICKER_BORROW_BUFFER.recent(borrow_key)
                for idx, item in enumerate(recent_entries[:8]):
                    item_source = _extract_rich_send_media_source(item)
                    if item_source:
                        ref = f"sticker:borrow_{idx}"
                        emoji_map.setdefault(ref, item_source)
            except Exception:
                pass
    pic_map: dict[str, Any] = dict(core.get("_rich_send_pic_map") or {})
    pending_imgs = core.get("_pending_auto_send_images")
    if isinstance(pending_imgs, list):
        for idx, img in enumerate(pending_imgs[:8]):
            pic_map.setdefault(f"tool_result:auto_send:{idx}", img)

    core["_rich_send_emoji_map"] = emoji_map
    core["_rich_send_pic_map"] = pic_map

    resolved_invoker = (
        invoker
        or core.get("_rich_send_invoker")
        or prepared.get("_rich_send_invoker")
        or getattr(application, "rich_send_invoker", None)
    )
    if not callable(resolved_invoker):
        return None

    system_prompt = str(getattr(req, "system_prompt", "") or "") if req is not None else ""
    raw_contexts = getattr(req, "contexts", None) if req is not None else None
    messages = [
        {"role": str(m.get("role") or ""), "content": str(m.get("content") or "")}
        for m in (raw_contexts or ())
        if isinstance(m, Mapping)
    ]
    model_id = str(getattr(req, "model", "") or "") if req is not None else ""
    snapshot = HotPrefixSnapshot.capture(
        system_prompt=system_prompt,
        messages=messages,
        model_id=model_id,
    )
    orchestrator = HotPrefixRichSendOrchestrator(
        enabled=True,
        timeout_seconds=DEFAULT_RICH_SEND_TIMEOUT_SECONDS if timeout_seconds is None else float(timeout_seconds),
    )

    async def _run_plan():
        plan = await orchestrator.plan_parallel(
            snapshot=snapshot,
            invoker=resolved_invoker,
            valid_aliases=valid_aliases,
            valid_member_ids=tuple(member_ids),
            valid_emoji_refs=tuple(emoji_map.keys()),
            valid_pic_refs=tuple(pic_map.keys()),
        )
        core["_rich_send_plan"] = plan
        return plan

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None
    task = loop.create_task(_run_plan(), name="companion-v2:rich-send-orchestrator")
    core["_rich_send_plan_task"] = task
    return task


async def await_core_reply_rich_send_plan(
    event,
    *,
    core: dict[str, Any] | None = None,
    timeout_seconds: float = 0.5,
):
    """Collect a parallel rich-send plan before bubble 1 (always fails open)."""
    active_core = core if isinstance(core, dict) else (
        event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(getattr(event, "get_extra", None)) else None
    )
    if not isinstance(active_core, dict):
        return None
    if active_core.get("_rich_send_plan") is not None:
        return active_core.get("_rich_send_plan")
    task = active_core.get("_rich_send_plan_task")
    if task is None:
        return None
    try:
        plan = await asyncio.wait_for(asyncio.shield(task), timeout=max(0.05, float(timeout_seconds)))
        active_core["_rich_send_plan"] = plan
        return plan
    except Exception:
        return active_core.get("_rich_send_plan")


def same_target_reply_tracker() -> _SameTargetReplyTracker:
    """Return the process-wide bounded tracker for same-target anti-repeat reminders."""
    return _SAME_TARGET_REPLY_TRACKER


def record_same_target_reply_confirmed(
    event,
    text: str,
    *,
    anchor_id: str = "",
) -> bool:
    """Record confirmed outbound text for same-target anti-repeat only when opted in.

    Aggregates multi-bubble replies sent for the same ``(scope_key, target_id)``
    within the turn instead of overwriting earlier bubbles with only the last one.
    """
    cleaned = str(text or "").strip()
    if not cleaned:
        return False
    getter = getattr(event, "get_extra", None)
    core = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
    prepared = core.get("prepared") if isinstance(core, Mapping) else None
    if not isinstance(prepared, Mapping):
        return False
    outbound = prepared.get("outbound_settings")
    pres = prepared.get("presentation_settings")
    enabled = bool(
        (isinstance(outbound, Mapping) and outbound.get("same_target_antirepeat_enabled") is True)
        or (isinstance(pres, Mapping) and pres.get("same_target_antirepeat_enabled") is True)
    )
    if not enabled:
        return False
    pending_anchor = core.get("_same_target_pending_anchor") if isinstance(core, Mapping) else None
    scope_key = ""
    target_id = str(anchor_id or "").strip()
    if isinstance(pending_anchor, tuple) and len(pending_anchor) == 2:
        scope_key = str(pending_anchor[0] or "").strip()
        if not target_id:
            target_id = str(pending_anchor[1] or "").strip()
    if not scope_key:
        scope_key = _group_scroll_key(event, prepared) or str(getattr(event, "unified_msg_origin", "") or "")
    if not target_id:
        target_id = str(prepared.get("event_id") or "").strip()
    if not (scope_key and target_id):
        return False
    aggregated = cleaned
    if isinstance(core, dict):
        sent_by_target = core.setdefault("_same_target_sent_bubbles", {})
        if isinstance(sent_by_target, dict):
            key = (scope_key, target_id)
            parts = sent_by_target.setdefault(key, [])
            if isinstance(parts, list):
                parts.append(cleaned)
                aggregated = " ".join(parts)
    _SAME_TARGET_REPLY_TRACKER.record(scope_key, target_id, aggregated)
    return True


def group_scroll_distance_tracker() -> GroupScrollDistanceTracker:
    """Return the process-wide bounded group scroll-distance tracker."""
    return _GROUP_SCROLL_TRACKER


def _group_scope_key(context):
    scope = getattr(context, "scope", None)
    binding = getattr(context, "role_binding", None)
    role = getattr(getattr(binding, "role", None), "subject_id", None)
    if not scope or not role:
        return ""
    identifiers = tuple(getattr(scope, field, None) for field in (
        "installation_id", "platform", "bot_id", "account_id", "native_scope_id",
    ))
    revision = getattr(binding, "revision", None)
    if not all(identifiers) or revision is None:
        return ""
    return repr((*identifiers, role, revision))


def observe_group_arrival(event, context, message_id, received_at, *, application: Any = None):
    """Bind a platform message to its authenticated group and persona once."""
    key = _group_scope_key(context)
    if not key or not message_id:
        return
    sender_id = str(event.get_sender_id() or "").strip()
    is_bot = sender_id == str(context.scope.account_id)
    raw_text = str(getattr(event, "message_str", "") or "").strip()
    sender_name = ""
    name_getter = getattr(event, "get_sender_name", None)
    if callable(name_getter):
        try:
            sender_name = str(name_getter() or "").strip()
        except Exception:
            sender_name = ""
    seq = _GROUP_SCROLL_TRACKER.observe_message(
        key,
        message_id=str(message_id),
        sender_id=sender_id,
        is_bot=is_bot,
        now=received_at,
        text=raw_text,
        display_name=sender_name,
    )
    event.set_extra(GROUP_SCROLL_KEY_EXTRA, key)
    event.set_extra(GROUP_INBOUND_SEQ_EXTRA, seq)
    event.set_extra(
        GROUP_INBOUND_MONOTONIC_EXTRA,
        float(received_at) if isinstance(received_at, (int, float)) else time.monotonic(),
    )
    if not is_bot:
        addressed_bot = False
        try:
            from .group_admission import group_trigger_facts
            tf = group_trigger_facts(event, str(context.scope.account_id))
            addressed_bot = bool(
                tf.get("mentioned")
                or (
                    not tf.get("mentions_others")
                    and not tf.get("quoted_other")
                    and (tf.get("quoted_bot") or tf.get("native_wakeup"))
                )
            )
        except Exception:
            addressed_bot = False
        core_ref = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(getattr(event, "get_extra", None)) else None
        app_ref = application or (core_ref.get("application") if isinstance(core_ref, Mapping) else None)
        breaker = peer_echo_loop_breaker(app_ref)
        native_ctx = getattr(app_ref, "context", None) or (core_ref.get("astrbot_context") if isinstance(core_ref, Mapping) else None)
        if native_ctx is not None:
            collect_host_peer_bot_ids(native_ctx, exclude_self_id=str(context.scope.account_id), breaker=breaker)
        extra_peers: Any = ()
        if isinstance(core_ref, Mapping):
            prep_ref = core_ref.get("prepared")
            if isinstance(prep_ref, Mapping):
                extra_peers = prep_ref.get("peer_bot_ids") or ()
        if not extra_peers:
            raw_app_cfg = getattr(app_ref, "config", None)
            if isinstance(raw_app_cfg, Mapping):
                rt_app_cfg = raw_app_cfg.get("runtime")
                if isinstance(rt_app_cfg, Mapping):
                    extra_peers = rt_app_cfg.get("group_peer_bot_ids") or ()
        if hasattr(received_at, "timestamp"):
            obs_ts = float(received_at.timestamp())
        elif isinstance(received_at, (int, float)):
            obs_ts = float(received_at)
        else:
            obs_ts = time.time()
        breaker.observe_member_message(
            key,
            sender_id,
            now=obs_ts,
            addressed_bot=addressed_bot,
            is_known_peer_bot=_event_sender_platform_is_bot(event),
            extra_peer_ids=extra_peers,
            event_id=str(message_id),
        )
        try:
            _observe_inbound_group_stickers(event, context, key, now=received_at)
        except Exception:
            pass


def _group_scroll_key(event, prepared):
    if isinstance(prepared, Mapping):
        key = _group_scope_key(prepared.get("context")) or prepared.get("group_scroll_key")
        if key:
            return key
    getter = getattr(event, "get_extra", None)
    key = getter(GROUP_SCROLL_KEY_EXTRA) if callable(getter) else None
    return key or str(getattr(event, "unified_msg_origin", "") or "").strip()


def observe_group_scroll_bot_send(event, prepared, message_id) -> None:
    """Record a delayed bot bubble (e.g. post-reply sticker) on the scroll tracker only."""
    if message_id and isinstance(prepared, Mapping) and prepared.get("channel") == "group":
        gkey = _group_scroll_key(event, prepared)
        if gkey:
            _GROUP_SCROLL_TRACKER.observe_message(
                gkey,
                message_id=str(message_id),
                is_bot=True,
            )


def observe_group_send(event, state, message_id, *, now: datetime | None = None):
    prepared = state.get("prepared")
    if message_id and isinstance(prepared, Mapping) and prepared.get("channel") == "group":
        gkey = _group_scroll_key(event, prepared)
        _GROUP_SCROLL_TRACKER.observe_message(
            gkey,
            message_id=str(message_id),
            is_bot=True,
        )
        target_sender = ""
        native = prepared.get("native_input")
        if native is not None:
            target_sender = str(getattr(getattr(native, "principal", None), "native_account_id", "") or "").strip()
        if not target_sender and callable(getattr(event, "get_sender_id", None)):
            try:
                target_sender = str(event.get_sender_id() or "").strip()
            except Exception:
                target_sender = ""
        breaker = peer_echo_loop_breaker(state.get("application"), prepared)
        if now is not None and hasattr(now, "timestamp"):
            echo_now = float(now.timestamp())
        elif isinstance(now, (int, float)):
            echo_now = float(now)
        else:
            echo_now = time.time()
        breaker.observe_bot_reply(gkey, target_sender, now=echo_now)


def _has_intervening_other_speaker(event, prepared, *, target_sender_id: str = "") -> bool:
    """Return True when any other human group member spoke after the target message arrived."""
    if isinstance(prepared, Mapping):
        explicit = prepared.get("intervening_other_speaker")
        if isinstance(explicit, bool):
            return explicit
    getter = getattr(event, "get_extra", None)
    inbound_seq = (
        prepared.get("group_inbound_seq")
        if isinstance(prepared, Mapping) and type(prepared.get("group_inbound_seq")) is int
        else (getter(GROUP_INBOUND_SEQ_EXTRA) if callable(getter) else None)
    )
    if type(inbound_seq) is not int or inbound_seq <= 0:
        return False
    group_key = _group_scroll_key(event, prepared)
    if not group_key:
        return False
    resolved_target = str(target_sender_id or "").strip()
    if not resolved_target and isinstance(prepared, Mapping):
        native = prepared.get("native_input")
        resolved_target = str(getattr(getattr(native, "principal", None), "native_account_id", "") or "").strip()
    if not resolved_target:
        sender_getter = getattr(event, "get_sender_id", None)
        if callable(sender_getter):
            try:
                resolved_target = str(sender_getter() or "").strip()
            except Exception:
                resolved_target = ""
    return _GROUP_SCROLL_TRACKER.has_intervening_other_speaker(
        group_key,
        inbound_seq=inbound_seq,
        target_sender_id=resolved_target,
    )
def _resolve_scrolled_distance_and_elapsed(event, prepared, *, now: float | None = None) -> tuple[int, float]:
    """Compute how many group messages scrolled past and elapsed seconds since arrival."""
    scrolled = 0
    elapsed = 0.0
    if isinstance(prepared, Mapping):
        explicit_scrolled = prepared.get("scrolled_count")
        if type(explicit_scrolled) is int and explicit_scrolled > 0:
            scrolled = explicit_scrolled
        explicit_elapsed = prepared.get("elapsed_seconds")
        if type(explicit_elapsed) in (int, float) and explicit_elapsed > 0:
            elapsed = float(explicit_elapsed)
    getter = getattr(event, "get_extra", None)
    if scrolled == 0:
        inbound_seq = (
            prepared.get("group_inbound_seq")
            if isinstance(prepared, Mapping) and type(prepared.get("group_inbound_seq")) is int
            else (getter(GROUP_INBOUND_SEQ_EXTRA) if callable(getter) else None)
        )
        group_key = ""
        if isinstance(prepared, Mapping):
            group_key = str(prepared.get("group_scroll_key") or "").strip()
        if not group_key:
            group_key = str(getattr(event, "unified_msg_origin", "") or "").strip()
        if type(inbound_seq) is int and inbound_seq > 0 and group_key:
            scrolled = _GROUP_SCROLL_TRACKER.distance_since(group_key, inbound_seq)
    if elapsed <= 0.0:
        inbound_ts = (
            prepared.get("group_inbound_monotonic")
            if isinstance(prepared, Mapping) and type(prepared.get("group_inbound_monotonic")) in (int, float)
            else (getter(GROUP_INBOUND_MONOTONIC_EXTRA) if callable(getter) else None)
        )
        if type(inbound_ts) in (int, float) and inbound_ts > 0:
            current_ts = time.monotonic() if now is None else float(now)
            elapsed = max(0.0, current_ts - float(inbound_ts))
    return scrolled, elapsed


def resolve_multitarget_route(bundle, attrs):
    """Validate a ``<pc_reply>`` header against the turn's immutable slot whitelist.

    Returns a route dict with ``valid=True`` and exact ``(slot, sender_id, quote_msg_id)``
    only when matched against a live, non-recalled whitelist slot. Forged/unknown slots
    or untagged blocks inside a multi-target turn degrade safely with ``valid=False`` so
    no wrong ``Reply(id)`` or ``At(qq)`` can ever be attached.
    """
    has_bundle = isinstance(bundle, Mapping) and bool(bundle.get("slots"))
    if attrs is None:
        if has_bundle:
            return {
                "valid": False,
                "untagged_multitarget": True,
                "slot": "",
                "sender_id": "",
                "quote_msg_id": "",
            }
        return None
    if not has_bundle:
        parsed_single = attrs if isinstance(attrs, Mapping) else {}
        if str(parsed_single.get("action") or parsed_single.get("mode") or "").strip().lower() == "skip":
            return {
                "valid": False,
                "structural_skip": True,
                "slot": "",
                "sender_id": "",
                "quote_msg_id": "",
            }
        slot_label = str((attrs or {}).get("slot") or (attrs or {}).get("to") or "").strip()
        logger.warning(
            "[CompanionV2] 群聊单目标回复出现未声明的 <pc_reply> 槽位，已降级纯文本防误引用 slot=%s",
            slot_label or "-",
        )
        return {
            "valid": False,
            "slot": slot_label,
            "sender_id": "",
            "quote_msg_id": "",
        }
    slot_map = bundle.get("slot_map") if isinstance(bundle.get("slot_map"), Mapping) else {}
    slots = tuple(bundle.get("slots") or ())
    parsed = attrs if isinstance(attrs, Mapping) else {}
    if str(parsed.get("action") or parsed.get("mode") or "").strip().lower() == "skip":
        return {
            "valid": False,
            "structural_skip": True,
            "slot": str(parsed.get("slot") or "").strip(),
            "sender_id": "",
            "quote_msg_id": "",
        }
    slot_key = str(parsed.get("slot") or "").strip()
    matched = None
    recalled_match = None
    if slot_key:
        candidate = slot_map.get(slot_key)
        if isinstance(candidate, Mapping):
            if candidate.get("recalled"):
                recalled_match = candidate
            else:
                matched = candidate
    else:
        to_id = str(parsed.get("to") or "").strip()
        quote_id = str(parsed.get("quote") or "").strip()
        alias_map = bundle.get("message_alias_map") if isinstance(bundle.get("message_alias_map"), Mapping) else None
        alias_meta = bundle.get("message_alias_meta") if isinstance(bundle.get("message_alias_meta"), Mapping) else None
        alias_raw = str(parsed.get("alias") or "").strip()
        if not alias_raw and quote_id and alias_map:
            stripped_q = quote_id[1:-1].strip() if quote_id.startswith("[") and quote_id.endswith("]") else quote_id
            if stripped_q.startswith("m"):
                alias_raw = stripped_q
        resolved_alias_id = resolve_short_message_alias(alias_raw, alias_map) if alias_raw else ""
        if resolved_alias_id:
            quote_id = resolved_alias_id
        all_candidates = [
            item for item in slots
            if isinstance(item, Mapping)
            and (
                (quote_id and (
                    quote_id == str(item.get("quote_msg_id") or "")
                    or quote_id in tuple(item.get("message_ids") or ())
                ))
                or (to_id and to_id == str(item.get("sender_id") or ""))
            )
        ]
        if len(all_candidates) == 1:
            if all_candidates[0].get("recalled"):
                recalled_match = all_candidates[0]
            else:
                matched = all_candidates[0]
        elif resolved_alias_id:
            # Allow whitelisted cross-speaker [mN] aliases from the turn's immutable
            # transcript even when the target speaker was not in the triggering slots.
            clean_alias = alias_raw[1:-1].strip() if alias_raw.startswith("[") and alias_raw.endswith("]") else alias_raw
            meta = alias_meta.get(clean_alias) if isinstance(alias_meta, Mapping) else None
            alias_sender = str(meta.get("speaker_id") or "").strip() if isinstance(meta, Mapping) else ""
            if not (isinstance(meta, Mapping) and meta.get("recalled")):
                return {
                    "valid": True,
                    "slot": "",
                    "sender_id": alias_sender,
                    "quote_msg_id": resolved_alias_id,
                    "quote_alias": clean_alias,
                }
    if recalled_match is not None:
        recalled_slot = str(recalled_match.get("slot") or slot_key)
        logger.info(
            "[CompanionV2] 群聊多目标槽位已撤回，静默跳过该槽位回复 slot=%s",
            recalled_slot or "-",
        )
        return {
            "valid": False,
            "recalled": True,
            "slot": recalled_slot,
            "sender_id": "",
            "quote_msg_id": "",
        }
    if matched is None:
        logger.warning(
            "[CompanionV2] 群聊多目标回复出现未命中白名单槽位，已降级纯文本防误引用 slot=%s",
            slot_key or str(parsed.get("to") or parsed.get("quote") or "-"),
        )
        return {
            "valid": False,
            "slot": slot_key,
            "sender_id": "",
            "quote_msg_id": "",
        }
    return {
        "valid": True,
        "slot": str(matched.get("slot") or slot_key),
        "sender_id": str(matched.get("sender_id") or ""),
        "quote_msg_id": str(matched.get("quote_msg_id") or ""),
        "display_name": str(matched.get("display_name") or ""),
    }


def begin_memory_delivery(event):
    """Initialize the per-turn delivered segment list on ``event.extra``."""
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        setter(MEMORY_OUTGOING_SEGMENTS_EXTRA, [])


def record_memory_outgoing_segment(
    event,
    *,
    target_sender_id="",
    target_sender_name="",
    quote_msg_id="",
    text="",
):
    """Append a neutral delivered segment record to ``event.extra`` for downstream memory hooks."""
    cleaned = str(text or "").strip()
    if event is None or not cleaned:
        return
    getter = getattr(event, "get_extra", None)
    setter = getattr(event, "set_extra", None)
    if not callable(getter) or not callable(setter):
        return
    existing = getter(MEMORY_OUTGOING_SEGMENTS_EXTRA)
    entries = list(existing) if isinstance(existing, list) else []
    item = {
        "target_sender_id": str(target_sender_id or ""),
        "quote_msg_id": str(quote_msg_id or ""),
        "text": cleaned,
    }
    sender_name = str(target_sender_name or "").strip()
    if sender_name:
        item["target_sender_name"] = sender_name
    entries.append(item)
    setter(MEMORY_OUTGOING_SEGMENTS_EXTRA, entries)


def _kind(component):
    if isinstance(component, Record):
        return "voice"
    if isinstance(component, (At, AtAll)):
        return "at"
    if isinstance(component, Plain):
        return "text"
    if isinstance(component, Image):
        return "image"
    if type(component).__name__ == "Face":
        return "face"
    return None


def _trusted_inputs(prepared):
    captured = prepared.get("native_input")
    if (not isinstance(captured, NativeConversationInput)
            or captured.event_id != prepared.get("event_id")):
        return ()
    principal = captured.principal
    account = getattr(principal, "native_account_id", None)
    return ((captured.event_id, account),)


def _derive(message, chain):
    derive = getattr(message, "derive", None)
    return derive(chain) if callable(derive) else MessageChain(chain=chain)


def _response_latency_seconds(prepared, *, now: datetime | None = None) -> float | None:
    """Elapsed seconds since the triggering inbound message was received."""
    explicit = prepared.get("response_latency_seconds")
    if isinstance(explicit, (int, float)) and not isinstance(explicit, bool) and explicit >= 0:
        return float(explicit)
    captured = prepared.get("native_input")
    received_at = getattr(captured, "at", None)
    if not isinstance(received_at, datetime) or received_at.tzinfo is None:
        return None
    current = now if isinstance(now, datetime) and now.tzinfo is not None else datetime.now(timezone.utc)
    return max(0.0, (current - received_at).total_seconds())


def _target_distance(event, prepared, core) -> int | None:
    """Count of intervening group messages after the quoted target, when known."""
    explicit = prepared.get("reply_target_distance")
    if type(explicit) is int and explicit >= 0:
        return explicit
    if isinstance(core, Mapping):
        intervening = core.get("intervening_group_messages")
        if type(intervening) is int and intervening >= 0:
            return intervening
    from .group_debounce import read_group_burst_context
    burst = read_group_burst_context(event) or prepared.get("group_burst_context") or ()
    if isinstance(burst, (list, tuple)) and len(burst) > 0:
        return len(burst)
    return 0 if prepared.get("channel") == "group" else None


def should_force_clarity_group_quote(
    *,
    target_distance: int,
    target_elapsed_seconds: float,
    is_multitarget_route: bool,
    intervening_other_speaker: bool = False,
    distance_threshold: int = DEFAULT_CLARITY_FORCE_QUOTE_DISTANCE,
    elapsed_threshold: float = DEFAULT_CLARITY_FORCE_QUOTE_ELAPSED_SECONDS,
) -> bool:
    """Return True when group clarity requires a first-bubble ``Reply(id)`` fallback.

    Guards probabilistic quoting against ambiguous unquoted replies when:
    - Any other group participant spoke between the target message and our reply; OR
    - High intervening chatter pushed the target >= 8 messages back; OR
    - Response delay reached >= 60 seconds since the target message arrived; OR
    - A merged multi-target turn switches between distinct speakers.
    """
    if intervening_other_speaker:
        return True
    if is_multitarget_route:
        return True
    if distance_threshold > 0 and int(target_distance) >= int(distance_threshold):
        return True
    if elapsed_threshold > 0.0 and float(target_elapsed_seconds) >= float(elapsed_threshold):
        return True
    return False


def reconcile_multitarget_voice_specs(
    event,
    built_specs,
    *,
    fallback_visible_text: str = "",
    fallback_spans=(),
    fallback_singing: bool = False,
):
    """Prevent back-to-back unquoted voice bubbles on merged turns when voice quoting is unsupported.

    - Platforms that support quoting voice bubbles (``getattr(event, "supports_voice_quote", False) is True``)
      keep per-slot ``slot_specs`` untouched so each slot attaches its own ``Reply(id)``.
    - Platforms that cannot attach ``Reply(id)`` to ``Record`` (e.g. QQ OneBot v11) collapse multi-slot
      voice into at most ONE voice bubble:
        * If no non-recalled slot allows voice -> ``{"drop_voice": True}``.
        * If exactly 1 eligible slot (or exactly 1 explicit voice-request slot among ambient peers) ->
          emit that single slot's voice cleanly.
        * Otherwise -> merge eligible slots into 1 unified whole-turn voice bubble in delivery order.
    """
    specs = list(built_specs or ())
    if len(specs) < 2:
        return None
    if getattr(event, "supports_voice_quote", False) is True:
        return {
            "drop_voice": False,
            "visible_text": fallback_visible_text,
            "spans": tuple(fallback_spans or ()),
            "singing": bool(fallback_singing),
            "quote_msg_id": "",
            "slot_context": None,
            "slot_specs": tuple(specs),
        }

    eligible = [
        item for item in specs
        if isinstance(item, Mapping)
        and not item.get("recalled")
        and item.get("slot_voice_allowed", True) is not False
    ]
    if not eligible:
        return {"drop_voice": True}

    def _is_explicit(item: Mapping) -> bool:
        if item.get("slot_voice_explicit_request") or item.get("slot_voice_primary_mention"):
            return True
        gate = item.get("slot_voice_gate")
        return isinstance(gate, Mapping) and gate.get("tier") == "explicit_override"

    if len(eligible) == 1:
        chosen = eligible[0]
        return {
            "drop_voice": False,
            "visible_text": str(chosen.get("visible_text") or ""),
            "spans": tuple(chosen.get("spans") or ()),
            "singing": bool(chosen.get("singing", False)),
            "quote_msg_id": str(chosen.get("quote_msg_id") or ""),
            "slot_context": chosen,
            "slot_specs": (),
        }

    explicit_slots = [item for item in eligible if _is_explicit(item)]
    if len(explicit_slots) == 1:
        chosen = explicit_slots[0]
        return {
            "drop_voice": False,
            "visible_text": str(chosen.get("visible_text") or ""),
            "spans": tuple(chosen.get("spans") or ()),
            "singing": bool(chosen.get("singing", False)),
            "quote_msg_id": str(chosen.get("quote_msg_id") or ""),
            "slot_context": chosen,
            "slot_specs": (),
        }

    merged_visible = "\n".join(
        str(item.get("visible_text") or "").strip()
        for item in eligible
        if str(item.get("visible_text") or "").strip()
    ) or fallback_visible_text
    ordered_spans = []
    for item_pos, item in enumerate(eligible):
        item_spans = tuple(item.get("spans") or ())
        item_keys = tuple(item.get("span_order_keys") or ())
        for idx, span in enumerate(item_spans):
            if idx < len(item_keys) and isinstance(item_keys[idx], tuple):
                sort_key = item_keys[idx]
            else:
                sort_key = (span[0] if isinstance(span, tuple) and span else 0, item_pos, idx)
            ordered_spans.append((sort_key, span))
    ordered_spans.sort(key=lambda entry: entry[0])
    merged_spans = tuple(span for _key, span in ordered_spans)
    if not merged_spans and fallback_spans and len(eligible) == len(specs):
        merged_spans = tuple(fallback_spans)
    merged_singing = any(bool(item.get("singing", False)) for item in eligible)
    return {
        "drop_voice": False,
        "visible_text": merged_visible,
        "spans": merged_spans,
        "singing": merged_singing,
        "quote_msg_id": "",
        "slot_context": None,
        "slot_specs": (),
    }


def prepare_core_reply_outbound_message(
    event,
    prepared,
    message,
    *,
    segment_index=0,
    now: datetime | None = None,
    force_group_quote_for_media: bool = False,
):
    """Attach the sealed quote/@ plan, adaptive scroll-distance quote, and component order."""
    if (not isinstance(prepared, Mapping) or getattr(message, "type", None) in CONTROL_TYPES):
        return message
    settings = prepared.get("outbound_settings")
    if not isinstance(settings, Mapping):
        if not force_group_quote_for_media:
            return message
        settings = {}
    chain = getattr(message, "chain", None)
    if isinstance(message, str):
        chain = [Plain(message)]
    elif not isinstance(chain, (list, tuple)):
        return message

    text = message if isinstance(message, str) else sent_core_text(message)
    # Voluntary silence / post-gen freshness suppression guard: abort before
    # flushing any visible bubble when a group turn was explicitly suppressed.
    if prepared.get("channel") == "group":
        try:
            _core_silent = event.get_extra("_companion_v2_core_reply_context")
        except Exception:
            _core_silent = None
        if isinstance(_core_silent, dict) and _core_silent.get("silent_suppressed") is True:
            return "" if isinstance(message, str) else _derive(message, [])
    # Purely structural skip sentinel guard: suppresses ONLY exact standalone
    # protocol controls (e.g. ``<pc_skip/>`` or ``<pc_reply action="skip"/>``)
    # and NEVER censors free-form prose or RP inner monologue.
    if (
        prepared.get("channel") == "group"
        and is_structural_skip_control(text)
        and all(isinstance(part, Plain) for part in chain)
    ):
        try:
            core_state = event.get_extra("_companion_v2_core_reply_context")
            if isinstance(core_state, dict):
                core_state["_structural_skip_suppressed"] = True
        except Exception:
            pass
        return "" if isinstance(message, str) else _derive(message, [])

    # Universal outbound control-token floor: scrub any surviving internal
    # split markers (e.g. ``<<PRIVATE_COMPANION_SPLIT>>``), voice wrappers, or
    # skip controls right before host send, preserving Markdown code spans.
    from .protocol_floor_guard import sanitize_message_with_protocol_floor
    sanitized_msg, stripped_protocol_chars = sanitize_message_with_protocol_floor(
        message,
        allow_split=False,
        allow_voice=False,
        allow_reply_target=False,
    )
    if stripped_protocol_chars:
        logger.info("[CompanionV2] 出站出口层净洗内部控制符 chars=%d", stripped_protocol_chars)
        message = sanitized_msg
        if isinstance(message, str):
            if not message.strip():
                return ""
            chain = [Plain(message)]
        else:
            chain = getattr(message, "chain", None)
            if not isinstance(chain, (list, tuple)) or not chain:
                return _derive(message, [])
        text = message if isinstance(message, str) else sent_core_text(message)
    route = None
    core = None
    try:
        core = event.get_extra("_companion_v2_core_reply_context")
        first_text_segment = core.get("outbound_first_text_segment", 0) if isinstance(core, dict) else 0
        route = core.get("_multitarget_active_route") if isinstance(core, dict) else None
        from .core_reply_behavior import behavior_targets
        behavior_mentions = behavior_targets(event, prepared,
            first_text=segment_index == first_text_segment, text=text)
        if isinstance(core, dict) and core.get("_behavior_plan"):
            # A directed interaction answers its selected member. Do not also
            # quote or ping the unrelated member who happened to open the turn.
            settings = {**settings, "reply_quote_enabled": False, "reply_mention_speaker_enabled": False}
        effective_inputs = _trusted_inputs(prepared)
        effective_sequence = max(1, int(segment_index) + 1)
        effective_first_sequence = max(1, int(first_text_segment) + 1)
        if isinstance(route, Mapping):
            behavior_mentions = ()
            if not route.get("valid"):
                # Forged/unknown slot or unattributed multi-target prose: degrade
                # to plain text with zero Reply(id) and zero At(qq) to avoid cross-talk.
                settings = {
                    **settings,
                    "reply_quote_enabled": False,
                    "reply_mention_speaker_enabled": False,
                }
                effective_inputs = ()
            else:
                effective_inputs = (
                    (str(route.get("quote_msg_id") or ""), str(route.get("sender_id") or "")),
                )
                effective_sequence = 1 if route.get("first_for_slot", True) else 2
                effective_first_sequence = 1
                settings = {**settings, "reply_quote_skip_chars": 0}
        native_ids = getattr(getattr(event, "platform_meta", None), "name", "") == "wechat_native"
        target_distance = _target_distance(event, prepared, core)
        latency_seconds = _response_latency_seconds(prepared, now=now)
        scrolled, elapsed = _resolve_scrolled_distance_and_elapsed(event, prepared)
        target_elapsed = float(elapsed or latency_seconds or 0.0)
        if prepared.get("channel") == "group":
            target_distance = max(target_distance or 0, scrolled)
            latency_seconds = elapsed or latency_seconds
            target_elapsed = float(latency_seconds or 0.0)
            raw_prev_was_self = bool(prepared.get("prev_group_message_was_self", False))
            # Once >= 3 messages intervened after the target, consecutive-self suppression
            # no longer applies because the target has scrolled away from the bot's last line.
            prev_was_self = (
                raw_prev_was_self and max(0, int(target_distance or 0)) < DEFAULT_PREV_SELF_LIFT_DISTANCE
            )
            settings = {
                **settings,
                "_prev_group_message_was_self": prev_was_self,
                "_quote_seed_key": prepared.get("quote_seed_key"),
            }
        # The persisted OutboundPlan is a OneBot-number contract. WeChat's
        # original event owns opaque IDs; add its headers only at this native
        # send boundary instead of changing the shared storage contract.
        plan_settings = ({**settings, "reply_quote_enabled": False, "reply_mention_speaker_enabled": False}
                         if native_ids else settings)
        plan = outbound_plan(
            settings=plan_settings,
            scope_kind=prepared.get("channel", "private"),
            sequence=effective_sequence,
            first_text_sequence=effective_first_sequence,
            text=text,
            inputs=effective_inputs,
            target_distance=target_distance,
            response_latency_seconds=latency_seconds,
        )
    except TaskError:
        raise
    except (TypeError, ValueError):
        logger.warning("[CompanionV2] 核心回复出站设置无效，保留宿主消息")
        return message
    native_quote, native_mentions = "", ()
    inputs = effective_inputs
    is_first_for_route = (
        effective_sequence == effective_first_sequence
        if isinstance(route, Mapping)
        else (segment_index == first_text_segment)
    )
    if (native_ids and inputs and prepared.get("channel") == "group" and text.strip()
            and (is_first_for_route or not settings.get("reply_quote_first_part_only", True))):
        threshold = settings.get("reply_quote_skip_chars", 0)
        if (settings.get("reply_quote_enabled", False) and settings.get("reply_quote_group_enabled", True)
                and (not threshold or len("".join(text.split())) > threshold)):
            policy = resolve_reply_quote_policy(settings.get("reply_quote_policy"))
            native_quote = policy.resolve(
                settings,
                text=text,
                target_id=str(inputs[0][0] or ""),
                target_distance=target_distance,
                response_latency_seconds=latency_seconds,
            )
        if (settings.get("reply_mention_speaker_enabled", False)
                and account_id_is_valid(inputs[0][1], allow_opaque=True)):
            native_mentions = (inputs[0][1],)
    elif (isinstance(route, Mapping) and route.get("valid") and not native_ids
            and inputs and prepared.get("channel") == "group" and text.strip()
            and (is_first_for_route or not settings.get("reply_quote_first_part_only", True))):
        # Support opaque/non-numeric message or sender IDs gracefully when OneBot
        # numeric validation in outbound_plan skipped a valid whitelisted route.
        if (not (plan and plan.quote) and inputs[0][0]
                and settings.get("reply_quote_enabled", False)
                and settings.get("reply_quote_group_enabled", True)):
            native_quote = inputs[0][0]
        if (not (plan and plan.mentions) and inputs[0][1]
                and settings.get("reply_mention_speaker_enabled", False)
                and account_id_is_valid(inputs[0][1], allow_opaque=True)):
            native_mentions = (inputs[0][1],)

    # Resolve fallback anchor ID for group media auto_send and scroll-distance auto-quoting.
    # Also support explicit short message aliases (``m1``..``m16``) strictly against
    # the turn's immutable ``message_alias_map`` so the model never fabricates IDs.
    # Multi-bubble cross-thread routing: an explicit inline ``[mK]`` prefix on ANY
    # bubble takes precedence for that bubble, while turn-level ``quote_alias``
    # applies only to the first bubble of the route so untagged follow-up bubbles
    # never repeat quotes.
    alias_map = prepared.get("message_alias_map") if isinstance(prepared.get("message_alias_map"), Mapping) else None
    alias_meta = prepared.get("message_alias_meta") if isinstance(prepared.get("message_alias_meta"), Mapping) else None
    requested_alias = ""
    explicit_inline_alias = False
    if prepared.get("channel") == "group" and alias_map and text:
        inline_match = _LEADING_MESSAGE_ALIAS_RE.match(text)
        if inline_match:
            candidate_alias = inline_match.group(1)
            stripped_text = _LEADING_MESSAGE_ALIAS_RE.sub("", text, count=1)
            candidate_meta = alias_meta.get(candidate_alias) if isinstance(alias_meta, Mapping) else None
            candidate_recalled = isinstance(candidate_meta, Mapping) and bool(candidate_meta.get("recalled"))
            if (
                stripped_text.strip()
                and resolve_short_message_alias(candidate_alias, alias_map)
            ):
                if not candidate_recalled:
                    requested_alias = candidate_alias
                    explicit_inline_alias = True
                # Strip the protocol prefix cleanly so raw ``[mN]`` is never delivered to users.
                new_chain = list(chain)
                for idx, comp in enumerate(new_chain):
                    if isinstance(comp, Plain):
                        raw_plain = getattr(comp, "text", "") or ""
                        stripped_plain = _LEADING_MESSAGE_ALIAS_RE.sub("", raw_plain, count=1)
                        if stripped_plain != raw_plain:
                            new_chain[idx] = Plain(stripped_plain)
                            break
                chain = new_chain
                text = stripped_text
                message = text if isinstance(message, str) else _derive(message, chain)
    if not requested_alias:
        if isinstance(route, Mapping) and route.get("quote_alias") and is_first_for_route:
            requested_alias = str(route.get("quote_alias")).strip()
        elif isinstance(core, Mapping) and core.get("quote_alias") and is_first_for_route:
            requested_alias = str(core.get("quote_alias")).strip()
        elif prepared.get("quote_alias") and is_first_for_route:
            requested_alias = str(prepared.get("quote_alias")).strip()
    alias_resolved_id = resolve_short_message_alias(requested_alias, alias_map) if requested_alias else ""
    alias_distance = None
    alias_speaker_id = ""
    if alias_resolved_id and isinstance(alias_meta, Mapping):
        clean_alias = requested_alias[1:-1].strip() if requested_alias.startswith("[") and requested_alias.endswith("]") else requested_alias
        meta_entry = alias_meta.get(clean_alias)
        if isinstance(meta_entry, Mapping) and meta_entry.get("recalled"):
            alias_resolved_id = ""
        elif isinstance(meta_entry, Mapping):
            if type(meta_entry.get("distance_from_latest")) is int:
                alias_distance = max(0, meta_entry["distance_from_latest"])
            alias_speaker_id = str(
                meta_entry.get("speaker_id") or meta_entry.get("sender_id") or ""
            ).strip()
    explicit_alias_mentions_override: tuple[str, ...] | None = None
    if (
        explicit_inline_alias
        and alias_resolved_id
        and settings.get("reply_quote_group_enabled", True) is not False
    ):
        native_quote = alias_resolved_id
    if explicit_inline_alias and alias_resolved_id and alias_speaker_id:
        trigger_sender_id = str(inputs[0][1]).strip() if (inputs and inputs[0][1]) else ""
        if (
            settings.get("reply_mention_speaker_enabled", False)
            and text.strip()
            and (is_first_for_route or not settings.get("reply_quote_first_part_only", True))
            and account_id_is_valid(alias_speaker_id, allow_opaque=True)
        ):
            explicit_alias_mentions_override = (alias_speaker_id,)
        elif trigger_sender_id and alias_speaker_id != trigger_sender_id:
            explicit_alias_mentions_override = ()

    anchor_id = ""
    steering_anchor = (
        str(prepared.get("steering_quote_anchor_id") or "").strip()
        if isinstance(prepared, Mapping) and prepared.get("steering_rerun")
        else ""
    )
    if alias_resolved_id:
        anchor_id = alias_resolved_id
    elif steering_anchor and (not isinstance(route, Mapping) or route.get("single")):
        anchor_id = steering_anchor
    elif inputs and inputs[0][0]:
        anchor_id = str(inputs[0][0]).strip()
    elif (not isinstance(route, Mapping) or route.get("valid")):
        raw_eid = prepared.get("event_id")
        if isinstance(raw_eid, str) and raw_eid.strip():
            anchor_id = raw_eid.strip()
    has_behavior_plan = isinstance(core, dict) and bool(core.get("_behavior_plan"))
    invalid_route = isinstance(route, Mapping) and not route.get("valid")

    # Group auto_send generated images ALWAYS carry Reply(id) quoting the
    # requester's bubble (unless explicitly directed by a behavior plan or
    # group quoting is explicitly disabled).
    forced_media_quote = ""
    if (
        force_group_quote_for_media
        and prepared.get("channel") == "group"
        and anchor_id
        and not has_behavior_plan
        and not invalid_route
        and settings.get("reply_quote_group_enabled", True) is not False
    ):
        forced_media_quote = anchor_id

    # Clean-room adaptive scroll-distance, pushed-count & distance-weighted
    # probabilistic quoting: supports "smart_pushed" (deterministic pushed>=1
    # or >=60s without 12s latency false-positives), "probabilistic", "auto",
    # "always", and "never".
    adaptive_quote = ""
    if (
        not forced_media_quote
        and not (native_quote or (plan.quote if plan else ""))
        and not (settings.get("reply_quote_enabled") and settings.get("reply_quote_policy") in {"probabilistic", "smart_gap", "smart_pushed"})
        and prepared.get("channel") == "group"
        and anchor_id
        and text.strip()
        and is_first_for_route
        and not has_behavior_plan
        and not invalid_route
        and settings.get("reply_quote_enabled") is not False
        and settings.get("reply_quote_group_enabled", True) is not False
    ):
        auto_policy = str(settings.get("group_auto_quote_policy", "smart_pushed") or "smart_pushed").strip().lower()
        if auto_policy != "never":
            dist_threshold = settings.get(
                "group_auto_quote_distance_threshold",
                DEFAULT_GROUP_AUTO_QUOTE_DISTANCE_THRESHOLD,
            )
            elapsed_threshold = settings.get(
                "group_auto_quote_elapsed_seconds",
                DEFAULT_GROUP_AUTO_QUOTE_ELAPSED_SECONDS,
            )
            scrolled, elapsed = _resolve_scrolled_distance_and_elapsed(event, prepared)
            effective_distance = (
                alias_distance + scrolled if alias_distance is not None else scrolled
            )
            if auto_policy == "always":
                adaptive_quote = anchor_id
            elif auto_policy == "smart_pushed":
                if effective_distance >= 1 or elapsed >= 60.0:
                    adaptive_quote = anchor_id
            elif auto_policy == "probabilistic":
                reply_chars = len("".join(text.split()))
                prev_was_self = (
                    bool(prepared.get("prev_group_message_was_self", False))
                    and effective_distance < DEFAULT_PREV_SELF_LIFT_DISTANCE
                )
                seed_key = str(
                    prepared.get("quote_seed_key")
                    or f"{prepared.get('event_id', '')}:{segment_index}:{requested_alias}"
                )
                attach, _prob = should_attach_probabilistic_quote(
                    seed_key=seed_key,
                    target_id=anchor_id,
                    reply_chars=reply_chars,
                    prev_was_self=prev_was_self,
                    elapsed_seconds=elapsed,
                    target_distance=effective_distance,
                )
                if attach:
                    adaptive_quote = anchor_id
            elif (
                (type(dist_threshold) is int and dist_threshold > 0 and effective_distance >= dist_threshold)
                or (type(elapsed_threshold) in (int, float) and elapsed_threshold > 0 and elapsed >= float(elapsed_threshold))
            ):
                adaptive_quote = anchor_id

    # Clarity-fallback forced first-bubble quote: under high intervening chatter
    # (>= 8 msgs), high response delay (>= 60s), or merged multi-target speaker
    # turns, always anchor the first bubble with Reply(id) unless quoting is opted out.
    clarity_forced_quote = ""
    if (
        not forced_media_quote
        and not (native_quote or (plan.quote if plan else "") or adaptive_quote)
        and prepared.get("channel") == "group"
        and anchor_id
        and text.strip()
        and is_first_for_route
        and not has_behavior_plan
        and not invalid_route
        and (not requested_alias or alias_resolved_id)
        and settings.get("reply_quote_enabled") is not False
        and settings.get("reply_quote_group_enabled", True) is not False
        and str(settings.get("group_auto_quote_policy", "smart_pushed") or "smart_pushed").strip().lower() != "never"
    ):
        is_multitarget_route = (
            isinstance(route, Mapping)
            and bool(route.get("valid"))
            and not route.get("single")
            and bool(route.get("slot"))
        )
        effective_clarity_distance = max(
            0,
            int(target_distance or 0),
            (alias_distance + scrolled) if alias_distance is not None else scrolled,
        )
        route_sender = (
            str(route.get("sender_id") or "").strip()
            if isinstance(route, Mapping) and route.get("valid")
            else (str(inputs[0][1]).strip() if inputs and inputs[0][1] else "")
        )
        intervening_other_speaker = _has_intervening_other_speaker(
            event,
            prepared,
            target_sender_id=route_sender,
        )
        if should_force_clarity_group_quote(
            target_distance=effective_clarity_distance,
            target_elapsed_seconds=target_elapsed,
            is_multitarget_route=is_multitarget_route,
            intervening_other_speaker=intervening_other_speaker,
        ):
            clarity_forced_quote = anchor_id

    private_burst_quote = ""
    if (
        not forced_media_quote
        and not (native_quote or (plan.quote if plan else ""))
        and prepared.get("channel") == "private"
        and settings.get("private_burst_probabilistic_quote_enabled") is True
        and anchor_id
        and text.strip()
        and is_first_for_route
        and not has_behavior_plan
    ):
        from companion_v2.conversation.group_view_rhythm import should_attach_private_burst_quote

        debounced_inputs = prepared.get("debounced_inputs")
        explicit_burst = prepared.get("private_burst_count")
        burst_count = (
            int(explicit_burst)
            if type(explicit_burst) is int and explicit_burst >= 1
            else (len(debounced_inputs) if isinstance(debounced_inputs, (list, tuple)) and len(debounced_inputs) >= 1 else 1)
        )
        priv_distance = (
            int(prepared["private_target_distance"])
            if type(prepared.get("private_target_distance")) is int and prepared["private_target_distance"] >= 0
            else (max(0, burst_count - 1) if burst_count >= 2 else 0)
        )
        priv_seed = str(prepared.get("quote_seed_key") or f"priv:{prepared.get('event_id', '')}:{anchor_id}")
        attach_priv, _priv_prob = should_attach_private_burst_quote(
            seed_key=priv_seed,
            target_id=anchor_id,
            previous_burst=burst_count,
            target_distance=priv_distance,
            reply_chars=len("".join(text.split())),
            prev_was_self=bool(prepared.get("prev_private_message_was_self", False)),
            elapsed_seconds=float(latency_seconds or 0.0),
        )
        if attach_priv:
            private_burst_quote = anchor_id

    quote_id = (
        native_quote
        or (plan.quote if plan else "")
        or forced_media_quote
        or adaptive_quote
        or clarity_forced_quote
        or private_burst_quote
    )
    output = list(chain)

    # Optional hot-prefix parallel rich-send orchestrator consumer (default OFF).
    rich_plan_before: list[Any] = []
    rich_plan_after: list[Any] = []
    rich_plan_placed_media = False
    consumed_auto_send_indices: set[int] = set()
    consumed_auto_send_ids: set[int] = set()
    if isinstance(core, dict) and is_first_for_route and not core.get("_rich_send_plan_applied"):
        rich_plan = core.get("_rich_send_plan")
        if rich_plan is None:
            rich_task = core.get("_rich_send_plan_task")
            if rich_task is not None and callable(getattr(rich_task, "done", None)) and rich_task.done() and not rich_task.cancelled():
                try:
                    rich_plan = rich_task.result()
                    core["_rich_send_plan"] = rich_plan
                except Exception:
                    rich_plan = None
        if rich_plan is not None:
            plan_quote_alias = str(getattr(rich_plan, "quote_alias", "") or "").strip()
            if plan_quote_alias and not quote_id and alias_map:
                resolved_plan_quote = resolve_short_message_alias(plan_quote_alias, alias_map)
                if resolved_plan_quote:
                    quote_id = resolved_plan_quote
            if getattr(rich_plan, "attach_voice", False) is True:
                core["_rich_send_attach_voice"] = True
            emoji_map = core.get("_rich_send_emoji_map")
            pic_map = core.get("_rich_send_pic_map")
            placed_pic_refs: set[str] = set()

            def _materialize_rich_nodes(nodes) -> list[Any]:
                nonlocal rich_plan_placed_media
                built: list[Any] = []
                for node in nodes or ():
                    kind = str(getattr(node, "kind", "") or "").strip().lower()
                    ref = str(getattr(node, "ref", "") or "").strip()
                    if kind == "at" and ref:
                        if not any(isinstance(c, At) and str(getattr(c, "qq", "")) == ref for c in (*output, *built)):
                            built.append(At(qq=ref))
                    elif kind == "emoji" and ref:
                        img = _resolve_rich_send_image(ref, emoji_map)
                        if img is not None:
                            built.append(img)
                            rich_plan_placed_media = True
                    elif kind == "pic" and ref:
                        if ref in placed_pic_refs:
                            continue
                        img = _resolve_rich_send_image(ref, pic_map)
                        if img is not None:
                            built.append(img)
                            placed_pic_refs.add(ref)
                            rich_plan_placed_media = True
                            if ref.startswith("tool_result:auto_send:"):
                                suffix = ref.removeprefix("tool_result:auto_send:")
                                if suffix.isdigit():
                                    consumed_auto_send_indices.add(int(suffix))
                            consumed_auto_send_ids.add(id(img))
                            if isinstance(pic_map, Mapping) and ref in pic_map:
                                consumed_auto_send_ids.add(id(pic_map[ref]))
                return built

            before_fn = getattr(rich_plan, "before_reply_nodes", None)
            if callable(before_fn):
                rich_plan_before = _materialize_rich_nodes(before_fn())
            after_fn = getattr(rich_plan, "after_reply_nodes", None)
            if callable(after_fn):
                rich_plan_after = _materialize_rich_nodes(after_fn())
            if rich_plan_before:
                output = [*rich_plan_before, *output]
            if rich_plan_after:
                output.extend(rich_plan_after)
            if consumed_auto_send_indices or consumed_auto_send_ids:
                pending_imgs = core.get("_pending_auto_send_images")
                if isinstance(pending_imgs, list) and pending_imgs:
                    remaining_imgs = [
                        pending_img
                        for idx, pending_img in enumerate(pending_imgs)
                        if idx not in consumed_auto_send_indices
                        and id(pending_img) not in consumed_auto_send_ids
                    ]
                    if len(remaining_imgs) < len(pending_imgs):
                        core["_pending_auto_send_bundled"] = True
                    if remaining_imgs:
                        core["_pending_auto_send_images"] = remaining_imgs
                    else:
                        core.pop("_pending_auto_send_images", None)
            core["_rich_send_plan_applied"] = True

    if anchor_id and text.strip() and settings.get("same_target_antirepeat_enabled") is True and isinstance(core, dict):
        scope_id_key = _group_scroll_key(event, prepared) or str(getattr(event, "unified_msg_origin", "") or "")
        if scope_id_key:
            core["_same_target_pending_anchor"] = (scope_id_key, anchor_id)

    # Optional bundled image+text delivery: if an auto_send image was deferred
    # to coalesce with the first visible text segment, attach it here cleanly.
    if (
        isinstance(core, dict)
        and text.strip()
        and is_first_for_route
        and not invalid_route
        and core.get("_pending_auto_send_images")
    ):
        pending_imgs = core.pop("_pending_auto_send_images", None)
        if isinstance(pending_imgs, list) and pending_imgs:
            output.extend(pending_imgs)
            core["_pending_auto_send_bundled"] = True

    # Unilateral peer-bot echo loop de-escalation: when replying to a known
    # peer-bot or after 3 consecutive rapid alternating rounds with 0 third-party
    # interjections, strip outbound Reply(id) and @sender to break remote quote loops.
    suppress_echo_quote_and_mention = False
    target_echo_sender = ""
    breaker_echo = None
    extra_peers: Any = ()
    if prepared.get("channel") == "group":
        gkey_echo = _group_scroll_key(event, prepared)
        if alias_resolved_id and isinstance(alias_meta, Mapping) and requested_alias:
            _clean_echo_alias = (
                requested_alias[1:-1].strip()
                if requested_alias.startswith("[") and requested_alias.endswith("]")
                else requested_alias
            )
            _echo_meta = alias_meta.get(_clean_echo_alias)
            if isinstance(_echo_meta, Mapping):
                target_echo_sender = str(
                    _echo_meta.get("speaker_id") or _echo_meta.get("sender_id") or ""
                ).strip()
        if not target_echo_sender and isinstance(route, Mapping) and route.get("valid"):
            target_echo_sender = str(route.get("sender_id") or "").strip()
        if not target_echo_sender and inputs and inputs[0][1]:
            target_echo_sender = str(inputs[0][1]).strip()
        if not target_echo_sender and callable(getattr(event, "get_sender_id", None)):
            try:
                target_echo_sender = str(event.get_sender_id() or "").strip()
            except Exception:
                target_echo_sender = ""
        app_echo = core.get("application") if isinstance(core, Mapping) else None
        extra_peers = prepared.get("peer_bot_ids") or ()
        if not extra_peers and isinstance(settings, Mapping):
            extra_peers = settings.get("group_peer_bot_ids") or ()
        if not extra_peers:
            raw_app_cfg = getattr(app_echo, "config", None)
            if isinstance(raw_app_cfg, Mapping):
                rt_app_cfg = raw_app_cfg.get("runtime")
                if isinstance(rt_app_cfg, Mapping):
                    extra_peers = rt_app_cfg.get("group_peer_bot_ids") or ()
        breaker_echo = peer_echo_loop_breaker(app_echo, prepared)
        native_ctx_echo = (
            (core.get("astrbot_context") if isinstance(core, Mapping) else None)
            or getattr(app_echo, "context", None)
        )
        own_acc = str(getattr(getattr(prepared.get("context"), "scope", None), "account_id", "") or "")
        if native_ctx_echo is not None and own_acc:
            collect_host_peer_bot_ids(native_ctx_echo, exclude_self_id=own_acc, breaker=breaker_echo)
        echo_now = now.timestamp() if (now is not None and hasattr(now, "timestamp")) else time.time()
        event_sid = ""
        if callable(getattr(event, "get_sender_id", None)):
            try:
                event_sid = str(event.get_sender_id() or "").strip()
            except Exception:
                event_sid = ""
        target_platform_is_bot = (
            _event_sender_platform_is_bot(event)
            if (not event_sid or not target_echo_sender or target_echo_sender == event_sid)
            else False
        )
        suppress_echo_quote_and_mention = breaker_echo.should_suppress_quote_and_mention(
            gkey_echo,
            target_echo_sender,
            now=echo_now,
            extra_peer_ids=extra_peers,
            platform_is_bot=target_platform_is_bot,
        )
        if suppress_echo_quote_and_mention:
            quote_id = ""
            output = [
                component
                for component in output
                if not isinstance(component, Reply)
                and not (
                    isinstance(component, At)
                    and (
                        (
                            target_echo_sender
                            and str(getattr(component, "qq", "")).strip() == target_echo_sender
                        )
                        or (
                            breaker_echo is not None
                            and breaker_echo.is_known_peer_bot(
                                str(getattr(component, "qq", "")).strip(),
                                extra_peer_ids=extra_peers,
                            )
                        )
                    )
                )
            ]

    quote = bool(quote_id) and not any(isinstance(component, Reply) for component in output)
    candidate_mentions = (
        behavior_mentions
        if behavior_mentions
        else (
            explicit_alias_mentions_override
            if explicit_alias_mentions_override is not None
            else (native_mentions or (plan.mentions if plan else ()))
        )
    )
    mentions = [
        account
        for account in candidate_mentions
        if account_id_is_valid(account, allow_opaque=True)
        and not (
            suppress_echo_quote_and_mention
            and (
                (target_echo_sender and str(account).strip() == target_echo_sender)
                or (
                    breaker_echo is not None
                    and breaker_echo.is_known_peer_bot(str(account).strip(), extra_peer_ids=extra_peers)
                )
            )
        )
        and not any(
            isinstance(component, At) and str(getattr(component, "qq", "")) == account
            for component in output
        )
    ]
    mention_components = [At(qq=account) for account in mentions]
    order = plan.order if plan else ()
    if order:
        output.extend(mention_components)
        ordered_kinds = [_kind(component) for component in output]
        if all(kind is not None for kind in ordered_kinds):
            rank = order_rank(order)
            output.sort(key=lambda component: rank[_kind(component)])
    elif mention_components:
        first_text = next((index for index, component in enumerate(output)
                           if isinstance(component, Plain)), None)
        insert_at = first_text if first_text is not None else 0
        output[insert_at:insert_at] = mention_components

    if not order and not rich_plan_placed_media:
        images = [component for component in output if isinstance(component, Image)]
        if images and any(isinstance(component, Plain) for component in output):
            output = [component for component in output if not isinstance(component, Image)]
            if settings.get("image_position", "after_text") == "before_text":
                insert_at = next(index for index, component in enumerate(output)
                                 if isinstance(component, Plain))
            else:
                insert_at = max(index for index, component in enumerate(output)
                                if isinstance(component, Plain)) + 1
            output[insert_at:insert_at] = images

    if quote:
        output.insert(0, Reply(id=quote_id))
    if output == list(chain):
        return message
    return _derive(message, output)


_POST_REPLY_STICKER_MATCHER = PostReplyStickerMatcher()
_GROUP_STICKER_BORROW_BUFFER = GroupStickerBorrowBuffer()


def post_reply_sticker_matcher() -> PostReplyStickerMatcher:
    """Return the process-wide bounded <15ms post-reply sticker matcher."""
    return _POST_REPLY_STICKER_MATCHER


def group_sticker_borrow_buffer() -> GroupStickerBorrowBuffer:
    """Return the process-wide ephemeral in-memory group sticker ring buffer."""
    return _GROUP_STICKER_BORROW_BUFFER


def _group_borrow_scope_key(event, prepared, *, fallback_key: str = "") -> str:
    """Resolve group-level borrow scope key so all speakers in one group share the ring buffer."""
    if isinstance(prepared, Mapping):
        ctx = prepared.get("context")
        scope = getattr(ctx, "scope", None)
        if getattr(scope, "kind", None) is ScopeKind.GROUP:
            grp_key = _group_scope_key(ctx)
            if grp_key:
                return grp_key
            scroll_key = str(prepared.get("group_scroll_key") or "").strip()
            if scroll_key:
                return scroll_key
        ctx_key = str(getattr(ctx, "key", "") or "").strip()
        if ctx_key:
            return ctx_key
        scroll_key = str(prepared.get("group_scroll_key") or "").strip()
        if scroll_key:
            return scroll_key
    if fallback_key:
        return str(fallback_key).strip()
    if event is not None:
        getter = getattr(event, "get_extra", None)
        extra_key = getter(GROUP_SCROLL_KEY_EXTRA) if callable(getter) else None
        if isinstance(extra_key, str) and extra_key.strip():
            return extra_key.strip()
        umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
        if umo:
            return umo
    return ""


def _extract_event_components(event) -> list:
    if event is None:
        return []
    getter = getattr(event, "get_messages", None)
    if callable(getter):
        try:
            msgs = getter()
            if isinstance(msgs, (list, tuple)):
                return list(msgs)
        except Exception:
            pass
    msg_obj = getattr(event, "message_obj", None)
    chain = getattr(msg_obj, "message", None)
    if isinstance(chain, (list, tuple)):
        return list(chain)
    return []


def _component_sticker_metadata(component) -> tuple[str, str, int | None, str]:
    """Extract ``(url, file_path, sub_type, summary)`` from an inbound Image component."""
    url = str(getattr(component, "url", "") or "").strip()
    raw_file = str(getattr(component, "path", "") or getattr(component, "file", "") or "").strip()
    file_path = ""
    if raw_file:
        if raw_file.startswith(("http://", "https://")):
            if not url:
                url = raw_file
        elif not raw_file.startswith("base64://"):
            file_path = raw_file
    sub_type = getattr(component, "sub_type", None)
    if isinstance(sub_type, str) and sub_type.strip().isdigit():
        sub_type = int(sub_type.strip())
    elif not isinstance(sub_type, int) or isinstance(sub_type, bool):
        sub_type = None
    summary = str(getattr(component, "summary", "") or "").strip()
    return url, file_path, sub_type, summary


def _observe_inbound_group_stickers(
    event,
    context,
    scroll_key: str,
    *,
    now: float | None = None,
    buffer: GroupStickerBorrowBuffer | None = None,
) -> int:
    """Capture ephemeral group-member stickers in RAM (never writes to permanent DB)."""
    components = _extract_event_components(event)
    if not components:
        return 0
    images = [part for part in components if isinstance(part, Image)]
    if not images:
        return 0
    plain_len = sum(
        len((getattr(part, "text", "") or "").strip())
        for part in components
        if isinstance(part, Plain)
    )
    sender_getter = getattr(event, "get_sender_id", None)
    sender_id = str(sender_getter() if callable(sender_getter) else "")
    scope_key = _group_borrow_scope_key(
        event,
        {"context": context, "group_scroll_key": scroll_key},
        fallback_key=scroll_key,
    )
    if not scope_key:
        return 0
    target_buf = buffer if buffer is not None else _GROUP_STICKER_BORROW_BUFFER
    recorded = 0
    for img in images:
        url, file_path, sub_type, summary = _component_sticker_metadata(img)
        if not url and not file_path:
            continue
        lower_ref = (file_path or url).lower().split("?", 1)[0]
        is_sticker_like = (
            sub_type == 1
            or "动画表情" in summary
            or lower_ref.endswith((".gif", ".webp"))
            or (len(images) == 1 and plain_len <= 4)
        )
        if not is_sticker_like:
            continue
        entry = target_buf.observe(
            scope_key,
            url=url,
            file_path=file_path,
            sender_id=sender_id,
            sub_type=sub_type,
            summary=summary,
            now=now,
        )
        if entry is not None:
            recorded += 1
    return recorded


def observe_group_context_sticker(
    scope_key: str,
    *,
    url: str = "",
    file_path: str = "",
    sender_id: str = "",
    sub_type: int | None = None,
    summary: str = "",
    now: float | None = None,
    buffer: GroupStickerBorrowBuffer | None = None,
):
    """Explicit helper to record an ephemeral group-member sticker into the RAM ring buffer."""
    target_buf = buffer if buffer is not None else _GROUP_STICKER_BORROW_BUFFER
    return target_buf.observe(
        scope_key,
        url=url,
        file_path=file_path,
        sender_id=sender_id,
        sub_type=sub_type,
        summary=summary,
        now=now,
    )


def maybe_select_post_reply_sticker(
    event,
    prepared,
    *,
    reply_text: str,
    candidates=(),
    query_emotion_vector=None,
    query_content_vector=None,
    already_has_media: bool = False,
    matcher: PostReplyStickerMatcher | None = None,
    borrow_buffer: GroupStickerBorrowBuffer | None = None,
    context_borrowed_stickers=None,
    allow_standalone: bool = True,
    settings=None,
    now: float | None = None,
    seed=None,
) -> PostReplyStickerDecision:
    """Evaluate zero-extra-LLM-round (<15ms) post-reply sticker selection at outbound send.

    Opt-in via ``settings["post_reply_sticker_enabled"]`` (default False for least surprise).
    Honors ``sticker_pref_signal == "opt_out"`` and serious/distressed/hostile turn postures.
    Supports cooldown adaptive margin widening (0.10 -> 0.18), natural placement orchestration
    (``post_reply_sticker_placement_mode``), and ephemeral in-memory group sticker borrowing
    (``post_reply_sticker_context_borrow_enabled``).
    Never blocks text delivery and adds zero extra LLM/VLM round-trips.
    """
    cfg = settings if isinstance(settings, Mapping) else {}
    if not bool(cfg.get("post_reply_sticker_enabled", False)):
        return PostReplyStickerDecision(selected=False, reason="disabled")
    scope_key = _group_borrow_scope_key(event, prepared) or ""
    sticker_pref_signal = "neutral"
    turn_posture = "casual"
    persona_aesthetic_vector = None
    if isinstance(prepared, Mapping):
        persona_aesthetic_vector = prepared.get("persona_aesthetic_vector")
        bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
        if bundle is not None:
            pref = getattr(bundle, "sticker_pref_signal", None)
            if isinstance(pref, str) and pref.strip():
                sticker_pref_signal = pref.strip()
            posture = getattr(bundle, "turn_posture", None)
            if isinstance(posture, str) and posture.strip():
                turn_posture = posture.strip()
        if isinstance(prepared.get("sticker_pref_signal"), str) and prepared["sticker_pref_signal"].strip():
            sticker_pref_signal = prepared["sticker_pref_signal"].strip()
        if isinstance(prepared.get("turn_posture"), str) and prepared["turn_posture"].strip():
            turn_posture = prepared["turn_posture"].strip()
    if not scope_key:
        scope_key = "default"
    active_matcher = matcher if matcher is not None else _POST_REPLY_STICKER_MATCHER
    raw_min = cfg.get("post_reply_sticker_min_score", DEFAULT_POST_REPLY_STICKER_MIN_SCORE)
    min_score = float(raw_min) if isinstance(raw_min, (int, float)) and not isinstance(raw_min, bool) else DEFAULT_POST_REPLY_STICKER_MIN_SCORE
    raw_prob = cfg.get("post_reply_sticker_probability", DEFAULT_POST_REPLY_STICKER_PROBABILITY)
    send_prob = float(raw_prob) if isinstance(raw_prob, (int, float)) and not isinstance(raw_prob, bool) else DEFAULT_POST_REPLY_STICKER_PROBABILITY
    placement_mode = normalize_post_reply_sticker_placement_mode(
        cfg.get("post_reply_sticker_placement_mode", DEFAULT_POST_REPLY_STICKER_PLACEMENT_MODE)
    )
    context_borrow_enabled = bool(
        cfg.get(
            "post_reply_sticker_context_borrow_enabled",
            DEFAULT_POST_REPLY_STICKER_CONTEXT_BORROW_ENABLED,
        )
    )
    aesthetic_gate_enabled = bool(
        cfg.get(
            "post_reply_sticker_aesthetic_gate_enabled",
            DEFAULT_POST_REPLY_STICKER_AESTHETIC_GATE_ENABLED,
        )
    )
    raw_align = cfg.get(
        "post_reply_sticker_aesthetic_min_alignment",
        DEFAULT_POST_REPLY_STICKER_AESTHETIC_MIN_ALIGNMENT,
    )
    min_alignment = (
        float(raw_align)
        if isinstance(raw_align, (int, float)) and not isinstance(raw_align, bool)
        else DEFAULT_POST_REPLY_STICKER_AESTHETIC_MIN_ALIGNMENT
    )
    borrowed_items = ()
    if context_borrow_enabled:
        if context_borrowed_stickers is not None:
            raw_borrowed = tuple(context_borrowed_stickers)
        else:
            active_buf = borrow_buffer if borrow_buffer is not None else _GROUP_STICKER_BORROW_BUFFER
            raw_borrowed = active_buf.recent(scope_key or "default", now=now)
        borrowed_items, _aesthetic_decisions = filter_aesthetically_aligned_borrowed_stickers(
            raw_borrowed,
            catalog_candidates=candidates or (),
            persona_aesthetic_vector=persona_aesthetic_vector,
            query_vector=query_content_vector if query_content_vector is not None else query_emotion_vector,
            min_alignment=min_alignment,
            enabled=aesthetic_gate_enabled,
        )
    return active_matcher.match(
        scope_key=scope_key or "default",
        reply_text=reply_text,
        candidates=candidates,
        query_emotion_vector=query_emotion_vector,
        query_content_vector=query_content_vector,
        sticker_pref_signal=sticker_pref_signal,
        turn_posture=turn_posture,
        already_has_media=already_has_media,
        min_score=min_score,
        send_probability=send_prob,
        placement_mode=placement_mode,
        allow_standalone=allow_standalone,
        context_borrow_enabled=context_borrow_enabled,
        context_borrowed_stickers=borrowed_items,
        now=now,
        seed=seed,
    )


def _extract_plain_text(message) -> str:
    if isinstance(message, str):
        return message.strip()
    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)):
        return ""
    parts = [
        getattr(part, "text", "").strip()
        for part in chain
        if isinstance(part, Plain) and isinstance(getattr(part, "text", None), str)
    ]
    return " ".join(part for part in parts if part).strip()


def _chain_has_visual_or_audio_media(message) -> bool:
    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)):
        return False
    for part in chain:
        if isinstance(part, Image):
            return True
        kind = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
        if str(kind or "") in ("Image", "Record", "Video"):
            return True
    return False


def _load_local_post_reply_sticker_candidates(semantic, context) -> list[dict]:
    """Read locally stored pre-embedded reaction stickers with zero network calls."""
    if semantic is None or context is None:
        return []
    store = getattr(semantic, "store", None)
    owner_fn = getattr(semantic, "reaction_owner", None) or getattr(semantic, "owner", None)
    if store is None or not callable(owner_fn):
        return []
    try:
        from companion_v2.storage.semantic import decode_vector_tuple

        owner = owner_fn(context)
        cfg = store.settings()
        capable = getattr(semantic, "reaction_capable", None)
        if callable(capable) and not capable(context, cfg):
            return []
        items = [item for item in store.list(owner, "reaction", limit=64, include_content=False)
                 if item.get("enabled")]
        if not items:
            return []
        provider = str(cfg.get("embedding_provider") or "").strip()
        try:
            binding = semantic.gateway.port.binding(provider, "embedding")
            vec_map = store.vectors_for_items(owner, "reaction", binding, items)
        except Exception:
            vec_map = {}
        candidates = []
        for item in items:
            if not isinstance(item, Mapping):
                continue
            iid = str(item.get("id") or "").strip()
            if not iid:
                continue
            payload = item.get("payload") if isinstance(item.get("payload"), Mapping) else {}
            vector = decode_vector_tuple(vec_map.get(iid))
            emo_vec = item.get("emotion_vector") or payload.get("emotion_vector") or vector
            cnt_vec = item.get("content_vector") or payload.get("content_vector") or vector
            if emo_vec is None and cnt_vec is None:
                continue
            entry = {
                "id": iid,
                "emotion_vector": emo_vec,
                "content_vector": cnt_vec,
                "catalog_revision": item["revision"],
                "mime_type": item.get("mime_type") or "",
                "path": payload.get("path") or payload.get("file_path") or "",
                "url": payload.get("url") or "",
                "summary": str(payload.get("summary") or payload.get("description") or payload.get("label") or "").strip(),
            }
            candidates.append(entry)
        return candidates
    except Exception:
        return []


def _peek_cached_sticker_query_vector(semantic, context, prepared, reply_text: str):
    """Synchronously read a cached query embedding (0 network API calls)."""
    if isinstance(prepared, Mapping):
        for key in (
            "post_reply_sticker_query_vector",
            "style_query_vector",
            "laya_query_vector",
            "reaction_query_vector",
        ):
            vec = prepared.get(key)
            if vec is not None:
                return vec
    if semantic is None or context is None:
        return None
    gateway = getattr(semantic, "gateway", None)
    cache = getattr(gateway, "cache", None)
    if cache is None or not callable(getattr(cache, "get", None)):
        return None
    try:
        owner = semantic.owner(context)
        cfg = semantic.store.settings() if callable(getattr(semantic.store, "settings", None)) else {}
        provider_id = str(cfg.get("embedding_provider") or "").strip() if isinstance(cfg, Mapping) else ""
        binding = ""
        port = getattr(gateway, "port", None)
        if port is not None and callable(getattr(port, "binding", None)):
            try:
                binding = str(port.binding(provider_id, "embedding") or "")
            except Exception:
                binding = provider_id
        candidate_texts: list[str] = []
        if reply_text and reply_text.strip():
            candidate_texts.append(reply_text.strip())
        if isinstance(prepared, Mapping):
            native_input = prepared.get("native_input")
            native_text = str(getattr(native_input, "text", "") or prepared.get("text") or "").strip()
            if native_text and native_text not in candidate_texts:
                candidate_texts.append(native_text)
            bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
            if bundle is not None:
                cues = [
                    str(getattr(bundle, attr, "") or "").strip()
                    for attr in ("user_affect", "turn_posture", "reply_intent", "reply_style")
                ]
                for cue in cues:
                    if cue and cue not in ("none", "neutral", "normal") and cue not in candidate_texts:
                        candidate_texts.append(cue)
                combined_cue = " ".join(c for c in cues if c and c not in ("none", "neutral"))
                if combined_cue and combined_cue not in candidate_texts:
                    candidate_texts.append(combined_cue)
        from companion_v2.execution.models import digest as _embed_digest

        def _cache_lookup(owner_cand, bind_cand, text_val):
            # Real QueryEmbeddingCache.get expects a single 3-tuple (owner, binding, digest(text)).
            try:
                return cache.get((owner_cand, bind_cand, _embed_digest(text_val)))
            except TypeError:
                pass
            # Backward-compatible 3-arg fallback for custom/stub caches.
            try:
                return cache.get(owner_cand, bind_cand, text_val)
            except TypeError:
                return None

        owners = {owner: None}
        if getattr(context, "key", None):
            owners[context.key] = None
        for candidate_text in candidate_texts:
            for owner_candidate in owners:
                hit = _cache_lookup(owner_candidate, binding, candidate_text)
                if hit is not None:
                    return hit
        # Never reuse a vector from another embedding model.
        peek_latest = getattr(cache, "latest_for_owner", None)
        if callable(peek_latest) and binding and owner:
            return peek_latest(owner, binding)
    except Exception:
        return None
    return None


def _build_post_reply_sticker_marker(decision: PostReplyStickerDecision) -> str:
    """Build a concise, natural Chinese history marker so the bot remembers sending a sticker."""
    cand = decision.candidate if isinstance(decision.candidate, Mapping) else {}
    raw_summary = str(
        cand.get("summary") or cand.get("description") or cand.get("label") or ""
    ).strip()
    clean_summary = " ".join(raw_summary.split()).strip()[:48]
    if clean_summary and clean_summary not in ("[动画表情]", "[表情]", "[图片]"):
        return f"[表情包: {clean_summary}]"
    if decision.source == "context_borrow":
        return "[顺手借用群聊表情包]"
    return "[发了一张表情包]"


def extract_post_reply_sticker_marker(message) -> str:
    """Return the concise post-reply sticker marker attached to ``message``, if any."""
    chain = getattr(message, "chain", None)
    if not isinstance(chain, (list, tuple)):
        return ""
    for part in chain:
        marker = getattr(part, "_companion_v2_post_reply_sticker_marker", "")
        if isinstance(marker, str) and marker.strip():
            return marker.strip()
    return ""


def format_sent_text_with_sticker_marker(text: str, message) -> str:
    """Combine sent plain text with any post-reply sticker marker for history write-back."""
    clean_text = str(text or "").strip()
    marker = extract_post_reply_sticker_marker(message)
    if not marker:
        return clean_text
    if marker in clean_text:
        return clean_text
    return f"{clean_text} {marker}".strip() if clean_text else marker


def _sticker_image_component(decision, semantic=None, context=None, *, read_only: bool = False):
    """Build an AstrBot ``Image`` component from a matched sticker decision."""
    import base64

    cand = decision.candidate if isinstance(decision.candidate, Mapping) else {}
    raw_bytes = cand.get("content")
    if not isinstance(raw_bytes, (bytes, bytearray)) and semantic is not None and context is not None and decision.item_id:
        store = getattr(semantic, "store", None)
        owner_fn = getattr(semantic, "reaction_owner", None) or getattr(semantic, "owner", None)
        if store is not None and callable(owner_fn):
            try:
                loaded = store.get(owner_fn(context), "reaction", decision.item_id)
                if "catalog_revision" in cand:
                    if loaded.get("revision") != cand["catalog_revision"]:
                        return None
                    try:
                        item_valid = semantic.validate_item(loaded, context, read_only=read_only)
                    except TypeError:
                        item_valid = semantic.validate_item(loaded, context)
                    if not item_valid:
                        return None
                if isinstance(loaded, Mapping) and isinstance(loaded.get("content"), (bytes, bytearray)):
                    raw_bytes = loaded["content"]
            except Exception:
                if "catalog_revision" in cand:
                    return None
                raw_bytes = None
    if isinstance(raw_bytes, (bytes, bytearray)) and raw_bytes:
        return Image.fromBase64(base64.b64encode(bytes(raw_bytes)).decode("ascii"))
    file_path = str(cand.get("path") or cand.get("file_path") or "").strip()
    if file_path:
        return Image.fromFileSystem(file_path)
    url = str(cand.get("url") or "").strip()
    if url:
        return Image.fromURL(url)
    return None


def attach_post_reply_sticker_to_message(
    event,
    prepared,
    message,
    *,
    application=None,
    segment_index: int = 0,
    segment_count: int = 1,
    settings=None,
    matcher: PostReplyStickerMatcher | None = None,
    borrow_buffer: GroupStickerBorrowBuffer | None = None,
    now: float | None = None,
    seed=None,
):
    """Live outbound hook attaching a <15ms zero-LLM-round post-reply sticker on group replies."""
    if not isinstance(prepared, Mapping) or prepared.get("channel") != "group":
        return message
    if prepared.get("lightweight_presentation_only") is True:
        return message
    group_decision = prepared.get("group_capability_decision")
    if group_decision is None and event is not None:
        from .group_scope_resolver import get_frozen_group_decision
        group_decision = get_frozen_group_decision(event)
    if group_decision is not None and not getattr(group_decision, "allow_reactions_and_stickers", True):
        return message
    if segment_index < max(0, int(segment_count) - 1):
        return message
    from .core_reply import CORE_REPLY_CONTEXT_EXTRA
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if event is not None and callable(getattr(event, "get_extra", None)) else None
    if isinstance(core, dict) and core.get("_post_reply_sticker_attempted"):
        return message
    cfg = {}
    app_cfg = getattr(application, "config", None) if application is not None else None
    if isinstance(app_cfg, Mapping) and isinstance(app_cfg.get("runtime"), Mapping):
        for key in (
            "post_reply_sticker_enabled",
            "post_reply_sticker_min_score",
            "post_reply_sticker_probability",
            "post_reply_sticker_placement_mode",
            "post_reply_sticker_inline_after_text",
            "post_reply_sticker_context_borrow_enabled",
            "post_reply_sticker_aesthetic_gate_enabled",
            "post_reply_sticker_aesthetic_min_alignment",
        ):
            if key in app_cfg["runtime"]:
                cfg[key] = app_cfg["runtime"][key]
    if isinstance(prepared.get("outbound_settings"), Mapping):
        cfg.update(prepared["outbound_settings"])
    if isinstance(prepared.get("post_reply_sticker_settings"), Mapping):
        cfg.update(prepared["post_reply_sticker_settings"])
    if isinstance(settings, Mapping):
        cfg.update(settings)
    if not bool(cfg.get("post_reply_sticker_enabled", False)):
        return message
    if isinstance(core, dict):
        core["_post_reply_sticker_attempted"] = True
    reply_text = _extract_plain_text(message)
    if not reply_text:
        return message
    already_has_media = _chain_has_visual_or_audio_media(message)
    if isinstance(core, dict) and (core.get("_pending_auto_send_bundled") or core.get("_reaction_media")):
        already_has_media = True
    if already_has_media:
        return message
    semantic = getattr(getattr(application, "tools", None), "semantic", None) if application is not None else None
    context = prepared.get("context")
    candidates = prepared.get("post_reply_sticker_candidates")
    if candidates is None:
        candidates = _load_local_post_reply_sticker_candidates(semantic, context)
    context_borrow_enabled = bool(
        cfg.get(
            "post_reply_sticker_context_borrow_enabled",
            DEFAULT_POST_REPLY_STICKER_CONTEXT_BORROW_ENABLED,
        )
    )
    borrowed_candidates = prepared.get("post_reply_sticker_borrowed_candidates")
    if context_borrow_enabled and borrowed_candidates is None:
        active_buf = borrow_buffer if borrow_buffer is not None else _GROUP_STICKER_BORROW_BUFFER
        borrow_scope = _group_borrow_scope_key(event, prepared) or "default"
        borrowed_candidates = active_buf.recent(borrow_scope, now=now)
    if not candidates and not (context_borrow_enabled and borrowed_candidates):
        return message
    q_emo = prepared.get("post_reply_sticker_emotion_vector")
    q_cnt = prepared.get("post_reply_sticker_content_vector")
    if q_emo is None and q_cnt is None:
        cached_vec = _peek_cached_sticker_query_vector(semantic, context, prepared, reply_text)
        q_emo = cached_vec
        q_cnt = cached_vec
    decision = maybe_select_post_reply_sticker(
        event,
        prepared,
        reply_text=reply_text,
        candidates=candidates or (),
        query_emotion_vector=q_emo,
        query_content_vector=q_cnt,
        already_has_media=already_has_media,
        matcher=matcher,
        borrow_buffer=borrow_buffer,
        context_borrowed_stickers=borrowed_candidates if context_borrow_enabled else (),
        allow_standalone=int(segment_count) <= 1,
        settings=cfg,
        now=now,
        seed=seed,
    )
    if isinstance(core, dict):
        core["_post_reply_sticker_decision"] = decision
    if not decision.selected:
        return message
    read_only_sticker = bool(
        group_decision is not None and not getattr(group_decision, "persist_in_group_directory", True)
    )
    sticker_img = _sticker_image_component(
        decision, semantic=semantic, context=context, read_only=read_only_sticker
    )
    if sticker_img is None:
        return message
    sticker_marker = _build_post_reply_sticker_marker(decision)
    try:
        object.__setattr__(sticker_img, "_companion_v2_post_reply_sticker_marker", sticker_marker)
    except Exception:
        pass
    if isinstance(core, dict):
        core["_sent_post_reply_sticker"] = {
            "source": decision.source,
            "item_id": decision.item_id,
            "placement": decision.placement,
            "marker": sticker_marker,
        }
    chain = getattr(message, "chain", None)
    if isinstance(chain, list):
        if decision.placement == "standalone":
            headers = [part for part in chain if isinstance(part, (Reply, At, AtAll))]
            output = [*headers, sticker_img]
        elif decision.placement == "before_text":
            if decision.source == "catalog":
                try:
                    object.__setattr__(
                        sticker_img,
                        "_companion_v2_reaction_attachment",
                        {"delivery_mode": "separate_message"},
                    )
                except Exception:
                    pass
            first_text_idx = next(
                (idx for idx, part in enumerate(chain) if isinstance(part, Plain)),
                len(chain),
            )
            output = [*chain[:first_text_idx], sticker_img, *chain[first_text_idx:]]
        else:
            # Default after_text for owned catalog stickers delivers as an
            # independent delayed (2.0-5.5s) pure-image bubble guarded by turn
            # epoch so it never glues awkwardly onto the text bubble or steals a
            # newer frame. Ephemeral context-borrowed stickers deliberately omit
            # _companion_v2_reaction_attachment.
            inline_after = bool(cfg.get("post_reply_sticker_inline_after_text", False))
            if decision.source == "catalog" and not inline_after:
                turn_id = str(
                    (core.get("turn_id") if isinstance(core, Mapping) else "")
                    or prepared.get("turn_id")
                    or prepared.get("event_id")
                    or ""
                ).strip()
                try:
                    from .core_reply_reaction_delivery import (
                        _current_group_turn_epoch,
                        current_session_turn_epoch,
                    )
                    group_epoch, _ = _current_group_turn_epoch(event, core)
                    session_epoch, _ = current_session_turn_epoch(event)
                except Exception:
                    group_epoch, session_epoch = 0, 0
                try:
                    object.__setattr__(
                        sticker_img,
                        "_companion_v2_reaction_attachment",
                        {
                            "delivery_mode": "separate_message",
                            "post_reply_sticker": True,
                            "delay_seconds": float(decision.delay_seconds),
                            "turn_epoch": group_epoch,
                            "session_epoch": session_epoch,
                            "turn_id": turn_id,
                        },
                    )
                except Exception:
                    pass
            output = [*chain, sticker_img]
        return _derive(message, output)
    return message
