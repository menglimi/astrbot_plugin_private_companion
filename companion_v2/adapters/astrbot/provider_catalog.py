"""Adapters for the text providers currently loaded by AstrBot.

Two different limits live here and must not be derived from each other:

* ``model.max_output_tokens`` is the default output budget of a task: how long
  the next request should be unless the task configuration says otherwise;
* a provider's ``maximum_output_tokens`` is an assertion about what that
  provider accepts in one call, so it decides whether a task configuration is
  valid at all.

Sharing one number used to mean a task could never ask for more than the global
default, and raising it was refused in the provider's name even though nobody
had ever declared a ceiling for that provider. Undeclared providers therefore
carry the product ceiling; an explicit per-provider declaration still wins and
may be smaller.
"""

from dataclasses import dataclass, replace
import json
from logging import getLogger

from companion_v2.execution.models import ProviderBinding, TaskError
from companion_v2.model_gateway.fallbacks import fallback_ids
from companion_v2.model_gateway.models import MAX_MODEL_OUTPUT_TOKENS, provider_supports_task
from .provider import AstrBotTextProvider, UsageTariff, provider_fingerprint

logger = getLogger(__name__)


@dataclass(frozen=True)
class TextProviderSettings:
    provider_id: str
    tariff: UsageTariff
    maximum_output_tokens: int = MAX_MODEL_OUTPUT_TOKENS
    maximum_input_estimate: int = 131072
    output_parameter: str = "max_tokens"
    streaming: bool = False
    # 对话温度：None 表示不写这个键、沿用 provider 默认。
    conversation_temperature: float | None = None
    # 后台结构化任务是否锁 temperature=0；默认关，关掉时后台任务也不写这个键。
    background_temperature_locked: bool = False

    def __post_init__(self):
        if (type(self.provider_id) is not str or not self.provider_id.strip()
                or self.provider_id != self.provider_id.strip() or len(self.provider_id) > 512):
            raise ValueError("model provider ID is invalid")
        if not isinstance(self.tariff, UsageTariff):
            raise ValueError("model provider tariff is invalid")
        if (type(self.maximum_output_tokens) is not int
                or not 1 <= self.maximum_output_tokens <= MAX_MODEL_OUTPUT_TOKENS):
            raise ValueError("model provider output limit is invalid")
        if (type(self.maximum_input_estimate) is not int
                or not 1024 <= self.maximum_input_estimate <= 1000000):
            raise ValueError("model provider input estimate is invalid")
        if self.output_parameter not in ("max_tokens", "max_completion_tokens"):
            raise ValueError("model provider output parameter is invalid")
        if type(self.streaming) is not bool:
            raise ValueError("model provider streaming switch is invalid")
        if self.conversation_temperature is not None and (
                type(self.conversation_temperature) not in (int, float)
                or isinstance(self.conversation_temperature, bool)
                or not 0.0 <= float(self.conversation_temperature) <= 2.0):
            raise ValueError("model provider conversation temperature is invalid")
        if type(self.background_temperature_locked) is not bool:
            raise ValueError("model provider background temperature switch is invalid")


class TextVideoProvider:
    """Keep AstrBot's text transport while sending original video through GenAI."""

    def __init__(self, text, video):
        self.text, self.video = text, video
        if text.provider_id != video.provider_id or text.native is not video.native:
            raise TaskError("host_provider_changed", "text and video adapters refer to different providers")

    def __getattr__(self, name):
        return getattr(self.text, name)

    def _current(self):
        self.text._current()
        self.video._current()
        if self.text.native is not self.video.native:
            raise TaskError("host_provider_changed", "text and video adapters refer to different providers")

    def local_provider(self):
        provider = self.text.local_provider()
        if "video" not in self.video.local_provider().capabilities:
            raise ValueError("native video adapter does not declare video input")
        capabilities = provider.capabilities + (("video",) if "video" not in provider.capabilities else ())
        return replace(provider, capabilities=capabilities, reserve=self.reserve,
                       generate=self.generate, transport="astrbot_gemini_text_video")

    def reserve(self, envelope):
        adapter = self.video if envelope.original.native_video_input else self.text
        return adapter.reserve(envelope)

    async def generate(self, envelope):
        adapter = self.video if envelope.original.native_video_input else self.text
        return await adapter.generate(envelope)

    async def probe(self):
        return await self.video.probe()


