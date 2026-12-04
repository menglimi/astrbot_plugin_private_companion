"""Unit and integration tests for mobile location geofence-flapping hysteresis."""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

from tests.test_mobile_location_chain import _ensure_astrbot_stubs

if "astrbot" not in sys.modules:
    _ensure_astrbot_stubs()

from astrbot_host.native_extensions.reality.host_delivery import (
    LOCATION_FALLBACK_DRIFT_MARGIN_M,
    LOCATION_FALLBACK_DWELL_SECONDS,
    LOCATION_FALLBACK_MAX_ACCURACY_ALLOWANCE_M,
    LOCATION_FALLBACK_MIN_DISPLACEMENT_M,
    LOCATION_FALLBACK_PENDING_MAX_GAP_SECONDS,
    RealityHostDelivery,
    _fallback_displacement_threshold_m,
    _parse_location_state,
)
from companion_v2.execution.models import digest, require
from companion_v2.foundation.outcome import Outcome
from tests.test_proactive_appointments_and_judge import JudgeFixture


class LocationStateHelperTests(unittest.TestCase):
    def test_parse_location_state_handles_legacy_plain_fingerprint_and_structured_json(self):
        legacy_fp = digest(["家", True])
        legacy = _parse_location_state(legacy_fp)
        self.assertIsNotNone(legacy)
        self.assertTrue(legacy["legacy"])
        self.assertEqual(legacy["version"], 0)
        self.assertEqual(legacy["fingerprint"], legacy_fp)
        self.assertEqual(legacy["label"], "")
        self.assertIsNone(legacy["matched"])

        structured_raw = json.dumps({
            "version": 1,
            "fingerprint": legacy_fp,
            "label": "家",
            "matched": True,
            "latitude": 30.0,
            "longitude": 120.0,
            "radius_m": 150.0,
            "accuracy_m": 12.5,
            "confirmed_at": 1700000000.0,
            "pending_fallback": {
                "fingerprint": digest(["示例省·示例市·示例区", False]),
                "label": "示例省·示例市·示例区",
                "started_at": 1700000060.0,
                "last_seen_at": 1700000090.0,
            },
        })
        structured = _parse_location_state(structured_raw)
        self.assertIsNotNone(structured)
        self.assertFalse(structured["legacy"])
        self.assertEqual(structured["label"], "家")
        self.assertTrue(structured["matched"])
        self.assertEqual(structured["latitude"], 30.0)
        self.assertEqual(structured["longitude"], 120.0)
        self.assertEqual(structured["radius_m"], 150.0)
        self.assertEqual(structured["accuracy_m"], 12.5)
        self.assertEqual(structured["pending_fallback"]["started_at"], 1700000060.0)

        self.assertIsNone(_parse_location_state(None))
        self.assertIsNone(_parse_location_state("   "))
        self.assertIsNone(_parse_location_state("{}"))
        bad_coords = _parse_location_state(json.dumps({
            "fingerprint": legacy_fp,
            "label": "家",
            "matched": True,
            "latitude": True,
            "longitude": 999.0,
        }))
        self.assertIsNone(bad_coords["latitude"])
        self.assertIsNone(bad_coords["longitude"])

    def test_fallback_displacement_threshold_respects_radius_accuracy_margin_and_cap(self):
        small = _fallback_displacement_threshold_m(
            {"radius_m": 150.0, "accuracy_m": 15.0},
            {"accuracy_m": 25.0},
        )
        self.assertEqual(small, LOCATION_FALLBACK_MIN_DISPLACEMENT_M)

        large_geofence = _fallback_displacement_threshold_m(
            {"radius_m": 450.0, "accuracy_m": 20.0},
            {"accuracy_m": 100.0},
        )
        self.assertEqual(large_geofence, 450.0 + 100.0 + LOCATION_FALLBACK_DRIFT_MARGIN_M)

        capped = _fallback_displacement_threshold_m(
            {"radius_m": 150.0, "accuracy_m": 20.0},
            {"accuracy_m": 50000.0},
        )
        self.assertEqual(
            capped,
            150.0 + LOCATION_FALLBACK_MAX_ACCURACY_ALLOWANCE_M + LOCATION_FALLBACK_DRIFT_MARGIN_M,
        )


