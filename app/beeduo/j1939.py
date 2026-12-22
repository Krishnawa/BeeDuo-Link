"""j1939.py: SAE J1939, the language of trucks, buses, tractors and generators.

J1939 packs four things into the 29-bit CAN ID: a priority, a message number (PGN),
who the message is for, and who sent it. Messages above 8 bytes are cut into pieces.
"""

from dataclasses import dataclass

from .frames import CanFrame

EVERYONE = 0xFF
NO_ADDRESS = 0xFE

# Message numbers that J1939 itself uses
ACKNOWLEDGE, REQUEST, ADDRESS_CLAIM = 0xE800, 0xEA00, 0xEE00
PIECE_CONTROL, PIECE_DATA = 0xEC00, 0xEB00  # used to carry long messages

PGN_NAMES = {
    0: "TSC1: torque/speed control", ACKNOWLEDGE: "Acknowledge", REQUEST: "Request",
    PIECE_DATA: "Long message, data", PIECE_CONTROL: "Long message, control",
    ADDRESS_CLAIM: "Address claimed", 0xEF00: "Proprietary A",
    61441: "EBC1: brakes", 61442: "ETC1: transmission", 61443: "EEC2: pedal and load",
    61444: "EEC1: engine speed", 61445: "ETC2: gear", 65226: "DM1: active faults",
    65227: "DM2: earlier faults", 65228: "DM3: clear earlier faults",
    65235: "DM11: clear active faults", 65242: "Software identification",
    65253: "Engine hours", 65257: "Fuel used", 65259: "Component identification",
    65260: "Vehicle identification (VIN)", 65262: "ET1: engine temperature",
    65263: "EFL/P1: oil pressure", 65265: "CCVS1: vehicle speed", 65266: "LFE1: fuel rate",
    65269: "AMB: outside conditions", 65270: "IC1: intake", 65271: "VEP1: electrical",
    65276: "Dash display: fuel level",
}

# Values inside common messages: (name, unit, first byte, number of bytes, scale, offset)
SIGNALS = {
    61443: [("Accelerator pedal", "%", 1, 1, 0.4, 0), ("Engine load", "%", 2, 1, 1, 0)],
    61444: [("Engine torque", "%", 2, 1, 1, -125), ("Engine speed", "rpm", 3, 2, 0.125, 0)],
    65253: [("Engine hours", "h", 0, 4, 0.05, 0)],
    65262: [("Coolant temperature", "°C", 0, 1, 1, -40)],
    65263: [("Oil pressure", "kPa", 3, 1, 4, 0)],
    65265: [("Vehicle speed", "km/h", 1, 2, 1 / 256, 0)],
    65266: [("Fuel rate", "L/h", 0, 2, 0.05, 0)],
    65269: [("Air pressure", "kPa", 0, 1, 0.5, 0), ("Outside temperature", "°C", 3, 2, 0.03125, -273)],
    65271: [("Battery voltage", "V", 4, 2, 0.05, 0)],
    65276: [("Fuel level", "%", 1, 1, 0.4, 0)],
}

FAULT_TYPES = {
    0: "too high, severe", 1: "too low, severe", 2: "erratic data", 3: "voltage too high",
    4: "voltage too low", 5: "current too low or open circuit",
    6: "current too high or shorted to ground", 7: "mechanical problem",
    8: "abnormal frequency", 9: "abnormal update rate", 10: "abnormal rate of change",
    11: "cause not known", 12: "bad device", 13: "out of calibration", 14: "special instructions",
    15: "too high, mild", 16: "too high, moderate", 17: "too low, mild", 18: "too low, moderate",
    19: "network data error", 31: "condition exists",
}


@dataclass
class Message:
    pgn: int
    data: bytes
    source: int
    destination: int = EVERYONE
    priority: int = 6


def build_id(pgn, source, destination=EVERYONE, priority=6):
    """Pack the four parts into a 29-bit CAN ID."""
    if not 0 <= pgn <= 0x3FFFF:
        raise ValueError("The PGN must be between 0 and 262143.")
    if pgn >> 8 & 0xFF < 240:  # these messages are for one device, so add its address
        pgn = pgn & 0x3FF00 | destination
    return priority << 26 | pgn << 8 | source


def split_id(can_id):
    """The opposite of build_id: returns (pgn, source, destination, priority)."""
    pgn = can_id >> 8 & 0x3FFFF
    destination = EVERYONE
    if pgn >> 8 & 0xFF < 240:
        destination = pgn & 0xFF
        pgn &= 0x3FF00
    return pgn, can_id & 0xFF, destination, can_id >> 26 & 7


def read_signals(pgn, data):
    """Return [(name, value, unit)]. Values the sender marks "not available" are left out."""
    found = []
    for name, unit, start, size, scale, offset in SIGNALS.get(pgn, []):
        part = data[start:start + size]
        if len(part) == size and part[-1] < 0xFB:  # FB and above mean "no valid value"
            found.append((name, int.from_bytes(part, "little") * scale + offset, unit))
    return found


