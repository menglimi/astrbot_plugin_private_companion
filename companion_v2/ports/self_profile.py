"""Pure domain SelfProfilePort, autonomy policy, anti-risk cooldowns, and rollback ledger.

Zero AstrBot or platform-SDK imports. Enables the companion character to
autonomously update its own avatar, signature, nickname, or per-group card when
explicitly permitted by the owner, supporting all three avatar sources
(``wardrobe``, ``selfie``, ``user_image``) without arbitrary over-defense while
maintaining anti-risk-control cooldowns and one-click rollback snapshots.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
import http.client
import ipaddress
import json
from pathlib import Path
import socket
import ssl
import threading
import time
from typing import Any, Callable, Mapping, Protocol, runtime_checkable
from urllib.parse import urljoin, urlsplit
from urllib.request import url2pathname
from uuid import uuid4
from weakref import WeakKeyDictionary

from companion_v2.execution.models import digest, normalize_utc, stamp
try:
    from companion_v2.foundation.async_work import run_sqlite_work_shielded, run_sync_work_shielded
except ImportError:
    async def run_sync_work_shielded(fn, /, *args, **kwargs):
        return await asyncio.to_thread(fn, *args, **kwargs)

    async def run_sqlite_work_shielded(fn, /, *args, limit=None, **kwargs):
        del limit
        return await asyncio.to_thread(fn, *args, **kwargs)


SELF_PROFILE_ACTIONS: tuple[str, ...] = ("avatar", "signature", "nickname", "group_card")
AVATAR_SOURCE_KINDS: tuple[str, ...] = ("wardrobe", "selfie", "user_image")

DEFAULT_SIGNATURE_COOLDOWN_SECONDS = 2 * 3600
DEFAULT_AVATAR_COOLDOWN_SECONDS = 12 * 3600
DEFAULT_NICKNAME_COOLDOWN_SECONDS = 24 * 3600
DEFAULT_GROUP_CARD_COOLDOWN_SECONDS = 6 * 3600
MAX_LEDGER_RECORDS = 50
MAX_SIGNATURE_CHARS = 160
MAX_NICKNAME_CHARS = 64
MAX_GROUP_CARD_CHARS = 64
MAX_REASON_CHARS = 180
MAX_AVATAR_REF_CHARS = 2048
ALLOWED_AVATAR_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
_FAKE_IP_NETWORK = ipaddress.ip_network("198.18.0.0/15")

POLICY_KEY_PREFIX = "self_profile.policy.v1:"
LEDGER_KEY_PREFIX = "self_profile.ledger.v1:"
COOLDOWN_KEY_PREFIX = "self_profile.cooldowns.v1:"

# Cooldown locks are process-wide per event loop, keyed by installation, so that
# every SelfProfileService built for the same account shares one lock per action.
_ACTION_LOCKS: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[tuple[str, str, str, str], asyncio.Lock]] = (
    WeakKeyDictionary()
)
_POLICY_CACHE_LOCK = threading.Lock()
_POLICY_EPOCHS: WeakKeyDictionary[Any, int] = WeakKeyDictionary()
_POLICY_CACHE: WeakKeyDictionary[Any, tuple[int, dict[str, SelfProfilePolicy]]] = WeakKeyDictionary()


def self_profile_policy_epoch(runtime) -> int:
    """Return process-local monotonic policy revision for ``runtime`` without hitting SQLite."""
    if runtime is None:
        return 0
    with _POLICY_CACHE_LOCK:
        try:
            return int(_POLICY_EPOCHS.get(runtime, 0))
        except TypeError:
            return 0


def _bump_self_profile_policy_epoch(runtime) -> None:
    if runtime is None:
        return
    with _POLICY_CACHE_LOCK:
        try:
            next_epoch = int(_POLICY_EPOCHS.get(runtime, 0)) + 1
            _POLICY_EPOCHS[runtime] = next_epoch
            _POLICY_CACHE[runtime] = (next_epoch, {})
        except TypeError:
            pass


def _is_public_ip(raw_ip: str, *, allow_fake_ip: bool = False) -> bool:
    addr = ipaddress.ip_address(raw_ip)
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if allow_fake_ip and addr in _FAKE_IP_NETWORK:
        return True
    # ``is_global`` alone admits multicast (224.0.0.0/4, ff00::/8) on Python 3.12.
    return bool(
        addr.is_global
        and not addr.is_multicast
        and not addr.is_unspecified
        and not addr.is_reserved
        and not addr.is_link_local
        and not addr.is_loopback
        and not addr.is_private
    )


def _has_valid_image_magic(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            head = stream.read(16)
    except OSError:
        return False
    if len(head) < 6:
        return False
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if head.startswith(b"\xff\xd8\xff"):
        return True
    if head.startswith((b"GIF87a", b"GIF89a")):
        return True
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return True
    return False


def _resolve_public_ips(
    host: str,
    *,
    resolver: Callable[[str], Sequence[Any]] | None = None,
) -> tuple[bool, tuple[str, ...], str]:
    """Validate and resolve a hostname/IP to public IP addresses (fail-closed)."""
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not _is_public_ip(str(literal), allow_fake_ip=False):
            return False, (), "avatar URL must not target private, loopback, or metadata IP addresses"
        return True, (str(literal),), ""
    if ":" in host or "." not in host or host.replace(".", "").isdigit():
        return False, (), "avatar URL hostname must be a public domain name"
    if any(part.startswith(("0x", "0X")) for part in host.split(".")):
        return False, (), "avatar URL hostname must not use hexadecimal IP notation"
    try:
        infos = (
            resolver(host)
            if resolver is not None
            else socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        )
    except OSError:
        return False, (), "avatar URL hostname could not be resolved to a public IP address"
    resolved_ips: list[str] = []
    for info in infos or ():
        sockaddr = info[4] if isinstance(info, (tuple, list)) and len(info) > 4 else None
        if sockaddr and sockaddr[0]:
            ip_str = str(sockaddr[0])
            if not _is_public_ip(ip_str, allow_fake_ip=True):
                return False, (), "avatar URL resolved to a non-public IP address"
            if ip_str not in resolved_ips:
                resolved_ips.append(ip_str)
    if not resolved_ips:
        return False, (), "avatar URL hostname could not be resolved to a public IP address"
    return True, tuple(resolved_ips), ""


def validate_avatar_ref(
    file_ref: str,
    *,
    allowed_media_roots: Sequence[str | Path] = (),
    resolver: Callable[[str], Sequence[Any]] | None = None,
) -> tuple[bool, str, str]:
    """Validate an avatar reference against SSRF, local path traversal, and unbounded data URIs.

    Supports all three product sources (``wardrobe``, ``selfie``, ``user_image``) when
    supplied as either a public ``http(s)://`` image URL or a file inside one of the
    configured ``allowed_media_roots`` directories.
    """
    if type(file_ref) is not str:
        return False, "", "avatar reference must be a string"
    clean = file_ref.strip()
    if not clean:
        return False, "", "empty avatar reference"
    if len(clean) > MAX_AVATAR_REF_CHARS:
        return False, "", f"avatar reference exceeds {MAX_AVATAR_REF_CHARS} characters"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in clean):
        return False, "", "avatar reference contains control characters"

    lower = clean.lower()
    if lower.startswith(("base64://", "data:")):
        return False, "", "raw base64/data URIs are not permitted; store avatar inside a managed media directory"

    try:
        parsed = urlsplit(clean)
    except ValueError:
        return False, "", "avatar URL is malformed"
    scheme = parsed.scheme.lower()
    # On Windows, drive letters like "C:\\path\\img.png" parse with 1-char scheme "c".
    is_windows_drive = len(scheme) == 1 and scheme.isalpha() and len(clean) >= 2 and clean[1] == ":"

    if scheme in ("http", "https"):
        if any(ch.isspace() for ch in clean):
            return False, "", "avatar URL must not contain whitespace"
        try:
            port = parsed.port
        except ValueError:
            return False, "", "avatar URL has an invalid port"
        host = (parsed.hostname or "").strip().lower().rstrip(".")
        if (
            not host
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
            or port not in (None, 80, 443)
        ):
            return False, "", "avatar URL must be a clean public http(s) URL"
        if (
            host == "localhost"
            or host.endswith((".localhost", ".local", ".internal", ".arpa"))
        ):
            return False, "", "avatar URL must not target local or internal hosts"
        ok_ips, _, ip_err = _resolve_public_ips(host, resolver=resolver)
        if not ok_ips:
            return False, "", ip_err
        return True, clean, ""

    if scheme and scheme != "file" and not is_windows_drive:
        return False, "", f"unsupported avatar URI scheme: {scheme}"

    # Block Windows UNC / SMB / device paths and drive-relative paths BEFORE Path.resolve()
    # so Windows never initiates remote SMB/NTLM resolution on attacker-supplied strings.
    if clean.startswith(("\\\\", "//")):
        return False, "", "UNC and network share avatar paths are not permitted"
    if not scheme and parsed.netloc:
        return False, "", "network-rooted avatar paths are not permitted"
    if is_windows_drive and (len(clean) < 3 or clean[2] not in ("\\", "/")):
        return False, "", "drive-relative local avatar paths are not permitted"

    roots = tuple(Path(r).resolve(strict=False) for r in allowed_media_roots if str(r or "").strip())
    if not roots:
        return False, "", "local avatar paths require configured allowed_media_roots"

    if scheme == "file":
        if parsed.netloc and parsed.netloc.lower() not in ("localhost",):
            return False, "", "remote file:// hosts are not permitted"
        raw_local = url2pathname(parsed.path)
        if raw_local.startswith(("\\\\", "//")):
            return False, "", "UNC and network share avatar paths are not permitted"
        local_path = Path(raw_local)
    else:
        local_path = Path(clean)

    resolved = local_path.resolve(strict=False)
    if not any(resolved.is_relative_to(root) for root in roots):
        return False, "", "local avatar path must stay within an allowed media directory"
    if resolved.suffix.lower() not in ALLOWED_AVATAR_EXTENSIONS:
        return False, "", "local avatar file must have an image extension (.png/.jpg/.jpeg/.webp/.gif)"
    if not resolved.exists():
        return False, "", "local avatar file does not exist"
    if not resolved.is_file():
        return False, "", "local avatar path is not a regular file"
    if not _has_valid_image_magic(resolved):
        return False, "", "local avatar file is not a valid image"
    normalized = resolved.as_uri() if scheme == "file" else str(resolved)
    return True, normalized, ""


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPSConnection that dials a pre-validated IP while verifying TLS SNI/cert for ``tls_hostname``."""

    def __init__(
        self,
        connect_ip: str,
        port: int,
        *,
        tls_hostname: str,
        timeout: float,
        context: ssl.SSLContext,
    ) -> None:
        super().__init__(connect_ip, port=port, timeout=timeout, context=context)
        self._tls_hostname = tls_hostname

    def connect(self) -> None:
        raw_sock = socket.create_connection((self.host, self.port), self.timeout, self.source_address)
        try:
            self.sock = self._context.wrap_socket(raw_sock, server_hostname=self._tls_hostname)
        except Exception:
            raw_sock.close()
            raise


