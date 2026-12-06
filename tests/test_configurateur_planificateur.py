"""Configurateur du programmateur dans la vue Planificateur des dashboards 1.9.0 (tablette et mobile).

Le dashboard ne calcule rien (LOI 2) : il lit les entités du moteur (heures, boutons) et l'attribut ``deferred`` du plan.
"""
import re
import unittest
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
VERSIONS = COMPONENT / "dashboard" / "versions"
ROLES = ("program_enabled", "program_ready_by", "program_start_after", "program_arm", "program_cancel")
MACHINES = ("washer", "dryer", "dishwasher")


class Configurateur(unittest.TestCase):
    def test_cartes_et_roles_dans_les_deux_dashboards(self):
        for name in ("dashboard_v1.9.0.yaml", "dashboard_mobile_v1.9.0.yaml"):
            text = (VERSIONS / name).read_text(encoding="utf-8")
            self.assertIn("Programmateur des machines", text, name)  # carte au thème des autres panneaux (1.7.715)
            self.assertIn("title: Réglages des planificateurs", text, name)  # carte existante conservée
            for machine in MACHINES:
                for role in ROLES:
                    self.assertIn(f"[[foxcat:machines.{machine}.{role}]]", text, (name, machine, role))
            self.assertIn("d.reason === 'PROGRAMME'", text, name)
            self.assertIn("name: Confirmer", text, name)
            self.assertIn("name: Annuler", text, name)
            self.assertIn("Terminée pour", text, name)
            self.assertIn("Pas de départ avant", text, name)
            self.assertIn("mdi:timer-cog-outline", text, name)
            self.assertNotIn("color: #", text.split("Programmateur des machines", 1)[1].split("Réglages des planificateurs", 1)[0].replace("color:#", ""), name)

    def test_roles_du_registre_correspondent_aux_entites(self):
        registry = (COMPONENT / "runtime" / "registry.py").read_text(encoding="utf-8")
        time_py = (COMPONENT / "time.py").read_text(encoding="utf-8")
        button_py = (COMPONENT / "button.py").read_text(encoding="utf-8")
        self.assertIn('f"machine_{safe_key}_programmateur_{field}"', time_py)
        self.assertIn('f"machine_{safe_key}_programmateur_armer"', button_py)
        self.assertIn('f"machine_{safe_key}_programmateur_annuler"', button_py)
        switch_py = (COMPONENT / "switch.py").read_text(encoding="utf-8")
        self.assertIn('f"machine_{safe_key}_programmateur_actif"', switch_py)
        for machine in MACHINES:
            for role, key in zip(ROLES, ("programmateur_actif", "programmateur_ready_by", "programmateur_start_after", "programmateur_armer", "programmateur_annuler")):
                self.assertIn(f'_native("machines.{machine}.{role}", "Machines", "machine_{machine}_{key}")', registry)

    def test_plan_expose_deferred(self):
        coordinator = (COMPONENT / "runtime" / "coordinator.py").read_text(encoding="utf-8")
        self.assertTrue(re.search(r'plan_entry\["deferred"\] = self\.machine_deferred_view', coordinator))


if __name__ == "__main__":
    unittest.main()
