"""Dashboard contract for host-wide voice and received-poke defaults."""

import asyncio
from decimal import Decimal
import atexit
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

# AstrBot resolves its data root at import time; host API tests keep that root isolated.
_previous_astrbot_root = os.environ.get("ASTRBOT_ROOT")
_astrbot_test_root = TemporaryDirectory(prefix="companion-v2-host-options-")
os.environ["ASTRBOT_ROOT"] = _astrbot_test_root.name


def _cleanup_astrbot_test_root():
    _astrbot_test_root.cleanup()
    if _previous_astrbot_root is None:
        os.environ.pop("ASTRBOT_ROOT", None)
    else:
        os.environ["ASTRBOT_ROOT"] = _previous_astrbot_root


atexit.register(_cleanup_astrbot_test_root)

from astrbot_host.service_balance import configured_balance_port
from astrbot_host.host_options_api import HostOptionsWebAPI, PREFIX as HOST_OPTIONS_PREFIX
from companion_v2.conversation.forwards.models import ForwardIntakePolicy
from companion_v2.conversation.pokes import PokePolicy


class HostOptionsSchemaTests(unittest.TestCase):
    def test_runtime_and_editor_limits_match_the_schema(self):
        from astrbot_host.host_options_api import MODEL_RUNTIME_SPECS
        from astrbot_host.settings import HostControlError, HostSettings, read_async_subagent_research_settings
        from companion_v2.execution.background_research import BackgroundResearchConfig

        schema = json.loads((Path(__file__).resolve().parents[1] / "_conf_schema.json").read_text("utf-8"))
        ceiling = schema["runtime"]["items"]["budget_cost_microusd"]["max"]
        self.assertEqual(ceiling, 10**12)
        settings = HostSettings.parse({"runtime": {"budget_cost_microusd": ceiling}})
        self.assertEqual(settings.budget.installation.cost_microusd, ceiling)
        with self.assertRaises(HostControlError):
            HostSettings.parse({"runtime": {"budget_cost_microusd": ceiling + 1}})

        for name, maximum in (("layered_image_active_max_edge", 1024), ("async_subagent_max_concurrent", 8)):
            section, key, _, low, high, default = MODEL_RUNTIME_SPECS[name]
            field = schema[section]["items"][key]
            self.assertEqual((low, high, default), (field["min"], field["max"], field["default"]))
            self.assertEqual(high, maximum)
        config = {"runtime": {"async_subagent_max_concurrent": 8}}
        self.assertEqual(read_async_subagent_research_settings(config), (True, 8))
        self.assertEqual(BackgroundResearchConfig(max_concurrent_per_role=9).max_concurrent_per_role, 8)

    def test_migrated_host_defaults_have_one_dashboard_entry(self):
        root = Path(__file__).resolve().parents[1]
        schema = json.loads((root / "_conf_schema.json").read_text(encoding="utf-8"))
        voice = schema["voice_reply"]["items"]
        poke = schema["poke"]["items"]

        self.assertTrue(all(voice[name]["invisible"] for name in (
            "enabled", "singsing_enabled", "probability", "private_probability", "group_probability")))
        self.assertIs(voice["singsing_enabled"]["default"], False)
        self.assertTrue(schema["poke"]["invisible"])
        self.assertEqual(poke["replies"]["default"], list(PokePolicy.parse(None).replies))
        self.assertEqual(poke["back_times"]["default"], 1)
        self.assertFalse(poke["model_reply_enabled"]["default"])
        self.assertEqual(poke["model_reply_probability"]["default"], 0.3)
        self.assertTrue(schema["multi_host"]["items"]["group_delivery_mode"]["invisible"])
        self.assertTrue(schema["service_balance"]["invisible"])
        self.assertTrue(schema["service_balance"]["items"]["api_key"]["invisible"])
        runtime = schema["runtime"]["items"]
        self.assertTrue(all(runtime[name]["invisible"] for name in (
            "forward_max_forwards", "forward_max_nodes", "forward_max_depth", "forward_parse_nested")))
        self.assertEqual(runtime["forward_max_nodes"]["max"], 300)


