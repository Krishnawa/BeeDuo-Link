"""explain.py: gives each CAN message a name and a meaning in plain words.

It asks j1939.py, canopen.py and uds.py, depending on the message. It also joins the
pieces of long messages, so the full meaning appears next to the last piece.
"""

import time
from dataclasses import dataclass, field

from . import canopen, j1939, uds
from .frames import CanFrame
from .isotp import IsoTp

PROTOCOLS = ["Automatic", "J1939", "CANopen", "Plain CAN"]


@dataclass
class Explained:
    name: str = ""
    meaning: str = ""
    whole: j1939.Message | None = None          # the complete J1939 message, if this was one
    values: list = field(default_factory=list)  # OBD-II values: [(name, number, unit)]


def is_diagnostic(frame):
    """Car diagnostics use 7DF and 7E0-7EF, or 18DAxxxx and 18DBxxxx."""
    if frame.extended:
        return frame.id >> 16 in (0x18DA, 0x18DB)
    return frame.id == 0x7DF or 0x7E0 <= frame.id <= 0x7EF


class Explainer:
    """Keeps one half-finished long message for each sender on one port."""

    def __init__(self):
        self.protocol = "Automatic"
        self.j1939 = j1939.J1939(address=j1939.NO_ADDRESS)  # listens only, never answers
        self.diagnostic = {}
        self.seen_canopen = False

    def explain(self, frame):
        """Return an Explained for this frame."""
        now = time.monotonic()
        if frame.remote:
            return Explained("Remote request")
        if self.protocol == "Plain CAN":
            return Explained()
        if is_diagnostic(frame):
            return self._diagnostic(frame, now)
        if frame.extended and self.protocol in ("Automatic", "J1939"):
            return self._j1939(frame, now)
        if self._is_canopen(frame):
            found = canopen.explain(frame)
            if found:
                return Explained(*found)
        return Explained()

    def _is_canopen(self, frame):
        """In Automatic, a heartbeat message gives away that this is a CANopen network."""
        if 0x701 <= frame.id <= 0x77F and len(frame.data) == 1 and frame.data[0] in canopen.STATES:
            self.seen_canopen = True
        return self.protocol == "CANopen" or (self.protocol == "Automatic" and self.seen_canopen)

    def _j1939(self, frame, now):
        self.j1939.tick(now)
        whole = self.j1939.feed(frame, now)
        self.j1939.outbox.clear()
        if whole is None:  # one piece of a long message
            pgn, source, destination, priority = j1939.split_id(frame.id)
            piece = j1939.Message(pgn, frame.data, source, destination, priority)
            return Explained(*j1939.explain(piece))
        name, meaning = j1939.explain(whole)
        if len(whole.data) > 8:
            name += " (complete)"
        return Explained(name, meaning, whole)

    def _diagnostic(self, frame, now):
        key = (frame.id, frame.extended)
        if key not in self.diagnostic:
            self.diagnostic[key] = IsoTp(0, frame.id, frame.extended)
        reader = self.diagnostic[key]
        reader.tick(now)
        message = reader.feed(CanFrame(frame.id, frame.data, frame.extended), now)
        reader.outbox.clear()
        if message:
            return Explained("OBD-II / UDS", uds.explain(message), values=uds.read_values(message))
        kind = frame.data[0] >> 4 if frame.data else 0
        return Explained("OBD-II / UDS", {1: "first piece", 2: "next piece", 3: "go on, please"}.get(kind, ""))
