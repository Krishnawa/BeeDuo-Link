"""uds.py: the words of car diagnostics, UDS (ISO 14229) and OBD-II (SAE J1979).

A request starts with a service number. A good answer starts with that number + 0x40.
A refusal is 7F, the service number, then a reason. isotp.py carries these messages.
"""

from .frames import hex_text
from .isotp import IsoTp

SERVICES = {
    0x10: "Change session", 0x11: "Restart ECU", 0x14: "Clear fault codes",
    0x19: "Read fault codes", 0x22: "Read data", 0x23: "Read memory",
    0x27: "Security access", 0x28: "Communication control", 0x2E: "Write data",
    0x2F: "Control input/output", 0x31: "Run routine", 0x34: "Request download",
    0x36: "Transfer data", 0x37: "End transfer", 0x3E: "Tester present",
    0x85: "Fault code recording",
    # OBD-II services
    0x01: "OBD live data", 0x02: "OBD freeze frame", 0x03: "OBD stored fault codes",
    0x04: "OBD clear fault codes", 0x07: "OBD pending fault codes",
    0x09: "OBD vehicle information", 0x0A: "OBD permanent fault codes",
}

REFUSALS = {
    0x10: "general reject", 0x11: "service not supported", 0x12: "sub-function not supported",
    0x13: "wrong message length", 0x21: "busy, try again", 0x22: "conditions not correct",
    0x24: "wrong order of requests", 0x31: "value out of range", 0x33: "security access denied",
    0x35: "invalid key", 0x36: "too many attempts", 0x37: "wait before trying again",
    0x72: "programming failed", 0x78: "working on it, please wait",
    0x7E: "sub-function not supported in this session",
    0x7F: "service not supported in this session",
}

# OBD-II live values: number -> (name, unit, bytes used, how to work the value out)
PIDS = {
    0x04: ("Engine load", "%", 1, lambda d: d[0] * 100 / 255),
    0x05: ("Coolant temperature", "°C", 1, lambda d: d[0] - 40),
    0x0B: ("Intake pressure", "kPa", 1, lambda d: d[0]),
    0x0C: ("Engine speed", "rpm", 2, lambda d: (d[0] * 256 + d[1]) / 4),
    0x0D: ("Vehicle speed", "km/h", 1, lambda d: d[0]),
    0x0F: ("Intake air temperature", "°C", 1, lambda d: d[0] - 40),
    0x10: ("Air flow", "g/s", 2, lambda d: (d[0] * 256 + d[1]) / 100),
    0x11: ("Throttle", "%", 1, lambda d: d[0] * 100 / 255),
    0x1F: ("Time since start", "s", 2, lambda d: d[0] * 256 + d[1]),
    0x2F: ("Fuel level", "%", 1, lambda d: d[0] * 100 / 255),
    0x42: ("Control module voltage", "V", 2, lambda d: (d[0] * 256 + d[1]) / 1000),
    0x46: ("Outside temperature", "°C", 1, lambda d: d[0] - 40),
}


def read_values(message):
    """The live value inside an OBD-II answer, as [(name, number, unit)]. Often empty."""
    if len(message) < 3 or message[0] != 0x41 or message[1] not in PIDS:
        return []
    name, unit, size, formula = PIDS[message[1]]
    return [(name, formula(message[2:]), unit)] if len(message) >= 2 + size else []


def fault_code(high, low):
    """Two bytes become a code such as P0301."""
    return f"{'PCBU'[high >> 6]}{high >> 4 & 3}{high & 0x0F:X}{low:02X}"


def printable(data):
    """Return the text inside data, or '' if it is not plain text."""
    data = data.strip(b"\x00")
    return data.decode("ascii") if data and all(32 <= b < 127 for b in data) else ""


