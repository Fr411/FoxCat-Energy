"""Série de consommation au quart d'heure.

Elle conserve la vérité physique (kWh importés, exportés, produits, consommés)
et les prix réellement observés, indépendamment du tarif. Un autre tarif peut
ainsi être rejoué après coup (comparateur). Le ledger historique reste inchangé.

Module pur : aucune dépendance à Home Assistant.
"""
from __future__ import annotations
from ..timeutil import add_real, elapsed_seconds

from datetime import datetime, timedelta
from typing import Any

from ..tariff.valuation import Slot

SLOT_SECONDS = 900
MAX_INTEGRATION_GAP_S = 3600.0
DEFAULT_RETENTION_DAYS = 62
SCHEMA = 1

# Indices d'un enregistrement de créneau.
_IMP, _EXP, _PV, _HOUSE, _BUY_W, _BUY_T, _SELL_W, _SELL_T = range(8)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if result == result and abs(result) != float("inf") else None


def slot_start(at: datetime) -> datetime:
    return at.replace(minute=(at.minute // 15) * 15, second=0, microsecond=0)


class ConsumptionSeries:
    """Tampon borné de créneaux d'un quart d'heure."""

    def __init__(self, retention_days: int = DEFAULT_RETENTION_DAYS) -> None:
        self.retention = timedelta(days=max(int(retention_days), 2))
        self._slots: dict[int, list[float]] = {}
        # Pointe d'import au quart d'heure (kW) par mois « AAAA-MM » : sert au tarif capacitaire flamand,
        # facturé sur la moyenne des pointes mensuelles (jusqu'à 12 mois), bien au-delà des 62 jours de créneaux.
        self._peaks: dict[str, float] = {}
        self.last_valid_ts: datetime | None = None
        self.revision = 0

    # -- intégration -------------------------------------------------------
    def process(self, snapshot: Any, prices: dict[str, Any]) -> bool:
        """Intègre une trame. Renvoie ``True`` si la série a changé."""
        now = snapshot.timestamp
        if not snapshot.valid:
            self.last_valid_ts = None
            return False
        previous = self.last_valid_ts
        self.last_valid_ts = now
        if previous is None:
            return False
        dt = elapsed_seconds(now, previous)
        if dt <= 0:
            return False
        if dt > MAX_INTEGRATION_GAP_S:
            previous = add_real(now, timedelta(seconds=-MAX_INTEGRATION_GAP_S))

        imp_w = max(float(snapshot.import_w), 0.0)
        exp_w = max(float(snapshot.export_w), 0.0)
        pv_w = max(float(snapshot.pv_w), 0.0)
        house_w = max(float(snapshot.house_w), 0.0)
        buy = _number(prices.get("active_buy"))
        sell = _number(prices.get("export_value"))

        cursor = previous
        while cursor < now:
            boundary = add_real(slot_start(cursor), timedelta(seconds=SLOT_SECONDS))
            end = min(boundary, now)
            seconds = elapsed_seconds(end, cursor)
            if seconds > 0:
                self._add(slot_start(cursor), seconds, imp_w, exp_w, pv_w, house_w, buy, sell)
            cursor = end
        self._prune(now)
        self.revision += 1
        return True

    def _add(
        self, start: datetime, seconds: float, imp_w: float, exp_w: float,
        pv_w: float, house_w: float, buy: float | None, sell: float | None,
    ) -> None:
        hours = seconds / 3600.0
        record = self._slots.setdefault(int(start.timestamp()), [0.0] * 8)
        record[_IMP] += imp_w / 1000.0 * hours
        self._note_peak(start, record[_IMP])
        record[_EXP] += exp_w / 1000.0 * hours
        record[_PV] += pv_w / 1000.0 * hours
        record[_HOUSE] += house_w / 1000.0 * hours
        if buy is not None:
            record[_BUY_W] += buy * seconds
            record[_BUY_T] += seconds
        if sell is not None:
            record[_SELL_W] += sell * seconds
            record[_SELL_T] += seconds

    def _note_peak(self, start: datetime, import_kwh: float) -> None:
        """Pointe du quart d'heure = kWh du quart d'heure ÷ 0,25 h (puissance moyenne sur le quart d'heure)."""
        kw = import_kwh / (SLOT_SECONDS / 3600.0)
        key = start.strftime("%Y-%m")
        if kw > self._peaks.get(key, 0.0):
            self._peaks[key] = kw

    def monthly_peaks(self) -> dict[str, float]:
        return dict(self._peaks)

    def previous_peaks_kw(self, month_start: datetime, count: int = 11) -> list[float]:
        """Pointes des mois précédant ``month_start`` (au plus ``count``, du plus ancien au plus récent)."""
        current = month_start.strftime("%Y-%m")
        keys = sorted(k for k in self._peaks if k < current)
        return [self._peaks[k] for k in keys[-count:]]

    def _prune(self, now: datetime) -> None:
        limit = int((now - self.retention).timestamp())
        for key in [k for k in self._slots if k < limit]:
            del self._slots[key]
        for key in sorted(self._peaks)[:-13]:
            del self._peaks[key]

    # -- lecture -----------------------------------------------------------
    def slots(self, start: datetime, end: datetime) -> list[Slot]:
        """Créneaux dont le début est dans ``[start, end)`` (datetimes avec fuseau)."""
        low, high = int(start.timestamp()), int(end.timestamp())
        tz = start.tzinfo
        result: list[Slot] = []
        for key in sorted(k for k in self._slots if low <= k < high):
            record = self._slots[key]
            result.append(Slot(
                at=datetime.fromtimestamp(key, tz),
                import_kwh=record[_IMP],
                export_kwh=record[_EXP],
                buy=record[_BUY_W] / record[_BUY_T] if record[_BUY_T] > 0 else None,
                sell=record[_SELL_W] / record[_SELL_T] if record[_SELL_T] > 0 else None,
            ))
        return result

    def profile(self, start: datetime, end: datetime) -> list[tuple[datetime, float, float, float, float]]:
        """Profil physique ``(début, pv, maison, import, export)`` en kWh par quart d'heure dans ``[start, end)``.

        Lecture seule, ajoutée pour le bilan du soir ; ``slots()`` reste inchangé.
        """
        low, high = int(start.timestamp()), int(end.timestamp())
        tz = start.tzinfo
        return [
            (datetime.fromtimestamp(key, tz), r[_PV], r[_HOUSE], r[_IMP], r[_EXP])
            for key, r in sorted((k, v) for k, v in self._slots.items() if low <= k < high)
        ]

    def __len__(self) -> int:
        return len(self._slots)

    # -- persistance -------------------------------------------------------
    def dump(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "slots": [
                [key, *[round(value, 6) for value in record]]
                for key, record in sorted(self._slots.items())
            ],
            "monthly_peaks": {key: round(value, 4) for key, value in sorted(self._peaks.items())},
        }

    def restore(self, raw: Any) -> None:
        """Lecture tolérante : une donnée invalide est ignorée, jamais fatale."""
        self._slots = {}
        self._peaks = {}
        self.last_valid_ts = None  # ne jamais intégrer l'arrêt de Home Assistant
        if not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
            return
        stored = raw.get("monthly_peaks")
        if isinstance(stored, dict):
            for key, value in stored.items():
                number = _number(value)
                if isinstance(key, str) and len(key) == 7 and number is not None and number >= 0:
                    self._peaks[key] = number
        for row in raw.get("slots") or []:
            if not isinstance(row, (list, tuple)) or len(row) != 9:
                continue
            values = [_number(item) for item in row]
            if any(value is None for value in values):
                continue
            self._slots[int(values[0])] = [float(v) for v in values[1:]]
        # Les créneaux conservés (62 jours) complètent l'historique des pointes d'avant l'enregistrement dédié.
        for key, record in self._slots.items():
            month = datetime.fromtimestamp(key).strftime("%Y-%m")
            kw = record[_IMP] / (SLOT_SECONDS / 3600.0)
            if kw > self._peaks.get(month, 0.0):
                self._peaks[month] = kw
        self.revision += 1
