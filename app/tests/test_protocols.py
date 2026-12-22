"""Checks our CAN languages, mostly against independent libraries.

If our code and somebody else's code understand each other, both probably follow the standard.
"""

import queue

import pytest

from beeduo import canopen, j1939, modbus, uds
from beeduo.frames import CanFrame, parse_hex
from beeduo.isotp import IsoTp
from beeduo.nodes import CanopenMotor, CarComputer, TruckEngine


def run(sides, seconds=5.0, until=lambda: False):
    """Let several devices talk, with a pretend clock. Returns every frame."""
    now, frames = 0.0, []
    while now < seconds and not until():
        for side in sides:
            side.tick(now)
            sent, side.outbox[:] = side.outbox[:], []
            for frame in sent:
                frames.append(frame)
                for other in sides:
                    if other is not side:
                        other.feed(frame, now)
        now += 0.001
    return frames


class Listener:
    """Wraps something with feed() and keeps every complete message it returns."""

    def __init__(self, inside):
        self.inside, self.outbox, self.messages = inside, inside.outbox, []

    def feed(self, frame, now):
        message = self.inside.feed(frame, now)
        if message:
            self.messages.append(message)

    def tick(self, now):
        self.inside.tick(now)


# --- ISO-TP ---

@pytest.mark.parametrize("fd", [False, True])
@pytest.mark.parametrize("length", [1, 7, 8, 13, 62, 63, 500, 4095])
def test_isotp_both_ways_with_ourselves(length, fd):
    message = bytes(i % 256 for i in range(length))
    a, b = Listener(IsoTp(0x7E0, 0x7E8, fd=fd)), Listener(IsoTp(0x7E8, 0x7E0, fd=fd))
    a.inside.send(message, 0.0)
    run([a, b], until=lambda: b.messages)
    assert b.messages == [message]


@pytest.mark.parametrize("fd", [False, True])
@pytest.mark.parametrize("length", [5, 8, 40, 300])
def test_isotp_against_can_isotp_library(length, fd):
    import isotp

    message = bytes(i % 256 for i in range(length))
    to_library, from_library = queue.Queue(), queue.Queue()

    def receive(timeout):
        return None if to_library.empty() else to_library.get()

    library = isotp.TransportLayerLogic(
        receive, from_library.put,
        isotp.Address(isotp.AddressingMode.Normal_11bits, txid=0x7E8, rxid=0x7E0),
        params={"tx_data_length": 64 if fd else 8, "can_fd": fd, "blocksize": 3, "stmin": 0,
                "tx_padding": 0})
    ours, results = IsoTp(0x7E0, 0x7E8, fd=fd), []
    ours.send(message, 0.0)
    library.send(message)
    for step in range(500):
        ours.tick(step / 1000)
        for frame in ours.outbox:
            to_library.put(isotp.CanMessage(arbitration_id=frame.id, data=frame.data, is_fd=fd))
        ours.outbox.clear()
        library.process()
        while not from_library.empty():
            m = from_library.get()
            whole = ours.feed(CanFrame(m.arbitration_id, bytes(m.data), fd=fd), step / 1000)
            if whole:
                results.append(whole)
    assert results == [message]
    assert bytes(library.recv()) == message


def test_isotp_notices_lost_piece_and_silence():
    reader = IsoTp(0x7E0, 0x7E8)
    reader.feed(CanFrame(0x7E8, parse_hex("10 14 01 02 03 04 05 06")), 0)
    reader.feed(CanFrame(0x7E8, parse_hex("22 01 02 03 04 05 06 07")), 0)
    assert "lost" in reader.problem
    writer = IsoTp(0x7E0, 0x7E8)
    writer.send(bytes(20), 0)
    writer.tick(1.5)
    assert "ready" in writer.problem


# --- J1939 ---

def test_j1939_id():
    # 0CF00400 is the well-known ID of EEC1 (engine speed) from the engine
    assert j1939.build_id(61444, 0, priority=3) == 0x0CF00400
    assert j1939.split_id(0x18EAFFF9) == (0xEA00, 0xF9, 0xFF, 6)
    assert j1939.build_id(0xEA00, 0xF9, 0x00) == 0x18EA00F9


def test_j1939_known_values():
    eec1 = j1939.Message(61444, parse_hex("FF FF A5 80 25 FF FF FF"), 0)
    assert "Engine speed = 1200 rpm" in j1939.explain(eec1)[1]
    assert "Engine torque = 40 %" in j1939.explain(eec1)[1]
    # "FF" means "not available", so no value may be shown
    assert j1939.read_signals(61444, b"\xff" * 8) == []
    assert j1939.read_faults(parse_hex("04 FF 6E 00 03 05 FF FF")) == [(110, 3, 5)]


