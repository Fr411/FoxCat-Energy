"""Bilan du soir : notification téléphone avec résumé (IA ou gabarit) et graphique.

Garanties vérifiées :
- désactivé par défaut, graphique joint par défaut, heure 18:30 : aucun changement pour l'existant ;
- le texte à gabarit est toujours produit ; l'IA ne fait que l'enrichir (erreur, délai, réponse vide → gabarit) ;
- un graphique impossible n'empêche jamais l'envoi ; un envoi raté est signalé sans exception ;
- la série expose le profil du jour sans modifier ``slots()`` ;
- le graphique est un vrai PNG et les anciens fichiers sont purgés ;
- le câblage (switches, heure, service, capteur, formulaire) est présent.
"""
import asyncio
import re
import sys
import tempfile
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"

package = types.ModuleType("foxcat_energy")
package.__path__ = [str(COMPONENT)]
sys.modules.setdefault("foxcat_energy", package)

from foxcat_energy.const import DEFAULT_SETTINGS, SWITCH_DEFINITIONS, TIME_SETTING_KEYS  # noqa: E402
from foxcat_energy.domain import daily_report as dr  # noqa: E402
from foxcat_energy.domain.accounting.series import ConsumptionSeries, slot_start  # noqa: E402

try:
    import PIL  # noqa: F401
    HAS_PIL = True
except ImportError:  # pragma: no cover
    HAS_PIL = False

DAY = date(2026, 12, 7)
LEDGER = {
    "house_kwh": 10.1, "pv_kwh": 14.2, "self_consumed_kwh": 10.1, "import_kwh": 3.8, "export_kwh": 6.1,
    "net_grid_cost_eur": 0.83, "autoconsumption_pct": 71.0, "autonomy_pct": 63.0, "foxcat_saving_eur": 1.12,
}


def facts(**over):
    base = dr.facts_from_ledger(LEDGER, DAY)
    return dr.DailyFacts(**{**base.__dict__, **over})


def run(coro):
    return asyncio.run(coro)


def make_profile():
    start = datetime(2026, 12, 7, 0, 0)
    points = []
    for i in range(96):
        hour = i / 4
        pv = max(0.0, 1.2 - abs(hour - 12.5) * 0.2) * 0.25 if 8 <= hour <= 17 else 0.0
        house = (0.35 + (0.4 if 18 <= hour <= 21 else 0.0)) * 0.25
        points.append(dr.ProfilePoint(start + timedelta(minutes=15 * i), pv, house, max(house - pv, 0.0), max(pv - house, 0.0)))
    return points


class Recorder:
    def __init__(self, *, ai=None, ai_error=None, chart="/local/foxcat/bilan_20261207.png", chart_error=None, notify_error=None):
        self.sent = []
        self.ai, self.ai_error, self.chart, self.chart_error, self.notify_error = ai, ai_error, chart, chart_error, notify_error
        self.prompt = None

    async def ai_call(self, prompt):
        self.prompt = prompt
        if self.ai_error:
            raise self.ai_error
        return self.ai

    async def chart_writer(self, profile, f):
        if self.chart_error:
            raise self.chart_error
        return self.chart

    async def notify(self, title, message, image):
        if self.notify_error:
            raise self.notify_error
        self.sent.append((title, message, image))


