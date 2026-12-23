"""Checks the rebuilt bits against the CAN rules and an independent checksum library."""

import pytest

from beeduo.bits import can_bits, checksum, serial_bits, to_bits
from beeduo.frames import FD_LENGTHS, CanFrame


def as_bits(data):
    return [bit for byte in data for bit in to_bits(byte, 8)]


def as_number(bits):
    return int("".join(map(str, bits)), 2)


@pytest.mark.parametrize("width,polynomial,name", [
    (15, 0x4599, "Crc15"), (17, 0x1685B, "Crc17CanFd"), (21, 0x102899, "Crc21CanFd")])
def test_checksum_against_crccheck_library(width, polynomial, name):
    import crccheck.crc

    data = b"123456789"
    assert as_number(checksum(as_bits(data), width, polynomial)) == getattr(crccheck.crc, name).calc(data)


FRAMES = [CanFrame(0x123, b"\x01\x02"), CanFrame(0, bytes(8)), CanFrame(0x7FF, b"\xff" * 8),
          CanFrame(0x0CF00400, bytes(range(8)), True), CanFrame(0x7DF, remote=True)]


@pytest.mark.parametrize("frame", FRAMES)
def test_classic_can(frame):
    bits = can_bits(frame, 500_000)
    body = [b for b in bits if b.field not in ("End of checksum", "Acknowledge", "End")]
    text = "".join(str(b.value) for b in body)
    assert "000000" not in text and "111111" not in text  # never six equal bits in a row
    plain = [b.value for b in body if not b.stuffed]
    assert len(plain) == (54 if frame.extended else 34) + 8 * len(frame.data)
    assert as_number([b.value for b in body if b.field == "ID" and not b.stuffed]) == frame.id
    # A checksum over the message plus its own checksum always gives zero
    assert not any(checksum(plain, 15, 0x4599))
    # Taking the extra bits out by the rule finds exactly the ones we marked
    last, same = None, 0
    for bit in body:
        assert bit.stuffed == (same == 5)
        same = same + 1 if bit.value == last else 1
        last = bit.value


@pytest.mark.parametrize("length", FD_LENGTHS)
def test_can_fd(length):
    bits = can_bits(CanFrame(0x155, bytes(length), fd=True, brs=True), 500_000, 2_000_000)
    crc = [b for b in bits if b.field == "Checksum" and not b.stuffed]
    assert len(crc) == (17 if length <= 16 else 21)
    tail = [b for b in bits if b.field in ("Extra bit count", "Checksum")]
    for position, bit in enumerate(tail):  # every fifth bit is an extra one
        assert bit.stuffed == (position % 5 == 0)
    count = [b.value for b in tail if b.field == "Extra bit count" and not b.stuffed]
    assert sum(count) % 2 == 0
    assert all(b.seconds == 1 / 2_000_000 for b in tail)
    assert bits[0].seconds == bits[-1].seconds == 1 / 500_000


def test_serial():
    bits = serial_bits(b"A", 9600, "Even", 2)
    assert [b.value for b in bits] == [0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 1, 1]
