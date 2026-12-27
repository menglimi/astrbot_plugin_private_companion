"""Small model-facing reflection format and independent candidate validation."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import logging
import re
from itertools import count
from zoneinfo import ZoneInfo

from companion_v2.execution.models import TaskError, digest, encode, stamp
from companion_v2.relationships import anniversaries
from companion_v2.sources.privacy import redact_fields, redact_text

from . import codec
from .models import (DISCOURSE_BASES, MAX_SUPERSEDES_TARGETS, MIN_DURABLE_CONFIDENCE,
                     NON_DURABLE_DISCOURSE_BASES, PLAYFUL_SEED_TTL_DAYS, PREDICATE_DOMAINS,
                     TEMPORARY_STATE_TTL_DAYS, text)
from .tools import PROPOSAL_PROPERTIES, decode_proposal

MAX_REFLECTION_PROPOSALS = 16
DEFAULT_REFLECTION_TIMEZONE = "Asia/Shanghai"
logger = logging.getLogger(__name__)


DETAIL_FIELDS = tuple(k for k in PROPOSAL_PROPERTIES if k not in (
    "operation", "evidence_handles", "predicate", "object", "representation",
    "target_atom_id", "expected_revision", "namespace", "visibility", "purpose",
    "defer_until_boundary", "supersedes_targets",
))


def object_schema(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


# Optional semantic qualifications are supplied only when relevant. The host
# supplies identities, operation keys, namespaces and the default policy values.
REFLECTION_SCHEMA = object_schema({
    "summary": {"type": "string"},
    "proposals": {"type": "array", "maxItems": MAX_REFLECTION_PROPOSALS, "items": object_schema({
        "item_id": {"type": ["string", "null"]},
        "operation": {"type": "string", "enum": ["add", "correct", "retract", "no_op"]},
        "evidence_handles": {"type": "array", "items": {"type": "string"}},
        "predicate": {"type": ["string", "null"]},
        "object": {"type": ["string", "null"]},
        "representation": {"type": ["string", "null"]},
        "target": {"type": ["string", "null"]},
        "discourse_basis": {"anyOf": [{"type": "string", "enum": list(DISCOURSE_BASES)}, {"type": "null"}]},
        "confidence": {"anyOf": [{"type": "number", "minimum": 0, "maximum": 1}, {"type": "null"}]},
        "predicate_domain": {"anyOf": [{"type": "string", "enum": list(PREDICATE_DOMAINS)}, {"type": "null"}]},
        "supersedes_targets": {"type": "array", "maxItems": MAX_SUPERSEDES_TARGETS, "items": {"type": "string"}},
        "details": {"type": "array", "items": object_schema({
            "field": {"type": "string", "enum": list(DETAIL_FIELDS)},
            "value": {"anyOf": [{"type": "string"}, {"type": "boolean"}, {"type": "number"}, {"type": "null"},
                {"type": "array", "items": object_schema({"key": {"type": "string"}, "value": {"type": "string"}})}]},
        })},
    })},
    "pending_decisions": {"type": "array", "items": object_schema({
        "operation_id": {"type": "string"}, "decision": {"type": "string", "enum": ["accept", "discard"]},
    })},
    "anniversaries": {"type": "array", "maxItems": 1, "items": object_schema({
        "label": {"type": "string"},
        "reason": {"type": "string"},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "evidence_handle": {"type": "string"},
    })},
})

MAX_SAFETY_HIT_VERDICTS = 32
GROUP_REFLECTION_SCHEMA = object_schema({
    **REFLECTION_SCHEMA["properties"],
    "atmosphere_calibration": {"anyOf": [
        object_schema({
            "joke_guard_false_positive": {"type": "boolean"},
            "tension_false_positive": {"type": "boolean"},
            "reason": {"type": "string"},
        }),
        {"type": "null"},
    ]},
    "safety_hit_verdicts": {"type": "array", "maxItems": MAX_SAFETY_HIT_VERDICTS, "items": object_schema({
        "hit_id": {"type": "string"},
        "verdict": {"type": "string", "enum": ["false_positive", "confirmed"]},
        "reason": {"type": "string"},
    })},
})


class OutputProblem(ValueError):
    def __init__(self, code, path="$", *, detail=None):
        super().__init__(code)
        self.code, self.path, self.detail = code, path, detail


def redact_output(body):
    """Redact escaped JSON strings without repairing structure or duplicate keys."""
    def string(match):
        try:
            safe = redact_text(json.loads(match[0]))
            return json.dumps(safe, ensure_ascii=any(0xD800 <= ord(char) <= 0xDFFF for char in safe))
        except (ValueError, UnicodeError):
            return match[0]
    body = body.encode("utf-8", errors="backslashreplace").decode("utf-8")
    body = re.sub(r'"(?:[^"\\\r\n]|\\.)*"', string, body)
    body = redact_text(body)
    try:
        value = parse_output({"text": body, "finish_reason": "stop"})
    except OutputProblem:
        return body
    changed = False
    def walk(item):
        nonlocal changed
        if isinstance(item, dict):
            for key, val in tuple(item.items()):
                walk(val)
            for label, content in (("predicate", "object"), ("key", "value")):
                if isinstance(item.get(label), str) and isinstance(item.get(content), str):
                    safe = redact_fields({item[label]: item[content]}).get(redact_text(item[label]), "[REDACTED]")
                    if safe != item[content]:
                        item[content], changed = safe, True
        elif isinstance(item, list):
            for val in item:
                walk(val)
    walk(value)
    return encode(value) if changed else body


def parse_output(raw):
    if raw["finish_reason"] != "stop":
        raise OutputProblem("output_" + raw["finish_reason"])
    body = raw["text"].strip()
    # Only remove a single unambiguous outer Markdown wrapper. Never find the
    # first brace, close a truncated object, choose a duplicate key or invent a value.
    lines = body.splitlines()
    if len(lines) >= 3 and lines[0].lower() in ("```json", "```") and lines[-1] == "```":
        body = "\n".join(lines[1:-1]).strip()

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise OutputProblem("duplicate_json_field")
            result[key] = value
        return result

    def constant(_):
        raise OutputProblem("nonfinite_json_number")

    try:
        result = json.loads(body, object_pairs_hook=unique, parse_constant=constant)
        json.dumps(result, ensure_ascii=False).encode("utf-8")
    except OutputProblem:
        raise
    except (ValueError, UnicodeError, RecursionError):
        raise OutputProblem("invalid_json") from None
    if (type(result) is not dict or not {"summary", "proposals"}.issubset(result)
            or set(result) - {"summary", "proposals", "pending_decisions", "anniversaries",
                              "atmosphere_calibration", "safety_hit_verdicts"}):
        raise OutputProblem("invalid_shape")
    try:
        text(result["summary"], "summary", 8192, empty=True)
    except ValueError:
        raise OutputProblem("invalid_summary", "$.summary") from None
    if type(result["proposals"]) is not list or len(result["proposals"]) > MAX_REFLECTION_PROPOSALS:
        raise OutputProblem("invalid_proposals", "$.proposals")
    decisions = result.get("pending_decisions", [])
    if type(decisions) is not list or len(decisions) > 32:
        raise OutputProblem("invalid_decisions", "$.pending_decisions")
    anniversary_items = result.get("anniversaries", [])
    if type(anniversary_items) is not list or len(anniversary_items) > 1:
        raise OutputProblem("invalid_anniversaries", "$.anniversaries")
    return result


class ManifestResolver:
    """Durable aliases point to captured spans, never to a renewed query session."""

    def __init__(self, reflection, manifest):
        self.reflection, self.manifest = reflection, manifest

    def resolve(self, context, _session, handle):
        raw = self.manifest["handles"].get(handle)
        if raw is None:
            raise OutputProblem("unknown_evidence", "evidence_handles")
        evidence = codec.evidence(raw)
        self.reflection.memory.writer.access.evidence(context, evidence, action="memory.reflect")
        return evidence


_CONTEXT_MODES = {"relevant": "relevant", "相关": "relevant", "pinned": "pinned", "置顶": "pinned"}
_POLARITIES = {"positive": "positive", "正面": "positive", "negative": "negative", "负面": "negative",
               "uncertain": "uncertain", "不明确": "uncertain", "unknown": "uncertain"}
_RETENTIONS = {"session": "session", "会话": "session", "short": "short", "短期": "short",
               "durable": "durable", "长期": "durable", "protected": "protected", "保护": "protected"}
# 归因是自由说明里的高频词。模型会写 self / self_report / direct_observation（现场 2026-11-04
# 的三次拒绝都是这一类），而内部合同只认 user / third_party / bot / unknown / observed。
# 别名并进合同值，认不出的直接丢掉走默认值——不能让一个措辞把整条事实判成 invalid_proposal。
_ATTRIBUTIONS = {"user": "user", "self": "user", "用户": "user", "自述": "user", "用户自述": "user",
                 "self_report": "user", "self-reported": "user", "first_person": "user",
                 "observed": "observed", "observation": "observed", "direct_observation": "observed",
                 "直接观察": "observed", "观察": "observed",
                 "third_party": "third_party", "third-party": "third_party", "转述": "third_party", "他人转述": "third_party",
                 "bot": "bot", "角色": "bot", "角色自述": "bot",
                 "unknown": "unknown", "不确定": "unknown"}
_DISCOURSE_BASES = {
    "direct_fact": "direct_fact", "fact": "direct_fact", "事实": "direct_fact", "直接事实": "direct_fact",
    "stable_preference": "stable_preference", "preference": "stable_preference", "稳定偏好": "stable_preference", "偏好": "stable_preference",
    "explicit_plan": "explicit_plan", "plan": "explicit_plan", "明确计划": "explicit_plan", "计划": "explicit_plan",
    "temporary_state": "temporary_state", "temporary": "temporary_state", "临时状态": "temporary_state", "暂时状态": "temporary_state",
    "playful_seed": "playful_seed", "playful_wish": "playful_seed", "试探小念头": "playful_seed", "玩笑愿望": "playful_seed", "俏皮心愿": "playful_seed",
    "joke_or_banter": "joke_or_banter", "joke": "joke_or_banter", "banter": "joke_or_banter", "玩笑": "joke_or_banter", "调侃": "joke_or_banter", "自嘲": "joke_or_banter",
    "roleplay_or_fiction": "roleplay_or_fiction", "roleplay": "roleplay_or_fiction", "fiction": "roleplay_or_fiction", "角色扮演": "roleplay_or_fiction", "作品情节": "roleplay_or_fiction",
    "hypothetical": "hypothetical", "假设": "hypothetical", "假设推演": "hypothetical",
    "venting": "venting", "vent": "venting", "气话": "venting", "发泄": "venting", "情绪发泄": "venting",
}
_PREDICATE_DOMAINS = {
    "identity": "identity", "身份": "identity",
    "preference": "preference", "偏好": "preference",
    "habit": "habit", "习惯": "habit",
    "relationship": "relationship", "关系": "relationship",
    "work_study": "work_study", "work": "work_study", "study": "work_study", "工作": "work_study", "学习": "work_study", "工作学习": "work_study",
    "health": "health", "健康": "health",
    "schedule": "schedule", "日程": "schedule",
    "boundary": "boundary", "边界": "boundary",
    "other": "other", "其他": "other",
}


def _coerce_soft_details(data):
    """Keep a model's soft qualifier from discarding the whole proposal.

    ``details`` is free-form for the model, but the written proposal validates a
    few enums and a number. One stray word such as
    ``context_mode="轻松私聊…"`` used to raise and turn an otherwise valid fact into
    ``invalid_proposal``. Unknown values are dropped here (the dataclass default
    applies), while known aliases and numeric strings are folded into the value
    the internal profile accepts.
    """
    value = data.get("context_mode")
    if value is not None:
        mapped = _CONTEXT_MODES.get(str(value).strip().lower()) if isinstance(value, str) else None
        if mapped is None:
            data.pop("context_mode", None)
        else:
            data["context_mode"] = mapped
    value = data.get("polarity")
    if value is not None:
        mapped = _POLARITIES.get(str(value).strip().lower()) if isinstance(value, str) else None
        if mapped is None:
            data.pop("polarity", None)
        else:
            data["polarity"] = mapped
    value = data.get("retention")
    if value is not None:
        mapped = _RETENTIONS.get(str(value).strip().lower()) if isinstance(value, str) else None
        if mapped is None:
            data.pop("retention", None)
        else:
            data["retention"] = mapped
    value = data.get("attribution")
    if value is not None:
        mapped = _ATTRIBUTIONS.get(str(value).strip().lower()) if isinstance(value, str) else None
        if mapped is None:
            data.pop("attribution", None)
        else:
            data["attribution"] = mapped
    value = data.get("discourse_basis")
    if value is not None:
        mapped = _DISCOURSE_BASES.get(str(value).strip().lower()) if isinstance(value, str) else None
        if mapped is None:
            data.pop("discourse_basis", None)
        else:
            data["discourse_basis"] = mapped
    value = data.get("predicate_domain")
    if value is not None:
        mapped = _PREDICATE_DOMAINS.get(str(value).strip().lower()) if isinstance(value, str) else None
        if mapped is None:
            data.pop("predicate_domain", None)
        else:
            data["predicate_domain"] = mapped
    value = data.get("single_value")
    if value is not None and type(value) is not bool:
        folded = {"true": True, "false": False, "是": True, "否": False}.get(str(value).strip().lower())
        if folded is None:
            data.pop("single_value", None)
        else:
            data["single_value"] = folded
    value = data.get("stability_estimate")
    if value is not None and not isinstance(value, str):
        # The model often emits a numeric stability estimate even though the
        # memory contract stores text.  Normalize it instead of rejecting the
        # whole proposal as invalid_proposal.
        data["stability_estimate"] = str(value)
    return data


def _normalize_validity(data, zone):
    for name in ("valid_from", "valid_to"):
        value = data.get(name)
        if value is None:
            continue
        path = "details." + name
        try:
            raw_value = value.strip() if isinstance(value, str) else value
            iso_value = (
                raw_value[:-1] + "+00:00"
                if isinstance(raw_value, str) and raw_value.endswith(("Z", "z"))
                else raw_value
            )
            moment = datetime.fromisoformat(iso_value)
            if moment.tzinfo is None:
                if name == "valid_to" and isinstance(raw_value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw_value):
                    # Validity is an exclusive upper bound, so keep the full local day.
                    moment += timedelta(days=1)
                local = moment.replace(tzinfo=zone)
                if (local.utcoffset() != local.replace(fold=1).utcoffset()
                        or local.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != moment):
                    raise ValueError("ambiguous or nonexistent local time")
                moment = local
            data[name] = stamp(moment)
        except (ValueError, TypeError, OverflowError):
            raise OutputProblem("invalid_proposal", path,
                                detail="请填写带时区的 ISO 8601 时间，例如 2026-12-06T23:59:59+08:00。") from None
    if data.get("valid_from") and data.get("valid_to") and data["valid_from"] >= data["valid_to"]:
        raise OutputProblem("invalid_proposal", "details.valid_to", detail="结束时间必须晚于开始时间。")


def normalize_proposal(raw, manifest, *, zone=None):
    if type(raw) is not dict:
        raise OutputProblem("invalid_proposal", "proposal", detail="每条提案必须是一个 JSON 对象。")
    data = dict(raw)
    for optional_key in ("discourse_basis", "confidence", "predicate_domain"):
        if optional_key in data and data[optional_key] is None:
            data.pop(optional_key)
    if "details" in data:
        details = data.pop("details")
        if type(details) is not list or len(details) > len(DETAIL_FIELDS):
            raise OutputProblem("invalid_details", "details")
        seen_details = set()
        for detail in details:
            if type(detail) is not dict or set(detail) != {"field", "value"}:
                raise OutputProblem("invalid_details", "details")
            field = detail["field"]
            if type(field) is not str or field not in DETAIL_FIELDS or field in seen_details:
                raise OutputProblem("invalid_details", "details")
            seen_details.add(field)
            if field in data:
                if field in ("confidence", "discourse_basis", "predicate_domain"):
                    continue
                raise OutputProblem("invalid_details", "details")
            value = detail["value"]
            if field == "qualifiers":
                if (type(value) is not list or len(value) > 32 or any(type(v) is not dict or set(v) != {"key", "value"}
                        or type(v["key"]) is not str or type(v["value"]) is not str for v in value)
                        or len({v["key"] for v in value}) != len(value)):
                    raise OutputProblem("invalid_qualifiers", "details.qualifiers")
                value = {v["key"]: v["value"] for v in value}
            data[field] = value
    if "target" in data:
        alias = data.pop("target")
        # no_op means "this fact is already recorded"; models naturally include
        # the target handle.  The contract forbids it, but rejecting the whole
        # proposal produces a partial batch and stalls the remaining sources.
        if data.get("operation") == "no_op":
            alias = None
        if alias is not None:
            if type(alias) is not str or alias not in manifest.get("fact_handles", {}):
                raise OutputProblem("unknown_target", "target")
            if "target_atom_id" in data or "expected_revision" in data:
                raise OutputProblem("ambiguous_target", "target")
            reference = manifest["fact_handles"][alias]
            data.update(target_atom_id=reference["atom_id"], expected_revision=reference["revision"])
    if "supersedes_targets" in data:
        raw_supersedes = data.pop("supersedes_targets")
        if raw_supersedes is not None and data.get("operation") in ("add", "correct"):
            if not isinstance(raw_supersedes, list) or len(raw_supersedes) > MAX_SUPERSEDES_TARGETS:
                raise OutputProblem("invalid_proposal", "supersedes_targets",
                                    detail=f"请填写至多 {MAX_SUPERSEDES_TARGETS} 个要取代的事实编号，无取代时填 []。")
            resolved_supersedes = []
            seen_targets = set()
            if data.get("target_atom_id") is not None and data.get("expected_revision") is not None:
                seen_targets.add((data["target_atom_id"], data["expected_revision"]))
            fact_handles = manifest.get("fact_handles", {})
            for entry in raw_supersedes:
                if type(entry) is str:
                    if entry not in fact_handles:
                        raise OutputProblem("unknown_target", "supersedes_targets")
                    ref = fact_handles[entry]
                    pair = (ref["atom_id"], ref["revision"])
                elif (type(entry) is dict and set(entry) == {"atom_id", "revision"}
                      and type(entry["atom_id"]) is str and type(entry["revision"]) is int):
                    ref = {"atom_id": entry["atom_id"], "revision": entry["revision"]}
                    pair = (ref["atom_id"], ref["revision"])
                else:
                    raise OutputProblem("invalid_proposal", "supersedes_targets",
                                        detail="每个被取代的事实都要引用清单中的 f 编号。")
                if pair not in seen_targets:
                    seen_targets.add(pair)
                    resolved_supersedes.append({"atom_id": ref["atom_id"], "revision": ref["revision"]})
            if resolved_supersedes:
                data["supersedes_targets"] = resolved_supersedes
    for key in ("predicate", "object", "representation"):
        if data.get(key, "") is None:
            data.pop(key)
    if any(data.get(key) is not None for key in ("valid_from", "valid_to")):
        _normalize_validity(data, zone or ZoneInfo(DEFAULT_REFLECTION_TIMEZONE))
    return _coerce_soft_details(data)


def _groups(data, manifest):
    groups = set()
    if type(data) is not dict or "details" in data or "target" in data:
        return groups
    target_ids = []
    target = data.get("target_atom_id")
    if isinstance(target, str):
        target_ids.append(target)
    supersedes = data.get("supersedes_targets")
    if isinstance(supersedes, list):
        target_ids.extend(ref["atom_id"] for ref in supersedes
                          if isinstance(ref, dict) and isinstance(ref.get("atom_id"), str))
    for atom_id in target_ids:
        groups.add("target:" + atom_id)
        for fact in manifest.get("fact_records", {}).values():
            if fact["atom_id"] == atom_id:
                groups.add("fact:" + fact["fact_key"])
    if isinstance(data.get("predicate"), str) and data["predicate"]:
        groups.add("fact:" + digest([data.get("namespace", "personal"), data.get("subject", "self"),
                                     data["predicate"], data.get("qualifiers", {})]))
    if data.get("operation") == "no_op":
        groups.add("no_op")
    return groups


def _apply_epistemic_guardrail(proposal, *, now):
    """Enforce deterministic epistemic rules on reflection proposals.

    Returns ``(proposal, skipped_reason)``. Non-durable discourse bases and
    low-confidence durable proposals are cleanly skipped (audited without
    triggering format-repair retry storms); temporary states are deterministically
    downgraded to bounded ``short`` retention.
    """
    if proposal.operation not in ("add", "correct"):
        return proposal, None
    if (proposal.discourse_basis in NON_DURABLE_DISCOURSE_BASES
            and proposal.retention in ("durable", "protected")):
        return proposal, "epistemic_non_durable"
    if proposal.discourse_basis in ("temporary_state", "playful_seed"):
        if proposal.retention == "protected":
            return proposal, "epistemic_temporary_cannot_protect"
        ttl_days = PLAYFUL_SEED_TTL_DAYS if proposal.discourse_basis == "playful_seed" else TEMPORARY_STATE_TTL_DAYS
        if proposal.retention in ("durable", "short"):
            max_expiry = now + timedelta(days=ttl_days)
            valid_to = proposal.valid_to
            if valid_to is not None and valid_to <= now:
                return proposal, "epistemic_temporary_expired"
            if valid_to is None or valid_to > max_expiry:
                valid_to = max_expiry
            if proposal.valid_from is not None and valid_to <= proposal.valid_from:
                valid_to = proposal.valid_from + timedelta(days=ttl_days)
            if proposal.retention != "short" or proposal.valid_to != valid_to:
                proposal = replace(proposal, retention="short", valid_to=valid_to)
    if (proposal.retention in ("durable", "protected")
            and proposal.confidence < MIN_DURABLE_CONFIDENCE):
        return proposal, "epistemic_low_confidence"
    return proposal, None


def proposal_for_repair(proposal, manifest):
    data = {k: v for k, v in proposal.items() if k in PROPOSAL_PROPERTIES}
    handles = manifest.get("handles") or {"s" + str(index + 1): evidence for index, evidence in enumerate(manifest["evidence"])}
    data["evidence_handles"] = [alias for alias, evidence in handles.items() if evidence in proposal["evidence"]]
    if proposal.get("target"):
        data.update(target_atom_id=proposal["target"]["atom_id"], expected_revision=proposal["target"]["revision"])
    return data


def _validate_group_calibration(output, manifest):
    """Extract bounded, whitelisted group atmosphere calibration & safety-hit verdicts."""
    calibration = None
    raw_cal = output.get("atmosphere_calibration")
    if isinstance(raw_cal, dict):
        joke_fp = raw_cal.get("joke_guard_false_positive") is True
        tension_fp = raw_cal.get("tension_false_positive") is True
        reason = redact_text(" ".join(str(raw_cal.get("reason") or "").split())[:240])
        if joke_fp or tension_fp:
            calibration = {
                "joke_guard_false_positive": joke_fp,
                "tension_false_positive": tension_fp,
                "reason": reason,
            }
    allowed_hits = set(manifest.get("safety_hit_ids") or ())
    verdicts = []
    seen_hits = set()
    raw_verdicts = output.get("safety_hit_verdicts")
    if isinstance(raw_verdicts, list) and allowed_hits:
        for entry in raw_verdicts[:MAX_SAFETY_HIT_VERDICTS]:
            if not isinstance(entry, dict):
                continue
            hit_id = entry.get("hit_id")
            verdict = entry.get("verdict")
            if (type(hit_id) is not str or hit_id not in allowed_hits or hit_id in seen_hits
                    or verdict not in ("false_positive", "confirmed")):
                continue
            seen_hits.add(hit_id)
            reason = redact_text(" ".join(str(entry.get("reason") or "").split())[:240])
            verdicts.append({"hit_id": hit_id, "verdict": verdict, "reason": reason})
    return calibration, verdicts


def validate_output(reflection, context, manifest, output):
    candidates, identifiers = [], {}
    resolver = ManifestResolver(reflection, manifest)
    allowed = manifest.get("repair_item_ids")
    now = reflection.tasks.now()
    zone = ZoneInfo(DEFAULT_REFLECTION_TIMEZONE)
    try:
        settings = reflection.memory.settings.read(context)[0] if reflection.memory.settings else {}
        zone = ZoneInfo(settings.get("memory.reflection_timezone", DEFAULT_REFLECTION_TIMEZONE))
    except Exception:
        pass
    for index, entry in enumerate(output["proposals"]):
        identifier = entry.get("item_id") if isinstance(entry, dict) else None
        # Repair IDs refer to existing receipts. Ignore extras before grouping
        # so an unnumbered item can neither claim a slot nor block a valid one.
        if allowed is not None and (type(identifier) is not str or identifier not in allowed
                                    or identifier.startswith(("pending:", "anniversary:")) or identifier == "anniversary-1"):
            continue
        raw, normalized = entry, entry
        problem, proposal, skipped_reason = None, None, None
        stage = "format"
        try:
            if type(entry) is not dict:
                raise OutputProblem("invalid_proposal", "proposal", detail="每条提案必须是一个 JSON 对象。")
            if "proposal" in entry:
                if set(entry) != {"item_id", "proposal"}:
                    raise OutputProblem("invalid_proposal", "proposal", detail="嵌套提案的外层只填写 item_id 和 proposal。")
                raw = entry["proposal"]
            else:
                raw = {k: v for k, v in entry.items() if k != "item_id"}
                identifier = identifier or f"item-{index + 1:04d}"
            text(identifier, "item_id", 128)
            if identifier.startswith(("pending:", "anniversary:")) or identifier == "anniversary-1":
                raise OutputProblem("invalid_item_id")
            normalized = normalize_proposal(raw, manifest, zone=zone)
            subject = normalized.get("subject", "self")
            if not isinstance(subject, str) or (subject != "self" and not subject.startswith("entity:")):
                raise OutputProblem("invalid_proposal", "details.subject",
                                    detail="subject 使用 self 或有来源的 entity: 引用，第三方归因写在 attribution。")
            if (normalized.get("discourse_basis") in ("temporary_state", "playful_seed")
                    and normalized.get("valid_to") is None
                    and (normalized.get("retention") in (None, "short", "durable"))):
                ttl_days = PLAYFUL_SEED_TTL_DAYS if normalized.get("discourse_basis") == "playful_seed" else TEMPORARY_STATE_TTL_DAYS
                normalized["retention"] = "short"
                normalized["valid_to"] = stamp(now + timedelta(days=ttl_days))
            if normalized.get("retention") == "short" and normalized.get("valid_to") is None:
                raise OutputProblem("invalid_proposal", "details.valid_to",
                                    detail="retention=short 时请在 details 中补充 valid_to，使用晚于 valid_from 且带时区的到期时间。")
            stage = "decode"
            proposal = decode_proposal(resolver, context, "", normalized)
            stage = "validate"
            proposal = reflection.memory.writer.prepare_proposal(proposal)
            proposal, skipped_reason = _apply_epistemic_guardrail(proposal, now=now)
            if skipped_reason is None:
                action = {"correct": "memory.correct", "retract": "memory.retract"}.get(proposal.operation, "memory.propose")
                reflection.memory.writer._validate_proposal(context, proposal, action)
                if proposal.target:
                    # Validate the exact version before deciding independent groups.
                    reflection.memory.writer._head(context, proposal.target)
        except OutputProblem as error:
            problem = {"code": error.code, "path": error.path}
            if error.detail:
                problem["detail"] = error.detail
        except (TaskError, ValueError, TypeError, KeyError) as error:
            code = error.code if isinstance(error, TaskError) else "invalid_proposal"
            detail = redact_text(" ".join(str(error).split()))[:240]
            problem = {"code": code, "path": "proposal", **({"detail": detail} if detail else {})}
        if problem and problem["code"] == "invalid_proposal":
            problem.setdefault("detail", {
                "format": "核对提案结构，details 中每个 field 仅填写一次并提供对应的 value。",
                "decode": "核对 operation、evidence_handles、事实字段和目标编号是否符合提案格式。",
                "validate": "核对来源与目标版本，以及事实的置信度、保留方式和有效期。",
            }[stage])
            logger.warning("记忆反思提案校验失败 code=invalid_proposal index=%d stage=%s path=%s",
                           index + 1, stage, problem["path"])
        if (type(identifier) is not str or not identifier.strip() or len(identifier) > 128
                or problem and problem["code"] == "invalid_item_id"):
            identifier = "item-" + str(index + 1).zfill(4)
        candidate = {"item_id": identifier, "raw": raw, "groups": set() if skipped_reason else _groups(normalized, manifest),
                     "proposal": json.loads(encode(proposal)) if proposal else None, "problem": problem,
                     "skipped_reason": skipped_reason, "kind": "proposal"}
        candidates.append(candidate)
        identifiers.setdefault(identifier, []).append(candidate)
    rejected = []
    anniversary_ids = {key for key in allowed or () if key == "anniversary-1" or key.startswith("anniversary:")}
    anniversary_candidates, anniversary_rejected = anniversaries.validate_candidates(
        output.get("anniversaries", []) if allowed is None or anniversary_ids else [], context=context,
        resolve_evidence=lambda handle: resolver.resolve(context, None, handle),
        timezone_name=zone.key, at=now)
    if allowed is not None and "anniversary-1" not in anniversary_ids:
        anniversary_candidates = [item for item in anniversary_candidates if item["item_id"] in anniversary_ids]
        anniversary_rejected = []
    rejected.extend(anniversary_rejected)
    pending = {v["operation_id"]: v for v in manifest.get("pending", [])}
    for index, decision in enumerate(output.get("pending_decisions", [])):
        operation_id = decision.get("operation_id") if isinstance(decision, dict) else None
        identifier = "pending:" + operation_id if isinstance(operation_id, str) else None
        if allowed is not None and identifier not in allowed:
            continue
        groups, problem = set(), None
        try:
            if type(decision) is not dict or set(decision) != {"operation_id", "decision"}:
                raise OutputProblem("invalid_decision")
            if type(operation_id) is not str or operation_id not in pending or decision["decision"] not in ("accept", "discard"):
                raise OutputProblem("invalid_decision")
            proposal = pending[operation_id]["proposal"]
            groups = {"fact:" + codec.proposal(proposal).fact_key}
            if proposal.get("target"):
                groups.add("target:" + proposal["target"]["atom_id"])
        except (ValueError, TypeError, KeyError):
            if allowed is None:
                identifier = "decision-" + str(index + 1)
            problem = {"code": "invalid_decision", "path": "pending_decisions"}
        candidate = {"item_id": identifier, "raw": decision, "groups": groups,
                     "problem": problem, "kind": "decision"}
        candidates.append(candidate)
        identifiers.setdefault(identifier, []).append(candidate)
    reserved_ids = set(identifiers)
    generated_ids = (f"item-{number:04d}" for number in count(1))
    duplicates = set()
    for shared in identifiers.values():
        if len(shared) < 2:
            continue
        first, *others = shared
        if allowed is None and first["kind"] == "proposal":
            # Fresh proposals have no earlier receipts to bind. Give each its own ID.
            for candidate in others:
                identifier = next(value for value in generated_ids if value not in reserved_ids)
                reserved_ids.add(identifier)
                candidate["item_id"] = identifier
            continue
        # Repair IDs and pending decisions identify existing work. Identical
        # repeats count once. Competing versions of an item need resolution.
        duplicates.update(id(candidate) for candidate in others)
        if any(candidate["raw"] != first["raw"] for candidate in others):
            first["raw"] = [candidate["raw"] for candidate in shared]
            first["groups"].update(*(candidate["groups"] for candidate in others))
            path = "proposals" if first["kind"] == "proposal" else "pending_decisions"
            first["problem"] = {"code": "duplicate_item_id", "path": path}
    candidates = [candidate for candidate in candidates if id(candidate) not in duplicates]
    targets = {}
    for candidate in candidates:
        for group in candidate["groups"]:
            if group.startswith("target:"):
                targets.setdefault(group, []).append(candidate)
    for shared in targets.values():
        if len(shared) > 1:
            for candidate in shared:
                candidate["problem"] = {"code": "conflicting_target", "path": "target"}
    decision_groups = set().union(*(c["groups"] for c in candidates if c["kind"] == "decision"))
    for candidate in candidates:
        if candidate["kind"] == "proposal" and not candidate["problem"] and candidate["groups"] & decision_groups:
            candidate["problem"] = {"code": "overlapping_pending_decision", "path": "proposal"}
    # Do not split a change with an unresolved dependent/conflicting member.
    # An unidentifiable bad item may affect any fact, so keep that batch together.
    blocked = set().union(*(c["groups"] for c in candidates if c["problem"]))
    unknown = any(c["problem"] and not c["groups"] for c in candidates)
    changed = True
    while changed:
        changed = False
        for candidate in candidates:
            if not candidate["problem"] and (unknown or blocked & candidate["groups"]):
                candidate["problem"] = {"code": "related_item_unresolved", "path": "proposal"}
                blocked.update(candidate["groups"])
                changed = True
    proposals, decisions, skipped = [], [], []
    for candidate in candidates:
        if candidate["problem"]:
            rejected.append({k: candidate[k] for k in ("item_id", "raw", "kind", "problem")})
        elif candidate["kind"] == "proposal" and candidate.get("skipped_reason"):
            saved = candidate["proposal"] or {}
            skipped.append({
                "item_id": candidate["item_id"],
                "reason": candidate["skipped_reason"],
                "operation": saved.get("operation"),
                "predicate": saved.get("predicate"),
                "discourse_basis": saved.get("discourse_basis", ""),
                "confidence": saved.get("confidence"),
                "retention": saved.get("retention"),
            })
        elif candidate["kind"] == "proposal":
            proposals.append({"item_id": candidate["item_id"], "proposal": candidate["proposal"]})
        else:
            decisions.append(candidate["raw"])
    # A repair must account for every unresolved item; omission is not success.
    if allowed is not None:
        missing = set(allowed) - set(identifiers)
        if anniversary_candidates or anniversary_rejected:
            missing.discard("anniversary-1")
            missing.difference_update(item["item_id"] for item in anniversary_candidates)
        for identifier in sorted(missing):
            rejected.append({"item_id": identifier, "raw": None, "kind": "missing",
                             "problem": {"code": "missing_repair_item", "path": "proposals",
                                         "detail": "请按待修清单逐条填写原编号，不能按位置推断编号。"}})
    atmosphere_calibration, safety_hit_verdicts = _validate_group_calibration(output, manifest)
    result = {"summary": redact_text(output["summary"]), "proposals": proposals,
              "pending_decisions": decisions, "anniversaries": anniversary_candidates,
              "skipped": skipped, "rejected": rejected}
    if atmosphere_calibration is not None:
        result["atmosphere_calibration"] = atmosphere_calibration
    if safety_hit_verdicts:
        result["safety_hit_verdicts"] = safety_hit_verdicts
    return result
