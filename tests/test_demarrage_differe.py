"""Démarrage différé : prise toujours alimentée, garde-fou hors heure, programmateur relié au planificateur.

Changement de comportement voulu (1.7.713) : le lave-linge garde sa prise alimentée en permanence ;
un démarrage détecté hors heure coupe la prise, rallumée à la prochaine heure favorable ou sur appel.
Repli identique : toute machine sans ``socket_always_on`` suit exactement la règle antérieure.
"""
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.domain.engine import runtime_rules as rules  # noqa: E402
from foxcat_energy.domain.loads import machine_deferred as d  # noqa: E402
from foxcat_energy.domain.loads.machine_cycle import MachineCycleManager  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)

BASE = dict(management=True, cycle_active=False, keep_running=False, backup_on=False,
            high_load_block=False, allowed=False, tariff_ok=False)


class SocketRule(unittest.TestCase):
    def test_fallback_identique_sans_option(self):
        """Avant / après : aucun nouveau paramètre ⇒ comportement antérieur."""
        self.assertEqual(rules.machine_socket_action(**BASE), "turn_off")
        self.assertEqual(rules.machine_socket_action(**{**BASE, "allowed": True, "tariff_ok": True}), "turn_on")
        self.assertEqual(rules.machine_socket_action(**{**BASE, "cycle_active": True}), "turn_on")
        self.assertIsNone(rules.machine_socket_action(**{**BASE, "management": False}))

    def test_prise_toujours_alimentee_hors_heure(self):
        self.assertEqual(rules.machine_socket_action(**BASE, always_on=True), "turn_on")

    def test_toujours_alimentee_mais_gestion_coupee_ne_commande_rien(self):
        self.assertIsNone(rules.machine_socket_action(**{**BASE, "management": False}, always_on=True))

    def test_toujours_alimentee_coupee_en_delestage(self):
        self.assertEqual(rules.machine_socket_action(**{**BASE, "high_load_block": True}, always_on=True), "turn_off")

    def test_arret_prioritaire(self):
        self.assertEqual(rules.machine_socket_action(**BASE, always_on=True, stopped=True), "turn_off")

    def test_attente_garde_la_prise_coupee_jusqu_a_liberation(self):
        favorable = {**BASE, "allowed": True, "tariff_ok": True}
        # Attente + créneau favorable mais pas encore libérée par le programme : reste coupée.
        self.assertEqual(rules.machine_socket_action(**favorable, always_on=True, pending=True), "turn_off")
        self.assertEqual(rules.machine_socket_action(**BASE, always_on=True, pending=True, released=True), "turn_on")

    def test_attente_ne_coupe_jamais_un_cycle(self):
        self.assertEqual(rules.machine_socket_action(**{**BASE, "cycle_active": True}, always_on=True, pending=True), "turn_on")

    def test_liberation_refusee_en_delestage(self):
        self.assertEqual(
            rules.machine_socket_action(**{**BASE, "high_load_block": True}, always_on=True, pending=True, released=True),
            "turn_off",
        )

    def test_synchronisation_prise_attendue(self):
        self.assertTrue(rules.socket_should_be_on(management=True, cycle_active=False, allowed=False, allow_start_now=False, always_on=True))
        self.assertFalse(rules.socket_should_be_on(management=True, cycle_active=False, allowed=False, allow_start_now=False, always_on=True, pending=True))
        self.assertTrue(rules.socket_should_be_on(management=True, cycle_active=True, allowed=False, allow_start_now=False, always_on=True, pending=True))
        # Repli identique.
        self.assertTrue(rules.socket_should_be_on(management=True, cycle_active=False, allowed=True, allow_start_now=True))
        self.assertFalse(rules.socket_should_be_on(management=True, cycle_active=False, allowed=False, allow_start_now=True))


GUARD = dict(always_on=True, management=True, stopped=False, backup_on=False, cycle_state="START_DETECTED",
             cycle_origin="NONE", started_at=None, now=NOW, favorable=False, grace=False, already_pending=False)


