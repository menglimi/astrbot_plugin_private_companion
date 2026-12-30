"""Host-managed CEP grants. Each consent covers one exact, live private window."""

from __future__ import annotations

from functools import wraps
import json
from pathlib import Path
import secrets
from typing import Any, Protocol, runtime_checkable

from companion_v2.execution.models import TaskError, digest, encode

_DISPLAY_PREFERENCES_FILE = "dashboard_display_preferences.json"
_MAX_DISPLAY_PREFERENCES_READ_BYTES = 8192 * 16
_VALID_COTTAGE_UI_THEMES = frozenset({"courtyard", "dawn", "dusk", "night", "walnut", "contrast"})
_DEFAULT_COTTAGE_UI_THEME = "courtyard"
_UI_THEME_CACHE: dict[str, tuple[int, int, str]] = {}


def _extract_theme_from_pref_entry(entry) -> str | None:
    if not isinstance(entry, dict):
        return None
    appearance = entry.get("appearance")
    if isinstance(appearance, dict):
        raw_theme = appearance.get("theme")
    else:
        raw_theme = entry.get("theme") or entry.get("ui_theme")
    if isinstance(raw_theme, str):
        cleaned = raw_theme.strip().lower()
        if cleaned in _VALID_COTTAGE_UI_THEMES:
            return cleaned
    return None


def read_cottage_ui_theme(controller, *, default: str = _DEFAULT_COTTAGE_UI_THEME) -> str:
    """Safely read the active Companion Cottage ``appearance.theme`` (read-only).

    Reads ``dashboard_display_preferences.json`` under the plugin ``data_root``
    with ``(mtime_ns, size)`` caching and strict theme-whitelist validation so
    CEP v2 snapshots can expose ``ui_theme`` for ``auto_follow_cottage`` sync.
    """
    fallback = default if default in _VALID_COTTAGE_UI_THEMES else _DEFAULT_COTTAGE_UI_THEME
    if controller is None:
        return fallback
    root = getattr(controller, "data_root", None)
    if root is None:
        runtime = getattr(controller, "runtime", None)
        root = getattr(runtime, "data_root", None) if runtime is not None else None
    if root is None:
        return fallback
    try:
        path = Path(root) / _DISPLAY_PREFERENCES_FILE
        stat = path.stat()
    except OSError:
        return fallback
    if stat.st_size <= 0 or stat.st_size > _MAX_DISPLAY_PREFERENCES_READ_BYTES:
        return fallback
    cache_key = str(path)
    cached = _UI_THEME_CACHE.get(cache_key)
    if cached is not None and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return cached[2]
    try:
        raw = path.read_bytes()
    except OSError:
        return fallback
    if raw.startswith(b"\xef\xbb\xbf") or len(raw) > _MAX_DISPLAY_PREFERENCES_READ_BYTES:
        return fallback
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError):
        return fallback
    resolved = fallback
    if isinstance(document, dict):
        users = document.get("users")
        if document.get("version") == 1 and isinstance(users, dict) and users:
            # Prefer canonical operator accounts when multiple dashboard profiles exist;
            # otherwise pick the single/first customized theme deterministically.
            chosen = None
            for preferred_user in ("astrbot", "admin"):
                if preferred_user in users:
                    cand = _extract_theme_from_pref_entry(users[preferred_user])
                    if cand is not None:
                        chosen = cand
                        break
            if chosen is None:
                valid_themes = [
                    theme for _, entry in sorted(users.items(), key=lambda pair: str(pair[0]))
                    for theme in (_extract_theme_from_pref_entry(entry),)
                    if theme is not None
                ]
                if valid_themes:
                    non_default = next((t for t in valid_themes if t != fallback), None)
                    chosen = non_default or valid_themes[0]
            if chosen is not None:
                resolved = chosen
        else:
            direct = _extract_theme_from_pref_entry(document)
            if direct is not None:
                resolved = direct
    _UI_THEME_CACHE[cache_key] = (stat.st_mtime_ns, stat.st_size, resolved)
    if len(_UI_THEME_CACHE) > 64:
        _UI_THEME_CACHE.pop(next(iter(_UI_THEME_CACHE)), None)
    return resolved

# The non-window-bound v2 provider contracts remain host-managed.
WINDOW_CAPABILITIES = frozenset({
    "external_state.write", "external_state.read", "role_identity.read",
    "room_state.sync", "media_moment.submit", "proactive.signal", "proactive.ability",
    "artifacts.read", "album.write", "device_context.read", "memory.sync",
    "role_context.read", "role_activities.read", "image.generate",
    "scene_chat.reply", "scene_chat.deliver", "afterglow.record",
    "decision.infer", "media.vision.read", "media.vision.write",
})

# Legacy capability aliases normalized into canonical WINDOW_CAPABILITIES so users
# never see duplicate consent checkboxes for overlapping capabilities.
_WINDOW_CAPABILITY_ALIASES = {
    "media.image.generate": "image.generate",
}


def canonical_window_capability(capability: str) -> str:
    clean = str(capability or "").strip()
    return _WINDOW_CAPABILITY_ALIASES.get(clean, clean)


def _canonical_window_caps(capabilities) -> set[str]:
    return {
        canonical_window_capability(cap)
        for cap in (capabilities or ())
        if isinstance(cap, str) and cap.strip()
    }

# Suggested checkboxes only. A private window grants access on explicit save.
DEFAULT_SYNC_CAPABILITIES = frozenset({
    "role_identity.read",
    "role_context.read",
    "external_state.write",
    "room_state.sync",
})
EXTENSION_PERMISSIONS_CHANGED_TOPIC = "extension.permissions_changed"

