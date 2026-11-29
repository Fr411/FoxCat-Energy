"""Corrections issues de l'audit croisé : réserve VA, sécurité boiler, unité des prix, changement d'heure."""
from __future__ import annotations

import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.domain.accounting.series import ConsumptionSeries  # noqa: E402
from foxcat_energy.domain.engine.boiler_limits import reconcile_boiler_temperatures  # noqa: E402
from foxcat_energy.domain.tariff.price_units import normalize_price  # noqa: E402
from foxcat_energy.domain.timeutil import add_real, elapsed_seconds  # noqa: E402
from foxcat_energy.trading.virtual_assets.config import config_from_settings  # noqa: E402
from foxcat_energy.trading.virtual_assets.ha import setup_virtual_assets  # noqa: E402

BRU = ZoneInfo("Europe/Brussels")


class ReserveTests(unittest.TestCase):
    def test_low_reserve_is_clamped_instead_of_failing(self):
        for reserve in (0, 5, 9):
            config = config_from_settings({"virtual_battery_reserve_soc_pct": reserve})
            self.assertEqual(config.battery.reserve_soc_pct, 10.0)

    def test_invalid_config_disables_module_instead_of_raising(self):
        runtime = setup_virtual_assets({"virtual_battery_capacity_kwh": -5})
        self.assertFalse(runtime.config.enabled)


class BoilerLimitsTests(unittest.TestCase):
    def test_boost_and_comfort_are_capped_under_safety(self):
        settings = {"boiler_temp_safety_c": 50.0, "boiler_temp_boost_c": 65.0, "boiler_temp_normal_c": 55.0}
        changed = reconcile_boiler_temperatures(settings)
        self.assertEqual(settings["boiler_temp_boost_c"], 48.0)
        self.assertEqual(settings["boiler_temp_normal_c"], 48.0)
        self.assertEqual(set(changed), {"boiler_temp_boost_c", "boiler_temp_normal_c"})
        self.assertEqual(settings["boiler_temp_safety_c"], 50.0)

    def test_default_values_are_untouched(self):
        settings = {"boiler_temp_safety_c": 68.0, "boiler_temp_boost_c": 65.0, "boiler_temp_normal_c": 45.0}
        self.assertEqual(reconcile_boiler_temperatures(settings), {})
        self.assertEqual(settings["boiler_temp_boost_c"], 65.0)


class PriceUnitTests(unittest.TestCase):
    def test_units_are_converted_to_eur_per_kwh(self):
        self.assertAlmostEqual(normalize_price(120.0, "€/MWh"), 0.12)
        self.assertAlmostEqual(normalize_price(12.0, "c€/kWh"), 0.12)
        self.assertAlmostEqual(normalize_price(12.0, "ct/kWh"), 0.12)
        self.assertAlmostEqual(normalize_price(0.12, "€/kWh"), 0.12)
        self.assertAlmostEqual(normalize_price(-0.05, None), -0.05)

    def test_implausible_or_invalid_values_are_refused(self):
        self.assertIsNone(normalize_price(120.0, "€/kWh"))
        self.assertIsNone(normalize_price(120.0, None))
        self.assertIsNone(normalize_price(float("inf"), "€/kWh"))
        self.assertIsNone(normalize_price(None, "€/kWh"))


class DstTests(unittest.TestCase):
    def test_elapsed_across_spring_forward_is_real_time(self):
        before = datetime(2027, 3, 28, 1, 59, 50, tzinfo=BRU)
        after = datetime(2027, 3, 28, 3, 0, 5, tzinfo=BRU)
        self.assertEqual((after - before).total_seconds(), 3615.0)  # piège de l'heure murale
        self.assertEqual(elapsed_seconds(after, before), 15.0)

    def test_add_real_hours_across_dst(self):
        start = datetime(2027, 3, 28, 1, 30, tzinfo=BRU)
        self.assertEqual(add_real(start, timedelta(hours=3)).hour, 5)

    def test_series_does_not_invent_energy_at_dst(self):
        series = ConsumptionSeries()
        frame = lambda t: SimpleNamespace(timestamp=t, valid=True, import_w=1000.0, export_w=0.0, pv_w=0.0, house_w=1000.0)  # noqa: E731
        series.process(frame(datetime(2027, 3, 28, 1, 59, 50, tzinfo=BRU)), {})
        series.process(frame(datetime(2027, 3, 28, 3, 0, 5, tzinfo=BRU)), {})
        total_kwh = sum(rec[0] for rec in series._slots.values())
        self.assertAlmostEqual(total_kwh, 1.0 * 15.0 / 3600.0, places=5)


if __name__ == "__main__":
    unittest.main()
