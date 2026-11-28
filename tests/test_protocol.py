import base64

import pytest

from custom_components.max_cube_local.client.models import DeviceType, Mode
from custom_components.max_cube_local.client.protocol import (
    build_set_temperature,
    parse_lines,
    parse_send_response,
)

# Real L message from a public forum log (five radiator/wall thermostats).
REAL_L = (
    "L:Cxp+QvEaGQ4oANcACxp+/0AaGVAuAOQACxp+pAMaGQ4qAOYACxqBMPEaGQAqAO4A"
    "Cxp+qAMaCQAjAAAACxp+nUAaGRgqAOMACxp+pwMaGR4qAOIACxqCGwMaGQAjAAAACxp+jQMaGQAjAAAA"
)

H_LINE = "H:KEQ0523864,097f2c,0113,00000000,477719c0,00,32,0d0c09,0900,03,0000,111e,03,0000"


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def meta_line(rooms, devices) -> str:
    out = bytes([0x56, 0x02, len(rooms)])
    for room_id, name, group in rooms:
        out += bytes([room_id, len(name)]) + name.encode() + bytes.fromhex(group)
    out += bytes([len(devices)])
    for dev_type, rf, serial, name, room_id in devices:
        out += bytes([dev_type]) + bytes.fromhex(rf) + serial.encode()
        out += bytes([len(name)]) + name.encode() + bytes([room_id])
    return f"M:00,01,{b64(out)}"


def config_line(rf, dev_type, room_id, comfort, eco, top, bottom, firmware=0x00) -> str:
    data = bytes([0, *bytes.fromhex(rf), dev_type, room_id, 0x10, firmware])
    data += b"KEQ0000000" + bytes([int(comfort * 2), int(eco * 2), int(top * 2), int(bottom * 2)])
    data += bytes([0x07, 0x1E, 0x03])
    return f"C:{rf},{b64(data)}"


def l_entry(rf, flags1, flags2, valve=0, target=0, tail=b"\x00\x00\x00") -> bytes:
    body = bytes.fromhex(rf) + b"\x00" + bytes([flags1, flags2, valve, target]) + tail
    return bytes([len(body)]) + body


def l_line(*entries: bytes) -> str:
    return f"L:{b64(b''.join(entries))}"


ROOMS = [(1, "Wohnzimmer", "0a0b0c"), (2, "Bad", "0a0b0d")]
DEVICES = [
    (1, "1A7E42", "KEQ0000001", "Heizung WZ", 1),
    (3, "1A7EA8", "KEQ0000002", "Wand WZ", 1),
    (4, "1A9999", "KEQ0000003", "Fenster Bad", 2),
    (5, "1AAAAA", "KEQ0000004", "Eco Taster", 0),
    (9, "1ABBBB", "KEQ0000005", "Unbekannt", 2),
]


def snapshot(*extra_l: bytes, top=30.0, bottom=5.0, firmware=0x00):
    lines = [
        H_LINE,
        meta_line(ROOMS, DEVICES),
        config_line("1A7E42", 1, 1, 21.0, 17.0, top, bottom, firmware),
        REAL_L,
    ]
    if extra_l:
        lines.append(l_line(*extra_l))
    return parse_lines(lines)


def test_set_temperature_matches_real_cube_command():
    assert build_set_temperature("1A7EA8", 12, 18.0, Mode.MANUAL) == "s:AARAAAAAGn6oDGQ="


def test_cube_info_comes_from_h_line():
    cube = snapshot().cube
    assert cube.serial == "KEQ0523864"
    assert cube.rf_address == "097F2C"
    assert cube.firmware == "1.1.3"
    assert cube.duty_cycle == 0
    assert cube.free_slots == 50


def test_rooms_and_devices_from_meta():
    snap = snapshot()
    assert snap.rooms[1].name == "Wohnzimmer"
    assert snap.rooms[1].rf_addresses == ["1A7E42", "1A7EA8"]
    assert snap.devices["1A7E42"].name == "Heizung WZ"
    assert snap.devices["1A7E42"].type is DeviceType.HEATING_THERMOSTAT
    assert snap.devices["1A7E42"].serial == "KEQ0000001"


def test_unknown_device_type_is_skipped():
    assert "1ABBBB" not in snapshot().devices


def test_config_gives_eco_and_comfort_temperature():
    device = snapshot().devices["1A7E42"]
    assert device.comfort_temp == 21.0
    assert device.eco_temp == 17.0


def test_config_gives_the_allowed_temperature_range():
    device = snapshot(top=28.0, bottom=6.5).devices["1A7E42"]
    assert (device.max_temp, device.min_temp) == (28.0, 6.5)


def test_firmware_170_marks_a_plug_adapter():
    assert snapshot(firmware=170).devices["1A7E42"].is_plug_adapter
    assert not snapshot(firmware=0x1E).devices["1A7E42"].is_plug_adapter


def test_real_l_message_values():
    device = snapshot().devices["1A7E42"]
    assert device.mode is Mode.MANUAL
    assert device.valve_position == 14
    assert device.target_temp == 20.0
    assert device.current_temp == 21.5
    assert device.battery_low is False
    assert device.link_error is False


def test_actual_temperature_zero_means_unknown():
    assert snapshot().devices["1A7EA8"].current_temp is None


def test_l_entry_for_unknown_address_is_skipped():
    snap = snapshot()
    assert "1A7EFF" not in snap.devices
    assert "1A7EA4" not in snap.devices


@pytest.mark.parametrize("raw, expected", [(0x09, 4.5), (0x3D, 30.5)])
def test_special_target_temperatures_are_not_rewritten(raw, expected):
    snap = snapshot(l_entry("1A7E42", 0x1A, 0x19, valve=0, target=raw))
    assert snap.devices["1A7E42"].target_temp == expected


def test_flags_battery_and_link_error():
    snap = snapshot(l_entry("1A7E42", 0x1A, 0x19 | 0x80 | 0x40, target=0x28))
    device = snap.devices["1A7E42"]
    assert device.battery_low is True
    assert device.link_error is True


def test_shutter_contact_open_flag():
    open_snap = snapshot(l_entry("1A9999", 0x12, 0x02, tail=b""))
    closed_snap = snapshot(l_entry("1A9999", 0x12, 0x00, tail=b""))
    assert open_snap.devices["1A9999"].window_open is True
    assert closed_snap.devices["1A9999"].window_open is False


def test_send_response_accepted_and_rejected():
    ok = parse_send_response("S:00,0,31")
    assert (ok.accepted, ok.duty_cycle, ok.free_slots) == (True, 0, 49)
    assert parse_send_response("S:FF,1,00").accepted is False


def test_meta_message_split_into_chunks_is_reassembled():
    whole = meta_line(ROOMS, DEVICES).split(",", 2)[2]
    middle = len(whole) // 2 // 4 * 4
    chunks = [f"M:00,02,{whole[:middle]}", f"M:01,02,{whole[middle:]}"]

    snap = parse_lines([H_LINE, *reversed(chunks), REAL_L])

    assert set(snap.devices) == {"1A7E42", "1A7EA8", "1A9999", "1AAAAA"}
    assert snap.rooms[2].name == "Bad"
