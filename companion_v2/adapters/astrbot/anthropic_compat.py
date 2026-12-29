"""Translate unsupported root combinations without changing tool validation."""

from collections.abc import Mapping
from copy import deepcopy
import logging

logger = logging.getLogger(__name__)


def is_anthropic_provider(provider):
    """Prefer explicit transport types over names of wrappers or models."""
    config = getattr(provider, "provider_config", None)
    kind = str(config.get("type") or "").casefold() if isinstance(config, Mapping) else ""
    if kind.startswith(("openai", "googlegenai")):
        return False
    if any(cls.__name__ == "ProviderAnthropic" for cls in type(provider).__mro__):
        return True
    protocol = f"{kind} {type(provider).__module__}.{type(provider).__name__}".casefold()
    return "anthropic" in protocol or "claude" in protocol


def anthropic_parameters(parameters, *, index, name, action=None):
    """Return the original object when compatible, a detached schema otherwise."""
    keys = ("allOf", "anyOf", "oneOf")
    if not isinstance(parameters, dict) or not any(key in parameters for key in keys):
        return parameters
    schema = deepcopy(parameters)
    clauses = {key: schema.pop(key) for key in keys if key in schema}
    logger.debug("Anthropic tools.%d name=%s action=%s root=%s", index, name, action, sorted(clauses))
    # calendar.command: a single conditional can be lifted without losing
    # the create/revise requirements or making them mandatory for cancel.
    branches = clauses.get("allOf")
    conditional = {"if", "then", "else"}
    if (len(clauses) == 1 and isinstance(branches, list) and len(branches) == 1
            and isinstance(branches[0], dict) and "if" in branches[0]
            and branches[0].keys() <= conditional and conditional.isdisjoint(schema)):
        schema.update(branches[0])
    else:
        # An empty schema always matches. Apply the original constraints
        # inside then, preserving any existing conditional as a unit.
        for key in conditional:
            if key in schema:
                clauses[key] = schema.pop(key)
        schema.update({"if": {}, "then": clauses})
    return schema
