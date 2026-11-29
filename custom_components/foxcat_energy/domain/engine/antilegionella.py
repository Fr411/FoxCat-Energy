"""Cycle anti-légionelle : 65 °C (par défaut) maintenus au moins 1 h, uniquement en heures creuses.

Module pur (aucune dépendance à Home Assistant). L'utilisateur arme le cycle avec l'interrupteur
« Anti-légionelle » ; tant qu'il est armé :

* hors heures creuses : rien ne chauffe, le compteur de maintien est remis à zéro ;
* en heures creuses : le boiler est piloté à la consigne anti-légionelle, et le temps passé à
  ``consigne - 1 °C`` ou plus est cumulé ;
* quand le maintien atteint la durée demandée (jamais moins de 60 min) : cycle terminé, l'interrupteur
  est désarmé et la date est mémorisée.

Les sécurités gardent la priorité : le cycle est refusé si la sécurité thermique est trop proche de la
consigne, si le boiler est désactivé ou si le contrat n'a pas d'heures creuses.
"""
from __future__ import annotations

from typing import Any, Iterable

KEY_ENABLED = "antilegionella_enabled"
KEY_TEMP = "antilegionella_temp_c"
KEY_HOLD = "antilegionella_hold_min"
KEY_LAST_DONE = "antilegionella_last_done_at"

DEFAULT_TEMP_C = 65.0
MIN_TEMP_C = 60.0
MAX_TEMP_C = 70.0
MIN_HOLD_MIN = 60.0
DEFAULT_HOLD_MIN = 60.0
SAFETY_MARGIN_C = 2.0
HOLD_BAND_C = 1.0      # le maintien compte à partir de consigne - 1 °C
RESET_BAND_C = 5.0     # sous consigne - 5 °C le maintien repart de zéro
MAX_STEP_S = 120.0     # un trou de mesure plus long ne compte pas comme du maintien

INACTIF = "INACTIF"
ATTENTE_HC = "ATTENTE_HC"
CHAUFFE = "CHAUFFE"
MAINTIEN = "MAINTIEN"
TERMINE = "TERMINE"
IMPOSSIBLE = "IMPOSSIBLE"


def target_temperature(settings: dict[str, Any]) -> float:
    try:
        value = float(settings.get(KEY_TEMP, DEFAULT_TEMP_C))
    except (TypeError, ValueError):
        value = DEFAULT_TEMP_C
    return min(max(value, MIN_TEMP_C), MAX_TEMP_C)


def hold_minutes(settings: dict[str, Any]) -> float:
    try:
        value = float(settings.get(KEY_HOLD, DEFAULT_HOLD_MIN))
    except (TypeError, ValueError):
        value = DEFAULT_HOLD_MIN
    return max(value, MIN_HOLD_MIN)


def initial_state() -> dict[str, Any]:
    return {"phase": INACTIF, "hold_s": 0.0, "last_ts": None, "active": False, "disarm": False, "reason": ""}