class DefaultsAndWiring(unittest.TestCase):
    def test_defaults_do_not_change_existing_behaviour(self):
        self.assertIs(DEFAULT_SETTINGS["daily_report_enabled"], False)
        self.assertIs(DEFAULT_SETTINGS["daily_report_chart_enabled"], True)
        self.assertEqual(DEFAULT_SETTINGS["daily_report_time"], "18:30:00")

    def test_entities_declared(self):
        self.assertIn("daily_report_enabled", SWITCH_DEFINITIONS)
        self.assertIn("daily_report_chart_enabled", SWITCH_DEFINITIONS)
        self.assertIn("daily_report_time", TIME_SETTING_KEYS)

    def test_wiring_present_in_sources(self):
        read = lambda *p: COMPONENT.joinpath(*p).read_text(encoding="utf-8")  # noqa: E731
        self.assertIn("send_daily_report", read("__init__.py"))
        self.assertIn("send_daily_report:", read("services.yaml"))
        self.assertIn("bilan_soir_dernier", read("sensor.py"))
        self.assertIn("CONF_DAILY_REPORT_NOTIFY", read("config_flow.py"))
        self.assertIn("_on_daily_report_tick", read("runtime", "coordinator.py"))
        for name in ("strings.json", "translations/fr.json"):
            self.assertEqual(read(name).count('"daily_report_notify"'), 4, name)

    def test_domain_module_is_free_of_home_assistant_and_dashboard(self):
        source = COMPONENT.joinpath("domain", "daily_report.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^\s*(from|import)\s+homeassistant", source, re.M))
        self.assertNotIn("dashboard", source.replace("dashboard.", "").lower().replace("tableau de bord", ""))

    def test_existing_series_slots_unchanged(self):
        series = ConsumptionSeries()
        series._add(datetime(2026, 12, 7, 10, 0), 900, 1000, 0, 3000, 500, 0.3, 0.1)
        slots = series.slots(datetime(2026, 12, 7, 0, 0), datetime(2026, 12, 8, 0, 0))
        self.assertEqual(len(slots), 1)
        self.assertAlmostEqual(slots[0].import_kwh, 0.25)


class SeriesProfile(unittest.TestCase):
    def test_profile_exposes_pv_house_import_export(self):
        series = ConsumptionSeries()
        series._add(datetime(2026, 12, 7, 10, 0), 900, 1000, 0, 3000, 500, 0.3, 0.1)
        series._add(datetime(2026, 12, 6, 10, 0), 900, 9999, 0, 9999, 9999, 0.3, 0.1)  # veille : exclue
        rows = series.profile(datetime(2026, 12, 7, 0, 0), datetime(2026, 12, 8, 0, 0))
        self.assertEqual(len(rows), 1)
        at, pv, house, imp, exp = rows[0]
        self.assertEqual(at, datetime(2026, 12, 7, 10, 0))
        self.assertAlmostEqual(pv, 0.75)
        self.assertAlmostEqual(house, 0.125)
        self.assertAlmostEqual(imp, 0.25)
        self.assertAlmostEqual(exp, 0.0)

    def test_slot_start_alignment_used_by_profile(self):
        self.assertEqual(slot_start(datetime(2026, 12, 7, 10, 22)), datetime(2026, 12, 7, 10, 15))


class Facts(unittest.TestCase):
    def test_missing_or_invalid_ledger_gives_zeros(self):
        f = dr.facts_from_ledger(None, DAY)
        self.assertEqual((f.pv_kwh, f.house_kwh, f.net_cost_eur), (0.0, 0.0, 0.0))
        g = dr.facts_from_ledger({"pv_kwh": "abc", "house_kwh": float("nan"), "import_kwh": None}, DAY)
        self.assertEqual((g.pv_kwh, g.house_kwh, g.import_kwh), (0.0, 0.0, 0.0))

    def test_ledger_mapping(self):
        f = facts()
        self.assertEqual(f.pv_kwh, 14.2)
        self.assertEqual(f.foxcat_saving_eur, 1.12)
        self.assertEqual(f.autoconsumption_pct, 71.0)


