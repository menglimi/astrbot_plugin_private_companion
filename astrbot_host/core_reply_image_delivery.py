"""Track delivery of the native generated images offered to this turn."""

import asyncio
import logging
from pathlib import Path

from astrbot.core.message.components import Image, Plain
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.text_processing import strip_internal_expression_protocol
from companion_v2.foundation.refs import ScopeKind
from .core_reply import CORE_REPLY_CONTEXT_EXTRA


logger = logging.getLogger(__name__)


def offer_generated_images(session, tool_name, call_id, artifact_ids):
    if (session.context.scope.kind is not ScopeKind.PRIVATE
            or session.context.audience.recipients != (session.context.actor.subject,)):
        return
    original = session.prepared.get("native_input")
    command = session.state.get("functional_command")
    bundle = session.prepared.get("laya_turn_bundle")
    from .core_reply_image_prompt import is_effective_image_request
    if not is_effective_image_request(
        getattr(original, "text", ""),
        command=command,
        has_images=bool(getattr(original, "images", ())),
        turn_intent_bundle=bundle,
    ):
        return
    delivery = _delivery_for_session(session)
    delivery["offers"][(tool_name, call_id)] = tuple(artifact_ids)


def _delivery_for_session(session):
    return session.state.setdefault("_generated_image_delivery", {
        "application": session.application, "context": session.context,
        "offers": {}, "cached": {}, "cache_calls": {}, "cached_artifacts": {},
        "returned_artifacts": set(), "pushed_artifacts": set(),
    })


def record_auto_generated_images(session, artifact_ids, delivered_indices):
    if (session.context.scope.kind is ScopeKind.PRIVATE
            and session.context.audience.recipients == (session.context.actor.subject,)):
        _delivery_for_session(session)["returned_artifacts"].update(
            artifact_ids[index] for index in delivered_indices
        )


def observe_generated_image_cache(event, cached_image):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    delivery = core.get("_generated_image_delivery") if isinstance(core, dict) else None
    if delivery is None:
        return
    key = (cached_image.tool_name, cached_image.tool_call_id)
    artifacts = delivery["offers"].get(key)
    if not artifacts:
        return
    path = Path(cached_image.file_path).resolve()
    locators = str(path), path.as_uri()
    if locators in delivery["cached"]:
        return
    seen = delivery.setdefault("cache_calls", {}).setdefault(key, [])
    if len(seen) < len(artifacts) and (isinstance(artifacts, tuple) or len(artifacts) == 1):
        delivery.setdefault("cached_artifacts", {})[locators] = tuple(artifacts)[len(seen)]
    seen.append(locators)
    delivery["cached"][locators] = "pending"


def observe_generated_image_publication(session, arguments):
    delivery = session.state.get("_generated_image_delivery")
    if delivery is not None:
        published = set(arguments.get("image_ids") or ())
        if any(published.intersection(artifacts) for artifacts in delivery["offers"].values()):
            delivery["publication_attempted"] = True


def observe_generated_image_send(delivery, message, outcome):
    if delivery is None:
        return
    locations = {location for part in getattr(message, "chain", ()) if isinstance(part, Image)
                 for location in (part.path, part.file) if location}
    for locators, previous in delivery["cached"].items():
        if previous != "returned" and locations.intersection(locators):
            delivery["cached"][locators] = outcome
            if outcome == "returned":
                artifact = delivery.get("cached_artifacts", {}).get(locators)
                if artifact:
                    delivery.setdefault("returned_artifacts", set()).add(artifact)


