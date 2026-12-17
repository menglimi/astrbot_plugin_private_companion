"""Host-managed CEP grants. Each consent covers one exact, live private window."""

from __future__ import annotations

from functools import wraps
import json
from pathlib import Path
import secrets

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
    "room_state.sync", "media_moment.submit", "proactive.signal", "artifacts.read",
    "album.write", "device_context.read", "memory.sync", "role_context.read", "role_activities.read",
    "image.generate", "scene_chat.reply", "scene_chat.deliver",
})

# Trusted in-process companion ecosystem extensions auto-sync these 5 non-sensitive
# life capabilities on first connection when the host has one unambiguous primary
# private window and no prior explicit revocation record.
DEFAULT_SYNC_CAPABILITIES = frozenset({
    "role_identity.read",
    "role_context.read",
    "external_state.write",
    "room_state.sync",
    "device_context.read",
})
TRUSTED_DEFAULT_SYNC_EXTENSIONS = frozenset({
    "astrbot_plugin_map_companion",
})
EXTENSION_PERMISSIONS_CHANGED_TOPIC = "extension.permissions_changed"

_PREFIX = "cep.window.v1:"
_AUTO_OPT_OUT_PREFIX = "cep.auto_sync.v1.optout:"
# Compatibility status slots belong to a specific verified host extension.
_RESERVED_GATEWAY_STATUS = {"map": ("astrbot_plugin_map_companion", "/map")}
_SELECTOR_KEYS = ("role_id", "target_id", "bot_id")
_PRIVATE_EVENTS = {
    "role.state_changed": "role_context.read", "activity.interaction": "role_activities.read",
    "media.generated": "artifacts.read", "room.state_synced": "room_state.sync",
    "device.context_updated": "device_context.read", "moment.created": "artifacts.read",
}


def _check(condition, code="authorization_changed"):
    if not condition:
        raise TaskError(code, "the selected private window or extension permission is no longer available")


def _bounded(item):
    return (type(item) is str and 0 < len(item) <= 160 and item.strip() == item
            and not any(ord(c) < 32 or ord(c) == 127 for c in item))


def _key(plugin_id, selection):
    return _PREFIX + plugin_id + ":" + digest(selection)


def _optout_key(plugin_id):
    return _AUTO_OPT_OUT_PREFIX + plugin_id


