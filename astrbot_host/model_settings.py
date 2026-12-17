"""Parse native provider profiles and reply routing without loading credentials."""

from collections.abc import Mapping

from companion_v2.adapters.astrbot.provider import UsageTariff
from companion_v2.adapters.astrbot.provider_catalog import TextProviderSettings
from companion_v2.execution.models import encode
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind
from companion_v2.model_gateway.fallbacks import fallback_ids
from companion_v2.model_gateway.models import (
    BACKGROUND_REASONING_POLICIES,
    BACKGROUND_STREAMING_POLICIES,
    DEFAULT_BACKGROUND_STREAMING_POLICY,
    DEFAULT_BACKGROUND_REASONING_POLICY,
    MAX_MODEL_OUTPUT_TOKENS,
    REASONING_POLICIES,
    provider_supports_task,
)
from companion_v2.model_gateway.replacement_rules import checked_rules


# 结构任务（表达学习、审阅、书写等）一次至少要这么多 token；插件全局
# 「最大输出 Token」低于它时，插件按这个下限上报 provider 能力，否则这些任务
# 根本存不下来。管理面据此解释「为什么全局写 2048、界面显示 8192」。
PROVIDER_OUTPUT_FLOOR = 8192


def configured_fallback_ids(model):
    """AstrBot inserts the new empty list into existing plugin settings."""
    return (fallback_ids(model.get("fallback_provider_ids"))
            or fallback_ids(model.get("fallback_provider_id")))


def requested_fallback_ids(data, model):
    if "fallback_provider_ids" in data:
        raw_fallbacks = data["fallback_provider_ids"]
        if "fallback_provider_id" in data:
            raise ValueError("provide one ordered fallback list")
        if isinstance(raw_fallbacks, str):
            return fallback_ids(raw_fallbacks, strict=False)
        if not isinstance(raw_fallbacks, list):
            raise ValueError("provide one ordered fallback list")
        return fallback_ids(raw_fallbacks, strict=True)
    saved = configured_fallback_ids(model)
    if "fallback_provider_id" not in data:
        return saved
    value = data["fallback_provider_id"]
    if not isinstance(value, str) or any(char in value for char in "\r\n"):
        raise ValueError("the legacy fallback must be one provider ID")
    legacy = fallback_ids(value, strict=True)
    return saved if legacy and legacy == saved[:1] else legacy


def write_fallback_ids(model, ids):
    model["fallback_provider_ids"] = list(ids)
    model["fallback_provider_id"] = next(iter(ids), "")


def provider_output_limit_rows(providers, *, plugin_global, primary_id, floor=PROVIDER_OUTPUT_FLOOR):
    """Tell the management page where a reported provider ceiling came from.

    The reply provider's ceiling is ``max(插件全局「最大输出 Token」, 地板)``,
    not a capability the AstrBot provider declared: raising the global setting is
    what actually moves it. Without that fact the unsaved-limit hint can only
    say "超过所选模型提供方的 N", and the operator goes looking in the provider
    settings, where the number does not exist. Every other provider keeps
    ``host_provider`` so its wording is unchanged.
    """
    rows = []
    for row in providers:
        if not isinstance(row, dict):
            rows.append(row)
            continue
        item = dict(row)
        from_plugin = bool(primary_id) and item.get("id") == primary_id
        item["max_output_tokens_basis"] = "plugin_global" if from_plugin else "host_provider"
        item["plugin_global_max_output_tokens"] = plugin_global
        if from_plugin and plugin_global < floor:
            item["floor_applied"] = floor
        rows.append(item)
    return rows


CONVERSATION_PROVIDER_KINDS = frozenset((
    "conversation.reply",
    "conversation.poke_reply",
    "proactive.plan",
    "proactive.compose",
))


