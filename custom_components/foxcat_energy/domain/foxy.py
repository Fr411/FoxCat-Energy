"""Foxy : la phrase qui raconte ce que FoxCat fait, et la discussion avec l'IA.

Module pur, sans Home Assistant. Il lit les données déjà calculées par le moteur et n'en modifie
aucune : Foxy ne commande rien. L'IA n'est qu'un plus ; sans elle, la phrase du moteur est renvoyée.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

QUESTION_MAX_CHARS = 500
ANSWER_MAX_CHARS = 900
AI_TIMEOUT_S = 30.0
HISTORY_MAX = 4

# Bruit de mesure : en deçà, on ne parle pas d'injection ni d'achat.
_FLOW_W = 150.0


def _get(source: Any, key: str, default: Any = None) -> Any:
    if isinstance(source, dict):
        return source.get(key, default)
    return getattr(source, key, default)


def _num(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def _power(watts: float) -> str:
    """Puissance arrondie (évite une phrase qui change à chaque mesure)."""
    if abs(watts) >= 1000:
        return f"{watts / 1000:.1f} kW".replace(".", ",")
    return f"{int(round(watts / 100.0) * 100)} W"


def _names(rows: Iterable[str]) -> str:
    items = [str(row) for row in rows if str(row).strip()]
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " et " + items[-1]


def facts(data: dict[str, Any] | None) -> dict[str, Any]:
    """Résumé de la situation, à partir des données publiées par le moteur (clé absente = inconnue)."""
    data = data if isinstance(data, dict) else {}
    snap = data.get("snapshot")
    valid = bool(_get(snap, "valid", False))
    core = data.get("core") or {}
    prices = data.get("prices") or {}
    today = (data.get("accounting") or {}).get("today") or {}
    machines = [m for m in data.get("machines") or [] if isinstance(m, dict)]

    def watts(key: str) -> float | None:
        value = _num(_get(snap, key)) if valid else None
        return None if value is None else round(value / 50.0) * 50.0

    running = [m.get("name") for m in machines if m.get("cycle_active")]
    planned = []
    for machine in machines:
        deferred = machine.get("deferred") or {}
        if deferred.get("pending"):
            planned.append({"nom": machine.get("name"), "depart_prevu": _hhmm(deferred.get("planned_start"))})

    return {
        "mesures_valides": valid,
        "mode": (data.get("settings") or {}).get("mode"),
        "production_solaire_w": watts("pv_w"),
        "consommation_maison_w": watts("house_w"),
        "achat_reseau_w": watts("import_w"),
        "injection_reseau_w": watts("export_w"),
        "chauffe_eau_en_chauffe": bool(_get(snap, "boiler_on", False)) if valid else None,
        "chauffe_eau_temperature_c": _num(_get(snap, "boiler_temp_c")) if valid else None,
        "onduleur_niveau_pct": (data.get("pri") or {}).get("current_level"),
        "delestage_actif": bool((data.get("load_shed") or {}).get("active")),
        "delestage_raison": (data.get("load_shed") or {}).get("reason"),
        "appareils_en_cycle": running,
        "appareils_en_attente": planned,
        "prix_achat_eur_kwh": _num(prices.get("active_buy")),
        "prochain_prix_eur_kwh": _num(prices.get("next_buy")),
        "periode_tarifaire": prices.get("period"),
        "decision_economique": (data.get("status_summary") or {}).get("economic_decision"),
        "derniere_decision": core.get("last_reason"),
        "alertes": [
            {"titre": row.get("titre"), "gravite": row.get("severite")}
            for row in (data.get("health") or {}).get("alerts", [])
            if isinstance(row, dict)
        ],
        "aujourd_hui": {
            key: today.get(key)
            for key in ("house_kwh", "pv_kwh", "import_kwh", "export_kwh", "net_grid_cost_eur",
                        "autoconsumption_pct", "autonomy_pct", "foxcat_saving_eur")
            if _num(today.get(key)) is not None
        },
    }


def _hhmm(value: Any) -> str | None:
    if hasattr(value, "strftime"):
        return value.strftime("%H:%M")
    match = re.search(r"[T ](\d{2}:\d{2})", str(value or ""))
    return match.group(1) if match else None


def speak(data: dict[str, Any] | None) -> dict[str, str]:
    """Phrase et humeur de Foxy : le fait le plus important du moment l'emporte."""
    f = facts(data)

    def say(mood: str, message: str, topic: str) -> dict[str, str]:
        return {"humeur": mood, "message": message, "sujet": topic}

    serious = [a for a in f["alertes"] if a["gravite"] in ("CRITIQUE", "MAJEUR")]
    if serious:
        return say("inquiete", f"Attention : {serious[0]['titre']}.", "alerte")
    if not f["mesures_valides"]:
        return say("cherche", "J’attends des mesures fiables avant d’agir.", "mesures")
    if f["delestage_actif"]:
        return say("inquiete", "Je déleste pour soulager votre raccordement.", "delestage")
    if f["mode"] == "Manuel":
        return say("neutre", "Mode manuel : je vous laisse la main, je surveille.", "manuel")

    pv = f["production_solaire_w"] or 0.0
    bought = f["achat_reseau_w"] or 0.0
    sold = f["injection_reseau_w"] or 0.0
    if f["chauffe_eau_en_chauffe"]:
        temp = f["chauffe_eau_temperature_c"]
        water = f" ({temp:.0f} °C)" if temp is not None and temp > 0 else ""
        if bought < _FLOW_W and pv > _FLOW_W:
            return say("contente", f"Je chauffe l’eau{water} avec votre soleil.", "boiler_solaire")
        return say("explique", f"L’eau chauffe{water}, avec une part prise au réseau.", "boiler_reseau")
    if f["appareils_en_cycle"]:
        return say("explique", f"Cycle en cours : {_names(f['appareils_en_cycle'])}. Je le protège.", "cycle")
    level = _num(f["onduleur_niveau_pct"])
    if level is not None and 0 <= level < 100 and pv > _FLOW_W:
        return say("reflechit", f"Je limite l’onduleur à {level:.0f} % pour ne pas trop injecter.", "onduleur")
    if f["appareils_en_attente"]:
        first = f["appareils_en_attente"][0]
        when = f" : départ prévu à {first['depart_prevu']}" if first["depart_prevu"] else " : j’attends le bon moment"
        return say("reflechit", f"{first['nom']} en attente{when}.", "programme")
    if sold >= _FLOW_W:
        return say("saut" if sold >= 1500 else "contente",
                   f"Surplus solaire : {_power(sold)} partent au réseau.", "surplus")
    if pv > _FLOW_W and bought < _FLOW_W:
        return say("fiere", f"La maison tourne sur le soleil ({_power(pv)} produits).", "autonome")
    if bought >= _FLOW_W:
        price = f["prix_achat_eur_kwh"]
        tariff = f" à {price:.2f} €/kWh".replace(".", ",") if price is not None else ""
        if f["periode_tarifaire"] == "HC":
            return say("neutre", f"Heures creuses : {_power(bought)} achetés{tariff}.", "achat")
        return say("neutre", f"J’achète {_power(bought)} au réseau{tariff}.", "achat")
    return say("neutre", "Tout est calme, je veille.", "calme")