_PREFIX = "cep.window.v1:"
_SERVICE_PREFIX = "cep.service.v1:"
# Compatibility status slots belong to a specific verified host extension.
_RESERVED_GATEWAY_STATUS = {"map": ("astrbot_plugin_map_companion", "/map")}
_SELECTOR_KEYS = ("role_id", "target_id", "bot_id")
_PRIVATE_EVENTS = {
    "role.state_changed": "role_context.read", "activity.interaction": "role_activities.read",
    "media.generated": "artifacts.read", "room.state_synced": "room_state.sync",
    "device.context_updated": "device_context.read", "moment.created": "artifacts.read",
    "vision.caption.ready": "media.vision.read",
}


def _check(condition, code="authorization_changed"):
    if not condition:
        raise TaskError(code, "the selected private window or extension permission is no longer available")


def _bounded(item):
    return (type(item) is str and 0 < len(item) <= 160 and item.strip() == item
            and not any(ord(c) < 32 or ord(c) == 127 for c in item))


def _key(plugin_id, selection):
    return _PREFIX + plugin_id + ":" + digest(selection)


def _service_key(service_type, provider_id):
    return _SERVICE_PREFIX + digest([service_type, provider_id])


_MAX_PLUGIN_DISPLAY_NAME_CHARS = 64
_MAX_PLUGIN_DESCRIPTION_CHARS = 80
_ACTIVITY_LEASE_CAPABILITY = "activity_lease.manage"


def _clean_plugin_text(raw, max_chars: int, *, first_line_only: bool = False) -> str:
    if not isinstance(raw, str):
        return ""
    text = raw
    if first_line_only:
        line = ""
        for part in text.splitlines():
            stripped = part.strip()
            if stripped:
                line = stripped
                break
        text = line
    cleaned = "".join(" " if (ord(ch) < 32 or ord(ch) == 127) else ch for ch in text)
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(1, max_chars - 1)].rstrip() + "…"


@runtime_checkable
class ExtensionVerifier(Protocol):
    """Host-agnostic extension identity, liveness, metadata, and session-ID seam.

    AstrBot hosts use :class:`AstrBotExtensionVerifier` (backed by ``StarMetadata``
    and AstrBot UMO strings) by default. A standalone Companion daemon can inject
    its own ``ExtensionVerifier`` on ``controller.extension_verifier`` without
    spoofing AstrBot Star objects or platform UMO formats.
    """

    def is_plugin_active(self, plugin_id: str, plugin: Any) -> bool: ...

    def resolve_metadata(self, plugin_id: str) -> dict[str, str]: ...


class AstrBotExtensionVerifier:
    """Default ``ExtensionVerifier`` backed by AstrBot's registered Star registry."""

    def __init__(self, controller: Any) -> None:
        self.controller = controller

    def _lookup_star(self, plugin_id: str) -> Any:
        if self.controller is None or not isinstance(plugin_id, str):
            return None
        clean_id = plugin_id.strip()
        if not clean_id:
            return None
        context = getattr(self.controller, "context", None)
        lookup = getattr(context, "get_registered_star", None)
        if not callable(lookup):
            lookup = getattr(self.controller, "get_registered_star", None)
        if callable(lookup):
            try:
                found = lookup(clean_id)
                if found is not None:
                    return found
            except Exception:
                pass
        list_all = getattr(context, "get_all_stars", None)
        if not callable(list_all):
            list_all = getattr(self.controller, "get_all_stars", None)
        if callable(list_all):
            try:
                for star in list_all() or ():
                    if (
                        getattr(star, "name", None) == clean_id
                        or getattr(star, "root_dir_name", None) == clean_id
                    ):
                        return star
            except Exception:
                pass
        return None

    def is_plugin_active(self, plugin_id: str, plugin: Any) -> bool:
        if not plugin_id or plugin is None or getattr(self.controller, "_terminated", False):
            return False
        clean_id = str(plugin_id).strip()
        if not clean_id:
            return False
        meta = self._lookup_star(clean_id)
        if meta is None:
            return False
        meta_name = getattr(meta, "name", None)
        meta_root = getattr(meta, "root_dir_name", None)
        id_matches = (meta_name == clean_id) or (meta_root == clean_id)
        return (
            id_matches
            and getattr(meta, "activated", False) is True
            and getattr(meta, "star_cls", None) is plugin
        )

    def is_extension_installed_active(self, extension_id: str) -> bool | None:
        """Return True if installed & active, False if installed & inactive, None if unknown."""
        meta = self._lookup_star(extension_id)
        if meta is None:
            return None
        clean_id = extension_id.strip()
        meta_name = getattr(meta, "name", None)
        meta_root = getattr(meta, "root_dir_name", None)
        if meta_name is not None and meta_name != clean_id and meta_root != clean_id:
            return None
        return getattr(meta, "activated", False) is True

    def resolve_metadata(self, plugin_id: str) -> dict[str, str]:
        empty = {"display_name": "", "description": ""}
        if not isinstance(plugin_id, str) or not plugin_id.strip():
            return empty
        clean_id = plugin_id.strip()
        meta = self._lookup_star(clean_id)
        if meta is None:
            return empty
        meta_name = getattr(meta, "name", None)
        meta_root = getattr(meta, "root_dir_name", None)
        if meta_name is not None and meta_name != clean_id and meta_root != clean_id:
            return empty
        display_name = _clean_plugin_text(
            getattr(meta, "display_name", None),
            _MAX_PLUGIN_DISPLAY_NAME_CHARS,
            first_line_only=True,
        )
        description = _clean_plugin_text(
            getattr(meta, "short_desc", None),
            _MAX_PLUGIN_DESCRIPTION_CHARS,
            first_line_only=True,
        ) or _clean_plugin_text(
            getattr(meta, "desc", None),
            _MAX_PLUGIN_DESCRIPTION_CHARS,
            first_line_only=True,
        )
        return {"display_name": display_name, "description": description}

    def format_session_id(self, scope: Any) -> str:
        platform = getattr(scope, "platform", "")
        session_id = getattr(scope, "session_id", "")
        return f"{platform}:FriendMessage:{session_id}"


