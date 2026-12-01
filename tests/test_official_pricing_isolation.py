"""Unit tests for official host registry, foreign relay isolation, DeepSeek pricing, and vendor badges."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace

from astrbot_host.pricing_inventory import build_pricing_payload, build_provider_metadata_map
from astrbot_host.pricing_sources import PricingCatalogService, _HttpStatusError
from companion_v2.model_gateway.pricing import (
    PricingSettingsStore,
    default_pricing_settings,
    resolve_effective_pricing,
    validate_pricing_rule,
)
from companion_v2.model_gateway.pricing_catalog import (
    OFFICIAL_HOST_VENDORS,
    CatalogPrice,
    PriceCatalogStore,
    builtin_catalog_price,
    deepseek_official_pricing_preset,
    deepseek_official_schedule_template,
    find_candidates,
    is_official_direct_api_base,
    match_builtin_tariff,
    official_vendor_for_api_base,
    select_auto_candidate,
)
from companion_v2.model_gateway.pricing_schedule import normalize_schedule


def _sample_deepseek_catalog() -> dict:
    return {
        "version": 2,
        "updated_at": "2026-12-01T00:00:00+00:00",
        "sources": {},
        "prices": {
            "newapi:syuan_relay:deepseek-flash": CatalogPrice(
                price_key="newapi:syuan_relay:deepseek-flash",
                source_id="newapi:syuan_relay",
                source_label="星渊",
                model_id="deepseek-flash",
                vendor="星渊",
                display_name="deepseek-flash",
                rule={"mode": "per_token", "currency": "CNY", "input": 75.0, "output": 75.0},
            ).to_dict(),
            "modelsdev:302ai/deepseek-flash": CatalogPrice(
                price_key="modelsdev:302ai/deepseek-flash",
                source_id="modelsdev",
                source_label="models.dev",
                model_id="deepseek-flash",
                vendor="302.AI",
                display_name="DeepSeek Flash",
                rule={"mode": "per_token", "currency": "USD", "input": 0.15, "input_cached": 0.003, "output": 0.60},
            ).to_dict(),
            "modelsdev:dothoosh/deepseek-flash": CatalogPrice(
                price_key="modelsdev:dothoosh/deepseek-flash",
                source_id="modelsdev",
                source_label="models.dev",
                model_id="deepseek-flash",
                vendor="DotHoosh",
                display_name="DeepSeek Flash",
                rule={"mode": "per_token", "currency": "USD", "input": 0.385, "input_cached": 0.0077, "output": 1.54},
            ).to_dict(),
            "litellm:deepseek-flash": CatalogPrice(
                price_key="litellm:deepseek-flash",
                source_id="litellm",
                source_label="LiteLLM",
                model_id="deepseek-flash",
                vendor="deepseek",
                display_name="deepseek-flash",
                rule={"mode": "per_token", "currency": "USD", "input": 0.30, "input_cached": 0.006, "output": 1.20},
            ).to_dict(),
        },
    }


class OfficialHostRegistryAndIsolationTests(unittest.TestCase):
    def test_unified_official_host_registry_covers_direct_vendors(self):
        expected = {
            "https://api.deepseek.com/v1": "deepseek",
            "https://api.openai.com/v1": "openai",
            "https://generativelanguage.googleapis.com/v1beta": "google",
            "https://api.anthropic.com/v1": "anthropic",
            "https://dashscope.aliyuncs.com/compatible-mode/v1": "qwen",
            "https://open.bigmodel.cn/api/paas/v4": "zhipu",
            "https://api.moonshot.cn/v1": "moonshot",
            "https://api.x.ai/v1": "xai",
            "https://api.minimaxi.com/v1": "minimax",
            "https://api.siliconflow.cn/v1": "siliconflow",
            "https://ai.gitee.com/v1": "gitee",
        }
        for url, vendor in expected.items():
            self.assertEqual(official_vendor_for_api_base(url), vendor, url)
            self.assertTrue(is_official_direct_api_base(url), url)
        self.assertGreaterEqual(len(OFFICIAL_HOST_VENDORS), 11)
        self.assertEqual(official_vendor_for_api_base("https://relay.example.com/v1"), "")
        self.assertFalse(is_official_direct_api_base("https://relay.example.com/v1"))
        self.assertEqual(official_vendor_for_api_base("ftp://api.deepseek.com/v1"), "")

    def test_foreign_newapi_relay_is_strictly_isolated_and_official_vendor_wins(self):
        catalog = _sample_deepseek_catalog()
        cands = find_candidates(
            "deepseek-flash",
            catalog=catalog,
            provider_id="deepseek/deepseek-flash",
            official_vendor="deepseek",
        )
        # Foreign relay ("星渊") must NEVER appear in candidates or auto-selection.
        self.assertTrue(all(c.source_id != "newapi:syuan_relay" for c in cands))
        # Official LiteLLM vendor="deepseek" ranks #1 ahead of builtin official & 3rd-party models.dev resellers.
        self.assertEqual(cands[0].price_key, "litellm:deepseek-flash")
        self.assertTrue(cands[0].official_match)
        self.assertEqual(cands[1].price_key, "builtin:deepseek-flash")
        self.assertEqual(cands[1].source_label, "内置官方参考 · DeepSeek")
        self.assertTrue(cands[1].official_match)
        self.assertFalse(cands[2].official_match)

        auto = select_auto_candidate(cands)
        self.assertIsNotNone(auto)
        self.assertEqual(auto.price_key, "litellm:deepseek-flash")
        self.assertEqual(auto.rule["input"], 0.30)
        self.assertEqual(auto.rule["input_cached"], 0.006)
        self.assertEqual(auto.rule["output"], 1.20)

    def test_own_gateway_retains_priority_zero_for_its_own_provider(self):
        catalog = _sample_deepseek_catalog()
        cands = find_candidates(
            "deepseek-flash",
            catalog=catalog,
            provider_id="syuan_relay",
            own_source_ids=frozenset({"newapi:syuan_relay"}),
        )
        self.assertEqual(cands[0].price_key, "newapi:syuan_relay:deepseek-flash")
        self.assertTrue(cands[0].is_own_gateway)
        auto = select_auto_candidate(cands)
        self.assertEqual(auto.price_key, "newapi:syuan_relay:deepseek-flash")

    def test_official_builtin_preset_beats_third_party_resellers_when_online_official_missing(self):
        catalog = _sample_deepseek_catalog()
        catalog["prices"].pop("litellm:deepseek-flash")
        settings = default_pricing_settings()

        eff = resolve_effective_pricing(
            "deepseek/deepseek-flash",
            "deepseek-flash",
            settings,
            catalog=catalog,
            official_vendor="deepseek",
        )
        self.assertIsNotNone(eff)
        self.assertEqual(eff.source, "builtin_preset")
        self.assertEqual(eff.price_key, "builtin:deepseek-flash")
        self.assertEqual(eff.rule["input"], 0.30)
        self.assertEqual(eff.rule["input_cached"], 0.006)
        self.assertEqual(eff.rule["output"], 1.20)

        # When use_builtin_presets is disabled, builtin is excluded and 3rd-party catalog applies.
        settings["use_builtin_presets"] = False
        eff_no_builtin = resolve_effective_pricing(
            "deepseek/deepseek-flash",
            "deepseek-flash",
            settings,
            catalog=catalog,
            official_vendor="deepseek",
        )
        self.assertIsNotNone(eff_no_builtin)
        self.assertEqual(eff_no_builtin.source, "catalog_auto")
        self.assertEqual(eff_no_builtin.source_id, "modelsdev")

    def test_deepseek_presets_and_builtin_selection_roundtrip(self):
        flash = match_builtin_tariff("deepseek/deepseek-flash")
        v4_pro = match_builtin_tariff("deepseek/deepseek-v4-pro")
        self.assertIsNotNone(flash)
        self.assertEqual(flash.preset_id, "deepseek-flash")
        self.assertEqual(flash.to_rule()["input"], 0.30)
        self.assertEqual(flash.to_rule()["input_cached"], 0.006)
        self.assertEqual(flash.to_rule()["output"], 1.20)
        self.assertIsNotNone(v4_pro)
        self.assertEqual(v4_pro.preset_id, "deepseek-v4-pro")
        self.assertEqual(v4_pro.to_rule()["input"], 1.32)
        self.assertEqual(v4_pro.to_rule()["input_cached"], 0.044)
        self.assertEqual(v4_pro.to_rule()["output"], 3.96)

        with TemporaryDirectory() as tmp:
            store = PriceCatalogStore(Path(tmp))
            price = store.get_price("builtin:deepseek-flash")
            self.assertIsNotNone(price)
            self.assertEqual(price.source_id, "builtin")
            self.assertEqual(price.source_label, "内置官方参考 · DeepSeek")
            self.assertIsNotNone(builtin_catalog_price("builtin:deepseek-v4-pro"))

            settings = default_pricing_settings()
            settings["price_selections"] = {"deepseek/deepseek-flash": {"deepseek-flash": "builtin:deepseek-flash"}}
            eff = resolve_effective_pricing("deepseek/deepseek-flash", "deepseek-flash", settings, catalog={"prices": {}})
            self.assertIsNotNone(eff)
            self.assertEqual(eff.source, "catalog_selected")
            self.assertEqual(eff.price_key, "builtin:deepseek-flash")
            self.assertEqual(eff.rule["output"], 1.20)

    def test_deepseek_official_peak_offpeak_schedule_template_validates_and_prices_accurately(self):
        preset_cny = deepseek_official_pricing_preset("deepseek-flash", currency="CNY", schedule_mode="multiplier")
        sched_cny = normalize_schedule(preset_cny["schedule"], rule_validator=validate_pricing_rule)
        self.assertEqual(sched_cny["timezone"], "Asia/Shanghai")
        self.assertEqual(len(sched_cny["periods"]), 4)

        settings = default_pricing_settings()
        settings["pricing_rules"] = {"deepseek/deepseek-flash|deepseek-flash": preset_cny["base_rule"]}
        settings["pricing_schedules"] = {"deepseek/deepseek-flash|deepseek-flash": sched_cny}

        # Wednesday 10:30 Beijing time -> peak (CNY ¥2.00 / ¥0.04 / ¥8.00)
        peak = resolve_effective_pricing(
            "deepseek/deepseek-flash", "deepseek-flash", settings, timestamp="2026-12-02T10:30:00+08:00"
        )
        self.assertIsNone(peak.schedule_period_id)
        self.assertAlmostEqual(peak.rule["input"], 2.00)
        self.assertAlmostEqual(peak.rule["input_cached"], 0.04)
        self.assertAlmostEqual(peak.rule["output"], 8.00)

        # Wednesday 03:00, 12:30, 20:00 & Saturday 10:30 Beijing time -> off-peak 50% (CNY ¥1.00 / ¥0.02 / ¥4.00)
        for ts in (
            "2026-12-02T03:00:00+08:00",
            "2026-12-02T12:30:00+08:00",
            "2026-12-02T20:00:00+08:00",
            "2026-12-05T10:30:00+08:00",
        ):
            off = resolve_effective_pricing(
                "deepseek/deepseek-flash", "deepseek-flash", settings, timestamp=ts
            )
            self.assertIsNotNone(off.schedule_period_id, ts)
            self.assertAlmostEqual(off.rule["input"], 1.00, msg=ts)
            self.assertAlmostEqual(off.rule["input_cached"], 0.02, msg=ts)
            self.assertAlmostEqual(off.rule["output"], 4.00, msg=ts)

        # Override mode for deepseek-v4-pro USD also validates cleanly with zero overlaps
        sched_ovr = normalize_schedule(
            deepseek_official_schedule_template(model="deepseek-v4-pro", currency="USD", mode="override"),
            rule_validator=validate_pricing_rule,
        )
        self.assertEqual(sched_ovr["periods"][0]["mode"], "override")
        self.assertAlmostEqual(sched_ovr["periods"][0]["override"]["input"], 0.66)
        self.assertAlmostEqual(sched_ovr["periods"][0]["override"]["output"], 1.98)

    def test_inventory_exposes_official_vendor_and_isolates_foreign_relay(self):
        cfg = {
            "provider_sources": [
                {"id": "deepseek", "name": "DeepSeek 官方", "api_base": "https://api.deepseek.com/v1"},
                {"id": "syuan", "name": "星渊", "api_base": "https://api.syuan.org/v1"},
            ],
            "provider": [
                {
                    "id": "deepseek/deepseek-flash",
                    "provider_source_id": "deepseek",
                    "provider_type": "chat_completion",
                    "model_config": {"model": "deepseek-flash"},
                },
            ],
        }
        controller = SimpleNamespace(
            context=SimpleNamespace(get_config=lambda: cfg, provider_manager=None),
            now=lambda: datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc),
        )
        session = SimpleNamespace(application=SimpleNamespace(router=SimpleNamespace(providers={})))
        settings = default_pricing_settings()
        catalog = _sample_deepseek_catalog()

        meta = build_provider_metadata_map(controller, session, settings)
        self.assertEqual(meta["deepseek/deepseek-flash"]["official_vendor"], "deepseek")

        inv = build_pricing_payload(
            controller=controller,
            session=session,
            runtime=None,
            settings=settings,
            catalog=catalog,
        )
        prov = next(p for p in inv["providers"] if p["id"] == "deepseek/deepseek-flash")
        self.assertTrue(prov["is_official_host"])
        self.assertEqual(prov["official_vendor"], "deepseek")
        self.assertEqual(prov["effective_price_key"], "litellm:deepseek-flash")
        cands = inv["candidates"]["deepseek/deepseek-flash"]["deepseek-flash"]
        self.assertTrue(all(c["source_id"] != "newapi:syuan_relay" for c in cands))
        self.assertTrue(cands[0]["official_match"])
        self.assertEqual(cands[0]["vendor"], "deepseek")

    def test_pricing_workbench_js_renders_vendor_and_official_badge(self):
        js_path = Path(__file__).resolve().parents[1] / "pages" / "陪伴小屋" / "pricing-workbench.js"
        source = js_path.read_text(encoding="utf-8")
        self.assertIn("c.vendor", source)
        self.assertIn("c.official_match", source)
        self.assertIn("官方源", source)


class OfficialHostProbeSkipAndLogLevelTests(unittest.IsolatedAsyncioTestCase):
    async def test_detect_newapi_skips_known_official_hosts_without_http(self):
        called = False

        def _forbid_session(_timeout):
            nonlocal called
            called = True
            raise AssertionError("HTTP session must not be opened for known official hosts")

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            svc = PricingCatalogService(
                PricingSettingsStore(root),
                PriceCatalogStore(root),
                session_factory=_forbid_session,
            )
            for url, expected_vendor in (
                ("https://api.deepseek.com/v1", "deepseek"),
                ("https://api.openai.com/v1", "openai"),
                ("https://generativelanguage.googleapis.com/v1beta", "google"),
                ("https://api.siliconflow.cn/v1", "siliconflow"),
                ("https://ai.gitee.com/v1", "gitee"),
            ):
                res = await svc.detect_newapi_source(
                    provider_id=f"{expected_vendor}/m",
                    api_base=url,
                )
                self.assertFalse(res["ok"])
                self.assertTrue(res["skipped"])
                self.assertTrue(res["official_host"])
                self.assertEqual(res["official_vendor"], expected_vendor)
            self.assertFalse(called)

    async def test_detect_newapi_probe_failure_logs_at_info_with_status_not_warning(self):
        class _DummySession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            svc = PricingCatalogService(
                PricingSettingsStore(root),
                PriceCatalogStore(root),
                session_factory=lambda _t: _DummySession(),
            )

            async def _raise_404(*args, **kwargs):
                raise _HttpStatusError(404)

            svc._fetch_json_with_retry = _raise_404  # type: ignore[method-assign]
            with self.assertLogs("astrbot_host.pricing_sources", level="INFO") as cm:
                res = await svc.detect_newapi_source(
                    provider_id="custom-relay/m",
                    api_base="https://custom.relay.example/v1",
                )
            self.assertFalse(res["ok"])
            self.assertTrue(any("status=404" in line and "INFO:" in line for line in cm.output))
            self.assertFalse(any("WARNING:" in line for line in cm.output))


if __name__ == "__main__":
    unittest.main()
