from __future__ import annotations

from .models import EnergySnapshot


# FONCTION : boiler_surplus_before_load_w — Return the network surplus available before the boiler load
def boiler_surplus_before_load_w(snapshot: EnergySnapshot) -> float:
    """Return the network surplus available before the boiler load.

    ``grid_net_w`` is positive on export and negative on import. When the boiler
    is already ON, its measured power is added back so a protected machine does
    not automatically force the boiler OFF merely because the boiler itself has
    consumed the export.
    """
    available = snapshot.grid_net_w
    if snapshot.boiler_on:
        available += max(snapshot.boiler_power_w, 0.0)
    return max(available, 0.0)


# FONCTION : hc_parallel_headroom_ok — Marge de puissance pour le boiler en HC pendant un cycle machine
def hc_parallel_headroom_ok(snapshot: EnergySnapshot, settings: dict[str, object]) -> bool:
    """Vrai si le boiler peut chauffer en parallèle d'un cycle machine sans dépasser les limites du planificateur.

    Consommation totale de la maison avec le boiler (``planner_max_parallel_power_w``) et import réseau avec le
    boiler (``planner_grid_import_limit_w``). Le boiler déjà allumé est déjà compté dans les mesures.
    """
    boiler_w = max(float(settings.get("boiler_power_w", 0.0)), 0.0)
    extra = 0.0 if snapshot.boiler_on else boiler_w
    max_parallel = float(settings.get("planner_max_parallel_power_w", 5000.0))
    import_limit = float(settings.get("planner_grid_import_limit_w", 5000.0))
    return snapshot.house_w + extra <= max_parallel and snapshot.import_w + extra <= import_limit


# FONCTION : protected_cycle_boiler_allowed — Allow boiler during a protected appliance cycle only on real surplus
def protected_cycle_boiler_allowed(
    snapshot: EnergySnapshot,
    settings: dict[str, object],
    *,
    margin_w: float = 0.0,
    hc_parallel: bool = False,
) -> bool:
    """Allow boiler during a protected appliance cycle only on real surplus.

    A protected cycle keeps priority, but no longer forbids the boiler by
    itself. The boiler may run when the measured PV surplus remaining after the
    protected appliance is sufficient to cover the configured boiler power.
    """
    if not snapshot.machine_active:
        return True
    required = max(float(settings.get("boiler_power_w", 0.0)) + margin_w, 0.0)
    if boiler_surplus_before_load_w(snapshot) >= required:
        return True
    # Heures creuses : le boiler chauffe sur le réseau en parallèle de la machine tant que les limites tiennent.
    return bool(hc_parallel) and hc_parallel_headroom_ok(snapshot, settings)


# FONCTION : protected_cycle_boiler_allowed_stable — Two-frame guard used before starting/maintaining the boiler
def protected_cycle_boiler_allowed_stable(
    snapshot: EnergySnapshot,
    t0: EnergySnapshot,
    settings: dict[str, object],
    *,
    hc_parallel: bool = False,
) -> bool:
    """Two-frame guard used before starting/maintaining the boiler.

    If a protected cycle has just started between T0 and NOW, wait for a fresh
    acquisition instead of authorising the boiler from a pre-machine sample.
    """
    if not snapshot.machine_active:
        return True
    if not t0.machine_active:
        return False
    return (
        protected_cycle_boiler_allowed(snapshot, settings, hc_parallel=hc_parallel)
        and protected_cycle_boiler_allowed(t0, settings, hc_parallel=hc_parallel)
    )
