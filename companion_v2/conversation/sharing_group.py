"""Unified pure-domain ``SharingGroup`` (「相通组」) abstraction.

Zero AstrBot / host imports. Unifies cross-window sharing across three
independent capabilities: ``expression`` (adopted expression habits), ``slang``
(learned group slang), and ``memory`` (cross-scope memory linkage hints).

Privacy & least-privilege invariants:
- Private windows (``scope_kind == "private"``) are NEVER matched by wildcard
  rules (``scope_id == "*"`` or ``scope_kind == "all"``) — private sharing must
  always name the exact explicit ``scope_id``.
- Disabled groups or disabled capability flags yield zero shared peers.
- Seamlessly merges with legacy independent sharing configurations without
  breaking existing installations.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
import json
import re
from typing import Any

from companion_v2.execution.models import encode


SHARING_GROUP_STORAGE_KEY = "conversation.sharing_groups.v1"
VALID_CAPABILITIES = frozenset(("expression", "slang", "memory"))
VALID_MEMBER_SCOPE_KINDS = frozenset(("group", "private", "all"))
MAX_SHARING_GROUPS = 64
MAX_MEMBERS_PER_GROUP = 128
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass(frozen=True, slots=True)
class SharingCapabilities:
    """Three orthogonal cross-window sharing flags."""

    expression: bool = False
    slang: bool = False
    memory: bool = False

    def allows(self, capability: str) -> bool:
        key = str(capability or "").strip().lower()
        if key == "expression":
            return self.expression
        if key == "slang":
            return self.slang
        if key == "memory":
            return self.memory
        return False

    def to_dict(self) -> dict[str, bool]:
        return {
            "expression": self.expression,
            "slang": self.slang,
            "memory": self.memory,
        }

    @classmethod
    def from_raw(cls, raw: Any) -> "SharingCapabilities":
        if isinstance(raw, cls):
            return raw
        if not isinstance(raw, Mapping):
            return cls()
        return cls(
            expression=raw.get("expression") is True,
            slang=raw.get("slang") is True,
            memory=raw.get("memory") is True,
        )


@dataclass(frozen=True, slots=True)
class SharingMemberRule:
    """One member selector inside a ``SharingGroup``."""

    platform: str = "*"
    scope_kind: str = "group"
    scope_id: str = "*"

    def __post_init__(self) -> None:
        plat = str(self.platform or "*").strip() or "*"
        kind = str(self.scope_kind or "group").strip().lower()
        if kind not in VALID_MEMBER_SCOPE_KINDS:
            raise ValueError(f"unsupported sharing member scope_kind: {self.scope_kind!r}")
        sid = str(self.scope_id or "*").strip() or "*"
        object.__setattr__(self, "platform", plat[:64])
        object.__setattr__(self, "scope_kind", kind)
        object.__setattr__(self, "scope_id", sid[:128])

    def matches(self, *, platform: str, scope_kind: str, scope_id: str) -> bool:
        """Match a concrete window while enforcing private non-wildcard safety."""
        norm_kind = str(scope_kind or "").strip().lower()
        norm_plat = str(platform or "").strip()
        norm_sid = str(scope_id or "").strip()
        if not norm_sid or norm_kind not in ("group", "private"):
            return False

        # Privacy invariant: private windows NEVER match wildcards.
        if norm_kind == "private":
            if self.scope_kind != "private" or self.scope_id == "*":
                return False
            if self.platform != "*" and self.platform != norm_plat:
                return False
            return self.scope_id == norm_sid

        if self.scope_kind not in ("group", "all"):
            return False
        if self.platform != "*" and self.platform != norm_plat:
            return False
        return self.scope_id == "*" or self.scope_id == norm_sid

    def to_dict(self) -> dict[str, str]:
        return {
            "platform": self.platform,
            "scope_kind": self.scope_kind,
            "scope_id": self.scope_id,
        }

    @classmethod
    def from_raw(cls, raw: Any) -> "SharingMemberRule":
        if isinstance(raw, cls):
            return raw
        if isinstance(raw, str):
            # Compact notation: "platform:scope_kind:scope_id" or "scope_id"
            parts = [p.strip() for p in raw.split(":")]
            if len(parts) == 3:
                return cls(platform=parts[0] or "*", scope_kind=parts[1] or "group", scope_id=parts[2] or "*")
            if len(parts) == 2:
                return cls(platform="*", scope_kind=parts[0] or "group", scope_id=parts[1] or "*")
            return cls(platform="*", scope_kind="group", scope_id=raw.strip())
        if isinstance(raw, Mapping):
            return cls(
                platform=str(raw.get("platform") or "*"),
                scope_kind=str(raw.get("scope_kind") or raw.get("kind") or "group"),
                scope_id=str(raw.get("scope_id") or raw.get("item_id") or raw.get("id") or "*"),
            )
        raise ValueError("invalid sharing group member rule")


@dataclass(frozen=True, slots=True)
class SharingGroup:
    """One named cross-window sharing group with orthogonal capability toggles."""

    group_id: str
    name: str
    color: str = "#6c8cff"
    enabled: bool = True
    members: tuple[SharingMemberRule, ...] = ()
    capabilities: SharingCapabilities = field(default_factory=SharingCapabilities)

    def __post_init__(self) -> None:
        gid = str(self.group_id or "").strip()[:64]
        if not gid:
            raise ValueError("sharing group requires non-empty group_id")
        clean_name = " ".join(str(self.name or "").split()).strip()[:80] or gid
        clean_color = str(self.color or "#6c8cff").strip()
        if not _COLOR_RE.fullmatch(clean_color):
            clean_color = "#6c8cff"
        if len(self.members) > MAX_MEMBERS_PER_GROUP:
            raise ValueError("sharing group exceeds member limit")
        object.__setattr__(self, "group_id", gid)
        object.__setattr__(self, "name", clean_name)
        object.__setattr__(self, "color", clean_color)
        object.__setattr__(self, "enabled", bool(self.enabled))

    def matches_scope(self, *, platform: str, scope_kind: str, scope_id: str) -> bool:
        if not self.enabled:
            return False
        return any(
            rule.matches(platform=platform, scope_kind=scope_kind, scope_id=scope_id)
            for rule in self.members
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "name": self.name,
            "color": self.color,
            "enabled": self.enabled,
            "members": [m.to_dict() for m in self.members],
            "capabilities": self.capabilities.to_dict(),
        }

    @classmethod
    def from_raw(cls, raw: Any) -> "SharingGroup":
        if isinstance(raw, cls):
            return raw
        if not isinstance(raw, Mapping):
            raise ValueError("sharing group entry must be a mapping")
        raw_members = raw.get("members") or ()
        if not isinstance(raw_members, Sequence) or isinstance(raw_members, (str, bytes)):
            raise ValueError("sharing group members must be a list")
        members = tuple(SharingMemberRule.from_raw(item) for item in raw_members)
        return cls(
            group_id=str(raw.get("group_id") or raw.get("id") or ""),
            name=str(raw.get("name") or raw.get("label") or ""),
            color=str(raw.get("color") or "#6c8cff"),
            enabled=raw.get("enabled", True) is not False,
            members=members,
            capabilities=SharingCapabilities.from_raw(raw.get("capabilities")),
        )


def parse_sharing_groups(raw: Any, *, strict: bool = False) -> tuple[SharingGroup, ...]:
    """Parse a list or JSON string of sharing groups safely."""
    if raw is None or raw == "" or raw == []:
        return ()
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            if strict:
                raise ValueError("sharing groups JSON is invalid")
            return ()
    if isinstance(data, Mapping) and "groups" in data:
        data = data["groups"]
    if not isinstance(data, Sequence) or isinstance(data, (str, bytes)):
        if strict:
            raise ValueError("sharing groups must be a list")
        return ()
    groups: list[SharingGroup] = []
    seen_ids: set[str] = set()
    for entry in data:
        if len(groups) >= MAX_SHARING_GROUPS:
            if strict:
                raise ValueError("too many sharing groups")
            break
        try:
            group = SharingGroup.from_raw(entry)
        except ValueError:
            if strict:
                raise
            continue
        if group.group_id in seen_ids:
            if strict:
                raise ValueError(f"duplicate sharing group id: {group.group_id}")
            continue
        seen_ids.add(group.group_id)
        groups.append(group)
    return tuple(groups)


@dataclass(frozen=True, slots=True)
class SharingPeerDescriptor:
    """Resolved concrete peer descriptor preserving ``(platform, scope_kind, scope_id)``."""

    platform: str
    scope_kind: str
    scope_id: str


class SharingGroupRegistry:
    """Read-only hot snapshot for resolving cross-window sharing peers."""

    def __init__(self, groups: Sequence[SharingGroup] = ()) -> None:
        self._groups = tuple(groups)

    @property
    def groups(self) -> tuple[SharingGroup, ...]:
        return self._groups

    def groups_for_scope(
        self,
        *,
        platform: str,
        scope_kind: str,
        scope_id: str,
        capability: str | None = None,
    ) -> tuple[SharingGroup, ...]:
        matched: list[SharingGroup] = []
        for group in self._groups:
            if capability is not None and not group.capabilities.allows(capability):
                continue
            if group.matches_scope(platform=platform, scope_kind=scope_kind, scope_id=scope_id):
                matched.append(group)
        return tuple(matched)

    def has_wildcard_group_sharing(
        self,
        *,
        platform: str,
        scope_kind: str,
        scope_id: str,
        capability: str,
    ) -> bool:
        """Whether any matched sharing group declares a wildcard ``scope_id == '*'`` group member."""
        matched = self.groups_for_scope(
            platform=platform,
            scope_kind=scope_kind,
            scope_id=scope_id,
            capability=capability,
        )
        return any(
            member.scope_id == "*" and member.scope_kind in ("group", "all")
            for group in matched
            for member in group.members
        )

    def shares_capability(
        self,
        source: tuple[str, str, str],
        target: tuple[str, str, str],
        *,
        capability: str,
    ) -> bool:
        """Whether *source* and *target* ``(platform, scope_kind, scope_id)`` share *capability*."""
        if capability not in VALID_CAPABILITIES:
            return False
        s_plat, s_kind, s_id = source
        t_plat, t_kind, t_id = target
        for group in self._groups:
            if not group.enabled or not group.capabilities.allows(capability):
                continue
            if group.matches_scope(platform=s_plat, scope_kind=s_kind, scope_id=s_id) and group.matches_scope(
                platform=t_plat, scope_kind=t_kind, scope_id=t_id
            ):
                return True
        return False

    def peer_descriptors(
        self,
        *,
        platform: str,
        scope_kind: str,
        scope_id: str,
        capability: str,
        candidate_scopes: Iterable[tuple[str, str, str]] = (),
        legacy_peer_ids: Iterable[str] = (),
    ) -> tuple[SharingPeerDescriptor, ...]:
        """Resolve typed peer descriptors ``(platform, scope_kind, scope_id)`` sharing *capability*.

        Preserves each matched peer's real ``platform`` and ``scope_kind`` so mixed
        group+private sharing groups never mis-type a private peer as a group or
        discard platform identity. Private scopes strictly reject wildcard matching.
        """
        norm_plat = str(platform or "").strip()
        norm_kind = str(scope_kind or "").strip().lower()
        norm_sid = str(scope_id or "").strip()
        peers: list[SharingPeerDescriptor] = []
        seen: set[tuple[str, str, str]] = set()

        def _add(p_plat: str, p_kind: str, p_sid: str) -> None:
            clean_sid = str(p_sid or "").strip()
            clean_kind = str(p_kind or "").strip().lower()
            if clean_kind not in ("group", "private") or not clean_sid or clean_sid == "*":
                return
            clean_plat = str(p_plat or "*").strip() or "*"
            resolved_plat = norm_plat if (clean_plat == "*" and norm_plat) else clean_plat
            if resolved_plat == norm_plat and clean_kind == norm_kind and clean_sid == norm_sid:
                return
            key = (resolved_plat, clean_kind, clean_sid)
            if key not in seen:
                seen.add(key)
                peers.append(SharingPeerDescriptor(platform=resolved_plat, scope_kind=clean_kind, scope_id=clean_sid))

        for legacy_id in legacy_peer_ids:
            _add(norm_plat or "*", norm_kind or "group", legacy_id)

        matched_groups = self.groups_for_scope(
            platform=norm_plat,
            scope_kind=norm_kind,
            scope_id=norm_sid,
            capability=capability,
        )
        for group in matched_groups:
            for member in group.members:
                if member.scope_id == "*":
                    continue
                if member.scope_kind == "private":
                    _add(member.platform, "private", member.scope_id)
                elif member.scope_kind == "group":
                    _add(member.platform, "group", member.scope_id)
                elif member.scope_kind == "all":
                    # Concrete "all" member rule applies to group scope (private requires explicit scope_kind="private").
                    _add(member.platform, "group", member.scope_id)
            for c_plat, c_kind, c_id in candidate_scopes:
                if group.matches_scope(platform=c_plat, scope_kind=c_kind, scope_id=c_id):
                    _add(c_plat, c_kind, c_id)
        return tuple(peers)

    def peer_scope_ids(
        self,
        *,
        platform: str,
        scope_kind: str,
        scope_id: str,
        capability: str,
        candidate_scopes: Iterable[tuple[str, str, str]] = (),
        legacy_peer_ids: Iterable[str] = (),
    ) -> tuple[str, ...]:
        """Resolve all concrete peer ``scope_id`` values sharing *capability* with the given scope."""
        descriptors = self.peer_descriptors(
            platform=platform,
            scope_kind=scope_kind,
            scope_id=scope_id,
            capability=capability,
            candidate_scopes=candidate_scopes,
            legacy_peer_ids=legacy_peer_ids,
        )
        seen_ids: set[str] = set()
        result: list[str] = []
        for desc in descriptors:
            if desc.scope_id not in seen_ids:
                seen_ids.add(desc.scope_id)
                result.append(desc.scope_id)
        return tuple(result)

    def to_payload(self) -> list[dict[str, Any]]:
        return [group.to_dict() for group in self._groups]


class SharingGroupStore:
    """SQLite ``runtime_metadata`` persistence for ``SharingGroup`` snapshots."""

    def __init__(self, runtime: Any) -> None:
        self.runtime = runtime

    def _read_uncached(self) -> SharingGroupRegistry:
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (SHARING_GROUP_STORAGE_KEY,),
        )
        if row is None or not row["value"]:
            return SharingGroupRegistry()
        return SharingGroupRegistry(parse_sharing_groups(row["value"], strict=False))

    def load(self) -> SharingGroupRegistry:
        if self.runtime is None:
            return SharingGroupRegistry()
        from companion_v2.storage.read_cache import cached_read

        return cached_read(
            self.runtime,
            ("sharing_groups.load", SHARING_GROUP_STORAGE_KEY),
            ("runtime_metadata",),
            self._read_uncached,
        )

    def save(self, groups: Sequence[SharingGroup] | Any) -> SharingGroupRegistry:
        parsed = parse_sharing_groups(groups, strict=True)
        payload = encode([group.to_dict() for group in parsed])
        with self.runtime.transaction() as connection:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (SHARING_GROUP_STORAGE_KEY, payload),
            )
        return SharingGroupRegistry(parsed)


__all__ = [
    "MAX_MEMBERS_PER_GROUP",
    "MAX_SHARING_GROUPS",
    "SHARING_GROUP_STORAGE_KEY",
    "SharingCapabilities",
    "SharingGroup",
    "SharingGroupRegistry",
    "SharingGroupStore",
    "SharingMemberRule",
    "SharingPeerDescriptor",
    "VALID_CAPABILITIES",
    "VALID_MEMBER_SCOPE_KINDS",
    "parse_sharing_groups",
]