class Guard(unittest.TestCase):
    def test_coupe_sur_demarrage_detecte_hors_heure(self):
        self.assertTrue(d.guard_should_cut(**GUARD))

    def test_ne_coupe_pas_en_heure_creuse(self):
        self.assertFalse(d.guard_should_cut(**{**GUARD, "favorable": True}))

    def test_ne_coupe_pas_sans_option_ou_hors_gestion(self):
        for key, value in (("always_on", False), ("management", False), ("stopped", True), ("backup_on", True)):
            self.assertFalse(d.guard_should_cut(**{**GUARD, key: value}), key)

    def test_ne_coupe_pas_pendant_la_grace_ni_deux_fois(self):
        self.assertFalse(d.guard_should_cut(**{**GUARD, "grace": True}))
        self.assertFalse(d.guard_should_cut(**{**GUARD, "already_pending": True}))

    def test_cycle_protege_jamais_coupe(self):
        old = NOW - timedelta(minutes=30)
        self.assertFalse(d.guard_should_cut(**{**GUARD, "cycle_state": "PROTECTED_CYCLE", "cycle_origin": "POWER_DETECTED", "started_at": old}))
        for origin in ("USER_BUTTON", "EXTERNAL_USER"):
            self.assertFalse(d.guard_should_cut(**{**GUARD, "cycle_state": "PROTECTED_CYCLE", "cycle_origin": origin, "started_at": NOW}))
        self.assertFalse(d.guard_should_cut(**{**GUARD, "cycle_state": "END_CONFIRMATION"}))
        self.assertFalse(d.guard_should_cut(**{**GUARD, "cycle_state": "IDLE"}))

    def test_cycle_tout_juste_confirme_est_encore_coupe(self):
        fresh = NOW - timedelta(seconds=40)
        self.assertTrue(d.guard_should_cut(**{**GUARD, "cycle_state": "PROTECTED_CYCLE", "cycle_origin": "POWER_DETECTED", "started_at": fresh}))

    def test_annulation_du_demarrage_ne_laisse_aucun_cycle(self):
        mgr = MachineCycleManager()
        args = dict(start_w=10, start_confirm_s=20, duration_minutes=120, margin_minutes=45, end_w=5, end_confirm_minutes=10)
        st = mgr.update("w", 800, NOW, **args)
        self.assertEqual(st.state, "START_DETECTED")
        mgr.cancel_start("w")
        self.assertFalse(mgr.is_protected("w"))
        self.assertEqual(mgr.update("w", 0, NOW + timedelta(seconds=30), **args).state, "IDLE")


class Pending(unittest.TestCase):
    def test_hors_heure_libere_a_la_prochaine_heure_favorable(self):
        entry = {"pending": True, "reason": d.HOLD_OFF_HOURS, "program": None}
        self.assertEqual(d.pending_release(entry, NOW, favorable=False, duration_minutes=120), (False, d.HOLD_WAIT_SLOT))
        self.assertEqual(d.pending_release(entry, NOW, favorable=True, duration_minutes=120), (True, d.RELEASE_FAVORABLE))

    def test_pas_d_attente_pas_de_liberation(self):
        self.assertEqual(d.pending_release(None, NOW, favorable=True, duration_minutes=60), (False, ""))
        self.assertEqual(d.pending_release({"pending": False}, NOW, favorable=True, duration_minutes=60), (False, ""))

    def test_grace_apres_redemarrage(self):
        self.assertTrue(d.in_grace((NOW - timedelta(minutes=5)).isoformat(), NOW))
        self.assertFalse(d.in_grace((NOW - timedelta(minutes=16)).isoformat(), NOW))
        self.assertFalse(d.in_grace(None, NOW))
        self.assertFalse(d.in_grace("n/a", NOW))


