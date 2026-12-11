"""Reference the selected role's self page in background model tasks."""

from companion_v2.role_profile.context import ConversationRoleProfileContext


_CORE_PERSONA_FIELDS = ("identity", "personality", "daily_habits", "world")
_CORE_PERSONA_MIN_CHARS = 400


class TaskRoleReference:
    """Render the selected role's stable profile for background model tasks."""

    def __init__(self, runtime):
        self.runtime = runtime
        self._context = ConversationRoleProfileContext(runtime)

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
