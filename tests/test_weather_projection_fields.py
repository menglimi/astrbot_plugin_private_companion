"""Regression tests for canonical English weather_projection_fields alongside WMO codes."""

from __future__ import annotations

from datetime import datetime, timezone
import unittest

from companion_v2.agenda.planning_config import WeatherLocation
from companion_v2.agenda.weather_material import planning_weather_material
from companion_v2.agenda.weather_tools import WeatherTools
from companion_v2.foundation.weather_codes import (
    normalize_weather_metadata,
    weather_projection_fields,
    wmo_adverse_level,
)
from companion_v2.proactive.external_materials import WeatherSnapshot


class WeatherProjectionFieldsTests(unittest.TestCase):
    def test_weather_projection_emits_wmo_weather_code_and_english_code(self):
        proj = weather_projection_fields(63)
        self.assertEqual(proj, {"weather_code": 63, "code": "rain", "adverse_level": 2})

        norm = normalize_weather_metadata({"condition": "中雨", "weather_code": 63})
        self.assertEqual(norm["weather_code"], 63)
        self.assertEqual(norm["code"], "rain")
        self.assertEqual(norm["condition_group"], "rain")

        self.assertIsNone(wmo_adverse_level(None))
        self.assertEqual(wmo_adverse_level(63), 2)

        now = datetime(2026, 12, 8, 4, 0, tzinfo=timezone.utc)
        snap = WeatherSnapshot(
            provider="open-meteo",
            location="Zurich",
            observed_at=now,
            temperature_c=4.5,
            condition="Light Snow",
            humidity_pct=78.0,
            wind_kph=12.0,
            alerts=(),
            weather_code=71,
        )
        self.assertEqual(snap.code, "snow")
        self.assertEqual(snap.adverse_level, 1)
        loc = WeatherLocation(name="Zurich", latitude=47.3769, longitude=8.5417)
        mat = planning_weather_material(snap, loc, now)
        self.assertIsNotNone(mat)
        self.assertEqual(mat["weather_code"], 71)
        self.assertEqual(mat["code"], "snow")
        self.assertTrue(WeatherTools._valid_material(mat))


if __name__ == "__main__":
    unittest.main()
