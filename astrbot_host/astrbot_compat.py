"""Compatibility access to AstrBot host entry points that move between releases.

AstrBot 4.30 reorganizes several host APIs and storage layouts:
- Main-agent builder moved from ``astrbot.core.astr_main_agent`` to
  ``astrbot.core.astr_agent_runtime.main_agent``.
- Session switches moved from ``sp["session_service_config"]`` to
  ``sp["config_binding"].overrides`` managed by ``astrbot.core.session_overrides``.
- Native turn usage moved from ``ProviderStat`` to ``ChatRequestStat``.
- Active agent runners moved out of ``follow_up._ACTIVE_AGENT_RUNNERS`` onto
  agent sessions and ``active_event_registry``.
- Configuration moved from ``cfg["agent_runner"]`` to ``cfg["agent"]``.
- Provider modality detection moved to ``astrbot.core.provider.capabilities.supports_modality``.

All version-sensitive host lookups stay centralized in this module so business
modules remain decoupled from internal AstrBot layout changes.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
import logging
from typing import Any

logger = logging.getLogger(__name__)


def _main_agent_api():
    """Return ``(MainAgentBuildConfig, build_main_agent)`` from the first host
    layout that provides the public builder.
    """
    attempts = (
        # AstrBot 4.30+ public runtime module.
        "astrbot.core.astr_agent_runtime.main_agent",
        # AstrBot 4.28-4.29 module, and the 4.3x package with the same API.
        "astrbot.core.astr_main_agent",
        # A package layout whose ``__init__`` does not re-export the builder.
        "astrbot.core.astr_main_agent.builder",
    )
    last_error: ImportError | None = None
    for module_name in attempts:
        try:
            module = __import__(module_name, fromlist=("MainAgentBuildConfig", "build_main_agent"))
            config, builder = module.MainAgentBuildConfig, module.build_main_agent
        except (ImportError, AttributeError) as error:
            last_error = error if isinstance(error, ImportError) else ImportError(str(error))
            continue
        if callable(builder):
            return config, builder
    raise ImportError("no AstrBot main-agent builder is available") from last_error


try:
    MainAgentBuildConfig, build_main_agent = _main_agent_api()
except ImportError:
    # Keep the rest of the plugin loadable.  Only the Bilibili live "auto reply
    # through a full main agent" path depends on this builder; it will report a
    # clear runtime warning instead of taking the whole plugin down at import.
    MainAgentBuildConfig = None
    build_main_agent = None
    logger.warning(
        "[CompanionV2] 当前 AstrBot 没有兼容的主 Agent 构建入口；B站直播自动回复将不可用。"
    )


def has_main_agent_builder() -> bool:
    return callable(build_main_agent)


def ensure_dashboard_registration(plugin):
    """Restore this initialized Star's metadata to the AstrBot dashboard registry."""
    try:
        from astrbot.core.star.star import star_map, star_registry
    except ImportError:
        return False

    module_path = type(plugin).__module__
    metadata = star_map.get(module_path)
    if (metadata is None or not metadata.activated or metadata.module_path != module_path
            or metadata.star_cls is not plugin or any(item.module_path == module_path for item in star_registry)):
        return False
    star_registry.append(metadata)
    logger.info("[CompanionV2] 已恢复 AstrBot 插件面板注册")
    return True


def _parse_version_tuple(version: Any) -> tuple[int, ...] | None:
    if not isinstance(version, str) or not version.strip():
        return None
    parts: list[int] = []
    for token in version.strip().lstrip("vV").split("."):
        digits = ""
        for char in token:
            if char.isdigit():
                digits += char
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) if parts else None


def _host_sp():
    from astrbot.core import sp
    return sp


def _session_overrides_module():
    try:
        from astrbot.core import session_overrides
    except ImportError:
        return None
    if callable(getattr(session_overrides, "update_overrides", None)):
        return session_overrides
    return None


