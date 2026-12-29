"""Unified configuration layer inspection, diffing, safe deletion, and shadowed-window diagnostics.

Covers all five ``ConfigLayer`` variants (``installation``, ``role``,
``relationship``, ``window``, ``scope``) through one transactional service so
operators can inspect overrides, clean up empty ghost targets, and delete
unwanted or orphaned layers with an automatic JSON undo snapshot — without ever
touching chat history, memories, diaries, or media albums.
"""

from __future__ import annotations

from datetime import datetime
import json
from typing import Any

from companion_v2.execution.models import digest
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import (
    OperationRef,
    ScopeKind,
    ScopeRef,
    SubjectKind,
    SubjectRef,
    VersionRef,
    normalize_utc,
)
from companion_v2.identity_policy.models import ResolvedIdentity
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.identity_policy.personas import ConversationRoute, PersonaDirectory
from companion_v2.storage.codec import encode_timestamp
from companion_v2.storage.models import OperationState
from companion_v2.storage.repositories import OperationRepository
from companion_v2.storage.runtime import StorageRuntime

from .models import ConfigLayer, ConfigTarget, ConfigurationError, encode, fingerprint
from .role_settings import RoleSharedSettingsOwner, _scope_summary
from .service import ConfigurationService
from companion_v2.proactive.rhythm_configuration import superseded_legacy_window_contact_fields

LAYER_AUDIT_GROUP = "configuration.layers"
LAYER_AUDIT_OWNER = "configuration.layers"
_IGNORED_LEGACY_REASON = "已被全局/个人设置覆盖，当前不生效"
_LAYER_ORDER = {
    ConfigLayer.INSTALLATION.value: 0,
    ConfigLayer.ROLE.value: 1,
    ConfigLayer.RELATIONSHIP.value: 2,
    ConfigLayer.WINDOW.value: 3,
    ConfigLayer.SCOPE.value: 4,
}


def _require(result: Outcome):
    if result.failure is not None:
        raise ConfigurationError(result.failure.code, result.failure.reason)
    return result.unwrap()


def restore_target(document: dict[str, Any]) -> ConfigTarget | None:
    """Reconstruct a ``ConfigTarget`` from a stored ``configuration_targets.target_json``."""
    if not isinstance(document, dict):
        return None
    try:
        installation_id = str(document["installation_id"])
        layer = ConfigLayer(document["layer"])
    except (KeyError, ValueError, TypeError):
        return None
    role_id = document.get("role_id")
    role = SubjectRef(installation_id, SubjectKind.BOT, str(role_id)) if role_id else None
    bot_id = document.get("bot_id")
    subject_id = document.get("subject_id")
    subject = SubjectRef(installation_id, SubjectKind.HUMAN, str(subject_id)) if subject_id else None
    raw_scope = document.get("scope")
    scope: ScopeRef | None = None
    try:
        if isinstance(raw_scope, dict):
            scope = ScopeRef.restore(raw_scope)
        elif isinstance(raw_scope, list) and len(raw_scope) >= 3:
            scope = ScopeRef(
                installation_id,
                str(raw_scope[0]),
                ScopeKind(raw_scope[1]),
                str(raw_scope[2]),
            )
        return ConfigTarget(
            installation_id=installation_id,
            layer=layer,
            role=role,
            scope=scope,
            bot_id=bot_id,
            subject=subject,
        )
    except Exception:
        return None


