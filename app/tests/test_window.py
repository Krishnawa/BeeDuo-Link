"""Uses the real window the way a person would, with the simulated device."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no screen needed

import time

import pytest
from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit

from beeduo.device_protocol import PortSettings
from beeduo.frames import CanFrame
from beeduo.ui.dashboard_tab import DialSettings
from beeduo.ui.widgets import Banner, guarded
from beeduo.ui.window import MainWindow

DBC = '''VERSION ""
NS_ :
BS_:
BU_: ECU
BO_ 773 DriveStatus: 1 ECU
 SG_ DriveState : 0|8@1+ (1,0) [0|255] "" ECU
BO_ 2364539904 MyEngine: 8 ECU
 SG_ MySpeed : 24|16@1+ (0.125,0) [0|8031] "rpm" ECU
'''.replace("773", str(0x705))


def wait(condition, seconds=6):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "Waited too long"
        QApplication.processEvents()
        time.sleep(0.005)


def cells(table):
    return [[table.item(r, c).text() if table.item(r, c) else "" for c in range(table.columnCount())]
            for r in range(table.rowCount())]


def press(function):
    """Press a button: problems go to the banner, as they do in the app."""
    guarded(function)()


@pytest.fixture
def window():
    QStandardPaths.setTestModeEnabled(True)  # do not touch the user's own saved messages
    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    w.send.messages.clear()
    w.show()
    press(w.bar.connect_or_disconnect)
    wait(lambda: w.session.settings["B"].is_can and w.session.settings["A"].is_can)
    yield w
    w.close()
    app.processEvents()


def allow(w):
    for port in "AB":
        w.session.allow_sending(port, True)
    wait(lambda: not any(w.session.settings[p].listen_only for p in "AB"))


def test_trace_names_every_protocol(window):
    w = window
    wait(lambda: any("DM1" in e.name and "SPN 110" in e.meaning for e in w.trace.model.entries))
    wait(lambda: any(e.name == "Heartbeat from node 5" for e in w.trace.model.entries))
    w.trace.how.setCurrentIndex(1)
    wait(lambda: w.trace.model.rowCount() > 5)
    w.trace.filter_box.setText("0CF004xx")
    press(w.trace.apply_filter)
    w.trace.model.clear()
    wait(lambda: len(w.trace.model.entries) > 5)
    assert {e.frame.id for e in w.trace.model.entries} == {0x0CF00400}
    w.trace.filter_box.setText("hello")
    press(w.trace.apply_filter)
    assert not Banner.current.isHidden()


def test_nothing_is_sent_until_allowed(window):
    w = window
    for action in (w.j1939.ask, w.canopen.read, w.diagnostics.ask, w.send.send_selected):
        Banner.current.hide()
        press((lambda: action(b"\x03")) if action == w.diagnostics.ask else action)
        assert not Banner.current.isHidden()
    end = time.monotonic() + 0.5
    wait(lambda: time.monotonic() > end)
    assert not any(e.frame.sent for e in w.trace.model.entries)


def test_j1939_tab(window):
    w = window
    allow(w)
    w.tabs.setCurrentWidget(w.j1939)
    w.j1939.to.setText("00")
    press(w.j1939.ask)  # the VIN is a long message, so both sides must take turns
    wait(lambda: any("BEEDU0SIMTRUCK001" in r[5] for r in cells(w.j1939.answers)))
    wait(lambda: len(cells(w.j1939.fault_table)) == 2)
    wait(lambda: cells(w.j1939.device_table))
    press(w.j1939.clear_faults)
    wait(lambda: not cells(w.j1939.fault_table))


def test_canopen_tab(window):
    w = window
    allow(w)
    w.tabs.setCurrentWidget(w.canopen)
    press(w.canopen.send_command)
    wait(lambda: ["5", "operational"] in [r[:2] for r in cells(w.canopen.node_table)])
    w.canopen.entry.setCurrentText("Device name")
    press(w.canopen.read)
    wait(lambda: any(r[5] == "BeeDuo simulated motor drive" for r in cells(w.canopen.results)))
    w.canopen.value.setText("01")
    press(w.canopen.write)
    wait(lambda: any("only be read" in r[3] for r in cells(w.canopen.results)))


def test_diagnostics_tab(window):
    w = window
    allow(w)
    d = w.diagnostics
    for request, everyone in [(b"\x03", True), (b"\x09\x02", True), (b"\x22\xF1\x90", False)]:
        press(lambda: d.ask(request, everyone))
    wait(lambda: "22 F1 90" in d.log.toPlainText())
    text = d.log.toPlainText()
    assert "P0301, P0117" in text and text.count("BEEDU0SIMCAR00001") == 2
    d.live.click()
    wait(lambda: any(r[0] == "Engine speed" and r[1] for r in cells(d.live_table)))
    wait(lambda: any(r[0] == "Control module voltage" for r in cells(d.live_table)))


def test_send_and_repeat(window):
    w = window
    allow(w)
    press(w.send.form.frame)
    w.send.every.setText("20")
    press(w.send.add)
    w.send.table.item(0, 0).setCheckState(Qt.CheckState.Checked)
    wait(lambda: sum(e.frame.sent for e in w.trace.model.entries) > 10)
    w.session.allow_sending("A", False)
    wait(lambda: not w.send.messages[0].on)  # switching sending off stops the repeating
    assert "stopped" in Banner.current.text()


def test_simulated_devices_and_replay(window):
    w = window
    allow(w)
    tick = next(t for t in w.simulate.findChildren(type(w.simulate.repeat)) if "Motor" in t.text())
    tick.click()
    wait(lambda: any(e.frame.sent and e.frame.id == 0x705 for e in w.trace.model.entries))
    w.simulate.recording = [CanFrame(0x321, b"\x01", time=5.0), CanFrame(0x322, b"\x02", time=5.2)]
    press(w.simulate.play)
    wait(lambda: any(e.frame.id == 0x322 for e in w.trace.model.entries))
    a, b = [next(e.frame.time for e in w.trace.model.entries if e.frame.id == i) for i in (0x321, 0x322)]
    assert b - a == pytest.approx(0.2, abs=0.05)
    w.session.disconnect()
    wait(lambda: not tick.isChecked())


def test_dbc_file_and_recording(window, tmp_path):
    w = window
    dbc = tmp_path / "names.dbc"
    dbc.write_text(DBC)
    w.signals.load(str(dbc))
    wait(lambda: any(e.name == "MyEngine" and "MySpeed" in e.meaning for e in w.trace.model.entries))
    w.tabs.setCurrentWidget(w.signals)
    wait(lambda: any(r[0] == "MySpeed" for r in cells(w.signals.table)))
    wait(lambda: sum(e.name == "MyEngine" for e in w.trace.model.entries) > 5)
    path = tmp_path / "trip.asc"
    from beeduo import logfile
    logfile.save(str(path), [e.frame for e in w.trace.model.entries])
    w.trace.pause.setChecked(True)
    w.trace.show_recording(str(path))
    assert any(e.name == "MyEngine" for e in w.trace.model.entries)
    speed = next(s for s in w.signals.series.values() if s.name == "MySpeed")
    assert len(speed.times) > 5 and w.logic.timeline.lanes  # the recording has graphs too


def test_both_serial_ports_at_once(window):
    w = window
    for port in "AB":
        w.session.set_port(port, PortSettings("RS485", 9600))
    wait(lambda: all(w.session.settings[p].mode == "RS485" for p in "AB"))
    allow(w)
    w.serial_a.value.setText("1")
    w.serial_b.value.setText("3")
    press(w.serial_a.ask_modbus)
    press(w.serial_b.ask_modbus)
    text_a, text_b = w.serial_a.output.toPlainText, w.serial_b.output.toPlainText
    wait(lambda: "Modbus" in text_a() and "Modbus" in text_b())
    assert "values: 215\n" in text_a() and "values: 215, 480, 1013" in text_b()
    assert "480" not in text_a()  # nothing from port B may show up on port A


def test_serial_text(window):
    w = window
    w.session.set_port("B", PortSettings("UART", 115200))
    wait(lambda: w.session.settings["B"].mode == "UART")
    w.session.allow_sending("B", True)
    w.serial_b.input.setText("hello")
    press(w.serial_b.send)
    wait(lambda: "You said: hello" in w.serial_b.output.toPlainText())
    wait(lambda: "temperature=" in w.serial_b.output.toPlainText())
    assert not w.serial_a.output.toPlainText()


def test_about_names_the_lgpl_libraries(window):
    window.show_about()
    text = window.findChild(QDialog).findChild(QPlainTextEdit).toPlainText()
    assert "PySide6" in text and "python-can" in text and "MIT" in text


def test_dashboard(window):
    w = window
    w.tabs.setCurrentWidget(w.dashboard)
    board = w.dashboard.dashboard
    wait(lambda: all(board.value(d.name) is not None for d in board.dials))
    wait(lambda: board.light("Check engine"))  # the pretend truck has a fault
    assert board.light("Stop engine") is False and board.light("Low battery") is False
    w.dashboard.change_dial(0)
    settings = w.findChild(DialSettings)
    settings.value.setCurrentText("Engine torque")
    settings.boxes["highest"].setText("-5")
    settings.check()
    assert "higher" in settings.problem.text()
    settings.boxes["highest"].setText("125")
    settings.boxes["warn_above"].setText("20")
    settings.check()
    assert board.warning(board.dials[0]) == "Too high" and board.dials[0].unit == "%"
    assert MainWindow().dashboard.dashboard.dials[0].name == "Engine torque"  # it was saved
    w.dashboard.reset_dials()
    assert board.dials[0].name == "Engine speed"
    QApplication.processEvents()


def test_add_and_remove_dials(window):
    w = window
    w.tabs.setCurrentWidget(w.dashboard)
    tab, board = w.dashboard, w.dashboard.dashboard
    press(tab.reset_dials)
    wait(lambda: board.value("Engine torque") is not None)
    press(tab.add_dial)
    settings = w.findChildren(DialSettings)[-1]
    assert settings.value.currentText() == "Engine torque"  # it comes in, and has no dial yet
    assert settings.value.findText("Fuel rate") >= 0  # known, but this truck does not send it
    settings.check()
    assert len(tab.dials) == 7 and board.dials[6].unit == "%" and board.dials[6].highest == 100
    for _ in range(5):
        press(tab.add_dial)
        w.findChildren(DialSettings)[-1].check()
    press(tab.add_dial)
    assert "room for 12" in Banner.current.text() and len(tab.dials) == 12
    while board.dials:
        tab.change_dial(0)
        w.findChildren(DialSettings)[-1].removed.emit()
    assert not tab.dials and not MainWindow().dashboard.dashboard.dials  # it was saved
    wait(lambda: board.light("Low battery") is False)  # the lights work without dials
    press(tab.reset_dials)
    assert len(tab.dials) == 6
    QApplication.processEvents()


def test_graphs(window, tmp_path):
    w = window
    w.tabs.setCurrentWidget(w.signals)
    wait(lambda: len(w.signals.graphs.series) == 3)  # the favorites start by themselves
    wait(lambda: w.signals.table.rowCount() >= 6)
    oil = next(r for r in range(w.signals.table.rowCount())
               if w.signals.table.item(r, 0).text() == "Oil pressure")
    w.signals.table.item(oil, 0).setCheckState(Qt.CheckState.Checked)
    assert [s.name for s in w.signals.graphs.series].count("Oil pressure") == 1
    speed = next(s for s in w.signals.graphs.series if s.name == "Engine speed")
    wait(lambda: len(speed.times) > 20)
    assert all(700 <= v <= 1700 for v in speed.values)
    assert speed.at(speed.times[5]) == speed.values[5]
    press(w.signals.pause_or_follow)
    stopped_at = w.signals.graphs.right_time
    wait(lambda: w.signals.graphs.newest > stopped_at + 0.3)
    assert w.signals.graphs.right_time == stopped_at
    w.signals.write_values(tmp_path / "values.csv")
    assert "Engine speed" in (tmp_path / "values.csv").read_text(encoding="utf-8")


def test_obd_values_get_graphs(window):
    w = window
    allow(w)
    w.diagnostics.live.click()
    wait(lambda: any(s.port == "B" and s.name == "Coolant temperature" and s.values[-1] == 85
                     for s in w.signals.series.values()), 10)


def test_logic_view(window):
    w = window
    w.session.set_port("B", PortSettings("UART", 9600))
    wait(lambda: {"CAN A", "Serial B"} <= set(w.logic.timeline.lanes))
    starts, blocks = w.logic.timeline.lanes["CAN A"]
    wait(lambda: len(blocks) > 30)
    for before, after in zip(blocks, blocks[1:]):  # one message at a time on the wire
        assert after.start >= before.start + before.seconds - 1e-5
    entry = next(e for e in w.trace.model.entries if e.frame.id == 0x0CF00400)
    w.show_bits(entry)
    assert w.tabs.currentWidget() is w.logic and w.logic.bit_view.bits
    assert "0CF00400" in w.logic.title.text()
    w.logic.show_block(w.logic.timeline.lanes["Serial B"][1][0])
    assert not w.logic.bit_view.is_can
    QApplication.processEvents()
