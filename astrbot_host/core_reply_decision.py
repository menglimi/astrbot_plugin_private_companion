"""Run the optional Laya classifier before AstrBot wakes its reply model."""

import asyncio
from collections.abc import Mapping
from datetime import datetime, timezone
from inspect import isawaitable
import json
import logging
import re
from time import perf_counter

from companion_v2.decision.contract import (
    ACTIONS,
    CONFIGURABLE_DECISION_FIELDS,
    REPLY_INTENTS,
    REPLY_STYLES,
)
from companion_v2.decision.conversation import decision_advice
from companion_v2.decision.store import LayaSettingsError, resolve_decision_context_limits
from companion_v2.execution.models import require, stamp
from .group_admission import group_trigger_facts


logger = logging.getLogger(__name__)
SETTLED_GROUP_REPLY_ACTIONS = frozenset({"reply", "interject", "clarify"})
STYLE_INTENT_FIELDS = frozenset({"reply_intent", "reply_style"})
REPLY_TO_BOT_REASONS = frozenset({"quoted_reply", "native_quote"})
_PRE_GATE_FALLBACK_REASONS = frozenset({
    "laya_disabled",
    "laya_resolver_unavailable",
    "laya_no_decision_fields",
    "laya_gpu_unavailable",
    "laya_circuit_open",
    "laya_inference_timeout",
    "laya_http_error",
    "laya_transport_failed",
})
_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)


def resolve_service_decision_context_limits(service=None, *, fallback_values=None) -> dict:
    """Resolve effective 3-tier + manual override context limits from a Laya service or settings dict."""
    if service is not None:
        getter = getattr(service, "context_limits", None)
        if callable(getter):
            try:
                res = getter()
                if isinstance(res, Mapping):
                    return dict(res)
            except Exception:
                pass
        elif isinstance(getter, Mapping):
            return dict(getter)
        raw_store = getattr(service, "store", None)
        raw_reader = getattr(raw_store, "raw", None)
        if callable(raw_reader):
            try:
                cfg = raw_reader()
                if isinstance(cfg, Mapping):
                    return resolve_decision_context_limits(
                        cfg, astrbot_context=getattr(service, "astrbot_context", None)
                    )
            except Exception:
                pass
    if isinstance(fallback_values, Mapping):
        return resolve_decision_context_limits(fallback_values)
    return resolve_decision_context_limits({})


def resolve_application_decision_context_limits(application, context=None, *, service=None) -> dict:
    """Resolve effective decision context limits via ``application.laya_decision_resolver``."""
    svc = service
    if svc is None and application is not None:
        resolver = getattr(application, "laya_decision_resolver", None)
        if callable(resolver):
            try:
                svc = resolver(context)
            except Exception:
                svc = None
    return resolve_service_decision_context_limits(svc)


def _recent_private_messages(application, context, event_id, at, *, context_limits=None):
    """Read a bounded, authorized history window sized to the active decision tier."""
    limits = context_limits if isinstance(context_limits, Mapping) else resolve_application_decision_context_limits(application, context)
    eff_private = max(4, int(limits.get("private_messages") or 6))
    eff_chars = max(360, int(limits.get("private_msg_chars") or 360))
    fetch_limit = max(6, eff_private + 2)
    fetch_max_chars = max(2400, eff_private * max(600, eff_chars + 120))
    per_msg_cap = max(600, eff_chars)
    try:
        from companion_v2.conversation.private_history import PrivateConversationHistory

        history = PrivateConversationHistory(application.background_history)
        snapshot = history.capture(context, at, limit=fetch_limit, max_chars=fetch_max_chars,
                                  exclude_event_id=event_id, action="conversation.reply")
        items = history.read(snapshot, context, at, action="conversation.reply")
    except Exception as error:
        logger.debug("[CompanionV2] Laya 私聊历史暂不可用 error_type=%s", type(error).__name__)
        return []
    recent, remaining = [], max(1800, eff_private * max(480, eff_chars + 80))
    for item in items:
        role = item.get("role")
        body = str(item.get("text", "")).strip()
        if role not in ("user", "assistant") or not body or remaining <= 0:
            continue
        body = body[:min(per_msg_cap, remaining)]
        recent.append({"role": role, "text": body,
                       "at": item.get("received_at") or item.get("delivered_at") or ""})
        remaining -= len(body)
    return recent[-eff_private:]


def _recent_group_bot_messages(application, context, event_id, at, *, context_limits=None):
    """Read only this authorized group's actual bot send returns across all speakers."""
    limits = context_limits if isinstance(context_limits, Mapping) else resolve_application_decision_context_limits(application, context)
    eff_bot = max(4, int(limits.get("group_bot_messages") or 8))
    eff_chars = max(280, int(limits.get("group_msg_chars") or 280))
    fetch_limit = max(12, eff_bot + 4)
    try:
        messages = application.messages
        require(messages.tasks.authorize_context(context, action="conversation.reply", observed_at=at))
        from companion_v2.conversation.native_history import (
            body, group_body, group_rows, prefetch_references, reference, rows,
        )
        from companion_v2.execution.models import TaskError
        from companion_v2.foundation.refs import ScopeKind
        from companion_v2.sources.dependencies import validation_batch

        use_group = getattr(getattr(context, "scope", None), "kind", None) is ScopeKind.GROUP
        candidates = (
            group_rows(messages.runtime, context, end=stamp(at), kind="assistant", limit=fetch_limit)
            if use_group
            else rows(messages.runtime, context, end=stamp(at), kind="assistant", limit=fetch_limit)
        )
        recent = []
        remaining = max(2800, eff_bot * max(400, eff_chars + 120))
        with validation_batch(messages.runtime, at):
            obs_ids = [
                row["observation_id"]
                for row in candidates
                if not (event_id and row["event_id"] == event_id) and row["observation_id"]
            ]
            if obs_ids:
                prefetch_references(messages.runtime, obs_ids, context, at)
            for row in candidates:
                if remaining <= 0:
                    break
                if event_id and row["event_id"] == event_id:
                    continue
                try:
                    item = (
                        group_body(messages, row, context, at)
                        if use_group
                        else body(messages, reference(row), context, at)
                    )
                except (TaskError, ValueError, KeyError, TypeError):
                    continue
                text = str(item.get("text", "")).strip()
                if not text or remaining <= 0:
                    continue
                text = text[:min(500, remaining)]
                recent.append({"text": text, "returned_at": item.get("delivered_at", "")})
                remaining -= len(text)
        return list(reversed(recent))
    except Exception as error:
        logger.debug("[CompanionV2] Laya 群聊回复历史暂不可用 error_type=%s", type(error).__name__)
        return []


def _role_state_summary(application, context, *, at=None):
    """Read a brief, authorized role-state summary so Laya tone matches role energy/mood."""
    if application is None or context is None:
        return None
    role_state = getattr(application, "role_state", None)
    if role_state is None:
        return None
    try:
        if at is not None:
            try:
                view = role_state.read(context, at=at)
            except TypeError:
                view = role_state.read(context)
        else:
            view = role_state.read(context)
    except Exception:
        return None
    values = view.get("values") if isinstance(view, dict) else None
    if not isinstance(values, dict):
        return None
    summary = {}
    if isinstance(values.get("energy"), int):
        summary["energy"] = values["energy"]
    for key in ("sleep", "busy"):
        if isinstance(values.get(key), str) and values[key].strip():
            summary[key] = values[key].strip()[:80]
    mood_val = values.get("mood")
    if isinstance(mood_val, str) and mood_val.strip():
        summary["mood"] = mood_val.strip()[:80]
    elif isinstance(mood_val, dict):
        desc = mood_val.get("description")
        if isinstance(desc, str) and desc.strip():
            summary["mood"] = desc.strip()[:80]
    return summary or None