def shadowed_window_report_for_group(
    configuration: ConfigurationService,
    target: ConfigTarget,
    group_id: str,
    *,
    current_scope: ScopeRef | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Return ``(shadowed_field_short_names, shadowed_windows)`` for any config group.

    Works for both ``RoleSharedSettingsOwner`` groups and standard sparse groups
    whose fields support ``ConfigLayer.WINDOW`` overrides underneath ``ConfigLayer.ROLE``.
    Wildcard scopes (``native_scope_id == '*'``) are excluded.
    """
    try:
        definitions = configuration.registry.group(group_id)
    except KeyError:
        return [], []
    if not definitions:
        return [], []
    owner = configuration._owners.get(definitions[0].owner_id)
    if isinstance(owner, RoleSharedSettingsOwner):
        return owner.shadowed_window_overrides(target, definitions, current_scope=current_scope)
    if target.role is None or target.layer is not ConfigLayer.ROLE:
        return [], []
    prefix = group_id + "."
    shadowable = {
        field.field_id: field.field_id.removeprefix(prefix)
        for field in definitions
        if ConfigLayer.WINDOW in field.layers and field.field_id.startswith(prefix)
    }
    if not shadowable:
        return [], []
    field_ids = tuple(sorted(shadowable))
    placeholders = ",".join("?" for _ in field_ids)
    rows = configuration.store.read_all(
        f"""SELECT v.field_id, t.target_json
            FROM configuration_values v
            JOIN configuration_targets t USING (target_key)
            WHERE v.field_id IN ({placeholders})
              AND json_extract(t.target_json, '$.installation_id') = ?
              AND json_extract(t.target_json, '$.layer') = 'window'
              AND json_extract(t.target_json, '$.role_id') = ?""",
        (*field_ids, target.installation_id, target.role.subject_id),
    )
    per_window: dict[tuple[str, str], dict[str, Any]] = {}
    all_fields: set[str] = set()
    for row in rows:
        try:
            document = json.loads(row["target_json"])
        except (TypeError, ValueError):
            continue
        scope_kind, native_scope_id, row_bot_id, platform, account_id = _scope_summary(document)
        if not scope_kind or not native_scope_id or native_scope_id == "*":
            continue
        if target.bot_id is not None and row_bot_id is not None and row_bot_id != target.bot_id:
            continue
        short_name = shadowable.get(row["field_id"])
        if not short_name:
            continue
        all_fields.add(short_name)
        is_current = bool(
            current_scope is not None
            and scope_kind == current_scope.kind.value
            and native_scope_id == current_scope.native_scope_id
            and (platform is None or platform == current_scope.platform)
            and (account_id is None or current_scope.account_id is None or account_id == current_scope.account_id)
        )
        bucket = per_window.setdefault(
            (scope_kind, native_scope_id),
            {
                "scope_kind": scope_kind,
                "native_scope_id": native_scope_id,
                "is_current_window": False,
                "fields": set(),
            },
        )
        bucket["is_current_window"] = bucket["is_current_window"] or is_current
        bucket["fields"].add(short_name)
    windows = [
        {
            "scope_kind": item["scope_kind"],
            "native_scope_id": item["native_scope_id"],
            "is_current_window": item["is_current_window"],
            "fields": sorted(item["fields"]),
        }
        for item in per_window.values()
    ]
    windows.sort(key=lambda item: (not item["is_current_window"], item["scope_kind"], item["native_scope_id"]))
    return sorted(all_fields), windows


class ConfigurationLayerService:
    """Inspect, diff, purge, and safely delete configuration layers."""

    def __init__(self, runtime: StorageRuntime, configuration: ConfigurationService) -> None:
        self.runtime = runtime
        self.configuration = configuration
        self.store = configuration.store
        self.policy = ObjectAccessPolicy(runtime)
        self.operations = OperationRepository(self.store)

    def _installation_target(self) -> ConfigTarget:
        return ConfigTarget(self.runtime.installation_id, ConfigLayer.INSTALLATION)

    def _authorize(self, actor: ResolvedIdentity, action: str, now: datetime) -> None:
        install_target = self._installation_target()
        _require(
            self.policy.scope_access(
                actor,
                scope=install_target.authorization_scope,
                action=action,
                observed_at=now,
                core_only=True,
            )
        )

    @staticmethod
    def _selector_window_scope(selector: dict[str, Any]) -> tuple[str, str]:
        """Extract ``(scope_kind, native_scope_id)`` from a stored ``PersonaSelector`` document."""
        sel_kind = str(selector.get("kind") or "")
        if sel_kind == "session":
            return str(selector.get("conversation_kind") or ""), str(selector.get("session_id") or "")
        if sel_kind == "group":
            return ScopeKind.GROUP.value, str(selector.get("group_id") or "")
        # Fallback for legacy/synthetic selector shapes that stored scope_kind/native_scope_id directly.
        return str(selector.get("scope_kind") or ""), str(selector.get("native_scope_id") or "")

    @staticmethod
    def _binding_effective_at(record: dict[str, Any], now: datetime) -> bool:
        """Return whether a stored ``PersonaBinding`` event is active at ``now``."""
        if record.get("revoked_at") or record.get("revoked"):
            return False
        raw_from = record.get("effective_from")
        if isinstance(raw_from, str) and raw_from.strip():
            try:
                eff_from = normalize_utc(datetime.fromisoformat(raw_from), field="effective_from")
                if eff_from > now:
                    return False
            except Exception:
                pass
        raw_until = record.get("effective_until")
        if isinstance(raw_until, str) and raw_until.strip():
            try:
                eff_until = normalize_utc(datetime.fromisoformat(raw_until), field="effective_until")
                if now >= eff_until:
                    return False
            except Exception:
                pass
        return True

    def _active_bindings_index(
        self,
        observed_at: datetime,
    ) -> tuple[set[str], set[tuple[str, str, str]], set[tuple[str, str]]]:
        """Collect active role IDs, bound (role_id, scope_kind, native_scope_id), and concrete routes."""
        active_roles: set[str] = set()
        bound_windows: set[tuple[str, str, str]] = set()
        known_routes: set[tuple[str, str]] = set()
        resolved_window_scopes: set[tuple[str, str]] = set()
        now = normalize_utc(observed_at, field="observed_at")
        try:
            rows = self.runtime.read_all(
                """SELECT scope_kind, native_scope_id, role_id
                   FROM role_bindings WHERE installation_id = ?""",
                (self.runtime.installation_id,),
            )
            for row in rows:
                role_id = str(row["role_id"] or "")
                scope_kind = str(row["scope_kind"] or "")
                native_scope_id = str(row["native_scope_id"] or "")
                if role_id:
                    active_roles.add(role_id)
                if role_id and scope_kind and native_scope_id and native_scope_id != "*":
                    bound_windows.add((role_id, scope_kind, native_scope_id))
                    known_routes.add((scope_kind, native_scope_id))
                    resolved_window_scopes.add((scope_kind, native_scope_id))
        except Exception:
            pass
        directory = PersonaDirectory(self.runtime)
        try:
            route_rows = self.runtime.read_all("SELECT record_json FROM conversation_routes", ())
            for row in route_rows:
                try:
                    record = json.loads(row["record_json"])
                except (TypeError, ValueError):
                    continue
                if not isinstance(record, dict):
                    continue
                scope_doc = record.get("scope")
                if not isinstance(scope_doc, dict) or scope_doc.get("installation_id") != self.runtime.installation_id:
                    continue
                kind = str(scope_doc.get("kind") or "")
                native_id = str(scope_doc.get("native_scope_id") or "")
                try:
                    route = ConversationRoute.restore(record)
                    resolution = directory.resolve(route.scope, observed_at=now)
                except Exception:
                    resolution = None
                if (
                    resolution is not None
                    and resolution.is_success
                    and getattr(resolution.unwrap().selected, "authority", "") == "ephemeral-admin-bypass"
                ):
                    continue
                if kind and native_id and native_id != "*":
                    known_routes.add((kind, native_id))
                if resolution is not None and resolution.is_success:
                    resolved_role = resolution.unwrap().binding.role.subject_id
                    if resolved_role:
                        active_roles.add(resolved_role)
                    if resolved_role and kind and native_id and native_id != "*":
                        bound_windows.add((resolved_role, kind, native_id))
                        resolved_window_scopes.add((kind, native_id))
        except Exception:
            pass
        try:
            events = self.runtime.read_all(
                "SELECT binding_id, revision, record_json FROM persona_binding_events ORDER BY sequence ASC",
                (),
            )
            latest: dict[str, dict[str, Any]] = {}
            for row in events:
                try:
                    record = json.loads(row["record_json"])
                except (TypeError, ValueError):
                    continue
                if isinstance(record, dict):
                    latest[str(row["binding_id"])] = record
            for record in latest.values():
                if record.get("authority") == "ephemeral-admin-bypass":
                    continue
                if not self._binding_effective_at(record, now):
                    continue
                selector = record.get("selector")
                if isinstance(selector, dict):
                    sel_install = selector.get("installation_id")
                    if sel_install and sel_install != self.runtime.installation_id:
                        continue
                role_id = ""
                persona = record.get("persona") or record.get("role")
                if isinstance(persona, dict):
                    role_id = str(persona.get("subject_id") or persona.get("persona_id") or "")
                elif isinstance(persona, str):
                    role_id = persona
                elif record.get("role_id"):
                    role_id = str(record["role_id"])
                if role_id:
                    active_roles.add(role_id)
                if isinstance(selector, dict) and role_id:
                    sk, nid = self._selector_window_scope(selector)
                    if sk and nid and nid != "*":
                        known_routes.add((sk, nid))
                        # If PersonaDirectory already resolved a live winning role for this
                        # window via conversation_routes, do not resurrect a lower-precedence binding.
                        if (sk, nid) not in resolved_window_scopes:
                            bound_windows.add((role_id, sk, nid))
        except Exception:
            pass
        return active_roles, bound_windows, known_routes

    def _role_display_names(self) -> dict[str, str]:
        """Resolve friendly role names from stored role_profile values if available."""
        names: dict[str, str] = {}
        try:
            rows = self.store.read_all(
                """SELECT t.target_json, v.field_id, v.value_json
                   FROM configuration_values v
                   JOIN configuration_targets t USING (target_key)
                   WHERE json_extract(t.target_json, '$.installation_id') = ?
                     AND v.field_id IN ('role_profile.name', 'role_profile.display_name', 'role.profile.name')""",
                (self.runtime.installation_id,),
            )
            for row in rows:
                try:
                    doc = json.loads(row["target_json"])
                    val = json.loads(row["value_json"])
                except (TypeError, ValueError):
                    continue
                role_id = doc.get("role_id")
                if role_id and isinstance(val, str) and val.strip():
                    names.setdefault(str(role_id), val.strip())
        except Exception:
            pass
        return names

    @staticmethod
    def _group_from_field(field_id: str, registry_fields: dict[str, Any]) -> str:
        definition = registry_fields.get(field_id)
        if definition is not None:
            return definition.group_id
        if "." in field_id:
            return field_id.rsplit(".", 1)[0]
        return "other"

    @staticmethod
    def _display_name_for(
        layer: str,
        role_id: str | None,
        role_name: str,
        scope_kind: str | None,
        native_scope_id: str | None,
        subject_id: str | None,
    ) -> str:
        if layer == ConfigLayer.INSTALLATION.value:
            return "全局安装默认"
        if layer == ConfigLayer.ROLE.value:
            return f"角色默认 · {role_name or role_id or '未命名角色'}"
        if layer == ConfigLayer.RELATIONSHIP.value:
            short_sub = (subject_id or "")[:12]
            return f"关系层 · {role_name or role_id or '角色'} / {short_sub or '未知对象'}"
        if layer == ConfigLayer.WINDOW.value:
            kind_label = "私聊" if scope_kind == "private" else "群聊" if scope_kind == "group" else (scope_kind or "窗口")
            if native_scope_id == "*":
                return f"{kind_label}通配覆盖（*）"
            return f"{kind_label} {native_scope_id or '未知窗口'}"
        if layer == ConfigLayer.SCOPE.value:
            kind_label = "私聊" if scope_kind == "private" else "群聊" if scope_kind == "group" else (scope_kind or "作用域")
            return f"独立作用域 · {kind_label} {native_scope_id or ''}".strip()
        return f"设置层 ({layer})"

    def list_layers(
        self,
        actor: ResolvedIdentity,
        *,
        observed_at: datetime,
        configured_roles: set[str] | frozenset[str] | tuple[str, ...] | None = None,
        configured_windows: set[tuple[str, str, str]] | frozenset[tuple[str, str, str]] | tuple[tuple[str, str, str], ...] | None = None,
    ) -> Outcome[dict[str, Any]]:
        try:
            with self.runtime.read_snapshot():
                self._authorize(actor, "configuration.read", observed_at)
                active_roles, bound_windows, known_routes = self._active_bindings_index(observed_at)
            if configured_roles:
                active_roles.update(str(rid) for rid in configured_roles if rid)
            if configured_windows:
                runtime_bound_scopes = {(sk, nid) for _, sk, nid in bound_windows}
                for rid, sk, nid in configured_windows:
                    rid_s, sk_s, nid_s = str(rid or ""), str(sk or ""), str(nid or "")
                    if not (rid_s and sk_s and nid_s and nid_s != "*"):
                        continue
                    active_roles.add(rid_s)
                    known_routes.add((sk_s, nid_s))
                    # Recognize configured targets that have not yet received a live message,
                    # without overriding an explicit runtime binding to a different role.
                    if (sk_s, nid_s) not in runtime_bound_scopes:
                        bound_windows.add((rid_s, sk_s, nid_s))
            with self.store.read_snapshot():
                target_rows = self.store.read_all(
                    """SELECT target_key, target_json, revision, updated_at
                       FROM configuration_targets
                       WHERE json_extract(target_json, '$.installation_id') = ?
                       ORDER BY updated_at DESC, target_key ASC""",
                    (self.runtime.installation_id,),
                )
                value_rows = self.store.read_all(
                    """SELECT v.target_key, v.field_id
                       FROM configuration_values v
                       JOIN configuration_targets t USING (target_key)
                       WHERE json_extract(t.target_json, '$.installation_id') = ?""",
                    (self.runtime.installation_id,),
                )
                role_names = self._role_display_names()
                superseded_by_target = superseded_legacy_window_contact_fields(
                    self.runtime, store=self.store
                )

            fields_by_target: dict[str, list[str]] = {}
            for row in value_rows:
                fields_by_target.setdefault(str(row["target_key"]), []).append(str(row["field_id"]))

            registry_fields = self.configuration.registry.fields
            parsed_items: list[dict[str, Any]] = []
            logical_buckets: dict[tuple[Any, ...], list[dict[str, Any]]] = {}

            for row in target_rows:
                target_key = str(row["target_key"])
                try:
                    doc = json.loads(row["target_json"])
                except (TypeError, ValueError):
                    continue
                layer = str(doc.get("layer") or "")
                if layer not in _LAYER_ORDER:
                    continue
                role_id = doc.get("role_id")
                role_id_str = str(role_id) if role_id else None
                subject_id = str(doc["subject_id"]) if doc.get("subject_id") else None
                scope_kind, native_scope_id, bot_id, platform, account_id = _scope_summary(doc)
                field_ids = fields_by_target.get(target_key, [])
                field_count = len(field_ids)
                groups = sorted({self._group_from_field(fid, registry_fields) for fid in field_ids})
                protected = layer == ConfigLayer.INSTALLATION.value
                role_name = role_names.get(role_id_str or "", "") if role_id_str else ""

                # Determine initial health status.
                if protected:
                    status = "active"
                    status_reason = "全局默认层受保护，作为所有角色与会话的最终回退基准。"
                elif field_count == 0:
                    status = "empty_ghost"
                    status_reason = "该层不包含任何显式覆盖字段，属于历史空壳记录，可安全清理。"
                elif native_scope_id == "*":
                    status = "orphaned"
                    status_reason = "通配符（*）历史覆盖层不会被具体会话读取，建议检查后删除。"
                elif layer == ConfigLayer.ROLE.value and active_roles and role_id_str not in active_roles:
                    status = "orphaned"
                    status_reason = "对应角色当前没有活跃会话绑定，可能是已删除或已解绑的历史角色。"
                elif (
                    layer == ConfigLayer.WINDOW.value
                    and (bound_windows or active_roles)
                    and role_id_str
                    and scope_kind
                    and native_scope_id
                    and (role_id_str, scope_kind, native_scope_id) not in bound_windows
                ):
                    status = "orphaned"
                    status_reason = "该会话窗口当前未绑定到此角色，设置已不再对此角色生效。"
                elif (
                    layer == ConfigLayer.SCOPE.value
                    and known_routes
                    and scope_kind
                    and native_scope_id
                    and (scope_kind, native_scope_id) not in known_routes
                ):
                    status = "orphaned"
                    status_reason = "该独立作用域当前不在已知会话路由中。"
                else:
                    status = "active"
                    status_reason = "正在生效中。"

                superseded_fields = (
                    superseded_by_target.get(target_key, {})
                    if layer == ConfigLayer.WINDOW.value
                    else {}
                )
                ignored_legacy_fields = sorted(superseded_fields)
                if status == "active" and ignored_legacy_fields:
                    if len(ignored_legacy_fields) >= field_count:
                        status = "ignored_legacy"
                        status_reason = f"{_IGNORED_LEGACY_REASON}，可安全清理。"
                    else:
                        status_reason = (
                            f"正在生效中（其中 {len(ignored_legacy_fields)} 项旧版主动联系配置"
                            f"{_IGNORED_LEGACY_REASON}）。"
                        )

                item = {
                    "target_key": target_key,
                    "layer": layer,
                    "role_id": role_id_str,
                    "role_name": role_name or role_id_str or "",
                    "bot_id": bot_id,
                    "platform": platform,
                    "account_id": account_id,
                    "scope_kind": scope_kind,
                    "native_scope_id": native_scope_id,
                    "subject_id": subject_id,
                    "display_name": self._display_name_for(
                        layer, role_id_str, role_name, scope_kind, native_scope_id, subject_id
                    ),
                    "field_count": field_count,
                    "groups": groups,
                    "revision": int(row["revision"]),
                    "updated_at": str(row["updated_at"]),
                    "protected": protected,
                    "status": status,
                    "status_reason": status_reason,
                    "ignored_legacy_field_count": len(ignored_legacy_fields),
                    "ignored_legacy_fields": ignored_legacy_fields,
                }
                parsed_items.append(item)
                if not protected and status == "active":
                    logical_key = (layer, role_id_str, scope_kind, native_scope_id, subject_id)
                    logical_buckets.setdefault(logical_key, []).append(item)

            # Flag duplicate targets that map to the same logical (layer, role, scope, subject)
            # (e.g. legacy pre-bot_id target keys coexisting alongside resolved-scope target keys).
            for bucket in logical_buckets.values():
                if len(bucket) <= 1:
                    continue
                bucket.sort(key=lambda entry: (bool(entry["bot_id"]), entry["revision"], entry["updated_at"]), reverse=True)
                for dup in bucket[1:]:
                    dup["status"] = "legacy_duplicate"
                    dup["status_reason"] = "与另一条同范围的新版设置层重复，建议核对差异后清理旧层。"

            parsed_items.sort(
                key=lambda entry: (
                    _LAYER_ORDER.get(entry["layer"], 99),
                    entry["role_id"] or "",
                    entry["scope_kind"] or "",
                    entry["native_scope_id"] or "",
                    entry["target_key"],
                )
            )
            summary = {
                "total": len(parsed_items),
                "active": sum(1 for i in parsed_items if i["status"] == "active"),
                "orphaned": sum(1 for i in parsed_items if i["status"] == "orphaned"),
                "empty_ghost": sum(1 for i in parsed_items if i["status"] == "empty_ghost"),
                "legacy_duplicate": sum(1 for i in parsed_items if i["status"] == "legacy_duplicate"),
                "ignored_legacy": sum(1 for i in parsed_items if i["status"] == "ignored_legacy"),
                "by_layer": {
                    layer.value: sum(1 for i in parsed_items if i["layer"] == layer.value)
                    for layer in ConfigLayer
                },
            }
            return Outcome.success({"summary": summary, "layers": parsed_items})
        except ConfigurationError as error:
            return Outcome.failed(error.code, str(error))

    def inspect_diff(
        self,
        actor: ResolvedIdentity,
        *,
        target_key: str,
        observed_at: datetime,
    ) -> Outcome[dict[str, Any]]:
        try:
            if type(target_key) is not str or not target_key.strip():
                raise ConfigurationError("layer_target_invalid", "请提供有效的设置层标识")
            with self.runtime.read_snapshot():
                self._authorize(actor, "configuration.read", observed_at)
            with self.store.read_snapshot():
                row = self.store.read_one(
                    "SELECT target_key, target_json, revision, updated_at FROM configuration_targets WHERE target_key = ?",
                    (target_key,),
                )
                if row is None:
                    raise ConfigurationError("layer_not_found", "未找到指定的设置层")
                try:
                    doc = json.loads(row["target_json"])
                except (TypeError, ValueError) as error:
                    raise ConfigurationError("layer_document_invalid", "设置层记录损坏") from error
                if doc.get("installation_id") != self.runtime.installation_id:
                    raise ConfigurationError("scope_installation_mismatch", "设置层不属于当前安装")
                val_rows = self.store.read_all(
                    """SELECT field_id, value_json, revision
                       FROM configuration_values
                       WHERE target_key = ?
                       ORDER BY field_id ASC""",
                    (target_key,),
                )
                target = restore_target(doc)
                parent_targets: tuple[ConfigTarget, ...] = ()
                if target is not None:
                    chain = target.chain()
                    parent_targets = chain[:-1]

                parent_values: dict[str, tuple[Any, str]] = {}
                by_key_field: dict[tuple[str, str], Any] = {}
                parent_key_by_layer: dict[str, str] = {}
                if parent_targets and val_rows:
                    parent_keys = [parent.key for parent in parent_targets]
                    parent_layer_by_key = {parent.key: parent.layer.value for parent in parent_targets}
                    parent_key_by_layer = {parent.layer.value: parent.key for parent in parent_targets}
                    p_placeholders = ",".join("?" for _ in parent_keys)
                    f_ids = [str(r["field_id"]) for r in val_rows]
                    f_placeholders = ",".join("?" for _ in f_ids)
                    anc_rows = self.store.read_all(
                        f"""SELECT target_key, field_id, value_json
                            FROM configuration_values
                            WHERE target_key IN ({p_placeholders}) AND field_id IN ({f_placeholders})""",
                        (*parent_keys, *f_ids),
                    )
                    by_key_field = {
                        (str(r["target_key"]), str(r["field_id"])): json.loads(r["value_json"])
                        for r in anc_rows
                    }
                    # Walk outermost -> innermost parent so nearest ancestor wins.
                    for p_key in parent_keys:
                        p_layer = parent_layer_by_key[p_key]
                        for fid in f_ids:
                            if (p_key, fid) in by_key_field:
                                parent_values[fid] = (by_key_field[(p_key, fid)], p_layer)
                superseded_fields = (
                    superseded_legacy_window_contact_fields(
                        self.runtime, store=self.store, target_keys=(target_key,)
                    ).get(target_key, {})
                    if str(doc.get("layer") or "") == ConfigLayer.WINDOW.value and val_rows
                    else {}
                )

            registry_fields = self.configuration.registry.fields
            layer_str = str(doc.get("layer") or "")
            diff_fields: list[dict[str, Any]] = []
            ignored_legacy_ids: list[str] = []
            for vrow in val_rows:
                fid = str(vrow["field_id"])
                try:
                    value = json.loads(vrow["value_json"])
                except (TypeError, ValueError):
                    value = vrow["value_json"]
                definition = registry_fields.get(fid)
                group_id = definition.group_id if definition is not None else self._group_from_field(fid, registry_fields)
                short_name = fid.removeprefix(group_id + ".") if fid.startswith(group_id + ".") else fid
                superseded_meta = superseded_fields.get(fid)
                if superseded_meta is not None:
                    ignored_legacy_ids.append(fid)
                    sup_layer = str(superseded_meta.get("superseded_by") or "")
                    sup_key = parent_key_by_layer.get(sup_layer)
                    if sup_key is not None and (sup_key, fid) in by_key_field:
                        fallback_value, fallback_source = by_key_field[(sup_key, fid)], sup_layer
                    elif fid in parent_values:
                        fallback_value, fallback_source = parent_values[fid]
                    elif definition is not None:
                        fallback_value, fallback_source = definition.default, "default"
                    else:
                        fallback_value, fallback_source = None, "none"
                    field_status = "ignored_legacy"
                    field_status_reason = _IGNORED_LEGACY_REASON
                    superseded_by = sup_layer or None
                else:
                    if fid in parent_values:
                        fallback_value, fallback_source = parent_values[fid]
                    elif definition is not None:
                        fallback_value, fallback_source = definition.default, "default"
                    else:
                        fallback_value, fallback_source = None, "none"
                    field_status = "active"
                    field_status_reason = ""
                    superseded_by = None
                diff_fields.append(
                    {
                        "field_id": fid,
                        "group_id": group_id,
                        "short_name": short_name,
                        "value": value,
                        "fallback_value": fallback_value,
                        "fallback_source": fallback_source,
                        "revision": int(vrow["revision"]),
                        "registered": definition is not None,
                        "status": field_status,
                        "status_reason": field_status_reason,
                        "superseded_by": superseded_by,
                    }
                )
            return Outcome.success(
                {
                    "target_key": target_key,
                    "layer": layer_str,
                    "revision": int(row["revision"]),
                    "updated_at": str(row["updated_at"]),
                    "protected": layer_str == ConfigLayer.INSTALLATION.value,
                    "field_count": len(diff_fields),
                    "ignored_legacy_count": len(ignored_legacy_ids),
                    "ignored_legacy_fields": ignored_legacy_ids,
                    "fields": diff_fields,
                }
            )
        except ConfigurationError as error:
            return Outcome.failed(error.code, str(error))

    def delete_layer(
        self,
        actor: ResolvedIdentity,
        *,
        target_key: str,
        operation_key: str,
        expected_revision: int | None = None,
        export_snapshot: bool = True,
        observed_at: datetime,
    ) -> Outcome[dict[str, Any]]:
        try:
            if type(target_key) is not str or not target_key.strip():
                raise ConfigurationError("layer_target_invalid", "请提供有效的设置层标识")
            if type(operation_key) is not str or not operation_key.strip() or len(operation_key) > 128:
                raise ConfigurationError("layer_operation_invalid", "请提供稳定的操作键")
            if expected_revision is not None and (type(expected_revision) is not int or expected_revision < 0):
                raise ConfigurationError("layer_revision_invalid", "修订版本号无效")

            with self.runtime.read_snapshot():
                self._authorize(actor, "configuration.write", observed_at)

            install_target = self._installation_target()
            op_id = "config-layer-delete:" + digest([actor.subject.subject_id, target_key, operation_key])
            operation = OperationRef(
                op_id,
                LAYER_AUDIT_OWNER,
                install_target.authorization_scope,
                VersionRef(op_id, 1),
                op_id,
            )
            param_hash = fingerprint(
                {
                    "action": "delete_layer",
                    "target_key": target_key,
                    "expected_revision": expected_revision,
                    "export_snapshot": bool(export_snapshot),
                    "actor": [actor.subject.subject_id, actor.binding_id, actor.binding_revision],
                }
            )
            timestamp = encode_timestamp(observed_at)
            with self.store.transaction() as connection:
                reserved = _require(
                    self.operations.reserve(operation, parameter_hash=param_hash, observed_at=observed_at)
                )
                if reserved.replayed:
                    existing = connection.execute(
                        "SELECT result_json FROM configuration_changes WHERE operation_id = ?",
                        (reserved.operation.operation_id,),
                    ).fetchone()
                    if existing is None:
                        raise ConfigurationError(
                            "configuration_operation_incomplete",
                            "原删除操作的审计结果不可用",
                        )
                    payload = json.loads(existing["result_json"])
                    payload["replayed"] = True
                    return Outcome.success(payload)

                row = connection.execute(
                    "SELECT target_key, target_json, revision, updated_at FROM configuration_targets WHERE target_key = ?",
                    (target_key,),
                ).fetchone()
                if row is None:
                    raise ConfigurationError("layer_not_found", "该设置层不存在或已被删除")
                try:
                    doc = json.loads(row["target_json"])
                except (TypeError, ValueError) as error:
                    raise ConfigurationError("layer_document_invalid", "设置层记录损坏") from error
                if doc.get("installation_id") != self.runtime.installation_id:
                    raise ConfigurationError("scope_installation_mismatch", "设置层不属于当前安装")
                layer_str = str(doc.get("layer") or "")
                if layer_str == ConfigLayer.INSTALLATION.value:
                    raise ConfigurationError("layer_protected", "全局安装层受保护，不能删除")
                current_rev = int(row["revision"])
                if expected_revision is not None and current_rev != expected_revision:
                    raise ConfigurationError(
                        "configuration_revision_conflict",
                        "该设置层刚刚被其他页面修改，请刷新核对后再删除",
                    )

                val_rows = connection.execute(
                    "SELECT field_id, value_json, revision FROM configuration_values WHERE target_key = ? ORDER BY field_id ASC",
                    (target_key,),
                ).fetchall()
                snapshot_values = [
                    {
                        "field_id": str(vr["field_id"]),
                        "value": json.loads(vr["value_json"]),
                        "revision": int(vr["revision"]),
                    }
                    for vr in val_rows
                ]
                undo_snapshot = {
                    "format": "companion_v2.layer_snapshot.v1",
                    "deleted_at": timestamp,
                    "target_key": target_key,
                    "layer": layer_str,
                    "revision": current_rev,
                    "target": doc,
                    "values": snapshot_values,
                }

                # FK-safe deletion order: children before configuration_targets.
                connection.execute("DELETE FROM configuration_values WHERE target_key = ?", (target_key,))
                connection.execute("DELETE FROM configuration_applications WHERE target_key = ?", (target_key,))
                connection.execute("DELETE FROM configuration_changes WHERE target_key = ?", (target_key,))
                connection.execute("DELETE FROM configuration_targets WHERE target_key = ?", (target_key,))

                # Ensure installation target exists to host the persistent deletion audit record.
                connection.execute(
                    "INSERT OR IGNORE INTO configuration_targets VALUES (?, ?, 0, ?)",
                    (install_target.key, encode(install_target.document()), timestamp),
                )
                result_payload: dict[str, Any] = {
                    "deleted": True,
                    "replayed": False,
                    "operation_id": op_id,
                    "target_key": target_key,
                    "layer": layer_str,
                    "deleted_values": len(snapshot_values),
                    "snapshot": undo_snapshot if export_snapshot else None,
                }
                connection.execute(
                    """INSERT INTO configuration_changes(operation_id, target_key, group_id, changed, result_json, created_at)
                       VALUES (?, ?, ?, 1, ?, ?)""",
                    (op_id, install_target.key, LAYER_AUDIT_GROUP, encode(result_payload), timestamp),
                )
                _require(
                    self.operations.transition(
                        op_id,
                        expected_state=OperationState.ACCEPTED,
                        next_state=OperationState.COMPLETED,
                        observed_at=observed_at,
                    )
                )
            return Outcome.success(result_payload)
        except ConfigurationError as error:
            return Outcome.failed(error.code, str(error))

    def purge_ghosts(
        self,
        actor: ResolvedIdentity,
        *,
        operation_key: str,
        observed_at: datetime,
    ) -> Outcome[dict[str, Any]]:
        try:
            if type(operation_key) is not str or not operation_key.strip() or len(operation_key) > 128:
                raise ConfigurationError("layer_operation_invalid", "请提供稳定的操作键")

            with self.runtime.read_snapshot():
                self._authorize(actor, "configuration.write", observed_at)

            install_target = self._installation_target()
            op_id = "config-layer-purge-ghosts:" + digest([actor.subject.subject_id, self.runtime.installation_id, operation_key])
            operation = OperationRef(
                op_id,
                LAYER_AUDIT_OWNER,
                install_target.authorization_scope,
                VersionRef(op_id, 1),
                op_id,
            )
            param_hash = fingerprint(
                {
                    "action": "purge_ghosts",
                    "installation_id": self.runtime.installation_id,
                    "actor": [actor.subject.subject_id, actor.binding_id, actor.binding_revision],
                }
            )
            timestamp = encode_timestamp(observed_at)
            with self.store.transaction() as connection:
                reserved = _require(
                    self.operations.reserve(operation, parameter_hash=param_hash, observed_at=observed_at)
                )
                if reserved.replayed:
                    existing = connection.execute(
                        "SELECT result_json FROM configuration_changes WHERE operation_id = ?",
                        (reserved.operation.operation_id,),
                    ).fetchone()
                    if existing is None:
                        raise ConfigurationError(
                            "configuration_operation_incomplete",
                            "原空壳清理操作的审计结果不可用",
                        )
                    payload = json.loads(existing["result_json"])
                    payload["replayed"] = True
                    return Outcome.success(payload)

                ghost_rows = connection.execute(
                    """SELECT t.target_key
                       FROM configuration_targets t
                       LEFT JOIN configuration_values v ON v.target_key = t.target_key
                       WHERE json_extract(t.target_json, '$.installation_id') = ?
                         AND json_extract(t.target_json, '$.layer') != 'installation'
                       GROUP BY t.target_key
                       HAVING COUNT(v.field_id) = 0
                       ORDER BY t.target_key ASC""",
                    (self.runtime.installation_id,),
                ).fetchall()
                ghost_keys = [str(r["target_key"]) for r in ghost_rows]
                if ghost_keys:
                    placeholders = ",".join("?" for _ in ghost_keys)
                    connection.execute(
                        f"DELETE FROM configuration_applications WHERE target_key IN ({placeholders})",
                        tuple(ghost_keys),
                    )
                    connection.execute(
                        f"DELETE FROM configuration_changes WHERE target_key IN ({placeholders})",
                        tuple(ghost_keys),
                    )
                    connection.execute(
                        f"DELETE FROM configuration_targets WHERE target_key IN ({placeholders})",
                        tuple(ghost_keys),
                    )

                connection.execute(
                    "INSERT OR IGNORE INTO configuration_targets VALUES (?, ?, 0, ?)",
                    (install_target.key, encode(install_target.document()), timestamp),
                )
                result_payload = {
                    "purged_count": len(ghost_keys),
                    "purged_keys": ghost_keys,
                    "replayed": False,
                    "operation_id": op_id,
                }
                connection.execute(
                    """INSERT INTO configuration_changes(operation_id, target_key, group_id, changed, result_json, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (op_id, install_target.key, LAYER_AUDIT_GROUP, int(bool(ghost_keys)), encode(result_payload), timestamp),
                )
                _require(
                    self.operations.transition(
                        op_id,
                        expected_state=OperationState.ACCEPTED,
                        next_state=OperationState.COMPLETED,
                        observed_at=observed_at,
                    )
                )
            return Outcome.success(result_payload)
        except ConfigurationError as error:
            return Outcome.failed(error.code, str(error))
