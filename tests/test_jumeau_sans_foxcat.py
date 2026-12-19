"""Jumeau « sans FoxCat » : la facture qu'on aurait payée si les appareils tournaient sans règles."""
from __future__ import annotations

import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

COMPONENT_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT_PATH)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.domain.accounting.twin import NoFoxCatTwin  # noqa: E402

TZ = timezone(timedelta(hours=1))
DAY = datetime(2026, 11, 16, 0, 0, tzinfo=TZ)
STEP = timedelta(minutes=1)
CAPACITY = 250 * 1.163 / 1000.0  # kWh par °C pour 250 L


def frame(at, *, import_w=0.0, export_w=0.0, valid=True):
    return SimpleNamespace(timestamp=at, valid=valid, import_w=import_w, export_w=export_w)


def price_at(at):
    """Pointe 17 h – 21 h à 0,40 €, nuit 0 h – 6 h à 0,20 €, sinon 0,30 € ; réinjection 0,05 €."""
    if 17 <= at.hour < 21:
        return 0.40
    if at.hour < 6:
        return 0.20
    return 0.30


def prices(at, *, buy=True):
    return {"active_buy": price_at(at) if buy else None, "export_value": 0.05}


def boiler(temp, power_w=0.0, *, managed=True):
    return {
        "name": "Chauffe-eau", "managed": managed, "power_w": power_w, "temp_c": temp,
        "capacity_kwh_per_c": CAPACITY, "element_w": 1800.0, "on_c": 43.0, "off_c": 45.0,
    }


class MachineTwinTests(unittest.TestCase):
    def run_machine_day(self, *, deferred, managed=True):
        """Machine de 1 000 W pendant 2 h, lancée à 18 h ; FoxCat la retarde à 2 h du matin."""
        twin = NoFoxCatTwin()
        launched = DAY + timedelta(hours=18)
        real_start = DAY + timedelta(days=1, hours=2) if deferred else launched
        real_end = real_start + timedelta(hours=2)
        at = DAY + timedelta(hours=17)
        while at <= DAY + timedelta(days=1, hours=6):
            running = real_start <= at < real_end
            pending = deferred and launched <= at < real_start
            machine = {
                "id": "lave_linge", "name": "Lave-linge", "managed": managed,
                "power_w": 1000.0 if running else 0.0,
                "pending": pending, "since": launched.isoformat() if pending else None,
                "protected": running, "virtual_power_w": 1000.0, "virtual_duration_s": 7200.0,
            }
            house_w = 300.0 + (1000.0 if running else 0.0)
            twin.process(frame(at, import_w=house_w), prices(at), None, [machine])
            at += STEP
        return twin

    def test_cycle_retarde_economie_egale_au_decalage_de_prix(self):
        view = self.run_machine_day(deferred=True).view()["lifetime"]
        # 2 kWh déplacés de 0,40 € vers 0,20 € : 0,40 € d'économie.
        self.assertAlmostEqual(view["saving_eur"], 0.40, places=2)
        self.assertAlmostEqual(view["machines_real_kwh"], 2.0, places=2)
        self.assertAlmostEqual(view["machines_twin_kwh"], 2.0, places=2)
        self.assertAlmostEqual(view["twin_cost_eur"] - view["real_cost_eur"], view["saving_eur"], places=9)

    def test_cycle_non_retarde_aucune_economie(self):
        view = self.run_machine_day(deferred=False).view()["lifetime"]
        self.assertAlmostEqual(view["saving_eur"], 0.0, places=9)
        self.assertAlmostEqual(view["twin_import_kwh"], view["real_import_kwh"], places=9)

    def test_machine_non_geree_repli_identique(self):
        view = self.run_machine_day(deferred=True, managed=False).view()["lifetime"]
        self.assertAlmostEqual(view["saving_eur"], 0.0, places=9)

    def test_liberation_sans_cycle_le_jumeau_cesse_d_attendre(self):
        twin = NoFoxCatTwin()
        base = {"id": "m", "name": "M", "managed": True, "power_w": 0.0, "protected": False,
                "virtual_power_w": 1000.0, "virtual_duration_s": 3600.0}
        at = DAY
        twin.process(frame(at), prices(at), None, [{**base, "pending": True, "since": at.isoformat()}])
        twin.process(frame(at + STEP), prices(at), None, [{**base, "pending": True, "since": at.isoformat()}])
        released = at + 2 * STEP
        twin.process(frame(released), prices(at), None, [{**base, "pending": False}])
        self.assertTrue(twin.machines["m"]["owed"])
        later = released + timedelta(hours=6, minutes=1)
        twin.process(frame(later), prices(later), None, [{**base, "pending": False}])
        self.assertFalse(twin.machines["m"]["owed"])