class SessionOverridesCompat:
    """Read/write AstrBot per-session switches across 4.29.x and 4.30+.

    AstrBot 4.30+ stores session switches under ``sp["config_binding"].overrides``:
    - ``provider_settings.enable`` <-> ``llm_enabled``
    - ``provider_tts_settings.enable`` <-> ``tts_enabled``
    - ``platform_settings.id_blacklist`` <-> ``session_enabled``
    - ``agent.config.persona.persona_id`` (or ``agent.config.persona_id``) <-> ``persona_id``

    AstrBot 4.29.x stores the flat dictionary under ``sp["session_service_config"]``.
    """

    LEGACY_KEY = "session_service_config"
    DEFAULT_BINDING_KEY = "config_binding"
    LLM_ENABLE_PATH = "provider_settings.enable"
    TTS_ENABLE_PATH = "provider_tts_settings.enable"
    BLACKLIST_PATH = "platform_settings.id_blacklist"
    PERSONA_ASTRBOT_PATH = "agent.config.persona.persona_id"
    PERSONA_EXTERNAL_PATH = "agent.config.persona_id"

    @classmethod
    def binding_key(cls) -> str:
        try:
            from astrbot.core.config_bindings import BINDING_KEY
            if isinstance(BINDING_KEY, str) and BINDING_KEY:
                return BINDING_KEY
        except ImportError:
            pass
        return cls.DEFAULT_BINDING_KEY

    @classmethod
    def uses_config_binding(cls, *, host_version: str | None = None) -> bool:
        parsed = _parse_version_tuple(host_version)
        if parsed is not None and parsed < (4, 30):
            return False
        if _session_overrides_module() is not None:
            return True
        return parsed is not None and parsed >= (4, 30)

    @classmethod
    def persona_override_path(cls, context: Any = None, umo: str = "") -> str:
        cfg = None
        getter = getattr(context, "get_config", None)
        if callable(getter):
            try:
                cfg = getter(umo=umo) if umo else getter()
            except TypeError:
                try:
                    cfg = getter()
                except Exception:
                    cfg = None
            except Exception:
                cfg = None
        if isinstance(cfg, Mapping):
            agent = cfg.get("agent")
            if isinstance(agent, Mapping) and agent:
                runtime = agent.get("runtime", "astrbot")
                return cls.PERSONA_ASTRBOT_PATH if runtime == "astrbot" else cls.PERSONA_EXTERNAL_PATH
        return cls.PERSONA_ASTRBOT_PATH

    @classmethod
    def decode_binding_or_legacy(cls, umo: str, raw: Any) -> dict[str, Any]:
        """Normalize either a 4.30 ``config_binding`` record or a 4.29 flat dict."""
        if raw is None:
            return {}
        if not isinstance(raw, Mapping):
            raise ValueError("native session settings are not an object")
        if "overrides" in raw or "profile_id" in raw:
            overrides = raw.get("overrides")
            if not isinstance(overrides, Mapping):
                return {}
            return cls.overrides_to_services(umo, overrides)
        return dict(raw)

    @classmethod
    def overrides_to_services(cls, umo: str, overrides: Mapping[str, Any]) -> dict[str, Any]:
        services: dict[str, Any] = {}
        llm = overrides.get(cls.LLM_ENABLE_PATH)
        if type(llm) is bool:
            services["llm_enabled"] = llm
        tts = overrides.get(cls.TTS_ENABLE_PATH)
        if type(tts) is bool:
            services["tts_enabled"] = tts
        blacklist = overrides.get(cls.BLACKLIST_PATH)
        if isinstance(blacklist, (list, tuple)):
            normalized = {str(item).strip() for item in blacklist if isinstance(item, str) and item.strip()}
            services["session_enabled"] = umo not in normalized
        persona = overrides.get(cls.PERSONA_ASTRBOT_PATH)
        if not (isinstance(persona, str) and persona):
            persona = overrides.get(cls.PERSONA_EXTERNAL_PATH)
        if isinstance(persona, str) and persona:
            services["persona_id"] = persona
        return services

    @classmethod
    def _base_blacklist(cls, context: Any, umo: str) -> list[str]:
        """Read inherited profile blacklist (best-effort) before applying session overrides."""
        acm = getattr(context, "astrbot_config_mgr", None)
        base_cfg = None
        if acm is not None:
            try:
                conf_info = acm.get_conf_info(umo)
                conf_id = conf_info.get("id") if isinstance(conf_info, Mapping) else None
                confs = getattr(acm, "confs", None)
                if isinstance(confs, Mapping):
                    base_cfg = confs.get(conf_id) or getattr(acm, "default_conf", None)
            except Exception:
                base_cfg = None
        if base_cfg is None:
            getter = getattr(context, "get_config", None)
            if callable(getter):
                try:
                    base_cfg = getter()
                except Exception:
                    base_cfg = None
        if not isinstance(base_cfg, Mapping):
            return []
        platform_settings = base_cfg.get("platform_settings")
        raw_list = platform_settings.get("id_blacklist") if isinstance(platform_settings, Mapping) else None
        if not isinstance(raw_list, (list, tuple)):
            return []
        return list(dict.fromkeys(str(item).strip() for item in raw_list if isinstance(item, str) and item.strip()))

    @classmethod
    async def read(
        cls,
        umo: str,
        *,
        sp_client: Any = None,
        host_version: str | None = None,
    ) -> dict[str, Any]:
        sp_obj = sp_client if sp_client is not None else _host_sp()
        key = cls.binding_key() if cls.uses_config_binding(host_version=host_version) else cls.LEGACY_KEY
        raw = await sp_obj.get_async(scope="umo", scope_id=umo, key=key, default={})
        return cls.decode_binding_or_legacy(umo, raw)

    @classmethod
    async def warm_all(
        cls,
        *,
        sp_client: Any = None,
        host_version: str | None = None,
    ) -> list[tuple[str, dict[str, Any]]]:
        sp_obj = sp_client if sp_client is not None else _host_sp()
        key = cls.binding_key() if cls.uses_config_binding(host_version=host_version) else cls.LEGACY_KEY
        rows = await sp_obj.range_get_async(scope="umo", scope_id=None, key=key)
        loaded: list[tuple[str, dict[str, Any]]] = []
        for row in rows or ():
            umo = getattr(row, "scope_id", None)
            raw = getattr(row, "value", None)
            val = raw.get("val") if isinstance(raw, Mapping) else None
            if type(umo) is not str or not umo or not isinstance(val, Mapping):
                continue
            try:
                services = cls.decode_binding_or_legacy(umo, val)
            except ValueError:
                continue
            loaded.append((umo, services))
        return loaded

    @classmethod
    async def write(
        cls,
        umo: str,
        changes: Mapping[str, Any],
        *,
        context: Any = None,
        sp_client: Any = None,
        host_version: str | None = None,
    ) -> dict[str, Any]:
        sp_obj = sp_client if sp_client is not None else _host_sp()
        if not cls.uses_config_binding(host_version=host_version):
            services = dict(
                await sp_obj.get_async(scope="umo", scope_id=umo, key=cls.LEGACY_KEY, default={}) or {}
            )
            for field in ("llm_enabled", "tts_enabled", "session_enabled"):
                if field in changes:
                    services[field] = bool(changes[field])
            if "persona_id" in changes:
                if changes["persona_id"]:
                    services["persona_id"] = changes["persona_id"]
                else:
                    services.pop("persona_id", None)
            await sp_obj.put_async(scope="umo", scope_id=umo, key=cls.LEGACY_KEY, value=services)
            return services

        bkey = cls.binding_key()
        so_mod = _session_overrides_module()
        use_official = so_mod is not None and (sp_client is None or sp_client is _host_sp())

        existing_raw = await sp_obj.get_async(scope="umo", scope_id=umo, key=bkey, default={}) or {}
        existing_overrides = (
            dict(existing_raw.get("overrides") or {})
            if isinstance(existing_raw, Mapping) and isinstance(existing_raw.get("overrides"), Mapping)
            else {}
        )

        override_changes: dict[str, Any] = {}
        if "llm_enabled" in changes:
            override_changes[cls.LLM_ENABLE_PATH] = bool(changes["llm_enabled"])
        if "tts_enabled" in changes:
            override_changes[cls.TTS_ENABLE_PATH] = bool(changes["tts_enabled"])
        if "persona_id" in changes:
            persona_path = cls.persona_override_path(context, umo)
            other_path = (
                cls.PERSONA_EXTERNAL_PATH
                if persona_path == cls.PERSONA_ASTRBOT_PATH
                else cls.PERSONA_ASTRBOT_PATH
            )
            if changes["persona_id"]:
                override_changes[persona_path] = changes["persona_id"]
                if other_path in existing_overrides:
                    override_changes[other_path] = None
            else:
                override_changes[persona_path] = None
                override_changes[other_path] = None
        if "session_enabled" in changes:
            base_bl = cls._base_blacklist(context, umo)
            current_bl_raw = existing_overrides.get(cls.BLACKLIST_PATH)
            current_bl = (
                [str(item).strip() for item in current_bl_raw if isinstance(item, str) and item.strip()]
                if isinstance(current_bl_raw, (list, tuple))
                else list(base_bl)
            )
            if changes["session_enabled"] is False:
                override_changes[cls.BLACKLIST_PATH] = list(dict.fromkeys([*current_bl, umo]))
            else:
                filtered = [item for item in current_bl if item != umo]
                if umo not in base_bl and filtered == base_bl:
                    override_changes[cls.BLACKLIST_PATH] = None
                else:
                    override_changes[cls.BLACKLIST_PATH] = filtered

        if use_official:
            updated_overrides = await so_mod.update_overrides(umo, override_changes)
            if not isinstance(updated_overrides, Mapping):
                updated_overrides = dict(existing_overrides)
                for path, val in override_changes.items():
                    if val is None:
                        updated_overrides.pop(path, None)
                    else:
                        updated_overrides[path] = deepcopy(val)
        else:
            binding = dict(existing_raw) if isinstance(existing_raw, Mapping) else {}
            binding.setdefault("profile_id", None)
            updated_overrides = deepcopy(existing_overrides)
            for path, val in override_changes.items():
                if val is None:
                    updated_overrides.pop(path, None)
                else:
                    updated_overrides[path] = deepcopy(val)
            binding["overrides"] = updated_overrides
            if updated_overrides or binding.get("profile_id") is not None:
                await sp_obj.put_async(scope="umo", scope_id=umo, key=bkey, value=binding)
            else:
                remover = getattr(sp_obj, "remove_async", None)
                if callable(remover):
                    await remover(scope="umo", scope_id=umo, key=bkey)
                else:
                    await sp_obj.put_async(scope="umo", scope_id=umo, key=bkey, value=binding)

        return cls.overrides_to_services(umo, updated_overrides)

    @classmethod
    async def is_tts_enabled(
        cls,
        umo: str,
        *,
        context: Any = None,
        sp_client: Any = None,
        host_version: str | None = None,
    ) -> bool:
        """Check whether host TTS is enabled for ``umo`` across 4.29.x and 4.30+."""
        if not cls.uses_config_binding(host_version=host_version):
            try:
                from astrbot.core.star.session_llm_manager import SessionServiceManager
                return await SessionServiceManager.is_tts_enabled_for_session(umo) is True
            except ImportError:
                pass
        services = await cls.read(umo, sp_client=sp_client, host_version=host_version)
        if "tts_enabled" in services:
            return bool(services["tts_enabled"])
        getter = getattr(context, "get_config", None)
        if callable(getter):
            try:
                cfg = getter(umo)
            except TypeError:
                try:
                    cfg = getter(umo=umo)
                except Exception:
                    cfg = {}
            except Exception:
                cfg = {}
            if isinstance(cfg, Mapping):
                tts = cfg.get("provider_tts_settings")
                if isinstance(tts, Mapping) and type(tts.get("enable")) is bool:
                    return bool(tts["enable"])
        return True


