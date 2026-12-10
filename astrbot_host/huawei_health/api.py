"""Dashboard bridge for the bundled Huawei Health account binding."""

from __future__ import annotations

import asyncio
import json
import logging

from astrbot.api.web import request

from companion_v2.execution.models import TaskError, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.identity_policy.object_access import ObjectAccessPolicy

from ..management_identity import dashboard_operator
from ..perception_summary_cache import cache_get, cache_set, invalidate_perception_cache
from .service import ensure_huawei_health_service
from .vendor.hw_auth import HuaweiAuthError


PREFIX = "/astrbot_plugin_private_companion/huawei-health"
logger = logging.getLogger(__name__)


class HuaweiHealthWebAPI:
    def __init__(self, controller):
        self.controller = controller

    def routes(self):
        return [
            (PREFIX + "/status", self.status, ["GET"], "Huawei Health binding status"),
            (PREFIX + "/cookie/import", self.import_cookie, ["POST"], "Import Huawei Health cookies"),
            (PREFIX + "/cookie/clear", self.clear_cookie, ["POST"], "Clear Huawei Health cookies"),
            (PREFIX + "/credentials", self.save_credentials, ["POST"], "Save Huawei account credentials"),
            (PREFIX + "/credentials/clear", self.clear_credentials, ["POST"], "Clear Huawei credentials"),
            (PREFIX + "/login/start", self.start_login, ["POST"], "Start Huawei web login"),
            (PREFIX + "/login/status", self.login_status, ["GET"], "Read Huawei login state"),
            (PREFIX + "/login/sms", self.submit_sms, ["POST"], "Submit Huawei SMS code"),
            (PREFIX + "/login/trust", self.submit_trust, ["POST"], "Submit Huawei trust choice"),
            (PREFIX + "/login/cancel", self.cancel_login, ["POST"], "Cancel Huawei login"),
            (PREFIX + "/refresh", self.refresh, ["POST"], "Refresh Huawei health summary"),
        ]

    @staticmethod
    def _authorize(runtime, username, at):
        operator = dashboard_operator(runtime, username, at=at)
        require(ObjectAccessPolicy(runtime).feature_access(
            operator,
            scope=ScopeRef(runtime.installation_id, "companion", ScopeKind.SYSTEM, "page.management"),
            action="memory.manage", observed_at=at,
        ))

    async def _service(self):
        controller = self.controller
        if controller._terminated:
            raise TaskError("staging_host_terminated", "plugin is stopped")
        username = request.username
        if type(username) is not str or not username.strip() or username.startswith("api_key:"):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        runtime = controller.runtime
        if runtime is None:
            raise TaskError("staging_not_initialized", "load the V2 profile first")
        await asyncio.to_thread(self._authorize, runtime, username, controller.now())
        if controller._terminated or controller.runtime is not runtime:
            raise TaskError("staging_host_terminated", "plugin changed while resolving dashboard access")
        return await ensure_huawei_health_service(controller, logger=logger)

    @staticmethod
    def _selected_scope(body):
        target_id = body.pop("target_id", None)
        role_id = body.pop("role_id", None)
        if target_id is not None and (type(target_id) is not str or not target_id.strip()):
            raise ValueError("target_id is invalid")
        if role_id is not None and (type(role_id) is not str or not role_id.strip()):
            raise ValueError("role_id is invalid")
        return (target_id.strip() if isinstance(target_id, str) else "",
                role_id.strip() if isinstance(role_id, str) else "")

    @staticmethod
    async def _json_body(limit=64 * 1024):
        raw = await request.body()
        if request.query or len(raw) > limit:
            raise ValueError("bounded JSON body required")

        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate JSON field")
                result[key] = value
            return result

        value = json.loads(raw, object_pairs_hook=unique,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite value")))
        if type(value) is not dict:
            raise ValueError("JSON object required")
        return value

    @staticmethod
    def _ok(data):
        return Outcome.success(data)

    @staticmethod
    def _failure(error):
        from ..web_api import outcome_response
        normalized = error if isinstance(error, TaskError) else TaskError(
            "huawei_health_request_invalid", str(error) or "Huawei Health request failed")
        return outcome_response(Outcome.failed(normalized.code, str(normalized)))

    @staticmethod
    def _read_mobile_snapshots_summary(controller) -> dict:
        import sqlite3
        from pathlib import Path
        empty = {
            "available": False,
            "sources": [],
            "total_days": 0,
            "latest_date": "",
            "latest_source": "",
            "latest_captured_at": 0,
        }
        runtime = getattr(controller, "runtime", None)
        root = getattr(runtime, "data_root", None) or getattr(controller, "data_root", None)
        if root is None:
            return empty
        db_path = Path(root) / "unified_health.db"
        if not db_path.is_file():
            return empty
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
            conn.row_factory = sqlite3.Row
            try:
                rows = conn.execute(
                    """
                    SELECT source, COUNT(*) AS day_count, MAX(date) AS max_date, MAX(captured_at) AS max_cap
                    FROM health_daily
                    GROUP BY source
                    ORDER BY max_cap DESC
                    """
                ).fetchall()
            finally:
                conn.close()
        except Exception:
            return empty
        if not rows:
            return empty
        sources = [
            {
                "source": str(row["source"] or ""),
                "days": int(row["day_count"] or 0),
                "latest_date": str(row["max_date"] or ""),
                "captured_at": float(row["max_cap"] or 0),
            }
            for row in rows
            if str(row["source"] or "").strip()
        ]
        if not sources:
            return empty
        top = sources[0]
        return {
            "available": True,
            "sources": sources,
            "total_days": sum(item["days"] for item in sources),
            "latest_date": top["latest_date"],
            "latest_source": top["source"],
            "latest_captured_at": top["captured_at"],
        }

    @classmethod
    async def read_cached_status(cls, controller, *, bypass_cache: bool = False):
        import asyncio
        from pathlib import Path
        from .service import _SERVICES, get_huawei_health_service
        if not bypass_cache:
            hit, cached = cache_get(controller, "huawei_health", "status")
            if hit:
                return cached
        runtime = getattr(controller, "runtime", None)
        root = getattr(runtime, "data_root", None) or getattr(controller, "data_root", None)
        if root is not None:
            data_dir = Path(root) / "huawei_health"
            if str(data_dir) not in _SERVICES and not data_dir.exists():
                unconfigured = {
                    "bound": False,
                    "cookie": {"exists": False, "count": 0, "mtime": ""},
                    "token": {"cached": False, "left": 0, "obtained_at": ""},
                    "credentials": {"state": "absent"},
                    "login": {"state": "IDLE"},
                    "browser": {"path": "", "found": False},
                    "latest": None,
                    "data_dir": str(data_dir),
                    "mobile_snapshots": cls._read_mobile_snapshots_summary(controller),
                }
                cache_set(controller, "huawei_health", "status", unconfigured)
                return unconfigured
        service = await asyncio.to_thread(get_huawei_health_service, controller, logger=logger)
        await service.initialize()
        data = dict(await service.status())
        data["mobile_snapshots"] = cls._read_mobile_snapshots_summary(controller)
        cache_set(controller, "huawei_health", "status", data)
        return data

    async def status(self):
        from ..web_api import outcome_response
        try:
            service = await self._service()
            hit, cached = cache_get(self.controller, "huawei_health", "status")
            if hit:
                return outcome_response(self._ok(cached))
            data = dict(await service.status())
            data["mobile_snapshots"] = self._read_mobile_snapshots_summary(self.controller)
            cache_set(self.controller, "huawei_health", "status", data)
            return outcome_response(self._ok(data))
        except (TaskError, ValueError, RuntimeError) as error:
            return self._failure(error)
        except Exception as error:
            logger.exception("[HuaweiHealth] 状态读取失败 error_type=%s error=%s", type(error).__name__, error)
            return self._failure(TaskError("huawei_health_status_failed", "运动健康状态暂不可读"))

    async def import_cookie(self):
        from ..web_api import outcome_response
        try:
            body = await self._json_body()
            target_id, role_id = self._selected_scope(body)
            if set(body) - {"json", "fields"}:
                raise ValueError("invalid cookie import request")
            text = body.get("json") if isinstance(body.get("json"), str) else ""
            fields = body.get("fields") if isinstance(body.get("fields"), dict) else {}
            if not text.strip() and not any(str(value or "").strip() for value in fields.values()):
                raise ValueError("cookie 内容为空")
            service = await self._service()
            count = await service.import_cookie(text, fields)
            invalidate_perception_cache(self.controller, "huawei_health")
            return outcome_response(self._ok({"imported": count, "status": await service.status()}))
        except HuaweiAuthError as error:
            # Keep the specific reason (missing CASTGC/sid, mixed formats, bad
            # JSON) instead of collapsing every import failure into one generic
            # "check the format" message.
            return self._failure(TaskError("huawei_health_cookie_invalid", str(error)))
        except (TaskError, ValueError, RuntimeError, OSError) as error:
            return self._failure(error)
        except Exception:
            return self._failure(TaskError("huawei_health_cookie_failed", "Cookie 导入失败，请核对格式"))

    async def clear_cookie(self):
        from ..web_api import outcome_response
        try:
            service = await self._service()
            await service.clear_cookie()
            invalidate_perception_cache(self.controller, "huawei_health")
            return outcome_response(self._ok({"cleared": True, "status": await service.status()}))
        except (TaskError, ValueError, RuntimeError, OSError) as error:
            return self._failure(error)
        except Exception:
            return self._failure(TaskError("huawei_health_cookie_failed", "Cookie 清除失败"))

    async def save_credentials(self):
        from ..web_api import outcome_response
        try:
            body = await self._json_body()
            target_id, role_id = self._selected_scope(body)
            if set(body) != {"account", "password"}:
                raise ValueError("invalid credential request")
            service = await self._service()
            saved = await service.save_credentials(body.get("account"), body.get("password"))
            invalidate_perception_cache(self.controller, "huawei_health")
            return outcome_response(self._ok({"saved": saved, "status": await service.status()}))
        except (TaskError, ValueError, RuntimeError, OSError) as error:
            return self._failure(error)
        except Exception as error:
            logger.warning("[HuaweiHealth] 账号密码保存失败 error_type=%s", type(error).__name__)
            return self._failure(TaskError("huawei_health_credentials_failed", "账号密码保存失败"))

    async def clear_credentials(self):
        from ..web_api import outcome_response
        try:
            service = await self._service()
            cleared = await service.clear_credentials()
            invalidate_perception_cache(self.controller, "huawei_health")
            return outcome_response(self._ok({"cleared": cleared, "status": await service.status()}))
        except (TaskError, ValueError, RuntimeError, OSError) as error:
            return self._failure(error)
        except Exception:
            return self._failure(TaskError("huawei_health_credentials_failed", "账号密码清除失败"))

    async def start_login(self):
        from ..web_api import outcome_response
        try:
            body = await self._json_body()
            target_id, role_id = self._selected_scope(body)
            if set(body) - {"auto_trust", "prefer_auto", "visible_fallback"}:
                raise ValueError("invalid login request")
            service = await self._service()
            result = await service.start_login(
                auto_trust=body.get("auto_trust", True) is True,
                prefer_auto=body.get("prefer_auto", False) is True,
                visible_fallback=body.get("visible_fallback", False) is True,
            )
            return outcome_response(self._ok(result))
        except (TaskError, ValueError, RuntimeError, OSError) as error:
            return self._failure(error)
        except Exception as error:
            logger.warning("[HuaweiHealth] 登录启动失败 error_type=%s", type(error).__name__)
            return self._failure(TaskError("huawei_health_login_failed", "华为账号登录无法启动"))

    async def login_status(self):
        from ..web_api import outcome_response
        try:
            service = await self._service()
            return outcome_response(self._ok(await service.login_status()))
        except (TaskError, ValueError, RuntimeError) as error:
            return self._failure(error)
        except Exception:
            return self._failure(TaskError("huawei_health_login_failed", "登录状态暂不可读"))

    async def submit_sms(self):
        from ..web_api import outcome_response
        try:
            body = await self._json_body()
            if set(body) != {"code"} or type(body.get("code")) is not str:
                raise ValueError("invalid SMS code request")
            service = await self._service()
            return outcome_response(self._ok(await service.submit_sms(body["code"])))
        except (TaskError, ValueError, RuntimeError, OSError) as error:
            return self._failure(error)
        except Exception:
            return self._failure(TaskError("huawei_health_login_failed", "验证码提交失败"))

    async def submit_trust(self):
        from ..web_api import outcome_response
        try:
            body = await self._json_body()
            if set(body) != {"choice"} or body.get("choice") not in ("true", "false", "later"):
                raise ValueError("invalid trust choice")
            service = await self._service()
            return outcome_response(self._ok(await service.submit_trust(body["choice"])))
        except (TaskError, ValueError, RuntimeError, OSError) as error:
            return self._failure(error)
        except Exception:
            return self._failure(TaskError("huawei_health_login_failed", "信任选择提交失败"))

    async def cancel_login(self):
        from ..web_api import outcome_response
        try:
            service = await self._service()
            return outcome_response(self._ok(await service.cancel_login()))
        except (TaskError, ValueError, RuntimeError, OSError) as error:
            return self._failure(error)
        except Exception:
            return self._failure(TaskError("huawei_health_login_failed", "取消登录失败"))

    async def refresh(self):
        from ..web_api import outcome_response
        try:
            service = await self._service()
            latest = await service.refresh_summary(force=True)
            invalidate_perception_cache(self.controller, "huawei_health")
            return outcome_response(self._ok({"latest": latest, "status": await service.status()}))
        except (TaskError, ValueError, RuntimeError, OSError) as error:
            return self._failure(error)
        except Exception:
            return self._failure(TaskError("huawei_health_fetch_failed", "华为健康取数失败"))


__all__ = ["HuaweiHealthWebAPI", "PREFIX"]
