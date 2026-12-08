"""Profil thermique appris du boiler : observation seule, aucune décision.

Le module regarde la température du ballon et la puissance de la résistance, découpe
l'historique en segments « chauffe » et « repos », et en tire :

- la vitesse de chauffe réelle (°C/h, et °C/h par kW) ;
- les pertes thermiques au repos (°C/h) ;
- le volume effectif estimé (énergie injectée ÷ élévation de température) ;
- le profil de puisage (°C perdus par heure de la journée, moyenne des derniers jours).

Il n'influence ni l'EMS, ni le PRI, ni le failback : ``boiler_heat_rate_c_per_h`` et
``boiler_cool_rate_c_per_h`` restent les seules valeurs utilisées par le moteur. Les valeurs
apprises sont exposées pour comparaison (LOI 1 : repli identique, rien n'est remplacé).

Module pur : aucune dépendance Home Assistant.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime
from statistics import median
from typing import Any

HEAT_ON_W = 200.0          # au-dessus : la résistance chauffe réellement
MAX_GAP_S = 900.0          # un trou de mesure plus long coupe le segment
MIN_STEP_S = 20.0          # échantillons plus rapprochés : ignorés (anti-bruit)
MIN_HEAT_S = 600.0         # chauffe exploitable : au moins 10 min
MIN_HEAT_DELTA_C = 2.0     # et au moins 2 °C gagnés
MIN_REST_S = 1800.0        # repos exploitable : au moins 30 min
SETTLE_S = 900.0           # après une chauffe, on laisse la sonde se stabiliser 15 min
DRAW_WINDOW_S = 600.0      # fenêtre de détection d'un puisage
DRAW_DROP_C = 1.0          # chute dans la fenêtre qui signe un puisage
MAX_LOSS_C_H = 5.0         # au-delà, ce n'est plus du refroidissement
MIN_VOLUME_L, MAX_VOLUME_L = 50.0, 1000.0
MIN_TEMP_C, MAX_TEMP_C = 5.0, 100.0
MAX_SEGMENTS = 40          # historique conservé par type de segment
DRAW_DAYS_KEPT = 14
MIN_DAY_OBSERVED_S = 12 * 3600.0
READY_SAMPLES = 5          # nombre de segments à partir duquel un profil est « prêt »
WATER_WH_PER_L_C = 1.163

STATE_NONE = "AUCUNE_DONNEE"
STATE_LEARNING = "APPRENTISSAGE"
STATE_READY = "PRET"


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def _median(values: list[float]) -> float | None:
    return round(float(median(values)), 3) if values else None


class BoilerProfileLearner:
    """Apprend le profil de chauffe du boiler sans jamais commander quoi que ce soit."""

    def __init__(self) -> None:
        self._heat: list[dict[str, Any]] = []
        self._rest: list[dict[str, Any]] = []
        self._draw_hist: dict[int, list[float]] = {h: [] for h in range(24)}
        self._draw_day: str | None = None
        self._draw_today: dict[int, float] = {}
        self._observed_today_s = 0.0
        self._seg: dict[str, Any] | None = None
        self._window: deque[tuple[datetime, float]] = deque()
        self._draw_active = False
        self._last_at: datetime | None = None
        self._last_temp: float | None = None
        self._last_heat_end: datetime | None = None
        self.total_draws = 0

    # ------------------------------------------------------------------ persistance
    def restore(self, raw: Any) -> None:
        """Restaure l'historique terminé ; un segment en cours n'est jamais repris."""
        if not isinstance(raw, dict):
            return
        for key, target in (("heat", self._heat), ("rest", self._rest)):
            items = raw.get(key)
            if isinstance(items, list):
                target[:] = [dict(i) for i in items if isinstance(i, dict)][-MAX_SEGMENTS:]
        hist = raw.get("draw_hist")
        if isinstance(hist, dict):
            for hour in range(24):
                values = hist.get(str(hour), hist.get(hour))
                if isinstance(values, list):
                    self._draw_hist[hour] = [v for v in (_num(x) for x in values) if v is not None and v >= 0][-DRAW_DAYS_KEPT:]
        self.total_draws = int(_num(raw.get("total_draws")) or 0)

    def dump(self) -> dict[str, Any]:
        return {
            "heat": [dict(i) for i in self._heat[-MAX_SEGMENTS:]],
            "rest": [dict(i) for i in self._rest[-MAX_SEGMENTS:]],
            "draw_hist": {str(h): list(v)[-DRAW_DAYS_KEPT:] for h, v in self._draw_hist.items()},
            "total_draws": self.total_draws,
        }

    # ------------------------------------------------------------------ observation
    def observe(self, *, now: datetime, temp_c: Any, power_w: Any, boiler_on: bool) -> bool:
        """Enregistre une mesure ; renvoie True quand l'historique a changé (sauvegarde souhaitée)."""
        temp = _num(temp_c)
        if temp is None or not (MIN_TEMP_C <= temp <= MAX_TEMP_C):
            self._reset_stream()
            return False
        if self._last_at is not None:
            dt = (now - self._last_at).total_seconds()
            if dt < 0:
                self._reset_stream()
            elif dt < MIN_STEP_S:
                return False
        changed = self._roll_day(now)
        power = _num(power_w)
        heating = bool(boiler_on) and (power is None or power >= HEAT_ON_W)
        mode = "HEAT" if heating else "REST"
        dt = (now - self._last_at).total_seconds() if self._last_at else 0.0
        if self._last_at is not None and dt > MAX_GAP_S:
            changed |= self._close_segment()
            self._window.clear()
            self._draw_active = False
        elif self._last_at is not None:
            self._observed_today_s += dt

        draw = self._detect_draw(now, temp)
        if self._seg is not None and self._seg["mode"] != mode:
            changed |= self._close_segment()
        if self._seg is None:
            self._open_segment(now, temp, mode)
        else:
            self._extend_segment(now, temp, dt, power if heating else 0.0, draw)
        self._last_at, self._last_temp = now, temp
        return changed

    def _reset_stream(self) -> None:
        self._close_segment()
        self._window.clear()
        self._draw_active = False
        self._last_at = self._last_temp = None

    # ------------------------------------------------------------------ puisage
    def _detect_draw(self, now: datetime, temp: float) -> bool:
        window = self._window
        window.append((now, temp))
        while window and (now - window[0][0]).total_seconds() > DRAW_WINDOW_S:
            window.popleft()
        wmax = max(t for _, t in window)
        if wmax - temp < DRAW_DROP_C:
            self._draw_active = False
            return False
        if not self._draw_active:
            self._draw_active = True
            self.total_draws += 1
            drop = wmax - temp
        else:
            drop = max((self._last_temp or temp) - temp, 0.0)
        if drop > 0:
            self._draw_today[now.hour] = self._draw_today.get(now.hour, 0.0) + drop
        return True

    def _roll_day(self, now: datetime) -> bool:
        day = now.date().isoformat()
        if self._draw_day == day:
            return False
        changed = False
        if self._draw_day is not None and self._observed_today_s >= MIN_DAY_OBSERVED_S:
            for hour in range(24):
                hist = self._draw_hist[hour]
                hist.append(round(self._draw_today.get(hour, 0.0), 2))
                del hist[:-DRAW_DAYS_KEPT]
            changed = True
        self._draw_day, self._draw_today, self._observed_today_s = day, {}, 0.0
        return changed

    # ------------------------------------------------------------------ segments
    def _open_segment(self, now: datetime, temp: float, mode: str) -> None:
        settle = mode == "REST" and self._last_heat_end is not None and (now - self._last_heat_end).total_seconds() < SETTLE_S
        self._seg = {
            "mode": mode, "start_at": None if settle else now, "start_c": None if settle else temp,
            "last_at": now, "last_c": temp, "energy_wh": 0.0, "draw": False,
        }

    def _extend_segment(self, now: datetime, temp: float, dt: float, power: float | None, draw: bool) -> None:
        seg = self._seg
        assert seg is not None
        if seg["start_at"] is None:
            if self._last_heat_end is None or (now - self._last_heat_end).total_seconds() >= SETTLE_S:
                seg["start_at"], seg["start_c"] = now, temp
        elif seg["mode"] == "HEAT" and power:
            seg["energy_wh"] += power * dt / 3600.0
        if draw:
            seg["draw"] = True
        seg["last_at"], seg["last_c"] = now, temp

    def _close_segment(self) -> bool:
        seg, self._seg = self._seg, None
        if not seg or seg["start_at"] is None:
            return False
        duration_s = (seg["last_at"] - seg["start_at"]).total_seconds()
        delta = seg["last_c"] - seg["start_c"]
        if seg["mode"] == "HEAT":
            self._last_heat_end = seg["last_at"]
            return self._store_heat(seg, duration_s, delta)
        return self._store_rest(seg, duration_s, delta)

    def _store_heat(self, seg: dict[str, Any], duration_s: float, delta: float) -> bool:
        if duration_s < MIN_HEAT_S or delta < MIN_HEAT_DELTA_C or seg["draw"]:
            return False
        hours = duration_s / 3600.0
        avg_w = seg["energy_wh"] / hours
        if avg_w < HEAT_ON_W:
            return False
        volume = seg["energy_wh"] / (WATER_WH_PER_L_C * delta)
        self._heat.append({
            "at": seg["last_at"].isoformat(timespec="seconds"), "start_c": round(seg["start_c"], 2),
            "rate_c_h": round(delta / hours, 3), "per_kw": round(delta / hours / (avg_w / 1000.0), 3),
            "avg_w": round(avg_w, 1),
            "volume_l": round(volume, 1) if MIN_VOLUME_L <= volume <= MAX_VOLUME_L else None,
        })
        del self._heat[:-MAX_SEGMENTS]
        return True

    def _store_rest(self, seg: dict[str, Any], duration_s: float, delta: float) -> bool:
        if duration_s < MIN_REST_S or seg["draw"] or delta > 0.0:
            return False
        loss = -delta / (duration_s / 3600.0)
        if loss > MAX_LOSS_C_H:
            return False
        self._rest.append({
            "at": seg["last_at"].isoformat(timespec="seconds"),
            "avg_c": round((seg["start_c"] + seg["last_c"]) / 2.0, 2), "loss_c_h": round(loss, 3),
        })
        del self._rest[:-MAX_SEGMENTS]
        return True

    # ------------------------------------------------------------------ lecture
    def view(self) -> dict[str, Any]:
        heat_n, rest_n = len(self._heat), len(self._rest)
        draw_days = min((len(v) for v in self._draw_hist.values()), default=0)
        by_hour: list[float | None] = [
            round(sum(v) / len(v), 2) if v else None for _, v in sorted(self._draw_hist.items())
        ]
        known = [(v, h) for h, v in enumerate(by_hour) if v is not None]
        peak = max(known)[1] if known and max(known)[0] > 0 else None
        confidence = round(50.0 * min(1.0, heat_n / READY_SAMPLES) + 50.0 * min(1.0, rest_n / READY_SAMPLES), 1)
        if heat_n == 0 and rest_n == 0 and draw_days == 0 and self.total_draws == 0:
            state = STATE_NONE
        elif heat_n >= READY_SAMPLES and rest_n >= READY_SAMPLES:
            state = STATE_READY
        else:
            state = STATE_LEARNING
        return {
            "state": state,
            "confidence_pct": confidence,
            "heating_rate_c_h": _median([i["rate_c_h"] for i in self._heat]),
            "heating_rate_c_h_per_kw": _median([i["per_kw"] for i in self._heat]),
            "heating_samples": heat_n,
            "loss_c_h": _median([i["loss_c_h"] for i in self._rest]),
            "loss_samples": rest_n,
            "volume_l_effective": _median([i["volume_l"] for i in self._heat if i.get("volume_l")]),
            "draw_by_hour_c": by_hour,
            "draw_days": draw_days,
            "draw_peak_hour": peak,
            "draw_total_events": self.total_draws,
            "segment_active": self._seg["mode"] if self._seg and self._seg["start_at"] is not None else None,
        }
