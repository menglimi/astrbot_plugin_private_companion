"""Dashboard-only reply preferences, offline preview and sanitized diagnostics."""

import asyncio
from contextlib import nullcontext
import json

from astrbot.api.web import request
from companion_v2.configuration.models import ConfigLayer
from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation.recall_management import RecallManagement
from companion_v2.conversation.reply_management import ReplyManagement
from companion_v2.execution.models import TaskError
from companion_v2.expression.style_management import ExpressionStyleManagement
try:
    from companion_v2.foundation.async_work import run_sqlite_work_shielded
except ImportError:
    async def run_sqlite_work_shielded(fn, /, *args, **kwargs):
        return await asyncio.to_thread(fn, *args, **kwargs)
from companion_v2.foundation.outcome import Outcome
from companion_v2.storage.runtime import StorageOpenError
from .management_identity import dashboard_operator


PREFIX = "/astrbot_plugin_private_companion/reply"
READ_ONLY_STYLE_METHODS = frozenset({
    "list", "list_samples", "list_prereview_audit", "export_pack", "preview_import", "preview_dedupe",
})


class ReplyWebAPI:
    def __init__(self, controller):
        self.controller = controller

    def routes(self):
        return [(PREFIX, self.status, ["GET"], "Read reply settings and recent diagnostics"),
                (PREFIX + "/preview", self.preview, ["POST"], "Preview reply segmentation without model access"),
                (PREFIX + "/configure", self.configure, ["POST"], "Save reply settings for subsequent turns"),
                (PREFIX + "/reset-window", self.reset_window, ["POST"],
                 "Reset window-layer reply overrides to inherit role defaults"),
                (PREFIX + "/expression", self.expression, ["GET"], "Read the expression-learning bounds"),
                (PREFIX + "/expression/configure", self.expression_configure, ["POST"],
                 "Save the expression-learning bounds"),
                (PREFIX + "/style", self.style, ["GET"], "Review learned expression signals"),
                (PREFIX + "/style/revise", self.style_revise, ["POST"], "Edit a learned expression rule"),
                (PREFIX + "/style/samples", self.style_samples, ["GET"], "Review original expression samples"),
                (PREFIX + "/style/samples/command", self.style_sample_command, ["POST"], "Decide an expression sample"),
                (PREFIX + "/style/samples/command/batch", self.style_sample_command_batch, ["POST"],
                 "Decide multiple expression samples in one transaction"),
                (PREFIX + "/style/learn", self.style_learn, ["POST"], "Learn from this window's eligible samples"),
                (PREFIX + "/style/export", self.style_export, ["POST"], "Export adopted expression rules"),
                (PREFIX + "/style/import/preview", self.style_import_preview, ["POST"],
                 "Preview an expression rule-pack import"),
                (PREFIX + "/style/import/apply", self.style_import_apply, ["POST"],
                 "Import expression rules into the review queue"),
                (PREFIX + "/style/command", self.style_command, ["POST"],
                 "Decide a learned expression signal"),
                (PREFIX + "/style/command/batch", self.style_command_batch, ["POST"],
                 "Decide multiple learned expression signals in one transaction"),
                (PREFIX + "/style/prereview/audit", self.style_prereview_audit, ["GET"],
                 "List 7-day expression prereview audit log"),
                (PREFIX + "/style/prereview/rollback", self.style_prereview_rollback, ["POST"],
                 "Roll back recent expression prereview or batch decisions within 7 days"),
                (PREFIX + "/style/cleanup", self.style_cleanup, ["POST"],
                 "Reject pending expression candidates whose evidence is gone"),
                (PREFIX + "/style/dedupe", self.style_dedupe, ["POST"],
                 "Preview or consolidate duplicate expression rules"),
                (PREFIX + "/recalls", self.recalls, ["GET"],
                 "Read this window's withdrawn messages within the configured bound"),
                (PREFIX + "/harassment", self.harassment, ["GET"],
                 "Read anti-harassment settings, directory and audit"),
                (PREFIX + "/harassment/settings", self.harassment_settings, ["POST"],
                 "Save anti-harassment judgment and disposal settings"),
                (PREFIX + "/harassment/block", self.harassment_block, ["POST"],
                 "Move one private user into the blacklist"),
                (PREFIX + "/harassment/unblock", self.harassment_unblock, ["POST"],
                 "Remove one private user from the blacklist"),
                (PREFIX + "/harassment/extend", self.harassment_extend, ["POST"],
                 "Change one blacklist entry's expiry"),
                (PREFIX + "/harassment/false-positive", self.harassment_false_positive, ["POST"],
                 "Release a false positive and keep its evidence in the audit"),
                (PREFIX + "/harassment/export", self.harassment_export, ["POST"],
                 "Export anti-harassment settings, directory and audit"),
                (PREFIX + "/harassment/import", self.harassment_import, ["POST"],
                 "Import anti-harassment settings and directory")]

    def _tts_catalog(self):
        from .voice import tts_provider_catalog
        return tts_provider_catalog(self.controller.context)

    def _snapshot(self, *, not_initialized_message="load the V2 profile first"):
        controller = self.controller
        if controller._terminated:
            raise TaskError("staging_host_terminated", "plugin is stopped")
        session = controller.session or controller.last_session
        runtime = controller.runtime
        if session is None or runtime is None:
            raise TaskError("staging_not_initialized", not_initialized_message)
        return session, runtime, controller.now()

    def _attach_status_capabilities(self, session, observed_at, result, action):
        if result.is_success and action in ("status", "configure", "reset_window"):
            status = result.value if action == "status" else result.value["status"]
            status["tts"] = self._tts_catalog()
            # 附件解析器与视频工具是否装好，直接随设置一起下发，理解页不用另开接口。
            from .files.parsing import parser_availability
            from .video.compressor import video_capabilities_status
            status["documents"] = parser_availability()
            status["video"] = video_capabilities_status()
            try:
                from companion_v2.conversation.web_understanding import WebUnderstandingSettings
                status["web"] = WebUnderstandingSettings(
                    session.application.configuration).read(session.profile.target, observed_at)
            except Exception:
                status["web"] = {}
            try:
                from .private_semantic_debounce import semantic_debounce_status
                status["private_debounce_semantic_status"] = semantic_debounce_status(
                    getattr(self.controller, "config", None),
                    data_root=getattr(self.controller, "data_root", None),
                )
            except Exception:
                status["private_debounce_semantic_status"] = {
                    "onnx": {"ready": False, "reason": "unavailable"},
                    "laya": {"ready": False, "mode": "", "model": "", "reason": "unavailable"},
                }
            try:
                from .core_reply_cadence import passive_cadence_status
                status["passive_cadence_status"] = passive_cadence_status(
                    data_root=getattr(self.controller, "data_root", None),
                    router=getattr(session.application, "router", None),
                )
            except Exception:
                status["passive_cadence_status"] = {
                    "laya": {"ready": False, "mode": "", "model": "", "reason": "unavailable"},
                    "llm": {"ready": False, "task_kind": "", "task_label": ""},
                }
        return result

    @staticmethod
    def _layer_query(query, *, allow_layer):
        keys = set(query.keys()) if query else set()
        if not allow_layer:
            if keys:
                raise TaskError("reply_request_invalid", "reply routes do not accept target overrides")
            return ConfigLayer.ROLE, False
        if keys - {"layer"}:
            raise TaskError("reply_request_invalid", "reply routes do not accept target overrides")
        if "layer" not in keys:
            return ConfigLayer.ROLE, False
        getlist = getattr(query, "getlist", None)
        if callable(getlist):
            values = getlist("layer")
            if len(values) != 1:
                raise TaskError("reply_request_invalid", "select role defaults or this conversation window")
            raw_layer = values[0]
        else:
            raw_layer = query.get("layer")
        if raw_layer not in ("role", "window"):
            raise TaskError("reply_request_invalid", "select role defaults or this conversation window")
        return ConfigLayer(raw_layer), True

    async def _run(self, action):
        from .web_api import outcome_response
        try:
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            allow_layer = action in ("status", "preview", "configure", "reset_window")
            layer, query_explicit = self._layer_query(request.query, allow_layer=allow_layer)
            data = None
            if action not in ("status", "expression"):
                raw = await request.body()
                if len(raw) > (16384 if action == "reset_window" else 300000):
                    raise ValueError("reply request is too large")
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
                else:
                    expected, optional = {"operation_key", "edit_token", "changes"}, set()
                if (type(data) is not dict or not expected <= set(data)
                        or set(data) - expected - optional):
                    raise ValueError("unexpected or missing reply fields")
                if "layer" in data:
                    raw_body_layer = data.pop("layer")
                    if raw_body_layer not in ("role", "window"):
                        raise TaskError("reply_request_invalid", "select role defaults or this conversation window")
                    body_layer = ConfigLayer(raw_body_layer)
                    if query_explicit and body_layer is not layer:
                        raise TaskError("reply_request_invalid", "conflicting configuration layer selection")
                    layer = body_layer

            def execute(session, runtime, observed_at):
                operator = dashboard_operator(runtime, username, at=observed_at)
                manager = ReplyManagement(session.application, session.profile.target, layer=layer)
                if action == "status":
                    result = manager.status(operator)
                elif action == "preview":
                    result = manager.preview(operator, data["settings"], data["text"], data.get("image_count", 0))
                elif action == "expression":
                    result = manager.expression_status(operator)
                elif action == "expression_configure":
                    result = manager.expression_configure(operator, data)
                elif action == "reset_window":
                    result = manager.reset_window_overrides(operator, data)
                else:
                    result = manager.configure(operator, data)
                return self._attach_status_capabilities(session, observed_at, result, action)

            if action in ("status", "expression", "preview"):
                async with self.controller._control_lock:
                    session, runtime, observed_at = self._snapshot()
                return outcome_response(await asyncio.to_thread(execute, session, runtime, observed_at))
            async with self.controller._control_lock:
                session, runtime, observed_at = self._snapshot()
                return outcome_response(await asyncio.to_thread(execute, session, runtime, observed_at))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("reply_storage_unavailable", "the reply store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("reply_request_invalid", "invalid UTF-8 reply settings request"))

    async def status(self):
        return await self._run("status")

    async def preview(self):
        return await self._run("preview")

    async def configure(self):
        result = await self._run("configure")
        from .perception_summary_cache import invalidate_perception_cache
        invalidate_perception_cache(self.controller, "model", "native_perception")
        return result

    async def reset_window(self):
        result = await self._run("reset_window")
        from .perception_summary_cache import invalidate_perception_cache
        invalidate_perception_cache(self.controller, "model", "native_perception")
        return result

    async def expression(self):
        return await self._run("expression")

    async def expression_configure(self):
        return await self._run("expression_configure")

    async def _style(self, arguments, method):
        from .web_api import outcome_response
        try:
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            controller = self.controller
            read_only = method in READ_ONLY_STYLE_METHODS
            async with (controller._lifecycle_lock if read_only else nullcontext()):
                async with controller._control_lock:
                    session, runtime, observed_at = self._snapshot(
                        not_initialized_message="load an initialized V2 profile first")
                    if not read_only:
                        def execute_mutation():
                            operator = dashboard_operator(runtime, username, at=observed_at)
                            manager = ExpressionStyleManagement(session.application)
                            return getattr(manager, method)(
                                operator=operator, context=session.profile.target, **arguments)

                        if method == "learn":
                            manager = ExpressionStyleManagement(session.application)

                            def prepare_learn():
                                operator = dashboard_operator(runtime, username, at=observed_at)
                                return manager.prepare_learn(
                                    operator=operator, context=session.profile.target, **arguments)

                            prepared = await run_sqlite_work_shielded(prepare_learn)
                            if prepared.failure is not None:
                                return outcome_response(prepared)
                            payload = prepared.unwrap()
                            if payload["launch"] is None:
                                return outcome_response(Outcome.success(payload["result"]))
                            result = session.application.expression_style.launch_prepared(*payload["launch"])
                            return outcome_response(Outcome.success(result))
                        return outcome_response(await run_sqlite_work_shielded(execute_mutation))

                def execute_read():
                    operator = dashboard_operator(runtime, username, at=observed_at)
                    manager = ExpressionStyleManagement(session.application)
                    return getattr(manager, method)(
                        operator=operator, context=session.profile.target, **arguments)

                return outcome_response(await run_sqlite_work_shielded(execute_read))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("reply_storage_unavailable", "the reply store is not available"))

    async def style(self):
        from .web_api import outcome_response
        query = request.query
        if set(query.keys()) - {"state", "dimension", "kind", "limit", "after_id"} or any(
                len(query.getlist(key)) != 1 for key in query.keys()):
            return outcome_response(Outcome.failed("expression_query_invalid", "unknown or repeated query fields"))
        try:
            limit = int(query.get("limit", "20"))
        except (TypeError, ValueError):
            return outcome_response(Outcome.failed("expression_query_invalid", "invalid page size"))
        return await self._style(dict(state=query.get("state") or "pending",
            dimension=query.get("dimension") or None, kind=query.get("kind") or None,
            limit=limit, after_id=query.get("after_id") or None), "list")

    async def style_command(self):
        from .web_api import outcome_response
        try:
            raw = await request.body()
            if len(raw) > 100000:
                raise ValueError("command too large")
            def unique(pairs):
                values = {}
                for key, value in pairs:
                    if key in values:
                        raise ValueError("duplicate field")
                    values[key] = value
                return values
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
            fields = {"signal_id", "action", "view_token", "operation_key"}
            if type(data) is not dict or set(data) != fields:
                raise ValueError("unexpected style decision fields")
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("expression_command_invalid", "invalid UTF-8 style decision"))
        return await self._style(data, "command")

    async def style_command_batch(self):
        return await self._sample_action({"items", "operation_key"}, "batch_command", max_bytes=300000)

    async def style_prereview_audit(self):
        from .web_api import outcome_response
        query = request.query
        try:
            if set(query.keys()) - {"days"} or any(len(query.getlist(key)) != 1 for key in query.keys()):
                raise ValueError
            return await self._style({"days": int(query.get("days", "7"))}, "list_prereview_audit")
        except (ValueError, TypeError):
            return outcome_response(Outcome.failed("expression_query_invalid", "invalid prereview audit query"))

    async def style_prereview_rollback(self):
        from .web_api import outcome_response
        try:
            raw = await request.body()
            if len(raw) > 65536 or request.query:
                raise ValueError
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=self._unique_json_pairs,
                              parse_constant=self._reject_nonfinite_json)
            if type(data) is not dict or not {"operation_key"} <= set(data) or set(data) - {"operation_key", "audit_ids"}:
                raise ValueError
            return await self._style(data, "rollback_prereview_audit")
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("expression_command_invalid", "invalid prereview rollback action"))

    async def style_cleanup(self):
        return await self._sample_action({"operation_key"}, "cleanup_unreadable")

    async def style_dedupe(self):
        from .web_api import outcome_response
        try:
            raw = await request.body()
            if len(raw) > 8192 or request.query:
                raise ValueError
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=self._unique_json_pairs,
                              parse_constant=self._reject_nonfinite_json)
            if type(data) is not dict or type(data.get("dry_run")) is not bool:
                raise ValueError
            keys = set(data)
            if data["dry_run"]:
                if keys != {"dry_run"}:
                    raise ValueError
                return await self._style({}, "preview_dedupe")
            if keys != {"dry_run", "operation_key"}:
                raise ValueError
            return await self._style(data, "dedupe_rules")
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("expression_command_invalid", "invalid expression dedupe action"))

    async def style_samples(self):
        from .web_api import outcome_response
        query = request.query
        try:
            if set(query.keys()) - {"state", "limit", "after_id"} or any(
                    len(query.getlist(key)) != 1 for key in query.keys()):
                raise ValueError
            return await self._style({"state": query.get("state") or "all",
                "limit": int(query.get("limit", "24")), "after_id": query.get("after_id") or None}, "list_samples")
        except (ValueError, TypeError):
            return outcome_response(Outcome.failed("expression_query_invalid", "invalid sample query"))

    async def _sample_action(self, fields, method, *, max_bytes=8192):
        from .web_api import outcome_response
        try:
            raw = await request.body()
            if len(raw) > max_bytes or request.query:
                raise ValueError
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=self._unique_json_pairs,
                              parse_constant=self._reject_nonfinite_json)
            if type(data) is not dict or set(data) != fields:
                raise ValueError
            return await self._style(data, method)
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("expression_command_invalid", "invalid sample action"))

    async def style_sample_command(self):
        return await self._sample_action({"handle", "action", "view_token", "operation_key"}, "sample_command")

    async def style_sample_command_batch(self):
        return await self._sample_action({"items", "operation_key"}, "sample_batch_command", max_bytes=200000)

    async def style_learn(self):
        return await self._sample_action(set(), "learn")

    async def style_revise(self):
        return await self._sample_action({"signal_id", "view_token", "operation_key", "changes"}, "revise",
                                         max_bytes=32768)

    @staticmethod
    def _unique_json_pairs(pairs):
        values = {}
        for key, value in pairs:
            if key in values:
                raise ValueError("duplicate JSON field")
            values[key] = value
        return values

    @staticmethod
    def _reject_nonfinite_json(value):
        raise ValueError("nonfinite JSON value")

    async def _expression_pack_body(self, expected_fields):
        from .web_api import outcome_response
        try:
            raw = await request.body()
            if len(raw) > 300000:
                raise ValueError("share pack is too large")
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=self._unique_json_pairs,
                              parse_constant=self._reject_nonfinite_json)
            if type(data) is not dict or set(data) != expected_fields:
                raise ValueError("unexpected share pack fields")
            package_text = data.get("package_json")
            if type(package_text) is not str or len(package_text.encode("utf-8")) > 250000:
                raise ValueError("share pack must be UTF-8 JSON under 250 KB")
            package = json.loads(package_text, object_pairs_hook=self._unique_json_pairs,
                                 parse_constant=self._reject_nonfinite_json)
            if type(package) is not dict:
                raise ValueError("share pack must be a JSON object")
            return data, package, None
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return None, None, outcome_response(Outcome.failed(
                "expression_pack_invalid", "invalid or unsupported UTF-8 expression share pack"))

    async def style_export(self):
        from .web_api import outcome_response
        try:
            raw = await request.body()
            if len(raw) > 50000:
                raise ValueError("export request too large")
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=self._unique_json_pairs,
                              parse_constant=self._reject_nonfinite_json)
            if type(data) is not dict or set(data) not in (set(), {"signal_ids"}):
                raise ValueError("unexpected export fields")
            signal_ids = data.get("signal_ids")
            return await self._style({"signal_ids": signal_ids}, "export_pack")
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("expression_export_invalid", "invalid expression export request"))

    async def style_import_preview(self):
        data, package, error = await self._expression_pack_body({"package_json"})
        if error is not None:
            return error
        return await self._style({"raw_pack": package}, "preview_import")

    async def style_import_apply(self):
        data, package, error = await self._expression_pack_body(
            {"package_json", "preview_token", "operation_key"})
        if error is not None:
            return error
        return await self._style({"raw_pack": package, "preview_token": data["preview_token"],
                                  "operation_key": data["operation_key"]}, "import_pack")

    async def recalls(self):
        from .web_api import outcome_response
        try:
            query = request.query
            if set(query.keys()) - {"limit"} or any(len(query.getlist(key)) != 1 for key in query.keys()):
                raise ValueError("unexpected recall query fields")
            limit = int(query.get("limit", "5"))
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            async with self.controller._control_lock:
                session, runtime, observed_at = self._snapshot()

            def load_recalls():
                operator = dashboard_operator(runtime, username, at=observed_at)
                return RecallManagement(session.application, session.profile.target).transcribe(operator, limit=limit)

            return outcome_response(await asyncio.to_thread(load_recalls))
        except (TaskError, ConfigurationError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("reply_storage_unavailable", "the reply store is not available"))
        except (ValueError, TypeError, KeyError):
            return outcome_response(Outcome.failed("recall_request_invalid", "invalid recall query"))



    # ---- 防骚扰：判断、处置与黑名单目录 ----

    async def _harassment_runtime(self):
        from .management_identity import authorize_dashboard_request, current_request_username

        username = current_request_username(request)
        async with self.controller._control_lock:
            controller = self.controller
            if getattr(controller, "_terminated", False):
                raise TaskError("staging_host_terminated", "plugin is stopped")
            runtime = getattr(controller, "runtime", None)
            if runtime is None:
                raise TaskError("staging_not_initialized", "load the V2 profile first")
        await authorize_dashboard_request(
            controller,
            username=username,
            allow_api_key=False,
            require_runtime=True,
        )
        return runtime

    @staticmethod
    async def _harassment_body(fields, *, optional=()):
        raw = await request.body()
        if len(raw) > 200000:
            raise ValueError("harassment request is too large")

        def unique(pairs):
            values = {}
            for key, value in pairs:
                if key in values:
                    raise ValueError("duplicate field")
                values[key] = value
            return values

        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        required = set(fields)
        allowed = required | set(optional)
        if type(data) is not dict or not (required <= set(data) <= allowed):
            raise ValueError("unexpected or missing harassment fields")
        return data

    def _harassment_snapshot(self, runtime, policy):
        settings, edit_token = policy.read_settings_with_token(runtime)
        return {"settings": settings,
                "edit_token": edit_token,
                "entries": policy.entries(runtime),
                "audit": policy.audit(runtime),
                "reasons": policy.REASONS,
                "reason_group": policy.REASON_GROUP}

    async def harassment(self):
        from .web_api import outcome_response
        from companion_v2.relationships import harassment as policy
        try:
            runtime = await self._harassment_runtime()
            snapshot = await asyncio.to_thread(self._harassment_snapshot, runtime, policy)
            return outcome_response(Outcome.success(snapshot))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("reply_storage_unavailable", "the reply store is not available"))

    async def harassment_settings(self):
        from .web_api import outcome_response
        from companion_v2.relationships import harassment as policy
        try:
            runtime = await self._harassment_runtime()
            data = await self._harassment_body({"changes"}, optional=("edit_token",))
            if type(data["changes"]) is not dict:
                raise ValueError("harassment changes must be an object")
            expected_token = data.get("edit_token")
            if expected_token is not None and type(expected_token) is not str:
                raise ValueError("harassment edit_token must be a string")

            def _save():
                policy.save_settings(runtime, data["changes"], expected_edit_token=expected_token)
                return self._harassment_snapshot(runtime, policy)

            return outcome_response(Outcome.success(await asyncio.to_thread(_save)))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("harassment_config_invalid", "防骚扰设置无效"))

    async def harassment_block(self):
        from .web_api import outcome_response
        from companion_v2.relationships import harassment as policy
        try:
            runtime = await self._harassment_runtime()
            data = await self._harassment_body({"scope", "user_id", "hours", "note"})
            scope, user_id = data["scope"], data["user_id"]
            if type(scope) is not str or not scope or type(user_id) is not str or not user_id:
                raise ValueError("block needs scope and user")
            hours = data["hours"] if type(data["hours"]) is int and 0 <= data["hours"] <= 8760 else 0
            note = data["note"] if type(data["note"]) is str else ""

            def _apply():
                policy.add_entry(runtime, scope=scope, user_id=user_id, kind="block",
                                 reasons=("manual",), evidence=note[:200], hours=hours)
                policy.record_audit(runtime, scope=scope, user_id=user_id, action="manual_block",
                                    reasons=("manual",), evidence=note[:200])
                return self._harassment_snapshot(runtime, policy)

            return outcome_response(Outcome.success(await asyncio.to_thread(_apply)))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("harassment_entry_invalid", "黑名单条目无效"))

    async def harassment_unblock(self):
        from .web_api import outcome_response
        from companion_v2.relationships import harassment as policy
        try:
            runtime = await self._harassment_runtime()
            data = await self._harassment_body({"scope", "user_id"})
            scope, user_id = data["scope"], data["user_id"]
            if type(scope) is not str or not scope or type(user_id) is not str or not user_id:
                raise ValueError("unblock needs scope and user")

            def _apply():
                policy.remove_entry(runtime, scope=scope, user_id=user_id)
                policy.record_audit(runtime, scope=scope, user_id=user_id, action="unblock",
                                    reasons=())
                return self._harassment_snapshot(runtime, policy)

            return outcome_response(Outcome.success(await asyncio.to_thread(_apply)))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("harassment_entry_invalid", "黑名单条目无效"))

    async def harassment_extend(self):
        from .web_api import outcome_response
        from companion_v2.relationships import harassment as policy
        try:
            runtime = await self._harassment_runtime()
            data = await self._harassment_body({"scope", "user_id", "hours"})
            scope, user_id, hours = data["scope"], data["user_id"], data["hours"]
            if type(scope) is not str or not scope or type(user_id) is not str or not user_id:
                raise ValueError("extend needs scope and user")
            if type(hours) is not int or not 0 <= hours <= 8760:
                raise ValueError("extend hours is invalid")

            def _apply():
                policy.extend_entry(runtime, scope=scope, user_id=user_id, hours=hours)
                policy.record_audit(runtime, scope=scope, user_id=user_id, action="extend",
                                    reasons=(), evidence=f"{hours} 小时" if hours else "永久")
                return self._harassment_snapshot(runtime, policy)

            return outcome_response(Outcome.success(await asyncio.to_thread(_apply)))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("harassment_entry_invalid", "黑名单条目无效"))

    async def harassment_false_positive(self):
        from .web_api import outcome_response
        from companion_v2.relationships import harassment as policy
        try:
            runtime = await self._harassment_runtime()
            data = await self._harassment_body({"scope", "user_id", "note"})
            scope, user_id = data["scope"], data["user_id"]
            if type(scope) is not str or not scope or type(user_id) is not str or not user_id:
                raise ValueError("false positive needs scope and user")
            note = data["note"] if type(data["note"]) is str else ""

            def _apply():
                entry = policy.entry_for(runtime, scope, user_id)
                reasons = tuple(entry.get("reasons") or ()) if entry else ()
                policy.remove_entry(runtime, scope=scope, user_id=user_id)
                policy.record_audit(runtime, scope=scope, user_id=user_id, action="false_positive",
                                    reasons=reasons, evidence=note[:200])
                return self._harassment_snapshot(runtime, policy)

            return outcome_response(Outcome.success(await asyncio.to_thread(_apply)))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("harassment_entry_invalid", "黑名单条目无效"))

    async def harassment_export(self):
        from .web_api import outcome_response
        from companion_v2.relationships import harassment as policy
        try:
            runtime = await self._harassment_runtime()
            await self._harassment_body({"scope"})

            def load_export():
                return {
                    "settings": policy.read_settings(runtime),
                    "entries": policy.entries(runtime),
                    "audit": policy.audit(runtime),
                }

            return outcome_response(Outcome.success(await asyncio.to_thread(load_export)))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("reply_storage_unavailable", "the reply store is not available"))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("harassment_export_invalid", "导出请求无效"))

    async def harassment_import(self):
        from .web_api import outcome_response
        from companion_v2.relationships import harassment as policy
        try:
            runtime = await self._harassment_runtime()
            data = await self._harassment_body({"document"})
            document = data["document"]
            if type(document) is not dict:
                raise ValueError("import document must be an object")
            settings = document.get("settings")
            entries = document.get("entries")
            if settings is not None and type(settings) is not dict:
                raise ValueError("import settings must be an object")
            if entries is not None and type(entries) is not list:
                raise ValueError("import entries must be a list")

            def _apply():
                if settings:
                    policy.save_settings(runtime, {key: settings[key] for key in settings
                                                   if key in policy.DEFAULTS})
                for item in (entries or [])[:policy.MAX_ENTRIES]:
                    if type(item) is not dict or type(item.get("scope")) is not str \
                            or type(item.get("user_id")) is not str:
                        continue
                    policy.add_entry(runtime, scope=item["scope"], user_id=item["user_id"],
                                     kind="block" if item.get("kind") != "cooldown" else "cooldown",
                                     reasons=tuple(item.get("reasons") or ()),
                                     evidence=str(item.get("evidence") or "")[:300],
                                     strike=int(item.get("strike") or 1),
                                     hours=0 if not item.get("until") else max(
                                         1, int((item["until"] - policy.now_value()) / 3600)))
                policy.record_audit(runtime, scope="(import)", user_id="(import)", action="import",
                                    reasons=(), evidence=f"{len(entries or [])} 条")
                return self._harassment_snapshot(runtime, policy)

            return outcome_response(Outcome.success(await asyncio.to_thread(_apply)))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("harassment_import_invalid", "导入文件无效"))