@pytest.mark.parametrize("destination", [0xFF, 0x21])
@pytest.mark.parametrize("length", [3, 8, 9, 14, 15, 1785])
def test_j1939_long_messages_with_ourselves(length, destination):
    data = bytes(i % 251 for i in range(length))
    a, b = Listener(j1939.J1939(0x20)), Listener(j1939.J1939(0x21))
    a.inside.send(0xFF10 if destination == 0xFF else 0xEF00, data, 0.0, destination)
    run([a, b], seconds=20, until=lambda: b.messages)
    assert b.messages[0].data == data
    assert not a.inside.problem


@pytest.mark.parametrize("destination", [0xFF, 0x21])
def test_j1939_against_can_j1939_library(destination):
    """The library receives our long message, and we receive the library's."""
    import time

    import j1939 as library

    to_us = queue.Queue()
    ecu = library.ElectronicControlUnit(
        send_message=lambda can_id, extended, data, fd_format=False: to_us.put(CanFrame(can_id, bytes(data), True)))
    received = []
    ecu.subscribe(lambda priority, pgn, source, timestamp, data: received.append(bytes(data)))
    device = ecu.add_ca(name=library.Name(identity_number=1), device_address=0x21)
    device.subscribe(lambda priority, pgn, source, timestamp, data: received.append(bytes(data)))
    device.start()
    time.sleep(0.6)  # the library first claims its address
    ours, results = j1939.J1939(0x20), []
    message = bytes(range(40))
    start = time.monotonic()
    ours.send(0xFF10 if destination == 0xFF else 0xEF00, message, start, destination)
    sent_back = False
    try:
        while time.monotonic() < start + 8 and not (message in received and message in results):
            now = time.monotonic()
            ours.tick(now)
            for frame in ours.outbox:
                ecu.notify(frame.id, frame.data, now)
            ours.outbox.clear()
            if not sent_back and now > start + 1:
                to = 0x20 if destination != 0xFF else 0xFF
                sent_back = ecu.send_pgn(0, 0xEF if to == 0x20 else 0xFF, to, 6, 0x21, list(message))
            while not to_us.empty():
                whole = ours.feed(to_us.get(), now)
                if whole:
                    results.append(whole.data)
            time.sleep(0.002)
    finally:
        ecu.stop()
    assert message in received
    assert message in results


def test_j1939_address_conflict():
    strong, weak = Listener(j1939.J1939(0x20, name=1)), Listener(j1939.J1939(0x20, name=2))
    strong.inside.claim_address()
    weak.inside.claim_address()
    run([strong, weak], seconds=0.1)
    assert strong.inside.claimed and not weak.inside.claimed
    assert "Choose a different" in weak.inside.problem


def test_truck_engine_answers_requests():
    tool = Listener(j1939.J1939(0xF9))
    tool.inside.request(65260, 0.0, 0x00)  # ask for the VIN, which needs a long message
    run([tool, TruckEngine()], until=lambda: {65260, 65226} <= {m.pgn for m in tool.messages})
    vin = next(m for m in tool.messages if m.pgn == 65260)
    assert j1939.explain(vin)[1].endswith("BEEDU0SIMTRUCK001")
    faults = next(m for m in tool.messages if m.pgn == 65226)
    assert j1939.read_faults(faults.data) == [(110, 3, 5), (100, 1, 2)]


# --- CANopen ---

def sdo(client, motor, seconds=3.0):
    run([client, motor], seconds, until=lambda: client.finished)
    return client.value


def test_canopen_read_write_short_and_long():
    client, motor = canopen.SdoClient(5), CanopenMotor()
    client.read(0x1000, 0, 0.0)
    assert sdo(client, motor) == bytes.fromhex("92010200")
    client.read(0x1008, 0, 0.0)
    assert sdo(client, motor) == b"BeeDuo simulated motor drive"
    client.write(0x60FF, 0, b"\x10\x27\x00\x00", 0.0)
    sdo(client, motor)
    assert not client.problem and motor.server.entries[(0x60FF, 0)] == b"\x10\x27\x00\x00"
    long_value = bytes(range(33))
    client.write(0x6060, 0, long_value, 0.0)
    sdo(client, motor)
    assert not client.problem and motor.server.entries[(0x6060, 0)] == long_value


def test_canopen_refusals():
    client, motor = canopen.SdoClient(5), CanopenMotor()
    client.read(0x9999, 0, 0.0)
    sdo(client, motor)
    assert "does not exist" in client.problem
    client.write(0x1000, 0, b"\x01", 0.0)
    sdo(client, motor)
    assert "only be read" in client.problem
    client = canopen.SdoClient(9)  # nobody has this number
    client.read(0x1000, 0, 0.0)
    sdo(client, motor)
    assert "did not answer" in client.problem


