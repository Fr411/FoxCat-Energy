"""Vérification d'exécution du boiler (30 s / 60 s) et journal des erreurs."""
from __future__ import annotations

import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.domain.engine import boiler_execution as ex  # noqa: E402
from foxcat_energy.domain import error_journal as ej  # noqa: E402

T0 = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


class VerificationTests(unittest.TestCase):
    def test_deux_trames_de_30_secondes(self):
        self.assertEqual(ex.VERIFY_AT_S, (30.0, 60.0))

    def test_chauffe_confirmee(self):
        self.assertEqual(ex.check("BOILER_ON_45", "heat", 45.0, 65.0, True), ex.OK)

    def test_capteur_de_puissance_en_retard_n_est_pas_une_panne_du_thermostat(self):
        self.assertEqual(ex.check("BOILER_ON_45", "heat", 45.0, 65.0, False), ex.PHYSICAL_KO)

    def test_thermostat_pas_en_chauffe(self):
        self.assertEqual(ex.check("BOILER_ON_45", "off", 0.0, 65.0, False), ex.LOGICAL_KO)

    def test_arret_confirme_et_arret_non_confirme(self):
        self.assertEqual(ex.check("BOILER_OFF_STRATEGY", "off", 0.0, 65.0, False), ex.OK)
        self.assertEqual(ex.check("BOILER_OFF_STRATEGY", "off", 0.0, 65.0, True), ex.PHYSICAL_KO)
        self.assertEqual(ex.check("ECS_MODULE_OFF", "heat", 45.0, 65.0, True), ex.LOGICAL_KO)

    def test_boost_exige_la_consigne(self):
        self.assertEqual(ex.check("ECS_MODULE_ON_65", "heat", 45.0, 65.0, True), ex.LOGICAL_KO)
        self.assertEqual(ex.check("ECS_MODULE_ON_65", "heat", 64.0, 65.0, True), ex.OK)

    def test_texte_d_echec_selon_la_cause(self):
        physical = ex.failure_reason("BOILER_ON_45", "heat", 0.0, ex.PHYSICAL_KO)
        self.assertIn("60 s", physical)
        self.assertIn("Réévaluation automatique", physical)
        logical = ex.failure_reason("BOILER_ON_45", "off", 0.0, ex.LOGICAL_KO)
        self.assertIn("pas passé dans l'état demandé", logical)

    def test_fenetre_de_reevaluation(self):
        self.assertTrue(ex.can_reconcile(5.0))
        self.assertTrue(ex.can_reconcile(ex.RECONCILE_WINDOW_S))
        self.assertFalse(ex.can_reconcile(ex.RECONCILE_WINDOW_S + 1))
        self.assertFalse(ex.can_reconcile(None))


class JournalTests(unittest.TestCase):
    def test_entree_dans_le_moteur_et_dans_le_global(self):
        j = ej.ErrorJournal()
        j.record(T0, "boiler", "EXEC_FAILED", "CRITIQUE", "non confirmée", ej.RAISED)
        view = j.view()
        self.assertEqual(view["global"]["count"], 1)
        self.assertEqual(view["engines"]["boiler"]["count"], 1)
        self.assertEqual(view["engines"]["onduleur"]["count"], 0)
        self.assertIsNone(view["engines"]["onduleur"]["last"])

    def test_entrees_identiques_regroupees(self):
        j = ej.ErrorJournal()
        for i in range(3):
            j.record(T0 + timedelta(seconds=i), "boiler", "X", "MAJEUR", "même texte")
        self.assertEqual(j.view()["global"]["count"], 1)
        self.assertEqual(j.global_entries()[0]["n"], 3)

    def test_journal_borne_et_plus_recent_en_premier(self):
        j = ej.ErrorJournal()
        for i in range(ej.MAX_PER_ENGINE + 10):
            j.record(T0 + timedelta(seconds=i), "boiler", f"C{i}", "MAJEUR", f"m{i}")
        self.assertEqual(j.view()["engines"]["boiler"]["count"], ej.MAX_PER_ENGINE)
        self.assertEqual(j.engine_entries("boiler")[0]["code"], f"C{ej.MAX_PER_ENGINE + 9}")

    def test_moteur_inconnu_va_dans_systeme(self):
        j = ej.ErrorJournal()
        j.record(T0, "inconnu", "X", "MAJEUR", "m")
        self.assertEqual(j.view()["engines"]["systeme"]["count"], 1)

    def test_alerte_vers_moteur(self):
        self.assertEqual(ej.engine_for_alert("ACTIONNEUR_ECHEC"), "boiler")
        self.assertEqual(ej.engine_for_alert("PRI_ILLISIBLE"), "onduleur")
        self.assertEqual(ej.engine_for_alert("INTERNET_COUPE"), "systeme")

    def test_sauvegarde_et_restauration(self):
        j = ej.ErrorJournal()
        j.record(T0, "machines", "DELESTAGE_ACTIF", "MAJEUR", "délestage", ej.RAISED, source="sante")
        k = ej.ErrorJournal()
        k.restore(j.dump())
        self.assertEqual(k.view()["engines"]["machines"]["entries"][0]["code"], "DELESTAGE_ACTIF")
        self.assertEqual(k.total["machines"], 1)

    def test_restauration_illisible_laisse_un_journal_vide(self):
        k = ej.ErrorJournal()
        k.restore({"engines": {"boiler": "pas une liste"}, "total": {"boiler": "x"}})
        self.assertEqual(k.view()["global"]["count"], 0)
        k.restore("n'importe quoi")
        self.assertEqual(k.view()["global"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