class MobileLocationFlappingGuardTests(JudgeFixture, unittest.IsolatedAsyncioTestCase):
    async def _setup_delivery_window(self):
        host, batch = await self.scheduled()
        app = host.application
        self.settings(app, {
            "chat.enabled": False,
            "environment.enabled": True,
            "automatic_enabled": True,
            "idle_seconds": 0,
            "max_contacts_24h": 10,
            **{purpose + ".enabled": False
               for purpose in ("affection", "care", "play", "repair", "invitation")},
        }).unwrap()
        context = self.context(app, batch)
        self.advance(app, 10)
        tool_catalog = (NS(action="reality.snapshot.read"),)
        if app.external is not None:
            patcher = patch.object(app.external, "catalog_for", return_value=tool_catalog)
            patcher.start()
            self.addCleanup(patcher.stop)
        else:
            self.addCleanup(setattr, app, "external", None)
            app.external = NS(catalog_for=lambda _ctx: tool_catalog, close=AsyncMock(), runner=NS(active_handles=()))
        state = {"payload": {}}
        runtime = NS(mobile_context=lambda _uid: state["payload"])
        original = (NS(), app, context, runtime)

        async def verified_persona(_orig, _user_id, *, umo=""):
            return {"prompt": "verified-persona", "bot_id": context.scope.bot_id,
                    "account_id": context.scope.account_id}

        contexts = NS(
            target=lambda _user_id, *, umo="": original,
            recheck=lambda _orig, _user_id, *, umo="": original,
            verified_persona=verified_persona,
            realtime=AsyncMock(return_value={"prompt": "realtime-prompt"}),
            controller=NS(now=app.now),
        )
        delivery = RealityHostDelivery(contexts)
        app.proactive.contact = AsyncMock(return_value=Outcome.success(True))
        return app, context, delivery, state

    def _mobile_payload(
        self,
        app,
        *,
        matched,
        name="",
        area_label="示例省·示例市·示例区",
        latitude=30.000,
        longitude=120.000,
        radius_m=150.0,
        accuracy_m=15.0,
    ):
        location = {
            "available": True,
            "captured_at": app.now().timestamp(),
            "received_at": app.now().timestamp(),
            "label": "",
            "place": {
                "matched": matched,
                "name": name,
                "area_label": area_label,
                "radius_m": radius_m,
            },
        }
        if latitude is not None:
            location["latitude"] = latitude
        if longitude is not None:
            location["longitude"] = longitude
        if accuracy_m is not None:
            location["accuracy_m"] = accuracy_m
        return {"available": True, "location": location}

    def _stored_raw(self, app, context):
        row = app.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            ("reality.location.last:" + context.key,),
        )
        return row["value"] if row is not None else None

    def _write_raw(self, app, context, value):
        with app.runtime.transaction() as connection:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                ("reality.location.last:" + context.key, value),
            )

    def _last_evidence(self, app, context):
        args = app.proactive.contact.await_args.args
        source_ref = args[2][0].thought.evidence.sources[0]
        record = require(app.proactive.sources.read(
            source_ref,
            resolved=context.actor,
            capability="text",
            observed_at=app.now(),
            authorizer=app.tasks.identity,
        ))
        return json.loads(record.payload), record.payload

    async def test_legacy_plain_fingerprint_deduplicates_and_upgrades_to_protect_drift(self):
        app, context, delivery, state = await self._setup_delivery_window()
        legacy_fp = digest(["家", True])
        self._write_raw(app, context, legacy_fp)

        # Same matched place returns unchanged and upgrades legacy plain string -> structured JSON.
        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=30.000, longitude=120.000, radius_m=150.0, accuracy_m=15.0,
        )
        unchanged = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(unchanged, {"accepted": False, "reason": "reality_location_unchanged"})
        app.proactive.contact.assert_not_awaited()

        upgraded = _parse_location_state(self._stored_raw(app, context))
        self.assertFalse(upgraded["legacy"])
        self.assertEqual(upgraded["label"], "家")
        self.assertTrue(upgraded["matched"])

        # Subsequent indoor drift near home is now suppressed immediately.
        self.advance(app, 30)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=30.001, longitude=120.000, accuracy_m=25.0,
        )
        suppressed = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(suppressed, {"accepted": False, "reason": "reality_location_fallback_unstable"})
        app.proactive.contact.assert_not_awaited()

    async def test_legacy_plain_fingerprint_allows_different_place_transition_cleanly(self):
        app, context, delivery, state = await self._setup_delivery_window()
        self._write_raw(app, context, digest(["家", True]))

        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=30.001, longitude=120.000,
        )
        outcome = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(outcome, {"accepted": True, "reason": None})
        evidence, _raw = self._last_evidence(app, context)
        self.assertEqual(evidence["place"], "示例省·示例市·示例区")
        self.assertFalse(evidence["place_matched"])
        self.assertNotIn("previous_place", evidence)

        saved = _parse_location_state(self._stored_raw(app, context))
        self.assertFalse(saved["legacy"])
        self.assertEqual(saved["label"], "示例省·示例市·示例区")
        self.assertFalse(saved["matched"])

    async def test_indoor_drift_near_matched_place_suppressed_and_snap_back_clears_pending(self):
        app, context, delivery, state = await self._setup_delivery_window()

        # 1. Confirm initial arrival at matched place "家".
        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=30.000, longitude=120.000, radius_m=150.0, accuracy_m=15.0,
        )
        first = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(first, {"accepted": True, "reason": None})
        first_evidence, _raw = self._last_evidence(app, context)
        self.assertEqual(first_evidence["place"], "家")
        self.assertTrue(first_evidence["place_matched"])
        self.assertNotIn("previous_place", first_evidence)

        # 2. Indoor GPS drifts ~111m outside geofence -> coarse area fallback suppressed.
        self.advance(app, 30)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=30.001, longitude=120.000, accuracy_m=30.0,
        )
        drift_1 = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(drift_1, {"accepted": False, "reason": "reality_location_fallback_unstable"})

        stored = _parse_location_state(self._stored_raw(app, context))
        self.assertEqual(stored["label"], "家")
        self.assertTrue(stored["matched"])
        self.assertIsNotNone(stored["pending_fallback"])
        first_pending_start = stored["pending_fallback"]["started_at"]

        # 3. Still drifting 90s later (< 180s dwell): remains suppressed without overwriting confirmed place.
        self.advance(app, 90)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=30.001, longitude=120.001, accuracy_m=35.0,
        )
        drift_2 = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(drift_2, {"accepted": False, "reason": "reality_location_fallback_unstable"})
        stored_2 = _parse_location_state(self._stored_raw(app, context))
        self.assertEqual(stored_2["pending_fallback"]["started_at"], first_pending_start)

        # 4. GPS snaps back to "家": returns unchanged (no fake arrival!) and clears pending fallback.
        self.advance(app, 30)
        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=30.000, longitude=120.000, radius_m=150.0, accuracy_m=15.0,
        )
        snap_back = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(snap_back, {"accepted": False, "reason": "reality_location_unchanged"})
        stored_3 = _parse_location_state(self._stored_raw(app, context))
        self.assertIsNone(stored_3["pending_fallback"])

        # 5. Another drift 100s later starts a fresh dwell window (not carrying old started_at).
        self.advance(app, 100)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=30.001, longitude=120.000, accuracy_m=25.0,
        )
        drift_3 = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(drift_3, {"accepted": False, "reason": "reality_location_fallback_unstable"})
        stored_4 = _parse_location_state(self._stored_raw(app, context))
        self.assertGreater(stored_4["pending_fallback"]["started_at"], first_pending_start)
        self.assertEqual(app.proactive.contact.await_count, 1)

    async def test_genuine_departure_by_displacement_fires_immediately_with_privacy_safe_context(self):
        app, context, delivery, state = await self._setup_delivery_window()

        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=30.000, longitude=120.000, radius_m=150.0, accuracy_m=15.0,
        )
        self.assertTrue((await delivery.location(context.scope.native_scope_id))["accepted"])

        # Move ~889m away (well above 500m threshold) after only 20s -> fires immediately.
        self.advance(app, 20)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=30.008, longitude=120.000, accuracy_m=20.0,
        )
        moved = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(moved, {"accepted": True, "reason": None})
        self.assertEqual(app.proactive.contact.await_count, 2)

        evidence, raw_payload = self._last_evidence(app, context)
        self.assertEqual(evidence["event"], "authorized_mobile_place_changed")
        self.assertEqual(evidence["place"], "示例省·示例市·示例区")
        self.assertFalse(evidence["place_matched"])
        self.assertEqual(evidence["previous_place"], "家")
        self.assertIn("不是用户行为", evidence["meaning"])
        self.assertIn("离开家", evidence["meaning"])
        self.assertIn("公司", evidence["meaning"])
        for forbidden in ("latitude", "longitude", "30.008", "120.0", "accuracy", "radius"):
            self.assertNotIn(forbidden, raw_payload)

    async def test_poor_accuracy_jump_suppressed_until_sustained_dwell_confirms(self):
        app, context, delivery, state = await self._setup_delivery_window()

        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=30.000, longitude=120.000, radius_m=200.0, accuracy_m=20.0,
        )
        self.assertTrue((await delivery.location(context.scope.native_scope_id))["accepted"])

        # ~667m jump with poor 400m accuracy -> threshold 200+400+150=750m -> suppressed initially.
        self.advance(app, 30)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=30.006, longitude=120.000, accuracy_m=400.0,
        )
        self.assertEqual(
            await delivery.location(context.scope.native_scope_id),
            {"accepted": False, "reason": "reality_location_fallback_unstable"},
        )

        # Sustaining unmatched fallback past dwell threshold confirms genuine departure.
        self.advance(app, int(LOCATION_FALLBACK_DWELL_SECONDS) + 5)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=30.006, longitude=120.000, accuracy_m=400.0,
        )
        confirmed = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(confirmed, {"accepted": True, "reason": None})
        evidence, _raw = self._last_evidence(app, context)
        self.assertFalse(evidence["place_matched"])
        self.assertEqual(evidence["previous_place"], "家")

    async def test_missing_coords_uses_dwell_confirmation_and_resets_after_stale_gap(self):
        app, context, delivery, state = await self._setup_delivery_window()

        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=None, longitude=None, radius_m=150.0, accuracy_m=None,
        )
        self.assertTrue((await delivery.location(context.scope.native_scope_id))["accepted"])

        # First unmatched fallback without coords is suppressed.
        self.advance(app, 20)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=None, longitude=None, accuracy_m=None,
        )
        self.assertEqual(
            await delivery.location(context.scope.native_scope_id),
            {"accepted": False, "reason": "reality_location_fallback_unstable"},
        )

        # An isolated fallback after a gap > max gap resets pending rather than firing falsely.
        self.advance(app, int(LOCATION_FALLBACK_PENDING_MAX_GAP_SECONDS) + 60)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=None, longitude=None, accuracy_m=None,
        )
        self.assertEqual(
            await delivery.location(context.scope.native_scope_id),
            {"accepted": False, "reason": "reality_location_fallback_unstable"},
        )

        # Continuous fallback past dwell threshold then confirms departure.
        self.advance(app, int(LOCATION_FALLBACK_DWELL_SECONDS) + 1)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=None, longitude=None, accuracy_m=None,
        )
        confirmed = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(confirmed, {"accepted": True, "reason": None})
        evidence, _raw = self._last_evidence(app, context)
        self.assertFalse(evidence["place_matched"])
        self.assertEqual(evidence["previous_place"], "家")

    async def test_unmatched_to_matched_and_matched_a_to_matched_b_fire_immediately(self):
        app, context, delivery, state = await self._setup_delivery_window()

        # First-time unmatched report fires immediately.
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=30.000, longitude=120.000,
        )
        self.assertEqual(await delivery.location(context.scope.native_scope_id), {"accepted": True, "reason": None})
        ev0, _ = self._last_evidence(app, context)
        self.assertFalse(ev0["place_matched"])
        self.assertNotIn("previous_place", ev0)

        # Unmatched -> matched fires immediately with previous_place.
        self.advance(app, 10)
        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=30.000, longitude=120.000,
        )
        self.assertEqual(await delivery.location(context.scope.native_scope_id), {"accepted": True, "reason": None})
        ev1, _ = self._last_evidence(app, context)
        self.assertEqual(ev1["place"], "家")
        self.assertTrue(ev1["place_matched"])
        self.assertEqual(ev1["previous_place"], "示例省·示例市·示例区")

        # Matched A ("家") -> Matched B ("公司") fires immediately even with close coordinates.
        self.advance(app, 10)
        state["payload"] = self._mobile_payload(
            app, matched=True, name="公司", latitude=30.001, longitude=120.000,
        )
        self.assertEqual(await delivery.location(context.scope.native_scope_id), {"accepted": True, "reason": None})
        ev2, _ = self._last_evidence(app, context)
        self.assertEqual(ev2["place"], "公司")
        self.assertTrue(ev2["place_matched"])
        self.assertEqual(ev2["previous_place"], "家")

    async def test_diagnostic_mode_bypasses_hysteresis_and_never_mutates_runtime_metadata(self):
        app, context, delivery, state = await self._setup_delivery_window()

        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=30.000, longitude=120.000, radius_m=150.0,
        )
        self.assertTrue((await delivery.location(context.scope.native_scope_id))["accepted"])
        before_raw = self._stored_raw(app, context)

        diagnostic_origin = {
            "_diagnostic": {
                "route_id": "reality_location_event",
                "purpose": "environment",
                "batch_id": "confirmed-batch",
                "event_key": "confirmed-event",
                "event_hash": "confirmed-hash",
                "role_hash": "confirmed-role",
            }
        }
        # Diagnostic on indoor-drift fallback must still succeed without writing pending_fallback.
        self.advance(app, 15)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·示例区",
            latitude=30.001, longitude=120.000,
        )
        diag_drift = await delivery.location_diagnostic_candidate(
            context.scope.native_scope_id, test_id="diag-drift-1", diagnostic_origin=diagnostic_origin,
        )
        self.assertTrue(diag_drift["accepted"], diag_drift)
        source_ref = diag_drift["intents"][0].thought.evidence.sources[0]
        record = require(app.proactive.sources.read(
            source_ref, resolved=context.actor, capability="text",
            observed_at=app.now(), authorizer=app.tasks.identity,
        ))
        diag_payload = json.loads(record.payload)
        self.assertFalse(diag_payload["place_matched"])
        self.assertEqual(diag_payload["previous_place"], "家")

        # Diagnostic on identical matched place must also succeed without altering metadata.
        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=30.000, longitude=120.000, radius_m=150.0,
        )
        diag_same = await delivery.location_diagnostic_candidate(
            context.scope.native_scope_id, test_id="diag-same-2", diagnostic_origin=diagnostic_origin,
        )
        self.assertTrue(diag_same["accepted"], diag_same)
        self.assertEqual(self._stored_raw(app, context), before_raw)

    async def test_failed_proactive_contact_preserves_confirmed_matched_place(self):
        app, context, delivery, state = await self._setup_delivery_window()

        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=30.000, longitude=120.000, radius_m=150.0,
        )
        self.assertTrue((await delivery.location(context.scope.native_scope_id))["accepted"])

        # Departure blocked by proactive.contact failure must not overwrite confirmed "家".
        app.proactive.contact = AsyncMock(
            return_value=Outcome.failed("contact_rate_limited", "rate limited"),
        )
        self.advance(app, 30)
        state["payload"] = self._mobile_payload(
            app, matched=False, name="", area_label="示例省·示例市·邻区",
            latitude=30.020, longitude=120.000,
        )
        blocked = await delivery.location(context.scope.native_scope_id)
        self.assertEqual(blocked, {"accepted": False, "reason": "contact_rate_limited"})
        stored = _parse_location_state(self._stored_raw(app, context))
        self.assertEqual(stored["label"], "家")
        self.assertTrue(stored["matched"])

        # Returning to "家" afterwards still deduplicates cleanly without fake arrival.
        app.proactive.contact = AsyncMock(return_value=Outcome.success(True))
        self.advance(app, 30)
        state["payload"] = self._mobile_payload(
            app, matched=True, name="家", latitude=30.000, longitude=120.000, radius_m=150.0,
        )
        self.assertEqual(
            await delivery.location(context.scope.native_scope_id),
            {"accepted": False, "reason": "reality_location_unchanged"},
        )
        app.proactive.contact.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
