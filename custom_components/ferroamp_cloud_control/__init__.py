"""Ferroamp Cloud Control: a Ferroamp EnergyHub through Ferroamp's cloud.

For facilities the local APIs cannot reach: an EnergyHub with an ESO 15 kW
runs EnergyHub OS 7 or later, which has neither the MQTT ExtAPI nor Modbus.
The driver talks to the same cloud API as the Ferroamp user app
(PROTOCOL.md) and publishes the telemetry EMS Steward reads, under the same
entity names as ha-ferroamp-control and the Ferroamp MQTT integration
(``sensor.{prefix}_soc``, ``_battery_power``, ``_grid_power`` and so on).

It also takes the EMS inverter contract's setpoint (``number.{prefix}_battery_power_setpoint``)
and writes it as configuration schedules (control.py). Control is off until the owner
switches ``switch.{prefix}_control_enabled`` on.

A page in the sidebar, Ferroamp (page.py), shows all of it with an explanation for
every value and option. Each system's options say whether it is on the page, and
the options flow can build the page anew.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.loader import async_get_integration

from . import page
from .api import FerroampCloud
from .const import CONF_REFRESH_TOKEN, DOMAIN
from .coordinator import FerroampCloudCoordinator

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.SELECT,
]

type FerroampCloudConfigEntry = ConfigEntry[FerroampCloudCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: FerroampCloudConfigEntry) -> bool:
    coordinator: FerroampCloudCoordinator | None = None

    def _rotated(token: str) -> None:
        if coordinator is not None:
            coordinator.store_refresh_token(token)

    client = FerroampCloud(async_get_clientsession(hass), entry.data[CONF_REFRESH_TOKEN], _rotated)
    coordinator = FerroampCloudCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Reload on a changed option only: the update listener also fires when
    # a rotated refresh token is written to entry.data, and that must not
    # restart the integration.
    options = dict(entry.options)

    async def _options_changed(hass: HomeAssistant, entry: FerroampCloudConfigEntry) -> None:
        if dict(entry.options) != options:
            await hass.config_entries.async_reload(entry.entry_id)

    entry.async_on_unload(entry.add_update_listener(_options_changed))

    integration = await async_get_integration(hass, DOMAIN)
    await page.async_sync(hass, str(integration.version), starting=entry)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FerroampCloudConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        integration = await async_get_integration(hass, DOMAIN)
        await page.async_sync(hass, str(integration.version), stopping=entry)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: FerroampCloudConfigEntry) -> None:
    """A removed system takes its measurement mode issue with it."""
    ir.async_delete_issue(hass, DOMAIN, f"measurement_mode_{entry.entry_id}")
