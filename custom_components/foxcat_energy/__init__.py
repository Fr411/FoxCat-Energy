from __future__ import annotations

import logging
from pathlib import Path

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError

from .device_cleanup import async_remove_obsolete_devices
from .const import DEFAULT_SETTINGS, DOMAIN, NUMBER_DEFINITIONS, PLATFORMS, SWITCH_DEFINITIONS, TIME_SETTING_KEYS
from .runtime.coordinator import FoxCatEnergyCoordinator
from . import visualisation
from .domain.loads.devices import async_preload_device_templates
from .runtime.profiles import read_settings_profile, write_settings_profile

_LOGGER = logging.getLogger(__name__)

_PROFILE_SCHEMA = vol.Schema(
    {vol.Optional("name", default="default"): str}
)
_PROGRAM_SCHEMA = vol.Schema(
    {
        vol.Required("machine_id"): str,
        vol.Optional("ready_by"): vol.Any(None, str),
        vol.Optional("start_after"): vol.Any(None, str),
    }
)
_CANCEL_PROGRAM_SCHEMA = vol.Schema({vol.Required("machine_id"): str})
_ASK_FOXY_SCHEMA = vol.Schema({vol.Required("question"): str})


# FONCTION : _profile_directory — Profile directory
def _profile_directory(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(DOMAIN, "profiles"))


# FONCTION : _profile_setting_keys — Profile setting keys
def _profile_setting_keys(coordinator: FoxCatEnergyCoordinator) -> set[str]:
    return (
        set(DEFAULT_SETTINGS)
        | set(NUMBER_DEFINITIONS)
        | set(SWITCH_DEFINITIONS)
        | set(TIME_SETTING_KEYS)
        | {machine.setting_key for machine in coordinator.controllable_machines}
    )


# FONCTION : _coordinator — Coordinator
def _coordinator(hass: HomeAssistant) -> FoxCatEnergyCoordinator:
    coordinators = hass.data.get(DOMAIN, {})
    if not coordinators:
        raise HomeAssistantError("FoxCat Energy n’est pas configuré.")
    return next(iter(coordinators.values()))


