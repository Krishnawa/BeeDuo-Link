"""canopen.py: CANopen (CiA 301), used in factory machines, lifts and medical devices.

Every device has a node number from 1 to 127. The 11-bit CAN ID says what kind of
message it is and which node it belongs to. Settings live in a numbered list inside each
node, and are read and written with "SDO" messages.
"""

import struct

from .frames import CanFrame, hex_text

STATES = {0: "starting up", 4: "stopped", 5: "operational", 127: "pre-operational"}
COMMANDS = {"Start": 1, "Stop": 2, "Pre-operational": 128, "Restart node": 129,
            "Restart communication": 130}

# (start of the ID range, name). The node number is added to the start.
KINDS = {0x180: "PDO 1 from", 0x200: "PDO 1 to", 0x280: "PDO 2 from", 0x300: "PDO 2 to",
         0x380: "PDO 3 from", 0x400: "PDO 3 to", 0x480: "PDO 4 from", 0x500: "PDO 4 to",
         0x580: "SDO reply from", 0x600: "SDO request to", 0x700: "Heartbeat from"}

REFUSALS = {
    0x05030000: "wrong toggle bit", 0x05040000: "timed out", 0x05040001: "unknown command",
    0x06010000: "access not supported", 0x06010001: "this value can only be written",
    0x06010002: "this value can only be read", 0x06020000: "this entry does not exist",
    0x06040041: "cannot be put in a PDO", 0x06060000: "hardware error",
    0x06070010: "wrong data length", 0x06070012: "data too long", 0x06070013: "data too short",
    0x06090011: "this sub-entry does not exist", 0x06090030: "value out of range",
    0x06090031: "value too high", 0x06090032: "value too low", 0x08000000: "general error",
    0x08000020: "cannot be stored", 0x08000022: "not possible in the current state",
}


def network_command(command, node):
    """Start, stop or restart a node. Node 0 means every node."""
    return CanFrame(0, bytes([COMMANDS[command], node]))


def explain(frame):
    """Return (name, meaning) for a CANopen frame, or None if it is not one."""
    if frame.extended or frame.remote:
        return None
    can_id, data = frame.id, frame.data
    if can_id == 0 and len(data) == 2:
        words = {number: name for name, number in COMMANDS.items()}
        return "Network command", f"{words.get(data[0], '?')}: {f'node {data[1]}' if data[1] else 'all nodes'}"
    if can_id == 0x80:
        return "Sync", ""
    if can_id == 0x100:
        return "Time", ""
    if 0x81 <= can_id <= 0xFF and len(data) == 8:
        code = data[0] | data[1] << 8
        return f"Emergency from node {can_id - 0x80}", f"error {code:04X}" if code else "error cleared"
    node = can_id & 0x7F
    kind = KINDS.get(can_id - node)
    if kind is None or node == 0:
        return None
    meaning = ""
    if can_id >= 0x700 and data:
        meaning = STATES.get(data[0] & 0x7F, "unknown state")
    elif 0x580 <= can_id < 0x680 and len(data) == 8:
        meaning = _explain_sdo(data, can_id < 0x600)
    return f"{kind} node {node}", meaning


def _explain_sdo(data, is_reply):
    step = data[0] >> 5
    entry = f"{data[2]:02X}{data[1]:02X}:{data[3]:02X}"
    if step == 4:
        code = int.from_bytes(data[4:], "little")
        return f"{entry} refused: {REFUSALS.get(code, f'{code:08X}')}"
    if is_reply and step == 2:
        return f"{entry} = {hex_text(_short_value(data))}" if data[0] & 2 else f"{entry} long value follows"
    if is_reply and step == 3:
        return f"{entry} written"
    if not is_reply and step == 2:
        return f"read {entry}"
    if not is_reply and step == 1:
        return f"write {entry}" + (f" = {hex_text(_short_value(data))}" if data[0] & 2 else "")
    return "part of a long value"


def _short_value(data):
    """Up to 4 bytes fit straight into the message. Two bits say how many are unused."""
    unused = data[0] >> 2 & 3 if data[0] & 1 else 0
    return data[4:8 - unused]


