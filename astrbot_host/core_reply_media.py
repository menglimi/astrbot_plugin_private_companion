"""Capture native image references in background or on an explicit tool need."""

import asyncio
import base64
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
import hashlib
import io
import json
import logging
import math
from pathlib import Path
import re
import tempfile
from typing import Any
from uuid import uuid4

from astrbot.core.message.components import Image, Reply
from astrbot.core.utils.quoted_message.chain_parser import OneBotPayloadParser
from astrbot.core.utils.quoted_message.image_resolver import ImageResolver
from astrbot.core.utils.quoted_message.onebot_client import OneBotClient

from companion_v2.adapters.astrbot.history import fetch_onebot_history_record, parse_signed_int
from companion_v2.adapters.astrbot.native import NativeImageLocator, event_account_id, event_platform_name
from companion_v2.adapters.astrbot.quotes import image_locator
from companion_v2.conversation.media.generated import IMAGE_ACTIONS
from companion_v2.conversation.media.models import CapturedImage, ImageConversationEvent, MAX_INPUT_IMAGES
from companion_v2.conversation.native_tool_sources import native_input_images
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, require
from companion_v2.foundation.refs import ScopeKind, SourceRef, VersionRef
from companion_v2.sources.governance import bind
from companion_v2.sources.models import GovernanceState, SourceRecord

from .media import inspect_image, load_native_image, public_url


logger = logging.getLogger(__name__)
QUOTED_IMAGE_OWNER = "conversation.native_quoted_attachments"
_BARE_MD5_IMAGE_RE = re.compile(
    r"^\{?([0-9a-fA-F]{8})-?([0-9a-fA-F]{4})-?([0-9a-fA-F]{4})-?([0-9a-fA-F]{4})-?([0-9a-fA-F]{12})\}?"
    r"(?:\.[a-zA-Z0-9]{1,8})?$"
)
_MIME_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_LOCAL_MD5_SEARCH_LIMIT = 32


@dataclass(frozen=True)
class _LocalRecoveredImage:
    position: int
    image: CapturedImage


def extract_bare_image_md5(value) -> str | None:
    """Extract a 32-char lowercase hex MD5 from a bare OneBot image filename.

    Strictly rejects paths, URLs, and arbitrary strings so only unresolved
    protocol filenames (e.g. ``fb3f...d1.png`` or ``{UUID}.jpg``) qualify.
    """
    if type(value) is not str:
        return None
    stripped = value.strip()
    if not stripped or "/" in stripped or "\\" in stripped or ":" in stripped:
        return None
    match = _BARE_MD5_IMAGE_RE.fullmatch(stripped)
    if match is None:
        return None
    return "".join(match.groups()).lower()


def _find_native_generated_image_by_md5(application, context, target_md5: str, at):
    runtime = getattr(application, "runtime", None)
    messages = getattr(application, "messages", None)
    external = getattr(getattr(application, "tools", None), "external", None)
    if runtime is None or messages is None or external is None:
        return None
    from companion_v2.conversation.external_tools import _SourceAccess
    from companion_v2.conversation.messages import source_from_document
    from companion_v2.conversation.native_tool_media import read_native_images
    from companion_v2.conversation.native_tool_results import PREFIX, PREFIX_END, operation_row

    actions = tuple(sorted(IMAGE_ACTIONS))
    try:
        rows = runtime.read_all(
            """SELECT json_extract(m.value, '$.invocation_id') AS invocation_id
               FROM runtime_metadata m
               JOIN execution_tasks t ON t.task_id = json_extract(m.value, '$.task_id')
               WHERE m.key >= ? AND m.key < ?
                 AND json_extract(m.value, '$.origin_key') = ?
                 AND json_extract(m.value, '$.action') IN (?,?,?)
                 AND json_extract(m.value, '$.state') = 'succeeded'
                 AND t.state = 'succeeded'
               ORDER BY t.created_at DESC, invocation_id DESC
               LIMIT ?""",
            (PREFIX, PREFIX_END, context.key, *actions, _LOCAL_MD5_SEARCH_LIMIT),
        )
    except Exception:
        return None
    for selected in rows:
        invocation_id = selected["invocation_id"]
        if not isinstance(invocation_id, str) or not invocation_id:
            continue
        try:
            row = operation_row(runtime, invocation_id)
            if (row is None or row.get("origin_key") != context.key
                    or row.get("state") != "succeeded"
                    or row.get("action") not in IMAGE_ACTIONS
                    or not row.get("images") or not row.get("result_source_json")):
                continue
            provider = external.providers.get(row["action"])
            if provider is None:
                continue
            parent = source_from_document(json.loads(row["result_source_json"]))
            if parent.scope != context.scope:
                continue
            capability = provider.descriptor.binding.capability
            authorizer = _SourceAccess(external, provider.descriptor, context)
            parent_source = require(messages.sources.read(
                parent, resolved=context.actor, capability=capability,
                observed_at=at, authorizer=authorizer))
            if (parent_source.state is not GovernanceState.ACTIVE
                    or parent_source.audience != context.audience
                    or digest(parent_source) != row.get("result_hash")):
                continue
            captured_images = read_native_images(
                messages, context, parent, row["action"], row["images"],
                capability=capability, authorizer=authorizer, at=at)
            for captured in captured_images:
                if hashlib.md5(captured.content).hexdigest().lower() == target_md5:
                    return captured
        except Exception:
            continue
    return None


def _find_batch_generated_image_by_md5(application, context, target_md5: str, at):
    runtime = getattr(application, "runtime", None)
    messages = getattr(application, "messages", None)
    generated_images = getattr(messages, "generated_images", None)
    if runtime is None or generated_images is None:
        return None
    import base64

    actions = tuple(sorted(IMAGE_ACTIONS))
    try:
        rows = runtime.read_all(
            """SELECT i.*
               FROM extension_tool_invocations i
               JOIN conversation_batches b ON b.batch_id = i.batch_id
               WHERE b.origin_key = ? AND b.state = 'ready'
                 AND i.action IN (?,?,?) AND i.state = 'succeeded'
               ORDER BY i.created_at DESC, i.invocation_id DESC
               LIMIT ?""",
            (context.key, *actions, _LOCAL_MD5_SEARCH_LIMIT),
        )
    except Exception:
        return None
    for row in rows:
        try:
            if generated_images.rejected(row) is not None:
                continue
            batch_images = generated_images.read_batch(row["batch_id"], context, at)
            parent = generated_images.reference(row, context)
            for item in batch_images:
                if (item.parent.source_id != parent.source_id
                        or item.source.scope != context.scope
                        or item.parent.scope != context.scope):
                    continue
                raw = base64.b64decode(item.data_base64, validate=True)
                if hashlib.md5(raw).hexdigest().lower() == target_md5:
                    return CapturedImage(item.descriptor, raw)
        except Exception:
            continue
    return None


def find_session_generated_image_by_md5(application, context, target_md5: str) -> CapturedImage | None:
    """Find a governed generated image in the exact same context/scope/audience by MD5."""
    if application is None or not isinstance(context, TaskContext):
        return None
    if not isinstance(target_md5, str) or len(target_md5) != 32:
        return None
    normalized = target_md5.lower()
    tasks = getattr(application, "tasks", None)
    at = tasks.now() if tasks is not None and callable(getattr(tasks, "now", None)) else None
    if at is None:
        return None
    matched = _find_native_generated_image_by_md5(application, context, normalized, at)
    if matched is not None:
        return matched
    return _find_batch_generated_image_by_md5(application, context, normalized, at)


