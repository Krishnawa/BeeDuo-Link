"""window.py: the main window. It creates the tabs and hands every message to them."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QPlainTextEdit, QTabWidget, QVBoxLayout, QWidget

from .. import links
from ..explain import Explainer
from ..frames import CanFrame
from ..j1939 import Message
from ..session import Session
from ..signals import SignalDatabase
from .canopen_tab import CanopenTab
from .connect_bar import ConnectBar
from .dashboard_tab import DashboardTab
from .diagnostics_tab import DiagnosticsTab
from .j1939_tab import J1939Tab
from .logic_tab import LogicTab
from .scripts_tab import ScriptsTab
from .send_tab import SendTab
from .serial_tab import SerialTab
from .signals_tab import SignalsTab
from .simulate_tab import SimulateTab
from .trace_tab import TraceTab
from .widgets import Banner, button

NOTICES = Path(__file__).parent.parent / "NOTICES.txt"

STYLE = """
QWidget#window { background: palette(window); }
QLabel#title { font-weight: bold; }
QLabel#banner { background: #ffe08a; color: #1c1a14; padding: 8px; border-radius: 4px; }
QPushButton#main { background: #ffc42e; color: #1c1a14; font-weight: bold; padding: 5px 18px;
                   border: 1px solid #b98500; border-radius: 4px; }
"""


@dataclass
class Entry:
    """A CAN message together with its explanation."""
    frame: CanFrame
    name: str
    meaning: str
    signals: list
    whole: Message | None = None  # the complete J1939 message, if this was one


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("BeeDuo-Link Analyzer")
        self.setStyleSheet(STYLE)
        self.resize(1280, 800)
        self.session = Session()
        self.database = SignalDatabase()
        self.explainers = {"A": Explainer(), "B": Explainer()}
        banner = Banner()
        self.bar = ConnectBar(self.session)
        for name, port_row in self.bar.ports.items():
            port_row.protocol.currentTextChanged.connect(
                lambda text, e=self.explainers[name]: setattr(e, "protocol", text))

        self.trace = TraceTab(self.session, self.explain_recording, self.show_bits)
        self.signals = SignalsTab(self.database)
        self.dashboard = DashboardTab()
        self.logic = LogicTab(self.session)
        self.j1939 = J1939Tab(self.session)
        self.canopen = CanopenTab(self.session)
        self.diagnostics = DiagnosticsTab(self.session)
        self.send = SendTab(self.session)
        self.simulate = SimulateTab(self.session)
        self.scripts = ScriptsTab(self.session)
        self.serial_a = SerialTab(self.session, "A")
        self.serial_b = SerialTab(self.session, "B")
        self.tabs = QTabWidget()
        for title, tab in [("Trace", self.trace), ("Dashboard", self.dashboard),
                           ("Graphs", self.signals), ("Logic", self.logic), ("Send", self.send),
                           ("J1939", self.j1939), ("CANopen", self.canopen),
                           ("OBD-II / UDS", self.diagnostics), ("Simulate", self.simulate),
                           ("Scripts", self.scripts),
                           ("Serial A", self.serial_a), ("Serial B", self.serial_b)]:
            self.tabs.addTab(tab, title)
        self.tabs.setCornerWidget(button("About", self.show_about))
        layout = QVBoxLayout(self)
        layout.addWidget(self.bar)
        layout.addWidget(banner)
        layout.addWidget(self.tabs, 1)

        self.session.on_frame.append(self.frame_arrived)
        self.session.on_change.append(self.connection_changed)
        self.timers = []
        self.every(10, self.session.poll)   # handle what came in
        self.every(100, self.refresh)       # update the screen
        self.every(50, self.refresh_graphs)  # more often, so the graphs move smoothly
        self.every(1000, self.each_second)

    def every(self, milliseconds, function):
        timer = QTimer(self)
        timer.timeout.connect(function)
        timer.start(milliseconds)
        self.timers.append(timer)

    def make_entry(self, frame, explainers):
        found = explainers[frame.port].explain(frame)
        name, meaning = found.name, found.meaning
        name_in_file, signals = self.database.read(frame, found.whole)
        signals = signals or found.values
        if name_in_file:
            name = name_in_file
            meaning = ", ".join(f"{n} = {v:.5g} {u}" if isinstance(v, float) else f"{n} = {v} {u}"
                                for n, v, u in signals)
        return Entry(frame, name, meaning, signals, found.whole)

    def frame_arrived(self, frame):
        entry = self.make_entry(frame, self.explainers)
        self.bar.ports[frame.port].count(frame)
        self.trace.add(entry)
        self.logic.add(entry)
        self.dashboard.add(entry)
        self.scripts.add(entry)
        if entry.signals:
            self.signals.add(entry)

    def explain_recording(self, frames):
        """Explain messages from a file, and show them on the Graphs and Logic tabs too."""
        explainers = {"A": Explainer(), "B": Explainer()}
        for name, explainer in explainers.items():
            explainer.protocol = self.explainers[name].protocol
        entries = [self.make_entry(frame, explainers) for frame in frames]
        self.signals.show_recording([e for e in entries if e.signals])
        self.logic.show_recording(entries)
        return entries

    def show_bits(self, entry):
        """A double-click on the Trace tab brings you to the bits of that message."""
        self.logic.show_frame(entry)
        self.tabs.setCurrentWidget(self.logic)

    def connection_changed(self, event):
        if isinstance(event, links.Connected):  # the device's clock starts at 0 again
            self.signals.clear()
            self.logic.clear()
            self.dashboard.clear()

    def refresh(self):
        for tab in (self.trace, self.serial_a, self.serial_b):
            tab.refresh()  # these must keep up even while you look at another tab
        for tab in (self.j1939, self.canopen):
            if tab.isVisible():
                tab.refresh()

    def refresh_graphs(self):
        for tab in (self.dashboard, self.signals, self.logic):
            if tab.isVisible():
                tab.refresh()

    def each_second(self):
        for port_row in self.bar.ports.values():
            port_row.show_load()

    def show_about(self):
        """Who made the app, its licence, and the libraries inside it."""
        about = QDialog(self)
        about.setWindowTitle("About BeeDuo-Link Analyzer")
        about.resize(760, 560)
        text = QPlainTextEdit(NOTICES.read_text(encoding="utf-8"), readOnly=True)
        QVBoxLayout(about).addWidget(text)
        about.open()

    def closeEvent(self, event):
        self.scripts.close_script()
        self.session.disconnect()
        event.accept()
