"""Conseil météo FoxCat : module pur (aucun import Home Assistant).

Rôle : transformer la prévision d'une entité ``weather`` en un **conseil** lisible
(boiler, machines, chauffage) et en une courbe d'ensoleillement pour le dashboard.

Principes :

- Le conseil est **consultatif**. Aucune décision d'équipement ne le lit, sauf le
  report optionnel du démarrage réseau du boiler (``should_hold_boiler_hc_start``),
  désactivé par défaut et borné par un plancher de température.
- Sans prévision exploitable, le conseil vaut « pas de conseil » : on ne devine pas.
- Le journal de fiabilité compare chaque matin la prévision à la production réelle du soir,
  pour mesurer si les conseils auraient été bons.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Callable, Iterable

# --- Libellés d'ensoleillement ---------------------------------------------------------------
SUN_SUNNY = "ENSOLEILLE"
SUN_VARIABLE = "VARIABLE"
SUN_OVERCAST = "COUVERT"

SUNNY_MIN_INDEX = 0.60
VARIABLE_MIN_INDEX = 0.30

# --- Codes de conseil ------------------------------------------------------------------------
BOILER_WAIT_FOR_SUN = "ATTENDRE_LE_SOLEIL"
BOILER_HEAT_AT_NIGHT = "CHAUFFER_EN_HC"
BOILER_NO_ADVICE = "PAS_DE_CONSEIL"

MACHINES_SOLAR_SLOT = "CRENEAU_SOLAIRE"
MACHINES_NO_SLOT = "AUCUN_CRENEAU_SOLAIRE"

HEATING_COLD = "FROID_ANNONCE"
HEATING_MILD_SUNNY = "DOUX_ET_ENSOLEILLE"
HEATING_NORMAL = "NORMAL"

# Le soleil prévu doit couvrir au moins ce multiple de l'énergie manquante du boiler :
# la maison consomme aussi, le surplus n'est donc qu'une part de la production.
SOLAR_COVER_RATIO = 2.0
# En dessous de ce nombre d'heures de jour restantes, on parle du jour suivant.
MIN_REMAINING_DAYLIGHT_HOURS = 3
# Fenêtre solaire des machines (heures consécutives).
MACHINE_WINDOW_HOURS = 3
# Une prévision plus ancienne que cela n'est plus utilisée.
MAX_FORECAST_AGE_MIN = 180
# Une prévision au pas du jour (sans heures) ne dépasse jamais cette confiance.
DAILY_ONLY_MAX_CONFIDENCE = 55.0
FROST_C = 2.0
MILD_C = 12.0

# Indice d'ensoleillement par condition Home Assistant (0 = rien, 1 = plein soleil).
CONDITION_SUN_INDEX: dict[str, float] = {
    "sunny": 1.0,
    "clear-night": 0.0,
    "windy": 0.85,
    "windy-variant": 0.5,
    "partlycloudy": 0.55,
    "cloudy": 0.18,
    "fog": 0.12,
    "exceptional": 0.25,
    "rainy": 0.05,
    "snowy": 0.05,
    "snowy-rainy": 0.05,
    "hail": 0.05,
    "lightning": 0.05,
    "lightning-rainy": 0.03,
    "pouring": 0.02,
}
_PRECIPITATION_CONDITIONS = frozenset(
    {"rainy", "snowy", "snowy-rainy", "hail", "lightning", "lightning-rainy", "pouring", "fog"}
)


@dataclass(frozen=True, slots=True)
class HourPoint:
    """Une heure de prévision."""

    at: datetime
    sun_index: float  # 0..1, déjà mis à 0 la nuit
    condition: str | None
    temperature_c: float | None
    daylight: bool


@dataclass(frozen=True, slots=True)
class DayOutlook:
    """Ensoleillement d'un jour."""

    day: date
    label: str | None
    sun_index: float | None
    daylight_hours: int


