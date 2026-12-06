"""Short-TTL in-memory snapshot cache for Perception dashboard & status APIs.

Host-layer only (``astrbot_host/``); never imported by ``companion_v2/``.
Entries are keyed by root controller object and invalidated immediately on
any relevant write mutation or RBAC / role-binding policy epoch change.
"""

from __future__ import annotations

from collections import OrderedDict
import copy
import threading
from time import monotonic
import weakref

DEFAULT_TTL_SECONDS = 20.0
SUMMARY_TTL_SECONDS = 15.0
_MAX_CONTROLLERS = 32
_MAX_ENTRIES_PER_CONTROLLER = 128

_LOCK = threading.Lock()
_STORES: OrderedDict[int, dict] = OrderedDict()
_AUTH_POLICY_TABLES = (
    "identity_bindings",
    "identity_grants",
    "identity_policy_metadata",
    "role_bindings",
    "subject_access_tiers",
    "object_policy_metadata",
    "access_objects",
    "object_access_shares",
    "account_links",
    "account_link_permissions",
    "conversation_routes",
    "persona_binding_events",
    "capability_role_selections",
)


def auth_policy_epoch(runtime):
    """Return a write-epoch tuple for identity/RBAC/role tables, or None when unsupported."""
    if runtime is None:
        return None
    epochs = getattr(runtime, "_table_write_epochs", None)
    schema_epoch = getattr(runtime, "_schema_mutation_epoch", None)
    if not isinstance(epochs, dict) or type(schema_epoch) is not int:
        return None
    lock = getattr(runtime, "_meta_cache_lock", None)
    if lock is not None:
        with lock:
            return (
                int(getattr(runtime, "_schema_mutation_epoch", schema_epoch)),
                *(int(epochs.get(table, 0)) for table in _AUTH_POLICY_TABLES),
            )
    return (schema_epoch, *(int(epochs.get(table, 0)) for table in _AUTH_POLICY_TABLES))


def root_controller(controller):
    """Unwrap TargetControllerView / InstallationControllerView to the host root."""
    seen = set()
    current = controller
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        parent = getattr(current, "controller", None)
        if parent is None or parent is current:
            break
        current = parent
    return current


def _drop_store(controller_id: int) -> None:
    with _LOCK:
        _STORES.pop(controller_id, None)


def _store_for(controller, *, create: bool = False):
    root = root_controller(controller)
    if root is None:
        return None
    cid = id(root)
    entry = _STORES.get(cid)
    if entry is not None:
        ref = entry.get("ref")
        if ref is not None and ref() is not root:
            _STORES.pop(cid, None)
            entry = None
        elif ref is None and entry.get("root_obj") is not root:
            _STORES.pop(cid, None)
            entry = None
    if entry is None:
        if not create:
            return None
        ref = None
        root_obj = None
        try:
            ref = weakref.ref(root)
            weakref.finalize(root, _drop_store, cid)
        except TypeError:
            # Test stubs such as SimpleNamespace cannot be weak-referenced.
            root_obj = root
        entry = {
            "ref": ref,
            "root_obj": root_obj,
            "items": OrderedDict(),
            "versions": {},
            "global_version": 0,
            "policy_epoch": 0,
            "inflight": {},
            "prewarm_tasks": set(),
            "prewarm_cancel_events": set(),
            "prewarm_thread_done": set(),
            "prewarm_generation": 0,
        }
        _STORES[cid] = entry
        _STORES.move_to_end(cid)
        while len(_STORES) > _MAX_CONTROLLERS:
            _STORES.popitem(last=False)
    else:
        _STORES.move_to_end(cid)
    return entry


def controller_policy_epoch(controller) -> int:
    """Return the monotonic in-memory auth/policy epoch for ``controller``."""
    with _LOCK:
        store = _store_for(controller, create=False)
        return int(store["policy_epoch"]) if store is not None else 0


def cache_version(controller, category: str) -> tuple[int, int]:
    """Return ``(global_version, category_version)`` for stale-write race checks."""
    with _LOCK:
        store = _store_for(controller, create=False)
        if store is None:
            return (0, 0)
        return (int(store["global_version"]), int(store["versions"].get(category, 0)))


def effective_auth_policy_epoch(runtime, controller=None):
    """Combine SQLite RBAC/role table write epochs with controller-level policy epoch."""
    return (auth_policy_epoch(runtime), controller_policy_epoch(controller))


def bump_auth_policy_epoch(controller) -> int:
    """Increment controller auth-policy epoch and immediately evict auth/summary caches."""
    with _LOCK:
        store = _store_for(controller, create=True)
        if store is None:
            return 0
        store["policy_epoch"] += 1
        epoch = int(store["policy_epoch"])
        evict = {"dashboard_auth", "dashboard_summary", "model", "materials", "semantic"}
        for category in evict:
            store["versions"][category] = store["versions"].get(category, 0) + 1
        for full_key in [k for k in store["items"] if k[0] in evict]:
            store["items"].pop(full_key, None)
        store["inflight"].clear()
        return epoch


