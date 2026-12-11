"""Connect model-authored reaction intent to the authorized native sender."""

import asyncio
import base64
import inspect
import logging
import math

from astrbot.core.message.components import Image, Plain
from astrbot.core.message.message_event_result import MessageChain

from companion_v2.conversation.multimodal_gate import (
    evaluate_sticker_gate,
    evaluate_sticker_turn_gate,
    resolve_gate_engine,
)
from companion_v2.conversation.trailing_meta import extract_trailing_meta
from companion_v2.conversation.voice_reply import VoiceReplyPolicy, separate_spoken
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.execution.models import TaskError
from companion_v2.expression.reactions import MAX_REVIEW_ATTEMPTS
from companion_v2.expression.reply_intent import (
    INSTRUCTION, TURN_INSTRUCTION, authored_reply_decision, extract_reply_intent,
    extract_reply_reaction_meta, reply_context_intent,
)
from .core_reply import CORE_REPLY_CONTEXT_EXTRA
from .qq_pre_reply_reaction import (
    DEFERRED_BUBBLE_REACT_EXTRA,
    STATE_EXTRA as QQ_PRE_REPLY_STATE_EXTRA,
    apply_pc_meta_bubble_reaction,
)


logger = logging.getLogger(__name__)
REACTION_RETRIEVAL_TIMEOUT_MARGIN_SECONDS = 5.0


