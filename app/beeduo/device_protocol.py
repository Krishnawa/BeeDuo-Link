"""device_protocol.py: the language the app and the BeeDuo-Link device speak.

The same packets are used over USB, Wi-Fi and Bluetooth. The firmware must follow
this file. One packet looks like this:

    BE | type | port | sequence | length (2 bytes) | payload | checksum (2 bytes)

"BE" marks the start. The sequence number goes up by 1 with every packet (after 255
comes 0), so the receiver notices when one is missing. Numbers are little-endian (smallest byte first). The checksum
is CRC-16/CCITT-FALSE over everything between BE and the checksum.

Over USB, each port starts as a plain serial port, so PuTTY and Minicom work. The app
sends HELLO on the first serial port. That switches it to "app mode", where these
packets carry both ports. GOODBYE, or unplugging, switches it back.
"""

import binascii
import struct
from dataclasses import dataclass

from .frames import CanFrame

VERSION = 1
START = 0xBE
MAX_PAYLOAD = 1024

# Packet types
HELLO = 1        # app asks "who are you?", device answers with version and name
SET_PORT = 2     # app sets up a port, device answers with the settings in use
CAN_FRAME = 3    # one CAN message, in either direction
SERIAL_DATA = 4  # UART, RS232 or RS485 bytes, in either direction
STATUS = 5       # device, once a second for each port: see PortStatus below
PROBLEM = 6      # device: a sentence that says what went wrong
GOODBYE = 7      # app is leaving: stop sending and return to plain serial mode
FILTER = 8       # app: only pass on CAN messages that match. Empty means "everything"

MODES = ["Off", "CAN", "CAN FD", "UART", "RS232", "RS485"]
CAN_MODES = ("CAN", "CAN FD")
PARITIES = ["None", "Even", "Odd"]

# Each flag is one bit, so several fit in one byte.
EXTENDED, FD, BRS, REMOTE, SENT = 1, 2, 4, 8, 16
LISTEN_ONLY, TERMINATOR = 1, 2


@dataclass
class PortSettings:
    mode: str = "Off"
    speed: int = 250_000         # bits per second
    data_speed: int = 2_000_000  # CAN FD only: speed of the data part
    listen_only: bool = True     # CAN only: the device cannot disturb the bus
    terminator: bool = False     # the 120 ohm resistor
    parity: str = "None"         # serial only
    stop_bits: int = 1           # serial only
    voltage: float = 1.8         # UART only: signal voltage

    @property
    def is_can(self):
        return self.mode in CAN_MODES


@dataclass
class PortStatus:
    stopped: bool = False   # True if the device disconnected the port to protect itself
    reason: str = ""        # why it stopped, in plain words
    battery: int = 100      # percent
    send_errors: int = 0    # the CAN controller's error counters. Above 127 is serious
    receive_errors: int = 0
    dropped: int = 0        # messages the device had no time to pass on
    voltage_1: float = 0.0  # measured at the port's two signal terminals
    voltage_2: float = 0.0


def build_packet(kind, port="A", payload=b"", sequence=0):
    body = struct.pack("<BBBH", kind, ord(port), sequence & 0xFF, len(payload)) + payload
    return bytes([START]) + body + struct.pack("<H", binascii.crc_hqx(body, 0xFFFF))


class PacketReader:
    """Collects incoming bytes and gives back whole packets.

    Bytes can arrive in pieces of any size, so leftovers wait in the buffer.
    Damaged packets are skipped. "missing" counts packets that never arrived.
    """

    def __init__(self):
        self.buffer = bytearray()
        self.missing = 0
        self.last_sequence = None

    def feed(self, data):
        self.buffer += data
        packets = []
        while True:
            start = self.buffer.find(START)
            if start < 0:
                self.buffer.clear()
                return packets
            del self.buffer[:start]
            if len(self.buffer) < 6:
                return packets
            kind, port, sequence, length = struct.unpack_from("<BBBH", self.buffer, 1)
            if length > MAX_PAYLOAD or port not in b"AB":
                del self.buffer[0]  # not a real start, so look for the next one
                continue
            if len(self.buffer) < length + 8:
                return packets
            body = bytes(self.buffer[1:6 + length])
            (checksum,) = struct.unpack_from("<H", self.buffer, 6 + length)
            if checksum != binascii.crc_hqx(body, 0xFFFF):
                del self.buffer[0]
                continue
            del self.buffer[:length + 8]
            if self.last_sequence is not None:
                self.missing += (sequence - self.last_sequence - 1) % 256
            self.last_sequence = sequence
            packets.append((kind, chr(port), body[5:]))


