"""Liste automatique des appareils et choix d'affichage (dashboards 1.9.2)."""
import importlib
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "custom_components" / "foxcat_energy"
VERSIONS = PKG / "dashboard" / "versions"

if "foxcat_energy" not in sys.modules:
    package = types.ModuleType("foxcat_energy")
    package.__path__ = [str(PKG)]
    sys.modules["foxcat_energy"] = package
inventory = importlib.import_module("foxcat_energy.inventory")


def machine(mid, name, sensor="sensor.x"):
    return types.SimpleNamespace(machine_id=mid, name=name, power_sensor=sensor)


class InventoryTests(unittest.TestCase):
    def test_added_appliance_appears_and_unmeasured_one_does_not(self):
        rows = inventory.appliance_inventory(
            [machine("abc", "Sèche-serviette"), machine("def", "Sans mesure", "")],
            {"abc": {"energy_kwh": 0.8, "cost_eur": 0.21}},
        )
        names = [row["name"] for row in rows]
        self.assertIn("Sèche-serviette", names)
        self.assertNotIn("Sans mesure", names)
        self.assertEqual(rows[-1]["energy_kwh"], 0.8)
        self.assertEqual(rows[-1]["cost_eur"], 0.21)

    def test_builtin_machine_is_not_listed_twice(self):
        ids = [i for i, _ in inventory.appliance_definitions([machine("washer", "Lave-linge")])]
        self.assertEqual(ids.count("washer"), 1)

    def test_everything_is_shown_unless_explicitly_unchecked(self):
        for key in inventory.DISPLAY_KEYS:
            self.assertTrue(inventory.displayed({}, key))
            self.assertTrue(inventory.displayed({key: None}, key))
            self.assertFalse(inventory.displayed({key: False}, key))

    def test_grid_and_protections_cannot_be_hidden(self):
        self.assertEqual(
            set(inventory.DISPLAY_KEYS),
            {"display_solar", "display_battery", "display_vehicle", "display_machines"},
        )

    def test_display_choices_never_reach_the_regulation(self):
        allowed = {"inventory.py", "binary_sensor.py", "config_flow.py"}
        for path in PKG.rglob("*.py"):
            if "dashboard" in path.parts or path.name in allowed or path.name == "registry.py":
                continue
            text = path.read_text(encoding="utf-8")
            for key in inventory.DISPLAY_KEYS:
                self.assertNotIn(key, text, path.name)

    def test_both_dashboards_list_appliances(self):
        for name in ("dashboard_v1.9.2.yaml", "dashboard_mobile_v1.9.2.yaml"):
            text = (VERSIONS / name).read_text(encoding="utf-8")
            self.assertIn("[[foxcat:diagnostic.appliances]]", text, name)
            self.assertIn("[[foxcat:diagnostic.display_machines]]", text, name)


if __name__ == "__main__":
    unittest.main()
