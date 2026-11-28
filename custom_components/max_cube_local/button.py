from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client.discovery import reboot_cube
from .coordinator import MaxCubeConfigEntry, MaxCubeCoordinator
from .entity import MaxCubeHubEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MaxCubeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([MaxCubeRestartButton(entry.runtime_data, entry.data[CONF_HOST])])


class MaxCubeRestartButton(MaxCubeHubEntity, ButtonEntity):
    _attr_device_class = ButtonDeviceClass.RESTART
    _attr_translation_key = "restart"

    def __init__(self, coordinator: MaxCubeCoordinator, host: str) -> None:
        super().__init__(coordinator, "restart")
        self._host = host

    async def async_press(self) -> None:
        await reboot_cube(self._host, self.coordinator.data.cube.serial)
