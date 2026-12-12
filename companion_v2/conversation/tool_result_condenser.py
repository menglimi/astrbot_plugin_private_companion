"""Opt-in long tool-result condenser with bounded TTL handle store.

Clean-room pure domain module (zero host / AstrBot imports, zero natural-language
wordlists, opt-in by default so existing tool flows are never broken).

When a tool payload exceeds ``threshold_chars`` (default ``2000`` chars):
1. The lossless original payload is stored in :class:`ToolResultHandleStore`
   under a short opaque ``handle_id`` with bounded capacity and TTL expiration.
2. A compact ``<= 600``-char condensed representation is returned for history
   injection — produced either by an optional lightweight zero-parent-context
   async summarizer callback OR by a deterministic head + structural-anchor
   extractor (preserving URLs, file paths, IDs/UUIDs/hashes, and JSON keys).
3. Whenever the model needs exact details later, it calls
   ``read_tool_result(handle_id, keyword="", offset=0, limit=1200)`` to fetch
   either keyword-matched snippets or paginated slices on demand.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
import hashlib
import json
import math
import re
import time
from typing import Any


# Pure syntax-only structural anchor detectors (ZERO natural-language wordlists).
_URL_RE = re.compile(r"https?://[^\s\"'<>\]\)]+", re.IGNORECASE)
_PATH_RE = re.compile(
    r"(?:[A-Za-z]:\\(?:[^\s\"'<>|*?\\]+\\)*[^\s\"'<>|*?\\]+|/(?:[A-Za-z0-9._-]+/)+[A-Za-z0-9._-]+)"
)
_STRUCTURED_ID_RE = re.compile(
    r"(?:\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
    r"|\b[A-Za-z_]*id\s*[:=]\s*\"?[A-Za-z0-9_.:/-]{2,48}\"?"
    r"|#[1-9]\d{0,6}\b)",
    re.IGNORECASE,
)


CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS = 3500
CONSERVATIVE_LOSSLESS_MAX_CONDENSED_CHARS = 800


@dataclass(frozen=True)
class ToolCondenserConfig:
    """Opt-in configuration for condensing oversized tool results."""

    enabled: bool = False
    threshold_chars: int = 2000
    max_condensed_chars: int = 600
    ttl_seconds: float = 1800.0
    max_handles: int = 128
    max_payload_chars: int = 200_000

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("tool condenser enabled flag must be bool")
        if type(self.threshold_chars) is not int or self.threshold_chars < 100:
            raise ValueError("threshold_chars must be an integer >= 100")
        if type(self.max_condensed_chars) is not int or self.max_condensed_chars < 120:
            raise ValueError("max_condensed_chars must be an integer >= 120")
        if (
            isinstance(self.ttl_seconds, bool)
            or not isinstance(self.ttl_seconds, (int, float))
            or not math.isfinite(self.ttl_seconds)
            or float(self.ttl_seconds) <= 0.0
        ):
            raise ValueError("ttl_seconds must be a positive finite float")
        if type(self.max_handles) is not int or self.max_handles < 1:
            raise ValueError("max_handles must be an integer >= 1")
        if type(self.max_payload_chars) is not int or self.max_payload_chars < 1000:
            raise ValueError("max_payload_chars must be an integer >= 1000")

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> "ToolCondenserConfig":
        if not isinstance(raw, Mapping):
            return cls()
        kwargs: dict[str, Any] = {}
        if "enabled" in raw:
            kwargs["enabled"] = bool(raw["enabled"])
        for int_key in ("threshold_chars", "max_condensed_chars", "max_handles", "max_payload_chars"):
            if int_key in raw and raw[int_key] is not None and not isinstance(raw[int_key], bool):
                kwargs[int_key] = int(raw[int_key])
        if "ttl_seconds" in raw and raw["ttl_seconds"] is not None:
            kwargs["ttl_seconds"] = float(raw["ttl_seconds"])
        return cls(**kwargs)

    @classmethod
    def conservative_lossless(
        cls,
        *,
        threshold_chars: int = CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS,
        max_condensed_chars: int = CONSERVATIVE_LOSSLESS_MAX_CONDENSED_CHARS,
        ttl_seconds: float = 1800.0,
        max_handles: int = 128,
        max_payload_chars: int = 200_000,
    ) -> "ToolCondenserConfig":
        """Conservative lossless preset: high >=3500 char floor + 800 char summary + handle recovery."""
        return cls(
            enabled=True,
            threshold_chars=max(CONSERVATIVE_LOSSLESS_THRESHOLD_CHARS, int(threshold_chars)),
            max_condensed_chars=int(max_condensed_chars),
            ttl_seconds=float(ttl_seconds),
            max_handles=int(max_handles),
            max_payload_chars=int(max_payload_chars),
        )


@dataclass(frozen=True)
class StoredToolResult:
    """One stored full tool payload tracked by handle ID, session scope, and expiration."""

    handle_id: str
    tool_name: str
    payload: str
    char_count: int
    sha256: str
    created_at: float
    expires_at: float
    scope: str = ""


@dataclass(frozen=True)
class CondensedToolResult:
    """Output of condensing a tool payload."""

    condensed: bool
    text: str
    handle_id: str | None
    original_chars: int
    condensed_chars: int
    used_summarizer: bool = False


class ToolResultHandleStore:
    """Bounded in-memory LRU + TTL store for oversized original tool payloads."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 1800.0,
        max_handles: int = 128,
        max_payload_chars: int = 200_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_seconds = max(0.01, float(ttl_seconds))
        self.max_handles = max(1, int(max_handles))
        self.max_payload_chars = max(1000, int(max_payload_chars))
        self._clock = clock
        self._seq = 0
        self._entries: OrderedDict[tuple[str, str], StoredToolResult] = OrderedDict()

    def prune_expired(self) -> int:
        now = float(self._clock())
        expired = [entry_key for entry_key, entry in self._entries.items() if now >= entry.expires_at]
        for entry_key in expired:
            self._entries.pop(entry_key, None)
        return len(expired)

    def put(
        self,
        payload: str,
        *,
        tool_name: str = "",
        ttl_seconds: float | None = None,
        stable_handle: bool = False,
        scope: str = "",
    ) -> StoredToolResult:
        self.prune_expired()
        text = str(payload or "")
        if len(text) > self.max_payload_chars:
            text = text[: self.max_payload_chars]
        now = float(self._clock())
        eff_ttl = self.ttl_seconds if ttl_seconds is None else max(0.01, float(ttl_seconds))
        cleaned_tool = str(tool_name or "").strip()[:64]
        cleaned_scope = str(scope or "").strip()
        digest_hex = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
        if stable_handle:
            key_digest = hashlib.sha256(
                f"{cleaned_scope}\0{cleaned_tool}\0{digest_hex}".encode("utf-8", errors="replace")
            ).hexdigest()
            handle_id = f"tr_{key_digest[:12]}"
        else:
            self._seq += 1
            handle_id = f"tr_{digest_hex[:10]}_{self._seq:x}"
        entry = StoredToolResult(
            handle_id=handle_id,
            tool_name=cleaned_tool,
            payload=text,
            char_count=len(text),
            sha256=digest_hex,
            created_at=now,
            expires_at=now + eff_ttl,
            scope=cleaned_scope,
        )
        entry_key = (cleaned_scope, handle_id)
        self._entries[entry_key] = entry
        self._entries.move_to_end(entry_key)
        while len(self._entries) > self.max_handles:
            self._entries.popitem(last=False)
        return entry

    def get(self, handle_id: str, *, scope: str = "") -> StoredToolResult | None:
        if not isinstance(handle_id, str) or not handle_id.strip():
            return None
        entry_key = (str(scope or "").strip(), handle_id.strip())
        entry = self._entries.get(entry_key)
        if entry is None:
            return None
        now = float(self._clock())
        if now >= entry.expires_at:
            self._entries.pop(entry_key, None)
            return None
        self._entries.move_to_end(entry_key)
        return entry

    def __len__(self) -> int:
        self.prune_expired()
        return len(self._entries)

    def read_tool_result(
        self,
        handle_id: str,
        *,
        scope: str = "",
        keyword: str = "",
        offset: int = 0,
        limit: int = 1200,
    ) -> dict[str, Any]:
        """Retrieve paginated slice or literal keyword snippets from a stored handle."""
        entry = self.get(handle_id, scope=scope)
        if entry is None:
            return {
                "ok": False,
                "code": "handle_not_found_or_expired",
                "handle_id": str(handle_id or ""),
                "content": "",
            }
        safe_offset = max(0, int(offset))
        safe_limit = max(1, min(16000, int(limit)))
        cleaned_kw = str(keyword or "").strip()

        if cleaned_kw:
            kw_folded = cleaned_kw.casefold()
            lines = entry.payload.splitlines()
            matched_chunks: list[str] = []
            if len(lines) > 1:
                for line_no, line in enumerate(lines, start=1):
                    if kw_folded in line.casefold():
                        matched_chunks.append(f"L{line_no}: {line}")
            else:
                # Single-line payload (e.g., minified JSON): extract centered windows.
                lowered = entry.payload.casefold()
                pos = 0
                while True:
                    hit = lowered.find(kw_folded, pos)
                    if hit < 0:
                        break
                    win_start = max(0, hit - 120)
                    win_end = min(len(entry.payload), hit + len(cleaned_kw) + 180)
                    matched_chunks.append(entry.payload[win_start:win_end])
                    pos = win_end
                    if len(matched_chunks) >= 64:
                        break
            joined = "\n".join(matched_chunks)
            page = joined[safe_offset : safe_offset + safe_limit]
            next_offset = safe_offset + len(page)
            return {
                "ok": True,
                "mode": "keyword",
                "handle_id": entry.handle_id,
                "tool_name": entry.tool_name,
                "keyword": cleaned_kw,
                "match_count": len(matched_chunks),
                "offset": safe_offset,
                "next_offset": next_offset,
                "total_chars": len(joined),
                "has_more": next_offset < len(joined),
                "content": page,
            }

        page = entry.payload[safe_offset : safe_offset + safe_limit]
        next_offset = safe_offset + len(page)
        return {
            "ok": True,
            "mode": "slice",
            "handle_id": entry.handle_id,
            "tool_name": entry.tool_name,
            "offset": safe_offset,
            "next_offset": next_offset,
            "total_chars": entry.char_count,
            "has_more": next_offset < entry.char_count,
            "content": page,
        }


