"""simulate_tab.py: pretend devices, automatic replies, and playing back recordings."""

import time

from PySide6.QtWidgets import QCheckBox, QFileDialog, QGroupBox, QLabel, QVBoxLayout, QWidget

from .. import logfile
from ..frames import hex_text, parse_number
from ..nodes import ALL_NODES
from ..session import NotAllowed
from ..simulation import AutoReply, Replay, replies_to
from .send_tab import MessageForm
from .widgets import button, choice, field, guarded, row, set_row, show_problem, table


def group(title, *widgets):
    box = QGroupBox(title)
    layout = QVBoxLayout(box)
    for widget in widgets:
        layout.addWidget(widget)
    return box


class SimulateTab(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.nodes = {}  # checkbox -> (pretend device, port)
        self.rules = []
        self.recording = []
        self.replay = None

        lines = []
        for kind in ALL_NODES:
            tick, port = QCheckBox(kind.title), choice(["A", "B"])
            tick.clicked.connect(guarded(lambda t=tick, k=kind, p=port: self.switch_node(t, k, p)))
            lines.append(row(tick, "on port", port, None))
        note = QLabel("A pretend device stands in for a real one that is missing from your bus.")

        self.trigger = field("7DF", width=90)
        self.trigger_extended = QCheckBox("29-bit ID")
        self.reply = MessageForm()
        self.rule_table = table(["When this arrives", "Port", "Send this ID", "With this data"],
                                widths=[140, 60, 110])

        self.file_name = QLabel("No recording chosen")
        self.repeat = QCheckBox("Repeat")
        layout = QVBoxLayout(self)
        layout.addWidget(group("Pretend devices", note, *lines))
        layout.addWidget(group(
            "Automatic replies",
            row("When ID", self.trigger, self.trigger_extended, "arrives, send:", None),
            self.reply,
            row(button("Add reply", self.add_rule), button("Remove selected", self.remove_rule), None),
            self.rule_table))
        layout.addWidget(group("Play a recording", row(
            button("Choose…", self.choose), self.file_name, self.repeat,
            button("Play", self.play), button("Stop", self.stop_replay), None)))
        session.on_frame.append(self.frame_arrived)
        session.on_tick.append(self.tick)

    # --- Pretend devices ---
    def switch_node(self, tick, kind, port):
        self.nodes.pop(tick, None)
        if tick.isChecked():
            try:
                self.session.check_can_send(port.currentText())
            except NotAllowed:
                tick.setChecked(False)
                raise
            self.nodes[tick] = (kind(), port.currentText())
        port.setEnabled(tick not in self.nodes)

    def stop_nodes(self):
        for tick in self.nodes:
            tick.setChecked(False)
            tick.parentWidget().findChildren(type(self.reply.port))[0].setEnabled(True)
        self.nodes = {}

    # --- Automatic replies ---
    def add_rule(self):
        trigger = parse_number(self.trigger.text(), "The ID")
        self.rules.append(AutoReply(trigger, self.trigger_extended.isChecked(), self.reply.frame()))
        self.show_rules()

    def remove_rule(self):
        for number in sorted({i.row() for i in self.rule_table.selectedIndexes()}, reverse=True):
            del self.rules[number]
        self.show_rules()

    def show_rules(self):
        self.rule_table.setRowCount(len(self.rules))
        for number, r in enumerate(self.rules):
            width = 8 if r.trigger_extended else 3
            set_row(self.rule_table, number, [f"{r.trigger_id:0{width}X}", r.reply.port,
                                              r.reply.id_text(), hex_text(r.reply.data)])

    # --- Recordings ---
    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a recording", "", logfile.OPEN_TYPES)
        if path:
            try:
                self.recording = logfile.load(path)
            except Exception as error:  # a damaged file can fail in many ways
                raise ValueError(f"Could not open this recording: {error}") from None
            self.file_name.setText(f"{path.rsplit('/', 1)[-1]}, {len(self.recording):,} messages")

    def play(self):
        if not self.recording:
            raise ValueError("Choose a recording first.")
        for port in {f.port for f in self.recording}:
            self.session.check_can_send(port)
        self.replay = Replay(self.recording, time.monotonic(), self.repeat.isChecked())

    def stop_replay(self):
        self.replay = None

    # --- Called by the session ---
    def frame_arrived(self, frame):
        for node, port in self.nodes.values():
            if frame.port == port and not frame.sent and not frame.remote:
                node.feed(frame, time.monotonic())
        for reply in replies_to(frame, self.rules):
            if self.session.sending_on[reply.port]:
                try:
                    self.session.send_can(reply)
                except NotAllowed as error:
                    show_problem(str(error))

    def tick(self, now):
        try:
            for node, port in list(self.nodes.values()):
                self.session.check_can_send(port)
                node.tick(now)
                self.session.send_all(node.outbox, port)
            if self.replay:
                for frame in self.replay.due(now):
                    self.session.send_can(frame)
                if self.replay.finished:
                    self.replay = None
        except NotAllowed as error:
            self.stop_nodes()
            self.stop_replay()
            show_problem(f"Simulation stopped. {error}")
