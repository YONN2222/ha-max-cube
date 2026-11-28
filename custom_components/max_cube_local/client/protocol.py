import base64
import logging

from .models import CubeInfo, Device, DeviceType, Mode, Room, SendResult, Snapshot

_LOGGER = logging.getLogger(__name__)

THERMOSTATS = (
    DeviceType.HEATING_THERMOSTAT,
    DeviceType.HEATING_THERMOSTAT_PLUS,
    DeviceType.WALL_THERMOSTAT,
)

# Fixed prefix of every set temperature command.
SET_TEMPERATURE_HEADER = bytes([0x00, 0x04, 0x40, 0x00, 0x00, 0x00])


def parse_lines(lines: list[str]) -> Snapshot:
    cube = None
    rooms: dict[int, Room] = {}
    devices: dict[str, Device] = {}
    meta_parts = []
    config_lines = []
    live_lines = []

    for line in lines:
        kind, _, body = line.partition(":")
        if kind == "H":
            cube = _parse_hello(body)
        elif kind == "M":
            meta_parts.append(body.split(",", 2))
        elif kind == "C":
            config_lines.append(body)
        elif kind == "L":
            live_lines.append(body)

    if cube is None:
        raise ValueError("Cube did not send an H line")

    if meta_parts:
        # With many devices the Cube splits the M message into numbered chunks.
        meta_parts.sort(key=lambda part: int(part[0], 16))
        rooms, devices = _parse_meta("".join(part[2] for part in meta_parts))

    for body in config_lines:
        _apply_config(devices, body)
    for body in live_lines:
        _apply_live(devices, body)

    return Snapshot(cube=cube, rooms=rooms, devices=devices)


def build_set_temperature(rf_address: str, room_id: int, temp: float, mode: Mode) -> str:
    payload = SET_TEMPERATURE_HEADER + bytes.fromhex(rf_address)
    payload += bytes([room_id, (mode << 6) | int(temp * 2)])
    return "s:" + base64.b64encode(payload).decode()


def parse_send_response(line: str) -> SendResult:
    duty, result, slots = line.removeprefix("S:").split(",")
    return SendResult(
        duty_cycle=int(duty, 16),
        accepted=result == "0",
        free_slots=int(slots, 16),
    )


def _parse_hello(body: str) -> CubeInfo:
    fields = body.split(",")
    firmware = ".".join(str(int(digit)) for digit in fields[2][1:])
    return CubeInfo(
        serial=fields[0],
        rf_address=fields[1].upper(),
        firmware=firmware,
        duty_cycle=int(fields[5], 16),
        free_slots=int(fields[6], 16),
    )


def _parse_meta(payload: str) -> tuple[dict[int, Room], dict[str, Device]]:
    data = base64.b64decode(payload)
    pos = 3
    rooms: dict[int, Room] = {}
    for _ in range(data[2]):
        room_id, name_len = data[pos], data[pos + 1]
        name = data[pos + 2 : pos + 2 + name_len].decode()
        rooms[room_id] = Room(room_id, name)
        pos += 2 + name_len + 3

    devices: dict[str, Device] = {}
    count = data[pos]
    pos += 1
    for _ in range(count):
        raw_type = data[pos]
        rf_address = data[pos + 1 : pos + 4].hex().upper()
        serial = data[pos + 4 : pos + 14].decode()
        name_len = data[pos + 14]
        name = data[pos + 15 : pos + 15 + name_len].decode()
        room_id = data[pos + 15 + name_len]
        pos += 16 + name_len

        try:
            device_type = DeviceType(raw_type)
        except ValueError:
            _LOGGER.debug("Skipping %s, unknown device type %s", rf_address, raw_type)
            continue

        devices[rf_address] = Device(rf_address, serial, name, device_type, room_id)
        if room_id in rooms:
            rooms[room_id].rf_addresses.append(rf_address)
    return rooms, devices


def _apply_config(devices: dict[str, Device], body: str) -> None:
    rf_address, _, payload = body.partition(",")
    device = devices.get(rf_address.upper())
    if device is None or device.type not in THERMOSTATS:
        return
    data = base64.b64decode(payload)
    device.comfort_temp = data[18] / 2
    device.eco_temp = data[19] / 2
    device.max_temp = data[20] / 2
    device.min_temp = data[21] / 2
    # The plug adapter reports itself as a radiator thermostat with this firmware byte.
    device.is_plug_adapter = device.type is not DeviceType.WALL_THERMOSTAT and data[7] == 170


def _apply_live(devices: dict[str, Device], body: str) -> None:
    data = base64.b64decode(body)
    pos = 0
    while pos < len(data):
        length = data[pos]
        entry = data[pos + 1 : pos + 1 + length]
        pos += 1 + length

        device = devices.get(entry[:3].hex().upper())
        if device is None:
            _LOGGER.debug("Live data for unknown device %s", entry[:3].hex())
            continue

        flags = entry[5]
        device.link_error = bool(flags & 0x40)
        device.battery_low = bool(flags & 0x80)

        if device.type is DeviceType.SHUTTER_CONTACT:
            device.window_open = bool(flags & 0x02)
        elif device.type is DeviceType.PUSH_BUTTON:
            device.mode = Mode(flags & 0x03)
        else:
            _apply_thermostat_live(device, entry)


def _apply_thermostat_live(device: Device, entry: bytes) -> None:
    device.mode = Mode(entry[5] & 0x03)
    device.target_temp = (entry[7] & 0x7F) / 2

    if device.type is not DeviceType.WALL_THERMOSTAT:
        device.valve_position = entry[6]

    if len(entry) >= 12:
        raw = ((entry[7] & 0x80) << 1) | entry[11]
    elif device.mode is not Mode.VACATION:
        raw = ((entry[8] & 0x01) << 8) | entry[9]
    else:
        raw = 0
    device.current_temp = raw / 10 if raw else None
