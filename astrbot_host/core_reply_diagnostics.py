"""Keep existing local diagnostics available through the native tool runner."""

from collections.abc import Mapping
from typing import Any

from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.conversation.diagnostic_tools import diagnostic_query, proposal_document
from companion_v2.conversation.reply_settings import GROUP as REPLY_GROUP, voice_policy
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.diagnostics.models import DiagnosticContext, DiagnosticError
from companion_v2.diagnostics.repairs import RepairProposalService
from companion_v2.diagnostics.service import report_document
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.foundation.refs import ScopeKind

from .core_reply_tool_execution import executor_for
from .core_reply_voice import get_recent_voice_runtime_events, inspect_voice_route_cooldown
from .fish_audio import provider_model_name
from .live_provider_catalog import provider_id_of, resolve_live_tts_provider
from .model_route_material import scope_umo
from .voice import _active_tts_provider_cooldown, get_tts_provider_cooldown_status


def _resolve_host_context(app, host_context=None):
    if host_context is not None:
        return host_context
    for candidate in (
        getattr(app, "host_context", None),
        getattr(app, "context", None),
        getattr(getattr(app, "controller", None), "context", None),
    ):
        if candidate is not None:
            return candidate
    return None


def _provider_type_label(provider) -> str:
    cfg = getattr(provider, "provider_config", None)
    if isinstance(cfg, Mapping):
        raw = cfg.get("type") or cfg.get("provider_type") or ""
        if isinstance(raw, str) and raw.strip():
            return raw.strip()[:80]
    return ""