def core_decision_facts(event, prepared, application, *, at, context_limits=None):
    native, context = prepared.get("native_input"), prepared.get("context")
    resolved_limits = (
        context_limits
        if isinstance(context_limits, Mapping)
        else resolve_application_decision_context_limits(application, context)
    )
    scope = getattr(context, "scope", None)
    account = str(getattr(scope, "account_id", "") or "")
    sender = str(getattr(getattr(native, "principal", None), "native_account_id", "") or "")
    steering_merged = (
        str(prepared.get("steering_merged_text") or "").strip()
        if prepared.get("steering_rerun")
        else ""
    )
    if steering_merged:
        text = steering_merged
    else:
        text = str(prepared.get("text", getattr(native, "text", getattr(event, "message_str", ""))) or "")
        text = getattr(native, "group_message_text", None) or text
    trigger = prepared.get("group_trigger")
    if trigger is None:
        trigger = group_trigger_facts(event, account)
    kinds = {getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
             for part in getattr(event.message_obj, "message", ())}
    has_image = bool(trigger["has_image"] or getattr(native, "images", ()))
    has_audio = bool(getattr(native, "audios", ()) or kinds & {"Record", "record", "audio"})
    has_video = bool(getattr(native, "videos", ()) or kinds & {"Video", "video"})

    quoted_other = bool(trigger.get("quoted_other"))
    facts = {
        "scope_kind": prepared.get("channel"),
        "message_kind": "text" if text else "image" if has_image else "audio" if has_audio else "video" if has_video else "text",
        "user_text": text[:12000], "speaker_id": sender, "bot_account_id": account,
        "is_bot_message": bool(account and sender == account),
        "quoted_bot_message": trigger.get("quoted_bot") is True and not quoted_other,
        "quoted_other": quoted_other,
        "mentioned": trigger["mentioned"],
        "bot_explicitly_mentioned": bool(trigger["mentioned"]),
        "native_wakeup": trigger["native_wakeup"],
        "mentions_others": trigger["mentions_others"],
        "mentions_all": bool(trigger.get("mentions_all")),
        "has_image": has_image,
        "has_audio": has_audio, "has_video": has_video,
        "companion_role_id": str(getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", "")),
    }
    if prepared.get("channel") == "group":
        pres = prepared.get("presentation_settings") if isinstance(prepared.get("presentation_settings"), Mapping) else {}
        try:
            from .core_reply_outbound import (
                _event_sender_platform_is_bot,
                collect_host_peer_bot_ids,
                peer_echo_loop_breaker,
            )
            breaker = peer_echo_loop_breaker(application, prepared)
            native_ctx = getattr(application, "context", None)
            if native_ctx is not None:
                collect_host_peer_bot_ids(native_ctx, exclude_self_id=account, breaker=breaker)
            extra_peers = prepared.get("peer_bot_ids") or pres.get("group_peer_bot_ids") or ()
            if not extra_peers:
                raw_cfg = getattr(application, "config", None)
                if isinstance(raw_cfg, Mapping):
                    rt_cfg = raw_cfg.get("runtime")
                    if isinstance(rt_cfg, Mapping):
                        extra_peers = rt_cfg.get("group_peer_bot_ids") or ()
            if sender and breaker.is_known_peer_bot(
                sender,
                extra_peer_ids=extra_peers,
                platform_is_bot=_event_sender_platform_is_bot(event),
            ):
                facts["is_peer_bot"] = True
        except Exception:
            pass
        group_admission = prepared.get("group_admission") or {}
        facts["candidate_reason"] = group_admission.get("reason", "")
        if isinstance(group_admission.get("continuation"), dict):
            facts["group_continuation"] = dict(group_admission["continuation"])
        facts["group_participation_policy"] = dict(group_admission.get("participation_policy") or {})
        if pres.get("group_laya_peer_framing_enabled") is True:
            facts["group_participation_policy"]["peer_framing_enabled"] = True
        if isinstance(group_admission.get("question_reference"), dict):
            facts["question_reference"] = dict(group_admission["question_reference"])
        participation = getattr(getattr(application, "tools", None), "group_participation", None)
        from .group_roster import cached_group_people
        display_names, _ = cached_group_people(application, context)
        if sender and sender not in display_names:
            sender_name_getter = getattr(event, "get_sender_name", None)
            if callable(sender_name_getter):
                try:
                    live_name = str(sender_name_getter() or "").strip()
                    if live_name and live_name != sender:
                        display_names[sender] = live_name[:48]
                except Exception:
                    pass

        def _label_for_member(member_id: str, fallback: str = "") -> str:
            mid = str(member_id or "").strip()
            if mid and mid in display_names:
                return display_names[mid]
            if fallback and fallback.strip() and fallback.strip() != mid:
                return fallback.strip()[:48]
            if mid and account and mid == account:
                return "机器人"
            if len(mid) >= 4:
                return f"群友(*{mid[-4:]})"
            return mid or "群友"

        sender_name = display_names.get(sender, "")
        if sender_name:
            facts["speaker_display_name"] = sender_name
            if not prepared.get("speaker_display_name"):
                prepared["speaker_display_name"] = sender_name
        speaker_label = _label_for_member(sender, sender_name)
        facts["current_speaker"] = speaker_label

        # Preserve exact @ targets and quoted sender/text attribution.
        inline_other_names = trigger.get("mentioned_other_names")
        inline_other_names = inline_other_names if isinstance(inline_other_names, Mapping) else {}
        other_ids = tuple(str(x).strip() for x in (trigger.get("mentioned_other_ids") or ()) if str(x).strip())
        resolved_other_names = [
            _label_for_member(oid, str(inline_other_names.get(oid) or ""))
            for oid in other_ids
        ]
        if other_ids:
            facts["mentioned_other_ids"] = list(other_ids)
            facts["mentioned_other_names"] = resolved_other_names
        explicit_at_targets: list[str] = []
        if trigger["mentioned"]:
            explicit_at_targets.append("你(机器人)")
        if trigger.get("mentions_all"):
            explicit_at_targets.append("全体成员")
        for other_label_item in resolved_other_names:
            if other_label_item not in explicit_at_targets:
                explicit_at_targets.append(other_label_item)
        if explicit_at_targets:
            facts["explicit_at_targets"] = explicit_at_targets

        quoted_sid = str(
            trigger.get("quoted_sender_id")
            or ((trigger.get("quoted_sender_ids") or ("",))[0])
            or ""
        ).strip()
        quoted_raw_name = str(trigger.get("quoted_sender_name") or "").strip()
        quoted_label = ""
        if quoted_sid or quoted_raw_name or trigger.get("quoted_bot") or quoted_other:
            if trigger.get("quoted_bot") and not quoted_other:
                quoted_label = "你(机器人)"
            else:
                quoted_label = _label_for_member(quoted_sid, quoted_raw_name)
            if quoted_sid:
                facts["quoted_sender_id"] = quoted_sid
            if quoted_label:
                facts["quoted_sender_name"] = quoted_label
        quoted_preview = str(trigger.get("quoted_text_preview") or "").strip()[:120]
        if quoted_preview:
            facts["quoted_text_preview"] = quoted_preview

        # Always compute and surface talking_to with explicit priority:
        # direct-to-bot > @other > quoted-other > group.
        directly_to_bot = bool(
            trigger["mentioned"]
            or (
                not trigger["mentions_others"]
                and not quoted_other
                and (
                    trigger.get("quoted_bot")
                    or trigger["native_wakeup"]
                    or group_admission.get("reason") == "direct_word"
                )
            )
        )
        if directly_to_bot:
            computed_talking_to = f"{speaker_label} -> 你"
        elif trigger["mentions_others"]:
            other_label = resolved_other_names[0] if resolved_other_names else "其他群友"
            computed_talking_to = f"{speaker_label} -> @{other_label}"
        elif quoted_other:
            q_target = quoted_label or "其他群友"
            computed_talking_to = f"{speaker_label} -> {q_target} (引用)"
        else:
            computed_talking_to = f"{speaker_label} -> 群"
        if not prepared.get("talking_to"):
            prepared["talking_to"] = computed_talking_to
        facts["talking_to"] = computed_talking_to
        if facts["group_participation_policy"].get("peer_framing_enabled") is True:
            persona_raw = str(prepared.get("persona_summary") or prepared.get("instruction") or "").strip()
            if persona_raw:
                facts["persona_summary"] = " ".join(persona_raw.split())[:300]
        if participation is not None:
            items, turns = participation.admission.native_participation_history(
                context, prepared.get("instruction", ""), at=at)
            eff_group = max(8, int(resolved_limits.get("group_member_messages") or resolved_limits.get("group_messages") or 18))
            eff_bot = max(4, int(resolved_limits.get("group_bot_messages") or 8))
            eff_grp_chars = max(280, int(resolved_limits.get("group_msg_chars") or 280))
            remaining, recent = max(9600, eff_group * max(500, eff_grp_chars + 160)), []
            current_event_id = prepared.get("event_id") or getattr(native, "event_id", None)
            for item in reversed(items[-(eff_group + 2):]):
                if current_event_id and item.get("event_id") == current_event_id:
                    continue
                body = str(item.get("text", ""))[:min(800, remaining)]
                if not body:
                    continue
                sid = str(item.get("speaker_id") or "").strip()
                entry = {"speaker_id": item.get("speaker_id"), "text": body,
                         "received_at": item.get("received_at", "")}
                dn = display_names.get(sid) or str(item.get("speaker_name") or "").strip()
                if not dn and len(sid) >= 4:
                    dn = f"群友(*{sid[-4:]})"
                if dn:
                    entry["display_name"] = dn
                # Preserve historical @target and quote attribution on past messages.
                item_comp = item.get("components") if isinstance(item.get("components"), Mapping) else {}
                item_mentions = item.get("mentions") if isinstance(item.get("mentions"), (list, tuple)) else item_comp.get("mentions")
                if isinstance(item_mentions, (list, tuple)) and item_mentions:
                    to_labels = []
                    for m in item_mentions[:4]:
                        if not isinstance(m, Mapping):
                            continue
                        if m.get("is_self") is True:
                            label = "你(机器人)"
                        else:
                            mtid = str(m.get("target_id") or m.get("qq") or "").strip()
                            mname = str(m.get("name") or "").strip()
                            label = _label_for_member(mtid, mname)
                        if label and label not in to_labels:
                            to_labels.append(label)
                    if to_labels:
                        entry["to"] = to_labels
                comp_reply = item_comp.get("reply") if isinstance(item_comp.get("reply"), Mapping) else {}
                h_qsid = str(item.get("quoted_sender_id") or comp_reply.get("quoted_sender_id") or "").strip()
                h_qname = str(item.get("quoted_sender_name") or comp_reply.get("quoted_sender_name") or "").strip()
                h_qtext = str(item.get("quoted_text") or comp_reply.get("quoted_text") or "").strip()[:60]
                h_rid = str(item.get("reply_to_id") or comp_reply.get("reply_to_message_id") or "").strip()
                if h_qsid or h_qname or h_qtext:
                    q_who = _label_for_member(h_qsid, h_qname) if (h_qsid or h_qname) else ""
                    if q_who and h_qtext:
                        entry["reply_to"] = f"{q_who}: {h_qtext}"
                    elif q_who:
                        entry["reply_to"] = q_who
                    else:
                        entry["reply_to"] = h_qtext
                elif h_rid:
                    entry["reply_to_id"] = h_rid
                recent.append(entry)
                remaining -= len(body)
                if remaining <= 0:
                    break
            facts["recent_group_messages"] = list(reversed(recent))[-eff_group:]
            bot_msgs = _recent_group_bot_messages(
                application, context, current_event_id, at, context_limits=resolved_limits)
            if not bot_msgs:
                recent_bot_fn = getattr(participation.admission, "recent_bot_messages", None)
                if callable(recent_bot_fn):
                    try:
                        hydrated = recent_bot_fn(context, prepared.get("instruction", ""), at=at)
                        bot_msgs = [
                            {"text": str(m.get("text", ""))[:500], "returned_at": str(m.get("returned_at", ""))}
                            for m in (hydrated or ())[-eff_bot:]
                            if isinstance(m, Mapping) and str(m.get("text", "")).strip()
                        ]
                    except Exception:
                        bot_msgs = []
            facts["recent_group_bot_messages"] = bot_msgs[-eff_bot:]
            from companion_v2.conversation.group_observation import parse_moment
            send_returns = []
            for turn in turns[-3:]:
                moment = parse_moment(turn.get("returned_at"))
                if moment is None:
                    continue
                addr_sid = str(turn.get("speaker_id") or "").strip()
                ret_entry = {
                    "addressed_speaker_id": turn.get("speaker_id"),
                    "returned_at": turn.get("returned_at"),
                    "seconds_ago": max(0, round((at - moment).total_seconds())),
                }
                if addr_sid:
                    ret_entry["addressed_speaker_name"] = _label_for_member(addr_sid)
                send_returns.append(ret_entry)
            facts["recent_bot_send_returns"] = send_returns
    elif context is not None:
        facts["recent_private_messages"] = _recent_private_messages(
            application, context, prepared.get("event_id") or getattr(native, "event_id", None), at,
            context_limits=resolved_limits)
    state_summary = _role_state_summary(application, context, at=at)
    if state_summary:
        facts["role_state_summary"] = state_summary
    return facts


def is_explicit_mention_or_forced(prepared) -> tuple[bool, bool]:
    """Return ``(addressed_by_mention_or_force, forced_by_policy)`` for a group turn."""
    if not isinstance(prepared, Mapping) or prepared.get("channel") != "group":
        return False, False
    admission = prepared.get("group_admission") or {}
    trigger = prepared.get("group_trigger") or {}
    policy = admission.get("participation_policy") if isinstance(admission, Mapping) else {}
    policy = policy if isinstance(policy, Mapping) else {}
    admin_bypass = isinstance(admission, Mapping) and admission.get("admin_bypass") is True
    mentioned = (
        (isinstance(admission, Mapping) and admission.get("mentioned") is True)
        or (isinstance(trigger, Mapping) and trigger.get("mentioned") is True)
    )
    mentions_others = isinstance(trigger, Mapping) and trigger.get("mentions_others") is True
    quoted_other = isinstance(trigger, Mapping) and trigger.get("quoted_other") is True
    forced = policy.get("mention_force_reply_enabled") is True and (
        mentioned
        or (
            not mentions_others
            and not quoted_other
            and (
                (isinstance(trigger, Mapping) and trigger.get("native_wakeup") is True)
                or (isinstance(admission, Mapping) and admission.get("reason") == "direct_word")
            )
        )
    )
    return bool(mentioned or forced or admin_bypass), bool(forced)


def is_reply_to_bot_turn(prepared, facts=None) -> bool:
    """Return True when a group member explicitly replied to / quoted the bot."""
    if not isinstance(prepared, Mapping) or prepared.get("channel") != "group":
        return False
    if isinstance(facts, Mapping) and facts.get("is_bot_message") is True:
        return False
    admission = prepared.get("group_admission")
    trigger = prepared.get("group_trigger")
    if isinstance(admission, Mapping) and admission.get("reason") in REPLY_TO_BOT_REASONS:
        return True
    if isinstance(trigger, Mapping) and trigger.get("quoted_bot") is True:
        return True
    if isinstance(facts, Mapping) and facts.get("quoted_bot_message") is True:
        return True
    return False


def _laya_service_config(application, context):
    """Inspect Laya configuration without triggering model inference."""
    if application is None or context is None:
        return None, None
    resolver = getattr(application, "laya_decision_resolver", None)
    if not callable(resolver):
        return None, None
    try:
        service = resolver(context)
    except Exception:
        return None, None
    if service is None:
        return None, None
    store = getattr(service, "store", None)
    raw_fn = getattr(store, "raw", None)
    if callable(raw_fn):
        try:
            values = raw_fn()
            if isinstance(values, Mapping):
                return service, values
        except Exception:
            return service, None
    return service, None


def group_admission_pre_gate_active(application, context) -> bool:
    """Return True when static window/installation config enables a group admission pre-gate.

    Depends strictly on static configuration (never on per-turn inference outcomes),
    so system_prompt and tools_hash stay invariant across turns in a group.
    """
    if application is None or context is None:
        return False
    pre_gate = getattr(application, "group_pre_gate_resolver", None)
    if callable(pre_gate):
        try:
            gate = pre_gate(context)
            if gate is not None and getattr(gate, "enabled", True) is not False:
                return True
        except Exception:
            pass
    service, values = _laya_service_config(application, context)
    if service is None:
        return False
    if isinstance(values, Mapping):
        if values.get("enabled") is not True:
            return False
        fields = values.get("decision_fields")
        if isinstance(fields, Mapping):
            return fields.get("action", True) is True
        return True
    if getattr(service, "enabled", True) is False:
        return False
    stub_fields = getattr(service, "decision_fields", None)
    if isinstance(stub_fields, Mapping):
        return stub_fields.get("action", True) is True
    return callable(getattr(service, "decide", None))


def laya_style_classifier_active(application, context) -> bool:
    """Return True when Laya is configured to classify reply_intent and/or reply_style."""
    service, values = _laya_service_config(application, context)
    if service is None:
        return False
    if isinstance(values, Mapping):
        if values.get("enabled") is not True:
            return False
        fields = values.get("decision_fields")
        if isinstance(fields, Mapping):
            return any(fields.get(name, True) is True for name in STYLE_INTENT_FIELDS)
        return True
    if getattr(service, "enabled", True) is False:
        return False
    stub_fields = getattr(service, "decision_fields", None)
    if isinstance(stub_fields, Mapping):
        return any(stub_fields.get(name, True) is True for name in STYLE_INTENT_FIELDS)
    return callable(getattr(service, "decide", None))


def group_admission_settled(prepared) -> bool:
    """Return True when group admission for this turn is already settled for reply."""
    if not isinstance(prepared, Mapping):
        return False
    laya = prepared.get("laya_decision")
    if not isinstance(laya, Mapping):
        return False
    if laya.get("suppress_reply") is True:
        return False
    if laya.get("admission_settled") is True:
        return True
    if laya.get("status") == "ok":
        applied = laya.get("applied_decision")
        if not isinstance(applied, Mapping):
            applied, _ = decision_advice(laya)
        return applied.get("action") in SETTLED_GROUP_REPLY_ACTIONS
    return False


def group_admission_settled_action(prepared) -> str:
    """Return the settled reply action when group admission is already settled."""
    if not group_admission_settled(prepared):
        return ""
    laya = prepared.get("laya_decision") or {}
    applied = laya.get("applied_decision")
    if isinstance(applied, Mapping):
        action = applied.get("action")
        if isinstance(action, str) and action in SETTLED_GROUP_REPLY_ACTIONS:
            return action
    return "reply"


def extract_style_laya_decision(laya_decision) -> dict[str, str] | None:
    """Extract validated reply_intent / reply_style fields from a Laya result or style dict."""
    if not isinstance(laya_decision, Mapping):
        return None
    if "status" in laya_decision:
        if laya_decision.get("status") != "ok":
            return None
        source = laya_decision.get("applied_decision")
        if isinstance(source, Mapping):
            enabled = None
        else:
            source = laya_decision.get("decision")
            raw_enabled = laya_decision.get("enabled_fields")
            enabled = raw_enabled if isinstance(raw_enabled, Mapping) else {}
    else:
        source = laya_decision
        enabled = None
    if not isinstance(source, Mapping):
        return None
    extracted: dict[str, str] = {}
    intent = source.get("reply_intent")
    if (isinstance(intent, str) and intent in REPLY_INTENTS
            and (enabled is None or enabled.get("reply_intent", True) is True)):
        extracted["reply_intent"] = intent
    style = source.get("reply_style")
    if (isinstance(style, str) and style in REPLY_STYLES
            and (enabled is None or enabled.get("reply_style", True) is True)):
        extracted["reply_style"] = style
    return extracted or None


def build_lightweight_pre_gate_prompt(facts: Mapping) -> str:
    """Build a bounded JSON-only prompt for an optional lightweight LLM group pre-gate."""
    policy = facts.get("group_participation_policy") if isinstance(facts.get("group_participation_policy"), Mapping) else {}
    current_sid = str(facts.get("speaker_id") or "").strip()
    anon_labels: dict[str, str] = {}

    def _distinct_anon_label(sid: str) -> str:
        if not sid:
            return "群友"
        cached = anon_labels.get(sid)
        if cached:
            return cached
        idx = len(anon_labels)
        letter = chr(ord("A") + idx) if idx < 26 else str(idx + 1)
        label = f"群友{letter}(*{sid[-4:]})" if len(sid) >= 4 else f"群友{letter}"
        anon_labels[sid] = label
        return label

    current_speaker = str(
        facts.get("current_speaker")
        or facts.get("speaker_display_name")
        or (_distinct_anon_label(current_sid) if current_sid else "当前发言者")
    ).strip()
    recent = []
    for item in (facts.get("recent_group_messages") or ())[-12:]:
        if not isinstance(item, Mapping) or not str(item.get("text", "")).strip():
            continue
        dn = str(item.get("display_name") or "").strip()
        item_sid = str(item.get("speaker_id") or "").strip()
        is_current = bool(item_sid and item_sid == current_sid)
        if dn:
            speaker_label = f"{dn}(当前发言者)" if is_current else dn
        elif is_current:
            speaker_label = f"{current_speaker}(当前发言者)" if current_speaker != "当前发言者" else "当前发言者"
        else:
            speaker_label = _distinct_anon_label(item_sid)
        row = {"speaker": speaker_label, "text": str(item.get("text", ""))[:200]}
        if isinstance(item.get("to"), (list, tuple)) and item["to"]:
            row["to"] = [str(x)[:32] for x in item["to"][:3]]
        if isinstance(item.get("reply_to"), str) and item["reply_to"].strip():
            row["reply_to"] = item["reply_to"].strip()[:80]
        recent.append(row)
    payload = {
        "current_speaker": current_speaker,
        "user_text": str(facts.get("user_text", ""))[:1000],
        "candidate_reason": str(facts.get("candidate_reason", "")),
        "mentioned": bool(facts.get("mentioned")),
        "mentions_others": bool(facts.get("mentions_others")),
        "quoted_other": bool(facts.get("quoted_other")),
        "question_enabled": policy.get("question_enabled", True),
        "interjection_enabled": policy.get("interjection_enabled", True),
        "recent_group_messages": recent,
    }
    if facts.get("talking_to"):
        payload["talking_to"] = str(facts["talking_to"])[:120]
    if isinstance(facts.get("explicit_at_targets"), (list, tuple)) and facts["explicit_at_targets"]:
        payload["explicit_at_targets"] = [str(x)[:32] for x in facts["explicit_at_targets"][:4]]
    if facts.get("quoted_sender_name"):
        payload["quoted_sender"] = str(facts["quoted_sender_name"])[:48]
    if facts.get("quoted_text_preview"):
        payload["quoted_text"] = str(facts["quoted_text_preview"])[:100]
    return (
        "你是群聊前置准入分类器。只输出一行合法 JSON："
        '{"action":"reply|interject|clarify|wait|silent"}。'
        "未叫机器人或他人闲聊选 silent，话未说完选 wait，适合回应选 reply，自然插话选 interject，对象不清选 clarify。\n"
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    )


def parse_lightweight_pre_gate_decision(raw) -> dict[str, str] | None:
    """Validate and normalize output from a lightweight group pre-gate fallback."""
    data = raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        fenced = _JSON_FENCE_RE.search(text)
        if fenced is not None:
            text = fenced.group(1).strip()
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            return None
    if not isinstance(data, Mapping):
        return None
    if "status" in data:
        if data.get("status") != "ok":
            return None
        inner = data.get("decision")
        if isinstance(inner, Mapping):
            data = inner
        else:
            return None
    action = data.get("action")
    if action is None and isinstance(data.get("mode"), str):
        mode = data["mode"].strip().lower()
        action = "silent" if mode == "skip" else ("reply" if mode == "reply" else None)
    if not isinstance(action, str) or action not in ACTIONS:
        return None
    normalized: dict[str, str] = {"action": action}
    intent = data.get("reply_intent")
    if isinstance(intent, str) and intent in REPLY_INTENTS:
        normalized["reply_intent"] = intent
    style = data.get("reply_style")
    if isinstance(style, str) and style in REPLY_STYLES:
        normalized["reply_style"] = style
    return normalized


async def run_lightweight_group_pre_gate(event, prepared, *, application, at, facts=None, timeout_seconds=2.5):
    """Run an optional routed lightweight-LLM pre-gate fallback when Laya is off."""
    pre_gate_resolver = getattr(application, "group_pre_gate_resolver", None)
    if not callable(pre_gate_resolver) or prepared.get("channel") != "group":
        return None
    mentioned_or_forced, _ = is_explicit_mention_or_forced(prepared)
    if mentioned_or_forced or is_reply_to_bot_turn(prepared, facts):
        return None
    try:
        gate = pre_gate_resolver(prepared.get("context"))
    except Exception as error:
        logger.debug("[CompanionV2] 轻量群聊前置门控解析降级 error_type=%s", type(error).__name__)
        return None
    if gate is None or getattr(gate, "enabled", True) is False:
        return None
    started = perf_counter()
    try:
        if facts is None:
            facts = core_decision_facts(event, prepared, application, at=at)
        if facts.get("is_bot_message") is True or is_reply_to_bot_turn(prepared, facts):
            return None
        timeout = getattr(gate, "timeout_seconds", timeout_seconds)
        if not isinstance(timeout, (int, float)) or timeout <= 0:
            timeout = timeout_seconds
        decide_fn = getattr(gate, "decide", None)
        if callable(decide_fn):
            call = decide_fn(facts)
        elif callable(gate):
            call = gate(facts)
        else:
            return None
        raw = await asyncio.wait_for(call, timeout=timeout) if isawaitable(call) else call
        parsed = parse_lightweight_pre_gate_decision(raw)
        if parsed is None:
            return None
        enabled_fields = {name: True for name in parsed if name in CONFIGURABLE_DECISION_FIELDS}
        return {
            "status": "ok",
            "source": "lightweight_pre_gate",
            "reason": "lightweight_pre_gate",
            "decision": parsed,
            "enabled_fields": enabled_fields,
            "elapsed_ms": round((perf_counter() - started) * 1000),
        }
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] 轻量群聊前置门控降级 error_type=%s", type(error).__name__)
        return None