def active_host_runners() -> Mapping[str, Any] | None:
    """Return AstrBot's pre-4.30 module-level runner registry when present, else None."""
    try:
        from astrbot.core.pipeline.process_stage.follow_up import _ACTIVE_AGENT_RUNNERS
    except (ImportError, AttributeError):
        return None
    return _ACTIVE_AGENT_RUNNERS if isinstance(_ACTIVE_AGENT_RUNNERS, Mapping) else None


def find_active_runners_for_event(event: Any) -> list[Any]:
    """Collect active runner instances bound to ``event`` across AstrBot 4.29 and 4.30+."""
    runners: list[Any] = []
    seen: set[int] = set()

    def _add(candidate: Any) -> None:
        if candidate is None or id(candidate) in seen:
            return
        seen.add(id(candidate))
        runners.append(candidate)

    registry = active_host_runners()
    if registry is not None:
        umo = getattr(event, "unified_msg_origin", None)
        runner = registry.get(umo) if umo else None
        runner_event = getattr(getattr(getattr(runner, "run_context", None), "context", None), "event", None)
        if runner is not None and runner_event is event:
            _add(runner)

    try:
        from astrbot.core.utils.active_event_registry import active_event_registry
        callbacks = getattr(active_event_registry, "_agent_stop_callbacks", None)
        registered = callbacks.get(event) if isinstance(callbacks, Mapping) else None
        items = (registered,) if callable(registered) else (tuple(registered) if registered is not None else ())
        for callback in items:
            owner = getattr(callback, "__self__", None)
            runner = getattr(getattr(owner, "session", None), "_runner", None)
            if runner is not None:
                _add(runner)
    except Exception:
        pass

    return runners


