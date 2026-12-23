"""nodes.py: pretend devices for simulation.

Each one behaves like a real device on a CAN bus. They are used in two places: inside the
simulated BeeDuo-Link, and on the Simulate tab, where they can stand in for a missing
device on a real bus.

Every device has feed() for messages it hears, tick() to do things on time, and an outbox.
"""

import math
import struct

from . import canopen
from .frames import CanFrame
from .isotp import IsoTp
from .j1939 import ADDRESS_CLAIM, EVERYONE, J1939, REQUEST, build_id


class Timer:
    """True once every so many seconds."""

    def __init__(self, seconds):
        self.seconds = seconds
        self.next = None

    def due(self, now):
        if self.next is None or now - self.next > self.seconds * 5:
            self.next = now  # first time, or we were paused: do not try to catch up
        if now < self.next:
            return False
        self.next += self.seconds
        return True


class TruckEngine:
    """A J1939 truck engine at address 00, with one active fault."""

    title = "Truck engine (J1939)"

    def __init__(self):
        self.stack = J1939(address=0x00, name=0x0000_0000_0060_0001)
        self.stack.claimed = True
        self.outbox = self.stack.outbox
        self.timers = {61444: Timer(0.05), 65265: Timer(0.1), 65262: Timer(1),
                       65263: Timer(0.5), 65271: Timer(1), 65276: Timer(1),
                       65226: Timer(1)}
        # Two faults: coolant sensor voltage high, and oil pressure low.
        self.faults = b"\x04\xFF" + bytes([110, 0, 3, 5]) + bytes([100, 0, 1, 2])
        self.waiting = []  # messages to send: (PGN, data, to, priority)
        self.now = 0.0

    def message(self, pgn):
        """Build the data bytes for one message number, or None if we do not have it."""
        speed = 1200 + 500 * math.sin(self.now / 3)
        if pgn == 61444:
            return struct.pack("<BBBHBBB", 0xFF, 0xFF, 165, round(speed / 0.125), 0xFF, 0xFF, 0xFF)
        if pgn == 65265:
            return struct.pack("<BHBBBBB", 0xFF, round(speed / 25 * 256), *[0xFF] * 5)
        if pgn == 65262:
            return bytes([round(85 + 6 * math.sin(self.now / 8)) + 40]) + b"\xFF" * 7
        if pgn == 65263:
            return b"\xFF" * 3 + bytes([100]) + b"\xFF" * 4
        if pgn == 65271:
            return b"\xFF" * 4 + struct.pack("<H", round(27.6 / 0.05)) + b"\xFF\xFF"
        if pgn == 65276:
            return b"\xFF" + bytes([round(64 / 0.4)]) + b"\xFF" * 6
        if pgn == 65253:
            return struct.pack("<I", round(1234.5 / 0.05)) + b"\xFF" * 4
        if pgn == 65226:
            return self.faults
        if pgn == 65260:
            return b"BEEDU0SIMTRUCK001*"
        if pgn == 65259:
            return b"BEEDUO*SIM-ENGINE*0001*"
        return None

    def feed(self, frame, now):
        self.now = now
        message = self.stack.feed(frame, now)
        if message is None or message.destination not in (0x00, EVERYONE):
            return
        if message.pgn == REQUEST and len(message.data) >= 3:
            wanted = int.from_bytes(message.data[:3], "little")
            data = self.message(wanted)
            if wanted == ADDRESS_CLAIM:
                return  # the stack answers this one by itself
            if wanted == 65235:  # clear the active faults
                self.faults = b"\x00\xFF\x00\x00\x00\x00\xFF\xFF"
            if data:
                # A long answer goes straight to whoever asked. A short one goes to everyone.
                to = message.source if len(data) > 8 and message.destination == 0x00 else EVERYONE
                self.waiting.append((wanted, data, to, 6))
            elif message.destination == 0x00:
                yes = wanted == 65235
                reply = bytes([0 if yes else 1, 0xFF, 0xFF, 0xFF, message.source]) + message.data[:3]
                self.outbox.append(CanFrame(build_id(0xE800, 0x00, EVERYONE), reply, True))

    def tick(self, now):
        self.now = now
        self.stack.tick(now)
        for pgn, timer in self.timers.items():
            if timer.due(now):
                self.waiting.append((pgn, self.message(pgn), EVERYONE, 3 if pgn == 61444 else 6))
        # Short messages go out at once. Long ones wait until the previous long one is done.
        still_waiting = []
        for pgn, data, to, priority in self.waiting:
            if len(data) > 8 and (self.stack.sending or self.stack.delayed):
                still_waiting.append((pgn, data, to, priority))
            else:
                self.stack.send(pgn, data, now, to, priority)
        self.waiting = still_waiting


