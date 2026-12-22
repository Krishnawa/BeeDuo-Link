"""serial_tab.py: a terminal for UART, RS232 and RS485, with help for Modbus."""

import time

from PySide6.QtGui import QFontDatabase, QTextCursor
from PySide6.QtWidgets import QCheckBox, QFileDialog, QPlainTextEdit, QVBoxLayout, QWidget

from .. import modbus
from ..frames import hex_text, parse_hex
from .simulate_tab import group
from .widgets import button, choice, field, guarded, row, show_problem

ENDINGS = {"Nothing": b"", "CR LF": b"\r\n", "LF": b"\n", "CR": b"\r"}


class SerialTab(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.port = choice(["A", "B"])
        self.port.currentIndexChanged.connect(self.port_changed)
        self.view_as = choice(["Text", "Hex"])
        self.times = QCheckBox("Show times")
        self.output = QPlainTextEdit(readOnly=True)
        self.output.setMaximumBlockCount(5000)
        self.output.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.input = field(hint="Type here and press Enter")
        self.input.returnPressed.connect(guarded(self.send))
        self.send_as = choice(["Text", "Hex"])
        self.ending = choice(list(ENDINGS))
        self.ending.setCurrentText("CR LF")
        self.pending = []  # text waiting to be shown
        self.last_kind = None

        self.device = field("1", width=50)
        self.function = choice(list(modbus.FUNCTIONS))
        self.register = field("0", width=70)
        self.value = field("3", width=70)
        self.value.setToolTip("How many to read, or the number to write")
        self.modbus_reply = None  # bytes collected since the last Modbus question

        layout = QVBoxLayout(self)
        layout.addWidget(row("Port", self.port, "Show as", self.view_as, self.times, None,
                             button("Clear", self.output.clear), button("Save…", self.save)))
        layout.addWidget(self.output)
        layout.addWidget(row(self.input, "as", self.send_as, "then add", self.ending,
                             button("Send", self.send)))
        layout.addWidget(group("Modbus RTU (on RS485)", row(
            "Device", self.device, self.function, "First register", self.register,
            "Count or value", self.value, button("Ask", self.ask_modbus), None)))
        session.on_serial.append(self.arrived)
        session.on_tick.append(self.tick)

    def port_changed(self, *_):
        self.output.clear()
        self.pending, self.last_kind, self.modbus_reply = [], None, None

    def send(self):
        text = self.input.text()
        if self.send_as.currentText() == "Hex":
            data = parse_hex(text)
        else:
            data = text.encode() + ENDINGS[self.ending.currentText()]
        if data:
            self.session.send_serial(self.port.currentText(), data)
            self.input.clear()

    def ask_modbus(self):
        try:
            numbers = [int(f.text()) for f in (self.device, self.register, self.value)]
        except ValueError:
            raise ValueError("Device, register and value must be whole numbers.") from None
        function = modbus.FUNCTIONS[self.function.currentText()]
        self.session.send_serial(self.port.currentText(),
                                 modbus.build_request(numbers[0], function, *numbers[1:]))
        self.view_as.setCurrentText("Hex")
        self.modbus_reply = b""
        self.modbus_deadline = time.monotonic() + 1.5

    def arrived(self, item):
        if item.port != self.port.currentText():
            return
        if self.modbus_reply is not None and not item.sent:
            self.modbus_reply += item.data
            length = modbus.reply_length(self.modbus_reply)
            if length and len(self.modbus_reply) >= length:
                answer, self.modbus_reply = self.modbus_reply[:length], None
                self.display(item)
                self.pending.append(f"\n   Modbus: {modbus.explain_reply(answer)}\n")
                self.last_kind = None
                return
        self.display(item)

    def display(self, item):
        as_hex = self.view_as.currentText() == "Hex"
        text = hex_text(item.data) + " " if as_hex else item.data.decode("utf-8", "replace").replace("\r", "")
        if item.sent != self.last_kind or self.times.isChecked():
            moment = f"{item.time:.3f} " if self.times.isChecked() else ""
            self.pending.append(f"\n{moment}{'sent' if item.sent else 'received'}: ")
            self.last_kind = item.sent
        self.pending.append(text)

    def tick(self, now):
        if self.modbus_reply is not None and now > self.modbus_deadline:
            self.modbus_reply = None
            show_problem("The Modbus device did not answer. Check its address, speed and wires.")

    def refresh(self):
        if self.pending:
            text, self.pending = "".join(self.pending), []
            cursor = self.output.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertText(text)
            bar = self.output.verticalScrollBar()
            bar.setValue(bar.maximum())

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save text", "serial.txt", "Text (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as file:
                file.write(self.output.toPlainText())