def live_global_auto_provider(native_context, *, config_reader, native_types=None, provider_resolver=None):
    """Resolve the live global default text provider for background tasks without restart.

    When plugin ``model.provider_id`` is explicitly set and differs from the
    boot-time profile default, return that live configured provider (if loaded
    and capability-compatible) so tasks following the global default never fall
    back to a startup-frozen provider ID. When ``model.provider_id`` is blank,
    follow AstrBot's live default text provider.
    """
    def _supports_candidate(candidate_id, profile):
        required_caps = tuple(getattr(profile, "capabilities", ()) or ("text",))
        if callable(provider_resolver):
            local = provider_resolver(candidate_id)
            if local is None or not provider_supports_task(profile.kind, required_caps, local):
                return False
            return True
        from .bootstrap_provider import provider_capabilities
        from .live_provider_catalog import get_live_provider
        native = get_live_provider(native_context, candidate_id, kind="text")
        if native is None:
            return False
        video_type = getattr(native_types, "video_provider_type", None)
        caps = set(provider_capabilities(native, video_type=video_type))
        return set(required_caps).issubset(caps)

    def resolve(_context, profile):
        if native_context is None:
            return None
        config = config_reader() if callable(config_reader) else config_reader
        model_cfg = config.get("model", {}) if isinstance(config, Mapping) else {}
        configured_id = str(model_cfg.get("provider_id") or "").strip() if isinstance(model_cfg, Mapping) else ""
        if configured_id:
            if configured_id == str(getattr(profile, "default_provider", "") or "").strip():
                return None
            return configured_id if _supports_candidate(configured_id, profile) else None
        from .bootstrap_provider import (
            resolve_bootstrap_provider,
            text_provider_predicate,
        )
        expected_type = text_provider_predicate(native_types)
        selection = resolve_bootstrap_provider(native_context, expected_type, "")
        if selection.source != "auto" or not selection.provider_id:
            return None
        candidate_id = selection.provider_id
        return candidate_id if _supports_candidate(candidate_id, profile) else None
    return resolve


live_global_default_provider = live_global_auto_provider


def read_astrbot_fallback_provider_ids(native_context, *, umo: str | None = None) -> tuple[str, ...]:
    """Read AstrBot's configured fallback_provider_ids across stock <= 4.29 and 4.30+."""
    if native_context is None:
        return ()
    getter = getattr(native_context, "get_config", None)
    if not callable(getter):
        return ()
    try:
        cfg = getter(umo=umo) if umo is not None else getter()
    except TypeError:
        try:
            cfg = getter()
        except Exception:
            return ()
    except Exception:
        return ()
    if not isinstance(cfg, Mapping):
        return ()

    candidates = []
    # 1. AstrBot 4.30+: agent.config.model.fallback_provider_ids (nested or flat dotted key)
    agent = cfg.get("agent")
    if isinstance(agent, Mapping):
        agent_cfg = agent.get("config")
        agent_model = agent_cfg.get("model") if isinstance(agent_cfg, Mapping) else None
        if isinstance(agent_model, Mapping) and agent_model.get("fallback_provider_ids") is not None:
            candidates.append(agent_model.get("fallback_provider_ids"))
    if cfg.get("agent.config.model.fallback_provider_ids") is not None:
        candidates.append(cfg.get("agent.config.model.fallback_provider_ids"))

    # 2. AstrBot <= 4.29: agent_runner.config.model.fallback_provider_ids or agent_runner.fallback_provider_ids
    runner = cfg.get("agent_runner")
    if isinstance(runner, Mapping):
        runner_cfg = runner.get("config")
        runner_model = runner_cfg.get("model") if isinstance(runner_cfg, Mapping) else None
        if isinstance(runner_model, Mapping) and runner_model.get("fallback_provider_ids") is not None:
            candidates.append(runner_model.get("fallback_provider_ids"))
        if runner.get("fallback_provider_ids") is not None:
            candidates.append(runner.get("fallback_provider_ids"))

    # 3. Older AstrBot <= 4.28: provider_settings.fallback_chat_models
    provider_settings = cfg.get("provider_settings")
    if isinstance(provider_settings, Mapping) and provider_settings.get("fallback_chat_models") is not None:
        candidates.append(provider_settings.get("fallback_chat_models"))

    for raw in candidates:
        parsed = fallback_ids(raw)
        if parsed:
            return parsed
    return ()


def host_fallback_provider_resolver(native_context, *, config_reader=None):
    """Inherit plugin global fallback chain first, else AstrBot's configured fallback_provider_ids."""
    def resolve(context, _profile):
        if config_reader is not None:
            config = config_reader() if callable(config_reader) else config_reader
            model_cfg = config.get("model", {}) if isinstance(config, Mapping) else {}
            if isinstance(model_cfg, Mapping):
                configured = configured_fallback_ids(model_cfg)
                if configured:
                    return configured
        umo = None
        scope = getattr(context, "scope", None)
        if scope is not None:
            message_type = {ScopeKind.PRIVATE: "FriendMessage", ScopeKind.GROUP: "GroupMessage"}.get(scope.kind)
            if message_type is not None and getattr(scope, "platform", "") and getattr(scope, "native_scope_id", ""):
                umo = f"{scope.platform}:{message_type}:{scope.native_scope_id}"
        return read_astrbot_fallback_provider_ids(native_context, umo=umo)
    return resolve


