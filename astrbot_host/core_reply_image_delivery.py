"""Track delivery of the native generated images offered to this turn."""

import asyncio
from collections.abc import Mapping
import logging
from pathlib import Path

from astrbot.core.message.components import Image, Plain
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.text_processing import strip_internal_expression_protocol
from companion_v2.foundation.refs import ScopeKind
from .core_reply import CORE_REPLY_CONTEXT_EXTRA


logger = logging.getLogger(__name__)
_MAX_FALLBACK_IMAGES_HARD_CAP = 20


def _is_private_single_recipient(context, *, allow_missing_audience: bool = False) -> bool:
    scope = getattr(context, "scope", None)
    if getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return False
    audience = getattr(context, "audience", None)
    actor = getattr(context, "actor", None)
    if audience is None and actor is None:
        return bool(allow_missing_audience)
    if audience is None or actor is None:
        return False
    subject = getattr(actor, "subject", None)
    if subject is None:
        return False
    return getattr(audience, "recipients", None) == (subject,)


def _is_explicit_text_only_turn(original, *, command=None, turn_intent_bundle=None) -> bool:
    """Return True only when an authoritative Laya ``text_only`` verdict applies
    without an explicit ``/`` slash image command override."""
    command_is_image = getattr(command, "intent", None) in {"image_generate", "image_edit"}
    text = getattr(original, "text", "")
    explicit_slash = command_is_image and (
        bool(getattr(command, "is_slash", False))
        or (isinstance(text, str) and text.lstrip().startswith("/"))
    )
    if explicit_slash:
        return False
    from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle

    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    return bool(
        bundle is not None
        and bundle.is_laya_bundle
        and bundle.has_head("media_request")
        and bundle.media_request == "text_only"
    )


def _read_image_output_settings_sync(application, context):
    from companion_v2.conversation.media import output_settings

    runtime = getattr(application, "runtime", None)
    try:
        return output_settings.effective_settings(runtime, context), None
    except Exception as error:
        if runtime is None:
            return dict(output_settings.DEFAULTS), None
        return None, f"settings_unavailable:{type(error).__name__}"


async def _read_image_output_settings_async(application, context):
    if getattr(application, "runtime", None) is None:
        return _read_image_output_settings_sync(application, context)
    return await asyncio.to_thread(_read_image_output_settings_sync, application, context)


def _check_image_permission_sync(application, context, settings) -> str | None:
    from companion_v2.conversation.media import output_settings

    runtime = getattr(application, "runtime", None)
    try:
        denial = output_settings.image_request_denial(runtime, context, settings)
    except Exception as error:
        return f"permission_check_failed:{type(error).__name__}"
    return denial[0] if denial is not None else None


async def _check_image_permission_async(application, context, settings) -> str | None:
    if getattr(application, "runtime", None) is None:
        return _check_image_permission_sync(application, context, settings)
    return await asyncio.to_thread(_check_image_permission_sync, application, context, settings)


def _read_settings_and_permission_sync(application, context, settings=None):
    settings_err = None
    if settings is None:
        settings, settings_err = _read_image_output_settings_sync(application, context)
    if settings is None:
        return None, settings_err, None
    return settings, None, _check_image_permission_sync(application, context, settings)


def _fallback_abort_reason(core) -> str | None:
    if not isinstance(core, Mapping):
        return None
    for flag in (
        "recall_aborted",
        "soft_barge_in_aborted",
        "silent_suppressed",
        "reply_interrupted",
        "denial_notified",
        "_text_presentation_removed",
    ):
        if core.get(flag):
            return flag
    from .core_reply import private_reply_interrupted

    if isinstance(core, dict):
        signal = core.get("_private_input_signal")
        if signal is not None and signal.is_set() and "send_returns" not in core:
            core["send_returns"] = 0
        if private_reply_interrupted(core, has_media=True):
            return "reply_interrupted"
    if (core.get("group_participation") or {}).get("mode") == "skip":
        return "group_participation_skipped"
    if getattr(core.get("functional_command"), "intent", None) == "manage_native":
        return "manage_native"
    return None


