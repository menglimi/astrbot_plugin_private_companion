"""Optional default-OFF hot-prefix parallel rich-send orchestrator.

Pure-domain module (zero AstrBot / host imports). Allows decoupling body prose
generation from rich-media outbound placement (``At``, ``Reply`` alias, exact
``mN:idx`` context emoji borrow, or ``tool_result:call_id:idx`` image order).

Key invariants:
- **Default OFF** (``rich_send_orchestrator_enabled = False`` in classic mode;
  opt-in in Smart Upgrade).
- **Zero KV-Cache prefix drift**: captures a detached read-only
  ``HotPrefixSnapshot`` so the parallel sidecar call reuses the exact warmed
  request prefix without ever mutating the main request.
- **Zero body rewriting**: ``RichSendNode(kind="reply")`` is strictly a
  placement placeholder; the orchestrator can NEVER rewrite or inject prose.
- **100% graceful fail-open**: timeouts (default <= 2.5s), disabled state,
  invalid JSON, or forged references fall back cleanly to plain reply delivery.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
import json
import re
from typing import Any

from companion_v2.execution.models import digest


DEFAULT_RICH_SEND_ORCHESTRATOR_ENABLED = False
DEFAULT_RICH_SEND_TIMEOUT_SECONDS = 2.5
VALID_RICH_NODE_KINDS = frozenset(("reply", "at", "emoji", "pic"))
MAX_RICH_SEND_NODES = 8

_EMOJI_REF_RE = re.compile(r"^(?:m\d+:\d+|sticker:[A-Za-z0-9_.:-]{1,128})$")
_PIC_REF_RE = re.compile(r"^tool_result:[A-Za-z0-9_.:-]{1,128}:\d+$")

RICH_SEND_ORCHESTRATOR_SYSTEM_SUFFIX = (
    "仅输出一段紧凑 JSON 发送编排计划，不要写聊天正文或改写回复内容。"
    "字段：{\"quote_alias\": \"\"|\"mN\", \"attach_voice\": bool, "
    "\"nodes\": [{\"kind\": \"reply\"|\"at\"|\"emoji\"|\"pic\", \"ref\": \"...\"}]}。"
    "必须且仅保留一个 kind=\"reply\" 占位节点，只可使用本轮允许列表内的精确 ref。"
)


@dataclass(frozen=True, slots=True)
class HotPrefixSnapshot:
    """Detached immutable snapshot of a warmed model prompt prefix for KV-Cache reuse."""

    prefix_hash: str
    system_prompt: str
    messages: tuple[Mapping[str, Any], ...]
    model_id: str = ""
    estimated_prefix_tokens: int = 0

    @classmethod
    def capture(
        cls,
        *,
        system_prompt: str,
        messages: Sequence[Mapping[str, Any]],
        model_id: str = "",
    ) -> "HotPrefixSnapshot":
        # Detach shallow copies so parallel sidecar reads can never mutate live state.
        detached = tuple(dict(m) for m in (messages or ()) if isinstance(m, Mapping))
        p_hash = digest(["hot-prefix.v1", str(model_id or ""), str(system_prompt or ""), len(detached)])
        est_chars = len(str(system_prompt or "")) + sum(len(str(m.get("content") or "")) for m in detached)
        return cls(
            prefix_hash=p_hash,
            system_prompt=str(system_prompt or ""),
            messages=detached,
            model_id=str(model_id or ""),
            estimated_prefix_tokens=max(0, est_chars // 3),
        )


@dataclass(frozen=True, slots=True)
class RichSendNode:
    """One validated placement node in an outbound rich-send plan."""

    kind: str  # "reply" | "at" | "emoji" | "pic"
    ref: str = ""

    def __post_init__(self) -> None:
        clean_kind = str(self.kind or "").strip().lower()
        if clean_kind not in VALID_RICH_NODE_KINDS:
            raise ValueError(f"unsupported rich send node kind: {self.kind!r}")
        clean_ref = str(self.ref or "").strip()[:160]
        if clean_kind == "reply":
            clean_ref = ""
        object.__setattr__(self, "kind", clean_kind)
        object.__setattr__(self, "ref", clean_ref)

    def to_dict(self) -> dict[str, str]:
        return {"kind": self.kind, **({"ref": self.ref} if self.ref else {})}


@dataclass(frozen=True, slots=True)
class RichSendPlan:
    """Validated outbound placement plan (never carries or rewrites body prose)."""

    quote_alias: str = ""
    attach_voice: bool = False
    nodes: tuple[RichSendNode, ...] = (RichSendNode("reply"),)
    source: str = "default"
    prefix_hash: str = ""
    fallback_reason: str = ""

    def before_reply_nodes(self) -> tuple[RichSendNode, ...]:
        out: list[RichSendNode] = []
        for node in self.nodes:
            if node.kind == "reply":
                break
            out.append(node)
        return tuple(out)

    def after_reply_nodes(self) -> tuple[RichSendNode, ...]:
        seen_reply = False
        out: list[RichSendNode] = []
        for node in self.nodes:
            if node.kind == "reply":
                seen_reply = True
                continue
            if seen_reply:
                out.append(node)
        return tuple(out)

    def to_dict(self) -> dict[str, Any]:
        return {
            "quote_alias": self.quote_alias,
            "attach_voice": self.attach_voice,
            "nodes": [node.to_dict() for node in self.nodes],
            "source": self.source,
            "prefix_hash": self.prefix_hash,
            "fallback_reason": self.fallback_reason,
        }


def default_rich_send_plan(*, reason: str = "default", prefix_hash: str = "") -> RichSendPlan:
    """Return the safe fallback plan that delivers the plain reply untouched."""
    return RichSendPlan(
        quote_alias="",
        attach_voice=False,
        nodes=(RichSendNode("reply"),),
        source="fallback" if reason != "default" else "default",
        prefix_hash=prefix_hash,
        fallback_reason=reason,
    )


def validate_rich_send_plan(
    raw: Any,
    *,
    valid_aliases: Collection[str] = (),
    valid_member_ids: Collection[str] = (),
    valid_emoji_refs: Collection[str] = (),
    valid_pic_refs: Collection[str] = (),
    prefix_hash: str = "",
) -> RichSendPlan:
    """Strictly validate an orchestrator JSON payload against allowed references."""
    if isinstance(raw, RichSendPlan):
        return raw
    payload = raw
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped.startswith("```"):
            stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", stripped, flags=re.IGNORECASE | re.DOTALL).strip()
        try:
            payload = json.loads(stripped)
        except (TypeError, ValueError) as exc:
            raise ValueError("rich send plan is not valid JSON") from exc
    if not isinstance(payload, Mapping):
        raise ValueError("rich send plan must be a JSON object")

    allowed_aliases = {str(a).strip().strip("[]") for a in (valid_aliases or ()) if str(a).strip()}
    allowed_members = {str(m).strip() for m in (valid_member_ids or ()) if str(m).strip()}
    allowed_emojis = {str(e).strip() for e in (valid_emoji_refs or ()) if str(e).strip()}
    allowed_pics = {str(p).strip() for p in (valid_pic_refs or ()) if str(p).strip()}

    raw_quote = str(payload.get("quote_alias") or "").strip().strip("[]")
    quote_alias = raw_quote if (raw_quote and raw_quote in allowed_aliases) else ""
    attach_voice = payload.get("attach_voice") is True

    raw_nodes = payload.get("nodes")
    if not isinstance(raw_nodes, Sequence) or isinstance(raw_nodes, (str, bytes)):
        raise ValueError("rich send plan nodes must be a list")

    validated_nodes: list[RichSendNode] = []
    reply_count = 0
    for item in raw_nodes[:MAX_RICH_SEND_NODES]:
        if not isinstance(item, Mapping):
            continue
        kind = str(item.get("kind") or item.get("type") or "").strip().lower()
        if kind not in VALID_RICH_NODE_KINDS:
            continue
        # Reject prose rewriting attempts strictly: reply node ignores any text field.
        if kind == "reply":
            if reply_count == 0:
                validated_nodes.append(RichSendNode("reply"))
                reply_count += 1
            continue
        ref = str(item.get("ref") or item.get("source") or item.get("target") or "").strip()
        if kind == "at":
            if ref and ref in allowed_members:
                validated_nodes.append(RichSendNode("at", ref=ref))
        elif kind == "emoji":
            if ref and ref in allowed_emojis and _EMOJI_REF_RE.fullmatch(ref):
                validated_nodes.append(RichSendNode("emoji", ref=ref))
        elif kind == "pic":
            if ref and ref in allowed_pics and _PIC_REF_RE.fullmatch(ref):
                validated_nodes.append(RichSendNode("pic", ref=ref))

    if reply_count == 0:
        validated_nodes.insert(0, RichSendNode("reply"))

    return RichSendPlan(
        quote_alias=quote_alias,
        attach_voice=attach_voice,
        nodes=tuple(validated_nodes),
        source="orchestrator",
        prefix_hash=prefix_hash,
    )


class HotPrefixRichSendOrchestrator:
    """Async parallel rich-send planner that reuses a warmed KV-Cache prefix."""

    def __init__(
        self,
        *,
        enabled: bool = DEFAULT_RICH_SEND_ORCHESTRATOR_ENABLED,
        timeout_seconds: float = DEFAULT_RICH_SEND_TIMEOUT_SECONDS,
    ) -> None:
        self.enabled = bool(enabled)
        self.timeout_seconds = max(0.2, min(10.0, float(timeout_seconds)))

    async def plan_parallel(
        self,
        *,
        snapshot: HotPrefixSnapshot,
        invoker: Callable[[HotPrefixSnapshot, dict[str, Any]], Awaitable[Any]] | None,
        valid_aliases: Collection[str] = (),
        valid_member_ids: Collection[str] = (),
        valid_emoji_refs: Collection[str] = (),
        valid_pic_refs: Collection[str] = (),
    ) -> RichSendPlan:
        """Run parallel rich-send planning; always fails open to safe default plan."""
        if not self.enabled:
            return default_rich_send_plan(reason="disabled", prefix_hash=snapshot.prefix_hash)
        if not callable(invoker):
            return default_rich_send_plan(reason="no_invoker", prefix_hash=snapshot.prefix_hash)
        if not (valid_aliases or valid_member_ids or valid_emoji_refs or valid_pic_refs):
            return default_rich_send_plan(reason="no_rich_candidates", prefix_hash=snapshot.prefix_hash)

        sidecar_payload = {
            "instruction": RICH_SEND_ORCHESTRATOR_SYSTEM_SUFFIX,
            "allowed_aliases": sorted({str(a).strip().strip("[]") for a in valid_aliases if str(a).strip()})[:16],
            "allowed_member_ids": sorted({str(m).strip() for m in valid_member_ids if str(m).strip()})[:16],
            "allowed_emoji_refs": sorted({str(e).strip() for e in valid_emoji_refs if str(e).strip()})[:16],
            "allowed_pic_refs": sorted({str(p).strip() for p in valid_pic_refs if str(p).strip()})[:16],
        }
        try:
            raw = await asyncio.wait_for(
                invoker(snapshot, sidecar_payload),
                timeout=self.timeout_seconds,
            )
            return validate_rich_send_plan(
                raw,
                valid_aliases=valid_aliases,
                valid_member_ids=valid_member_ids,
                valid_emoji_refs=valid_emoji_refs,
                valid_pic_refs=valid_pic_refs,
                prefix_hash=snapshot.prefix_hash,
            )
        except TimeoutError:
            return default_rich_send_plan(reason="timeout_fail_open", prefix_hash=snapshot.prefix_hash)
        except Exception as exc:
            return default_rich_send_plan(
                reason=f"error_fail_open:{type(exc).__name__}",
                prefix_hash=snapshot.prefix_hash,
            )


__all__ = [
    "DEFAULT_RICH_SEND_ORCHESTRATOR_ENABLED",
    "DEFAULT_RICH_SEND_TIMEOUT_SECONDS",
    "HotPrefixRichSendOrchestrator",
    "HotPrefixSnapshot",
    "MAX_RICH_SEND_NODES",
    "RICH_SEND_ORCHESTRATOR_SYSTEM_SUFFIX",
    "RichSendNode",
    "RichSendPlan",
    "VALID_RICH_NODE_KINDS",
    "default_rich_send_plan",
    "validate_rich_send_plan",
]
