"""Dashboard Web API for PersonaSoulProfile and 3-tier Soul Presets.

Registered on BOTH ``StagingWebAPI`` (single-host) and ``MultiHostWebAPI``
(multi-host, both installation-level and per-role routes).

Security & concurrency invariants:
1. Authenticate FIRST (async via ``asyncio.to_thread``) before reading any
   request body or resolving any target/role context.
2. Scoped per-role routes (``TargetControllerView``) strictly lock their own
   ``target_id`` and ``role_id``; mismatched overrides return ``soul_target_changed``.
3. Multi-host global routes NEVER silently guess ``all_targets[0]`` and reject
   group targets with ``soul_scope_unsupported``.
4. ``GET`` handlers are strictly read-only (0 SQLite writes).
5. All write handlers enforce wall-clock-free ``edit_token`` optimistic locking.
"""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
from dataclasses import replace
import json
import logging
from typing import Any

from astrbot.api.web import request
from companion_v2.configuration.models import ConfigurationError
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef
from companion_v2.role_work.soul_presets import SoulPresetService
from companion_v2.role_work.soul_profile import (
    DEFAULT_ALLOWANCE_METAPHORS,
    SOUL_CONFIG_GROUP,
    SOUL_CONFIG_OWNER,
    SOUL_PROFILE_ENABLED_FIELD,
    TRAIT_FIELDS,
    VALID_WORLDVIEW_ERAS,
    WORLDVIEW_ERA_LABELS,
    PersonaSoulProfileStore,
    adaptation_for_worldview_era,
    build_soul_extraction_prompt,
    extract_soul_profile_async,
    persona_text_hash,
    read_soul_profile_config_state,
    soul_config_target,
    soul_owner_key,
    soul_profile_edit_token,
)
from companion_v2.storage.models import OperationState
from companion_v2.storage.repositories import OperationRepository

from .backup_api import MAX_REQUEST_BYTES
from .bootstrap_provider import supported_text_provider, text_provider_predicate
from .management_identity import current_request_username, require_controller_management_operator


logger = logging.getLogger(__name__)
PREFIX = "/astrbot_plugin_private_companion/soul"
OFFLINE_LLM_TIMEOUT_SECONDS = 12.0


def _parse_json_body(raw: bytes) -> dict[str, Any]:
    if not raw:
        return {}
    if len(raw) > min(MAX_REQUEST_BYTES, 65536):
        raise ValueError("soul api payload too large")

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate json field")
            result[key] = value
        return result

    parsed = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite number")),
    )
    if type(parsed) is not dict:
        raise ValueError("soul api payload must be a JSON object")
    return parsed


def _lookup_host_persona(host_context: Any, persona_id: str) -> Any:
    """Resolve a host persona dict from AstrBot's ``persona_manager``."""
    if not persona_id or persona_id == "[%None]" or host_context is None:
        return None
    manager = getattr(host_context, "persona_manager", None)
    if manager is None:
        return None
    getter = getattr(manager, "get_persona_v3_by_id", None)
    if callable(getter):
        try:
            found = getter(persona_id)
            if isinstance(found, dict):
                return found
        except Exception:
            pass
    for item in getattr(manager, "personas_v3", ()) or ():
        if isinstance(item, dict) and (item.get("name") == persona_id or item.get("persona_id") == persona_id):
            return item
    return None