def normalize_background_reasoning_policy(
    value,
    *,
    default: str = DEFAULT_BACKGROUND_REASONING_POLICY,
    strict: bool = False,
) -> str:
    """Normalize plugin-level ``background_reasoning_policy`` to the 4 canonical modes.

    Accepts ``inherit`` (default), ``smart``, ``low``, ``off`` and maps legacy
    ``minimal`` to ``low``. Raises ``ValueError`` when ``strict=True`` and the
    input is unrecognized.
    """
    if value is None:
        return default
    if type(value) is not str:
        if strict:
            raise ValueError("background reasoning policy must be a string")
        return default
    cleaned = value.strip().lower()
    if not cleaned:
        return default
    if cleaned == "minimal":
        return "low"
    if cleaned in BACKGROUND_REASONING_POLICIES:
        return cleaned
    if strict:
        raise ValueError("background reasoning policy must be inherit, smart, low, or off")
    return default


def background_reasoning_policy_resolver(config_reader):
    """Resolve plugin-level background reasoning policy (defaults to ``inherit``).

    - Foreground tasks always return ``None`` (never altered).
    - Explicit per-task overrides in ``model.reasoning_policies[kind]`` win.
    - Global ``model.background_reasoning_policy`` defaults to ``"inherit"``,
      strictly respecting AstrBot Model Provider page settings.
    - Creative/narrative background tasks whose profile defaults to ``"inherit"``
      remain ``"inherit"`` under global ``smart`` / ``low`` / ``off`` unless
      explicitly overridden per task.
    """
    def resolve(_context, profile):
        if getattr(profile, "lane", None) is None or profile.lane.value != "background":
            return None
        config = config_reader() if callable(config_reader) else config_reader
        model_cfg = config.get("model", {}) if isinstance(config, Mapping) else {}
        if isinstance(model_cfg, Mapping):
            per_task = model_cfg.get("reasoning_policies")
            if isinstance(per_task, Mapping):
                task_value = per_task.get(profile.kind)
                if isinstance(task_value, str):
                    cleaned_task = task_value.strip().lower()
                    if cleaned_task in REASONING_POLICIES:
                        return cleaned_task
            global_value = model_cfg.get("background_reasoning_policy")
            if isinstance(global_value, str):
                cleaned = global_value.strip().lower()
                if cleaned in REASONING_POLICIES:
                    if cleaned != "inherit" and getattr(profile, "reasoning_policy", "inherit") == "inherit":
                        return "inherit"
                    return cleaned
        return DEFAULT_BACKGROUND_REASONING_POLICY
    return resolve


MIN_BACKGROUND_THINKING_OUTPUT_CAP = 256
MAX_BACKGROUND_THINKING_OUTPUT_CAP = 1_048_576


def normalize_background_thinking_max_output_tokens(
    value,
    *,
    strict: bool = False,
) -> int | None:
    """Normalize optional ``background_thinking_max_output_tokens`` override.

    - ``None``, ``""``, ``0``, and ``"0"`` all normalize to ``None`` (auto: follow
      provider ceiling without artificial truncation).
    - Positive integers are validated/clamped to ``[256, 1048576]``.
    - Raises ``ValueError`` on invalid/out-of-range values when ``strict=True``.
    """
    if value is None:
        return None
    if type(value) is bool:
        if strict:
            raise ValueError("background thinking max output tokens must be 0 (auto) or an integer between 256 and 1048576")
        return None
    parsed: int | None = None
    if type(value) is int:
        parsed = value
    elif isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            parsed = int(cleaned)
        except ValueError as error:
            if strict:
                raise ValueError("background thinking max output tokens must be 0 (auto) or an integer between 256 and 1048576") from error
            return None
    else:
        if strict:
            raise ValueError("background thinking max output tokens must be 0 (auto) or an integer between 256 and 1048576")
        return None
    if parsed == 0:
        return None
    if parsed < 0:
        if strict:
            raise ValueError("background thinking max output tokens must be 0 (auto) or an integer between 256 and 1048576")
        return None
    if parsed < MIN_BACKGROUND_THINKING_OUTPUT_CAP or parsed > MAX_BACKGROUND_THINKING_OUTPUT_CAP:
        if strict:
            raise ValueError(
                f"background thinking max output tokens must be 0 (auto) or between "
                f"{MIN_BACKGROUND_THINKING_OUTPUT_CAP} and {MAX_BACKGROUND_THINKING_OUTPUT_CAP}"
            )
        return max(MIN_BACKGROUND_THINKING_OUTPUT_CAP, min(MAX_BACKGROUND_THINKING_OUTPUT_CAP, parsed))
    return parsed


