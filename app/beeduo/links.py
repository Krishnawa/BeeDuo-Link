"""links.py: the different ways to reach a device.

Every link works the same way for the rest of the app: start(), stop(), send_can(),
send_serial(), set_port(), set_filters(), and a queue called "events" with what came in.
Each link does its waiting in a background thread, so the window never freezes.
"""

import asyncio
import queue
import socket
import threading
import time
from dataclasses import dataclass, replace

import serial
import serial.tools.list_ports

from . import device_protocol as dp
from .frames import CanFrame
from .simulator import WIFI_PORT, SimulatedDevice

# Bluetooth LE has no serial port. This "Nordic UART Service" is the usual replacement.
BLE_SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"
BLE_WRITE = "6e400002-b5a3-f393-e0a9-e50e24dcca9e"
BLE_NOTIFY = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"


# --- What can appear in the events queue (besides CanFrame) ---

@dataclass
class SerialData:
    port: str
    data: bytes
    sent: bool
    time: float


@dataclass
class Connected:
    name: str


@dataclass
class Closed:
    reason: str = ""  # empty when the user disconnected


@dataclass
class Problem:
    text: str


@dataclass
class SettingsChanged:
    port: str
    settings: dp.PortSettings


@dataclass
class StatusChanged:
    port: str
    status: dp.PortStatus


class Link:
    """The parts that every link shares."""

    ports = "AB"

    def __init__(self):
        self.events = queue.SimpleQueue()
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._thread, daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopping.set()
        if self.thread.is_alive():
            self.thread.join(timeout=3)

    def _thread(self):
        reason = ""
        try:
            self.run()
        except Exception as error:  # any failure ends the connection, with its reason shown
            reason = str(error) or type(error).__name__
        self.events.put(Closed(reason))

    def run(self):
        """Connect, then keep reading until self.stopping is set."""
        raise NotImplementedError

    def set_filters(self, port, filters):
        """Only a BeeDuo-Link can filter by itself. Other links ignore this."""


class PacketLink(Link):
    """A link to a BeeDuo-Link. Children only need to move bytes."""

    def __init__(self):
        super().__init__()
        self.reader = dp.PacketReader()
        self.writer = dp.PacketWriter()
        self.outgoing = queue.SimpleQueue()
        self.connected = False

    # The app calls these. The bytes wait in a queue until the thread sends them.
    def put(self, kind, port="A", payload=b""):
        self.outgoing.put((kind, port, payload))

    def send_can(self, frame):
        self.put(*dp.pack_can(frame))

    def send_serial(self, port, data):
        for i in range(0, len(data), 512):
            self.put(*dp.pack_serial(port, data[i:i + 512]))

    def set_port(self, port, settings):
        self.put(*dp.pack_settings(port, settings))

    def set_filters(self, port, filters):
        self.put(*dp.pack_filters(port, filters))

    # The thread uses these.
    def next_bytes(self):
        """Everything that is waiting to be sent, as one piece."""
        data = b""
        while len(data) < 4096:
            try:
                data += self.writer.build(*self.outgoing.get_nowait())
            except queue.Empty:
                break
        return data

    def say_hello(self):
        self.put(dp.HELLO, "A", bytes([dp.VERSION]))
        self.hello_deadline = time.monotonic() + 4

    def check_hello(self):
        if not self.connected and time.monotonic() > self.hello_deadline:
            raise ConnectionError("Something is there, but it did not answer like a BeeDuo-Link.")

    def received(self, data):
        for kind, port, payload in self.reader.feed(data):
            if kind == dp.HELLO and payload and not self.connected:
                if payload[0] != dp.VERSION:
                    raise ConnectionError("The device and the app have different versions. Update both.")
                self.connected = True
                self.events.put(Connected(payload[1:].decode("utf-8", "replace")))
            elif not self.connected:
                continue
            elif kind == dp.CAN_FRAME:
                self.events.put(dp.unpack_can(port, payload))
            elif kind == dp.SERIAL_DATA:
                moment, sent, content = dp.unpack_serial(payload)
                self.events.put(SerialData(port, content, sent, moment))
            elif kind == dp.SET_PORT:
                self.events.put(SettingsChanged(port, dp.unpack_settings(payload)))
            elif kind == dp.STATUS:
                self.events.put(StatusChanged(port, dp.unpack_status(payload)))
            elif kind == dp.PROBLEM:
                self.events.put(Problem(f"Port {port}: {payload.decode('utf-8', 'replace')}"))

    def exchange(self, read, write):
        """The main loop of every BeeDuo-Link connection."""
        self.say_hello()
        while not self.stopping.is_set():
            data = self.next_bytes()
            if data:
                write(data)
            self.received(read())
            self.check_hello()
        write(self.next_bytes() + self.writer.build(dp.GOODBYE))