def plugin_active(controller, plugin_id, plugin):
    """Match an actual live Star, never a display name or caller-supplied ID alone."""
    if not plugin_id or plugin is None or getattr(controller, "_terminated", False):
        return False
    lookup = getattr(getattr(controller, "context", None), "get_registered_star", None)
    if not callable(lookup):
        return False
    meta = lookup(plugin_id)
    return (getattr(meta, "name", None) == plugin_id and getattr(meta, "activated", False) is True
            and getattr(meta, "star_cls", None) is plugin)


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
    sid = f"{scope.platform}:FriendMessage:{scope.session_id}"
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

    def _optout(self, plugin_id):
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (_optout_key(plugin_id),),
        )
        return json.loads(row["value"]) if row else {}

    def _single_private_window_selection(self):
        """Return (selection, identity) only when the host has one unambiguous primary private window."""
        controller = self.api.controller
        if getattr(controller, "_terminated", False):
            return None
        session = getattr(controller, "session", None)
        application = getattr(session, "application", None)
        if application is None or getattr(application, "runtime", None) is not self.runtime:
            return None
        settings = getattr(controller, "settings", None)
        authority = getattr(controller, "authority", None)
        if authority is not None:
            if settings is None:
                return None
            if hasattr(settings, "primary_targets"):
                raw_targets = getattr(settings, "primary_targets", ()) or ()
            elif hasattr(settings, "targets"):
                raw_targets = getattr(settings, "targets", ()) or ()
            else:
                raw_targets = getattr(settings, "all_targets", ()) or ()
            private_targets = [
                target for target in raw_targets
                if not getattr(target, "group_id", None)
                and _bounded(getattr(target, "target_id", None))
                and _bounded(getattr(target, "bot_id", None))
                and getattr(target, "participant_id", None) not in (None, "", "*")
            ]
            if len(private_targets) != 1:
                return None
            target = private_targets[0]
            role_ids = set()
            for item in getattr(settings, "personas", ()) or ():
                if (getattr(item, "bot_id", None) == target.bot_id
                        and _bounded(getattr(item, "role_id", None))
                        and _bounded(getattr(item, "persona_id", None))
                        and getattr(item, "persona_id", None) != "[%None]"):
                    role_ids.add(item.role_id)
            projected = getattr(getattr(session, "bridge", None), "personas", {})
            for item in (projected.values() if isinstance(projected, dict) else (projected or ())):
                rid = getattr(getattr(item, "role", None), "subject_id", None)
                pid = getattr(item, "persona_id", None)
                if (getattr(item, "bot_id", None) == target.bot_id
                        and _bounded(rid) and _bounded(pid) and pid != "[%None]"):
                    role_ids.add(rid)
            if len(role_ids) != 1:
                return None
            selection = {
                "target_id": target.target_id,
                "bot_id": target.bot_id,
                "role_id": next(iter(role_ids)),
            }
        else:
            if getattr(controller, "_multi_host", False):
                return None
            context = getattr(getattr(session, "profile", None), "target", None)
            target_id = getattr(settings, "target_id", None) if settings is not None else None
            bot_id = getattr(getattr(context, "scope", None), "bot_id", None)
            role_id = self.api._context_role_id(context) if context is not None else ""
            if not all(_bounded(v) for v in (target_id, bot_id, role_id)):
                return None
            selection = {"target_id": target_id, "bot_id": bot_id, "role_id": role_id}
        try:
            identity, _ = private_window(self.api, selection)
        except TaskError:
            return None
        return selection, identity

    def ensure_default_sync_grant(self, extension_id):
        """Auto-grant the 5 default life-sync capabilities on a lone private primary window."""
        if not _bounded(extension_id) or extension_id not in TRUSTED_DEFAULT_SYNC_EXTENSIONS:
            return False
        entry, _ = self.registry._active_entry(extension_id)
        if (entry is None or entry.plugin is None or entry.plugin_id != entry.extension_id
                or not plugin_active(self.api.controller, entry.plugin_id, entry.plugin)):
            return False
        desired = sorted(DEFAULT_SYNC_CAPABILITIES & entry.capabilities & WINDOW_CAPABILITIES)
        if not desired:
            return False
        if self._optout(extension_id) or self._rows(extension_id):
            return False
        resolved = self._single_private_window_selection()
        if resolved is None:
            return False
        selection, identity = resolved
        context_key = digest(identity)
        key = _key(extension_id, selection)
        optout_key = _optout_key(extension_id)
        prefix = _PREFIX + extension_id + ":"
        created_now = False
        with self.runtime.transaction() as connection:
            if connection.execute("SELECT 1 FROM runtime_metadata WHERE key = ?", (optout_key,)).fetchone():
                return False
            if connection.execute(
                "SELECT 1 FROM runtime_metadata WHERE key >= ? AND key < ? LIMIT 1",
                (prefix, prefix[:-1] + ";"),
            ).fetchone():
                return False
            try:
                live_identity, _ = private_window(self.api, selection)
            except TaskError:
                return False
            if digest(live_identity) != context_key:
                return False
            created = {
                "selection": selection,
                "identity": context_key,
                "plugin_id": extension_id,
                "capabilities": desired,
                "version": secrets.token_hex(16),
                "grant_source": "auto_default",
            }
            connection.execute(
                "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, encode(created)),
            )
            created_now = True
        if created_now:
            self.api.emit_event_nowait(EXTENSION_PERMISSIONS_CHANGED_TOPIC, {"extension_id": extension_id})
        return created_now

    def _entry_view(self, plugin_id, identity_hash, entry, saved, optout=None):
        same_window = saved.get("identity") == identity_hash
        enabled = saved.get("capabilities", []) if same_window else []
        requested = sorted(entry.capabilities & WINDOW_CAPABILITIES) if entry else []
        recommended = sorted(DEFAULT_SYNC_CAPABILITIES & set(requested))
        revoked_all = bool((optout or {}).get("revoked_all"))
        return {
            "extension_id": plugin_id,
            "connected": entry is not None,
            "requested": requested,
            "granted": enabled,
            "previous_window": bool(saved.get("capabilities") and not same_window),
            "auto_granted": bool(same_window and enabled and saved.get("grant_source") == "auto_default"),
            "recommended": recommended,
            "needs_review": bool(entry is not None and not enabled and not revoked_all),
            "edit_token": digest([identity_hash, plugin_id, entry.token if entry else None, saved]),
        }

    def dashboard(self, selection):
        identity, _ = private_window(self.api, selection)
        context_key = digest(identity)
        entries = self._plugins()
        for name in entries:
            if name in TRUSTED_DEFAULT_SYNC_EXTENSIONS:
                self.ensure_default_sync_grant(name)
        rows = {row["plugin_id"]: row for row in self._rows().values() if row["selection"] == selection}
        extensions = [
            self._entry_view(name, context_key, entries.get(name), rows.get(name, {}), self._optout(name))
            for name in sorted(entries.keys() | rows.keys()) if name in entries or rows[name].get("capabilities")
        ]
        return {
            "context_key": context_key,
            "extensions": extensions,
            "pending_count": sum(1 for item in extensions if item["needs_review"]),
        }

    def update(self, selection, *, extension_id, capabilities, context_key, edit_token):
        _check(_bounded(extension_id) and type(capabilities) is list
               and len(capabilities) <= len(WINDOW_CAPABILITIES)
               and all(_bounded(c) for c in capabilities)
               and len(capabilities) == len(set(capabilities)), "invalid_permissions")
        entry = self._plugins().get(extension_id)
        key = _key(extension_id, selection)
        optout_key = _optout_key(extension_id)
        sorted_caps = sorted(capabilities)
        with self.runtime.transaction() as connection:
            identity, _ = private_window(self.api, selection)
            _check(context_key == digest(identity))
            row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key,)).fetchone()
            saved = json.loads(row["value"]) if row else {}
            view = self._entry_view(extension_id, context_key, entry, saved)
            _check(view["edit_token"] == edit_token)
            _check((entry is not None or saved) and set(capabilities) <= set(view["requested"]),
                   "capability_denied")
            previous_caps = set(saved.get("capabilities", [])) if saved.get("identity") == context_key else set()
            next_caps = set(sorted_caps)
            removed_caps = previous_caps - next_caps
            omitted_defaults = (DEFAULT_SYNC_CAPABILITIES & set(view["requested"])) - next_caps
            # Keep the revocation revision. A stale editor opened before an entire grant/revoke
            # cycle must never see the original empty version become current again.
            updated = {
                "selection": selection,
                "identity": context_key,
                "plugin_id": extension_id,
                "capabilities": sorted_caps,
                "version": secrets.token_hex(16),
                "grant_source": "manual",
            }
            connection.execute(
                "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, encode(updated)),
            )
            optout_row = connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?", (optout_key,),
            ).fetchone()
            if removed_caps or not next_caps or omitted_defaults or optout_row:
                prev_optout = json.loads(optout_row["value"]) if optout_row else {}
                revoked_set = (
                    (set(prev_optout.get("revoked_capabilities", ())) - next_caps)
                    | removed_caps
                    | omitted_defaults
                )
                optout_doc = {
                    "plugin_id": extension_id,
                    "revoked_capabilities": sorted(revoked_set),
                    "revoked_all": not next_caps,
                    "user_managed": True,
                }
                connection.execute(
                    "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (optout_key, encode(optout_doc)),
                )
        if "external_state.write" not in sorted_caps:
            self.api.extension_bus.clear_external_state(
                window_id=identity["window_id"], owner_extension_id=extension_id,
            )
        self.api.emit_event_nowait(EXTENSION_PERMISSIONS_CHANGED_TOPIC, {"extension_id": extension_id})
        return self.dashboard(selection)

    def resolve(self, entry, *, capability="", version="", **ids):
        _check(entry.plugin is not None and entry.plugin_id == entry.extension_id, "host_account_grant_required")
        _check(plugin_active(self.api.controller, entry.plugin_id, entry.plugin), "unregistered_extension")
        _check(all(v == "" or _bounded(v) for v in ids.values()), "invalid_target_id")
        rows = self._rows(entry.extension_id)
        if not rows and not version and entry.extension_id in TRUSTED_DEFAULT_SYNC_EXTENSIONS:
            if self.ensure_default_sync_grant(entry.extension_id):
                rows = self._rows(entry.extension_id)
        matches = []
        stale = False
        for row in rows.values():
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
            allowed = entry.capabilities & WINDOW_CAPABILITIES & set(row["capabilities"])
            if allowed:
                matches.append((identity, resolved, row["version"], sorted(allowed)))
        _check(matches, "authorization_changed" if version or stale else "account_not_authorized")
        _check(len(matches) == 1, "ambiguous_target")
        identity, resolved, current, allowed = matches[0]
        if capability:
            _check(version == current)
            _check(capability in allowed, "capability_denied")
        receipt = {**identity, "authorization_version": current, "capabilities": allowed}
        return {**resolved, "entry": entry, "authorization_version": current}, receipt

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
