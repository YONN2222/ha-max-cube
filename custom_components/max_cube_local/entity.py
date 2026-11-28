from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client.models import Device, DeviceType
from .const import DOMAIN
from .coordinator import MaxCubeCoordinator

MODELS = {
    DeviceType.HEATING_THERMOSTAT: "Radiator Thermostat",
    DeviceType.HEATING_THERMOSTAT_PLUS: "Radiator Thermostat+",
    DeviceType.WALL_THERMOSTAT: "Wall Thermostat",
    DeviceType.SHUTTER_CONTACT: "Window Contact",
    DeviceType.PUSH_BUTTON: "Eco Button",
}


class MaxCubeEntity(CoordinatorEntity[MaxCubeCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: MaxCubeCoordinator, rf_address: str, key: str) -> None:
        super().__init__(coordinator)
        self.rf_address = rf_address
        self._attr_unique_id = f"{rf_address}_{key}"

        device = coordinator.data.devices[rf_address]
        room = coordinator.data.rooms.get(device.room_id)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, rf_address)},
            name=device.name,
            manufacturer="eQ-3",
            model=MODELS.get(device.type),
            serial_number=device.serial,
            via_device=(DOMAIN, coordinator.data.cube.serial),
            suggested_area=room.name if room else None,
        )

    @property
    def device(self) -> Device | None:
        return self.coordinator.data.devices.get(self.rf_address)

    @property
    def available(self) -> bool:
        return super().available and self.device is not None


class MaxCubeHubEntity(CoordinatorEntity[MaxCubeCoordinator]):
    """Entities that belong to the Cube itself."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: MaxCubeCoordinator, key: str) -> None:
        super().__init__(coordinator)
        serial = coordinator.data.cube.serial
        self._attr_unique_id = f"{serial}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, serial)})
