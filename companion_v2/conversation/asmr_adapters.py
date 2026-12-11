"""Declarative engine-agnostic ASMR voice adaptation registry.

Translates normalized ``VoiceDeliveryCue`` attributes authored by the dialogue
model into each TTS backend's native whisper / instruction / reference-voice
protocol without any hardcoded keyword triggers or prompt-bloat hacks.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import re
from typing import Protocol

from .voice_markup import (
    DEFAULT_VOICE_DELIVERY_CUE,
    MAX_PC_INSTRUCTION_CHARS,
    VOICE_LANGUAGES,
    VoiceDeliveryCue,
    _BREEZE_CUE_WORDS,
    visible_speech,
)
from .voice_reply import speech_delivery_cue


_S3_PRO_MODELS = frozenset({"s3-pro", "s3-pro-free"})
_S2_MODELS = frozenset({"s2-pro", "s2.1-pro", "s2.1-pro-free"})
_S1_MODELS = frozenset({"s1", "speech-1.5", "speech-1.6"})

_FISH_EXISTING_WHISPER_RE = re.compile(
    r"(?i)"
    r"<\s*(?:whisper|soft)\b[^>]*>"
    r"|(?<!\[)[\[\uff3b]\s*(?:whisper|soft|gentle|quiet|low\s+voice|soft\s+voice"
    r"|轻声|轻柔地|温柔地|小声|小声地|低语|耳语|气声|ひそひそ声|ひそひそ|ささやき)"
    r"\s*[\]\uff3d]"
    r"|\(\s*(?:whisper(?:ing)?|soft(?:\s+tone|\s+voice)?|quiet(?:ly)?|gentle|low\s+voice)\s*\)"
)
_INDEXTTS_EMOTION_PREFIX_RE = re.compile(r"^\s*[\[［]\s*情绪\s*[:：]")
_ANGLE_STYLE_TAG_RE = re.compile(
    r"(?i)<\s*/?\s*(?:whisper|soft|slow|fast|emphasis|stress|forceful|pause|breath|inhale|exhale|sigh|silence)\b[^>]*>"
)
_EXCLAIM_ZH_RE = re.compile(r"！+")
_EXCLAIM_ASCII_RE = re.compile(r"!+")
_BREEZE_ALLOWED_BRACKETS = frozenset(_BREEZE_CUE_WORDS)
_GENERIC_BRACKET_RE = re.compile(r"(?<!\[)\[([^\[\]\r\n]+)\](?!\]|\s*\()")


def _fold_identifier(value: str) -> str:
    return re.sub(r"[\s._-]+", "", str(value or "").strip().casefold())


def classify_fish_model_family(model: str) -> str:
    """Classify a Fish Audio model name into its inline control syntax family."""
    folded = str(model or "").strip().casefold()
    if not folded:
        return ""
    if folded in _S3_PRO_MODELS or folded.startswith(("s3-", "s3.")):
        return "s3_pro"
    if folded == "drama-3" or folded.startswith("drama-3-"):
        return "drama_3"
    if folded in _S2_MODELS or folded.startswith(("s2-", "s2.")):
        return "s2"
    if folded in _S1_MODELS or folded.startswith(("s1-", "s1.", "speech-1.")):
        return "s1"
    return ""


def _soften_asmr_punctuation(text: str) -> str:
    """Gently soften shouting exclamation marks outside markup tokens for ASMR delivery."""
    if not text or ("!" not in text and "！" not in text):
        return text
    # Split around tags/brackets so control payloads are never rewritten.
    parts = re.split(r"(<[^<>\r\n]+>|\[[^\[\]\r\n]+\]|［[^［］\r\n]+］)", text)
    for index in range(0, len(parts), 2):
        segment = parts[index]
        if not segment:
            continue
        segment = _EXCLAIM_ZH_RE.sub("……", segment)
        segment = _EXCLAIM_ASCII_RE.sub("...", segment)
        parts[index] = segment
    return "".join(parts)


def _strip_non_breeze_markup(text: str) -> str:
    """Drop angle tags and non-Breeze bracket cues while keeping Breeze's 34 official tags."""
    cleaned = _ANGLE_STYLE_TAG_RE.sub("", text)

    def _keep_breeze_only(match):
        token = match.group(1).strip()
        return match.group(0) if token in _BREEZE_ALLOWED_BRACKETS else ""

    return _GENERIC_BRACKET_RE.sub(_keep_breeze_only, cleaned).strip()


