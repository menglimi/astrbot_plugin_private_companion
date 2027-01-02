"""Zero-wordlist hybrid multimodal trigger gating for voice, stickers, and proactive images.

Two-tier architecture (ZERO hardcoded natural-language keyword/regex wordlists):
- Tier 1 (0ms deterministic structural guards + semantic routing):
  * Preserves explicit user requests (voice, singing, stickers, images) and
    respects explicit text-only requests strictly via ``TurnIntentBundle``
    (``media_request``, ``turn_posture``, ``sticker_pref_signal``) with
    offline ``<0.3 ms`` :class:`SemanticPrototypeRouter` Fail-Open fallback.
  * Detects pure syntax/structural markers (fenced code blocks, code lines,
    JSON/config blocks, stack traces, Markdown lists/headings/tables) and
    enforces the A-class hard crisis floor (``has_hard_crisis_signal``).
  * Evaluates visual-scene salience for proactive T2I thoughts/prompts via
    compose JSON hitchhiking ``visual_worthy: bool``, falling back to a 2-class
    ``SemanticPrototypeRouter`` (``visual_concrete`` vs ``abstract_logistical``,
    ``<0.3 ms``, Fail-Open).
- Tier 2 (3-mode semantic gate: ``multimodal_gate_engine``):
  * ``auto_jev`` (default): wires Laya's ``reply_form`` / ``reply_style`` and
    runs lightweight single-head Laya/JEV micro-checks (``sticker_appropriate``
    and ``visual_scene_worthy``), silently falling back to Tier 1 when
    unconfigured or unavailable.
  * ``llm``: reuses the existing Task Model Router for compact JSON micro-checks
    with tight timeouts and fail-open fallback to Tier 1.
  * ``rules_only``: 0ms Tier 1 structural + local prototype routing (zero LLM calls).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
import json
import logging
import re
from time import perf_counter
from types import SimpleNamespace
from typing import Any
import unicodedata

from companion_v2.conversation.text_processing import mask_markdown_code
from companion_v2.decision.prototype_router import (
    DEFAULT_PROTOTYPE_THRESHOLD,
    OFFLINE_MULTIMODAL_INTENT_ROUTES,
    OFFLINE_VISUAL_SALIENCE_ROUTES,
    SemanticPrototypeRouter,
)
from companion_v2.decision.turn_intent_bundle import (
    coerce_turn_intent_bundle,
    has_hard_crisis_signal,
)


logger = logging.getLogger(__name__)

MULTIMODAL_GATE_ENGINES = frozenset({"auto_jev", "llm", "rules_only"})
DEFAULT_MULTIMODAL_GATE_ENGINE = "auto_jev"
_LEGACY_GATE_FIELD = "multimodal_gate_engine"
MEDIA_GATE_FIELDS = ("voice_gate_engine", "sticker_gate_engine", "visual_gate_engine")
MULTIMODAL_GATE_DEFAULTS = dict.fromkeys((_LEGACY_GATE_FIELD, *MEDIA_GATE_FIELDS), DEFAULT_MULTIMODAL_GATE_ENGINE)
MULTIMODAL_GATE_LABELS = {
    "auto_jev": "自动优先 Laya JEV",
    "llm": "轻量 LLM 辅助",
    "rules_only": "仅本地规则",
}

DEFAULT_JEV_TIMEOUT_SECONDS = 1.5
DEFAULT_LLM_TIMEOUT_SECONDS = 3.5
LLM_MICRO_CHECK_MAX_TOKENS = 64

NON_VISUAL_PROACTIVE_PURPOSES = frozenset({"reminder", "appointment", "balance"})

_DEFAULT_INTENT_ROUTER: SemanticPrototypeRouter | None = None
_DEFAULT_VISUAL_ROUTER: SemanticPrototypeRouter | None = None


def set_default_multimodal_intent_router(router: SemanticPrototypeRouter | None) -> None:
    """Install (or clear) the offline embedding prototype router for multimodal intent fallback."""
    global _DEFAULT_INTENT_ROUTER
    _DEFAULT_INTENT_ROUTER = router


def get_default_multimodal_intent_router() -> SemanticPrototypeRouter | None:
    """Return the installed offline multimodal intent prototype router, if built."""
    return _DEFAULT_INTENT_ROUTER


def set_default_visual_scene_router(router: SemanticPrototypeRouter | None) -> None:
    """Install (or clear) the 2-class embedding prototype router for proactive visual salience."""
    global _DEFAULT_VISUAL_ROUTER
    _DEFAULT_VISUAL_ROUTER = router


def get_default_visual_scene_router() -> SemanticPrototypeRouter | None:
    """Return the installed offline 2-class visual salience prototype router, if built."""
    return _DEFAULT_VISUAL_ROUTER


# ---------------------------------------------------------------------------
# Tier 1 (0ms) Pure Syntax / Structural Suppressors (ZERO natural-language wordlists)
# ---------------------------------------------------------------------------

_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_CODE_LINE_RE = re.compile(
    r"^\s*(?:"
    r"(?:async\s+)?def\s+\w+\s*\("
    r"|class\s+\w+[\s:(]"
    r"|(?:from\s+[\w.]+\s+)?import\s+[\w.*]+"
    r"|(?:export\s+)?(?:async\s+)?function\s+\w+\s*\("
    r"|(?:const|let|var)\s+\w+\s*=\s*"
    r"|SELECT\s+.+\s+FROM\s+"
    r"|#!/\S+"
    r"|(?:git|docker|kubectl|curl|pytest|npm|pnpm|yarn|pip|uv|cargo|go)\s+\S+"
    r"|return\s+.+[;:]?$"
    r")",
    re.MULTILINE,
)
_JSON_OR_CONFIG_LINE_RE = re.compile(r'^\s*(?:"[^"]+"\s*:\s*\S.*|\{|\}|\[|\])\s*,?\s*$', re.MULTILINE)

_STACK_TRACE_RE = re.compile(
    r"(?:Traceback\s*\(most recent call last\):"
    r'|File\s+"[^"]+",\s+line\s+\d+'
    r"|\b(?:Type|Value|Key|Attribute|Import|ModuleNotFound|Runtime|Syntax|Index|Name|Assertion|"
    r"Timeout|ConnectionRefused|ConnectionReset|Permission|FileNotFound|ZeroDivision|OS|"
    r"NullPointer|Reference|Range|Memory|Recursion)Error\b"
    r"|\b[A-Z]\w*Exception\s*:"
    r"|\bat\s+[\w.$<>]+\([^)\n]+:\d+(?::\d+)?\)"
    r"|Segmentation fault|core dumped|CUDA out of memory"
    r"|\bERR_[A-Z0-9_]{3,}\b"
    r"|\bexit(?:ed)?\s+(?:with\s+)?code\s+[1-9]\d*\b"
    r"|\bHTTP\s+[45]\d{2}\b"
    r"|^\s*panic:\s+)",
    re.IGNORECASE | re.MULTILINE,
)

_LIST_ITEM_RE = re.compile(r"^\s*(?:\d+[.、)）]|[-*•])\s+\S", re.MULTILINE)
_MD_HEADING_RE = re.compile(r"^\s*#{1,4}\s+\S", re.MULTILINE)
_MD_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$", re.MULTILINE)
_SPLIT_MARKER_RE = re.compile(r"\s*<<PRIVATE_COMPANION_SPLIT>>\s*")


@dataclass(frozen=True)
class GateDecision:
    allow: bool
    reason: str
    tier: str
    engine: str
    suppressor_tags: tuple[str, ...] = ()
    reply_form: str = ""
    elapsed_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "allow": self.allow,
            "reason": self.reason,
            "tier": self.tier,
            "engine": self.engine,
            "elapsed_ms": self.elapsed_ms,
        }
        if self.suppressor_tags:
            payload["suppressor_tags"] = list(self.suppressor_tags)
        if self.reply_form:
            payload["reply_form"] = self.reply_form
        return payload


def _configured_gate_engine(value: Any) -> str | None:
    if type(value) is str:
        cleaned = value.strip().lower()
        if cleaned in MULTIMODAL_GATE_ENGINES:
            return cleaned
    return None


def normalize_gate_engine(value: Any) -> str:
    return _configured_gate_engine(value) or DEFAULT_MULTIMODAL_GATE_ENGINE


def resolve_gate_engine(runtime=None, context=None, *, prepared=None, override=None,
                        field: str | None = None) -> str:
    """Resolve the channel's engine with the shared setting as its fallback."""
    if engine := _configured_gate_engine(override):
        return engine
    names = (field, _LEGACY_GATE_FIELD) if field in MEDIA_GATE_FIELDS else (_LEGACY_GATE_FIELD,)
    if isinstance(prepared, Mapping):
        presentation = prepared.get("presentation_settings")
        for name in names:
            if engine := _configured_gate_engine(prepared.get(name)):
                return engine
            if isinstance(presentation, Mapping) and (engine := _configured_gate_engine(presentation.get(name))):
                return engine
    if runtime is not None and context is not None:
        try:
            from companion_v2.configuration.registry import FieldDefinition, ValueKind
            from companion_v2.conversation.reply_settings import (
                CONFIGURATION_LAYERS,
                GROUP,
                OWNER,
                ReplyConfigurationOwner,
                target_for,
            )

            fields = tuple(
                FieldDefinition(
                    GROUP + "." + name,
                    GROUP,
                    GROUP,
                    ValueKind.TEXT,
                    DEFAULT_MULTIMODAL_GATE_ENGINE,
                    layers=CONFIGURATION_LAYERS,
                    owner_id=OWNER,
                )
                for name in names
            )
            snapshot = ReplyConfigurationOwner(runtime).read(target_for(context), fields)
            for name in names:
                effective = snapshot.fields.get(GROUP + "." + name)
                if effective is not None and (engine := _configured_gate_engine(effective.value)):
                    return engine
        except Exception:
            pass
    return DEFAULT_MULTIMODAL_GATE_ENGINE


