"""Dashboard model routing overrides for one configured group and role."""

import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace

from astrbot.api.web import request
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation.reply_management import ReplyManagement
from companion_v2.decision import LayaDecisionService, LayaSettingsStore
from companion_v2.decision.client import LayaClientError
from companion_v2.decision.service import safe_laya_client_error_reason
from companion_v2.decision.store import LayaSettingsError
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.model_gateway.management import ModelManagement

from .group_settings import GroupTarget
from .laya_client import LayaDecisionClient, astrbot_decision_catalog, build_laya_decision_service
from .management_identity import current_request_username, require_management_operator
from .model_api import (
    LANGUAGES as VOICE_LANGUAGES,
    ModelWebAPI,
    PREFIX as MODEL_PREFIX,
    VOICE_CHANGES,
    VOICE_CHANNELS,
    VOICE_FALLBACK_FIELD_SET,
    VOICE_SAVE_LOCK_WAIT_SECONDS,
    _document,
    _document_optional,
    _validate_voice_save_payload,
    read_global_model_defaults,
    save_global_model_defaults,
)
from .perception_summary_cache import invalidate_perception_cache
from .settings import HostControlError
from .web_api import outcome_response

logger = logging.getLogger(__name__)


class GroupModelWebAPI:
    def __init__(self, controller, target_id, role_id):
        self.controller, self.target_id, self.role_id = controller, target_id, role_id
        self._laya_lock = asyncio.Lock()

    def routes(self, prefix):
        return [(prefix, self.status, ["GET"], "Read this group's model routing"),
                (prefix + "/configure", self.configure, ["POST"], "Save this group's model routing"),
                (prefix + "/defaults", self.save_defaults, ["POST"], "Save plugin global default primary and fallback providers"),
                (prefix + "/laya", self.laya_status, ["GET"], "Read global Laya configuration from this group"),
                (prefix + "/laya/save", self.laya_save, ["POST"], "Save global Laya configuration from this group"),
                (prefix + "/laya/logs", self.laya_logs, ["GET"], "Report group Laya log availability"),
                (prefix + "/laya/test", self.laya_test, ["POST"], "Test Laya from this group"),
                (prefix + "/laya/decide", self.laya_decide, ["POST"], "Preview a Laya decision from this group"),
                (prefix + "/laya/dry-run", self.laya_dry_run, ["POST"], "Run zero-side-effect Laya decision sandbox from this group"),
                (prefix + "/laya/breaker/reset", self.laya_breaker_reset, ["POST"], "Reset Laya circuit breakers from this group"),
                (prefix + "/laya/multimodal/reset", self.laya_multimodal_reset, ["POST"], "Reset Laya multimodal negative cache from this group"),
                (prefix + "/voice", self.voice, ["GET"], "Read live TTS bindings for this group or role"),
                (prefix + "/voice/save", self.voice_save, ["POST"], "Save live TTS bindings for this group or role"),
                (prefix + "/voice/test", self.voice_test, ["POST"], "Probe TTS synthesis for this group or role")]

    async def _laya_authorized(self, *, allow_query_keys=()):
        query = request.query or {}
        if query:
            allowed = frozenset(allow_query_keys)
            if (not allowed or any(key not in allowed for key in query)
                    or (callable(getattr(query, "getlist", None))
                        and any(len(query.getlist(key)) != 1 for key in query.keys()))):
                raise TaskError("model_request_invalid", "model routes do not accept target overrides")
        operator, manager, _ = await self._prepare("role")
        await asyncio.to_thread(lambda: require(manager.authorize(operator)))
        return operator, manager

    async def _snapshot_host(self):
        """Capture immutable host references under _control_lock (<1ms) and release immediately."""
        controller = self.controller
        async with controller._control_lock:
            if controller._terminated:
                raise TaskError("staging_host_terminated", "plugin is stopped")
            session = controller.session or controller.last_session
            runtime = controller.runtime
            if session is None or runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
            return (
                session,
                runtime,
                controller.settings,
                controller.now(),
                controller.data_root,
                getattr(controller, "context", None),
            )

    def _laya_service(self, manager=None, *, data_root=None, astrbot_context=None):
        application = getattr(manager, "application", None)
        context = getattr(manager, "context", None)
        session = getattr(self.controller, "session", None) or getattr(self.controller, "last_session", None)
        runtime = (getattr(application, "runtime", None)
                   or getattr(getattr(session, "application", None), "runtime", None)
                   or getattr(self.controller, "runtime", None))
        root = data_root if data_root is not None else self.controller.data_root
        ctx = astrbot_context if astrbot_context is not None else getattr(self.controller, "context", None)
        return build_laya_decision_service(
            Path(root),
            runtime=runtime,
            context=context,
            client_factory=LayaDecisionClient,
            astrbot_context=ctx,
            config=lambda: getattr(self.controller, "config", None),
        )

    @staticmethod
    def _laya_failure(error):
        return outcome_response(Outcome.failed(getattr(error, "code", "laya_unavailable"),
                                               str(getattr(error, "reason", error))))

    @staticmethod
    def _laya_client_failure(error, service=None):
        """Build an ok-enveloped failure payload so the host bridge keeps safe reasons."""
        api_key = ""
        fallback_api_key = ""
        if service is not None:
            try:
                raw = service.store.raw()
                api_key = str(raw.get("api_key") or "")
                fallback_api_key = str(raw.get("fallback_api_key") or "")
            except Exception:
                api_key = ""
                fallback_api_key = ""
        code = getattr(error, "code", "laya_unavailable")
        reason = safe_laya_client_error_reason(error, api_key=api_key)
        if fallback_api_key and fallback_api_key in reason:
            reason = reason.replace(fallback_api_key, "<hidden>")
        logger.warning(
            "[CompanionV2] 群聊 Laya 请求失败 code=%s status=%s error=%s",
            code,
            getattr(error, "http_status", None),
            reason,
        )
        return {
            "status": "failed",
            "code": code,
            "reason": reason,
        }

    async def laya_status(self):
        try:
            _operator, manager = await self._laya_authorized()

            def _load():
                from .laya_manifest import decorate_laya_payload

                payload = self._laya_service(manager).status()
                astrbot_context = getattr(self.controller, "context", None)
                payload.setdefault("astrbot_decision", astrbot_decision_catalog(astrbot_context))
                decorate_laya_payload(payload, astrbot_context=astrbot_context)
                return payload

            return outcome_response(Outcome.success(await asyncio.to_thread(_load)))
        except (TaskError, LayaSettingsError, OSError, ValueError) as error:
            return self._laya_failure(error)

    async def laya_save(self):
        try:
            data = _document(await request.body(), {"revision", "changes"}, limit=16000)
            if type(data["changes"]) is not dict:
                raise ValueError("invalid Laya changes")
            _operator, manager = await self._laya_authorized()

            def _save():
                from .laya_manifest import decorate_laya_payload

                service = self._laya_service(manager)
                service.save(data["revision"], data["changes"])
                payload = service.status()
                astrbot_context = getattr(self.controller, "context", None)
                payload.setdefault("astrbot_decision", astrbot_decision_catalog(astrbot_context))
                decorate_laya_payload(payload, astrbot_context=astrbot_context)
                return payload

            payload = await asyncio.to_thread(_save)
            invalidate_perception_cache(self.controller, "model")
            return outcome_response(Outcome.success(payload))
        except (TaskError, LayaSettingsError, ValueError, TypeError, KeyError, UnicodeError,
                RecursionError, OverflowError) as error:
            return self._laya_failure(error)

    async def laya_logs(self):
        try:
            query = request.query or {}
            scope_param = query.get("scope")
            if scope_param is not None and scope_param not in {"all", "current", "group"}:
                raise TaskError("model_request_invalid", "invalid Laya log scope")
            _operator, manager = await self._laya_authorized(allow_query_keys=("scope",))

            def _load():
                service = self._laya_service(manager)
                scope = getattr(getattr(manager, "context", None), "scope", None)
                raw_key = getattr(scope, "key", None) if scope is not None else None
                scope_key = raw_key() if callable(raw_key) else raw_key
                if service.runtime is None or not scope_key:
                    return {"events": [], "available": False}
                events = service.recent(scope_key=scope_key)["events"]
                payload = {"events": events, "available": True, "scope_kind": "group"}
                if scope_param is not None:
                    payload["scope"] = scope_param
                return payload

            return outcome_response(Outcome.success(await asyncio.to_thread(_load)))
        except (TaskError, LayaSettingsError, OSError, ValueError) as error:
            return self._laya_failure(error)

    async def laya_test(self):
        service = None
        try:
            _document(await request.body(), set(), limit=1024)
            _operator, manager = await self._laya_authorized()
            service = self._laya_service(manager)
            service.set_trace(source="probe")
            async with self._laya_lock:
                return outcome_response(Outcome.success(await service.test()))
        except LayaClientError as error:
            return outcome_response(Outcome.success(self._laya_client_failure(error, service)))
        except (TaskError, LayaSettingsError, OSError, ValueError, TypeError,
                KeyError, UnicodeError, RecursionError, OverflowError) as error:
            return self._laya_failure(error)

    async def laya_decide(self):
        service = None
        try:
            data = _document(await request.body(), {"facts"}, limit=32000)
            if type(data["facts"]) is not dict:
                raise ValueError("facts must be an object")
            _operator, manager = await self._laya_authorized()
            service = self._laya_service(manager)
            service.set_trace(source="dashboard_preview")
            async with self._laya_lock:
                return outcome_response(Outcome.success(await service.decide(data["facts"])))
        except LayaClientError as error:
            return outcome_response(Outcome.success(self._laya_client_failure(error, service)))
        except (TaskError, LayaSettingsError, OSError, ValueError, TypeError,
                KeyError, UnicodeError, RecursionError, OverflowError) as error:
            return self._laya_failure(error)

    async def laya_dry_run(self):
        try:
            data = _document_optional(
                await request.body(),
                {"text"},
                optional=("scope_kind", "compare_bundle"),
                limit=16000,
            )
            text = data["text"]
            if type(text) is not str or not text.strip() or len(text) > 4000:
                raise ValueError("试测文本不能为空且不能超过 4000 字")
            raw_scope = data.get("scope_kind")
            if raw_scope is not None and (type(raw_scope) is not str or raw_scope not in {"private", "group"}):
                raise ValueError("scope_kind 必须是 private 或 group")
            compare_bundle = data.get("compare_bundle", False)
            if type(compare_bundle) is not bool:
                raise ValueError("compare_bundle 必须是布尔值")
            _operator, manager = await self._laya_authorized()
            service = self._laya_service(manager)
            from .laya_dry_run import run_laya_dry_run
            async with self._laya_lock:
                result = await run_laya_dry_run(
                    service.store,
                    text=text,
                    scope_kind=raw_scope or "group",
                    compare_bundle=compare_bundle,
                    client_factory=LayaDecisionClient,
                    astrbot_context=getattr(self.controller, "context", None),
                    plugin_config=getattr(self.controller, "config", None),
                )
            return outcome_response(Outcome.success(result))
        except (TaskError, LayaSettingsError, OSError, ValueError, TypeError,
                KeyError, UnicodeError, RecursionError, OverflowError) as error:
            return self._laya_failure(error)

    async def laya_breaker_reset(self):
        try:
            _document(await request.body(), set(), limit=1024)
            _operator, manager = await self._laya_authorized()

            def _reset():
                from .laya_manifest import decorate_laya_payload

                payload = self._laya_service(manager).reset_breakers()
                astrbot_context = getattr(self.controller, "context", None)
                payload.setdefault("astrbot_decision", astrbot_decision_catalog(astrbot_context))
                decorate_laya_payload(payload, astrbot_context=astrbot_context)
                return payload

            return outcome_response(Outcome.success(await asyncio.to_thread(_reset)))
        except (TaskError, LayaSettingsError, OSError, ValueError) as error:
            return self._laya_failure(error)

    async def laya_multimodal_reset(self):
        try:
            _document(await request.body(), set(), limit=1024)
            _operator, manager = await self._laya_authorized()

            def _reset():
                from .laya_manifest import decorate_laya_payload

                payload = self._laya_service(manager).reset_multimodal_cache()
                astrbot_context = getattr(self.controller, "context", None)
                payload.setdefault("astrbot_decision", astrbot_decision_catalog(astrbot_context))
                decorate_laya_payload(payload, astrbot_context=astrbot_context)
                return payload

            return outcome_response(Outcome.success(await asyncio.to_thread(_reset)))
        except (TaskError, LayaSettingsError, OSError, ValueError) as error:
            return self._laya_failure(error)

    async def _prepare(self, layer):
        username = current_request_username(request)
        if type(username) is not str or not username.strip() or username.startswith("api_key:"):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        session, runtime, settings, observed_at, _data_root, _ctx = await self._snapshot_host()
        target = settings.target(self.target_id)
        if not isinstance(target, GroupTarget) or not any(
                item.bot_id == target.bot_id and item.role_id == self.role_id
                for item in settings.personas):
            raise TaskError("group_model_target_required", "the configured group and role are unavailable")
        bridge = session.bridge.groups
        account = bridge.accounts.get((target.platform_id, target.account_id))
        if account is None:
            raise TaskError("group_model_target_required", "the configured group account is unavailable")
        conversation_id, role, _instruction = await bridge._role(account, target.group_id)
        if role.subject_id != self.role_id or role.installation_id != runtime.installation_id:
            raise TaskError("group_model_role_changed", "the configured group now selects another role")
        scope = ScopeRef(runtime.installation_id, target.platform_id, ScopeKind.GROUP,
                         target.group_id, target.bot_id, target.account_id, conversation_id, target.group_id)
        if bridge.target_for_scope(scope) != target:
            raise TaskError("group_model_target_required", "the configured group route changed")

        def _resolve_sync():
            resolved = session.application.tasks.identity.resolve_role(scope, observed_at=observed_at)
            if resolved.failure is not None:
                if resolved.failure.code not in ("role_binding_missing", "scope_unresolved"):
                    require(resolved)
                binding = SimpleNamespace(role=role, revision=0)
            else:
                binding = resolved.unwrap()
            if binding.role != role:
                raise TaskError("group_model_role_changed", "the registered group role changed")
            context = SimpleNamespace(scope=scope, role_binding=binding,
                key=digest(["group-model-context.v1", scope.document(), binding.revision]))
            operator = require_management_operator(
                runtime, username, at=observed_at, allow_api_key=False,
            )
            manager = ModelManagement(session.application, context)
            return operator, manager, layer

        return await asyncio.to_thread(_resolve_sync)

    @staticmethod
    def _layer_query():
        query = request.query
        if set(query.keys()) - {"layer"} or any(len(query.getlist(key)) != 1 for key in query.keys()):
            raise TaskError("model_request_invalid", "model routes do not accept target overrides")
        layer = query.get("layer", "role")
        if layer not in ("role", "window"):
            raise TaskError("model_request_invalid", "select role defaults or this conversation window")
        return layer

    async def status(self):
        try:
            layer = self._layer_query()
            operator, manager, _ = await self._prepare(layer)

            def _load():
                result = require(manager.status(operator, layer=layer))
                result["scope_kind"] = "group"
                result["global_defaults"] = read_global_model_defaults(self.controller)
                return result

            return outcome_response(Outcome.success(await asyncio.to_thread(_load)))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except ConfigurationError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, AttributeError):
            return outcome_response(Outcome.failed("group_model_unavailable", "group model settings are unavailable"))

    async def configure(self):
        try:
            data = _document_optional(await request.body(),
                {"kind", "operation_key", "edit_token", "changes", "reset"},
                optional=("section", "layer"))
            layer = data.get("layer", "role")
            if layer not in ("role", "window"):
                raise TaskError("model_request_invalid", "select role defaults or this conversation window")
            if (data.get("kind") == "conversation.reply" and not data.get("section")
                    and ({*(data.get("changes") or {}), *(data.get("reset") or [])}
                         & {"provider", "fallback", "max_output_tokens", "timeout_seconds"})):
                raise TaskError("model_configuration_host_managed",
                                "AstrBot manages the active group reply model; only V2 task routes are editable here")
            operator, manager, _ = await self._prepare(layer)

            def _apply():
                result = require(manager.configure(operator, data))
                result["task"]["scope_kind"] = "group"
                return result

            result = await asyncio.to_thread(_apply)
            invalidate_perception_cache(self.controller, "model")
            return outcome_response(Outcome.success(result))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except ConfigurationError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, AttributeError):
            return outcome_response(Outcome.failed("group_model_request_invalid", "invalid group model settings request"))

    async def save_defaults(self):
        try:
            data = _document_optional(await request.body(), {"provider_id"},
                optional=("fallback_provider_id", "fallback_provider_ids"), limit=32768)
            operator, manager, _ = await self._prepare("role")

            def _allowed():
                status = require(manager.status(operator, layer="role"))
                return {item["id"] for item in status.get("providers", [])
                        if "text" in (item.get("capabilities") or ())}

            allowed_ids = await asyncio.to_thread(_allowed)
            saved = await save_global_model_defaults(self.controller, data, allowed_provider_ids=allowed_ids)
            invalidate_perception_cache(self.controller, "model")
            return outcome_response(Outcome.success(saved))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except HostControlError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("model_defaults_invalid", "invalid global model defaults request"))
        except OSError:
            return outcome_response(Outcome.failed("account_config_save_failed", "global model defaults could not be saved"))

    async def _prepare_voice(self, layer):
        username = current_request_username(request)
        if type(username) is not str or not username.strip() or username.startswith("api_key:"):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        session, runtime, settings, observed_at, _data_root, _ctx = await self._snapshot_host()
        target = settings.target(self.target_id)
        if not isinstance(target, GroupTarget) or not any(
                item.bot_id == target.bot_id and item.role_id == self.role_id
                for item in settings.personas):
            raise TaskError("group_model_target_required", "the configured group and role are unavailable")
        if layer == "window" and target.group_id == "*":
            raise TaskError("group_reply_target_required",
                            "通配群目标不承载单群覆盖，请选择具体群聊或编辑角色通用默认")
        bridge = session.bridge.groups
        account = bridge.accounts.get((target.platform_id, target.account_id))
        if account is None:
            raise TaskError("group_model_target_required", "the configured group account is unavailable")
        conversation_id, role, _instruction = await bridge._role(account, target.group_id)
        if role.subject_id != self.role_id or role.installation_id != runtime.installation_id:
            raise TaskError("group_model_role_changed", "the configured group now selects another role")
        scope = ScopeRef(runtime.installation_id, target.platform_id, ScopeKind.GROUP,
                         target.group_id, target.bot_id, target.account_id, conversation_id, target.group_id)
        if bridge.target_for_scope(scope) != target:
            raise TaskError("group_model_target_required", "the configured group route changed")
        operator = require_management_operator(
            runtime, username, at=observed_at, allow_api_key=False,
        )
        config_target = ConfigTarget(scope.installation_id, ConfigLayer.WINDOW, role, scope)
        return session, operator, config_target, scope

    async def voice(self):
        try:
            layer = self._layer_query()
            session, operator, config_target, _scope = await self._prepare_voice(layer)
            helper = ModelWebAPI(self.controller)
            payload = await asyncio.to_thread(
                lambda: helper._voice_projection(session, operator, layer=layer, target=config_target)
            )
            return outcome_response(Outcome.success(payload))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except ConfigurationError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, AttributeError):
            return outcome_response(Outcome.failed("group_model_unavailable", "group voice settings are unavailable"))

    async def voice_save(self):
        try:
            data = _document_optional(
                await request.body(),
                {"operation_key", "edit_token", "changes"},
                optional=("layer", "reset_to_inherit"),
            )
            layer, changes, resets = _validate_voice_save_payload(data)
            configure_payload = {
                "operation_key": data["operation_key"],
                "edit_token": data["edit_token"],
                "changes": changes,
            }
            if resets:
                configure_payload["reset_to_inherit"] = resets
            session, operator, config_target, _scope = await self._prepare_voice(layer)
            lock = self.controller._control_lock
            try:
                await asyncio.wait_for(lock.acquire(), timeout=VOICE_SAVE_LOCK_WAIT_SECONDS)
            except TimeoutError:
                return outcome_response(Outcome.failed(
                    "host_busy", "the companion host is starting or switching; nothing was written"))
            try:
                helper = ModelWebAPI(self.controller)
                saved = require(ReplyManagement(
                    session.application, target=config_target, layer=ConfigLayer(layer)
                ).configure(operator, configure_payload))
                invalidate_perception_cache(self.controller, "model")
                payload = helper._voice_projection(session, operator, layer=layer, target=config_target)
                return outcome_response(Outcome.success({
                    **payload,
                    "replayed": saved["replayed"],
                    "changed_fields": saved.get("changed_fields", []),
                }))
            finally:
                lock.release()
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except ConfigurationError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("model_request_invalid", "invalid voice settings request"))

    async def voice_test(self):
        try:
            data = _document_optional(
                await request.body(),
                {"language"},
                optional=("provider_id", "layer", "channel", "draft_overrides"),
                limit=4096,
            )
            provider_id = data.get("provider_id", "")
            language = data["language"]
            layer = data.get("layer", "role")
            channel = data.get("channel", "")
            draft_overrides = data.get("draft_overrides")
            if (type(provider_id) is not str or len(provider_id) > 128
                    or type(language) is not str or language not in VOICE_LANGUAGES
                    or type(layer) is not str or layer not in ("role", "window")
                    or type(channel) is not str or (channel and channel not in VOICE_CHANNELS)):
                raise ValueError("invalid TTS probe request")
            if draft_overrides is not None:
                if type(draft_overrides) is not dict or set(draft_overrides) - (VOICE_CHANGES - {"voice_timeout_seconds"}):
                    raise ValueError("invalid TTS draft overrides")
                for key, val in draft_overrides.items():
                    max_len = 512 if key in VOICE_FALLBACK_FIELD_SET else 128
                    if type(val) is not str or len(val) > max_len:
                        raise ValueError("invalid TTS draft override value")
            session, operator, config_target, scope = await self._prepare_voice(layer)
            helper = ModelWebAPI(self.controller)
            projection = await asyncio.to_thread(
                lambda: helper._voice_projection(session, operator, layer=layer, target=config_target)
            )
            response = await helper._probe_voice_candidates(
                projection=projection,
                language=language,
                provider_id=provider_id,
                channel=channel or "group",
                draft_overrides=draft_overrides,
                scope=scope,
                authorize_recheck=lambda: None,
            )
            return outcome_response(Outcome.success(response))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except ConfigurationError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("model_request_invalid", "invalid voice probe request"))
