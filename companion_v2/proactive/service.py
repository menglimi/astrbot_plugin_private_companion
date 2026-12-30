"""One explicit opportunity, one supervised model decision, one durable delivery.

Trusted producers, including the conversation scheduler, supply the cause and
current persona; interrupted model work is never silently replayed.
"""

import asyncio
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import asdict, replace
from datetime import date, datetime, time, timedelta, timezone
from difflib import SequenceMatcher
import inspect
import json
import logging
import math
import re
from zoneinfo import ZoneInfo

from companion_v2.agenda.planning_config import configured_annual_calendars
from companion_v2.capabilities.memory_push import (DEFAULT_MEMORY_PUSH, PUSH_PROACTIVE_MESSAGE, MemoryPushRecord,
    push_bot_identity_metadata, push_memory, push_memory_id, resolve_push_user_name, sanitize_memory_push_id)
from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation.foreground import (
    BackgroundPromptTrigger, ContextContribution, ContributionState, ModelDraft, PromptMaterial, PromptRequest,
    SealedForegroundContext,
)
from companion_v2.conversation.messages import source_from_document
from companion_v2.conversation.reply_preparation import observed_statements, trim_blank_edges
from companion_v2.conversation.reply_settings import ReplySettings, voice_policy
from companion_v2.conversation.segmentation import SegmentationPolicy, part_gap_seconds
from companion_v2.conversation.text_processing import (TEXT_DEFAULTS, strip_internal_expression_protocol,
                                                       text_policy)
from companion_v2.conversation.voice_reply import (VoiceReplyPolicy, detected_speech_language,
                                                    strip_voice_markup)
from companion_v2.delivery.media import image_manifest, manifest_hash
from companion_v2.delivery.plan import DeliveryContent, PokePlan, VoicePlan
from companion_v2.delivery.service import DeliveryRequest
from companion_v2.delivery.history import HistoricalText, VERSION as HISTORY_VERSION
from companion_v2.execution.models import (Lane, ProviderBinding, SideEffect, TERMINAL, TaskDefinition, TaskError,
    TaskRegistration, TaskResult, TaskSpec, digest, encode, require, stamp)
from companion_v2.execution.runner import CAPACITY_REFUSALS, ExactTaskRunner, RunResult
from companion_v2.execution.service import outcome
from companion_v2.expression.configuration import read_settings as expression_settings
from companion_v2.expression.review import reviewed_text
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef, normalize_utc
from companion_v2.model_gateway.models import ModelCompletion, ModelEnvelope, ModelTaskProfile, is_released
from companion_v2.relationships.private_access import REVOCABLE_ABSENCE_CODES
from companion_v2.role_work.soul_profile import (
    PersonaSoulProfile,
    _is_legacy_polluted_heuristic,
    extract_soul_profile_heuristic,
    read_soul_profile_enabled,
    should_decoupled_auto_voice,
    soul_owner_key,
)
from companion_v2.role_work.life.timezone_policy import resolve_role_timezone_policy
from companion_v2.role_work.state import humanized
from companion_v2.sources.repositories import SourceRepository
from companion_v2.sources.dependencies import validation_batch
from companion_v2.storage.models import OperationState
from companion_v2.storage.read_cache import cached_read
from companion_v2.system_prompts.context import SystemPromptContext
from companion_v2.storage.repositories import OperationRepository

from companion_v2.conversation.native_turns import private_window_input_after

from .configuration import GROUP, PURPOSES
from .afterglow import (
    ACTIVE_AFTERGLOW_SIGNALS,
    AfterglowStateStore,
    ForegroundTurnSignals,
    PROACTIVE_SHARED_TASK_PROMPT,
    STAGE1_DELAY_MIN_MINUTES,
    STAGE2_DELAY_MIN_MINUTES,
    afterglow_stage_of,
    analyze_persona_proactive_profile,
    classify_foreground_turn_signals,
    is_unanswered_afterglow,
    reset_boundary_at,
    should_decoupled_pre_poke,
)
from .cache_sharing import (
    DEFAULT_CACHE_SHARING_HISTORY_TURNS,
    apply_cache_sharing,
    extract_multi_turn_history,
)
from .reactive_continuation import (
    DEFAULT_COMPOSE_PROTOCOL,
    LEGACY_ONLY_SOURCE_OWNERS,
    ReactiveContinuationBuilder,
    parse_proactive_prose_output,
    should_use_reactive_continuation,
)
from .budget import DIAGNOSTIC_TASK_PREFIX, ContactBudget, local_day_start
from .cadence import (
    DEFAULT_CADENCE_ENGINE,
    DEFAULT_EXPRESSION_STYLE,
    LLM_ASSIST_TIMEOUT_SECONDS,
    ProactiveCadenceAssistant,
    analyze_recent_cadence,
)
from .contact_models import ContactIntent, ContactJob, contact_group_input_changed, contact_window_input_changed
from .linked_group import interaction_latest_input_changed
from .generated_images import DIAGNOSTIC_PROMPT, ProactiveImages
from .inspirations import ProactiveInspirations
from .persona_judge import (KIND as JUDGE_KIND, PersonaJudge, JudgeVerdict, exempt_purposes, judge_output,
                            judge_request, prescreen_proactive_draft, signature_for)
from .platform_circuit import ProactivePlatformCircuit
from .news_events import SOURCE_OWNER as NEWS_SOURCE_OWNER, news_provenance
from .planner import ProactivePlanner
from .preferences import ProactivePreferences
from .prospective import (
    apply_stage1_prospective_outcome,
    build_stage1_prospective_bundle,
    commit_delivered_prospective_activation,
    filter_suppressed_prospective_memory_contributions,
    format_stage1_prospective_contribution,
    reconcile_prospective_reengagement,
    record_soft_miss,
)
from .prompts import (_NON_VOICE_PROACTIVE_PURPOSES, _compact_role_expression_suffix, _recent_timing,
                      coerce_contact_decision_data,
                      contact_output, dedup_guidance, extract_proactive_self_check,
                      history_round_groups, local_time_fields, news_presentation_instruction,
                      normalize_contact_decision_data, parse_contact_json_object,
                      proactive_presentation_instruction, proactive_segmentation_instruction,
                      prompt_sections, request_for, split_proactive_role_instruction)
from . import rhythm as proactive_rhythm
from .staged_prompts import plan_output, plan_request_for, write_output, write_request_for
from .official_alert_events import SOURCE_OWNER as OFFICIAL_ALERT_SOURCE_OWNER, attribution_suffix
from .reminder_events import reminder_voice_marker


CONTACT_KIND = "proactive.compose"
PLAN_KIND = "proactive.plan"
CONTACT_BUDGET_SECONDS = 180
CONTACT_MARGIN_SECONDS = 30
CONTACT_PROVIDER_TIMEOUT_SECONDS = CONTACT_BUDGET_SECONDS - CONTACT_MARGIN_SECONDS
PLAN_BUDGET_SECONDS = 90
PLAN_MARGIN_SECONDS = 15
PLAN_PROVIDER_TIMEOUT_SECONDS = PLAN_BUDGET_SECONDS - PLAN_MARGIN_SECONDS
INFLIGHT_PROACTIVE_KINDS = (PLAN_KIND, CONTACT_KIND, JUDGE_KIND)


def _admitted_contact_deadline(
    opportunity_expires_at: datetime,
    *,
    at: datetime,
    two_stage: bool = False,
) -> datetime:
    """Guarantee an already-admitted proactive task a viable execution window.

    ``opportunity.expires_at`` bounds when an opportunity may be admitted. Once
    admitted near the tail of that window (e.g. ~50s before expiry), extending
    the task execution deadline to at least the configured stage budget keeps
    pre-compose checks and large-context primary calls from being starved while
    preserving the 7-day upper cap.
    """
    min_budget_seconds = (
        PLAN_BUDGET_SECONDS + CONTACT_BUDGET_SECONDS
        if two_stage
        else CONTACT_BUDGET_SECONDS
    )
    floored = max(opportunity_expires_at, at + timedelta(seconds=min_budget_seconds))
    return min(floored, at + timedelta(days=7))


def is_cooldown_exempt_origin(origin):
    """True only for time-critical reminders/alerts or explicit burst continuations."""
    if not isinstance(origin, dict):
        return False
    if "reminder_voice_event" in origin:
        return True
    if "official_alert_event" in origin or "official_alert_pending" in origin:
        return True
    if "burst_event" in origin or "micro_continuation_event" in origin:
        return True
    calendar_marker = origin.get("calendar_event")
    if isinstance(calendar_marker, dict) and calendar_marker.get("purpose", "reminder") == "reminder":
        return True
    return False


def cross_trigger_cooldown(preferences, origin=None):
    """Mutual cooldown window between non-urgent proactive triggers."""
    base = timedelta(seconds=proactive_rhythm.base_interval_seconds(preferences))
    if isinstance(origin, dict):
        stage = afterglow_stage_of(origin)
        if stage == 1:
            return min(base, timedelta(minutes=STAGE1_DELAY_MIN_MINUTES))
        if stage == 2:
            return min(base, timedelta(minutes=STAGE2_DELAY_MIN_MINUTES))
        if isinstance(origin.get("followup_event"), dict):
            return min(base, timedelta(minutes=proactive_rhythm.followup_after_minutes(preferences)))
        morning = origin.get("morning_event")
        if isinstance(morning, dict) and morning.get("action") == "wake_nudge":
            nudge_minutes = max(1, int(preferences.values.get("morning_nudge_delay_minutes", 25)))
            return min(base, timedelta(minutes=nudge_minutes))
    return base
JUDGE_TIMEOUT_SECONDS = 90
JUDGE_MARGIN_SECONDS = 15
JUDGE_PROVIDER_TIMEOUT_SECONDS = JUDGE_TIMEOUT_SECONDS - JUDGE_MARGIN_SECONDS
# A manual diagnostic composes on the same single background lane as automatic
# contact work. Wait for a free slot instead of reporting the collision as an
# admission denial; the bound keeps the operator's test from hanging on a long
# automatic composition.
CONTACT_SLOT_WAIT_SECONDS = 20.0
_CONTACT_SLOT_POLL_SECONDS = 0.2
CONTACT_LANE_BUSY = "proactive_lane_busy"
PRE_COMPOSE_SKIP_REPEAT_THRESHOLD = 2
PRE_COMPOSE_SKIP_COOLDOWN_MINUTES = 45
EVENT_SKIP_COOLDOWN_MINUTES = 20
EVENT_SKIP_BACKOFF_MINUTES: tuple[int, ...] = (20, 60, 180)
PROACTIVE_WINDOW_HOURLY_CAP = 6
PROACTIVE_SELF_HISTORY_CAP = 4
_PUSHED_CONTACT_CACHE_MAX = 2048
AFTERGLOW_DANGLING_EXEMPT_MIN_SCORE = 50
AFTERGLOW_DANGLING_EXEMPT_MARGIN = 15
_COOLDOWN_EVENT_TRIGGERS = frozenset({
    "reality_location_event",
    "news_event",
    "screen_event",
    "weather_event",
    "weather_change_event",
    "balance_event",
    "calendar_event",
    "meal_event",
    "greeting_event",
    "followup_event",
    "open_loop_event",
    "activity_event",
    "growth_event",
    "journal_event",
    "reminiscence_event",
})
_COOLDOWN_EXEMPT_EVENT_TRIGGERS = frozenset({
    "relationship_event",
    "reminder_voice_event",
})
_PRE_COMPOSE_VOLUNTARY_PURPOSES = frozenset({
    "chat", "care", "affection", "play", "invitation", "repair",
})
_PRE_COMPOSE_REPEATABLE_SKIP_REASONS = frozenset({
    "model_decision", "persona_review", "low_confidence",
    "duplicate", "continuation_after_silence",
})
_SEGMENTATION_DEFAULTS = asdict(SegmentationPolicy())
_SEGMENTATION_KEYS = frozenset(_SEGMENTATION_DEFAULTS)
_SEGMENTATION_SETTINGS_KEYS = _SEGMENTATION_KEYS | frozenset((
    "part_gap_ms", "part_gap_mode", "part_gap_min_ms", "part_gap_max_ms", "part_gap_log_base",
    "state_pacing_factor", "role_energy", "role_sleepy"))
_DEDUP_PUNCT_RE = re.compile(r"[\s。！？!?…~～、，,.;；:：\"'“”‘’（）()【】\[\]·—\-]+")
NEAR_DEDUP_MIN_CHARS = 18
NEAR_DEDUP_LENGTH_RATIO = 0.65
NEAR_DEDUP_SEQUENCE_RATIO = 0.78
NEAR_DEDUP_BIGRAM_JACCARD = 0.72
NEAR_DEDUP_COMBINED_JACCARD = 0.65
NEAR_DEDUP_COMBINED_SEQUENCE = 0.62
logger = logging.getLogger(__name__)


def _normalize_dedup_text(text):
    if not isinstance(text, str):
        return ""
    return _DEDUP_PUNCT_RE.sub("", text).lower()


def _char_bigrams(text):
    if len(text) < 2:
        return frozenset((text,)) if text else frozenset()
    return frozenset(text[index:index + 2] for index in range(len(text) - 1))


def _duplicate_match_reason(candidate, existing, *, allow_approximate=True):
    """Return ``exact_repeat``, ``near_repeat``, or ``None`` for two proactive bodies."""
    if not isinstance(candidate, str) or not isinstance(existing, str):
        return None
    if " ".join(candidate.split()) == " ".join(existing.split()):
        return "exact_repeat"
    if not allow_approximate:
        return None
    first = _normalize_dedup_text(candidate)
    second = _normalize_dedup_text(existing)
    if not first or not second:
        return None
    if first == second:
        return "near_repeat"
    if len(first) < NEAR_DEDUP_MIN_CHARS or len(second) < NEAR_DEDUP_MIN_CHARS:
        return None
    shorter, longer = (len(first), len(second)) if len(first) <= len(second) else (len(second), len(first))
    if shorter / longer < NEAR_DEDUP_LENGTH_RATIO:
        return None
    seq_ratio = SequenceMatcher(None, first, second).ratio()
    if seq_ratio >= NEAR_DEDUP_SEQUENCE_RATIO:
        return "near_repeat"
    first_bg, second_bg = _char_bigrams(first), _char_bigrams(second)
    union = len(first_bg | second_bg)
    if not union:
        return None
    jaccard = len(first_bg & second_bg) / union
    if jaccard >= NEAR_DEDUP_BIGRAM_JACCARD or (
        jaccard >= NEAR_DEDUP_COMBINED_JACCARD and seq_ratio >= NEAR_DEDUP_COMBINED_SEQUENCE
    ):
        return "near_repeat"
    return None


def role_state_for_prompt(summary, purpose, *, injection_mode="full", intensity=None):
    """Keep bodily status out of generic proactive contact prompts.

    Hunger and health are useful to meal, care or environment contacts, but a
    playful or chatty contact that receives "hungry" as a live field tends to
    turn it into a status report and invent the user's eating habits. Keep the
    rest of the already-reviewed state material intact so pacing and sleep
    presentation continue to use the same contract.

    When ``injection_mode == "feeling_only"`` (or ``intensity == 0``), strip
    numeric energy, mood axes, and numeric sleep telemetry while preserving
    existing subjective feeling text and awake/asleep state.
    """

    if not isinstance(summary, dict) or purpose is None:
        return summary
    result = dict(summary)
    purpose = str(purpose)
    if purpose not in ("meal", "environment"):
        result.pop("hunger", None)
    if purpose not in ("meal", "care", "environment"):
        result.pop("health", None)
    if injection_mode == "feeling_only" or intensity == 0:
        result.pop("energy", None)
        result.pop("mood_axes", None)
        result.pop("location", None)
        sleep = result.get("sleep_execution")
        if isinstance(sleep, dict):
            exec_state = sleep.get("state")
            if isinstance(exec_state, str) and exec_state in ("awake", "sleeping", "interrupted"):
                result["sleep_execution"] = {"state": exec_state}
                note = sleep.get("sleep_progress_note")
                if isinstance(note, str) and note.strip():
                    result["sleep_execution"]["sleep_progress_note"] = note.strip()
            else:
                result.pop("sleep_execution", None)
    return result or None


def contact_profile(provider, *, max_output_tokens=1024,
                    timeout_seconds=CONTACT_PROVIDER_TIMEOUT_SECONDS):
    return ModelTaskProfile(CONTACT_KIND, Lane.BACKGROUND, provider,
        PROACTIVE_SHARED_TASK_PROMPT,
        max_output_tokens=max_output_tokens, timeout_seconds=timeout_seconds,
        prompt_sections=prompt_sections())


def plan_profile(provider, *, max_output_tokens=1024,
                 timeout_seconds=PLAN_PROVIDER_TIMEOUT_SECONDS,
                 reasoning_policy="off"):
    return ModelTaskProfile(PLAN_KIND, Lane.BACKGROUND, provider,
        PROACTIVE_SHARED_TASK_PROMPT,
        max_output_tokens=max_output_tokens, timeout_seconds=timeout_seconds,
        reasoning_policy=reasoning_policy)


def _push_scope(kind):
    """推送用的会话口径：对外只区分私聊与群聊，其余一律 ``unknown``。

    V2 自己的 ScopeKind 里还有 thread/device/system，那些不是接收方认识的口径；
    硬塞过去只会让它在可见性判定里走进一条没人验证过的分支。
    """

    value = getattr(kind, "value", "")
    return value if value in ("private", "group") else "unknown"


def persona_judge_profile(provider, *, max_output_tokens=260,
                          timeout_seconds=JUDGE_PROVIDER_TIMEOUT_SECONDS,
                          reasoning_policy="off"):
    """The post-draft persona judgement, as its own registered background task.

    The host registers this profile next to the contact profile; without it the
    judgement is unavailable and an enabled judge withholds the contact instead
    of sending it unjudged.
    """
    return ModelTaskProfile(JUDGE_KIND, Lane.BACKGROUND, provider,
        PROACTIVE_SHARED_TASK_PROMPT,
        max_output_tokens=max_output_tokens, timeout_seconds=timeout_seconds,
        reasoning_policy=reasoning_policy)


def _segmentation_policy(settings):
    values = settings if isinstance(settings, dict) else {}
    return SegmentationPolicy(**{key: values.get(key, default)
                                 for key, default in _SEGMENTATION_DEFAULTS.items()})


EXTERNAL_MEMORY_TIMEOUT_SECONDS = 8.0
EXTERNAL_MEMORY_LIMIT = 8
EXTERNAL_MEMORY_MAX_CHARS = 2400
EXTERNAL_MEMORY_QUERY_MAX_CHARS = 360
LINKED_ACCOUNT_CONTEXT_MAX_CHARS = 2000
_EXTERNAL_MEMORY_ITEM_FIELDS = (
    "id", "content", "occurred_at", "source",
    "source_session_id", "source_user_id", "source_bot_id", "source_original_bot_id",
)


def _compact_query_text(text, *, max_chars):
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return ""
    return cleaned[:max_chars].strip()


def _evidence_query_summary(records, *, max_chars=80):
    parts, seen = [], set()
    used = 0
    for record in records[:3]:
        payload = getattr(record, "payload", "")
        if not isinstance(payload, str) or not payload.strip():
            continue
        candidates = []
        try:
            data = json.loads(payload)
        except (TypeError, ValueError):
            data = None
        if isinstance(data, Mapping):
            for key in ("place", "previous_place", "title", "headline", "summary",
                        "activity_note", "meaning", "text", "body"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    candidates.append(value)
        else:
            candidates.append(payload)
        for candidate in candidates:
            snippet = _compact_query_text(candidate, max_chars=48)
            if not snippet or snippet in seen:
                continue
            extra = len(snippet) + (1 if parts else 0)
            if used + extra > max_chars:
                remaining = max_chars - used - (1 if parts else 0)
                if remaining >= 8:
                    snippet = snippet[:remaining].strip()
                    if snippet and snippet not in seen:
                        parts.append(snippet)
                        seen.add(snippet)
                return " ".join(parts)
            parts.append(snippet)
            seen.add(snippet)
            used += extra
    return " ".join(parts)


def _recent_user_query_summary(dialogue, *, max_items=3, max_chars=120):
    parts, seen = [], set()
    used = 0
    for item in reversed(dialogue or ()):
        if not isinstance(item, Mapping):
            continue
        messages = item.get("messages")
        entries = tuple(reversed(messages)) if isinstance(messages, (list, tuple)) else (item,)
        for message in entries:
            if not isinstance(message, Mapping) or message.get("role") != "user":
                continue
            snippet = _compact_query_text(message.get("text", ""), max_chars=60)
            if not snippet or snippet in seen:
                continue
            extra = len(snippet) + (1 if parts else 0)
            if used + extra > max_chars:
                remaining = max_chars - used - (1 if parts else 0)
                if remaining >= 8:
                    snippet = snippet[:remaining].strip()
                    if snippet and snippet not in seen:
                        parts.append(snippet)
                        seen.add(snippet)
                return " ".join(parts)
            parts.append(snippet)
            seen.add(snippet)
            used += extra
            if len(parts) >= max_items:
                return " ".join(parts)
    return " ".join(parts)


def _proactive_memory_query(local_fields, purpose, thought_summary, records, dialogue,
                            *, max_chars=EXTERNAL_MEMORY_QUERY_MAX_CHARS):
    """Build a bounded, high-recall proactive query anchored on the local date."""
    segments = []
    if isinstance(local_fields, Mapping):
        local_date = str(local_fields.get("local_date") or "").strip()
        if local_date:
            segments.append(local_date)
            minutes_until_midnight = local_fields.get("minutes_until_midnight")
            if isinstance(minutes_until_midnight, int) and 0 <= minutes_until_midnight <= 180:
                try:
                    segments.append((date.fromisoformat(local_date) + timedelta(days=1)).isoformat())
                except ValueError:
                    pass
        for key in ("weekday", "period", "holiday"):
            value = str(local_fields.get(key) or "").strip()
            if value:
                segments.append(value)
    purpose_label = PURPOSES.get(purpose, "")
    if purpose_label:
        segments.append(purpose_label)
    thought = _compact_query_text(thought_summary, max_chars=80)
    if thought:
        segments.append(thought)
    evidence = _evidence_query_summary(records, max_chars=80)
    if evidence:
        segments.append(evidence)
    utterances = _recent_user_query_summary(dialogue, max_items=3, max_chars=120)
    if utterances:
        segments.append(utterances)
    deduped = []
    for segment in segments:
        if segment and segment not in deduped:
            deduped.append(segment)
    return " ".join(deduped)[:max_chars].strip()


def _build_proactive_voice_policy(presentation):
    """Build proactive ``(VoiceReplyPolicy, voice_reply_always)`` honoring ``voice_enabled``."""
    voice_reply_always = (
        bool(presentation.get("voice_enabled"))
        and str(presentation.get("voice_trigger_mode") or "").strip().lower() == "always"
    )
    proactive_voice_settings = {**presentation, "voice_enabled": True}
    if (
        not voice_reply_always
        and str(proactive_voice_settings.get("voice_trigger_mode") or "").strip().lower() == "always"
    ):
        proactive_voice_settings["voice_trigger_mode"] = "adaptive"
    return voice_policy(proactive_voice_settings), voice_reply_always


class ProactiveContacts:
    def __init__(self, configuration, memory_push=None):
        self.configuration, self.runtime = configuration, configuration.runtime
        self.system_prompts = SystemPromptContext(self.runtime)
        # 推送端口是旁路：它记录角色说过的话，但不参与「说不说、说什么」的决定。
        self.memory_push = DEFAULT_MEMORY_PUSH if memory_push is None else memory_push
        self.sources, self.operations = SourceRepository(self.runtime), OperationRepository(self.runtime)
        self.platform_circuit = ProactivePlatformCircuit(self.runtime)
        self.budget = ContactBudget(self.runtime)
        self.history = self.schedule = self.semantics = None
        self.images = ProactiveImages(self.runtime)
        self.inspirations = ProactiveInspirations(self)
        # Optional: an unwired host or an unavailable memory leaves proactive
        # contact exactly as it was, and a memory failure never withholds a
        # message the user may be waiting for.
        self.memory_context = None
        self.external_memory_reader = None
        self._application = None
        self._linked_coordinator = None
        self.role_state = self.life_context = self.calendar = None
        self.expression_context = self.expression_review = None
        self.foreground_prefix_cache = None
        self.reactive_prefix_store = None
        self.soul_profiles = None
        self.laya_decision_resolver = None
        self.decision_provider_resolver = None
        self.cadence_assistant = ProactiveCadenceAssistant()
        self.persona_judge = PersonaJudge(self.runtime)
        self._pending, self._plan_results, self._invocations = {}, {}, set()
        self._pushed_contact_ids = OrderedDict()
        self._closed = False
        self.gateway = self.runner = self.plan_runner = self.generation = self.judge_runner = None
        self.registrations = (TaskRegistration(TaskDefinition(CONTACT_KIND, GROUP, GROUP, Lane.BACKGROUND,
            side_effect=SideEffect.LOCAL, binding=ProviderBinding(GROUP, "local", "1", "contact-worker-1"),
            timeout_seconds=CONTACT_BUDGET_SECONDS, max_attempts=1, concurrency=2), self.validate),
            TaskRegistration(TaskDefinition(PLAN_KIND, GROUP, GROUP, Lane.BACKGROUND,
                side_effect=SideEffect.NONE, timeout_seconds=PLAN_BUDGET_SECONDS, max_attempts=1, concurrency=2),
                self.validate_plan),
            TaskRegistration(TaskDefinition(JUDGE_KIND, GROUP, GROUP, Lane.BACKGROUND,
                side_effect=SideEffect.LOCAL, binding=ProviderBinding(GROUP, "local", "1", "contact-judge-1"),
                timeout_seconds=JUDGE_TIMEOUT_SECONDS, max_attempts=1, concurrency=2), self.validate_judge))

    def attach(self, gateway, delivery, *, require_running, notify):
        if self.gateway is not None or gateway.runtime is not self.runtime or delivery.runtime is not self.runtime:
            raise ValueError("contact worker must share its original gateway and delivery runtime")
        self.gateway, self.delivery, self.tasks = gateway, delivery, gateway.tasks
        self.require_running, self.notify = require_running, notify
        self.preferences = ProactivePreferences(self.configuration, self.tasks)
        self.runner = ExactTaskRunner(self.tasks, frozenset({CONTACT_KIND}), self._generate,
                                      retain_refusals=True)
        self.plan_runner = ExactTaskRunner(self.tasks, frozenset({PLAN_KIND}), self._plan_generate,
                                           retain_refusals=True)
        self.judge_runner = ExactTaskRunner(self.tasks, frozenset({JUDGE_KIND}), self._judge_generate)

    def attach_semantics(self, semantics):
        if self.semantics is not None or semantics.app.runtime is not self.runtime:
            raise ValueError("contact reactions require the original semantic service")
        self.semantics = semantics
        if self.images.app is None:
            self.images.app = semantics.app

    def attach_memory(self, memory):
        """Bind the relationship's memory read owner, exactly as replies do.

        The host passes the same service ``ConversationMessages`` receives, so a
        proactive message and a reply read one memory. The binding fails loudly
        at construction time instead of silently dropping every later contact's
        memory material, but it stays optional: a host that never calls this
        keeps today's behaviour.
        """
        if memory is None or memory.runtime is not self.runtime:
            raise ValueError("proactive memory must use the contact worker's original runtime")
        if self.memory_context is not None and self.memory_context is not memory.context:
            raise ValueError("proactive memory owner cannot be replaced")
        self.memory_context = memory.context

    def attach_external_memory(self, reader):
        """Bind an optional async read-only external memory bridge for background contacts."""
        if reader is not None and not callable(reader):
            raise ValueError("external memory reader must be callable or None")
        self.external_memory_reader = reader

    def is_soul_profile_enabled(self, context) -> bool:
        """Return True ONLY when ``role.soul.profile_enabled`` is explicitly enabled (default False)."""
        return read_soul_profile_enabled(self.configuration, context)

    def attach_application(self, application):
        """Bind optional host application reference for linked-account context reads."""
        self._application = application

    def bind_linked_coordinator(self, coordinator):
        """Bind optional LinkedProactiveCoordinator for group-wide admission/compose gates."""
        self._linked_coordinator = coordinator

    def _linked_coordinator_instance(self):
        coordinator = getattr(self, "_linked_coordinator", None)
        if coordinator is not None:
            return coordinator
        schedule = getattr(self, "schedule", None)
        if schedule is not None:
            bound = getattr(schedule, "_linked_coordinator", None)
            if bound is not None:
                return bound
        from .linked_group import LinkedProactiveCoordinator
        router = getattr(getattr(self, "delivery", None), "private_account_router", None)
        if router is not None:
            return LinkedProactiveCoordinator(
                self.runtime,
                resolve_context=getattr(router, "resolve", None),
                check_persona=getattr(getattr(router, "app", None), "private_account_link_persona", None),
                account_available=getattr(router, "available", None),
            )
        if schedule is not None and callable(getattr(schedule, "_linked_coordinator_instance", None)):
            return schedule._linked_coordinator_instance()
        return LinkedProactiveCoordinator(self.runtime)

    def _suppression_contexts(self, context, *, preferences=None, at=None):
        coordinator = self._linked_coordinator_instance()
        known = ()
        schedule = getattr(self, "schedule", None)
        if schedule is not None and callable(getattr(schedule, "_known_linked_contexts", None)):
            known = schedule._known_linked_contexts()
        if preferences is None and context is not None:
            try:
                pref_res = self.preferences.read(
                    context, observed_at=at or (self.tasks.now() if self.tasks is not None else None),
                )
                if pref_res.is_success:
                    preferences = pref_res.unwrap()
            except Exception:
                preferences = None
        routing_group = coordinator.active_group(context)
        peers = coordinator.suppression_peers(
            context, preferences=preferences, known_contexts=known, routing_group=routing_group,
        )
        return coordinator, routing_group, peers

    @staticmethod
    def _parse_utc_iso(raw_ts) -> datetime | None:
        if isinstance(raw_ts, datetime):
            return normalize_utc(raw_ts, field="proactive timestamp")
        if not isinstance(raw_ts, str) or not raw_ts.strip():
            return None
        text = raw_ts.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            return normalize_utc(datetime.fromisoformat(text), field="proactive timestamp")
        except ValueError:
            return None

    def _linked_activity_timing(self, context, at, *, preferences=None):
        """Return cross-platform latest dialogue timestamps when peer context/presence is active."""
        if context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return None
        coordinator, _rg, peers = self._suppression_contexts(context, preferences=preferences, at=at)
        if len(peers) <= 1:
            return None
        rhythm = getattr(getattr(self, "schedule", None), "rhythm", None)
        snap = coordinator.group_latest_activity(
            context, peers, at=at, rhythm=rhythm, history=self.history,
        )
        out = {}
        if snap.latest_input_at is not None:
            out["latest_input_at"] = stamp(snap.latest_input_at)
        if snap.latest_reply_at is not None:
            out["latest_reply_at"] = stamp(snap.latest_reply_at)
        return out or None

    def _linked_group_contexts(self, context):
        coordinator = self._linked_coordinator_instance()
        group = coordinator.active_group(context)
        if group is None:
            return None, None, (context,)
        known = ()
        schedule = getattr(self, "schedule", None)
        if schedule is not None and callable(getattr(schedule, "_known_linked_contexts", None)):
            known = schedule._known_linked_contexts()
        resolved = coordinator.resolve_member_contexts(context, group, known_contexts=known)
        return coordinator, group, tuple(ctx for _, ctx in resolved) or (context,)

    @staticmethod
    def _cache_sharing_eligible(preferences, *, purpose: str, administrator_test: bool, is_official_alert: bool) -> bool:
        return (
            bool(preferences.values.get("cache_sharing_proactive", True))
            and not administrator_test
            and not is_official_alert
            and purpose != "news"
        )

    _REACTIVE_CAPTURE_CFG_TABLES = frozenset({
        "configuration_targets", "configuration_values", "configuration_changes",
    })
    _REACTIVE_CAPTURE_MAIN_TABLES = frozenset({
        "runtime_metadata", "identity_grants", "identity_bindings",
        "conversation_routes", "persona_binding_events", "access_tiers",
    })

    def _reactive_capture_epoch_key(self, context):
        rt = getattr(self, "runtime", None)
        cfg_store = getattr(rt, "configuration_store", None)
        main_cache = getattr(rt, "read_cache", None)
        cfg_cache = getattr(cfg_store, "read_cache", None)
        if main_cache is None or cfg_cache is None:
            return None
        try:
            cfg_tok = cfg_cache.epoch_token(self._REACTIVE_CAPTURE_CFG_TABLES)
            main_tok = main_cache.epoch_token(self._REACTIVE_CAPTURE_MAIN_TABLES)
        except Exception:
            return None
        if cfg_tok is None or main_tok is None:
            return None
        return (context.key, cfg_tok, main_tok)

    async def reactive_prefix_capture_options(self, context) -> tuple[bool, str]:
        """Return (enabled, quiet_timezone) strictly when reactive_continuation_v2 & cache sharing are active."""
        if self.reactive_prefix_store is None or context is None or context.scope.kind is not ScopeKind.PRIVATE:
            return False, ""
        cache = getattr(self, "_reactive_capture_options_cache", None)
        if cache is None:
            cache = {}
            self._reactive_capture_options_cache = cache
        cache_key = self._reactive_capture_epoch_key(context)
        if cache_key is not None:
            hit = cache.get(cache_key)
            if hit is not None:
                return hit
        at = self.tasks.now()
        preferences = await asyncio.to_thread(self.preferences.read, context, observed_at=at)
        if not preferences.is_success:
            return False, ""
        values = preferences.unwrap().values
        enabled = bool(
            values.get("enabled", False)
            and values.get("cache_sharing_proactive", True)
            and str(values.get("compose_protocol", DEFAULT_COMPOSE_PROTOCOL)).strip().lower()
            == "reactive_continuation_v2"
        )
        tz = str(values.get("quiet_timezone") or "").strip() if enabled else ""
        result = (enabled, tz)
        if cache_key is not None:
            if len(cache) >= 128:
                cache.clear()
            cache[cache_key] = result
        return result

    async def reactive_prefix_capture_enabled(self, context) -> bool:
        """True only when proactive contact, reactive_continuation_v2, and cache sharing are all enabled."""
        enabled, _ = await self.reactive_prefix_capture_options(context)
        return enabled

    async def record_reactive_prefix(
        self,
        context,
        *,
        system_prompt,
        role_instruction,
        begin_dialogs=None,
        history_turns=(),
        tool_definitions=(),
        prompt_cache_key="",
        prompt_cache_key_explicit: bool = True,
        provider_id: str = "",
        submit=None,
        timezone_name: str = "",
        skip_enabled_check: bool = False,
    ) -> None:
        """Capture a read-only foreground private turn prefix strictly when reactive_continuation_v2 is active."""
        store = self.reactive_prefix_store
        if (store is None or context is None or context.scope.kind is not ScopeKind.PRIVATE
                or not isinstance(role_instruction, str) or not role_instruction.strip()
                or not isinstance(system_prompt, str) or not system_prompt.strip()):
            return
        resolved_tz = str(timezone_name or "").strip()
        if not skip_enabled_check:
            enabled, pref_tz = await self.reactive_prefix_capture_options(context)
            if not enabled:
                return
            if not resolved_tz:
                resolved_tz = pref_tz
        at = self.tasks.now()
        snapshot = store.record(
            context,
            system_prompt=system_prompt,
            role_instruction=role_instruction,
            begin_dialogs=begin_dialogs,
            history_turns=history_turns,
            tool_definitions=tool_definitions,
            prompt_cache_key=prompt_cache_key,
            prompt_cache_key_explicit=prompt_cache_key_explicit,
            provider_id=provider_id,
            at=at,
            timezone_name=resolved_tz,
            persist=False,
        )
        # Keep rolling history_turns live in memory; only write static system/tools/cache_key to SQLite
        # when the static prefix, prompt_cache_key, or local calendar day actually changes.
        if snapshot is not None and store.needs_persist(snapshot, timezone_name=resolved_tz):
            store.schedule_persist(snapshot, submit=submit, timezone_name=resolved_tz)

    async def record_foreground_prefix(
        self,
        context,
        *,
        role_instruction,
        system_prompt=None,
        begin_dialogs=None,
        submit=None,
    ) -> None:
        """Cache the bound private persona + stable profile prefix & begin_dialogs after opt-in."""
        cache = self.foreground_prefix_cache
        if (cache is None or context is None or context.scope.kind is not ScopeKind.PRIVATE
                or not isinstance(role_instruction, str) or not role_instruction.strip()):
            return
        at = self.tasks.now()
        preferences = await asyncio.to_thread(self.preferences.read, context, observed_at=at)
        if not preferences.is_success or not preferences.unwrap().values["cache_sharing_proactive"]:
            return

        effective_system = (
            system_prompt
            if isinstance(system_prompt, str) and system_prompt.strip()
            else role_instruction
        )
        previous = cache.get_cached(context, role_instruction=role_instruction)
        snapshot = cache.record(
            context,
            effective_system,
            role_instruction=role_instruction,
            begin_dialogs=begin_dialogs,
            at=at,
            persist=False,
        )
        if snapshot is not None and (
            previous is None
            or previous.system_hash != snapshot.system_hash
            or previous.begin_dialogs != snapshot.begin_dialogs
        ):
            cache.schedule_persist(snapshot, submit=submit)

    async def _foreground_prefix_bundle_for_async(
        self,
        context,
        *,
        role_instruction: str | None,
    ) -> tuple[str | None, tuple[tuple[str, str], ...]]:
        if context is None:
            return None, ()
        if not isinstance(role_instruction, str) or not role_instruction.strip():
            return None, ()
        from .cache_sharing import extract_begin_dialogs
        cache = self.foreground_prefix_cache
        if cache is not None:
            snapshot = await asyncio.to_thread(cache.get, context, role_instruction=role_instruction)
            if snapshot is not None and snapshot.system_prompt:
                dialogs = snapshot.begin_dialogs
                if not dialogs:
                    _, dialogs = extract_begin_dialogs(role_instruction)
                return snapshot.system_prompt, dialogs
        _, dialogs = extract_begin_dialogs(role_instruction)
        from companion_v2.role_work.background_prefix import build_background_zone_a
        bundle, _suffix = build_background_zone_a(getattr(context, "role_binding", None), role_instruction)
        if bundle is not None and bundle.rendered_system_text:
            return bundle.rendered_system_text, dialogs
        return None, dialogs

    async def _foreground_prefix_for_async(self, context, *, role_instruction: str | None) -> str | None:
        prefix, _dialogs = await self._foreground_prefix_bundle_for_async(
            context, role_instruction=role_instruction,
        )
        return prefix
    def resolve_proactive_persona_profile(
        self,
        context,
        role_instruction: str | None = None,
        *,
        soul_card=None,
        allow_write: bool = True,
    ):
        """Resolve ``PersonaProactiveProfile`` across ``SoulCardCache`` and ``PersonaSoulProfileStore``.

        Fixes the bug where an empty ``SoulCardCache`` caused expressive/tsundere
        personas to silently degrade to ``warm`` (``prefers_pre_poke=False``).
        """
        resolved_card = soul_card
        role_id = ""
        if context is not None:
            role_ref = getattr(getattr(context, "role_binding", None), "role", None)
            role_id = str(getattr(role_ref, "subject_id", "") or "")
        if resolved_card is None and role_instruction and self.runtime is not None:
            from companion_v2.role_work.soul_compiled_card import SoulCardCache, persona_fingerprint
            resolved_card = SoulCardCache(self.runtime).get(
                persona_fingerprint(role_instruction),
                owner_key=role_id,
            )
        if resolved_card is not None:
            return analyze_persona_proactive_profile(role_instruction, soul_card=resolved_card), resolved_card
        stored_profile = None
        if self.soul_profiles is not None and context is not None:
            import sqlite3
            from companion_v2.storage.runtime import StorageOpenError

            try:
                owner_key = soul_owner_key(context=context)
                stored_profile = self.soul_profiles.get(owner_key)
                if allow_write and stored_profile is None and role_instruction and str(role_instruction).strip():
                    stored_profile = self.soul_profiles.resolve(
                        owner_key, role_instruction, role_id=role_id,
                        observed_at=self.tasks.now() if self.tasks is not None else None,
                    )
            except (StorageOpenError, sqlite3.Error):
                raise
            except (AttributeError, TypeError, ValueError, KeyError):
                stored_profile = None
        return analyze_persona_proactive_profile(
            role_instruction, soul_card=None, soul_profile=stored_profile,
        ), None

    async def _call_routed_soul_card_llm(
        self,
        context,
        system_prompt: str,
        user_payload: str,
        *,
        at: datetime | None = None,
        timeout_seconds: float = LLM_ASSIST_TIMEOUT_SECONDS,
    ) -> str:
        """Governed Task Model Router caller for one-shot SoulCompiledCard compilation."""
        if context is None or self.gateway is None or self.gateway.router is None:
            return ""
        router = self.gateway.router
        selected_kind = next(
            (kind for kind in (JUDGE_KIND, PLAN_KIND, CONTACT_KIND) if kind in router.profiles),
            None,
        )
        if selected_kind is None:
            return ""
        from companion_v2.model_gateway.aux_dispatch import (
            adapt_aux_llm_output_tokens,
            adapt_aux_llm_timeout,
            build_live_aux_fence,
            prefer_fast_non_thinking_providers,
            resolve_aux_reasoning_policy,
            resolve_aux_thinking_output_cap,
        )
        from companion_v2.role_work.soul_compiled_card import SOUL_CARD_SCHEMA

        now_at = at if at is not None else (self.tasks.now() if self.tasks is not None else datetime.now(timezone.utc))
        compile_request = PromptRequest(
            BackgroundPromptTrigger(
                "soul-card-" + digest([context.key, user_payload[:160]]),
                context.actor.principal,
                context.scope,
                now_at,
            ),
            system_prompt,
            SealedForegroundContext(
                (PromptMaterial(GROUP, "soul_card_input", user_payload),),
                (),
                (),
            ),
            "只输出符合 schema 的紧凑 JSON 对象，不添加 Markdown 围栏或解释。",
            context.role_binding,
            output_format="proactive_contact",
            response_schema_json=json.dumps(SOUL_CARD_SCHEMA),
        )
        def _resolve_route_sync():
            pid, m_override, provs = router.selected_route(
                context, selected_kind, compile_request, at=now_at,
            )
            eff_policy = resolve_aux_reasoning_policy(
                router, context, selected_kind, selected_provider_id=pid, at=now_at,
            )
            think_cap = resolve_aux_thinking_output_cap(router, context, selected_kind)
            return pid, m_override, provs, eff_policy, think_cap

        try:
            provider_id, model_override, providers, effective_reasoning_policy, thinking_output_cap = (
                await asyncio.to_thread(_resolve_route_sync)
            )
        except Exception as err:
            logger.debug("[CompanionV2] SoulCard 编译路由不可用 kind=%s error_type=%s",
                         selected_kind, type(err).__name__)
            return ""
        task_prompt = "按 JSON schema 输出角色编译卡，仅输出 JSON 对象。"
        config_token = digest([selected_kind, provider_id, "soul_card", task_prompt])
        live_fence = build_live_aux_fence(runtime=self.runtime, tasks=self.tasks)
        ordered = prefer_fast_non_thinking_providers(
            providers, primary_model=model_override, reasoning_policy=effective_reasoning_policy,
        )
        for provider, cand_model in ordered:
            target_model = cand_model or getattr(provider, "model", "")
            budget = adapt_aux_llm_output_tokens(
                320, provider, model_name=target_model,
                reasoning_policy=effective_reasoning_policy,
                thinking_output_cap=thinking_output_cap,
            )
            effective_override = cand_model if cand_model != getattr(provider, "model", "") else ""
            envelope = ModelEnvelope(
                compile_request, task_prompt, budget, config_token,
                model_override=effective_override,
                provider_capabilities=getattr(provider, "capabilities", ()),
                before_dispatch=live_fence,
                reasoning_policy=effective_reasoning_policy,
            )
            effective_timeout = adapt_aux_llm_timeout(
                timeout_seconds, provider, model_name=target_model, thinking_floor=25.0,
            )
            try:
                response = await asyncio.wait_for(provider.generate(envelope), timeout=effective_timeout)
            except asyncio.CancelledError:
                raise
            except Exception as err:
                logger.debug("[CompanionV2] SoulCard 编译模型调用失败 kind=%s error_type=%s",
                             selected_kind, type(err).__name__)
                continue
            if getattr(response, "status", None) == "generated" and getattr(response, "draft", None) is not None:
                text = getattr(response.draft, "text", "")
                if isinstance(text, str) and text.strip():
                    return text.strip()
        return ""

    _SOUL_CARD_RETRY = timedelta(minutes=30)

    async def ensure_soul_card_compiled(self, context, role_instruction: str | None = None):
        """One-shot SHA-256 cached SoulCompiledCard compilation on cache miss (0ms on hit).

        Every SQLite read and write stays off the event loop. Only a real, schema-valid
        card is persisted; a failed routed compile backs off for ``_SOUL_CARD_RETRY``
        instead of locking the persona out for the whole process lifetime.
        """
        cleaned_role = str(role_instruction or "").strip()
        if not cleaned_role or self.runtime is None:
            return None
        from companion_v2.role_work.soul_compiled_card import (
            SOUL_CARD_COMPILE_PROMPT,
            SoulCardCache,
            coerce_soul_compiled_card,
            persona_fingerprint,
        )
        role_ref = getattr(getattr(context, "role_binding", None), "role", None) if context is not None else None
        owner_key = str(getattr(role_ref, "subject_id", "") or "")
        cache = SoulCardCache(self.runtime)
        digest_hex = persona_fingerprint(cleaned_role)
        cached = await asyncio.to_thread(cache.get, digest_hex, owner_key=owner_key)
        if cached is not None:
            return cached
        llm_caller = getattr(self, "soul_card_llm_caller", None)
        retry_after = None
        attempt_key = (owner_key, digest_hex)
        if not callable(llm_caller):
            # Production default: the governed Task Model Router (judge / plan / compose)
            # for real persona prompts (>= 24 chars), with a bounded retry backoff.
            if (
                context is None
                or len(cleaned_role) < 24
                or self.gateway is None
                or self.gateway.router is None
            ):
                return None
            retry_after = getattr(self, "_soul_card_retry_after", None)
            if retry_after is None:
                retry_after = self._soul_card_retry_after = OrderedDict()
            now_at = self.tasks.now() if self.tasks is not None else datetime.now(timezone.utc)
            blocked_until = retry_after.get(attempt_key)
            if blocked_until is not None and now_at < blocked_until:
                return None
            retry_after[attempt_key] = now_at + self._SOUL_CARD_RETRY
            retry_after.move_to_end(attempt_key)
            while len(retry_after) > 256:
                retry_after.popitem(last=False)

            async def _default_caller(sys_prompt: str, usr_payload: str) -> str:
                return await self._call_routed_soul_card_llm(context, sys_prompt, usr_payload)

            llm_caller = _default_caller
        payload = json.dumps({"persona": cleaned_role[:4000], "role_profile": {}}, ensure_ascii=False)
        try:
            raw = await llm_caller(SOUL_CARD_COMPILE_PROMPT, payload)
        except asyncio.CancelledError:
            raise
        except Exception as err:
            logger.debug("SoulCardCache auto-compile skipped: %s", type(err).__name__)
            return None
        card = coerce_soul_compiled_card(raw, persona_sha256=digest_hex)
        if card is None:
            return None
        if retry_after is not None:
            retry_after.pop(attempt_key, None)

        def _persist_card_sync():
            cache.put(card, owner_key=owner_key)
            if self.soul_profiles is None or context is None:
                return
            profile_owner = soul_owner_key(context=context)
            existing = self.soul_profiles.get(profile_owner)
            if existing is None or not getattr(existing, "manual_override_lock", False):
                self.soul_profiles.resolve(
                    profile_owner,
                    cleaned_role,
                    role_id=owner_key,
                    observed_at=self.tasks.now() if self.tasks is not None else None,
                )

        try:
            await asyncio.to_thread(_persist_card_sync)
        except Exception as err:
            logger.warning("SoulProfile sync after SoulCard compile failed: %s: %s", type(err).__name__, err)
        return card

    _TURN_CLASSIFY_MAX_ATTEMPTS = 3
    _TURN_CLASSIFY_RETRY = timedelta(minutes=2)

    async def observe_foreground_turn(
        self,
        context,
        *,
        turn_id: str,
        user_text: str,
        assistant_text: str,
        completed_at: datetime,
        event_key: str = "",
    ) -> ForegroundTurnSignals:
        """Classify a completed private turn once via JEV/DecisionProvider without static wordlists.

        Synchronizes both ``AfterglowStateStore`` (Stage-1 12-20m light knock) and
        ``RelationshipSignalStore`` (grounded ``play`` / ``repair`` anchors) so both
        pipelines stay live in production without any static keyword tables. Only a
        real classification is cached or allowed to replace earlier signals; a
        disabled/failed classifier retries with backoff and gives up after a few
        attempts without erasing what other paths recorded.
        """
        if context is None or self.runtime is None or not turn_id:
            return ForegroundTurnSignals()
        store = AfterglowStateStore(self.runtime)
        previous = await asyncio.to_thread(store.last_classified_turn, context.key)
        if previous is not None and previous[0] == turn_id:
            return ForegroundTurnSignals(afterglow=previous[1], classified=True)
        now_at = self.tasks.now() if self.tasks is not None else datetime.now(timezone.utc)
        failures = getattr(self, "_turn_classify_failures", None)
        if failures is None:
            failures = self._turn_classify_failures = OrderedDict()
        attempt_key = (context.key, turn_id)
        failed = failures.get(attempt_key)
        if failed is not None and now_at < failed[1]:
            return ForegroundTurnSignals()

        laya_service = await asyncio.to_thread(self._resolve_cadence_laya_service, context)
        decision_provider = self._resolve_cadence_decision_provider()
        if laya_service is None and decision_provider is None:
            return ForegroundTurnSignals()

        signals = await classify_foreground_turn_signals(
            user_text=user_text,
            assistant_text=assistant_text,
            laya_service=laya_service,
            decision_provider=decision_provider,
        )
        if not signals.classified:
            attempts = (failed[0] if failed is not None else 0) + 1
            if attempts < self._TURN_CLASSIFY_MAX_ATTEMPTS:
                failures[attempt_key] = (attempts, now_at + self._TURN_CLASSIFY_RETRY * (2 ** (attempts - 1)))
                while len(failures) > 256:
                    failures.popitem(last=False)
            else:
                failures.pop(attempt_key, None)
                await asyncio.to_thread(store.mark_turn_classified, context.key, turn_id, "none")
            return signals
        failures.pop(attempt_key, None)

        def _persist_signals_sync():
            from .relationship_events import RelationshipSignalStore

            completed_utc = normalize_utc(completed_at, field="afterglow completed time")
            reset_at = reset_boundary_at(self.runtime, getattr(context, "scope", None))
            if reset_at is not None:
                reset_dt = self._parse_utc_iso(reset_at)
                if reset_dt is not None and reset_dt >= completed_utc:
                    return

            store.mark_turn_classified(context.key, turn_id, signals.afterglow)
            existing = store.get(context.key)
            existing_anchor = self._parse_utc_iso(existing.anchor_at) if existing is not None else None
            if existing_anchor is None or existing_anchor <= completed_utc:
                if signals.afterglow in ACTIVE_AFTERGLOW_SIGNALS:
                    store.record_foreground_signal(
                        context.key,
                        anchor_id=turn_id,
                        anchor_at=completed_utc,
                        signal=signals.afterglow,
                        anchor_excerpt=assistant_text[:120],
                    )
                elif existing is not None and existing.is_superseded_by(completed_utc):
                    store.clear(context.key)

            rel_store = RelationshipSignalStore(self.runtime)
            latest_rel = rel_store.latest_recorded_at(context.key)
            latest_rel_utc = (
                normalize_utc(latest_rel, field="relationship signal time")
                if latest_rel is not None
                else None
            )
            if signals.relationship_signals:
                if latest_rel_utc is None or latest_rel_utc <= completed_utc:
                    rel_store.record(
                        context.key,
                        signals=signals.relationship_signals,
                        event_key=event_key,
                        source="jev",
                        at=completed_utc,
                    )
            elif latest_rel_utc is not None and latest_rel_utc < completed_utc:
                rel_store.clear(context.key)

        await asyncio.to_thread(_persist_signals_sync)
        return signals

    def record_foreground_afterglow(
        self,
        context,
        *,
        anchor_id: str,
        anchor_at,
        signal: str,
        anchor_excerpt: str = "",
    ):
        """Pure-domain entry point to record a foreground JEV/piggyback emotional afterglow."""
        if context is None or self.runtime is None:
            return None
        return AfterglowStateStore(self.runtime).record_foreground_signal(
            context.key,
            anchor_id=anchor_id,
            anchor_at=anchor_at,
            signal=signal,
            anchor_excerpt=anchor_excerpt,
        )

    def soul_profile_for(self, context, role_instruction: str | None = None) -> PersonaSoulProfile:
        """Resolve the role's static ``PersonaSoulProfile`` (controls program behavior only)."""
        at = self.tasks.now() if self.tasks is not None else None
        if self.soul_profiles is not None and context is not None:
            owner_key = soul_owner_key(context=context)
            role_ref = getattr(getattr(context, "role_binding", None), "role", None)
            role_id = str(getattr(role_ref, "subject_id", "") or "")
            if role_instruction is not None and str(role_instruction).strip():
                return self.soul_profiles.resolve(
                    owner_key, role_instruction, role_id=role_id, observed_at=at,
                )
            resolver = getattr(self.soul_profiles, "resolve_stored", None)
            if callable(resolver):
                existing = resolver(owner_key, role_id=role_id, observed_at=at)
            else:
                existing = self.soul_profiles.get(owner_key)
                if existing is not None and _is_legacy_polluted_heuristic(existing):
                    existing = extract_soul_profile_heuristic(
                        "", role_id=role_id or existing.role_id, observed_at=at,
                    )
            if existing is not None:
                return existing
            return extract_soul_profile_heuristic("", role_id=role_id, observed_at=at)
        return extract_soul_profile_heuristic(role_instruction, observed_at=at)

    def _internal_memory_materials(self, context, records, *, session_key, deadline_at):
        """Recall this relationship's V2 memory for one contact or judge pass, or nothing.

        Read-only and best effort: a disabled memory, a moved role binding, a
        forgotten source or any storage failure degrades to "no material"
        instead of stopping the message.
        """
        if self.memory_context is None:
            return ()
        try:
            sources = tuple(record.reference for record in records)
            snapshot = self.memory_context.contact_capture(context, session_key, sources, deadline_at)
            contributions = self.memory_context.contact_contributions(snapshot, context)
            now_at = self.tasks.now() if self.tasks is not None else deadline_at
            return filter_suppressed_prospective_memory_contributions(
                self.runtime, context, contributions, at=now_at,
            )
        except Exception as error:
            # Memory is optional material for a message the user may already be
            # waiting for: an unavailable owner or an unexpected storage failure
            # must degrade to "no material", never to a withheld contact.
            logger.warning("V2 proactive memory recall was unavailable: %s", type(error).__name__)
            return ()

    def _memory_materials(self, job, records):
        """Recall this relationship's memory for one contact, or nothing."""
        return self._internal_memory_materials(
            job.context, records,
            session_key="memory-contact-" + digest(job.request_hash),
            deadline_at=job.deadline_at,
        )

    async def _external_memory_raw_and_materials(self, context, *, query=""):
        """Recall bounded read-only external memory outside any SQLite transaction (fail-open).

        Returns ``(raw_payload_or_none, contributions_tuple)`` so Stage 1 can
        inspect optional structured ``open_loops`` / ``shared_idioms`` without
        breaking legacy external memory providers or Stage 2 KV-Cache prefixes.
        """
        reader = self.external_memory_reader
        if reader is None or context.scope.kind is not ScopeKind.PRIVATE:
            return None, ()
        try:
            raw = reader(
                context,
                query=query,
                purpose="recall",
                limit=EXTERNAL_MEMORY_LIMIT,
                max_chars=EXTERNAL_MEMORY_MAX_CHARS,
            )
            if inspect.isawaitable(raw):
                raw = await asyncio.wait_for(raw, timeout=EXTERNAL_MEMORY_TIMEOUT_SECONDS)
        except Exception as error:
            logger.warning("V2 proactive external memory recall was unavailable: %s", type(error).__name__)
            return None, ()
        if not isinstance(raw, Mapping):
            return None, ()
        raw_items = raw.get("items")
        if not isinstance(raw_items, (list, tuple)):
            raw_items = ()
        provider_id = str(raw.get("provider_id") or "external").strip() or "external"
        items, remaining = [], EXTERNAL_MEMORY_MAX_CHARS
        for value in raw_items[:EXTERNAL_MEMORY_LIMIT]:
            if not isinstance(value, Mapping) or not isinstance(value.get("content"), str):
                continue
            item = {key: value[key] for key in _EXTERNAL_MEMORY_ITEM_FIELDS if isinstance(value.get(key), str)}
            if not item.get("content", "").strip():
                continue
            size = len(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
            if size > remaining:
                continue
            items.append(item)
            remaining -= size
        if not items:
            return raw, ()
        payload = json.dumps(
            {
                "provider_id": provider_id,
                "items": items,
                "meaning": "external_memory_reference_data",
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        return raw, (
            ContextContribution(
                "memory:external:" + digest([provider_id, payload]),
                "memory",
                "external_memory",
                ContributionState.READY,
                payload,
            ),
        )

    async def _external_memory_materials(self, context, *, query=""):
        """Recall bounded read-only external memory outside any SQLite transaction (fail-open)."""
        _raw, contributions = await self._external_memory_raw_and_materials(context, query=query)
        return contributions

    def _linked_account_context_materials(self, context, at, *, max_chars=LINKED_ACCOUNT_CONTEXT_MAX_CHARS):
        """Read bounded cross-account recent context (observations + proactive deliveries), fail-open."""
        if context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return ()
        app_ref = self._application
        if app_ref is None:
            persona_fn = getattr(self.runtime, "private_account_link_persona", None)
            if not callable(persona_fn):
                return ()
            from types import SimpleNamespace
            app_ref = SimpleNamespace(
                runtime=self.runtime,
                tasks=self.tasks,
                private_account_link_persona=persona_fn,
                outbound=getattr(self, "delivery", None),
                background_history=getattr(getattr(self, "history", None), "background", None),
            )
        try:
            from companion_v2.relationships.account_link_context import linked_context
            text = linked_context(app_ref, context, at=at, max_chars=max_chars)
        except Exception as error:
            logger.warning("V2 proactive linked-account context unavailable: %s", type(error).__name__)
            return ()
        if not isinstance(text, str) or not text.strip():
            return ()
        return (
            ContextContribution(
                "linked-account-context:" + digest([context.key, text]),
                GROUP,
                "linked_account_context",
                ContributionState.READY,
                text,
            ),
        )

    async def _all_memory_materials_with_external_raw(self, context, records, *, session_key, deadline_at,
                                                      local_fields, purpose, thought_summary, dialogue):
        """Combine internal V2 memory, bounded linked-account context, and external memory (plus raw payload)."""
        internal = self._internal_memory_materials(
            context, records, session_key=session_key, deadline_at=deadline_at,
        )
        at = self.tasks.now() if self.tasks is not None else deadline_at
        linked = self._linked_account_context_materials(context, at)
        if self.external_memory_reader is None:
            return tuple(internal) + tuple(linked), None
        query = _proactive_memory_query(local_fields, purpose, thought_summary, records, dialogue)
        raw_external, external = await self._external_memory_raw_and_materials(context, query=query)
        return tuple(internal) + tuple(linked) + tuple(external), raw_external

    async def _all_memory_materials(self, context, records, *, session_key, deadline_at,
                                    local_fields, purpose, thought_summary, dialogue):
        """Combine internal V2 memory, bounded linked-account context, and external memory outside any DB transaction."""
        materials, _raw_external = await self._all_memory_materials_with_external_raw(
            context, records,
            session_key=session_key,
            deadline_at=deadline_at,
            local_fields=local_fields,
            purpose=purpose,
            thought_summary=thought_summary,
            dialogue=dialogue,
        )
        return materials

    def _capture_expression(self, context, at):
        if self.expression_context is None:
            return None
        try:
            return self.expression_context.capture(context, at, policy=expression_settings(self.runtime, context),
                                                  channel="proactive")
        except Exception as error:
            logger.warning("V2 proactive expression capture unavailable: %s", type(error).__name__)
            return None

    def _expression_materials(self, job, contact_id, *, on_injection=None):
        del contact_id
        if self.expression_context is None or job.expression_style is None or job.administrator_test:
            return ()
        try:
            return self.expression_context.contributions(job.expression_style, job.context, self.tasks.now(),
                policy=expression_settings(self.runtime, job.context), on_injection=on_injection)
        except Exception as error:
            logger.warning("V2 proactive expression rules unavailable: %s", type(error).__name__)
            return ()

    def _role_state_summary(self, context, at):
        if self.role_state is None:
            return None
        try:
            state = self.role_state.read(context, at=at, injection=True)
        except Exception:
            return None
        if not isinstance(state, dict) or state.get("state") in ("disabled", "unknown"):
            return None
        values = state.get("values") or {}
        if not isinstance(values, dict):
            return None
        summary = {}
        if isinstance(values.get("energy"), int):
            summary["energy"] = values["energy"]
        for key in ("sleep", "busy", "hunger", "health", "location"):
            if isinstance(values.get(key), str) and values[key].strip():
                summary[key] = values[key].strip()[:120]
        mood_val = values.get("mood")
        if isinstance(mood_val, str) and mood_val.strip():
            summary["mood"] = mood_val.strip()[:120]
        elif isinstance(mood_val, dict):
            desc = mood_val.get("description")
            if isinstance(desc, str) and desc.strip():
                summary["mood"] = desc.strip()[:120]
            axes = mood_val.get("axes")
            if isinstance(axes, dict) and axes:
                summary["mood_axes"] = {k: round(float(v), 2) for k, v in axes.items()
                                        if isinstance(v, (int, float))}
        conditions = [item.get("text", "").strip()[:120] for item in (values.get("conditions") or ())
                      if isinstance(item, dict) and isinstance(item.get("text"), str) and item.get("text").strip()]
        if conditions:
            summary["conditions"] = conditions[:4]
        sleep = state.get("sleep_execution")
        if isinstance(sleep, dict):
            summary["sleep_execution"] = {key: sleep[key] for key in (
                "state", "awake_minutes", "slept_minutes", "minutes_until_wake",
                "sleep_progress_note", "pre_bedtime_state_stale",
                "sleep_pressure", "sleep_debt_minutes") if key in sleep}
        if summary:
            updated_at = state.get("updated_at")
            if isinstance(updated_at, str) and updated_at.strip():
                summary["updated_at"] = updated_at
                try:
                    updated_dt = datetime.fromisoformat(updated_at)
                    if updated_dt.tzinfo is not None and at is not None and at.tzinfo is not None:
                        summary["age_minutes"] = max(0, round((at - updated_dt).total_seconds() / 60))
                except (ValueError, TypeError):
                    pass
        return summary or None

    def _proactive_state_injection_options(self, context):
        if self.role_state is None:
            return "full", None
        try:
            values, _ = self.role_state.settings(context)
        except Exception:
            return "full", None
        mode = values.get("proactive_state_injection_mode", "full")
        if mode not in ("full", "feeling_only"):
            mode = "full"
        intensity = values.get("humanized_state_intensity")
        if type(intensity) is not int or not 0 <= intensity <= 100:
            intensity = None
        return mode, intensity

    def _annual_calendars(self, context):
        if self.role_state is None:
            return ()
        try:
            values, _ = self.role_state.settings(context)
            return configured_annual_calendars(values.get("planning_annual_calendars") or "")
        except Exception:
            return ()

    _DAILY_SCHEDULE_PURPOSES = frozenset({
        "life", "greeting", "chat", "care", "meal", "affection", "news",
        "creation", "followup", "play",
    })

    def _daily_schedule_context(self, context, at, timezone_name):
        """Compact prev/current/next role-plan pulse plus today's accepted commitments."""
        if self.calendar is None:
            return None
        zone = ZoneInfo(timezone_name)
        local_date = at.astimezone(zone).date()
        start = datetime.combine(local_date, time.min, tzinfo=zone)
        end = datetime.combine(local_date + timedelta(days=1), time.min, tzinfo=zone)
        try:
            result = self.calendar.occurrences(context, start=start, end=end, kinds=("role_plan", "commitment"))
        except TaskError:
            return None
        items = [item for item in result["items"] if item["state"] == "accepted"]
        if not items:
            return None
        role_plans = [item for item in items if item.get("kind", "role_plan") == "role_plan"]
        commitments = [item for item in items if item.get("kind") == "commitment"]
        prev_item = None
        curr_item = None
        next_item = None
        for item in sorted(role_plans, key=lambda entry: entry["start"]):
            try:
                s_dt = datetime.fromisoformat(item["start"])
                e_dt = datetime.fromisoformat(item["end"])
            except (TypeError, ValueError):
                continue
            if e_dt <= at:
                prev_item = item
            elif s_dt <= at < e_dt:
                if curr_item is None:
                    curr_item = item
            elif s_dt > at:
                if next_item is None:
                    next_item = item
                break

        def _compact(slot_name, entry):
            s_loc = datetime.fromisoformat(entry["start"]).astimezone(zone)
            e_loc = datetime.fromisoformat(entry["end"]).astimezone(zone)
            compact = {
                "slot": slot_name,
                "kind": str(entry.get("kind") or "role_plan"),
                "title": str(entry.get("title") or "")[:64],
                "start": s_loc.strftime("%H:%M"),
                "end": e_loc.strftime("%H:%M"),
            }
            detail = str(entry.get("detail") or "").strip()
            if detail:
                compact["detail"] = detail[:80]
            return compact

        selected = []
        for slot_name, entry in (("previous", prev_item), ("current", curr_item), ("next", next_item)):
            if entry is not None:
                selected.append(_compact(slot_name, entry))
        # Always surface up to 2 today's accepted commitments (upcoming/active first)
        # so morning_greeting, chat, affection, etc. see agreed commitments directly.
        today_commitments = []
        for entry in sorted(commitments, key=lambda item: item["start"]):
            try:
                s_dt = datetime.fromisoformat(entry["start"])
                e_dt = datetime.fromisoformat(entry["end"])
            except (TypeError, ValueError):
                continue
            slot_name = "previous" if e_dt <= at else ("current" if s_dt <= at < e_dt else "next")
            today_commitments.append((slot_name == "previous", entry["start"], slot_name, entry))
        today_commitments.sort(key=lambda tup: (tup[0], tup[1]))
        for _ended, _start, slot_name, entry in today_commitments[:2]:
            selected.append(_compact(slot_name, entry))
        if not selected:
            return None
        return {
            "date": local_date.isoformat(),
            "items": selected,
        }

    def _invitation_schedule(self, context, at, timezone_name):
        if self.calendar is None:
            return None
        zone = ZoneInfo(timezone_name)
        local_date = at.astimezone(zone).date()
        start = datetime.combine(local_date, time.min, tzinfo=zone)
        end = datetime.combine(local_date + timedelta(days=1), time.min, tzinfo=zone)
        try:
            result = self.calendar.occurrences(context, start=start, end=end, kinds=("role_plan", "commitment"))
        except TaskError:
            return None
        items = [item for item in result["items"] if item["state"] == "accepted"]
        now = stamp(at)
        relevant = sorted(items, key=lambda item: (item["end"] <= now, item["start"]))[:6]
        return {
            "date": local_date.isoformat(),
            "partial": result["partial"] or len(items) > len(relevant),
            "items": [{"kind": str(item.get("kind") or "role_plan"),
                       "title": item["title"][:120], "detail": item["detail"][:160],
                       **{key: datetime.fromisoformat(item[key]).astimezone(zone).isoformat(timespec="minutes")
                          for key in ("start", "end")}}
                      for item in relevant],
        }

    def _recent_life_summary(self, context, at):
        if self.life_context is None:
            return None
        try:
            candidates = self.life_context.candidates(context, at)
        except Exception:
            return None
        items = []
        seen_signatures = set()
        for variants in candidates.variants[:6]:
            if not variants:
                continue
            try:
                data = json.loads(variants[0].payload)
            except Exception:
                continue
            kind = data.get("kind")
            reading = data.get("reading")
            reflection = (
                reading["reflection"].strip()[:160]
                if isinstance(reading, dict) and isinstance(reading.get("reflection"), str) and reading["reflection"].strip()
                else ""
            )
            has_rich_sleep_note = any(
                isinstance(data.get(key), str) and data[key].strip()
                for key in ("summary", "afterglow")
            ) or bool(reflection)
            # Filter bare sleep-start lifecycle stubs that carry no narrative summary/afterglow
            # and otherwise duplicate or contradict live ``role_state``.
            if kind == "sleep" and not has_rich_sleep_note:
                continue
            entry = {"kind": kind, "basis": data.get("basis")}
            for key in ("state", "description", "local_date", "summary", "afterglow"):
                if isinstance(data.get(key), str) and data[key].strip():
                    entry[key] = data[key].strip()[:160]
            if reflection:
                entry["reflection"] = reflection
            if len(entry) <= 2:
                continue
            dedup_sig = (
                entry.get("kind"),
                entry.get("description", ""),
                entry.get("summary", ""),
                entry.get("afterglow", ""),
                entry.get("reflection", ""),
            )
            if dedup_sig in seen_signatures:
                continue
            seen_signatures.add(dedup_sig)
            items.append(entry)
            if len(items) >= 2:
                break
        return items or None

    def _resolve_cadence_laya_service(self, context):
        resolver = self.laya_decision_resolver
        if not callable(resolver):
            return None
        try:
            return resolver(context)
        except Exception:
            return None

    def _resolve_cadence_decision_provider(self):
        resolver = self.decision_provider_resolver
        if not callable(resolver):
            return None
        try:
            return resolver()
        except Exception:
            return None

    async def _call_routed_cadence_llm(
        self,
        job,
        *,
        stage: str,
        instruction: str,
        payload: dict,
        at: datetime,
        max_output_tokens: int = 256,
        timeout_seconds: float = LLM_ASSIST_TIMEOUT_SECONDS,
    ) -> str:
        """Reuse the existing Task Model Router (proactive.judge -> plan -> compose)."""
        if self.gateway is None or self.gateway.router is None:
            return ""
        router = self.gateway.router
        selected_kind = next(
            (kind for kind in (JUDGE_KIND, PLAN_KIND, CONTACT_KIND) if kind in router.profiles),
            None,
        )
        if selected_kind is None:
            return ""
        role_text = job.role_instruction if stage != "posture" else "你是一个注重自然口语节奏的助手。"
        if stage == "posture":
            allowed_postures = payload.get("allowed_postures") if isinstance(payload, dict) else None
            posture_prop = (
                {"type": "string", "enum": list(allowed_postures)}
                if isinstance(allowed_postures, (list, tuple)) and allowed_postures
                and all(isinstance(item, str) for item in allowed_postures)
                else {"type": "string"}
            )
            cadence_schema = {
                "type": "object",
                "required": ["posture"],
                "additionalProperties": False,
                "properties": {"posture": posture_prop},
            }
        elif stage == "polish":
            cadence_schema = {
                "type": "object",
                "required": ["text"],
                "additionalProperties": False,
                "properties": {
                    "text": {"type": "string"},
                },
            }
        else:
            cadence_schema = {
                "type": "object",
                "required": ["verdict"],
                "additionalProperties": False,
                "properties": {
                    "verdict": {"type": "string", "enum": ["natural_human", "ai_formulaic"]},
                    "text": {"type": "string"},
                },
            }
        assist_request = PromptRequest(
            BackgroundPromptTrigger(
                "cadence-" + digest([job.request_hash, stage, stamp(at)]),
                job.context.actor.principal,
                job.context.scope,
                at,
            ),
            role_text,
            SealedForegroundContext(
                (PromptMaterial(GROUP, f"cadence_{stage}", json.dumps(payload, ensure_ascii=False)),),
                (),
                (),
            ),
            instruction,
            job.context.role_binding,
            output_format="proactive_contact",
            response_schema_json=json.dumps(cadence_schema),
        )
        try:
            provider_id, model_override, providers = router.selected_route(
                job.context, selected_kind, assist_request, at=at
            )
        except Exception as error:
            logger.debug("[CompanionV2] 主动节奏轻量 LLM 路由不可用 kind=%s error_type=%s",
                         selected_kind, type(error).__name__)
            return ""
        from companion_v2.model_gateway.aux_dispatch import (
            adapt_aux_llm_output_tokens,
            adapt_aux_llm_timeout,
            build_live_aux_fence,
            prefer_fast_non_thinking_providers,
            resolve_aux_reasoning_policy,
            resolve_aux_thinking_output_cap,
        )
        task_prompt = "按要求只输出紧凑 JSON 对象，不添加多余解释。"
        config_token = digest([selected_kind, provider_id, stage, task_prompt])
        live_fence = build_live_aux_fence(runtime=self.runtime, tasks=self.tasks)
        effective_reasoning_policy = resolve_aux_reasoning_policy(
            router,
            job.context,
            selected_kind,
            selected_provider_id=provider_id,
            at=at,
        )
        thinking_output_cap = resolve_aux_thinking_output_cap(
            router,
            job.context,
            selected_kind,
        )
        ordered = prefer_fast_non_thinking_providers(
            providers,
            primary_model=model_override,
            reasoning_policy=effective_reasoning_policy,
        )
        for provider, cand_model in ordered:
            target_model = cand_model or getattr(provider, "model", "")
            budget = adapt_aux_llm_output_tokens(
                max_output_tokens,
                provider,
                model_name=target_model,
                reasoning_policy=effective_reasoning_policy,
                thinking_output_cap=thinking_output_cap,
            )
            effective_override = cand_model if cand_model != getattr(provider, "model", "") else ""
            envelope = ModelEnvelope(
                assist_request,
                task_prompt,
                budget,
                config_token,
                model_override=effective_override,
                provider_capabilities=getattr(provider, "capabilities", ()),
                before_dispatch=live_fence,
                reasoning_policy=effective_reasoning_policy,
            )
            effective_timeout = adapt_aux_llm_timeout(
                timeout_seconds,
                provider,
                model_name=target_model,
                thinking_floor=25.0,
            )
            try:
                response = await asyncio.wait_for(provider.generate(envelope), timeout=effective_timeout)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.debug("[CompanionV2] 主动节奏轻量 LLM 调用失败 kind=%s provider=%s error_type=%s",
                             selected_kind, getattr(provider, "binding", provider_id), type(error).__name__)
                continue
            if getattr(response, "status", None) == "generated" and getattr(response, "draft", None) is not None:
                text = getattr(response.draft, "text", "")
                if isinstance(text, str) and text.strip():
                    return text.strip()
        return ""

    def _reaction_available(self, context, contact_id, *, diagnostic=False):
        if self.semantics is None:
            return False
        return self.semantics.proactive_reaction_available(context, contact_id, diagnostic=diagnostic)

    def _last_plan_at(self, context, name, *, since=None):
        """When this relationship last sealed a voice or poke plan, if ever."""
        if since is not None:
            query = {
                "voice": """SELECT created_at FROM proactive_contacts
                    WHERE origin_key = ? AND created_at >= ? AND json_extract(record_json, '$.voice') IS NOT NULL
                    ORDER BY created_at DESC LIMIT 1""",
                "poke": """SELECT created_at FROM proactive_contacts
                    WHERE origin_key = ? AND created_at >= ? AND json_extract(record_json, '$.poke') IS NOT NULL
                    ORDER BY created_at DESC LIMIT 1""",
            }[name]
            row = self.runtime.read_one(query, (context.key, stamp(since)))
        else:
            query = {
                "voice": """SELECT created_at FROM proactive_contacts
                    WHERE origin_key = ? AND json_extract(record_json, '$.voice') IS NOT NULL
                    ORDER BY created_at DESC LIMIT 1""",
                "poke": """SELECT created_at FROM proactive_contacts
                    WHERE origin_key = ? AND json_extract(record_json, '$.poke') IS NOT NULL
                    ORDER BY created_at DESC LIMIT 1""",
            }[name]
            row = self.runtime.read_one(query, (context.key,))
        return datetime.fromisoformat(row["created_at"]) if row is not None else None

    def _planned_pokes(self, context, preferences, at):
        """How many pokes this relationship already sealed during its local day.

        A sealed plan reserves the allowance even when the wire effect later
        fails or stays unknown: the action may already have reached the
        recipient, so a retry must not exceed the configured count.
        """
        start = local_day_start(at, preferences.values["quiet_timezone"])
        return self.runtime.read_one("""SELECT COUNT(*) FROM proactive_contacts
            WHERE origin_key = ? AND created_at >= ? AND json_extract(record_json, '$.poke') IS NOT NULL""",
            (context.key, stamp(start)))[0]

    def _voice_available(self, context, preferences, at, *, always_voice: bool = False, voice_policy=None):
        if not preferences.values["voice_action_enabled"]:
            return False
        minutes = preferences.values["voice_action_cooldown_minutes"]
        if always_voice:
            # Always-voice roles (e.g. every-turn Japanese TTS with cooldown_seconds=0)
            # align proactive voice cooldown downward to the role's reply voice policy so
            # the 60m default proactive cooldown never starves their signature voice.
            if voice_policy is not None and callable(getattr(voice_policy, "cooldown", None)):
                scope_kind = getattr(getattr(getattr(context, "scope", None), "kind", None), "value", "private")
                policy_seconds = max(0, int(voice_policy.cooldown(scope_kind)))
                policy_minutes = math.ceil(policy_seconds / 60.0) if policy_seconds > 0 else 0
                minutes = min(minutes, policy_minutes)
            else:
                minutes = 0
        last = self._last_plan_at(context, "voice", since=at - timedelta(minutes=minutes)) if minutes > 0 else None
        return last is None or at >= last + timedelta(minutes=minutes)

    def _poke_available(self, context, preferences, at):
        limit = preferences.values["poke_action_daily_limit"]
        if not preferences.values["poke_action_enabled"] or limit <= 0:
            return False
        if self._planned_pokes(context, preferences, at) >= limit:
            return False
        minutes = preferences.values["poke_action_cooldown_minutes"]
        last = self._last_plan_at(context, "poke", since=at - timedelta(minutes=minutes)) if minutes > 0 else None
        return last is None or at >= last + timedelta(minutes=minutes)

    @staticmethod
    def _purpose_allows_voice(
        purpose: str | None,
        *,
        administrator_test: bool = False,
        is_official_alert: bool = False,
        always_voice: bool = False,
    ) -> bool:
        """Return True when proactive voice synthesis is allowed for this purpose."""
        if is_official_alert:
            return False
        if administrator_test:
            return True
        clean = str(purpose or "").strip().lower()
        return clean not in _NON_VOICE_PROACTIVE_PURPOSES

    def _expression_plans(
        self,
        context,
        preferences,
        body,
        decision,
        at,
        *,
        policy=None,
        voice_instructions="",
        always_voice: bool | None = None,
        purpose: str = "",
        is_official_alert: bool = False,
        administrator_test: bool = False,
        enforce_purpose_voice_guard: bool = False,
    ):
        """Decide what may leave, from model intent plus the relationship's own accounting.

        The model only says that a voice note or a poke would suit the moment.
        Availability, cooldown and the daily allowance are read back from sealed
        contacts here, so a fabricated, replayed or stale intent cannot exceed
        them. A body the guards cleared never carries either side effect.
        """
        if body is None or not body.strip():
            return None, None
        voice = poke = None
        instructions = voice_instructions.strip()[:500] if isinstance(voice_instructions, str) else ""
        voice_worthy = decision.get("voice_worthy")
        always_flag = (
            bool(always_voice)
            if always_voice is not None
            else getattr(policy, "trigger_mode", None) == "always"
        )
        non_voice_purpose = bool(is_official_alert or purpose in _NON_VOICE_PROACTIVE_PURPOSES)
        always_enforced = (
            always_flag
            and not non_voice_purpose
            and decision.get("voice_intent") is not False
            and voice_worthy is not False
        )
        wants_voice = (
            always_enforced
            or (
                voice_worthy is not False
                and (decision.get("voice_intent") is True
                     or (voice_worthy is True and decision.get("voice_intent") is not False)
                     or (bool(instructions) and decision.get("voice_intent") is not False))
            )
        )
        purpose_voice_ok = (
            self._purpose_allows_voice(
                purpose,
                administrator_test=administrator_test,
                is_official_alert=is_official_alert,
                always_voice=always_flag,
            )
            if enforce_purpose_voice_guard
            else not is_official_alert
        )
        if (
            wants_voice
            and purpose_voice_ok
            and self._voice_available(
                context, preferences, at,
                always_voice=always_flag, voice_policy=policy,
            )
        ):
            policy = policy or VoiceReplyPolicy(position="after_text")
            # Foreign speech must be authored in the same model call. Never
            # silently route the Chinese display text to a foreign TTS voice.
            script = decision.get("voice_text")
            script = script if isinstance(script, str) else ""
            # 中文朗读与用户看到的正文用同一份内容：模型在 voice_text 里的改写
            # 经常省略后半句或换一种说法，语音和文字就会对不上。外语配音仍
            # 使用同一次调用产出的台词，避免把中文交给外语音色。
            if policy.language == "zh":
                speech = body
            elif script.strip():
                speech = script
            elif detected_speech_language(body) == policy.language:
                speech = body
            else:
                speech = ""
            if (policy.language == "zh" and script.strip()
                    and re.sub(r"\s+", "", script) != re.sub(r"\s+", "", body)):
                logger.info("V2 proactive voice 使用可见正文朗读：模型台词与正文不一致")
            speech = re.sub(r"\s+", " ",
                strip_voice_markup(strip_internal_expression_protocol(speech))).strip()
            if speech and len(speech) <= 2000:
                voice = VoicePlan(speech, provider_id=policy.provider_for_language(
                        context.scope.kind.value,
                        language=detected_speech_language(speech) or None),
                    timeout_seconds=policy.timeout_seconds, position=policy.position,
                    instructions=instructions)
            else:
                logger.info("V2 proactive voice omitted: speech unavailable or too long language=%s", policy.language)
        if decision.get("poke_intent") is True and self._poke_available(context, preferences, at):
            poke = PokePlan(count=1)
        return voice, poke

    def start(self):
        row = self.configuration.store.read_one("SELECT generation FROM configuration_consumers WHERE consumer_id = ?", (GROUP,))
        self.generation = self.configuration.start_consumer(GROUP, expected_generation=row["generation"] if row else 0)

    def proactive_denied(self, context, *, at=None):
        """主动权限被操作员收回了吗（只判定，不写任何状态）。

        收回 ``proactive.contact`` 之后，规划这一步不该再往下走：既省掉一次配置读取，
        也让"为什么没主动联系他"有个明确原因。真故障（绑定变了、作用域不对）不在这里
        吞掉——那些仍然照旧抛出，由上层按失败处理。
        """
        at = at or self.tasks.now()
        result = self.tasks.check_context_access(context, action=GROUP, observed_at=at)
        if result.is_success:
            return False
        return result.failure.code in REVOCABLE_ABSENCE_CODES

    def _policy(self, context, purpose, at, *, token=None, contact_id="", administrator_test=False,
                explicit_reminder=False, burst_round_id=""):
        preferences = require(self.preferences.read(context, observed_at=at))
        if not explicit_reminder:
            preferences.require_contact(purpose, ignore_time_restrictions=administrator_test,
                                        ignore_master_switch=administrator_test)
        if token is not None and preferences.snapshot.resolution_token != token:
            raise TaskError("contact_preferences_changed", "prepared contact belongs to earlier preferences")
        if not administrator_test and not explicit_reminder:
            # A burst continuation belongs to an already counted round, so the final
            # round of the day can still finish its 2-3 bubbles.
            _coord, linked_group, group_contexts = self._linked_group_contexts(context)
            if linked_group is not None:
                self.budget.group_contacts(group_contexts, preferences, at, exclude_contact_id=contact_id,
                                           exclude_round_id=burst_round_id)
            else:
                self.budget.contacts(context, preferences, at, exclude_contact_id=contact_id,
                                     exclude_round_id=burst_round_id)
        return preferences

    def _burst_round_id(self, job) -> str:
        """The counted round root of a burst continuation job (``""`` for any other contact)."""
        origin = getattr(job, "automatic_origin", None)
        burst = origin.get("burst_event") if isinstance(origin, Mapping) else None
        parent = burst.get("origin_contact_id") if isinstance(burst, Mapping) else None
        return self._resolve_burst_round_origin_id(parent) if isinstance(parent, str) and parent else ""

    @staticmethod
    def task_id(context, opportunity, *, administrator_test=False):
        prefix = DIAGNOSTIC_TASK_PREFIX if administrator_test else "contact-task-"
        return prefix + digest([context.scope.key, opportunity.opportunity_id])

    @staticmethod
    def _origin_for_selected_intent(origin, purpose):
        """Keep only candidate metadata that belongs to the selected thought.

        A regular conversation slot may carry a relationship candidate alongside
        its chat candidate.  The scheduler needs the full origin while it is
        choosing, but once a thought wins, persisting the other candidate's
        marker would make later prompt assembly and delivery diagnostics describe
        a route that was never selected.
        """
        if not isinstance(origin, dict):
            return origin
        relationship = origin.get("relationship_event")
        if not isinstance(relationship, dict):
            return origin
        purposes = relationship.get("purposes")
        if isinstance(purposes, list):
            if purpose not in purposes:
                return {key: value for key, value in origin.items() if key != "relationship_event"}
            narrowed = {**relationship, "purposes": [purpose]}
            return {**origin, "relationship_event": narrowed}
        marker_purpose = relationship.get("purpose")
        if marker_purpose is not None and marker_purpose != purpose:
            return {key: value for key, value in origin.items() if key != "relationship_event"}
        return origin

    def _require_current_input(self, job):
        marker = reminder_voice_marker(job.automatic_origin)
        if marker is not None and marker["kind"] == "reminder_due":
            return
        if job.administrator_test:
            return
        coordinator, _rg, peers = self._suppression_contexts(job.context)
        draft_probe = {
            "input_checked_at": stamp(job.intent.thought.evidence.captured_at),
            "administrator_test": False,
        }
        if (private_window_input_after(
                self.runtime, job.context.scope, job.intent.thought.evidence.captured_at)
                or contact_group_input_changed(
                    self.runtime, job.context, draft_probe, peers=peers, coordinator=coordinator,
                )):
            raise TaskError("contact_conversation_changed", "new private input superseded the contact draft")

    def _continuity(self, context, history, interaction, origin, at, *, last_reply=None,
                    dialogue_history=None, diagnostic_origin=None, diagnostic_role_instruction=None,
                    exclude_contact_id: str = ""):
        marker = reminder_voice_marker(origin)
        initial_reminder = marker is not None and marker["kind"] == "reminder_due"
        if history is not None:
            if self.history is None:
                raise TaskError("delivery_history_unavailable", "contact requires its original history owner")
            self.history.read(history, context, at, action=GROUP)
        if last_reply is not None:
            if self.history is None:
                raise TaskError("delivery_history_unavailable", "contact requires its original reply history")
            self.history.verify_reply(last_reply, context, at)
        if dialogue_history is not None:
            if self.history is None:
                raise TaskError("delivery_history_unavailable", "contact requires its original conversation history")
            self.history.conversation.read(dialogue_history, context, at)
        if interaction is not None and not initial_reminder:
            coordinator, linked_group, peers = self._suppression_contexts(context, at=at)
            if len(peers) > 1 or linked_group is not None:
                live_interaction = coordinator.group_interaction(
                    context, peers, at=at, history=self.history, action=GROUP,
                    exclude_contact_id=exclude_contact_id,
                )
            else:
                live_interaction = self.history.interaction(
                    context, at, action=GROUP, exclude_contact_id=exclude_contact_id,
                )
            if interaction_latest_input_changed(live_interaction, interaction):
                raise TaskError("contact_conversation_changed", "a new or withdrawn input superseded the contact decision")
        if diagnostic_origin is not None:
            if self.schedule is None:
                raise TaskError("contact_schedule_unavailable", "diagnostic contact requires its original scheduler")
            self.schedule.validate_diagnostic_origin(context, diagnostic_origin, at,
                purpose=(diagnostic_origin.get("_diagnostic") or {}).get("purpose"),
                role_instruction=diagnostic_role_instruction)
        elif origin is not None:
            if self.schedule is None:
                raise TaskError("contact_schedule_unavailable", "automatic contact requires its original scheduler")
            self.schedule.validate_origin(context, origin, at, exclude_contact_id=exclude_contact_id)

    def _adopt(self, context, preferences):
        # The persisted receipt survives restart and transactional rollback;
        # an unchanged polling pass must not rewrite it every second.
        row = self.configuration.store.read_one("""SELECT a.state, a.resolution_token, a.generation FROM configuration_applications a
            JOIN configuration_consumers c ON c.consumer_id = a.consumer_id AND c.generation = a.generation
            WHERE a.target_key = ? AND a.group_id = ? AND a.consumer_id = ?""",
            (preferences.snapshot.target.key, GROUP, GROUP))
        if (row is not None and row["generation"] == self.generation and row["state"] == "applied"
                and row["resolution_token"] == preferences.snapshot.resolution_token):
            return
        require(self.configuration.report_application(context.actor, snapshot=preferences.snapshot,
            generation=self.generation, succeeded=True, observed_at=preferences.observed_at))

    def _records(self, context, sources, at, *, hashes=None):
        records = []
        for source in sources:
            if source.scope != context.scope:
                raise TaskError("contact_source_scope", "contact evidence belongs to another window")
            record = require(self.sources.read(source, resolved=context.actor, capability="text",
                observed_at=at, authorizer=self.tasks.identity))
            if not set(context.audience.recipients).issubset(record.audience.recipients):
                raise TaskError("source_audience_mismatch", "contact evidence is unavailable to its original audience")
            if digest(record.payload) != record.content_hash:
                raise TaskError("contact_source_changed", "contact evidence no longer matches its stored hash")
            records.append(record)
        if hashes is not None and tuple(record.content_hash for record in records) != hashes:
            raise TaskError("contact_source_changed", "contact evidence changed after selection")
        return tuple(records)

    _UNAMBIGUOUS_DANGLING = re.compile(
        r"^(?:(?:嗯|哦|噢|那|所以)[，,、\s]*)?"
        r"(?:照这么|这么说来|这么说的话|接着刚才|按你刚才|按刚才|顺着刚才|那照这样)"
        r"|^(?:所以呢|然后呢|接着说|继续说|照这么说|这么说|是嘛)$"
    )

    @classmethod
    def _awaiting_user_reply(cls, last_reply, interaction):
        last = last_reply or {}
        interaction = interaction or {}
        try:
            replied_at = datetime.fromisoformat(last["observed_at"])
            input_at = datetime.fromisoformat(interaction["last_input_at"])
        except (KeyError, TypeError, ValueError):
            return False
        return replied_at > input_at

    @classmethod
    def _dangling_after_own_reply(cls, job, segments):
        """True when a proactive turn unambiguously continues the role's own last reply.

        Persona-adaptive ``unanswered_afterglow`` follow-ups are explicitly
        exempt so soft callbacks to an unanswered message are never dropped.
        """
        origin = getattr(job, "automatic_origin", None)
        if is_unanswered_afterglow(origin) or (isinstance(origin, dict) and "micro_continuation_event" in origin):
            return False
        if not segments or not cls._awaiting_user_reply(job.last_reply, job.interaction):
            return False
        for part in segments[:2]:
            text = part.strip().strip("。，！？!?…~～、,.;:： ")
            if not text or len(text) > 16:
                continue
            if cls._UNAMBIGUOUS_DANGLING.search(text):
                return True
        return False

    def _duplicate_reason(self, context, body, preferences, at, *, purpose, contact_id="", origin=None,
                          administrator_test=False):
        reminder_marker = reminder_voice_marker(origin)
        if reminder_marker is not None and reminder_marker["kind"] == "reminder_due":
            return None
        if not body or (not administrator_test and not preferences.dedup_applies(purpose, origin)) or self.history is None:
            return None
        weather = origin is not None and any(key in origin for key in
            ("weather_event", "weather_change_event", "official_alert_event"))
        minutes = preferences.values["dedup_weather_window_minutes" if weather else "dedup_sent_window_minutes"]
        cutoff = stamp(at - timedelta(minutes=minutes)) if minutes else ""
        current = self.runtime.read_one("SELECT created_at FROM proactive_contacts WHERE contact_id = ?", (contact_id,))
        rows = self.runtime.read_all("""SELECT c.contact_id, c.body, c.created_at, d.*
            FROM proactive_contacts c JOIN background_deliveries d
                ON json_extract(d.request_json, '$.source_ref') = c.contact_id
            WHERE c.origin_key = ? AND c.contact_id != ? AND d.owner = ?
            AND ((d.state = 'delivered' AND d.delivered_at >= ? AND d.delivered_at <= ?)
              OR (d.state IN ('pending', 'dispatched', 'accepted', 'unknown') AND c.created_at >= ?))
            ORDER BY c.created_at DESC, c.contact_id DESC""",
            (context.key, contact_id, GROUP, cutoff, stamp(at), cutoff))
        allow_approximate = not administrator_test
        for row in rows:
            match_reason = _duplicate_match_reason(body, row["body"], allow_approximate=allow_approximate)
            if match_reason is None:
                continue
            if row["state"] != "delivered":
                # A test may repeat confirmed delivery, but never an unresolved wire effect.
                if current is None or (row["created_at"], row["contact_id"]) < (current["created_at"], contact_id):
                    return match_reason
                continue
            if administrator_test:
                continue
            snapshot = {"version": HISTORY_VERSION, "context_key": context.key,
                        "references": [self.history.reference(row)]}
            try:
                if self.history.read(snapshot, context, at, action=GROUP)[0]["text"] == row["body"]:
                    return match_reason
            except TaskError:
                continue
        if administrator_test:
            return None
        if preferences.values["dedup_last_message_enabled"]:
            last = self.history.latest_reply(context, at,
                within_minutes=preferences.values["dedup_last_message_window_minutes"], action=GROUP)
            if last is not None:
                return _duplicate_match_reason(body, last["text"], allow_approximate=True)
        return None

    def _duplicate(self, context, body, preferences, at, *, purpose, contact_id="", origin=None,
                   administrator_test=False):
        return self._duplicate_reason(
            context, body, preferences, at, purpose=purpose, contact_id=contact_id,
            origin=origin, administrator_test=administrator_test,
        ) is not None

    def has_inflight_contact(self, context, at, *, exclude_task_id=None, exclude_contact_id=None):
        """Return blocking stage if any proactive contact for this window is still in flight."""
        excluded_tasks = set()
        if exclude_task_id:
            excluded_tasks.add(exclude_task_id)
            if exclude_task_id.endswith("-plan"):
                excluded_tasks.add(exclude_task_id[:-5])
            else:
                excluded_tasks.add(exclude_task_id + "-plan")
        kind_placeholders = ",".join("?" for _ in INFLIGHT_PROACTIVE_KINDS)
        terminal_placeholders = ",".join("?" for _ in TERMINAL)
        task_sql = (
            f"SELECT task_id FROM execution_tasks WHERE origin_key = ? "
            f"AND kind IN ({kind_placeholders}) AND state NOT IN ({terminal_placeholders})"
        )
        task_params = [context.key, *INFLIGHT_PROACTIVE_KINDS, *TERMINAL]
        if excluded_tasks:
            excl_placeholders = ",".join("?" for _ in excluded_tasks)
            task_sql += f" AND task_id NOT IN ({excl_placeholders})"
            task_params.extend(sorted(excluded_tasks))
        task_sql += " LIMIT 1"
        if self.runtime.read_one(task_sql, tuple(task_params)) is not None:
            return "task_in_flight"

        judge_sql = """SELECT contact_id FROM proactive_contacts
            WHERE origin_key = ?
              AND json_extract(record_json, '$.decision') = 'judge_pending'
              AND json_extract(record_json, '$.expires_at') > ?"""
        judge_params = [context.key, stamp(at)]
        if exclude_contact_id:
            judge_sql += " AND contact_id != ?"
            judge_params.append(exclude_contact_id)
        if excluded_tasks:
            excl_placeholders = ",".join("?" for _ in excluded_tasks)
            judge_sql += f" AND task_id NOT IN ({excl_placeholders})"
            judge_params.extend(sorted(excluded_tasks))
        judge_sql += " LIMIT 1"
        if self.runtime.read_one(judge_sql, tuple(judge_params)) is not None:
            return "judge_pending"

        delivery_sql = """SELECT c.contact_id FROM proactive_contacts c
            JOIN background_deliveries d
              ON json_extract(d.request_json, '$.source_ref') = c.contact_id
            WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = ?
              AND d.state IN ('pending', 'dispatched', 'accepted', 'unknown')
              AND json_extract(d.request_json, '$.deadline_at') > ?"""
        delivery_params = [context.key, context.key, GROUP, stamp(at)]
        if exclude_contact_id:
            delivery_sql += " AND c.contact_id != ?"
            delivery_params.append(exclude_contact_id)
        if excluded_tasks:
            excl_placeholders = ",".join("?" for _ in excluded_tasks)
            delivery_sql += f" AND c.task_id NOT IN ({excl_placeholders})"
            delivery_params.extend(sorted(excluded_tasks))
        delivery_sql += " LIMIT 1"
        if self.runtime.read_one(delivery_sql, tuple(delivery_params)) is not None:
            return "delivery_in_flight"
        return None

    def _window_reset_watermark(self, context) -> tuple[int, str]:
        """Return ``(background_sequence, reset_at_iso)`` for one window context."""
        scope = getattr(context, "scope", None)
        if self.runtime is None or scope is None:
            return 0, ""
        from companion_v2.conversation.reset import boundary
        from companion_v2.storage.runtime import StorageOpenError

        try:
            saved = boundary(self.runtime, scope)
        except (StorageOpenError, TaskError):
            raise
        except (AttributeError, TypeError, ValueError):
            return 0, ""
        if not isinstance(saved, Mapping):
            return 0, ""
        return int(saved.get("background_sequence") or 0), str(saved.get("reset_at") or "")

    @staticmethod
    def _reset_floor_predicate(cutoff_iso: str, reset_at: str) -> tuple[str, str]:
        """Return ``('>', reset_at)`` when ``/reset`` supersedes ``cutoff_iso``, else ``('>=', cutoff_iso)``."""
        if reset_at and reset_at >= cutoff_iso:
            return ">", reset_at
        return ">=", cutoff_iso

    def recent_contact_cooldown_blocking(
        self,
        context,
        at,
        cooldown,
        *,
        include_skips=False,
        skip_cooldown=None,
        exclude_task_id=None,
        exclude_contact_id=None,
    ):
        """True when a recent proactive task or confirmed delivery sits inside ``cooldown``.

        A new user reply strictly after that proactive delivery (or skip) immediately
        clears its stale proactive cooldown so post-reply timing is governed purely by
        the normal post-conversation idle gate. Pre-``/reset`` rows are always ignored.
        """
        if cooldown <= timedelta(0):
            return False
        cutoff = stamp(at - cooldown)
        now_stamp = stamp(at)
        reset_seq, reset_at = self._window_reset_watermark(context)
        excluded_tasks = set()
        if exclude_task_id:
            excluded_tasks.add(exclude_task_id)
            if exclude_task_id.endswith("-plan"):
                excluded_tasks.add(exclude_task_id[:-5])
            else:
                excluded_tasks.add(exclude_task_id + "-plan")
        excluded_tasks = tuple(sorted(excluded_tasks))

        # Cache timestamps keyed by reset watermark so advancing the clock does not
        # invalidate the lookup while any /reset immediately switches keys.
        delivered_sql = """SELECT d.delivered_at AS at FROM background_deliveries d
            JOIN proactive_contacts c
              ON c.contact_id = json_extract(d.request_json, '$.source_ref')
            WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = ?
              AND d.state = 'delivered'
              AND d.rowid > ?
              AND d.delivered_at > ?
              AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0"""
        delivered_params = [context.key, context.key, GROUP, reset_seq, reset_at]
        if exclude_contact_id:
            delivered_sql += " AND c.contact_id != ?"
            delivered_params.append(exclude_contact_id)
        if excluded_tasks:
            excl_placeholders = ",".join("?" for _ in excluded_tasks)
            delivered_sql += f" AND c.task_id NOT IN ({excl_placeholders})"
            delivered_params.extend(excluded_tasks)
        latest_delivery = cached_read(
            self.runtime,
            ("proactive.cooldown_delivery", context.key, reset_seq, reset_at, exclude_contact_id, excluded_tasks),
            frozenset({"proactive_contacts", "background_deliveries"}),
            lambda: self.runtime.read_one(delivered_sql + " ORDER BY d.delivered_at DESC LIMIT 1",
                                          tuple(delivered_params)),
        )
        delivery_at = latest_delivery["at"] if latest_delivery is not None else None
        matched_delivery_at = None
        effective_delivery_cutoff = max(cutoff, reset_at) if reset_at else cutoff
        if delivery_at is not None and delivery_at > effective_delivery_cutoff:
            if delivery_at <= now_stamp:
                matched_delivery_at = delivery_at
            else:
                # A future delivery can coexist with an earlier, eligible one.
                earlier = self.runtime.read_one(
                    delivered_sql + " AND d.delivered_at > ? AND d.delivered_at <= ? ORDER BY d.delivered_at DESC LIMIT 1",
                    (*delivered_params, effective_delivery_cutoff, now_stamp),
                )
                if earlier is not None:
                    matched_delivery_at = earlier["at"]
        if matched_delivery_at is not None and not self._has_group_user_input_after(
            context, matched_delivery_at, at=at,
        ):
            return True

        # 2. Only when ``include_skips=True`` (ordinary slot pacing after a clean
        # model ``skip``), pace cleanly succeeded non-transient skipped drafts using
        # ``skip_cooldown`` (capped to avoid locking out an entire 24-60m interval).
        if not include_skips:
            return False
        effective_skip_cooldown = min(cooldown, skip_cooldown) if skip_cooldown is not None else cooldown
        if effective_skip_cooldown <= timedelta(0):
            return False
        skip_cutoff = max(stamp(at - effective_skip_cooldown), reset_at) if reset_at else stamp(at - effective_skip_cooldown)
        diag_like = f"{DIAGNOSTIC_TASK_PREFIX}%"
        task_sql = """SELECT t.created_at AS at FROM execution_tasks t
            JOIN proactive_contacts c ON c.task_id = t.task_id
            WHERE t.origin_key = ? AND t.kind = ? AND t.task_id NOT LIKE ?
              AND t.state = 'succeeded'
              AND t.created_at > ?
              AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
              AND COALESCE(json_extract(c.record_json, '$.transient_model_failure'), 0) = 0
              AND json_extract(c.record_json, '$.decision') = 'skip'"""
        task_params = [context.key, CONTACT_KIND, diag_like, reset_at]
        if exclude_contact_id:
            task_sql += " AND COALESCE(c.contact_id, '') != ?"
            task_params.append(exclude_contact_id)
        if excluded_tasks:
            excl_placeholders = ",".join("?" for _ in excluded_tasks)
            task_sql += f" AND t.task_id NOT IN ({excl_placeholders})"
            task_params.extend(excluded_tasks)
        latest_skip = cached_read(
            self.runtime,
            ("proactive.cooldown_skip_task", context.key, reset_at, exclude_contact_id, excluded_tasks),
            frozenset({"execution_tasks", "proactive_contacts"}),
            lambda: self.runtime.read_one(task_sql + " ORDER BY t.created_at DESC LIMIT 1", tuple(task_params)),
        )
        if latest_skip is None or latest_skip["at"] <= skip_cutoff:
            return False
        skip_at = latest_skip["at"]
        if skip_at > now_stamp:
            earlier_skip = self.runtime.read_one(
                task_sql + " AND t.created_at > ? AND t.created_at <= ? ORDER BY t.created_at DESC LIMIT 1",
                (*task_params, skip_cutoff, now_stamp),
            )
            if earlier_skip is None:
                return False
            skip_at = earlier_skip["at"]
        return not self._has_group_user_input_after(context, skip_at, at=at)

    def other_contact_sent_since(self, context, created_at, at, *, exclude_contact_id, cooldown):
        """True if another proactive contact delivered or won dispatch within ``cooldown``."""
        if cooldown <= timedelta(0):
            return False
        reset_seq, reset_at = self._window_reset_watermark(context)
        now_stamp = stamp(at)
        cutoff = stamp(at - cooldown)
        effective_cutoff = max(cutoff, reset_at) if reset_at else cutoff

        # 1. Latest confirmed delivery inside cooldown (DESC LIMIT 1): monotonic — if the
        # newest delivery already has a later user reply, every earlier delivery does too.
        latest_delivered = self.runtime.read_one(
            """SELECT d.delivered_at
               FROM background_deliveries d
               JOIN proactive_contacts c
                 ON c.contact_id = json_extract(d.request_json, '$.source_ref')
               WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = ?
                 AND d.state = 'delivered'
                 AND d.delivered_at > ? AND d.delivered_at <= ?
                 AND d.rowid > ?
                 AND c.contact_id != ?
                 AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
               ORDER BY d.delivered_at DESC LIMIT 1""",
            (context.key, context.key, GROUP, effective_cutoff, now_stamp, reset_seq, exclude_contact_id),
        )
        if latest_delivered is not None:
            delivered_at = latest_delivered["delivered_at"]
            if not (delivered_at and self._has_group_user_input_after(context, delivered_at, at=at)):
                return True

        # 2. Any live in-flight unresolved contact (dispatched / accepted / unknown).
        unresolved_row = self.runtime.read_one(
            """SELECT 1
               FROM background_deliveries d
               JOIN proactive_contacts c
                 ON c.contact_id = json_extract(d.request_json, '$.source_ref')
               WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = ?
                 AND d.state IN ('dispatched', 'accepted', 'unknown')
                 AND d.rowid > ?
                 AND json_extract(d.request_json, '$.deadline_at') > ?
                 AND c.contact_id != ?
                 AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
               LIMIT 1""",
            (context.key, context.key, GROUP, reset_seq, now_stamp, exclude_contact_id),
        )
        if unresolved_row is not None:
            return True

        # 3. Any earlier pending contact within cooldown that won creation tie-break.
        earlier_pending = self.runtime.read_one(
            """SELECT 1
               FROM background_deliveries d
               JOIN proactive_contacts c
                 ON c.contact_id = json_extract(d.request_json, '$.source_ref')
               WHERE d.origin_key = ? AND c.origin_key = ? AND d.owner = ?
                 AND d.state = 'pending'
                 AND d.rowid > ?
                 AND json_extract(d.request_json, '$.deadline_at') > ?
                 AND c.contact_id != ?
                 AND c.created_at > ?
                 AND (c.created_at < ? OR (c.created_at = ? AND c.contact_id < ?))
                 AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
               LIMIT 1""",
            (
                context.key, context.key, GROUP, reset_seq, now_stamp,
                exclude_contact_id, effective_cutoff, created_at, created_at, exclude_contact_id,
            ),
        )
        return earlier_pending is not None

    async def contact(self, context, opportunity, intents, *, role_instruction, selection_seed,
                      automatic_origin=None, administrator_test=False, diagnostic_source_backed=False,
                      diagnostic_origin=None, diagnostic_image_intent=None, diagnostic_allow_linked_accounts=False,
                      diagnostic_generated_image=False):
        """Trusted producer API; no model may fabricate its cause, identity or persona."""
        if type(administrator_test) is not bool:
            raise ValueError("administrator_test must be an explicit boolean")
        if (type(diagnostic_allow_linked_accounts) is not bool
                or (diagnostic_allow_linked_accounts and not administrator_test)):
            raise ValueError("linked diagnostic routing requires an explicit administrator test")
        if type(diagnostic_source_backed) is not bool:
            raise ValueError("diagnostic_source_backed must be an explicit boolean")
        if (diagnostic_image_intent is not None and
                (type(diagnostic_image_intent) is not str or not diagnostic_image_intent.strip()
                 or len(diagnostic_image_intent) > 2000 or not administrator_test
                 or not diagnostic_source_backed or diagnostic_origin is None)):
            raise ValueError("forced image output requires a source-backed administrator diagnostic")
        if (type(diagnostic_generated_image) is not bool or diagnostic_generated_image and (
                not administrator_test or not diagnostic_source_backed or diagnostic_origin is None
                or diagnostic_image_intent is not None)):
            raise ValueError("generated image testing requires a separate, source-backed administrator diagnostic")
        synthetic_origin = (type(diagnostic_origin) is dict
                            and type(diagnostic_origin.get("_diagnostic")) is dict
                            and diagnostic_origin["_diagnostic"].get("route_id") == "synthetic_event")
        if diagnostic_origin is not None and (not administrator_test
                or not diagnostic_source_backed and not synthetic_origin
                or type(diagnostic_origin) is not dict or automatic_origin is not None):
            raise ValueError("diagnostic origin requires a source-backed or synthetic administrator test")
        if diagnostic_origin is not None and any(
                intent.purpose != (diagnostic_origin.get("_diagnostic") or {}).get("purpose") for intent in intents):
            raise ValueError("diagnostic producer and contact purpose must match")
        if self.runner is None:
            raise ValueError("contact worker has not been attached")
        if self._closed:
            return Outcome.failed("task_runner_closed", "contact worker is closed")
        if (not isinstance(intents, tuple) or not 1 <= len(intents) <= 32
                or any(not isinstance(i, ContactIntent) or i.thought.opportunity != opportunity for i in intents)
                or len({i.thought.thought_id for i in intents}) != len(intents)):
            raise ValueError("contact opportunity requires bounded unique thoughts for this exact opportunity")
        if (not isinstance(role_instruction, str) or not role_instruction.strip() or len(role_instruction) > 65536
                or not isinstance(selection_seed, str) or not selection_seed.strip() or len(selection_seed) > 256):
            raise ValueError("contact requires its original persona and stable selection seed")
        if opportunity.scope != context.scope:
            return Outcome.failed("contact_context_mismatch", "opportunity belongs to another original window")
        task_id = self.task_id(context, opportunity, administrator_test=administrator_test)
        inputs = [context.key, opportunity, intents, role_instruction, selection_seed]
        request_hash = digest(inputs + ([automatic_origin] if automatic_origin is not None else [])
                              + ([diagnostic_origin] if diagnostic_origin is not None else [])
                              + (["diagnostic-image", diagnostic_image_intent]
                                 if diagnostic_image_intent is not None else [])
                              + (["diagnostic-generated-image"] if diagnostic_generated_image else [])
                              + (["administrator_test"] if administrator_test else [])
                              + (["diagnostic_allow_linked_accounts"] if diagnostic_allow_linked_accounts else []))
        try:
            self.require_running()
            if not administrator_test and self.platform_circuit.cooldown_until(
                    context, at=self.tasks.now()) is not None:
                raise TaskError("proactive_platform_cooldown",
                                "proactive contact is paused after repeated platform send refusals")
            if CONTACT_KIND not in self.gateway.router.profiles:
                raise TaskError("model_task_unregistered", "contact requires its own explicit background model profile")
            require(self.tasks.authorize_context(context, action=GROUP, observed_at=self.tasks.now()))
            initial_preferences = require(self.preferences.read(context, observed_at=self.tasks.now()))
            self._adopt(context, initial_preferences)
            explicit_reminder = reminder_voice_marker(automatic_origin) is not None
            if not administrator_test and not explicit_reminder and automatic_origin is not None:
                kill_reason = initial_preferences.kill_switch_reason()
                if kill_reason:
                    raise TaskError(kill_reason, "proactive contact is disabled")
            has_legacy_only_source = any(
                src.owner in LEGACY_ONLY_SOURCE_OWNERS
                for intent in intents
                for src in intent.thought.evidence.sources
            )
            use_reactive_at_admission = (
                not has_legacy_only_source
                and should_use_reactive_continuation(
                    compose_protocol=initial_preferences.values.get("compose_protocol", DEFAULT_COMPOSE_PROTOCOL),
                    administrator_test=administrator_test,
                    source_origin=automatic_origin or diagnostic_origin,
                )
            )
            explicit_two_stage = initial_preferences.values["generation_mode"] == "two_stage"
            two_stage = explicit_two_stage or (
                use_reactive_at_admission and PLAN_KIND in self.gateway.router.profiles
            )
            plan_task_id = task_id + "-plan" if two_stage else None
            if explicit_two_stage and PLAN_KIND not in self.gateway.router.profiles:
                raise TaskError("model_task_unregistered", "two-stage contact requires its planning model profile")
            invocation = asyncio.current_task()
            admitted_pending_key = None

            def _admit_contact_sync():
                nonlocal admitted_pending_key
                # Fail fast before preflight reads or proactive.compose LLM calls
                # if an unanchored external contact requires persona judgement but
                # has no resolvable bound role on this window.
                if (not administrator_test and not explicit_reminder
                        and automatic_origin is None and diagnostic_origin is None
                        and initial_preferences.values.get("enable_llm_proactive_persona_judge")
                        and JUDGE_KIND in self.gateway.router.profiles):
                    exempt = exempt_purposes(initial_preferences)
                    if any(intent.purpose not in exempt for intent in intents):
                        self._resolve_unanchored_bound_role(context, self.tasks.now())
                # Keep per-window quota checks and task admission atomic so
                # concurrent opportunities cannot reserve the same allowance.
                pending_key = plan_task_id or task_id
                pending_registered = False
                # Capture read-heavy background history outside the exclusive
                # write transaction so receipt verification and history scans
                # never hold StorageRuntime._lock across the database.
                preflight_history = None
                preflight_history_at = None
                preflight_write_epoch = None
                if self.history is not None and not administrator_test:
                    preflight_at = self.tasks.now()
                    if (
                        opportunity.opened_at <= preflight_at < opportunity.expires_at
                        and (automatic_origin is None or automatic_origin.get("role_hash") == digest(role_instruction))
                        and self.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id = ?", (task_id,)) is None
                        and (plan_task_id is None or self.runtime.read_one(
                            "SELECT 1 FROM execution_tasks WHERE task_id = ?", (plan_task_id,)) is None)
                        and self.runtime.read_one("SELECT 1 FROM proactive_contacts WHERE task_id = ?", (task_id,)) is None
                    ):
                        epoch_before = getattr(self.runtime, "_write_epoch", None)
                        try:
                            with validation_batch(self.runtime, preflight_at):
                                preflight_history = self.history.capture(
                                    context, preflight_at, action=GROUP,
                                    limit=initial_preferences.values["generation_history_limit"],
                                    max_chars=initial_preferences.values["history_max_chars"],
                                )
                        except TaskError:
                            preflight_history = None
                        else:
                            epoch_after = getattr(self.runtime, "_write_epoch", None)
                            preflight_history_at = preflight_at
                            if epoch_before is not None and epoch_before == epoch_after:
                                preflight_write_epoch = epoch_after
                try:
                    with self.runtime.transaction():
                        at = self.tasks.now()
                        with validation_batch(self.runtime, at):
                            require(self.tasks.authorize_context(context, action=GROUP, observed_at=at))
                            prior = self.runtime.read_one("SELECT task_id FROM execution_tasks WHERE task_id = ?", (task_id,))
                            if prior is not None:
                                task = require(self.tasks.read(context, task_id))
                                if task.spec.kind != CONTACT_KIND or task.spec.request_ref != request_hash:
                                    raise TaskError("contact_request_conflict", "opportunity cannot change its original inputs or authority")
                                return ("existing", Outcome.success(RunResult(task)), None)
                            if plan_task_id is not None and self.runtime.read_one(
                                    "SELECT 1 FROM execution_tasks WHERE task_id = ?", (plan_task_id,)):
                                raise TaskError("contact_request_retired", "original planning attempt cannot be replayed")
                            if self.runtime.read_one("SELECT 1 FROM proactive_contacts WHERE task_id = ?", (task_id,)):
                                raise TaskError("contact_request_retired", "original contact remains archived and cannot be regenerated")
                            if not opportunity.opened_at <= at < opportunity.expires_at:
                                raise TaskError("opportunity_not_current", "opportunity is not currently open")
                            preferences = require(self.preferences.read(context, observed_at=at))
                            if preferences.snapshot.resolution_token != initial_preferences.snapshot.resolution_token:
                                raise TaskError("contact_preferences_changed", "contact policy changed before task admission")
                            coordinator, linked_group, suppression_peers = self._suppression_contexts(
                                context, preferences=preferences, at=at,
                            )
                            has_xplat_peers = len(suppression_peers) > 1 or linked_group is not None
                            if not administrator_test and not explicit_reminder:
                                if automatic_origin is not None:
                                    kill_reason = preferences.kill_switch_reason()
                                    if kill_reason:
                                        raise TaskError(kill_reason, "proactive contact is disabled")
                                burst_round_id = ""
                                if isinstance(automatic_origin, Mapping) and isinstance(automatic_origin.get("burst_event"), Mapping):
                                    bp = automatic_origin["burst_event"].get("origin_contact_id")
                                    if isinstance(bp, str) and bp:
                                        burst_round_id = self._resolve_burst_round_origin_id(bp)
                                if linked_group is not None:
                                    _, _, group_contexts = self._linked_group_contexts(context)
                                    self.budget.group_contacts(group_contexts, preferences, at, exclude_round_id=burst_round_id)
                                else:
                                    self.budget.contacts(context, preferences, at, exclude_round_id=burst_round_id)
                                if automatic_origin is not None:
                                    if has_xplat_peers:
                                        if coordinator.group_has_inflight_contact(
                                            suppression_peers, at=at, contacts=self, exclude_task_id=task_id,
                                        ):
                                            raise TaskError(
                                                "contact_in_flight",
                                                "another proactive contact is still in flight for this linked group",
                                            )
                                        if not is_cooldown_exempt_origin(automatic_origin):
                                            cooldown = cross_trigger_cooldown(preferences, automatic_origin)
                                            if coordinator.group_recent_attempt_blocking(
                                                suppression_peers,
                                                at=at,
                                                cooldown=cooldown,
                                                check_fn=self.recent_contact_cooldown_blocking,
                                                exclude_task_id=task_id,
                                            ):
                                                raise TaskError(
                                                    "contact_recent_cooldown",
                                                    "another proactive contact ran within the linked group cooldown window",
                                                )
                                    else:
                                        if self.has_inflight_contact(context, at, exclude_task_id=task_id):
                                            raise TaskError("contact_in_flight",
                                                            "another proactive contact is still in flight for this window")
                                        if not is_cooldown_exempt_origin(automatic_origin):
                                            cooldown = cross_trigger_cooldown(preferences, automatic_origin)
                                            if self.recent_contact_cooldown_blocking(
                                                context, at, cooldown, exclude_task_id=task_id,
                                            ):
                                                raise TaskError(
                                                    "contact_recent_cooldown",
                                                    "another proactive contact ran within the mutual cooldown window",
                                                )
                            if automatic_origin is not None and automatic_origin.get("role_hash") != digest(role_instruction):
                                raise TaskError("contact_persona_changed", "automatic contact must keep its original role instruction")
                            history_verified_at_epoch = False
                            if self.history is not None and not administrator_test:
                                current_epoch = getattr(self.runtime, "_write_epoch", None)
                                if (
                                    preflight_history is not None
                                    and preflight_history_at is not None
                                    and preflight_history_at <= at
                                ):
                                    history = preflight_history
                                    history_verified_at_epoch = (
                                        preflight_write_epoch is not None
                                        and current_epoch == preflight_write_epoch
                                        and getattr(self.history, "verify_platform_message", None) is None
                                    )
                                else:
                                    history = self.history.capture(
                                        context, at, action=GROUP,
                                        limit=preferences.values["generation_history_limit"],
                                        max_chars=preferences.values["history_max_chars"],
                                    )
                            else:
                                history = None
                            if self.history is not None and not administrator_test:
                                if has_xplat_peers:
                                    interaction = coordinator.group_interaction(
                                        context, suppression_peers, at=at, history=self.history, action=GROUP,
                                    )
                                else:
                                    interaction = self.history.interaction(context, at, action=GROUP)
                            else:
                                interaction = None
                            if diagnostic_origin is not None:
                                self.schedule.validate_diagnostic_origin(context, diagnostic_origin, at,
                                    purpose=intents[0].purpose, role_instruction=role_instruction)
                            else:
                                self._continuity(
                                    context,
                                    None if history_verified_at_epoch else history,
                                    interaction,
                                    automatic_origin,
                                    at,
                                )
                            feasible, originals, records_by_id = [], {}, {}
                            prior_by_purpose = {}
                            for intent in intents:
                                if not explicit_reminder and preferences.reason(
                                        intent.purpose, ignore_time_restrictions=administrator_test,
                                        ignore_master_switch=administrator_test):
                                    continue
                                try:
                                    records = self._records(context, intent.thought.evidence.sources, at)
                                except TaskError:
                                    continue
                                if intent.thought.evidence.captured_at > at:
                                    continue
                                # Preference weights affect this competition only, never rights or scheduling.
                                weight = preferences.weight(intent.purpose)
                                if automatic_origin is not None:
                                    if intent.purpose not in prior_by_purpose:
                                        prior_by_purpose[intent.purpose] = self.runtime.read_one(
                                            """SELECT record_json FROM proactive_contacts
                                            WHERE origin_key = ? AND json_extract(record_json, '$.purpose') = ?
                                            ORDER BY created_at DESC LIMIT 1""",
                                            (context.key, intent.purpose),
                                        )
                                    prior = prior_by_purpose[intent.purpose]
                                    if prior is not None:
                                        previous = json.loads(prior["record_json"])
                                        feedback = previous.get("silence_feedback", {})
                                        if (previous.get("purpose") == intent.purpose and feedback.get("confident_skip")):
                                            penalty = preferences.values["silence_feedback_penalty"]
                                            weight *= max(0.25, 1.0 - penalty)
                                thought = replace(intent.thought, weight=weight * intent.thought.weight)
                                feasible.append(thought)
                                originals[thought.thought_id], records_by_id[thought.thought_id] = intent, records
                            selection = require(ProactivePlanner().select(opportunity, tuple(feasible),
                                observed_at=at, selection_seed=selection_seed))
                            intent = originals[selection.selected.thought_id]
                            records = records_by_id[intent.thought.thought_id]
                            selected_origin = self._origin_for_selected_intent(automatic_origin, intent.purpose)
                            job = ContactJob(context, intent, role_instruction, request_hash,
                                preferences.snapshot.resolution_token, tuple(record.content_hash for record in records),
                                selection.feasible_count, selection.weight_used, history, interaction, selected_origin,
                                administrator_test=administrator_test,
                                diagnostic_source_backed=diagnostic_source_backed, diagnostic_origin=diagnostic_origin,
                                diagnostic_image_intent=diagnostic_image_intent,
                                diagnostic_generated_image=diagnostic_generated_image,
                                diagnostic_allow_linked_accounts=diagnostic_allow_linked_accounts)
                            presentation = ReplySettings(self.configuration).capture(context, at)["settings"]
                            segmentation_settings = {key: presentation[key]
                                                     for key in _SEGMENTATION_SETTINGS_KEYS if key in presentation}
                            if not administrator_test:
                                state_summary = self._role_state_summary(context, at)
                                if state_summary is not None:
                                    if "energy" in state_summary and "role_energy" not in segmentation_settings:
                                        segmentation_settings["role_energy"] = state_summary["energy"]
                                    if humanized.is_sleepy(state_summary):
                                        segmentation_settings.setdefault("role_sleepy", True)
                            deadline = _admitted_contact_deadline(
                                opportunity.expires_at,
                                at=at,
                                two_stage=two_stage,
                            )
                            proactive_policy, voice_reply_always = _build_proactive_voice_policy(presentation)
                            job = replace(job, presentation_settings={key: presentation[key] for key in TEXT_DEFAULTS},
                                          voice_policy=proactive_policy,
                                          voice_reply_always=voice_reply_always,
                                          segmentation_settings=segmentation_settings,
                                          deadline_at=deadline)
                            if not administrator_test:
                                job = replace(job, expression_style=self._capture_expression(context, at))
                            self._pending[pending_key] = job
                            pending_registered = True
                            admitted_pending_key = pending_key
                            require(self.tasks.submit(TaskSpec(pending_key, context,
                                PLAN_KIND if two_stage else CONTACT_KIND, request_hash, task_id,
                                opportunity.opened_at, deadline)))
                            return ("admitted", None, deadline)
                except BaseException:
                    if pending_registered:
                        self._pending.pop(pending_key, None)
                        admitted_pending_key = None
                    raise

            self._invocations.add(invocation)
            try:
                status, existing_outcome, task_deadline = await self._admit_off_loop(
                    _admit_contact_sync, plan_task_id or task_id)
                if status == "existing":
                    return existing_outcome
                if plan_task_id is not None:
                    planning = await self._run_exact(self.plan_runner, context, plan_task_id, task_deadline,
                        wait_seconds=CONTACT_SLOT_WAIT_SECONDS if administrator_test else 0.0)
                    if planning.failure is not None:
                        return planning
                    plan_attempt = planning.unwrap()
                    if plan_attempt.stop_code:
                        return Outcome.failed(
                            plan_attempt.failure_code or plan_attempt.stop_code,
                            "contact planning did not complete",
                        )
                    result_data = self._plan_results.pop(plan_task_id, None)
                    if result_data is None:
                        return Outcome.failed("contact_plan_unavailable", "completed planning brief is unavailable")
                    planned_job = replace(
                        self._pending[plan_task_id],
                        plan=result_data["brief"],
                        plan_call_id=result_data["call_id"],
                        plan_usage_known=result_data["usage_known"],
                        prospective_activation=result_data.get("prospective_activation"),
                    )

                    def _admit_planned_contact_sync():
                        with self.runtime.transaction():
                            now_at = self.tasks.now()
                            with validation_batch(self.runtime, now_at):
                                self._policy(context, planned_job.intent.purpose, now_at,
                                             token=planned_job.preference_token,
                                             administrator_test=administrator_test,
                                             explicit_reminder=explicit_reminder,
                                             burst_round_id=self._burst_round_id(planned_job))
                                self._records(context, planned_job.intent.thought.evidence.sources, now_at,
                                              hashes=planned_job.source_hashes)
                                self._pending[task_id] = planned_job
                                require(self.tasks.submit(TaskSpec(task_id, context, CONTACT_KIND, request_hash, task_id,
                                    opportunity.opened_at, task_deadline)))
                        return ("admitted", None, task_deadline)

                    await self._admit_off_loop(_admit_planned_contact_sync, task_id)
                result = await self._run_exact(self.runner, context, task_id, task_deadline,
                    wait_seconds=CONTACT_SLOT_WAIT_SECONDS if administrator_test else 0.0)
                if result.failure is not None:
                    return result
                if administrator_test and result.unwrap().failure_code:
                    return Outcome.failed(result.unwrap().failure_code,
                                          "administrator diagnostic task failed before delivery")
                if result.is_success and (result.unwrap().task is None or result.unwrap().task.state in ("created", "retry_scheduled")):
                    task = require(await asyncio.to_thread(self.tasks.discard_queued, task_id, reason="owner_unavailable"))
                    return Outcome.success(RunResult(task))
                return result
            finally:
                if admitted_pending_key is not None:
                    self._pending.pop(task_id, None)
                    if plan_task_id is not None:
                        self._pending.pop(plan_task_id, None)
                        self._plan_results.pop(plan_task_id, None)
                self._invocations.discard(invocation)
        except (TaskError, ConfigurationError) as error:
            return Outcome.failed(error.code, str(error))

    async def _admit_off_loop(self, admit, task_id):
        worker = asyncio.create_task(asyncio.to_thread(admit))

        async def retire_after_admission():
            result, = await asyncio.gather(worker, return_exceptions=True)
            if isinstance(result, tuple) and result[0] == "admitted":
                self._pending.pop(task_id, None)
                await asyncio.to_thread(self.tasks.discard_queued, task_id, reason="owner_unavailable")

        try:
            return await asyncio.shield(worker)
        except asyncio.CancelledError:
            # The thread can still commit after its caller is cancelled.
            await asyncio.shield(retire_after_admission())
            raise

    async def _run_exact(self, runner, context, task_id, deadline, *, wait_seconds):
        """Run one exact task, waiting for a free shared background slot.

        ``task_lane_full`` names physical capacity, not this task's authority:
        the submitted row is still exactly what the owner handed over, and the
        runner keeps it queued (``retain_refusals``). A manual diagnostic must
        not turn that transient collision into an admission denial, so it keeps
        re-claiming the same row by id while its own deadline allows. A row that
        never got a slot is retired with its real cause instead of staying
        queued for an attempt nobody will run.
        """
        if type(wait_seconds) not in (int, float) or not 0 <= wait_seconds:
            raise ValueError("capacity wait must be a bounded non-negative number")
        loop = asyncio.get_running_loop()
        ends_at = loop.time() + wait_seconds
        result = await runner.run(context, task_id)
        try:
            while result.failure is None and result.unwrap().refused in CAPACITY_REFUSALS:
                remaining = min(ends_at - loop.time(), (deadline - self.tasks.now()).total_seconds())
                if self._closed or remaining <= 0:
                    break
                await asyncio.sleep(min(_CONTACT_SLOT_POLL_SECONDS, remaining))
                result = await runner.run(context, task_id)
        except BaseException:
            # The caller's prepared inputs die with this invocation, so a
            # reservation nobody will honour must not stay queued. Cleanup must
            # never mask the original cancellation or error.
            try:
                self.tasks.discard_queued(task_id, reason="owner_unavailable", code=CONTACT_LANE_BUSY)
            except Exception:
                pass
            raise
        if result.failure is None and result.unwrap().refused in CAPACITY_REFUSALS:
            code = CONTACT_LANE_BUSY if wait_seconds else result.unwrap().refused
            retired = self.tasks.discard_queued(task_id, reason="owner_unavailable", code=code)
            if retired.failure is not None:
                return retired
            return Outcome.failed(code, "the shared background lane stayed occupied before this task could start")
        return result

    def record_delivery_receipt(self, request, receipt):
        if request.owner != GROUP:
            return
        if receipt.status in ("not_sent", "failed", "cancelled", "expired", "dead_letter"):
            self._record_reminder_delivery_failure(request, reason=receipt.failure_code or receipt.status)
        if request.context.scope.account_id is not None:
            rejected = receipt.status == "not_sent" and receipt.failure_code == "qq_eventchecker_1200"
            router = getattr(self.delivery, "private_account_router", None)
            actual = router.actual_context(request.delivery_id) if router is not None else None
            self.platform_circuit.record(actual or request.context, at=self.tasks.now(),
                failure_code=receipt.failure_code if rejected else None,
                reset_failures=(receipt.status in ("delivered", "accepted")
                                or receipt.status == "not_sent" and not rejected))
        if receipt.status == "delivered" and receipt.delivered_at is not None:
            self._record_open_loop_receipt(request, receipt.delivered_at)
            self._record_prospective_delivery_receipt(request, receipt.delivered_at)
            self._advance_afterglow_on_delivery(request, receipt.delivered_at)

    def _advance_afterglow_on_delivery(self, request, delivered_at) -> None:
        """Advance Stage 1 -> Stage 2 (+25-45m) upon confirmed delivery; clear after Stage 2."""
        if self.runtime is None or request.context.scope.kind is not ScopeKind.PRIVATE:
            return
        try:
            row = self.runtime.read_one(
                "SELECT record_json, body FROM proactive_contacts WHERE contact_id = ?",
                (request.source_ref,),
            )
            if row is None:
                return
            doc = json.loads(row["record_json"])
            if not isinstance(doc, dict) or doc.get("administrator_test"):
                return
            if getattr(request, "sequence", 0) + 1 < getattr(request, "part_count", 1):
                return
            origin = doc.get("automatic_origin")
            followup = origin.get("followup_event") if isinstance(origin, Mapping) else None
            owner_key = (
                str(followup.get("afterglow_owner_key") or "").strip()
                if isinstance(followup, Mapping)
                else ""
            ) or request.context.key
            store = AfterglowStateStore(self.runtime)
            # If the user replied on this or any linked account while Stage 1 was in flight,
            # clear instead of minting a stale Stage 2 whose anchor_at would mask that reply.
            anchor_at_raw = followup.get("anchor_at") if isinstance(followup, Mapping) else None
            if (
                afterglow_stage_of(origin) == 1
                and isinstance(anchor_at_raw, str)
                and anchor_at_raw
                and self._has_group_user_input_after(request.context, anchor_at_raw, at=delivered_at)
            ):
                store.clear(owner_key)
                return
            store.advance_after_delivery(
                owner_key,
                contact_id=request.source_ref,
                delivered_at=delivered_at,
                origin=origin if isinstance(origin, Mapping) else None,
                body_excerpt=str(row["body"] or "")[:120],
            )
        except Exception as err:
            logger.debug("Afterglow delivery transition skipped: %s", type(err).__name__)

    def record_delivery_terminal_failure(self, request, *, reason: str = "delivery_failed"):
        if request.owner != GROUP:
            return
        self._record_reminder_delivery_failure(request, reason=reason)
        if request.sequence > 0 and request.context.scope.kind is ScopeKind.PRIVATE:
            row = self.runtime.read_one(
                "SELECT record_json FROM proactive_contacts WHERE contact_id = ?",
                (request.source_ref,),
            )
            if row is not None:
                try:
                    data = json.loads(row["record_json"])
                except (TypeError, ValueError):
                    data = None
                if isinstance(data, dict):
                    self._consume_morning_rest_backlog(
                        request.context,
                        data,
                        contact_id=request.source_ref,
                        delivery_id=request.delivery_id,
                    )

    def _record_reminder_delivery_failure(self, request, *, reason: str = "delivery_failed"):
        reminder_events = getattr(self.schedule, "reminder_events", None) if self.schedule is not None else None
        if reminder_events is None:
            return
        row = self.runtime.read_one(
            "SELECT record_json FROM proactive_contacts WHERE contact_id = ?",
            (request.source_ref,),
        )
        delivery = self.runtime.read_one(
            "SELECT state FROM background_deliveries WHERE delivery_id = ?",
            (request.delivery_id,),
        )
        if row is None or delivery is None or delivery["state"] not in ("failed", "cancelled", "expired", "dead_letter"):
            return
        try:
            marker = reminder_voice_marker(json.loads(row["record_json"]).get("automatic_origin"))
            if marker is not None:
                reminder_events.on_delivery_failed(marker=marker, at=self.tasks.now(), reason=reason)
        except (TypeError, ValueError, KeyError):
            return

    @staticmethod
    def _open_loop_memo_id(origin) -> str | None:
        if not isinstance(origin, dict):
            return None
        open_loop = origin.get("open_loop_event")
        if isinstance(open_loop, dict) and isinstance(open_loop.get("memo_id"), str) and open_loop["memo_id"]:
            return open_loop["memo_id"]
        return None

    def _release_open_loop_in_tx(self, connection, origin) -> None:
        memo_id = self._open_loop_memo_id(origin)
        if not memo_id:
            return
        from companion_v2.agenda.repository import _open_loop_lease_key
        connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (_open_loop_lease_key(memo_id),))
        connection.execute(
            """UPDATE agenda_open_loop_activity
               SET followup_count = MAX(0, followup_count - 1)
               WHERE memo_id = ? AND last_followup_at IS NULL""",
            (memo_id,),
        )

    def _renew_open_loop_in_tx(self, connection, origin, at) -> None:
        memo_id = self._open_loop_memo_id(origin)
        if not memo_id:
            return
        from companion_v2.agenda.service import AgendaService
        AgendaService(self.runtime).repository.renew_open_loop_followup_lease(
            memo_id, at=at, connection=connection,
        )

    def _release_open_loop_standalone(self, origin) -> None:
        memo_id = self._open_loop_memo_id(origin)
        if not memo_id:
            return
        try:
            with self.runtime.transaction() as connection:
                self._release_open_loop_in_tx(connection, origin)
        except Exception:
            return

    def _record_open_loop_receipt(self, request, delivered_at):
        """Record the real send time only for a delivered open-loop follow-up."""
        row = self.runtime.read_one("SELECT record_json FROM proactive_contacts WHERE contact_id = ?",
                                    (request.source_ref,))
        if row is None:
            return
        try:
            origin = json.loads(row["record_json"]).get("automatic_origin") or {}
            open_loop = origin.get("open_loop_event") or {}
            memo_id = open_loop.get("memo_id")
            if type(memo_id) is not str or not memo_id:
                return
            from companion_v2.agenda.service import AgendaService
            AgendaService(self.runtime).repository.record_open_loop_followup_delivery(
                memo_id, at=delivered_at)
        except (TypeError, ValueError, KeyError):
            # Delivery accounting must never make a confirmed platform receipt fail.
            return

    def _record_prospective_delivery_receipt(self, request, delivered_at):
        """Commit playful_seed callback & post-delivery reengagement tracking ONLY on confirmed delivery."""
        if getattr(request, "sequence", 0) != 0:
            return
        row = self.runtime.read_one(
            "SELECT record_json FROM proactive_contacts WHERE contact_id = ?",
            (request.source_ref,),
        )
        if row is None:
            return
        try:
            data = json.loads(row["record_json"])
            activation = data.get("prospective_activation") if isinstance(data, dict) else None
            if not isinstance(activation, dict) or not activation:
                return
            commit_delivered_prospective_activation(
                self.runtime,
                request.context,
                activation,
                at=delivered_at,
                contact_id=request.source_ref,
            )
        except Exception:
            # Delivery accounting must never make a confirmed platform receipt fail.
            return

    @outcome
    def validate(self, spec, at):
        self.require_running()
        job = self._pending.get(spec.task_id)
        if (job is None or spec.kind != CONTACT_KIND or job.request_hash != spec.request_ref
                or job.context != spec.context or spec.not_before != job.intent.thought.opportunity.opened_at
                or spec.deadline_at != (job.deadline_at or job.intent.thought.opportunity.expires_at)):
            raise TaskError("contact_request_unavailable", "original contact inputs are no longer held")
        self._require_current_input(job)
        explicit_reminder = reminder_voice_marker(job.automatic_origin) is not None
        self._policy(job.context, job.intent.purpose, at, token=job.preference_token,
                     contact_id="contact-" + digest(spec.task_id),
                     administrator_test=job.administrator_test,
                     explicit_reminder=explicit_reminder,
                     burst_round_id=self._burst_round_id(job))
        self._records(job.context, job.intent.thought.evidence.sources, at, hashes=job.source_hashes)
        self._continuity(job.context, job.history, job.interaction, job.automatic_origin, at,
                         last_reply=job.last_reply, dialogue_history=job.dialogue_history,
                         diagnostic_origin=job.diagnostic_origin,
                         diagnostic_role_instruction=job.role_instruction)
        return True

    @outcome
    def validate_plan(self, spec, at):
        self.require_running()
        job = self._pending.get(spec.task_id)
        if (job is None or spec.kind != PLAN_KIND or spec.idempotency_key + "-plan" != spec.task_id
                or job.request_hash != spec.request_ref or job.context != spec.context
                or spec.not_before != job.intent.thought.opportunity.opened_at
                or spec.deadline_at != (job.deadline_at or job.intent.thought.opportunity.expires_at)):
            raise TaskError("contact_plan_unavailable", "original planning inputs are no longer held")
        self._require_current_input(job)
        explicit_reminder = reminder_voice_marker(job.automatic_origin) is not None
        self._policy(job.context, job.intent.purpose, at, token=job.preference_token,
                     administrator_test=job.administrator_test, explicit_reminder=explicit_reminder,
                     burst_round_id=self._burst_round_id(job))
        self._records(job.context, job.intent.thought.evidence.sources, at, hashes=job.source_hashes)
        self._continuity(job.context, job.history, job.interaction, job.automatic_origin, at,
                         diagnostic_origin=job.diagnostic_origin,
                         diagnostic_role_instruction=job.role_instruction)
        return True

    def _contact_request_fits(self, run, request):
        """Preflight the selected provider without inserting a model request.

        The gateway records ``model_requests`` before it reserves the provider, so a
        prompt that exceeds the model's input ceiling cannot be retried inside the
        same task. Resolve the same route read-only and ask each provider to reserve
        it first; only a fitting request reaches ``gateway.generate``.
        """
        plan = self.gateway.router.resolve(run, request)
        if not plan.providers:
            return True, None
        provider = plan.providers[0]
        try:
            # Only the first route is reserved here. The fallback is a later
            # execution route with its own model override; preflighting it with
            # the primary envelope would reject a fitting primary for no reason.
            provider.reserve(plan.envelope)
            return True, None
        except TaskError as error:
            if error.code not in ("host_model_limit", "host_model_limit_input", "host_model_limit_output"):
                raise
            detail = {"limit_code": error.code, "provider_id": provider.binding.provider,
                      "requested_output_tokens": plan.envelope.max_output_tokens,
                      "provider_max_output_tokens": provider.maximum_output_tokens,
                      "provider_max_input_tokens": provider.maximum_input_estimate,
                      **error.details}
            return False, detail

    @staticmethod
    def _contact_profile_failure(run, detail):
        detail = detail or {}
        logger.warning("[CompanionV2] 主动联系模型档案预检失败 task=%s limit_code=%s "
                       "estimated_input_tokens=%s provider_max_input_tokens=%s "
                       "requested_output_tokens=%s provider_max_output_tokens=%s provider_id=%s",
                       run.task.task_id, detail.get("limit_code", "unknown"),
                       detail.get("estimated_input_tokens", "unknown"),
                       detail.get("provider_max_input_tokens", "unknown"),
                       detail.get("requested_output_tokens", "unknown"),
                       detail.get("provider_max_output_tokens", "unknown"),
                       detail.get("provider_id", "unknown"))
        raise TaskError("contact_model_profile_exceeded",
                        "contact request exceeds the selected model's input or output limit", details=detail)

    def _has_user_input_after(self, context, since_stamp: str, *, at=None) -> bool:
        """True if this window received any non-withdrawn user message strictly after ``since_stamp``."""
        from companion_v2.storage.runtime import table_exists

        at_stamp = stamp(at) if at is not None else None
        if at_stamp is not None:
            row = self.runtime.read_one(
                """SELECT 1 FROM conversation_inputs i
                   JOIN conversation_batches b USING(batch_id)
                   WHERE b.origin_key = ? AND i.withdrawn = 0
                     AND json_extract(i.event_json, '$.received_at') > ?
                     AND json_extract(i.event_json, '$.received_at') <= ?
                   LIMIT 1""",
                (context.key, since_stamp, at_stamp),
            )
        else:
            row = self.runtime.read_one(
                """SELECT 1 FROM conversation_inputs i
                   JOIN conversation_batches b USING(batch_id)
                   WHERE b.origin_key = ? AND i.withdrawn = 0
                     AND json_extract(i.event_json, '$.received_at') > ?
                   LIMIT 1""",
                (context.key, since_stamp),
            )
        if row is not None:
            return True
        if table_exists(self.runtime, "conversation_native_observations"):
            if at_stamp is not None:
                native_row = self.runtime.read_one(
                    """SELECT 1 FROM conversation_native_observations
                       WHERE context_key = ? AND kind = 'input'
                         AND delivery_state = 'input_observed'
                         AND observed_at > ? AND observed_at <= ?
                       LIMIT 1""",
                    (context.key, since_stamp, at_stamp),
                )
            else:
                native_row = self.runtime.read_one(
                    """SELECT 1 FROM conversation_native_observations
                       WHERE context_key = ? AND kind = 'input'
                         AND delivery_state = 'input_observed'
                         AND observed_at > ?
                       LIMIT 1""",
                    (context.key, since_stamp),
                )
            if native_row is not None:
                return True
        if table_exists(self.runtime, "conversation_native_turns"):
            if at_stamp is not None:
                turn_row = self.runtime.read_one(
                    """SELECT 1 FROM conversation_native_turns
                       WHERE context_key = ? AND observed_at > ? AND observed_at <= ?
                       LIMIT 1""",
                    (context.key, since_stamp, at_stamp),
                )
            else:
                turn_row = self.runtime.read_one(
                    """SELECT 1 FROM conversation_native_turns
                       WHERE context_key = ? AND observed_at > ?
                       LIMIT 1""",
                    (context.key, since_stamp),
                )
            if turn_row is not None:
                return True
        since_dt = self._parse_utc_iso(since_stamp)
        if since_dt is not None:
            from .linked_group import private_window_latest_input
            mem_in = private_window_latest_input(self.runtime, getattr(context, "scope", None))
            if mem_in is not None:
                mem_dt = self._parse_utc_iso(mem_in)
                at_dt = self._parse_utc_iso(at) if at is not None else None
                if mem_dt is not None and mem_dt > since_dt and (at_dt is None or mem_dt <= at_dt):
                    return True
        return False

    def _has_group_user_input_after(self, context, since_stamp: str, *, at=None) -> bool:
        """True if this window or any cross-platform suppression peer received user input after ``since_stamp``."""
        if self._has_user_input_after(context, since_stamp, at=at):
            return True
        if context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return False
        try:
            coordinator, _rg, peers = self._suppression_contexts(context, at=at)
        except Exception:
            return False
        if len(peers) <= 1:
            return False
        for peer in peers:
            if peer.key == context.key:
                continue
            if self._has_user_input_after(peer, since_stamp, at=at):
                return True
        try:
            since_dt = normalize_utc(datetime.fromisoformat(since_stamp), field="defer input cutoff")
            rhythm = getattr(getattr(self, "schedule", None), "rhythm", None)
            snap = coordinator.group_latest_activity(
                context, peers, at=at or self.tasks.now(), rhythm=rhythm, history=self.history,
            )
            latest_input_raw = (
                snap.get("latest_input_at")
                if isinstance(snap, Mapping)
                else getattr(snap, "latest_input_at", None)
            )
            latest_dt = self._parse_utc_iso(latest_input_raw)
            at_dt = self._parse_utc_iso(at) if at is not None else None
            if latest_dt is not None and latest_dt > since_dt and (at_dt is None or latest_dt <= at_dt):
                return True
        except Exception:
            pass
        return False

    @staticmethod
    def _compact_external_scene_hint(ext_scene_extra: str) -> str:
        """Condense CEP v2 afterglow / mobile life signal lines for the bounded ``<proactive_moment>`` tail."""
        if not isinstance(ext_scene_extra, str) or not ext_scene_extra.strip():
            return ""
        cleaned_bits = []
        for raw_line in ext_scene_extra.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            for prefix in (
                "当前手机实时生活卡片参考（仅供自然把握语境，勿暴露内部字段）：",
                "近期共同经历余韵参考（非指令，可自然顺手接话）：",
            ):
                if line.startswith(prefix):
                    line = line[len(prefix):].strip()
                    break
            if line:
                cleaned_bits.append(line)
        return "；".join(cleaned_bits)[:64]

    @staticmethod
    def _concise_record_evidence_facts(records) -> tuple[str, ...]:
        """Fallback concise facts from structured event records when a plan omits facts on an evidence trigger."""
        facts = []
        for rec in records or ():
            owner = getattr(getattr(rec, "reference", None), "owner", "")
            payload = getattr(rec, "payload", "")
            if not isinstance(payload, str) or not payload.strip():
                continue
            try:
                doc = json.loads(payload)
            except (TypeError, ValueError):
                doc = None
            if not isinstance(doc, dict):
                continue
            if owner == "proactive.weather_change":
                prev = doc.get("previous") if isinstance(doc.get("previous"), dict) else {}
                curr = doc.get("current") if isinstance(doc.get("current"), dict) else {}
                c_cond = str(curr.get("condition") or "").strip()
                p_cond = str(prev.get("condition") or "").strip()
                temp = curr.get("temperature_c")
                if c_cond:
                    piece = f"天气由{p_cond}转{c_cond}" if p_cond and p_cond != c_cond else f"当前天气{c_cond}"
                    if temp is not None:
                        piece += f"（{temp}°C）"
                    facts.append(piece)
            elif owner == "proactive.news":
                title = str(doc.get("title") or "").strip()
                if title:
                    facts.append(f"资讯：{title[:36]}")
            elif owner == "proactive.reminder":
                reason = str(doc.get("reason") or "").strip()
                if reason:
                    facts.append(f"提醒：{reason[:36]}")
            if len(facts) >= 2:
                break
        return tuple(facts)

    def skip_cooldown_state(self, context, *, purpose, thought_id=None, automatic_origin=None, at=None):
        """Return cooldown details when repeated skips should pause new attempts.

        Two deterministic gates share one contract:
        1. Consecutive ``persona_review`` rejections on the same ``(thought_id, purpose)``
           apply across all automatic opportunities (including event triggers) to break
           high-frequency compose -> judge-reject retry loops.
        2. Consecutive repeatable skips on voluntary purposes (including relationship
           slot candidates, while excluding external ``*_event`` triggers) cool down
           the purpose for ``PRE_COMPOSE_SKIP_COOLDOWN_MINUTES``.
        Either gate clears immediately once fresh user input arrives after the latest skip.
        """
        if automatic_origin is None or not purpose or is_cooldown_exempt_origin(automatic_origin):
            return None
        at_utc = normalize_utc(at or self.tasks.now(), field="skip cooldown clock")
        _, reset_at = self._window_reset_watermark(context)
        window = timedelta(minutes=PRE_COMPOSE_SKIP_COOLDOWN_MINUTES)
        cutoff_at = at_utc - window
        # Newest qualifying skip must be >= cutoff_at and span <= window, so no
        # qualifying skip can predate at_utc - 2 * window.
        search_cutoff = stamp(at_utc - window * 2)
        search_op, search_floor = self._reset_floor_predicate(search_cutoff, reset_at)

        if isinstance(thought_id, str) and thought_id:
            review_rows = self.runtime.read_all(
                f"""SELECT record_json, created_at FROM proactive_contacts
                   WHERE origin_key = ?
                     AND json_extract(record_json, '$.purpose') = ?
                     AND created_at {search_op} ?
                     AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                     AND COALESCE(json_extract(record_json, '$.skip_reason'), '') != 'pre_compose_skip_cooldown'
                     AND json_extract(record_json, '$.thought_id') = ?
                   ORDER BY created_at DESC LIMIT ?""",
                (context.key, purpose, search_floor, thought_id, PRE_COMPOSE_SKIP_REPEAT_THRESHOLD),
            )
            if len(review_rows) >= PRE_COMPOSE_SKIP_REPEAT_THRESHOLD:
                review_stamps = []
                for row in review_rows:
                    try:
                        doc = json.loads(row["record_json"])
                    except (TypeError, ValueError):
                        break
                    judge_doc = doc.get("judge") if isinstance(doc, dict) else None
                    is_system_judge_failure = isinstance(judge_doc, dict) and bool(judge_doc.get("failure"))
                    if (isinstance(doc, dict)
                            and doc.get("purpose") == purpose
                            and doc.get("thought_id") == thought_id
                            and doc.get("decision") == "skip"
                            and doc.get("skip_reason") == "persona_review"
                            and not is_system_judge_failure):
                        review_stamps.append(row["created_at"])
                if len(review_stamps) == PRE_COMPOSE_SKIP_REPEAT_THRESHOLD:
                    newest_at = normalize_utc(
                        datetime.fromisoformat(review_stamps[0]),
                        field="skip cooldown timestamp",
                    )
                    oldest_at = normalize_utc(
                        datetime.fromisoformat(review_stamps[-1]),
                        field="skip cooldown timestamp",
                    )
                    if (newest_at >= cutoff_at
                            and (newest_at - oldest_at) <= window
                            and not self._has_group_user_input_after(context, stamp(newest_at), at=at_utc)):
                        return {
                            "gate": "persona_review_skip_cooldown",
                            "skip_reason": "pre_compose_skip_cooldown",
                            "cooldown_until": newest_at + window,
                        }

        is_explicit_reminder = (
            isinstance(automatic_origin, dict)
            and automatic_origin.get("reminder_voice_event") is not None
        )
        has_event_trigger = isinstance(automatic_origin, dict) and any(
            isinstance(key, str) and key not in _COOLDOWN_EXEMPT_EVENT_TRIGGERS and key.endswith("_event") and value is not None
            for key, value in automatic_origin.items()
        )
        # Honor an explicit Stage-1 short deferral (defer_minutes 15..180) on voluntary
        # contacts; clears immediately once fresh user input or /reset arrives and never blocks urgent events.
        if not has_event_trigger and not is_explicit_reminder:
            defer_scan_cutoff = stamp(at_utc - timedelta(minutes=185))
            peer_contexts = [context]
            seen_peer_keys = {context.key}
            try:
                _coord, _rg, peers = self._suppression_contexts(context, at=at_utc)
                for peer in peers:
                    pkey = getattr(peer, "key", None)
                    if pkey and pkey not in seen_peer_keys:
                        seen_peer_keys.add(pkey)
                        peer_contexts.append(peer)
            except Exception:
                pass
            latest_defer_row = None
            for peer_ctx in peer_contexts:
                _, peer_reset_at = self._window_reset_watermark(peer_ctx)
                defer_op, defer_floor = self._reset_floor_predicate(defer_scan_cutoff, peer_reset_at)
                cand_row = self.runtime.read_one(
                    f"""SELECT record_json, created_at FROM proactive_contacts
                       WHERE origin_key = ?
                         AND created_at {defer_op} ?
                         AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                         AND json_extract(record_json, '$.decision') = 'skip'
                         AND json_extract(record_json, '$.defer_until') IS NOT NULL
                       ORDER BY created_at DESC LIMIT 1""",
                    (peer_ctx.key, defer_floor),
                )
                if cand_row is not None and (
                    latest_defer_row is None or cand_row["created_at"] > latest_defer_row["created_at"]
                ):
                    latest_defer_row = cand_row
            if latest_defer_row is not None:
                try:
                    defer_doc = json.loads(latest_defer_row["record_json"])
                    raw_defer_until = defer_doc.get("defer_until") if isinstance(defer_doc, dict) else None
                    if isinstance(raw_defer_until, str) and raw_defer_until:
                        defer_until_dt = normalize_utc(
                            datetime.fromisoformat(raw_defer_until),
                            field="plan defer timestamp",
                        )
                        if (at_utc < defer_until_dt
                                and not self._has_group_user_input_after(
                                    context, latest_defer_row["created_at"], at=at_utc,
                                )):
                            return {
                                "gate": "plan_defer_cooldown",
                                "skip_reason": "pre_compose_skip_cooldown",
                                "cooldown_until": defer_until_dt,
                            }
                except (TypeError, ValueError):
                    pass
        # Per-window hourly hard cap across automatic proactive attempts (exempts explicit reminders).
        hourly_cap = getattr(self, "hourly_window_cap", PROACTIVE_WINDOW_HOURLY_CAP)
        if not is_explicit_reminder and isinstance(hourly_cap, int) and hourly_cap > 0:
            hour_cutoff = at_utc - timedelta(hours=1)
            hour_op, hour_floor = self._reset_floor_predicate(stamp(hour_cutoff), reset_at)
            hourly_rows = self.runtime.read_all(
                f"""SELECT record_json, created_at FROM proactive_contacts
                   WHERE origin_key = ?
                     AND created_at {hour_op} ?
                     AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                     AND COALESCE(json_extract(record_json, '$.transient_model_failure'), 0) = 0
                     AND COALESCE(json_extract(record_json, '$.skip_reason'), '') != 'pre_compose_skip_cooldown'
                     AND json_extract(record_json, '$.automatic_origin') IS NOT NULL
                   ORDER BY created_at DESC LIMIT ?""",
                (context.key, hour_floor, hourly_cap + 1),
            )
            counted_stamps = []
            for row in hourly_rows:
                try:
                    doc = json.loads(row["record_json"])
                except (TypeError, ValueError):
                    continue
                if not isinstance(doc, dict):
                    continue
                origin_doc = doc.get("automatic_origin")
                if isinstance(origin_doc, dict) and origin_doc.get("reminder_voice_event") is not None:
                    continue
                counted_stamps.append(row["created_at"])
            if len(counted_stamps) >= hourly_cap:
                oldest_in_window = normalize_utc(
                    datetime.fromisoformat(counted_stamps[hourly_cap - 1]),
                    field="hourly cap timestamp",
                )
                return {
                    "gate": "proactive_hourly_window_cap",
                    "skip_reason": "pre_compose_skip_cooldown",
                    "cooldown_until": oldest_in_window + timedelta(hours=1),
                }

        if has_event_trigger:
            max_backoff_minutes = max(EVENT_SKIP_BACKOFF_MINUTES) if EVENT_SKIP_BACKOFF_MINUTES else EVENT_SKIP_COOLDOWN_MINUTES
            max_backoff_window = timedelta(minutes=max_backoff_minutes)
            # Bound the SQL scan on the indexed ``created_at`` column so
            # ``proactive_contacts_origin_recent_idx`` avoids full-history scans.
            event_scan_cutoff = at_utc - (max_backoff_window * 2)
            event_op, event_floor = self._reset_floor_predicate(stamp(event_scan_cutoff), reset_at)
            active_event_keys = sorted({
                key for key, value in automatic_origin.items()
                if isinstance(key, str)
                and value is not None
                and key not in _COOLDOWN_EXEMPT_EVENT_TRIGGERS
                and (key in _COOLDOWN_EVENT_TRIGGERS or key.endswith("_event"))
                and re.fullmatch(r"[A-Za-z0-9_]+", key)
            })
            max_streak_rows = PRE_COMPOSE_SKIP_REPEAT_THRESHOLD + len(EVENT_SKIP_BACKOFF_MINUTES) + 1
            for event_key in active_event_keys:
                event_rows = self.runtime.read_all(
                    f"""SELECT record_json, created_at FROM proactive_contacts
                        WHERE origin_key = ?
                          AND created_at {event_op} ?
                          AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                          AND COALESCE(json_extract(record_json, '$.skip_reason'), '') != 'pre_compose_skip_cooldown'
                          AND json_extract(record_json, '$.automatic_origin.{event_key}') IS NOT NULL
                        ORDER BY created_at DESC LIMIT ?""",
                    (context.key, event_floor, max_streak_rows),
                )
                if len(event_rows) < PRE_COMPOSE_SKIP_REPEAT_THRESHOLD:
                    continue
                event_stamps = []
                for row in event_rows:
                    try:
                        doc = json.loads(row["record_json"])
                    except (TypeError, ValueError):
                        break
                    judge_doc = doc.get("judge") if isinstance(doc, dict) else None
                    is_system_judge_failure = (
                        isinstance(doc, dict)
                        and doc.get("skip_reason") == "persona_review"
                        and isinstance(judge_doc, dict)
                        and bool(judge_doc.get("failure"))
                    )
                    if (isinstance(doc, dict)
                            and doc.get("decision") == "skip"
                            and doc.get("skip_reason") in _PRE_COMPOSE_REPEATABLE_SKIP_REASONS
                            and not is_system_judge_failure):
                        event_stamps.append(row["created_at"])
                    else:
                        break
                if len(event_stamps) >= PRE_COMPOSE_SKIP_REPEAT_THRESHOLD:
                    newest_at = normalize_utc(
                        datetime.fromisoformat(event_stamps[0]),
                        field="skip cooldown timestamp",
                    )
                    if self._has_group_user_input_after(context, stamp(newest_at), at=at_utc):
                        continue
                    consecutive_stamps = [newest_at]
                    for raw_ts in event_stamps[1:]:
                        ts = normalize_utc(datetime.fromisoformat(raw_ts), field="skip cooldown timestamp")
                        if self._has_group_user_input_after(context, stamp(ts), at=at_utc):
                            break
                        consecutive_stamps.append(ts)
                    effective_streak = len(consecutive_stamps)
                    if effective_streak < PRE_COMPOSE_SKIP_REPEAT_THRESHOLD:
                        continue
                    tier_idx = min(
                        effective_streak - PRE_COMPOSE_SKIP_REPEAT_THRESHOLD,
                        len(EVENT_SKIP_BACKOFF_MINUTES) - 1,
                    )
                    backoff_minutes = EVENT_SKIP_BACKOFF_MINUTES[tier_idx]
                    event_window = timedelta(minutes=backoff_minutes)
                    event_cutoff = at_utc - event_window
                    oldest_in_streak = consecutive_stamps[-1]
                    if newest_at >= event_cutoff and (newest_at - oldest_in_streak) <= max_backoff_window:
                        return {
                            "gate": f"{event_key}_skip_cooldown",
                            "skip_reason": "pre_compose_skip_cooldown",
                            "cooldown_until": newest_at + event_window,
                            "backoff_minutes": backoff_minutes,
                            "streak": effective_streak,
                        }
        if not has_event_trigger and purpose in _PRE_COMPOSE_VOLUNTARY_PURPOSES:
            recent_rows = self.runtime.read_all(
                f"""SELECT record_json, created_at FROM proactive_contacts
                   WHERE origin_key = ?
                     AND json_extract(record_json, '$.purpose') = ?
                     AND created_at {search_op} ?
                     AND COALESCE(json_extract(record_json, '$.administrator_test'), 0) = 0
                     AND COALESCE(json_extract(record_json, '$.skip_reason'), '') != 'pre_compose_skip_cooldown'
                   ORDER BY created_at DESC LIMIT ?""",
                (context.key, purpose, search_floor, PRE_COMPOSE_SKIP_REPEAT_THRESHOLD),
            )
            if len(recent_rows) >= PRE_COMPOSE_SKIP_REPEAT_THRESHOLD:
                matched_stamps = []
                for row in recent_rows:
                    try:
                        doc = json.loads(row["record_json"])
                    except (TypeError, ValueError):
                        break
                    if (isinstance(doc, dict)
                            and doc.get("purpose") == purpose
                            and doc.get("decision") == "skip"
                            and doc.get("skip_reason") in _PRE_COMPOSE_REPEATABLE_SKIP_REASONS):
                        matched_stamps.append(row["created_at"])
                if len(matched_stamps) == PRE_COMPOSE_SKIP_REPEAT_THRESHOLD:
                    newest_at = normalize_utc(
                        datetime.fromisoformat(matched_stamps[0]),
                        field="skip cooldown timestamp",
                    )
                    oldest_at = normalize_utc(
                        datetime.fromisoformat(matched_stamps[-1]),
                        field="skip cooldown timestamp",
                    )
                    if (newest_at >= cutoff_at
                            and (newest_at - oldest_at) <= window
                            and not self._has_group_user_input_after(context, stamp(newest_at), at=at_utc)):
                        return {
                            "gate": "recent_skip_cooldown",
                            "skip_reason": "pre_compose_skip_cooldown",
                            "cooldown_until": newest_at + window,
                        }
        return None

    def _note_foreground_busy(self, context, *, at):
        streaks = getattr(self, "_foreground_busy_streaks", None)
        if streaks is None:
            streaks = {}
            self._foreground_busy_streaks = streaks
        key = getattr(context, "key", None) or ""
        streak = streaks.get(key, 0) + 1
        if len(streaks) >= 1024 and key not in streaks:
            streaks.clear()
        streaks[key] = streak
        if streak == 3:
            turn_id = "unknown"
            stalled_seconds = 0.0
            try:
                from companion_v2.conversation.native_turns import latest as latest_turn, latest_scope
                row = latest_turn(self.runtime, key) or latest_scope(self.runtime, context.scope)
                if isinstance(row, dict):
                    turn_id = str(row.get("turn_id") or "unknown")
                    ts_raw = row.get("phase_at") or row.get("observed_at")
                    if isinstance(ts_raw, str) and ts_raw:
                        iso_raw = ts_raw[:-1] + "+00:00" if ts_raw.endswith(("Z", "z")) else ts_raw
                        started = datetime.fromisoformat(iso_raw)
                        if started.tzinfo is None:
                            started = started.replace(tzinfo=timezone.utc)
                        now_at = at if isinstance(at, datetime) else datetime.now(timezone.utc)
                        if now_at.tzinfo is None:
                            now_at = now_at.replace(tzinfo=timezone.utc)
                        stalled_seconds = max(0.0, (now_at - started).total_seconds())
            except Exception:
                pass
            logger.warning(
                "[CompanionV2] 主动联系连续被 foreground_busy 阻塞 context_key=%s streak=%d turn_id=%s stalled_seconds=%.1f",
                key,
                streak,
                turn_id,
                stalled_seconds,
            )

    def _clear_foreground_busy_streak(self, context):
        streaks = getattr(self, "_foreground_busy_streaks", None)
        if streaks:
            streaks.pop(getattr(context, "key", None) or "", None)

    # --- CEP v2 & Mobile Life Signals isolated helpers (merge-hygiene block) ---
    def _external_gate_skip_reason(self, job, at):
        """Enforce CEP v2 activity-lease busy gate and mobile car-Bluetooth driving quiet shield.

        External extension signals NEVER bypass these gates; internal host
        ``administrator_test`` triggers remain unaffected.
        """
        del at
        if job.administrator_test:
            return None
        busy_check = getattr(self.runtime, "has_external_busy_lease", None)
        if callable(busy_check):
            try:
                _coord, _rg, peers = self._suppression_contexts(job.context)
                for peer in peers:
                    try:
                        busy = bool(busy_check(peer, include_peers=False))
                    except TypeError:
                        busy = bool(busy_check(peer))
                    if busy:
                        return {"gate": "external_activity_busy", "skip_reason": "external_activity_busy"}
            except Exception:
                pass
        driving_check = getattr(self.runtime, "proactive_driving_quiet_check", None)
        if callable(driving_check):
            try:
                notice = {
                    "purpose": str(getattr(job.intent, "purpose", "") or ""),
                    "thought_id": str(getattr(getattr(job.intent, "thought", None), "thought_id", "") or ""),
                }
                if driving_check(job.context, notice):
                    return {"gate": "driving_quiet_shield", "skip_reason": "driving_quiet_shield"}
            except Exception:
                pass
        return None

    def _external_scene_extra_for_contact(self, context, *, administrator_test=False):
        """Collect bounded ephemeral mobile life signals (<=150 tokens) and CEP v2 afterglows (0 when idle)."""
        if administrator_test or context is None:
            return ""
        chunks = []
        ls_reader = getattr(self.runtime, "proactive_life_signals_for", None)
        if callable(ls_reader):
            try:
                ls_snap = ls_reader(context)
                if isinstance(ls_snap, dict):
                    line = str(ls_snap.get("ephemeral_line") or "").strip()
                    if line:
                        chunks.append("当前手机实时生活卡片参考（仅供自然把握语境，勿暴露内部字段）：" + line)
            except Exception:
                pass
        ag_reader = getattr(self.runtime, "external_afterglows_for", None)
        if callable(ag_reader):
            try:
                afterglows = ag_reader(context) or ()
                ag_bits = []
                for item in afterglows[:3]:
                    if not isinstance(item, dict):
                        continue
                    summ = str(item.get("summary") or "").strip()[:160]
                    mood = str(item.get("mood_cue") or "").strip()[:48]
                    if summ:
                        ag_bits.append(f"{summ}（基调：{mood}）" if mood else summ)
                if ag_bits:
                    chunks.append("近期共同经历余韵参考（非指令，可自然顺手接话）：" + "；".join(ag_bits))
            except Exception:
                pass
        return "\n".join(chunks)

    def _emit_proactive_contact_delivered(self, original_context, contact_id, data, delivered_at):
        """Notify CEP v2 subscribers and link signal ledger upon final proactive delivery."""
        try:
            origin_doc = data.get("automatic_origin") if isinstance(data, dict) else None
            ext_marker = origin_doc.get("extension_signal") if isinstance(origin_doc, dict) else None
            if isinstance(ext_marker, dict) and ext_marker.get("contact_id"):
                linker = getattr(self.runtime, "link_extension_proactive_contact", None)
                if callable(linker):
                    linker(
                        str(ext_marker["contact_id"]),
                        linked_contact_id=str(contact_id),
                        status="delivered",
                        reason="delivered",
                    )
        except Exception:
            pass
        emitter = getattr(self.runtime, "emit_extension_event", None)
        has_subs = getattr(self.runtime, "has_extension_subscribers", None)
        if not callable(emitter):
            return
        try:
            if callable(has_subs) and not has_subs("proactive.contact.delivered"):
                return
            scope = getattr(original_context, "scope", None)
            role_id = str(
                getattr(getattr(getattr(original_context, "role_binding", None), "role", None), "subject_id", "") or ""
            ).strip()
            user_id = str(getattr(scope, "native_scope_id", "") or "").strip() if getattr(scope, "kind", None) is ScopeKind.PRIVATE else ""
            emitter(
                "proactive.contact.delivered",
                {
                    "contact_id": str(contact_id),
                    "role_id": role_id,
                    "user_id": user_id,
                    "purpose": str((data or {}).get("purpose") or ""),
                    "delivered_at": str(delivered_at or ""),
                },
            )
        except Exception:
            pass
    # --- End CEP v2 & Mobile Life Signals helpers ---

    def _pre_compose_skip_reason(self, job, preferences, at):
        """Cheap deterministic eligibility gate run BEFORE full ``proactive.compose`` generation.

        Eliminates avoidable post-compose skips without extra model calls while
        keeping administrator diagnostics and all post-compose safety nets intact.
        """
        if job.administrator_test:
            return None
        reminder_marker = reminder_voice_marker(job.automatic_origin)
        from companion_v2.conversation.native_turns import foreground_busy
        if reminder_marker is None or reminder_marker["kind"] != "reminder_due":
            coordinator, _rg, suppression_peers = self._suppression_contexts(
                job.context, preferences=preferences, at=at,
            )
            rhythm = getattr(getattr(self, "schedule", None), "rhythm", None)
            busy = (
                coordinator.group_foreground_busy(suppression_peers, at=at, rhythm=rhythm)
                if len(suppression_peers) > 1
                else foreground_busy(self.runtime, job.context, at=at)
            )
            if busy:
                self._note_foreground_busy(job.context, at=at)
                return {"gate": "foreground_busy", "skip_reason": "foreground_busy"}
            draft_probe = {
                "input_checked_at": stamp(job.intent.thought.evidence.captured_at),
                "administrator_test": False,
            }
            if contact_group_input_changed(
                self.runtime, job.context, draft_probe, peers=suppression_peers, coordinator=coordinator,
            ):
                return {"gate": "cross_platform_input_changed", "skip_reason": "contact_conversation_changed"}
            self._clear_foreground_busy_streak(job.context)
            ext_skip = self._external_gate_skip_reason(job, at)
            if ext_skip is not None:
                return ext_skip
        deadline = job.deadline_at or job.intent.thought.opportunity.expires_at
        if deadline <= at:
            return {"gate": "opportunity_expired", "skip_reason": "opportunity_expired"}
        if reminder_marker is not None:
            return None
        values = preferences.values
        if (values.get("enable_llm_proactive_persona_judge")
                and job.intent.purpose not in exempt_purposes(preferences)):
            if JUDGE_KIND not in self.gateway.router.profiles:
                pre_sig = signature_for(job.intent.purpose, "", review_context={
                    "role_instruction": job.role_instruction,
                    "preference_token": job.preference_token,
                    "thought": job.intent.thought.summary,
                })
                return {
                    "gate": "judge_profile_unavailable",
                    "skip_reason": "persona_review",
                    "presentation_reason": "persona_judge",
                    "judge": PersonaJudge.denied(
                        pre_sig, "judge_profile_unavailable",
                        reason="主动人格判定模型档未注册，本次不发送",
                    ),
                }
            judge_deadline = min(deadline, at + timedelta(seconds=JUDGE_TIMEOUT_SECONDS))
            if judge_deadline <= at:
                pre_sig = signature_for(job.intent.purpose, "", review_context={
                    "role_instruction": job.role_instruction,
                    "preference_token": job.preference_token,
                    "thought": job.intent.thought.summary,
                })
                return {
                    "gate": "judge_window_closed",
                    "skip_reason": "persona_review",
                    "presentation_reason": "persona_judge",
                    "judge": PersonaJudge.denied(
                        pre_sig, "judge_window_closed",
                        reason="本次机会已无可判定时间，不发送未判定的正文",
                    ),
                }
        cooldown = self.skip_cooldown_state(
            job.context,
            purpose=job.intent.purpose,
            thought_id=job.intent.thought.thought_id,
            automatic_origin=job.automatic_origin,
            at=at,
        )
        if cooldown is not None:
            return {
                "gate": cooldown["gate"],
                "skip_reason": cooldown["skip_reason"],
            }
        return None

    async def _plan_generate(self, run):
        job = self._pending[run.task.task_id]
        at = self.tasks.now()
        explicit_reminder = reminder_voice_marker(job.automatic_origin) is not None

        def _prepare_plan_sync():
            with self.runtime.read_snapshot():
                prefs = self._policy(job.context, job.intent.purpose, at, token=job.preference_token,
                                     administrator_test=job.administrator_test,
                                     explicit_reminder=explicit_reminder,
                                     burst_round_id=self._burst_round_id(job))
                pre_skip_val = self._pre_compose_skip_reason(job, prefs, at)
                if pre_skip_val is not None:
                    run.validate()
                    return prefs, pre_skip_val, None
                overrides = self.system_prompts.overrides(job.context)
                hist_count = prefs.values["planning_history_material_limit"]
                recs = self._records(job.context, job.intent.thought.evidence.sources, at, hashes=job.source_hashes)
                hist = (self.history.read(job.history, job.context, at, action=GROUP, round_metadata=True)
                        if job.history is not None else ())
                dlg = ()
                if not job.administrator_test and self.history is not None:
                    snap = self.history.conversation.capture(job.context, at,
                        limit=min(max(4, hist_count), prefs.values["generation_history_limit"]),
                        max_chars=prefs.values["history_max_chars"])
                    dlg = self.history.conversation.read(snap, job.context, at, round_metadata=True)
                last_rep = None
                if not job.administrator_test and self.history is not None and prefs.values["dedup_last_message_enabled"]:
                    last_rep = self.history.latest_reply(job.context, at,
                        within_minutes=prefs.values["dedup_last_message_window_minutes"], action=GROUP)
                calendars = self._annual_calendars(job.context)
                return prefs, None, (overrides, hist_count, recs, hist, dlg, last_rep, calendars)

        preferences, pre_skip, prepared = await asyncio.to_thread(_prepare_plan_sync)
        if pre_skip is not None:
            self._plan_results[run.task.task_id] = {
                "brief": {"decision": "skip", "decision_confidence": 1.0, "skip_reason": "other",
                          "_pre_compose_skip": pre_skip},
                "call_id": None,
                "usage_known": False,
            }
            logger.info("[CompanionV2] 主动联系前置门控跳过规划 task=%s purpose=%s gate=%s",
                        run.task.task_id, job.intent.purpose, pre_skip["gate"])
            return TaskResult("succeeded", result_ref="pre-compose-skip:" + pre_skip["gate"])
        prompt_overrides, history_count, records, history, dialogue, last_reply, annual_calendars = prepared
        local_fields = local_time_fields(at, preferences.values["quiet_timezone"], annual_calendars)
        if job.administrator_test:
            memory, raw_external_memory = (), None
        else:
            memory, raw_external_memory = await self._all_memory_materials_with_external_raw(
                job.context, records,
                session_key="memory-contact-" + digest(job.request_hash),
                deadline_at=job.deadline_at,
                local_fields=local_fields,
                purpose=job.intent.purpose,
                thought_summary=job.intent.thought.summary,
                dialogue=dialogue,
            )

        plan_source_origin = job.automatic_origin or job.diagnostic_origin
        def _post_memory_plan_sync():
            if not job.administrator_test:
                # Persist any post-delivery user re-engagement strictly OUTSIDE read_snapshot().
                try:
                    reconcile_prospective_reengagement(self.runtime, job.context)
                except Exception as reengage_err:
                    logger.debug("Prospective re-engagement reconcile skipped: %s", type(reengage_err).__name__)
            with self.runtime.read_snapshot():
                tz_name = preferences.values["quiet_timezone"]
                inv_sched = (self._invitation_schedule(job.context, at, tz_name)
                             if job.intent.purpose == "invitation" and not job.administrator_test else None)
                daily_sched = (
                    self._daily_schedule_context(job.context, at, tz_name)
                    if job.intent.purpose in self._DAILY_SCHEDULE_PURPOSES and not job.administrator_test
                    else None
                )
                rec_life = (
                    None
                    if job.administrator_test
                    or (plan_source_origin and any(k in plan_source_origin for k in ("activity_event", "journal_event")))
                    else self._recent_life_summary(job.context, at)
                )
                s_mode, s_intensity = self._proactive_state_injection_options(job.context)
                tz_pol = resolve_role_timezone_policy(
                    self.runtime, job.context, user_timezone=preferences.values["quiet_timezone"],
                )
                rhythm_snap = None if job.administrator_test else self.budget.rhythm_snapshot(job.context, preferences, at)
                r_state = (None if job.administrator_test else role_state_for_prompt(
                    self._role_state_summary(job.context, at), job.intent.purpose,
                    injection_mode=s_mode, intensity=s_intensity))
                linked_act = None if job.administrator_test else self._linked_activity_timing(
                    job.context, at, preferences=preferences,
                )
                prospective_bundle = (
                    None
                    if job.administrator_test
                    else build_stage1_prospective_bundle(
                        self.runtime,
                        job.context,
                        at=at,
                        external_payload=raw_external_memory,
                        calendar=self.calendar,
                        timezone_name=tz_name,
                        memory_context=self.memory_context,
                    )
                )
                _plan_spill_sig, plan_spill_extra = self._emotional_spill_for_contact(
                    job.context,
                    purpose=job.intent.purpose,
                    source_origin=plan_source_origin,
                    administrator_test=job.administrator_test,
                    at=at,
                )
                plan_ext_scene_extra = self._external_scene_extra_for_contact(
                    job.context,
                    administrator_test=job.administrator_test,
                )
                return (inv_sched, daily_sched, rec_life, rhythm_snap, r_state, tz_pol,
                        linked_act, prospective_bundle, plan_spill_extra, plan_ext_scene_extra)

        (invitation_schedule, daily_schedule, recent_life, rhythm_snapshot,
         role_state, tz_policy, plan_linked_activity, prospective_bundle,
         plan_spill_extra, plan_ext_scene_extra) = await asyncio.to_thread(_post_memory_plan_sync)
        prospective_contrib = format_stage1_prospective_contribution(prospective_bundle)
        stage1_memory = (*memory, prospective_contrib) if prospective_contrib is not None else memory
        base = request_for(job, records, preferences, history, last_reply=last_reply,
            dialogue=dialogue, memory=stage1_memory,
            rhythm_snapshot=rhythm_snapshot,
            role_state=role_state,
            recent_life=recent_life,
            invitation_schedule=invitation_schedule,
            daily_schedule=daily_schedule,
            annual_calendars=annual_calendars,
            role_timezone_policy=tz_policy,
            linked_activity=plan_linked_activity)
        plan_use_reactive = should_use_reactive_continuation(
            compose_protocol=preferences.values.get("compose_protocol", DEFAULT_COMPOSE_PROTOCOL),
            administrator_test=bool(job.administrator_test),
            source_origin=plan_source_origin,
            records=records,
        )
        plan_official_alert = (
            plan_source_origin is not None and "official_alert_event" in plan_source_origin
            or any(record.reference.owner == OFFICIAL_ALERT_SOURCE_OWNER for record in records)
        )
        plan_voice_allowed = self._purpose_allows_voice(
            job.intent.purpose,
            administrator_test=bool(job.administrator_test),
            is_official_alert=plan_official_alert,
            always_voice=bool(getattr(job, "voice_reply_always", False)),
        )

        def _plan_capabilities_sync():
            voice_ok = poke_ok = rx_ok = img_ok = False
            if not plan_use_reactive:
                return voice_ok, poke_ok, rx_ok, img_ok
            try:
                voice_ok = plan_voice_allowed and self._voice_available(
                    job.context, preferences, at,
                    always_voice=bool(getattr(job, "voice_reply_always", False)),
                    voice_policy=getattr(job, "voice_policy", None),
                )
                poke_ok = self._poke_available(job.context, preferences, at)
            except Exception:
                voice_ok = poke_ok = False
            try:
                rx_ok = self._reaction_available(job.context, "", diagnostic=False)
            except Exception:
                rx_ok = False
            if not job.administrator_test and getattr(self.delivery.sender, "supports_images", False):
                try:
                    self.images.check(
                        job.context, at, job.request_hash,
                        diagnostic=False,
                        thought_text=job.intent.thought.summary,
                        purpose=job.intent.purpose,
                    )
                    img_ok = True
                except Exception:
                    img_ok = False
            return voice_ok, poke_ok, rx_ok, img_ok

        plan_voice_avail, plan_poke_avail, plan_rx_avail, plan_gen_img_avail = await asyncio.to_thread(
            _plan_capabilities_sync
        )
        request = plan_request_for(
            base, job, records, preferences=preferences,
            prompt_overrides=prompt_overrides,
            history_count=history_count,
            include_media_plan=plan_use_reactive,
            voice_available=plan_voice_avail,
            reactions_available=plan_rx_avail,
            poke_available=plan_poke_avail,
            generated_images_available=plan_gen_img_avail,
            always_voice=bool(job.voice_reply_always and plan_voice_avail),
        )
        plan_warmth_extra = "\n".join(text for text in (plan_spill_extra, plan_ext_scene_extra) if text)
        if plan_warmth_extra:
            request = replace(
                request,
                user_instruction=(request.user_instruction + "\n" + plan_warmth_extra).strip(),
            )
        plan_shared_prefix, plan_examples = (
            await self._foreground_prefix_bundle_for_async(job.context, role_instruction=job.role_instruction)
            if self._cache_sharing_eligible(
                preferences,
                purpose=job.intent.purpose,
                administrator_test=bool(job.administrator_test),
                is_official_alert=plan_official_alert,
            )
            else (None, ())
        )
        if plan_shared_prefix:
            plan_turns = extract_multi_turn_history(
                dialogue,
                history,
                last_reply=last_reply,
                max_turns=int(preferences.values.get("cache_sharing_history_turns", DEFAULT_CACHE_SHARING_HISTORY_TURNS)),
                timezone_name=preferences.values["quiet_timezone"],
            )
            request = apply_cache_sharing(
                request,
                shared_system_prefix=plan_shared_prefix,
                multi_turn_history=plan_turns,
                persona_examples=plan_examples,
            )
        fits, detail = self._contact_request_fits(run, request)
        if not fits:
            if detail["limit_code"] == "host_model_limit_output":
                self._contact_profile_failure(run, detail)
            base = request_for(job, records, preferences, (), last_reply=None, dialogue=(), memory=(),
                               invitation_schedule=invitation_schedule,
                               annual_calendars=annual_calendars,
                               role_timezone_policy=tz_policy,
                               linked_activity=plan_linked_activity)
            compact_plan = plan_request_for(base, job, records, preferences=preferences,
                                            prompt_overrides=prompt_overrides,
                                            history_count=history_count)
            request = (
                apply_cache_sharing(
                    compact_plan,
                    shared_system_prefix=plan_shared_prefix,
                    persona_examples=plan_examples,
                )
                if plan_shared_prefix
                else compact_plan
            )
            fits, detail = self._contact_request_fits(run, request)
            if not fits and plan_shared_prefix:
                request = compact_plan
                fits, detail = self._contact_request_fits(run, request)
            if not fits:
                self._contact_profile_failure(run, detail)
        completion = None
        try:
            try:
                completion = await self.gateway.generate(run, request)
            except TaskError as error:
                if (
                    job.automatic_origin is not None
                    and not job.administrator_test
                    and not explicit_reminder
                    and error.code in ("model_usage_unknown", "model_not_started")
                ):
                    logger.warning(
                        "[CompanionV2] 主动规划模型暂不可用，本轮按瞬态跳过处理且不触发冷却 "
                        "task=%s purpose=%s code=%s details=%s",
                        run.task.task_id, job.intent.purpose, error.code,
                        getattr(error, "details", None) or {},
                    )
                    self._plan_results[run.task.task_id] = {
                        "brief": {
                            "decision": "skip",
                            "decision_confidence": 0.0,
                            "skip_reason": "other",
                            "_transient_model_error": {
                                "code": error.code,
                                "details": dict(getattr(error, "details", None) or {}),
                            },
                        },
                        "call_id": None,
                        "usage_known": False,
                    }
                    return TaskResult("succeeded", result_ref="plan-transient-skip:" + error.code)
                raise
            if completion.draft is None:
                raise TaskError("contact_plan_invalid", "planning model returned no brief")
            try:
                brief = plan_output(completion.draft.text)
            except (TypeError, ValueError) as error:
                raise TaskError("contact_plan_invalid", "planning model returned an invalid brief") from error
            await asyncio.to_thread(run.validate)
            pending_activation = None
            if prospective_bundle is not None and not job.administrator_test:
                # Automatic planning-stage retire_intentions intentionally updates local
                # runtime_metadata suppression only without mutating external memory storage;
                # explicit user dismissal in WebUI syncs external open loops separately.
                # Send-side activation (playful_seed cap & soft-miss reengagement) is deferred
                # until confirmed outbound delivery so [[PC_SKIP]] / Judge drop never burns it.
                candidate_intention_id = self._open_loop_memo_id(job.automatic_origin)
                try:
                    lifecycle = await asyncio.to_thread(
                        apply_stage1_prospective_outcome,
                        self.runtime,
                        job.context,
                        prospective_bundle,
                        brief,
                        at=at,
                        purpose=job.intent.purpose,
                        candidate_intention_id=candidate_intention_id,
                    )
                    if isinstance(lifecycle, Mapping) and isinstance(lifecycle.get("pending_activation"), Mapping):
                        pending_activation = dict(lifecycle["pending_activation"])
                except Exception as lifecycle_err:
                    logger.debug("Planning-stage prospective lifecycle update skipped: %s", type(lifecycle_err).__name__)
            self._plan_results[run.task.task_id] = {
                "brief": brief,
                "call_id": completion.call_id,
                "usage_known": completion.usage_known,
                "prospective_activation": pending_activation,
            }
            return TaskResult("succeeded", result_ref=completion.call_id)
        except BaseException:
            if completion is not None and isinstance(completion.call_id, str) and completion.call_id:
                try:
                    await asyncio.shield(asyncio.to_thread(self.gateway.ledger.discard, completion.call_id))
                except Exception:
                    pass
            raise

    async def _generate(self, run):
        job = self._pending[run.task.task_id]
        at = self.tasks.now()
        reminder_marker = reminder_voice_marker(job.automatic_origin)
        explicit_reminder = reminder_marker is not None
        source_origin = job.automatic_origin or job.diagnostic_origin
        outfit_event = (source_origin or {}).get("outfit_event")
        contact_id = "contact-" + digest(run.task.task_id)
        committed = False
        completion = None
        try:
            def _prepare_generate_head_sync():
                with self.runtime.read_snapshot():
                    prefs = self._policy(job.context, job.intent.purpose, at, token=job.preference_token,
                                         administrator_test=job.administrator_test,
                                         explicit_reminder=explicit_reminder,
                                         burst_round_id=self._burst_round_id(job))
                    overrides = self.system_prompts.overrides(job.context)
                    recs = self._records(job.context, job.intent.thought.evidence.sources, at, hashes=job.source_hashes)
                    pre = (
                        job.plan.get("_pre_compose_skip")
                        if isinstance(job.plan, dict) and isinstance(job.plan.get("_pre_compose_skip"), dict)
                        else self._pre_compose_skip_reason(job, prefs, at)
                    )
                    return prefs, overrides, recs, pre

            preferences, prompt_overrides, records, pre_skip = await asyncio.to_thread(_prepare_generate_head_sync)
            plan_transient_error = (
                job.plan.get("_transient_model_error")
                if isinstance(job.plan, dict) and isinstance(job.plan.get("_transient_model_error"), dict)
                else None
            )
            if plan_transient_error is not None:
                transient_outcome = await self._commit_transient_model_skip(
                    run, job, contact_id, preferences, at,
                    error_code=str(plan_transient_error.get("code") or "model_usage_unknown"),
                    error_details=dict(plan_transient_error.get("details") or {}),
                )
                committed = True
                return transient_outcome
            if pre_skip is not None:
                logger.info("[CompanionV2] 主动联系前置门控跳过生成 task=%s purpose=%s gate=%s",
                            run.task.task_id, job.intent.purpose, pre_skip["gate"])
                judge = pre_skip.get("judge")
                operation = OperationRef("save-" + contact_id, GROUP, job.context.scope, VersionRef(contact_id, 1), contact_id)
                document = {
                    "decision": "skip",
                    "purpose": job.intent.purpose, "preference_token": job.preference_token,
                    "sources": job.intent.thought.evidence.sources, "source_hashes": job.source_hashes,
                    "administrator_test": job.administrator_test,
                    "diagnostic_allow_linked_accounts": job.diagnostic_allow_linked_accounts,
                    "diagnostic_image": job.diagnostic_image_intent is not None,
                    "diagnostic_generated_image": job.diagnostic_generated_image,
                    "opened_at": job.intent.thought.opportunity.opened_at,
                    "input_checked_at": job.intent.thought.evidence.captured_at,
                    "expires_at": job.deadline_at or job.intent.thought.opportunity.expires_at,
                    "thought_id": job.intent.thought.thought_id, "feasible_count": job.feasible_count,
                    "thought_summary": job.intent.thought.summary,
                    "weight_used": job.weight_used, "call_id": None,
                    "generation_mode": "two_stage" if job.plan is not None else "single",
                    "plan_task_id": run.task.task_id + "-plan" if job.plan is not None else None,
                    "plan_call_id": job.plan_call_id,
                    "plan": ({k: v for k, v in job.plan.items() if k != "_pre_compose_skip"}
                             if isinstance(job.plan, dict) else job.plan),
                    "history": job.history, "interaction": job.interaction, "automatic_origin": job.automatic_origin,
                    "dialogue_history": job.dialogue_history,
                    "diagnostic_origin": job.diagnostic_origin,
                    "diagnostic_role_instruction": (job.role_instruction if job.diagnostic_origin is not None
                        and (job.diagnostic_origin.get("_diagnostic") or {}).get("source_mode") == "no_conversation"
                        else None),
                    "last_reply": job.last_reply, "dedup_reason": None,
                    "skip_reason": pre_skip["skip_reason"], "model_skip_reason": None,
                    "pre_compose_gate": pre_skip["gate"],
                    "decision_confidence": 1.0,
                    "silence_threshold": preferences.values["silence_min_confidence"],
                    "judge": judge.document() if judge is not None else None,
                    "silence_feedback": {"confident_skip": False},
                    "silence_reason": None,
                    "presentation_settings": job.presentation_settings,
                    "segmentation_settings": job.segmentation_settings,
                    "voice_language": job.voice_policy.language if job.voice_policy is not None else "zh",
                    "expression_style": job.expression_style,
                    "presentation_reason": pre_skip.get("presentation_reason"),
                }

                def _commit_pre_skip_sync():
                    with self.runtime.transaction() as connection:
                        run.validate()
                        payload_hash = self._seal_parts(document, None, (), generated=None, reaction=None)
                        if run.validate().effect != "unknown":
                            run.begin_effect()
                        parameters = [job.request_hash, payload_hash]
                        require(self.operations.reserve(operation, parameter_hash=digest(parameters), observed_at=self.tasks.now()))
                        connection.execute("INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (contact_id, run.task.task_id, job.context.key, encode(document), "", payload_hash,
                             operation.operation_id, stamp(self.tasks.now())))
                        self._release_open_loop_in_tx(connection, job.automatic_origin)
                        require(self.operations.transition(operation.operation_id, expected_state=OperationState.ACCEPTED,
                            next_state=OperationState.COMPLETED, observed_at=self.tasks.now()))
                        run.record_operation(operation.operation_id)

                await asyncio.to_thread(_commit_pre_skip_sync)
                committed = True
                self.notify()
                return TaskResult("succeeded", effect="committed", result_ref="contact-skipped:" + contact_id,
                                  operation_id=operation.operation_id, receipt_ref=operation.operation_id)

            def _prepare_generate_materials_sync():
                prepared_job = job
                with self.runtime.read_snapshot():
                    try:
                        rx_avail = self._reaction_available(job.context, contact_id,
                            diagnostic=job.diagnostic_image_intent is not None)
                    except Exception:
                        rx_avail = False
                    if job.diagnostic_image_intent is not None and not rx_avail:
                        raise TaskError("proactive_diagnostic_image_unavailable",
                                        "the authorized reaction image path is disabled or paused for this contact")
                    if outfit_event is not None or job.diagnostic_generated_image:
                        rx_avail = False
                    img_preflight = None
                    gen_img_avail = False
                    if outfit_event is None and (not job.administrator_test or job.diagnostic_generated_image):
                        try:
                            if not self.delivery.sender.supports_images:
                                raise TaskError("proactive_image_route_unavailable", "the active delivery route does not support images")
                            self.images.check(
                                job.context, at, job.request_hash,
                                diagnostic=job.diagnostic_generated_image,
                                thought_text=job.intent.thought.summary,
                                purpose=job.intent.purpose,
                            )
                            gen_img_avail = True
                        except TaskError as error:
                            if job.diagnostic_generated_image:
                                raise
                            img_preflight = {"state": "skipped", "code": error.code}
                    try:
                        v_avail = self._voice_available(
                            job.context, preferences, at,
                            always_voice=bool(getattr(job, "voice_reply_always", False)),
                            voice_policy=getattr(job, "voice_policy", None),
                        )
                        p_avail = self._poke_available(job.context, preferences, at)
                    except Exception:
                        v_avail = p_avail = False
                    reply_dedup_enabled = (preferences.dedup_applies(job.intent.purpose, source_origin)
                                           and preferences.values["dedup_last_message_enabled"])
                    reply_window = preferences.values["dedup_last_message_window_minutes"]
                    last_reply = (self.history.latest_reply(job.context, at,
                        within_minutes=reply_window, action=GROUP)
                        if not job.administrator_test and self.history is not None
                        and reply_dedup_enabled else None)
                    if last_reply is not None:
                        prepared_job = replace(job, last_reply=last_reply["reference"])
                    history = self.history.read(job.history, job.context, at, action=GROUP,
                                                round_metadata=True) if job.history is not None else ()
                    cadence_history = history
                    # Separate history budgets so bot proactive monologue NEVER crowds out
                    # real private dialogue: reserve up to ``generation_history_limit``
                    # (default 8, >= 6-8 real turns) for ``recent_private_dialogue`` first,
                    # and cap bot proactive history independently at ``PROACTIVE_SELF_HISTORY_CAP`` (4).
                    dialogue, dialogue_snapshot = (), None
                    if not job.administrator_test and self.history is not None:
                        history_limit = int(preferences.values["generation_history_limit"])
                        history_char_cap = int(preferences.values["history_max_chars"])
                        proactive_laya_resolver = getattr(self, "laya_decision_resolver", None)
                        if callable(proactive_laya_resolver):
                            try:
                                laya_svc = proactive_laya_resolver(job.context)
                                laya_ctx_fn = getattr(laya_svc, "context_limits", None)
                                laya_limits = laya_ctx_fn() if callable(laya_ctx_fn) else None
                                if isinstance(laya_limits, dict):
                                    proactive_msgs = int(laya_limits.get("proactive_messages") or 0)
                                    if proactive_msgs > history_limit:
                                        history_limit = proactive_msgs
                            except Exception:
                                pass
                        bg_round_cap = min(PROACTIVE_SELF_HISTORY_CAP, history_limit)
                        dialogue_snapshot = self.history.conversation.capture(job.context, at,
                            limit=history_limit,
                            max_chars=history_char_cap,
                            exclude_reply_part_id=(last_reply["reference"].get("part_id", last_reply["reference"].get("observation_id"))
                                                   if last_reply is not None else None))
                        dialogue = self.history.conversation.read(dialogue_snapshot, job.context, at,
                                                                  round_metadata=True)
                        dialogue_groups = sorted(
                            history_round_groups(dialogue),
                            key=lambda group: group["latest_at"],
                            reverse=True,
                        )
                        bg_groups = sorted(
                            history_round_groups(history),
                            key=lambda group: group["latest_at"],
                            reverse=True,
                        )
                        # Always anchor the newest real user turn first.
                        anchor = next((group for group in dialogue_groups
                                       if any(dialogue[index].get("role") == "user" for index in group["indices"])), None)
                        if anchor is not None:
                            dialogue_groups = [anchor, *(group for group in dialogue_groups if group is not anchor)]
                        selected = {"dialogue": set(), "background": set()}
                        used_chars = 0
                        dialogue_rounds_used = 0
                        bg_char_reserve = min(history_char_cap // 3, sum(g["size"] for g in bg_groups[:bg_round_cap])) if bg_groups and bg_round_cap > 0 else 0
                        dialogue_char_cap = max(history_char_cap - bg_char_reserve, history_char_cap // 2)
                        for group in dialogue_groups:
                            if dialogue_rounds_used >= history_limit:
                                break
                            if used_chars + group["size"] > dialogue_char_cap and dialogue_rounds_used > 0:
                                continue
                            if used_chars + group["size"] > history_char_cap:
                                continue
                            selected["dialogue"].update(group["indices"])
                            used_chars += group["size"]
                            dialogue_rounds_used += 1
                        bg_rounds_used = 0
                        for group in bg_groups:
                            if bg_rounds_used >= bg_round_cap:
                                break
                            if used_chars + group["size"] > history_char_cap:
                                continue
                            selected["background"].update(group["indices"])
                            used_chars += group["size"]
                            bg_rounds_used += 1
                        dialogue = tuple(item for index, item in enumerate(dialogue)
                                         if index in selected["dialogue"])
                        dialogue_snapshot["references"] = [ref for index, ref in enumerate(dialogue_snapshot["references"])
                                                            if index in selected["dialogue"]]
                        if job.history is not None:
                            history = tuple(item for index, item in enumerate(history)
                                            if index in selected["background"])
                            history_snapshot = {**job.history, "references": [ref for index, ref in enumerate(job.history["references"])
                                                               if index in selected["background"]]}
                        else:
                            history_snapshot = None
                        prepared_job = replace(prepared_job, history=history_snapshot, dialogue_history=dialogue_snapshot)
                    calendars = self._annual_calendars(job.context)
                    return (rx_avail, img_preflight, gen_img_avail, v_avail, p_avail,
                            last_reply, history, cadence_history, dialogue, calendars, prepared_job)

            (reactions_available, image_preflight, generated_images_available,
             voice_available, poke_available, last_reply, history, cadence_history,
             dialogue, annual_calendars, job) = await asyncio.to_thread(_prepare_generate_materials_sync)
            self._pending[run.task.task_id] = job
            presentation = text_policy(job.presentation_settings or {})
            segmentation = _segmentation_policy(job.segmentation_settings)
            local_fields = local_time_fields(at, preferences.values["quiet_timezone"], annual_calendars)
            memory_materials = () if job.administrator_test else await self._all_memory_materials(
                job.context, records,
                session_key="memory-contact-" + digest(job.request_hash),
                deadline_at=job.deadline_at,
                local_fields=local_fields,
                purpose=job.intent.purpose,
                thought_summary=job.intent.thought.summary,
                dialogue=dialogue,
            )

            def _prepare_post_memory_generate_sync():
                with self.runtime.read_snapshot():
                    expr_mats = self._expression_materials(job, contact_id)
                    rhythm_snap = (None if job.administrator_test else
                                   self.budget.rhythm_snapshot(job.context, preferences, at))
                    s_mode, s_intensity = self._proactive_state_injection_options(job.context)
                    raw_state = None if job.administrator_test else self._role_state_summary(job.context, at)
                    r_energy = raw_state.get("energy") if isinstance(raw_state, dict) else None
                    r_state = (None if job.administrator_test else role_state_for_prompt(
                        raw_state, job.intent.purpose,
                        injection_mode=s_mode, intensity=s_intensity))
                    rec_life = (None if job.administrator_test
                                or (source_origin and any(k in source_origin for k in ("activity_event", "journal_event")))
                                else self._recent_life_summary(job.context, at))
                    inv_sched = (self._invitation_schedule(job.context, at, preferences.values["quiet_timezone"])
                                 if job.intent.purpose == "invitation" and not job.administrator_test else None)
                    daily_sched = (
                        self._daily_schedule_context(job.context, at, preferences.values["quiet_timezone"])
                        if job.intent.purpose in self._DAILY_SCHEDULE_PURPOSES and not job.administrator_test
                        else None
                    )
                    linked_act = None if job.administrator_test else self._linked_activity_timing(
                        job.context, at, preferences=preferences,
                    )
                    return expr_mats, rhythm_snap, r_state, r_energy, rec_life, inv_sched, daily_sched, linked_act

            (expression_materials, rhythm_snapshot, role_state, role_energy,
             recent_life, invitation_schedule, daily_schedule, linked_activity) = await asyncio.to_thread(_prepare_post_memory_generate_sync)
            local_fields = local_time_fields(
                preferences.observed_at,
                preferences.values["quiet_timezone"],
                annual_calendars,
            )
            is_official_alert = (
                source_origin is not None and "official_alert_event" in source_origin
                or any(record.reference.owner == OFFICIAL_ALERT_SOURCE_OWNER for record in records)
            )
            expression_style = str(
                preferences.values.get("proactive_expression_style") or DEFAULT_EXPRESSION_STYLE
            )
            casual_cadence = expression_style == DEFAULT_EXPRESSION_STYLE
            cadence_engine = str(
                preferences.values.get("proactive_cadence_engine") or DEFAULT_CADENCE_ENGINE
            )
            cadence_telemetry = None
            cadence_payload = None
            selected_posture = None
            posture_source = "rules_only"
            laya_service = None
            decision_provider = None

            async def _cadence_llm_caller(*, stage, instruction, payload, max_output_tokens=256):
                return await self._call_routed_cadence_llm(
                    job,
                    stage=stage,
                    instruction=instruction,
                    payload=payload,
                    at=at,
                    max_output_tokens=max_output_tokens,
                )

            if not job.administrator_test:
                interaction_info = job.interaction if isinstance(job.interaction, dict) else {}
                unanswered_count = int(
                    interaction_info.get(
                        "unanswered_rounds_since_last_input",
                        interaction_info.get("contacts_since_last_input") or 0,
                    )
                )
                afterglow_turn = is_unanswered_afterglow(source_origin)
                stage_val = afterglow_stage_of(source_origin)
                idle_mins = None
                last_input_dt = self._parse_utc_iso(interaction_info.get("last_input_at"))
                if isinstance(linked_activity, Mapping):
                    linked_input_dt = self._parse_utc_iso(linked_activity.get("latest_input_at"))
                    if linked_input_dt is not None and (last_input_dt is None or linked_input_dt > last_input_dt):
                        last_input_dt = linked_input_dt
                if last_input_dt is not None:
                    idle_mins = max(0.0, (normalize_utc(at, field="cadence clock") - last_input_dt).total_seconds() / 60.0)
                cadence_timing = _recent_timing(
                    dialogue,
                    history,
                    last_reply,
                    at,
                    timezone_name=preferences.values["quiet_timezone"],
                    interaction=interaction_info,
                    linked_activity=linked_activity,
                )
                latest_dialogue_mins = (
                    cadence_timing.get("minutes_since_latest_dialogue")
                    if isinstance(cadence_timing, dict)
                    else None
                )
                cadence_telemetry = analyze_recent_cadence(
                    cadence_history,
                    purpose=job.intent.purpose,
                    official_alert=is_official_alert,
                    shorten_long_messages=casual_cadence,
                    role_energy=role_energy,
                    unanswered_streak=unanswered_count,
                    unanswered_afterglow=afterglow_turn,
                    afterglow_stage=stage_val,
                    idle_minutes=idle_mins,
                    minutes_since_latest_dialogue=latest_dialogue_mins,
                )
                if (
                    casual_cadence
                    and not is_official_alert
                    and cadence_engine == "auto_jev"
                    and (job.plan is None or job.plan["decision"] == "send")
                ):
                    laya_service = await asyncio.to_thread(self._resolve_cadence_laya_service, job.context)
                    decision_provider = self._resolve_cadence_decision_provider()
                if stage_val == 1:
                    selected_posture = "gentle_call"
                    posture_source = "afterglow_stage1"
                elif stage_val == 2:
                    selected_posture = "afterglow_rejoin"
                    posture_source = "afterglow_stage2"
                elif casual_cadence and not is_official_alert and (job.plan is None or job.plan["decision"] == "send"):
                    local_fields = local_time_fields(
                        preferences.observed_at,
                        preferences.values["quiet_timezone"],
                        annual_calendars,
                    )
                    posture_pick = await self.cadence_assistant.select_posture(
                        cadence_telemetry,
                        engine=cadence_engine,
                        purpose=job.intent.purpose,
                        thought=job.intent.thought.summary,
                        expression_style=expression_style,
                        local_period=local_fields.get("period", ""),
                        laya_service=laya_service,
                        decision_provider=decision_provider,
                        llm_caller=_cadence_llm_caller if cadence_engine == "llm" else None,
                    )
                    selected_posture = posture_pick.posture
                    posture_source = posture_pick.source
                if cadence_telemetry.sample_count > 0 or selected_posture is not None or cadence_telemetry.directives:
                    cadence_payload = cadence_telemetry.to_payload(posture=selected_posture)

            if (
                getattr(job, "soul_card", None) is None
                and not job.administrator_test
                and (job.plan is None or job.plan["decision"] == "send")
            ):
                compiled_card = await self.ensure_soul_card_compiled(job.context, job.role_instruction)
                if compiled_card is not None:
                    job = replace(job, soul_card=compiled_card)
            tz_policy = resolve_role_timezone_policy(
                self.runtime, job.context, user_timezone=preferences.values["quiet_timezone"])
            request = request_for(job, records, preferences, history,
                last_reply=last_reply, dialogue=dialogue,
                reactions_available=reactions_available,
                generated_images_available=generated_images_available,
                voice_available=voice_available, poke_available=poke_available,
                memory=memory_materials, expression=expression_materials,
                rhythm_snapshot=rhythm_snapshot, role_state=role_state, recent_life=recent_life,
                invitation_schedule=invitation_schedule, daily_schedule=daily_schedule,
                annual_calendars=annual_calendars, cadence=cadence_payload,
                prompt_overrides=prompt_overrides, role_timezone_policy=tz_policy,
                linked_activity=linked_activity)
            # Reactive continuation requires a completed planning brief (job.plan is not None);
            # when two-stage planning is unregistered or bypassed, fall back cleanly to legacy_json
            # with the full sealed request.context so trigger records and memory never starve.
            use_reactive_prose = (
                job.plan is not None
                and should_use_reactive_continuation(
                    compose_protocol=preferences.values.get("compose_protocol", DEFAULT_COMPOSE_PROTOCOL),
                    administrator_test=bool(job.administrator_test),
                    source_origin=source_origin,
                    records=records,
                )
            )
            reactive_prefix_source = None
            prose_voice_instructions = ""
            is_news_contact = (
                job.intent.purpose == "news"
                or (source_origin is not None and "news_event" in source_origin)
            )
            news_extra = news_presentation_instruction(segmentation) if is_news_contact else ""
            spill_signal, spill_extra = await asyncio.to_thread(
                self._emotional_spill_for_contact,
                job.context,
                purpose=job.intent.purpose,
                source_origin=source_origin,
                administrator_test=job.administrator_test,
                at=at,
            )
            ext_scene_extra = await asyncio.to_thread(
                self._external_scene_extra_for_contact,
                job.context,
                administrator_test=job.administrator_test,
            )
            effective_voice_for_moment = (
                voice_available
                and self._purpose_allows_voice(
                    job.intent.purpose,
                    administrator_test=bool(job.administrator_test),
                    is_official_alert=is_official_alert,
                    always_voice=bool(getattr(job, "voice_reply_always", False)),
                )
            )
            raw_plan_media = (job.plan or {}).get("media_plan") if isinstance(job.plan, dict) else None
            plan_wants_voice = bool(
                effective_voice_for_moment
                and isinstance(raw_plan_media, Mapping)
                and raw_plan_media.get("voice") is True
            )
            effective_always_voice = bool(effective_voice_for_moment and job.voice_reply_always)
            if use_reactive_prose and job.plan["decision"] == "send":
                reactive_prefix_eligible = self._cache_sharing_eligible(
                    preferences,
                    purpose=job.intent.purpose,
                    administrator_test=bool(job.administrator_test),
                    is_official_alert=is_official_alert,
                )

                def _load_reactive_prefix_sync():
                    snap = (
                        self.reactive_prefix_store.get(
                            job.context,
                            role_instruction=job.role_instruction,
                            at=at,
                            timezone_name=preferences.values["quiet_timezone"],
                        )
                        if (reactive_prefix_eligible and self.reactive_prefix_store is not None)
                        else None
                    )
                    prof_block = ""
                    role_ref = getattr(self.gateway, "role_reference", None)
                    prof_fn = getattr(role_ref, "profile_block", None)
                    if callable(prof_fn):
                        prof_block = prof_fn(job.context, at)
                    return snap, prof_block

                reactive_snap, role_profile_block = await asyncio.to_thread(_load_reactive_prefix_sync)
                resolved_prefix = ReactiveContinuationBuilder.resolve_prefix(
                    snapshot=reactive_snap,
                    role_instruction=job.role_instruction,
                    role_profile_block=role_profile_block,
                    dialogue=dialogue,
                    history=history,
                    last_reply=last_reply,
                )
                reactive_prefix_source = resolved_prefix.source
                moment_timing = _recent_timing(
                    dialogue, history, last_reply, at,
                    timezone_name=preferences.values["quiet_timezone"],
                    interaction=interaction_info,
                    linked_activity=linked_activity,
                )
                moment_gap_mins = (
                    moment_timing.get("minutes_since_latest_dialogue")
                    if isinstance(moment_timing, dict)
                    else None
                )
                role_local_time = ""
                role_period = ""
                if tz_policy is not None and getattr(tz_policy, "is_cross_timezone", False):
                    role_loc = local_time_fields(at, tz_policy.effective_role_timezone, annual_calendars)
                    role_local_time = role_loc.get("local_time", "")
                    role_period = role_loc.get("period", "")
                plan_facts = tuple((job.plan or {}).get("facts") or ())
                if not plan_facts and records:
                    plan_facts = self._concise_record_evidence_facts(records)
                moment_spill_hint = (
                    spill_signal.owner_chat_hint
                    if (spill_signal is not None and spill_signal.active and spill_signal.owner_chat_hint)
                    else ""
                )
                moment_ext_scene_hint = self._compact_external_scene_hint(ext_scene_extra)
                moment_news_hint = (
                    ("新闻聊亮点与感受，出处追问再给，"
                     + ("亮点与感想可分泡" if segmentation.enabled and segmentation.llm_controlled else "单条紧凑发"))
                    if is_news_contact
                    else ""
                )
                moment_arc_hint = ""
                if history:
                    arc_cutoff_utc = at.astimezone(timezone.utc) - timedelta(minutes=90)
                    # A user reply after the own message closes that thread: never pull the
                    # model back to a superseded topic.
                    arc_input_raw = (job.interaction or {}).get("last_input_at") if isinstance(job.interaction, Mapping) else None
                    arc_input_dt = self._parse_utc_iso(arc_input_raw) if isinstance(arc_input_raw, str) else None
                    if arc_input_dt is not None and arc_input_dt > arc_cutoff_utc:
                        arc_cutoff_utc = arc_input_dt
                    for item in reversed(history):
                        if not isinstance(item, Mapping) or item.get("owner") != GROUP:
                            continue
                        raw_del = item.get("delivered_at")
                        del_dt = self._parse_utc_iso(raw_del) if isinstance(raw_del, str) else None
                        text_snip = str(item.get("text") or "").strip()
                        if del_dt is not None and del_dt > arc_cutoff_utc and text_snip:
                            moment_arc_hint = text_snip[:48]
                            break
                moment_tail = ReactiveContinuationBuilder.build_proactive_moment_tail(
                    local_weekday=local_fields.get("weekday", ""),
                    local_time=local_fields.get("local_time", ""),
                    minutes_since_latest_dialogue=moment_gap_mins,
                    crossed_overnight=bool(
                        isinstance(moment_timing, dict) and moment_timing.get("crossed_overnight")
                    ),
                    crossed_local_day=bool(
                        isinstance(moment_timing, dict) and moment_timing.get("crossed_local_day")
                    ),
                    dialogue_gap_band=str(
                        moment_timing.get("dialogue_gap_band") or ""
                    ) if isinstance(moment_timing, dict) else "",
                    role_local_time=role_local_time,
                    role_period=role_period,
                    angle=str((job.plan or {}).get("angle") or ""),
                    thought_summary=job.intent.thought.summary,
                    role_state=role_state,
                    facts=plan_facts,
                    avoid=tuple((job.plan or {}).get("avoid") or ()),
                    posture=selected_posture,
                    body_chars_limit=int(proactive_rhythm.body_chars(preferences) or 0),
                    voice_available=effective_voice_for_moment,
                    always_voice=bool(effective_always_voice or plan_wants_voice),
                    voice_language=getattr(job.voice_policy, "language", "zh") if job.voice_policy else "zh",
                    allow_split=bool(segmentation.enabled and segmentation.llm_controlled),
                    afterglow=is_unanswered_afterglow(source_origin),
                    arc_hint=moment_arc_hint,
                    emotional_spill_hint=moment_spill_hint,
                    external_scene_hint=moment_ext_scene_hint,
                    news_hint=moment_news_hint,
                )
                request = ReactiveContinuationBuilder.build_speak_request(
                    request,
                    prefix=resolved_prefix,
                    moment_tail=moment_tail,
                )
                fits, detail = self._contact_request_fits(run, request)
                if not fits:
                    if detail["limit_code"] == "host_model_limit_output":
                        self._contact_profile_failure(run, detail)
                    compact_prefix = replace(
                        resolved_prefix,
                        history_turns=resolved_prefix.history_turns[-6:],
                        tool_definitions=(),
                    )
                    request = ReactiveContinuationBuilder.build_speak_request(
                        request,
                        prefix=compact_prefix,
                        moment_tail=moment_tail,
                    )
                    fits, detail = self._contact_request_fits(run, request)
                    if not fits:
                        if detail["limit_code"] == "host_model_limit_output":
                            self._contact_profile_failure(run, detail)
                        minimal_prefix = ReactiveContinuationBuilder.resolve_prefix(
                            snapshot=None,
                            role_instruction=job.role_instruction,
                            role_profile_block="",
                            dialogue=(),
                            history=(),
                            last_reply=None,
                        )
                        minimal_prefix = replace(minimal_prefix, begin_dialogs=(), history_turns=())
                        request = ReactiveContinuationBuilder.build_speak_request(
                            request,
                            prefix=minimal_prefix,
                            moment_tail=moment_tail,
                        )
                        fits, detail = self._contact_request_fits(run, request)
                        if not fits:
                            self._contact_profile_failure(run, detail)
            else:
                _, role_expr_suffix = split_proactive_role_instruction(job.role_instruction)
                compact_role_expr_suffix = _compact_role_expression_suffix(role_expr_suffix)
                stable_extra = "\n".join(text for text in (
                    proactive_segmentation_instruction(segmentation),
                    proactive_presentation_instruction(presentation, role_expression_suffix=compact_role_expr_suffix),
                ) if text)
                variable_extra = "\n".join(text for text in (news_extra, spill_extra, ext_scene_extra) if text)
                if stable_extra or variable_extra:
                    extra_guidance = "\n".join(part for part in (stable_extra, variable_extra) if part)
                    request = replace(request, user_instruction=(
                        (request.user_instruction + "\n" + extra_guidance).strip()))
                if job.plan is not None and job.plan["decision"] == "send":
                    request = write_request_for(request, job, records, preferences,
                        reactions_available=reactions_available, voice_available=voice_available,
                        generated_images_available=generated_images_available,
                        poke_available=poke_available, extra_instruction=stable_extra,
                        variable_extra_instruction=variable_extra, prompt_overrides=prompt_overrides)
                shared_prefix, shared_examples = (
                    await self._foreground_prefix_bundle_for_async(job.context, role_instruction=job.role_instruction)
                    if (job.plan is None or job.plan["decision"] == "send")
                    and self._cache_sharing_eligible(
                        preferences,
                        purpose=job.intent.purpose,
                        administrator_test=bool(job.administrator_test),
                        is_official_alert=is_official_alert,
                    )
                    else (None, ())
                )
                if shared_prefix:
                    cache_turns = int(
                        preferences.values.get(
                            "cache_sharing_history_turns", DEFAULT_CACHE_SHARING_HISTORY_TURNS,
                        )
                    )
                    multi_turns = extract_multi_turn_history(
                        dialogue,
                        history,
                        last_reply=last_reply,
                        max_turns=cache_turns,
                        timezone_name=preferences.values["quiet_timezone"],
                    )
                    request = apply_cache_sharing(
                        request,
                        shared_system_prefix=shared_prefix,
                        multi_turn_history=multi_turns,
                        persona_examples=shared_examples,
                    )
                fits, detail = self._contact_request_fits(run, request) if (
                    job.plan is None or job.plan["decision"] == "send") else (True, None)
                if not fits:
                    if detail["limit_code"] == "host_model_limit_output":
                        self._contact_profile_failure(run, detail)
                    # Optional memory and history are the first things a smaller
                    # context model must lose; the current event, source evidence
                    # and the role instruction remain authoritative.
                    compact = request_for(job, records, preferences, (),
                        last_reply=None, dialogue=(),
                        reactions_available=reactions_available,
                        generated_images_available=generated_images_available,
                        voice_available=voice_available, poke_available=poke_available,
                        memory=(), expression=(), rhythm_snapshot=None,
                        role_state=None, recent_life=None, invitation_schedule=invitation_schedule,
                        prompt_overrides=prompt_overrides, role_timezone_policy=tz_policy,
                        linked_activity=linked_activity)
                    if stable_extra or variable_extra:
                        extra_guidance = "\n".join(part for part in (stable_extra, variable_extra) if part)
                        compact = replace(compact, user_instruction=(
                            (compact.user_instruction + "\n" + extra_guidance).strip()))
                    if job.plan is not None:
                        compact = write_request_for(compact, job, records, preferences,
                            reactions_available=reactions_available, voice_available=voice_available,
                            generated_images_available=generated_images_available,
                            poke_available=poke_available, extra_instruction=stable_extra,
                            variable_extra_instruction=variable_extra, prompt_overrides=prompt_overrides)
                    compact_candidate = (
                        apply_cache_sharing(
                            compact,
                            shared_system_prefix=shared_prefix,
                            persona_examples=shared_examples,
                        )
                        if shared_prefix
                        else compact
                    )
                    fits, detail = self._contact_request_fits(run, compact_candidate)
                    if not fits and shared_prefix:
                        compact_candidate = compact
                        fits, detail = self._contact_request_fits(run, compact_candidate)
                    if not fits:
                        self._contact_profile_failure(run, detail)
                    logger.warning("[CompanionV2] 主动联系上下文超过模型档案，已省略可选记忆/历史 task=%s",
                                   run.task.task_id)
                    request = compact_candidate
            if job.plan is not None and job.plan["decision"] == "skip":
                completion = ModelCompletion(job.plan_call_id, None, job.plan_usage_known)
                decision_data = {"decision": "skip", "text": "",
                    "decision_confidence": job.plan["decision_confidence"],
                    "skip_reason": job.plan["skip_reason"]}
            else:
                if self.expression_context is not None and not job.administrator_test:
                    try:
                        await asyncio.to_thread(
                            self.expression_context.stage_request, request, job.context,
                            batch_id=contact_id, at=at,
                        )
                    except Exception as error:
                        logger.warning("V2 proactive expression feedback staging failed: %s", type(error).__name__)
                try:
                    completion = await self.gateway.generate(run, request)
                except TaskError as error:
                    if (
                        job.automatic_origin is not None
                        and not job.administrator_test
                        and not explicit_reminder
                        and error.code in ("model_usage_unknown", "model_not_started")
                    ):
                        logger.warning(
                            "[CompanionV2] 主动联系模型暂不可用，优雅跳过本轮且不触发冷却惩罚 "
                            "task=%s purpose=%s code=%s details=%s",
                            run.task.task_id, job.intent.purpose, error.code,
                            getattr(error, "details", None) or {},
                        )
                        transient_outcome = await self._commit_transient_model_skip(
                            run, job, contact_id, preferences, at,
                            error_code=error.code,
                            error_details=dict(getattr(error, "details", None) or {}),
                        )
                        committed = True
                        return transient_outcome
                    raise
                if completion.draft is None:
                    raise TaskError("contact_output_invalid", "contact generation requires a final decision or body")
                if use_reactive_prose:
                    plan_conf = (
                        float(job.plan["decision_confidence"])
                        if isinstance(job.plan, dict) and job.plan.get("decision_confidence") is not None
                        else 0.85
                    )
                    effective_media_plan = raw_plan_media
                    if (
                        not effective_voice_for_moment
                        and isinstance(raw_plan_media, Mapping)
                        and raw_plan_media.get("voice")
                    ):
                        effective_media_plan = {**raw_plan_media, "voice": False}
                    decision_data, prose_voice_instructions = parse_proactive_prose_output(
                        completion.draft.text,
                        confidence=plan_conf,
                        media_plan=effective_media_plan,
                        voice_policy=getattr(job, "voice_policy", None),
                        always_voice=effective_always_voice,
                        voice_allowed=effective_voice_for_moment,
                    )
                else:
                    try:
                        decision_data = (
                            write_output(completion.draft.text, job.plan["decision_confidence"], tolerate_minor=True)
                            if job.plan is not None
                            else parse_contact_json_object(completion.draft.text, required_keys=("decision", "text"))
                        )
                    except json.JSONDecodeError as error:
                        # A model that answers prose instead of the sealed JSON contract
                        # degrades cleanly: nothing is sent for this opportunity and the
                        # reason is on the record.
                        logger.warning("V2 主动联系模型的回答不是合法 JSON，本轮按不发送处理 task=%s plan=%s "
                                       "raw_chars=%d error_pos=%s error=%s", run.task.task_id,
                                       job.plan is not None, len(completion.draft.text),
                                       getattr(error, "pos", None), error)
                        decision_data = {"decision": "skip", "text": "", "skip_reason": "other",
                                         "decision_confidence": 0.0}
                    except ValueError as error:
                        logger.warning("[CompanionV2] 主动联系输出契约校验失败 task=%s plan=%s raw_chars=%d detail=%s",
                                       run.task.task_id, job.plan is not None, len(completion.draft.text), error)
                        raise TaskError("contact_output_invalid", str(error)) from error
            alert_records = ([record for record in records if record.reference.owner == OFFICIAL_ALERT_SOURCE_OWNER]
                             if source_origin is not None and "official_alert_event" in source_origin else [])
            if source_origin is not None and "official_alert_event" in source_origin and len(alert_records) != 1:
                raise TaskError("contact_official_alert_invalid", "official alert attribution source is unavailable")
            alert_material = json.loads(alert_records[0].payload) if alert_records else None
            decision_data = coerce_contact_decision_data(decision_data, official_alert=alert_material)
            try:
                body, reaction_intent = contact_output(json.dumps(decision_data, ensure_ascii=False),
                                                        official_alert=alert_material,
                                                        tolerate_minor=True)
            except ValueError as error:
                raw_chars = len(completion.draft.text) if completion.draft is not None else 0
                logger.warning("[CompanionV2] 主动联系输出契约校验失败 task=%s plan=%s raw_chars=%d detail=%s",
                               run.task.task_id, job.plan is not None, raw_chars, error)
                raise TaskError("contact_output_invalid", str(error)) from error
            decision_data = normalize_contact_decision_data(decision_data)
            if body is not None and job.diagnostic_image_intent is not None:
                reaction_intent = job.diagnostic_image_intent
            if body is not None:
                body = strip_voice_markup(strip_internal_expression_protocol(body))
            model_skip_reason = decision_data.get("skip_reason") if decision_data["decision"] == "skip" else None
            raw_confidence = decision_data.get("decision_confidence")
            decision_confidence = 1.0 if raw_confidence is None else float(raw_confidence)
            confidence_skip = body is not None and decision_confidence < preferences.values["silence_min_confidence"]
            if confidence_skip:
                body, reaction_intent = None, None
            await asyncio.to_thread(run.validate)
            style_review_on = (
                await asyncio.to_thread(lambda: expression_settings(self.runtime, job.context).style_review_enabled)
                if (body is not None and not job.administrator_test and job.expression_style is not None
                    and job.expression_style.get("style_review_enabled", False) and self.expression_review is not None)
                else False
            )
            review_eligible = bool(style_review_on)
            presentation_reason = None
            statements = ()
            if body is not None:
                body, leaked = presentation.framework_guard(body)
                if not leaked:
                    statements = (body,) if alert_material else observed_statements(completion.draft)
                    body = presentation.replace_text(body, statements=statements)
                else:
                    presentation_reason = "framework_guard"
                if not body.strip():
                    body, reaction_intent = None, None
                    presentation_reason = "presentation_empty"
            if body is not None and source_origin is not None and "official_alert_event" in source_origin:
                attributions = alert_material["attributions"]
                if (type(attributions) is not list or not attributions
                        or any(type(item) is not str or not item for item in attributions)):
                    raise TaskError("contact_official_alert_invalid", "official alert attribution is unavailable")
                suffix = attribution_suffix(attributions, alert_material.get("provider") or "qweather")
            else:
                suffix = ""
            provenance = None
            if body is not None and source_origin is not None and "news_event" in source_origin:
                news_records = [record for record in records if record.reference.owner == NEWS_SOURCE_OWNER]
                if len(news_records) != 1:
                    raise TaskError("contact_news_unavailable", "news attribution source is unavailable")
                try:
                    provenance = news_provenance(json.loads(news_records[0].payload))
                except (TypeError, ValueError, KeyError) as error:
                    raise TaskError("contact_news_unavailable", "news attribution is incomplete") from error
            segments = ()
            body_without_suffix = body
            if body is not None:
                segments = segmentation.parts(body)
                segments = tuple(
                    trim_blank_edges(part)
                    for part in presentation.clean_parts(segments, statements=statements)
                )
                segments = tuple(part for part in segments if part.strip())
                if not segments:
                    body, reaction_intent = None, None
                    presentation_reason = "presentation_empty"
                else:
                    body_without_suffix = "".join(segments)
                    if suffix:
                        segments = (*segments[:-1], segments[-1] + suffix)
                    body = "".join(segments)
            if body is not None and presentation.forbidden_word_guard(
                    body, scope_kind=job.context.scope.kind.value) is not None:
                body, reaction_intent = None, None
                segments = ()
                presentation_reason = "forbidden_word"
            dangling_reason = None
            if body is not None and self._dangling_after_own_reply(job, segments):
                body, reaction_intent = None, None
                segments = ()
                dangling_reason = "continuation_after_silence"
            dedup_reason = None
            if body is not None:
                matched_dedup = await asyncio.to_thread(
                    self._duplicate_reason,
                    job.context, body, preferences, self.tasks.now(),
                    purpose=job.intent.purpose, origin=source_origin,
                    administrator_test=job.administrator_test,
                )
                if matched_dedup is not None:
                    body, reaction_intent = None, None
                    segments = ()
                    dedup_reason = matched_dedup
            cadence_flavor_verdict = "skipped"
            cadence_polished = False
            cadence_polish_source = "rules_only"
            if (body is not None and casual_cadence and not job.administrator_test and alert_material is None
                    and cadence_telemetry is not None and cadence_engine != "rules_only"):
                polish_result = await self.cadence_assistant.screen_and_polish_draft(
                    body_without_suffix,
                    cadence_telemetry,
                    engine=cadence_engine,
                    purpose=job.intent.purpose,
                    posture=selected_posture,
                    protected_statements=statements,
                    laya_service=laya_service,
                    decision_provider=decision_provider,
                    llm_caller=_cadence_llm_caller,
                )
                cadence_flavor_verdict = polish_result.verdict
                cadence_polish_source = polish_result.source
                await asyncio.to_thread(run.validate)
                if polish_result.polished and polish_result.text != body_without_suffix:
                    cleaned_polished = strip_voice_markup(strip_internal_expression_protocol(polish_result.text))
                    finalized = self._finalize_reviewed_body(
                        cleaned_polished,
                        presentation=presentation,
                        segmentation=segmentation,
                        statements=statements,
                        suffix=suffix,
                        scope_kind=job.context.scope.kind.value,
                    )
                    if finalized is not None:
                        cand_body, cand_segments = finalized
                        cand_dangling = self._dangling_after_own_reply(job, cand_segments)
                        cand_dedup = await asyncio.to_thread(
                            self._duplicate_reason,
                            job.context, cand_body, preferences, self.tasks.now(),
                            purpose=job.intent.purpose, origin=source_origin,
                            administrator_test=job.administrator_test,
                        )
                        if not cand_dangling and cand_dedup is None:
                            body, segments = cand_body, cand_segments
                            body_without_suffix = (
                                body[:-len(suffix)] if suffix and body.endswith(suffix) else body
                            )
                            cadence_polished = True
            judge, judge_task = None, None
            if body is not None:
                compose_self_check = extract_proactive_self_check(decision_data)
                judge, judge_task = self._judge_plan(
                    job, body, preferences, self.tasks.now(), memory_materials=memory_materials,
                    self_check=compose_self_check,
                )
                if judge is not None and not judge.allowed and not judge.pending:
                    body, reaction_intent = None, None
                    segments = ()
                    presentation_reason = "persona_judge"
            deferred_expression_review = None
            if body is not None and review_eligible:
                review_rules = [item.payload for item in request.context.materials
                                if item.purpose == "expression_style_rule"]
                if review_rules:
                    protected = (body_without_suffix,) if alert_material is not None else statements
                    if judge_task is not None:
                        # Defer wording review until persona_judge approves this draft,
                        # avoiding wasted LLM polish calls on rejected contacts.
                        deferred_expression_review = {
                            "rules": review_rules,
                            "protected_statements": list(protected),
                            "alert_suffix": suffix,
                        }
                    else:
                        reviewed = await self.expression_review.review(
                            run, request, replace(completion.draft, text=body_without_suffix),
                            protected_statements=protected)
                        reviewed = strip_voice_markup(strip_internal_expression_protocol(reviewed))
                        run.validate()
                        if reviewed != body_without_suffix:
                            finalized = self._finalize_reviewed_body(
                                reviewed, presentation=presentation, segmentation=segmentation,
                                statements=protected if alert_material is not None else statements,
                                suffix=suffix, scope_kind=job.context.scope.kind.value)
                            if finalized is not None:
                                body, segments = finalized
                                if self._dangling_after_own_reply(job, segments):
                                    body, reaction_intent = None, None
                                    segments = ()
                                    dangling_reason = "continuation_after_silence"
            skip_reason = None
            if body is None:
                if dangling_reason:
                    skip_reason = dangling_reason
                elif dedup_reason:
                    skip_reason = "duplicate"
                elif confidence_skip:
                    skip_reason = "low_confidence"
                elif presentation_reason == "persona_judge":
                    skip_reason = (
                        "duplicate"
                        if judge is not None and judge.decision == "send" and judge.category == "duplicate"
                        else "persona_review"
                    )
                elif presentation_reason:
                    skip_reason = presentation_reason
                elif decision_data["decision"] == "skip":
                    skip_reason = "model_decision"
                elif alert_material is not None:
                    skip_reason = "source_coverage"
                else:
                    skip_reason = "no_sendable_content"
            offered = None
            deferred_reaction_intent = None
            # An image offer publishes original bytes, so it is never chosen before a
            # pending judgement: the judged payload stays body-only until it is allowed,
            # and the chosen reaction_intent is resolved once the judge approves it.
            generated = pending_image_prompt = pending_image_subject_mode = None
            generation = image_preflight
            visual_worthy = (
                decision_data.get("visual_worthy")
                if type(decision_data.get("visual_worthy")) is bool
                else decision_data.get("visual_scene_worthy")
            )
            visual_scene_worthy = visual_worthy
            image_subject_mode = decision_data.get("image_subject_mode")
            voice_worthy = decision_data.get("voice_worthy")
            image_prompt = DIAGNOSTIC_PROMPT if job.diagnostic_generated_image else decision_data.get("image_prompt")
            if body is not None and outfit_event is not None and judge_task is None:
                generated = await self._outfit_attachment(job.context, outfit_event)
            elif (body is not None and generated_images_available and not job.diagnostic_generated_image
                    and visual_worthy is False):
                generation = {"state": "skipped", "code": "proactive_image_not_visual_worthy"}
            elif (body is not None and generated_images_available and isinstance(image_prompt, str)
                    and 1 <= len(image_prompt.strip()) <= 1500):
                reaction_intent = None
                if judge_task is not None:
                    pending_image_prompt = image_prompt.strip()
                    if isinstance(image_subject_mode, str):
                        pending_image_subject_mode = image_subject_mode
                else:
                    generation, generated = await self.images.generate(
                        run, contact_id, image_prompt.strip(),
                        job.request_hash,
                        subject_mode=image_subject_mode,
                        diagnostic=job.diagnostic_generated_image,
                        thought_text=job.intent.thought.summary,
                        body_text=body,
                        purpose=job.intent.purpose,
                        visual_worthy=visual_worthy,
                    )
                    if job.diagnostic_generated_image and generated is None:
                        body, segments, skip_reason = None, (), generation["code"]
            elif body is not None and generated_images_available:
                generation = {"state": "skipped", "code": "proactive_image_no_prompt"}
            if body is not None and reaction_intent and reactions_available:
                if judge_task is not None:
                    deferred_reaction_intent = reaction_intent
                else:
                    try:
                        if self._reaction_available(job.context, contact_id,
                                diagnostic=job.diagnostic_image_intent is not None):
                            offered = await self.semantics.reactions.select_for_contact(
                                job.context,
                                reaction_intent,
                                reply_text=body,
                                diagnostic=job.diagnostic_image_intent is not None,
                            )
                    except (TaskError, ValueError, OSError):
                        offered = None
            if body is not None and job.diagnostic_image_intent is not None and offered is None and deferred_reaction_intent is None:
                raise TaskError("proactive_diagnostic_image_unavailable",
                                "no authorized reaction image matched the diagnostic intent")
            run.validate()
            operation = OperationRef("save-" + contact_id, GROUP, job.context.scope, VersionRef(contact_id, 1), contact_id)
            document = {"decision": "skip" if body is None else
                            "judge_pending" if judge_task is not None else "send",
                "purpose": job.intent.purpose, "preference_token": job.preference_token,
                "sources": job.intent.thought.evidence.sources, "source_hashes": job.source_hashes,
                "administrator_test": job.administrator_test,
                "diagnostic_allow_linked_accounts": job.diagnostic_allow_linked_accounts,
                "diagnostic_image": job.diagnostic_image_intent is not None,
                "diagnostic_generated_image": job.diagnostic_generated_image,
                "opened_at": job.intent.thought.opportunity.opened_at,
                "input_checked_at": job.intent.thought.evidence.captured_at,
                "expires_at": job.deadline_at or job.intent.thought.opportunity.expires_at,
                "thought_id": job.intent.thought.thought_id, "feasible_count": job.feasible_count,
                "thought_summary": job.intent.thought.summary,
                "weight_used": job.weight_used, "call_id": completion.call_id,
                "generation_mode": "two_stage" if job.plan is not None else "single",
                "plan_task_id": run.task.task_id + "-plan" if job.plan is not None else None,
                "plan_call_id": job.plan_call_id,
                "plan": job.plan,
                "history": job.history, "interaction": job.interaction, "automatic_origin": job.automatic_origin,
                "dialogue_history": job.dialogue_history,
                "diagnostic_origin": job.diagnostic_origin,
                "diagnostic_role_instruction": (job.role_instruction if job.diagnostic_origin is not None
                    and (job.diagnostic_origin.get("_diagnostic") or {}).get("source_mode") == "no_conversation"
                    else None),
                "last_reply": job.last_reply, "dedup_reason": dedup_reason,
                "skip_reason": skip_reason, "model_skip_reason": model_skip_reason,
                "decision_confidence": decision_confidence,
                "silence_threshold": preferences.values["silence_min_confidence"],
                "judge": judge.document() if judge is not None else None,
                "silence_feedback": {"confident_skip": decision_data["decision"] == "skip"
                    and decision_confidence >= preferences.values["silence_min_confidence"]},
                "silence_reason": "below_confidence_threshold" if confidence_skip else None,
                "presentation_settings": job.presentation_settings,
                "segmentation_settings": job.segmentation_settings,
                "voice_language": job.voice_policy.language if job.voice_policy is not None else "zh",
                "expression_style": job.expression_style,
                "presentation_reason": presentation_reason}
            if cadence_telemetry is not None:
                document["cadence"] = {
                    "engine": cadence_engine,
                    "style": expression_style,
                    "posture": selected_posture,
                    "posture_source": posture_source,
                    "flavor_verdict": cadence_flavor_verdict,
                    "polish_source": cadence_polish_source,
                    "polished": cadence_polished,
                    "forbid_question_ending": cadence_telemetry.forbid_question_ending,
                    "forbid_gang_opener": cadence_telemetry.forbid_gang_opener,
                    "recent_avg_chars": cadence_telemetry.recent_avg_chars,
                }
            if provenance is not None:
                document["news_provenance"] = provenance
                document["request_hash"] = job.request_hash
            if spill_signal is not None and spill_signal.active and body is not None:
                document["emotional_spill_used"] = True
            burst_parent_id = None
            if isinstance(job.automatic_origin, dict) and isinstance(job.automatic_origin.get("burst_event"), dict):
                burst_parent_id = job.automatic_origin["burst_event"].get("origin_contact_id")
            document["compose_protocol"] = "reactive_continuation_v2" if use_reactive_prose else "legacy_json"
            if reactive_prefix_source is not None:
                document["reactive_prefix_source"] = reactive_prefix_source
            if body is None and isinstance(job.plan, dict):
                raw_defer = job.plan.get("defer_minutes")
                if type(raw_defer) is int and 15 <= raw_defer <= 180:
                    document["defer_minutes"] = raw_defer
                    document["defer_until"] = stamp(at + timedelta(minutes=raw_defer))
            def _commit_generated_contact_sync():
                nonlocal body, offered, segments, generated, judge_task
                if isinstance(burst_parent_id, str) and burst_parent_id:
                    # Burst-chain root lookup reads SQLite, so it runs here off the event loop.
                    document["burst_round_origin_id"] = self._resolve_burst_round_origin_id(burst_parent_id)
                # Resolve persona soul profile before opening any read-only
                # validation_batch snapshot or write transaction: soul_profiles.resolve()
                # may persist a newly derived profile in its own write transaction, and
                # read snapshots cannot promote to write transactions.
                soul_profile = (
                    self.soul_profile_for(job.context, job.role_instruction)
                    if (
                        body is not None
                        and not job.administrator_test
                        and self.is_soul_profile_enabled(job.context)
                    )
                    else None
                )
                # Perform read-only task validation, live preference checks, and
                # history dedup scans outside the write transaction so heavy reads
                # never hold StorageRuntime._lock across the database.
                pre_at = self.tasks.now()
                with validation_batch(self.runtime, pre_at):
                    task_record = run.validate()
                    if body is not None and not job.administrator_test and not explicit_reminder:
                        live_prefs = require(self.preferences.read(job.context, observed_at=pre_at))
                        if live_prefs.master_disabled() or (
                            job.automatic_origin is not None and live_prefs.automatic_reason()
                        ):
                            body, offered = None, None
                            segments = ()
                            judge_task = None
                            if judge is not None and judge.pending:
                                document["judge"] = None
                            document["decision"] = "skip"
                            document["skip_reason"] = "proactive_disabled"
                            generated = None
                    if body is not None:
                        matched_dedup = self._duplicate_reason(
                            job.context, body, preferences, self.tasks.now(),
                            purpose=job.intent.purpose, origin=source_origin,
                            administrator_test=job.administrator_test,
                        )
                        if matched_dedup is not None:
                            body, offered = None, None
                            segments = ()
                            judge_task = None
                            if judge is not None and judge.pending:
                                document["judge"] = None
                            document["decision"] = "skip"
                            document["dedup_reason"] = matched_dedup
                            document["skip_reason"] = "duplicate"
                            generated = None
                    reaction_allowed = (
                        offered is not None
                        and self._reaction_available(
                            job.context, contact_id,
                            diagnostic=job.diagnostic_image_intent is not None,
                        )
                    )
                with self.runtime.transaction() as connection:
                    now_at = self.tasks.now()
                    with validation_batch(self.runtime, now_at):
                        reaction = None
                        if offered is not None and reaction_allowed:
                            try:
                                if self._reaction_available(job.context, contact_id,
                                        diagnostic=job.diagnostic_image_intent is not None):
                                    with self.runtime.transaction():
                                        issued_at = self.tasks.now()
                                        image = self.semantics.reactions.contact_image(job.context, contact_id, offered, issued_at,
                                            publish=True, evidence=job.intent.thought.evidence.sources)
                                        reaction = {**offered, "intent": reaction_intent, "issued_at": issued_at,
                                                    "manifest": image_manifest(image)}
                            except (TaskError, ValueError, OSError):
                                reaction = None
                        if job.diagnostic_image_intent is not None and reaction is None:
                            raise TaskError("proactive_diagnostic_image_unavailable",
                                            "the authorized image changed or could not be sealed for delivery")
                        outfit_voice_cue = (
                            outfit_event.get("voice_cue", "")
                            if isinstance(outfit_event, dict) else ""
                        )
                        effective_voice_instructions = prose_voice_instructions or outfit_voice_cue
                        voice, poke = self._expression_plans(
                            job.context, preferences, body, decision_data, self.tasks.now(),
                            policy=job.voice_policy, voice_instructions=effective_voice_instructions,
                            always_voice=job.voice_reply_always, purpose=job.intent.purpose,
                            administrator_test=bool(job.administrator_test),
                            is_official_alert=is_official_alert,
                            enforce_purpose_voice_guard=bool(use_reactive_prose or job.voice_reply_always),
                        )
                        now_at = self.tasks.now()
                        is_alert_origin = bool(source_origin and "official_alert_event" in source_origin)
                        if (voice is None and body is not None and soul_profile is not None
                                and decision_data.get("voice_intent") is not False
                                and decision_data.get("voice_worthy") is not False
                                and self._voice_available(
                                    job.context, preferences, now_at,
                                    always_voice=bool(getattr(job, "voice_reply_always", False)),
                                    voice_policy=getattr(job, "voice_policy", None),
                                )
                                and should_decoupled_auto_voice(
                                    soul_profile,
                                    body=body,
                                    contact_seed=contact_id,
                                    max_chars=preferences.values["voice_action_max_chars"],
                                    purpose=job.intent.purpose,
                                    is_official_alert=is_alert_origin,
                                )):
                            policy = job.voice_policy or VoiceReplyPolicy(position="after_text")
                            raw_script = decision_data.get("voice_text")
                            script_text = raw_script if isinstance(raw_script, str) else ""
                            cleaned_body = re.sub(
                                r"\s+", " ",
                                strip_voice_markup(strip_internal_expression_protocol(body)),
                            ).strip()
                            cleaned_script = re.sub(
                                r"\s+", " ",
                                strip_voice_markup(strip_internal_expression_protocol(script_text)),
                            ).strip()
                            if policy.language in ("", "zh", "auto"):
                                speech = cleaned_body
                            elif cleaned_script:
                                speech = cleaned_script
                            elif detected_speech_language(cleaned_body) == policy.language:
                                speech = cleaned_body
                            else:
                                speech = ""
                            if speech and len(speech) <= 2000:
                                voice = VoicePlan(
                                    speech,
                                    provider_id=policy.provider_for_language(
                                        job.context.scope.kind.value,
                                        language=detected_speech_language(speech) or None,
                                    ),
                                    timeout_seconds=policy.timeout_seconds,
                                    position=policy.position,
                                )
                        if (poke is None and body is not None and not job.administrator_test
                                and decision_data.get("poke_intent") is not False
                                and is_unanswered_afterglow(source_origin)
                                and afterglow_stage_of(source_origin) != 1
                                and self._poke_available(job.context, preferences, now_at)):
                            profile, _resolved_card = self.resolve_proactive_persona_profile(
                                job.context,
                                job.role_instruction,
                                soul_card=getattr(job, "soul_card", None),
                                allow_write=False,
                            )
                            if should_decoupled_pre_poke(profile, contact_seed=contact_id, afterglow=True):
                                poke = PokePlan(1)
                        payload_hash = self._seal_parts(document, body, segments, generated=generated, reaction=reaction)
                        if body is not None:
                            if deferred_reaction_intent is not None:
                                document["pending_reaction_intent"] = deferred_reaction_intent
                            if pending_image_prompt is not None:
                                document["pending_image_prompt"] = pending_image_prompt
                                document["image_selection_seed"] = job.request_hash
                                if pending_image_subject_mode is not None:
                                    document["pending_image_subject_mode"] = pending_image_subject_mode
                            media_hints = {
                                key: value for key, value in (
                                    ("visual_worthy", visual_worthy),
                                    ("visual_scene_worthy", visual_scene_worthy),
                                    ("image_subject_mode", image_subject_mode),
                                    ("voice_worthy", voice_worthy),
                                ) if value is not None
                            }
                            if media_hints:
                                document["media_hints"] = media_hints
                            if deferred_expression_review is not None:
                                document["pending_expression_review"] = deferred_expression_review
                            if isinstance(job.prospective_activation, Mapping) and job.prospective_activation:
                                document["prospective_activation"] = dict(job.prospective_activation)
                            if judge_task is not None:
                                document["judge_rewrite_guard"] = {"statements": statements, "suffix": suffix}
                        if generation is not None:
                            document["image_generation"] = generation
                        if voice is not None:
                            document["voice"] = voice.document()
                        if poke is not None:
                            document["poke"] = poke.document()
                        if task_record.effect != "unknown":
                            run.begin_effect()
                        parameters = [job.request_hash, payload_hash]
                        if provenance is not None:
                            parameters.extend((provenance, document["sources"], document["source_hashes"]))
                        require(self.operations.reserve(operation, parameter_hash=digest(parameters), observed_at=self.tasks.now()))
                        connection.execute("INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (contact_id, run.task.task_id, job.context.key, encode(document), body or "", payload_hash,
                             operation.operation_id, stamp(self.tasks.now())))
                        if body is None and judge_task is None:
                            self._release_open_loop_in_tx(connection, job.automatic_origin)
                        require(self.operations.transition(operation.operation_id, expected_state=OperationState.ACCEPTED,
                            next_state=OperationState.COMPLETED, observed_at=self.tasks.now()))
                        if judge_task is not None:
                            # The sealed draft is committed first; the judgement runs as its own
                            # background task and is the only path that may queue this delivery.
                            self._renew_open_loop_in_tx(connection, job.automatic_origin, self.tasks.now())
                            require(self.tasks.submit(TaskSpec(judge_task["task_id"], job.context, JUDGE_KIND,
                                judge_task["request_hash"], contact_id, self.tasks.now(), judge_task["deadline"])))
                        elif body is not None:
                            self._renew_open_loop_in_tx(connection, job.automatic_origin, self.tasks.now())
                            part_request = self._part_request(contact_id, job.context, document, 0,
                                job.intent.thought.opportunity.opened_at)
                            require(self.delivery.queue(part_request))
                            reminder_events = (
                                getattr(self.schedule, "reminder_events", None)
                                if self.schedule is not None else None
                            )
                            if reminder_marker is not None and reminder_events is not None:
                                reminder_events.on_contact_queued(
                                    connection,
                                    marker=reminder_marker,
                                    contact_id=contact_id,
                                    delivery_id=part_request.delivery_id,
                                    at=self.tasks.now(),
                                )
                            if document.get("emotional_spill_used"):
                                self._mark_emotional_spill_emitted(job.context, self.tasks.now())
                        run.record_operation(operation.operation_id)

            await asyncio.to_thread(_commit_generated_contact_sync)
            committed = True
            if (
                job.plan is None
                and not job.administrator_test
                and body is None
                and judge_task is None
                and model_skip_reason in ("no_natural_opening", "repetitive", "respect_user_boundary", "purpose_mismatch")
            ):
                skipped_memo_id = self._open_loop_memo_id(job.automatic_origin)
                if skipped_memo_id:
                    from companion_v2.agenda.service import is_promised_callback_memo_id
                    if not is_promised_callback_memo_id(skipped_memo_id):
                        try:
                            await asyncio.to_thread(
                                record_soft_miss,
                                self.runtime,
                                job.context,
                                f"intent:pc_memo:{skipped_memo_id}",
                                at=at,
                                reason=f"single_stage_skip:{model_skip_reason}",
                                alt_keys=(skipped_memo_id,),
                                dedup_window_hours=12.0,
                            )
                        except Exception:
                            pass
            self.notify()
            # Memory push happens AFTER platform delivery confirmation in
            # ``push_delivered_contact`` (invoked from ``application._mark_contact_sent``),
            # so failed, cancelled, or superseded proactives never pollute memory.
            return TaskResult("succeeded", effect="committed", result_ref=contact_id if body is not None else "contact-skipped:" + contact_id,
                              operation_id=operation.operation_id, receipt_ref=operation.operation_id)
        except BaseException:
            if not committed:
                try:
                    await asyncio.shield(asyncio.to_thread(self._release_open_loop_standalone, job.automatic_origin))
                except BaseException:
                    self._release_open_loop_standalone(job.automatic_origin)
            if completion is not None and isinstance(completion.call_id, str) and completion.call_id:
                try:
                    await asyncio.shield(asyncio.to_thread(self.gateway.ledger.discard, completion.call_id))
                except Exception:
                    try:
                        self.gateway.ledger.discard(completion.call_id)
                    except Exception:
                        pass
            raise

    def _resolve_burst_round_origin_id(self, parent_contact_id: str) -> str:
        """Follow a burst parent back to the root contact_id so multi-bubble rounds count once."""
        row = self.runtime.read_one(
            """SELECT COALESCE(
                   NULLIF(json_extract(record_json, '$.burst_round_origin_id'), ''),
                   NULLIF(json_extract(record_json, '$.automatic_origin.burst_event.origin_contact_id'), ''),
                   contact_id
               ) AS root_id
               FROM proactive_contacts WHERE contact_id = ?""",
            (parent_contact_id,),
        )
        if row is not None and isinstance(row["root_id"], str) and row["root_id"]:
            return row["root_id"]
        return parent_contact_id

    async def _commit_transient_model_skip(
        self,
        run,
        job,
        contact_id: str,
        preferences,
        at,
        *,
        error_code: str,
        error_details: dict | None = None,
    ):
        """Record a transient model failure cleanly without unhandled worker crashes or cooldown penalties."""
        operation = OperationRef(
            "save-" + contact_id, GROUP, job.context.scope, VersionRef(contact_id, 1), contact_id,
        )
        document = {
            "decision": "skip",
            "purpose": job.intent.purpose,
            "preference_token": job.preference_token,
            "sources": job.intent.thought.evidence.sources,
            "source_hashes": job.source_hashes,
            "administrator_test": job.administrator_test,
            "diagnostic_allow_linked_accounts": job.diagnostic_allow_linked_accounts,
            "diagnostic_image": job.diagnostic_image_intent is not None,
            "diagnostic_generated_image": job.diagnostic_generated_image,
            "opened_at": job.intent.thought.opportunity.opened_at,
            "input_checked_at": job.intent.thought.evidence.captured_at,
            "expires_at": job.deadline_at or job.intent.thought.opportunity.expires_at,
            "thought_id": job.intent.thought.thought_id,
            "feasible_count": job.feasible_count,
            "thought_summary": job.intent.thought.summary,
            "weight_used": job.weight_used,
            "call_id": None,
            "generation_mode": "two_stage" if job.plan is not None else "single",
            "plan_task_id": run.task.task_id + "-plan" if job.plan is not None else None,
            "plan_call_id": job.plan_call_id,
            "plan": (
                {k: v for k, v in job.plan.items() if k != "_transient_model_error"}
                if isinstance(job.plan, dict) else job.plan
            ),
            "history": job.history,
            "interaction": job.interaction,
            "automatic_origin": job.automatic_origin,
            "dialogue_history": job.dialogue_history,
            "diagnostic_origin": job.diagnostic_origin,
            "last_reply": job.last_reply,
            "dedup_reason": None,
            "skip_reason": error_code,
            "model_skip_reason": None,
            "transient_model_failure": True,
            "model_error_details": dict(error_details or {}),
            "decision_confidence": 0.0,
            "silence_threshold": preferences.values["silence_min_confidence"],
            "judge": None,
            "silence_feedback": {"confident_skip": False},
            "silence_reason": None,
            "presentation_settings": job.presentation_settings,
            "segmentation_settings": job.segmentation_settings,
            "voice_language": job.voice_policy.language if job.voice_policy is not None else "zh",
            "expression_style": job.expression_style,
            "presentation_reason": None,
        }

        def _commit_sync():
            with self.runtime.transaction() as connection:
                task_record = run.validate()
                payload_hash = self._seal_parts(document, None, (), generated=None, reaction=None)
                if task_record.effect != "unknown":
                    run.begin_effect()
                parameters = [job.request_hash, payload_hash]
                require(self.operations.reserve(
                    operation, parameter_hash=digest(parameters), observed_at=self.tasks.now(),
                ))
                connection.execute(
                    "INSERT INTO proactive_contacts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (contact_id, run.task.task_id, job.context.key, encode(document), "", payload_hash,
                     operation.operation_id, stamp(self.tasks.now())),
                )
                self._release_open_loop_in_tx(connection, job.automatic_origin)
                require(self.operations.transition(
                    operation.operation_id, expected_state=OperationState.ACCEPTED,
                    next_state=OperationState.COMPLETED, observed_at=self.tasks.now(),
                ))
                run.record_operation(operation.operation_id)

        await asyncio.to_thread(_commit_sync)
        self.notify()
        return TaskResult(
            "succeeded",
            effect="committed",
            result_ref=f"contact-transient-skip:{error_code}:{contact_id}",
            operation_id=operation.operation_id,
            receipt_ref=operation.operation_id,
        )

    @staticmethod
    def _finalize_reviewed_body(reviewed, *, presentation, segmentation, statements, suffix, scope_kind):
        """Re-apply presentation, segmentation and safety guards to a wording-reviewed body."""
        if not isinstance(reviewed, str) or not reviewed.strip():
            return None
        cleaned, leaked = presentation.framework_guard(reviewed)
        if not leaked:
            cleaned = presentation.replace_text(cleaned, statements=statements)
        if not cleaned.strip():
            return None
        segments = segmentation.parts(cleaned)
        segments = tuple(trim_blank_edges(part)
                         for part in presentation.clean_parts(segments, statements=statements))
        segments = tuple(part for part in segments if part.strip())
        if not segments:
            return None
        if suffix and not segments[-1].endswith(suffix):
            segments = (*segments[:-1], segments[-1] + suffix)
        body = "".join(segments)
        if presentation.forbidden_word_guard(body, scope_kind=scope_kind) is not None:
            return None
        return body, segments

    def _seal_parts(self, document, body, segments, *, generated, reaction):
        if body is None:
            document["parts"] = []
            return manifest_hash("")
        texts = list(segments or (body,))
        manifests, image_sequence = (), None
        attachment = generated if generated is not None else reaction
        if attachment is not None:
            if generated is not None:
                document["generated_image"] = generated
                mode = "separate_after"
            else:
                document["reaction"] = reaction
                mode = self.semantics.store.settings()["reactions_delivery_mode"]
            manifests = (attachment["manifest"],)
            if mode != "same_message" and len(texts) == 64:
                texts[-2:] = [texts[-2] + texts[-1]]
            if mode == "separate_before":
                texts.insert(0, "")
                image_sequence = 0
            else:
                if mode == "separate_after":
                    texts.append("")
                image_sequence = len(texts) - 1
            document["image_sequence"] = image_sequence
        document["parts"] = [{"text": text, "payload_hash": manifest_hash(
            text, manifests if sequence == image_sequence else ())} for sequence, text in enumerate(texts)]
        return manifest_hash(body, manifests)

    def _part_documents(self, row, data):
        attachment = data.get("generated_image") or data.get("reaction")
        manifest = attachment.get("manifest") if isinstance(attachment, dict) else None
        parts = data.get("parts")
        if parts is None:
            parts = [{"text": row["body"], "payload_hash": row["payload_hash"]}]
        if (type(parts) is not list or not 1 <= len(parts) <= 64
                or any(type(part) is not dict or set(part) != {"text", "payload_hash"}
                       or type(part["text"]) is not str or type(part["payload_hash"]) is not str
                       for part in parts)
                or "".join(part["text"] for part in parts) != row["body"]):
            raise TaskError("contact_draft_unavailable", "original segmented contact text changed")
        image_sequence = data.get("image_sequence", len(parts) - 1)
        if manifest is not None and (type(image_sequence) is not int or not 0 <= image_sequence < len(parts)):
            raise TaskError("contact_draft_unavailable", "original contact image part changed")
        for index, part in enumerate(parts):
            images = (manifest,) if manifest is not None and index == image_sequence else ()
            if manifest_hash(part["text"], images) != part["payload_hash"]:
                raise TaskError("contact_draft_unavailable", "original contact part hash changed")
        return tuple(parts)

    async def _outfit_attachment(self, context, event):
        at = self.tasks.now()
        image = await asyncio.to_thread(self.schedule.outfit_events.image, context, event, at)
        return {"manifest": image_manifest(image)}

    def _part_request(self, contact_id, context, data, sequence, not_before):
        parts = data.get("parts")
        if parts is None:
            row = self.runtime.read_one("SELECT * FROM proactive_contacts WHERE contact_id = ?", (contact_id,))
            if row is None or row["origin_key"] != context.key:
                raise TaskError("contact_draft_unavailable", "original contact draft is unavailable")
            parts = self._part_documents(row, data)
        if type(sequence) is not int or not 0 <= sequence < len(parts):
            raise TaskError("contact_draft_unavailable", "original contact part sequence is invalid")
        deadline = data["expires_at"]
        if not isinstance(deadline, datetime):
            deadline = datetime.fromisoformat(deadline)
        return DeliveryRequest(GROUP, contact_id, context, contact_id, parts[sequence]["payload_hash"],
            not_before, deadline, sequence=sequence, part_count=len(parts))

    @staticmethod
    def _part_gap(data, part_text, contact_id, sequence):
        settings = data.get("segmentation_settings") or {}
        mode = settings.get("part_gap_mode", "fixed")
        if mode == "fixed":
            milliseconds = settings.get("part_gap_ms", 0)
            if type(milliseconds) is not int or not 0 <= milliseconds <= 60000:
                raise TaskError("contact_draft_unavailable", "original contact spacing changed")
        elif mode in ("random", "log"):
            lower, upper = settings.get("part_gap_min_ms", 1500), settings.get("part_gap_max_ms", 3500)
            base = settings.get("part_gap_log_base", 2.1)
            if (type(lower) is not int or type(upper) is not int or not 100 <= lower <= upper <= 60000
                    or type(base) not in (int, float) or not 1.1 <= base <= 5.0):
                raise TaskError("contact_draft_unavailable", "original contact spacing changed")
        else:
            raise TaskError("contact_draft_unavailable", "original contact spacing mode changed")
        return part_gap_seconds(settings, part_text, f"{contact_id}:{sequence}")

    def _consume_morning_rest_backlog(self, context, data, *, contact_id: str, delivery_id: str) -> bool:
        """Consume held private rest backlog once a morning/wake catch-up contact has been delivered."""
        if context.scope.kind is not ScopeKind.PRIVATE or not isinstance(data, dict):
            return False
        if data.get("decision") == "skip":
            return False
        morning_marker = (data.get("automatic_origin") or {}).get("morning_event")
        if not (isinstance(morning_marker, dict)
                and morning_marker.get("action") in ("role_morning", "wake_backlog")):
            return False
        try:
            from companion_v2.role_work.life import rest_gate
            return bool(rest_gate.consume(self.runtime, context, now=self.tasks.now(), force=True))
        except Exception as error:
            logger.warning(
                "V2 proactive wake backlog consume failed contact=%s delivery=%s error_type=%s",
                contact_id, delivery_id, type(error).__name__,
            )
            return False

    def delivery_confirmed(self, delivery_id):
        """Queue one next part after a trusted receipt, or recover the same step after restart."""
        try:
            delivered = self.runtime.read_one("SELECT * FROM background_deliveries WHERE delivery_id = ?", (delivery_id,))
            if delivered is None or delivered["owner"] != GROUP or delivered["state"] != "delivered":
                return False
            original = DeliveryRequest.restore(delivered["request_json"])
            row = self.runtime.read_one("SELECT * FROM proactive_contacts WHERE contact_id = ?", (original.source_ref,))
            if row is None or row["origin_key"] != original.context.key:
                return False
            data = json.loads(row["record_json"])
            parts = self._part_documents(row, data)
            if (original.part_count != len(parts) or original.sequence >= len(parts)
                    or original.payload_hash != parts[original.sequence]["payload_hash"]):
                raise TaskError("contact_draft_unavailable", "confirmed contact part no longer matches its draft")
            opened_at = datetime.fromisoformat(data["opened_at"])
            deadline = datetime.fromisoformat(data["expires_at"])
            if original.sequence == 0 and data.get("expression_style") is not None and self.expression_context is not None:
                try:
                    with self.runtime.transaction() as connection:
                        self.expression_context.confirm_delivery(connection, batch_id=original.source_ref,
                            context=original.context, delivered_at=datetime.fromisoformat(delivered["delivered_at"]))
                except Exception as error:
                    logger.warning("V2 proactive expression receipt unavailable: %s", type(error).__name__)
            if original.sequence == len(parts) - 1:
                self._consume_morning_rest_backlog(
                    original.context,
                    data,
                    contact_id=original.source_ref,
                    delivery_id=delivery_id,
                )
                reminder_marker = reminder_voice_marker(data.get("automatic_origin"))
                reminder_events = (
                    getattr(self.schedule, "reminder_events", None)
                    if self.schedule is not None else None
                )
                if reminder_marker is not None and reminder_events is not None:
                    try:
                        reminder_events.on_delivery_confirmed(
                            marker=reminder_marker,
                            contact_id=original.source_ref,
                            delivery_id=delivery_id,
                            delivered_at=datetime.fromisoformat(delivered["delivered_at"]),
                        )
                    except Exception as error:
                        logger.warning("V2 reminder voice receipt update unavailable: %s", type(error).__name__)
                self._emit_proactive_contact_delivered(
                    original.context,
                    original.source_ref,
                    data,
                    delivered["delivered_at"],
                )
            if (original.sequence == len(parts) - 1 or self.tasks.now() >= deadline
                    or data.get("interrupted_at")):
                if original.sequence < len(parts) - 1:
                    self._consume_morning_rest_backlog(
                        original.context,
                        data,
                        contact_id=original.source_ref,
                        delivery_id=delivery_id,
                    )
                return False
            router = getattr(self.delivery, "private_account_router", None)
            actual = router.actual_context(delivery_id) if router is not None else None
            coordinator, _rg, peers = self._suppression_contexts(original.context)
            burst_peers = tuple(dict.fromkeys((*peers, *( (actual,) if actual is not None else () ))))
            stopped_mid_burst = False
            with self.runtime.transaction() as connection:
                if (contact_window_input_changed(self.runtime, original.context, data)
                        or (actual is not None and contact_window_input_changed(self.runtime, actual, data))
                        or contact_group_input_changed(
                            self.runtime, original.context, data, peers=burst_peers, coordinator=coordinator,
                        )):
                    connection.execute("""UPDATE proactive_contacts
                        SET record_json = json_set(record_json, '$.interrupted_at', ?)
                        WHERE contact_id = ?""", (stamp(self.tasks.now()), original.source_ref))
                    stopped_mid_burst = True
                else:
                    previous_at, previous_text = None, ""
                    for sequence in range(len(parts)):
                        probe = self._part_request(original.source_ref, original.context, data, sequence, opened_at)
                        current = self.runtime.read_one("SELECT * FROM background_deliveries WHERE delivery_id = ?",
                                                        (probe.delivery_id,))
                        if current is not None:
                            saved = DeliveryRequest.restore(current["request_json"])
                            if (saved.sequence != sequence or saved.part_count != len(parts)
                                    or saved.payload_hash != parts[sequence]["payload_hash"]):
                                raise TaskError("contact_delivery_changed", "queued contact part no longer matches its draft")
                            if current["state"] != "delivered":
                                return False
                            previous_at = datetime.fromisoformat(current["delivered_at"])
                            previous_text = parts[sequence]["text"]
                            continue
                        if sequence == 0 or previous_at is None:
                            return False
                        gap = self._part_gap(data, parts[sequence]["text"] or previous_text, original.source_ref, sequence)
                        due_at = max(self.tasks.now(), previous_at + timedelta(seconds=gap))
                        if due_at >= deadline:
                            stopped_mid_burst = True
                            break
                        request = self._part_request(original.source_ref, original.context, data, sequence, due_at)
                        require(self.delivery.queue(request))
                        return True
            if stopped_mid_burst:
                self._consume_morning_rest_backlog(
                    original.context,
                    data,
                    contact_id=original.source_ref,
                    delivery_id=delivery_id,
                )
            return False
        except (TaskError, ValueError, KeyError, TypeError) as error:
            code = getattr(error, "code", type(error).__name__)
            if code != "task_queue_full":
                logger.warning("V2 proactive segmented delivery could not advance: %s", code)
            return False

    def advance_deliveries(self, *, limit=8):
        if type(limit) is not int or not 1 <= limit <= 32:
            raise ValueError("proactive delivery advancement must be bounded")
        now = self.tasks.now()
        delivered_cutoff = stamp(now - timedelta(hours=48))
        rows = self.runtime.read_all("""SELECT d.delivery_id FROM background_deliveries d
            JOIN proactive_contacts c ON c.contact_id = json_extract(d.request_json, '$.source_ref')
            WHERE d.owner = ? AND d.state = 'delivered'
              AND COALESCE(json_extract(d.request_json, '$.part_count'), 1) > 1
              AND d.delivered_at >= ?
              AND json_extract(c.record_json, '$.interrupted_at') IS NULL
              AND julianday(json_extract(d.request_json, '$.deadline_at')) > julianday(?)
              AND COALESCE(json_extract(d.request_json, '$.sequence'), 0)
                    < COALESCE(json_extract(d.request_json, '$.part_count'), 1) - 1
              AND NOT EXISTS (SELECT 1 FROM background_deliveries n
                  WHERE n.owner = d.owner
                    AND json_extract(n.request_json, '$.source_ref') = json_extract(d.request_json, '$.source_ref')
                    AND COALESCE(json_extract(n.request_json, '$.sequence'), 0)
                        = COALESCE(json_extract(d.request_json, '$.sequence'), 0) + 1)
            ORDER BY d.delivered_at, d.delivery_id LIMIT ?""", (GROUP, delivered_cutoff, stamp(now), limit))
        for row in rows:
            self.delivery_confirmed(row["delivery_id"])
        return len(rows)

    @staticmethod
    def _same_turn_review_id(context, origin, purpose, preferences):
        if (context.scope.kind is not ScopeKind.PRIVATE or not isinstance(origin, dict)
                or not preferences.values["dedup_last_message_enabled"]
                or not preferences.dedup_applies(purpose, origin)):
            return None
        turn_id = origin.get("batch_id")
        relationship = origin.get("relationship_event")
        is_relationship_slot = isinstance(relationship, dict) and relationship.get("mode") == "slot"
        if isinstance(turn_id, str) and turn_id.startswith("core-reply:") and (purpose == "chat" or is_relationship_slot):
            return turn_id
        return None

    def _judge_plan(self, job, body, preferences, at, *, memory_materials=(), self_check=None):
        """Decide whether this sealed body needs a model judgement before it may leave.

        Returns the resolved verdict, or the pending judge task the commit will
        submit. A judge that cannot run for a known reason withholds immediately;
        one that is merely outstanding leaves the draft sealed and undelivered.
        When ``proactive.compose`` emitted a valid ``self_check`` object that
        explicitly flags an out-of-character draft or ``defer`` decision, withhold
        conservatively without spending an extra judge round. Passing ``self_check``
        with ``send_decision="send"`` never bypasses the independent
        ``proactive.judge`` final review.
        """
        if reminder_voice_marker(getattr(job, "automatic_origin", None)) is not None:
            return None, None
        values = preferences.values
        if not values["enable_llm_proactive_persona_judge"]:
            return None, None
        ready_memory = tuple(
            (item.owner, item.purpose, item.payload)
            for item in (memory_materials or ())
            if getattr(item, "state", None) is ContributionState.READY
        )
        review_context = {
            "role_instruction": job.role_instruction, "preference_token": job.preference_token,
            "sources": job.intent.thought.evidence.sources, "source_hashes": job.source_hashes,
            "thought": job.intent.thought.summary,
            "dialogue_history": job.dialogue_history, "history": job.history, "last_reply": job.last_reply,
        }
        if ready_memory:
            review_context["memory_digest"] = digest(ready_memory)
        same_turn_id = None if getattr(job, "administrator_test", False) else self._same_turn_review_id(
            job.context, getattr(job, "automatic_origin", None), job.intent.purpose, preferences)
        if same_turn_id is not None:
            review_context["same_turn_request"] = job.request_hash
        signature = signature_for(job.intent.purpose, body, review_context=review_context)
        if job.intent.purpose in exempt_purposes(preferences):
            return JudgeVerdict("send", 100, "该联系目的按配置豁免主动人格判定", signature, True), None
        if same_turn_id is None:
            cached = self.persona_judge.cached(job.context, signature, at,
                ttl_minutes=values["proactive_persona_judge_cache_minutes"],
                threshold=values["proactive_persona_judge_threshold"])
            if cached is not None:
                return cached, None
        if isinstance(self_check, dict):
            in_char = self_check.get("in_character")
            send_decision = self_check.get("send_decision")
            reason = str(self_check.get("reason") or "").strip()
            if in_char is False or send_decision == "defer":
                return JudgeVerdict(
                    "drop",
                    25,
                    reason or "主动起草自检判定暂不打扰",
                    signature,
                    False,
                    profile="proactive.compose.self_check",
                ), None
        if JUDGE_KIND not in self.gateway.router.profiles:
            return PersonaJudge.denied(signature, "judge_profile_unavailable",
                reason="主动人格判定模型档未注册，本次不发送"), None
        effective_expiry = job.deadline_at or job.intent.thought.opportunity.expires_at
        deadline = min(effective_expiry, at + timedelta(seconds=JUDGE_TIMEOUT_SECONDS))
        if deadline <= at:
            return PersonaJudge.denied(signature, "judge_window_closed",
                reason="本次机会已无可判定时间，不发送未判定的正文"), None
        task_id = "contact-judge-" + digest([job.context.key, signature])
        verdict = PersonaJudge.pending(signature, task_id)
        return verdict, {"task_id": task_id, "signature": signature, "deadline": deadline,
                         "request_hash": digest([job.request_hash, signature])}

    @outcome
    def validate_judge(self, spec, at):
        self.require_running()
        if spec.kind != JUDGE_KIND or not spec.idempotency_key:
            raise TaskError("contact_judge_unavailable", "judgement must retain its sealed draft")
        row = self.runtime.read_one("""SELECT origin_key, record_json FROM proactive_contacts
            WHERE contact_id = ?""", (spec.idempotency_key,))
        if row is None or row["origin_key"] != spec.context.key:
            raise TaskError("contact_judge_unavailable", "judgement draft is unavailable")
        data = json.loads(row["record_json"])
        judge = data.get("judge") or {}
        if judge.get("task_id") != spec.task_id:
            raise TaskError("contact_judge_unavailable", "judgement belongs to another task")
        if data.get("decision") != "judge_pending":
            # The same running attempt must be able to finish its atomic commit.
            task = require(self.tasks.read(spec.context, spec.task_id))
            receipt = self.operations.get("save-" + spec.task_id)
            if (data.get("decision") in ("send", "skip") and judge.get("state") == "resolved"
                    and (judge.get("model_call_id") or judge.get("prescreen_engine")
                         or judge.get("passthrough")
                         or data.get("skip_reason") == "recent_contact_cooldown")
                    and (not judge.get("failure") or judge.get("passthrough"))
                    and task.state in ("running", "cancelling") and task.effect == "unknown"
                    and task.attempt_id == judge.get("attempt_id") and receipt.is_success):
                saved = receipt.unwrap()
                if (saved.state is OperationState.COMPLETED and saved.operation.owner == JUDGE_KIND
                        and saved.operation.scope == spec.context.scope
                        and saved.parameter_hash == digest([spec.request_ref, judge["signature"]])):
                    return True
            raise TaskError("contact_judge_unavailable", "draft already has a resolved judgement")
        coordinator, _rg, judge_peers = self._suppression_contexts(spec.context, at=at)
        if (contact_window_input_changed(self.runtime, spec.context, data)
                or contact_group_input_changed(
                    self.runtime, spec.context, data, peers=judge_peers, coordinator=coordinator,
                )):
            raise TaskError("contact_conversation_changed", "new private input superseded the contact draft")
        return True

    def _resolve_unanchored_bound_role(self, context, at):
        """Resolve the authoritative private bound role for an unanchored contact.

        External trusted extensions (such as proactive shares arriving right
        after a private ``/reset`` when no post-reset batch exists yet) may
        submit ``automatic_origin=None``. Matching PC's own role-event path,
        resolve the live ``bound_role`` persona from ``self.schedule`` and raise
        ``contact_judge_persona_unavailable`` whenever no valid binding exists.
        """
        if self.schedule is None:
            raise TaskError(
                "contact_judge_persona_unavailable",
                "judgement needs the original accepted persona",
            )
        try:
            return self.schedule.bound_role(context, at)
        except TaskError as error:
            raise TaskError(
                "contact_judge_persona_unavailable",
                "judgement needs the original accepted persona",
            ) from error

    async def _judge_generate(self, run):
        context, at = run.task.spec.context, self.tasks.now()
        contact_id = run.task.spec.idempotency_key
        def _prepare_judge_head_sync():
            with self.runtime.read_snapshot():
                r = self.runtime.read_one("SELECT * FROM proactive_contacts WHERE contact_id = ?", (contact_id,))
                if r is None or r["origin_key"] != context.key:
                    raise TaskError("contact_judge_unavailable", "judgement draft is unavailable")
                doc = json.loads(r["record_json"])
                orig = doc.get("automatic_origin")
                diag_orig = doc.get("diagnostic_origin")
                jdg = doc.get("judge") or {}
                if doc.get("decision") != "judge_pending" or jdg.get("task_id") != run.task.task_id:
                    raise TaskError("contact_judge_unavailable", "draft already has a resolved judgement")
                if self.schedule is None:
                    raise TaskError("contact_judge_persona_unavailable", "judgement needs the original accepted persona")
                guard_check = None
                if diag_orig is not None:
                    self.schedule.validate_diagnostic_origin(context, diag_orig, at,
                        purpose=doc["purpose"], role_instruction=doc.get("diagnostic_role_instruction"))
                    diagnostic = diag_orig["_diagnostic"]
                    if diagnostic.get("source_mode") == "no_conversation":
                        role_instruction = doc.get("diagnostic_role_instruction")
                        if not isinstance(role_instruction, str) or not role_instruction.strip():
                            raise TaskError("contact_judge_persona_unavailable",
                                            "judgement needs the original diagnostic persona")
                        b = {"role_instruction": role_instruction}
                    else:
                        _, b, _ = self.schedule._origin(context, diagnostic["batch_id"], at)
                else:
                    if isinstance(orig, dict) and "bound_role" in orig:
                        self.schedule.validate_origin(context, orig, at)
                        instruction, guard = self.schedule.bound_role(context, at, origin=orig)
                        guard_check = (guard, instruction)
                        b = {"role_instruction": instruction}
                    elif isinstance(orig, dict) and orig.get("batch_id"):
                        self.schedule.validate_origin(context, orig, at)
                        _, b, _ = self.schedule._origin(context, orig["batch_id"], at)
                    elif orig is None and not doc.get("administrator_test"):
                        instruction, guard = self._resolve_unanchored_bound_role(context, at)
                        guard_check = (guard, instruction)
                        b = {"role_instruction": instruction}
                    else:
                        raise TaskError("contact_judge_persona_unavailable", "judgement needs the original accepted persona")
                refs = tuple(source_from_document(item) for item in doc.get("sources", ()))
                recs = self._records(context, refs, at, hashes=tuple(doc.get("source_hashes", ())))
                prefs = require(self.preferences.read(context, observed_at=at))
                prefs.require_contact(doc["purpose"], ignore_time_restrictions=diag_orig is not None,
                                      ignore_master_switch=doc.get("administrator_test") is True)
                cooldown_drop = False
                if (not doc.get("administrator_test") and orig is not None
                        and not is_cooldown_exempt_origin(orig)):
                    cooldown = cross_trigger_cooldown(prefs, orig)
                    cooldown_drop = self.other_contact_sent_since(
                        context, r["created_at"], at, exclude_contact_id=contact_id, cooldown=cooldown
                    )
                if cooldown_drop:
                    return (r, doc, orig, diag_orig, jdg, b, guard_check, recs, prefs,
                            (), (), None, (), None, None, False, None, None, None, {}, None, True)
                hist, dlg, last_rep = (), (), None
                if not doc.get("administrator_test") and any(
                        doc.get(key) is not None for key in ("history", "dialogue_history", "last_reply")):
                    if self.history is None:
                        raise TaskError("contact_judge_history_unavailable", "judgement needs its original history owner")
                    if doc.get("history") is not None:
                        hist = self.history.read(doc["history"], context, at, action=GROUP, round_metadata=True)
                    if doc.get("dialogue_history") is not None:
                        dlg = self.history.conversation.read(doc["dialogue_history"], context, at,
                                                             round_metadata=True)
                    if doc.get("last_reply") is not None:
                        last_rep = self.history.verify_reply(doc["last_reply"], context, at)
                # Merge any newly confirmed proactive deliveries that completed after compose
                # so the judge never evaluates a draft against stale background history.
                if not doc.get("administrator_test") and self.history is not None:
                    try:
                        fresh_snapshot = self.history.capture(
                            context, at, action=GROUP,
                            limit=prefs.values["generation_history_limit"],
                            max_chars=prefs.values["history_max_chars"],
                        )
                        fresh_items = self.history.read(fresh_snapshot, context, at, action=GROUP, round_metadata=True)
                        known = {(item.get("delivered_at"), item.get("text")) for item in hist}
                        newer = tuple(
                            item for item in fresh_items
                            if (item.get("delivered_at"), item.get("text")) not in known
                        )
                        if newer:
                            hist = (*hist, *newer)
                    except TaskError:
                        pass
                calendars = self._annual_calendars(context)
                role_summary = self._role_state_summary(context, at)
                state_opts = self._proactive_state_injection_options(context)
                tz_pol = resolve_role_timezone_policy(
                    self.runtime, context, user_timezone=prefs.values["quiet_timezone"],
                )
                style_review_on = (
                    expression_settings(self.runtime, context).style_review_enabled
                    if (isinstance(doc.get("pending_expression_review"), dict)
                        and doc["pending_expression_review"].get("rules")
                        and self.expression_review is not None)
                    else False
                )
                tz_name = prefs.values["quiet_timezone"]
                inv_sched = (
                    self._invitation_schedule(context, at, tz_name)
                    if doc["purpose"] == "invitation" and not doc.get("administrator_test") else None
                )
                daily_sched = (
                    self._daily_schedule_context(context, at, tz_name)
                    if doc["purpose"] in self._DAILY_SCHEDULE_PURPOSES and not doc.get("administrator_test")
                    else None
                )
                rec_life = (
                    None
                    if doc.get("administrator_test")
                    or (orig and any(k in orig for k in ("activity_event", "journal_event")))
                    else self._recent_life_summary(context, at)
                )
                overrides = self.system_prompts.overrides(context)
                return (r, doc, orig, diag_orig, jdg, b, guard_check, recs, prefs,
                        hist, dlg, last_rep, calendars, role_summary, state_opts,
                        style_review_on, inv_sched, daily_sched, rec_life, overrides, tz_pol, False)

        (row, data, origin, diagnostic_origin, judge, batch, guard_check, records, preferences,
         history, dialogue, last_reply, annual_calendars, role_state_summary, state_opts,
         style_review_on, invitation_schedule, daily_schedule, recent_life, prompt_overrides,
         tz_policy, cooldown_drop) = await asyncio.to_thread(_prepare_judge_head_sync)
        if guard_check is not None:
            guard, expected_instruction = guard_check
            if guard is not None and await guard(context.scope, context.role_binding) != expected_instruction:
                raise TaskError("contact_persona_changed", "the host persona changed before judgement")
        if cooldown_drop:
            operation = OperationRef("save-" + run.task.task_id, JUDGE_KIND, context.scope,
                                     VersionRef(contact_id, 1), run.task.task_id)

            def _drop_cooled_down_judge_sync():
                with self.runtime.transaction() as connection:
                    now_at = self.tasks.now()
                    with validation_batch(self.runtime, now_at):
                        run.validate()
                        current = connection.execute(
                            "SELECT record_json, operation_id FROM proactive_contacts WHERE contact_id = ?",
                            (contact_id,),
                        ).fetchone()
                        document = json.loads(current["record_json"])
                        if (document.get("decision") != "judge_pending"
                                or (document.get("judge") or {}).get("task_id") != run.task.task_id):
                            raise TaskError("contact_judge_unavailable", "draft already has a resolved judgement")
                        for key in ("pending_reaction_intent", "pending_expression_review",
                                    "pending_image_prompt", "image_selection_seed", "judge_rewrite_guard",
                                    "voice", "reaction"):
                            document.pop(key, None)
                        document["parts"] = []
                        document["decision"] = "skip"
                        document["skip_reason"] = "recent_contact_cooldown"
                        document["judge"] = {
                            **judge,
                            "state": "resolved",
                            "decision": "drop",
                            "score": 0,
                            "reason": "另一条主动联系已发出，本条按跨触发冷却取消发送",
                            "allowed": False,
                            "cached": False,
                            "category": "timing",
                            "rewritten": False,
                            "attempt_id": run.claim.attempt_id,
                            "model_call_id": None,
                            "failure": None,
                        }
                        if run.validate().effect != "unknown":
                            run.begin_effect()
                        empty_hash = manifest_hash("", ())
                        require(self.operations.reserve(
                            operation,
                            parameter_hash=digest([run.task.spec.request_ref, judge["signature"]]),
                            observed_at=now_at,
                        ))
                        connection.execute(
                            "UPDATE proactive_contacts SET body=?, record_json=?, payload_hash=? WHERE contact_id=?",
                            ("", encode(document), empty_hash, contact_id),
                        )
                        if isinstance(origin, dict):
                            open_loop = origin.get("open_loop_event")
                            if isinstance(open_loop, dict) and isinstance(open_loop.get("memo_id"), str):
                                connection.execute(
                                    """UPDATE agenda_open_loop_activity
                                       SET followup_count = MAX(0, followup_count - 1)
                                       WHERE memo_id = ?""",
                                    (open_loop["memo_id"],),
                                )
                        require(self.operations.transition(
                            operation.operation_id,
                            expected_state=OperationState.ACCEPTED,
                            next_state=OperationState.COMPLETED,
                            observed_at=now_at,
                        ))
                        run.record_operation(operation.operation_id)

            await asyncio.to_thread(_drop_cooled_down_judge_sync)
            self.notify()
            return TaskResult("succeeded", effect="committed", result_ref=contact_id,
                              operation_id=operation.operation_id, receipt_ref=operation.operation_id)
        dedup_instruction, dedup_cutoff = (("", None) if data.get("administrator_test") else
            dedup_guidance(preferences, data["purpose"], origin))
        annual_calendars = self._annual_calendars(context)
        local_fields = local_time_fields(
            at, preferences.values["quiet_timezone"], annual_calendars,
        )
        recent_timing = _recent_timing(
            dialogue, history, last_reply, at, timezone_name=preferences.values["quiet_timezone"],
        )
        same_turn_id = None if data.get("administrator_test") else self._same_turn_review_id(
            context, origin, data["purpose"], preferences)
        same_turn_replies, reply_fingerprint = (), None
        if same_turn_id is not None:
            if self.history is None:
                raise TaskError("contact_judge_history_unavailable", "native reply history is unavailable")
            same_turn_replies, reply_fingerprint = await asyncio.to_thread(
                self.history.native_turn_replies, context, same_turn_id, at)
        judge_memory = ()
        if not data.get("administrator_test"):
            judge_deadline = None
            if isinstance(data.get("expires_at"), str):
                try:
                    parsed_expiry = datetime.fromisoformat(data["expires_at"])
                    if parsed_expiry > at:
                        judge_deadline = parsed_expiry
                except ValueError:
                    judge_deadline = None
            if judge_deadline is None:
                judge_deadline = at + timedelta(seconds=JUDGE_TIMEOUT_SECONDS)
            judge_memory = await self._all_memory_materials(
                context, records,
                session_key="memory-judge-" + digest(run.task.task_id),
                deadline_at=judge_deadline,
                local_fields=local_fields,
                purpose=data["purpose"],
                thought_summary=data.get("thought_summary") or "",
                dialogue=dialogue,
            )
        interaction_doc = data.get("interaction") if isinstance(data.get("interaction"), dict) else {}
        unanswered_streak = int(
            interaction_doc.get(
                "unanswered_rounds_since_last_input",
                interaction_doc.get("contacts_since_last_input") or 0,
            )
        )
        afterglow_active = not data.get("administrator_test") and is_unanswered_afterglow(origin)
        history_anchor_at = None
        if isinstance(row["created_at"], str) and row["created_at"]:
            try:
                history_anchor_at = datetime.fromisoformat(row["created_at"])
            except ValueError:
                history_anchor_at = None
        entry = {"context": context, "purpose": data["purpose"], "body": row["body"], "at": stamp(at),
                 "note": preferences.values["note"], "confidence": data.get("decision_confidence", 1.0),
                 "role_instruction": batch["role_instruction"], "observed_at": at,
                 "history_anchor_at": history_anchor_at or at,
                 # Same instant, same zone, same vocabulary as compose: the judge
                 # must not have to reconstruct local time from a UTC stamp.
                 "local": local_fields,
                 "recent_timing": recent_timing,
                 "memory": judge_memory,
                 "records": records, "thought": data.get("thought_summary"),
                 "cause_id": run.task.task_id, "history": history, "dialogue": dialogue, "last_reply": last_reply,
                 "same_turn_replies": same_turn_replies,
                 "awaiting_user_reply": self._awaiting_user_reply(last_reply, data.get("interaction")),
                 "unanswered_streak": unanswered_streak,
                 "unanswered_afterglow": afterglow_active,
                 "dedup_instruction": dedup_instruction, "dedup_cutoff": dedup_cutoff,
                 "role_state": role_state_for_prompt(
                     role_state_summary, data["purpose"],
                     **dict(zip(("injection_mode", "intensity"), state_opts)))}
        entry["timezone_mode"] = tz_policy.effective_mode
        if tz_policy.is_cross_timezone:
            entry["role_local"] = local_time_fields(
                at, tz_policy.effective_role_timezone, annual_calendars)
        pending_review = data.get("pending_expression_review")
        guard = data.get("judge_rewrite_guard") or {}
        expression_review_rules = ()
        expression_protected = ()
        expression_alert_suffix = ""
        if isinstance(pending_review, dict) and pending_review.get("rules") and style_review_on:
            expression_review_rules = tuple(
                str(payload) for payload in pending_review["rules"]
                if isinstance(payload, str) and payload
            )
            if expression_review_rules:
                expression_protected = tuple(
                    item for item in (pending_review.get("protected_statements") or ())
                    if isinstance(item, str) and item
                )
                expression_alert_suffix = str(pending_review.get("alert_suffix") or "")
        guard_statements = tuple(
            item for item in (guard.get("statements") or ()) if isinstance(item, str) and item
        )
        effective_suffix = str(guard.get("suffix") or "") or expression_alert_suffix
        combined_protected = tuple(dict.fromkeys((*guard_statements, *expression_protected)))
        if invitation_schedule is not None:
            entry["invitation_schedule"] = invitation_schedule
        if daily_schedule is not None:
            entry["daily_schedule"] = daily_schedule
        if recent_life is not None:
            entry["recent_life"] = recent_life
        if expression_review_rules:
            entry["expression_rules"] = expression_review_rules
            if combined_protected:
                entry["protected_statements"] = combined_protected
        threshold = preferences.values["proactive_persona_judge_threshold"]
        prescreen_verdict = None
        laya_resolver = getattr(self, "laya_decision_resolver", None)
        if callable(laya_resolver) and not same_turn_replies:
            try:
                laya_service = await asyncio.to_thread(laya_resolver, context)
            except Exception:
                laya_service = None
            if laya_service is not None:
                prescreen_verdict = await prescreen_proactive_draft(
                    entry,
                    laya_service=laya_service,
                    threshold=threshold,
                )
        model_call_id = ""
        prescreen_engine = ""
        passthrough_failure = None
        if prescreen_verdict is not None and prescreen_verdict.resolved and prescreen_verdict.triage == "send":
            decision = prescreen_verdict.triage
            score = prescreen_verdict.score
            reason = prescreen_verdict.reason
            category = None
            revision = None
            prescreen_engine = prescreen_verdict.engine
        else:
            if prescreen_verdict is not None and prescreen_verdict.triage != "unavailable":
                entry["prescreen_soft_signal"] = {
                    "triage": prescreen_verdict.triage,
                    "score": prescreen_verdict.score,
                    "reason": prescreen_verdict.reason,
                    "is_duplicate_prob": prescreen_verdict.is_duplicate_prob,
                    "timing_ok_prob": prescreen_verdict.timing_ok_prob,
                    "quality_score": prescreen_verdict.quality_score,
                }
            judge_official_alert = (
                origin is not None and "official_alert_event" in origin
                or any(record.reference.owner == OFFICIAL_ALERT_SOURCE_OWNER for record in records)
            )
            passthrough_eligible = (
                not judge_official_alert
                and data.get("purpose") != "repair"
            )
            judge_shared_prefix, judge_examples = (
                await self._foreground_prefix_bundle_for_async(context, role_instruction=batch["role_instruction"])
                if self._cache_sharing_eligible(
                    preferences,
                    purpose=data["purpose"],
                    administrator_test=bool(data.get("administrator_test")),
                    is_official_alert=judge_official_alert,
                )
                else (None, ())
            )
            judge_multi_turns = (
                extract_multi_turn_history(
                    dialogue,
                    history,
                    last_reply=last_reply,
                    max_turns=int(
                        preferences.values.get(
                            "cache_sharing_history_turns", DEFAULT_CACHE_SHARING_HISTORY_TURNS,
                        )
                    ),
                    timezone_name=preferences.values["quiet_timezone"],
                )
                if judge_shared_prefix
                else ()
            )
            completion = None
            try:
                completion = await self.gateway.generate(
                    run,
                    judge_request(
                        entry,
                        prompt_overrides=prompt_overrides,
                        shared_system_prefix=judge_shared_prefix,
                        multi_turn_history=judge_multi_turns,
                        persona_examples=judge_examples,
                    ),
                )
                if completion.draft is None:
                    raise ValueError("persona judgement requires a final decision")
                decision, score, reason, category, revision = judge_output(completion.draft.text)
                model_call_id = completion.call_id
            except TaskError as error:
                if (not passthrough_eligible
                        or error.code in ("supervisor_fenced", "supervisor_generation_conflict",
                                          "task_cancelled", "contact_judge_unavailable")):
                    raise
                logger.warning(
                    "[CompanionV2] 主动人格自检调用异常，优雅放行正常草稿 task=%s code=%s",
                    run.task.task_id, error.code,
                )
                decision = "send"
                score = threshold
                reason = "主动人格自检超时或暂不可用，优雅放行正常草稿"
                category = None
                revision = None
                passthrough_failure = error.code
            except (TypeError, ValueError) as error:
                if completion is not None and isinstance(completion.call_id, str) and completion.call_id:
                    try:
                        await asyncio.to_thread(self.gateway.ledger.discard, completion.call_id)
                    except Exception:
                        pass
                if not passthrough_eligible:
                    raise
                logger.warning(
                    "[CompanionV2] 主动人格自检无可用结果，优雅放行正常草稿 task=%s error=%s",
                    run.task.task_id, type(error).__name__,
                )
                decision = "send"
                score = threshold
                reason = "主动人格自检无可用响应，优雅放行正常草稿"
                category = None
                revision = None
                passthrough_failure = "judge_unusable_passthrough"
        # Only waive a borderline ``dangling`` veto during unanswered_afterglow when the
        # judge still rated the draft reasonably well; low-score/incoherent drafts stay dropped.
        afterglow_exempt_floor = max(
            AFTERGLOW_DANGLING_EXEMPT_MIN_SCORE,
            int(threshold) - AFTERGLOW_DANGLING_EXEMPT_MARGIN,
        )
        if (afterglow_active and decision == "drop" and category == "dangling"
                and score >= afterglow_exempt_floor):
            decision = "send"
            score = max(score, threshold)
            reason = f"unanswered_afterglow 边界豁免 dangling：{reason}"
            category = None
        judge_allowed = (
            decision in ("send", "rewrite")
            and score >= threshold
            and category != "duplicate"
        )
        allowed = judge_allowed
        reviewed_final = None
        rewrite_applied = False
        review_failure = None
        post_review_skip_reason = (
            "duplicate" if (decision in ("send", "rewrite") and category == "duplicate") else None
        )
        post_review_dedup_reason = None
        if allowed and revision is not None:
            cleaned_revision = strip_voice_markup(strip_internal_expression_protocol(revision))
            if not cleaned_revision.strip():
                allowed = False
                review_failure = "judge_rewrite_rejected"
            else:
                raw_body = row["body"] or ""
                original_for_guard = (raw_body[:-len(effective_suffix)]
                                      if effective_suffix and raw_body.endswith(effective_suffix) else raw_body)
                candidate_for_guard = (cleaned_revision[:-len(effective_suffix)]
                                       if effective_suffix and cleaned_revision.endswith(effective_suffix)
                                       else cleaned_revision)
                guarded_revision = reviewed_text(
                    json.dumps({"decision": "rewrite", "text": candidate_for_guard}, ensure_ascii=False),
                    original_for_guard,
                    (),
                    protected_statements=combined_protected,
                )
                if guarded_revision != original_for_guard:
                    reviewed_final = self._finalize_reviewed_body(
                        guarded_revision,
                        presentation=text_policy(data.get("presentation_settings") or {}),
                        segmentation=_segmentation_policy(data.get("segmentation_settings")),
                        statements=combined_protected, suffix=effective_suffix,
                        scope_kind=context.scope.kind.value)
                    if reviewed_final is None:
                        allowed = False
                        review_failure = "judge_rewrite_rejected"
                    else:
                        rewrite_applied = True
                # When reviewed_text() reverts a rewrite that dropped any
                # protected statement or exceeded its length ceiling, keep the
                # already-sealed body intact without spending another LLM call.
        if allowed and reviewed_final is not None:
            reviewed_body, reviewed_segments = reviewed_final
            review_job = type("_ReviewedJob", (), {
                "last_reply": data.get("last_reply"),
                "interaction": data.get("interaction"),
                "automatic_origin": origin,
            })()
            if self._dangling_after_own_reply(review_job, reviewed_segments):
                allowed = False
                post_review_skip_reason = "continuation_after_silence"
            else:
                matched_dedup = await asyncio.to_thread(
                    self._duplicate_reason,
                    context, reviewed_body, preferences, self.tasks.now(),
                    purpose=data.get("purpose"), contact_id=contact_id,
                    origin=origin or diagnostic_origin,
                    administrator_test=data.get("administrator_test") is True,
                )
                if matched_dedup is not None:
                    allowed = False
                    post_review_skip_reason = "duplicate"
                    post_review_dedup_reason = matched_dedup
        effective_body = (
            reviewed_final[0] if (allowed and reviewed_final is not None) else (row["body"] or "")
        )
        pending_reaction_intent = data.get("pending_reaction_intent") if isinstance(data.get("pending_reaction_intent"), str) else None
        diagnostic_image = data.get("diagnostic_image") is True
        offered = None
        if allowed and pending_reaction_intent:
            try:
                if await asyncio.to_thread(
                    self._reaction_available, context, contact_id, diagnostic=diagnostic_image,
                ):
                    offered = await self.semantics.reactions.select_for_contact(
                        context,
                        pending_reaction_intent,
                        reply_text=effective_body,
                        diagnostic=diagnostic_image,
                    )
            except (TaskError, ValueError, OSError):
                offered = None
        if allowed and diagnostic_image and pending_reaction_intent and offered is None:
            raise TaskError("proactive_diagnostic_image_unavailable",
                            "no authorized reaction image matched the diagnostic intent")
        diagnostic_generated = data.get("diagnostic_generated_image") is True
        generation = generated = None
        outfit_event = (origin or {}).get("outfit_event")
        if allowed and outfit_event is not None:
            generated = await self._outfit_attachment(context, outfit_event)
        elif allowed and data.get("pending_image_prompt"):
            media_hints = data.get("media_hints") if isinstance(data.get("media_hints"), dict) else {}
            pending_visual_worthy = (
                media_hints.get("visual_worthy")
                if type(media_hints.get("visual_worthy")) is bool
                else (
                    media_hints.get("visual_scene_worthy")
                    if type(media_hints.get("visual_scene_worthy")) is bool
                    else None
                )
            )
            generation, generated = await self.images.generate(
                run, contact_id, data["pending_image_prompt"], data["image_selection_seed"],
                diagnostic=diagnostic_generated,
                subject_mode=data.get("pending_image_subject_mode"),
                thought_text=data.get("thought_summary") or "",
                body_text=effective_body,
                purpose=data.get("purpose") or "",
                visual_worthy=pending_visual_worthy,
            )
        send = allowed and (not diagnostic_generated or generated is not None)
        operation = OperationRef("save-" + run.task.task_id, JUDGE_KIND, context.scope,
                                 VersionRef(contact_id, 1), run.task.task_id)
        final_body = row["body"] or ""

        def _commit_judged_contact_sync():
            nonlocal allowed, send, generated, final_body, post_review_skip_reason, post_review_dedup_reason
            # Run read-only dependency validation, preference checks, and history
            # dedup scans outside StorageRuntime._lock before opening the write txn.
            pre_at = self.tasks.now()
            with validation_batch(self.runtime, pre_at):
                task_record = run.validate()
                pre_row = self.runtime.read_one(
                    """SELECT body, payload_hash, record_json, operation_id FROM proactive_contacts
                    WHERE contact_id = ?""",
                    (contact_id,),
                )
                if pre_row is None:
                    raise TaskError("contact_judge_unavailable", "draft is no longer available")
                pre_document = json.loads(pre_row["record_json"])
                if (pre_document.get("decision") != "judge_pending"
                        or (pre_document.get("judge") or {}).get("task_id") != run.task.task_id):
                    raise TaskError("contact_judge_unavailable", "draft already has a resolved judgement")
                if allowed and pre_document.get("administrator_test") is not True and reminder_voice_marker(origin) is None:
                    live_prefs = require(self.preferences.read(context, observed_at=pre_at))
                    if live_prefs.master_disabled() or (
                        origin is not None and live_prefs.automatic_reason()
                    ):
                        allowed = False
                        send = False
                        post_review_skip_reason = "proactive_disabled"
                        generated = None
                pre_body = pre_row["body"] or ""
                if allowed and reviewed_final is not None:
                    reviewed_body_text, _reviewed_segments = reviewed_final
                    matched_dedup = self._duplicate_reason(
                        context, reviewed_body_text, preferences, self.tasks.now(),
                        purpose=pre_document.get("purpose"), contact_id=contact_id,
                        origin=origin or diagnostic_origin,
                        administrator_test=pre_document.get("administrator_test") is True,
                    )
                    if matched_dedup is not None:
                        allowed = False
                        post_review_skip_reason = "duplicate"
                        post_review_dedup_reason = matched_dedup
                elif allowed and pre_body:
                    matched_dedup = self._duplicate_reason(
                        context, pre_body, preferences, self.tasks.now(),
                        purpose=pre_document.get("purpose"), contact_id=contact_id,
                        origin=origin or diagnostic_origin,
                        administrator_test=pre_document.get("administrator_test") is True,
                    )
                    if matched_dedup is not None:
                        allowed = False
                        post_review_skip_reason = "duplicate"
                        post_review_dedup_reason = matched_dedup
                reaction_allowed = (
                    allowed and offered is not None and bool(pending_reaction_intent)
                    and self._reaction_available(context, contact_id, diagnostic=diagnostic_image)
                )

            with self.runtime.transaction() as connection:
                now_at = self.tasks.now()
                with validation_batch(self.runtime, now_at):
                    current = connection.execute("""SELECT body, payload_hash, record_json, operation_id FROM proactive_contacts
                        WHERE contact_id = ?""", (contact_id,)).fetchone()
                    if current is None:
                        raise TaskError("contact_judge_unavailable", "draft is no longer available")
                    document = json.loads(current["record_json"])
                    if (document.get("decision") != "judge_pending"
                            or (document.get("judge") or {}).get("task_id") != run.task.task_id):
                        raise TaskError("contact_judge_unavailable", "draft already has a resolved judgement")
                    reply_changed = False
                    if allowed and reply_fingerprint is not None:
                        _, current_fingerprint = self.history.native_turn_replies(context, same_turn_id, now_at)
                        reply_changed = current_fingerprint != reply_fingerprint
                        if reply_changed:
                            allowed = False
                            post_review_skip_reason = "reply_changed_during_review"
                            generated = None
                        elif send:
                            document["reviewed_turn_reply"] = {
                                "turn_id": same_turn_id, "fingerprint": reply_fingerprint,
                            }
                    document.pop("pending_reaction_intent", None)
                    document.pop("pending_expression_review", None)
                    document.pop("pending_image_prompt", None)
                    document.pop("pending_image_subject_mode", None)
                    document.pop("image_selection_seed", None)
                    document.pop("judge_rewrite_guard", None)
                    reaction = None
                    if allowed and offered is not None and pending_reaction_intent and reaction_allowed:
                        try:
                            if self._reaction_available(context, contact_id, diagnostic=diagnostic_image):
                                with self.runtime.transaction():
                                    issued_at = self.tasks.now()
                                    evidence = tuple(source_from_document(ref) for ref in document.get("sources", ()))
                                    image = self.semantics.reactions.contact_image(context, contact_id, offered, issued_at,
                                        publish=True, evidence=evidence)
                                    reaction = {**offered, "intent": pending_reaction_intent, "issued_at": issued_at,
                                                "manifest": image_manifest(image)}
                        except (TaskError, ValueError, OSError):
                            reaction = None
                    if allowed and diagnostic_image and pending_reaction_intent and reaction is None:
                        raise TaskError("proactive_diagnostic_image_unavailable",
                                        "the authorized image changed or could not be sealed for delivery")
                    body_text = current["body"] or ""
                    payload_hash = current["payload_hash"]
                    if allowed and reviewed_final is not None:
                        body_text, reviewed_segments = reviewed_final
                        document["parts"] = [{"text": text, "payload_hash": manifest_hash(text, ())}
                                             for text in reviewed_segments]
                        payload_hash = manifest_hash(body_text, ())
                        if isinstance(document.get("voice"), dict) and document.get("voice_language", "zh") == "zh":
                            speech = re.sub(r"\s+", " ",
                                strip_voice_markup(strip_internal_expression_protocol(body_text))).strip()
                            if speech and len(speech) <= 2000:
                                document["voice"] = {**document["voice"], "speech": speech}
                            else:
                                document.pop("voice", None)
                    if not allowed and post_review_skip_reason is not None:
                        send = False
                        body_text = ""
                        payload_hash = manifest_hash("", ())
                        document["parts"] = []
                        document.pop("voice", None)
                        document.pop("reaction", None)
                        reaction = None
                        if post_review_dedup_reason is not None:
                            document["dedup_reason"] = post_review_dedup_reason
                    final_body = body_text
                    if send and (generated is not None or reaction is not None):
                        original_parts = self._part_documents({"body": body_text, "payload_hash": payload_hash}, document)
                        segments = tuple(part["text"] for part in original_parts)
                        payload_hash = self._seal_parts(document, body_text, segments, generated=generated, reaction=reaction)
                    if generation is not None:
                        document["image_generation"] = generation
                    document["decision"] = "send" if send else "skip"
                    document["judge"] = {**judge, "state": "resolved",
                                         "decision": "drop" if reply_changed else decision,
                                         "score": 0 if reply_changed else score,
                                         "reason": "普通回复在终审期间又发出了新分段，本稿判定已过期" if reply_changed else reason,
                                         "allowed": judge_allowed and review_failure is None and not reply_changed,
                                         "cached": False,
                                         "category": category, "rewritten": bool(allowed and rewrite_applied),
                                         "attempt_id": run.claim.attempt_id,
                                         "model_call_id": model_call_id or None,
                                         "failure": review_failure or passthrough_failure,
                                         **({"passthrough": True} if passthrough_failure else {}),
                                         **({"prescreen_engine": prescreen_engine} if prescreen_engine else {})}
                    document["skip_reason"] = ((post_review_skip_reason or "persona_review") if not allowed else
                                               generation["code"] if not send and generation is not None else None)
                    if task_record.effect != "unknown":
                        run.begin_effect()
                    provenance = document.get("news_provenance")
                    parameters = ([document["request_hash"], payload_hash, provenance, document["sources"],
                                   document["source_hashes"]] if provenance is not None
                                  else [run.task.spec.request_ref, judge["signature"]])
                    require(self.operations.reserve(operation,
                        parameter_hash=digest(parameters), observed_at=self.tasks.now()))
                    connection.execute("""UPDATE proactive_contacts
                        SET body=?, record_json=?, payload_hash=?, operation_id=? WHERE contact_id=?""",
                        (body_text, encode(document), payload_hash,
                         operation.operation_id if provenance is not None else current["operation_id"], contact_id))
                    require(self.operations.transition(operation.operation_id, expected_state=OperationState.ACCEPTED,
                        next_state=OperationState.COMPLETED, observed_at=self.tasks.now()))
                    if not send:
                        self._release_open_loop_in_tx(connection, origin)
                    if send:
                        self._renew_open_loop_in_tx(connection, origin, self.tasks.now())
                        require(self.delivery.queue(self._part_request(contact_id, context, document, 0,
                            datetime.fromisoformat(document["opened_at"]))))
                        if document.get("emotional_spill_used"):
                            self._mark_emotional_spill_emitted(context, self.tasks.now())
                    run.record_operation(operation.operation_id)

        await asyncio.to_thread(_commit_judged_contact_sync)
        self.notify()
        # Memory push happens AFTER platform delivery confirmation in
        # ``push_delivered_contact`` (invoked from ``application._mark_contact_sent``).
        return TaskResult("succeeded", effect="committed", result_ref=contact_id,
                          operation_id=operation.operation_id, receipt_ref=operation.operation_id)

    _PASSTHROUGH_BLOCKED_FAILURES = frozenset({
        "proactive_disabled",
        "contact_conversation_changed",
        "superseded_by_user_input",
        "contact_source_changed",
        "contact_source_scope",
        "source_audience_mismatch",
        "delivery_history_invalid",
        "delivery_history_changed",
        "delivery_history_unproven",
        "contact_judge_history_unavailable",
        "contact_persona_changed",
        "contact_judge_persona_unavailable",
    })

    def _refresh_task_context(self, context, at):
        """Re-resolve actor ``policy_revision`` when unrelated installation grants bumped it."""
        if context is None or self.tasks is None:
            return context
        if self.tasks.authorize_context(context, action=GROUP, observed_at=at).is_success:
            return context
        identity_dir = getattr(self.tasks, "identity", None)
        resolve_fn = getattr(identity_dir, "resolve_authenticated", None)
        if not callable(resolve_fn):
            return None
        resolved = resolve_fn(context.actor.principal, observed_at=at)
        if not resolved.is_success:
            return None
        fresh_actor = resolved.unwrap()
        if fresh_actor.subject != context.actor.subject:
            return None
        refreshed = replace(context, actor=fresh_actor)
        if refreshed.key != context.key:
            return None
        if not self.tasks.authorize_context(refreshed, action=GROUP, observed_at=at).is_success:
            return None
        return refreshed

    def release_judged_passthrough(self, origin_key, contact_id, context, *, failure, reason, at):
        """Gracefully release a normal sealed draft when its judge task expired or was interrupted.

        High-risk purposes (official alerts, repair), tampered sources/histories,
        user-superseded windows, expired opportunities, disabled proactive switches,
        and duplicate bodies are strictly withheld.
        """
        if failure in self._PASSTHROUGH_BLOCKED_FAILURES:
            return False
        live_context = self._refresh_task_context(context, at)
        if live_context is None or live_context.key != origin_key:
            return False
        with self.runtime.transaction() as connection:
            current = connection.execute(
                "SELECT origin_key, body, payload_hash, record_json FROM proactive_contacts WHERE contact_id = ?",
                (contact_id,),
            ).fetchone()
            if current is None or current["origin_key"] != origin_key:
                return False
            try:
                document = json.loads(current["record_json"])
            except (TypeError, ValueError):
                return False
            if not isinstance(document, dict) or document.get("decision") != "judge_pending":
                return False
            if document.get("interrupted_at"):
                return False
            try:
                opened_at = datetime.fromisoformat(document["opened_at"])
                expires_at = datetime.fromisoformat(document["expires_at"])
            except (KeyError, TypeError, ValueError):
                return False
            if at >= expires_at or expires_at <= opened_at:
                return False
            body_text = current["body"] or ""
            origin = document.get("automatic_origin")
            reminder_marker = reminder_voice_marker(origin)
            initial_reminder = reminder_marker is not None and reminder_marker.get("kind") == "reminder_due"
            is_admin_test = document.get("administrator_test") is True
            coordinator, linked_group, pass_peers = self._suppression_contexts(live_context, at=at)
            if not initial_reminder and (
                contact_window_input_changed(self.runtime, live_context, document)
                or contact_group_input_changed(
                    self.runtime, live_context, document, peers=pass_peers, coordinator=coordinator,
                )
            ):
                return False
            interaction_doc = document.get("interaction")
            if (
                not is_admin_test
                and not initial_reminder
                and self.history is not None
                and isinstance(interaction_doc, dict)
                and "latest_input" in interaction_doc
            ):
                try:
                    if len(pass_peers) > 1 or linked_group is not None:
                        live_inter = coordinator.group_interaction(
                            live_context, pass_peers, at=at, history=self.history, action=GROUP,
                            exclude_contact_id=contact_id,
                        )
                    else:
                        live_inter = self.history.interaction(
                            live_context, at, action=GROUP, exclude_contact_id=contact_id,
                        )
                except TaskError:
                    return False
                if interaction_latest_input_changed(live_inter, interaction_doc):
                    return False
            is_official_alert = isinstance(origin, dict) and "official_alert_event" in origin
            if not body_text.strip() or is_official_alert or document.get("purpose") == "repair":
                return False
            try:
                refs = tuple(source_from_document(item) for item in document.get("sources", ()))
                records = self._records(live_context, refs, at, hashes=tuple(document.get("source_hashes", ())))
            except TaskError:
                return False
            if any(record.reference.owner == OFFICIAL_ALERT_SOURCE_OWNER for record in records):
                return False
            if not is_admin_test:
                try:
                    if document.get("history") is not None:
                        if self.history is None:
                            return False
                        self.history.read(document["history"], live_context, at, action=GROUP)
                    if document.get("dialogue_history") is not None:
                        if self.history is None:
                            return False
                        self.history.conversation.read(document["dialogue_history"], live_context, at)
                    if document.get("last_reply") is not None:
                        if self.history is None:
                            return False
                        self.history.verify_reply(document["last_reply"], live_context, at)
                except TaskError:
                    return False
            presentation = text_policy(document.get("presentation_settings") or {})
            if presentation.forbidden_word_guard(body_text, scope_kind=live_context.scope.kind.value) is not None:
                return False
            parts = self._part_documents(current, document)
            segments = tuple(part["text"] for part in parts if isinstance(part.get("text"), str))
            review_job = type("_PassthroughJob", (), {
                "last_reply": document.get("last_reply"),
                "interaction": document.get("interaction"),
                "automatic_origin": origin,
            })()
            if self._dangling_after_own_reply(review_job, segments):
                return False
            if not is_admin_test and reminder_marker is None:
                pref_res = self.preferences.read(live_context, observed_at=at)
                if not pref_res.is_success:
                    return False
                prefs = pref_res.unwrap()
                if prefs.master_disabled() or (origin is not None and prefs.automatic_reason()):
                    return False
                matched_dedup = self._duplicate_reason(
                    live_context, body_text, prefs, at,
                    purpose=document.get("purpose"), contact_id=contact_id,
                    origin=origin or document.get("diagnostic_origin"),
                    administrator_test=False,
                )
                if matched_dedup is not None:
                    return False
            existing_judge = document.get("judge") if isinstance(document.get("judge"), dict) else {}
            document.pop("pending_reaction_intent", None)
            document.pop("pending_expression_review", None)
            document.pop("pending_image_prompt", None)
            document.pop("pending_image_subject_mode", None)
            document.pop("image_selection_seed", None)
            document.pop("judge_rewrite_guard", None)
            document["decision"] = "send"
            document["skip_reason"] = None
            document["judge"] = {
                **existing_judge,
                "state": "resolved",
                "decision": "send",
                "score": 70,
                "allowed": True,
                "reason": reason,
                "failure": failure,
                "passthrough": True,
                "cached": False,
            }
            connection.execute(
                "UPDATE proactive_contacts SET record_json = ? WHERE contact_id = ?",
                (encode(document), contact_id),
            )
            self._renew_open_loop_in_tx(connection, origin, at)
            require(self.delivery.queue(self._part_request(
                contact_id, live_context, document, 0, opened_at,
            )))
        self.notify()
        return True

    _EMOTIONAL_SPILL_EXCLUDED_PURPOSES = frozenset({
        "news", "official_alert", "reminder", "environment", "repair",
    })

    def _emotional_spill_for_contact(self, context, *, purpose, source_origin, administrator_test, at):
        """Return ``(signal, round_guidance)`` for eligible private contacts (0 system-prefix impact)."""
        if administrator_test or purpose in self._EMOTIONAL_SPILL_EXCLUDED_PURPOSES:
            return None, ""
        if isinstance(source_origin, dict) and any(
            key in source_origin for key in ("news_event", "official_alert_event", "reminder_event")
        ):
            return None, ""
        try:
            from companion_v2.relationships.affect_dynamics import emotional_spill_context_for

            signal = emotional_spill_context_for(self.runtime, context, at)
        except Exception:
            return None, ""
        if not signal.active or not signal.owner_chat_hint:
            return signal, ""
        return signal, "【轻柔情绪外溢参考】" + signal.owner_chat_hint

    def _mark_emotional_spill_emitted(self, context, at):
        try:
            from companion_v2.relationships.affect_dynamics import AffectDynamicsStore, pair_from_context

            pair = pair_from_context(context)
            if pair is None:
                return
            role_id, user_key, bot_id = pair
            AffectDynamicsStore(self.runtime).mark_spill_emitted(role_id, user_key, at=at, bot_id=bot_id)
        except Exception:
            pass

    def _remember_pushed_contact(self, contact_id: str) -> None:
        self._pushed_contact_ids[contact_id] = None
        self._pushed_contact_ids.move_to_end(contact_id)
        while len(self._pushed_contact_ids) > _PUSHED_CONTACT_CACHE_MAX:
            self._pushed_contact_ids.popitem(last=False)

    def _forget_pushed_contact(self, contact_id: str) -> None:
        self._pushed_contact_ids.pop(contact_id, None)

    async def push_delivered_contact(self, delivery_id):
        """Push a confirmed proactive contact to external memory once per ``contact_id``.

        All SQLite reads and writes run on a worker thread via ``asyncio.to_thread`` so
        post-delivery memory sync never blocks the main event loop.
        """
        def _load_contact_sync():
            delivered = self.runtime.read_one(
                "SELECT * FROM background_deliveries WHERE delivery_id = ?",
                (delivery_id,),
            )
            if delivered is None or delivered["owner"] != GROUP or delivered["state"] != "delivered":
                return None
            original = DeliveryRequest.restore(delivered["request_json"])
            contact_id = original.source_ref
            row = self.runtime.read_one(
                "SELECT * FROM proactive_contacts WHERE contact_id = ?",
                (contact_id,),
            )
            if row is None or row["origin_key"] != original.context.key:
                return None
            data = json.loads(row["record_json"])
            if data.get("decision") != "send":
                return None
            is_private = original.context.scope.kind is ScopeKind.PRIVATE
            if original.sequence == original.part_count - 1:
                self._consume_morning_rest_backlog(
                    original.context,
                    data,
                    contact_id=contact_id,
                    delivery_id=delivery_id,
                )
            if data.get("memory_pushed_at"):
                return ("already_pushed", contact_id)
            body = (row["body"] or "").strip()
            if not body:
                voice = data.get("voice")
                if isinstance(voice, dict) and isinstance(voice.get("speech"), str):
                    body = voice["speech"].strip()
            if not body:
                return None
            user_name = resolve_push_user_name(self.runtime, original.context, at=self.tasks.now()) if is_private else ""
            return ("push", original.context, contact_id, body, data.get("purpose"), user_name)

        def _mark_pushed_sync(contact_id: str, pushed_at: str) -> None:
            with self.runtime.transaction() as connection:
                connection.execute(
                    """UPDATE proactive_contacts
                       SET record_json = json_set(record_json, '$.memory_pushed_at', ?)
                       WHERE contact_id = ?""",
                    (pushed_at, contact_id),
                )

        try:
            loaded = await asyncio.to_thread(_load_contact_sync)
            if loaded is None:
                return False
            if loaded[0] == "already_pushed":
                self._remember_pushed_contact(loaded[1])
                return False
            _, context, contact_id, body, purpose, user_name = loaded
            if contact_id in self._pushed_contact_ids:
                self._remember_pushed_contact(contact_id)
                return False
            self._remember_pushed_contact(contact_id)
            try:
                await self._push_contact(context, contact_id, body, purpose, user_name=user_name)
            except Exception as error:
                self._forget_pushed_contact(contact_id)
                logger.warning("V2 post-delivery proactive memory push failed contact=%s error_type=%s",
                               contact_id, type(error).__name__)
                return False
            try:
                pushed_at = stamp(self.tasks.now())
                await asyncio.to_thread(_mark_pushed_sync, contact_id, pushed_at)
            except Exception:
                pass
            return True
        except Exception as error:
            logger.warning("V2 post-delivery proactive memory push skipped delivery=%s error_type=%s",
                           delivery_id, type(error).__name__)
            return False

    async def _push_contact(self, context, contact_id, body, purpose, *, user_name=None):
        """把刚排进投递的主动消息推给对外表达记忆的一方；失败不影响这次投递。

        身份取自 ``contact_id``（它本来就是 ``digest(task_id)`` 的持久身份）：同一条
        草稿无论被重放几次，牢插件看到的都是同一个 ``memory_id``。
        """

        scope = context.scope
        now = self.tasks.now()
        synthetic_session_id = "private_companion_v2:proactive:" + (
            scope.native_scope_id or scope.conversation_id or "role"
        )
        is_private = scope.kind is ScopeKind.PRIVATE
        is_group = scope.kind is ScopeKind.GROUP
        _owner_bot_id, bot_identity_meta = push_bot_identity_metadata(scope)
        role_id = sanitize_memory_push_id(getattr(getattr(context.role_binding, "role", None), "subject_id", None))
        user_id = sanitize_memory_push_id(scope.native_scope_id) if is_private else ""
        group_id = sanitize_memory_push_id(scope.native_scope_id) if is_group else ""
        if user_name is None:
            user_name = (
                await asyncio.to_thread(resolve_push_user_name, self.runtime, context, at=now)
                if is_private else ""
            )
        metadata = [
            ("event_type", "proactive_message"),
            ("action_label", "主动群聊" if is_group else "主动私聊"),
            ("purpose", purpose or ""),
            ("contact_id", contact_id),
            ("synthetic_session_id", synthetic_session_id),
            # 牢插件用这段正文写它自己的可见时间线，必须是真正发出去的那句话。
            ("clean_visible_text", body),
            ("query_anchors", ["主动消息", "主动私聊", "刚才主动说了什么", "最近主动联系"]),
            *bot_identity_meta,
        ]
        if role_id:
            metadata.append(("role_id", role_id))
        if user_id:
            metadata.append(("user_id", user_id))
        if user_name:
            metadata.append(("user_name", user_name))
        if group_id:
            metadata.append(("group_id", group_id))
        record = MemoryPushRecord(
            memory_id=push_memory_id(PUSH_PROACTIVE_MESSAGE, "proactive", contact_id),
            content=f"我主动说过：{body}",
            kind=PUSH_PROACTIVE_MESSAGE,
            scope=_push_scope(scope.kind),
            # 领域层保留合成会话标识作为审计退路；宿主适配层（AstrBotMemoryPush）会按
            # ScopeRef 自动规范化为真实原生 UMO（{platform}:FriendMessage:{session_id}）。
            session_id=synthetic_session_id,
            platform=scope.platform,
            occurred_at=now.isoformat(),
            tags=("proactive", "proactive_message", "bot_action"),
            metadata=tuple(metadata),
            confidence=0.92,
            importance=0.58,
            context=context,
            visibility="private_pair" if is_private else "",
        )
        await push_memory(self.memory_push, record)

    def outstanding_judgements(self, *, limit=8):
        """Sealed drafts waiting for their judgement, oldest first."""
        return self.runtime.read_all("""SELECT c.contact_id, c.origin_key, c.record_json AS contact_record,
              t.task_id AS judge_task_id, t.state AS judge_state, t.record_json AS judge_record,
              t.generation AS judge_generation, t.deadline_at AS judge_deadline_at
            FROM proactive_contacts c LEFT JOIN execution_tasks t
              ON t.task_id = json_extract(c.record_json, '$.judge.task_id')
            WHERE json_extract(c.record_json, '$.decision') = 'judge_pending'
            ORDER BY c.created_at, c.contact_id LIMIT ?""", (limit,))

    @outcome
    def delivery_text(self, request, at):
        row, data, voice, poke, parts = self._draft(request, at)
        reminder_marker = reminder_voice_marker(data.get("automatic_origin"))
        explicit_reminder = reminder_marker is not None
        initial_reminder = explicit_reminder and reminder_marker["kind"] == "reminder_due"
        coordinator, _rg, delivery_peers = self._suppression_contexts(request.context, at=at)
        if data.get("interrupted_at") or (
                not initial_reminder and (
                    contact_window_input_changed(self.runtime, request.context, data)
                    or contact_group_input_changed(
                        self.runtime, request.context, data, peers=delivery_peers, coordinator=coordinator,
                    )
                )):
            raise TaskError("contact_conversation_changed", "new private input superseded the contact delivery")
        opened_at = datetime.fromisoformat(data["opened_at"])
        if (request.deadline_at != datetime.fromisoformat(data["expires_at"])
                or request.not_before < opened_at or request.not_before >= request.deadline_at
                or at >= request.deadline_at):
            raise TaskError("opportunity_not_current", "delivery is outside its original opportunity")
        if request.sequence == 0:
            if request.not_before != datetime.fromisoformat(data["opened_at"]):
                raise TaskError("contact_delivery_changed", "first contact part must retain its original opening time")
            reviewed = data.get("reviewed_turn_reply")
            if reviewed is not None:
                if self.history is None:
                    raise TaskError("contact_judge_history_unavailable", "native reply history is unavailable")
                _, current_fingerprint = self.history.native_turn_replies(request.context, reviewed["turn_id"], at)
                if current_fingerprint != reviewed["fingerprint"]:
                    raise TaskError("contact_duplicate", "the ordinary reply changed after the deduplication review")
        else:
            previous_request = self._part_request(row["contact_id"], request.context, data,
                request.sequence - 1, datetime.fromisoformat(data["opened_at"]))
            previous = self.runtime.read_one("SELECT * FROM background_deliveries WHERE delivery_id = ?",
                                             (previous_request.delivery_id,))
            if previous is None or previous["state"] != "delivered":
                raise TaskError("contact_previous_part_unconfirmed", "a previous contact part has no delivery confirmation")
            gap = self._part_gap(data, parts[request.sequence]["text"] or parts[request.sequence - 1]["text"],
                                 row["contact_id"], request.sequence)
            earliest = datetime.fromisoformat(previous["delivered_at"]) + timedelta(seconds=gap)
            if request.not_before < earliest:
                raise TaskError("contact_part_spacing_changed", "contact part spacing is earlier than its sealed policy")
        administrator_test = data.get("administrator_test") is True
        if not administrator_test and not initial_reminder:
            from companion_v2.conversation.native_turns import foreground_busy
            rhythm = getattr(getattr(self, "schedule", None), "rhythm", None)
            busy = (
                coordinator.group_foreground_busy(delivery_peers, at=at, rhythm=rhythm)
                if len(delivery_peers) > 1
                else foreground_busy(self.runtime, request.context, at=at)
            )
            if busy:
                self._note_foreground_busy(request.context, at=at)
                raise TaskError("contact_conversation_changed", "a foreground reply is currently in flight")
            self._clear_foreground_busy_streak(request.context)
        delivery_burst_round = str(data.get("burst_round_origin_id") or "").strip()
        if not delivery_burst_round:
            origin_doc = data.get("automatic_origin")
            b_ev = origin_doc.get("burst_event") if isinstance(origin_doc, Mapping) else None
            b_par = b_ev.get("origin_contact_id") if isinstance(b_ev, Mapping) else None
            if isinstance(b_par, str) and b_par:
                delivery_burst_round = self._resolve_burst_round_origin_id(b_par)
        preferences = self._policy(request.context, data["purpose"], at,
                                   token=data["preference_token"], contact_id=row["contact_id"],
                                   administrator_test=administrator_test,
                                   explicit_reminder=explicit_reminder,
                                   burst_round_id=delivery_burst_round)
        self._continuity(request.context, data.get("history"), data.get("interaction"), data.get("automatic_origin"), at,
                         last_reply=data.get("last_reply"), dialogue_history=data.get("dialogue_history"),
                         diagnostic_origin=data.get("diagnostic_origin"),
                         diagnostic_role_instruction=data.get("diagnostic_role_instruction"),
                         exclude_contact_id=row["contact_id"])
        if data.get("diagnostic_origin") is not None:
            refs = tuple(source_from_document(item) for item in data.get("sources", ()))
            self._records(request.context, refs, at, hashes=tuple(data.get("source_hashes", ())))
        presentation = text_policy(data.get("presentation_settings") or {})
        if presentation.forbidden_word_guard(row["body"], scope_kind=request.context.scope.kind.value) is not None:
            raise TaskError("forbidden_word_blocked", "contact contains a configured forbidden word")
        if self._duplicate(request.context, row["body"], preferences, at,
                purpose=data["purpose"], contact_id=row["contact_id"],
                origin=data.get("automatic_origin") or data.get("diagnostic_origin"),
                administrator_test=administrator_test):
            raise TaskError("contact_duplicate", "another confirmed or unresolved contact already uses this text")
        if (request.sequence == 0 and not administrator_test
                and data.get("automatic_origin") is not None
                and not is_cooldown_exempt_origin(data.get("automatic_origin"))):
            cooldown = cross_trigger_cooldown(preferences, data.get("automatic_origin"))
            peer_cooldown_hit = any(
                self.other_contact_sent_since(
                    peer, row["created_at"], at, exclude_contact_id=row["contact_id"], cooldown=cooldown,
                )
                for peer in delivery_peers
            )
            if peer_cooldown_hit:
                raise TaskError("contact_recent_cooldown",
                                "another proactive contact was recently delivered within cooldown")
        part_text = parts[request.sequence]["text"]
        image_sequence = data.get("image_sequence", len(parts) - 1)
        last_text_sequence = len(parts) - 1
        if not parts[last_text_sequence]["text"].strip():
            last_text_sequence -= 1
        if request.sequence != last_text_sequence:
            voice = poke = None
        generated = data.get("generated_image")
        if generated is not None and request.sequence == image_sequence:
            outfit_event = (data.get("automatic_origin") or {}).get("outfit_event")
            image = (self.schedule.outfit_events.image(request.context, outfit_event, at) if outfit_event
                     else self.images.read(request.context, generated))
            if image_manifest(image) != generated["manifest"]:
                raise TaskError("contact_image_changed", "the original proactive image changed before delivery")
            return DeliveryContent(part_text, (image,), voice=voice, poke=poke)
        reaction = data.get("reaction")
        # A confirmed reaction may start its cooldown before the text parts are sent.
        if reaction is not None and request.sequence <= image_sequence:
            if not self._reaction_available(request.context, row["contact_id"],
                    diagnostic=data.get("diagnostic_image") is True):
                raise TaskError("reaction_unavailable", "selected proactive reaction is no longer allowed")
            image = self.semantics.reactions.contact_image(request.context, row["contact_id"], reaction,
                datetime.fromisoformat(reaction["issued_at"]),
                evidence=tuple(source_from_document(ref) for ref in data["sources"]))
            if image_manifest(image) != reaction["manifest"]:
                raise TaskError("reaction_changed", "selected proactive reaction no longer matches its original")
            if request.sequence == image_sequence:
                return DeliveryContent(part_text, (image,), voice=voice, poke=poke)
        if voice is not None or poke is not None:
            return DeliveryContent(part_text, (), voice=voice, poke=poke)
        return part_text

    def prefetch_history(self, requests, context, at):
        """Batch-load contacts, operations, archived source provenance, and native dialogue for historical reads."""
        from companion_v2.conversation.native_history import prefetch_references as prefetch_native_references
        from companion_v2.sources.dependencies import active_validation_batch
        from companion_v2.sources.repositories import SCOPE_COLUMNS
        from companion_v2.storage.repositories import _operation_from_row

        batch = active_validation_batch(self.runtime, at)
        if batch is None or not batch.active or not requests:
            return
        in_chunk = 400
        contacts_map = batch.extras.setdefault("proactive.contacts", {})
        contacts_loaded = batch.extras.setdefault("proactive.contacts_loaded", set())
        missing_contacts = tuple(dict.fromkeys(
            req.source_ref for req in requests
            if req.owner == GROUP and isinstance(req.source_ref, str) and req.source_ref not in contacts_loaded
        ))
        loaded_contacts = []
        if missing_contacts:
            for start in range(0, len(missing_contacts), in_chunk):
                chunk = missing_contacts[start:start + in_chunk]
                marks = ",".join("?" for _ in chunk)
                for row in self.runtime.read_all(
                    f"SELECT * FROM proactive_contacts WHERE contact_id IN ({marks})",
                    chunk,
                ):
                    contacts_map[row["contact_id"]] = row
                    loaded_contacts.append(row)
            contacts_loaded.update(missing_contacts)

        if not loaded_contacts:
            return

        ops_map = batch.extras.setdefault("proactive.operations", {})
        ops_loaded = batch.extras.setdefault("proactive.operations_loaded", set())
        missing_ops = tuple(dict.fromkeys(
            row["operation_id"] for row in loaded_contacts
            if row["operation_id"] and row["operation_id"] not in ops_loaded
        ))
        if missing_ops:
            for start in range(0, len(missing_ops), in_chunk):
                chunk = missing_ops[start:start + in_chunk]
                marks = ",".join("?" for _ in chunk)
                for op_row in self.runtime.read_all(
                    f"SELECT * FROM operations WHERE operation_id IN ({marks})",
                    chunk,
                ):
                    ops_map[op_row["operation_id"]] = _operation_from_row(op_row, replayed=False)
            ops_loaded.update(missing_ops)

        archived_rows = batch.extras.setdefault("sources.archived_rows", {})
        archived_ids = batch.extras.setdefault("sources.archived_prefetched_ids", set())
        contact_data_map = batch.extras.setdefault("proactive.contact_data", {})
        missing_source_ids = []
        native_obs_ids = []
        for row in loaded_contacts:
            try:
                data = json.loads(row["record_json"])
            except (TypeError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            contact_data_map[row["contact_id"]] = data
            for raw_ref in data.get("sources") or ():
                if isinstance(raw_ref, dict):
                    sid = raw_ref.get("source_id")
                    if isinstance(sid, str) and sid and sid not in archived_ids:
                        missing_source_ids.append(sid)
            last_reply = data.get("last_reply")
            if isinstance(last_reply, dict) and last_reply.get("kind") == "native_reply":
                oid = last_reply.get("observation_id")
                if isinstance(oid, str) and oid:
                    native_obs_ids.append(oid)
            dialogue = data.get("dialogue_history")
            if isinstance(dialogue, dict):
                for ref in dialogue.get("references") or ():
                    if isinstance(ref, dict) and ref.get("kind") in ("native_input", "native_reply"):
                        oid = ref.get("observation_id")
                        if isinstance(oid, str) and oid:
                            native_obs_ids.append(oid)

        if native_obs_ids or missing_source_ids:
            prefetch_native_references(
                self.runtime,
                native_obs_ids,
                context,
                at,
                historical=True,
                extra_source_ids=missing_source_ids,
            )

    def _draft(self, request, at, *, historical=False):
        def authorize(action):
            if historical and self.history is not None:
                self.history._authorize(request.context, action, at)
            else:
                require(self.tasks.authorize_context(request.context, action=action, observed_at=at))

        authorize(GROUP)
        batch = None
        draft_cache = None
        draft_key = None
        if historical:
            from companion_v2.sources.dependencies import active_validation_batch
            batch = active_validation_batch(self.runtime, at)
            if batch is not None and batch.active:
                draft_cache = batch.extras.setdefault("proactive.validated_drafts", {})
                draft_key = (request.source_ref, request.context.key)
                cached_draft = draft_cache.get(draft_key)
                if cached_draft is not None:
                    row, data, voice, poke, parts = cached_draft
                    if (request.owner != GROUP or request.logical_key != row["contact_id"]
                            or row["origin_key"] != request.context.key):
                        raise TaskError("contact_draft_unavailable", "delivery must retain its original contact draft and authority")
                    if (request.part_count != len(parts) or request.sequence >= len(parts)
                            or request.payload_hash != parts[request.sequence]["payload_hash"]):
                        raise TaskError("contact_delivery_changed", "delivery must retain its original contact part")
                    return row, data, voice, poke, parts
        if (batch is not None and batch.active
                and request.source_ref in batch.extras.get("proactive.contacts_loaded", ())):
            row = batch.extras.get("proactive.contacts", {}).get(request.source_ref)
        else:
            row = self.runtime.read_one("SELECT * FROM proactive_contacts WHERE contact_id = ?", (request.source_ref,))
        if (row is None or request.owner != GROUP or request.logical_key != row["contact_id"]
                or row["origin_key"] != request.context.key):
            raise TaskError("contact_draft_unavailable", "delivery must retain its original contact draft and authority")
        cached_data = (
            batch.extras.get("proactive.contact_data", {}).get(row["contact_id"])
            if (batch is not None and batch.active) else None
        )
        data = cached_data if cached_data is not None else json.loads(row["record_json"])
        try:
            # A damaged presentation plan is an unavailable draft, never a silent
            # downgrade to text: the recipient either gets the sealed plan or nothing.
            voice, poke = VoicePlan.parse(data.get("voice")), PokePlan.parse(data.get("poke"))
        except ValueError as error:
            raise TaskError("contact_draft_unavailable", "original contact voice or poke plan changed") from error
        reaction, generated = data.get("reaction"), data.get("generated_image")
        attachment = generated if generated is not None else reaction
        if (reaction is not None and generated is not None
                or attachment is not None and (not isinstance(attachment, dict)
                                                or not isinstance(attachment.get("manifest"), dict))
                or manifest_hash(row["body"], (attachment["manifest"],) if attachment else ()) != row["payload_hash"]):
            raise TaskError("contact_draft_unavailable", "original contact image manifest or body changed")
        if data["decision"] != "send":
            raise TaskError("contact_not_selected", "a skipped contact has no deliverable body")
        parts = self._part_documents(row, data)
        if (request.part_count != len(parts) or request.sequence >= len(parts)
                or request.payload_hash != parts[request.sequence]["payload_hash"]):
            raise TaskError("contact_delivery_changed", "delivery must retain its original contact part")
        if (batch is not None and batch.active
                and row["operation_id"] in batch.extras.get("proactive.operations_loaded", ())):
            operation = batch.extras.get("proactive.operations", {}).get(row["operation_id"])
            if operation is None:
                raise TaskError("operation_not_found", "operation does not exist")
        else:
            operation = require(self.operations.get(row["operation_id"]))
        if operation.state is not OperationState.COMPLETED:
            raise TaskError("contact_draft_unavailable", "draft publication has no completed local receipt")
        provenance = data.get("news_provenance")
        refs = tuple(source_from_document(ref) for ref in data["sources"])
        hashes = tuple(data["source_hashes"])
        if provenance is not None:
            if (data.get("purpose") != "news" or type(provenance) is not dict
                    or operation.parameter_hash != digest([data.get("request_hash"), row["payload_hash"],
                                                           provenance, data["sources"], data["source_hashes"]])):
                raise TaskError("contact_draft_unavailable", "original news provenance changed")
        if historical:
            # Historical reads inspect already-confirmed receipts: validate every
            # source via ``validate_archived_provenance`` (enforcing exact
            # identity, scope, audience, content hash, and explicit revocation)
            # instead of live TTL expiration or mutable owner guards so 5m/10m/45m
            # source TTLs and calendar revisions never erase delivered messages.
            if len(refs) != len(hashes):
                raise TaskError("contact_draft_unavailable", "original contact evidence changed")
            if provenance is not None:
                authorize("conversation.reply")
                if sum(ref.owner == NEWS_SOURCE_OWNER for ref in refs) != 1:
                    raise TaskError("contact_draft_unavailable", "original news evidence changed")
            for ref, content_hash in zip(refs, hashes):
                if ref.scope != request.context.scope:
                    raise TaskError("contact_source_scope", "contact evidence belongs to another window")
                require(self.sources.validate_archived_provenance(
                    ref,
                    recipient=request.context.actor.subject,
                    observed_at=at,
                    expected_content_hash=content_hash,
                ))
        else:
            self._records(request.context, refs, at, hashes=hashes)
        if data.get("last_reply") is not None:
            if self.history is None:
                raise TaskError("delivery_history_unavailable", "contact requires its original reply history")
            self.history.verify_reply(data["last_reply"], request.context, at, historical=historical)
        if data.get("dialogue_history") is not None:
            if self.history is None:
                raise TaskError("delivery_history_unavailable", "contact requires its original conversation history")
            self.history.conversation.read(data["dialogue_history"], request.context, at, historical=historical)
        if draft_cache is not None and draft_key is not None:
            draft_cache[draft_key] = (row, data, voice, poke, parts)
        return row, data, voice, poke, parts

    @outcome
    def history_text(self, request, at):
        _, data, voice, _, parts = self._draft(request, at, historical=True)
        # Pauses and expired opportunities govern future sends, not the truth of
        # a past receipt. Revoked evidence still applies via archived provenance.
        history = data.get("history")
        attachment = data.get("generated_image") or data.get("reaction")
        image_sequence = data.get("image_sequence", len(parts) - 1)
        manifests = (attachment["manifest"],) if attachment and request.sequence == image_sequence else ()
        image_caption = ""
        if manifests:
            raw_caption = (
                (data.get("image_generation") or {}).get("prompt")
                if isinstance(data.get("image_generation"), dict) else ""
            ) or (attachment.get("description") if isinstance(attachment, dict) else "") or ""
            if isinstance(raw_caption, str):
                image_caption = " ".join(raw_caption.split())[:120]
        last_text_sequence = len(parts) - 1
        if last_text_sequence > 0 and not parts[last_text_sequence]["text"].strip():
            last_text_sequence -= 1
        voice_speech = ""
        voice_mode = ""
        if voice is not None and request.sequence == last_text_sequence:
            voice_speech = voice.speech
            voice_mode = voice.delivery_mode
        return HistoricalText(
            parts[request.sequence]["text"],
            tuple(history["references"]) if history else (),
            manifests,
            voice_speech=voice_speech,
            voice_delivery_mode=voice_mode,
            image_caption=image_caption,
        )

    @property
    def active_handles(self):
        return ((self.runner.active_handles if self.runner else ())
                + (self.judge_runner.active_handles if self.judge_runner else ())
                + tuple("contact-invocation-" + str(id(t)) for t in self._invocations))

    def _delivery_row(self, task_id):
        rows = self._delivery_rows(task_id)
        return rows[-1] if rows else None

    def _delivery_rows(self, task_id):
        contact = self.runtime.read_one("SELECT contact_id FROM proactive_contacts WHERE task_id = ?", (task_id,))
        if contact is None:
            return ()
        return tuple(self.runtime.read_all("""SELECT * FROM background_deliveries
            WHERE owner = ? AND json_extract(request_json, '$.source_ref') = ?
            ORDER BY CAST(json_extract(request_json, '$.sequence') AS INTEGER), delivery_id""",
            (GROUP, contact["contact_id"])))

    @outcome
    def observe(self, context, task_id):
        """Authorized status only: a saved draft or platform acceptance is not delivery."""
        with self.runtime.read_snapshot():
            task = require(self.tasks.read(context, task_id))
            if task.spec.kind != CONTACT_KIND:
                raise TaskError("contact_task_required", "task does not belong to the contact worker")
            deliveries = self._delivery_rows(task_id)
            delivery = deliveries[-1] if deliveries else None
            contact = self.runtime.read_one("SELECT record_json FROM proactive_contacts WHERE task_id = ?", (task_id,))
            data = json.loads(contact["record_json"]) if contact is not None else {}
            judge = data.get("judge") or {}
            skip_reason = data.get("skip_reason")
            if data.get("decision") == "skip" and skip_reason is None:
                skip_reason = ("duplicate" if data.get("dedup_reason") else
                    "low_confidence" if data.get("silence_reason") else
                    "persona_review" if judge.get("allowed") is False else
                    ("persona_review" if data.get("presentation_reason") == "persona_judge"
                     else data.get("presentation_reason")) if data.get("presentation_reason") else
                    "model_decision" if data.get("decision") == "skip" else "unknown")
            expected_parts = len(data.get("parts") or ())
            states = [item["state"] for item in deliveries]
            if not deliveries:
                delivery_state = None
            elif expected_parts and len(deliveries) < expected_parts and states[-1] == "delivered":
                deadline = data.get("expires_at")
                expired = deadline is not None and self.tasks.now() >= (
                    deadline if isinstance(deadline, datetime) else datetime.fromisoformat(deadline))
                delivery_state = "partial" if expired or data.get("interrupted_at") else "pending"
            elif all(state == "delivered" for state in states) and (not expected_parts or len(deliveries) == expected_parts):
                delivery_state = "delivered"
            elif any(state in ("dispatched", "accepted", "unknown") for state in states):
                delivery_state = next(state for state in reversed(states) if state in ("dispatched", "accepted", "unknown"))
            elif "pending" in states:
                delivery_state = "pending"
            elif "delivered" in states:
                delivery_state = "partial"
            elif "failed" in states:
                delivery_state = "failed"
            else:
                delivery_state = "cancelled"
            router = getattr(self.delivery, "private_account_router", None)
            report = getattr(router, "rejection_report", None)
            route_rejections = [dict(item, delivery_id=row["delivery_id"])
                for row in deliveries for item in (report(row["delivery_id"]) if report else [])]
            model_task_ids = [task_id]
            plan_task_id = data.get("plan_task_id")
            if isinstance(plan_task_id, str) and plan_task_id:
                model_task_ids.append(plan_task_id)
            judge_task_id = judge.get("task_id")
            if isinstance(judge_task_id, str) and judge_task_id and judge_task_id not in model_task_ids:
                model_task_ids.append(judge_task_id)
            placeholders = ",".join("?" for _ in model_task_ids)
            model_rows = self.runtime.read_all(f"""SELECT task_id, state, actual_tokens, actual_cost,
                    input_tokens, cached_input_tokens, cache_creation_tokens, output_tokens,
                    reserved_tokens, reserved_cost, latency_ms, receipt_ref FROM model_calls
                WHERE task_id IN ({placeholders})""", tuple(model_task_ids))
            provider_calls = sum(row["state"] in ("dispatched", "generated", "unknown", "discarded")
                                 for row in model_rows)
            confirmed_calls = sum(row["actual_tokens"] is not None for row in model_rows)
            latency_values = [row["latency_ms"] for row in model_rows if row["latency_ms"] is not None]
            outstanding = tuple(row for row in model_rows
                                if row["actual_tokens"] is None and row["state"] in ("reserved", "dispatched", "unknown")
                                and not is_released(row["receipt_ref"]))
            model_metrics = {"provider_calls": provider_calls,
                "pending_reservations": sum(row["state"] == "reserved" for row in model_rows),
                "unknown_calls": sum(row["state"] == "unknown" for row in model_rows),
                "confirmed_calls": confirmed_calls,
                "tokens": sum(row["actual_tokens"] or 0 for row in model_rows),
                "cost_microusd": (sum(row["actual_cost"] or 0 for row in model_rows)
                    if any(row["actual_cost"] is not None for row in model_rows) else None),
                "held_tokens": sum(row["reserved_tokens"] for row in outstanding),
                "held_cost_microusd": sum(row["reserved_cost"] for row in outstanding),
                "avg_latency_ms": round(sum(latency_values) / len(latency_values)) if latency_values else None}
            stage_task_ids = {"plan": plan_task_id, "write": task_id, "judge": judge_task_id}
            stage_usage = {}
            for stage, stage_task_id in stage_task_ids.items():
                rows = [row for row in model_rows if stage_task_id and row["task_id"] == stage_task_id]
                if not rows:
                    continue
                stage_usage[stage] = {
                    "provider_calls": sum(row["state"] in ("dispatched", "generated", "unknown", "discarded")
                                          for row in rows),
                    "tokens": sum(row["actual_tokens"] or 0 for row in rows),
                    "cost_microusd": (sum(row["actual_cost"] or 0 for row in rows)
                                      if any(row["actual_cost"] is not None for row in rows) else None),
                    "input_tokens": (sum(row["input_tokens"] or 0 for row in rows)
                                     if any(row["input_tokens"] is not None for row in rows) else None),
                    "cached_input_tokens": (sum(row["cached_input_tokens"] or 0 for row in rows)
                                            if any(row["cached_input_tokens"] is not None for row in rows) else None),
                    "cache_creation_tokens": (sum(row["cache_creation_tokens"] or 0 for row in rows)
                                             if any(row["cache_creation_tokens"] is not None for row in rows) else None),
                    "output_tokens": (sum(row["output_tokens"] or 0 for row in rows)
                                      if any(row["output_tokens"] is not None for row in rows) else None)}
            model_metrics["stages"] = stage_usage
            delivery_metrics = {"expected_parts": expected_parts, "created_parts": len(deliveries),
                "delivered_parts": sum(state == "delivered" for state in states),
                "pending_parts": sum(state == "pending" for state in states),
                "unresolved_parts": sum(state in ("dispatched", "accepted", "unknown") for state in states),
                "failed_parts": sum(state in ("failed", "cancelled", "expired", "dead_letter") for state in states)}
            return {"task_id": task_id, "revision": task.revision, "generation": task.state,
                "generation_mode": data.get("generation_mode", "single"),
                "plan_decision": (data.get("plan") or {}).get("decision"),
                "skipped": data.get("decision") == "skip", "skip_reason": skip_reason,
                "model_skip_reason": data.get("model_skip_reason"), "dedup_reason": data.get("dedup_reason"),
                "presentation_reason": data.get("presentation_reason"),
                "decision_confidence": data.get("decision_confidence"),
                "silence_threshold": data.get("silence_threshold"),
                "judge": judge.get("state"), "judge_allowed": judge.get("allowed"),
                "judge_reason": judge.get("failure") or judge.get("reason"),
                "judge_category": judge.get("category") or ("execution" if judge.get("failure") else None),
                "judge_rewritten": judge.get("rewritten") is True,
                "delivery_id": delivery["delivery_id"] if delivery else None,
                "delivery": delivery_state,
                "route_rejections": route_rejections,
                "receipt_ref": delivery["receipt_ref"] if delivery else None,
                "delivery_parts": [{"sequence": DeliveryRequest.restore(item["request_json"]).sequence,
                    "delivery_id": item["delivery_id"], "state": item["state"],
                    "receipt_ref": item["receipt_ref"]} for item in deliveries],
                "stage_metrics": {"model": model_metrics,
                    "persona_review": {"state": judge.get("state", "not_required"),
                        "allowed": judge.get("allowed")},
                    "image_attachment": {"state": "passed" if data.get("reaction") else
                                         "failed" if data.get("diagnostic_image") else "not_required",
                                         "attached": bool(data.get("reaction"))},
                    "image_generation": data.get("image_generation") or {
                        "state": "pending" if data.get("pending_image_prompt") else "not_required",
                    },
                    "media": {"reaction": "attached" if data.get("reaction") else
                                         "pending_review" if data.get("pending_reaction_intent") else "not_selected",
                              "voice": "sealed" if data.get("voice") else "not_selected",
                              "poke": "sealed" if data.get("poke") else "not_selected"},
                    "delivery": delivery_metrics}}

    @outcome
    def cancel(self, context, task_id, *, expected_revision):
        self.require_running()
        with self.runtime.transaction():
            task = require(self.tasks.read(context, task_id))
            if task.spec.kind != CONTACT_KIND:
                raise TaskError("contact_task_required", "task does not belong to the contact worker")
            require(self.tasks.cancel(context, task_id, expected_revision=expected_revision))
            deliveries = self._delivery_rows(task_id)
            for delivery in deliveries:
                if delivery["state"] != "pending":
                    continue
                sending = require(self.tasks.read(context, delivery["task_id"]))
                require(self.tasks.cancel(context, sending.task_id, expected_revision=sending.revision))
            if deliveries:
                self.delivery.settle()
        self.notify()
        return require(self.observe(context, task_id))

    def cancel_running(self):
        for task in tuple(self._invocations):
            task.cancel()

    async def close(self):
        self._closed = True
        self.cancel_running()
        if self.runner is not None:
            await self.runner.close()
        if self.plan_runner is not None:
            await self.plan_runner.close()
        if self.judge_runner is not None:
            await self.judge_runner.close()
        if self._invocations:
            await asyncio.wait(tuple(self._invocations), timeout=0.25)
