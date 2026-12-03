"""Pont unique entre le moteur FoxCat Energy et la visualisation (dashboards).

LOI 2 (voir CLAUDE-IA.md) : le moteur fonctionne sans dashboard. Ce module est
le SEUL point par lequel le moteur peut toucher à ``dashboard/``. Chaque accès
est paresseux et protégé : si la visualisation est absente, cassée ou lente, le
moteur reçoit une valeur neutre et continue à réguler.

Ce module n'importe rien de Home Assistant au niveau module.
"""
from __future__ import annotations

import importlib
import logging
from typing import Any

_LOGGER = logging.getLogger(__name__)
_NO_DASHBOARD = "Non installé"


def _dashboard() -> Any | None:
    """Module de visualisation, ou ``None`` s'il est indisponible."""
    try:
        return importlib.import_module(f"{__package__}.dashboard.dashboard")
    except Exception as err:  # noqa: BLE001 - la visualisation ne doit jamais casser le moteur
        _LOGGER.debug("Visualisation FoxCat indisponible : %s", err)
        return None


def available() -> bool:
    return _dashboard() is not None


def refresh_cache(hass: Any) -> None:
    module = _dashboard()
    if module is None:
        return
    try:
        module.refresh_dashboard_cache(hass)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Actualisation de la visualisation impossible : %s", err)


def active_version() -> str:
    """Version de dashboard active, pour l'affichage uniquement."""
    module = _dashboard()
    if module is None:
        return _NO_DASHBOARD
    try:
        return str(module.cached_dashboard_status().get("active_version") or _NO_DASHBOARD)
    except Exception:  # noqa: BLE001
        return _NO_DASHBOARD


async def async_ensure(hass: Any, entry: Any, config: dict[str, Any]) -> list[str]:
    """Crée les dashboards manquants. Ne lève jamais : retourne la liste des fichiers créés."""
    module = _dashboard()
    if module is None:
        return []
    try:
        return list(await module.async_ensure_dashboards(hass, entry, config))
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Impossible de générer les dashboards FoxCat Energy : %s", err)
        return []
