"""Démarrage différé d'une machine : prise toujours alimentée, garde-fou et programmateur.

Procédure « prise toujours alimentée » (option ``socket_always_on``, par défaut pour le lave-linge) :

* la prise reste **allumée en permanence** : l'utilisateur charge sa machine et la lance quand il veut ;
* si un démarrage est détecté **hors heure** (plage fermée ou tarif défavorable), FoxCat **coupe la prise** et
  mémorise la machine comme « en attente » (``HORS_HEURE``) ;
* la prise est **rallumée** à la prochaine heure favorable (heure creuse / créneau du planificateur) ou dès que
  l'utilisateur la réclame (bouton de démarrage) ;
* un cycle déjà commencé n'est jamais coupé (LOI 1 : le cycle protégé reste prioritaire).

Programmateur (``PROGRAMME``) : l'utilisateur indique « prête pour HH:MM » et/ou « pas avant HH:MM ». La
prise est coupée (machine chargée et lancée côté appareil), puis rallumée au créneau retenu par le
planificateur, au plus tard à ``prête pour − durée du cycle`` pour tenir l'échéance.

Ce module est pur (sans Home Assistant) : il décide, le coordinateur commande.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

HOLD_OFF_HOURS = "HORS_HEURE"
HOLD_PROGRAM = "PROGRAMME"

#: Après un redémarrage différé, un démarrage détecté n'est plus recoupé pendant ce délai.
START_GRACE = timedelta(minutes=15)
#: Un démarrage détecté plus de ce délai après son début n'est plus considéré comme « tout juste lancé ».
GUARD_MAX_AGE_S = 120.0
#: Un programme jamais libéré par le planificateur expire (la machine est alors rendue).
PROGRAM_MAX = timedelta(hours=36)

RELEASE_USER = "UTILISATEUR"
RELEASE_FAVORABLE = "CRENEAU_FAVORABLE"
RELEASE_DEADLINE = "ECHEANCE"
RELEASE_EXPIRED = "PROGRAMME_EXPIRE"
HOLD_WAIT_TIME = "ATTENTE_HEURE"
HOLD_WAIT_SLOT = "ATTENTE_CRENEAU"


def _parse_clock(raw: Any) -> tuple[int, int] | None:
    try:
        parts = str(raw).strip().split(":")
        hour, minute = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    except (TypeError, ValueError, IndexError):
        return None
    if not (0 <= hour < 24 and 0 <= minute < 60):
        return None
    return hour, minute


def next_occurrence(raw: Any, now: datetime, *, after: datetime | None = None) -> datetime | None:
    """Prochaine occurrence de ``HH:MM`` strictement après ``after`` (par défaut ``now``), ou ``None`` si illisible."""
    clock = _parse_clock(raw)
    if clock is None:
        return None
    reference = after or now
    moment = now.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
    while moment <= reference:
        moment += timedelta(days=1)
    return moment


def hhmm(value: datetime | None) -> str:
    return value.strftime("%H:%M") if value else ""


def parse_iso(raw: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None


def build_program(ready_by: Any, start_after: Any, now: datetime) -> dict[str, Any] | None:
    """Programme absolu : heures résolues en dates réelles. ``None`` si aucune heure lisible n'est donnée."""
    # « Pas avant HH:MM » et « prête pour HH:MM » : prochaine occurrence ; la prête-pour suit toujours le « pas avant ».
    start_at = next_occurrence(start_after, now)
    ready_at = next_occurrence(ready_by, now, after=start_at or now)
    if start_at is None and ready_at is None:
        return None
    return {
        "armed_at": now.isoformat(),
        "start_after_at": start_at.isoformat() if start_at else None,
        "ready_by_at": ready_at.isoformat() if ready_at else None,
    }


def planner_overrides(program: dict[str, Any] | None, now: datetime) -> dict[str, str]:
    """Valeurs ``available_from`` / ``deadline`` (HH:MM) à donner au planificateur pour ce programme.

    ``available_from`` n'est transmis que s'il tombe aujourd'hui (les planificateurs lisent une heure du jour) ;
    sinon l'attente est tenue par :func:`program_release`.
    """
    if not program:
        return {}
    result: dict[str, str] = {}
    ready = parse_iso(program.get("ready_by_at"))
    if ready is not None:
        result["deadline"] = hhmm(ready)
    start = parse_iso(program.get("start_after_at"))
    if start is not None and start.date() == now.date() and start > now:
        result["available_from"] = hhmm(start)
    return result


def program_release(
    program: dict[str, Any] | None,
    now: datetime,
    *,
    favorable: bool,
    duration_minutes: float,
) -> tuple[bool, str]:
    """Faut-il rallumer la prise ? Retourne ``(libérer, raison)``.

    ``favorable`` : plage ouverte ET départ autorisé par le planificateur / le tarif.
    """
    if not program:
        return True, RELEASE_FAVORABLE
    armed = parse_iso(program.get("armed_at"))
    if armed is not None and now - armed >= PROGRAM_MAX:
        return True, RELEASE_EXPIRED
    start = parse_iso(program.get("start_after_at"))
    if start is not None and now < start:
        return False, HOLD_WAIT_TIME
    ready = parse_iso(program.get("ready_by_at"))
    if ready is not None and now >= ready - timedelta(minutes=max(float(duration_minutes), 1.0)):
        return True, RELEASE_DEADLINE
    if favorable:
        return True, RELEASE_FAVORABLE
    return False, HOLD_WAIT_SLOT


def in_grace(released_at: Any, now: datetime) -> bool:
    moment = parse_iso(released_at)
    return moment is not None and timedelta(0) <= now - moment < START_GRACE


def guard_should_cut(
    *,
    always_on: bool,
    management: bool,
    stopped: bool,
    backup_on: bool,
    cycle_state: str,
    cycle_origin: str,
    started_at: datetime | None,
    now: datetime,
    favorable: bool,
    grace: bool,
    already_pending: bool,
) -> bool:
    """Vrai si un démarrage hors heure vient d'être détecté et que la prise doit être coupée.

    Ne coupe jamais : un cycle lancé par l'utilisateur (bouton) ou par une entité de cycle externe, un cycle
    déjà protégé depuis plus de deux minutes, une machine hors gestion automatique, le mode Backup, ou la
    période de grâce qui suit un redémarrage différé.
    """
    if not always_on or not management or stopped or backup_on or grace or already_pending or favorable:
        return False
    if cycle_state == "START_DETECTED":
        return True
    if cycle_state == "PROTECTED_CYCLE" and cycle_origin == "POWER_DETECTED" and started_at is not None:
        return (now - started_at).total_seconds() <= GUARD_MAX_AGE_S
    return False


def pending_release(
    entry: dict[str, Any] | None,
    now: datetime,
    *,
    favorable: bool,
    duration_minutes: float,
) -> tuple[bool, str]:
    """Une machine en attente doit-elle être rallumée ? Programme > créneau favorable."""
    if not entry or not entry.get("pending"):
        return False, ""
    program = entry.get("program")
    if program:
        return program_release(program, now, favorable=favorable, duration_minutes=duration_minutes)
    return (True, RELEASE_FAVORABLE) if favorable else (False, HOLD_WAIT_SLOT)
