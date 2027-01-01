"""Journal des notifications : prix, mise à jour, alertes (dashboards 1.9.3)."""
import importlib
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "custom_components" / "foxcat_energy"

if "foxcat_energy" not in sys.modules:
    package = types.ModuleType("foxcat_energy")
    package.__path__ = [str(PKG)]
    sys.modules["foxcat_energy"] = package
notify = importlib.import_module("foxcat_energy.domain.notifications")

OLD = {"Heures pleines": 0.5847, "Heures creuses": 0.4313}
NEW = {"Heures pleines": 0.4106, "Heures creuses": 0.3063}


class PriceTests(unittest.TestCase):
    def setUp(self):
        self.journal = notify.NotificationJournal()
        self.journal.check_prices(OLD, "2026-12-31T00:01")

    def test_first_reading_is_silent(self):
        self.assertEqual(self.journal.unread, 0)

    def test_new_grid_gives_old_and_new_price(self):
        item = self.journal.check_prices(NEW, "2027-01-01T00:01")
        self.assertEqual(item["titre"], "Prix en baisse")
        self.assertIn("0,5847 €/kWh → 0,4106 €/kWh", item["message"])

    def test_small_daily_drift_is_silent_until_it_adds_up(self):
        self.assertIsNone(self.journal.check_prices({k: v - 0.002 for k, v in OLD.items()}, "2027-01-01T00:01"))
        self.assertIsNotNone(self.journal.check_prices({k: v - 0.011 for k, v in OLD.items()}, "2027-01-06T00:01"))

    def test_unreadable_price_is_ignored(self):
        for bad in (None, "unavailable", float("nan"), 0):
            self.assertIsNone(self.journal.check_prices({**NEW, "Heures creuses": bad}, "2027-01-01T00:01"))
        self.assertIsNotNone(self.journal.check_prices(NEW, "2027-01-01T00:02"))

    def test_other_network_period_is_not_a_change_and_one_notice_per_day(self):
        self.assertIsNone(self.journal.check_prices(NEW, "2027-01-01T07:00", "pic"))
        self.journal.check_prices(NEW, "2027-01-01T11:00")
        self.assertIsNone(self.journal.check_prices(OLD, "2027-01-01T17:00", "pic"))
        self.assertEqual(self.journal.unread, 1)


class JournalTests(unittest.TestCase):
    def test_update_and_alert_are_announced_once(self):
        journal = notify.NotificationJournal()
        self.assertIsNotNone(journal.check_update("1.7.718", "1.7.719", "a"))
        self.assertIsNone(journal.check_update("1.7.718", "1.7.719", "b"))
        alert = [{"code": "pv", "titre": "Onduleur muet", "detail": "x"}]
        self.assertEqual(len(journal.check_alerts(alert, "a")), 1)
        self.assertEqual(journal.check_alerts(alert, "b"), [])

    def test_read_state_survives_restart(self):
        journal = notify.NotificationJournal()
        journal.check_update("1", "2", "a")
        journal.mark_all_read()
        other = notify.NotificationJournal()
        other.restore(journal.dump())
        self.assertEqual(other.unread, 0)
        self.assertIsNone(other.check_update("1", "2", "b"))
        self.assertEqual(other.add("alerte", "t", "m", "c")["id"], 2)

    def test_journal_is_bounded(self):
        journal = notify.NotificationJournal()
        for n in range(notify.MAX_ITEMS + 5):
            journal.add("alerte", str(n), "", "a")
        self.assertEqual(len(journal.items), notify.MAX_ITEMS)


class DashboardTests(unittest.TestCase):
    def test_both_dashboards_have_the_page_and_the_home_popup(self):
        for name in ("dashboard_v1.9.3.yaml", "dashboard_mobile_v1.9.3.yaml"):
            text = (PKG / "dashboard" / "versions" / name).read_text(encoding="utf-8")
            self.assertIn("path: notifications", text)
            self.assertIn("## 🔔 Du nouveau", text)
            self.assertLess(text.index("## 🔔 Du nouveau"), text.index("path: notifications"))


if __name__ == "__main__":
    unittest.main()