def build_voice_capability_probe(app, *, host_context=None):
    """Build a read-only local voice runtime diagnostic probe (zero network/LLM calls, secret-free)."""

    def probe(context: DiagnosticContext, query) -> dict[str, Any]:
        del query
        now_fn = getattr(app, "now", None)
        now = now_fn() if callable(now_fn) else None
        scope = context.scope
        channel = "group" if scope.kind is ScopeKind.GROUP else "private"

        policy: VoiceReplyPolicy | None = None
        voice_enabled: bool | None = None
        configured_cooldown_seconds = 0
        cooldown_source = "default"
        configuration = getattr(app, "configuration", None)
        if configuration is not None and REPLY_GROUP in getattr(getattr(configuration, "registry", None), "groups", {}):
            try:
                window_target = ConfigTarget(
                    scope.installation_id,
                    ConfigLayer.WINDOW,
                    context.role_binding.role,
                    scope,
                    bot_id=scope.bot_id,
                )
                outcome = configuration.read(
                    context.actor,
                    target=window_target,
                    group_id=REPLY_GROUP,
                    observed_at=now,
                )
                if outcome.is_success:
                    snap = outcome.unwrap()
                    prefix = REPLY_GROUP + "."
                    values = {k[len(prefix):]: v.value for k, v in snap.fields.items() if k.startswith(prefix)}
                    cd_field = snap.fields.get(REPLY_GROUP + ".voice_cooldown_seconds")
                    if cd_field is not None:
                        configured_cooldown_seconds = int(cd_field.value or 0)
                        cooldown_source = cd_field.source.layer.value if cd_field.source else "default"
                    if "voice_enabled" in values:
                        voice_enabled = bool(values["voice_enabled"])
                        try:
                            policy = voice_policy(values)
                        except Exception:
                            policy = None
            except Exception:
                pass
        if policy is None and voice_enabled is not False:
            gen_policy = getattr(getattr(app, "generator", None), "voice_policy", None)
            if isinstance(gen_policy, VoiceReplyPolicy):
                policy = gen_policy
                voice_enabled = True
                if configured_cooldown_seconds == 0:
                    configured_cooldown_seconds = int(policy.cooldown(channel))

        effective_chain: list[str] = []
        if isinstance(policy, VoiceReplyPolicy):
            effective_chain = list(policy.provider_chain_for_language(channel))
            if configured_cooldown_seconds == 0:
                configured_cooldown_seconds = int(policy.cooldown(channel))

        resolved_host = _resolve_host_context(app, host_context)
        providers_info: list[dict[str, Any]] = []
        loaded_ids: list[str] = []
        missing_ids: list[str] = []
        ready_provider_ids: list[str] = []

        if resolved_host is not None:
            if effective_chain:
                for pid in effective_chain:
                    try:
                        inst, matched_id = resolve_live_tts_provider(resolved_host, (pid,))
                    except Exception:
                        inst, matched_id = None, ""
                    if inst is None:
                        missing_ids.append(pid)
                        providers_info.append({
                            "provider_id": pid,
                            "loaded": False,
                            "in_cooldown": False,
                        })
                        continue
                    resolved_id = matched_id or pid
                    loaded_ids.append(resolved_id)
                    cooled = _active_tts_provider_cooldown(resolved_id, inst)
                    in_cooldown = cooled is not None
                    if not in_cooldown:
                        ready_provider_ids.append(resolved_id)
                    entry: dict[str, Any] = {
                        "provider_id": resolved_id,
                        "loaded": True,
                        "in_cooldown": in_cooldown,
                    }
                    model = provider_model_name(inst)
                    if model:
                        entry["model"] = model
                    ptype = _provider_type_label(inst)
                    if ptype:
                        entry["provider_type"] = ptype
                    if cooled is not None:
                        rem, cd_entry = cooled
                        entry["cooldown_remaining_seconds"] = round(rem, 1)
                        if cd_entry.http_status is not None:
                            entry["cooldown_http_status"] = cd_entry.http_status
                    providers_info.append(entry)
            else:
                getter = getattr(resolved_host, "get_using_tts_provider", None)
                host_inst = None
                if callable(getter):
                    try:
                        host_inst = getter(umo=scope_umo(context) or None)
                    except Exception:
                        host_inst = None
                if host_inst is not None:
                    resolved_id = provider_id_of(host_inst) or "default"
                    loaded_ids.append(resolved_id)
                    cooled = _active_tts_provider_cooldown(resolved_id, host_inst)
                    in_cooldown = cooled is not None
                    if not in_cooldown:
                        ready_provider_ids.append(resolved_id)
                    entry = {
                        "provider_id": resolved_id,
                        "loaded": True,
                        "in_cooldown": in_cooldown,
                        "source": "host_default",
                    }
                    model = provider_model_name(host_inst)
                    if model:
                        entry["model"] = model
                    ptype = _provider_type_label(host_inst)
                    if ptype:
                        entry["provider_type"] = ptype
                    if cooled is not None:
                        rem, cd_entry = cooled
                        entry["cooldown_remaining_seconds"] = round(rem, 1)
                        if cd_entry.http_status is not None:
                            entry["cooldown_http_status"] = cd_entry.http_status
                    providers_info.append(entry)

        active_tts_cooldowns = get_tts_provider_cooldown_status()
        runtime = getattr(app, "runtime", None)
        window_cd_raw = inspect_voice_route_cooldown(runtime, context, now=now)
        window_voice_cooldown = {
            "configured_seconds": configured_cooldown_seconds,
            "source": cooldown_source,
            "active": bool(window_cd_raw.get("active")),
            "until_at": window_cd_raw.get("until_at"),
            "remaining_seconds": window_cd_raw.get("remaining_seconds")
            if window_cd_raw.get("remaining_seconds") is not None
            else 0.0,
        }
        recent_events = list(get_recent_voice_runtime_events(context, limit=8))
        last_skip = None
        for item in reversed(recent_events):
            if item.get("state") in ("cooldown", "multimodal_gate_suppressed", "synthesis_failed", "interrupted"):
                last_skip = dict(item)
                break

        details: dict[str, Any] = {
            "channel": channel,
            "voice_enabled": voice_enabled,
            "effective_provider_chain": effective_chain,
            "providers": providers_info,
            "loaded_provider_ids": loaded_ids,
            "missing_provider_ids": missing_ids,
            "active_tts_cooldowns": active_tts_cooldowns,
            "window_voice_cooldown": window_voice_cooldown,
            "recent_voice_events": recent_events,
            "last_voice_skip": last_skip,
            "runtime_ready": bool(voice_enabled is not False and ready_provider_ids),
        }
        if isinstance(policy, VoiceReplyPolicy):
            details.update({
                "trigger_mode": policy.trigger_mode,
                "generation_mode": policy.generation_mode,
                "conversion_scope": policy.conversion_scope,
                "segment_mode": policy.segment_mode,
                "delivery_mode": policy.delivery_mode,
                "language": policy.language,
            })

        if voice_enabled is False:
            return {"builtin": True, "status": "not_applicable", "code": "voice_disabled", "details": details}
        if resolved_host is None:
            details["runtime_ready"] = "unknown"
            if window_voice_cooldown["active"]:
                return {"builtin": True, "status": "warn", "code": "voice_window_cooldown_active", "details": details}
            return {"builtin": True, "status": "unknown", "code": "voice_host_context_unavailable", "details": details}
        if ready_provider_ids:
            if window_voice_cooldown["active"]:
                return {"builtin": True, "status": "warn", "code": "voice_window_cooldown_active", "details": details}
            return {"builtin": True, "status": "pass", "code": "voice_runtime_ready", "details": details}
        if loaded_ids and not ready_provider_ids:
            return {"builtin": True, "status": "warn", "code": "voice_providers_in_cooldown", "details": details}
        return {"builtin": True, "status": "fail", "code": "voice_provider_unavailable", "details": details}

    return probe


