"""Model-free group candidates and lightweight AstrBot core reply records."""

from collections import deque
from datetime import timedelta
import json

from companion_v2.execution.models import TaskError, digest, stamp
from companion_v2.storage.group_lurking_schema import TABLE as LURKING_TABLE
from companion_v2.storage.runtime import StorageWriterBusyError
from .group_observation import parse_moment
from .group_timing import clean_group_text, repeat_burst, repeat_signature
from .group_questions import question_signal
from .group_followup import FOLLOW_UP_REASONS, progress as followup_progress
from .group_lurking_buffer import DEFAULT_PERSIST_MAX_MESSAGES, GroupLurkingBuffer
from .group_view_rhythm import GroupRhythmLedger, resolve_talk_value
from .peer_echo_breaker import PeerEchoLoopBreaker
from .reply_settings import group_continuation_settings, group_wakeup_settings
from .reset import batch_current, boundary


FOLLOW_UP_SECONDS = 120
MAX_GROUPS = 128
MAX_OBSERVATIONS = 128
PREFIX = "conversation.group_admission.v1:"
CORE_PREFIX = "conversation.group_core_reply.v1:"
REASONS = {"mention": "明确 @ 机器人", "native_wakeup": "命中宿主唤醒词",
           "quoted_reply": "引用机器人发送记录中的群消息", "active_follow_up": "当前成员补充正在处理的任务",
           "native_quote": "宿主识别到引用机器人消息", "mention_all": "宿主配置允许 @ 全体唤醒",
           "reply_follow_up": "群成员可能接续机器人刚发出的回复", "direct_word": "命中配置的直接唤醒词或名称",
           "wake_word_with_other_mention": "正文命中机器人唤醒词或名称，同时 @ 了他人",
           "image_interest": "已开启图片唤醒", "question": "命中群聊问题或求助策略",
           "context_word": "命中配置的群聊相关词", "interest": "命中配置的兴趣词",
           "repeat": "本群复读达到配置阈值", "interjection": "命中已开启的自主插话线索",
           "cold_group": "命中配置的冷群接话策略", "role_choice": "原人格自主判断参与",
           "behavior": "与本角色学到的群聊互动习惯相关",
           "natural_view": "按群活跃度概率窥屏并交由前置判断",
           "silent_view": "群聊静默间隔预测触发自然查看"}
# Images may wake a group on their own only from the midpoint upward. Below it
# the same setting means "images are extra context for a turn that already has a
# textual reason", so 0.2 cannot behave exactly like 1.0.
IMAGE_WAKEUP_MIN_WEIGHT = 0.5

_SEND_STATE_RANK = {
    "not_started": 0,
    "started": 1,
    "failed": 2,
    "ambiguous_ack": 3,
    "returned": 4,
    "unknown": 5,
    "denied": 6,
}


def _promote_send_state(current: str, candidate: str) -> str:
    if _SEND_STATE_RANK.get(candidate, -1) > _SEND_STATE_RANK.get(current, -1):
        return candidate
    return current


def image_wakeup_candidate(wakeup, *, has_image, text):
    """Whether an image alone is a group participation reason.

    Readable text always decides candidacy on its own; an image then stays a
    context hint instead of becoming a second reason to speak. Only a message
    whose visible text is empty (stickers, bare photos) may be admitted by the
    image path, and only when the configured weight reaches the midpoint.
    """
    if not wakeup["group_wakeup_image_enabled"] or not has_image:
        return False
    if clean_group_text(text):
        return False
    return wakeup["group_wakeup_image_weight"] >= IMAGE_WAKEUP_MIN_WEIGHT