# FONCTION : _async_register_profile_services — Initialisation register profile services
def _async_register_profile_services(hass: HomeAssistant) -> None:
    # FONCTION ASYNCHRONE : save_profile — Save profile
    async def save_profile(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        allowed = _profile_setting_keys(coordinator)
        settings = {key: value for key, value in coordinator.settings.items() if key in allowed}
        try:
            await hass.async_add_executor_job(
                write_settings_profile,
                _profile_directory(hass),
                call.data["name"],
                settings,
                allowed,
            )
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err

    # FONCTION ASYNCHRONE : load_profile — Load profile
    async def load_profile(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        try:
            values = await hass.async_add_executor_job(
                read_settings_profile,
                _profile_directory(hass),
                call.data["name"],
                _profile_setting_keys(coordinator),
            )
            await coordinator.async_apply_settings_profile(values)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err

    # FONCTION ASYNCHRONE : reset_settings — Reset settings
    async def reset_settings(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        defaults = dict(DEFAULT_SETTINGS)
        defaults.update(
            {
                machine.setting_key: machine.automatic_default
                for machine in coordinator.controllable_machines
            }
        )
        await coordinator.async_apply_settings_profile(defaults)

    # FONCTION ASYNCHRONE : program_machine — Arme le programmateur d'une machine (démarrage différé)
    async def program_machine(call: ServiceCall) -> None:
        coordinator = _coordinator(hass)
        ok = await coordinator.async_program_machine(
            call.data["machine_id"], call.data.get("ready_by"), call.data.get("start_after"),
        )
        if not ok:
            raise HomeAssistantError(str(coordinator.core_state.get("last_reason") or "Programmateur refusé."))

    # FONCTION ASYNCHRONE : cancel_machine_program — Annule programme et attente d'une machine
    async def cancel_machine_program(call: ServiceCall) -> None:
        await _coordinator(hass).async_cancel_machine_program(call.data["machine_id"])

    # FONCTION ASYNCHRONE : send_daily_report — Envoie le bilan du soir maintenant (test), sans tenir compte de l'interrupteur
    async def send_daily_report(call: ServiceCall) -> None:
        result = await _coordinator(hass).async_send_daily_report()
        if not result.get("sent"):
            raise HomeAssistantError(str(result.get("error") or "Bilan du soir non envoyé."))

    # FONCTION ASYNCHRONE : ask_foxy — Question à Foxy, la réponse revient à l'appelant
    async def ask_foxy(call: ServiceCall) -> dict:
        return await _coordinator(hass).async_ask_foxy(call.data["question"])

    if not hass.services.has_service(DOMAIN, "ask_foxy"):
        hass.services.async_register(DOMAIN, "ask_foxy", ask_foxy, schema=_ASK_FOXY_SCHEMA, supports_response=SupportsResponse.ONLY)

    for service, handler, schema in (
        ("send_daily_report", send_daily_report, vol.Schema({})),
        ("program_machine", program_machine, _PROGRAM_SCHEMA),
        ("cancel_machine_program", cancel_machine_program, _CANCEL_PROGRAM_SCHEMA),
    ):
        if not hass.services.has_service(DOMAIN, service):
            hass.services.async_register(DOMAIN, service, handler, schema=schema)

    services = (
        ("save_settings_profile", save_profile),
        ("load_settings_profile", load_profile),
        ("reset_settings", reset_settings),
    )
    for service, handler in services:
        if not hass.services.has_service(DOMAIN, service):
            hass.services.async_register(DOMAIN, service, handler, schema=_PROFILE_SCHEMA)


# FONCTION : _async_remove_profile_services — Initialisation remove profile services
def _async_remove_profile_services(hass: HomeAssistant) -> None:
    for service in ("save_settings_profile", "load_settings_profile", "reset_settings", "program_machine", "cancel_machine_program", "send_daily_report", "ask_foxy"):
        if hass.services.has_service(DOMAIN, service):
            hass.services.async_remove(DOMAIN, service)


# FONCTION ASYNCHRONE : async_setup_entry — traitement asynchrone : setup entry
async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})

    # Lectures de fichiers hors de la boucle d'événements.
    await async_preload_device_templates(hass)
    await hass.async_add_executor_job(visualisation.refresh_cache, hass)

    coordinator = FoxCatEnergyCoordinator(hass, entry)
    hass.data[DOMAIN][entry.entry_id] = coordinator

    await coordinator.async_initialize()
    _async_register_profile_services(hass)

    # Les plateformes sont chargées avant la génération du dashboard afin que
    # le registre Home Assistant connaisse déjà les unique_id FoxCat.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_remove_obsolete_devices(hass, entry)

    # Génère le dashboard officiel uniquement s'il n'existe pas encore.
    # Un dashboard déjà personnalisé n'est jamais écrasé au démarrage.
    for dashboard_path in await visualisation.async_ensure(hass, entry, coordinator.config):
        _LOGGER.info("Dashboard FoxCat Energy créé depuis le registre: %s", dashboard_path)

    entry.async_on_unload(
        entry.add_update_listener(_async_reload_entry)
    )

    return True


# FONCTION ASYNCHRONE : async_unload_entry — traitement asynchrone : unload entry
async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry,
        PLATFORMS,
    )

    if unload_ok:
        coordinator: FoxCatEnergyCoordinator = hass.data[DOMAIN].pop(
            entry.entry_id
        )
        await coordinator.async_shutdown()
        if not hass.data[DOMAIN]:
            _async_remove_profile_services(hass)

    return unload_ok


# FONCTION ASYNCHRONE : _async_reload_entry — Initialisation reload entry
async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
