"""Boiler en heures creuses pendant un cycle machine protégé : plus coupé tant que les limites de puissance tiennent."""
from __future__ import annotations

import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.domain.engine.load_guard import (  # noqa: E402
    hc_parallel_headroom_ok,
    protected_cycle_boiler_allowed,
    protected_cycle_boiler_allowed_stable,
)
from foxcat_energy.domain.engine.models import EnergySnapshot  # noqa: E402

SETTINGS = {"boiler_power_w": 1700.0, "planner_max_parallel_power_w": 5000.0, "planner_grid_import_limit_w": 5000.0}


def snap(**kw) -> EnergySnapshot:
    base = dict(
        timestamp=datetime(2026, 11, 29, 14, 58, tzinfo=timezone.utc), pv_w=300.0, house_w=1800.0, export_w=0.0,
        import_w=1500.0, grid_net_w=-1500.0, boiler_temp_c=26.0, boiler_safety_temp_c=26.0, boiler_power_w=0.0,
        inverter_power_w=0.0, boiler_on=False, boiler_setpoint_c=0.0, machine_active=True,
    )
    base.update(kw)
    return EnergySnapshot(**base)


class BoilerHcParallelTests(unittest.TestCase):
    def test_sans_option_le_cycle_machine_bloque_le_boiler(self) -> None:
        self.assertFalse(protected_cycle_boiler_allowed(snap(), SETTINGS))

    def test_en_hc_le_boiler_chauffe_en_parallele_si_les_limites_tiennent(self) -> None:
        self.assertTrue(protected_cycle_boiler_allowed(snap(), SETTINGS, hc_parallel=True))

    def test_limite_de_puissance_totale_respectee(self) -> None:
        # 3500 W de maison + 1700 W de boiler > 5000 W : refusé même en HC.
        self.assertFalse(protected_cycle_boiler_allowed(snap(house_w=3500.0), SETTINGS, hc_parallel=True))

    def test_limite_d_import_respectee(self) -> None:
        self.assertFalse(protected_cycle_boiler_allowed(snap(import_w=3500.0), SETTINGS, hc_parallel=True))

    def test_boiler_deja_allume_deja_compte_dans_les_mesures(self) -> None:
        # Boiler en marche : 3500 W de maison l'incluent déjà, on ne le recompte pas.
        s = snap(house_w=3500.0, import_w=3400.0, boiler_on=True, boiler_power_w=1700.0, grid_net_w=-3400.0)
        self.assertTrue(hc_parallel_headroom_ok(s, SETTINGS))
        self.assertTrue(protected_cycle_boiler_allowed(s, SETTINGS, hc_parallel=True))

    def test_sans_cycle_machine_rien_ne_change(self) -> None:
        self.assertTrue(protected_cycle_boiler_allowed(snap(machine_active=False), SETTINGS))

    def test_garde_a_deux_trames(self) -> None:
        self.assertTrue(protected_cycle_boiler_allowed_stable(snap(), snap(), SETTINGS, hc_parallel=True))
        self.assertFalse(protected_cycle_boiler_allowed_stable(snap(), snap(), SETTINGS))
        # Cycle apparu entre T0 et maintenant : on attend une nouvelle acquisition.
        self.assertFalse(protected_cycle_boiler_allowed_stable(snap(), snap(machine_active=False), SETTINGS, hc_parallel=True))


if __name__ == "__main__":
    unittest.main()
