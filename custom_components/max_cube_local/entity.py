from typing import Any

from homeassistant.helpers import device_registry as dr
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


def _device_name(device: Device, room: str | None) -> str:
    """Start with the room, so "Thermostat 1" in every room can be told apart."""
    if not room or room.lower() in device.name.lower():
        return device.name
    return f"{room} {device.name}"


def _via_cube(coordinator: MaxCubeCoordinator) -> dict[str, Any]:
    """Link a device to the Cube, using the key the running Home Assistant knows."""
    serial = coordinator.data.cube.serial
    if "via_device_id" not in DeviceInfo.__annotations__:
        return {"via_device": (DOMAIN, serial)}
    registry = dr.async_get(coordinator.hass)
    if hasattr(registry, "async_get_device_by_identifier"):
        cube = registry.async_get_device_by_identifier(
            (DOMAIN, serial), coordinator.config_entry.entry_id
        )
    else:
        cube = registry.async_get_device(identifiers={(DOMAIN, serial)})
    return {"via_device_id": cube.id} if cube else {}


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
            name=_device_name(device, room.name if room else None),
            manufacturer="eQ-3",
            model=MODELS.get(device.type),
            serial_number=device.serial,
            suggested_area=room.name if room else None,
            **_via_cube(coordinator),
        )

    @property
    def device(self) -> Device | None:
        return self.coordinator.data.devices.get(self.rf_address)

    @property
    def available(self) -> bool:
        return super().available and self.device is not None and self.device.paired


class MaxCubeHubEntity(CoordinatorEntity[MaxCubeCoordinator]):
    """Entities that belong to the Cube itself."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: MaxCubeCoordinator, key: str) -> None:
        super().__init__(coordinator)
        serial = coordinator.data.cube.serial
        self._attr_unique_id = f"{serial}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, serial)})
