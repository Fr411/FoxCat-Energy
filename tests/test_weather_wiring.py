"""Conseil météo : branchement du coordinateur, du boiler et des capteurs.

Garanties vérifiées :
- le conseil ne change rien au moteur tant que l'option de report est coupée (défaut) ;
- le report ne s'applique que dans les limites prévues (confiance, plancher, tarif non dynamique) ;
- aucun module de décision n'importe le module météo ;
- les capteurs publient « Conseil, non appliqué ».
"""
import asyncio
import importlib.util
import re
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

from foxcat_energy.const import BOILER_HEAT_45, BOILER_NONE, DEFAULT_SETTINGS, MODE_ECO, TARIFF_TOU  # noqa: E402
from foxcat_energy.domain import weather_advice as wa  # noqa: E402
from foxcat_energy.domain.engine.models import EnergySnapshot  # noqa: E402
from foxcat_energy.domain.engine.modes.common import hc_grid_start_allowed  # noqa: E402
from foxcat_energy.domain.engine.modes.eco import evaluate_eco  # noqa: E402

UTC = timezone.utc
NIGHT = datetime(2026, 11, 29, 22, 0, tzinfo=UTC)


def snap(temp):
    return EnergySnapshot(
        timestamp=datetime(2026, 1, 1, tzinfo=UTC), pv_w=0, house_w=300, export_w=0,
        import_w=300, grid_net_w=-300, boiler_temp_c=temp, boiler_safety_temp_c=temp,
        boiler_power_w=1800, inverter_power_w=4000, boiler_on=False, boiler_setpoint_c=45,
        machine_active=False,
    )


def sunny_advice(kwh=6.0, missing=2.0):
    data = [
        {"datetime": (NIGHT + timedelta(hours=i)).isoformat(), "condition": "sunny", "temperature": 8.0}
        for i in range(60)
    ]
    points = wa.build_hour_points(data, is_daylight=lambda at: 8 <= at.hour < 17, tz=UTC)
    return wa.build_advice(NIGHT, points, forecast_updated_at=NIGHT, solar_forecast_kwh=kwh, boiler_missing_kwh=missing)


class BoilerEngineTests(unittest.TestCase):
    """Le report passe par ``hc_grid_start_allowed`` et nulle part ailleurs."""

    def settings(self, **kw):
        s = dict(DEFAULT_SETTINGS)
        s.update(mode=MODE_ECO, tariff_regime=TARIFF_TOU, **kw)
        return s

    def at(self, h, m=0):
        return datetime(2026, 1, 1, h, m)

    def test_without_the_flag_nothing_changes(self):
        # Température 38 °C sous le seuil de reprise 43 °C, 06 h 30 : le failback est atteint.
        s = self.settings(boiler_hc_wait_failback=True)
        self.assertTrue(hc_grid_start_allowed(snap(38.0), s, self.at(6, 30)))
        s["weather_hold_active"] = False
        self.assertTrue(hc_grid_start_allowed(snap(38.0), s, self.at(6, 30)))

    def test_flag_blocks_the_grid_start_even_at_failback(self):
        s = self.settings(boiler_hc_wait_failback=True, weather_hold_active=True)
        self.assertFalse(hc_grid_start_allowed(snap(38.0), s, self.at(6, 30)))
        s = self.settings(boiler_hc_wait_failback=False, weather_hold_active=True)
        self.assertFalse(hc_grid_start_allowed(snap(38.0), s, self.at(23, 0)))

    def test_eco_waits_instead_of_heating_on_the_grid(self):
        base = dict(boiler_hc_wait_failback=True, boiler_allow_hc=True)
        t0 = snap(38.0)
        normal = evaluate_eco(snap(38.0), t0, self.settings(**base), self.at(6, 30), 999999.0, BOILER_NONE)
        self.assertEqual(normal.action, BOILER_HEAT_45)
        held = evaluate_eco(snap(38.0), t0, self.settings(weather_hold_active=True, **base), self.at(6, 30), 999999.0, BOILER_NONE)
        self.assertEqual(held.action, BOILER_NONE)

    def test_the_flag_never_touches_safety_or_a_running_boiler(self):
        from foxcat_energy.const import BOILER_STOP
        s = self.settings(weather_hold_active=True, boiler_allow_hc=True)
        hot = evaluate_eco(snap(70.0), snap(70.0), s, self.at(6, 30), 999999.0, BOILER_NONE)
        self.assertEqual(hot.action, BOILER_STOP)