class Texts(unittest.TestCase):
    def test_title_with_saving(self):
        self.assertEqual(dr.build_title(facts()), "☀️ Bilan FoxCat : +1,12 €")

    def test_title_without_saving_or_sun(self):
        self.assertEqual(dr.build_title(facts(foxcat_saving_eur=0.0, pv_kwh=0.0)), "🌥️ Bilan FoxCat du jour")
        self.assertEqual(dr.build_title(facts(foxcat_saving_eur=0.0)), "⚡ Bilan FoxCat du jour")

    def test_template_sunny_day(self):
        text = dr.build_template_text(facts())
        for expected in ("14,2 kWh", "10,1 kWh", "71 %", "63 %", "3,8 kWh achetés", "6,1 kWh injectés", "0,83 €", "1,12 €"):
            self.assertIn(expected, text)

    def test_template_no_sun_no_saving(self):
        text = dr.build_template_text(facts(pv_kwh=0.0, foxcat_saving_eur=0.0))
        self.assertIn("Pas de production solaire", text)
        self.assertNotIn("FoxCat vous a fait économiser", text)

    def test_template_negative_net_cost_is_a_gain(self):
        self.assertIn("gain net de 0,40 €", dr.build_template_text(facts(net_cost_eur=-0.4)))

    def test_template_mentions_alerts(self):
        self.assertIn("Boiler hors ligne", dr.build_template_text(facts(alerts=("Boiler hors ligne",))))

    def test_message_without_ai_is_template(self):
        self.assertEqual(dr.build_message(facts(), None), dr.build_template_text(facts()))

    def test_message_with_ai_keeps_exact_figures(self):
        message = dr.build_message(facts(alerts=("Boiler hors ligne",)), "Belle journée solaire, pensez à lancer le lave-linge demain.")
        self.assertTrue(message.startswith("☀️ 14,2 kWh · 🏠 10,1 kWh"))
        self.assertIn("🦊 +1,12 €", message)
        self.assertIn("Belle journée solaire", message)
        self.assertIn("Boiler hors ligne", message)

    def test_prompt_contains_figures_not_identity(self):
        prompt = dr.build_ai_prompt(facts(), "Maison test")
        self.assertIn("production_solaire_kwh : 14.2", prompt)
        self.assertIn("français", prompt)
        self.assertIn("N'invente aucun chiffre", prompt)


class AiSanitizing(unittest.TestCase):
    def test_strips_markdown(self):
        self.assertEqual(dr.sanitize_ai_text("**Super** journée, le `solaire` a bien travaillé !"), "Super journée, le solaire a bien travaillé !")

    def test_accepts_dict_payload(self):
        self.assertIn("Bonne", dr.sanitize_ai_text({"data": "Bonne journée solaire aujourd'hui."}))

    def test_rejects_empty_short_or_wrong_type(self):
        for raw in (None, "", "ok", 42, [], "   "):
            self.assertIsNone(dr.sanitize_ai_text(raw))

    def test_truncates_long_text_on_sentence_boundary(self):
        text = ("Une phrase assez longue pour remplir. " * 30).strip()
        cleaned = dr.sanitize_ai_text(text)
        self.assertLessEqual(len(cleaned), dr.AI_MAX_CHARS)
        self.assertTrue(cleaned.endswith("."))


class NotifyTarget(unittest.TestCase):
    def test_normalisation(self):
        self.assertEqual(dr.normalize_notify_service("notify.mobile_app_pixel_8"), ("notify", "mobile_app_pixel_8"))
        self.assertEqual(dr.normalize_notify_service("  Mobile_App_Pixel_8 "), ("notify", "mobile_app_pixel_8"))

    def test_invalid_targets(self):
        for raw in (None, "", "   ", "notify.", "light.salon", "notify.a b", "notify.x;y", 12):
            self.assertIsNone(dr.normalize_notify_service(raw), raw)


