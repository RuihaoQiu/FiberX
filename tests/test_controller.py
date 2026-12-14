from unittest.mock import MagicMock, patch

import pytest

from fiberx.controller3d import Controller3d


@pytest.fixture
def controller():
    with patch("fiberx.controller3d.serial.Serial"):
        return Controller3d()


# --- get_checksum ---


def test_get_checksum_example():
    # 0x3A + 0x01 = 0x3B
    assert Controller3d.get_checksum("3A 01 00 00 00 00 00 00 00") == "3B"


def test_get_checksum_overflow():
    # sum > 0xFF should wrap: 0xFF + 0x01 = 0x00
    assert Controller3d.get_checksum("FF 01") == "00"


def test_get_checksum_zero():
    assert Controller3d.get_checksum("00 00 00") == "00"


# --- int2hex ---


def test_int2hex_zero():
    assert Controller3d.int2hex(0) == "00 00 00 00"


def test_int2hex_positive():
    # 1 mm * 800 steps = 800 = 0x00000320
    assert Controller3d.int2hex(800) == "00 00 03 20"


def test_int2hex_negative():
    # -1 in two's complement 32-bit = 0xFFFFFFFF
    assert Controller3d.int2hex(-1) == "FF FF FF FF"


def test_int2hex_large():
    # 81 mm * 800 = 64800 = 0x0000FD20
    assert Controller3d.int2hex(64800) == "00 00 FD 20"


# --- get_code ---


def test_get_code_appends_checksum_and_terminator(controller):
    hex_str_9 = "3A 06 00 00 00 00 00 03 20"
    code = controller.get_code(hex_str_9)
    parts = code.split()
    assert parts[-2] == "0D"
    assert parts[-1] == "0A"
    # checksum is second-to-last before 0D 0A
    checksum = parts[-3]
    expected = Controller3d.get_checksum(hex_str_9)
    assert checksum == expected


def test_axis_movements_do_not_print_serial_commands(controller, capsys):
    controller.send_data = MagicMock()

    with patch("fiberx.controller3d.time.sleep"):
        controller.move_to_x(1)
        controller.move_to_y(2)
        controller.move_to_z(3)

    assert capsys.readouterr().out == ""
    assert controller.send_data.call_count == 3


# --- get_xyz ---


def test_get_xyz_A1(controller):
    # A1 is the reference point
    x, y, z = controller.get_xyz("A1")
    ax, ay, az = controller.A1_xyz
    assert x == ax
    assert y == ay
    assert z == az


def test_get_xyz_A2(controller):
    # A2: same row, next column (+9mm in Y)
    x, y, z = controller.get_xyz("A2")
    ax, ay, az = controller.A1_xyz
    assert x == ax
    assert y == ay + 9
    assert z == az


def test_get_xyz_B1(controller):
    # B1: next row (-9mm in X)
    x, y, z = controller.get_xyz("B1")
    ax, ay, az = controller.A1_xyz
    assert x == ax - 9
    assert y == ay
    assert z == az


def test_get_xyz_H12(controller):
    # H is 7 rows from A, 12 is 11 columns from 1
    x, y, z = controller.get_xyz("H12")
    ax, ay, az = controller.A1_xyz
    assert x == ax - 7 * 9
    assert y == ay + 11 * 9
    assert z == az


# --- start_detect / finish_detect ---


def test_start_detect_lowers_z(controller):
    controller.move_to = MagicMock()
    controller.start_detect("A1")
    ax, ay, az = controller.A1_xyz
    controller.move_to.assert_called_once_with(xyz=(ax, ay, az + controller.dz))


def test_finish_detect_returns_standby(controller):
    controller.move_to = MagicMock()
    controller.finish_detect("A1")
    controller.move_to.assert_called_once_with(xyz=controller.A1_xyz)