def _resolve_fallback_cap(settings) -> int:
    from companion_v2.conversation.media.output_settings import DEFAULT_MAX_CALLS_PER_TURN

    raw = settings.get("max_calls_per_turn", DEFAULT_MAX_CALLS_PER_TURN)
    if raw == -1:
        return _MAX_FALLBACK_IMAGES_HARD_CAP
    if type(raw) is int and raw > 0:
        return min(raw, _MAX_FALLBACK_IMAGES_HARD_CAP)
    return DEFAULT_MAX_CALLS_PER_TURN


def _collect_pending_fallback_candidates(delivery, *, limit: int, excluded_artifacts=()):
    seen_paths: set[str] = set()
    excluded = {aid for aid in (excluded_artifacts or ()) if aid}
    seen_artifacts: set[str] = set(delivery.get("returned_artifacts") or ()) | set(
        delivery.get("fallback_sent_artifacts") or ()
    )
    seen_locators = set(delivery.get("fallback_sent_locators") or ())
    cached_artifacts = delivery.get("cached_artifacts") or {}
    valid = []
    missing_count = 0
    skipped_failed_count = 0
    for locators, status in list(delivery.get("cached", {}).items()):
        if status != "pending" or locators in seen_locators:
            continue
        artifact_id = cached_artifacts.get(locators)
        if artifact_id and artifact_id in excluded:
            skipped_failed_count += 1
            continue
        raw_path = locators[0] if isinstance(locators, tuple) and locators else ""
        if not raw_path:
            missing_count += 1
            continue
        path = Path(raw_path).resolve(strict=False)
        normalized = str(path)
        if normalized in seen_paths:
            continue
        if artifact_id and artifact_id in seen_artifacts:
            continue
        try:
            if not path.is_file() or path.stat().st_size <= 0:
                missing_count += 1
                continue
        except OSError:
            missing_count += 1
            continue
        valid.append((locators, path, artifact_id))
        seen_paths.add(normalized)
        seen_locators.add(locators)
        if artifact_id:
            seen_artifacts.add(artifact_id)
    selected = valid[:limit]
    dropped_by_cap = max(0, len(valid) - len(selected))
    return selected, missing_count, dropped_by_cap, skipped_failed_count


def _offer_precheck_passes(session, artifact_ids) -> bool:
    if not artifact_ids:
        return False
    allow_missing_audience = getattr(getattr(session, "application", None), "runtime", None) is None
    if not _is_private_single_recipient(
        getattr(session, "context", None),
        allow_missing_audience=allow_missing_audience,
    ):
        return False
    state = getattr(session, "state", None)
    prepared = getattr(session, "prepared", None)
    command = state.get("functional_command") if isinstance(state, Mapping) else None
    if getattr(command, "intent", None) == "manage_native":
        return False
    original = prepared.get("native_input") if isinstance(prepared, Mapping) else None
    bundle = prepared.get("laya_turn_bundle") if isinstance(prepared, Mapping) else None
    if _is_explicit_text_only_turn(original, command=command, turn_intent_bundle=bundle):
        return False
    return True


def _finalize_offer_generated_images(
    session, tool_name, call_id, artifact_ids, *, settings, settings_err, denial_code
):
    if settings is None:
        logger.info(
            "[CompanionV2][image] stage=offer_skipped reason=%s tool=%s",
            settings_err or "settings_unavailable",
            tool_name,
        )
        return
    if denial_code is not None:
        logger.info(
            "[CompanionV2][image] stage=offer_skipped reason=%s tool=%s",
            denial_code,
            tool_name,
        )
        return
    delivery = _delivery_for_session(session)
    delivery["offers"][(tool_name, call_id)] = tuple(artifact_ids)


def _review_ledger_for_state(state):
    if not isinstance(state, dict):
        return None
    return state.setdefault(
        "_generated_image_review_ledger",
        {"offers": {}, "cache_calls": {}, "cached": {}, "submitted_artifacts": set()},
    )


