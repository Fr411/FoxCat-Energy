from __future__ import annotations

import sys
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

COMPONENT_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT_PATH)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.domain import weather_advice as wa  # noqa: E402

UTC = timezone.utc


def daylight(at: datetime) -> bool:
    return 8 <= at.hour < 17  # jour d'hiver : 9 heures


def forecast(start: datetime, hours: int, condition: str, **extra):
    return [
        {"datetime": (start + timedelta(hours=i)).isoformat(), "condition": condition, "temperature": 8.0, **extra}
        for i in range(hours)
    ]


def points(start: datetime, hours: int, condition: str, **extra):
    return wa.build_hour_points(forecast(start, hours, condition, **extra), is_daylight=daylight, tz=UTC)


NIGHT = datetime(2026, 11, 29, 22, 0, tzinfo=UTC)  # 22 h : on parle de demain
MORNING = datetime(2026, 11, 29, 6, 0, tzinfo=UTC)


class SunIndexTests(unittest.TestCase):
    def test_condition_and_cloud_coverage(self):
        self.assertEqual(wa.sun_index_for("sunny"), 1.0)
        self.assertLess(wa.sun_index_for("rainy"), 0.1)
        self.assertEqual(wa.sun_index_for("inconnue"), 0.0)
        # la nébulosité mesurée prime
        self.assertAlmostEqual(wa.sun_index_for("sunny", 50), 0.55)
        # mais la pluie plafonne l'indice même avec peu de nuages annoncés
        self.assertLessEqual(wa.sun_index_for("rainy", 10), 0.05)

    def test_night_hours_have_no_sun(self):
        pts = points(MORNING, 24, "sunny")
        night = [p for p in pts if not p.daylight]
        self.assertTrue(night)
        self.assertTrue(all(p.sun_index == 0.0 for p in night))

    def test_unreadable_entries_are_ignored(self):
        pts = wa.build_hour_points(
            [{"datetime": "pas une date", "condition": "sunny"}, "x", {"condition": "sunny"}],
            is_daylight=daylight,
        )
        self.assertEqual(pts, [])


