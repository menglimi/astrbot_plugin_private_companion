"""Registry defaults for each model task's output budget.

``model.max_output_tokens`` is a single island-wide number, and it was written
for a conversational reply. Structured tasks (learning, review, reflection,
planning, writing, ...) spend part of that same budget on reasoning before they
emit their JSON or body, so structured kinds register realistic tiered defaults
instead of a blanket 30000-token reservation:

- Compact structured JSON tasks (state maintenance, proactive compose/plan,
  style reviews, calendar planning, screen/phone/reality actions) default to
  8192 tokens.
- Heavier multi-item or long-form structured tasks (expression learning,
  self-review, memory reflection, diaries, dreams, reading, authoring drafts)
  default to 16384 tokens.
- Short tasks — replies, pokes, verdicts, ID selection — keep their small budgets.

The result is only a registry default: a value the user saved explicitly always
wins, and routing clamps the default to the selected provider's declared
capability. That clamp is why a provider that only declares 8192 still gets
8192: the plugin never asks a provider for more than it says it can emit.
"""

from __future__ import annotations

from dataclasses import replace
from types import MappingProxyType

from .models import MAX_MODEL_OUTPUT_TOKENS, ModelTaskProfile


# Realistic tiered defaults for structured tasks; provider or product ceilings
# clamp lower, and any larger explicit host or per-task user config still wins.
COMPACT_STRUCTURED_OUTPUT_TOKENS = 8_192
HEAVY_STRUCTURED_OUTPUT_TOKENS = 16_384
STRUCTURED_OUTPUT_TOKENS = HEAVY_STRUCTURED_OUTPUT_TOKENS

COMPACT_STRUCTURED_KINDS = frozenset({
    "role.expression.review",
    "role.expression.contact_review",
    "role.state.maintain",
    "proactive.compose",
    "proactive.plan",
    "role.journal.derive",
    "role.growth.progress",
    "calendar.plan",
    "screen.interpretation",
    "reality.text",
    "phone.act",
    "image.prompt_authoring",
})

HEAVY_STRUCTURED_KINDS = frozenset({
    "role.expression.learn",
    "role.self_review",
    "memory.reflect",
    "content.authoring.draft",
    "role.journal.diary",
    "role.journal.dream",
    "role.reading.consume",
})

STRUCTURED_KINDS = COMPACT_STRUCTURED_KINDS | HEAVY_STRUCTURED_KINDS

STRUCTURED_TASK_BUDGETS = MappingProxyType({
    **{kind: COMPACT_STRUCTURED_OUTPUT_TOKENS for kind in sorted(COMPACT_STRUCTURED_KINDS)},
    **{kind: HEAVY_STRUCTURED_OUTPUT_TOKENS for kind in sorted(HEAVY_STRUCTURED_KINDS)},
})

# kind -> (thinking factor, absolute floor). Short tasks keep the host default
# (factor 1, floor 0) unless they need a hard, small ceiling.
SHORT_TASK_BUDGETS = MappingProxyType({
    # Nothing but an ID list or a pass/block verdict.
    "role.journal.select": (1, 0),
    "proactive.judge": (1, 0),
    # Replies stay deliberately short and low-latency.
    "conversation.reply": (1, 0),
    # Thinking models spend hidden reasoning tokens before emitting the JSON reply.
    "conversation.poke_reply": (1, 4096),
    "conversation.image_review": (1, 0),
    "conversation.image_narration": (1, 0),
    "conversation.video_narration": (1, 0),
    "conversation.context_image_caption": (1, 0),
})

# One registry of every task kind and the budget basis it carries; registration
# tests compare this set with the live profiles so a new task cannot quietly
# inherit the reply budget.
THINKING_MARGIN = MappingProxyType({
    **{kind: (1, budget) for kind, budget in sorted(STRUCTURED_TASK_BUDGETS.items())},
    **SHORT_TASK_BUDGETS,
})


def default_output_tokens(kind: str, base: int, *, maximum: int = MAX_MODEL_OUTPUT_TOKENS) -> int:
    """Return the registry default output ceiling for one task kind.

    ``base`` is the host-wide default (``model.max_output_tokens``); the product
    ceiling bounds every result, so a task default can never exceed it. A larger
    explicit host value is kept rather than lowered back to the tier floor.
    """
    base = int(base) if isinstance(base, int) and not isinstance(base, bool) else 0
    if kind in STRUCTURED_TASK_BUDGETS:
        return max(1, min(maximum, max(base, STRUCTURED_TASK_BUDGETS[kind])))
    factor, floor = SHORT_TASK_BUDGETS.get(kind, (1, 0))
    return max(1, min(maximum, max(floor, base * factor)))


def with_thinking_margins(profiles):
    """Apply the table to freshly assembled task profiles.

    Only the registry default carried by each profile changes here; an explicit
    value saved by the user lives in configuration and keeps overriding it.
    """
    adjusted = []
    for index, profile in enumerate(profiles):
        if not isinstance(profile, ModelTaskProfile):
            raise TypeError(
                f"with_thinking_margins expected ModelTaskProfile at index {index}, "
                f"got {type(profile).__name__}"
            )
        adjusted.append(replace(
            profile,
            max_output_tokens=default_output_tokens(profile.kind, profile.max_output_tokens),
        ))
    return tuple(adjusted)
