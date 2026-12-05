"""Host adapter converting pure-domain decision questions to AstrBot entities."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def _to_choice_question(question: Any) -> Any:
    try:
        from astrbot.core.provider.entities import DecisionChoiceQuestion
    except Exception:
        return question
    if isinstance(question, DecisionChoiceQuestion):
        return question
    if isinstance(question, Mapping):
        instructions = question.get("instructions")
        criteria = question.get("criteria")
    else:
        instructions = getattr(question, "instructions", None)
        criteria = getattr(question, "criteria", None)
    if isinstance(instructions, str) and isinstance(criteria, Mapping):
        return DecisionChoiceQuestion(instructions=instructions, criteria=dict(criteria))
    return question


class HostDecisionProviderAdapter:
    """Proxy an AstrBot DecisionProvider while translating domain choice questions."""

    def __init__(self, provider: Any) -> None:
        self._provider = provider

    def make_choice_question(self, *, instructions: str, criteria: Mapping[str, str]) -> Any:
        return _to_choice_question({"instructions": instructions, "criteria": dict(criteria)})

    async def ask(self, questions: Mapping[str, Any], *args: Any, **kwargs: Any) -> Any:
        adapted = {head: _to_choice_question(question) for head, question in questions.items()}
        return await self._provider.ask(adapted, *args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._provider, name)


def wrap_host_decision_provider(provider: Any) -> Any:
    if provider is None or isinstance(provider, HostDecisionProviderAdapter):
        return provider
    return HostDecisionProviderAdapter(provider)
