"""connect_bar.py: the top of the window, where you connect and set up both ports."""

import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QLabel, QVBoxLayout, QWidget

from .. import links
from ..device_protocol import MODES, PARITIES, PortSettings
from ..explain import PROTOCOLS
from ..frames import frame_bits
from ..simulator import WIFI_PORT
from .widgets import button, choice, guarded, row, show_problem

SIMULATED, USB, WIFI, BLUETOOTH = "Simulated device", "USB", "Wi-Fi", "Bluetooth"
OTHER_CAN, OTHER_SERIAL = "Other CAN adapter", "Other serial adapter"

# Name shown, python-can's name, an example channel, and a hint
ADAPTERS = [
    ("Vector (VN1610 and others)", "vector", "0"), ("PEAK PCAN", "pcan", "PCAN_USBBUS1"),
    ("Kvaser", "kvaser", "0"), ("CANable (slcan)", "slcan", "COM3"),
    ("Linux SocketCAN", "socketcan", "can0"),
]
CAN_SPEEDS = ["250000", "500000", "125000", "1000000", "100000", "83333", "50000", "20000", "10000"]
SERIAL_SPEEDS = ["115200", "9600", "19200", "38400", "57600", "230400", "460800", "4800", "2400"]


class ConnectBar(QWidget):
    bluetooth_found = Signal(list, str)  # brings the search result back from its thread

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.kind = choice([SIMULATED, USB, WIFI, BLUETOOTH, OTHER_CAN, OTHER_SERIAL])
        self.adapter = choice([name for name, _, _ in ADAPTERS])
        self.target = choice([], width=260)
        self.target.setEditable(True)
        self.find = button("Search", self.search)
        self.connect_button = button("Connect", self.connect_or_disconnect)
        self.connect_button.setObjectName("main")
        self.state = QLabel("Not connected")
        self.ports = {name: PortRow(session, name) for name in "AB"}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(row("Connect with", self.kind, self.adapter, self.target, self.find,
                             self.connect_button, self.state, None))
        for port_row in self.ports.values():
            layout.addWidget(port_row)

        self.kind.currentTextChanged.connect(self.kind_changed)
        self.adapter.currentIndexChanged.connect(self.kind_changed)
        self.bluetooth_found.connect(self.show_bluetooth)
        session.on_change.append(self.changed)
        self.kind_changed()
        self.changed(None)

    def kind_changed(self, *_):
        kind = self.kind.currentText()
        self.adapter.setVisible(kind == OTHER_CAN)
        self.target.setVisible(kind != SIMULATED)
        self.find.setVisible(kind in (USB, BLUETOOTH, OTHER_SERIAL))
        self.target.clear()
        if kind == WIFI:
            self.target.addItem(f"192.168.4.1:{WIFI_PORT}")
        elif kind == OTHER_CAN:
            self.target.addItem(ADAPTERS[self.adapter.currentIndex()][2])
        elif kind in (USB, OTHER_SERIAL):
            self.search()

    def search(self):
        if self.kind.currentText() == BLUETOOTH:
            self.find.setEnabled(False)
            self.state.setText("Searching for 5 seconds…")
            threading.Thread(target=self.search_bluetooth, daemon=True).start()
            return
        self.target.clear()
        for name, description in links.list_serial_ports():
            self.target.addItem(f"{name}  {description}", name)

    def search_bluetooth(self):
        try:
            self.bluetooth_found.emit(links.find_bluetooth_devices(), "")
        except Exception as error:  # no radio, radio off, no permission...
            self.bluetooth_found.emit([], str(error))

    def show_bluetooth(self, devices, problem):
        self.find.setEnabled(True)
        self.state.setText("Not connected")
        if self.kind.currentText() != BLUETOOTH:
            return
        self.target.clear()
        for address, name in devices:
            self.target.addItem(f"{name}  {address}", address)
        if problem:
            show_problem(f"Bluetooth search failed: {problem}")
        elif not devices:
            show_problem("No BeeDuo-Link found. Is it on and close by?")

    def chosen_target(self):
        """The address behind the chosen line, or whatever the user typed."""
        text = self.target.currentText().strip()
        index = self.target.findText(text)
        return (self.target.itemData(index) if index >= 0 else None) or text

    def connect_or_disconnect(self):
        if self.session.link:
            self.session.disconnect()
            return
        kind, target = self.kind.currentText(), self.chosen_target()
        if kind != SIMULATED and not target:
            raise ValueError("Choose or type what to connect to first.")
        if kind == SIMULATED:
            link = links.SimulatedLink()
        elif kind == USB:
            link = links.UsbLink(target)
        elif kind == WIFI:
            link = links.WifiLink(target)
        elif kind == BLUETOOTH:
            link = links.BluetoothLink(target)
        elif kind == OTHER_CAN:
            link = links.OtherCanAdapter(ADAPTERS[self.adapter.currentIndex()][1], target)
        else:
            link = links.PlainSerialLink(target)
        self.session.connect(link)
        self.state.setText("Connecting…")
        self.connect_button.setText("Disconnect")

    def changed(self, event):
        """Something about the connection changed."""
        connected = self.session.connected
        if isinstance(event, links.Connected):
            self.state.setText(f"Connected to {event.name}")
            if isinstance(self.session.link, links.SimulatedLink):  # start with something to see
                self.session.set_port("A", PortSettings("CAN", 250_000))
                self.session.set_port("B", PortSettings("CAN", 500_000))
        elif isinstance(event, links.Closed):
            self.state.setText("Not connected")
            if event.reason:
                show_problem(f"Disconnected: {event.reason}")
        elif isinstance(event, links.Problem):
            show_problem(event.text)
        self.connect_button.setText("Disconnect" if self.session.link else "Connect")
        for widget in (self.kind, self.adapter, self.target):
            widget.setEnabled(self.session.link is None)
        for name, port_row in self.ports.items():
            port_row.setEnabled(connected and name in self.session.link.ports)
            port_row.changed(event)