def step(
    state: dict[str, Any] | None,
    *,
    now_ts: float,
    settings: dict[str, Any],
    temp_c: float | None,
    in_offpeak: bool,
    has_offpeak: bool,
) -> dict[str, Any]:
    """Un pas de la machine à états. ``active`` = le boiler doit être piloté à la consigne anti-légionelle."""
    prev = state or initial_state()
    target = target_temperature(settings)
    hold_s = hold_minutes(settings) * 60.0
    last_ts = prev.get("last_ts")
    dt = 0.0 if last_ts is None else min(max(now_ts - float(last_ts), 0.0), MAX_STEP_S)
    out = {"phase": INACTIF, "hold_s": 0.0, "last_ts": now_ts, "active": False, "disarm": False, "reason": ""}

    if not bool(settings.get(KEY_ENABLED, False)):
        return out
    if not bool(settings.get("boiler_enabled", True)):
        return {**out, "phase": IMPOSSIBLE, "reason": "Boiler désactivé : cycle anti-légionelle impossible."}
    if not has_offpeak:
        return {**out, "phase": IMPOSSIBLE, "reason": "Pas d'heures creuses (contrat sans HP/HC) : cycle anti-légionelle impossible."}
    try:
        safety = float(settings.get("boiler_temp_safety_c", 68.0))
    except (TypeError, ValueError):
        safety = 68.0
    if target > safety - SAFETY_MARGIN_C:
        return {**out, "phase": IMPOSSIBLE, "reason": (
            f"Sécurité thermique à {safety:.0f} °C : relevez-la à {target + SAFETY_MARGIN_C:.0f} °C au moins "
            f"pour chauffer à {target:.0f} °C."
        )}
    if not in_offpeak:
        return {**out, "phase": ATTENTE_HC, "reason": "En attente des heures creuses."}
    if temp_c is None:
        return {**out, "phase": ATTENTE_HC, "reason": "Sonde du boiler indisponible : cycle suspendu."}

    held = float(prev.get("hold_s") or 0.0) if prev.get("phase") in {CHAUFFE, MAINTIEN} else 0.0
    if temp_c >= target - HOLD_BAND_C:
        held += dt
    elif temp_c < target - RESET_BAND_C:
        held = 0.0
    if held >= hold_s:
        return {**out, "phase": TERMINE, "hold_s": held, "disarm": True, "reason": "Cycle anti-légionelle terminé."}
    phase = MAINTIEN if temp_c >= target - HOLD_BAND_C else CHAUFFE
    remaining = max(hold_s - held, 0.0) / 60.0
    reason = (
        f"Maintien à {target:.0f} °C : encore {remaining:.0f} min." if phase == MAINTIEN
        else f"Chauffe vers {target:.0f} °C ({temp_c:.1f} °C)."
    )
    return {**out, "phase": phase, "hold_s": held, "active": True, "reason": reason}


def plan(
    state: dict[str, Any] | None,
    *,
    now_ts: float,
    settings: dict[str, Any],
    temp_c: float | None,
    hc_ranges: Iterable[tuple[int, int]],
    heat_rate_c_per_h: float,
    last_done_at: str | None = None,
) -> dict[str, Any]:
    """Entrée du planificateur : ce que le cycle va faire et quand (pour l'affichage et le programme)."""
    st = state or initial_state()
    target = target_temperature(settings)
    hold_min = hold_minutes(settings)
    armed = bool(settings.get(KEY_ENABLED, False))
    ranges = sorted((int(a), int(b)) for a, b in hc_ranges)
    result: dict[str, Any] = {
        "armed": armed, "phase": st.get("phase", INACTIF), "target_c": target, "hold_min": hold_min,
        "temp_c": temp_c, "start_ts": None, "end_ts": None, "windows": [list(r) for r in ranges],
        "held_min": round(float(st.get("hold_s") or 0.0) / 60.0, 1), "last_done_at": last_done_at,
        "status": "INACTIF", "label": "", "reason": st.get("reason") or "",
    }
    if not armed:
        return result
    phase = st.get("phase")
    if phase == IMPOSSIBLE:
        return {**result, "status": "IMPOSSIBLE", "label": "Impossible"}
    rate = max(float(heat_rate_c_per_h or 0.0), 0.5)
    heating_s = 0.0 if temp_c is None else max(target - temp_c, 0.0) / rate * 3600.0
    needed_s = heating_s + hold_min * 60.0
    current = next((r for r in ranges if r[0] <= now_ts < r[1]), None)
    upcoming = next((r for r in ranges if r[0] > now_ts), None)
    if current is not None:
        start = int(now_ts)
        window_end = current[1]
        status = "MAINTIEN" if phase == MAINTIEN else "MAINTENANT"
        label = "Maintien à %.0f °C" % target if phase == MAINTIEN else "Chauffe à %.0f °C" % target
    elif upcoming is not None:
        start, window_end, status, label = upcoming[0], upcoming[1], "PROGRAMME", "Programmé"
    else:
        return {**result, "status": "AUCUNE_HC", "label": "Aucune heure creuse prévue"}
    end = start + int(needed_s)
    reason = result["reason"]
    if end > window_end:
        reason = (reason + " " if reason else "") + "Plage trop courte pour tout le cycle : il sera repris à la plage suivante."
        end = window_end
    return {**result, "start_ts": start, "end_ts": end, "status": status, "label": label, "reason": reason}
