"""Role-authorized album purge. Hashes protect files but never select records."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
import hmac
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from companion_v2.execution.models import TaskError
from .album_files import confirmation, file_proof, remove_verified
from .generated_album import ALBUM_HIDDEN_KEY_PREFIX, _ALBUM_SYNC_LOCK, album_filename, role_album_dir
from .image_payloads import image_root, is_marker, is_purged_marker, marker_filename, purged_marker

_MARKER = re.compile(r"PCIMG1/([0-9a-f]{64}\.(?:png|jpg|webp|gif|bin))")
_DAILY_PREFIX = "daily-outfit-photo.v1:"
_PROACTIVE_ALBUM_PREFIX = "generated-image:proactive-img-"
_JOBS = "image.album.purge.v2:"


def discover_native_image_dir(data_root: Path) -> Path | None:
    """Do not guess which installation owns an ambiguous or redirected store."""
    root = Path(data_root)
    found = []
    for base in (root, root.parent):
        for suffix in ("extensions/image/native_v2", "native_extensions/image_native", "image_native"):
            candidate = base / suffix
            db = candidate / "native_image.sqlite3"
            if db.is_file() and db.resolve() == db.absolute():
                found.append(candidate)
    return found[0] if len(found) == 1 else None


def protected_references(runtime, today: str) -> tuple[dict, set]:
    hashes, selected_ids = {}, set()
    for row in runtime.read_all("SELECT content_hash,media_ref FROM reference_assets WHERE state='active'", ()):
        hashes[row["content_hash"]] = "referenced_by_role_asset"
        if ":album:" in row["media_ref"]:
            selected_ids.add(row["media_ref"].split(":album:", 1)[1].split(":", 1)[0])
    for row in runtime.read_all(
        "SELECT key,value FROM runtime_metadata WHERE key>=? AND key<?",
        (_DAILY_PREFIX, _DAILY_PREFIX[:-1] + ";"),
    ):
        if today and row["key"].rsplit(":", 1)[-1] != today:
            continue
        photo = json.loads(row["value"]).get("photo")
        if photo:
            hashes[photo["content_hash"]] = "referenced_by_daily_outfit"
    return hashes, selected_ids


def conversation_refs(runtime, *, excluding=()) -> Counter:
    """Read only marker-sized BLOBs and metadata that contains a file pointer."""
    keys = {tuple(item["row"]) for item in excluding if item.get("row")}
    metadata = {item["meta"] for item in excluding if item.get("meta")}
    proactive_contacts = {item["proactive_contact"] for item in excluding if item.get("proactive_contact")}
    refs = Counter()
    for row in runtime.read_all(
        """SELECT parent_id,parent_lineage,parent_revision,position,content
           FROM conversation_image_payloads WHERE length(content)<=96""", (),
    ):
        if tuple(row[:4]) in keys:
            continue
        name = marker_filename(row["content"])
        if name:
            refs[name] += 1
    for row in runtime.read_all(
        "SELECT key,value FROM runtime_metadata WHERE instr(value,'PCIMG1/')>0", (),
    ):
        if row["key"] not in metadata:
            refs.update(_MARKER.findall(row["value"]))
    try:
        proactive_rows = runtime.read_all(
            "SELECT contact_id,record_json FROM proactive_contacts WHERE instr(record_json,'PCIMG1/')>0", (),
        )
    except sqlite3.OperationalError:
        proactive_rows = ()
    for row in proactive_rows:
        if row["contact_id"] not in proactive_contacts:
            refs.update(_MARKER.findall(row["record_json"]))
    return refs


def _sha(value):
    return hashlib.sha256(value).hexdigest()


def _exact_record(runtime, item, image_id, owner):
    canonical = item.image_id
    artifact = getattr(item, "native_artifact", None)
    if canonical != image_id and not (artifact and image_id == artifact["artifact_id"]):
        return None
    body = item.content
    sha = _sha(body)
    if not body or item.descriptor.content_hash != sha or item.descriptor.byte_count != len(body):
        return None
    record = {"id": canonical, "sha": sha, "size": len(body), "artifact": artifact}
    if canonical.startswith(_PROACTIVE_ALBUM_PREFIX) and getattr(item, "origin_kind", "") == "proactive":
        if canonical.rsplit(":", 1)[-1] != "0":
            return None
        contact_id = canonical[len(_PROACTIVE_ALBUM_PREFIX):-2]
        if not contact_id or ":" in contact_id:
            return None
        row = runtime.read_one("SELECT record_json FROM proactive_contacts WHERE contact_id=?", (contact_id,))
        if row is None:
            return None
        doc = json.loads(row["record_json"])
        generated = doc.get("generated_image") if isinstance(doc, dict) else None
        if not isinstance(generated, dict):
            return None
        raw_marker = generated.get("marker")
        manifest = generated.get("manifest") if isinstance(generated.get("manifest"), dict) else {}
        desc = manifest.get("descriptor") if isinstance(manifest.get("descriptor"), dict) else {}
        name = marker_filename(raw_marker)
        if not name or name[:64] != sha or desc.get("content_hash") != sha:
            return None
        record.update(
            proactive_contact=contact_id,
            marker=name,
            witness=_sha(row["record_json"].encode("utf-8")),
        )
    elif canonical.startswith("generated-image:"):
        parent = getattr(item, "parent", None)
        if not parent or item.origin_kind == "qzone":
            return None
        position = item.descriptor.position
        if canonical.rsplit(":", 1)[-1] != str(position):
            return None
        key = [parent.source_id, parent.version.lineage_id, parent.version.revision, position]
        row = runtime.read_one(
            """SELECT content FROM conversation_image_payloads
               WHERE parent_id=? AND parent_lineage=? AND parent_revision=? AND position=?""",
            tuple(key),
        )
        if row is None or is_purged_marker(row["content"]):
            return None
        raw = bytes(row["content"])
        name = marker_filename(raw)
        if (name[:64] if name else _sha(raw)) != sha or (not name and is_marker(raw)):
            return None
        record.update(row=key, marker=name, witness=_sha(raw))
    else:
        outfit = canonical.startswith("wardrobe-outfit:")
        if outfit:
            key = f"{_DAILY_PREFIX}{owner}:{canonical.split(':')[2]}"
        elif canonical.startswith("external-image:") and item.external_key.startswith("external-generated-album.v1:"):
            key = item.external_key
        else:
            return None
        row = runtime.read_one("SELECT value FROM runtime_metadata WHERE key=?", (key,))
        if row is None:
            return None
        doc = json.loads(row["value"])
        if not outfit and doc.get("image_id") != canonical:
            return None
        photo = doc["photo"] if outfit else doc
        name = marker_filename(photo["marker"])
        if not name or name[:64] != sha or photo["content_hash"] != sha:
            return None
        record.update(meta=key, marker=name, outfit=outfit, witness=_sha(row["value"].encode()))
    record["copy"] = album_filename(canonical, item.created_at, item.action, body, mime_type=item.descriptor.mime_type)
    return record


def _selection(runtime, image_ids, owner, resolver, today):
    protected_hashes, protected_ids = protected_references(runtime, today)
    records, protected, missing = {}, [], []
    for image_id in image_ids:
        try:
            item = resolver(image_id)
        except TaskError as error:
            if error.code != "generated_image_missing":
                raise
            item = None
        if item is None:
            missing.append(image_id)
            continue
        if getattr(item, "origin_kind", "") == "qzone":
            protected.append({"image_id": image_id, "reason": "referenced_by_qzone"})
            continue
        record = _exact_record(runtime, item, image_id, owner)
        if not record:
            missing.append(image_id)
            continue
        reason = protected_hashes.get(record["sha"])
        if _sha(record["id"].encode()) in protected_ids:
            reason = "referenced_by_role_asset"
        if reason:
            protected.append({"image_id": image_id, "reason": reason})
            continue
        records[record["id"]] = record
    return list(records.values()), protected, missing


def _plan(runtime, owner, role_id, records, native):
    root = Path(runtime.data_root)
    folder = role_album_dir(root, role_id, owner=owner)
    remaining = conversation_refs(runtime, excluding=records)
    files, copies, shared, artifacts = {}, {}, set(), []
    for item in records:
        name = item["marker"]
        if name and remaining[name]:
            shared.add(name)
        elif name:
            proof = file_proof(image_root(root), name, item["sha"], size=item["size"])
            if proof is None:
                raise ValueError("conversation file changed")
            files[name] = proof
        if not name or not remaining[name]:
            proof = file_proof(folder, item["copy"], item["sha"], size=item["size"])
            if proof:
                copies[item["copy"]] = proof
        if item.get("artifact"):
            artifacts.append(item["artifact"])
    if artifacts and native is None:
        raise ValueError("native image receipt store unavailable")
    native_plan = native.preview(artifacts) if artifacts else {"targets": [], "files": []}
    return {"conversation_images": list(files.values()), "generated_album": list(copies.values()),
            "native_v2": native_plan["files"], "targets": native_plan["targets"],
            "shared": len(shared)}


def _stage(db, records, hidden_key):
    changed = 0
    for item in records:
        if item.get("row"):
            where = "parent_id=? AND parent_lineage=? AND parent_revision=? AND position=?"
            row = db.execute("SELECT content FROM conversation_image_payloads WHERE " + where, item["row"]).fetchone()
            if row is None or _sha(row["content"]) != item["witness"]:
                raise ValueError("album source changed")
            db.execute("UPDATE conversation_image_payloads SET content=? WHERE " + where,
                       (purged_marker(item["sha"]), *item["row"]))
            changed += 1
        elif item.get("proactive_contact"):
            contact_id = item["proactive_contact"]
            row = db.execute("SELECT record_json FROM proactive_contacts WHERE contact_id=?", (contact_id,)).fetchone()
            if row is None or _sha(row["record_json"].encode("utf-8")) != item["witness"]:
                raise ValueError("album source changed")
            doc = json.loads(row["record_json"])
            generated = doc.get("generated_image")
            if not isinstance(generated, dict):
                raise ValueError("album source changed")
            generated["marker"] = purged_marker(item["sha"]).decode("ascii")
            db.execute(
                "UPDATE proactive_contacts SET record_json=? WHERE contact_id=?",
                (json.dumps(doc, ensure_ascii=False, separators=(",", ":")), contact_id),
            )
            changed += 1
        else:
            row = db.execute("SELECT value FROM runtime_metadata WHERE key=?", (item["meta"],)).fetchone()
            if row is None or _sha(row["value"].encode()) != item["witness"]:
                raise ValueError("album source changed")
            if item["outfit"]:
                doc = json.loads(row["value"])
                del doc["photo"]
                _save(db, item["meta"], doc)
            else:
                db.execute("DELETE FROM runtime_metadata WHERE key=?", (item["meta"],))
    row = db.execute("SELECT value FROM runtime_metadata WHERE key=?", (hidden_key,)).fetchone()
    hidden = set(json.loads(row["value"])) if row else set()
    hidden.update(item["id"] for item in records)
    _save(db, hidden_key, sorted(hidden))
    return changed


def _save(db, key, doc):
    db.execute("INSERT INTO runtime_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, json.dumps(doc, separators=(",", ":"))))


_STORES = ("conversation_images", "generated_album", "native_v2")


def _totals(plan):
    counts = {name: {"files": len(plan[name]), "bytes": sum(x["size"] for x in plan[name])} for name in _STORES}
    counts["native_v2"]["artifacts"] = len(plan["targets"])
    counts["conversation_images"]["shared_retained"] = plan["shared"]
    return counts

def _deliver(runtime, key, job, native, *, owner, role_id, today, authorize):
    """Finish only outstanding steps. A failed step stays durable for a later retry."""
    plan = job["plan"]
    result = job["result"]
    try:
        roots = {"conversation_images": image_root(runtime.data_root),
                 "generated_album": role_album_dir(runtime.data_root, role_id, owner=owner)}
        if plan["targets"]:
            if native is None:
                raise ValueError("native store unavailable")
            with runtime.transaction() as db:
                if authorize:
                    authorize()
                protected, _ = protected_references(runtime, today)
                if any(target["content_hash"] in protected for target in plan["targets"]):
                    raise ValueError("native target gained a reference")
                native.retire(plan["targets"])
                result["stores"]["native_v2"]["artifacts"] = len(plan["targets"])
                plan["targets"] = []
                _save(db, key, job)

        for store in _STORES:
            while plan[store]:
                proof = plan[store][0]
                with runtime.transaction() as db:
                    if authorize:
                        authorize()
                    protected, _ = protected_references(runtime, today)
                    if proof["digest"] in protected:
                        status = "retained"
                    elif store == "native_v2":
                        if native is None:
                            raise ValueError("native store unavailable")
                        status = native.remove_orphan(proof)
                    elif store == "conversation_images" and conversation_refs(runtime)[proof["name"]]:
                        status = "retained"
                    else:
                        status = remove_verified(roots[store], proof)
                    if status == "removed":
                        result["stores"][store]["files"] += 1
                        result["stores"][store]["bytes"] += proof["size"]
                        result["reclaimed_bytes"] += proof["size"]
                    else:
                        result["retained_files"] += 1
                    plan[store].pop(0)
                    _save(db, key, job)
        with runtime.transaction() as db:
            _save(db, key, {"token": job["token"], "result": result})
    except (OSError, ValueError, sqlite3.Error):
        return {**result, "mode": "pending", "retryable": True}
    return result


def _job_prefix(scope_key, owner, role_id):
    return _JOBS + _sha(json.dumps([scope_key, owner, role_id]).encode()) + ":"


def pending_purges(runtime, *, owner, role_id, scope_key):
    """Offer explicit recovery only to the operator and target that confirmed the job."""
    prefix = _job_prefix(scope_key, owner, role_id)
    pending = []
    for row in runtime.read_all("SELECT value FROM runtime_metadata WHERE key>=? AND key<?",
                                (prefix, prefix[:-1] + ";")):
        job = json.loads(row["value"])
        if "plan" in job:
            pending.append({"image_ids": job["selected"], "confirmation_token": job["token"],
                            "pending_files": sum(len(job["plan"][name]) for name in _STORES)})
    return pending


def preview_or_purge_album_images(
    runtime, context, *, owner: str, role_id: str | None, scope_key: str, image_ids: list[str],
    resolver, native=None, authorize=None, at: datetime, today_iso=None, confirmation_token: str | None = None,
) -> dict[str, Any] | None:
    """Re-resolve the same authorized records at confirmation, then journal all file work."""
    if not role_id or not owner or not scope_key or not callable(resolver):
        raise ValueError("album selection requires an authenticated role and resolver")
    today = today_iso or at.date().isoformat()
    selected = sorted(image_ids)
    key = _job_prefix(scope_key, owner, role_id) + _sha(json.dumps(selected).encode())
    with _ALBUM_SYNC_LOCK:
        saved = runtime.read_one("SELECT value FROM runtime_metadata WHERE key=?", (key,))
        if saved:
            previous = json.loads(saved["value"])
            if "plan" in previous or confirmation_token == previous["token"]:
                if confirmation_token is None:
                    return {"mode": "pending", "confirmation_token": previous["token"],
                            "purgeable_ids": previous["result"]["purged_ids"], "retryable": True}
                if not hmac.compare_digest(previous["token"], confirmation_token):
                    return None
                if "plan" not in previous:
                    return {**previous["result"], "replayed": True}
                return _deliver(runtime, key, previous, native, owner=owner, role_id=role_id,
                                today=today, authorize=authorize)

        records, protected, missing = _selection(runtime, selected, owner, resolver, today)
        plan = _plan(runtime, owner, role_id, records, native)
        token = confirmation([key, records, plan, protected, missing], confirmation_token)
        purgeable = [item["id"] for item in records]
        summary = {"protected": protected, "missing_ids": missing}
        if confirmation_token is None:
            stores = _totals(plan)
            return {"mode": "preview", "confirmation_token": token if purgeable else None,
                    "purgeable_ids": purgeable, **summary, "stores": stores,
                    "reclaimable_bytes": sum(item["bytes"] for item in stores.values())}
        if not purgeable or not token:
            return None
        with runtime.transaction() as db:
            if authorize:
                authorize()
            current = _selection(runtime, selected, owner, resolver, today)
            if current != (records, protected, missing) or _plan(runtime, owner, role_id, records, native) != plan:
                return None
            count = _stage(db, records, ALBUM_HIDDEN_KEY_PREFIX + context.key)
            stores = {name: {"files": 0, "bytes": 0} for name in _STORES}
            stores["native_v2"]["artifacts"] = 0
            stores["conversation_images"]["shared_retained"] = plan["shared"]
            job = {"token": token, "plan": plan, "selected": sorted(image_ids),
                   "result": {"mode": "purged", "purged_ids": purgeable, "tombstoned_rows": count,
                              **summary, "stores": stores, "reclaimed_bytes": 0, "retained_files": 0}}
            _save(db, key, job)
        return _deliver(runtime, key, job, native, owner=owner, role_id=role_id, today=today, authorize=authorize)
