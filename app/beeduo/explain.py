"""explain.py: gives each CAN message a name and a meaning in plain words.

It asks j1939.py, canopen.py and uds.py, depending on the message. It also joins the
pieces of long messages, so the full meaning appears next to the last piece.
"""

import time

from . import canopen, j1939, uds
from .frames import CanFrame
from .isotp import IsoTp

PROTOCOLS = ["Automatic", "J1939", "CANopen", "Plain CAN"]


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
        """Return (name, meaning, whole J1939 message or None)."""
        now = time.monotonic()
        if frame.remote:
            return "Remote request", "", None
        if self.protocol == "Plain CAN":
            return "", "", None
        if is_diagnostic(frame):
            return "OBD-II / UDS", self._diagnostic(frame, now), None
        if frame.extended and self.protocol in ("Automatic", "J1939"):
            return self._j1939(frame, now)
        if self._is_canopen(frame):
            found = canopen.explain(frame)
            if found:
                return *found, None
        return "", "", None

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
            return *j1939.explain(piece), None
        name, meaning = j1939.explain(whole)
        if len(whole.data) > 8:
            name += " (complete)"
        return name, meaning, whole

    def _diagnostic(self, frame, now):
        key = (frame.id, frame.extended)
        if key not in self.diagnostic:
            self.diagnostic[key] = IsoTp(0, frame.id, frame.extended)
        reader = self.diagnostic[key]
        reader.tick(now)
        message = reader.feed(CanFrame(frame.id, frame.data, frame.extended), now)
        reader.outbox.clear()
        if message:
            return uds.explain(message)
        kind = frame.data[0] >> 4 if frame.data else 0
        return {1: "first piece", 2: "next piece", 3: "go on, please"}.get(kind, "")