def _positive_seconds(value, fallback: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if math.isfinite(parsed) and parsed > 0 else fallback


def _reaction_retrieval_timeout_seconds(settings, *, reaction_settings=None) -> float:
    """Compute an outer ceiling strictly wider than inner search + visual review budgets.

    ``ReactionLibrary._review()`` already bounds each visual review attempt with
    ``vision_review_timeout_seconds`` and fails open on timeout. Keeping the outer
    ``asyncio.wait_for`` budget above search + review + safety margin prevents
    premature cancellation from dropping optional attachments before fail-open runs.
    """
    search_timeout = _positive_seconds(settings.get("timeout_seconds"), 8.0)
    search_budget = search_timeout * 2.0
    vision_enabled = bool(settings.get("vision_review", True))
    if reaction_settings is not None and getattr(reaction_settings, "vision_verify_mode", None) == "off":
        vision_enabled = False
    if not vision_enabled:
        return max(search_timeout * 3.0, search_budget + REACTION_RETRIEVAL_TIMEOUT_MARGIN_SECONDS)
    vision_timeout = _positive_seconds(settings.get("vision_review_timeout_seconds"), search_timeout)
    primary = str(settings.get("vision_review_provider") or settings.get("analysis_provider") or "").strip()
    fallback = str(settings.get("vision_review_fallback_provider") or "").strip()
    provider_slots = 2 if (fallback and fallback != primary) else 1
    candidate_limit = getattr(reaction_settings, "candidate_limit", MAX_REVIEW_ATTEMPTS)
    try:
        review_attempts = max(1, min(MAX_REVIEW_ATTEMPTS, int(candidate_limit)))
    except (TypeError, ValueError):
        review_attempts = MAX_REVIEW_ATTEMPTS
    review_budget = vision_timeout * provider_slots * review_attempts
    return max(
        search_timeout * 3.0,
        search_budget + review_budget + REACTION_RETRIEVAL_TIMEOUT_MARGIN_SECONDS,
    )


def prepare_reaction_turn(semantic, context, original, turn_id, *, turn_intent_bundle=None):
    """Freeze eligibility before AstrBot selects its streaming mode."""
    if semantic is None or original is None:
        return False
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    try:
        semantic.reaction_preferences.prepare_native(
            context, turn_id, event_id=original.event_id, text=original.text, at=original.at,
            defer_feedback=True, turn_intent_bundle=bundle,
        )
    except TypeError:
        semantic.reaction_preferences.prepare_native(
            context, turn_id, event_id=original.event_id,
            text=original.text, at=original.at,
        )
    if bundle is not None and bundle.is_laya_bundle:
        if bundle.has_head("media_request") and bundle.media_request == "text_only":
            return False
        explicit_sticker = (
            (bundle.has_head("sticker_pref_signal") and bundle.sticker_pref_signal == "explicit_request")
            or (bundle.has_head("media_request") and bundle.media_request == "sticker")
        )
        if (not explicit_sticker and bundle.has_head("turn_posture")
                and bundle.turn_posture in {"distressed", "hostile"}):
            return False
    return semantic.reaction_available(context, turn_id)


def _reaction_turn_note(capable, enabled, *, voice_policy=None):
    """Tell the model this turn's choice without touching the cached prefix."""
    if not capable:
        return ""
    if enabled:
        note = TURN_INSTRUCTION
        if (isinstance(voice_policy, VoiceReplyPolicy) and voice_policy.language == "ja"
                and voice_policy.foreign_text_mode == "translation"
                and (voice_policy.generation_mode == "model_tag" or voice_policy.trigger_mode == "adaptive")):
            note += ('\n当本轮允许表情判定且启用语音时，两者彼此独立。完整格式示例：'
                     '<pc_tts>おやすみ。ゆっくり休んでね。</pc_tts>晚安，好好休息呀。'
                     '<pc_reaction_expression>{"intent":"温柔道晚安，关心对方休息"}</pc_reaction_expression>。'
                     '实际回复按本轮语境和角色语气生成，不照抄示例。')
        return note
    return "本轮不使用图库表情。直接给出面向用户的回复。"


def prefetch_core_reaction_inputs(prepared, semantic, turn_id):
    """Read SQLite-backed reaction capability/availability and gate engine on a worker thread."""
    context = prepared["context"]
    capable = semantic.reaction_capable(context)
    enabled = capable and semantic.reaction_available(context, turn_id)
    app = getattr(semantic, "app", None)
    engine = resolve_gate_engine(
        getattr(app, "runtime", None), context, prepared=prepared, field="sticker_gate_engine",
    )
    allowed_override = None
    if capable and not enabled:
        prefs = getattr(semantic, "reaction_preferences", None)
        allowed_fn = getattr(prefs, "allowed", None)
        allowed_override = bool(callable(allowed_fn) and allowed_fn(context, turn_id))
    return (capable, enabled, engine, allowed_override)


def inject_core_reaction_instruction(event, request, semantic, turn_id, *, precomputed=None):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return
    prepared = core["prepared"]
    context = prepared["context"]
    if precomputed is not None:
        capable, enabled, engine, allowed_override = precomputed
    else:
        capable = semantic.reaction_capable(context)
        enabled = capable and semantic.reaction_available(context, turn_id)
        app = getattr(semantic, "app", None)
        engine = resolve_gate_engine(
            getattr(app, "runtime", None), context, prepared=prepared, field="sticker_gate_engine",
        )
        allowed_override = None
    user_text = getattr(prepared.get("native_input"), "text", "") or prepared.get("text", "")
    turn_gate = evaluate_sticker_turn_gate(
        user_text=user_text,
        laya_decision=prepared.get("laya_decision"),
        turn_intent_bundle=prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle"),
        engine=engine,
    )
    previous = core.get("_reaction_reply")
    previous = previous if isinstance(previous, dict) else {}
    reason = previous.get("reason", "")
    if enabled and not turn_gate.allow:
        enabled = False
        reason = "multimodal_gate:" + turn_gate.reason
        logger.info(
            "[CompanionV2][media] stage=gate event_ref=%s media=reaction state=turn_suppressed reason=%s tier=%s",
            prepared.get("event_ref", "unknown"), turn_gate.reason, turn_gate.tier,
        )
    elif (not enabled and capable and turn_gate.allow
          and turn_gate.tier == "laya_reply_form" and turn_gate.reply_form == "image"):
        if allowed_override is None:
            prefs = getattr(semantic, "reaction_preferences", None)
            allowed_fn = getattr(prefs, "allowed", None)
            allowed_override = bool(callable(allowed_fn) and allowed_fn(context, turn_id))
        if allowed_override:
            enabled = True
            reason = "laya_reply_form_image"
            logger.info(
                "[CompanionV2][media] stage=gate event_ref=%s media=reaction state=turn_activated reply_form=image",
                prepared.get("event_ref", "unknown"),
            )
    core["_reaction_reply"] = previous | {
        "semantic": semantic, "context": context, "turn_id": turn_id,
        "capable": capable, "enabled": enabled,
        "user_text": user_text,
        "multimodal_gate": turn_gate.to_dict(),
        # Kept here so an attempted/deferred turn still has a readable reason;
        # the response observer logs it before any capture can run.
        "reason": reason}
    if capable and INSTRUCTION not in (request.system_prompt or ""):
        request.system_prompt = ((request.system_prompt or "").rstrip() + "\n\n" + INSTRUCTION).lstrip()
    # The per-turn roll belongs to the current user message, not the system
    # prefix: flipping it there would invalidate the whole cached conversation.
    # The host clears turn context after tool injection, so record it here and
    # let the caller apply it once that pass has finished.
    voice_policy = (
        prepared.get("voice_reply_policy")
        or prepared.get("configured_voice_reply_policy")
        if isinstance(prepared, dict) else None
    )
    notes = core.setdefault("_turn_notes", {})
    if isinstance(notes, dict):
        notes["reactions"] = _reaction_turn_note(capable, enabled, voice_policy=voice_policy)


def capture_core_reaction_intent(event, message):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return
    chain = getattr(message, "chain", ())
    text = message if isinstance(message, str) else "".join(part.text for part in chain if isinstance(part, Plain))
    reaction = core.get("_reaction_reply")
    if (isinstance(reaction, dict) and reaction.get("enabled") and not reaction.get("intent")
            and reaction.get("reason") != "model_declined"):
        _capture_reply_intent(core, text)


def _trailing_meta_reaction(core):
    meta = core.get("_trailing_meta") if isinstance(core, dict) else None
    if meta is None:
        prepared = core.get("prepared") if isinstance(core, dict) else None
        meta = prepared.get("trailing_meta") if isinstance(prepared, dict) else None
    if meta is None:
        return None
    reaction = getattr(meta, "reaction", None) if not isinstance(meta, dict) else meta.get("reaction")
    return reaction if isinstance(reaction, dict) else None


def _trailing_meta_bubble_react(core):
    meta = core.get("_trailing_meta") if isinstance(core, dict) else None
    if meta is None:
        prepared = core.get("prepared") if isinstance(core, dict) else None
        meta = prepared.get("trailing_meta") if isinstance(prepared, dict) else None
    if meta is None:
        return None
    bubble = getattr(meta, "bubble_react", None) if not isinstance(meta, dict) else meta.get("bubble_react")
    return bubble if isinstance(bubble, dict) else None


_MAX_SEMANTIC_EMBED_CHUNK = 32


def _resolve_semantic_embed_context(core):
    """Build a chunked (``<=32``) async embed_fn, model fingerprint, and SQLite DB path."""
    reaction = core.get("_reaction_reply") if isinstance(core, dict) else None
    semantic = reaction.get("semantic") if isinstance(reaction, dict) else None
    if semantic is None:
        prepared = core.get("prepared") if isinstance(core, dict) else None
        semantic = prepared.get("semantic") if isinstance(prepared, dict) else None
    if semantic is None:
        return None, "", None
    gateway = getattr(semantic, "gateway", None)
    store = getattr(semantic, "store", None)
    embed_call = getattr(gateway, "embed", None)
    if not callable(embed_call) or store is None:
        return None, "", None
    try:
        cfg = store.settings()
        if not cfg.get("enabled", True):
            return None, "", None
        provider_id = str(cfg.get("embedding_provider") or "")
        owner = "qq-bubble-react"
        raw_batch = cfg.get("batch_size", _MAX_SEMANTIC_EMBED_CHUNK)
        try:
            chunk_size = max(1, min(_MAX_SEMANTIC_EMBED_CHUNK, int(raw_batch)))
        except (TypeError, ValueError):
            chunk_size = _MAX_SEMANTIC_EMBED_CHUNK
        model_id = ""
        port = getattr(gateway, "port", None)
        if port is not None and callable(getattr(port, "binding", None)):
            try:
                model_id = str(port.binding(provider_id, "embedding") or "")
            except Exception:
                model_id = provider_id
        db_path = getattr(store, "path", None)
    except Exception:
        return None, "", None

    async def _embed(texts):
        items = list(texts)
        if not items:
            return []
        all_vectors = []
        for offset in range(0, len(items), chunk_size):
            chunk = items[offset : offset + chunk_size]
            _binding, vectors = await embed_call(owner, chunk, provider_id)
            all_vectors.extend(vectors)
        return all_vectors

    return _embed, model_id, db_path


def _resolve_semantic_embed_fn(core):
    """Build a lightweight async embed_fn from the active SemanticService gateway when available."""
    embed_fn, model_id, _db_path = _resolve_semantic_embed_context(core)
    return embed_fn, model_id


async def dispatch_core_bubble_reaction(
    event,
    *,
    config=None,
    embed_fn=None,
    prototype_router=None,
    query_vector=None,
    model_id="",
    db_path=None,
    scope_key="",
    threshold=0.60,
    min_margin=0.02,
):
    """Route captured ``<pc_meta>.bubble_react`` via Embedding prototypes to OneBot ``emotional_keep``."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA) if callable(getattr(event, "get_extra", None)) else None
    if not isinstance(core, dict):
        return {"applied": False, "reason": "no_core_context"}
    existing_task = core.get("_bubble_react_task")
    if existing_task is not None and embed_fn is None and prototype_router is None and query_vector is None:
        try:
            return await existing_task
        except Exception:
            return {"applied": False, "reason": "bubble_react_task_failed"}
    bubble_react = core.get("_bubble_react")
    if not isinstance(bubble_react, dict):
        bubble_react = _trailing_meta_bubble_react(core)
    if not isinstance(bubble_react, dict):
        return {"applied": False, "reason": "no_bubble_react"}
    prepared = core.get("prepared") if isinstance(core.get("prepared"), dict) else {}
    user_text = getattr(prepared.get("native_input"), "text", "") or prepared.get("text", "")
    bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
    active_embed = embed_fn
    active_model = model_id
    active_db_path = db_path
    if active_embed is None and (prototype_router is None or query_vector is None):
        active_embed, inferred_model, inferred_db_path = _resolve_semantic_embed_context(core)
        if not active_model:
            active_model = inferred_model
        if active_db_path is None:
            active_db_path = inferred_db_path
    elif active_db_path is None:
        _, _, inferred_db_path = _resolve_semantic_embed_context(core)
        active_db_path = inferred_db_path
    eff_scope_key = scope_key or str(getattr(event, "unified_msg_origin", "") or prepared.get("origin_key") or "")
    result = await apply_pc_meta_bubble_reaction(
        event,
        bubble_react,
        config=config,
        core_extra_key=CORE_REPLY_CONTEXT_EXTRA,
        turn_intent_bundle=bundle,
        user_text=user_text,
        embed_fn=active_embed,
        prototype_router=prototype_router,
        query_vector=query_vector,
        model_id=active_model,
        db_path=active_db_path,
        scope_key=eff_scope_key,
        threshold=threshold,
        min_margin=min_margin,
    )
    core["_bubble_react_result"] = result
    return result


def _observe_bubble_react_completion(task):
    if not task.cancelled():
        task.exception()


def _capture_reply_intent(core, text):
    reaction = core.get("_reaction_reply")
    if not isinstance(reaction, dict) or not reaction.get("enabled") or reaction.get("attempted"):
        return
    clean, intent, appropriate, decided = extract_reply_reaction_meta(text)
    if not decided:
        meta_reaction = _trailing_meta_reaction(core)
        if meta_reaction is not None:
            appropriate = meta_reaction.get("appropriate") if type(meta_reaction.get("appropriate")) is bool else None
            intent = "" if appropriate is False else str(meta_reaction.get("intent") or "")
            decided = True
    reaction["review_reply"] = not decided
    prepared = core["prepared"]
    visible, _ = separate_spoken(clean, prepared.get("voice_reply_policy"))
    original = getattr(prepared.get("native_input"), "text", "") or prepared.get("text", "")
    reaction["reply_text"] = visible
    reaction["user_text"] = original
    if type(appropriate) is bool:
        reaction["appropriate"] = appropriate
        reaction["skip_appropriateness_check"] = True
        if not appropriate:
            reaction["intent"] = ""
            reaction["reason"] = "model_declined"
            return
    if not intent and not decided:
        intent = reply_context_intent(original, visible)
    reaction["intent"] = intent
    reaction["reason"] = ("intent_authored" if decided and intent else "model_declined" if decided
                          else "reply_context" if intent else "no_reply_text")


def observe_core_reaction_response(event, response):
    """Consume internal intent before native segmentation can discard it."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if (not isinstance(core, dict) or response is None or getattr(response, "is_chunk", False)
            or getattr(response, "role", None) != "assistant"):
        return
    source = getattr(response, "completion_text", "") or ""
    _, direct_meta = extract_trailing_meta(source)
    cleaned, intent, appropriate, decided = extract_reply_reaction_meta(source)
    # Strip before any side effect: capture/logging used to abort on a missing
    # reason and leave the protocol in text AstrBot was about to send.
    if cleaned != source:
        response.completion_text = cleaned
        for part in getattr(getattr(response, "result_chain", None), "chain", ()):
            if isinstance(part, Plain):
                part.text = extract_reply_intent(part.text)[0]
    bubble_react = direct_meta.bubble_react if direct_meta.bubble_react is not None else _trailing_meta_bubble_react(core)
    if (
        isinstance(bubble_react, dict)
        and not getattr(response, "tools_call_name", ())
    ):
        core["_bubble_react"] = dict(bubble_react)
        has_qq_context = (
            event.get_extra(DEFERRED_BUBBLE_REACT_EXTRA) is not None
            or event.get_extra(QQ_PRE_REPLY_STATE_EXTRA) is not None
        )
        if (
            has_qq_context
            and bubble_react.get("appropriate") is not False
            and bubble_react.get("intent")
            and core.get("_bubble_react_task") is None
        ):
            embed_fn, inferred_model, inferred_db_path = _resolve_semantic_embed_context(core)
            if embed_fn is not None:
                try:
                    loop = asyncio.get_running_loop()
                    task = loop.create_task(
                        dispatch_core_bubble_reaction(
                            event,
                            embed_fn=embed_fn,
                            model_id=inferred_model,
                            db_path=inferred_db_path,
                        ),
                        name="companion:pc-meta-bubble-react",
                    )
                    core["_bubble_react_task"] = task
                    task.add_done_callback(_observe_bubble_react_completion)
                except RuntimeError:
                    pass
    reaction = core.get("_reaction_reply")
    try:
        if (intent and appropriate is not False and isinstance(reaction, dict) and reaction.get("enabled")
                and not getattr(response, "tools_call_name", ())):
            reaction["intent"] = intent
        if isinstance(reaction, dict) and reaction.get("enabled") and not getattr(response, "tools_call_name", ()):
            _capture_reply_intent(core, source)
            authored = bool(intent) or (decided and appropriate is False) or bool(_trailing_meta_reaction(core))
            logger.info("[CompanionV2][media] stage=response event_ref=%s media=reaction authored_intent=%s lookup=%s reason=%s",
                        core["prepared"].get("event_ref", "unknown"), authored,
                        bool(reaction.get("intent")), reaction.get("reason", "unset"))
    except Exception:
        logger.debug("[CompanionV2][media] reaction observer degraded", exc_info=True)