async def _call_laya_decide(service, facts, *, only_fields=None):
    """Invoke ``service.decide`` with ``only_fields`` while staying compatible with 1-arg test stubs."""
    if only_fields is None:
        return await service.decide(facts)
    try:
        return await service.decide(facts, only_fields=only_fields)
    except TypeError as error:
        if "only_fields" not in str(error) and "unexpected keyword" not in str(error):
            raise
        return await service.decide(facts)


async def preseal_laya_for_expression_style(event, prepared, *, application, at, timeout_seconds=1.5):
    """Run Laya reply_intent/reply_style before sealing expression_style rules.

    Only runs when this turn actually has adopted narrow-intent expression style
    candidates and Laya has ``reply_intent`` or ``reply_style`` enabled:
    - On non-@ / non-reply-to-bot group candidates without a prior semantic review,
      runs one full ``service.decide(facts)`` and caches it on
      ``prepared["_presealed_laya"]`` so ``prepare_core_reply_decision`` reuses it
      with zero duplicate Laya inference.
    - On private turns, explicit @mentions, reply-to-bot turns, or turns that
      already ran an action-only ``semantic_review``, runs a lightweight 2-head
      ``reply_intent``/``reply_style`` classification (~30ms local) without ever
      evaluating ``action`` or suppressing the reply.
    """
    if application is None or not isinstance(prepared, dict):
        return None
    context = prepared.get("context")
    if context is None or not await asyncio.to_thread(laya_style_classifier_active, application, context):
        return None
    from .core_reply_context import has_narrow_expression_style_candidates
    has_narrow = await asyncio.to_thread(has_narrow_expression_style_candidates, application, context, at)
    if not has_narrow:
        return None
    resolver = getattr(application, "laya_decision_resolver", None)
    if not callable(resolver):
        return None
    try:
        service = await asyncio.to_thread(resolver, context)
        if service is None:
            return None
        facts = await asyncio.to_thread(core_decision_facts, event, prepared, application, at=at)
        if facts.get("is_bot_message") is True:
            return None
        channel = prepared.get("channel")
        admission = prepared.get("group_admission")
        mentioned_or_forced, _ = is_explicit_mention_or_forced(prepared) if channel == "group" else (False, False)
        reply_to_bot = is_reply_to_bot_turn(prepared, facts) if channel == "group" else False
        prior = admission.get("semantic_review") if isinstance(admission, Mapping) else None
        full_group_reuse = (
            channel == "group"
            and isinstance(admission, Mapping)
            and not mentioned_or_forced
            and not reply_to_bot
            and not isinstance(prior, dict)
        )
        trace = getattr(service, "set_trace", None)
        if full_group_reuse:
            if callable(trace):
                trace(event_ref=prepared.get("turn_id"), source="conversation")
            result = await service.decide(facts)
            if not isinstance(result, dict):
                return None
            prepared["_presealed_laya"] = {"result": result, "service": service}
            style_only = extract_style_laya_decision(result)
            if style_only is not None:
                prepared["laya_style_decision"] = style_only
            return result
        if callable(trace):
            trace(event_ref=prepared.get("turn_id"), source="expression_style_preseal")
        style_facts = dict(facts)
        if reply_to_bot:
            # Style-only classification never decides ``action`` or suppresses a turn;
            # clear the quote-skip flag so human replies to the bot can still narrow style rules.
            style_facts["quoted_bot_message"] = False
        raw = await asyncio.wait_for(
            _call_laya_decide(service, style_facts, only_fields=STYLE_INTENT_FIELDS),
            timeout=timeout_seconds,
        )
        if not isinstance(raw, dict) or raw.get("status") != "ok":
            return None
        style_only = extract_style_laya_decision(raw)
        if style_only is None:
            return None
        prepared["laya_style_decision"] = style_only
        return {
            "status": "ok",
            "decision": dict(style_only),
            "enabled_fields": {name: True for name in style_only},
            "applied_decision": dict(style_only),
            "elapsed_ms": raw.get("elapsed_ms", 0),
        }
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.debug("[CompanionV2] Laya 表达风格前置分类降级 error_type=%s", type(error).__name__)
        return None


