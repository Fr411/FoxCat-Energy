from __future__ import annotations

import asyncio
import dataclasses
import logging
import math
import time
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import event as event_helper
from homeassistant.helpers import sun as sun_helper
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .. import grid_load
from .. import heating_boost as heating_logic
from .. import heating_systems as heating_systems_logic
from .. import peak_shaving as peak_logic
from ..const import (
    ACK_IDLE,
    ACK_NOK,
    ACK_OK,
    ACK_WAIT,
    VERSION,
    BOILER_BOOST_65,
    BOILER_HEAT_45,
    BOILER_NONE,
    BOILER_STOP,
    CONF_AI_TASK,
    CONF_DAILY_REPORT_NOTIFY,
    CONF_WEATHER_ENTITY,
    CONF_BOILER_BINARY,
    CONF_BOILER_CLIMATE,
    CONF_BOILER_POWER_SENSOR,
    CONF_BOILER_VOLUME,
    CONF_BOILER_ELEMENT_POWER,
    CONF_BOILER_COLD_WATER_TEMP,
    CONF_BOILER_RESISTANCE_TEMP_SENSOR,
    CONF_BOILER_TEMP_SENSOR,
    CONF_DISHWASHER_CYCLE,
    CONF_DISHWASHER_SOCKET,
    CONF_DISHWASHER_ON_1,
    CONF_DISHWASHER_OFF_1,
    CONF_DISHWASHER_ON_2,
    CONF_DISHWASHER_OFF_2,
    CONF_DRYER_CYCLE,
    CONF_DRYER_SOCKET,
    CONF_DRYER_ON_1,
    CONF_DRYER_OFF_1,
    CONF_DRYER_ON_2,
    CONF_DRYER_OFF_2,
    CONF_FORECAST_12H,
    CONF_FORECAST_1H,
    CONF_FORECAST_24H,
    CONF_FORECAST_NEXT_HOUR,
    CONF_FORECAST_NOW,
    CONF_FORECAST_PEAK_TODAY,
    CONF_FORECAST_PEAK_TOMORROW,
    CONF_FORECAST_REMAINING_TODAY,
    CONF_FORECAST_THIS_HOUR,
    CONF_FORECAST_TODAY,
    CONF_FORECAST_TOMORROW,
    CONF_GRID_EXPORT_SENSOR,
    CONF_GRID_IMPORT_SENSOR,
    CONF_GRID_LEGACY_SENSOR,
    CONF_GRID_SIGNED_SENSOR,
    CONF_GRID_SIGN_CONVENTION,
    GRID_SIGN_IMPORT_POSITIVE,
    GRID_SIGN_EXPORT_POSITIVE,
    CONF_METRONOME_SENSOR,
    CONF_METRONOME_FALLBACK_SENSOR,
    CONF_HOUSE_SENSOR,
    CONF_INSTALLATION_NAME,
    CONF_DEVELOPER_MODE,
    CONF_MAIN_BREAKER_CURRENT_A,
    CONF_MAIN_BREAKER_VOLTAGE_V,
    CONF_EV_V2H_ENABLED,
    CONF_EV_V2H_SWITCH,
    CONF_EV_V2H_POWER_ENTITY,
    CONF_EV_SOC_SENSOR,
    CONF_EV_V2H_MAX_POWER_W,
    CONF_EV_V2H_MIN_SOC_PCT,
    CONF_BATTERY_DEGRADATION_COST_EUR_KWH,
    CONF_EV_DEGRADATION_COST_EUR_KWH,
    CONF_MACHINES_V13,
    CONF_PRICE_AVG_TODAY,
    CONF_PRICE_AVG_TOMORROW,
    CONF_PRICE_CURRENT,
    CONF_PRICE_INJECTION,
    CONF_PRICE_MAX_TODAY,
    CONF_PRICE_MAX_TOMORROW,
    CONF_PRICE_MIN_TODAY,
    CONF_PRICE_MIN_TOMORROW,
    CONF_PRICE_NEXT,
    CONF_GRID_CAPACITY_COST_ENTITY,
    CONF_GRID_PEAK_KW_ENTITY,
    CONF_GRID_PROSUMER_COST_ENTITY,
    CONF_PRICE_PUBLICATION_ENTITY,
    CONF_PRICE_REFRESH_SERVICE,
    CONF_PRICE_TOMORROW_AVAILABLE,
    OPTION_EXTRA_SETTING_KEYS,
    CONF_PRICE_FORECAST_IMPORT,
    CONF_PRICE_FORECAST_EXPORT,
    CONF_DYNAMIC_EXPORT_SIGN_CONVENTION,
    DYNAMIC_EXPORT_NEGATIVE_IS_REVENUE,
    DYNAMIC_EXPORT_POSITIVE_IS_REVENUE,
    DYNAMIC_ARBITRAGE_HORIZON_HOURS,
    CONF_TARIFF_HP_START_1,
    CONF_TARIFF_HP_END_1,
    CONF_TARIFF_HP_START_2,
    CONF_TARIFF_HP_END_2,
    CONF_TARIFF_FIXED_INJECTION_PRICE,
    CONF_TARIFF_HP_PRICE, CONF_TARIFF_HC_PRICE, CONF_TARIFF_SIMPLE_PRICE,
    CONF_TARIFF_HP_PRICE_SENSOR,
    CONF_TARIFF_HC_PRICE_SENSOR,
    CONF_TARIFF_FIXED_INJECTION_PRICE_SENSOR,
    CONF_PRI_L1,
    CONF_PRI_L2,
    CONF_PRI_L3,
    CONF_PRI_L4,
    CONF_PRI_RET_L1,
    CONF_PRI_RET_L2,
    CONF_PRI_RET_L3,
    CONF_PRI_RET_L4,
    CONF_PRI_LOGO_ONLINE,
    CONF_INVERTER_POWER_SENSOR,
    CONF_PV_SENSOR,
    CONF_WASHER_CYCLE,
    CONF_WASHER_SOCKET,
    CONF_WASHER_ON_1,
    CONF_WASHER_OFF_1,
    CONF_WASHER_ON_2,
    CONF_WASHER_OFF_2,
    DEFAULT_SETTINGS,
    DOMAIN,
    KNOWN_LEGACY_AUTOMATIONS,
    LEGACY_MODE_ENTITY,
    LEGACY_SETTING_MAP,
    LEGACY_SWITCH_MAP,
    MODE_ALIASES,
    MODE_DYNAMIC,
    MODE_ECO,
    MODE_COMFORT, MODES,
    PRICE_SOURCE_DYNAMIC, PRICE_SOURCE_VARIABLE, PRICE_SOURCE_CONTRACT, PRICE_SOURCE_INTEGRATION,
    TARIFF_STRUCTURE_SIMPLE, TARIFF_STRUCTURE_TOU, TARIFF_STRUCTURE_IMPACT,
    NETWORK_POLICY_NOT_VALUED, NETWORK_POLICY_ZERO_INJECTION,
    MODE_ECS,
    MODE_MANUAL,
    MODE_ZERO,
    PHASE_ACQUISITION,
    PHASE_DECISION,
    PHASE_WAIT_ACK,
    RRCR_CODE_TO_LEVEL,
    RRCR_LEVEL_TO_CODE,
    TARIFF_COMPENSATION,
    NETWORK_POLICY_COMPENSATION,
    NETWORK_POLICY_BILLED_EXPORT,
    NETWORK_POLICY_LEGACY_BILLED_EXPORT,
    TARIFF_DYNAMIC,
    TARIFF_MONO,
    TARIFF_SIMPLE,
    TARIFF_TOU,
    TIME_SETTING_KEYS,
)
from ..domain.engine import BoilerIntent, EnergySnapshot, SolarForecast, evaluate_mode
from ..domain.engine.load_guard import (
    boiler_surplus_before_load_w,
    protected_cycle_boiler_allowed,
    protected_cycle_boiler_allowed_stable,
)
from ..domain.engine.modes.dynamic_boiler_v2 import evaluate_dynamic_boiler_v2
from ..domain import weather_advice as weather_logic
from ..domain.engine import backup as backup_logic
from ..domain.engine import pri_feedback as pri_feedback_logic
from ..domain.engine import boiler_probe as probe_logic
from ..domain.engine import runtime_rules as rules
from ..domain import health as health_logic
from ..domain import notifications as notify_logic
from ..domain import error_journal as journal_logic
from ..domain.engine import boiler_execution as exec_logic
from ..domain.tariff.tariff import distribution_period, is_offpeak, price_status, tariff_boundaries, tariff_period
from ..domain.pricing.economic_optimizer import (
    PricePoint,
    build_hphc_points,
    evaluate_market,
    extract_price_points,
    merge_price_points,
    recommend_flexible_load,
)
from ..domain.loads import machine_deferred as mdef
from ..domain.loads import machine_mode as mmode
from ..domain.loads.machines import MachineDefinition, machine_allowed, machine_definitions, schedule_boundaries
from ..domain.loads.machine_cycle import MachineCycleManager
from ..domain.loads.machine_learning import MachineLearningRecorder
from .energy_bus import EnergyBus
from .inverter_core import InverterCore, pri_mode_allowed
from ..domain.accounting import EnergyAccounting
from ..domain.accounting.series import ConsumptionSeries
from ..domain import daily_report as report_logic
from ..domain import foxy as foxy_logic
from ..domain.tariff.compare import compare_tariffs, window_bounds
from ..domain.tariff.grid_costs import GridCosts
from ..domain.tariff.valuation import billed_peak_kw, monthly_peak_kw
from ..domain.tariff.legacy import ACTIVE_TARIFF_ID, observed_tariff, tariff_from_settings
from ..domain.tariff.models import Tariff, TariffError
from ..trading.virtual_assets.ha import setup_virtual_assets
from ..domain.pricing.dynamic_scheduler import build_dynamic_schedule
from .migration import (
    MIGRATION_MODEL_VERSION,
    compatibility_tariff_regime,
    migrate_settings_v173,
)
from ..domain.tariff.tariff_model import (
    tariff_dimensions,
    final_client_price,
    hp_hc_final_prices,
    apply_final_price_components,
)
from ..domain.pricing.price_analyzer import analyze_price_curve
from ..domain.pricing import price_buffer
from ..domain.loads.flexible_load_planner import build_flexible_load_plan
from ..domain.loads.machine_duration import effective_cycle_duration
from ..domain.pricing.dynamic_planner import boiler_lane, build_dynamic_plan
from ..domain.pricing.bihoraire_planner import build_bihoraire_plan
from ..domain.engine.boiler_limits import reconcile_boiler_temperatures
from ..domain.tariff.price_units import normalize_price
from ..domain.engine import antilegionella as al_logic
from ..domain.pricing.boiler_plan import plan_boiler_hc
from ..trading.vpp import evaluate_trade, evaluate_v2h
from .. import visualisation

_LOGGER = logging.getLogger(__name__)
SERIES_SAVE_DELAY_S = 1800
PRICE_REFRESH_MIN_INTERVAL_S = 600
COMPARISON_REFRESH_S = 60

from ..domain.tariff.tariff_prices import (
    CONF_TARIFF_MONO_PRICE_SENSOR,
    TARIFF_SELECTOR_KEYS,
    apply_configured_tariff,
    scoped_config,
    tariff_updates_for,
)


class FoxCatEnergyCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Central sovereign EMS coordinator."""

    # MÉTHODE : FoxCatEnergyCoordinator.__init__ — méthode spéciale __init__
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self.config = dict(entry.data)
        self.config.update(entry.options)
        self.config = scoped_config(self.config)
        self._entry_options_snapshot: dict[str, Any] = {}
        self._store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        # Série au quart d'heure du comparateur de tarifs : stockage séparé,
        # écriture différée, afin de ne jamais alourdir la sauvegarde principale.
        self._series_store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.series")
        self._comparison_cache: tuple[datetime, dict[str, Any]] | None = None
        self._last_price_refresh: datetime | None = None
        self.machines: list[MachineDefinition] = machine_definitions(self.config)
        self.controllable_machines = [machine for machine in self.machines if machine.controllable]
        # FoxCat 1.5.0 : deux cœurs, communication immédiate par EnergyBus.
        self.energy_bus = EnergyBus()
        self.inverter_core = InverterCore()
        self.machine_cycle_manager = MachineCycleManager()
        # V1.6.152 : collecte passive des signatures machines. Cette couche ne
        # participe à aucune décision EMS/PRI et n'agit sur aucun équipement.
        self.machine_learning = MachineLearningRecorder()
        self.settings: dict[str, Any] = dict(DEFAULT_SETTINGS)
        self.core_state: dict[str, Any] = {
            "phase": PHASE_ACQUISITION,
            "ack": ACK_IDLE,
            "last_reason": "FoxCat Energy initialisé.",
            "pending_action": "NONE",
            "pending_delta": 0.0,
            "action_reference_grid": 0.0,
            "grid_expected": 0.0,
            "ack_error": 0.0,
            "t0": None,
            "last_frame": None,
            "last_action": None,
            "boiler_demand": BOILER_NONE,
            "boiler_origin": "AUCUNE",
            "boiler_user_override": "AUTO",
            "execution_status": "IDLE",
            "execution_command": "NONE",
            "execution_retries": 0,
            "execution_failure_reason": "",
            "execution_verify_failed_at": None,
            "fsm_status": "OK",
            "fsm_transition_count": 0,
            "fsm_last_transition_at": None,
            "fsm_last_transition": "INITIALISATION -> ACQUISITION",
            "bus_message_id": None,
            "last_frame_id": 0,
            "last_frame_received_at": None,
            "processed_frame_count": 0,
            "last_bus_decision_id": None,
        }
        self.pri_state: dict[str, Any] = {
            "current_level": 100,
            "target_level": 100,
            "code": "0000",
            "direction": "maintien",
            "ack_rrcr": "IDLE",
            "ack_inverter": "IDLE",
            "ack_grid": "IDLE",
            "ack_logo": "IDLE",
            "command_availability": pri_feedback_logic.AVAILABILITY_NOT_CONFIGURED,
            "feedback_code": None,
            "logo_online": None,
            "score_current": 0.0,
            "score_target": 0.0,
            "house_target_level": 100,
            "estimated_house_w": 0.0,
            "target_pv_w": 0.0,
            "predicted_import_w": 0.0,
            "predicted_export_w": 0.0,
            "last_reason": "PRI initialisé.",
            "frame_id": 0,
            "pending_frame_id": None,
            "pending_frame_serial": None,
            "pending_level": None,
            "pending_pv_before": None,
            "solar_state": "PV_UNKNOWN",
            "solar_potential_min_w": 0.0,
            "pv_limit_w": 4000.0,
            "pv_limit_error_w": 0.0,
            "guard_reason": "initialisation",
            "last_engine_run": None,
            "engine_run_count": 0,
            "decision_tick_count": 0,
            "last_decision_at": None,
            "last_frame_received_at": None,
            "processed_frame_count": 0,
            "actuator_status": "IDLE",
            "actuator_target_level": None,
            "actuator_last_error": "",
        }
        # FoxCat 1.5.5 : horloge réseau synchronisée sur un capteur physique.
        # Le capteur Smappee choisi donne la phase; un capteur de secours peut
        # prendre le relais. Le métronome ne dépend donc plus d'une variation
        # de valeur : les republications identiques restent des battements.
        primary_clock = (
            self.config.get(CONF_GRID_SIGNED_SENSOR)
            or self.config.get(CONF_METRONOME_SENSOR)
            or self.config.get(CONF_GRID_IMPORT_SENSOR)
        )
        fallback_clock = self.config.get(CONF_METRONOME_FALLBACK_SENSOR)
        if not fallback_clock and not self.config.get(CONF_GRID_SIGNED_SENSOR):
            fallback_clock = self.config.get(CONF_GRID_EXPORT_SENSOR)
        if fallback_clock == primary_clock:
            fallback_clock = None
        self.metronome_state: dict[str, Any] = {
            "status": "INITIALISATION",
            "source": "AUCUNE",
            "primary_entity": primary_clock,
            "fallback_entity": fallback_clock,
            "primary_last_report_at": None,
            "fallback_last_report_at": None,
            "last_pulse_at": None,
            "last_pulse_source": "AUCUNE",
            "pulse_count": 0,
            "primary_report_count": 0,
            "fallback_report_count": 0,
            "period_s": float(self.settings.get("metronome_period_s", 30.0)),
            "next_due_at": None,
            "last_reason": "Métronome réseau en attente de synchronisation.",
            "counter_date": dt_util.as_local(dt_util.now()).date().isoformat(),
            "last_daily_reset_at": None,
            "previous_day_pulse_count": 0,
            "previous_day_primary_report_count": 0,
            "previous_day_fallback_report_count": 0,
            "previous_day_frame_count": 0,
            "previous_day_message_count": 0,
        }
        self._metronome_lock = asyncio.Lock()
        self._metronome_pulse_lock = asyncio.Lock()
        self._frame_dispatch_lock = asyncio.Lock()
        self._metronome_last_seen_report: dict[str, datetime] = {}
        self.solar_forecast = SolarForecast()
        # Conseil météo : consultatif, jamais lu par un module de décision (sauf le report optionnel du boiler).
        self.weather_advice = weather_logic.WeatherAdvice()
        self.weather_journal: dict[str, dict[str, Any]] = {}
        self.weather_hold_state: dict[str, Any] = {"active": False, "reason": "Option météo désactivée."}
        self._weather_cache: tuple[list[weather_logic.HourPoint], bool, datetime] | None = None
        self.price_backup: dict[str, dict[str, float]] = {}
        # Coupure Internet : surveillance, mode Backup et état des prises avant la coupure.
        self.connectivity = backup_logic.ConnectivityMonitor()
        self.backup_state: dict[str, Any] = {"active": False, "handled": False, "since": None, "machines": {}}
        # Démarrage différé (prise toujours alimentée + programmateur) : un dictionnaire par machine,
        # ``{"pending", "reason", "since", "program", "released_at", "draft", ...}`` (voir machine_deferred.py).
        self.machine_deferred: dict[str, dict[str, Any]] = {}
        self._probe_running = False
        # Santé : alertes temporisées, notifications déjà envoyées.
        self.health_tracker = health_logic.AlertTracker()
        self.boiler_probe_guard = probe_logic.BoilerProbeGuard()
        self._health_notified: set[str] = set()
        self.notifications = notify_logic.NotificationJournal()
        # Journal des erreurs : un par moteur et un global (sauvegardé, borné).
        self.error_journal = journal_logic.ErrorJournal()
        self._health_titles: dict[str, tuple[str, str]] = {}
        self._journal_boiler_last: tuple[str, str] | None = None
        self._journal_boiler_open = False
        self._journal_pri_last_error = ""
        self._journal_dirty = False
        self._unsubs: list[Any] = []
        # V1.6.150 : les deux corps sont cadencés par la même publication réseau
        # mais ne partagent plus aucun verrou d'exécution.
        self._core_lock = asyncio.Lock()
        self._inverter_reduction_lock = asyncio.Lock()
        self._ems_action_lock = asyncio.Lock()
        self._inverter_action_lock = asyncio.Lock()
        self._pri_task: asyncio.Task | None = None
        self._pri_actuator_task: asyncio.Task | None = None
        self._pri_requested: dict[str, Any] | None = None
        self._boiler_command_task: asyncio.Task | None = None
        self._execution_task: asyncio.Task | None = None
        self._learning_save_task: asyncio.Task | None = None
        self._status_notification_task: asyncio.Task | None = None
        self._status_notification_last_signature: tuple[Any, ...] | None = None
        self._pv_below_since: datetime | None = None
        self._last_boiler_command_at: datetime | None = None
        self._high_load_since: datetime | None = None
        self._high_load_below_since: datetime | None = None
        self._frame_id = 0
        # Compteur interne monotone : ne doit jamais être remis à zéro à minuit,
        # car il protège la validation PRI N+1. _frame_id reste le numéro
        # journalier visible par l’utilisateur.
        self._frame_serial = 0
        self._high_load_high_frames = 0
        self._high_load_low_frames = 0
        self._sensor_reset_active = False
        self._valid_frames_after_reset = 0
        self._dynamic_plan_state: dict[str, str] = {}
        self._bihoraire_plan_state: dict[str, str] = {}
        self._price_unit_warned: set[str] = set()
        self._al_state: dict[str, Any] = al_logic.initial_state()
        self._al_last_done: str | None = None
        # Synchronisation plan ↔ prises : dernière signature vue et instant de la dernière réconciliation déclenchée.
        self._socket_plan_prev: dict[str, tuple[bool, bool, bool]] | None = None
        self._socket_sync_at: float = 0.0
        self.load_shed_state: dict[str, Any] = {
            "active": False,
            "reason": "Inactif",
            "triggered_at": None,
            "house_w": 0.0,
        }
        # Décalage de consigne chauffage : état en mémoire uniquement (repart à 0
        # au redémarrage, c'est voulu). FoxCat ne commande aucun thermostat.
        self._heating_boost_state = heating_logic.HeatingBoostState()
        # Décalage actuellement inclus dans les presets du thermostat. Écrit par
        # l'automatisation Home Assistant via l'entité number FoxCat, conservé
        # au redémarrage (contrairement au calcul, qui repart à 0).
        self.heating_applied_c: float = 0.0
        # Systèmes de chauffage (PAC) : un état de calcul par système (en mémoire)
        # et, pour les unités dont FoxCat règle la consigne, la consigne d'origine
        # (conservée au redémarrage pour pouvoir la restaurer).
        self._heating_system_states: dict[str, heating_logic.HeatingBoostState] = {}
        self.heating_setpoint_tracks: dict[str, dict[str, Any]] = {}
        self.heating_boost_view: dict[str, Any] = {
            "offset_c": 0.0,
            "steps": 0,
            "reason": "Fonction désactivée.",
            "surplus_w": None,
            "systems": {},
            "enabled": False,
            "computed_at": None,
            "computed_by": None,
        }
        self._heating_apply_task: asyncio.Task[Any] | None = None
        self.v2h_state: dict[str, Any] = {
            "active": False,
            "reason": "V2H désactivé",
            "target_power_w": 0.0,
            "thermal_interlock": False,
        }
        self.developer_simulation: dict[str, Any] = {
            "scenario": "AUCUN",
            "price_status": "INDISPONIBLE",
        }
        self._loaded_existing_state = False
        self.accounting = EnergyAccounting()
        self.series = ConsumptionSeries()
        # Bilan du soir : dernier envoi (affiché par un capteur) et jour déjà traité (anti-doublon).
        self.daily_report_last: dict[str, Any] = {}
        # Foxy : derniers échanges, en mémoire seulement (oubliés au redémarrage).
        self._foxy_history: list[tuple[str, str]] = []
        self._daily_report_last_day = ""
        self.virtual_assets = setup_virtual_assets({**self.config, **self.settings})

        super().__init__(
            hass,
            _LOGGER,
            name=f"FoxCat Energy {entry.entry_id}",
            update_interval=timedelta(seconds=30),
        )

    # MÉTHODE : FoxCatEnergyCoordinator.installation_name — Installation name
    @property
    def installation_name(self) -> str:
        return str(self.config.get(CONF_INSTALLATION_NAME) or self.entry.title or "FoxCat Energy")


    # MÉTHODE : FoxCatEnergyCoordinator._financial_status_view — Retourne un état financier court et stable pour l'utilisateur
    def _financial_status_view(self, data: dict[str, Any]) -> dict[str, str]:
        """Retourne un état financier court et stable pour l'utilisateur.

        Cet indicateur résume la décision économique déjà calculée. Il ne
        commande aucun équipement et ne publie rien sur Energy Bus.
        """
        decision = dict(data.get("economic", {}).get("decision", {}) or {})
        code = str(decision.get("code") or "INCONNU")
        mapping = {
            "COMPENSATION_MAX_PV": ("COMPENSATION", "Production libre — compensation active"),
            "ABSORBER_SURPLUS": ("EXPORT DÉFAVORABLE", "Autoconsommation prioritaire"),
            "EXPORTER_ET_REPORTER": ("EXPORT FAVORABLE", "Réinjection rémunératrice"),
            "AUTOCONSOMMER": ("FAVORABLE", "Autoconsommation économiquement préférable"),
            "PRIX_ACHAT_NEGATIF": ("TRÈS FAVORABLE", "Consommation réseau avantageuse"),
            "ATTENDRE_MEILLEUR_PRIX": ("ATTENDRE", "Meilleur prix attendu"),
            "CONSOMMER_MAINTENANT": ("FAVORABLE", "Prix actuel intéressant"),
            "CONSOMMER_HC": ("FAVORABLE", "Heures creuses actives"),
            "ATTENDRE_HC": ("ATTENDRE", "Heures creuses recommandées"),
            "HP_ACCEPTABLE": ("ACCEPTABLE", "Consommation possible si nécessaire"),
            "PRIX_INDISPONIBLE": ("INDÉTERMINÉ", "Tarif indisponible"),
            "DESACTIVE": ("NON ÉVALUÉ", "Optimisation économique désactivée"),
        }
        status, detail = mapping.get(code, ("INFORMATION", str(decision.get("label") or code)))
        return {"status": status, "detail": detail, "code": code}

    # MÉTHODE : FoxCatEnergyCoordinator._status_notification_signature — Empreinte des seules informations utiles à la notification persistante.
    def _status_notification_signature(self, data: dict[str, Any]) -> tuple[Any, ...]:
        """Empreinte des seules informations utiles à la notification persistante."""
        summary = data.get("status_summary", {})
        prices = data.get("prices", {})
        accounting = data.get("accounting", {}).get("today", {})
        return (
            summary.get("mode"),
            summary.get("network_policy"),
            summary.get("financial_status"),
            summary.get("economic_decision"),
            prices.get("regime"),
            prices.get("period"),
            round(float(prices.get("active_buy") or 0.0), 4),
            round(float(prices.get("export_value") or 0.0), 4),
            round(float(accounting.get("net_grid_cost_eur") or 0.0), 2),
        )

    # MÉTHODE : FoxCatEnergyCoordinator.async_refresh_persistent_status_notification — Crée ou remplace le résumé EMS persistant sans générer de doublons.
    async def async_refresh_persistent_status_notification(
        self, data: dict[str, Any] | None = None, *, force: bool = False
    ) -> None:
        """Crée ou remplace le résumé EMS persistant sans générer de doublons."""
        notification_id = f"foxcat_energy_status_{self.entry.entry_id}"
        if not bool(self.settings.get("persistent_status_notification_enabled", True)):
            persistent_notification.async_dismiss(self.hass, notification_id)
            self._status_notification_last_signature = None
            return

        payload = data or self.data or self._build_data()
        signature = self._status_notification_signature(payload)
        if not force and signature == self._status_notification_last_signature:
            return

        self._status_notification_last_signature = signature
        summary = payload.get("status_summary", {})
        prices = payload.get("prices", {})
        accounting = payload.get("accounting", {}).get("today", {})
        mode = str(summary.get("mode") or "Indisponible")
        policy = str(summary.get("network_policy") or "Indisponible")
        financial = str(summary.get("financial_status") or "Indéterminé")
        decision = str(summary.get("economic_decision") or "Indisponible")
        regime = str(prices.get("regime") or "Indisponible")
        period = str(prices.get("period") or "—")
        buy = prices.get("active_buy")
        export_value = prices.get("export_value")
        net_cost = float(accounting.get("net_grid_cost_eur") or 0.0)

        # MÉTHODE : FoxCatEnergyCoordinator.euro_kwh — Euro kwh
        def euro_kwh(value: Any) -> str:
            try:
                return f"{float(value):.3f} €/kWh"
            except (TypeError, ValueError):
                return "Indisponible"

        message = (
            f"**Mode EMS :** {mode}\n\n"
            f"**Politique réseau :** {policy}\n\n"
            f"**État financier :** {financial}\n\n"
            f"**Décision économique :** {decision}\n\n"
            f"**Tarification :** {regime} — {period}\n\n"
            f"**Prix d'achat :** {euro_kwh(buy)}\n\n"
            f"**Valeur de réinjection :** {euro_kwh(export_value)}\n\n"
            f"**Coût net aujourd'hui :** {net_cost:.2f} €"
        )
        persistent_notification.async_create(
            self.hass,
            message,
            title=f"⚡ {self.installation_name} — Statut EMS",
            notification_id=notification_id,
        )

    # MÉTHODE : FoxCatEnergyCoordinator.async_set_updated_data — Met à jour les entités puis synchronise le résumé persistant.
    @callback
    def async_set_updated_data(self, data: dict[str, Any]) -> None:
        """Met à jour les entités puis synchronise le résumé persistant."""
        # Ajout du résumé financier avant publication afin que le capteur, le
        # dashboard et la notification lisent exactement la même information.
        financial = self._financial_status_view(data)
        data.setdefault("status_summary", {})
        data["status_summary"].update(
            {
                "mode": data.get("settings", {}).get("mode", MODE_ECO),
                "network_policy": data.get("settings", {}).get("network_policy", NETWORK_POLICY_COMPENSATION),
                "financial_status": financial["status"],
                "financial_detail": financial["detail"],
                "financial_code": financial["code"],
                "economic_decision": data.get("economic", {}).get("decision", {}).get("label", "Indisponible"),
            }
        )
        super().async_set_updated_data(data)
        self._sync_health_notifications(data.get("health"))
        try:
            self._sync_journal_notifications(data)
        except Exception:  # pragma: no cover - une notification ne doit jamais gêner la régulation
            _LOGGER.warning("Notifications FoxCat ignorées pour ce cycle.", exc_info=True)
        if not bool(self.settings.get("persistent_status_notification_enabled", True)):
            return
        signature = self._status_notification_signature(data)
        if signature == self._status_notification_last_signature:
            return
        if self._status_notification_task and not self._status_notification_task.done():
            self._status_notification_task.cancel()
        self._status_notification_task = self.hass.async_create_task(
            self.async_refresh_persistent_status_notification(data)
        )

    # MÉTHODE : FoxCatEnergyCoordinator._sync_journal_notifications — Journal : prix, mise à jour, alertes
    def _sync_journal_notifications(self, data: dict[str, Any]) -> None:
        """Ajoute les nouveautés au journal, puis les envoie au téléphone si demandé. Aucune commande d'appareil."""
        at = dt_util.now().isoformat(timespec="minutes")
        journal = self.notifications
        added: list[dict[str, Any]] = []
        before = (dict(journal.price_references), journal.update_seen, set(journal.alerts_seen))
        prices = data.get("prices") or {}
        # Contrat dynamique : le prix change chaque heure, ce n'est pas un changement de grille.
        structure = prices.get("tariff_structure")
        if (
            self.settings.get("notify_price_change_enabled", True)
            and not prices.get("dynamic_compatible")
            and structure in {TARIFF_STRUCTURE_TOU, TARIFF_STRUCTURE_SIMPLE}
        ):
            grid = (
                {"Heures pleines": prices.get("hp_price"), "Heures creuses": prices.get("hc_price")}
                if structure == TARIFF_STRUCTURE_TOU
                else {"Prix du kWh": prices.get("active_buy")}
            )
            if item := journal.check_prices(grid, at, str(prices.get("distribution_period"))):
                added.append(item)
        if self.settings.get("notify_update_enabled", True):
            for state in self.hass.states.async_all("update"):
                title = f"{state.entity_id} {state.attributes.get('title', '')}".lower()
                if "foxcat" in title and state.state == "on":
                    if item := journal.check_update(
                        state.attributes.get("installed_version"), state.attributes.get("latest_version"), at
                    ):
                        added.append(item)
        if self.settings.get("notify_health_enabled", True) and self.settings.get("health_alerts_enabled", True):
            added.extend(journal.check_alerts((data.get("health") or {}).get("alerts", []), at))
        if added or before != (journal.price_references, journal.update_seen, journal.alerts_seen):
            self.hass.async_create_task(self._async_save())
        if added and self.settings.get("notifications_push_enabled", False):
            self.hass.async_create_task(self._async_push_notifications(added))

    # MÉTHODE : FoxCatEnergyCoordinator._async_push_notifications — Envoi sur le téléphone
    async def _async_push_notifications(self, items: list[dict[str, Any]]) -> None:
        target = report_logic.normalize_notify_service(self.config.get(CONF_DAILY_REPORT_NOTIFY))
        if not target or not self.hass.services.has_service(target[0], target[1]):
            return
        for item in items:
            try:
                await self.hass.services.async_call(
                    target[0], target[1],
                    {"title": f"{self.installation_name} — {item['titre']}", "message": item["message"],
                     "data": {"tag": f"foxcat_{item['type']}_{item['id']}"}},
                    blocking=True,
                )
            except Exception:
                _LOGGER.warning("Notification FoxCat non envoyée au téléphone.", exc_info=True)

    # MÉTHODE : FoxCatEnergyCoordinator.async_mark_notifications_read — Tout marquer comme lu
    async def async_mark_notifications_read(self) -> None:
        self.notifications.mark_all_read()
        await self._async_save()
        self.async_update_listeners()

    # MÉTHODE : FoxCatEnergyCoordinator.async_initialize — traitement asynchrone : initialize
    async def async_initialize(self) -> None:
        stored = await self._store.async_load()
        try:
            self.series.restore(await self._series_store.async_load())
        except Exception:  # pragma: no cover - la série ne doit jamais bloquer le démarrage
            _LOGGER.warning("Série de consommation illisible : elle repart à vide.", exc_info=True)
            self.series.restore(None)
        self._migration_notes = []
        if isinstance(stored, dict):
            raw = dict(stored.get("settings", {}) or {})
            if raw.get("configuration_model_version") != MIGRATION_MODEL_VERSION:
                raw, self._migration_notes = migrate_settings_v173(raw)
            self.settings.update(raw)
            option_settings = self._entry_option_settings()
            for key in (CONF_MAIN_BREAKER_CURRENT_A, CONF_MAIN_BREAKER_VOLTAGE_V):
                if key not in raw and key not in option_settings and key in self.config:
                    self.settings[key] = self.config[key]
            if stored.get("entry_option_settings") != option_settings:
                self.settings.update(option_settings)
            self._entry_options_snapshot = option_settings
            reconcile_boiler_temperatures(self.settings)
            self.accounting.restore(stored.get("accounting"))
            self._al_last_done = stored.get("antilegionella_last_done_at") or None
            self.virtual_assets.reconfigure({**self.config, **self.settings})
            self.virtual_assets.restore_state(stored.get("virtual_assets"))
            self.machine_learning.restore(stored.get("machine_learning"))
            self.heating_applied_c = heating_logic.clamp_applied(stored.get("heating_applied_c"))
            self.heating_setpoint_tracks = {
                str(entity_id): track
                for entity_id, raw in (stored.get("heating_setpoint_tracks") or {}).items()
                if (track := heating_systems_logic.clean_track(raw)) is not None
            }
            price_backup = stored.get("price_backup", {})
            self.price_backup = (
                {
                    key: dict(points)
                    for key, points in price_backup.items()
                    if key in {"import", "export"} and isinstance(points, dict)
                }
                if isinstance(price_backup, dict)
                else {}
            )
            self.connectivity.restore(stored.get("connectivity"))
            saved_backup = stored.get("backup_state")
            if isinstance(saved_backup, dict):
                self.backup_state = {
                    "active": bool(saved_backup.get("active")),
                    "handled": bool(saved_backup.get("handled")),
                    "since": saved_backup.get("since"),
                    "machines": backup_logic.capture_socket_states(saved_backup.get("machines") or {}),
                }
            saved_deferred = stored.get("machine_deferred")
            if isinstance(saved_deferred, dict):
                self.machine_deferred = {
                    str(mid): dict(entry) for mid, entry in saved_deferred.items() if isinstance(entry, dict)
                }
            sf = stored.get("solar_forecast")
            if isinstance(sf, dict):
                self.solar_forecast = SolarForecast(**{k: sf.get(k, getattr(SolarForecast(), k)) for k in SolarForecast.__dataclass_fields__})
            self.error_journal.restore(stored.get("error_journal"))
            self.notifications.restore(stored.get("notifications"))
            journal = stored.get("weather_journal")
            if isinstance(journal, dict):
                self.weather_journal = {
                    str(day): dict(entry) for day, entry in journal.items() if isinstance(entry, dict)
                }
            self._loaded_existing_state = True
        else:
            self._migrate_legacy_defaults()
            self.settings.update(
                {
                    key: value
                    for key, value in self.entry.data.items()
                    if key in self.settings
                }
            )
            self.settings.update(
                {
                    key: value
                    for key, value in self.entry.options.items()
                    if key in self.settings
                }
            )
            apply_configured_tariff(self.settings, self.config)
            self._entry_options_snapshot = self._entry_option_settings()

        self.settings["tariff_regime"] = {
            "Bi-horaire HP/HC": TARIFF_TOU,
            "Simple": TARIFF_MONO,
        }.get(str(self.settings.get("tariff_regime")), self.settings.get("tariff_regime"))

        # Les plages tarifaires sont des options de configuration. Elles sont
        # recopiées dans le contexte de stratégie à chaque chargement, sans
        # écraser les autres réglages persistants.
        for key in TIME_SETTING_KEYS:
            if key in self.config and self.config.get(key) not in (None, ""):
                self.settings[key] = str(self.config[key])
        for key in (CONF_TARIFF_FIXED_INJECTION_PRICE,):
            if key in self.config and self.config.get(key) not in (None, ""):
                try:
                    self.settings[key] = float(self.config[key])
                except (TypeError, ValueError):
                    pass

        # V1.3 : chaque machine extensible possède son propre interrupteur de gestion.
        # Les trois clés historiques restent utilisées pour les appareils migrés.
        for machine in self.controllable_machines:
            self.settings.setdefault(machine.setting_key, machine.automatic_default)
        self._normalize_machine_modes()

        self.settings["mode"] = MODE_ALIASES.get(str(self.settings.get("mode")), str(self.settings.get("mode")))
        self.metronome_state["period_s"] = float(self.settings.get("metronome_period_s", 30.0))
        await self._async_save()
        self._register_listeners()
        await self.async_config_entry_first_refresh()
        self.hass.async_create_task(self.async_refresh_weather(force=True))

        if bool(self.settings.get("regulation_active")):
            # Power-cut/startup fail-safe: release inverter to 100% before regulation resumes.
            await self.async_release_pri_100("Démarrage Home Assistant : fail-safe onduleur 100 %.")
            await self.async_reconcile_machines()

    # MÉTHODE : FoxCatEnergyCoordinator.async_shutdown — traitement asynchrone : shutdown
    async def async_shutdown(self) -> None:
        for unsub in self._unsubs:
            try:
                unsub()
            except Exception:  # pragma: no cover - defensive
                pass
        self._unsubs.clear()
        if self._pri_task and not self._pri_task.done():
            self._pri_task.cancel()
        if self._pri_actuator_task and not self._pri_actuator_task.done():
            self._pri_actuator_task.cancel()
        if self._boiler_command_task and not self._boiler_command_task.done():
            self._boiler_command_task.cancel()
        if self._execution_task and not self._execution_task.done():
            self._execution_task.cancel()
        if self._status_notification_task and not self._status_notification_task.done():
            self._status_notification_task.cancel()
        await self._async_save()
        await self._series_store.async_save(self.series.dump())

    # MÉTHODE : FoxCatEnergyCoordinator._migrate_legacy_defaults — Migrate legacy defaults
    def _migrate_legacy_defaults(self) -> None:
        for key, entity_id in LEGACY_SETTING_MAP.items():
            state = self.hass.states.get(entity_id)
            if state and state.state not in {"unknown", "unavailable", "none", ""}:
                try:
                    self.settings[key] = float(state.state)
                except (TypeError, ValueError):
                    pass
        for key, entity_id in LEGACY_SWITCH_MAP.items():
            state = self.hass.states.get(entity_id)
            if state:
                self.settings[key] = state.state == STATE_ON
        mode = self.hass.states.get(LEGACY_MODE_ENTITY)
        if mode:
            self.settings["mode"] = MODE_ALIASES.get(mode.state, mode.state)

    # MÉTHODE : FoxCatEnergyCoordinator._entry_option_settings — Entry option settings
    def _entry_option_settings(self) -> dict[str, Any]:
        return {
            key: value
            for key, value in self.entry.options.items()
            if key in self.settings or key in OPTION_EXTRA_SETTING_KEYS
        }

    # MÉTHODE : FoxCatEnergyCoordinator._async_save — Initialisation save
    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "settings": self.settings,
                "antilegionella_last_done_at": self._al_last_done,
                "entry_option_settings": self._entry_options_snapshot,
                "accounting": self.accounting.dump(),
                "virtual_assets": self.virtual_assets.dump_state(),
                "machine_learning": self.machine_learning.dump(),
                "price_backup": self.price_backup,
                "connectivity": self.connectivity.dump(),
                "backup_state": self.backup_state,
                "machine_deferred": self.machine_deferred,
                "heating_applied_c": self.heating_applied_c,
                "heating_setpoint_tracks": self.heating_setpoint_tracks,
                "weather_journal": self.weather_journal,
                "error_journal": self.error_journal.dump(),
                "notifications": self.notifications.dump(),
                "solar_forecast": {
                    "available": self.solar_forecast.available,
                    "start": self.solar_forecast.start,
                    "end": self.solar_forecast.end,
                    "confidence": self.solar_forecast.confidence,
                    "potential": self.solar_forecast.potential,
                    "trend": self.solar_forecast.trend,
                    "reason": self.solar_forecast.reason,
                    "raw": self.solar_forecast.raw,
                },
            }
        )

    # MÉTHODE : FoxCatEnergyCoordinator._register_listeners — Register listeners
    def _register_listeners(self) -> None:
        # FoxCat 1.5.5 : métronome réseau interne.
        #
        # Le capteur choisi (Smappee consommation réseau recommandé) fournit le
        # battement physique. Sur les versions HA qui exposent state_reported,
        # une republication de la même valeur est elle aussi reconnue. Sinon le
        # watchdog se resynchronise sur State.last_reported/last_updated.
        clock_entities = list(dict.fromkeys(
            eid for eid in [
                self.metronome_state.get("primary_entity"),
                self.metronome_state.get("fallback_entity"),
            ] if eid
        ))
        if clock_entities:
            track_report = getattr(event_helper, "async_track_state_report_event", None)
            if callable(track_report):
                try:
                    self._unsubs.append(
                        track_report(self.hass, clock_entities, self._on_metronome_report)
                    )
                except (TypeError, AttributeError):
                    # Compatibilité HA : state_changed + watchdog metadata.
                    self._unsubs.append(
                        async_track_state_change_event(self.hass, clock_entities, self._on_metronome_report)
                    )
            else:
                self._unsubs.append(
                    async_track_state_change_event(self.hass, clock_entities, self._on_metronome_report)
                )

        # Le watchdog n'est pas une seconde horloge de décision : il observe
        # les timestamps de publication, active le fallback et crée un battement
        # interne uniquement lorsque le capteur physique n'a pas produit
        # d'événement exploitable mais reste frais.
        self._unsubs.append(
            async_track_time_interval(
                self.hass,
                self._on_metronome_watchdog,
                timedelta(seconds=2),
            )
        )

        # A-34 : la surveillance du cœur (phase invalide, ACK inter-corps expirés, trame trop ancienne)
        # a sa propre minuterie : le rafraîchissement de 30 s est repoussé par chaque publication.
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_core_watchdog, timedelta(seconds=15))
        )

        # Modes des machines : retour automatique du mode Manuel après 24 h, coupure des prises en mode Arrêt.
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_machine_mode_check, timedelta(minutes=1))
        )

        # Coupure Internet : un sondage toutes les 30 s, avec anti-rebond.
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_connectivity_probe, timedelta(seconds=30))
        )

        # V1.6.1-101 : les compteurs visibles repartent chaque jour à zéro.
        # Le reset est purement journalier/diagnostic : les séquences techniques
        # internes utilisées pour les ACK N+1 restent monotones.
        self._unsubs.append(
            async_track_time_change(
                self.hass,
                self._on_daily_counter_reset,
                hour=0,
                minute=0,
                second=0,
            )
        )

        # Les changements import/export restent de la télémétrie immédiate.
        # Quand le métronome est actif, ils ne créent jamais une seconde marche PRI.
        grid_entities = list(dict.fromkeys(
            eid for eid in [
                self.config.get(CONF_GRID_SIGNED_SENSOR),
                self.config.get(CONF_GRID_EXPORT_SENSOR),
                self.config.get(CONF_GRID_IMPORT_SENSOR),
                self.config.get(CONF_GRID_LEGACY_SENSOR),
            ] if eid
        ))
        if grid_entities:
            self._unsubs.append(
                async_track_state_change_event(self.hass, grid_entities, self._on_grid_event)
            )

        machine_cycle_entities = [m.cycle_entity for m in self.controllable_machines if m.cycle_entity]
        safety_entities = [x for x in [
            self.config.get(CONF_BOILER_TEMP_SENSOR),
            self.config.get(CONF_BOILER_RESISTANCE_TEMP_SENSOR),
            self.config.get(CONF_BOILER_BINARY),
            self.config.get(CONF_BOILER_POWER_SENSOR),
            *machine_cycle_entities,
        ] if x]
        if safety_entities:
            self._unsubs.append(async_track_state_change_event(self.hass, safety_entities, self._on_safety_event))

        # V1.6.152 : télémétrie passive des prises machines. Les événements
        # alimentent uniquement l'historique d'apprentissage et ne cadencent
        # ni EMS Core ni Onduleur Core.
        machine_telemetry_entities = list(dict.fromkeys(
            entity_id
            for machine in self.controllable_machines
            for entity_id in (
                machine.switch_entity, machine.power_sensor,
                machine.current_sensor, machine.voltage_sensor,
            )
            if entity_id
        ))
        if machine_telemetry_entities:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, machine_telemetry_entities, self._on_machine_telemetry_event
                )
            )

        pv = self.config.get(CONF_PV_SENSOR)
        if pv:
            self._unsubs.append(async_track_state_change_event(self.hass, [pv], self._on_pv_event))

        price_entities = [
            eid
            for eid in [
                self.config.get(CONF_PRICE_CURRENT),
                self.config.get(CONF_PRICE_NEXT),
                self.config.get(CONF_PRICE_INJECTION),
                self.config.get(CONF_PRICE_MIN_TODAY),
                self.config.get(CONF_PRICE_MAX_TODAY),
                self.config.get(CONF_PRICE_AVG_TODAY),
                self.config.get(CONF_TARIFF_HP_PRICE_SENSOR),
                self.config.get(CONF_TARIFF_HC_PRICE_SENSOR),
                self.config.get(CONF_TARIFF_FIXED_INJECTION_PRICE_SENSOR),
            ]
            if eid
        ]
        if price_entities:
            self._unsubs.append(async_track_state_change_event(self.hass, price_entities, self._on_price_event))

        # V1.6.153 : les séries de prix futurs alimentent uniquement le
        # comparateur économique. Elles ne créent aucune trame EMS/PRI et ne
        # publient rien sur Energy Bus.
        publication_entity = self.config.get(CONF_PRICE_PUBLICATION_ENTITY)
        if publication_entity:
            self._unsubs.append(
                async_track_state_change_event(self.hass, [publication_entity], self._on_price_publication)
            )
        economic_price_entities = [
            eid for eid in [
                self.config.get(CONF_PRICE_FORECAST_IMPORT),
                self.config.get(CONF_PRICE_FORECAST_EXPORT),
                self.config.get(CONF_PRICE_TOMORROW_AVAILABLE),
            ] if eid and eid not in price_entities
        ]
        if economic_price_entities:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, economic_price_entities, self._on_economic_price_event
                )
            )

        # Les bornes HP/HC sont configurables. Chaque transition force une
        # nouvelle acquisition pour éviter une décision sur l'ancien tarif.
        for hour, minute in sorted(tariff_boundaries(self.settings)):
            self._unsubs.append(async_track_time_change(self.hass, self._on_tariff_boundary, hour=hour, minute=minute, second=0))

        # Machine socket schedule reconciliation aux bornes configurées.
        # Les doublons sont fusionnés afin de ne créer qu'un listener par heure.
        for hour, minute in sorted(self._machine_schedule_boundaries()):
            self._unsubs.append(async_track_time_change(self.hass, self._on_machine_schedule, hour=hour, minute=minute, second=0))

        # Conseil météo : lecture de la prévision toutes les 15 min, règlement du journal avant minuit.
        self._unsubs.append(async_track_time_interval(self.hass, self._on_weather_refresh, timedelta(minutes=15)))
        self._unsubs.append(async_track_time_change(self.hass, self._on_weather_settle, hour=23, minute=57, second=0))

        # Bilan du soir : un tick par minute compare l'heure réglée, donc un changement d'heure s'applique sans réabonnement.
        self._unsubs.append(async_track_time_change(self.hass, self._on_daily_report_tick, second=0))

        # IA prédictive schedule.
        for hour, minute, label in (
            (7, 0, "STRATÉGIE JOUR - TRANSITION HP 07:00"),
            (10, 30, "CONFIRMATION SOLAIRE 10:30"),
            (11, 0, "RÉÉVALUATION - TRANSITION HC 11:00"),
            (15, 0, "FAILSAFE THERMIQUE - 15:00 AVANT FIN HC"),
            (17, 0, "RÉÉVALUATION - TRANSITION HP 17:00"),
            (22, 0, "RÉÉVALUATION - TRANSITION HC NUIT 22:00"),
        ):
            self._unsubs.append(async_track_time_change(self.hass, lambda now, lbl=label: self.hass.async_create_task(self.async_analyze_solar(lbl)), hour=hour, minute=minute, second=0))

    # MÉTHODE : FoxCatEnergyCoordinator._on_house_event — Compatibilité interne : une variation maison ne cadence plus le CORE.
    @callback
    def _on_house_event(self, event: Event) -> None:
        """Compatibilité interne : une variation maison ne cadence plus le CORE."""
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._state_report_at — Retourne le dernier instant de publication réel connu d'une entité.
    @staticmethod
    def _state_report_at(state: Any) -> datetime | None:
        """Retourne le dernier instant de publication réel connu d'une entité."""
        if state is None:
            return None
        reported = getattr(state, "last_reported", None)
        if isinstance(reported, datetime):
            return reported
        updated = getattr(state, "last_updated", None)
        return updated if isinstance(updated, datetime) else None

    # MÉTHODE : FoxCatEnergyCoordinator._metronome_entity_fresh — Metronome entity fresh
    def _metronome_entity_fresh(self, entity_id: str | None, now: datetime, timeout_s: float) -> bool:
        if not entity_id:
            return False
        state = self.hass.states.get(entity_id)
        if state is None or state.state in {"unknown", "unavailable", "none", ""}:
            return False
        reported_at = self._state_report_at(state)
        if not isinstance(reported_at, datetime):
            return False
        return (now - reported_at).total_seconds() <= timeout_s

    # MÉTHODE : FoxCatEnergyCoordinator._on_daily_counter_reset — Déclenche le reset journalier des compteurs visibles à minuit.
    @callback
    def _on_daily_counter_reset(self, now: datetime) -> None:
        """Déclenche le reset journalier des compteurs visibles à minuit."""
        self.hass.async_create_task(self._async_daily_counter_reset(now))

    # MÉTHODE : FoxCatEnergyCoordinator._async_daily_counter_reset — Réinitialise les séquences journalières sans casser les ACK internes.
    async def _async_daily_counter_reset(self, now: datetime) -> None:
        """Réinitialise les séquences journalières sans casser les ACK internes."""
        local_now = dt_util.as_local(now)
        today = local_now.date().isoformat()
        previous_date = str(self.metronome_state.get("counter_date") or "")
        if previous_date == today:
            return

        previous_pulses = int(self.metronome_state.get("pulse_count", 0))
        previous_primary = int(self.metronome_state.get("primary_report_count", 0))
        previous_fallback = int(self.metronome_state.get("fallback_report_count", 0))
        previous_frames = int(self._frame_id)
        bus_summary = self.energy_bus.reset_daily_counters(local_now)

        self.metronome_state.update({
            "counter_date": today,
            "last_daily_reset_at": local_now,
            "previous_day_pulse_count": previous_pulses,
            "previous_day_primary_report_count": previous_primary,
            "previous_day_fallback_report_count": previous_fallback,
            "previous_day_frame_count": previous_frames,
            "previous_day_message_count": int(bus_summary.get("previous_day_message_count", 0)),
            "pulse_count": 0,
            "primary_report_count": 0,
            "fallback_report_count": 0,
            "last_reason": (
                "Métronome : reset journalier à minuit — "
                f"{previous_pulses} battement(s), {previous_frames} trame(s), "
                f"{int(bus_summary.get('previous_day_message_count', 0))} message(s) archivés."
            ),
        })
        self._frame_id = 0
        self.pri_state["frame_id"] = 0
        self.core_state["bus_message_id"] = None
        self.async_set_updated_data(self._build_data())
        await self._async_save()

    # MÉTHODE : FoxCatEnergyCoordinator._on_metronome_report — Capture un heartbeat du capteur principal ou de secours.
    @callback
    def _on_metronome_report(self, event: Event) -> None:
        """Capture un heartbeat du capteur principal ou de secours."""
        entity_id = str(event.data.get("entity_id", ""))
        if not entity_id:
            return
        state = event.data.get("new_state") or self.hass.states.get(entity_id)
        reported_at = self._state_report_at(state) or dt_util.now()
        self.hass.async_create_task(
            self._async_metronome_report(entity_id, reported_at, "event")
        )

    # MÉTHODE : FoxCatEnergyCoordinator._on_core_watchdog — Minuterie dédiée à la surveillance du cœur (A-34)
    @callback
    def _on_core_watchdog(self, now: datetime) -> None:
        self.hass.async_create_task(self._async_core_watchdog())

    # MÉTHODE : FoxCatEnergyCoordinator._async_core_watchdog — Surveillance du cœur, sans dépendre du rafraîchissement
    async def _async_core_watchdog(self) -> None:
        try:
            await self._watchdog()
            self._expire_boiler_override()
            await self._stop_forced_heating_at_setpoint(self.snapshot())
        except Exception:  # pragma: no cover - ne jamais laisser la minuterie s'arrêter
            _LOGGER.exception("FoxCat core watchdog error")

    # MÉTHODE : FoxCatEnergyCoordinator._expire_boiler_override — Rend la main à l'EMS après une commande forcée trop longue (A-13)
    def _expire_boiler_override(self) -> None:
        state = str(self.core_state.get("boiler_user_override", "AUTO"))
        if state == "AUTO":
            return
        since = self.core_state.get("boiler_override_since")
        if not isinstance(since, datetime):
            self.core_state["boiler_override_since"] = dt_util.now()
            return
        if rules.override_expired(since, dt_util.now(), self.settings.get("boiler_override_max_h")):
            self.core_state["boiler_user_override"] = "AUTO"
            self.core_state["boiler_override_since"] = None
            self.reset_core(f"Commande forcée du boiler ({state}) expirée : retour à l'EMS automatique.")

    # MÉTHODE : FoxCatEnergyCoordinator._forced_heating_done — Marche forcée : la consigne confort est-elle atteinte ?
    def _forced_heating_done(self, override: str, snapshot: EnergySnapshot) -> bool:
        probe_id = self.config.get(CONF_BOILER_TEMP_SENSOR)
        return rules.forced_heating_done(
            override,
            snapshot.boiler_temp_c,
            self.settings.get("boiler_temp_normal_c"),
            probe_ok=bool(probe_id) and self._numeric_valid(probe_id) and not self._boiler_probe_blocked(),
        )

    # MÉTHODE : FoxCatEnergyCoordinator._stop_forced_heating_at_setpoint — Arrête la marche forcée à la consigne et rend la main à l'EMS
    async def _stop_forced_heating_at_setpoint(self, snapshot: EnergySnapshot) -> bool:
        """Appelée à chaque trame et par la minuterie de 15 s (donc aussi régulation coupée)."""
        if not self._forced_heating_done(str(self.core_state.get("boiler_user_override", "AUTO")), snapshot):
            return False
        self.core_state["boiler_user_override"] = "AUTO"
        self.core_state["boiler_override_since"] = None
        setpoint = float(self.settings["boiler_temp_normal_c"])
        reason = (
            f"Marche forcée terminée : consigne {setpoint:.1f} °C atteinte "
            f"({snapshot.boiler_temp_c:.1f} °C), retour à l'EMS automatique."
        )
        self.reset_core(reason)
        # Thermostat laissé en chauffe : il est coupé même si la résistance ne tire rien à cet instant.
        climate_id = self.config.get(CONF_BOILER_CLIMATE)
        climate = self.hass.states.get(climate_id) if climate_id else None
        if snapshot.boiler_on or (climate is not None and climate.state == "heat"):
            await self.async_command_boiler(BOILER_STOP, reason, "UTILISATEUR")
        self.async_set_updated_data(self._build_data())
        return True

    # MÉTHODE : FoxCatEnergyCoordinator._on_metronome_watchdog — On metronome watchdog
    @callback
    def _on_metronome_watchdog(self, now: datetime) -> None:
        self.hass.async_create_task(self._async_metronome_watchdog(now))

    # MÉTHODE : FoxCatEnergyCoordinator._async_metronome_watchdog — Surveille la fraîcheur, détecte les republications et gère le fallback.
    async def _async_metronome_watchdog(self, now: datetime) -> None:
        """Surveille la fraîcheur, détecte les republications et gère le fallback."""
        local_today = dt_util.as_local(now).date().isoformat()
        if str(self.metronome_state.get("counter_date") or "") != local_today:
            await self._async_daily_counter_reset(now)

        expired_frames = self.energy_bus.expire_frames(now=now, timeout_s=10.0)
        if expired_frames:
            self.metronome_state["last_reason"] = (
                "Watchdog : trame(s) non clôturée(s) détectée(s) et marquée(s) TIMEOUT : "
                + ", ".join(f"{fid}/{core}" for fid, core in expired_frames)
            )

        primary = str(self.metronome_state.get("primary_entity") or "")
        fallback = str(self.metronome_state.get("fallback_entity") or "")

        # last_reported évolue même quand la valeur numérique ne change pas sur
        # les versions HA récentes. Cela ferme précisément le cas 100 -> 90 puis
        # blocage sur une réinjection stable.
        for entity_id in (primary, fallback):
            if not entity_id:
                continue
            state = self.hass.states.get(entity_id)
            reported_at = self._state_report_at(state)
            if not isinstance(reported_at, datetime):
                continue
            previous = self._metronome_last_seen_report.get(entity_id)
            if previous is None or reported_at > previous:
                await self._async_metronome_report(entity_id, reported_at, "watchdog")

        period = max(float(self.settings.get("metronome_period_s", 30.0)), 10.0)
        primary_timeout = max(float(self.settings.get("metronome_primary_timeout_s", 45.0)), period)
        fallback_timeout = max(float(self.settings.get("metronome_fallback_timeout_s", 90.0)), primary_timeout)
        primary_fresh = self._metronome_entity_fresh(primary, now, primary_timeout)
        fallback_fresh = self._metronome_entity_fresh(fallback, now, fallback_timeout)

        if not primary_fresh and fallback_fresh:
            self.metronome_state["status"] = "FALLBACK"
            self.metronome_state["source"] = "SECOURS"
            self.metronome_state["last_reason"] = (
                "Capteur principal muet : fallback armé. Seule une publication réelle "
                "du capteur de secours déclenche une nouvelle trame."
            )
            return

        if primary_fresh:
            self.metronome_state["status"] = "SYNCHRONISE"
            self.metronome_state["source"] = "PRINCIPAL"
            self.metronome_state["last_reason"] = (
                "Source principale fraîche : Watchdog actif, aucune trame synthétique."
            )
            return

        # Aucun capteur frais : on gèle les décisions plutôt que d'utiliser
        # aveuglément des données réseau anciennes.
        self.metronome_state["status"] = "PERDU"
        self.metronome_state["source"] = "AUCUNE"
        self.metronome_state["last_reason"] = "Principal et secours périmés : aucune publication réseau, EMS/PRI gelés par sécurité."
        self.pri_state["guard_reason"] = "metronome_perdu"
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._async_metronome_report — Traite chaque publication physique comme une trame réseau souveraine
    async def _async_metronome_report(self, entity_id: str, reported_at: datetime, origin: str) -> None:
        """Traite chaque publication physique comme une trame réseau souveraine.

        V1.6.150 : aucune temporisation de 30 s n'est appliquée aux publications
        réelles. Le métronome est un Watchdog de fraîcheur, pas une horloge de
        décision. Une publication acceptée cadence simultanément EMS Core et
        Onduleur Core sur le même snapshot.
        """
        async with self._metronome_lock:
            previous = self._metronome_last_seen_report.get(entity_id)
            if previous is not None and reported_at <= previous:
                return
            self._metronome_last_seen_report[entity_id] = reported_at

            primary = str(self.metronome_state.get("primary_entity") or "")
            fallback = str(self.metronome_state.get("fallback_entity") or "")
            now = dt_util.now()
            period = max(float(self.settings.get("metronome_period_s", 30.0)), 10.0)
            primary_timeout = max(float(self.settings.get("metronome_primary_timeout_s", 45.0)), period)
            fallback_timeout = max(float(self.settings.get("metronome_fallback_timeout_s", 90.0)), primary_timeout)

            if entity_id == primary:
                self.metronome_state["primary_last_report_at"] = reported_at
                self.metronome_state["primary_report_count"] = int(self.metronome_state.get("primary_report_count", 0)) + 1
                source = "principal"
            elif entity_id == fallback:
                self.metronome_state["fallback_last_report_at"] = reported_at
                self.metronome_state["fallback_report_count"] = int(self.metronome_state.get("fallback_report_count", 0)) + 1
                source = "secours"
            else:
                return

            report_age = max((now - reported_at).total_seconds(), 0.0)
            if source == "principal" and report_age > primary_timeout:
                self.metronome_state["last_reason"] = "Publication principale trop ancienne : attente du fallback."
                return
            if source == "secours" and report_age > fallback_timeout:
                self.metronome_state["last_reason"] = "Publication fallback trop ancienne : trame rejetée."
                return

            primary_fresh = self._metronome_entity_fresh(primary, now, primary_timeout)
            if source == "secours" and primary_fresh:
                self.metronome_state["last_reason"] = "Publication fallback reçue; principal toujours souverain."
                self.async_set_updated_data(self._build_data())
                return

        # Le verrou métronome est libéré AVANT les deux corps. Le dispatch crée
        # une seule photographie puis lance les deux moteurs indépendamment.
        await self._async_metronome_pulse(entity_id, f"{source}_{origin}", now)

    # MÉTHODE : FoxCatEnergyCoordinator._async_metronome_pulse — Transforme une publication réseau en UNE trame partagée par les deux corps.
    async def _async_metronome_pulse(self, entity_id: str, source: str, pulse_at: datetime) -> None:
        """Transforme une publication réseau en UNE trame partagée par les deux corps."""
        async with self._frame_dispatch_lock:
            self.metronome_state.update({
                "status": "FALLBACK" if "fallback" in source or "secours" in source else "SYNCHRONISE",
                "source": "SECOURS" if "fallback" in source or "secours" in source else "PRINCIPAL",
                "last_pulse_at": pulse_at,
                "last_pulse_source": source,
                "pulse_count": int(self.metronome_state.get("pulse_count", 0)) + 1,
                "period_s": float(self.settings.get("metronome_period_s", 30.0)),
                "next_due_at": None,
                "last_reason": f"Publication réseau {entity_id} ({source}) : trame immédiate.",
            })

            # Une seule séquence de trame et un seul snapshot pour EMS + Onduleur.
            self._frame_id += 1
            self._frame_serial += 1
            frame_id = self._frame_id
            frame_serial = self._frame_serial
            snapshot = self.snapshot()
            # La collecte machine est alimentée par la même photographie réseau,
            # mais reste strictement observatrice.
            self._record_machine_learning(snapshot=snapshot, now=pulse_at, source="GRID_FRAME")
            machine_context = self._machine_bus_context(pulse_at)
            self.energy_bus.on_grid_frame(
                frame_id, pulse_at, source=entity_id, frame_serial=frame_serial,
                grid_net_w=snapshot.grid_net_w, pv_w=snapshot.pv_w, house_w=snapshot.house_w,
                import_w=snapshot.import_w, export_w=snapshot.export_w, valid=snapshot.valid,
                boiler_power_w=snapshot.boiler_power_w, boiler_temp_c=snapshot.boiler_temp_c,
                boiler_on=snapshot.boiler_on, machine_active=snapshot.machine_active,
                machine_context=machine_context,
                mode=str(self.settings.get("mode")),
                network_policy=str(self.settings.get("network_policy")),
            )

        # Les deux tasks partent du même snapshot mais n'attendent jamais l'autre.
        self.hass.async_create_task(
            self._run_dispatched_core(
                "ONDULEUR", frame_id,
                self.async_handle_inverter_grid_frame(
                    f"{entity_id}:{source}", snapshot=snapshot, frame_id=frame_id,
                    frame_serial=frame_serial, frame_at=pulse_at,
                ),
            )
        )
        self.hass.async_create_task(
            self._run_dispatched_core(
                "EMS", frame_id,
                self.async_handle_house_frame(
                    snapshot=snapshot, frame_id=frame_id, frame_serial=frame_serial,
                    frame_at=pulse_at, source_entity=f"{entity_id}:{source}",
                ),
            )
        )

    # MÉTHODE : FoxCatEnergyCoordinator._run_dispatched_core — Garantit qu'une exception de moteur ne laisse jamais une trame PENDING.
    async def _run_dispatched_core(self, core: str, frame_id: int, task: Any) -> None:
        """Garantit qu'une exception de moteur ne laisse jamais une trame PENDING."""
        try:
            await task
        except asyncio.CancelledError:
            self.energy_bus.mark_frame_core(
                frame_id, core, "CANCELLED", now=dt_util.now(), reason="Task annulée."
            )
            raise
        except Exception as err:  # pragma: no cover - garde runtime HA
            _LOGGER.exception("FoxCat %s Core frame %s error: %s", core, frame_id, err)
            self.energy_bus.mark_frame_core(
                frame_id, core, "ERROR", now=dt_util.now(), reason=str(err)
            )
            if core == "EMS":
                self.core_state["last_reason"] = f"EMS Core : erreur trame {frame_id} : {err}"
            else:
                self.pri_state["last_reason"] = f"Onduleur Core : erreur trame {frame_id} : {err}"
            self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._on_grid_event — On grid event
    @callback
    def _on_grid_event(self, event: Event) -> None:
        entity_id = str(event.data.get("entity_id", ""))
        signed_id = str(self.config.get(CONF_GRID_SIGNED_SENSOR) or "")
        export_id = str(self.config.get(CONF_GRID_EXPORT_SENSOR) or "")
        legacy_id = str(self.config.get(CONF_GRID_LEGACY_SENSOR) or "")
        inverter_clock = signed_id or export_id or legacy_id

        # Le métronome synchronisé reste l'unique horloge PRI. Les événements
        # réseau mettent immédiatement les données à jour sans créer un second
        # battement. La voie historique n'est utilisée que sans métronome.
        metronome_clock = str(self.metronome_state.get("primary_entity") or "")
        if not metronome_clock and entity_id and entity_id == inverter_clock:
            # Compatibilité legacy : même sans métronome configuré, une
            # publication réseau cadence désormais LES DEUX corps.
            self.hass.async_create_task(
                self._async_metronome_pulse(entity_id, "legacy_event", dt_util.now())
            )
        else:
            self.hass.async_create_task(self.async_handle_grid_change())

    # MÉTHODE : FoxCatEnergyCoordinator._on_safety_event — On safety event
    @callback
    def _on_safety_event(self, event: Event) -> None:
        self.hass.async_create_task(self.async_handle_safety_change())

    # MÉTHODE : FoxCatEnergyCoordinator._on_machine_telemetry_event — Collecte passive : aucun appel de décision ni commande physique.
    @callback
    def _on_machine_telemetry_event(self, event: Event) -> None:
        """Collecte passive : aucun appel de décision ni commande physique."""
        now = dt_util.now()
        snapshot = self.snapshot()
        self._record_machine_learning(snapshot=snapshot, now=now, source="TELEMETRY_EVENT")
        self.async_set_updated_data(self._build_data(snapshot))
        # Garde-fou « prise toujours alimentée » : seul ajout actif de ce gestionnaire (sans effet si aucune machine concernée).
        if any(machine.socket_always_on for machine in self.controllable_machines):
            self.hass.async_create_task(self.async_guard_machine_starts())

    # MÉTHODE : FoxCatEnergyCoordinator._on_pv_event — On pv event
    @callback
    def _on_pv_event(self, event: Event) -> None:
        self.hass.async_create_task(self.async_handle_pv_change())

    # MÉTHODE : FoxCatEnergyCoordinator._on_price_event — On price event
    @callback
    def _on_price_event(self, event: Event) -> None:
        if self._capture_economic_price_backup():
            self.hass.async_create_task(self._async_save())
        self.hass.async_create_task(self.async_handle_price_change())

    # MÉTHODE : FoxCatEnergyCoordinator._on_price_publication — Signal : les prix du lendemain viennent d'être publiés
    @callback
    def _on_price_publication(self, event: Event) -> None:
        """Annonce de publication (ex. Nord Pool « prix de demain disponible » passe à on).

        Un capteur binaire ne déclenche qu'en passant à « on » ; un autre capteur
        (horodatage de mise à jour) déclenche à chaque changement de valeur.
        """
        new = event.data.get("new_state")
        old = event.data.get("old_state")
        if new is None or new.state in {"unknown", "unavailable", "none", ""}:
            return
        if old is not None and old.state == new.state:
            return
        if new.domain == "binary_sensor" and new.state != STATE_ON:
            return
        self.hass.async_create_task(self.async_refresh_prices("signal de publication des prix"))

    # MÉTHODE : FoxCatEnergyCoordinator.async_refresh_prices — Demande à l'intégration de prix de relire ses données
    async def async_refresh_prices(self, reason: str) -> None:
        """Appelle le service de relecture configuré (si présent), puis recalcule.

        Au plus une fois toutes les 10 minutes. Sans service configuré, FoxCat se
        contente de recalculer : l'intégration de prix garde son propre rythme.
        """
        now = dt_util.utcnow()
        last = self._last_price_refresh
        if last is not None and (now - last).total_seconds() < PRICE_REFRESH_MIN_INTERVAL_S:
            return
        self._last_price_refresh = now
        service = str(self.config.get(CONF_PRICE_REFRESH_SERVICE) or "").strip()
        domain, _, name = service.partition(".")
        if domain and name:
            if self.hass.services.has_service(domain, name):
                try:
                    await self.hass.services.async_call(domain, name, {}, blocking=True)
                except Exception:  # pragma: no cover - service tiers : jamais bloquant
                    _LOGGER.warning("Relecture des prix impossible (%s) : %s", service, reason, exc_info=True)
            else:
                _LOGGER.warning("Service de relecture des prix introuvable : %s", service)
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._on_economic_price_event — Rafraîchit le Day-Ahead; en Dynamique, réévalue les nouveaux départs machines.
    @callback
    def _on_economic_price_event(self, event: Event) -> None:
        """Rafraîchit le Day-Ahead; en Dynamique, réévalue les nouveaux départs machines."""
        if self._capture_economic_price_backup():
            self.hass.async_create_task(self._async_save())
        self.async_set_updated_data(self._build_data())
        if (
            bool(self.settings.get("regulation_active"))
            and str(self.settings.get("mode")) == MODE_DYNAMIC
            and str(self.settings.get("tariff_regime")) == TARIFF_DYNAMIC
        ):
            self.hass.async_create_task(self.async_reconcile_machines())

    # MÉTHODE : FoxCatEnergyCoordinator._on_tariff_boundary — On tariff boundary
    @callback
    def _on_tariff_boundary(self, now: datetime) -> None:
        self.reset_core("Transition tarifaire : nouvelle acquisition demandée.")
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._on_machine_schedule — On machine schedule
    @callback
    def _on_machine_schedule(self, now: datetime) -> None:
        self.hass.async_create_task(self.async_reconcile_machines())

    # MÉTHODE : FoxCatEnergyCoordinator._async_update_data — Initialisation update data
    async def _async_update_data(self) -> dict[str, Any]:
        await self._watchdog()
        await self._check_end_solar()
        if bool(self.settings.get("regulation_active")):
            await self._evaluate_high_load(self.snapshot(), periodic=True)
        await self._async_run_heating(self.snapshot(), "mise à jour périodique")
        await self.hass.async_add_executor_job(visualisation.refresh_cache, self.hass)
        return self._build_data()

    # MÉTHODE : FoxCatEnergyCoordinator.async_set_heating_applied — Mémorise le décalage inclus dans les presets
    async def async_set_heating_applied(self, value: Any) -> None:
        """Enregistre le décalage inclus dans les presets (écrit par l'automatisation HA)."""
        self.heating_applied_c = heating_logic.clamp_applied(value)
        await self._async_save()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._heating_presence — Nombre de personnes présentes (None = inconnu)
    def _heating_presence(self, entity_id: str) -> int | None:
        state = self.hass.states.get(entity_id)
        if state is None:
            return None
        return heating_logic.parse_presence(state.state)

    # MÉTHODE : FoxCatEnergyCoordinator._evaluate_heating_boost — Décalage de consigne chauffage (calcul seul)
    def _evaluate_heating_boost(self, snapshot: EnergySnapshot, source: str = "mise à jour périodique") -> None:
        """Calcule le décalage de consigne et le publie dans ``heating_boost_view``.

        Cette méthode n'écrit rien. Par défaut, une automatisation Home Assistant
        applique le décalage aux presets du thermostat ; seuls les systèmes air/air
        dont « FoxCat applique la consigne » est actif sont réglés par
        :meth:`_async_apply_heating_setpoints`.
        """
        cfg = heating_logic.HeatingBoostConfig.from_settings(self.settings, self.config)
        systems = heating_systems_logic.records_from(self.config)
        powers = {
            record["id"]: self._optional_float_state(record["power_sensor"]) for record in systems
        }
        measured = [value for value in powers.values() if value is not None]
        if cfg.group_power_sensor:
            group_power = self._optional_float_state(cfg.group_power_sensor)
        else:
            group_power = sum(max(value, 0.0) for value in measured) if measured else None
        now_ts = dt_util.utcnow().timestamp()
        presence = self._heating_presence(cfg.presence_entity) if cfg.only_when_empty else None

        granted_all = sum(item.steps for item in self._heating_system_states.values())

        def inputs(
            guard_power_w: float | None = None, granted_steps: int | None = None
        ) -> heating_logic.HeatingBoostInputs:
            return heating_logic.HeatingBoostInputs(
                regulation_active=bool(self.settings.get("regulation_active")),
                snapshot_valid=bool(snapshot.valid),
                export_w=snapshot.export_w,
                import_w=snapshot.import_w,
                presence=presence,
                group_power_w=group_power,
                guard_power_w=guard_power_w,
                granted_steps=granted_steps,
            )

        result = heating_logic.evaluate(cfg, self._heating_boost_state, inputs(), now_ts)
        self._heating_boost_state = result.state

        # Un calcul par système : le surplus est partagé (somme des groupes), mais la
        # garde de puissance et l'anti-yoyo sont propres à chaque groupe.
        systems_view: dict[str, Any] = {}
        known = {record["id"] for record in systems}
        self._heating_system_states = {
            key: value for key, value in self._heating_system_states.items() if key in known
        }
        for record in systems:
            system_result = heating_logic.evaluate(
                cfg,
                self._heating_system_states.get(record["id"], heating_logic.HeatingBoostState()),
                inputs(powers[record["id"]], granted_all),
                now_ts,
            )
            self._heating_system_states[record["id"]] = system_result.state
            systems_view[record["id"]] = {
                "name": record["name"],
                "offset_c": system_result.offset_c,
                "steps": system_result.steps,
                "reason": system_result.reason,
                "power_w": powers[record["id"]],
                "apply_setpoint": bool(record.get("apply_setpoint")),
            }
        self.heating_boost_view = {
            "offset_c": result.offset_c,
            "steps": result.steps,
            "reason": result.reason,
            "surplus_w": result.surplus_w,
            "systems": systems_view,
            "enabled": bool(cfg.enabled),
            "computed_at": dt_util.now().isoformat(),
            "computed_by": source,
        }

    # MÉTHODE : FoxCatEnergyCoordinator._heating_boost_pending — Le décalage est activé ou doit être rétabli
    def _heating_boost_pending(self) -> bool:
        """Vrai si le décalage de consigne est activé, ou si quelque chose reste à rétablir.

        Fonction désactivée et rien à rétablir : aucun calcul, aucune commande.
        """
        cfg = heating_logic.HeatingBoostConfig.from_settings(self.settings, self.config)
        return heating_logic.needs_run(
            enabled=cfg.enabled,
            steps=self._heating_boost_state.steps,
            system_steps=tuple(state.steps for state in self._heating_system_states.values()),
            has_tracks=bool(self.heating_setpoint_tracks),
            last_enabled=bool(self.heating_boost_view.get("enabled")),
        )

    # MÉTHODE : FoxCatEnergyCoordinator._async_run_heating — Calcule le décalage puis applique les consignes
    async def _async_run_heating(self, snapshot: EnergySnapshot, source: str, *, background: bool = False) -> None:
        """Calcul du décalage (immédiat) puis application aux PAC (en tâche de fond depuis une trame)."""
        if not self._heating_boost_pending():
            return
        try:
            self._evaluate_heating_boost(snapshot, source)
        except Exception:  # pragma: no cover - le chauffage ne doit jamais bloquer une trame
            _LOGGER.warning("Calcul du décalage de consigne impossible.", exc_info=True)
            return
        if not background:
            await self._async_apply_heating_setpoints()
            return
        if self._heating_apply_task and not self._heating_apply_task.done():
            return  # une application est déjà en cours : la suivante reprendra le dernier calcul
        self._heating_apply_task = self.hass.async_create_task(self._async_apply_heating_setpoints())

    # MÉTHODE : FoxCatEnergyCoordinator._heating_unit_state — Lecture d'une unité intérieure (climate)
    def _heating_unit_state(self, entity_id: str) -> heating_systems_logic.UnitState | None:
        """``None`` si l'unité est absente ou indisponible : on n'y touche pas et son suivi est conservé."""
        state = self.hass.states.get(entity_id)
        if state is None or state.state in {"unavailable", "unknown", "none", ""}:
            return None
        attrs = state.attributes
        modes = attrs.get("hvac_modes")
        return heating_systems_logic.UnitState(
            entity_id=entity_id,
            mode=state.state,
            setpoint_c=attrs.get("temperature"),
            min_c=attrs.get("min_temp"),
            max_c=attrs.get("max_temp"),
            step_c=attrs.get("target_temp_step"),
            can_heat=not isinstance(modes, (list, tuple)) or "heat" in modes,
        )

    # MÉTHODE : FoxCatEnergyCoordinator._async_run_unit_action — Applique les appels d'une unité
    async def _async_run_unit_action(self, action: heating_systems_logic.UnitAction) -> bool:
        """Mode, consigne puis mode ; ``False`` si un appel échoue (l'unité sera retentée au cycle suivant)."""
        calls: list[tuple[str, dict[str, Any]]] = []
        if action.pre_mode:
            calls.append(("set_hvac_mode", {"hvac_mode": action.pre_mode}))
        if action.set_to is not None:
            calls.append(("set_temperature", {"temperature": action.set_to}))
        if action.post_mode:
            calls.append(("set_hvac_mode", {"hvac_mode": action.post_mode}))
        done = 0
        try:
            for service, data in calls:
                await self.hass.services.async_call(
                    "climate", service, {"entity_id": action.entity_id, **data}, blocking=True
                )
                done += 1
        except Exception as err:  # noqa: BLE001 - l'unité peut refuser ou être hors ligne
            _LOGGER.warning("Chauffage : %s non appliqué à %s : %s", action, action.entity_id, err)
            if action.pre_mode and done:
                # Unité allumée mais consigne refusée : retour arrière au mieux pour ne pas la laisser allumée sans suivi.
                try:
                    await self.hass.services.async_call(
                        "climate", "set_hvac_mode",
                        {"entity_id": action.entity_id, "hvac_mode": heating_systems_logic.OFF_MODE},
                        blocking=True,
                    )
                except Exception as rollback_err:  # noqa: BLE001
                    _LOGGER.warning("Chauffage : %s non rétablie : %s", action.entity_id, rollback_err)
            return False
        return True

    # MÉTHODE : FoxCatEnergyCoordinator._async_apply_heating_setpoints — Optimisation des consignes des PAC air/air
    async def _async_apply_heating_setpoints(self) -> None:
        """Optimise les consignes des systèmes air/air qui l'ont demandé.

        L'état et la consigne de chaque unité sont mémorisés avant la première
        modification (``heating_setpoint_tracks``, conservé au redémarrage) et
        rétablis dès que l'optimisation n'est plus possible : décalage retombé à 0,
        fonction ou régulation coupée, réglage retiré, système supprimé.
        """
        view = self.heating_boost_view.get("systems", {})
        groups: list[tuple[list[str], float, float]] = []
        claimed: set[str] = set()
        for record in heating_systems_logic.records_from(self.config):
            if not record.get("apply_setpoint"):
                continue
            offset = float(view.get(record["id"], {}).get("offset_c") or 0.0)
            units = [entity_id for entity_id in record["indoor_units"] if entity_id not in claimed]
            claimed.update(units)
            groups.append((units, offset, float(record["max_setpoint_c"])))
        # Unités suivies qui ne sont plus pilotées : tout est rétabli (décalage 0).
        orphans = [entity_id for entity_id in self.heating_setpoint_tracks if entity_id not in claimed]
        if orphans:
            groups.append((orphans, 0.0, heating_systems_logic.DEFAULT_MAX_SETPOINT_C))

        changed = False
        for entity_ids, offset, max_setpoint in groups:
            units = [unit for entity_id in entity_ids if (unit := self._heating_unit_state(entity_id)) is not None]
            plan = heating_systems_logic.plan_system(
                self.heating_setpoint_tracks, units, offset_c=offset, max_setpoint_c=max_setpoint
            )
            failed: set[str] = set()
            for action in plan.actions:
                if not await self._async_run_unit_action(action):
                    failed.add(action.entity_id)
            for entity_id, track in plan.tracks.items():
                if entity_id in failed:
                    continue  # suivi inchangé : nouvel essai au prochain cycle
                if track is None:
                    changed |= self.heating_setpoint_tracks.pop(entity_id, None) is not None
                elif self.heating_setpoint_tracks.get(entity_id) != track:
                    self.heating_setpoint_tracks[entity_id] = track
                    changed = True
        if changed:
            await self._async_save()

    # MÉTHODE : FoxCatEnergyCoordinator._float_state — Float state
    def _float_state(self, entity_id: str | None, default: float = 0.0) -> float:
        if not entity_id:
            return default
        state = self.hass.states.get(entity_id)
        if not state or state.state in {"unknown", "unavailable", "none", ""}:
            return default
        try:
            return float(state.state)
        except (TypeError, ValueError):
            return default

    # MÉTHODE : FoxCatEnergyCoordinator._optional_float_state — Optional float state
    def _optional_float_state(self, entity_id: str | None) -> float | None:
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if not state or state.state in {"unknown", "unavailable", "none", ""}:
            return None
        try:
            return float(state.state)
        except (TypeError, ValueError):
            return None

    # MÉTHODE : FoxCatEnergyCoordinator._boost_setpoint — Consigne de boost (relevée pendant un cycle anti-légionelle)
    def _boost_setpoint(self) -> float:
        boost = float(self.settings["boiler_temp_boost_c"])
        if self._al_state.get("active"):
            return max(boost, al_logic.target_temperature(self.settings))
        return boost

    # MÉTHODE : FoxCatEnergyCoordinator._antilegionella_tick — Avance le cycle anti-légionelle d'une trame
    async def _antilegionella_tick(self, snapshot: EnergySnapshot) -> None:
        dims = tariff_dimensions(self.settings)
        has_offpeak = bool(dims.structure == TARIFF_STRUCTURE_TOU and not dims.dynamic)
        now = dt_util.now()
        temp = snapshot.boiler_temp_c if snapshot.valid and not self._boiler_probe_blocked() else None
        new = al_logic.step(
            self._al_state,
            now_ts=now.timestamp(),
            settings=self.settings,
            temp_c=temp,
            in_offpeak=bool(has_offpeak and is_offpeak(now, self.settings)),
            has_offpeak=has_offpeak,
        )
        if new["active"] and (
            str(self.settings.get("mode")) == MODE_MANUAL or not bool(self.settings.get("regulation_active"))
        ):
            new = {**new, "phase": al_logic.ATTENTE_HC, "hold_s": 0.0, "active": False,
                   "reason": "Mode Manuel ou régulation arrêtée : cycle anti-légionelle suspendu."}
        self._al_state = new
        if new["disarm"]:
            self._al_last_done = now.isoformat()
            await self.async_set_setting(al_logic.KEY_ENABLED, False)
            await self._async_save()

    # MÉTHODE : FoxCatEnergyCoordinator._price_float_state — Prix d'un capteur converti en €/kWh
    def _price_float_state(self, entity_id: str | None) -> float | None:
        """Prix d'un capteur en €/kWh : unité (€/MWh, c€/kWh) convertie, valeur invraisemblable refusée."""
        raw = self._optional_float_state(entity_id)
        if raw is None:
            return None
        state = self.hass.states.get(entity_id) if entity_id else None
        unit = (getattr(state, "attributes", None) or {}).get("unit_of_measurement")
        value = normalize_price(raw, unit)
        if value is None and entity_id not in self._price_unit_warned:
            self._price_unit_warned.add(entity_id)
            _LOGGER.warning(
                "Prix invraisemblable sur %s (%s %s) : valeur ignorée. Un prix doit être en €/kWh, €/MWh ou c€/kWh.",
                entity_id, raw, unit or "",
            )
        return value

    def _export_sign_factor(self, source_entity: str | None = None) -> float:
        """+1 si le capteur d'injection est positif quand on est payé, -1 si « négatif = rémunération »."""
        if "luminus_luminus_dynamic" in str(source_entity or "").lower():
            return 1.0
        convention = str(self.config.get(CONF_DYNAMIC_EXPORT_SIGN_CONVENTION, DYNAMIC_EXPORT_POSITIVE_IS_REVENUE))
        return 1.0 if convention == DYNAMIC_EXPORT_POSITIVE_IS_REVENUE else -1.0

    # MÉTHODE : FoxCatEnergyCoordinator._is_on — Is on
    def _is_on(self, entity_id: str | None) -> bool:
        state = self.hass.states.get(entity_id) if entity_id else None
        return bool(state and state.state == STATE_ON)

    # MÉTHODE : FoxCatEnergyCoordinator._numeric_valid — Numeric valid
    def _numeric_valid(self, entity_id: str | None) -> bool:
        return self._optional_float_state(entity_id) is not None

    # MÉTHODE : FoxCatEnergyCoordinator.snapshot — Build the sovereign FoxCat energy snapshot
    def snapshot(self) -> EnergySnapshot:
        """Build the sovereign FoxCat energy snapshot.

        V1.6.0 uses two mandatory physical measurements:
        - signed grid power;
        - photovoltaic production.

        Import, export and house consumption are derived by FoxCat.  Existing
        pre-1.6 installations without ``grid_signed_sensor`` keep the legacy
        four-sensor path until the Sources énergétiques page is saved.
        """
        pv_id = self.config.get(CONF_PV_SENSOR)
        pv = max(self._float_state(pv_id), 0.0)

        primary_grid_id = self.config.get(CONF_GRID_SIGNED_SENSOR)
        fallback_grid_id = self.config.get(CONF_METRONOME_FALLBACK_SENSOR)
        signed_grid_id = primary_grid_id
        now = dt_util.now()
        primary_fresh = self._metronome_entity_fresh(
            primary_grid_id,
            now,
            float(self.settings.get("metronome_primary_timeout_s", 45.0)),
        ) if primary_grid_id else False
        fallback_fresh = self._metronome_entity_fresh(
            fallback_grid_id,
            now,
            float(self.settings.get("metronome_fallback_timeout_s", 90.0)),
        ) if fallback_grid_id else False

        # Le fallback V1.6 est lui aussi une puissance réseau signée. Quand le
        # principal n'est plus frais, valeur + cadence basculent ensemble.
        if fallback_grid_id and fallback_fresh and (
            self.metronome_state.get("source") == "SECOURS" or not primary_fresh
        ):
            signed_grid_id = fallback_grid_id

        if signed_grid_id:
            raw_grid = self._float_state(signed_grid_id)
            convention = str(self.config.get(CONF_GRID_SIGN_CONVENTION, GRID_SIGN_IMPORT_POSITIVE))
            if convention == GRID_SIGN_EXPORT_POSITIVE:
                export = max(raw_grid, 0.0)
                imp = max(-raw_grid, 0.0)
            else:
                imp = max(raw_grid, 0.0)
                export = max(-raw_grid, 0.0)
            # Conservation of power at the point of common coupling.
            house = max(pv + imp - export, 0.0)
            active_fresh = fallback_fresh if signed_grid_id == fallback_grid_id else primary_fresh
            valid = (
                self._numeric_valid(pv_id)
                and self._numeric_valid(signed_grid_id)
                and active_fresh
            )
        else:
            # Migration fallback for installations created before 1.6.0.
            house_id = self.config.get(CONF_HOUSE_SENSOR)
            export_id = self.config.get(CONF_GRID_EXPORT_SENSOR)
            import_id = self.config.get(CONF_GRID_IMPORT_SENSOR)
            house = max(self._float_state(house_id), 0.0)
            export = max(self._float_state(export_id), 0.0)
            imp = max(self._float_state(import_id), 0.0)
            valid = all(self._numeric_valid(eid) for eid in [pv_id, house_id, export_id, import_id])

        boiler_power = max(self._float_state(self.config.get(CONF_BOILER_POWER_SENSOR)), 0.0)
        boiler_binary = self._is_on(self.config.get(CONF_BOILER_BINARY))
        boiler_on = boiler_binary or boiler_power > 200
        boiler_temp = self._float_state(self.config.get(CONF_BOILER_TEMP_SENSOR))

        # V1.6.154 : la sonde placée sur la résistance est la référence de
        # sécurité thermique lorsqu'elle est configurée et valide. La sonde
        # boiler historique reste la référence de régulation ECS et le secours
        # de sécurité pour garantir la compatibilité des installations existantes.
        resistance_id = self.config.get(CONF_BOILER_RESISTANCE_TEMP_SENSOR)
        resistance_temp = self._optional_float_state(resistance_id) if resistance_id else None
        boiler_safety_temp = resistance_temp if resistance_temp is not None else boiler_temp
        boiler_safety_source = "RESISTANCE" if resistance_temp is not None else "REFERENCE"

        # La puissance physique onduleur est lue au moment du snapshot mais ne
        # cadence jamais EMS Core ni Onduleur Core. Le rôle de registre direct
        # reste disponible au dashboard pour un affichage réellement live.
        inverter_power = max(self._float_state(self.config.get(CONF_INVERTER_POWER_SENSOR)), 0.0)

        climate = self.hass.states.get(self.config.get(CONF_BOILER_CLIMATE)) if self.config.get(CONF_BOILER_CLIMATE) else None
        try:
            setpoint = float(climate.attributes.get("temperature", self.settings["boiler_temp_normal_c"])) if climate else float(self.settings["boiler_temp_normal_c"])
        except (TypeError, ValueError):
            setpoint = float(self.settings["boiler_temp_normal_c"])
        machine_active = any(
            self._is_on(machine.cycle_entity)
            for machine in self.controllable_machines
            if machine.cycle_entity
        )
        return EnergySnapshot(
            timestamp=dt_util.now(),
            pv_w=pv,
            house_w=house,
            export_w=export,
            import_w=imp,
            # Internal historical FoxCat convention: + export / - import.
            grid_net_w=export - imp,
            boiler_temp_c=boiler_temp,
            boiler_safety_temp_c=boiler_safety_temp,
            boiler_power_w=boiler_power,
            inverter_power_w=inverter_power,
            boiler_on=boiler_on,
            boiler_setpoint_c=setpoint,
            machine_active=machine_active,
            valid=valid,
            raw={
                "boiler_resistance_temp_c": resistance_temp,
                "boiler_safety_source": boiler_safety_source,
                "inverter_power_w": inverter_power,
            },
        )

    # MÉTHODE : FoxCatEnergyCoordinator._boiler_thermal_view — Modèle thermique physique du Boiler, destiné à l'arbitrage DYNAMIQUE
    def _boiler_thermal_view(self, snapshot: EnergySnapshot | None = None) -> dict[str, Any]:
        """Modèle thermique physique du Boiler, destiné à l'arbitrage DYNAMIQUE.

        Ce calcul est purement descriptif hors régime dynamique : il n'altère
        ni HP/HC, ni les sécurités, ni la comptabilité. La constante 1.163
        représente l'énergie en Wh nécessaire pour élever 1 litre d'eau de 1 °C.
        """
        snap = snapshot or self.snapshot()
        try:
            volume_l = max(float(self.config.get(CONF_BOILER_VOLUME, 250.0)), 0.0)
        except (TypeError, ValueError):
            volume_l = 250.0
        try:
            element_power_w = max(
                float(self.config.get(CONF_BOILER_ELEMENT_POWER, self.settings.get("boiler_power_w", 2000.0))),
                0.0,
            )
        except (TypeError, ValueError):
            element_power_w = max(float(self.settings.get("boiler_power_w", 2000.0)), 0.0)
        try:
            cold_water_c = float(self.config.get(CONF_BOILER_COLD_WATER_TEMP, 15.0))
        except (TypeError, ValueError):
            cold_water_c = 15.0

        target_c = max(float(self.settings.get("boiler_temp_normal_c", 45.0)), 0.0)
        measured_c = float(snap.boiler_temp_c)
        delta_c = max(target_c - measured_c, 0.0)
        energy_missing_kwh = max(volume_l * 1.163 * delta_c / 1000.0, 0.0)
        heating_duration_h = (energy_missing_kwh / (element_power_w / 1000.0)) if element_power_w > 0 else None
        capacity_comfort_kwh = max(volume_l * 1.163 * max(target_c - cold_water_c, 0.0) / 1000.0, 0.0)

        return {
            "volume_l": round(volume_l, 3),
            "element_power_w": round(element_power_w, 3),
            "cold_water_temp_c": round(cold_water_c, 3),
            "measured_temp_c": round(measured_c, 3),
            "target_temp_c": round(target_c, 3),
            "comfort_min_c": float(self.settings.get("boiler_temp_start_c", 43.0)),
            "energy_missing_kwh": round(energy_missing_kwh, 5),
            "heating_duration_h": round(heating_duration_h, 5) if heating_duration_h is not None else None,
            "thermal_capacity_comfort_kwh": round(capacity_comfort_kwh, 5),
        }

    # MÉTHODE : FoxCatEnergyCoordinator._boiler_on_seconds — Return trusted physical ON duration for the boiler
    def _boiler_on_seconds(self) -> float:
        """Return trusted physical ON duration for the boiler.

        The binary sensor is the sovereign cycle clock.  If power is already
        present but the binary sensor is not ON, the elapsed time is unknown:
        return 0 s rather than inventing a duration from the power sensor.
        """
        entity_id = self.config.get(CONF_BOILER_BINARY)
        state = self.hass.states.get(entity_id) if entity_id else None
        if state and state.state == STATE_ON:
            return max((dt_util.utcnow() - state.last_changed).total_seconds(), 0.0)
        power_id = self.config.get(CONF_BOILER_POWER_SENSOR)
        if self._float_state(power_id) > 200:
            return 0.0
        return 999999.0

    # MÉTHODE : FoxCatEnergyCoordinator.prices — Prices
    def prices(self) -> dict[str, Any]:
        now=dt_util.now(); dims=tariff_dimensions(self.settings); regime=compatibility_tariff_regime(self.settings)
        cur=self._price_float_state(self.config.get(CONF_PRICE_CURRENT) or self.config.get(CONF_TARIFF_MONO_PRICE_SENSOR)); nxt=self._price_float_state(self.config.get(CONF_PRICE_NEXT)); inj=self._price_float_state(self.config.get(CONF_PRICE_INJECTION))
        if inj is not None: inj=self._export_sign_factor(self.config.get(CONF_PRICE_INJECTION))*inj
        live_price_ok=cur is not None
        if self._price_buffer_enabled():
            # Hors ligne : on lit le tampon local plutôt que de perdre le prix.
            if cur is None: cur=price_buffer.current_price(self.price_backup.get("import"),now)
            if nxt is None: nxt=price_buffer.next_price(self.price_backup.get("import"),now)
            if inj is None: inj=price_buffer.current_price(self.price_backup.get("export"),now)
        price_feed=price_buffer.feed_status(uses_market_prices=self._price_buffer_enabled(),live_ok=live_price_ok,store=self.price_backup.get("import"),now=now)
        self._log_price_feed(price_feed)
        hp=self._price_float_state(self.config.get(CONF_TARIFF_HP_PRICE_SENSOR)); hc=self._price_float_state(self.config.get(CONF_TARIFF_HC_PRICE_SENSOR))
        hp=float(self.settings.get(CONF_TARIFF_HP_PRICE,.35)) if dims.price_source==PRICE_SOURCE_CONTRACT else hp
        hc=float(self.settings.get(CONF_TARIFF_HC_PRICE,.25)) if dims.price_source==PRICE_SOURCE_CONTRACT else hc
        hp,hc=hp_hc_final_prices(hp,hc,now,self.settings)
        cur=final_client_price(cur,now,self.settings) if cur is not None else None; nxt=final_client_price(nxt,now+timedelta(hours=1),self.settings) if nxt is not None else None
        period=tariff_period(now,self.settings) if dims.structure==TARIFF_STRUCTURE_TOU else ('IMPACT' if dims.structure==TARIFF_STRUCTURE_IMPACT else 'SIMPLE')
        if dims.dynamic: active=cur; next_buy=nxt; label='DYNAMIQUE'; nlabel='SUIVANT'
        elif dims.structure==TARIFF_STRUCTURE_TOU: active=hp if period=='HP' else hc; next_buy=hc if period=='HP' else hp; label=period; nlabel='HC' if period=='HP' else 'HP'
        else: active=final_client_price(float(self.settings.get(CONF_TARIFF_SIMPLE_PRICE,.30)),now,self.settings) if dims.price_source==PRICE_SOURCE_CONTRACT else cur; next_buy=nxt or active; label='SIMPLE'; nlabel='SUIVANT'
        if dims.network_policy in {NETWORK_POLICY_NOT_VALUED,NETWORK_POLICY_ZERO_INJECTION}: export_value=0.0
        elif dims.network_policy==NETWORK_POLICY_BILLED_EXPORT: export_value=inj if dims.dynamic else float(self.settings.get(CONF_TARIFF_FIXED_INJECTION_PRICE,0))
        else: export_value=inj if dims.dynamic else float(self.settings.get(CONF_TARIFF_FIXED_INJECTION_PRICE,0))
        minimum = self._price_float_state(self.config.get(CONF_PRICE_MIN_TODAY))
        maximum = self._price_float_state(self.config.get(CONF_PRICE_MAX_TODAY))
        average = self._price_float_state(self.config.get(CONF_PRICE_AVG_TODAY))
        return {
            "current": cur,
            "next": nxt,
            "injection": inj,
            "price_feed": price_feed,
            "hp_price": hp,
            "hc_price": hc,
            "fixed_injection_price": float(self.settings.get(CONF_TARIFF_FIXED_INJECTION_PRICE, 0)),
            "min_today": minimum,
            "max_today": maximum,
            "avg_today": average,
            "min_tomorrow": self._price_float_state(self.config.get(CONF_PRICE_MIN_TOMORROW)),
            "max_tomorrow": self._price_float_state(self.config.get(CONF_PRICE_MAX_TOMORROW)),
            "avg_tomorrow": self._price_float_state(self.config.get(CONF_PRICE_AVG_TOMORROW)),
            "price_source": dims.price_source,
            "tariff_structure": dims.structure,
            "distribution_profile": dims.distribution_profile,
            "distribution_period": distribution_period(now, self.settings),
            "network_policy": dims.network_policy,
            "regime": regime,
            "period": period,
            "active_buy": active,
            "next_buy": next_buy,
            "active_buy_label": label,
            "next_buy_label": nlabel,
            "export_value": export_value,
            # Prix « sans FoxCat » : HP en bi-horaire, moyenne du jour en dynamique.
            "reference_buy": (
                final_client_price(average, now, self.settings) if dims.dynamic and average is not None
                else hp if dims.structure == TARIFF_STRUCTURE_TOU and not dims.dynamic
                else None
            ),
            "dynamic_compatible": dims.dynamic,
            "negative_purchase": bool(active is not None and active < 0),
            "status": price_status(active, minimum, maximum, average),
        }

    # MÉTHODE : FoxCatEnergyCoordinator._economic_import_points — Economic import points
    def _economic_import_points(
        self, prices: dict[str, Any], now: datetime
    ) -> list[PricePoint]:
        regime = str(prices.get("regime", TARIFF_TOU))
        horizon = (
            DYNAMIC_ARBITRAGE_HORIZON_HOURS
            if regime == TARIFF_DYNAMIC
            else int(float(self.settings.get("economic_horizon_hours", 24.0)))
        )
        if self._price_buffer_enabled():
            source_entity = self.config.get(CONF_PRICE_FORECAST_IMPORT) or self.config.get(CONF_PRICE_CURRENT)
            state = self.hass.states.get(source_entity) if source_entity else None
            if state is None or state.state in {"unknown", "unavailable", "none", ""}:
                backup = self._economic_series_from_entity(
                    source_entity,
                    source="DYNAMIC_IMPORT",
                    now=now,
                    horizon_hours=horizon,
                    preferred_price_keys=("all_in",),
                )
                if backup:
                    return backup
        if not tariff_dimensions(self.settings).dynamic and regime != TARIFF_TOU:
            if tariff_dimensions(self.settings).price_source == PRICE_SOURCE_CONTRACT:
                base = self.settings.get(CONF_TARIFF_SIMPLE_PRICE, 0.30)
            else:
                base = self._optional_float_state(self.config.get(CONF_PRICE_CURRENT))
            if not isinstance(base, (int, float)):
                base = prices.get("active_buy")
            if not isinstance(base, (int, float)):
                return []
            return [
                PricePoint(
                    now + timedelta(hours=hour),
                    final_client_price(float(base), now + timedelta(hours=hour), self.settings),
                    "NON_DYNAMIC_FIXED",
                )
                for hour in range(horizon + 1)
            ]
        if regime == TARIFF_TOU:
            return build_hphc_points(
                now,
                self.settings,
                prices.get("hp_price") if isinstance(prices.get("hp_price"), (int, float)) else None,
                prices.get("hc_price") if isinstance(prices.get("hc_price"), (int, float)) else None,
                horizon_hours=horizon,
            )

        source_entity = self.config.get(CONF_PRICE_FORECAST_IMPORT) or self.config.get(CONF_PRICE_CURRENT)
        series = self._economic_series_from_entity(
            source_entity, source="DYNAMIC_IMPORT", now=now, horizon_hours=horizon,
            preferred_price_keys=("all_in",),
        )
        current = prices.get("active_buy")
        nxt = prices.get("next_buy")
        manual: list[PricePoint] = []
        slot = now.replace(minute=0, second=0, microsecond=0)
        if isinstance(current, (int, float)):
            manual.append(PricePoint(slot, float(current), "DYNAMIC_CURRENT"))
        if isinstance(nxt, (int, float)):
            manual.append(PricePoint(slot + timedelta(hours=1), float(nxt), "DYNAMIC_NEXT"))
        return merge_price_points(series, manual)

    # MÉTHODE : FoxCatEnergyCoordinator._economic_series_from_entity — Extract a provider price curve without treating missing data as prices.
    def _economic_series_from_entity(
        self,
        entity_id: str | None,
        *,
        source: str,
        now: datetime,
        horizon_hours: int,
        preferred_price_keys: tuple[str, ...] = (),
    ) -> list[PricePoint]:
        """Extract a provider price curve without treating missing data as prices."""
        state = self.hass.states.get(entity_id) if entity_id else None
        points: list[PricePoint] = []
        if state is not None and state.state not in {"unknown", "unavailable", "none", ""}:
            raw = dict(state.attributes)
            if state.attributes:
                raw.setdefault("state", state.state)
            else:
                raw = state.state
            points.extend(
                extract_price_points(
                    raw,
                    now,
                    source=source,
                    horizon_hours=horizon_hours,
                    preferred_price_keys=preferred_price_keys,
                )
            )
            for key in preferred_price_keys:
                curve = state.attributes.get(key)
                if isinstance(curve, (dict, list, tuple)):
                    points.extend(
                        extract_price_points(
                            curve,
                            now,
                            source=source,
                            horizon_hours=horizon_hours,
                            preferred_price_keys=preferred_price_keys,
                        )
                    )
        points = merge_price_points(points)
        if self._price_buffer_enabled():
            backup_kind = self._economic_backup_kind(entity_id, source)
            if backup_kind:
                # Le tampon complète le direct (le direct prime sur les mêmes horodatages).
                backup = self._price_backup_points(backup_kind, now, horizon_hours, source)
                if backup:
                    points = merge_price_points(backup, points)
        if source == "DYNAMIC_IMPORT":
            return apply_final_price_components(points, self.settings)
        return points

    # MÉTHODE : FoxCatEnergyCoordinator._economic_backup_kind — Economic backup kind
    def _economic_backup_kind(self, entity_id: str | None, source: str) -> str | None:
        if source == "DYNAMIC_IMPORT":
            return "import"
        if source == "DYNAMIC_EXPORT_RAW":
            return "export"
        if entity_id and entity_id == (
            self.config.get(CONF_PRICE_FORECAST_IMPORT) or self.config.get(CONF_PRICE_CURRENT)
        ):
            return "import"
        if entity_id and entity_id == (
            self.config.get(CONF_PRICE_FORECAST_EXPORT) or self.config.get(CONF_PRICE_INJECTION)
        ):
            return "export"
        return None

    # MÉTHODE : FoxCatEnergyCoordinator._price_backup_points — Price backup points
    def _price_backup_points(
        self, kind: str, now: datetime, horizon_hours: int, source: str
    ) -> list[PricePoint]:
        stored_points = self.price_backup.get(kind, {})
        if not isinstance(stored_points, dict):
            return []
        end = now + timedelta(hours=horizon_hours)
        points: list[PricePoint] = []
        for timestamp, price in stored_points.items():
            try:
                at = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
                if at.tzinfo is None and now.tzinfo is not None:
                    at = at.replace(tzinfo=now.tzinfo)
                value = float(price)
            except (TypeError, ValueError):
                continue
            if now - price_buffer.SLOT_MAX_AGE <= at <= end:
                points.append(PricePoint(at, value, f"{source}_BACKUP"))
        return merge_price_points(points)

    # MÉTHODE : FoxCatEnergyCoordinator._capture_economic_price_backup — Capture economic price backup
    def _capture_economic_price_backup(self) -> bool:
        if not self._price_buffer_enabled():
            return False
        now = dt_util.now()
        horizon = DYNAMIC_ARBITRAGE_HORIZON_HOURS
        updated = False
        for kind, entity_id, price_keys, source in (
            (
                "import",
                self.config.get(CONF_PRICE_FORECAST_IMPORT) or self.config.get(CONF_PRICE_CURRENT),
                ("all_in",),
                "DYNAMIC_IMPORT",
            ),
            (
                "export",
                self.config.get(CONF_PRICE_FORECAST_EXPORT) or self.config.get(CONF_PRICE_INJECTION),
                ("injection",),
                "DYNAMIC_EXPORT_RAW",
            ),
        ):
            state = self.hass.states.get(entity_id) if entity_id else None
            if state is None or state.state in {"unknown", "unavailable", "none", ""}:
                continue
            raw: Any = dict(state.attributes)
            if state.attributes:
                raw.setdefault("state", state.state)
            else:
                raw = state.state
            points = extract_price_points(
                raw,
                now,
                source=source,
                horizon_hours=horizon,
                preferred_price_keys=price_keys,
            )
            for key in price_keys:
                curve = state.attributes.get(key)
                if isinstance(curve, (dict, list, tuple)):
                    points.extend(
                        extract_price_points(
                            curve,
                            now,
                            source=source,
                            horizon_hours=horizon,
                            preferred_price_keys=price_keys,
                        )
                    )
            cached = self.price_backup.setdefault(kind, {})
            for point in merge_price_points(points):
                if point.at < now - price_buffer.BUFFER_PAST:
                    continue
                key = point.at.isoformat()
                price = float(point.price)
                if cached.get(key) != price:
                    cached[key] = price
                    updated = True
            if price_buffer.prune(cached, now, horizon):
                updated = True
        return updated

    # MÉTHODE : FoxCatEnergyCoordinator._price_buffer_enabled — Le tampon de prix sert aux sources de bourse
    def _price_buffer_enabled(self) -> bool:
        """Vrai quand le tarif dépend de prix de marché reçus par Internet."""
        return self.settings.get("price_source") in {PRICE_SOURCE_DYNAMIC, PRICE_SOURCE_INTEGRATION}

    # MÉTHODE : FoxCatEnergyCoordinator._log_price_feed — Journalise le passage hors ligne / retour en ligne
    def _log_price_feed(self, feed: dict[str, Any]) -> None:
        state = str(feed.get("state"))
        if state == getattr(self, "_last_price_feed_state", None):
            return
        previous = getattr(self, "_last_price_feed_state", None)
        self._last_price_feed_state = state
        if previous is None:
            return
        if state == price_buffer.FEED_DEGRADED:
            _LOGGER.warning("Prix de bourse indisponibles et tampon épuisé : repli autoconsommation et confort.")
        elif state == price_buffer.FEED_BUFFER:
            _LOGGER.warning("Prix de bourse indisponibles : FoxCat continue avec le tampon local jusqu'à %s.", feed.get("buffer_until"))
        elif state == price_buffer.FEED_LIVE:
            _LOGGER.info("Prix de bourse de nouveau reçus en direct.")

    # MÉTHODE : FoxCatEnergyCoordinator._economic_export_points — Retourne la VALEUR économique de l'export, positive = recette.
    def _economic_export_points(
        self, prices: dict[str, Any], now: datetime
    ) -> list[PricePoint]:
        """Retourne la VALEUR économique de l'export, positive = recette."""
        regime = str(prices.get("regime", TARIFF_TOU))
        horizon = (
            DYNAMIC_ARBITRAGE_HORIZON_HOURS
            if regime == TARIFF_DYNAMIC
            else int(float(self.settings.get("economic_horizon_hours", 24.0)))
        )
        if self.settings.get("price_source") == PRICE_SOURCE_INTEGRATION:
            source_entity = self.config.get(CONF_PRICE_FORECAST_EXPORT) or self.config.get(CONF_PRICE_INJECTION)
            state = self.hass.states.get(source_entity) if source_entity else None
            if state is None or state.state in {"unknown", "unavailable", "none", ""}:
                raw = self._economic_series_from_entity(
                    source_entity,
                    source="DYNAMIC_EXPORT_RAW",
                    now=now,
                    horizon_hours=horizon,
                    preferred_price_keys=("injection",),
                )
                if raw:
                    source_name = str(source_entity or "").lower()
                    export_sign = (
                        DYNAMIC_EXPORT_POSITIVE_IS_REVENUE
                        if "luminus_luminus_dynamic" in source_name
                        else str(self.config.get(CONF_DYNAMIC_EXPORT_SIGN_CONVENTION, DYNAMIC_EXPORT_POSITIVE_IS_REVENUE))
                    )
                    factor = 1.0 if export_sign == DYNAMIC_EXPORT_POSITIVE_IS_REVENUE else -1.0
                    return merge_price_points(
                        [PricePoint(point.at, factor * point.price, "DYNAMIC_EXPORT_BACKUP") for point in raw]
                    )
        if not tariff_dimensions(self.settings).dynamic:
            value = prices.get("export_value")
            if not isinstance(value, (int, float)):
                return []
            return [
                PricePoint(now + timedelta(hours=hour), float(value), "NON_DYNAMIC_EXPORT")
                for hour in range(horizon + 1)
            ]
        if regime == TARIFF_TOU:
            value = prices.get("export_value")
            if not isinstance(value, (int, float)):
                return []
            return [
                PricePoint(now + timedelta(hours=hour), float(value), "HP_HC_EXPORT")
                for hour in range(horizon + 1)
            ]

        source_entity = self.config.get(CONF_PRICE_FORECAST_EXPORT) or self.config.get(CONF_PRICE_INJECTION)
        raw = self._economic_series_from_entity(
            source_entity, source="DYNAMIC_EXPORT_RAW", now=now, horizon_hours=horizon,
            preferred_price_keys=("injection",),
        )
        # Même convention effective que prices(), avec détection Luminus Dynamic.
        factor = self._export_sign_factor(source_entity)
        normalised = [PricePoint(p.at, factor * float(p.price), "DYNAMIC_EXPORT") for p in raw]
        current = prices.get("export_value")
        if isinstance(current, (int, float)):
            normalised.append(
                PricePoint(now.replace(minute=0, second=0, microsecond=0), float(current), "DYNAMIC_EXPORT_CURRENT")
            )
        return merge_price_points(normalised)

    # MÉTHODE : FoxCatEnergyCoordinator._economic_view — Construit la décision économique hors Energy Bus
    def _economic_view(
        self,
        snapshot: EnergySnapshot | None = None,
        *,
        prices: dict[str, Any] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Construit la décision économique hors Energy Bus.

        Cette couche peut autoriser/report­er le NOUVEAU démarrage automatique
        d'une charge flexible. Elle ne modifie ni PRI, ni Onduleur Core, ni
        machine à états des cycles et ne publie aucun message inter-cœurs.
        """
        now = now or dt_util.now()
        snap = snapshot or self.snapshot()
        tariff = prices or self.prices()
        import_points = self._economic_import_points(tariff, now)
        export_points = self._economic_export_points(tariff, now)
        boiler_thermal = self._boiler_thermal_view(snap)
        decision = evaluate_market(
            now=now,
            snapshot=snap,
            prices=tariff,
            settings=self.settings,
            import_points=import_points,
            export_points=export_points,
            boiler_thermal=boiler_thermal,
        ).as_dict()

        learning = self.machine_learning.view()
        cycles = self.machine_cycle_manager.snapshot(now)
        # Programmateur : l'échéance « prête pour » d'un programme armé est transmise aux planificateurs.
        planning_machines = self._planning_machines(now)
        recommendations: dict[str, Any] = {}
        for machine in self.controllable_machines:
            profile = learning.get(machine.machine_id, {})
            duration_s = profile.get("average_duration_s_10")
            energy_wh = profile.get("average_energy_wh_10")
            cycle = cycles.get(machine.machine_id, {})
            recommendations[machine.machine_id] = recommend_flexible_load(
                now=now,
                snapshot=snap,
                prices=tariff,
                settings=self.settings,
                import_points=import_points,
                duration_hours=(float(duration_s) / 3600.0) if isinstance(duration_s, (int, float)) and duration_s > 0 else None,
                energy_kwh=(float(energy_wh) / 1000.0) if isinstance(energy_wh, (int, float)) and energy_wh > 0 else None,
                active=bool(cycle.get("protected", False)),
                market_decision=decision,
            )
            recommendations[machine.machine_id]["name"] = machine.name
            recommendations[machine.machine_id]["profile_cycles"] = int(profile.get("total_cycles", 0) or 0)

        tomorrow_entity = self.config.get(CONF_PRICE_TOMORROW_AVAILABLE)
        tomorrow_available = self._is_on(tomorrow_entity) if tomorrow_entity else any(
            point.at.date() > now.date() for point in import_points
        )
        scheduler_active = bool(
            tariff_dimensions(self.settings).dynamic
            and str(self.settings.get("mode")) != MODE_MANUAL
            and bool(self.settings.get("economic_optimizer_enabled", True))
            and bool(self.settings.get("predictive_pricing_enabled", True))
        )
        day_ahead = build_dynamic_schedule(
            now=now,
            snapshot=snap,
            settings=self.settings,
            mode_dynamic_active=scheduler_active,
            import_points=import_points,
            export_points=export_points,
            machines=planning_machines,
            learning=learning,
            cycles=cycles,
            market_decision=decision,
            solar_forecast=self.solar_forecast,
            tomorrow_available=tomorrow_available,
        )
        # En mode Dynamique uniquement, le planner devient la source de vérité
        # pour l'autorisation de NOUVEAU départ. Les métriques économiques déjà
        # calculées restent exposées et sont enrichies, jamais supprimées.
        if day_ahead.get("active"):
            for machine_id, plan in (day_ahead.get("machines") or {}).items():
                rec = recommendations.setdefault(machine_id, {})
                rec["scheduler_decision"] = plan.get("decision")
                rec["scheduler_reason"] = plan.get("reason")
                rec["best_user_window_start"] = plan.get("best_start")
                rec["best_user_window_end"] = plan.get("best_end")
                rec["user_window_now"] = plan.get("user_window_now")
                rec["day_ahead_threshold_pct"] = day_ahead.get("threshold_pct")

        price_analysis = analyze_price_curve(now=now, import_points=import_points, export_points=export_points, settings=self.settings, tomorrow_available=tomorrow_available, current_buy=tariff.get("active_buy")) if tariff_dimensions(self.settings).dynamic else {"active":False,"mode":"INACTIF","state":"HORS_DYNAMIQUE","valid":True,"series":[]}
        peak_cfg = self._peak_config()
        peak_measured_w = peak_logic.measured_power_w(peak_cfg, house_w=snap.house_w, import_w=snap.import_w)
        peak_shaving_active = bool(
            peak_cfg.enabled
            and peak_cfg.block_flexible_starts
            and str(self.settings.get("mode")) != MODE_MANUAL
            and (
                self.load_shed_state.get("active")
                or (
                    peak_logic.breaker_limit_w(peak_cfg) is not None
                    and peak_logic.peak_signal(peak_cfg, peak_measured_w)
                )
            )
        )
        planner = build_flexible_load_plan(now=now,snapshot=snap,settings=self.settings,import_points=import_points,export_points=export_points,machines=planning_machines,learning=learning,cycles=cycles,price_analysis=price_analysis,solar_forecast=self.solar_forecast,boiler_thermal=boiler_thermal,boiler_user_override=str(self.core_state.get("boiler_user_override","AUTO")),peak_shaving_active=peak_shaving_active)
        dynamic_planner_is_authoritative = bool(
            tariff_dimensions(self.settings).dynamic
            and str(self.settings.get("mode")) != MODE_MANUAL
        )
        # Planificateur dynamique : toujours calculé en tarif dynamique (observation) ; il ne remplace
        # le plan des machines que si l'interrupteur « pilote les machines » est activé.
        dynamic_plan = build_dynamic_plan(
            now=now,
            snapshot=snap,
            settings=self.settings,
            dynamic_active=bool(tariff_dimensions(self.settings).dynamic),
            import_points=import_points,
            export_points=export_points,
            machines=planning_machines,
            learning=learning,
            cycles=cycles,
            solar_forecast=self.solar_forecast,
            previous=self._dynamic_plan_state,
            peak_shaving_active=peak_shaving_active,
            tomorrow_available=tomorrow_available,
        )
        if dynamic_plan.get("ready"):
            dynamic_plan["boiler"] = boiler_lane(
                planner.get("boiler"), None, source="PLANIFICATEUR_CHARGES",
                heating_min=(boiler_thermal or {}).get("heating_duration_h") and round(float(boiler_thermal["heating_duration_h"]) * 60),
            )
        dynamic_plan["pilot"] = bool(
            dynamic_plan.get("active")
            and dynamic_plan.get("ready")
            and dynamic_planner_is_authoritative
            and self.settings.get("dynamic_planner_enabled", False)
        )
        if dynamic_plan.get("ready"):
            self._dynamic_plan_state = dict(dynamic_plan.get("state") or {})
        # Planificateur bi-horaire : même principe (observation par défaut, interrupteur pour piloter).
        bihoraire_active = bool(
            tariff_dimensions(self.settings).structure == TARIFF_STRUCTURE_TOU
            and not tariff_dimensions(self.settings).dynamic
        )
        bihoraire_plan = build_bihoraire_plan(
            now=now,
            snapshot=snap,
            settings=self.settings,
            bihoraire_active=bihoraire_active,
            hp_price=tariff.get("hp_price") if isinstance(tariff.get("hp_price"), (int, float)) else None,
            hc_price=tariff.get("hc_price") if isinstance(tariff.get("hc_price"), (int, float)) else None,
            export_points=export_points,
            machines=planning_machines,
            learning=learning,
            cycles=cycles,
            solar_forecast=self.solar_forecast,
            previous=self._bihoraire_plan_state,
            peak_shaving_active=peak_shaving_active,
        )
        if bihoraire_plan.get("ready"):
            self._bihoraire_plan_state = dict(bihoraire_plan.get("state") or {})
        if bihoraire_plan.get("ready"):
            hc_windows = (
                [[p["start_ts"], p["end_ts"]] for p in bihoraire_plan.get("periods", []) if p["period"] == "HC"]
                if self.settings.get("boiler_allow_hc", True)
                else []
            )
            hc_ranges = [
                (int(p["start_ts"]), int(p["end_ts"])) for p in bihoraire_plan.get("periods", []) if p["period"] == "HC"
            ]
            boiler_schedule = plan_boiler_hc(
                now_ts=int(now.timestamp()),
                settings=self.settings,
                temp_c=snap.boiler_temp_c if getattr(snap, "boiler_temp_c", None) is not None else None,
                boiler_on=bool(snap.boiler_on),
                hc_windows=hc_ranges,
                mode=str(self.settings.get("mode")),
            )
            bihoraire_plan["boiler"] = boiler_lane(None, hc_windows, source="HEURES_CREUSES", schedule=boiler_schedule)
            bihoraire_plan["antilegionella"] = al_logic.plan(
                self._al_state,
                now_ts=now.timestamp(),
                settings=self.settings,
                temp_c=snap.boiler_temp_c if getattr(snap, "boiler_temp_c", None) is not None else None,
                hc_ranges=hc_ranges if self.settings.get("boiler_allow_hc", True) else [],
                heat_rate_c_per_h=float(self.settings.get("boiler_heat_rate_c_per_h", 6.0) or 6.0),
                last_done_at=self._al_last_done,
            )
        bihoraire_plan["pilot"] = bool(
            bihoraire_plan.get("ready")
            and str(self.settings.get("mode")) != MODE_MANUAL
            and self.settings.get("bihoraire_planner_enabled", False)
        )
        if bihoraire_plan["pilot"]:
            for mid, plan_entry in (bihoraire_plan.get("machines") or {}).items():
                rec = recommendations.setdefault(mid, {})
                rec["allow_start"] = bool(plan_entry.get("allow_start_now", False))
                rec["scheduler_decision"] = plan_entry.get("decision")
                rec["scheduler_reason"] = plan_entry.get("reason")
        if dynamic_plan["pilot"]:
            planner["machines"] = {**(planner.get("machines") or {}), **dynamic_plan["machines"]}
            planner["timeline"] = dynamic_plan.get("timeline") or planner.get("timeline", [])
            planner["loads"] = {**(planner.get("loads") or {}), **dynamic_plan["machines"]}
        for mid,plan in (planner.get("machines") or {}).items():
            rec = recommendations.setdefault(mid, {})
            if dynamic_planner_is_authoritative:
                rec["allow_start"] = bool(plan.get("allow_start_now", False))
            else:
                rec["allow_start"] = bool(plan.get("allow_start_now", rec.get("allow_start", False)))
            rec["scheduler_decision"] = plan.get("decision")
            rec["scheduler_reason"] = plan.get("reason")
        if dynamic_planner_is_authoritative and not planner.get("active"):
            for machine in self.controllable_machines:
                recommendations.setdefault(machine.machine_id, {})["allow_start"] = False

        # Synchronisation plan ↔ prises : état réel de la prise face à ce que le plan attend.
        regulating = bool(self.settings.get("regulation_active")) and str(self.settings.get("mode")) != MODE_MANUAL
        for plan_obj in (dynamic_plan, bihoraire_plan):
            if not plan_obj.get("ready"):
                continue
            for machine in self.controllable_machines:
                entry = (plan_obj.get("machines") or {}).get(machine.machine_id)
                if entry is None or not machine.switch_entity:
                    continue
                socket = self.hass.states.get(machine.switch_entity)
                state = socket.state if socket is not None else None
                management = bool(self.settings.get(machine.setting_key, machine.automatic_default)) and bool(
                    self.settings.get("device_machines_enabled", True)
                )
                expected = rules.socket_should_be_on(
                    management=management,
                    cycle_active=bool((cycles.get(machine.machine_id) or {}).get("protected")),
                    allowed=machine_allowed(machine, now),
                    allow_start_now=bool(entry.get("allow_start_now")),
                )
                entry["socket_state"] = state
                entry["machine_mode"] = self.machine_mode(machine)
                entry["socket_expected"] = "on" if expected else "off"
                if self.machine_mode(machine) == mmode.MACHINE_MODE_OFF:
                    entry["socket_sync"] = "ARRET"
                elif not (management and regulating):
                    entry["socket_sync"] = "NON_GERE"
                elif not plan_obj.get("pilot"):
                    entry["socket_sync"] = "HORS_PILOTE"
                else:
                    entry["socket_sync"] = rules.socket_sync_status(expected, state)

        # Programmateur : chaque machine d'un plan porte son état d'attente / son programme (lecture seule pour les dashboards).
        machines_by_id = {machine.machine_id: machine for machine in self.controllable_machines}
        for plan_obj in (planner, dynamic_plan, bihoraire_plan):
            for mid, plan_entry in (plan_obj.get("machines") or {}).items():
                if isinstance(plan_entry, dict) and mid in machines_by_id:
                    plan_entry["deferred"] = self.machine_deferred_view(machines_by_id[mid])
                    # Programme confirmé : le planificateur affiche le départ calculé avec la durée de la machine,
                    # donc une fin à l'heure demandée (sans programme, le plan reste celui du planificateur).
                    entry = self.machine_deferred.get(mid) or {}
                    override = mdef.plan_override(entry.get("program")) if entry.get("pending") else {}
                    if override:
                        plan_entry.update(override)
                        plan_entry["decision"] = "WAIT"
                        plan_entry["reason"] = (
                            f"Programmateur : départ {mdef.hhmm(mdef.parse_iso(override['planned_start']))}, "
                            f"fin {mdef.hhmm(mdef.parse_iso(override['planned_end']))}."
                        )

        future_export_prices = [point.price for point in export_points if point.at > now]
        vpp = evaluate_trade(
            tariff.get("active_buy"),
            future_export_prices,
            battery_wear_eur_kwh=self.config.get(CONF_BATTERY_DEGRADATION_COST_EUR_KWH, 0.0),
            vehicle_wear_eur_kwh=self.config.get(CONF_EV_DEGRADATION_COST_EUR_KWH, 0.0),
        )
        best_export = max(export_points, key=lambda p: p.price) if export_points else None
        worst_export = min(export_points, key=lambda p: p.price) if export_points else None
        return {
            "decision": decision,
            "boiler_thermal": boiler_thermal,
            "machines": recommendations,
            "day_ahead": day_ahead,
            "price_analyzer": price_analysis,
            "planner": planner,
            "dynamic_planner": dynamic_plan,
            "bihoraire_planner": bihoraire_plan,
            "vpp": vpp,
            "forecast": {
                "import_points": len(import_points),
                "export_points": len(export_points),
                "best_export_value_eur_kwh": best_export.price if best_export else None,
                "best_export_at": best_export.at.isoformat() if best_export else None,
                "worst_export_value_eur_kwh": worst_export.price if worst_export else None,
                "worst_export_at": worst_export.at.isoformat() if worst_export else None,
                "horizon_hours": int(float(self.settings.get("economic_horizon_hours", 24.0))),
                "source_import": self.config.get(CONF_PRICE_FORECAST_IMPORT) or ("HP/HC calculé" if str(tariff.get("regime")) == TARIFF_TOU else self.config.get(CONF_PRICE_CURRENT)),
                "source_export": self.config.get(CONF_PRICE_FORECAST_EXPORT) or ("Prix fixe" if str(tariff.get("regime")) == TARIFF_TOU else self.config.get(CONF_PRICE_INJECTION)),
            },
        }


    # MÉTHODE : FoxCatEnergyCoordinator._apply_dynamic_boiler_arbitrage — Applique l'arbitrage Day-Ahead au Boiler, uniquement en mode DYNAMIQUE
    def _apply_dynamic_boiler_arbitrage(
        self, snapshot: EnergySnapshot, intent: BoilerIntent, economic_view: dict[str, Any]
    ) -> BoilerIntent:
        """Applique l'arbitrage Day-Ahead au Boiler, uniquement en mode DYNAMIQUE.

        Les sécurités CORE et les overrides utilisateur sont traités avant cet
        appel. Lorsque le kill-switch prédictif est coupé ou que le moteur est en
        repli standard, l'intention historique est restituée sans modification.
        """
        if str(self.settings.get("mode")) != MODE_DYNAMIC:
            return intent
        if str(self.settings.get("tariff_regime")) != TARIFF_DYNAMIC:
            return intent
        if not bool(self.settings.get("predictive_pricing_enabled", True)):
            return intent
        decision = dict(economic_view.get("decision", {}) or {})
        if bool(decision.get("dynamic_fallback")) or not decision.get("dynamic_price_band"):
            return intent
        if intent.origin in {"SECURITE", "UTILISATEUR"}:
            return intent

        normal = float(self.settings.get("boiler_temp_normal_c", 45.0))
        minimum = float(self.settings.get("boiler_temp_start_c", 43.0))
        element_w = float((economic_view.get("boiler_thermal") or {}).get("element_power_w") or self.settings.get("boiler_power_w", 1800.0))
        band = str(decision.get("dynamic_price_band"))
        index = decision.get("dynamic_price_index")
        position_pct = decision.get("dynamic_curve_position_pct")
        favorable_threshold_pct = max(5.0, min(60.0, float(self.settings.get("dynamic_favorable_position_pct", 30.0))))
        favorable_now = bool(isinstance(position_pct, (int, float)) and float(position_pct) <= favorable_threshold_pct)
        current_buy = decision.get("current_buy_eur_kwh")
        negative_threshold = float(self.settings.get("dynamic_grid_charge_threshold_eur_kwh", 0.0))
        negative_enabled = bool(self.settings.get("dynamic_negative_price_charge_enabled", True))
        negative_price = isinstance(current_buy, (int, float)) and float(current_buy) < negative_threshold

        # V1.6.158 — coût marginal Boiler : la part solaire consommée localement
        # vaut son coût d'opportunité de réinjection, la part réseau vaut le prix
        # d'achat. On compare ce mélange au créneau Boiler futur réservé.
        export_value = decision.get("export_value_eur_kwh")
        reserved_avg = decision.get("boiler_reserved_avg_price_eur_kwh")
        export_value = float(export_value) if isinstance(export_value, (int, float)) else 0.0
        current_buy_f = float(current_buy) if isinstance(current_buy, (int, float)) else None
        solar_fraction = min(max(float(snapshot.export_w), 0.0), max(element_w, 1.0)) / max(element_w, 1.0)
        effective_boiler_cost = None
        if current_buy_f is not None:
            effective_boiler_cost = solar_fraction * export_value + (1.0 - solar_fraction) * current_buy_f
        future_reference = float(reserved_avg) if isinstance(reserved_avg, (int, float)) else None
        marginal_margin = float(self.settings.get("economic_min_saving_eur_kwh", 0.02))
        solar_mix_favorable = bool(
            solar_fraction > 0.0
            and effective_boiler_cost is not None
            and (future_reference is None or effective_boiler_cost <= future_reference + marginal_margin)
        )

        # Confort ECS minimum : priorité absolue, même en haut de courbe.
        if snapshot.boiler_temp_c < minimum:
            return BoilerIntent(
                BOILER_HEAT_45,
                f"Dynamique Day-Ahead : confort ECS prioritaire ({snapshot.boiler_temp_c:.1f} °C < {minimum:.1f} °C), indice={index}.",
                "DYNAMIC_ECS_PRIORITE",
            )

        # Compatibilité V1.6.156 : le réglage historique « charge réseau si
        # prix dynamique négatif » reste souverain dans le régime dynamique.
        # S'il est autorisé, on conserve l'intention historique (y compris le
        # stockage 65 °C). S'il est interdit, un prix négatif ne peut pas, à lui
        # seul, provoquer une charge réseau via la nouvelle réservation Day-Ahead.
        if negative_price and negative_enabled and intent.origin == "PRIX_NEGATIF_RESEAU":
            return intent

        if negative_price and not negative_enabled:
            if snapshot.export_w >= max(element_w, 1.0):
                return BoilerIntent(
                    BOILER_HEAT_45,
                    f"Prix dynamique sous le seuil mais charge réseau négative désactivée : surplus local {snapshot.export_w:.0f} W suffisant pour la résistance {element_w:.0f} W.",
                    "DYNAMIC_SURPLUS_STRICT",
                )
            return BoilerIntent(
                BOILER_STOP if snapshot.boiler_on else BOILER_NONE,
                "Prix dynamique sous le seuil mais charge réseau négative désactivée : attente sans prélèvement réseau.",
                "DYNAMIC_NEGATIVE_DISABLED",
            )

        boost_target = float(self.settings.get("boiler_temp_boost_c", 65.0))
        self_consumption_advantage = decision.get("self_consumption_advantage_eur_kwh")
        solar_boost = bool(
            snapshot.export_w >= max(element_w, 1.0)
            and (
                not isinstance(self_consumption_advantage, (int, float))
                or float(self_consumption_advantage) >= -float(self.settings.get("economic_export_margin_eur_kwh", 0.01))
            )
        )
        # V1.6.159 : stockage thermique uniquement en mode Dynamique. Un gros
        # surplus solaire ou une position sous le seuil utilisateur peut charger
        # jusqu'à la consigne BOOST, sans jamais contourner la sécurité 68 °C.
        if snapshot.boiler_temp_c < boost_target and solar_boost:
            return BoilerIntent(
                BOILER_BOOST_65,
                f"Dynamique : boost autoconsommation, surplus {snapshot.export_w:.0f} W couvre la résistance {element_w:.0f} W.",
                "DYNAMIC_BOOST_SOLAIRE",
            )
        if snapshot.boiler_temp_c < boost_target and favorable_now:
            return BoilerIntent(
                BOILER_BOOST_65,
                f"Dynamique : boost Day-Ahead, position {float(position_pct):.1f} % <= seuil {favorable_threshold_pct:.1f} %.",
                "DYNAMIC_BOOST_PRIX",
            )

        if snapshot.boiler_temp_c >= normal:
            return BoilerIntent(
                BOILER_STOP if snapshot.boiler_on else BOILER_NONE,
                "Dynamique Day-Ahead : température de confort atteinte hors fenêtre de boost.",
                "DYNAMIC_DAY_AHEAD",
            )

        if bool(decision.get("boiler_charge_now")):
            return BoilerIntent(
                BOILER_HEAT_45,
                f"Dynamique Day-Ahead : créneau Boiler réservé actif (indice={index}, plage={band}).",
                "DYNAMIC_RESERVATION",
            )

        if band == "MEDIAN":
            if snapshot.export_w >= max(element_w, 1.0):
                return BoilerIntent(
                    BOILER_HEAT_45,
                    f"Dynamique médiane : surplus local {snapshot.export_w:.0f} W couvre la résistance {element_w:.0f} W.",
                    "DYNAMIC_SURPLUS_STRICT",
                )
            if solar_mix_favorable:
                return BoilerIntent(
                    BOILER_HEAT_45,
                    f"Dynamique médiane : mélange solaire/réseau financièrement pertinent ({effective_boiler_cost:.3f} €/kWh effectif, référence future {future_reference if future_reference is not None else float('nan'):.3f} €/kWh).",
                    "DYNAMIC_COUT_MARGINAL",
                )
            return BoilerIntent(
                BOILER_STOP if snapshot.boiler_on else BOILER_NONE,
                "Dynamique médiane : coût marginal actuel moins favorable que le créneau futur, attente.",
                "DYNAMIC_COUT_MARGINAL",
            )

        if band == "HAUT":
            if solar_mix_favorable:
                return BoilerIntent(
                    BOILER_HEAT_45,
                    f"Dynamique haut de courbe : le solaire réduit suffisamment le coût marginal ({effective_boiler_cost:.3f} €/kWh) pour chauffer sans attendre.",
                    "DYNAMIC_COUT_MARGINAL",
                )
            return BoilerIntent(
                BOILER_STOP if snapshot.boiler_on else BOILER_NONE,
                f"Dynamique Day-Ahead : haut de courbe (indice={index}), charge réseau Boiler reportée hors confort minimum.",
                "DYNAMIC_PRIX_HAUT",
            )

        # Bas de courbe mais hors bloc réservé : le solaire peut rendre le coût
        # marginal meilleur que le bloc théorique futur.
        if band == "BAS":
            if solar_mix_favorable:
                return BoilerIntent(
                    BOILER_HEAT_45,
                    f"Dynamique bas de courbe : coût marginal solaire/réseau {effective_boiler_cost:.3f} €/kWh favorable, chauffe avancée.",
                    "DYNAMIC_COUT_MARGINAL",
                )
            return BoilerIntent(
                BOILER_STOP if snapshot.boiler_on else BOILER_NONE,
                "Dynamique Day-Ahead : bas de courbe mais hors créneau optimal, attente du meilleur coût marginal.",
                "DYNAMIC_RESERVATION",
            )
        return intent

    # MÉTHODE : FoxCatEnergyCoordinator._set_core_phase — Set core phase
    def _set_core_phase(self, phase: str, reason: str = "") -> None:
        valid = {PHASE_ACQUISITION, PHASE_DECISION, PHASE_WAIT_ACK}
        previous = str(self.core_state.get("phase", PHASE_ACQUISITION))
        if phase not in valid:
            self.core_state["fsm_status"] = "ERREUR_PHASE"
            phase = PHASE_ACQUISITION
        if previous != phase:
            self.core_state["fsm_transition_count"] = int(self.core_state.get("fsm_transition_count", 0)) + 1
            self.core_state["fsm_last_transition_at"] = dt_util.now()
            self.core_state["fsm_last_transition"] = f"{previous} -> {phase}"
        self.core_state["phase"] = phase
        self.core_state["fsm_status"] = "OK"
        if reason:
            self.core_state["last_reason"] = reason

    # MÉTHODE : FoxCatEnergyCoordinator.reset_core — Reset core
    def reset_core(self, reason: str) -> None:
        self._set_core_phase(PHASE_ACQUISITION, reason)
        self.core_state.update(
            {
                "ack": ACK_IDLE,
                "pending_action": "NONE",
                "pending_delta": 0.0,
                "ack_error": 0.0,
            }
        )

    # MÉTHODE : FoxCatEnergyCoordinator.async_set_setting — traitement asynchrone : set setting
    async def async_set_setting(self, key: str, value: Any) -> None:
        if key == "mode":
            await self.async_set_mode(str(value))
            return

        if key == "regulation_active" and bool(value) and not bool(
            self.settings.get("device_meter_enabled", True)
        ):
            value = False
            self.core_state["last_reason"] = (
                "Activation refusée : le compteur réseau est désactivé."
            )
        if key == "pri_enabled" and bool(value) and not bool(
            self.settings.get("device_inverter_enabled", True)
        ):
            value = False

        if key in TARIFF_SELECTOR_KEYS:
            # Contrat et structure sont les deux seuls axes : les autres clés en sont déduites,
            # comme dans l'écran « Contrat et réseau », pour que listes et menu ne divergent jamais.
            updates = tariff_updates_for(self.settings, key, value)
            self.settings.update(updates)
            value = updates[key]

        self.settings[key] = value

        if key in {"boiler_temp_safety_c", "boiler_temp_boost_c", "boiler_temp_normal_c"}:
            capped = reconcile_boiler_temperatures(self.settings)
            if capped:
                names = ", ".join(f"{k}={v:.1f}→{self.settings[k]:.1f} °C" for k, v in capped.items())
                self.core_state["last_reason"] = f"Réglage ramené sous la sécurité du boiler ({names})."
                _LOGGER.warning("Températures boiler incohérentes avec la sécurité : %s", names)

        if key == "regulation_active":
            if value:
                self.reset_core("Régulation FoxCat activée : acquisition requise.")
                await self.async_release_pri_100("Activation de la régulation : point de départ sûr à 100 %.")
                if str(self.settings.get("mode")) != MODE_MANUAL:
                    await self.async_reconcile_machines()
            else:
                self.reset_core("Régulation FoxCat désactivée.")
                if self._pri_task and not self._pri_task.done():
                    self._pri_task.cancel()
                await self.async_release_pri_100("Régulation désactivée : onduleur libéré à 100 %.")
                # A-26 : un V2H en décharge s'arrête avec la régulation.
                await self._evaluate_v2h(self.snapshot())

        if key == "high_load_shed_enabled" and not value:
            self._high_load_since = None
            self._high_load_below_since = None
            if self.load_shed_state.get("active"):
                self.load_shed_state.update({"active": False, "reason": "Délestage désactivé", "triggered_at": None})
                if str(self.settings.get("mode")) != MODE_MANUAL:
                    await self.async_reconcile_machines()

        if key == "pri_enabled" and not value:
            if self._pri_task and not self._pri_task.done():
                self._pri_task.cancel()
            await self.async_release_pri_100("PRI désactivé par l'utilisateur.")

        if key in {"washer_enabled", "dryer_enabled", "dishwasher_enabled"}:
            await self.async_reconcile_machines()

        if key == "tariff_regime":
            self.reset_core(f"Régime tarifaire modifié vers {value} : nouvelle acquisition demandée.")

        if key in {"predictive_pricing_enabled", "solar_forecast_arbitrage", "dynamic_favorable_position_pct", "dynamic_high_position_pct"}:
            # Réglages Day-Ahead dédiés au mode Dynamique : aucun effet sur HP/HC.
            if (
                str(self.settings.get("mode")) == MODE_DYNAMIC
                and str(self.settings.get("tariff_regime")) == TARIFF_DYNAMIC
            ):
                self.reset_core(f"Option dynamique {key}={bool(value)} : nouvelle acquisition demandée.")
                if str(self.settings.get("mode")) != MODE_MANUAL:
                    await self.async_reconcile_machines()

        if key in {"weather_advice_enabled", "weather_boiler_hold_enabled", "weather_hold_floor_c", "weather_min_confidence_pct"}:
            await self.async_refresh_weather()

        if key == "persistent_status_notification_enabled" and not bool(value):
            persistent_notification.async_dismiss(
                self.hass, f"foxcat_energy_status_{self.entry.entry_id}"
            )
            self._status_notification_last_signature = None

        await self._async_save()

        # HP/HC prices are configuration-backed since V1.2.2.  Keep the
        # editable number entities for backwards compatibility, but mirror any
        # change they make into ConfigEntry options so the dedicated tariff
        # page and the entities always survive restarts with the same value.
        if key in {*TIME_SETTING_KEYS, CONF_TARIFF_FIXED_INJECTION_PRICE}:
            options = dict(self.entry.options)
            if options.get(key) != value:
                options[key] = value
                self.config[key] = value
                self.hass.config_entries.async_update_entry(self.entry, options=options)

        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator.async_apply_settings_profile — traitement asynchrone : apply settings profile
    async def async_apply_settings_profile(self, values: dict[str, Any]) -> None:
        was_regulating = bool(self.settings.get("regulation_active"))
        was_pri_enabled = bool(self.settings.get("pri_enabled"))
        was_boiler_on = self.snapshot().boiler_on
        self.settings.update(values)
        reconcile_boiler_temperatures(self.settings)
        self._normalize_machine_modes()
        if not bool(self.settings.get("device_meter_enabled", True)):
            self.settings["regulation_active"] = False
        if not bool(self.settings.get("device_inverter_enabled", True)):
            self.settings["pri_enabled"] = False

        regulation_active = bool(self.settings.get("regulation_active"))
        pri_enabled = bool(self.settings.get("pri_enabled"))
        boiler_enabled = bool(self.settings.get("boiler_enabled")) and bool(
            self.settings.get("device_boiler_enabled", True)
        )

        self.reset_core("Profil de réglages appliqué : acquisition de sécurité requise.")
        if (was_regulating and not regulation_active) or (was_pri_enabled and not pri_enabled):
            if self._pri_task and not self._pri_task.done():
                self._pri_task.cancel()
            await self.async_release_pri_100("Profil appliqué : onduleur libéré à 100 %.")
        elif not was_regulating and regulation_active:
            await self.async_release_pri_100("Profil appliqué : démarrage depuis un point sûr à 100 %.")

        if was_boiler_on and not boiler_enabled:
            await self.async_command_boiler(
                BOILER_STOP,
                "Profil appliqué : fonction Boiler désactivée.",
                "UTILISATEUR",
            )
        if str(self.settings.get("mode")) != MODE_MANUAL:
            await self.async_reconcile_machines()
        await self._async_save()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator.async_set_mode — traitement asynchrone : set mode
    async def async_set_mode(self, mode: str) -> None:
        canonical=MODE_ALIASES.get(mode,mode)
        if canonical not in MODES: canonical=MODE_ECO
        self.settings["mode"]=canonical
        self.reset_core(f"Comportement EMS modifié vers {canonical}.")
        if canonical==MODE_MANUAL:
            self.core_state["last_reason"]="Manuel : actions économiques automatiques suspendues ; mesures, comptabilité et sécurités conservées."
            # Le PRI ne travaille pas en Manuel : repartir d'un point sûr à 100 % plutôt que de laisser un bridage automatique en place.
            if self.settings.get("pri_enabled") and self._rrcr_level() not in (100, -1):
                await self.async_release_pri_100("Passage en Manuel : onduleur libéré à 100 %.")
            # A-26 : le V2H ne travaille pas en Manuel : arrêt s'il était en décharge.
            await self._evaluate_v2h(self.snapshot())
        else:
            self.core_state["last_reason"]=f"Comportement {canonical} actif."
            if self.settings.get("regulation_active"): await self.async_reconcile_machines()
        await self._async_save(); self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator.async_set_pri_manual_level — Force un niveau RRCR uniquement lorsque le mode Manuel est actif.
    async def async_set_pri_manual_level(self, level: int) -> None:
        """Force un niveau RRCR uniquement lorsque le mode Manuel est actif."""
        if str(self.settings.get("mode")) != MODE_MANUAL:
            self.core_state["last_reason"] = "Commande PRI manuelle refusée : le mode EMS n'est pas Manuel."
            self.async_set_updated_data(self._build_data())
            return
        level = int(level)
        if level not in RRCR_LEVEL_TO_CODE:
            self.core_state["last_reason"] = f"Commande PRI manuelle invalide : {level} %."
            self.async_set_updated_data(self._build_data())
            return
        ok = await self._apply_rrcr_level(level)
        expected = RRCR_LEVEL_TO_CODE[level]
        confirmed = ok and await self._wait_rrcr_code(expected, timeout=5.0)
        code = self._rrcr_code()
        if confirmed and code == expected:
            self.pri_state.update({
                "current_level": level,
                "target_level": level,
                "code": code,
                "direction": "manuel",
                "ack_rrcr": "OK",
                "last_reason": f"Mode Manuel : niveau PRI forcé à {level} %.",
            })
            self.core_state["last_reason"] = f"Mode Manuel : onduleur PRI réglé à {level} %."
        else:
            self.pri_state["ack_rrcr"] = "FAILED"
            self.pri_state["last_reason"] = f"Échec commande manuelle PRI {level} % : code lu {code}, attendu {expected}."
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator.async_handle_inverter_grid_frame — Onduleur Core : une décision immédiate pour chaque publication réseau
    async def async_handle_inverter_grid_frame(
        self,
        source_entity: str = "",
        *,
        snapshot: EnergySnapshot | None = None,
        frame_id: int | None = None,
        frame_serial: int | None = None,
        frame_at: datetime | None = None,
    ) -> None:
        """Onduleur Core : une décision immédiate pour chaque publication réseau.

        La décision ne contient plus d'attente de commande physique : le moteur
        RRCR possède son propre worker et converge vers la dernière consigne.
        Ainsi aucune trame réseau ne reste derrière une commutation de relais.
        """
        if snapshot is None:
            snapshot = self.snapshot()
        now = frame_at or dt_util.now()
        if frame_id is None or frame_serial is None:
            # Voie legacy sans métronome : crée une trame autonome.
            async with self._frame_dispatch_lock:
                self._frame_id += 1
                self._frame_serial += 1
                frame_id = self._frame_id
                frame_serial = self._frame_serial
                self.energy_bus.on_grid_frame(
                    frame_id, now, source=source_entity or "legacy", frame_serial=frame_serial,
                    grid_net_w=snapshot.grid_net_w, pv_w=snapshot.pv_w, house_w=snapshot.house_w,
                    import_w=snapshot.import_w, export_w=snapshot.export_w, valid=snapshot.valid,
                    boiler_power_w=snapshot.boiler_power_w, boiler_temp_c=snapshot.boiler_temp_c,
                    boiler_on=snapshot.boiler_on, machine_active=snapshot.machine_active,
                    mode=str(self.settings.get("mode")),
                    network_policy=str(self.settings.get("network_policy")),
                )

        async with self._inverter_reduction_lock:
            # Le numéro de série courant suit la trame réellement traitée pour ACK N+1.
            self.pri_state["last_30s_tick"] = now
            self.pri_state["frame_id"] = int(frame_id)
            self.pri_state["decision_tick_count"] = int(self.pri_state.get("decision_tick_count", 0)) + 1
            self.pri_state["frame_source"] = source_entity or "réseau"
            self.pri_state["last_grid_frame_at"] = now
            self.pri_state["last_frame_received_at"] = dt_util.now()
            self.pri_state["processed_frame_count"] = int(self.pri_state.get("processed_frame_count", 0)) + 1

            pending_bus_ids: list[int] = []
            while (pending_bus := self.energy_bus.pending_for("ONDULEUR")) is not None:
                pending_bus_ids.append(pending_bus.message_id)
                self.energy_bus.acknowledge_pending(
                    target="ONDULEUR", now=dt_util.now(), processed=False,
                    reason=f"Message reçu sur trame {frame_id}.",
                )

            if not snapshot.valid:
                self.pri_state["guard_reason"] = "snapshot_invalide"
                self.pri_state["last_reason"] = "Onduleur Core : trame reçue, snapshot énergétique invalide."
                for pending_bus_id in pending_bus_ids:
                    self.energy_bus.mark_nok(
                        pending_bus_id, by="ONDULEUR", now=dt_util.now(),
                        reason="Snapshot énergétique invalide.", busy=True,
                    )
                self.energy_bus.publish_inverter_state(
                    status="SNAPSHOT_INVALIDE", frame_id=frame_id, frame_at=now
                )
                self.energy_bus.mark_frame_core(
                    frame_id, "ONDULEUR", "NOK", now=dt_util.now(),
                    reason=self.pri_state["last_reason"],
                )
                self.async_set_updated_data(self._build_data(snapshot))
                return

            # Validation N+1 puis nouvelle décision, toujours sur le snapshot de CETTE trame.
            await self._validate_pending_pri_on_frame(snapshot, frame_serial=int(frame_serial))
            pri_result = await self._run_pri_frame(
                snapshot, frame_id=int(frame_id), frame_serial=int(frame_serial)
            )

            for pending_bus_id in pending_bus_ids:
                if pri_result == "PROCESSED":
                    self.energy_bus.mark_processed(
                        pending_bus_id, by="ONDULEUR", now=dt_util.now(),
                        reason=f"Message traité sur trame {frame_id}; décision PRI calculée.",
                    )
                else:
                    self.energy_bus.mark_nok(
                        pending_bus_id, by="ONDULEUR", now=dt_util.now(),
                        reason=f"Message reçu mais non traitable : {pri_result}.", busy=True,
                    )

            # Le corps Onduleur annonce sa décision au corps EMS via Energy Bus.
            self.energy_bus.publish_message(
                source="ONDULEUR", target="EMS", action=f"PRI_{pri_result}", delta_w=0.0,
                now=dt_util.now(), frame_id=int(frame_id),
                current_level=self.pri_state.get("current_level"),
                target_level=self.pri_state.get("target_level"),
                direction=self.pri_state.get("direction"),
                reason=self.pri_state.get("last_reason", ""),
            )
            self.energy_bus.mark_frame_core(
                int(frame_id), "ONDULEUR", pri_result, now=dt_util.now(),
                reason=str(self.pri_state.get("last_reason", "")),
            )
            self.pri_state["last_decision_at"] = dt_util.now()
            self.async_set_updated_data(self._build_data(snapshot))


    # MÉTHODE : FoxCatEnergyCoordinator.async_handle_house_frame — EMS Core : traite la même trame/snapshot que le corps Onduleur
    async def async_handle_house_frame(
        self,
        *,
        snapshot: EnergySnapshot | None = None,
        frame_id: int | None = None,
        frame_serial: int | None = None,
        frame_at: datetime | None = None,
        source_entity: str = "",
    ) -> None:
        """EMS Core : traite la même trame/snapshot que le corps Onduleur.

        Les resets périodiques Smappee peuvent rendre brièvement les capteurs
        unknown/unavailable. Ces événements ne sont pas des trames EMS :
        - aucun frame_id n'est consommé ;
        - aucun ACK PRI N+1 n'est validé/échoué ;
        - l'intégrale PI est conservée ;
        - le niveau PRI est conservé ;
        - l'état du délestage est conservé ;
        - les cycles protégés et le boiler ne sont pas modifiés par optimisation.
        Après le retour des mesures, une trame complète de stabilisation est
        exigée avant de reprendre les décisions énergétiques.
        """
        async with self._core_lock:
            if snapshot is None:
                snapshot = self.snapshot()
            now = frame_at or dt_util.now()
            effective_frame_id = int(frame_id or self._frame_id)
            self.core_state["last_frame_id"] = effective_frame_id
            self.core_state["last_frame_received_at"] = dt_util.now()
            self.core_state["processed_frame_count"] = int(self.core_state.get("processed_frame_count", 0)) + 1

            pending_bus_ids: list[int] = []
            while (pending_bus := self.energy_bus.pending_for("EMS")) is not None:
                pending_bus_ids.append(pending_bus.message_id)
                self.energy_bus.acknowledge_pending(
                    target="EMS", now=dt_util.now(), processed=False,
                    reason=f"Message reçu sur trame {effective_frame_id}.",
                )

            if not snapshot.valid:
                self._sensor_reset_active = True
                self._valid_frames_after_reset = 0
                self.core_state["last_reason"] = (
                    "Reset/indisponibilité capteurs : décisions EMS gelées, "
                    "PRI/ACK/délestage conservés."
                )
                self.pri_state["last_reason"] = (
                    "Mesures transitoirement invalides : PRI conservé, "
                    "état PRI conservé, attente d'une trame complète."
                )
                for pending_bus_id in pending_bus_ids:
                    self.energy_bus.mark_nok(
                        pending_bus_id, by="EMS", now=dt_util.now(),
                        reason="Snapshot énergétique invalide.", busy=True,
                    )
                self.energy_bus.mark_frame_core(
                    effective_frame_id, "EMS", "NOK", now=dt_util.now(),
                    reason=self.core_state["last_reason"],
                )
                self.async_set_updated_data(self._build_data(snapshot))
                return

            if self._sensor_reset_active:
                self._valid_frames_after_reset += 1
                if self._valid_frames_after_reset < 2:
                    # Première trame valide après reset = stabilisation seulement.
                    self.core_state["last_reason"] = (
                        "Capteurs revenus : première trame valide de stabilisation, "
                        "aucune décision énergétique."
                    )
                    self.pri_state["last_reason"] = (
                        "Reprise capteurs : stabilisation N0, PRI inchangé."
                    )
                    for pending_bus_id in pending_bus_ids:
                        self.energy_bus.mark_processed(
                            pending_bus_id, by="EMS", now=dt_util.now(),
                            reason=f"Trame {effective_frame_id} utilisée comme stabilisation.",
                        )
                    self.energy_bus.publish_message(
                        source="EMS", target="ONDULEUR", action="CORE_STABILISATION", delta_w=0.0,
                        now=dt_util.now(), frame_id=effective_frame_id,
                        reason=self.core_state["last_reason"],
                    )
                    self.energy_bus.mark_frame_core(
                        effective_frame_id, "EMS", "STABILISATION", now=dt_util.now(),
                        reason=self.core_state["last_reason"],
                    )
                    self.async_set_updated_data(self._build_data(snapshot))
                    return
                self._sensor_reset_active = False
                self._valid_frames_after_reset = 0
                self.reset_core("Capteurs stabilisés après reset : reprise du CORE.")

            # Le frame_id de réduction onduleur est géré par sa boucle dédiée.
            self.core_state["last_frame"] = snapshot.timestamp

            # Comptabilité énergétique : observe la trame, sans influencer le CORE.
            accounting_appliances = self.machine_states()
            for item in accounting_appliances:
                item["managed"] = bool(item.get("automatic"))
            accounting_appliances.append({
                "id": "boiler",
                "name": "Chauffe-eau",
                "power_w": snapshot.boiler_power_w,
                "managed": bool(self.settings.get("regulation_active")),
            })
            virtual_prices = self.prices()
            import_points = export_points = ()
            if self.virtual_assets.config.enabled:
                import_points = self._economic_import_points(virtual_prices, snapshot.timestamp)
                export_points = self._economic_export_points(virtual_prices, snapshot.timestamp)
            self.virtual_assets.observe_snapshot(
                timestamp=snapshot.timestamp,
                house_w=snapshot.house_w,
                pv_w=snapshot.pv_w,
                prices=virtual_prices,
                settings=self.settings,
                import_points=import_points,
                export_points=export_points,
            )
            if self.accounting.process(snapshot, self.prices(), accounting_appliances):
                self.hass.async_create_task(self._async_save())
            if self.series.process(snapshot, virtual_prices):
                self._series_store.async_delay_save(self.series.dump, SERIES_SAVE_DELAY_S)

            # Décalage de consigne : recalculé à chaque trame, seulement s'il est activé
            # (ou s'il reste un décalage à rétablir). Les commandes partent en tâche de fond.
            await self._async_run_heating(snapshot, "trame réseau", background=True)

            if bool(self.settings.get("regulation_active")):
                # CORE EMS uniquement. Le corps Onduleur traite le même snapshot
                # dans une task indépendante déclenchée par la même publication.
                await self._evaluate_high_load(snapshot)
                await self._core_process_frame(snapshot)
            else:
                self.core_state["last_reason"] = "Régulation inactive : télémétrie seulement."
                self.pri_state["guard_reason"] = "regulation_inactive"

            # Le corps EMS accuse le message reçu puis publie sa propre décision.
            for pending_bus_id in pending_bus_ids:
                self.energy_bus.mark_processed(
                    pending_bus_id, by="EMS", now=dt_util.now(),
                    reason=f"Décision EMS traitée sur trame {effective_frame_id}.",
                )
            decision_id = self.energy_bus.publish_message(
                source="EMS", target="ONDULEUR", action="CORE_DECISION", delta_w=0.0,
                now=dt_util.now(), frame_id=effective_frame_id,
                phase=self.core_state.get("phase"),
                pending_action=self.core_state.get("pending_action"),
                ack=self.core_state.get("ack"),
                reason=self.core_state.get("last_reason", ""),
            )
            self.core_state["last_bus_decision_id"] = decision_id
            self.energy_bus.mark_frame_core(
                effective_frame_id, "EMS", "PROCESSED", now=dt_util.now(),
                reason=str(self.core_state.get("last_reason", "")),
            )
            self.async_set_updated_data(self._build_data(snapshot))

    # MÉTHODE : FoxCatEnergyCoordinator.async_handle_grid_change — Télémétrie secondaire; la publication réseau souveraine déclenche les deux corps.
    async def async_handle_grid_change(self) -> None:
        """Télémétrie secondaire; la publication réseau souveraine déclenche les deux corps."""
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._core_process_frame — Core process frame
    async def _core_process_frame(self, snapshot: EnergySnapshot) -> None:
        self._expire_boiler_override()
        await self._antilegionella_tick(snapshot)
        if not snapshot.valid:
            self.reset_core("Mesures énergétiques invalides : aucune décision autorisée.")
            return

        # Sonde du boiler illisible : aucune chauffe, jamais de température supposée à 0 °C.
        if self._boiler_probe_blocked():
            if snapshot.boiler_on and str(self.settings.get("mode")) != MODE_MANUAL:
                await self.async_command_boiler(
                    BOILER_STOP, "Sonde boiler indisponible : chauffe interdite, arrêt du boiler.", "SECURITE"
                )
            else:
                self.reset_core("Sonde boiler indisponible : aucune commande de chauffe.")
            return

        # Marche forcée : jamais de chauffe au-delà de la température de consigne.
        if await self._stop_forced_heating_at_setpoint(snapshot):
            return

        # Le délestage haute consommation est prioritaire sur les stratégies
        # énergétiques normales, mais reste inactif en mode Manuel.
        if (
            self.load_shed_state.get("active")
            and str(self.settings.get("mode")) != MODE_MANUAL
            and self._peak_config().shed_boiler
        ):
            if snapshot.boiler_on:
                await self.async_command_boiler(
                    BOILER_STOP,
                    "Délestage haute consommation : arrêt temporaire du chauffe-eau.",
                    "DELESTAGE",
                )
            else:
                self.reset_core("Délestage haute consommation actif : charges variables suspendues.")
            return

        # Immediate thermal safety remains active in every mode.
        if snapshot.boiler_on and snapshot.boiler_safety_temp_c >= float(self.settings["boiler_temp_safety_c"]):
            await self.async_command_boiler(BOILER_STOP, "SÉCURITÉ CORE : température boiler maximale atteinte.", "SECURITE")
            return

        # Un cycle machine protégé conserve la priorité, mais il ne condamne
        # plus le boiler par principe. Le boiler peut continuer si le surplus
        # réellement disponible après la machine couvre sa puissance.
        if (
            str(self.settings.get("mode")) != MODE_MANUAL
            and snapshot.boiler_on
            and snapshot.machine_active
            and not protected_cycle_boiler_allowed(snapshot, self.settings, hc_parallel=self._hc_parallel_open(snapshot))
        ):
            await self.async_command_boiler(
                BOILER_STOP,
                "Cycle machine protégé : surplus solaire insuffisant pour alimenter simultanément le boiler.",
                "MACHINE",
            )
            return

        phase = self.core_state["phase"]
        if phase == PHASE_ACQUISITION:
            self.core_state["t0"] = snapshot
            self._set_core_phase(PHASE_DECISION)
            self.core_state["ack"] = ACK_IDLE
            self.core_state["last_reason"] = (
                f"ACQUISITION : réseau={snapshot.grid_net_w:.0f} W "
                f"[export={snapshot.export_w:.0f} / import={snapshot.import_w:.0f}], "
                f"PV={snapshot.pv_w:.0f} W, maison={snapshot.house_w:.0f} W."
            )
            return

        if phase == PHASE_WAIT_ACK:
            if str(self.core_state.get("execution_status")) in {"QUEUED", "EXECUTION"}:
                self.core_state["last_reason"] = (
                    "WAIT_ACK : commande physique en cours hors trame; nouvelle trame enregistrée sans blocage."
                )
                return
            self._validate_core_ack(snapshot)
            self.core_state["t0"] = snapshot
            self._set_core_phase(PHASE_ACQUISITION)
            self.core_state["pending_action"] = "NONE"
            self.core_state["pending_delta"] = 0.0
            return

        if phase != PHASE_DECISION:
            self.reset_core("Phase CORE inconnue : retour ACQUISITION.")
            return

        t0: EnergySnapshot | None = self.core_state.get("t0")
        if not isinstance(t0, EnergySnapshot):
            self.reset_core("T0 absent : nouvelle acquisition requise.")
            return

        if abs(snapshot.grid_net_w - t0.grid_net_w) > float(self.settings["stability_tolerance_w"]):
            self.reset_core(
                f"Décision suspendue : variation réseau {abs(snapshot.grid_net_w - t0.grid_net_w):.0f} W > tolérance."
            )
            return

        mode = str(self.settings.get("mode"))
        user_override = str(self.core_state.get("boiler_user_override", "AUTO"))
        if self.load_shed_state.get("active") and self._peak_config().shed_boiler:
            intent = BoilerIntent(
                BOILER_STOP,
                "Urgence capacitaire : chauffe du Boiler suspendue.",
                "PEAK_SHAVING",
            )
        elif user_override == "FORCE_ON":
            if snapshot.boiler_safety_temp_c >= float(self.settings["boiler_temp_safety_c"]):
                intent = BoilerIntent(BOILER_STOP, "Utilisateur : démarrage Boiler bloqué par sécurité température.", "UTILISATEUR")
            else:
                intent = BoilerIntent(BOILER_HEAT_45, "Utilisateur : démarrage Boiler forcé.", "UTILISATEUR")
        elif user_override == "FORCE_OFF":
            intent = BoilerIntent(BOILER_STOP, "Utilisateur : arrêt Boiler forcé.", "UTILISATEUR")
        elif self.backup_active and mode != MODE_MANUAL and not self.v2h_state.get("active"):
            intent = backup_logic.backup_boiler_intent(snapshot, self.settings)
        else:
            if self.v2h_state.get("active"):
                intent = BoilerIntent(
                    BOILER_STOP,
                    "Interverrouillage V2H : chauffe de confort suspendue pour préserver l’énergie du véhicule.",
                    "V2H_INTERLOCK",
                )
            elif mode == MODE_MANUAL:
                self.reset_core("Mode Manuel : stratégies automatiques en sommeil, sécurités actives.")
                return
            else:
                tariff_context = self.prices()
                solar_for_mode = self.solar_forecast
                if (
                    tariff_dimensions(self.settings).dynamic
                    and not bool(self.settings.get("solar_forecast_arbitrage", True))
                ):
                    # Le kill-switch neutralise uniquement l'influence de la prévision
                    # solaire sur l'arbitrage DYNAMIQUE; la télémétrie IA reste intacte.
                    solar_for_mode = SolarForecast()
                intent = evaluate_mode(
                    mode,
                    snapshot,
                    t0,
                    {**self.settings, "weather_hold_active": self._weather_hold(snapshot)},
                    dt_util.now(),
                    self._boiler_on_seconds(),
                    str(self.core_state.get("boiler_demand", BOILER_NONE)),
                    tariff_context,
                    solar_for_mode,
                )
                if tariff_dimensions(self.settings).dynamic:
                    # V1.6.160 : branche Boiler dédiée au Dynamique. L'ancienne
                    # stratégie ne dépend plus du comportement EMS : le Planner et
                    # le prix Day-Ahead déterminent l'arbitrage, jamais le mode Manuel.
                    intent = evaluate_dynamic_boiler_v2(
                        snapshot, intent, self.settings, self._economic_view(snapshot, prices=tariff_context)
                    )

        if (
            self._al_state.get("active")
            and mode != MODE_MANUAL
            and intent.origin not in {"SECURITE", "UTILISATEUR", "PEAK_SHAVING", "V2H_INTERLOCK"}
        ):
            # Cycle anti-légionelle : en heures creuses, consigne relevée tant que le maintien n'est pas atteint.
            intent = BoilerIntent(BOILER_BOOST_65, f"Anti-légionelle : {self._al_state.get('reason', '')}", "ANTILEGIONELLE")

        if (
            intent.origin != "UTILISATEUR"
            and intent.action in {BOILER_HEAT_45, BOILER_BOOST_65}
            and str(self.settings.get("network_policy", NETWORK_POLICY_COMPENSATION)) != NETWORK_POLICY_COMPENSATION
            and snapshot.machine_active
            and not protected_cycle_boiler_allowed_stable(snapshot, t0, self.settings, hc_parallel=self._hc_parallel_open(snapshot))
        ):
            available = max(snapshot.grid_net_w + (snapshot.boiler_power_w if snapshot.boiler_on else 0.0), 0.0)
            required = float(self.settings["boiler_power_w"])
            self.reset_core(
                f"Cycle machine protégé : boiler en attente, surplus disponible {available:.0f} W < {required:.0f} W requis."
            )
            return

        # Politique Compensation : le réseau est tampon. Les sécurités et
        # fallback thermiques restent inchangés, mais une contrainte purement
        # énergétique HP/import ne force pas l'arrêt du boiler.
        if (
            str(self.settings.get("network_policy", NETWORK_POLICY_COMPENSATION)) == NETWORK_POLICY_COMPENSATION
            and intent.action == BOILER_STOP
            and snapshot.boiler_on
            and intent.energy_only
        ):
            intent = type(intent)(
                BOILER_NONE,
                "Compensation : contrainte énergétique ignorée, boiler conservé; sécurités/fallback inchangés.",
                "COMPENSATION",
            )

        self.core_state["boiler_demand"] = intent.action
        self.core_state["boiler_origin"] = intent.origin
        self.core_state["last_reason"] = intent.reason

        if intent.action == BOILER_NONE:
            self.reset_core(intent.reason)
            return
        if intent.action == BOILER_STOP and not snapshot.boiler_on:
            self.reset_core(f"{intent.reason} Boiler déjà arrêté.")
            return
        if intent.action in {BOILER_HEAT_45, BOILER_BOOST_65} and snapshot.boiler_on:
            desired = float(self.settings["boiler_temp_normal_c"] if intent.action == BOILER_HEAT_45 else self._boost_setpoint())
            if abs(snapshot.boiler_setpoint_c - desired) < 0.6:
                self.reset_core(f"{intent.reason} Consigne déjà appliquée.")
                return
        await self.async_command_boiler(intent.action, intent.reason, intent.origin)

    # MÉTHODE : FoxCatEnergyCoordinator._validate_core_ack — Validate core ack
    def _validate_core_ack(self, snapshot: EnergySnapshot) -> None:
        reference = float(self.core_state.get("action_reference_grid", 0.0))
        expected = float(self.core_state.get("grid_expected", reference))
        delta = float(self.core_state.get("pending_delta", 0.0))
        action = str(self.core_state.get("pending_action", "NONE"))
        error = abs(snapshot.grid_net_w - expected)
        tolerance = float(self.settings["ack_tolerance_w"])
        direction_ok = False
        if action.startswith("BOILER_OFF") or action == "ECS_MODULE_OFF":
            direction_ok = snapshot.grid_net_w >= reference + delta * 0.50
        elif action in {"ECS_MODULE_ON_45", "ECS_MODULE_ON_65", "BOILER_ON_45", "BOILER_ON_45_GARANTIE", "BOILER_ON_45_PRICE"}:
            direction_ok = snapshot.grid_net_w <= reference - delta * 0.50
        elif action == "ECS_MODULE_UPGRADE_65":
            direction_ok = snapshot.boiler_on and snapshot.boiler_setpoint_c >= self._boost_setpoint() - 1
        ok = error <= tolerance or direction_ok
        self.core_state["ack_error"] = error
        self.core_state["ack"] = ACK_OK if ok else ACK_NOK
        self.core_state["last_reason"] = (
            f"ACK {'OK' if ok else 'NOK'} : {action}. Référence={reference:.0f} W, "
            f"attendu={expected:.0f} W, réel={snapshot.grid_net_w:.0f} W, erreur={error:.0f} W."
        )

    # MÉTHODE : FoxCatEnergyCoordinator._async_ems_service_call — Appel Home Assistant borné : EMS Core ne peut jamais rester bloqué indéfiniment.
    async def _async_ems_service_call(
        self, domain: str, service: str, data: dict[str, Any], *, timeout: float = 3.0
    ) -> bool:
        """Appel Home Assistant borné : EMS Core ne peut jamais rester bloqué indéfiniment."""
        try:
            await asyncio.wait_for(
                self.hass.services.async_call(domain, service, data, blocking=True),
                timeout=max(float(timeout), 0.5),
            )
            return True
        except asyncio.TimeoutError:
            self.core_state["execution_status"] = "TIMEOUT"
            self.core_state["execution_failure_reason"] = f"Timeout {domain}.{service} après {timeout:.1f} s."
            return False
        except Exception as err:  # pragma: no cover
            self.core_state["execution_status"] = "FAILED"
            self.core_state["execution_failure_reason"] = f"{domain}.{service}: {err}"
            return False

    # MÉTHODE : FoxCatEnergyCoordinator.async_command_boiler — traitement asynchrone : command boiler
    async def async_command_boiler(self, action: str, reason: str, origin: str) -> None:
        if not bool(self.settings.get("regulation_active")) and origin not in {"UTILISATEUR", "SECURITE"}:
            return
        # Point de passage unique de toute commande de chauffe (stratégies, utilisateur, boutons, V2H) :
        # sans sonde lisible, aucune chauffe n'est envoyée, même sur ordre de l'utilisateur.
        if probe_logic.is_heating_action(action) and self._boiler_probe_blocked():
            self.core_state["last_reason"] = f"Chauffe refusée : sonde boiler indisponible ({reason})"
            return
        climate = self.config.get(CONF_BOILER_CLIMATE)
        if not climate:
            self.core_state["execution_status"] = "FAILED"
            self.core_state["execution_failure_reason"] = "Climate boiler non configuré."
            return

        snap = self.snapshot()
        power = max(snap.boiler_power_w, float(self.settings["boiler_power_w"]))
        reference = snap.grid_net_w

        # Communication immédiate vers EMS Onduleur. Le second cœur n'exécute
        # sa réponse physique qu'à la prochaine trame réseau.
        delta_bus = -power if action == BOILER_STOP else float(self.settings["boiler_power_w"])
        bus_message_id = self.energy_bus.publish_ems_intent(
            source="boiler",
            target="ONDULEUR",
            action=action,
            delta_w=delta_bus,
            now=dt_util.now(),
            frame_id=self._frame_id,
            origin=origin,
            reason=reason,
        )
        self.core_state["bus_message_id"] = bus_message_id
        if action == BOILER_STOP:
            expected = reference + power
            pending = "BOILER_OFF_STRATEGY"
            delta = power
        elif action == BOILER_HEAT_45:
            expected = reference - float(self.settings["boiler_power_w"])
            pending = "ECS_MODULE_ON_45" if str(self.settings.get("mode")) == MODE_ECS else ("BOILER_ON_45_PRICE" if str(self.settings.get("mode")) == MODE_DYNAMIC else "BOILER_ON_45")
            delta = float(self.settings["boiler_power_w"])
        elif action == BOILER_BOOST_65:
            if snap.boiler_on:
                expected = reference
                pending = "ECS_MODULE_UPGRADE_65"
                delta = 0.0
            else:
                expected = reference - float(self.settings["boiler_power_w"])
                pending = "ECS_MODULE_ON_65"
                delta = float(self.settings["boiler_power_w"])
        else:
            return

        self.core_state.update(
            {
                "action_reference_grid": reference,
                "grid_expected": expected,
                "pending_delta": delta,
                "pending_action": pending,
                "ack": ACK_WAIT,
                "phase": PHASE_WAIT_ACK,
                "last_action": dt_util.now(),
                "boiler_origin": origin,
                "last_reason": reason,
                "execution_command": pending,
                "execution_status": "QUEUED",
                "execution_retries": 0,
                "execution_failure_reason": "",
                "execution_verify_failed_at": None,
            }
        )

        # La commande physique ne vit jamais dans la task de trame EMS.
        # Une sécurité plus récente peut préempter une ancienne commande.
        if self._boiler_command_task and not self._boiler_command_task.done():
            self._boiler_command_task.cancel()
        self._boiler_command_task = self.hass.async_create_task(
            self._execute_boiler_command(action, pending, climate)
        )

    # MÉTHODE : FoxCatEnergyCoordinator._execute_boiler_command — Worker physique Boiler indépendant du cadenceur EMS.
    async def _execute_boiler_command(self, action: str, pending: str, climate: str) -> None:
        """Worker physique Boiler indépendant du cadenceur EMS."""
        if probe_logic.is_heating_action(action) and self._boiler_probe_blocked():
            self.core_state["execution_status"] = "BLOCKED"
            self.core_state["execution_failure_reason"] = "Sonde boiler indisponible : chauffe annulée."
            return
        try:
            self.core_state["execution_status"] = "EXECUTION"
            async with self._ems_action_lock:
                if action == BOILER_STOP:
                    ok = await self._async_ems_service_call(
                        "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "off"}
                    )
                else:
                    target = float(self.settings["boiler_temp_normal_c"] if action == BOILER_HEAT_45 else self._boost_setpoint())
                    ok = await self._async_ems_service_call(
                        "climate", "set_temperature", {"entity_id": climate, "temperature": target}
                    )
                    if ok:
                        ok = await self._async_ems_service_call(
                            "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "heat"}
                        )
            if not ok:
                self.energy_bus.publish_message(
                    source="EMS", target="ONDULEUR", action="BOILER_COMMAND_TIMEOUT", delta_w=0.0,
                    now=dt_util.now(), frame_id=self._frame_id,
                    reason=self.core_state.get("execution_failure_reason", "Commande boiler non exécutée."),
                )
                self.async_set_updated_data(self._build_data())
                return

            self._last_boiler_command_at = dt_util.now()
            self.core_state["execution_status"] = "SENT"
            if self._execution_task and not self._execution_task.done():
                self._execution_task.cancel()
            self._execution_task = self.hass.async_create_task(self._verify_boiler_execution(pending))
            self.async_set_updated_data(self._build_data())
        except asyncio.CancelledError:
            self.core_state["execution_status"] = "CANCELLED"
            raise

    # MÉTHODE : FoxCatEnergyCoordinator._boiler_verdict — Compare l'état constaté à celui que la commande devait produire
    def _boiler_verdict(self, command: str, snap: EnergySnapshot) -> tuple[str, str]:
        climate_id = self.config.get(CONF_BOILER_CLIMATE)
        climate = self.hass.states.get(climate_id) if climate_id else None
        climate_state = climate.state if climate else "unavailable"
        # A-07 : l'attribut peut exister à None (thermostat éteint) : jamais float(None).
        setpoint = rules.attr_float(climate.attributes.get("temperature")) if climate else 0.0
        verdict = exec_logic.check(command, climate_state, setpoint, self._boost_setpoint(), bool(snap.boiler_on))
        return verdict, climate_state

    # MÉTHODE : FoxCatEnergyCoordinator._verify_boiler_execution — Verify boiler execution
    async def _verify_boiler_execution(self, command: str) -> None:
        """Vérifie la commande à +30 s puis +60 s : le capteur de puissance ne se rafraîchit que toutes les 30 s."""
        try:
            elapsed = 0.0
            last_index = len(exec_logic.VERIFY_AT_S) - 1
            for attempt, at_s in enumerate(exec_logic.VERIFY_AT_S):
                await asyncio.sleep(at_s - elapsed)
                elapsed = at_s
                snap = self.snapshot()
                verdict, climate_state = self._boiler_verdict(command, snap)
                if verdict == exec_logic.OK:
                    self.core_state["execution_status"] = "OK"
                    self.core_state["execution_failure_reason"] = ""
                    self.core_state["execution_verify_failed_at"] = None
                    self.async_set_updated_data(self._build_data())
                    return
                if attempt >= last_index:
                    self.core_state["execution_status"] = "FAILED"
                    self.core_state["execution_verify_failed_at"] = dt_util.utcnow()
                    self.core_state["execution_failure_reason"] = exec_logic.failure_reason(
                        command, climate_state, snap.boiler_power_w, verdict
                    )
                    self.async_set_updated_data(self._build_data())
                    return
                if self._execution_blocked(command, snap):
                    self.core_state["execution_status"] = "BLOCKED"
                    self.core_state["execution_failure_reason"] = "Retry bloqué par sécurité, priorité machine, mode ou autorisation."
                    self.async_set_updated_data(self._build_data())
                    return
                if verdict == exec_logic.LOGICAL_KO:
                    # Le thermostat n'a pas pris l'ordre : on le renvoie. Si seul le capteur
                    # de puissance n'a pas encore bougé, renvoyer l'ordre ne servirait à rien.
                    self.core_state["execution_status"] = "RETRY"
                    self.core_state["execution_retries"] = attempt + 1
                    await self._retry_boiler_command(command)
                else:
                    self.core_state["execution_status"] = "SENT"
        except asyncio.CancelledError:
            return
        except Exception as err:  # pragma: no cover - HA runtime defensive path
            _LOGGER.exception("FoxCat boiler verifier error: %s", err)
            self.core_state["execution_status"] = "FAILED"
            self.core_state["execution_failure_reason"] = str(err)

    # MÉTHODE : FoxCatEnergyCoordinator._reconcile_boiler_execution — Réévalue un échec de vérification quand la chauffe apparaît plus tard
    def _reconcile_boiler_execution(self, snap: EnergySnapshot) -> None:
        """Un « FAILED » issu de la vérification redevient « OK » si la commande est finalement constatée."""
        failed_at = self.core_state.get("execution_verify_failed_at")
        if str(self.core_state.get("execution_status")) != "FAILED" or failed_at is None:
            return
        ago = (dt_util.utcnow() - failed_at).total_seconds()
        if not exec_logic.can_reconcile(ago):
            self.core_state["execution_verify_failed_at"] = None   # trop ancien : l'échec reste acquis
            return
        command = str(self.core_state.get("execution_command", "NONE"))
        if command == "NONE":
            return
        verdict, _climate_state = self._boiler_verdict(command, snap)
        if verdict != exec_logic.OK:
            return
        self.core_state["execution_status"] = "OK"
        self.core_state["execution_failure_reason"] = ""
        self.core_state["execution_verify_failed_at"] = None
        self.core_state["execution_recovered_late_s"] = round(ago + exec_logic.VERIFY_AT_S[-1])

    # MÉTHODE : FoxCatEnergyCoordinator.journal_record — Ajoute une entrée au journal des erreurs (moteur + global)
    def journal_record(
        self,
        engine: str,
        code: str,
        severity: str,
        message: str,
        state: str = journal_logic.EVENT,
        *,
        source: str = "moteur",
        now: datetime | None = None,
    ) -> None:
        self.error_journal.record(now or dt_util.utcnow(), engine, code, severity, message, state, source)
        self._journal_dirty = True

    # MÉTHODE : FoxCatEnergyCoordinator._journal_observe — Journalise les échecs des moteurs sans toucher à chaque site d'erreur
    def _journal_observe(self) -> None:
        """Observe l'état des moteurs à chaque calcul : un changement d'échec devient une entrée de journal."""
        status = str(self.core_state.get("execution_status", "IDLE"))
        reason = str(self.core_state.get("execution_failure_reason", "") or "")
        key = (status, reason)
        command = str(self.core_state.get("execution_command", "NONE"))
        if status in {"FAILED", "TIMEOUT", "BLOCKED"} and key != self._journal_boiler_last:
            severity = health_logic.MAJOR if status == "BLOCKED" else health_logic.CRITICAL
            self.journal_record("boiler", f"EXEC_{status}", severity, f"{command} : {reason or status}", journal_logic.RAISED)
            self._journal_boiler_last = key
            self._journal_boiler_open = True
        elif status == "OK" and self._journal_boiler_open:
            late = self.core_state.pop("execution_recovered_late_s", None)
            text = (
                f"{command} : commande finalement confirmée (environ {late} s après l'envoi)."
                if late else f"{command} : commande confirmée."
            )
            self.journal_record("boiler", "EXEC_OK", health_logic.MAJOR, text, journal_logic.CLEARED)
            self._journal_boiler_last = None
            self._journal_boiler_open = False
        error = str(self.pri_state.get("actuator_last_error", "") or "")
        if error and error != self._journal_pri_last_error:
            self.journal_record("onduleur", "RRCR_ERREUR", health_logic.CRITICAL, error, journal_logic.RAISED)
        elif not error and self._journal_pri_last_error:
            self.journal_record("onduleur", "RRCR_ERREUR", health_logic.MAJOR, "Commande RRCR de nouveau confirmée.", journal_logic.CLEARED)
        self._journal_pri_last_error = error

    # MÉTHODE : FoxCatEnergyCoordinator._execution_blocked — Execution blocked
    def _execution_blocked(self, command: str, snap: EnergySnapshot) -> bool:
        command_on = not (command.startswith("BOILER_OFF") or command == "ECS_MODULE_OFF")
        if not command_on:
            return False
        if (
            not bool(self.settings["boiler_enabled"])
            or not bool(self.settings.get("device_boiler_enabled", True))
            or snap.boiler_safety_temp_c >= float(self.settings["boiler_temp_safety_c"])
        ):
            return True
        # Un démarrage utilisateur garde la priorité sur les stratégies EMS et
        # les cycles machines. La sécurité thermique reste souveraine.
        if str(self.core_state.get("boiler_user_override", "AUTO")) == "FORCE_ON":
            return False
        if snap.machine_active and not protected_cycle_boiler_allowed(snap, self.settings, hc_parallel=self._hc_parallel_open(snap)):
            return True
        if str(self.settings.get("mode")) == MODE_MANUAL:
            return True
        return False

    # MÉTHODE : FoxCatEnergyCoordinator._retry_boiler_command — Retry boiler command
    async def _retry_boiler_command(self, command: str) -> None:
        if (
            not bool(self.settings.get("regulation_active"))
            and str(self.core_state.get("boiler_user_override", "AUTO")) != "FORCE_ON"
        ):
            return
        climate = self.config.get(CONF_BOILER_CLIMATE)
        if not climate:
            return
        async with self._ems_action_lock:
            if command.startswith("BOILER_OFF") or command == "ECS_MODULE_OFF":
                await self._async_ems_service_call(
                    "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "off"}
                )
            elif self._boiler_probe_blocked():
                return
            else:
                boost = command in {"ECS_MODULE_ON_65", "ECS_MODULE_UPGRADE_65", "ECS_MODULE_SET_65"}
                temp = float(self._boost_setpoint() if boost else self.settings["boiler_temp_normal_c"])
                if await self._async_ems_service_call(
                    "climate", "set_temperature", {"entity_id": climate, "temperature": temp}
                ):
                    await self._async_ems_service_call(
                        "climate", "set_hvac_mode", {"entity_id": climate, "hvac_mode": "heat"}
                    )

    # MÉTHODE : FoxCatEnergyCoordinator.async_handle_safety_change — traitement asynchrone : handle safety change
    async def async_handle_safety_change(self) -> None:
        snap = self.snapshot()
        # Sécurité thermique toujours souveraine, y compris régulation désactivée
        # et override utilisateur actif.
        if snap.boiler_on and snap.boiler_safety_temp_c >= float(self.settings["boiler_temp_safety_c"]):
            await self.async_command_boiler(BOILER_STOP, "SÉCURITÉ : température boiler maximale atteinte.", "SECURITE")
        elif self._boiler_probe_blocked() and snap.boiler_on and str(self.settings.get("mode")) != MODE_MANUAL:
            await self.async_command_boiler(
                BOILER_STOP, "Sonde boiler indisponible : chauffe interdite, arrêt du boiler.", "SECURITE"
            )
        elif bool(self.settings.get("regulation_active")):
            mode = str(self.settings.get("mode"))
            user_override = str(self.core_state.get("boiler_user_override", "AUTO"))
            if (
                user_override == "AUTO"
                and mode != MODE_MANUAL
                and snap.boiler_on
                and snap.machine_active
                and not protected_cycle_boiler_allowed(snap, self.settings, hc_parallel=self._hc_parallel_open(snap))
            ):
                await self.async_command_boiler(
                    BOILER_STOP,
                    "Cycle machine protégé : surplus solaire insuffisant pour maintenir le boiler.",
                    "MACHINE",
                )
            if mode != MODE_MANUAL:
                await self.async_reconcile_machines()
        self.async_set_updated_data(self._build_data(snap))

    # MÉTHODE : FoxCatEnergyCoordinator._time_minutes — Time minutes
    @staticmethod
    def _time_minutes(value: Any, default: str) -> int:
        raw = str(value or default)
        try:
            parts = raw.split(":")
            return (int(parts[0]) % 24) * 60 + (int(parts[1]) % 60)
        except (ValueError, IndexError, TypeError):
            h, m = default.split(":")[:2]
            return int(h) * 60 + int(m)

    # MÉTHODE : FoxCatEnergyCoordinator._within_time_window — Within time window
    @staticmethod
    def _within_time_window(now_minute: int, start_minute: int, stop_minute: int) -> bool:
        if start_minute == stop_minute:
            return False
        if start_minute < stop_minute:
            return start_minute <= now_minute < stop_minute
        return now_minute >= start_minute or now_minute < stop_minute

    # MÉTHODE : FoxCatEnergyCoordinator._machine_allowed — Machine allowed
    def _machine_allowed(self, machine_id: str, now: datetime) -> bool:
        machine = next((item for item in self.controllable_machines if item.machine_id == machine_id), None)
        return machine_allowed(machine, now) if machine else False

    # MÉTHODE : FoxCatEnergyCoordinator._machine_schedule_boundaries — Machine schedule boundaries
    def _machine_schedule_boundaries(self) -> set[tuple[int, int]]:
        return schedule_boundaries(self.controllable_machines)

    # MÉTHODE : FoxCatEnergyCoordinator._tariff_start_favorable — Décide si une NOUVELLE charge flexible peut démarrer
    def _tariff_start_favorable(self, machine: MachineDefinition | None = None, economic_view: dict[str, Any] | None = None) -> bool:
        """Décide si une NOUVELLE charge flexible peut démarrer.

        V1.6.153 : le comparateur économique est consulté directement, sans
        passer par Energy Bus. Les cycles déjà actifs/protégés restent gérés
        par la règle souveraine de ``async_reconcile_machines``. Si
        l'optimiseur est désactivé, le comportement historique est conservé.
        """
        prices = self.prices()
        regime = str(self.settings.get("tariff_regime", TARIFF_TOU))
        dynamic_planner_mode = bool(
            tariff_dimensions(self.settings).dynamic
            and str(self.settings.get("mode")) != MODE_MANUAL
        )
        bihoraire_pilot = bool(
            self.settings.get("bihoraire_planner_enabled", False)
            and str(self.settings.get("mode")) != MODE_MANUAL
            and tariff_dimensions(self.settings).structure == TARIFF_STRUCTURE_TOU
            and not tariff_dimensions(self.settings).dynamic
        )
        if (
            not bool(self.settings.get("economic_optimizer_enabled", True))
            and not dynamic_planner_mode
            and not bihoraire_pilot
        ):
            if regime == TARIFF_DYNAMIC:
                current = prices.get("current")
                nxt = prices.get("next")
                avg = prices.get("avg_today")
                if not isinstance(current, (int, float)):
                    return False
                if isinstance(nxt, (int, float)) and current > nxt:
                    return False
                if isinstance(avg, (int, float)) and current > avg:
                    return False
                return True
            return str(prices.get("period")) == "HC"

        view = economic_view or self._economic_view(self.snapshot(), prices=prices)
        if machine is not None:
            if tariff_dimensions(self.settings).dynamic and str(self.settings.get("mode")) != MODE_MANUAL:
                plan = (view.get("planner", {}).get("machines", {}) or {}).get(machine.machine_id)
                if view.get("planner", {}).get("active"):
                    return bool(plan.get("allow_start_now", False)) if isinstance(plan, dict) else False
            rec = view.get("machines", {}).get(machine.machine_id)
            if isinstance(rec, dict):
                return bool(rec.get("allow_start", False))
        return bool(view.get("decision", {}).get("flexible_start", False))

    def _grid_load_view(self, snapshot: EnergySnapshot) -> dict[str, Any]:
        """Intensité réseau, charge du disjoncteur et décharge demandée (calcul seul, aucune commande)."""
        def pick(key: str, default: Any = None) -> Any:
            return self.settings.get(key, self.config.get(key, default))

        def number(key: str, default: float) -> float:
            try:
                value = float(pick(key, default) or default)
            except (TypeError, ValueError):
                return default
            return value if math.isfinite(value) else default

        regime = grid_load.normalize_regime(pick(grid_load.CONF_GRID_REGIME))
        breaker_a = number(CONF_MAIN_BREAKER_CURRENT_A, 0.0)
        nominal_v = number(CONF_MAIN_BREAKER_VOLTAGE_V, 230.0)
        voltage = self._grid_voltage(nominal_v)
        phases = (
            [self._optional_float_state(pick(key)) for key in grid_load.PHASE_CURRENT_KEYS]
            if regime != grid_load.GRID_REGIME_MONO
            else []
        )
        result = grid_load.evaluate(
            regime,
            power_w=snapshot.house_w,
            voltage_v=voltage.phase_v,
            cos_phi=pick(grid_load.CONF_INVERTER_COS_PHI, 1.0),
            breaker_a=breaker_a,
            limit_pct=number("peak_trigger_ratio_pct", 90.0),
            enabled=bool(self.settings.get("high_load_shed_enabled")),
            phase_currents_a=phases,
            imbalance_factor=number(grid_load.CONF_PHASE_IMBALANCE_FACTOR, 1.0),
        )
        view = dict(grid_load.as_dict(result))
        view["voltage_source"] = voltage.source
        view["voltage_spread_pct"] = None if voltage.spread_pct is None else round(voltage.spread_pct, 1)
        view["line_voltage_v"] = round(voltage.line_v, 1)
        return view

    def _peak_view(self, snapshot: EnergySnapshot) -> dict[str, Any]:
        """Valeurs réellement utilisées par le délestage (calcul seul, aucune commande).

        Reprend exactement les fonctions de ``peak_shaving`` appelées par ``_evaluate_high_load`` :
        base de mesure, puissance comparée, seuils de déclenchement et de réarmement, trames.
        """
        cfg = self._peak_config()
        limit = peak_logic.breaker_limit_w(cfg)
        measured = (
            peak_logic.measured_power_w(cfg, house_w=snapshot.house_w, import_w=snapshot.import_w)
            if snapshot.valid
            else None
        )
        return {
            "peak_enabled": cfg.enabled,
            "peak_automatic": str(self.settings.get("mode")) != MODE_MANUAL,
            "peak_valid": bool(snapshot.valid),
            "basis": cfg.measure_basis,
            "basis_label": peak_logic.basis_label(cfg),
            "measured_w": None if measured is None else round(measured, 0),
            "house_w": round(snapshot.house_w, 0) if snapshot.valid else None,
            "import_w": round(max(snapshot.import_w, 0.0), 0) if snapshot.valid else None,
            "trigger_w": round(peak_logic.trigger_w(cfg), 0),
            "release_w": round(peak_logic.release_w(cfg), 0),
            "breaker_limit_w": None if limit is None else round(limit, 0),
            "threshold_source": "disjoncteur" if limit is not None else "seuil absolu",
            "confirm_frames": peak_logic.required_confirm_frames(cfg),
            "release_frames": cfg.release_frames,
            "high_frames": self._high_load_high_frames,
            "low_frames": self._high_load_low_frames,
        }

    def _grid_voltage(self, nominal_v: float) -> "grid_load.VoltageInfo":
        """Tension réseau mesurée (phase-neutre et/ou entre lignes), sinon la tension nominale."""
        def pick(key: str) -> Any:
            return self.settings.get(key, self.config.get(key))

        phase = [self._optional_float_state(pick(key)) for key in grid_load.PHASE_VOLTAGE_KEYS]
        line = [self._optional_float_state(pick(key)) for key in grid_load.LINE_VOLTAGE_KEYS]
        single = self._optional_float_state(pick(grid_load.CONF_GRID_VOLTAGE_SENSOR))
        if single and not any(v for v in phase) and not any(v for v in line):
            # Ancien capteur unique : une valeur < 300 V est une tension simple, sinon composée.
            (phase if single < 300.0 else line)[0] = single
        return grid_load.resolve_voltages(nominal_v, phase_v=phase, line_v=line)

    def _peak_config(self) -> "peak_logic.PeakShavingConfig":
        """Configuration validée de l'écrêtage de pointe (réglages > options).

        La tension du disjoncteur est remplacée par la tension phase-neutre mesurée quand des
        capteurs de tension sont configurés.
        """
        cfg = peak_logic.PeakShavingConfig.from_settings(self.settings, self.config)
        voltage = self._grid_voltage(cfg.breaker_voltage_v)
        if voltage.source != grid_load.VOLTAGE_NOMINAL:
            cfg = dataclasses.replace(cfg, breaker_voltage_v=voltage.phase_v)
        return cfg

    def set_developer_price_simulation(self, scenario: str) -> None:
        """Record a diagnostic-only price scenario without changing live prices."""
        if not bool(self.settings.get(CONF_DEVELOPER_MODE)):
            return
        if scenario == "negative":
            simulated_status = price_status(-0.01, -0.01, 0.50, 0.20)
            label = "PRIX NÉGATIF"
        elif scenario == "high":
            simulated_status = price_status(0.50, 0.10, 0.50, 0.30)
            label = "HP / PRIX TRÈS ÉLEVÉ"
        else:
            return
        self.developer_simulation = {
            "scenario": label,
            "price_status": simulated_status,
            "affects_live_decisions": False,
        }
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._schedule_learning_save — Schedule learning save
    def _schedule_learning_save(self) -> None:
        if self._learning_save_task is None or self._learning_save_task.done():
            self._learning_save_task = self.hass.async_create_task(self._async_save())

    # MÉTHODE : FoxCatEnergyCoordinator._record_machine_learning — Observe les machines sans modifier leur machine à états.
    def _record_machine_learning(
        self, *, snapshot: EnergySnapshot, now: datetime, source: str
    ) -> None:
        """Observe les machines sans modifier leur machine à états."""
        if not self.controllable_machines:
            return
        prices = self.prices()
        cycle_snapshot = self.machine_cycle_manager.snapshot(now)
        context = {
            "grid_w": snapshot.grid_net_w,
            "pv_w": snapshot.pv_w,
            "house_w": snapshot.house_w,
            "price": prices.get("active_buy"),
            "tariff": prices.get("period") if prices.get("regime") != TARIFF_DYNAMIC else "DYNAMIQUE",
        }
        save_requested = False
        for machine in self.controllable_machines:
            cycle = cycle_snapshot.get(machine.machine_id, {})
            save_requested = self.machine_learning.observe(
                machine_id=machine.machine_id,
                name=machine.name,
                now=now,
                power_w=self._optional_float_state(machine.power_sensor),
                current_a=self._optional_float_state(machine.current_sensor),
                voltage_v=self._optional_float_state(machine.voltage_sensor),
                switch_on=self._is_on(machine.switch_entity),
                cycle_state=str(cycle.get("state", "IDLE")),
                cycle_origin=str(cycle.get("origin", "NONE")),
                cycle_protected=bool(cycle.get("protected", False)),
                start_w=machine.cycle_start_w,
                end_w=machine.cycle_end_w,
                end_confirm_s=machine.cycle_end_confirm_minutes * 60.0,
                context=context,
                source=source,
            ) or save_requested
        if save_requested:
            self._schedule_learning_save()

    # MÉTHODE : FoxCatEnergyCoordinator._machine_bus_context — Contexte machine transporté dans la trame, sans effet décisionnel.
    def _machine_bus_context(self, now: datetime) -> list[dict[str, Any]]:
        """Contexte machine transporté dans la trame, sans effet décisionnel."""
        cycles = self.machine_cycle_manager.snapshot(now)
        learning = self.machine_learning.view()
        result: list[dict[str, Any]] = []
        for machine in self.controllable_machines:
            cycle = cycles.get(machine.machine_id, {})
            profile = learning.get(machine.machine_id, {})
            result.append({
                "id": machine.machine_id,
                "name": machine.name,
                "switch_on": self._is_on(machine.switch_entity),
                "power_w": self._optional_float_state(machine.power_sensor),
                "current_a": self._optional_float_state(machine.current_sensor),
                "voltage_v": self._optional_float_state(machine.voltage_sensor),
                "cycle_state": cycle.get("state", "IDLE"),
                "cycle_protected": bool(cycle.get("protected", False)),
                "cycle_origin": cycle.get("origin", "NONE"),
                "learning_cycle_active": bool((profile.get("current") or {}).get("active", False)),
                "learning_cycles_collected": int(profile.get("total_cycles", 0)),
                # Durée saisie (minimum théorique) comparée à la durée apprise : lecture seule.
                "cycle_duration": effective_cycle_duration(
                    machine.cycle_duration_minutes,
                    profile.get("average_duration_s_10"),
                    profile.get("retained_cycles"),
                ).as_dict(),
            })
        return result

    # MÉTHODE : FoxCatEnergyCoordinator._effective_cycle_minutes — durée saisie comparée à la durée apprise
    def _effective_cycle_minutes(self, machine: Any) -> float:
        """Fin prévue d'un cycle protégé : max(apprise, saisie) si cohérente, sinon la durée saisie."""
        try:
            learned_s, retained = self.machine_learning.duration_stats(machine.machine_id)
            return effective_cycle_duration(machine.cycle_duration_minutes, learned_s, retained).minutes
        except Exception:  # noqa: BLE001 - l'apprentissage ne doit jamais empêcher la protection d'un cycle
            return float(machine.cycle_duration_minutes)

    # MÉTHODE : FoxCatEnergyCoordinator._refresh_machine_cycles — Refresh machine cycles
    def _refresh_machine_cycles(self) -> None:
        now = dt_util.now()
        for machine in self.controllable_machines:
            power = self._optional_float_state(machine.power_sensor) or 0.0
            external = bool(machine.cycle_entity and self._is_on(machine.cycle_entity))
            self.machine_cycle_manager.update(
                machine.machine_id, power, now,
                start_w=machine.cycle_start_w,
                start_confirm_s=machine.cycle_start_confirm_s,
                duration_minutes=self._effective_cycle_minutes(machine),
                margin_minutes=machine.cycle_margin_minutes,
                end_w=machine.cycle_end_w,
                end_confirm_minutes=machine.cycle_end_confirm_minutes,
                external_cycle_on=external,
            )

    # MÉTHODE : FoxCatEnergyCoordinator.machine_states — Machine states
    def machine_states(self, economic_view: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        self._refresh_machine_cycles()
        now = dt_util.now()
        if economic_view is None and self.controllable_machines:
            economic_view = self._economic_view(self.snapshot(), prices=self.prices(), now=now)
        result: list[dict[str, Any]] = []
        for machine in self.machines:
            result.append({
                "id": machine.machine_id,
                "name": machine.name,
                "machine_type": machine.machine_type,
                "switch": machine.switch_entity,
                "cycle_entity": machine.cycle_entity,
                "power_sensor": machine.power_sensor,
                "current_sensor": machine.current_sensor,
                "voltage_sensor": machine.voltage_sensor,
                "power_w": self._optional_float_state(machine.power_sensor),
                "current_a": self._optional_float_state(machine.current_sensor),
                "voltage_v": self._optional_float_state(machine.voltage_sensor),
                "cycle_active": self.machine_cycle_manager.is_protected(machine.machine_id),
                "foxcat_cycle_state": self.machine_cycle_manager.state_for(machine.machine_id).state,
                "foxcat_cycle_origin": self.machine_cycle_manager.state_for(machine.machine_id).origin,
                "automatic": bool(self.settings.get(machine.setting_key, machine.automatic_default)) if machine.controllable else False,
                "mode": self.machine_mode(machine) if machine.controllable else None,
                "sheddable": machine.sheddable if machine.controllable else False,
                "window_open": machine_allowed(machine, now) if machine.controllable else False,
                "tariff_period": tariff_period(now, self.settings),
                "tariff_start_favorable": self._tariff_start_favorable(machine, economic_view=economic_view) if machine.controllable else False,
                "socket_always_on": machine.socket_always_on if machine.controllable else False,
                "deferred": self.machine_deferred_view(machine, economic_view) if machine.controllable else None,
            })
        return result

    # MÉTHODE : FoxCatEnergyCoordinator.async_set_machine_enabled — traitement asynchrone : set machine enabled
    async def async_set_machine_enabled(self, machine_id: str, enabled: bool) -> None:
        machine = next((item for item in self.controllable_machines if item.machine_id == machine_id), None)
        if machine is None:
            return
        await self.async_set_machine_mode(
            machine_id, mmode.MACHINE_MODE_AUTO if enabled else mmode.MACHINE_MODE_MANUAL
        )

    # MÉTHODE : FoxCatEnergyCoordinator.machine_mode — Mode courant d'une machine
    def machine_mode(self, machine: MachineDefinition) -> str:
        enabled = bool(self.settings.get(machine.setting_key, machine.automatic_default))
        return mmode.reconcile_mode(self.settings.get(mmode.mode_key(machine.machine_id)), enabled)

    # MÉTHODE : FoxCatEnergyCoordinator._normalize_machine_modes — Aligne mode et booléen historique
    def _normalize_machine_modes(self) -> None:
        """Après un chargement, un profil ou un ancien interrupteur : le mode suit le booléen de gestion."""
        now_iso = dt_util.now().isoformat()
        for machine in self.controllable_machines:
            mode = self.machine_mode(machine)
            key = mmode.mode_key(machine.machine_id)
            since = mmode.manual_since_key(machine.machine_id)
            if self.settings.get(key) != mode:
                self.settings[key] = mode
                if mode == mmode.MACHINE_MODE_MANUAL:
                    self.settings[since] = now_iso
            if mode != mmode.MACHINE_MODE_MANUAL:
                self.settings.pop(since, None)
            elif since not in self.settings:
                self.settings[since] = now_iso

    # MÉTHODE : FoxCatEnergyCoordinator.async_set_machine_mode — Choix du mode d'une machine
    async def async_set_machine_mode(self, machine_id: str, mode: str) -> None:
        machine = next((item for item in self.controllable_machines if item.machine_id == machine_id), None)
        if machine is None or mode not in mmode.MACHINE_MODES:
            return
        self.settings[mmode.mode_key(machine_id)] = mode
        self.settings[machine.setting_key] = mode == mmode.MACHINE_MODE_AUTO
        if mode == mmode.MACHINE_MODE_MANUAL:
            self.settings[mmode.manual_since_key(machine_id)] = dt_util.now().isoformat()
        else:
            self.settings.pop(mmode.manual_since_key(machine_id), None)
        await self._async_save()
        await self.async_reconcile_machines()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._on_machine_mode_check — Retour auto après 24 h, prise coupée en Arrêt
    async def _on_machine_mode_check(self, now: datetime | None = None) -> None:
        now = dt_util.now()
        expired = [
            machine for machine in self.controllable_machines
            if mmode.manual_expired(
                self.machine_mode(machine), self.settings.get(mmode.manual_since_key(machine.machine_id)), now
            )
        ]
        for machine in expired:
            _LOGGER.info("Machine %s : 24 h en mode Manuel, retour en mode Automatique.", machine.name)
            await self.async_set_machine_mode(machine.machine_id, mmode.MACHINE_MODE_AUTO)
        # Démarrage différé : libération horaire (heure creuse, échéance du programme).
        await self._async_check_deferred(now)
        # Mode Arrêt : une prise rallumée à la main est recoupée (sauf cycle en cours).
        for machine in self.controllable_machines:
            if self.machine_mode(machine) != mmode.MACHINE_MODE_OFF or not machine.switch_entity:
                continue
            socket = self.hass.states.get(machine.switch_entity)
            if socket is not None and socket.state == STATE_ON:
                await self.async_reconcile_machines()
                break

    # MÉTHODE : FoxCatEnergyCoordinator.async_set_device_enabled — traitement asynchrone : set device enabled
    async def async_set_device_enabled(self, device_id: str, enabled: bool) -> None:
        from ..domain.loads.devices import apply_device_toggle

        try:
            action = apply_device_toggle(self.settings, device_id, enabled)
        except ValueError:
            return

        if action == "release_inverter":
            await self.async_set_setting("pri_enabled", False)
            return
        if action == "stop_regulation":
            await self.async_set_setting("regulation_active", False)
            return
        if action == "stop_boiler" and self.snapshot().boiler_on:
            await self.async_command_boiler(
                BOILER_STOP,
                "Boiler désactivé depuis le menu Appareils.",
                "UTILISATEUR",
            )
        if device_id == "boiler" and not enabled:
            await self.async_release_pri_100(
                "Boiler désactivé : onduleur libéré à 100 %."
            )
        if action == "reconcile_machines":
            await self.async_reconcile_machines()
        await self._async_save()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._async_user_switch_call — Commande utilisateur bornée, sans polluer l'état d'exécution Boiler.
    async def _async_user_switch_call(self, entity_id: str, turn_on: bool) -> bool:
        """Commande utilisateur bornée, sans polluer l'état d'exécution Boiler."""
        try:
            await asyncio.wait_for(
                self.hass.services.async_call(
                    "switch", "turn_on" if turn_on else "turn_off",
                    {"entity_id": entity_id}, blocking=True,
                ),
                timeout=3.0,
            )
            return True
        except (asyncio.TimeoutError, Exception) as err:
            _LOGGER.warning("FoxCat user switch command failed for %s: %s", entity_id, err)
            return False

    # MÉTHODE : FoxCatEnergyCoordinator.async_user_start_machine — Démarrage utilisateur : priorité au cycle protégé, sans attendre l'EMS.
    async def async_user_start_machine(self, machine_id: str) -> bool:
        """Démarrage utilisateur : priorité au cycle protégé, sans attendre l'EMS."""
        machine = next((item for item in self.machines if item.machine_id == machine_id), None)
        if machine is None or not machine.switch_entity:
            return False
        now = dt_util.now()
        # Appel de l'utilisateur : l'attente (hors heure ou programme) est levée, sans nouvelle coupure pendant la grâce.
        self._clear_deferred(machine.machine_id, now, mdef.RELEASE_USER)
        self.machine_cycle_manager.force_start(
            machine.machine_id, now,
            duration_minutes=self._effective_cycle_minutes(machine),
            margin_minutes=machine.cycle_margin_minutes,
            origin="USER_BUTTON",
        )
        ok = await self._async_user_switch_call(machine.switch_entity, True)
        if not ok:
            # Une commande physique refusée ne doit pas laisser un faux cycle
            # protégé pendant plusieurs heures.
            self.machine_cycle_manager.force_finish(machine.machine_id)
        message_id = self.energy_bus.publish_message(
            source="UTILISATEUR", target="EMS", action=f"MACHINE_START:{machine.machine_id}",
            delta_w=0.0, now=now, frame_id=self._frame_id, machine=machine.name,
            reason="Démarrage utilisateur : cycle protégé.",
        )
        self.energy_bus.mark_processed(
            message_id, by="EMS", now=dt_util.now(),
            reason="Commande machine utilisateur prise en charge." if ok else "Commande machine utilisateur en échec.",
        )
        self.core_state["last_reason"] = (
            f"Utilisateur : démarrage {machine.name} {'envoyé' if ok else 'échoué'} ; cycle protégé actif."
        )
        self.async_set_updated_data(self._build_data())
        return ok

    # MÉTHODE : FoxCatEnergyCoordinator.async_user_stop_machine — Arrêt utilisateur explicite : termine la protection puis coupe la prise.
    async def async_user_stop_machine(self, machine_id: str) -> bool:
        """Arrêt utilisateur explicite : termine la protection puis coupe la prise."""
        machine = next((item for item in self.machines if item.machine_id == machine_id), None)
        if machine is None or not machine.switch_entity:
            return False
        self.machine_cycle_manager.force_finish(machine.machine_id)
        ok = await self._async_user_switch_call(machine.switch_entity, False)
        message_id = self.energy_bus.publish_message(
            source="UTILISATEUR", target="EMS", action=f"MACHINE_STOP:{machine.machine_id}",
            delta_w=0.0, now=dt_util.now(), frame_id=self._frame_id, machine=machine.name,
            reason="Arrêt utilisateur explicite.",
        )
        self.energy_bus.mark_processed(
            message_id, by="EMS", now=dt_util.now(),
            reason="Arrêt machine utilisateur pris en charge." if ok else "Arrêt machine utilisateur en échec.",
        )
        self.core_state["last_reason"] = f"Utilisateur : arrêt {machine.name} {'envoyé' if ok else 'échoué'}."
        self.async_set_updated_data(self._build_data())
        return ok

    # MÉTHODE : FoxCatEnergyCoordinator.async_user_boiler_override — Commande utilisateur Boiler : FORCE_ON, FORCE_OFF ou AUTO.
    async def async_user_boiler_override(self, state: str) -> bool:
        """Commande utilisateur Boiler : FORCE_ON, FORCE_OFF ou AUTO."""
        state = str(state).upper()
        if state not in {"FORCE_ON", "FORCE_OFF", "AUTO"}:
            return False
        self.core_state["boiler_user_override"] = state
        self.core_state["boiler_override_since"] = None if state == "AUTO" else dt_util.now()
        now = dt_util.now()
        refusal = "Commande utilisateur Boiler refusée par sécurité."
        if state == "AUTO":
            self.reset_core("Utilisateur : Boiler rendu à l'EMS automatique.")
            action = "BOILER_AUTO"
            ok = True
        elif state == "FORCE_OFF":
            action = "BOILER_USER_STOP"
            await self.async_command_boiler(BOILER_STOP, "Utilisateur : arrêt Boiler forcé.", "UTILISATEUR")
            ok = True
        else:
            snap = self.snapshot()
            if not bool(self.settings.get("boiler_enabled")) or not bool(self.settings.get("device_boiler_enabled", True)):
                self.core_state["last_reason"] = "Utilisateur : démarrage Boiler refusé car la fonction Boiler est désactivée."
                self.core_state["boiler_user_override"] = "AUTO"
                action = "BOILER_USER_START_BLOCKED"
                ok = False
            elif snap.boiler_safety_temp_c >= float(self.settings["boiler_temp_safety_c"]):
                self.core_state["last_reason"] = "Utilisateur : démarrage Boiler refusé par sécurité température."
                self.core_state["boiler_user_override"] = "AUTO"
                action = "BOILER_USER_START_BLOCKED"
                ok = False
            elif self._forced_heating_done(state, snap):
                refusal = (
                    f"Utilisateur : marche forcée inutile, eau à {snap.boiler_temp_c:.1f} °C "
                    f"pour une consigne de {float(self.settings['boiler_temp_normal_c']):.1f} °C."
                )
                self.core_state["last_reason"] = refusal
                self.core_state["boiler_user_override"] = "AUTO"
                self.core_state["boiler_override_since"] = None
                action = "BOILER_USER_START_BLOCKED"
                ok = False
            else:
                action = "BOILER_USER_START"
                await self.async_command_boiler(BOILER_HEAT_45, "Utilisateur : démarrage Boiler forcé.", "UTILISATEUR")
                ok = True
        message_id = self.energy_bus.publish_message(
            source="UTILISATEUR", target="EMS", action=action, delta_w=0.0, now=now,
            frame_id=self._frame_id, reason=f"Override Boiler={state}.",
        )
        self.energy_bus.mark_processed(
            message_id, by="EMS", now=dt_util.now(),
            reason="Commande utilisateur Boiler enregistrée." if ok else refusal,
        )
        self.async_set_updated_data(self._build_data())
        return ok

    # MÉTHODE : FoxCatEnergyCoordinator.async_reconcile_machines — traitement asynchrone : reconcile machines
    async def async_reconcile_machines(self) -> None:
        if not bool(self.settings.get("regulation_active")):
            return
        if str(self.settings.get("mode")) == MODE_MANUAL:
            # Manuel = handover complet. FoxCat ne change aucune prise machine.
            return
        now = dt_util.now()
        self._refresh_machine_cycles()
        high_load_active = bool(self.load_shed_state.get("active"))
        shed_machines = self._peak_config().shed_machines
        economic_view = (
            self._economic_view(self.snapshot(), prices=self.prices(), now=now)
            if high_load_active or bool(self.settings.get("economic_optimizer_enabled", True))
            else None
        )
        for machine in self.machines:
            socket = machine.switch_entity
            if not socket:
                continue
            cycle_active = self.machine_cycle_manager.is_protected(machine.machine_id)
            management = bool(self.settings.get(machine.setting_key, machine.automatic_default)) and bool(
                self.settings.get("device_machines_enabled", True)
            )
            allowed = machine_allowed(machine, now)
            # Règle souveraine : un cycle déjà commencé n'est jamais interrompu.
            # En urgence, le planificateur interdit tout nouveau démarrage.
            planner_machines = (
                (economic_view or {}).get("planner", {}).get("machines", {})
                if high_load_active else {}
            )
            peak_plan = planner_machines.get(machine.machine_id) if isinstance(planner_machines, dict) else None
            tariff_ok = (
                bool(peak_plan.get("allow_start_now", False))
                if high_load_active and isinstance(peak_plan, dict)
                else self._tariff_start_favorable(machine, economic_view=economic_view)
            )
            # Pendant un délestage, seules les machines délestables sont coupées ;
            # les autres gardent leur état, sans nouveau démarrage si le planificateur le bloque.
            high_load_block = high_load_active and shed_machines and machine.sheddable and not cycle_active
            socket_state = self.hass.states.get(socket)
            keep_running = (
                high_load_active
                and not high_load_block
                and socket_state is not None
                and socket_state.state == STATE_ON
            )
            # Un cycle utilisateur/protégé reste prioritaire. Seul un NOUVEAU
            # démarrage automatique est bloqué en période défavorable.
            # Mode Backup : on lâche les freins, la prise reste alimentée (sauf protection du disjoncteur).
            backup_on = self.backup_active and not high_load_block
            # Démarrage différé : attente en cours (hors heure détecté ou programme armé) et libération éventuelle.
            deferred = self.machine_deferred.get(machine.machine_id)
            if deferred and deferred.get("pending") and cycle_active:
                self._clear_deferred(machine.machine_id, now, mdef.RELEASE_USER)
                deferred = None
            pending = bool(deferred and deferred.get("pending"))
            released, release_reason = mdef.pending_release(
                deferred, now, favorable=bool(allowed and tariff_ok),
                duration_minutes=self._effective_cycle_minutes(machine),
            )
            # A-23 : gestion automatique coupée = FoxCat rend la main (aucune commande),
            # sauf pour couper une machine délestable pendant une urgence du disjoncteur.
            service = rules.machine_socket_action(
                management=management,
                cycle_active=cycle_active,
                keep_running=keep_running,
                backup_on=backup_on,
                high_load_block=high_load_block,
                allowed=allowed,
                tariff_ok=tariff_ok,
                stopped=self.machine_mode(machine) == mmode.MACHINE_MODE_OFF,
                always_on=machine.socket_always_on,
                pending=pending,
                released=released,
            )
            if service is None:
                continue
            try:
                await self.hass.services.async_call("switch", service, {"entity_id": socket}, blocking=False)
            except Exception as err:  # pragma: no cover
                _LOGGER.warning("FoxCat machine socket command failed for %s (%s): %s", machine.name, socket, err)
                continue
            if pending and released and service == rules.SOCKET_ON:
                self._clear_deferred(machine.machine_id, now, release_reason, announce=machine)

    # MÉTHODE : FoxCatEnergyCoordinator._planning_machines — Machines vues par les planificateurs (échéance du programmateur)
    def _planning_machines(self, now: datetime) -> list[MachineDefinition]:
        """Machines pour les planificateurs : « prête pour » / « pas avant » d'un programme armé deviennent
        ``deadline`` / ``available_from``. Sans programme armé, ce sont exactement les machines configurées."""
        result: list[MachineDefinition] = []
        for machine in self.controllable_machines:
            entry = self.machine_deferred.get(machine.machine_id)
            overrides = mdef.planner_overrides(entry.get("program"), now) if entry and entry.get("pending") else {}
            result.append(dataclasses.replace(machine, **overrides) if overrides else machine)
        return result

    # MÉTHODE : FoxCatEnergyCoordinator.machine_deferred_view — Vue d'une machine : attente, programme, créneau prévu
    def machine_deferred_view(self, machine: MachineDefinition, economic_view: dict[str, Any] | None = None) -> dict[str, Any]:
        entry = self.machine_deferred.get(machine.machine_id) or {}
        program = entry.get("program") if entry.get("pending") else None
        planned = None
        for source in ("dynamic_planner", "bihoraire_planner", "planner"):
            plan = ((economic_view or {}).get(source, {}).get("machines") or {}).get(machine.machine_id)
            if isinstance(plan, dict) and plan.get("planned_start"):
                planned = plan.get("planned_start")
                break
        draft = entry.get("draft") or {}
        return {
            "pending": bool(entry.get("pending")),
            "reason": entry.get("reason") if entry.get("pending") else None,
            "since": entry.get("since") if entry.get("pending") else None,
            "program": dict(program) if program else None,
            "ready_by": mdef.hhmm(mdef.parse_iso((program or {}).get("ready_by_at"))) or None,
            "start_after": mdef.hhmm(mdef.parse_iso((program or {}).get("start_after_at"))) or None,
            "planned_start": (program or {}).get("start_at") or (planned if entry.get("pending") else None),
            "planned_end": (program or {}).get("end_at"),
            "late": bool((program or {}).get("late")),
            "duration_min": (program or {}).get("duration_min"),
            "enabled": bool(entry.get("enabled")),
            "last_release": entry.get("last_release"),
            "last_release_at": entry.get("last_release_at"),
            "draft_ready_by": draft.get("ready_by"),
            "draft_start_after": draft.get("start_after"),
        }

    # MÉTHODE : FoxCatEnergyCoordinator._publish_machine_event — Message utilisateur ↔ EMS pour un événement de démarrage différé
    def _publish_machine_event(self, action: str, machine: MachineDefinition, reason: str) -> None:
        now = dt_util.now()
        message_id = self.energy_bus.publish_message(
            source="EMS", target="UTILISATEUR", action=f"{action}:{machine.machine_id}",
            delta_w=0.0, now=now, frame_id=self._frame_id, machine=machine.name, reason=reason,
        )
        self.energy_bus.mark_processed(message_id, by="EMS", now=now, reason=reason)
        self.core_state["last_reason"] = f"{machine.name} : {reason}"

    # MÉTHODE : FoxCatEnergyCoordinator._clear_deferred — Fin d'attente : libération, appel utilisateur ou annulation
    def _clear_deferred(self, machine_id: str, now: datetime, reason: str, *, announce: MachineDefinition | None = None) -> None:
        entry = self.machine_deferred.get(machine_id)
        if not entry or not entry.get("pending"):
            if entry is not None and reason == mdef.RELEASE_USER:
                entry["released_at"] = now.isoformat()  # grâce : un démarrage juste après l'appel n'est pas recoupé
            elif entry is None and reason == mdef.RELEASE_USER:
                self.machine_deferred[machine_id] = {"pending": False, "released_at": now.isoformat()}
            return
        had_program = bool(entry.get("program"))
        entry.update({
            "pending": False, "reason": None, "program": None, "released_at": now.isoformat(),
            "last_release": reason, "last_release_at": now.isoformat(),
        })
        if had_program:
            # Suivi du cycle programmé : à sa fin, les heures saisies sont effacées pour recommencer.
            entry["run"] = {"released_at": now.isoformat(), "seen_cycle": False}
        if announce is not None:
            self._publish_machine_event(
                "MACHINE_DEFERRED_RELEASE", announce,
                f"démarrage différé libéré ({reason}) : prise rallumée.",
            )
            self.async_set_updated_data(self._build_data())
        self.hass.async_create_task(self._async_save())

    # MÉTHODE : FoxCatEnergyCoordinator.async_guard_machine_starts — Coupe la prise sur un démarrage détecté hors heure
    async def async_guard_machine_starts(self) -> None:
        """Procédure « prise toujours alimentée » : un démarrage détecté hors heure coupe la prise.

        La machine est mémorisée « en attente » ; la prise est rallumée à la prochaine heure favorable ou sur appel de
        l'utilisateur. Un cycle protégé n'est jamais coupé (voir ``machine_deferred.guard_should_cut``).
        """
        if not bool(self.settings.get("regulation_active")) or str(self.settings.get("mode")) == MODE_MANUAL:
            return
        candidates = [m for m in self.controllable_machines if m.socket_always_on]
        if not candidates:
            return
        self._refresh_machine_cycles()
        now = dt_util.now()
        economic_view: dict[str, Any] | None = None
        for machine in candidates:
            cycle = self.machine_cycle_manager.state_for(machine.machine_id)
            if cycle.state not in ("START_DETECTED", "PROTECTED_CYCLE"):
                continue
            entry = self.machine_deferred.get(machine.machine_id) or {}
            common = dict(
                always_on=True,
                management=bool(self.settings.get(machine.setting_key, machine.automatic_default))
                and bool(self.settings.get("device_machines_enabled", True)),
                stopped=self.machine_mode(machine) == mmode.MACHINE_MODE_OFF,
                backup_on=self.backup_active,
                cycle_state=cycle.state,
                cycle_origin=cycle.origin,
                started_at=cycle.started_at,
                now=now,
                grace=mdef.in_grace(entry.get("released_at"), now),
                already_pending=bool(entry.get("pending")),
            )
            if not mdef.guard_should_cut(favorable=False, **common):
                continue
            if economic_view is None:
                economic_view = self._economic_view(self.snapshot(), prices=self.prices(), now=now)
            favorable = bool(
                machine_allowed(machine, now)
                and self._tariff_start_favorable(machine, economic_view=economic_view)
            )
            if not mdef.guard_should_cut(favorable=favorable, **common):
                continue
            # L'état « en attente » est posé avant tout await : une seconde trame ne recoupe pas deux fois.
            self.machine_deferred[machine.machine_id] = {
                **entry, "pending": True, "reason": mdef.HOLD_OFF_HOURS, "since": now.isoformat(),
                "program": entry.get("program"), "released_at": None,
            }
            self.machine_cycle_manager.cancel_start(machine.machine_id)
            try:
                await self.hass.services.async_call(
                    "switch", rules.SOCKET_OFF, {"entity_id": machine.switch_entity}, blocking=False,
                )
            except Exception as err:  # pragma: no cover
                _LOGGER.warning("Coupure de la prise %s (%s) impossible : %s", machine.name, machine.switch_entity, err)
            self._publish_machine_event(
                "MACHINE_DEFERRED_CUT", machine,
                "démarrage détecté hors heure : prise coupée, redémarrage à la prochaine heure creuse ou sur appel.",
            )
            await self._async_save()
            self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._async_check_deferred — Libération horaire des machines en attente
    async def _async_check_deferred(self, now: datetime) -> None:
        await self._async_finish_program_runs(now)
        pending = [
            machine for machine in self.controllable_machines
            if (self.machine_deferred.get(machine.machine_id) or {}).get("pending")
        ]
        if not pending or not bool(self.settings.get("regulation_active")) or str(self.settings.get("mode")) == MODE_MANUAL:
            return
        economic_view = self._economic_view(self.snapshot(), prices=self.prices(), now=now)
        for machine in pending:
            favorable = bool(
                machine_allowed(machine, now) and self._tariff_start_favorable(machine, economic_view=economic_view)
            )
            due, _reason = mdef.pending_release(
                self.machine_deferred.get(machine.machine_id), now,
                favorable=favorable, duration_minutes=self._effective_cycle_minutes(machine),
            )
            if due:
                await self.async_reconcile_machines()
                return

    # MÉTHODE : FoxCatEnergyCoordinator._async_finish_program_runs — Fin de programmation : efface les heures saisies
    async def _async_finish_program_runs(self, now: datetime) -> None:
        """Quand le cycle d'un programme libéré est terminé (ou n'a jamais démarré), efface « terminée pour » et
        « pas de départ avant » : le programmateur repart de zéro."""
        changed = False
        self._refresh_machine_cycles()
        for machine in self.controllable_machines:
            entry = self.machine_deferred.get(machine.machine_id)
            if not entry or not entry.get("run"):
                continue
            run, finished = mdef.run_update(entry["run"], self.machine_cycle_manager.is_protected(machine.machine_id), now)
            if finished:
                entry.pop("run", None)
                entry["draft"] = {}
                self._publish_machine_event(
                    "MACHINE_PROGRAM_DONE", machine, "programmation terminée : heures effacées, prêt pour un nouveau programme.",
                )
                changed = True
            elif run != entry.get("run"):
                entry["run"] = run
                changed = True
        if changed:
            await self._async_save()
            self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator.async_set_machine_program_enabled — Interrupteur du programmateur
    async def async_set_machine_program_enabled(self, machine_id: str, enabled: bool) -> None:
        """Active ou désactive le programmateur d'une machine. Désactivé : tout programme armé est abandonné
        (la prise retrouve sa règle normale) et « Confirmer » est refusé ; les heures saisies sont conservées."""
        machine = next((m for m in self.controllable_machines if m.machine_id == machine_id), None)
        if machine is None:
            return
        entry = self.machine_deferred.setdefault(machine_id, {"pending": False})
        entry["enabled"] = bool(enabled)
        if not enabled and entry.get("pending") and entry.get("reason") == mdef.HOLD_PROGRAM:
            entry.update({"pending": False, "reason": None, "program": None, "last_release": "DESACTIVE",
                          "last_release_at": dt_util.now().isoformat()})
            self._publish_machine_event("MACHINE_PROGRAM_CANCELLED", machine, "programmateur désactivé : programme abandonné.")
            await self._async_save()
            await self.async_reconcile_machines()
        else:
            await self._async_save()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator.async_set_machine_program_draft — Heures saisies pour le programmateur
    async def async_set_machine_program_draft(self, machine_id: str, field: str, value: str | None) -> None:
        if field not in ("ready_by", "start_after") or not any(m.machine_id == machine_id for m in self.controllable_machines):
            return
        entry = self.machine_deferred.setdefault(machine_id, {"pending": False})
        draft = dict(entry.get("draft") or {})
        draft[field] = value[:5] if value else None
        entry["draft"] = draft
        await self._async_save()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator.async_program_machine — Arme le programmateur d'une machine (démarrage différé)
    async def async_program_machine(
        self, machine_id: str, ready_by: str | None = None, start_after: str | None = None
    ) -> bool:
        """Arme un démarrage différé relié au planificateur.

        ``ready_by`` : heure à laquelle la machine doit avoir fini ; ``start_after`` : pas de démarrage avant.
        Sans l'une ni l'autre, les heures saisies (entités « Programmateur ») sont utilisées.
        La prise est coupée jusqu'au créneau retenu par le planificateur, au plus tard à ``ready_by − durée du cycle``.
        """
        machine = next((m for m in self.controllable_machines if m.machine_id == machine_id), None)
        if machine is None:
            return False
        now = dt_util.now()
        draft = (self.machine_deferred.get(machine_id) or {}).get("draft") or {}
        ready_by = ready_by or draft.get("ready_by")
        start_after = start_after or draft.get("start_after")
        if not bool(self.settings.get("regulation_active")) or str(self.settings.get("mode")) == MODE_MANUAL:
            self.core_state["last_reason"] = f"Programmateur {machine.name} refusé : régulation arrêtée ou mode Manuel."
            self.async_set_updated_data(self._build_data())
            return False
        if not bool((self.machine_deferred.get(machine_id) or {}).get("enabled")):
            self.core_state["last_reason"] = (
                f"Programmateur {machine.name} refusé : activez d'abord « Programmateur activé »."
            )
            self.async_set_updated_data(self._build_data())
            return False
        self._refresh_machine_cycles()
        # Le départ est calculé avec le timer de la machine (durée apprise ou saisie) pour finir à l'heure demandée.
        program = mdef.build_program(ready_by, start_after, now, self._effective_cycle_minutes(machine))
        if program is None or self.machine_cycle_manager.is_protected(machine_id):
            self.core_state["last_reason"] = (
                f"Programmateur {machine.name} refusé : "
                + ("cycle en cours." if program is not None else "aucune heure lisible.")
            )
            self.async_set_updated_data(self._build_data())
            return False
        entry = self.machine_deferred.setdefault(machine_id, {})
        entry.update({
            "pending": True, "reason": mdef.HOLD_PROGRAM, "since": now.isoformat(),
            "program": program, "released_at": None,
        })
        self._publish_machine_event(
            "MACHINE_PROGRAM_ARMED", machine,
            f"programme confirmé : départ {mdef.hhmm(mdef.parse_iso(program.get('start_at')))}, "
            f"fin {mdef.hhmm(mdef.parse_iso(program.get('end_at')))} (durée {program.get('duration_min')} min)"
            + (" — l'heure demandée ne peut plus être tenue" if program.get("late") else "")
            + " ; prise coupée jusqu'au départ.",
        )
        await self._async_save()
        await self.async_reconcile_machines()
        self.async_set_updated_data(self._build_data())
        return True

    # MÉTHODE : FoxCatEnergyCoordinator.async_cancel_machine_program — Annule l'attente et le programme d'une machine
    async def async_cancel_machine_program(self, machine_id: str) -> bool:
        """Annule programme et attente : la prise retrouve sa règle normale (rallumée si « toujours alimentée »)."""
        machine = next((m for m in self.controllable_machines if m.machine_id == machine_id), None)
        entry = self.machine_deferred.get(machine_id)
        if machine is None or not entry or not entry.get("pending"):
            return False
        now = dt_util.now()
        entry.update({"pending": False, "reason": None, "program": None, "last_release": "ANNULE", "last_release_at": now.isoformat()})
        self._publish_machine_event("MACHINE_PROGRAM_CANCELLED", machine, "programme et attente annulés.")
        await self._async_save()
        await self.async_reconcile_machines()
        self.async_set_updated_data(self._build_data())
        return True

    # MÉTHODE : FoxCatEnergyCoordinator.backup_active — Le mode Backup est en vigueur
    @property
    def backup_active(self) -> bool:
        """Vrai quand Internet est coupé depuis assez longtemps et que le mode Backup est activé."""
        return bool(self.backup_state.get("active")) and bool(self.settings.get("backup_on_offline_enabled", True))

    # MÉTHODE : FoxCatEnergyCoordinator._on_connectivity_probe — Sondage périodique d'Internet
    async def _on_connectivity_probe(self, now: datetime | None = None) -> None:
        if self._probe_running:
            return
        self._probe_running = True
        try:
            ok = await backup_logic.probe_internet()
            self.connectivity.offline_after_s = max(float(self.settings.get("backup_offline_delay_min", 2.0)), 0.0) * 60.0
            transition = self.connectivity.observe(ok, dt_util.utcnow())
            enabled = bool(self.settings.get("backup_on_offline_enabled", True))
            if transition == backup_logic.TRANSITION_OFFLINE:
                _LOGGER.warning("Internet coupé depuis plus de %.0f min : mode Backup.", self.connectivity.offline_after_s / 60.0)
            elif transition == backup_logic.TRANSITION_ONLINE:
                _LOGGER.info("Internet de retour : fin du mode Backup.")
            should_be_active = enabled and not self.connectivity.online
            if should_be_active and not self.backup_state.get("handled"):
                await self.async_enter_backup()
            elif not should_be_active and self.backup_state.get("handled"):
                await self.async_exit_backup()
            elif transition:
                self.async_set_updated_data(self._build_data())
        finally:
            self._probe_running = False

    # MÉTHODE : FoxCatEnergyCoordinator.async_enter_backup — Entrée en mode Backup
    async def async_enter_backup(self) -> None:
        """Mémorise l'état des prises, lâche les freins économiques, garde les sécurités."""
        acting = bool(self.settings.get("regulation_active")) and str(self.settings.get("mode")) != MODE_MANUAL
        saved = backup_logic.capture_socket_states(
            {
                machine.machine_id: (self.hass.states.get(machine.switch_entity).state if self.hass.states.get(machine.switch_entity) else None)
                for machine in self.machines
                if machine.switch_entity
            }
        )
        self.backup_state = {
            "active": acting,
            "handled": True,
            "since": dt_util.utcnow().isoformat() if acting else None,
            "machines": saved if acting else {},
        }
        if acting:
            if str(self.settings.get("network_policy")) != NETWORK_POLICY_ZERO_INJECTION and bool(self.settings.get("pri_enabled")):
                await self.async_release_pri_100("Backup : Internet coupé, onduleur libéré à 100 %.")
            self.reset_core("Backup : Internet coupé, restrictions économiques levées.")
            await self.async_reconcile_machines()
        await self._async_save()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator.async_exit_backup — Retour d'Internet
    async def async_exit_backup(self) -> None:
        """Rétablit les prises dans l'état d'avant la coupure, sauf cycle en cours, puis reprend la régulation normale."""
        saved = dict(self.backup_state.get("machines") or {})
        self.backup_state = {"active": False, "handled": False, "since": None, "machines": {}}
        self._refresh_machine_cycles()
        current = {
            machine.machine_id: (self.hass.states.get(machine.switch_entity).state if self.hass.states.get(machine.switch_entity) else None)
            for machine in self.machines
            if machine.switch_entity
        }
        protected = [m.machine_id for m in self.machines if self.machine_cycle_manager.is_protected(m.machine_id)]
        for machine_id, wanted in backup_logic.plan_restore(saved, current, protected).items():
            machine = next((item for item in self.machines if item.machine_id == machine_id), None)
            if machine is None or not machine.switch_entity:
                continue
            try:
                await self.hass.services.async_call(
                    "switch", "turn_on" if wanted == "on" else "turn_off",
                    {"entity_id": machine.switch_entity}, blocking=False,
                )
            except Exception as err:  # pragma: no cover
                _LOGGER.warning("Rétablissement de la prise %s impossible : %s", machine.name, err)
        self.reset_core("Fin du mode Backup : régulation normale rétablie.")
        await self.async_reconcile_machines()
        await self._async_save()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._boiler_probe_blocked — La chauffe est interdite faute de sonde lisible
    def _boiler_probe_blocked(self) -> bool:
        """Vrai tant que la sonde du boiler est illisible, puis 60 s après son retour.

        Sans sonde configurée ou boiler non géré, la garde ne s'applique pas.
        """
        probe_id = self.config.get(CONF_BOILER_TEMP_SENSOR)
        if not probe_id or not bool(self.settings.get("device_boiler_enabled", True)):
            self.boiler_probe_guard.blocked = False
            return False
        transition = self.boiler_probe_guard.observe(self._numeric_valid(probe_id), dt_util.utcnow())
        if transition == probe_logic.TRANSITION_BLOCKED:
            _LOGGER.error("Sonde du boiler indisponible : toute commande de chauffe est interdite.")
        elif transition == probe_logic.TRANSITION_RELEASED:
            _LOGGER.warning("Sonde du boiler de retour : chauffe de nouveau autorisée.")
            self.reset_core("Sonde boiler rétablie : régulation normale reprise.")
        return self.boiler_probe_guard.blocked

    # MÉTHODE : FoxCatEnergyCoordinator._health_inputs — Photographie de l'état pour les alertes de panne
    def _health_inputs(self, snap: EnergySnapshot, prices: dict[str, Any]) -> health_logic.HealthInputs:
        def unavailable(entity_id: str | None) -> bool:
            state = self.hass.states.get(entity_id) if entity_id else None
            return state is None or state.state in {"unknown", "unavailable", "none", ""}

        missing_sensors: list[str] = []
        if self.config.get(CONF_PV_SENSOR) and not self._numeric_valid(self.config.get(CONF_PV_SENSOR)):
            missing_sensors.append("production photovoltaïque")
        grid_ids = [self.config.get(CONF_GRID_SIGNED_SENSOR), self.config.get(CONF_METRONOME_FALLBACK_SENSOR)]
        grid_ids = [item for item in grid_ids if item]
        if grid_ids and not any(self._numeric_valid(item) for item in grid_ids):
            missing_sensors.append("puissance réseau")

        boiler_temp_id = self.config.get(CONF_BOILER_TEMP_SENSOR)
        resistance_id = self.config.get(CONF_BOILER_RESISTANCE_TEMP_SENSOR)
        boiler_configured = bool(boiler_temp_id) and bool(self.settings.get("device_boiler_enabled", True))
        boiler_temp_ok = self._numeric_valid(boiler_temp_id)
        safety_ok = boiler_temp_ok or (bool(resistance_id) and self._numeric_valid(resistance_id))

        relays = [self.config.get(key) for key in (CONF_PRI_L1, CONF_PRI_L2, CONF_PRI_L3, CONF_PRI_L4)]
        pri_relays_readable = (not all(relays)) or self._rrcr_code() != "????"

        machines_down = tuple(
            machine.name for machine in self.machines
            if machine.switch_entity and unavailable(machine.switch_entity)
        )
        absent = tuple(
            entity_id for entity_id in (
                self.config.get(CONF_PV_SENSOR), self.config.get(CONF_GRID_SIGNED_SENSOR),
                self.config.get(CONF_BOILER_TEMP_SENSOR), self.config.get(CONF_BOILER_BINARY),
            )
            if entity_id and self.hass.states.get(entity_id) is None
        )
        return health_logic.HealthInputs(
            regulation_active=bool(self.settings.get("regulation_active")),
            mode=str(self.settings.get("mode")),
            snapshot_valid=bool(snap.valid),
            missing_essential_sensors=tuple(missing_sensors),
            metronome_status=str(self.metronome_state.get("status", "SYNCHRONISE")),
            boiler_configured=boiler_configured,
            boiler_temp_ok=boiler_temp_ok,
            boiler_safety_temp_ok=safety_ok,
            boiler_safety_temp_c=snap.boiler_safety_temp_c if safety_ok else None,
            boiler_safety_limit_c=float(self.settings.get("boiler_temp_safety_c", 68.0)),
            pri_enabled=bool(self.settings.get("pri_enabled")),
            pri_relays_readable=pri_relays_readable,
            actuator_status=str(self.core_state.get("execution_status", "IDLE")),
            actuator_error=str(self.core_state.get("execution_failure_reason", "") or ""),
            unavailable_machines=machines_down,
            price_feed_state=str((prices.get("price_feed") or {}).get("state", "LOCAL")),
            internet_online=self.connectivity.online,
            backup_active=self.backup_active,
            load_shed_active=bool(self.load_shed_state.get("active")),
            legacy_conflict=self._legacy_conflict(),
            coordinator_update_ok=bool(getattr(self, "last_update_success", True)),
            missing_configured_entities=absent,
        )

    # MÉTHODE : FoxCatEnergyCoordinator._health_view — Alertes de panne visibles, avec temporisation
    def _health_view(self, snap: EnergySnapshot, prices: dict[str, Any]) -> dict[str, Any]:
        alerts = health_logic.evaluate(self._health_inputs(snap, prices))
        now = dt_util.utcnow()
        visible, raised, cleared = self.health_tracker.update(alerts, now)
        by_code = {row["code"]: row for row in visible}
        for code in sorted(raised):
            row = by_code.get(code)
            if row is None:
                continue
            self._health_titles[code] = (row["titre"], row["severite"])
            self.journal_record(
                journal_logic.engine_for_alert(code), code, row["severite"],
                f"{row['titre']} — {row['detail']}", journal_logic.RAISED, source="sante", now=now,
            )
        for code in sorted(cleared):
            title, severity = self._health_titles.pop(code, (code, health_logic.MAJOR))
            self.journal_record(
                journal_logic.engine_for_alert(code), code, severity,
                f"{title} : retour à la normale.", journal_logic.CLEARED, source="sante", now=now,
            )
        return {
            "status": health_logic.overall_status(visible),
            "count": len(visible),
            "alerts": visible,
            "critical": sum(1 for row in visible if row["severite"] == health_logic.CRITICAL),
            "major": sum(1 for row in visible if row["severite"] == health_logic.MAJOR),
        }

    # MÉTHODE : FoxCatEnergyCoordinator._journal_view — Journal des erreurs publié aux capteurs (sauvegardé s'il a changé)
    def _journal_view(self) -> dict[str, Any]:
        if self._journal_dirty:
            self._journal_dirty = False
            self.hass.async_create_task(self._async_save())
        return self.error_journal.view()

    # MÉTHODE : FoxCatEnergyCoordinator._sync_health_notifications — Notification persistante et événement par alerte
    def _sync_health_notifications(self, health: dict[str, Any] | None) -> None:
        """Crée la notification d'une nouvelle alerte, la retire quand elle est levée, et publie l'événement ``foxcat_energy_alert``."""
        enabled = bool(self.settings.get("health_alerts_enabled", True))
        visible = {row["code"]: row for row in (health or {}).get("alerts", [])} if enabled else {}
        for code, row in visible.items():
            if code in self._health_notified:
                continue
            self._health_notified.add(code)
            icon = "🚨" if row["severite"] == health_logic.CRITICAL else "⚠️"
            persistent_notification.async_create(
                self.hass,
                f"**{row['severite']}** — {row['detail']}\n\nDepuis {row['depuis']}.",
                title=f"{icon} {self.installation_name} — {row['titre']}",
                notification_id=f"foxcat_energy_alert_{self.entry.entry_id}_{code}",
            )
            self.hass.bus.async_fire(
                "foxcat_energy_alert",
                {"entry_id": self.entry.entry_id, "installation": self.installation_name, "state": "raised",
                 "code": code, "severity": row["severite"], "title": row["titre"], "detail": row["detail"]},
            )
        for code in list(self._health_notified - set(visible)):
            self._health_notified.discard(code)
            persistent_notification.async_dismiss(self.hass, f"foxcat_energy_alert_{self.entry.entry_id}_{code}")
            if enabled:
                self.hass.bus.async_fire(
                    "foxcat_energy_alert",
                    {"entry_id": self.entry.entry_id, "installation": self.installation_name, "state": "cleared", "code": code},
                )

    # MÉTHODE : FoxCatEnergyCoordinator._evaluate_high_load — Délestage synchronisé sur chaque publication réseau
    async def _evaluate_high_load(self, snapshot: EnergySnapshot, periodic: bool = False) -> None:
        """Délestage synchronisé sur chaque publication réseau.

        Le nombre de trames et les seuils viennent de la configuration d'écrêtage.
        Une mesure maison invalide gèle l'état et n'est jamais assimilée à 0 W.
        """
        await self._evaluate_v2h(snapshot)
        # A-24 : le rafraîchissement périodique ne compte pas de « trame » tant que les trames réseau
        # arrivent normalement ; il ne sert de relais que si elles se sont arrêtées (pas d'état figé).
        if periodic:
            last_frame = self.core_state.get("last_frame")
            if isinstance(last_frame, datetime) and (dt_util.now() - last_frame).total_seconds() < 60.0:
                return
        if not snapshot.valid:
            self.load_shed_state["reason"] = "Bilan énergétique invalide : état de délestage conservé."
            self._high_load_high_frames = 0
            self._high_load_low_frames = 0
            return
        self.load_shed_state["house_w"] = snapshot.house_w
        cfg = self._peak_config()
        automatic=str(self.settings.get("mode")) != MODE_MANUAL
        if not cfg.enabled or not automatic:
            self._high_load_high_frames=self._high_load_low_frames=0
            if self.load_shed_state.get("active"):
                self.load_shed_state.update({"active":False,"reason":"Délestage indisponible ou mode Manuel","triggered_at":None})
                await self.async_reconcile_machines()
            return
        measured_w = peak_logic.measured_power_w(cfg, house_w=snapshot.house_w, import_w=snapshot.import_w)
        step = peak_logic.evaluate_step(
            cfg,
            active=bool(self.load_shed_state.get("active")),
            measured_w=measured_w,
            high_frames=self._high_load_high_frames,
            low_frames=self._high_load_low_frames,
        )
        self._high_load_high_frames = step.high_frames
        self._high_load_low_frames = step.low_frames
        self.load_shed_state.update(
            measured_w=measured_w,
            trigger_w=step.trigger_w,
            release_w=step.release_w,
            basis=cfg.measure_basis,
        )
        if step.event == peak_logic.EVENT_TRIGGER:
            await self._activate_high_load_shed(snapshot, f"Urgence capacitaire : {step.reason}")
        elif step.event == peak_logic.EVENT_RELEASE:
            self.load_shed_state.update({"active":False,"reason":f"Urgence capacitaire levée : {step.reason}","triggered_at":None})
            self.reset_core(f"Fin délestage : {cfg.release_frames} trames basses confirmées.")
            await self.async_reconcile_machines()

    async def _evaluate_v2h(self, snapshot: EnergySnapshot) -> None:
        """Apply opt-in V2H demand while enforcing SoC and thermal interlocks."""
        switch_entity = self.config.get(CONF_EV_V2H_SWITCH)
        peak_cfg = self._peak_config()
        peak_shaving_armed = bool(
            self.load_shed_state.get("active")
            and peak_cfg.enabled
            and str(self.settings.get("mode")) != MODE_MANUAL
        )
        enabled = (
            self.config.get(CONF_EV_V2H_ENABLED) is True
            and bool(switch_entity)
            and bool(self.settings.get("regulation_active"))
            and str(self.settings.get("mode")) != MODE_MANUAL
            and snapshot.valid
        )
        soc_entity = self.config.get(CONF_EV_SOC_SENSOR)
        soc_pct = self._optional_float_state(soc_entity) if soc_entity else None
        breaker_limit_w = peak_logic.breaker_limit_w(peak_cfg) if peak_cfg.enabled else None
        prices = self.prices()
        decision = evaluate_v2h(
            enabled=enabled,
            price_status=str(prices.get("status", "INDISPONIBLE")),
            house_w=snapshot.house_w,
            breaker_limit_w=breaker_limit_w,
            max_power_w=self.config.get(CONF_EV_V2H_MAX_POWER_W, 5000.0),
            soc_pct=soc_pct,
            min_soc_pct=self.config.get(CONF_EV_V2H_MIN_SOC_PCT, 25.0),
            peak_shaving_armed=peak_shaving_armed,
            peak_power_w=peak_logic.measured_power_w(
                peak_cfg, house_w=snapshot.house_w, import_w=snapshot.import_w
            ),
            trigger_ratio=peak_cfg.trigger_ratio,
            target_ratio=peak_cfg.v2h_target_ratio,
            peak_assist=peak_cfg.v2h_assist,
        )
        if self.config.get(CONF_EV_V2H_ENABLED) is True and not switch_entity:
            decision.update(
                active=False,
                target_power_w=0.0,
                reason="V2H activé mais commande de chargeur non configurée",
                thermal_interlock=False,
            )
        self.v2h_state.update(decision)

        power_entity = self.config.get(CONF_EV_V2H_POWER_ENTITY)
        try:
            if decision.get("active"):
                if power_entity:
                   current_power = self._optional_float_state(power_entity)
                   target_power = float(decision.get("target_power_w", 0.0))
                   if current_power is None or abs(current_power - target_power) >= 10.0:
                       await self.hass.services.async_call(
                           "number",
                           "set_value",
                           {"entity_id": power_entity, "value": target_power},
                           blocking=False,
                       )
                state = self.hass.states.get(switch_entity)
                if state is None or state.state != STATE_ON:
                   await self.hass.services.async_call(
                       "switch",
                       "turn_on",
                       {"entity_id": switch_entity},
                       blocking=False,
                   )
            else:
                state = self.hass.states.get(switch_entity) if switch_entity else None
                if state is not None and state.state == STATE_ON:
                   if power_entity:
                       await self.hass.services.async_call(
                           "number",
                           "set_value",
                           {"entity_id": power_entity, "value": 0.0},
                           blocking=False,
                       )
                   await self.hass.services.async_call(
                       "switch",
                       "turn_off",
                       {"entity_id": switch_entity},
                       blocking=False,
                   )
        except Exception as err:  # pragma: no cover - HA service integration failures
            self.v2h_state.update(
                active=False,
                target_power_w=0.0,
                thermal_interlock=False,
                reason=f"Commande V2H en échec : {err}",
            )

    # MÉTHODE : FoxCatEnergyCoordinator._activate_high_load_shed — Activate high load shed
    async def _activate_high_load_shed(self, snapshot: EnergySnapshot, reason: str) -> None:
        cfg = self._peak_config()
        self.load_shed_state.update({
            "active": True,
            "reason": reason,
            "triggered_at": dt_util.now(),
            "house_w": snapshot.house_w,
        })
        self._high_load_since = None
        self._high_load_below_since = None
        self.reset_core("Délestage haute consommation déclenché.")

        if cfg.release_inverter:
            if self._pri_task and not self._pri_task.done():
                self._pri_task.cancel()
            # En forte demande, EMS informe Onduleur Core via Energy Bus et pousse
            # une cible 100 % au worker physique sans bloquer la trame EMS.
            self.energy_bus.publish_message(
                source="EMS", target="ONDULEUR", action="DELESTAGE_LIBERATION_100", delta_w=0.0,
                now=dt_util.now(), frame_id=self._frame_id,
                reason="Délestage haute consommation : libération onduleur demandée.",
            )
            self._queue_pri_target(
                100, frame_id=self._frame_id, frame_serial=self._frame_serial,
                pv_before=snapshot.pv_w, reason="Délestage haute consommation.",
            )

        if cfg.shed_boiler and snapshot.boiler_on:
            await self.async_command_boiler(
                BOILER_STOP,
                "Délestage haute consommation : arrêt temporaire du chauffe-eau.",
                "DELESTAGE",
            )
        await self.async_reconcile_machines()

    # MÉTHODE : FoxCatEnergyCoordinator.async_handle_price_change — traitement asynchrone : handle price change
    async def async_handle_price_change(self) -> None:
        snap = self.snapshot()
        if (
            bool(self.settings.get("regulation_active"))
            and str(self.settings.get("mode")) == MODE_DYNAMIC
            and str(self.settings.get("tariff_regime")) == TARIFF_DYNAMIC
        ):
            # Un changement de prix doit pouvoir déclencher immédiatement le
            # mode financier, notamment le passage sous 0 €/kWh. On crée un T0
            # stable avec la mesure courante puis on évalue la stratégie.
            self.reset_core("Nouvelle trame tarifaire dynamique : réévaluation immédiate.")
            self.core_state["t0"] = snap
            self._set_core_phase(PHASE_DECISION)
            await self._core_process_frame(snap)
            self._maybe_start_pri(snap)
            # Le changement de créneau/prix doit aussi réévaluer immédiatement
            # les NOUVEAUX départs LL/SL/LV. Les cycles protégés restent souverains.
            await self.async_reconcile_machines()
        self.async_set_updated_data(self._build_data(snap))

    # MÉTHODE : FoxCatEnergyCoordinator.async_handle_pv_change — traitement asynchrone : handle pv change
    async def async_handle_pv_change(self) -> None:
        await self._check_end_solar()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._check_end_solar — Check end solar
    async def _check_end_solar(self) -> None:
        if not bool(self.settings.get("regulation_active")):
            self._pv_below_since = None
            return
        mode = str(self.settings.get("mode"))
        if not pri_mode_allowed(mode):
            self._pv_below_since = None
            return
        pv = self._float_state(self.config.get(CONF_PV_SENSOR))
        # Une production bridée ne mesure pas le potentiel solaire. À PRI <100 %,
        # et particulièrement à 0 %, FoxCat interdit toute conclusion "fin solaire".
        level = self._rrcr_level()
        if 0 <= level < 100 or self.pri_state.get("solar_state") in {"PV_LIMITED","PRI_ACK_PENDING","PV_UNKNOWN"}:
            self._pv_below_since = None
            return
        threshold = float(self.settings["pri_end_solar_w"])
        now = dt_util.now()
        if pv < threshold:
            if self._pv_below_since is None:
                self._pv_below_since = now
            elif (now - self._pv_below_since).total_seconds() >= float(self.settings["pri_end_solar_confirm_s"]):
                if self._pri_task and not self._pri_task.done():
                    self._pri_task.cancel()
                await self.async_release_pri_100("Fin solaire confirmée : onduleur libéré à 100 %.")
                self.core_state["last_reason"] = (
                    "Fin solaire confirmée : onduleur libéré à 100 %, "
                    f"mode EMS conservé ({mode})."
                )
                self._pv_below_since = None
        else:
            self._pv_below_since = None

    # MÉTHODE : FoxCatEnergyCoordinator._watchdog — Watchdog
    async def _watchdog(self) -> None:
        now = dt_util.now()
        valid_phases = {PHASE_ACQUISITION, PHASE_DECISION, PHASE_WAIT_ACK}
        if self.core_state.get("phase") not in valid_phases:
            self.core_state["fsm_status"] = "ERREUR_PHASE"
            self.reset_core("Watchdog : phase EMS invalide, machine à états réinitialisée.")
        else:
            self.core_state["fsm_status"] = "OK"

        bus_timeout = max(float(self.settings.get("metronome_period_s", 30.0)) * 1.5, 45.0)
        expired = self.energy_bus.expire_pending(now=now, timeout_s=bus_timeout)
        if expired:
            self.core_state["last_reason"] = (
                "Energy Bus : ACK inter-corps expiré pour message(s) "
                + ", ".join(str(item) for item in expired)
                + "."
            )

        last = self.core_state.get("last_frame")
        if not isinstance(last, datetime):
            return
        age = (now - last).total_seconds()
        if age > float(self.settings["watchdog_timeout_s"]):
            if self.core_state.get("phase") != PHASE_ACQUISITION:
                self.reset_core(f"Watchdog : aucune nouvelle trame depuis {age:.0f} s, machine d'états réinitialisée.")

    # MÉTHODE : FoxCatEnergyCoordinator._pri_settle_ok — Pri settle ok
    def _pri_settle_ok(self) -> bool:
        if self._last_boiler_command_at is None:
            return True
        age = (dt_util.now() - self._last_boiler_command_at).total_seconds()
        return age >= float(self.settings.get("pri_boiler_settle_s", 30.0))

    # MÉTHODE : FoxCatEnergyCoordinator._dynamic_tariff_ok — Dynamic tariff ok
    def _dynamic_tariff_ok(self) -> bool:
        return not (
            str(self.settings.get("mode")) == MODE_DYNAMIC
            and str(self.settings.get("tariff_regime")) != TARIFF_DYNAMIC
        )

    # MÉTHODE : FoxCatEnergyCoordinator._maybe_start_pri — Compatibilité 1.3.x : aucune horloge PRI indépendante en 1.3.200.
    def _maybe_start_pri(self, snapshot: EnergySnapshot) -> None:
        """Compatibilité 1.3.x : aucune horloge PRI indépendante en 1.3.200."""
        return

    # MÉTHODE : FoxCatEnergyCoordinator._pri_guard — Garde minimale de la réduction puissance onduleur.
    def _pri_guard(self) -> bool:
        """Garde minimale de la réduction puissance onduleur."""
        if not bool(self.settings.get("regulation_active")):
            self.pri_state["guard_reason"] = "regulation_inactive"
            return False
        if not bool(self.settings.get("pri_enabled")):
            self.pri_state["guard_reason"] = "reduction_onduleur_desactivee"
            return False
        if not pri_mode_allowed(self.settings.get("mode")):
            self.pri_state["guard_reason"] = f"mode_{self.settings.get('mode')}"
            return False
        if self.backup_active and str(self.settings.get("network_policy")) != NETWORK_POLICY_ZERO_INJECTION:
            # Backup : l'onduleur n'est plus bridé, sauf si la politique réseau impose zéro injection.
            self.pri_state["guard_reason"] = "backup_internet_coupe"
            return False
        if pri_feedback_logic.command_blocked(self.pri_state.get("command_availability")):
            # Retour réel configuré mais illisible : le contrôleur (LOGO) ou sa liaison est coupé.
            self.pri_state["guard_reason"] = "logo_indisponible"
            return False
        self.pri_state["guard_reason"] = "OK"
        return True


    # MÉTHODE : FoxCatEnergyCoordinator._rrcr_code — Rrcr code
    def _rrcr_code(self) -> str:
        bits = []
        for key in (CONF_PRI_L4, CONF_PRI_L3, CONF_PRI_L2, CONF_PRI_L1):
            entity_id = self.config.get(key)
            state = self.hass.states.get(entity_id) if entity_id else None
            if not state or state.state not in {"on", "off"}:
                return "????"
            bits.append("1" if state.state == "on" else "0")
        return "".join(bits)

    # MÉTHODE : FoxCatEnergyCoordinator._rrcr_level — Rrcr level
    def _rrcr_level(self) -> int:
        return RRCR_CODE_TO_LEVEL.get(self._rrcr_code(), -1)

    # MÉTHODE : FoxCatEnergyCoordinator._rrcr_feedback_code — Code RRCR relu sur le retour physique (ex. LOGO NQ9..NQ12)
    def _rrcr_feedback_code(self) -> str | None:
        """Code relu sur les retours réels L4 L3 L2 L1, ou ``None`` si non configurés."""
        entities = [self.config.get(key) for key in (CONF_PRI_RET_L4, CONF_PRI_RET_L3, CONF_PRI_RET_L2, CONF_PRI_RET_L1)]
        if not all(entities):
            return None
        states = []
        for entity_id in entities:
            state = self.hass.states.get(entity_id)
            states.append(state.state if state else None)
        return pri_feedback_logic.feedback_code(states)

    # MÉTHODE : FoxCatEnergyCoordinator._logo_online_state — État de l'entité « LOGO en ligne » (None si non configurée)
    def _logo_online_state(self) -> str | None:
        entity_id = self.config.get(CONF_PRI_LOGO_ONLINE)
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        return state.state if state else "unavailable"

    # MÉTHODE : FoxCatEnergyCoordinator._refresh_pri_feedback — Met à jour la disponibilité de la commande et le code de retour
    def _refresh_pri_feedback(self) -> str | None:
        fb_code = self._rrcr_feedback_code()
        code = self._rrcr_code()
        self.pri_state["feedback_code"] = fb_code
        logo_online = self._logo_online_state()
        self.pri_state["logo_online"] = logo_online
        self.pri_state["command_availability"] = pri_feedback_logic.command_availability(code, fb_code, logo_online)
        return fb_code

    # MÉTHODE : FoxCatEnergyCoordinator._apply_rrcr_level — Envoie une commande RRCR sans jamais bloquer Onduleur Core.
    async def _apply_rrcr_level(self, level: int) -> bool:
        """Envoie une commande RRCR sans jamais bloquer Onduleur Core."""
        code = RRCR_LEVEL_TO_CODE.get(int(level))
        if code is None:
            return False
        entities = [self.config.get(CONF_PRI_L4), self.config.get(CONF_PRI_L3), self.config.get(CONF_PRI_L2), self.config.get(CONF_PRI_L1)]
        if not all(entities):
            return False
        async with self._inverter_action_lock:
            for entity_id, bit in zip(entities, code, strict=True):
                try:
                    # blocking=False : la décision PRI ne dépend jamais d'une réponse
                    # de service Home Assistant. L'état réel est contrôlé ensuite.
                    await asyncio.wait_for(
                        self.hass.services.async_call(
                            "switch", "turn_on" if bit == "1" else "turn_off",
                            {"entity_id": entity_id}, blocking=False,
                        ),
                        timeout=2.0,
                    )
                except asyncio.TimeoutError:
                    self.pri_state["actuator_last_error"] = f"Timeout service RRCR {entity_id}."
                    return False
        return True

    # MÉTHODE : FoxCatEnergyCoordinator._wait_rrcr_code — Wait rrcr code
    async def _wait_rrcr_code(self, code: str, timeout: float = 5.0) -> bool:
        end = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < end:
            if self._rrcr_code() == code:
                return True
            await asyncio.sleep(0.25)
        return self._rrcr_code() == code

    # MÉTHODE : FoxCatEnergyCoordinator._queue_pri_target — Mémorise uniquement la dernière consigne physique demandée
    def _queue_pri_target(
        self,
        level: int,
        *,
        frame_id: int,
        frame_serial: int,
        pv_before: float,
        reason: str,
    ) -> None:
        """Mémorise uniquement la dernière consigne physique demandée.

        Toutes les trames sont calculées immédiatement. Le worker RRCR ne crée
        donc jamais une file de vieilles trames : il converge vers la consigne
        issue de la publication la plus récente.
        """
        self._pri_requested = {
            "level": int(level),
            "frame_id": int(frame_id),
            "frame_serial": int(frame_serial),
            "pv_before": float(pv_before),
            "reason": str(reason),
            "requested_at": dt_util.now(),
        }
        self.pri_state["actuator_target_level"] = int(level)
        self.pri_state["actuator_status"] = "QUEUED"
        if self._pri_actuator_task is None or self._pri_actuator_task.done():
            self._pri_actuator_task = self.hass.async_create_task(self._pri_actuator_loop())

    # MÉTHODE : FoxCatEnergyCoordinator._pri_actuator_loop — Applique la dernière consigne RRCR avec timeout et sans bloquer les trames.
    async def _pri_actuator_loop(self) -> None:
        """Applique la dernière consigne RRCR avec timeout et sans bloquer les trames."""
        try:
            while self._pri_requested is not None:
                request = self._pri_requested
                self._pri_requested = None
                target = int(request["level"])
                current = self._rrcr_level()
                self.pri_state["actuator_status"] = "EXECUTION"
                self.pri_state["actuator_target_level"] = target
                self.pri_state["actuator_last_error"] = ""

                self._refresh_pri_feedback()
                if pri_feedback_logic.command_blocked(self.pri_state.get("command_availability")):
                    # Garde LOGO : aucune commande tant que le retour réel est illisible.
                    self.pri_state["actuator_status"] = "BLOQUE_LOGO"
                    self.pri_state["actuator_last_error"] = "LOGO indisponible : commande RRCR non envoyée."
                    continue

                if current == target:
                    self.pri_state["actuator_status"] = "OK"
                    continue

                try:
                    sent = await asyncio.wait_for(self._apply_rrcr_level(target), timeout=4.0)
                except asyncio.TimeoutError:
                    sent = False
                    self.pri_state["actuator_last_error"] = f"Timeout global commande RRCR {target} %."

                # Si une trame plus récente a changé la cible pendant l'envoi,
                # on ne perd pas de temps à valider une consigne déjà obsolète.
                if self._pri_requested is not None and int(self._pri_requested.get("level", target)) != target:
                    self.pri_state["actuator_status"] = "SUPERSEDED"
                    continue

                confirmed = sent and await self._wait_rrcr_code(RRCR_LEVEL_TO_CODE[target], timeout=5.0)
                if not confirmed:
                    self.pri_state["ack_rrcr"] = "FAILED"
                    self.pri_state["actuator_status"] = "FAILED"
                    if not self.pri_state.get("actuator_last_error"):
                        self.pri_state["actuator_last_error"] = f"RRCR {target} % non confirmé avant timeout."
                    # Pas de rollback bloquant : la prochaine publication reste
                    # souveraine et peut immédiatement demander une autre cible.
                    continue

                # Si plusieurs trames ont demandé la même cible pendant la
                # commutation, rattacher l'ACK physique à la plus récente.
                if self._pri_requested is not None and int(self._pri_requested.get("level", -1)) == target:
                    request = self._pri_requested
                    self._pri_requested = None

                self.pri_state.update({
                    "current_level": target,
                    "ack_rrcr": "PENDING",
                    "ack_inverter": "PENDING",
                    "ack_grid": "PENDING",
                    "ack_logo": "PENDING" if self._rrcr_feedback_code() is not None else pri_feedback_logic.ACK_LOGO_NOT_CONFIGURED,
                    "pending_level": target,
                    "pending_frame_id": int(request["frame_id"]),
                    "pending_frame_serial": int(request["frame_serial"]),
                    "pending_pv_before": float(request["pv_before"]),
                    "actuator_status": "OK",
                })
                self.async_set_updated_data(self._build_data())
        except asyncio.CancelledError:
            self.pri_state["actuator_status"] = "CANCELLED"
            raise
        except Exception as err:  # pragma: no cover - defensive HA runtime
            _LOGGER.exception("FoxCat PRI actuator error: %s", err)
            self.pri_state["actuator_status"] = "FAILED"
            self.pri_state["actuator_last_error"] = str(err)

    # MÉTHODE : FoxCatEnergyCoordinator.async_release_pri_100 — traitement asynchrone : release pri 100
    async def async_release_pri_100(self, reason: str) -> None:
        # A-19 : une consigne PRI encore en attente ne doit pas s'appliquer juste après la libération.
        self._pri_requested = None
        entities = [self.config.get(CONF_PRI_L1), self.config.get(CONF_PRI_L2), self.config.get(CONF_PRI_L3), self.config.get(CONF_PRI_L4)]
        if not all(entities):
            self.pri_state.update({"current_level": 100, "target_level": 100, "code": "0000", "last_reason": f"{reason} Relais PRI non configurés."})
            return
        try:
            sent = await self._apply_rrcr_level(100)
            confirmed = sent and await self._wait_rrcr_code(RRCR_LEVEL_TO_CODE[100], timeout=5.0)
            if not confirmed:
                raise RuntimeError(f"RRCR 100 % non confirmé (code={self._rrcr_code()}).")
            self.pri_state.update({"current_level": 100, "target_level": 100, "code": "0000", "direction": "maintien", "last_reason": reason, "ack_rrcr": "OK"})
        except Exception as err:  # pragma: no cover
            _LOGGER.warning("Unable to release PRI to 100%%: %s", err)
            self.pri_state["ack_rrcr"] = "FAILED"
            self.pri_state["last_reason"] = f"Échec fail-safe 100 % : {err}"

    # MÉTHODE : FoxCatEnergyCoordinator._classify_pri_grid — Classe le résultat réseau PRI sans lever d'exception
    def _classify_pri_grid(self, snapshot: EnergySnapshot) -> str:
        """Classe le résultat réseau PRI sans lever d'exception.

        Le réseau signé FoxCat est positif en prélèvement et négatif en
        réinjection. L'ACK est OK tant que la trame reste dans l'enveloppe
        configurable ; sinon la cause est explicitement indiquée.
        """
        if not snapshot.valid:
            return "NOK_DONNEES"
        export_limit = max(float(self.settings.get("pri_export_acceptable_w", 150.0)), 0.0)
        import_limit = max(float(self.settings.get("pri_import_acceptable_w", 200.0)), 0.0)
        if snapshot.export_w > export_limit:
            return "NOK_REINJECTION"
        if snapshot.import_w > import_limit:
            return "NOK_PRELEVEMENT"
        return "OK"

    # MÉTHODE : FoxCatEnergyCoordinator._update_pri_pv_comparator — Update pri pv comparator
    def _update_pri_pv_comparator(self, snapshot: EnergySnapshot, level: int) -> None:
        # A-04 : le plafond est la puissance de l'onduleur, pas dix fois le pas PRI.
        max_w=float(self.settings.get("inverter_power_w",4000.0))
        limit=max_w*max(level,0)/100.0
        tol=float(self.settings.get("pri_pv_compare_tolerance_w",200.0))
        err=snapshot.pv_w-limit
        if level <= 0:
            state="PV_UNKNOWN"
            potential=0.0
        elif abs(err) <= tol:
            state="PV_LIMITED"
            potential=max(limit-tol,0.0)
        elif snapshot.pv_w < limit-tol:
            state="PV_BELOW_LIMIT"
            potential=max(snapshot.pv_w,0.0)
        else:
            state="PRI_INCONSISTENT"
            potential=max(snapshot.pv_w,0.0)
        self.pri_state.update({"solar_state":state,"solar_potential_min_w":potential,
                               "pv_limit_w":limit,"pv_limit_error_w":err})

    # MÉTHODE : FoxCatEnergyCoordinator._validate_pending_pri_on_frame — Validate pending pri on frame
    async def _validate_pending_pri_on_frame(self, snapshot: EnergySnapshot, *, frame_serial: int | None = None) -> None:
        if not snapshot.valid:
            return
        pending=self.pri_state.get("pending_level")
        pending_frame=self.pri_state.get("pending_frame_id")
        pending_serial=self.pri_state.get("pending_frame_serial")
        current_serial = int(frame_serial if frame_serial is not None else self._frame_serial)
        if pending is None or pending_frame is None or pending_serial is None or current_serial <= int(pending_serial):
            return
        level=self._rrcr_level()
        # ACK LOGO : le retour réel du contrôleur doit correspondre à la commande.
        fb_code = self._refresh_pri_feedback()
        self.pri_state["ack_logo"] = pri_feedback_logic.classify_ack_logo(
            RRCR_LEVEL_TO_CODE.get(int(pending)), fb_code
        )
        if self.pri_state["ack_logo"] == pri_feedback_logic.ACK_LOGO_FAILED:
            self.pri_state["last_reason"] = (
                f"ACK LOGO : retour relais {fb_code} != commande {RRCR_LEVEL_TO_CODE.get(int(pending))} ({pending}%)."
            )
        elif self.pri_state["ack_logo"] == pri_feedback_logic.ACK_LOGO_ABSENT:
            self.pri_state["last_reason"] = "ACK LOGO : retour relais illisible, commande non confirmée."
        if level != int(pending):
            self.pri_state["ack_rrcr"]="FAILED"
            self.pri_state["last_reason"]=f"ACK N+1 : RRCR {level}% != commande {pending}%."
        else:
            self.pri_state["ack_rrcr"]="OK"
            self._update_pri_pv_comparator(snapshot,level)
            self.pri_state["ack_inverter"]="OK" if self.pri_state["solar_state"]!="PRI_INCONSISTENT" else "FAILED"
            self.pri_state["ack_grid"]=self._classify_pri_grid(snapshot)
        self.pri_state["pending_level"]=None
        self.pri_state["pending_frame_id"]=None
        self.pri_state["pending_frame_serial"]=None
        self.pri_state["pending_pv_before"]=None

    # MÉTHODE : FoxCatEnergyCoordinator._run_pri_frame — Onduleur Core 1.6.150 : décision immédiate, action RRCR asynchrone.
    async def _run_pri_frame(
        self, snapshot: EnergySnapshot, *, frame_id: int | None = None, frame_serial: int | None = None
    ) -> str:
        """Onduleur Core 1.6.150 : décision immédiate, action RRCR asynchrone."""
        self.pri_state["last_engine_run"] = dt_util.now()
        self._refresh_pri_feedback()
        self.pri_state["engine_run_count"] = int(self.pri_state.get("engine_run_count", 0)) + 1

        if not snapshot.valid:
            self.pri_state["last_reason"] = "EMS Onduleur : snapshot énergétique incomplet."
            return "SNAPSHOT_INVALIDE"
        if not self._pri_guard():
            self.pri_state["last_reason"] = (
                "EMS Onduleur non exécuté : "
                f"{self.pri_state.get('guard_reason', 'raison inconnue')}."
            )
            return "GARDE_PRI_ACTIVE"

        current = self._rrcr_level()
        if current < 0:
            self.pri_state.update({"ack_rrcr":"FAILED","last_reason":"EMS Onduleur : code RRCR inconnu."})
            return "RRCR_INCONNU"

        self._update_pri_pv_comparator(snapshot, current)
        policy = str(self.settings.get("network_policy", NETWORK_POLICY_COMPENSATION))
        tariff_context = self.prices()
        decision = self.inverter_core.decide(
            snapshot,
            current,
            self.settings,
            policy,
            self.energy_bus.view(),
            tariff_regime=str(tariff_context.get("regime")),
            dynamic_export_value_eur_kwh=(
                float(tariff_context["export_value"])
                if isinstance(tariff_context.get("export_value"), (int, float))
                else None
            ),
        )

        target = max(0, min(100, int(decision.target_level)))
        direction = "remontee" if target > current else "descente" if target < current else "maintien"

        self.pri_state.update({
            "current_level": current,
            "target_level": target,
            "direction": direction,
            "last_reason": decision.reason,
            "pv_limit_w": decision.pv_limit_w,
            "pv_limit_ratio_pct": decision.pv_ratio * 100.0,
            "pv_at_limit": decision.pv_at_limit,
            "more_solar_possible": decision.more_solar_possible,
            "max_solar_reached": decision.max_solar_reached,
            "score_current": decision.score_current,
            "score_target": decision.score_target,
            "house_target_level": decision.house_target_level,
            "estimated_house_w": decision.estimated_house_w,
            "target_pv_w": decision.target_pv_w,
            "predicted_import_w": decision.predicted_import_w,
            "predicted_export_w": decision.predicted_export_w,
        })
        self.energy_bus.publish_inverter_state(
            status=decision.action,
            frame_id=int(frame_id if frame_id is not None else self._frame_id),
            frame_at=dt_util.now(),
            current_level=current,
            target_level=target,
            pv_w=snapshot.pv_w,
            pv_limit_w=decision.pv_limit_w,
            pv_ratio_pct=decision.pv_ratio * 100.0,
            pv_at_limit=decision.pv_at_limit,
            more_solar_possible=decision.more_solar_possible,
            max_solar_reached=decision.max_solar_reached,
            score_current=decision.score_current,
            score_target=decision.score_target,
            house_target_level=decision.house_target_level,
            estimated_house_w=decision.estimated_house_w,
            target_pv_w=decision.target_pv_w,
            predicted_import_w=decision.predicted_import_w,
            predicted_export_w=decision.predicted_export_w,
            network_policy=policy,
            reason=decision.reason,
        )

        effective_frame_id = int(frame_id if frame_id is not None else self._frame_id)
        effective_serial = int(frame_serial if frame_serial is not None else self._frame_serial)

        if target == current:
            # Une cible physique précédente devenue obsolète est remplacée par
            # le maintien demandé par la trame la plus récente.
            if self._pri_requested is not None and int(self._pri_requested.get("level", current)) != current:
                self._queue_pri_target(
                    current, frame_id=effective_frame_id, frame_serial=effective_serial,
                    pv_before=snapshot.pv_w, reason="Nouvelle trame : maintien prioritaire.",
                )
            self.pri_state["ack_grid"] = self._classify_pri_grid(snapshot)
            return "PROCESSED"

        # La décision de CETTE trame est terminée ici. La commande physique est
        # confiée au worker RRCR et ne retarde jamais les publications suivantes.
        self.pri_state.update({"ack_rrcr": "QUEUED", "ack_inverter": "PENDING", "ack_grid": "PENDING"})
        self._queue_pri_target(
            target, frame_id=effective_frame_id, frame_serial=effective_serial,
            pv_before=snapshot.pv_w, reason=decision.reason,
        )
        return "PROCESSED"


    # MÉTHODE : FoxCatEnergyCoordinator.async_reset_cycle — traitement asynchrone : reset cycle
    async def async_reset_cycle(self) -> None:
        self.reset_core("Cycle EMS réinitialisé manuellement.")
        if self._pri_task and not self._pri_task.done():
            self._pri_task.cancel()
        self.pri_state.update({"ack_rrcr": "IDLE", "ack_inverter": "IDLE", "ack_grid": "IDLE", "ack_logo": "IDLE", "last_reason": "Cycle PRI réinitialisé."})
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator.async_diagnostic — traitement asynchrone : diagnostic
    async def async_diagnostic(self) -> None:
        snap = self.snapshot()
        missing = []
        if self.config.get(CONF_GRID_SIGNED_SENSOR):
            for key, label in ((CONF_PV_SENSOR, "PV"), (CONF_GRID_SIGNED_SENSOR, "réseau signé")):
                if not self._numeric_valid(self.config.get(key)):
                    missing.append(label)
        else:
            for key, label in ((CONF_PV_SENSOR, "PV"), (CONF_HOUSE_SENSOR, "maison legacy"), (CONF_GRID_EXPORT_SENSOR, "export legacy"), (CONF_GRID_IMPORT_SENSOR, "import legacy")):
                if not self._numeric_valid(self.config.get(key)):
                    missing.append(label)
        legacy_on = [eid for eid in KNOWN_LEGACY_AUTOMATIONS if self._is_on(eid)]
        parts = []
        if missing:
            parts.append("Capteurs invalides : " + ", ".join(missing))
        else:
            parts.append("Sources énergétiques valides")
        if legacy_on:
            parts.append("automatisations legacy actives : " + ", ".join(legacy_on))
        parts.append(f"réseau={snap.grid_net_w:.0f} W")
        parts.append(f"PRI={self._rrcr_level()} %")
        self.core_state["last_reason"] = "Diagnostic FoxCat : " + " | ".join(parts)
        self.async_set_updated_data(self._build_data(snap))

    # MÉTHODE : FoxCatEnergyCoordinator._on_weather_refresh — Minuterie du conseil météo
    @callback
    def _on_weather_refresh(self, now: datetime) -> None:
        self.hass.async_create_task(self.async_refresh_weather())

    # MÉTHODE : FoxCatEnergyCoordinator._on_weather_settle — Règle le journal de fiabilité avant minuit
    @callback
    def _on_weather_settle(self, now: datetime) -> None:
        self.hass.async_create_task(self._async_settle_weather_journal())

    # MÉTHODE : FoxCatEnergyCoordinator._async_settle_weather_journal — Compare la prévision du matin à la production réelle
    async def _async_settle_weather_journal(self) -> None:
        try:
            pv_kwh = float(self.accounting.view()["today"]["pv_kwh"])
        except (KeyError, TypeError, ValueError):
            return
        if weather_logic.settle_day(self.weather_journal, dt_util.now().date(), pv_kwh):
            await self._async_save()
            self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._forecast_kwh — Lit un capteur de prévision solaire en kWh
    def _forecast_kwh(self, entity_id: str | None) -> float | None:
        value = self._optional_float_state(entity_id)
        if value is None:
            return None
        state = self.hass.states.get(entity_id) if entity_id else None
        unit = str(state.attributes.get("unit_of_measurement", "")) if state else ""
        return value / 1000.0 if unit == "Wh" else value

    # MÉTHODE : FoxCatEnergyCoordinator._async_fetch_weather_forecast — Prévision horaire, sinon quotidienne
    async def _async_fetch_weather_forecast(self, entity_id: str) -> tuple[list[dict[str, Any]], bool]:
        for forecast_type in ("hourly", "daily"):
            try:
                response = await self.hass.services.async_call(
                    "weather",
                    "get_forecasts",
                    {"entity_id": entity_id, "type": forecast_type},
                    blocking=True,
                    return_response=True,
                )
            except Exception:  # type non pris en charge par l'entité, ou entité indisponible
                continue
            items = ((response or {}).get(entity_id) or {}).get("forecast") or []
            if items:
                return list(items), forecast_type == "daily"
        return [], False

    # MÉTHODE : FoxCatEnergyCoordinator._daylight_hours — Durée du jour (lever à coucher) en heures
    def _daylight_hours(self, day) -> int:
        rise = sun_helper.get_astral_event_date(self.hass, "sunrise", day)
        setv = sun_helper.get_astral_event_date(self.hass, "sunset", day)
        return int(round((setv - rise).total_seconds() / 3600.0)) if rise and setv and setv > rise else 0

    # MÉTHODE : FoxCatEnergyCoordinator._weather_points — Convertit la prévision brute en points avec heures de jour
    def _weather_points(self, items: list[dict[str, Any]], daily_only: bool) -> list[weather_logic.HourPoint]:
        sun_cache: dict[Any, tuple[datetime | None, datetime | None]] = {}

        def sun_times(day):
            if day not in sun_cache:
                sun_cache[day] = (
                    sun_helper.get_astral_event_date(self.hass, "sunrise", day),
                    sun_helper.get_astral_event_date(self.hass, "sunset", day),
                )
            return sun_cache[day]

        daylight_hours_of = self._daylight_hours

        def is_daylight(at: datetime) -> bool:
            local = dt_util.as_local(at) + timedelta(minutes=30)  # milieu de l'heure
            rise, setv = sun_times(local.date())
            return bool(rise and setv and rise <= local < setv)

        tz = dt_util.DEFAULT_TIME_ZONE
        if daily_only:
            return weather_logic.build_day_points(items, daylight_hours_of=daylight_hours_of, tz=tz)
        return weather_logic.build_hour_points(items, is_daylight=is_daylight, tz=tz)

    # MÉTHODE : FoxCatEnergyCoordinator.async_refresh_weather — Met à jour le conseil météo (consultatif)
    async def async_refresh_weather(self, force: bool = False) -> None:
        entity_id = self.config.get(CONF_WEATHER_ENTITY)
        now = dt_util.now()
        if not entity_id or not bool(self.settings.get("weather_advice_enabled", True)):
            self._weather_cache = None
            self.weather_advice = weather_logic.WeatherAdvice(
                reason="Conseil météo désactivé." if entity_id else "Aucune entité météo configurée."
            )
            self.async_set_updated_data(self._build_data())
            return
        cache = self._weather_cache
        if force or cache is None or (now - cache[2]) >= timedelta(minutes=30):
            try:
                items, daily_only = await self._async_fetch_weather_forecast(str(entity_id))
                if items:
                    self._weather_cache = (self._weather_points(items, daily_only), daily_only, now)
            except Exception as err:  # pragma: no cover - la météo ne doit jamais gêner l'EMS
                _LOGGER.warning("FoxCat météo : prévision illisible (%s)", err)
        cache = self._weather_cache
        if cache is None:
            self.weather_advice = weather_logic.WeatherAdvice(
                reason="Aucune prévision reçue de l'entité météo."
            )
        else:
            points, daily_only, fetched_at = cache
            thermal = self._boiler_thermal_view()

            def solar_kwh_for(day) -> float | None:
                if day == now.date():
                    return self._forecast_kwh(self.config.get(CONF_FORECAST_REMAINING_TODAY))
                if (day - now.date()).days == 1:
                    return self._forecast_kwh(self.config.get(CONF_FORECAST_TOMORROW))
                return None

            self.weather_advice = weather_logic.build_advice(
                now,
                points,
                daily_only=daily_only,
                forecast_updated_at=fetched_at,
                solar_kwh_for=solar_kwh_for,
                boiler_missing_kwh=thermal.get("energy_missing_kwh"),
                day_hours=self._daylight_hours,
                min_confidence=float(self.settings.get("weather_min_confidence_pct", 60.0)),
            )
            if 5 <= now.hour < 10 and self.weather_advice.available:
                today = next((d for d in self.weather_advice.days if d.day == now.date()), None)
                if today and weather_logic.record_prediction(self.weather_journal, today.day, today.label, today.sun_index):
                    await self._async_save()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._weather_hold — Report optionnel de la chauffe réseau du boiler
    def _weather_hold(self, snapshot: EnergySnapshot) -> bool:
        enabled = bool(self.settings.get("weather_advice_enabled", True)) and bool(
            self.settings.get("weather_boiler_hold_enabled", False)
        )
        advice = self.weather_advice
        if tariff_dimensions(self.settings).dynamic:
            held, why = False, "Tarif dynamique : le report météo ne s'applique pas (le planificateur décide)."
        elif advice.updated_at is not None and (dt_util.now() - advice.updated_at) > timedelta(minutes=60):
            held, why = False, "Conseil météo trop ancien."
        else:
            held, why = weather_logic.should_hold_boiler_hc_start(
                advice,
                enabled=enabled,
                boiler_temp_c=float(snapshot.boiler_temp_c),
                floor_c=float(self.settings.get("weather_hold_floor_c", 38.0)),
                min_confidence=float(self.settings.get("weather_min_confidence_pct", 60.0)),
            )
        self.weather_hold_state = {"active": held, "reason": why}
        return held

    # MÉTHODE : FoxCatEnergyCoordinator._on_daily_report_tick — Déclenche le bilan du soir à l'heure réglée (une fois par jour)
    @callback
    def _on_daily_report_tick(self, now) -> None:
        if not bool(self.settings.get("daily_report_enabled", False)):
            return
        local = dt_util.as_local(now)
        wanted = str(self.settings.get("daily_report_time") or "18:30:00")[:5]
        today = local.date().isoformat()
        if local.strftime("%H:%M") != wanted or self._daily_report_last_day == today:
            return
        self._daily_report_last_day = today
        self.hass.async_create_task(self.async_send_daily_report())

    # MÉTHODE : FoxCatEnergyCoordinator.async_send_daily_report — Bilan du soir : chiffres du ledger, texte (IA ou gabarit), graphique, notification
    async def async_send_daily_report(self) -> dict[str, Any]:
        """Envoie le bilan sur le téléphone. Lecture seule du moteur : ne modifie aucune régulation."""
        local_now = dt_util.as_local(dt_util.now())

        def remember(result: dict[str, Any]) -> dict[str, Any]:
            self.daily_report_last = {**result, "at": local_now.isoformat()}
            self.async_set_updated_data(self._build_data())
            return result

        target = report_logic.normalize_notify_service(self.config.get(CONF_DAILY_REPORT_NOTIFY))
        if target is None:
            return remember({"sent": False, "source": "", "chart": False, "title": "", "message": "",
                             "error": "Aucun service de notification configuré (Prévisions et IA → Bilan du soir)."})
        if not self.hass.services.has_service(*target):
            return remember({"sent": False, "source": "", "chart": False, "title": "", "message": "",
                             "error": f"Service {target[0]}.{target[1]} introuvable."})

        alerts = [str(row.get("titre", "")) for row in ((self.data or {}).get("health") or {}).get("alerts", [])]
        facts = report_logic.facts_from_ledger(self.accounting.view()["today"], local_now.date(), alerts)
        day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        profile = [report_logic.ProfilePoint(*row) for row in self.series.profile(day_start, local_now + timedelta(minutes=1))]

        ai_entity = self.config.get(CONF_AI_TASK)
        ai_call = None
        if ai_entity and self.hass.services.has_service("ai_task", "generate_data"):
            async def ai_call(prompt: str) -> Any:
                response = await self.hass.services.async_call(
                    "ai_task", "generate_data",
                    {"entity_id": ai_entity, "task_name": "FoxCat - Bilan du soir", "instructions": prompt},
                    blocking=True, return_response=True,
                )
                return response.get("data") if isinstance(response, dict) else None

        chart_writer = None
        if bool(self.settings.get("daily_report_chart_enabled", True)):
            async def chart_writer(points, report_facts) -> str | None:
                name = f"bilan_{report_facts.day:%Y%m%d}.png"
                directory = self.hass.config.path("www", "foxcat")
                ok = await self.hass.async_add_executor_job(report_logic.write_chart_file, directory, name, points, report_facts)
                return f"/local/foxcat/{name}" if ok else None

        async def notify(title: str, message: str, image_url: str | None) -> None:
            data: dict[str, Any] = {"tag": "foxcat_bilan", "channel": "FoxCat Bilan", "importance": "default"}
            if image_url:
                data["image"] = image_url
            await self.hass.services.async_call(target[0], target[1], {"title": title, "message": message, "data": data}, blocking=True)

        result = await report_logic.run_report(
            facts, profile, notify=notify, ai_call=ai_call, chart_writer=chart_writer, installation=self.installation_name,
        )
        return remember(result.as_dict())

    # MÉTHODE : FoxCatEnergyCoordinator.async_ask_foxy — Question à Foxy : situation du moteur envoyée à l'AI Task
    async def async_ask_foxy(self, question: str) -> dict[str, Any]:
        """Lecture seule : répond à une question, ne commande aucun appareil."""
        question = foxy_logic.clean_question(question)
        if not question:
            return {"reponse": "Posez-moi une question sur la maison.", "source": "moteur"}
        data = self.data or self._build_data()
        current = foxy_logic.speak(data)["message"]
        ai_entity = self.config.get(CONF_AI_TASK)
        if not ai_entity or not self.hass.services.has_service("ai_task", "generate_data"):
            return {"reponse": f"{current} Pour discuter, choisissez un agent IA (AI Task) dans les options FoxCat, menu « Prévisions et IA ».", "source": "moteur"}
        prompt = foxy_logic.build_prompt(question, foxy_logic.facts(data), self._foxy_history, self.installation_name)
        try:
            async with asyncio.timeout(foxy_logic.AI_TIMEOUT_S):
                response = await self.hass.services.async_call(
                    "ai_task", "generate_data",
                    {"entity_id": ai_entity, "task_name": "FoxCat - Question à Foxy", "instructions": prompt},
                    blocking=True, return_response=True,
                )
            answer = foxy_logic.sanitize_answer(response.get("data") if isinstance(response, dict) else None)
        except Exception as err:  # noqa: BLE001 - l'IA est facultative
            _LOGGER.warning("Foxy : l'IA n'a pas répondu (%s)", err)
            answer = None
        if answer is None:
            return {"reponse": f"L’IA ne répond pas pour le moment. Voici ce que je fais : {current}", "source": "moteur"}
        self._foxy_history = [*self._foxy_history, (question, answer)][-foxy_logic.HISTORY_MAX:]
        return {"reponse": answer, "source": "ia"}

    # MÉTHODE : FoxCatEnergyCoordinator.async_analyze_solar — traitement asynchrone : analyze solar
    async def async_analyze_solar(self, analysis_type: str = "RÉÉVALUATION MANUELLE") -> None:
        if not bool(self.settings.get("solar_advisor_enabled")):
            return
        ai_entity = self.config.get(CONF_AI_TASK)
        if ai_entity and self.hass.services.has_service("ai_task", "generate_data"):
            try:
                prompt = self._solar_prompt(analysis_type)
                structure = {
                    "decision": {"selector": {"select": {"options": ["OUI", "NON"]}}},
                    "debut": {"selector": {"text": {}}},
                    "fin": {"selector": {"text": {}}},
                    "confiance": {"selector": {"number": {"min": 0, "max": 100, "step": 1}}},
                    "potentiel": {"selector": {"select": {"options": ["Aucun", "Faible", "Moyen", "Bon", "Fort"]}}},
                    "tendance": {"selector": {"select": {"options": ["NOUVELLE", "CONFIRMÉE", "DÉCALÉE", "DÉGRADÉE", "ANNULÉE"]}}},
                    "justification": {"selector": {"text": {}}},
                }
                response = await self.hass.services.async_call(
                    "ai_task",
                    "generate_data",
                    {"entity_id": ai_entity, "task_name": f"FoxCat IA - Prévision solaire - {analysis_type}", "instructions": prompt, "structure": structure},
                    blocking=True,
                    return_response=True,
                )
                payload = response.get("data", response) if isinstance(response, dict) else {}
                decision = str(payload.get("decision", "NON"))
                potential = str(payload.get("potentiel", "Aucun"))
                trend = str(payload.get("tendance", "NOUVELLE"))
                if decision in {"OUI", "NON"} and potential in {"Aucun", "Faible", "Moyen", "Bon", "Fort"} and trend in {"NOUVELLE", "CONFIRMÉE", "DÉCALÉE", "DÉGRADÉE", "ANNULÉE"}:
                    self.solar_forecast = SolarForecast(
                        available=decision == "OUI",
                        start=str(payload.get("debut", "--:--")),
                        end=str(payload.get("fin", "--:--")),
                        confidence=max(0.0, min(100.0, float(payload.get("confiance", 0)))),
                        potential=potential,
                        trend=trend,
                        reason=str(payload.get("justification", ""))[:255],
                        raw=f"{decision} | {payload.get('debut','--:--')}-{payload.get('fin','--:--')} | {payload.get('confiance',0)}% | {potential} | {trend}",
                    )
                    await self._async_save()
                    self.async_set_updated_data(self._build_data())
                    return
            except Exception as err:  # pragma: no cover
                _LOGGER.warning("FoxCat IA : AI Task indisponible, fallback déterministe utilisé: %s", err)
        self._deterministic_solar_fallback(analysis_type)
        await self._async_save()
        self.async_set_updated_data(self._build_data())

    # MÉTHODE : FoxCatEnergyCoordinator._deterministic_solar_fallback — Deterministic solar fallback
    def _deterministic_solar_fallback(self, analysis_type: str) -> None:
        values = [
            self._optional_float_state(self.config.get(CONF_FORECAST_NOW)),
            self._optional_float_state(self.config.get(CONF_FORECAST_1H)),
            self._optional_float_state(self.config.get(CONF_FORECAST_NEXT_HOUR)),
        ]
        numeric = [v for v in values if v is not None]
        power = max(numeric) if numeric else 0.0
        min_w = float(self.settings["solar_threshold_min_w"])
        possible = float(self.settings["solar_threshold_possible_w"])
        good = float(self.settings["solar_threshold_good_w"])
        strong = float(self.settings["solar_threshold_strong_w"])
        if power >= strong:
            potential, confidence = "Fort", 85.0
        elif power >= good:
            potential, confidence = "Bon", 78.0
        elif power >= possible:
            potential, confidence = "Moyen", 70.0
        elif power >= min_w:
            potential, confidence = "Faible", 55.0
        else:
            potential, confidence = "Aucun", 30.0
        available = potential in {"Moyen", "Bon", "Fort"} and confidence >= float(self.settings["solar_confidence_min_percent"])
        peak_state = self.hass.states.get(self.config.get(CONF_FORECAST_PEAK_TODAY)) if self.config.get(CONF_FORECAST_PEAK_TODAY) else None
        peak = peak_state.state if peak_state and peak_state.state not in {"unknown", "unavailable"} else "--:--"
        self.solar_forecast = SolarForecast(
            available=available,
            start=peak if available else "--:--",
            end="--:--",
            confidence=confidence,
            potential=potential,
            trend="NOUVELLE",
            reason=f"Fallback local {analysis_type.lower()} : potentiel {potential.lower()}.",
            raw=f"{'OUI' if available else 'NON'} | {peak}---:-- | {confidence:.0f}% | {potential} | NOUVELLE",
        )

    # MÉTHODE : FoxCatEnergyCoordinator._solar_prompt — Solar prompt
    def _solar_prompt(self, analysis_type: str) -> str:
        snap = self.snapshot()
        # MÉTHODE : FoxCatEnergyCoordinator.st — St
        def st(key: str) -> str:
            eid = self.config.get(key)
            state = self.hass.states.get(eid) if eid else None
            return state.state if state else "indisponible"
        return f"""Tu es le module IA prédictif solaire de FoxCat Energy. Tu es uniquement consultatif : ne commande aucun équipement et ne modifies aucune consigne. L’EMS FoxCat reste seul décisionnaire.

Analyse: {analysis_type}
Date/heure: {dt_util.now().strftime('%d/%m/%Y %H:%M')}
PV réel: {snap.pv_w:.0f} W
Maison réelle: {snap.house_w:.0f} W
Export compteur: {snap.export_w:.0f} W
Import compteur: {snap.import_w:.0f} W
Température boiler: {snap.boiler_temp_c:.1f} °C
Confort minimal: {float(self.settings['boiler_temp_normal_c']):.0f} °C
{rules.hp_hc_windows_text(self.settings)}
Forecast maintenant: {st(CONF_FORECAST_NOW)}
Cette heure: {st(CONF_FORECAST_THIS_HOUR)}
Heure suivante: {st(CONF_FORECAST_NEXT_HOUR)}
Restant aujourd'hui: {st(CONF_FORECAST_REMAINING_TODAY)}
Pic aujourd'hui: {st(CONF_FORECAST_PEAK_TODAY)}
Demain: {st(CONF_FORECAST_TOMORROW)}
Pic demain: {st(CONF_FORECAST_PEAK_TOMORROW)}

Cherche une fenêtre solaire exploitable avant la prochaine échéance énergétique pertinente. Une faible production actuelle n'annule pas une fenêtre future. Ne confonds pas production PV et surplus disponible. Si plusieurs fenêtres existent, choisis une seule fenêtre, stable et durable. À 15:00, privilégie la garantie thermique avant 17:00. Fournis uniquement les champs structurés demandés. Justification: maximum 12 mots."""

    # MÉTHODE : FoxCatEnergyCoordinator._legacy_conflict — Legacy conflict
    def _legacy_conflict(self) -> bool:
        return any(self._is_on(eid) for eid in KNOWN_LEGACY_AUTOMATIONS)

    # MÉTHODE : FoxCatEnergyCoordinator._comparison_tariffs — Tarifs à comparer
    def _comparison_tariffs(self) -> list[Tariff]:
        """Tarif actuel (prix lus), contrat saisi, puis tarifs de comparaison de l'utilisateur."""
        tariffs: list[Tariff] = [observed_tariff()]
        contract = tariff_from_settings(self.settings)
        if contract is not None:
            tariffs.append(contract)
        raw = self.entry.options.get("tariff_comparison")
        for item in raw if isinstance(raw, list) else []:
            try:
                tariff = Tariff.from_dict(item)
            except TariffError:
                _LOGGER.warning("Tarif de comparaison ignoré (définition invalide) : %s", item)
                continue
            if all(tariff.id != known.id for known in tariffs):
                tariffs.append(tariff)
        return tariffs

    # MÉTHODE : FoxCatEnergyCoordinator._grid_costs_view — Coûts de réseau saisis, et contrôle avec l'intégration de prix
    def _grid_costs_view(
        self, grid_costs: GridCosts, month_slots: list[Any], peak_history: list[float] | None = None
    ) -> dict[str, Any]:
        """Coûts de réseau configurés et valeurs lues dans l'intégration de prix.

        Les valeurs de l'intégration servent uniquement de contrôle : elles ne sont
        jamais additionnées aux coûts calculés par FoxCat.
        """
        entities = {
            "capacity_cost_integration": self.config.get(CONF_GRID_CAPACITY_COST_ENTITY),
            "peak_kw_integration": self.config.get(CONF_GRID_PEAK_KW_ENTITY),
            "prosumer_cost_integration": self.config.get(CONF_GRID_PROSUMER_COST_ENTITY),
        }
        return {
            "configured": grid_costs.to_dict(),
            "foxcat_peak_kw": round(monthly_peak_kw(month_slots), 3),
            "billed_peak_kw": round(
                billed_peak_kw(monthly_peak_kw(month_slots), grid_costs.capacity.min_kw, peak_history), 3
            ),
            "peak_months": len(peak_history or []) + 1,
            **{key: self._optional_float_state(eid) if eid else None for key, eid in entities.items()},
        }

    # MÉTHODE : FoxCatEnergyCoordinator._tariff_comparison — Comparateur : rejoue chaque tarif sur la consommation mesurée
    def _tariff_comparison(self) -> dict[str, Any]:
        """Rejoue chaque tarif sur la consommation mesurée (aujourd'hui, ce mois).

        Le résultat est mis en cache COMPARISON_REFRESH_S secondes : la valorisation
        parcourt au plus un mois de créneaux et n'a pas à tourner à chaque trame.
        """
        now = dt_util.now()
        cache = self._comparison_cache
        if cache is not None and (now - cache[0]).total_seconds() < COMPARISON_REFRESH_S:
            return cache[1]
        try:
            tariffs = self._comparison_tariffs()
            month_start, _ = window_bounds(now, "month")
            horizon = now + timedelta(minutes=1)
            month_slots = self.series.slots(month_start, horizon)
            grid_costs = GridCosts.from_settings(self.settings)
            peak_history = self.series.previous_peaks_kw(month_start)
            result: dict[str, Any] = {
                "reference": ACTIVE_TARIFF_ID,
                "tariffs": {t.id: t.name for t in tariffs},
                "generated_at": now.isoformat(),
            }
            for period in ("today", "month"):
                start, _ = window_bounds(now, period)
                window = [slot for slot in month_slots if slot.at >= start]
                result[period] = compare_tariffs(
                    window, tariffs, month_slots=month_slots, reference_id=ACTIVE_TARIFF_ID,
                    grid_costs=grid_costs, peak_history_kw=peak_history,
                )
            result["grid_costs"] = self._grid_costs_view(grid_costs, month_slots, peak_history)
        except Exception:  # pragma: no cover - le comparateur ne doit jamais casser la trame
            _LOGGER.warning("Comparateur de tarifs indisponible.", exc_info=True)
            result = {"error": True, "tariffs": {}, "today": {}, "month": {}}
        self._comparison_cache = (now, result)
        return result

    # MÉTHODE : FoxCatEnergyCoordinator._hc_parallel_open — Le boiler peut-il chauffer en parallèle d'un cycle machine ?
    def _hc_parallel_open(self, snap: EnergySnapshot | None = None) -> bool:
        """Un cycle machine ne coupe pas le boiler (les limites de puissance restent contrôlées) :

        - sous le minimum de confort (« Température reprise boiler », 40 °C chez l'utilisateur), à tout moment ;
        - sinon en bi-horaire pendant les heures creuses, boiler autorisé en HC.

        Désactivé par l'interrupteur « Boiler : chauffer en parallèle des machines ».
        """
        if not bool(self.settings.get("boiler_hc_parallel_machines", True)):
            return False
        if snap is not None and snap.boiler_temp_c < float(self.settings.get("boiler_temp_start_c", 43.0)):
            return True
        if not bool(self.settings.get("boiler_allow_hc", True)):
            return False
        if str(self.settings.get("tariff_regime", TARIFF_TOU)) != TARIFF_TOU:
            return False
        return tariff_period(dt_util.now(), self.settings) == "HC"

    # MÉTHODE : FoxCatEnergyCoordinator._sync_sockets_with_plan — Réconcilie les prises quand le plan change
    def _sync_sockets_with_plan(self, machine_states: list[dict[str, Any]]) -> None:
        """Déclenche une réconciliation des prises dès que « départ autorisé », « plage ouverte » ou « gestion »
        change pour une machine (au plus une fois par minute).

        Sans cela, un départ planifié à une heure quelconque (début des heures creuses, créneau d'un planificateur)
        n'allumait la prise qu'au prochain événement (changement de plage, de prix ou de réglage), parfois bien plus
        tard. Pas de scrutation périodique : une prise allumée à la main n'est jamais coupée sans changement du plan.
        """
        signature = rules.socket_sync_signature(machine_states)
        previous, self._socket_plan_prev = self._socket_plan_prev, signature
        if previous is None or previous == signature:
            return
        if not bool(self.settings.get("regulation_active")) or str(self.settings.get("mode")) == MODE_MANUAL:
            return
        now_s = time.monotonic()
        if now_s - self._socket_sync_at < 60.0:
            # Trop tôt : on garde l'ancienne signature pour réessayer à la trame suivante.
            self._socket_plan_prev = previous
            return
        self._socket_sync_at = now_s
        _LOGGER.debug("Plan des machines modifié : réconciliation des prises.")
        self.hass.async_create_task(self.async_reconcile_machines())

    # MÉTHODE : FoxCatEnergyCoordinator._build_data — Build data
    def _build_data(self, snapshot: EnergySnapshot | None = None) -> dict[str, Any]:
        snap = snapshot or self.snapshot()
        self._reconcile_boiler_execution(snap)
        self._journal_observe()
        rrcr_code = self._rrcr_code() if all(self.config.get(k) for k in (CONF_PRI_L1, CONF_PRI_L2, CONF_PRI_L3, CONF_PRI_L4)) else "----"
        level = RRCR_CODE_TO_LEVEL.get(rrcr_code, -1)
        self.pri_state["current_level"] = level
        self.pri_state["code"] = rrcr_code
        prices = self.prices()
        economic = self._economic_view(snap, prices=prices)
        financial = self._financial_status_view({"economic": economic})
        machines_view = self.machine_states(economic)
        self._sync_sockets_with_plan(machines_view)
        return {
            "snapshot": snap,
            "settings": dict(self.settings),
            "versions": {
                "engine": VERSION,
                "dashboard": visualisation.active_version(),
            },
            "migration": {"model_version": self.settings.get("configuration_model_version"), "notes": getattr(self, "_migration_notes", [])},
            "core": dict(self.core_state),
            "pri": dict(self.pri_state),
            "energy_bus": self.energy_bus.view(),
            "metronome": dict(self.metronome_state),
            "machine_cycles": self.machine_cycle_manager.snapshot(dt_util.now()),
            "machine_learning": self.machine_learning.view(),
            "solar": self.solar_forecast,
            "weather": {
                "entity": self.config.get(CONF_WEATHER_ENTITY),
                "advice": self.weather_advice,
                "hold": dict(self.weather_hold_state),
                "reliability": weather_logic.hit_rate(self.weather_journal, 30, today=dt_util.now().date()),
            },
            "prices": prices,
            "economic": economic,
            "boiler_thermal": self._boiler_thermal_view(snap),
            "status_summary": {
                "mode": self.settings.get("mode", MODE_ECO),
                "network_policy": self.settings.get("network_policy", NETWORK_POLICY_COMPENSATION),
                "financial_status": financial["status"],
                "financial_detail": financial["detail"],
                "financial_code": financial["code"],
                "economic_decision": economic.get("decision", {}).get("label", "Indisponible"),
            },
            "accounting": self.accounting.view(),
            "daily_report": dict(self.daily_report_last),
            "tariff_comparison": self._tariff_comparison(),
            "virtual_assets": self.virtual_assets.view(),
            "v2h": dict(self.v2h_state),
            "developer_simulation": dict(self.developer_simulation),
            "legacy_conflict": self._legacy_conflict(),
            "load_shed": {**self.load_shed_state, **self._peak_view(snap)},
            "health": self._health_view(snap, prices),
            "error_journal": self._journal_view(),
            "connectivity": backup_logic.status_view(
                online=self.connectivity.online,
                since=self.connectivity.since,
                active=self.backup_active,
                enabled=bool(self.settings.get("backup_on_offline_enabled", True)),
                saved=self.backup_state.get("machines") or {},
            ),
            "heating_boost": {**self.heating_boost_view, "applied_c": self.heating_applied_c},
            "grid_load": self._grid_load_view(snap),
            "machine_guard": {
                "active": snap.machine_active,
                "boiler_surplus_available_w": boiler_surplus_before_load_w(snap),
                "boiler_allowed": protected_cycle_boiler_allowed(snap, self.settings, hc_parallel=self._hc_parallel_open(snap)),
                "hc_parallel": self._hc_parallel_open(snap),
            },
            "machines": machines_view,
            "machine_window": {machine.machine_id: machine_allowed(machine, dt_util.now()) for machine in self.controllable_machines},
        }