async def _retrieve_core_reaction_image(event, reaction, *, authorize, delivery_mode):
    """Resolve the optional original image once, sharing all retrieval guards."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    semantic, context, turn_id = reaction["semantic"], reaction["context"], reaction["turn_id"]
    try:
        settings = semantic.store.settings()
        reaction_cfg = None
        get_reaction_settings = getattr(semantic, "reaction_settings", None)
        if callable(get_reaction_settings):
            try:
                reaction_cfg, _ = get_reaction_settings(context)
            except Exception:
                reaction_cfg = None
        reaction["attempted"] = True
        await authorize()
        prepared = core["prepared"]
        app = getattr(semantic, "app", None)
        engine = resolve_gate_engine(getattr(app, "runtime", None), context, prepared=prepared, field="sticker_gate_engine")
        gate = await evaluate_sticker_gate(
            user_text=reaction.get("user_text") or getattr(prepared.get("native_input"), "text", "") or prepared.get("text", ""),
            reply_text=reaction.get("reply_text", ""),
            intent_text=reaction["intent"],
            laya_decision=prepared.get("laya_decision"),
            turn_intent_bundle=prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle"),
            engine=engine,
            application=app,
            context=context,
        )
        reaction["multimodal_gate"] = gate.to_dict()
        if not gate.allow:
            reaction["reason"] = "multimodal_gate:" + gate.reason
            logger.info(
                "[CompanionV2][media] stage=gate event_ref=%s media=reaction state=suppressed reason=%s tier=%s engine=%s",
                prepared.get("event_ref", "unknown"), gate.reason, gate.tier, gate.engine,
            )
            return None
        kwargs = {"review_reply": True} if reaction.get("review_reply") else {}
        search_fn = semantic.reactions.search_native
        try:
            params = inspect.signature(search_fn).parameters
            if "gate_checked" in params or any(
                p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
            ):
                kwargs["gate_checked"] = True
        except (TypeError, ValueError):
            pass
        outer_timeout = _reaction_retrieval_timeout_seconds(settings, reaction_settings=reaction_cfg)
        payload = await asyncio.wait_for(search_fn(
            context, turn_id, "reply-attachment", reaction["intent"], **kwargs),
            timeout=outer_timeout)
        await authorize()
        images = await asyncio.to_thread(
            semantic.reactions.native_images, context, turn_id, "reply-attachment", payload
        )
        if not images:
            reaction["reason"] = "no_matching_image"
            logger.info("[CompanionV2] 表情附件未命中 event_ref=%s reason=%s",
                        core["prepared"].get("event_ref", "unknown"), reaction["reason"])
            return None
        original = images[0]
        encoded = await asyncio.to_thread(lambda data=original.content: base64.b64encode(data).decode("ascii"))
        image = Image.fromBase64(encoded)
        object.__setattr__(image, "_companion_v2_reaction_attachment", reaction)
        reaction.update(payload=payload, content_hash=original.descriptor.content_hash,
                        delivery_mode=delivery_mode, image_format=settings["reactions_image_format"],
                        reason="prepared", dispatch_state="pending")
        review = payload["items"][0].get("review", {})
        logger.info("[CompanionV2][media] stage=retrieval event_ref=%s media=reaction state=prepared review=%s review_code=%s",
                    core["prepared"].get("event_ref", "unknown"), review.get("state", "unknown"),
                    review.get("code", "none"))
        return image
    except TaskError as error:
        if core.get("denial_notified"):
            raise
        reaction["reason"] = error.code
    except Exception as error:
        reaction["reason"] = type(error).__name__
    logger.warning("[CompanionV2] 表情附件退回正文 event_ref=%s reason=%s",
                   core["prepared"].get("event_ref", "unknown"), reaction["reason"])
    return None


async def prepare_core_reaction_message(event, message, *, authorize, segment_index=0, segment_count=1):
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    reaction = core.get("_reaction_reply") if isinstance(core, dict) else None
    if not reaction or not reaction.get("enabled") or not reaction.get("intent"):
        return message
    if reaction.get("attempted") or core.get("_reaction_media", {}).get("offers"):
        return message
    semantic = reaction["semantic"]
    try:
        settings = semantic.store.settings()
        segment_index = max(0, int(segment_index))
        segment_count = max(segment_index + 1, int(segment_count))
        mode = settings["reactions_delivery_mode"]
        if ((mode == "separate_after" and segment_index < segment_count - 1)
                or (mode != "separate_after" and segment_index > 0)):
            return message
        chain = getattr(message, "chain", ())
        if any(isinstance(part, Image) for part in chain):
            reaction["attempted"] = True
            reaction["reason"] = "existing_image"
            return message
        # ``separate_after`` is already represented as a separate native
        # message by core_reply_media_delivery.  Do not make the last text
        # segment wait for optional reaction retrieval; the caller will fetch
        # and send the image after the text send has returned.
        if mode == "separate_after":
            reaction["deferred_after_text"] = True
            return message
        # Retrieval can include remote embedding, reranking and visual review.
        # A timeout drops the optional attachment and preserves the primary reply.
        image = await _retrieve_core_reaction_image(event, reaction, authorize=authorize,
                                                    delivery_mode=mode)
        if image is None:
            return message
        components = list(chain) if chain else [Plain(message)] if isinstance(message, str) else []
        if settings["reactions_delivery_mode"] == "separate_before":
            components.insert(0, image)
        else:
            components.append(image)
        derive = getattr(message, "derive", None)
        output = derive(components) if callable(derive) else MessageChain(chain=components)
        source = getattr(message, "_companion_v2_voice_source", None)
        if source is not None:
            object.__setattr__(output, "_companion_v2_voice_source", source)
        return output
    except TaskError as error:
        if core.get("denial_notified"):
            raise
        reaction["reason"] = error.code
    except Exception as error:
        reaction["reason"] = type(error).__name__
    logger.warning("[CompanionV2] 表情附件退回正文 event_ref=%s reason=%s",
                   core["prepared"].get("event_ref", "unknown"), reaction["reason"])
    return message


def reaction_delivery_mode(reaction):
    """Safely read configured reaction delivery mode, defaulting to ``separate_after``."""
    if not isinstance(reaction, dict):
        return "separate_after"
    semantic = reaction.get("semantic")
    try:
        mode = semantic.store.settings().get("reactions_delivery_mode") if semantic is not None else None
    except Exception:
        mode = None
    return mode or "separate_after"


def prefetch_core_reaction_image(event, message, *, authorize):
    """Prepare a separate-after image while the original reply is being sent."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    reaction = core.get("_reaction_reply") if isinstance(core, dict) else None
    if (not isinstance(reaction, dict) or not reaction.get("enabled")
            or not reaction.get("intent") or reaction.get("attempted")
            or reaction.get("prefetch_task") is not None or core.get("_reaction_media", {}).get("offers")):
        return
    getter = getattr(event, "get_result", None)
    result = getter() if callable(getter) else None
    if getattr(getattr(result, "result_content_type", None), "name", None) != "LLM_RESULT":
        return
    if any(isinstance(part, Image) for chain in (result, message) for part in getattr(chain, "chain", ()) or ()):
        return
    try:
        if reaction["semantic"].store.settings()["reactions_delivery_mode"] != "separate_after":
            return
    except Exception:
        return  # A settings read for optional prefetch must not block the primary reply.

    # Keep speculative state separate until the real delivery boundary.
    prepared = reaction.copy()

    async def retrieve():
        image = await _retrieve_core_reaction_image(
            event, prepared, authorize=authorize, delivery_mode="separate_after")
        return image, prepared

    task = asyncio.create_task(retrieve(), name="companion:reply-reaction-prefetch")
    reaction["prefetch_task"] = task
    task.add_done_callback(_observe_prefetch_completion)


