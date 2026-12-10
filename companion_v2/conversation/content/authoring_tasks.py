"""Dedicated model route for native Content creation."""

from companion_v2.execution.models import Lane
from companion_v2.model_gateway.models import MAX_MODEL_OUTPUT_TOKENS, ModelTaskProfile


DRAFT_KIND = "content.authoring.draft"
WRITING_KINDS = frozenset({DRAFT_KIND})
# One ceiling, two derived layers. The writing task declares AUTHORING_BUDGET_SECONDS
# and the model round that fills it must expire first, leaving AUTHORING_MARGIN_SECONDS
# for parsing and validating the returned draft. Without that gap both layers ended at
# the same instant, the supervising task always won the race (it starts first), and a
# slow writing model was reported as the supervisor's `timeout` instead of naming the
# model-level stop it actually hit.
AUTHORING_BUDGET_SECONDS = 180
AUTHORING_MARGIN_SECONDS = 30
AUTHORING_PROVIDER_TIMEOUT_SECONDS = AUTHORING_BUDGET_SECONDS - AUTHORING_MARGIN_SECONDS
AUTHORING_MIN_OUTPUT_TOKENS = 16_384
AUTHORING_DEFAULT_OUTPUT_TOKENS = AUTHORING_MIN_OUTPUT_TOKENS

PROMPTS = {
    DRAFT_KIND: "以当前角色完成用户明确要求的作品，延续时保持既有人物、主线与人工修订。",
}


def authoring_output_budget(configured, providers=(), *, maximum: int = MAX_MODEL_OUTPUT_TOKENS) -> int:
    """Return a generous independent output token budget for long-form authoring drafts.

    Layered budget contract across the host assembly pipeline:

    1. ``authoring_output_budget`` (this helper): computes a safe standalone/pre-registry
       default for ``content.authoring.draft`` by lifting low reply budgets to at least
       ``AUTHORING_MIN_OUTPUT_TOKENS`` (16384), preserving larger explicit host budgets
       up to ``maximum``, and clamping to declared ``providers`` limits when supplied.
    2. ``with_thinking_margins`` (``companion_v2.model_gateway.output_defaults``): applies
       the tiered registry floor (``HEAVY_STRUCTURED_KINDS`` = 16384) to freshly assembled
       host profiles in ``staging.py`` / ``multi_session.py`` without overriding any
       explicit per-task user configuration.
    3. ``ModelRouter`` (``companion_v2.model_gateway.routing``): performs the authoritative
       runtime clamp of registry defaults against the selected provider's declared
       ``maximum_output_tokens``, ensuring smaller models are never asked for more tokens
       than they can emit.
    """
    try:
        base = int(configured) if not isinstance(configured, bool) and configured is not None else 0
    except (TypeError, ValueError):
        base = 0
    budget = min(maximum, max(base, AUTHORING_MIN_OUTPUT_TOKENS))
    ceilings = [
        provider.maximum_output_tokens
        for provider in (providers or ())
        if type(getattr(provider, "maximum_output_tokens", None)) is int
        and provider.maximum_output_tokens > 0
    ]
    if ceilings:
        budget = min(budget, min(ceilings))
    return max(1, budget)


def authoring_profiles(provider, *, draft_tokens=AUTHORING_DEFAULT_OUTPUT_TOKENS,
                       timeout_seconds=AUTHORING_PROVIDER_TIMEOUT_SECONDS):
    return (ModelTaskProfile(DRAFT_KIND, Lane.BACKGROUND, provider, PROMPTS[DRAFT_KIND],
                             max_output_tokens=draft_tokens, timeout_seconds=timeout_seconds),)


__all__ = ["AUTHORING_BUDGET_SECONDS", "AUTHORING_DEFAULT_OUTPUT_TOKENS",
           "AUTHORING_MARGIN_SECONDS", "AUTHORING_MIN_OUTPUT_TOKENS",
           "AUTHORING_PROVIDER_TIMEOUT_SECONDS", "DRAFT_KIND", "PROMPTS", "WRITING_KINDS",
           "authoring_output_budget", "authoring_profiles"]
