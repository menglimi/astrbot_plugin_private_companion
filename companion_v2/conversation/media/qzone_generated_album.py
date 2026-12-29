"""Project settled QQ Zone life-post images from their original role tasks."""

from dataclasses import dataclass
import json
import re
import sqlite3

from companion_v2.execution.models import TaskError, TaskSpec, digest
from companion_v2.foundation.refs import ScopeKind
from companion_v2.qzone.images import MAX_IMAGE_BYTES as QZONE_MAX_IMAGE_BYTES
from companion_v2.qzone.life_images import INVOCATION_PREFIX, KIND, TASK_PREFIX
from .codec import verify_static_original
from .models import MAX_SOURCE_IMAGE_EDGE as MAX_QZONE_IMAGE_EDGE
from .models import MAX_SOURCE_IMAGE_PIXELS as MAX_QZONE_IMAGE_PIXELS
from .models import MIME_TYPES, ImageDescriptor


_TASKS = "SELECT * FROM execution_tasks WHERE kind = 'qzone.life_image' AND state = 'succeeded'"
_HEX64_RE = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class QzoneLifeImageDescriptor:
    """Album-only descriptor for a settled static life image above the chat intake budget.

    QZone life images are validated up to 12 MiB and bound to a static single-frame
    native receipt; the ``ImageDescriptor`` 5 MiB / 16M px / 8192 edge budget only
    governs chat intake. The album projection keeps the original bytes with the
    same six attributes instead of dropping the image.
    """

    position: int
    mime_type: str
    width: int
    height: int
    byte_count: int
    content_hash: str

    def __post_init__(self):
        if (type(self.position) is not int or self.position != 0
                or self.mime_type not in MIME_TYPES
                or any(type(v) is not int or not 1 <= v <= MAX_QZONE_IMAGE_EDGE for v in (self.width, self.height))
                or self.width * self.height > MAX_QZONE_IMAGE_PIXELS
                or type(self.byte_count) is not int or not 0 < self.byte_count <= QZONE_MAX_IMAGE_BYTES
                or type(self.content_hash) is not str or not _HEX64_RE.fullmatch(self.content_hash)):
            raise TaskError("image_manifest_invalid", "image manifest is invalid or exceeds the media budget")


    @property
    def rendered_count(self):
        return 1

    @property
    def retained_bytes(self):
        return self.byte_count


def _verified_task(context, row):
    """Validate role-level ownership & settled receipt for one QZone life image task.

    QZone life posts belong to the role on this installation/platform/account/bot
    rather than one specific private peer window, so multi-window roles share
    their QZone album consistently.
    """
    record = json.loads(row["record_json"])
    spec = TaskSpec.restore(record["spec"])
    original = spec.context
    scope, source_scope = context.scope, original.scope
    suffix = digest([original.key, spec.idempotency_key])
    if (source_scope.kind is not ScopeKind.PRIVATE
            or original.role_binding.role != context.role_binding.role
            or (source_scope.installation_id, source_scope.platform, source_scope.bot_id,
                source_scope.account_id)
            != (scope.installation_id, scope.platform, scope.bot_id, scope.account_id)
            or (spec.kind, spec.task_id, spec.request_ref, original.key)
            != (KIND, row["task_id"], INVOCATION_PREFIX + suffix, row["origin_key"])
            or spec.task_id != TASK_PREFIX + suffix
            or record.get("effect") != "committed" or record.get("result_ref") != spec.request_ref
            or not record.get("operation_id") or not record.get("receipt_ref")):
        return None
    return spec, record


def _item(owner, context, row, *, load_content=True):
    from .generated import GeneratedAlbumImage

    try:
        verified = _verified_task(context, row)
        if verified is None:
            return None
        spec, record = verified
        result = owner.read_qzone_life_image(spec, record["operation_id"], record["receipt_ref"],
                                            load_content=load_content)
        if result is None:
            return None
        metadata, content = result
        # Older album readers bound the operation in the lookup only.
        metadata = {"operation_id": record["operation_id"], "frame_count": 1, **metadata}
        if (type(metadata["frame_count"]) is not int or metadata["frame_count"] != 1
                or metadata["operation_id"] != record["operation_id"]):
            return None
        if load_content:
            verify_static_original(metadata, content, record["operation_id"], max_bytes=QZONE_MAX_IMAGE_BYTES)
        fields = (0, metadata["media_type"], metadata["width"], metadata["height"],
                  metadata["size_bytes"], metadata["sha256"])
        try:
            descriptor = ImageDescriptor(*fields)
        except TaskError:
            # Above the chat intake budget (5 MiB / 16M px / 8192 edge): keep the
            # settled original visible in the album with the lightweight descriptor.
            descriptor = QzoneLifeImageDescriptor(*fields)
        return GeneratedAlbumImage(
            "generated-image:" + spec.request_ref + ":0", row["created_at"],
            KIND, descriptor, content, origin_kind="qzone", origin_scope_id="")
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, sqlite3.Error, TaskError):
        return None


def prompt_excerpt(owner, context, invocation_id, *, max_chars=120) -> str:
    """Return a bounded prompt excerpt for one QQ Zone life-post image."""
    read_prompt = getattr(owner, "read_qzone_life_image_prompt", None)
    if (not callable(read_prompt) or context.scope.kind is not ScopeKind.PRIVATE
            or type(invocation_id) is not str or not invocation_id.startswith(INVOCATION_PREFIX)):
        return ""
    task_id = TASK_PREFIX + invocation_id.removeprefix(INVOCATION_PREFIX)
    try:
        row = owner.runtime.read_one(_TASKS + " AND task_id = ?", (task_id,))
        if row is None:
            return ""
        verified = _verified_task(context, row)
        if verified is None:
            return ""
        spec, record = verified
        raw = read_prompt(spec, record["operation_id"], record["receipt_ref"])
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, sqlite3.Error, TaskError):
        return ""
    if type(raw) is not str:
        return ""
    cleaned = " ".join(raw.split())
    if not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(1, max_chars - 1)].rstrip() + "…"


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