def _strip_code_for_intent(text: str) -> str:
    if not isinstance(text, str) or not text:
        return ""
    return _FENCED_CODE_RE.sub(" ", text)


def _route_offline_multimodal_intent(
    *,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
    threshold: float | None = None,
) -> str | None:
    """Zero-wordlist ``<0.3 ms`` offline prototype fallback (strict Fail-Open)."""
    router = prototype_router if prototype_router is not None else _DEFAULT_INTENT_ROUTER
    if router is None or not router.is_ready or query_vector is None:
        return None
    hit = router.route_vector(
        query_vector,
        threshold=DEFAULT_PROTOTYPE_THRESHOLD if threshold is None else threshold,
    )
    return hit.route if hit.matched else None


def is_text_only_request(
    text: Any,
    *,
    turn_intent_bundle: Any = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
) -> bool:
    """Return True strictly from ``TurnIntentBundle`` or offline ``SemanticPrototypeRouter`` (Fail-Open)."""
    del text
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_authoritative and bundle.has_head("media_request"):
        return bundle.media_request == "text_only"
    route = _route_offline_multimodal_intent(
        prototype_router=prototype_router,
        query_vector=query_vector,
    )
    return route == "text_only"


def is_explicit_voice_request(
    text: Any,
    *,
    policy=None,
    primary_mention: bool = False,
    turn_intent_bundle: Any = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
) -> bool:
    """Return True when the user explicitly asks for voice or singing.

    Authoritatively consumes ``TurnIntentBundle`` (``media_request``, ``voice_lang``),
    falling back offline to ``SemanticPrototypeRouter`` (Fail-Open) and operator-configured
    custom ``policy.keywords()`` — zero hardcoded natural-language regexes.
    """
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_authoritative and bundle.has_head("media_request"):
        if bundle.media_request == "text_only":
            return False
        if bundle.media_request in {"voice", "voice_sing"}:
            return True
        if bundle.has_head("voice_lang") and bundle.voice_lang != "auto":
            return True
        return bool(primary_mention)
    if is_text_only_request(
        text,
        turn_intent_bundle=bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    ):
        return False
    if primary_mention:
        return True
    route = _route_offline_multimodal_intent(
        prototype_router=prototype_router,
        query_vector=query_vector,
    )
    if route == "voice_request":
        return True
    if isinstance(text, str) and text.strip():
        prose = _strip_code_for_intent(text).strip()
        if prose and policy is not None and callable(getattr(policy, "keywords", None)):
            custom_keywords = policy.keywords()
            lowered = prose.casefold()
            if custom_keywords and any(word in lowered for word in custom_keywords):
                return True
    return False


