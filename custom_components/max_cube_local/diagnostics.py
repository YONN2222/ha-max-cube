from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .coordinator import MaxCubeConfigEntry

REDACT = {CONF_HOST, "serial", "name", "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MaxCubeConfigEntry
) -> dict[str, Any]:
    snapshot = entry.runtime_data.data
    devices = {}
    for rf_address, device in snapshot.devices.items():
        info = asdict(device)
        info["type"] = device.type.name
        info["mode"] = device.mode.name if device.mode else None
        devices[rf_address] = info

    data = {
        "entry": {"data": dict(entry.data), "options": dict(entry.options)},
        "cube": asdict(snapshot.cube),
        "rooms": {str(room_id): asdict(room) for room_id, room in snapshot.rooms.items()},
        "devices": devices,
    }
    return async_redact_data(data, REDACT)
