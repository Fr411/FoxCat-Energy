"""Pente de température (°C/h) : logique pure."""
import sys
import types
import unittest
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy import temperature_slope as ts  # noqa: E402

WINDOW = 1800.0


def fed(points):
    tracker = ts.SlopeTracker()
    for stamp, value in points:
        tracker.add(stamp, value, WINDOW)
    return tracker


class SlopeTests(unittest.TestCase):
    def test_rising_one_degree_per_hour(self) -> None:
        tracker = fed([(t, 20.0 + t / 3600.0) for t in range(0, 1801, 60)])
        self.assertAlmostEqual(tracker.slope_c_per_h(), 1.0, places=2)

    def test_falling_is_negative(self) -> None:
        tracker = fed([(t, 21.0 - 2 * t / 3600.0) for t in range(0, 1201, 60)])
        self.assertAlmostEqual(tracker.slope_c_per_h(), -2.0, places=2)

    def test_flat_is_zero(self) -> None:
        self.assertEqual(fed([(t, 20.5) for t in range(0, 1201, 60)]).slope_c_per_h(), 0.0)

    def test_no_slope_before_ten_minutes_or_three_samples(self) -> None:
        self.assertIsNone(fed([(0, 20.0), (300, 20.5), (590, 21.0)]).slope_c_per_h())
        self.assertIsNone(fed([(0, 20.0), (900, 21.0)]).slope_c_per_h())
        self.assertIsNone(ts.SlopeTracker().slope_c_per_h())

    def test_old_samples_leave_the_window(self) -> None:
        tracker = fed([(0, 10.0)] + [(t, 20.0) for t in range(3000, 4801, 60)])
        self.assertEqual(tracker.slope_c_per_h(), 0.0)

    def test_unreadable_and_out_of_order_samples_are_ignored(self) -> None:
        tracker = fed([(0, 20.0), (60, None), (120, float("nan")), (600, 20.5), (300, 99.0), (1200, 21.0)])
        self.assertEqual(len(tracker), 3)
        self.assertAlmostEqual(tracker.slope_c_per_h(), 3.0, places=2)  # +0,5 °C par 10 min

    def test_clear_forgets_history(self) -> None:
        tracker = fed([(t, 20.0) for t in range(0, 1201, 60)])
        tracker.clear()
        self.assertIsNone(tracker.slope_c_per_h())


class HelpersTests(unittest.TestCase):
    def test_mean_ignores_unavailable_sensors(self) -> None:
        self.assertEqual(ts.mean([20.0, None, 22.0, "x"]), 21.0)
        self.assertIsNone(ts.mean([None, None]))
        self.assertIsNone(ts.mean([]))

    def test_trend_bands(self) -> None:
        self.assertEqual(ts.trend(0.5), ts.TREND_UP)
        self.assertEqual(ts.trend(-0.5), ts.TREND_DOWN)
        self.assertEqual(ts.trend(0.1), ts.TREND_STABLE)
        self.assertIsNone(ts.trend(None))

    def test_entity_ids_from_accepts_text_or_list(self) -> None:
        self.assertEqual(ts.entity_ids_from(" sensor.a "), ["sensor.a"])
        self.assertEqual(ts.entity_ids_from(["sensor.a", "", None, "sensor.a", "sensor.b"]), ["sensor.a", "sensor.b"])
        self.assertEqual(ts.entity_ids_from(""), [])
        self.assertEqual(ts.entity_ids_from(None), [])

    def test_config_settings_override_config_and_window_is_bounded(self) -> None:
        cfg = ts.SlopeConfig.from_settings(
            {"slope_window_min": 500},
            {"slope_salon_sensor": "sensor.salon", "slope_house_sensors": ["sensor.a", "sensor.b"], "slope_window_min": 20},
        )
        self.assertEqual(cfg.salon_sensor, "sensor.salon")
        self.assertEqual(cfg.house_sensors, ("sensor.a", "sensor.b"))
        self.assertEqual(cfg.window_s, 120 * 60.0)

    def test_defaults_when_nothing_is_configured(self) -> None:
        cfg = ts.SlopeConfig.from_settings({}, {})
        self.assertEqual((cfg.salon_sensor, cfg.house_sensors, cfg.window_s), ("", (), 1800.0))


if __name__ == "__main__":
    unittest.main()