def _materialize_temp_quoted_image(captured: CapturedImage) -> Path:
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_temp_path
        root = Path(get_astrbot_temp_path()) / "companion_quoted_recovery"
    except Exception:
        root = Path(tempfile.gettempdir()) / "companion_quoted_recovery"
    root.mkdir(parents=True, exist_ok=True)
    suffix = _MIME_EXTENSIONS.get(captured.descriptor.mime_type, ".png")
    path = root / f"quoted_{captured.descriptor.content_hash[:16]}_{uuid4().hex[:8]}{suffix}"
    path.write_bytes(captured.content)
    return path


def _image_component_needs_recovery(component) -> str | None:
    """Return bare MD5 when an embedded Reply Image has no resolvable URL or local file."""
    url = getattr(component, "url", None) or ""
    file_ref = getattr(component, "file", None) or ""
    for candidate in (url, file_ref):
        if type(candidate) is not str or not candidate.strip():
            continue
        stripped = candidate.strip()
        if stripped.startswith(("http://", "https://", "base64://", "data:", "file://")):
            return None
        try:
            if Path(stripped).is_file():
                return None
        except OSError:
            pass
    return extract_bare_image_md5(url) or extract_bare_image_md5(file_ref)


async def repair_quoted_bot_generated_images(event, prepared, *, application) -> int:
    """Materialize unresolved bare-MD5 bot-sent quoted images for the core LLM.

    Runs right before AstrBot's main agent reads ``Reply.chain`` so quoted
    images generated in this exact session no longer degrade into
    ``[Image unavailable]`` when the OneBot backend stores empty image URLs on
    self-sent messages.  Strictly requires:
      1. ``Reply.sender_id == context.scope.account_id`` (bot-sent only),
      2. non-self-quoting message ID not withdrawn/recalled, and
      3. exact 128-bit MD5 byte match against a governed generated image from
         this same ``context.key`` / ``context.scope`` / ``context.audience``.
    """
    if application is None or not isinstance(prepared, dict):
        return 0
    context = prepared.get("context")
    original = prepared.get("native_input")
    if not isinstance(context, TaskContext) or original is None:
        return 0
    parts = getattr(getattr(event, "message_obj", None), "message", None)
    if not parts:
        return 0
    repaired = 0
    for part in parts:
        if type(part) is not Reply or not part.chain:
            continue
        reply_id = _identifier(part.id)
        reply_sender = _identifier(part.sender_id)
        if (reply_id is None or reply_id == original.event_id
                or reply_sender != context.scope.account_id):
            continue
        pending = []
        for item in part.chain:
            if type(item) is Image:
                md5_hex = _image_component_needs_recovery(item)
                if md5_hex is not None:
                    pending.append((item, md5_hex))
        if not pending:
            continue
        try:
            application.messages.recalls.check(context.scope, reply_id, reply_sender)
        except TaskError:
            continue
        for item, md5_hex in pending:
            captured = await asyncio.to_thread(find_session_generated_image_by_md5, application, context, md5_hex)
            if captured is None:
                continue
            temp_path = await asyncio.to_thread(_materialize_temp_quoted_image, captured)
            path_str = str(temp_path)
            tracker = getattr(event, "track_temporary_local_file", None)
            if callable(tracker):
                tracker(path_str)
            item.file = path_str
            item.path = path_str
            item.url = path_str
            repaired += 1
    if repaired:
        logger.info("[CompanionV2] 已按本地 MD5 补齐自发引用图用于本轮视觉上下文 count=%d", repaired)
    return repaired


def _identifier(value):
    if type(value) not in (str, int):
        return None
    value = str(value).strip()
    return value if value and value != "0" and len(value) <= 1024 else None


@dataclass(frozen=True)
class _QuotedImages:
    position: int
    message_id: str
    sender_id: str | None
    sent_at: int | None
    images: tuple
    event: object = field(repr=False, compare=False)
    client: object = field(repr=False, compare=False)

    @property
    def needs_lookup(self):
        # Telegram delivers the quoted message itself; there is no lookup to make.
        return self.client is not None and (
            not self.images or self.sender_id is None or self.needs_resolved_images)

    @property
    def needs_resolved_images(self):
        for image in self.images:
            if image.locator.startswith("base64://"):
                continue
            try:
                public_url(image.locator)
            except TaskError:
                return True
        return False


def direct_image_locators(locators):
    """Keep the direct attachments and drop every quoted reference.

    ``frozen_image_locators`` freezes attachments and quotes in one sequence so
    that explicit image tools keep AstrBot's component order.  Passive reaction
    collection must never read a quote: the model may not have seen that image
    at all, and a quote that still needs a lookup would otherwise take the
    sender's own attachment down with it.
    """
    return tuple(item for item in locators if not isinstance(item, _QuotedImages))


def recent_bare_image_locators(event) -> tuple[NativeImageLocator, ...]:
    """Return candidate locators from ``RecentBareImageCache`` attached to ``event``."""
    from .group_debounce import RECENT_BARE_IMAGE_EXTRA

    getter = getattr(event, "get_extra", None)
    payload = getter(RECENT_BARE_IMAGE_EXTRA) if callable(getter) else None
    if not isinstance(payload, dict):
        return ()
    raw_locators = payload.get("locators")
    if not isinstance(raw_locators, (list, tuple)):
        return ()
    normalized = []
    for idx, item in enumerate(raw_locators):
        if isinstance(item, NativeImageLocator):
            normalized.append(replace(item, position=idx))
            if len(normalized) >= MAX_INPUT_IMAGES:
                break
    return tuple(normalized)


async def attach_recent_bare_images_to_request(event, request, *, source_recalled=None) -> int:
    """Attach the latest same-speaker photo as temporary multimodal context.

    Load through the native image path before handing bytes to AstrBot.
    """
    from astrbot.core.agent.message import ImageURLPart, TextPart
    from companion_v2.conversation.native_tool_media import native_image_data
    from .group_debounce import RECENT_BARE_IMAGE_EXTRA

    if event is None or request is None:
        return 0
    getter = getattr(event, "get_extra", None)
    payload = getter(RECENT_BARE_IMAGE_EXTRA) if callable(getter) else None
    if not isinstance(payload, dict):
        return 0
    locators = recent_bare_image_locators(event)
    if not locators:
        return 0
    parts = getattr(request, "extra_user_content_parts", None)
    if parts is None:
        parts = []
        request.extra_user_content_parts = parts
    if not isinstance(parts, list):
        return 0

    image_id = "companion-recent-bare-image:0"
    if any(isinstance(part, ImageURLPart) and part.image_url.id == image_id for part in parts):
        return 0
    loaded = await load_native_image(locators[-1])
    if getter(RECENT_BARE_IMAGE_EXTRA) is not payload:
        return 0
    if source_recalled is not None and await source_recalled(payload["message_ids"][-1]):
        return 0
    url = f"data:{loaded.descriptor.mime_type};base64,{native_image_data(loaded)}"
    parts.append(ImageURLPart(image_url=ImageURLPart.ImageURL(url=url, id=image_id)).mark_as_temp())
    age_seconds = max(1, round(float(payload.get("age_seconds") or 1.0)))
    parts.append(TextPart(text=(
        f"[近期附图上下文] 当前发言人约 {age_seconds} 秒前发过这张图。"
        "本轮需要看图时可直接查看，改图时可用 reference_indices=[0]。"
    )).mark_as_temp())
    return 1


