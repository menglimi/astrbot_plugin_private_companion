"""Reuse the host's tool schema validation across replies.

AstrBot checks a tool's JSON Schema against the draft 2020-12 meta-schema whenever a
``FunctionTool`` is constructed, and checks every tool again whenever a ``ToolSet`` is
constructed from a list. That is milliseconds per tool, and a reply builds the same
declarations and rewraps the same tools several times, on the event loop. Both checks
are a pure function of the declaration, so each distinct declaration is checked once.
"""

from astrbot.core.agent.tool import FunctionTool, ToolSet


_DECLARATION_LIMIT = 512
# Declaration -> the field values of the instance the host validated for it, without its schema.
_validated_fields: dict = {}


def init_validated_tool(tool, base, **declaration):
    """Initialise ``tool`` as ``base.__init__`` would, validating each distinct declaration once."""
    # repr tells a list from a tuple and True from 1, which the host's validator also does.
    key = (type(tool), repr(declaration))
    fields = _validated_fields.get(key)
    if fields is None:
        base.__init__(tool, **declaration)
        if len(_validated_fields) >= _DECLARATION_LIMIT:
            _validated_fields.clear()
        _validated_fields[key] = {name: value for name, value in vars(tool).items() if name != "parameters"}
        return
    vars(tool).update(fields)
    # Like the host's own initialiser, keep a copy of the schema's top level.
    tool.parameters = dict(declaration["parameters"])


def toolset_of(tools) -> ToolSet:
    """Put tools the host has already validated into a new ``ToolSet`` without validating them again."""
    tools = list(tools)
    if not all(isinstance(tool, FunctionTool) for tool in tools):
        return ToolSet(tools=tools)
    toolset = ToolSet()
    toolset.tools = tools
    return toolset
