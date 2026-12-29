"""Deterministic strict-JSON-schema pure-text tool-call recovery helper.

Pure-domain module (zero AstrBot / host imports). Many OpenAI-compatible relays
and open-weight models occasionally emit structured tool calls as plain text
using ``<tool_call>``, ``<function_call>``, ``<invoke>``, DSML
(``<｜DSML｜function_calls>`` / ``<|DSML|function_calls>``), or raw JSON blocks.

Design guardrails:
1. **Zero false triggers inside Markdown code blocks**: Fenced code blocks
   (```` ``` ```` / ``~~~``) and inline backtick spans are strictly masked so
   code examples, tutorials, and documentation never trigger tool execution.
2. **Strict JSON Schema validation**: Every recovered call must name an
   explicitly declared tool and satisfy its JSON Schema (``required``,
   ``type``, ``enum``, ``additionalProperties``, array item types, nested
   object properties). Invalid calls are NEVER silently coerced or executed;
   they are recorded in ``rejected_diagnostics``.
3. **Clean text stripping**: Valid tool-call envelopes (and recognized leaked
   envelopes for declared tools) are cleanly excised from visible prose.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import re
from typing import Any


@dataclass(frozen=True, slots=True)
class RecoveredToolCall:
    """One schema-validated tool call recovered from plain text."""

    name: str
    arguments: dict[str, Any]
    syntax: str
    span: tuple[int, int]


@dataclass(frozen=True, slots=True)
class RejectedToolCallDiagnostic:
    """Structured diagnostic explaining why a candidate text tool call was rejected."""

    name: str
    syntax: str
    reason: str
    span: tuple[int, int]


@dataclass(frozen=True, slots=True)
class TextToolCallRecoveryResult:
    """Combined recovery output with validated calls, cleaned prose, and diagnostics."""

    recovered_calls: tuple[RecoveredToolCall, ...] = ()
    cleaned_text: str = ""
    rejected_diagnostics: tuple[RejectedToolCallDiagnostic, ...] = ()
    stripped_spans: tuple[tuple[int, int], ...] = ()

    @property
    def has_recovered(self) -> bool:
        return bool(self.recovered_calls)


_FENCED_CODE_RE = re.compile(
    r"(?ms)^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?^[ \t]*\1[ \t]*(?:\n|$)"
)
_INLINE_CODE_RE = re.compile(r"(`+)([^`\n]+?)\1")

_TOOL_CALL_TAG_RE = re.compile(
    r"<(?P<tag>tool_call|function_call)\b[^>]*>(?P<body>.*?)</(?P=tag)\s*>",
    re.IGNORECASE | re.DOTALL,
)
_DSML_BLOCK_RE = re.compile(
    r"<[｜|]DSML[｜|]function_calls\s*>(?P<body>.*?)</[｜|]DSML[｜|]function_calls\s*>",
    re.IGNORECASE | re.DOTALL,
)
_DSML_INVOKE_RE = re.compile(
    r'<[｜|]DSML[｜|]invoke\s+name\s*=\s*["\'](?P<name>[^"\']+)["\'][^>]*>(?P<body>.*?)</[｜|]DSML[｜|]invoke\s*>',
    re.IGNORECASE | re.DOTALL,
)
_DSML_PARAM_RE = re.compile(
    r'<[｜|]DSML[｜|]parameter\s+name\s*=\s*["\'](?P<name>[^"\']+)["\'](?P<attrs>[^>]*)>(?P<value>.*?)</[｜|]DSML[｜|]parameter\s*>',
    re.IGNORECASE | re.DOTALL,
)
_XML_INVOKE_RE = re.compile(
    r'<invoke\s+name\s*=\s*["\'](?P<name>[^"\']+)["\'][^>]*>(?P<body>.*?)</invoke\s*>',
    re.IGNORECASE | re.DOTALL,
)
_XML_PARAM_RE = re.compile(
    r'<parameter\s+name\s*=\s*["\'](?P<name>[^"\']+)["\'](?P<attrs>[^>]*)>(?P<value>.*?)</parameter\s*>',
    re.IGNORECASE | re.DOTALL,
)
_STRING_ATTR_FALSE_RE = re.compile(r"""string\s*=\s*["']false["']""", re.IGNORECASE)


def _code_mask_spans(text: str) -> list[tuple[int, int]]:
    """Return sorted ``(start, end)`` spans covering fenced & inline Markdown code."""
    spans: list[tuple[int, int]] = []
    for match in _FENCED_CODE_RE.finditer(text):
        spans.append((match.start(), match.end()))
    for match in _INLINE_CODE_RE.finditer(text):
        start, end = match.start(), match.end()
        if not any(s <= start and end <= e for s, e in spans):
            spans.append((start, end))
    spans.sort()
    return spans


def _overlaps_any(start: int, end: int, spans: Sequence[tuple[int, int]]) -> bool:
    for s, e in spans:
        if start < e and s < end:
            return True
    return False


def _coerce_param_value(raw_value: str, *, attrs: str = "", schema: Mapping[str, Any] | None = None) -> Any:
    """Parse XML/DSML parameter text according to explicit attrs or JSON schema type."""
    stripped = raw_value.strip()
    expected_type = schema.get("type") if isinstance(schema, Mapping) else None
    if isinstance(expected_type, list):
        non_null = [t for t in expected_type if t != "null"]
        expected_type = non_null[0] if len(non_null) == 1 else None

    if _STRING_ATTR_FALSE_RE.search(attrs or "") or expected_type in ("integer", "number", "boolean", "array", "object"):
        try:
            return json.loads(stripped)
        except (TypeError, ValueError):
            pass
    if expected_type is None and stripped in ("true", "false", "null"):
        return json.loads(stripped)
    return raw_value if expected_type == "string" else stripped


def validate_json_schema_value(
    value: Any,
    schema: Mapping[str, Any] | None,
    *,
    path: str = "$",
) -> str | None:
    """Return ``None`` if *value* strictly satisfies *schema*, else an error reason."""
    if not isinstance(schema, Mapping) or not schema:
        return None

    if "anyOf" in schema and isinstance(schema["anyOf"], Sequence):
        errors = [
            validate_json_schema_value(value, branch, path=path)
            for branch in schema["anyOf"]
            if isinstance(branch, Mapping)
        ]
        if any(err is None for err in errors):
            return None
        return f"{path}: did not match anyOf branches"

    if "oneOf" in schema and isinstance(schema["oneOf"], Sequence):
        matches = sum(
            1
            for branch in schema["oneOf"]
            if isinstance(branch, Mapping) and validate_json_schema_value(value, branch, path=path) is None
        )
        if matches != 1:
            return f"{path}: expected exactly one oneOf match, got {matches}"
        return None

    if "enum" in schema and isinstance(schema["enum"], Sequence):
        if value not in schema["enum"]:
            return f"{path}: value {value!r} not in enum"

    if "const" in schema and value != schema["const"]:
        return f"{path}: value does not equal const"

    raw_type = schema.get("type")
    if raw_type is not None:
        allowed_types = (raw_type,) if isinstance(raw_type, str) else tuple(raw_type)
        type_ok = False
        for expected in allowed_types:
            if expected == "null" and value is None:
                type_ok = True
            elif expected == "boolean" and type(value) is bool:
                type_ok = True
            elif expected == "integer" and type(value) is int:
                type_ok = True
            elif expected == "number" and type(value) in (int, float):
                type_ok = True
            elif expected == "string" and isinstance(value, str):
                type_ok = True
            elif expected == "array" and isinstance(value, list):
                type_ok = True
            elif expected == "object" and isinstance(value, dict):
                type_ok = True
        if not type_ok:
            return f"{path}: expected type {allowed_types!r}, got {type(value).__name__}"

    if isinstance(value, str):
        min_len = schema.get("minLength")
        max_len = schema.get("maxLength")
        if type(min_len) is int and len(value) < min_len:
            return f"{path}: string shorter than minLength={min_len}"
        if type(max_len) is int and len(value) > max_len:
            return f"{path}: string longer than maxLength={max_len}"

    if type(value) in (int, float):
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if isinstance(minimum, (int, float)) and not isinstance(minimum, bool) and value < minimum:
            return f"{path}: number below minimum={minimum}"
        if isinstance(maximum, (int, float)) and not isinstance(maximum, bool) and value > maximum:
            return f"{path}: number above maximum={maximum}"

    if isinstance(value, list):
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        if type(min_items) is int and len(value) < min_items:
            return f"{path}: array shorter than minItems={min_items}"
        if type(max_items) is int and len(value) > max_items:
            return f"{path}: array longer than maxItems={max_items}"
        item_schema = schema.get("items")
        if isinstance(item_schema, Mapping):
            for idx, item in enumerate(value):
                err = validate_json_schema_value(item, item_schema, path=f"{path}[{idx}]")
                if err is not None:
                    return err

    if isinstance(value, dict):
        required = schema.get("required")
        if isinstance(required, Sequence) and not isinstance(required, (str, bytes)):
            for req_key in required:
                if req_key not in value:
                    return f"{path}: missing required field '{req_key}'"
        properties = schema.get("properties")
        prop_map = properties if isinstance(properties, Mapping) else {}
        if schema.get("additionalProperties") is False:
            unknown = [k for k in value if k not in prop_map]
            if unknown:
                return f"{path}: unexpected properties {unknown!r}"
        for prop_key, prop_val in value.items():
            prop_schema = prop_map.get(prop_key)
            if isinstance(prop_schema, Mapping):
                err = validate_json_schema_value(prop_val, prop_schema, path=f"{path}.{prop_key}")
                if err is not None:
                    return err
    return None


def _normalize_tool_schemas(
    tool_schemas: Mapping[str, Mapping[str, Any]] | Sequence[Any],
) -> dict[str, Mapping[str, Any]]:
    """Normalize either ``{name: schema}`` or OpenAI-style tool specs into ``{name: param_schema}``."""
    resolved: dict[str, Mapping[str, Any]] = {}
    if isinstance(tool_schemas, Mapping):
        for name, spec in tool_schemas.items():
            clean_name = str(name or "").strip()
            if not clean_name:
                continue
            if isinstance(spec, Mapping):
                if "parameters" in spec and isinstance(spec["parameters"], Mapping):
                    resolved[clean_name] = spec["parameters"]
                else:
                    resolved[clean_name] = spec
            else:
                resolved[clean_name] = {"type": "object"}
        return resolved

    for item in tool_schemas or ():
        if isinstance(item, Mapping):
            fn = item.get("function") if isinstance(item.get("function"), Mapping) else item
            name = str(fn.get("name") or "").strip()
            params = fn.get("parameters") if isinstance(fn.get("parameters"), Mapping) else {"type": "object"}
            if name:
                resolved[name] = params
        else:
            name = str(getattr(item, "name", "") or "").strip()
            params = getattr(item, "parameters", None)
            if name:
                resolved[name] = params if isinstance(params, Mapping) else {"type": "object"}
    return resolved


def _parse_json_tool_payload(
    obj: Any,
    *,
    require_explicit_args: bool = False,
) -> tuple[str, dict[str, Any]] | tuple[str, str]:
    """Extract ``(tool_name, args_dict)`` or ``(name, error_reason)`` from a JSON object."""
    if not isinstance(obj, Mapping):
        return "", "payload is not a JSON object"
    has_function_wrapper = (
        obj.get("type") == "function" and isinstance(obj.get("function"), Mapping)
    )
    source = obj.get("function") if isinstance(obj.get("function"), Mapping) else obj
    name = str(source.get("name") or source.get("tool") or "").strip()
    if not name:
        return "", "missing tool name"
    arg_keys = ("arguments", "parameters", "args")
    has_explicit_args = any(key in source for key in arg_keys) or any(key in obj for key in arg_keys)
    if require_explicit_args and not has_explicit_args and not has_function_wrapper:
        return "", "raw json lacks explicit arguments/parameters key"
    raw_args = None
    for key in arg_keys:
        if key in source:
            raw_args = source[key]
            break
    if raw_args is None:
        for key in arg_keys:
            if key in obj:
                raw_args = obj[key]
                break
    if raw_args is None:
        raw_args = {}
    if isinstance(raw_args, str):
        try:
            raw_args = json.loads(raw_args)
        except (TypeError, ValueError):
            return name, "arguments string is not valid JSON"
    if not isinstance(raw_args, dict):
        return name, "arguments must be a JSON object"
    return name, raw_args


def _parse_xml_parameters(
    body: str,
    *,
    param_pattern: re.Pattern[str],
    tool_schema: Mapping[str, Any] | None,
) -> tuple[dict[str, Any] | None, str | None]:
    matches = list(param_pattern.finditer(body))
    if matches:
        props = tool_schema.get("properties") if isinstance(tool_schema, Mapping) else {}
        prop_map = props if isinstance(props, Mapping) else {}
        args: dict[str, Any] = {}
        for m in matches:
            pname = m.group("name").strip()
            pschema = prop_map.get(pname) if isinstance(prop_map, Mapping) else None
            args[pname] = _coerce_param_value(
                m.group("value"),
                attrs=m.group("attrs") or "",
                schema=pschema if isinstance(pschema, Mapping) else None,
            )
        return args, None

    stripped = body.strip()
    if not stripped:
        return {}, None
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, dict):
                return parsed, None
            return None, "invoke JSON body is not an object"
        except (TypeError, ValueError):
            return None, "invoke body is not valid JSON or XML parameters"
    return None, "unparseable invoke body"