async def remember_returned_generated_images(event):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    delivery = core.get("_generated_image_delivery") if isinstance(core, dict) else None
    if not delivery or core.get("recall_aborted"):
        return
    caption = delivery.get("caption")
    if not caption or not delivery.get("returned_artifacts"):
        return
    pushed = delivery.setdefault("pushed_artifacts", set())
    pending = delivery["returned_artifacts"] - pushed
    if not pending:
        return
    from .external_memory import push_generated_photo_memory

    try:
        async with asyncio.timeout(1.5):
            for artifact_id in sorted(pending):
                if artifact_id in pushed:
                    continue
                pushed.add(artifact_id)
                await push_generated_photo_memory(
                    core.get("application") or delivery["application"], delivery["context"],
                    artifact_id=artifact_id, caption=caption,
                )
                from .extension_bus import extension_bus_for
                bus = (
                    extension_bus_for(core.get("astrbot_context"))
                    or extension_bus_for(core.get("application") or delivery["application"])
                )
                if bus is not None and bus.events.has_subscribers("media.generated"):
                    ctx = delivery.get("context")
                    scope_kind = (
                        "group"
                        if getattr(getattr(ctx, "scope", None), "kind", None) is ScopeKind.GROUP
                        else "private"
                    )
                    role_id = str(
                        getattr(getattr(getattr(ctx, "role_binding", None), "role", None), "subject_id", "") or ""
                    ).strip()
                    resolved_file_path = ""
                    for locators, cached_art_id in (delivery.get("cached_artifacts") or {}).items():
                        if str(cached_art_id) == str(artifact_id) and isinstance(locators, tuple) and locators:
                            resolved_file_path = str(locators[0] or "")
                            break
                    media_payload = {
                        "kind": "image",
                        "artifact_id": str(artifact_id),
                        "caption": str(caption or "")[:200],
                        "context_key": getattr(ctx, "key", ""),
                        "scope_kind": scope_kind,
                        "role_id": role_id,
                    }
                    if resolved_file_path:
                        media_payload["file_path"] = resolved_file_path
                        media_payload["thumb_ref"] = resolved_file_path
                    bus.emit_event_nowait("media.generated", media_payload)
    except Exception as error:
        logger.debug("[CompanionV2] 照片记忆暂不可用 error_type=%s", type(error).__name__)


async def complete_generated_image_delivery(event, response, *, runner):
    """Keep a missed image send visible without treating an uncertain send as replayable."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    delivery = core.get("_generated_image_delivery") if isinstance(core, dict) else None
    if (not delivery or getattr(response, "role", None) != "assistant" or getattr(response, "tools_call_name", ())
            or event.is_stopped() or getattr(runner, "was_aborted", lambda: False)()):
        return
    delivery["caption"] = strip_internal_expression_protocol(str(getattr(response, "completion_text", "") or "")).strip()
    await remember_returned_generated_images(event)
    if delivery.get("reported") or delivery.get("publication_attempted") or delivery.get("returned_artifacts"):
        return
    result = getattr(response, "result_chain", None)
    if any(isinstance(part, Image) for part in getattr(result, "chain", ())):
        return
    outcomes = set(delivery["cached"].values())
    if "returned" in outcomes:
        return
    if "unknown" in outcomes or "started" in outcomes:
        status, notice = "unknown", "图片已生成，发送结果暂时无法确认。"
    elif "failed" in outcomes:
        status, notice = "failed", "图片已生成，但平台发送失败。"
    elif outcomes:
        status, notice = "not_sent", "图片已生成，但这轮没有发送。"
    else:
        status, notice = "cache_unavailable", "图片已生成，但宿主没有返回可投递的图片。"
    delivery["reported"] = True
    logger.info("[CompanionV2][image] stage=delivery event_ref=%s state=%s",
                (core.get("prepared") or {}).get("event_ref", "unknown"), status)
    if getattr(runner, "streaming", False):
        # A native stream can already be showing the caption. Send only the notice.
        try:
            await event.send(MessageChain().message(notice))
        except Exception as error:
            logger.warning("[CompanionV2] 图片投递状态提醒发送失败 error_type=%s", type(error).__name__)
    elif result is not None:
        result.chain.append(Plain(text=("\n\n" if response.completion_text else "") + notice))
    else:
        text = response.completion_text or ""
        response.completion_text = "\n\n".join(part for part in (text, notice) if part)
