"""diagnostics_tab.py: read fault codes and live values from cars, with OBD-II and UDS."""

import time

from PySide6.QtWidgets import QCheckBox, QMessageBox, QPlainTextEdit, QVBoxLayout, QWidget

from .. import uds
from ..frames import hex_text, parse_hex, parse_number
from .simulate_tab import group
from .widgets import button, choice, field, row, set_row, show_problem, table


class DiagnosticsTab(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.port = choice(["A", "B"])
        self.port.setCurrentText("B")
        self.ids = choice(["11-bit: 7E0 and 7E8", "29-bit: 18DA10F1 and 18DAF110", "Other"])
        self.send_id = field("7E0", width=90)
        self.receive_id = field("7E8", width=90)
        self.ids.currentIndexChanged.connect(self.ids_chosen)
        self.live = QCheckBox("Read live values")
        self.live.clicked.connect(self.live_clicked)
        self.keep_alive = QCheckBox("Keep session open")
        self.keep_alive.setToolTip("Sends Tester Present every 2 seconds")
        self.request = field("22 F1 90", "Any request in hex")
        self.live_table = table(["Value", "Now", "Unit"], stretch=0)
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setMaximumBlockCount(1000)
        self.client = uds.DiagnosticClient()
        self.not_supported = set()
        self.next_alive = 0

        layout = QVBoxLayout(self)
        layout.addWidget(row("Port", self.port, "IDs", self.ids, "Send", self.send_id,
                             "Receive", self.receive_id, None))
        layout.addWidget(row(
            button("Read fault codes", lambda: self.ask(b"\x03", True)),
            button("Read pending codes", lambda: self.ask(b"\x07", True)),
            button("Clear fault codes…", self.clear_codes),
            button("Read VIN", lambda: self.ask(b"\x09\x02", True)), self.live, None))
        layout.addWidget(row(
            "UDS", button("Read faults", lambda: self.ask(b"\x19\x02\xFF")),
            button("Normal session", lambda: self.ask(b"\x10\x01")),
            button("Extended session", lambda: self.ask(b"\x10\x03")), self.keep_alive,
            "Request", self.request, button("Send", lambda: self.ask(parse_hex(self.request.text())))))
        layout.addWidget(row(group("Questions and answers", self.log),
                             group("Live values", self.live_table)))
        session.on_frame.append(self.frame_arrived)
        session.on_tick.append(self.tick)

    def ids_chosen(self, number):
        if number < 2:
            send, receive = [("7E0", "7E8"), ("18DA10F1", "18DAF110")][number]
            self.send_id.setText(send)
            self.receive_id.setText(receive)

    def update_client(self):
        """Make a new client if the IDs in the boxes changed."""
        send = parse_number(self.send_id.text(), "The send ID")
        receive = parse_number(self.receive_id.text(), "The receive ID")
        extended = len(self.send_id.text().strip()) > 3
        link = self.client.link
        if (send, receive, extended) != (link.send_id, link.receive_id, link.extended):
            self.client = uds.DiagnosticClient(send, receive, extended)

    def ask(self, request, to_everyone=False):
        if not request:
            raise ValueError("Type a request first.")
        self.session.check_can_send(self.port.currentText())
        self.update_client()
        self.client.ask(request, self.answered, to_everyone)

    def answered(self, request, answer, problem):
        self.log.appendPlainText(f"> {hex_text(request)}   {uds.explain(request)}")
        if problem:
            self.log.appendPlainText(f"   {problem}\n")
        else:
            self.log.appendPlainText(f"   {uds.explain(answer)}\n   {hex_text(answer)}\n")

    def clear_codes(self):
        self.session.check_can_send(self.port.currentText())
        text = "This erases the stored fault codes, and the car cannot bring them back. Clear them?"
        if QMessageBox.question(self, "Clear fault codes", text) == QMessageBox.StandardButton.Yes:
            self.ask(b"\x04", True)

    # --- Live values: ask for each one in turn, then start again ---
    def live_clicked(self):
        self.not_supported = set()
        self.live_table.setRowCount(0)
        self.live_rows = {}
        if self.live.isChecked():
            try:
                self.session.check_can_send(self.port.currentText())
                self.update_client()
            except Exception as error:
                self.live.setChecked(False)
                show_problem(str(error))

    def live_answer(self, request, answer, problem):
        pid = request[1]
        name, unit, size, formula = uds.PIDS[pid]
        if problem or answer[0] == 0x7F or len(answer) < 2 + size or answer[1] != pid:
            self.not_supported.add(pid)
            return
        line = self.live_rows.setdefault(pid, len(self.live_rows))
        set_row(self.live_table, line, [name, f"{formula(answer[2:]):.4g}", unit])

    def frame_arrived(self, frame):
        if frame.port == self.port.currentText():
            self.client.feed(frame, time.monotonic())

    def tick(self, now):
        port = self.port.currentText()
        if not self.session.sending_on[port]:
            self.live.setChecked(False)
            self.keep_alive.setChecked(False)
        if self.live.isChecked() and not self.client.waiting and not self.client.current:
            for pid in uds.PIDS:
                if pid not in self.not_supported:
                    self.client.ask(bytes([1, pid]), self.live_answer, True)
        if self.keep_alive.isChecked() and now > self.next_alive:
            self.next_alive = now + 2
            self.client.ask(b"\x3E\x00", lambda *_: None)
        self.client.tick(now)
        self.session.send_all(self.client.outbox, port)