def frozen_image_locators(event, *, include_recent=False, include_multitarget=True):
    """Freeze current attachments and quotes, in AstrBot's attachment order."""
    images, quotes = [], []
    seen_quote_ids: set[str] = set()
    for position, part in enumerate(getattr(getattr(event, "message_obj", None), "message", ())):
        if type(part) is Image:
            images.append(image_locator(position, part.file, part.url))
        elif type(part) is Reply:
            identifier = _identifier(part.id)
            if identifier is None:
                continue
            raw_chain = tuple(part.chain or ())
            embedded = tuple(image_locator(index, item.file, item.url)
                             for index, item in enumerate(raw_chain) if type(item) is Image)
            sender, client = _identifier(part.sender_id), None
            if event_platform_name(event) != "telegram":
                if raw_chain and not embedded:
                    # Host already populated Reply.chain with zero Image components;
                    # do not fabricate a phantom image quote for pure-text replies.
                    continue
                client = OneBotClient(event)
            elif not embedded:
                continue
            elif sender == event.client.token.partition(":")[0]:
                # The route names this bot by its platform instance, not by its public Telegram ID.
                sender = event_account_id(event)
            # AstrBot's Telegram quote carries the receive time, not when the original was sent.
            quotes.append(_QuotedImages(position, identifier, sender,
                part.time if client is not None and type(part.time) is int and part.time > 0 else None,
                embedded, event, client))
            seen_quote_ids.add(identifier)
    if include_multitarget:
        getter = getattr(event, "get_extra", None)
        if callable(getter):
            try:
                from .core_reply_followup_guard import GROUP_MULTITARGET_EXTRA
                mt_bundle = getter(GROUP_MULTITARGET_EXTRA)
            except Exception:
                mt_bundle = None
            if isinstance(mt_bundle, dict) or hasattr(mt_bundle, "get"):
                next_pos = max(
                    (getattr(item, "position", -1) for item in (*images, *quotes)),
                    default=-1,
                ) + 1
                for slot in (mt_bundle.get("slots") or ()):
                    if not hasattr(slot, "get") or slot.get("recalled"):
                        continue
                    for loc in (slot.get("image_locators") or ()):
                        if not isinstance(loc, _QuotedImages):
                            continue
                        if loc.message_id in seen_quote_ids:
                            continue
                        seen_quote_ids.add(loc.message_id)
                        quotes.append(replace(loc, position=next_pos))
                        next_pos += 1
    if images or quotes:
        return (*images, *quotes)
    # When this message carries neither direct images nor replies, expose any
    # same-speaker unconsumed bare images captured within the 45s window.
    return recent_bare_image_locators(event) if include_recent else ()


def _quote_sender(context, sender):
    if (sender is None or context.scope.kind is ScopeKind.PRIVATE
            and sender not in (context.scope.native_scope_id, context.scope.account_id)):
        raise TaskError("host_quote_scope_mismatch", "quoted sender does not belong to this conversation")


def _raw_message_image_md5s(raw) -> tuple[str | None, ...]:
    """Return per-image-segment bare MD5s from a verified OneBot message payload."""
    if not isinstance(raw, dict):
        return ()
    parts = raw.get("message")
    if not isinstance(parts, list):
        return ()
    result = []
    for seg in parts:
        if not isinstance(seg, dict) or seg.get("type") != "image":
            continue
        data = seg.get("data")
        if not isinstance(data, dict):
            continue
        md5_hex = extract_bare_image_md5(data.get("file")) or extract_bare_image_md5(data.get("file_id"))
        result.append(md5_hex)
    return tuple(result)


async def _quoted_images(quote, context, check, *, app=None):
    try:
        return await _resolve_quoted_images(quote, context, check, app=app)
    except TaskError:
        raise
    except asyncio.TimeoutError:
        raise TaskError("host_quote_timeout", "quoted image lookup did not complete in time") from None
    except Exception:
        raise TaskError("host_quote_unavailable", "original quoted images could not be verified") from None


async def _resolve_quoted_images(quote, context, check, *, app=None):
    sender, sent_at, images = quote.sender_id, quote.sent_at, quote.images
    resolve_from_original = not images or quote.needs_resolved_images
    fallback_md5s: tuple[str | None, ...] = ()
    if quote.needs_lookup:
        await check()
        if OneBotClient._resolve_call_action(quote.event) != quote.client._call_action:
            raise TaskError("host_quote_account_changed", "the original quote connection changed")
        response = await asyncio.wait_for(quote.client.get_msg(quote.message_id), timeout=10)
        raw = response.get("data", response) if isinstance(response, dict) else None
        if not isinstance(raw, dict):
            raise TaskError("host_quote_unavailable", "the referenced message could not be read")
        sender = _identifier(raw.get("sender", {}).get("user_id"))
        _quote_sender(context, sender)
        if context.scope.kind is ScopeKind.PRIVATE and sender == context.scope.account_id:
            # Outgoing get_msg.user_id identifies the bot, not the recipient.
            # Confirm this exact message in the original peer's scoped history,
            # supporting both NapCat (message_seq) and SnowLuma (message_id).
            peer_int = parse_signed_int(context.scope.native_scope_id)
            msg_int = parse_signed_int(quote.message_id)
            primary_params = {
                "self_id": context.scope.account_id,
                "user_id": context.scope.native_scope_id,
                "message_seq": quote.message_id,
                "count": 1,
                "reverse_order": False,
                "parse_mult_msg": True,
            }
            fallback_params = {
                "self_id": context.scope.account_id,
                "user_id": peer_int if peer_int is not None else context.scope.native_scope_id,
                "message_id": msg_int if msg_int is not None else quote.message_id,
                "count": 1,
                "reverse_order": False,
            }

            async def _call_history(action, params):
                return await asyncio.wait_for(quote.client.call(action, params), timeout=10)

            record, _records = await fetch_onebot_history_record(
                _call_history,
                "get_friend_msg_history",
                expected_message_id=quote.message_id,
                primary_params=primary_params,
                fallback_params=fallback_params,
            )
            if not isinstance(record, dict):
                raise TaskError("host_quote_scope_mismatch", "the outgoing quote has no original peer binding")
            raw = record
        expected_kind = context.scope.kind.value
        if (_identifier(raw.get("message_id")) != quote.message_id
                or raw.get("message_type") != expected_kind
                or raw.get("self_id") is not None and _identifier(raw["self_id"]) != context.scope.account_id
                or expected_kind == "group" and _identifier(raw.get("group_id")) != context.scope.native_scope_id
                or expected_kind == "private" and raw.get("group_id") not in (None, "", 0, "0")
                or (expected_kind == "private" and sender == context.scope.account_id
                    and raw.get("target_id") is not None
                    and _identifier(raw["target_id"]) != context.scope.native_scope_id)
                or raw.get("anonymous") is not None or raw.get("sub_type") == "anonymous"
                or _identifier(raw.get("sender", {}).get("user_id")) != sender
                or raw.get("user_id") is not None and _identifier(raw["user_id"]) != sender
                or quote.sender_id is not None and quote.sender_id != sender):
            raise TaskError("host_quote_scope_mismatch", "quote is not the requested message in the original route")
        if OneBotClient._resolve_call_action(quote.event) != quote.client._call_action:
            raise TaskError("host_quote_account_changed", "the original quote connection changed")
        await check()
        raw_references = OneBotPayloadParser().parse_get_msg_payload(raw)["image_refs"]
        if len(raw_references) > MAX_INPUT_IMAGES:
            raise TaskError("host_image_limit", "quoted images exceed the image intake budget")
        fallback_md5s = _raw_message_image_md5s(raw)
        if resolve_from_original:
            resolved = await ImageResolver(quote.event, quote.client).resolve_for_llm(raw_references)
            if (len(resolved) < len(raw_references)
                    and sender == context.scope.account_id
                    and app is not None):
                # Protocol backends such as SnowLuma may store empty image URLs
                # on bot-sent messages; after scope and recall checks pass,
                # recover exact same-session generated originals by 32-hex MD5.
                app.messages.recalls.check(context.scope, quote.message_id, sender)
                raw_set = set(raw_references)
                resolved_set = set(resolved)
                extra_resolved_iter = iter(item for item in resolved if item not in raw_set)
                rebuilt = []
                for idx, ref in enumerate(raw_references):
                    if ref in resolved_set:
                        rebuilt.append(NativeImageLocator(len(rebuilt), ref, host_resolved=True))
                        continue
                    md5_hex = extract_bare_image_md5(ref)
                    if md5_hex is None and idx < len(fallback_md5s):
                        md5_hex = fallback_md5s[idx]
                    if md5_hex is not None:
                        recovered = await asyncio.to_thread(
                            find_session_generated_image_by_md5, app, context, md5_hex
                        )
                        if recovered is not None:
                            rebuilt.append(_LocalRecoveredImage(len(rebuilt), recovered))
                            continue
                    next_resolved = next(extra_resolved_iter, None)
                    if next_resolved is not None:
                        rebuilt.append(NativeImageLocator(len(rebuilt), next_resolved, host_resolved=True))
                images = tuple(rebuilt)
            else:
                images = tuple(NativeImageLocator(index, value, host_resolved=True)
                               for index, value in enumerate(resolved))
        sent_at = raw.get("time") if type(raw.get("time")) is int and raw["time"] > 0 else sent_at
    _quote_sender(context, sender)
    return images, {"origin": "quoted_message", "original_message_id": quote.message_id,
                    "original_sender": sender, "sent_at_unix": sent_at, "component_position": quote.position}, fallback_md5s


