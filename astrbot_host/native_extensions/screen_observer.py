"""RAM-only background desktop presence observer for authorized private windows.

Sibling host module to ``screen_provider.py`` and ``screen_source.py`` (neither
hashed native file is modified). Polls ``GET /presence`` on remote collectors or
calls local ``probe_presence()`` strictly when at least one eligible private
window opts in via ``screen.background_presence_enabled``.

Zero disk/DB/JPEG writes, zero VLM calls, zero PROACTIVE anchors.
"""

from __future__ import annotations

import asyncio
import base64
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import importlib.util
import inspect
import io
import json
import logging
from pathlib import Path
import threading
from urllib import error as url_error, parse, request as url_request
from uuid import uuid4

from companion_v2.capabilities.models import CapabilityDesiredState
from companion_v2.capabilities.privacy import is_core
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.desktop_presence import (
    ALLOWED_APP_CATEGORIES,
    ALLOWED_DISPLAY_POWER,
    ALLOWED_DISPLAY_TOPOLOGIES,
    ALLOWED_INPUT_SOURCES,
    ALLOWED_LID_STATES,
    ALLOWED_MEDIA_STATUSES,
    ALLOWED_STATES,
    DesktopActivityEntry,
    DesktopMediaInfo,
    DesktopPowerInfo,
    DesktopPresenceSample,
    MAX_IDLE_SECONDS,
    MAX_RECENT_ACTIVITY_ENTRIES,
    MAX_TELEMETRY_TEXT_CHARS,
    REPLY_AUTO_CAPTURE_JPEG_QUALITY,
    REPLY_AUTO_CAPTURE_MAX_IMAGE_SIDE,
    REPLY_AUTO_CAPTURE_MAX_TIMEOUT_SECONDS,
    REPLY_AUTO_CAPTURE_PRESENCE_FRESH_SECONDS,
    presence_staleness_thresholds,
    sanitize_telemetry_text,
)
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import BindingState
from companion_v2.identity_policy.personas import PersonaDirectory
from companion_v2.screen.configuration import (
    GROUP as SCREEN_GROUP,
    LIMITS as SCREEN_LIMITS,
    ScreenConfigurationOwner,
    configuration_fields as screen_configuration_fields,
    validate_snapshot as validate_screen_snapshot,
)
from companion_v2.screen.models import SCREEN_EXTENSION, SCREEN_PROCESS, SCREEN_READ
from companion_v2.storage.codec import scope_values

from .screen_provider import capture_local_screen
from .screen_source import (
    MAX_BYTES as MAX_SCREEN_BYTES,
    capture_remote,
    unique_json,
    validate as validate_screen_source,
)


logger = logging.getLogger(__name__)

PRESENCE_PROTOCOL = "companion.screen-presence.v1"
PRESENCE_PROTOCOL_V2 = "companion.screen-presence.v2"
MAX_PRESENCE_RESPONSE = 16384
PRESENCE_KEYS = frozenset((
    "schema",
    "device_id",
    "captured_at",
    "state",
    "idle_seconds",
    "display_power",
    "app_category",
    "app_name",
    "window_title",
    "privacy_redacted",
    "media_active",
    "media",
    "power",
    "gaps",
))
PRESENCE_V2_OPTIONAL_KEYS = frozenset((
    "input_source",
    "physical_idle_seconds",
    "display_topology",
    "lid_state",
    "mic_active",
    "gamepad_active",
))
PRESENCE_V2_KEYS = PRESENCE_KEYS | PRESENCE_V2_OPTIONAL_KEYS
_TRANSIENT_REMOTE_ERRORS = (TimeoutError, url_error.URLError, OSError)
MEDIA_KEYS = frozenset(("status", "title", "artist", "source_app"))
POWER_KEYS = frozenset(("has_battery", "on_ac", "battery_percent", "charging", "battery_saver"))
_MIN_POLL_SECONDS, _MAX_POLL_SECONDS = SCREEN_LIMITS["background_poll_interval_seconds"]
_COLLAPSED_ACTIVITY_STATES = frozenset(("locked", "screen_off", "afk", "unknown"))
_LIVE_CAPTURE_SKIP_STATES = frozenset(("locked", "screen_off", "afk"))
_LIVE_CAPTURE_PRESENCE_MAX_TIMEOUT = 3


class PresenceUnsupportedError(Exception):
    """Raised when a remote Screen collector does not implement GET /presence (HTTP 404)."""


