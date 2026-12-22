"""j1939_tab.py: send J1939 commands, ask for messages, and read fault codes."""

import time

from PySide6.QtWidgets import QVBoxLayout, QWidget

from .. import j1939
from ..frames import hex_text, parse_hex, parse_number
from .simulate_tab import group
from .widgets import button, choice, field, row, set_row, show_problem, table

QUESTIONS = {"Vehicle identification (VIN)": 65260, "Component identification": 65259,
             "Software identification": 65242, "Engine hours": 65253, "Active faults (DM1)": 65226,
             "Earlier faults (DM2)": 65227, "Who is there? (address claim)": 60928}


class J1939Tab(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.stack = j1939.J1939()
        self.devices = {}  # address -> table row
        self.faults = {}   # address -> list of faults
        self.port = choice(["A", "B"])
        self.port.currentIndexChanged.connect(self.start_again)
        self.address = field("F9", width=45)
        self.address.editingFinished.connect(self.address_changed)
        self.to = field("FF", width=45)
        self.to.setToolTip("FF means everyone")
        self.pgn = field("65260", "Number, such as 65260", width=90)
        self.priority = choice([str(n) for n in range(8)])
        self.priority.setCurrentText("6")
        self.data = field(hint="Data in hex. More than 8 bytes is fine")
        self.question = choice(list(QUESTIONS) + ["The PGN in the box below"])
        self.answers = table(["Time", "From", "To", "PGN", "Name", "Meaning", "Data"], stretch=5,
                             widths=[80, 50, 50, 70, 230, 0, 260])
        self.device_table = table(["Address", "Messages", "Last heard message"])
        self.fault_table = table(["From", "SPN", "What is wrong", "Times"], stretch=2)

        lower = row(group("Devices on the bus", self.device_table), group("Active faults", self.fault_table))
        layout = QVBoxLayout(self)
        layout.addWidget(row("Port", self.port, "Our address", self.address,
                             button("Claim address", self.claim), "Send to", self.to, None))
        layout.addWidget(row("Ask for", self.question, button("Ask", self.ask), None,
                             button("Clear active faults", self.clear_faults)))
        layout.addWidget(row("Send PGN", self.pgn, "Priority", self.priority, "Data", self.data,
                             button("Send", self.send)))
        layout.addWidget(group("Answers to us, and long messages", self.answers))
        layout.addWidget(lower)
        session.on_frame.append(self.frame_arrived)
        session.on_tick.append(self.tick)

    def start_again(self, *_):
        self.stack = j1939.J1939(self.stack.address)
        self.devices, self.faults = {}, {}
        for t in (self.device_table, self.fault_table, self.answers):
            t.setRowCount(0)

    def address_changed(self):
        try:
            address = parse_number(self.address.text(), "Our address")
            if address > 0xFD:
                raise ValueError("Our address must be between 00 and FD.")
        except ValueError as error:
            show_problem(str(error))
            self.address.setText(f"{self.stack.address:02X}")
            return
        if address != self.stack.address:
            self.stack.claimed = False
            self.stack.address = address

    def destination(self):
        to = parse_number(self.to.text(), "Send to")
        if not 0 <= to <= 0xFF:
            raise ValueError("Send to must be between 00 and FF.")
        return to

    def pgn_number(self):
        text = self.pgn.text().strip()
        if not text.isdigit():
            raise ValueError("The PGN is a normal (decimal) number, such as 65260.")
        return int(text)

    def flush(self):
        """Send what the J1939 stack prepared, and complain if sending is off."""
        self.session.check_can_send(self.port.currentText())
        self.session.send_all(self.stack.outbox, self.port.currentText())

    def ask(self):
        self.session.check_can_send(self.port.currentText())
        pgn = QUESTIONS.get(self.question.currentText())
        self.stack.request(self.pgn_number() if pgn is None else pgn, time.monotonic(), self.destination())
        self.flush()

    def send(self):
        self.session.check_can_send(self.port.currentText())
        self.stack.send(self.pgn_number(), parse_hex(self.data.text()), time.monotonic(),
                        self.destination(), int(self.priority.currentText()))
        self.flush()

    def claim(self):
        self.session.check_can_send(self.port.currentText())
        self.stack.claim_address()
        self.flush()

    def clear_faults(self):
        self.session.check_can_send(self.port.currentText())
        self.stack.request(65235, time.monotonic(), self.destination())
        self.flush()

    def frame_arrived(self, frame):
        if frame.port != self.port.currentText():
            return
        message = self.stack.feed(frame, time.monotonic())
        if message is None:
            return
        name, meaning = j1939.explain(message)
        if not frame.sent:
            self.note_device(message.source, name)
            if message.pgn == 65226:
                self.note_faults(message)
        asked = message.destination == self.stack.address
        interesting = message.pgn in QUESTIONS.values() and message.pgn != 65226
        if asked or interesting or (len(message.data) > 8 and message.pgn != 65226):
            if self.answers.rowCount() >= 500:
                self.answers.removeRow(0)
            set_row(self.answers, self.answers.rowCount(), [
                f"{frame.time:.3f}", f"{message.source:02X}", f"{message.destination:02X}",
                message.pgn, name, meaning.partition(": ")[2] or meaning, hex_text(message.data)])
            self.answers.scrollToBottom()

    def note_device(self, address, name):
        entry = self.devices.setdefault(address, {"row": len(self.devices), "count": 0})
        entry["count"] += 1
        entry["name"] = name

    def note_faults(self, message):
        faults = j1939.read_faults(message.data)
        if self.faults.get(message.source) == faults:
            return
        self.faults[message.source] = faults
        self.fault_table.setRowCount(0)
        for source, items in sorted(self.faults.items()):
            for spn, kind, times in items:
                set_row(self.fault_table, self.fault_table.rowCount(), [
                    f"{source:02X}", spn, j1939.FAULT_TYPES.get(kind, f"type {kind}"), times])

    def tick(self, now):
        self.stack.tick(now)
        if self.stack.outbox:
            self.session.send_all(self.stack.outbox, self.port.currentText())
        if self.stack.problem:
            show_problem(self.stack.problem)
            self.stack.problem = ""

    def refresh(self):
        for address, entry in self.devices.items():
            set_row(self.device_table, entry["row"], [f"{address:02X}", entry["count"], entry["name"]])
