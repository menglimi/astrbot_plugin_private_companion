"""Dashboard-only reply preferences for one configured group, role and native session."""

import asyncio
from contextlib import nullcontext
import json
import threading
from weakref import WeakKeyDictionary

from astrbot.api.web import request
from companion_v2.adapters.astrbot.native import route_id
from companion_v2.configuration.contract import contract_of, layers_of, provenance_of
from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationError
from companion_v2.conversation.participation import CONFIG_GROUP as PARTICIPATION_GROUP
from companion_v2.conversation.participation import CONFIG_OWNER as PARTICIPATION_OWNER
from companion_v2.conversation.reply_management import ReplyManagement
from companion_v2.conversation.scope_family import group_identity_scope, group_scope_keys
from companion_v2.execution.models import TaskContext, TaskError, digest
from companion_v2.expression.style_management import ExpressionStyleManagement
try:
    from companion_v2.foundation.async_work import run_sqlite_work_shielded
except ImportError:
    async def run_sqlite_work_shielded(fn, /, *args, **kwargs):
        return await asyncio.to_thread(fn, *args, **kwargs)
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import (OperationRef, RoleOwnerRef, ScopeKind, ScopeRef, SubjectKind,
                                         SubjectRef, VersionRef)

from .group_settings import GroupTarget, group_session_matches
from .management_identity import dashboard_operator
from .web_api import outcome_response


INTERJECTION_FIELDS = (
    "enable_group_interjection",
    "group_interject_min_interval_minutes",
    "group_interject_max_daily",
    "enable_group_interjection_feedback",
    "group_interject_feedback_window_seconds",
)

# A configured group that has never bound a role, or that has no original V2
# conversation, is an expected empty state rather than a read failure.
# Installation, authorization and identity failures are not empty groups, so
# only these codes degrade into an empty page.
DEGRADED_STYLE_REASONS = ("role_binding_missing", "expression_group_context_required")
_STYLE_CONTEXT_CACHE_LOCK = threading.Lock()
_STYLE_CONTEXT_CACHE: WeakKeyDictionary = WeakKeyDictionary()
_STYLE_CONTEXT_CACHE_MAX = 256


