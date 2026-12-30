"""隐私与现代触及类原生能力的默认授权。

这些能力直接读取用户所处的现实环境（桌面屏幕、摄像头、手机定位）或控制现实设备。
在私聊中默认受众是核心管理员；在公开群聊中默认禁止挂载高敏外设/隐私工具，仅当管理
员针对具体 ``group_id`` 显式开启 ``allow_sensitive_tools_in_group=True`` 后，才允许核心
管理员按群使用（且严禁在群聊回传原始截屏/摄像头图像）。
"""

import json
import threading
from weakref import WeakKeyDictionary

from companion_v2.foundation.refs import ScopeKind
from companion_v2.identity_policy.models import AuthorizationTier


_GROUP_SENSITIVE_EPOCH_LOCK = threading.Lock()
_GROUP_SENSITIVE_EPOCHS: WeakKeyDictionary[object, int] = WeakKeyDictionary()
_GROUP_SENSITIVE_CACHE: WeakKeyDictionary[object, tuple[int, dict[str, bool]]] = WeakKeyDictionary()


def group_sensitive_tools_epoch(runtime) -> int:
    """Return process-local monotonic revision for group sensitive-tool opt-ins."""
    if runtime is None:
        return 0
    with _GROUP_SENSITIVE_EPOCH_LOCK:
        try:
            return int(_GROUP_SENSITIVE_EPOCHS.get(runtime, 0))
        except TypeError:
            return 0


def _bump_group_sensitive_tools_epoch(runtime) -> None:
    if runtime is None:
        return
    with _GROUP_SENSITIVE_EPOCH_LOCK:
        try:
            next_epoch = int(_GROUP_SENSITIVE_EPOCHS.get(runtime, 0)) + 1
            _GROUP_SENSITIVE_EPOCHS[runtime] = next_epoch
            _GROUP_SENSITIVE_CACHE.pop(runtime, None)
        except TypeError:
            pass


PRIVACY_ACTIONS = frozenset((
    "screen.capture",
    "reality.snapshot.read",
    "reality.camera.observe",
))

# 现实设备控制类动作。
CORE_GROUP_ACTIONS = frozenset((
    "reality.device.list",
    "reality.device.status",
    "reality.device.inspect",
    "reality.device.control",
    "reality.device.action",
    "reality.operation.lookup",
))

# 公开群聊默认禁挂的高敏外设与隐私工具。
GROUP_SENSITIVE_ACTIONS = PRIVACY_ACTIONS | frozenset((
    "reality.device.control",
    "reality.device.action",
))

GROUP_SENSITIVE_TOOLS_METADATA_KEY = "privacy.group_sensitive_tools_allowlist.v1"


def subject_tier(runtime, subject) -> AuthorizationTier:
    """Read the subject's current access tier without mutating identity state."""
    row = runtime.read_one(
        "SELECT tier FROM subject_access_tiers WHERE subject_kind = ? AND subject_id = ?",
        (subject.kind.value, subject.subject_id),
    )
    return AuthorizationTier(row["tier"]) if row is not None else AuthorizationTier.STANDARD


def is_core(runtime, subject) -> bool:
    return subject_tier(runtime, subject) is AuthorizationTier.CORE


def group_sensitive_tools_allowed(runtime, context) -> bool:
    """Default-deny gate for mounting/invoking sensitive peripheral tools in public groups."""
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.GROUP:
        return True
    if getattr(context, "allow_sensitive_tools_in_group", False) is True:
        return True
    group_id = str(getattr(scope, "native_scope_id", "") or "").strip()
    if not group_id or runtime is None or not callable(getattr(runtime, "read_one", None)):
        return False
    epoch = group_sensitive_tools_epoch(runtime)
    with _GROUP_SENSITIVE_EPOCH_LOCK:
        try:
            cached = _GROUP_SENSITIVE_CACHE.get(runtime)
        except TypeError:
            cached = None
        if cached is not None and cached[0] == epoch:
            return bool(cached[1].get(group_id) is True)
    try:
        row = runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (GROUP_SENSITIVE_TOOLS_METADATA_KEY,),
        )
    except RuntimeError:
        raise
    except Exception:
        return False
    allowlist: dict[str, bool] = {}
    if row is not None:
        try:
            parsed = json.loads(row["value"])
            if isinstance(parsed, dict):
                allowlist = {str(k): bool(v) for k, v in parsed.items()}
        except (TypeError, ValueError):
            allowlist = {}
    with _GROUP_SENSITIVE_EPOCH_LOCK:
        try:
            if int(_GROUP_SENSITIVE_EPOCHS.get(runtime, 0)) == epoch:
                _GROUP_SENSITIVE_CACHE[runtime] = (epoch, allowlist)
        except TypeError:
            pass
    return bool(allowlist.get(group_id) is True)


def set_group_sensitive_tools_allowed(runtime, group_id: str, allowed: bool) -> dict[str, bool]:
    """Atomically toggle explicit per-group opt-in for sensitive peripheral tools."""
    target = str(group_id or "").strip()
    if not target:
        raise ValueError("group_id is required")
    if type(allowed) is not bool:
        raise ValueError("allowed must be boolean")
    with runtime.transaction() as connection:
        row = connection.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (GROUP_SENSITIVE_TOOLS_METADATA_KEY,),
        ).fetchone()
        try:
            stored = json.loads(row["value"]) if row is not None else {}
        except (TypeError, ValueError):
            stored = {}
        if not isinstance(stored, dict):
            stored = {}
        if allowed:
            stored[target] = True
        else:
            stored.pop(target, None)
        connection.execute(
            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (GROUP_SENSITIVE_TOOLS_METADATA_KEY,
             json.dumps(stored, ensure_ascii=False, sort_keys=True, separators=(",", ":"))),
        )
    _bump_group_sensitive_tools_epoch(runtime)
    return dict(stored)