def _resolve_persona_text(controller: Any, session: Any, context: Any) -> str:
    """Read the active role's static persona prose from host session/catalog (read-only)."""
    for attr in ("role_instruction", "persona_instruction"):
        direct = getattr(session, attr, None)
        if isinstance(direct, str) and direct.strip():
            return direct
    root_controller = getattr(controller, "controller", controller)
    for target_obj in (controller, root_controller):
        for attr in ("persona_text_for", "role_instruction_for"):
            fn = getattr(target_obj, attr, None)
            if callable(fn):
                try:
                    text = fn(context)
                    if isinstance(text, str) and text.strip():
                        return text
                except Exception:
                    pass
    settings = getattr(root_controller, "settings", None) or getattr(controller, "settings", None)
    role_binding = getattr(context, "role_binding", None)
    role_ref = getattr(role_binding, "role", None)
    role_id = str(getattr(role_ref, "subject_id", "") or "")
    bot_id = str(getattr(getattr(context, "scope", None), "bot_id", "") or "")
    host_context = getattr(root_controller, "context", None) or getattr(controller, "context", None)

    persona_id = ""
    if settings is not None:
        personas = getattr(settings, "personas", ()) or ()
        if role_id and personas:
            matched = next(
                (p for p in personas if getattr(p, "role_id", None) == role_id
                 and (not bot_id or getattr(p, "bot_id", None) == bot_id)),
                None,
            )
            if matched is None:
                matched = next((p for p in personas if getattr(p, "role_id", None) == role_id), None)
            if matched is not None:
                persona_id = str(getattr(matched, "persona_id", "") or "")
        if not persona_id:
            direct_pid = getattr(settings, "persona_id", "")
            if isinstance(direct_pid, str) and direct_pid.strip():
                persona_id = direct_pid.strip()
    if not persona_id:
        binding_pid = getattr(role_binding, "persona_id", "")
        if isinstance(binding_pid, str) and binding_pid.strip():
            persona_id = binding_pid.strip()

    if persona_id and persona_id != "[%None]" and host_context is not None:
        native_persona = _lookup_host_persona(host_context, persona_id)
        if native_persona is not None:
            try:
                from companion_v2.adapters.astrbot.native import persona_instruction
                resolved = persona_instruction(native_persona)
                if isinstance(resolved, str) and resolved.strip():
                    return resolved
            except Exception:
                pass
    return ""


def _extract_provider_text(response: Any) -> str:
    if isinstance(response, str):
        return response
    for attr in ("completion_text", "text", "content"):
        value = getattr(response, attr, None)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _build_offline_llm_caller(controller: Any, session: Any) -> Any:
    """Resolve an optional bounded 1x offline text_chat caller (None -> heuristic fallback)."""
    root_controller = getattr(controller, "controller", controller)
    for owner in (controller, root_controller, session):
        direct = getattr(owner, "soul_llm_caller", None)
        if callable(direct):
            return direct

    host_context = getattr(root_controller, "context", None) or getattr(controller, "context", None)
    if host_context is None:
        return None
    expected_type = text_provider_predicate(
        getattr(root_controller, "native_types", None) or getattr(controller, "native_types", None)
    )
    provider = None
    settings = getattr(root_controller, "settings", None) or getattr(controller, "settings", None)
    configured_pid = ""
    common = getattr(settings, "common", None) if settings is not None else None
    if common is not None and isinstance(getattr(common, "provider_id", None), str):
        configured_pid = common.provider_id.strip()
    elif settings is not None and isinstance(getattr(settings, "provider_id", None), str):
        configured_pid = settings.provider_id.strip()

    get_by_id = getattr(host_context, "get_provider_by_id", None)
    if configured_pid and callable(get_by_id):
        try:
            candidate = get_by_id(configured_pid)
            if candidate is not None and callable(getattr(candidate, "text_chat", None)):
                if expected_type is None or supported_text_provider(candidate, expected_type):
                    provider = candidate
        except Exception:
            provider = None

    if provider is None:
        get_using = getattr(host_context, "get_using_provider", None)
        if callable(get_using):
            try:
                candidate = get_using()
                if candidate is not None and callable(getattr(candidate, "text_chat", None)):
                    if expected_type is None or supported_text_provider(candidate, expected_type):
                        provider = candidate
            except Exception:
                provider = None

    if provider is None:
        return None

    async def _call_offline_llm(persona_text: str) -> str:
        from .aux_llm import safe_aux_text_chat

        prompt = build_soul_extraction_prompt(persona_text)
        response = await asyncio.wait_for(
            safe_aux_text_chat(provider, prompt=prompt, max_tokens=256),
            timeout=OFFLINE_LLM_TIMEOUT_SECONDS,
        )
        return _extract_provider_text(response)

    return _call_offline_llm


def _require_edit_token(raw_token: Any) -> str:
    token = str(raw_token or "").strip() if isinstance(raw_token, str) else ""
    if not token:
        raise ConfigurationError(
            "configuration_revision_conflict",
            "edit_token is required; refresh and retry",
        )
    return token