def host_agent_section(cfg: Any) -> tuple[str, Mapping[str, Any]]:
    """Return ``(section_key, section_mapping)`` for 4.30 ``agent`` or 4.29 ``agent_runner``."""
    if not isinstance(cfg, Mapping):
        return "", {}
    agent = cfg.get("agent")
    if isinstance(agent, Mapping) and agent:
        return "agent", agent
    runner = cfg.get("agent_runner")
    if isinstance(runner, Mapping) and runner:
        return "agent_runner", runner
    return "", {}


def is_local_agent_runtime(cfg: Any) -> bool:
    """Return True when ``cfg`` selects AstrBot's built-in local agent runtime."""
    key, section = host_agent_section(cfg)
    if key == "agent":
        return section.get("runtime", "astrbot") == "astrbot"
    if key == "agent_runner":
        return section.get("runner_type") == "local"
    return True


def default_chat_provider_id(cfg: Any, *, provider_manager: Any = None) -> str:
    """Resolve the default chat provider ID across 4.30 ``agent`` and 4.29 ``agent_runner``."""
    if not isinstance(cfg, Mapping):
        cfg = {}
    key, section = host_agent_section(cfg)
    if key:
        if not is_local_agent_runtime(cfg):
            return ""
        inner = section.get("config")
        model = inner.get("model") if isinstance(inner, Mapping) else None
        pid = model.get("provider_id", "") if isinstance(model, Mapping) else ""
        return pid if isinstance(pid, str) else ""
    provider_settings = cfg.get("provider_settings")
    default = provider_settings.get("default_provider_id", "") if isinstance(provider_settings, Mapping) else ""
    if isinstance(default, str) and default:
        return default
    fallback = getattr(provider_manager, "default_chat_provider_id", "") if provider_manager is not None else ""
    return fallback if isinstance(fallback, str) else ""


