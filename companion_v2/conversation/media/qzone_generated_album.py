"""Project settled QQ Zone life-post images from their original role tasks."""

import json
import sqlite3

from companion_v2.execution.models import TaskError, TaskSpec, digest
from companion_v2.foundation.refs import ScopeKind
from companion_v2.qzone.life_images import INVOCATION_PREFIX, KIND, TASK_PREFIX
from .models import ImageDescriptor


_TASKS = "SELECT * FROM execution_tasks WHERE kind = 'qzone.life_image' AND state = 'succeeded'"


def _item(owner, context, row, *, load_content=True):
    from .generated import GeneratedAlbumImage

    try:
        record = json.loads(row["record_json"])
        spec = TaskSpec.restore(record["spec"])
        original = spec.context
        scope, source_scope = context.scope, original.scope
        suffix = digest([original.key, spec.idempotency_key])
        if (source_scope.kind is not ScopeKind.PRIVATE
                or original.role_binding.role != context.role_binding.role
                or original.actor.subject != context.actor.subject
                or original.audience.recipients != context.audience.recipients
                or (source_scope.installation_id, source_scope.platform, source_scope.bot_id,
                    source_scope.account_id, source_scope.native_scope_id)
                != (scope.installation_id, scope.platform, scope.bot_id, scope.account_id, scope.native_scope_id)
                or (spec.kind, spec.task_id, spec.request_ref, original.key)
                != (KIND, row["task_id"], INVOCATION_PREFIX + suffix, row["origin_key"])
                or spec.task_id != TASK_PREFIX + suffix
                or record.get("effect") != "committed" or record.get("result_ref") != spec.request_ref
                or not record.get("operation_id") or not record.get("receipt_ref")):
            return None
        result = owner.read_qzone_life_image(spec, record["operation_id"], record["receipt_ref"],
                                            load_content=load_content)
        if result is None:
            return None
        metadata, content = result
        descriptor = ImageDescriptor(0, metadata["media_type"], metadata["width"], metadata["height"],
                                     metadata["size_bytes"], metadata["sha256"])
        return GeneratedAlbumImage("generated-image:" + spec.request_ref + ":0", row["created_at"],
                                   KIND, descriptor, content)
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, sqlite3.Error, TaskError):
        return None


def _rows(owner, context, *, before=None):
    if owner.read_qzone_life_image is None or context.scope.kind is not ScopeKind.PRIVATE:
        return
    query = _TASKS + " AND json_extract(record_json, '$.spec.context.role_binding.role.subject_id') = ?"
    params = (context.role_binding.role.subject_id,)
    if before is not None:
        comparator = "<=" if before["position"] > 0 else "<"
        query += (" AND (created_at < ? OR (created_at = ? AND "
                  "json_extract(record_json, '$.spec.request_ref') " + comparator + " ?))")
        params += (before["created_at"], before["created_at"], before["invocation_id"])
    scan_filter, scan_params = "", ()
    while True:
        rows = owner.runtime.read_all(
            query + scan_filter + " ORDER BY created_at DESC, task_id DESC LIMIT 128", params + scan_params)
        yield from rows
        if len(rows) < 128:
            return
        scan_filter = " AND (created_at, task_id) < (?, ?)"
        scan_params = (rows[-1]["created_at"], rows[-1]["task_id"])


def page(owner, context, *, before, limit):
    items = []
    for row in _rows(owner, context, before=before):
        item = _item(owner, context, row)
        if item is not None:
            items.append(item)
            if len(items) > limit:
                break
    return items


def count(owner, context, *, hidden_ids):
    return sum(1 for row in _rows(owner, context)
               if (item := _item(owner, context, row, load_content=False)) is not None
               and item.image_id not in hidden_ids)


def image(owner, context, invocation_id, position):
    if position == 0 and owner.read_qzone_life_image is not None and context.scope.kind is ScopeKind.PRIVATE:
        task_id = TASK_PREFIX + invocation_id.removeprefix(INVOCATION_PREFIX)
        row = owner.runtime.read_one(_TASKS + " AND task_id = ?", (task_id,))
        if row is not None:
            item = _item(owner, context, row)
            if item is not None and item.image_id == f"generated-image:{invocation_id}:{position}":
                return item
    raise TaskError("generated_image_missing", "the selected album image is unavailable")