def _record_review_offer(session, tool_name, call_id, artifact_ids):
    if not artifact_ids:
        return
    ledger = _review_ledger_for_state(getattr(session, "state", None))
    if ledger is not None:
        ledger["offers"][(tool_name, call_id)] = tuple(str(a) for a in artifact_ids if a)


def offer_generated_images(session, tool_name, call_id, artifact_ids, *, settings=None, denial_code=None):
    _record_review_offer(session, tool_name, call_id, artifact_ids)
    if not _offer_precheck_passes(session, artifact_ids):
        return
    application = getattr(session, "application", None)
    context = getattr(session, "context", None)
    settings_err = None
    if settings is None:
        settings, settings_err = _read_image_output_settings_sync(application, context)
    if settings is not None and denial_code is None:
        denial_code = _check_image_permission_sync(application, context, settings)
    _finalize_offer_generated_images(
        session,
        tool_name,
        call_id,
        artifact_ids,
        settings=settings,
        settings_err=settings_err,
        denial_code=denial_code,
    )


async def offer_generated_images_async(session, tool_name, call_id, artifact_ids, *, settings=None):
    _record_review_offer(session, tool_name, call_id, artifact_ids)
    if not _offer_precheck_passes(session, artifact_ids):
        return
    application = getattr(session, "application", None)
    context = getattr(session, "context", None)
    if getattr(application, "runtime", None) is not None:
        resolved_settings, settings_err, denial_code = await asyncio.to_thread(
            _read_settings_and_permission_sync, application, context, settings
        )
    else:
        resolved_settings, settings_err, denial_code = _read_settings_and_permission_sync(
            application, context, settings
        )
    _finalize_offer_generated_images(
        session,
        tool_name,
        call_id,
        artifact_ids,
        settings=resolved_settings,
        settings_err=settings_err,
        denial_code=denial_code,
    )


def _delivery_for_session(session):
    return session.state.setdefault("_generated_image_delivery", {
        "application": session.application, "context": session.context,
        "offers": {}, "cached": {}, "cache_calls": {}, "cached_artifacts": {},
        "returned_artifacts": set(), "published_artifacts": set(), "pushed_artifacts": set(),
        "fallback_sent_artifacts": set(), "fallback_sent_locators": set(),
    })


def record_auto_generated_images(session, artifact_ids, delivered_indices):
    delivered = [str(artifact_ids[index]) for index in delivered_indices if artifact_ids[index]]
    if delivered:
        ledger = _review_ledger_for_state(getattr(session, "state", None))
        if ledger is not None:
            ledger["submitted_artifacts"].update(delivered)
    if _is_private_single_recipient(getattr(session, "context", None)):
        _delivery_for_session(session)["returned_artifacts"].update(
            artifact_ids[index] for index in delivered_indices
        )


def _lookup_offer_artifacts(offers, tool_name: str, call_id):
    """Look up offered artifacts by (tool_name, call_id), falling back to a unique call_id match."""
    key = (tool_name, call_id)
    artifacts = offers.get(key)
    if artifacts:
        return key, artifacts
    if not call_id:
        return key, None
    matches = [
        (offer_key, offer_arts)
        for offer_key, offer_arts in offers.items()
        if isinstance(offer_key, tuple) and len(offer_key) == 2 and offer_key[1] == call_id and offer_arts
    ]
    if len(matches) == 1:
        return matches[0]
    return key, None


