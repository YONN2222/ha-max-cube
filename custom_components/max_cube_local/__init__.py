from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .client.client import MaxCubeClient
from .const import CONF_LIVE_MODE, DOMAIN, PLATFORMS
from .coordinator import MaxCubeConfigEntry, MaxCubeCoordinator


async def async_setup_entry(hass: HomeAssistant, entry: MaxCubeConfigEntry) -> bool:
    client = MaxCubeClient(
        entry.data[CONF_HOST], keep_open=entry.options.get(CONF_LIVE_MODE, False)
    )
    # Also runs when the setup fails, an open connection would lock everybody out.
    entry.async_on_unload(client.close)
    coordinator = MaxCubeCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    cube = coordinator.data.cube
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, cube.serial)},
        name=f"MAX! Cube {cube.serial}",
        manufacturer="eQ-3",
        model="MAX! Cube LAN Gateway",
        sw_version=cube.firmware,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MaxCubeConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
