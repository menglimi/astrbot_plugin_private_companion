"""Authenticated page directory; the host supplies every target and API path."""

import asyncio
import base64
from collections import OrderedDict
import inspect
import json
import math
import os
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, quote, urlsplit
from uuid import uuid4

from astrbot.api import logger
from astrbot.api.web import json_response, request
from companion_v2.adapters.astrbot.memory_owner import resolve_session_memory_companion_status
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.storage.runtime import StorageOpenError

from .management_identity import dashboard_operator
from .browser_preferences import (
    BROWSER_PREFERENCE_KEYS,
    BROWSER_PREFERENCE_MAX_AGE,
    MAX_BROWSER_PREFERENCES_BYTES,
    browser_preference_cookie_name,
    encode_browser_preferences,
    read_browser_preferences,
    valid_browser_preference,
)
from .display_names import display_names
from .group_remarks import GroupRemarks
from .identity_derivation import resolve_role_profile_name, role_display_name
from .optional_modules import CottageModules
from .proactive_vitality_api import ProactiveVitalityAPI
from .search_catalog import build_search_catalog
from .settings import HostControlError


PREFIX = "/astrbot_plugin_private_companion"
DISPLAY_PREFERENCES_FILE = "dashboard_display_preferences.json"
DISPLAY_PREFERENCES_KEYS = frozenset(("appearance", "followLight", "largeText"))
OPTIONAL_DISPLAY_PREFERENCES_KEYS = frozenset(
    ("liteRoom3D", "simplePrivate", "simplePrivateShowGroup", "railHidden", "railOrder"))
# 可选键里布尔与布局两类，校验方式不同：布尔必须严格为 bool，布局是结构化的。
BOOLEAN_DISPLAY_PREFERENCES_KEYS = frozenset(("liteRoom3D", "simplePrivate", "simplePrivateShowGroup"))
# 左栏导航的分组 id 与项 id 白名单。项 id 与前端 shell.js 的 RAIL_GROUPS 一致；
# 这里只校验形状不校验具体取值，新增导航项时不必同步改后端。
RAIL_GROUP_IDS = frozenset(("topic", "capability", "settings"))
RAIL_ITEM_ID = re.compile(r"[a-z][a-z0-9-]{0,31}")
MAX_RAIL_ITEMS = 64
HINT_PREFERENCE_KEYS = frozenset(("memoryCompanion",))
DISPLAY_APPEARANCE_VALUES = {
    "theme": frozenset(("courtyard", "dawn", "dusk", "night", "walnut", "contrast")),
    "density": frozenset(("compact", "standard", "roomy")),
    "radius": frozenset(("sharp", "standard", "round")),
    "typeScale": frozenset(("s", "m", "l", "xl")),
    "motion": frozenset(("full", "low", "off")),
}
MAX_DISPLAY_PREFERENCES_BYTES = 8192
MAX_HINT_PREFERENCES_BYTES = 2048
MAX_ROOM_LAYOUT_BYTES = 65536
MAX_ANIMATION_DOCUMENT_BYTES = 96 * 1024 * 1024
MAX_YSM_BUILD_BODY_BYTES = 44 * 1024 * 1024
MAX_ANIMATION_EXPORT_ITEMS = 8
MAX_ANIMATION_EXPORT_TOTAL_BYTES = 128 * 1024 * 1024
ANIMATION_EXPORT_TTL_SECONDS = 120.0
ROOM_STYLE_IDS = frozenset(("classic", "cabin", "coastal", "french", "loft", "washitsu"))
ROOM_ITEM_FIELDS = frozenset(("x", "y", "z", "rotation", "style", "model", "surface", "stored"))
ROOM_ITEM_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}")


def _decode_json_bytes(raw: bytes):
    return json.loads(raw.decode("utf-8"))


def _valid_room_layout(layout):
    if (type(layout) is not dict or set(layout) != {"version", "houseStyle", "items"}
            or type(layout["version"]) is not int or layout["version"] != 1
            or type(layout["houseStyle"]) is not str or layout["houseStyle"] not in ROOM_STYLE_IDS):
        return False
    items = layout["items"]
    if type(items) is not dict:
        return False
    for key, item in items.items():
        if not ROOM_ITEM_ID.fullmatch(key) or type(item) is not dict or set(item) - ROOM_ITEM_FIELDS:
            return False
        for name, value in item.items():
            if name in ("x", "y", "z", "rotation"):
                valid = type(value) in (int, float) and math.isfinite(value) and abs(value) <= 10000
            elif name == "stored":
                valid = type(value) is bool
            else:
                valid = type(value) is str and (not value or ROOM_ITEM_ID.fullmatch(value))
            if not valid:
                return False
    return True


def _valid_rail_ids(values):
    """一组导航项 id：去重、有为负数、长度受控。未知 id 放行——
    前端读取时会按内建清单过滤，后端卡具体取值只会让「加一项导航要改两处」。"""
    if type(values) is not list or len(values) > MAX_RAIL_ITEMS:
        return False
    if len(set(values)) != len(values):
        return False
    return all(type(item) is str and RAIL_ITEM_ID.fullmatch(item) for item in values)


def _valid_rail_order(value):
    """组内顺序覆盖：{组 id: [项 id, ...]}，未出现的组走内建顺序。"""
    if type(value) is not dict or set(value) - RAIL_GROUP_IDS:
        return False
    return all(_valid_rail_ids(items) for items in value.values())


def _valid_display_preferences(value):
    if (type(value) is not dict
            or not DISPLAY_PREFERENCES_KEYS.issubset(value)
            or set(value) - DISPLAY_PREFERENCES_KEYS - OPTIONAL_DISPLAY_PREFERENCES_KEYS):
        return False
    appearance = value["appearance"]
    if type(appearance) is not dict or set(appearance) != set(DISPLAY_APPEARANCE_VALUES):
        return False
    for name, options in DISPLAY_APPEARANCE_VALUES.items():
        if type(appearance[name]) is not str or appearance[name] not in options:
            return False
    if any(type(value[key]) is not bool for key in BOOLEAN_DISPLAY_PREFERENCES_KEYS if key in value):
        return False
    if "railHidden" in value and not _valid_rail_ids(value["railHidden"]):
        return False
    if "railOrder" in value and not _valid_rail_order(value["railOrder"]):
        return False
    return type(value["followLight"]) is bool and type(value["largeText"]) is bool