class SoulWebAPI:
    """Expose white-box PersonaSoulProfile & 3-tier Soul Presets endpoints."""

    def __init__(self, controller: Any) -> None:
        self.controller = controller

    def routes(self):
        return [
            (PREFIX + "/profile", self.get_profile, ["GET"], "Read PersonaSoulProfile for the active role"),
            (PREFIX + "/profile", self.update_profile, ["POST"], "Edit and optionally lock PersonaSoulProfile"),
            (PREFIX + "/profile/refresh", self.refresh_profile, ["POST"], "Re-extract PersonaSoulProfile from current persona"),
            (PREFIX + "/presets", self.get_presets, ["GET"], "List 3-tier Soul Presets and current match"),
            (PREFIX + "/presets/preview", self.preview_preset, ["POST"], "Preview exact config changes for a Soul Preset"),
            (PREFIX + "/presets/apply", self.apply_preset, ["POST"], "Atomically apply a Soul Preset"),
        ]

    def _query_param(self, name: str) -> str:
        query = getattr(request, "query", None) or {}
        if hasattr(query, "get"):
            val = query.get(name, "")
            return str(val or "").strip()
        return ""

    async def _authenticate(self):
        """Strictly authenticate FIRST (off event loop) before touching body, authority, or DB."""
        username = current_request_username(request)
        return await asyncio.to_thread(
            require_controller_management_operator,
            self.controller,
            username,
            require_runtime=True,
        )

    def _resolve_session_and_context_sync(self, *, target_id: str = "", role_id: str = ""):
        controller = self.controller
        if getattr(controller, "_terminated", False):
            raise TaskError("staging_host_terminated", "plugin is stopped")
        root_controller = getattr(controller, "controller", controller)
        settings = getattr(root_controller, "settings", None) or getattr(controller, "settings", None)
        authority = getattr(root_controller, "authority", None)

        # 1. Scoped single-role route (TargetControllerView): lock strictly to the route's own target & role.
        route_target = getattr(controller, "target_id", None)
        if route_target:
            route_role = getattr(controller, "role_id", None)
            canonical_role = (
                settings.canonical_role_id(role_id)
                if role_id and settings is not None and hasattr(settings, "canonical_role_id")
                else role_id
            )
            if ((target_id and target_id != route_target)
                    or (canonical_role and canonical_role != route_role)):
                raise TaskError(
                    "soul_target_changed",
                    "the selected target or role differs from this soul route",
                )
            session = getattr(controller, "session", None) or getattr(controller, "last_session", None)
            runtime = getattr(controller, "runtime", None)
            if session is None or runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            application = getattr(session, "application", None)
            if application is None:
                raise TaskError("staging_not_initialized", "V2 application is not ready")
            profile = getattr(session, "profile", None)
            context = getattr(profile, "target", None) if profile is not None else None
            if context is None:
                raise TaskError("soul_context_unavailable", "select an active private role first")
            if getattr(getattr(context, "scope", None), "kind", None) is ScopeKind.GROUP:
                raise TaskError(
                    "soul_scope_unsupported",
                    "soul profile and presets are only available for private roles",
                )
            return session, application, context

        session = getattr(controller, "session", None) or getattr(controller, "last_session", None)
        runtime = getattr(controller, "runtime", None)
        if session is None or runtime is None:
            raise TaskError("staging_not_initialized", "load the V2 profile first")
        application = getattr(session, "application", None)
        if application is None:
            raise TaskError("staging_not_initialized", "V2 application is not ready")

        # 2. Multi-host global route: explicit private target_id/role_id required (NEVER guess all_targets[0]).
        if authority is not None and callable(getattr(authority, "context", None)) and settings is not None:
            if not target_id and not role_id:
                raise TaskError(
                    "soul_context_unavailable",
                    "select an active private role first",
                )
            from .group_settings import GroupTarget
            effective_role = (
                settings.canonical_role_id(role_id)
                if role_id and hasattr(settings, "canonical_role_id")
                else role_id
            )
            effective_target = target_id
            if effective_target:
                matched_target = next(
                    (t for t in (getattr(settings, "all_targets", ()) or ())
                     if getattr(t, "target_id", None) == effective_target),
                    None,
                )
                if isinstance(matched_target, GroupTarget):
                    raise TaskError(
                        "soul_scope_unsupported",
                        "soul profile and presets are only available for private roles",
                    )
            else:
                # Only resolve target when an explicit role_id was supplied.
                for candidate in getattr(settings, "all_targets", ()) or ():
                    if isinstance(candidate, GroupTarget):
                        continue
                    personas = getattr(settings, "personas", ()) or ()
                    if any(p.bot_id == candidate.bot_id and p.role_id == effective_role for p in personas):
                        effective_target = candidate.target_id
                        break
            if not effective_target:
                raise TaskError("soul_context_unavailable", "select an active private role first")
            if not effective_role:
                matched_target = next(
                    (t for t in (getattr(settings, "all_targets", ()) or ())
                     if getattr(t, "target_id", None) == effective_target),
                    None,
                )
                if matched_target is not None:
                    bot_roles = sorted({
                        p.role_id for p in (getattr(settings, "personas", ()) or ())
                        if p.bot_id == matched_target.bot_id
                    })
                    if len(bot_roles) == 1:
                        effective_role = bot_roles[0]
                    else:
                        raise TaskError("soul_context_unavailable", "specify role_id for this target")
            if not effective_role:
                raise TaskError("soul_context_unavailable", "select an active private role first")

            source_target = getattr(
                root_controller, "role_source_target_id", lambda _r, fallback: fallback
            )(effective_role, effective_target)
            try:
                context = authority.context(source_target, effective_role)
            except TaskError:
                link = (
                    settings.window_link_for_target(source_target)
                    if hasattr(settings, "window_link_for_target")
                    else None
                )
                if link is not None:
                    context = authority.context(link.primary_target_id, effective_role)
                else:
                    raise
            if getattr(getattr(context, "scope", None), "kind", None) is ScopeKind.GROUP:
                raise TaskError(
                    "soul_scope_unsupported",
                    "soul profile and presets are only available for private roles",
                )
            return session, application, context

        # 3. Single-host StagingController path.
        context = None
        profile = getattr(session, "profile", None)
        target = getattr(profile, "target", None) if profile is not None else None
        if target is not None:
            context = target
        if context is None:
            for attr in ("management_context", "default_management_context"):
                fn = getattr(session, attr, None)
                if callable(fn):
                    try:
                        context = fn()
                        if context is not None:
                            break
                    except Exception:
                        pass
        if context is None:
            context = getattr(session, "context", None)
        if context is None:
            raise TaskError("soul_context_unavailable", "select an active private role first")

        if getattr(getattr(context, "scope", None), "kind", None) is ScopeKind.GROUP:
            raise TaskError(
                "soul_scope_unsupported",
                "soul profile and presets are only available for private roles",
            )
        active_role_id = str(getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", "") or "")
        active_target_id = str(getattr(context, "target_id", "") or "")
        if (role_id and active_role_id and role_id != active_role_id) or (
            target_id and active_target_id and target_id != active_target_id
        ):
            raise TaskError(
                "soul_target_changed",
                "the selected target or role differs from this soul route",
            )
        return session, application, context

    def _store_for(self, application: Any) -> PersonaSoulProfileStore:
        store = getattr(application, "soul_profiles", None)
        if isinstance(store, PersonaSoulProfileStore):
            return store
        return PersonaSoulProfileStore(application.runtime)

    def _profile_payload(
        self,
        profile: Any,
        *,
        revision: int,
        edit_token: str,
        profile_enabled: bool = False,
        refreshed: bool | None = None,
        needs_refresh: bool | None = None,
        replayed: bool | None = None,
    ) -> dict[str, Any]:
        payload = {
            "profile": profile.to_dict(),
            "profile_enabled": bool(profile_enabled),
            "profile_enabled_field": SOUL_PROFILE_ENABLED_FIELD,
            "revision": int(revision),
            "edit_token": str(edit_token),
            "style": profile.proactive_style(),
            "worldview_adaptation": profile.worldview_adaptation(),
            "worldview_eras": [
                {
                    "id": era,
                    "label": WORLDVIEW_ERA_LABELS.get(era, era),
                    "default_metaphor": DEFAULT_ALLOWANCE_METAPHORS.get(era, "零花钱"),
                    "worldview_adaptation": adaptation_for_worldview_era(era),
                }
                for era in VALID_WORLDVIEW_ERAS
            ],
            "trait_fields": list(TRAIT_FIELDS),
            "behavior_preview": {
                "allows_unanswered_afterglow": profile.allows_unanswered_afterglow(),
                "afterglow_pre_poke_chance": profile.afterglow_pre_poke_chance(),
                "delivery_auto_voice_chance": profile.delivery_auto_voice_chance(),
                "unanswered_cadence_multiplier": profile.unanswered_cadence_multiplier(),
            },
        }
        if refreshed is not None:
            payload["refreshed"] = refreshed
        if needs_refresh is not None:
            payload["needs_refresh"] = needs_refresh
        if replayed is not None:
            payload["replayed"] = replayed
        return payload

    @staticmethod
    def _api_edit_token(
        owner_key: str,
        profile: Any,
        revision: int,
        *,
        profile_enabled: bool,
        config_revision: int,
    ) -> str:
        persisted_profile = profile if int(revision) > 0 else None
        return soul_profile_edit_token(
            owner_key,
            persisted_profile,
            int(revision),
            profile_enabled=bool(profile_enabled),
            config_revision=int(config_revision),
        )

    def _write_profile_enabled(
        self,
        application: Any,
        context: Any,
        operator: Any,
        enabled: bool,
        now: Any,
        *,
        operation_seed: str = "",
    ) -> tuple[bool, int]:
        target = soul_config_target(context)
        configuration = getattr(application, "configuration", None)
        if target is None or configuration is None:
            raise ConfigurationError("soul_profile_config_unavailable", "role.soul configuration is unavailable")
        preview = require(configuration.preview_changes(
            operator,
            target=target,
            group_id=SOUL_CONFIG_GROUP,
            changes={SOUL_PROFILE_ENABLED_FIELD: bool(enabled)},
            observed_at=now,
        ))
        current_val = bool(preview.snapshot.values.get(SOUL_PROFILE_ENABLED_FIELD, False))
        if current_val == bool(enabled):
            return read_soul_profile_config_state(configuration, context)
        op_id = (
            "soul-profile-enabled:"
            + digest([target.key, str(operation_seed or preview.snapshot.edit_token), bool(enabled)])[:24]
        )
        operation = OperationRef(
            op_id,
            SOUL_CONFIG_OWNER,
            target.authorization_scope,
            VersionRef(digest([SOUL_CONFIG_GROUP, target.key]), 1),
            op_id,
        )
        require(configuration.patch(
            operator,
            target=target,
            group_id=SOUL_CONFIG_GROUP,
            operation=operation,
            expected_edit_token=preview.snapshot.edit_token,
            changes={SOUL_PROFILE_ENABLED_FIELD: bool(enabled)},
            observed_at=now,
        ))
        return read_soul_profile_config_state(configuration, context)

    async def get_profile(self):
        from .web_api import outcome_response
        try:
            await self._authenticate()
            target_id = self._query_param("target_id")
            role_id = self._query_param("role_id")

            def _read():
                session, application, context = self._resolve_session_and_context_sync(
                    target_id=target_id, role_id=role_id,
                )
                store = self._store_for(application)
                owner_key = soul_owner_key(context=context)
                role_ref = getattr(getattr(context, "role_binding", None), "role", None)
                effective_role_id = str(getattr(role_ref, "subject_id", "") or role_id)
                persona_text = _resolve_persona_text(self.controller, session, context)
                now = application.now()
                # Strictly pure read-only: ZERO SQLite writes on GET.
                profile, revision, _store_token, needs_refresh = store.preview_for_persona(
                    owner_key, persona_text, role_id=effective_role_id, observed_at=now,
                )
                profile_enabled, cfg_rev = read_soul_profile_config_state(
                    getattr(application, "configuration", None), context,
                )
                edit_token = self._api_edit_token(
                    owner_key,
                    profile,
                    revision,
                    profile_enabled=profile_enabled,
                    config_revision=cfg_rev,
                )
                return self._profile_payload(
                    profile,
                    revision=revision,
                    edit_token=edit_token,
                    profile_enabled=profile_enabled,
                    needs_refresh=needs_refresh,
                )

            payload = await asyncio.to_thread(_read)
            return outcome_response(Outcome.success(payload))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed("soul_profile_request_invalid", "invalid soul profile request"))

    async def update_profile(self):
        from .web_api import outcome_response
        try:
            operator = await self._authenticate()
            raw = await request.body()
            data = _parse_json_body(raw)
            target_id = str(data.pop("target_id", "") or "").strip()
            role_id = str(data.pop("role_id", "") or "").strip()
            expected_edit_token = _require_edit_token(data.pop("edit_token", None))
            raw_op_key = data.pop("operation_key", None)
            operation_key = ""
            if raw_op_key is not None:
                if type(raw_op_key) is not str or not raw_op_key.strip() or len(raw_op_key) > 128:
                    raise ValueError("operation_key must be a bounded non-empty string")
                operation_key = raw_op_key.strip()
            top_has_enabled = "profile_enabled" in data
            top_enabled = data.pop("profile_enabled", None) if top_has_enabled else None
            updates = data.get("updates") if isinstance(data.get("updates"), dict) else data
            if not isinstance(updates, dict):
                raise ValueError("updates must be a JSON object")
            updates = dict(updates)
            nested_has_enabled = "profile_enabled" in updates
            nested_enabled = updates.pop("profile_enabled", None) if nested_has_enabled else None
            has_enabled_update = top_has_enabled or nested_has_enabled
            next_enabled = nested_enabled if nested_has_enabled else top_enabled
            if has_enabled_update and type(next_enabled) is not bool:
                raise ValueError("profile_enabled must be boolean")

            def _write():
                session, application, context = self._resolve_session_and_context_sync(
                    target_id=target_id, role_id=role_id,
                )
                store = self._store_for(application)
                owner_key = soul_owner_key(context=context)
                role_ref = getattr(getattr(context, "role_binding", None), "role", None)
                effective_role_id = str(getattr(role_ref, "subject_id", "") or role_id)
                persona_text = _resolve_persona_text(self.controller, session, context)
                now = application.now()
                configuration = getattr(application, "configuration", None)
                config_store = getattr(configuration, "store", None) if configuration is not None else None

                # Enforce global runtime -> configuration.store lock ordering so
                # persona_soul_profiles and role.soul.profile_enabled commit or
                # roll back atomically inside one dual-store transaction.
                with ExitStack() as stack:
                    stack.enter_context(application.runtime.transaction())
                    if config_store is not None and config_store is not application.runtime:
                        stack.enter_context(config_store.transaction())

                    op_repo = None
                    op_id = ""
                    if operation_key:
                        op_target = soul_config_target(context)
                        op_scope = op_target.authorization_scope if op_target is not None else context.scope
                        op_id = "soul-profile-update:" + digest([operator.subject, owner_key, operation_key])
                        param_hash = digest([
                            "soul-profile-update.v1",
                            owner_key,
                            expected_edit_token,
                            updates,
                            bool(has_enabled_update),
                            bool(next_enabled) if has_enabled_update else None,
                        ])
                        op_repo = OperationRepository(application.runtime)
                        reserved = require(op_repo.reserve(
                            OperationRef(op_id, "role.soul.profile", op_scope, VersionRef(op_id, 1), op_id),
                            parameter_hash=param_hash,
                            observed_at=now,
                        ))
                        if reserved.replayed:
                            cur_profile, cur_rev, _, _ = store.preview_for_persona(
                                owner_key, persona_text, role_id=effective_role_id, observed_at=now,
                            )
                            cur_enabled, cur_cfg_rev = read_soul_profile_config_state(configuration, context)
                            cur_token = self._api_edit_token(
                                owner_key,
                                cur_profile,
                                cur_rev,
                                profile_enabled=cur_enabled,
                                config_revision=cur_cfg_rev,
                            )
                            return self._profile_payload(
                                cur_profile,
                                revision=cur_rev,
                                edit_token=cur_token,
                                profile_enabled=cur_enabled,
                                replayed=True,
                            )

                    found = store.get_with_revision(owner_key)
                    current_profile = found[0] if found is not None else None
                    current_rev = found[1] if found is not None else 0
                    live_enabled, live_cfg_rev = read_soul_profile_config_state(configuration, context)
                    live_token = self._api_edit_token(
                        owner_key,
                        current_profile,
                        current_rev,
                        profile_enabled=live_enabled,
                        config_revision=live_cfg_rev,
                    )
                    if str(expected_edit_token) != live_token:
                        raise ConfigurationError(
                            "configuration_revision_conflict",
                            "soul profile was updated concurrently; refresh and retry",
                        )

                    if updates or not has_enabled_update:
                        profile, revision, _ = store.update_manual_checked(
                            owner_key,
                            updates,
                            role_id=effective_role_id,
                            persona_text=persona_text,
                            observed_at=now,
                            expected_edit_token=None,
                        )
                    else:
                        profile, revision, _, _ = store.preview_for_persona(
                            owner_key, persona_text, role_id=effective_role_id, observed_at=now,
                        )

                    if has_enabled_update:
                        profile_enabled, cfg_rev = self._write_profile_enabled(
                            application,
                            context,
                            operator,
                            bool(next_enabled),
                            now,
                            operation_seed=operation_key or expected_edit_token,
                        )
                    else:
                        profile_enabled, cfg_rev = live_enabled, live_cfg_rev

                    if op_repo is not None:
                        require(op_repo.transition(
                            op_id,
                            expected_state=OperationState.ACCEPTED,
                            next_state=OperationState.COMPLETED,
                            observed_at=now,
                        ))

                    next_token = self._api_edit_token(
                        owner_key,
                        profile,
                        revision,
                        profile_enabled=profile_enabled,
                        config_revision=cfg_rev,
                    )
                    return self._profile_payload(
                        profile,
                        revision=revision,
                        edit_token=next_token,
                        profile_enabled=profile_enabled,
                        replayed=False if operation_key else None,
                    )

            payload = await asyncio.to_thread(_write)
            return outcome_response(Outcome.success(payload))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed("soul_profile_update_invalid", "invalid soul profile update"))

    async def refresh_profile(self):
        from .web_api import outcome_response
        try:
            await self._authenticate()
            raw = await request.body()
            data = _parse_json_body(raw)
            target_id = str(data.get("target_id", "") or "").strip()
            role_id = str(data.get("role_id", "") or "").strip()
            raw_force = data.get("force", False)
            raw_use_llm = data.get("use_llm", True)
            if type(raw_force) is not bool:
                raise ValueError("force must be boolean")
            if type(raw_use_llm) is not bool:
                raise ValueError("use_llm must be boolean")
            force = raw_force
            use_llm = raw_use_llm
            expected_edit_token = _require_edit_token(data.get("edit_token"))

            def _prepare():
                session, application, context = self._resolve_session_and_context_sync(
                    target_id=target_id, role_id=role_id,
                )
                store = self._store_for(application)
                owner_key = soul_owner_key(context=context)
                role_ref = getattr(getattr(context, "role_binding", None), "role", None)
                effective_role_id = str(getattr(role_ref, "subject_id", "") or role_id)
                persona_text = _resolve_persona_text(self.controller, session, context)
                llm_caller = _build_offline_llm_caller(self.controller, session) if use_llm else None
                configuration = getattr(application, "configuration", None)
                found = store.get_with_revision(owner_key)
                stored = found[0] if found is not None else None
                revision = found[1] if found is not None else 0
                profile_enabled, cfg_rev = read_soul_profile_config_state(configuration, context)
                live_token = self._api_edit_token(
                    owner_key,
                    stored,
                    revision,
                    profile_enabled=profile_enabled,
                    config_revision=cfg_rev,
                )
                if str(expected_edit_token) != live_token:
                    raise ConfigurationError(
                        "configuration_revision_conflict",
                        "soul profile was updated concurrently; refresh and retry",
                    )
                compiled_card = store._lookup_compiled_card(
                    owner_key,
                    persona_text_hash(persona_text),
                    persona_text=persona_text,
                    role_id=effective_role_id,
                )
                return (
                    application, context, store, owner_key, effective_role_id, persona_text,
                    llm_caller, application.now(), stored, revision, profile_enabled, cfg_rev,
                    live_token, compiled_card,
                )

            (
                application, context, store, owner_key, effective_role_id, persona_text,
                llm_caller, now, stored, revision, profile_enabled, cfg_rev,
                live_token, compiled_card,
            ) = await asyncio.to_thread(_prepare)

            if stored is not None and stored.manual_override_lock and not force:
                return outcome_response(
                    Outcome.success(
                        self._profile_payload(
                            stored,
                            revision=revision,
                            edit_token=live_token,
                            profile_enabled=profile_enabled,
                            refreshed=False,
                            needs_refresh=False,
                        )
                    )
                )

            extracted = await extract_soul_profile_async(
                persona_text,
                role_id=effective_role_id or (stored.role_id if stored else ""),
                llm_caller=llm_caller,
                observed_at=now,
                compiled_card=compiled_card,
            )

            def _commit():
                configuration = getattr(application, "configuration", None)
                config_store = getattr(configuration, "store", None) if configuration is not None else None
                with ExitStack() as stack:
                    stack.enter_context(application.runtime.transaction())
                    if config_store is not None and config_store is not application.runtime:
                        stack.enter_context(config_store.transaction())
                    found_now = store.get_with_revision(owner_key)
                    cur_stored = found_now[0] if found_now is not None else None
                    cur_rev = found_now[1] if found_now is not None else 0
                    cur_enabled, cur_cfg_rev = read_soul_profile_config_state(configuration, context)
                    cur_token = self._api_edit_token(
                        owner_key,
                        cur_stored,
                        cur_rev,
                        profile_enabled=cur_enabled,
                        config_revision=cur_cfg_rev,
                    )
                    if str(expected_edit_token) != cur_token:
                        raise ConfigurationError(
                            "configuration_revision_conflict",
                            "soul profile was updated concurrently; refresh and retry",
                        )
                    saved, next_rev, _ = store.save_checked(
                        owner_key,
                        replace(extracted, manual_override_lock=False),
                        expected_edit_token=None,
                    )
                    next_token = self._api_edit_token(
                        owner_key,
                        saved,
                        next_rev,
                        profile_enabled=cur_enabled,
                        config_revision=cur_cfg_rev,
                    )
                    return self._profile_payload(
                        saved,
                        revision=next_rev,
                        edit_token=next_token,
                        profile_enabled=cur_enabled,
                        refreshed=True,
                        needs_refresh=False,
                    )

            payload = await asyncio.to_thread(_commit)
            return outcome_response(Outcome.success(payload))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed("soul_profile_refresh_invalid", "invalid soul profile refresh request"))

    async def get_presets(self):
        from .web_api import outcome_response
        try:
            operator = await self._authenticate()
            target_id = self._query_param("target_id")
            role_id = self._query_param("role_id")

            def _read():
                _session, application, context = self._resolve_session_and_context_sync(
                    target_id=target_id, role_id=role_id,
                )
                service = SoulPresetService(application)
                return service.status(context, operator=operator)

            result = await asyncio.to_thread(_read)
            return outcome_response(Outcome.success(result))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed("soul_preset_request_invalid", "invalid soul preset request"))

    async def preview_preset(self):
        from .web_api import outcome_response
        try:
            operator = await self._authenticate()
            raw = await request.body()
            data = _parse_json_body(raw)
            preset_id = str(data.get("preset_id") or "").strip()
            if not preset_id:
                raise ValueError("preset_id is required")
            target_id = str(data.get("target_id", "") or "").strip()
            role_id = str(data.get("role_id", "") or "").strip()

            def _preview():
                _session, application, context = self._resolve_session_and_context_sync(
                    target_id=target_id, role_id=role_id,
                )
                service = SoulPresetService(application)
                return service.preview(context, preset_id, operator=operator)

            result = await asyncio.to_thread(_preview)
            return outcome_response(Outcome.success(result))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed("soul_preset_preview_invalid", "invalid soul preset preview request"))

    async def apply_preset(self):
        from .web_api import outcome_response
        try:
            operator = await self._authenticate()
            raw = await request.body()
            data = _parse_json_body(raw)
            preset_id = str(data.get("preset_id") or "").strip()
            if not preset_id:
                raise ValueError("preset_id is required")
            target_id = str(data.get("target_id", "") or "").strip()
            role_id = str(data.get("role_id", "") or "").strip()
            operation_key = str(data.get("operation_key", "") or "").strip()
            expected_edit_token = _require_edit_token(data.get("edit_token"))

            def _apply():
                _session, application, context = self._resolve_session_and_context_sync(
                    target_id=target_id, role_id=role_id,
                )
                service = SoulPresetService(application)
                return service.apply(
                    context,
                    preset_id,
                    operator=operator,
                    operation_key=operation_key,
                    expected_edit_token=expected_edit_token,
                )

            result = await asyncio.to_thread(_apply)
            return outcome_response(Outcome.success(result))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError):
            return outcome_response(Outcome.failed("soul_preset_apply_invalid", "invalid soul preset apply request"))
