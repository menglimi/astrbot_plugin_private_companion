"""The Zone operations themselves: scan, like, comment and publish.

Every public action follows the same order, because each step exists to prevent a
different failure: configuration and cooldown are checked *before* anything is
spent, the post handle must come from this very conversation, the local operation
is reserved before the request so a repeat cannot fire twice, and a timed-out POST
is recorded as unknown instead of being retried.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import inspect
import json
import time

from companion_v2.capabilities.models import CapabilityDesiredState
from companion_v2.capabilities.repositories import CapabilityRepository
from companion_v2.configuration.models import ConfigurationError
from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import OperationRef, ScopeKind, VersionRef
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.qzone import feed as feed_reader
from companion_v2.qzone import protocol as P
from companion_v2.qzone.comments import DEFAULT_LEAK_PATTERNS
from companion_v2.sources.privacy import public_text_guard
from companion_v2.qzone.media import DEFAULT_MEDIA_BUDGET_SECONDS, DEFAULT_MEDIA_CONCURRENCY
from companion_v2.qzone.capability import (COMMENT_ACTION, EXTENSION, LIKE_ACTION, MAX_REFERENCES_PER_SCOPE,
    PUBLISH_ACTION, PUBLISH_CONVERSATION_CHANGED, READ_ACTION, REFERENCE_TTL_MINUTES,
    has_publish_consent_in_other_conversation, package_descriptor)
from companion_v2.qzone.policy import (LOCAL_TIMEZONE, QzoneRuntimeStore, action_reason, active_hours_pause_reason, block_reason,
    clear_failure, life_publish_daily_limit_reached, life_publish_pause_reason, local_day, note_action,
    note_failure, note_publish, publish_reason, topic_reason)
from companion_v2.qzone.provisioning import INVOKE_CAPABILITY
from companion_v2.qzone.references import COMMENT, LIKE, QzoneReferenceStore
from companion_v2.qzone.images import image_batch
from companion_v2.qzone.agenda_link import (APPLIED, DISMISSED, MAX_PENDING, SuggestionStore)
from companion_v2.qzone.topics import (AgendaProposal, QzoneScene, QzoneTopic, normalize_scene,
    normalize_topic, topic_spec, validate_confidence)
from companion_v2.role_work.life import rest_gate
from companion_v2.storage.models import OperationState
from companion_v2.storage.repositories import OperationRepository


OWNER = "qzone.actions"
VERIFY_DELAYS = (0.0, 0.45, 1.2)
PUBLISH_VERIFY_DELAYS = (0.0, 0.8, 1.8)
READ_TIMEOUT = 20.0
WRITE_TIMEOUT = 30.0
MAX_SCAN = 30
MAX_SOURCE_REFS = 32
MAX_SOURCE_REF_CHARS = 256
MAX_AGENDA_ID_CHARS = 160
MAX_AGENDA_INTENT_CHARS = 1000


def owner_key(context):
    """One Zone account per role; a window never owns its own public identity."""
    return "qzone-role:" + digest([context.scope.installation_id, context.role_binding.role.subject_id,
                                   context.scope.bot_id or ""])


def _accepts_kwarg(func, name: str) -> bool:
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False
    if name in params:
        return True
    return any(param.kind is inspect.Parameter.VAR_KEYWORD for param in params.values())


def _private_nicknames_for_role(runtime, context) -> tuple[str, ...]:
    """Collect private-only nicknames for this role so public QZone text never leaks them."""
    if runtime is None or not callable(getattr(runtime, "read_all", None)):
        return ()
    scope = getattr(context, "scope", None)
    role_id = str(getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", "") or "")
    inst_id = str(getattr(scope, "installation_id", "") or "")
    bot_id = str(getattr(scope, "bot_id", "") or "")
    terms: list[str] = []
    seen: set[str] = set()

    def _add(value):
        cleaned = " ".join(str(value or "").split()).strip()
        if len(cleaned) < 2:
            return
        key = cleaned.casefold()
        if key not in seen:
            seen.add(key)
            terms.append(cleaned)

    try:
        rows = runtime.read_all(
            "SELECT document_json FROM memory_views WHERE kind = 'person.acquaintance.v1' AND state = 'active'",
            (),
        )
    except Exception:
        rows = ()
    for row in rows or ():
        try:
            doc = json.loads(row["document_json"])
        except (TypeError, ValueError, KeyError):
            continue
        if not isinstance(doc, dict):
            continue
        route = doc.get("route") if isinstance(doc.get("route"), dict) else {}
        if inst_id and route.get("installation_id") and route.get("installation_id") != inst_id:
            continue
        if role_id and route.get("role_id") and route.get("role_id") != role_id:
            continue
        if bot_id and route.get("bot_id") and route.get("bot_id") != bot_id:
            continue
        legacy = doc.get("legacy_private_contact")
        if isinstance(legacy, dict):
            _add(legacy.get("nickname"))
        contexts = doc.get("contexts")
        if isinstance(contexts, dict) and contexts.get("private"):
            _add(doc.get("admin_nickname"))

    try:
        rel_rows = runtime.read_all(
            "SELECT document_json FROM memory_views WHERE kind = 'relationship.profile.v1' AND state = 'active'",
            (),
        )
    except Exception:
        rel_rows = ()
    for row in rel_rows or ():
        try:
            doc = json.loads(row["document_json"])
        except (TypeError, ValueError, KeyError):
            continue
        if not isinstance(doc, dict):
            continue
        fields = doc.get("fields") if isinstance(doc.get("fields"), dict) else doc
        if isinstance(fields, dict):
            for key in ("user_nickname", "intimate_name", "pet_name", "address_name", "user_call_name"):
                _add(fields.get(key))
    return tuple(terms)


def _compact(text):
    return "".join(str(text or "").split())


def _observed_receipt(context, action, reference):
    """Stable receipt for an already verified remote state (no new request)."""
    operation_id = "qzone:observed:" + digest([context.key, action, reference])
    return operation_id, operation_id


def _source_refs(value):
    """Normalize source handles without inspecting or classifying their text."""
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)) or len(value) > MAX_SOURCE_REFS:
        raise TaskError("qzone_request_invalid", "来源引用必须是有限的字符串列表")
    refs = tuple(item.strip() if isinstance(item, str) else "" for item in value)
    if any(not item or len(item) > MAX_SOURCE_REF_CHARS for item in refs):
        raise TaskError("qzone_request_invalid", "来源引用的格式或长度无效")
    return refs


def _agenda_proposal(value, *, topic, scene, source_refs):
    """Validate a pending agenda suggestion; no agenda repository is touched."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise TaskError("qzone_request_invalid", "日程提案必须是对象")
    try:
        agenda_id = value.get("agenda_id", value.get("agenda_ref"))
        revision = value.get("expected_revision")
        intent = value.get("intent")
        refs = _source_refs(value.get("source_refs", source_refs))
        status = value.get("status", "pending_confirmation")
        if (type(agenda_id) is not str or not agenda_id.strip() or len(agenda_id.strip()) > MAX_AGENDA_ID_CHARS
                or isinstance(revision, bool) or not isinstance(revision, int) or revision < 0
                or type(intent) is not str or not intent.strip() or len(intent.strip()) > MAX_AGENDA_INTENT_CHARS
                or status != "pending_confirmation"):
            raise ValueError
        return AgendaProposal(agenda_id.strip(), revision, intent.strip(), refs, status)
    except (TypeError, ValueError):
        raise TaskError("qzone_request_invalid", "日程提案需要有效的标识、版本、意图和待确认状态") from None