def bind_native_quoted_image_sources(application):
    """Keep stored quote attribution and withdrawals valid at every source read."""
    guard = getattr(application, "_native_quoted_image_guard", None)
    if guard is not None and not guard.closed:
        return guard

    def validate(record, at):
        document = json.loads(record.payload)
        context = TaskContext.restore(document["context"])
        if (record.reference.owner != QUOTED_IMAGE_OWNER or record.reference.scope != context.scope
                or record.audience != context.audience or record.content_hash != digest(record.payload)
                or record.reference.source_id != "core-attachments-" + digest([context.key, document["event_id"]])
                or len(document["images"]) != len(document["image_sources"])):
            raise TaskError("native_image_context_changed", "the original native quote attribution changed")
        require(application.tasks.check_context_access(context, action="conversation.reply", observed_at=at))
        application.messages.recalls.check(context.scope, document["event_id"], context.actor.principal.native_account_id)
        for source in document["image_sources"]:
            if source["origin"] == "quoted_message":
                _quote_sender(context, source["original_sender"])
                application.messages.recalls.check(context.scope, source["original_message_id"], source["original_sender"])

    guard = bind(application.runtime, QUOTED_IMAGE_OWNER, validate)
    application._native_quoted_image_guard = guard
    return guard


async def prepare_native_input_images(session, wrapper):
    if not session.image_locators:
        return
    async def authorize():
        await session.authorize(wrapper)
        from .group_debounce import RECENT_BARE_IMAGE_EXTRA
        payload = session.event.get_extra(RECENT_BARE_IMAGE_EXTRA)
        if payload:
            recalls = session.application.messages.recalls
            message_id = payload["message_ids"][-1]
            sender_id = session.prepared["native_input"].principal.native_account_id
            await asyncio.to_thread(recalls.check, session.context.scope, message_id, sender_id)
    await _capture_native_images(session.application, session.prepared, session.image_locators,
                                 turn_id=session.turn_id, authorize_async=authorize)


async def capture_native_input_images(application, prepared, image_locators, *, authorize):
    """Capture an admitted input asynchronously, including all SQL and checks."""
    # Reply-id lookup belongs to the model's explicit image tool need. Passive
    # collection must not duplicate core get_msg parsing or publish half a turn.
    # A quote that still needs a lookup only disqualifies itself: the sender's
    # own attachments are already frozen and stay collectable on their own.
    locators = direct_image_locators(image_locators)
    if not locators:
        return None
    return await _capture_native_images(application, prepared, locators,
        turn_id=prepared.get("turn_id") or "core-reply:" + digest([prepared["context"].key, prepared["event_id"]]),
        authorize_sync=authorize)


