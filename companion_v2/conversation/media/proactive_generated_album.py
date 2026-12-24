"""Project proactive-contact generated images from ``proactive_contacts``."""

from __future__ import annotations

import hashlib
import json
import sqlite3

from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind
from companion_v2.storage.image_payloads import (
    image_root,
    is_purged_marker,
    load_image,
    marker_filename,
)
from .models import ImageDescriptor


INVOCATION_PREFIX = "proactive-img-"
ACTION = "proactive.image"
ORIGIN_KIND = "proactive"

_BASE_SELECT = """SELECT c.contact_id, c.task_id, c.origin_key, c.record_json, c.created_at,
                         t.record_json AS task_record_json
                  FROM proactive_contacts c
                  LEFT JOIN execution_tasks t ON t.task_id = c.task_id"""


def parse_contact_id(invocation_id: object) -> str | None:
    """Return the validated ``contact_id`` encoded in one proactive album invocation id."""
    if (
        type(invocation_id) is not str
        or not invocation_id.startswith(INVOCATION_PREFIX)
        or len(invocation_id) > 128
    ):
        return None
    contact_id = invocation_id.removeprefix(INVOCATION_PREFIX)
    if not contact_id or ":" in contact_id:
        return None
    return contact_id


def _allowed_origin_keys(owner, context) -> set[str]:
    from .native_generated_album import _origin_key_meta

    keys = set(_origin_key_meta(owner, context, include_groups=False).keys())
    keys.add(context.key)
    return keys


def _same_role_binding(candidate_role, candidate_scope, context) -> bool:
    if type(candidate_role) is not dict or type(candidate_scope) is not dict:
        return False
    role = context.role_binding.role
    scope = context.scope
    if (
        candidate_role.get("installation_id"),
        candidate_role.get("kind"),
        candidate_role.get("subject_id"),
    ) != (role.installation_id, role.kind.value, role.subject_id):
        return False
    return candidate_scope.get("kind") == ScopeKind.PRIVATE.value and (
        candidate_scope.get("installation_id"),
        candidate_scope.get("platform"),
        candidate_scope.get("account_id"),
        candidate_scope.get("bot_id"),
    ) == (
        scope.installation_id,
        scope.platform,
        scope.account_id,
        scope.bot_id,
    )


def _verified_record(context, row, allowed_keys: set[str], *, origin_scope_id=None):
    """Validate role ownership, marker liveness, and manifest structure for one row."""
    contact_id = row["contact_id"]
    if type(contact_id) is not str or not contact_id or ":" in contact_id:
        return None
    if len(INVOCATION_PREFIX) + len(contact_id) > 128:
        return None
    try:
        data = json.loads(row["record_json"])
    except (TypeError, ValueError):
        return None
    if type(data) is not dict:
        return None
    generated = data.get("generated_image")
    if type(generated) is not dict:
        return None
    # Daily-outfit proactive attachments only store ``manifest`` without a live
    # ``PCIMG1/`` marker; keep them exclusively under ``daily_outfit`` to avoid duplicates.
    raw_marker = generated.get("marker")
    manifest = generated.get("manifest")
    if type(raw_marker) is not str or type(manifest) is not dict:
        return None
    try:
        marker_bytes = raw_marker.encode("ascii")
    except UnicodeEncodeError:
        return None
    if is_purged_marker(marker_bytes):
        return None
    fname = marker_filename(marker_bytes)
    if fname is None:
        return None

    source_doc = manifest.get("source")
    scope_doc = source_doc.get("scope") if type(source_doc) is dict else None
    if type(scope_doc) is not dict or scope_doc.get("kind") != ScopeKind.PRIVATE.value:
        return None
    scope = context.scope
    if (
        scope_doc.get("installation_id"),
        scope_doc.get("platform"),
        scope_doc.get("account_id"),
        scope_doc.get("bot_id"),
    ) != (scope.installation_id, scope.platform, scope.account_id, scope.bot_id):
        return None
    native_scope_id = str(scope_doc.get("native_scope_id") or "")
    if origin_scope_id and native_scope_id != origin_scope_id:
        return None

    task_raw = row["task_record_json"]
    if task_raw:
        try:
            task_doc = json.loads(task_raw)
        except (TypeError, ValueError):
            return None
        spec_ctx = (task_doc.get("spec") or {}).get("context") if type(task_doc) is dict else None
        binding = spec_ctx.get("role_binding") if type(spec_ctx) is dict else None
        candidate_role = binding.get("role") if type(binding) is dict else None
        candidate_scope = binding.get("scope") if type(binding) is dict else None
        if not _same_role_binding(candidate_role, candidate_scope, context):
            return None
    elif row["origin_key"] not in allowed_keys:
        return None

    descriptor_doc = manifest.get("descriptor")
    if type(descriptor_doc) is not dict:
        return None
    try:
        descriptor = ImageDescriptor(**descriptor_doc)
    except (TypeError, TaskError):
        return None
    if descriptor.position != 0 or fname[:64] != descriptor.content_hash:
        return None
    return data, descriptor, marker_bytes, fname, native_scope_id


