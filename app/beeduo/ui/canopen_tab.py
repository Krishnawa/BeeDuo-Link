"""canopen_tab.py: see CANopen nodes, start and stop them, and change their settings."""

import time

from PySide6.QtWidgets import QVBoxLayout, QWidget

from .. import canopen
from ..frames import hex_text, parse_hex, parse_number
from ..uds import printable
from .simulate_tab import group
from .widgets import button, choice, field, row, set_row, table

# A few settings that almost every CANopen device has
COMMON = {"Device type": (0x1000, 0), "Error register": (0x1001, 0), "Device name": (0x1008, 0),
          "Heartbeat time (ms)": (0x1017, 0), "Maker number": (0x1018, 1)}


class CanopenTab(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.client = canopen.SdoClient(5)
        self.nodes = {}  # node number -> [state, time last heard, last emergency]
        self.waiting = False
        self.port = choice(["A", "B"])
        self.port.setCurrentText("B")
        self.port.currentIndexChanged.connect(self.nodes.clear)
        self.node = field("5", width=45)
        self.command = choice(list(canopen.COMMANDS))
        self.entry = choice(list(COMMON) + ["Another entry"])
        self.entry.currentTextChanged.connect(self.entry_chosen)
        self.index = field("1000", width=60)
        self.sub = field("0", width=40)
        self.value = field(hint="New value in hex, smallest byte first. 100 is 64 00 00 00")
        self.node_table = table(["Node", "State", "Last heard", "Last emergency"])
        self.results = table(["Node", "Entry", "What", "Value", "As a number", "As text"], stretch=3,
                             widths=[60, 90, 80, 0, 160, 260])
        layout = QVBoxLayout(self)
        layout.addWidget(row("Port", self.port, "Node", self.node, "Command", self.command,
                             button("Send command", self.send_command), None))
        layout.addWidget(row("Setting", self.entry, "Index", self.index, "Sub", self.sub,
                             button("Read", self.read), self.value, button("Write", self.write)))
        layout.addWidget(group("Nodes on the bus", self.node_table))
        layout.addWidget(group("Results", self.results))
        session.on_frame.append(self.frame_arrived)
        session.on_tick.append(self.tick)

    def entry_chosen(self, name):
        if name in COMMON:
            index, sub = COMMON[name]
            self.index.setText(f"{index:X}")
            self.sub.setText(f"{sub:X}")

    def node_number(self, lowest=1):
        text = self.node.text().strip()
        if not text.isdigit() or not lowest <= int(text) <= 127:
            raise ValueError(f"The node must be a number from {lowest} to 127.")
        return int(text)

    def send_command(self):
        frame = canopen.network_command(self.command.currentText(), self.node_number(lowest=0))
        frame.port = self.port.currentText()
        self.session.send_can(frame)

    def start_request(self, what):
        """Shared by read and write. Returns the index and sub-index."""
        self.session.check_can_send(self.port.currentText())
        node = self.node_number()
        index, sub = parse_number(self.index.text(), "Index"), parse_number(self.sub.text(), "Sub")
        if not 0 <= index <= 0xFFFF or not 0 <= sub <= 0xFF:
            raise ValueError("The index goes up to FFFF and the sub-index up to FF.")
        if self.waiting:
            raise ValueError("Wait for the previous answer first.")
        self.client = canopen.SdoClient(node)
        self.what = what
        self.entry_text = f"{index:04X}:{sub:02X}"
        return index, sub

    def read(self):
        index, sub = self.start_request("read")
        self.client.read(index, sub, time.monotonic())
        self.waiting = True

    def write(self):
        value = parse_hex(self.value.text())
        index, sub = self.start_request("written")
        self.client.write(index, sub, value, time.monotonic())
        self.client.new_value = value
        self.waiting = True

    def frame_arrived(self, frame):
        if frame.port != self.port.currentText() or frame.extended or frame.sent:
            return
        self.client.feed(frame, time.monotonic())
        if 0x701 <= frame.id <= 0x77F and len(frame.data) == 1:
            state = canopen.STATES.get(frame.data[0] & 0x7F, "unknown")
            self.nodes.setdefault(frame.id - 0x700, ["", 0, ""])[:2] = [state, time.monotonic()]
        elif 0x81 <= frame.id <= 0xFF and len(frame.data) == 8:
            self.nodes.setdefault(frame.id - 0x80, ["", 0, ""])[1:] = [
                time.monotonic(), canopen.explain(frame)[1]]

    def tick(self, now):
        self.client.tick(now)
        self.session.send_all(self.client.outbox, self.port.currentText())
        if self.waiting and self.client.finished:
            self.waiting = False
            c = self.client
            value = c.value if self.what == "read" else c.new_value
            number = int.from_bytes(value, "little") if 0 < len(value) <= 8 else ""
            cells = ["failed", c.problem, "", ""] if c.problem else [
                self.what, hex_text(value), number, printable(value)]
            set_row(self.results, self.results.rowCount(), [c.node, self.entry_text, *cells])
            self.results.scrollToBottom()

    def refresh(self):
        now = time.monotonic()
        self.node_table.setRowCount(len(self.nodes))
        for number, (node, (state, heard, emergency)) in enumerate(sorted(self.nodes.items())):
            seconds = now - heard
            when = "just now" if seconds < 3 else f"{seconds:.0f} seconds ago"
            set_row(self.node_table, number, [node, state, when, emergency])
