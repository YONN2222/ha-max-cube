import asyncio
import logging

from .models import Mode, SendResult, Snapshot
from .protocol import build_set_temperature, parse_lines, parse_send_response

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
        lines, _ = await self._talk(None)
        return parse_lines(lines)

    async def set_temperature(
        self, rf_address: str, room_id: int, temp: float, mode: Mode
    ) -> SendResult:
        command = build_set_temperature(rf_address, room_id, temp, mode)
        _, reply = await self._talk(command)
        result = parse_send_response(reply)
        if not result.accepted:
            raise CommandRejectedError(
                f"Cube rejected the command (duty cycle {result.duty_cycle}%, "
                f"{result.free_slots} free slots)"
            )
        return result

    async def _talk(self, command: str | None) -> tuple[list[str], str]:
        async with self._lock:
            for attempt in range(self._retries + 1):
                try:
                    return await self._session(command)
                except CubeBusyError:
                    if attempt == self._retries:
                        raise
                    await asyncio.sleep(self._retry_delay * 2**attempt)
        raise AssertionError("unreachable")

    async def _session(self, command: str | None) -> tuple[list[str], str]:
        reader, writer = await self._connect()
        try:
            lines = await self._read_until(reader, "L:")
            reply = ""
            if command is not None:
                writer.write(command.encode() + b"\r\n")
                await writer.drain()
                reply = (await self._read_until(reader, "S:"))[-1]
            return lines, reply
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