async def _capture_native_images(app, prepared, locators, *, turn_id, authorize_sync=None, authorize_async=None):
    if not locators:
        return None
    context, original = prepared["context"], prepared.get("native_input")
    if (original is None or original.principal != context.actor.principal or original.route.scope != context.scope
            or original.role != context.role_binding.role or original.recipients != context.audience):
        raise TaskError("native_image_context_changed", "native images require their original verified input")

    async def check():
        if authorize_async is not None:
            await authorize_async()
        if authorize_sync is not None:
            await asyncio.to_thread(authorize_sync)

    bind_native_quoted_image_sources(app)
    await check()
    previous = await asyncio.to_thread(native_input_images, app.messages, context, turn_id, optional=True)
    if previous is not None:
        await asyncio.to_thread(app.messages._read_source, previous.source, context, previous.capability, app.tasks.now())
        return previous
    images, provenance = [], []
    for locator in locators:
        fallback_md5s: tuple[str | None, ...] = ()
        if isinstance(locator, _QuotedImages):
            if locator.message_id == original.event_id:
                raise TaskError("quote_original_cycle", "an input cannot quote itself")
            references, attribution, fallback_md5s = await _quoted_images(locator, context, check, app=app)
            app.messages.recalls.check(context.scope, attribution["original_message_id"], attribution["original_sender"])
        else:
            references, attribution = (locator,), {"origin": "attachment", "component_position": locator.position}
        if len(images) + len(references) > MAX_INPUT_IMAGES:
            raise TaskError("host_image_limit", "native attachments exceed the image intake budget")
        for ref_idx, item in enumerate(references):
            if isinstance(item, _LocalRecoveredImage):
                loaded = await asyncio.to_thread(inspect_image, item.image.content, len(images))
            else:
                try:
                    loaded = await load_native_image(replace(item, position=len(images)))
                except TaskError as error:
                    if (error.code == "host_image_fetch_failed"
                            and attribution.get("origin") == "quoted_message"
                            and attribution.get("original_sender") == context.scope.account_id
                            and ref_idx < len(fallback_md5s)
                            and fallback_md5s[ref_idx] is not None):
                        recovered = await asyncio.to_thread(
                            find_session_generated_image_by_md5, app, context, fallback_md5s[ref_idx]
                        )
                        if recovered is not None:
                            loaded = await asyncio.to_thread(inspect_image, recovered.content, len(images))
                        else:
                            raise
                    else:
                        raise
            images.append(loaded)
            provenance.append({**attribution, "quoted_by": original.principal.native_account_id,
                               "position": len(provenance)})
    if not images:
        return None
    images = tuple(images)
    await check()
    identifier = "core-attachments-" + digest([context.key, original.event_id])
    quoted = any(source["origin"] == "quoted_message" for source in provenance)
    reference = SourceRef(identifier, QUOTED_IMAGE_OWNER if quoted else "conversation.native_attachments", context.scope,
                          VersionRef(identifier, 1), original.at)
    payload = encode({"kind": "native_image_input", "text": original.text,
                      "images": [image.descriptor for image in images], "image_sources": provenance,
                      "event_id": original.event_id, "context": context})
    event = ImageConversationEvent(original.event_id, original.principal, original.route.scope, reference,
        "text", digest(payload), original.at, images=tuple(image.descriptor for image in images))
    document = {"context_key": context.key, "event_json": encode(event), "event_hash": digest(event),
                "turn_id": turn_id}

    def publish():
        if authorize_sync is not None:
            authorize_sync()
        with app.runtime.transaction() as connection:
            previous = native_input_images(app.messages, context, turn_id, optional=True)
            if previous is not None:
                return previous
            app.messages.recalls.check(context.scope, original.event_id, original.principal.native_account_id)
            require(app.messages.sources.publish(SourceRecord(reference, context.audience, digest(payload), payload),
                                                 observed_at=app.tasks.now()))
            app.messages.images.publish(context, event, images)
            connection.execute("INSERT INTO runtime_metadata(key, value) VALUES (?, ?) ON CONFLICT(key) DO NOTHING",
                               ("astrbot.core-input-images." + digest(turn_id), encode(document)))
        return native_input_images(app.messages, context, turn_id)

    return await asyncio.to_thread(publish)


# ---------------------------------------------------------------------------
# Layered historical multi-image visual budget:
# - Active tier (most recent 3 images): HD up to 640px (configurable up to 1024px)
# - Thumbnail tier (4th-6th historical images): downscaled to 128px
# - Evicted tier (beyond 6-image quota): degraded to lossless text description
# - Strict image/text mutual exclusion + deferred lazy PIL/Base64 encoding
# ---------------------------------------------------------------------------

DEFAULT_LAYERED_IMAGE_ACTIVE_LIMIT = 3
DEFAULT_LAYERED_IMAGE_THUMBNAIL_LIMIT = 3
DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE = 640
MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE = 256
MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE = 1024
DEFAULT_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE = 128
MIN_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE = 64
MAX_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE = 256
DEFERRED_IMAGE_URI_PREFIX = "pc-deferred-image://"
_DATA_IMAGE_URI_RE = re.compile(
    r"^data:(image/[a-zA-Z0-9.+-]+);base64,([A-Za-z0-9+/=\r\n]+)$",
    re.IGNORECASE,
)
_INLINE_IMAGE_PLACEHOLDER_RE = re.compile(
    r"(?:\[图片(?:\s*\d+)?(?:\s*[:：]\s*[^\]\r\n]*)?\]|【图片(?:\s*\d+)?(?:\s*[:：]\s*[^】\r\n]*)?】)"
)
_LAYERED_ENCODE_CACHE_MAX = 64
_LAYERED_ENCODE_CACHE: OrderedDict[tuple[str, int], tuple[str, int, int, int]] = OrderedDict()


@dataclass(frozen=True)
class LayeredImageBudgetPolicy:
    """Configuration for tiered multi-image decay, mutual exclusion, and lazy encoding."""

    enabled: bool = True
    active_image_limit: int = DEFAULT_LAYERED_IMAGE_ACTIVE_LIMIT
    thumbnail_image_limit: int = DEFAULT_LAYERED_IMAGE_THUMBNAIL_LIMIT
    active_max_edge: int = DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE
    thumbnail_max_edge: int = DEFAULT_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise ValueError("layered_image_decay_enabled must be a boolean")
        if type(self.active_image_limit) is not int or not 0 <= self.active_image_limit <= 32:
            raise ValueError("active_image_limit must be an integer in 0..32")
        if type(self.thumbnail_image_limit) is not int or not 0 <= self.thumbnail_image_limit <= 32:
            raise ValueError("thumbnail_image_limit must be an integer in 0..32")
        if (
            type(self.active_max_edge) is not int
            or not MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE <= self.active_max_edge <= MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE
        ):
            raise ValueError(
                f"layered_image_active_max_edge must be an integer in "
                f"{MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE}..{MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE}"
            )
        if (
            type(self.thumbnail_max_edge) is not int
            or not MIN_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE <= self.thumbnail_max_edge <= MAX_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE
        ):
            raise ValueError(
                f"thumbnail_max_edge must be an integer in "
                f"{MIN_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE}..{MAX_LAYERED_IMAGE_THUMBNAIL_MAX_EDGE}"
            )

    @property
    def total_image_limit(self) -> int:
        return self.active_image_limit + self.thumbnail_image_limit


def parse_layered_image_budget_policy(
    config: Any = None,
    *,
    strict: bool = False,
) -> LayeredImageBudgetPolicy:
    """Parse ``media.layered_image_decay_enabled`` and active edge cap from plugin config."""
    if isinstance(config, LayeredImageBudgetPolicy):
        return config
    if type(config) is bool:
        return LayeredImageBudgetPolicy(enabled=config)
    if not isinstance(config, Mapping):
        return LayeredImageBudgetPolicy()
    media = config.get("media")
    if media is None:
        return LayeredImageBudgetPolicy()
    if not isinstance(media, Mapping):
        if strict:
            raise ValueError("media config section must be a mapping")
        return LayeredImageBudgetPolicy()

    raw_enabled = media.get("layered_image_decay_enabled", True)
    raw_active_edge = media.get("layered_image_active_max_edge", DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE)
    if strict:
        if type(raw_enabled) is not bool:
            raise ValueError("media.layered_image_decay_enabled must be a boolean")
        if type(raw_active_edge) is not int:
            raise ValueError("media.layered_image_active_max_edge must be an integer")
        return LayeredImageBudgetPolicy(
            enabled=raw_enabled,
            active_max_edge=raw_active_edge,
        )

    enabled = raw_enabled if type(raw_enabled) is bool else True
    active_edge = (
        raw_active_edge
        if (
            type(raw_active_edge) is int
            and MIN_LAYERED_IMAGE_ACTIVE_MAX_EDGE <= raw_active_edge <= MAX_LAYERED_IMAGE_ACTIVE_MAX_EDGE
        )
        else DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE
    )
    return LayeredImageBudgetPolicy(enabled=enabled, active_max_edge=active_edge)