class PacketWriter:
    """Builds packets and gives each one the next sequence number."""

    def __init__(self):
        self.sequence = 0

    def build(self, kind, port="A", payload=b""):
        packet = build_packet(kind, port, payload, self.sequence)
        self.sequence = (self.sequence + 1) % 256
        return packet


# The pack_ functions below return (type, port, payload), ready for PacketWriter.build().
# The unpack_ functions do the opposite with a received payload.

# --- CAN messages: time in microseconds (8 bytes), ID (4), flags (1), data ---

def pack_can(frame):
    flags = (EXTENDED * frame.extended | FD * frame.fd | BRS * frame.brs
             | REMOTE * frame.remote | SENT * frame.sent)
    head = struct.pack("<QIB", int(frame.time * 1_000_000), frame.id, flags)
    return CAN_FRAME, frame.port, head + frame.data


def unpack_can(port, payload):
    time_us, can_id, flags = struct.unpack_from("<QIB", payload)
    return CanFrame(can_id, payload[13:], bool(flags & EXTENDED), bool(flags & FD),
                    bool(flags & BRS), bool(flags & REMOTE), bool(flags & SENT),
                    port, time_us / 1_000_000)


# --- Serial data: time in microseconds (8 bytes), sent flag (1), data ---

def pack_serial(port, data, sent=False, time=0.0):
    return SERIAL_DATA, port, struct.pack("<QB", int(time * 1_000_000), sent) + data


def unpack_serial(payload):
    time_us, sent = struct.unpack_from("<QB", payload)
    return time_us / 1_000_000, bool(sent), payload[9:]


# --- Port settings ---

SETTINGS_FORMAT = "<BIIBBBH"


def pack_settings(port, s):
    flags = LISTEN_ONLY * s.listen_only | TERMINATOR * s.terminator
    return SET_PORT, port, struct.pack(
        SETTINGS_FORMAT, MODES.index(s.mode), s.speed, s.data_speed, flags,
        PARITIES.index(s.parity), s.stop_bits, round(s.voltage * 1000))


def unpack_settings(payload):
    mode, speed, data_speed, flags, parity, stop_bits, millivolts = struct.unpack(
        SETTINGS_FORMAT, payload)
    return PortSettings(MODES[mode], speed, data_speed, bool(flags & LISTEN_ONLY),
                        bool(flags & TERMINATOR), PARITIES[parity], stop_bits,
                        millivolts / 1000)


# --- Port status. The reason, as text, comes last ---

STATUS_FORMAT = "<BBBBIhh"


def pack_status(port, s):
    return STATUS, port, struct.pack(
        STATUS_FORMAT, s.stopped, s.battery, min(s.send_errors, 255), min(s.receive_errors, 255),
        s.dropped, round(s.voltage_1 * 100), round(s.voltage_2 * 100)) + s.reason.encode()


def unpack_status(payload):
    stopped, battery, send, receive, dropped, v1, v2 = struct.unpack_from(STATUS_FORMAT, payload)
    reason = payload[struct.calcsize(STATUS_FORMAT):].decode("utf-8", "replace")
    return PortStatus(bool(stopped), reason, battery, send, receive, dropped, v1 / 100, v2 / 100)


# --- Filters: a list of (ID, mask, extended). Mask bits that are 1 must match ---

def pack_filters(port, filters):
    return FILTER, port, b"".join(struct.pack("<IIB", *item) for item in filters)


def unpack_filters(payload):
    return [struct.unpack_from("<IIB", payload, i) for i in range(0, len(payload) - 8, 9)]


def matches(frame, filters):
    return not filters or any(frame.extended == bool(extended) and frame.id & mask == can_id & mask
                              for can_id, mask, extended in filters)
