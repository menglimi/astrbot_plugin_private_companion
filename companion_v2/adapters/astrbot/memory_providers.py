"""Host-local registrations for third-party memory readers and writers."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hmac
import inspect
import json
import math
import time
from time import monotonic
from copy import deepcopy
from typing import Callable
from uuid import uuid4

from companion_v2.execution.models import TaskError, encode


REGISTRY_ATTRIBUTE = "_private_companion_memory_providers"
PROVIDER_API_VERSION = "companion.external-memory.v1"


def memory_provider_registry(context):
    return getattr(context, REGISTRY_ATTRIBUTE, None)


def memory_context_document(context):
    return json.loads(encode({"scope": context.scope.document(),
        "role": context.role_binding.role, "role_binding_revision": context.role_binding.revision,
        "user": context.actor.subject, "principal": context.actor.principal,
        "audience": context.audience}))


@dataclass(frozen=True)
class MemoryProviderRegistration:
    provider_id: str
    registration_id: str
    plugin: object
    display_name: str
    priority: int
    handles_model_memory: bool
    timeout_seconds: float
    read: Callable | None = None
    write: Callable | None = None
    summary: Callable | None = None
    is_active: Callable | None = None
    linked_memory_read: bool = False
    handles_group_people: bool = False


@dataclass(frozen=True)
class _LinkedScopeLease:
    lease_id: str
    caller_provider_id: str
    registration_id: str
    entry: MemoryProviderRegistration
    session_id: str
    purpose: str
    target_account_id: str
    account_id: str
    bot_id: str
    owner_bot_id: str
    connection_generation: int | None
    scope_key: str
    conversation_id: str
    linked_group_id: str
    link_revision: int
    role_id: str
    role_binding_revision: int | None
    persona_id: str
    default_persona_id: str | None
    snapshot: dict
    mono_expires: float
    expires_at: float


class ExternalMemoryProviderRegistry:
    """Callbacks are leased to one live Star instance and one host lifetime."""

    def __init__(self, context, *, host_active=lambda: True, owner=None, install=True,
                 read_group_roster=None, read_group_person_clues=None):
        self.context = context
        self._host_active = host_active
        self._entries = {}
        self._read_leases = {}
        self._linked_scope_leases = {}
        self._linked_scope_resolver = None
        self._linked_scope_checked_resolver = None
        self._last_linked_scope_denial_reason = ""
        self._closed = False
        self.owner = owner
        self._group_roster_reader = read_group_roster
        self._group_person_clues_reader = read_group_person_clues
        if install:
            setattr(context, REGISTRY_ATTRIBUTE, self)

    def bind_group_people_hooks(self, *, read_group_roster=None, read_group_person_clues=None):
        """Attach optional host-provided read-only pure-dict group people hooks."""
        if read_group_roster is not None:
            self._group_roster_reader = read_group_roster
        if read_group_person_clues is not None:
            self._group_person_clues_reader = read_group_person_clues

    def register(self, provider_id, *, plugin, read=None, write=None, summary=None,
                 display_name="", priority=0, handles_model_memory=False,
                 is_active=None, timeout_seconds=5.0, linked_memory_read=False,
                 handles_group_people=False):
        if self._closed or not self._host_active() or memory_provider_registry(self.context) is not self:
            raise ValueError("memory provider registry is closed")
        if not isinstance(provider_id, str) or not provider_id.strip() or provider_id != provider_id.strip():
            raise ValueError("memory provider requires a non-blank provider_id")
        if plugin is None:
            raise ValueError("memory provider requires its owning plugin instance")
        if not any(callable(value) for value in (read, write, summary)):
            raise ValueError("memory provider requires a read, write or summary callback")
        if any(value is not None and not callable(value) for value in (read, write, summary, is_active)):
            raise ValueError("memory provider callbacks must be callable")
        if (not isinstance(display_name, str) or type(priority) is not int
                or type(handles_model_memory) is not bool or type(linked_memory_read) is not bool
                or type(handles_group_people) is not bool):
            raise ValueError("invalid memory provider metadata")
        if (type(timeout_seconds) not in (int, float) or not math.isfinite(timeout_seconds)
                or timeout_seconds <= 0):
            raise ValueError("memory provider timeout must be positive and finite")
        previous = self._entries.get(provider_id)
        if previous is not None and previous.plugin is not plugin and self._plugin_active(previous):
            raise ValueError("memory provider_id belongs to another active plugin")
        entry = MemoryProviderRegistration(provider_id, uuid4().hex, plugin,
            display_name.strip() or provider_id, priority, handles_model_memory,
            float(timeout_seconds), read, write, summary, is_active, linked_memory_read,
            handles_group_people)
        if previous is not None:
            self._purge_linked_scope_leases(entry=previous, registration_id=previous.registration_id)
        self._entries[provider_id] = entry
        return entry.registration_id

    def unregister(self, registration_id):
        for provider_id, entry in tuple(self._entries.items()):
            if entry.registration_id == registration_id:
                del self._entries[provider_id]
                self._purge_linked_scope_leases(entry=entry, registration_id=registration_id)
                return True
        return False

    def _purge_linked_scope_leases(self, *, entry=None, registration_id=None):
        for lease_id, lease in tuple(self._linked_scope_leases.items()):
            if (
                (entry is not None and lease.entry is entry)
                or (registration_id is not None and lease.registration_id == registration_id)
            ):
                self._linked_scope_leases.pop(lease_id, None)

    def _plugin_active(self, entry):
        try:
            return any(getattr(star, "star_cls", None) is entry.plugin
                       and bool(getattr(star, "activated", False))
                       for star in self.context.get_all_stars())
        except Exception:
            return False

    def active(self, entry):
        if (self._closed or not self._host_active() or memory_provider_registry(self.context) is not self
                or self._entries.get(entry.provider_id) is not entry or not self._plugin_active(entry)):
            return False
        if entry.is_active is None:
            return True
        try:
            value = entry.is_active()
            if inspect.isawaitable(value):
                if inspect.iscoroutine(value):
                    value.close()
                return False
            return value is True
        except Exception:
            return False

    def _ordered(self):
        return sorted(tuple(self._entries.values()), key=lambda entry: (-entry.priority, entry.provider_id))

    @property
    def closed(self):
        return self._closed

    def host_active(self):
        try:
            return bool(self._host_active())
        except Exception:
            return False

    def select(self, capability=None, *, handles_model_memory=None, handles_group_people=None, provider_id=None):
        if provider_id is not None:
            entry = self._entries.get(provider_id)
            if entry is None:
                return None
            if capability is not None and getattr(entry, capability, None) is None:
                return None
            if handles_model_memory is not None and entry.handles_model_memory is not handles_model_memory:
                return None
            if handles_group_people is not None and entry.handles_group_people is not handles_group_people:
                return None
            return entry if self.active(entry) else None
        for entry in self._ordered():
            if capability is not None and getattr(entry, capability, None) is None:
                continue
            if handles_model_memory is not None and entry.handles_model_memory is not handles_model_memory:
                continue
            if handles_group_people is not None and entry.handles_group_people is not handles_group_people:
                continue
            if self.active(entry):
                return entry
        return None

    def handles_group_people(self) -> bool:
        """Return True when an active external memory provider handles group people tools/views."""
        return self.select(handles_group_people=True) is not None

    async def read_group_roster(self, event, *, fresh: bool = False, user_id: str = "") -> dict | None:
        """Fail-Open pure-dict read of the host's shared GroupRosterService snapshot."""
        if self._closed or not self.host_active():
            return None
        reader = self._group_roster_reader
        if not callable(reader):
            return None
        try:
            result = reader(event, fresh=bool(fresh), user_id=str(user_id or ""))
            if inspect.isawaitable(result):
                result = await result
            return result if isinstance(result, dict) else None
        except Exception:
            return None

    def read_group_person_clues(self, group_id: str, user_ids: list[str] | None = None, *,
                                event=None, registration_id: str | None = None) -> dict[str, dict]:
        """Read group clues from an admitted event for an active group-people provider."""
        if event is None or not registration_id or not callable(self._group_person_clues_reader):
            return {}
        entry = next((entry for entry in self._entries.values()
                      if entry.registration_id == registration_id and entry.handles_group_people), None)
        if entry is None or not self.active(entry):
            return {}
        try:
            result = self._group_person_clues_reader(event, str(group_id or "").strip(), user_ids)
            return result if isinstance(result, dict) else {}
        except Exception:
            return {}

    def snapshot(self):
        return [{"provider_id": entry.provider_id, "display_name": entry.display_name,
                 "priority": entry.priority, "active": self.active(entry),
                 "handles_model_memory": entry.handles_model_memory,
                 "handles_group_people": entry.handles_group_people,
                 "linked_memory_read": entry.linked_memory_read,
                 "capabilities": [name for name in ("read", "write", "summary")
                                  if getattr(entry, name) is not None]}
                for entry in self._ordered()]

    def authorize_memory_read(self, request):
        """Only a live host-issued object, never JSON/member IDs, grants access."""
        token = request.get("_memory_read_lease")
        lease = self._read_leases.get(token) if type(token) is object else None
        if lease is None:
            raise TaskError("memory_read_authorization_required", "a live host memory lease is required")
        entry, binding, snapshot, resolver, expires = lease
        if (monotonic() >= expires or not self.active(entry)
                or encode({k: request.get(k) for k in ("context", "purpose", "source_plugin", "schema")}) != binding
                or resolver() != snapshot):
            raise TaskError("memory_read_authorization_changed", "memory authorization changed or expired")
        return deepcopy(snapshot)

    def issue_memory_read(self, entry, request, resolver):
        if not self.active(entry) or request.get("purpose") not in ("recall", "summary"):
            raise TaskError("memory_read_authorization_required", "an active read registration is required")
        snapshot = resolver()
        if snapshot.get("group_id") and not entry.linked_memory_read:
            raise TaskError("linked_memory_provider_upgrade_required", "memory provider must support revocable linked reads")
        token = object()
        binding = encode({k: request.get(k) for k in ("context", "purpose", "source_plugin", "schema")})
        self._read_leases[token] = (entry, binding, snapshot, resolver, monotonic() + 30)
        while len(self._read_leases) > 128:
            del self._read_leases[next(iter(self._read_leases))]
        return {**request, "_memory_read_lease": token}

    async def invoke(self, entry, capability, request):
        if capability not in ("read", "write", "summary") or not self.active(entry):
            raise TaskError("external_memory_provider_unavailable", "memory provider is no longer active")
        callback = getattr(entry, capability)
        if callback is None:
            raise TaskError("external_memory_capability_unavailable", "memory provider lacks this callback")

        async def call():
            if not self.active(entry):
                raise TaskError("external_memory_registration_stale", "memory provider changed before dispatch")
            # Synchronous SDKs must not block AstrBot's event loop. A timed-out
            # write may still finish in its worker, so the host never retries it.
            result = (callback(request) if inspect.iscoroutinefunction(callback)
                      else await asyncio.to_thread(callback, request))
            return await result if inspect.isawaitable(result) else result

        try:
            result = await asyncio.wait_for(call(), timeout=entry.timeout_seconds)
        except asyncio.TimeoutError:
            raise TaskError("external_memory_timeout", "memory provider timed out") from None
        except Exception:
            raise TaskError("external_memory_callback_failed", "memory provider callback failed") from None
        if not self.active(entry):
            raise TaskError("external_memory_registration_stale", "memory provider changed during the call")
        return result

    def bind_linked_scope_resolver(self, resolver, *, checked_resolver=None):
        """Attach the host-owned pull resolver for revocable linked memory scopes."""
        self._linked_scope_resolver = resolver if callable(resolver) else None
        self._linked_scope_checked_resolver = checked_resolver if callable(checked_resolver) else None

    @property
    def last_linked_scope_denial_reason(self) -> str:
        """Non-sensitive reason code for the most recent linked-scope denial (empty on success)."""
        return self._last_linked_scope_denial_reason

    def _authorize_linked_scope_caller(
        self,
        caller_provider_id: str,
        registration_id: str,
    ) -> tuple[MemoryProviderRegistration | None, str]:
        """Fail-closed caller authentication: registered active provider + registration token + linked-memory permission."""
        if not isinstance(caller_provider_id, str) or not caller_provider_id.strip():
            return None, "unregistered_provider"
        pid = caller_provider_id.strip()
        if pid != caller_provider_id:
            return None, "unregistered_provider"
        entry = self._entries.get(pid)
        if entry is None:
            return None, "unregistered_provider"
        if not isinstance(registration_id, str) or not registration_id:
            return None, "caller_credential_required"
        if not hmac.compare_digest(entry.registration_id, registration_id):
            return None, "caller_credential_mismatch"
        if not self.active(entry):
            return None, "provider_inactive"
        if not entry.linked_memory_read or (entry.read is None and not entry.handles_model_memory):
            return None, "provider_permission_denied"
        return entry, ""

    @staticmethod
    def _callable_accepts_kwarg(fn, name: str) -> bool:
        try:
            sig = inspect.signature(fn)
        except (TypeError, ValueError):
            return False
        for param in sig.parameters.values():
            if param.kind is inspect.Parameter.VAR_KEYWORD:
                return True
            if param.name == name and param.kind in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            ):
                return True
        return False

    def _resolve_linked_scope_checked(
        self,
        session_id: str,
        *,
        purpose: str,
        account_id: str = "",
        role_id: str = "",
    ) -> tuple[dict | None, str]:
        checked_resolver = self._linked_scope_checked_resolver
        resolver = self._linked_scope_resolver
        if not callable(checked_resolver) and not callable(resolver):
            return None, "resolver_unavailable"
        try:
            if callable(checked_resolver):
                kwargs = {"purpose": purpose}
                if self._callable_accepts_kwarg(checked_resolver, "account_id"):
                    kwargs["account_id"] = account_id
                if self._callable_accepts_kwarg(checked_resolver, "role_id"):
                    kwargs["role_id"] = role_id
                snapshot, reason = checked_resolver(session_id, **kwargs)
                return (snapshot if isinstance(snapshot, dict) else None), str(reason or "")
            kwargs = {"purpose": purpose}
            if self._callable_accepts_kwarg(resolver, "account_id"):
                kwargs["account_id"] = account_id
            if self._callable_accepts_kwarg(resolver, "role_id"):
                kwargs["role_id"] = role_id
            snapshot = resolver(session_id, **kwargs)
        except Exception:
            return None, "resolver_error"
        if not isinstance(snapshot, dict) or not snapshot.get("group_id"):
            return None, "link_revoked"
        return snapshot, ""

    @staticmethod
    def _build_public_scope_doc(snapshot: dict, *, lease_id: str, expires_at: float) -> dict:
        revision = snapshot.get("revision", 0)
        scope_doc = {
            "schema": str(snapshot.get("schema") or "companion.linked-memory-read.v1"),
            "revision": revision,
            "acl_revision": snapshot.get("acl_revision", revision),
            "group_id": snapshot["group_id"],
            "persona_id": str(snapshot.get("persona_id") or ""),
            "reader_user_id": str(snapshot.get("reader_user_id") or ""),
            "members": deepcopy(list(snapshot.get("members") or ())),
            "lease_id": lease_id,
            "expires_at": expires_at,
        }
        for key in ("session_id", "account_id", "bot_id", "owner_bot_id", "role_id"):
            val = str(snapshot.get(key) or "").strip()
            if val:
                scope_doc[key] = val
        return scope_doc

    def _acquire_linked_memory_scope_checked(
        self,
        session_id: str,
        *,
        purpose: str = "recall",
        caller_provider_id: str = "",
        registration_id: str = "",
        account_id: str = "",
        role_id: str = "",
    ) -> tuple[dict | None, str]:
        if self._closed or not self.host_active() or memory_provider_registry(self.context) is not self:
            return None, "host_stopped"
        entry, caller_reason = self._authorize_linked_scope_caller(caller_provider_id, registration_id)
        if entry is None:
            return None, caller_reason
        if not isinstance(session_id, str) or not session_id.strip() or len(session_id) > 256:
            return None, "invalid_request"
        if purpose not in ("recall", "summary"):
            return None, "invalid_request"
        if not isinstance(account_id, str) or not isinstance(role_id, str):
            return None, "invalid_request"
        sid = session_id.strip()
        req_account = account_id.strip()
        req_role = role_id.strip()
        if len(req_account) > 160 or len(req_role) > 160:
            return None, "invalid_request"
        snapshot, resolve_reason = self._resolve_linked_scope_checked(
            sid, purpose=purpose, account_id=req_account, role_id=req_role,
        )
        if not isinstance(snapshot, dict) or not snapshot.get("group_id"):
            return None, resolve_reason or "link_revoked"
        confirmed_sid = str(snapshot.get("session_id") or sid).strip()
        confirmed_account_id = str(snapshot.get("account_id") or "").strip()
        confirmed_bot_id = str(snapshot.get("bot_id") or "").strip()
        confirmed_owner_bot_id = str(snapshot.get("owner_bot_id") or confirmed_account_id).strip()
        confirmed_role_id = str(snapshot.get("role_id") or "").strip()
        if not confirmed_sid or not confirmed_account_id or not confirmed_bot_id or not confirmed_role_id:
            return None, "host_session_unverified"
        if confirmed_sid != sid:
            return None, "session_unconfirmed"
        if req_account and req_account not in (confirmed_account_id, confirmed_owner_bot_id):
            return None, "account_instance_mismatch"
        if req_role and req_role != confirmed_role_id:
            return None, "role_mismatch"

        ttl_seconds = 30.0
        now_mono = monotonic()
        lease_id = uuid4().hex
        expires_at = round(time.time() + ttl_seconds, 3)
        revision = snapshot.get("revision", 0)
        raw_role_rev = snapshot.get("role_binding_revision")
        role_binding_revision = raw_role_rev if type(raw_role_rev) is int else None
        raw_conn_gen = snapshot.get("connection_generation")
        connection_generation = raw_conn_gen if type(raw_conn_gen) is int else None
        scope_key = str(snapshot.get("scope_key") or "").strip()
        conversation_id = str(snapshot.get("conversation_id") or "").strip()
        persona_id = str(snapshot.get("persona_id") or "")
        raw_default_persona = snapshot.get("default_persona_id")
        default_persona_id = (
            raw_default_persona.strip()
            if isinstance(raw_default_persona, str) and raw_default_persona.strip()
            else None
        )
        target_account_id = str(snapshot.get("reader_user_id") or "")
        scope_doc = self._build_public_scope_doc(snapshot, lease_id=lease_id, expires_at=expires_at)
        self._linked_scope_leases[lease_id] = _LinkedScopeLease(
            lease_id=lease_id,
            caller_provider_id=entry.provider_id,
            registration_id=entry.registration_id,
            entry=entry,
            session_id=confirmed_sid,
            purpose=purpose,
            target_account_id=target_account_id,
            account_id=confirmed_account_id,
            bot_id=confirmed_bot_id,
            owner_bot_id=confirmed_owner_bot_id,
            connection_generation=connection_generation,
            scope_key=scope_key,
            conversation_id=conversation_id,
            linked_group_id=str(snapshot["group_id"]),
            link_revision=int(revision) if type(revision) is int else 0,
            role_id=confirmed_role_id,
            role_binding_revision=role_binding_revision,
            persona_id=persona_id,
            default_persona_id=default_persona_id,
            snapshot=deepcopy(snapshot),
            mono_expires=now_mono + ttl_seconds,
            expires_at=expires_at,
        )
        # Prune expired or overflow leases cleanly.
        for old_id in list(self._linked_scope_leases):
            if self._linked_scope_leases[old_id].mono_expires <= now_mono:
                self._linked_scope_leases.pop(old_id, None)
        while len(self._linked_scope_leases) > 256:
            self._linked_scope_leases.pop(next(iter(self._linked_scope_leases)), None)
        return scope_doc, ""

    def acquire_linked_memory_scope(
        self,
        session_id: str,
        *,
        purpose: str = "recall",
        caller_provider_id: str = "",
        registration_id: str = "",
        account_id: str = "",
        role_id: str = "",
    ):
        """Issue a short-lived (<=30s), revocable pure-dict linked memory scope lease.

        Fail-closed: caller MUST identify an active registered external memory
        provider holding ``linked_memory_read=True`` along with its opaque
        ``registration_id`` issued by ``register()``. Read permissions are
        strictly scoped to the host-verified session, live account instance,
        and current role.
        """
        scope_doc, reason = self._acquire_linked_memory_scope_checked(
            session_id,
            purpose=purpose,
            caller_provider_id=caller_provider_id,
            registration_id=registration_id,
            account_id=account_id,
            role_id=role_id,
        )
        self._last_linked_scope_denial_reason = reason
        return scope_doc

    def _validate_linked_memory_scope_checked(
        self,
        lease_id: str,
        *,
        caller_provider_id: str = "",
        registration_id: str = "",
        session_id: str = "",
        account_id: str = "",
        role_id: str = "",
    ) -> tuple[dict | None, str]:
        if self._closed or not self.host_active() or memory_provider_registry(self.context) is not self:
            return None, "host_stopped"
        if not isinstance(lease_id, str) or not lease_id:
            return None, "invalid_request"
        if (
            not isinstance(session_id, str)
            or not isinstance(account_id, str)
            or not isinstance(role_id, str)
        ):
            return None, "invalid_request"
        req_sid = session_id.strip()
        req_account = account_id.strip()
        req_role = role_id.strip()
        if len(req_sid) > 256 or len(req_account) > 160 or len(req_role) > 160:
            return None, "invalid_request"
        entry, caller_reason = self._authorize_linked_scope_caller(caller_provider_id, registration_id)
        if entry is None:
            existing = self._linked_scope_leases.get(lease_id)
            if (
                existing is not None
                and isinstance(caller_provider_id, str)
                and existing.caller_provider_id == caller_provider_id
                and (not self.active(existing.entry) or not existing.entry.linked_memory_read)
            ):
                self._linked_scope_leases.pop(lease_id, None)
            return None, caller_reason
        record = self._linked_scope_leases.get(lease_id)
        if record is None:
            return None, "lease_not_found"
        # Prevent cross-plugin lease replay/hijacking without letting a foreign caller revoke the owner's lease.
        if (
            record.caller_provider_id != entry.provider_id
            or not hmac.compare_digest(record.registration_id, entry.registration_id)
            or record.entry is not entry
        ):
            if record.caller_provider_id == entry.provider_id and not self.active(record.entry):
                self._linked_scope_leases.pop(lease_id, None)
                return None, "provider_revoked"
            return None, "caller_mismatch"
        # Prevent cross-session / cross-account / cross-role lease replay by even the owning provider.
        if req_sid and req_sid != record.session_id:
            return None, "session_mismatch"
        if req_account and req_account not in (record.account_id, record.owner_bot_id):
            return None, "account_instance_mismatch"
        if req_role and req_role != record.role_id:
            return None, "role_mismatch"
        if monotonic() >= record.mono_expires:
            self._linked_scope_leases.pop(lease_id, None)
            return None, "lease_expired"
        if not self.active(record.entry) or not record.entry.linked_memory_read:
            self._linked_scope_leases.pop(lease_id, None)
            return None, "provider_permission_denied"
        current, resolve_reason = self._resolve_linked_scope_checked(
            record.session_id,
            purpose=record.purpose,
            account_id=record.account_id,
        )
        if not isinstance(current, dict) or not current.get("group_id"):
            self._linked_scope_leases.pop(lease_id, None)
            return None, resolve_reason or "link_revoked"
        current_persona = str(current.get("persona_id") or "")
        current_role = str(current.get("role_id") or "")
        raw_current_role_rev = current.get("role_binding_revision")
        current_role_rev = raw_current_role_rev if type(raw_current_role_rev) is int else None
        raw_current_default = current.get("default_persona_id")
        current_default_persona = (
            raw_current_default.strip()
            if isinstance(raw_current_default, str) and raw_current_default.strip()
            else None
        )
        if (
            current_persona != record.persona_id
            or current_role != record.role_id
            or (record.role_binding_revision is not None and current_role_rev != record.role_binding_revision)
            or (
                record.persona_id.startswith("[%default:")
                and record.default_persona_id is not None
                and current_default_persona != record.default_persona_id
            )
        ):
            self._linked_scope_leases.pop(lease_id, None)
            return None, "persona_switched"
        current_sid = str(current.get("session_id") or record.session_id).strip()
        current_scope_key = str(current.get("scope_key") or "").strip()
        current_conv_id = str(current.get("conversation_id") or "").strip()
        if (
            current_sid != record.session_id
            or (record.scope_key and current_scope_key != record.scope_key)
            or (record.conversation_id and current_conv_id != record.conversation_id)
        ):
            self._linked_scope_leases.pop(lease_id, None)
            return None, "session_mismatch"
        current_account_id = str(current.get("account_id") or "").strip()
        current_bot_id = str(current.get("bot_id") or "").strip()
        current_owner_bot_id = str(current.get("owner_bot_id") or current_account_id).strip()
        raw_current_conn_gen = current.get("connection_generation")
        current_conn_gen = raw_current_conn_gen if type(raw_current_conn_gen) is int else None
        if (
            current_account_id != record.account_id
            or current_bot_id != record.bot_id
            or current_owner_bot_id != record.owner_bot_id
            or (
                record.connection_generation is not None
                and current_conn_gen != record.connection_generation
            )
        ):
            self._linked_scope_leases.pop(lease_id, None)
            return None, "account_instance_changed"
        if (
            str(current.get("group_id") or "") != record.linked_group_id
            or str(current.get("reader_user_id") or "") != record.target_account_id
            or (type(current.get("revision", 0)) is int and int(current.get("revision", 0)) != record.link_revision)
            or current != record.snapshot
        ):
            self._linked_scope_leases.pop(lease_id, None)
            return None, "scope_changed"
        return self._build_public_scope_doc(current, lease_id=lease_id, expires_at=record.expires_at), ""

    def validate_linked_memory_scope(
        self,
        lease_id: str,
        *,
        caller_provider_id: str = "",
        registration_id: str = "",
        session_id: str = "",
        account_id: str = "",
        role_id: str = "",
    ):
        """Re-verify an active linked memory lease against live caller & host authorization."""
        scope_doc, reason = self._validate_linked_memory_scope_checked(
            lease_id,
            caller_provider_id=caller_provider_id,
            registration_id=registration_id,
            session_id=session_id,
            account_id=account_id,
            role_id=role_id,
        )
        self._last_linked_scope_denial_reason = reason
        return scope_doc

    def close(self):
        self._closed = True
        self._entries.clear()
        self._read_leases.clear()
        self._linked_scope_leases.clear()
        self._linked_scope_resolver = None
        self._linked_scope_checked_resolver = None
        self._last_linked_scope_denial_reason = ""
        if memory_provider_registry(self.context) is self:
            delattr(self.context, REGISTRY_ATTRIBUTE)