def _extract_structural_anchors(payload: str, *, max_refs: int = 6) -> list[str]:
    """Extract syntax-only refs (URLs, file paths, structured IDs, JSON keys) without wordlists."""
    refs: list[str] = []
    seen: set[str] = set()

    def _add(val: str) -> None:
        cleaned = val.strip().rstrip(".,;:")
        if not cleaned or len(cleaned) > 96:
            return
        key = cleaned.casefold()
        if key in seen:
            return
        seen.add(key)
        refs.append(cleaned)

    sample = payload[:24000]
    for pattern in (_URL_RE, _PATH_RE, _STRUCTURED_ID_RE):
        for match in pattern.finditer(sample):
            _add(match.group(0))
            if len(refs) >= max_refs:
                return refs

    stripped = sample.lstrip()
    if stripped.startswith("{") and len(refs) < max_refs:
        try:
            parsed = json.loads(payload)
            if isinstance(parsed, dict):
                keys = [str(k) for k in list(parsed.keys())[:8]]
                if keys:
                    _add("keys=" + ",".join(keys))
        except Exception:
            pass
    return refs


def deterministic_condense_payload(
    payload: str,
    *,
    handle_id: str,
    tool_name: str = "",
    max_chars: int = 600,
    footer: str | None = None,
    include_lookup_hint: bool = True,
    lookup_tool_name: str = "read_tool_result",
) -> str:
    """Deterministically condense ``payload`` to ``<= max_chars`` keeping head + IDs/URLs/paths."""
    budget = max(120, int(max_chars))
    label = f" tool={tool_name}" if tool_name else ""
    header = f"[condensed{label} chars={len(payload)} handle={handle_id}]"
    resolved_tool = str(lookup_tool_name or "read_tool_result").strip() or "read_tool_result"
    if isinstance(footer, str) and footer.strip():
        resolved_footer = footer.strip()
    elif include_lookup_hint:
        resolved_footer = f'Use {resolved_tool}(handle_id="{handle_id}", keyword="", offset=0) for full details.'
    else:
        resolved_footer = f"[handle={handle_id} archived from {len(payload)} chars]"
    if len(header) + len(resolved_footer) + 2 >= budget:
        combined = f"{header}\n{resolved_footer}"
        return combined[:budget]

    anchors = _extract_structural_anchors(payload, max_refs=6)
    anchor_line = ("refs: " + " | ".join(anchors)) if anchors else ""
    fixed_len = len(header) + len(resolved_footer) + 2
    if anchor_line and fixed_len + len(anchor_line) + 1 <= budget - 48:
        body_budget = budget - fixed_len - len(anchor_line) - 1
    else:
        anchor_line = ""
        body_budget = budget - fixed_len

    # Preserve non-empty leading lines / head excerpt within remaining budget.
    lines = [line.strip() for line in payload[: max(body_budget * 3, 1200)].splitlines() if line.strip()]
    head_raw = "\n".join(lines[:6]) if lines else " ".join(payload[:body_budget].split())
    if len(head_raw) > body_budget:
        if body_budget > 3:
            head_excerpt = head_raw[: body_budget - 3].rstrip() + "..."
        else:
            head_excerpt = head_raw[:body_budget]
    else:
        head_excerpt = head_raw

    parts = [header]
    if anchor_line:
        parts.append(anchor_line)
    if head_excerpt:
        parts.append(head_excerpt)
    parts.append(resolved_footer)
    rendered = "\n".join(parts)
    if len(rendered) <= budget:
        return rendered
    # Hard safety clamp preserving handle_id in footer.
    overflow = len(rendered) - budget
    if head_excerpt and len(head_excerpt) > overflow + 3:
        head_excerpt = head_excerpt[: len(head_excerpt) - overflow - 3].rstrip() + "..."
        parts = [p for p in (header, anchor_line, head_excerpt, resolved_footer) if p]
        rendered = "\n".join(parts)
    return rendered[:budget]