class _NoRedirect(url_request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("screen collector presence redirects are not allowed")


@dataclass(frozen=True)
class _EligibleWindow:
    target_key: str
    role: SubjectRef
    scope: ScopeRef
    poll_interval_seconds: int


@dataclass(frozen=True)
class LiveReplyCapture:
    """One ephemeral in-RAM desktop JPEG prepared for a single foreground reply."""

    data_url: str
    captured_at: datetime
    device_id: str
    surface: str
    width: int | None = None
    height: int | None = None
    byte_size: int = 0
    presence: DesktopPresenceSample | None = None


def _presence_blocks_live_capture(sample: DesktopPresenceSample) -> bool:
    """Auto-skip live screenshots on locked/screen_off/afk/off/private (never chat)."""
    return (
        sample.state in _LIVE_CAPTURE_SKIP_STATES
        or sample.display_power == "off"
        or sample.privacy_redacted is True
        or sample.app_category == "private"
    )


def _downscale_jpeg_bytes(
    raw_bytes: bytes,
    *,
    max_side: int = REPLY_AUTO_CAPTURE_MAX_IMAGE_SIDE,
    quality: int = REPLY_AUTO_CAPTURE_JPEG_QUALITY,
) -> tuple[bytes, int | None, int | None]:
    """In-RAM Pillow thumbnail downscale to max_side JPEG; graceful fallback if Pillow absent."""
    if type(raw_bytes) is not bytes or not 0 < len(raw_bytes) <= MAX_SCREEN_BYTES:
        raise ValueError("reply auto-capture image bytes are invalid")
    try:
        from PIL import Image
    except ImportError:
        return raw_bytes, None, None
    with Image.open(io.BytesIO(raw_bytes)) as image:
        orig_w, orig_h = image.size
        if orig_w < 1 or orig_h < 1:
            raise ValueError("reply auto-capture image dimensions are invalid")
        if image.format == "JPEG" and max(orig_w, orig_h) <= max_side:
            return raw_bytes, orig_w, orig_h
        rgb = image.convert("RGB")
        rgb.thumbnail((max_side, max_side))
        out = io.BytesIO()
        rgb.save(out, format="JPEG", quality=quality, optimize=True)
        final = out.getvalue()
        if not 0 < len(final) <= MAX_SCREEN_BYTES:
            raise ValueError("reply auto-capture downscaled image size is invalid")
        return final, rgb.size[0], rgb.size[1]


def _scope_cooldown_key(scope: object) -> str:
    if isinstance(scope, str) and scope.strip():
        return scope.strip()
    key = getattr(scope, "key", None)
    if isinstance(key, str) and key.strip():
        return key.strip()
    return str(id(scope))


def presence_url_for(remote_url: str) -> str:
    """Derive exact GET /presence URL from a validated /capture remote_url."""
    parsed = parse.urlsplit(remote_url)
    return parse.urlunsplit((parsed.scheme, parsed.netloc, "/presence", "", ""))


def _clean_optional_text(value: object, *, field_name: str) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise ValueError(f"screen collector presence {field_name} is invalid")
    cleaned = sanitize_telemetry_text(value, limit=MAX_TELEMETRY_TEXT_CHARS)
    return cleaned or None


def _parse_media_payload(raw_media: object) -> DesktopMediaInfo | None:
    if raw_media is None:
        return None
    if type(raw_media) is not dict or set(raw_media) != MEDIA_KEYS:
        raise ValueError("screen collector presence media payload is invalid")
    status = raw_media["status"]
    if type(status) is not str or status not in ALLOWED_MEDIA_STATUSES:
        raise ValueError("screen collector presence media status is invalid")
    return DesktopMediaInfo(
        status=status,
        title=_clean_optional_text(raw_media["title"], field_name="media.title"),
        artist=_clean_optional_text(raw_media["artist"], field_name="media.artist"),
        source_app=_clean_optional_text(raw_media["source_app"], field_name="media.source_app"),
    )


def _parse_power_payload(raw_power: object) -> DesktopPowerInfo | None:
    if raw_power is None:
        return None
    if type(raw_power) is not dict or set(raw_power) != POWER_KEYS:
        raise ValueError("screen collector presence power payload is invalid")
    has_battery = raw_power["has_battery"]
    if type(has_battery) is not bool:
        raise ValueError("screen collector presence power has_battery must be boolean")
    on_ac = raw_power["on_ac"]
    if on_ac is not None and type(on_ac) is not bool:
        raise ValueError("screen collector presence power on_ac is invalid")
    battery_percent = raw_power["battery_percent"]
    if battery_percent is not None and (type(battery_percent) is not int or not 0 <= battery_percent <= 100):
        raise ValueError("screen collector presence power battery_percent is invalid")
    charging = raw_power["charging"]
    if charging is not None and type(charging) is not bool:
        raise ValueError("screen collector presence power charging is invalid")
    battery_saver = raw_power["battery_saver"]
    if battery_saver is not None and type(battery_saver) is not bool:
        raise ValueError("screen collector presence power battery_saver is invalid")
    return DesktopPowerInfo(
        has_battery=has_battery,
        on_ac=on_ac,
        battery_percent=battery_percent,
        charging=charging,
        battery_saver=battery_saver,
    )


def _activity_transition_key(sample: DesktopPresenceSample) -> tuple[str, str, str | None]:
    if sample.state in _COLLAPSED_ACTIVITY_STATES or sample.display_power == "off":
        return sample.state, "unknown", None
    if sample.privacy_redacted or sample.app_category == "private":
        return sample.state, "private", None
    app_name = sanitize_telemetry_text(sample.app_name, limit=MAX_TELEMETRY_TEXT_CHARS) or None
    return sample.state, sample.app_category, app_name


def parse_presence_payload(
    payload: object,
    *,
    expected_device_id: str | None = None,
    now: datetime | None = None,
) -> DesktopPresenceSample:
    """Strictly validate a v1 (14-key) or v2 (14..20-key) zero-screenshot presence JSON object."""
    if type(payload) is not dict or "schema" not in payload:
        raise ValueError("screen collector presence payload keys are invalid")
    schema = payload["schema"]
    if schema == PRESENCE_PROTOCOL:
        if set(payload) != PRESENCE_KEYS:
            raise ValueError("screen collector presence payload keys are invalid")
    elif schema == PRESENCE_PROTOCOL_V2:
        if not (PRESENCE_KEYS <= set(payload) <= PRESENCE_V2_KEYS):
            raise ValueError("screen collector presence payload keys are invalid")
    else:
        raise ValueError("screen collector presence schema mismatch")

    device_id = payload["device_id"]
    if type(device_id) is not str or not 1 <= len(device_id) <= 256 or not device_id.strip():
        raise ValueError("screen collector presence device_id is invalid")
    if expected_device_id is not None and device_id != expected_device_id:
        raise ValueError("screen collector presence device_id does not match configured device")

    raw_captured = payload["captured_at"]
    if type(raw_captured) is not str:
        raise ValueError("screen collector presence captured_at must be ISO-8601 text")
    captured = datetime.fromisoformat(raw_captured)
    if captured.tzinfo is None or captured.utcoffset() is None:
        raise ValueError("screen collector presence captured_at must be timezone-aware")
    current = (now if isinstance(now, datetime) else datetime.now(timezone.utc)).astimezone(timezone.utc)
    if not -30 <= (current - captured.astimezone(timezone.utc)).total_seconds() <= 60:
        raise ValueError("screen collector presence timestamp outside allowed clock skew")

    state = payload["state"]
    if type(state) is not str or state not in ALLOWED_STATES:
        raise ValueError("screen collector presence state is invalid")

    idle_seconds = payload["idle_seconds"]
    if idle_seconds is not None and (type(idle_seconds) is not int or not 0 <= idle_seconds <= MAX_IDLE_SECONDS):
        raise ValueError("screen collector presence idle_seconds is invalid")

    display_power = payload["display_power"]
    if type(display_power) is not str or display_power not in ALLOWED_DISPLAY_POWER:
        raise ValueError("screen collector presence display_power is invalid")

    app_category = payload["app_category"]
    if type(app_category) is not str or app_category not in ALLOWED_APP_CATEGORIES:
        raise ValueError("screen collector presence app_category is invalid")

    app_name = _clean_optional_text(payload["app_name"], field_name="app_name")
    window_title = _clean_optional_text(payload["window_title"], field_name="window_title")

    privacy_redacted = payload["privacy_redacted"]
    if type(privacy_redacted) is not bool:
        raise ValueError("screen collector presence privacy_redacted must be boolean")

    media_active = payload["media_active"]
    if type(media_active) is not bool:
        raise ValueError("screen collector presence media_active must be boolean")

    media = _parse_media_payload(payload["media"])
    power = _parse_power_payload(payload["power"])

    gaps = payload["gaps"]
    if (type(gaps) is not list or len(gaps) > 16
            or any(type(item) is not str or len(item) > 512 for item in gaps)):
        raise ValueError("screen collector presence gaps are invalid")

    input_source: str | None = None
    physical_idle_seconds: int | None = None
    display_topology: str | None = None
    lid_state: str | None = None
    mic_active: bool | None = None
    gamepad_active: bool | None = None
    if schema == PRESENCE_PROTOCOL_V2:
        raw_input_source = payload.get("input_source")
        if raw_input_source is not None:
            if type(raw_input_source) is not str or raw_input_source not in ALLOWED_INPUT_SOURCES:
                raise ValueError("screen collector presence input_source is invalid")
            input_source = raw_input_source

        raw_physical_idle = payload.get("physical_idle_seconds")
        if raw_physical_idle is not None:
            if type(raw_physical_idle) is not int or not 0 <= raw_physical_idle <= MAX_IDLE_SECONDS:
                raise ValueError("screen collector presence physical_idle_seconds is invalid")
            physical_idle_seconds = raw_physical_idle

        raw_topology = payload.get("display_topology")
        if raw_topology is not None:
            if type(raw_topology) is not str or raw_topology not in ALLOWED_DISPLAY_TOPOLOGIES:
                raise ValueError("screen collector presence display_topology is invalid")
            display_topology = raw_topology

        raw_lid = payload.get("lid_state")
        if raw_lid is not None:
            if type(raw_lid) is not str or raw_lid not in ALLOWED_LID_STATES:
                raise ValueError("screen collector presence lid_state is invalid")
            lid_state = raw_lid

        raw_mic = payload.get("mic_active")
        if raw_mic is not None:
            if type(raw_mic) is not bool:
                raise ValueError("screen collector presence mic_active must be boolean")
            mic_active = raw_mic

        raw_gamepad = payload.get("gamepad_active")
        if raw_gamepad is not None:
            if type(raw_gamepad) is not bool:
                raise ValueError("screen collector presence gamepad_active must be boolean")
            gamepad_active = raw_gamepad

    # Defense-in-depth redaction on host side even if a collector is sloppy.
    if privacy_redacted or app_category == "private":
        app_category = "private"
        app_name = None
        window_title = None
        media = None
    elif state in ("locked", "screen_off") or display_power == "off":
        app_name = None
        window_title = None
        if media is not None and media.status != "playing":
            media = None
    elif app_category == "chat":
        window_title = None

    return DesktopPresenceSample(
        device_id=device_id,
        state=state,
        idle_seconds=idle_seconds,
        display_power=display_power,
        app_category=app_category,
        privacy_redacted=privacy_redacted,
        media_active=media_active,
        captured_at=captured.astimezone(timezone.utc),
        received_at=current,
        app_name=app_name,
        window_title=window_title,
        media=media,
        power=power,
        gaps=tuple(gaps),
        input_source=input_source,
        physical_idle_seconds=physical_idle_seconds,
        display_topology=display_topology,
        lid_state=lid_state,
        mic_active=mic_active,
        gamepad_active=gamepad_active,
    )


def fetch_remote_presence(settings: Mapping[str, object], *, now: datetime | None = None) -> DesktopPresenceSample:
    """One authenticated GET /presence request; no proxy, redirect, Origin header, or retry."""
    validated = validate_screen_source(dict(settings))
    if validated["mode"] != "remote":
        raise ValueError("remote screen presence requires remote capture mode")
    target_url = presence_url_for(validated["remote_url"])
    outgoing = url_request.Request(
        target_url,
        method="GET",
        headers={
            "Authorization": "Bearer " + validated["remote_token"],
            "Accept": "application/json",
            "X-Companion-Presence-Schema": "2",
        },
    )
    opener = url_request.build_opener(url_request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(outgoing, timeout=validated["timeout_seconds"]) as response:
            if response.status != 200 or response.headers.get_content_type() != "application/json":
                raise ValueError("screen collector presence response is unavailable")
            body = response.read(MAX_PRESENCE_RESPONSE + 1)
    except url_error.HTTPError as exc:
        if exc.code == 404:
            raise PresenceUnsupportedError(target_url) from None
        raise ValueError(f"screen collector presence returned HTTP {exc.code}") from None
    if len(body) > MAX_PRESENCE_RESPONSE:
        raise ValueError("screen collector presence response is too large")
    decoded = unique_json(body)
    current = (now if isinstance(now, datetime) else datetime.now(timezone.utc)).astimezone(timezone.utc)
    return parse_presence_payload(decoded, expected_device_id=validated["device_id"], now=current)


def screen_window_consented(runtime, *, subject: SubjectRef | None, scope: ScopeRef | None) -> bool:
    """Return True when this exact private window has active Screen consent or unrevoked core access."""
    if (runtime is None or subject is None or scope is None
            or getattr(scope, "kind", None) is not ScopeKind.PRIVATE
            or getattr(scope, "native_scope_id", "") in ("", "*")):
        return False
    capabilities = CapabilityRepository(runtime)
    if is_core(runtime, subject):
        for capability_id in (SCREEN_READ, SCREEN_PROCESS):
            consent = capabilities.consent(
                extension_id=SCREEN_EXTENSION,
                capability_id=capability_id,
                subject=subject,
                scope=scope,
            )
            if not consent.is_success and consent.failure.code == "capability_consent_revoked":
                return False
        return True
    for capability_id in (SCREEN_READ, SCREEN_PROCESS):
        consent = capabilities.consent(
            extension_id=SCREEN_EXTENSION,
            capability_id=capability_id,
            subject=subject,
            scope=scope,
        )
        if not consent.is_success:
            return False
    return True


def _load_local_probe_presence():
    """Lazily resolve probe_presence() from tools/remote_screen_collector.py."""
    try:
        from tools import remote_screen_collector as collector
        func = getattr(collector, "probe_presence", None)
        if callable(func):
            return func
    except Exception:
        pass
    collector_path = Path(__file__).resolve().parents[2] / "tools" / "remote_screen_collector.py"
    if not collector_path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_companion_v2_local_screen_collector", collector_path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    func = getattr(module, "probe_presence", None)
    return func if callable(func) else None


def _source_fingerprint(settings: Mapping[str, object]) -> str:
    return hashlib.sha256(json.dumps(dict(settings), sort_keys=True).encode("utf-8")).hexdigest()


def _window_owner_subjects(runtime, scope: ScopeRef) -> tuple[SubjectRef, ...]:
    """Resolve the human owner subject(s) bound to this exact private window."""
    if scope.is_resolved:
        route = PersonaDirectory(runtime).route(scope)
        if route is not None and route.user is not None and route.user.kind is SubjectKind.HUMAN:
            return (route.user,)

    subjects: list[SubjectRef] = []
    seen: set[SubjectRef] = set()
    auth_rows = runtime.read_all(
        """SELECT DISTINCT subject_kind, subject_id
           FROM capability_authorizations
           WHERE extension_id = ? AND capability_id = ? AND state = 'active'
             AND installation_id = ? AND platform = ? AND scope_kind = ? AND native_scope_id = ?
             AND bot_id = ? AND account_id = ? AND conversation_id = ? AND session_id = ?""",
        (SCREEN_EXTENSION, SCREEN_READ, *scope_values(scope)),
    )
    for row in auth_rows:
        if row["subject_kind"] != SubjectKind.HUMAN.value:
            continue
        candidate = SubjectRef(runtime.installation_id, SubjectKind.HUMAN, row["subject_id"])
        if candidate not in seen:
            seen.add(candidate)
            subjects.append(candidate)

    binding_rows = runtime.read_all(
        """SELECT payload_json FROM identity_bindings
           WHERE installation_id = ? AND platform = ? AND native_account_id = ?
             AND bot_id = ? AND account_id = ?
           ORDER BY revision DESC""",
        (scope.installation_id, scope.platform, scope.native_scope_id,
         scope.bot_id or "", scope.account_id or ""),
    )
    for row in binding_rows:
        try:
            doc = json.loads(row["payload_json"])
            if doc.get("state") != BindingState.ACTIVE.value:
                continue
            subj = doc.get("subject")
            if not isinstance(subj, dict) or subj.get("kind") != SubjectKind.HUMAN.value:
                continue
            candidate = SubjectRef(subj["installation_id"], SubjectKind.HUMAN, subj["subject_id"])
            if candidate.installation_id == runtime.installation_id and candidate not in seen:
                seen.add(candidate)
                subjects.append(candidate)
        except Exception:
            continue
    return tuple(subjects)


class DesktopScreenObserver:
    """RAM-only background poller for desktop active/AFK presence."""

    def __init__(
        self,
        registry,
        application,
        *,
        now=None,
        source_reader=None,
        remote_presence_fetcher=None,
        local_presence_prober=None,
        remote_capture_fetcher=None,
        local_capture_fetcher=None,
    ) -> None:
        self.registry = registry
        self.application = application
        self.runtime = getattr(application, "runtime", None)
        self.now = now or getattr(registry, "now", None) or (lambda: datetime.now(timezone.utc))
        self._source_reader = source_reader
        self._remote_presence_fetcher = remote_presence_fetcher or fetch_remote_presence
        self._local_presence_prober = local_presence_prober
        self._remote_capture_fetcher = remote_capture_fetcher or capture_remote
        self._local_capture_fetcher = local_capture_fetcher or capture_local_screen

        self._lock = threading.RLock()
        self._latest_presence: DesktopPresenceSample | None = None
        self._recent_activity: deque[DesktopActivityEntry] = deque(maxlen=MAX_RECENT_ACTIVITY_ENTRIES)
        self._last_reply_capture_at: dict[str, datetime] = {}
        self._reply_capture_inflight: set[str] = set()
        self._source_fp: str | None = None
        self._unsupported_remote_urls: set[str] = set()
        self._last_error_key: str | None = None
        self._remote_transient_failures: int = 0
        self._remote_outage_warned: bool = False
        self._generation = 0
        self._closed = False

        self._loop: asyncio.AbstractEventLoop | None = None
        self._wake: asyncio.Event | None = None
        self._task: asyncio.Task | None = None
        self._poll_lock = asyncio.Lock()

    def latest_presence(self) -> DesktopPresenceSample | None:
        """Return the newest in-memory presence sample (thread-safe), or None."""
        with self._lock:
            if self._closed:
                return None
            return self._latest_presence

    def recent_activity(self) -> tuple[DesktopActivityEntry, ...]:
        """Return the bounded in-memory recent activity timeline (thread-safe)."""
        with self._lock:
            if self._closed:
                return ()
            return tuple(self._recent_activity)

    def _record_activity_locked(self, sample: DesktopPresenceSample, *, stale_seconds: int) -> None:
        """Append or extend the RAM recent_activity ring buffer under self._lock (never stores window_title)."""
        state, category, app_name = _activity_transition_key(sample)
        sample_at = sample.received_at.astimezone(timezone.utc)
        if self._recent_activity:
            last = self._recent_activity[-1]
            gap_seconds = (sample_at - last.ended_at).total_seconds()
            if 0 <= gap_seconds <= max(1, int(stale_seconds)) and (
                last.state, last.app_category, last.app_name,
            ) == (state, category, app_name):
                self._recent_activity[-1] = DesktopActivityEntry(
                    state=last.state,
                    app_category=last.app_category,
                    app_name=last.app_name,
                    started_at=last.started_at,
                    ended_at=sample_at,
                )
                return
        self._recent_activity.append(DesktopActivityEntry(
            state=state,
            app_category=category,
            app_name=app_name,
            started_at=sample_at,
            ended_at=sample_at,
        ))

    def clear_reply_capture_cooldown(self, scope_key: str | None = None) -> None:
        """Clear per-window RAM cooldown timestamps for inbound live capture."""
        with self._lock:
            if scope_key is None:
                self._last_reply_capture_at.clear()
            else:
                self._last_reply_capture_at.pop(scope_key, None)

    def scrub(self, *, clear_unsupported: bool = False) -> None:
        """Immediately erase all in-memory presence state and fence in-flight probes."""
        with self._lock:
            self._generation += 1
            self._latest_presence = None
            self._recent_activity.clear()
            self._last_reply_capture_at.clear()
            self._last_error_key = None
            self._remote_transient_failures = 0
            self._remote_outage_warned = False
            if clear_unsupported:
                self._unsupported_remote_urls.clear()

    def invalidate(self, *, scrub: bool = False) -> None:
        """Re-evaluate eligibility promptly; optionally scrub RAM and 404 cache immediately."""
        if scrub:
            self.scrub(clear_unsupported=True)
        loop = self._loop
        wake = self._wake
        if wake is not None and loop is not None and not loop.is_closed():
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is loop:
                wake.set()
            else:
                try:
                    loop.call_soon_threadsafe(wake.set)
                except RuntimeError:
                    pass

    def start(self) -> None:
        """Start the background loop on the running asyncio loop (idempotent)."""
        if self._closed:
            return
        if self._task is not None and not self._task.done():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._loop = loop
        self._wake = asyncio.Event()
        self._task = loop.create_task(self._run_loop(), name="companion-v2:screen-observer")

    def close(self) -> None:
        """Synchronously mark closed, scrub RAM, and cancel the background task."""
        self._closed = True
        self.scrub(clear_unsupported=True)
        task = self._task
        if task is not None and not task.done():
            task.cancel()
        self.invalidate(scrub=False)

    async def aclose(self) -> None:
        """Cancel the background loop, await clean shutdown, and scrub RAM."""
        self.close()
        task = self._task
        if task is not None:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self._task = None
        self.scrub(clear_unsupported=True)

    def _screen_installation_active(self) -> bool:
        if self._closed or self.runtime is None:
            return False
        blocked = getattr(self.registry, "_blocked_extension_ids", ())
        if SCREEN_EXTENSION in blocked:
            return False
        installed = CapabilityRepository(self.runtime).installation(extension_id=SCREEN_EXTENSION)
        if not installed.is_success:
            return False
        current = installed.unwrap()
        if current.desired_state is not CapabilityDesiredState.ACTIVE:
            return False
        current_pkg_fn = getattr(self.registry, "current_package", None)
        if callable(current_pkg_fn):
            package = current_pkg_fn(SCREEN_EXTENSION)
            if package is not None and (
                current.package_id, current.package_version, current.artifact_hash,
            ) != (package.package_id, package.package_version, package.artifact_hash):
                return False
        return True

    def _eligible_windows(self) -> list[_EligibleWindow]:
        """Discover private windows with active Screen install, role, consent, and presence opt-in."""
        if not self._screen_installation_active():
            return []
        store = getattr(self.runtime, "configuration_store", None)
        if store is None:
            return []
        rows = store.read_all(
            """SELECT t.target_key, t.target_json
               FROM configuration_values AS v
               JOIN configuration_targets AS t ON t.target_key = v.target_key
               WHERE v.field_id = ? AND v.value_json = 'true'""",
            (SCREEN_GROUP + ".background_presence_enabled",),
        )
        if not rows:
            return []

        capabilities = CapabilityRepository(self.runtime)
        owner = ScreenConfigurationOwner(self.runtime)
        fields = screen_configuration_fields()
        personas = PersonaDirectory(self.runtime)
        observed_at = self.now()
        eligible: list[_EligibleWindow] = []

        for row in rows:
            try:
                doc = json.loads(row["target_json"])
                if (type(doc) is not dict
                        or doc.get("layer") != ConfigLayer.WINDOW.value
                        or doc.get("installation_id") != self.runtime.installation_id):
                    continue
                role_id = doc.get("role_id")
                scope_doc = doc.get("scope")
                if not isinstance(role_id, str) or not role_id.strip() or not isinstance(scope_doc, dict):
                    continue
                scope = ScopeRef.restore(scope_doc)
                if (scope.kind is not ScopeKind.PRIVATE
                        or scope.native_scope_id in ("", "*")
                        or scope.installation_id != self.runtime.installation_id):
                    continue
                role = SubjectRef(self.runtime.installation_id, SubjectKind.BOT, role_id)
                target = ConfigTarget(
                    self.runtime.installation_id,
                    ConfigLayer.WINDOW,
                    role,
                    scope,
                    bot_id=doc.get("bot_id"),
                )
                snapshot = owner.read(target, fields)
                effective = validate_screen_snapshot({
                    key.removeprefix(SCREEN_GROUP + "."): item.value
                    for key, item in snapshot.fields.items()
                })
                if effective.get("background_presence_enabled") is not True:
                    continue
                poll_interval = int(effective["background_poll_interval_seconds"])
                poll_interval = max(_MIN_POLL_SECONDS, min(_MAX_POLL_SECONDS, poll_interval))

                # If a live persona binding exists for this scope, verify the role is still active.
                if scope.is_resolved:
                    resolved_role = personas.resolve(scope, observed_at=observed_at)
                    if resolved_role.is_success and resolved_role.unwrap().binding.role != role:
                        continue

                if not capabilities.require_role_enabled(
                    extension_id=SCREEN_EXTENSION,
                    role=role,
                    bot_id=scope.bot_id,
                ).is_success:
                    continue

                subjects = _window_owner_subjects(self.runtime, scope)
                if not any(screen_window_consented(self.runtime, subject=subject, scope=scope)
                           for subject in subjects):
                    continue

                eligible.append(_EligibleWindow(
                    target_key=row["target_key"],
                    role=role,
                    scope=scope,
                    poll_interval_seconds=poll_interval,
                ))
            except Exception:
                continue
        return eligible

    def _read_source(self) -> dict | None:
        if self._source_reader is not None:
            raw = self._source_reader()
        else:
            api = getattr(self.registry, "api", None)
            port = api(SCREEN_EXTENSION) if callable(api) else None
            source = getattr(port, "source", None)
            if source is None or not callable(getattr(source, "read", None)):
                return None
            raw = source.read()
        if raw is None:
            return None
        validated = validate_screen_source(dict(raw))
        fingerprint = _source_fingerprint(validated)
        with self._lock:
            if self._source_fp is not None and fingerprint != self._source_fp:
                self._generation += 1
                self._latest_presence = None
                self._recent_activity.clear()
                self._last_reply_capture_at.clear()
                self._last_error_key = None
                self._remote_transient_failures = 0
                self._remote_outage_warned = False
                self._unsupported_remote_urls.clear()
            self._source_fp = fingerprint
        return validated

    def _probe_local(self, settings: Mapping[str, object], current: datetime) -> DesktopPresenceSample | None:
        prober = self._local_presence_prober
        if prober is None:
            prober = _load_local_probe_presence()
        if not callable(prober):
            self._log_error_once("local:missing", "本地桌面在场探测入口不可用（缺少 probe_presence）")
            return None
        device_id = str(settings.get("device_id") or "").strip() or "local-desktop"
        probe_cfg = {"device_id": device_id}
        accepts_schema = False
        try:
            params = inspect.signature(prober).parameters
            accepts_schema = "schema_version" in params or any(
                p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
            )
        except (TypeError, ValueError):
            accepts_schema = False
        if accepts_schema:
            raw = prober(probe_cfg, now=current, schema_version=2)
        else:
            raw = prober(probe_cfg, now=current)
        if isinstance(raw, DesktopPresenceSample):
            return raw
        return parse_presence_payload(raw, expected_device_id=None, now=current)

    def _log_error_once(self, key: str, message: str) -> None:
        with self._lock:
            if self._last_error_key == key:
                return
            self._last_error_key = key
        logger.warning("[CompanionV2][screen_observer] %s", message)

    def _record_remote_transient_failure(self, exc: BaseException) -> None:
        error_type = type(exc).__name__
        with self._lock:
            self._remote_transient_failures += 1
            failures = self._remote_transient_failures
            should_warn = failures > 3 and not self._remote_outage_warned
            if should_warn:
                self._remote_outage_warned = True
        if failures == 1:
            logger.info(
                "[CompanionV2][screen_observer] 远程桌面在场轮询暂不可达，等待休眠唤醒或隧道重连 error_type=%s",
                error_type,
            )
        elif should_warn:
            logger.warning(
                "[CompanionV2][screen_observer] 远程桌面在场轮询连续中断（旧状态将按时效自然降级）failures=%d error_type=%s",
                failures,
                error_type,
            )

    async def _poll_remote_once(
        self,
        settings: Mapping[str, object],
        current: datetime,
    ) -> DesktopPresenceSample | None:
        target_url = presence_url_for(settings["remote_url"])
        with self._lock:
            if target_url in self._unsupported_remote_urls:
                return None
        try:
            return await asyncio.to_thread(self._remote_presence_fetcher, settings, now=current)
        except PresenceUnsupportedError:
            with self._lock:
                first_seen = target_url not in self._unsupported_remote_urls
                self._unsupported_remote_urls.add(target_url)
                self._latest_presence = None
                self._recent_activity.clear()
                self._remote_transient_failures = 0
                self._remote_outage_warned = False
                self._generation += 1
            if first_seen:
                logger.info(
                    "[CompanionV2][screen_observer] 远程采集端不支持 /presence（404），已静默降级停用轮询 url=%s",
                    target_url,
                )
            return None
        except url_error.HTTPError as exc:
            self._log_error_once(
                f"remote:{type(exc).__name__}",
                f"远程桌面在场轮询失败（旧状态将按时效自然降级）error_type={type(exc).__name__}",
            )
            return None
        except _TRANSIENT_REMOTE_ERRORS as exc:
            self._record_remote_transient_failure(exc)
            return None
        except Exception as exc:
            self._log_error_once(
                f"remote:{type(exc).__name__}",
                f"远程桌面在场轮询失败（旧状态将按时效自然降级）error_type={type(exc).__name__}",
            )
            return None

    async def poll_once(self) -> DesktopPresenceSample | None:
        """Run one guarded presence poll cycle; returns new sample or None."""
        async with self._poll_lock:
            if self._closed:
                return None
            windows = await asyncio.to_thread(self._eligible_windows)
            if not windows:
                self.scrub(clear_unsupported=False)
                return None
            try:
                settings = await asyncio.to_thread(self._read_source)
            except Exception as exc:
                self._log_error_once(f"source:{type(exc).__name__}", f"读取屏幕来源配置失败: {type(exc).__name__}")
                return None
            if settings is None:
                return None

            with self._lock:
                generation = self._generation

            mode = settings["mode"]
            current = self.now()
            sample: DesktopPresenceSample | None = None
            if mode == "remote":
                sample = await self._poll_remote_once(settings, current)
                if sample is None:
                    return None
            elif mode == "local":
                try:
                    sample = await asyncio.to_thread(self._probe_local, settings, current)
                except Exception as exc:
                    self._log_error_once(
                        f"local:{type(exc).__name__}",
                        f"本地桌面在场探测失败 error_type={type(exc).__name__}",
                    )
                    return None
            else:
                return None

            if sample is None:
                return None
            poll_interval = min(item.poll_interval_seconds for item in windows)
            stale_seconds, _ = presence_staleness_thresholds(poll_interval)
            with self._lock:
                if self._closed or self._generation != generation:
                    return None
                recovered_failures = self._remote_transient_failures
                self._latest_presence = sample
                self._record_activity_locked(sample, stale_seconds=stale_seconds)
                self._last_error_key = None
                self._remote_transient_failures = 0
                self._remote_outage_warned = False
            if recovered_failures > 0:
                logger.info(
                    "[CompanionV2][screen_observer] 远程桌面在场轮询已恢复（此前连续中断 %d 次）",
                    recovered_failures,
                )
            return sample

    async def _fresh_presence_for_reply(
        self,
        settings: Mapping[str, object],
        current: datetime,
    ) -> tuple[bool, DesktopPresenceSample | None]:
        """Obtain fresh (<=30s) /presence before live capture; fail fast on network errors, 404 falls through."""
        with self._lock:
            cached = self._latest_presence
        if cached is not None:
            age = (current - cached.received_at.astimezone(timezone.utc)).total_seconds()
            if 0 <= age <= REPLY_AUTO_CAPTURE_PRESENCE_FRESH_SECONDS:
                if _presence_blocks_live_capture(cached):
                    return False, cached
                return True, cached

        presence_timeout = max(1, min(int(settings["timeout_seconds"]), _LIVE_CAPTURE_PRESENCE_MAX_TIMEOUT))
        mode = settings["mode"]
        sample: DesktopPresenceSample | None = None
        if mode == "remote":
            target_url = presence_url_for(settings["remote_url"])
            with self._lock:
                if target_url in self._unsupported_remote_urls:
                    return True, None
            probe_settings = {**settings, "timeout_seconds": presence_timeout}
            try:
                sample = await asyncio.wait_for(
                    asyncio.to_thread(self._remote_presence_fetcher, probe_settings, now=current),
                    timeout=float(presence_timeout),
                )
            except PresenceUnsupportedError:
                with self._lock:
                    first_seen = target_url not in self._unsupported_remote_urls
                    self._unsupported_remote_urls.add(target_url)
                if first_seen:
                    logger.info(
                        "[CompanionV2][screen_observer] 远程采集端不支持 /presence（404），入站附屏降级直采 url=%s",
                        target_url,
                    )
                return True, None
            except Exception as exc:
                self._log_error_once(
                    f"reply-presence:{type(exc).__name__}",
                    f"入站附屏前 /presence 快速探测失败，跳过本轮附屏 error_type={type(exc).__name__}",
                )
                return False, None
        elif mode == "local":
            try:
                sample = await asyncio.wait_for(
                    asyncio.to_thread(self._probe_local, settings, current),
                    timeout=float(presence_timeout),
                )
            except Exception as exc:
                self._log_error_once(
                    f"reply-local-presence:{type(exc).__name__}",
                    f"本地入站附屏前在场探测失败，跳过本轮附屏 error_type={type(exc).__name__}",
                )
                return False, None
            if sample is None:
                return True, None
        else:
            return False, None

        if sample is not None and _presence_blocks_live_capture(sample):
            return False, sample
        return True, sample

    async def capture_for_reply(
        self,
        scope,
        *,
        at: datetime | None = None,
        cooldown_seconds: int = 60,
        now: datetime | None = None,
    ) -> LiveReplyCapture | None:
        """Capture one ephemeral, in-RAM JPEG for an authorized inbound private reply.

        Zero disk/DB/operations.sqlite3/screen_originals writes and zero secondary VLM calls.
        """
        if self._closed:
            return None
        raw_now = at if isinstance(at, datetime) else (now if isinstance(now, datetime) else self.now())
        current = (raw_now.replace(tzinfo=timezone.utc) if raw_now.tzinfo is None else raw_now.astimezone(timezone.utc))
        scope_key = _scope_cooldown_key(scope)
        effective_cooldown = max(0, int(cooldown_seconds))

        with self._lock:
            if self._closed or scope_key in self._reply_capture_inflight:
                return None
            if effective_cooldown > 0:
                last_at = self._last_reply_capture_at.get(scope_key)
                if last_at is not None and 0 <= (current - last_at).total_seconds() < effective_cooldown:
                    return None
            self._reply_capture_inflight.add(scope_key)

        try:
            if self.runtime is not None and not await asyncio.to_thread(self._screen_installation_active):
                return None
            try:
                settings = await asyncio.to_thread(self._read_source)
            except Exception as exc:
                self._log_error_once(
                    f"reply-source:{type(exc).__name__}",
                    f"读取入站附屏来源配置失败 error_type={type(exc).__name__}",
                )
                return None
            if settings is None:
                return None

            with self._lock:
                if self._closed:
                    return None
                generation = self._generation

            proceed, presence = await self._fresh_presence_for_reply(settings, current)
            if not proceed:
                return None

            capture_timeout = max(1, min(int(settings["timeout_seconds"]), REPLY_AUTO_CAPTURE_MAX_TIMEOUT_SECONDS))
            mode = settings["mode"]
            raw_bytes: bytes | None = None
            try:
                if mode == "remote":
                    capture_settings = {**settings, "timeout_seconds": capture_timeout}
                    invocation_id = "reply-auto-" + uuid4().hex
                    remote = await asyncio.wait_for(
                        asyncio.to_thread(self._remote_capture_fetcher, capture_settings, invocation_id, now=current),
                        timeout=float(capture_timeout),
                    )
                    raw_bytes = remote.content if hasattr(remote, "content") else remote
                    device_id = str(getattr(remote, "device_id", "") or settings.get("device_id") or "").strip() or "remote-desktop"
                    surface = str(getattr(remote, "surface", "") or "desktop").strip() or "desktop"
                    raw_cap = getattr(remote, "captured_at", None)
                    captured_at = datetime.fromisoformat(raw_cap).astimezone(timezone.utc) if isinstance(raw_cap, str) else current
                elif mode == "local":
                    raw_bytes = await asyncio.wait_for(
                        asyncio.to_thread(self._local_capture_fetcher),
                        timeout=float(capture_timeout),
                    )
                    device_id = str(settings.get("device_id") or "").strip() or "local-desktop"
                    surface = "desktop"
                    captured_at = current
                else:
                    return None

                jpeg_bytes, width, height = await asyncio.to_thread(_downscale_jpeg_bytes, raw_bytes)
            except Exception as exc:
                self._log_error_once(
                    f"reply-capture:{type(exc).__name__}",
                    f"入站实时截屏失败，本轮降级为纯文本回复 error_type={type(exc).__name__}",
                )
                return None
            finally:
                raw_bytes = None

            data_url = "data:image/jpeg;base64," + base64.b64encode(jpeg_bytes).decode("ascii")
            byte_size = len(jpeg_bytes)
            with self._lock:
                if self._closed or self._generation != generation:
                    return None
                self._last_reply_capture_at[scope_key] = current
            return LiveReplyCapture(
                data_url=data_url,
                captured_at=captured_at,
                device_id=device_id,
                surface=surface,
                width=width,
                height=height,
                byte_size=byte_size,
                presence=presence,
            )
        finally:
            with self._lock:
                self._reply_capture_inflight.discard(scope_key)

    async def _run_loop(self) -> None:
        while not self._closed:
            wake = self._wake
            if wake is None:
                return
            wake.clear()
            try:
                windows = await asyncio.to_thread(self._eligible_windows)
                if not windows:
                    self.scrub(clear_unsupported=False)
                    await wake.wait()
                    continue
                await self.poll_once()
                interval = min(item.poll_interval_seconds for item in windows)
                interval = max(_MIN_POLL_SECONDS, min(_MAX_POLL_SECONDS, interval))
                try:
                    await asyncio.wait_for(wake.wait(), timeout=interval)
                except asyncio.TimeoutError:
                    pass
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._log_error_once(
                    f"loop:{type(exc).__name__}",
                    f"后台桌面在场循环异常 error_type={type(exc).__name__}",
                )
                try:
                    await asyncio.wait_for(wake.wait(), timeout=_MIN_POLL_SECONDS)
                except asyncio.TimeoutError:
                    pass
                except asyncio.CancelledError:
                    break


__all__ = [
    "DesktopScreenObserver",
    "LiveReplyCapture",
    "MAX_PRESENCE_RESPONSE",
    "MEDIA_KEYS",
    "POWER_KEYS",
    "PRESENCE_KEYS",
    "PRESENCE_PROTOCOL",
    "PRESENCE_PROTOCOL_V2",
    "PRESENCE_V2_KEYS",
    "PresenceUnsupportedError",
    "fetch_remote_presence",
    "parse_presence_payload",
    "presence_url_for",
    "screen_window_consented",
]
