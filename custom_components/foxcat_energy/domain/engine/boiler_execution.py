"""Vérification d'exécution d'une commande boiler (règles pures, sans Home Assistant).

Le capteur de puissance du boiler ne se rafraîchit que toutes les 30 s : juste après
une commande, la chauffe est donc invisible pendant une trame entière. FoxCat vérifie
à +30 s puis +60 s (deux trames) et ne conclut à un échec qu'après la seconde.
Un échec constaté peut ensuite être corrigé si la chauffe apparaît plus tard.
"""
from __future__ import annotations

# Instants de vérification, comptés depuis l'envoi de la commande (deux trames de 30 s).
VERIFY_AT_S: tuple[float, ...] = (30.0, 60.0)
# Après un échec de vérification, FoxCat continue de surveiller la commande pendant ce délai.
RECONCILE_WINDOW_S = 900.0
# Puissance au-dessus de laquelle le boiler est considéré en chauffe (voir ``snapshot``).
OK = "OK"
LOGICAL_KO = "LOGICAL_KO"      # le thermostat n'est pas dans l'état demandé
PHYSICAL_KO = "PHYSICAL_KO"    # le thermostat est bon mais la chauffe n'est pas (encore) mesurée

BOOST_COMMANDS = frozenset({"ECS_MODULE_ON_65", "ECS_MODULE_UPGRADE_65", "ECS_MODULE_SET_65"})


def is_off_command(command: str) -> bool:
    return command.startswith("BOILER_OFF") or command == "ECS_MODULE_OFF"


def is_boost_command(command: str) -> bool:
    return command in BOOST_COMMANDS


def check(
    command: str,
    climate_state: str,
    setpoint_c: float,
    boost_setpoint_c: float,
    boiler_on: bool,
) -> str:
    """Compare l'état constaté à celui que la commande devait produire."""
    off = is_off_command(command)
    logical_ok = climate_state == "off" if off else climate_state == "heat"
    if is_boost_command(command) and not off:
        logical_ok = logical_ok and setpoint_c >= boost_setpoint_c - 1
    if not logical_ok:
        return LOGICAL_KO
    physical_ok = (not boiler_on) if off else boiler_on
    return OK if physical_ok else PHYSICAL_KO


def failure_reason(command: str, climate_state: str, boiler_power_w: float, verdict: str) -> str:
    """Texte de l'échec, avec la cause probable."""
    seconds = int(VERIFY_AT_S[-1])
    base = (
        f"Commande {command} non confirmée après {seconds} s ({len(VERIFY_AT_S)} trames de vérification). "
        f"Climate={climate_state}, boiler={boiler_power_w:.0f} W."
    )
    if verdict == PHYSICAL_KO:
        return base + " Le thermostat a bien reçu l'ordre ; la puissance n'a pas été mesurée. Réévaluation automatique."
    return base + " Le thermostat n'est pas passé dans l'état demandé."


def can_reconcile(failed_at_s_ago: float | None) -> bool:
    """Un échec de vérification reste réévaluable pendant ``RECONCILE_WINDOW_S``."""
    return failed_at_s_ago is not None and 0.0 <= failed_at_s_ago <= RECONCILE_WINDOW_S
