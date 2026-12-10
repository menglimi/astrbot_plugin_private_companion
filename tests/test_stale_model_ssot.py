"""SSOT symmetry, runtime hot-rebind, capability guard, and isolation tests for stale model health."""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import types
import unittest
from dataclasses import replace
from datetime import datetime, timezone
import importlib.util
from pathlib import Path
from types import MappingProxyType, SimpleNamespace as NS

from astrbot_host.live_provider_catalog import (
    get_live_provider,
    list_live_providers,
    live_provider_ids,
)
from astrbot_host.model_settings import conversation_provider_resolver, live_global_auto_provider
from companion_v2.together.models import NativeRoomBinding, RoomSession
from astrbot_host.qzone_life_publish import QzoneLifePublisher
from astrbot_host.stale_model_service import (
    DESCRIPTOR_BY_ID,
    IMAGE_OUTPUT_ENRICHMENT_FIELD,
    PROVIDER_REF_DESCRIPTORS,
    build_live_catalog,
    replace_stale_provider,
    scan_stale_providers,
)
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.configuration.registry import FieldRegistry
from companion_v2.configuration.service import ConfigurationService
from companion_v2.execution.models import Lane, ProviderBinding, TaskError, encode as canonical_encode
from companion_v2.foundation.refs import ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.model_gateway.image_prompt_profile import image_prompt_authoring_profile
from companion_v2.model_gateway.models import Amount, LocalProvider, ModelTaskProfile, ProviderResponse
from companion_v2.model_gateway.routing import ModelRouter, configuration_fields
from companion_v2.proactive.search_settings import SearchSettingsStore
from companion_v2.storage.semantic import SemanticStore
from companion_v2.storage.codec import encode_timestamp
from companion_v2.storage.runtime import StorageRuntime


def _import_model_api_helpers():
    """Import ``_invalidate_stale_caches`` and ``save_global_model_defaults`` even without AstrBot SDK."""
    try:
        from astrbot_host.model_api import _invalidate_stale_caches, save_global_model_defaults

        return _invalidate_stale_caches, save_global_model_defaults
    except ModuleNotFoundError:
        shim_names = (
            "astrbot",
            "astrbot.api",
            "astrbot.api.web",
            "astrbot.core",
            "astrbot.core.utils",
            "astrbot.core.utils.astrbot_path",
            "astrbot.core.message",
            "astrbot.core.message.components",
            "astrbot_host.model_api",
            "astrbot_host.voice",
            "astrbot_host.reply_api",
            "astrbot_host.quota_api",
        )
        saved = {name: sys.modules.get(name) for name in shim_names}
        try:
            def _pkg(name: str):
                mod = types.ModuleType(name)
                mod.__path__ = []
                sys.modules[name] = mod
                return mod

            astrbot_mod = _pkg("astrbot")
            api_mod = _pkg("astrbot.api")
            web_mod = _pkg("astrbot.api.web")
            web_mod.request = object()
            core_mod = _pkg("astrbot.core")
            utils_mod = _pkg("astrbot.core.utils")
            path_mod = _pkg("astrbot.core.utils.astrbot_path")
            path_mod.get_astrbot_data_path = lambda: "."
            path_mod.get_astrbot_temp_path = lambda: "."
            msg_mod = _pkg("astrbot.core.message")
            comp_mod = _pkg("astrbot.core.message.components")
            for comp_name in ("At", "Face", "Image", "Plain", "Record", "File", "Video", "Reply", "Forward", "Node", "Poke", "Json"):
                setattr(comp_mod, comp_name, type(comp_name, (), {}))
            astrbot_mod.api = api_mod
            api_mod.web = web_mod
            astrbot_mod.core = core_mod
            core_mod.utils = utils_mod
            utils_mod.astrbot_path = path_mod
            core_mod.message = msg_mod
            msg_mod.components = comp_mod
            sys.modules.pop("astrbot_host.model_api", None)
            from astrbot_host.model_api import _invalidate_stale_caches, save_global_model_defaults

            return _invalidate_stale_caches, save_global_model_defaults
        finally:
            for name, original in saved.items():
                if original is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = original


def _make_native_provider(
    pid: str,
    *,
    modalities: list[str] | None = None,
    closed: bool = False,
):
    cfg: dict[str, object] = {"id": pid}
    if modalities is not None:
        cfg["modalities"] = list(modalities)
    client = NS(is_closed=closed)
    return NS(
        id=pid,
        provider_config=cfg,
        client=client,
        text_chat=lambda *a, **kw: None,
        meta=lambda: NS(id=pid, name=pid),
    )


def _make_local_provider(pid: str, capabilities: tuple[str, ...] = ("text", "image")) -> LocalProvider:
    async def _gen(_envelope):
        return ProviderResponse(status="not_started", usage=Amount(0, 0))

    return LocalProvider(
        binding=ProviderBinding("model.text", pid, "4.30", f"fp-{pid}"),
        capabilities=capabilities,
        maximum_output_tokens=16384,
        reserve=lambda _env: Amount(0, 0),
        generate=_gen,
        model=pid,
    )