class AdviceTests(unittest.TestCase):
    def advice(self, condition, *, kwh=6.0, missing=2.0, now=NIGHT, hours=60, **kw):
        pts = points(now, hours, condition)
        return wa.build_advice(
            now, pts, forecast_updated_at=now, solar_forecast_kwh=kwh, boiler_missing_kwh=missing, **kw
        )

    def test_night_targets_tomorrow(self):
        a = self.advice("sunny")
        self.assertTrue(a.available)
        self.assertEqual(a.target_day, date(2026, 11, 30))
        self.assertEqual(a.target_label, wa.SUN_SUNNY)

    def test_morning_targets_today(self):
        a = self.advice("sunny", now=MORNING)
        self.assertEqual(a.target_day, date(2026, 11, 29))

    def test_sunny_and_enough_production_waits_for_sun(self):
        a = self.advice("sunny", kwh=6.0, missing=2.0)
        self.assertEqual(a.boiler_code, wa.BOILER_WAIT_FOR_SUN)

    def test_sunny_but_winter_production_too_low_heats_at_night(self):
        # Cas réel de novembre : ciel dégagé mais 3 kWh pour 11 kWh à chauffer.
        a = self.advice("sunny", kwh=3.0, missing=11.0)
        self.assertEqual(a.boiler_code, wa.BOILER_HEAT_AT_NIGHT)
        self.assertIn("ne suffira pas", a.boiler_text)

    def test_overcast_heats_at_night(self):
        a = self.advice("cloudy", kwh=6.0, missing=2.0)
        self.assertEqual(a.target_label, wa.SUN_OVERCAST)
        self.assertEqual(a.boiler_code, wa.BOILER_HEAT_AT_NIGHT)

    def test_variable_gives_no_advice(self):
        a = self.advice("partlycloudy", kwh=6.0, missing=2.0)
        self.assertEqual(a.target_label, wa.SUN_VARIABLE)
        self.assertEqual(a.boiler_code, wa.BOILER_NO_ADVICE)

    def test_missing_energy_or_production_gives_no_boiler_advice(self):
        pts = points(NIGHT, 60, "sunny")
        a = wa.build_advice(NIGHT, pts, forecast_updated_at=NIGHT, solar_forecast_kwh=None, boiler_missing_kwh=2.0)
        self.assertEqual(a.boiler_code, wa.BOILER_NO_ADVICE)
        a = wa.build_advice(NIGHT, pts, forecast_updated_at=NIGHT, solar_forecast_kwh=6.0, boiler_missing_kwh=None)
        self.assertEqual(a.boiler_code, wa.BOILER_NO_ADVICE)

    def test_far_horizon_lowers_confidence_below_threshold(self):
        near = self.advice("sunny", now=MORNING)
        far = self.advice("sunny")
        self.assertGreater(near.confidence, far.confidence)
        strict = self.advice("sunny", min_confidence=95.0)
        self.assertEqual(strict.boiler_code, wa.BOILER_NO_ADVICE)

    def test_daily_only_forecast_is_capped(self):
        daily = [
            {"datetime": (NIGHT + timedelta(days=i)).replace(hour=0).isoformat(), "condition": "sunny", "temperature": 9.0, "templow": 3.0}
            for i in range(1, 4)
        ]
        pts = wa.build_day_points(daily, daylight_hours_of=lambda d: 9, tz=UTC)
        a = wa.build_advice(NIGHT, pts, daily_only=True, forecast_updated_at=NIGHT, solar_forecast_kwh=6.0, boiler_missing_kwh=2.0, day_hours=lambda d: 9)
        self.assertTrue(a.available)
        self.assertLessEqual(a.confidence, wa.DAILY_ONLY_MAX_CONFIDENCE)
        self.assertEqual(a.source_resolution, "JOUR")

    def test_no_forecast_or_stale_forecast_gives_no_advice(self):
        empty = wa.build_advice(NIGHT, [])
        self.assertFalse(empty.available)
        self.assertEqual(empty.boiler_code, wa.BOILER_NO_ADVICE)
        stale = wa.build_advice(NIGHT, points(NIGHT, 60, "sunny"), forecast_updated_at=NIGHT - timedelta(hours=5))
        self.assertFalse(stale.available)
        self.assertIn("trop ancienne", stale.reason)

    def test_machine_window_is_the_sunniest_three_hours(self):
        data = forecast(MORNING, 40, "cloudy")
        for item in data:
            at = datetime.fromisoformat(item["datetime"])
            if at.day == 30 and 11 <= at.hour <= 13:
                item["condition"] = "sunny"
        pts = wa.build_hour_points(data, is_daylight=daylight, tz=UTC)
        a = wa.build_advice(MORNING, pts, forecast_updated_at=MORNING)
        self.assertEqual(a.machines_code, wa.MACHINES_SOLAR_SLOT)
        self.assertEqual(a.machines_start, datetime(2026, 11, 30, 11, tzinfo=UTC))
        self.assertEqual(a.machines_end, datetime(2026, 11, 30, 14, tzinfo=UTC))

    def test_no_machine_window_when_sky_is_grey(self):
        a = self.advice("cloudy")
        self.assertEqual(a.machines_code, wa.MACHINES_NO_SLOT)

    def test_heating_advice(self):
        pts = wa.build_hour_points(
            [{**f, "temperature": -3.0} for f in forecast(NIGHT, 30, "sunny")], is_daylight=daylight, tz=UTC
        )
        a = wa.build_advice(NIGHT, pts, forecast_updated_at=NIGHT)
        self.assertEqual(a.heating_code, wa.HEATING_COLD)
        pts = wa.build_hour_points(
            [{**f, "temperature": 14.0} for f in forecast(NIGHT, 30, "sunny")], is_daylight=daylight, tz=UTC
        )
        a = wa.build_advice(NIGHT, pts, forecast_updated_at=NIGHT)
        self.assertEqual(a.heating_code, wa.HEATING_MILD_SUNNY)

    def test_hours_for_dashboard_are_limited_to_36h(self):
        a = self.advice("sunny")
        self.assertLessEqual(len(a.hours), 37)
        self.assertGreater(len(a.hours), 0)


