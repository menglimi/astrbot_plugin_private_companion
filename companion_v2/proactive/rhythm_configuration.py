"""Global contact defaults and compatibility for legacy rhythm settings."""

from dataclasses import replace
import json

from companion_v2.configuration.models import ConfigLayer, ConfigTarget, EffectiveValue, encode
from companion_v2.configuration.owners import SparseConfigurationOwner
from companion_v2.execution.models import digest
from companion_v2.foundation.refs import SubjectKind, SubjectRef


# Old rhythm saves were also written directly to a window before the public
# editor moved to installation scope. Keep those fields compatible even when
# their old receipt is unavailable. Other fields require a proven public save
# receipt so a private window record cannot become a global default.
SHARED_RHYTHM_NAMES = frozenset({
    "enabled", "automatic_enabled", "quiet_enabled", "quiet_start", "quiet_end", "quiet_timezone",
    "cross_platform_quiet_scope", "cross_platform_quiet_seconds",
    "proactive_hour_activity_enabled", "proactive_hour_activity_curve", "proactive_intensity_preset",
    "proactive_intensity_body_chars", "interval_seconds", "idle_seconds", "enable_proactive_burst",
    "proactive_burst_max_messages", "proactive_burst_gap_min_seconds", "proactive_burst_gap_max_seconds",
    "proactive_closing_grace_minutes", "proactive_closing_contacts_threshold",
    "enable_daily_greetings", "greeting_morning_window", "greeting_noon_window", "greeting_evening_window",
    "greeting_idle_minutes", "allow_insomnia_night_message", "insomnia_night_start", "insomnia_night_end",
    "insomnia_require_sleep_state", "insomnia_night_daily_limit",
})

# The first 7.3.3 build made this preset a veto on automatic contact.
INTENSITY_OFF_SWITCH_SINCE = "2026-11-25T09:57:46+00:00"
CONTACT_GROUP = "proactive.contact"
SHARED_RHYTHM_FIELD_IDS = frozenset(CONTACT_GROUP + "." + name for name in SHARED_RHYTHM_NAMES)
LEGACY_WINDOW_SHARED_CLEANUP_KEY = "proactive.contact.cleanup-legacy-window-shared.v1"
TEMPORARY_CONTACT_OPERATION_PREFIX = "contact-config:"
LEGACY_CONTACT_OPERATION_PREFIX = "proactive.contact-config:"
WINDOW_CONTACT_OPERATION_PREFIX = "proactive.contact-window-config:"


def is_superseded_legacy_window_contact_field(
    *,
    layer: str,
    field_id: str,
    operation_id: str | None,
    is_private_operation: bool,
    has_superseding_ancestor: bool,
    prefixes: tuple[str, ...] = (TEMPORARY_CONTACT_OPERATION_PREFIX, LEGACY_CONTACT_OPERATION_PREFIX),
) -> bool:
    """Return True when a window-layer shared contact rhythm field is ignored at runtime.

    Non-private legacy ``contact-config:`` and ``proactive.contact-config:`` rows
    for ``SHARED_RHYTHM_NAMES`` are shadowed by any explicit ``installation`` or
    ``relationship`` value in ``ContactConfigurationOwner.read()``.
    """
    if layer != ConfigLayer.WINDOW.value:
        return False
    if field_id not in SHARED_RHYTHM_FIELD_IDS:
        return False
    if not has_superseding_ancestor or is_private_operation or not operation_id:
        return False
    return any(operation_id.startswith(prefix) for prefix in prefixes)


def _private_settings_linked_operations(connection, target_keys, prefixes):
    """Conservative store-only check for operations linked to ``relationships.private-settings``."""
    if not target_keys or not prefixes:
        return set()
    placeholders = ",".join("?" for _ in target_keys)
    operation_filters = " OR ".join("c.operation_id LIKE ?" for _ in prefixes)
    rows = connection.execute(
        f"""SELECT DISTINCT c.operation_id
            FROM configuration_changes c
            JOIN operations o ON o.operation_id = c.operation_id
            JOIN operations p ON p.owner = 'relationships.private-settings'
                AND p.installation_id = o.installation_id AND p.platform = o.platform
                AND p.scope_kind = o.scope_kind AND p.native_scope_id = o.native_scope_id
                AND p.bot_id = o.bot_id AND p.account_id = o.account_id
                AND p.conversation_id = o.conversation_id AND p.session_id = o.session_id
            WHERE c.target_key IN ({placeholders}) AND c.group_id = ?
                AND ({operation_filters})
                AND p.state = 'completed'""",
        (*target_keys, CONTACT_GROUP, *(prefix + "%" for prefix in prefixes)),
    ).fetchall()
    return {str(row["operation_id"]) for row in rows if row["operation_id"]}