class GroupReplyAdmission:
    def __init__(self, messages):
        self.messages, self.runtime = messages, messages.runtime
        self.observations = {}
        self._live_core_events = {}
        self._pending_rhythm_wakes = {}
        self.rhythm = GroupRhythmLedger()
        self.echo_breaker = PeerEchoLoopBreaker()
        self.lurking_buffer = GroupLurkingBuffer(self.runtime)

    def note_rhythm_wake(self, context, *, reason: str, at, ttl_seconds: float = 120.0) -> bool:
        """Record a bounded silent_view / wait_recheck wake pulse for this group."""
        key = self._rhythm_key(context)
        if not key or reason not in ("silent_view", "wait_recheck"):
            return False
        now_ts = at.timestamp() if hasattr(at, "timestamp") else float(at)
        expires_at = now_ts + max(10.0, float(ttl_seconds))
        self._pending_rhythm_wakes[key] = {
            "reason": reason,
            "at": now_ts,
            "expires_at": expires_at,
        }
        while len(self._pending_rhythm_wakes) > MAX_GROUPS:
            self._pending_rhythm_wakes.pop(next(iter(self._pending_rhythm_wakes)))
        return True

    def peek_rhythm_wake(self, context, *, at) -> dict | None:
        key = self._rhythm_key(context)
        entry = self._pending_rhythm_wakes.get(key)
        if not isinstance(entry, dict):
            return None
        now_ts = at.timestamp() if hasattr(at, "timestamp") else float(at)
        if now_ts > float(entry.get("expires_at") or 0.0):
            self._pending_rhythm_wakes.pop(key, None)
            return None
        return dict(entry)

    def consume_rhythm_wake(self, context, *, at) -> str:
        key = self._rhythm_key(context)
        entry = self._pending_rhythm_wakes.pop(key, None)
        if not isinstance(entry, dict):
            return ""
        now_ts = at.timestamp() if hasattr(at, "timestamp") else float(at)
        if now_ts > float(entry.get("expires_at") or 0.0):
            return ""
        return str(entry.get("reason") or "")

    def _echo_group_key(self, context) -> str:
        """Canonical group key matching host outbound scope key for unified echo loop tracking."""
        scope = getattr(context, "scope", None)
        binding = getattr(context, "role_binding", None)
        role = getattr(getattr(binding, "role", None), "subject_id", None)
        if scope and role:
            identifiers = tuple(
                getattr(scope, field, None)
                for field in ("installation_id", "platform", "bot_id", "account_id", "native_scope_id")
            )
            revision = getattr(binding, "revision", None)
            if all(identifiers) and revision is not None:
                return repr((*identifiers, role, revision))
        return self._rhythm_key(context)
    def _rhythm_key(self, context) -> str:
        scope = context.scope
        return ":".join((
            str(scope.installation_id),
            str(scope.platform),
            str(scope.bot_id),
            str(scope.account_id),
            str(scope.native_scope_id),
            str(getattr(scope, "session_id", "")),
            str(getattr(context.role_binding.role, "subject_id", context.role_binding.role)),
            str(getattr(context.role_binding, "revision", 0)),
        ))

    def _key(self, context):
        scope = context.scope
        return (scope.installation_id, scope.platform, scope.bot_id, scope.account_id, scope.native_scope_id,
                scope.session_id, context.role_binding.role, getattr(context.role_binding, "revision", 0))

    def reset_window(self, window, *, reset_at: str = ""):
        route = (window.installation_id, window.platform, window.bot_id, window.account_id,
                 window.native_scope_id, window.session_id)
        for key in tuple(self.observations):
            if key[:6] == route:
                del self.observations[key]
        for key in tuple(self._live_core_events):
            if key[:6] == route:
                del self._live_core_events[key]
        prefix = ":".join((
            str(window.installation_id),
            str(window.platform),
            str(window.bot_id),
            str(window.account_id),
            str(window.native_scope_id),
        )) + ":"
        for rkey in tuple(self.rhythm._groups):
            if rkey.startswith(prefix):
                self.rhythm.reset_group(rkey)
        for rkey in tuple(self._pending_rhythm_wakes):
            if rkey.startswith(prefix):
                self._pending_rhythm_wakes.pop(rkey, None)
        echo_breaker = getattr(self, "echo_breaker", None)
        if echo_breaker is not None and hasattr(echo_breaker, "reset_groups_matching"):
            route_prefix = repr((
                str(window.installation_id),
                str(window.platform),
                str(window.bot_id),
                str(window.account_id),
                str(window.native_scope_id),
            ))[:-1]
            echo_breaker.reset_groups_matching(
                lambda ekey: ekey.startswith(route_prefix) or ekey.startswith(prefix)
            )
        try:
            self.lurking_buffer.reset_window(window, reset_at=reset_at)
        except Exception:
            pass

    def note_live_core_turn(self, context, event_id, *, active):
        if not isinstance(event_id, str) or not event_id:
            return
        key = self._key(context)
        live = self._live_core_events.get(key)
        if active:
            if live is None:
                if len(self._live_core_events) >= MAX_GROUPS:
                    self._live_core_events.pop(next(iter(self._live_core_events)))
                live = []
                self._live_core_events[key] = live
            if event_id not in live:
                live.append(event_id)
                if len(live) > MAX_OBSERVATIONS:
                    del live[:-MAX_OBSERVATIONS]
        elif live is not None:
            if event_id in live:
                live.remove(event_id)
            if not live:
                self._live_core_events.pop(key, None)

    def has_concurrent_or_newer_core_turn(self, context, event_id):
        live = self._live_core_events.get(self._key(context), ())
        return any(other != event_id for other in live)

    def core_reply_conflict(self, context, instruction, *, observed_at, at,
                            inflight_seconds=15, returned_seconds=2):
        """Whether a core group reply is live, or was sent around ``observed_at``.

        Side channels (for example a poke follow-up) use this to yield to the
        main reply path instead of answering the same moment a second time.
        An admitted/inflight turn counts when it started within
        ``inflight_seconds`` before ``observed_at``; a sent turn counts when it
        returned no earlier than ``returned_seconds`` before ``observed_at``.
        """
        if self._live_core_events.get(self._key(context)):
            return True
        inflight_floor = observed_at - timedelta(seconds=inflight_seconds)
        returned_floor = observed_at - timedelta(seconds=returned_seconds)
        for turn in self._current_core_turns(context, instruction, at):
            if turn.get("state") in ("admitted", "inflight"):
                when = parse_moment(turn.get("inflight_at") or turn.get("admitted_at"))
                if when is not None and when >= inflight_floor:
                    return True
                continue
            if (turn.get("send_state") in ("started", "returned", "ambiguous_ack", "unknown")
                    or turn.get("send_returns", 0) > 0
                    or turn.get("ambiguous_sends", 0) > 0):
                when = parse_moment(
                    turn.get("returned_at") or turn.get("ambiguous_at") or turn.get("admitted_at")
                )
                if when is not None and when >= returned_floor:
                    return True
        return False

    def _sample(self, context, reason, probability, event_id, at, text):
        # Repeat observations of one event must keep the same decision. Include
        # the authorized window/role so independent bots do not share a draw.
        if probability <= 0:
            return False
        if probability >= 1:
            return True
        key = [context.key, reason, event_id or [stamp(at), text]]
        return int(digest(key)[:16], 16) / (1 << 64) < probability

    def _lurking_settings(self, context, settings=None) -> tuple[bool, int]:
        cfg = settings if isinstance(settings, dict) else {}
        if "group_lurking_history_enabled" not in cfg or "group_lurking_persist_max_messages" not in cfg:
            try:
                from .participation import group_participation_settings
                resolved = group_participation_settings(self.runtime, context)
                if isinstance(resolved, dict):
                    merged = dict(resolved)
                    merged.update(cfg)
                    cfg = merged
            except Exception:
                pass
        enabled = bool(cfg.get("group_lurking_history_enabled", False))
        raw_max = cfg.get("group_lurking_persist_max_messages", DEFAULT_PERSIST_MAX_MESSAGES)
        persist_max = (
            int(raw_max)
            if isinstance(raw_max, int) and not isinstance(raw_max, bool)
            else DEFAULT_PERSIST_MAX_MESSAGES
        )
        return enabled, persist_max

    def withdraw_observation(self, recall):
        try:
            if not self.lurking_buffer._schema_ready:
                row = self.runtime.read_one(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
                    (LURKING_TABLE,),
                )
                if row is None:
                    return
            self.lurking_buffer.withdraw_message(recall)
        except Exception:
            pass

    def observe(self, context, *, text, speaker_id, received_at, event_id=None, reply_ids=(),
                speaker_name="", speaker_role="", components=None, media_refs=(), message_id="",
                persist_max_messages=None, persist_lurking=False,
                mentions=None, reply_to_id="", quoted_sender_id="", quoted_sender_name="", quoted_text="",
                peer_bot_ids=(), is_known_peer_bot=False):
        reset = boundary(self.runtime, context.scope)
        if reset is not None and stamp(received_at) <= reset["reset_at"]:
            return
        key = self._key(context)
        if key not in self.observations:
            if len(self.observations) >= MAX_GROUPS:
                self.observations.pop(next(iter(self.observations)))
            self.observations[key] = deque(maxlen=MAX_OBSERVATIONS)
        item = {"kind": "member", "speaker_id": speaker_id,
                "received_at": stamp(received_at), "text": clean_group_text(text)}
        if speaker_name:
            item["speaker_name"] = speaker_name
        if event_id is not None:
            item["event_id"] = event_id
        # Preserve lightweight @ and quote attribution in memory observations
        # so decision models see who addressed or quoted whom.
        comp_map = components if isinstance(components, dict) else {}
        comp_reply = comp_map.get("reply") if isinstance(comp_map.get("reply"), dict) else {}
        eff_reply_id = str(
            reply_to_id
            or comp_reply.get("reply_to_message_id")
            or comp_reply.get("id")
            or (reply_ids[0] if reply_ids else "")
            or ""
        ).strip()[:128]
        eff_quoted_sid = str(
            quoted_sender_id
            or comp_reply.get("quoted_sender_id")
            or comp_reply.get("sender_id")
            or ""
        ).strip()[:128]
        eff_quoted_name = " ".join(
            str(
                quoted_sender_name
                or comp_reply.get("quoted_sender_name")
                or comp_reply.get("sender_name")
                or ""
            ).split()
        ).strip()[:48]
        eff_quoted_text = " ".join(
            str(
                quoted_text
                or comp_reply.get("quoted_text")
                or comp_reply.get("text")
                or ""
            ).split()
        ).strip()[:80]
        if eff_reply_id:
            item["reply_to_id"] = eff_reply_id
        if eff_quoted_sid:
            item["quoted_sender_id"] = eff_quoted_sid
        if eff_quoted_name:
            item["quoted_sender_name"] = eff_quoted_name
        if eff_quoted_text:
            item["quoted_text"] = eff_quoted_text
        raw_mentions = mentions if mentions is not None else comp_map.get("mentions")
        if isinstance(raw_mentions, (list, tuple)) and raw_mentions:
            compact_mentions = []
            for entry in raw_mentions[:8]:
                if isinstance(entry, dict):
                    tid = str(entry.get("target_id") or entry.get("qq") or "").strip()[:64]
                    name = " ".join(str(entry.get("name") or "").split()).strip().lstrip("@")[:48]
                    is_self = bool(entry.get("is_self"))
                    if tid or name or is_self:
                        compact_mentions.append({"target_id": tid, "name": name, "is_self": is_self})
                elif isinstance(entry, str) and entry.strip():
                    compact_mentions.append({"target_id": entry.strip()[:64], "name": "", "is_self": False})
            if compact_mentions:
                item["mentions"] = compact_mentions
        if comp_map.get("mention_all") is True:
            item["mention_all"] = True
        queue = self.observations[key]
        is_duplicate = False
        for previous in reversed(queue):
            if previous["speaker_id"] != speaker_id:
                continue
            if ((event_id and previous.get("event_id") == event_id)
                    or (not event_id
                        and previous.get("received_at") == item["received_at"]
                        and previous.get("text") == item["text"])):
                is_duplicate = True
                break
        if not is_duplicate:
            queue.append(item)
            self.rhythm.observe_external_message(
                self._rhythm_key(context),
                timestamp=received_at.timestamp(),
            )
            echo_breaker = getattr(self, "echo_breaker", None)
            if echo_breaker is not None and hasattr(context, "scope"):
                bot_acc = str(getattr(context.scope, "account_id", "") or "").strip()
                inferred_addressed = bool(
                    any(m.get("is_self") is True for m in item.get("mentions", ()) if isinstance(m, dict))
                    or (bot_acc and item.get("quoted_sender_id") == bot_acc)
                )
                echo_breaker.observe_member_message(
                    self._echo_group_key(context),
                    speaker_id,
                    now=received_at.timestamp(),
                    addressed_bot=inferred_addressed,
                    is_known_peer_bot=bool(is_known_peer_bot),
                    extra_peer_ids=tuple(peer_bot_ids or ()),
                    event_id=str(event_id or message_id or ""),
                )
        if persist_lurking:
            try:
                reply_to = str(reply_ids[0]) if reply_ids else ""
                self.lurking_buffer.record_member_message(
                    context,
                    event_id=event_id,
                    message_id=message_id or (event_id or ""),
                    speaker_id=speaker_id,
                    speaker_name=speaker_name,
                    speaker_role=speaker_role,
                    text=str(text or ""),
                    reply_to_id=reply_to,
                    components=components,
                    media_refs=media_refs,
                    received_at=received_at,
                    persist_max_messages=(
                        int(persist_max_messages)
                        if isinstance(persist_max_messages, int) and not isinstance(persist_max_messages, bool)
                        else DEFAULT_PERSIST_MAX_MESSAGES
                    ),
                )
            except StorageWriterBusyError:
                raise
            except Exception:
                pass

    def candidate(self, context, *, text, instruction, at, settings, participation,
                  mentioned=False, native_wakeup=False, mentions_others=False, reply_ids=(),
                  mentions_all=False, quoted_bot=False, quoted_other=False, has_image=False, persona_name="",
                  event_id=None, message_id=None,
                  continuation=None, merged_event_ids=(), turn_intent_bundle=None, group_mood=None,
                  conservative_without_laya=False, mentioned_other_ids=(), quoted_sender_ids=(),
                  mentioned_other_names=None, quoted_sender_id="", quoted_sender_name="", quoted_text_preview="",
                  is_known_peer_bot=False, peer_bot_ids=()):
        self.messages.group_context.authorize(context, self.messages.tasks.now())
        wakeup = group_wakeup_settings(settings)
        quoted_own = self._quoted_reply(context, reply_ids, instruction, at)
        echo_breaker = getattr(self, "echo_breaker", None)
        if echo_breaker is not None and hasattr(context, "scope"):
            sender_id = str(getattr(getattr(getattr(context, "actor", None), "principal", None), "native_account_id", "") or "").strip()
            addressed_now = bool(
                mentioned
                or (
                    not mentions_others
                    and not quoted_other
                    and (quoted_own or quoted_bot or native_wakeup)
                )
            )
            extra_peer_ids = tuple(peer_bot_ids or ())
            if isinstance(settings, dict):
                cfg_peers = settings.get("group_peer_bot_ids")
                if isinstance(cfg_peers, (list, tuple, set, frozenset)):
                    extra_peer_ids = (*extra_peer_ids, *(str(x).strip() for x in cfg_peers if str(x).strip()))
            echo_key = self._echo_group_key(context)
            echo_now = at.timestamp() if hasattr(at, "timestamp") else float(at)
            if addressed_now or is_known_peer_bot or echo_breaker.is_known_peer_bot(sender_id, extra_peer_ids=extra_peer_ids):
                echo_breaker.observe_member_message(
                    echo_key,
                    sender_id,
                    now=echo_now,
                    addressed_bot=addressed_now,
                    is_known_peer_bot=bool(is_known_peer_bot),
                    extra_peer_ids=extra_peer_ids,
                    event_id=str(event_id or message_id or ""),
                )
                echo_decision = echo_breaker.evaluate(
                    echo_key,
                    sender_id,
                    now=echo_now,
                    addressed_bot=addressed_now,
                    is_known_peer_bot=bool(is_known_peer_bot),
                    extra_peer_ids=extra_peer_ids,
                )
                if not echo_decision.allow_bypass:
                    return ""
        if mentioned:
            return "mention"
        # When the speaker explicitly @-mentions another member without @-mentioning
        # the bot, quoting an earlier bot message (e.g. discussing an image the bot
        # sent) must not force-wake and hijack the group queue.
        if not mentions_others and not quoted_other:
            if quoted_own:
                return "quoted_reply"
            if quoted_bot:
                return "native_quote"
        if native_wakeup and not quoted_other and not (mentions_others and not mentions_all):
            return "mention_all" if mentions_all else "native_wakeup"
        compact = clean_group_text(text)
        direct = list(wakeup["group_wakeup_direct_words"])
        if wakeup["group_wakeup_bot_name_enabled"]:
            direct.append(wakeup["group_wakeup_bot_name"] or persona_name)
        if context.actor.principal.native_account_id in wakeup["group_wakeup_primary_member_ids"]:
            direct.extend(wakeup["group_wakeup_owner_direct_words"])
        matches_direct = (wakeup["group_wakeup_enabled"]
                          and any(word and word.casefold() in compact.casefold() for word in direct))
        if matches_direct and not mentions_others:
            return "direct_word"
        if quoted_other or (reply_ids and not (quoted_bot or quoted_own)):
            return ""
        continuation = continuation if continuation is not None else self.continuation_status(
            context, instruction, at, settings=settings, event_id=event_id,
            conservative_without_laya=conservative_without_laya)
        if continuation["limit_reached"]:
            return ""
        if mentions_others:
            if matches_direct:
                return "wake_word_with_other_mention"
            return "behavior" if self._behavior_candidate(context, compact, wakeup, participation) else ""
        if continuation["candidate_reason"]:
            return continuation["candidate_reason"]
        if not wakeup["group_wakeup_enabled"]:
            return ""
        if image_wakeup_candidate(wakeup, has_image=has_image, text=text):
            return "image_interest"
        if not compact or not any(char.isalnum() for char in compact):
            return ""
        excluded = set(merged_event_ids)
        if event_id is not None:
            excluded.add(event_id)
        items = [item for item in self.observations.get(self._key(context), ())
                 if item.get("event_id") not in excluded]
        current = {"kind": "member", "speaker_id": context.actor.principal.native_account_id,
                   "received_at": stamp(at), "text": compact}
        if event_id is not None:
            current["event_id"] = event_id
        if current not in items:
            items.append(current)
        if participation["enable_group_repeat_follow"]:
            burst = repeat_burst(repeat_signature(compact), items, at=at,
                                 window_seconds=participation["group_repeat_window_seconds"])
            count = (burst["distinct"] if participation["group_repeat_count_distinct_users_only"]
                     else burst["count"]) if burst else 0
            if count >= participation["group_repeat_trigger_threshold"]:
                return "repeat"
        if self._behavior_candidate(context, compact, wakeup, participation):
            return "behavior"
        # Without Laya pre-gate, unsolicited weak wakes share a cooldown so group
        # chatter cannot trigger back-to-back bot chime-ins every few seconds.
        weak_wake_cooldown = (
            conservative_without_laya
            and self._within_group_cooldown(
                context,
                instruction,
                at,
                cooldown_seconds=max(wakeup["group_wakeup_cooldown_seconds"], 120),
            )
        )
        # A repeated question or interest keyword is still a literal repeat.
        # Other candidates remain references for the ordinary role reply.
        question = (self.question_reference(context, text=compact, instruction=instruction, at=at,
                                            settings=settings, event_id=event_id,
                                            merged_event_ids=merged_event_ids,
                                            turn_intent_bundle=turn_intent_bundle,
                                            group_mood=group_mood)
                    if wakeup["group_wakeup_question_enabled"] else {"score": 0})
        if (not weak_wake_cooldown and wakeup["group_wakeup_question_enabled"] and question["score"] > 0
                and question.get("public_help") and question["score"] >= wakeup["group_wakeup_question_threshold"]):
            return "question"
        if not weak_wake_cooldown and any(word.casefold() in compact.casefold() for word in wakeup["group_wakeup_context_words"]):
            return "context_word"
        if (not weak_wake_cooldown
                and any(word.casefold() in compact.casefold() for word in wakeup["group_wakeup_interest_keywords"])
                and self._sample(context, "interest", wakeup["group_wakeup_interest_probability"],
                                 event_id, at, compact)):
            return "interest"
        if participation["enable_group_interjection"]:
            from .group_interjection import openings
            signals = openings(compact, turn_intent_bundle=turn_intent_bundle)
            # Broad open_question cues cannot reopen disabled/below-threshold
            # public questions through the independent interjection switch.
            if "refusal" not in signals and "joke_reaction" in signals:
                if weak_wake_cooldown:
                    return ""
                return "interjection"
        if wakeup["group_wakeup_cold_group_enabled"]:
            previous = [parse_moment(item["received_at"]) for item in items if item != current]
            previous = [when for when in previous if when is not None and when < at]
            if previous and (at - max(previous)).total_seconds() >= wakeup["group_wakeup_cold_group_idle_minutes"] * 60:
                return "cold_group"
        # Natural probabilistic view channel (talk_value^2 + turn-debt pacing).
        # Prefer routing through Laya pre-gate; without Laya, stay off by default
        # unless explicitly opted in (and capped conservatively to avoid token burn).
        raw_talk = settings.get("group_talk_value", 0.0) if isinstance(settings, dict) else 0.0
        talk_value = resolve_talk_value(raw_talk, default=0.0)
        allow_without_laya = (
            isinstance(settings, dict)
            and settings.get("group_natural_view_without_laya_enabled") is True
        )
        if talk_value > 0.0 and (not conservative_without_laya or allow_without_laya):
            pending_wake = self.consume_rhythm_wake(context, at=at)
            if pending_wake == "silent_view":
                return "silent_view"
            if pending_wake == "wait_recheck":
                return "natural_view"
            effective_talk = min(talk_value, 0.15) if conservative_without_laya else talk_value
            rhythm_event = str(event_id or digest([stamp(at), compact]))
            view = self.rhythm.evaluate_natural_view(
                self._rhythm_key(context),
                talk_value=effective_talk,
                event_id=rhythm_event,
                forced=False,
            )
            if view.admit:
                return "natural_view"
        return ""

    def record_rhythm_bot_turn(self, context, *, settings=None, talk_value=None, forced=False, at=None):
        """Record a completed bot turn in the per-group rhythm debt ledger."""
        raw_talk = (
            talk_value
            if talk_value is not None
            else (settings.get("group_talk_value", 0.0) if isinstance(settings, dict) else 0.0)
        )
        ts = at.timestamp() if at is not None else None
        return self.rhythm.record_bot_turn(
            self._rhythm_key(context),
            talk_value=resolve_talk_value(raw_talk, default=0.0),
            forced=bool(forced),
            timestamp=ts,
        )

    def check_silent_view(self, context, *, at, settings=None, talk_value=None, seed_id="",
                          min_seconds=15.0, max_seconds=300.0):
        """Evaluate one-shot silence-interval prediction check when group quiets down."""
        raw_talk = (
            talk_value
            if talk_value is not None
            else (settings.get("group_talk_value", 0.0) if isinstance(settings, dict) else 0.0)
        )
        return self.rhythm.check_silent_view(
            self._rhythm_key(context),
            now_ts=at.timestamp(),
            talk_value=resolve_talk_value(raw_talk, default=0.0),
            seed_id=seed_id,
            min_seconds=min_seconds,
            max_seconds=max_seconds,
        )

    def _behavior_candidate(self, context, text, wakeup, participation):
        if not wakeup["group_wakeup_enabled"] or not participation.get("enable_group_behavior_imitation", False):
            return False
        from .behavior import GroupBehavior
        return GroupBehavior(self.messages).candidate(context, text=text)

    def question_reference(self, context, *, text, instruction, at, settings, event_id=None,
                           merged_event_ids=(), turn_intent_bundle=None, group_mood=None):
        wakeup = group_wakeup_settings(settings)
        excluded = set(merged_event_ids)
        if event_id is not None:
            excluded.add(event_id)
        recent = [item for item in self.observations.get(self._key(context), ())
                  if item.get("event_id") not in excluded]
        return question_signal(text, recent=recent, at=at,
            speaker_id=context.actor.principal.native_account_id,
            bot_turns=self._current_core_turns(context, instruction, at),
            cooldown_seconds=wakeup["group_wakeup_cooldown_seconds"],
            turn_intent_bundle=turn_intent_bundle,
            group_mood=group_mood)

    def record(self, context, batch_id, *, reason, mentioned):
        key = PREFIX + batch_id
        with self.runtime.transaction() as connection:
            row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key,)).fetchone()
            saved = json.loads(row["value"]) if row else {"context_key": context.key, "reasons": [], "mentioned": False}
            if saved["context_key"] != context.key:
                raise TaskError("group_admission_changed", "reply admission belongs to another group turn")
            saved["mentioned"] = saved["mentioned"] or mentioned
            if reason in REASONS and reason not in saved["reasons"]:
                saved["reasons"].append(reason)
            connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (key, json.dumps(saved, ensure_ascii=False, sort_keys=True)))

    def recorded(self, context, batch_id):
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (PREFIX + batch_id,))
        saved = json.loads(row["value"]) if row else None
        return saved if saved is not None and saved.get("context_key") == context.key else None

    def mark_logged(self, context, batch_id, stage):
        with self.runtime.transaction() as connection:
            saved = self.recorded(context, batch_id)
            if saved is None:
                return True
            stages = saved.setdefault("logged_stages", [])
            if stage in stages:
                return False
            stages.append(stage)
            connection.execute("UPDATE runtime_metadata SET value = ? WHERE key = ?",
                               (json.dumps(saved, ensure_ascii=False, sort_keys=True), PREFIX + batch_id))
            return True

    def _core_key(self, context):
        return CORE_PREFIX + digest(self._key(context))

    def _core_turns(self, context):
        row = self.runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (self._core_key(context),))
        if row is None:
            return []
        try:
            saved = json.loads(row["value"])
            return saved["turns"] if saved.get("version") == 1 and isinstance(saved.get("turns"), list) else []
        except (TypeError, ValueError, AttributeError):
            return []

    def _save_core_turns(self, connection, context, turns):
        connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (self._core_key(context), json.dumps({"version": 1, "turns": turns[-MAX_OBSERVATIONS:]},
                                               ensure_ascii=False, sort_keys=True)))

    def record_core_reply(self, context, event_id, *, instruction, reason, mentioned, at, continuation=None,
                          talk_value=None):
        """Remember a core turn without opening a V2 batch or delivery task."""
        with self.runtime.transaction() as connection:
            turns = self._core_turns(context)
            saved = next((turn for turn in turns if turn.get("event_id") == event_id), None)
            if saved is not None:
                if (saved.get("context_key") != context.key
                        or saved.get("instruction_digest") != digest(instruction)):
                    raise TaskError("group_admission_changed", "core reply admission belongs to another group turn")
                return saved
            saved = {"event_id": event_id, "context_key": context.key, "scope_key": context.scope.key,
                     "instruction_digest": digest(instruction),
                     "speaker_id": context.actor.principal.native_account_id,
                     "admitted_at": stamp(at), "state": "admitted", "send_state": "not_started",
                     "send_attempts": 0, "send_returns": 0, "unknown_sends": 0, "send_failed": 0,
                     "platform_ids": [], "reason": reason, "mentioned": bool(mentioned), "logged_stages": []}
            if continuation is not None:
                saved["followup_seconds"] = continuation["seconds"]
                saved["followup_base_turns"] = continuation["used_turns"]
            if talk_value is not None:
                saved["talk_value"] = resolve_talk_value(talk_value, default=0.0)
            turns.append(saved)
            self._save_core_turns(connection, context, turns)
            return saved

    def recorded_core_reply(self, context, event_id):
        return next((turn for turn in self._core_turns(context)
                     if turn.get("event_id") == event_id and turn.get("context_key") == context.key), None)

    def mark_core_reply(self, context, event_id, *, stage, at, platform_ids=(), text=None,
                        settings=None, talk_value=None):
        """Record observed host calls, never platform confirmation or retry eligibility."""
        rhythm_record = None
        with self.runtime.transaction() as connection:
            turns = self._core_turns(context)
            saved = next((turn for turn in turns if turn.get("event_id") == event_id
                          and turn.get("context_key") == context.key), None)
            if saved is None:
                return None
            if stage == "inflight" and saved["state"] == "admitted":
                saved.update(state="inflight", inflight_at=stamp(at))
            elif stage == "send_started":
                saved.update(state="inflight", inflight_at=stamp(at))
                saved["send_attempts"] += 1
                saved["send_state"] = _promote_send_state(saved["send_state"], "started")
            elif stage == "send_returned":
                first_return = saved["send_returns"] == 0
                if first_return:
                    saved["first_returned_at"] = stamp(at)
                    previous = followup_progress([turn for turn in self._current_core_turns(
                        context, None, at, instruction_digest=saved["instruction_digest"]) if turn["event_id"] != event_id], at=at,
                                                 seconds=saved.get("followup_seconds", FOLLOW_UP_SECONDS))
                    saved["followup_turns"] = (max(previous["used_turns"], saved.get("followup_base_turns", 0)) + 1
                                               if saved.get("reason") in FOLLOW_UP_REASONS else 0)
                saved["send_returns"] += 1
                saved["returned_at"] = stamp(at)
                saved["send_state"] = _promote_send_state(saved["send_state"], "returned")
                saved["platform_ids"] = list(dict.fromkeys((*saved["platform_ids"], *platform_ids)))[-MAX_OBSERVATIONS:]
                echo_breaker = getattr(self, "echo_breaker", None)
                if first_return and echo_breaker is not None and hasattr(context, "scope"):
                    echo_breaker.observe_bot_reply(
                        self._echo_group_key(context),
                        str(saved.get("speaker_id") or ""),
                        now=at.timestamp() if hasattr(at, "timestamp") else float(at),
                    )
                if isinstance(text, str):
                    clean_sent = clean_group_text(text)
                    if clean_sent:
                        existing_text = str(saved.get("text") or "").strip()
                        combined = f"{existing_text} {clean_sent}".strip() if existing_text else clean_sent
                        saved["text"] = combined[:160]
                if first_return:
                    forced = bool(saved.get("mentioned")) or saved.get("reason") in (
                        "mention", "quoted_reply", "native_quote",
                    )
                    effective_talk = (
                        talk_value
                        if talk_value is not None
                        else (
                            settings.get("group_talk_value")
                            if isinstance(settings, dict) and "group_talk_value" in settings
                            else saved.get("talk_value")
                        )
                    )
                    rhythm_record = (effective_talk, forced)
            elif stage == "send_ambiguous_ack":
                saved["ambiguous_sends"] = saved.get("ambiguous_sends", 0) + 1
                saved["ambiguous_at"] = stamp(at)
                saved["send_state"] = _promote_send_state(saved["send_state"], "ambiguous_ack")
            elif stage == "send_unknown":
                saved["unknown_sends"] += 1
                saved["send_state"] = _promote_send_state(saved["send_state"], "unknown")
            elif stage == "send_denied":
                saved["send_state"] = _promote_send_state(saved["send_state"], "denied")
            elif stage == "send_failed":
                saved["send_failed"] = saved.get("send_failed", 0) + 1
                saved["send_state"] = _promote_send_state(saved["send_state"], "failed")
            elif stage == "completed" and saved["state"] != "completed":
                saved.update(state="completed", completed_at=stamp(at))
            self._save_core_turns(connection, context, turns)
        if stage == "send_returned":
            try:
                lurking_enabled, persist_max = self._lurking_settings(context, settings=settings)
                if lurking_enabled:
                    bot_msg_id = str(platform_ids[0]).strip() if platform_ids else ""
                    self.lurking_buffer.record_bot_reply(
                        context,
                        event_id=str(event_id or ""),
                        message_id=bot_msg_id,
                        text=str(text or "") if isinstance(text, str) else "",
                        received_at=at,
                        persist_max_messages=persist_max,
                    )
            except Exception:
                pass
        if rhythm_record is not None:
            try:
                from . import group_topic_gate
                group_topic_gate.commit_reply(
                    self.runtime,
                    context,
                    at=at,
                    reason=str(saved.get("reason") or ""),
                    sender=str(saved.get("speaker_id") or ""),
                    event_id=event_id,
                    only_if_initialized=True,
                )
            except Exception:
                pass
            effective_talk, forced = rhythm_record
            self.record_rhythm_bot_turn(
                context,
                settings=settings,
                talk_value=effective_talk,
                forced=forced,
                at=at,
            )
        return saved

    def mark_core_reply_logged(self, context, event_id, stage):
        with self.runtime.transaction() as connection:
            turns = self._core_turns(context)
            saved = next((turn for turn in turns if turn.get("event_id") == event_id
                          and turn.get("context_key") == context.key), None)
            if saved is None or stage in saved["logged_stages"]:
                return False
            saved["logged_stages"].append(stage)
            self._save_core_turns(connection, context, turns)
            return True

    def _current_core_turns(self, context, instruction, at, *, instruction_digest=None):
        reset = boundary(self.runtime, context.scope)
        expected_digest = instruction_digest or digest(instruction)
        return [turn for turn in self._core_turns(context)
                if turn.get("scope_key") == context.scope.key
                and turn.get("instruction_digest") == expected_digest
                and (when := parse_moment(turn.get("admitted_at"))) is not None and when <= at
                and (reset is None or stamp(when) > reset["reset_at"])]

    def native_participation_history(self, context, instruction, *, at, max_age_hours=12):
        """Return this authorized window's bounded observations and native sends."""
        self.messages.group_context.authorize(context, self.messages.tasks.now())
        reset = boundary(self.runtime, context.scope)
        key = self._key(context)
        if key not in self.observations:
            try:
                lurking_enabled, _ = self._lurking_settings(context)
                if lurking_enabled:
                    warmed = self.lurking_buffer.load_recent_for_admission(
                        context,
                        at=at,
                        limit=MAX_OBSERVATIONS,
                        max_age_hours=max_age_hours,
                    )
                    if warmed:
                        if len(self.observations) >= MAX_GROUPS:
                            self.observations.pop(next(iter(self.observations)))
                        self.observations[key] = deque(warmed[-MAX_OBSERVATIONS:], maxlen=MAX_OBSERVATIONS)
            except Exception:
                pass
        items = [dict(item) for item in self.observations.get(key, ())
                 if (when := parse_moment(item.get("received_at"))) is not None
                 and 0 <= (at - when).total_seconds() <= max_age_hours * 3600
                 and (reset is None or stamp(when) > reset["reset_at"])]
        turns = [dict(turn) for turn in self._current_core_turns(context, instruction, at)
                 if (when := parse_moment(turn.get("returned_at"))) is not None
                 and 0 <= (at - when).total_seconds() <= max_age_hours * 3600
                 and turn.get("send_state") == "returned" and turn.get("send_returns", 0) > 0]
        return tuple(items), tuple(turns)

    def recent_bot_messages(self, context, instruction, *, at, max_age_hours=12):
        """Return returned core group replies with text for ``[我]`` transcript rendering."""
        _, turns = self.native_participation_history(
            context, instruction, at=at, max_age_hours=max_age_hours,
        )
        enriched = []
        missing_event_ids = []
        for turn in turns:
            copy = dict(turn)
            if not str(copy.get("text") or "").strip() and copy.get("event_id"):
                missing_event_ids.append(str(copy["event_id"]))
            enriched.append(copy)
        if missing_event_ids:
            from .native_history import group_body, group_rows, prefetch_references
            from companion_v2.sources.dependencies import validation_batch
            by_event = {}
            missing = set(missing_event_ids)
            candidates = group_rows(self.runtime, context, kind="assistant", end=stamp(at), limit=64)
            with validation_batch(self.runtime, at):
                matched_obs_ids = [
                    row["observation_id"] for row in candidates
                    if row["event_id"] in missing and row["observation_id"]
                ]
                if matched_obs_ids:
                    prefetch_references(self.runtime, matched_obs_ids, context, at)
                for row in reversed(candidates):
                    eid = row["event_id"]
                    if eid not in missing:
                        continue
                    try:
                        payload = group_body(self.messages, row, context, at)
                    except (TaskError, ValueError, TypeError, KeyError):
                        continue
                    text = clean_group_text(payload["text"])
                    by_event[eid] = (by_event.get(eid, "") + " " + text).strip()[:160]
            for item in enriched:
                if not str(item.get("text") or "").strip():
                    item["text"] = by_event.get(str(item.get("event_id") or ""), "")
        return tuple(item for item in enriched if str(item.get("text") or "").strip())

    def close_wait(self, context, event_id, *, wake_at, at):
        """Close one original, unsent wait. A later event is a separate turn."""
        if not event_id or wake_at is None or at.timestamp() < wake_at:
            return False
        with self.runtime.transaction() as connection:
            turns = self._core_turns(context)
            if not turns:
                return False
            turn = turns[-1]
            choice = turn.get("participation") or {}
            reset = boundary(self.runtime, context.scope)
            if (turn.get("context_key") != context.key or turn.get("event_id") != event_id
                    or turn.get("state") != "completed" or turn.get("send_state") != "not_started"
                    or choice.get("decision_action") != "wait" or choice.get("wait_until") != wake_at
                    or choice.get("wait_closed_at")
                    or (reset and turn.get("admitted_at", "") <= reset["reset_at"])
                    or self.messages.recalls.recalled(context.scope, event_id, turn["speaker_id"])):
                return False
            choice["wait_closed_at"] = stamp(at)
            self._save_core_turns(connection, context, turns)
            return True

    def mark_core_participation(self, context, event_id, *, mode, reason, act="", signature="", source="",
                                decision_action="", wait_until=None):
        """Record the role's actual native choice without a legacy reply batch."""
        with self.runtime.transaction() as connection:
            turns = self._core_turns(context)
            saved = next((turn for turn in turns if turn.get("event_id") == event_id
                          and turn.get("context_key") == context.key), None)
            if saved is not None:
                saved["participation"] = {"mode": mode, "reason": reason, "act": act, "signature": signature}
                if source:
                    saved["participation"]["source"] = source
                if decision_action:
                    saved["participation"]["decision_action"] = decision_action
                if decision_action == "wait" and type(wait_until) in (int, float):
                    saved["participation"]["wait_until"] = wait_until
                self._save_core_turns(connection, context, turns)

    def _intervening_message(self, context, after, at, event_id):
        current_speaker = context.actor.principal.native_account_id
        for item in self.observations.get(self._key(context), ()):
            when = parse_moment(item.get("received_at"))
            if when is None or not after < when <= at:
                continue
            if event_id is not None and item.get("event_id") == event_id:
                continue
            if event_id is None and when == at:
                continue
            if item.get("speaker_id") == current_speaker:
                continue
            return True
        return False

    def _within_group_cooldown(self, context, instruction, at, *, cooldown_seconds):
        if cooldown_seconds <= 0:
            return False
        for turn in reversed(self._current_core_turns(context, instruction, at)):
            if turn.get("send_state") in ("denied", "unknown"):
                continue
            delivered = (
                turn.get("send_returns", 0) > 0
                or turn.get("ambiguous_sends", 0) > 0
            )
            if not delivered:
                continue
            when = parse_moment(
                turn.get("returned_at") or turn.get("ambiguous_at") or turn.get("admitted_at")
            )
            if when is not None and 0 <= (at - when).total_seconds() < cooldown_seconds:
                return True
            break
        return False

    def _core_continuation(
        self,
        context,
        turn,
        at,
        *,
        event_id=None,
        seconds=FOLLOW_UP_SECONDS,
        same_speaker_only=False,
    ):
        returned = turn.get("state") == "completed" and turn.get("send_state") == "returned"
        if (turn.get("scope_key") != context.scope.key
                or (not returned and turn.get("context_key") != context.key)
                or turn.get("reason") == "repeat"
                or turn.get("send_state") in ("unknown", "denied", "failed")):
            return ""
        choice = turn.get("participation") or {}
        if (turn.get("state") == "completed" and turn.get("send_state") == "not_started"
                and choice.get("source") == "laya" and choice.get("decision_action") == "wait"):
            deadline = choice.get("wait_until")
            if choice.get("wait_closed_at") or (deadline is not None and at.timestamp() >= deadline):
                return ""
            when = parse_moment(turn.get("admitted_at"))
            if when is not None and any(item["speaker_id"] != turn["speaker_id"]
                    and when < (parse_moment(item["received_at"]) or when) <= at
                    for item in self.observations.get(self._key(context), ())):
                return ""
            return "active_follow_up" if when is not None and 0 <= (at - when).total_seconds() <= seconds else ""
        if turn.get("state") in ("admitted", "inflight"):
            when = parse_moment(turn.get("inflight_at") or turn.get("admitted_at"))
            if when is not None and any(item["speaker_id"] != turn["speaker_id"]
                    and when < (parse_moment(item["received_at"]) or when) <= at
                    for item in self.observations.get(self._key(context), ())):
                return ""
            return "active_follow_up" if when is not None and 0 <= (at - when).total_seconds() <= seconds else ""
        when = parse_moment(turn.get("returned_at"))
        if (turn.get("state") != "completed" or turn.get("send_state") != "returned"
                or when is None or not 0 <= (at - when).total_seconds() <= seconds):
            return ""
        # When Laya is disabled/unavailable, restrict automatic follow-ups strictly
        # to the member who initiated the previous bot turn so bystander chatter
        # cannot hijack the follow-up window.
        if same_speaker_only and turn.get("speaker_id") != context.actor.principal.native_account_id:
            return ""
        # The first reply after a bot send can come from any group member.
        # Keep that member's short burst together, but stop when another
        # member speaks before the current event.
        if self._intervening_message(context, when, at, event_id):
            return ""
        return "reply_follow_up"

    @staticmethod
    def _is_silent_skip_turn(turn, speaker_id):
        if (turn.get("speaker_id") != speaker_id
                or turn.get("state") != "completed"
                or turn.get("send_state") != "not_started"
                or turn.get("send_attempts", 0) != 0):
            return False
        choice = turn.get("participation") or {}
        if choice.get("mode") != "skip":
            return False
        return not (choice.get("source") == "laya" and choice.get("decision_action") == "wait")

    _EXPLICIT_WAKE_REASONS = frozenset({
        "mention",
        "quoted_reply",
        "native_quote",
        "direct_word",
        "wake_word_with_other_mention",
    })

    def continuation_status(
        self,
        context,
        instruction,
        at,
        *,
        settings,
        event_id=None,
        conservative_without_laya=False,
    ):
        policy = group_continuation_settings(settings)
        seconds = policy["group_conversation_followup_seconds"]
        maximum = policy["group_conversation_followup_max_turns"]
        enabled = policy["group_conversation_followup_enabled"]
        turns = self._current_core_turns(context, instruction, at)
        legacy = self._legacy_followup_turns(context, instruction, at)
        turns = [turn for turn in (*legacy, *turns) if turn.get("event_id") != event_id]
        # When Laya is disabled/unavailable, keep explicit-wake follow-up behavior
        # intact (@mention / quote / direct word) while containing follow-ups that
        # originated from unsolicited weak wakes (interjection / interest / question)
        # so bystanders cannot snowball them into runaway group chatter.
        weak_anchor = False
        if conservative_without_laya and turns:
            for turn in reversed(turns):
                if turn.get("state") == "completed" and turn.get("send_state") == "returned":
                    turn_reason = str(turn.get("reason") or "")
                    if turn_reason and turn_reason not in FOLLOW_UP_REASONS:
                        weak_anchor = turn_reason not in self._EXPLICIT_WAKE_REASONS
                        break
        if weak_anchor:
            seconds = min(seconds, max(20, seconds // 2))
            maximum = min(maximum, 1)
        current = followup_progress(turns, at=at, seconds=seconds)
        limited = enabled and current["used_turns"] + current["pending_turns"] >= maximum
        reason = (
            self._continuation(
                context,
                instruction,
                at,
                event_id=event_id,
                seconds=seconds,
                same_speaker_only=weak_anchor,
            )
            if enabled
            else ""
        )
        if (reason and current["anchor_at"] is not None and not current["active"]
                and turns and turns[-1].get("reason") in FOLLOW_UP_REASONS):
            reason = ""
        return {**current, "enabled": enabled, "seconds": seconds, "max_turns": maximum,
                "limit_reached": limited, "candidate_reason": "" if limited else reason,
                "conservative_without_laya": bool(conservative_without_laya),
                "weak_anchor_contained": bool(weak_anchor)}

    def _legacy_followup_turns(self, context, instruction, at):
        rows = self.runtime.read_all("""SELECT b.batch_id, b.created_at, a.value AS admission,
            MAX(p.delivered_at) AS returned_at
            FROM conversation_flows f JOIN conversation_batches b ON b.batch_id = f.batch_id
            JOIN conversation_parts p ON p.batch_id = b.batch_id AND p.state = 'delivered'
            JOIN conversation_sent_history h ON h.part_id = p.part_id AND h.batch_id = p.batch_id
                AND h.receipt_ref = p.receipt_ref
            JOIN conversation_delivery_receipts r ON r.part_id = p.part_id AND r.receipt_ref = p.receipt_ref
            LEFT JOIN runtime_metadata a ON a.key = ? || b.batch_id
            WHERE f.route_key = ? AND b.role_instruction = ? AND b.state NOT IN ('cancelled', 'invalidated')
                AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?
                AND json_extract(b.context_json, '$.role_binding.revision') = ?
            GROUP BY b.batch_id ORDER BY f.sequence DESC LIMIT 128""",
            (PREFIX, context.scope.key, instruction, context.role_binding.role.subject_id, context.role_binding.revision))
        turns = []
        for row in reversed(rows):
            created = parse_moment(row["created_at"])
            if (created is None or created > at
                    or not batch_current(self.runtime, row["batch_id"], context.scope)):
                continue
            try:
                saved = json.loads(row["admission"]) if row["admission"] else {}
                reasons = saved.get("reasons", []) if isinstance(saved, dict) else []
                if not isinstance(reasons, list):
                    reasons = []
            except (TypeError, ValueError):
                reasons = []
            reason = ("reply_follow_up" if reasons and all(item in FOLLOW_UP_REASONS for item in reasons)
                      else "role_choice")
            turns.append({"event_id": row["batch_id"], "admitted_at": created.isoformat(),
                          "returned_at": row["returned_at"], "send_state": "returned", "send_returns": 1,
                          "reason": reason})
        return turns

    def _continuation(
        self,
        context,
        instruction,
        at,
        *,
        event_id=None,
        seconds=FOLLOW_UP_SECONDS,
        same_speaker_only=False,
    ):
        core = self._current_core_turns(context, instruction, at)
        row = self.runtime.read_one("""SELECT b.*, f.state AS flow_state, f.deadline_at
            FROM conversation_flows f JOIN conversation_batches b ON b.batch_id = f.batch_id
            WHERE f.route_key = ? ORDER BY f.sequence DESC LIMIT 1""", (context.scope.key,))
        if core and (row is None or core[-1]["admitted_at"] >= row["created_at"]):
            speaker = context.actor.principal.native_account_id
            for turn in reversed(core):
                if row is not None and turn["admitted_at"] < row["created_at"]:
                    break
                if turn.get("event_id") == event_id:
                    continue
                result = self._core_continuation(
                    context,
                    turn,
                    at,
                    event_id=event_id,
                    seconds=seconds,
                    same_speaker_only=same_speaker_only,
                )
                if result:
                    return result
                if not self._is_silent_skip_turn(turn, speaker):
                    return ""
            return ""
        if (row is None or row["origin_key"] != context.key or row["role_instruction"] != instruction
                or row["state"] in ("cancelled", "invalidated")
                or not batch_current(self.runtime, row["batch_id"], context.scope)):
            return ""
        admission = self.recorded(context, row["batch_id"])
        if admission and admission["reasons"] == ["repeat"]:
            return ""
        if row["flow_state"] in ("collecting", "generating", "delivering"):
            deadline = parse_moment(row["deadline_at"])
            return "active_follow_up" if deadline is not None and at < deadline else ""
        if row["flow_state"] != "complete":
            return ""
        receipt = self.runtime.read_one("""SELECT MAX(p.delivered_at) AS delivered_at
            FROM conversation_parts p JOIN conversation_sent_history h
                ON h.part_id = p.part_id AND h.batch_id = p.batch_id AND h.receipt_ref = p.receipt_ref
            JOIN conversation_delivery_receipts r ON r.part_id = p.part_id AND r.receipt_ref = p.receipt_ref
            WHERE p.batch_id = ? AND p.state = 'delivered' AND h.origin_key = ?""",
            (row["batch_id"], context.key))
        when = parse_moment(receipt["delivered_at"]) if receipt is not None else None
        if when is None or not 0 <= (at - when).total_seconds() <= seconds:
            return ""
        if self._intervening_message(context, when, at, event_id):
            return ""
        return "reply_follow_up"

    def _quoted_reply(self, context, identifiers, instruction, at):
        if not identifiers:
            return False
        for turn in self._current_core_turns(context, instruction, at):
            when = parse_moment(turn.get("returned_at"))
            if when is not None and when <= at and set(identifiers).intersection(turn.get("platform_ids", ())):
                return True
        rows = self.runtime.read_all("""SELECT p.batch_id, p.delivered_at FROM conversation_parts p
            JOIN conversation_sent_history h
                ON h.part_id = p.part_id AND h.batch_id = p.batch_id AND h.receipt_ref = p.receipt_ref
            JOIN conversation_delivery_receipts r ON r.part_id = p.part_id AND r.receipt_ref = p.receipt_ref
            WHERE p.state = 'delivered' AND p.platform_ref IN ("""
            + ",".join("?" for _ in identifiers) + ") LIMIT 128", tuple(identifiers))
        for row in rows:
            when = parse_moment(row["delivered_at"])
            if when is None or when > at:
                continue
            try:
                self.messages.group_context.original(row["batch_id"], context, instruction, self.messages.tasks.now())
            except TaskError:
                continue
            return True
        return False
