"""Host entry point for QQ Zone private-route access provisioning and tool gating."""

from __future__ import annotations

from datetime import datetime
import logging

from companion_v2.execution.models import TaskContext
from companion_v2.qzone.provisioning import (
    QZONE_ACTIONS,
    ensure_qzone_access as _ensure_qzone_access,
    is_qzone_action_enabled,
    prune_disabled_qzone_tools,
)


logger = logging.getLogger(__name__)


def ensure_qzone_access(
    application,
    context: TaskContext,
    *,
    observed_at: datetime,
) -> bool:
    """Adopt Qzone config and idempotently provision core-admin access when Qzone is enabled."""
    return _ensure_qzone_access(application, context, observed_at=observed_at, log=logger)


__all__ = [
    "QZONE_ACTIONS",
    "ensure_qzone_access",
    "is_qzone_action_enabled",
    "prune_disabled_qzone_tools",
]
