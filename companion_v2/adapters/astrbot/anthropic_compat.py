"""Translate unsupported root combinations without changing tool validation."""

from copy import deepcopy
import logging

logger = logging.getLogger(__name__)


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