class HoldTests(unittest.TestCase):
    def sunny(self):
        pts = points(NIGHT, 60, "sunny")
        return wa.build_advice(NIGHT, pts, forecast_updated_at=NIGHT, solar_forecast_kwh=6.0, boiler_missing_kwh=2.0)

    def hold(self, advice, **kw):
        params = dict(enabled=True, boiler_temp_c=40.0, floor_c=35.0, min_confidence=40.0)
        params.update(kw)
        return wa.should_hold_boiler_hc_start(advice, **params)

    def test_holds_only_when_everything_agrees(self):
        held, _ = self.hold(self.sunny())
        self.assertTrue(held)

    def test_default_off_never_holds(self):
        held, why = self.hold(self.sunny(), enabled=False)
        self.assertFalse(held)
        self.assertIn("désactivée", why)

    def test_floor_protects_comfort(self):
        held, why = self.hold(self.sunny(), boiler_temp_c=12.2)
        self.assertFalse(held)
        self.assertIn("plancher", why)

    def test_low_confidence_does_not_hold(self):
        held, _ = self.hold(self.sunny(), min_confidence=99.0)
        self.assertFalse(held)

    def test_no_advice_or_other_advice_does_not_hold(self):
        self.assertFalse(self.hold(None)[0])
        self.assertFalse(self.hold(wa.WeatherAdvice())[0])
        pts = points(NIGHT, 60, "cloudy")
        grey = wa.build_advice(NIGHT, pts, forecast_updated_at=NIGHT, solar_forecast_kwh=6.0, boiler_missing_kwh=2.0)
        self.assertFalse(self.hold(grey)[0])


class JournalTests(unittest.TestCase):
    def journal_with_history(self):
        journal = {}
        for i in range(10):
            day = date(2026, 11, 1) + timedelta(days=i)
            wa.record_prediction(journal, day, wa.SUN_SUNNY, 0.9)
            wa.settle_day(journal, day, 10.0)  # références : 10 kWh
        return journal

    def test_reference_needs_enough_days(self):
        journal = {}
        for i in range(3):
            day = date(2026, 11, 1) + timedelta(days=i)
            wa.record_prediction(journal, day, wa.SUN_SUNNY, 0.9)
            wa.settle_day(journal, day, 10.0)
        self.assertIsNone(wa.reference_kwh(journal))
        self.assertIsNone(wa.hit_rate(journal)["hit_pct"])

    def test_first_prediction_of_the_day_wins(self):
        journal = {}
        self.assertTrue(wa.record_prediction(journal, date(2026, 11, 1), wa.SUN_SUNNY, 0.9))
        self.assertFalse(wa.record_prediction(journal, date(2026, 11, 1), wa.SUN_OVERCAST, 0.1))
        self.assertEqual(journal["2026-11-01"]["predicted"], wa.SUN_SUNNY)
        self.assertFalse(wa.record_prediction(journal, date(2026, 11, 2), None, None))

    def test_settle_only_once_and_only_known_days(self):
        journal = {}
        self.assertFalse(wa.settle_day(journal, date(2026, 11, 1), 5.0))
        wa.record_prediction(journal, date(2026, 11, 1), wa.SUN_SUNNY, 0.9)
        self.assertTrue(wa.settle_day(journal, date(2026, 11, 1), 5.0))
        self.assertFalse(wa.settle_day(journal, date(2026, 11, 1), 9.0))
        self.assertEqual(journal["2026-11-01"]["pv_kwh"], 5.0)

    def test_classification(self):
        self.assertEqual(wa.classify_actual(9.0, 10.0), wa.SUN_SUNNY)
        self.assertEqual(wa.classify_actual(4.0, 10.0), wa.SUN_VARIABLE)
        self.assertEqual(wa.classify_actual(1.0, 10.0), wa.SUN_OVERCAST)
        self.assertEqual(wa.classify_actual(5.0, 0.0), wa.SUN_OVERCAST)

    def test_hit_rate_exact_and_within_one(self):
        journal = self.journal_with_history()
        # Prévu ensoleillé : 1 jour réel variable (ratio 0,4), 1 jour réel couvert (0,1).
        for day, predicted, actual in (
            (date(2026, 11, 11), wa.SUN_SUNNY, 4.0),
            (date(2026, 11, 12), wa.SUN_SUNNY, 1.0),
        ):
            wa.record_prediction(journal, day, predicted, 0.9)
            wa.settle_day(journal, day, actual)
        result = wa.hit_rate(journal, 30, today=date(2026, 11, 13))
        self.assertEqual(result["days_scored"], 12)
        self.assertEqual(result["hits"], 10)
        self.assertEqual(result["within_one"], 11)
        self.assertAlmostEqual(result["hit_pct"], 83.3, places=1)
        self.assertAlmostEqual(result["within_one_pct"], 91.7, places=1)

    def test_journal_is_bounded(self):
        journal = {}
        for i in range(wa.JOURNAL_MAX_DAYS + 20):
            wa.record_prediction(journal, date(2026, 1, 1) + timedelta(days=i), wa.SUN_SUNNY, 0.9)
        self.assertEqual(len(journal), wa.JOURNAL_MAX_DAYS)


if __name__ == "__main__":
    unittest.main()