@dataclass(frozen=True, slots=True)
class DeferredImagePlaceholder:
    """Lightweight placeholder deferring PIL resize & Base64 encoding until budget selection."""

    image_id: str
    source: bytes | Path | Callable[[], bytes] = field(repr=False)
    mime_type: str = "image/jpeg"
    description: str = ""
    width: int | None = None
    height: int | None = None
    uri: str = ""

    def load_bytes(self) -> bytes:
        src = self.source
        if isinstance(src, (bytes, bytearray)):
            return bytes(src)
        if isinstance(src, Path):
            return src.read_bytes()
        if callable(src):
            data = src()
            if not isinstance(data, (bytes, bytearray)):
                raise TypeError("deferred image loader must return bytes")
            return bytes(data)
        raise TypeError("unsupported deferred image source")


class DeferredImageRegistry:
    """Per-request registry mapping lightweight ``pc-deferred-image://`` URIs to placeholders."""

    def __init__(self) -> None:
        self._items: dict[str, DeferredImagePlaceholder] = {}

    def register(
        self,
        source: bytes | Path | Callable[[], bytes],
        *,
        image_id: str = "",
        mime_type: str = "image/jpeg",
        description: str = "",
        width: int | None = None,
        height: int | None = None,
    ) -> str:
        token = uuid4().hex
        uri = f"{DEFERRED_IMAGE_URI_PREFIX}{token}"
        self._items[uri] = DeferredImagePlaceholder(
            image_id=image_id or token,
            source=source,
            mime_type=mime_type,
            description=description,
            width=width,
            height=height,
            uri=uri,
        )
        return uri

    def get(self, uri: str) -> DeferredImagePlaceholder | None:
        return self._items.get(uri)

    def __len__(self) -> int:
        return len(self._items)


_ACTIVE_DEFERRED_IMAGE_REGISTRY: ContextVar[DeferredImageRegistry | None] = ContextVar(
    "_companion_v2_deferred_image_registry",
    default=None,
)


@contextmanager
def deferred_image_scope(registry: DeferredImageRegistry | None = None):
    """Bind a :class:`DeferredImageRegistry` for the current request/projection scope."""
    active = registry if registry is not None else DeferredImageRegistry()
    token = _ACTIVE_DEFERRED_IMAGE_REGISTRY.set(active)
    try:
        yield active
    finally:
        _ACTIVE_DEFERRED_IMAGE_REGISTRY.reset(token)


@dataclass(frozen=True)
class LayeredImageBudgetStats:
    """Observability metrics for one layered multi-image budget pass."""

    total_images: int = 0
    hd_images: int = 0
    thumbnail_images: int = 0
    evicted_images: int = 0
    captions_stripped: int = 0
    captions_restored: int = 0
    pil_downscale_calls: int = 0
    pil_encode_calls: int = 0
    evicted_pil_encode_calls: int = 0
    lazy_loads_performed: int = 0
    lazy_loads_skipped: int = 0
    output_image_bytes: int = 0
    estimated_tokens_after: int = 0
    changed: bool = False


def estimate_visual_tokens(width: int, height: int) -> int:
    """Estimate vision tokens using the standard 512px tile budget (85 + 170 * tiles)."""
    if width <= 0 or height <= 0:
        return 0
    tiles_x = max(1, math.ceil(width / 512))
    tiles_y = max(1, math.ceil(height / 512))
    return 85 + 170 * tiles_x * tiles_y


def strip_redundant_image_captions(
    text: str,
    *,
    keep_indices: frozenset[int] = frozenset(),
) -> tuple[str, int]:
    """Strip inline ``[图片：...]`` placeholders except those explicitly retained by index."""
    if not text or ("图片" not in text):
        return text, 0
    matches = list(_INLINE_IMAGE_PLACEHOLDER_RE.finditer(text))
    if not matches:
        return text, 0
    pieces: list[str] = []
    cursor = 0
    stripped = 0
    for idx, match in enumerate(matches):
        pieces.append(text[cursor:match.start()])
        if idx in keep_indices:
            pieces.append(match.group(0))
        else:
            stripped += 1
        cursor = match.end()
    pieces.append(text[cursor:])
    if not stripped:
        return text, 0
    raw = "".join(pieces)
    lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in raw.splitlines()]
    collapsed: list[str] = []
    for line in lines:
        if line:
            collapsed.append(line)
        elif collapsed and collapsed[-1] != "":
            collapsed.append("")
    while collapsed and collapsed[-1] == "":
        collapsed.pop()
    return "\n".join(collapsed), stripped


def format_evicted_image_caption(description: str = "") -> str:
    """Format a lossless text placeholder for an image evicted beyond the visual quota."""
    cleaned = " ".join(str(description or "").split()).strip()
    if not cleaned:
        return "[图片]"
    if cleaned.startswith(("[图片", "【图片")):
        return cleaned
    return f"[图片：{cleaned}]"