def _valid_hint_preferences(value):
    if type(value) is not dict:
        return False
    return all(
        type(key) is str and key in HINT_PREFERENCE_KEYS and type(flag) is bool
        for key, flag in value.items()
    )


def read_user_hint_preferences(data_root, username: str) -> dict[str, bool]:
    """Read persisted per-Dashboard-user dismissed hint flags (read-only)."""
    defaults = {key: False for key in HINT_PREFERENCE_KEYS}
    if data_root is None or type(username) is not str or not username.strip():
        return defaults
    path = Path(data_root) / DISPLAY_PREFERENCES_FILE
    try:
        raw = path.read_bytes()
    except OSError:
        return defaults
    if raw.startswith(b"\xef\xbb\xbf") or len(raw) > MAX_DISPLAY_PREFERENCES_BYTES * 16:
        return defaults
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        return defaults
    if type(document) is not dict or document.get("version") != 1:
        return defaults
    hints = document.get("hints")
    if type(hints) is not dict:
        return defaults
    row = hints.get(username.strip())
    if not _valid_hint_preferences(row):
        return defaults
    return {key: bool(row.get(key, False)) for key in HINT_PREFERENCE_KEYS}


def _attach_expression_groups(runtime, settings, targets):
    """Expose shared group sessions under their own role's wildcard route."""
    templates = {target["target_id"]: target for target in targets
                 if target.get("scope_kind") == "group" and target.get("group_id") == "*"}
    if not templates:
        return
    from companion_v2.adapters.astrbot.native import route_id
    from companion_v2.expression.style_service import group_learning_contexts

    roles = {}
    for template_id, template in templates.items():
        for role in template["roles"]:
            role["expression_groups"] = []
            roles[template_id, role["role_id"]] = role

    seen = set()
    for context in group_learning_contexts(runtime):
        scope = context.scope
        group_id = scope.native_scope_id
        # This page reads shared group sessions. A member's private session
        # cannot stand in for the group's shared conversation.
        if (scope.installation_id != runtime.installation_id or scope.session_id != group_id
                or group_id in {"*", ".", ".."}):
            continue
        try:
            route_id(group_id)
        except ValueError:
            continue
        selected = settings.group_target(scope.platform, scope.account_id, group_id)
        if selected is None or selected.bot_id != scope.bot_id or selected.route_key in seen:
            continue
        seen.add(selected.route_key)
        template = settings.template_for(selected)
        if template is None or template.target_id not in templates:
            continue
        role = roles.get((template.target_id, context.role_binding.role.subject_id))
        if role is None or not role.get("reply_api"):
            continue
        prefix = role["reply_api"].removesuffix("/reply")
        role["expression_groups"].append({
            "target_id": selected.target_id, "group_id": group_id,
            "reply_api": f"{prefix}/groups/{quote(group_id, safe='')}/reply",
        })


