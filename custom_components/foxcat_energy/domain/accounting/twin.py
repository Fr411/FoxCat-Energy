"""Jumeau « sans FoxCat » : ce que la facture aurait été si les appareils tournaient sans règles.

Observateur pur, branché à côté du ledger (``manager.py``) : il ne décide rien et ne modifie aucun
autre compteur. À chaque trame valide, il rejoue les appareils pilotés par FoxCat comme ils auraient
tourné sans lui, puis recalcule l'achat et la réinjection au prix du moment :

* **Machine** : un cycle retardé par FoxCat (prise coupée « hors heure » ou programmateur armé) aurait
  démarré à l'instant où l'utilisateur l'a lancé (``since``). Le jumeau fait tourner un cycle virtuel dès
  ce moment (puissance moyenne apprise, durée effective) ; le cycle réel, plus tard, est alors retiré.
  Une machine qui n'a pas été retardée tourne à l'identique dans les deux mondes.
* **Chauffe-eau** : un thermostat classique (reprise ``on_c``, arrêt ``off_c``), sans prix ni soleil. La
  chaleur réellement puisée (douches et pertes) est déduite du ballon réel :
  ``demande = énergie de chauffe réelle − capacité × variation de température`` ; le ballon virtuel
  subit la même demande.
* **Facture** : ``réseau_jumeau = réseau_réel − puissance réelle des appareils + puissance jumeau``
  (le reste de la maison et le PV sont inchangés). Coût = import × prix d'achat − export × valeur de
  réinjection, trame par trame. Économie = coût jumeau − coût réel.

Repli identique : un appareil non géré, ou dont la donnée manque (sonde du ballon, volume, puissance),
tourne à l'identique dans le jumeau ; l'économie vaut alors 0 € pour lui. Le ledger historique et les
capteurs « Économiser avec FoxCat Energy » ne sont pas modifiés.

Module pur : aucune dépendance à Home Assistant.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta
from typing import Any

from ..timeutil import add_real, elapsed_seconds

SCHEMA = 1
MAX_INTEGRATION_GAP_S = 3600.0
SAVE_INTERVAL_S = 300.0
#: Après la libération d'une machine retardée, si aucun cycle réel n'apparaît, le jumeau cesse de l'attendre.
RELEASE_NO_CYCLE_MAX = timedelta(hours=6)
#: Une température de ballon hors de cette plage est considérée comme une sonde absente ou invalide.
BOILER_TEMP_RANGE_C = (1.0, 99.0)

TOTAL_KEYS = (
    "real_cost_eur",
    "twin_cost_eur",
    "saving_eur",
    "real_import_kwh",
    "real_export_kwh",
    "twin_import_kwh",
    "twin_export_kwh",
    "boiler_real_kwh",
    "boiler_twin_kwh",
    "machines_real_kwh",
    "machines_twin_kwh",
    "priced_hours",
    "unpriced_hours",
    "unknown_export_price_hours",
)


def _bucket() -> dict[str, Any]:
    return {**{key: 0.0 for key in TOTAL_KEYS}, "appliances": {}}


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    result = float(value)
    return result if result == result and abs(result) != float("inf") else None


def _parse(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw
    try:
        return datetime.fromisoformat(str(raw)) if raw else None
    except (TypeError, ValueError):
        return None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class NoFoxCatTwin:
    """Ledger du jumeau « sans FoxCat » : jour, mois, année, cumul."""

    def __init__(self) -> None:
        self.day_key = ""
        self.month_key = ""
        self.year_key = ""
        self.today = _bucket()
        self.month = _bucket()
        self.year = _bucket()
        self.lifetime = _bucket()
        self.since: str | None = None
        self.last_valid_ts: datetime | None = None
        self.last_save_ts: datetime | None = None
        # Ballon virtuel : température, état du thermostat, dernière température réelle.
        self.boiler_twin_c: float | None = None
        self.boiler_twin_on = False
        self.boiler_prev_real_c: float | None = None
        self.boiler_gap_kwh: float | None = None
        # Machines : cycle virtuel et cycle réel « déjà joué » par le jumeau.
        self.machines: dict[str, dict[str, Any]] = {}

    # -- périodes ------------------------------------------------------------
    def _rollover(self, now: datetime) -> None:
        d, m, y = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m"), now.strftime("%Y")
        if self.day_key and self.day_key != d:
            self.today = _bucket()
        if self.month_key and self.month_key != m:
            self.month = _bucket()
        if self.year_key and self.year_key != y:
            self.year = _bucket()
        self.day_key, self.month_key, self.year_key = d, m, y

    def _buckets(self) -> tuple[dict[str, Any], ...]:
        return (self.today, self.month, self.year, self.lifetime)

    # -- chauffe-eau -----------------------------------------------------------
    def _boiler_twin_kwh(self, boiler: dict[str, Any] | None, hours: float) -> tuple[float, float]:
        """Énergie de chauffe ``(réelle, jumeau)`` en kWh sur l'intervalle."""
        if not boiler:
            self._reset_boiler()
            return 0.0, 0.0
        real_w = max(_number(boiler.get("power_w")) or 0.0, 0.0)
        real_kwh = real_w / 1000.0 * hours
        temp = _number(boiler.get("temp_c"))
        capacity = _number(boiler.get("capacity_kwh_per_c")) or 0.0
        element_w = _number(boiler.get("element_w")) or 0.0
        on_c = _number(boiler.get("on_c"))
        off_c = _number(boiler.get("off_c"))
        usable = (
            bool(boiler.get("managed"))
            and bool(boiler.get("power_measured", True))
            and temp is not None
            and BOILER_TEMP_RANGE_C[0] <= temp <= BOILER_TEMP_RANGE_C[1]
            and capacity > 0
            and element_w > 0
            and on_c is not None
            and off_c is not None
            and off_c > on_c
        )
        if not usable:
            # Repli : le ballon tourne à l'identique ; le ballon virtuel repartira de la mesure réelle.
            self._reset_boiler()
            return real_kwh, real_kwh
        if self.boiler_twin_c is None or self.boiler_prev_real_c is None:
            # Première trame exploitable : le jumeau part de l'état réel, sans écart.
            if self.boiler_twin_c is None:
                self.boiler_twin_c = temp
                self.boiler_twin_on = temp < on_c
            self.boiler_prev_real_c = temp
            self.boiler_gap_kwh = capacity * (temp - self.boiler_twin_c)
            return real_kwh, real_kwh

        # Chaleur puisée (douches + pertes) : signée, pour que la somme reste exacte malgré le bruit de la sonde.
        demand = real_kwh - capacity * (temp - self.boiler_prev_real_c)
        twin_c = self.boiler_twin_c
        if twin_c < on_c:
            self.boiler_twin_on = True
        elif twin_c >= off_c:
            self.boiler_twin_on = False
        twin_kwh = 0.0
        if self.boiler_twin_on:
            twin_kwh = min(element_w / 1000.0 * hours, max(capacity * (off_c - twin_c) + demand, 0.0))
        twin_c += (twin_kwh - demand) / capacity
        self.boiler_twin_c = min(max(twin_c, 0.0), 100.0)
        if self.boiler_twin_c >= off_c:
            self.boiler_twin_on = False
        self.boiler_prev_real_c = temp
        # Positif : le ballon réel garde plus de chaleur que le ballon « sans FoxCat ».
        self.boiler_gap_kwh = capacity * (temp - self.boiler_twin_c)
        return real_kwh, twin_kwh

    def _reset_boiler(self) -> None:
        self.boiler_twin_c = None
        self.boiler_twin_on = False
        self.boiler_prev_real_c = None
        self.boiler_gap_kwh = None

    # -- machines --------------------------------------------------------------
    def _machine_twin_w(self, machine: dict[str, Any], now: datetime) -> tuple[float, float]:
        """Puissance ``(réelle, jumeau)`` en W d'une machine à cet instant."""
        aid = str(machine.get("id"))
        real_w = max(_number(machine.get("power_w")) or 0.0, 0.0)
        state = self.machines.setdefault(aid, {})
        if not machine.get("managed"):
            # Repli : sans gestion FoxCat, la machine tourne à l'identique ; aucune dette en cours.
            self.machines[aid] = {}
            return real_w, real_w

        pending = bool(machine.get("pending"))
        protected = bool(machine.get("protected"))
        if pending and not state.get("owed"):
            since = _parse(machine.get("since")) or now
            power = _number(machine.get("virtual_power_w")) or 0.0
            duration = _number(machine.get("virtual_duration_s")) or 0.0
            if since > now:
                since = now
            state.update({
                "owed": True,
                "released_at": None,
                "seen_cycle": False,
                "virtual_start": _iso(since),
                "virtual_end": _iso(add_real(since, timedelta(seconds=max(duration, 0.0)))),
                "virtual_power_w": max(power, 0.0),
            })

        twin_real_part = real_w
        if state.get("owed"):
            if not pending and state.get("released_at") is None:
                state["released_at"] = _iso(now)
            if state.get("released_at") is not None and protected:
                state["seen_cycle"] = True
            # Le jumeau a déjà joué ce cycle à l'heure du lancement : le cycle réel retardé est retiré.
            twin_real_part = 0.0
            released = _parse(state.get("released_at"))
            if released is not None and (
                (state.get("seen_cycle") and not protected)
                or (not state.get("seen_cycle") and now - released >= RELEASE_NO_CYCLE_MAX)
            ):
                state["owed"] = False

        virtual_w = 0.0
        start, end = _parse(state.get("virtual_start")), _parse(state.get("virtual_end"))
        if start is not None and end is not None:
            if start <= now < end:
                virtual_w = float(state.get("virtual_power_w") or 0.0)
            elif now >= end and not state.get("owed"):
                for key in ("virtual_start", "virtual_end", "virtual_power_w"):
                    state.pop(key, None)
        return real_w, twin_real_part + virtual_w

    # -- intégration -----------------------------------------------------------
    def process(
        self,
        snapshot: Any,
        prices: dict[str, Any],
        boiler: dict[str, Any] | None,
        machines: list[dict[str, Any]],
    ) -> bool:
        """Intègre une trame. Renvoie ``True`` quand une sauvegarde est souhaitable."""
        now = snapshot.timestamp
        self._rollover(now)
        if not snapshot.valid:
            self.last_valid_ts = None
            return False
        if self.last_valid_ts is None:
            self.last_valid_ts = now
            return False
        dt = elapsed_seconds(now, self.last_valid_ts)
        self.last_valid_ts = now
        if dt <= 0:
            return False
        dt = min(dt, MAX_INTEGRATION_GAP_S)
        hours = dt / 3600.0
        if self.since is None:
            self.since = now.isoformat()

        boiler_real_kwh, boiler_twin_kwh = self._boiler_twin_kwh(boiler, hours)
        delta_w = (boiler_twin_kwh - boiler_real_kwh) / hours * 1000.0
        machines_real_kwh = machines_twin_kwh = 0.0
        per_app: list[tuple[str, str, float, float]] = []
        if boiler:
            per_app.append(("boiler", str(boiler.get("name") or "Chauffe-eau"), boiler_real_kwh, boiler_twin_kwh))
        for machine in machines:
            if machine.get("id") is None:
                continue
            real_w, twin_w = self._machine_twin_w(machine, now)
            delta_w += twin_w - real_w
            real_kwh, twin_kwh = real_w / 1000.0 * hours, twin_w / 1000.0 * hours
            machines_real_kwh += real_kwh
            machines_twin_kwh += twin_kwh
            per_app.append((str(machine["id"]), str(machine.get("name") or machine["id"]), real_kwh, twin_kwh))

        real_net_w = max(float(snapshot.import_w), 0.0) - max(float(snapshot.export_w), 0.0)
        twin_net_w = real_net_w + delta_w
        real_imp, real_exp = max(real_net_w, 0.0) / 1000.0 * hours, max(-real_net_w, 0.0) / 1000.0 * hours
        twin_imp, twin_exp = max(twin_net_w, 0.0) / 1000.0 * hours, max(-twin_net_w, 0.0) / 1000.0 * hours

        buy = _number(prices.get("active_buy"))
        sell = _number(prices.get("export_value"))
        for bucket in self._buckets():
            bucket["real_import_kwh"] += real_imp
            bucket["real_export_kwh"] += real_exp
            bucket["twin_import_kwh"] += twin_imp
            bucket["twin_export_kwh"] += twin_exp
            bucket["boiler_real_kwh"] += boiler_real_kwh
            bucket["boiler_twin_kwh"] += boiler_twin_kwh
            bucket["machines_real_kwh"] += machines_real_kwh
            bucket["machines_twin_kwh"] += machines_twin_kwh
            apps = bucket.setdefault("appliances", {})
            for aid, name, real_kwh, twin_kwh in per_app:
                app = apps.setdefault(aid, {"name": name, "real_kwh": 0.0, "twin_kwh": 0.0})
                app["name"] = name
                app["real_kwh"] = float(app.get("real_kwh", 0.0)) + real_kwh
                app["twin_kwh"] = float(app.get("twin_kwh", 0.0)) + twin_kwh
            if buy is None:
                # Sans prix d'achat, la trame n'est pas valorisée (les kWh restent comptés).
                bucket["unpriced_hours"] += hours
                continue
            if sell is None:
                bucket["unknown_export_price_hours"] += hours
            value = sell or 0.0
            real_cost = real_imp * buy - real_exp * value
            twin_cost = twin_imp * buy - twin_exp * value
            bucket["priced_hours"] += hours
            bucket["real_cost_eur"] += real_cost
            bucket["twin_cost_eur"] += twin_cost
            bucket["saving_eur"] += twin_cost - real_cost

        if self.last_save_ts is None or elapsed_seconds(now, self.last_save_ts) >= SAVE_INTERVAL_S:
            self.last_save_ts = now
            return True
        return False

    # -- lecture -----------------------------------------------------------------
    def view(self) -> dict[str, Any]:
        def period(bucket: dict[str, Any]) -> dict[str, Any]:
            result = {key: float(bucket.get(key, 0.0) or 0.0) for key in TOTAL_KEYS}
            result["appliances"] = deepcopy(bucket.get("appliances") or {})
            return result

        return {
            "today": period(self.today),
            "month": period(self.month),
            "year": period(self.year),
            "lifetime": period(self.lifetime),
            "since": self.since,
            "boiler": {
                "twin_temp_c": self.boiler_twin_c,
                "twin_heating": self.boiler_twin_on,
                "stock_gap_kwh": self.boiler_gap_kwh,
            },
            "machines": deepcopy(self.machines),
        }

    # -- persistance -------------------------------------------------------------
    def dump(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "day_key": self.day_key,
            "month_key": self.month_key,
            "year_key": self.year_key,
            "since": self.since,
            "today": self.today,
            "month": self.month,
            "year": self.year,
            "lifetime": self.lifetime,
            "boiler_twin_c": self.boiler_twin_c,
            "boiler_twin_on": self.boiler_twin_on,
            "machines": self.machines,
        }

    @staticmethod
    def _restore_bucket(raw: Any) -> dict[str, Any]:
        result = _bucket()
        if not isinstance(raw, dict):
            return result
        for key in TOTAL_KEYS:
            number = _number(raw.get(key))
            result[key] = number if number is not None else 0.0
        apps = raw.get("appliances")
        if isinstance(apps, dict):
            for aid, app in apps.items():
                if isinstance(app, dict):
                    result["appliances"][str(aid)] = {
                        "name": str(app.get("name") or aid),
                        "real_kwh": _number(app.get("real_kwh")) or 0.0,
                        "twin_kwh": _number(app.get("twin_kwh")) or 0.0,
                    }
        return result

    def restore(self, raw: Any) -> None:
        """Lecture tolérante : une donnée invalide est ignorée, jamais fatale."""
        self.last_valid_ts = None  # ne jamais intégrer l'arrêt de Home Assistant
        self.boiler_prev_real_c = None
        if not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
            return
        self.day_key = str(raw.get("day_key") or "")
        self.month_key = str(raw.get("month_key") or "")
        self.year_key = str(raw.get("year_key") or "")
        self.since = str(raw.get("since") or "") or None
        for name in ("today", "month", "year", "lifetime"):
            setattr(self, name, self._restore_bucket(raw.get(name)))
        twin_c = _number(raw.get("boiler_twin_c"))
        self.boiler_twin_c = twin_c if twin_c is not None and 0.0 <= twin_c <= 100.0 else None
        self.boiler_twin_on = bool(raw.get("boiler_twin_on")) if self.boiler_twin_c is not None else False
        machines = raw.get("machines")
        self.machines = (
            {str(k): dict(v) for k, v in machines.items() if isinstance(v, dict)}
            if isinstance(machines, dict) else {}
        )
