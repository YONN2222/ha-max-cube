from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client.models import Mode
from .coordinator import MaxCubeConfigEntry, MaxCubeCoordinator
from .entity import MaxCubeEntity

OFF_TEMP = 4.5
ON_TEMP = 30.5
# A target above this counts as switched on (4.5 is off, 30.5 is on).
ON_THRESHOLD = 20.0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MaxCubeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        MaxCubePlugSwitch(coordinator, rf_address)
        for rf_address, device in coordinator.data.devices.items()
        if device.is_plug_adapter
    )


class MaxCubePlugSwitch(MaxCubeEntity, SwitchEntity):
    _attr_translation_key = "power"

    def __init__(self, coordinator: MaxCubeCoordinator, rf_address: str) -> None:
        super().__init__(coordinator, rf_address, "power")

    @property
    def is_on(self) -> bool | None:
        target = self.device.target_temp
        return None if target is None else target > ON_THRESHOLD

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._send(ON_TEMP)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send(OFF_TEMP)

    async def _send(self, temp: float) -> None:
        device = self.device
        mode = Mode.AUTO if device.mode is Mode.AUTO else Mode.MANUAL
        await self.coordinator.async_set_temperature(
            device.rf_address, device.room_id or 0, temp, mode
        )
