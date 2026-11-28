import asyncio

from custom_components.max_cube_local.client.discovery import (
    DiscoveredCube,
    discover,
    parse_discovery_reply,
    reboot_cube,
)

REPLY = b"eQ3MaxAp" + b"KEQ0523864" + b"\x3d" + bytes.fromhex("097f2c") + b"\x01\x13"


def test_parse_reply_gives_serial_and_rf_address():
    cube = parse_discovery_reply(REPLY, "192.168.1.50")
    assert cube == DiscoveredCube("192.168.1.50", "KEQ0523864", "097F2C")


def test_parse_reply_ignores_garbage():
    assert parse_discovery_reply(b"hello", "192.168.1.50") is None
    assert parse_discovery_reply(b"", "192.168.1.50") is None


class Responder(asyncio.DatagramProtocol):
    def __init__(self):
        self.requests = []

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        self.requests.append(data)
        self.transport.sendto(REPLY, addr)


async def test_discover_finds_responding_cube(socket_enabled):
    loop = asyncio.get_running_loop()
    transport, responder = await loop.create_datagram_endpoint(
        Responder, local_addr=("127.0.0.1", 0)
    )
    port = transport.get_extra_info("sockname")[1]
    try:
        found = await discover(timeout=0.3, address="127.0.0.1", port=port)
    finally:
        transport.close()

    assert found == [DiscoveredCube("127.0.0.1", "KEQ0523864", "097F2C")]
    assert responder.requests[0].startswith(b"eQ3Max")


class FixedPortResponder(Responder):
    """Answers to the well known discovery port instead of the sender's port."""

    def datagram_received(self, data, addr):
        self.requests.append(data)
        self.transport.sendto(REPLY, (addr[0], 23272))


async def test_discover_receives_replies_sent_to_the_discovery_port(socket_enabled):
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        FixedPortResponder, local_addr=("127.0.0.1", 0)
    )
    port = transport.get_extra_info("sockname")[1]
    try:
        found = await discover(timeout=0.3, address="127.0.0.1", port=port)
    finally:
        transport.close()

    assert found == [DiscoveredCube("127.0.0.1", "KEQ0523864", "097F2C")]


async def test_reboot_sends_the_reboot_datagram_to_the_cube(socket_enabled):
    loop = asyncio.get_running_loop()
    transport, responder = await loop.create_datagram_endpoint(
        Responder, local_addr=("127.0.0.1", 0)
    )
    port = transport.get_extra_info("sockname")[1]
    try:
        await reboot_cube("127.0.0.1", "KEQ0523864", port=port)
        await asyncio.sleep(0.1)
    finally:
        transport.close()

    assert responder.requests == [b"eQ3Max*\x00KEQ0523864R"]