def background_thinking_output_cap_resolver(config_reader):
    """Resolve optional plugin-level thinking output cap override for background tasks.

    Returns ``None`` by default (auto / follow provider ceiling), or a positive int
    in ``[256, 1048576]`` when ``model.background_thinking_max_output_tokens`` is set.
    """
    def resolve(_context, profile):
        if getattr(profile, "lane", None) is None or profile.lane.value != "background":
            return None
        config = config_reader() if callable(config_reader) else config_reader
        model_cfg = config.get("model", {}) if isinstance(config, Mapping) else {}
        if isinstance(model_cfg, Mapping) and "background_thinking_max_output_tokens" in model_cfg:
            return normalize_background_thinking_max_output_tokens(
                model_cfg.get("background_thinking_max_output_tokens"),
                strict=False,
            )
        return None
    return resolve


def normalize_background_streaming_policy(
    value,
    *,
    default: str = DEFAULT_BACKGROUND_STREAMING_POLICY,
    strict: bool = False,
) -> str:
    """Normalize plugin-level ``background_streaming_policy`` (default ``inherit``).

    Accepts ``inherit`` (default: follow main/provider streaming policy),
    ``on`` / ``True`` (explicit SSE keepalive), and ``off`` / ``False`` (explicit
    opt-in non-streaming for background structured tasks).
    """
    if value is None:
        return default
    if type(value) is bool:
        return "on" if value else "off"
    if type(value) is not str:
        if strict:
            raise ValueError("background streaming policy must be inherit, on, or off")
        return default
    cleaned = value.strip().lower()
    if not cleaned:
        return default
    if cleaned in ("true", "1", "enabled"):
        return "on"
    if cleaned in ("false", "0", "disabled"):
        return "off"
    if cleaned in BACKGROUND_STREAMING_POLICIES:
        return cleaned
    if strict:
        raise ValueError("background streaming policy must be inherit, on, or off")
    return default


def background_streaming_policy_resolver(config_reader):
    """Resolve per-channel background streaming policy (defaults to ``inherit``).

    - Foreground tasks always return ``None`` (never altered).
    - Explicit per-task overrides in ``model.streaming_policies[kind]`` win.
    - Global ``model.background_streaming_policy`` defaults to ``"inherit"`` so
      background tasks follow the main/provider streaming configuration, while
      preserving explicit ``"on"`` and ``"off"`` opt-in overrides.
    """
    def resolve(_context, profile):
        if getattr(profile, "lane", None) is None or profile.lane.value != "background":
            return None
        config = config_reader() if callable(config_reader) else config_reader
        model_cfg = config.get("model", {}) if isinstance(config, Mapping) else {}
        if isinstance(model_cfg, Mapping):
            per_task = model_cfg.get("streaming_policies")
            if isinstance(per_task, Mapping) and profile.kind in per_task:
                resolved_task = normalize_background_streaming_policy(
                    per_task.get(profile.kind), default="",
                )
                if resolved_task in BACKGROUND_STREAMING_POLICIES:
                    return resolved_task
            if "background_streaming_policy" in model_cfg:
                return normalize_background_streaming_policy(
                    model_cfg.get("background_streaming_policy"),
                    default=DEFAULT_BACKGROUND_STREAMING_POLICY,
                )
        return DEFAULT_BACKGROUND_STREAMING_POLICY
    return resolve