class IsolationTests(unittest.TestCase):
    def test_no_decision_module_reads_the_weather_advice(self):
        """Le conseil reste consultatif : seul le coordinateur et les capteurs l'importent."""
        allowed = {"runtime/coordinator.py", "sensor.py", "domain/weather_advice.py"}
        offenders = []
        for path in COMPONENT.rglob("*.py"):
            rel = path.relative_to(COMPONENT).as_posix()
            if rel in allowed or "dashboard/" in rel:
                continue
            if re.search(r"import weather_advice|weather_advice import|\.weather_advice\b|weather_logic", path.read_text(encoding="utf-8")):
                offenders.append(rel)
        self.assertEqual(offenders, [])

    def test_hold_is_off_by_default(self):
        self.assertFalse(DEFAULT_SETTINGS["weather_boiler_hold_enabled"])
        self.assertTrue(DEFAULT_SETTINGS["weather_advice_enabled"])


@unittest.skipUnless(HAS_HOME_ASSISTANT, "Home Assistant non installé")
class CoordinatorWiringTests(unittest.TestCase):
    def setUp(self):
        from foxcat_energy.runtime import coordinator as rc

        self.rc = rc
        fake = MagicMock()
        fake.settings = dict(DEFAULT_SETTINGS)
        fake.settings.update(weather_boiler_hold_enabled=True, tariff_regime=TARIFF_TOU)
        fake.config = {}
        fake.weather_advice = sunny_advice()
        fake.weather_journal = {}
        fake.weather_hold_state = {}
        fake._weather_cache = None
        fake._async_save = AsyncMock()
        fake._build_data = MagicMock(return_value={})
        fake._boiler_thermal_view = MagicMock(return_value={"energy_missing_kwh": 2.0})
        fake._optional_float_state = lambda e: rc.FoxCatEnergyCoordinator._optional_float_state(fake, e)
        fake._forecast_kwh = lambda e: rc.FoxCatEnergyCoordinator._forecast_kwh(fake, e)
        fake._daylight_hours = lambda d: 9
        fake._weather_points = lambda items, daily: rc.FoxCatEnergyCoordinator._weather_points(fake, items, daily)
        fake._async_fetch_weather_forecast = lambda e: rc.FoxCatEnergyCoordinator._async_fetch_weather_forecast(fake, e)
        self.fake = fake

    def hold(self, temp=40.0, now=NIGHT):
        with patch.object(self.rc.dt_util, "now", return_value=now):
            return self.rc.FoxCatEnergyCoordinator._weather_hold(self.fake, snap(temp))

    def test_hold_applies_when_everything_agrees(self):
        self.assertTrue(self.hold())
        self.assertTrue(self.fake.weather_hold_state["active"])

    def test_option_off_never_holds(self):
        self.fake.settings["weather_boiler_hold_enabled"] = False
        self.assertFalse(self.hold())

    def test_floor_stops_the_hold(self):
        self.assertFalse(self.hold(temp=12.2))

    def test_dynamic_tariff_ignores_the_hold(self):
        self.fake.settings["tariff_regime"] = "Dynamique"
        with patch.object(self.rc, "tariff_dimensions", return_value=SimpleNamespace(dynamic=True)):
            self.assertFalse(self.hold())
        self.assertIn("dynamique", self.fake.weather_hold_state["reason"].lower())

    def test_stale_advice_is_ignored(self):
        self.assertFalse(self.hold(now=NIGHT + timedelta(hours=2)))

    def test_refresh_without_entity_gives_no_advice(self):
        asyncio.run(self.rc.FoxCatEnergyCoordinator.async_refresh_weather(self.fake))
        self.assertFalse(self.fake.weather_advice.available)
        self.assertIn("Aucune entité", self.fake.weather_advice.reason)

    def test_refresh_reads_the_forecast_and_records_the_morning_prediction(self):
        morning = datetime(2026, 11, 29, 6, 0, tzinfo=UTC)
        self.fake.config = {"weather_entity": "weather.maison"}
        items = [
            {"datetime": (morning + timedelta(hours=i)).isoformat(), "condition": "sunny", "temperature": 9.0}
            for i in range(48)
        ]
        calls = []

        async def fake_call(domain, service, data, blocking=False, return_response=False):
            calls.append((domain, service, data["type"]))
            return {"weather.maison": {"forecast": items}}

        self.fake.hass.services.async_call = fake_call
        rise = lambda hass, event, day: datetime(day.year, day.month, day.day, 8 if event == "sunrise" else 17, tzinfo=UTC)
        with patch.object(self.rc.dt_util, "now", return_value=morning), \
                patch.object(self.rc.sun_helper, "get_astral_event_date", side_effect=rise), \
                patch.object(self.rc.dt_util, "as_local", side_effect=lambda d: d):
            asyncio.run(self.rc.FoxCatEnergyCoordinator.async_refresh_weather(self.fake, force=True))
        self.assertEqual(calls[0], ("weather", "get_forecasts", "hourly"))
        self.assertTrue(self.fake.weather_advice.available)
        self.assertEqual(self.fake.weather_advice.target_label, wa.SUN_SUNNY)
        self.assertIn("2026-11-29", self.fake.weather_journal)
        self.assertEqual(self.fake.weather_journal["2026-11-29"]["predicted"], wa.SUN_SUNNY)

    def test_forecast_failure_keeps_the_engine_running(self):
        self.fake.config = {"weather_entity": "weather.maison"}

        async def boom(*args, **kwargs):
            raise RuntimeError("entité indisponible")

        self.fake.hass.services.async_call = boom
        with patch.object(self.rc.dt_util, "now", return_value=NIGHT):
            asyncio.run(self.rc.FoxCatEnergyCoordinator.async_refresh_weather(self.fake, force=True))
        self.assertFalse(self.fake.weather_advice.available)

    def test_settle_writes_the_real_production(self):
        self.fake.weather_journal = {"2026-11-29": {"predicted": wa.SUN_SUNNY, "index": 0.9}}
        self.fake.accounting.view.return_value = {"today": {"pv_kwh": 4.2}}
        with patch.object(self.rc.dt_util, "now", return_value=datetime(2026, 11, 29, 23, 57, tzinfo=UTC)):
            asyncio.run(self.rc.FoxCatEnergyCoordinator._async_settle_weather_journal(self.fake))
        self.assertEqual(self.fake.weather_journal["2026-11-29"]["pv_kwh"], 4.2)

    def test_wh_sensor_is_converted_to_kwh(self):
        self.fake.hass.states.get = lambda e: SimpleNamespace(state="3500", attributes={"unit_of_measurement": "Wh"})
        self.assertEqual(self.rc.FoxCatEnergyCoordinator._forecast_kwh(self.fake, "sensor.x"), 3.5)