class SimulatedLink(PacketLink):
    def run(self):
        device = SimulatedDevice()

        def read():
            time.sleep(0.005)
            return device.tick(time.monotonic())

        self.exchange(read, device.receive)


class UsbLink(PacketLink):
    def __init__(self, port_name):
        super().__init__()
        self.port_name = port_name

    def run(self):
        with serial.serial_for_url(self.port_name, 115200, timeout=0.005, write_timeout=2) as port:
            self.exchange(lambda: port.read(max(1, port.in_waiting)), port.write)


class WifiLink(PacketLink):
    def __init__(self, address):
        super().__init__()
        host, _, port = address.strip().partition(":")
        self.host = host
        self.port = int(port or WIFI_PORT)

    def run(self):
        with socket.create_connection((self.host, self.port), timeout=5) as connection:
            connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

            def read():
                connection.settimeout(0.005)
                try:
                    data = connection.recv(65536)
                except TimeoutError:
                    return b""
                if not data:
                    raise ConnectionError("The device closed the connection.")
                return data

            def write(data):
                connection.settimeout(5)
                connection.sendall(data)

            self.exchange(read, write)


class BluetoothLink(PacketLink):
    def __init__(self, address):
        super().__init__()
        self.address = address

    def run(self):
        asyncio.run(self.talk())

    async def talk(self):
        from bleak import BleakClient  # loaded only when Bluetooth is used

        incoming = queue.SimpleQueue()
        async with BleakClient(self.address) as client:
            await client.start_notify(BLE_NOTIFY, lambda _, data: incoming.put(bytes(data)))
            writer = client.services.get_characteristic(BLE_WRITE)
            size = writer.max_write_without_response_size

            async def write(data):
                for i in range(0, len(data), size):  # Bluetooth sends small pieces
                    await client.write_gatt_char(writer, data[i:i + size], response=False)

            self.say_hello()
            while not self.stopping.is_set():
                await write(self.next_bytes())
                while not incoming.empty():
                    self.received(incoming.get())
                self.check_hello()
                if not client.is_connected:
                    raise ConnectionError("The Bluetooth connection was lost.")
                await asyncio.sleep(0.01)
            await write(self.next_bytes() + self.writer.build(dp.GOODBYE))