def read_faults(data):
    """Read DM1 or DM2. Returns [(spn, fault type number, times it happened)]."""
    faults = []
    for i in range(2, len(data) - 3, 4):
        spn = data[i] | data[i + 1] << 8 | (data[i + 2] & 0xE0) << 11
        if spn not in (0, 0x7FFFF):
            faults.append((spn, data[i + 2] & 0x1F, data[i + 3] & 0x7F))
    return faults


def explain(message):
    """Return (name, meaning) for one complete J1939 message."""
    pgn, data = message.pgn, message.data
    name = PGN_NAMES.get(pgn, f"PGN {pgn}")
    if 0xFF00 <= pgn <= 0xFFFF:
        name = f"Proprietary B {pgn}"
    route = f"from {message.source:02X}"
    if message.destination != EVERYONE:
        route += f" to {message.destination:02X}"
    meaning = ", ".join(f"{n} = {v:.5g} {u}" for n, v, u in read_signals(pgn, data))
    if pgn == REQUEST and len(data) >= 3:
        wanted = int.from_bytes(data[:3], "little")
        meaning = "please send " + PGN_NAMES.get(wanted, f"PGN {wanted}")
    elif pgn == ACKNOWLEDGE and len(data) >= 8:
        words = {0: "accepted", 1: "refused", 2: "access denied", 3: "busy"}
        meaning = f"{words.get(data[0], '?')}: PGN {int.from_bytes(data[5:8], 'little')}"
    elif pgn in (65226, 65227):
        faults = [f"SPN {s} {FAULT_TYPES.get(f, f'type {f}')} (x{n})" for s, f, n in read_faults(data)]
        meaning = "; ".join(faults) or "no faults"
    elif pgn in (65242, 65259, 65260):
        meaning = data.decode("ascii", "replace").strip("*\x00 ")
    elif pgn == ADDRESS_CLAIM and len(data) == 8:
        number = int.from_bytes(data, "little")
        meaning = f"maker {number >> 21 & 0x7FF}, function {number >> 40 & 0xFF}"
    elif pgn == PIECE_CONTROL and len(data) == 8:
        words = {16: "wants to send", 17: "ready for", 19: "received all of",
                 32: "broadcasts", 255: "cancelled"}
        meaning = f"{words.get(data[0], '?')} PGN {int.from_bytes(data[5:8], 'little')}"
    elif pgn == PIECE_DATA and data:
        meaning = f"piece {data[0]}"
    return name, f"{route}: {meaning}" if meaning else route