class GroupReplyWebAPI:
    def __init__(self, controller, target_id, role_id, group_id=None):
        self.controller, self.target_id, self.role_id = controller, target_id, role_id
        self.group_id = group_id

    def routes(self, prefix, *, dynamic=False):
        routes = [(prefix, self.status, ["GET"], "Read this group's reply preferences"),
                (prefix + "/preview", self.preview, ["POST"], "Preview this group's reply without model access"),
                (prefix + "/configure", self.configure, ["POST"], "Save this group's reply preferences"),
                (prefix + "/reset-window", self.reset_window, ["POST"],
                 "Reset this group's reply overrides to inherit role defaults"),
                (prefix + "/expression", self.expression, ["GET"], "Read this group's expression-learning bounds"),
                (prefix + "/expression/configure", self.expression_configure, ["POST"],
                 "Save this group's expression-learning bounds"),
                (prefix + "/participation", self.participation, ["GET"],
                 "Read this group's active interjection settings"),
                (prefix + "/participation/configure", self.participation_configure, ["POST"],
                 "Save this group's active interjection settings"),
                (prefix + "/style", self.style, ["GET"], "Review this group's learned expression signals"),
                (prefix + "/style/samples", self.style_samples, ["GET"], "Review this group's writing samples"),
                (prefix + "/style/revise", self.style_revise, ["POST"], "Edit a group expression rule"),
                (prefix + "/style/samples/command", self.style_sample_command, ["POST"], "Decide a group writing sample"),
                (prefix + "/style/samples/command/batch", self.style_sample_command_batch, ["POST"],
                 "Decide multiple group writing samples in one transaction"),
                (prefix + "/style/learn", self.style_learn, ["POST"], "Learn from eligible group samples"),
                (prefix + "/style/export", self.style_export, ["POST"], "Export this group's adopted rules"),
                (prefix + "/style/import/preview", self.style_import_preview, ["POST"], "Preview group rule import"),
                (prefix + "/style/import/apply", self.style_import_apply, ["POST"], "Import group rules for review"),
                (prefix + "/style/command", self.style_command, ["POST"],
                 "Decide a group expression signal"),
                (prefix + "/style/command/batch", self.style_command_batch, ["POST"],
                 "Decide multiple group expression signals in one transaction"),
                (prefix + "/style/prereview/audit", self.style_prereview_audit, ["GET"],
                 "List 7-day expression prereview audit log for this group"),
                (prefix + "/style/prereview/rollback", self.style_prereview_rollback, ["POST"],
                 "Roll back recent expression prereview or batch decisions within 7 days"),
                (prefix + "/style/dedupe", self.style_dedupe, ["POST"],
                 "Preview or consolidate duplicate group expression rules")]
        if not dynamic:
            return routes

        def bind(method_name):
            async def handle(group_id):
                api = GroupReplyWebAPI(self.controller, self.target_id, self.role_id, group_id)
                return await getattr(api, method_name)()
            return handle

        return [(path, bind(handler.__name__), methods, description)
                for path, handler, methods, description in routes]

    def _selected_target(self, settings, *, allow_wildcard=False):
        configured = settings.target(self.target_id)
        if self.group_id is None:
            if not allow_wildcard and isinstance(configured, GroupTarget) and configured.group_id == "*":
                raise TaskError("group_reply_target_required",
                                "通配群目标不承载单群覆盖，请选择具体群聊或编辑角色默认设置")
            return configured
        if not isinstance(configured, GroupTarget) or configured.group_id != "*" or self.group_id == "*":
            raise TaskError("group_reply_target_required", "select a group covered by the wildcard target")
        try:
            route_id(self.group_id)
        except ValueError:
            raise TaskError("group_reply_target_required", "select a valid group route") from None
        selected = settings.group_target(configured.platform_id, configured.account_id, self.group_id)
        if selected is None or selected.bot_id != configured.bot_id:
            raise TaskError("group_reply_target_required", "the native group target changed")
        return selected

    @staticmethod
    def _account(bridge, selected):
        account = bridge.accounts.get((selected.platform_id, selected.account_id))
        if account is None:
            raise TaskError("host_account_unavailable",
                            "该群绑定的机器人账号当前未连接，请先在「账号与会话」中核对并恢复连接后重试")
        return account

    @staticmethod
    def _query_value(query, key, default=None):
        if key not in query:
            return default
        getlist = getattr(query, "getlist", None)
        if callable(getlist):
            values = getlist(key)
            if len(values) != 1:
                raise ValueError("repeated group reply query")
            return values[0]
        return query.get(key, default)

    @classmethod
    def _session(cls, group_id, *, allowed=()):
        query = request.query
        keys = set(query.keys()) if query else set()
        if keys - {"session_id", *allowed}:
            raise ValueError("unexpected group reply query")
        getlist = getattr(query, "getlist", None)
        if callable(getlist) and any(len(getlist(key)) != 1 for key in keys):
            raise ValueError("unexpected group reply query")
        session_id = cls._query_value(query, "session_id", group_id)
        if not group_session_matches(session_id, group_id):
            raise TaskError("group_reply_session_invalid", "select this group's shared or per-member native session")
        return session_id

    @classmethod
    def _resolve_layer(cls, action, data):
        allow_layer = action in ("status", "preview", "configure", "reset_window")
        query = request.query
        query_explicit = bool(query and "layer" in query)
        layer = ConfigLayer.WINDOW
        if query_explicit:
            if not allow_layer:
                raise TaskError("group_reply_request_invalid", "this route does not accept layer overrides")
            raw_query_layer = cls._query_value(query, "layer")
            if raw_query_layer not in ("role", "window"):
                raise TaskError("group_reply_request_invalid", "select role defaults or this group window")
            layer = ConfigLayer(raw_query_layer)
        if isinstance(data, dict) and "layer" in data:
            raw_body_layer = data.pop("layer")
            if raw_body_layer not in ("role", "window"):
                raise TaskError("group_reply_request_invalid", "select role defaults or this group window")
            body_layer = ConfigLayer(raw_body_layer)
            if query_explicit and body_layer is not layer:
                raise TaskError("group_reply_request_invalid", "conflicting configuration layer selection")
            layer = body_layer
        return layer

    @staticmethod
    async def _body(action):
        raw = await request.body()
        limit = 300000 if action == "preview" else 16384 if action == "reset_window" else 8192
        if len(raw) > limit:
            raise ValueError("group reply request is too large")

        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate field")
                result[key] = value
            return result

        def finite(value):
            raise ValueError("nonfinite value")

        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=finite)
        if action == "preview":
            expected, optional = {"settings", "text"}, {"image_count"}
        elif action == "configure":
            expected, optional = {"operation_key", "edit_token", "changes"}, {"reset_to_inherit", "layer"}
        elif action == "reset_window":
            expected, optional = {"operation_key"}, {"fields", "edit_token", "layer"}
        elif action == "participation_configure":
            expected, optional = {"operation_key", "edit_token", "changes"}, {"reset_to_inherit"}
        else:
            expected, optional = {"operation_key", "edit_token", "changes"}, set()
        if type(data) is not dict or not expected <= set(data) or set(data) - expected - optional:
            raise ValueError("unexpected or missing group reply fields")
        return data

    async def _run(self, action, data=None):
        async with self.controller._control_lock:
            try:
                controller = self.controller
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "plugin is stopped")
                username = request.username
                if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                    raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
                session = controller.session or controller.last_session
                if session is None or controller.runtime is None:
                    raise TaskError("staging_not_initialized", "load the V2 profile first")
                selected = self._selected_target(controller.settings)
                if (not isinstance(selected, GroupTarget) or selected.group_id == "*"
                        or not any(p.bot_id == selected.bot_id and p.role_id == self.role_id
                                   for p in controller.settings.personas)):
                    raise TaskError("group_reply_target_required", "the configured group/role is unavailable")
                allow_layer = action in ("status", "preview", "configure", "reset_window")
                session_id = self._session(selected.group_id, allowed=("layer",) if allow_layer else ())
                payload = dict(data) if isinstance(data, dict) else data
                layer = self._resolve_layer(action, payload)
                bridge = session.bridge.groups
                account = self._account(bridge, selected)
                conversation_id, role, _ = await bridge._role(account, session_id)
                if role.subject_id != self.role_id or role.installation_id != controller.runtime.installation_id:
                    raise TaskError("group_reply_role_changed", "the native group session selected another role")
                scope = ScopeRef(controller.runtime.installation_id, selected.platform_id, ScopeKind.GROUP,
                                 selected.group_id, selected.bot_id, selected.account_id, conversation_id, session_id)
                if bridge.target_for_scope(scope) != selected:
                    raise TaskError("group_reply_target_required", "the native group target changed")
                target = ConfigTarget(scope.installation_id, ConfigLayer.WINDOW, role, scope)
                observed_at = controller.now()

                def _execute_sync():
                    operator = dashboard_operator(controller.runtime, username, at=observed_at)
                    manager = ReplyManagement(session.application, target=target, layer=layer)
                    if action == "status":
                        result = manager.status(operator)
                    elif action == "preview":
                        result = manager.preview(operator, payload["settings"], payload["text"],
                                                 payload.get("image_count", 0))
                    elif action == "expression":
                        result = manager.expression_status(operator)
                    elif action == "expression_configure":
                        result = manager.expression_configure(operator, payload)
                    elif action == "participation":
                        result = self._participation_status(session.application, operator, target, observed_at)
                        if result.is_success:
                            result.value.update(target_id=self.target_id, role_id=self.role_id, session_id=session_id,
                                                scope_kind="group")
                    elif action == "participation_configure":
                        return self._participation_configure(
                            session.application, operator, target, payload, observed_at,
                            target_id=self.target_id, role_id=self.role_id, session_id=session_id)
                    elif action == "reset_window":
                        result = manager.reset_window_overrides(operator, payload)
                    else:
                        result = manager.configure(operator, payload)
                    if result.is_success and action != "preview":
                        status = result.value if action in ("status", "expression", "participation") else result.value["status"]
                        status.update(target_id=self.target_id, role_id=self.role_id, session_id=session_id,
                                      scope_kind="group")
                        if action in ("status", "configure", "reset_window"):
                            from .reply_api import ReplyWebAPI
                            from .video.compressor import video_capabilities_status
                            status["tts"] = ReplyWebAPI(controller)._tts_catalog()
                            status["video"] = video_capabilities_status()
                            try:
                                from .private_semantic_debounce import semantic_debounce_status
                                status["private_debounce_semantic_status"] = semantic_debounce_status(
                                    getattr(controller, "config", None),
                                    data_root=getattr(controller, "data_root", None),
                                )
                            except Exception:
                                status["private_debounce_semantic_status"] = {
                                    "onnx": {"ready": False, "reason": "unavailable"},
                                    "laya": {"ready": False, "mode": "", "model": "", "reason": "unavailable"},
                                }
                            try:
                                from .core_reply_cadence import passive_cadence_status
                                status["passive_cadence_status"] = passive_cadence_status(
                                    data_root=getattr(controller, "data_root", None),
                                    router=getattr(session.application, "router", None),
                                )
                            except Exception:
                                status["passive_cadence_status"] = {
                                    "laya": {"ready": False, "mode": "", "model": "", "reason": "unavailable"},
                                    "llm": {"ready": False, "task_kind": "", "task_label": ""},
                                }
                    return result

                return outcome_response(await run_sqlite_work_shielded(_execute_sync))
            except TaskError as error:
                return outcome_response(Outcome.failed(error.code, str(error)))
            except ConfigurationError as error:
                return outcome_response(Outcome.failed(error.code, str(error)))
            except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
                return outcome_response(Outcome.failed("group_reply_request_invalid", "invalid group reply settings request"))

    @staticmethod
    def _participation_status(application, operator, target, observed_at):
        read = application.configuration.read(operator, target=target, group_id=PARTICIPATION_GROUP,
                                              observed_at=observed_at)
        if read.failure is not None:
            return Outcome.failed(read.failure.code, read.failure.reason)
        snapshot = read.unwrap()
        prefix = PARTICIPATION_GROUP + "."
        fields = contract_of(application.configuration.registry, PARTICIPATION_GROUP)
        selected_fields = {}
        settings = {}
        for name in INTERJECTION_FIELDS:
            entry = dict(fields[name])
            entry.update(write_layer=ConfigLayer.WINDOW.value, editable_layers=[ConfigLayer.WINDOW.value])
            selected_fields[name] = entry
            settings[name] = snapshot.fields[prefix + name].value
        provenance = provenance_of(snapshot, PARTICIPATION_GROUP)
        return Outcome.success({
            "settings": settings,
            "edit_token": snapshot.edit_token,
            "revision": snapshot.revision,
            "configuration_token": snapshot.resolution_token,
            "group_id": PARTICIPATION_GROUP,
            "scope": ConfigLayer.WINDOW.value,
            "apply_mode": "immediate",
            "layers": layers_of(target),
            "provenance": {name: provenance[name] for name in INTERJECTION_FIELDS},
            "fields": selected_fields,
        })

    @classmethod
    def _participation_configure(cls, application, operator, target, data, observed_at,
                                 *, target_id, role_id, session_id):
        changes = data["changes"]
        resets = data.get("reset_to_inherit", [])
        if (type(data["operation_key"]) is not str or not data["operation_key"].strip()
                or len(data["operation_key"]) > 128 or type(data["edit_token"]) is not str
                or len(data["edit_token"]) != 64 or type(changes) is not dict
                or (not changes and not resets)
                or type(resets) is not list or any(type(name) is not str for name in resets)
                or any(type(name) is not str for name in changes)
                or set(changes).union(resets) - set(INTERJECTION_FIELDS)
                or set(changes).intersection(resets) or len(set(resets)) != len(resets)):
            return Outcome.failed("group_participation_configuration_invalid",
                                  "provide valid interjection fields for this group")
        operation_id = "group-participation-config:" + digest(
            [operator.subject, target.key, data["operation_key"]])
        result = application.configuration.patch(
            operator, target=target, group_id=PARTICIPATION_GROUP,
            operation=OperationRef(operation_id, PARTICIPATION_OWNER, target.authorization_scope,
                                   VersionRef(operation_id, 1), operation_id),
            expected_edit_token=data["edit_token"],
            changes={PARTICIPATION_GROUP + "." + name: value for name, value in changes.items()},
            reset_to_inherit=tuple(PARTICIPATION_GROUP + "." + name for name in resets),
            observed_at=observed_at)
        if result.failure is not None:
            return Outcome.failed(result.failure.code, result.failure.reason)
        receipt = result.unwrap()
        application.notify()
        payload = {"result": {"operation_id": receipt.operation_id, "replayed": receipt.replayed}}
        status = cls._participation_status(application, operator, target, observed_at)
        if status.is_success:
            status.value.update(target_id=target_id, role_id=role_id, session_id=session_id, scope_kind="group")
            payload["status"] = status.unwrap()
        return Outcome.success(payload)

    async def status(self):
        return await self._run("status")

    async def preview(self):
        try:
            data = await self._body("preview")
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("group_reply_request_invalid", "invalid UTF-8 group reply preview request"))
        return await self._run("preview", data)

    async def configure(self):
        try:
            data = await self._body("configure")
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("group_reply_request_invalid", "invalid UTF-8 group reply settings request"))
        return await self._run("configure", data)

    async def reset_window(self):
        try:
            data = await self._body("reset_window")
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("group_reply_request_invalid", "invalid UTF-8 group reply reset request"))
        return await self._run("reset_window", data)

    async def expression(self):
        return await self._run("expression")

    async def expression_configure(self):
        try:
            data = await self._body("expression_configure")
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("group_reply_request_invalid", "invalid UTF-8 expression settings request"))
        return await self._run("expression_configure", data)

    async def participation(self):
        return await self._run("participation")

    async def participation_configure(self):
        try:
            data = await self._body("participation_configure")
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("group_reply_request_invalid",
                                                   "invalid UTF-8 group participation settings request"))
        return await self._run("participation_configure", data)

    @staticmethod
    def _empty_style_page(reason, *, samples=False):
        """A group that has no readable expression scope is an empty page.

        The page shows one source per configured group, so failing the whole
        request turns an expected "this group has not produced a V2 turn yet"
        state into a page-level alert. Row-level unreadability is already
        expressed with ``unavailable_reason``; the group-level empty state uses
        the same field. The samples reader additionally aggregates one
        ``runtime`` block per source, so that page keeps the zeroed shape of a
        readable source instead of leaving the block undefined. Commands still
        require a real context.
        """
        page = {"items": [], "counts": {}, "kind_counts": {"style": 0, "grammar": 0}, "total_count": 0,
                "next_cursor": None, "unavailable_reason": reason}
        if samples:
            # Stable defaults for a source whose session cannot be read yet.
            # The field names align with the runtime contract the samples page
            # reads: it aggregates every source the same way and already
            # tolerates both the old and the new shape of the hosted
            # ``status()`` payload.
            page.update(sample_review_enabled=False, runtime={
                "last_result": None, "running": False, "learning_enabled": False,
                "application_enabled": False, "minimum_samples": 0, "eligible_samples": 0,
                "new_messages": None, "required_new_messages": None,
                "group_batches_today": 0, "group_daily_batch_limit": 0})
        return page

    def _degraded_style_page(self, controller, scope, reason, *, samples, role_id):
        """Empty page for an expected "no readable scope" state.

        Only ``list`` reports the legacy-scope diagnostic; the samples page has
        no equivalent column.
        """
        page = self._empty_style_page(reason, samples=samples)
        if not samples:
            page["legacy_orphan_count"] = self._legacy_expression_count(controller, scope, role_id)
        return page

    @staticmethod
    def _legacy_expression_count(controller, scope, role_id):
        """Count old group rules this group still cannot read.

        Old group imports used ``conversation_id = session_id = group_id``. The
        group scope family now includes that identity scope, so those rows are
        listed, decided and injected like any other group rule and must not be
        reported as "not yet effective". The counter stays as a read-only
        diagnostic for rows the family cannot resolve; it never moves a row,
        because run and signal identities derive from the scope and a careless
        migration would duplicate evidence and rotation history.
        """
        legacy = group_identity_scope(scope)
        if legacy is None:
            return 0
        role = SubjectRef(scope.installation_id, SubjectKind.BOT, role_id)
        if digest(legacy) in group_scope_keys(controller.runtime, scope, role):
            return 0
        owner = RoleOwnerRef(scope.installation_id, scope.bot_id, role_id)
        row = controller.runtime.read_one("""SELECT COUNT(*) AS count FROM expression_style_signals
            WHERE owner_key = ? AND scope_key = ?""", (digest(owner), digest(legacy)))
        return int(row["count"]) if row is not None else 0

    def _style_context(self, controller, session_id, binding, scope):
        runtime = controller.runtime
        cache_key = (digest(scope), str(session_id),
                     str(binding.role.subject_id), int(binding.revision))
        with _STYLE_CONTEXT_CACHE_LOCK:
            per_runtime = _STYLE_CONTEXT_CACHE.get(runtime)
            cached = per_runtime.get(cache_key) if per_runtime is not None else None
        if cached is not None and cached.scope == scope and cached.role_binding == binding:
            return cached

        def _store_cached(ctx):
            with _STYLE_CONTEXT_CACHE_LOCK:
                bucket = _STYLE_CONTEXT_CACHE.get(runtime)
                if bucket is None:
                    bucket = {}
                    _STYLE_CONTEXT_CACHE[runtime] = bucket
                if len(bucket) >= _STYLE_CONTEXT_CACHE_MAX and cache_key not in bucket:
                    bucket.pop(next(iter(bucket)))
                bucket[cache_key] = ctx

        from companion_v2.conversation.native_turns import latest_scope
        native = latest_scope(runtime, scope)
        if native is not None:
            try:
                context = TaskContext.restore(json.loads(native["context_json"]))
            except (TypeError, ValueError, KeyError):
                context = None
            if (context is not None and context.key == native["context_key"]
                    and context.scope == scope and context.role_binding == binding):
                _store_cached(context)
                return context
        rows = runtime.read_all("""SELECT origin_key, context_json FROM conversation_batches b
            WHERE json_extract(b.context_json, '$.role_binding.scope.installation_id') = ?
              AND json_extract(b.context_json, '$.role_binding.scope.platform') = ?
              AND json_extract(b.context_json, '$.role_binding.scope.native_scope_id') = ?
              AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
              AND json_extract(b.context_json, '$.role_binding.scope.account_id') = ?
              AND json_extract(b.context_json, '$.role_binding.scope.conversation_id') = ?
              AND json_extract(b.context_json, '$.role_binding.scope.session_id') = ?
              AND json_extract(b.context_json, '$.role_binding.scope.kind') = ?
              AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?
              AND json_extract(b.context_json, '$.role_binding.revision') = ?
            ORDER BY b.rowid DESC LIMIT 100""",
            (scope.installation_id, scope.platform, scope.native_scope_id, scope.bot_id, scope.account_id,
             scope.conversation_id, session_id, scope.kind.value, binding.role.subject_id, binding.revision))
        for row in rows:
            try:
                context = TaskContext.restore(json.loads(row["context_json"]))
            except (TypeError, ValueError, KeyError):
                continue
            if context.key == row["origin_key"] and context.scope == scope and context.role_binding == binding:
                _store_cached(context)
                return context
        raise TaskError("expression_group_context_required", "this group session has no original conversation yet")

    async def _style(self, *, command=False, method=None):
        try:
            method = method or ("command" if command else "list")
            query = request.query
            if method == "list_prereview_audit":
                allowed = {"session_id", "days"}
            else:
                allowed = {"session_id"} if command else {"session_id", "state", "dimension", "kind", "limit", "after_id"}
                if method == "list_samples":
                    allowed.discard("dimension")
                    allowed.discard("kind")
            if set(query.keys()) - allowed or any(len(query.getlist(key)) != 1 for key in query.keys()):
                raise ValueError("unexpected or repeated style query fields")
            data = None
            if command:
                raw = await request.body()
                if len(raw) > (
                    300000
                    if method in ("preview_import", "import_pack", "batch_command", "sample_batch_command")
                    else 100000
                ):
                    raise ValueError("command too large")

                def unique(pairs):
                    values = {}
                    for key, value in pairs:
                        if key in values:
                            raise ValueError("duplicate field")
                        values[key] = value
                    return values

                def finite(_value):
                    raise ValueError("nonfinite value")

                data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=finite)
                if method == "dedupe_rules":
                    if type(data) is not dict or type(data.get("dry_run")) is not bool:
                        raise ValueError("unexpected style dedupe fields")
                    expected = {"dry_run"} if data["dry_run"] else {"dry_run", "operation_key"}
                    if set(data) != expected:
                        raise ValueError("unexpected style dedupe fields")
                elif method == "rollback_prereview_audit":
                    if type(data) is not dict or not {"operation_key"} <= set(data) or set(data) - {"operation_key", "audit_ids"}:
                        raise ValueError("unexpected prereview rollback fields")
                else:
                    fields = {
                        "command": {"signal_id", "action", "view_token", "operation_key"},
                        "batch_command": {"items", "operation_key"},
                        "sample_command": {"handle", "action", "view_token", "operation_key"},
                        "sample_batch_command": {"items", "operation_key"},
                        "revise": {"signal_id", "view_token", "operation_key", "changes"},
                        "learn": set(), "export_pack": {"signal_ids"},
                        "preview_import": {"package_json"},
                        "import_pack": {"package_json", "preview_token", "operation_key"},
                    }[method]
                    if type(data) is not dict or (set(data) != fields and not (method == "export_pack" and not data)):
                        raise ValueError("unexpected style decision fields")
                if method in ("preview_import", "import_pack"):
                    package = data.pop("package_json")
                    if type(package) is not str or len(package.encode("utf-8")) > 250000:
                        raise ValueError("invalid expression pack")
                    data["raw_pack"] = json.loads(package, object_pairs_hook=unique, parse_constant=finite)
            elif method == "list_prereview_audit":
                parsed_days = int(query.get("days", "7"))
                if not 1 <= parsed_days <= 7:
                    raise ValueError("audit window must be between 1 and 7 days")
            else:
                int(query.get("limit", "20"))

            read_only = (
                method in ("list", "list_samples", "list_prereview_audit", "export_pack", "preview_import")
                or (method == "dedupe_rules" and isinstance(data, dict) and data.get("dry_run") is True)
            )
            async with (self.controller._lifecycle_lock if read_only else nullcontext()):
                async with self.controller._control_lock:
                    controller = self.controller
                    if controller._terminated:
                        raise TaskError("staging_host_terminated", "plugin is stopped")
                    username = request.username
                    if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                        raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
                    session = controller.session or controller.last_session
                    if session is None or controller.runtime is None:
                        raise TaskError("staging_not_initialized", "load the V2 profile first")
                    selected = self._selected_target(controller.settings, allow_wildcard=not command)
                    if not command and isinstance(selected, GroupTarget) and selected.group_id == "*":
                        if method == "list_prereview_audit":
                            req_days = int(query.get("days", "7"))
                            return outcome_response(Outcome.success({"entries": [], "days": req_days, "rollbackable_count": 0}))
                        return outcome_response(Outcome.success(
                            self._empty_style_page("group_reply_target_required", samples=method == "list_samples")))
                    if not isinstance(selected, GroupTarget) or selected.group_id == "*" or not any(
                            p.bot_id == selected.bot_id and p.role_id == self.role_id for p in controller.settings.personas):
                        raise TaskError("group_reply_target_required", "the configured group/role is unavailable")
                    session_id = self._session(selected.group_id, allowed=allowed - {"session_id"})
                    bridge = session.bridge.groups
                    account = self._account(bridge, selected)
                    conversation_id, role, _ = await bridge._role(account, session_id)
                    if role.subject_id != self.role_id or role.installation_id != controller.runtime.installation_id:
                        raise TaskError("group_reply_role_changed", "the native group session selected another role")
                    scope = ScopeRef(controller.runtime.installation_id, selected.platform_id, ScopeKind.GROUP,
                                     selected.group_id, selected.bot_id, selected.account_id, conversation_id, session_id)
                    if bridge.target_for_scope(scope) != selected:
                        raise TaskError("group_reply_target_required", "the native group target changed")
                    observed_at = controller.now()

                    # Run ALL SQLite resolution, context lookup, and style management work OFF the event loop!
                    def _resolve_and_execute():
                        current = session.application.tasks.identity.resolve_role(scope, observed_at=observed_at)
                        if current.failure:
                            if method in ("list", "list_samples") and current.failure.code in DEGRADED_STYLE_REASONS:
                                page = self._degraded_style_page(controller, scope, current.failure.code,
                                                                 samples=method == "list_samples", role_id=self.role_id)
                                return Outcome.success(page), None
                            if method == "list_prereview_audit" and current.failure.code in DEGRADED_STYLE_REASONS:
                                return Outcome.success({"entries": [], "days": int(query.get("days", "7")), "rollbackable_count": 0}), None
                            if method in ("list", "list_samples", "list_prereview_audit"):
                                raise TaskError(current.failure.code, current.failure.reason)
                            raise TaskError("expression_group_context_required", "this group session has no original conversation yet")
                        binding = current.unwrap()
                        if binding.role != role:
                            raise TaskError("group_reply_role_changed", "the native group session selected another role")
                        try:
                            context = self._style_context(controller, session_id, binding, scope)
                        except TaskError as error:
                            if method in ("list", "list_samples") and error.code in DEGRADED_STYLE_REASONS:
                                page = self._degraded_style_page(controller, scope, error.code,
                                                                 samples=method == "list_samples",
                                                                 role_id=binding.role.subject_id)
                                return Outcome.success(page), None
                            if method == "list_prereview_audit" and error.code in DEGRADED_STYLE_REASONS:
                                return Outcome.success({"entries": [], "days": int(query.get("days", "7")), "rollbackable_count": 0}), None
                            raise
                        operator = dashboard_operator(controller.runtime, username, at=observed_at)
                        manager = ExpressionStyleManagement(session.application)
                        if method == "learn":
                            prepared = manager.prepare_learn(operator=operator, context=context)
                            return prepared, "launch_learn"
                        if command:
                            return getattr(manager, method)(operator=operator, context=context, **data), None
                        if method == "list_prereview_audit":
                            days = int(query.get("days", "7"))
                            return manager.list_prereview_audit(operator=operator, context=context, days=days), None
                        try:
                            limit = int(query.get("limit", "20"))
                        except (TypeError, ValueError):
                            raise ValueError("invalid page size") from None
                        arguments = {"state": query.get("state") or ("all" if method == "list_samples" else "pending"),
                                     "limit": limit, "after_id": query.get("after_id") or None}
                        if method == "list":
                            arguments["dimension"] = query.get("dimension") or None
                            arguments["kind"] = query.get("kind") or None
                            result = manager.list(operator=operator, context=context, **arguments)
                            if result.is_success:
                                page = result.unwrap()
                                page["legacy_orphan_count"] = self._legacy_expression_count(
                                    controller, scope, binding.role.subject_id)
                                return Outcome.success(page), None
                            return result, None
                        return getattr(manager, method)(operator=operator, context=context, **arguments), None

                    async def _finish():
                        result, follow_up = await run_sqlite_work_shielded(_resolve_and_execute)
                        if follow_up == "launch_learn":
                            if result.failure is not None:
                                return outcome_response(result)
                            payload = result.unwrap()
                            if payload["launch"] is None:
                                return outcome_response(Outcome.success(payload["result"]))
                            launched = session.application.expression_style.launch_prepared(*payload["launch"])
                            return outcome_response(Outcome.success(launched))
                        return outcome_response(result)

                    # All mutating routes MUST execute while holding _control_lock (matching ReplyWebAPI._style).
                    if not read_only:
                        return await _finish()

                # Read-only routes release _control_lock and execute concurrently under _lifecycle_lock.
                return await _finish()
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("expression_query_invalid", "invalid group style request"))

    async def style(self):
        return await self._style()

    async def style_command(self):
        return await self._style(command=True)

    async def style_command_batch(self):
        return await self._style(command=True, method="batch_command")

    async def style_samples(self):
        return await self._style(method="list_samples")

    async def style_sample_command(self):
        return await self._style(command=True, method="sample_command")

    async def style_sample_command_batch(self):
        return await self._style(command=True, method="sample_batch_command")

    async def style_prereview_audit(self):
        return await self._style(command=False, method="list_prereview_audit")

    async def style_prereview_rollback(self):
        return await self._style(command=True, method="rollback_prereview_audit")

    async def style_learn(self):
        return await self._style(command=True, method="learn")

    async def style_revise(self):
        return await self._style(command=True, method="revise")

    async def style_export(self):
        return await self._style(command=True, method="export_pack")

    async def style_import_preview(self):
        return await self._style(command=True, method="preview_import")

    async def style_import_apply(self):
        return await self._style(command=True, method="import_pack")

    async def style_dedupe(self):
        return await self._style(command=True, method="dedupe_rules")
