"""Per-task configuration adoption with explicit provider and prompt provenance."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from threading import RLock
from types import MappingProxyType

from companion_v2.configuration.models import ConfigLayer, ConfigTarget, ConfigurationSnapshot
from companion_v2.configuration.registry import FieldDefinition, ValueKind
from companion_v2.configuration.service import ConfigurationService
from companion_v2.conversation.foreground import PromptRequest
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.execution.runner import TaskRun

from .fallbacks import fallback_ids
from .models import (BACKGROUND_STREAMING_POLICIES, DEFAULT_BACKGROUND_STREAMING_POLICY,
                     LocalProvider, MAX_MODEL_OUTPUT_TOKENS, ModelEnvelope, ModelTaskProfile,
                     REASONING_POLICIES, provider_supports_task)
from .refusal import parse_refusal_terms
from .replacement_rules import (
    checked_rules, match_route, output_capabilities, replacement_applies_to_task, validate_targets,
)


CONSUMER = "model_gateway"
_PROACTIVE_SHARED_PREFIX_KINDS = frozenset({"proactive.plan", "proactive.compose", "proactive.judge"})


def configuration_fields(profiles: tuple[ModelTaskProfile, ...]) -> tuple[FieldDefinition, ...]:
    fields = []
    for profile in profiles:
        for suffix, kind, default in (
            ("provider", ValueKind.TEXT, profile.default_provider),
            ("fallback", ValueKind.TEXT, profile.default_fallback or profile.default_provider),
            ("prompt", ValueKind.TEXT, profile.default_prompt),
            ("max_output_tokens", ValueKind.INTEGER, profile.max_output_tokens),
            ("replacement_rules", ValueKind.TEXT, profile.replacement_rules),
            ("fallback_on_refusal", ValueKind.BOOLEAN, profile.fallback_on_refusal),
            ("refusal_terms", ValueKind.TEXT, profile.refusal_terms),
            ("timeout_seconds", ValueKind.INTEGER, profile.timeout_seconds),
            ("replacement_scope", ValueKind.TEXT, profile.replacement_scope),
        ):
            boundaries = ({"minimum": 1, "maximum": 600} if suffix == "timeout_seconds" else
                          {"minimum": 1, "maximum": MAX_MODEL_OUTPUT_TOKENS} if kind is ValueKind.INTEGER else {})
            if suffix == "refusal_terms":
                boundaries = {"maximum_chars": 4096}
            fields.append(FieldDefinition(profile.group + "." + suffix, profile.group, CONSUMER,
                                          kind, default, **boundaries))
    return tuple(fields)


@dataclass(frozen=True)
class ResolvedModelPlan:
    envelope: ModelEnvelope
    snapshot: ConfigurationSnapshot
    providers: tuple[LocalProvider, ...]
    consumer_generation: int | None
    audit: dict

    @property
    def provider_slot_stride(self):
        return self.audit["provider_slot_stride"]


class ModelRouter:
    def __init__(self, configuration: ConfigurationService, profiles: tuple[ModelTaskProfile, ...],
                 providers: tuple[LocalProvider, ...], *, default_provider_resolver=None,
                 default_fallback_resolver=None, reasoning_policy_resolver=None,
                 thinking_output_cap_resolver=None,
                 streaming_policy_resolver=None,
                 provider_lookup=None, live_provider_ids=None, catalog_signature=None):
        self.configuration = configuration
        self.default_provider_resolver = default_provider_resolver
        self.default_fallback_resolver = default_fallback_resolver
        self.reasoning_policy_resolver = reasoning_policy_resolver
        self.thinking_output_cap_resolver = thinking_output_cap_resolver
        self.streaming_policy_resolver = streaming_policy_resolver
        self.provider_lookup = provider_lookup
        self.live_provider_ids = live_provider_ids
        self.catalog_signature = catalog_signature
        self._last_catalog_signature: str | None = None
        self._provider_lock = RLock()
        self.profiles = MappingProxyType({p.kind: p for p in profiles})
        self.providers = MappingProxyType({p.binding.provider: p for p in providers})
        if not profiles or len(self.profiles) != len(profiles) or len(self.providers) != len(providers):
            raise ValueError("model profiles and provider IDs must be unique")
        for field in configuration_fields(profiles):
            if configuration.registry.fields.get(field.field_id) != field:
                raise ValueError("model fields must use the shared configuration registry")
        self.generation: int | None = None
        for profile in profiles:
            if any(provider_id not in self.providers for provider_id in fallback_ids(profile.default_fallback)):
                raise ValueError("model task fallback must select a loaded provider")
            validate_targets(checked_rules(profile.replacement_rules), self.providers,
                             capabilities=profile.capabilities)

    def _current_live_ids(self) -> frozenset[str] | None:
        if self.live_provider_ids is None:
            return None
        try:
            raw = self.live_provider_ids()
        except Exception:
            return None
        if raw is None:
            return None
        return frozenset(pid for pid in raw if isinstance(pid, str) and pid)

    def sync_live_providers(self, *, register_missing: bool = False):
        """Evict deleted/zombie providers and optionally hot-register newly added live providers."""
        live_ids = self._current_live_ids()
        if live_ids is None:
            return self.providers
        sig = None
        if self.catalog_signature is not None:
            try:
                sig = self.catalog_signature()
            except Exception:
                sig = None
        with self._provider_lock:
            current = dict(self.providers)
            changed = False
            for cached_id in tuple(current):
                if cached_id not in live_ids:
                    current.pop(cached_id, None)
                    changed = True
            if register_missing and self.provider_lookup is not None:
                for missing_id in sorted(live_ids - set(current)):
                    try:
                        loaded = self.provider_lookup(missing_id)
                    except Exception:
                        loaded = None
                    if isinstance(loaded, LocalProvider) and loaded.binding.provider == missing_id:
                        current[missing_id] = loaded
                        changed = True
            if changed:
                self.providers = MappingProxyType(current)
            if sig is not None:
                self._last_catalog_signature = sig
            return self.providers

    def live_providers(self):
        """Return the live, synchronized provider mapping (evicts zombies & loads new providers)."""
        return self.sync_live_providers(register_missing=True)

    def rebind_profile_defaults(
        self,
        primary_id: str,
        fallback_provider_id: str | tuple[str, ...] | None = "",
        *,
        providers: tuple[LocalProvider, ...] | None = None,
        preferred_target_id: str = "",
        replace_from_id: str = "",
    ) -> int:
        """Hot-rebind in-memory task profile & registry defaults without restarting the host."""
        target_primary = str(primary_id or "").strip()
        preferred_target = str(preferred_target_id or "").strip()
        replace_from = str(replace_from_id or "").strip()
        raw_fallbacks: tuple[str, ...] | None = None
        if fallback_provider_id is not None:
            raw_fallbacks = fallback_ids(fallback_provider_id)
        with self._provider_lock:
            if providers:
                merged = dict(self.providers)
                for item in providers:
                    if isinstance(item, LocalProvider):
                        merged[item.binding.provider] = item
                self.providers = MappingProxyType(merged)
            self.sync_live_providers(register_missing=True)
            for probe_id in (target_primary, preferred_target):
                if probe_id:
                    try:
                        self.provider_for(probe_id)
                    except TaskError:
                        pass
            if raw_fallbacks:
                for fb_id in raw_fallbacks:
                    try:
                        self.provider_for(fb_id)
                    except TaskError:
                        pass

            def _live_adapter(pid: str) -> LocalProvider | None:
                if not pid:
                    return None
                try:
                    return self.provider_for(pid)
                except TaskError:
                    return None

            primary_adapter = _live_adapter(target_primary) if target_primary else None
            preferred_adapter = _live_adapter(preferred_target) if preferred_target else None
            live_pool = tuple(self.providers.values())
            rebuilt_profiles: list[ModelTaskProfile] = []
            registry_updates: dict[str, str] = {}
            changed_profiles = 0
            for profile in self.profiles.values():
                new_primary = profile.default_provider
                is_targeted_profile = bool(replace_from and profile.default_provider == replace_from)
                if is_targeted_profile and preferred_target:
                    # Respect explicit user replacement target when it satisfies this
                    # profile's capabilities; never silently substitute an unrelated
                    # provider if the chosen target lacks required vision/video caps.
                    if preferred_adapter is not None and self._serves(profile, preferred_adapter):
                        new_primary = preferred_target
                elif primary_adapter is not None and self._serves(profile, primary_adapter):
                    new_primary = target_primary
                elif _live_adapter(profile.default_provider) is None:
                    if preferred_adapter is not None and self._serves(profile, preferred_adapter):
                        new_primary = preferred_target
                    elif not preferred_target:
                        replacement = next(
                            (cand.binding.provider for cand in live_pool if self._serves(profile, cand)),
                            None,
                        )
                        if replacement:
                            new_primary = replacement

                if raw_fallbacks is not None:
                    compatible_fb: list[str] = []
                    for fb_id in raw_fallbacks:
                        if fb_id == new_primary or fb_id in compatible_fb:
                            continue
                        fb_adapter = _live_adapter(fb_id)
                        if fb_adapter is not None and self._serves(profile, fb_adapter):
                            compatible_fb.append(fb_id)
                    new_fallback = "\n".join(compatible_fb)
                else:
                    existing_fb: list[str] = []
                    for fb_id in fallback_ids(profile.default_fallback):
                        candidate_fb = fb_id
                        if replace_from and fb_id == replace_from:
                            if (
                                preferred_target
                                and preferred_adapter is not None
                                and self._serves(profile, preferred_adapter)
                            ):
                                candidate_fb = preferred_target
                            else:
                                continue
                        if (
                            candidate_fb != new_primary
                            and candidate_fb not in existing_fb
                            and _live_adapter(candidate_fb) is not None
                        ):
                            existing_fb.append(candidate_fb)
                    new_fallback = "\n".join(existing_fb)

                if new_primary != profile.default_provider or new_fallback != profile.default_fallback:
                    profile = replace(
                        profile,
                        default_provider=new_primary,
                        default_fallback=new_fallback,
                    )
                    changed_profiles += 1
                rebuilt_profiles.append(profile)
                registry_updates[profile.group + ".provider"] = profile.default_provider
                registry_updates[profile.group + ".fallback"] = (
                    profile.default_fallback or profile.default_provider
                )

            new_registry = self.configuration.registry.with_defaults(registry_updates)
            if changed_profiles or new_registry is not self.configuration.registry:
                # Publish registry BEFORE profiles so concurrent readers never observe
                # new profile defaults paired with old registry field defaults (torn-read).
                self.configuration.registry = new_registry
                self.profiles = MappingProxyType({p.kind: p for p in rebuilt_profiles})
            return changed_profiles

    def is_provider_live(self, provider_id: str) -> bool:
        if type(provider_id) is not str or not provider_id:
            return False
        live_ids = self._current_live_ids()
        if live_ids is not None:
            return provider_id in live_ids
        return provider_id in self.providers

    def provider_for(self, provider_id):
        """Adopt a live provider through the trusted host adapter and evict deleted zombies."""
        if type(provider_id) is not str or not provider_id:
            return None
        live_ids = self._current_live_ids()
        if live_ids is not None and provider_id not in live_ids:
            with self._provider_lock:
                if provider_id in self.providers:
                    updated = dict(self.providers)
                    updated.pop(provider_id, None)
                    self.providers = MappingProxyType(updated)
            return None
        provider = self.providers.get(provider_id)
        if provider is not None or self.provider_lookup is None:
            return provider
        with self._provider_lock:
            provider = self.providers.get(provider_id)
            if provider is None:
                provider = self.provider_lookup(provider_id)
                if provider is not None:
                    if not isinstance(provider, LocalProvider) or provider.binding.provider != provider_id:
                        raise TaskError("model_provider_unavailable", "host returned a mismatched model adapter")
                    self.providers = MappingProxyType({**self.providers, provider_id: provider})
            return provider

    @staticmethod
    def _serves(profile, provider):
        return provider_supports_task(profile.kind, profile.capabilities, provider)

    def _resolves(self, provider_id, profile):
        """A saved route only counts when this runtime can still dispatch it."""
        provider = self.provider_for(provider_id) if provider_id else None
        if provider is None:
            return False
        # A provider that exists but cannot serve the task fails every dispatch
        # just as surely as a removed one; both are stale leftovers.
        return self._serves(profile, provider)

    def is_field_stale(self, field, profile, *, blank_is_stale=False) -> bool:
        """Whether a saved provider/fallback slot points to a removed or unroutable provider."""
        if not field.value:
            return blank_is_stale
        ids = fallback_ids(field.value)
        if not ids:
            return blank_is_stale
        return not any(self.provider_for(pid) is not None for pid in ids)

    def _conversation_primary_provider_id(self, context) -> str:
        """Best-effort lookup of the foreground conversation provider for ``smart`` reuse checks."""
        conv_profile = self.profiles.get("conversation.reply")
        if conv_profile is None:
            return ""
        if self.default_provider_resolver is not None:
            try:
                resolved = self.default_provider_resolver(context, conv_profile)
                if isinstance(resolved, str) and resolved.strip():
                    return resolved.strip()
            except Exception:
                pass
        return str(getattr(conv_profile, "default_provider", "") or "").strip()

    def _is_dedicated_background_provider(
        self,
        context,
        profile,
        routed_snapshot,
        selected_primary_id: str,
        *,
        provider_id=None,
        match=None,
    ) -> bool:
        """Whether this background task uses a user-dedicated provider instead of reusing main chat."""
        if getattr(profile, "lane", None) is None or profile.lane.value != "background":
            return False
        if provider_id is not None or match is not None:
            return True
        if routed_snapshot is not None:
            provider_field = routed_snapshot.fields.get(profile.group + ".provider")
            if provider_field is not None and provider_field.source is not None:
                return True
        conv_primary = self._conversation_primary_provider_id(context)
        if conv_primary and selected_primary_id and selected_primary_id != conv_primary:
            return True
        return False

    def is_dedicated_background_route(self, context, kind: str, *, selected_provider_id: str = "", at=None) -> bool:
        """Public check used by auxiliary background callers to honor dedicated background providers."""
        profile = self.profiles.get(kind)
        if profile is None or getattr(profile, "lane", None) is None or profile.lane.value != "background":
            return False
        routed_snapshot = None
        if at is not None and context is not None:
            try:
                target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                                      context.role_binding.role, context.scope)
                snap = self.configuration.read(context.actor, target=target, group_id=profile.group, observed_at=at)
                if snap.is_success:
                    routed_snapshot = snap.unwrap()
            except Exception:
                routed_snapshot = None
        return self._is_dedicated_background_provider(
            context,
            profile,
            routed_snapshot,
            str(selected_provider_id or "").strip(),
        )

    def _effective_reasoning_policy(self, context, profile, *, dedicated_background_provider: bool = False) -> str:
        policy = profile.reasoning_policy
        if self.reasoning_policy_resolver is not None:
            try:
                resolved = self.reasoning_policy_resolver(context, profile)
            except Exception:
                resolved = None
            if isinstance(resolved, str) and resolved in REASONING_POLICIES:
                policy = resolved
        if policy == "smart" and dedicated_background_provider:
            return "inherit"
        return policy

    def _effective_thinking_output_cap(self, context, profile) -> int | None:
        if self.thinking_output_cap_resolver is None:
            return None
        try:
            resolved = self.thinking_output_cap_resolver(context, profile)
        except Exception:
            resolved = None
        if type(resolved) is int and resolved > 0:
            return resolved
        return None

    def _effective_streaming_policy(self, context, profile) -> str:
        if self.streaming_policy_resolver is None:
            return DEFAULT_BACKGROUND_STREAMING_POLICY
        try:
            resolved = self.streaming_policy_resolver(context, profile)
        except Exception:
            resolved = None
        if isinstance(resolved, str) and resolved in BACKGROUND_STREAMING_POLICIES:
            return resolved
        return DEFAULT_BACKGROUND_STREAMING_POLICY

    @staticmethod
    def _can_inherit_host_fallback(profile, routed_snapshot, values, primary) -> bool:
        fallback_field = routed_snapshot.fields[profile.group + ".fallback"]
        if fallback_field.source is not None:
            return False
        if profile.default_fallback:
            return False
        return not any(item != primary for item in fallback_ids(values["fallback"]))

    def _inherited_host_fallbacks(self, context, profile, primary, *, request=None, min_output_tokens=None):
        if self.default_fallback_resolver is None or not primary:
            return ()
        try:
            raw = self.default_fallback_resolver(context, profile)
        except Exception:
            return ()
        candidates = fallback_ids(raw) if raw else ()
        if not candidates:
            return ()
        selected = []
        seen = {primary}
        for pid in candidates:
            if pid in seen:
                continue
            seen.add(pid)
            provider = self.provider_for(pid)
            if provider is None or not self._serves(profile, provider):
                continue
            if request is not None:
                if request.native_video_input and "video" not in provider.capabilities:
                    continue
                if (request.images or request.videos and not request.native_video_input) and "image" not in provider.capabilities:
                    continue
                if request.audios and "audio" not in provider.capabilities:
                    continue
            if min_output_tokens is not None and provider.maximum_output_tokens < min_output_tokens:
                continue
            selected.append(provider)
        return tuple(selected)

    def resolve_effective_route(self, context, kind, *, at=None) -> dict[str, str | tuple[str, ...]]:
        """Resolve effective provider/fallback for ``kind`` with INSTALLATION self-heal and live checks."""
        profile = self.profiles.get(kind)
        if profile is None:
            return {}
        target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                              context.role_binding.role, context.scope)
        snapshot = self.configuration.read(context.actor, target=target,
                                           group_id=profile.group, observed_at=at)
        if not snapshot.is_success:
            return {}
        current = snapshot.unwrap()
        try:
            default_id = self.provider_default(context, profile, current)
        except TaskError:
            default_id = None
        effective = self.apply_provider_default(profile, current, default_id)
        primary = str(effective.fields[profile.group + ".provider"].value or "").strip()
        live_primary = primary if (primary and self.provider_for(primary) is not None) else ""
        fallback_raw = str(effective.fields[profile.group + ".fallback"].value or "").strip()
        live_fallbacks = [
            pid for pid in fallback_ids(fallback_raw)
            if pid != live_primary and self.provider_for(pid) is not None
        ]
        if primary and self.provider_for(primary) is not None:
            values = {name.rsplit(".", 1)[1]: item.value for name, item in effective.fields.items()}
            if self._can_inherit_host_fallback(profile, effective, values, primary):
                inherited = self._inherited_host_fallbacks(context, profile, primary)
                if inherited:
                    live_fallbacks = [provider.binding.provider for provider in inherited]
        return {
            "provider": live_primary,
            "fallback": live_fallbacks[0] if live_fallbacks else "",
            "fallbacks": tuple(live_fallbacks),
        }

    def _stale(self, field, profile, *, blank_is_stale=True):
        """True when a saved id no longer resolves and may be recovered.

        Only the installation layer is recovered. It has no editor in the model
        page, so a provider id that an older catalog or a legacy migration left
        there can never be fixed by the operator and must not keep the task
        unroutable. Role and window values both have an editor: when one stops
        resolving, dispatch keeps failing loudly so the operator notices instead
        of silently running a different model. An old blank provider on the
        installation layer is the same legacy leftover.
        """
        if field.source is None or field.source.layer is not ConfigLayer.INSTALLATION:
            return False
        if not field.value:
            return blank_is_stale
        return not self._resolves(field.value, profile)

    def provider_default(self, context, profile, snapshot=None):
        """Read the host's current conversation route before sealing a model plan."""
        if self.default_provider_resolver is None:
            return None
        primary_stale = False
        primary_from_host = True
        if snapshot is not None:
            primary = snapshot.fields[profile.group + ".provider"]
            fallback = snapshot.fields[profile.group + ".fallback"]
            primary_stale = self._stale(primary, profile)
            if not primary_stale and primary.source is not None:
                if not primary.value or not self._resolves(primary.value, profile):
                    # A value saved on an editable layer keeps its failure:
                    # dispatch reports model_provider_unavailable instead of
                    # silently borrowing another route. An explicit blank uses
                    # the same path.
                    return None
                # The primary is settled; the host route could only be needed to
                # recover a fallback, which a declared default or an explicit
                # value already covers.
                primary_from_host = False
                fallback_stale = (fallback.source is not None
                    and fallback.source.layer is ConfigLayer.INSTALLATION and bool(fallback.value)
                    and not any(self._resolves(item, profile) for item in fallback_ids(fallback.value)))
                if profile.default_fallback or (fallback.source is not None and not fallback_stale):
                    return None
        try:
            provider_id = self.default_provider_resolver(context, profile)
        except TaskError:
            # A host that cannot answer only matters when the primary needs it.
            # A stale installation primary recovers to the task default, and a
            # settled primary leaves the host route to the fallback alone.
            if primary_stale or not primary_from_host:
                return None
            raise
        if provider_id is not None:
            host_provider = self.provider_for(provider_id)
            if host_provider is None:
                if primary_stale or not primary_from_host:
                    return None
                raise TaskError("model_provider_unavailable",
                                "the current host conversation model has no local adapter")
            if not self._serves(profile, host_provider) and (primary_stale or not primary_from_host):
                # The host route cannot serve this task, but the task default can:
                # recovering onto an unroutable host provider would only move the
                # failure. When the host is all we have, leave the error to
                # dispatch so it names the capability instead of the adapter.
                return None
        return provider_id

    def apply_provider_default(self, profile, snapshot, provider_id):
        fields = dict(snapshot.fields)
        primary_key = profile.group + ".provider"
        fallback_key = profile.group + ".fallback"
        changed = False

        def recovered(field, value):
            # The replacement comes from the runtime, not from the row that held
            # the dead id, so that revision must not travel with it.
            return replace(field, value=value or "", source=None, explicit=False,
                           source_revision=0)

        def fallback_default():
            # What an unset fallback resolves to: the profile's own default
            # first, then the host route, then the task default.
            return profile.default_fallback or provider_id or profile.default_provider

        provider_field = fields[primary_key]
        fallback_cleared = False
        if self._stale(provider_field, profile):
            # A stale id is replaced by the host route when one applies and by
            # the task profile's own default otherwise. Either way it stops
            # counting as an explicit layer value, so the page reports the route
            # that will actually run instead of naming a dead id.
            fields[primary_key] = recovered(
                provider_field, provider_id if provider_id is not None else profile.default_provider)
            changed = True
            fallback_field = fields[fallback_key]
            primary = fields[primary_key].value
            previous = fallback_ids(fallback_field.value)
            if primary in previous:
                # Recovery moved the primary onto the saved fallback. Keeping it
                # would fail dispatch as a duplicate, but an explicit duplicate
                # is never silently repaired when the primary was not recovered,
                # so this rewrite only happens here. Prefer the profile's own
                # fallback default when it differs from the primary.
                candidates = previous if len(previous) > 1 else fallback_ids(fallback_default())
                fields[fallback_key] = recovered(fallback_field, "\n".join(
                    item for item in candidates if item != primary and self._resolves(item, profile)))
                fallback_cleared = True
                changed = True
        elif provider_field.source is None and provider_id is not None:
            fields[primary_key] = recovered(provider_field, provider_id)
            changed = True

        if not fallback_cleared:
            fallback_field = fields[fallback_key]
            if (fallback_field.source is not None and fallback_field.source.layer is ConfigLayer.INSTALLATION
                    and fallback_field.value):
                # A stale fallback is cleaned even when the profile declares a
                # default fallback: otherwise the dead id stays in the route
                # chain and every dispatch refuses it.
                previous = fallback_ids(fallback_field.value)
                active = tuple(item for item in previous if self._resolves(item, profile))
                if not active:
                    value = "\n".join(item for item in fallback_ids(fallback_default())
                                      if item != fields[primary_key].value)
                    fields[fallback_key] = recovered(fallback_field, value)
                    changed = True
                elif active != previous:
                    fields[fallback_key] = replace(fallback_field, value="\n".join(active))
                    changed = True
            elif fallback_field.source is None and provider_id is not None:
                # An unset fallback normally takes the host route. When the
                # primary already is that route, clear it instead of leaving the
                # registry default in place: that default would add a second,
                # never-configured route (and be mislabelled as host-sourced).
                value = profile.default_fallback or (
                    "" if provider_id == fields[primary_key].value else provider_id)
                if fallback_field.value != value:
                    fields[fallback_key] = recovered(fallback_field, value)
                    changed = True
        if not changed:
            return snapshot
        # This projection only supplies routing values. Adoption must retain
        # the original saved snapshot; the host selection belongs in the audit.
        return replace(snapshot, fields=fields)

    def start(self, *, expected_generation: int) -> int:
        self.generation = self.configuration.start_consumer(CONSUMER, expected_generation=expected_generation)
        return self.generation

    @staticmethod
    def _output_ceiling(profile, snapshot, values, providers):
        """Return the effective output ceiling and the basis it was chosen on.

        A value the user saved at any configuration layer is the user's
        contract: it is returned untouched here and refused later when it does
        not fit a provider the request can reach. Only a registry default (no
        configuration row at all) is a product-level budget, so only a default
        is clamped down to the strictest reachable provider.
        """
        declared = values["max_output_tokens"]
        if snapshot.fields[profile.group + ".max_output_tokens"].source is not None:
            return declared, "explicit"
        capacity = min(output_capabilities(values, providers), default=MAX_MODEL_OUTPUT_TOKENS)
        ceiling = min(declared, MAX_MODEL_OUTPUT_TOKENS, capacity)
        return ceiling, "registry_default_clamped" if ceiling < declared else "registry_default"

    def _validate_route_targets(self, profile, values, *, max_output_tokens=None):
        try:
            rules = checked_rules(values["replacement_rules"])
            live_ids = self._current_live_ids()
            for rule in rules:
                self.provider_for(rule.provider_id)
            validate_targets(rules, self.providers,
                             capabilities=profile.capabilities, max_output_tokens=max_output_tokens,
                             task_kind=profile.kind, live_provider_ids=live_ids)
        except TaskError:
            raise
        except ValueError as error:
            raise TaskError("model_route_invalid", str(error)) from error

    def _route_selection(self, profile, values, context, request, at):
        rules = checked_rules(values["replacement_rules"])
        texts = [material.payload for material in request.context.materials
                 if material.source is not None and material.source.scope == context.scope
                 and (material.purpose == "current_source" and material.source == request.event.source
                      or material.purpose.startswith("merged_input:"))] if hasattr(request.event, "source") else []
        in_scope = replacement_applies_to_task(values["replacement_scope"], profile.kind)
        match = match_route(rules, "\n".join(texts), at) if in_scope else None
        primary = match.provider_id if match else values["provider"]
        provider_ids = (primary, *(item for item in fallback_ids(values["fallback"]) if item != primary))
        selected = tuple(self.provider_for(provider_id) for provider_id in provider_ids)
        if any(provider is None for provider in selected):
            raise TaskError("model_provider_unavailable", "configured provider has no local adapter")
        return match, selected, in_scope

    def selected_route(self, context, kind, request, *, at):
        """Resolve the configured primary model and provider chain without dispatch."""
        profile = self.profiles.get(kind)
        if profile is None:
            raise TaskError("model_task_unregistered", "model task type has no registered profile")
        target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                              context.role_binding.role, context.scope)
        snapshot = require(self.configuration.read(context.actor, target=target,
            group_id=profile.group, observed_at=at))
        snapshot = self.apply_provider_default(
            profile, snapshot, self.provider_default(context, profile, snapshot))
        values = {name.rsplit(".", 1)[1]: item.value for name, item in snapshot.fields.items()}
        self._validate_route_targets(profile, values)
        match, providers, _ = self._route_selection(profile, values, context, request, at)
        ceiling, basis = self._output_ceiling(profile, snapshot, values, self.providers)
        if basis == "explicit":
            self._validate_route_targets(profile, values, max_output_tokens=ceiling)
        if len(providers) == 1 and self._can_inherit_host_fallback(profile, snapshot, values, providers[0].binding.provider):
            inherited = self._inherited_host_fallbacks(
                context, profile, providers[0].binding.provider, request=request, min_output_tokens=ceiling,
            )
            if inherited:
                providers = providers + inherited
        if any(not self._serves(profile, provider)
               or ceiling > provider.maximum_output_tokens for provider in providers):
            raise TaskError("model_capability_mismatch", "selected provider cannot fulfill this task profile")
        primary = providers[0]
        return (primary.binding.provider, match.model if match and match.model else primary.model,
                providers)

    def resolve(self, run: TaskRun, request: PromptRequest, *, provider_id=None) -> ResolvedModelPlan:
        task = run.validate()
        context = task.spec.context
        profile = self.profiles.get(task.spec.kind)
        if profile is None or run.supervisor.registrations[task.spec.kind].definition.lane != profile.lane:
            raise TaskError("model_task_unregistered", "model task type and lane must be registered")
        if (request.role_binding != context.role_binding or request.event.scope != context.scope
                or request.event.principal != context.actor.principal):
            raise TaskError("model_context_mismatch", "model request must retain its original identity and role")
        target = ConfigTarget(context.scope.installation_id, ConfigLayer.WINDOW,
                              context.role_binding.role, context.scope)
        snapshot = require(self.configuration.read(context.actor, target=target,
                           group_id=profile.group, observed_at=run.supervisor.now()))
        provider_default = self.provider_default(context, profile, snapshot) if provider_id is None else None
        # An explicit override bypasses the saved route entirely, so the saved
        # fields must not be recovered here: that would rewrite the audit and the
        # output ceiling with a route this call never dispatches to.
        routed_snapshot = (self.apply_provider_default(profile, snapshot, provider_default)
                           if provider_id is None else snapshot)
        values = {name.rsplit(".", 1)[1]: item.value for name, item in routed_snapshot.fields.items()}
        # The saved value, before ``values`` is overwritten with the ceiling this
        # route adopted: a refusal has to name both sides of the comparison, and
        # only this one is what the operator can edit.
        saved_max_output_tokens = values["max_output_tokens"]
        fallback_field = routed_snapshot.fields[profile.group + ".fallback"]
        if (provider_id is None and fallback_field.explicit
                and values["provider"] in fallback_ids(values["fallback"])):
            raise TaskError("model_fallback_duplicate", "fallback must select a different provider")
        evaluated_at = run.supervisor.now()
        used_host_fallback = False
        try:
            if provider_id is None:
                self._validate_route_targets(profile, values)
                match, selected, in_scope = self._route_selection(profile, values, context, request, evaluated_at)
                ceiling, basis = self._output_ceiling(profile, routed_snapshot, values, self.providers)
                if basis == "explicit":
                    self._validate_route_targets(profile, values, max_output_tokens=ceiling)
                if (len(selected) == 1
                        and self._can_inherit_host_fallback(profile, routed_snapshot, values, selected[0].binding.provider)):
                    inherited = self._inherited_host_fallbacks(
                        context, profile, selected[0].binding.provider,
                        request=request, min_output_tokens=ceiling,
                    )
                    if inherited:
                        selected = selected + inherited
                        used_host_fallback = True
            else:
                if self.provider_for(provider_id) is None:
                    raise TaskError("model_provider_unavailable", "the selected review provider has no local adapter")
                match, selected, in_scope = None, (self.providers[provider_id],), False
                ceiling, basis = self._output_ceiling(profile, routed_snapshot, values, self.providers)
        except TaskError:
            # TaskError is itself a ValueError, but its stable code is the
            # product diagnostic we need to preserve (for example, an
            # unregistered provider). Only malformed route definitions should
            # be normalized to the generic route-invalid code below.
            raise
        except ValueError as error:
            raise TaskError("model_route_invalid", str(error)) from error
        values["max_output_tokens"] = ceiling
        for provider in selected:
            if not self._serves(profile, provider):
                raise TaskError("model_capability_mismatch", "provider lacks required model task capabilities")
            if request.native_video_input and "video" not in provider.capabilities:
                raise TaskError("model_capability_mismatch", "original video bytes require a native video provider")
            if (request.images or request.videos and not request.native_video_input) and "image" not in provider.capabilities:
                raise TaskError("model_capability_mismatch", "the original images require an image-capable provider")
            if request.audios and "audio" not in provider.capabilities:
                raise TaskError("model_capability_mismatch", "the original voice requires an audio-capable provider")
            if values["max_output_tokens"] > provider.maximum_output_tokens:
                # A ceiling the route cannot pay for is refused here, before any
                # request leaves the process: nothing about the prompt is wrong,
                # so the operator needs the three numbers that produced the
                # refusal — the saved value, the ceiling this route adopted and
                # the capability the provider declares — plus which basis was
                # used. Without them the code reads as "the prompt was too
                # long", which points the operator at the opposite fix.
                raise TaskError("model_output_limit", "configured output exceeds provider capability",
                                details={"stage": "preflight",
                                         "saved_max_output_tokens": saved_max_output_tokens,
                                         "adopted_max_output_tokens": ceiling,
                                         "adopted_basis": basis,
                                         "provider_id": provider.binding.provider,
                                         "provider_max_output_tokens": provider.maximum_output_tokens})
        selected_primary_id = selected[0].binding.provider if selected else ""
        dedicated_bg = self._is_dedicated_background_provider(
            context,
            profile,
            routed_snapshot,
            selected_primary_id,
            provider_id=provider_id,
            match=match,
        )
        effective_reasoning_policy = self._effective_reasoning_policy(
            context,
            profile,
            dedicated_background_provider=dedicated_bg,
        )
        effective_thinking_output_cap = self._effective_thinking_output_cap(context, profile)
        effective_streaming_policy = self._effective_streaming_policy(context, profile)
        raw_prompt = values.get("prompt")
        effective_prompt = (
            raw_prompt if isinstance(raw_prompt, str) and raw_prompt.strip()
            else profile.default_prompt
        )
        effective_request = request
        if profile.kind in _PROACTIVE_SHARED_PREFIX_KINDS:
            # Always keep ``envelope.task_prompt`` byte-identical across
            # proactive.plan / proactive.compose / proactive.judge so KV prompt
            # cache shares one system prefix; route any custom non-default
            # operator prompt cleanly into ``user_instruction`` (round_guidance).
            task_prompt = profile.default_prompt
            if effective_prompt.strip() != profile.default_prompt.strip():
                merged_user = "\n".join(part for part in (effective_prompt.strip(), request.user_instruction) if part)
                effective_request = replace(request, user_instruction=merged_user)
        else:
            task_prompt = effective_prompt
        audit = {
            "profile": {"kind": profile.kind, "version": profile.version, "lane": profile.lane.value},
            "configuration_token": snapshot.resolution_token,
            "fields": {key: {"source": item.source.document() if item.source else
                             "host_fallback" if used_host_fallback and key == profile.group + ".fallback" else
                             "host_conversation" if provider_default is not None and item.value and
                             (key == profile.group + ".provider" or
                              key == profile.group + ".fallback" and not profile.default_fallback)
                             else "registry_default",
                             "explicit": item.explicit, "revision": item.source_revision}
                       for key, item in routed_snapshot.fields.items()},
            "provider_default": provider_default or profile.default_provider,
            "provider_override": provider_id,
            "providers": [asdict(p.binding) for p in selected],
            "provider_slot_stride": max(2, len(selected)),
            "role_revision": context.role_binding.revision,
            "role_prompt_hash": digest(effective_request.role_instruction),
            "task_prompt_hash": digest(task_prompt),
            "request_hash": digest(effective_request),
            "max_output_tokens": values["max_output_tokens"],
            "max_output_tokens_basis": basis,
            "timeout_seconds": values["timeout_seconds"],
            "reasoning_policy": effective_reasoning_policy,
            "streaming_policy": effective_streaming_policy,
            "replacement_scope": values["replacement_scope"],
            "transport": selected[0].transport,
            "provider_transports": {p.binding.provider: p.transport for p in selected},
            "consumer_generation": self.generation,
            "fallback_on_refusal": values["fallback_on_refusal"] if in_scope else False,
            "replacement": None if match is None else {
                "rule_id": match.rule_id, "reason": match.reason, "provider_id": match.provider_id,
                "model": match.model, "matched_keyword_hash": digest(match.matched_keyword) if match.matched_keyword else None,
                "evaluated_at": evaluated_at.isoformat(), "input_basis": "sealed_current_inputs"},
        }
        return ResolvedModelPlan(ModelEnvelope(effective_request, task_prompt, values["max_output_tokens"],
                                              snapshot.resolution_token, model_override=match.model if match else "",
                                              refusal_terms=parse_refusal_terms(values["refusal_terms"]),
                                              reasoning_policy=effective_reasoning_policy,
                                              thinking_output_cap=effective_thinking_output_cap),
                                 snapshot, tuple(selected), self.generation, audit)

    def validate_plan(self, plan: ResolvedModelPlan):
        consumer = self.configuration.store.read_one(
            "SELECT generation FROM configuration_consumers WHERE consumer_id = ?", (CONSUMER,))
        if (consumer is None or plan.consumer_generation is None or self.generation != plan.consumer_generation
                or consumer["generation"] != plan.consumer_generation):
            raise TaskError("consumer_generation_conflict", "model plan belongs to a replaced consumer")

    def adopt(self, run: TaskRun, plan: ResolvedModelPlan):
        require(self.configuration.report_application(run.task.spec.context.actor, snapshot=plan.snapshot,
                generation=self.generation, succeeded=True, observed_at=run.supervisor.now()))