def conversation_provider_resolver(native_context, *, global_auto_provider=None):
    """Follow AstrBot's per-session model for replies and proactive dialogue.

    When ``global_auto_provider`` is supplied, background tasks without an
    explicit override also follow AstrBot's live default text provider whenever
    plugin ``model.provider_id`` is left blank.
    """
    def resolve(context, profile):
        if profile.kind not in CONVERSATION_PROVIDER_KINDS:
            if not callable(global_auto_provider):
                return None
            return global_auto_provider(context, profile)
        scope = context.scope
        message_type = {ScopeKind.PRIVATE: "FriendMessage", ScopeKind.GROUP: "GroupMessage"}.get(scope.kind)
        if message_type is None:
            raise TaskError("model_provider_unavailable", "conversation models require a native conversation scope")
        getter = getattr(native_context, "get_using_provider", None)
        # Older host ports can retain their configured route. The native SDK
        # supplies this method and resolves both session and config-file choices.
        if not callable(getter):
            return None
        identifier = f"{scope.platform}:{message_type}:{scope.native_scope_id}"
        provider = getter(identifier)
        if provider is None:
            raise TaskError("model_provider_unavailable", "AstrBot has no model selected for this conversation")
        meta = provider.meta() if callable(getattr(provider, "meta", None)) else None
        provider_id = getattr(meta, "id", None) or getattr(provider, "provider_config", {}).get("id")
        from .live_provider_catalog import get_live_provider
        if (not isinstance(provider_id, str) or not provider_id.strip()
                or get_live_provider(native_context, provider_id, kind="text") is not provider):
            raise TaskError("model_provider_unavailable", "the selected AstrBot conversation provider was replaced")
        return provider_id
    return resolve


def parse_routing(model):
    primary = model.get("provider_id", "")
    if type(primary) is not str:
        raise ValueError("primary provider requires an ID")
    primary = primary.strip()
    raw_providers = model.get("additional_providers", [])
    if type(raw_providers) is not list or len(raw_providers) > 8:
        raise ValueError("saved per-provider overrides are limited to eight entries")
    providers = []
    fields = {"provider_id", "max_output_tokens", "maximum_input_estimate", "output_parameter", "streaming",
              "input_microusd_per_million", "cached_input_microusd_per_million",
              "output_microusd_per_million", "__template_key"}
    for raw in raw_providers:
        if type(raw) is not dict or set(raw) - fields:
            raise ValueError("additional provider has invalid fields")
        provider_id = raw.get("provider_id", "")
        if type(provider_id) is not str:
            raise ValueError("additional provider requires an ID")
        inp_rate = raw.get("input_microusd_per_million", 0)
        cached_rate = raw.get("cached_input_microusd_per_million", 0)
        out_rate = raw.get("output_microusd_per_million", 0)
        profile = TextProviderSettings(provider_id=provider_id.strip(),
            tariff=UsageTariff(inp_rate, cached_rate, out_rate,
                               configured=any((inp_rate, cached_rate, out_rate))),
            # An undeclared provider carries the product ceiling: the global
            # ``model.max_output_tokens`` is the task default budget, so copying it
            # here would cap every task at the default and blame the provider.
            maximum_output_tokens=raw.get("max_output_tokens", MAX_MODEL_OUTPUT_TOKENS),
            maximum_input_estimate=raw.get("maximum_input_estimate", model.get("maximum_input_estimate", 131072)),
            output_parameter=raw.get("output_parameter", model.get("output_parameter", "max_tokens")),
            streaming=raw.get("streaming", model.get("streaming", False)))
        if profile.provider_id != primary:
            providers.append(profile)
    ids = [provider.provider_id for provider in providers]
    if len(ids) != len(set(ids)):
        raise ValueError("saved provider overrides must have distinct IDs")
    backups = tuple(item for item in configured_fallback_ids(model) if item != primary)
    raw_rules = model.get("replacement_rules", "[]")
    rules_json = raw_rules if type(raw_rules) is str else encode(raw_rules)
    rules = checked_rules(rules_json)
    # Provider IDs are checked against the live AstrBot catalog when adapters are
    # assembled. The saved settings parser has no host catalog to consult.
    output_limit = model.get("max_output_tokens", 2048)
    selected_ids = {rule.provider_id for rule in rules} | set(backups)
    if any(provider.provider_id in selected_ids and output_limit > provider.maximum_output_tokens
           for provider in providers):
        raise ValueError("reply output limit exceeds a fallback or replacement provider")
    return tuple(providers), "\n".join(backups), rules_json