def default_avatar_http_get_probe(
    url: str,
    *,
    timeout: float = 5.0,
    pinned_ip: str | None = None,
    resolver: Callable[[str], Sequence[Any]] | None = None,
) -> tuple[int, str]:
    """Perform a direct, non-following, proxy-free ranged GET probe pinned to a validated IP.

    Uses ``http.client`` directly (never ``urllib.request.build_opener``), eliminating
    ``ProxyHandler``/``FileHandler``/``FTPHandler`` inheritance and preventing DNS
    rebinding TOCTOU by dialing ``pinned_ip`` with explicit ``Host`` and TLS SNI.
    """
    parsed = urlsplit(str(url or "").strip())
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"unsupported avatar probe scheme: {scheme}")
    raw_host = (parsed.hostname or "").strip().rstrip(".")
    if not raw_host:
        raise ValueError("avatar probe URL missing hostname")
    default_port = 443 if scheme == "https" else 80
    port = parsed.port or default_port

    connect_ip = str(pinned_ip or "").strip()
    if not connect_ip:
        ok_ips, ips, err = _resolve_public_ips(raw_host.lower(), resolver=resolver)
        if not ok_ips or not ips:
            raise OSError(err or "avatar URL host could not be resolved to a public IP")
        connect_ip = ips[0]

    target_path = parsed.path or "/"
    if parsed.query:
        target_path = f"{target_path}?{parsed.query}"
    host_header = f"[{raw_host}]" if ":" in raw_host else raw_host
    if port != default_port:
        host_header = f"{host_header}:{port}"

    conn: http.client.HTTPConnection
    if scheme == "https":
        conn = _PinnedHTTPSConnection(
            connect_ip,
            port,
            tls_hostname=raw_host,
            timeout=timeout,
            context=ssl.create_default_context(),
        )
    else:
        conn = http.client.HTTPConnection(connect_ip, port=port, timeout=timeout)
    try:
        conn.request(
            "GET",
            target_path,
            headers={
                "Host": host_header,
                "Range": "bytes=0-15",
                "User-Agent": "PrivateCompanion/1.0",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        status = int(resp.status)
        location = str(resp.getheader("Location") or "")
        return status, location
    finally:
        try:
            conn.close()
        except Exception:
            pass


_BUILTIN_AVATAR_HTTP_GET_PROBE = default_avatar_http_get_probe


def validate_avatar_http_redirects(
    url: str,
    *,
    head_probe: Callable[[str], tuple[int, str]],
    resolver: Callable[[str], Sequence[Any]] | None = None,
    max_hops: int = 3,
    total_timeout: float = 10.0,
) -> tuple[bool, str, str]:
    """Defense-in-depth validator ensuring HTTP(S) 3xx redirects never target private/internal hosts.

    Follows up to ``max_hops`` redirects within ``total_timeout`` seconds and re-validates
    every hop through ``validate_avatar_ref``. When using ``default_avatar_http_get_probe``,
    each hop pins the already-validated public IP to prevent DNS rebinding TOCTOU.
    """
    ok, current, err = validate_avatar_ref(url, resolver=resolver)
    if not ok:
        return False, "", err
    if not current.lower().startswith(("http://", "https://")):
        return True, current, ""
    visited = {current}
    deadline = time.monotonic() + max(0.5, float(total_timeout))
    for _ in range(max(0, int(max_hops)) + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False, "", "avatar URL redirect probe timed out"
        try:
            if head_probe is _BUILTIN_AVATAR_HTTP_GET_PROBE:
                hop_host = (urlsplit(current).hostname or "").strip().lower().rstrip(".")
                ok_ips, ips, ip_err = _resolve_public_ips(hop_host, resolver=resolver)
                if not ok_ips or not ips:
                    return False, "", ip_err
                status, location = _BUILTIN_AVATAR_HTTP_GET_PROBE(
                    current,
                    timeout=min(5.0, remaining),
                    pinned_ip=ips[0],
                    resolver=resolver,
                )
            else:
                status, location = head_probe(current)
        except Exception:
            return False, "", "avatar URL redirect probe failed"
        if status in (301, 302, 303, 307, 308):
            target = str(location or "").strip()
            if not target:
                return False, "", "avatar URL returned redirect without Location header"
            next_url = urljoin(current, target)
            if not next_url.lower().startswith(("http://", "https://")):
                return False, "", "avatar URL redirects to a non-http(s) scheme"
            ok_hop, normalized_hop, hop_err = validate_avatar_ref(next_url, resolver=resolver)
            if not ok_hop:
                return False, "", f"avatar URL redirects to a disallowed target: {hop_err}"
            if normalized_hop in visited:
                return False, "", "avatar URL redirect loop detected"
            visited.add(normalized_hop)
            current = normalized_hop
            continue
        if 200 <= status < 300:
            return True, current, ""
        return False, "", f"avatar URL returned non-success HTTP status {status}"
    return False, "", "avatar URL exceeded maximum redirect hops"


@dataclass(frozen=True)
class SelfProfileCapabilities:
    """Platform capabilities reported by a host SelfProfilePort adapter."""

    platform: str = "unknown"
    avatar: bool = False
    signature: bool = False
    nickname: bool = False
    group_card: bool = False

    def supports(self, action: str) -> bool:
        return bool(getattr(self, action, False)) if action in SELF_PROFILE_ACTIONS else False

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "avatar": self.avatar,
            "signature": self.signature,
            "nickname": self.nickname,
            "group_card": self.group_card,
        }


@dataclass(frozen=True)
class SelfProfilePolicy:
    """Owner-controlled independent autonomy toggles and anti-risk cooldowns."""

    self_profile_allow_avatar: bool = False
    self_profile_allow_signature: bool = False
    self_profile_allow_nickname: bool = False
    self_profile_allow_group_card: bool = False
    self_profile_proactive_enabled: bool = False
    allowed_avatar_sources: tuple[str, ...] = AVATAR_SOURCE_KINDS
    signature_cooldown_seconds: int = DEFAULT_SIGNATURE_COOLDOWN_SECONDS
    avatar_cooldown_seconds: int = DEFAULT_AVATAR_COOLDOWN_SECONDS
    nickname_cooldown_seconds: int = DEFAULT_NICKNAME_COOLDOWN_SECONDS
    group_card_cooldown_seconds: int = DEFAULT_GROUP_CARD_COOLDOWN_SECONDS

    def __post_init__(self) -> None:
        for flag in (
            "self_profile_allow_avatar",
            "self_profile_allow_signature",
            "self_profile_allow_nickname",
            "self_profile_allow_group_card",
            "self_profile_proactive_enabled",
        ):
            if type(getattr(self, flag)) is not bool:
                raise ValueError(f"{flag} must be a boolean")
        raw_sources = tuple(self.allowed_avatar_sources)
        for src in raw_sources:
            if not isinstance(src, str) or src not in AVATAR_SOURCE_KINDS:
                raise ValueError(f"unsupported avatar source: {src!r}")
        cleaned_sources = tuple(dict.fromkeys(raw_sources))
        object.__setattr__(self, "allowed_avatar_sources", cleaned_sources)
        for cd in (
            "signature_cooldown_seconds",
            "avatar_cooldown_seconds",
            "nickname_cooldown_seconds",
            "group_card_cooldown_seconds",
        ):
            val = getattr(self, cd)
            if type(val) is not int or val < 0 or val > 30 * 86400:
                raise ValueError(f"{cd} must be an integer between 0 and 2592000 seconds")

    def allows(self, action: str) -> bool:
        mapping = {
            "avatar": self.self_profile_allow_avatar,
            "signature": self.self_profile_allow_signature,
            "nickname": self.self_profile_allow_nickname,
            "group_card": self.self_profile_allow_group_card,
        }
        return bool(mapping.get(action, False))

    def cooldown_seconds_for(self, action: str) -> int:
        return {
            "avatar": self.avatar_cooldown_seconds,
            "signature": self.signature_cooldown_seconds,
            "nickname": self.nickname_cooldown_seconds,
            "group_card": self.group_card_cooldown_seconds,
        }.get(action, 0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "self_profile_allow_avatar": self.self_profile_allow_avatar,
            "self_profile_allow_signature": self.self_profile_allow_signature,
            "self_profile_allow_nickname": self.self_profile_allow_nickname,
            "self_profile_allow_group_card": self.self_profile_allow_group_card,
            "self_profile_proactive_enabled": self.self_profile_proactive_enabled,
            "allowed_avatar_sources": list(self.allowed_avatar_sources),
            "signature_cooldown_seconds": self.signature_cooldown_seconds,
            "avatar_cooldown_seconds": self.avatar_cooldown_seconds,
            "nickname_cooldown_seconds": self.nickname_cooldown_seconds,
            "group_card_cooldown_seconds": self.group_card_cooldown_seconds,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any] | None) -> "SelfProfilePolicy":
        if not isinstance(raw, Mapping):
            return cls()
        sources = raw.get("allowed_avatar_sources")
        if isinstance(sources, (list, tuple)):
            source_tuple = tuple(str(s) for s in sources)
        else:
            source_tuple = AVATAR_SOURCE_KINDS
        return cls(
            self_profile_allow_avatar=raw.get("self_profile_allow_avatar", False),
            self_profile_allow_signature=raw.get("self_profile_allow_signature", False),
            self_profile_allow_nickname=raw.get("self_profile_allow_nickname", False),
            self_profile_allow_group_card=raw.get("self_profile_allow_group_card", False),
            self_profile_proactive_enabled=raw.get("self_profile_proactive_enabled", False),
            allowed_avatar_sources=source_tuple,
            signature_cooldown_seconds=int(raw.get("signature_cooldown_seconds", DEFAULT_SIGNATURE_COOLDOWN_SECONDS)),
            avatar_cooldown_seconds=int(raw.get("avatar_cooldown_seconds", DEFAULT_AVATAR_COOLDOWN_SECONDS)),
            nickname_cooldown_seconds=int(raw.get("nickname_cooldown_seconds", DEFAULT_NICKNAME_COOLDOWN_SECONDS)),
            group_card_cooldown_seconds=int(raw.get("group_card_cooldown_seconds", DEFAULT_GROUP_CARD_COOLDOWN_SECONDS)),
        )


@dataclass(frozen=True)
class SelfProfileResult:
    """Normalized outcome from a profile update or rollback."""

    ok: bool
    status: str  # "applied" | "rolled_back" | "unsupported" | "disabled" | "cooldown" | "invalid" | "failed"
    action: str
    new_value: str = ""
    previous_value: str = ""
    rollback_id: str = ""
    cooldown_remaining_seconds: int = 0
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "status": self.status,
            "action": self.action,
            "new_value": self.new_value,
            "previous_value": self.previous_value,
            "rollback_id": self.rollback_id,
            "cooldown_remaining_seconds": self.cooldown_remaining_seconds,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class SelfProfileChangeRecord:
    """Immutable snapshot entry enabling one-click profile rollback."""

    change_id: str
    role_id: str
    account_id: str
    action: str
    new_value: str
    previous_value: str = ""
    source_kind: str = ""
    reason: str = ""
    group_id: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    rolled_back_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "change_id": self.change_id,
            "role_id": self.role_id,
            "account_id": self.account_id,
            "action": self.action,
            "new_value": self.new_value,
            "previous_value": self.previous_value,
            "source_kind": self.source_kind,
            "reason": self.reason,
            "group_id": self.group_id,
            "created_at": stamp(normalize_utc(self.created_at, field="created_at")),
            "rolled_back_at": stamp(normalize_utc(self.rolled_back_at, field="rolled_back_at"))
            if self.rolled_back_at is not None else None,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "SelfProfileChangeRecord":
        created = datetime.fromisoformat(str(raw["created_at"]).replace("Z", "+00:00"))
        rb_raw = raw.get("rolled_back_at")
        rolled_back = (
            datetime.fromisoformat(str(rb_raw).replace("Z", "+00:00"))
            if isinstance(rb_raw, str) and rb_raw.strip()
            else None
        )
        return cls(
            change_id=str(raw["change_id"]),
            role_id=str(raw.get("role_id") or ""),
            account_id=str(raw.get("account_id") or ""),
            action=str(raw.get("action") or ""),
            new_value=str(raw.get("new_value") or ""),
            previous_value=str(raw.get("previous_value") or ""),
            source_kind=str(raw.get("source_kind") or ""),
            reason=str(raw.get("reason") or ""),
            group_id=str(raw.get("group_id") or ""),
            created_at=normalize_utc(created, field="created_at"),
            rolled_back_at=normalize_utc(rolled_back, field="rolled_back_at") if rolled_back is not None else None,
        )


@runtime_checkable
class SelfProfilePort(Protocol):
    """Host capability protocol for updating the companion's own platform profile."""

    async def capabilities(self, *, account_id: str, platform: str = "") -> SelfProfileCapabilities: ...

    async def update_avatar(self, *, account_id: str, file_ref: str) -> SelfProfileResult: ...

    async def update_signature(self, *, account_id: str, long_nick: str) -> SelfProfileResult: ...

    async def update_nickname(
        self,
        *,
        account_id: str,
        nickname: str,
        personal_note: str | None = None,
    ) -> SelfProfileResult: ...

    async def update_group_card(
        self,
        *,
        account_id: str,
        group_id: str,
        card: str,
    ) -> SelfProfileResult: ...


def merge_self_profile_policy(
    ledger_policy: SelfProfilePolicy,
    config_section: Mapping[str, Any] | None,
) -> SelfProfilePolicy:
    """Merge plugin-level ``config["self_profile"]`` grants with a per-(role, account) policy.

    When ``proactive_enabled`` is False (the safe default), the plugin config grants
    nothing and ``ledger_policy`` is returned unchanged. When ``proactive_enabled`` is
    True, each explicitly enabled ``allow_*`` flag activates the corresponding capability
    and enables proactive self-profile execution while preserving the ledger's
    ``allowed_avatar_sources`` whitelist and custom anti-risk cooldown durations.
    """
    if not isinstance(config_section, Mapping) or config_section.get("proactive_enabled") is not True:
        return ledger_policy
    return replace(
        ledger_policy,
        self_profile_proactive_enabled=True,
        self_profile_allow_avatar=bool(
            ledger_policy.self_profile_allow_avatar or config_section.get("allow_avatar") is True
        ),
        self_profile_allow_signature=bool(
            ledger_policy.self_profile_allow_signature or config_section.get("allow_signature") is True
        ),
        self_profile_allow_nickname=bool(
            ledger_policy.self_profile_allow_nickname or config_section.get("allow_nickname") is True
        ),
        self_profile_allow_group_card=bool(
            ledger_policy.self_profile_allow_group_card or config_section.get("allow_group_card") is True
        ),
    )


class SelfProfileLedger:
    """SQLite ``runtime_metadata``-backed policy & rollback snapshot ledger."""

    def __init__(self, runtime, *, config_override: Mapping[str, Any] | None = None) -> None:
        self.runtime = runtime
        self._config_override = config_override if isinstance(config_override, Mapping) else None

    def _pair_digest(self, role_id: str, account_id: str) -> str:
        inst = getattr(self.runtime, "installation_id", "") or ""
        return digest([inst, str(role_id), str(account_id)])

    def _policy_key(self, role_id: str, account_id: str) -> str:
        return POLICY_KEY_PREFIX + self._pair_digest(role_id, account_id)

    def _ledger_key(self, role_id: str, account_id: str) -> str:
        return LEDGER_KEY_PREFIX + self._pair_digest(role_id, account_id)

    def _cooldown_key(self, role_id: str, account_id: str) -> str:
        return COOLDOWN_KEY_PREFIX + self._pair_digest(role_id, account_id)

    @staticmethod
    def _cooldown_slot(action: str, group_id: str = "") -> str:
        clean_group = str(group_id or "").strip()
        return f"group_card:{clean_group}" if action == "group_card" and clean_group else str(action)

    def read_policy(self, role_id: str, account_id: str) -> SelfProfilePolicy:
        key = self._policy_key(role_id, account_id)
        epoch = self_profile_policy_epoch(self.runtime)
        with _POLICY_CACHE_LOCK:
            try:
                cached_entry = _POLICY_CACHE.get(self.runtime)
            except TypeError:
                cached_entry = None
            if cached_entry is not None and cached_entry[0] == epoch and key in cached_entry[1]:
                return merge_self_profile_policy(cached_entry[1][key], self._config_override)
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (key,),
        )
        if row is None:
            policy = SelfProfilePolicy()
        else:
            try:
                policy = SelfProfilePolicy.from_mapping(json.loads(row["value"]))
            except (TypeError, ValueError):
                policy = SelfProfilePolicy()
        with _POLICY_CACHE_LOCK:
            try:
                cur_epoch = int(_POLICY_EPOCHS.get(self.runtime, 0))
                if cur_epoch == epoch:
                    existing = _POLICY_CACHE.get(self.runtime)
                    bucket = existing[1] if (existing is not None and existing[0] == cur_epoch) else {}
                    bucket[key] = policy
                    _POLICY_CACHE[self.runtime] = (cur_epoch, bucket)
            except TypeError:
                pass
        return merge_self_profile_policy(policy, self._config_override)

    def write_policy(
        self,
        role_id: str,
        account_id: str,
        policy: SelfProfilePolicy | Mapping[str, Any],
    ) -> SelfProfilePolicy:
        validated = policy if isinstance(policy, SelfProfilePolicy) else SelfProfilePolicy.from_mapping(policy)
        encoded = json.dumps(validated.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with self.runtime.transaction() as conn:
            conn.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (self._policy_key(role_id, account_id), encoded),
            )
        _bump_self_profile_policy_epoch(self.runtime)
        return validated

    @staticmethod
    def _parse_records(raw: str | None) -> list[SelfProfileChangeRecord]:
        if not raw:
            return []
        try:
            loaded = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if not isinstance(loaded, list):
            return []
        records: list[SelfProfileChangeRecord] = []
        for item in loaded:
            if isinstance(item, Mapping):
                try:
                    records.append(SelfProfileChangeRecord.from_dict(item))
                except (KeyError, TypeError, ValueError):
                    continue
        return records

    def _read_records_in_conn(self, conn, role_id: str, account_id: str) -> list[SelfProfileChangeRecord]:
        row = conn.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (self._ledger_key(role_id, account_id),),
        ).fetchone()
        return self._parse_records(row["value"] if row is not None else None)

    def _write_records_in_conn(
        self,
        conn,
        role_id: str,
        account_id: str,
        records: list[SelfProfileChangeRecord],
    ) -> None:
        trimmed = records[-MAX_LEDGER_RECORDS:]
        encoded = json.dumps([r.to_dict() for r in trimmed], ensure_ascii=False, separators=(",", ":"))
        conn.execute(
            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (self._ledger_key(role_id, account_id), encoded),
        )

    def list_records(self, role_id: str, account_id: str) -> list[SelfProfileChangeRecord]:
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (self._ledger_key(role_id, account_id),),
        )
        return self._parse_records(row["value"] if row is not None else None)

    def _read_cooldowns_in_conn(self, conn, role_id: str, account_id: str) -> dict[str, str]:
        row = conn.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (self._cooldown_key(role_id, account_id),),
        ).fetchone()
        if row is None or not row["value"]:
            return {}
        try:
            loaded = json.loads(row["value"])
        except (TypeError, ValueError):
            return {}
        if not isinstance(loaded, dict):
            return {}
        return {str(k): str(v) for k, v in loaded.items() if isinstance(k, str) and isinstance(v, str)}

    def _write_cooldowns_in_conn(
        self,
        conn,
        role_id: str,
        account_id: str,
        cooldowns: Mapping[str, str],
    ) -> None:
        encoded = json.dumps(dict(cooldowns), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        conn.execute(
            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (self._cooldown_key(role_id, account_id), encoded),
        )

    def read_last_applied_at(
        self,
        role_id: str,
        account_id: str,
        action: str,
        *,
        group_id: str = "",
    ) -> datetime | None:
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (self._cooldown_key(role_id, account_id),),
        )
        if row is None or not row["value"]:
            return None
        try:
            loaded = json.loads(row["value"])
        except (TypeError, ValueError):
            return None
        if not isinstance(loaded, dict):
            return None
        raw_ts = loaded.get(self._cooldown_slot(action, group_id))
        if not isinstance(raw_ts, str) or not raw_ts:
            return None
        try:
            return normalize_utc(datetime.fromisoformat(raw_ts.replace("Z", "+00:00")), field="last_applied_at")
        except (TypeError, ValueError):
            return None

    def append_record(self, record: SelfProfileChangeRecord) -> SelfProfileChangeRecord:
        with self.runtime.transaction() as conn:
            records = self._read_records_in_conn(conn, record.role_id, record.account_id)
            records.append(record)
            self._write_records_in_conn(conn, record.role_id, record.account_id, records)
            cooldowns = self._read_cooldowns_in_conn(conn, record.role_id, record.account_id)
            slot = self._cooldown_slot(record.action, record.group_id)
            cooldowns[slot] = stamp(record.created_at)
            self._write_cooldowns_in_conn(conn, record.role_id, record.account_id, cooldowns)
        return record

    def mark_rolled_back(
        self,
        role_id: str,
        account_id: str,
        change_id: str,
        *,
        at: datetime,
    ) -> SelfProfileChangeRecord | None:
        ts = normalize_utc(at, field="at")
        with self.runtime.transaction() as conn:
            records = self._read_records_in_conn(conn, role_id, account_id)
            updated_record: SelfProfileChangeRecord | None = None
            next_records: list[SelfProfileChangeRecord] = []
            for rec in records:
                if rec.change_id == change_id:
                    updated_record = replace(rec, rolled_back_at=ts)
                    next_records.append(updated_record)
                else:
                    next_records.append(rec)
            if updated_record is not None:
                self._write_records_in_conn(conn, role_id, account_id, next_records)
                cooldowns = self._read_cooldowns_in_conn(conn, role_id, account_id)
                slot = self._cooldown_slot(updated_record.action, updated_record.group_id)
                if cooldowns.get(slot) == stamp(updated_record.created_at):
                    fallback_ts = ""
                    for rec in reversed(next_records):
                        if rec.rolled_back_at is not None:
                            continue
                        if self._cooldown_slot(rec.action, rec.group_id) == slot:
                            fallback_ts = stamp(rec.created_at)
                            break
                    if fallback_ts:
                        cooldowns[slot] = fallback_ts
                    else:
                        cooldowns.pop(slot, None)
                    self._write_cooldowns_in_conn(conn, role_id, account_id, cooldowns)
        return updated_record


