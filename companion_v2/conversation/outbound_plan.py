"""The additions one reply part carries, derived from its own sealed batch.

Nothing here is decided at delivery time from live settings. The component order
and the quote switches come from the reply settings that were captured when the
turn sealed, the quoted message and the addressed member come from the sealed
inputs, and the part sequence comes from the sealed parts. Both the generation
that sealed the reply and the delivery that dispatches it call this module with
the same immutable inputs, so the message that leaves is the message that was
reviewed -- without a second plan column and without touching the payload hash
that already binds text, originals and their position.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Literal, Protocol

from companion_v2.delivery.plan import CONTENT_KINDS, OutboundPlan


DEFAULT_ORDER = "[]"
MAX_ORDER_KINDS = len(CONTENT_KINDS)

ReplyQuotePolicyMode = Literal["classic", "smart_gap", "smart_pushed", "probabilistic"]
REPLY_QUOTE_POLICIES = frozenset(("classic", "smart_gap", "smart_pushed", "probabilistic"))
DEFAULT_REPLY_QUOTE_POLICY: ReplyQuotePolicyMode = "classic"
SMART_GAP_MIN_INTERVENING_MESSAGES = 2
SMART_GAP_HIGH_LATENCY_SECONDS = 12.0
SMART_PUSHED_MIN_INTERVENING_MESSAGES = 1
SMART_PUSHED_FALLBACK_LATENCY_SECONDS = 60.0


def component_order(settings):
    """The explicit component order one captured snapshot declares, if any."""
    raw = settings.get("component_order", DEFAULT_ORDER)
    if type(raw) is not str or len(raw.encode("utf-8")) > 512:
        raise ValueError("component order requires a short JSON string list")
    try:
        items = json.loads(raw or DEFAULT_ORDER)
    except (ValueError, TypeError) as error:
        raise ValueError("component order requires a JSON string list") from error
    if type(items) is not list or len(items) > MAX_ORDER_KINDS:
        raise ValueError("component order contains too many entries")
    if any(type(item) is not str or item not in CONTENT_KINDS for item in items):
        raise ValueError("component order names an unsupported kind")
    if len(set(items)) != len(items):
        raise ValueError("component order repeats a kind")
    return tuple(items)


def captured_settings(batch):
    """The reply settings sealed with one batch, or an empty snapshot."""
    contributions = json.loads(batch["contributions_json"])
    captured = contributions.get("reply_settings")
    if captured is None:
        return {}
    settings = captured.get("settings")
    if type(settings) is not dict:
        raise ValueError("sealed reply settings are malformed")
    return dict(settings)


def sealed_inputs(runtime, batch_id):
    """The native message number and account of each sealed input, in order."""
    rows = runtime.read_all("SELECT event_json, withdrawn FROM conversation_inputs "
                            "WHERE batch_id = ? ORDER BY position", (batch_id,))
    facts = []
    for row in rows:
        if row["withdrawn"]:
            continue
        document = json.loads(row["event_json"])
        principal = document.get("principal") or {}
        facts.append((str(document.get("event_id", "")), str(principal.get("native_account_id", ""))))
    return tuple(facts)


def _native_number(value):
    """Only a platform message number or account id may be quoted or addressed.

    OneBot v11 ids are signed integers. Some implementations (SnowLuma among
    them) legitimately hand out negative message ids, so a leading ``-`` is part
    of the id rather than a malformed value; dropping it made 引用触发消息 look
    disabled on those hosts.
    """
    if type(value) is not str or not value.isascii():
        return ""
    digits = value[1:] if value.startswith("-") else value
    if not digits.isdecimal():
        return ""
    if not 1 <= len(digits) <= 20 or digits.startswith("0"):
        return ""
    return value


def _native_message_id(value):
    """OneBot message ids are signed integers, unlike account ids."""
    if type(value) is not str or not value.isascii():
        return ""
    digits = value[1:] if value.startswith("-") else value
    if not digits.isdecimal() or not 1 <= len(digits) <= 19 or digits.startswith("0"):
        return ""
    return value


class ReplyQuotePolicy(Protocol):
    """Boundary policy deciding whether a group reply part carries a native quote."""

    def resolve(
        self,
        settings: Mapping[str, Any],
        *,
        text: str,
        target_id: str,
        target_distance: int | None = None,
        response_latency_seconds: float | None = None,
    ) -> str: ...


class ClassicReplyQuotePolicy:
    """Classic fixed policy: quotes whenever enabled and text exceeds ``reply_quote_skip_chars``."""

    def resolve(
        self,
        settings: Mapping[str, Any],
        *,
        text: str,
        target_id: str,
        target_distance: int | None = None,
        response_latency_seconds: float | None = None,
    ) -> str:
        threshold = settings.get("reply_quote_skip_chars", 0)
        if threshold and len("".join(text.split())) <= threshold:
            return ""
        return target_id


class SmartGapReplyQuotePolicy:
    """Deterministic distance & latency quote policy (0 randomness).

    - Forces a quote whenever intervening messages >= 2 OR response latency >= 12s
      (eliminating visual cutting-in illusions on slow replies).
    - Omits redundant quotes when adjacent (distance == 0) and fast (< 12s).
    - At distance == 1, respects ``reply_quote_skip_chars``.
    """

    def resolve(
        self,
        settings: Mapping[str, Any],
        *,
        text: str,
        target_id: str,
        target_distance: int | None = None,
        response_latency_seconds: float | None = None,
    ) -> str:
        if response_latency_seconds is not None and float(response_latency_seconds) >= SMART_GAP_HIGH_LATENCY_SECONDS:
            return target_id
        if target_distance is not None:
            distance = max(0, int(target_distance))
            if distance >= SMART_GAP_MIN_INTERVENING_MESSAGES:
                return target_id
            if distance == 0:
                return ""
        elif response_latency_seconds is not None:
            return ""
        threshold = settings.get("reply_quote_skip_chars", 0)
        if threshold and len("".join(text.split())) <= threshold:
            return ""
        return target_id


class SmartPushedReplyQuotePolicy:
    """Deterministic pushed-count quote policy (zero 12s latency false-positives).

    - Quotes whenever at least 1 intervening message arrived (``pushed >= 1``),
      OR extreme response delay (``>= 60s``), OR a merged multi-target turn.
    - Omits quotes when adjacent (``pushed == 0``) and ``< 60s``, avoiding
      redundant self-quotes during deep-thinking turns in quiet chats.
    """

    def resolve(
        self,
        settings: Mapping[str, Any],
        *,
        text: str,
        target_id: str,
        target_distance: int | None = None,
        response_latency_seconds: float | None = None,
    ) -> str:
        if bool(settings.get("_is_multitarget_route")):
            return target_id
        if target_distance is not None and max(0, int(target_distance)) >= SMART_PUSHED_MIN_INTERVENING_MESSAGES:
            return target_id
        if (
            response_latency_seconds is not None
            and float(response_latency_seconds) >= SMART_PUSHED_FALLBACK_LATENCY_SECONDS
        ):
            return target_id
        return ""


class ProbabilisticReplyQuotePolicy:
    """Distance-weighted probabilistic quote policy (human-like group quoting)."""

    def resolve(
        self,
        settings: Mapping[str, Any],
        *,
        text: str,
        target_id: str,
        target_distance: int | None = None,
        response_latency_seconds: float | None = None,
    ) -> str:
        from .group_view_rhythm import should_attach_probabilistic_quote

        reply_chars = len("".join(str(text or "").split()))
        threshold = settings.get("reply_quote_skip_chars", 0)
        if threshold and reply_chars <= threshold and (target_distance is None or int(target_distance) < 3):
            return ""
        distance = max(0, int(target_distance)) if target_distance is not None else 0
        elapsed = float(response_latency_seconds) if response_latency_seconds is not None else 5.0
        prev_was_self = bool(settings.get("_prev_group_message_was_self", False))
        seed_key = str(settings.get("_quote_seed_key") or target_id)
        attach, _prob = should_attach_probabilistic_quote(
            seed_key=seed_key,
            target_id=target_id,
            reply_chars=reply_chars,
            prev_was_self=prev_was_self,
            elapsed_seconds=elapsed,
            target_distance=distance,
        )
        return target_id if attach else ""


REPLY_QUOTE_POLICY_REGISTRY: MappingProxyType[str, ReplyQuotePolicy] = MappingProxyType({
    "classic": ClassicReplyQuotePolicy(),
    "smart_gap": SmartGapReplyQuotePolicy(),
    "smart_pushed": SmartPushedReplyQuotePolicy(),
    "probabilistic": ProbabilisticReplyQuotePolicy(),
})


def resolve_reply_quote_policy(mode: str | None) -> ReplyQuotePolicy:
    """Resolve the reply quote strategy from ``REPLY_QUOTE_POLICY_REGISTRY``."""
    key = str(mode or DEFAULT_REPLY_QUOTE_POLICY).strip().lower()
    return REPLY_QUOTE_POLICY_REGISTRY.get(key, REPLY_QUOTE_POLICY_REGISTRY[DEFAULT_REPLY_QUOTE_POLICY])


def quote_target(
    settings,
    *,
    text,
    inputs,
    target_distance: int | None = None,
    response_latency_seconds: float | None = None,
):
    """The native message this part quotes, or an empty string."""
    if not settings.get("reply_quote_enabled", False):
        return ""
    if not settings.get("reply_quote_group_enabled", True):
        return ""
    if not inputs:
        return ""
    target_id = _native_message_id(inputs[0][0])
    if not target_id:
        return ""
    policy = resolve_reply_quote_policy(settings.get("reply_quote_policy"))
    return policy.resolve(
        settings,
        text=text,
        target_id=target_id,
        target_distance=target_distance,
        response_latency_seconds=response_latency_seconds,
    )


def mention_targets(settings, *, inputs):
    """The members this part addresses by platform account, if enabled."""
    if not settings.get("reply_mention_speaker_enabled", False) or not inputs:
        return ()
    sender = _native_number(inputs[0][1])
    return (sender,) if sender else ()


def outbound_plan(
    *,
    settings,
    scope_kind,
    sequence,
    first_text_sequence,
    text,
    inputs,
    target_distance: int | None = None,
    response_latency_seconds: float | None = None,
):
    """The sealed additions for one part, or None when it carries none."""
    order = component_order(settings)
    quote, mentions = "", ()
    # A quote names the message this turn answers, so it belongs to the first
    # visible answer of the turn; addressing the speaker follows the same rule.
    if (scope_kind == "group" and text.strip()
            and (sequence == first_text_sequence or not settings.get("reply_quote_first_part_only", True))):
        quote = quote_target(
            settings,
            text=text,
            inputs=inputs,
            target_distance=target_distance,
            response_latency_seconds=response_latency_seconds,
        )
        mentions = mention_targets(settings, inputs=inputs)
    plan = OutboundPlan(quote, mentions, (), order)
    return None if plan.empty else plan


def first_text_sequence(parts):
    """The sequence number of the first part that carries visible text."""
    for index, text in enumerate(parts, 1):
        if isinstance(text, str) and text.strip():
            return index
    return 0