@dataclass(frozen=True)
class AsmrRuntimeConfig:
    """Per-turn ASMR runtime settings forwarded from ``VoiceReplyPolicy``."""

    enabled: bool = False
    mode: str = "auto"
    reference_id: str = ""
    dsp_profile: str = "close_whisper"
    ear_motion: str = "auto"
    qq_stereo_mode: str = "voice_bubble_mono_safe"
    room_tone: str = "off"
    platform: str = ""
    emo_audio: str = ""
    hrir_path: str = ""

    @classmethod
    def from_policy(cls, policy, *, platform: str = "", emo_audio: str = "", hrir_path: str = "") -> "AsmrRuntimeConfig":
        if policy is None or not bool(getattr(policy, "asmr_enabled", False)):
            return cls(enabled=False, platform=str(platform or ""))
        return cls(
            enabled=True,
            mode=str(getattr(policy, "asmr_mode", "auto") or "auto"),
            reference_id=str(getattr(policy, "asmr_reference_id", "") or "").strip(),
            dsp_profile=str(getattr(policy, "asmr_dsp_profile", "close_whisper") or "close_whisper"),
            ear_motion=str(getattr(policy, "asmr_ear_motion", "auto") or "auto"),
            qq_stereo_mode=str(getattr(policy, "asmr_qq_stereo_mode", "voice_bubble_mono_safe") or "voice_bubble_mono_safe"),
            room_tone=str(getattr(policy, "asmr_room_tone", "off") or "off"),
            platform=str(platform or "").strip().lower(),
            emo_audio=str(emo_audio or "").strip(),
            hrir_path=str(hrir_path or "").strip(),
        )


def resolve_effective_voice_cue(speech, config: AsmrRuntimeConfig | None) -> VoiceDeliveryCue:
    """Resolve the active delivery cue by combining authored markup and ASMR config.

    - When ``config`` is absent or ``config.enabled`` is False, ASMR is strictly
      disabled (``mode="normal"``) with zero overhead or behavior change.
    - When ``config.mode == "always"``, non-ASMR speech is upgraded to ASMR.
    - When ``config.mode in {"auto", "manual"}``, ASMR activates solely when the
      dialogue model explicitly authored ``mode="asmr"`` on ``<pc_tts>``.
    - ``config.ear_motion`` refines the effective ear placement when ASMR is active.
    """
    base = speech_delivery_cue(speech)
    if config is None or not config.enabled:
        if not base.is_asmr and base.ear == "center" and base.closeness == "normal" and base.pace == "normal":
            return base
        return VoiceDeliveryCue(lang=base.lang) if base.lang else DEFAULT_VOICE_DELIVERY_CUE

    mode = "asmr" if (base.is_asmr or config.mode == "always") else "normal"
    if mode != "asmr":
        return VoiceDeliveryCue(lang=base.lang) if base.lang else DEFAULT_VOICE_DELIVERY_CUE

    ear = base.ear
    if config.ear_motion == "center_close":
        ear = "center"
    elif config.ear_motion == "gentle_sway" and ear == "center":
        ear = "pan_lr"

    closeness = base.closeness if base.closeness != "normal" else "close"
    return replace(base, mode="asmr", ear=ear, closeness=closeness)


