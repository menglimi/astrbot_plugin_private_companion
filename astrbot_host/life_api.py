"""Authenticated Dashboard routes for private writing and role routines."""

import asyncio
from copy import deepcopy
import json
import time

from astrbot.api.web import request

from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from companion_v2.role_work.life.management import RoleLifeManagement, _LIFE_STATUS_TABLES
from companion_v2.storage.read_cache import CONFIGURATION_STORE_TABLES, RevisionReadCache
from companion_v2.storage.runtime import StorageOpenError

from .management_identity import dashboard_operator

PREFIX = "/astrbot_plugin_private_companion/life"
LIFE_STATUS_CACHE_SECONDS = 5.0


class LifeWebAPI:
    def __init__(self, controller):
        self.controller = controller
        self._status_lock = asyncio.Lock()
        self._status_cache = None

    def routes(self):
        return [(PREFIX, self.status, ["GET"], "Read private journals and role routines"),
                (PREFIX + "/command", self.command, ["POST"], "Manage private journals and role routines")]

    def _snapshot(self, username=None):
        controller = self.controller
        if controller._terminated:
            raise TaskError("staging_host_terminated", "the plugin has stopped")
        if username is None:
            username = request.username
        if type(username) is not str or not username.strip():
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        session = controller.session or controller.last_session
        runtime = controller.runtime
        if session is None or runtime is None:
            raise TaskError("staging_not_initialized", "load an initialized V2 profile first")
        return (
            session,
            runtime,
            controller.now(),
            getattr(controller.settings, "profile_id", None),
            getattr(controller, "target_id", None),
            username,
        )

    @staticmethod
    def _build_manager(session, runtime, username, observed_at):
        operator = dashboard_operator(runtime, username, at=observed_at)
        return RoleLifeManagement(session.application, session.profile.target), operator

    def manager(self, username=None):
        session, runtime, observed_at, _profile_id, _target_id, resolved_username = self._snapshot(username)
        return self._build_manager(session, runtime, resolved_username, observed_at)

    @staticmethod
    def _status_cache_epoch(runtime, session):
        """Return a targeted life+config epoch token, or None when workers/writes are active."""
        app = getattr(session, "application", None)
        target = getattr(getattr(session, "profile", None), "target", None)
        life_runtime = getattr(app, "life_runtime", None)
        if life_runtime is not None and target is not None and callable(getattr(life_runtime, "for_context", None)):
            try:
                life = life_runtime.for_context(target)
                if getattr(life, "_workers", None) or getattr(life, "results", None):
                    return None
                life_extra = (
                    getattr(life, "failure_code", None),
                    getattr(life, "next_reading_at", None),
                )
            except Exception:
                life_extra = None
        else:
            life_extra = None
        main_cache = getattr(runtime, "_read_cache", None)
        if not isinstance(main_cache, RevisionReadCache):
            return (getattr(runtime, "write_epoch", 0), life_extra)
        config_store = getattr(getattr(app, "configuration", None), "store", None)
        if config_store is None:
            config_store = getattr(runtime, "configuration_store", None) or getattr(runtime, "_configuration_store", None)
        if config_store is None or config_store is runtime:
            tok = main_cache.epoch_token(_LIFE_STATUS_TABLES | CONFIGURATION_STORE_TABLES)
            return None if tok is None else (tok, life_extra)
        cfg_cache = getattr(config_store, "_read_cache", None)
        if not isinstance(cfg_cache, RevisionReadCache):
            return (getattr(runtime, "write_epoch", 0), life_extra)
        main_tok = main_cache.epoch_token(_LIFE_STATUS_TABLES)
        cfg_tok = cfg_cache.epoch_token(CONFIGURATION_STORE_TABLES)
        if main_tok is None or cfg_tok is None:
            return None
        return (main_tok, cfg_tok, life_extra)

    async def status(self):
        from .web_api import outcome_response
        try:
            query = request.query
            if set(query.keys()) - {"before", "after_activity", "after_reading", "after_sleep", "reading_page"} or any(len(query.getlist(k)) != 1 for k in query.keys()):
                raise ValueError("invalid query")
            username = request.username
            before = query.get("before") or None
            after_activity = query.get("after_activity") or None
            after_reading = query.get("after_reading") or None
            reading_page = int(query["reading_page"]) if "reading_page" in query else None
            after_sleep = query.get("after_sleep") or None
            async with self.controller._control_lock:
                session, runtime, observed_at, profile_id, target_id, resolved_username = self._snapshot(username)

            epoch_token = self._status_cache_epoch(runtime, session)
            cache_key = (
                (
                    id(runtime),
                    getattr(runtime, "installation_id", ""),
                    epoch_token,
                    getattr(getattr(session, "application", None), "state", None),
                    profile_id,
                    target_id,
                    resolved_username,
                    before,
                    after_activity,
                    after_reading,
                    reading_page,
                    after_sleep,
                    int(observed_at.timestamp() // int(LIFE_STATUS_CACHE_SECONDS)),
                )
                if epoch_token is not None
                else None
            )
            cached = self._status_cache
            if (cache_key is not None and cached is not None
                    and cached[0] == cache_key and cached[1] > time.monotonic()):
                return outcome_response(Outcome.success(deepcopy(cached[2])))

            def load():
                manager, operator = self._build_manager(session, runtime, resolved_username, observed_at)
                return manager.status(operator, before=before, after_activity=after_activity,
                                      after_reading=after_reading, after_sleep=after_sleep, reading_page=reading_page)

            async with self._status_lock:
                cached = self._status_cache
                if (cache_key is not None and cached is not None
                        and cached[0] == cache_key and cached[1] > time.monotonic()):
                    return outcome_response(Outcome.success(deepcopy(cached[2])))
                result = await asyncio.to_thread(load)
                result["profile_id"] = profile_id
                if target_id is not None:
                    result["target_id"] = target_id
                if cache_key is not None and self._status_cache_epoch(runtime, session) == epoch_token:
                    self._status_cache = (
                        cache_key,
                        time.monotonic() + LIFE_STATUS_CACHE_SECONDS,
                        deepcopy(result),
                    )
                return outcome_response(Outcome.success(result))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("life_storage_unavailable", "the life store is not available"))
        except (ValueError, TypeError):
            return outcome_response(Outcome.failed("life_query_invalid", "invalid archive query"))

    async def command(self):
        from .web_api import outcome_response
        try:
            if request.query:
                raise ValueError("commands do not accept query fields")
            username = request.username
            raw = await request.body()
            if len(raw) > 1200000:
                raise ValueError("body too large")
            def unique(pairs):
                data = {}
                for key, value in pairs:
                    if key in data:
                        raise ValueError("duplicate field")
                    data[key] = value
                return data
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
            common = {"action", "operation_key", "view_token", "expected_revision"}
            fields = {
                "configure": {"changes", "edit_token"}, "add_text": {"title", "text"}, "sleep": {"minutes"},
                "read": {"activity_id"}, "wake": {"activity_id"}, "cancel": {"activity_id"}, "withdraw": {"activity_id"},
                "remove": {"activity_id"},
                "diary": {"local_date", "retry_of"}, "dream": {"activity_id", "retry_of"},
                "backfill": {"local_date", "retry_of"},
                "retry": {"local_date", "retry_of", "kind", "activity_id"},
                "abandon_unknown_trigger": {"operation_id", "kind", "local_date", "timezone"},
                "edit": {"kind", "local_date", "body", "afterglow", "timezone"},
                "delete": {"kind", "local_date", "timezone"},
                "restore": {"kind", "local_date", "body", "afterglow", "recall", "timezone"},
                "derive": {"kind", "local_date", "timezone"},
                "realign_journal_dependencies": {"kind", "local_date", "timezone", "dependency_token"},
            }
            if type(data) is not dict or data.get("action") not in fields or set(data) - common - fields[data["action"]]:
                raise ValueError("unknown command fields")
            async with self.controller._control_lock:
                session, runtime, observed_at, _profile_id, _target_id, resolved_username = self._snapshot(username)

            def prepare():
                manager, operator = self._build_manager(session, runtime, resolved_username, observed_at)
                manager.authorize(operator)
                return manager, operator

            manager, operator = await asyncio.to_thread(prepare)
            # Model work uses its own task lifecycle; leave stop/withdraw routes responsive.
            try:
                result = await manager.command(operator, data)
                response = outcome_response(result)
                if result.failure and result.failure.code == "journal_context_mismatch":
                    field = (result.failure.details or {}).get("field")
                    if field:
                        # Older dashboard bridges forward only the message string.
                        response["message"] = "journal_context_mismatch_" + field
                return response
            finally:
                self._status_cache = None
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("life_storage_unavailable", "the life store is not available"))
        except (ValueError, TypeError, RecursionError):
            return outcome_response(Outcome.failed("life_command_invalid", "invalid UTF-8 life command"))