def observe_generated_image_cache(event, cached_image):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return
    delivery = core.get("_generated_image_delivery")
    ledger = core.get("_generated_image_review_ledger")
    has_delivery = isinstance(delivery, dict) and bool(delivery.get("offers"))
    has_ledger = isinstance(ledger, dict) and bool(ledger.get("offers"))
    if not has_delivery and not has_ledger:
        return
    tool_name = getattr(cached_image, "tool_name", None)
    tool_call_id = getattr(cached_image, "tool_call_id", None)
    if not isinstance(tool_name, str) or not tool_name:
        return
    key, artifacts = (
        _lookup_offer_artifacts(delivery["offers"], tool_name, tool_call_id)
        if has_delivery
        else (None, None)
    )
    rev_key, review_artifacts = (
        _lookup_offer_artifacts(ledger["offers"], tool_name, tool_call_id)
        if has_ledger
        else (None, None)
    )
    if not artifacts and not review_artifacts:
        return
    raw_file_path = getattr(cached_image, "file_path", None)
    if not isinstance(raw_file_path, (str, Path)) or not str(raw_file_path).strip():
        return
    path = Path(raw_file_path).resolve()
    locators = str(path), path.as_uri()

    if has_delivery and artifacts and locators not in delivery["cached"]:
        seen = delivery.setdefault("cache_calls", {}).setdefault(key, [])
        if len(seen) < len(artifacts) and (isinstance(artifacts, tuple) or len(artifacts) == 1):
            delivery.setdefault("cached_artifacts", {})[locators] = tuple(artifacts)[len(seen)]
        seen.append(locators)
        delivery["cached"][locators] = "pending"

    if has_ledger and review_artifacts:
        from .core_reply_media import normalize_media_locator

        seen_rev = ledger.setdefault("cache_calls", {}).setdefault(rev_key, [])
        if locators not in seen_rev:
            idx = len(seen_rev)
            art_id = (
                tuple(review_artifacts)[idx]
                if idx < len(review_artifacts)
                else tuple(review_artifacts)[-1]
            )
            seen_rev.append(locators)
            for raw_loc in locators:
                norm = normalize_media_locator(raw_loc)
                if norm:
                    ledger["cached"][norm] = str(art_id)
                ledger["cached"][raw_loc] = str(art_id)


def observe_generated_image_publication(session, arguments):
    published = {str(item) for item in (arguments.get("image_ids") or ()) if item}
    if not published:
        return
    state = getattr(session, "state", None)
    if not isinstance(state, dict):
        return
    delivery = state.get("_generated_image_delivery")
    if isinstance(delivery, dict):
        offered_all = {
            str(artifact)
            for artifacts in delivery["offers"].values()
            for artifact in (artifacts or ())
            if artifact
        }
        matched = published.intersection(offered_all)
        if matched:
            delivery["publication_attempted"] = True
            delivery.setdefault("published_artifacts", set()).update(matched)
    ledger = state.get("_generated_image_review_ledger")
    if isinstance(ledger, dict):
        offered_rev = {
            str(artifact)
            for artifacts in ledger["offers"].values()
            for artifact in (artifacts or ())
            if artifact
        }
        matched_rev = published.intersection(offered_rev)
        if matched_rev:
            ledger.setdefault("submitted_artifacts", set()).update(matched_rev)


def observe_generated_image_send(delivery, message, outcome, *, state=None) -> bool:
    ledger = state.get("_generated_image_review_ledger") if isinstance(state, dict) else None
    if delivery is None and not isinstance(ledger, dict):
        return False
    from .core_reply_media import normalize_media_locator

    locations: set[str] = set()
    for part in getattr(message, "chain", ()):
        if not isinstance(part, Image):
            continue
        for attr in ("path", "file", "url"):
            location = getattr(part, attr, None)
            if isinstance(location, str) and location:
                locations.add(location)
                norm = normalize_media_locator(location)
                if norm:
                    locations.add(norm)
    if not locations:
        return False
    matched = False
    if isinstance(delivery, dict):
        for locators, previous in delivery["cached"].items():
            if previous == "returned":
                continue
            cached_keys = set(locators)
            for loc in locators:
                norm = normalize_media_locator(loc)
                if norm:
                    cached_keys.add(norm)
            if locations.intersection(cached_keys):
                matched = True
                delivery["cached"][locators] = outcome
                if outcome == "returned":
                    artifact = delivery.get("cached_artifacts", {}).get(locators)
                    if artifact:
                        delivery.setdefault("returned_artifacts", set()).add(artifact)
    if isinstance(ledger, dict):
        cached_map = ledger.get("cached") or {}
        submitted = ledger.setdefault("submitted_artifacts", set())
        for loc in locations:
            art_id = cached_map.get(loc)
            if art_id:
                if outcome in {"returned", "ambiguous_ack"}:
                    if str(art_id) not in submitted:
                        matched = True
                    submitted.add(str(art_id))
                else:
                    matched = True
    return matched


