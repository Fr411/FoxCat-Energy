"""Durée d'un cycle machine : durée saisie (théorique) comparée à la durée apprise (mesurée).

La durée saisie par l'utilisateur est le **minimum théorique** du programme. La durée apprise
sur les derniers cycles est un peu plus longue (imprécision des capteurs, phases d'attente).

Règle (additive, repli identique à l'ancien comportement si l'apprentissage manque) :

* pas assez de cycles ou pas de durée apprise  → durée saisie ;
* apprise dans [saisie × 0,7 ; saisie × 1,5]    → ``max(apprise, saisie)`` : jamais sous le minimum saisi ;
* apprise hors de cette plage                    → durée saisie, apprentissage signalé incohérent.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MIN_LEARNED_CYCLES = 3
LOW_RATIO = 0.7
HIGH_RATIO = 1.5

SOURCE_CONFIGURED = "DUREE_CONFIGUREE"
SOURCE_LEARNED = "APPRENTISSAGE_10_CYCLES"
SOURCE_INCOHERENT = "APPRENTISSAGE_INCOHERENT"


@dataclass(frozen=True)
class CycleDuration:
    minutes: float
    source: str
    configured_minutes: float
    learned_minutes: float | None
    ratio: float | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "minutes": round(self.minutes, 1),
            "source": self.source,
            "configured_minutes": round(self.configured_minutes, 1),
            "learned_minutes": None if self.learned_minutes is None else round(self.learned_minutes, 1),
            "ratio": None if self.ratio is None else round(self.ratio, 2),
        }


def effective_cycle_duration(
    configured_minutes: float,
    learned_seconds: Any,
    retained_cycles: Any = None,
) -> CycleDuration:
    """Durée effective (minutes) d'un cycle, voir le module."""
    configured = max(float(configured_minutes or 0.0), 1.0)
    cycles_ok = not isinstance(retained_cycles, (int, float)) or retained_cycles >= MIN_LEARNED_CYCLES
    if not cycles_ok or not isinstance(learned_seconds, (int, float)) or learned_seconds <= 0:
        return CycleDuration(configured, SOURCE_CONFIGURED, configured, None, None)
    learned = float(learned_seconds) / 60.0
    ratio = learned / configured
    if ratio < LOW_RATIO or ratio > HIGH_RATIO:
        return CycleDuration(configured, SOURCE_INCOHERENT, configured, learned, ratio)
    return CycleDuration(max(learned, configured), SOURCE_LEARNED, configured, learned, ratio)
