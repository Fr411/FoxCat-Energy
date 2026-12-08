"""Profil thermique appris du boiler : apprentissage passif, robuste, sans effet sur la régulation."""
import ast
import importlib.util
import sys
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.domain.engine import boiler_profile as bp  # noqa: E402

T0 = datetime(2026, 12, 1, 0, 0, 0)


class Sim:
    """Boiler simulé : chauffe linéaire, pertes linéaires, puisages à la demande."""

    def __init__(self, temp=40.0):
        self.l = bp.BoilerProfileLearner()
        self.t = T0
        self.temp = temp

    def step(self, seconds, *, heat_rate=0.0, loss=0.5, power=0.0, on=False, draw_c=0.0):
        for _ in range(int(seconds // 60)):
            self.t += timedelta(seconds=60)
            self.temp += (heat_rate if on else -loss) / 60.0 - draw_c / (seconds / 60.0)
            self.l.observe(now=self.t, temp_c=round(self.temp, 2), power_w=power, boiler_on=on)

    def heat(self, minutes, rate=10.0, power=2000.0):
        self.step(minutes * 60, heat_rate=rate, power=power, on=True)

    def rest(self, minutes, loss=0.5, draw_c=0.0):
        self.step(minutes * 60, loss=loss, draw_c=draw_c)


class HeatingRate(unittest.TestCase):
    def test_heating_rate_and_volume_are_learned(self):
        s = Sim(40.0)
        s.heat(60)          # 10 °C/h à 2000 W
        s.rest(5)           # ferme le segment
        v = s.l.view()
        self.assertEqual(v["heating_samples"], 1)
        self.assertAlmostEqual(v["heating_rate_c_h"], 10.0, delta=0.5)
        self.assertAlmostEqual(v["heating_rate_c_h_per_kw"], 5.0, delta=0.3)
        self.assertAlmostEqual(v["volume_l_effective"], 2000 / (1.163 * 10.0), delta=8)

    def test_short_or_weak_heating_is_ignored(self):
        s = Sim(40.0)
        s.heat(5)                       # < 10 min
        s.rest(5)
        s.heat(30, rate=2.0)            # gain < 2 °C... 1 °C seulement
        s.rest(5)
        self.assertEqual(s.l.view()["heating_samples"], 0)

    def test_heating_with_a_draw_is_ignored(self):
        s = Sim(40.0)
        s.step(1800, heat_rate=10.0, power=2000.0, on=True, draw_c=4.0)
        s.rest(5)
        self.assertEqual(s.l.view()["heating_samples"], 0)


class Losses(unittest.TestCase):
    def test_loss_rate_is_learned_after_settle_time(self):
        s = Sim(60.0)
        s.heat(30)
        s.rest(120, loss=0.6)
        s.heat(10)
        v = s.l.view()
        self.assertEqual(v["loss_samples"], 1)
        self.assertAlmostEqual(v["loss_c_h"], 0.6, delta=0.1)

    def test_rest_with_draw_is_not_a_loss(self):
        s = Sim(60.0)
        s.rest(60, loss=0.5, draw_c=5.0)
        s.heat(10)
        self.assertEqual(s.l.view()["loss_samples"], 0)

    def test_temperature_rise_at_rest_is_rejected(self):
        l = bp.BoilerProfileLearner()
        t = T0
        for i in range(70):
            t += timedelta(seconds=60)
            l.observe(now=t, temp_c=40.0 + i * 0.01, power_w=0.0, boiler_on=False)
        l.observe(now=t + timedelta(seconds=60), temp_c=41.0, power_w=2000.0, boiler_on=True)
        self.assertEqual(l.view()["loss_samples"], 0)


class Draws(unittest.TestCase):
    def test_draw_profile_by_hour(self):
        s = Sim(55.0)
        for day in range(3):
            s.step(7 * 3600, loss=0.0)                 # jusqu'à 07:00
            s.step(10 * 60, loss=0.0, draw_c=6.0)      # douche entre 07:00 et 07:10
            s.step(17 * 3600 - 10 * 60, loss=0.0)      # reste de la journée
            s.temp = 55.0
        v = s.l.view()
        self.assertGreaterEqual(v["draw_days"], 2)
        self.assertEqual(v["draw_peak_hour"], 7)
        self.assertGreater(v["draw_by_hour_c"][7], 3.0)
        self.assertEqual(v["draw_by_hour_c"][15], 0.0)
        self.assertGreaterEqual(v["draw_total_events"], 3)

    def test_slow_loss_is_not_a_draw(self):
        s = Sim(55.0)
        s.rest(600, loss=0.5)
        self.assertEqual(s.l.view()["draw_total_events"], 0)


class Robustness(unittest.TestCase):
    def test_invalid_or_missing_probe_never_learns(self):
        l = bp.BoilerProfileLearner()
        t = T0
        for bad in (None, "x", float("nan"), 0.0, -5.0, 250.0):
            t += timedelta(seconds=60)
            self.assertFalse(l.observe(now=t, temp_c=bad, power_w=2000.0, boiler_on=True))
        self.assertEqual(l.view()["state"], bp.STATE_NONE)

    def test_measurement_gap_cuts_the_segment(self):
        s = Sim(40.0)
        s.heat(20)
        s.t += timedelta(hours=2)       # trou : pas d'intégration inventée
        s.heat(1)
        s.rest(5)
        v = s.l.view()
        self.assertLessEqual(v["heating_samples"], 1)
        if v["heating_samples"]:
            self.assertAlmostEqual(v["heating_rate_c_h"], 10.0, delta=1.0)

    def test_dump_restore_roundtrip_and_garbage(self):
        s = Sim(40.0)
        s.heat(60)
        s.rest(120)
        s.heat(10)
        before = s.l.view()
        other = bp.BoilerProfileLearner()
        other.restore(s.l.dump())
        after = other.view()
        for key in ("heating_rate_c_h", "loss_c_h", "heating_samples", "loss_samples", "volume_l_effective"):
            self.assertEqual(before[key], after[key], key)
        for junk in (None, 5, "x", [], {"heat": "x", "rest": [1, 2], "draw_hist": {"3": ["a", -1, 2]}}):
            fresh = bp.BoilerProfileLearner()
            fresh.restore(junk)
            fresh.view()

    def test_state_progression(self):
        s = Sim(40.0)
        self.assertEqual(s.l.view()["state"], bp.STATE_NONE)
        s.heat(60)
        s.rest(5)
        self.assertEqual(s.l.view()["state"], bp.STATE_LEARNING)
        self.assertLess(s.l.view()["confidence_pct"], 100)
        for _ in range(bp.READY_SAMPLES):
            s.heat(60, rate=7.0)
            s.rest(120, loss=0.5)
        s.heat(2)
        self.assertEqual(s.l.view()["state"], bp.STATE_READY)

    def test_history_is_bounded(self):
        l = bp.BoilerProfileLearner()
        l._heat = [{"rate_c_h": 10.0, "per_kw": 5.0, "volume_l": 150.0}] * 500
        l.restore(l.dump())
        self.assertLessEqual(len(l.dump()["heat"]), bp.MAX_SEGMENTS)


class ObservationOnly(unittest.TestCase):
    def test_module_is_pure_and_changes_no_setting(self):
        source = (COMPONENT / "domain" / "engine" / "boiler_profile.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported = {
            (n.module or "") if isinstance(n, ast.ImportFrom) else a.name
            for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in getattr(n, "names", [None])
        }
        self.assertFalse([m for m in imported if m.startswith(("homeassistant", "foxcat_energy", "."))], imported)
        self.assertNotIn("settings", source.replace("réglage", ""))

    def test_failback_still_uses_the_configured_rates(self):
        from foxcat_energy.domain.engine.modes.common import cool_rate_c_per_h, heat_rate_c_per_h
        self.assertEqual(heat_rate_c_per_h({}), 10.0)
        self.assertEqual(cool_rate_c_per_h({}), 0.5)
        self.assertEqual(heat_rate_c_per_h({"boiler_heat_rate_c_per_h": 7}), 7.0)


if __name__ == "__main__":
    unittest.main()
