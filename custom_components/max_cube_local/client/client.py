import asyncio
import logging
from datetime import datetime

from .models import Mode, SendResult, Snapshot
from .protocol import (
    build_day_program,
    build_set_temperature,
    build_set_temperatures,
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


class CommandRejectedError(MaxCubeError):
    """The Cube did not accept a command, e.g. because its radio budget is used up."""


class MaxCubeClient:
    """Talks to the Cube with one short lived connection per call.

    The Cube only serves one TCP client at a time, so a connection is never kept
    open between calls. That is what keeps the official MAX! app usable.
    """

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        timeout: float = 5.0,
        retries: int = 2,
        retry_delay: float = 0.5,
    ) -> None:
        self.host = host
        self.port = port
        self._timeout = timeout
        self._retries = retries
        self._retry_delay = retry_delay
        self._lock = asyncio.Lock()

    async def fetch(self) -> Snapshot:
        lines, _ = await self._talk([])
        return parse_lines(lines)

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
        _, replies = await self._talk(commands)
        result = SendResult(0, True, 0)
        for reply in replies:
            result = parse_send_response(reply)
            if not result.accepted:
                raise CommandRejectedError(
                    f"Cube rejected the command (duty cycle {result.duty_cycle}%, "
                    f"{result.free_slots} free slots)"
                )
        return result

    async def _talk(self, commands: list[str]) -> tuple[list[str], list[str]]:
        async with self._lock:
            for attempt in range(self._retries + 1):
                try:
                    return await self._session(commands)
                except CubeBusyError:
                    if attempt == self._retries:
                        raise
                    await asyncio.sleep(self._retry_delay * 2**attempt)
        raise AssertionError("unreachable")

    async def _session(self, commands: list[str]) -> tuple[list[str], list[str]]:
        reader, writer = await self._connect()
        try:
            lines = await self._read_until(reader, "L:")
            replies = []
            for command in commands:
                writer.write(command.encode() + b"\r\n")
                await writer.drain()
                replies.append((await self._read_until(reader, "S:"))[-1])
            return lines, replies
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def _connect(self):
        try:
            return await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), self._timeout
            )
        except ConnectionRefusedError as err:
            raise CubeBusyError("Cube refused the connection") from err
        except (TimeoutError, OSError) as err:
            raise CubeUnreachableError(f"Cannot reach the Cube: {err}") from err

    async def _read_until(self, reader: asyncio.StreamReader, prefix: str) -> list[str]:
        lines: list[str] = []
        while True:
            try:
                raw = await asyncio.wait_for(reader.readline(), self._timeout)
            except TimeoutError as err:
                raise CubeUnreachableError("Cube stopped answering") from err
            if not raw:
                if not lines:
                    raise CubeBusyError("Cube closed the connection right away")
                raise CubeUnreachableError("Cube closed the connection early")
            line = raw.decode().strip()
            lines.append(line)
            if line.startswith(prefix):
                return lines