async def remember_returned_generated_images(event):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    delivery = core.get("_generated_image_delivery") if isinstance(core, dict) else None
    if not delivery or core.get("recall_aborted"):
        return
    prepared = core.get("prepared") if isinstance(core, dict) else None
    decision = (
        prepared.get("group_capability_decision")
        if isinstance(prepared, Mapping)
        else None
    )
    if decision is None:
        from .group_scope_resolver import get_frozen_group_decision
        decision = get_frozen_group_decision(event)
    if decision is not None:
        from companion_v2.conversation.group_scope_policy import NonWhitelistedMemoryMode
        if (
            not getattr(decision, "persist_in_group_directory", True)
            or (
                getattr(decision, "is_admin_bypass", False)
                and getattr(decision, "non_whitelisted_memory_mode", None)
                is NonWhitelistedMemoryMode.READ_ONLY_ISOLATED
            )
        ):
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


async def _try_auto_fallback_pending_images(event, core, delivery, *, event_ref: str) -> tuple[str, str]:
    """Safely auto-deliver pending cached images at the end of a private turn."""
    if delivery.get("fallback_attempted"):
        return "not_sent", "already_attempted"
    if core.get("send_unknown"):
        return "unknown", "prior_send_unknown"
    prepared = core.get("prepared")
    if isinstance(prepared, Mapping):
        channel = prepared.get("channel")
        if channel not in (None, "", "private"):
            return "not_sent", "non_private_channel"
    context = delivery.get("context") or (prepared.get("context") if isinstance(prepared, Mapping) else None)
    if not _is_private_single_recipient(context):
        return "not_sent", "non_private_recipient"
    abort_reason = _fallback_abort_reason(core)
    if abort_reason is not None:
        return "suppressed", abort_reason
    auto_send_failed = {aid for aid in (core.get("_auto_send_failed_artifacts") or ()) if aid}
    if auto_send_failed:
        cached_artifacts = delivery.get("cached_artifacts") or {}
        pending_locators = [loc for loc, st in delivery.get("cached", {}).items() if st == "pending"]
        if pending_locators and all(cached_artifacts.get(loc) in auto_send_failed for loc in pending_locators):
            return "failed", "prior_auto_send_failed"
    original = prepared.get("native_input") if isinstance(prepared, Mapping) else None
    bundle = prepared.get("laya_turn_bundle") if isinstance(prepared, Mapping) else None
    command = core.get("functional_command")
    if _is_explicit_text_only_turn(original, command=command, turn_intent_bundle=bundle):
        return "not_sent", "text_only_turn"

    application = core.get("application") or delivery.get("application")
    settings, settings_err = await _read_image_output_settings_async(application, context)
    if settings is None:
        logger.warning(
            "[CompanionV2][image] stage=delivery_fallback event_ref=%s outcome=skipped reason=%s",
            event_ref,
            settings_err or "settings_unavailable",
        )
        return "not_sent", settings_err or "settings_unavailable"
    if not settings.get("pending_image_auto_fallback", True):
        return "not_sent", "fallback_disabled"
    denial_code = await _check_image_permission_async(application, context, settings)
    if denial_code is not None:
        return "not_sent", denial_code

    send_fn = core.get("_original_send") or getattr(event, "send", None)
    if not callable(send_fn):
        return "not_sent", "send_unavailable"

    cap = _resolve_fallback_cap(settings)
    selected, missing_count, dropped_by_cap, skipped_failed_count = await asyncio.to_thread(
        _collect_pending_fallback_candidates,
        delivery,
        limit=cap,
        excluded_artifacts=auto_send_failed,
    )
    if not selected:
        if skipped_failed_count > 0 and missing_count == 0:
            return "failed", "prior_auto_send_failed"
        if missing_count > 0:
            return "cache_unavailable", "cache_file_missing"
        return "not_sent", "no_eligible_pending"
    if dropped_by_cap > 0:
        logger.info(
            "[CompanionV2][image] stage=delivery_fallback event_ref=%s capped_count=%d dropped=%d",
            event_ref,
            len(selected),
            dropped_by_cap,
        )

    from .core_reply import assert_core_reply_connection
    from .core_reply_idempotency import record_core_reply_delivery

    authorize_delivery = core.get("_authorize_delivery")
    try:
        if callable(authorize_delivery):
            await authorize_delivery()
        assert_core_reply_connection(event)
    except Exception as error:
        logger.warning(
            "[CompanionV2][image] stage=delivery_fallback event_ref=%s outcome=denied error_type=%s",
            event_ref,
            type(error).__name__,
        )
        return "not_sent", f"authorize_failed:{type(error).__name__}"

    abort_reason = _fallback_abort_reason(core)
    if abort_reason is not None:
        return "suppressed", abort_reason

    pace_qq = core.get("_pace_qq_send")
    if callable(pace_qq):
        await pace_qq(current_has_record=False)
        abort_reason = _fallback_abort_reason(core)
        if abort_reason is not None:
            return "suppressed", abort_reason

    if (
        delivery.get("reported")
        or delivery.get("fallback_attempted")
        or delivery.get("publication_attempted")
        or delivery.get("returned_artifacts")
    ):
        return "fallback_sent", "already_handled"
    if core.get("send_unknown"):
        return "unknown", "prior_send_unknown"

    outbound = MessageChain(chain=[Image.fromFileSystem(str(path)) for _loc, path, _art in selected])
    delivery["fallback_attempted"] = True
    if "send_attempts" in core:
        core["send_attempts"] += 1
    observe_generated_image_send(delivery, outbound, "started")
    for locators, _path, _artifact in selected:
        if delivery["cached"].get(locators) != "returned":
            delivery["cached"][locators] = "started"

    try:
        send_result = await send_fn(outbound)
    except Exception as error:
        from .core_reply import is_ambiguous_onebot_send_error, is_definite_platform_rejection
        if is_definite_platform_rejection(error):
            if "send_failed" in core:
                core["send_failed"] += 1
            observe_generated_image_send(delivery, outbound, "failed")
            for locators, _path, _artifact in selected:
                if delivery["cached"].get(locators) != "returned":
                    delivery["cached"][locators] = "failed"
            logger.warning(
                "[CompanionV2][image] stage=delivery_fallback event_ref=%s outcome=failed error_type=%s",
                event_ref,
                type(error).__name__,
            )
            return "failed", f"send_rejected:{type(error).__name__}"
        if is_ambiguous_onebot_send_error(error):
            core["send_ambiguous_ack"] = core.get("send_ambiguous_ack", 0) + 1
            observe_generated_image_send(delivery, outbound, "ambiguous_ack")
            for locators, _path, _artifact in selected:
                if delivery["cached"].get(locators) != "returned":
                    delivery["cached"][locators] = "ambiguous_ack"
            record_qq = core.get("_record_qq_send")
            if callable(record_qq):
                try:
                    record_qq(None, had_record=False)
                except TypeError:
                    record_qq()
            delivery["reported"] = True
            logger.warning(
                "[CompanionV2][image] stage=delivery_fallback event_ref=%s outcome=ambiguous_ack error_type=%s",
                event_ref,
                type(error).__name__,
            )
            return "ambiguous_ack", f"send_ambiguous_ack:{type(error).__name__}"
        if "send_unknown" in core:
            core["send_unknown"] += 1
        observe_generated_image_send(delivery, outbound, "unknown")
        for locators, _path, _artifact in selected:
            if delivery["cached"].get(locators) != "returned":
                delivery["cached"][locators] = "unknown"
        logger.warning(
            "[CompanionV2][image] stage=delivery_fallback event_ref=%s outcome=unknown error_type=%s",
            event_ref,
            type(error).__name__,
        )
        return "unknown", f"send_exception:{type(error).__name__}"
    except BaseException:
        if "send_unknown" in core:
            core["send_unknown"] += 1
        observe_generated_image_send(delivery, outbound, "unknown")
        for locators, _path, _artifact in selected:
            if delivery["cached"].get(locators) != "returned":
                delivery["cached"][locators] = "unknown"
        raise

    if send_result is False:
        if "send_failed" in core:
            core["send_failed"] += 1
        observe_generated_image_send(delivery, outbound, "failed")
        for locators, _path, _artifact in selected:
            if delivery["cached"].get(locators) != "returned":
                delivery["cached"][locators] = "failed"
        logger.warning(
            "[CompanionV2][image] stage=delivery_fallback event_ref=%s outcome=failed",
            event_ref,
        )
        return "failed", "platform_rejected"

    record_qq = core.get("_record_qq_send")
    if callable(record_qq):
        record_qq(had_record=False)
    record_core_reply_delivery(event, outbound)
    if "send_returns" in core:
        core["send_returns"] += 1
    observe_generated_image_send(delivery, outbound, "returned")
    sent_locators = delivery.setdefault("fallback_sent_locators", set())
    sent_artifacts = delivery.setdefault("fallback_sent_artifacts", set())
    returned_artifacts = delivery.setdefault("returned_artifacts", set())
    for locators, _path, artifact_id in selected:
        delivery["cached"][locators] = "returned"
        sent_locators.add(locators)
        if artifact_id:
            returned_artifacts.add(artifact_id)
            sent_artifacts.add(artifact_id)
    delivery["fallback_delivered"] = True
    delivery["reported"] = True
    await remember_returned_generated_images(event)
    logger.info(
        "[CompanionV2][image] stage=delivery event_ref=%s state=fallback_sent count=%d",
        event_ref,
        len(selected),
    )
    return "fallback_sent", "ok"


