"""Journal des erreurs FoxCat : un journal par moteur et un journal global.

Chaque entrée dit quand, dans quel moteur, quel code, quelle gravité et quel texte.
Les entrées consécutives identiques sont regroupées (compteur ``n``) pour ne pas
noyer le journal. Les journaux sont bornés et se sérialisent pour survivre à un
redémarrage de Home Assistant.

Module pur : aucune dépendance Home Assistant.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime
from typing import Any, Iterable

ENGINES: dict[str, str] = {
    "boiler": "Boiler",
    "onduleur": "Onduleur",
    "machines": "Machines",
    "ems": "Mesures EMS",
    "tarification": "Tarification",
    "systeme": "Système",
}

RAISED = "APPARU"
CLEARED = "RESOLU"
EVENT = "EVENEMENT"

MAX_PER_ENGINE = 30
MAX_GLOBAL = 100
VIEW_PER_ENGINE = 15      # entrées exposées en attribut par moteur
VIEW_GLOBAL = 30          # entrées exposées en attribut pour le journal global

# Alerte de santé -> moteur qui la porte (le reste va dans « systeme »).
ALERT_ENGINE: dict[str, str] = {
    "EMS_AVEUGLE": "ems",
    "METRONOME_SECOURS": "ems",
    "BOILER_SURCHAUFFE": "boiler",
    "BOILER_SONDE_SECURITE_HS": "boiler",
    "BOILER_SONDE_HS": "boiler",
    "ACTIONNEUR_ECHEC": "boiler",
    "PRI_ILLISIBLE": "onduleur",
    "PRIX_INDISPONIBLES": "tarification",
    "MACHINE_INDISPONIBLE": "machines",
    "DELESTAGE_ACTIF": "machines",
}


def engine_for_alert(code: str) -> str:
    return ALERT_ENGINE.get(code, "systeme")


class ErrorJournal:
    """Journaux bornés par moteur, plus un journal global dans l'ordre d'arrivée."""

    def __init__(self) -> None:
        self._engines: dict[str, deque[dict[str, Any]]] = {
            key: deque(maxlen=MAX_PER_ENGINE) for key in ENGINES
        }
        self._global: deque[dict[str, Any]] = deque(maxlen=MAX_GLOBAL)
        self.total: dict[str, int] = {key: 0 for key in ENGINES}

    def record(
        self,
        now: datetime,
        engine: str,
        code: str,
        severity: str,
        message: str,
        state: str = EVENT,
        source: str = "moteur",
    ) -> dict[str, Any]:
        """Ajoute une entrée à son moteur et au journal global ; renvoie l'entrée."""
        if engine not in self._engines:
            engine = "systeme"
        stamp = now.isoformat()
        entry = {
            "heure": stamp, "moteur": engine, "code": code, "gravite": severity,
            "etat": state, "message": str(message)[:300], "source": source, "n": 1,
        }
        self.total[engine] += 1
        for log in (self._engines[engine], self._global):
            last = log[-1] if log else None
            if last and all(last[k] == entry[k] for k in ("moteur", "code", "gravite", "etat", "message", "source")):
                last["n"] += 1
                last["heure"] = stamp
            else:
                log.append(dict(entry))
        return entry

    def engine_entries(self, engine: str, limit: int = VIEW_PER_ENGINE) -> list[dict[str, Any]]:
        """Entrées d'un moteur, la plus récente en premier."""
        return list(reversed(self._engines.get(engine, ())))[:limit]

    def global_entries(self, limit: int = VIEW_GLOBAL) -> list[dict[str, Any]]:
        return list(reversed(self._global))[:limit]

    def view(self) -> dict[str, Any]:
        """Données publiées au coordinateur (lues par les capteurs)."""
        return {
            "global": {"count": len(self._global), "entries": self.global_entries(), "last": self._last(self._global)},
            "engines": {
                key: {
                    "label": label, "count": len(self._engines[key]), "total": self.total[key],
                    "entries": self.engine_entries(key), "last": self._last(self._engines[key]),
                }
                for key, label in ENGINES.items()
            },
        }

    @staticmethod
    def _last(log: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
        entries = list(log)
        return dict(entries[-1]) if entries else None

    def dump(self) -> dict[str, Any]:
        return {
            "engines": {key: list(log) for key, log in self._engines.items()},
            "global": list(self._global),
            "total": dict(self.total),
        }

    def restore(self, raw: Any) -> None:
        """Recharge un journal sauvegardé ; une donnée illisible laisse un journal vide."""
        if not isinstance(raw, dict):
            return
        try:
            for key, rows in (raw.get("engines") or {}).items():
                if key in self._engines and isinstance(rows, list):
                    self._engines[key].extend(row for row in rows if isinstance(row, dict))
            self._global.extend(row for row in (raw.get("global") or []) if isinstance(row, dict))
            for key, value in (raw.get("total") or {}).items():
                if key in self.total:
                    self.total[key] = int(value)
        except (TypeError, ValueError):
            self.__init__()  # type: ignore[misc]
