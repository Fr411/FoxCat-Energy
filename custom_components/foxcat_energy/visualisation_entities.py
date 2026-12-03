"""Entités de la couche visualisation (boutons et sélecteur de dashboard).

LOI 2 : ces entités appartiennent à la visualisation. Le moteur ne les requiert
jamais ; si ``dashboard/`` est indisponible, elles ne sont simplement pas créées.
Les clés (``unique_id``) sont inchangées par rapport aux versions précédentes.
"""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.components.select import SelectEntity

from . import visualisation
from .button import FoxCatActionButton
from .entity import FoxCatEntity
from .runtime.coordinator import FoxCatEnergyCoordinator


class FoxCatDashboardButton(FoxCatActionButton):
    """Boutons de gestion des dashboards (régénérer, sauvegarder, fusionner)."""

    async def async_press(self) -> None:
        from .dashboard.dashboard import (
            async_apply_user_dashboard_to_latest,
            async_regenerate_dashboard,
            async_save_user_dashboard,
        )
        from homeassistant.components import persistent_notification

        coordinator = self.coordinator
        if self._action == "dashboard":
            await async_regenerate_dashboard(self.hass, coordinator.entry, coordinator.config)
        elif self._action in ("save_user_dashboard", "apply_user_dashboard"):
            try:
                if self._action == "save_user_dashboard":
                    result = await async_save_user_dashboard(self.hass, coordinator.entry, coordinator.config)
                    message = f"Dashboard personnalisé sauvegardé dans `{result}`."
                else:
                    status = await async_apply_user_dashboard_to_latest(
                        self.hass, coordinator.entry, coordinator.config
                    )
                    message = (
                        "Vos personnalisations ont été fusionnées avec la dernière "
                        f"version FoxCat ({status['active_version']})."
                    )
            except (OSError, ValueError) as err:
                persistent_notification.async_create(self.hass, str(err), title="Dashboard FoxCat Energy")
                return
            persistent_notification.async_create(self.hass, message, title="Dashboard FoxCat Energy")
        coordinator.async_set_updated_data(coordinator._build_data())


def visualisation_buttons(coordinator: FoxCatEnergyCoordinator) -> list[ButtonEntity]:
    if not visualisation.available():
        return []
    return [
        FoxCatDashboardButton(coordinator, "regenerer_dashboard", "Régénérer le dashboard FoxCat",
                              "mdi:view-dashboard-edit-outline", "diagnostic", "dashboard"),
        FoxCatDashboardButton(coordinator, "sauvegarder_dashboard_utilisateur", "Enregistrer mon dashboard personnalisé",
                              "mdi:content-save-outline", "diagnostic", "save_user_dashboard"),
        FoxCatDashboardButton(coordinator, "fusionner_dashboard_utilisateur",
                              "Appliquer mes personnalisations à la dernière version",
                              "mdi:source-branch-sync", "diagnostic", "apply_user_dashboard"),
    ]


class FoxCatDashboardVersionSelect(FoxCatEntity, SelectEntity):
    # MÉTHODE : FoxCatDashboardVersionSelect.options — Options
    @property
    def options(self) -> list[str]:
        from .dashboard.dashboard import cached_dashboard_label, cached_dashboard_options

        return [cached_dashboard_label(option) for option in cached_dashboard_options()]

    # MÉTHODE : FoxCatDashboardVersionSelect.__init__ — méthode spéciale __init__
    def __init__(self, coordinator: FoxCatEnergyCoordinator) -> None:
        super().__init__(coordinator, "dashboard_version", "Version du dashboard", "mdi:view-dashboard", "diagnostic")

    # MÉTHODE : FoxCatDashboardVersionSelect.current_option — Current option
    @property
    def current_option(self) -> str | None:
        from .dashboard.dashboard import cached_dashboard_label, cached_dashboard_status

        active = cached_dashboard_status().get("active_version")
        active = cached_dashboard_label(active) if active else active
        return active if active in self.options else (self.options[0] if self.options else None)

    # MÉTHODE : FoxCatDashboardVersionSelect.async_select_option — traitement asynchrone : select option
    async def async_select_option(self, option: str) -> None:
        if option not in self.options:
            return
        from .dashboard.dashboard import (
            CUSTOM_DASHBOARD_OPTION,
            async_switch_dashboard,
            dashboard_version_for_label,
            refresh_dashboard_cache,
        )

        if option == CUSTOM_DASHBOARD_OPTION:
            return

        try:
            await async_switch_dashboard(
                self.coordinator.hass,
                self.coordinator.entry,
                self.coordinator.config,
                dashboard_version_for_label(option),
            )
        except ValueError as err:
            from homeassistant.components import persistent_notification

            persistent_notification.async_create(
                self.coordinator.hass,
                str(err),
                title="Dashboard FoxCat Energy",
            )
            return
        await self.coordinator.hass.async_add_executor_job(refresh_dashboard_cache, self.coordinator.hass)
        self.coordinator.async_set_updated_data(self.coordinator._build_data())



def visualisation_selects(coordinator: FoxCatEnergyCoordinator) -> list[SelectEntity]:
    if not visualisation.available():
        return []
    return [FoxCatDashboardVersionSelect(coordinator)]