class SdoClient:
    """Reads and writes the settings of one node.

    Call read() or write(), then feed() every frame and tick() often.
    When finished is True, look at value and problem.
    """

    def __init__(self, node):
        self.node = node
        self.outbox = []
        self.finished = True
        self.value = b""
        self.problem = ""

    def _begin(self, index, sub, now):
        if not self.finished:
            raise ValueError("The previous request is still running.")
        self.entry = struct.pack("<HB", index, sub)
        self.finished, self.problem, self.value = False, "", b""
        self.toggle = 0
        self.deadline = now + 1.0

    def _put(self, data):
        self.outbox.append(CanFrame(0x600 + self.node, bytes(data).ljust(8, b"\x00")))

    def read(self, index, sub, now):
        self._begin(index, sub, now)
        self.job = "read"
        self._put(b"\x40" + self.entry)

    def write(self, index, sub, value, now):
        if not value:
            raise ValueError("Enter the value to write.")
        self._begin(index, sub, now)
        self.job = "write"
        if len(value) <= 4:
            self.rest = b""
            self._put(bytes([0x23 | (4 - len(value)) << 2]) + self.entry + value)
        else:
            self.rest = value
            self._put(b"\x21" + self.entry + len(value).to_bytes(4, "little"))

    def _finish(self, problem=""):
        self.finished, self.problem = True, problem

    def _cancel(self, code):
        self._put(b"\x80" + self.entry + code.to_bytes(4, "little"))
        self._finish(REFUSALS[code])

    def feed(self, frame, now):
        if (self.finished or frame.sent or frame.extended
                or frame.id != 0x580 + self.node or len(frame.data) != 8):
            return
        data = frame.data
        step = data[0] >> 5
        starts = step in (2, 3) if self.job == "read" else step == 3
        if (step == 4 or (starts and step != 0)) and data[1:4] != self.entry:
            return  # an answer to somebody else's request
        self.deadline = now + 1.0
        if step == 4:
            code = int.from_bytes(data[4:], "little")
            self._finish(REFUSALS.get(code, f"error {code:08X}"))
        elif self.job == "read" and step == 2:
            if data[0] & 2:
                self.value = _short_value(data)
                self._finish()
            else:
                self._put([0x60])  # long value: ask for the first piece
        elif self.job == "read" and step == 0:
            if data[0] >> 4 & 1 != self.toggle:
                self._cancel(0x05030000)
                return
            self.value += data[1:8 - (data[0] >> 1 & 7)]
            self.toggle ^= 1
            if data[0] & 1:
                self._finish()
            else:
                self._put([0x60 | self.toggle << 4])
        elif self.job == "write" and step in (1, 3):
            if step == 1:
                if data[0] >> 4 & 1 != self.toggle:
                    self._cancel(0x05030000)
                    return
                self.toggle ^= 1
            if not self.rest:
                self._finish()
                return
            piece, self.rest = self.rest[:7], self.rest[7:]
            self._put(bytes([self.toggle << 4 | (7 - len(piece)) << 1 | (not self.rest)]) + piece)
        else:
            self._cancel(0x05040001)

    def tick(self, now):
        if not self.finished and now > self.deadline:
            self._cancel(0x05040000)
            self.problem = "The node did not answer."


class SdoServer:
    """The other side: answers SDO requests. The simulated node uses it."""

    def __init__(self, node, entries, read_only=()):
        self.node = node
        self.entries = entries      # {(index, sub): bytes}
        self.read_only = read_only  # entries that refuse to be written
        self.outbox = []
        self.job = None

    def _put(self, data):
        self.outbox.append(CanFrame(0x580 + self.node, bytes(data).ljust(8, b"\x00")))

    def _refuse(self, entry, code):
        self.job = None
        self._put(b"\x80" + entry + code.to_bytes(4, "little"))

    def feed(self, frame):
        if frame.extended or frame.id != 0x600 + self.node or len(frame.data) != 8:
            return
        data = frame.data
        step, entry = data[0] >> 5, data[1:4]
        key = (data[1] | data[2] << 8, data[3])
        if step in (1, 2) and key not in self.entries:
            missing_index = not any(index == key[0] for index, _ in self.entries)
            self._refuse(entry, 0x06020000 if missing_index else 0x06090011)
        elif step == 2:  # read
            value = self.entries[key]
            if len(value) <= 4:
                self._put(bytes([0x43 | (4 - len(value)) << 2]) + entry + value)
            else:
                self.job = {"kind": "read", "entry": entry, "rest": value, "toggle": 0}
                self._put(b"\x41" + entry + len(value).to_bytes(4, "little"))
        elif step == 1:  # write
            if key in self.read_only:
                self._refuse(entry, 0x06010002)
                return
            if data[0] & 2:
                self.entries[key] = _short_value(data)
            else:
                self.job = {"kind": "write", "entry": entry, "key": key, "data": b"", "toggle": 0}
            self._put(b"\x60" + entry)
        elif step in (0, 3) and self.job:
            self._long(data, step)
        elif step == 4:
            self.job = None

    def _long(self, data, step):
        job = self.job
        if data[0] >> 4 & 1 != job["toggle"]:
            self._refuse(job["entry"], 0x05030000)
        elif step == 3 and job["kind"] == "read":
            piece, job["rest"] = job["rest"][:7], job["rest"][7:]
            self._put(bytes([job["toggle"] << 4 | (7 - len(piece)) << 1 | (not job["rest"])]) + piece)
            job["toggle"] ^= 1
            if not job["rest"]:
                self.job = None
        elif step == 0 and job["kind"] == "write":
            job["data"] += data[1:8 - (data[0] >> 1 & 7)]
            self._put([0x20 | job["toggle"] << 4])
            job["toggle"] ^= 1
            if data[0] & 1:
                self.entries[job["key"]] = job["data"]
                self.job = None
        else:
            self._refuse(job["entry"], 0x05040001)