def resolve_extension_verifier(controller: Any) -> Any:
    """Return an injected standalone verifier if mounted, else the default AstrBot adapter."""
    if controller is not None:
        injected = getattr(controller, "extension_verifier", None)
        if injected is None:
            injected = getattr(controller, "_extension_verifier", None)
        if injected is not None:
            return injected
    return AstrBotExtensionVerifier(controller)


def format_host_session_id(controller: Any, scope: Any) -> str:
    """Format the host session identifier via injected verifier/formatter or AstrBot UMO default."""
    verifier = resolve_extension_verifier(controller)
    fmt = getattr(verifier, "format_session_id", None)
    if callable(fmt):
        formatted = fmt(scope)
        if isinstance(formatted, str) and formatted.strip():
            return formatted.strip()
    if controller is not None:
        ctrl_fmt = getattr(controller, "session_id_formatter", None)
        if callable(ctrl_fmt):
            formatted = ctrl_fmt(scope)
            if isinstance(formatted, str) and formatted.strip():
                return formatted.strip()
    host_sid = getattr(scope, "host_session_id", None)
    if isinstance(host_sid, str) and host_sid.strip():
        return host_sid.strip()
    return f"{scope.platform}:FriendMessage:{scope.session_id}"


def extension_installed_active(controller: Any, extension_id: str) -> bool | None:
    """Check whether ``extension_id`` is currently installed & active via the host verifier."""
    if controller is None or getattr(controller, "_terminated", False):
        return False
    if not isinstance(extension_id, str) or not extension_id.strip():
        return None
    verifier = resolve_extension_verifier(controller)
    checker = getattr(verifier, "is_extension_installed_active", None)
    if callable(checker):
        try:
            return checker(extension_id.strip())
        except Exception:
            return None
    return AstrBotExtensionVerifier(controller).is_extension_installed_active(extension_id.strip())


def _resolve_plugin_metadata(controller, plugin_id: str) -> dict[str, str]:
    """Dynamically read display_name and concise 1-line description via the host verifier."""
    empty = {"display_name": "", "description": ""}
    if controller is None or not isinstance(plugin_id, str) or not plugin_id.strip():
        return empty
    verifier = resolve_extension_verifier(controller)
    resolver = getattr(verifier, "resolve_metadata", None)
    if not callable(resolver):
        return empty
    try:
        raw = resolver(plugin_id.strip())
    except Exception:
        return empty
    if not isinstance(raw, dict):
        return empty
    return {
        "display_name": _clean_plugin_text(
            raw.get("display_name"),
            _MAX_PLUGIN_DISPLAY_NAME_CHARS,
            first_line_only=True,
        ),
        "description": _clean_plugin_text(
            raw.get("description"),
            _MAX_PLUGIN_DESCRIPTION_CHARS,
            first_line_only=True,
        ),
    }


def plugin_active(controller, plugin_id, plugin):
    """Match an actual live extension instance via the host verifier (never ID alone)."""
    if not plugin_id or plugin is None or getattr(controller, "_terminated", False):
        return False
    verifier = resolve_extension_verifier(controller)
    checker = getattr(verifier, "is_plugin_active", None)
    if not callable(checker):
        return False
    try:
        return bool(checker(plugin_id, plugin))
    except Exception:
        return False


def gateway_status_allowed(controller, entry):
    """Verify reserved status publishers before probing and after any await."""
    owner = _RESERVED_GATEWAY_STATUS.get(entry.namespace)
    if owner is None:
        return True
    return ((entry.plugin_id, entry.prefix) == owner and callable(entry.status_fn)
            and plugin_active(controller, entry.plugin_id, entry.plugin))


def window_subscription(api, topic, subscriber_id, callback):
    """Protect managed listeners even when an old emitter only supplies the conversation key."""
    registry = api.extension_bus.extensions
    original = registry.get(subscriber_id)
    permission = _PRIVATE_EVENTS.get(topic)
    if original is None or original.plugin is None or permission is None or not callable(callback):
        return callback

    @wraps(callback)
    def guarded(*args):
        entry, _ = registry._active_entry(subscriber_id)
        data = args[-1] if args else None
        if entry is not original or not isinstance(data, dict):
            return None
        scope_kind = data.get("scope_kind")
        scope = data.get("scope")
        if (scope_kind not in (None, "", "private")) or (scope not in (None, "", "private")):
            return None
        window = data.get("window_id") or data.get("context_key")
        if not window or data.get("context_key", window) != window:
            return None
        nested_sleep = data.get("active_sleep_execution")
        if nested_sleep is not None:
            if not isinstance(nested_sleep, dict):
                return None
            nested_window = nested_sleep.get("window_id")
            if nested_window and nested_window != window:
                return None
            if data.get("kind") == "sleep" and nested_window != window:
                return None
            nested_role = nested_sleep.get("role_id")
            if nested_role and data.get("role_id") and nested_role != data.get("role_id"):
                return None
        try:
            _, grant = WindowGrants(api).resolve(entry, window_id=window,
                                                 role_id=data.get("role_id") or "", user_id=data.get("user_id") or "")
        except TaskError:
            return None
        if permission not in grant["capabilities"] or grant.get("window_id") != window:
            return None
        if isinstance(nested_sleep, dict):
            nested_role = nested_sleep.get("role_id")
            if nested_role and grant.get("role_id") and nested_role != grant["role_id"]:
                return None
        payload = {**data, "window_id": window, "authorization_version": grant["authorization_version"]}
        if topic == "media.generated":
            # The authorized artifact reader is the only way to retrieve a generated original.
            payload = {k: payload[k] for k in (
                "window_id", "authorization_version", "role_id", "scope_kind", "kind", "artifact_id", "caption",
            ) if k in payload}
        return callback(*args[:-1], payload)

    return guarded


def bound_persona(api, session, bot_id, role_id):
    projected = getattr(getattr(session, "bridge", None), "personas", {})
    active_ids = {p.persona_id for p in (projected.values() if isinstance(projected, dict) else (projected or ()))
                  if getattr(p, "bot_id", None) == bot_id
                  and getattr(getattr(p, "role", None), "subject_id", None) == role_id
                  and _bounded(getattr(p, "persona_id", None)) and p.persona_id != "[%None]"}
    persona_ids = sorted(active_ids) or api._persona_ids_for_role(bot_id, role_id)
    return persona_ids[0] if len(persona_ids) == 1 else ""


