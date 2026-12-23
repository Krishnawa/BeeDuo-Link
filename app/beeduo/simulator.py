"""simulator.py: a pretend BeeDuo-Link, so the app works before the hardware exists.

It speaks the exact same packets as the real device will (see device_protocol.py).

It can also run as a separate program and pretend to be a device on Wi-Fi:
    python -m beeduo.simulator
"""

import socket
import time
from dataclasses import replace

from . import device_protocol as dp
from . import modbus
from .frames import frame_bits
from .nodes import CanopenMotor, CarComputer, Timer, TruckEngine

WIFI_PORT = 3333
NAME = "BeeDuo-Link simulator"


class SimulatedCanBus:
    """What is connected to one port: some pretend devices that all share one speed."""

    def __init__(self, speed, nodes):
        self.speed = speed
        self.nodes = nodes
        self.free_at = 0.0  # when the previous message is over

    def give_time(self, frame, now):
        """Only one message fits on the wire at a time, so later ones must wait their turn."""
        frame.time = max(now, self.free_at)
        self.free_at = frame.time + frame_bits(frame) / self.speed

    def run(self, now, from_app):
        """Let every device hear every message. Returns what the devices sent."""
        heard = []
        waiting = [(None, frame) for frame in from_app]
        for node in self.nodes:
            node.tick(now)
        while True:
            for node in self.nodes:
                waiting += [(node, frame) for frame in node.outbox]
                node.outbox.clear()
            if not waiting:
                return heard
            sender, frame = waiting.pop(0)
            if sender:
                heard.append(frame)
            for node in self.nodes:
                if node is not sender:
                    node.feed(frame, now)


class SimulatedSerial:
    """UART and RS232: a sensor that sends text. RS485: a Modbus device, address 1."""

    def __init__(self):
        self.timer = Timer(1.0)
        self.registers = [215, 480, 1013, 0, 0, 0, 0, 0]
        self.count = 0
        self.buffer = b""

    def run(self, mode, now, from_app):
        if mode == "RS485":
            self.buffer = (self.buffer + from_app)[-256:]
            if len(self.buffer) >= 8 and modbus.is_valid(self.buffer[-8:]):
                request, self.buffer = self.buffer[-8:], b""
                return self.modbus_reply(request)
            return b""
        reply = b"You said: " + from_app + b"\r\n" if from_app.strip() else b""
        if self.timer.due(now):
            self.count += 1
            reply += f"temperature={21 + self.count % 5 / 10:.1f} count={self.count}\r\n".encode()
        return reply

    def modbus_reply(self, request):
        device, function = request[0], request[1]
        register, value = int.from_bytes(request[2:4], "big"), int.from_bytes(request[4:6], "big")
        if device != 1:
            return b""
        last = register + (value if function == 3 else 1)
        if function not in (3, 6):
            body = bytes([1, function | 0x80, 1])
        elif last > len(self.registers) or (function == 3 and value == 0):
            body = bytes([1, function | 0x80, 2])
        elif function == 3:
            values = b"".join(v.to_bytes(2, "big") for v in self.registers[register:last])
            body = bytes([1, 3, len(values)]) + values
        else:
            self.registers[register] = value
            body = request[:6]
        return body + modbus.checksum(body)