def is_explicit_sticker_request(
    text: Any,
    *,
    turn_intent_bundle: Any = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
) -> bool:
    """Return True when the user explicitly requests a sticker/meme via bundle or prototype router."""
    del text
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_authoritative:
        if bundle.has_head("media_request") and bundle.media_request == "text_only":
            return False
        if bundle.has_head("sticker_pref_signal"):
            if bundle.sticker_pref_signal == "opt_out":
                return False
            if bundle.sticker_pref_signal == "explicit_request":
                return True
        if bundle.has_head("media_request"):
            return bundle.media_request == "sticker"
    route = _route_offline_multimodal_intent(
        prototype_router=prototype_router,
        query_vector=query_vector,
    )
    return route == "sticker_request"


def is_explicit_image_request(
    text: Any,
    *,
    has_images: bool = False,
    turn_intent_bundle: Any = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
) -> bool:
    """Return True when the user explicitly requests image generation/editing via bundle or prototype router."""
    del text, has_images
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_authoritative and bundle.has_head("media_request"):
        if bundle.media_request == "text_only":
            return False
        return bundle.media_request in {"image_gen", "image_edit"}
    route = _route_offline_multimodal_intent(
        prototype_router=prototype_router,
        query_vector=query_vector,
    )
    return route == "image_request"


def _has_code_block(text: str) -> bool:
    if not text:
        return False
    if _FENCED_CODE_RE.search(text):
        return True
    if len(_CODE_LINE_RE.findall(text)) >= 2:
        return True
    if len(_JSON_OR_CONFIG_LINE_RE.findall(text)) >= 4 and ("{" in text and "}" in text):
        return True
    return False


def _normalize_gate_text(text: str) -> str:
    """Strip internal bubble-split control markers before evaluating document geometry."""
    if not text:
        return ""
    return _SPLIT_MARKER_RE.sub("\n", text).strip()


def _has_lengthy_structured_explanation(reply_text: str) -> bool:
    """Detect structured document formatting geometry without suppressing multi-paragraph prose."""
    normalized = _normalize_gate_text(reply_text)
    if len(normalized) < 120:
        return False
    if _FENCED_CODE_RE.search(normalized):
        return True
    if _MD_TABLE_SEP_RE.search(normalized):
        return True
    if _STACK_TRACE_RE.search(normalized):
        return True
    if len(_JSON_OR_CONFIG_LINE_RE.findall(normalized)) >= 4 and ("{" in normalized and "}" in normalized):
        return True
    if len(_MD_HEADING_RE.findall(normalized)) >= 3:
        return True
    if len(_LIST_ITEM_RE.findall(normalized)) >= 4:
        return True
    return False


def detect_suppressor_signals(
    *,
    user_text: str = "",
    reply_text: str = "",
    intent_text: str = "",
    turn_intent_bundle: Any = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
    modality: str = "all",
) -> tuple[str, ...]:
    """Tier 1 (0ms) zero-wordlist suppressor detector for stickers / random voice flips.

    Runs ONLY:
    1. Pure syntax/structural checks (fenced code, code lines, JSON blocks, stack traces,
       lengthy structured Markdown replies).
    2. A-class hard safety crisis floor (``has_hard_crisis_signal``).
    3. ``TurnIntentBundle.turn_posture``: for spoken ``voice``, only ``hostile``
       hard-mutes voice (``distressed``/``serious`` comfort keeps voice available);
       for stickers/all, ``serious``/``distressed``/``hostile`` all suppress
       lighthearted reactions. Falls back offline to ``SemanticPrototypeRouter`` (Fail-Open).
    """
    user = _normalize_gate_text(str(user_text or ""))
    reply = _normalize_gate_text(str(reply_text or ""))
    intent_clean = str(intent_text or "").strip()
    combined_primary = "\n".join(part for part in (user, reply) if part)
    combined_all = "\n".join(part for part in (user, reply, intent_clean) if part)
    if not combined_all and turn_intent_bundle is None and query_vector is None:
        return ()

    tags: list[str] = []
    if _has_code_block(combined_all):
        tags.append("code_block")
    if _STACK_TRACE_RE.search(combined_all):
        tags.append("stack_trace")

    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    normalized_modality = str(modality or "all").strip().lower()
    if has_hard_crisis_signal(combined_primary or intent_clean):
        tags.append("serious_conflict")
    elif bundle is not None and bundle.is_authoritative and bundle.has_head("turn_posture"):
        blocked_postures = {"hostile"} if normalized_modality == "voice" else {"serious", "distressed", "hostile"}
        if bundle.turn_posture in blocked_postures:
            tags.append("serious_conflict")
    else:
        route = _route_offline_multimodal_intent(
            prototype_router=prototype_router,
            query_vector=query_vector,
        )
        if route == "serious_conflict":
            tags.append("serious_conflict")

    if _has_lengthy_structured_explanation(reply):
        tags.append("lengthy_structured_explanation")
    elif not reply and _has_lengthy_structured_explanation(user):
        tags.append("lengthy_structured_explanation")
    return tuple(tags)


def extract_laya_signals(source: Any) -> dict[str, str]:
    """Extract enabled Laya ``reply_form`` / ``reply_style`` / ``reply_intent`` from prepared or decision."""
    if not isinstance(source, Mapping):
        return {}
    decision_obj = source.get("laya_decision") if "laya_decision" in source else source
    if not isinstance(decision_obj, Mapping):
        return {}
    applied = decision_obj.get("applied_decision")
    raw = decision_obj.get("decision")
    enabled_fields = decision_obj.get("enabled_fields")
    active: dict[str, Any] = {}
    if isinstance(applied, Mapping) and applied:
        active.update(applied)
    elif decision_obj.get("status") == "ok" and isinstance(raw, Mapping):
        if isinstance(enabled_fields, Mapping):
            active.update({k: v for k, v in raw.items() if enabled_fields.get(k, True)})
        else:
            active.update(raw)
    result: dict[str, str] = {}
    for key in ("reply_form", "reply_style", "reply_intent", "tool_need", "action"):
        val = active.get(key)
        if type(val) is str and val.strip():
            result[key] = val.strip()
    return result


