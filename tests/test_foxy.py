"""Foxy : phrase du moteur, faits envoyés à l'IA, et branchement (lecture seule)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parents[1] / "custom_components" / "foxcat_energy"
spec = importlib.util.spec_from_file_location("foxy_pure", PKG / "domain" / "foxy.py")
foxy = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = foxy
spec.loader.exec_module(foxy)


def _data(**snap):
    base = {"valid": True, "pv_w": 0, "house_w": 400, "import_w": 0, "export_w": 0, "boiler_on": False, "boiler_temp_c": 52}
    return {"snapshot": {**base, **snap}, "pri": {"current_level": 100}, "settings": {"mode": "Éco"}}


def test_phrase_suit_le_fait_du_moment():
    assert foxy.speak(_data(pv_w=2500, boiler_on=True))["sujet"] == "boiler_solaire"
    assert foxy.speak(_data(import_w=2000, boiler_on=True))["sujet"] == "boiler_reseau"
    assert foxy.speak(_data(pv_w=3000, export_w=1800))["sujet"] == "surplus"
    assert foxy.speak(_data(import_w=900))["sujet"] == "achat"
    assert foxy.speak(_data())["sujet"] == "calme"


def test_alerte_et_mesures_invalides_passent_devant():
    data = _data(pv_w=3000, export_w=1800)
    data["health"] = {"alerts": [{"titre": "Compteur muet", "severite": "CRITIQUE"}]}
    assert foxy.speak(data)["message"] == "Attention : Compteur muet."
    assert foxy.speak(_data(valid=False))["sujet"] == "mesures"


def test_donnees_absentes_sans_erreur_ni_chiffre_invente():
    assert foxy.speak(None)["sujet"] == "mesures"
    assert foxy.facts({})["production_solaire_w"] is None


def test_cycle_et_programme():
    data = _data()
    data["machines"] = [{"name": "Lave-linge", "cycle_active": True}]
    assert "Lave-linge" in foxy.speak(data)["message"]
    data["machines"] = [{"name": "Sèche-linge", "deferred": {"pending": True, "planned_start": "2026-12-22T22:15:00+01:00"}}]
    assert "22:15" in foxy.speak(data)["message"]


def test_invite_et_reponse_bornees():
    prompt = foxy.build_prompt(foxy.clean_question("  Que   se passe-t-il ? "), foxy.facts(_data()), [("a", "b")])
    assert "Que se passe-t-il ?" in prompt and "Tu ne peux commander aucun appareil" in prompt
    assert len(foxy.clean_question("x" * 2000)) == foxy.QUESTION_MAX_CHARS
    assert foxy.sanitize_answer(None) is None
    assert len(foxy.sanitize_answer("Phrase. " * 400)) <= foxy.ANSWER_MAX_CHARS


def test_foxy_ne_commande_rien():
    source = (PKG / "runtime" / "coordinator.py").read_text(encoding="utf-8")
    body = source[source.index("async def async_ask_foxy"):source.index("async def async_analyze_solar")]
    assert body.count("services.async_call") == 1 and '"ai_task", "generate_data"' in body
    assert "settings[" not in body
