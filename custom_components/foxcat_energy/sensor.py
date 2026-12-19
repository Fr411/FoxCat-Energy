from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfPower, UnitOfTemperature, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import (
    ACCOUNTING_APPLIANCE_LABELS,
    DOMAIN,
    VERSION,
    CONF_GRID_SIGNED_SENSOR,
    CONF_PV_SENSOR,
)
from .runtime.coordinator import FoxCatEnergyCoordinator
from .devices_layout import HUB_DEVICE
from .entity import FoxCatEntity
from .runtime.registry import registry_diagnostics
from .trading.virtual_assets.config import (
    CONF_BATTERY_CAPACITY,
    CONF_BATTERY_CHARGE_EFFICIENCY,
    CONF_BATTERY_DISCHARGE_EFFICIENCY,
    CONF_BATTERY_MAX_CHARGE,
    CONF_BATTERY_MAX_DISCHARGE,
    CONF_BATTERY_RESERVE,
    CONF_ENABLED as CONF_VIRTUAL_ASSETS_ENABLED,
    CONF_EV_CAPACITY,
    CONF_EV_CHARGE_EFFICIENCY,
    CONF_EV_ENABLED,
    CONF_EV_MAX_CHARGE,
    CONF_SHADOW as CONF_VIRTUAL_ASSETS_SHADOW,
)


# --- Conseil météo (consultatif) : valeurs publiées en attributs, jamais lues par le moteur ------
_WEATHER_NOTICE = "Conseil, non appliqué"


def _daily_report_state(d: dict[str, Any]) -> str:
    last = d.get("daily_report") or {}
    if not last:
        return "Aucun envoi"
    if last.get("sent"):
        return f"Envoyé ({'IA' if last.get('source') == 'ia' else 'texte'}{', graphique' if last.get('chart') else ''})"
    return "Échec"


def _daily_report_attributes(d: dict[str, Any]) -> dict[str, Any]:
    last = d.get("daily_report") or {}
    return {
        "envoye_le": last.get("at"), "source": last.get("source"), "graphique": last.get("chart"),
        "titre": last.get("title"), "message": last.get("message"), "erreur": last.get("error") or None,
    }


