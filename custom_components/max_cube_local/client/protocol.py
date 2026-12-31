import base64
import logging
from datetime import datetime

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
            part = body.split(",", 2)
            # A Cube that lost its list sends an empty M line.
            if len(part) == 3:
                meta_parts.append(part)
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


def live_addresses(lines: list[str]) -> set[str]:
    """RF addresses of all devices that are paired, taken from the L lines."""
    found = set()
    for line in lines:
        if line.startswith("L:"):
            data = base64.b64decode(line[2:])
            pos = 0
            while pos < len(data):
                found.add(data[pos + 1 : pos + 4].hex())
                pos += 1 + data[pos]
    return found


def encode_until(until: datetime) -> bytes:
    """Two bytes of date (month split over both, day, year since 2000) and a half hour count."""
    month_bits = f"{until.month:04b}"
    date = int(month_bits[:3] + f"{until.day:05b}" + month_bits[3] + f"{until.year - 2000:07b}", 2)
    return date.to_bytes(2, "big") + bytes([until.hour * 2 + until.minute // 30])


def decode_until(data: bytes) -> datetime | None:
    date = int.from_bytes(data[:2], "big")
    month = (((date >> 13) & 0x07) << 1) | ((date >> 7) & 0x01)
    day = (date >> 8) & 0x1F
    try:
        return datetime(2000 + (date & 0x7F), month, day, data[2] // 2, data[2] % 2 * 30)
    except ValueError:
        return None


# The Cube stores the week starting on Saturday.
CUBE_DAYS = ("saturday", "sunday", "monday", "tuesday", "wednesday", "thursday", "friday")
SET_PROGRAM_HEADER = bytes.fromhex("000410000000")
SET_TEMPERATURES_HEADER = bytes.fromhex("000011000000")
SLOTS_PER_DAY = 13
FIRST_HALF_SLOTS = 7
END_OF_DAY = 1440


def _parse_week_program(data: bytes, start: int) -> dict[str, list[tuple[int, float]]] | None:
    if len(data) < start + 7 * SLOTS_PER_DAY * 2:
        return None
    program: dict[str, list[tuple[int, float]]] = {}
    for day_index, day in enumerate(CUBE_DAYS):
        periods: list[tuple[int, float]] = []
        base = start + day_index * SLOTS_PER_DAY * 2
        for slot in range(SLOTS_PER_DAY):
            word = int.from_bytes(data[base + slot * 2 : base + slot * 2 + 2], "big")
            end = (word & 0x1FF) * 5
            if end == 0 and periods:
                break
            periods.append((end, (word >> 9) / 2))
            if end >= END_OF_DAY:
                break
        program[day] = periods
    return program


def build_day_program(
    rf_address: str, room_id: int, day: str, periods: list[tuple[int, float]]
) -> list[str]:
    """Two commands, because one carries at most seven of the thirteen slots of a day."""
    slots = list(periods) + [periods[-1]] * (SLOTS_PER_DAY - len(periods))
    day_code = CUBE_DAYS.index(day)
    commands = []
    for second_half in (False, True):
        chosen = slots[FIRST_HALF_SLOTS:] if second_half else slots[:FIRST_HALF_SLOTS]
        payload = SET_PROGRAM_HEADER + bytes.fromhex(rf_address)
        payload += bytes([room_id, day_code + (16 if second_half else 0)])
        for end, temp in chosen:
            payload += ((int(temp * 2) << 9) | (end // 5)).to_bytes(2, "big")
        commands.append("s:" + base64.b64encode(payload).decode())
    return commands


def build_set_temperatures(
    rf_address: str,
    comfort: float,
    eco: float,
    top: float,
    bottom: float,
    offset_raw: int,
    window_open_temp_raw: int,
    window_open_duration_raw: int,
) -> str:
    payload = SET_TEMPERATURES_HEADER + bytes.fromhex(rf_address) + bytes([0])
    payload += bytes([int(comfort * 2), int(eco * 2), int(top * 2), int(bottom * 2)]) + bytes(
        [offset_raw, window_open_temp_raw, window_open_duration_raw]
    )
    return "s:" + base64.b64encode(payload).decode()


def build_set_temperature(
    rf_address: str, room_id: int, temp: float, mode: Mode, until: datetime | None = None
) -> str:
    payload = SET_TEMPERATURE_HEADER + bytes.fromhex(rf_address)
    payload += bytes([room_id, (mode << 6) | int(temp * 2)])
    if until is not None:
        payload += encode_until(until)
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
    if device is None:
        return
    device.paired = True
    if device.type not in THERMOSTATS:
        return
    data = base64.b64decode(payload)
    device.comfort_temp = data[18] / 2
    device.eco_temp = data[19] / 2
    device.max_temp = data[20] / 2
    device.min_temp = data[21] / 2
    if len(data) >= 25:
        device.offset_raw = data[22]
        device.window_open_temp_raw = data[23]
        device.window_open_duration_raw = data[24]
    device.week_program = _parse_week_program(
        data, 22 if device.type is DeviceType.WALL_THERMOSTAT else 29
    )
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

    device.vacation_until = None
    if device.mode is Mode.VACATION:
        raw = 0
        if len(entry) >= 11:
            device.vacation_until = decode_until(entry[8:11])
    elif len(entry) >= 12:
        raw = ((entry[7] & 0x80) << 1) | entry[11]
    elif device.mode is not Mode.VACATION:
        raw = ((entry[8] & 0x01) << 8) | entry[9]
    else:
        raw = 0
    device.current_temp = raw / 10 if raw else None
