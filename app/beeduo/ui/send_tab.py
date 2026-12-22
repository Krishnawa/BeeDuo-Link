"""send_tab.py: write CAN messages, send them once or on repeat, and keep them for later."""

import json
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import QCheckBox, QLabel, QTableWidgetItem, QVBoxLayout, QWidget

from ..frames import CanFrame, check_frame, hex_text, parse_hex, parse_number
from ..simulation import RepeatedMessage, due_messages
from ..session import NotAllowed
from .widgets import button, choice, field, row, set_row, show_problem, table


def saved_list_path():
    folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    return Path(folder) / "messages.json"


class MessageForm(QWidget):
    """Boxes to describe one CAN message. The Simulate tab uses it too."""

    def __init__(self):
        super().__init__()
        self.port = choice(["A", "B"])
        self.id = field("18EAFFF9", width=90)
        self.extended = QCheckBox("29-bit ID")
        self.extended.setChecked(True)
        self.fd = QCheckBox("CAN FD")
        self.data = field("EC FE 00", "Data in hex, such as 01 FF 20")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(row("Port", self.port, "ID", self.id, self.extended, self.fd, "Data", self.data))

    def frame(self):
        frame = CanFrame(parse_number(self.id.text(), "The ID"), parse_hex(self.data.text()),
                         self.extended.isChecked(), self.fd.isChecked(), self.fd.isChecked(),
                         port=self.port.currentText())
        check_frame(frame)
        return frame


class SendTab(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.messages = []
        self.form = MessageForm()
        self.name = field(hint="Name, such as Ask for VIN", width=220)
        self.every = field("100", width=60)
        self.table = table(["Repeat", "Name", "Port", "ID", "Data", "Every (ms)"], stretch=4,
                           widths=[70, 260, 60, 110])
        self.table.itemChanged.connect(self.item_changed)
        self.table.cellDoubleClicked.connect(self.edit)
        help_text = QLabel("Tick Repeat to send a message again and again. Double-click a line to "
                           "copy it into the boxes above. The example asks a truck for its VIN.")
        help_text.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self.form)
        layout.addWidget(row("Name", self.name, "Every", self.every, "ms",
                             button("Send once", lambda: session.send_can(self.form.frame())),
                             button("Add to the list", self.add), None))
        layout.addWidget(help_text)
        layout.addWidget(self.table)
        layout.addWidget(row(button("Send selected once", self.send_selected),
                             button("Remove selected", self.remove),
                             button("Stop all", self.stop_all), None))
        session.on_tick.append(self.tick)
        self.load()

    def add(self):
        frame = self.form.frame()
        every = self.every.text().strip()
        if not every.isdigit() or not 1 <= int(every) <= 3_600_000:
            raise ValueError("Repeat time must be a whole number of milliseconds, from 1 up.")
        self.messages.append(RepeatedMessage(self.name.text() or frame.id_text(), frame, int(every)))
        self.show_messages()
        self.save()

    def show_messages(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.messages))
        for number, m in enumerate(self.messages):
            f = m.frame
            set_row(self.table, number, ["", m.name, f.port, f.id_text(), hex_text(f.data), m.milliseconds])
            tick = QTableWidgetItem()
            tick.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            tick.setCheckState(Qt.CheckState.Checked if m.on else Qt.CheckState.Unchecked)
            self.table.setItem(number, 0, tick)
        self.table.blockSignals(False)

    def item_changed(self, item):
        if item.column() != 0:
            return
        message = self.messages[item.row()]
        message.on = item.checkState() == Qt.CheckState.Checked
        message.next_time = 0
        if message.on:
            try:
                self.session.check_can_send(message.frame.port)
            except NotAllowed as error:
                message.on = False
                self.show_messages()
                show_problem(str(error))

    def selected(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows:
            raise ValueError("Click a line in the list first.")
        return rows

    def send_selected(self):
        for number in self.selected():
            self.session.send_can(self.messages[number].frame)

    def remove(self):
        for number in reversed(self.selected()):
            del self.messages[number]
        self.show_messages()
        self.save()

    def stop_all(self):
        for message in self.messages:
            message.on = False
        self.show_messages()

    def edit(self, number, column):
        if column == 0:
            return
        m = self.messages[number]
        self.form.port.setCurrentText(m.frame.port)
        self.form.id.setText(m.frame.id_text())
        self.form.extended.setChecked(m.frame.extended)
        self.form.fd.setChecked(m.frame.fd)
        self.form.data.setText(hex_text(m.frame.data))
        self.name.setText(m.name)
        self.every.setText(str(m.milliseconds))

    def tick(self, now):
        try:
            for frame in due_messages(self.messages, now):
                self.session.send_can(frame)
        except NotAllowed as error:  # disconnected, or sending was switched off
            self.stop_all()
            show_problem(f"Repeating stopped. {error}")

    # The list is kept in a small file, so it is still there next time. Repeat is always off then.
    def save(self):
        path = saved_list_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([{
            "name": m.name, "port": m.frame.port, "id": m.frame.id, "extended": m.frame.extended,
            "fd": m.frame.fd, "data": m.frame.data.hex(), "milliseconds": m.milliseconds,
        } for m in self.messages], indent=2))

    def load(self):
        try:
            for item in json.loads(saved_list_path().read_text()):
                frame = CanFrame(item["id"], bytes.fromhex(item["data"]), item["extended"],
                                 item["fd"], item["fd"], port=item["port"])
                check_frame(frame)
                self.messages.append(RepeatedMessage(item["name"], frame, item["milliseconds"]))
        except (OSError, ValueError, KeyError, TypeError):
            pass  # no list yet, or a damaged one
        self.show_messages()
