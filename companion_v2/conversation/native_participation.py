"""Group participation references derived from native conversation observations."""

from datetime import timedelta
from types import SimpleNamespace

from companion_v2.memory.group.access import owner_key
from companion_v2.execution.models import stamp
from .behavior import prompts as behavior_prompts
from .group_interjection import (ACKNOWLEDGED_STEP, IGNORED_STEP, INTERJECTION, REPEAT_FOLLOW, REPEAT_INTERRUPT,
                                 WEIGHT_MAX, WEIGHT_MIN, WEIGHT_START, addresses_role, day_key,
                                 interjection_state, openings)
from .group_observation import observe, parse_moment
from .group_timing import strip_address_markers
from .group_view_rhythm import UnifiedTranscriptResult, build_unified_group_transcript
from .participation import INSTRUCTION, group_participation_settings
from .participation_prompts import (
    compact_group_hints_facts, compact_interjection_facts, compact_observation_facts,
    group_hints, interjection_instruction, observation_instruction,
)
from .reply_settings import group_safety_settings, group_wakeup_settings


AUTONOMOUS_REASONS = frozenset({
    "interjection", "repeat", "interest", "context_word", "image_interest",
    "cold_group", "behavior", "natural_view", "silent_view",
})


def _act(turn):
    decision = turn.get("participation") or {}
    if decision.get("mode") == "skip" or turn.get("mentioned"):
        return "", ""
    kind = decision.get("act")
    if kind in (INTERJECTION, REPEAT_FOLLOW, REPEAT_INTERRUPT):
        return kind, str(decision.get("signature") or "")
    if decision:
        return "", ""
    # Replies from before the native choose tool was restored still have a
    # genuine native send outcome and their original candidate classification.
    return (INTERJECTION, "") if turn.get("reason") in AUTONOMOUS_REASONS else ("", "")


def _speech_record(turns, visible, *, at, policy, timezone_name):
    acts = [(turn, *_act(turn)) for turn in turns if _act(turn)[0]]
    acts.sort(key=lambda item: item[0]["returned_at"])
    today = day_key(at, timezone_name)
    record = {"used_today": sum(day_key(parse_moment(turn["returned_at"]), timezone_name) == today
                                for turn, _, _ in acts),
              "last_act_at": acts[-1][0]["returned_at"] if acts else "", "weight": WEIGHT_START,
              "repeat": {"signature": "", "acts": 0, "last_act_at": ""}}
    for turn, kind, signature in acts:
        if kind in (REPEAT_FOLLOW, REPEAT_INTERRUPT) and signature:
            previous = record["repeat"]
            moment, last = parse_moment(turn["returned_at"]), parse_moment(previous["last_act_at"])
            same = signature == previous["signature"] and last is not None and (moment - last).total_seconds() <= 600
            record["repeat"] = {"signature": signature, "acts": previous["acts"] + 1 if same else 1,
                                "last_act_at": turn["returned_at"]}
        if policy.feedback_enabled:
            start = parse_moment(turn["returned_at"])
            end = min(at, start + timedelta(seconds=policy.feedback_window_seconds))
            seen = [item for item in visible if start < (parse_moment(item.get("received_at")) or start) <= end]
            acknowledged = any(addresses_role(item.get("text"), policy.address_words) for item in seen)
            if acknowledged or at >= start + timedelta(seconds=policy.feedback_window_seconds):
                step = ACKNOWLEDGED_STEP if acknowledged else -IGNORED_STEP
                record["weight"] = round(min(WEIGHT_MAX, max(WEIGHT_MIN, record["weight"] + step)), 4)
    return record


def speaker_history_instruction(items, current_speaker):
    """Render a short, account-attributed history so names cannot move between speakers."""
    lines = []
    for item in tuple(items or ())[-8:]:
        speaker = str(item.get("speaker_id") or "").strip()
        text = " ".join(str(item.get("text") or "").split())
        if not speaker or not text:
            continue
        lines.append(f"[speaker_id={speaker}] {text[:160]}")
    if not lines:
        return ""
    return ("\n群聊近期原文按账号归属，speaker_id 不同就是不同的人，不能把上一位的称呼、"
            "昵称、话头或情绪安到当前发言者身上。\n" + "\n".join(lines)
            + f"\n本轮 current_group_speaker={current_speaker}；只代表本轮，不代表上面每一个人。")


def compact_speaker_history(items, *, bot_turns=(), display_names=None, timezone_name="Asia/Shanghai"):
    """Compact unified chatroom transcript entries for <companion_v2_context>."""
    transcript = build_unified_group_transcript(
        tuple(items or ())[-16:],
        bot_turns=bot_turns,
        display_names=display_names,
        timezone_name=timezone_name,
    )
    return list(transcript.entries)