class SimulatedDevice:
    """Bytes from the app go into receive(). Bytes for the app come out of tick()."""

    def __init__(self):
        self.reader = dp.PacketReader()
        self.writer = dp.PacketWriter()
        self.output = bytearray()
        self.settings = {"A": dp.PortSettings(), "B": dp.PortSettings()}
        self.filters = {"A": [], "B": []}
        self.can = {"A": SimulatedCanBus(250_000, [TruckEngine()]),
                    "B": SimulatedCanBus(500_000, [CanopenMotor(), CarComputer()])}
        self.serial = {"A": SimulatedSerial(), "B": SimulatedSerial()}
        self.can_to_send = {"A": [], "B": []}
        self.serial_to_send = {"A": b"", "B": b""}
        self.errors = {"A": 0, "B": 0}
        self.status_timer = Timer(1.0)
        self.started = None

    def put(self, kind, port="A", payload=b""):
        self.output += self.writer.build(kind, port, payload)

    def receive(self, data):
        for kind, port, payload in self.reader.feed(data):
            if kind == dp.HELLO:
                self.put(dp.HELLO, "A", bytes([dp.VERSION]) + NAME.encode())
            elif kind == dp.GOODBYE:
                self.settings = {"A": dp.PortSettings(), "B": dp.PortSettings()}
            elif kind == dp.SET_PORT:
                self.settings[port] = dp.unpack_settings(payload)
                self.errors[port] = 0
                self.put(*dp.pack_settings(port, self.settings[port]))
            elif kind == dp.FILTER:
                self.filters[port] = dp.unpack_filters(payload)
            elif kind == dp.CAN_FRAME:
                self.send_can(port, dp.unpack_can(port, payload))
            elif kind == dp.SERIAL_DATA:
                if self.settings[port].mode in ("UART", "RS232", "RS485"):
                    self.serial_to_send[port] += dp.unpack_serial(payload)[2]
                else:
                    self.put(dp.PROBLEM, port, b"This port is not in a serial mode.")

    def send_can(self, port, frame):
        settings = self.settings[port]
        if not settings.is_can:
            self.put(dp.PROBLEM, port, b"This port is not in CAN mode.")
        elif settings.listen_only:
            self.put(dp.PROBLEM, port, b"Sending is switched off on this port.")
        elif frame.fd and settings.mode != "CAN FD":
            self.put(dp.PROBLEM, port, b"Choose CAN FD mode to send CAN FD messages.")
        else:
            self.can_to_send[port].append(frame)

    def tick(self, now):
        if self.started is None:
            self.started = now
        device_time = now - self.started
        for port in "AB":
            mode = self.settings[port].mode
            if self.settings[port].is_can:
                self.run_can(port, now, device_time)
            elif mode != "Off":
                sent, self.serial_to_send[port] = self.serial_to_send[port], b""
                if sent:
                    self.put(*dp.pack_serial(port, sent, True, device_time))
                reply = self.serial[port].run(mode, now, sent)
                if reply:
                    self.put(*dp.pack_serial(port, reply, False, device_time))
        if self.status_timer.due(now):
            for port in "AB":
                self.put(*dp.pack_status(port, dp.PortStatus(
                    battery=87, receive_errors=self.errors[port])))
        output, self.output = bytes(self.output), bytearray()
        return output

    def run_can(self, port, now, device_time):
        bus = self.can[port]
        sent, self.can_to_send[port] = self.can_to_send[port], []
        if self.settings[port].speed != bus.speed:
            # Wrong speed: a real CAN chip only sees errors, and nothing gets through.
            self.errors[port] = 128
            return
        for frame in sent:
            frame.sent = True
            bus.give_time(frame, device_time)
            self.put(*dp.pack_can(frame))
        # What we sent is "received" from the point of view of the other devices.
        arriving = [replace(f, sent=False) for f in sent if not f.remote]
        for frame in bus.run(now, arriving):
            frame.port, frame.sent = port, False
            bus.give_time(frame, device_time)
            if dp.matches(frame, self.filters[port]):
                self.put(*dp.pack_can(frame))


def main():
    server = socket.create_server(("127.0.0.1", WIFI_PORT))
    print(f"Pretend device is ready. In the app choose Wi-Fi and type 127.0.0.1:{WIFI_PORT}")
    while True:
        client, _ = server.accept()
        print("App connected")
        device = SimulatedDevice()
        client.settimeout(0.005)
        try:
            while True:
                try:
                    data = client.recv(4096)
                    if not data:
                        break
                    device.receive(data)
                except TimeoutError:
                    pass
                output = device.tick(time.monotonic())
                if output:
                    client.settimeout(5)
                    client.sendall(output)
                    client.settimeout(0.005)
        except OSError:
            pass
        client.close()
        print("App disconnected")


if __name__ == "__main__":
    main()