class SelfProfileService:
    """Domain orchestrator enforcing autonomy policy, cooldowns, and rollback snapshots."""

    def __init__(
        self,
        port: SelfProfilePort,
        ledger: SelfProfileLedger,
        *,
        allowed_media_roots: Sequence[str | Path] = (),
        http_redirect_probe: Callable[[str], tuple[int, str]] | None = default_avatar_http_get_probe,
    ) -> None:
        self.port = port
        self.ledger = ledger
        self.allowed_media_roots: tuple[Path, ...] = tuple(
            Path(r).resolve(strict=False) for r in allowed_media_roots if str(r or "").strip()
        )
        self.http_redirect_probe = http_redirect_probe

    def _validate_avatar_reference_sync(self, raw_ref: str) -> tuple[bool, str, str]:
        ok_ref, normalized_ref, err_detail = validate_avatar_ref(
            raw_ref,
            allowed_media_roots=self.allowed_media_roots,
        )
        if not ok_ref:
            return False, "", err_detail
        if normalized_ref.lower().startswith(("http://", "https://")):
            probe = self.http_redirect_probe or default_avatar_http_get_probe
            ok_redir, final_ref, redir_err = validate_avatar_http_redirects(
                normalized_ref,
                head_probe=probe,
            )
            if not ok_redir:
                return False, "", redir_err
            normalized_ref = final_ref
        return True, normalized_ref, ""

    async def _call_port_update_avatar(self, *, account_id: str, file_ref: str) -> SelfProfileResult:
        """Invoke ``port.update_avatar`` while avoiding duplicate HTTP 302 probes when already verified."""
        unset = object()
        raw_port_probe = getattr(self.port, "_http_redirect_probe", unset)
        same_probe = (
            raw_port_probe is not unset
            and (raw_port_probe or default_avatar_http_get_probe)
            is (self.http_redirect_probe or default_avatar_http_get_probe)
        )
        if same_probe:
            try:
                return await self.port.update_avatar(
                    account_id=account_id, file_ref=file_ref, _redirect_verified=True,
                )
            except TypeError:
                pass
        return await self.port.update_avatar(account_id=account_id, file_ref=file_ref)

    def _action_lock(self, role_id: str, account_id: str, action: str) -> asyncio.Lock:
        loop = asyncio.get_running_loop()
        per_loop = _ACTION_LOCKS.get(loop)
        if per_loop is None:
            per_loop = {}
            _ACTION_LOCKS[loop] = per_loop
        installation = str(getattr(self.ledger.runtime, "installation_id", "") or "")
        key = (installation, str(role_id), str(account_id), str(action))
        lock = per_loop.get(key)
        if lock is None:
            lock = asyncio.Lock()
            per_loop[key] = lock
        return lock

    def _remaining_cooldown(
        self,
        *,
        role_id: str,
        account_id: str,
        action: str,
        group_id: str,
        policy: SelfProfilePolicy,
        at: datetime,
    ) -> int:
        cooldown_s = policy.cooldown_seconds_for(action)
        if cooldown_s <= 0:
            return 0
        now = normalize_utc(at, field="at")
        last_applied = self.ledger.read_last_applied_at(
            role_id, account_id, action, group_id=group_id,
        )
        if last_applied is not None:
            elapsed = (now - last_applied).total_seconds()
            if elapsed < cooldown_s:
                return max(1, int(cooldown_s - elapsed))
            return 0
        records = self.ledger.list_records(role_id, account_id)
        for rec in reversed(records):
            if rec.action != action or rec.rolled_back_at is not None:
                continue
            if action == "group_card" and group_id and rec.group_id != group_id:
                continue
            elapsed = (now - rec.created_at).total_seconds()
            if elapsed < cooldown_s:
                return max(1, int(cooldown_s - elapsed))
            return 0
        return 0

    async def apply_change(
        self,
        *,
        role_id: str,
        account_id: str,
        action: str,
        value: str,
        previous_value: str = "",
        source_kind: str = "",
        reason: str = "",
        group_id: str = "",
        proactive: bool = False,
        platform: str = "",
        at: datetime | None = None,
    ) -> SelfProfileResult:
        if action not in SELF_PROFILE_ACTIONS:
            return SelfProfileResult(ok=False, status="invalid", action=str(action), detail="unsupported profile action")
        now = normalize_utc(at or datetime.now(timezone.utc), field="at")
        clean_group_id = str(group_id or "").strip()

        async with self._action_lock(role_id, account_id, action):
            def _load_policy_and_cooldown():
                pol = self.ledger.read_policy(role_id, account_id)
                rem = self._remaining_cooldown(
                    role_id=role_id,
                    account_id=account_id,
                    action=action,
                    group_id=clean_group_id,
                    policy=pol,
                    at=now,
                )
                return pol, rem

            policy, remaining = await run_sqlite_work_shielded(_load_policy_and_cooldown)
            if not policy.allows(action):
                return SelfProfileResult(
                    ok=False,
                    status="disabled",
                    action=action,
                    detail=f"autonomy switch for {action} is disabled",
                )
            if proactive and not policy.self_profile_proactive_enabled:
                return SelfProfileResult(
                    ok=False,
                    status="disabled",
                    action=action,
                    detail="proactive self-profile updates are disabled",
                )

            clean_value = str(value or "").strip()
            if not clean_value:
                return SelfProfileResult(ok=False, status="invalid", action=action, detail="empty profile value")

            if action == "avatar":
                src = str(source_kind or "wardrobe").strip().lower()
                if src not in AVATAR_SOURCE_KINDS:
                    return SelfProfileResult(
                        ok=False,
                        status="invalid",
                        action=action,
                        detail=f"unsupported avatar source: {src}",
                    )
                if src not in policy.allowed_avatar_sources:
                    return SelfProfileResult(
                        ok=False,
                        status="disabled",
                        action=action,
                        detail=f"avatar source '{src}' is disabled in policy",
                    )
                source_kind = src
            elif action == "signature":
                clean_value = clean_value[:MAX_SIGNATURE_CHARS]
                source_kind = ""
            elif action == "nickname":
                clean_value = clean_value[:MAX_NICKNAME_CHARS]
                source_kind = ""
            elif action == "group_card":
                if not clean_group_id:
                    return SelfProfileResult(ok=False, status="invalid", action=action, detail="group_id is required")
                clean_value = clean_value[:MAX_GROUP_CARD_CHARS]
                source_kind = ""

            if remaining > 0:
                return SelfProfileResult(
                    ok=False,
                    status="cooldown",
                    action=action,
                    cooldown_remaining_seconds=remaining,
                    detail=f"profile {action} is cooling down ({remaining}s remaining)",
                )

            caps = await self.port.capabilities(account_id=account_id, platform=platform)
            if not caps.supports(action):
                return SelfProfileResult(
                    ok=False,
                    status="unsupported",
                    action=action,
                    detail=f"platform '{caps.platform}' does not support {action}",
                )

            if action == "avatar":
                ok_ref, normalized_ref, err_detail = await run_sync_work_shielded(
                    self._validate_avatar_reference_sync,
                    clean_value,
                )
                if not ok_ref:
                    return SelfProfileResult(
                        ok=False,
                        status="invalid",
                        action=action,
                        detail=err_detail,
                    )
                clean_value = normalized_ref

            if action == "avatar":
                port_res = await self._call_port_update_avatar(account_id=account_id, file_ref=clean_value)
            elif action == "signature":
                port_res = await self.port.update_signature(account_id=account_id, long_nick=clean_value)
            elif action == "nickname":
                port_res = await self.port.update_nickname(account_id=account_id, nickname=clean_value)
            else:
                port_res = await self.port.update_group_card(
                    account_id=account_id,
                    group_id=clean_group_id,
                    card=clean_value,
                )

            if not port_res.ok:
                return port_res

            clean_prev = str(previous_value or port_res.previous_value or "").strip()
            if action == "avatar" and clean_prev:
                ok_prev, norm_prev, _ = await run_sync_work_shielded(
                    validate_avatar_ref,
                    clean_prev,
                    allowed_media_roots=self.allowed_media_roots,
                )
                clean_prev = norm_prev if ok_prev else ""

            change_id = f"sp-{uuid4().hex[:16]}"
            record = SelfProfileChangeRecord(
                change_id=change_id,
                role_id=role_id,
                account_id=account_id,
                action=action,
                new_value=clean_value,
                previous_value=clean_prev,
                source_kind=source_kind,
                reason=str(reason or "").strip()[:MAX_REASON_CHARS],
                group_id=clean_group_id,
                created_at=now,
            )
            await run_sqlite_work_shielded(self.ledger.append_record, record)
            return SelfProfileResult(
                ok=True,
                status="applied",
                action=action,
                new_value=clean_value,
                previous_value=record.previous_value,
                rollback_id=change_id if record.previous_value else "",
                detail=port_res.detail or "applied",
            )

    async def rollback(
        self,
        *,
        role_id: str,
        account_id: str,
        change_id: str,
        at: datetime | None = None,
    ) -> SelfProfileResult:
        """One-click restore of a prior avatar/signature/nickname/group_card snapshot."""
        now = normalize_utc(at or datetime.now(timezone.utc), field="at")
        records = await run_sqlite_work_shielded(self.ledger.list_records, role_id, account_id)
        target = next((r for r in records if r.change_id == change_id), None)
        if target is None:
            return SelfProfileResult(ok=False, status="invalid", action="", detail="change record not found")

        async with self._action_lock(role_id, account_id, target.action):
            fresh_records = await run_sqlite_work_shielded(self.ledger.list_records, role_id, account_id)
            target = next((r for r in fresh_records if r.change_id == change_id), None)
            if target is None:
                return SelfProfileResult(ok=False, status="invalid", action="", detail="change record not found")
            if target.rolled_back_at is not None:
                return SelfProfileResult(
                    ok=True,
                    status="rolled_back",
                    action=target.action,
                    new_value=target.previous_value,
                    previous_value=target.new_value,
                    rollback_id=target.change_id,
                    detail="already rolled back",
                )
            if not target.previous_value:
                return SelfProfileResult(
                    ok=False,
                    status="invalid",
                    action=target.action,
                    detail="no previous snapshot recorded for rollback",
                )

            if target.action == "avatar":
                ok_ref, norm_prev, err_detail = await run_sync_work_shielded(
                    self._validate_avatar_reference_sync,
                    target.previous_value,
                )
                if not ok_ref:
                    return SelfProfileResult(ok=False, status="invalid", action="avatar", detail=err_detail)
                res = await self._call_port_update_avatar(account_id=account_id, file_ref=norm_prev)
            elif target.action == "signature":
                res = await self.port.update_signature(account_id=account_id, long_nick=target.previous_value)
            elif target.action == "nickname":
                res = await self.port.update_nickname(account_id=account_id, nickname=target.previous_value)
            elif target.action == "group_card":
                res = await self.port.update_group_card(
                    account_id=account_id,
                    group_id=target.group_id,
                    card=target.previous_value,
                )
            else:
                return SelfProfileResult(ok=False, status="invalid", action=target.action, detail="unknown action")

            if not res.ok:
                return res
            await run_sqlite_work_shielded(
                self.ledger.mark_rolled_back,
                role_id,
                account_id,
                change_id,
                at=now,
            )
            return SelfProfileResult(
                ok=True,
                status="rolled_back",
                action=target.action,
                new_value=target.previous_value,
                previous_value=target.new_value,
                rollback_id=change_id,
                detail="rolled back to previous snapshot",
            )
