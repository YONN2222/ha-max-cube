from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client.discovery import reboot_cube
from .const import CONF_LIVE_MODE
from .coordinator import MaxCubeConfigEntry, MaxCubeCoordinator
from .entity import MaxCubeHubEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MaxCubeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[ButtonEntity] = [MaxCubeRestartButton(coordinator, entry.data[CONF_HOST])]
    if entry.options.get(CONF_LIVE_MODE):
        entities.append(MaxCubeReleaseButton(coordinator))
    async_add_entities(entities)


class MaxCubeRestartButton(MaxCubeHubEntity, ButtonEntity):
    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_translation_key = "restart"

    def __init__(self, coordinator: MaxCubeCoordinator, host: str) -> None:
        super().__init__(coordinator, "restart")
        self._host = host

    async def async_press(self) -> None:
        await self.coordinator.record("reboot")
        await self.coordinator.client.close()
        await reboot_cube(self._host, self.coordinator.data.cube.serial)


class MaxCubeReleaseButton(MaxCubeHubEntity, ButtonEntity):
    """Hangs up for a while, because the Cube only talks to one client at a time."""

    _attr_translation_key = "release"

    def __init__(self, coordinator: MaxCubeCoordinator) -> None:
        super().__init__(coordinator, "release")

    async def async_press(self) -> None:
        await self.coordinator.async_release()