def private_window(api, selection):
    """Resolve the selected host route anew. Never accept the plugin's context object."""
    controller = api.controller
    _check(set(selection) == set(_SELECTOR_KEYS) and all(_bounded(v) for v in selection.values()),
           "invalid_target_id")
    target_id, bot_id, role_id = (selection[k] for k in ("target_id", "bot_id", "role_id"))
    authority = getattr(controller, "authority", None)
    session = getattr(controller, "session", None)
    application = getattr(session, "application", None)
    runtime = getattr(controller, "runtime", None)
    _check(application is not None and runtime is not None and application.runtime is runtime,
           "target_not_found")
    try:
        if authority is not None:
            target = authority.target(target_id)
            _check(getattr(target, "participant_id", None) not in (None, "", "*")
                   and not getattr(target, "group_id", None) and target.bot_id == bot_id,
                   "private_target_required")
            context = authority.context(target_id, role_id)
            _check(context.scope.native_scope_id == target.participant_id
                   and context.scope.platform == target.platform_id
                   and context.scope.account_id == target.account_id)
        else:
            # Older single-profile hosts can only select their one explicit private route.
            context = getattr(getattr(session, "profile", None), "target", None)
            _check(context is not None and target_id == getattr(controller.settings, "target_id", None),
                   "target_not_found")
    except (KeyError, ValueError, AttributeError) as error:
        raise TaskError("target_not_found", "there is no matching private window") from error
    scope = context.scope
    uid = scope.native_scope_id
    _check(scope.kind.value == "private" and scope.bot_id == bot_id
           and scope.installation_id == runtime.installation_id
           and api._context_role_id(context) == role_id
           and context.actor.principal.native_account_id == uid
           and context.actor.principal.account_id == scope.account_id
           and all(_bounded(v) for v in (uid, scope.platform, scope.account_id, scope.session_id, context.key)))
    persona = bound_persona(api, session, bot_id, role_id)
    _check(persona, "persona_not_resolved")
    owner = scope.account_id
    sid = format_host_session_id(controller, scope)
    verify = getattr(application, "private_account_link_active_binding", None)
    if callable(verify):
        active = verify({"platform": scope.platform, "account_id": scope.account_id,
                         "native_account_id": uid, "bot_id": bot_id})
        _check(isinstance(active, dict) and active.get("ok") is True
               and active.get("role_id") == role_id and active.get("session_id") == sid
               and active.get("scope_key") == scope.key and active.get("target_id") == target_id
               and active.get("role_binding_revision") == context.role_binding.revision)
        owner = active.get("owner_bot_id")
    else:
        _check(not getattr(controller, "_multi_host", False), "target_not_found")
    _check(_bounded(owner) and owner != "self", "owner_not_resolved")
    identity = {
        "account_id": scope.account_id, "user_id": uid, "role_id": role_id,
        "window_id": context.key, "platform": scope.platform, "session_id": sid,
        "bot_id": bot_id, "owner_bot_id": owner, "persona_id": persona,
    }
    return identity, {"session": session, "application": application, "runtime": runtime,
                      "context": context, "scope_key": scope.key, "scope": "private", **identity}


def _collect_activity_lease_candidates(api, *, probe_users: tuple[str, ...] = (), role_id: str = "") -> list[dict]:
    controller = api.controller
    authority = getattr(controller, "authority", None)
    candidates: list[dict] = []
    seen: set[tuple[str, str, str]] = set()

    def _add(item: dict) -> None:
        key = (str(item.get("window_id") or ""), str(item.get("role_id") or ""), str(item.get("user_id") or ""))
        if key in seen:
            return
        seen.add(key)
        candidates.append(item)

    if authority is not None:
        settings = getattr(controller, "settings", None)
        raw_targets = getattr(settings, "all_targets", None)
        if raw_targets is None:
            raw_targets = getattr(settings, "targets", ()) or ()
        raw_personas = getattr(settings, "personas", ()) or ()
        session = getattr(controller, "session", None)
        projected = getattr(getattr(session, "bridge", None), "personas", {})
        projected_items = projected.values() if isinstance(projected, dict) else (projected or ())

        for target in raw_targets:
            if getattr(target, "group_id", None):
                continue
            participant_id = getattr(target, "participant_id", None)
            target_id = getattr(target, "target_id", None)
            bot_id = getattr(target, "bot_id", None)
            if participant_id in (None, "", "*") or not _bounded(target_id) or not _bounded(bot_id):
                continue
            cand_roles: list[str] = []
            for p in raw_personas:
                if getattr(p, "bot_id", None) == bot_id:
                    rid = getattr(p, "role_id", None)
                    if _bounded(rid) and rid not in cand_roles:
                        cand_roles.append(rid)
            for p in projected_items:
                if getattr(p, "bot_id", None) == bot_id:
                    rid = getattr(getattr(p, "role", None), "subject_id", None)
                    if _bounded(rid) and rid not in cand_roles:
                        cand_roles.append(rid)
            if role_id and _bounded(role_id) and role_id not in cand_roles:
                cand_roles.append(role_id)
            for cand_role in cand_roles:
                try:
                    identity, resolved = private_window(
                        api,
                        {"target_id": target_id, "bot_id": bot_id, "role_id": cand_role},
                    )
                except TaskError:
                    continue
                _add({**resolved, **identity})
        return candidates

    resolved_session, resolved_app, resolved_runtime, raw_contexts = api._collect_all_private_targets(
        probe_users=probe_users,
    )
    for cand in raw_contexts:
        uid = api._context_user_id(cand)
        if not uid:
            continue
        _add({
            "session": resolved_session,
            "application": resolved_app,
            "runtime": resolved_runtime,
            "context": cand,
            "scope": "private",
            "user_id": uid,
            "account_id": api._context_account_id(cand),
            "role_id": api._context_role_id(cand),
            "window_id": api._context_window_id(cand),
            "scope_key": api._context_scope_key(cand),
            "platform": api._context_platform_id(cand),
        })
    return candidates


