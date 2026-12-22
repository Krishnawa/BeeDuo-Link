"""frames.py: what one CAN message looks like inside the app.

Every other file passes CanFrame objects around, so this is the best file to read first.
"""

from dataclasses import dataclass

# CAN FD cannot carry every length above 8 bytes. These are the allowed ones.
FD_LENGTHS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64]


@dataclass
class CanFrame:
    id: int                 # who or what the message is about
    data: bytes = b""       # up to 8 bytes, or up to 64 with CAN FD
    extended: bool = False  # False: 11-bit ID. True: 29-bit ID (J1939 uses these)
    fd: bool = False        # True for CAN FD
    brs: bool = False       # CAN FD only: send the data part at the faster speed
    remote: bool = False    # an old way of asking for data. It carries no data itself
    sent: bool = False      # True if we sent it, False if we received it
    port: str = "A"         # which port of the device: "A" or "B"
    time: float = 0.0       # seconds

    def id_text(self):
        """The ID as people write it: 3 hex digits for 11-bit, 8 for 29-bit."""
        return f"{self.id:08X}" if self.extended else f"{self.id:03X}"


def check_frame(frame):
    """Raise ValueError, with a plain explanation, if a frame is impossible."""
    biggest = 0x1FFFFFFF if frame.extended else 0x7FF
    if not 0 <= frame.id <= biggest:
        raise ValueError(f"The ID must be between 0 and {biggest:X}.")
    if frame.fd:
        if len(frame.data) not in FD_LENGTHS:
            raise ValueError("CAN FD data must be 0 to 8, 12, 16, 20, 24, 32, 48 or 64 bytes.")
        if frame.remote:
            raise ValueError("CAN FD has no remote frames.")
    elif len(frame.data) > 8:
        raise ValueError("Classic CAN carries at most 8 bytes. Use CAN FD for more.")


def hex_text(data):
    """b'\\x01\\xff' becomes '01 FF'."""
    return bytes(data).hex(" ").upper()


def parse_hex(text):
    """'01 FF' or '01FF' becomes b'\\x01\\xff'."""
    text = text.replace(",", " ").replace("0x", " ").replace("0X", " ")
    try:
        return bytes.fromhex(text)
    except ValueError:
        raise ValueError("Data must be pairs of hex digits, such as 01 FF 20.") from None


def parse_number(text, name="Number"):
    """Read a hex number such as '7DF' or '0x7DF'."""
    try:
        return int(text.strip(), 16)
    except ValueError:
        raise ValueError(f"{name} must be a hex number, such as 7DF.") from None


def frame_bits(frame):
    """Roughly how many bits a frame takes on the wire. Used for the bus load."""
    header = 67 if frame.extended else 47
    return int((header + 8 * len(frame.data)) * 1.1)  # about 10% extra "stuff" bits
