"""Boiler : vérification à 30/60 s, réévaluation et journal, branchés au coordinateur (nécessite Home Assistant)."""
import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
HAS_HOME_ASSISTANT = importlib.util.find_spec("homeassistant") is not None
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.domain.error_journal import ErrorJournal  # noqa: E402


@unittest.skipUnless(HAS_HOME_ASSISTANT, "Home Assistant non installé")
class BoilerExecutionWiringTests(unittest.TestCase):
    def setUp(self):
        from foxcat_energy.runtime import coordinator as rc

        self.rc = rc
        C = rc.FoxCatEnergyCoordinator
        fake = MagicMock()
        fake.config = {rc.CONF_BOILER_CLIMATE: "climate.boiler"}
        fake.core_state = {"execution_status": "SENT", "execution_command": "BOILER_ON_45",
                           "execution_failure_reason": "", "execution_verify_failed_at": None}
        fake.pri_state = {}
        fake.error_journal = ErrorJournal()
        fake._journal_boiler_last = None
        fake._journal_boiler_open = False
        fake._journal_pri_last_error = ""
        fake._journal_dirty = False
        fake._boost_setpoint = lambda: 65.0
        fake._execution_blocked = lambda c, s: False
        fake._retry_boiler_command = AsyncMock()
        fake._build_data = MagicMock(return_value={})
        fake._boiler_verdict = lambda c, s: C._boiler_verdict(fake, c, s)
        fake.journal_record = lambda *a, **k: C.journal_record(fake, *a, **k)
        self.state = SimpleNamespace(state="heat", attributes={"temperature": 45.0})
        fake.hass.states.get = lambda _e: self.state
        self.snap_value = SimpleNamespace(boiler_on=False, boiler_power_w=0.0)
        fake.snapshot = lambda: self.snap_value
        self.fake, self.C = fake, C

    def verify(self):
        with patch.object(self.rc.asyncio, "sleep", AsyncMock()) as sleep:
            asyncio.run(self.C._verify_boiler_execution(self.fake, "BOILER_ON_45"))
        return [call.args[0] for call in sleep.await_args_list]

    def test_verifies_at_30_then_60_seconds(self):
        self.snap_value = SimpleNamespace(boiler_on=True, boiler_power_w=1700.0)
        self.assertEqual(self.verify()[:1], [30.0])
        self.assertEqual(self.fake.core_state["execution_status"], "OK")

    def test_slow_power_sensor_waits_without_resending_then_fails_at_60s(self):
        self.assertEqual(self.verify(), [30.0, 30.0])
        self.fake._retry_boiler_command.assert_not_awaited()
        self.assertEqual(self.fake.core_state["execution_status"], "FAILED")
        self.assertIn("Réévaluation automatique", self.fake.core_state["execution_failure_reason"])

    def test_thermostat_not_in_heat_is_resent_once(self):
        self.state = SimpleNamespace(state="off", attributes={"temperature": None})
        self.verify()
        self.fake._retry_boiler_command.assert_awaited_once()
        self.assertEqual(self.fake.core_state["execution_status"], "FAILED")

    def test_failed_verification_recovers_when_the_heating_shows_up_later(self):
        self.verify()
        self.assertEqual(self.fake.core_state["execution_status"], "FAILED")
        self.snap_value = SimpleNamespace(boiler_on=True, boiler_power_w=1674.0)
        self.C._reconcile_boiler_execution(self.fake, self.snap_value)
        self.assertEqual(self.fake.core_state["execution_status"], "OK")
        self.assertEqual(self.fake.core_state["execution_failure_reason"], "")

    def test_service_call_failure_is_not_reconciled(self):
        self.fake.core_state.update(execution_status="FAILED", execution_failure_reason="climate.set_hvac_mode: boom")
        self.snap_value = SimpleNamespace(boiler_on=True, boiler_power_w=1674.0)
        self.C._reconcile_boiler_execution(self.fake, self.snap_value)
        self.assertEqual(self.fake.core_state["execution_status"], "FAILED")

    def test_old_failure_is_not_reconciled(self):
        self.verify()
        self.fake.core_state["execution_verify_failed_at"] = self.rc.dt_util.utcnow() - self.rc.timedelta(minutes=20)
        self.snap_value = SimpleNamespace(boiler_on=True, boiler_power_w=1674.0)
        self.C._reconcile_boiler_execution(self.fake, self.snap_value)
        self.assertEqual(self.fake.core_state["execution_status"], "FAILED")

    def test_journal_records_failure_then_late_recovery_in_boiler_and_global(self):
        self.verify()
        self.C._journal_observe(self.fake)
        self.C._journal_observe(self.fake)          # même état : pas de doublon
        self.snap_value = SimpleNamespace(boiler_on=True, boiler_power_w=1674.0)
        self.C._reconcile_boiler_execution(self.fake, self.snap_value)
        self.C._journal_observe(self.fake)
        view = self.fake.error_journal.view()
        states = [e["etat"] for e in reversed(view["engines"]["boiler"]["entries"])]
        self.assertEqual(states, ["APPARU", "RESOLU"])
        self.assertEqual(view["global"]["count"], 2)
        self.assertIn("finalement confirmée", view["engines"]["boiler"]["entries"][0]["message"])
        self.assertEqual(view["engines"]["onduleur"]["count"], 0)

    def test_rrcr_error_goes_to_the_inverter_journal(self):
        self.fake.pri_state["actuator_last_error"] = "Timeout service RRCR switch.l1."
        self.C._journal_observe(self.fake)
        self.assertEqual(self.fake.error_journal.view()["engines"]["onduleur"]["count"], 1)


if __name__ == "__main__":
    unittest.main()
