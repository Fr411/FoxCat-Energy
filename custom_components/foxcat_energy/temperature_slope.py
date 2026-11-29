"""Pente de température (°C/h) du salon et de la moyenne de la maison.

Aucun import Home Assistant : tout est testable unitairement. Le coordinateur lit les
capteurs de température, appelle :meth:`SlopeTracker.add` à chaque mise à jour et publie
le résultat dans des capteurs. FoxCat n'écrit rien : c'est une mesure.

La pente est la droite des moindres carrés sur une fenêtre glissante (30 min par défaut),
pas la différence entre deux mesures : elle ne saute donc pas à chaque arrondi du capteur.
L'historique n'est conservé qu'en mémoire : la pente réapparaît ~10 min après un redémarrage.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from typing import Any, Iterable, Mapping

# Clés de configuration (options de l'entrée).
CONF_SLOPE_SALON_SENSOR = "slope_salon_sensor"
CONF_SLOPE_HOUSE_SENSORS = "slope_house_sensors"
CONF_SLOPE_WINDOW_MIN = "slope_window_min"

DEFAULT_WINDOW_MIN = 30.0
MIN_WINDOW_MIN = 10.0
MAX_WINDOW_MIN = 120.0
# Une pente n'est donnée qu'avec au moins 3 mesures couvrant au moins ce temps (s) :
# en dessous, quelques secondes de bruit donneraient des dizaines de °C/h.
MIN_SAMPLES = 3
MIN_SPAN_S = 600.0
# Écart (°C/h) en dessous duquel la température est dite stable.
STABLE_BAND_C_PER_H = 0.2

TREND_UP = "monte"
TREND_DOWN = "baisse"
TREND_STABLE = "stable"


def _finite(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def entity_ids_from(value: Any) -> list[str]:
    """Liste d'identifiants sans vides ni doublons ; accepte une chaîne ou une liste."""
    if value is None:
        return []
    items: Iterable[Any] = [value] if isinstance(value, str) else value
    seen: list[str] = []
    for item in items:
        entity_id = "" if item is None else str(item).strip()
        if entity_id and entity_id not in seen:
            seen.append(entity_id)
    return seen


@dataclass(frozen=True, slots=True)
class SlopeConfig:
    salon_sensor: str
    house_sensors: tuple[str, ...]
    window_s: float

    @classmethod
    def from_settings(cls, settings: Mapping[str, Any], config: Mapping[str, Any] | None = None) -> "SlopeConfig":
        """``settings`` prime sur ``config`` (même règle que le décalage de consigne)."""
        config = config or {}

        def pick(key: str, default: Any) -> Any:
            return settings[key] if key in settings else config.get(key, default)

        minutes = _finite(pick(CONF_SLOPE_WINDOW_MIN, DEFAULT_WINDOW_MIN))
        minutes = DEFAULT_WINDOW_MIN if minutes is None else min(max(minutes, MIN_WINDOW_MIN), MAX_WINDOW_MIN)
        salon = entity_ids_from(pick(CONF_SLOPE_SALON_SENSOR, ""))
        return cls(
            salon_sensor=salon[0] if salon else "",
            house_sensors=tuple(entity_ids_from(pick(CONF_SLOPE_HOUSE_SENSORS, []))),
            window_s=minutes * 60.0,
        )


def mean(values: Iterable[float | None]) -> float | None:
    """Moyenne des valeurs disponibles ; ``None`` si aucune n'est lisible."""
    usable = [v for v in (_finite(item) for item in values) if v is not None]
    return sum(usable) / len(usable) if usable else None


def trend(slope_c_per_h: float | None) -> str | None:
    if slope_c_per_h is None:
        return None
    if slope_c_per_h > STABLE_BAND_C_PER_H:
        return TREND_UP
    if slope_c_per_h < -STABLE_BAND_C_PER_H:
        return TREND_DOWN
    return TREND_STABLE


class SlopeTracker:
    """Mesures récentes d'une température et pente (°C/h) sur la fenêtre glissante."""

    def __init__(self) -> None:
        self._samples: deque[tuple[float, float]] = deque()

    def __len__(self) -> int:
        return len(self._samples)

    def add(self, ts: float, value: float | None, window_s: float) -> None:
        """Ajoute une mesure (ignorée si illisible ou antérieure à la dernière) et purge la fenêtre.

        Une mesure illisible n'efface rien : la pente se calcule sur les mesures valides, et
        redevient indisponible d'elle-même quand elles sortent de la fenêtre.
        """
        reading = _finite(value)
        stamp = _finite(ts)
        if stamp is not None and (not self._samples or stamp > self._samples[-1][0]):
            if reading is not None:
                self._samples.append((stamp, reading))
        if stamp is not None:
            while self._samples and self._samples[0][0] < stamp - window_s:
                self._samples.popleft()

    def clear(self) -> None:
        self._samples.clear()

    def slope_c_per_h(self) -> float | None:
        """Pente des moindres carrés en °C/h ; ``None`` tant que l'historique est trop court."""
        if len(self._samples) < MIN_SAMPLES:
            return None
        first, last = self._samples[0][0], self._samples[-1][0]
        if last - first < MIN_SPAN_S:
            return None
        count = len(self._samples)
        mean_t = sum(t for t, _ in self._samples) / count
        mean_v = sum(v for _, v in self._samples) / count
        denominator = sum((t - mean_t) ** 2 for t, _ in self._samples)
        if denominator <= 0:
            return None
        numerator = sum((t - mean_t) * (v - mean_v) for t, v in self._samples)
        return round(numerator / denominator * 3600.0, 3)
