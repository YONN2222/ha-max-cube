import asyncio

from tests.test_protocol import (
    DEVICES,
    H_LINE,
    REAL_L,
    ROOMS,
    config_line,
    meta_line,
)

CANNED_LINES = [
    H_LINE,
    meta_line(ROOMS, DEVICES),
    config_line("097F2C", 0, 0, 0, 0, 0, 0),
    config_line("1A7E42", 1, 1, 21.0, 17.0, 30.0, 5.0),
    config_line("1A7EA8", 3, 1, 21.0, 17.0, 30.0, 5.0),
    config_line("1A9999", 4, 2, 0, 0, 0, 0),
    config_line("1AAAAA", 5, 0, 0, 0, 0, 0),
    REAL_L,
]


class FakeCube:
    """Tiny TCP server that behaves like a Cube with a single connection slot."""

    def __init__(self, lines=None, reply="S:00,0,31", delay=0.0):
        self.lines = CANNED_LINES if lines is None else lines
        self.reply = reply
        self.delay = delay
        self.busy = False
        self.silent = False
        self.connections = 0
        self.active = 0
        self.max_active = 0
        self.received: list[str] = []
        self.port = 0
        self._server = None
        self._writers: list[asyncio.StreamWriter] = []

    async def start(self):
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self):
        self.hang_up()
        self._server.close()
        await self._server.wait_closed()

    def hang_up(self):
        """End all connections, like a Cube that restarts."""
        for writer in self._writers:
            writer.close()
        self._writers.clear()

    async def _handle(self, reader, writer):
        self.connections += 1
        if self.busy:
            writer.close()
            return

        self._writers.append(writer)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(self.delay)
            for line in self.lines:
                writer.write(line.encode() + b"\r\n")
            await writer.drain()
            while data := await reader.readline():
                command = data.decode().strip()
                self.received.append(command)
                if command == "q:":
                    break
                if answer := self._answer(command):
                    writer.write(answer.encode() + b"\r\n")
                    await writer.drain()
        except ConnectionError:
            pass
        finally:
            self.active -= 1
            writer.close()

    def _answer(self, command):
        if self.silent:
            return None
        if command.startswith("s:"):
            return self.reply
        if command.startswith("m:"):
            return "A:"
        if command == "l:":
            return next(line for line in self.lines if line.startswith("L:"))
        if command.startswith("c:"):
            return next(line for line in self.lines if line.lower().startswith(command))
        return None
