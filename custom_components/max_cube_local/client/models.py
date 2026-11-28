from dataclasses import dataclass, field
from enum import IntEnum


class DeviceType(IntEnum):
    CUBE = 0
    HEATING_THERMOSTAT = 1
    HEATING_THERMOSTAT_PLUS = 2
    WALL_THERMOSTAT = 3
    SHUTTER_CONTACT = 4
    PUSH_BUTTON = 5


class Mode(IntEnum):
    AUTO = 0
    MANUAL = 1
    VACATION = 2
    BOOST = 3


@dataclass
class Device:
    rf_address: str
    serial: str
    name: str
    type: DeviceType
    room_id: int | None = None
    mode: Mode | None = None
    target_temp: float | None = None
    current_temp: float | None = None
    valve_position: int | None = None
    battery_low: bool = False
    link_error: bool = False
    window_open: bool | None = None
    eco_temp: float | None = None
    comfort_temp: float | None = None
    max_temp: float | None = None
    min_temp: float | None = None
    is_plug_adapter: bool = False


@dataclass
class Room:
    room_id: int
    name: str
    rf_addresses: list[str] = field(default_factory=list)


@dataclass
class CubeInfo:
    serial: str
    rf_address: str
    firmware: str
    duty_cycle: int
    free_slots: int


@dataclass
class Snapshot:
    cube: CubeInfo
    rooms: dict[int, Room]
    devices: dict[str, Device]


@dataclass
class SendResult:
    duty_cycle: int
    accepted: bool
    free_slots: int