class PageWebAPI:
    def __init__(self, controller):
        self.controller = controller
        self._display_preferences_lock = asyncio.Lock()
        self._animation_lock = asyncio.Lock()
        self._ysm_builder = asyncio.Semaphore(1)
        self._animation_exports = OrderedDict()
        self._animation_export_meta = {}
        self._max_animation_export_items = MAX_ANIMATION_EXPORT_ITEMS
        self._max_animation_export_bytes = MAX_ANIMATION_EXPORT_TOTAL_BYTES
        self._animation_export_ttl = ANIMATION_EXPORT_TTL_SECONDS
        self._modules = CottageModules()

    def routes(self):
        return [(PREFIX + "/page/targets", self.targets, ["GET"], "Read authorized Companion page targets"),
                (PREFIX + "/page/workspace-entry", self.workspace_entry, ["GET"],
                 "Refresh the authenticated Companion workspace asset entry"),
                (PREFIX + "/page/ownership", self.ownership, ["GET"],
                 "Read which plugin currently provides model-facing memory"),
                (PREFIX + "/page/memory-companion", self.memory_companion, ["GET"],
                 "Read whether the recommended MemoryCompanion plugin is installed and active"),
                (PREFIX + "/page/extension-cards", self.extension_cards, ["GET"],
                 "Read registered optional UI extension cards"),
                (PREFIX + "/page/world-globe", self.world_globe, ["GET"],
                 "Read sanitized read-only telemetry for the Cottage 3D world globe"),
                (PREFIX + "/page/proactive-vitality", self.proactive_vitality, ["GET"],
                 "Read proactive budget reservoir, cooldown, afterglow and vitality telemetry"),
                (PREFIX + "/page/display-preferences", self.display_preferences, ["GET"],
                 "Read this Dashboard account's Companion display preferences"),
                (PREFIX + "/page/display-preferences", self.save_display_preferences, ["POST"],
                 "Save this Dashboard account's Companion display preferences"),
                (PREFIX + "/page/hint-preferences", self.hint_preferences, ["GET"],
                 "Read this Dashboard account's dismissed hint preferences"),
                (PREFIX + "/page/hint-preferences", self.save_hint_preferences, ["POST"],
                 "Save this Dashboard account's dismissed hint preferences"),
                (PREFIX + "/page/browser-preferences", self.browser_preferences, ["GET"],
                 "Read this browser's Companion role and card preferences"),
                (PREFIX + "/page/browser-preferences", self.save_browser_preferences, ["POST"],
                 "Save Companion role and card preferences in this browser's cookies"),
                 (PREFIX + "/page/room-layout", self.room_layout, ["GET"],
                  "Read this Dashboard user's saved room layout"),
                 (PREFIX + "/page/room-layout", self.save_room_layout, ["POST"],
                  "Save this Dashboard user's room layout"),
                (PREFIX + "/page/optional-modules", self.optional_modules, ["GET", "POST"],
                 "Check, install or remove Cottage modules for this Dashboard user"),
                (PREFIX + "/page/optional-modules/content", self.optional_modules, ["GET"],
                 "Load a locally installed Cottage module"),
                (PREFIX + "/page/room-animation", self.room_animation, ["GET"],
                 "Read a Cottage animation library document"),
                (PREFIX + "/page/room-animation", self.save_room_animation, ["POST"],
                 "Save a versioned Cottage animation library document"),
                (PREFIX + "/page/room-animation/ysm", self.build_room_ysm, ["POST"],
                 "Build and validate a YSM resident from a three-view reference"),
                (PREFIX + "/page/room-animation/export", self.stage_room_animation, ["POST"],
                 "Prepare a temporary animation export for Dashboard download"),
                (PREFIX + "/page/room-animation/export", self.download_room_animation, ["GET"],
                 "Download a Cottage animation export"),
                (PREFIX + "/search/catalog", self.search_catalog, ["GET"],
                 "Read searchable model tasks, plugin schema and native extension metadata")]

    async def proactive_vitality(self):
        return await ProactiveVitalityAPI(self.controller).proactive_vitality()

    async def extension_cards(self):
        """Return read-only registered UI extension cards (empty list when none registered)."""
        from .extension_bus import extension_bus_for
        from .web_api import outcome_response

        try:
            username = request.username
            if (
                type(username) is not str
                or not username.strip()
                or username.startswith("api_key:")
            ):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            if request.query:
                raise TaskError("page_request_invalid", "extension cards endpoint does not accept query overrides")
            if getattr(self.controller, "_terminated", False):
                raise TaskError("staging_host_terminated", "plugin is stopped")
            bus = (
                extension_bus_for(getattr(self.controller, "context", None))
                or extension_bus_for(self.controller)
            )
            cards = bus.list_ui_extension_cards() if bus is not None else []
            if cards:
                from urllib.parse import quote
                from .integration_registry import IntegrationRegistry

                ctx = getattr(self.controller, "context", None)
                stars = ()
                try:
                    stars = ctx.get_all_stars() if ctx is not None else ()
                except Exception:
                    stars = ()
                by_id = {}
                for star in stars:
                    ident = getattr(star, "root_dir_name", None) or getattr(star, "name", None)
                    if ident:
                        by_id.setdefault(ident, star)
                for card in cards:
                    if not card.get("route"):
                        pid = str(card.get("plugin_id") or card.get("id") or "").strip()
                        star = by_id.get(pid)
                        pages = IntegrationRegistry._discover_star_pages(star, pid) if pid else []
                        if pages:
                            card["route"] = f"/#/plugin-view/{quote(pid, safe='')}/{quote(pages[0], safe='')}"
            return outcome_response(Outcome.success({"cards": cards}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))

    async def world_globe(self):
        """Return sanitized read-only globe telemetry (O(1) offline response when none registered)."""
        from urllib.parse import quote
        from .extension_bus import WORLD_GLOBE_TELEMETRY_SCHEMA, extension_bus_for
        from .integration_registry import IntegrationRegistry
        from .web_api import outcome_response

        try:
            username = request.username
            if (
                type(username) is not str
                or not username.strip()
                or username.startswith("api_key:")
            ):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            query = dict(request.query or {})
            unknown = set(query) - {"role_id", "scope"}
            if unknown:
                raise TaskError("page_request_invalid", "world globe endpoint received unsupported query parameters")
            raw_role = str(query.get("role_id") or "").strip()
            if len(raw_role) > 160 or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_role):
                raise TaskError("page_request_invalid", "invalid role_id parameter")
            raw_scope = str(query.get("scope") or "private").strip().lower()
            if raw_scope not in ("private", "group"):
                raise TaskError("page_request_invalid", "scope must be 'private' or 'group'")
            if getattr(self.controller, "_terminated", False):
                raise TaskError("staging_host_terminated", "plugin is stopped")
            bus = (
                extension_bus_for(getattr(self.controller, "context", None))
                or extension_bus_for(self.controller)
            )
            if bus is None:
                return outcome_response(Outcome.success({
                    "schema": WORLD_GLOBE_TELEMETRY_SCHEMA,
                    "connected": False,
                    "provider": None,
                    "telemetry": None,
                }))
            payload = await bus.collect_world_globe(scope=raw_scope, role_id=raw_role)
            provider = payload.get("provider")
            if isinstance(provider, dict) and not provider.get("route"):
                pid = str(provider.get("plugin_id") or provider.get("id") or "").strip()
                ctx = getattr(self.controller, "context", None)
                matched_star = None
                try:
                    for star in (ctx.get_all_stars() if ctx is not None else ()):
                        ident = getattr(star, "root_dir_name", None) or getattr(star, "name", None)
                        if ident and ident == pid:
                            matched_star = star
                            break
                except Exception:
                    matched_star = None
                pages = IntegrationRegistry._discover_star_pages(matched_star, pid) if pid else []
                if pages:
                    provider["route"] = f"/#/plugin-view/{quote(pid, safe='')}/{quote(pages[0], safe='')}"
                    provider["pages"] = pages
            return outcome_response(Outcome.success(payload))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))

    async def search_catalog(self):
        """Return non-secret searchable metadata for global search and all-features overview."""
        from .web_api import outcome_response

        try:
            username = request.username
            if (
                type(username) is not str
                or not username.strip()
                or username.startswith("api_key:")
            ):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            if request.query:
                raise TaskError("page_request_invalid", "search catalog does not accept query overrides")
            if getattr(self.controller, "_terminated", False):
                raise TaskError("staging_host_terminated", "plugin is stopped")
            catalog = await asyncio.to_thread(build_search_catalog, self.controller)
            return outcome_response(Outcome.success(catalog))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))

    async def workspace_entry(self):
        """Refresh the current page's short-lived resource token through AstrBot.

        Plugin pages run in an opaque-origin iframe, so their own fetch calls cannot
        read Dashboard endpoints. The registered plugin API bridge supplies the
        authenticated request context needed by AstrBot's page service.
        """

        from .web_api import outcome_response

        try:
            username = request.username
            if (
                type(username) is not str
                or not username.strip()
                or username.startswith("api_key:")
            ):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            plugin_name = PREFIX.lstrip("/")
            if request.plugin_name != plugin_name:
                raise TaskError("page_request_invalid", "the page entry is only available to this plugin")
            if request.query:
                raise TaskError("page_request_invalid", "the page entry does not accept query overrides")

            current_request = request._get_current()
            raw_request = getattr(current_request, "_request", None)
            app_state = getattr(getattr(raw_request, "app", None), "state", None)
            services = getattr(app_state, "services", None)
            page_service = getattr(services, "plugin_pages", None)
            get_entry = getattr(page_service, "get_plugin_page_entry_config", None)
            if not callable(get_entry):
                raise TaskError("page_entry_unavailable", "AstrBot page service is unavailable")

            locale = request.headers.get("accept-language", "").split(",", 1)[0].split(";", 1)[0].strip()
            if not locale or len(locale) > 32:
                locale = "zh-CN"
            # AstrBot 4.29 renamed the page argument when it introduced views.
            name_key = "view_name" if "view_name" in inspect.signature(get_entry).parameters else "page_name"
            entry = await get_entry(
                plugin_name=plugin_name,
                **{name_key: "陪伴小屋"},
                username=username,
                locale=locale,
            )
            content_path = entry.get("content_path") if isinstance(entry, dict) else None
            token = (
                parse_qs(urlsplit(content_path).query).get("asset_token", [""])[0]
                if isinstance(content_path, str)
                else ""
            )
            if not isinstance(content_path, str) or not content_path.strip() or not token:
                raise TaskError("page_entry_unavailable", "AstrBot returned an invalid page entry")
            return {"status": "ok", "message": "", "data": entry}
        except TaskError as error:
            if error.code == "page_entry_unavailable":
                logger.warning("[CompanionV2] 工作区授权刷新失败 code=%s", error.code)
            return outcome_response(Outcome.failed(error.code, str(error)))
        except Exception as error:
            logger.warning("[CompanionV2] 工作区授权刷新暂不可用 error_type=%s", type(error).__name__)
            return outcome_response(Outcome.failed(
                "page_entry_unavailable", "AstrBot could not refresh the workspace entry"))

    async def ownership(self):
        """这段时期记忆由谁对外提供，以及为什么不是 V2。

        这个回答是**安装级**的（判定读的是进程里别家插件公开的声明），所以它挂在
        页面目录旁边，而不是某一个会话目标下面——同一个安装下所有角色共享同一个
        回答，按目标重复一遍只会让页面以为它们可以不一样。

        页面据此写出「记忆由〈我会牢牢记住你〉提供」，所以判定失败时也必须给出
        原因码：宁可说「句柄读不到、暂时由 V2 自己提供」，也不能两边都不说话。
        """

        from .web_api import outcome_response

        try:
            controller = self.controller
            if controller._terminated:
                raise TaskError("staging_host_terminated", "plugin is stopped")
            session = controller.session or controller.last_session
            if session is None:
                raise TaskError("staging_not_initialized", "load the explicit V2 profile first")
            return outcome_response(Outcome.success(session.application.memory.context.ownership()))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))

    async def memory_companion(self):
        """Read whether 「我会牢牢记住你」 is installed, active, or missing.

        Unlike ``/page/ownership``, this route works even before the V2 profile
        is initialized so onboarding and the home overview can guide new users
        before their first setup completes.
        """
        from .web_api import outcome_response

        try:
            controller = self.controller
            if getattr(controller, "_terminated", False):
                raise TaskError("staging_host_terminated", "plugin is stopped")
            session = getattr(controller, "session", None) or getattr(controller, "last_session", None)

            def _read_memory_companion_status():
                role_context = None
                if session is not None:
                    if not getattr(controller, "_multi_host", False):
                        role_context = getattr(getattr(session, "profile", None), "target", None)
                    else:
                        from .setup_api import resolve_readonly_health_context
                        role_context = resolve_readonly_health_context(controller, session, {})
                return resolve_session_memory_companion_status(
                    getattr(controller, "context", None),
                    session=session,
                    role_context=role_context,
                )

            status = await asyncio.to_thread(_read_memory_companion_status)
            dismissed = False
            try:
                username = getattr(request, "username", None)
                if (type(username) is str and username.strip()
                        and not username.startswith("api_key:")
                        and getattr(controller, "data_root", None) is not None):
                    async with self._display_preferences_lock:
                        hints = await asyncio.to_thread(
                            read_user_hint_preferences, controller.data_root, username
                        )
                    dismissed = bool(hints.get("memoryCompanion", False))
            except Exception:
                dismissed = False
            return outcome_response(Outcome.success({**status, "hint_dismissed": dismissed}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))

    def _display_preferences_identity(self, *, query_fields=()):
        username = request.username
        if (type(username) is not str or not username.strip() or username.startswith("api_key:")
                or len(username.strip()) > 128):
            raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
        if request.plugin_name != PREFIX.lstrip("/"):
            raise TaskError("page_request_invalid", "page preferences are only available to this plugin")
        if set(request.query.keys()).difference(query_fields):
            raise TaskError("page_request_invalid", "page preferences do not accept query overrides")
        if getattr(self.controller, "_terminated", False):
            raise TaskError("staging_host_terminated", "plugin is stopped")
        return username.strip()

    def _room_layout_path(self, username, scope):
        if type(scope) is not str or len(scope) > 2048:
            raise ValueError("invalid room scope")
        keys = json.loads(scope)
        if (type(keys) is not list or len(keys) != 4
                or any(key is not None and (type(key) is not str or not key or len(key) > 512) for key in keys)):
            raise ValueError("invalid room scope")
        root = getattr(self.controller, "data_root", None)
        if root is None:
            raise TaskError("room_layout_unavailable", "the plugin data directory is unavailable")
        return Path(root) / "dashboard_room_layouts" / (digest([username, keys]) + ".json")

    async def room_layout(self):
        from .web_api import outcome_response

        try:
            username = self._display_preferences_identity(query_fields=("scope",))
            if len(request.query.getlist("scope")) != 1:
                raise ValueError("room scope is required")
            path = self._room_layout_path(username, request.query.get("scope"))

            def read():
                try:
                    with path.open("rb") as stream:
                        raw = stream.read(MAX_ROOM_LAYOUT_BYTES + 1)
                except FileNotFoundError:
                    return None
                if len(raw) > MAX_ROOM_LAYOUT_BYTES:
                    raise ValueError("stored room layout is too large")
                layout = json.loads(raw.decode("utf-8"))
                if not _valid_room_layout(layout):
                    raise ValueError("invalid stored room layout")
                return layout

            layout = await asyncio.to_thread(read)
            return json_response(outcome_response(Outcome.success({"layout": layout})),
                                 headers={"Cache-Control": "no-store"})
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (OSError, ValueError, OverflowError, RecursionError):
            return outcome_response(Outcome.failed("room_layout_unavailable", "the room layout could not be read"))

    async def save_room_layout(self):
        from .web_api import outcome_response

        try:
            username = self._display_preferences_identity()
            raw = await request.body()
            if len(raw) > MAX_ROOM_LAYOUT_BYTES:
                raise ValueError("room layout is too large")
            value = json.loads(raw.decode("utf-8"))
            if type(value) is not dict or set(value) != {"scope", "layout"} or not _valid_room_layout(value["layout"]):
                raise ValueError("invalid room layout")
            path = self._room_layout_path(username, value["scope"])
            layout = value["layout"]
            payload = json.dumps(layout, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
            await asyncio.to_thread(self._write_room_layout, path, payload)
            return outcome_response(Outcome.success({"saved": True}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, OverflowError, RecursionError):
            return outcome_response(Outcome.failed("room_layout_invalid", "check the room layout and retry"))
        except OSError:
            return outcome_response(Outcome.failed("room_layout_unavailable", "the room layout could not be saved"))

    @staticmethod
    def _write_room_layout(path, payload):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name("." + path.name + "." + uuid4().hex + ".tmp")
        try:
            with temporary.open("xb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    async def optional_modules(self):
        from .web_api import outcome_response

        try:
            root = getattr(self.controller, "data_root", None)
            if request.method == "POST":
                username = self._display_preferences_identity()
                raw = await request.body()
                if len(raw) > 1024:
                    raise ValueError("invalid module request")
                body = json.loads(raw)
                if type(body) is not dict or set(body) - {"id", "action", "version"}:
                    raise ValueError("invalid module request")
                result = await self._modules.change(root, username, body.get("id"),
                                                    body.get("action"), body.get("version"))
            elif request.path.endswith("/content"):
                username = self._display_preferences_identity(query_fields=("id",))
                result = await self._modules.content(root, username, request.query.get("id"))
            else:
                username = self._display_preferences_identity(query_fields=("refresh",))
                result = await self._modules.status(root, username, refresh=request.query.get("refresh") == "1")
            return json_response(outcome_response(Outcome.success(result)), headers={"Cache-Control": "no-store"})
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, RecursionError):
            return outcome_response(Outcome.failed("module_invalid", "模块清单或请求格式有误"))
        except OSError:
            return outcome_response(Outcome.failed("module_storage_unavailable", "模块存储暂时不可用"))

    def _animation_path(self, username, scope, key):
        room = self._room_layout_path(username, scope)
        if type(key) is not str or not re.fullmatch(
                r"index|resident|template-[a-f0-9]{32}|draft-(?:builtin|[a-f0-9]{32})", key):
            raise ValueError("invalid animation key")
        return room.parent.parent / "dashboard_room_animations" / room.stem / (key + ".json")

    @staticmethod
    def _animation_document(path):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"version": "", "value": None}
        if (not isinstance(document, dict) or not isinstance(document.get("version"), str)
                or not isinstance(document.get("value"), dict)):
            raise ValueError("invalid animation document")
        return document

    @staticmethod
    def _ysm_resident(value):
        # Legacy atlases stay on disk, out of the 3D room's startup payload.
        if not isinstance(value, dict) or not isinstance(value.get("ysm"), dict):
            return None
        module = value["ysm"]
        atlas = module.get("atlas")
        if (module.get("format") != "cottage.ysm.v1" or not isinstance(atlas, str)
                or not atlas.startswith("data:image/png;base64,")
                or not isinstance(value.get("name"), str) or not value["name"].strip()
                or not isinstance(value.get("id"), str) or not value["id"]
                or not isinstance(value.get("enabled"), bool)):
            return None
        from .room_ysm_import import validate_geometry

        try:
            validate_geometry(module.get("geometry"))
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            return None
        return {k: value[k] for k in ("id", "name", "enabled", "ysm")}

    async def room_animation(self):
        from .web_api import outcome_response

        try:
            username = self._display_preferences_identity(query_fields=("scope", "key", "view"))
            key = request.query.get("key")
            path = self._animation_path(username, request.query.get("scope"), key)
            document = await asyncio.to_thread(self._animation_document, path)
            if key == "resident" and request.query.get("view") == "ysm":
                document["value"] = await asyncio.to_thread(self._ysm_resident, document["value"])
            return json_response(outcome_response(Outcome.success(document)), headers={"Cache-Control": "no-store"})
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (OSError, ValueError, OverflowError, RecursionError):
            return outcome_response(Outcome.failed("room_animation_unavailable", "无法读取小屋角色"))

    async def save_room_animation(self):
        from .web_api import outcome_response

        try:
            username = self._display_preferences_identity()
            raw = await request.body()
            if len(raw) > MAX_ANIMATION_DOCUMENT_BYTES:
                raise ValueError("animation document too large")
            body = await asyncio.to_thread(_decode_json_bytes, raw)
            if type(body) is not dict or type(body.get("value")) is not dict:
                raise ValueError("invalid animation document")
            path = self._animation_path(username, body.get("scope"), body.get("key"))
            version = uuid4().hex

            def _encode_document(doc_value):
                return json.dumps(
                    {"version": version, "value": doc_value},
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                ).encode("utf-8")

            def save():
                current = self._animation_document(path)
                if current["version"] != body.get("version"):
                    return False
                value = body["value"]
                kept_legacy = False
                if body.get("key") == "resident" and body.get("view") == "ysm":
                    value = self._ysm_resident(value)
                    if value is None:
                        raise ValueError("invalid YSM resident")
                    previous = current["value"] or {}
                    legacy = previous.get("paper") if previous.get("ysm") else previous
                    if legacy:
                        value["paper"] = legacy
                        kept_legacy = True
                payload = _encode_document(value)
                if len(payload) > MAX_ANIMATION_DOCUMENT_BYTES and kept_legacy:
                    value.pop("paper", None)
                    payload = _encode_document(value)
                if len(payload) > MAX_ANIMATION_DOCUMENT_BYTES:
                    raise ValueError("combined resident document too large")
                self._write_room_layout(path, payload)
                return True

            async with self._animation_lock:
                if not await asyncio.to_thread(save):
                    return outcome_response(Outcome.failed("room_animation_conflict", "其他页面刚更新了角色，请重新打开工作台"))
            return outcome_response(Outcome.success({"version": version}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (OSError, ValueError, OverflowError, RecursionError):
            return outcome_response(Outcome.failed("room_animation_unavailable", "保存失败，请检查模型大小和数据目录"))

    def _evict_animation_export(self, key):
        content = self._animation_exports.pop(key, None)
        meta = self._animation_export_meta.pop(key, None)
        if meta is not None and meta[1] is not None:
            meta[1].cancel()
        return content

    def _prune_animation_exports(self, now=None):
        current = time.monotonic() if now is None else now
        expired = [key for key, (expires_at, _handle) in list(self._animation_export_meta.items())
                   if expires_at <= current or key not in self._animation_exports]
        for key in expired:
            self._evict_animation_export(key)

    def _stage_animation_bytes(self, username, content):
        if not isinstance(content, (bytes, bytearray)):
            raise ValueError("invalid export bytes")
        content = bytes(content)
        if len(content) > self._max_animation_export_bytes:
            raise ValueError("export is too large")
        now = time.monotonic()
        self._prune_animation_exports(now)
        total_bytes = sum(len(item) for item in self._animation_exports.values())
        while self._animation_exports and (
            len(self._animation_exports) >= self._max_animation_export_items
            or total_bytes + len(content) > self._max_animation_export_bytes
        ):
            oldest_key = next(iter(self._animation_exports))
            removed = self._evict_animation_export(oldest_key)
            if removed is not None:
                total_bytes -= len(removed)
        ticket = uuid4().hex
        key = (username, ticket)
        self._animation_exports[key] = content
        self._animation_exports.move_to_end(key)
        handle = asyncio.get_running_loop().call_later(
            self._animation_export_ttl, self._evict_animation_export, key
        )
        self._animation_export_meta[key] = (now + self._animation_export_ttl, handle)
        return {"ticket": ticket}

    async def build_room_ysm(self):
        from .web_api import outcome_response
        from .image_material_api import MAX_UPLOAD_BODY

        try:
            username = self._display_preferences_identity()
            raw = await request.body()
            if len(raw) > MAX_YSM_BUILD_BODY_BYTES:
                raise ValueError("request too large")
            payload = await asyncio.to_thread(_decode_json_bytes, raw)
            if type(payload) is not dict:
                raise ValueError("invalid request")
            self._room_layout_path(username, payload.pop("scope", None))
            action = payload.pop("action", None)
            if action != "import" and len(raw) > MAX_UPLOAD_BODY:
                raise ValueError("image too large")
            async with self._ysm_builder:
                from .room_ysm import SheetError, agent_handoff, build_resident
                from .room_ysm_import import PackError, PublishedPackError, import_resident, sanitize_pack_error_text
                try:
                    if action == "import" and set(payload) == {"zip"}:
                        module = await asyncio.to_thread(import_resident, payload["zip"])
                        result = {"module": module}
                    elif action == "handoff" and set(payload) == {"data_url", "face_right"}:
                        content = await asyncio.to_thread(agent_handoff, **payload)
                        result = self._stage_animation_bytes(username, content)
                    elif action == "preview" and set(payload) == {"data_url", "head_percent", "face_right"}:
                        result = await asyncio.to_thread(build_resident, **payload)
                    else:
                        raise ValueError("unknown workshop request")
                except (SheetError, PackError) as error:
                    code = "room_ysm_sheet_invalid" if isinstance(error, SheetError) else "room_ysm_pack_invalid"
                    if isinstance(error, PublishedPackError):
                        code = "room_ysm_published"
                    safe_hint = sanitize_pack_error_text(str(error))
                    return outcome_response(Outcome.failed(code, safe_hint, details={"hint": safe_hint}))
            return json_response(outcome_response(Outcome.success(result)), headers={"Cache-Control": "no-store"})
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except ImportError:
            return outcome_response(Outcome.failed("room_ysm_unavailable", "请检查本机 NumPy 和 Pillow 依赖"))
        except (ValueError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed("room_ysm_invalid", "请选择 12 MiB 以内的三视图或 32 MiB 以内的模型包"))
        except OSError:
            return outcome_response(Outcome.failed("room_ysm_unavailable", "请检查临时目录空间与访问权限"))

    async def stage_room_animation(self):
        from .web_api import outcome_response

        try:
            username = self._display_preferences_identity()
            body = await request.body()
            if len(body) > MAX_ANIMATION_DOCUMENT_BYTES:
                raise ValueError("export is too large")
            payload = await asyncio.to_thread(_decode_json_bytes, body)
            if type(payload) is not dict or type(payload.get("data")) is not str:
                raise ValueError("invalid export")
            content = await asyncio.to_thread(base64.b64decode, payload["data"], validate=True)
            return outcome_response(Outcome.success(self._stage_animation_bytes(username, content)))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, OverflowError, RecursionError):
            return outcome_response(Outcome.failed("room_animation_export_invalid", "请检查导出文件大小"))

    async def download_room_animation(self):
        from astrbot.api.web import stream_response
        from .web_api import outcome_response

        try:
            username = self._display_preferences_identity(query_fields=("ticket",))
            self._prune_animation_exports()
            content = self._evict_animation_export((username, request.query.get("ticket")))
            if content is None:
                raise TaskError("room_animation_export_expired", "下载已过期，请重新导出")
            return stream_response(iter([content]), content_type="application/octet-stream",
                                   headers={"Cache-Control": "no-store", "Content-Disposition": "attachment"})
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))

    def _display_preferences_path(self):
        root = getattr(self.controller, "data_root", None)
        if root is None:
            raise TaskError("display_preferences_unavailable", "the plugin data directory is unavailable")
        return Path(root) / DISPLAY_PREFERENCES_FILE

    def _read_preferences_document(self):
        path = self._display_preferences_path()
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return {}, {}
        except OSError as error:
            raise TaskError("display_preferences_unavailable",
                            "the display preferences could not be read") from error
        if raw.startswith(b"\xef\xbb\xbf") or len(raw) > MAX_DISPLAY_PREFERENCES_BYTES * 16:
            return {}, {}
        try:
            document = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError):
            return {}, {}
        if (type(document) is not dict or document.get("version") != 1
                or type(document.get("users")) is not dict):
            return {}, {}
        users = {key: value for key, value in document["users"].items()
                 if type(key) is str and _valid_display_preferences(value)}
        raw_hints = document.get("hints")
        hints = ({key: {name: bool(val) for name, val in value.items()}
                  for key, value in raw_hints.items()
                  if type(key) is str and _valid_hint_preferences(value)}
                 if type(raw_hints) is dict else {})
        return users, hints

    def _write_preferences_document(self, users, hints):
        path = self._display_preferences_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name("." + path.name + "." + uuid4().hex + ".tmp")
        body = {"version": 1, "users": users}
        if hints:
            body["hints"] = hints
        payload = json.dumps(body, ensure_ascii=False,
                             allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n"
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def _read_display_preferences(self):
        users, _hints = self._read_preferences_document()
        return users

    def _write_display_preferences(self, rows):
        _users, hints = self._read_preferences_document()
        self._write_preferences_document(rows, hints)

    async def hint_preferences(self):
        from .web_api import outcome_response

        try:
            username = self._display_preferences_identity()
            async with self._display_preferences_lock:
                _users, hints = await asyncio.to_thread(self._read_preferences_document)
            row = hints.get(username, {})
            dismissed = {key: bool(row.get(key, False)) for key in HINT_PREFERENCE_KEYS}
            return outcome_response(Outcome.success({"dismissedHints": dismissed}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except OSError:
            return outcome_response(Outcome.failed(
                "display_preferences_unavailable", "the hint preferences could not be read"))

    async def save_hint_preferences(self):
        from .web_api import outcome_response

        try:
            username = self._display_preferences_identity()
            raw = await request.body()
            if len(raw) > MAX_HINT_PREFERENCES_BYTES:
                raise ValueError("request is too large")

            def unique(pairs):
                result = {}
                for key, value in pairs:
                    if key in result:
                        raise ValueError("duplicate field")
                    result[key] = value
                return result

            payload = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                                 parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite value")))
            if (type(payload) is not dict or set(payload) != {"key", "dismissed"}
                    or type(payload["key"]) is not str or payload["key"] not in HINT_PREFERENCE_KEYS
                    or type(payload["dismissed"]) is not bool):
                raise ValueError("invalid hint preference")
            key, flag = payload["key"], payload["dismissed"]
            async with self._display_preferences_lock:
                def save():
                    users, hints = self._read_preferences_document()
                    current = dict(hints.get(username, {}))
                    current[key] = flag
                    hints[username] = {name: bool(current.get(name, False)) for name in HINT_PREFERENCE_KEYS}
                    self._write_preferences_document(users, hints)
                    return hints[username]

                dismissed = await asyncio.to_thread(save)
            return outcome_response(Outcome.success({"dismissedHints": dismissed}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed(
                "hint_preferences_invalid", "check the hint preferences and retry"))
        except OSError:
            return outcome_response(Outcome.failed(
                "display_preferences_unavailable", "the hint preferences could not be saved"))

    async def display_preferences(self):
        from .web_api import outcome_response

        try:
            username = self._display_preferences_identity()
            async with self._display_preferences_lock:
                preferences = (await asyncio.to_thread(self._read_display_preferences)).get(username)
            return outcome_response(Outcome.success({"preferences": preferences}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except OSError:
            return outcome_response(Outcome.failed(
                "display_preferences_unavailable", "the display preferences could not be read"))

    async def save_display_preferences(self):
        from .web_api import outcome_response

        try:
            username = self._display_preferences_identity()
            raw = await request.body()
            if len(raw) > MAX_DISPLAY_PREFERENCES_BYTES:
                raise ValueError("request is too large")

            def unique(pairs):
                result = {}
                for key, value in pairs:
                    if key in result:
                        raise ValueError("duplicate field")
                    result[key] = value
                return result

            value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                               parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite value")))
            if not _valid_display_preferences(value):
                raise ValueError("invalid display preferences")
            preferences = {"appearance": {name: value["appearance"][name]
                                          for name in DISPLAY_APPEARANCE_VALUES},
                           "followLight": value["followLight"],
                           "largeText": value["largeText"]}
            preferences.update((key, value[key]) for key in OPTIONAL_DISPLAY_PREFERENCES_KEYS if key in value)
            async with self._display_preferences_lock:
                def save():
                    rows = self._read_display_preferences()
                    previous = rows.get(username, {})
                    for key in OPTIONAL_DISPLAY_PREFERENCES_KEYS - preferences.keys():
                        if key in previous:
                            preferences[key] = previous[key]
                    rows[username] = preferences
                    self._write_display_preferences(rows)

                await asyncio.to_thread(save)
            return outcome_response(Outcome.success({"preferences": preferences}))
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed(
                "display_preferences_invalid", "check the display preferences and retry"))
        except OSError:
            return outcome_response(Outcome.failed(
                "display_preferences_unavailable", "the display preferences could not be saved"))

    def _browser_preference_cookie_name(self):
        username = self._display_preferences_identity()
        runtime = getattr(self.controller, "runtime", None)
        if runtime is None:
            raise TaskError("staging_not_initialized", "load the explicit V2 profile first")
        return browser_preference_cookie_name(runtime.installation_id, username)

    async def browser_preferences(self):
        from .web_api import outcome_response

        try:
            name = self._browser_preference_cookie_name()
            preferences = read_browser_preferences(request.cookies, name)
            return json_response(outcome_response(Outcome.success({"preferences": preferences})),
                                 headers={"Cache-Control": "no-store"})
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))

    async def save_browser_preferences(self):
        from .web_api import outcome_response

        try:
            name = self._browser_preference_cookie_name()
            raw = await request.body()
            if len(raw) > MAX_BROWSER_PREFERENCES_BYTES:
                raise ValueError("request is too large")
            value = json.loads(raw.decode("utf-8"))
            if (type(value) is not dict or not value or not set(value) <= set(BROWSER_PREFERENCE_KEYS)
                    or any(not valid_browser_preference(key, item) for key, item in value.items())):
                raise ValueError("invalid browser preferences")
            preferences = read_browser_preferences(request.cookies, name) | value
            encoded = encode_browser_preferences(preferences)
            response = json_response(outcome_response(Outcome.success({"preferences": preferences})),
                                     headers={"Cache-Control": "no-store"})
            if all(item is None for item in preferences.values()):
                response.delete_cookie(name, path=request.path, httponly=True, samesite="lax")
            else:
                response.set_cookie(name, encoded, path=request.path,
                                    max_age=BROWSER_PREFERENCE_MAX_AGE,
                                    expires=BROWSER_PREFERENCE_MAX_AGE,
                                    httponly=True, samesite="lax")
            return response
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, KeyError, UnicodeError, RecursionError, OverflowError):
            return outcome_response(Outcome.failed(
                "browser_preferences_invalid", "check the browser preferences and retry"))

    async def targets(self):
        from .web_api import outcome_response

        try:
            username = request.username
            if type(username) is not str or not username.strip() or username.startswith("api_key:"):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            if request.query:
                raise TaskError("page_request_invalid", "the page directory does not accept identity overrides")
            async with self.controller._control_lock:
                controller = self.controller
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "plugin is stopped")
                if controller.runtime is None or controller.settings is None:
                    raise TaskError("staging_not_initialized", "load the explicit V2 profile first")
                runtime = controller.runtime
                settings_snapshot = controller.settings
                observed_at = controller.now()
                inventory = getattr(controller.web_api, "target_inventory", None)

            def _accepts_refresh_routes(fn):
                try:
                    sig = inspect.signature(fn)
                except (TypeError, ValueError):
                    return False
                param = sig.parameters.get("refresh_routes")
                if param is not None and param.kind in (
                    inspect.Parameter.KEYWORD_ONLY,
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                ):
                    return True
                return any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())

            def prepare_targets():
                operator = dashboard_operator(runtime, username, at=observed_at)
                require(ObjectAccessPolicy(runtime).feature_access(operator,
                    scope=ScopeRef(runtime.installation_id, "companion", ScopeKind.SYSTEM, "page.management"),
                    action="memory.manage", observed_at=observed_at))
                raw_targets = None
                if callable(inventory):
                    targets = (inventory(refresh_routes=False)
                               if _accepts_refresh_routes(inventory) else inventory())
                    raw_targets = targets
                else:
                    settings = controller.resolved_settings()
                    targets = [{"target_id": settings.profile_id, "scope_kind": "private",
                        **{key: getattr(settings, key) for key in ("platform_id", "account_id", "bot_id", "participant_id")},
                        "roles": [{"role_id": settings.role_id, "persona_ids": [settings.persona_id],
                                   **{name + "_api": PREFIX + "/" + name for name in
                                      ("memory", "state", "life", "relationships", "growth", "reply", "model", "config",
                                       # V1 迁移写的是角色设置，所以它的地址跟着角色走；
                                       # 多目标下同一个键由 target_inventory 给每个角色各生成一份。
                                       "legacy",
                                       # 人格工坊按角色挂在同一张目录上：草稿属于「角色 + 宿主人格」，
                                       # 会话窗口重绑不应该让它消失。
                                       "persona", "soul")},
                                   "perception_native_api": PREFIX + "/perception-native",
                                   "reality_access_api": PREFIX + "/reality-access",
                                   "screen_access_api": PREFIX + "/screen-access",
                                   # QQ 空间拓展按角色安装与授权，所以它的地址也跟角色走。
                                   "qzone_extension_api": PREFIX + "/qzone-extension",
                                   "image_material_api": PREFIX + "/image-materials"}]}]
                # A directory is navigation, not delivery authorization or a configuration dump.
                public = [{key: target.get(key) for key in
                    ("target_id", "scope_kind", "platform_id", "account_id", "bot_id", "participant_id", "group_id",
                     "display_name", "group_name", "account_name")}
                    | {"roles": [{"role_id": role["role_id"],
                                 "role_name": (
                                     resolve_role_profile_name(runtime, target.get("bot_id"), role["role_id"])
                                     or role.get("role_name")
                                     or role_display_name(role["role_id"], role.get("persona_ids", []))
                                 ),
                                 **({"group_memory_api": role["group_memory_api"]} if role.get("group_memory_api") else {}),
                                 **({"legacy_group_data_api": role["legacy_group_data_api"]}
                                    if role.get("legacy_group_data_api") else {}),
                                 **{name + "_api": role.get(name + "_api") for name in
                                    ("memory", "state", "life", "relationships", "growth", "reply", "model",
                                     "config", "perception_native", "reality_access", "screen_access", "persona", "legacy",
                                     "qzone_extension", "image_material", "soul")},
                                 **({"config_api_borrowed": bool(role.get("config_api_borrowed")),
                                     "role_config_api": role.get("role_config_api")}
                                    if raw_targets is not None else {})}
                                 for role in target["roles"]]} for target in targets]
                _attach_expression_groups(runtime, settings_snapshot, public)
                return operator, GroupRemarks(runtime).apply(public), raw_targets

            operator, remarked, raw_targets = await asyncio.to_thread(prepare_targets)
            public = await display_names(controller).targets(remarked)
            async with controller._control_lock:
                if controller.runtime is not runtime or controller.settings is not settings_snapshot:
                    raise TaskError("staging_not_initialized", "the profile changed while reading display names")
                if controller._terminated:
                    raise TaskError("staging_host_terminated", "plugin is stopped")
                ensure_routes = getattr(controller.web_api, "_ensure_role_routes", None)
                if callable(ensure_routes) and raw_targets is not None:
                    ensure_routes(raw_targets)
                recheck_at = controller.now()

            def recheck_access():
                require(ObjectAccessPolicy(runtime).feature_access(operator,
                    scope=ScopeRef(runtime.installation_id, "companion", ScopeKind.SYSTEM, "page.management"),
                    action="memory.manage", observed_at=recheck_at))

            await asyncio.to_thread(recheck_access)
            from .native_perception_api import NativePerceptionWebAPI
            NativePerceptionWebAPI.schedule_prewarm(controller, username=username, delay_seconds=0.0)
            return outcome_response(Outcome.success({"installation_id": runtime.installation_id,
                # Backups cover the whole installation, not one relationship, so the
                # endpoint sits beside the target list rather than inside a role.
                "backup_api": PREFIX + "/backup",
                "acquaintance_api": PREFIX + "/acquaintance",
                "accounts_api": PREFIX + "/accounts",
                "operator_id": operator.subject.subject_id, "operator_name": username, "targets": public}))
        except (TaskError, HostControlError) as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed("page_storage_unavailable", "the page directory store is not available"))
