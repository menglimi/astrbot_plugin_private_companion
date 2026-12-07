"""Persistent, V2-local progress for the one-time first-run guide."""

from __future__ import annotations

import json
import os
import re
from errno import EACCES
from functools import wraps
from pathlib import Path
from threading import RLock
from time import sleep
from uuid import uuid4


SCHEMA_VERSION = 4
# 与旧版配置引导一致的步骤键：窗口、模型、人格与世界知识、关系教学、主动功能与强度、
# 日程与观察、群聊配置，最后可经由主动消息测试或一键体检确认完成（ready）。
SETUP_STEPS = ("model", "knowledge", "relationships", "proactive", "life", "group")

MAX_PENDING_PRESET_PATCHES = 8
MAX_PENDING_PRESET_CHANGES = 16
_PRESET_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_CLOCK_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_PROACTIVE_INTENSITY_PRESETS = frozenset({
    "off", "custom", "balanced", "high_private", "high_group", "live",
})
# Strict allowlist for preset patches deferred before the first core-window
# binding confirmation. Only non-privilege rhythm/participation switches belong
# here; security, access-control, model routing, and file-path settings are
# deliberately excluded.
DEFERRED_PRESET_ALLOWLIST: dict[str, dict[str, tuple]] = {
    "group_participation": {
        "enable_group_social_context": ("bool",),
        "enable_group_interjection": ("bool",),
        "mention_force_reply_enabled": ("bool",),
        "enable_group_topic_threads": ("bool",),
        "enable_group_mood_detection": ("bool",),
        "enable_group_roleplay_strength": ("bool",),
        "enable_group_moments": ("bool",),
        "enable_group_moment_portrait": ("bool",),
        "enable_group_joke_guard": ("bool",),
        "enable_group_persona_denoise": ("bool",),
        "enable_group_repeat_follow": ("bool",),
    },
    "proactive.contact": {
        "enabled": ("bool",),
        "automatic_enabled": ("bool",),
        "proactive_intensity_preset": ("enum", _PROACTIVE_INTENSITY_PRESETS),
        "max_contacts_24h": ("int", 0, 100),
        "quiet_enabled": ("bool",),
        "quiet_start": ("clock",),
        "quiet_end": ("clock",),
        "enable_daily_greetings": ("bool",),
        "enable_proactive_burst": ("bool",),
    },
}


