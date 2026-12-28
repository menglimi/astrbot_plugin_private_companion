"""Regression: QWeather alert port declares its provider and the alert cache respects MAX_OBSERVATION_AGE."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
import unittest
from unittest.mock import patch

from astrbot_host.nmc_alerts import NMCAlertPort
from astrbot_host.qweather_alerts import QWeatherAlertPort
from astrbot_host.qweather_credentials import QWeatherCredentials
from astrbot_host.weather_settings import ALERT_CACHE_MINUTES, CachedWeatherPort, configured_weather_ports
from companion_v2.agenda.planning_config import WeatherLocation
from companion_v2.execution.models import TaskContext
from companion_v2.foundation.refs import AudienceRef, ScopeKind, ScopeRef, SubjectKind, SubjectRef
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal, ResolvedIdentity, RoleBinding
from companion_v2.proactive.models import Opportunity
from companion_v2.proactive.official_alert_events import (MEANING, NMC_MEANING, NMC_SOURCE_URL, SOURCE_URL,
                                                           OfficialAlertContactEvents)
from companion_v2.proactive.weather_alerts import (MAX_OBSERVATION_AGE, AlertObservation,
                                                   OfficialWeatherAlert, active_official_alerts)


T0 = datetime(2026, 12, 28, 2, 0, tzinfo=timezone.utc)
LOCATION = WeatherLocation("东莞", 22.98, 114.02, "东莞", "东莞")
ATTRIBUTIONS = ("https://developer.qweather.com/attribution.html",)


def credentials():
    return QWeatherCredentials(api_host="example.xy.qweatherapi.com",
                               api_key="0123456789abcdef0123456789abcdef")


def qweather_env():
    env = {key: value for key, value in os.environ.items() if not key.startswith("QWEATHER")}
    env.update({"QWEATHER_API_HOST": "example.xy.qweatherapi.com",
                "QWEATHER_API_KEY": "0123456789abcdef0123456789abcdef"})
    return env


def blank_qweather_env():
    return {key: value for key, value in os.environ.items() if not key.startswith("QWEATHER")}


def production_alert_cache():
    """The alert cache wrapper produced by production wiring when no QWeather credential exists."""
    with patch.dict(os.environ, blank_qweather_env(), clear=True):
        return configured_weather_ports({"weather": {}})[1]


def observation(queried_at):
    alert = OfficialWeatherAlert("a1", "大风黄色预警", "大风", "气象台", "moderate", "alert", (),
                                 queried_at - timedelta(minutes=5), queried_at - timedelta(minutes=5),
                                 queried_at + timedelta(hours=1), "全市发布大风预警", "")
    return AlertObservation(LOCATION, queried_at, ATTRIBUTIONS, (alert,))


def task_context():
    scope = ScopeRef("install-1", "test", ScopeKind.PRIVATE, "native-1", bot_id="bot-1", account_id="acct-1",
                     conversation_id="conv-1", session_id="sess-1")
    subject = SubjectRef("install-1", SubjectKind.HUMAN, "user-1")
    identity = ResolvedIdentity(AuthenticatedHostPrincipal("install-1", "host-1", "test", "acct-1"),
                                subject, "binding-1", 1, 1)
    role = SubjectRef("install-1", SubjectKind.BOT, "role-1")
    return TaskContext(identity, RoleBinding(scope, role, 1), AudienceRef(scope, (subject,)))


def alert_row(queried_at):
    alert = {"role_location": "东莞", "alert_city": "东莞", "alert_area": "东莞", "issued_at": "x",
             "severity": "moderate", "expires_at": (queried_at + timedelta(hours=1)).isoformat()}
    return {"location_hash": "loc-hash", "alert_id": "a1", "chain_id": "chain-1",
            "queried_at": queried_at.isoformat(), "alert_json": json.dumps(alert, ensure_ascii=False),
            "attributions_json": json.dumps(list(ATTRIBUTIONS))}


class AlertProviderIdentityTests(unittest.TestCase):
    def test_qweather_alert_port_declares_provider_and_cache_forwards_it(self):
        port = QWeatherAlertPort(credentials(), now=lambda: T0)
        self.assertEqual(QWeatherAlertPort.provider, "qweather")
        self.assertEqual(port.provider, "qweather")
        cached = CachedWeatherPort(port, ALERT_CACHE_MINUTES)
        self.assertEqual(cached.provider, "qweather")
        self.assertEqual(CachedWeatherPort(NMCAlertPort(), ALERT_CACHE_MINUTES).provider, "nmc")

    def test_configured_weather_ports_keeps_qweather_provider_on_the_alert_port(self):
        with patch.dict(os.environ, qweather_env(), clear=True):
            _weather, alerts = configured_weather_ports({"weather": {}})
        self.assertIsInstance(alerts.port, QWeatherAlertPort)
        self.assertEqual(alerts.provider, "qweather")
        self.assertEqual(alerts.max_fresh_seconds, int(MAX_OBSERVATION_AGE.total_seconds()))

    def test_record_source_body_carries_provider_and_falls_back_when_port_provider_is_blank(self):
        context = task_context()
        row = alert_row(T0)
        opportunity = Opportunity("opp-1", context.scope, T0, T0 + MAX_OBSERVATION_AGE)
        cases = (
            (CachedWeatherPort(None, ALERT_CACHE_MINUTES), "qweather"),
            (CachedWeatherPort(QWeatherAlertPort(credentials(), now=lambda: T0), ALERT_CACHE_MINUTES), "qweather"),
            (CachedWeatherPort(NMCAlertPort(), ALERT_CACHE_MINUTES), "nmc"),
        )
        for port, expected_provider in cases:
            with self.subTest(expected_provider=expected_provider, port=type(port.port).__name__):
                events = object.__new__(OfficialAlertContactEvents)
                events.port = port
                record = events._record(context, row, opportunity)
                body = json.loads(record.payload)
                self.assertEqual(body["provider"], expected_provider)
                self.assertEqual(body["source_url"], NMC_SOURCE_URL if expected_provider == "nmc" else SOURCE_URL)
                self.assertEqual(body["meaning"], NMC_MEANING if expected_provider == "nmc" else MEANING)


class AlertCacheFreshnessTests(unittest.IsolatedAsyncioTestCase):
    async def test_alert_cache_stops_being_fresh_once_observation_age_is_reached(self):
        template = production_alert_cache()
        self.assertGreater(template.refresh_minutes * 60, MAX_OBSERVATION_AGE.total_seconds())
        now, calls = [100.0], 0

        class Port:
            provider = "nmc"

            async def fetch(self, location):
                nonlocal calls
                calls += 1
                return observation(T0 + timedelta(seconds=now[0] - 100.0))

        cached = CachedWeatherPort(Port(), template.refresh_minutes, max_fresh_seconds=template.max_fresh_seconds,
                                   clock=lambda: now[0])
        first = await cached.fetch(LOCATION)
        self.assertEqual(calls, 1)
        self.assertEqual(len(active_official_alerts(first, LOCATION, T0)), 1)

        # Just before MAX_OBSERVATION_AGE the cached observation is still fresh and usable.
        now[0] += 599
        peeked, hit = cached.peek_swr(LOCATION)
        self.assertEqual((hit, peeked, calls), ("fresh", first, 1))
        self.assertEqual(len(active_official_alerts(peeked, LOCATION, T0 + timedelta(seconds=599))), 1)

        # At MAX_OBSERVATION_AGE the cache must not keep claiming the snapshot is fresh:
        # readers discard observations older than this, so the cache has to refresh instead.
        now[0] += 1
        peeked, hit = cached.peek_swr(LOCATION)
        self.assertEqual(hit, "stale")
        await asyncio.sleep(0)
        refreshed = await cached.fetch(LOCATION)
        self.assertEqual(calls, 2)
        self.assertIsNot(refreshed, first)
        at = T0 + MAX_OBSERVATION_AGE + timedelta(seconds=1)
        self.assertEqual(len(active_official_alerts(first, LOCATION, at)), 0)
        self.assertEqual(len(active_official_alerts(refreshed, LOCATION, at)), 1)
        await cached.aclose()

    async def test_current_weather_cache_without_a_freshness_cap_keeps_its_refresh_minutes(self):
        now, calls = [100.0], 0

        class Port:
            provider = "synthetic"

            async def fetch(self, location):
                nonlocal calls
                calls += 1
                return object()

        cached = CachedWeatherPort(Port(), 15, clock=lambda: now[0])
        first = await cached.fetch(LOCATION)
        now[0] += 11 * 60
        self.assertEqual(cached.peek_swr(LOCATION), (first, "fresh"))
        self.assertIs(await cached.fetch(LOCATION), first)
        self.assertEqual(calls, 1)
        await cached.aclose()


if __name__ == "__main__":
    unittest.main()