async def complete_generated_image_delivery(event, response, *, runner):
    """Auto-deliver eligible private pending images or surface a clear status notice."""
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
    event_ref = (core.get("prepared") or {}).get("event_ref", "unknown")
    reason = "direct"
    if (
        "ambiguous_ack" in outcomes
        and not ({"unknown", "started"} & outcomes)
        and not core.get("send_unknown")
    ):
        delivery["reported"] = True
        logger.info(
            "[CompanionV2][image] stage=delivery event_ref=%s state=ambiguous_ack reason=%s",
            event_ref,
            reason,
        )
        return
    if "unknown" in outcomes or "started" in outcomes or core.get("send_unknown"):
        status, notice = "unknown", "图片已生成，发送结果暂时无法确认。"
    elif "failed" in outcomes:
        status, notice = "failed", "图片已生成，但平台发送失败。"
    elif outcomes:
        fb_status, reason = await _try_auto_fallback_pending_images(event, core, delivery, event_ref=event_ref)
        if fb_status in {"fallback_sent", "ambiguous_ack"}:
            return
        if fb_status == "suppressed":
            delivery["reported"] = True
            logger.info(
                "[CompanionV2][image] stage=delivery event_ref=%s state=suppressed reason=%s",
                event_ref,
                reason,
            )
            return
        if fb_status == "unknown":
            status, notice = "unknown", "图片已生成，发送结果暂时无法确认。"
        elif fb_status == "failed":
            status, notice = "failed", "图片已生成，但平台发送失败。"
        elif fb_status == "cache_unavailable":
            status, notice = "cache_unavailable", "图片已生成，但宿主没有返回可投递的图片。"
        else:
            status, notice = "not_sent", "图片已生成，但这轮没有发送。"
    else:
        status, notice = "cache_unavailable", "图片已生成，但宿主没有返回可投递的图片。"
    delivery["reported"] = True
    logger.info(
        "[CompanionV2][image] stage=delivery event_ref=%s state=%s reason=%s",
        event_ref,
        status,
        reason,
    )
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