@dataclass(slots=True)
class WeatherAdvice:
    """Résultat complet : ce que le capteur publie."""

    available: bool = False
    reason: str = "Aucune entité météo configurée ou aucune prévision reçue."
    updated_at: datetime | None = None
    source_resolution: str = "AUCUNE"  # HEURE, JOUR ou AUCUNE
    confidence: float = 0.0
    target_day: date | None = None
    target_label: str | None = None
    target_sun_index: float | None = None
    boiler_code: str = BOILER_NO_ADVICE
    boiler_text: str = "Pas de conseil : prévision absente."
    machines_code: str = MACHINES_NO_SLOT
    machines_text: str = "Pas de conseil : prévision absente."
    machines_start: datetime | None = None
    machines_end: datetime | None = None
    heating_code: str = HEATING_NORMAL
    heating_text: str = "Pas de conseil : prévision absente."
    temp_min_c: float | None = None
    temp_max_c: float | None = None
    days: list[DayOutlook] = field(default_factory=list)
    hours: list[HourPoint] = field(default_factory=list)

    def summary(self) -> str:
        if not self.available:
            return "Pas de conseil"
        label = {
            SUN_SUNNY: "Soleil prévu",
            SUN_VARIABLE: "Ciel variable",
            SUN_OVERCAST: "Ciel couvert",
        }.get(self.target_label or "", "Pas de conseil")
        return label


# --- Lecture de la prévision -----------------------------------------------------------------
def _as_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def parse_datetime(value: Any, fallback_tz: Any = None) -> datetime | None:
    """Lit une date ISO (avec ou sans fuseau). Un naïf reçoit ``fallback_tz``."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None and fallback_tz is not None:
        parsed = parsed.replace(tzinfo=fallback_tz)
    return parsed


def sun_index_for(condition: str | None, cloud_coverage: Any = None) -> float:
    """Indice 0..1 : la nébulosité mesurée prime, la condition limite (pluie, brouillard)."""
    base = CONDITION_SUN_INDEX.get(str(condition or "").lower())
    cloud = _as_float(cloud_coverage)
    if cloud is not None:
        index = max(0.0, 1.0 - min(max(cloud, 0.0), 100.0) / 100.0 * 0.9)
        if base is not None and str(condition).lower() in _PRECIPITATION_CONDITIONS:
            index = min(index, base)
        return round(index, 3)
    return round(base if base is not None else 0.0, 3)


def build_hour_points(
    forecast: Iterable[dict[str, Any]],
    *,
    is_daylight: Callable[[datetime], bool],
    tz: Any = None,
) -> list[HourPoint]:
    """Convertit une prévision horaire en points triés. Les entrées illisibles sont ignorées."""
    points: list[HourPoint] = []
    for item in forecast or ():
        if not isinstance(item, dict):
            continue
        at = parse_datetime(item.get("datetime"), tz)
        if at is None:
            continue
        condition = item.get("condition")
        daylight = bool(is_daylight(at))
        index = sun_index_for(condition, item.get("cloud_coverage")) if daylight else 0.0
        points.append(
            HourPoint(
                at=at,
                sun_index=index,
                condition=str(condition) if condition is not None else None,
                temperature_c=_as_float(item.get("temperature")),
                daylight=daylight,
            )
        )
    points.sort(key=lambda p: p.at)
    return points


def build_day_points(
    forecast: Iterable[dict[str, Any]],
    *,
    daylight_hours_of: Callable[[date], int],
    tz: Any = None,
) -> list[HourPoint]:
    """Repli : prévision quotidienne. Un point par jour à midi, ``daylight`` = heures de jour du jour."""
    points: list[HourPoint] = []
    for item in forecast or ():
        if not isinstance(item, dict):
            continue
        at = parse_datetime(item.get("datetime"), tz)
        if at is None:
            continue
        noon = at.replace(hour=12, minute=0, second=0, microsecond=0)
        condition = item.get("condition")
        temp = _as_float(item.get("temperature"))
        low = _as_float(item.get("templow"))
        points.append(
            HourPoint(
                at=noon,
                sun_index=sun_index_for(condition, item.get("cloud_coverage")),
                condition=str(condition) if condition is not None else None,
                temperature_c=temp if low is None or temp is None else (temp + low) / 2.0,
                daylight=daylight_hours_of(noon.date()) > 0,
            )
        )
    points.sort(key=lambda p: p.at)
    return points


# --- Analyse ---------------------------------------------------------------------------------
def label_for_index(index: float | None) -> str | None:
    if index is None:
        return None
    if index >= SUNNY_MIN_INDEX:
        return SUN_SUNNY
    if index >= VARIABLE_MIN_INDEX:
        return SUN_VARIABLE
    return SUN_OVERCAST


def day_outlooks(points: list[HourPoint], *, daily_only: bool, day_hours: Callable[[date], int] | None = None) -> list[DayOutlook]:
    """Ensoleillement moyen par jour, calculé sur les heures de jour seulement."""
    by_day: dict[date, list[HourPoint]] = {}
    for point in points:
        if point.daylight:
            by_day.setdefault(point.at.date(), []).append(point)
    outlooks: list[DayOutlook] = []
    for day in sorted(by_day):
        day_points = by_day[day]
        index = sum(p.sun_index for p in day_points) / len(day_points)
        hours = (day_hours(day) if (daily_only and day_hours) else len(day_points))
        outlooks.append(DayOutlook(day=day, label=label_for_index(index), sun_index=round(index, 3), daylight_hours=hours))
    return outlooks


def _horizon_confidence(hours_ahead: float, daily_only: bool) -> float:
    """Confiance décroissante avec l'horizon : 85 % dans l'heure, ~45 % à 48 h."""
    confidence = max(35.0, 85.0 - 0.85 * max(hours_ahead, 0.0))
    if daily_only:
        confidence = min(confidence, DAILY_ONLY_MAX_CONFIDENCE)
    return round(confidence, 1)


def _target_day(now: datetime, points: list[HourPoint]) -> date | None:
    """Premier jour qui offre assez de soleil à venir : aujourd'hui s'il reste du jour, sinon demain."""
    remaining: dict[date, int] = {}
    for point in points:
        if point.daylight and point.at >= now - timedelta(minutes=30):
            remaining[point.at.date()] = remaining.get(point.at.date(), 0) + 1
    for day in sorted(remaining):
        if remaining[day] >= MIN_REMAINING_DAYLIGHT_HOURS:
            return day
    return sorted(remaining)[0] if remaining else None


def best_solar_window(points: list[HourPoint], now: datetime, horizon_h: int = 48) -> tuple[datetime, datetime, float] | None:
    """Meilleure fenêtre de ``MACHINE_WINDOW_HOURS`` heures consécutives de jour sur l'horizon."""
    usable = [p for p in points if p.daylight and now - timedelta(minutes=30) <= p.at <= now + timedelta(hours=horizon_h)]
    best: tuple[datetime, datetime, float] | None = None
    for i in range(0, len(usable) - MACHINE_WINDOW_HOURS + 1):
        window = usable[i : i + MACHINE_WINDOW_HOURS]
        contiguous = all(
            abs((window[j + 1].at - window[j].at).total_seconds() - 3600) < 60 for j in range(len(window) - 1)
        )
        if not contiguous:
            continue
        mean = sum(p.sun_index for p in window) / len(window)
        if best is None or mean > best[2]:
            best = (window[0].at, window[-1].at + timedelta(hours=1), mean)
    return best


