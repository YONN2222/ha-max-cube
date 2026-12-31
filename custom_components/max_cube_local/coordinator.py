import asyncio
import logging
import time
from datetime import datetime, timedelta
from functools import partial

from homeassistant.components import persistent_notification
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
from .client.protocol import live_addresses, parse_lines
from .const import (
    CONF_LIVE_MODE,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    LIVE_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .recorder import Recorder

_LOGGER = logging.getLogger(__name__)

# Seconds to wait before each extra poll after a command to auto or boost mode.
FOLLOW_UP_DELAYS = (30,)
# How many polls in a row may fail before our values count as old. While the MAX! app is
# connected the Cube does not refuse us, it just stays silent, like a broken one.
TOLERATED_FAILURES = 2
# How long we wait for the Cube to report a setpoint we just sent.
PENDING_SECONDS = 60
# A Cube that does not answer is often restarting. Ask less and less often, up to this.
MAX_RETRY_INTERVAL = timedelta(minutes=15)
# How long the MAX! app gets the Cube for itself.
RELEASE_SECONDS = 600
# The radio budget counts per hour, an older value says nothing anymore.
BUDGET_SECONDS = 3600

type MaxCubeConfigEntry = ConfigEntry[MaxCubeCoordinator]


class MaxCubeCoordinator(DataUpdateCoordinator[Snapshot]):
    def __init__(self, hass: HomeAssistant, entry: MaxCubeConfigEntry, client: MaxCubeClient):
        # Entries from older versions can have a shorter interval than allowed today.
        seconds = max(
            entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL), MIN_SCAN_INTERVAL
        )
        if entry.options.get(CONF_LIVE_MODE):
            seconds = LIVE_SCAN_INTERVAL
        super().__init__(
            hass,
            _LOGGER,
            name=f"MAX! Cube {entry.unique_id}",
            config_entry=entry,
            update_interval=timedelta(seconds=seconds),
        )
        self.client = client
        self._interval = timedelta(seconds=seconds)
        self._failures = 0
        self._released_until = 0.0
        self.recorder = Recorder(
            hass.config.path("max_cube_log.jsonl"), hass.config.path("max_cube_state.json")
        )
        client.on_commands = self._record_commands
        self._pending: dict[str, tuple[float | None, float | None, float]] = {}
        self._follow_up: asyncio.Task | None = None

    async def _async_update_data(self) -> Snapshot:
        if self._released():
            return self.data
        try:
            snapshot = await self.client.fetch()
            if not snapshot.devices and live_addresses(self.client.last_lines):
                snapshot = await self._restore_list(snapshot)
        except (CubeBusyError, CubeUnreachableError) as err:
            await self._poll_failed(str(err))
            if self.data and self._failures <= TOLERATED_FAILURES:
                return self.data
            raise UpdateFailed(str(err)) from err
        except (ValueError, IndexError) as err:
            await self._poll_failed(f"parse: {err}")
            raise UpdateFailed(f"Cube sent data that cannot be read: {err}") from err
        self._failures = 0
        self.update_interval = self._interval
        await self._record_poll(None)
        if time.monotonic() - self.client.budget_at > BUDGET_SECONDS:
            snapshot.cube.duty_cycle = snapshot.cube.free_slots = None
        self._apply_pending_targets(snapshot)
        return snapshot

    async def _poll_failed(self, error: str) -> None:
        self.update_interval = min(self._interval * 2**self._failures, MAX_RETRY_INTERVAL)
        self._failures = min(self._failures + 1, 10)
        await self._record_poll(error)

    async def _restore_list(self, snapshot: Snapshot) -> Snapshot:
        """Devices are still paired, but the Cube forgot their names and rooms."""
        saved = await self.hass.async_add_executor_job(self.recorder.saved_list)
        if not saved:
            return snapshot
        _LOGGER.warning("The Cube lost its device list, writing the saved one back")
        await self.client.write_list(saved)
        await self.record("list_restored")
        return parse_lines(self.client.last_lines)

    async def _record_poll(self, error: str | None) -> None:
        try:
            lost = await self.hass.async_add_executor_job(self._write_records, error)
        except OSError as err:
            _LOGGER.warning("Could not write the Cube log: %s", err)
            return
        if lost:
            persistent_notification.async_create(
                self.hass,
                "The MAX! Cube lost all its devices, they have to be paired again. "
                "Their last settings are in /config/max_cube_state.json.before_loss",
                title="MAX! Cube is empty",
                notification_id="max_cube_lost",
            )

    def _write_records(self, error: str | None) -> bool:
        lines = [] if error else list(self.client.last_lines)
        if lines:
            self.recorder.save_state(lines)
        return self.recorder.poll(lines, error)

    async def record(self, event: str, **data) -> None:
        try:
            await self.hass.async_add_executor_job(partial(self.recorder.write, event, **data))
        except OSError as err:
            _LOGGER.warning("Could not write the Cube log: %s", err)

    async def _record_commands(self, commands: list[str], replies: list[str]) -> None:
        await self.record("command", sent=commands, replies=replies)

    def _released(self) -> bool:
        return time.monotonic() < self._released_until

    async def async_release(self) -> None:
        """Hang up, so the MAX! app can connect. The next poll after the pause reconnects."""
        await self.client.close()
        self._released_until = time.monotonic() + RELEASE_SECONDS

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
        await self._send(self.client.set_temperature, rf_address, room_id, temp, mode, until)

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
            self.client.set_temperatures,
            rf_address,
            values["comfort"],
            values["eco"],
            values["top"],
            values["bottom"],
            device.offset_raw,
            device.window_open_temp_raw,
            device.window_open_duration_raw,
        )
        self.client.read_config_soon(rf_address)
        device.comfort_temp = values["comfort"]
        device.eco_temp = values["eco"]
        device.max_temp = values["top"]
        device.min_temp = values["bottom"]
        self.async_set_updated_data(self.data)

    async def async_set_day_programs(
        self, rf_address: str, programs: dict[str, list[tuple[int, float]]]
    ) -> None:
        device = self.data.devices[rf_address]
        await self._send(self.client.set_day_programs, rf_address, device.room_id or 0, programs)
        self.client.read_config_soon(rf_address)
        if device.week_program is not None:
            device.week_program.update(programs)
        self.async_set_updated_data(self.data)

    async def _send(self, command, *args) -> None:
        if self._released():
            raise HomeAssistantError("The Cube is free for the MAX! app at the moment")
        try:
            await command(*args)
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