def _msg_attr(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _clone_part_with_text(part: Any, text: str) -> Any:
    if isinstance(part, Mapping):
        cloned = dict(part)
        cloned["text"] = text
        return cloned
    model_copy = getattr(part, "model_copy", None)
    if callable(model_copy):
        cloned = model_copy(update={"text": text})
        private = getattr(part, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return part


def _make_text_part(sample_message: Any, text: str) -> Any:
    if isinstance(sample_message, Mapping):
        return {"type": "text", "text": text}
    from astrbot.core.agent.message import TextPart

    return TextPart(text=text)


def _make_image_part(sample_message: Any, original_part: Any, data_url: str, *, image_id: str | None = None) -> Any:
    if isinstance(sample_message, Mapping):
        if isinstance(original_part, Mapping):
            img_obj = original_part.get("image_url")
            updated_img = dict(img_obj) if isinstance(img_obj, Mapping) else {}
            updated_img["url"] = data_url
            if image_id and "id" not in updated_img:
                updated_img["id"] = image_id
            cloned = dict(original_part)
            cloned["type"] = "image_url"
            cloned["image_url"] = updated_img
            return cloned
        entry: dict[str, Any] = {"url": data_url}
        if image_id:
            entry["id"] = image_id
        return {"type": "image_url", "image_url": entry}

    from astrbot.core.agent.message import ImageURLPart

    if isinstance(original_part, ImageURLPart):
        updated_inner = original_part.image_url.model_copy(update={"url": data_url})
        cloned = original_part.model_copy(update={"image_url": updated_inner})
        private = getattr(original_part, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return ImageURLPart(image_url=ImageURLPart.ImageURL(url=data_url, id=image_id or None))


def _clone_message_content(message: Any, content: Any) -> Any:
    if isinstance(message, Mapping):
        cloned = dict(message)
        cloned["content"] = content
        return cloned
    model_copy = getattr(message, "model_copy", None)
    if callable(model_copy):
        cloned = model_copy(update={"content": content})
        private = getattr(message, "__pydantic_private__", None)
        if private:
            cloned.__pydantic_private__ = dict(private)
        return cloned
    return message


def _extract_image_part_info(
    part: Any,
    registry: DeferredImageRegistry | None,
) -> tuple[bool, str, DeferredImagePlaceholder | None, str]:
    """Identify an image content part and return ``(is_image, url, placeholder, description)``."""
    if isinstance(part, DeferredImagePlaceholder):
        return True, part.uri, part, part.description
    if _msg_attr(part, "type") != "image_url":
        return False, "", None, ""
    image_url = _msg_attr(part, "image_url")
    if isinstance(image_url, str):
        url = image_url
        desc = str(_msg_attr(part, "description", "") or _msg_attr(part, "caption", "") or "")
    else:
        url = str(_msg_attr(image_url, "url", "") or "")
        desc = str(
            _msg_attr(part, "description", "")
            or _msg_attr(part, "caption", "")
            or _msg_attr(image_url, "description", "")
            or _msg_attr(image_url, "caption", "")
            or ""
        )
    placeholder = None
    if url.startswith(DEFERRED_IMAGE_URI_PREFIX) and registry is not None:
        placeholder = registry.get(url)
        if placeholder is not None and not desc:
            desc = placeholder.description
    return True, url, placeholder, desc


def _compress_image_bytes_for_budget(raw: bytes, max_dimension: int) -> tuple[bytes, str]:
    """Reuse the existing Pillow downscaler in ``core_reply_image_review_gate``."""
    from .core_reply_image_review_gate import _maybe_downscale

    return _maybe_downscale(raw, max_dimension)


def _probe_image_size(raw: bytes) -> tuple[int, int] | None:
    try:
        from PIL import Image as PILImage

        with PILImage.open(io.BytesIO(raw)) as img:
            return int(img.size[0]), int(img.size[1])
    except Exception:
        return None


def _decode_data_uri(uri: str) -> tuple[bytes, str] | None:
    match = _DATA_IMAGE_URI_RE.fullmatch(uri.strip())
    if match is None:
        return None
    mime = match.group(1).lower()
    payload = match.group(2)
    try:
        return base64.b64decode(payload, validate=False), mime
    except Exception:
        return None


def _materialize_retained_image(
    *,
    url: str,
    placeholder: DeferredImagePlaceholder | None,
    max_edge: int,
    use_cache: bool,
) -> tuple[str, int, int, int, bool, bool, bool]:
    """Materialize one retained image at ``max_edge`` (0 = no downscale).

    Returns ``(data_url, width, height, byte_count, did_downscale_call, did_pil_encode, did_lazy_load)``.
    """
    did_lazy_load = False
    raw: bytes | None = None
    mime = "image/jpeg"
    known_dims: tuple[int, int] | None = None
    original_data_url: str | None = None

    if placeholder is not None:
        raw = placeholder.load_bytes()
        did_lazy_load = True
        mime = placeholder.mime_type or mime
        if (
            type(placeholder.width) is int
            and type(placeholder.height) is int
            and placeholder.width > 0
            and placeholder.height > 0
        ):
            known_dims = (placeholder.width, placeholder.height)
    else:
        decoded = _decode_data_uri(url)
        if decoded is None:
            # Remote http(s) URL or non-data URI: keep as-is without blocking network I/O.
            est_edge = max_edge if max_edge > 0 else DEFAULT_LAYERED_IMAGE_ACTIVE_MAX_EDGE
            return url, est_edge, est_edge, len(url.encode("utf-8")), False, False, False
        raw, mime = decoded
        original_data_url = url

    # Fast zero-loss path: active/original image with known dimensions already within cap.
    if max_edge <= 0 or (known_dims is not None and max(known_dims) <= max_edge):
        if known_dims is None:
            known_dims = _probe_image_size(raw) or (max_edge or 640, max_edge or 640)
        if original_data_url is not None:
            return original_data_url, known_dims[0], known_dims[1], len(raw), False, False, did_lazy_load
        encoded_b64 = base64.b64encode(raw).decode("ascii")
        data_url = f"data:{mime};base64,{encoded_b64}"
        return data_url, known_dims[0], known_dims[1], len(raw), False, False, did_lazy_load

    digest_key = (hashlib.sha256(raw).hexdigest(), max_edge)
    if use_cache:
        cached = _LAYERED_ENCODE_CACHE.get(digest_key)
        if cached is not None:
            _LAYERED_ENCODE_CACHE.move_to_end(digest_key)
            c_url, c_w, c_h, c_bytes = cached
            return c_url, c_w, c_h, c_bytes, False, False, did_lazy_load

    scaled_bytes, scaled_mime = _compress_image_bytes_for_budget(raw, max_edge)
    did_pil_encode = scaled_bytes is not raw
    if not did_pil_encode and original_data_url is not None:
        dims = known_dims or _probe_image_size(raw) or (max_edge, max_edge)
        result = (original_data_url, dims[0], dims[1], len(raw))
    else:
        dims = (
            known_dims
            if (not did_pil_encode and known_dims is not None)
            else (_probe_image_size(scaled_bytes) or (max_edge, max_edge))
        )
        encoded_b64 = base64.b64encode(scaled_bytes).decode("ascii")
        result = (f"data:{scaled_mime};base64,{encoded_b64}", dims[0], dims[1], len(scaled_bytes))

    if use_cache:
        _LAYERED_ENCODE_CACHE[digest_key] = result
        _LAYERED_ENCODE_CACHE.move_to_end(digest_key)
        while len(_LAYERED_ENCODE_CACHE) > _LAYERED_ENCODE_CACHE_MAX:
            _LAYERED_ENCODE_CACHE.popitem(last=False)

    return result[0], result[1], result[2], result[3], True, did_pil_encode, did_lazy_load


@dataclass(frozen=True, slots=True)
class _PlannedImageSlot:
    msg_index: int
    part_index: int
    slot_in_message: int
    url: str
    placeholder: DeferredImagePlaceholder | None
    description: str
    tier: str  # "hd" | "thumbnail" | "evicted" | "passthrough"
    max_edge: int


def apply_layered_image_budget(
    messages: Sequence[Any],
    *,
    policy: LayeredImageBudgetPolicy | Mapping[str, Any] | bool | None = None,
    registry: DeferredImageRegistry | None = None,
    use_cache: bool = True,
) -> tuple[list[Any], LayeredImageBudgetStats]:
    """Apply copy-on-write tiered resolution decay, mutual exclusion, and lazy encoding.

    Never mutates ``messages`` or any contained message/part objects.
    Evicted images beyond the visual quota (default > 6) are NEVER loaded,
    decoded, resized, or Base64-encoded (0 PIL encode calls).
    """
    if not isinstance(messages, Sequence) or isinstance(messages, (str, bytes)) or not messages:
        return list(messages) if isinstance(messages, Sequence) and not isinstance(messages, (str, bytes)) else [], LayeredImageBudgetStats()

    resolved_policy = parse_layered_image_budget_policy(policy, strict=False)
    active_registry = registry if registry is not None else _ACTIVE_DEFERRED_IMAGE_REGISTRY.get()

    # Phase 1: Pure metadata scan across all non-system messages (ZERO PIL / ZERO I/O).
    discovered: list[tuple[int, int, int, str, DeferredImagePlaceholder | None, str]] = []
    has_deferred = False
    for msg_index, message in enumerate(messages):
        if _msg_attr(message, "role") == "system":
            continue
        content = _msg_attr(message, "content")
        if not isinstance(content, list):
            continue
        slot_in_msg = 0
        for part_index, part in enumerate(content):
            is_img, url, placeholder, desc = _extract_image_part_info(part, active_registry)
            if not is_img:
                continue
            if placeholder is not None:
                has_deferred = True
            discovered.append((msg_index, part_index, slot_in_msg, url, placeholder, desc))
            slot_in_msg += 1

    if not discovered:
        return list(messages), LayeredImageBudgetStats()

    if not resolved_policy.enabled and not has_deferred:
        return list(messages), LayeredImageBudgetStats(total_images=len(discovered))

    # Assign recency ranks from newest image (rank=1) backwards to oldest.
    total_images = len(discovered)
    by_message: dict[int, list[_PlannedImageSlot]] = {}
    hd_count = 0
    thumb_count = 0
    evicted_count = 0
    lazy_loads_skipped = 0

    for order_idx, (msg_index, part_index, slot_in_msg, url, placeholder, desc) in enumerate(discovered):
        recency_rank = total_images - order_idx
        if not resolved_policy.enabled:
            tier = "passthrough"
            max_edge = 0
        elif recency_rank <= resolved_policy.active_image_limit:
            tier = "hd"
            max_edge = resolved_policy.active_max_edge
            hd_count += 1
        elif recency_rank <= resolved_policy.total_image_limit:
            tier = "thumbnail"
            max_edge = resolved_policy.thumbnail_max_edge
            thumb_count += 1
        else:
            tier = "evicted"
            max_edge = 0
            evicted_count += 1
            if placeholder is not None:
                lazy_loads_skipped += 1
        by_message.setdefault(msg_index, []).append(
            _PlannedImageSlot(
                msg_index=msg_index,
                part_index=part_index,
                slot_in_message=slot_in_msg,
                url=url,
                placeholder=placeholder,
                description=desc,
                tier=tier,
                max_edge=max_edge,
            )
        )

    # Phase 2: Copy-on-write materialization & strict image/text mutual exclusion.
    projected = list(messages)
    captions_stripped = 0
    captions_restored = 0
    pil_downscale_calls = 0
    pil_encode_calls = 0
    lazy_loads_performed = 0
    output_image_bytes = 0
    estimated_tokens_after = 0
    any_changed = False

    for msg_index, msg_slots in by_message.items():
        message = messages[msg_index]
        content = _msg_attr(message, "content")
        assert isinstance(content, list)
        slot_by_part_index = {slot.part_index: slot for slot in msg_slots}
        evicted_slot_indices = frozenset(
            slot.slot_in_message for slot in msg_slots if slot.tier == "evicted"
        )
        evicted_slots = [slot for slot in msg_slots if slot.tier == "evicted"]
        kept_slots = [slot for slot in msg_slots if slot.tier != "evicted"]

        # Count inline [图片：...] placeholders across all text parts of this message.
        inline_placeholder_count = 0
        for part in content:
            if _msg_attr(part, "type") == "text":
                part_text = _msg_attr(part, "text")
                if isinstance(part_text, str) and "图片" in part_text:
                    inline_placeholder_count += len(_INLINE_IMAGE_PLACEHOLDER_RE.findall(part_text))

        new_parts: list[Any] = []
        msg_changed = False
        inline_cursor = 0

        for part_index, part in enumerate(content):
            slot = slot_by_part_index.get(part_index)
            if slot is not None:
                if slot.tier == "evicted":
                    # Evicted: remove image part without loading or touching PIL!
                    msg_changed = True
                    continue
                (
                    materialized_url,
                    out_w,
                    out_h,
                    out_bytes,
                    did_downscale,
                    did_encode,
                    did_lazy,
                ) = _materialize_retained_image(
                    url=slot.url,
                    placeholder=slot.placeholder,
                    max_edge=slot.max_edge,
                    use_cache=use_cache,
                )
                if did_downscale:
                    pil_downscale_calls += 1
                if did_encode:
                    pil_encode_calls += 1
                if did_lazy:
                    lazy_loads_performed += 1
                output_image_bytes += out_bytes
                estimated_tokens_after += estimate_visual_tokens(out_w, out_h)

                if slot.placeholder is not None or materialized_url != slot.url:
                    image_id = slot.placeholder.image_id if slot.placeholder is not None else None
                    new_parts.append(_make_image_part(message, part, materialized_url, image_id=image_id))
                    msg_changed = True
                else:
                    new_parts.append(part)
                continue

            if resolved_policy.enabled and kept_slots and _msg_attr(part, "type") == "text":
                part_text = _msg_attr(part, "text")
                if isinstance(part_text, str) and "图片" in part_text:
                    local_matches = len(_INLINE_IMAGE_PLACEHOLDER_RE.findall(part_text))
                    if local_matches:
                        local_keep = frozenset(
                            local_idx
                            for local_idx in range(local_matches)
                            if (inline_cursor + local_idx) in evicted_slot_indices
                            or (inline_cursor + local_idx) >= len(msg_slots)
                        )
                        inline_cursor += local_matches
                        cleaned_text, stripped_here = strip_redundant_image_captions(
                            part_text, keep_indices=local_keep,
                        )
                        if stripped_here:
                            captions_stripped += stripped_here
                            msg_changed = True
                            if cleaned_text:
                                new_parts.append(_clone_part_with_text(part, cleaned_text))
                            continue
            new_parts.append(part)

        # Ensure every evicted image has a lossless text description on the wire.
        if evicted_slots:
            retained_inline_for_evicted = sum(
                1 for idx in range(inline_placeholder_count) if idx in evicted_slot_indices
            )
            if retained_inline_for_evicted >= len(evicted_slots):
                captions_restored += len(evicted_slots)
            else:
                captions_restored += retained_inline_for_evicted
                missing_slots = [
                    slot
                    for slot in evicted_slots
                    if slot.slot_in_message >= inline_placeholder_count
                ]
                if not missing_slots:
                    missing_slots = evicted_slots[retained_inline_for_evicted:]
                restored_lines = [format_evicted_image_caption(slot.description) for slot in missing_slots]
                if restored_lines:
                    restored_block = "\n".join(restored_lines)
                    captions_restored += len(restored_lines)
                    merged = False
                    for idx in range(len(new_parts) - 1, -1, -1):
                        if _msg_attr(new_parts[idx], "type") == "text":
                            existing_text = str(_msg_attr(new_parts[idx], "text") or "")
                            combined = f"{existing_text}\n{restored_block}" if existing_text.strip() else restored_block
                            new_parts[idx] = _clone_part_with_text(new_parts[idx], combined)
                            merged = True
                            break
                    if not merged:
                        new_parts.insert(0, _make_text_part(message, restored_block))
                    msg_changed = True

        if not new_parts:
            fallback_text = (
                "\n".join(format_evicted_image_caption(s.description) for s in evicted_slots)
                if evicted_slots
                else "[图片]"
            )
            new_parts.append(_make_text_part(message, fallback_text))
            msg_changed = True

        if msg_changed:
            projected[msg_index] = _clone_message_content(message, new_parts)
            any_changed = True

    stats = LayeredImageBudgetStats(
        total_images=total_images,
        hd_images=hd_count,
        thumbnail_images=thumb_count,
        evicted_images=evicted_count,
        captions_stripped=captions_stripped,
        captions_restored=captions_restored,
        pil_downscale_calls=pil_downscale_calls,
        pil_encode_calls=pil_encode_calls,
        evicted_pil_encode_calls=0,
        lazy_loads_performed=lazy_loads_performed,
        lazy_loads_skipped=lazy_loads_skipped,
        output_image_bytes=output_image_bytes,
        estimated_tokens_after=estimated_tokens_after,
        changed=any_changed,
    )
    return projected, stats