def superseded_legacy_window_contact_fields(
    runtime,
    *,
    store=None,
    target_keys=None,
    prefixes: tuple[str, ...] = (TEMPORARY_CONTACT_OPERATION_PREFIX, LEGACY_CONTACT_OPERATION_PREFIX),
    connection=None,
) -> dict[str, dict[str, dict[str, object]]]:
    """Return ``{target_key: {field_id: meta}}`` for superseded legacy window shared rhythm rows.

    Only identifies rows on ``layer='window'`` whose ``field_id`` is in
    ``SHARED_RHYTHM_NAMES``, whose writing ``configuration_changes`` receipt matches
    ``prefixes`` (and is not a legitimate private contact override), and where an
    explicit ``installation`` or matching ``relationship`` value already exists.
    """
    if not prefixes:
        return {}
    config_store = store or runtime.configuration_store
    if target_keys is not None:
        scoped_keys = tuple(dict.fromkeys(str(k) for k in target_keys if k))
        if not scoped_keys:
            return {}
    else:
        scoped_keys = None

    def query_all(statement, parameters):
        if connection is not None:
            return tuple(connection.execute(statement, parameters).fetchall())
        return config_store.read_all(statement, parameters)

    document = "CASE WHEN json_valid(t.target_json) THEN t.target_json ELSE '{}' END"
    receipt = "CASE WHEN json_valid(c.result_json) THEN c.result_json ELSE '{}' END"
    shared_ids = tuple(sorted(SHARED_RHYTHM_FIELD_IDS))
    field_placeholders = ",".join("?" for _ in shared_ids)
    prefix_filters = " OR ".join("c.operation_id LIKE ?" for _ in prefixes)
    params = [CONTACT_GROUP, runtime.installation_id, *shared_ids, *(prefix + "%" for prefix in prefixes)]
    target_clause = ""
    if scoped_keys is not None:
        target_clause = f" AND t.target_key IN ({','.join('?' for _ in scoped_keys)})"
        params.extend(scoped_keys)

    candidates = query_all(
        f"""SELECT t.target_key, t.target_json, v.field_id, v.revision, c.operation_id
            FROM configuration_targets t
            JOIN configuration_values v ON v.target_key = t.target_key
            JOIN configuration_changes c ON c.target_key = v.target_key
                AND c.group_id = ? AND c.changed = 1
                AND json_extract({receipt}, '$.revision') = v.revision
            WHERE json_extract({document}, '$.installation_id') = ?
                AND json_extract({document}, '$.layer') = 'window'
                AND v.field_id IN ({field_placeholders})
                AND ({prefix_filters}){target_clause}""",
        tuple(params),
    )
    if not candidates:
        return {}

    candidate_target_keys = {str(row["target_key"]) for row in candidates}
    candidate_field_ids = tuple(sorted({str(row["field_id"]) for row in candidates}))
    candidate_ops = {str(row["operation_id"]) for row in candidates if row["operation_id"]}

    private_ops: set[str] = set()
    private_check_prefixes = tuple(
        prefix for prefix in (LEGACY_CONTACT_OPERATION_PREFIX, WINDOW_CONTACT_OPERATION_PREFIX)
        if any(op.startswith(prefix) for op in candidate_ops)
    )
    if connection is not None:
        private_ops |= _private_settings_linked_operations(
            connection,
            candidate_target_keys,
            tuple(dict.fromkeys((*prefixes, *private_check_prefixes))),
        )
    else:
        if private_check_prefixes:
            if not getattr(runtime, "_configuration_only", False):
                private_ops |= private_contact_operations(runtime, candidate_target_keys)
            else:
                with config_store.read_snapshot():
                    # Fallback for standalone configuration-only runtime without subject_access_tiers.
                    rows = config_store.read_all(
                        f"""SELECT DISTINCT c.operation_id
                            FROM configuration_changes c
                            JOIN operations o ON o.operation_id = c.operation_id
                            JOIN operations p ON p.owner = 'relationships.private-settings'
                                AND p.installation_id = o.installation_id AND p.platform = o.platform
                                AND p.scope_kind = o.scope_kind AND p.native_scope_id = o.native_scope_id
                                AND p.bot_id = o.bot_id AND p.account_id = o.account_id
                                AND p.conversation_id = o.conversation_id AND p.session_id = o.session_id
                            WHERE c.target_key IN ({','.join('?' for _ in candidate_target_keys)})
                                AND c.group_id = ?
                                AND ({' OR '.join('c.operation_id LIKE ?' for _ in private_check_prefixes)})
                                AND p.state = 'completed'""",
                        (*candidate_target_keys, CONTACT_GROUP, *(p + "%" for p in private_check_prefixes)),
                    )
                    private_ops |= {str(r["operation_id"]) for r in rows if r["operation_id"]}

    ancestor_placeholders = ",".join("?" for _ in candidate_field_ids)
    ancestor_rows = query_all(
        f"""SELECT t.target_json, v.field_id
            FROM configuration_targets t
            JOIN configuration_values v ON v.target_key = t.target_key
            WHERE json_extract({document}, '$.installation_id') = ?
                AND json_extract({document}, '$.layer') IN ('installation', 'relationship')
                AND v.field_id IN ({ancestor_placeholders})""",
        (runtime.installation_id, *candidate_field_ids),
    )
    installation_fields: set[str] = set()
    relationship_fields: set[tuple[str, str, str, str]] = set()
    for arow in ancestor_rows:
        try:
            adoc = json.loads(arow["target_json"])
        except (TypeError, ValueError):
            continue
        alayer = str(adoc.get("layer") or "")
        afield = str(arow["field_id"])
        if alayer == ConfigLayer.INSTALLATION.value:
            installation_fields.add(afield)
        elif alayer == ConfigLayer.RELATIONSHIP.value:
            arole = str(adoc.get("role_id") or "")
            abot = str(adoc.get("bot_id") or "")
            asub = str(adoc.get("subject_id") or "")
            if arole and abot and asub:
                relationship_fields.add((arole, abot, asub, afield))

    grouped: dict[tuple[str, str, int], tuple[str, list[str]]] = {}
    for row in candidates:
        key = (str(row["target_key"]), str(row["field_id"]), int(row["revision"]))
        entry = grouped.get(key)
        op_id = str(row["operation_id"] or "")
        if entry is None:
            grouped[key] = (str(row["target_json"]), [op_id])
        else:
            entry[1].append(op_id)

    superseded: dict[str, dict[str, dict[str, object]]] = {}
    for (target_key, field_id, revision), (target_json, op_ids) in grouped.items():
        try:
            doc = json.loads(target_json)
        except (TypeError, ValueError):
            continue
        role_id = str(doc.get("role_id") or "")
        raw_scope = doc.get("scope")
        bot_id = str(doc.get("bot_id") or (raw_scope.get("bot_id") if isinstance(raw_scope, dict) else "") or "")
        subject_id = str(doc.get("subject_id") or "")
        if role_id and bot_id and subject_id and (role_id, bot_id, subject_id, field_id) in relationship_fields:
            superseded_by = ConfigLayer.RELATIONSHIP.value
        elif field_id in installation_fields:
            superseded_by = ConfigLayer.INSTALLATION.value
        else:
            superseded_by = None
        is_private = any(
            op in private_ops or op.startswith(WINDOW_CONTACT_OPERATION_PREFIX)
            for op in op_ids
        )
        matched_op = next((op for op in op_ids if any(op.startswith(p) for p in prefixes)), None)
        if is_superseded_legacy_window_contact_field(
            layer=str(doc.get("layer") or ""),
            field_id=field_id,
            operation_id=matched_op,
            is_private_operation=is_private,
            has_superseding_ancestor=superseded_by is not None,
            prefixes=prefixes,
        ):
            superseded.setdefault(target_key, {})[field_id] = {
                "operation_id": matched_op,
                "revision": revision,
                "superseded_by": superseded_by,
            }
    return superseded