def unified_transcript_instruction(
    transcript: UnifiedTranscriptResult,
    current_speaker: str,
    *,
    current_display_name: str = "",
) -> str:
    """Render unified ``[HH:MM][mN][nickname]`` transcript with interleaved ``[我]`` turns."""
    if not transcript.lines:
        return ""
    tail = current_speaker[-4:] if len(current_speaker) > 4 else current_speaker
    current_label = (
        f"{current_display_name}(*{tail})"
        if current_display_name and tail
        else (current_display_name or f"群友(*{tail})" if tail else current_speaker)
    )
    return (
        "\n群聊近期时间线（按时间与发言人区分，[mN] 为消息短别名，[我] 为本角色已发回复；不同成员互不串台）：\n"
        + "\n".join(transcript.lines)
        + f"\n本轮当前发言者：{current_label}；只代表本轮发言，不代表上面所有人。"
    )


def native_participation_turn(participation, context, native_input, settings, *, group_trigger=None,
                              turn_intent_bundle=None, display_names=None, bot_messages=(),
                              timezone_name=None, vision_cache=None, bot_label="我"):
    """Read effective references; the model remains responsible for participation."""
    if turn_intent_bundle is None:
        turn_intent_bundle = getattr(native_input, "turn_intent_bundle", None)
    values = group_participation_settings(participation.runtime, context)
    at = native_input.at
    visible, turns = participation.admission.native_participation_history(
        context, native_input.instruction, at=at, max_age_hours=max(48, values["group_context_max_age_hours"]))
    merged_ids = set(getattr(native_input, "merged_event_ids", ()))
    merged_ids.add(native_input.event_id)
    visible = tuple(item for item in visible if item.get("event_id") not in merged_ids)
    recent_visible = tuple(item for item in visible
                          if (at - parse_moment(item["received_at"])).total_seconds() <= values["group_context_max_age_hours"] * 3600)
    current_text = getattr(native_input, "group_message_text", None) or native_input.text
    current = {"kind": "member", "speaker_id": context.actor.principal.native_account_id,
               "received_at": stamp(at), "text": current_text, "event_id": native_input.event_id}
    visible = (*visible, current) if current not in visible else visible
    recent = [{"type": "group_member_message", **item} for item in recent_visible if item != current]
    recent.extend({"type": "native_group_reply", "turn_id": turn["event_id"], "returned_at": turn["returned_at"]}
                  for turn in turns)
    request = SimpleNamespace(event=SimpleNamespace(received_at=at), images=getattr(native_input, "images", ()),
                              context=SimpleNamespace(materials=()))
    hints = group_hints(request, context, settings, recent, {}, native=True,
                        current_text=current_text, group_trigger=group_trigger)
    if len(merged_ids) > 1:
        hints += ("\n本轮 current_source 已合并同一成员的连续纯文本补话；这些片段是一次表达，"
                  "不代表多次叫你。先按完整意思判断要不要接话；接话时抓重点一次回应，"
                  "不要按换行逐条追答。")
    observation = observe(participation.records, owner=owner_key(context), settings=values,
        items=(*recent_visible, current), at=at, current_speaker=context.actor.principal.native_account_id,
        turn_intent_bundle=turn_intent_bundle)
    hints += observation_instruction(values, observation["facts"], group_safety_settings(settings))
    policy = participation._interjection_policy(values, settings)
    record = _speech_record(turns, visible, at=at, policy=policy, timezone_name=participation.messages.timezone_name)
    mood = (observation["facts"].get("mood") or {}).get("top_mood", "")
    mentioned = group_trigger["mentioned"] if group_trigger is not None else False
    address_text = (strip_address_markers(native_input.text)
                    if group_trigger is not None else native_input.text)
    facts = interjection_state(policy, record, at=at,
        initiative=bool(native_input.text) and not (mentioned or addresses_role(address_text, policy.address_words)),
        reasons=openings(native_input.text, mood_top=mood, turn_intent_bundle=turn_intent_bundle),
        interest_probability=group_wakeup_settings(settings)["group_wakeup_interest_probability"])
    hints += interjection_instruction(facts).replace("已确认", "宿主发送调用已返回的")
    if values["enable_group_repeat_follow"]:
        hints += ("\n群聊复读有独立的跟读和打断动作，由系统按管理员配置直接发送。"
                  "本轮是普通会话，按当前发言意图回应；不要借可见的复读内容扩展话题、解释其中的事实或自行启动复读动作。")
    behavior = participation.behavior.prompt_data(context, native_input, profile=settings.get("group_tool_profile", "full"))
    hints += behavior_prompts.render(behavior)
    act = INTERJECTION if facts["enabled"] and facts["initiative"] else ""
    compact = compact_group_hints_facts(request, context, settings, recent, {}, native=True,
                                        current_text=current_text, group_trigger=group_trigger)
    if len(merged_ids) > 1:
        compact["merged_fragments"] = len(merged_ids)
    obs_compact = compact_observation_facts(values, observation["facts"])
    if obs_compact:
        compact["observation"] = obs_compact
    interject_compact = compact_interjection_facts(facts)
    if interject_compact:
        compact["interjection"] = interject_compact
    if values["enable_group_repeat_follow"]:
        compact["repeat_follow"] = True
    if behavior:
        compact["behavior"] = behavior
    tz_name = timezone_name or getattr(getattr(participation, "messages", None), "timezone_name", "Asia/Shanghai") or "Asia/Shanghai"
    lurking_text = ""
    lurking_total = 0
    lurking_result = None
    lurking_buf = getattr(getattr(participation, "admission", None), "lurking_buffer", None)
    if lurking_buf is not None and values.get("group_lurking_history_enabled", False):
        try:
            inc_recs, last_bot = lurking_buf.read_incremental_lurking_messages(
                context,
                at=at,
                inject_max_messages=values["group_lurking_inject_max_messages"],
                max_age_hours=values["group_context_max_age_hours"],
                exclude_event_ids=tuple(merged_ids),
                bot_turns=bot_messages or turns,
            )
            caption_lookup = {}
            if vision_cache is not None and callable(getattr(vision_cache, "lookup_captions_for_context", None)):
                shas, md5s = [], []
                for rec in inc_recs:
                    for img in (rec.components.get("images") or ()):
                        if isinstance(img, dict):
                            if img.get("sha256"):
                                shas.append(img["sha256"])
                            if img.get("md5"):
                                md5s.append(img["md5"])
                if shas or md5s:
                    caption_lookup = vision_cache.lookup_captions_for_context(
                        context, shas=shas, md5s=md5s,
                    )
            lurking_result = lurking_buf.render_incremental_context(
                context,
                at=at,
                inject_max_messages=values["group_lurking_inject_max_messages"],
                max_age_hours=values["group_context_max_age_hours"],
                exclude_event_ids=tuple(merged_ids),
                bot_turns=bot_messages or turns,
                display_names=display_names,
                bot_label=bot_label,
                timezone_name=tz_name,
                caption_lookup=caption_lookup,
                preloaded=(inc_recs, last_bot),
            )
            lurking_text = lurking_result.text
            lurking_total = lurking_result.total_injected
        except Exception:
            lurking_result = None
            lurking_text = ""
            lurking_total = 0

    transcript = build_unified_group_transcript(
        recent_visible,
        bot_turns=bot_messages or turns,
        display_names=display_names,
        timezone_name=tz_name,
        max_entries=20,
    )
    if lurking_result is not None and lurking_total > 0:
        alias_map = dict(lurking_result.alias_to_message_id)
        alias_meta = dict(lurking_result.alias_to_meta)
        prev_was_self = lurking_result.prev_group_message_was_self
        # Provide compact deduplicated speaker list ONLY; do NOT duplicate transcript
        # lines into compact JSON because Zone C emits `lurking_context_text` cleanly once.
        seen_spk = {}
        for ent in lurking_result.recent_entries:
            sid = str(ent.get("speaker_id") or "").strip()
            if sid and sid not in seen_spk:
                seen_spk[sid] = str(ent.get("speaker") or "").strip()
        if seen_spk:
            compact["recent_speakers"] = [
                {"id": sid, **({"name": name} if name else {})}
                for sid, name in seen_spk.items()
            ]
        compact["lurking_injected_count"] = lurking_total
        transcript_instruction = ""
    else:
        alias_map = dict(transcript.alias_to_message_id)
        alias_meta = dict(transcript.alias_to_meta)
        prev_was_self = bool(transcript.entries and transcript.entries[-1].get("is_self"))
        if transcript.entries:
            compact["recent_speakers"] = list(transcript.entries)
            compact["group_transcript"] = list(transcript.lines)
        current_sid_tmp = context.actor.principal.native_account_id
        current_name_tmp = (display_names or {}).get(current_sid_tmp, "") if isinstance(display_names, dict) else ""
        transcript_instruction = unified_transcript_instruction(
            transcript,
            current_sid_tmp,
            current_display_name=current_name_tmp,
        )
    current_sid = context.actor.principal.native_account_id
    compact["current_speaker"] = current_sid
    return {"instruction": INSTRUCTION + hints
                + transcript_instruction
                + "\n这里的发送记录只证明 AstrBot 发送调用正常返回，不等于平台确认送达；缺失记录不能证明此前无人发言。",
            "compact_facts": compact,
            "lurking_context_text": lurking_text,
            "lurking_total_injected": lurking_total,
            "message_alias_map": alias_map,
            "message_alias_meta": alias_meta,
            "prev_group_message_was_self": prev_was_self,
            "act": act, "signature": ""}