@dataclass(frozen=True)
class AsmrSynthesisContext:
    """Normalized inputs for adapting one speech chunk to a target TTS backend."""

    cue: VoiceDeliveryCue
    language: str = ""
    provider_type: str = ""
    model: str = ""
    asmr_reference_id: str = ""
    asmr_emo_audio: str = ""
    existing_instructions: str = ""
    existing_voice_override: str = ""

    def resolved_language(self) -> str:
        if self.language in VOICE_LANGUAGES:
            return self.language
        if self.cue.lang in VOICE_LANGUAGES:
            return self.cue.lang
        return ""

    def resolved_voice_override(self) -> str:
        if self.existing_voice_override.strip():
            return self.existing_voice_override.strip()
        if self.cue.is_asmr and self.asmr_reference_id.strip():
            return self.asmr_reference_id.strip()
        return ""


@dataclass(frozen=True)
class AsmrAdaptedRequest:
    """Backend-ready speech payload, voice swap, and instruction parameters."""

    adapter_name: str
    text: str
    voice_override: str = ""
    instructions: str = ""
    extra_params: tuple[tuple[str, str], ...] = ()
    applied: bool = False

    def extra_params_dict(self) -> dict[str, str]:
        return dict(self.extra_params)


class AsmrEngineAdapter(Protocol):
    """Protocol implemented by each engine-specific ASMR adapter."""

    name: str

    def matches(self, provider_type: str, model: str) -> bool:
        ...

    def adapt(self, text: str, ctx: AsmrSynthesisContext) -> AsmrAdaptedRequest:
        ...


class FishAudioAsmrAdapter:
    """Adapt Fish Audio Drama-3 / S3 Pro / S2 / S1 for ASMR whisper synthesis.

    - Optional ``asmr_reference_id`` swaps reference_id only on ASMR turns and
      cleanly reverts to the primary voice on normal turns.
    - When ``asmr_reference_id`` is blank, reuses the primary voice seamlessly
      while normalizing inline whisper/soft markup appropriate to the model family.
    """

    name = "fish_audio"

    def matches(self, provider_type: str, model: str) -> bool:
        folded_type = _fold_identifier(provider_type)
        if "fishaudio" in folded_type:
            return True
        return bool(classify_fish_model_family(model))

    def adapt(self, text: str, ctx: AsmrSynthesisContext) -> AsmrAdaptedRequest:
        voice_override = ctx.resolved_voice_override()
        body = _soften_asmr_punctuation(text.strip())
        if not body:
            return AsmrAdaptedRequest(
                adapter_name=self.name,
                text="",
                voice_override=voice_override,
                instructions=ctx.existing_instructions,
                applied=True,
            )
        if _FISH_EXISTING_WHISPER_RE.search(body) is None:
            family = classify_fish_model_family(ctx.model)
            is_whisper = ctx.cue.closeness != "close"
            if family == "s1":
                prefix = "(whispering) " if is_whisper else "(soft tone) "
                body = prefix + body
            elif family == "s2":
                prefix = "[whisper]" if is_whisper else "[soft]"
                body = prefix + body
            else:
                # Drama-3, S3 Pro, and newer Fish models accept balanced <whisper>/<soft> tags.
                tag = "whisper" if is_whisper else "soft"
                body = f"<{tag}>{body}</{tag}>"
        return AsmrAdaptedRequest(
            adapter_name=self.name,
            text=body,
            voice_override=voice_override,
            instructions=ctx.existing_instructions,
            applied=True,
        )