def cleanup_legacy_window_shared_contact_values(runtime):
    """Idempotently prune superseded legacy ``contact-config:`` window rhythm rows once.

    Deletes only ``configuration_values`` rows where:
    - ``layer == 'window'`` and ``field_id`` is in ``SHARED_RHYTHM_NAMES``
    - the writing receipt has ``operation_id LIKE 'contact-config:%'`` (excluding
      any legitimate private contact operations)
    - an explicit ``installation`` or ``relationship`` value already supersedes it

    Audit rows in ``configuration_changes`` are never modified or deleted.
    """
    store = runtime.configuration_store
    with store.transaction() as connection:
        applied = connection.execute(
            "INSERT OR IGNORE INTO runtime_metadata(key, value) VALUES (?, ?)",
            (LEGACY_WINDOW_SHARED_CLEANUP_KEY, "1"),
        )
        if not applied.rowcount:
            return 0
        superseded = superseded_legacy_window_contact_fields(
            runtime,
            store=store,
            prefixes=(TEMPORARY_CONTACT_OPERATION_PREFIX,),
            connection=connection,
        )
        deleted = 0
        for target_key, fields_map in superseded.items():
            for field_id, meta in fields_map.items():
                cursor = connection.execute(
                    "DELETE FROM configuration_values WHERE target_key = ? AND field_id = ? AND revision = ?",
                    (target_key, field_id, meta["revision"]),
                )
                deleted += cursor.rowcount
        return deleted