class ToolResultCondenser:
    """Condense oversized tool results into ``<= 600``-char handle-backed summaries."""

    def __init__(
        self,
        config: ToolCondenserConfig | None = None,
        *,
        store: ToolResultHandleStore | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config if config is not None else ToolCondenserConfig()
        self.store = (
            store
            if store is not None
            else ToolResultHandleStore(
                ttl_seconds=self.config.ttl_seconds,
                max_handles=self.config.max_handles,
                max_payload_chars=self.config.max_payload_chars,
                clock=clock,
            )
        )

    def condense_sync(
        self,
        payload: Any,
        *,
        tool_name: str = "",
        stable_handle: bool = False,
        scope: str = "",
        footer: str | None = None,
        include_lookup_hint: bool = True,
        lookup_tool_name: str = "read_tool_result",
    ) -> CondensedToolResult:
        """Deterministically condense ``payload`` synchronously when enabled and oversized."""
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        orig_len = len(text)
        if not self.config.enabled or orig_len <= self.config.threshold_chars:
            return CondensedToolResult(
                condensed=False,
                text=text,
                handle_id=None,
                original_chars=orig_len,
                condensed_chars=orig_len,
                used_summarizer=False,
            )

        stored = self.store.put(
            text,
            tool_name=tool_name,
            ttl_seconds=self.config.ttl_seconds,
            stable_handle=stable_handle,
            scope=scope,
        )
        condensed_text = deterministic_condense_payload(
            text,
            handle_id=stored.handle_id,
            tool_name=tool_name,
            max_chars=self.config.max_condensed_chars,
            footer=footer,
            include_lookup_hint=include_lookup_hint,
            lookup_tool_name=lookup_tool_name,
        )
        return CondensedToolResult(
            condensed=True,
            text=condensed_text,
            handle_id=stored.handle_id,
            original_chars=orig_len,
            condensed_chars=len(condensed_text),
            used_summarizer=False,
        )

    async def condense(
        self,
        payload: Any,
        *,
        tool_name: str = "",
        scope: str = "",
        lookup_tool_name: str = "read_tool_result",
        summarizer: Callable[[str, str, int], Awaitable[str | None]] | None = None,
    ) -> CondensedToolResult:
        """Condense ``payload`` when enabled and ``len(payload) > threshold_chars``."""
        if not callable(summarizer):
            return self.condense_sync(
                payload,
                tool_name=tool_name,
                scope=scope,
                lookup_tool_name=lookup_tool_name,
            )
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        orig_len = len(text)
        if not self.config.enabled or orig_len <= self.config.threshold_chars:
            return CondensedToolResult(
                condensed=False,
                text=text,
                handle_id=None,
                original_chars=orig_len,
                condensed_chars=orig_len,
                used_summarizer=False,
            )

        stored = self.store.put(
            text,
            tool_name=tool_name,
            ttl_seconds=self.config.ttl_seconds,
            scope=scope,
        )
        budget = self.config.max_condensed_chars
        resolved_tool = str(lookup_tool_name or "read_tool_result").strip() or "read_tool_result"
        footer = f'[handle={stored.handle_id} chars={orig_len} | {resolved_tool}(handle_id="{stored.handle_id}")]'

        used_summarizer = False
        condensed_text = ""
        try:
            body_budget = max(80, budget - len(footer) - 1)
            candidate = await summarizer(tool_name, text, body_budget)
            if isinstance(candidate, str) and candidate.strip():
                body = candidate.strip()
                if stored.handle_id in body and len(body) <= budget:
                    condensed_text = body
                else:
                    if len(body) > body_budget:
                        body = body[: max(0, body_budget - 3)].rstrip() + "..."
                    condensed_text = f"{body}\n{footer}"
                used_summarizer = True
        except Exception:
            condensed_text = ""

        if not condensed_text or len(condensed_text) > budget:
            condensed_text = deterministic_condense_payload(
                text,
                handle_id=stored.handle_id,
                tool_name=tool_name,
                max_chars=budget,
                lookup_tool_name=resolved_tool,
            )

        return CondensedToolResult(
            condensed=True,
            text=condensed_text,
            handle_id=stored.handle_id,
            original_chars=orig_len,
            condensed_chars=len(condensed_text),
            used_summarizer=used_summarizer,
        )

    def read_tool_result(
        self,
        handle_id: str,
        *,
        scope: str = "",
        keyword: str = "",
        offset: int = 0,
        limit: int = 1200,
    ) -> dict[str, Any]:
        return self.store.read_tool_result(
            handle_id,
            scope=scope,
            keyword=keyword,
            offset=offset,
            limit=limit,
        )


def read_tool_result(
    store: ToolResultHandleStore | ToolResultCondenser,
    handle_id: str,
    *,
    scope: str = "",
    keyword: str = "",
    offset: int = 0,
    limit: int = 1200,
) -> dict[str, Any]:
    """Read paginated slices or keyword matches from a condensed tool-result handle."""
    return store.read_tool_result(
        handle_id,
        scope=scope,
        keyword=keyword,
        offset=offset,
        limit=limit,
    )


async def condense_tool_result(
    payload: Any,
    *,
    condenser: ToolResultCondenser,
    tool_name: str = "",
    summarizer: Callable[[str, str, int], Awaitable[str | None]] | None = None,
) -> CondensedToolResult:
    """Functional helper delegating to ``condenser.condense(...)``."""
    return await condenser.condense(payload, tool_name=tool_name, summarizer=summarizer)


__all__ = [
    "CondensedToolResult",
    "StoredToolResult",
    "ToolCondenserConfig",
    "ToolResultCondenser",
    "ToolResultHandleStore",
    "condense_tool_result",
    "deterministic_condense_payload",
    "read_tool_result",
]
