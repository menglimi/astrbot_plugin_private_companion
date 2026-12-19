"""Audited orphan cleanup and opt-in retention of verified browsing copies."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any

from .album_files import confirmation, copy_records, file_proof, remove_verified, save_copy_record
from .album_gc import conversation_refs, protected_references
from .fs_paths import iter_files_under, path_stat
from .generated_album import _ALBUM_SYNC_LOCK, ALBUM_RETENTION_KEY_PREFIX, role_album_dir
from .image_payloads import image_root


ALBUM_RETENTION_POLICY_PREFIX = "image.album.retention.policy.v1:"
DEFAULT_ORPHAN_GRACE_SECONDS = 300.0
MAX_RETENTION_DAYS = 3650
MAX_RETENTION_IMAGES = 50000

_MARKER_NAME_RE = re.compile(r"^[0-9a-f]{64}\.(?:png|jpg|webp|gif|bin)$")


@dataclass(frozen=True)
class AlbumRetentionPolicy:
    """Opt-in retention settings; defaults preserve existing keep-forever behavior."""

    enabled: bool = False
    max_age_days: int = 0
    max_images: int = 0
    scheduled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "max_age_days": self.max_age_days,
            "max_images": self.max_images,
            "scheduled": self.scheduled,
        }

    @classmethod
    def parse(cls, value: Any) -> "AlbumRetentionPolicy":
        if value is None:
            return cls()
        if type(value) is not dict:
            raise ValueError("album retention policy must be an object")
        allowed = {"enabled", "max_age_days", "max_images", "scheduled"}
        if set(value) - allowed:
            raise ValueError("album retention policy contains unknown fields")
        enabled = value.get("enabled", False)
        scheduled = value.get("scheduled", False)
        max_age_days = value.get("max_age_days", 0)
        max_images = value.get("max_images", 0)
        if (
            type(enabled) is not bool or type(scheduled) is not bool
            or type(max_age_days) is not int
            or type(max_images) is not int
            or not 0 <= max_age_days <= MAX_RETENTION_DAYS
            or not 0 <= max_images <= MAX_RETENTION_IMAGES
        ):
            raise ValueError("album retention policy bounds are invalid")
        return cls(enabled=enabled, max_age_days=max_age_days, max_images=max_images, scheduled=enabled and scheduled)


def read_album_retention_policy(runtime, owner: str) -> AlbumRetentionPolicy:
    """Read one role owner's opt-in retention policy (defaults to disabled)."""
    if not isinstance(owner, str) or not owner.strip():
        return AlbumRetentionPolicy()
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?",
        (ALBUM_RETENTION_POLICY_PREFIX + owner,),
    )
    if row is None:
        # Read the 7.6.4 policy until the first explicit save, without writing on load.
        row = runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (ALBUM_RETENTION_KEY_PREFIX + owner,),
        )
        if row is None:
            return AlbumRetentionPolicy()
    try:
        return AlbumRetentionPolicy.parse(json.loads(row["value"]))
    except (TypeError, ValueError):
        return AlbumRetentionPolicy()


def save_album_retention_policy(runtime, owner: str, policy: AlbumRetentionPolicy) -> AlbumRetentionPolicy:
    """Persist one validated opt-in retention policy."""
    if not isinstance(owner, str) or not owner.strip():
        raise ValueError("retention policy owner must be non-empty")
    validated = AlbumRetentionPolicy.parse(policy.to_dict() if isinstance(policy, AlbumRetentionPolicy) else policy)
    payload = json.dumps(validated.to_dict(), ensure_ascii=True, separators=(",", ":"))
    with runtime.transaction() as connection:
        connection.execute(
            "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (ALBUM_RETENTION_POLICY_PREFIX + owner, payload),
        )
    return validated