class PortRow(QWidget):
    """The settings of one port. Only the boxes that fit the chosen mode are shown."""

    def __init__(self, session, name):
        super().__init__()
        self.session, self.name = session, name
        self.bits = self.frames = 0
        self.mode = choice(MODES)
        self.speed = choice(CAN_SPEEDS)
        self.speed.setEditable(True)
        self.data_speed = choice(["2000000", "4000000", "5000000", "8000000", "1000000"])
        self.parity = choice(PARITIES)
        self.stop_bits = choice(["1", "2"])
        self.voltage = choice(["1.8", "1.2", "2.5", "3.3", "5.0"])
        self.terminator = QCheckBox("120 Ω terminator")
        self.apply = button("Apply", self.apply_settings)
        self.sending = QCheckBox("Allow sending")
        self.sending.setToolTip("Off: the device only listens, so it cannot disturb the bus.\n"
                                "On: messages you send can move real machinery.")
        self.sending.clicked.connect(guarded(self.sending_clicked))
        self.protocol = choice(PROTOCOLS)
        self.protocol.setToolTip("How the Trace tab explains the messages.")
        self.info = QLabel()

        parts = [("Mode", self.mode), ("Speed", self.speed), ("Data speed", self.data_speed),
                 ("Parity", self.parity), ("Stop bits", self.stop_bits), ("Volts", self.voltage)]
        self.boxes = {label: row(label, widget) for label, widget in parts}
        self.explain_box = row("Explain as", self.protocol)
        title = QLabel(f"Port {name}")
        title.setObjectName("title")
        layout = row(title, *self.boxes.values(), self.terminator, self.apply, self.sending,
                     self.explain_box, self.info, None)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(layout)
        self.mode.currentTextChanged.connect(self.mode_changed)
        self.mode_changed()

    def mode_changed(self, *_):
        mode = self.mode.currentText()
        is_can, is_serial = mode in ("CAN", "CAN FD"), mode in ("UART", "RS232", "RS485")
        speeds = SERIAL_SPEEDS if is_serial else CAN_SPEEDS
        if self.speed.itemText(0) != speeds[0]:
            self.speed.clear()
            self.speed.addItems(speeds)
        self.boxes["Speed"].setVisible(is_can or is_serial)
        self.boxes["Data speed"].setVisible(mode == "CAN FD")
        self.boxes["Parity"].setVisible(is_serial)
        self.boxes["Stop bits"].setVisible(is_serial)
        self.boxes["Volts"].setVisible(mode == "UART")
        self.terminator.setVisible(is_can or mode == "RS485")
        self.sending.setVisible(is_can or is_serial)
        self.explain_box.setVisible(is_can)

    def apply_settings(self):
        try:
            speed, data_speed = int(self.speed.currentText()), int(self.data_speed.currentText())
        except ValueError:
            raise ValueError("The speed must be a whole number, such as 250000.") from None
        limit = 1_000_000 if self.mode.currentText() in ("CAN", "CAN FD") else 5_000_000
        if not 300 <= speed <= limit:
            raise ValueError(f"The speed must be between 300 and {limit}.")
        self.session.set_port(self.name, PortSettings(
            self.mode.currentText(), speed, data_speed, True, self.terminator.isChecked(),
            self.parity.currentText(), int(self.stop_bits.currentText()),
            float(self.voltage.currentText())))

    def sending_clicked(self):
        try:
            self.session.allow_sending(self.name, self.sending.isChecked())
        finally:
            self.sending.setChecked(self.session.sending_on[self.name])

    def changed(self, event):
        self.sending.setChecked(self.session.sending_on[self.name])
        if isinstance(event, links.Closed):
            self.info.clear()
        if getattr(event, "port", None) != self.name:
            return
        if isinstance(event, links.SettingsChanged):
            s = event.settings
            self.mode.setCurrentText(s.mode)
            self.speed.setCurrentText(str(s.speed))
            self.terminator.setChecked(s.terminator)
        elif isinstance(event, links.StatusChanged):
            s = event.status
            if s.stopped:
                show_problem(f"Port {self.name} stopped to protect itself: {s.reason}")
            elif max(s.send_errors, s.receive_errors) > 127:
                show_problem(f"Port {self.name} sees only errors. The speed is probably wrong, "
                             "or a wire is loose.")

    def count(self, frame):
        self.frames += 1
        self.bits += frame_bits(frame)

    def show_load(self):
        """Called once a second."""
        settings = self.session.settings[self.name]
        if settings.is_can:
            load = min(100, 100 * self.bits / settings.speed)
            extra = "about " if settings.mode == "CAN FD" else ""
            self.info.setText(f"{self.frames} messages/s, {extra}{load:.0f}% busy")
        else:
            self.info.clear()
        self.frames = self.bits = 0