def explain(message):
    """Turn one complete UDS or OBD-II message into a sentence."""
    if not message:
        return ""
    service, rest = message[0], message[1:]
    if service == 0x7F and len(rest) >= 2:
        name = SERVICES.get(rest[0], f"Service {rest[0]:02X}")
        return f"{name} refused: {REFUSALS.get(rest[1], f'reason {rest[1]:02X}')}"
    if service in SERVICES:
        text = f"Request: {SERVICES[service]}"
        if service == 0x01 and rest and rest[0] in PIDS:
            text += f", {PIDS[rest[0]][0]}"
        elif service in (0x22, 0x2E) and len(rest) >= 2:
            text += f" {rest[:2].hex().upper()}"
        return text
    name = SERVICES.get(service - 0x40)
    if name is None:
        return hex_text(message)
    return f"{name}: {_answer(service - 0x40, rest)}"


def _answer(service, rest):
    if service == 0x01 and rest and rest[0] in PIDS:
        name, unit, size, formula = PIDS[rest[0]]
        if len(rest) > size:
            return f"{name} = {formula(rest[1:]):.4g} {unit}"
    if service in (0x03, 0x07, 0x0A) and rest:
        # rest[0] is the number of codes, then 2 bytes for each code
        codes = [fault_code(rest[i], rest[i + 1]) for i in range(1, len(rest) - 1, 2)
                 if rest[i] or rest[i + 1]]
        return ", ".join(codes) or "no faults"
    if service == 0x09 and len(rest) > 2:
        return printable(rest[2:]) or hex_text(rest)
    if service == 0x19 and rest and rest[0] == 0x02:
        # after 2 bytes of header: 3 bytes of code and 1 byte of status for each fault
        codes = [f"{fault_code(rest[i], rest[i + 1])}-{rest[i + 2]:02X} (status {rest[i + 3]:02X})"
                 for i in range(2, len(rest) - 3, 4)]
        return ", ".join(codes) or "no faults"
    if service == 0x22 and len(rest) > 2:
        value = rest[2:]
        text = printable(value)
        return f"{rest[:2].hex().upper()} = {hex_text(value)}" + (f'  "{text}"' if text else "")
    return ("done " + hex_text(rest)).strip()


class DiagnosticClient:
    """Asks questions one at a time and waits for each answer.

    Call feed() for every received frame and tick() often. Frames to send appear in outbox.
    """

    def __init__(self, send_id=0x7E0, receive_id=0x7E8, extended=False):
        self.link = IsoTp(send_id, receive_id, extended)
        self.outbox = self.link.outbox
        self.everyone = 0x18DB33F1 if extended else 0x7DF
        self.waiting = []    # questions that are not sent yet
        self.current = None  # the question being answered now

    def ask(self, request, when_done, to_everyone=False):
        """when_done is called with (request, answer, problem). One of the last two is empty."""
        self.waiting.append((request, when_done, to_everyone))

    def _finish(self, answer=b"", problem=""):
        (request, when_done, _), self.current = self.current, None
        when_done(request, answer, problem)

    def feed(self, frame, now):
        message = self.link.feed(frame, now)
        if not message or not self.current:
            return
        service = self.current[0][0]
        if message[:1] == b"\x7F" and len(message) >= 3:
            if message[1] != service:
                return
            if message[2] == 0x78:  # "working on it, please wait"
                self.deadline = now + 5
                return
        elif message[0] != service + 0x40:
            return  # the answer to an older question
        self._finish(answer=message)

    def tick(self, now):
        self.link.tick(now)
        if self.current:
            if self.link.problem:
                problem, self.link.problem = self.link.problem, ""
                self._finish(problem=problem)
            elif now > self.deadline and not self.link.to_send and not self.link.expected_length:
                self._finish(problem="No answer.")
        if not self.current and self.waiting:
            self.current = self.waiting.pop(0)
            request, _, to_everyone = self.current
            self.deadline = now + 1.5
            try:
                self.link.send(request, now, self.everyone if to_everyone else None)
            except ValueError as error:
                self._finish(problem=str(error))