# ---------------------------------------------------------------------------
# Voice Gate (Turn-level & Delivery-level)
# ---------------------------------------------------------------------------

def _voice_policy_allows_laya_promotion(policy, channel: str | None = None) -> bool:
    """Whether Laya reply_form may promote voice under the configured policy."""
    if policy is None:
        return True
    if getattr(policy, "trigger_mode", "") == "request":
        return False
    chance_fn = getattr(policy, "chance", None)
    if callable(chance_fn):
        resolved_channel = channel if channel in {"private", "group"} else "private"
        try:
            if float(chance_fn(resolved_channel)) <= 0.0:
                return False
        except Exception:
            pass
    return True


def evaluate_voice_turn_gate(
    *,
    user_text: str = "",
    policy=None,
    primary_mention: bool = False,
    laya_decision: Mapping[str, Any] | None = None,
    turn_intent_bundle: Any = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
    random_flip: bool = False,
    channel: str | None = None,
) -> GateDecision:
    """Evaluate whether voice should be enabled for this turn before reply generation."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)
    active_bundle = turn_intent_bundle if resolved_engine != "rules_only" else None

    if is_text_only_request(
        user_text,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    ):
        return GateDecision(False, "user_text_only_request", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    if is_explicit_voice_request(
        user_text,
        policy=policy,
        primary_mention=primary_mention,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    ):
        return GateDecision(True, "explicit_voice_request", "explicit_override", resolved_engine, elapsed_ms=elapsed())

    if _gate_prompt_hit(policy, user_text):
        return GateDecision(True, "gate_prompt_hit", "gate_prompt", resolved_engine, elapsed_ms=elapsed())

    signals = extract_laya_signals(laya_decision) if resolved_engine != "rules_only" else {}
    reply_form = signals.get("reply_form", "")
    reply_style = signals.get("reply_style", "")

    if reply_form in {"voice", "text_voice"} and _voice_policy_allows_laya_promotion(policy, channel):
        return GateDecision(
            True,
            f"laya_reply_form_{reply_form}",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )

    tags = detect_suppressor_signals(
        user_text=user_text,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
        modality="voice",
    )
    if tags:
        return GateDecision(
            False,
            tags[0],
            "tier1_rule",
            resolved_engine,
            suppressor_tags=tags,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )

    if reply_form == "image":
        return GateDecision(
            False,
            "laya_reply_form_image",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )
    trigger_mode = getattr(policy, "trigger_mode", "") if policy is not None else ""
    if reply_form == "text" and (random_flip or trigger_mode == "adaptive"):
        return GateDecision(
            False,
            "laya_reply_form_text",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )
    return GateDecision(True, "tier1_pass", "default_allow", resolved_engine, reply_form=reply_form, elapsed_ms=elapsed())


def _effective_speech_char_count(reply_text: Any, *, policy=None) -> int:
    """Count meaningful characters after removing voice tags, control markers, whitespace, and punctuation."""
    if not isinstance(reply_text, str) or not reply_text:
        return 0
    from companion_v2.conversation.segment_control import controlled_parts
    from companion_v2.conversation.voice_reply import VoiceReplyPolicy, separate_spoken, strip_voice_markup

    if "<pc_tts" in reply_text.lower() or "＜pc_tts" in reply_text.lower():
        if isinstance(policy, VoiceReplyPolicy):
            cleaned, _ = separate_spoken(reply_text, policy)
        else:
            cleaned = strip_voice_markup(reply_text)
    else:
        cleaned = strip_voice_markup(reply_text)
    parts, _ = controlled_parts(cleaned)
    visible = "".join(parts)
    return sum(
        1
        for ch in visible
        if not ch.isspace() and unicodedata.category(ch)[0] not in ("P", "Z", "C")
    )


def _is_sleep_aid_or_asmr_protected(
    *,
    reply_text: Any,
    policy=None,
    signals: Mapping[str, str] | None = None,
    bundle: Any = None,
) -> bool:
    """Return True for ASMR/whisper/comfort turns that should stay exempt from short-text voice skipping."""
    if policy is not None and getattr(policy, "asmr_enabled", False) and getattr(policy, "asmr_mode", "") == "always":
        return True
    if isinstance(signals, Mapping) and signals.get("reply_intent") == "comfort":
        return True
    coerced = coerce_turn_intent_bundle(bundle)
    if coerced is not None and coerced.is_authoritative:
        if coerced.has_head("turn_posture") and coerced.turn_posture == "distressed":
            return True
        if coerced.has_head("reply_intent") and coerced.reply_intent == "comfort":
            return True
        if coerced.has_head("private_closing_intent") and coerced.private_closing_intent == "playful_goodnight":
            return True
    if isinstance(reply_text, str) and reply_text:
        from companion_v2.conversation.voice_reply import _ASMR_MARKUP_CUE_RE, speech_delivery_cue

        cue = speech_delivery_cue(reply_text)
        if (
            getattr(cue, "is_asmr", False)
            or getattr(cue, "mode", "normal") == "asmr"
            or getattr(cue, "closeness", "normal") in {"close", "whisper"}
            or bool(_ASMR_MARKUP_CUE_RE.search(reply_text))
        ):
            return True
    return False


def evaluate_voice_delivery_gate(
    *,
    user_text: str = "",
    reply_text: str = "",
    speech_text: str = "",
    policy=None,
    primary_mention: bool = False,
    singing: bool = False,
    laya_decision: Mapping[str, Any] | None = None,
    turn_intent_bundle: Any = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
    authored_spans: bool = False,
) -> GateDecision:
    """Delivery-time 0ms voice guard before TTS synthesis."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)
    active_bundle = turn_intent_bundle if resolved_engine != "rules_only" else None

    if singing:
        return GateDecision(True, "singing_override", "explicit_override", resolved_engine, elapsed_ms=elapsed())
    if is_text_only_request(
        user_text,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    ):
        return GateDecision(False, "user_text_only_request", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
    if is_explicit_voice_request(
        user_text,
        policy=policy,
        primary_mention=primary_mention,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    ):
        return GateDecision(True, "explicit_voice_request", "explicit_override", resolved_engine, elapsed_ms=elapsed())

    signals = extract_laya_signals(laya_decision) if resolved_engine != "rules_only" else {}
    reply_form = signals.get("reply_form", "")
    reply_style = signals.get("reply_style", "")
    if reply_form in {"voice", "text_voice"}:
        return GateDecision(
            True,
            f"laya_reply_form_{reply_form}",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )

    reply_clean = str(reply_text or "").strip()
    speech_clean = str(speech_text or "").strip()
    effective_reply_for_suppressors = reply_text if reply_clean else speech_text
    tags = detect_suppressor_signals(
        user_text=user_text,
        reply_text=effective_reply_for_suppressors,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
        modality="voice",
    )
    speech_tags: tuple[str, ...] = ()
    if authored_spans and speech_clean:
        speech_tags = detect_suppressor_signals(
            user_text="",
            reply_text=speech_text,
            modality="voice",
        )
        if speech_tags:
            tags = tuple(dict.fromkeys((*tags, *speech_tags)))
    if tags:
        # Preserve explicitly authored spoken spans outside fenced code ONLY when the
        # sole signal is a code block in a model-tagged reply (e.g. prose + short example),
        # while still suppressing stack traces, technical troubleshooting, hostile conflict,
        # and lengthy structured explanations or plain-mode code reading.
        if (
            authored_spans
            and not speech_tags
            and set(tags) <= {"code_block", "lengthy_structured_explanation"}
        ):
            masked_prose = _normalize_gate_text(mask_markdown_code(reply_text))
            masked_speech = _normalize_gate_text(mask_markdown_code(speech_text)) if speech_text else ""
            if (
                (masked_prose or masked_speech)
                and not _has_lengthy_structured_explanation(masked_prose)
                and not _has_lengthy_structured_explanation(masked_speech)
            ):
                return GateDecision(True, "authored_prose_with_code_example", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
        return GateDecision(
            False,
            tags[0],
            "tier1_rule",
            resolved_engine,
            suppressor_tags=tags,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )

    if reply_form == "image":
        return GateDecision(
            False,
            "laya_reply_form_image",
            "laya_reply_form",
            resolved_engine,
            reply_form=reply_form,
            elapsed_ms=elapsed(),
        )

    min_speech_chars = int(getattr(policy, "min_speech_chars", 0) or 0) if policy is not None else 0
    if min_speech_chars > 0 and getattr(policy, "trigger_mode", "") != "request":
        effective_chars = _effective_speech_char_count(reply_text, policy=policy)
        if authored_spans and str(speech_text or "").strip():
            effective_chars = max(
                effective_chars,
                _effective_speech_char_count(speech_text, policy=policy),
            )
        if (
            not _is_sleep_aid_or_asmr_protected(
                reply_text=effective_reply_for_suppressors,
                policy=policy,
                signals=signals,
                bundle=active_bundle,
            )
            and effective_chars < min_speech_chars
        ):
            return GateDecision(
                False,
                "short_reply_below_min_speech_chars",
                "tier1_rule",
                resolved_engine,
                reply_form=reply_form,
                elapsed_ms=elapsed(),
            )

    return GateDecision(True, "tier1_pass", "default_allow", resolved_engine, reply_form=reply_form, elapsed_ms=elapsed())


# ---------------------------------------------------------------------------
# Sticker / Reaction Gate (Pre-turn + Pre-Embedding/Pre-VLM)
# ---------------------------------------------------------------------------

def evaluate_sticker_turn_gate(
    *,
    user_text: str = "",
    laya_decision: Mapping[str, Any] | None = None,
    turn_intent_bundle: Any = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
    explicit_request: bool = False,
) -> GateDecision:
    """Fast 0ms turn-level reaction gate used when injecting per-turn reaction notes."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)
    active_bundle = turn_intent_bundle if resolved_engine != "rules_only" else None

    if explicit_request or is_explicit_sticker_request(
        user_text,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    ):
        return GateDecision(True, "explicit_sticker_request", "explicit_override", resolved_engine, elapsed_ms=elapsed())
    if is_text_only_request(
        user_text,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    ):
        return GateDecision(False, "user_text_only_request", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    tags = detect_suppressor_signals(
        user_text=user_text,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    )
    if tags:
        return GateDecision(False, tags[0], "tier1_rule", resolved_engine, suppressor_tags=tags, elapsed_ms=elapsed())

    signals = extract_laya_signals(laya_decision) if resolved_engine != "rules_only" else {}
    reply_form = signals.get("reply_form", "")
    reply_style = signals.get("reply_style", "")
    if reply_style == "serious":
        return GateDecision(
            False, "laya_reply_style_serious", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )
    if reply_form == "voice":
        return GateDecision(
            False, "laya_reply_form_voice", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )
    if reply_form == "image":
        return GateDecision(
            True, "laya_reply_form_image", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )
    return GateDecision(True, "tier1_pass", "default_allow", resolved_engine, reply_form=reply_form, elapsed_ms=elapsed())


# ---------------------------------------------------------------------------
# Proactive T2I Visual-Scene Salience (Tier 1)
# ---------------------------------------------------------------------------

def evaluate_visual_scene_tier1(
    *,
    thought_text: str = "",
    prompt_text: str = "",
    body_text: str = "",
    purpose: str = "",
    visual_worthy: bool | None = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
    diagnostic: bool = False,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
) -> GateDecision:
    """Zero-wordlist visual-scene salience check for proactive generated images.

    Precedence:
    1. ``diagnostic=True`` -> explicit bypass.
    2. Pure structural / A-class hard-crisis suppressors (code/stack_trace/crisis).
    3. Authoritative compose JSON hitchhike ``visual_worthy: bool``.
    4. Offline 2-class ``SemanticPrototypeRouter`` (``visual_concrete`` vs
       ``abstract_logistical``, ``<0.3 ms``, Fail-Open).
    5. Structural metadata (``purpose in NON_VISUAL_PROACTIVE_PURPOSES`` or
       ultra-short prompt ``< 8`` chars) -> skip; otherwise Fail-Open allow.
    """
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)

    if diagnostic:
        return GateDecision(True, "diagnostic_bypass", "explicit_override", resolved_engine, elapsed_ms=elapsed())

    thought = str(thought_text or "").strip()
    prompt = str(prompt_text or "").strip()
    body = str(body_text or "").strip()
    purpose_clean = str(purpose or "").strip().lower()

    if not thought and not prompt and not body and not purpose_clean and type(visual_worthy) is not bool and query_vector is None:
        return GateDecision(True, "no_text_context", "default_allow", resolved_engine, elapsed_ms=elapsed())

    tags = detect_suppressor_signals(user_text=thought, reply_text=body or prompt)
    if any(tag in {"code_block", "stack_trace", "serious_conflict"} for tag in tags):
        return GateDecision(
            False,
            "non_visual_serious_or_technical",
            "tier1_rule",
            resolved_engine,
            suppressor_tags=tags,
            elapsed_ms=elapsed(),
        )

    if type(visual_worthy) is bool:
        if visual_worthy:
            return GateDecision(True, "compose_visual_worthy_true", "compose_schema", resolved_engine, elapsed_ms=elapsed())
        return GateDecision(False, "compose_visual_worthy_false", "compose_schema", resolved_engine, elapsed_ms=elapsed())

    active_visual_router = prototype_router if prototype_router is not None else _DEFAULT_VISUAL_ROUTER
    if active_visual_router is not None and active_visual_router.is_ready and query_vector is not None:
        hit = active_visual_router.route_vector(query_vector)
        if hit.matched and hit.route == "visual_concrete":
            return GateDecision(True, "visual_scene_salient", "prototype_router", resolved_engine, elapsed_ms=elapsed())
        if hit.matched and hit.route == "abstract_logistical":
            return GateDecision(False, "non_visual_abstract_prototype", "prototype_router", resolved_engine, elapsed_ms=elapsed())

    if purpose_clean in NON_VISUAL_PROACTIVE_PURPOSES:
        return GateDecision(False, "non_visual_purpose", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
    combined_len = len(prompt) + len(thought) + len(body)
    if combined_len < 4:
        return GateDecision(False, "non_visual_short_prompt", "tier1_rule", resolved_engine, elapsed_ms=elapsed())
    return GateDecision(True, "tier1_visual_pass", "default_allow", resolved_engine, elapsed_ms=elapsed())


# ---------------------------------------------------------------------------
# Tier 2 Backends: Laya/JEV ("auto_jev") & Routed Light-LLM ("llm")
# ---------------------------------------------------------------------------

def _resolve_laya_service(application=None, context=None, laya_service=None):
    if laya_service is not None:
        return laya_service
    if application is None or context is None:
        return None
    resolver = getattr(application, "laya_decision_resolver", None)
    if callable(resolver):
        try:
            return resolver(context)
        except Exception:
            return None
    return None


def _laya_service_enabled(service) -> bool:
    store = getattr(service, "store", None)
    if store is None or not callable(getattr(store, "raw", None)):
        # Custom test stub without a store is treated as explicitly provided & enabled.
        return callable(getattr(service, "classify_multimodal_gate", None))
    try:
        values = store.raw()
    except Exception:
        return False
    if not values.get("enabled"):
        return False
    if values.get("mode") not in {"local", "astrbot", "gemini_decision"} and not str(values.get("endpoint") or "").strip():
        return False
    return True


def _resolve_routed_llm_providers(
    application,
    context,
    *,
    preferred_kinds: tuple[str, ...],
) -> tuple[str, str]:
    """Query the existing Task Model Router for (primary_provider_id, fallback_provider_id)."""
    gateway = getattr(application, "gateway", None) if application is not None else None
    router = getattr(gateway, "router", None) if gateway is not None else None
    if router is None:
        router = getattr(application, "router", None) if application is not None else None
    if router is None or context is None:
        return "", ""
    profiles = getattr(router, "profiles", None) or {}
    now_fn = getattr(application, "now", None)
    now = now_fn() if callable(now_fn) else None
    request = SimpleNamespace(event=SimpleNamespace(), context=SimpleNamespace(materials=()))
    for kind in preferred_kinds:
        if kind not in profiles:
            continue
        try:
            primary_id, _model, providers = router.selected_route(context, kind, request, at=now)
            fallback_id = ""
            if providers and len(providers) > 1:
                cand = getattr(getattr(providers[1], "binding", None), "provider", "")
                if isinstance(cand, str) and cand and cand != primary_id:
                    fallback_id = cand
            if isinstance(primary_id, str) and primary_id:
                return primary_id, fallback_id
        except Exception:
            continue
    return "", ""


def _resolve_semantic_port(application=None):
    if application is None:
        return None
    semantic = getattr(application, "semantics", None)
    if semantic is None:
        semantic = getattr(getattr(application, "tools", None), "semantic", None)
    gateway = getattr(semantic, "gateway", None) if semantic is not None else None
    port = getattr(gateway, "port", None) if gateway is not None else None
    if port is not None and callable(getattr(port, "analyze", None)):
        return port
    return None


def _parse_bool_verdict(raw: Any, key: str) -> bool | None:
    data = raw
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("```") and text.endswith("```"):
            inner = text.split("\n", 1)[1] if "\n" in text else text[3:]
            text = inner.rsplit("```", 1)[0].strip()
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            return None
    if not isinstance(data, Mapping):
        return None
    value = data.get(key)
    if type(value) is bool:
        return value
    return None


async def _run_jev_micro_check(
    question_key: str,
    facts: dict[str, Any],
    *,
    application=None,
    context=None,
    laya_service=None,
    timeout_seconds: float | None = None,
) -> str | None:
    service = _resolve_laya_service(application, context, laya_service)
    if service is None or not callable(getattr(service, "classify_multimodal_gate", None)):
        return None
    if not _laya_service_enabled(service):
        return None
    if timeout_seconds is not None and timeout_seconds > 0:
        budget = max(0.1, float(timeout_seconds))
    else:
        configured_timeout = None
        store = getattr(service, "store", None)
        if store is not None and callable(getattr(store, "raw", None)):
            try:
                raw_configured = store.raw().get("timeout_seconds")
                if type(raw_configured) in (int, float) and raw_configured > 0:
                    configured_timeout = float(raw_configured)
            except Exception:
                configured_timeout = None
        budget = configured_timeout if configured_timeout is not None else DEFAULT_JEV_TIMEOUT_SECONDS
    set_trace = getattr(service, "set_trace", None)
    if callable(set_trace):
        try:
            set_trace(source="multimodal_gate")
        except Exception:
            pass
    try:
        result = await asyncio.wait_for(
            service.classify_multimodal_gate(facts, question_key=question_key, timeout_seconds=budget),
            timeout=budget + 0.2,
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2][multimodal-gate] JEV micro-check degraded question=%s error=%s",
                     question_key, getattr(error, "code", type(error).__name__))
        return None
    if isinstance(result, Mapping) and result.get("status") == "ok":
        choice = result.get(question_key)
        if type(choice) is str and choice.strip():
            return choice.strip()
    return None


async def _run_llm_micro_check(
    *,
    prompt: str,
    verdict_key: str,
    preferred_kinds: tuple[str, ...],
    application=None,
    context=None,
    llm_caller=None,
    timeout_seconds: float | None = None,
) -> bool | None:
    budget = float(timeout_seconds) if (timeout_seconds is not None and timeout_seconds > 0) else DEFAULT_LLM_TIMEOUT_SECONDS
    primary_id, fallback_id = _resolve_routed_llm_providers(
        application, context, preferred_kinds=preferred_kinds,
    )
    if callable(llm_caller):
        try:
            raw = await asyncio.wait_for(
                llm_caller(
                    prompt=prompt,
                    provider_id=primary_id,
                    fallback_provider_id=fallback_id,
                    max_tokens=LLM_MICRO_CHECK_MAX_TOKENS,
                    timeout_seconds=budget,
                ),
                timeout=budget + 0.25,
            )
            return _parse_bool_verdict(raw, verdict_key)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.debug("[CompanionV2][multimodal-gate] custom LLM micro-check degraded key=%s error=%s",
                         verdict_key, type(error).__name__)
            return None

    port = _resolve_semantic_port(application)
    if port is None:
        return None
    try:
        raw = await asyncio.wait_for(
            port.analyze(
                primary_id,
                prompt,
                (),
                max_tokens=LLM_MICRO_CHECK_MAX_TOKENS,
                fallback_identifier=fallback_id,
                timeout_seconds=budget,
            ),
            timeout=budget + 0.25,
        )
        return _parse_bool_verdict(raw, verdict_key)
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2][multimodal-gate] routed LLM micro-check degraded key=%s provider=%s error=%s",
                     verdict_key, primary_id or "<default>", getattr(error, "code", type(error).__name__))
        return None


async def evaluate_sticker_gate(
    *,
    user_text: str = "",
    reply_text: str = "",
    intent_text: str = "",
    laya_decision: Mapping[str, Any] | None = None,
    turn_intent_bundle: Any = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
    application=None,
    context=None,
    laya_service=None,
    llm_caller=None,
    explicit_request: bool = False,
    diagnostic: bool = False,
    timeout_seconds: float | None = None,
) -> GateDecision:
    """Two-tier gate run BEFORE sticker Embedding + Vision LLM ``_review``."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)
    active_bundle = turn_intent_bundle if resolved_engine != "rules_only" else None

    if diagnostic:
        return GateDecision(True, "diagnostic_bypass", "explicit_override", resolved_engine, elapsed_ms=elapsed())
    if explicit_request or is_explicit_sticker_request(
        user_text,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    ):
        return GateDecision(True, "explicit_sticker_request", "explicit_override", resolved_engine, elapsed_ms=elapsed())
    if is_text_only_request(
        user_text,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    ):
        return GateDecision(False, "user_text_only_request", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    tags = detect_suppressor_signals(
        user_text=user_text,
        reply_text=reply_text,
        intent_text=intent_text,
        turn_intent_bundle=active_bundle,
        prototype_router=prototype_router,
        query_vector=query_vector,
    )
    if tags:
        return GateDecision(
            False, tags[0], "tier1_rule", resolved_engine,
            suppressor_tags=tags, elapsed_ms=elapsed(),
        )

    signals = extract_laya_signals(laya_decision) if resolved_engine != "rules_only" else {}
    reply_form = signals.get("reply_form", "")
    reply_style = signals.get("reply_style", "")
    if reply_style == "serious":
        return GateDecision(
            False, "laya_reply_style_serious", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )
    if reply_form == "voice":
        return GateDecision(
            False, "laya_reply_form_voice", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )
    if reply_form == "image":
        return GateDecision(
            True, "laya_reply_form_image", "laya_reply_form", resolved_engine,
            reply_form=reply_form, elapsed_ms=elapsed(),
        )

    if resolved_engine == "rules_only":
        return GateDecision(True, "rules_only_pass", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    facts = {
        "user_text": str(user_text or "")[:1200],
        "reply_text": str(reply_text or "")[:1200],
        "intent_text": str(intent_text or "")[:600],
    }

    if resolved_engine == "auto_jev":
        coerced_bundle = coerce_turn_intent_bundle(active_bundle)
        if (
            coerced_bundle is not None
            and coerced_bundle.has_head("sticker_appropriate")
            and coerced_bundle.sticker_appropriate in {"appropriate", "inappropriate"}
        ):
            if coerced_bundle.sticker_appropriate == "inappropriate":
                return GateDecision(
                    False,
                    "jev_sticker_inappropriate",
                    "laya_bundle",
                    resolved_engine,
                    elapsed_ms=elapsed(),
                )
            return GateDecision(
                True,
                "jev_sticker_appropriate",
                "laya_bundle",
                resolved_engine,
                elapsed_ms=elapsed(),
            )
        choice = await _run_jev_micro_check(
            "sticker_appropriate",
            facts,
            application=application,
            context=context,
            laya_service=laya_service,
            timeout_seconds=timeout_seconds,
        )
        if choice == "inappropriate":
            return GateDecision(False, "jev_sticker_inappropriate", "tier2_jev", resolved_engine, elapsed_ms=elapsed())
        if choice == "appropriate":
            return GateDecision(True, "jev_sticker_appropriate", "tier2_jev", resolved_engine, elapsed_ms=elapsed())
        return GateDecision(True, "jev_unavailable_tier1_fallback", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    # resolved_engine == "llm"
    prompt = (
        "判断当前对话回复是否适合附带一张日常表情包。"
        "严肃冲突、悲伤倾诉、代码/报错排查、长篇说理讲解或纯信息通知时不适合附图；"
        "轻松日常、互动接梗、安慰陪伴、问候庆祝时适合附图。"
        '只输出 JSON：{"appropriate":true或false,"reason":"简短理由"}。\n'
        f"用户消息：{facts['user_text'] or '（无）'}\n"
        f"角色回复：{facts['reply_text'] or '（无）'}\n"
        f"表情意图：{facts['intent_text'] or '（无）'}"
    )
    verdict = await _run_llm_micro_check(
        prompt=prompt,
        verdict_key="appropriate",
        preferred_kinds=("role.expression.review", "conversation.reply"),
        application=application,
        context=context,
        llm_caller=llm_caller,
        timeout_seconds=timeout_seconds,
    )
    if verdict is False:
        return GateDecision(False, "llm_sticker_inappropriate", "tier2_llm", resolved_engine, elapsed_ms=elapsed())
    if verdict is True:
        return GateDecision(True, "llm_sticker_appropriate", "tier2_llm", resolved_engine, elapsed_ms=elapsed())
    return GateDecision(True, "llm_unavailable_tier1_fallback", "tier1_rule", resolved_engine, elapsed_ms=elapsed())


async def evaluate_visual_scene_gate(
    *,
    thought_text: str = "",
    prompt_text: str = "",
    body_text: str = "",
    purpose: str = "",
    visual_worthy: bool | None = None,
    prototype_router: SemanticPrototypeRouter | None = None,
    query_vector: Any = None,
    engine: str = DEFAULT_MULTIMODAL_GATE_ENGINE,
    application=None,
    context=None,
    laya_service=None,
    llm_caller=None,
    explicit_request: bool = False,
    diagnostic: bool = False,
    timeout_seconds: float | None = None,
) -> GateDecision:
    """Two-tier gate run BEFORE proactive T2I quota reservation and generation."""
    started = perf_counter()
    resolved_engine = normalize_gate_engine(engine)
    elapsed = lambda: round((perf_counter() - started) * 1000)

    if diagnostic or explicit_request:
        return GateDecision(
            True,
            "diagnostic_bypass" if diagnostic else "explicit_image_request",
            "explicit_override",
            resolved_engine,
            elapsed_ms=elapsed(),
        )

    tier1 = evaluate_visual_scene_tier1(
        thought_text=thought_text,
        prompt_text=prompt_text,
        body_text=body_text,
        purpose=purpose,
        visual_worthy=visual_worthy,
        prototype_router=prototype_router,
        query_vector=query_vector,
        diagnostic=False,
        engine=resolved_engine,
    )
    if not tier1.allow or tier1.tier == "compose_schema":
        return tier1

    if resolved_engine == "rules_only":
        return GateDecision(True, "rules_only_visual_pass", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    facts = {
        "purpose": str(purpose or "")[:64],
        "thought_text": str(thought_text or "")[:1000],
        "body_text": str(body_text or "")[:1000],
        "prompt_text": str(prompt_text or "")[:1200],
    }

    if resolved_engine == "auto_jev":
        choice = await _run_jev_micro_check(
            "visual_scene_worthy",
            facts,
            application=application,
            context=context,
            laya_service=laya_service,
            timeout_seconds=timeout_seconds,
        )
        if choice == "skip":
            return GateDecision(False, "jev_visual_scene_skip", "tier2_jev", resolved_engine, elapsed_ms=elapsed())
        if choice == "worthy":
            return GateDecision(True, "jev_visual_scene_worthy", "tier2_jev", resolved_engine, elapsed_ms=elapsed())
        return GateDecision(True, "jev_unavailable_tier1_fallback", "tier1_rule", resolved_engine, elapsed_ms=elapsed())

    # resolved_engine == "llm"
    prompt = (
        "判断这条主动消息是否具有具体视觉画面感、值得消耗一次文生图配图额度。"
        "具体场景/静物/光影/美食/穿搭/风景值得配图（worthy=true）；"
        "纯抽象念头、事务提醒、干聊问候或毫无画面的文字应跳过（worthy=false）。"
        '只输出 JSON：{"worthy":true或false,"reason":"简短理由"}。\n'
        f"契机类型：{facts['purpose'] or '（无）'}\n"
        f"念头摘要：{facts['thought_text'] or '（无）'}\n"
        f"消息正文：{facts['body_text'] or '（无）'}\n"
        f"画面描述：{facts['prompt_text'] or '（无）'}"
    )
    verdict = await _run_llm_micro_check(
        prompt=prompt,
        verdict_key="worthy",
        preferred_kinds=("proactive.judge", "proactive.plan", "conversation.reply"),
        application=application,
        context=context,
        llm_caller=llm_caller,
        timeout_seconds=timeout_seconds,
    )
    if verdict is False:
        return GateDecision(False, "llm_visual_scene_skip", "tier2_llm", resolved_engine, elapsed_ms=elapsed())
    if verdict is True:
        return GateDecision(True, "llm_visual_scene_worthy", "tier2_llm", resolved_engine, elapsed_ms=elapsed())
    return GateDecision(True, "llm_unavailable_tier1_fallback", "tier1_rule", resolved_engine, elapsed_ms=elapsed())


def _gate_prompt_hit(policy, user_text):
    """独立叠加项：判定提示词命中即放行。

    多行文本，每行 ``场景名:词1,词2,词3``（兼容中文冒号），或直接一行词表；
    用户消息包含该行任一关键词即命中。未配置或格式无法解析返回 False。
    """
    prompt = getattr(policy, "gate_prompt", "") or ""
    if not isinstance(prompt, str) or not prompt.strip():
        return False
    text = (user_text or "").casefold()
    if not text:
        return False
    for line in prompt.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.replace("：", ":").split(":", 1)
        words = parts[1] if len(parts) == 2 else parts[0]
        for word in words.split(","):
            word = word.strip().casefold()
            if word and word in text:
                return True
    return False
