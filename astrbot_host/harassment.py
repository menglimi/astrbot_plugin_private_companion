"""Inbound private-message anti-harassment guard.

The decision page owns the settings, the action ladder and the blacklist
directory; this module is the enforcement point used by the intake handler
before a turn reaches the model.

Counters are per (scope, user) and live only in memory: a restart starts the
windows over, while entries, strikes and audit are durable. Detectors only
produce reasons and evidence; the action comes from ``harassment.action_for``.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
import json
import logging
import math
import threading
from time import time

from companion_v2.decision.prompt import (
    HARASSMENT_TRIAGE_CHOICES,
    harassment_triage_question,
    render_harassment_triage_state,
)
from companion_v2.identity_policy.models import AuthorizationTier
from companion_v2.memory.group.hits import DEFAULT_GROUP_SAFETY_POLICY
from companion_v2.relationships import harassment
from companion_v2.storage.runtime import table_exists

logger = logging.getLogger(__name__)

MAX_TRACKED = 4096
MAX_TEXTS = 20
MAX_STRIKES = 10
HARASSMENT_JUDGE_TIMEOUT_SECONDS = 1.5
HARASSMENT_JUDGE_CATEGORIES = ("safe", "playful", "boundary_push", "harassment")
_CATEGORY_LABELS = {
    "safe": "正常交流",
    "playful": "友好玩笑",
    "boundary_push": "越界试探",
    "harassment": "明确骚扰",
}


def build_harassment_judge_prompt(text: str, *, recent_messages=()) -> str:
    """Compact JSON prompt for optional light-LLM fallback when Laya is unavailable."""
    recent = [str(item).strip()[:200] for item in (recent_messages or ()) if str(item).strip()][-4:]
    payload = {"current_message": str(text or "")[:1200]}
    if recent:
        payload["recent_messages"] = recent
    return (
        "你是私聊防骚扰边界分诊器。仅输出 JSON："
        "{\"category\":\"safe|playful|boundary_push|harassment\",\"confidence\":0到1的小数,\"reason\":\"简短原因\"}。"
        "正常聊天选 safe，熟人调侃玩笑选 playful，持续越界试探选 boundary_push，明确辱骂/性骚扰/威胁/广告轰炸选 harassment。\n"
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    )


def parse_harassment_judge_json(raw: object) -> tuple[str, float | None, str] | None:
    """Parse a bounded JSON classification from an optional light-LLM fallback."""
    if isinstance(raw, dict):
        data = raw
    else:
        text = str(raw or "").strip()
        if text.startswith("```"):
            lines = text.splitlines()
            text = "\n".join(line for line in lines if not line.strip().startswith("```")).strip()
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            return None
    if not isinstance(data, dict):
        return None
    category = str(data.get("category") or "").strip().lower()
    if category not in HARASSMENT_TRIAGE_CHOICES:
        return None
    raw_conf = data.get("confidence")
    confidence: float | None = None
    if type(raw_conf) in (int, float) and not isinstance(raw_conf, bool) and math.isfinite(raw_conf):
        val = float(raw_conf)
        if 0.0 <= val <= 1.0:
            confidence = val
    reason = " ".join(str(data.get("reason") or "").split())[:100]
    return category, confidence, reason


async def classify_harassment_boundary(
    text: str,
    *,
    laya_service=None,
    llm_fallback=None,
    recent_messages=(),
    turn_intent_bundle=None,
    timeout_seconds: float = HARASSMENT_JUDGE_TIMEOUT_SECONDS,
) -> dict:
    """4-way semantic boundary triage (safe / playful / boundary_push / harassment).

    Consumes a fresh piggybacked ``TurnIntentBundle.harassment_triage`` with 0 extra RTT
    when available, otherwise prefers Laya / JEV / Gemini Decision (``auto_jev``),
    silently falling back to an optional routed light LLM, and always failing open.
    """
    cleaned = str(text or "").strip()
    if not cleaned:
        return {"status": "skipped", "reason": "empty_text", "category": None, "confidence": None, "engine": "none"}

    if turn_intent_bundle is not None:
        from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle

        coerced = coerce_turn_intent_bundle(turn_intent_bundle)
        if coerced is not None and coerced.has_head("harassment_triage") and coerced.harassment_triage in HARASSMENT_TRIAGE_CHOICES:
            choice = coerced.harassment_triage
            return {
                "status": "ok",
                "category": choice,
                "confidence": coerced.confidence_for("harassment_triage"),
                "engine": "laya_bundle",
                "reason": _CATEGORY_LABELS.get(choice, choice),
            }

    classify_fn = getattr(laya_service, "classify_questions", None)
    if callable(classify_fn):
        try:
            state = render_harassment_triage_state(cleaned, recent_messages=recent_messages)
            questions = harassment_triage_question()
            result = await asyncio.wait_for(
                classify_fn(
                    state,
                    questions,
                    logical_source="harassment_guard",
                    timeout_seconds=timeout_seconds,
                ),
                timeout=max(0.2, float(timeout_seconds) + 0.2),
            )
            if isinstance(result, dict) and result.get("status") == "ok":
                answer = (result.get("answers") or {}).get("harassment_triage")
                choice = answer.get("choice") if isinstance(answer, dict) else None
                if isinstance(choice, str) and choice in HARASSMENT_TRIAGE_CHOICES:
                    conf = answer.get("answer_confidence")
                    confidence = (
                        float(conf)
                        if type(conf) in (int, float) and not isinstance(conf, bool) and math.isfinite(conf)
                        else None
                    )
                    return {
                        "status": "ok",
                        "category": choice,
                        "confidence": confidence,
                        "engine": f"laya:{result.get('mode') or 'laya'}",
                        "reason": _CATEGORY_LABELS.get(choice, choice),
                    }
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.debug("[CompanionV2] 防骚扰 Laya 语义分诊降级 error_type=%s", type(error).__name__)

    if callable(llm_fallback):
        try:
            prompt = build_harassment_judge_prompt(cleaned, recent_messages=recent_messages)
            raw = llm_fallback(prompt=prompt, text=cleaned, recent_messages=recent_messages)
            if asyncio.iscoroutine(raw):
                raw = await asyncio.wait_for(raw, timeout=max(0.5, float(timeout_seconds)))
            parsed = parse_harassment_judge_json(raw)
            if parsed is not None:
                category, confidence, reason = parsed
                return {
                    "status": "ok",
                    "category": category,
                    "confidence": confidence,
                    "engine": "llm_fallback",
                    "reason": reason or _CATEGORY_LABELS.get(category, category),
                }
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.debug("[CompanionV2] 防骚扰轻量 LLM 回退降级 error_type=%s", type(error).__name__)

    return {"status": "skipped", "reason": "judge_unavailable", "category": None, "confidence": None, "engine": "none"}


class _State:
    __slots__ = ("stamps", "texts", "ments", "links", "media", "short", "strikes", "last_strike", "notice_at")

    def __init__(self):
        self.stamps = []
        self.texts = []
        self.ments = []
        self.links = []
        self.media = []
        self.short = []
        self.strikes = 0
        self.last_strike = 0.0
        self.notice_at = 0.0


class _GroupFloodState:
    __slots__ = ("stamps", "texts", "cooldown_until")

    def __init__(self):
        self.stamps = []
        self.texts = []
        self.cooldown_until = 0.0


def _normalized(text):
    return "".join(char for char in (text or "").casefold() if char.isalnum() or "\u4e00" <= char <= "\u9fff")


class HarassmentGuard:
    def __init__(self):
        self._states: OrderedDict[tuple[str, str], _State] = OrderedDict()
        self._group_states: OrderedDict[tuple[str, str], _GroupFloodState] = OrderedDict()
        self._state_lock = threading.RLock()

    @staticmethod
    def _is_core_tier_user(runtime, user_id: str) -> bool:
        """Return True when *user_id* maps to an active ``AuthorizationTier.CORE`` subject."""
        if runtime is None or not user_id:
            return False
        read_one = getattr(runtime, "read_one", None)
        read_all = getattr(runtime, "read_all", None)
        if not callable(read_one) or not callable(read_all):
            return False
        try:
            if not table_exists(runtime, "subject_access_tiers"):
                return False
            direct = read_one(
                "SELECT 1 FROM subject_access_tiers WHERE subject_id = ? AND tier = ? LIMIT 1",
                (user_id, AuthorizationTier.CORE.value),
            )
            if direct is not None:
                return True
            if not table_exists(runtime, "identity_bindings"):
                return False
            rows = read_all(
                "SELECT payload_json FROM identity_bindings WHERE native_account_id = ? ORDER BY revision DESC LIMIT 16",
                (user_id,),
            )
            for row in rows:
                try:
                    payload = json.loads(row["payload_json"])
                except (TypeError, ValueError, KeyError):
                    continue
                if not isinstance(payload, dict) or payload.get("state") == "revoked":
                    continue
                subject = payload.get("subject")
                if not isinstance(subject, dict):
                    continue
                subject_kind = str(subject.get("kind") or "").strip()
                subject_id = str(subject.get("subject_id") or "").strip()
                if not subject_id:
                    continue
                if subject_kind:
                    hit = read_one(
                        "SELECT 1 FROM subject_access_tiers WHERE subject_kind = ? AND subject_id = ? AND tier = ? LIMIT 1",
                        (subject_kind, subject_id, AuthorizationTier.CORE.value),
                    )
                else:
                    hit = read_one(
                        "SELECT 1 FROM subject_access_tiers WHERE subject_id = ? AND tier = ? LIMIT 1",
                        (subject_id, AuthorizationTier.CORE.value),
                    )
                if hit is not None:
                    return True
        except Exception:
            return False
        return False

    @classmethod
    def _is_exempt_user(cls, runtime, settings, user_id: str, *, authorization_tier=None) -> bool:
        if not settings.get("exempt_admins"):
            return False
        if str(user_id) in harassment._items(settings.get("exempt_ids")):
            return True
        if authorization_tier is AuthorizationTier.CORE:
            return True
        if isinstance(authorization_tier, str) and authorization_tier.strip().lower() == AuthorizationTier.CORE.value:
            return True
        return cls._is_core_tier_user(runtime, str(user_id))

    def _state(self, key):
        with self._state_lock:
            state = self._states.get(key)
            if state is not None:
                self._states.move_to_end(key)
                return state
            state = _State()
            self._states[key] = state
            if len(self._states) > MAX_TRACKED:
                self._states.popitem(last=False)
            return state

    def _group_state(self, key):
        with self._state_lock:
            state = self._group_states.get(key)
            if state is not None:
                self._group_states.move_to_end(key)
                return state
            state = _GroupFloodState()
            self._group_states[key] = state
            if len(self._group_states) > MAX_TRACKED:
                self._group_states.popitem(last=False)
            return state

    @staticmethod
    def _notice_for(settings, state, now: float) -> str:
        """Honor notice_cooldown_hours so repeated violations do not spam warning text."""
        if settings.get("notice_mode") != "text":
            return ""
        text = str(settings.get("notice_text") or "")
        if not text:
            return ""
        cooldown_seconds = max(0.0, float(settings.get("notice_cooldown_hours", 0) or 0)) * 3600.0
        if cooldown_seconds > 0.0 and state.notice_at > 0.0 and (now - state.notice_at) < cooldown_seconds:
            return ""
        state.notice_at = now
        return text

    @staticmethod
    def _window(stamps, now, window):
        return [moment for moment in stamps if now - moment <= window]

    def check_group_member(
        self,
        *,
        scope,
        user_id,
        text="",
        mentions=0,
        now=None,
        burst_window_seconds: float = 5.0,
        burst_max_messages: int = 5,
        duplicate_window_seconds: float = 15.0,
        duplicate_max_repeats: int = 4,
        cooldown_seconds: float = 30.0,
        policy=DEFAULT_GROUP_SAFETY_POLICY,
    ):
        """Lightweight real-time single-member group flood & @-bombardment short cooldown."""
        now_ts = time() if now is None else float(now)
        scope_s, user_s = str(scope or ""), str(user_id or "")
        if not scope_s or not user_s:
            return {"blocked": False}
        state = self._group_state((scope_s, user_s))
        with self._state_lock:
            if state.cooldown_until > now_ts:
                return {
                    "blocked": True,
                    "action": "group_cooldown",
                    "reasons": ("cooldown_active",),
                    "until": state.cooldown_until,
                }
            state.stamps = [m for m in state.stamps if now_ts - m <= burst_window_seconds]
            state.stamps.append(now_ts)
            reasons = []
            if len(state.stamps) > burst_max_messages:
                reasons.append("burst")
            effective_mentions = max(
                int(mentions or 0),
                str(text or "").count(policy.mention_marker),
            )
            if effective_mentions >= policy.mention_threshold:
                reasons.append("mention")
            normalized = _normalized(text)
            if normalized:
                state.texts.append((now_ts, normalized))
            state.texts = [
                (m, val) for m, val in state.texts if now_ts - m <= duplicate_window_seconds
            ][-MAX_TEXTS:]
            if normalized:
                repeats = sum(1 for _, val in state.texts if val == normalized)
                if repeats >= duplicate_max_repeats:
                    reasons.append("duplicate")
            if not reasons:
                return {"blocked": False}
            state.cooldown_until = now_ts + max(5.0, float(cooldown_seconds))
            return {
                "blocked": True,
                "action": "group_cooldown",
                "reasons": tuple(reasons),
                "until": state.cooldown_until,
            }

    def check(self, runtime, *, scope, user_id, text, mentions=0, media=False, now=None, authorization_tier=None):
        """Return {"blocked": bool, "action": str, "reasons": [...], ...} for one message."""
        now = time() if now is None else float(now)
        scope, user_id = str(scope or ""), str(user_id or "")
        if not scope or not user_id or runtime is None:
            # Before the host runtime exists (early message or a host that never
            # initialized) there is no blacklist to read; the guard must not turn
            # a startup path into an exception.
            return {"blocked": False}
        active = harassment.entry_for(runtime, scope, user_id, at=now)
        if active is not None:
            return {"blocked": True, "entry": active, "action": active.get("kind", "block"),
                    "reasons": tuple(active.get("reasons") or ())}
        settings = harassment.read_settings(runtime)
        if not settings.get("enabled"):
            return {"blocked": False}
        if self._is_exempt_user(runtime, settings, user_id, authorization_tier=authorization_tier):
            return {"blocked": False}
        with self._state_lock:
            state = self._state((scope, user_id))
            reasons, details = self._detect(settings, state, text, mentions, media, now)
            if not reasons:
                return {"blocked": False}
            strike, decayed = harassment.strike_for(settings, {"strikes": state.strikes,
                                                               "last_strike": state.last_strike}, now)
            if decayed:
                state.strikes = 0
            state.strikes = min(strike + 1, MAX_STRIKES)
            state.last_strike = now
            current_strikes = state.strikes
        strong = "keyword_strong" in reasons
        action, hours = harassment.action_for(settings, current_strikes, strong=strong)
        evidence = harassment.evidence_text(reasons, details)
        dry = bool(settings.get("dry_run"))
        harassment.record_audit(runtime, scope=scope, user_id=user_id,
                                action=("would_" + action) if dry else action,
                                reasons=reasons, evidence=evidence, at=now)
        if dry:
            return {"blocked": False, "dry_run": True, "action": action, "reasons": tuple(reasons)}
        entry = harassment.add_entry(
            runtime, scope=scope, user_id=user_id, kind=action, reasons=reasons,
            evidence=evidence, strike=current_strikes, hours=hours,
            seconds=settings["cooldown_seconds"] if action == "cooldown" else 0, at=now)
        with self._state_lock:
            notice = self._notice_for(settings, state, now)
        return {"blocked": True, "entry": entry, "action": action, "reasons": tuple(reasons),
                "notice": notice}

    async def check_async(
        self,
        runtime,
        *,
        scope,
        user_id,
        text,
        mentions=0,
        media=False,
        now=None,
        laya_service=None,
        llm_fallback=None,
        recent_messages=(),
        turn_intent_bundle=None,
        timeout_seconds: float = HARASSMENT_JUDGE_TIMEOUT_SECONDS,
        authorization_tier=None,
    ):
        """Run deterministic check + SQLite/regex off the event loop, then optional semantic triage."""
        now_ts = time() if now is None else float(now)
        base = await asyncio.to_thread(
            self.check,
            runtime,
            scope=scope,
            user_id=user_id,
            text=text,
            mentions=mentions,
            media=media,
            now=now_ts,
            authorization_tier=authorization_tier,
        )
        if base.get("blocked") or base.get("dry_run"):
            return base
        scope_s, user_s = str(scope or ""), str(user_id or "")
        if not scope_s or not user_s or runtime is None or not str(text or "").strip():
            return base
        settings = await asyncio.to_thread(harassment.read_settings, runtime)
        if not settings.get("enabled") or not settings.get("judge_enabled"):
            return base
        if await asyncio.to_thread(
            self._is_exempt_user, runtime, settings, user_s, authorization_tier=authorization_tier
        ):
            return base

        triage = await classify_harassment_boundary(
            str(text or ""),
            laya_service=laya_service,
            llm_fallback=llm_fallback,
            recent_messages=recent_messages,
            turn_intent_bundle=turn_intent_bundle,
            timeout_seconds=timeout_seconds,
        )
        if triage.get("status") != "ok":
            return {**base, "judge": triage}
        category = triage.get("category")
        confidence = triage.get("confidence")
        threshold = float(settings.get("judge_threshold", 0.7))
        if category not in ("boundary_push", "harassment"):
            return {**base, "judge": triage}
        if confidence is not None and confidence < threshold:
            return {**base, "judge": triage}

        def _apply_triage():
            with self._state_lock:
                state = self._state((scope_s, user_s))
                strike, decayed = harassment.strike_for(
                    settings, {"strikes": state.strikes, "last_strike": state.last_strike}, now_ts,
                )
                if decayed:
                    state.strikes = 0
                state.strikes = min(strike + 1, MAX_STRIKES)
                state.last_strike = now_ts
                current_strikes = state.strikes
            reasons = ["judge"]
            strong = category == "harassment"
            action, hours = harassment.action_for(settings, current_strikes, strong=strong)
            conf_suffix = f"（{round(confidence * 100)}%）" if confidence is not None else ""
            detail = f"语义分诊：{_CATEGORY_LABELS.get(category, category)}{conf_suffix}"
            evidence = harassment.evidence_text(reasons, detail)
            dry = bool(settings.get("dry_run"))
            harassment.record_audit(
                runtime,
                scope=scope_s,
                user_id=user_s,
                action=("would_" + action) if dry else action,
                reasons=reasons,
                evidence=evidence,
                at=now_ts,
            )
            if dry:
                return {
                    "blocked": False,
                    "dry_run": True,
                    "action": action,
                    "reasons": tuple(reasons),
                    "judge": triage,
                }
            entry = harassment.add_entry(
                runtime,
                scope=scope_s,
                user_id=user_s,
                kind=action,
                reasons=reasons,
                evidence=evidence,
                strike=current_strikes,
                hours=hours,
                seconds=settings["cooldown_seconds"] if action == "cooldown" else 0,
                at=now_ts,
            )
            with self._state_lock:
                notice = self._notice_for(settings, state, now_ts)
            return {
                "blocked": True,
                "entry": entry,
                "action": action,
                "reasons": tuple(reasons),
                "notice": notice,
                "judge": triage,
            }

        return await asyncio.to_thread(_apply_triage)

    def _detect(self, settings, state, text, mentions, media, now):
        reasons, details = [], []
        lowered = (text or "").casefold()
        strong = [word for word in harassment.keywords_strong(settings) if word.casefold() in lowered]
        if strong:
            reasons.append("keyword_strong")
            details.append("强词：%s" % "、".join(strong[:3]))
        weak = [word for word in harassment.keywords_weak(settings) if word.casefold() in lowered]
        if weak:
            reasons.append("keyword_weak")
            details.append("弱词：%s" % "、".join(weak[:3]))
        regex = harassment.regex_hit(settings, text)
        if regex:
            reasons.append("regex")
            details.append("正则：%s" % regex)
        links = harassment.urls(text)
        if links:
            state.links.append((now, len(links)))
        state.links = [(moment, count) for moment, count in state.links
                       if now - moment <= settings["link_window_seconds"]]
        if settings.get("link_enabled") and sum(count for _, count in state.links) > settings["link_max"]:
            reasons.append("link")
            details.append("%d 秒内 %d 条链接" % (settings["link_window_seconds"],
                                                 sum(count for _, count in state.links)))
        state.stamps = self._window(state.stamps, now, max(settings["rate_window_seconds"],
                                                           settings["burst_window_seconds"],
                                                           settings["duplicate_window_seconds"],
                                                           settings["split_window_seconds"]))
        state.stamps.append(now)
        if settings.get("rate_enabled"):
            recent = self._window(state.stamps, now, settings["rate_window_seconds"])
            if len(recent) > settings["rate_max_messages"]:
                reasons.append("rate")
                details.append("%d 秒内 %d 条" % (settings["rate_window_seconds"], len(recent)))
        if settings.get("burst_enabled"):
            recent = self._window(state.stamps, now, settings["burst_window_seconds"])
            if len(recent) > settings["burst_max_messages"]:
                reasons.append("burst")
                details.append("%d 秒内 %d 条" % (settings["burst_window_seconds"], len(recent)))
        normalized = _normalized(text)
        if normalized:
            state.texts.append((now, normalized))
        state.texts = [(moment, value) for moment, value in state.texts
                       if now - moment <= settings["duplicate_window_seconds"]][-MAX_TEXTS:]
        if settings.get("duplicate_enabled") and normalized:
            repeats = sum(1 for _, value in state.texts if value == normalized)
            if repeats >= settings["duplicate_max_repeats"]:
                reasons.append("duplicate")
                details.append("同一句重复 %d 次" % repeats)
        if mentions:
            state.ments.append((now, int(mentions)))
        state.ments = [(moment, count) for moment, count in state.ments
                       if now - moment <= settings["mention_window_seconds"]]
        if settings.get("mention_enabled") and sum(count for _, count in state.ments) > settings["mention_max"]:
            reasons.append("mention")
            details.append("%d 秒内 @ %d 次" % (settings["mention_window_seconds"],
                                                sum(count for _, count in state.ments)))
        if media:
            state.media.append(now)
        state.media = self._window(state.media, now, settings["media_window_seconds"])
        if settings.get("media_enabled") and len(state.media) > settings["media_max"]:
            reasons.append("media")
            details.append("%d 秒内 %d 条媒体" % (settings["media_window_seconds"], len(state.media)))
        short = len(str(text or "").strip()) <= 6
        if short:
            state.short.append(now)
        state.short = self._window(state.short, now, settings["split_window_seconds"])
        if settings.get("split_enabled") and len(state.short) > settings["split_max"]:
            reasons.append("split")
            details.append("%d 秒内 %d 条短消息" % (settings["split_window_seconds"], len(state.short)))
        # 去重并保持稳定顺序，便于页面与证据展示。
        unique = []
        for reason in reasons:
            if reason not in unique:
                unique.append(reason)
        return unique, "；".join(details)

    def record_model_tag(
        self, runtime, *, scope, user_id, reason="", level="harassment", now=None, authorization_tier=None,
    ):
        """Record an optional post-reply model boundary tag when model_tag_enabled is on.

        Feeds the same strike/decay/dry-run/audit/action ladder as deterministic
        checks, without touching the 0ms pre-LLM intake path.
        """
        now = time() if now is None else float(now)
        scope, user_id = str(scope or ""), str(user_id or "")
        if not scope or not user_id or runtime is None:
            return {"recorded": False, "blocked": False}
        settings = harassment.read_settings(runtime)
        if not settings.get("enabled") or not settings.get("model_tag_enabled"):
            return {"recorded": False, "blocked": False}
        if self._is_exempt_user(runtime, settings, user_id, authorization_tier=authorization_tier):
            return {"recorded": False, "blocked": False}
        active = harassment.entry_for(runtime, scope, user_id, at=now)
        if active is not None:
            return {"recorded": False, "blocked": True, "entry": active,
                    "action": active.get("kind", "block"),
                    "reasons": tuple(active.get("reasons") or ())}
        with self._state_lock:
            state = self._state((scope, user_id))
            strike, decayed = harassment.strike_for(settings, {"strikes": state.strikes,
                                                               "last_strike": state.last_strike}, now)
            if decayed:
                state.strikes = 0
            state.strikes = min(strike + 1, MAX_STRIKES)
            state.last_strike = now
            current_strikes = state.strikes
        reasons = ["model_tag"]
        clean_reason = " ".join(str(reason or "").split())[:120]
        clean_level = str(level or "harassment").strip().lower()
        prefix = "模型边界标记(push)" if clean_level == "push" else "模型边界标记"
        detail = f"{prefix}：{clean_reason}" if clean_reason else prefix
        action, hours = harassment.action_for(settings, current_strikes, strong=False)
        evidence = harassment.evidence_text(reasons, detail)
        dry = bool(settings.get("dry_run"))
        harassment.record_audit(runtime, scope=scope, user_id=user_id,
                                action=("would_" + action) if dry else action,
                                reasons=reasons, evidence=evidence, at=now)
        if dry:
            return {"recorded": True, "blocked": False, "dry_run": True,
                    "action": action, "reasons": tuple(reasons)}
        entry = harassment.add_entry(
            runtime, scope=scope, user_id=user_id, kind=action, reasons=reasons,
            evidence=evidence, strike=current_strikes, hours=hours,
            seconds=settings["cooldown_seconds"] if action == "cooldown" else 0, at=now)
        with self._state_lock:
            state.notice_at = now
        return {"recorded": True, "blocked": True, "entry": entry,
                "action": action, "reasons": tuple(reasons)}

    @staticmethod
    def model_tag_instruction(runtime):
        """Return optional prompt note only when anti-harassment model_tag_enabled is active."""
        if runtime is None:
            return ""
        settings = harassment.read_settings(runtime)
        if not (settings.get("enabled") and settings.get("model_tag_enabled")):
            return ""
        return (
            "【隐蔽骚扰边界标记】仅当对方存在持续恶意试探、越界骚扰或反复无视明确拒绝时，"
            "可在回复末尾附带不可见标签 <pc_boundary_flag reason=\"简短原因\"/>（发送前自动剥离）；"
            "普通玩笑、情绪倾诉或单次误会不要标记。"
        )

    def reset(self, scope, user_id):
        key = (str(scope or ""), str(user_id or ""))
        with self._state_lock:
            self._states.pop(key, None)
            self._group_states.pop(key, None)
