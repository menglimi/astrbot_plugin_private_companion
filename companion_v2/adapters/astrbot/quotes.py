"""One bounded, peer-directed OneBot history read, without importing the SDK."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from companion_v2.conversation.forwards.models import ForwardIntakePolicy
from companion_v2.conversation.quotes.models import message_number
from companion_v2.adapters.astrbot.native import NativeAudioLocator, NativeVideoLocator
from companion_v2.execution.models import TaskError

from .history import fetch_onebot_history_record, parse_signed_int
from .native import NativeImageLocator, account_number


@dataclass(frozen=True)
class NativeQuoteLocator:
    position: int
    message_id: str


def _host_temp_image(value):
    """Whether ``value`` is an existing file inside AstrBot's own temp directory.

    AstrBot's preprocess stage downloads every inbound image and rewrites the
    component's ``url`` and ``file`` to that absolute cache path. The image
    tools must keep refusing arbitrary network-message paths, but a file the
    host itself wrote under ``<data>/temp`` is already a trusted attachment.
    Resolve before comparing so ``..`` segments and symlinks cannot escape the
    directory, and fall back to the public-URL rule whenever the host module or
    the path is unavailable.
    """
    if type(value) is not str or not value or value.startswith(("base64://", "\\\\", "//")):
        return False
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_temp_path
    except ImportError:
        return False
    try:
        path = Path(value)
        if not path.is_absolute():
            return False
        root = Path(get_astrbot_temp_path()).resolve()
        resolved = path.resolve()
        return resolved.is_file() and resolved.is_relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return False


_QQ_STICKER_SUBTYPES = frozenset({"1", "2", "3", "4", "7", "8", "9"})
_EMPTY_QQ_PROTOCOL_IDS = frozenset({"", "0", "none", "null"})


def _is_qq_sticker_subtype(value: Any) -> bool:
    if value is None or type(value) is bool:
        return False
    return str(value).strip().lower() in _QQ_STICKER_SUBTYPES


def _has_qq_emoji_protocol_id(value: Any) -> bool:
    if value is None or type(value) is bool:
        return False
    return str(value).strip().lower() not in _EMPTY_QQ_PROTOCOL_IDS


def _segment_kind_lower(part: Any) -> str:
    if part is None:
        return ""
    raw = getattr(part, "type", None)
    kind = getattr(raw, "value", getattr(raw, "name", raw))
    if isinstance(kind, str) and kind.strip():
        return kind.strip().lower()
    return type(part).__name__.strip().lower()


def is_qq_sticker_segment(part: Any, raw_part: Mapping[str, Any] | None = None) -> bool:
    """Return True when OneBot/NTQQ protocol fields mark a segment as a QQ sticker.

    Covers both static and animated QQ stickers purely via protocol fields
    (zero regex or text summary wordlists): ``Mface``/``mface`` segment type,
    QQ sticker ``sub_type`` (e.g. ``1``, never photo ``0`` or screenshot ``13``),
    or a non-empty, non-zero ``emoji_package_id`` / ``emoji_id``.
    """
    if isinstance(raw_part, Mapping):
        if str(raw_part.get("type") or "").strip().lower() == "mface":
            return True
        raw_data = raw_part.get("data")
        data = raw_data if isinstance(raw_data, Mapping) else (raw_part if "data" not in raw_part else None)
        if isinstance(data, Mapping):
            if _is_qq_sticker_subtype(data.get("sub_type")) or _is_qq_sticker_subtype(data.get("subType")):
                return True
            if _has_qq_emoji_protocol_id(data.get("emoji_package_id")) or _has_qq_emoji_protocol_id(data.get("emoji_id")):
                return True
    if part is None:
        return False
    if getattr(part, "is_sticker", False) is True:
        return True
    if _segment_kind_lower(part) == "mface":
        return True
    if _is_qq_sticker_subtype(getattr(part, "sub_type", None)) or _is_qq_sticker_subtype(getattr(part, "subType", None)):
        return True
    if _has_qq_emoji_protocol_id(getattr(part, "emoji_package_id", None)) or _has_qq_emoji_protocol_id(getattr(part, "emoji_id", None)):
        return True
    return False


def align_raw_image_segments(raw_message: Any, image_count: int) -> list[Mapping[str, Any]]:
    """Align OneBot raw ``image``/``mface`` segments with AstrBot ``Image`` components."""
    if not isinstance(raw_message, Mapping) or image_count <= 0:
        return []
    raw_segments = raw_message.get("message")
    if not isinstance(raw_segments, (list, tuple)):
        return []
    image_only = [
        seg for seg in raw_segments
        if isinstance(seg, Mapping) and str(seg.get("type") or "").strip().lower() == "image"
    ]
    if len(image_only) == image_count:
        return image_only
    visual = [
        seg for seg in raw_segments
        if isinstance(seg, Mapping) and str(seg.get("type") or "").strip().lower() in ("image", "mface")
    ]
    if len(visual) == image_count:
        return visual
    return image_only


def image_locator(position, file, url, *, is_sticker=False):
    # Inspect the protocol prefix before any path or filename operation. In
    # particular, keep base64 originals when the host also supplies a URL.
    value = file if type(file) is str and file.startswith("base64://") else url or file
    if type(value) is not str or not value:
        raise TaskError("host_image_unavailable", "image has no original host attachment")
    return NativeImageLocator(
        position,
        value,
        host_resolved=_host_temp_image(value),
        is_sticker=bool(is_sticker),
    )


def audio_locator(position, file, url):
    value = file if type(file) is str and file.startswith("base64://") else url or file
    if type(value) is not str or not value:
        raise TaskError("host_audio_unavailable", "voice has no original host attachment")
    return NativeAudioLocator(position, value)


def video_locator(position, file, url):
    value = file if type(file) is str and file.startswith("base64://") else url or file
    if type(value) is not str or not value:
        raise TaskError("host_video_unavailable", "video has no original host attachment")
    return NativeVideoLocator(position, value)


async def read_private_quote(locator, *, client, scope, reverse_api_type, image_loader, audio_loader=None,
                             video_loader=None, intake=ForwardIntakePolicy()):
    from .quote_content import capture_quote_content

    try:
        api = client._api._wsr_api
        clients = client._wsr_api_clients
        connection = clients.get(scope.account_id)
        def current():
            if (type(api) is not reverse_api_type or api._api_clients is not clients or not connection
                    or client._api._wsr_api is not api or client._wsr_api_clients is not clients
                    or clients.get(scope.account_id) is not connection):
                raise TaskError("host_quote_account_changed", "original quote account connection changed")
        current()
        # NapCat get_msg.user_id is the sender, including for outgoing messages.
        # get_friend_msg_history selects the peer separately and uses
        # getMsgsIncludeSelf. Verify the requested ID in its single result;
        # never fall back to unscoped get_msg, another account or a wider page.
        # Support both NapCat (message_seq) and SnowLuma (integer message_id).
        expected_id = message_number(locator.message_id)
        peer_int = parse_signed_int(scope.native_scope_id)
        msg_int = parse_signed_int(expected_id)
        primary_params = {
            "self_id": scope.account_id,
            "user_id": scope.native_scope_id,
            "message_seq": expected_id,
            "count": 1,
            "reverse_order": False,
            "parse_mult_msg": True,
        }
        fallback_params = {
            "self_id": scope.account_id,
            "user_id": peer_int if peer_int is not None else scope.native_scope_id,
            "message_id": msg_int if msg_int is not None else expected_id,
            "count": 1,
            "reverse_order": False,
        }

        async def _call_history(action, params):
            return await api.call_action(action, **params)

        raw, _records = await fetch_onebot_history_record(
            _call_history,
            "get_friend_msg_history",
            expected_message_id=expected_id,
            primary_params=primary_params,
            fallback_params=fallback_params,
            after_call=current,
        )
        if not isinstance(raw, dict):
            raise TaskError("host_quote_unavailable", "peer-directed history did not return one original message")
        if (raw.get("message_type") != "private" or raw.get("group_id") not in (None, "", 0, "0")
                or raw.get("sub_type", "friend") != "friend"
                or (raw.get("self_id") is not None and account_number(raw["self_id"]) != scope.account_id)
                or message_number(raw.get("message_id")) != expected_id):
            raise TaskError("host_quote_scope_mismatch", "quote is not the requested original private message")
        sender = account_number(raw.get("sender", {}).get("user_id"))
        if (sender not in (scope.native_scope_id, scope.account_id)
                or (raw.get("user_id") is not None and account_number(raw["user_id"]) != sender)
                or (sender == scope.account_id and raw.get("target_id") is not None
                    and account_number(raw["target_id"]) != scope.native_scope_id)):
            raise TaskError("host_quote_scope_mismatch", "quote sender does not belong to this private exchange")
        at = raw.get("time")
        sent_at = at if type(at) is int and 0 < at <= 253402300799 else None
        return await capture_quote_content(locator, sender, sent_at, raw.get("message"),
            current=current, image_loader=image_loader, audio_loader=audio_loader, video_loader=video_loader,
            intake=intake)
    except TaskError:
        raise
    except asyncio.TimeoutError:
        raise TaskError("host_quote_timeout", "quote preparation did not complete in time") from None
    except Exception:
        raise TaskError("host_quote_unavailable", "original private quote could not be verified") from None
