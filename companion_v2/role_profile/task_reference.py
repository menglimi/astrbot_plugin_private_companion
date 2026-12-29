"""Reference the selected role's self page in background model tasks."""

import re

from companion_v2.role_profile.context import ConversationRoleProfileContext, FIELD_LABELS


_CORE_PERSONA_FIELDS = ("identity", "personality", "daily_habits", "world")
_CORE_PERSONA_MIN_CHARS = 400
_PROFILE_HEADER = "【角色稳定档案】"
_PROFILE_HEADER_RE = re.compile(r"(?:^|\n)(【角色稳定档案】)")
_PROFILE_FIELD_PREFIXES = tuple(f"- {label}：" for label in FIELD_LABELS.values())
_NON_PROFILE_BOUNDARY_PREFIXES = ("本轮呈现：", "本轮呈现方式：")


def _is_profile_continuation_paragraph(paragraph: str) -> bool:
    stripped = paragraph.lstrip()
    if not stripped:
        return False
    if stripped.startswith("【世界观落地"):
        return True
    return any(stripped.startswith(prefix) for prefix in _PROFILE_FIELD_PREFIXES)


def _is_non_profile_boundary(paragraph: str) -> bool:
    stripped = paragraph.lstrip()
    if not stripped:
        return False
    if stripped.startswith("【") and not stripped.startswith("【世界观落地"):
        return True
    return any(stripped.startswith(prefix) for prefix in _NON_PROFILE_BOUNDARY_PREFIXES)


def _role_profile_span(text: str) -> tuple[int, int] | None:
    """Return ``(start, end)`` of ``【角色稳定档案】`` without swallowing trailing non-profile blocks."""
    match = _PROFILE_HEADER_RE.search(text)
    if not match:
        return None
    start = match.start(1)
    # Split from header onwards into blank-line-delimited paragraphs with exact offsets.
    seps = list(re.finditer(r"\n[ \t]*\n+", text[start:]))
    if not seps:
        return start, len(text)
    paragraphs: list[tuple[int, int, str]] = []
    cursor = start
    for sep in seps:
        p_end = start + sep.start()
        paragraphs.append((cursor, p_end, text[cursor:p_end]))
        cursor = start + sep.end()
    paragraphs.append((cursor, len(text), text[cursor:]))

    end = paragraphs[0][1]
    idx = 1
    while idx < len(paragraphs):
        _, p_end, body = paragraphs[idx]
        if _is_profile_continuation_paragraph(body):
            end = p_end
            idx += 1
            continue
        if _is_non_profile_boundary(body):
            break
        # Allow internal blank lines inside a profile field ONLY if a known profile
        # bullet follows before any non-profile section header.
        has_later_profile_field = False
        for probe_idx in range(idx + 1, len(paragraphs)):
            probe_body = paragraphs[probe_idx][2]
            if _is_non_profile_boundary(probe_body):
                break
            if _is_profile_continuation_paragraph(probe_body):
                has_later_profile_field = True
                break
        if has_later_profile_field:
            end = p_end
            idx += 1
            continue
        break
    return start, end


def extract_role_profile_section(text: str | None) -> str:
    """Extract the ``【角色稳定档案】`` section from rendered text, or ``""``."""
    if not isinstance(text, str) or _PROFILE_HEADER not in text:
        return ""
    span = _role_profile_span(text)
    if span is None:
        return ""
    return text[span[0]:span[1]].strip()


def merge_role_profile_into_prefix(base_prefix: str, profile_section: str) -> str:
    """Ensure ``profile_section`` is preserved inside ``base_prefix`` without dropping persona prose.

    - Byte-identical no-op when ``profile_section`` is already present verbatim.
    - Replaces an older ``【角色稳定档案】`` section cleanly when the profile was edited,
      preserving trailing foreground sections (e.g. ``本轮呈现：...`` or ``【...】``).
    - Appends ``profile_section`` after the persona when absent.
    """
    if not isinstance(base_prefix, str):
        return base_prefix
    section = profile_section.strip() if isinstance(profile_section, str) else ""
    if not section:
        return base_prefix
    if section in base_prefix:
        return base_prefix
    if _PROFILE_HEADER in base_prefix:
        span = _role_profile_span(base_prefix)
        if span is not None:
            before = base_prefix[:span[0]].rstrip()
            after = base_prefix[span[1]:].lstrip()
            parts = [part for part in (before, section, after) if part]
            return "\n\n".join(parts)
    if not base_prefix.strip():
        return section
    return base_prefix.rstrip() + "\n\n" + section


class TaskRoleReference:
    """Render the selected role's stable profile for background model tasks."""

    def __init__(self, runtime):
        self.runtime = runtime
        self._context = ConversationRoleProfileContext(runtime)

    def profile_block(self, context, at) -> str:
        """Render only the ``【角色稳定档案】`` section without dropping host persona text."""
        try:
            snapshot = self._context.capture(context, at)
            if snapshot is None:
                return ""
            return self._context.instruction(snapshot, context).strip()
        except Exception:
            return ""

    def merge_into_prefix(self, base_prefix: str, context, at) -> str:
        """Merge the full ``【角色稳定档案】`` into a foreground/shared persona prefix."""
        block = self.profile_block(context, at)
        if not block:
            return base_prefix
        return merge_role_profile_into_prefix(base_prefix, block)

    def instruction(self, context, at, *, captured_persona=""):
        """Replace a full persona or supplement the captured persona with a sparse self page."""
        try:
            snapshot = self._context.capture(context, at)
            if snapshot is None:
                return ""
            rendered = self._context.instruction(snapshot, context)
            if not rendered or not captured_persona.strip():
                return rendered
            fields = snapshot["fields"]
            core_chars = sum(len(fields.get(name, "").strip()) for name in _CORE_PERSONA_FIELDS)
            if core_chars >= _CORE_PERSONA_MIN_CHARS:
                return rendered
            if rendered.strip() in captured_persona:
                return captured_persona
            return captured_persona.rstrip() + "\n\n" + rendered.lstrip()
        except Exception:
            # A missing or unreadable role profile must never stop an admitted task.
            return ""
