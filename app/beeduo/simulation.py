"""simulation.py: sends messages by itself: on repeat, as replies, or from a recording."""

from dataclasses import dataclass, field

from .frames import CanFrame


@dataclass
class RepeatedMessage:
    """One line of the list on the Send tab."""
    name: str
    frame: CanFrame
    milliseconds: int = 100
    on: bool = False
    next_time: float = field(default=0.0, repr=False)


@dataclass
class AutoReply:
    """When trigger_id arrives on a port, send a reply there."""
    trigger_id: int
    trigger_extended: bool
    reply: CanFrame


def due_messages(messages, now):
    """Which repeated messages should go out now?"""
    due = []
    for message in messages:
        if message.on and now >= message.next_time:
            due.append(message.frame)
            step = message.milliseconds / 1000
            # Keep a steady rhythm, but never send a burst to catch up after a pause.
            message.next_time = max(message.next_time + step, now + step / 2)
    return due


def replies_to(frame, rules):
    """Our own messages never trigger a reply, or two rules could answer each other forever."""
    if frame.sent:
        return []
    return [r.reply for r in rules if r.reply.port == frame.port
            and (r.trigger_id, r.trigger_extended) == (frame.id, frame.extended)]


class Replay:
    """Plays a recording with its original timing."""

    def __init__(self, frames, now, repeat=False):
        self.frames = sorted(frames, key=lambda f: f.time)
        self.repeat = repeat
        self._begin(now)

    def _begin(self, now):
        self.position = 0
        self.started = now

    @property
    def finished(self):
        return self.position >= len(self.frames)

    def due(self, now):
        found = []
        while not self.finished:
            frame = self.frames[self.position]
            if now - self.started < frame.time - self.frames[0].time:
                break
            found.append(frame)
            self.position += 1
        if self.finished and self.repeat and self.frames:
            self._begin(now + 0.1)  # a short pause between rounds
        return found