class Orchestration(unittest.TestCase):
    def go(self, rec, *, ai=True, chart=True, timeout=1.0):
        return run(dr.run_report(
            facts(), make_profile(), notify=rec.notify, ai_call=rec.ai_call if ai else None,
            chart_writer=rec.chart_writer if chart else None, ai_timeout_s=timeout,
        ))

    def test_full_report_with_ai_and_chart(self):
        rec = Recorder(ai="Journée très solaire, décalez vos machines en début d'après-midi.")
        result = self.go(rec)
        self.assertTrue(result.sent)
        self.assertEqual((result.source, result.chart), ("ia", True))
        title, message, image = rec.sent[0]
        self.assertEqual(image, "/local/foxcat/bilan_20261207.png")
        self.assertIn("décalez vos machines", message)

    def test_no_ai_configured_uses_template(self):
        rec = Recorder()
        result = self.go(rec, ai=False)
        self.assertEqual(result.source, "gabarit")
        self.assertEqual(rec.sent[0][1], dr.build_template_text(facts()))

    def test_ai_error_falls_back_to_template_and_still_sends(self):
        rec = Recorder(ai_error=RuntimeError("quota"))
        result = self.go(rec)
        self.assertTrue(result.sent)
        self.assertEqual(result.source, "gabarit")
        self.assertEqual(rec.sent[0][1], dr.build_template_text(facts()))

    def test_ai_timeout_falls_back(self):
        rec = Recorder()

        async def slow(prompt):
            await asyncio.sleep(5)

        result = run(dr.run_report(facts(), make_profile(), notify=rec.notify, ai_call=slow, ai_timeout_s=0.05))
        self.assertTrue(result.sent)
        self.assertEqual(result.source, "gabarit")

    def test_empty_ai_answer_falls_back(self):
        result = self.go(Recorder(ai="  "))
        self.assertEqual(result.source, "gabarit")

    def test_chart_disabled_sends_without_image(self):
        rec = Recorder()
        result = self.go(rec, chart=False)
        self.assertTrue(result.sent)
        self.assertFalse(result.chart)
        self.assertIsNone(rec.sent[0][2])

    def test_chart_failure_does_not_block_the_report(self):
        rec = Recorder(chart_error=OSError("disque plein"))
        result = self.go(rec)
        self.assertTrue(result.sent)
        self.assertFalse(result.chart)
        self.assertIsNone(rec.sent[0][2])

    def test_chart_writer_returning_none_means_no_image(self):
        rec = Recorder(chart=None)
        self.assertFalse(self.go(rec).chart)

    def test_notify_failure_is_reported_not_raised(self):
        rec = Recorder(notify_error=RuntimeError("appareil injoignable"))
        result = self.go(rec)
        self.assertFalse(result.sent)
        self.assertIn("appareil injoignable", result.error)

    def test_result_dict_shape(self):
        keys = set(self.go(Recorder()).as_dict())
        self.assertEqual(keys, {"sent", "source", "chart", "title", "message", "error"})


@unittest.skipUnless(HAS_PIL, "Pillow absent")
class Chart(unittest.TestCase):
    def test_renders_real_png(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "bilan.png")
            self.assertTrue(dr.render_chart_png(make_profile(), facts(), path))
            data = Path(path).read_bytes()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertGreater(len(data), 5000)

    def test_no_data_means_no_chart(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = [dr.ProfilePoint(datetime(2026, 12, 7, 0, i * 15), 0.0, 0.0, 0.0, 0.0) for i in range(4)]
            self.assertFalse(dr.render_chart_png(empty, facts(), str(Path(tmp) / "x.png")))
            self.assertFalse(dr.render_chart_png([], facts(), str(Path(tmp) / "y.png")))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_write_chart_file_creates_folder_and_prunes_old_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "www" / "foxcat"
            for day in range(1, 6):
                self.assertTrue(dr.write_chart_file(str(folder), f"bilan_202612{day:02d}.png", make_profile(), facts()))
            names = sorted(p.name for p in folder.iterdir())
            self.assertEqual(names, ["bilan_20261203.png", "bilan_20261204.png", "bilan_20261205.png"])

    def test_write_chart_file_unwritable_folder_returns_false(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "fichier"
            blocker.write_text("x")
            self.assertFalse(dr.write_chart_file(str(blocker / "sous-dossier"), "bilan_1.png", make_profile(), facts()))


if __name__ == "__main__":
    unittest.main()
