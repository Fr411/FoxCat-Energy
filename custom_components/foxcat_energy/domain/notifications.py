"""Journal des notifications FoxCat : prix, mise à jour et alertes. Logique pure, sans Home Assistant."""
from __future__ import annotations

import math
from typing import Any

PRICE = "prix"
UPDATE = "mise_a_jour"
ALERT = "alerte"
# Écart minimal (€/kWh) avant de prévenir d'un changement de prix.
PRICE_THRESHOLD_EUR = 0.01
MAX_ITEMS = 30


def _price(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _euros(value: float) -> str:
    return f"{value:.4f}".replace(".", ",") + " €/kWh"


class NotificationJournal:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        # Une référence par période de réseau : un supplément horaire n'est pas un changement de grille.
        self.price_references: dict[str, dict[str, float]] = {}
        self.update_seen: str | None = None
        self.alerts_seen: set[str] = set()
        self._serial = 0

    @property
    def unread(self) -> int:
        return sum(1 for item in self.items if not item.get("lu"))

    def add(self, kind: str, title: str, message: str, at: str) -> dict[str, Any]:
        self._serial += 1
        item = {"id": self._serial, "type": kind, "titre": title, "message": message, "date": at, "lu": False}
        self.items.insert(0, item)
        del self.items[MAX_ITEMS:]
        return item

    def mark_all_read(self) -> None:
        for item in self.items:
            item["lu"] = True

    def check_prices(self, prices: dict[str, Any], at: str, context: str = "", threshold: float = PRICE_THRESHOLD_EUR) -> dict[str, Any] | None:
        """Compare à la dernière valeur annoncée : une dérive lente finit par être signalée.

        La première lecture ne prévient pas. Un prix illisible ou nul est ignoré.
        """
        valid = {label: number for label, value in prices.items() if (number := _price(value)) is not None}
        if not valid or len(valid) != len(prices):
            return None
        reference = self.price_references.get(context)
        if reference is None or set(valid) != set(reference):
            self.price_references[context] = valid
            return None
        changed = [label for label in valid if abs(valid[label] - reference[label]) >= threshold - 1e-9]
        if not changed:
            return None
        lines = [f"{label} : {_euros(reference[label])} → {_euros(valid[label])}" for label in valid]
        deltas = [valid[label] - reference[label] for label in changed]
        title = "Prix en baisse" if all(d < 0 for d in deltas) else "Prix en hausse" if all(d > 0 for d in deltas) else "Prix modifiés"
        self.price_references[context] = valid
        # Une seule annonce de prix par jour, même si plusieurs périodes changent.
        if any(i.get("type") == PRICE and str(i.get("date"))[:10] == at[:10] for i in self.items):
            return None
        return self.add(PRICE, title, "\n".join(lines), at)

    def check_update(self, installed: str | None, latest: str | None, at: str) -> dict[str, Any] | None:
        if not latest or latest == installed or latest == self.update_seen:
            return None
        self.update_seen = latest
        return self.add(UPDATE, "Mise à jour disponible", f"FoxCat Energy {latest} est disponible (installée : {installed or 'inconnue'}).", at)

    def check_alerts(self, alerts: list[dict[str, Any]], at: str) -> list[dict[str, Any]]:
        codes = {str(row.get("code")) for row in alerts}
        added = [
            self.add(ALERT, str(row.get("titre") or row.get("code")), str(row.get("detail") or ""), at)
            for row in alerts
            if str(row.get("code")) not in self.alerts_seen
        ]
        self.alerts_seen = codes
        return added

    def dump(self) -> dict[str, Any]:
        return {
            "items": self.items,
            "price_references": self.price_references,
            "update_seen": self.update_seen,
            "alerts_seen": sorted(self.alerts_seen),
            "serial": self._serial,
        }

    def restore(self, stored: Any) -> None:
        if not isinstance(stored, dict):
            return
        self.items = [dict(item) for item in stored.get("items") or [] if isinstance(item, dict)][:MAX_ITEMS]
        self.price_references = {
            str(context): {str(k): n for k, v in values.items() if (n := _price(v)) is not None}
            for context, values in (stored.get("price_references") or {}).items()
            if isinstance(values, dict)
        }
        self.update_seen = stored.get("update_seen") or None
        self.alerts_seen = {str(code) for code in stored.get("alerts_seen") or []}
        self._serial = max([int(stored.get("serial") or 0)] + [int(i.get("id") or 0) for i in self.items])