def _genai_video_modality_allowed(native):
    config = getattr(native, "provider_config", None)
    if not isinstance(config, dict):
        return True
    declared = config.get("modalities")
    if not isinstance(declared, list) or not declared:
        return True
    modalities = {item.strip().casefold() for item in declared if isinstance(item, str) and item.strip()}
    if not modalities:
        return True
    return "video" in modalities or "audio" in modalities


def attach_native_video(context, *, bridge, native_types, text, settings):
    """Expose native video for a verified dual-surface provider."""
    video_type = getattr(native_types, "video_provider_type", None)
    if video_type is None or not isinstance(text.native, video_type) or not _genai_video_modality_allowed(text.native):
        return text
    video = native_types.video_provider_factory(context, bridge, native_types, text.native, settings)
    return TextVideoProvider(text, video)


def _provider_id(native):
    meta = native.meta() if callable(getattr(native, "meta", None)) else None
    return str(getattr(meta, "id", "") or getattr(native, "id", "")
               or getattr(native, "provider_config", {}).get("id", "")).strip()


def _text_provider(native_types, native):
    """Registered text class, or any provider exposing the AstrBot text surface."""
    checker = getattr(native_types, "is_text_provider", None)
    if callable(checker):
        if bool(checker(native)):
            return True
    elif isinstance(native, getattr(native_types, "provider_types", ()) or ()):
        return True
    # A provider may expose only the public text_chat method.  The adapter
    # handles it through the compatibility transport instead of dropping it.
    return callable(getattr(native, "text_chat", None))


UNAVAILABLE_REASON_CHARS = 180


def _unavailable_detail(error):
    """Bounded single-line reason for one provider the catalog cannot wrap.

    The type name alone cannot separate a configuration refusal from a defect:
    ``AstrBotTextProvider`` raises ``ValueError`` for a wrong class, an
    unusable streaming request and an overriding ``custom_extra_body``, while
    this module raises ``TaskError`` when the host swaps the provider during
    assembly. Every one of those messages is a fixed contract string written by
    this plugin, never user text, so quoting it is safe; anything unrecognized
    keeps the historical type name only.
    """
    if isinstance(error, TaskError):
        return f"{type(error).__name__} code={error.code}"
    if isinstance(error, (TypeError, ValueError)):
        reason = " ".join(str(error).split())[:UNAVAILABLE_REASON_CHARS]
        if reason:
            return f"{type(error).__name__}: {reason}"
    return type(error).__name__


def loaded_routing(fallback_provider_id, replacement_rules, provider_ids):
    """Keep saved default routes only while their AstrBot providers are loaded."""
    available = frozenset(provider_ids)
    from companion_v2.model_gateway.fallbacks import fallback_ids

    fallback = "\n".join(item for item in fallback_ids(fallback_provider_id) if item in available)
    raw = json.loads(replacement_rules or "[]")
    rules = raw if type(raw) is list else [raw]
    active = [rule for rule in rules if (not isinstance(rule, dict)
              or rule.get("enabled", True) is False or rule.get("provider_id") in available)]
    if fallback != fallback_provider_id or len(active) != len(rules):
        logger.warning("Ignoring saved model routes for AstrBot providers that are not currently loaded")
    encoded = replacement_rules if len(active) == len(rules) else json.dumps(active, ensure_ascii=False, separators=(",", ":"))
    return fallback, encoded


def apply_global_fallback_profiles(profiles, fallback_provider_id, local_providers):
    """Apply capability-checked global default fallbacks to every task profile without one."""
    backups = fallback_ids(fallback_provider_id)
    if not backups:
        return profiles
    providers_by_id = dict(local_providers)
    updated = []
    for profile in profiles:
        if profile.default_fallback:
            updated.append(profile)
            continue
        eligible = [
            provider_id for provider_id in backups
            if provider_id != profile.default_provider
            and provider_id in providers_by_id
            and provider_supports_task(profile.kind, profile.capabilities, providers_by_id[provider_id])
        ]
        if eligible:
            updated.append(replace(profile, default_fallback="\n".join(eligible)))
        else:
            updated.append(profile)
    return tuple(updated)