class HostOptionsWebAPITests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.config = {"voice_reply": {"enabled": False}, "poke": {}, "runtime": {}}
        self.saved = []
        self.refreshed = 0
        self.multi_mode = False
        self.policy = ForwardIntakePolicy()

        def save(candidate):
            self.saved.append(candidate)
            self.config.clear()
            self.config.update(candidate)

        def refresh():
            self.refreshed += 1
            runtime = self.config.get("runtime", {})
            self.policy = ForwardIntakePolicy(
                max_forwards=runtime.get("forward_max_forwards", 4),
                max_nodes=runtime.get("forward_max_nodes", 32),
                max_depth=runtime.get("forward_max_depth", 4),
                parse_nested=runtime.get("forward_parse_nested", True),
            )
            self.controller.settings = (NS(common=NS(forward_intake=self.policy)) if self.multi_mode
                                        else NS(forward_intake=self.policy))

        self.controller = NS(
            config=self.config,
            runtime=NS(installation_id="host-options-installation"),
            _control_lock=asyncio.Lock(),
            _terminated=False,
            now=lambda: None,
            save_plugin_config=save,
            refresh_settings=refresh,
            settings_error=None,
            poke_policy=PokePolicy(),
            settings=NS(forward_intake=self.policy),
            session=NS(bridge=NS(forward_intake=self.policy)),
            last_session=None,
        )
        self.api = HostOptionsWebAPI(self.controller)

    async def call(self, name, body=None, *, username="administrator", query=None):
        payload = json.dumps(body or {}, ensure_ascii=False).encode("utf-8")
        request = NS(username=username, query=query or {}, body=AsyncMock(return_value=payload))
        with patch("astrbot_host.host_options_api.request", request), \
             patch("astrbot_host.host_options_api.require_management_operator", return_value=object()):
            return await getattr(self.api, name)()

    async def snapshot(self):
        response = await self.call("status")
        self.assertEqual(response["status"], "ok", response)
        return response["data"]

    async def test_astrbot_balance_binding_preserves_manual_secrets_and_hides_host_secrets(self):
        from tests.test_service_balance_provider import context
        from tests.test_service_balance_script import SCRIPT
        self.controller.context = context()
        self.config["service_balance"] = {"advanced_base_url":"https://manual.example.test",
            "advanced_api_key":"manual-secret", "advanced_proxy_url":"http://localhost:1081"}
        current = await self.snapshot()
        response = await self.call("balance", {"edit_token":current["edit_tokens"]["balance"],
            "changes":{"advanced_enabled":True, "advanced_from_astrbot":True,
                       "advanced_provider_id":"", "advanced_script":SCRIPT}})
        self.assertEqual(response["status"], "ok", response)
        settings = self.config["service_balance"]
        self.assertEqual(settings["advanced_api_key"], "manual-secret")
        self.assertEqual(settings["advanced_base_url"], "https://manual.example.test")
        for secret in ("host-key-a", "host-key-b", "host-proxy-secret", "manual-secret"):
            self.assertNotIn(secret, json.dumps(response))
            self.assertNotIn(secret, json.dumps(self.saved[-1]) if secret != "manual-secret" else "")
        self.assertEqual(response["data"]["service_balance"]["astrbot_default_provider_id"], "source-a")
        current = await self.snapshot()
        response = await self.call("balance", {"edit_token":current["edit_tokens"]["balance"],
            "changes":{"advanced_enabled":True, "advanced_from_astrbot":False}})
        self.assertEqual(response["status"], "ok", response)
        self.assertEqual(self.config["service_balance"]["advanced_api_key"], "manual-secret")

    async def test_astrbot_draft_query_uses_selected_provider_without_saving(self):
        from tests.test_service_balance_provider import context
        from tests.test_service_balance_script import SCRIPT
        from datetime import datetime, timezone
        from companion_v2.proactive.balance_events import BalanceObservation
        self.controller.context = context()
        seen = []
        async def fetch(port):
            seen.append((port.base_url, port.api_key, port.proxy_url))
            return BalanceObservation(Decimal("12.3"), None, datetime.now(timezone.utc))
        current = await self.snapshot()
        with patch("astrbot_host.service_balance_script.ScriptServiceBalancePort.fetch", fetch):
            response = await self.call("balance_test", {"edit_token":current["edit_tokens"]["balance"],
                "changes":{"advanced_enabled":True, "advanced_from_astrbot":True,
                           "advanced_provider_id":"source-b", "advanced_script":SCRIPT}})
        self.assertEqual(response["status"], "ok", response)
        self.assertEqual(response["data"]["amount"], "12.30")
        self.assertEqual(seen, [("https://b.example.test", "host-key-b", "")])
        self.assertEqual(self.saved, [])
        self.assertNotIn("host-key-b", json.dumps(response))

    async def test_astrbot_binding_rejects_unknown_source_and_mixed_manual_edits(self):
        from tests.test_service_balance_provider import context
        from tests.test_service_balance_script import SCRIPT
        self.controller.context = context()
        for fields in ({"advanced_provider_id":"removed"}, {"advanced_api_key":"manual-edit"},
                       {"advanced_base_url":"https://override.example.test"},
                       {"advanced_proxy_url":"http://localhost:1234"},
                       {"advanced_from_astrbot":"true"}):
            current = await self.snapshot()
            response = await self.call("balance", {"edit_token":current["edit_tokens"]["balance"],
                "changes":{"advanced_enabled":True, "advanced_from_astrbot":True,
                           "advanced_script":SCRIPT, **fields}})
            self.assertNotEqual(response["status"], "ok", response)
        self.assertEqual(self.saved, [])

    async def test_dashboard_identity_is_required_before_writing(self):
        response = await self.call("poke", {"edit_token": "x" * 64, "changes": {"enabled": True}},
                                   username="api_key:fixture")

        self.assertEqual(response["message"], "dashboard_identity_required")
        self.assertEqual(self.saved, [])

    async def test_edit_token_and_field_allowlist_protect_host_settings(self):
        current = await self.snapshot()
        stale = await self.call("voice", {"edit_token": "0" * 64, "changes": {"enabled": True}})
        unknown = await self.call("voice", {"edit_token": current["edit_tokens"]["voice"],
                                             "changes": {"provider_id": "unexpected"}})

        self.assertEqual(stale["message"], "host_options_conflict")
        self.assertEqual(unknown["message"], "host_options_request_invalid")
        self.assertEqual(self.saved, [])

    async def test_voice_defaults_save_to_plugin_config_and_report_restart(self):
        current = await self.snapshot()
        self.assertIs(current["voice_reply"]["singsing_enabled"], False)
        response = await self.call("voice", {
            "edit_token": current["edit_tokens"]["voice"],
            "changes": {"enabled": True, "singsing_enabled": True, "private_probability": 0.35},
        })

        self.assertEqual(response["status"], "ok", response)
        self.assertEqual(response["data"]["apply_mode"], "restart_host")
        self.assertTrue(self.config["voice_reply"]["enabled"])
        self.assertIs(self.config["voice_reply"]["singsing_enabled"], True)
        self.assertEqual(self.config["voice_reply"]["private_probability"], 0.35)
        self.assertEqual(len(self.saved), 1)
        self.assertEqual(self.refreshed, 1)

    async def test_poke_repair_only_applies_to_stored_fields(self):
        self.config["poke"] = {"back_times": 3, "replies": [], "obsolete": 1}
        current = await self.snapshot()
        self.assertEqual(current["poke"]["replies"], list(PokePolicy().replies))
        self.assertEqual(self.config["poke"]["replies"], [])
        token = current["edit_tokens"]["poke"]
        invalid = await self.call("poke", {"edit_token": token, "changes": {"replies": []}})
        self.assertEqual(invalid["data"]["code"], "host_options_invalid")
        self.assertFalse(self.saved)
        saved = await self.call("poke", {"edit_token": token, "changes": {"enabled": True}})
        self.assertEqual(saved["status"], "ok", saved)
        self.assertEqual(self.config["poke"], {"back_times": 3, "enabled": True})

    async def test_received_poke_policy_is_updated_immediately(self):
        current = await self.snapshot()
        response = await self.call("poke", {
            "edit_token": current["edit_tokens"]["poke"],
            "changes": {"enabled": True, "trigger_probability": 0.4, "replies": ["我在"], "back_times": 3,
                        "model_reply_enabled": True, "model_reply_probability": 0.7},
        })

        self.assertEqual(response["status"], "ok", response)
        self.assertEqual(response["data"]["apply_mode"], "immediate")
        self.assertTrue(self.controller.poke_policy.enabled)
        self.assertEqual(self.controller.poke_policy.trigger_probability, 0.4)
        self.assertEqual(self.controller.poke_policy.back_times, 3)
        self.assertTrue(self.controller.poke_policy.model_reply_enabled)
        self.assertEqual(self.controller.poke_policy.model_reply_probability, 0.7)
        self.assertEqual(self.controller.poke_policy.replies, ("我在",))
        self.assertEqual(self.refreshed, 0)

    async def test_balance_source_saves_secret_without_returning_it_and_updates_live_contact(self):
        from astrbot_host.service_balance import configured_balance_port

        from unittest.mock import Mock
        invalidations = Mock()
        self.controller.session = NS(application=NS(contact_schedule=NS(balance_events=NS(port=None)),
            keyword_materials=NS(invalidate=invalidations)))
        current = await self.snapshot()
        response = await self.call("balance", {
            "edit_token": current["edit_tokens"]["balance"],
            "changes": {"url": "https://newapi.example.com", "api_key": "fixture-secret-token"},
        })

        self.assertEqual(response["status"], "ok", response)
        self.assertEqual(response["data"]["apply_mode"], "immediate")
        self.assertTrue(response["data"]["service_balance"]["has_api_key"])
        self.assertNotIn("fixture-secret-token", json.dumps(response, ensure_ascii=False))
        self.assertEqual(self.config["service_balance"]["api_key"], "fixture-secret-token")
        application = self.controller.session.application
        self.assertEqual(application.contact_schedule.balance_events.port.provider, "newapi")
        self.assertIs(application.balance_port, application.contact_schedule.balance_events.port)
        invalidations.assert_called_once_with("service.balance")
        self.assertEqual(configured_balance_port(self.config).url, "https://newapi.example.com/api/user/self")

        current = response["data"]
        preserved = await self.call("balance", {
            "edit_token": current["edit_tokens"]["balance"],
            "changes": {"url": "https://newapi.example.com", "api_key": "",
                        "user_id": "2468", "value_divisor": "250000"},
        })
        self.assertEqual(preserved["status"], "ok", preserved)
        self.assertEqual(self.config["service_balance"]["api_key"], "fixture-secret-token")
        self.assertEqual(self.config["service_balance"]["user_id"], "2468")
        self.assertNotIn("fixture-secret-token", json.dumps(preserved))

        cleared = await self.call("balance", {
            "edit_token": preserved["data"]["edit_tokens"]["balance"],
            "changes": {"clear_configuration": True},
        })
        self.assertEqual(cleared["status"], "ok", cleared)
        self.assertNotIn("service_balance", self.config)
        self.assertIsNone(self.controller.session.application.contact_schedule.balance_events.port)
        self.assertIsNone(application.balance_port)
        self.assertEqual(invalidations.call_count, 3)
        self.assertTrue(all(call.args == ("service.balance",) for call in invalidations.call_args_list))

    async def test_balance_source_rejects_stale_tokens_and_non_https_urls(self):
        current = await self.snapshot()
        stale = await self.call("balance", {"edit_token": "0" * 64,
            "changes": {"url": "https://newapi.example.com", "api_key": "fixture-token"}})
        invalid = await self.call("balance", {"edit_token": current["edit_tokens"]["balance"],
            "changes": {"url": "http://newapi.example.com", "api_key": "fixture-token"}})

        self.assertEqual(stale["message"], "host_options_conflict")
        self.assertEqual(invalid["message"], "host_options_invalid")
        self.assertEqual(self.saved, [])

    def test_balance_status_and_save_share_a_single_host_options_route(self):
        routes = self.api.routes()
        balance_methods = {method for path, _handler, methods, _description in routes
                           if path == HOST_OPTIONS_PREFIX + "/balance" for method in methods}
        test_methods = {method for path, _handler, methods, _description in routes
                        if path == HOST_OPTIONS_PREFIX + "/balance/test" for method in methods}
        self.assertEqual(balance_methods, {"GET", "POST"})
        self.assertEqual(test_methods, {"POST"})

    async def test_balance_test_checks_an_unsaved_source_without_persisting_or_echoing_its_token(self):
        from datetime import datetime, timezone
        from decimal import Decimal

        current = await self.snapshot()
        port = NS(provider="newapi", provider_label="NewAPI", currency_label="额度",
            fetch=AsyncMock(return_value=NS(balance=Decimal("12.5"),
                observed_at=datetime(2026, 10, 5, tzinfo=timezone.utc))))

        def select_port(config, *, context=None):
            return port if config.get("service_balance", {}).get("url") == "https://newapi.example.com" else None

        with patch.dict("os.environ", {}, clear=True), \
             patch("astrbot_host.host_options_api.configured_balance_port", side_effect=select_port):
            response = await self.call("balance_test", {
                "edit_token": current["edit_tokens"]["balance"],
                "changes": {"url": "https://newapi.example.com", "api_key": "fixture-secret-token",
                            "user_id": "1234", "value_divisor": "1000000"},
            })

        self.assertEqual(response["status"], "ok", response)
        self.assertEqual(response["data"]["amount"], "12.50")
        self.assertEqual(response["data"]["currency_label"], "额度")
        self.assertTrue(response["data"]["available"])
        self.assertNotIn("fixture-secret-token", json.dumps(response, ensure_ascii=False))
        self.assertEqual(self.saved, [])
        self.assertNotIn("service_balance", self.config)
        port.fetch.assert_awaited_once_with()

    async def test_advanced_mode_is_exclusive_retains_legacy_and_redacts_credentials(self):
        from tests.test_service_balance_script import SCRIPT
        self.config["service_balance"] = {"url": "https://old.example.test", "api_key": "old-secret",
                                          "user_id": "123", "value_divisor": "500000"}
        current = await self.snapshot()
        enabled = await self.call("balance", {"edit_token": current["edit_tokens"]["balance"], "changes": {
            "advanced_enabled": True, "advanced_base_url": "https://new.example.test",
            "advanced_api_key": "advanced-secret", "advanced_script": SCRIPT,
            "advanced_access_token": "access-secret", "advanced_user_id": "456",
            "advanced_proxy_url": "socks5://name:proxy-secret@localhost:1234",
            "url": "http://ignored.invalid", "api_key": "ignored-secret"}})
        self.assertEqual(enabled["status"], "ok", enabled)
        self.assertEqual(enabled["data"]["service_balance"]["provider"], "script")
        self.assertTrue(enabled["data"]["service_balance"]["has_advanced_api_key"])
        self.assertTrue(enabled["data"]["service_balance"]["has_advanced_proxy_url"])
        for secret in ("old-secret", "advanced-secret", "access-secret", "proxy-secret", "ignored-secret"):
            self.assertNotIn(secret, json.dumps(enabled))
        self.assertEqual(self.config["service_balance"]["url"], "https://old.example.test")
        self.assertEqual(self.config["service_balance"]["api_key"], "old-secret")
        disabled = await self.call("balance", {"edit_token": enabled["data"]["edit_tokens"]["balance"],
            "changes": {"advanced_enabled": False, "advanced_script": "ignored invalid script"}})
        self.assertEqual(disabled["status"], "ok", disabled)
        self.assertEqual(configured_balance_port(self.config).provider, "newapi")
        self.assertEqual(self.config["service_balance"]["advanced_script"], SCRIPT)
        reenabled = await self.call("balance", {"edit_token": disabled["data"]["edit_tokens"]["balance"],
            "changes": {"advanced_enabled": True}})
        self.assertEqual(reenabled["status"], "ok", reenabled)
        self.assertEqual(configured_balance_port(self.config).provider, "script")
        self.assertEqual(self.config["service_balance"]["advanced_api_key"], "advanced-secret")
        self.assertEqual(self.config["service_balance"]["advanced_access_token"], "access-secret")
        self.assertEqual(self.config["service_balance"]["advanced_user_id"], "456")

    async def test_advanced_draft_test_uses_shared_validation_without_saving(self):
        from tests.test_service_balance_script import SCRIPT
        from astrbot_host.service_balance_script import ScriptServiceBalancePort
        from companion_v2.proactive.balance_events import BalanceObservation
        from datetime import datetime, timezone
        current = await self.snapshot()
        observation = BalanceObservation(Decimal("12.3"), Decimal("16.8"), datetime.now(timezone.utc),
                                         unit="CNY", used=Decimal("4.5"), plan_name="Synthetic plan")
        with patch.object(ScriptServiceBalancePort, "fetch", AsyncMock(return_value=observation)):
            tested = await self.call("balance_test", {"edit_token": current["edit_tokens"]["balance"],
                "changes": {"advanced_enabled": True, "advanced_script": SCRIPT,
                            "advanced_base_url": "https://new.example.test", "advanced_api_key": "draft-secret"}})
        self.assertEqual(tested["status"], "ok", tested)
        self.assertEqual(tested["data"]["currency_label"], "CNY")
        self.assertEqual(tested["data"]["amount"], "12.30")
        self.assertEqual(tested["data"]["plan_name"], "Synthetic plan")
        self.assertNotIn("draft-secret", json.dumps(tested))
        self.assertNotIn("service_balance", self.config)
        self.assertEqual(self.saved, [])

    async def test_advanced_long_script_clear_secrets_and_conflict(self):
        from tests.test_service_balance_script import SCRIPT
        current = await self.snapshot()
        saved = await self.call("balance", {"edit_token": current["edit_tokens"]["balance"], "changes": {
            "advanced_enabled": True, "advanced_script": SCRIPT + " " * 9000,
            "advanced_api_key": "advanced-secret", "advanced_proxy_url": "http://localhost:1234"}})
        self.assertEqual(saved["status"], "ok", saved)
        stale = await self.call("balance_test", {"edit_token": current["edit_tokens"]["balance"],
            "changes": {"use_current": True}})
        self.assertEqual(stale["message"], "host_options_conflict")
        cleared = await self.call("balance", {"edit_token": saved["data"]["edit_tokens"]["balance"],
            "changes": {"advanced_enabled": True, "clear_advanced_api_key": True,
                        "clear_advanced_proxy_url": True}})
        self.assertEqual(cleared["status"], "ok", cleared)
        self.assertFalse(cleared["data"]["service_balance"]["has_advanced_api_key"])
        self.assertFalse(cleared["data"]["service_balance"]["has_advanced_proxy_url"])
        self.assertNotEqual(saved["data"]["edit_tokens"]["balance"], cleared["data"]["edit_tokens"]["balance"])

    async def test_advanced_invalid_account_has_no_amount_and_does_not_fall_back(self):
        from tests.test_service_balance_script import SCRIPT
        from astrbot_host.service_balance_script import BalanceQueryError, ScriptServiceBalancePort
        current = await self.snapshot()
        changes = {"advanced_enabled": True, "advanced_script": SCRIPT}
        with patch.object(ScriptServiceBalancePort, "fetch", AsyncMock(side_effect=
                BalanceQueryError("account_invalid", "Synthetic account expired"))):
            tested = await self.call("balance_test", {"edit_token": current["edit_tokens"]["balance"], "changes": changes})
        self.assertEqual(tested["status"], "ok", tested)
        self.assertFalse(tested["data"]["available"])
        self.assertIsNone(tested["data"]["amount"])
        self.assertEqual(tested["data"]["state"], "account_invalid")
        invalid = await self.call("balance", {"edit_token": current["edit_tokens"]["balance"],
            "changes": {"advanced_enabled": True, "advanced_script": ""}})
        self.assertNotEqual(invalid["status"], "ok")
        self.assertNotIn("service_balance", self.config)

    async def test_dashboard_balance_status_prefers_saved_source_and_never_echoes_environment_secrets(self):
        self.config["service_balance"] = {"url": "https://dashboard.example.com", "api_key": "saved-secret",
                                           "user_id": "1234", "value_divisor": "1000000"}
        with patch.dict("os.environ", {
            "COMPANION_V2_BALANCE_PROVIDER": "newapi",
            "COMPANION_V2_BALANCE_URL": "https://environment.example.com",
            "COMPANION_V2_BALANCE_API_KEY": "environment-secret",
        }, clear=True):
            current = await self.snapshot()

        self.assertEqual(current["service_balance"]["source"], "plugin")
        self.assertEqual(current["service_balance"]["url"], "https://dashboard.example.com")
        self.assertEqual(current["service_balance"]["user_id"], "1234")
        self.assertEqual(current["service_balance"]["value_divisor"], "1000000")
        self.assertNotIn("saved-secret", json.dumps(current))
        self.assertNotIn("environment-secret", json.dumps(current))

        self.config.pop("service_balance")
        with patch.dict("os.environ", {
            "COMPANION_V2_BALANCE_PROVIDER": "newapi",
            "COMPANION_V2_BALANCE_URL": "https://environment.example.com",
            "COMPANION_V2_BALANCE_API_KEY": "environment-secret",
        }, clear=True):
            environment = await self.snapshot()
        self.assertEqual(environment["service_balance"]["source"], "environment")
        self.assertEqual(environment["service_balance"]["url"], "")
        self.assertNotIn("environment-secret", json.dumps(environment))

    async def test_query_overrides_and_invalid_values_are_refused(self):
        current = await self.snapshot()
        query = await self.call("voice", {"edit_token": current["edit_tokens"]["voice"],
                                           "changes": {"probability": 0.5}}, query={"probability": "1"})
        invalid = await self.call("poke", {"edit_token": current["edit_tokens"]["poke"],
                                            "changes": {"trigger_probability": 1.5}})
        invalid_back_count = await self.call("poke", {"edit_token": current["edit_tokens"]["poke"],
                                                        "changes": {"back_times": 6}})

        self.assertEqual(query["message"], "host_options_request_invalid")
        self.assertEqual(invalid["message"], "host_options_invalid")
        self.assertEqual(invalid_back_count["message"], "host_options_invalid")
        self.assertEqual(self.saved, [])

    async def test_forward_intake_limits_persist_and_apply_to_the_live_bridge(self):
        self.config["model"] = {"provider_id": "fixture-provider"}
        self.config["multi_host"] = {
            "enabled": True,
            "installation_id": "main",
            "targets": [{"target_id": "friend-1", "platform_id": "aiocqhttp", "account_id": "10001",
                         "bot_id": "fixture-bot", "participant_id": "10002"}],
            "personas": [{"bot_id": "fixture-bot", "persona_id": "default", "role_id": "fixture-role"}],
        }
        self.multi_mode = True
        current = await self.snapshot()
        response = await self.call("forward_intake", {
            "edit_token": current["edit_tokens"]["forward_intake"],
            "changes": {"max_forwards": 2, "max_nodes": 8, "max_depth": 2},
        })

        self.assertEqual(response["status"], "ok", response)
        self.assertEqual(response["data"]["apply_mode"], "immediate_next_input")
        self.assertEqual(self.config["runtime"], {
            "forward_max_forwards": 2, "forward_max_nodes": 8, "forward_max_depth": 2,
        })
        self.assertEqual(response["data"]["forward_intake"], {
            "max_forwards": 2, "max_nodes": 8, "max_depth": 2, "parse_nested": True,
        })
        self.assertEqual(self.config["model"]["provider_id"], "fixture-provider")
        self.assertEqual(self.config["multi_host"]["targets"][0]["target_id"], "friend-1")
        self.assertEqual(self.controller.session.bridge.forward_intake, self.policy)
        self.assertEqual(self.refreshed, 1)

    async def test_nested_forward_switch_persists_and_updates_the_live_bridge(self):
        current = await self.snapshot()
        response = await self.call("forward_intake", {
            "edit_token": current["edit_tokens"]["forward_intake"],
            "changes": {"max_nodes": 300, "parse_nested": False},
        })

        self.assertEqual(response["status"], "ok", response)
        self.assertEqual(self.config["runtime"], {"forward_max_nodes": 300, "forward_parse_nested": False})
        self.assertEqual(response["data"]["forward_intake"]["max_nodes"], 300)
        self.assertFalse(self.controller.session.bridge.forward_intake.parse_nested)
        self.assertEqual(self.controller.session.bridge.forward_intake.max_nodes, 300)

    async def test_forward_intake_limits_apply_to_a_staging_bridge(self):
        self.config["runtime"] = {"foreground_slots": 3}
        current = await self.snapshot()
        response = await self.call("forward_intake", {
            "edit_token": current["edit_tokens"]["forward_intake"],
            "changes": {"max_forwards": 1, "max_nodes": 6, "max_depth": 3},
        })

        self.assertEqual(response["status"], "ok", response)
        self.assertEqual(self.config["runtime"], {
            "foreground_slots": 3, "forward_max_forwards": 1,
            "forward_max_nodes": 6, "forward_max_depth": 3,
        })
        self.assertEqual(self.controller.settings.forward_intake, self.policy)
        self.assertEqual(self.controller.session.bridge.forward_intake, self.policy)

    async def test_forward_intake_rejects_nonintegers_and_structural_overflow(self):
        current = await self.snapshot()
        for changes in ({"max_forwards": 5}, {"max_nodes": 301}, {"max_nodes": True},
                        {"max_depth": 0}, {"parse_nested": 1}):
            response = await self.call("forward_intake", {
                "edit_token": current["edit_tokens"]["forward_intake"], "changes": changes,
            })
            self.assertEqual(response["message"], "host_options_invalid", changes)
        self.assertEqual(self.saved, [])

    async def test_qq_pre_reply_reaction_picker_mode_read_save_and_validation(self):
        schema = json.loads((Path(__file__).resolve().parents[1] / "_conf_schema.json").read_text(encoding="utf-8"))
        picker_schema = schema["qq_pre_reply_reaction"]["items"]["picker_mode"]
        self.assertEqual(picker_schema["options"], ["auto_jev", "hybrid", "embedding", "static"])
        self.assertEqual(picker_schema["default"], "auto_jev")
        self.assertIn("表情", picker_schema["description"])

        current = await self.snapshot()
        self.assertEqual(current["qq_pre_reply_reaction"]["picker_mode"], "auto_jev")
        self.assertEqual(current["qq_pre_reply_reaction"]["supported_picker_modes"], picker_schema["options"])
        self.assertEqual(current["apply_modes"]["qq_pre_reply_reaction"], "immediate")

        saved_static = await self.call("qq_pre_reply_reaction", {
            "edit_token": current["edit_tokens"]["qq_pre_reply_reaction"],
            "changes": {"picker_mode": "static"},
        })
        self.assertEqual(saved_static["status"], "ok", saved_static)
        self.assertEqual(self.config["qq_pre_reply_reaction"]["picker_mode"], "static")
        self.assertEqual(saved_static["data"]["qq_pre_reply_reaction"]["picker_mode"], "static")

        # Legacy "fixed" alias normalizes cleanly to "static"
        saved_alias = await self.call("qq_pre_reply_reaction", {
            "edit_token": saved_static["data"]["edit_tokens"]["qq_pre_reply_reaction"],
            "changes": {"picker_mode": "fixed"},
        })
        self.assertEqual(saved_alias["status"], "ok", saved_alias)
        self.assertEqual(self.config["qq_pre_reply_reaction"]["picker_mode"], "static")

        # Stale token rejected
        stale = await self.call("qq_pre_reply_reaction", {
            "edit_token": current["edit_tokens"]["qq_pre_reply_reaction"],
            "changes": {"picker_mode": "auto_jev"},
        })
        self.assertEqual(stale["message"], "host_options_conflict")

        # Invalid picker_mode rejected
        bad = await self.call("qq_pre_reply_reaction", {
            "edit_token": saved_alias["data"]["edit_tokens"]["qq_pre_reply_reaction"],
            "changes": {"picker_mode": "invalid_mode"},
        })
        self.assertEqual(bad["message"], "host_options_invalid")

        # Dual-track semantics, channel_scope, turn_note_enabled, and Unicode emoji_id
        items = schema["qq_pre_reply_reaction"]["items"]
        self.assertEqual(items["semantics_mode"]["options"], ["auto", "emotional_keep", "processing_ack"])
        self.assertEqual(items["semantics_mode"]["default"], "auto")
        self.assertEqual(items["channel_scope"]["options"], ["group_only", "all"])
        self.assertEqual(items["channel_scope"]["default"], "group_only")
        self.assertIs(items["turn_note_enabled"]["default"], True)
        self.assertEqual(current["qq_pre_reply_reaction"]["semantics_mode"], "auto")
        self.assertEqual(current["qq_pre_reply_reaction"]["channel_scope"], "group_only")
        self.assertIs(current["qq_pre_reply_reaction"]["turn_note_enabled"], True)

        saved_plan_b = await self.call("qq_pre_reply_reaction", {
            "edit_token": saved_alias["data"]["edit_tokens"]["qq_pre_reply_reaction"],
            "changes": {
                "semantics_mode": "processing_ack",
                "channel_scope": "all",
                "turn_note_enabled": False,
                "emoji_id": 128064,
            },
        })
        self.assertEqual(saved_plan_b["status"], "ok", saved_plan_b)
        self.assertEqual(self.config["qq_pre_reply_reaction"]["semantics_mode"], "processing_ack")
        self.assertEqual(self.config["qq_pre_reply_reaction"]["channel_scope"], "all")
        self.assertIs(self.config["qq_pre_reply_reaction"]["turn_note_enabled"], False)
        self.assertEqual(self.config["qq_pre_reply_reaction"]["emoji_id"], 128064)

        for invalid_changes in (
            {"semantics_mode": "bad_track"},
            {"channel_scope": "private_only"},
            {"turn_note_enabled": "yes"},
            {"emoji_id": 0x110000},
        ):
            rejected = await self.call("qq_pre_reply_reaction", {
                "edit_token": saved_plan_b["data"]["edit_tokens"]["qq_pre_reply_reaction"],
                "changes": invalid_changes,
            })
            self.assertEqual(rejected["message"], "host_options_invalid", invalid_changes)

        latest = saved_plan_b
        for requested, normalized in (("hybrid", "hybrid"), ("embedding", "embedding"), ("laya_only", "auto_jev")):
            latest = await self.call("qq_pre_reply_reaction", {
                "edit_token": latest["data"]["edit_tokens"]["qq_pre_reply_reaction"],
                "changes": {"picker_mode": requested},
            })
            self.assertEqual(latest["status"], "ok", latest)
            self.assertEqual(latest["data"]["qq_pre_reply_reaction"]["picker_mode"], normalized)
            self.assertEqual(self.config["qq_pre_reply_reaction"]["picker_mode"], normalized)

    async def test_qq_emoji_react_read_save_and_validation(self):
        schema = json.loads((Path(__file__).resolve().parents[1] / "_conf_schema.json").read_text(encoding="utf-8-sig"))
        items = schema["qq_emoji_react"]["items"]
        self.assertEqual(items["max_per_turn"]["default"], 0)
        self.assertEqual(items["max_per_message"]["default"], 0)
        self.assertEqual(items["max_messages_per_turn"]["default"], 0)
        self.assertEqual(items["group_rate_limit_per_min"]["default"], 40)
        self.assertEqual(items["pacing_min_ms"]["default"], 220)
        self.assertEqual(items["pacing_max_ms"]["default"], 450)
        self.assertIs(items["allow_private"]["default"], False)

        current = await self.snapshot()
        self.assertEqual(
            current["qq_emoji_react"],
            {
                "max_per_turn": 0,
                "max_per_message": 0,
                "max_messages_per_turn": 0,
                "group_rate_limit_per_min": 40,
                "pacing_min_ms": 220,
                "pacing_max_ms": 450,
                "allow_private": False,
            },
        )
        self.assertEqual(current["apply_modes"]["qq_emoji_react"], "immediate")

        saved = await self.call("qq_emoji_react", {
            "edit_token": current["edit_tokens"]["qq_emoji_react"],
            "changes": {
                "max_per_turn": 0,
                "max_per_message": 20,
                "max_messages_per_turn": 12,
                "group_rate_limit_per_min": 0,
                "pacing_min_ms": 180,
                "pacing_max_ms": 380,
                "allow_private": True,
            },
        })
        self.assertEqual(saved["status"], "ok", saved)
        self.assertEqual(self.config["qq_emoji_react"]["max_per_message"], 20)
        self.assertEqual(self.config["qq_emoji_react"]["group_rate_limit_per_min"], 0)
        self.assertIs(self.config["qq_emoji_react"]["allow_private"], True)
        self.assertEqual(saved["data"]["qq_emoji_react"]["pacing_min_ms"], 180)
        self.assertEqual(saved["data"]["qq_emoji_react"]["pacing_max_ms"], 380)

        stale = await self.call("qq_emoji_react", {
            "edit_token": current["edit_tokens"]["qq_emoji_react"],
            "changes": {"group_rate_limit_per_min": 40},
        })
        self.assertEqual(stale["message"], "host_options_conflict")

        for invalid_changes in (
            {"max_per_turn": -1},
            {"max_per_turn": 201},
            {"max_per_message": 51},
            {"max_messages_per_turn": 21},
            {"group_rate_limit_per_min": 241},
            {"pacing_min_ms": 2001},
            {"pacing_max_ms": -5},
            {"pacing_min_ms": 600, "pacing_max_ms": 300},
            {"allow_private": "yes"},
            {"max_per_turn": True},
        ):
            rejected = await self.call("qq_emoji_react", {
                "edit_token": saved["data"]["edit_tokens"]["qq_emoji_react"],
                "changes": invalid_changes,
            })
            self.assertEqual(rejected["message"], "host_options_invalid", invalid_changes)

    async def test_reset_and_override_fields_across_all_seven_host_groups(self):
        from astrbot_host.host_options_api import RESETTABLE_HOST_GROUPS

        expected_groups = {
            "voice",
            "poke",
            "group_tool_budget",
            "qq_pre_reply_reaction",
            "qq_emoji_react",
            "laya_runtime",
            "model_runtime",
        }
        self.assertTrue(expected_groups.issubset(RESETTABLE_HOST_GROUPS))
        self.assertIn("group_banter_fast_path", RESETTABLE_HOST_GROUPS)
        self.assertIn("kv_history_compaction", RESETTABLE_HOST_GROUPS)

        current = await self.snapshot()
        for group in expected_groups:
            self.assertIn(group, current["override_fields"], group)
            self.assertIn(group, current["edit_tokens"], group)
            self.assertIn(group, current["apply_modes"], group)

        # 1) model_runtime round-trip + reset (incl. top-level trim_historical_reasoning + model/media/runtime)
        self.assertEqual(current["model_runtime"]["background_streaming_policy"], "inherit")
        mr_saved = await self.call("model_runtime", {
            "edit_token": current["edit_tokens"]["model_runtime"],
            "changes": {
                "background_streaming_policy": "on",
                "background_temperature_locked": True,
                "thinking_empty_reply_continuation_enabled": False,
                "trim_historical_reasoning": False,
                "layered_image_decay_enabled": False,
                "layered_image_active_max_edge": 1024,
                "pre_first_token_steering_enabled": False,
                "async_subagent_research_enabled": False,
                "async_subagent_max_concurrent": 5,
                "async_subagent_timeout_seconds": 240,
                "async_subagent_max_steps": 12,
            },
        })
        self.assertEqual(mr_saved["status"], "ok", mr_saved)
        self.assertEqual(self.config["model"]["background_streaming_policy"], "on")
        self.assertIs(self.config["trim_historical_reasoning"], False)
        self.assertEqual(self.config["media"]["layered_image_active_max_edge"], 1024)
        self.assertEqual(self.config["runtime"]["async_subagent_max_steps"], 12)
        self.assertIn("background_streaming_policy", mr_saved["data"]["override_fields"]["model_runtime"])
        self.assertIn("trim_historical_reasoning", mr_saved["data"]["override_fields"]["model_runtime"])

        mr_reset = await self.call("model_runtime", {
            "edit_token": mr_saved["data"]["edit_tokens"]["model_runtime"],
            "changes": {},
            "reset": ["background_streaming_policy", "trim_historical_reasoning", "layered_image_active_max_edge"],
        })
        self.assertEqual(mr_reset["status"], "ok", mr_reset)
        self.assertNotIn("background_streaming_policy", self.config.get("model", {}))
        self.assertNotIn("trim_historical_reasoning", self.config)
        self.assertEqual(mr_reset["data"]["model_runtime"]["background_streaming_policy"], "inherit")
        self.assertIs(mr_reset["data"]["model_runtime"]["trim_historical_reasoning"], True)
        self.assertEqual(mr_reset["data"]["model_runtime"]["layered_image_active_max_edge"], 640)

        # 2) poke extended fields + allow_reset=True
        poke_saved = await self.call("poke", {
            "edit_token": mr_reset["data"]["edit_tokens"]["poke"],
            "changes": {
                "super_poke_enabled": True,
                "super_poke_trigger_mode": "hybrid",
                "tool_max_times": 3,
                "tool_rate_limit_per_min": 20,
                "poke_pacing_min_ms": 300,
                "poke_pacing_max_ms": 600,
            },
        })
        self.assertEqual(poke_saved["status"], "ok", poke_saved)
        self.assertEqual(poke_saved["data"]["poke"]["super_poke_trigger_mode"], "hybrid")
        self.assertEqual(poke_saved["data"]["poke"]["tool_max_times"], 3)
        self.assertIn("super_poke_trigger_mode", poke_saved["data"]["override_fields"]["poke"])

        poke_reset = await self.call("poke", {
            "edit_token": poke_saved["data"]["edit_tokens"]["poke"],
            "changes": {},
            "reset": ["super_poke_trigger_mode", "tool_max_times"],
        })
        self.assertEqual(poke_reset["status"], "ok", poke_reset)
        self.assertEqual(poke_reset["data"]["poke"]["super_poke_trigger_mode"], "laya_semantic")
        self.assertEqual(poke_reset["data"]["poke"]["tool_max_times"], 5)
        self.assertNotIn("super_poke_trigger_mode", poke_reset["data"]["override_fields"]["poke"])

        # 3) voice, qq_pre_reply_reaction, qq_emoji_react allow_reset=True
        voice_reset = await self.call("voice", {
            "edit_token": poke_reset["data"]["edit_tokens"]["voice"],
            "changes": {},
            "reset": ["enabled"],
        })
        self.assertEqual(voice_reset["status"], "ok", voice_reset)
        self.assertNotIn("enabled", voice_reset["data"]["override_fields"]["voice"])

        qq_pre_saved = await self.call("qq_pre_reply_reaction", {
            "edit_token": voice_reset["data"]["edit_tokens"]["qq_pre_reply_reaction"],
            "changes": {"picker_mode": "static"},
        })
        qq_pre_reset = await self.call("qq_pre_reply_reaction", {
            "edit_token": qq_pre_saved["data"]["edit_tokens"]["qq_pre_reply_reaction"],
            "changes": {},
            "reset": ["picker_mode"],
        })
        self.assertEqual(qq_pre_reset["status"], "ok", qq_pre_reset)
        self.assertEqual(qq_pre_reset["data"]["qq_pre_reply_reaction"]["picker_mode"], "auto_jev")
        self.assertNotIn("picker_mode", qq_pre_reset["data"]["override_fields"]["qq_pre_reply_reaction"])

        qq_react_saved = await self.call("qq_emoji_react", {
            "edit_token": qq_pre_reset["data"]["edit_tokens"]["qq_emoji_react"],
            "changes": {"max_per_message": 10},
        })
        qq_react_reset = await self.call("qq_emoji_react", {
            "edit_token": qq_react_saved["data"]["edit_tokens"]["qq_emoji_react"],
            "changes": {},
            "reset": ["max_per_message"],
        })
        self.assertEqual(qq_react_reset["status"], "ok", qq_react_reset)
        self.assertEqual(qq_react_reset["data"]["qq_emoji_react"]["max_per_message"], 0)
        self.assertNotIn("max_per_message", qq_react_reset["data"]["override_fields"]["qq_emoji_react"])

    async def test_upgrade_undo_restores_explicit_or_absent_compaction_master(self):
        master = "kv_history_compaction_enabled"
        group = "kv_history_compaction_group_enabled"
        for initial in (True, False, None):
            original = {} if initial is None else {master: initial}
            self.config["runtime"] = dict(original)
            snap = await self.snapshot()
            self.assertEqual(snap["model_runtime"][master], bool(initial))
            self.assertEqual(master in snap["override_fields"]["model_runtime"], initial is not None)
            applied = await self.call("model_runtime", {
                "edit_token": snap["edit_tokens"]["model_runtime"], "changes": {group: True},
            })
            self.assertEqual(applied["status"], "ok", applied)
            restored = await self.call("model_runtime", {
                "edit_token": applied["data"]["edit_tokens"]["model_runtime"],
                "changes": original, "reset": [group, master] if initial is None else [group],
            })
            self.assertEqual(restored["status"], "ok", restored)
            self.assertEqual(self.config["runtime"], original)

    async def test_kv_history_compaction_master_switch_sync_and_14_key_roundtrip(self):
        # 1) Toggling group/private scope via model_runtime (Smart Upgrade) auto-syncs legacy kv_history_compaction_enabled
        snap = await self.snapshot()
        self.assertFalse(snap["kv_history_compaction"]["kv_history_compaction_enabled"])
        on_res = await self.call("model_runtime", {
            "edit_token": snap["edit_tokens"]["model_runtime"],
            "changes": {"kv_history_compaction_group_enabled": True},
        })
        self.assertEqual(on_res["status"], "ok", on_res)
        self.assertTrue(self.config["runtime"]["kv_history_compaction_group_enabled"])
        self.assertTrue(self.config["runtime"]["kv_history_compaction_enabled"])

        # Turning both scope toggles off clears legacy kv_history_compaction_enabled cleanly
        off_res = await self.call("model_runtime", {
            "edit_token": on_res["data"]["edit_tokens"]["model_runtime"],
            "changes": {
                "kv_history_compaction_group_enabled": False,
                "kv_history_compaction_private_enabled": False,
            },
        })
        self.assertEqual(off_res["status"], "ok", off_res)
        self.assertFalse(self.config["runtime"]["kv_history_compaction_enabled"])

        # 2) Direct /kv_history_compaction round-trip across primary + manual-cap + legacy fields
        save_res = await self.call("kv_history_compaction", {
            "edit_token": off_res["data"]["edit_tokens"]["kv_history_compaction"],
            "changes": {
                "kv_history_compaction_private_enabled": True,
                "kv_history_compaction_group_enabled": True,
                "kv_history_compaction_mode": "warm_llm",
                "kv_history_compaction_trigger_ratio": 0.72,
                "kv_history_compaction_provider_id": "fast-summary-model",
                "kv_history_compaction_timeout_seconds": 60.0,
                "kv_history_compaction_private_max_messages": 80,
                "kv_history_compaction_private_max_chars": 64000,
                "kv_history_compaction_group_max_messages": 60,
                "kv_history_compaction_group_max_chars": 48000,
                "kv_history_compaction_max_messages": 50,
                "kv_history_compaction_max_chars": 30000,
                "kv_history_compaction_step_ratio": 0.25,
            },
        })
        self.assertEqual(save_res["status"], "ok", save_res)
        kv = save_res["data"]["kv_history_compaction"]
        self.assertTrue(kv["kv_history_compaction_enabled"])
        self.assertTrue(kv["kv_history_compaction_private_enabled"])
        self.assertTrue(kv["kv_history_compaction_group_enabled"])
        self.assertEqual(kv["kv_history_compaction_trigger_ratio"], 0.72)
        self.assertEqual(kv["kv_history_compaction_provider_id"], "fast-summary-model")
        self.assertEqual(kv["kv_history_compaction_timeout_seconds"], 60.0)
        self.assertEqual(kv["kv_history_compaction_private_max_messages"], 80)

        reset_res = await self.call("kv_history_compaction", {
            "edit_token": save_res["data"]["edit_tokens"]["kv_history_compaction"],
            "changes": {},
            "reset": ["kv_history_compaction_provider_id", "kv_history_compaction_group_enabled", "kv_history_compaction_private_enabled"],
        })
        self.assertEqual(reset_res["status"], "ok", reset_res)
        self.assertFalse(self.config["runtime"]["kv_history_compaction_enabled"])
        self.assertNotIn("kv_history_compaction_provider_id", self.config["runtime"])

        # 3) Full-form submit (sending unchanged collapsed legacy checkbox alongside toggled scope switches)
        # Direction A: all-False -> toggle group ON while submitting unchanged enabled=False => enabled becomes True
        full_on = await self.call("kv_history_compaction", {
            "edit_token": reset_res["data"]["edit_tokens"]["kv_history_compaction"],
            "changes": {
                "kv_history_compaction_enabled": False,
                "kv_history_compaction_group_enabled": True,
                "kv_history_compaction_private_enabled": False,
            },
        })
        self.assertEqual(full_on["status"], "ok", full_on)
        self.assertTrue(self.config["runtime"]["kv_history_compaction_group_enabled"])
        self.assertTrue(self.config["runtime"]["kv_history_compaction_enabled"])

        # Direction B: enabled=True, group=True -> toggle both scopes OFF while submitting unchanged enabled=True => enabled becomes False
        full_off = await self.call("kv_history_compaction", {
            "edit_token": full_on["data"]["edit_tokens"]["kv_history_compaction"],
            "changes": {
                "kv_history_compaction_enabled": True,
                "kv_history_compaction_group_enabled": False,
                "kv_history_compaction_private_enabled": False,
            },
        })
        self.assertEqual(full_off["status"], "ok", full_off)
        self.assertFalse(self.config["runtime"]["kv_history_compaction_group_enabled"])
        self.assertFalse(self.config["runtime"]["kv_history_compaction_private_enabled"])
        self.assertFalse(self.config["runtime"]["kv_history_compaction_enabled"])

        # Explicit legacy master toggle (changed from False -> True) is still honored
        explicit_on = await self.call("kv_history_compaction", {
            "edit_token": full_off["data"]["edit_tokens"]["kv_history_compaction"],
            "changes": {
                "kv_history_compaction_enabled": True,
                "kv_history_compaction_group_enabled": False,
                "kv_history_compaction_private_enabled": False,
            },
        })
        self.assertEqual(explicit_on["status"], "ok", explicit_on)
        self.assertTrue(self.config["runtime"]["kv_history_compaction_enabled"])


if __name__ == "__main__":
    unittest.main()
