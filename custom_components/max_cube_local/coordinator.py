import asyncio
import logging
import time
from datetime import datetime, timedelta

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

# Seconds to wait before each extra poll after a command to auto or boost mode.
FOLLOW_UP_DELAYS = (3, 5, 7, 15, 30)
# How long we wait for the Cube to report a setpoint we just sent.
PENDING_SECONDS = 60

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
        self._pending: dict[str, tuple[float | None, float | None, float]] = {}
        self._follow_up: asyncio.Task | None = None

    async def _async_update_data(self) -> Snapshot:
        try:
            snapshot = await self.client.fetch()
        except (CubeBusyError, CubeUnreachableError) as err:
            raise UpdateFailed(str(err)) from err
        self._apply_pending_targets(snapshot)
        return snapshot

    def _apply_pending_targets(self, snapshot: Snapshot) -> None:
        """Keep showing what we sent until the Cube reports it, instead of the old setpoint.

        The Cube learns about a change from the thermostat over radio, which can take a
        while. Until then it keeps reporting the setpoint from before.
        """
        for rf_address, (expected, old_target, deadline) in list(self._pending.items()):
            device = snapshot.devices.get(rf_address)
            reported = device.target_temp if device else None
            confirmed = reported == expected if expected is not None else reported != old_target
            if device is None or confirmed or time.monotonic() > deadline:
                del self._pending[rf_address]
            else:
                device.target_temp = expected

    async def async_set_temperature(
        self,
        rf_address: str,
        room_id: int,
        temp: float,
        mode: Mode,
        until: datetime | None = None,
    ) -> None:
        try:
            if until is None:
                await self.client.set_temperature(rf_address, room_id, temp, mode)
            else:
                await self.client.set_temperature(rf_address, room_id, temp, mode, until)
        except CommandRejectedError as err:
            raise HomeAssistantError(f"The Cube did not accept the command: {err}") from err
        except (CubeBusyError, CubeUnreachableError) as err:
            raise HomeAssistantError(f"Could not reach the Cube: {err}") from err

        # The Cube needs a moment to pass the change on to the thermostat, so an
        # immediate poll would still show the old value. Show the new one right away,
        # the next regular poll confirms it.
        device = self.data.devices.get(rf_address)
        if device is not None:
            # A temperature of 0 with auto or boost means: go back to the weekly program.
            expected = temp if mode in (Mode.MANUAL, Mode.VACATION) or temp else None
            self._pending[rf_address] = (
                expected,
                device.target_temp,
                time.monotonic() + PENDING_SECONDS,
            )
            device.mode = mode
            device.target_temp = expected
            self.async_set_updated_data(self.data)
        self._start_follow_up()

    async def async_set_temperatures(self, rf_address: str, **changes: float) -> None:
        """Change comfort, eco, top or bottom temperature, the rest stays as it is."""
        device = self.data.devices[rf_address]
        values = {
            "comfort": device.comfort_temp,
            "eco": device.eco_temp,
            "top": device.max_temp,
            "bottom": device.min_temp,
        }
        values.update(changes)
        await self._send(
            self.client.set_temperatures(
                rf_address,
                values["comfort"],
                values["eco"],
                values["top"],
                values["bottom"],
                device.offset_raw,
                device.window_open_temp_raw,
                device.window_open_duration_raw,
            )
        )
        device.comfort_temp = values["comfort"]
        device.eco_temp = values["eco"]
        device.max_temp = values["top"]
        device.min_temp = values["bottom"]
        self.async_set_updated_data(self.data)

    async def async_set_day_programs(
        self, rf_address: str, programs: dict[str, list[tuple[int, float]]]
    ) -> None:
        device = self.data.devices[rf_address]
        await self._send(self.client.set_day_programs(rf_address, device.room_id or 0, programs))
        if device.week_program is not None:
            device.week_program.update(programs)
        self.async_set_updated_data(self.data)

    async def _send(self, call) -> None:
        try:
            await call
        except CommandRejectedError as err:
            raise HomeAssistantError(f"The Cube did not accept the command: {err}") from err
        except (CubeBusyError, CubeUnreachableError) as err:
            raise HomeAssistantError(f"Could not reach the Cube: {err}") from err

    def _start_follow_up(self) -> None:
        if self._follow_up is not None:
            self._follow_up.cancel()
        self._follow_up = self.config_entry.async_create_background_task(
            self.hass, self._poll_a_few_times(), f"{self.name} follow up"
        )

    async def _poll_a_few_times(self) -> None:
        for delay in FOLLOW_UP_DELAYS:
            await asyncio.sleep(delay)
            await self.async_refresh()
