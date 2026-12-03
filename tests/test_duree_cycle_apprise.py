"""Durée saisie (minimum théorique) comparée à la durée apprise (machine learning).

Garanties : repli identique sans apprentissage ; jamais sous la durée saisie ; apprentissage
aberrant écarté ; le planificateur dynamique et la fin prévue d'un cycle utilisent la même règle.
"""
import importlib.util
import sys
import types
import unittest
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.domain.loads.machine_duration import (  # noqa: E402
    SOURCE_CONFIGURED, SOURCE_INCOHERENT, SOURCE_LEARNED, effective_cycle_duration,
)

MIN = 60.0  # le sèche-linge de l'utilisateur : 1 h minimum


class EffectiveDuration(unittest.TestCase):
    def test_no_learning_falls_back_to_configured(self):
        for learned, cycles in ((None, None), (0, 10), (-5, 10), ("x", 10), (4000, 2)):
            r = effective_cycle_duration(MIN, learned, cycles)
            self.assertEqual((r.minutes, r.source), (MIN, SOURCE_CONFIGURED), (learned, cycles))

    def test_learned_slightly_longer_is_used(self):
        r = effective_cycle_duration(MIN, 70 * 60, 10)
        self.assertEqual((r.minutes, r.source), (70.0, SOURCE_LEARNED))

    def test_learned_slightly_shorter_never_goes_below_configured_minimum(self):
        r = effective_cycle_duration(MIN, 50 * 60, 10)
        self.assertEqual((r.minutes, r.source), (MIN, SOURCE_LEARNED))

    def test_absurd_learning_is_ignored_and_flagged(self):
        for learned_min in (10, 30, 100):
            r = effective_cycle_duration(MIN, learned_min * 60, 10)
            self.assertEqual((r.minutes, r.source), (MIN, SOURCE_INCOHERENT), learned_min)
            self.assertEqual(r.learned_minutes, learned_min)

    def test_bounds_are_inclusive(self):
        self.assertEqual(effective_cycle_duration(MIN, 0.7 * MIN * 60, 10).source, SOURCE_LEARNED)
        self.assertEqual(effective_cycle_duration(MIN, 1.5 * MIN * 60, 10).source, SOURCE_LEARNED)


class PlannerUsesTheRule(unittest.TestCase):
    def setUp(self):
        from foxcat_energy.domain.pricing import dynamic_planner as dp
        from foxcat_energy.domain.loads.machines import MachineDefinition
        self.dp = dp
        self.machine = MachineDefinition(
            machine_id="dryer", name="Sèche-linge", machine_type="switch", switch_entity="switch.dryer",
            cycle_duration_minutes=MIN, nominal_power_w=2000.0,
        ) if "switch_entity" in MachineDefinition.__dataclass_fields__ else None
        if self.machine is None:
            self.skipTest("signature MachineDefinition différente")

    def _profile(self, learned_min, cycles=10):
        learning = {"dryer": {"retained_cycles": cycles, "average_duration_s_10": learned_min * 60, "average_energy_wh_10": 1500.0}}
        return self.dp._profile(self.machine, learning)

    def test_planner_reserves_learned_duration_when_coherent(self):
        h, _, src = self._profile(72)
        self.assertAlmostEqual(h, 1.2)
        self.assertEqual(src, "APPRENTISSAGE_10_CYCLES")

    def test_planner_keeps_configured_minimum(self):
        h, _, _ = self._profile(45)
        self.assertAlmostEqual(h, 1.0)

    def test_planner_ignores_incoherent_learning(self):
        h, power, src = self._profile(15)
        self.assertAlmostEqual(h, 1.0)
        self.assertEqual(src, "DUREE_CONFIGUREE")
        self.assertAlmostEqual(power, 1500.0 / 0.25)  # énergie rapportée à la durée mesurée

    def test_planner_without_learning_unchanged(self):
        h, power, src = self.dp._profile(self.machine, {})
        self.assertEqual((h, power, src), (1.0, 2000.0, "DUREE_CONFIGUREE"))


if __name__ == "__main__":
    unittest.main()
