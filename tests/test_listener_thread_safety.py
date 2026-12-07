"""Les écouteurs de minuterie qui créent des tâches doivent tourner dans la boucle d'événements.

Sans ``@callback``, Home Assistant exécute une fonction synchrone dans un thread, et
``hass.async_create_task`` y est refusé (RuntimeError pour une intégration personnalisée) :
la surveillance du cœur (A-34) ne tournait alors jamais.
"""
from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
HAS_HOME_ASSISTANT = importlib.util.find_spec("homeassistant") is not None

if HAS_HOME_ASSISTANT:
    package = types.ModuleType("foxcat_energy")
    package.__path__ = [str(COMPONENT)]
    sys.modules.setdefault("foxcat_energy", package)
    from foxcat_energy.runtime import coordinator as rc


@unittest.skipUnless(HAS_HOME_ASSISTANT, "Home Assistant non installé")
class ListenerThreadSafetyTests(unittest.TestCase):
    def test_core_watchdog_runs_in_the_event_loop(self) -> None:
        from homeassistant.core import is_callback

        self.assertTrue(is_callback(rc.FoxCatEnergyCoordinator._on_core_watchdog))


if __name__ == "__main__":
    unittest.main()
