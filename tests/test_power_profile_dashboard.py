"""Carte « Power Profile » de l'onglet Machines (dashboards 1.9.0).

Visualisation pure (LOI 2) : elle ne lit que des entités du moteur. On vérifie que
la carte est présente sur la tablette et le mobile, et que chaque rôle ``[[foxcat:...]]``
qu'elle utilise est déclaré par le moteur (registre, lu dans le source : pas besoin de HA).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

BASE = Path(__file__).parent.parent / "custom_components/foxcat_energy"
VERSIONS = BASE / "dashboard/versions"
FILES = ["dashboard_v1.9.0.yaml", "dashboard_mobile_v1.9.0.yaml"]
APPLIANCES = ("boiler", "washer", "dryer", "dishwasher")


@pytest.mark.parametrize("name", FILES)
def test_carte_presente_une_seule_fois(name):
    text = (VERSIONS / name).read_text(encoding="utf-8")
    assert text.count("POWER PROFILE") == 1
    assert "window.__fcPPmode" in text  # bascule barres / roue mémorisée


@pytest.mark.parametrize("name", FILES)
def test_roles_utilises_declares_par_le_moteur(name):
    text = (VERSIONS / name).read_text(encoding="utf-8")
    zone = text[text.index("POWER PROFILE") :][:20000]
    roles = set(re.findall(r"\[\[foxcat:((?:accounting\.appliance|energy)\.[a-z_.]+)\]\]", zone))
    attendus = {f"accounting.appliance.{a}.{p}_today" for a in APPLIANCES for p in ("hp", "hc")}
    attendus |= {"energy.pv_power", "energy.house_power", "energy.grid_import", "energy.grid_export"}
    assert attendus <= roles

    registre = (BASE / "runtime/registry.py").read_text(encoding="utf-8")
    for role in attendus:
        if role.startswith("accounting.appliance."):
            # déclaré par la boucle `for _appliance_id in (...)` du registre
            assert "accounting.appliance.{_appliance_id}.hp_today" in registre
            assert "accounting.appliance.{_appliance_id}.hc_today" in registre
        else:
            assert f'"{role}"' in registre, role
