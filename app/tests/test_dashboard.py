"""Tests the decisions behind the dials and warning lights."""

import pytest

from beeduo.dashboard import Dashboard
from beeduo.frames import CanFrame
from beeduo.j1939 import Message
from beeduo.ui.window import Entry


def take(board, now, port="A", whole=None, **values):
    signals = [(name.replace("_", " "), value, "") for name, value in values.items()]
    board.take(Entry(CanFrame(1, port=port), "message", "", signals, whole), now)


def test_lights_follow_the_limits():
    board = Dashboard()
    assert board.light("Engine hot", 0) is None  # nothing came in yet
    take(board, 0, Coolant_temperature=105)
    assert board.light("Engine hot", 0) is False
    take(board, 1, Coolant_temperature=106)
    assert board.light("Engine hot", 1) is True
    assert board.light("Engine hot", 7) is None  # too old to trust


def test_no_oil_warning_while_the_engine_is_off():
    board = Dashboard()
    take(board, 0, Oil_pressure=0)
    assert board.light("Low oil pressure", 0) is True  # we do not know the speed: better warn
    take(board, 0, Engine_speed=0)
    assert board.light("Low oil pressure", 0) is False
    take(board, 1, Engine_speed=800)
    assert board.light("Low oil pressure", 1) is True


@pytest.mark.parametrize("volts, low", [(12.6, False), (11.5, True), (27.6, False), (22.0, True)])
def test_battery_of_12_or_24_volts(volts, low):
    board = Dashboard()
    take(board, 0, Control_module_voltage=volts)
    assert board.light("Low battery", 0) is low
    board.clear()
    take(board, 0, Battery_voltage=12.6)
    assert board.light("Low battery", 0) is False


def test_lights_do_not_need_a_dial():
    board = Dashboard()
    board.dials = []
    take(board, 0, Battery_voltage=27.6)
    take(board, 1, Battery_voltage=22.0)
    assert board.light("Low battery", 1) is True


def test_two_senders_do_not_fight_over_a_dial():
    board = Dashboard()
    take(board, 0, port="A", Engine_speed=1000)
    take(board, 1, port="B", Engine_speed=3000)
    assert board.value("Engine speed", 1) == 1000
    take(board, 6, port="B", Engine_speed=3000)  # port A went quiet
    assert board.value("Engine speed", 6) == 3000


@pytest.mark.parametrize("lamps, stop, check", [
    (0x00, False, False), (0x04, False, True), (0x10, True, False), (0x40, False, True),
    (0xFF, False, False)])  # FF means "not available"
def test_lamps_of_the_engine(lamps, stop, check):
    board = Dashboard()
    take(board, 0, whole=Message(65226, bytes([lamps, 0xFF, 0, 0, 0, 0]), 0))
    assert board.light("Stop engine", 0) is stop
    assert board.light("Check engine", 0) is check