class BoilerTwinTests(unittest.TestCase):
    def run_boiler_day(self, *, managed=True, temp_valid=True):
        """Douche à 7 h (45 → 40 °C). FoxCat attend le surplus solaire de midi ; le thermostat chauffe tout de suite."""
        twin = NoFoxCatTwin()
        temp = 45.0
        at = DAY + timedelta(hours=6)
        while at <= DAY + timedelta(hours=16):
            power = 0.0
            if at == DAY + timedelta(hours=7):
                temp -= 5.0  # douche
            export_w = 0.0
            import_w = 300.0
            if DAY + timedelta(hours=12) <= at < DAY + timedelta(hours=14):
                # Surplus solaire de 3 000 W ; FoxCat y chauffe le ballon jusqu'à 45 °C.
                if temp < 45.0:
                    power = 1800.0
                export_w, import_w = 3000.0 - power, 0.0
            twin.process(
                frame(at, import_w=import_w, export_w=export_w), prices(at),
                boiler(temp if temp_valid else 0.0, power, managed=managed), [],
            )
            if power:
                temp = min(temp + power / 1000.0 / 60.0 / CAPACITY, 45.0)
            at += STEP
        return twin

    def test_le_thermostat_chauffe_au_reseau_foxcat_au_soleil(self):
        twin = self.run_boiler_day()
        view = twin.view()["lifetime"]
        heat = 5.0 * CAPACITY  # 1,45 kWh à rendre au ballon
        # Jumeau : 1,45 kWh achetés à 0,30 € ; réel : 1,45 kWh de surplus non revendu à 0,05 €.
        self.assertAlmostEqual(view["saving_eur"], heat * (0.30 - 0.05), delta=0.02)
        self.assertAlmostEqual(view["boiler_twin_kwh"], heat, delta=0.05)
        self.assertAlmostEqual(view["boiler_real_kwh"], heat, delta=0.05)
        # Les deux ballons finissent à 45 °C : aucun écart de chaleur stockée.
        self.assertAlmostEqual(twin.view()["boiler"]["stock_gap_kwh"], 0.0, delta=0.05)

    def test_conservation_de_l_energie_du_ballon(self):
        twin = self.run_boiler_day()
        view = twin.view()
        gap = view["boiler"]["stock_gap_kwh"]
        total = view["lifetime"]
        # Énergie jumeau + chaleur stockée en plus par FoxCat = énergie réelle.
        self.assertAlmostEqual(total["boiler_twin_kwh"] + gap, total["boiler_real_kwh"], places=6)

    def test_ballon_non_gere_repli_identique(self):
        view = self.run_boiler_day(managed=False).view()["lifetime"]
        self.assertAlmostEqual(view["saving_eur"], 0.0, places=9)
        self.assertAlmostEqual(view["boiler_twin_kwh"], view["boiler_real_kwh"], places=9)

    def test_sonde_invalide_repli_identique(self):
        view = self.run_boiler_day(temp_valid=False).view()["lifetime"]
        self.assertAlmostEqual(view["saving_eur"], 0.0, places=9)


class LedgerTwinTests(unittest.TestCase):
    def test_sans_prix_d_achat_rien_n_est_valorise(self):
        twin = NoFoxCatTwin()
        twin.process(frame(DAY, import_w=500.0), prices(DAY, buy=False), None, [])
        twin.process(frame(DAY + STEP, import_w=500.0), prices(DAY, buy=False), None, [])
        view = twin.view()["today"]
        self.assertEqual(view["real_cost_eur"], 0.0)
        self.assertAlmostEqual(view["unpriced_hours"], 1 / 60, places=9)
        self.assertAlmostEqual(view["real_import_kwh"], 0.5 / 60, places=9)

    def test_cout_reel_import_moins_export(self):
        twin = NoFoxCatTwin()
        at = DAY + timedelta(hours=10)
        twin.process(frame(at, export_w=1000.0), prices(at), None, [])
        twin.process(frame(at + timedelta(hours=1), export_w=1000.0), prices(at), None, [])
        self.assertAlmostEqual(twin.view()["today"]["real_cost_eur"], -0.05, places=9)

    def test_trame_invalide_et_redemarrage_non_integres(self):
        twin = NoFoxCatTwin()
        twin.process(frame(DAY, import_w=1000.0), prices(DAY), None, [])
        twin.process(frame(DAY + STEP, valid=False), prices(DAY), None, [])
        twin.process(frame(DAY + 2 * STEP, import_w=1000.0), prices(DAY), None, [])
        self.assertEqual(twin.view()["today"]["real_import_kwh"], 0.0)
        restored = NoFoxCatTwin()
        restored.restore(twin.dump())
        restored.process(frame(DAY + timedelta(hours=1), import_w=1000.0), prices(DAY), None, [])
        self.assertEqual(restored.view()["today"]["real_import_kwh"], 0.0)

    def test_persistance_aller_retour(self):
        twin = MachineTwinTests().run_machine_day(deferred=True)
        restored = NoFoxCatTwin()
        restored.restore(twin.dump())
        self.assertAlmostEqual(restored.view()["lifetime"]["saving_eur"], twin.view()["lifetime"]["saving_eur"], places=9)
        self.assertEqual(restored.view()["lifetime"]["appliances"].keys(), twin.view()["lifetime"]["appliances"].keys())

    def test_store_illisible_ignore(self):
        twin = NoFoxCatTwin()
        twin.restore({"schema": 99, "today": {"saving_eur": 5}})
        self.assertEqual(twin.view()["today"]["saving_eur"], 0.0)
        twin.restore("n'importe quoi")
        self.assertEqual(twin.view()["lifetime"]["saving_eur"], 0.0)

    def test_minuit_remet_le_jour_a_zero(self):
        twin = NoFoxCatTwin()
        late = DAY + timedelta(hours=23, minutes=58)
        twin.process(frame(late, import_w=1000.0), prices(late), None, [])
        twin.process(frame(late + STEP, import_w=1000.0), prices(late), None, [])
        twin.process(frame(late + 3 * STEP, import_w=1000.0), prices(late), None, [])
        view = twin.view()
        self.assertAlmostEqual(view["today"]["real_import_kwh"], 2 / 60, places=9)
        self.assertAlmostEqual(view["lifetime"]["real_import_kwh"], 3 / 60, places=9)


if __name__ == "__main__":
    unittest.main()