def _item(owner, context, row, allowed_keys: set[str], *, load_content=True, origin_scope_id=None):
    from .generated import GeneratedAlbumImage

    try:
        verified = _verified_record(context, row, allowed_keys, origin_scope_id=origin_scope_id)
        if verified is None:
            return None
        _, descriptor, marker_bytes, fname, native_scope_id = verified
        if load_content:
            content = load_image(owner.runtime.data_root, marker_bytes)
            if (
                not isinstance(content, bytes)
                or len(content) != descriptor.byte_count
                or hashlib.sha256(content).hexdigest() != descriptor.content_hash
            ):
                return None
        else:
            if not (image_root(owner.runtime.data_root) / fname).is_file():
                return None
            content = b""
        image_id = f"generated-image:{INVOCATION_PREFIX}{row['contact_id']}:0"
        return GeneratedAlbumImage(
            image_id,
            row["created_at"],
            ACTION,
            descriptor,
            content,
            origin_kind=ORIGIN_KIND,
            origin_scope_id=native_scope_id,
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, TaskError):
        return None


def _rows(owner, context, *, before=None):
    if context.scope.kind is not ScopeKind.PRIVATE:
        return
    query = _BASE_SELECT + " WHERE json_extract(c.record_json, '$.generated_image.marker') IS NOT NULL"
    params = ()
    if before is not None:
        comparator = "<=" if before["position"] > 0 else "<"
        query += (
            " AND (c.created_at < ? OR (c.created_at = ? AND (? || c.contact_id) "
            + comparator
            + " ?))"
        )
        params += (before["created_at"], before["created_at"], INVOCATION_PREFIX, before["invocation_id"])
    scan_filter, scan_params = "", ()
    while True:
        try:
            rows = owner.runtime.read_all(
                query + scan_filter + " ORDER BY c.created_at DESC, c.contact_id DESC LIMIT 128",
                params + scan_params,
            )
        except sqlite3.OperationalError:
            return
        yield from rows
        if len(rows) < 128:
            return
        scan_filter = " AND (c.created_at, c.contact_id) < (?, ?)"
        scan_params = (rows[-1]["created_at"], rows[-1]["contact_id"])


def page(owner, context, *, before, limit, origin_scope_id=None):
    if context.scope.kind is not ScopeKind.PRIVATE:
        return []
    allowed_keys = _allowed_origin_keys(owner, context)
    items = []
    for row in _rows(owner, context, before=before):
        item = _item(owner, context, row, allowed_keys, load_content=True, origin_scope_id=origin_scope_id)
        if item is not None:
            items.append(item)
            if len(items) > limit:
                break
    return items


def count(owner, context, *, hidden_ids, origin_scope_id=None):
    if context.scope.kind is not ScopeKind.PRIVATE:
        return 0
    allowed_keys = _allowed_origin_keys(owner, context)
    total = 0
    for row in _rows(owner, context):
        item = _item(owner, context, row, allowed_keys, load_content=False, origin_scope_id=origin_scope_id)
        if item is not None and item.image_id not in hidden_ids:
            total += 1
    return total


def image(owner, context, invocation_id, position):
    contact_id = parse_contact_id(invocation_id)
    if position == 0 and contact_id is not None and context.scope.kind is ScopeKind.PRIVATE:
        try:
            row = owner.runtime.read_one(_BASE_SELECT + " WHERE c.contact_id = ?", (contact_id,))
        except sqlite3.OperationalError:
            row = None
        if row is not None:
            allowed_keys = _allowed_origin_keys(owner, context)
            item = _item(owner, context, row, allowed_keys, load_content=True)
            if item is not None and item.image_id == f"generated-image:{invocation_id}:{position}":
                return item
    raise TaskError("generated_image_missing", "the selected album image is unavailable")


def prompt_excerpt(owner, context, invocation_id, *, max_chars=120) -> str:
    """Return a bounded prompt or thought summary for one proactive contact image."""
    contact_id = parse_contact_id(invocation_id)
    if contact_id is None or context.scope.kind is not ScopeKind.PRIVATE:
        return ""
    try:
        row = owner.runtime.read_one(_BASE_SELECT + " WHERE c.contact_id = ?", (contact_id,))
        if row is None:
            return ""
        allowed_keys = _allowed_origin_keys(owner, context)
        verified = _verified_record(context, row, allowed_keys)
        if verified is None:
            return ""
        data = verified[0]
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, TaskError):
        return ""
    generated = data.get("generated_image") if isinstance(data.get("generated_image"), dict) else {}
    raw = ""
    for candidate in (generated.get("prompt"), data.get("image_prompt"), data.get("thought_summary")):
        if type(candidate) is str and candidate.strip():
            raw = candidate
            break
    cleaned = " ".join(raw.split())
    if not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(1, max_chars - 1)].rstrip() + "…"
