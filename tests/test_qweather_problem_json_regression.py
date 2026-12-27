"""Regression #P2-04: alert and geo adapters must reject HTTP 200 problem+json bodies.

The current-weather adapter already refuses a 200 response whose content type is
``application/problem+json`` (QWeather's error document). The alert and location
adapters share the same host and must fail closed the same way instead of trying
to interpret the error document as data.
"""

import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from astrbot_host.qweather_alerts import QWeatherAlertPort
from astrbot_host.qweather_credentials import QWeatherCredentials
from astrbot_host.qweather_location import resolve_qweather_location
from companion_v2.agenda.planning_config import WeatherLocation


NOW = datetime(2026, 9, 30, 7, 0, tzinfo=timezone.utc)
API_HOST = "example.xy.qweatherapi.com"
API_KEY = "0123456789abcdef0123456789abcdef"
PROBLEM_MIME = "application/problem+json"
GEOCODED = {"code": "200", "location": [{"name": "测试区域", "lat": "12.34", "lon": "56.78"}]}
EMPTY_ALERTS = {"metadata": {"zeroResult": True}, "alerts": []}


class Reply:
    content_length = None

    def __init__(self, value, *, status=200, mime="application/json"):
        self.status = status
        if mime is not None:
            self.content_type = mime
        self.content = self
        self.raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.read_calls = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    async def read(self, limit):
        self.read_calls += 1
        return self.raw[:limit]


class Session:
    def __init__(self, replies, calls):
        self.replies, self.calls = iter(replies), calls

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return next(self.replies)


class QWeatherProblemJsonRegressionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.credentials = QWeatherCredentials(api_host=API_HOST, api_key=API_KEY)
        self.located = WeatherLocation("角色所在地", 31.23, 121.47)
        self.by_name = WeatherLocation("测试区域", None, None)

    async def test_alert_port_rejects_problem_json_even_with_status_200(self):
        # The body is itself a valid alert payload, so only the content type can reject it.
        reply = Reply(EMPTY_ALERTS, mime=PROBLEM_MIME)
        calls = []
        port = QWeatherAlertPort(self.credentials, now=lambda: NOW)
        with patch("astrbot_host.qweather_alerts.aiohttp.ClientSession", return_value=Session([reply], calls)):
            with self.assertRaisesRegex(ValueError, "QWeather alert response is unavailable"):
                await port.fetch(self.located)
        self.assertEqual(reply.read_calls, 0)

    async def test_geo_lookup_rejects_problem_json_even_with_status_200(self):
        # A valid geocoding document served as problem+json must not resolve a location.
        reply = Reply(GEOCODED, mime=PROBLEM_MIME)
        calls = []
        session = Session([reply], calls)
        with self.assertRaisesRegex(ValueError, "QWeather location lookup is unavailable"):
            await resolve_qweather_location(session, self.by_name, self.credentials, NOW)
        self.assertEqual(reply.read_calls, 0)
        self.assertEqual(len(calls), 1)

    async def test_alert_port_stops_when_geocoding_returns_problem_json(self):
        reply = Reply(GEOCODED, mime=PROBLEM_MIME)
        calls = []
        port = QWeatherAlertPort(self.credentials, now=lambda: NOW)
        with patch("astrbot_host.qweather_alerts.aiohttp.ClientSession", return_value=Session([reply], calls)):
            with self.assertRaisesRegex(ValueError, "QWeather location lookup is unavailable"):
                await port.fetch(self.by_name)
        self.assertEqual(len(calls), 1)
        self.assertEqual(reply.read_calls, 0)

    async def test_normal_json_paths_still_succeed(self):
        replies = [Reply(GEOCODED), Reply(EMPTY_ALERTS)]
        calls = []
        port = QWeatherAlertPort(self.credentials, now=lambda: NOW)
        with patch("astrbot_host.qweather_alerts.aiohttp.ClientSession", return_value=Session(replies, calls)):
            observation = await port.fetch(self.by_name)
        self.assertEqual(observation.alerts, ())
        self.assertEqual(calls[1][0], f"https://{API_HOST}/weatheralert/v1/current/12.34/56.78")

        resolved = await resolve_qweather_location(Session([Reply(GEOCODED)], []), self.by_name,
                                                  self.credentials, NOW)
        self.assertEqual((resolved.latitude, resolved.longitude), (12.34, 56.78))

    async def test_stubs_without_content_type_attribute_keep_working(self):
        reply = Reply(GEOCODED, mime=None)
        resolved = await resolve_qweather_location(Session([reply], []), self.by_name,
                                                  self.credentials, NOW)
        self.assertEqual((resolved.latitude, resolved.longitude), (12.34, 56.78))
        self.assertFalse(hasattr(reply, "content_type"))


if __name__ == "__main__":
    unittest.main()