def resolve_activity_lease_target(
    api,
    entry,
    *,
    user_id="",
    account_id="",
    role_id="",
    window_id="",
    platform_id="",
):
    """Resolve a live private target for low-risk ``activity_lease.manage`` calls.

    Decoupled from private-data ``WINDOW_CAPABILITIES`` so tool plugins declaring only
    ``activity_lease.manage`` can signal active collaboration without triggering private-data
    review prompts, while still enforcing live ``plugin_active`` verification and fail-closed
    target matching (zero private content exposure, zero user enumeration).
    """
    _check(entry.plugin is not None and entry.plugin_id == entry.extension_id, "host_account_grant_required")
    _check(plugin_active(api.controller, entry.plugin_id, entry.plugin), "unregistered_extension")
    _check(_ACTIVITY_LEASE_CAPABILITY in getattr(entry, "capabilities", ()), "capability_denied")

    req_user = user_id.strip() if isinstance(user_id, str) else ("" if user_id is None else None)
    req_account = account_id.strip() if isinstance(account_id, str) else ("" if account_id is None else None)
    req_role = role_id.strip() if isinstance(role_id, str) else ("" if role_id is None else None)
    req_window = window_id.strip() if isinstance(window_id, str) else ("" if window_id is None else None)
    req_platform = platform_id.strip() if isinstance(platform_id, str) else ("" if platform_id is None else None)
    _check(
        all(v == "" or _bounded(v) for v in (req_user, req_account, req_role, req_window, req_platform)),
        "invalid_target_id",
    )
    if not (req_user or req_account or req_window):
        raise TaskError(
            "role_not_found" if req_role else "target_not_found",
            "activity lease requires an explicit private user, account or window selector",
        )

    probe_ids = tuple(dict.fromkeys(v for v in (req_user, req_account) if v))
    candidates = _collect_activity_lease_candidates(api, probe_users=probe_ids, role_id=req_role)
    if not candidates:
        raise TaskError("target_not_found", "there is no matching private window")

    filtered = list(candidates)
    if req_user:
        filtered = [c for c in filtered if c.get("user_id") == req_user]
        if not filtered:
            raise TaskError("target_not_found", "there is no matching private window")
    if req_account:
        if req_user:
            acct_matches = [
                c for c in filtered
                if c.get("account_id") == req_account or c.get("user_id") == req_account
            ]
        else:
            acct_matches = [c for c in filtered if c.get("user_id") == req_account]
            if not acct_matches:
                acct_matches = [c for c in filtered if c.get("account_id") == req_account]
        if not acct_matches:
            raise TaskError("target_not_found", "there is no matching private window")
        filtered = acct_matches
    if req_platform:
        filtered = [c for c in filtered if c.get("platform") == req_platform]
        if not filtered:
            raise TaskError("target_not_found", "there is no matching private window")
    if req_window:
        filtered = [
            c for c in filtered
            if req_window in (c.get("window_id"), c.get("scope_key"))
        ]
        if not filtered:
            raise TaskError("target_not_found", "there is no matching private window")
    if req_role:
        filtered = [c for c in filtered if c.get("role_id") == req_role]
        if not filtered:
            raise TaskError("role_not_found", "there is no matching role for this private window")

    unique_users = {c.get("user_id") or "" for c in filtered if c.get("user_id")}
    _check(len(unique_users) == 1, "ambiguous_target")
    resolved_user = next(iter(unique_users))

    if len(filtered) == 1:
        chosen = filtered[0]
        return {
            **chosen,
            "entry": entry,
            "authorization_version": "",
            "lease_only": True,
        }

    unique_roles = {c.get("role_id") or "" for c in filtered if c.get("role_id")}
    resolved_role = next(iter(unique_roles)) if len(unique_roles) == 1 else ""
    first = filtered[0]
    return {
        "session": first.get("session"),
        "application": first.get("application"),
        "runtime": first.get("runtime"),
        "context": None,
        "scope": "private",
        "user_id": resolved_user,
        "account_id": "",
        "role_id": resolved_role,
        "window_id": "",
        "scope_key": "",
        "platform": first.get("platform") or "",
        "entry": entry,
        "authorization_version": "",
        "lease_only": True,
    }


