import asyncio
import socket
from dataclasses import dataclass

DISCOVERY_PORT = 23272
DISCOVERY_REQUEST = b"eQ3Max*\x00**********I"
REPLY_PREFIX = b"eQ3MaxAp"
REBOOT_PREFIX = b"eQ3Max*\x00"


@dataclass(frozen=True)
class DiscoveredCube:
    host: str
    serial: str
    rf_address: str


def parse_discovery_reply(data: bytes, host: str) -> DiscoveredCube | None:
    if not data.startswith(REPLY_PREFIX) or len(data) < 22:
        return None
    try:
        serial = data[8:18].decode("ascii")
    except UnicodeDecodeError:
        return None
    return DiscoveredCube(host, serial, data[19:22].hex().upper())


class _Collector(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.found: dict[str, DiscoveredCube] = {}

    def datagram_received(self, data: bytes, addr: tuple) -> None:
        cube = parse_discovery_reply(data, addr[0])
        if cube is not None:
            self.found[cube.host] = cube


async def discover(
    timeout: float = 3.0,
    address: str = "255.255.255.255",
    port: int = DISCOVERY_PORT,
) -> list[DiscoveredCube]:
    loop = asyncio.get_running_loop()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setblocking(False)
    try:
        # Some firmware answers to the well known port, not to the sender's.
        sock.bind(("", DISCOVERY_PORT))
    except OSError:
        sock.bind(("", 0))

    transport, collector = await loop.create_datagram_endpoint(_Collector, sock=sock)
    try:
        transport.sendto(DISCOVERY_REQUEST, (address, port))
        await asyncio.sleep(timeout)
    finally:
        transport.close()
    return list(collector.found.values())


async def reboot_cube(host: str, serial: str, port: int = DISCOVERY_PORT) -> None:
    """Restart the Cube. It answers nothing and is back after about a minute."""
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        asyncio.DatagramProtocol, remote_addr=(host, port)
    )
    try:
        transport.sendto(REBOOT_PREFIX + serial.encode("ascii") + b"R")
    finally:
        transport.close()