def _snapshot(runtime, *, owner, role_id, native, min_age_seconds, today):
    """Inspect machine-owned files without treating a hidden card as an orphan."""
    cutoff = time.time() - max(0.0, float(min_age_seconds))
    root = Path(runtime.data_root)
    folders = {"conversation_images": image_root(root),
               "generated_album": role_album_dir(root, role_id, owner=owner),
               "native_v2": native.root if native else None}
    refs = conversation_refs(runtime)
    protected, _ = protected_references(runtime, today)
    managed = copy_records(runtime, owner) if owner and role_id else {}
    retired = {entry["proof"]["name"]: entry["proof"] for entry in managed.values()
               if entry["state"] == "retired"}
    native_refs = native.references() if native else set()
    stores, pending = {}, {}
    duplicate_bytes = 0
    seen = set()
    for name, directory in folders.items():
        sizes = stores[name] = {"total_files": 0, "total_bytes": 0, "orphan_files": 0, "orphan_bytes": 0}
        candidates = pending[name] = []
        if directory is None or not directory.exists():
            continue
        if directory.resolve() != directory.absolute() or not directory.is_dir():
            raise ValueError("image store unavailable")
        for rel, full in iter_files_under(directory):
            relative = Path(rel).as_posix()
            info = path_stat(full)
            if info is None or Path(full).name.startswith("."):
                continue
            sizes["total_files"] += 1
            sizes["total_bytes"] += info.st_size
            if name == "generated_album":
                if info.st_nlink == 1:
                    duplicate_bytes += info.st_size
                expected = retired.get(relative)
                if expected is None:
                    continue
                digest = expected["digest"]
            else:
                filename = Path(relative).name
                if not _MARKER_NAME_RE.fullmatch(filename):
                    continue
                digest = filename[:64]
                if name == "conversation_images":
                    seen.add(digest)
                    if relative != filename or refs[relative]:
                        continue
                else:
                    if digest in seen:
                        duplicate_bytes += info.st_size
                    if relative != digest[:2] + "/" + filename or relative in native_refs:
                        continue
            if info.st_mtime >= cutoff or digest in protected:
                continue
            proof = file_proof(directory, relative, digest)
            if proof is None or (name == "generated_album" and proof != expected):
                continue
            candidates.append(proof)
            sizes["orphan_files"] += 1
            sizes["orphan_bytes"] += proof["size"]
        candidates.sort(key=lambda file: file["name"])
    totals = {"files": sum(x["total_files"] for x in stores.values()),
              "bytes": sum(x["total_bytes"] for x in stores.values()),
              "orphan_files": sum(x["orphan_files"] for x in stores.values()),
              "orphan_bytes": sum(x["orphan_bytes"] for x in stores.values()),
              "duplicate_copy_bytes": duplicate_bytes}
    return {"stores": stores, "totals": totals, "complete": native is not None}, pending, folders


def audit_three_image_stores(runtime, *, owner=None, role_id=None, native=None, today="",
                             min_age_seconds=DEFAULT_ORPHAN_GRACE_SECONDS):
    try:
        summary, _, _ = _snapshot(runtime, owner=owner, role_id=role_id, native=native, today=today,
                                  min_age_seconds=min_age_seconds)
        return summary
    except (OSError, ValueError, KeyError, sqlite3.Error):
        return {"complete": False, "reason": "reference_check_unavailable"}


def sweep_image_store_orphans(runtime, *, scope_key: str, owner: str, role_id: str, native,
                              today="", min_age_seconds=DEFAULT_ORPHAN_GRACE_SECONDS,
                              confirmation_token=None, authorize=None):
    """Only a complete, unchanged, per-operator preview can authorize a sweep."""
    with _ALBUM_SYNC_LOCK:
        try:
            audit, plan, folders = _snapshot(runtime, owner=owner, role_id=role_id, native=native,
                                             today=today, min_age_seconds=min_age_seconds)
        except (OSError, ValueError, KeyError, sqlite3.Error):
            return None if confirmation_token else {"mode": "preview", "complete": False}
        if not audit["complete"]:
            return None if confirmation_token else {"mode": "preview", "complete": False}
        totals = audit["totals"]
        token = confirmation([scope_key, owner, role_id, plan], confirmation_token)
        if confirmation_token is None:
            return {"mode": "preview", "complete": True,
                    "confirmation_token": token if totals["orphan_files"] else None,
                    "orphan_files": totals["orphan_files"], "reclaimable_bytes": totals["orphan_bytes"],
                    "stores": {name: {"files": item["orphan_files"], "bytes": item["orphan_bytes"]}
                               for name, item in audit["stores"].items()}}
        if not token or not totals["orphan_files"]:
            return None

        removed = {name: {"files": 0, "bytes": 0} for name in plan}
        retained_reasons = {}
        complete = True
        try:
            with runtime.transaction():
                if authorize:
                    authorize()
                refs = conversation_refs(runtime)
                protected, _ = protected_references(runtime, today)
                retired = {entry["proof"]["name"]: entry["proof"] for entry in copy_records(runtime, owner).values()
                           if entry["state"] == "retired"}
                for store, files in plan.items():
                    for proof in files:
                        if proof["digest"] in protected or (store == "conversation_images" and refs[proof["name"]]):
                            status = "still_referenced"
                        elif store == "generated_album" and retired.get(proof["name"]) != proof:
                            status = "changed"
                        elif store == "native_v2":
                            status = native.remove_orphan(proof)
                        else:
                            status = remove_verified(folders[store], proof)
                        if status == "removed":
                            removed[store]["files"] += 1
                            removed[store]["bytes"] += proof["size"]
                        else:
                            reason = "changed_or_busy" if status == "retained" else status
                            retained_reasons[reason] = retained_reasons.get(reason, 0) + 1
        except (OSError, ValueError, sqlite3.Error):
            complete = False
        done = sum(x["files"] for x in removed.values())
        unchecked = totals["orphan_files"] - done - sum(retained_reasons.values())
        if unchecked:
            retained_reasons["check_unavailable"] = unchecked
        return {"mode": "cleaned" if complete and done == totals["orphan_files"] else "partial",
                "removed_files": done, "retained_files": totals["orphan_files"] - done,
                "retained_reasons": retained_reasons,
                "reclaimed_bytes": sum(x["bytes"] for x in removed.values()), "stores": removed}


