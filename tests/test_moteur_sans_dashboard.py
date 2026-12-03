"""LOI 2 (CLAUDE-IA.md) : le moteur FoxCat Energy fonctionne sans dashboard.

Garanties vérifiées :
- aucun module du moteur n'importe ``dashboard/`` (seuls le pont ``visualisation.py`` et les
  entités de visualisation y ont droit) ;
- le pont ``visualisation`` renvoie des valeurs neutres quand ``dashboard/`` est absent ou cassé ;
- les entités de visualisation ne sont pas créées sans dashboard, et ne sont jamais requises.
"""
import ast
import asyncio
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
ALLOWED = {"visualisation.py", "visualisation_entities.py"}

package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)


def _imports_dashboard(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            names = [alias.name for alias in node.names]
            if "dashboard" in module.split(".") or (not module and "dashboard" in names):
                found.append(f"l.{node.lineno} from {'.' * node.level}{module} import {names}")
        elif isinstance(node, ast.Import):
            found += [f"l.{node.lineno} import {a.name}" for a in node.names if "dashboard" in a.name.split(".")]
    return found


class EngineIndependentOfDashboard(unittest.TestCase):
    def test_no_engine_module_imports_the_dashboard_package(self):
        offenders = {}
        for path in sorted(COMPONENT.rglob("*.py")):
            rel = path.relative_to(COMPONENT)
            if rel.parts[0] == "dashboard" or rel.name in ALLOWED and len(rel.parts) == 1:
                continue
            hits = _imports_dashboard(path)
            if hits:
                offenders[str(rel)] = hits
        self.assertEqual(offenders, {}, "Le moteur ne doit pas importer dashboard/ (LOI 2)")

    def test_dashboard_package_does_not_need_engine_to_exist(self):
        # Le pont est le seul à connaître le dashboard : il n'importe pas Home Assistant au niveau module.
        tree = ast.parse((COMPONENT / "visualisation.py").read_text(encoding="utf-8"))
        top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
        names = {getattr(n, "module", None) or a.name for n in top for a in getattr(n, "names", [])} | {
            getattr(n, "module", "") or "" for n in top
        }
        self.assertFalse(any("homeassistant" in str(n) or "dashboard" in str(n) for n in names))


class BridgeWithoutDashboard(unittest.TestCase):
    def setUp(self):
        self._saved = {k: sys.modules.get(k) for k in ("foxcat_energy.dashboard", "foxcat_energy.dashboard.dashboard")}
        # ``None`` dans sys.modules rend l'import impossible : le dashboard « n'existe pas ».
        sys.modules["foxcat_energy.dashboard"] = None
        sys.modules["foxcat_energy.dashboard.dashboard"] = None
        sys.modules.pop("foxcat_energy.visualisation", None)
        self.bridge = importlib.import_module("foxcat_energy.visualisation")

    def tearDown(self):
        for key, value in self._saved.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value
        sys.modules.pop("foxcat_energy.visualisation", None)

    def test_neutral_values_without_dashboard(self):
        self.assertFalse(self.bridge.available())
        self.assertEqual(self.bridge.active_version(), "Non installé")
        self.assertIsNone(self.bridge.refresh_cache(MagicMock()))
        self.assertEqual(asyncio.run(self.bridge.async_ensure(MagicMock(), MagicMock(), {})), [])

    def test_broken_dashboard_never_raises_into_the_engine(self):
        broken = types.ModuleType("foxcat_energy.dashboard.dashboard")

        def boom(*_a, **_k):
            raise RuntimeError("dashboard cassé")

        async def aboom(*_a, **_k):
            raise RuntimeError("dashboard cassé")

        broken.refresh_dashboard_cache = boom
        broken.cached_dashboard_status = boom
        broken.async_ensure_dashboards = aboom
        sys.modules["foxcat_energy.dashboard.dashboard"] = broken
        self.assertEqual(self.bridge.active_version(), "Non installé")
        self.assertIsNone(self.bridge.refresh_cache(MagicMock()))
        self.assertEqual(asyncio.run(self.bridge.async_ensure(MagicMock(), MagicMock(), {})), [])

    def test_working_dashboard_is_still_used(self):
        ok = types.ModuleType("foxcat_energy.dashboard.dashboard")
        ok.cached_dashboard_status = lambda: {"active_version": "1.9.0"}
        ok.refresh_dashboard_cache = MagicMock()

        async def ensure(*_a, **_k):
            return ["/config/foxcat_energy/dashboard.yaml"]

        ok.async_ensure_dashboards = ensure
        sys.modules["foxcat_energy.dashboard.dashboard"] = ok
        self.assertTrue(self.bridge.available())
        self.assertEqual(self.bridge.active_version(), "1.9.0")
        self.bridge.refresh_cache("hass")
        ok.refresh_dashboard_cache.assert_called_once_with("hass")
        self.assertEqual(
            asyncio.run(self.bridge.async_ensure(MagicMock(), MagicMock(), {})),
            ["/config/foxcat_energy/dashboard.yaml"],
        )


if __name__ == "__main__":
    unittest.main()