def recover_plaintext_tool_calls(
    text: str,
    tool_schemas: Mapping[str, Mapping[str, Any]] | Sequence[Any],
    *,
    allow_raw_json: bool = True,
) -> TextToolCallRecoveryResult:
    """Recover and strictly validate leaked plain-text tool calls outside code blocks."""
    if not isinstance(text, str) or not text:
        return TextToolCallRecoveryResult(cleaned_text=text if isinstance(text, str) else "")

    schema_map = _normalize_tool_schemas(tool_schemas)
    if not schema_map:
        return TextToolCallRecoveryResult(cleaned_text=text)

    code_spans = _code_mask_spans(text)
    claimed_spans: list[tuple[int, int]] = []
    recovered: list[RecoveredToolCall] = []
    rejected: list[RejectedToolCallDiagnostic] = []

    def _validate_and_record(
        name: str,
        args: Any,
        *,
        syntax: str,
        span: tuple[int, int],
        parse_error: str | None = None,
    ) -> bool:
        if parse_error is not None:
            rejected.append(RejectedToolCallDiagnostic(name=name, syntax=syntax, reason=parse_error, span=span))
            return False
        if name not in schema_map:
            rejected.append(
                RejectedToolCallDiagnostic(name=name, syntax=syntax, reason="undeclared_tool", span=span)
            )
            return False
        schema = schema_map[name]
        err = validate_json_schema_value(args, schema)
        if err is not None:
            rejected.append(
                RejectedToolCallDiagnostic(name=name, syntax=syntax, reason=f"schema_validation_failed: {err}", span=span)
            )
            return False
        recovered.append(RecoveredToolCall(name=name, arguments=dict(args), syntax=syntax, span=span))
        return True

    # 1. DSML blocks: <｜DSML｜function_calls>...
    for block in _DSML_BLOCK_RE.finditer(text):
        span = (block.start(), block.end())
        if _overlaps_any(*span, code_spans) or _overlaps_any(*span, claimed_spans):
            continue
        invokes = list(_DSML_INVOKE_RE.finditer(block.group("body")))
        if not invokes:
            rejected.append(
                RejectedToolCallDiagnostic(name="", syntax="dsml", reason="empty_dsml_block", span=span)
            )
            continue
        any_valid = False
        for inv in invokes:
            name = inv.group("name").strip()
            args, err = _parse_xml_parameters(
                inv.group("body"),
                param_pattern=_DSML_PARAM_RE,
                tool_schema=schema_map.get(name),
            )
            if _validate_and_record(name, args, syntax="dsml", span=span, parse_error=err):
                any_valid = True
        if any_valid:
            claimed_spans.append(span)

    # 2. <tool_call>{...}</tool_call> and <function_call>{...}</function_call>
    for match in _TOOL_CALL_TAG_RE.finditer(text):
        span = (match.start(), match.end())
        if _overlaps_any(*span, code_spans) or _overlaps_any(*span, claimed_spans):
            continue
        syntax = match.group("tag").lower()
        body = match.group("body").strip()
        try:
            payload = json.loads(body)
        except (TypeError, ValueError):
            rejected.append(
                RejectedToolCallDiagnostic(name="", syntax=syntax, reason="invalid_json", span=span)
            )
            continue
        name, parsed = _parse_json_tool_payload(payload)
        if isinstance(parsed, str):
            _validate_and_record(name, None, syntax=syntax, span=span, parse_error=parsed)
        elif _validate_and_record(name, parsed, syntax=syntax, span=span):
            claimed_spans.append(span)

    # 3. <invoke name="...">...</invoke>
    for match in _XML_INVOKE_RE.finditer(text):
        span = (match.start(), match.end())
        if _overlaps_any(*span, code_spans) or _overlaps_any(*span, claimed_spans):
            continue
        name = match.group("name").strip()
        args, err = _parse_xml_parameters(
            match.group("body"),
            param_pattern=_XML_PARAM_RE,
            tool_schema=schema_map.get(name),
        )
        if _validate_and_record(name, args, syntax="xml_invoke", span=span, parse_error=err):
            claimed_spans.append(span)

    # 4. Raw top-level JSON objects for declared tools (outside code blocks & claimed tags)
    if allow_raw_json and "{" in text:
        decoder = json.JSONDecoder()
        cursor = 0
        while cursor < len(text):
            start = text.find("{", cursor)
            if start < 0:
                break
            if _overlaps_any(start, start + 1, code_spans) or _overlaps_any(start, start + 1, claimed_spans):
                cursor = start + 1
                continue
            try:
                value, consumed = decoder.raw_decode(text[start:])
            except (ValueError, TypeError):
                cursor = start + 1
                continue
            end = start + consumed
            if _overlaps_any(start, end, code_spans) or _overlaps_any(start, end, claimed_spans):
                cursor = end
                continue
            name, parsed = _parse_json_tool_payload(value, require_explicit_args=True)
            if name and name in schema_map:
                if isinstance(parsed, str):
                    _validate_and_record(name, None, syntax="raw_json", span=(start, end), parse_error=parsed)
                elif _validate_and_record(name, parsed, syntax="raw_json", span=(start, end)):
                    claimed_spans.append((start, end))
                cursor = end
            else:
                cursor = start + 1

    if not claimed_spans:
        return TextToolCallRecoveryResult(
            recovered_calls=tuple(recovered),
            cleaned_text=text,
            rejected_diagnostics=tuple(rejected),
            stripped_spans=(),
        )

    claimed_spans.sort()
    pieces: list[str] = []
    pos = 0
    for s, e in claimed_spans:
        if s > pos:
            pieces.append(text[pos:s])
        pos = max(pos, e)
    if pos < len(text):
        pieces.append(text[pos:])
    cleaned = "".join(pieces)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return TextToolCallRecoveryResult(
        recovered_calls=tuple(recovered),
        cleaned_text=cleaned,
        rejected_diagnostics=tuple(rejected),
        stripped_spans=tuple(claimed_spans),
    )


__all__ = [
    "RecoveredToolCall",
    "RejectedToolCallDiagnostic",
    "TextToolCallRecoveryResult",
    "recover_plaintext_tool_calls",
    "validate_json_schema_value",
]