def clean_question(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:QUESTION_MAX_CHARS]


def build_prompt(question: str, situation: dict[str, Any], history: Iterable[tuple[str, str]] = (),
                 installation: str = "la maison") -> str:
    rows = "\n".join(f"- {key} : {value}" for key, value in situation.items() if value not in (None, [], {}))
    past = "\n".join(f"Question : {q}\nTa réponse : {a}" for q, a in list(history)[-HISTORY_MAX:])
    return (
        "Tu es Foxy, la petite renarde de FoxCat Energy, le gestionnaire d'énergie de "
        f"« {installation} ». Tu réponds en français, au féminin, avec chaleur et précision.\n"
        "Situation mesurée maintenant :\n"
        f"{rows}\n\n"
        + (f"Échanges précédents :\n{past}\n\n" if past else "")
        + f"Question de l'habitant : {question}\n\n"
        "Consignes : 2 à 4 phrases courtes, sans markdown. Appuie-toi uniquement sur les données ci-dessus ; "
        "si elles ne permettent pas de répondre, dis-le. N'invente aucun chiffre. Tu ne peux commander aucun "
        "appareil : ne prétends jamais avoir agi. Donne un conseil d'économie concret et prudent quand c'est utile."
    )


def sanitize_answer(raw: Any) -> str | None:
    if isinstance(raw, dict):
        raw = raw.get("data", raw.get("text", ""))
    if not isinstance(raw, str):
        return None
    text = re.sub(r"[*_`#]+", "", raw)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return None
    if len(text) > ANSWER_MAX_CHARS:
        cut = text[:ANSWER_MAX_CHARS]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        text = cut[: end + 1] if end >= 200 else cut.rstrip() + "…"
    return text