def assemble_providers(context, *, bridge, native_types, primary_id, additional=(), defaults=None,
                       only_ids=None, tariff_resolver=None):
    """Expose every loaded, verified AstrBot text provider to V2 routing.

    ``additional`` remains a compatibility layer for existing installations that
    saved per-provider limits or tariffs. It no longer controls availability.

    ``defaults`` supplies the shared tariff, input estimate, output parameter and
    streaming choice. Its ``maximum_output_tokens`` is deliberately not copied to
    providers that declare no limit of their own: that field is a task budget,
    while the provider ceiling is the product ceiling ``MAX_MODEL_OUTPUT_TOKENS``.
    """
    additional = tuple(additional)
    only_ids = frozenset(only_ids) if only_ids is not None else None
    overrides = {item.provider_id: item for item in additional}
    if len(overrides) != len(additional) or primary_id in overrides:
        raise ValueError("model provider profiles must have distinct IDs")
    if defaults is None:
        defaults = TextProviderSettings(primary_id, UsageTariff.unconfigured())
    if not isinstance(defaults, TextProviderSettings):
        raise TypeError("default model provider profile is invalid")

    adapters = []
    inventory_reader = getattr(context, "get_all_providers", None)
    inventory = list(inventory_reader() or []) if callable(inventory_reader) else []
    candidates = []
    seen = set()
    for native in inventory:
        # Dual-surface providers keep the text adapter and add a native video
        # transport for requests carrying the original video bytes.
        if _text_provider(native_types, native):
            adapter_kind = "text"
        elif (native_types.video_provider_type is not None
              and isinstance(native, native_types.video_provider_type)
              and _genai_video_modality_allowed(native)):
            adapter_kind = "video"
        else:
            continue
        try:
            provider_id = _provider_id(native)
        except (AttributeError, TypeError, ValueError) as error:
            logger.warning("Loaded AstrBot provider has no readable ID and stays unavailable to V2 (%s)",
                           _unavailable_detail(error))
            continue
        if (not provider_id or provider_id in seen or provider_id == primary_id
                or only_ids is not None and provider_id not in only_ids):
            continue
        seen.add(provider_id)
        candidates.append((provider_id, native, adapter_kind))

    for provider_id, native, adapter_kind in candidates:
        settings = overrides.get(provider_id) or replace(defaults, provider_id=provider_id,
                                                        maximum_output_tokens=MAX_MODEL_OUTPUT_TOKENS)
        try:
            if context.get_provider_by_id(provider_id) is not native:
                raise TaskError("host_provider_changed", "AstrBot provider changed during model assembly")
            if adapter_kind == "video":
                adapter = native_types.video_provider_factory(context, bridge, native_types, native, settings)
            else:
                adapter = AstrBotTextProvider(context, bridge=bridge,
                    binding=ProviderBinding("model.text", provider_id, native_types.version, provider_fingerprint(native)),
                    provider_id=provider_id, version=native_types.version,
                    provider_type=getattr(native_types, "provider_types", native_types.provider),
                    function_tool_type=native_types.function_tool, tool_set_type=native_types.tool_set,
                    tariff=settings.tariff, maximum_output_tokens=settings.maximum_output_tokens,
                    maximum_input_estimate=settings.maximum_input_estimate, output_parameter=settings.output_parameter,
                    streaming=settings.streaming, tariff_resolver=tariff_resolver,
                    conversation_temperature=settings.conversation_temperature,
                    background_temperature_locked=settings.background_temperature_locked)
                adapter = attach_native_video(context, bridge=bridge, native_types=native_types,
                                              text=adapter, settings=settings)
            if adapter.native is not native:
                raise TaskError("host_provider_changed", "AstrBot provider changed during model assembly")
            adapter._current()
        except (TaskError, TypeError, ValueError, AttributeError, KeyError) as error:
            if provider_id in overrides:
                raise
            logger.warning("Loaded AstrBot %s provider %s is unavailable to V2 (%s)", adapter_kind,
                           provider_id, _unavailable_detail(error))
            continue
        adapters.append(adapter)
    return tuple(adapters)