def operator_cache_scope(operator, *, tier=None) -> tuple | None:
    """Build an immutable operator isolation tuple, or None when operator identity is missing."""
    if operator is None:
        return None
    binding_id = getattr(operator, "binding_id", "") or ""
    subject = getattr(operator, "subject", None)
    subject_kind = ""
    subject_id = ""
    if subject is not None:
        raw_kind = getattr(subject, "kind", "")
        subject_kind = raw_kind.value if hasattr(raw_kind, "value") else str(raw_kind or "")
        subject_id = str(getattr(subject, "subject_id", "") or "")
    principal = getattr(operator, "principal", None)
    principal_key = (
        str(getattr(principal, "host_id", "") or ""),
        str(getattr(principal, "platform", "") or ""),
        str(getattr(principal, "native_account_id", "") or ""),
    ) if principal is not None else ("", "", "")
    if not binding_id and not subject_id and not any(principal_key):
        return None
    binding_rev = getattr(operator, "binding_revision", 0) or 0
    op_policy_rev = getattr(operator, "policy_revision", 0) or 0
    if tier is not None:
        op_tier = tier.value if hasattr(tier, "value") else str(tier)
    else:
        raw_tier = getattr(operator, "tier", "") or ""
        op_tier = raw_tier.value if hasattr(raw_tier, "value") else str(raw_tier)
    raw_role = getattr(operator, "role", "") or ""
    op_role = raw_role.value if hasattr(raw_role, "value") else str(raw_role)
    raw_scope = getattr(operator, "scope", "") or ""
    op_scope = getattr(raw_scope, "key", None) or str(raw_scope)
    return (
        str(binding_id),
        int(binding_rev) if isinstance(binding_rev, int) else str(binding_rev),
        int(op_policy_rev) if isinstance(op_policy_rev, int) else str(op_policy_rev),
        (subject_kind, subject_id),
        principal_key,
        (op_tier, op_role, op_scope),
    )


def build_dashboard_summary_key(
    runtime,
    controller,
    context,
    scope: str,
    layer,
    operator,
    *,
    tier=None,
):
    """Build a fail-closed, operator- & policy-epoch-isolated dashboard summary cache key."""
    op_scope = operator_cache_scope(operator, tier=tier)
    if op_scope is None:
        return None
    layer_val = layer.value if hasattr(layer, "value") else str(layer)
    context_key = getattr(context, "key", "") or ""
    target_id = str(getattr(controller, "target_id", "") or "")
    role_id = str(getattr(controller, "role_id", "") or "")
    policy_epoch = effective_auth_policy_epoch(runtime, controller)
    return (
        context_key,
        target_id,
        role_id,
        str(scope),
        layer_val,
        policy_epoch,
        op_scope,
    )


def get_inflight_summary(controller, loop_id: int, summary_key):
    """Return an active in-flight summary task for ``(loop_id, summary_key)``, or None."""
    if summary_key is None:
        return None
    with _LOCK:
        store = _store_for(controller, create=False)
        if store is None:
            return None
        task = store["inflight"].get((loop_id, summary_key))
        if task is not None and task.done():
            store["inflight"].pop((loop_id, summary_key), None)
            return None
        return task


def set_inflight_summary(controller, loop_id: int, summary_key, task) -> None:
    """Register an active single-flight summary computation task."""
    if summary_key is None or task is None:
        return
    with _LOCK:
        store = _store_for(controller, create=True)
        if store is None:
            return
        store["inflight"][(loop_id, summary_key)] = task


def pop_inflight_summary(controller, loop_id: int, summary_key, task=None) -> None:
    """Remove an in-flight summary task entry when it completes or is invalidated."""
    if summary_key is None:
        return
    with _LOCK:
        store = _store_for(controller, create=False)
        if store is None:
            return
        key = (loop_id, summary_key)
        current = store["inflight"].get(key)
        if current is not None and (task is None or current is task):
            store["inflight"].pop(key, None)


def clear_inflight_summaries(controller) -> list:
    """Detach and return all registered in-flight summary tasks for ``controller``."""
    with _LOCK:
        store = _store_for(controller, create=False)
        if store is None:
            return []
        tasks = list(store["inflight"].values())
        store["inflight"].clear()
        return tasks


def register_prewarm_task(controller, task, cancel_event: threading.Event) -> int:
    """Track a background pre-warm task and its thread cancel event in the managed set."""
    with _LOCK:
        store = _store_for(controller, create=True)
        if store is None:
            return 0
        store["prewarm_tasks"].add(task)
        store["prewarm_cancel_events"].add(cancel_event)
        return int(store["prewarm_generation"])


def unregister_prewarm_task(controller, task, cancel_event: threading.Event | None = None) -> None:
    """Remove a completed/cancelled pre-warm task from the managed set."""
    with _LOCK:
        store = _store_for(controller, create=False)
        if store is None:
            return
        store["prewarm_tasks"].discard(task)
        if cancel_event is not None:
            store["prewarm_cancel_events"].discard(cancel_event)


