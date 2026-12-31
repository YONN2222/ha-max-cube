import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime

from .models import Mode, SendResult, Snapshot
from .protocol import (
    build_day_program,
    build_set_temperature,
    build_set_temperatures,
    live_addresses,
    parse_lines,
    parse_send_response,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_PORT = 62910


class MaxCubeError(Exception):
    """Base class for everything the client raises."""


class CubeBusyError(MaxCubeError):
    """The Cube is serving another client (usually the MAX! app)."""


class CubeUnreachableError(MaxCubeError):
    """No answer from the Cube."""


class CubeClosedError(CubeUnreachableError):
    """The Cube closed a connection that was open before."""


class CommandRejectedError(MaxCubeError):
    """The Cube did not accept a command, e.g. because its radio budget is used up."""


class MaxCubeClient:
    """Talks to the Cube, which only serves one TCP client at a time.

    Normally every call connects and hangs up again, so the MAX! app stays usable. On every
    new connection the Cube sends everything it knows, so call rarely.

    With keep_open there is one connection that stays, and a poll only asks for small parts:
    the live values, plus the settings of one device. That locks the MAX! app out.
    """

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        timeout: float = 5.0,
        retries: int = 2,
        retry_delay: float = 0.5,
        keep_open: bool = False,
    ) -> None:
        self.host = host
        self._keep_open = keep_open
        self.port = port
        self._timeout = timeout
        self._retries = retries
        self._retry_delay = retry_delay
        self._lock = asyncio.Lock()
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        # Devices whose settings are read next, one per poll.
        self._config_queue: list[str] = []
        # Everything the Cube told us, with the newest version of every line.
        self.last_lines: list[str] = []
        # When the Cube last reported its radio budget. It only does that on connecting
        # and after a command.
        self.budget_at = 0.0
        self.on_commands: Callable[[list[str], list[str]], Awaitable[None]] | None = None

    async def fetch(self) -> Snapshot:
        await self._run(self._poll)
        return parse_lines(self.last_lines)

    async def close(self) -> None:
        async with self._lock:
            self._hang_up()

    async def write_list(self, meta_lines: list[str]) -> None:
        """Write the room and device list back, given as the M lines the Cube once sent."""

        async def write() -> None:
            for line in meta_lines:
                index, _, data = line[2:].split(",", 2)
                await self._ask(f"m:{index},{data}", "A:")

        await self._run(write)
        others = [line for line in self.last_lines if not line.startswith("M:")]
        self.last_lines = [*others[:1], *meta_lines, *others[1:]]

    def read_config_soon(self, rf_address: str) -> None:
        """Read the settings of a device in the next polls, it takes a while to confirm them."""
        self._config_queue = [rf_address.lower()] * 3 + self._config_queue

    async def set_temperature(
        self,
        rf_address: str,
        room_id: int,
        temp: float,
        mode: Mode,
        until: datetime | None = None,
    ) -> SendResult:
        command = build_set_temperature(rf_address, room_id, temp, mode, until)
        return await self._send([command])

    async def set_temperatures(
        self,
        rf_address: str,
        comfort: float,
        eco: float,
        top: float,
        bottom: float,
        offset_raw: int,
        window_open_temp_raw: int,
        window_open_duration_raw: int,
    ) -> SendResult:
        command = build_set_temperatures(
            rf_address,
            comfort,
            eco,
            top,
            bottom,
            offset_raw,
            window_open_temp_raw,
            window_open_duration_raw,
        )
        return await self._send([command])

    async def set_day_programs(
        self,
        rf_address: str,
        room_id: int,
        programs: dict[str, list[tuple[int, float]]],
    ) -> SendResult:
        """Send the programs of several days over one connection."""
        commands = [
            command
            for day, periods in programs.items()
            for command in build_day_program(rf_address, room_id, day, periods)
        ]
        return await self._send(commands)

    async def _send(self, commands: list[str]) -> SendResult:
        replies: list[str] = []

        async def send() -> None:
            replies.clear()
            for command in commands:
                replies.append(await self._ask(command, "S:"))

        await self._run(send)
        if self.on_commands:
            await self.on_commands(commands, replies)
        result = SendResult(0, True, 0)
        for reply in replies:
            result = parse_send_response(reply)
            self._remember_budget(reply)
            if not result.accepted:
                raise CommandRejectedError(
                    f"Cube rejected the command (duty cycle {result.duty_cycle}%, "
                    f"{result.free_slots} free slots)"
                )
        return result

    async def _run(self, action: Callable[[], Awaitable[None]]) -> None:
        """Run an action on the open connection, connecting first if there is none."""
        # Connecting already tells us everything a poll would ask for.
        only_poll = action == self._poll
        async with self._lock:
            try:
                if self._writer is not None:
                    try:
                        await action()
                        return
                    except CubeClosedError:
                        _LOGGER.debug("Cube closed the connection, connecting again")
                        self._drop()
                await self._open()
                if not only_poll:
                    await action()
                if not self._keep_open:
                    self._hang_up()
            except BaseException:
                # A late answer would be mistaken for the answer to the next question.
                self._drop()
                raise

    async def _poll(self) -> None:
        live = await self._ask("l:", "L:")
        if live_addresses([live]) != live_addresses(self.last_lines):
            _LOGGER.debug("The Cube knows other devices than before, reading everything again")
            self._drop()
            await self._open()
            return
        self._replace("L:", live)
        if self._config_queue:
            address = self._config_queue.pop(0)
            self._replace(f"C:{address}", await self._ask(f"c:{address}", f"C:{address}"))
            if address not in self._config_queue:
                self._config_queue.append(address)

    async def _open(self) -> None:
        for attempt in range(self._retries + 1):
            try:
                await self._connect()
                self.last_lines = await self._read_greeting()
                break
            except CubeBusyError:
                self._drop()
                if attempt == self._retries:
                    raise
                await asyncio.sleep(self._retry_delay * 2**attempt)
        self.budget_at = time.monotonic()
        paired = live_addresses(self.last_lines)
        configs = [line[2:8].lower() for line in self.last_lines if line.startswith("C:")]
        self._config_queue = [address for address in configs if address in paired]

    async def _connect(self) -> None:
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), self._timeout
            )
        except ConnectionRefusedError as err:
            raise CubeBusyError("Cube refused the connection") from err
        except (TimeoutError, OSError) as err:
            raise CubeUnreachableError(f"Cannot reach the Cube: {err}") from err

    async def _read_greeting(self) -> list[str]:
        try:
            first = await self._read_until("H:")
        except CubeClosedError as err:
            raise CubeBusyError("Cube closed the connection right away") from err
        return first[-1:] + await self._read_until("L:")

    def _hang_up(self) -> None:
        if self._writer is not None:
            self._writer.write(b"q:\r\n")
        self._drop()

    def _drop(self) -> None:
        if self._writer is not None:
            self._writer.close()
        self._reader = self._writer = None

    async def _ask(self, command: str, prefix: str) -> str:
        try:
            self._writer.write(command.encode() + b"\r\n")
            await self._writer.drain()
        except OSError as err:
            raise CubeClosedError("Cube closed the connection") from err
        return (await self._read_until(prefix))[-1]

    async def _read_until(self, prefix: str) -> list[str]:
        lines: list[str] = []
        while True:
            try:
                raw = await asyncio.wait_for(self._reader.readline(), self._timeout)
            except TimeoutError as err:
                raise CubeUnreachableError("Cube stopped answering") from err
            except OSError as err:
                raise CubeClosedError("Cube closed the connection") from err
            if not raw:
                raise CubeClosedError("Cube closed the connection")
            line = raw.decode().strip()
            lines.append(line)
            if line.lower().startswith(prefix.lower()):
                return lines

    def _replace(self, prefix: str, new: str) -> None:
        self.last_lines = [
            new if line.lower().startswith(prefix.lower()) else line for line in self.last_lines
        ]

    def _remember_budget(self, reply: str) -> None:
        duty, _, slots = reply.removeprefix("S:").split(",")
        fields = self.last_lines[0].split(",")
        fields[5:7] = [duty, slots]
        self.last_lines[0] = ",".join(fields)
        self.budget_at = time.monotonic()
