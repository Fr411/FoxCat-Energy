"""Anti-légionelle et prix : branchement du coordinateur (nécessite Home Assistant)."""
import asyncio
import importlib.util
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
HAS_HOME_ASSISTANT = importlib.util.find_spec("homeassistant") is not None
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.const import DEFAULT_SETTINGS  # noqa: E402
from foxcat_energy.domain.engine import antilegionella as al  # noqa: E402

UTC = timezone.utc


@unittest.skipUnless(HAS_HOME_ASSISTANT, "Home Assistant non installé")
class WiringTests(unittest.TestCase):
    def setUp(self):
        from foxcat_energy.runtime import coordinator as rc

        self.rc = rc
        fake = MagicMock()
        fake.settings = dict(DEFAULT_SETTINGS, antilegionella_enabled=True, regulation_active=True, mode="Éco")
        fake._al_state = al.initial_state()
        fake._al_last_done = None
        fake._boiler_probe_blocked = lambda: False
        fake._async_save = AsyncMock()

        async def set_setting(key, value):
            fake.settings[key] = value

        fake.async_set_setting = set_setting
        fake._price_unit_warned = set()
        self.fake = fake

    def snap(self, temp):
        return SimpleNamespace(valid=True, boiler_temp_c=temp)

    def tick(self, temp, when):
        dims = SimpleNamespace(structure=self.rc.TARIFF_STRUCTURE_TOU, dynamic=False)
        with patch.object(self.rc, "tariff_dimensions", return_value=dims), \
                patch.object(self.rc.dt_util, "now", return_value=when):
            asyncio.run(self.rc.FoxCatEnergyCoordinator._antilegionella_tick(self.fake, self.snap(temp)))

    def test_setpoint_is_raised_only_during_an_active_cycle(self):
        self.fake.settings["boiler_temp_boost_c"] = 60.0
        boost = lambda: self.rc.FoxCatEnergyCoordinator._boost_setpoint(self.fake)  # noqa: E731
        self.assertEqual(boost(), 60.0)
        self.fake._al_state = {**al.initial_state(), "active": True}
        self.assertEqual(boost(), 65.0)

    def test_cycle_runs_in_off_peak_and_disarms_itself_after_the_hold(self):
        night = datetime(2026, 11, 29, 23, 0, tzinfo=UTC)  # HC (HP 07-22 par défaut)
        for i in range(125):
            self.tick(65.0, night + timedelta(seconds=30 * i))
        self.assertFalse(self.fake.settings["antilegionella_enabled"])
        self.assertIsNotNone(self.fake._al_last_done)

    def test_manual_mode_suspends_the_cycle(self):
        self.fake.settings["mode"] = "Manuel"
        self.tick(50.0, datetime(2026, 11, 29, 23, 0, tzinfo=UTC))
        self.assertFalse(self.fake._al_state["active"])

    def test_price_in_mwh_is_converted_and_absurd_price_refused(self):
        read = lambda raw, unit: self._read_price(raw, unit)  # noqa: E731
        self.assertAlmostEqual(read("120", "€/MWh"), 0.12)
        self.assertIsNone(read("120", "€/kWh"))

    def _read_price(self, raw, unit):
        state = SimpleNamespace(state=raw, attributes={"unit_of_measurement": unit})
        self.fake.hass.states.get = lambda e: state
        self.fake._optional_float_state = lambda e: self.rc.FoxCatEnergyCoordinator._optional_float_state(self.fake, e)
        return self.rc.FoxCatEnergyCoordinator._price_float_state(self.fake, "sensor.prix")

    def test_negative_equals_revenue_flips_the_export_sign(self):
        self.fake.config = {self.rc.CONF_DYNAMIC_EXPORT_SIGN_CONVENTION: "negatif"}
        self.assertEqual(self.rc.FoxCatEnergyCoordinator._export_sign_factor(self.fake, "sensor.x"), -1.0)
        self.fake.config = {}
        self.assertEqual(self.rc.FoxCatEnergyCoordinator._export_sign_factor(self.fake, "sensor.x"), 1.0)


if __name__ == "__main__":
    unittest.main()
