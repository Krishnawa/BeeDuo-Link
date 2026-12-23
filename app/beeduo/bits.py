"""bits.py: works out the exact ones and zeros that a message has on the wire.

The device only passes on finished messages. It does not measure the electrical signal. But the
CAN and UART rules leave no choice about the bits, so we can rebuild them for the Logic tab.
"""

from dataclasses import dataclass

from .frames import FD_LENGTHS


@dataclass
class Bit:
    value: int           # 0 or 1
    field: str           # which part of the message it belongs to
    seconds: float       # how long it lasts
    stuffed: bool = False  # an extra bit that only keeps both sides in step


def checksum(bits, width, polynomial, start=0):
    """The CRC of a list of bits, as a list of bits."""
    crc = start
    for bit in bits:
        top = crc >> (width - 1) & 1
        crc = crc << 1 & (1 << width) - 1
        if top != bit:
            crc ^= polynomial
    return to_bits(crc, width)


def to_bits(number, width):
    """5 with width 4 becomes [0, 1, 0, 1]."""
    return [number >> i & 1 for i in reversed(range(width))]


def can_bits(frame, speed, data_speed=0):
    """Every bit of a CAN or CAN FD message, from start to end."""
    parts = _header(frame)
    for number, byte in enumerate(frame.data, 1):
        parts.append((f"Data {number}", to_bits(byte, 8)))
    plain = [(value, name) for name, values in parts for value in values]
    ending = [(1, "End of checksum"), (0, "Acknowledge"), (1, "Acknowledge")] + [(1, "End")] * 7
    if not frame.fd:
        crc = checksum([value for value, _ in plain], 15, 0x4599)
        body = _add_stuff_bits(plain + [(value, "Checksum") for value in crc])
        return [Bit(v, name, 1 / speed, extra) for v, name, extra in body] + [
            Bit(v, name, 1 / speed) for v, name in ending]

    body = _add_stuff_bits(plain, at_end=False)
    body += _fd_checksum(body, len(frame.data))
    bits, fast = [], False
    for value, name, extra in body:
        bits.append(Bit(value, name, 1 / (data_speed if fast else speed), extra))
        if name == "Speed switch" and not extra and frame.brs and data_speed:
            fast = True  # CAN FD sends everything from here to the checksum faster
    return bits + [Bit(v, name, 1 / speed) for v, name in ending]


def _header(frame):
    """The parts before the data."""
    if frame.extended:
        parts = [("Start", [0]), ("ID", to_bits(frame.id >> 18, 11)), ("29-bit mark", [1, 1]),
                 ("ID", to_bits(frame.id & 0x3FFFF, 18)), ("Remote", [int(frame.remote)])]
    else:
        parts = [("Start", [0]), ("ID", to_bits(frame.id, 11)), ("Remote", [int(frame.remote)]),
                 ("11-bit mark", [0])]
    if frame.fd:
        parts += [("FD mark", [1, 0]), ("Speed switch", [int(frame.brs)]), ("Error state", [0]),
                  ("Length", to_bits(FD_LENGTHS.index(len(frame.data)), 4))]
    else:
        parts += [("Reserved", [0, 0] if frame.extended else [0]), ("Length", to_bits(len(frame.data), 4))]
    return parts


def _add_stuff_bits(bits, at_end=True):
    """After five equal bits, CAN adds one opposite bit. Returns (value, field, is extra)."""
    result, same, last = [], 0, None
    for position, (value, name) in enumerate(bits):
        same = same + 1 if value == last else 1
        last = value
        result.append((value, name, False))
        if same == 5 and (at_end or position < len(bits) - 1):
            last, same = 1 - value, 1
            result.append((last, name, True))
    return result


def _fd_checksum(body, length):
    """CAN FD also sends how many extra bits it used, and adds extra bits at fixed places."""
    count = sum(extra for _, _, extra in body) % 8
    code = to_bits(count ^ count >> 1, 3)
    code.append(sum(code) % 2)
    covered = [value for value, _, _ in body] + code
    if length <= 16:
        crc = checksum(covered, 17, 0x1685B, start=1 << 16)
    else:
        crc = checksum(covered, 21, 0x102899, start=1 << 20)
    result, last = [], body[-1][0]
    for position, (value, name) in enumerate([(v, "Extra bit count") for v in code]
                                             + [(v, "Checksum") for v in crc]):
        if position % 4 == 0:
            result.append((1 - last, name, True))
        result.append((value, name, False))
        last = value
    return result


def serial_bits(data, speed, parity="None", stop_bits=1):
    """Every bit of some UART, RS232 or RS485 bytes. The lowest bit of a byte goes first."""
    bits = []
    for byte in data:
        values = [byte >> i & 1 for i in range(8)]
        name = f"{byte:02X}" + (f" '{chr(byte)}'" if 32 < byte < 127 else "")
        bits.append(Bit(0, "Start", 1 / speed))
        bits += [Bit(value, name, 1 / speed) for value in values]
        if parity != "None":
            odd = sum(values) % 2
            bits.append(Bit(odd if parity == "Even" else 1 - odd, "Parity", 1 / speed))
        bits += [Bit(1, "Stop", 1 / speed)] * stop_bits
    return bits
