"""Tests for LiveProviderCatalog, zombie cache eviction, hot-register, and zero startup lookup spam."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

from astrbot_host.live_provider_catalog import (
    LiveProviderCatalog,
    STALE_PROVIDER_REASON,
    catalog_signature,
    get_live_provider,
    list_live_text_providers,
    list_live_tts_providers,
    live_provider_ids,
    provider_supports_modality,
)
from astrbot_host.model_api import ModelWebAPI
from astrbot_host.native import NativeProbeService
from companion_v2.adapters.astrbot.provider import AstrBotTextProvider
from companion_v2.configuration.models import ConfigLayer, ConfigTarget
from companion_v2.execution.models import ProviderBinding, TaskError
from companion_v2.model_gateway.management import ModelManagement
from companion_v2.model_gateway.models import LocalProvider
from companion_v2.model_gateway.routing import ModelRouter
from tests.test_model_gateway import ModelFixture


def _fake_provider(pid: str, *, model: str = "m1", ptype: str = "openai_chat_completion", modalities=None):
    cfg = {"id": pid, "type": ptype, "model": model}
    if modalities is not None:
        cfg["modalities"] = modalities
    return NS(
        provider_config=cfg,
        meta=lambda: NS(id=pid, name=pid),
        get_model=lambda: model,
    )


class LiveProviderCatalogTests(unittest.TestCase):
    def test_empty_catalog_and_absent_id_never_call_get_provider_by_id(self):
        forbidden = Mock(side_effect=AssertionError("get_provider_by_id must never be called"))
        empty_ctx = NS(get_all_providers=lambda: [], get_provider_by_id=forbidden)
        self.assertIsNone(get_live_provider(empty_ctx, "deleted-a"))
        self.assertEqual(live_provider_ids(empty_ctx, "text"), frozenset())
        forbidden.assert_not_called()

        prov_b = _fake_provider("model-b", model="gemini-b")
        live_ctx = NS(get_all_providers=lambda: [prov_b], get_provider_by_id=forbidden)
        self.assertIsNone(get_live_provider(live_ctx, "deleted-a"))
        self.assertIs(get_live_provider(live_ctx, "model-b"), prov_b)
        self.assertEqual(list_live_text_providers(live_ctx), (prov_b,))
        forbidden.assert_not_called()

    def test_tts_listing_and_catalog_signature_changes(self):
        tts_a = _fake_provider("tts-a", model="v1", ptype="fishaudio")
        tts_b = _fake_provider("tts-b", model="v2", ptype="openai_tts")
        live_text = [_fake_provider("p-a", model="m1", modalities=[])]
        live_tts = [tts_a]
        ctx = NS(
            get_all_providers=lambda: list(live_text),
            get_all_tts_providers=lambda: list(live_tts),
        )
        self.assertEqual(list_live_tts_providers(ctx), (tts_a,))
        self.assertEqual(live_provider_ids(ctx, kind="tts"), frozenset({"tts-a"}))
        self.assertIs(get_live_provider(ctx, "tts-a", kind="tts"), tts_a)
        self.assertIsNone(get_live_provider(ctx, "tts-b", kind="tts"))

        sig1 = catalog_signature(ctx)
        live_text.append(_fake_provider("p-b", model="m2", modalities=["text", "image"]))
        sig2 = catalog_signature(ctx)
        self.assertNotEqual(sig1, sig2)

        # Wrapper object matches module functions.
        catalog = LiveProviderCatalog(ctx)
        self.assertEqual(catalog.ids("text"), frozenset({"p-a", "p-b"}))
        self.assertEqual(catalog.signature(), sig2)
        live_tts.append(tts_b)
        self.assertEqual(catalog.ids("tts"), frozenset({"tts-a", "tts-b"}))

    def test_provider_supports_modality_treats_missing_or_empty_as_all_modalities(self):
        self.assertTrue(provider_supports_modality({}, "image"))
        self.assertTrue(provider_supports_modality({"modalities": []}, "image"))
        self.assertTrue(provider_supports_modality({"modalities": None}, "image"))
        self.assertTrue(provider_supports_modality({"modalities": []}, "audio"))
        self.assertTrue(provider_supports_modality({"modalities": ["text"]}, "text"))
        self.assertFalse(provider_supports_modality({"modalities": ["text"]}, "image"))
        self.assertTrue(provider_supports_modality({"modalities": ["text", "image"]}, "image"))
        self.assertTrue(provider_supports_modality({"modalities": ["text", "tool_use"]}, "tools"))
        self.assertFalse(provider_supports_modality({"modalities": ["text", "audio"]}, "image"))
        # Works on provider object too.
        self.assertTrue(provider_supports_modality(_fake_provider("p", modalities=[]), "image"))
        self.assertFalse(provider_supports_modality(_fake_provider("p", modalities=["text"]), "image"))


class ZombieCacheEvictionAndManagementTests(ModelFixture, unittest.TestCase):
    def _local(self, pid: str, *, caps=("text", "tools", "image")):
        async def _generate(_env):
            return None

        return LocalProvider(
            ProviderBinding("model.text", pid, "4.29.4", f"hash-{pid}"),
            capabilities=caps,
            maximum_output_tokens=4096,
            supports_model_override=True,
            model=f"model-{pid}",
            reserve=lambda _env: None,
            generate=_generate,
        )

    def test_deleted_provider_evicted_immediately_and_new_provider_hot_registered(self):
        live = {"primary", "fallback"}
        extra_c = self._local("provider-c")
        router = ModelRouter(
            self.configuration,
            self.profiles,
            self.providers,
            provider_lookup=lambda pid: extra_c if pid == "provider-c" else None,
            live_provider_ids=lambda: set(live),
        )

        # Initially both cached.
        self.assertIsNotNone(router.provider_for("primary"))
        self.assertIsNotNone(router.provider_for("fallback"))

        # Delete "fallback" in AstrBot without restarting plugin -> zombie evicted immediately!
        live.remove("fallback")
        self.assertIsNone(router.provider_for("fallback"))
        self.assertNotIn("fallback", router.providers)
        self.assertFalse(router._resolves("fallback", self.profiles[0]))

        # Add "provider-c" in AstrBot without restarting plugin -> hot-registered!
        live.add("provider-c")
        synced = router.live_providers()
        self.assertIn("provider-c", synced)
        self.assertNotIn("fallback", synced)
        self.assertIs(router.provider_for("provider-c"), extra_c)

    def test_management_status_flags_stale_slots_and_hides_deleted_providers(self):
        live = {"primary", "fallback"}
        extra_c = self._local("provider-c")
        router = ModelRouter(
            self.configuration,
            self.profiles,
            self.providers,
            provider_lookup=lambda pid: extra_c if pid == "provider-c" else None,
            live_provider_ids=lambda: set(live),
        )
        # Save explicit ROLE slot pointing to primary + fallback before fallback is deleted.
        role_target = ConfigTarget(self.context.scope.installation_id, ConfigLayer.ROLE,
                                   self.context.role_binding.role, bot_id=self.context.scope.bot_id)
        self.patch_model(target=role_target, provider="primary", fallback="fallback")

        # Now delete "fallback" and add "provider-c" live in AstrBot!
        live.remove("fallback")
        live.add("provider-c")

        app = NS(
            runtime=self.runtime,
            configuration=self.configuration,
            router=router,
            state="running",
            now=self.clock.now,
            tasks=self.tasks,
            life_runtime=NS(for_context=lambda _ctx: None),
        )
        mgmt = ModelManagement(app, self.context)
        mgmt.access = NS(authorize=lambda _op: None)
        status = mgmt.status(self.core, layer="role").unwrap()

        provider_ids = [item["id"] for item in status["providers"]]
        self.assertIn("primary", provider_ids)
        self.assertIn("provider-c", provider_ids)
        self.assertNotIn("fallback", provider_ids)

        task = next(item for item in status["tasks"] if item["kind"] == "fixture.read")
        # User's saved provider "primary" is untouched and healthy.
        self.assertEqual(task["fields"]["provider"]["value"], "primary")
        self.assertNotIn("stale", task["fields"]["provider"])
        # Deleted fallback is preserved (not silently altered!) and clearly flagged stale!
        self.assertEqual(task["fields"]["fallback"]["value"], "fallback")
        self.assertTrue(task["fields"]["fallback"]["stale"])
        self.assertEqual(task["fields"]["fallback"]["stale_reason"], STALE_PROVIDER_REASON)

        # Trying to save a deleted fallback fails loudly with model_provider_unavailable.
        save_res = mgmt.configure(
            self.core,
            {
                "kind": "fixture.read",
                "layer": "role",
                "operation_key": "try-stale-fallback",
                "edit_token": task["edit_token"],
                "changes": {"fallback": "fallback"},
                "reset": [],
            },
        )
        self.assertIsNotNone(save_res.failure)
        self.assertEqual(save_res.failure.code, "model_provider_unavailable")


class StartupZeroSpamAndImageReviewProvidersTests(unittest.IsolatedAsyncioTestCase):
    def test_native_discovery_does_not_call_get_provider_by_id_when_catalog_empty(self):
        forbidden = Mock(side_effect=AssertionError("must not trigger Core WARN during startup"))
        platform = NS(
            meta=lambda: NS(name="qq_official", id="qq-1"),
            get_client=lambda: NS(is_shutting_down=False, is_closed=lambda: False),
        )
        ctx = NS(
            get_platform_inst=lambda _pid: platform,
            get_all_providers=lambda: [],
            get_provider_by_id=forbidden,
            get_using_provider=lambda: None,
        )
        discovery = NativeProbeService(
            ctx,
            NS(is_text_provider=lambda _p: False, provider_types=(object,)),
            lambda: datetime(2026, 12, 1, tzinfo=timezone.utc),
        )
        settings = NS(
            platform_id="qq-1",
            account_id="qq-1",
            participant_id="u1",
            provider_id="deleted-or-not-loaded",
            streaming=False,
            enabled=True,
        )
        report = discovery.discover(settings)
        self.assertIsNone(report["resolved_provider_id"])
        self.assertFalse(report["provider_supported"])
        forbidden.assert_not_called()

    def test_astrbot_text_provider_current_checks_live_inventory_without_core_warn(self):
        forbidden = Mock(side_effect=AssertionError("must not call get_provider_by_id when missing from live list"))
        ctx = NS(get_all_providers=lambda: [_fake_provider("other-b")], get_provider_by_id=forbidden)
        inst = AstrBotTextProvider.__new__(AstrBotTextProvider)
        inst.context = ctx
        inst.provider_id = "deleted-a"
        with self.assertRaises(TaskError) as err:
            inst._current()
        self.assertEqual(err.exception.code, "host_provider_changed")
        forbidden.assert_not_called()

    async def test_image_review_providers_uses_live_providers(self):
        prov_a = NS(capabilities=("text", "image"))
        prov_c = NS(capabilities=("text", "image"))
        prov_text_only = NS(capabilities=("text",))
        router = NS(
            providers={"stale-a": prov_a},
            live_providers=lambda: {"live-c": prov_c, "text-only": prov_text_only},
        )
        session = NS(application=NS(router=router))
        api = ModelWebAPI.__new__(ModelWebAPI)

        async def run_auth(fn):
            return fn(session)

        api._run_authorized_read = run_auth
        response = await api.image_review_providers()
        self.assertEqual(response["status"], "ok")
        self.assertEqual(response["data"]["providers"], [{"id": "live-c", "name": "live-c"}])

    def test_resolve_live_tts_provider_matches_failover_chain_without_comma_get_provider_by_id(self):
        from astrbot_host.live_provider_catalog import resolve_live_tts_provider

        p1 = _fake_provider("tts_primary", model="drama-3")
        p2 = _fake_provider("tts_backup_a", model="drama-3")
        p3 = _fake_provider("tts_backup_b", model="drama-3")
        forbidden = Mock(side_effect=AssertionError("must not call get_provider_by_id on failover chain"))

        ctx = NS(get_all_tts_providers=lambda: [p3, p2, p1], get_provider_by_id=forbidden)
        matched, pid = resolve_live_tts_provider(ctx, ("tts_primary", "tts_backup_a", "tts_backup_b"))
        self.assertIs(matched, p1)
        self.assertEqual(pid, "tts_primary")
        forbidden.assert_not_called()

        # Also handles unsplit comma-joined strings defensively without touching get_provider_by_id.
        ctx_fallback = NS(get_all_tts_providers=lambda: [p3, p2], get_provider_by_id=forbidden)
        matched2, pid2 = resolve_live_tts_provider(ctx_fallback, ("tts_primary,tts_backup_a,tts_backup_b",))
        self.assertIs(matched2, p2)
        self.assertEqual(pid2, "tts_backup_a")
        forbidden.assert_not_called()

        # Missing chain returns (None, "") silently with zero get_provider_by_id calls.
        ctx_miss = NS(get_all_tts_providers=lambda: [p3], get_provider_by_id=forbidden)
        self.assertEqual(resolve_live_tts_provider(ctx_miss, ("Missing1", "Missing2")), (None, ""))
        forbidden.assert_not_called()


if __name__ == "__main__":
    unittest.main()