def build_advice(
    now: datetime,
    points: list[HourPoint],
    *,
    daily_only: bool = False,
    forecast_updated_at: datetime | None = None,
    solar_forecast_kwh: float | None = None,
    solar_kwh_for: Callable[[date], float | None] | None = None,
    boiler_missing_kwh: float | None = None,
    day_hours: Callable[[date], int] | None = None,
    min_confidence: float = 60.0,
) -> WeatherAdvice:
    """Construit le conseil complet. Sans prévision exploitable : « pas de conseil »."""
    advice = WeatherAdvice(updated_at=now, source_resolution="JOUR" if daily_only else "HEURE")
    if forecast_updated_at is not None and (now - forecast_updated_at) > timedelta(minutes=MAX_FORECAST_AGE_MIN):
        advice.source_resolution = "AUCUNE"
        advice.reason = "La prévision météo est trop ancienne : aucun conseil."
        return advice
    future = [p for p in points if p.at >= now - timedelta(hours=1)]
    if not future:
        advice.source_resolution = "AUCUNE"
        return advice

    advice.available = True
    advice.reason = "Prévision météo reçue."
    advice.hours = [p for p in future if p.at <= now + timedelta(hours=36)]
    advice.days = day_outlooks(future, daily_only=daily_only, day_hours=day_hours)
    temps = [p.temperature_c for p in future if p.temperature_c is not None and p.at <= now + timedelta(hours=24)]
    advice.temp_min_c = round(min(temps), 1) if temps else None
    advice.temp_max_c = round(max(temps), 1) if temps else None

    target = _target_day(now, future)
    outlook = next((d for d in advice.days if d.day == target), None)
    if target is None or outlook is None:
        advice.available = False
        advice.reason = "La prévision ne contient aucune heure de jour : aucun conseil."
        return advice
    advice.target_day = target
    advice.target_label = outlook.label
    advice.target_sun_index = outlook.sun_index
    mid = datetime.combine(target, datetime.min.time(), tzinfo=now.tzinfo).replace(hour=12)
    advice.confidence = _horizon_confidence((mid - now).total_seconds() / 3600.0, daily_only)

    if solar_kwh_for is not None:
        solar_forecast_kwh = solar_kwh_for(target)
    _advise_boiler(advice, solar_forecast_kwh, boiler_missing_kwh, min_confidence, target)
    _advise_machines(advice, future, now)
    _advise_heating(advice)
    return advice