class WindowGrants:
    """Store only the selection, bound identity digest, capabilities and revision."""

    def __init__(self, api):
        self.api = api
        self.runtime = getattr(api.controller, "runtime", None)
        _check(self.runtime is not None, "target_not_found")
        self.registry = api.extension_bus.extensions

    def _plugins(self):
        entries = {}
        for item in self.registry.list_extensions():
            entry = self.registry.get(item["extension_id"])
            if (entry is not None and item["active"] and entry.plugin_id == entry.extension_id
                    and plugin_active(self.api.controller, entry.plugin_id, entry.plugin)):
                entries[entry.extension_id] = entry
        return entries

    def _rows(self, plugin_id=""):
        prefix = _PREFIX + (plugin_id + ":" if plugin_id else "")
        rows = self.runtime.read_all(
            "SELECT key,value FROM runtime_metadata WHERE key >= ? AND key < ?",
            (prefix, prefix[:-1] + ";"),
        )
        return {row["key"]: json.loads(row["value"]) for row in rows}

    def _entry_view(self, plugin_id, identity_hash, entry, saved):
        same_window = saved.get("identity") == identity_hash
        reviewed = same_window and saved.get("grant_source") != "auto_default"
        enabled = sorted(_canonical_window_caps(saved.get("capabilities", [])) & WINDOW_CAPABILITIES) if reviewed else []
        requested = sorted(_canonical_window_caps(entry.capabilities) & WINDOW_CAPABILITIES) if entry else []
        recommended = sorted(DEFAULT_SYNC_CAPABILITIES & set(requested))
        meta = _resolve_plugin_metadata(self.api.controller, plugin_id)
        explicit_name = (
            _clean_plugin_text(
                getattr(entry, "display_name", None),
                _MAX_PLUGIN_DISPLAY_NAME_CHARS,
                first_line_only=True,
            )
            if entry is not None
            else ""
        )
        saved_name = _clean_plugin_text(
            saved.get("display_name"),
            _MAX_PLUGIN_DISPLAY_NAME_CHARS,
            first_line_only=True,
        )
        display_name = explicit_name or meta["display_name"] or saved_name or plugin_id
        needs_review = bool(entry is not None and requested and not reviewed)
        return {
            "extension_id": plugin_id,
            "display_name": display_name,
            "description": meta["description"],
            "connected": entry is not None,
            "requested": requested,
            "granted": enabled,
            "previous_window": bool(saved.get("capabilities") and not same_window),
            "recommended": recommended,
            "needs_review": needs_review,
            "edit_token": digest([identity_hash, plugin_id, entry.token if entry else None, saved]),
        }

    def dashboard(self, selection):
        identity, _ = private_window(self.api, selection)
        context_key = digest(identity)
        entries = self._plugins()
        rows = {row["plugin_id"]: row for row in self._rows().values() if row["selection"] == selection}
        extensions = []
        for name in sorted(entries.keys() | rows.keys()):
            saved = rows.get(name, {})
            view = self._entry_view(name, context_key, entries.get(name), saved)
            if view["requested"] or saved.get("capabilities"):
                extensions.append(view)
        return {
            "context_key": context_key,
            "extensions": extensions,
            "pending_count": sum(1 for item in extensions if item["needs_review"]),
            "services": ServiceGrants(self.api).list_services(),
        }

    def update(self, selection, *, extension_id, capabilities, context_key, edit_token):
        _check(_bounded(extension_id) and type(capabilities) is list
               and all(_bounded(c) for c in capabilities), "invalid_permissions")
        canon_caps = [canonical_window_capability(c) for c in capabilities]
        _check(len(canon_caps) <= len(WINDOW_CAPABILITIES)
               and len(canon_caps) == len(set(canon_caps))
               and set(canon_caps) <= WINDOW_CAPABILITIES, "invalid_permissions")
        entry = self._plugins().get(extension_id)
        key = _key(extension_id, selection)
        sorted_caps = sorted(canon_caps)
        with self.runtime.transaction() as connection:
            identity, _ = private_window(self.api, selection)
            _check(context_key == digest(identity))
            row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key,)).fetchone()
            saved = json.loads(row["value"]) if row else {}
            view = self._entry_view(extension_id, context_key, entry, saved)
            _check(view["edit_token"] == edit_token)
            _check((entry is not None or saved) and set(sorted_caps) <= set(view["requested"]),
                   "capability_denied")
            # Keep the revocation revision. A stale editor opened before an entire grant/revoke
            # cycle must never see the original empty version become current again.
            meta = _resolve_plugin_metadata(self.api.controller, extension_id)
            explicit_name = (
                _clean_plugin_text(
                    getattr(entry, "display_name", None),
                    _MAX_PLUGIN_DISPLAY_NAME_CHARS,
                    first_line_only=True,
                )
                if entry is not None
                else ""
            )
            saved_name = _clean_plugin_text(
                saved.get("display_name"),
                _MAX_PLUGIN_DISPLAY_NAME_CHARS,
                first_line_only=True,
            )
            updated = {
                "selection": selection,
                "identity": context_key,
                "plugin_id": extension_id,
                "display_name": explicit_name or meta["display_name"] or saved_name,
                "capabilities": sorted_caps,
                "version": secrets.token_hex(16),
                "grant_source": "manual",
            }
            connection.execute(
                "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, encode(updated)),
            )
        if "external_state.write" not in sorted_caps:
            self.api.extension_bus.clear_external_state(
                window_id=identity["window_id"], owner_extension_id=extension_id,
            )
        contribs = getattr(self.api, "_contributions", None)
        if contribs is not None and sorted_caps:
            granted_set = set(sorted_caps)
            try:
                for rec in list(contribs.list_diagnostics(extension_id=extension_id)):
                    if not isinstance(rec, dict) or rec.get("status") != "needs_authorization":
                        continue
                    code = str(rec.get("code") or "")
                    if code not in (
                        "account_not_authorized",
                        "capability_denied",
                        "authorization_changed",
                        "missing_window_authorization",
                    ):
                        continue
                    missing = [c for c in (rec.get("missing_capabilities") or ()) if c]
                    if (missing and set(missing) <= granted_set) or (
                        not missing and view["requested"] and set(view["requested"]) <= granted_set
                    ):
                        contribs.clear_diagnostic(extension_id, method_name=str(rec.get("method_name") or ""))
            except Exception:
                pass
        self.api.emit_event_nowait(EXTENSION_PERMISSIONS_CHANGED_TOPIC, {"extension_id": extension_id})
        return self.dashboard(selection)

    def resolve(self, entry, *, capability="", version="", **ids):
        _check(entry.plugin is not None and entry.plugin_id == entry.extension_id, "host_account_grant_required")
        _check(plugin_active(self.api.controller, entry.plugin_id, entry.plugin), "unregistered_extension")
        _check(all(v == "" or _bounded(v) for v in ids.values()), "invalid_target_id")
        rows = self._rows(entry.extension_id)
        matches = []
        stale = False
        for row in rows.values():
            if row.get("grant_source") == "auto_default":
                continue
            if not row.get("capabilities") or row["plugin_id"] != entry.extension_id or (
                    version and row["version"] != version):
                continue
            if ids.get("role_id") and ids["role_id"] != row["selection"]["role_id"]:
                continue
            try:
                identity, resolved = private_window(self.api, row["selection"])
            except TaskError:
                stale = True
                continue
            if row["identity"] != digest(identity):
                stale = True
                continue
            if any(value and identity.get(key) != value for key, value in ids.items()):
                continue
            allowed = _canonical_window_caps(entry.capabilities) & WINDOW_CAPABILITIES & _canonical_window_caps(row["capabilities"])
            if allowed:
                matches.append((identity, resolved, row["version"], sorted(allowed)))
        _check(matches, "authorization_changed" if version or stale else "account_not_authorized")
        _check(len(matches) == 1, "ambiguous_target")
        identity, resolved, current, allowed = matches[0]
        if capability:
            canon_cap = canonical_window_capability(capability)
            _check(version == current)
            _check(canon_cap in allowed, "capability_denied")
        receipt = {**identity, "authorization_version": current, "capabilities": allowed}
        return {**resolved, "entry": entry, "authorization_version": current}, receipt

    def has_authorized_window(
        self,
        entry,
        *,
        capability: str = "",
        account_id: str = "",
        bot_account_id: str = "",
        role_id: str = "",
        window_ids: tuple[str, ...] = (),
        require_account: bool = True,
    ) -> bool:
        """Return True when at least one active, manual WindowGrant matches *entry* and *capability*.

        Security invariants:
        - When ``require_account`` is True, a non-empty target ``account_id``
          (matching the window's private ``user_id``) is mandatory; wildcard
          authorization across arbitrary users is strictly refused.
        - ``account_id`` matches strictly against ``identity["user_id"]`` and
          never against the bot's own platform ``identity["account_id"]``.
        """
        if entry is None or entry.plugin is None or entry.plugin_id != entry.extension_id:
            return False
        if not plugin_active(self.api.controller, entry.plugin_id, entry.plugin):
            return False
        canon_cap = canonical_window_capability(capability) if capability else ""
        if canon_cap and canon_cap not in (_canonical_window_caps(entry.capabilities) & WINDOW_CAPABILITIES):
            return False
        clean_account = str(account_id or "").strip()
        clean_bot_account = str(bot_account_id or "").strip()
        if require_account and not clean_account:
            return False
        clean_role = str(role_id or "").strip()
        wanted_windows = {str(w).strip() for w in (window_ids or ()) if str(w).strip()}
        for row in self._rows(entry.extension_id).values():
            if row.get("grant_source") == "auto_default":
                continue
            if not row.get("capabilities") or row.get("plugin_id") != entry.extension_id:
                continue
            if clean_role and clean_role != row.get("selection", {}).get("role_id"):
                continue
            try:
                identity, resolved = private_window(self.api, row["selection"])
            except TaskError:
                continue
            if row.get("identity") != digest(identity):
                continue
            if clean_account and identity.get("user_id") != clean_account:
                continue
            if clean_bot_account and identity.get("account_id") != clean_bot_account:
                continue
            if wanted_windows:
                resolved_ctx = resolved.get("context") if isinstance(resolved, dict) else None
                window_candidates = {
                    str(identity.get("window_id") or "").strip(),
                    str(identity.get("session_id") or "").strip(),
                    str(getattr(resolved_ctx, "key", "") or "").strip(),
                    str(getattr(getattr(resolved_ctx, "scope", None), "key", "") or "").strip(),
                }
                window_candidates.discard("")
                if not (wanted_windows & window_candidates):
                    continue
            allowed = (
                _canonical_window_caps(entry.capabilities)
                & WINDOW_CAPABILITIES
                & _canonical_window_caps(row["capabilities"])
            )
            if not allowed:
                continue
            if canon_cap and canon_cap not in allowed:
                continue
            return True
        return False

    def permits_memory_sync(self, payload):
        """Recheck a forwarded identity without passing credentials to the memory plugin."""
        fields = ("account_id", "user_id", "role_id", "window_id", "platform",
                  "session_id", "owner_bot_id", "persona_id")
        if not isinstance(payload, dict) or not all(
            _bounded(payload.get(k)) for k in (*fields, "extension_id", "authorization_version")
        ):
            return False
        entry, _ = self.registry._active_entry(payload["extension_id"])
        if entry is None or payload.get("bot_id", payload["owner_bot_id"]) != payload["owner_bot_id"]:
            return False
        self.resolve(entry, capability="memory.sync", version=payload["authorization_version"],
                     **{field: payload[field] for field in fields})
        return True


