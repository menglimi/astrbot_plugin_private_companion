"""Trusted, bounded inputs to the supervised contact worker."""

from dataclasses import dataclass
from datetime import datetime, timezone

from companion_v2.conversation.native_turns import private_window_input_after
from companion_v2.execution.models import TaskContext
from companion_v2.conversation.voice_reply import VoiceReplyPolicy

from .configuration import PURPOSES
from .models import Thought, ThoughtKind


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def contact_window_input_changed(runtime, context, draft):
    checked_at = draft.get("input_checked_at") or draft.get("opened_at")
    return bool(checked_at and draft.get("administrator_test") is not True
                and private_window_input_after(runtime, context.scope, datetime.fromisoformat(checked_at)))


def contact_group_input_changed(
    runtime,
    context,
    draft,
    peers=None,
    *,
    preferences=None,
    known_contexts=(),
    coordinator=None,
):
    """True when ANY private peer (including ``context`` itself) received new input after ``checked_at``."""
    checked_at_raw = draft.get("input_checked_at") or draft.get("opened_at")
    if not checked_at_raw or draft.get("administrator_test") is True or context is None:
        return False
    try:
        checked_at = datetime.fromisoformat(checked_at_raw)
    except (TypeError, ValueError):
        return False
    checked_utc = _as_utc(checked_at)
    if private_window_input_after(runtime, context.scope, checked_at):
        return True

    if coordinator is None:
        from .linked_group import LinkedProactiveCoordinator
        coordinator = LinkedProactiveCoordinator(runtime)

    if peers is None:
        peers = coordinator.suppression_peers(
            context, preferences=preferences, known_contexts=known_contexts,
        )

    seen: set[str] = set()
    for peer in (context, *tuple(peers)):
        if peer is None:
            continue
        pkey = getattr(peer, "key", None)
        if pkey:
            if pkey in seen:
                continue
            seen.add(pkey)
        if peer is not context and private_window_input_after(runtime, peer.scope, checked_at):
            return True
        # Catch persisted inputs/turns/observations on BOTH ``context`` and peers that
        # arrived strictly after ``checked_at`` (e.g. post-restart or cross-worker writes).
        latest_in = coordinator.member_latest_input_at(peer)
        if latest_in is not None and _as_utc(latest_in) > checked_utc:
            return True
    return False


@dataclass(frozen=True)
class ContactIntent:
    purpose: str
    thought: Thought

    def __post_init__(self):
        if self.purpose not in PURPOSES or not isinstance(self.thought, Thought):
            raise ValueError("contact intent requires a registered purpose and thought")
        if self.thought.kind is not ThoughtKind.CONVERSATION or self.thought.evidence.assets:
            raise ValueError("contact text worker needs text evidence; attachments require their own delivery owner")
        if len(self.thought.summary) > 8192 or len(self.thought.evidence.sources) > 16:
            raise ValueError("contact inputs must be bounded")


@dataclass(frozen=True)
class ContactJob:
    context: TaskContext
    intent: ContactIntent
    role_instruction: str
    request_hash: str
    preference_token: str
    source_hashes: tuple[str, ...]
    feasible_count: int
    weight_used: bool
    history: dict | None = None
    interaction: dict | None = None
    automatic_origin: dict | None = None
    last_reply: dict | None = None
    presentation_settings: dict | None = None
    segmentation_settings: dict | None = None
    # The exact task deadline the contact must finish inside. Optional memory
    # recall borrows it as the query-session expiry so a session can never
    # outlive the message it was captured for.
    deadline_at: datetime | None = None
    administrator_test: bool = False
    diagnostic_source_backed: bool = False
    diagnostic_origin: dict | None = None
    expression_style: dict | None = None
    dialogue_history: dict | None = None
    diagnostic_image_intent: str | None = None
    diagnostic_generated_image: bool = False
    voice_policy: VoiceReplyPolicy | None = None
    voice_reply_always: bool = False
    plan: dict | None = None
    plan_call_id: str | None = None
    plan_usage_known: bool = False
    prospective_activation: dict | None = None
    diagnostic_allow_linked_accounts: bool = False
    soul_card: object | None = None