def _day_name(target: date, today: date) -> str:
    return "aujourd'hui" if target == today else ("demain" if (target - today).days == 1 else target.isoformat())


def _advise_boiler(
    advice: WeatherAdvice,
    solar_forecast_kwh: float | None,
    missing_kwh: float | None,
    min_confidence: float,
    target: date,
) -> None:
    today = (advice.updated_at or datetime.now()).date()
    name = _day_name(target, today)
    if advice.target_label is None:
        return
    if solar_forecast_kwh is None or missing_kwh is None:
        advice.boiler_code = BOILER_NO_ADVICE
        advice.boiler_text = (
            f"Ciel {advice.target_label.lower()} {name}, mais sans estimation de production solaire "
            "ou de besoin du boiler : pas de conseil sur la chauffe."
        )
        return
    covers = solar_forecast_kwh >= SOLAR_COVER_RATIO * max(missing_kwh, 0.0)
    if advice.target_label == SUN_SUNNY and covers and advice.confidence >= min_confidence:
        advice.boiler_code = BOILER_WAIT_FOR_SUN
        advice.boiler_text = (
            f"Soleil prévu {name} ({solar_forecast_kwh:.1f} kWh estimés pour {missing_kwh:.1f} kWh à "
            "chauffer) : le surplus devrait suffire. Conseil : laisser le boiler attendre le soleil."
        )
    elif advice.target_label == SUN_SUNNY and not covers:
        advice.boiler_code = BOILER_HEAT_AT_NIGHT
        advice.boiler_text = (
            f"Ciel dégagé {name}, mais seulement {solar_forecast_kwh:.1f} kWh estimés pour "
            f"{missing_kwh:.1f} kWh à chauffer : le soleil ne suffira pas. Conseil : chauffer en heures creuses."
        )
    elif advice.target_label == SUN_OVERCAST:
        advice.boiler_code = BOILER_HEAT_AT_NIGHT
        advice.boiler_text = f"Ciel couvert {name} : peu de surplus attendu. Conseil : chauffer en heures creuses."
    else:
        advice.boiler_code = BOILER_NO_ADVICE
        advice.boiler_text = f"Ciel variable {name} : prévision trop incertaine, pas de conseil."


def _advise_machines(advice: WeatherAdvice, points: list[HourPoint], now: datetime) -> None:
    window = best_solar_window(points, now)
    if window and window[2] >= SUNNY_MIN_INDEX:
        start, end, _ = window
        advice.machines_code = MACHINES_SOLAR_SLOT
        advice.machines_start, advice.machines_end = start, end
        day = _day_name(start.date(), now.date())
        advice.machines_text = (
            f"Meilleur créneau solaire : {day} de {start:%H:%M} à {end:%H:%M}. "
            "Conseil : y placer les machines si l'horaire vous convient."
        )
    else:
        advice.machines_code = MACHINES_NO_SLOT
        advice.machines_text = "Aucun créneau franchement ensoleillé dans les 48 h : suivez les heures creuses."


def _advise_heating(advice: WeatherAdvice) -> None:
    if advice.temp_min_c is not None and advice.temp_min_c <= FROST_C:
        advice.heating_code = HEATING_COLD
        advice.heating_text = (
            f"Froid annoncé (minimum {advice.temp_min_c:.0f} °C) : le surplus solaire sera rare, "
            "ne comptez pas sur le décalage de consigne."
        )
    elif (
        advice.temp_max_c is not None
        and advice.temp_max_c >= MILD_C
        and advice.target_label == SUN_SUNNY
    ):
        advice.heating_code = HEATING_MILD_SUNNY
        advice.heating_text = "Journée douce et ensoleillée : le décalage de consigne solaire sera probablement efficace."
    else:
        advice.heating_code = HEATING_NORMAL
        advice.heating_text = "Pas d'événement météo particulier pour le chauffage."