class QzoneService:
    """Configured, throttled and receipted access to one role's Zone."""

    def __init__(self, runtime, settings, transport, *, now=None, references=None,
                 verify_delays=VERIFY_DELAYS, publish_verify_delays=PUBLISH_VERIFY_DELAYS,
                 vision_callback=None, media_budget_seconds=DEFAULT_MEDIA_BUDGET_SECONDS,
                 media_max_concurrency=DEFAULT_MEDIA_CONCURRENCY):
        self.runtime = runtime
        self.settings = settings
        self.transport = transport
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.references = references or QzoneReferenceStore(ttl_minutes=REFERENCE_TTL_MINUTES,
                                                            capacity=MAX_REFERENCES_PER_SCOPE)
        self.store = QzoneRuntimeStore(runtime)
        # Keep only the latest batch of short-lived references per role. Friend
        # posts never enter the publish materials or the persistent role state.
        self._auto_feeds = {}
        self.operations = OperationRepository(runtime)
        self.capabilities = CapabilityRepository(runtime)
        # Pending agenda suggestions: recorded here, written back by the agenda domain.
        self.suggestions = SuggestionStore(runtime)
        self.package = package_descriptor()
        self.verify_delays = tuple(verify_delays)
        self.publish_verify_delays = tuple(publish_verify_delays)
        self.vision_callback = vision_callback
        self.media_budget_seconds = float(media_budget_seconds)
        self.media_max_concurrency = max(1, int(media_max_concurrency))

    # ---- shared gates -------------------------------------------------

    def configuration(self, context, at):
        return self.settings.read(context, at)

    def start_consumer(self):
        starter = getattr(self.settings, "start", None)
        return starter() if callable(starter) else None

    def adopt_configuration(self, context, at) -> bool:
        adopter = getattr(self.settings, "adopt", None)
        if not callable(adopter):
            return False
        try:
            return bool(adopter(context, at))
        except Exception:
            return False

    def state(self, context):
        return self.store.read(owner_key(context))

    def last_credential_state(self):
        """The transport's latest page-facing credential conclusion, read now.

        The host transport owns the session and re-binds this conclusion on every
        acquisition, so a copy taken when a route was built goes stale the moment
        that same request refreshes the session. Reading it here -- and never
        probing the network -- keeps the page row honest without turning
        ``/status`` into a blocking credential lookup. A transport that cannot
        report a conclusion contributes an empty row rather than a made-up state.
        """
        state = getattr(self.transport, "last_credential_state", None)
        return dict(state or {})

    def agenda_suggestions(self, context, *, limit=MAX_PENDING):
        """Pending suggestions this role is still waiting on an answer for."""
        return self.suggestions.pending(owner_key(context), limit=limit)

    def all_agenda_suggestions(self, context, *, limit=20):
        return self.suggestions.list(owner_key(context), limit=limit)

    def _drop_suggestion(self, context, operation, proposal, *, reason="publish_failed"):
        """Cleanup on a known failure; a failure here must not mask the original error."""
        try:
            owner = owner_key(context)
            suggestion_id = SuggestionStore.suggestion_id(owner, operation.operation_id, proposal.agenda_id)
            self.suggestions.resolve(owner, suggestion_id, state=DISMISSED, at=self.now(),
                                     result_refs=(reason,))
        except (TaskError, ValueError):
            pass

    async def resolve_agenda_suggestion(self, context, *, suggestion_id, state, operation_key,
                                        calendar_operation_id="", result_refs=()):
        """Close one suggestion: either a calendar receipt proves the write-back, or it is dropped.

        The agenda change itself is not performed here -- that belongs to the
        calendar domain, which owns the evidence checks for its own records. This
        call only records which operation closed the question, with the same
        reserve/transition discipline every other Zone action uses.
        """
        at = self.now()
        normalized = str(state or "").strip()
        if normalized not in (APPLIED, DISMISSED):
            raise TaskError("qzone_suggestion_state_invalid", "建议只能标记为已写回或已忽略")
        refs = _source_refs(result_refs)
        operation, replayed = self._reserve(context, action="qzone.agenda.suggestion",
                                            operation_key=operation_key,
                                            parameters={"suggestion_id": str(suggestion_id),
                                                        "state": normalized,
                                                        "calendar_operation_id": str(calendar_operation_id or ""),
                                                        "result_refs": list(refs)}, at=at)
        if replayed:
            _code, receipt = self._suggestion_receipt(context, operation.operation_id)
            if receipt is None:
                raise TaskError("qzone_operation_unresolved",
                                "上一次同类操作结果未知；请确认后再用新的操作重试")
            return {"status": "replayed", "suggestion": receipt.summary()}
        closed = self.suggestions.resolve(owner_key(context), str(suggestion_id), state=normalized,
                                         calendar_operation_id=str(calendar_operation_id or ""),
                                         result_refs=refs, at=at)
        if closed.state != normalized:
            # Already closed the other way: a dismissal cannot be turned into an
            # applied write-back (or back again) under a fresh operation key.
            raise TaskError("qzone_suggestion_state_invalid",
                            "这条日程建议已经处理过了（已写回或已忽略），不能再次改判")
        self._remember_suggestion_receipt(context, operation.operation_id, closed, at=at)
        self._complete(operation, at)
        return {"status": "applied" if normalized == APPLIED else "dismissed",
                "suggestion": closed.summary()}

    def _suggestion_receipt(self, context, operation_id):
        row = self.runtime.read_one("""SELECT document_json FROM memory_views
            WHERE view_id = ? AND kind = 'qzone.agenda_resolution.v1'""",
            ("qzone-agenda-resolution:" + digest([operation_id])[:32],))
        if row is None:
            return None, None
        try:
            payload = json.loads(row["document_json"])
        except (TypeError, ValueError):
            return None, None
        suggestion = self.suggestions.read(owner_key(context), str(payload.get("suggestion_id") or ""))
        return payload, suggestion

    def _remember_suggestion_receipt(self, context, operation_id, suggestion, *, at):
        view_id = "qzone-agenda-resolution:" + digest([operation_id])[:32]
        with self.runtime.transaction() as connection:
            row = connection.execute("SELECT revision FROM memory_views WHERE view_id = ?", (view_id,)).fetchone()
            revision = int(row["revision"]) + 1 if row is not None else 1
            connection.execute("""INSERT INTO memory_views VALUES (?, ?, ?, ?, 'active', ?, ?, ?)
                ON CONFLICT(view_id) DO UPDATE SET revision = excluded.revision,
                    document_json = excluded.document_json, updated_at = excluded.updated_at""",
                (view_id, owner_key(context), "qzone.agenda_resolution.v1", revision,
                 json.dumps({"suggestion_id": suggestion.suggestion_id, "state": suggestion.state},
                            ensure_ascii=False, sort_keys=True), encode({"operation_id": operation_id}), stamp(at)))

    def status(self, context, at):
        """What the page and the model need to know, without touching the network."""
        state = self.state(context)
        try:
            settings = self.configuration(context, at)
        except (TaskError, ValueError) as error:
            settings = {}
            settings_error = str(error)
        else:
            settings_error = ""
        gate = state.life_gate
        gate_status = {key: gate.get(key) for key in ("at", "choice", "tier", "reason")} if (
            gate.get("window") == context.key) else {}
        return {"settings": settings, "settings_error": settings_error,
                "life_gate": gate_status,
                "blocked_reason": block_reason(state, at=at), "auth_status": state.last_auth_status,
                # The one source of truth for the page's credential row: read from
                # the transport at call time, so a refresh-and-report response can
                # never carry the conclusion from before that refresh.
                "credential": self.last_credential_state(),
                "publish_day": state.publish_day, "publish_count": state.publish_count,
                "recent_publish_texts": list(state.recent_publish_texts),
                # Open questions this role is waiting on; written back through the
                # agenda domain, never here.
                "agenda_suggestions": [item.summary() for item in self.agenda_suggestions(context)]}

    def _update_state(self, context, transform, *, at):
        return self.store.update(owner_key(context), transform, at=at)

    async def _credential(self, context, at, *, refresh: bool = False):
        account_id = str(getattr(getattr(context, "scope", None), "account_id", "") or "").strip()
        try:
            credential_fn = self.transport.credential
            kwargs = {}
            if refresh and _accepts_kwarg(credential_fn, "refresh"):
                kwargs["refresh"] = True
            if account_id.isdecimal() and _accepts_kwarg(credential_fn, "self_id"):
                kwargs["self_id"] = account_id
            return await credential_fn(**kwargs)
        except TaskError as error:
            recoverable = (
                P.missing_credential_reason(str(error))
                or error.code in ("qzone_credential_missing", "qzone_credential_timeout")
            )
            self._update_state(
                context,
                lambda current: note_failure(
                    current,
                    reason=P.redact_secret_text(str(error), limit=200),
                    source="credential",
                    at=at,
                    recoverable=recoverable,
                ),
                at=at,
            )
            raise

    @staticmethod
    def _credential_identity(credential):
        if credential is None:
            return ()
        return (
            getattr(credential, "uin", 0),
            getattr(credential, "secret", ""),
            getattr(credential, "g_tk", 0),
            getattr(credential, "header", ""),
        )

    def _note_transport_auth_failure(self, context, reason: str) -> None:
        notifier = getattr(self.transport, "note_auth_failure", None)
        if not callable(notifier):
            return
        redacted = P.redact_secret_text(reason, limit=160)
        account_id = str(getattr(getattr(context, "scope", None), "account_id", "") or "").strip()
        try:
            if account_id.isdecimal() and _accepts_kwarg(notifier, "self_id"):
                notifier(redacted, self_id=account_id)
            else:
                notifier(redacted)
        except Exception:
            pass

    def _guard_public_text(self, context, text: str, *, allow_empty: bool = False) -> None:
        """Hard programmatic egress gate blocking internal/private leaks before any QZone POST."""
        blocked_terms = _private_nicknames_for_role(self.runtime, context)
        verdict = public_text_guard(
            text,
            extra_blocked_terms=blocked_terms,
            leak_patterns=DEFAULT_LEAK_PATTERNS,
            allow_empty=allow_empty,
        )
        if verdict.blocked:
            raise TaskError(
                "qzone_privacy_leak_blocked",
                "公开内容包含内部信息、敏感凭据或私聊称呼，已由隐私防火墙拦截发布",
            )

    def _settings_gate(self, context, at):
        settings = self.configuration(context, at)
        if not settings.get("enabled"):
            raise TaskError("qzone_disabled", "QQ 空间能力未开启")
        blocked = block_reason(self.state(context), at=at)
        if blocked:
            raise TaskError("qzone_auth_blocked", blocked)
        return settings

    def _require_capability(self, context, capability):
        """Installation, role switch and this conversation's consent, all at once.

        Loading the plugin proves none of them: an operator installs the extension,
        enables it for the role and consents inside this window, and every action
        re-checks all three so a later revocation takes effect immediately.
        """
        installed = self.capabilities.installation(extension_id=EXTENSION)
        selected = installed.unwrap() if installed.is_success else None
        if selected is None:
            raise TaskError("qzone_not_installed", "QQ 空间拓展尚未安装")
        if (selected.package_id, selected.package_version, selected.artifact_hash) != (
                self.package.package_id, self.package.package_version, self.package.artifact_hash):
            raise TaskError("qzone_package_changed", "已安装的 QQ 空间拓展与当前版本不一致")
        if selected.desired_state is not CapabilityDesiredState.ACTIVE:
            raise TaskError("qzone_not_active", "QQ 空间拓展已暂停")
        require(self.capabilities.require_role_enabled(extension_id=EXTENSION, role=context.role_binding.role,
                                                      bot_id=context.scope.bot_id))
        require(self.capabilities.authorize(extension_id=EXTENSION, capability_id=capability,
                                           subject=context.actor.subject, scope=context.scope))

    def require_publish_authorization(self, context):
        """Check the active window before preparing or submitting a public post."""
        try:
            self._require_capability(context, PUBLISH_ACTION)
        except TaskError as error:
            if (error.code == "capability_consent_missing"
                    and has_publish_consent_in_other_conversation(self.capabilities, context)):
                raise TaskError(
                    PUBLISH_CONVERSATION_CHANGED,
                    "QQ 空间授权属于此私聊的另一个对话，请为当前对话授权",
                ) from error
            raise

    def _success(self, context, at):
        self._update_state(context, clear_failure, at=at)

    def _failure(self, context, at, *, reason, source):
        redacted = P.redact_secret_text(reason, limit=200)
        self._update_state(
            context,
            lambda current: note_failure(current, reason=redacted, source=source, at=at),
            at=at,
        )

    @staticmethod
    def _classify_outcome(outcome):
        """Classify one transport answer without mutating state."""
        if outcome.delivery_unknown:
            return None, "delivery_unknown", ""
        if not outcome.ok or not outcome.text.strip():
            raw_reason = outcome.error or f"QQ 空间返回 HTTP {outcome.status}"
            reason = P.redact_secret_text(raw_reason, limit=200)
            if P.is_auth_failure_status(outcome.status) or P.looks_like_auth_failure(raw_reason):
                return None, "auth", reason
            return None, "error", reason
        payload = feed_reader.decode_payload(outcome.text)
        code = P.response_code(payload)
        if code not in (0, "0"):
            raw_message = str(payload.get("message") or payload.get("msg") or code)
            reason = P.redact_secret_text(raw_message, limit=200)
            if P.is_auth_failure_code(code) or P.looks_like_auth_failure(raw_message, f"code={code}"):
                return payload, "auth", reason
            return payload, "error", reason
        return payload, "ok", ""

    def _answer(self, outcome, context, at, *, source):
        """Turn one transport answer into a payload, or into an explicit refusal."""
        payload, kind, reason = self._classify_outcome(outcome)
        if kind == "delivery_unknown":
            raise TaskError("qzone_delivery_unknown", "QQ 空间的回复没有到达，结果未知；不会自动重发")
        if kind == "auth":
            self._note_transport_auth_failure(context, reason)
            self._failure(context, at, reason=reason, source=source)
            raise TaskError("qzone_auth_blocked", f"{reason}（已暂停，请刷新凭据）")
        if kind == "error":
            raise TaskError("qzone_operation_failed", reason[:200])
        return payload

    async def _try_silent_refresh(self, context, at, current_credential):
        """Request one fresh session snapshot after an explicit auth rejection (401/403/-3000)."""
        credential_fn = getattr(self.transport, "credential", None)
        if not callable(credential_fn):
            return None
        kwargs = {}
        if _accepts_kwarg(credential_fn, "refresh"):
            kwargs["refresh"] = True
        account_id = str(getattr(getattr(context, "scope", None), "account_id", "") or "").strip()
        if account_id.isdecimal() and _accepts_kwarg(credential_fn, "self_id"):
            kwargs["self_id"] = account_id
        try:
            refreshed = await credential_fn(**kwargs)
        except Exception:
            return None
        if refreshed is None or self._credential_identity(refreshed) == self._credential_identity(current_credential):
            return None
        return refreshed

    async def _send_and_answer(self, context, at, credential, request_builder, *,
                               timeout, source, delivery_unknown_message="QQ 空间的回复没有到达，结果未知；不会自动重发",
                               on_unknown=None):
        """Send one signed request; on explicit auth rejection, silently refresh once and retry."""
        outcome = await self.transport.send(request_builder(credential), timeout=timeout)
        if outcome.delivery_unknown:
            if callable(on_unknown):
                on_unknown()
            raise TaskError("qzone_delivery_unknown", delivery_unknown_message)
        payload, kind, reason = self._classify_outcome(outcome)
        if kind == "ok":
            return payload, credential
        if kind == "error":
            raise TaskError("qzone_operation_failed", reason[:200])
        refreshed = await self._try_silent_refresh(context, at, credential)
        if refreshed is not None:
            retry_outcome = await self.transport.send(request_builder(refreshed), timeout=timeout)
            if retry_outcome.delivery_unknown:
                if callable(on_unknown):
                    on_unknown()
                raise TaskError("qzone_delivery_unknown", delivery_unknown_message)
            retry_payload, retry_kind, retry_reason = self._classify_outcome(retry_outcome)
            if retry_kind == "ok":
                return retry_payload, refreshed
            if retry_kind == "error":
                raise TaskError("qzone_operation_failed", retry_reason[:200])
            reason = retry_reason or reason
        self._note_transport_auth_failure(context, reason)
        self._failure(context, at, reason=reason, source=source)
        raise TaskError("qzone_auth_blocked", f"{reason}（已暂停，请刷新凭据）")

    async def _recent_posts(self, credential, *, uin, num, at, context, source):
        payload, active_cred = await self._send_and_answer(
            context, at, credential,
            lambda cred: P.feed_request(cred, uin=uin, num=num),
            timeout=READ_TIMEOUT, source=source,
        )
        return feed_reader.posts_from_msglist(payload, my_uin=active_cred.uin, limit=num)

    def _reserve(self, context, *, action, operation_key, parameters, at):
        key = digest([context.key, action, operation_key])
        operation = OperationRef("qzone:" + key, OWNER, context.scope, VersionRef(key, 1), key)
        receipt = require(self.operations.reserve(operation, parameter_hash=digest(parameters), observed_at=at))
        if receipt.replayed:
            if receipt.state is not OperationState.COMPLETED:
                raise TaskError("qzone_operation_unresolved",
                                "上一次同类操作结果未知；请确认空间里的实际结果，再用新的操作重试")
            return operation, True
        return operation, False

    def _complete(self, operation, at):
        require(self.operations.transition(operation.operation_id, expected_state=OperationState.ACCEPTED,
                                          next_state=OperationState.COMPLETED, observed_at=at))

    def _unknown(self, operation, at):
        require(self.operations.transition(operation.operation_id, expected_state=OperationState.ACCEPTED,
                                          next_state=OperationState.UNKNOWN, observed_at=at))

    # ---- operations ---------------------------------------------------

    def _auto_feed_target(self, contexts, at):
        identities = PersistentIdentityDirectory(self.runtime)
        for context in contexts:
            if context.scope.kind is not ScopeKind.PRIVATE:
                continue
            settings = self.configuration(context, at)
            if not settings.get("enabled") or not settings.get("auto_feed_enabled"):
                continue
            try:
                self._require_capability(context, READ_ACTION)
                require(identities.authorize(context.actor, scope=context.scope,
                                             capability=INVOKE_CAPABILITY, observed_at=at))
            except TaskError:
                continue
            if (block_reason(self.state(context), at=at)
                    or active_hours_pause_reason(settings, at, timezone_name=self.role_timezone(context))
                    or self._rest_pause_reason(context, at)):
                return None
            if self.store.claim_check(owner_key(context), "auto_feed", at=at,
                                      interval_minutes=settings["auto_feed_interval_minutes"]):
                return context
            return None
        return None

    async def browse_friends_if_due(self, contexts, *, at):
        """One authorized private window per owner, independently of publish consent."""
        context = await asyncio.to_thread(self._auto_feed_target, contexts, at)
        if context is None:
            return None
        owner = owner_key(context)
        try:
            feed = await self.scan(context, scope="friends", detail=False)
        except TaskError as error:
            self._auto_feeds[owner] = (context.key, at, (), error.code)
            raise
        tokens = tuple(item["post_ref"] for item in feed["items"])
        self._auto_feeds[owner] = (context.key, at, tokens, "")
        return len(tokens)

    def recent_auto_feed(self, context, at):
        owner = owner_key(context)
        batch = self._auto_feeds.get(owner)
        if not batch or batch[0] != context.key:
            return {}
        _, checked_at, tokens, error = batch
        result = {"at": stamp(checked_at), "count": len(tokens), "error": error}
        try:
            result["items"] = [
                self.references.resolve(token, owner_key=owner, scope_key=context.key, at=at).summary()
                for token in tokens
            ]
        except TaskError:
            # Expired or evicted references require a fresh manual scan.
            pass
        return result

    async def scan(self, context, *, scope="friends", limit=None, detail=False,
                   media_budget_seconds=None, media_max_concurrency=None):
        """Read the Zone: one person's timeline or the friend timeline, bounded."""
        at = self.now()
        self.adopt_configuration(context, at)
        settings = self._settings_gate(context, at)
        self._require_capability(context, READ_ACTION)
        credential = await self._credential(context, at)
        bound = max(1, min(int(limit or settings.get("feed_recent_posts") or 10), MAX_SCAN))
        if scope == "own":
            posts = await self._recent_posts(credential, uin=credential.uin, num=bound, at=at,
                                             context=context, source="feed")
        elif scope == "friends":
            posts = await self._friends(credential, bound, at=at, context=context)
        elif scope == "owner":
            owner_uin = str(settings.get("owner_uin") or "").strip()
            if not owner_uin.isdigit():
                raise TaskError("qzone_owner_missing", "请先在 QQ 空间设置里填写主人的 QQ 号")
            posts = await self._recent_posts(credential, uin=int(owner_uin), num=bound, at=at,
                                             context=context, source="feed")
        else:
            raise TaskError("qzone_scope_invalid", "刷空间只支持自己的动态、好友动态或主人动态")
        references = self.references.issue(posts, owner_key=owner_key(context), scope_key=context.key, at=at)
        self._success(context, at)
        items = [reference.summary() for reference in references]
        if detail and posts:
            items = await self._items_with_comments(
                credential, posts, references, bound, at, context,
                media_budget_seconds=media_budget_seconds,
                media_max_concurrency=media_max_concurrency,
            )
        return {"scope": scope, "count": len(items), "items": items}

    async def _friends(self, credential, limit, *, at, context):
        """The H5 index carries the tickets; the legacy list covers what it misses."""
        posts = ()
        auth_reason = ""
        index = await self.transport.send(P.h5_index_request(credential), timeout=READ_TIMEOUT)
        if not index.ok and P.is_auth_failure_status(index.status):
            refreshed = await self._try_silent_refresh(context, at, credential)
            if refreshed is not None:
                credential = refreshed
                index = await self.transport.send(P.h5_index_request(credential), timeout=READ_TIMEOUT)
            if not index.ok and P.is_auth_failure_status(index.status):
                auth_reason = P.redact_secret_text(index.error or f"QQ 空间返回 HTTP {index.status}", limit=200)
        if index.ok and index.text.strip():
            posts = feed_reader.posts_from_html(index.text, my_uin=credential.uin, limit=limit)
            token = P.qzonetoken_from_index(index.text)
            if token and token != credential.qzonetoken:
                credential = P.QzoneCredential(uin=credential.uin, secret=credential.secret, g_tk=credential.g_tk,
                                               qzonetoken=token, header=credential.header, source=credential.source)
        if len(posts) >= limit:
            return posts
        outcome = await self.transport.send(P.friends_feed_request(credential, page=1, count=max(10, limit)),
                                            timeout=READ_TIMEOUT)
        kind = ""
        reason = ""
        payload = None
        if not outcome.delivery_unknown:
            try:
                payload, kind, reason = self._classify_outcome(outcome)
            except TaskError:
                payload, kind, reason = None, "error", ""
        if kind == "auth":
            refreshed = await self._try_silent_refresh(context, at, credential)
            if refreshed is not None:
                credential = refreshed
                outcome = await self.transport.send(
                    P.friends_feed_request(credential, page=1, count=max(10, limit)),
                    timeout=READ_TIMEOUT,
                )
                if not outcome.delivery_unknown:
                    try:
                        payload, kind, reason = self._classify_outcome(outcome)
                    except TaskError:
                        payload, kind, reason = None, "error", ""
        if kind == "auth" and not posts:
            final_reason = reason or auth_reason or "QQ 空间登录凭据已失效"
            self._note_transport_auth_failure(context, final_reason)
            self._failure(context, at, reason=final_reason, source="feed.friends")
            raise TaskError("qzone_auth_blocked", f"{final_reason}（已暂停，请刷新凭据）")
        if payload is not None and kind == "ok":
            try:
                more = feed_reader.posts_from_legacy_feed(payload, my_uin=credential.uin, limit=limit)
            except TaskError:
                more = ()
            seen = {(post.author_uin, post.post_id) for post in posts}
            posts = (*posts, *(post for post in more if (post.author_uin, post.post_id) not in seen))
        elif auth_reason and not posts:
            self._note_transport_auth_failure(context, auth_reason)
            self._failure(context, at, reason=auth_reason, source="feed.friends")
            raise TaskError("qzone_auth_blocked", f"{auth_reason}（已暂停，请刷新凭据）")
        return posts[:limit]

    async def _items_with_comments(self, credential, posts, references, limit, at, context,
                                   *, media_budget_seconds=None, media_max_concurrency=None):
        """Comments of the scanned posts, read through the detail form of the list call."""
        by_id = {post.post_id: reference for post, reference in zip(posts, references)}
        items = [reference.summary() for reference in references]
        items = await self._describe_media_items(
            items, references,
            budget_seconds=media_budget_seconds,
            max_concurrency=media_max_concurrency,
        )
        targets = [post for post in posts if post.own][:3] or list(posts[:1])
        details = {}
        for post in targets:
            if post.author_uin not in details:
                outcome = await self.transport.send(P.feed_request(credential, uin=int(post.author_uin), num=limit,
                                                                  detail=True), timeout=READ_TIMEOUT)
                details[post.author_uin] = self._answer(outcome, context, at, source="feed.detail")
            payload = details[post.author_uin]
            entry = feed_reader.msglist_entry(payload, post.post_id)
            if entry is None:
                continue
            comments = feed_reader.comments_from_mapping(entry)
            for item in items:
                if item["post_ref"] == by_id[post.post_id].token:
                    item["comments"] = list(comments)
                    if post.liked or await self._read_like(credential, post, at=at, context=context):
                        item["liked"] = True
                        self.references.mark_liked(by_id[post.post_id])
        return items

    async def _describe_media_items(self, items, references, *, budget_seconds=None, max_concurrency=None):
        """Attach bounded descriptions for pictures and clips; never fail the read."""
        if not items:
            return items
        from . import media

        total_budget = (
            self.media_budget_seconds if budget_seconds is None else max(0.0, float(budget_seconds))
        )
        concurrency = max(
            1,
            int(self.media_max_concurrency if max_concurrency is None else max_concurrency),
        )
        deadline = time.monotonic() + total_budget
        semaphore = asyncio.Semaphore(concurrency)

        async def describe_one(index, post):
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                items[index]["media_error"] = "媒体解析超时"
                return
            try:
                described = await asyncio.wait_for(
                    media.describe_post_async(
                        post,
                        vision_callback=self.vision_callback,
                        timeout_budget=remaining,
                        max_concurrency=concurrency,
                        semaphore=semaphore,
                    ),
                    timeout=remaining,
                )
            except asyncio.TimeoutError:
                items[index]["media_error"] = "媒体解析超时"
                return
            except Exception:  # noqa: BLE001 - media is best effort
                items[index]["media_error"] = "媒体解析失败"
                return
            if described.get("images"):
                items[index]["image_texts"] = [
                    item.get("text") or item.get("note") or "" for item in described["images"]]
            if described.get("videos"):
                items[index]["video_texts"] = [{
                    "seconds": item.get("seconds"), "frames": item.get("frames") or [],
                    "audio": item.get("audio") or "", "note": item.get("note") or "",
                } for item in described["videos"]]

        tasks = []
        for index, reference in enumerate(references):
            if index >= len(items):
                break
            post = reference.post
            if not getattr(post, "images", ()) and not getattr(post, "videos", ()):
                continue
            tasks.append(describe_one(index, post))
        if tasks:
            await asyncio.gather(*tasks)
        return items

    async def _read_like(self, credential, post, *, at, context):
        try:
            outcome = await self.transport.send(P.like_list_request(credential, post), timeout=READ_TIMEOUT)
            payload = self._answer(outcome, context, at, source="post.likes")
        except TaskError:
            return False
        return P.like_list_has_self(payload, credential.uin)

    async def like(self, context, *, post_ref, operation_key):
        at = self.now()
        self.adopt_configuration(context, at)
        settings = self._settings_gate(context, at)
        self._require_capability(context, LIKE_ACTION)
        reason = action_reason(self.state(context), settings, kind=LIKE, at=at, day=local_day(at))
        if reason:
            raise TaskError("qzone_action_blocked", reason)
        reference = self.references.resolve(post_ref, owner_key=owner_key(context), scope_key=context.key,
                                            at=at, kind=LIKE)
        if reference.post.liked:
            operation_id, receipt_ref = _observed_receipt(context, LIKE_ACTION, post_ref)
            return {"status": "already", "verified": True, "message": "这条动态此前已经点过赞",
                    "operation_id": operation_id, "receipt_ref": receipt_ref}
        credential = await self._credential(context, at)
        operation, replayed = self._reserve(context, action=LIKE_ACTION, operation_key=operation_key,
                                            parameters={"post_ref": post_ref}, at=at)
        if replayed:
            return {"status": "replayed", "verified": True, "message": "这次点赞此前已经确认完成",
                    "operation_id": operation.operation_id, "receipt_ref": operation.operation_id}
        _payload, credential = await self._send_and_answer(
            context, at, credential,
            lambda cred: P.like_request(cred, reference.post),
            timeout=WRITE_TIMEOUT, source="post.like",
            delivery_unknown_message="点赞请求的结果未知；不会自动重发，请刷新空间确认",
            on_unknown=lambda: self._unknown(operation, at),
        )
        verified = await self._verify_like(credential, reference.post, at=at, context=context)
        self._complete(operation, at)
        self.references.mark_used(reference, LIKE)
        if verified:
            self.references.mark_liked(reference)
        self._update_state(context, lambda current: note_action(current, kind=LIKE, at=at), at=at)
        return {"status": "done" if verified else "accepted", "verified": verified,
                "message": "点赞已确认" if verified else "点赞请求已受理，等待 QQ 空间同步",
                "operation_id": operation.operation_id, "receipt_ref": operation.operation_id}

    async def _verify_like(self, credential, post, *, at, context):
        for delay in self.verify_delays:
            if delay:
                await asyncio.sleep(delay)
            try:
                posts = await self._recent_posts(credential, uin=int(post.author_uin), num=10, at=at,
                                                 context=context, source="post.like.verify")
            except TaskError:
                return False
            for candidate in posts:
                if candidate.post_id == post.post_id or (post.fid and candidate.post_id == post.fid):
                    if candidate.liked:
                        return True
            if await self._read_like(credential, post, at=at, context=context):
                return True
        return False

    async def comment(self, context, *, post_ref, text, operation_key):
        at = self.now()
        self.adopt_configuration(context, at)
        settings = self._settings_gate(context, at)
        self._require_capability(context, COMMENT_ACTION)
        reason = action_reason(self.state(context), settings, kind=COMMENT, at=at, day=local_day(at))
        if reason:
            raise TaskError("qzone_action_blocked", reason)
        body = P.clean_text(text, limit=P.MAX_COMMENT_CHARS, field="回复正文")
        self._guard_public_text(context, body, allow_empty=False)
        reference = self.references.resolve(post_ref, owner_key=owner_key(context), scope_key=context.key,
                                            at=at, kind=COMMENT)
        credential = await self._credential(context, at)
        operation, replayed = self._reserve(context, action=COMMENT_ACTION, operation_key=operation_key,
                                            parameters={"post_ref": post_ref, "text": body}, at=at)
        if replayed:
            return {"status": "replayed", "message": "这次回复此前已经确认完成",
                    "operation_id": operation.operation_id, "receipt_ref": operation.operation_id}
        await self._send_and_answer(
            context, at, credential,
            lambda cred: P.comment_request(cred, reference.post, body),
            timeout=WRITE_TIMEOUT, source="post.comment",
            delivery_unknown_message="回复的结果未知；不会自动重发，请刷新空间确认",
            on_unknown=lambda: self._unknown(operation, at),
        )
        self._complete(operation, at)
        self.references.mark_used(reference, COMMENT)
        self._update_state(context, lambda current: note_action(current, kind=COMMENT, at=at), at=at)
        return {"status": "done", "message": "回复已发布", "post_ref": post_ref,
                "operation_id": operation.operation_id, "receipt_ref": operation.operation_id}

    def role_timezone(self, context, *, rest_settings=None):
        """Resolve the role's configured IANA timezone from life/rest_gate."""
        try:
            rest = rest_settings if rest_settings is not None else rest_gate.read_settings(self.runtime, context)
            if isinstance(rest, dict):
                tz_name = str(rest.get("timezone") or rest.get("sleep_timezone") or "").strip()
            else:
                tz_name = str(
                    getattr(rest, "sleep_timezone", "")
                    or getattr(rest, "timezone", "")
                    or ""
                ).strip()
            return tz_name or rest_gate.DEFAULT_TIMEZONE
        except Exception:  # noqa: BLE001 - unreadable life settings degrade cleanly to default tz
            return rest_gate.DEFAULT_TIMEZONE

    def automatic_life_pause_reason(self, context, settings, at, *, timezone_name=None):
        rest = None
        if timezone_name:
            resolved_tz = timezone_name
        else:
            try:
                rest = rest_gate.read_settings(self.runtime, context)
            except Exception:  # noqa: BLE001
                rest = None
            resolved_tz = self.role_timezone(context, rest_settings=rest)
        pause = life_publish_pause_reason(settings, at, timezone_name=resolved_tz)
        if pause:
            return pause
        if not settings.get("life_publish_respect_sleep", True):
            return ""
        return self._rest_pause_reason(context, at, rest=rest)

    def _rest_pause_reason(self, context, at, *, rest=None):
        if rest_gate.active_sleep_execution(self.runtime, context, now=at)["resting"]:
            return "role_sleeping"
        if rest is None:
            rest = rest_gate.read_settings(self.runtime, context)
        rest_sim = (
            rest.get("enable_rest_reply_simulation", False)
            if isinstance(rest, dict)
            else getattr(rest, "enable_rest_reply_simulation", False)
        )
        if rest_sim and rest_gate.sleep_context(
                self.runtime, context, now=at, settings=rest)["resting"]:
            return "role_sleeping"
        return ""

    def _life_publish_settings(self, context, at, *, timezone_name=None):
        try:
            settings = self.configuration(context, at)
            return settings, self.automatic_life_pause_reason(
                context, settings, at, timezone_name=timezone_name)
        except (ConfigurationError, TaskError):
            return {}, "qzone_settings_unavailable"

    def _save_publish_receipt(self, connection, operation, result, at):
        connection.execute("INSERT INTO runtime_metadata(key,value) VALUES (?,?)",
            ("qzone.publish.receipt:" + operation.operation_id, json.dumps(result, ensure_ascii=False)))
        self._complete(operation, at)

    async def publish(self, context, *, text, topic, scene, confidence, topic_confirmed, operation_key,
                      source_refs=(), agenda_proposal=None, images=(), automatic_life=False,
                      timezone_name=None, event_summary="", album_image_ids=()):
        """Publish only after a source-guided topic decision has been attached.

        Classification is deliberately a contract boundary rather than a local
        text classifier.  Callers may use a model, a page or another trusted
        adapter to choose the closed topic vocabulary; this service only checks
        the decision, configured gates and the resulting public operation.
        """
        at = self.now()
        self.adopt_configuration(context, at)
        settings = self._settings_gate(context, at)
        resolved_tz = timezone_name or await asyncio.to_thread(self.role_timezone, context)
        if automatic_life:
            pause = await asyncio.to_thread(
                self.automatic_life_pause_reason, context, settings, at, timezone_name=resolved_tz)
            if pause:
                return {"status": "skipped", "reason": pause}
        self.require_publish_authorization(context)
        images = image_batch(images)
        body = "" if images and isinstance(text, str) and not text.strip() else P.clean_text(
            text, limit=P.MAX_PUBLISH_CHARS, field="说说正文", allow_newlines=True)
        self._guard_public_text(context, body, allow_empty=bool(images))
        image_hashes = tuple(image.content_hash for image in images if getattr(image, "content_hash", ""))
        media_key = digest([body, list(image_hashes)]) if images else ""
        refs = _source_refs(source_refs)
        recorded_image_ids = tuple(dict.fromkeys(
            str(item).strip()
            for item in (*(album_image_ids or ()), *(getattr(image, "source_id", "") for image in images))
            if str(item or "").strip()
        ))
        try:
            normalized_topic = normalize_topic(topic)
        except ValueError:
            raise TaskError("qzone_topic_invalid", "主题不在可用目录中") from None
        try:
            normalized_scene = normalize_scene(scene)
        except ValueError:
            raise TaskError("qzone_scene_invalid", "发送场景不在可用目录中") from None
        try:
            normalized_confidence = validate_confidence(confidence)
        except ValueError:
            raise TaskError("qzone_topic_confidence_invalid", "主题判断置信度必须是 0 到 1 之间的数字") from None
        if normalized_scene not in topic_spec(normalized_topic).scenes:
            raise TaskError("qzone_scene_invalid", "这个场景不适合所选主题")
        proposal = _agenda_proposal(agenda_proposal, topic=normalized_topic, scene=normalized_scene,
                                    source_refs=refs)
        if proposal is not None and (normalized_topic is not QzoneTopic.HELP_INTERACTION
                                     or normalized_scene is not QzoneScene.AGENDA):
            raise TaskError("qzone_request_invalid", "日程提案只能随日程场景的求助互动提交")
        state = self.state(context)
        day = local_day(at, timezone_name=resolved_tz)
        if automatic_life and life_publish_daily_limit_reached(state, settings, day=day):
            return {"status": "skipped", "reason": "daily_limit"}
        code, message = topic_reason(state, settings, topic=normalized_topic,
                                     scene=normalized_scene, confidence=normalized_confidence,
                                     topic_confirmed=topic_confirmed, at=at, day=day)
        if code:
            raise TaskError(code, message)
        reason = publish_reason(state, settings, text=body, media_key=media_key, at=at, day=day,
                                topic=normalized_topic, scene=normalized_scene,
                                confidence=normalized_confidence, topic_confirmed=topic_confirmed,
                                image_hashes=image_hashes, reject_duplicate_images=bool(automatic_life))
        if reason:
            raise TaskError("qzone_action_blocked", reason)
        credential = await self._credential(context, at)
        if automatic_life and images:
            _, pause = await asyncio.to_thread(
                self._life_publish_settings, context, self.now(), timezone_name=resolved_tz)
            if pause:
                return {"status": "skipped", "reason": pause}
        parameters = {"text": body, "topic": normalized_topic.value, "scene": normalized_scene.value,
                      "confidence": normalized_confidence, "topic_confirmed": topic_confirmed,
                      "source_refs": list(refs),
                      "agenda_proposal": proposal.document() if proposal else None}
        if images:
            parameters["image_hashes"] = [image.content_hash for image in images]
        operation, replayed = self._reserve(context, action=PUBLISH_ACTION, operation_key=operation_key,
                                            parameters=parameters, at=at)
        if replayed is False and proposal is not None:
            # Recorded before the request, once per original operation: a replay or
            # a crash cannot create a second pending suggestion, and a post whose
            # result is unknown still leaves the question visible to its owner.
            self.suggestions.record(owner_key=owner_key(context), operation_id=operation.operation_id,
                                    agenda_id=proposal.agenda_id, expected_revision=proposal.expected_revision,
                                    intent=proposal.intent, source_refs=proposal.source_refs,
                                    topic=normalized_topic.value, scene=normalized_scene.value, at=at)
        if replayed:
            saved = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key=?",
                                          ("qzone.publish.receipt:" + operation.operation_id,))
            if saved:
                result = json.loads(saved["value"])
                if result.get("verified"):
                    result.update(status="replayed", message="这条说说此前已经确认发布")
                return result
            result = {"status": "replayed", "verified": True, "message": "这条说说此前已经确认发布",
                      "operation_id": operation.operation_id, "receipt_ref": operation.operation_id,
                      "topic": normalized_topic.value, "scene": normalized_scene.value,
                      "confidence": normalized_confidence, "topic_confirmed": topic_confirmed,
                      "source_refs": list(refs)}
            if proposal:
                result["agenda_proposal"] = proposal.document()
            return result
        uploaded = []
        if images:
            try:
                token = credential.qzonetoken or await self.transport.qzonetoken(credential)
                for image in images:
                    payload, credential = await self._send_and_answer(
                        context, at, credential,
                        lambda cred, img=image, tok=token: P.upload_image_request(
                            cred, img, qzonetoken=(cred.qzonetoken or tok),
                        ),
                        timeout=WRITE_TIMEOUT, source="image.upload",
                    )
                    uploaded.append(P.uploaded_image(payload))
            except BaseException:
                # The reservation covers the whole upload+publish operation.
                # Even an interrupted upload must never be replayed implicitly.
                self._unknown(operation, at)
                if proposal is not None:
                    self._drop_suggestion(context, operation, proposal)
                raise
        if automatic_life:
            # Credential lookup and image upload can cross a cutoff or local midnight.
            at = self.now()
            day = local_day(at, timezone_name=resolved_tz)
            settings, pause = await asyncio.to_thread(
                self._life_publish_settings, context, at, timezone_name=resolved_tz)
            if not pause:
                state = self.state(context)
                if life_publish_daily_limit_reached(state, settings, day=day):
                    pause = "daily_limit"
                elif publish_reason(state, settings, text=body, media_key=media_key, at=at, day=day,
                                    topic=normalized_topic, scene=normalized_scene,
                                    confidence=normalized_confidence, topic_confirmed=topic_confirmed,
                                    image_hashes=image_hashes, reject_duplicate_images=True):
                    pause = "qzone_action_blocked"
            if pause:
                result = {"status": "skipped", "verified": False, "reason": pause,
                          "operation_id": operation.operation_id, "receipt_ref": operation.operation_id}
                with self.runtime.transaction() as connection:
                    self._save_publish_receipt(connection, operation, result, at)
                if proposal is not None:
                    self._drop_suggestion(context, operation, proposal)
                return result
        try:
            payload, credential = await self._send_and_answer(
                context, at, credential,
                lambda cred: P.publish_request(cred, body, uploaded),
                timeout=WRITE_TIMEOUT, source="post.publish",
                delivery_unknown_message="说说是否发出未知；不会自动重发，请到空间确认后再决定",
                on_unknown=lambda: self._unknown(operation, at),
            )
        except TaskError as error:
            # A known failure means the question was never asked in public, so the
            # suggestion must not stay open. An unknown result keeps it: the post
            # may well be out there.
            if proposal is not None and error.code != "qzone_delivery_unknown":
                self._drop_suggestion(context, operation, proposal)
            raise
        except BaseException:
            self._unknown(operation, at)
            raise
        published_id = str(payload.get("tid") or payload.get("id") or "")
        verified = await self._verify_publish(credential, body, at=at, context=context,
                                               images=uploaded, post_id=published_id)
        result = {"status": "done" if verified else "accepted", "verified": verified,
                  "message": "说说已发布" if verified else "说说已提交，等待 QQ 空间同步",
                  "operation_id": operation.operation_id, "receipt_ref": operation.operation_id,
                  "topic": normalized_topic.value, "scene": normalized_scene.value,
                  "confidence": normalized_confidence, "topic_confirmed": topic_confirmed,
                  "source_refs": list(refs)}
        if images:
            result.update(image_count=len(images), images_verified=verified)
            result["message"] = (f"说说及 {len(images)} 张图片已发布并回读确认" if verified else
                                  "带图说说已提交，尚未回读确认全部图片；请刷空间核对，不要重复发布")
        if proposal:
            result["agenda_proposal"] = proposal.document()
            result["message"] += "；日程提案仍待确认"
        with self.runtime.transaction() as connection:
            latest_state = self.state(context)
            updated = note_action(latest_state, kind="publish", at=at)
            self.store.write(
                owner_key(context),
                note_publish(updated, text=body, media_key=media_key, at=at, day=day,
                             topic=normalized_topic, image_hashes=image_hashes,
                             image_ids=recorded_image_ids, event_summary=event_summary),
                at=at,
            )
            self._save_publish_receipt(connection, operation, result, at)
        return result

    async def _verify_publish(self, credential, text, *, at, context, images=(), post_id=""):
        needle = _compact(text)
        for delay in self.publish_verify_delays:
            if delay:
                await asyncio.sleep(delay)
            try:
                posts = await self._recent_posts(credential, uin=credential.uin, num=5, at=at,
                                                 context=context, source="post.publish.verify")
            except TaskError:
                return False
            for post in posts:
                if not post.own or (post_id and post.post_id != post_id):
                    continue
                if _compact(post.excerpt) != needle:
                    continue
                if images:
                    remaining = list(post.images)
                    if len(remaining) != len(images):
                        continue
                    for image in images:
                        expected_ids = {*P.image_location_ids(image.lloc), *P.image_location_ids(image.sloc)}
                        matched = next((photo for photo in remaining
                                        if expected_ids.intersection(photo.identities)), None)
                        if matched is None:
                            break
                        remaining.remove(matched)
                    else:
                        return True
                elif needle:
                    return True
        return False


__all__ = ["LOCAL_TIMEZONE", "OWNER", "QzoneService", "local_day", "owner_key"]