class Programmateur(unittest.TestCase):
    def test_programme_absolu(self):
        prog = d.build_program("07:00", "22:00", NOW)
        self.assertEqual(prog["start_after_at"], datetime(2026, 12, 6, 22, 0, tzinfo=UTC).isoformat())
        self.assertEqual(prog["ready_by_at"], datetime(2026, 12, 7, 7, 0, tzinfo=UTC).isoformat())

    def test_prete_pour_demain_si_deja_passee(self):
        prog = d.build_program("08:00", None, NOW)
        self.assertEqual(prog["ready_by_at"], datetime(2026, 12, 7, 8, 0, tzinfo=UTC).isoformat())
        self.assertIsNone(prog["start_after_at"])

    def test_heures_illisibles(self):
        self.assertIsNone(d.build_program(None, None, NOW))
        self.assertIsNone(d.build_program("xx", "25:99", NOW))

    def test_surcharge_du_planificateur(self):
        prog = d.build_program("07:00", "22:00", NOW)
        self.assertEqual(d.planner_overrides(prog, NOW), {"deadline": "07:00", "available_from": "22:00"})
        # « pas avant » demain : non transmis (tenu par la libération).
        tomorrow = d.build_program("07:00", "11:00", NOW + timedelta(hours=20))
        self.assertNotIn("available_from", d.planner_overrides(tomorrow, NOW + timedelta(hours=20) + timedelta(hours=12)))
        self.assertEqual(d.planner_overrides(None, NOW), {})

    def test_attente_de_l_heure_de_depart(self):
        prog = d.build_program("07:00", "22:00", NOW)
        self.assertEqual(d.program_release(prog, NOW, favorable=True, duration_minutes=120), (False, d.HOLD_WAIT_TIME))

    def test_creneau_du_planificateur_libere(self):
        prog = d.build_program("07:00", "22:00", NOW)
        at = NOW.replace(hour=23)
        self.assertEqual(d.program_release(prog, at, favorable=False, duration_minutes=120), (False, d.HOLD_WAIT_SLOT))
        self.assertEqual(d.program_release(prog, at, favorable=True, duration_minutes=120), (True, d.RELEASE_FAVORABLE))

    def test_echeance_libere_meme_defavorable(self):
        prog = d.build_program("07:00", "22:00", NOW)
        latest = datetime(2026, 12, 7, 5, 0, tzinfo=UTC)  # 07:00 − 120 min
        self.assertEqual(d.program_release(prog, latest - timedelta(minutes=1), favorable=False, duration_minutes=120)[0], False)
        self.assertEqual(d.program_release(prog, latest, favorable=False, duration_minutes=120), (True, d.RELEASE_DEADLINE))

    def test_programme_expire(self):
        prog = d.build_program(None, "23:00", NOW)
        later = NOW + d.PROGRAM_MAX
        self.assertEqual(d.program_release(prog, later, favorable=False, duration_minutes=60), (True, d.RELEASE_EXPIRED))

    def test_attente_avec_programme_suit_le_programme(self):
        entry = {"pending": True, "program": d.build_program("07:00", "22:00", NOW)}
        self.assertEqual(d.pending_release(entry, NOW, favorable=True, duration_minutes=120), (False, d.HOLD_WAIT_TIME))


class DefinitionMachine(unittest.TestCase):
    def test_toutes_les_machines_alimentees_en_permanence_par_defaut(self):
        """Changement de comportement voulu (1.7.714) : avant, seul le lave-linge ; maintenant toutes les machines."""
        from foxcat_energy.domain.loads.machines import legacy_machine_definitions, machine_from_dict

        for machine_id in ("washer", "dryer", "dishwasher", "x"):
            machine = machine_from_dict({"id": machine_id, "name": machine_id, "switch": f"switch.{machine_id}"})
            self.assertTrue(machine.socket_always_on, machine_id)
        # Le repli reste possible : l'option décochée redonne l'ancienne règle.
        off = machine_from_dict({"id": "dryer", "name": "D", "switch": "switch.d", "socket_always_on": False})
        self.assertFalse(off.socket_always_on)
        self.assertTrue(machine_from_dict(off.as_dict() | {"socket_always_on": True}).socket_always_on)
        legacy = {m.machine_id: m.socket_always_on for m in legacy_machine_definitions(
            {"washer_socket": "switch.w", "dryer_socket": "switch.d", "dishwasher_socket": "switch.l"})}
        self.assertEqual(set(legacy.values()), {True})


