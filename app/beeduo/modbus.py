"""modbus.py: Modbus RTU, the most common language on RS485 wires.

A message is: device address, function number, data, then a 2-byte checksum.
"""

import struct

FUNCTIONS = {
    "Read holding registers (3)": 3, "Read input registers (4)": 4,
    "Read coils (1)": 1, "Read switches (2)": 2,
    "Write one register (6)": 6, "Write one coil (5)": 5,
}
REFUSALS = {1: "function not supported", 2: "this register does not exist",
            3: "value not allowed", 4: "device failure", 6: "device busy"}


def checksum(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = crc >> 1 ^ 0xA001 if crc & 1 else crc >> 1
    return struct.pack("<H", crc)


def is_valid(message):
    return len(message) >= 4 and checksum(message[:-2]) == message[-2:]


def build_request(device, function, register, value):
    """value is how many to read, or the number to write."""
    if not 0 <= device <= 247 or not 0 <= register <= 65535 or not 0 <= value <= 65535:
        raise ValueError("Use a device from 0 to 247, and a register and value from 0 to 65535.")
    if function == 5:
        value = 0xFF00 if value else 0
    body = struct.pack(">BBHH", device, function, register, value)
    return body + checksum(body)


def reply_length(message):
    """How long the reply that starts with these bytes will be, or None if too early to tell."""
    if len(message) < 3:
        return None
    if message[1] & 0x80:
        return 5
    return message[2] + 5 if message[1] <= 4 else 8


def explain_reply(message):
    if not is_valid(message):
        return "damaged message (wrong checksum)"
    function, data = message[1], message[2:-2]
    if function & 0x80:
        return f"refused: {REFUSALS.get(data[0], f'reason {data[0]}')}"
    if function in (3, 4):
        values = struct.unpack(f">{data[0] // 2}H", data[1:1 + data[0] // 2 * 2])
        return "values: " + ", ".join(map(str, values))
    if function in (1, 2):
        return "bits: " + " ".join(f"{byte:08b}"[::-1] for byte in data[1:])
    return "written"