def migrate_legacy_intensity(runtime):
    """Keep the meaning of the neutral preset saved before the 7.3.3 switch."""
    updated = 0
    with runtime.configuration_store.transaction() as connection:
        applied = connection.execute(
            "INSERT OR IGNORE INTO runtime_metadata(key, value) VALUES (?, ?)",
            ("proactive.contact.legacy-intensity.v1", "1"),
        )
        if applied.rowcount:
            # The field receipt is more precise than the target timestamp when
            # other preferences were saved later. Retain its revision for the
            # legacy window and relationship readers that match these receipts.
            updated = connection.execute("""UPDATE configuration_values AS v SET value_json = ?
                WHERE v.field_id = ? AND v.value_json = ? AND EXISTS (
                    SELECT 1 FROM configuration_targets t WHERE t.target_key = v.target_key
                    AND julianday(COALESCE((
                        SELECT MAX(c.created_at) FROM configuration_changes c
                        WHERE c.target_key = v.target_key AND c.group_id = ? AND c.changed = 1
                            AND json_extract(CASE WHEN json_valid(c.result_json) THEN c.result_json END,
                                             '$.revision') = v.revision
                    ), t.updated_at)) < julianday(?)
                )""", (encode("custom"), "proactive.contact.proactive_intensity_preset", encode("off"),
                        "proactive.contact", INTENSITY_OFF_SWITCH_SINCE)).rowcount
    cleanup_legacy_window_shared_contact_values(runtime)
    return updated


def relationship_target_for(context):
    return ConfigTarget(context.scope.installation_id, ConfigLayer.RELATIONSHIP,
        context.role_binding.role, bot_id=context.scope.bot_id, subject=context.actor.subject)


def _private_contact_operations(runtime, target_keys, prefixes):
    """Identify member saves by their exact parent/child operation hash."""
    store = runtime.configuration_store
    if not target_keys:
        return set()
    placeholders = ",".join("?" for _ in target_keys)
    operation_filters = " OR ".join("c.operation_id LIKE ?" for _ in prefixes)
    routes = store.read_all(f"""SELECT DISTINCT c.target_key, c.operation_id AS child_id,
            p.operation_id AS parent_id
        FROM configuration_changes c JOIN operations o ON o.operation_id = c.operation_id
        JOIN operations p ON p.owner = 'relationships.private-settings'
            AND p.installation_id = o.installation_id AND p.platform = o.platform
            AND p.scope_kind = o.scope_kind AND p.native_scope_id = o.native_scope_id
            AND p.bot_id = o.bot_id AND p.account_id = o.account_id
            AND p.conversation_id = o.conversation_id AND p.session_id = o.session_id
        WHERE c.target_key IN ({placeholders}) AND c.group_id = 'proactive.contact'
            AND ({operation_filters})
            AND p.state = 'completed'""", (*target_keys, *(prefix + "%" for prefix in prefixes)))
    if not routes:
        return set()
    operators = tuple(SubjectRef(runtime.installation_id, SubjectKind.HUMAN, row["subject_id"])
        for row in runtime.read_all("SELECT subject_id FROM subject_access_tiers WHERE subject_kind = 'human'", ()))
    return {row["child_id"] for row in routes if any(row["child_id"] == prefix +
        digest([operator, row["target_key"], row["parent_id"] + ":contact"])
        for operator in operators for prefix in prefixes)}


def legacy_personal_operations(runtime, target_keys):
    return _private_contact_operations(runtime, target_keys, (LEGACY_CONTACT_OPERATION_PREFIX,))


def private_contact_operations(runtime, target_keys):
    return _private_contact_operations(runtime, target_keys,
        (LEGACY_CONTACT_OPERATION_PREFIX, WINDOW_CONTACT_OPERATION_PREFIX))


