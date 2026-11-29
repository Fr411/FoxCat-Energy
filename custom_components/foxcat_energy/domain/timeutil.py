"""Arithmétique de temps réel (insensible au changement d'heure).

En Python, la différence de deux ``datetime`` qui partagent le même ``tzinfo`` est calculée sur
l'heure murale : au passage à l'heure d'été (ou d'hiver), 15 s réelles peuvent donner 3 615 s (ou
-3 585 s). Toute intégration d'énergie ou durée de planification doit donc passer par ces fonctions.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

_UTC = timezone.utc


def _utc(value: datetime) -> datetime:
    # Un datetime naïf est supposé déjà exprimé dans une base linéaire (tests, séries synthétiques).
    return value if value.tzinfo is None else value.astimezone(_UTC)


def elapsed_seconds(later: datetime, earlier: datetime) -> float:
    """Secondes réellement écoulées entre ``earlier`` et ``later`` (DST sans effet)."""
    return (_utc(later) - _utc(earlier)).total_seconds()


def add_real(moment: datetime, delta: timedelta) -> datetime:
    """``moment`` + ``delta`` en temps réel, résultat exprimé dans le fuseau de ``moment``."""
    if moment.tzinfo is None:
        return moment + delta
    return (moment.astimezone(_UTC) + delta).astimezone(moment.tzinfo)