class DepartCalcule(unittest.TestCase):
    """Le départ est calculé avec le timer de la machine pour finir à l'heure demandée."""

    def test_fin_a_l_heure_demandee(self):
        prog = d.build_program("07:00", None, NOW, duration_minutes=120)
        self.assertEqual(prog["start_at"], datetime(2026, 12, 7, 5, 0, tzinfo=UTC).isoformat())
        self.assertEqual(prog["end_at"], datetime(2026, 12, 7, 7, 0, tzinfo=UTC).isoformat())
        self.assertFalse(prog["late"])
        self.assertEqual(prog["duration_min"], 120.0)

    def test_pas_avant_repousse_le_depart(self):
        prog = d.build_program("07:00", "06:30", NOW, duration_minutes=120)
        # « pas avant 06:30 » (prochaine occurrence : demain) : la fin ne peut plus tenir 07:00.
        self.assertEqual(prog["start_at"], datetime(2026, 12, 7, 6, 30, tzinfo=UTC).isoformat())
        self.assertTrue(prog["late"] or prog["ready_by_at"] != prog["end_at"])

    def test_heure_trop_proche_part_maintenant_et_le_signale(self):
        prog = d.build_program("13:00", None, NOW, duration_minutes=120)  # 12:00 + 2 h > 13:00
        self.assertEqual(prog["start_at"], NOW.isoformat())
        self.assertTrue(prog["late"])

    def test_sans_duree_comportement_precedent(self):
        prog = d.build_program("07:00", "22:00", NOW)
        self.assertNotIn("start_at", prog)
        self.assertEqual(d.plan_override(prog), {})

    def test_depart_seul(self):
        prog = d.build_program(None, "22:00", NOW, duration_minutes=90)
        self.assertEqual(prog["start_at"], datetime(2026, 12, 6, 22, 0, tzinfo=UTC).isoformat())
        self.assertEqual(prog["end_at"], datetime(2026, 12, 6, 23, 30, tzinfo=UTC).isoformat())

    def test_liberation_a_l_heure_calculee_meme_defavorable(self):
        prog = d.build_program("07:00", None, NOW, duration_minutes=120)
        start = datetime(2026, 12, 7, 5, 0, tzinfo=UTC)
        self.assertEqual(d.program_release(prog, start - timedelta(minutes=1), favorable=True, duration_minutes=120), (False, d.HOLD_WAIT_TIME))
        self.assertEqual(d.program_release(prog, start, favorable=False, duration_minutes=120), (True, d.RELEASE_SCHEDULED))

    def test_affichage_planificateur(self):
        prog = d.build_program("07:00", None, NOW, duration_minutes=120)
        over = d.plan_override(prog)
        self.assertEqual(over["planned_start"], prog["start_at"])
        self.assertEqual(over["planned_end"], prog["end_at"])
        self.assertEqual(over["segments"], [{"start": prog["start_at"], "end": prog["end_at"]}])

    def test_surcharge_du_planificateur_utilise_le_depart_calcule(self):
        prog = d.build_program("23:30", None, NOW, duration_minutes=90)  # départ 22:00 aujourd'hui
        self.assertEqual(d.planner_overrides(prog, NOW), {"deadline": "23:30", "available_from": "22:00"})


class FinDeProgrammation(unittest.TestCase):
    def test_efface_quand_le_cycle_lance_est_termine(self):
        run = {"released_at": NOW.isoformat(), "seen_cycle": False}
        run, done = d.run_update(run, False, NOW + timedelta(minutes=1))
        self.assertEqual((run["seen_cycle"], done), (False, False))      # pas encore de cycle
        run, done = d.run_update(run, True, NOW + timedelta(minutes=5))
        self.assertEqual((run["seen_cycle"], done), (True, False))       # cycle en cours
        run, done = d.run_update(run, True, NOW + timedelta(hours=1))
        self.assertFalse(done)
        run, done = d.run_update(run, False, NOW + timedelta(hours=2))
        self.assertEqual((run, done), (None, True))                      # cycle fini : on efface et on recommence

    def test_efface_aussi_sans_cycle_apres_le_delai(self):
        run = {"released_at": NOW.isoformat(), "seen_cycle": False}
        self.assertEqual(d.run_update(run, False, NOW + d.RUN_NO_CYCLE_MAX), (None, True))

    def test_pas_de_suivi_sans_run(self):
        self.assertEqual(d.run_update(None, True, NOW), (None, False))


if __name__ == "__main__":
    unittest.main()