# --- Report optionnel du boiler (étape 2) -----------------------------------------------------
def should_hold_boiler_hc_start(
    advice: WeatherAdvice | None,
    *,
    enabled: bool,
    boiler_temp_c: float,
    floor_c: float,
    min_confidence: float,
) -> tuple[bool, str]:
    """Faut-il retarder le démarrage réseau du boiler en heures creuses ?

    Réponse positive seulement si TOUT est vrai : l'option est activée, le conseil est
    ``ATTENDRE_LE_SOLEIL`` avec une confiance suffisante, et l'eau est encore au-dessus du
    plancher de confort. Dans tous les autres cas, FoxCat se comporte comme sans météo.
    """
    if not enabled:
        return False, "Option météo désactivée."
    if advice is None or not advice.available:
        return False, "Pas de prévision exploitable."
    if advice.boiler_code != BOILER_WAIT_FOR_SUN:
        return False, "Le conseil ne demande pas d'attendre le soleil."
    if advice.confidence < min_confidence:
        return False, f"Confiance {advice.confidence:.0f} % inférieure au minimum {min_confidence:.0f} %."
    if boiler_temp_c < floor_c:
        return False, f"Eau à {boiler_temp_c:.1f} °C, sous le plancher de {floor_c:.1f} °C : chauffe normale."
    return True, f"Report du démarrage réseau : soleil prévu, eau à {boiler_temp_c:.1f} °C (plancher {floor_c:.1f} °C)."


# --- Journal de fiabilité (étape 3) ---------------------------------------------------------
JOURNAL_MAX_DAYS = 90
JOURNAL_MIN_REFERENCE_DAYS = 7
REFERENCE_PERCENTILE = 0.9


def classify_actual(pv_kwh: float, reference_kwh: float) -> str:
    """Classe une journée réelle par rapport à la production de référence (90e centile)."""
    ratio = pv_kwh / reference_kwh if reference_kwh > 0 else 0.0
    if ratio >= SUNNY_MIN_INDEX:
        return SUN_SUNNY
    if ratio >= VARIABLE_MIN_INDEX:
        return SUN_VARIABLE
    return SUN_OVERCAST


def reference_kwh(journal: dict[str, dict[str, Any]]) -> float | None:
    """90e centile de la production des jours déjà réglés ; ``None`` tant qu'il y en a trop peu."""
    values = sorted(
        float(entry["pv_kwh"]) for entry in journal.values() if isinstance(entry.get("pv_kwh"), (int, float))
    )
    if len(values) < JOURNAL_MIN_REFERENCE_DAYS:
        return None
    rank = min(len(values) - 1, int(round(REFERENCE_PERCENTILE * (len(values) - 1))))
    return values[rank]


def record_prediction(journal: dict[str, dict[str, Any]], day: date, label: str | None, sun_index: float | None) -> bool:
    """Mémorise la prévision du jour, une seule fois (la première de la journée fait foi)."""
    key = day.isoformat()
    if label is None or key in journal:
        return False
    journal[key] = {"predicted": label, "index": sun_index}
    _trim(journal)
    return True


def settle_day(journal: dict[str, dict[str, Any]], day: date, pv_kwh: float) -> bool:
    """Enregistre la production réelle du jour. Retourne True si une entrée a été complétée."""
    entry = journal.get(day.isoformat())
    if entry is None or "pv_kwh" in entry:
        return False
    entry["pv_kwh"] = round(float(pv_kwh), 3)
    return True


def hit_rate(journal: dict[str, dict[str, Any]], days: int = 30, *, today: date | None = None) -> dict[str, Any]:
    """Taux de réussite sur les ``days`` derniers jours réglés : classe prévue = classe réelle.

    ``within_one`` tolère un écart d'une classe (ensoleillé/variable ou variable/couvert).
    """
    reference = reference_kwh(journal)
    result: dict[str, Any] = {"days_scored": 0, "hits": 0, "within_one": 0, "hit_pct": None, "within_one_pct": None, "reference_kwh": reference}
    if reference is None:
        return result
    order = {SUN_OVERCAST: 0, SUN_VARIABLE: 1, SUN_SUNNY: 2}
    cutoff = (today - timedelta(days=days)).isoformat() if today else ""
    scored = hits = near = 0
    for key in sorted(journal):
        entry = journal[key]
        if key < cutoff or "pv_kwh" not in entry or entry.get("predicted") not in order:
            continue
        actual = classify_actual(float(entry["pv_kwh"]), reference)
        scored += 1
        hits += actual == entry["predicted"]
        near += abs(order[actual] - order[entry["predicted"]]) <= 1
    result.update(days_scored=scored, hits=hits, within_one=near)
    if scored:
        result["hit_pct"] = round(100.0 * hits / scored, 1)
        result["within_one_pct"] = round(100.0 * near / scored, 1)
    return result


def _trim(journal: dict[str, dict[str, Any]]) -> None:
    while len(journal) > JOURNAL_MAX_DAYS:
        journal.pop(min(journal))