def personal_contact_snapshot(runtime, target, fields, current):
    """Read proven old member overrides on the same stable human relationship."""
    store = runtime.configuration_store
    if target.layer is not ConfigLayer.RELATIONSHIP:
        return current
    missing = {field.field_id: field for field in fields if not current.fields[field.field_id].explicit}
    if not missing:
        return current
    document = "CASE WHEN json_valid(t.target_json) THEN t.target_json ELSE '{}' END"
    receipt = "CASE WHEN json_valid(c.result_json) THEN c.result_json ELSE '{}' END"
    rows = store.read_all(f"""SELECT t.target_key, t.revision AS target_revision,
            v.field_id, v.value_json, v.revision, c.operation_id
        FROM configuration_targets t JOIN configuration_values v ON v.target_key = t.target_key
        JOIN configuration_changes c ON c.target_key = t.target_key AND c.group_id = ?
            AND c.changed = 1 AND json_extract({receipt}, '$.revision') = v.revision
        WHERE v.field_id IN ({','.join('?' for _ in missing)})
            AND json_extract({document}, '$.installation_id') = ?
            AND json_extract({document}, '$.layer') = 'window'
            AND json_extract({document}, '$.scope.kind') = 'private'
            AND json_extract({document}, '$.subject_id') = ?
            AND json_extract({document}, '$.bot_id') = ?
            AND json_extract({document}, '$.role_id') = ?
            AND c.operation_id LIKE 'proactive.contact-config:%'
        ORDER BY c.created_at DESC, c.sequence DESC, t.target_key""",
        (fields[0].group_id, *missing, target.installation_id, target.subject.subject_id,
         target.bot_id, target.role.subject_id))
    personal = legacy_personal_operations(runtime, {row["target_key"] for row in rows})
    values, dependencies, recovered = dict(current.fields), dict(current.dependencies), set()
    for row in rows:
        key = row["field_id"]
        if key in recovered or row["operation_id"] not in personal:
            continue
        try:
            value = missing[key].validate(json.loads(row["value_json"]))
        except (TypeError, ValueError):
            continue
        values[key] = EffectiveValue(value, target, False, row["revision"])
        dependencies[row["target_key"]] = row["target_revision"]
        recovered.add(key)
    return replace(current, fields=values, dependencies=tuple(dependencies.items()))


def global_contact_snapshot(runtime, target, fields):
    """Installation defaults never depend on a selected bot, role or chat ID."""
    store = runtime.configuration_store
    installation = ConfigTarget(target.installation_id, ConfigLayer.INSTALLATION)
    current = SparseConfigurationOwner(runtime).read(installation, fields)
    missing = {field.field_id: field for field in fields
               if field.field_id.removeprefix(field.group_id + ".") in SHARED_RHYTHM_NAMES
               and current.fields[field.field_id].source is None}
    if not missing:
        return current
    document = "CASE WHEN json_valid(t.target_json) THEN t.target_json ELSE '{}' END"
    receipt = "CASE WHEN json_valid(c.result_json) THEN c.result_json ELSE '{}' END"
    placeholders = ",".join("?" for _ in missing)
    rows = store.read_all(f"""SELECT t.target_key, t.revision AS target_revision,
            v.field_id, v.value_json, v.revision, c.operation_id
        FROM configuration_targets t JOIN configuration_values v ON v.target_key = t.target_key
        LEFT JOIN configuration_changes c ON c.target_key = t.target_key AND c.group_id = ?
            AND c.changed = 1 AND json_extract({receipt}, '$.revision') = v.revision
        WHERE v.field_id IN ({placeholders})
            AND json_extract({document}, '$.installation_id') = ?
            AND json_extract({document}, '$.layer') = 'window'
            AND json_extract({document}, '$.scope.kind') = 'private'
            AND (c.operation_id IS NULL OR c.operation_id LIKE 'proactive.contact-config:%')
        ORDER BY COALESCE(c.created_at, t.updated_at) DESC, c.sequence DESC,
            t.revision DESC, t.target_key""",
        (fields[0].group_id, *missing, target.installation_id))
    values, dependencies = dict(current.fields), dict(current.dependencies)
    personal = legacy_personal_operations(runtime, {row["target_key"] for row in rows})
    recovered = set()
    for row in rows:
        key = row["field_id"]
        if key in recovered or row["operation_id"] in personal:
            continue
        if row["operation_id"] is None and key.removeprefix(fields[0].group_id + ".") not in SHARED_RHYTHM_NAMES:
            continue
        try:
            value = missing[key].validate(json.loads(row["value_json"]))
        except (TypeError, ValueError):
            continue
        # Personal operations were removed above; temporary switches use a
        # different owner and are excluded from the legacy public query.
        values[key] = EffectiveValue(value, installation, False, row["revision"])
        dependencies[row["target_key"]] = row["target_revision"]
        recovered.add(key)
    return replace(current, fields=values, dependencies=tuple(dependencies.items()))
