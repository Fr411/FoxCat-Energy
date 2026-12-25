"""Marche forcée du boiler : arrêt à la température de consigne, puis retour à l'EMS automatique."""
import asyncio
import importlib.util
import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
HAS_HOME_ASSISTANT = importlib.util.find_spec("homeassistant") is not None
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.domain.engine import runtime_rules as rules  # noqa: E402


class ForcedHeatingRuleTests(unittest.TestCase):
    def test_keeps_heating_below_setpoint(self):
        self.assertFalse(rules.forced_heating_done("FORCE_ON", 49.9, 50))

    def test_done_at_and_above_setpoint(self):
        self.assertTrue(rules.forced_heating_done("FORCE_ON", 50, 50))
        self.assertTrue(rules.forced_heating_done("FORCE_ON", 61.6, 50))

    def test_only_concerns_forced_start(self):
        for override in ("AUTO", "FORCE_OFF", None):
            self.assertFalse(rules.forced_heating_done(override, 70, 50))

    def test_missing_or_invalid_data_keeps_previous_behaviour(self):
        for temperature in (None, "unknown", float("nan")):
            self.assertFalse(rules.forced_heating_done("FORCE_ON", temperature, 50))
        for setpoint in (None, "", 0, float("nan")):
            self.assertFalse(rules.forced_heating_done("FORCE_ON", 60, setpoint))
        self.assertFalse(rules.forced_heating_done("FORCE_ON", 60, 50, probe_ok=False))


@unittest.skipUnless(HAS_HOME_ASSISTANT, "Home Assistant non installé")
class ForcedHeatingWiringTests(unittest.TestCase):
    def setUp(self):
        from foxcat_energy.runtime import coordinator as rc

        self.rc = rc
        C = self.C = rc.FoxCatEnergyCoordinator
        fake = self.fake = MagicMock()
        fake.config = {rc.CONF_BOILER_CLIMATE: "climate.boiler", rc.CONF_BOILER_TEMP_SENSOR: "sensor.boiler"}
        fake.settings = {
            "boiler_temp_normal_c": 50.0, "boiler_temp_safety_c": 65.0, "boiler_enabled": True,
            "device_boiler_enabled": True, "mode": "ECO", "boiler_override_max_h": 6,
        }
        fake.core_state = {
            "boiler_user_override": "FORCE_ON", "boiler_override_since": datetime.now(timezone.utc),
            "last_reason": "", "phase": rc.PHASE_ACQUISITION,
        }
        fake.load_shed_state = {"active": False}
        self.probe_valid, self.probe_blocked = True, False
        fake._numeric_valid = lambda _e: self.probe_valid
        fake._boiler_probe_blocked = lambda: self.probe_blocked
        fake.async_command_boiler = AsyncMock()
        fake._antilegionella_tick = AsyncMock()
        fake._watchdog = AsyncMock()
        fake._forced_heating_done = lambda o, s: C._forced_heating_done(fake, o, s)
        fake._stop_forced_heating_at_setpoint = lambda s: C._stop_forced_heating_at_setpoint(fake, s)
        self.climate = SimpleNamespace(state="heat", attributes={"temperature": 50.0})
        fake.hass.states.get = lambda _e: self.climate
        self.water(50.0)
        fake.snapshot = lambda: self.snap

    def water(self, temperature, on=True):
        self.snap = SimpleNamespace(
            boiler_temp_c=temperature, boiler_safety_temp_c=temperature, boiler_on=on, boiler_power_w=1800.0,
            valid=True, machine_active=False, grid_net_w=0.0, export_w=0.0, import_w=0.0, pv_w=0.0, house_w=0.0,
        )

    def frame(self):
        asyncio.run(self.C._core_process_frame(self.fake, self.snap))

    def assert_stopped(self):
        self.fake.async_command_boiler.assert_awaited_once()
        action, _reason, origin = self.fake.async_command_boiler.await_args.args
        self.assertEqual((action, origin), (self.rc.BOILER_STOP, "UTILISATEUR"))
        self.assertEqual(self.fake.core_state["boiler_user_override"], "AUTO")
        self.assertIsNone(self.fake.core_state["boiler_override_since"])

    def test_frame_stops_at_setpoint_and_returns_to_auto(self):
        self.frame()
        self.assert_stopped()

    def test_watchdog_stops_too(self):
        asyncio.run(self.C._async_core_watchdog(self.fake))
        self.assert_stopped()

    def test_stops_a_thermostat_left_in_heat(self):
        self.water(50.2, on=False)
        self.frame()
        self.assert_stopped()

    def test_nothing_sent_when_already_off(self):
        self.water(50.2, on=False)
        self.climate.state = "off"
        self.frame()
        self.fake.async_command_boiler.assert_not_awaited()
        self.assertEqual(self.fake.core_state["boiler_user_override"], "AUTO")

    def test_below_setpoint_forced_start_goes_on(self):
        self.water(49.0)
        self.frame()
        self.fake.async_command_boiler.assert_not_awaited()
        self.assertEqual(self.fake.core_state["boiler_user_override"], "FORCE_ON")

    def test_automatic_boost_above_setpoint_is_untouched(self):
        self.fake.core_state["boiler_user_override"] = "AUTO"
        self.water(58.0)
        self.frame()
        self.fake.async_command_boiler.assert_not_awaited()

    def test_unreadable_probe_does_not_trigger_the_rule(self):
        self.probe_valid = False
        self.assertFalse(asyncio.run(self.fake._stop_forced_heating_at_setpoint(self.snap)))
        self.assertEqual(self.fake.core_state["boiler_user_override"], "FORCE_ON")

    def test_forced_start_refused_when_water_is_already_hot(self):
        self.water(60.6, on=False)
        self.assertFalse(asyncio.run(self.C.async_user_boiler_override(self.fake, "FORCE_ON")))
        self.fake.async_command_boiler.assert_not_awaited()
        self.assertEqual(self.fake.core_state["boiler_user_override"], "AUTO")
        self.assertIn("consigne de 50.0", self.fake.core_state["last_reason"])

    def test_forced_start_accepted_below_setpoint(self):
        self.water(42.0, on=False)
        self.assertTrue(asyncio.run(self.C.async_user_boiler_override(self.fake, "FORCE_ON")))
        self.assertEqual(self.fake.async_command_boiler.await_args.args[0], self.rc.BOILER_HEAT_45)
        self.assertEqual(self.fake.core_state["boiler_user_override"], "FORCE_ON")


if __name__ == "__main__":
    unittest.main()