class ServiceGrants:
    """Host-level enable/disable grants for stateless utility service providers.

    Unlike ``WindowGrants`` (strictly fail-closed for private chat data), active
    stateless utility services (e.g. ``web.fetch_article``, ``audio.transcribe``)
    default to enabled once installed and can be toggled off/on instantly with
    persistence in ``runtime_metadata`` under ``cep.service.v1:*``.
    """

    def __init__(self, api):
        self.api = api
        self.controller = getattr(api, "controller", None)
        self.runtime = getattr(self.controller, "runtime", None)
        self.registry = api.extension_bus.service_providers

    def _memory_store(self) -> dict[str, dict]:
        if self.controller is None:
            return {}
        store = getattr(self.controller, "_cep_service_grants_memory", None)
        if not isinstance(store, dict):
            store = {}
            try:
                setattr(self.controller, "_cep_service_grants_memory", store)
            except Exception:
                pass
        return store

    def _read_saved(self, service_type: str, provider_id: str) -> dict | None:
        key = _service_key(service_type, provider_id)
        if self.runtime is not None:
            try:
                row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (key,))
            except Exception:
                row = None
            if row is not None:
                try:
                    doc = json.loads(row["value"])
                    if isinstance(doc, dict):
                        return doc
                except (TypeError, ValueError, json.JSONDecodeError):
                    return None
        cached = self._memory_store().get(key)
        return dict(cached) if isinstance(cached, dict) else None

    def _all_saved(self) -> dict[tuple[str, str], dict]:
        saved: dict[tuple[str, str], dict] = {}
        for doc in self._memory_store().values():
            if isinstance(doc, dict) and doc.get("service_type") and doc.get("provider_id"):
                saved[(str(doc["service_type"]), str(doc["provider_id"]))] = doc
        if self.runtime is not None:
            try:
                rows = self.runtime.read_all(
                    "SELECT key,value FROM runtime_metadata WHERE key >= ? AND key < ?",
                    (_SERVICE_PREFIX, _SERVICE_PREFIX[:-1] + ";"),
                )
            except Exception:
                rows = ()
            for row in rows:
                try:
                    doc = json.loads(row["value"])
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
                if isinstance(doc, dict) and doc.get("service_type") and doc.get("provider_id"):
                    saved[(str(doc["service_type"]), str(doc["provider_id"]))] = doc
        return saved

    def is_service_enabled(self, service_type: str, provider_id: str) -> bool:
        from .extension_bus import ALLOWED_SERVICE_TYPES

        if service_type not in ALLOWED_SERVICE_TYPES or not _bounded(provider_id):
            return False
        doc = self._read_saved(service_type, provider_id)
        if doc is None:
            return True
        return bool(doc.get("enabled", True))

    def set_service_enabled(self, service_type: str, provider_id: str, enabled: bool) -> dict:
        from .extension_bus import ALLOWED_SERVICE_TYPES

        _check(service_type in ALLOWED_SERVICE_TYPES and _bounded(provider_id) and type(enabled) is bool,
               "invalid_service_request")
        key = _service_key(service_type, provider_id)
        existing_saved = self._read_saved(service_type, provider_id) or {}
        live_entry = self.registry.get_entry(service_type, provider_id) if hasattr(self.registry, "get_entry") else None
        plugin_id = str(getattr(live_entry, "plugin_id", "") or existing_saved.get("plugin_id") or "")
        meta = _resolve_plugin_metadata(self.controller, plugin_id) if plugin_id else {"display_name": "", "description": ""}
        explicit_name = (
            _clean_plugin_text(
                getattr(live_entry, "explicit_display_name", None),
                _MAX_PLUGIN_DISPLAY_NAME_CHARS,
                first_line_only=True,
            )
            if live_entry is not None
            else ""
        )
        saved_name = _clean_plugin_text(
            existing_saved.get("display_name"),
            _MAX_PLUGIN_DISPLAY_NAME_CHARS,
            first_line_only=True,
        )
        persisted_name = explicit_name or meta["display_name"] or saved_name
        doc = {
            "service_type": service_type,
            "provider_id": provider_id,
            "enabled": enabled,
            "version": secrets.token_hex(12),
        }
        if plugin_id:
            doc["plugin_id"] = plugin_id
        if persisted_name:
            doc["display_name"] = persisted_name
        if self.runtime is not None:
            with self.runtime.transaction() as connection:
                connection.execute(
                    "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, encode(doc)),
                )
        self._memory_store()[key] = dict(doc)
        try:
            self.api.extension_bus.capability_panels.invalidate_cache()
        except Exception:
            pass
        try:
            self.api.emit_event_nowait(
                EXTENSION_PERMISSIONS_CHANGED_TOPIC,
                {"kind": "service", "service_type": service_type, "provider_id": provider_id, "enabled": enabled},
            )
        except Exception:
            pass
        services = self.list_services(service_type)
        matched = next(
            (item for item in services if item["service_type"] == service_type and item["provider_id"] == provider_id),
            None,
        )
        if matched is not None:
            return matched
        return {
            "service_type": service_type,
            "provider_id": provider_id,
            "plugin_id": plugin_id,
            "display_name": persisted_name or plugin_id or provider_id,
            "description": meta["description"],
            "priority": 0,
            "enabled": enabled,
            "active": False,
            "metadata": {},
        }

    def list_services(self, service_type: str | None = None) -> list[dict]:
        if not self.registry.has_providers(service_type):
            return []
        providers = self.registry.list_providers(service_type)
        if not providers:
            return []
        saved = self._all_saved()
        result: list[dict] = []
        for item in providers:
            key = (item["service_type"], item["provider_id"])
            row = saved.get(key)
            enabled = True if row is None else bool(row.get("enabled", True))
            plugin_id = str(item.get("plugin_id") or "")
            live_entry = (
                self.registry.get_entry(item["service_type"], item["provider_id"])
                if hasattr(self.registry, "get_entry")
                else None
            )
            explicit_name = (
                _clean_plugin_text(
                    getattr(live_entry, "explicit_display_name", None),
                    _MAX_PLUGIN_DISPLAY_NAME_CHARS,
                    first_line_only=True,
                )
                if live_entry is not None
                else ""
            )
            meta = _resolve_plugin_metadata(self.controller, plugin_id)
            saved_name = (
                _clean_plugin_text(
                    row.get("display_name"),
                    _MAX_PLUGIN_DISPLAY_NAME_CHARS,
                    first_line_only=True,
                )
                if isinstance(row, dict)
                else ""
            )
            display_name = (
                explicit_name
                or meta["display_name"]
                or saved_name
                or plugin_id
                or item["provider_id"]
            )
            description = meta["description"] or _clean_plugin_text(
                item.get("description"),
                _MAX_PLUGIN_DESCRIPTION_CHARS,
                first_line_only=True,
            )
            result.append({
                "service_type": item["service_type"],
                "provider_id": item["provider_id"],
                "plugin_id": plugin_id,
                "display_name": display_name,
                "description": description,
                "priority": item["priority"],
                "enabled": enabled,
                "active": bool(item["active"]),
                "metadata": dict(item.get("metadata") or {}),
            })
        return result

    def services_for_panel(self, entry) -> list[dict]:
        service_types = tuple(getattr(entry, "service_types", ()) or ())
        if not service_types or not self.registry.has_providers():
            return []
        plugin_id = str(getattr(entry, "plugin_id", "") or "")
        allowed_types = set(service_types)
        return [
            item
            for item in self.list_services()
            if item["service_type"] in allowed_types
            and (not plugin_id or item["plugin_id"] == plugin_id)
        ]