class OtherCanAdapter(Link):
    """CAN adapters from other makers, through the free python-can library.

    interface is python-can's name for the maker, such as "vector", "pcan" or "slcan".
    """

    ports = "A"

    def __init__(self, interface, channel):
        super().__init__()
        self.interface = interface
        self.channel = int(channel) if channel.isdigit() else channel
        self.outgoing = queue.SimpleQueue()
        self.settings = None
        self.new_settings = queue.SimpleQueue()

    def set_port(self, port, settings):
        self.new_settings.put(settings)

    def send_can(self, frame):
        self.outgoing.put(frame)

    def send_serial(self, port, data):
        self.events.put(Problem("This adapter has no serial port."))

    def open_bus(self):
        import can

        s = self.settings
        options = {"interface": self.interface, "channel": self.channel, "bitrate": s.speed}
        if self.interface == "vector":
            options["app_name"] = None  # use the channel number as Windows lists it
        if self.interface == "socketcan":
            del options["bitrate"]  # Linux sets the speed outside the app, with "ip link"
        if s.mode == "CAN FD":
            if self.interface in ("pcan", "slcan"):
                del options["bitrate"]
                options["timing"] = can.BitTimingFd.from_sample_point(
                    80_000_000, s.speed, 80.0, s.data_speed, 75.0)
            else:
                options.update(fd=True, data_bitrate=s.data_speed)
        try:
            return can.Bus(**options, listen_only=s.listen_only)
        except (TypeError, NotImplementedError, can.CanInterfaceNotImplementedError):
            self.events.put(Problem("This adapter cannot switch to listen-only. The app sends "
                                    "nothing, but the adapter still acknowledges messages."))
            return can.Bus(**options)

    def run(self):
        import can

        self.events.put(Connected(f"{self.interface} adapter"))
        bus = None
        try:
            while not self.stopping.is_set():
                if not self.new_settings.empty():
                    self.settings = self.new_settings.get()
                    if bus:
                        bus.shutdown()
                        bus = None
                    if self.settings.is_can:
                        bus = self.open_bus()
                    elif self.settings.mode != "Off":
                        self.events.put(Problem("This adapter only does CAN."))
                        self.settings = replace(self.settings, mode="Off")
                    self.events.put(SettingsChanged("A", self.settings))
                if bus is None:
                    time.sleep(0.02)
                    continue
                while not self.outgoing.empty():
                    frame = self.outgoing.get()
                    try:
                        bus.send(to_python_can(frame), timeout=0.2)
                    except (can.CanError, ValueError) as error:
                        self.events.put(Problem(f"Not sent: {error}"))
                        continue
                    self.events.put(replace(frame, sent=True, port="A", time=time.time()))
                message = bus.recv(0.005)
                if message and message.is_error_frame:
                    self.events.put(Problem("The CAN bus reports errors. Check the speed and wiring."))
                elif message and message.is_rx:
                    self.events.put(from_python_can(message))
        finally:
            if bus:
                bus.shutdown()


def to_python_can(frame):
    import can

    return can.Message(arbitration_id=frame.id, data=frame.data, is_extended_id=frame.extended,
                       is_fd=frame.fd, bitrate_switch=frame.brs, is_remote_frame=frame.remote,
                       is_rx=not frame.sent, timestamp=frame.time,
                       channel=0 if frame.port == "A" else 1, check=True)


def from_python_can(m, port="A"):
    return CanFrame(m.arbitration_id, bytes(m.data or b""), m.is_extended_id, m.is_fd,
                    m.bitrate_switch, m.is_remote_frame, not m.is_rx, port, m.timestamp)


class PlainSerialLink(Link):
    """Any ordinary COM port, such as a USB-to-RS485, RS232 or UART adapter."""

    ports = "A"

    def __init__(self, port_name):
        super().__init__()
        self.port_name = port_name
        self.outgoing = queue.SimpleQueue()
        self.new_settings = queue.SimpleQueue()

    def set_port(self, port, settings):
        self.new_settings.put(settings)

    def send_serial(self, port, data):
        self.outgoing.put(data)

    def send_can(self, frame):
        self.events.put(Problem("This adapter has no CAN port."))

    def run(self):
        is_on = False
        with serial.serial_for_url(self.port_name, 115200, timeout=0.01, write_timeout=2) as port:
            self.events.put(Connected(self.port_name))
            while not self.stopping.is_set():
                if not self.new_settings.empty():
                    settings = self.new_settings.get()
                    if settings.is_can:
                        self.events.put(Problem("This adapter only does UART, RS232 and RS485."))
                        settings = replace(settings, mode="Off")
                    is_on = settings.mode != "Off"
                    port.baudrate = settings.speed
                    port.parity = settings.parity[0]  # "N", "E" or "O"
                    port.stopbits = settings.stop_bits
                    self.events.put(SettingsChanged("A", settings))
                while not self.outgoing.empty():
                    data = self.outgoing.get()
                    port.write(data)
                    self.events.put(SerialData("A", data, True, time.time()))
                data = port.read(max(1, port.in_waiting))
                if data and is_on:
                    self.events.put(SerialData("A", data, False, time.time()))


# --- Finding devices ---

def list_serial_ports():
    """[(name, description)] for every USB or COM port on this computer."""
    return [(p.device, p.description) for p in serial.tools.list_ports.comports()]


def find_bluetooth_devices(seconds=5):
    """[(address, name)] for every BeeDuo-Link in Bluetooth range."""
    from bleak import BleakScanner

    async def scan():
        found = await BleakScanner.discover(seconds, service_uuids=[BLE_SERVICE])
        return [(d.address, d.name or d.address) for d in found]

    return asyncio.run(scan())