class CanopenMotor:
    """A CANopen motor drive, node 5. Start it and it sends its position."""

    title = "Motor drive (CANopen, node 5)"

    def __init__(self, node=5):
        self.node = node
        self.state = 127
        self.position = 0
        self.server = canopen.SdoServer(node, {
            (0x1000, 0): struct.pack("<I", 0x00020192),
            (0x1001, 0): b"\x00",
            (0x1008, 0): b"BeeDuo simulated motor drive",
            (0x1017, 0): struct.pack("<H", 1000),  # heartbeat time in milliseconds
            (0x1018, 0): b"\x01",
            (0x1018, 1): struct.pack("<I", 0x0BEE),
            (0x6060, 0): b"\x01",
            (0x60FF, 0): struct.pack("<i", 100),   # target speed
        }, read_only=[(0x1000, 0), (0x1001, 0), (0x1008, 0), (0x1018, 0), (0x1018, 1)])
        self.outbox = self.server.outbox
        self.outbox.append(CanFrame(0x700 + node, b"\x00"))  # "I just started"
        self.heartbeat = Timer(1.0)
        self.report = Timer(0.1)

    def feed(self, frame, now):
        if frame.extended or frame.remote:
            return
        if frame.id == 0 and len(frame.data) == 2 and frame.data[1] in (0, self.node):
            command = frame.data[0]
            self.state = {1: 5, 2: 4, 128: 127}.get(command, self.state)
            if command in (129, 130):
                self.state = 127
                self.outbox.append(CanFrame(0x700 + self.node, b"\x00"))
        elif self.state != 4:
            self.server.feed(frame)

    def tick(self, now):
        milliseconds = int.from_bytes(self.server.entries[(0x1017, 0)][:2], "little")
        self.heartbeat.seconds = max(milliseconds, 10) / 1000
        if milliseconds and self.heartbeat.due(now):
            self.outbox.append(CanFrame(0x700 + self.node, bytes([self.state])))
        if self.state == 5 and self.report.due(now):
            speed = int.from_bytes(self.server.entries[(0x60FF, 0)][:4], "little", signed=True)
            self.position = (self.position + speed) % 1_000_000
            self.outbox.append(CanFrame(0x180 + self.node, struct.pack("<iHH", self.position, 0x27, 0)))


class CarComputer:
    """A car engine computer that answers OBD-II and UDS on 7E0 / 7E8."""

    title = "Car computer (OBD-II and UDS)"

    def __init__(self):
        self.link = IsoTp(0x7E8, 0x7E0)
        self.outbox = self.link.outbox
        self.faults = [(0x03, 0x01, 0x00), (0x01, 0x17, 0x00)]  # P0301 and P0117
        self.data = {0xF190: b"BEEDU0SIMCAR00001", 0xF18C: b"SN-000123", 0x0100: b"\x12\x34"}
        self.session = 1
        self.now = 0.0

    def feed(self, frame, now):
        self.now = now
        to_everyone = frame.id == 0x7DF and not frame.extended
        if to_everyone:  # treat it as if it was sent to us
            frame = CanFrame(0x7E0, frame.data)
        request = self.link.feed(frame, now)
        if request and not self.link.to_send:
            answer = self.answer(request)
            if to_everyone and answer[0] == 0x7F:
                return  # stay quiet instead of refusing a question to everyone
            self.link.send(answer, now)

    def tick(self, now):
        self.now = now
        self.link.tick(now)

    def answer(self, request):
        service, rest = request[0], request[1:]
        good = bytes([service + 0x40]) if service < 0xBF else b""

        def refuse(reason):
            return bytes([0x7F, service, reason])

        if service == 0x01 and rest:
            values = {0x00: b"\x18\x1A\x80\x01", 0x04: b"\x50", 0x05: bytes([85 + 40]),
                      0x0C: struct.pack(">H", round(4 * (1500 + 700 * math.sin(self.now / 3)))),
                      0x0D: bytes([round(60 + 25 * math.sin(self.now / 5))]), 0x0F: bytes([25 + 40]),
                      0x11: b"\x33", 0x20: b"\x00\x02\x00\x01", 0x2F: b"\xA0",
                      0x40: b"\x40\x00\x00\x00", 0x42: struct.pack(">H", 13_800)}
            return good + rest[:1] + values[rest[0]] if rest[0] in values else refuse(0x12)
        if service == 0x03:
            return good + bytes([len(self.faults)]) + b"".join(bytes(f[:2]) for f in self.faults)
        if service in (0x04, 0x14):
            self.faults = []
            return good
        if service == 0x09 and rest[:1] == b"\x02":
            return good + b"\x02\x01" + self.data[0xF190]
        if service == 0x10 and rest and rest[0] & 0x7F in (1, 2, 3):
            self.session = rest[0] & 0x7F
            return good + bytes([self.session]) + b"\x00\x32\x01\xF4"
        if service == 0x3E:
            return good + rest[:1]
        if service == 0x19 and rest[:1] == b"\x02":
            return good + b"\x02\xFF" + b"".join(bytes(f) + b"\x09" for f in self.faults)
        if service == 0x22 and len(rest) >= 2:
            value = self.data.get(rest[0] << 8 | rest[1])
            return good + rest[:2] + value if value is not None else refuse(0x31)
        if service == 0x2E and len(rest) >= 3:
            if self.session != 3:
                return refuse(0x7F)
            self.data[rest[0] << 8 | rest[1]] = rest[2:]
            return good + rest[:2]
        return refuse(0x11)


ALL_NODES = [TruckEngine, CanopenMotor, CarComputer]
