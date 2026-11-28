from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .client.models import Device, DeviceType, Mode
from .coordinator import MaxCubeConfigEntry, MaxCubeCoordinator
from .entity import MaxCubeEntity

ALL_TYPES = tuple(t for t in DeviceType if t is not DeviceType.CUBE)


@dataclass(frozen=True, kw_only=True)
class DeviceBinarySensorDescription(BinarySensorEntityDescription):
    value: Callable[[Device], bool | None]
    types: tuple[DeviceType, ...]


DESCRIPTIONS = (
    DeviceBinarySensorDescription(
        key="battery",
        device_class=BinarySensorDeviceClass.BATTERY,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda device: device.battery_low,
        types=ALL_TYPES,
    ),
    DeviceBinarySensorDescription(
        key="link_problem",
        translation_key="link_problem",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda device: device.link_error,
        types=ALL_TYPES,
    ),
    DeviceBinarySensorDescription(
        key="window",
        device_class=BinarySensorDeviceClass.WINDOW,
        value=lambda device: device.window_open,
        types=(DeviceType.SHUTTER_CONTACT,),
    ),
    DeviceBinarySensorDescription(
        key="eco_mode",
        translation_key="eco_mode",
        # Provisional: the Eco button reports its state as a mode, checked on real hardware later.
        value=lambda device: None if device.mode is None else device.mode is Mode.MANUAL,
        types=(DeviceType.PUSH_BUTTON,),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MaxCubeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        MaxCubeBinarySensor(coordinator, rf_address, description)
        for rf_address, device in coordinator.data.devices.items()
        for description in DESCRIPTIONS
        if device.type in description.types
    )


class MaxCubeBinarySensor(MaxCubeEntity, BinarySensorEntity):
    entity_description: DeviceBinarySensorDescription

    def __init__(
        self,
        coordinator: MaxCubeCoordinator,
        rf_address: str,
        description: DeviceBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, rf_address, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value(self.device)