def _natural_asmr_instruct(ctx: AsmrSynthesisContext, *, style_prefix: str = "") -> str:
    lang = ctx.resolved_language()
    whisper = ctx.cue.closeness == "whisper"
    slow = ctx.cue.pace == "slow"
    if lang == "ja":
        base = (
            "耳元でささやくように、とても小さく優しい息づかいで話してください"
            if whisper
            else "耳元に近い距離感で、柔らかく落ち着いた声で優しく話してください"
        )
        if slow:
            base += "。テンポはゆっくり、句読点で自然に間を取ってください"
    elif lang == "en":
        base = (
            "Speak in an intimate, very soft close-mic whisper with gentle breathiness"
            if whisper
            else "Speak softly and intimately close to the microphone in a calm, warm tone"
        )
        if slow:
            base += ", at a slow, unhurried pace with natural pauses"
    else:
        base = (
            "用极轻的气声贴近耳边温柔低语"
            if whisper
            else "贴近耳边用轻柔舒缓的低声说话"
        )
        if slow:
            base += "，语速放慢，句间自然停顿"
    return f"{style_prefix}{base}" if style_prefix else base


class CosyVoiceAsmrAdapter:
    """Adapt CosyVoice / Fun-CosyVoice backends via clean ``instruct_text``."""

    name = "cosyvoice"

    def matches(self, provider_type: str, model: str) -> bool:
        return "cosyvoice" in _fold_identifier(provider_type) or "cosyvoice" in _fold_identifier(model)

    def adapt(self, text: str, ctx: AsmrSynthesisContext) -> AsmrAdaptedRequest:
        cleaned = _soften_asmr_punctuation(visible_speech(text).strip())
        instruct = _natural_asmr_instruct(ctx)
        return AsmrAdaptedRequest(
            adapter_name=self.name,
            text=cleaned,
            voice_override=ctx.resolved_voice_override(),
            instructions=instruct,
            extra_params=(("instruct_text", instruct),),
            applied=True,
        )


class Qwen3AsmrAdapter:
    """Adapt Qwen3-TTS / DashScope Qwen voice backends via style ``instruct_text``."""

    name = "qwen3_tts"

    def matches(self, provider_type: str, model: str) -> bool:
        folded_type = _fold_identifier(provider_type)
        folded_model = _fold_identifier(model)
        if "cosyvoice" in folded_type or "cosyvoice" in folded_model:
            return False
        return (
            "qwen3tts" in folded_type
            or "qwen3tts" in folded_model
            or "qwentts" in folded_type
            or "qwentts" in folded_model
            or ("dashscope" in folded_type and "qwen" in folded_model)
        )

    def adapt(self, text: str, ctx: AsmrSynthesisContext) -> AsmrAdaptedRequest:
        cleaned = _soften_asmr_punctuation(visible_speech(text).strip())
        instruct = _natural_asmr_instruct(ctx)
        return AsmrAdaptedRequest(
            adapter_name=self.name,
            text=cleaned,
            voice_override=ctx.resolved_voice_override(),
            instructions=instruct,
            extra_params=(("instruct_text", instruct),),
            applied=True,
        )


class IndexTTS2AsmrAdapter:
    """Adapt IndexTTS2 with emotion cue prefix and optional decoupled ``emo_audio_prompt``."""

    name = "indextts2"

    def matches(self, provider_type: str, model: str) -> bool:
        return "indextts" in _fold_identifier(provider_type) or "indextts" in _fold_identifier(model)

    def adapt(self, text: str, ctx: AsmrSynthesisContext) -> AsmrAdaptedRequest:
        raw = text.strip()
        has_prefix = bool(_INDEXTTS_EMOTION_PREFIX_RE.match(raw))
        if has_prefix:
            body = _soften_asmr_punctuation(_ANGLE_STYLE_TAG_RE.sub("", raw).strip())
        else:
            cleaned = _soften_asmr_punctuation(visible_speech(raw).strip())
            if cleaned:
                if ctx.cue.closeness == "close":
                    mood = "贴耳轻柔低语"
                else:
                    mood = "轻柔耳语，极轻气声"
                if ctx.cue.pace == "slow":
                    mood += "，语速放慢"
                body = f"[情绪：{mood}]{cleaned}"
            else:
                body = ""
        extra: list[tuple[str, str]] = []
        emo_audio = ctx.asmr_emo_audio.strip()
        if emo_audio:
            extra.append(("emo_audio_prompt", emo_audio))
        return AsmrAdaptedRequest(
            adapter_name=self.name,
            text=body,
            voice_override=ctx.resolved_voice_override(),
            instructions=ctx.existing_instructions,
            extra_params=tuple(extra),
            applied=True,
        )


