from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .client.models import CubeInfo, Device, DeviceType
from .coordinator import MaxCubeConfigEntry, MaxCubeCoordinator
from .entity import MaxCubeEntity, MaxCubeHubEntity


@dataclass(frozen=True, kw_only=True)
class DeviceSensorDescription(SensorEntityDescription):
    value: Callable[[Device], StateType]
    types: tuple[DeviceType, ...]


@dataclass(frozen=True, kw_only=True)
class CubeSensorDescription(SensorEntityDescription):
    value: Callable[[CubeInfo], StateType]


DEVICE_SENSORS = (
    DeviceSensorDescription(
        key="valve_position",
        translation_key="valve_position",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda device: device.valve_position,
        types=(DeviceType.HEATING_THERMOSTAT, DeviceType.HEATING_THERMOSTAT_PLUS),
    ),
    DeviceSensorDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda device: device.current_temp,
        types=(DeviceType.WALL_THERMOSTAT,),
    ),
)

CUBE_SENSORS = (
    CubeSensorDescription(
        key="firmware",
        translation_key="firmware",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda cube: cube.firmware,
    ),
    CubeSensorDescription(
        key="duty_cycle",
        translation_key="duty_cycle",
        entity_category=EntityCategory.DIAGNOSTIC,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda cube: cube.duty_cycle,
    ),
    CubeSensorDescription(
        key="free_slots",
        translation_key="free_slots",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda cube: cube.free_slots,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MaxCubeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [MaxCubeHubSensor(coordinator, d) for d in CUBE_SENSORS]
    for rf_address, device in coordinator.data.devices.items():
        entities.extend(
            MaxCubeSensor(coordinator, rf_address, description)
            for description in DEVICE_SENSORS
            if device.type in description.types
        )
    async_add_entities(entities)


class MaxCubeSensor(MaxCubeEntity, SensorEntity):
    entity_description: DeviceSensorDescription

    def __init__(
        self,
        coordinator: MaxCubeCoordinator,
        rf_address: str,
        description: DeviceSensorDescription,
    ) -> None:
        super().__init__(coordinator, rf_address, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        return self.entity_description.value(self.device)


class MaxCubeHubSensor(MaxCubeHubEntity, SensorEntity):
    entity_description: CubeSensorDescription

    def __init__(self, coordinator: MaxCubeCoordinator, description: CubeSensorDescription):
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        return self.entity_description.value(self.coordinator.data.cube)