def _weather_iso(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else None


# Un capteur « journal des erreurs » par moteur : (clé de moteur, libellé, appareil d'origine).
_JOURNAL_ENGINE_SENSORS: tuple[tuple[str, str, str], ...] = (
    ("boiler", "Boiler", "boiler"),
    ("onduleur", "Onduleur", "pri"),
    ("machines", "Machines", "machines"),
    ("ems", "Mesures EMS", "ems"),
    ("tarification", "Tarification", "pricing"),
    ("systeme", "Système", "ems"),
)


def _journal_state(view: dict[str, Any]) -> str:
    """Dernière entrée du journal en une ligne (heure locale), ou « Aucune erreur »."""
    last = view.get("last")
    if not last:
        return "Aucune erreur"
    when = dt_util.parse_datetime(str(last.get("heure", "")))
    stamp = dt_util.as_local(when).strftime("%d/%m %H:%M") if when else "?"
    return f"{stamp} · {last.get('etat', '')} · {last.get('message', '')}"[:250]


def _journal_attributes(view: dict[str, Any]) -> dict[str, Any]:
    return {"nombre_entrees": view.get("count", 0), "entrees": view.get("entries", [])}


def _weather_day_attributes(d: dict[str, Any]) -> dict[str, Any]:
    advice = d["weather"]["advice"]
    return {
        "statut": _WEATHER_NOTICE,
        "disponible": advice.available,
        "raison": advice.reason,
        "resolution": advice.source_resolution,
        "entite_meteo": d["weather"].get("entity"),
        "jour_vise": advice.target_day.isoformat() if advice.target_day else None,
        "ensoleillement": advice.target_label,
        "indice_soleil_pct": round(advice.target_sun_index * 100) if advice.target_sun_index is not None else None,
        "confiance_pct": advice.confidence,
        "temperature_min_c": advice.temp_min_c,
        "temperature_max_c": advice.temp_max_c,
        "mis_a_jour": _weather_iso(advice.updated_at),
        "jours": [
            {"jour": day.day.isoformat(), "ensoleillement": day.label,
             "indice_soleil_pct": round(day.sun_index * 100) if day.sun_index is not None else None}
            for day in advice.days[:4]
        ],
        # Courbe pour le dashboard : t = début de l'heure, s = soleil 0-100, j = 1 si jour, c = condition, T = °C.
        "heures": [
            {"t": _weather_iso(point.at), "s": round(point.sun_index * 100), "j": 1 if point.daylight else 0,
             "c": point.condition, "T": point.temperature_c}
            for point in advice.hours
        ],
    }


def _weather_boiler_attributes(d: dict[str, Any]) -> dict[str, Any]:
    advice = d["weather"]["advice"]
    hold = d["weather"]["hold"]
    return {
        "statut": "Conseil appliqué : report du démarrage réseau du boiler" if hold.get("active") else _WEATHER_NOTICE,
        "conseil": advice.boiler_text,
        "report_actif": bool(hold.get("active")),
        "report_detail": hold.get("reason"),
        "confiance_pct": advice.confidence,
    }


def _weather_machines_attributes(d: dict[str, Any]) -> dict[str, Any]:
    advice = d["weather"]["advice"]
    return {
        "statut": _WEATHER_NOTICE,
        "conseil": advice.machines_text,
        "debut": _weather_iso(advice.machines_start),
        "fin": _weather_iso(advice.machines_end),
    }


def _weather_heating_attributes(d: dict[str, Any]) -> dict[str, Any]:
    advice = d["weather"]["advice"]
    return {"statut": _WEATHER_NOTICE, "conseil": advice.heating_text}


def _weather_reliability_state(d: dict[str, Any]) -> Any:
    pct = d["weather"]["reliability"].get("hit_pct")
    return pct if pct is not None else "En apprentissage"


def _weather_reliability_attributes(d: dict[str, Any]) -> dict[str, Any]:
    rel = d["weather"]["reliability"]
    return {
        "jours_evalues": rel.get("days_scored"),
        "reussites": rel.get("hits"),
        "a_une_classe_pres": rel.get("within_one"),
        "reussite_a_une_classe_pres_pct": rel.get("within_one_pct"),
        "production_reference_kwh": rel.get("reference_kwh"),
        "explication": (
            "Chaque matin, la prévision du jour est mémorisée ; chaque soir, elle est comparée à la production "
            "réelle (ensoleillé, variable ou couvert, par rapport aux meilleurs jours des 90 derniers jours). "
            "Le calcul démarre après 7 jours de production mesurée."
        ),
    }


# FONCTION ASYNCHRONE : async_setup_entry — traitement asynchrone : setup entry
async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    c: FoxCatEnergyCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[SensorEntity] = [
        FoxCatValueSensor(c, "modele_sources", "Modèle des sources énergétiques", "mdi:source-branch", "sources", lambda d: "2 SOURCES SIGNÉES" if c.config.get(CONF_GRID_SIGNED_SENSOR) else "COMPATIBILITÉ LEGACY"),
        FoxCatValueSensor(c, "source_reseau", "Source puissance réseau active", "mdi:transmission-tower", "sources", lambda d: (d.get("metronome", {}).get("fallback_entity") if d.get("metronome", {}).get("source") == "SECOURS" else d.get("metronome", {}).get("primary_entity")) or c.config.get(CONF_GRID_SIGNED_SENSOR) or "Legacy"),
        FoxCatValueSensor(c, "source_pv", "Source production photovoltaïque", "mdi:solar-power", "sources", lambda d: c.config.get(CONF_PV_SENSOR) or "Indisponible"),
        FoxCatValueSensor(c, "phase", "Phase de régulation", "mdi:state-machine", "ems", lambda d: d["core"]["phase"]),
        FoxCatValueSensor(c, "fsm_status", "Machine à états EMS • État", "mdi:state-machine", "ems", lambda d: d["core"].get("fsm_status", "INCONNU")),
        FoxCatNumericSensor(c, "fsm_transition_count", "Machine à états EMS • Transitions", "mdi:counter", "ems", lambda d: d["core"].get("fsm_transition_count", 0)),
        FoxCatValueSensor(c, "fsm_last_transition", "Machine à états EMS • Dernière transition", "mdi:swap-horizontal", "ems", lambda d: d["core"].get("fsm_last_transition", "AUCUNE")),
        FoxCatValueSensor(c, "fsm_last_transition_at", "Machine à états EMS • Dernière transition à", "mdi:clock-check-outline", "ems", lambda d: _iso(d["core"].get("fsm_last_transition_at"))),
        FoxCatValueSensor(c, "ack", "Validation d’exécution EMS", "mdi:check-decagram-outline", "ems", lambda d: d["core"]["ack"]),
        FoxCatValueSensor(c, "derniere_raison", "Dernière décision EMS", "mdi:information-outline", "ems", lambda d: d["core"]["last_reason"]),
        FoxCatValueSensor(c, "action_en_attente", "Action en attente", "mdi:progress-clock", "ems", lambda d: d["core"]["pending_action"]),
        FoxCatValueSensor(c, "demande_boiler", "Demande chauffe-eau", "mdi:water-boiler-auto", "boiler", lambda d: d["core"]["boiler_demand"]),
        FoxCatValueSensor(c, "origine_boiler", "Origine de la demande chauffe-eau", "mdi:source-branch", "boiler", lambda d: d["core"]["boiler_origin"]),
        FoxCatValueSensor(c, "boiler_override_utilisateur", "Boiler • Commande utilisateur", "mdi:account-cog-outline", "user_functions", lambda d: d["core"].get("boiler_user_override", "AUTO")),
        FoxCatValueSensor(c, "execution_status", "État d’exécution chauffe-eau", "mdi:progress-check", "boiler", lambda d: d["core"]["execution_status"]),
        FoxCatValueSensor(c, "execution_command", "Commande chauffe-eau vérifiée", "mdi:code-tags-check", "boiler", lambda d: d["core"]["execution_command"]),
        FoxCatValueSensor(c, "execution_failure_reason", "Raison d'échec d'exécution", "mdi:alert-circle-outline", "boiler", lambda d: d["core"]["execution_failure_reason"] or "Aucune"),
        FoxCatNumericSensor(c, "execution_retries", "Tentatives d'exécution", "mdi:counter", "boiler", lambda d: d["core"]["execution_retries"]),
        FoxCatNumericSensor(c, "erreur_ack", "Erreur ACK", "mdi:delta", "ems", lambda d: d["core"]["ack_error"], UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "reseau_reference_action", "Réseau avant action", "mdi:transmission-tower", "ems", lambda d: d["core"]["action_reference_grid"], UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "reseau_attendu", "Réseau attendu", "mdi:transmission-tower", "ems", lambda d: d["core"]["grid_expected"], UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "variation_attendue", "Variation attendue", "mdi:swap-vertical", "ems", lambda d: d["core"]["pending_delta"], UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "production_pv", "Puissance de production photovoltaïque", "mdi:solar-power", "energy", lambda d: d["snapshot"].pv_w, UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "consommation_maison", "Puissance de consommation maison", "mdi:home-lightning-bolt", "energy", lambda d: d["snapshot"].house_w, UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "intensite_reseau", "Intensité réseau", "mdi:current-ac", "ems", lambda d: d["grid_load"].get("current_a"), "A", SensorDeviceClass.CURRENT),
        FoxCatBreakerLoadSensor(c, "charge_disjoncteur_pct", "Charge du disjoncteur principal", "mdi:gauge", "ems", lambda d: d["grid_load"].get("load_pct"), PERCENTAGE),
        FoxCatNumericSensor(c, "peak_shaving_decharge_w", "Peak shaving • Décharge batterie demandée", "mdi:battery-arrow-down", "ems", lambda d: d["grid_load"].get("discharge_w"), UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "chauffage_decalage_consigne", "Décalage de consigne", "mdi:thermometer-plus", "ems", lambda d: d["heating_boost"].get("offset_c"), UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, suggested_object_id="foxcat_chauffage_decalage_consigne"),
        FoxCatNumericSensor(c, "chauffage_pas_accordes", "Pas accordés", "mdi:stairs-up", "ems", lambda d: d["heating_boost"].get("steps")),
        FoxCatNumericSensor(c, "chauffage_surplus_calcule", "Surplus calculé", "mdi:solar-power-variant", "ems", lambda d: d["heating_boost"].get("surplus_w"), UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatValueSensor(c, "chauffage_statut", "Statut", "mdi:radiator", "ems", lambda d: d["heating_boost"].get("reason"), attributes=lambda d: {"calcule_a": d["heating_boost"].get("computed_at"), "calcule_par": d["heating_boost"].get("computed_by"), "fonction_activee": d["heating_boost"].get("enabled")}),
        FoxCatValueSensor(c, "statut_delestage", "Statut délestage haute consommation", "mdi:home-lightning-bolt-outline", "ems", lambda d: d["load_shed"].get("reason"), attributes=lambda d: {
            "actif": bool(d["load_shed"].get("active")),
            "active_reglage": d["load_shed"].get("peak_enabled"),
            "mode_automatique": d["load_shed"].get("peak_automatic"),
            "mesure_valide": d["load_shed"].get("peak_valid"),
            "base_de_mesure": d["load_shed"].get("basis"),
            "base_de_mesure_libelle": d["load_shed"].get("basis_label"),
            "puissance_mesuree_w": d["load_shed"].get("measured_w"),
            "puissance_maison_w": d["load_shed"].get("house_w"),
            "import_reseau_w": d["load_shed"].get("import_w"),
            "seuil_declenchement_w": d["load_shed"].get("trigger_w"),
            "seuil_rearmement_w": d["load_shed"].get("release_w"),
            "capacite_disjoncteur_w": d["load_shed"].get("breaker_limit_w"),
            "origine_seuil": d["load_shed"].get("threshold_source"),
            "trames_confirmation": d["load_shed"].get("confirm_frames"),
            "trames_rearmement": d["load_shed"].get("release_frames"),
            "trames_hautes": d["load_shed"].get("high_frames"),
            "trames_basses": d["load_shed"].get("low_frames"),
        }),
        FoxCatNumericSensor(c, "reinjection_reseau", "Puissance réinjectée au réseau", "mdi:transmission-tower-export", "energy", lambda d: d["snapshot"].export_w, UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "prelevement_reseau", "Puissance prélevée au réseau", "mdi:transmission-tower-import", "energy", lambda d: d["snapshot"].import_w, UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "reseau_signe", "Puissance réseau signée (+ prélèvement / − réinjection)", "mdi:transmission-tower", "energy", lambda d: d["snapshot"].import_w - d["snapshot"].export_w, UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "balance_reseau", "Flux réseau interne (export positif)", "mdi:transmission-tower", "diagnostic", lambda d: d["snapshot"].grid_net_w, UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatValueSensor(c, "metronome_statut", "Statut métronome réseau", "mdi:metronome", "metronome", lambda d: d["metronome"].get("status")),
        FoxCatValueSensor(c, "metronome_source", "Source métronome réseau", "mdi:source-branch-sync", "metronome", lambda d: d["metronome"].get("source")),
        FoxCatValueSensor(c, "metronome_capteur_actif", "Capteur actif du métronome", "mdi:access-point-network", "metronome", lambda d: d["metronome"].get("primary_entity") if d["metronome"].get("source") == "PRINCIPAL" else d["metronome"].get("fallback_entity")),
        FoxCatValueSensor(c, "metronome_dernier_battement", "Dernier battement métronome", "mdi:clock-check-outline", "metronome", lambda d: _iso(d["metronome"].get("last_pulse_at"))),
        FoxCatNumericSensor(c, "metronome_compteur", "Compteur de battements métronome", "mdi:counter", "metronome", lambda d: d["metronome"].get("pulse_count")),
        FoxCatValueSensor(c, "metronome_date_compteur", "Journée compteur métronome", "mdi:calendar-today", "metronome", lambda d: d["metronome"].get("counter_date", "—")),
        FoxCatValueSensor(c, "metronome_dernier_reset", "Dernier reset journalier", "mdi:backup-restore", "metronome", lambda d: _iso(d["metronome"].get("last_daily_reset_at"))),
        FoxCatNumericSensor(c, "metronome_battements_hier", "Battements métronome journée précédente", "mdi:counter", "metronome", lambda d: d["metronome"].get("previous_day_pulse_count", 0)),
        FoxCatNumericSensor(c, "metronome_trames_hier", "Trames réseau journée précédente", "mdi:counter", "metronome", lambda d: d["metronome"].get("previous_day_frame_count", 0)),
        FoxCatNumericSensor(c, "metronome_messages_hier", "Messages Energy Bus journée précédente", "mdi:counter", "metronome", lambda d: d["metronome"].get("previous_day_message_count", 0)),
        FoxCatNumericSensor(c, "metronome_periode", "Fenêtre Watchdog réseau", "mdi:timer-sync-outline", "metronome", lambda d: d["metronome"].get("period_s"), "s"),
        FoxCatValueSensor(c, "metronome_raison", "Diagnostic métronome réseau", "mdi:information-outline", "metronome", lambda d: d["metronome"].get("last_reason")),
        FoxCatNumericSensor(c, "temperature_boiler", "Température chauffe-eau", "mdi:thermometer-water", "boiler", lambda d: d["snapshot"].boiler_temp_c, UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE),
        FoxCatNumericSensor(c, "temperature_resistance_boiler", "Température résistance de sécurité", "mdi:thermometer-alert", "boiler", lambda d: d["snapshot"].raw.get("boiler_resistance_temp_c"), UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE),
        FoxCatValueSensor(c, "source_securite_thermique_boiler", "Source sécurité thermique", "mdi:shield-thermometer-outline", "boiler", lambda d: d["snapshot"].raw.get("boiler_safety_source", "REFERENCE")),
        FoxCatNumericSensor(c, "puissance_boiler", "Puissance chauffe-eau", "mdi:water-boiler", "boiler", lambda d: d["snapshot"].boiler_power_w, UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "boiler_volume", "Boiler • Volume", "mdi:water-boiler", "boiler", lambda d: d.get("boiler_thermal", {}).get("volume_l"), "L", suggested_object_id="foxcat_boiler_volume"),
        FoxCatNumericSensor(c, "boiler_puissance_resistance", "Boiler • Puissance nominale résistance", "mdi:flash", "boiler", lambda d: d.get("boiler_thermal", {}).get("element_power_w"), UnitOfPower.WATT, SensorDeviceClass.POWER, suggested_object_id="foxcat_boiler_puissance_resistance"),
        FoxCatNumericSensor(c, "boiler_temperature_eau_froide", "Boiler • Température eau froide réseau", "mdi:coolant-temperature", "boiler", lambda d: d.get("boiler_thermal", {}).get("cold_water_temp_c"), UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, suggested_object_id="foxcat_boiler_temperature_eau_froide"),
        FoxCatNumericSensor(c, "boiler_energie_thermique_manquante", "Boiler • Énergie thermique manquante", "mdi:water-thermometer-outline", "boiler", lambda d: d.get("boiler_thermal", {}).get("energy_missing_kwh"), UnitOfEnergy.KILO_WATT_HOUR, suggested_object_id="foxcat_boiler_energie_thermique_manquante"),
        FoxCatNumericSensor(c, "boiler_duree_chauffe_estimee", "Boiler • Durée de chauffe estimée", "mdi:timer-heat-outline", "boiler", lambda d: d.get("boiler_thermal", {}).get("heating_duration_h"), "h", suggested_object_id="foxcat_boiler_duree_chauffe_estimee"),
        FoxCatNumericSensor(c, "boiler_capacite_thermique_confort", "Boiler • Capacité thermique confort", "mdi:water-boiler-auto", "boiler", lambda d: d.get("boiler_thermal", {}).get("thermal_capacity_comfort_kwh"), UnitOfEnergy.KILO_WATT_HOUR, suggested_object_id="foxcat_boiler_capacite_thermique_confort"),
        FoxCatNumericSensor(c, "puissance_onduleur_snapshot", "Puissance onduleur au dernier snapshot", "mdi:solar-power", "pri", lambda d: d["snapshot"].inverter_power_w, UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "pri_niveau_actuel", "Niveau de puissance PRI actuel", "mdi:solar-power-variant", "pri", lambda d: d["pri"]["current_level"], PERCENTAGE),
        FoxCatNumericSensor(c, "pri_niveau_cible", "Niveau de puissance PRI cible", "mdi:target", "pri", lambda d: d["pri"]["target_level"], PERCENTAGE),
        FoxCatValueSensor(c, "pri_code_rrcr", "Code RRCR", "mdi:code-binary", "pri", lambda d: d["pri"]["code"]),
        FoxCatValueSensor(c, "pri_direction", "Direction PRI", "mdi:arrow-up-down", "pri", lambda d: d["pri"]["direction"]),
        FoxCatValueSensor(c, "pri_ack_rrcr", "ACK RRCR", "mdi:electric-switch", "pri", lambda d: d["pri"]["ack_rrcr"]),
        FoxCatValueSensor(c, "pri_ack_onduleur", "ACK onduleur", "mdi:solar-power", "pri", lambda d: d["pri"]["ack_inverter"]),
        FoxCatValueSensor(c, "pri_ack_reseau", "ACK réseau", "mdi:transmission-tower", "pri", lambda d: d["pri"]["ack_grid"]),
        FoxCatValueSensor(c, "pri_ack_logo", "ACK LOGO (retour relais)", "mdi:check-network-outline", "pri", lambda d: d["pri"].get("ack_logo", "IDLE")),
        FoxCatValueSensor(c, "onduleur_disponibilite_commande", "Onduleur • Disponibilité commande", "mdi:lan-check", "pri", lambda d: d["pri"].get("command_availability", "NON_CONFIGURE"), attributes=lambda d: {"code_commande": d["pri"].get("code"), "code_retour": d["pri"].get("feedback_code"), "logo_en_ligne": d["pri"].get("logo_online")}),
        FoxCatValueSensor(c, "pri_derniere_raison", "Dernière décision PRI", "mdi:information-outline", "pri", lambda d: d["pri"]["last_reason"]),
        FoxCatNumericSensor(c, "pri_score_actuel", "Score PRI actuel", "mdi:scale-balance", "pri", lambda d: d["pri"]["score_current"]),
        FoxCatNumericSensor(c, "pri_score_cible", "Score PRI cible", "mdi:scale-balance", "pri", lambda d: d["pri"]["score_target"]),
        FoxCatNumericSensor(c, "pri_cible_maison", "Repère PRI selon consommation (diagnostic)", "mdi:home-percent-outline", "pri", lambda d: d["pri"]["house_target_level"], PERCENTAGE),
        FoxCatNumericSensor(c, "pri_charge_reseau_estimee", "Charge maison estimée par bilan réseau", "mdi:home-lightning-bolt-outline", "pri", lambda d: d["pri"].get("estimated_house_w"), UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "pri_puissance_pv_cible", "Puissance PV cible PRI", "mdi:solar-power", "pri", lambda d: d["pri"].get("target_pv_w"), UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "pri_import_prevu", "Import réseau prévu au palier cible", "mdi:transmission-tower-import", "pri", lambda d: d["pri"].get("predicted_import_w"), UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "pri_export_prevu", "Réinjection prévue au palier cible", "mdi:transmission-tower-export", "pri", lambda d: d["pri"].get("predicted_export_w"), UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatNumericSensor(c, "confiance_solaire", "Confiance solaire", "mdi:weather-sunny-alert", "ai", lambda d: d["solar"].confidence, PERCENTAGE),
        FoxCatValueSensor(c, "potentiel_solaire", "Potentiel solaire", "mdi:white-balance-sunny", "ai", lambda d: d["solar"].potential),
        FoxCatValueSensor(c, "tendance_solaire", "Tendance solaire", "mdi:trending-up", "ai", lambda d: d["solar"].trend),
        FoxCatValueSensor(c, "prevision_solaire_debut", "Début fenêtre solaire", "mdi:clock-start", "ai", lambda d: d["solar"].start),
        FoxCatValueSensor(c, "prevision_solaire_fin", "Fin fenêtre solaire", "mdi:clock-end", "ai", lambda d: d["solar"].end),
        FoxCatValueSensor(c, "prevision_solaire_raison", "Raison prévision solaire", "mdi:text-box-outline", "ai", lambda d: d["solar"].reason),
        FoxCatValueSensor(c, "prevision_solaire_brute", "Prévision solaire brute", "mdi:code-json", "ai", lambda d: json.dumps(d["solar"].raw, ensure_ascii=False, default=str), enabled_default=bool(c.settings.get("developer_mode", False))),
        FoxCatValueSensor(c, "meteo_conseil_jour", "Météo • Conseil du jour (non appliqué)", "mdi:weather-partly-cloudy", "ai", lambda d: d["weather"]["advice"].summary(), attributes=_weather_day_attributes),
        FoxCatValueSensor(c, "meteo_conseil_boiler", "Météo • Conseil boiler", "mdi:water-boiler", "ai", lambda d: d["weather"]["advice"].boiler_code, attributes=_weather_boiler_attributes),
        FoxCatValueSensor(c, "meteo_conseil_machines", "Météo • Conseil machines", "mdi:washing-machine", "ai", lambda d: d["weather"]["advice"].machines_code, attributes=_weather_machines_attributes),
        FoxCatValueSensor(c, "meteo_conseil_chauffage", "Météo • Conseil chauffage", "mdi:radiator", "ai", lambda d: d["weather"]["advice"].heating_code, attributes=_weather_heating_attributes),
        FoxCatValueSensor(c, "meteo_fiabilite", "Météo • Fiabilité du conseil (30 jours)", "mdi:target", "ai", lambda d: _weather_reliability_state(d), attributes=_weather_reliability_attributes),
        FoxCatValueSensor(c, "bilan_soir_dernier", "Bilan du soir • Dernier envoi", "mdi:bell-check-outline", "ai", lambda d: _daily_report_state(d), attributes=lambda d: _daily_report_attributes(d)),
        FoxCatNumericSensor(c, "prix_actuel", "Prix dynamique actuel", "mdi:cash", "pricing", lambda d: d["prices"].get("current"), "€/kWh"),
        FoxCatNumericSensor(c, "prix_suivant", "Prix dynamique heure suivante", "mdi:cash-clock", "pricing", lambda d: d["prices"].get("next"), "€/kWh"),
        FoxCatNumericSensor(c, "prix_injection", "Prix dynamique de réinjection brut", "mdi:cash-plus", "pricing", lambda d: d["prices"].get("injection"), "€/kWh"),
        FoxCatNumericSensor(c, "prix_heures_pleines", "Prix heures pleines (HP)", "mdi:cash-clock", "pricing", lambda d: d["prices"].get("hp_price"), "€/kWh"),
        FoxCatNumericSensor(c, "prix_heures_creuses", "Prix heures creuses (HC)", "mdi:cash-clock-outline", "pricing", lambda d: d["prices"].get("hc_price"), "€/kWh"),
        FoxCatNumericSensor(c, "prix_reinjection_fixe", "Prix fixe de réinjection", "mdi:transmission-tower-export", "pricing", lambda d: d["prices"].get("fixed_injection_price"), "€/kWh"),
        FoxCatValueSensor(c, "source_prix_hp", "Source prix heures pleines", "mdi:database-arrow-right-outline", "pricing", lambda d: d["prices"].get("hp_price_source")),
        FoxCatValueSensor(c, "source_prix_hc", "Source prix heures creuses", "mdi:database-arrow-right-outline", "pricing", lambda d: d["prices"].get("hc_price_source")),
        FoxCatValueSensor(c, "source_prix_reinjection_fixe", "Source prix fixe de réinjection", "mdi:database-arrow-right-outline", "pricing", lambda d: d["prices"].get("fixed_injection_price_source")),
        FoxCatNumericSensor(c, "surplus_disponible_boiler_cycle_protege", "Surplus disponible pour le chauffe-eau pendant cycle protégé", "mdi:solar-power-variant-outline", "machines", lambda d: d["machine_guard"].get("boiler_surplus_available_w"), UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatValueSensor(c, "regime_tarifaire_actif", "Régime tarifaire actif", "mdi:cash-sync", "pricing", lambda d: d["prices"].get("regime")),
        FoxCatValueSensor(c, "periode_distribution_belgique", "Période de distribution Belgique", "mdi:clock-outline", "pricing", lambda d: d["prices"].get("distribution_period")),
        FoxCatValueSensor(c, "periode_tarifaire", "Période tarifaire", "mdi:clock-time-eight-outline", "pricing", lambda d: d["prices"].get("period")),
        FoxCatValueSensor(c, "sante_foxcat", "Santé FoxCat (alertes de panne)", "mdi:heart-pulse", "ems", lambda d: d["health"]["status"], attributes=lambda d: {"nombre_alertes": d["health"]["count"], "critiques": d["health"]["critical"], "majeures": d["health"]["major"], "alertes": d["health"]["alerts"]}),
        FoxCatValueSensor(c, "journal_erreurs_foxcat", "Journal des erreurs FoxCat (global)", "mdi:text-box-search-outline", "ems", lambda d: _journal_state(d["error_journal"]["global"]), attributes=lambda d: _journal_attributes(d["error_journal"]["global"])),
        *[
            FoxCatValueSensor(c, f"journal_erreurs_{engine}", f"Journal des erreurs {label}", "mdi:text-box-search-outline", device, (lambda d, e=engine: _journal_state(d["error_journal"]["engines"][e])), attributes=(lambda d, e=engine: _journal_attributes(d["error_journal"]["engines"][e])))
            for engine, label, device in _JOURNAL_ENGINE_SENSORS
        ],
        FoxCatValueSensor(c, "flux_prix", "Flux de prix (en ligne / tampon local)", "mdi:cloud-check-outline", "pricing", lambda d: d["prices"].get("price_feed", {}).get("state"), attributes=lambda d: {k: v for k, v in d["prices"].get("price_feed", {}).items() if k != "state"}),
        FoxCatValueSensor(c, "statut_prix", "Statut du prix", "mdi:chart-line", "pricing", lambda d: d["prices"].get("status")),
        FoxCatValueSensor(c, "modele_cout", "Modèle de coût", "mdi:calculator-variant-outline", "pricing", lambda d: d["prices"].get("cost_model")),
        FoxCatValueSensor(c, "prix_negatif_actif", "Prix dynamique négatif actif", "mdi:cash-minus", "pricing", lambda d: "OUI" if d["prices"].get("negative_purchase") else "NON"),
        FoxCatNumericSensor(c, "prix_achat_actif", "Prix d'achat actif", "mdi:transmission-tower-import", "pricing", lambda d: d["prices"].get("active_buy"), "€/kWh"),
        FoxCatNumericSensor(c, "prix_achat_suivant", "Prix d'achat suivant", "mdi:clock-fast", "pricing", lambda d: d["prices"].get("next_buy"), "€/kWh"),
        FoxCatNumericSensor(c, "position_courbe_dynamique", "Position sur la courbe dynamique", "mdi:chart-bell-curve-cumulative", "pricing", lambda d: d.get("economic", {}).get("decision", {}).get("dynamic_curve_position_pct"), PERCENTAGE),
        FoxCatNumericSensor(c, "rang_courbe_dynamique", "Rang prix dynamique", "mdi:sort-numeric-ascending", "pricing", lambda d: d.get("economic", {}).get("decision", {}).get("dynamic_curve_rank")),
        FoxCatValueSensor(c, "tendance_courbe_dynamique", "Tendance courbe dynamique", "mdi:trending-up", "pricing", lambda d: d.get("economic", {}).get("decision", {}).get("dynamic_curve_trend") or "—"),
        FoxCatValueSensor(c, "libelle_prix_actif", "Libellé prix actif", "mdi:label-outline", "pricing", lambda d: d["prices"].get("active_buy_label", "—")),
        FoxCatValueSensor(c, "libelle_prix_suivant", "Libellé prix suivant", "mdi:label-multiple-outline", "pricing", lambda d: d["prices"].get("next_buy_label", "—")),
        FoxCatNumericSensor(c, "valeur_reinjection", "Valeur économique de la réinjection", "mdi:transmission-tower-export", "pricing", lambda d: d["prices"].get("export_value"), "€/kWh"),
        FoxCatValueSensor(c, "convention_prix_reinjection", "Convention prix de réinjection", "mdi:plus-minus-variant", "pricing", lambda d: d["prices"].get("export_sign_convention", "—")),
        FoxCatNumericSensor(c, "cout_prelevement_instantane", "Coût instantané du prélèvement", "mdi:cash-minus", "pricing", lambda d: d["prices"].get("import_cost_rate_eur_h"), "€/h"),
        FoxCatNumericSensor(c, "valeur_reinjection_instantanee", "Valeur instantanée de la réinjection", "mdi:cash-plus", "pricing", lambda d: d["prices"].get("export_value_rate_eur_h"), "€/h"),
        FoxCatNumericSensor(c, "solde_reseau_instantane", "Solde financier instantané réseau", "mdi:scale-balance", "pricing", lambda d: d["prices"].get("net_cost_rate_eur_h"), "€/h"),
        FoxCatEconomicDecisionSensor(c),
        FoxCatValueSensor(c, "etat_financier_ems", "État financier EMS", "mdi:finance", "pricing", lambda d: d.get("status_summary", {}).get("financial_status", "Indéterminé")),
        FoxCatValueSensor(c, "detail_financier_ems", "Détail financier EMS", "mdi:text-box-search-outline", "pricing", lambda d: d.get("status_summary", {}).get("financial_detail", "Indisponible")),
        FoxCatNumericSensor(c, "economique_meilleur_prix_futur", "Meilleur prix d'achat futur", "mdi:cash-clock", "pricing", lambda d: d.get("economic", {}).get("decision", {}).get("best_future_buy_eur_kwh"), "€/kWh"),
        FoxCatNumericSensor(c, "economique_economie_potentielle", "Économie potentielle en reportant", "mdi:piggy-bank-outline", "pricing", lambda d: d.get("economic", {}).get("decision", {}).get("saving_vs_now_eur_kwh"), "€/kWh"),
        FoxCatValueSensor(c, "economique_meilleur_creneau", "Meilleur créneau économique", "mdi:calendar-clock", "pricing", lambda d: d.get("economic", {}).get("decision", {}).get("best_future_at") or "Maintenant"),
        FoxCatDayAheadSensor(c),
        FoxCatPriceAnalyzerSensor(c),
        FoxCatPlannerSensor(c),
        FoxCatDynamicPlannerSensor(c),
        FoxCatBihorairePlannerSensor(c),
        FoxCatValueSensor(c,"price_analyzer_etat","Price Analyzer • État","mdi:chart-bell-curve","pricing",lambda d:d.get("economic",{}).get("price_analyzer",{}).get("state","INACTIF")),
        FoxCatNumericSensor(c,"price_analyzer_min_j","Price Analyzer • Minimum J","mdi:arrow-collapse-down","pricing",lambda d:(d.get("economic",{}).get("price_analyzer",{}).get("today") or {}).get("minimum"),"€/kWh"),
        FoxCatNumericSensor(c,"price_analyzer_min_j1","Price Analyzer • Minimum J+1","mdi:calendar-arrow-right","pricing",lambda d:(d.get("economic",{}).get("price_analyzer",{}).get("tomorrow") or {}).get("minimum"),"€/kWh"),
        FoxCatNumericSensor(c,"price_analyzer_temps_restant","Price Analyzer • Temps restant","mdi:timer-outline","pricing",lambda d:d.get("economic",{}).get("price_analyzer",{}).get("current_window_remaining_h"),"h"),
        FoxCatValueSensor(c,"version_moteur","Version moteur FoxCat Energy","mdi:tag","diagnostic",lambda d:d.get("versions",{}).get("engine",VERSION)),
        FoxCatValueSensor(c,"version_dashboard_active","Version Dashboard active","mdi:view-dashboard-outline","diagnostic",lambda d:d.get("versions",{}).get("dashboard","Non installé")),
        FoxCatValueSensor(c, "day_ahead_prochain_creux", "Day-Ahead • Prochain creux", "mdi:chart-timeline-variant-shimmer", "pricing", lambda d: (d.get("economic", {}).get("day_ahead", {}).get("next_valley") or {}).get("start") or "Indisponible"),
        FoxCatValueSensor(c, "day_ahead_prochain_pic", "Day-Ahead • Prochain pic", "mdi:chart-line-variant", "pricing", lambda d: (d.get("economic", {}).get("day_ahead", {}).get("next_peak") or {}).get("start") or "Indisponible"),
        FoxCatNumericSensor(c, "day_ahead_horizon", "Day-Ahead • Horizon analysé", "mdi:timeline-clock-outline", "pricing", lambda d: d.get("economic", {}).get("day_ahead", {}).get("horizon_hours"), "h"),
        FoxCatNumericSensor(c, "bilan_conso_jour", "🏠 Maison • Consommation aujourd’hui", "mdi:home-lightning-bolt", "accounting", lambda d: d["accounting"]["today"]["house_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_pv_jour", "☀️ PV • Production aujourd’hui", "mdi:solar-power", "accounting", lambda d: d["accounting"]["today"]["pv_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_autoconso_jour", "☀️ PV • Énergie autoconsommée aujourd’hui", "mdi:home-import-outline", "accounting", lambda d: d["accounting"]["today"]["self_consumed_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_import_jour", "🏠 Maison • Prélèvement réseau aujourd’hui", "mdi:transmission-tower-import", "accounting", lambda d: d["accounting"]["today"]["import_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_export_jour", "☀️ PV • Réinjection aujourd’hui", "mdi:transmission-tower-export", "accounting", lambda d: d["accounting"]["today"]["export_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_autoconsommation_jour", "☀️ PV • Taux d’autoconsommation aujourd’hui", "mdi:percent-circle-outline", "accounting", lambda d: d["accounting"]["today"]["autoconsumption_pct"], PERCENTAGE),
        FoxCatNumericSensor(c, "bilan_autonomie_jour", "🏠 Maison • Taux d’autonomie aujourd’hui", "mdi:home-percent-outline", "accounting", lambda d: d["accounting"]["today"]["autonomy_pct"], PERCENTAGE),
        FoxCatNumericSensor(c, "bilan_cout_reseau_jour", "🏠 Maison • Coût réseau aujourd’hui", "mdi:cash-minus", "accounting", lambda d: d["accounting"]["today"]["import_cost_eur"], "€"),
        FoxCatNumericSensor(c, "bilan_valeur_injection_jour", "☀️ PV • Solde réinjection aujourd’hui", "mdi:cash-plus", "accounting", lambda d: d["accounting"]["today"]["export_value_eur"], "€"),
        FoxCatNumericSensor(c, "bilan_revenu_injection_jour", "☀️ PV • Revenu réinjection aujourd’hui", "mdi:cash-plus", "accounting", lambda d: d["accounting"]["today"]["export_revenue_eur"], "€"),
        FoxCatNumericSensor(c, "bilan_cout_injection_jour", "☀️ PV • Coût réinjection aujourd’hui", "mdi:cash-minus", "accounting", lambda d: d["accounting"]["today"]["export_cost_eur"], "€"),
        FoxCatNumericSensor(c, "bilan_cout_net_jour", "🏠 Maison • Coût net aujourd’hui", "mdi:cash-sync", "accounting", lambda d: d["accounting"]["today"]["net_grid_cost_eur"], "€"),
        FoxCatNumericSensor(c, "bilan_gain_solaire_jour", "☀️ PV • Gain solaire estimé aujourd’hui", "mdi:solar-power-variant", "accounting", lambda d: d["accounting"]["today"]["solar_gain_eur"], "€"),
        FoxCatSavingsSensor(c, "economiser_foxcat_jour", "💰 Économiser avec FoxCat Energy • Aujourd’hui", "today"),
        FoxCatSavingsSensor(c, "economiser_foxcat_mois", "💰 Économiser avec FoxCat Energy • Ce mois", "month"),
        FoxCatSavingsSensor(c, "economiser_foxcat_annee", "💰 Économiser avec FoxCat Energy • Cette année", "year"),
        FoxCatNoFoxCatTwinSensor(c, "economie_reelle_foxcat_jour", "🧮 Économie réelle FoxCat (comparée à « sans FoxCat ») • Aujourd’hui", "today"),
        FoxCatNoFoxCatTwinSensor(c, "economie_reelle_foxcat_mois", "🧮 Économie réelle FoxCat (comparée à « sans FoxCat ») • Ce mois", "month"),
        FoxCatNoFoxCatTwinSensor(c, "economie_reelle_foxcat_annee", "🧮 Économie réelle FoxCat (comparée à « sans FoxCat ») • Cette année", "year"),
        FoxCatTariffComparisonSensor(c, "comparateur_tarifs_jour", "⚖️ Comparateur de tarifs • Aujourd’hui", "today"),
        FoxCatTariffComparisonSensor(c, "comparateur_tarifs_mois", "⚖️ Comparateur de tarifs • Ce mois", "month"),
        FoxCatGridCostsSensor(c, "couts_reseau_mois", "🔌 Coûts réseau • Ce mois"),
        # Accounting V2 — ventilation tarifaire sans netting énergétique.
        FoxCatNumericSensor(c, "bilan_dynamic_import_jour", "Dynamic • Prélèvement réseau aujourd’hui", "mdi:transmission-tower-import", "accounting", lambda d: d["accounting"]["today"]["tariff"]["dynamic"]["import_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_dynamic_export_jour", "Dynamic • Réinjection aujourd’hui", "mdi:transmission-tower-export", "accounting", lambda d: d["accounting"]["today"]["tariff"]["dynamic"]["export_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_dynamic_cout_achat_jour", "Dynamic • Coût achat aujourd’hui", "mdi:cash-minus", "pricing", lambda d: d["accounting"]["today"]["tariff"]["dynamic"]["import_cost_eur"], "€"),
        FoxCatNumericSensor(c, "bilan_dynamic_revenu_injection_jour", "Dynamic • Revenu réinjection aujourd’hui", "mdi:cash-plus", "pricing", lambda d: d["accounting"]["today"]["tariff"]["dynamic"]["export_revenue_eur"], "€"),
        FoxCatNumericSensor(c, "bilan_dynamic_cout_injection_jour", "Dynamic • Coût réinjection aujourd’hui", "mdi:cash-minus", "pricing", lambda d: d["accounting"]["today"]["tariff"]["dynamic"]["export_cost_eur"], "€"),
        FoxCatNumericSensor(c, "bilan_dynamic_cout_net_jour", "Dynamic • Coût net aujourd’hui", "mdi:cash-sync", "pricing", lambda d: d["accounting"]["today"]["tariff"]["dynamic"]["net_cost_eur"], "€"),
        FoxCatNumericSensor(c, "bilan_hp_import_jour", "HP • Prélèvement réseau aujourd’hui", "mdi:weather-sunny", "accounting", lambda d: d["accounting"]["today"]["tariff"]["hphc"]["HP"]["import_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_hp_export_jour", "HP • Réinjection aujourd’hui", "mdi:transmission-tower-export", "accounting", lambda d: d["accounting"]["today"]["tariff"]["hphc"]["HP"]["export_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_hc_import_jour", "HC • Prélèvement réseau aujourd’hui", "mdi:weather-night", "accounting", lambda d: d["accounting"]["today"]["tariff"]["hphc"]["HC"]["import_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_hc_export_jour", "HC • Réinjection aujourd’hui", "mdi:transmission-tower-export", "accounting", lambda d: d["accounting"]["today"]["tariff"]["hphc"]["HC"]["export_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_conso_mois", "🏠 Maison • Consommation ce mois", "mdi:calendar-month", "accounting", lambda d: d["accounting"]["month"]["house_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_pv_mois", "☀️ PV • Production ce mois", "mdi:calendar-month-outline", "accounting", lambda d: d["accounting"]["month"]["pv_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_cout_net_mois", "🏠 Maison • Coût net ce mois", "mdi:cash-multiple", "accounting", lambda d: d["accounting"]["month"]["net_grid_cost_eur"], "€"),
        FoxCatNumericSensor(c, "bilan_conso_annee", "🏠 Maison • Consommation cette année", "mdi:calendar", "accounting", lambda d: d["accounting"]["year"]["house_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_pv_annee", "☀️ PV • Production cette année", "mdi:calendar-sun", "accounting", lambda d: d["accounting"]["year"]["pv_kwh"], UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        FoxCatNumericSensor(c, "bilan_cout_net_annee", "🏠 Maison • Coût net cette année", "mdi:cash-check", "accounting", lambda d: d["accounting"]["year"]["net_grid_cost_eur"], "€"),
        FoxCatValueSensor(c, "derniere_trame", "Dernière trame énergétique", "mdi:clock-check-outline", "ems", lambda d: _iso(d["core"].get("last_frame"))),
        FoxCatValueSensor(c, "derniere_action", "Dernière action EMS", "mdi:clock-outline", "ems", lambda d: _iso(d["core"].get("last_action"))),
    ]
    bus_view = lambda d: d.get("energy_bus", {})
    entities.extend([
        FoxCatValueSensor(c, "energy_bus_etat", "État Energy Bus", "mdi:transit-connection-variant", "energy_bus", lambda d: "ACTIF" if d.get("energy_bus") is not None else "INDISPONIBLE"),
        FoxCatNumericSensor(c, "energy_bus_frame_id", "Numéro de trame Energy Bus", "mdi:counter", "energy_bus", lambda d: bus_view(d).get("last_grid_frame_id", 0)),
        FoxCatValueSensor(c, "energy_bus_derniere_trame", "Dernière trame Energy Bus", "mdi:clock-check-outline", "energy_bus", lambda d: _iso(bus_view(d).get("last_grid_frame_at"))),
        FoxCatValueSensor(c, "energy_bus_intention_source", "Source dernière intention Energy Bus", "mdi:source-branch", "energy_bus", lambda d: (bus_view(d).get("ems_intent") or {}).get("source", "AUCUNE")),
        FoxCatValueSensor(c, "energy_bus_intention_action", "Action dernière intention Energy Bus", "mdi:message-flash-outline", "energy_bus", lambda d: (bus_view(d).get("ems_intent") or {}).get("action", "AUCUNE")),
        FoxCatNumericSensor(c, "energy_bus_intention_delta", "Delta dernière intention Energy Bus", "mdi:delta", "energy_bus", lambda d: (bus_view(d).get("ems_intent") or {}).get("delta_w", 0.0), UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatValueSensor(c, "energy_bus_message_id", "Energy Bus • Numéro du dernier message", "mdi:identifier", "energy_bus", lambda d: (bus_view(d).get("ems_intent") or {}).get("message_id", "AUCUN")),
        FoxCatValueSensor(c, "energy_bus_ack", "Energy Bus • ACK inter-corps", "mdi:message-check-outline", "energy_bus", lambda d: (bus_view(d).get("ems_intent") or {}).get("status", "AUCUN")),
        FoxCatValueSensor(c, "energy_bus_ack_raison", "Energy Bus • Raison ACK", "mdi:message-text-outline", "energy_bus", lambda d: (bus_view(d).get("ems_intent") or {}).get("ack_reason", "Aucune")),
        FoxCatValueSensor(c, "energy_bus_ack_par", "Energy Bus • ACK par", "mdi:source-branch-check", "energy_bus", lambda d: (bus_view(d).get("ems_intent") or {}).get("ack_by", "AUCUN")),
        FoxCatValueSensor(c, "energy_bus_dernier_evenement", "Energy Bus • Dernier échange", "mdi:transit-connection-horizontal", "energy_bus", lambda d: bus_view(d).get("last_transport_event", "Aucun")),
        FoxCatNumericSensor(c, "energy_bus_messages_jour", "Energy Bus • Messages aujourd’hui", "mdi:counter", "energy_bus", lambda d: bus_view(d).get("message_count", 0)),
        FoxCatNumericSensor(c, "energy_bus_messages_hier", "Energy Bus • Messages journée précédente", "mdi:counter", "energy_bus", lambda d: bus_view(d).get("previous_day_message_count", 0)),
        FoxCatValueSensor(c, "energy_bus_dernier_reset", "Energy Bus • Dernier reset journalier", "mdi:backup-restore", "energy_bus", lambda d: _iso(bus_view(d).get("last_daily_reset_at"))),
        FoxCatNumericSensor(c, "energy_bus_messages_attente", "Energy Bus • Messages en attente ACK", "mdi:message-badge-outline", "energy_bus", lambda d: bus_view(d).get("pending_count", 0)),
        FoxCatValueSensor(c, "energy_bus_derniere_source", "Energy Bus • Source dernier message", "mdi:source-branch", "energy_bus", lambda d: (bus_view(d).get("last_message") or {}).get("source", "AUCUNE")),
        FoxCatValueSensor(c, "energy_bus_derniere_cible", "Energy Bus • Cible dernier message", "mdi:target", "energy_bus", lambda d: (bus_view(d).get("last_message") or {}).get("target", "AUCUNE")),
        FoxCatValueSensor(c, "energy_bus_derniere_action", "Energy Bus • Action dernier message", "mdi:message-flash-outline", "energy_bus", lambda d: (bus_view(d).get("last_message") or {}).get("action", "AUCUNE")),
        FoxCatValueSensor(c, "energy_bus_trame_ems_statut", "Energy Bus • Trame • EMS Core", "mdi:state-machine", "energy_bus", lambda d: (bus_view(d).get("frame") or {}).get("ems_status", "AUCUNE")),
        FoxCatValueSensor(c, "energy_bus_trame_onduleur_statut", "Energy Bus • Trame • Onduleur Core", "mdi:solar-power-variant", "energy_bus", lambda d: (bus_view(d).get("frame") or {}).get("inverter_status", "AUCUNE")),
        FoxCatNumericSensor(c, "ems_trames_traitees", "EMS Core • Trames traitées", "mdi:counter", "ems", lambda d: d.get("core", {}).get("processed_frame_count", 0)),
        FoxCatNumericSensor(c, "onduleur_trames_traitees", "Onduleur Core • Trames traitées", "mdi:counter", "pri", lambda d: d.get("pri", {}).get("processed_frame_count", 0)),
        FoxCatValueSensor(c, "onduleur_actionneur_statut", "Onduleur • Actionneur RRCR", "mdi:electric-switch", "pri", lambda d: d.get("pri", {}).get("actuator_status", "IDLE")),
        FoxCatValueSensor(c, "onduleur_actionneur_cible", "Onduleur • Cible actionneur RRCR", "mdi:gauge", "pri", lambda d: d.get("pri", {}).get("actuator_target_level") if d.get("pri", {}).get("actuator_target_level") is not None else "AUCUNE"),
        FoxCatRegistrySensor(c),
        FoxCatValueSensor(c, "politique_reseau_active", "Politique réseau active", "mdi:transmission-tower", "pricing", lambda d: d["settings"].get("network_policy", "Compensation")),
        FoxCatValueSensor(c, "ems_onduleur_etat", "EMS Onduleur • État", "mdi:solar-power-variant", "pri", lambda d: d["energy_bus"]["inverter"].get("status", "—")),
        FoxCatNumericSensor(c, "ems_onduleur_plafond_pv", "EMS Onduleur • Plafond PV", "mdi:solar-power", "pri", lambda d: d["energy_bus"]["inverter"].get("pv_limit_w", 0.0), "W"),
        FoxCatNumericSensor(c, "ems_onduleur_utilisation_plafond", "EMS Onduleur • Utilisation plafond", "mdi:gauge", "pri", lambda d: d["energy_bus"]["inverter"].get("pv_ratio_pct", 0.0), PERCENTAGE),
        FoxCatValueSensor(c, "ems_onduleur_potentiel", "EMS Onduleur • Potentiel solaire", "mdi:weather-sunny-alert", "pri", lambda d: "PLUS POSSIBLE" if d["energy_bus"]["inverter"].get("more_solar_possible") else ("MAX SOLAIRE ATTEINT" if d["energy_bus"]["inverter"].get("max_solar_reached") else "STABLE")),
        FoxCatValueSensor(c, "virtual_assets_status", "Simulation batterie et véhicule électrique • État", "mdi:battery-sync", "battery_ev", lambda d: "CONFIGURÉ • LECTURE SEULE" if c.config.get(CONF_VIRTUAL_ASSETS_ENABLED) is True else "DÉSACTIVÉ"),
        FoxCatValueSensor(c, "virtual_assets_mode", "Simulation batterie et véhicule électrique • Mode", "mdi:eye-outline", "battery_ev", lambda d: "SHADOW" if c.config.get(CONF_VIRTUAL_ASSETS_SHADOW, True) is not False else "CONTREFACTUEL"),
        FoxCatNumericSensor(c, "virtual_battery_capacity", "Batterie virtuelle • Capacité", "mdi:battery", "battery_ev", lambda d: c.config.get(CONF_BATTERY_CAPACITY, 10.0), UnitOfEnergy.KILO_WATT_HOUR),
        FoxCatNumericSensor(c, "virtual_battery_charge_power", "Batterie virtuelle • Puissance maximale de charge", "mdi:battery-arrow-up", "battery_ev", lambda d: c.config.get(CONF_BATTERY_MAX_CHARGE, 5.0), "kW"),
        FoxCatNumericSensor(c, "virtual_battery_discharge_power", "Batterie virtuelle • Puissance maximale de décharge", "mdi:battery-arrow-down", "battery_ev", lambda d: c.config.get(CONF_BATTERY_MAX_DISCHARGE, 5.0), "kW"),
        FoxCatNumericSensor(c, "virtual_battery_charge_efficiency", "Batterie virtuelle • Rendement de charge", "mdi:battery-arrow-up-outline", "battery_ev", lambda d: c.config.get(CONF_BATTERY_CHARGE_EFFICIENCY, 95.0), PERCENTAGE),
        FoxCatNumericSensor(c, "virtual_battery_discharge_efficiency", "Batterie virtuelle • Rendement de décharge", "mdi:battery-arrow-down-outline", "battery_ev", lambda d: c.config.get(CONF_BATTERY_DISCHARGE_EFFICIENCY, 95.0), PERCENTAGE),
        FoxCatNumericSensor(c, "virtual_battery_reserve", "Batterie virtuelle • Réserve", "mdi:battery-lock", "battery_ev", lambda d: c.config.get(CONF_BATTERY_RESERVE, 20.0), PERCENTAGE),
        FoxCatValueSensor(c, "virtual_ev_status", "Véhicule électrique virtuel • État", "mdi:car-electric", "battery_ev", lambda d: "CONFIGURÉ" if c.config.get(CONF_EV_ENABLED) is True else "NON CONFIGURÉ"),
        FoxCatNumericSensor(c, "virtual_ev_capacity", "Véhicule électrique virtuel • Capacité de batterie", "mdi:car-battery", "battery_ev", lambda d: c.config.get(CONF_EV_CAPACITY, 50.0), UnitOfEnergy.KILO_WATT_HOUR),
        FoxCatNumericSensor(c, "virtual_ev_charge_power", "Véhicule électrique virtuel • Puissance maximale de charge", "mdi:ev-station", "battery_ev", lambda d: c.config.get(CONF_EV_MAX_CHARGE, 7.4), "kW"),
        FoxCatNumericSensor(c, "virtual_ev_charge_efficiency", "Véhicule électrique virtuel • Rendement de charge", "mdi:car-electric-outline", "battery_ev", lambda d: c.config.get(CONF_EV_CHARGE_EFFICIENCY, 90.0), PERCENTAGE),
        FoxCatNumericSensor(c, "virtual_battery_soc_simulated", "Batterie virtuelle • Niveau de charge (simulé)", "mdi:battery-charging-50", "battery_ev", lambda d: d.get("virtual_assets", {}).get("battery_soc_pct"), PERCENTAGE),
        FoxCatNumericSensor(c, "virtual_battery_energy_simulated", "Batterie virtuelle • Énergie stockée (simulée)", "mdi:battery-heart-variant", "battery_ev", lambda d: d.get("virtual_assets", {}).get("battery_soc_kwh"), UnitOfEnergy.KILO_WATT_HOUR),
        FoxCatNumericSensor(c, "virtual_battery_cycles_simulated", "Batterie virtuelle • Cycles équivalents (simulés)", "mdi:recycle", "battery_ev", lambda d: d.get("virtual_assets", {}).get("battery_cycles"), None, enabled_default=bool(c.settings.get("developer_mode", False))),
        FoxCatNumericSensor(c, "virtual_savings_simulated", "Simulation énergétique • Économie nette (simulée)", "mdi:piggy-bank-outline", "battery_ev", lambda d: d.get("virtual_assets", {}).get("savings_eur"), "€"),
        FoxCatValueSensor(c, "virtual_last_decision_simulated", "Simulation énergétique • Décision du planificateur", "mdi:brain", "battery_ev", lambda d: d.get("virtual_assets", {}).get("last_action", "idle")),
        FoxCatValueSensor(c, "virtual_last_reason_simulated", "Simulation énergétique • Justification de la décision", "mdi:comment-check-outline", "battery_ev", lambda d: d.get("virtual_assets", {}).get("last_reason_description", "Aucune")),
        FoxCatValueSensor(c, "virtual_data_quality_badge", "Simulation énergétique • Qualité des données", "mdi:shield-check-outline", "battery_ev", lambda d: d.get("virtual_assets", {}).get("data_badge", "SIMULÉ")),
        FoxCatValueSensor(c, "vpp_decision_json", "VPP • Décision JSON", "mdi:code-json", "diagnostic", lambda d: json.dumps(d.get("economic", {}).get("vpp", {}), ensure_ascii=False, default=str, sort_keys=True), enabled_default=bool(c.settings.get("developer_mode", False))),
        FoxCatValueSensor(c, "developer_price_simulation", "Simulation tarifaire développeur", "mdi:flask-outline", "diagnostic", lambda d: json.dumps(d.get("developer_simulation", {}), ensure_ascii=False, sort_keys=True), enabled_default=bool(c.settings.get("developer_mode", False))),
        FoxCatValueSensor(c, "v2h_decision", "V2H • Décision et interverrouillage", "mdi:car-electric", "battery_ev", lambda d: d.get("v2h", {}).get("reason", "Indisponible")),
        FoxCatNumericSensor(c, "v2h_target_power", "V2H • Consigne de puissance", "mdi:transmission-tower-export", "battery_ev", lambda d: d.get("v2h", {}).get("target_power_w"), UnitOfPower.WATT, SensorDeviceClass.POWER),
        FoxCatValueSensor(c, "v2h_interlock", "V2H • Interverrouillage thermique", "mdi:water-boiler-off", "boiler", lambda d: "ACTIF" if d.get("v2h", {}).get("thermal_interlock") else "INACTIF"),
    ])

    # Un jeu de capteurs est créé automatiquement pour chaque appareil FoxCat mesuré.
    appliance_defs = list(ACCOUNTING_APPLIANCE_LABELS.items())
    known_appliances = set(ACCOUNTING_APPLIANCE_LABELS)
    appliance_defs.extend(
        (machine.machine_id, machine.name)
        for machine in c.machines
        if machine.power_sensor and machine.machine_id not in known_appliances
    )
    for appliance_id, appliance_name in appliance_defs:
        safe = appliance_id.replace(" ", "_").lower()
        entities.extend([
            FoxCatNumericSensor(c, f"appareil_{safe}_energie_jour", f"🔌 {appliance_name} • Énergie aujourd’hui", "mdi:counter", "accounting", lambda d, aid=appliance_id: d["accounting"]["today"]["appliances"].get(aid,{}).get("energy_kwh",0.0), UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
            FoxCatNumericSensor(c, f"appareil_{safe}_solaire_jour", f"🔌 {appliance_name} • Part solaire aujourd’hui", "mdi:white-balance-sunny", "accounting", lambda d, aid=appliance_id: d["accounting"]["today"]["appliances"].get(aid,{}).get("solar_kwh",0.0), UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
            FoxCatNumericSensor(c, f"appareil_{safe}_reseau_jour", f"🔌 {appliance_name} • Part réseau aujourd’hui", "mdi:transmission-tower-import", "accounting", lambda d, aid=appliance_id: d["accounting"]["today"]["appliances"].get(aid,{}).get("grid_kwh",0.0), UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
            FoxCatNumericSensor(c, f"appareil_{safe}_cout_jour", f"🔌 {appliance_name} • Coût aujourd’hui", "mdi:cash", "accounting", lambda d, aid=appliance_id: d["accounting"]["today"]["appliances"].get(aid,{}).get("cost_eur",0.0), "€"),
            FoxCatNumericSensor(c, f"appareil_{safe}_hp_jour", f"🔌 {appliance_name} • Consommation HP aujourd’hui", "mdi:weather-sunny", "accounting", lambda d, aid=appliance_id: d["accounting"]["today"]["appliances"].get(aid,{}).get("hp_kwh",0.0), UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
            FoxCatNumericSensor(c, f"appareil_{safe}_hc_jour", f"🔌 {appliance_name} • Consommation HC aujourd’hui", "mdi:weather-night", "accounting", lambda d, aid=appliance_id: d["accounting"]["today"]["appliances"].get(aid,{}).get("hc_kwh",0.0), UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
            FoxCatNumericSensor(c, f"appareil_{safe}_dynamic_jour", f"🔌 {appliance_name} • Consommation Dynamic aujourd’hui", "mdi:chart-timeline-variant", "accounting", lambda d, aid=appliance_id: d["accounting"]["today"]["appliances"].get(aid,{}).get("dynamic_kwh",0.0), UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
            FoxCatValueSensor(c, f"appareil_{safe}_tarif_actuel", f"🔌 {appliance_name} • Tarif actuel", "mdi:clock-check-outline", "accounting", lambda d: d["prices"].get("period","—")),
        ])
    # V1.6.152 — collecte passive des signatures machines. Les données brutes
    # restent dans le Store local; seules des synthèses légères sont exposées à HA.
    for machine in c.controllable_machines:
        mid = machine.machine_id
        safe = mid.replace(" ", "_").lower()
        name = machine.name
        entities.extend([
            FoxCatNumericSensor(c, f"apprentissage_{safe}_cycles", f"🧠 {name} • Cycles collectés", "mdi:brain", "machine_learning", lambda d, aid=mid: d.get("machine_learning",{}).get(aid,{}).get("total_cycles",0), enabled_default=bool(c.settings.get("developer_mode", False))),
            FoxCatValueSensor(c, f"apprentissage_{safe}_collecte", f"🧠 {name} • Collecte en cours", "mdi:record-rec", "machine_learning", lambda d, aid=mid: "OUI" if (d.get("machine_learning",{}).get(aid,{}).get("current") or {}).get("active") else "NON"),
            FoxCatNumericSensor(c, f"apprentissage_{safe}_energie_moyenne", f"🧠 {name} • Énergie moyenne 10 cycles", "mdi:chart-bell-curve-cumulative", "machine_learning", lambda d, aid=mid: ((d.get("machine_learning",{}).get(aid,{}).get("average_energy_wh_10") or 0.0) / 1000.0), UnitOfEnergy.KILO_WATT_HOUR),
            FoxCatNumericSensor(c, f"apprentissage_{safe}_duree_moyenne", f"🧠 {name} • Durée moyenne 10 cycles", "mdi:timer-outline", "machine_learning", lambda d, aid=mid: ((d.get("machine_learning",{}).get(aid,{}).get("average_duration_s_10") or 0.0) / 60.0), "min"),
            FoxCatValueSensor(c, f"economique_{safe}_decision", f"💶 {name} • Choix économique", "mdi:cash-clock", "machines", lambda d, aid=mid: d.get("economic",{}).get("machines",{}).get(aid,{}).get("label", "Indisponible")),
            FoxCatMachineDayAheadSensor(c, mid, name),
        ])

    # V1.6.0 — classement fonctionnel officiel. Les kWh et pourcentages vont
    # dans Énergie; les coûts/valeurs monétaires vont dans Tarification.
    for entity in entities:
        key = getattr(entity, "_key", None) or getattr(entity, "_attr_unique_id", "")
        text = str(key).lower()
        if text.startswith("bilan_") or "appareil_" in text:
            monetary = any(marker in text for marker in ("cout", "valeur", "gain", "tarif"))
            device = "pricing" if monetary else "energy"
            entity._device = device
            if isinstance(entity, FoxCatNumericSensor):
                entity._foxcat_device_identifier = None
                entity._foxcat_device_name = None

    # Un capteur de décalage par système de chauffage (les options rechargent l'entrée).
    from . import heating_systems as heating_systems_logic

    for record in heating_systems_logic.records_from(c.config):
        system_id = record["id"]
        entities.append(
            FoxCatNumericSensor(
                c, f"chauffage_systeme_{system_id}_decalage", f"Décalage de consigne • {record['name']}",
                "mdi:thermometer-plus", "ems",
                lambda d, sid=system_id: d["heating_boost"]["systems"][sid]["offset_c"],
                UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE,
            )
        )
    async_add_entities(entities)


class FoxCatPriceAnalyzerSensor(FoxCatEntity, SensorEntity):
    # MÉTHODE : FoxCatPriceAnalyzerSensor.__init__ — méthode spéciale __init__
    def __init__(self,c): super().__init__(c,"price_analyzer_v2","Price Analyzer V2","mdi:chart-bell-curve-cumulative","pricing")
    # MÉTHODE : FoxCatPriceAnalyzerSensor.native_value — Native value
    @property
    def native_value(self): return (self.coordinator.data.get("economic",{}).get("price_analyzer",{}) or {}).get("mode","INACTIF")
    # MÉTHODE : FoxCatPriceAnalyzerSensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self): return dict(self.coordinator.data.get("economic",{}).get("price_analyzer",{}) or {})
class FoxCatPlannerSensor(FoxCatEntity, SensorEntity):
    # MÉTHODE : FoxCatPlannerSensor.__init__ — méthode spéciale __init__
    def __init__(self,c): super().__init__(c,"planificateur_charges_flexibles","Planificateur charges flexibles","mdi:timeline-clock-outline","machines")
    # MÉTHODE : FoxCatPlannerSensor.native_value — Native value
    @property
    def native_value(self):
        p=self.coordinator.data.get("economic",{}).get("planner",{}) or {}; return "INACTIF" if not p.get("active") else f"{p.get('behavior','Éco')} • {p.get('mode','REACTIVE')}"
    # MÉTHODE : FoxCatPlannerSensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self): return dict(self.coordinator.data.get("economic",{}).get("planner",{}) or {})

class FoxCatDynamicPlannerSensor(FoxCatEntity, SensorEntity):
    """Planificateur dynamique : plan des machines sur la courbe de prix (mode observation ou pilote)."""

    def __init__(self, c) -> None:
        super().__init__(c, "planificateur_dynamique", "Planificateur dynamique", "mdi:calendar-clock", "pricing")

    @property
    def native_value(self) -> str:
        plan = self.coordinator.data.get("economic", {}).get("dynamic_planner", {}) or {}
        if not plan.get("active"):
            return "INACTIF"
        if not plan.get("ready"):
            return "ATTENTE_PRIX"
        return "PILOTE" if plan.get("pilot") else "OBSERVATION"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return dict(self.coordinator.data.get("economic", {}).get("dynamic_planner", {}) or {})


class FoxCatBihorairePlannerSensor(FoxCatEntity, SensorEntity):
    """Planificateur bi-horaire : plan des machines dans les heures creuses (observation ou pilote)."""

    def __init__(self, c) -> None:
        super().__init__(c, "planificateur_bihoraire", "Planificateur bi-horaire", "mdi:calendar-clock", "pricing")

    @property
    def native_value(self) -> str:
        plan = self.coordinator.data.get("economic", {}).get("bihoraire_planner", {}) or {}
        if not plan.get("active"):
            return "INACTIF"
        if not plan.get("ready"):
            return "ATTENTE_PRIX"
        return "PILOTE" if plan.get("pilot") else "OBSERVATION"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return dict(self.coordinator.data.get("economic", {}).get("bihoraire_planner", {}) or {})


class FoxCatDayAheadSensor(FoxCatEntity, SensorEntity):
    """Synthèse du planificateur Day-Ahead, strictement Dynamique."""

    # MÉTHODE : FoxCatDayAheadSensor.__init__ — méthode spéciale __init__
    def __init__(self, coordinator: FoxCatEnergyCoordinator) -> None:
        super().__init__(coordinator, "day_ahead_plan", "Planificateur Day-Ahead", "mdi:chart-timeline-variant-shimmer", "pricing")

    # MÉTHODE : FoxCatDayAheadSensor._plan — Plan
    def _plan(self) -> dict[str, Any]:
        return self.coordinator.data.get("economic", {}).get("day_ahead", {}) or {}

    # MÉTHODE : FoxCatDayAheadSensor.native_value — Native value
    @property
    def native_value(self) -> str:
        plan = self._plan()
        if not plan.get("active"):
            return "INACTIF — HORS DYNAMIC"
        if plan.get("favorable_now"):
            return "PRIX FAVORABLE"
        return "PLANIFICATION ACTIVE"

    # MÉTHODE : FoxCatDayAheadSensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        plan = self._plan()
        return {
            "actif": bool(plan.get("active")),
            "raison_inactive": plan.get("reason"),
            "position_pct": plan.get("current_position_pct"),
            "seuil_favorable_pct": plan.get("threshold_pct"),
            "seuil_pic_pct": plan.get("high_threshold_pct"),
            "prix_favorable": bool(plan.get("favorable_now")),
            "prix_min_eur_kwh": plan.get("curve_min_eur_kwh"),
            "prix_max_eur_kwh": plan.get("curve_max_eur_kwh"),
            "prochain_creux": plan.get("next_valley"),
            "prochain_pic": plan.get("next_peak"),
            "demain_disponible": bool(plan.get("tomorrow_available")),
            "horizon_heures": plan.get("horizon_hours"),
            "fenetre_solaire": plan.get("solar_window"),
            "machines": plan.get("machines", {}),
        }


class FoxCatMachineDayAheadSensor(FoxCatEntity, SensorEntity):
    """Fenêtre optimale d'une machine, calculée dans ses plages utilisateur."""

    # MÉTHODE : FoxCatMachineDayAheadSensor.__init__ — méthode spéciale __init__
    def __init__(self, coordinator: FoxCatEnergyCoordinator, machine_id: str, name: str) -> None:
        safe = machine_id.replace(" ", "_").lower()
        super().__init__(coordinator, f"day_ahead_{safe}_plan", f"Day-Ahead • {name}", "mdi:calendar-clock", "machines")
        self._machine_id = machine_id

    # MÉTHODE : FoxCatMachineDayAheadSensor._plan — Plan
    def _plan(self) -> dict[str, Any]:
        return (self.coordinator.data.get("economic", {}).get("day_ahead", {}).get("machines", {}) or {}).get(self._machine_id, {}) or {}

    # MÉTHODE : FoxCatMachineDayAheadSensor.native_value — Native value
    @property
    def native_value(self) -> str:
        root = self.coordinator.data.get("economic", {}).get("day_ahead", {}) or {}
        if not root.get("active"):
            return "INACTIF — HORS DYNAMIC"
        plan = self._plan()
        if plan.get("protected"):
            return "EN CYCLE — PROTÉGÉ"
        if plan.get("allow_start_now"):
            return "DÉMARRAGE AUTORISÉ"
        start = plan.get("best_start")
        return f"PLANIFIÉ {start}" if start else "ATTENTE"

    # MÉTHODE : FoxCatMachineDayAheadSensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return dict(self._plan())


class FoxCatEconomicDecisionSensor(FoxCatEntity, SensorEntity):
    """Décision lisible du comparateur économique FoxCat.

    Cette entité ne publie rien sur Energy Bus. Ses attributs expliquent le
    raisonnement tarifaire et les recommandations par machine.
    """

    # MÉTHODE : FoxCatEconomicDecisionSensor.__init__ — méthode spéciale __init__
    def __init__(self, coordinator: FoxCatEnergyCoordinator) -> None:
        super().__init__(
            coordinator,
            "decision_economique_ems",
            "Décision économique EMS",
            "mdi:finance",
            "pricing",
        )

    # MÉTHODE : FoxCatEconomicDecisionSensor.native_value — Native value
    @property
    def native_value(self) -> str:
        decision = (self.coordinator.data or {}).get("economic", {}).get("decision", {})
        return str(decision.get("label") or decision.get("code") or "Indisponible")

    # MÉTHODE : FoxCatEconomicDecisionSensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        economic = (self.coordinator.data or {}).get("economic", {})
        decision = dict(economic.get("decision", {}) or {})
        return {
            "code": decision.get("code"),
            "raison": decision.get("reason"),
            "regime": decision.get("regime"),
            "confiance": decision.get("confidence"),
            "demarrage_charge_flexible_autorise": decision.get("flexible_start"),
            "favorise_autoconsommation": decision.get("prefer_self_consumption"),
            "favorise_reinjection": decision.get("prefer_export"),
            "prix_achat_actuel_eur_kwh": decision.get("current_buy_eur_kwh"),
            "valeur_reinjection_eur_kwh": decision.get("export_value_eur_kwh"),
            "meilleur_prix_futur_eur_kwh": decision.get("best_future_buy_eur_kwh"),
            "meilleur_creneau": decision.get("best_future_at"),
            "economie_potentielle_eur_kwh": decision.get("saving_vs_now_eur_kwh"),
            "horizon_heures": decision.get("horizon_hours"),
            "points_prix": decision.get("forecast_points"),
            "application": decision.get("application"),
            "indice_tarifaire_relatif": decision.get("dynamic_price_index"),
            "plage_tarifaire_dynamique": decision.get("dynamic_price_band"),
            "prix_min_day_ahead_eur_kwh": decision.get("dynamic_price_min_eur_kwh"),
            "prix_max_day_ahead_eur_kwh": decision.get("dynamic_price_max_eur_kwh"),
            "position_courbe_pct": decision.get("dynamic_curve_position_pct"),
            "rang_courbe": decision.get("dynamic_curve_rank"),
            "points_courbe": decision.get("dynamic_curve_points"),
            "tendance_courbe": decision.get("dynamic_curve_trend"),
            "boiler_energie_manquante_kwh": decision.get("boiler_energy_missing_kwh"),
            "boiler_duree_chauffe_h": decision.get("boiler_heating_duration_h"),
            "boiler_creneau_reserve_debut": decision.get("boiler_reserved_start"),
            "boiler_creneau_reserve_fin": decision.get("boiler_reserved_end"),
            "boiler_prix_moyen_creneau_eur_kwh": decision.get("boiler_reserved_avg_price_eur_kwh"),
            "boiler_charge_maintenant": decision.get("boiler_charge_now"),
            "priorite_confort_ecs": decision.get("boiler_comfort_priority"),
            "repli_dynamique_standard": decision.get("dynamic_fallback"),
            "prevision": economic.get("forecast", {}),
            "machines": economic.get("machines", {}),
        }


class FoxCatRegistrySensor(FoxCatEntity, SensorEntity):
    """Expose the central dashboard/entity registry as a diagnostic entity."""

    # MÉTHODE : FoxCatRegistrySensor.__init__ — méthode spéciale __init__
    def __init__(self, coordinator: FoxCatEnergyCoordinator) -> None:
        super().__init__(coordinator, "registre_entites", "Registre des entités FoxCat", "mdi:database-search", "diagnostic")

    # MÉTHODE : FoxCatRegistrySensor._snapshot — Snapshot
    def _snapshot(self) -> dict[str, Any]:
        return registry_diagnostics(self.hass, self.coordinator.entry, self.coordinator.config)

    # MÉTHODE : FoxCatRegistrySensor.native_value — Native value
    @property
    def native_value(self) -> str:
        data = self._snapshot()
        return f"{data['resolved_count']}/{data['binding_count']} résolues"

    # MÉTHODE : FoxCatRegistrySensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self._snapshot()
        return {
            "ordre_officiel": data["order"],
            "non_resolues": data["unresolved"],
            "indisponibles": data["unavailable"],
            "sections": data["sections"],
        }


# FONCTION : _iso — Iso
def _iso(value: Any) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else "Jamais"


class FoxCatValueSensor(FoxCatEntity, SensorEntity):
    # MÉTHODE : FoxCatValueSensor.__init__ — méthode spéciale __init__
    def __init__(self, coordinator, key: str, name: str, icon: str, device: str, getter: Callable[[dict[str, Any]], Any], *, enabled_default: bool | None = None, attributes: Callable[[dict[str, Any]], dict[str, Any]] | None = None):
        super().__init__(coordinator, key, name, icon, device, enabled_default=enabled_default)
        self._getter = getter
        self._attributes_getter = attributes

    # MÉTHODE : FoxCatValueSensor.extra_state_attributes — Attributs optionnels
    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self._attributes_getter is None:
            return None
        try:
            return dict(self._attributes_getter(self.coordinator.data) or {})
        except Exception:
            return None

    # MÉTHODE : FoxCatValueSensor.native_value — Native value
    @property
    def native_value(self) -> Any:
        try:
            value = self._getter(self.coordinator.data)
            if value is None:
                return "Indisponible"
            return value
        except Exception:
            return "Indisponible"


class FoxCatSavingsSensor(FoxCatEntity, SensorEntity):
    """Économie attribuable au pilotage FoxCat sur une période, avec le détail du « en quoi ».

    Seuls les appareils pilotés par FoxCat comptent (chauffe-eau, machines en automatique).
    Deux sources : solaire absorbé au lieu d'être revendu, et réseau consommé sous le prix de référence.
    """

    _attr_native_unit_of_measurement = "€"

    # MÉTHODE : FoxCatSavingsSensor.__init__ — méthode spéciale __init__
    def __init__(self, coordinator, key: str, name: str, period: str):
        super().__init__(coordinator, key, name, "mdi:piggy-bank", "accounting")
        self._period = period

    def _bucket(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get("accounting", {}).get(self._period, {}) or {}

    # MÉTHODE : FoxCatSavingsSensor.native_value — Native value
    @property
    def native_value(self) -> float | None:
        bucket = self._bucket()
        return round(float(bucket["foxcat_saving_eur"]), 2) if "foxcat_saving_eur" in bucket else None

    # MÉTHODE : FoxCatSavingsSensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        b = self._bucket()
        appliances = {
            (a.get("name") or aid): round(float(a.get("saving_solar_eur", 0.0)) + float(a.get("saving_shift_eur", 0.0)), 2)
            for aid, a in (b.get("appliances") or {}).items()
            if "saving_solar_eur" in a or "saving_shift_eur" in a
        }
        return {
            "solaire_absorbe_eur": round(float(b.get("foxcat_solar_gain_eur", 0.0)), 2),
            "solaire_absorbe_kwh": round(float(b.get("foxcat_solar_kwh", 0.0)), 2),
            "decalage_tarifaire_eur": round(float(b.get("foxcat_shift_gain_eur", 0.0)), 2),
            "decalage_tarifaire_kwh": round(float(b.get("foxcat_shift_kwh", 0.0)), 2),
            "par_appareil_eur": appliances,
            "methode": (
                "Appareils pilotés par FoxCat uniquement. Solaire absorbé = kWh solaires × "
                "(prix d'achat − valeur de réinjection). Décalage = kWh réseau × (prix de référence "
                "− prix payé), référence = HP en bi-horaire, moyenne du jour en dynamique. "
                "Part solaire estimée au niveau de la maison. Batterie, VE et peak shaving non inclus."
            ),
        }


class FoxCatNoFoxCatTwinSensor(FoxCatEntity, SensorEntity):
    """Économie mesurée contre un jumeau « sans FoxCat » : mêmes besoins, appareils sans règles.

    État : coût du jumeau − coût réel (€). Attributs : les deux factures, les kWh achetés et
    réinjectés dans chaque monde, l'énergie des appareils et l'écart de chaleur du ballon.
    Le calcul est fait par le moteur (``domain/accounting/twin.py``) ; ce capteur ne fait que le lire.
    """

    _attr_native_unit_of_measurement = "€"

    # MÉTHODE : FoxCatNoFoxCatTwinSensor.__init__ — méthode spéciale __init__
    def __init__(self, coordinator, key: str, name: str, period: str):
        super().__init__(coordinator, key, name, "mdi:scale-balance", "accounting")
        self._period = period

    def _view(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get("no_foxcat_twin", {}) or {}

    def _bucket(self) -> dict[str, Any]:
        return self._view().get(self._period, {}) or {}

    # MÉTHODE : FoxCatNoFoxCatTwinSensor.native_value — Native value
    @property
    def native_value(self) -> float | None:
        bucket = self._bucket()
        return round(float(bucket["saving_eur"]), 2) if "saving_eur" in bucket else None

    # MÉTHODE : FoxCatNoFoxCatTwinSensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        b = self._bucket()
        view = self._view()

        def r(key: str, digits: int = 2) -> float:
            return round(float(b.get(key, 0.0) or 0.0), digits)

        gap = (view.get("boiler") or {}).get("stock_gap_kwh")
        return {
            "facture_reelle_eur": r("real_cost_eur"),
            "facture_sans_foxcat_eur": r("twin_cost_eur"),
            "achat_reel_kwh": r("real_import_kwh"),
            "achat_sans_foxcat_kwh": r("twin_import_kwh"),
            "reinjection_reelle_kwh": r("real_export_kwh"),
            "reinjection_sans_foxcat_kwh": r("twin_export_kwh"),
            "chauffe_eau_reel_kwh": r("boiler_real_kwh"),
            "chauffe_eau_sans_foxcat_kwh": r("boiler_twin_kwh"),
            "machines_reel_kwh": r("machines_real_kwh"),
            "machines_sans_foxcat_kwh": r("machines_twin_kwh"),
            "par_appareil_kwh": {
                (a.get("name") or aid): {
                    "reel": round(float(a.get("real_kwh", 0.0) or 0.0), 2),
                    "sans_foxcat": round(float(a.get("twin_kwh", 0.0) or 0.0), 2),
                }
                for aid, a in (b.get("appliances") or {}).items()
            },
            "heures_valorisees": r("priced_hours"),
            "heures_sans_prix_achat": r("unpriced_hours"),
            "heures_sans_prix_reinjection": r("unknown_export_price_hours"),
            "ballon_ecart_chaleur_kwh": round(float(gap), 2) if isinstance(gap, (int, float)) else None,
            "ballon_sans_foxcat_temperature_c": (
                round(float(t), 1) if isinstance((t := (view.get("boiler") or {}).get("twin_temp_c")), (int, float)) else None
            ),
            "depuis": view.get("since"),
            "methode": (
                "Jumeau « sans FoxCat » : mêmes besoins, appareils sans règles. Machine retardée : le cycle "
                "aurait démarré au lancement par l'utilisateur. Chauffe-eau : thermostat classique (reprise à la "
                "température de reprise, arrêt à la température de confort), sans prix ni soleil, avec la chaleur "
                "réellement puisée. Facture recalculée à chaque trame : achat × prix d'achat − réinjection × "
                "valeur de réinjection. Économie = facture sans FoxCat − facture réelle. Appareil non piloté "
                "(régulation arrêtée, mode Manuel, gestion manuelle) ou sans donnée : identique dans les deux "
                "mondes. Batterie, VE, écrêtage et bridage onduleur non inclus. ballon_ecart_chaleur_kwh > 0 : "
                "le ballon réel garde plus de chaleur que celui sans FoxCat."
            ),
        }


class FoxCatTariffComparisonSensor(FoxCatEntity, SensorEntity):
    """Compare plusieurs tarifs sur la consommation réellement mesurée.

    L'état est le tarif le moins cher de la période ; les attributs donnent le coût
    net de chaque tarif et son écart par rapport au tarif actuel (négatif = moins cher).
    Comparaison à comportement constant : voir ``methode``.
    """

    # MÉTHODE : FoxCatTariffComparisonSensor.__init__ — méthode spéciale __init__
    def __init__(self, coordinator, key: str, name: str, period: str):
        super().__init__(coordinator, key, name, "mdi:scale-balance", "accounting")
        self._period = period

    def _view(self) -> dict[str, Any]:
        return ((self.coordinator.data or {}).get("tariff_comparison") or {}).get(self._period) or {}

    # MÉTHODE : FoxCatTariffComparisonSensor.native_value — Native value
    @property
    def native_value(self) -> str:
        view = self._view()
        if not view.get("slots"):
            return "Pas encore de données"
        return view.get("cheapest_name") or "Indisponible"

    # MÉTHODE : FoxCatTariffComparisonSensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        view = self._view()
        tariffs = view.get("tariffs") or {}
        return {
            "tarifs": {
                entry.get("name", tid): {
                    "total_eur": entry.get("total_eur"),
                    "ecart_vs_actuel_eur": entry.get("ecart_vs_reference_eur"),
                    "energie_eur": entry.get("energie_eur"),
                    "reseau_eur": entry.get("reseau_eur"),
                    "capacitaire_eur": entry.get("capacitaire_eur"),
                    "prosumer_eur": entry.get("prosumer_eur"),
                    "frais_fixes_eur": entry.get("frais_fixes_eur"),
                    "reinjection_eur": entry.get("reinjection_eur"),
                    "reinjection_valorisee": entry.get("reinjection_valorisee"),
                    "import_sans_prix_kwh": entry.get("import_sans_prix_kwh"),
                }
                for tid, entry in tariffs.items()
            },
            "import_kwh": view.get("import_kwh"),
            "export_kwh": view.get("export_kwh"),
            "creneaux": view.get("slots", 0),
            "methode": view.get("method"),
        }


class FoxCatGridCostsSensor(FoxCatEntity, SensorEntity):
    """Coûts de réseau du mois en cours (capacitaire + prosumer), avec contrôle de l'intégration de prix.

    L'état est calculé par FoxCat à partir des valeurs saisies par l'installateur. Les valeurs lues
    dans l'intégration de prix (si configurées) sont des attributs de contrôle : elles ne s'ajoutent pas.
    """

    _attr_native_unit_of_measurement = "€"

    # MÉTHODE : FoxCatGridCostsSensor.__init__ — méthode spéciale __init__
    def __init__(self, coordinator, key: str, name: str):
        super().__init__(coordinator, key, name, "mdi:transmission-tower", "accounting")

    def _comparison(self) -> dict[str, Any]:
        return (self.coordinator.data or {}).get("tariff_comparison") or {}

    # MÉTHODE : FoxCatGridCostsSensor.native_value — Native value
    @property
    def native_value(self) -> float | None:
        month = self._comparison().get("month") or {}
        reference = (month.get("tariffs") or {}).get(self._comparison().get("reference"))
        if not reference:
            return None
        return round(float(reference.get("capacitaire_eur") or 0.0) + float(reference.get("prosumer_eur") or 0.0), 2)

    # MÉTHODE : FoxCatGridCostsSensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        view = self._comparison().get("grid_costs") or {}
        month = self._comparison().get("month") or {}
        reference = (month.get("tariffs") or {}).get(self._comparison().get("reference")) or {}
        foxcat_peak = view.get("foxcat_peak_kw")
        integration_peak = view.get("peak_kw_integration")
        gap = (
            round(foxcat_peak - integration_peak, 3)
            if isinstance(foxcat_peak, (int, float)) and isinstance(integration_peak, (int, float))
            else None
        )
        return {
            "capacitaire_eur": reference.get("capacitaire_eur"),
            "prosumer_eur": reference.get("prosumer_eur"),
            "reglages": view.get("configured"),
            "pointe_foxcat_kw": foxcat_peak,
            "pointe_facturee_kw": view.get("billed_peak_kw"),
            "mois_pris_en_compte": view.get("peak_months"),
            "pointe_integration_kw": integration_peak,
            "ecart_pointe_kw": gap,
            "capacitaire_integration_eur": view.get("capacity_cost_integration"),
            "prosumer_integration_eur": view.get("prosumer_cost_integration"),
            "methode": (
                "Coûts calculés par FoxCat à partir des valeurs saisies (menu Tarification → Coûts réseau), "
                "au prorata du mois en cours. Pointe facturée = moyenne des pointes mensuelles au quart d'heure (au plus 12 mois, minimum 2,5 kW en Flandre). Les valeurs de l'intégration de prix sont données à titre de contrôle."
            ),
        }


class FoxCatNumericSensor(FoxCatEntity, SensorEntity):
    _attr_state_class = SensorStateClass.MEASUREMENT

    # MÉTHODE : FoxCatNumericSensor.__init__ — méthode spéciale __init__
    def __init__(self, coordinator, key: str, name: str, icon: str, device: str, getter: Callable[[dict[str, Any]], Any], unit: str | None = None, device_class=None, state_class=None, device_name: str | None = None, device_identifier: str | None = None, suggested_object_id: str | None = None, *, enabled_default: bool | None = None):
        super().__init__(coordinator, key, name, icon, device, enabled_default=enabled_default)
        if suggested_object_id:
            self._attr_suggested_object_id = suggested_object_id
        self._getter = getter
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._foxcat_device_name = device_name
        self._foxcat_device_identifier = device_identifier
        if state_class is not None:
            self._attr_state_class = state_class
        elif unit in {PERCENTAGE, "€/kWh", "€"} or unit is None:
            self._attr_state_class = None

    # MÉTHODE : FoxCatNumericSensor.native_value — Native value
    @property
    def native_value(self) -> float | int | None:
        try:
            value = self._getter(self.coordinator.data)
            if value is None:
                return None
            if isinstance(value, int):
                return value
            return round(float(value), 4)
        except (TypeError, ValueError, KeyError, AttributeError):
            return None

    # MÉTHODE : FoxCatNumericSensor.device_info — Device info
    @property
    def device_info(self):
        if self._foxcat_device_identifier:
            return {
                "identifiers": {(DOMAIN, self._foxcat_device_identifier)},
                "name": self._foxcat_device_name or self._foxcat_device_identifier,
                "manufacturer": "FoxCat Energy",
                "model": "Coûts & Bilan",
                "via_device": (DOMAIN, f"{self.coordinator.entry.entry_id}:{HUB_DEVICE}"),
            }
        return super().device_info


class FoxCatBreakerLoadSensor(FoxCatNumericSensor):
    """Charge du disjoncteur ; les attributs détaillent comment l'intensité a été estimée."""

    # MÉTHODE : FoxCatBreakerLoadSensor.extra_state_attributes — Extra state attributes
    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        view = (self.coordinator.data or {}).get("grid_load") or {}
        return {
            "intensite_estimee_a": view.get("current_a"),
            "source_intensite": view.get("source"),
            "coefficient_desequilibre": view.get("imbalance_factor"),
            "tension_phase_v": view.get("voltage_v"),
            "tension_entre_lignes_v": view.get("line_voltage_v"),
            "source_tension": view.get("voltage_source"),
            "ecart_tension_phases_pct": view.get("voltage_spread_pct"),
            "calibre_a": view.get("breaker_a"),
            "seuil_pct": view.get("limit_pct"),
        }
