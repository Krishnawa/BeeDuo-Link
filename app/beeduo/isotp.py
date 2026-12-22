"""isotp.py: ISO-TP (ISO 15765-2), which carries long messages over CAN.

One CAN message holds 8 bytes. ISO-TP cuts a longer message into numbered pieces and
joins them again on the other side. UDS and OBD-II both travel inside it.

The first half-byte says which piece it is:
    0 = a short message that fits in one frame    1 = first piece of a long message
    2 = next piece                                3 = "flow control": the receiver says go on
"""

from .frames import FD_LENGTHS, CanFrame

TIMEOUT = 1.0


class IsoTp:
    """One conversation: we send on send_id and listen on receive_id.

    Call feed() for every received frame and tick() often. Frames to send appear in outbox.
    """

    def __init__(self, send_id, receive_id, extended=False, fd=False, padding=0x00):
        self.send_id = send_id
        self.receive_id = receive_id
        self.extended = extended
        self.fd = fd
        self.padding = padding
        self.size = 64 if fd else 8
        self.outbox = []
        self.problem = ""
        self._stop_sending()
        self._stop_receiving()

    def _stop_sending(self):
        self.to_send = b""
        self.can_continue = False
        self.send_deadline = None

    def _stop_receiving(self):
        self.received = bytearray()
        self.expected_length = 0
        self.receive_deadline = None

    def _put(self, data, can_id=None):
        length = max(8, len(data))
        if self.fd:
            length = next(n for n in FD_LENGTHS if n >= length)
        data = bytes(data).ljust(length, bytes([self.padding]))
        self.outbox.append(CanFrame(self.send_id if can_id is None else can_id, data,
                                    self.extended, fd=self.fd, brs=self.fd))

    def send(self, message, now, can_id=None):
        """Send a message. can_id is only for asking all ECUs at once, such as 7DF."""
        if not 1 <= len(message) <= 4095:
            raise ValueError("An ISO-TP message must be 1 to 4095 bytes long.")
        if self.to_send:
            raise ValueError("The previous message is still being sent.")
        self.problem = ""
        if len(message) <= 7:
            self._put(bytes([len(message)]) + message, can_id)
        elif self.fd and len(message) <= 62:
            self._put(bytes([0, len(message)]) + message, can_id)
        elif can_id is not None:
            raise ValueError("A message to all ECUs must fit in one frame.")
        else:
            first = self.size - 2
            self._put(bytes([0x10 | len(message) >> 8, len(message) & 0xFF]) + message[:first])
            self.to_send = message[first:]
            self.number = 1
            self.send_deadline = now + TIMEOUT

    def feed(self, frame, now):
        """Look at one received frame. Returns the whole message once it is complete."""
        if (frame.sent or frame.remote or frame.id != self.receive_id
                or frame.extended != self.extended or not frame.data):
            return None
        data = frame.data
        kind = data[0] >> 4
        if kind == 0:
            length, start = data[0] & 0x0F, 1
            if length == 0 and len(data) > 8:
                length, start = data[1], 2
            if 0 < length <= len(data) - start:
                self._stop_receiving()
                return data[start:start + length]
        elif kind == 1 and len(data) >= 8:
            self.expected_length = (data[0] & 0x0F) << 8 | data[1]
            if self.expected_length <= 7:
                self._stop_receiving()
                return None
            self.received = bytearray(data[2:])
            self.next_number = 1
            self.receive_deadline = now + TIMEOUT
            self._put([0x30, 0, 0])  # "send everything, no pause needed"
        elif kind == 2 and self.expected_length:
            if data[0] & 0x0F != self.next_number:
                self.problem = "A piece of the reply was lost."
                self._stop_receiving()
                return None
            self.received += data[1:]
            self.next_number = (self.next_number + 1) % 16
            self.receive_deadline = now + TIMEOUT
            if len(self.received) >= self.expected_length:
                message = bytes(self.received[:self.expected_length])
                self._stop_receiving()
                return message
        elif kind == 3 and self.to_send and len(data) >= 3:
            self._flow_control(data, now)
        return None

    def _flow_control(self, data, now):
        answer = data[0] & 0x0F
        if answer == 0:
            self.block_left = data[1] or None  # 0 means "no limit"
            pause = data[2]
            if pause <= 0x7F:
                self.pause = pause / 1000
            elif 0xF1 <= pause <= 0xF9:
                self.pause = (pause - 0xF0) / 10_000
            else:
                self.pause = 0.127
            self.can_continue = True
            self.next_time = now
            self.send_deadline = None
        elif answer == 1:
            self.send_deadline = now + TIMEOUT  # "wait"
        else:
            self.problem = "The other side has no room for this message."
            self._stop_sending()

    def tick(self, now):
        """Send the next pieces that are due, and notice when the other side goes quiet."""
        while self.can_continue and self.to_send and now >= self.next_time:
            step = self.size - 1
            self._put(bytes([0x20 | self.number]) + self.to_send[:step])
            self.to_send = self.to_send[step:]
            self.number = (self.number + 1) % 16
            self.next_time = max(self.next_time, now) + self.pause if self.pause else now
            if self.block_left:
                self.block_left -= 1
                if self.block_left == 0 and self.to_send:
                    self.can_continue = False
                    self.send_deadline = now + TIMEOUT
        if not self.to_send:
            self._stop_sending()
        if self.send_deadline and now > self.send_deadline:
            self.problem = "The other side did not say it was ready for more."
            self._stop_sending()
        if self.receive_deadline and now > self.receive_deadline:
            self.problem = "The reply stopped halfway."
            self._stop_receiving()