def _managed_copies(runtime, owner, folder, policy, now, today):
    protected, ids = protected_references(runtime, today)
    cutoff = (now - timedelta(days=policy.max_age_days)).timestamp() if policy.max_age_days else None
    copies = []
    for entry in copy_records(runtime, owner).values():
        if entry["state"] != "active":
            continue
        proof = entry["proof"]
        if file_proof(folder, proof["name"], proof["digest"], size=proof["size"]) != proof:
            continue
        created = datetime.fromisoformat(entry["created_at"].replace("Z", "+00:00"))
        if created.tzinfo is None:
            continue
        copies.append((created.timestamp(), entry))
    copies.sort(key=lambda pair: (pair[0], pair[1]["image_id"]), reverse=True)
    eligible, skipped = [], 0
    for index, (created, entry) in enumerate(copies):
        if (cutoff is None or created >= cutoff) and (not policy.max_images or index < policy.max_images):
            continue
        if (entry["proof"]["digest"] in protected or entry["image_id"].startswith("generated-image:qzone")
                or hashlib.sha256(entry["image_id"].encode()).hexdigest() in ids):
            skipped += 1
            continue
        eligible.append(entry)
    return eligible, skipped


def evaluate_album_retention(runtime, *, owner, role_id, policy, now, apply=False, scope_key="",
                             confirmation_token=None, today_iso=None, authorize=None):
    """Preview or retire only original, unchanged browser copies for the chosen role."""
    if type(apply) is not bool:
        raise ValueError("apply must be a boolean")
    result = {"enabled": policy.enabled, "mode": "noop", "eligible_files": 0, "reclaimable_bytes": 0,
              "skipped_protected": 0, "removed_files": 0, "reclaimed_bytes": 0, "confirmation_token": None}
    if not policy.enabled or not role_id or not (policy.max_age_days or policy.max_images):
        return result
    today = today_iso or now.date().isoformat()
    folder = role_album_dir(runtime.data_root, role_id, owner=owner)
    with _ALBUM_SYNC_LOCK:
        eligible, skipped = _managed_copies(runtime, owner, folder, policy, now, today)
        evidence = [scope_key, owner, role_id, policy.to_dict(), eligible]
        token = confirmation(evidence, confirmation_token)
        result.update(mode="preview", eligible_files=len(eligible), skipped_protected=skipped,
                      reclaimable_bytes=sum(x["proof"]["size"] for x in eligible))
        if not apply:
            result["confirmation_token"] = token if eligible else None
            return result
        if confirmation_token is None or not token or not eligible:
            raise ValueError("stale retention preview")
        with runtime.transaction() as db:
            if authorize:
                authorize()
            if read_album_retention_policy(runtime, owner) != policy:
                raise ValueError("retention policy changed")
            current, _ = _managed_copies(runtime, owner, folder, policy, now, today)
            if current != eligible:
                raise ValueError("retention candidates changed")
            for entry in eligible:
                save_copy_record(db, owner, {**entry, "state": "retired"})
        # A crash here leaves tracked, retired files for the next orphan preview.
        for entry in eligible:
            proof = entry["proof"]
            with runtime.transaction():
                if authorize:
                    authorize()
                protected, ids = protected_references(runtime, today)
                if (proof["digest"] in protected or hashlib.sha256(entry["image_id"].encode()).hexdigest() in ids
                        or read_album_retention_policy(runtime, owner) != policy):
                    continue
                try:
                    status = remove_verified(folder, proof)
                except OSError:
                    status = "retained"
                if status == "removed":
                    result["removed_files"] += 1
                    result["reclaimed_bytes"] += proof["size"]
        result["mode"] = "applied" if result["removed_files"] == len(eligible) else "partial"
        return result