def fallback_chat_provider_ids(cfg: Any) -> tuple[str, Any]:
    """Return ``(dotted_path, raw_fallback_ids)`` across 4.30 ``agent`` and 4.29 ``agent_runner``."""
    key, section = host_agent_section(cfg)
    if not key:
        return "", None
    inner = section.get("config")
    model = inner.get("model") if isinstance(inner, Mapping) else None
    fb = model.get("fallback_provider_ids") if isinstance(model, Mapping) else None
    if fb is None and isinstance(section.get("fallback_provider_ids"), (list, tuple, str)):
        return f"{key}.fallback_provider_ids", section.get("fallback_provider_ids")
    return f"{key}.config.model.fallback_provider_ids", fb


def provider_supports_modality(provider: Any, modality: str) -> bool:
    """Check whether an AstrBot provider declares support for ``modality``."""
    config = getattr(provider, "provider_config", None)
    if isinstance(config, Mapping):
        try:
            from astrbot.core.provider.capabilities import supports_modality
            return bool(supports_modality(provider, modality))
        except ImportError:
            pass
        try:
            from astrbot.core.astr_main_agent import _provider_supports_modality
            return bool(_provider_supports_modality(provider, modality))
        except ImportError:
            pass
    modalities = config.get("modalities") if isinstance(config, Mapping) else None
    if modalities is None or modalities == []:
        return True
    return isinstance(modalities, list) and modality in modalities


def host_usage_models() -> tuple[Any, Any]:
    """Return ``(ProviderStat, ChatRequestStat)`` from ``astrbot.core.db.po`` (either may be None)."""
    provider_stat = None
    chat_request_stat = None
    try:
        from astrbot.core.db import po as host_po
        provider_stat = getattr(host_po, "ProviderStat", None)
        chat_request_stat = getattr(host_po, "ChatRequestStat", None)
    except ImportError:
        pass
    return provider_stat, chat_request_stat


__all__ = [
    "MainAgentBuildConfig",
    "SessionOverridesCompat",
    "active_host_runners",
    "build_main_agent",
    "default_chat_provider_id",
    "ensure_dashboard_registration",
    "fallback_chat_provider_ids",
    "find_active_runners_for_event",
    "has_main_agent_builder",
    "host_agent_section",
    "host_usage_models",
    "is_local_agent_runtime",
    "provider_supports_modality",
]