class StaleModelSSOTContractTests(unittest.TestCase):
    def _seed_targets(self, runtime: StorageRuntime):
        role_ref = SubjectRef(runtime.installation_id, SubjectKind.BOT, "role-1")
        scope_ref = ScopeRef(runtime.installation_id, "qq", ScopeKind.PRIVATE, "u-1")
        t_inst = ConfigTarget(runtime.installation_id, ConfigLayer.INSTALLATION)
        t_role = ConfigTarget(runtime.installation_id, ConfigLayer.ROLE, role_ref)
        t_win = ConfigTarget(runtime.installation_id, ConfigLayer.WINDOW, role_ref, scope_ref)
        ts = encode_timestamp(datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc))
        with runtime.transaction() as conn:
            for target in (t_inst, t_role, t_win):
                conn.execute(
                    "INSERT INTO configuration_targets(target_key, target_json, revision, updated_at) VALUES (?, ?, 1, ?)",
                    (target.key, canonical_encode(target.document()), ts),
                )
        return t_inst, t_role, t_win

    def test_ssot_descriptors_full_scan_replace_symmetry_matrix(self):
        self.assertGreaterEqual(len(PROVIDER_REF_DESCRIPTORS), 25)
        self.assertEqual(len(DESCRIPTOR_BY_ID), len(PROVIDER_REF_DESCRIPTORS))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-ssot")
            try:
                t_inst, t_role, t_win = self._seed_targets(runtime)
                with runtime.transaction() as conn:
                    rows = [
                        (t_role.key, "model.calendar.plan.provider", canonical_encode("stale-x")),
                        (t_role.key, "model.calendar.plan.fallback", canonical_encode("stale-x,live-b")),
                        (t_win.key, "model.image.prompt_authoring.provider", canonical_encode("stale-x")),
                        (
                            t_role.key,
                            "model.conversation.reply.replacement_rules",
                            canonical_encode(json.dumps([{"id": "r1", "provider_id": "stale-x", "keywords": ["k"]}])),
                        ),
                        (t_win.key, "conversation.image_review.review_provider", canonical_encode("stale-x")),
                        (t_win.key, "conversation.image_review.review_dual_provider", canonical_encode("stale-x")),
                        (t_role.key, IMAGE_OUTPUT_ENRICHMENT_FIELD, canonical_encode("stale-x")),
                    ]
                    for tk, fid, val in rows:
                        conn.execute(
                            "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                            (tk, fid, val),
                        )

                # semantic-catalog.sqlite3
                sem = SemanticStore(root)
                with sem.db() as conn:
                    conn.execute(
                        "UPDATE settings SET revision = 1, payload = ?, explicit = ? WHERE id = 1",
                        (
                            canonical_encode({
                                "analysis_provider": "stale-x",
                                "vision_review_provider": "stale-x",
                                "vision_review_fallback_provider": "live-b",
                            }),
                            canonical_encode(["analysis_provider", "vision_review_provider", "vision_review_fallback_provider"]),
                        ),
                    )

                # search/settings.json
                search_store = SearchSettingsStore(root)
                search_store.update("initial", {"deepseek_provider_id": "stale-x"})

                # extensions configs
                for ext_name, doc in (
                    ("together", {"conversation": {"chat_provider_id": "stale-x", "vision_provider_id": "stale-x"}}),
                    ("reality", {"vision_provider_id": "stale-x"}),
                    ("game", {"draw_guess": {"vision_provider_id": "stale-x"}}),
                ):
                    p = root / "extensions" / ext_name / "config.json"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(json.dumps(doc), encoding="utf-8")

                # Together rooms: test non-short-circuit (native_v2 valid, room.execution holds stale-x!) + dict native_v2
                room_shortcircuit = RoomSession(
                    room_id="r-sc",
                    ticket_token="tk-sc",
                    mode="call",
                    user_id="u-1",
                    websocket=None,
                    native_v2=NativeRoomBinding(
                        scope_key="sk-sc",
                        bot_id="b-1",
                        account_id="acc-1",
                        persona_id="p-1",
                        prompt="hi",
                        model_provider_id="live-b",
                    ),
                )
                room_shortcircuit.execution = {"model_provider_id": "stale-x"}
                room_dict_binding = NS(
                    room_id="r-dict",
                    native_v2={"model_provider_id": "stale-x"},
                    model_provider_id="stale-x",
                )
                together_svc = NS(
                    config={"conversation": {"chat_provider_id": "stale-x", "vision_provider_id": "stale-x"}},
                    chat_provider_id="stale-x",
                    vision_provider_id="stale-x",
                    rooms={"r-sc": room_shortcircuit, "r-dict": room_dict_binding},
                    detached_rooms={},
                )
                reality_svc = NS(config={"vision_provider_id": "stale-x"}, plugin_vision_provider_id="stale-x")
                game_svc = NS(config={"draw_guess": {"vision_provider_id": "stale-x"}}, draw_guess_vision_provider_id="stale-x")
                services = {"together": together_svc, "reality": reality_svc, "game": game_svc}
                native_ext = NS(
                    service=lambda name: services.get(name),
                    together_execution={"model_provider_id": "stale-x"},
                )

                plugin_config = {
                    "model": {
                        "provider_id": "stale-x",
                        "fallback_provider_id": "stale-x,live-b",
                        "fallback_provider_ids": ["stale-x", "live-b"],
                        "replacement_rules": json.dumps([{"id": "global-r1", "provider_id": "stale-x"}]),
                        "additional_providers": [{"provider_id": "stale-x", "max_output_tokens": 8192}],
                    },
                    "dsh_tasks": {
                        "summary_provider_id": "stale-x",
                    },
                }

                get_by_id_calls = []

                def _forbid(pid):
                    get_by_id_calls.append(pid)
                    raise AssertionError("must never call get_provider_by_id")

                live_providers = [
                    _make_native_provider("live-a"),  # unrestricted => text + image
                    _make_native_provider("live-b"),
                ]
                context = NS(
                    get_all_providers=lambda: list(live_providers),
                    get_provider_by_id=_forbid,
                    get_config=lambda: {},
                )

                def _save_cfg(cand):
                    plugin_config.clear()
                    plugin_config.update(cand)

                controller = NS(
                    context=context,
                    config=plugin_config,
                    save_plugin_config=_save_cfg,
                    refresh_settings=lambda: None,
                    native_extensions=native_ext,
                    data_root=root,
                    runtime=runtime,
                    session=None,
                    last_session=None,
                )

                # 1. Scan must detect ALL writable storage scopes (including newly added ones + non-short-circuit room)
                report = scan_stale_providers(controller, runtime)
                self.assertEqual(get_by_id_calls, [])
                scopes = {item["scope"] for item in report["items"]}
                self.assertTrue(
                    {
                        "model_tasks",
                        "replacement_rules",
                        "image_review",
                        "image_output",
                        "semantic_catalog",
                        "global_defaults",
                        "dsh_tasks",
                        "search",
                        "together",
                        "reality",
                        "game",
                        "runtime_memory",
                    }.issubset(scopes),
                    f"missing scopes: {scopes}",
                )
                self.assertTrue(all(item.get("display_label") for item in report["items"]))
                room_ids_scanned = {item.get("room_id") for item in report["items"] if item.get("room_id")}
                self.assertEqual(room_ids_scanned, {"r-sc", "r-dict"})

                # 2. Replace stale-x -> live-a across ALL writable scopes
                res = replace_stale_provider(
                    controller,
                    runtime,
                    from_provider_id="stale-x",
                    to_provider_id="live-a",
                )
                self.assertEqual(res["updated_count"], res["replaced_count"])
                self.assertEqual(len(res["updated_details"]), res["updated_count"])
                self.assertEqual(res["skipped_details"], [])
                self.assertEqual(res["diagnostic_code"], "")
                self.assertEqual(res["remaining_stale"], [])
                self.assertEqual(res["stale_report"]["stale_count"], 0)
                self.assertEqual(get_by_id_calls, [])

                # 3. Verify every updated target
                self.assertEqual(plugin_config["model"]["provider_id"], "live-a")
                self.assertEqual(plugin_config["model"]["fallback_provider_ids"], ["live-b"])
                self.assertEqual(plugin_config["model"]["fallback_provider_id"], "live-b")
                self.assertEqual(json.loads(plugin_config["model"]["replacement_rules"])[0]["provider_id"], "live-a")
                # additional_providers entry colliding with primary live-a is deduplicated away
                self.assertEqual(plugin_config["model"]["additional_providers"], [])
                self.assertEqual(plugin_config["dsh_tasks"]["summary_provider_id"], "live-a")
                self.assertEqual(search_store.read()["deepseek_provider_id"], "live-a")
                self.assertEqual(room_shortcircuit.execution["model_provider_id"], "live-a")
                self.assertEqual(room_dict_binding.native_v2["model_provider_id"], "live-a")
                self.assertEqual(native_ext.together_execution["model_provider_id"], "live-a")

                # Verify configuration_changes audit rows were recorded
                audit_count = runtime.read_one("SELECT COUNT(*) AS n FROM configuration_changes", ())["n"]
                self.assertGreaterEqual(audit_count, 4)
            finally:
                runtime.close()

    def test_production_repro_frozen_image_prompt_authoring_and_qzone_live_hot_rebind_without_restart(self):
        """Reproduce the exact production bug: disk clean, memory frozen on old-dead -> live resolve & hot rebind."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-repro")
            try:
                role_ref = SubjectRef("inst-repro", SubjectKind.BOT, "bot-1")
                scope_ref = ScopeRef("inst-repro", "qq", ScopeKind.PRIVATE, "user-1")
                actor = NS(
                    principal=NS(host_id="h", platform="qq", native_account_id="user-1"),
                    subject=SubjectRef("inst-repro", SubjectKind.HUMAN, "user-1"),
                    binding_id="b-1",
                    binding_revision=1,
                )
                context = NS(
                    actor=actor,
                    scope=scope_ref,
                    role_binding=NS(role=role_ref, revision=1),
                )

                # Boot with "old-dead" frozen in ModelTaskProfile + FieldRegistry + session.settings + together_execution
                dead_local = _make_local_provider("old-dead", ("text", "image"))
                live_local = _make_local_provider("live-new", ("text", "image"))
                profiles = (
                    image_prompt_authoring_profile("old-dead", max_output_tokens=4096),
                )
                registry = FieldRegistry(version="repro.v1", fields=configuration_fields(profiles))
                config_svc = ConfigurationService(runtime, registry)

                live_native = [_make_native_provider("live-new")]
                native_ctx = NS(
                    get_all_providers=lambda: list(live_native),
                    get_config=lambda: {},
                )
                plugin_config = {"model": {"provider_id": "live-new", "fallback_provider_id": ""}}
                router_holder: list[ModelRouter | None] = [None]
                auto_resolver = live_global_auto_provider(
                    native_ctx,
                    config_reader=lambda: plugin_config,
                    provider_resolver=lambda pid: (
                        router_holder[0].provider_for(pid) if router_holder[0] is not None else None
                    ),
                )
                router = ModelRouter(
                    config_svc,
                    profiles,
                    (dead_local, live_local),
                    default_provider_resolver=conversation_provider_resolver(
                        native_ctx, global_auto_provider=auto_resolver
                    ),
                    live_provider_ids=lambda: frozenset({"live-new"}),
                )
                router_holder[0] = router

                # 1. Even BEFORE rebind, live_global_auto_provider resolves "live-new" (never returns None for non-empty new global!)
                resolved_id = auto_resolver(context, router.profiles["image.prompt_authoring"])
                self.assertEqual(resolved_id, "live-new")

                # 2. Simulate running session whose in-memory defaults & together_execution are still frozen on "old-dead"
                native_ext = NS(
                    service=lambda _n: None,
                    together_execution={"model_provider_id": "old-dead"},
                )

                class _FakeSession:
                    def __init__(self):
                        self.settings = NS(common=NS(provider_id="old-dead", fallback_provider_id=""))
                        self.application = NS(router=router)

                    def rebind_global_model_defaults(
                        self, new_settings=None, *, primary_id=None, fallback_provider_id=None, native_extensions=None
                    ):
                        target = primary_id or getattr(getattr(new_settings, "common", None), "provider_id", "") or ""
                        self.settings = NS(common=NS(provider_id=target, fallback_provider_id=""))
                        updated = router.rebind_profile_defaults(target, fallback_provider_id or ())
                        if native_extensions is not None and isinstance(native_extensions.together_execution, dict):
                            native_extensions.together_execution["model_provider_id"] = target
                        return {"rebound": True, "profiles_updated": updated}

                session = _FakeSession()
                controller = NS(
                    context=native_ctx,
                    config=plugin_config,
                    settings=NS(common=NS(provider_id="live-new", fallback_provider_id="")),
                    save_plugin_config=lambda cfg: (plugin_config.clear(), plugin_config.update(cfg)),
                    refresh_settings=lambda: None,
                    native_extensions=native_ext,
                    data_root=root,
                    runtime=runtime,
                    session=session,
                    last_session=None,
                )

                # QzoneLifePublishService reads live controller config first (no longer frozen session.settings!)
                self.assertEqual(QzoneLifePublisher._provider_id(controller, session), "live-new")

                # 3. Scanner detects frozen runtime_memory items even though disk has 0 rows!
                pre_scan = scan_stale_providers(controller, runtime, session=session)
                self.assertEqual(pre_scan["stale_provider_ids"], ["old-dead"])
                self.assertTrue(any(i["storage_kind"] == "runtime_memory" for i in pre_scan["items"]))

                # 4. One-click replace heals memory in-place without restart!
                rebound = replace_stale_provider(
                    controller,
                    runtime,
                    from_provider_id="old-dead",
                    to_provider_id="live-new",
                    session=session,
                )
                self.assertGreaterEqual(rebound["updated_count"], 3)
                self.assertGreaterEqual(rebound["runtime_rebound_count"], 3)
                self.assertEqual(rebound["remaining_stale"], [])
                self.assertEqual(router.profiles["image.prompt_authoring"].default_provider, "live-new")
                self.assertEqual(
                    config_svc.registry.fields["model.image.prompt_authoring.provider"].default,
                    "live-new",
                )
                self.assertEqual(session.settings.common.provider_id, "live-new")
                self.assertEqual(native_ext.together_execution["model_provider_id"], "live-new")

                # 5. Second call returns 0 updates with explicit diagnostic_code == "already_cleaned"
                second = replace_stale_provider(
                    controller,
                    runtime,
                    from_provider_id="old-dead",
                    to_provider_id="live-new",
                    session=session,
                )
                self.assertEqual(second["updated_count"], 0)
                self.assertEqual(second["diagnostic_code"], "already_cleaned")
                self.assertTrue(second["diagnostic_message"])
            finally:
                runtime.close()

    def test_clear_policy_deletes_configuration_values_rows_and_clears_semantic_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-clear")
            try:
                _t_inst, t_role, t_win = self._seed_targets(runtime)
                with runtime.transaction() as conn:
                    for tk, fid, val in (
                        (t_role.key, "model.image.prompt_authoring.provider", canonical_encode("old-dead")),
                        (t_win.key, "model.calendar.plan.fallback", canonical_encode("old-dead")),
                        (t_win.key, "conversation.image_review.review_provider", canonical_encode("auto")),
                        (t_role.key, IMAGE_OUTPUT_ENRICHMENT_FIELD, canonical_encode("old-dead")),
                    ):
                        conn.execute(
                            "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                            (tk, fid, val),
                        )

                sem = SemanticStore(root)
                with sem.db() as conn:
                    conn.execute(
                        "UPDATE settings SET revision = 1, payload = ?, explicit = ? WHERE id = 1",
                        (
                            canonical_encode({"analysis_provider": "old-dead"}),
                            canonical_encode(["analysis_provider"]),
                        ),
                    )

                context = NS(
                    get_all_providers=lambda: [_make_native_provider("live-a")],
                    get_config=lambda: {},
                )
                controller = NS(
                    context=context,
                    config={},
                    native_extensions=None,
                    data_root=root,
                    runtime=runtime,
                    session=None,
                    last_session=None,
                )

                res = replace_stale_provider(controller, runtime, from_provider_id="old-dead", to_provider_id="")
                self.assertEqual(res["updated_count"], 4)
                self.assertTrue(all(d["action"] == "deleted_to_inherit" for d in res["updated_details"]))

                res_auto = replace_stale_provider(controller, runtime, from_provider_id="auto", to_provider_id="")
                self.assertEqual(res_auto["updated_count"], 1)
                self.assertEqual(res_auto["updated_details"][0]["action"], "deleted_to_inherit")

                # Rows MUST be deleted (0 rows), NEVER persisted as value_json == '""'
                remaining_rows = runtime.read_all("SELECT target_key, field_id, value_json FROM configuration_values", ())
                self.assertEqual(len(remaining_rows), 0)

                # Semantic explicit set must no longer retain cleared analysis_provider
                conn = sqlite3.connect(str(root / "semantic-catalog.sqlite3"))
                try:
                    payload_raw, explicit_raw = conn.execute("SELECT payload, explicit FROM settings WHERE id=1").fetchone()
                    self.assertEqual(json.loads(payload_raw)["analysis_provider"], "")
                    self.assertNotIn("analysis_provider", json.loads(explicit_raw))
                finally:
                    conn.close()
            finally:
                runtime.close()

    def test_capability_guard_blocks_text_only_target_on_vision_and_video_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-cap")
            try:
                _t_inst, t_role, t_win = self._seed_targets(runtime)
                with runtime.transaction() as conn:
                    for tk, fid, val in (
                        (t_role.key, "model.calendar.plan.provider", canonical_encode("stale-vis")),
                        (t_role.key, "model.conversation.image_narration.provider", canonical_encode("stale-vis")),
                        (t_role.key, "model.conversation.video_narration.provider", canonical_encode("stale-vis")),
                        (t_win.key, "conversation.image_review.review_provider", canonical_encode("stale-vis")),
                    ):
                        conn.execute(
                            "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                            (tk, fid, val),
                        )

                sem = SemanticStore(root)
                with sem.db() as conn:
                    conn.execute(
                        "UPDATE settings SET revision = 1, payload = ?, explicit = ? WHERE id = 1",
                        (canonical_encode({"vision_review_provider": "stale-vis"}), canonical_encode(["vision_review_provider"])),
                    )
                p_real = root / "extensions" / "reality" / "config.json"
                p_real.parent.mkdir(parents=True, exist_ok=True)
                p_real.write_text(json.dumps({"vision_provider_id": "stale-vis"}), encoding="utf-8")

                text_only = _make_native_provider("text-only", modalities=["text"])
                context = NS(get_all_providers=lambda: [text_only], get_config=lambda: {})
                controller = NS(
                    context=context,
                    config={},
                    native_extensions=None,
                    data_root=root,
                    runtime=runtime,
                    session=None,
                    last_session=None,
                )

                # First call updates only calendar.plan and protects all 5 vision/video slots
                res = replace_stale_provider(controller, runtime, from_provider_id="stale-vis", to_provider_id="text-only")
                self.assertEqual(res["updated_count"], 1)
                self.assertEqual(res["updated_details"][0]["field_id"], "model.calendar.plan.provider")
                self.assertEqual(len(res["skipped_details"]), 5)
                self.assertTrue(all(s["reason"] == "capability_mismatch" for s in res["skipped_details"]))
                self.assertEqual(res["diagnostic_code"], "partial_skipped")
                # Vision slot in reality/config.json was NOT corrupted
                self.assertEqual(json.loads(p_real.read_text(encoding="utf-8"))["vision_provider_id"], "stale-vis")

                # Second call with only vision/video slots left returns 0 updates + capability_mismatch_all
                res2 = replace_stale_provider(controller, runtime, from_provider_id="stale-vis", to_provider_id="text-only")
                self.assertEqual(res2["updated_count"], 0)
                self.assertEqual(res2["diagnostic_code"], "capability_mismatch_all")
                self.assertIn("视觉/视频", res2["diagnostic_message"])
            finally:
                runtime.close()

    def test_primary_fallback_collision_dedup_across_layers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-dedup")
            try:
                _t_inst, t_role, _t_win = self._seed_targets(runtime)
                with runtime.transaction() as conn:
                    # Case 1: primary is live-b, fallback is stale-old,live-c -> replace stale-old -> live-b => fallback becomes live-c
                    conn.execute(
                        "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                        (t_role.key, "model.calendar.plan.provider", canonical_encode("live-b")),
                    )
                    conn.execute(
                        "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                        (t_role.key, "model.calendar.plan.fallback", canonical_encode("stale-old,live-c")),
                    )
                    # Case 2: primary is stale-old, fallback is live-b -> replace stale-old -> live-b => fallback row deleted!
                    conn.execute(
                        "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                        (t_role.key, "model.memory.reflect.provider", canonical_encode("stale-old")),
                    )
                    conn.execute(
                        "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                        (t_role.key, "model.memory.reflect.fallback", canonical_encode("live-b")),
                    )

                sem = SemanticStore(root)
                with sem.db() as conn:
                    conn.execute(
                        "UPDATE settings SET revision = 1, payload = ?, explicit = ? WHERE id = 1",
                        (
                            canonical_encode({
                                "vision_review_provider": "stale-old",
                                "vision_review_fallback_provider": "live-b",
                            }),
                            canonical_encode(["vision_review_provider", "vision_review_fallback_provider"]),
                        ),
                    )

                plugin_config = {
                    "model": {
                        "provider_id": "live-b",
                        "fallback_provider_id": "stale-old",
                        "fallback_provider_ids": ["stale-old", "live-c"],
                    }
                }
                context = NS(
                    get_all_providers=lambda: [_make_native_provider("live-b"), _make_native_provider("live-c")],
                    get_config=lambda: {},
                )
                controller = NS(
                    context=context,
                    config=plugin_config,
                    save_plugin_config=lambda c: (plugin_config.clear(), plugin_config.update(c)),
                    refresh_settings=lambda: None,
                    native_extensions=None,
                    data_root=root,
                    runtime=runtime,
                    session=None,
                    last_session=None,
                )

                res = replace_stale_provider(controller, runtime, from_provider_id="stale-old", to_provider_id="live-b")
                self.assertEqual(res["remaining_stale"], [])

                cal_fb = json.loads(
                    runtime.read_one(
                        "SELECT value_json FROM configuration_values WHERE target_key=? AND field_id=?",
                        (t_role.key, "model.calendar.plan.fallback"),
                    )["value_json"]
                )
                self.assertEqual(cal_fb, "live-c")
                ref_fb = runtime.read_one(
                    "SELECT value_json FROM configuration_values WHERE target_key=? AND field_id=?",
                    (t_role.key, "model.memory.reflect.fallback"),
                )
                self.assertIsNone(ref_fb)
                self.assertEqual(plugin_config["model"]["fallback_provider_ids"], ["live-c"])
                self.assertEqual(plugin_config["model"]["fallback_provider_id"], "live-c")

                conn = sqlite3.connect(str(root / "semantic-catalog.sqlite3"))
                try:
                    payload = json.loads(conn.execute("SELECT payload FROM settings WHERE id=1").fetchone()[0])
                    self.assertEqual(payload["vision_review_provider"], "live-b")
                    self.assertEqual(payload["vision_review_fallback_provider"], "")
                finally:
                    conn.close()
            finally:
                runtime.close()

    def test_non_text_domains_metadata_advisories_and_host_readonly_strictly_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-iso")
            try:
                _t_inst, t_role, _t_win = self._seed_targets(runtime)
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                        (t_role.key, "conversation.presentation.voice_zh_provider_id", canonical_encode("dead-tts")),
                    )
                sem = SemanticStore(root)
                with sem.db() as conn:
                    conn.execute(
                        "UPDATE settings SET revision = 1, payload = ? WHERE id = 1",
                        (canonical_encode({"embedding_provider": "dead-emb", "rerank_provider": "dead-rerank"}),),
                    )
                (root / "extensions" / "together").mkdir(parents=True, exist_ok=True)
                (root / "extensions" / "together" / "config.json").write_text(
                    json.dumps({"speech": {"tts_provider_id": "dead-tts", "stt_provider_id": "dead-stt"}}),
                    encoding="utf-8",
                )
                (root / "decision").mkdir(parents=True, exist_ok=True)
                (root / "decision" / "settings.json").write_text(
                    json.dumps({"enabled": True, "mode": "astrbot", "astrbot_provider_id": "dead-dec"}),
                    encoding="utf-8",
                )
                (root / "pricing").mkdir(parents=True, exist_ok=True)
                (root / "pricing" / "settings.json").write_text(
                    json.dumps({"price_sources": {"newapi:dead-meta": {"provider_id": "dead-meta"}}}),
                    encoding="utf-8",
                )
                (root / "quota").mkdir(parents=True, exist_ok=True)
                (root / "quota" / "stations.json").write_text(
                    json.dumps({"stations": [{"id": "st-1", "name": "中转站A", "astrbot_provider_id": "dead-meta"}]}),
                    encoding="utf-8",
                )

                host_cfg = {
                    "provider_settings": {"default_image_caption_provider_id": "dead-host"},
                    "agent": {
                        "runtime": "astrbot",
                        "config": {
                            "model": {"provider_id": "live-a", "fallback_provider_ids": []},
                            "compression": {"provider_id": "dead-host"},
                        },
                    },
                }
                host_cfg_snapshot = json.dumps(host_cfg, sort_keys=True)
                plugin_config = {
                    "voice_reply": {"provider_id": "dead-tts"},
                    "service_balance": {"advanced_provider_id": "dead-meta"},
                }
                pm = NS(
                    decision_provider_insts=[NS(meta=lambda: NS(id="live-dec"))],
                    curr_decision_provider_inst=None,
                    curr_decision_provider_id="live-dec",
                )
                context = NS(
                    get_all_providers=lambda: [_make_native_provider("live-a")],
                    get_all_tts_providers=lambda: [NS(id="live-tts", meta=lambda: NS(id="live-tts"))],
                    get_all_stt_providers=lambda: [NS(id="live-stt", meta=lambda: NS(id="live-stt"))],
                    get_all_embedding_providers=lambda: [NS(id="live-emb", meta=lambda: NS(id="live-emb"))],
                    get_all_rerank_providers=lambda: [NS(id="live-rerank", meta=lambda: NS(id="live-rerank"))],
                    decision=NS(ask=lambda *a, **kw: None),
                    provider_manager=pm,
                    get_config=lambda: host_cfg,
                )
                controller = NS(
                    context=context,
                    config=plugin_config,
                    native_extensions=None,
                    data_root=root,
                    runtime=runtime,
                    session=None,
                    last_session=None,
                )

                report = scan_stale_providers(controller, runtime)
                # Writable text items must be strictly 0!
                self.assertEqual(report["items"], [])
                self.assertEqual(report["writable_count"], 0)

                # Non-text domains isolated
                domains = {item["domain"] for item in report["non_text_items"]}
                self.assertEqual(domains, {"tts", "stt", "embedding", "rerank", "decision"})

                # Metadata advisories isolated
                meta_scopes = {item["scope"] for item in report["metadata_advisories"]}
                self.assertEqual(meta_scopes, {"pricing", "quota", "service_balance"})

                # Host advisories include 4.30 agent.config.compression.provider_id
                adv_paths = {adv["path"] for adv in report["astrbot_advisories"]}
                self.assertIn("agent.config.compression.provider_id", adv_paths)
                self.assertIn("provider_settings.default_image_caption_provider_id", adv_paths)

                # Zero-change diagnostic codes distinguish each read-only category accurately
                r_host = replace_stale_provider(controller, runtime, from_provider_id="dead-host", to_provider_id="live-a")
                self.assertEqual(r_host["updated_count"], 0)
                self.assertEqual(r_host["diagnostic_code"], "host_advisory_only")
                self.assertEqual(json.dumps(host_cfg, sort_keys=True), host_cfg_snapshot)

                r_meta = replace_stale_provider(controller, runtime, from_provider_id="dead-meta", to_provider_id="live-a")
                self.assertEqual(r_meta["updated_count"], 0)
                self.assertEqual(r_meta["diagnostic_code"], "metadata_advisory_only")

                r_tts = replace_stale_provider(controller, runtime, from_provider_id="dead-tts", to_provider_id="live-a")
                self.assertEqual(r_tts["updated_count"], 0)
                self.assertEqual(r_tts["diagnostic_code"], "non_text_domain_only")
            finally:
                runtime.close()

    def test_zombie_provider_filtered_and_full_cache_invalidation(self):
        invalidate_stale_caches, _save_defaults = _import_model_api_helpers()
        alive = _make_native_provider("live-ok", closed=False)
        zombie_closed = _make_native_provider("zombie-closed", closed=True)
        zombie_evicted = _make_native_provider("zombie-evicted", closed=False)
        pm = NS(inst_map={"live-ok": alive, "zombie-closed": zombie_closed})
        ctx = NS(
            get_all_providers=lambda: [alive, zombie_closed, zombie_evicted],
            provider_manager=pm,
        )
        ctrl = NS(context=ctx, config={}, native_extensions=None, session=None, last_session=None)
        snap = build_live_catalog(ctrl)
        self.assertEqual(snap.text_ids, frozenset({"live-ok"}))

        # Verify _invalidate_stale_caches invokes astrbot_host.perception_summary_cache
        # with variadic 4-domain signature (model, semantic, extensions, native_perception).
        variadic_calls: list[tuple[str, ...]] = []
        fake_mod = types.ModuleType("astrbot_host.perception_summary_cache")
        fake_mod.invalidate_perception_cache = lambda _c, *domains: variadic_calls.append(tuple(domains))
        prev = sys.modules.get("astrbot_host.perception_summary_cache")
        sys.modules["astrbot_host.perception_summary_cache"] = fake_mod
        try:
            invalidate_stale_caches(ctrl)
        finally:
            if prev is None:
                sys.modules.pop("astrbot_host.perception_summary_cache", None)
            else:
                sys.modules["astrbot_host.perception_summary_cache"] = prev
        self.assertEqual(variadic_calls, [("model", "semantic", "extensions", "native_perception")])

        # Also verify fallback for 2-arg (controller, domain) and invalidate_perception_summary_cache alias
        per_domain_calls: list[str] = []
        fake_mod2 = types.ModuleType("astrbot_host.perception_summary_cache")
        fake_mod2.invalidate_perception_summary_cache = lambda _c, domain=None: per_domain_calls.append(str(domain))
        prev2 = sys.modules.get("astrbot_host.perception_summary_cache")
        sys.modules["astrbot_host.perception_summary_cache"] = fake_mod2
        try:
            invalidate_stale_caches(ctrl)
        finally:
            if prev2 is None:
                sys.modules.pop("astrbot_host.perception_summary_cache", None)
            else:
                sys.modules["astrbot_host.perception_summary_cache"] = prev2
        self.assertEqual(per_domain_calls, ["model", "semantic", "extensions", "native_perception"])

    def test_live_provider_catalog_partial_inst_map_and_rerank_embedding_zombie_filter(self):
        # Partial inst_map containing only embedding providers must not wipe live text providers
        emb_live = NS(
            provider_config={"id": "emb-1", "type": "openai_embedding"},
            meta=lambda: NS(id="emb-1", name="emb-1"),
            get_embedding=lambda *_a, **_kw: [0.1],
        )
        txt_live = _make_native_provider("txt-1")
        ctx_partial = NS(
            get_all_providers=lambda: [txt_live],
            provider_manager=NS(inst_map={"emb-1": emb_live}),
        )
        self.assertEqual(list_live_providers(ctx_partial, kind="text"), (txt_live,))
        self.assertEqual(live_provider_ids(ctx_partial, kind="text"), frozenset({"txt-1"}))

        # Alias-keyed inst_map (key != provider_id_of(txt)) keeps instance by object identity
        ctx_alias = NS(
            get_all_providers=lambda: [txt_live],
            provider_manager=NS(inst_map={"custom-alias-key": txt_live}),
        )
        self.assertEqual(list_live_providers(ctx_alias, kind="text"), (txt_live,))

        # Superseded same-ID text instance is dropped while replacement stays live
        txt_new = _make_native_provider("txt-1")
        ctx_replaced = NS(
            get_all_providers=lambda: [txt_live, txt_new],
            provider_manager=NS(inst_map={"txt-1": txt_new}),
        )
        self.assertEqual(list_live_providers(ctx_replaced, kind="text"), (txt_new,))

        # Rerank & embedding zombies evicted from inst_map or with closed _http_client are filtered out
        rr_live = NS(
            provider_config={"id": "rr-live", "type": "vllm_rerank"},
            meta=lambda: NS(id="rr-live", name="rr-live"),
            rerank=lambda *_a, **_kw: [],
            _http_client=NS(is_closed=False),
        )
        rr_zombie = NS(
            provider_config={"id": "rr-zombie", "type": "vllm_rerank"},
            meta=lambda: NS(id="rr-zombie", name="rr-zombie"),
            rerank=lambda *_a, **_kw: [],
        )
        rr_http_closed = NS(
            provider_config={"id": "rr-closed", "type": "vllm_rerank"},
            meta=lambda: NS(id="rr-closed", name="rr-closed"),
            rerank=lambda *_a, **_kw: [],
            _http_client=NS(is_closed=True),
        )
        emb_zombie = NS(
            provider_config={"id": "emb-zombie", "type": "openai_embedding"},
            meta=lambda: NS(id="emb-zombie", name="emb-zombie"),
            get_embedding=lambda *_a, **_kw: [0.1],
        )
        pm = NS(
            inst_map={"rr-live": rr_live, "rr-closed": rr_http_closed, "emb-1": emb_live},
            rerank_provider_insts=[rr_live, rr_zombie, rr_http_closed],
            embedding_provider_insts=[emb_live, emb_zombie],
        )
        ctx_rr = NS(
            get_all_rerank_providers=lambda: [rr_live, rr_zombie, rr_http_closed],
            get_all_embedding_providers=lambda: [emb_live, emb_zombie],
            provider_manager=pm,
        )
        self.assertEqual(list_live_providers(ctx_rr, kind="rerank"), (rr_live,))
        self.assertIsNone(get_live_provider(ctx_rr, "rr-zombie", kind="rerank"))
        self.assertIsNone(get_live_provider(ctx_rr, "rr-closed", kind="rerank"))
        self.assertEqual(list_live_providers(ctx_rr, kind="embedding"), (emb_live,))
        self.assertIsNone(get_live_provider(ctx_rr, "emb-zombie", kind="embedding"))

        # Empty inst_map drops all rerank/embedding zombies left in legacy typed lists
        ctx_empty_map = NS(
            provider_manager=NS(inst_map={}, rerank_provider_insts=[rr_zombie], embedding_provider_insts=[emb_zombie])
        )
        self.assertEqual(list_live_providers(ctx_empty_map, kind="rerank"), ())
        self.assertEqual(list_live_providers(ctx_empty_map, kind="embedding"), ())

    def test_search_settings_bracket_and_chinese_legacy_ids_scan_replace_symmetry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-search-p1")
            try:
                search_file = root / "search" / "settings.json"
                search_file.parent.mkdir(parents=True, exist_ok=True)
                search_file.write_text(
                    json.dumps(
                        {
                            "deepseek_provider_id": "sta1n/[AN]gemini-old",
                            "source_priority": "deepseek",
                            "revision": "rev-legacy",
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                context = NS(
                    get_all_providers=lambda: [
                        _make_native_provider("deepseek-live"),
                        _make_native_provider("bad/[TAG]target"),
                    ],
                    get_config=lambda: {},
                )
                controller = NS(
                    context=context,
                    config={},
                    native_extensions=None,
                    data_root=root,
                    runtime=runtime,
                    session=None,
                    last_session=None,
                )

                # 1. Scan detects bracketed legacy ID
                scan = scan_stale_providers(controller, runtime)
                self.assertEqual(scan["stale_count"], 1)
                self.assertEqual(scan["items"][0]["provider_id"], "sta1n/[AN]gemini-old")

                # 2. Replacing with invalid-format target reports explicit skip (NEVER 0/0/scope_excluded!)
                bad_res = replace_stale_provider(
                    controller, runtime, from_provider_id="sta1n/[AN]gemini-old", to_provider_id="bad/[TAG]target"
                )
                self.assertEqual(bad_res["updated_count"], 0)
                self.assertEqual(len(bad_res["skipped_details"]), 1)
                self.assertEqual(bad_res["skipped_details"][0]["reason"], "invalid_provider_id_format")
                self.assertEqual(bad_res["diagnostic_code"], "all_skipped")

                # 3. Replacing with valid target atomically repairs file and preserves source_priority
                ok_res = replace_stale_provider(
                    controller, runtime, from_provider_id="sta1n/[AN]gemini-old", to_provider_id="deepseek-live"
                )
                self.assertEqual(ok_res["updated_count"], 1)
                self.assertEqual(ok_res["skipped_details"], [])
                self.assertEqual(ok_res["remaining_stale"], [])
                repaired = SearchSettingsStore(root).read()
                self.assertEqual(repaired["deepseek_provider_id"], "deepseek-live")
                self.assertEqual(repaired["source_priority"], "deepseek")

                # 4. Clearing a Chinese legacy ID (to_provider_id="") also succeeds symmetrically
                search_file.write_text(
                    json.dumps({"deepseek_provider_id": "中转站/旧模型", "source_priority": "auto"}, ensure_ascii=False),
                    encoding="utf-8",
                )
                clr_res = replace_stale_provider(
                    controller, runtime, from_provider_id="中转站/旧模型", to_provider_id=""
                )
                self.assertEqual(clr_res["updated_count"], 1)
                self.assertEqual(clr_res["updated_details"][0]["action"], "deleted_to_inherit")
                self.assertEqual(SearchSettingsStore(root).read()["deepseek_provider_id"], "")

                # 5. Corrupted JSON file surfaces config_unreadable instead of silent swallow
                search_file.write_text("{corrupt json", encoding="utf-8")
                corrupt_res = replace_stale_provider(
                    controller, runtime, from_provider_id="missing-id", to_provider_id="deepseek-live"
                )
                self.assertEqual(corrupt_res["updated_count"], 0)
                self.assertTrue(
                    any(item.get("reason") == "config_unreadable" for item in corrupt_res["skipped_details"])
                )
                self.assertEqual(corrupt_res["diagnostic_code"], "all_skipped")
            finally:
                runtime.close()

    def test_runtime_rebind_respects_to_pid_skips_clean_and_accurate_diagnostics(self):
        from companion_v2.conversation.media.image_narration import image_narration_profile

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-rebind-p12")
            try:
                _t_inst, t_role, _t_win = self._seed_targets(runtime)
                pure_text = _make_local_provider("pure-text", ("text",))
                dead_vis = _make_local_provider("dead-vision", ("text", "image"))
                live_vis_1 = _make_local_provider("live-vision-1", ("text", "image"))
                live_vis_2 = _make_local_provider("live-vision-2", ("text", "image"))
                profiles = (
                    image_prompt_authoring_profile("pure-text", max_output_tokens=4096),
                    image_narration_profile("dead-vision", max_output_tokens=4096),
                )
                registry = FieldRegistry(version="p12.v1", fields=configuration_fields(profiles))
                config_svc = ConfigurationService(runtime, registry)
                router = ModelRouter(
                    config_svc,
                    profiles,
                    (pure_text, dead_vis, live_vis_1, live_vis_2),
                    live_provider_ids=lambda: frozenset({"pure-text", "live-vision-1", "live-vision-2"}),
                )
                rebind_calls: list[dict] = []

                class _TrackedSession:
                    def __init__(self):
                        self.settings = NS(common=NS(provider_id="pure-text", fallback_provider_id=""))
                        self.application = NS(router=router)

                    def rebind_global_model_defaults(self, *args, **kwargs):
                        rebind_calls.append({"args": args, "kwargs": kwargs})
                        return {"rebound": True}

                session = _TrackedSession()
                native_ctx = NS(
                    get_all_providers=lambda: [
                        _make_native_provider("pure-text", modalities=["text"]),
                        _make_native_provider("live-vision-1", modalities=["text", "image"]),
                        _make_native_provider("live-vision-2", modalities=["text", "image"]),
                    ],
                    get_config=lambda: {},
                )
                controller = NS(
                    context=native_ctx,
                    config={"model": {"provider_id": "pure-text", "fallback_provider_id": ""}},
                    settings=NS(common=NS(provider_id="pure-text", fallback_provider_id="")),
                    native_extensions=None,
                    data_root=root,
                    runtime=runtime,
                    session=session,
                    last_session=None,
                )

                # 1. Choosing pure-text to replace dead-vision on image_narration MUST be guarded (NOT scope_excluded!)
                blocked = replace_stale_provider(
                    controller,
                    runtime,
                    from_provider_id="dead-vision",
                    to_provider_id="pure-text",
                    session=session,
                )
                self.assertEqual(blocked["updated_count"], 0)
                self.assertEqual(blocked["diagnostic_code"], "capability_mismatch_all")
                self.assertEqual(router.profiles["conversation.image_narration"].default_provider, "dead-vision")

                # 2. Choosing live-vision-2 MUST rebind image_narration to live-vision-2 (NOT live-vision-1!)
                chosen = replace_stale_provider(
                    controller,
                    runtime,
                    from_provider_id="dead-vision",
                    to_provider_id="live-vision-2",
                    session=session,
                )
                self.assertEqual(chosen["updated_count"], 1)
                self.assertEqual(chosen["runtime_rebound_count"], 1)
                self.assertEqual(chosen["updated_details"][0]["to_provider_id"], "live-vision-2")
                self.assertEqual(router.profiles["conversation.image_narration"].default_provider, "live-vision-2")
                self.assertEqual(router.profiles["image.prompt_authoring"].default_provider, "pure-text")
                # Profile-only rebind did NOT unnecessarily rebuild global session.model
                self.assertEqual(rebind_calls, [])

                # 3. With clean runtime memory & blank global default, role-only replace must NOT rebind or hijack global
                controller.config["model"]["provider_id"] = ""
                controller.settings = NS(common=NS(provider_id="", fallback_provider_id=""))
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                        (t_role.key, "model.calendar.plan.provider", canonical_encode("dead-role")),
                    )
                role_only = replace_stale_provider(
                    controller,
                    runtime,
                    from_provider_id="dead-role",
                    to_provider_id="live-vision-2",
                    session=session,
                )
                self.assertEqual(role_only["updated_count"], 1)
                self.assertEqual(role_only["runtime_rebound_count"], 0)
                self.assertEqual(rebind_calls, [])
                self.assertEqual(session.settings.common.provider_id, "pure-text")

                # 4. Real scope_excluded only when stale item's scope is actually outside active_scopes
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 2)",
                        (t_role.key, "model.calendar.plan.provider", canonical_encode("dead-scoped")),
                    )
                excl = replace_stale_provider(
                    controller,
                    runtime,
                    from_provider_id="dead-scoped",
                    to_provider_id="pure-text",
                    scopes=["search"],
                    session=session,
                )
                self.assertEqual(excl["updated_count"], 0)
                self.assertEqual(excl["diagnostic_code"], "scope_excluded")
            finally:
                runtime.close()

    def test_concurrency_rebind_order_snapshot_rooms_and_no_config_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-conc-p13")
            try:
                old_local = _make_local_provider("old-p", ("text",))
                new_local = _make_local_provider("new-p", ("text",))
                profiles = (image_prompt_authoring_profile("old-p", max_output_tokens=4096),)
                registry = FieldRegistry(version="p13.v1", fields=configuration_fields(profiles))
                events: list[str] = []

                class _OrderConfigService(ConfigurationService):
                    def __init__(self, rt, reg):
                        super().__init__(rt, reg)
                        self._reg_reads = 0

                    @property
                    def registry(self):
                        self._reg_reads += 1
                        return self._registry_backing

                    @registry.setter
                    def registry(self, value):
                        if hasattr(self, "_registry_backing"):
                            events.append("registry")
                        self._registry_backing = value

                class _OrderRouter(ModelRouter):
                    @property
                    def profiles(self):
                        return self._profiles_backing

                    @profiles.setter
                    def profiles(self, value):
                        if hasattr(self, "_profiles_backing"):
                            events.append("profiles")
                        self._profiles_backing = value

                config_svc = _OrderConfigService(runtime, registry)
                router = _OrderRouter(
                    config_svc,
                    profiles,
                    (old_local, new_local),
                    live_provider_ids=lambda: frozenset({"new-p"}),
                )

                # 1. Verify registry is published STRICTLY BEFORE profiles (eliminating torn-read)
                events.clear()
                router.rebind_profile_defaults("new-p", ())
                self.assertEqual(events, ["registry", "profiles"])

                # 2. Verify ConfigurationService._snapshot reads self.registry strictly ONCE
                role_ref = SubjectRef("inst-conc-p13", SubjectKind.BOT, "bot-1")
                actor = NS(
                    principal=NS(host_id="h", platform="qq", native_account_id="u1"),
                    subject=SubjectRef("inst-conc-p13", SubjectKind.HUMAN, "u1"),
                    binding_id="b-1",
                    binding_revision=1,
                )
                config_svc._authorize = lambda *_a, **_kw: (NS(tier=NS(value="core")), 0)
                config_svc._reg_reads = 0
                snap = config_svc._snapshot(
                    actor,
                    ConfigTarget("inst-conc-p13", ConfigLayer.ROLE, role_ref),
                    "model.image.prompt_authoring",
                    datetime(2026, 12, 10, 4, 0, tzinfo=timezone.utc),
                )
                self.assertEqual(config_svc._reg_reads, 1)
                self.assertEqual(snap.schema_version, "p13.v1")

                # 3. Verify fallback _replace_plugin_config NEVER calls config.clear() (no empty-dict window)
                class _NoClearDict(dict):
                    def clear(self):
                        raise AssertionError("config.clear() must never be called")

                # 4. Verify together_svc.rooms iteration snapshots values safely even under concurrent mutation
                class _MutatingRoomsDict(dict):
                    def values(self):
                        # Mutate dict on first iteration step to prove callers snapshot via tuple(...)
                        snap_vals = list(super().values())
                        self["r-concurrent"] = NS(room_id="r-concurrent", model_provider_id="new-p")
                        return iter(snap_vals)

                cfg_no_clear = _NoClearDict({"model": {"provider_id": "old-p"}})
                rooms_dict = _MutatingRoomsDict({"r-1": NS(room_id="r-1", model_provider_id="old-p")})
                together_svc = NS(config={}, rooms=rooms_dict, detached_rooms={})
                ctrl = NS(
                    context=NS(get_all_providers=lambda: [_make_native_provider("new-p")], get_config=lambda: {}),
                    config=cfg_no_clear,
                    native_extensions=NS(service=lambda n: together_svc if n == "together" else None),
                    data_root=root,
                    runtime=runtime,
                    session=None,
                    last_session=None,
                )
                res = replace_stale_provider(ctrl, runtime, from_provider_id="old-p", to_provider_id="new-p")
                self.assertEqual(res["updated_count"], 2)
                self.assertEqual(cfg_no_clear["model"]["provider_id"], "new-p")
                self.assertEqual(rooms_dict["r-1"].model_provider_id, "new-p")
            finally:
                runtime.close()

    def test_video_relay_sync_mapping_config_and_diagnostic_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-p15")
            try:
                _t_inst, t_role, _t_win = self._seed_targets(runtime)
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                        (t_role.key, "model.conversation.video_narration.provider", canonical_encode("dead-vid")),
                    )

                # Simulate newly added OpenAI-compatible vision relay provider NOT yet in router.providers
                sync_calls: list[bool] = []
                new_relay_local = replace(
                    _make_local_provider("new-relay", ("text", "image")),
                    model="gpt-4o",
                    supports_video_relay=True,
                )
                router_providers: dict[str, LocalProvider] = {}

                def _sync(*, register_missing=False):
                    sync_calls.append(bool(register_missing))
                    if register_missing:
                        router_providers["new-relay"] = new_relay_local

                fake_router = NS(providers=router_providers, sync_live_providers=_sync)
                fake_session = NS(application=NS(router=fake_router))
                ctrl = NS(
                    context=NS(
                        get_all_providers=lambda: [_make_native_provider("new-relay", modalities=["text", "image"])],
                        get_all_tts_providers=lambda: [NS(id="live-tts", meta=lambda: NS(id="live-tts"))],
                        get_config=lambda: {},
                    ),
                    config=MappingProxyType({"model": MappingProxyType({"provider_id": "new-relay"})}),
                    native_extensions=None,
                    data_root=root,
                    runtime=runtime,
                    session=fake_session,
                    last_session=None,
                )

                # QzoneLifePublisher._provider_id works with read-only MappingProxyType
                self.assertEqual(QzoneLifePublisher._provider_id(ctrl, fake_session), "new-relay")

                # build_live_catalog syncs router first so new-relay is allowed for video_narration
                res = replace_stale_provider(
                    ctrl, runtime, from_provider_id="dead-vid", to_provider_id="new-relay", session=fake_session
                )
                self.assertTrue(any(sync_calls), "build_live_catalog must call router.sync_live_providers(register_missing=True)")
                self.assertEqual(res["updated_count"], 1)
                self.assertEqual(res["skipped_details"], [])
                self.assertEqual(res["remaining_stale"], [])

                # non_text_domain_only message uses accurate wording "跨域替换"
                with runtime.transaction() as conn:
                    conn.execute(
                        "INSERT INTO configuration_values(target_key, field_id, value_json, revision) VALUES (?, ?, ?, 1)",
                        (t_role.key, "conversation.presentation.voice_zh_provider_id", canonical_encode("dead-tts")),
                    )
                tts_res = replace_stale_provider(
                    ctrl, runtime, from_provider_id="dead-tts", to_provider_id="new-relay", session=fake_session
                )
                self.assertEqual(tts_res["diagnostic_code"], "non_text_domain_only")
                self.assertIn("跨域替换", tts_res["diagnostic_message"])
                self.assertNotIn("跨城替换", tts_res["diagnostic_message"])
            finally:
                runtime.close()


class SaveGlobalDefaultsAndSingleTargetTests(unittest.IsolatedAsyncioTestCase):
    async def test_save_global_model_defaults_rebinds_once_not_twice(self):
        _inv, save_global_model_defaults = _import_model_api_helpers()
        rebind_calls: list[dict] = []
        refresh_calls: list[bool] = []
        cfg = {"model": {"provider_id": "old-a", "fallback_provider_id": "", "fallback_provider_ids": []}}

        class _FakeSession:
            def rebind_global_model_defaults(self, settings=None, **kwargs):
                rebind_calls.append({"settings": settings, **kwargs})
                return {"rebound": True}

        class _FakeController:
            def __init__(self):
                self.config = cfg
                self.context = None
                self.native_types = None
                self.settings = NS(common=NS(provider_id="old-a", fallback_provider_id=""))
                self.settings_error = None
                self.session = _FakeSession()
                self.last_session = None
                self.native_extensions = None

            def save_plugin_config(self, cand):
                self.config.update(cand)

            def refresh_settings(self, *, rebind_models: bool = True):
                refresh_calls.append(rebind_models)
                self.settings = NS(common=NS(provider_id=self.config["model"]["provider_id"], fallback_provider_id=""))
                if rebind_models:
                    self.session.rebind_global_model_defaults(self.settings)

        ctrl = _FakeController()
        res = await save_global_model_defaults(
            ctrl,
            {"provider_id": "live-new", "fallback_provider_ids": []},
            allowed_provider_ids={"live-new"},
        )
        self.assertTrue(res["saved"])
        self.assertTrue(res["runtime_rebound"])
        self.assertEqual(refresh_calls, [False])
        self.assertEqual(len(rebind_calls), 1, "must rebind runtime session exactly once")
        self.assertEqual(rebind_calls[0]["primary_id"], "live-new")

    def test_single_target_staging_clear_global_default_resolves_bootstrap_not_boot_frozen(self):
        # Verify AstrBotStagingSession.rebind_global_model_defaults falls back to resolve_bootstrap_provider
        # when global default is cleared (primary_id=None and new_settings.provider_id==""), NOT boot-frozen profile!
        from astrbot_host.bootstrap_provider import resolve_bootstrap_provider

        host_live = _make_native_provider("host-current-default")
        fake_ctx = NS(
            get_using_provider=lambda: host_live,
            get_all_providers=lambda: [host_live],
        )
        self.assertEqual(resolve_bootstrap_provider(fake_ctx, None, "").provider_id, "host-current-default")

        if importlib.util.find_spec("astrbot") is not None:
            from companion_v2.adapters.astrbot.staging import AstrBotStagingSession

            router_calls: list[tuple] = []
            sess = AstrBotStagingSession.__new__(AstrBotStagingSession)
            sess.profile = NS(
                provider_id="boot-frozen-old",
                tariff=None,
                max_output_tokens=8192,
                maximum_input_estimate=32768,
                output_parameter="max_tokens",
                streaming=False,
            )
            sess._context = fake_ctx
            sess.native_types = NS(is_text_provider=lambda _p: True)
            sess.application = NS(
                router=NS(
                    rebind_profile_defaults=lambda p, fb, **kw: (router_calls.append((p, fb, kw)), 1)[1]
                )
            )
            sess.native_tool_port = None
            res = sess.rebind_global_model_defaults(
                NS(provider_id="", fallback_provider_id=""),
                primary_id=None,
                fallback_provider_id=(),
            )
            self.assertEqual(res["primary_id"], "host-current-default")
            self.assertEqual(router_calls[0][0], "host-current-default")

    def test_together_deepseek_asr_healthy_zero_false_positive_and_missing_creds_clear_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-ds-asr")
            try:
                (root / "extensions" / "together").mkdir(parents=True, exist_ok=True)
                together_cfg_path = root / "extensions" / "together" / "config.json"
                # Also verify Laya decision "default" sentinel produces 0 false positive
                (root / "decision").mkdir(parents=True, exist_ok=True)
                (root / "decision" / "settings.json").write_text(
                    json.dumps({"enabled": True, "mode": "astrbot", "astrbot_provider_id": "default"}),
                    encoding="utf-8",
                )

                pm = NS(
                    decision_provider_insts=[NS(meta=lambda: NS(id="live-dec"))],
                    curr_decision_provider_inst=None,
                    curr_decision_provider_id="live-dec",
                )

                def _run_scan(speech_cfg: dict, host_cfg: dict, stt_list: list):
                    together_cfg_path.write_text(
                        json.dumps({"speech": speech_cfg}, ensure_ascii=False),
                        encoding="utf-8",
                    )
                    ctx = NS(
                        get_all_providers=lambda: [_make_native_provider("live-a")],
                        get_all_stt_providers=lambda: stt_list,
                        decision=NS(ask=lambda *a, **kw: None),
                        provider_manager=pm,
                        get_config=lambda: host_cfg,
                    )
                    ctrl = NS(
                        context=ctx,
                        config={},
                        native_extensions=None,
                        data_root=root,
                        runtime=runtime,
                        session=None,
                        last_session=None,
                    )
                    return scan_stale_providers(ctrl, runtime)

                # Case 1: Host has enabled deepseek_stt_api with valid key (real machine scenario) -> 0 false positive
                rep1 = _run_scan(
                    {"stt_mode": "astrbot", "stt_provider_id": "deepseek_asr", "deepseek_asr_api_key": ""},
                    {
                        "provider": [
                            {
                                "id": "deepseek_stt",
                                "type": "deepseek_stt_api",
                                "enable": True,
                                "api_base": "https://api.deepseek.com/v1",
                                "api_key": "test-dummy-ds-cred-1",
                            }
                        ],
                        "provider_sources": [],
                    },
                    [NS(id="deepseek_stt", meta=lambda: NS(id="deepseek_stt"))],
                )
                self.assertEqual(rep1["non_text_items"], [])

                # Case 2: No AstrBot STT providers at all, but provider_sources has official DeepSeek key -> 0 false positive
                rep2 = _run_scan(
                    {"stt_mode": "astrbot", "stt_provider_id": "deepseek_asr", "deepseek_asr_api_key": ""},
                    {
                        "provider": [],
                        "provider_sources": [
                            {
                                "id": "deepseek",
                                "enable": True,
                                "api_base": "https://api.deepseek.com/v1",
                                "api_key": "test-dummy-ds-cred-2",
                            }
                        ],
                    },
                    [],
                )
                self.assertEqual(rep2["non_text_items"], [])

                # Case 3: builtin:deepseek_asr with explicit speech.deepseek_asr_api_key -> 0 false positive
                rep3 = _run_scan(
                    {
                        "stt_mode": "astrbot",
                        "stt_provider_id": "builtin:deepseek_asr",
                        "deepseek_asr_api_key": "test-dummy-ds-cred-3",
                    },
                    {"provider": [], "provider_sources": []},
                    [],
                )
                self.assertEqual(rep3["non_text_items"], [])

                # Case 4: builtin:deepseek_asr with NO usable credentials -> clear actionable warning
                rep4 = _run_scan(
                    {"stt_mode": "astrbot", "stt_provider_id": "builtin:deepseek_asr", "deepseek_asr_api_key": ""},
                    {
                        "provider": [
                            {
                                "id": "deepseek_stt",
                                "type": "deepseek_stt_api",
                                "enable": False,
                                "api_key": "test-dummy-disabled",
                            }
                        ],
                        "provider_sources": [],
                    },
                    [],
                )
                self.assertEqual(len(rep4["non_text_items"]), 1)
                item = rep4["non_text_items"][0]
                self.assertEqual(item["domain"], "stt")
                self.assertEqual(item["provider_id"], "builtin:deepseek_asr")
                self.assertEqual(item["reason"], "deepseek_asr_missing_credentials")
                self.assertIn("一起房间内置 DeepSeek 语音识别缺少可用凭证", item["detail"])
                self.assertEqual(item["nav_target"], "ext:together:speech.stt_provider_id")
            finally:
                runtime.close()

    def test_newapi_pricing_sources_skip_disabled_and_healthy_anonymous_while_flagging_orphan_and_bearer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-newapi")
            try:
                (root / "pricing").mkdir(parents=True, exist_ok=True)
                (root / "pricing" / "settings.json").write_text(
                    json.dumps(
                        {
                            "price_sources": {
                                # 1. Explicitly disabled -> MUST skip
                                "newapi:disabled-src": {
                                    "enabled": False,
                                    "kind": "newapi",
                                    "label": "disabled-site",
                                    "provider_id": "disabled-site/old",
                                    "url": "https://disabled.example/api/pricing",
                                },
                                # 2. Anonymous & same active station URL -> MUST skip (real user case)
                                "newapi:relay-a/old-model": {
                                    "enabled": True,
                                    "kind": "newapi",
                                    "label": "relay-a",
                                    "provider_id": "relay-a/old-model",
                                    "url": "https://relay-a.example/api/pricing",
                                },
                                # 3. Anonymous & catalog status == "ok" -> MUST skip
                                "newapi:public-ok/old-model": {
                                    "enabled": True,
                                    "kind": "newapi",
                                    "label": "public-ok",
                                    "provider_id": "public-ok/old-model",
                                    "url": "https://public-ok.example/api/pricing",
                                },
                                # 4. Bearer-authenticated source with removed provider -> MUST flag
                                "newapi:relay-a/dead-bearer": {
                                    "enabled": True,
                                    "kind": "newapi",
                                    "label": "relay-a-bearer",
                                    "auth_mode": "bearer",
                                    "provider_id": "relay-a/dead-bearer",
                                    "url": "https://relay-a.example/api/pricing",
                                },
                                # 5. Orphan anonymous source (error status, no active station) -> MUST flag
                                "newapi:orphan/dead": {
                                    "enabled": True,
                                    "kind": "newapi",
                                    "label": "orphan-site",
                                    "provider_id": "orphan/dead",
                                    "url": "https://orphan.example/api/pricing",
                                },
                            }
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                (root / "pricing" / "catalog.json").write_text(
                    json.dumps(
                        {
                            "sources": {
                                "newapi:relay-a/old-model": {
                                    "status": "ok",
                                    "auth_mode": "anonymous",
                                    "model_count": 136,
                                },
                                "newapi:public-ok/old-model": {
                                    "status": "ok",
                                    "auth_mode": "anonymous",
                                    "model_count": 42,
                                },
                                "newapi:relay-a/dead-bearer": {
                                    "status": "ok",
                                    "auth_mode": "bearer",
                                    "model_count": 10,
                                },
                                "newapi:orphan/dead": {
                                    "status": "error",
                                    "auth_mode": "anonymous",
                                    "model_count": 0,
                                },
                            }
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                (root / "quota").mkdir(parents=True, exist_ok=True)
                (root / "quota" / "stations.json").write_text(
                    json.dumps(
                        {
                            "stations": [
                                {"id": "st-off", "name": "停用站", "enabled": False, "astrbot_provider_id": "gone-off"},
                                {"id": "st-on", "name": "启用失联站", "enabled": True, "astrbot_provider_id": "gone-on"},
                            ]
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )

                live_prov = _make_native_provider("relay-a/live-model")
                live_prov.provider_config["api_base"] = "https://relay-a.example/v1"
                host_cfg = {
                    "provider": [
                        {
                            "id": "relay-a/live-model",
                            "enable": True,
                            "api_base": "https://relay-a.example/v1",
                        }
                    ],
                    "provider_sources": [
                        {
                            "id": "relay-a",
                            "enable": True,
                            "api_base": "https://relay-a.example/",
                        }
                    ],
                }
                pm = NS(
                    provider_sources_config=[
                        {"id": "relay-a", "enable": True, "api_base": "https://relay-a.example/"}
                    ]
                )
                ctx = NS(
                    get_all_providers=lambda: [live_prov],
                    provider_manager=pm,
                    get_config=lambda: host_cfg,
                )
                ctrl = NS(
                    context=ctx,
                    config={},
                    native_extensions=None,
                    data_root=root,
                    runtime=runtime,
                    session=None,
                    last_session=None,
                )
                report = scan_stale_providers(ctrl, runtime)
                pricing_advs = [a for a in report["metadata_advisories"] if a["scope"] == "pricing"]
                pricing_sids = {a["source_id"] for a in pricing_advs}
                self.assertEqual(pricing_sids, {"newapi:relay-a/dead-bearer", "newapi:orphan/dead"})
                self.assertTrue(all(a.get("nav_target") == "model_tab:pricing" for a in pricing_advs))
                quota_advs = [a for a in report["metadata_advisories"] if a["scope"] == "quota"]
                self.assertEqual([a["station_id"] for a in quota_advs], ["st-on"])
                self.assertEqual(quota_advs[0]["nav_target"], "model_tab:quota")
            finally:
                runtime.close()

    def test_astrbot_host_advisories_include_friendly_chinese_labels_guides_and_raw_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = StorageRuntime.open(data_root=root, installation_id="inst-host-guide")
            try:
                host_cfg = {
                    "provider_settings": {
                        "default_image_caption_provider_id": "dead-cap",
                        "fallback_chat_models": ["dead-legacy-fb"],
                    },
                    "agent": {
                        "runtime": "astrbot",
                        "config": {
                            "model": {
                                "provider_id": "dead-chat",
                                "fallback_provider_ids": ["dead-fb"],
                            },
                            "compression": {"provider_id": "dead-comp"},
                        },
                    },
                }
                ctx = NS(
                    get_all_providers=lambda: [_make_native_provider("live-a")],
                    get_config=lambda: host_cfg,
                )
                ctrl = NS(
                    context=ctx,
                    config={},
                    native_extensions=None,
                    data_root=root,
                    runtime=runtime,
                    session=None,
                    last_session=None,
                )
                report = scan_stale_providers(ctrl, runtime)
                by_path = {a["path"]: a for a in report["astrbot_advisories"]}
                cap = by_path["provider_settings.default_image_caption_provider_id"]
                self.assertTrue(cap["read_only"])
                self.assertEqual(cap["label"], "图片转述模型")
                self.assertEqual(cap["guide"], "AstrBot「配置文件 → AI → 模型 → 图片转述模型」")
                self.assertIn("AstrBot「配置文件 → AI → 模型 → 图片转述模型」", cap["message"])
                self.assertIn("provider_settings.default_image_caption_provider_id", cap["message"])

                chat = by_path["agent.config.model.provider_id"]
                self.assertEqual(chat["label"], "默认对话模型")
                self.assertIn("AstrBot「配置文件 → AI → 模型 → 对话模型」", chat["message"])

                comp = by_path["agent.config.compression.provider_id"]
                self.assertEqual(comp["label"], "上下文压缩模型")
                self.assertIn("AstrBot「配置文件 → AI → 压缩」", comp["message"])
            finally:
                runtime.close()

    def test_pricing_redetect_gently_self_heals_stale_provider_id_when_live_ids_given(self):
        try:
            import asyncio
            from companion_v2.model_gateway.pricing import PricingSettingsStore
            from companion_v2.model_gateway.pricing_catalog import PriceCatalogStore
            from astrbot_host.pricing_sources import PricingCatalogService
        except ModuleNotFoundError:
            self.skipTest("aiohttp not installed in offline environment")

        class _Resp:
            def __init__(self, body: bytes):
                self.status = 200
                self.headers = {}
                self._body = body

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_a):
                return False

            @property
            def content(self):
                body = self._body

                class _Stream:
                    async def iter_chunked(self, _n):
                        yield body

                return _Stream()

        class _Sess:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_a):
                return False

            def get(self, url, **_kw):
                if url.endswith("/api/pricing"):
                    payload = json.dumps({
                        "success": True,
                        "data": [{"model_name": "gemini-4", "quota_type": 0, "model_ratio": 1.0, "completion_ratio": 2.0}],
                    }).encode("utf-8")
                    return _Resp(payload)
                return _Resp(json.dumps({"success": True, "data": {"system_name": "RelayA"}}).encode("utf-8"))

        async def _run():
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                s_store = PricingSettingsStore(root)
                c_store = PriceCatalogStore(root)
                svc = PricingCatalogService(
                    s_store,
                    c_store,
                    session_factory=lambda _t: _Sess(),
                )
                det1 = await svc.detect_newapi_source(
                    provider_id="relay-a/old-deleted",
                    api_base="https://relay-a.example/v1",
                    supplier_label="RelayA",
                )
                self.assertTrue(det1["ok"])
                self.assertEqual(det1["status"]["provider_id"], "relay-a/old-deleted")

                # Re-probe with live_provider_ids where old-deleted is still alive -> preserve existing
                det2 = await svc.detect_newapi_source(
                    provider_id="relay-a/new-live",
                    api_base="https://relay-a.example/v1",
                    supplier_label="RelayA",
                    live_provider_ids={"relay-a/old-deleted", "relay-a/new-live"},
                )
                self.assertTrue(det2["deduplicated"])
                self.assertEqual(det2["status"]["provider_id"], "relay-a/old-deleted")

                # Re-probe after old-deleted was removed -> gently self-heal to relay-a/new-live!
                det3 = await svc.detect_newapi_source(
                    provider_id="relay-a/new-live",
                    api_base="https://relay-a.example/v1",
                    supplier_label="RelayA",
                    live_provider_ids={"relay-a/new-live"},
                )
                self.assertTrue(det3["deduplicated"])
                self.assertEqual(det3["status"]["provider_id"], "relay-a/new-live")
                saved_cfg = s_store.read()["price_sources"][det3["source_id"]]
                self.assertEqual(saved_cfg["provider_id"], "relay-a/new-live")

        asyncio.run(_run())


try:
    from tests.multi_host_support import MultiFixture
    from tests.native_adapter_support import FakeProvider

    _HAS_ASTRBOT_RUNTIME = True
except ModuleNotFoundError:
    class _NoOpFixture:
        pass

    MultiFixture = _NoOpFixture  # type: ignore[misc, assignment]
    FakeProvider = None  # type: ignore[assignment]
    _HAS_ASTRBOT_RUNTIME = False


@unittest.skipUnless(_HAS_ASTRBOT_RUNTIME, "requires AstrBot + aiocqhttp runtime dependencies")
class LiveMultiHostHotRebindTests(MultiFixture, unittest.IsolatedAsyncioTestCase):
    async def test_live_multi_host_session_rebind_global_model_defaults_without_restart(self):
        """Boot real MultiHostSession on native-model, remove it, replace -> live-new without restarting."""
        from companion_v2.model_gateway.management import ModelManagement

        old_provider = self.native.provider
        new_provider = FakeProvider()
        new_provider.provider_config["id"] = "live-new"
        backup_provider = FakeProvider()
        backup_provider.provider_config["id"] = "live-backup"
        providers = {
            "native-model": old_provider,
            "live-new": new_provider,
            "live-backup": backup_provider,
        }
        self.native.get_provider_by_id = providers.get
        self.native.get_all_providers = lambda: list(providers.values())

        def _save(candidate):
            self.controller.config.clear()
            self.controller.config.update(candidate)

        self.controller.save_plugin_config = _save
        self.controller.config["model"]["provider_id"] = "native-model"
        self.controller.config["model"]["fallback_provider_id"] = "live-backup"
        self.controller.config["model"]["fallback_provider_ids"] = ["live-backup"]

        app = await self.start_host()
        session = self.controller.session
        self.assertEqual(app.router.profiles["image.prompt_authoring"].default_provider, "native-model")
        self.assertEqual(self.controller.native_extensions.together_execution["model_provider_id"], "native-model")

        # Remove "native-model" from AstrBot live catalog while host keeps running!
        providers.pop("native-model")
        # Execute one-click replace ("native-model" -> "live-new") WITHOUT restarting host!
        res = replace_stale_provider(
            self.controller,
            session.application.runtime,
            from_provider_id="native-model",
            to_provider_id="live-new",
            session=session,
        )
        self.assertGreaterEqual(res["updated_count"], 1)
        self.assertEqual(res["remaining_stale"], [])
        self.assertEqual(self.controller.config["model"]["provider_id"], "live-new")
        self.assertEqual(app.router.profiles["image.prompt_authoring"].default_provider, "live-new")
        self.assertEqual(
            app.configuration.registry.fields["model.image.prompt_authoring.provider"].default,
            "live-new",
        )
        self.assertEqual(session.settings.common.provider_id, "live-new")
        self.assertEqual(session.model.provider_id, "live-new")
        self.assertEqual(self.controller.native_extensions.together_execution["model_provider_id"], "live-new")
        self.assertEqual(QzoneLifePublisher._provider_id(self.controller, session), "live-new")

        # ModelManagement.status() must report image.prompt_authoring == "live-new" and NOT stale!
        from astrbot_host.management_identity import dashboard_operator

        context, _ = await session.synchronize(self.controller.settings.target("first"))
        operator = dashboard_operator(session.application.runtime, "administrator", at=self.clock.now())
        status = ModelManagement(app, context).status(operator, layer=ConfigLayer.ROLE).unwrap()
        prompt_task = next(t for t in status["tasks"] if t["kind"] == "image.prompt_authoring")
        self.assertEqual(prompt_task["fields"]["provider"]["value"], "live-new")
        self.assertFalse(prompt_task["fields"]["provider"].get("stale", False))


if __name__ == "__main__":
    unittest.main()