class BreezeAsmrAdapter:
    """Adapt Breeze TTS using sensory-only ``<pc_instr>`` guidance and ``[耳语]``."""

    name = "breeze"

    def matches(self, provider_type: str, model: str) -> bool:
        folded_type = _fold_identifier(provider_type)
        folded_model = _fold_identifier(model)
        return "breeze" in folded_type or "breeze" in folded_model

    def adapt(self, text: str, ctx: AsmrSynthesisContext) -> AsmrAdaptedRequest:
        body = _soften_asmr_punctuation(_strip_non_breeze_markup(text))
        lang = ctx.resolved_language()
        if body and lang in ("", "zh") and "[耳语]" not in body:
            body = "[耳语]" + body
        # Strictly sensory/loudness phrasing (no pitch-direction words or numeric percentages,
        # honoring Breeze's official instruction specification).
        if ctx.cue.closeness == "close":
            asmr_note = "贴近耳边压轻音量，气息柔和放松，保持原本音色，不要急促。"
        else:
            asmr_note = "贴近耳边压到耳语音量，气息柔和轻缓，保持原本音色，不要急促。"
        if ctx.cue.pace == "slow":
            asmr_note += "语速放慢，句间留出自然停顿。"
        existing = ctx.existing_instructions.strip()
        if existing:
            if asmr_note in existing:
                combined = existing
            else:
                combined = f"{existing}\n{asmr_note}"
        else:
            combined = asmr_note
        combined = combined[:MAX_PC_INSTRUCTION_CHARS]
        return AsmrAdaptedRequest(
            adapter_name=self.name,
            text=body,
            voice_override=ctx.resolved_voice_override(),
            instructions=combined,
            applied=True,
        )


class AsmrAdapterRegistry:
    """Declarative ordered registry resolving TTS backends to ASMR adapters."""

    def __init__(self, adapters: tuple[AsmrEngineAdapter, ...] = ()):
        self._adapters: list[AsmrEngineAdapter] = list(adapters)

    def register(self, adapter: AsmrEngineAdapter) -> None:
        self._adapters = [item for item in self._adapters if item.name != adapter.name]
        self._adapters.append(adapter)

    @property
    def adapter_names(self) -> tuple[str, ...]:
        return tuple(adapter.name for adapter in self._adapters)

    def resolve(self, provider_type: str, model: str) -> AsmrEngineAdapter | None:
        for adapter in self._adapters:
            if adapter.matches(provider_type, model):
                return adapter
        return None

    def adapt(self, text: str, ctx: AsmrSynthesisContext) -> AsmrAdaptedRequest:
        """Adapt speech for the target backend when ``ctx.cue.is_asmr`` is True."""
        if not ctx.cue.is_asmr:
            return AsmrAdaptedRequest(
                adapter_name="passthrough",
                text=text,
                voice_override=ctx.existing_voice_override.strip(),
                instructions=ctx.existing_instructions,
                applied=False,
            )
        adapter = self.resolve(ctx.provider_type, ctx.model)
        if adapter is None:
            return AsmrAdaptedRequest(
                adapter_name="generic",
                text=_soften_asmr_punctuation(text.strip()),
                voice_override=ctx.resolved_voice_override(),
                instructions=ctx.existing_instructions,
                applied=True,
            )
        return adapter.adapt(text, ctx)


DEFAULT_ASMR_ADAPTER_REGISTRY = AsmrAdapterRegistry(
    (
        FishAudioAsmrAdapter(),
        CosyVoiceAsmrAdapter(),
        Qwen3AsmrAdapter(),
        IndexTTS2AsmrAdapter(),
        BreezeAsmrAdapter(),
    )
)
