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
#: Après la libération d'un programme, si aucun cycle n'apparaît, le suivi s'arrête (et les heures saisies sont effacées).
RUN_NO_CYCLE_MAX = timedelta(hours=3)

RELEASE_USER = "UTILISATEUR"
RELEASE_FAVORABLE = "CRENEAU_FAVORABLE"
RELEASE_DEADLINE = "ECHEANCE"
RELEASE_EXPIRED = "PROGRAMME_EXPIRE"
RELEASE_SCHEDULED = "HEURE_PROGRAMMEE"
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


def build_program(
    ready_by: Any, start_after: Any, now: datetime, duration_minutes: float | None = None
) -> dict[str, Any] | None:
    """Programme absolu : heures résolues en dates réelles. ``None`` si aucune heure n'est lisible.

    Avec ``duration_minutes`` (durée du cycle de la machine, appris ou saisi), le départ est calculé pour que la
    machine **termine à l'heure demandée** : ``départ = prête pour − durée`` (jamais avant « pas avant », jamais dans
    le passé). Sans « prête pour », le départ est « pas avant » et la fin en découle. ``late`` indique que l'heure
    demandée ne peut plus être tenue (la fin calculée la dépasse).
    """
    # « Pas avant HH:MM » et « prête pour HH:MM » : prochaine occurrence ; la prête-pour suit toujours le « pas avant ».
    start_after_at = next_occurrence(start_after, now)
    ready_at = next_occurrence(ready_by, now, after=start_after_at or now)
    if start_after_at is None and ready_at is None:
        return None
    program: dict[str, Any] = {
        "armed_at": now.isoformat(),
        "start_after_at": start_after_at.isoformat() if start_after_at else None,
        "ready_by_at": ready_at.isoformat() if ready_at else None,
    }
    if duration_minutes is not None:
        duration = timedelta(minutes=max(float(duration_minutes), 1.0))
        start_at = (ready_at - duration) if ready_at else start_after_at
        if start_after_at is not None and start_at < start_after_at:
            start_at = start_after_at
        start_at = max(start_at, now)
        end_at = start_at + duration
        program.update({
            "start_at": start_at.isoformat(),
            "end_at": end_at.isoformat(),
            "duration_min": round(duration.total_seconds() / 60.0, 1),
            "late": bool(ready_at is not None and end_at > ready_at + timedelta(minutes=1)),
        })
    return program


def plan_override(program: dict[str, Any] | None) -> dict[str, Any]:
    """Départ et fin programmés, à afficher dans le planificateur (vide si le programme n'a pas d'heure de départ)."""
    if not program or not program.get("start_at") or not program.get("end_at"):
        return {}
    return {
        "planned_start": program["start_at"],
        "planned_end": program["end_at"],
        "segments": [{"start": program["start_at"], "end": program["end_at"]}],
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
    start = parse_iso(program.get("start_at") or program.get("start_after_at"))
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
    scheduled = parse_iso(program.get("start_at"))
    if scheduled is not None:
        # Départ calculé avec la durée de la machine : la prise est rallumée à cette heure précise.
        return (True, RELEASE_SCHEDULED) if now >= scheduled else (False, HOLD_WAIT_TIME)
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


def run_update(run: dict[str, Any] | None, protected: bool, now: datetime) -> tuple[dict[str, Any] | None, bool]:
    """Suivi d'un programme libéré : ``(run, terminé)``. Terminé quand le cycle lancé est fini, ou faute de cycle
    dans les ``RUN_NO_CYCLE_MAX``. Le coordinateur efface alors les heures saisies pour recommencer."""
    if not run:
        return None, False
    if protected:
        return {**run, "seen_cycle": True}, False
    if run.get("seen_cycle"):
        return None, True
    released = parse_iso(run.get("released_at"))
    if released is not None and now - released >= RUN_NO_CYCLE_MAX:
        return None, True
    return run, False