@unittest.skipUnless(HAS_HOME_ASSISTANT, "Home Assistant non installé")
class SensorPublicationTests(unittest.TestCase):
    def data(self):
        advice = sunny_advice()
        return {"weather": {
            "entity": "weather.maison", "advice": advice,
            "hold": {"active": True, "reason": "test"},
            "reliability": {"hit_pct": None, "days_scored": 0, "hits": 0, "within_one": 0, "within_one_pct": None, "reference_kwh": None},
        }}

    def test_every_weather_sensor_says_it_is_not_applied(self):
        from foxcat_energy import sensor as sn

        d = self.data()
        d["weather"]["hold"] = {"active": False, "reason": "test"}
        for fn in (sn._weather_day_attributes, sn._weather_boiler_attributes, sn._weather_machines_attributes, sn._weather_heating_attributes):
            self.assertEqual(fn(d)["statut"], "Conseil, non appliqué")

    def test_boiler_sensor_admits_when_the_hold_is_applied(self):
        from foxcat_energy import sensor as sn

        attrs = sn._weather_boiler_attributes(self.data())  # report actif
        self.assertTrue(attrs["report_actif"])
        self.assertIn("appliqué : report", attrs["statut"])

    def test_hours_curve_is_compact_and_complete(self):
        from foxcat_energy import sensor as sn

        attrs = sn._weather_day_attributes(self.data())
        self.assertTrue(attrs["heures"])
        self.assertEqual(set(attrs["heures"][0]), {"t", "s", "j", "c", "T"})
        self.assertLess(len(str(attrs["heures"])), 8000)

    def test_reliability_is_learning_until_enough_days(self):
        from foxcat_energy import sensor as sn

        self.assertEqual(sn._weather_reliability_state(self.data()), "En apprentissage")

    def test_sensor_keys_are_unique_and_registered(self):
        text = (COMPONENT / "sensor.py").read_text(encoding="utf-8")
        keys = re.findall(r'FoxCatValueSensor\(c, "(meteo_[a-z_]+)"', text)
        self.assertEqual(sorted(keys), sorted({
            "meteo_conseil_jour", "meteo_conseil_boiler", "meteo_conseil_machines",
            "meteo_conseil_chauffage", "meteo_fiabilite",
        }))


if __name__ == "__main__":
    unittest.main()