def _observe_prefetch_completion(task):
    if not task.cancelled():
        task.exception()  # The owner may discard the task before reaching media delivery.


def cancel_core_reaction_prefetch(core):
    reaction = core.get("_reaction_reply")
    task = reaction.pop("prefetch_task", None) if isinstance(reaction, dict) else None
    if task is not None and not task.done():
        task.cancel()


async def _consume_prefetch(task, signal):
    interrupt = asyncio.create_task(signal.wait()) if signal is not None else None
    try:
        if interrupt is not None:
            await asyncio.wait((task, interrupt), return_when=asyncio.FIRST_COMPLETED)
            if signal.is_set():
                return None, {}
        return await task
    finally:
        if interrupt is not None:
            interrupt.cancel()
        if not task.done():
            task.cancel()
        pending = (task, interrupt) if interrupt is not None else (task,)
        await asyncio.gather(*pending, return_exceptions=True)


async def prepare_deferred_core_reaction_image(event, *, authorize):
    """Take the prepared image once the primary output has returned."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    reaction = core.get("_reaction_reply") if isinstance(core, dict) else None
    if (not isinstance(reaction, dict) or not reaction.get("deferred_after_text")
            or reaction.get("attempted") or not reaction.get("intent")):
        return None
    task = reaction.pop("prefetch_task", None)
    if task is None:
        image = await _retrieve_core_reaction_image(event, reaction, authorize=authorize,
                                                    delivery_mode="separate_after")
    else:
        image, prepared = await _consume_prefetch(task, core.get("_private_input_signal"))
        if not prepared:
            return None
        for key in ("attempted", "reason", "payload", "content_hash", "delivery_mode",
                    "image_format", "dispatch_state"):
            if key in prepared:
                reaction[key] = prepared[key]
        if image is not None:
            object.__setattr__(image, "_companion_v2_reaction_attachment", reaction)
    return MessageChain(chain=[image]) if image is not None else None


def observe_core_reaction_returned(event, message, *, submit):
    """Count usage only for an original included in a returned platform send."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    reaction = core.get("_reaction_reply") if isinstance(core, dict) else None
    if not reaction or reaction.get("dispatch_state") == "returned":
        return
    if not any(getattr(part, "_companion_v2_reaction_attachment", None) is reaction
               for part in getattr(message, "chain", ())):
        return
    reaction["dispatch_state"] = "returned"
    semantic = reaction["semantic"]
    observed_at = semantic.app.now()
    if callable(submit):
        submit(lambda: semantic.reactions.mark_reply_returned(
            reaction["context"], reaction["turn_id"], "reply-attachment", reaction["payload"],
            reaction["content_hash"], observed_at))
    logger.info("[CompanionV2] 表情附件发送返回 event_ref=%s",
                core["prepared"].get("event_ref", "unknown"))