class J1939:
    """Sends and receives complete J1939 messages, including long ones.

    Call feed() for every frame and tick() often. Frames to send appear in outbox.
    """

    def __init__(self, address=0xF9, name=0x0000_8100_0000_0001):
        self.address = address  # F9 is the usual address of a service tool
        self.name = name        # a 64-bit number that identifies us when claiming an address
        self.claimed = False
        self.outbox = []
        self.problem = ""
        self.receiving = {}     # (source, destination) -> long message being collected
        self.sending = None     # long message being sent
        self.delayed = []       # (time, frame) for broadcasts, which need pauses

    def _frame(self, pgn, data, destination=EVERYONE, priority=7):
        return CanFrame(build_id(pgn, self.address, destination, priority), bytes(data), True)

    def send(self, pgn, data, now, destination=EVERYONE, priority=6):
        """Send one message of up to 1785 bytes."""
        can_id = build_id(pgn, self.address, destination, priority)
        if len(data) <= 8:
            self.outbox.append(CanFrame(can_id, bytes(data), True))
            return
        if len(data) > 1785:
            raise ValueError("A J1939 message can hold at most 1785 bytes.")
        if self.sending or self.delayed:
            raise ValueError("The previous long message is still being sent.")
        count = (len(data) + 6) // 7
        pieces = [self._frame(PIECE_DATA, bytes([i + 1]) + data[i * 7:i * 7 + 7].ljust(7, b"\xff"),
                              destination) for i in range(count)]
        size_and_pgn = len(data).to_bytes(2, "little") + bytes([count, 0xFF]) + pgn.to_bytes(3, "little")
        self.problem = ""
        if destination == EVERYONE:
            self.outbox.append(self._frame(PIECE_CONTROL, b"\x20" + size_and_pgn))
            self.delayed = [(now + 0.05 * (i + 1), piece) for i, piece in enumerate(pieces)]
        else:
            self.outbox.append(self._frame(PIECE_CONTROL, b"\x10" + size_and_pgn, destination))
            self.sending = {"to": destination, "pgn": pgn, "pieces": pieces, "deadline": now + 1.25}

    def request(self, pgn, now, destination=EVERYONE):
        """Ask for a message."""
        self.send(REQUEST, pgn.to_bytes(3, "little"), now, destination)

    def claim_address(self):
        """Tell the network that we use our address."""
        self.claimed = True
        self.outbox.append(self._frame(ADDRESS_CLAIM, self.name.to_bytes(8, "little"), priority=6))

    def feed(self, frame, now):
        """Look at one frame. Returns a Message when one is complete, else None."""
        if not frame.extended or frame.remote:
            return None
        pgn, source, destination, priority = split_id(frame.id)
        data = frame.data
        if pgn == PIECE_CONTROL and len(data) == 8:
            self._control(data, source, destination, frame.sent, now)
        elif pgn == PIECE_DATA and len(data) == 8:
            return self._piece(data, source, destination, now)
        elif pgn not in (PIECE_CONTROL, PIECE_DATA):
            if not frame.sent:
                self._look_after_address(pgn, source, destination, data)
            return Message(pgn, data, source, destination, priority)
        return None

    def _look_after_address(self, pgn, source, destination, data):
        if not self.claimed:
            return
        asked = pgn == REQUEST and data[:3] == ADDRESS_CLAIM.to_bytes(3, "little")
        if asked and destination in (self.address, EVERYONE):
            self.claim_address()
        elif pgn == ADDRESS_CLAIM and source == self.address:
            if self.name < int.from_bytes(data, "little"):
                self.claim_address()  # the lower number wins, so we keep it
            else:
                self.claimed = False
                self.problem = f"Another device owns address {self.address:02X}. Choose a different one."
                self.outbox.append(CanFrame(build_id(ADDRESS_CLAIM, NO_ADDRESS),
                                            self.name.to_bytes(8, "little"), True))

    def _control(self, data, source, destination, sent, now):
        kind, pgn = data[0], int.from_bytes(data[5:8], "little")
        key = (source, destination)
        for_us = destination == self.address and not sent
        if kind in (16, 32):  # a long message is starting
            size, count = int.from_bytes(data[1:3], "little"), data[3]
            if not 9 <= size <= 1785 or count != (size + 6) // 7:
                return
            self.receiving[key] = {"pgn": pgn, "size": size, "count": count, "data": bytearray(),
                                   "next": 1, "deadline": now + 1.25,
                                   "answer": kind == 16 and for_us}
            if self.receiving[key]["answer"]:
                self.outbox.append(self._frame(
                    PIECE_CONTROL, bytes([17, count, 1, 0xFF, 0xFF]) + data[5:8], source))
        elif kind == 17 and self._sending_to(source, pgn, for_us):  # "send me these pieces"
            how_many, first = data[1], data[2]
            if how_many:
                self.outbox += self.sending["pieces"][max(first, 1) - 1:first - 1 + how_many]
            self.sending["deadline"] = now + 1.25
        elif kind == 19 and self._sending_to(source, pgn, for_us):  # "I have it all"
            self.sending = None
        elif kind == 255:
            self.receiving.pop(key, None)
            self.receiving.pop((destination, source), None)
            if self._sending_to(source, pgn, for_us):
                self.sending = None
                self.problem = "The other device cancelled the long message."

    def _sending_to(self, address, pgn, for_us):
        return for_us and self.sending and (self.sending["to"], self.sending["pgn"]) == (address, pgn)

    def _piece(self, data, source, destination, now):
        key = (source, destination)
        long = self.receiving.get(key)
        if long is None:
            return None
        if data[0] != long["next"]:
            if data[0] < long["next"]:
                return None  # a repeat of a piece we already have
            del self.receiving[key]
            self.problem = "A piece of a long J1939 message was lost."
            if long["answer"]:
                self._cancel(source, long["pgn"], 7)
            return None
        long["data"] += data[1:]
        long["next"] += 1
        long["deadline"] = now + 1.25
        if long["next"] <= long["count"]:
            return None
        del self.receiving[key]
        if long["answer"]:
            self.outbox.append(self._frame(
                PIECE_CONTROL, bytes([19]) + long["size"].to_bytes(2, "little")
                + bytes([long["count"], 0xFF]) + long["pgn"].to_bytes(3, "little"), source))
        return Message(long["pgn"], bytes(long["data"][:long["size"]]), source, destination)

    def _cancel(self, address, pgn, reason):
        self.outbox.append(self._frame(
            PIECE_CONTROL, bytes([255, reason, 0xFF, 0xFF, 0xFF]) + pgn.to_bytes(3, "little"), address))

    def tick(self, now):
        while self.delayed and self.delayed[0][0] <= now:
            self.outbox.append(self.delayed.pop(0)[1])
        if self.sending and now > self.sending["deadline"]:
            self._cancel(self.sending["to"], self.sending["pgn"], 3)
            self.sending = None
            self.problem = "The other device did not answer the long message."
        for key, long in list(self.receiving.items()):
            if now > long["deadline"]:
                del self.receiving[key]
