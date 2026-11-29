"""Normalisation de l'unité d'un prix lu sur un capteur : tout est ramené en €/kWh.

Un capteur en €/MWh ou en c€/kWh lu tel quel donnait des prix 1000 ou 100 fois trop grands : toutes
les bandes de prix, blocages et comparaisons devenaient faux, sans alerte. Un prix qui reste
invraisemblable après conversion (plus de 5 €/kWh en valeur absolue) est refusé plutôt que deviné.
"""
from __future__ import annotations

import math

MAX_PLAUSIBLE_EUR_KWH = 5.0


def unit_divisor(unit: object) -> float:
    """Diviseur à appliquer pour obtenir des €/kWh (1 si l'unité est inconnue ou déjà en €/kWh)."""
    text = str(unit or "").strip().lower().replace(" ", "").replace("€", "eur").replace("¢", "c")
    if not text:
        return 1.0
    if "mwh" in text:
        return 1000.0
    if text.startswith(("c/", "ct", "cent", "ceur", "eurc", "eurcent")) and "kwh" in text:
        return 100.0
    return 1.0


def normalize_price(value: float | None, unit: object = None) -> float | None:
    """Prix en €/kWh, ou ``None`` si la valeur est absente, non finie ou invraisemblable."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    number /= unit_divisor(unit)
    if abs(number) > MAX_PLAUSIBLE_EUR_KWH:
        return None
    return number