def test_canopen_start_stop():
    motor = CanopenMotor()
    motor.feed(canopen.network_command("Start", 5), 0)
    frames = run([motor], seconds=1.5)
    assert any(f.id == 0x185 for f in frames)
    assert canopen.explain(CanFrame(0x705, b"\x05")) == ("Heartbeat from node 5", "operational")


class LibraryBus:
    """Lets the 'canopen' library talk to our code without any CAN hardware."""

    def __init__(self, ours):
        import canopen as library

        self.ours = ours
        self.network = library.Network()
        self.network.send_message = self.from_library

    def from_library(self, can_id, data, remote=False):
        self.ours.feed(CanFrame(can_id, bytes(data)), 0.0)
        self.pump()

    def pump(self):
        while self.ours.outbox:
            frame = self.ours.outbox.pop(0)
            self.network.notify(frame.id, bytearray(frame.data), 0.0)


def test_canopen_library_reads_our_simulated_motor():
    import canopen as library

    motor = CanopenMotor()
    bus = LibraryBus(motor)
    node = library.RemoteNode(5, library.ObjectDictionary())
    bus.network.add_node(node)
    assert node.sdo.upload(0x1000, 0) == bytes.fromhex("92010200")
    assert node.sdo.upload(0x1008, 0) == b"BeeDuo simulated motor drive"
    node.sdo.download(0x6060, 0, b"a longer value than four")
    assert motor.server.entries[(0x6060, 0)] == b"a longer value than four"


def test_our_client_reads_the_canopen_library():
    import canopen as library

    names = library.ObjectDictionary()
    for index in (0x2000, 0x2001):
        entry = library.objectdictionary.ODVariable(f"entry {index:X}", index, 0)
        entry.data_type = library.objectdictionary.datatypes.DOMAIN
        entry.access_type = "rw"
        names.add_object(entry)
    client = canopen.SdoClient(7)
    bus = LibraryBus(client)
    node = library.LocalNode(7, names)
    bus.network.add_node(node)
    node.sdo[0x2000].raw = b"a value from the library"
    client.read(0x2000, 0, 0.0)
    bus.pump()
    assert client.finished and client.value == b"a value from the library"
    client.write(0x2001, 0, b"written by our own code", 0.0)
    bus.pump()
    assert client.finished and not client.problem
    assert node.sdo[0x2001].raw == b"written by our own code"


# --- UDS and OBD-II ---

def ask(car, request, can_id=None):
    tester = Listener(IsoTp(0x7E0, 0x7E8))
    tester.inside.send(request, 0.0, can_id)
    run([tester, car], seconds=1, until=lambda: tester.messages)
    return tester.messages[0] if tester.messages else None


def test_car_computer():
    car = CarComputer()
    assert "Coolant temperature = 85 °C" in uds.explain(ask(car, b"\x01\x05", 0x7DF))
    assert "P0301, P0117" in uds.explain(ask(car, b"\x03", 0x7DF))
    assert "BEEDU0SIMCAR00001" in uds.explain(ask(car, b"\x09\x02", 0x7DF))
    assert "BEEDU0SIMCAR00001" in uds.explain(ask(car, b"\x22\xF1\x90"))
    assert "P0301-00" in uds.explain(ask(car, b"\x19\x02\xFF"))
    assert "refused" in uds.explain(ask(car, b"\x2E\x01\x00\x55"))
    ask(car, b"\x10\x03")
    assert ask(car, b"\x2E\x01\x00\x55") == b"\x6E\x01\x00"
    assert "refused: service not supported" in uds.explain(ask(car, b"\x31\x01\x00\x00"))
    assert ask(car, b"\x31\x01\x00\x00", 0x7DF) is None
    ask(car, b"\x14\xFF\xFF\xFF")
    assert "no faults" in uds.explain(ask(car, b"\x03", 0x7DF))


def test_fault_code_letters():
    assert [uds.fault_code(*x) for x in [(0x03, 1), (0x41, 0x23), (0x92, 0x34), (0xC1, 0)]] == [
        "P0301", "C0123", "B1234", "U0100"]


# --- Modbus ---

def test_modbus():
    # A textbook example: read 10 registers from device 1
    assert modbus.build_request(1, 3, 0, 10) == parse_hex("01 03 00 00 00 0A C5 CD")
    reply = parse_hex("01 03 02 00 D7")
    assert modbus.explain_reply(reply + modbus.checksum(reply)) == "values: 215"
    assert "damaged" in modbus.explain_reply(reply + b"\x00\x00")
