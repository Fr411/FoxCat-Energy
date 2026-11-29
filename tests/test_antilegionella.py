"""Cycle anti-légionelle : 65 °C pendant 1 h au moins, uniquement en heures creuses."""
from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.const import DEFAULT_SETTINGS, NUMBER_DEFINITIONS, SWITCH_DEFINITIONS  # noqa: E402
from foxcat_energy.domain.engine import antilegionella as al  # noqa: E402

S = dict(DEFAULT_SETTINGS, antilegionella_enabled=True)


def run(settings, temps, *, hc=True, has_hc=True, start=1000.0, dt=30.0):
    state = None
    out = []
    for i, temp in enumerate(temps):
        state = al.step(state, now_ts=start + i * dt, settings=settings, temp_c=temp, in_offpeak=hc, has_offpeak=has_hc)
        out.append(state)
    return out


class StateMachineTests(unittest.TestCase):
    def test_defaults_and_entities_exist(self):
        self.assertFalse(DEFAULT_SETTINGS["antilegionella_enabled"])
        self.assertEqual(DEFAULT_SETTINGS["antilegionella_temp_c"], 65.0)
        self.assertGreaterEqual(DEFAULT_SETTINGS["antilegionella_hold_min"], 60.0)
        self.assertIn("antilegionella_enabled", SWITCH_DEFINITIONS)
        self.assertEqual(NUMBER_DEFINITIONS["antilegionella_hold_min"][1], 60)  # minimum de l'interface : 1 h

    def test_hold_can_never_be_set_under_one_hour(self):
        self.assertEqual(al.hold_minutes({"antilegionella_hold_min": 10}), 60.0)
        self.assertEqual(al.hold_minutes({"antilegionella_hold_min": 90}), 90.0)

    def test_disabled_does_nothing(self):
        out = run(dict(S, antilegionella_enabled=False), [40.0, 66.0])
        self.assertFalse(any(s["active"] for s in out))
        self.assertEqual(out[-1]["phase"], al.INACTIF)

    def test_nothing_happens_outside_off_peak(self):
        out = run(S, [40.0, 66.0], hc=False)
        self.assertEqual(out[-1]["phase"], al.ATTENTE_HC)
        self.assertFalse(out[-1]["active"])

    def test_contract_without_off_peak_is_refused(self):
        out = run(S, [40.0], has_hc=False)
        self.assertEqual(out[-1]["phase"], al.IMPOSSIBLE)
        self.assertFalse(out[-1]["active"])

    def test_safety_too_close_to_target_is_refused(self):
        out = run(dict(S, boiler_temp_safety_c=66.0), [40.0])
        self.assertEqual(out[-1]["phase"], al.IMPOSSIBLE)
        self.assertIn("Sécurité", out[-1]["reason"])

    def test_heats_then_holds_one_hour_then_finishes_and_disarms(self):
        temps = [45.0] * 3 + [65.0] * 120  # 120 pas de 30 s = 60 min à 65 °C
        out = run(S, temps)
        self.assertEqual(out[0]["phase"], al.CHAUFFE)
        self.assertTrue(out[0]["active"])
        self.assertEqual(out[10]["phase"], al.MAINTIEN)
        self.assertFalse(out[-2]["disarm"])
        self.assertEqual(out[-1]["phase"], al.TERMINE)
        self.assertTrue(out[-1]["disarm"])
        self.assertFalse(out[-1]["active"])

    def test_not_finished_before_one_hour(self):
        out = run(S, [65.0] * 100)  # 49,5 min
        self.assertTrue(out[-1]["active"])
        self.assertFalse(any(s["disarm"] for s in out))

    def test_leaving_off_peak_resets_the_hold(self):
        state = None
        for i in range(60):
            state = al.step(state, now_ts=1000 + i * 30, settings=S, temp_c=65.0, in_offpeak=True, has_offpeak=True)
        self.assertGreater(state["hold_s"], 0)
        state = al.step(state, now_ts=1000 + 60 * 30, settings=S, temp_c=65.0, in_offpeak=False, has_offpeak=True)
        self.assertEqual(state["hold_s"], 0.0)
        self.assertFalse(state["active"])

    def test_deep_cooling_restarts_the_hold(self):
        out = run(S, [65.0] * 40 + [55.0] + [65.0] * 3)
        self.assertLess(out[-1]["hold_s"], 120.0)

    def test_measurement_gap_does_not_count_as_hold(self):
        a = al.step(None, now_ts=0.0, settings=S, temp_c=65.0, in_offpeak=True, has_offpeak=True)
        b = al.step(a, now_ts=7200.0, settings=S, temp_c=65.0, in_offpeak=True, has_offpeak=True)
        self.assertLessEqual(b["hold_s"], al.MAX_STEP_S)
        self.assertFalse(b["disarm"])

    def test_missing_probe_suspends_the_cycle(self):
        out = run(S, [None])
        self.assertFalse(out[-1]["active"])


class PlannerEntryTests(unittest.TestCase):
    def test_programmed_in_next_off_peak_window(self):
        now = 1000
        plan = al.plan(None, now_ts=now, settings=S, temp_c=45.0, hc_ranges=[(5000, 5000 + 8 * 3600)], heat_rate_c_per_h=6.0)
        self.assertEqual(plan["status"], "PROGRAMME")
        self.assertEqual(plan["start_ts"], 5000)
        # 20 °C à 6 °C/h = 3 h 20 de chauffe + 1 h de maintien
        self.assertEqual(plan["end_ts"] - plan["start_ts"], int(20 / 6 * 3600 + 3600))
        self.assertEqual(plan["windows"], [[5000, 5000 + 8 * 3600]])

    def test_now_when_inside_window(self):
        plan = al.plan(None, now_ts=2000, settings=S, temp_c=60.0, hc_ranges=[(1000, 30000)], heat_rate_c_per_h=6.0)
        self.assertEqual(plan["status"], "MAINTENANT")
        self.assertEqual(plan["start_ts"], 2000)

    def test_short_window_is_flagged_and_truncated(self):
        plan = al.plan(None, now_ts=0, settings=S, temp_c=45.0, hc_ranges=[(100, 100 + 3600)], heat_rate_c_per_h=6.0)
        self.assertEqual(plan["end_ts"], 3700)
        self.assertIn("trop courte", plan["reason"])

    def test_not_armed_shows_nothing(self):
        plan = al.plan(None, now_ts=0, settings=dict(S, antilegionella_enabled=False), temp_c=45.0, hc_ranges=[(100, 9000)], heat_rate_c_per_h=6.0)
        self.assertEqual(plan["status"], "INACTIF")
        self.assertIsNone(plan["start_ts"])


if __name__ == "__main__":
    unittest.main()
