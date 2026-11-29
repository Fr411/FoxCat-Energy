"""Cohérence des températures du boiler : la sécurité doit rester au-dessus des consignes de chauffe.

Avant ce contrôle, une sécurité à 50 °C avec un boost à 65 °C était acceptée : la chauffe s'arrêtait
dès 50 °C, puis l'alerte critique « Coupez l'alimentation » se levait alors que le boiler fonctionnait
normalement. La sécurité n'est jamais relevée automatiquement (elle protège le matériel) : ce sont les
consignes de confort et de boost qui sont ramenées sous elle.
"""
from __future__ import annotations

from typing import Any, MutableMapping

SAFETY_MARGIN_C = 2.0
SAFETY_KEY = "boiler_temp_safety_c"
CAPPED_KEYS = ("boiler_temp_boost_c", "boiler_temp_normal_c")


def reconcile_boiler_temperatures(settings: MutableMapping[str, Any]) -> dict[str, float]:
    """Plafonne boost et confort à ``sécurité - marge`` ; renvoie ``{clé: ancienne valeur}`` des clés modifiées."""
    try:
        ceiling = float(settings[SAFETY_KEY]) - SAFETY_MARGIN_C
    except (KeyError, TypeError, ValueError):
        return {}
    changed: dict[str, float] = {}
    for key in CAPPED_KEYS:
        try:
            value = float(settings[key])
        except (KeyError, TypeError, ValueError):
            continue
        if value > ceiling:
            changed[key] = value
            settings[key] = ceiling
    return changed
