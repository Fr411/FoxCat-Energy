from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, INACTIVE_SETTING_REASON, INACTIVE_SETTINGS, SWITCH_DEFINITIONS
from .runtime.coordinator import FoxCatEnergyCoordinator
from .entity import FoxCatEntity
from .domain.loads.devices import DeviceDefinition, device_definitions
from .domain.loads.machines import MachineDefinition


# FONCTION : _device_for — Device for
def _device_for(key: str) -> str:
    if key.startswith(("boiler", "antilegionella")) or key == "agressivite_ecs":
        return "boiler"
    if key.startswith("pri"):
        return "pri"
    if key in {"washer_enabled", "dryer_enabled", "dishwasher_enabled"}:
        return "machines"
    if key in {"solar_advisor_enabled", "solar_forecast_arbitrage", "weather_advice_enabled", "weather_boiler_hold_enabled", "daily_report_enabled", "daily_report_chart_enabled"}:
        return "ai"
    if key == "predictive_pricing_enabled" or key.startswith("dynamic_") or key.startswith("economic_"):
        return "pricing"
    return "ems"


# FONCTION ASYNCHRONE : async_setup_entry — traitement asynchrone : setup entry
async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    coordinator: FoxCatEnergyCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities = [FoxCatSettingSwitch(coordinator, key, name, icon) for key, (name, icon) in SWITCH_DEFINITIONS.items()]
    # V1.3 : une entité de gestion par machine extensible. Les trois machines
    # historiques conservent leurs anciens switches pour compatibilité.
    legacy_keys = {"washer_enabled", "dryer_enabled", "dishwasher_enabled"}
    entities.extend(
        FoxCatMachineManagementSwitch(coordinator, machine)
        for machine in coordinator.controllable_machines
        if machine.setting_key not in legacy_keys
    )
    # Programmateur de démarrage différé : un interrupteur « activé » par machine pilotable.
    entities.extend(FoxCatMachineProgramSwitch(coordinator, machine) for machine in coordinator.controllable_machines)
    entities.extend(
        FoxCatDeviceSwitch(coordinator, definition)
        for definition in device_definitions()
    )
    async_add_entities(entities)


class FoxCatSettingSwitch(FoxCatEntity, SwitchEntity):
    # MÉTHODE : FoxCatSettingSwitch.__init__ — méthode spéciale __init__
    def __init__(self, coordinator: FoxCatEnergyCoordinator, key: str, name: str, icon: str) -> None:
        super().__init__(coordinator, key, name, icon, _device_for(key))
        if key == "predictive_pricing_enabled":
            self._attr_suggested_object_id = "foxcat_predictive_pricing_enabled"
        elif key == "solar_forecast_arbitrage":
            self._attr_suggested_object_id = "foxcat_solar_forecast_arbitrage"
        if key in INACTIVE_SETTINGS:
            # A-03 : réglage que le moteur actuel ne lit pas. L'entité est conservée (tableaux de bord, profils).
            self._attr_entity_registry_enabled_default = False
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def extra_state_attributes(self) -> dict[str, str] | None:
        if self._key in INACTIVE_SETTINGS:
            return {"statut": "inactif", "raison": INACTIVE_SETTING_REASON}
        return None

    # MÉTHODE : FoxCatSettingSwitch.is_on — Is on
    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.settings.get(self._key, False))

    # MÉTHODE : FoxCatSettingSwitch.async_turn_on — traitement asynchrone : turn on
    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_setting(self._key, True)

    # MÉTHODE : FoxCatSettingSwitch.async_turn_off — traitement asynchrone : turn off
    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_setting(self._key, False)


class FoxCatMachineManagementSwitch(FoxCatEntity, SwitchEntity):
    # MÉTHODE : FoxCatMachineManagementSwitch.__init__ — méthode spéciale __init__
    def __init__(self, coordinator: FoxCatEnergyCoordinator, machine: MachineDefinition) -> None:
        self.machine = machine
        super().__init__(coordinator, f"machine_{machine.machine_id}_gestion", f"Gestion {machine.name}", "mdi:power-socket-eu", "machines")

    # MÉTHODE : FoxCatMachineManagementSwitch.is_on — Is on
    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.settings.get(self.machine.setting_key, self.machine.automatic_default))

    # MÉTHODE : FoxCatMachineManagementSwitch.async_turn_on — traitement asynchrone : turn on
    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_machine_enabled(self.machine.machine_id, True)

    # MÉTHODE : FoxCatMachineManagementSwitch.async_turn_off — traitement asynchrone : turn off
    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_machine_enabled(self.machine.machine_id, False)


class FoxCatMachineProgramSwitch(FoxCatEntity, SwitchEntity):
    """Active / désactive le programmateur d'une machine (« Confirmer » n'est accepté que s'il est activé)."""

    # MÉTHODE : FoxCatMachineProgramSwitch.__init__ — méthode spéciale __init__
    def __init__(self, coordinator: FoxCatEnergyCoordinator, machine: MachineDefinition) -> None:
        self.machine = machine
        safe_key = machine.machine_id.replace(" ", "_").lower()
        super().__init__(
            coordinator, f"machine_{safe_key}_programmateur_actif",
            f"Programmateur {machine.name} · activé", "mdi:timer-cog-outline", "machines",
        )

    # MÉTHODE : FoxCatMachineProgramSwitch.is_on — Is on
    @property
    def is_on(self) -> bool:
        return bool((self.coordinator.machine_deferred.get(self.machine.machine_id) or {}).get("enabled"))

    # MÉTHODE : FoxCatMachineProgramSwitch.async_turn_on — traitement asynchrone : turn on
    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_machine_program_enabled(self.machine.machine_id, True)

    # MÉTHODE : FoxCatMachineProgramSwitch.async_turn_off — traitement asynchrone : turn off
    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_machine_program_enabled(self.machine.machine_id, False)


class FoxCatDeviceSwitch(FoxCatEntity, SwitchEntity):
    # MÉTHODE : FoxCatDeviceSwitch.__init__ — méthode spéciale __init__
    def __init__(self, coordinator: FoxCatEnergyCoordinator, definition: DeviceDefinition) -> None:
        self.definition = definition
        device = {
            "inverter": "pri",
            "meter": "sources",
            "boiler": "boiler",
            "machines": "machines",
        }[definition.category]
        super().__init__(
            coordinator,
            definition.enabled_setting,
            f"{definition.name} activé",
            "mdi:power-plug",
            device,
        )

    # MÉTHODE : FoxCatDeviceSwitch.is_on — Is on
    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.settings.get(self.definition.enabled_setting, True))

    # MÉTHODE : FoxCatDeviceSwitch.async_turn_on — traitement asynchrone : turn on
    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_device_enabled(self.definition.device_id, True)

    # MÉTHODE : FoxCatDeviceSwitch.async_turn_off — traitement asynchrone : turn off
    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_device_enabled(self.definition.device_id, False)