def ensure_voice_capability_probe(app, diagnostics, *, host_context=None) -> None:
    """Register the read-only host voice runtime probe once on ``diagnostics``."""
    probes = getattr(diagnostics, "_capability_probes", None)
    if isinstance(probes, dict) and "voice" in probes:
        return
    register = getattr(diagnostics, "register_capability_probe", None)
    if callable(register):
        register("voice", build_voice_capability_probe(app, host_context=host_context))


async def execute_core_diagnostic(session, call_id, action, arguments):
    supported = {"diagnostics.inspect", "diagnostics.explain", "diagnostics.propose", "diagnostics.proposal.read",
                 "diagnostics.proposal.confirm", "diagnostics.proposal.cancel"}
    if action not in supported:
        raise TaskError("invalid_tool_arguments", "the diagnostic action requires its declared arguments")
    app, context = session.application, session.context
    diagnostics = app.tools.diagnostics
    ensure_voice_capability_probe(app, diagnostics)
    original = DiagnosticContext(context.actor, context.role_binding, context.audience)
    repairs = RepairProposalService(diagnostics)
    if action in ("diagnostics.proposal.confirm", "diagnostics.proposal.cancel"):
        command = session.state.get("functional_command")
        expected_intent = "diagnostics_confirm" if action.endswith("confirm") else "diagnostics_cancel"
        if (getattr(command, "surface", None) != "private" or getattr(command, "intent", None) != expected_intent
                or getattr(command, "argument", None) != arguments.get("proposal_id")
                or context.scope.kind.value != "private"):
            raise TaskError("explicit_confirmation_required", "repair confirmation requires the exact original private command and proposal ID")
    if action == "diagnostics.inspect":
        try:
            query = diagnostic_query(original, arguments, diagnostics, diagnostics.now())
        except (DiagnosticError, KeyError, TypeError, ValueError) as error:
            raise TaskError(getattr(error, "code", "invalid_tool_arguments"), "the bounded diagnostic query is invalid") from error
    else:
        query = None

    def command(identifier):
        if action == "diagnostics.inspect":
            report = require(diagnostics.inspect(original, query))
            return {"state": "succeeded", "effect": "none", "report": report_document(report)}
        if action == "diagnostics.explain":
            report = require(diagnostics.explain(original, arguments["topic"]))
            return {"state": "succeeded", "effect": "none", "report": report_document(report)}
        if action == "diagnostics.propose":
            proposal_id = "repair-" + digest([session.turn_id, identifier, arguments])[:32]
            proposal = require(repairs.propose(original, proposal_id=proposal_id, report_id=arguments["report_id"],
                changes=arguments["changes"], rationale=arguments["rationale"]))
            return {"state": "succeeded", "effect": "committed", "proposal": proposal_document(proposal)}
        if action == "diagnostics.proposal.read":
            resolved_id = require(repairs.resolve_proposal_id(original, arguments["proposal_id"]))
            proposal = require(repairs.read(original, proposal_id=resolved_id))
            return {"state": "succeeded", "effect": "none", "proposal": proposal_document(proposal)}
        if action in ("diagnostics.proposal.confirm", "diagnostics.proposal.cancel"):
            resolved_id = require(repairs.resolve_proposal_id(original, arguments["proposal_id"]))
            proposal = require(repairs.read(original, proposal_id=resolved_id))
            finish = repairs.confirm if action.endswith("confirm") else repairs.cancel
            result = require(finish(original, proposal_id=proposal.proposal_id,
                expected_revision=proposal.revision, review_token=proposal.review_token))
            effect = "committed" if result.state in ("confirmed", "cancelled") else "none"
            return {"state": "succeeded", "effect": effect, "proposal": proposal_document(result)}
        raise TaskError("core_tool_unavailable", "the diagnostic action is unavailable")

    result = executor_for(app).local(session, call_id, action, arguments, command)
    if result.get("state") == "succeeded":
        if action in ("diagnostics.inspect", "diagnostics.explain"):
            require(diagnostics.validate_snapshot(original, result["report"], query=query,
                topic=arguments.get("topic")))
        elif action in ("diagnostics.propose", "diagnostics.proposal.read"):
            current = require(repairs.read(original, proposal_id=result["proposal"]["proposal_id"]))
            if proposal_document(current) != result["proposal"]:
                raise TaskError("repair_proposal_changed", "proposal changed before returning the review")
    return result
