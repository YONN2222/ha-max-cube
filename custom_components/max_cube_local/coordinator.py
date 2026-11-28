import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client.client import (
    CommandRejectedError,
    CubeBusyError,
    CubeUnreachableError,
    MaxCubeClient,
)
from .client.models import Mode, Snapshot
from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type MaxCubeConfigEntry = ConfigEntry[MaxCubeCoordinator]


class MaxCubeCoordinator(DataUpdateCoordinator[Snapshot]):
    def __init__(self, hass: HomeAssistant, entry: MaxCubeConfigEntry, client: MaxCubeClient):
        seconds = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            name=f"MAX! Cube {entry.unique_id}",
            config_entry=entry,
            update_interval=timedelta(seconds=seconds),
        )
        self.client = client

    async def _async_update_data(self) -> Snapshot:
        try:
            return await self.client.fetch()
        except (CubeBusyError, CubeUnreachableError) as err:
            raise UpdateFailed(str(err)) from err

    async def async_set_temperature(
        self, rf_address: str, room_id: int, temp: float, mode: Mode
    ) -> None:
        try:
            await self.client.set_temperature(rf_address, room_id, temp, mode)
        except CommandRejectedError as err:
            raise HomeAssistantError(f"The Cube did not accept the command: {err}") from err
        except (CubeBusyError, CubeUnreachableError) as err:
            raise HomeAssistantError(f"Could not reach the Cube: {err}") from err

        # The Cube needs a moment to pass the change on to the thermostat, so an
        # immediate poll would still show the old value. Show the new one right away,
        # the next regular poll confirms it.
        device = self.data.devices.get(rf_address)
        if device is not None:
            device.mode = mode
            if mode in (Mode.MANUAL, Mode.VACATION):
                device.target_temp = temp
            self.async_set_updated_data(self.data)
