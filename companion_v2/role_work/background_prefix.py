"""Shared invariant system-prompt prefix for background role life tasks.

Keeps ``role.state.maintain`` and ``calendar.plan`` byte-identical at the
system-prompt prefix boundary (persona + 【角色稳定档案】 + shared contract)
so consecutive background calls share KV / prompt cache instead of paying cold
prefill on every task switch. Task-specific and mode-specific contracts ride in
``PromptRequest.user_instruction`` (serialized into ``round_guidance``).

Pure ``companion_v2`` module: never imports host packages.
"""

from __future__ import annotations

import re


BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION = (
    "本轮是角色后台生活维护任务（状态维护或日程规划），严格保持当前角色人格、稳定档案、世界观与隐私边界。"
    "本轮具体任务规则、字段协议、约束条件与输出格式均位于用户消息的 round_guidance 中，请一并严格遵循且仅输出任务要求的合法 JSON 对象，不写聊天回复。"
)

BACKGROUND_ROLE_WORK_TASK_PROMPT = (
    "保持原人格与稳定档案；按本轮 round_guidance 完成后台角色状态维护或日程规划，仅输出任务要求的 JSON 对象。"
)

BACKGROUND_ROLE_WORK_OUTPUT_NOTE = (
    "本轮是后台角色生活任务（状态维护或日程规划）。严格按 round_guidance 中的字段协议仅输出合法 JSON 对象，不添加 Markdown 围栏、解释或聊天回复。"
)

_BACKGROUND_EXPRESSION_SECTION_RE = re.compile(
    r"(?:\n\n|\n|^)(【(?:回复表达|表达偏好)】[\s\S]*?)(?=\n\n【|\Z)"
)


def split_background_role_instruction(role_instruction: str) -> tuple[str, str]:
    """Keep the stable persona + 【角色稳定档案】 prefix identical across background tasks.

    Any trailing 【回复表达】 / 【表达偏好】 block attached to ``role_instruction`` is
    extracted into ``user_instruction`` (``round_guidance``) so ``role.state.maintain``
    and ``calendar.plan`` share a byte-identical system prompt prefix.
    """
    if not isinstance(role_instruction, str) or not role_instruction:
        return role_instruction, ""
    if "【回复表达】" not in role_instruction and "【表达偏好】" not in role_instruction:
        return role_instruction, ""
    extracted: list[str] = []

    def _collect(match: re.Match[str]) -> str:
        block = match.group(1).strip()
        if block:
            extracted.append(block)
        return ""

    cleaned = _BACKGROUND_EXPRESSION_SECTION_RE.sub(_collect, role_instruction).strip()
    if not extracted or not cleaned:
        return role_instruction, ""
    return cleaned, "\n\n".join(extracted)


__all__ = [
    "BACKGROUND_ROLE_WORK_OUTPUT_NOTE",
    "BACKGROUND_ROLE_WORK_SYSTEM_INSTRUCTION",
    "BACKGROUND_ROLE_WORK_TASK_PROMPT",
    "split_background_role_instruction",
]