class InvalidDeferredPreset(ValueError):
    """A deferred preset patch violated the allowlist, schema, or queue limit."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code


def _validate_deferred_field_value(section: str, field: str, value, spec: tuple) -> None:
    kind = spec[0]
    if kind == "bool":
        if type(value) is not bool:
            raise InvalidDeferredPreset(
                "setup_preset_value_invalid",
                f"deferred preset field {section}.{field} must be a boolean",
            )
    elif kind == "int":
        low, high = spec[1], spec[2]
        if type(value) is not int or value < low or value > high:
            raise InvalidDeferredPreset(
                "setup_preset_value_invalid",
                f"deferred preset field {section}.{field} must be an integer between {low} and {high}",
            )
    elif kind == "enum":
        allowed = spec[1]
        if type(value) is not str or value not in allowed:
            raise InvalidDeferredPreset(
                "setup_preset_value_invalid",
                f"deferred preset field {section}.{field} has an unsupported option",
            )
    elif kind == "clock":
        if type(value) is not str or not _CLOCK_RE.fullmatch(value):
            raise InvalidDeferredPreset(
                "setup_preset_value_invalid",
                f"deferred preset field {section}.{field} must use HH:MM 24-hour format",
            )


def normalize_pending_preset_patch(
    patch: object,
    *,
    preset_id: str = "",
    queued_at: str = "",
    require_queued_at: bool = False,
) -> dict:
    """Validate and normalize one deferred preset patch against the strict allowlist."""
    if type(patch) is not dict:
        raise InvalidDeferredPreset("setup_preset_patch_invalid", "each deferred preset patch must be an object")
    allowed_keys = {"section", "changes", "preset_id", "queued_at"} if require_queued_at else {"section", "changes", "preset_id"}
    if not {"section", "changes"} <= set(patch) or set(patch) - allowed_keys:
        raise InvalidDeferredPreset("setup_preset_patch_invalid", "deferred preset patch has unexpected or missing fields")
    section = patch.get("section")
    if type(section) is not str or section not in DEFERRED_PRESET_ALLOWLIST:
        raise InvalidDeferredPreset(
            "setup_preset_section_not_allowed",
            "this configuration section cannot be deferred before window binding",
        )
    changes = patch.get("changes")
    if type(changes) is not dict or not changes or len(changes) > MAX_PENDING_PRESET_CHANGES:
        raise InvalidDeferredPreset(
            "setup_preset_patch_invalid",
            "deferred preset changes must be a non-empty bounded object",
        )
    schema = DEFERRED_PRESET_ALLOWLIST[section]
    normalized_changes: dict[str, object] = {}
    for field, value in changes.items():
        if type(field) is not str or field not in schema:
            raise InvalidDeferredPreset(
                "setup_preset_field_not_allowed",
                f"field {field!r} is not allowed in deferred preset section {section}",
            )
        _validate_deferred_field_value(section, field, value, schema[field])
        normalized_changes[field] = value
    raw_preset_id = patch.get("preset_id", preset_id)
    if raw_preset_id is None:
        raw_preset_id = ""
    if type(raw_preset_id) is not str or (raw_preset_id and not _PRESET_ID_RE.fullmatch(raw_preset_id)):
        raise InvalidDeferredPreset("setup_preset_patch_invalid", "preset_id must be a short identifier")
    raw_queued_at = patch.get("queued_at", queued_at)
    if require_queued_at:
        if type(raw_queued_at) is not str or not raw_queued_at.strip() or len(raw_queued_at) > 64:
            raise InvalidDeferredPreset("setup_preset_patch_invalid", "queued_at must be a non-empty timestamp")
    else:
        if raw_queued_at is None:
            raw_queued_at = ""
        if type(raw_queued_at) is not str or len(raw_queued_at) > 64:
            raise InvalidDeferredPreset("setup_preset_patch_invalid", "queued_at is invalid")
    return {
        "section": section,
        "changes": normalized_changes,
        "preset_id": raw_preset_id,
        "queued_at": raw_queued_at.strip(),
    }


class SetupStepsIncomplete(ValueError):
    """A guided section is still open, so the one-time test cannot start yet.

    Stays a ``ValueError``: every rejection in this store is one, and existing
    callers keep working unchanged.  The distinct type exists only so a host
    route can tell "the guide is not finished" apart from "this attempt already
    ran and cannot be replayed" — two conditions with nothing in common, which
    used to reach the operator as the same, misleading, replay-flavoured code.
    """


class InvalidSetupProgress(ValueError):
    def __init__(self, code="setup_progress_invalid_shape",
                 detail="check schema_version and the setup fields in setup/progress.json"):
        super().__init__(detail)
        self.code = code


def empty_state() -> dict:
    return {"schema_version": SCHEMA_VERSION, "completed": [],
            "skipped": [], "proactive_test": None, "ready": False,
            "finished_at": None, "finished_by": None,
            "pending_preset_patches": [], "replayed_preset_sections": []}


def _retry_progress_io(operation, *args):
    # Windows can deny a read or replacement while another handle is closing.
    for attempt in range(1, 6):
        try:
            return operation(*args)
        except PermissionError as error:
            winerror = getattr(error, "winerror", None)
            if winerror not in {5, 32, 33} and not (
                os.name == "nt" and winerror is None and error.errno == EACCES
            ):
                raise
            sleep(0.01 * attempt)
    return operation(*args)


def _serialize_progress_write(method):
    @wraps(method)
    def locked(self, *args, **kwargs):
        with self._write_lock:
            return method(self, *args, **kwargs)
    return locked


class SetupStateStore:
    def __init__(self, data_root):
        self.root = Path(data_root).resolve() / "setup"
        self.path = self.root / "progress.json"
        self._write_lock = RLock()

    def read(self) -> dict:
        try:
            payload = _retry_progress_io(self.path.read_bytes)
        except FileNotFoundError:
            return empty_state()
        return self._decode(payload)

    @staticmethod
    def _decode(payload: bytes) -> dict:
        try:
            document = json.loads(payload.decode("utf-8-sig"))
        except UnicodeDecodeError as error:
            raise InvalidSetupProgress("setup_progress_invalid_encoding",
                                       "setup/progress.json is not valid UTF-8") from error
        except json.JSONDecodeError as error:
            raise InvalidSetupProgress("setup_progress_invalid_json",
                f"setup/progress.json has invalid JSON at line {error.lineno}, column {error.colno}") from error
        except (ValueError, RecursionError) as error:
            raise InvalidSetupProgress("setup_progress_invalid_json",
                                       "setup/progress.json cannot be decoded as JSON") from error
        if type(document) is not dict:
            raise InvalidSetupProgress()
        if document.get("schema_version") == 1:
            old_fields = {"schema_version", "mode", "completed", "proactive_test", "ready"}
            if set(document) != old_fields or type(document.get("completed")) is not list:
                raise InvalidSetupProgress()
            old_test = document["proactive_test"]
            if old_test is not None:
                if type(old_test) is not dict:
                    raise InvalidSetupProgress("setup_progress_invalid_receipt", "proactive_test must be an object")
                tested_at = old_test.get("tested_at")
                if old_test.get("state") != "delivered" or type(tested_at) is not str:
                    raise InvalidSetupProgress("setup_progress_invalid_receipt",
                                               "the legacy proactive_test state or tested_at is invalid")
                old_test = {"state": "delivered", "attempt_id": "previous-setup",
                            "started_at": tested_at, "finished_at": tested_at}
            document = {**empty_state(), "completed": document["completed"],
                        "proactive_test": old_test, "ready": document["ready"]}
        elif document.get("schema_version") == 2:
            old_fields = {"schema_version", "mode", "completed", "skipped", "proactive_test", "ready"}
            if set(document) != old_fields:
                raise InvalidSetupProgress()
            document = {"schema_version": SCHEMA_VERSION, "completed": document["completed"],
                        "skipped": document["skipped"], "proactive_test": document["proactive_test"],
                        "ready": document["ready"], "finished_at": None, "finished_by": None}
        elif document.get("schema_version") == 3:
            old_fields = {"schema_version", "completed", "skipped", "proactive_test", "ready"}
            if set(document) != old_fields:
                raise InvalidSetupProgress()
            document = {**document, "schema_version": SCHEMA_VERSION,
                        "finished_at": None, "finished_by": None}
        expected_fields = {
            "schema_version", "completed", "skipped", "proactive_test", "ready",
            "finished_at", "finished_by",
        }
        optional_fields = {"pending_preset_patches", "replayed_preset_sections"}
        if (document.get("schema_version") != SCHEMA_VERSION
                or not (expected_fields <= set(document) <= (expected_fields | optional_fields))
                or type(document.get("completed")) is not list
                or type(document.get("skipped")) is not list
                or any(item not in SETUP_STEPS for item in document["completed"] + document["skipped"])
                or len(set(document["completed"])) != len(document["completed"])
                or len(set(document["skipped"])) != len(document["skipped"])
                or set(document["completed"]) & set(document["skipped"])
                or type(document.get("ready")) is not bool
                or (document["finished_at"] is not None and (type(document["finished_at"]) is not str or not document["finished_at"].strip()))
                or (document["finished_by"] is not None and (type(document["finished_by"]) is not str or not document["finished_by"].strip()))
                or (bool(document["finished_at"]) != bool(document["finished_by"]))):
            raise InvalidSetupProgress()
        if "pending_preset_patches" not in document:
            document["pending_preset_patches"] = []
        else:
            raw_pending = document["pending_preset_patches"]
            if type(raw_pending) is not list or len(raw_pending) > MAX_PENDING_PRESET_PATCHES:
                raise InvalidSetupProgress(
                    "setup_progress_invalid_presets",
                    "pending_preset_patches must be a bounded list",
                )
            normalized_pending = []
            seen_sections: set[str] = set()
            for item in raw_pending:
                try:
                    entry = normalize_pending_preset_patch(item, require_queued_at=True)
                except InvalidDeferredPreset as error:
                    raise InvalidSetupProgress("setup_progress_invalid_presets", str(error)) from error
                if entry["section"] in seen_sections:
                    raise InvalidSetupProgress(
                        "setup_progress_invalid_presets",
                        "pending_preset_patches contains duplicate sections",
                    )
                seen_sections.add(entry["section"])
                normalized_pending.append(entry)
            document["pending_preset_patches"] = normalized_pending
        if "replayed_preset_sections" not in document:
            document["replayed_preset_sections"] = []
        else:
            raw_replayed = document["replayed_preset_sections"]
            if (type(raw_replayed) is not list
                    or len(raw_replayed) > MAX_PENDING_PRESET_PATCHES
                    or any(type(name) is not str or name not in DEFERRED_PRESET_ALLOWLIST for name in raw_replayed)
                    or len(set(raw_replayed)) != len(raw_replayed)):
                raise InvalidSetupProgress(
                    "setup_progress_invalid_presets",
                    "replayed_preset_sections must be a deduplicated list of allowed sections",
                )
            document["replayed_preset_sections"] = list(raw_replayed)
        test = document["proactive_test"]
        if test is not None:
            if (type(test) is not dict or test.get("state") not in ("started", "failed", "unknown", "delivered", "received")
                    or type(test.get("attempt_id")) is not str
                    or type(test.get("started_at")) is not str):
                raise InvalidSetupProgress("setup_progress_invalid_receipt",
                                           "proactive_test state, attempt_id or started_at is invalid")
            if ("contact_enabled_before" in test
                    and type(test["contact_enabled_before"]) is not bool):
                raise InvalidSetupProgress("setup_progress_invalid_receipt", "contact_enabled_before must be a boolean")
            if ("contact_permission_restored" in test
                    and type(test["contact_permission_restored"]) is not bool):
                raise InvalidSetupProgress("setup_progress_invalid_receipt", "contact_permission_restored must be a boolean")
            if "route" in test and (type(test["route"]) is not dict
                    or set(test["route"]) != {"id", "label", "variant"}
                    or any(type(value) is not str for value in test["route"].values())):
                raise InvalidSetupProgress("setup_progress_invalid_receipt", "proactive_test.route is invalid")
            if "stages" in test and (type(test["stages"]) is not list or len(test["stages"]) > 16
                    or any(type(item) is not dict or not {"stage", "state"} <= set(item)
                           or set(item) - {"stage", "state", "detail"}
                           or type(item["stage"]) is not str or type(item["state"]) is not str
                           or ("detail" in item and type(item["detail"]) is not str)
                           for item in test["stages"])):
                raise InvalidSetupProgress("setup_progress_invalid_receipt", "proactive_test.stages is invalid")
            for key in ("task_id", "delivery_state", "receipt_ref"):
                if key in test and (type(test[key]) is not str or len(test[key]) > 256):
                    raise InvalidSetupProgress("setup_progress_invalid_receipt", f"proactive_test.{key} is invalid")
            if test["state"] in ("failed", "unknown", "delivered") and type(test.get("finished_at")) is not str:
                raise InvalidSetupProgress("setup_progress_invalid_receipt", "proactive_test.finished_at is invalid")
            if ("error_code" in test and (type(test["error_code"]) is not str
                    or len(test["error_code"]) > 64
                    or any(not (char.islower() or char.isdigit() or char == "_") for char in test["error_code"]))):
                raise InvalidSetupProgress("setup_progress_invalid_receipt", "proactive_test.error_code is invalid")
            if test["state"] == "received" and (
                    type(test.get("confirmed_at")) is not str
                    or type(test.get("confirmed_by")) is not str or not test["confirmed_by"].strip()):
                raise InvalidSetupProgress("setup_progress_invalid_receipt",
                                           "proactive_test confirmed_at or confirmed_by is invalid")
        has_test_ready = bool(test and test.get("state") in ("delivered", "received"))
        has_manual_finish = bool(document["finished_at"] and document["finished_by"])
        document["ready"] = has_test_ready or has_manual_finish
        return document

    @_serialize_progress_write
    def reset_invalid(self) -> str | None:
        """Back up the invalid progress before replacing it with fresh progress."""
        try:
            original = _retry_progress_io(self.path.read_bytes)
        except FileNotFoundError:
            return None
        try:
            self._decode(original)
        except InvalidSetupProgress:
            pass
        else:
            return None
        backup = self.root / ("progress.invalid-" + uuid4().hex + ".json")
        with backup.open("xb") as stream:
            stream.write(original)
            stream.flush()
            os.fsync(stream.fileno())
        if _retry_progress_io(self.path.read_bytes) != original:
            raise OSError("setup progress changed during recovery")
        self.write(empty_state())
        return backup.name

    def write(self, document: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name("." + self.path.name + "." + uuid4().hex + ".tmp")
        payload = json.dumps(document, ensure_ascii=False, allow_nan=False,
                             sort_keys=True, indent=2) + "\n"
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            _retry_progress_io(os.replace, temporary, self.path)
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    @_serialize_progress_write
    def complete(self, step: str, *, skipped: bool = False) -> dict:
        if step not in SETUP_STEPS:
            raise ValueError("unknown setup step")
        state = self.read()
        destination = "skipped" if skipped else "completed"
        other = "completed" if skipped else "skipped"
        if step not in state[destination]:
            state[destination].append(step)
        if step in state[other]:
            state[other].remove(step)
        self.write(state)
        return state

    @_serialize_progress_write
    def begin_proactive_test(self, *, attempt_id: str, started_at: str) -> dict:
        state = self.read()
        if state["ready"]:
            return state
        if state["proactive_test"] is not None and state["proactive_test"]["state"] != "failed":
            raise ValueError("the proactive test has already started and cannot be replayed")
        if any(step not in state["completed"] + state["skipped"] for step in SETUP_STEPS):
            raise SetupStepsIncomplete("complete the guided setup steps first")
        state["proactive_test"] = {"state": "started", "attempt_id": attempt_id,
                                    "started_at": started_at,
                                    "stages": [{"stage": "authorization", "state": "passed"},
                                               {"stage": "binding", "state": "passed"},
                                               {"stage": "runtime", "state": "passed"},
                                               {"stage": "settings", "state": "running"}]}
        self.write(state)
        return state

    @_serialize_progress_write
    def record_proactive_test_progress(self, *, attempt_id: str, stages: list[dict], route: dict | None = None,
                                       task_id: str = "", delivery_state: str = "", receipt_ref: str = "") -> dict:
        if (not isinstance(stages, list) or len(stages) > 16
                or any(type(item) is not dict or not {"stage", "state"} <= set(item)
                       or set(item) - {"stage", "state", "detail"}
                       or type(item["stage"]) is not str or type(item["state"]) is not str
                       or ("detail" in item and (type(item["detail"]) is not str or len(item["detail"]) > 256))
                       for item in stages)):
            raise ValueError("proactive test stages are invalid")
        if route is not None and (type(route) is not dict or set(route) != {"id", "label", "variant"}
                or any(type(value) is not str for value in route.values())):
            raise ValueError("proactive test route is invalid")
        if any(type(value) is not str or len(value) > 256 for value in (task_id, delivery_state, receipt_ref)):
            raise ValueError("proactive test receipt details are invalid")
        state = self.read()
        receipt = state["proactive_test"]
        if not receipt or receipt["attempt_id"] != attempt_id or receipt["state"] != "started":
            raise ValueError("the proactive test attempt is no longer active")
        receipt["stages"] = stages
        if route is not None:
            receipt["route"] = route
        if task_id:
            receipt["task_id"] = task_id
        if delivery_state:
            receipt["delivery_state"] = delivery_state
        if receipt_ref:
            receipt["receipt_ref"] = receipt_ref
        self.write(state)
        return state

    @_serialize_progress_write
    def record_test_contact_permission(self, *, attempt_id: str, enabled_before: bool) -> dict:
        if type(enabled_before) is not bool:
            raise ValueError("the previous contact permission must be boolean")
        state = self.read()
        receipt = state["proactive_test"]
        if not receipt or receipt["attempt_id"] != attempt_id or receipt["state"] != "started":
            raise ValueError("the proactive test attempt is no longer active")
        receipt["contact_enabled_before"] = enabled_before
        receipt["contact_permission_restored"] = False
        self.write(state)
        return state

    @_serialize_progress_write
    def mark_test_contact_permission_restored(self, *, attempt_id: str) -> dict:
        state = self.read()
        receipt = state["proactive_test"]
        if not receipt or receipt["attempt_id"] != attempt_id:
            raise ValueError("the proactive test attempt does not match")
        receipt["contact_permission_restored"] = True
        self.write(state)
        return state

    @_serialize_progress_write
    def finish_proactive_test(self, *, delivered: bool | None = None, outcome: str | None = None,
                              finished_at: str, error_code: str = "", report: dict | None = None) -> dict:
        state = self.read()
        receipt = state["proactive_test"]
        if not receipt or receipt["state"] != "started":
            raise ValueError("there is no in-flight proactive test")
        result = outcome or ("delivered" if delivered else "unknown")
        if result not in ("failed", "unknown", "delivered"):
            raise ValueError("proactive test outcome is invalid")
        receipt["state"] = result
        receipt["finished_at"] = finished_at
        if error_code:
            receipt["error_code"] = error_code
        if report:
            allowed = {"route", "stages", "task_id", "delivery_state", "receipt_ref"}
            if set(report) - allowed:
                raise ValueError("proactive test report contains unsupported fields")
            receipt.update(report)
        state["ready"] = result == "delivered"
        self.write(state)
        return state

    @_serialize_progress_write
    def confirm_proactive_test(self, *, attempt_id: str, confirmed_by: str, confirmed_at: str) -> dict:
        state = self.read()
        receipt = state["proactive_test"]
        if (not receipt or receipt["attempt_id"] != attempt_id
                or not confirmed_by.strip()):
            raise ValueError("confirm the existing proactive test attempt")
        if state["ready"]:
            return state
        if receipt["state"] not in ("started", "unknown"):
            raise ValueError("there is no unconfirmed proactive test")
        receipt.update(state="received", confirmed_by=confirmed_by, confirmed_at=confirmed_at)
        state["ready"] = True
        self.write(state)
        return state

    @_serialize_progress_write
    def finish(self, *, finished_by: str, finished_at: str) -> dict:
        if (type(finished_by) is not str or not finished_by.strip()
                or type(finished_at) is not str or not finished_at.strip()):
            raise ValueError("setup completion requires a reviewer and timestamp")
        state = self.read()
        state["ready"] = True
        state["finished_by"] = finished_by.strip()
        state["finished_at"] = finished_at.strip()
        self.write(state)
        return state

    @_serialize_progress_write
    def stage_pending_preset_patches(
        self,
        patches: object,
        *,
        preset_id: str = "",
        queued_at: str,
        replace: bool = False,
    ) -> dict:
        """Validate, idempotently deduplicate by section, and persist deferred preset patches."""
        if type(patches) is not list or not patches or len(patches) > MAX_PENDING_PRESET_PATCHES:
            raise InvalidDeferredPreset(
                "setup_preset_patch_invalid",
                "provide between 1 and 8 deferred preset patches",
            )
        if type(queued_at) is not str or not queued_at.strip() or len(queued_at) > 64:
            raise InvalidDeferredPreset("setup_preset_patch_invalid", "queued_at must be a valid timestamp")
        if preset_id is None:
            preset_id = ""
        if type(preset_id) is not str or (preset_id and not _PRESET_ID_RE.fullmatch(preset_id)):
            raise InvalidDeferredPreset("setup_preset_patch_invalid", "preset_id must be a short identifier")
        incoming_by_section: dict[str, dict] = {}
        for raw_patch in patches:
            normalized = normalize_pending_preset_patch(
                raw_patch, preset_id=preset_id, queued_at=queued_at.strip(), require_queued_at=False,
            )
            incoming_by_section[normalized["section"]] = normalized
        state = self.read()
        previous_queue = state["pending_preset_patches"]
        queue = [item for item in previous_queue if not replace or item["section"] in incoming_by_section]
        changed = queue != previous_queue
        for section, entry in incoming_by_section.items():
            existing_index = next((idx for idx, item in enumerate(queue) if item["section"] == section), None)
            if existing_index is not None:
                existing = queue[existing_index]
                if existing["changes"] == entry["changes"] and existing["preset_id"] == entry["preset_id"]:
                    continue
                queue[existing_index] = entry
                changed = True
            else:
                if len(queue) >= MAX_PENDING_PRESET_PATCHES:
                    raise InvalidDeferredPreset(
                        "setup_preset_patch_invalid",
                        "pending preset queue has reached its maximum size",
                    )
                queue.append(entry)
                changed = True
        replayed = [name for name in state["replayed_preset_sections"] if name not in incoming_by_section]
        if replayed != state["replayed_preset_sections"]:
            changed = True
        if changed:
            state["pending_preset_patches"] = queue
            state["replayed_preset_sections"] = replayed
            self.write(state)
        return state

    @_serialize_progress_write
    def clear_pending_preset_patches(self) -> dict:
        state = self.read()
        if state["pending_preset_patches"]:
            state["pending_preset_patches"] = []
            self.write(state)
        return state

    @_serialize_progress_write
    def mark_pending_preset_patches_replayed(self, sections: list[str], *, expected=None) -> dict:
        """Atomically clear replayed sections from the pending queue and record them."""
        if (type(sections) is not list
                or len(sections) > MAX_PENDING_PRESET_PATCHES
                or any(type(name) is not str or name not in DEFERRED_PRESET_ALLOWLIST for name in sections)):
            raise InvalidDeferredPreset("setup_preset_section_not_allowed", "invalid replayed preset section list")
        deduped = list(dict.fromkeys(sections))
        replayed_set = set(deduped)
        state = self.read()
        if expected is not None and state["pending_preset_patches"] != expected:
            return state
        state["pending_preset_patches"] = [
            item for item in state["pending_preset_patches"]
            if item["section"] not in replayed_set
        ]
        state["replayed_preset_sections"] = deduped
        self.write(state)
        return state