async def review_group_candidate(event, prepared, *, application, at):
    """Use the configured Laya route once and retain rule admission on failure."""
    resolver = getattr(application, "laya_decision_resolver", None)
    try:
        service = await asyncio.to_thread(resolver, prepared["context"]) if callable(resolver) else None
        if service is None:
            return {"status": "skipped", "reason": "laya_resolver_unavailable"}
        trace = getattr(service, "set_trace", None)
        if callable(trace):
            trace(event_ref=prepared["native_input"].event_id, source="group_admission")
        facts = await asyncio.to_thread(core_decision_facts, event, prepared, application, at=at)
        result = await asyncio.wait_for(service.decide(facts, action_only=True), timeout=1.5)
        if isinstance(result, dict):
            return result
    except Exception as error:
        logger.debug("[CompanionV2] 群聊准入语义复核降级 error_type=%s", type(error).__name__)
    return {"status": "skipped", "reason": "group_admission_review_unavailable"}


async def prepare_core_reply_decision(event, prepared, *, application, now=None):
    """Inference failures retain the ordinary authorized core reply path."""
    started = perf_counter()
    presealed = prepared.pop("_presealed_laya", None)
    if prepared.get("channel") == "private":
        result = {"status": "skipped", "reason": "private_default_reply",
                  "applied_decision": {}, "suppress_reply": False,
                  "admission_settled": False,
                  "elapsed_ms": round((perf_counter() - started) * 1000)}
        prepared["laya_decision"] = result
        logger.info(
            "[CompanionV2] Laya 核心接话判断 event_ref=%s turn_id=%s channel=private "
            "status=skipped action=reply reason=private_default_reply elapsed_ms=%s",
            prepared.get("event_ref"), prepared.get("turn_id"), result["elapsed_ms"],
        )
        return result
    # A direct @ is an explicit invitation to speak.  Laya may classify the
    # text as "silent" (for example when the mention contains an image or a
    # short request), but that classification must not override the caller's
    # explicit wake-up.  Keep the decision record for diagnostics and skip the
    # extra inference entirely.
    if prepared.get("channel") == "group":
        mentioned_or_forced, forced = is_explicit_mention_or_forced(prepared)
        if mentioned_or_forced:
            if forced:
                prepared["prompt_instruction"] = (prepared.get("prompt_instruction", "") +
                    "\n\n本群已开启被 @ 强制应答。直接回应点名或唤醒词所在的消息，无需调用群聊参与判断。").strip()
            admin_bypass = (
                isinstance(prepared.get("group_admission"), Mapping)
                and prepared["group_admission"].get("admin_bypass") is True
            )
            settled = forced or admin_bypass or group_admission_pre_gate_active(application, prepared.get("context"))
            settled_by = (
                "mention_force_reply" if forced
                else ("admin_bypass" if admin_bypass else ("explicit_mention" if settled else ""))
            )
            result = {
                "status": "skipped", "reason": "explicit_mention",
                "applied_decision": {"action": "reply"}, "suppress_reply": False,
                "admission_settled": settled,
                **({"admission_settled_by": settled_by} if settled_by else {}),
                "elapsed_ms": round((perf_counter() - started) * 1000),
            }
            prepared["laya_decision"] = result
            logger.info(
                "[CompanionV2] Laya 核心接话判断 event_ref=%s turn_id=%s channel=group "
                "status=skipped action=reply reason=explicit_mention elapsed_ms=%s",
                prepared.get("event_ref"), prepared.get("turn_id"), result["elapsed_ms"],
            )
            return result
    resolver = getattr(application, "laya_decision_resolver", None)
    service = None
    facts = None
    at = getattr(prepared.get("native_input"), "at", None) or (now or (lambda: datetime.now(timezone.utc)))()
    prior = (prepared.get("group_admission") or {}).get("semantic_review")
    bundled_decision = prepared.get("_laya_bundle_decision")
    if not isinstance(prior, dict) and isinstance(bundled_decision, dict):
        prior = bundled_decision
        service = prepared.get("_laya_bundle_service")
    reused_presealed = isinstance(presealed, Mapping) and isinstance(presealed.get("result"), dict)
    if reused_presealed:
        result = dict(presealed["result"])
        service = presealed.get("service")
    else:
        result = dict(prior) if isinstance(prior, dict) else {"status": "skipped", "reason": "laya_resolver_unavailable"}
        bundle_reason = str(prepared.get("_laya_bundle_reason") or "")
        bundle_already_failed = (
            prepared.get("_laya_bundle_outcome") == "bundle_failed"
            and bool(prepared.get("_laya_bundle_included_group_decision"))
            and bundle_reason != "laya_astrbot_provider_error"
        )
        try:
            if not isinstance(prior, dict) and bundle_already_failed:
                result = {
                    "status": "failed",
                    "reason": str(prepared.get("_laya_bundle_reason") or "laya_bundle_failed"),
                }
                bundle_elapsed = prepared.get("_laya_bundle_elapsed_ms")
                if (
                    isinstance(bundle_elapsed, (int, float))
                    and not isinstance(bundle_elapsed, bool)
                    and bundle_elapsed >= 0
                ):
                    result["elapsed_ms"] = round(bundle_elapsed)
            elif not isinstance(prior, dict):
                if callable(resolver):
                    service = await asyncio.to_thread(resolver, prepared.get("context"))
                if service is not None:
                    trace = getattr(service, "set_trace", None)
                    if callable(trace):
                        trace(event_ref=prepared.get("turn_id"), source="conversation")
                    facts = await asyncio.to_thread(core_decision_facts, event, prepared, application, at=at)
                    result = await service.decide(facts)
                    if not isinstance(result, dict):
                        raise ValueError("Laya service returned an invalid decision")
        except asyncio.CancelledError:
            raise
        except Exception as error:
            result = {"status": "failed", "reason": getattr(error, "code", type(error).__name__)}
            # LayaSettingsError keeps the actionable cause in `reason` (for example
            # "mode 必须是 ..."); logging only the code turns a configuration
            # mistake into an opaque failure code. The detail never carries user
            # text, so it is safe next to the code.
            detail = getattr(error, "reason", "") if isinstance(error, LayaSettingsError) else ""
            if detail:
                result["reason_detail"] = detail
    if isinstance(prior, dict) and result.get("status") == "ok":
        presealed_style = extract_style_laya_decision(prepared.get("laya_style_decision"))
        if presealed_style:
            merged_decision = {**(result.get("decision") or {}), **presealed_style}
            merged_enabled = {**(result.get("enabled_fields") or {}), **{name: True for name in presealed_style}}
            result = {**result, "decision": merged_decision, "enabled_fields": merged_enabled}
    reply_to_bot = is_reply_to_bot_turn(prepared, facts)
    if (prepared.get("channel") == "group" and not reply_to_bot
            and result.get("status") != "ok"
            and result.get("reason") in _PRE_GATE_FALLBACK_REASONS):
        gate_result = await run_lightweight_group_pre_gate(
            event, prepared, application=application, at=at, facts=facts,
        )
        if gate_result is not None:
            result = gate_result
    active, instruction = decision_advice(result)
    admission = prepared.get("group_admission") if isinstance(prepared.get("group_admission"), Mapping) else {}
    gpolicy = (
        admission.get("participation_policy")
        if isinstance(admission, Mapping) and isinstance(admission.get("participation_policy"), Mapping)
        else {}
    )
    if (
        prepared.get("channel") == "group"
        and not reply_to_bot
        and gpolicy.get("dynamic_decay_enabled") is True
        and active.get("action") in SETTLED_GROUP_REPLY_ACTIONS
    ):
        from companion_v2.conversation.group_interjection import (
            compute_dynamic_interjection_cooldown,
            evaluate_reply_now_naturalness,
            resolve_interjection_preset,
        )

        decision_map = result.get("decision") if isinstance(result.get("decision"), Mapping) else {}
        if "reply_now" not in decision_map:
            rn_service = service
            if rn_service is None and callable(resolver):
                try:
                    rn_service = await asyncio.to_thread(resolver, prepared.get("context"))
                except Exception:
                    rn_service = None
            classify_fn = getattr(rn_service, "classify_questions", None) if rn_service is not None else None
            if callable(classify_fn):
                from companion_v2.decision.prompt import (
                    group_reply_now_question,
                    render_group_reply_now_state,
                )

                current_text = str(
                    prepared.get("text")
                    or getattr(prepared.get("native_input"), "text", "")
                    or getattr(event, "message_str", "")
                    or ""
                )
                rn_limits = resolve_service_decision_context_limits(rn_service)
                rn_state = render_group_reply_now_state(
                    current_text,
                    talking_to=str(prepared.get("talking_to") or (facts.get("talking_to") if isinstance(facts, Mapping) else "") or ""),
                    recent_group_messages=(facts.get("recent_group_messages") if isinstance(facts, Mapping) else ()) or (),
                    recent_initiations_count=len(gpolicy.get("recent_acts") or ()),
                    style_preset=str(gpolicy.get("style_preset") or "tsundere_restrained"),
                    persona_summary=str(prepared.get("persona_summary") or (facts.get("persona_summary") if isinstance(facts, Mapping) else "") or ""),
                    context_limits=rn_limits,
                )
                try:
                    rn_resp = await classify_fn(
                        rn_state,
                        group_reply_now_question(),
                        logical_source="group_reply_now",
                    )
                except Exception:
                    rn_resp = None
                if isinstance(rn_resp, Mapping) and rn_resp.get("status") == "ok":
                    rn_answers = rn_resp.get("answers")
                    rn_ans = rn_answers.get("reply_now") if isinstance(rn_answers, Mapping) else None
                    if isinstance(rn_ans, Mapping):
                        rn_choice_val = str(rn_ans.get("choice") or "").strip()
                        if rn_choice_val in ("reply_now", "stay_silent"):
                            rn_probs = rn_ans.get("probabilities")
                            rn_prob = None
                            if isinstance(rn_probs, Mapping) and isinstance(rn_probs.get("reply_now"), (int, float)) and not isinstance(rn_probs.get("reply_now"), bool):
                                rn_prob = float(rn_probs["reply_now"])
                            elif rn_choice_val == "reply_now":
                                raw_ac = rn_ans.get("answer_confidence")
                                if isinstance(raw_ac, (int, float)) and not isinstance(raw_ac, bool):
                                    rn_prob = float(raw_ac)
                            merged_dec = {**dict(decision_map), "reply_now": rn_choice_val}
                            merged_confs = {
                                **(dict(result.get("confidences")) if isinstance(result.get("confidences"), Mapping) else {}),
                                **({"reply_now": rn_prob} if rn_prob is not None else {}),
                            }
                            result = {
                                **result,
                                "decision": merged_dec,
                                **({"confidences": merged_confs} if merged_confs else {}),
                            }
                            decision_map = merged_dec
        if "reply_now" in decision_map:
            raw_rn = decision_map.get("reply_now")
            raw_choice = raw_rn.get("choice", "") if isinstance(raw_rn, Mapping) else str(raw_rn or "")
            raw_conf = raw_rn.get("confidence") if isinstance(raw_rn, Mapping) else None
            if raw_conf is None and isinstance(result.get("confidences"), Mapping):
                raw_conf = result["confidences"].get("reply_now")
            if raw_conf is None and result.get("reply_now_confidence") is not None:
                raw_conf = result.get("reply_now_confidence")
            preset_id = str(gpolicy.get("style_preset") or "tsundere_restrained")
            preset = resolve_interjection_preset(preset_id)
            raw_threshold = gpolicy.get("reply_now_threshold")
            threshold = float(preset.reply_now_threshold if raw_threshold is None else raw_threshold)
            raw_min_interval = gpolicy.get("min_interval_minutes")
            min_interval_minutes = int(preset.base_interval_minutes if raw_min_interval is None else raw_min_interval)
            raw_used_today = gpolicy.get("used_today")
            used_today = int(0 if raw_used_today is None else raw_used_today)
            raw_max_daily = gpolicy.get("max_daily")
            soft_daily_cap = int(preset.soft_daily_cap if raw_max_daily is None else raw_max_daily)
            raw_step = gpolicy.get("recent_threshold_step")
            threshold_step = float(preset.recent_threshold_step if raw_step is None else raw_step)
            raw_max_mult = gpolicy.get("max_multiplier")
            max_mult = float(preset.max_cooldown_multiplier if raw_max_mult is None else raw_max_mult)
            gate = compute_dynamic_interjection_cooldown(
                base_interval_seconds=max(0, min_interval_minutes) * 60,
                recent_act_timestamps=gpolicy.get("recent_acts") or (),
                at=at,
                used_today=max(0, used_today),
                soft_daily_cap=max(0, soft_daily_cap),
                base_reply_now_threshold=threshold,
                dynamic_decay_enabled=True,
                preset_id=preset.id,
                recent_threshold_step=threshold_step,
                max_multiplier=max_mult,
            )
            allow, rn_reason = evaluate_reply_now_naturalness(
                raw_conf,
                gate=gate,
                choice=raw_choice,
            )
            result = {
                **result,
                "reply_now_naturalness": {
                    "allow": allow,
                    "reason": rn_reason,
                    "choice": raw_choice,
                    "score": raw_conf,
                    "gate": gate.to_dict(),
                },
            }
            if not allow:
                active = {**active, "action": "silent"}
                result["reason"] = result.get("reason") or f"reply_now_{rn_reason}"
    if (prepared.get("channel") == "group" and not reply_to_bot
            and result.get("status") != "ok"
            and active.get("action") not in SETTLED_GROUP_REPLY_ACTIONS | {"wait", "silent"}):
        fail_reason = str(result.get("reason") or "")
        candidate_reason = str(admission.get("reason") or "")
        if fail_reason == "laya_circuit_open":
            # Non-@, non-reply-to-bot group candidates back off safely while the
            # foreground circuit breaker is open instead of fail-opening into a
            # long main-LLM turn that blocks subsequent real @bot mentions.
            active, instruction = {"action": "silent"}, ""
            result = {**result, "circuit_open_backoff": True}
        elif fail_reason == "laya_inference_timeout" and candidate_reason in {"reply_follow_up", "active_follow_up"}:
            native = prepared.get("native_input")
            current_speaker = str(
                getattr(getattr(native, "principal", None), "native_account_id", "") or ""
            ).strip()
            last_addressed = ""
            if isinstance(facts, Mapping):
                returns = facts.get("recent_bot_send_returns")
                if isinstance(returns, (list, tuple)) and returns and isinstance(returns[-1], Mapping):
                    last_addressed = str(returns[-1].get("addressed_speaker_id") or "").strip()
            if not last_addressed and isinstance(admission.get("continuation"), Mapping):
                last_addressed = str(
                    admission["continuation"].get("addressed_speaker_id")
                    or admission["continuation"].get("speaker_id")
                    or ""
                ).strip()
            if not current_speaker or not last_addressed or current_speaker != last_addressed:
                active, instruction = {"action": "silent"}, ""
                result = {**result, "timeout_backoff": True}
    if reply_to_bot and active.get("action") in ("wait", "silent"):
        active = {key: value for key, value in active.items() if key != "action"}
    is_group_wait = (
        prepared.get("channel") == "group"
        and (not reply_to_bot)
        and active.get("action") == "wait"
    )
    suppress_reply = (not reply_to_bot) and active.get("action") in ("wait", "silent")
    if suppress_reply and prepared.get("channel") == "group":
        from companion_v2.conversation.media.output_settings import is_rule_image_request
        native = prepared.get("native_input")
        user_text = str(
            getattr(native, "group_message_text", None)
            or prepared.get("text")
            or getattr(native, "text", "")
            or getattr(event, "message_str", "")
            or ""
        )
        has_img = bool(
            (prepared.get("group_trigger") or {}).get("has_image")
            or getattr(native, "images", ())
        )
        turn_bundle = prepared.get("laya_turn_bundle") or prepared.get("turn_intent_bundle")
        if turn_bundle is None:
            from .turn_intent_router import get_event_turn_intent_bundle
            turn_bundle = get_event_turn_intent_bundle(event)
        if is_rule_image_request(
            user_text,
            has_images=has_img,
            turn_intent_bundle=turn_bundle,
            explicit_only=True,
        ):
            suppress_reply = False
            is_group_wait = False
            active = {**active, "action": "reply"}
            result = {**result, "reason": "explicit_image_request_protected"}
    wait_watch_info = None
    wait_scheduled = False
    if suppress_reply and is_group_wait:
        group_decision = prepared.get("group_capability_decision")
        allow_rhythm = (
            (group_decision is None or getattr(group_decision, "allow_unsolicited_admission", True))
            and not (isinstance(admission, Mapping) and admission.get("admin_bypass") is True)
        )
        rhythm_runtime = (
            (
                prepared.get("group_rhythm_runtime")
                or getattr(application, "group_rhythm_runtime", None)
            )
            if allow_rhythm
            else None
        )
        context = prepared.get("context")
        if rhythm_runtime is not None and context is not None and callable(getattr(rhythm_runtime, "schedule_wait", None)):
            try:
                raw_talk = prepared.get("group_talk_value")
                if raw_talk is None and isinstance(prepared.get("presentation_settings"), Mapping):
                    raw_talk = prepared["presentation_settings"].get("group_talk_value", 0.0)
                watch = rhythm_runtime.schedule_wait(
                    context,
                    now_ts=at.timestamp(),
                    talk_value=raw_talk if raw_talk is not None else 0.0,
                    event=event,
                    prepared=prepared,
                )
                wait_scheduled = bool(getattr(watch, "active", False))
                wait_watch_info = {
                    "active": bool(getattr(watch, "active", False)),
                    "wake_at": getattr(watch, "wake_at", None),
                    "consecutive_waits": int(getattr(watch, "consecutive_waits", 0) or 0),
                    "exhausted": bool(getattr(watch, "exhausted", False)),
                }
            except Exception as error:
                logger.debug(
                    "[CompanionV2] 群聊 wait 观望定时器注册跳过 event_ref=%s error_type=%s",
                    prepared.get("event_ref"),
                    type(error).__name__,
                )
    admission_settled = False
    admission_settled_by = ""
    if prepared.get("channel") == "group" and not suppress_reply:
        if (result.get("status") == "ok" and result.get("reason") != "explicit_image_request_protected"
                and active.get("action") in SETTLED_GROUP_REPLY_ACTIONS):
            admission_settled = True
            admission_settled_by = (
                "lightweight_pre_gate" if result.get("source") == "lightweight_pre_gate" else "laya"
            )
        elif reply_to_bot and group_admission_pre_gate_active(application, prepared.get("context")):
            admission_settled = True
            admission_settled_by = "reply_to_bot"
    result = {
        **result,
        "applied_decision": active,
        "suppress_reply": suppress_reply,
        "wait_scheduled": wait_scheduled,
        **({"wait_watch": wait_watch_info} if wait_watch_info is not None else {}),
        "admission_settled": admission_settled,
        **({"admission_settled_by": admission_settled_by} if admission_settled_by else {}),
    }
    record_application_async = getattr(service, "record_application_async", None)
    record_application = getattr(service, "record_application", None)
    app_payload = {"applied_decision": active, "suppress_reply": result["suppress_reply"]}
    if callable(record_application_async):
        await record_application_async(app_payload)
    elif callable(record_application):
        await asyncio.to_thread(record_application, app_payload)
    result.setdefault("elapsed_ms", round((perf_counter() - started) * 1000))
    prepared["laya_decision"] = result
    if instruction:
        prepared["prompt_instruction"] = (prepared.get("prompt_instruction", "") + "\n\n" + instruction).strip()
    logger.log(logging.WARNING if result["status"] == "failed" else logging.INFO,
        "[CompanionV2] Laya 核心接话判断 event_ref=%s turn_id=%s channel=%s status=%s action=%s reason=%s "
        "reason_detail=%s elapsed_ms=%s",
        prepared.get("event_ref"), prepared.get("turn_id"), prepared.get("channel"), result["status"],
        active.get("action", "not_applied"), result.get("reason", "semantic_classification"),
        result.get("reason_detail") or "-", result["elapsed_ms"])
    return result