def shared_memory_provider_registry(context, *, host_active=lambda: True, owner=None, claim=True):
    """Return the one live registry for this host context, creating it if needed.

    The public facade is constructed more than once on the same AstrBot context
    (the plugin's ``extension_api``, the native-extension service and the
    manifest route). Each construction used to install a fresh registry, so a
    third-party registration made through the public facade failed with
    "memory provider registry is closed" as soon as one of the other facades
    existed. Sharing the live registry keeps those facades interchangeable.

    ``owner`` is the controller that owns the registry. A registry from another
    owner is a previous host lifetime: after a reload the new controller must
    not reuse it, or the old instance's shutdown would close the new one.

    ``claim`` controls whether an active non-owning controller may displace an
    already-installed live registry owned by another active controller. Active
    host startup passes ``claim=True``; lazy or secondary facades pass
    ``claim=False`` so an older controller that is still draining during a hot
    reload receives an uninstalled registry instead of replacing the newer
    host's active providers.
    """
    try:
        active = bool(host_active())
    except Exception:
        active = False
    if not active:
        return ExternalMemoryProviderRegistry(context, host_active=host_active, owner=owner, install=False)
    existing = memory_provider_registry(context)
    existing_live = (isinstance(existing, ExternalMemoryProviderRegistry)
                     and not existing.closed and existing.host_active())
    if existing_live:
        if owner is None or existing.owner is owner:
            return existing
        if not claim:
            return ExternalMemoryProviderRegistry(context, host_active=host_active, owner=owner, install=False)
    return ExternalMemoryProviderRegistry(context, host_active=host_active, owner=owner)


__all__ = ["ExternalMemoryProviderRegistry", "MemoryProviderRegistration",
           "PROVIDER_API_VERSION", "memory_context_document", "memory_provider_registry",
           "shared_memory_provider_registry"]
