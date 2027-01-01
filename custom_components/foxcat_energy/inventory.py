"""Inventaire des appareils et choix d'affichage (module pur, sans Home Assistant).

Le moteur publie ; les tableaux de bord ne font que lire. Les choix d'affichage
ne changent ni la mesure, ni la régulation, ni les protections.
"""
from __future__ import annotations

from typing import Any, Mapping

from .const import ACCOUNTING_APPLIANCE_LABELS

# Familles qu'un utilisateur peut masquer. Le réseau et les protections n'y sont pas.
DISPLAY_KEYS = ("display_solar", "display_battery", "display_vehicle", "display_machines")


def displayed(config: Mapping[str, Any], key: str) -> bool:
    """Affiché par défaut : seul un choix explicite « non » masque une famille."""
    return config.get(key) is not False


def appliance_definitions(machines: Any) -> list[tuple[str, str]]:
    """Appareils comptabilisés : les quatre d'origine puis chaque machine mesurée ajoutée."""
    definitions = list(ACCOUNTING_APPLIANCE_LABELS.items())
    definitions.extend(
        (machine.machine_id, machine.name)
        for machine in machines
        if machine.power_sensor and machine.machine_id not in ACCOUNTING_APPLIANCE_LABELS
    )
    return definitions


def appliance_inventory(machines: Any, today: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Nom, énergie et coût du jour de chaque appareil comptabilisé."""
    rows = []
    for appliance_id, name in appliance_definitions(machines):
        values = today.get(appliance_id, {})
        rows.append({
            "id": appliance_id,
            "name": name,
            "energy_kwh": round(float(values.get("energy_kwh") or 0.0), 3),
            "cost_eur": round(float(values.get("cost_eur") or 0.0), 3),
        })
    return rows
