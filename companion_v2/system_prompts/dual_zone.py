"""Dual-zone safe prompt helpers separating editable style from locked runtime protocols.

Every structured-output system prompt entry is physically divided into two zones:

- Zone 1 (editable style / guidance): Customizable per role in 陪伴小屋 (tone,
  expression preferences, naturalness). Can be edited, reset, or disabled when
  ``can_disable=True``.
- Zone 2 (locked protocol): Read-only, code-enforced output schema or timing
  protocol appended directly by runtime code so user edits can never corrupt
  JSON decoders or private turn ordering.

This module lives strictly inside ``companion_v2`` and has zero host imports.
"""

from __future__ import annotations

from companion_v2.role_work.state.cycle_prompts import MAINTENANCE as CYCLE_MAINTENANCE

from . import background_rules as background


LOCKED_PROTOCOL_HEADER = "【程序锁定输出协议 · 只读不可修改】"
LOCKED_PROTOCOL_FOOTER = "【程序锁定输出协议结束】"

# Authoritative Zone 2 read-only runtime contracts paired with real, consumed
# structured-output catalog entries. Every string here is imported directly from
# the exact runtime constant enforced by the corresponding background service —
# zero drifting copies, zero cross-layer imports, and zero unconsumed placebo keys.
LOCKED_PROTOCOLS: dict[str, str] = {
    "contact_compose": background.CONTACT_FORMAT.strip(),
    "contact_plan": background.CONTACT_PLAN_FORMAT.strip(),
    "contact_write": background.CONTACT_WRITE_FORMAT.strip(),
    "proactive_judge": background.PROACTIVE_JUDGE_FORMAT.strip(),
    "state_maintenance": background.STATE_MAINTENANCE_FORMAT.strip(),
    "state_cycle": CYCLE_MAINTENANCE.strip(),
    "journal_diary": background.JOURNAL_DIARY_FORMAT.strip(),
    "journal_dream": background.JOURNAL_DREAM_FORMAT.strip(),
    "journal_derivatives": background.JOURNAL_DERIVE_FORMAT.strip(),
}


def locked_protocol_for(key: str) -> str:
    """Return the read-only locked protocol contract for any prompt key, or empty string."""
    return LOCKED_PROTOCOLS.get(key, "").strip()


def compose_dual_zone_prompt(
    key: str,
    custom_style: str | None = None,
    *,
    disabled: bool = False,
) -> str:
    """Compose Zone 1 (editable style) with tamper-proof Zone 2 (locked protocol)."""
    from .catalog import ENTRY_BY_KEY

    entry = ENTRY_BY_KEY[key]
    if disabled and entry.can_disable:
        style = ""
    elif isinstance(custom_style, str):
        stripped = custom_style.strip()
        style = stripped if stripped else ("" if entry.can_disable else entry.default.strip())
    else:
        style = entry.default.strip()

    protocol = locked_protocol_for(key)
    if not protocol:
        return style
    locked_block = f"{LOCKED_PROTOCOL_HEADER}\n{protocol}\n{LOCKED_PROTOCOL_FOOTER}"
    if not style:
        return locked_block
    return f"{style}\n\n{locked_block}"


def verify_protocol_integrity(assembled_prompt: str, key: str) -> bool:
    """Verify the locked Zone 2 protocol for ``key`` is present verbatim."""
    protocol = locked_protocol_for(key)
    if not protocol:
        return True
    if not isinstance(assembled_prompt, str):
        return False
    expected = f"{LOCKED_PROTOCOL_HEADER}\n{protocol}\n{LOCKED_PROTOCOL_FOOTER}"
    return expected in assembled_prompt and protocol in assembled_prompt