def track_prewarm_thread_done(controller, done_event: threading.Event) -> None:
    """Register a threading.Event signalled when a pre-warm worker thread exits SQLite."""
    with _LOCK:
        store = _store_for(controller, create=True)
        if store is not None:
            store["prewarm_thread_done"].add(done_event)


def untrack_prewarm_thread_done(controller, done_event: threading.Event) -> None:
    with _LOCK:
        store = _store_for(controller, create=False)
        if store is not None:
            store["prewarm_thread_done"].discard(done_event)


def prewarm_generation(controller) -> int:
    with _LOCK:
        store = _store_for(controller, create=False)
        return int(store["prewarm_generation"]) if store is not None else 0


def active_prewarm_tasks(controller) -> tuple:
    """Return a snapshot of non-done managed pre-warm tasks for ``controller``."""
    with _LOCK:
        store = _store_for(controller, create=False)
        if store is None:
            return ()
        live = {t for t in store["prewarm_tasks"] if t is not None and not t.done()}
        store["prewarm_tasks"].intersection_update(live)
        return tuple(live)


def drain_prewarm_registry(controller) -> tuple[list, list[threading.Event]]:
    """Bump prewarm generation, signal all cancel events, and snapshot tasks & thread events."""
    with _LOCK:
        store = _store_for(controller, create=False)
        if store is None:
            return [], []
        store["prewarm_generation"] += 1
        for event in list(store["prewarm_cancel_events"]):
            event.set()
        store["prewarm_cancel_events"].clear()
        tasks = list(store["prewarm_tasks"])
        store["prewarm_tasks"].clear()
        thread_done = list(store["prewarm_thread_done"])
        store["prewarm_thread_done"].clear()
        return tasks, thread_done


def cache_get(
    controller, category: str, key, *, ttl_seconds: float = DEFAULT_TTL_SECONDS, copy_value: bool = True
):
    """Return ``(True, value)`` on a fresh hit, else ``(False, None)``."""
    now = monotonic()
    with _LOCK:
        store = _store_for(controller, create=False)
        if store is None:
            return False, None
        full_key = (category, key)
        record = store["items"].get(full_key)
        if record is None:
            return False, None
        ts, cat_ver, global_ver, value = record
        expected_cat_ver = store["versions"].get(category, 0)
        if (now - ts) > ttl_seconds or cat_ver != expected_cat_ver or global_ver != store["global_version"]:
            store["items"].pop(full_key, None)
            return False, None
        store["items"].move_to_end(full_key)
        return True, (copy.deepcopy(value) if copy_value else value)


def cache_set(controller, category: str, key, value, *, copy_value: bool = True) -> None:
    """Store a snapshot entry for ``(category, key)``."""
    stored = copy.deepcopy(value) if copy_value else value
    now = monotonic()
    with _LOCK:
        store = _store_for(controller, create=True)
        if store is None:
            return
        full_key = (category, key)
        cat_ver = store["versions"].get(category, 0)
        store["items"][full_key] = (now, cat_ver, store["global_version"], stored)
        store["items"].move_to_end(full_key)
        while len(store["items"]) > _MAX_ENTRIES_PER_CONTROLLER:
            store["items"].popitem(last=False)


def invalidate_perception_cache(controller, *categories: str) -> None:
    """Invalidate specific categories (plus ``dashboard_summary``) or all entries."""
    with _LOCK:
        store = _store_for(controller, create=False)
        if store is None:
            return
        store["inflight"].clear()
        if not categories:
            store["global_version"] += 1
            store["policy_epoch"] += 1
            store["items"].clear()
            return
        targets = set(categories)
        targets.add("dashboard_summary")
        if "dashboard_auth" in targets or "auth_policy" in targets:
            store["policy_epoch"] += 1
            targets.add("dashboard_auth")
        for category in targets:
            store["versions"][category] = store["versions"].get(category, 0) + 1
        for full_key in [k for k in store["items"] if k[0] in targets]:
            store["items"].pop(full_key, None)


__all__ = [
    "DEFAULT_TTL_SECONDS",
    "SUMMARY_TTL_SECONDS",
    "active_prewarm_tasks",
    "auth_policy_epoch",
    "build_dashboard_summary_key",
    "bump_auth_policy_epoch",
    "cache_get",
    "cache_set",
    "cache_version",
    "clear_inflight_summaries",
    "controller_policy_epoch",
    "drain_prewarm_registry",
    "effective_auth_policy_epoch",
    "get_inflight_summary",
    "invalidate_perception_cache",
    "operator_cache_scope",
    "pop_inflight_summary",
    "prewarm_generation",
    "register_prewarm_task",
    "root_controller",
    "set_inflight_summary",
    "track_prewarm_thread_done",
    "unregister_prewarm_task",
    "untrack_prewarm_thread_done",
]
