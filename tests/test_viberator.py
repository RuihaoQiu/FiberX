from unittest.mock import MagicMock, patch

import pytest

from fiberx.viberator import Viberator


@pytest.fixture
def viberator():
    with patch("fiberx.viberator.serial.Serial"):
        return Viberator(temperature=37.0, speed=300)


# --- get_temperature_hex ---


def test_get_temperature_hex_integer():
    t_int, t_dec = Viberator.get_temperature_hex(37.0)
    assert t_int == "25"  # 37 = 0x25
    assert t_dec == "00"


def test_get_temperature_hex_decimal():
    t_int, t_dec = Viberator.get_temperature_hex(37.5)
    assert t_int == "25"
    assert t_dec == "32"  # 0.5 * 100 = 50 = 0x32


def test_get_temperature_hex_zero():
    t_int, t_dec = Viberator.get_temperature_hex(0.0)
    assert t_int == "00"
    assert t_dec == "00"


# --- get_speed_hex ---


def test_get_speed_hex_300():
    s_h, s_l = Viberator.get_speed_hex(300)
    assert s_h == "03"  # 300 / 100 = 3
    assert s_l == "00"


def test_get_speed_hex_150():
    s_h, s_l = Viberator.get_speed_hex(150)
    assert s_h == "01"  # 1
    assert s_l == "32"  # 0.5 * 100 = 50 = 0x32


def test_get_speed_hex_zero():
    s_h, s_l = Viberator.get_speed_hex(0)
    assert s_h == "00"
    assert s_l == "00"


# --- get_checkcode ---


def test_get_checkcode_basic():
    # sum of [0x01] = 1, checkcode = 0xFF - 1 = 0xFE
    assert Viberator.get_checkcode(["01"]) == "FE"


def test_get_checkcode_overflow():
    # sum of [0xFF, 0x02] = 0x101 & 0xFF = 0x01, checkcode = 0xFF - 0x01 = 0xFE
    assert Viberator.get_checkcode(["FF", "02"]) == "FE"


def test_get_checkcode_zero_sum():
    # sum of [0x00] = 0, checkcode = 0xFF
    assert Viberator.get_checkcode(["00"]) == "FF"


# --- make_input_list ---


def test_make_input_list_length(viberator):
    viberator.make_input_list()
    # FD + 10 main bytes + checkcode = 12 bytes total
    assert len(viberator.code_list) == 12


def test_make_input_list_starts_with_FD(viberator):
    viberator.make_input_list()
    assert viberator.code_list[0] == "FD"


def test_make_input_list_checkcode_valid(viberator):
    viberator.make_input_list()
    # checkcode is the last element; verify it matches recalculation
    main_list = viberator.code_list[1:-1]
    expected = Viberator.get_checkcode(main_list)
    assert viberator.code_list[-1] == expected


def test_make_input_list_data_bin_is_bytes(viberator):
    viberator.make_input_list()
    assert isinstance(viberator.data_bin, bytes)
    assert len(viberator.data_bin) == 12


# --- control state transitions ---


def test_open_clip_sets_clip_control(viberator):
    viberator.send_data = MagicMock()
    viberator.open_clip()
    assert viberator.clip_control == "CE"
    assert viberator.temp_control == "CD"
    assert viberator.speed_control == "CD"


def test_close_clip_resets_clip_control(viberator):
    viberator.send_data = MagicMock()
    viberator.clip_control = "CE"
    viberator.close_clip()
    assert viberator.clip_control == "CD"


def test_start_viberation_enables_controls(viberator):
    viberator.send_data = MagicMock()
    viberator.start_viberation()
    assert viberator.temp_control == "CE"
    assert viberator.speed_control == "CE"
    assert viberator.clip_control == "CD"


def test_stop_viberation_disables_all(viberator):
    viberator.send_data = MagicMock()
    viberator.temp_control = "CE"
    viberator.speed_control = "CE"
    viberator.stop_viberation()
    assert viberator.temp_control == "CD"
    assert viberator.speed_control == "CD"
    assert viberator.clip_control == "CD"
